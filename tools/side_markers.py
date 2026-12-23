"""The side markers fix_parts.py sews onto a body: an armband cut from the sleeve's own cloth and a hemmed back patch, both drawn in the side's full colour."""
import bmesh, math
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from parts_tiles import CELL, tile


def _bvh(faces):
	"""A ray target from the faces as they are now (no indices kept: the mesh changes after it)."""
	verts, polys = [], []
	for f in faces:
		polys.append(tuple(range(len(verts), len(verts) + len(f.verts))))
		verts += [v.co.copy() for v in f.verts]
	return BVHTree.FromPolygons(verts, polys)


def _outward(B, vs, ref):
	"""Face the new faces away from ref(centre), for cull_back."""
	B.bm.normal_update()
	for f in {f for v in vs for f in v.link_faces}:
		c = f.calc_center_median()
		if (c - ref(c)).dot(f.normal) < 0:
			f.normal_flip()
	B.bm.normal_update()


def _rigid_slab(B, side, x0, x1):
	"""Cut the sleeve at x0 and x1 and hold everything between on the upper arm; returns the sleeve's faces. The kit's sleeve
	triangles run from under the band into the elbow blend, so a bent arm pulled them through the rigid band (FC judge, swat D1)."""
	bones = ("UpperArm." + side, "LowerArm." + side, "Middle1." + side, "Torso")   # its underside is shared with the torso
	near, far = min(x0, x1), max(x0, x1)

	def sleeve():   # with the arms out, nothing else on these bones crosses the slab
		return [f for f in B.bm.faces if min(v.co.x for v in f.verts) < far and max(v.co.x for v in f.verts) > near
			and all(B.top_bone(v) in bones for v in f.verts)]
	for x in (x0, x1):
		faces = sleeve()
		geom = list({v for f in faces for v in f.verts}) + list({e for f in faces for e in f.edges}) + faces
		bmesh.ops.bisect_plane(B.bm, geom=geom, dist=1e-5, plane_co=(x, 0, 0), plane_no=(1, 0, 0))
	lo, hi = near - 2e-5, far + 2e-5
	faces = sleeve()
	held = {v for f in faces for v in f.verts if lo <= v.co.x <= hi}
	for v in held:
		v[B.dl].clear()
		v[B.dl][B.vg[bones[0]]] = 1.0
	print("band slab", side, B.lod, "sleeve faces", len(faces), "held verts", len(held))
	return faces


def _sleeve_copy(faces, cuts, axis, sgn):
	"""The sleeve's outer cloth between the first and last cut, welded into its own mesh and cut at every x in cuts."""
	cy, cz = axis
	tree = _bvh(faces)
	copy, at = bmesh.new(), {}

	def outer(f):   # the kit's sleeve has inner layers: only what a ray from outside meets first is cloth to sew onto
		c = f.calc_center_median()
		d = Vector((0, c.y - cy, c.z - cz)).normalized()
		hit = tree.ray_cast(c + d * 0.1, -d, 0.2)
		return d.dot(f.normal) > 0 and hit[0] is not None and (hit[0] - c).length < 0.004
	for f in faces:
		if not outer(f):
			continue
		vs = []
		for v in f.verts:   # the kit splits its vertices at UV seams: weld, or the offset opens a crack there
			k = tuple(round(i, 5) for i in v.co)
			if k not in at:
				at[k] = copy.verts.new(v.co)
			if at[k] not in vs:
				vs.append(at[k])
		if len(vs) > 2 and copy.faces.get(vs) is None:
			copy.faces.new(vs)
	for i, x in enumerate(cuts):
		geom = list(copy.verts) + list(copy.edges) + list(copy.faces)
		bmesh.ops.bisect_plane(copy, geom=geom, dist=1e-5, plane_co=(sgn * x, 0, 0), plane_no=(sgn, 0, 0),
			clear_inner=i == 0, clear_outer=i == len(cuts) - 1)
	copy.normal_update()
	return copy


