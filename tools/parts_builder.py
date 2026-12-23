"""Builder: adds skinned, tiled and coloured parts to a body mesh through one bmesh (used by fix_parts.py)."""
import bmesh, math
from mathutils import Vector, Matrix
from parts_tiles import CELL, tile

CAMO_SPAN = 0.28   # model units one camo tile covers, on every part: a whole tile per part made small parts a pixel speckle (FC judge)


class Builder:
	def __init__(self, ob, size):
		self.ob, self.me = ob, ob.data
		self.W, self.H = size
		self.bm = bmesh.new()
		self.bm.from_mesh(self.me)
		self.uv = self.bm.loops.layers.uv.active
		self.col = self.bm.loops.layers.color.active
		self.dl = self.bm.verts.layers.deform.verify()
		self.vg = {g.name: g.index for g in ob.vertex_groups}

	def finish(self):
		self.bm.to_mesh(self.me)
		self.bm.free()

	def _new(self, geom_fn):
		before = set(self.bm.verts)
		geom_fn()
		return [v for v in self.bm.verts if v not in before]

	def part(self, verts, bone, tname, dye=0.0, bbox=None):
		"""Skin, colour and UV the faces made from verts."""
		vs = set(verts)
		faces = {f for v in vs for f in v.link_faces if all(x in vs for x in f.verts)}
		for v in vs:
			v[self.dl].clear()
			v[self.dl][self.vg[bone]] = 1.0
		if bbox is None:
			lo = Vector((min(v.co[i] for v in vs) for i in range(3)))
			hi = Vector((max(v.co[i] for v in vs) for i in range(3)))
		else:
			lo, hi = bbox
		size = hi - lo
		c, r = tile(tname)
		u0, v0 = (c * CELL + 3) / self.W, (r * CELL + 3) / self.H
		du, dv = (CELL - 6) / self.W, (CELL - 6) / self.H
		for f in faces:
			n = f.normal
			ax = max(range(3), key=lambda i: abs(n[i]))
			a, b = [i for i in range(3) if i != ax]
			if tname == "camo":
				self.camo_uv(f, a, b, ax)
				for l in f.loops:
					l[self.col] = (dye, 1.0, 1.0, 1.0)
				continue
			for l in f.loops:
				p = l.vert.co
				s = (p[a] - lo[a]) / max(size[a], 1e-6)
				t = (p[b] - lo[b]) / max(size[b], 1e-6)
				l[self.uv].uv = (u0 + min(max(s, 0), 1) * du, v0 + min(max(t, 0), 1) * dv)
				l[self.col] = (dye, 1.0, 1.0, 1.0)
		return faces

	def box(self, c, size, bone, tname, rot=(0, 0, 0), bevel=0.003, dye=0.0, seg=2):
		def mk():
			bmesh.ops.create_cube(self.bm, size=1.0)
		vs = self._new(mk)
		m = Matrix.Translation(Vector(c)) @ Matrix.Rotation(rot[2], 4, "Z") @ Matrix.Rotation(rot[1], 4, "Y") @ Matrix.Rotation(rot[0], 4, "X") @ Matrix.Diagonal(Vector(size).to_4d())
		bmesh.ops.transform(self.bm, matrix=m, verts=vs)
		if bevel > 0 and seg > 0:
			edges = list({e for v in vs for e in v.link_edges})
			res = bmesh.ops.bevel(self.bm, geom=edges, offset=bevel, segments=seg, affect="EDGES")
			vs = list({v for v in self.bm.verts if v in vs} | set(res["verts"]) | {v for f in res["faces"] for v in f.verts})
		self.part(vs, bone, tname, dye)
		return vs

	def cyl(self, c, r, depth, bone, tname, axis="X", seg=10, dye=0.0, r2=None):
		def mk():
			bmesh.ops.create_cone(self.bm, cap_ends=True, segments=seg, radius1=r, radius2=r if r2 is None else r2, depth=depth)
		vs = self._new(mk)
		rot = {"X": Matrix.Rotation(math.pi / 2, 4, "Y"), "Y": Matrix.Rotation(math.pi / 2, 4, "X"), "Z": Matrix.Identity(4)}[axis]
		bmesh.ops.transform(self.bm, matrix=Matrix.Translation(Vector(c)) @ rot, verts=vs)
		self.part(vs, bone, tname, dye)
		return vs

	def ellipsoid(self, c, radii, bone, tname, seg=16, rings=10, keep=None, thickness=0.0, dye=0.0, tfn=None, edge=None):
		def mk():
			bmesh.ops.create_uvsphere(self.bm, u_segments=seg, v_segments=rings, radius=1.0)
		vs = self._new(mk)
		bmesh.ops.transform(self.bm, matrix=Matrix.Translation(Vector(c)) @ Matrix.Diagonal(Vector(radii).to_4d()), verts=vs)
		if keep:
			dead = [v for v in vs if not keep(v.co)]
			bmesh.ops.delete(self.bm, geom=dead, context="VERTS")
			vs = [v for v in vs if v.is_valid]
			if edge:
				self._trim(vs, Vector(c), radii, edge)
		if thickness > 0:
			faces = list({f for v in vs for f in v.link_faces})
			res = bmesh.ops.solidify(self.bm, geom=faces, thickness=thickness)
			vs = list(set(vs) | {v for g in res["geom"] if isinstance(g, bmesh.types.BMFace) for v in g.verts})
		faces = self.part(vs, bone, tname, dye)
		if tfn:
			for f in faces:
				name = tfn(f.calc_center_median())
				c2, r2 = tile(name)
				u0, v0 = (c2 * CELL + 3) / self.W, (r2 * CELL + 3) / self.H
				du, dv = (CELL - 6) / self.W, (CELL - 6) / self.H
				for l in f.loops:
					p = l.vert.co - Vector(c)
					l[self.uv].uv = (u0 + (0.5 + p[0] / (2 * radii[0])) * du, v0 + (0.5 + p[2] / (2 * radii[2])) * dv)
		return vs

	def retex(self, faces, tname, dye=0.0):
		"""Re-map existing faces to a strip tile (planar), keeping their bones and shape."""
		vs = {v for f in faces for v in f.verts}
		lo = Vector((min(v.co[i] for v in vs) for i in range(3)))
		size = Vector((max(v.co[i] for v in vs) for i in range(3))) - lo
		c, r = tile(tname)
		u0, v0 = (c * CELL + 3) / self.W, (r * CELL + 3) / self.H
		du, dv = (CELL - 6) / self.W, (CELL - 6) / self.H
		for f in faces:
			ax = max(range(3), key=lambda i: abs(f.normal[i]))
			a, b = [i for i in range(3) if i != ax]
			if tname == "camo":
				self.camo_uv(f, a, b, ax)
				for l in f.loops:
					l[self.col] = (dye, 1.0, 1.0, 1.0)
				continue
			for l in f.loops:
				p = l.vert.co
				l[self.uv].uv = (u0 + (p[a] - lo[a]) / max(size[a], 1e-6) * du, v0 + (p[b] - lo[b]) / max(size[b], 1e-6) * dv)
				l[self.col] = (dye, 1.0, 1.0, 1.0)

	def camo_uv(self, f, a, b, ax):
		"""Planar camo at one scale for the whole uniform (CAMO_SPAN). Every other tile is mirrored so the print runs on, and a face
		over a tile's edge slides inside it: a cut in the blots does not show, a smeared edge does."""
		c, r = tile("camo")
		out = []
		for i, off in ((a, 0.5), (b, 0.37 * ax)):
			s = [l.vert.co[i] / CAMO_SPAN + off for l in f.loops]
			k = math.floor(sum(s) / len(s))
			s = [x - k if k % 2 == 0 else 1.0 - (x - k) for x in s]
			shift = max(0.0, -min(s)) - max(0.0, max(s) - 1.0)
			out.append([min(max(x + shift, 0.0), 1.0) for x in s])
		for l, u, v in zip(f.loops, *out):
			l[self.uv].uv = ((c * CELL + 3 + u * (CELL - 6)) / self.W, (r * CELL + 3 + v * (CELL - 6)) / self.H)

	def mark(self, vs):
		"""A side marker: vertex colour pure green (no cloth dye, red 0) so the team shader draws it in the side's full colour."""
		vs = set(vs)
		for f in {f for v in vs for f in v.link_faces if all(x in vs for x in f.verts)}:
			for l in f.loops:
				l[self.col] = (0.0, 1.0, 0.0, 1.0)
		return vs

	def _trim(self, vs, c, radii, edge):
		"""Slide a cut shell's open edge along the ellipsoid onto z = edge(point): deleting whole faces left it in steps."""
		for v in [v for v in vs if any(e.is_boundary for e in v.link_edges)]:
			d = Vector((v.co.x - c.x, v.co.y - c.y, 0.0))
			if d.length < 1e-6:
				continue
			d = Vector((d.x / radii[0], d.y / radii[1], 0.0)).normalized()
			for _ in range(6):
				z = edge(v.co)
				f = math.sqrt(max(1.0 - ((z - c.z) / radii[2]) ** 2, 0.04))
				v.co = Vector((c.x + d.x * radii[0] * f, c.y + d.y * radii[1] * f, z))

	def ring(self, hc, radii, zfn, width, bone, tname, seg=32, out=1.03, gap=0.0):
		"""A cloth band round a helmet shell (ellipsoid hc, radii): its lower edge at zfn(point), width tall, both rims turned in
		onto the shell. gap: degrees either side of the front left open, the ends turned in too."""
		start = math.radians(gap)
		n = seg if gap <= 0 else seg + 1
		rows = ((0.0, 0.97), (0.06, out), (0.94, out), (1.0, 0.97))   # (up the band, shell scale)
		grid = []
		for i in range(n):
			a = start + (2 * math.pi - 2 * start) * i / seg
			d = Vector((math.sin(a), -math.cos(a), 0.0))
			line = []
			for k, o in rows:
				if gap > 0 and i in (0, n - 1):
					o = 0.97
				p, z = hc + Vector((d.x * radii[0], d.y * radii[1], 0.0)), 0.0
				for _ in range(6):   # the shell's own edge is found the same way (_trim), so the band runs parallel to it
					z = zfn(p) + k * width
					f = math.sqrt(max(1.0 - ((z - hc.z) / radii[2]) ** 2, 0.04)) * o
					p = Vector((hc.x + d.x * radii[0] * f, hc.y + d.y * radii[1] * f, z))
				line.append(self.bm.verts.new(p))
			grid.append(line)
		faces = {}
		for i in range(seg):
			j = (i + 1) % n
			for k in range(len(rows) - 1):
				faces[self.bm.faces.new((grid[i][k], grid[j][k], grid[j][k + 1], grid[i][k + 1]))] = (i, k)
		vs = [v for line in grid for v in line]
		self.bm.normal_update()
		for f in faces:   # outward, for cull_back
			if (f.calc_center_median() - hc).dot(f.normal) < 0:
				f.normal_flip()
		self.part(vs, bone, tname)
		at = {v: (i, k) for i, line in enumerate(grid) for k, v in enumerate(line)}
		col, row = tile(tname)
		for f, (i, _) in faces.items():   # round the shell there and back, so the tile's border never makes a seam
			f.smooth = True
			for l in f.loops:
				m, k = at[l.vert]
				t = (m + n if m < i else m) / seg
				u = 0.1 + 0.8 * (1.0 - abs(2.0 * t - 1.0))
				l[self.uv].uv = ((col * CELL + 3 + u * (CELL - 6)) / self.W, (row * CELL + 3 + rows[k][0] * (CELL - 6)) / self.H)
		return self.mark(vs)

	def delete_faces(self, pred):
		dead = [f for f in self.bm.faces if pred(f)]
		bmesh.ops.delete(self.bm, geom=dead, context="FACES")
		loose = [v for v in self.bm.verts if not v.link_faces]
		bmesh.ops.delete(self.bm, geom=loose, context="VERTS")
		return len(dead)

	def delete_loose(self, pred):
		"""Delete the loose pieces (faces joined by position, across UV seams) whose bounds satisfy pred(lo, hi)."""
		at = {}
		for v in self.bm.verts:
			at.setdefault(tuple(round(c, 4) for c in v.co), []).append(v)
		seen, dead = set(), set()
		for start in self.bm.verts:
			if start in seen:
				continue
			seen.add(start)
			piece, todo = [], [start]
			while todo:
				v = todo.pop()
				piece.append(v)
				near = at[tuple(round(c, 4) for c in v.co)] + [e.other_vert(v) for e in v.link_edges]
				for o in near:
					if o not in seen:
						seen.add(o)
						todo.append(o)
			lo = Vector(min(v.co[i] for v in piece) for i in range(3))
			hi = Vector(max(v.co[i] for v in piece) for i in range(3))
			if pred(lo, hi):
				dead.update(f for v in piece for f in v.link_faces)
		return self.delete_faces(lambda f: f in dead)

	def top_bone(self, v):
		w = v[self.dl]
		if not w:
			return None
		k = max(w.keys(), key=lambda i: w[i])
		names = {i: n for n, i in self.vg.items()}
		return names[k]

	def uv_px(self, f):
		us = [l[self.uv].uv for l in f.loops]
		return (sum(u.x for u in us) / len(us) * self.W, sum(u.y for u in us) / len(us) * self.H)
