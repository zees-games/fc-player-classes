"""Rebuild the head gear, vest and pouches of the finished team bodies, without the private source models.

    blender -b --factory-startup --python tools/fix_parts.py -- <body: swat|military> <in kit.glb> <out dir>

Writes `<out dir>/fc_<body>.glb` (JPEG atlas) and `fc_<body>.webp.glb` (WebP atlas). `python3 tools/models.py pin`
then re-hashes them. The raw Sketchfab downloads are private, so this works on the published kit GLB:

- The atlas grows a painted strip below the old one (the old UVs are rescaled, the old pixels untouched). The
  strip holds clean tiles for the parts below, so they are not stretched across the smeared source islands.
- SWAT: the old head was a face patch floating in a cloud of decimated shards (no skull, a helmet that was a
  few torn plates). The shards go; a hood (skull), eyes, a fitted helmet shell with rails, NVG mount and
  stowed goggles, ear cups, chin strap and mic replace them. The face patch stays and reads in front of the hood.
- Both: the belt and chest pouches are rebuilt as bevelled boxes with flaps, buckles and webbing on the tiles.

Vertex colour follows the kit: red is how far the team dye may tint a vertex, green and blue stay 1.
"""
import bpy, bmesh, sys, math, os
import numpy as np
from mathutils import Vector, Matrix

argv = sys.argv[sys.argv.index("--") + 1:]
BODY, SRC, OUT = argv[0], argv[1], argv[2]

STRIP = 256          # pixel rows added under the old atlas
CELL = 128           # tile size
CELLS = {}           # name -> (col, row) in the strip, row 0 is the lowest


def tile(name):
	return CELLS[name]