def sleeve_band(B, side, sgn, x0, x1, axis, lift=0.0022, hem=0.004):
	"""An armband from |x| x0 to x1: the sleeve's own cloth lifted by lift, with a thicker hem along both rims turned in onto it.
	A round ring at the sleeve's widest point stood off the arm and read as a plastic hoop (FC judge, swat D1 and D2)."""
	margin = 0.006
	faces = _rigid_slab(B, side, sgn * (x0 - margin), sgn * (x1 + margin))
	copy = _sleeve_copy(faces, (x0, x0 + hem, x1 - hem, x1), axis, sgn)
	normal = {v: v.normal.copy() for v in copy.verts}
	for _ in range(2):   # even out the lift over the folds
		normal = {v: (n + sum((normal[e.other_vert(v)] for e in v.link_edges), Vector())).normalized() for v, n in normal.items()}
	at, edge = {}, {}
	for v in copy.verts:
		x = v.co.x * sgn
		rim = min(x - x0, x1 - x) < 1e-4
		out = lift + (0.0008 if min(x - x0, x1 - x) < hem + 1e-4 else 0.0)
		at[v] = B.bm.verts.new(v.co + normal[v] * out)
		if rim or any(e.is_boundary for e in v.link_edges):
			edge[v] = B.bm.verts.new(v.co - normal[v] * 0.001)
	new = [B.bm.faces.new([at[v] for v in f.verts]) for f in copy.faces]
	for e in copy.edges:
		if e.is_boundary:   # the hem's edge, wound as its face runs the edge
			l = e.link_loops[0]
			a, b = l.vert, l.link_loop_next.vert
			new.append(B.bm.faces.new((at[b], at[a], edge[a], edge[b])))
	vs = list(at.values()) + list(edge.values())
	missed = _band_gap(copy, axis, sgn * (x0 + x1) / 2)
	copy.free()
	print("band cloth", side, B.lod, "faces", len(new), "rays missed", missed, "of 36")
	if missed > 2:
		raise RuntimeError(f"armband {side}: {missed} of 36 rays round the arm find no sleeve under it")
	B.bm.normal_update()
	B.part(vs, "UpperArm." + side, "band")
	_band_uv(B, new, sgn, x0, x1, axis)
	return B.mark(vs)


def _band_gap(copy, axis, x):
	"""How many of 36 rays round the arm at x miss the band's cloth."""
	tree, o = _bvh(copy.faces), Vector((x, axis[0], axis[1]))
	rays = [Vector((0, math.sin(math.radians(a)), math.cos(math.radians(a)))) for a in range(0, 360, 10)]
	return sum(tree.ray_cast(o + d * 0.2, -d, 0.2)[0] is None for d in rays)


def _band_uv(B, faces, sgn, x0, x1, axis):
	"""Round the arm there and back (so the tile's border never makes a seam), hem to hem along it."""
	col, row = tile("band")
	for f in faces:
		f.smooth = True
		c = f.calc_center_median()
		mid = math.atan2(c.y - axis[0], c.z - axis[1])
		for l in f.loops:
			p = l.vert.co
			d = (math.atan2(p.y - axis[0], p.z - axis[1]) - mid + math.pi) % (2 * math.pi) - math.pi
			t = ((mid + d) / (2 * math.pi)) % 1.0
			u = 0.1 + 0.8 * (1.0 - abs(2.0 * t - 1.0))
			w = min(max((p.x * sgn - x0) / (x1 - x0), 0.0), 1.0)
			l[B.uv].uv = ((col * CELL + 3 + u * (CELL - 6)) / B.W, (row * CELL + 3 + w * (CELL - 6)) / B.H)


def _outline(w, h, r, corner):
	"""A rounded rectangle's points (x, z), counter-clockwise, with a middle point on each long side."""
	pts = []
	for q, (sx, sz) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
		for i in range(corner + 1):
			a = math.pi / 2 * (q + i / corner)
			pts.append((sx * (w / 2 - r) + r * math.cos(a), sz * (h / 2 - r) + r * math.sin(a)))
		if q in (0, 2):
			pts.append((0.0, sz * h / 2))
	return pts