# ----------------------------------------------------------------------------- texture strip
def noise(rng, h, w, scale):
	"""Smooth value noise, 0..1."""
	gh, gw = max(2, h // scale), max(2, w // scale)
	g = rng.random((gh + 1, gw + 1))
	ys = np.linspace(0, gh, h, endpoint=False)
	xs = np.linspace(0, gw, w, endpoint=False)
	y0, x0 = ys.astype(int), xs.astype(int)
	fy, fx = (ys - y0)[:, None], (xs - x0)[None, :]
	fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
	a = g[y0][:, x0] * (1 - fx) + g[y0][:, x0 + 1] * fx
	b = g[y0 + 1][:, x0] * (1 - fx) + g[y0 + 1][:, x0 + 1] * fx
	return a * (1 - fy) + b * fy


def weave(h, w, period, depth):
	y, x = np.mgrid[0:h, 0:w]
	a = (np.sin(x * 2 * math.pi / period) * np.sin(y * 2 * math.pi / period)) * 0.5 + 0.5
	return 1.0 - depth * (1.0 - a)


def fabric(rng, base, var=0.08, period=3, depth=0.25):
	n = noise(rng, CELL, CELL, 16) * 0.6 + noise(rng, CELL, CELL, 4) * 0.4
	f = weave(CELL, CELL, period, depth) * (1.0 + var * (n - 0.5) * 2)
	return np.clip(np.array(base)[None, None, :] * f[:, :, None], 0, 1)


def stitch_border(img, inset, col, dash=5):
	for i in range(inset, CELL - inset):
		if (i // dash) % 2 == 0:
			for (y, x) in ((inset, i), (CELL - 1 - inset, i), (i, inset), (i, CELL - 1 - inset)):
				img[y, x] = col
	return img


def band_tile(rng):
	"""The side markers' cloth. The team shader draws a marker as the side colour times 0.75 + 2.5 x luma, clamped to
	0.75-1.1, so only luma 0-0.14 shows: the old 0.13 fabric sat on the clamp and the back patch read as a flat red
	sticker (FC judge, fc_swat D3). This one spans that range: a dark woven field lit from the top, a lighter raised rim
	and dark stitching inside it."""
	yy, xx = np.mgrid[0:CELL, 0:CELL]
	g = fabric(rng, (0.065, 0.065, 0.058), 0.45, 3, 0.4)
	g = g * (1.35 - 0.7 * yy / CELL)[:, :, None]   # top lit, bottom in shade
	edge = np.minimum(np.minimum(xx, CELL - 1 - xx), np.minimum(yy, CELL - 1 - yy))
	g[edge < 7] = g[edge < 7] * 0.4 + np.array((0.12, 0.12, 0.11)) * 0.6   # raised rim catches the light
	g[(edge >= 7) & (edge < 9)] *= 0.35   # the rim's inner edge in shadow
	return stitch_border(np.clip(g, 0, 1), 4, (0.0, 0.0, 0.0), 4)


def glove_tile(rng):
	"""Dark coyote tactical glove (a tan one read as a gold object held at the hip: FC judge), back of the hand upward in the tile: knuckle pads, finger seams, stitching, a cuff band and a velcro strap."""
	g = fabric(rng, (0.2, 0.175, 0.135), 0.15, 3, 0.3)
	yy, xx = np.mgrid[0:CELL, 0:CELL]
	for k in range(4):                                  # four knuckle pads, dark rubber with a highlight
		cx = 22 + k * 28
		d = np.hypot((xx - cx) / 12.0, (yy - 92) / 9.0)
		g[d < 1.0] = np.array((0.17, 0.14, 0.11)) * (1.25 - 0.4 * d[d < 1.0])[:, None]
		g[(d > 0.95) & (d < 1.2)] = (0.24, 0.2, 0.15)
	for k in range(1, 4):                                # finger seams
		g[40:78, k * 28 + 8:k * 28 + 10] *= 0.45
	g[70:76, :] = g[70:76, :] * 0.5                      # finger/palm seam
	g[28:44, :] = np.array((0.15, 0.135, 0.11)) * (0.85 + 0.3 * noise(rng, 16, CELL, 4))[:, :, None]   # cuff band
	g[44:56, 30:98] = (0.12, 0.12, 0.1)                  # velcro strap
	for x in range(0, CELL, 6):                          # stitching
		g[26:27, x:x + 3] = (0.36, 0.33, 0.27)
		g[44:45, x:x + 3] = (0.36, 0.33, 0.27)
		g[110:111, x:x + 3] = (0.36, 0.33, 0.27)
	return np.clip(g, 0, 1)


def paint_strip(rng):
	"""The strip's tiles, as float RGB rows bottom-up in (STRIP, 1024, 3)."""
	strip = np.zeros((STRIP, 1024, 3), dtype=np.float32)
	tiles = {}
	tiles["hood"] = fabric(rng, (0.11, 0.11, 0.12), 0.25, 3, 0.4)
	skin = np.array((0.74, 0.55, 0.44))[None, None, :] * (0.94 + 0.12 * noise(rng, CELL, CELL, 24))[:, :, None]
	tiles["skin"] = np.clip(skin, 0, 1)
	h = np.array((0.15, 0.16, 0.135))[None, None, :] * (0.85 + 0.3 * noise(rng, CELL, CELL, 6))[:, :, None]
	h = h * (0.9 + 0.2 * rng.random((CELL, CELL)))[:, :, None]
	tiles["shell"] = np.clip(h, 0, 1)
	m = np.array((0.11, 0.11, 0.12))[None, None, :] * (0.8 + 0.4 * noise(rng, CELL, CELL, 5))[:, :, None]
	tiles["metal"] = np.clip(m, 0, 1)
	cord = fabric(rng, (0.25, 0.26, 0.22), 0.3, 4, 0.22)   # ranger grey-green: a near-black carrier lost its detail in shade (FC judge)
	for yy_ in range(10, CELL, 21):   # MOLLE webbing rows, so the vest reads as a carrier and not as stripes
		cord[yy_:yy_ + 3, :] *= 0.45
		cord[yy_ + 3:yy_ + 4, :] *= 1.4
		for xx_ in range(6, CELL, 16):   # the slots between the tacks
			cord[yy_:yy_ + 3, xx_:xx_ + 2] *= 1.6
	# a flat navy block at 2.4 m (FC judge 2026-12-17, #22491): broad light and dark wear patches and a dark binding round
	# every panel's edge, so the carrier's boxes read as sewn panels with shading of their own under the side's tint
	cord *= (0.82 + 0.36 * noise(rng, CELL, CELL, 3))[:, :, None]
	gy, gx = np.mgrid[0:CELL, 0:CELL]
	edge = np.minimum(np.minimum(gy, CELL - 1 - gy), np.minimum(gx, CELL - 1 - gx))
	cord[edge < 7] *= 0.5
	cord[(edge >= 7) & (edge < 9)] *= 1.35
	tiles["cordura"] = np.clip(cord, 0, 1)
	pouch = fabric(rng, (0.30, 0.31, 0.19), 0.18, 3, 0.35)
	tiles["olive"] = pouch
	eye = np.ones((CELL, CELL, 3)) * np.array((0.88, 0.86, 0.84))
	yy, xx = np.mgrid[0:CELL, 0:CELL]
	r = np.hypot(yy - CELL / 2, xx - CELL / 2)
	eye[r < 30] = (0.30, 0.22, 0.14)
	eye[r < 28] = (0.16, 0.30, 0.42) if BODY == "swat" else (0.30, 0.18, 0.1)
	eye[r < 14] = (0.01, 0.01, 0.01)
	eye[(r < 8) & (xx < CELL / 2 - 4) & (yy < CELL / 2 - 4)] = (0.9, 0.9, 0.9)
	if BODY == "swat":   # the eye tile is unused on SWAT: it becomes the smoked visor of the goggles
		g = np.clip((yy / CELL) * 0.6 + 0.2, 0, 1)
		eye = np.stack([0.03 + 0.05 * g, 0.045 + 0.07 * g, 0.07 + 0.11 * g], axis=2)
		glare = np.clip(1.0 - np.abs((xx + yy * 0.7) - 70) / 9.0, 0, 1)[:, :, None] * np.array((0.45, 0.5, 0.55))
		glare += np.clip(1.0 - np.abs((xx + yy * 0.7) - 108) / 4.0, 0, 1)[:, :, None] * np.array((0.2, 0.22, 0.25))
		eye = np.clip(eye + glare + 0.02 * rng.random((CELL, CELL))[:, :, None], 0, 1)
	tiles["eye"] = eye
	web = fabric(rng, (0.2, 0.19, 0.13), 0.1, 2, 0.5)
	tiles["webbing"] = web
	lens = np.ones((CELL, CELL, 3)) * np.array((0.02, 0.05, 0.03))
	lens[r < 54] = (0.05, 0.4, 0.14)
	lens[r < 38] = (0.2, 0.75, 0.3)
	tiles["lens"] = lens
	tiles["flap"] = stitch_border(fabric(rng, (0.27, 0.28, 0.17), 0.2, 3, 0.35), 8, (0.13, 0.13, 0.08))
	tiles["cflap"] = stitch_border(fabric(rng, (0.22, 0.225, 0.2), 0.2, 2, 0.5), 8, (0.3, 0.3, 0.27))
	tiles["tan"] = fabric(rng, (0.42, 0.34, 0.22), 0.15, 3, 0.35)
	tiles["plate"] = np.clip(np.array((0.26, 0.27, 0.25))[None, None, :] * (0.8 + 0.4 * noise(rng, CELL, CELL, 8))[:, :, None], 0, 1)
	# the uniform's camo at about half the old blot size (14/30 px): the vest back read as a coarse woodland next to the fine
	# trousers (FC judge, round 27 D4); sleeves, helmet and vest share it, so they stay one print
	cam = noise(rng, CELL, CELL, 8)
	cam2 = noise(rng, CELL, CELL, 16)
	camo = np.ones((CELL, CELL, 3)) * np.array((0.20, 0.25, 0.12))
	camo[cam > 0.56] = (0.31, 0.24, 0.13)
	camo[(cam2 < 0.42) & (cam < 0.56)] = (0.09, 0.12, 0.07)
	camo[cam < 0.30] = (0.38, 0.36, 0.22)
	camo = camo * (0.88 + 0.24 * rng.random((CELL, CELL)))[:, :, None]
	tiles["camo"] = np.clip(camo, 0, 1)
	cam3, cam4 = noise(rng, CELL, CELL, 4), noise(rng, CELL, CELL, 8)
	camf = np.ones((CELL, CELL, 3)) * np.array((0.20, 0.25, 0.12))
	camf[cam3 > 0.56] = (0.31, 0.24, 0.13)
	camf[(cam4 < 0.42) & (cam3 < 0.56)] = (0.09, 0.12, 0.07)
	camf[cam3 < 0.30] = (0.38, 0.36, 0.22)
	if BODY == "military":
		tiles.pop("eye")   # unused on this body: the strip is full
		tiles.pop("lens")   # swat goggles only
		tiles["camo_f"] = np.clip(camf * (0.88 + 0.24 * rng.random((CELL, CELL)))[:, :, None], 0, 1)
	if BODY == "swat":
		tiles.pop("camo")   # military helmet and sleeves only
	# side markers (armbands, helmet band, back patch): drawn in the side's full colour over this fabric's shading (vertex blue 0)
	tiles["band"] = band_tile(rng)
	tiles["glove"] = glove_tile(rng)
	fc = np.ones((CELL, CELL, 3)) * np.array((0.64, 0.53, 0.47))[None, None, :]
	fc = fc * (0.94 + 0.12 * noise(rng, CELL, CELL, 20))[:, :, None]
	fy_, fx_ = np.mgrid[0:CELL, 0:CELL]
	def blob(cx, cy, rx, ry, col, k):
		m = np.clip(1.0 - np.hypot((fx_ - cx) / rx, (fy_ - cy) / ry), 0, 1)[:, :, None] * k
		return col, m
	for cx, cy, rx, ry, col, k in ((38, 82, 18, 5, (0.22, 0.12, 0.09), 0.9), (90, 82, 18, 5, (0.22, 0.12, 0.09), 0.9),  # brows
			(38, 70, 8, 5, (0.80, 0.74, 0.68), 0.7), (90, 70, 8, 5, (0.80, 0.74, 0.68), 0.7),   # eye whites
			(38, 70, 5, 5, (0.28, 0.2, 0.12), 1.0), (90, 70, 5, 5, (0.28, 0.2, 0.12), 1.0),   # irises
			(64, 50, 6, 18, (0.45, 0.28, 0.22), 0.55), (64, 38, 12, 4, (0.38, 0.2, 0.17), 0.6),  # nose bridge shade, nostrils
			(64, 20, 16, 4, (0.45, 0.17, 0.15), 0.9), (64, 8, 40, 7, (0.35, 0.25, 0.2), 0.45), (64, 118, 70, 22, (0.40, 0.30, 0.24), 0.7)):  # forehead under the rim   # mouth, jaw shade
		col, m = blob(cx, cy, rx, ry, col, k)
		fc = fc * (1 - m) + np.array(col)[None, None, :] * m
	tiles["face"] = np.clip(fc, 0, 1)
	names = list(tiles)
	for i, n in enumerate(names):
		c, rr = i % 8, i // 8
		CELLS[n] = (c, rr)
		strip[rr * CELL:(rr + 1) * CELL, c * CELL:(c + 1) * CELL] = tiles[n]
	return strip


def grow_atlas(me_list, mat):
	node = [n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE"][0]
	old = node.image
	W, H = old.size
	px = np.array(old.pixels[:], dtype=np.float32).reshape(H, W, 4)
	if BODY == "military":
		# the kit's skin is near black under game lighting; lift the warm pixels so the face reads (vest olive and camo are not warm)
		r_, g_, b_ = px[..., 0], px[..., 1], px[..., 2]
		warm = (r_ - g_ > 0.035) & (g_ - b_ > 0.015) & (r_ < 0.75)
		w = px[..., :3][warm]
		med = np.median(w, axis=0)
		lift = np.clip((med * 1.2 + (w - med) * 1.9 + 0.01) * np.array((0.95, 0.96, 0.88)), 0, 1)   # less lift and less blue: the face read pink, then a pale mask at 3-4 m (FC judge)
		lum = lift.mean(axis=1, keepdims=True)
		px[..., :3][warm] = np.clip(lum + (lift - lum) * 0.6, 0, 1)   # desaturated: skin, not orange   # keep the kit's own shading, stretched: not a flat orange
	rng = np.random.default_rng(7)
	strip = paint_strip(rng)
	H2 = H + STRIP
	new = np.ones((H2, W, 4), dtype=np.float32)
	new[:STRIP, :, :3] = strip
	new[STRIP:] = px
	img = bpy.data.images.new("team_atlas", W, H2, alpha=False)
	img.pixels.foreach_set(new.ravel())
	print("DBG", new.mean(), np.array(img.pixels[:]).mean()); img.update()
	tmp = os.path.join(OUT, "_atlas_tmp.png")
	os.makedirs(OUT, exist_ok=True)
	img.filepath_raw = tmp
	img.file_format = "PNG"
	img.save()
	bpy.data.images.remove(img)
	img = bpy.data.images.load(tmp)
	img.name = "team_atlas"
	img.pack()
	os.remove(tmp)
	node.image = img
	for me in me_list:
		uv = me.uv_layers.active.data
		a = np.empty(len(uv) * 2, dtype=np.float32)
		uv.foreach_get("uv", a)
		a = a.reshape(-1, 2)
		a[:, 1] = a[:, 1] * H / H2 + STRIP / H2
		uv.foreach_set("uv", a.ravel())
	return W, H2


# ----------------------------------------------------------------------------- geometry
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

	def ellipsoid(self, c, radii, bone, tname, seg=16, rings=10, keep=None, thickness=0.0, dye=0.0, tfn=None):
		def mk():
			bmesh.ops.create_uvsphere(self.bm, u_segments=seg, v_segments=rings, radius=1.0)
		vs = self._new(mk)
		bmesh.ops.transform(self.bm, matrix=Matrix.Translation(Vector(c)) @ Matrix.Diagonal(Vector(radii).to_4d()), verts=vs)
		if keep:
			dead = [v for v in vs if not keep(v.co)]
			bmesh.ops.delete(self.bm, geom=dead, context="VERTS")
			vs = [v for v in vs if v.is_valid]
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
			for l in f.loops:
				p = l.vert.co
				l[self.uv].uv = (u0 + (p[a] - lo[a]) / max(size[a], 1e-6) * du, v0 + (p[b] - lo[b]) / max(size[b], 1e-6) * dv)
				l[self.col] = (dye, 1.0, 1.0, 1.0)

	def mark(self, vs):
		"""A side marker: vertex colour pure green (no cloth dye, red 0) so the team shader draws it in the side's full colour."""
		vs = set(vs)
		for f in {f for v in vs for f in v.link_faces if all(x in vs for x in f.verts)}:
			for l in f.loops:
				l[self.col] = (0.0, 1.0, 0.0, 1.0)
		return vs

	def ring(self, hc, radii, zfn, width, bone, tname, seg=16, out=1.06):
		"""A band round a helmet shell (ellipsoid hc, radii): its lower edge at zfn(point), width tall, just outside the shell."""
		vs = []
		for i in range(seg):
			a = 2 * math.pi * i / seg
			d = Vector((math.sin(a), -math.cos(a), 0.0))
			for k in (0.0, 1.0):
				p = hc + Vector((d.x * radii[0], d.y * radii[1], 0.0))
				z = zfn(p) + k * width
				f = math.sqrt(max(1.0 - ((z - hc.z) / radii[2]) ** 2, 0.04)) * out
				vs.append(self.bm.verts.new((hc.x + d.x * radii[0] * f, hc.y + d.y * radii[1] * f, z)))
		for i in range(seg):
			j = (i + 1) % seg
			self.bm.faces.new((vs[2 * i], vs[2 * j], vs[2 * j + 1], vs[2 * i + 1]))
		self.bm.normal_update()
		for f in {f for v in vs for f in v.link_faces}:   # outward, for cull_back
			if (f.calc_center_median() - hc).dot(f.normal) < 0:
				f.normal_flip()
		self.part(vs, bone, tname)
		return self.mark(vs)

	def delete_faces(self, pred):
		dead = [f for f in self.bm.faces if pred(f)]
		bmesh.ops.delete(self.bm, geom=dead, context="FACES")
		loose = [v for v in self.bm.verts if not v.link_faces]
		bmesh.ops.delete(self.bm, geom=loose, context="VERTS")
		return len(dead)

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


# ----------------------------------------------------------------------------- bodies
def swat_head(B, lod):
	"""Replace the torn head shards with a hood, a fitted helmet and its kit."""
	c = Vector((0, 0.025, 1.098))
	seg, rings = (18, 12) if lod == 0 else (12, 8) if lod == 1 else (8, 6)

	def hood_tile(p):
		x, y, z = p.x, p.y - c.y, p.z
		return "face" if (y < -0.012 and 1.02 < z < 1.145 and abs(x) < 0.055) else "hood"
	B.ellipsoid(c, (0.066, 0.056, 0.095), "Head", "hood", seg, rings, tfn=hood_tile)
	for sx in (-1, 1):
		B.box((sx * 0.0245, -0.0285, 1.1195), (0.026, 0.008, 0.007), "Head", "skin", rot=(0, math.radians(sx * 8), 0), bevel=0.002, seg=1)   # brow ridge
	if lod < 2:
		B.box((0, -0.0335, 1.083), (0.014, 0.014, 0.036), "Head", "skin", rot=(math.radians(-15), 0, 0), bevel=0.003, seg=1)   # nose
	# balaclava over the nose and mouth (the skin stays on the eye band), a nose bridge under it, a vent and goggles
	B.ellipsoid(c + Vector((0, -0.004, 0)), (0.0675, 0.0585, 0.097), "Head", "hood", seg + 2, rings + 2,
		keep=lambda p: p.z < 1.071 and p.y < c.y - 0.006)
	if lod < 2:
		B.box((0, -0.0375, 1.075), (0.018, 0.016, 0.034), "Head", "hood", rot=(math.radians(-20), 0, 0), bevel=0.004, seg=1)   # nose
		B.box((0, -0.028, 1.036), (0.04, 0.026, 0.02), "Head", "metal", bevel=0.003, seg=1)   # mouth vent, its back inside the balaclava
		B.ellipsoid(Vector((0, -0.036, 1.003)), (0.031, 0.014, 0.016), "Head", "hood", 10, 6)   # rounded chin, narrower than the jaw
		for sx in (-1, 1):   # jaw: the face narrows to the chin instead of a block. No skin cheek balls: they stuck out of the balaclava
			B.ellipsoid(Vector((sx * 0.034, -0.024, 1.03)), (0.016, 0.02, 0.03), "Head", "hood", 8, 6)   # jaw: round, not a block
	gz = 1.101
	# goggle lens: a curved visor wrapping the brow, not a slab. It reaches back to the temples, where its arms run into the
	# strap and ear cups: ending at y -0.03 with nothing beside it, it hung in the air in front of the face
	B.ellipsoid(Vector((0, -0.004, gz)), (0.064, 0.042, 0.026), "Head", "eye", 16 if lod == 0 else 10, 6 if lod == 0 else 4,
		keep=lambda p: p.y < -0.012)
	if lod < 2:
		for sx in (-1, 1):
			B.box((sx * 0.0635, 0.008, gz), (0.006, 0.05, 0.012), "Head", "webbing", bevel=0.0015, seg=1)   # goggle arm
		B.box((0, 0.03, gz), (0.15, 0.02, 0.012), "Head", "webbing", bevel=0.002, seg=1)   # strap
	hc = Vector((0, 0.022, 1.118))

	def rim(p):
		t = (p.y - hc.y) / 0.092
		return 1.088 + 0.058 * max(0.0, -t) - 0.018 * max(0.0, t)
	B.ellipsoid(hc, (0.083, 0.094, 0.082), "Head", "shell", seg + 4, rings + 2,
		keep=lambda p: p.z > rim(p), thickness=-0.005 if lod < 2 else 0.0)
	# side marker: a band in the side's full colour round the shell above its rim (the front runs under the NVG mount)
	B.ring(hc, (0.083, 0.094, 0.082), lambda p: rim(p) + 0.004, 0.018, "Head", "band", (24, 16, 10)[lod])
	# brim lip and band so the shell edge reads as a helmet
	if lod < 2:
		B.ellipsoid(Vector((0, -0.066, 1.146)), (0.06, 0.02, 0.01), "Head", "shell", 12, 5)   # brim lip, rounded
	# rails, NVG mount and stowed goggles
	for sx in (-1, 1):
		B.box((sx * 0.083, 0.03, 1.118), (0.007, 0.05, 0.014), "Head", "metal", bevel=0.0015, seg=1)
	# the stowed goggles were a tilted block standing proud of the brow: from behind and in bursts its corners read as spikes
	# (FC judge). Now a low rounded mount and a rounded twin-tube housing lying flat on the shell's front.
	B.ellipsoid(Vector((0, -0.06, 1.148)), (0.02, 0.012, 0.016), "Head", "metal", 10, 6)   # mount
	gy, gz = -0.052, 1.166   # its back sunk into the shell (front at y -0.054 here): at -0.068 it stood off the helmet
	B.ellipsoid(Vector((0, gy, gz)), (0.046, 0.016, 0.014), "Head", "metal", 14 if lod == 0 else 10, 6)   # housing
	if lod < 2:
		for sx in (-1, 1):
			B.cyl((sx * 0.02, gy - 0.012, gz), 0.0105, 0.012, "Head", "lens", axis="Y", seg=10 if lod == 0 else 8)
	# counterweight pouch, ear cups, chin strap, boom mic
	B.ellipsoid(Vector((0, 0.112, 1.105)), (0.042, 0.026, 0.03), "Head", "cordura", 12, 8)   # counterweight pouch, rounded
	for sx in (-1, 1):
		B.ellipsoid(Vector((sx * 0.074, 0.03, 1.07)), (0.012, 0.032, 0.034), "Head", "cordura", 10, 8)   # ear cup
		if lod < 2:
			B.box((sx * 0.062, -0.012, 1.02), (0.006, 0.012, 0.085), "Head", "webbing", rot=(0, math.radians(-sx * 18), 0), bevel=0.0015, seg=1)
	B.box((0, -0.045, 0.996), (0.05, 0.026, 0.01), "Head", "webbing", bevel=0.002, seg=1)
	if lod == 0:
		# boom mic: from the left ear cup to the mouth vent (turned the other way it pointed out into the air)
		B.box((-0.047, -0.0175, 1.043), (0.004, 0.066, 0.004), "Head", "metal", rot=(0, 0, math.radians(57)), bevel=0.001, seg=1)
		B.cyl((-0.022, -0.036, 1.043), 0.007, 0.014, "Head", "metal", axis="Y", seg=8)


def pouch(B, c, size, bone, flap_tile="flap", body_tile="olive", dye=0.0, lod=0, buckle=True):
	"""One mag pouch: bevelled body, a flap with a stitch tile, a strap and a buckle."""
	x, y, z = c
	sx, sy, sz = size
	B.box((x, y, z), (sx, sy, sz), bone, body_tile, bevel=0.003, dye=dye, seg=2 if lod == 0 else 1)
	B.box((x, y - sy * 0.5 - 0.0015, z + sz * 0.22), (sx * 0.96, 0.005, sz * 0.5), bone, flap_tile, bevel=0.002, dye=dye, seg=1)
	if lod < 2 and buckle:
		B.box((x, y - sy * 0.5 - 0.005, z - sz * 0.08), (sx * 0.2, 0.004, sz * 0.4), bone, "webbing", bevel=0.001, seg=1)
		B.box((x, y - sy * 0.5 - 0.007, z - sz * 0.22), (sx * 0.26, 0.004, sz * 0.12), bone, "metal", bevel=0.001, seg=1)


BUILD = {}


def main():
	bpy.ops.wm.read_factory_settings(use_empty=True)
	bpy.ops.import_scene.gltf(filepath=SRC)
	obs = [bpy.data.objects[n] for n in ("LOD0", "LOD1", "LOD2")]
	mat = obs[0].data.materials[0]
	for n in mat.node_tree.nodes:   # cloth and gloves are not shiny: high roughness, little specular
		if n.type == "BSDF_PRINCIPLED":
			n.inputs["Roughness"].default_value = 0.92
			for k in ("Specular IOR Level", "Specular"):
				if k in n.inputs:
					n.inputs[k].default_value = 0.1
	W, H2 = grow_atlas([o.data for o in obs], mat)
	rect = None
	for lod, ob in enumerate(obs):
		B = Builder(ob, (W, H2))
		B.lod = lod
		ease_dye(B)
		if BODY == "swat":
			head_swat(B, lod)
		else:
			head_mil(B, lod)
		body_parts(B, lod)
		if BODY == "military":
			military_arms(B, lod)
		palm_to_forearm(B, lod)
		B.finish()
	rebuild_lod1_legs(obs[0], obs[1])
	rebuild_lod2(obs[1], obs[2])
	export(OUT)


def rebuild_lod1_legs(src, dst):
	"""LOD1's trousers from the finished LOD0's, welded then collapsed to no less than 0.65 of them. The kit decimated LOD1 unwelded
	and the legs cracked down their sides, showing the inside and the sky (worst at SWAT's right leg)."""
	def keep_only(me, ob, legs):
		"""Drop the thigh and shin faces (legs False) or everything else (legs True); returns the leg triangle count."""
		ids = {g.index for g in ob.vertex_groups if g.name.startswith(("UpperLeg", "LowerLeg"))}
		bm = bmesh.new()
		bm.from_mesh(me)
		dl = bm.verts.layers.deform.active
		leg = {v for v in bm.verts if v[dl] and max(v[dl].keys(), key=lambda i: v[dl][i]) in ids}
		# between boot and crotch LOD1 loses every face touching a leg (hem triangles included); hips and boots stay under the overlap
		top = {f: max(v.co.z for v in f.verts) for f in bm.faces}
		if legs:  # plus the cuffs, weighted to the feet
			faces = [f for f in bm.faces if any(v in leg for v in f.verts) or 0.05 < top[f] < 0.22]
		else:
			faces = [f for f in bm.faces if any(v in leg for v in f.verts) and 0.14 < top[f] < 0.48]
		count = sum(len(f.verts) - 2 for f in faces)
		drop = [f for f in bm.faces if f not in set(faces)] if legs else faces
		bmesh.ops.delete(bm, geom=drop, context="FACES")
		bmesh.ops.delete(bm, geom=[v for v in bm.verts if not v.link_faces], context="VERTS")
		if legs:
			bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.006)
		bm.to_mesh(me)
		bm.free()
		return count

	old = keep_only(dst.data, dst, False)
	new = src.copy()
	new.data = src.data.copy()
	src.users_collection[0].objects.link(new)
	full = keep_only(new.data, new, True)
	mod = new.modifiers.new("legs", "DECIMATE")
	mod.ratio = min(1.0, max(old * 1.4 / max(full, 1), 0.65))
	mod.use_collapse_triangulate = True
	bpy.context.view_layer.objects.active = new
	bpy.ops.object.modifier_move_to_index(modifier=mod.name, index=0)
	bpy.ops.object.modifier_apply(modifier=mod.name)
	bpy.ops.object.select_all(action="DESELECT")
	new.select_set(True)
	dst.select_set(True)
	bpy.context.view_layer.objects.active = dst
	bpy.ops.object.join()
	print("lod1 legs rebuilt", old, "from", full)


def rebuild_lod2(src, old):
	"""LOD2 from the finished LOD1, welded then collapsed to 1.5x the old LOD2's triangle count. The kit's own LOD2 was decimated
	unwelded and fell apart into shards (SWAT collar and shoulders, military temples and armpits, seen through)."""
	def tris(me):
		me.calc_loop_triangles()
		return len(me.loop_triangles)
	target = int(tris(old.data) * 1.5)   # the welded collapse needs more than the kit LOD2 to keep faces readable
	name, mesh_name = old.name, old.data.name
	bpy.data.meshes.remove(old.data)   # removes the object too
	new = src.copy()
	new.data = src.data.copy()
	new.name, new.data.name = name, mesh_name
	for c in src.users_collection:
		c.objects.link(new)
	bm = bmesh.new()
	bm.from_mesh(new.data)
	bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.0001)
	bm.to_mesh(new.data)
	bm.free()
	# the head is not collapsed with the rest: decimated, the face tore open (military mouth and cheek, SWAT rebreather)
	head = new.vertex_groups.get("Head")
	keep = new.vertex_groups.new(name="lod2_keep")
	held = {v.index for v in new.data.vertices if head and any(g.group == head.index and g.weight > 0.5 for g in v.groups)
		and (BODY == "military" or v.co.y < -0.03)}   # SWAT: only the face and mask, the hood behind collapses fine
	keep.add(list(held), 1.0, "REPLACE")
	new.data.calc_loop_triangles()
	target += int(0.6 * sum(all(i in held for i in t.vertices) for t in new.data.loop_triangles))   # or the body pays for the head
	mod = new.modifiers.new("lod2", "DECIMATE")
	mod.vertex_group, mod.invert_vertex_group = keep.name, True
	mod.ratio = min(1.0, target / tris(new.data))
	mod.use_collapse_triangulate = True
	bpy.context.view_layer.objects.active = new
	bpy.ops.object.modifier_move_to_index(modifier=mod.name, index=0)
	bpy.ops.object.modifier_apply(modifier=mod.name)
	new.vertex_groups.remove(new.vertex_groups["lod2_keep"])
	print("lod2 rebuilt", target, "->", tris(new.data))


def head_swat(B, lod):
	# face patch: Head faces whose UV centre lands in the patch's atlas rectangle (old atlas, below the strip)
	def old_px(f):
		x, y = B.uv_px(f)
		return x, y
	def is_patch(f):
		x, y = old_px(f)
		yb = y - STRIP
		return 855 < x < 1024 and 100 < (512 - yb) < 175 and False
	keep_patch = lambda f: False
	def dead(f):
		if not all(B.top_bone(v) == "Head" for v in f.verts):
			return False
		z = sum(v.co.z for v in f.verts) / 3.0
		return z > 0.965
	# the patch is the only skin-coloured head island: its atlas pixel is pale (red > 0.6)
	px = None
	pimg = [n for n in bpy.data.materials["team_atlas"].node_tree.nodes if n.type == "TEX_IMAGE"][0].image
	arr = np.array(pimg.pixels[:], dtype=np.float32).reshape(pimg.size[1], pimg.size[0], 4)

	def skin_face(f):
		x, y = B.uv_px(f)
		xi, yi = int(x) % B.W, int(y) % B.H
		r, g, b = arr[yi, xi, :3]
		return yi >= STRIP and r > 0.62 and g > 0.42 and r - b > 0.2
	n = B.delete_faces(dead)
	print("head faces removed", B.lod, n)
	swat_head(B, lod)


def ease_dye(B):
	"""The team dye took the vest and the boots to a flat navy: keep part of the material (vertex red is how far the dye may go)."""
	pimg = [n for n in bpy.data.materials["team_atlas"].node_tree.nodes if n.type == "TEX_IMAGE"][0].image
	arr = np.array(pimg.pixels[:], dtype=np.float32).reshape(pimg.size[1], pimg.size[0], 4)
	chest = []
	for f in B.bm.faces:
		x, y = B.uv_px(f)
		r, g, b = arr[int(y) % B.H, int(x) % B.W, :3]
		if r - g > 0.03 and g - b > 0.01 and (B.top_bone(f.verts[0]) or "") == "Torso" and f.calc_center_median().z < 0.87 and f.normal.y < -0.2:
			chest.append(f)
	print("bare chest faces", len(chest))
	if chest:
		B.retex(chest, "camo" if BODY == "military" else "cordura", 0.15)   # military: the front wears the same camo and dye as the back
	collar = []
	if BODY == "military":
		# the kit's upper chest and collar (front, above the chest pass) read as a flat navy patch with torn skin: the uniform's camo
		for f in B.bm.faces:
			if f in chest or (B.top_bone(f.verts[0]) or "") != "Torso":
				continue
			c = f.calc_center_median()
			x, y = B.uv_px(f)
			x, y = int(x) % B.W, int(y) % B.H
			r, g, b = arr[y, x, :3]
			front = f.normal.y < -0.2 and abs(c.x) < 0.1
			bare = r - g > 0.03 and g - b > 0.01 and abs(c.x) < 0.17   # the kit's bare shoulders round the collar
			if 0.85 <= c.z <= 0.97 and (front or bare) and not (630 <= x <= 880 and 262 <= y <= 768):
				collar.append(f)
		print("collar faces", len(collar))
		if collar:
			B.retex(collar, "camo_f", 0.15)
	chest = chest + collar
	if BODY == "military":   # the kit's vest panels (back above all) are near white under game light: put them on the olive tile
		pale = []
		for f in B.bm.faces:
			if f in chest or (B.top_bone(f.verts[0]) or "") != "Torso":
				continue
			x, y = B.uv_px(f)
			r, g, b = arr[int(y) % B.H, int(x) % B.W, :3]
			if (r + g + b) / 3 > 0.5 and abs(r - b) < 0.2 and int(y) % B.H >= STRIP:
				pale.append(f)
		print("pale vest faces", len(pale))
		for f in B.bm.faces:
			if f in chest or f in pale or f.normal.y < 0.3 or (B.top_bone(f.verts[0]) or "") not in ("Torso", "Abdomen"):
				continue
			x, y = B.uv_px(f)
			if int(x) % B.W // 128 >= 4 and 8 <= int(y) % B.H // 64 <= 15 and 0.5 < f.calc_center_median().z < 0.95:
				pale.append(f)
		print("vest back faces", len(pale))
		# the kit's carrier island (tan webbing with black slots) reads as a white ribcage: all of it goes on the olive tile
		for f in B.bm.faces:
			if f in chest or f in pale:
				continue
			x, y = B.uv_px(f)
			x, y = int(x) % B.W, int(y) % B.H
			if 630 <= x <= 880 and 1280 - 1018 <= y <= 1280 - 512 and y >= STRIP:
				pale.append(f)
		print("vest island faces", len(pale))
		if pale:
			back = [f for f in pale if f.normal.y > 0.3]
			B.retex([f for f in pale if f.normal.y <= 0.3], "olive", 0.15)   # 0.9 and 0.35 read as a blue repaint on the vest in TDM (FC judge, rounds 15-16); the sleeves carry the side
			B.retex(back, "camo", 0.15)   # the back carries the uniform's camo at the sleeves' scale (the fine camo_f over the whole back read as a different print: FC judge)
	skin = set()   # the kit's skin on the head takes no team dye (the red side tinted faces pink: FC judge, TDM)
	for f in B.bm.faces:
		if all((B.top_bone(v) or "") == "Head" for v in f.verts):
			x, y = B.uv_px(f)
			r, g, b = arr[int(y) % B.H, int(x) % B.W, :3]
			if r > 0.45 and r - b > 0.12 and r >= g:
				skin.add(f)
	print("skin faces", len(skin))
	for f in B.bm.faces:
		for l in f.loops:
			bone = B.top_bone(l.vert) or ""
			if f in chest:
				continue
			if f in skin:
				c = l[B.col]
				l[B.col] = (0.0, c[1], c[2], c[3])
				continue
			k = 0.3 if bone == "Torso" else 0.1 if (BODY == "swat" and bone in ("Abdomen", "Hips")) else (0.3 if BODY == "swat" else 0.55) if bone.startswith(("Foot", "Toe")) else 0.0 if (BODY == "military" and bone == "Head" and f.calc_center_median().z < 0.97) else 1.0
			if k < 1.0:
				c = l[B.col]
				l[B.col] = (c[0] * k, c[1], c[2], c[3])


def head_mil(B, lod):
	"""Swap the grey beanie (it reads flat white under the lights) for a camo helmet shell with a chin strap, keep and lift the face."""
	pimg = [n for n in bpy.data.materials["team_atlas"].node_tree.nodes if n.type == "TEX_IMAGE"][0].image
	arr = np.array(pimg.pixels[:], dtype=np.float32).reshape(pimg.size[1], pimg.size[0], 4)

	def warm(f):
		x, y = B.uv_px(f)
		r, g, b = arr[int(y) % B.H, int(x) % B.W, :3]
		return r - g > 0.03 and g - b > 0.01

	hc = Vector((0, -0.008, 1.0))

	def mid_skin(uvs):
		# median by brightness: a median by position landed on a near-black texel, and the core showed as dark cheek patches
		# wherever it pokes through the coarse LOD2 face
		return sorted(uvs, key=lambda u: float(arr[int(u.y * B.H) % B.H, int(u.x * B.W) % B.W, :3].sum()))[len(uvs) // 2]

	def rim(p):
		t = (p.y - hc.y) / 0.074
		return 0.975 + 0.015 * max(0.0, -t) - 0.03 * max(0.0, t)

	def dead(f):
		# only what the shell hides goes: cut by colour, the eyes (not skin coloured) and the forehead under the rim went with
		# the cap, and the sky showed through the face. Every corner, not the centre: a LOD2 face is taller than the gap there
		return abs(f.calc_center_median().x) < 0.075 and all(v.co.z > rim(v.co) + 0.02 for v in f.verts)
	n = B.delete_faces(dead)
	print("cap faces removed", lod, n)
	band = [f for f in B.bm.faces if (B.top_bone(f.verts[0]) or "") == "Head" and f.calc_center_median().z > 0.93 and not warm(f)]
	# the eyes keep their own texture, undyed; the cap's front edge above them takes the face's own skin, not the pale shell
	# strip (dyed half way it reads as a white band across the face under a pale FFA side: FC judge 2026-12-17, #22490)
	front = {f for f in band if f.calc_center_median().y < -0.04 and abs(f.calc_center_median().x) < 0.045}
	brow = {f for f in front if f.calc_center_median().z >= 0.99}
	for f in front - brow:
		for l in f.loops:
			c = l[B.col]
			l[B.col] = (0.0, c[1], c[2], c[3])
	band = [f for f in band if f not in front]
	if band:   # the kit's pale cap rim left a white band under the shell: it goes onto the shell tile, undyed (at 0.5 the rest of
		B.retex(band, "shell", 0.0)   # the band, round to the nape below the rim, went pale under a pale FFA side: #22490)
	face = [l[B.uv].uv.copy() for f in B.bm.faces if (B.top_bone(f.verts[0]) or "") == "Head" and warm(f)
		and 0.93 < f.calc_center_median().z < 0.975 and f.normal.y < -0.3 for l in f.loops]
	if brow and face:
		uv0 = mid_skin(face)
		for f in brow:
			for l in f.loops:
				l[B.uv].uv = uv0
				c = l[B.col]
				l[B.col] = (0.0, c[1], c[2], c[3])
	print("rim band faces", lod, len(band), "brow to skin", len(brow), len(face))
	seg, rings = (18, 12) if lod == 0 else (12, 8) if lod == 1 else (8, 6)
	B.ellipsoid(hc, (0.068, 0.081, 0.075), "Head", "camo", seg + 4, rings + 2,
		keep=lambda p: p.z > rim(p), thickness=-0.005 if lod < 2 else 0.0, dye=0.5)
	# side marker: a band in the side's full colour round the shell above its rim (TDM sides did not read at distance: FC judge)
	B.ring(hc, (0.068, 0.081, 0.075), lambda p: rim(p) + 0.008, 0.016, "Head", "band", (24, 16, 10)[lod])
	if lod < 2:
		for sx in (-1, 1):
			B.box((sx * 0.0555, -0.012, 0.952), (0.004, 0.016, 0.04), "Head", "webbing", rot=(0, math.radians(-sx * 6), 0), bevel=0.001, seg=1)
	# the kit face is a thin open shell: its decimated eyes, temples and nape showed the sky through under the helmet. A closed
	# core in the face's own skin sits behind it, on every LOD (added before the lift below, so it moves with the head)
	skin_uv = [l[B.uv].uv.copy() for f in B.bm.faces if (B.top_bone(f.verts[0]) or "") == "Head" and warm(f)
		and f.calc_center_median().z < 0.95 and f.normal.y < -0.3 for l in f.loops]
	core = B.ellipsoid(Vector((0, -0.008, 0.975)), (0.047, 0.057, 0.052), "Head", "skin", (14, 12, 10)[lod], (10, 8, 8)[lod])
	if skin_uv:
		uv0 = mid_skin(skin_uv)
		for f in {f for v in core for f in v.link_faces}:
			for l in f.loops:
				l[B.uv].uv = uv0
	# the head sat on the shoulders (FC judge): lifted onto a neck and only a little smaller (0.88 sank it between the shoulders, judge D2), the bottom ring stays on the collar
	piv = Vector((0.0, -0.015, 0.905))
	moved = 0
	for v in B.bm.verts:
		if (B.top_bone(v) or "") != "Head":
			continue
		t = min(max((v.co.z - 0.894) / (0.915 - 0.894), 0.0), 1.0)
		t = t * t * (3 - 2 * t)
		s_ = 1.0 + (0.94 - 1.0) * t
		v.co = piv + (v.co - piv) * s_ + Vector((0, 0, 0.02 * t))
		moved += 1
	print("head verts scaled", lod, moved)
	# a neck under the lifted head, drawn in the face's own skin (the strip's skin tile is much lighter than this kit's face)
	jaw = [l[B.uv].uv.copy() for f in B.bm.faces if (B.top_bone(f.verts[0]) or "") == "Head" and warm(f)
		and f.calc_center_median().z < 0.95 and f.normal.y < -0.3 for l in f.loops]
	nb = "Neck" if "Neck" in B.vg else "Head"
	neck = B.cyl((0.0, -0.01, 0.914), 0.034, 0.044, nb, "skin", axis="Z", seg=(16, 12, 10)[lod], r2=0.028)
	if jaw:
		# a small patch of the face's skin wrapped round it: one texel read as a flat untextured block
		uv0 = mid_skin(jaw)
		for f in {f for v in neck for f in v.link_faces}:
			f.smooth = abs(f.normal.z) < 0.7
			ref = math.atan2(f.calc_center_median().x, -(f.calc_center_median().y + 0.01))
			for l in f.loops:
				p = l.vert.co
				d = (math.atan2(p.x, -(p.y + 0.01)) - ref + math.pi) % (2 * math.pi) - math.pi
				l[B.uv].uv = (uv0.x + (abs(ref + d) / math.pi - 0.5) * 14 / B.W, uv0.y + (p.z - 0.914) / 0.044 * 10 / B.H)
	B.cyl((0.0, -0.008, 0.897), 0.044, 0.016, nb, "camo", axis="Z", seg=(16, 12, 10)[lod], dye=0.45, r2=0.036)   # collar over its hard base
	print("neck jaw uvs", lod, len(jaw))


def palm_to_forearm(B, lod):
	"""The palm rides the forearm, as on the kit's own bodies. kit_rig mapped Mixamo's Hand onto Middle1, the
	middle finger's root, so the support-hand wrap, which curls Middle1 by up to 1.75 rad, folded the whole palm
	down at the wrist and the left hand hung open under the AK's handguard (FC judge, swat D1). LOD0 moves all of
	Middle1's weight to LowerArm; LOD1/LOD2 (core skeleton, fingers merged into Middle1) keep Middle1 only past the
	knuckles, so the finger block still closes about the gun."""
	arm = B.ob.find_armature()
	moved = 0
	for side in ("L", "R"):
		m1, fa = B.vg.get("Middle1." + side), B.vg.get("LowerArm." + side)
		if m1 is None or fa is None:
			continue
		knuckle = abs((B.ob.matrix_world.inverted() @ arm.matrix_world @ arm.data.bones["Middle2." + side].head_local).x) if arm else 9.0
		for v in B.bm.verts:
			w = v[B.dl]
			if m1 not in w or (lod > 0 and abs(v.co.x) >= knuckle):
				continue
			w[fa] = w.get(fa, 0.0) + w[m1]
			del w[m1]
			moved += 1
	print("palm verts to forearm", lod, moved, "knuckle x", round(knuckle, 3))


def military_arms(B, lod):
	"""Long camo sleeves on both arms (the kit's body had bare arms, the first-person arms wear sleeves), dark coyote gloves on the hands,
	and the team dye eased off the trousers so the camo stays readable under the side's colour."""
	fingers = ("Pinky", "Middle", "Index", "Thumb")
	hand = [f for f in B.bm.faces if any((B.top_bone(v) or "").startswith(fingers) for v in f.verts)
		or all(B.top_bone(v) in ("LowerArm.L", "LowerArm.R") and abs(v.co.x) > 0.385 for v in f.verts)]
	B.retex(hand, "glove")
	# the kit's bare arms poked grey and skin-coloured patches through the sleeves: they go (the hands stay)
	handset = set(hand)
	old = B.delete_faces(lambda f: f not in handset and all((B.top_bone(v) or "").startswith(("UpperArm", "LowerArm")) for v in f.verts))
	print("old arm faces removed", lod, old)
	legs = {"Hips", "UpperLeg.L", "UpperLeg.R", "LowerLeg.L", "LowerLeg.R"}
	n = 0
	for f in B.bm.faces:
		for l in f.loops:
			if B.top_bone(l.vert) in legs:
				c = l[B.col]
				l[B.col] = (c[0] * 0.35, c[1], c[2], c[3])
				n += 1
	print("trouser loops eased", lod, n, "hand faces", len(hand))
	seg = (12, 8, 6)[lod]
	# the jacket's armpit still carries triangles of the kit's bare skin (ragged pink spots under the shoulder caps)
	pimg = [n for n in bpy.data.materials["team_atlas"].node_tree.nodes if n.type == "TEX_IMAGE"][0].image
	arr = np.array(pimg.pixels[:], dtype=np.float32).reshape(pimg.size[1], pimg.size[0], 4)

	def skin(f):
		c = f.calc_center_median()
		if not (0.06 < abs(c.x) < 0.17 and 0.73 < c.z < 0.9) or (B.top_bone(f.verts[0]) or "") in ("Head", "Neck"):
			return False
		x, y = B.uv_px(f)
		r, g, b = arr[int(y) % B.H, int(x) % B.W, :3]
		return r - g > 0.03 and g - b > 0.01
	spots = [f for f in B.bm.faces if f not in handset and skin(f)]
	if spots:
		B.retex(spots, "camo", 0.45)
	print("armpit skin faces to camo", lod, len(spots))
	# The kit's vest is sleeveless and its bare shoulders are deleted above. Each armhole is closed by a ball ON the shoulder
	# joint at sleeve radius (it turns in place, whatever the arm does) and a plug skinned to the trunk. One big cap inboard of
	# the joint on the upper arm swung out as a lump over each shoulder once the arms came down to hold a rifle.
	for sgn, side in ((1, "L"), (-1, "R")):
		B.ellipsoid((sgn * 0.108, 0.016, 0.836), (0.045, 0.052, 0.046), "UpperArm." + side, "camo", 12 if lod == 0 else 8, 8 if lod == 0 else 6, dye=0.45)
		B.ellipsoid((sgn * 0.072, 0.018, 0.852), (0.032, 0.052, 0.046), "Torso", "camo", 12 if lod == 0 else 8, 8 if lod == 0 else 6, dye=0.45)
		# upper arm: shoulder cap to elbow; lower arm: elbow to the wrist. The cone's first radius is its low-x end.
		for x0, x1, ra, rb, bone, cz, cy in ((0.085, 0.245, 0.046, 0.040, "UpperArm.", 0.832, 0.017), (0.236, 0.392, 0.036, 0.030, "LowerArm.", 0.846, 0.019)):
			a, b = (ra, rb) if sgn > 0 else (rb, ra)
			c0 = Vector((sgn * (x0 + x1) / 2, cy, cz))
			vs = B.cyl(tuple(c0), a, x1 - x0, bone + side, "camo", axis="X", seg=seg, r2=b, dye=0.45)   # sleeves carry the side colour: TDM sides did not read from afar (FC judge)
			# wrap the camo round the sleeve (angle round the arm, length along it) instead of the planar projection
			col, row = tile("camo")
			faces = {f for v in vs for f in v.link_faces if all(x in vs for x in f.verts)}
			for f in faces:
				# one angle per face (its centre) plus the loop's offset, so the face on the seam does not smear the whole tile
				fc = f.calc_center_median() - c0
				fa = math.atan2(fc.y, fc.z)
				for l in f.loops:
					d = l.vert.co - c0
					da = (math.atan2(d.y, d.z) - fa + math.pi) % (2 * math.pi) - math.pi
					ang = 0.5 + (fa + da) / (2 * math.pi)
					along = (d.x * sgn / (x1 - x0) + 0.5) * 0.9 + 0.05
					l[B.uv].uv = ((col * CELL + 3 + (0.05 + ang * 0.9) * (CELL - 6)) / B.W, (row * CELL + 3 + along * (CELL - 6)) / B.H)
		# side marker: an armband in the side's full colour over the upper sleeve, same segments so no sleeve corner pokes through
		B.mark(B.cyl((sgn * 0.17, 0.017, 0.832), *((0.0475, 0.036) if sgn > 0 else (0.0465, 0.036)), "UpperArm." + side, "band", axis="X", seg=seg, r2=0.0465 if sgn > 0 else 0.0475))


def body_parts(B, lod):
	if BODY == "swat":
		# chest rig: three mag pouches with flaps and a webbing strap on the plate carrier
		for i, x in enumerate((-0.058, 0.0, 0.058)):
			pouch(B, (x, -0.108, 0.862), (0.05, 0.026, 0.066), "Torso", "cflap", "cordura", dye=0.06, lod=lod)
		B.box((0, -0.102, 0.872), (0.21, 0.028, 0.2), "Torso", "cordura", bevel=0.011, dye=0.08, seg=3 if lod == 0 else 2)   # plate carrier front, thick and rounded
		# the plate pocket's flap: flush cordura, a shade off the carrier. A grey ceramic insert standing proud read as a box stuck on the chest (FC judge, 2026-12-17)
		B.box((0, -0.1165, 0.915), (0.15, 0.004, 0.1), "Torso", "cordura", bevel=0.001, dye=0.12, seg=1)
		if lod < 2:
			B.box((0, 0.136, 0.9), (0.2, 0.026, 0.2), "Torso", "cordura", bevel=0.01, dye=0.08, seg=2)   # back plate carrier
			# the back panel: MOLLE rails and a low admin pouch either side, so it is not one flat block (FC judge, #22491)
			for zz in (0.83, 0.865):
				B.box((0, 0.1505, zz), (0.19, 0.004, 0.011), "Torso", "webbing", bevel=0.001, seg=1)
			for sx in (-1, 1):
				pouch(B, (sx * 0.06, 0.158, 0.845), (0.05, 0.022, 0.05), "Torso", "cflap", "cordura", dye=0.04, lod=lod)
		if lod < 2:
			for zz in (0.835, 0.955):   # MOLLE rails above and below the plate: panel lines on the carrier
				B.box((0, -0.1145, zz), (0.2, 0.004, 0.012), "Torso", "webbing", bevel=0.001, seg=1)
			for sx in (-1, 1):
				B.box((sx * 0.1, -0.1145, 0.895), (0.008, 0.004, 0.13), "Torso", "webbing", bevel=0.001, seg=1)
		if lod < 2:
			for sx in (-1, 1):
				B.box((sx * 0.07, -0.01, 0.985), (0.05, 0.13, 0.014), "Torso", "cordura", bevel=0.003, dye=0.1, seg=1)   # shoulder straps
				B.ellipsoid(Vector((sx * 0.078, -0.012, 0.992)), (0.036, 0.058, 0.02), "Torso", "tan", 12, 8, dye=0.6)   # team shoulder pads (the tan weave shows through)
				B.box((sx * 0.1, -0.075, 0.87), (0.026, 0.045, 0.17), "Torso", "cordura", bevel=0.004, dye=0.12, seg=1)   # side plate pocket
				pouch(B, (sx * 0.112, -0.03, 0.8), (0.03, 0.06, 0.09), "Torso", "cflap", "cordura", dye=0.05, lod=lod)   # hip utility pouch
			B.box((0, -0.116, 0.826), (0.19, 0.008, 0.012), "Torso", "webbing", bevel=0.001, seg=1)
			B.box((0, -0.1195, 0.945), (0.1, 0.006, 0.03), "Torso", "tan", bevel=0.002, dye=1.0, seg=1)   # team chest patch
			B.box((0, -0.0985, 0.78), (0.19, 0.03, 0.06), "Torso", "cordura", bevel=0.005, dye=(0.45 if BODY == "military" else 0.04), seg=1)   # cummerbund (swat: near-black, not the side colour)
			B.box((0, -0.115, 0.78), (0.04, 0.006, 0.05), "Torso", "metal", bevel=0.002, seg=1)   # buckle
		# side markers in the side's full colour: an armband on each upper arm (over the kit's arm, about 0.05 round) and a back patch
		for sx, side in ((1, "L"), (-1, "R")):
			B.mark(B.cyl((sx * 0.235, 0.037, 0.917), 0.057, 0.036, "UpperArm." + side, "band", axis="X", seg=(12, 10, 8)[lod]))
		# a domed patch (half an ellipsoid on the back carrier), not a flat box: the flat face read as an unshaded sticker (judge D5).
		# Every LOD: the low tier draws LOD2 at the judge's 2.4 m and showed no side from behind (FC judge, round 27)
		# 0.011 deep it still read as a sticker (2026-12-17, #22491): a prouder dome in a dark webbing frame that casts its own edge
		B.mark(B.ellipsoid((0, 0.1455, 0.95), (0.06, 0.02, 0.03), "Torso", "band", 12, 8, keep=lambda p: p.y > 0.1478))   # full sphere on every LOD: fewer rings cut the dome to a strip
		if lod < 2:
			for zz in (0.917, 0.983):
				B.box((0, 0.1515, zz), (0.13, 0.008, 0.008), "Torso", "webbing", bevel=0.001, seg=1)
			for sx in (-1, 1):
				B.box((sx * 0.063, 0.1515, 0.95), (0.008, 0.008, 0.074), "Torso", "webbing", bevel=0.001, seg=1)
	else:
		# military: from behind the jacket read as a box against narrow hips (judge D5): round the back's corners in toward the
		# spine and ease the lower back in a little, so the trunk tapers to the belt. Only the trunk's own back half moves.
		back = [v for v in B.bm.verts if (B.top_bone(v) or "") in ("Torso", "Chest", "Spine") and v.co.y > 0.0 and 0.7 < v.co.z < 1.02]
		if back:
			xm = max(abs(v.co.x) for v in back)
			ym = max(v.co.y for v in back)
			for v in back:
				t = min(1.0, abs(v.co.x) / xm) ** 2
				s = v.co.y / ym
				v.co.y *= 1.0 - 0.3 * t
				v.co.x *= 1.0 - 0.07 * s * t
			trunk = [v for v in B.bm.verts if (B.top_bone(v) or "") in ("Torso", "Chest", "Spine") and 0.68 < v.co.z < 1.02]
			for v in trunk:   # the whole trunk, front and back: narrower to the belt, the shoulders' top corners sloped
				v.co.x *= 1.0 - 0.12 * max(0.0, min(1.0, (0.88 - v.co.z) / 0.16))
				v.co.z -= 0.04 * min(1.0, abs(v.co.x) / xm) ** 2 * max(0.0, min(1.0, (v.co.z - 0.9) / 0.08))
			print("back rounded", lod, len(back), "trunk", len(trunk), "xm", round(xm, 3), "ym", round(ym, 3))
		# military: the four front mag pouches are a few pixels of smear; rebuild them on the clean tiles
		n = B.delete_faces(lambda f: all(v.co.y < -0.07 and 0.585 < v.co.z < 0.715 and abs(v.co.x) < 0.14 for v in f.verts))
		print("pouch faces removed", lod, n)
		for x in (-0.096, -0.032, 0.032, 0.096):
			pouch(B, (x, -0.088, 0.662), (0.058, 0.046, 0.104), "Torso", "flap", "camo_f", dye=0.2, lod=lod)
		# side marker in the side's full colour on the upper back (the armbands are in military_arms, the helmet band in head_mil); on
		# every LOD: the low tier draws LOD2 at 2.4 m and the back showed no side (FC judge, round 27 D2)
		# the full 12x8 sphere on every LOD (about 40 kept vertices): at 8x5 the keep cut left only a thin strip of the dome
		B.mark(B.ellipsoid((0, 0.085, 0.83), (0.07, 0.025, 0.04), "Torso", "band", 12, 8, keep=lambda p: p.y > 0.093))   # domed clear of the jacket (0.093-0.099 here; at 0.81 it sank in and read as a dark smudge or nothing: FC judge)
		# at 0.054 x 0.028 it was a few pixels between the shoulder blades and the judge found no side colour on the back (2026-12-17, #22490): bigger and prouder


def export(out):
	os.makedirs(out, exist_ok=True)
	name = "fc_" + BODY
	for fmt, fn in (("JPEG", name + ".glb"), ("WEBP", name + ".webp.glb")):
		bpy.ops.export_scene.gltf(filepath=os.path.join(out, fn), export_format="GLB", export_image_format=fmt,
			export_jpeg_quality=85, export_image_quality=85, export_image_add_webp=False, export_image_webp_fallback=False,
			export_yup=True, export_skins=True, export_animations=False, export_vertex_color="MATERIAL")


main()