def _back_surface(B, cz, w, h):
	"""The smooth back under the patch as y(x, z), clear of the cloth everywhere, and the cloth itself."""
	target = _bvh([f for f in B.bm.faces if any(B.top_bone(v) in ("Torso", "Chest", "Spine", "Abdomen") for v in f.verts)])

	def cloth(x, z):
		hit = target.ray_cast(Vector((x, 0.4, z)), Vector((0, -1, 0)), 0.5)
		return hit[0].y if hit[0] else None
	pts = [(w * i / 12, cz + h * j / 8) for i in range(-6, 7) for j in range(-4, 5)]
	pts = [(x, z, y) for x, z in pts for y in (cloth(x, z),) if y is not None]
	back = float(np.median([p[2] for p in pts])) if pts else 0.0
	pts = [p for p in pts if p[2] > back - 0.05]   # a ray through a gap in a low LOD lands on the inside of the chest
	if len(pts) < 60:
		raise RuntimeError(f"back patch: only {len(pts)} points of the back under it")
	x, z, y = np.array(pts).T
	z = z - cz
	k = np.linalg.lstsq(np.stack([np.ones_like(x), z, x * x], axis=1), y, rcond=None)[0]
	k[2] = min(k[2], -1.2)   # at least a little round across the back, on the flat plate carrier too
	k[0] += float((y - (k[0] + k[1] * z + k[2] * x * x)).max()) + 0.0015
	print("back patch", B.lod, "fit", [round(float(i), 4) for i in k], "stands off at most", round(float((k[0] + k[1] * z + k[2] * x * x - y).max()), 4))
	return (lambda px, pz: float(k[0] + k[1] * (pz - cz) + k[2] * px * px)), cloth


def back_patch(B, cz, w, h, hem=0.0065):
	"""A sewn cloth patch: a rounded rectangle that follows the back, the side's colour inside a dark webbing hem, two dark chevrons
	on it. The plain domes before it read as flat stickers with a ragged outline (FC judge, swat D2, military D4)."""
	surf, cloth = _back_surface(B, cz, w, h)
	rings = []
	for inset, sink in ((0.0, True), (0.001, False), (hem, False), (h * 0.3, False)):
		pts = _outline(w - 2 * inset, h - 2 * inset, max(0.012 - inset, 0.003), 3)
		ring = []
		for x, z in pts:
			y = surf(x, cz + z)
			if sink:   # the edge goes down to the cloth, so the patch never floats
				y = max(min(y, (cloth(x, cz + z) or y) - 0.002), y - 0.02)
			ring.append(B.bm.verts.new((x, y, cz + z)))
		rings.append(ring)
	mid = B.bm.verts.new((0, surf(0, cz), cz))
	n, field = len(rings[0]), []
	for k in range(3):
		for i in range(n):
			j = (i + 1) % n
			f = B.bm.faces.new((rings[k][i], rings[k][j], rings[k + 1][j], rings[k + 1][i]))
			if k == 2:
				field.append(f)
	field += [B.bm.faces.new((rings[3][i], rings[3][(i + 1) % n], mid)) for i in range(n)]
	vs = [v for r in rings for v in r] + [mid]
	_outward(B, vs, lambda c: Vector((0, -1, cz)))
	B.part(vs, "Torso", "webbing")
	B.retex(field, "band")
	for f in field:
		f.smooth = True
		for l in f.loops:
			l[B.col] = (0.0, 1.0, 0.0, 1.0)   # as Builder.mark, on the field only: the hem stays webbing
	for z0 in (-0.36, -0.06):
		_chevron(B, surf, cz + z0 * h, w * 0.17, h * 0.2, h * 0.13)


def _chevron(B, surf, z, half, rise, thick):
	"""One dark chevron, point up, just proud of the patch."""
	vs = [B.bm.verts.new((x, surf(x, z + dz) + 0.0016, z + dz)) for x, dz in
		((-half, 0), (0, rise), (half, 0), (-half, thick), (0, rise + thick), (half, thick))]
	for i in (0, 1):
		B.bm.faces.new((vs[i], vs[i + 1], vs[i + 4], vs[i + 3]))
	_outward(B, vs, lambda c: Vector((0, -1, z)))
	B.part(vs, "Torso", "webbing")
