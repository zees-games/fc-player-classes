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
from mathutils import Vector

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parts_tiles import CELL, STRIP, lift_black_cloth, lift_shade, military_kit, paint_strip, tile
from parts_arms import elbow_verts, sleeve, slim_trunk, soft_elbows
from parts_builder import Builder
from side_markers import back_patch, sleeve_band

argv = sys.argv[sys.argv.index("--") + 1:]
BODY, SRC, OUT = argv[0], argv[1], argv[2]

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
		military_kit(px[..., :3])
	else:
		px[..., :3] = lift_black_cloth(px[..., :3])
	rng = np.random.default_rng(7)
	strip = paint_strip(rng, BODY)
	H2 = H + STRIP
	new = np.ones((H2, W, 4), dtype=np.float32)
	new[:STRIP, :, :3] = strip
	new[STRIP:] = px
	if BODY == "swat":   # after both are assembled, so the kit's cloth and the painted gear move together; faces and gloves stay
		keep = [(tile(n), new[tile(n)[1] * CELL:(tile(n)[1] + 1) * CELL, tile(n)[0] * CELL:(tile(n)[0] + 1) * CELL].copy()) for n in ("skin", "face", "glove")]
		new[:, :, :3] = lift_shade(new[:, :, :3])
		for (c, r), was in keep:
			new[r * CELL:(r + 1) * CELL, c * CELL:(c + 1) * CELL] = was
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
		keep=lambda p: p.z > rim(p), edge=rim, thickness=-0.005 if lod < 2 else 0.0)
	# side marker: one unbroken band in the side's full colour round the shell, above the rails, ear cups and rear pouch and
	# behind the NVG mount. Following the rim it ran under them, and open at the front it read as two patches (FC judge).
	def marker(p):
		t = (p.y - hc.y) / 0.094
		return 1.131 + 0.027 * max(0.0, -t) ** 2 + 0.006 * max(0.0, t)
	B.ring(hc, (0.083, 0.094, 0.082), marker, 0.018, "Head", "band", (32, 24, 16)[lod])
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
		if BODY == "swat":
			soft_elbows(B, lod)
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
	held |= elbow_verts(new)
	held |= {v.index for v in new.data.vertices if any(abs(abs(v.co.x) - x) < 0.002 for x in CUFFS)}   # the wrist cut: collapsed, the glove smeared up the sleeve
	keep.add(list(held), 1.0, "REPLACE")
	new.data.calc_loop_triangles()
	target += int(0.6 * sum(all(i in held for i in t.vertices) for t in new.data.loop_triangles))   # or the body pays for head and elbows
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
	def dead(f):
		if not all(B.top_bone(v) == "Head" for v in f.verts):
			return False
		z = sum(v.co.z for v in f.verts) / 3.0
		return z > 0.965
	n = B.delete_faces(dead)
	print("head faces removed", B.lod, n)
	swat_head(B, lod)


def ease_vest(B, arr, chest):
	"""Military: the kit's vest panels (back above all) are near white under game light: put them on the olive tile."""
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
		B.retex(back, "camo", 0.15)   # the back carries the uniform's camo at the sleeves' scale


def shows_skin(B, arr, f):
	"""Any of the face's centre, corners (pulled in a little) and edge middles on a skin texel: the centre alone missed slivers."""
	uvs = [l[B.uv].uv for l in f.loops]
	mid = sum(uvs, Vector((0, 0))) / len(uvs)
	pts = [mid] + [u.lerp(mid, 0.15) for u in uvs] + [((u + uvs[i - 1]) / 2).lerp(mid, 0.15) for i, u in enumerate(uvs)]
	for u in pts:
		r, g, b = arr[int(u.y * B.H) % B.H, int(u.x * B.W) % B.W, :3]
		if r - g > 0.03 and g - b > 0.01:
			return True
	return False


def heel_leather(B, arr):
	"""The kit's bare feet poked through the coarse boots as pink patches at the heel: those faces take the boots' own leather."""
	lum = arr[STRIP + 512:, 231:512, :3].sum(axis=2)
	y, x = np.unravel_index(np.argmin(np.abs(lum - np.median(lum))), lum.shape)
	n = 0
	for f in B.bm.faces:
		u, v = B.uv_px(f)
		bones = {(B.top_bone(w) or "").split(".")[0] for w in f.verts}
		if u < 512 and STRIP <= v < STRIP + 512 and bones & {"Foot", "Toe", "LowerLeg"} and shows_skin(B, arr, f):
			n += 1
			for l in f.loops:
				l[B.uv].uv = ((231 + x + 0.5) / B.W, (STRIP + 512 + y + 0.5) / B.H)
	print("heel skin faces", n)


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
			bones = {B.top_bone(v) or "" for v in f.verts}
			c = f.calc_center_median()
			# the neck proper stays skin (mil_neck draws it): camo on some of its faces only left a wedge up the nape
			if f in chest or "Head" in bones or not bones & {"Torso", "Shoulder.L", "Shoulder.R"}:
				continue
			x, y = B.uv_px(f)
			x, y = int(x) % B.W, int(y) % B.H
			r, g, b = arr[y, x, :3]
			front = f.normal.y < -0.2 and abs(c.x) < 0.1
			bare = abs(c.x) < 0.17 and shows_skin(B, arr, f)   # the kit's bare shoulders round the collar, and slivers of them
			if 0.85 <= c.z <= 0.97 and (bare or front and not (630 <= x <= 880 and 262 <= y <= 768)):
				collar.append(f)
		print("collar faces", len(collar))
		if collar:
			B.retex(collar, "camo", 0.15)
	chest = chest + collar
	if BODY == "military":
		ease_vest(B, arr, chest)
		seat = [f for f in B.bm.faces if f not in chest and {B.top_bone(v) or "" for v in f.verts} & {"Hips", "UpperLeg.L", "UpperLeg.R"}
			and B.uv_px(f)[0] < 512 and STRIP <= B.uv_px(f)[1] < STRIP + 512 and shows_skin(B, arr, f)]   # the kit's skin quarter only
		print("seat skin faces", len(seat))
		if seat:   # the kit's body under the trousers showed as a pink patch on the coarse seat
			B.retex(seat, "camo", 0.1)
		heel_leather(B, arr)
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
			k = 0.3 if bone == "Torso" else 0.1 if (BODY == "swat" and bone in ("Abdomen", "Hips")) else 0.3 if bone.startswith(("Foot", "Toe")) else 0.0 if (BODY == "military" and bone == "Head" and f.calc_center_median().z < 0.97) else 1.0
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
		for f in brow:
			for l in f.loops:
				l[B.uv].uv = mid_skin(face)
				c = l[B.col]
				l[B.col] = (0.0, c[1], c[2], c[3])
	print("rim band faces", lod, len(band), "brow to skin", len(brow), len(face))
	seg, rings = (18, 12) if lod == 0 else (12, 8) if lod == 1 else (8, 6)
	B.ellipsoid(hc, (0.068, 0.081, 0.075), "Head", "camo", seg + 4, rings + 2,
		keep=lambda p: p.z > rim(p), edge=rim, thickness=-0.005 if lod < 2 else 0.0, dye=0.5)
	# side marker: a band in the side's full colour round the shell above its rim (TDM sides did not read at distance: FC judge)
	B.ring(hc, (0.068, 0.081, 0.075), lambda p: rim(p) + 0.008, 0.016, "Head", "band", (32, 24, 16)[lod], out=(1.014, 1.018, 1.026)[lod])   # just clear of the shell's facets: 1.03 read as a cap's peak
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
	mil_neck(B, lod, warm, mid_skin)


def mil_neck(B, lod, warm, mid_skin):
	"""A neck and collar under the lifted head."""
	# a neck under the lifted head, drawn in the face's own skin (the strip's skin tile is much lighter than this kit's face)
	jaw = [l[B.uv].uv.copy() for f in B.bm.faces if (B.top_bone(f.verts[0]) or "") == "Head" and warm(f)
		and f.calc_center_median().z < 0.95 and f.normal.y < -0.3 for l in f.loops]
	nb = "Neck" if "Neck" in B.vg else "Head"
	neck = B.cyl((0.0, -0.01, 0.914), 0.034, 0.044, nb, "skin", axis="Z", seg=(16, 12, 10)[lod], r2=0.028)
	if lod:
		coarse_nape(B, set(neck))
	if jaw:
		# a small patch of the face's skin wrapped round it: one texel read as a flat untextured block. The kit's own neck
		# faces wear it too: their texture has a dark seam up the nape
		uv0 = mid_skin(jaw)
		kit = {f for f in B.bm.faces if {B.top_bone(v) for v in f.verts} & {"Head", "Neck"} and f.calc_center_median().z < 0.945
			and f.calc_center_median().y > -0.01 and not all(B.top_bone(v) == "Head" for v in f.verts) and f.verts[0] not in neck
			and all(math.hypot(v.co.x, v.co.y) < 0.056 for v in f.verts)}
		if lod:   # the coarse nape reaches up under the rim: head_mil put it on the shell tile, a dark square in the bare neck
			kit |= {f for f in B.bm.faces if all(B.top_bone(v) == "Head" for v in f.verts) and f.calc_center_median().z < 0.965
				and f.calc_center_median().y > 0.015 and (int(B.uv_px(f)[0]) // CELL, int(B.uv_px(f)[1]) // CELL) == tile("shell")}
		for f in kit:
			for l in f.loops:
				l[B.col] = (0.0, 1.0, 1.0, 1.0)
		for f in kit | {f for v in neck for f in v.link_faces}:
			f.smooth = abs(f.normal.z) < 0.7
			ref = math.atan2(f.calc_center_median().x, -(f.calc_center_median().y + 0.01))
			for l in f.loops:
				p = l.vert.co
				d = (math.atan2(p.x, -(p.y + 0.01)) - ref + math.pi) % (2 * math.pi) - math.pi
				l[B.uv].uv = (uv0.x + (abs(ref + d) / math.pi - 0.5) * 14 / B.W, uv0.y + (p.z - 0.914) / 0.044 * 10 / B.H)
	B.cyl((0.0, 0.0, 0.904), 0.056, 0.034, nb, "camo", axis="Z", seg=(20, 14, 10)[lod], dye=0.45, r2=0.046)   # collar over its hard base and the kit's open nape
	print("neck jaw uvs", lod, len(jaw))


def coarse_nape(B, neck):
	"""LOD1/LOD2: the kit's few big triangles from the neck out to the shoulders showed as bare skin beside the collar: jacket."""
	out = [f for f in B.bm.faces if {B.top_bone(v) for v in f.verts} & {"Head", "Neck"} and f.calc_center_median().z < 0.945
		and f.calc_center_median().y > -0.01 and f.verts[0] not in neck and any(math.hypot(v.co.x, v.co.y) >= 0.056 for v in f.verts)
		and not all(B.top_bone(v) == "Head" for v in f.verts)]
	print("coarse nape faces to camo", B.lod, len(out))
	if out:
		B.retex(out, "camo", 0.15)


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


CUFFS = set()   # |x| of the gloves' wrist cut, held through the LOD2 collapse


def gloves(B):
	"""Coyote tan gloves on the kit's hands (both bodies): the fingers and the forearm's end past the wrist."""
	fingers = ("Pinky", "Middle", "Index", "Thumb")
	arm = B.ob.find_armature()
	knuckle = (B.ob.matrix_world.inverted() @ arm.matrix_world @ arm.data.bones["Middle1.L"].head_local).x
	cuff = abs(knuckle) - 0.03   # the kits' arms differ in length: one fixed |x| put SWAT's gauntlet halfway up the forearm
	CUFFS.add(cuff)
	arms = ("LowerArm",) + fingers
	def arm_faces(side):
		return [f for f in B.bm.faces if all((B.top_bone(v) or "").startswith(arms) and v.co.x * side > 0 for v in f.verts)]
	for side in (-1, 1):   # cut at the wrist first: SWAT's forearm is long triangles from elbow to palm, so the glove ran up them
		faces = arm_faces(side)
		geom = list({v for f in faces for v in f.verts}) + list({e for f in faces for e in f.edges}) + faces
		bmesh.ops.bisect_plane(B.bm, geom=geom, plane_co=(side * cuff, 0, 0), plane_no=(1, 0, 0))
	hand = [f for side in (-1, 1) for f in arm_faces(side) if abs(f.calc_center_median().x) > cuff]
	B.bm.normal_update()
	for side in (-1, 1):   # one hand per mapping: over both, each drew a sliver of the tile, stretched into streaks
		B.retex([f for f in hand if f.calc_center_median().x * side > 0], "glove")
	return hand


def military_arms(B, lod):
	"""Long camo sleeves on both arms (the kit's body had bare arms, the first-person arms wear sleeves), coyote tan gloves on the hands,
	and the team dye eased off the trousers so the camo stays readable under the side's colour."""
	hand = gloves(B)
	# the kit's bare arms poked grey and skin-coloured patches through the sleeves: they go (the hands stay)
	handset = set(hand)
	old = B.delete_faces(lambda f: f not in handset and all((B.top_bone(v) or "").startswith(("UpperArm", "LowerArm", "Pinky", "Middle", "Index", "Thumb")) for v in f.verts))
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
		if (int(x) // CELL, int(y) // CELL) == tile("camo"):   # its brown blots pass for skin and took another dye, face by face
			return False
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
		# under it the jacket's side was still open: from the front quarter you saw the inside of the back through the armpit
		B.ellipsoid((sgn * 0.064, 0.016, 0.797), (0.034, 0.056, 0.058), "Torso", "camo", 12 if lod == 0 else 8, 8 if lod == 0 else 6, dye=0.45)
		sleeve(B, side, sgn, seg, lod)
		sleeve_band(B, side, sgn, 0.162, 0.196, (0.017, 0.832))   # side marker in the side's full colour over the upper sleeve


def waist_bag(B, lod):
	"""SWAT: the kit's strap ends, buckles and tabs round the bag and hip pouches are paper-thin loose strips; they stood off the
	body as jagged black slivers (FC judge, fc_swat D7). They go, and two solid webbing straps sit over the bag."""
	n = B.delete_loose(lambda lo, hi: hi.x - lo.x < 0.03 and hi.z - lo.z < 0.11 and lo.y > 0.08 and lo.z > 0.58 and hi.z < 0.8)
	print("loose strap faces removed", lod, n)
	for sx in (-1, 1):
		B.box((sx * 0.047, 0.173, 0.722), (0.015, 0.034, 0.1), "Abdomen", "webbing", bevel=0.002, seg=1)
		if lod < 2:
			B.box((sx * 0.047, 0.19, 0.705), (0.021, 0.008, 0.014), "Abdomen", "metal", bevel=0.0015, seg=1)


def body_parts(B, lod):
	if BODY == "swat":
		waist_bag(B, lod)
		print("glove faces", len(gloves(B)))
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
			sleeve_band(B, side, sx, 0.182, 0.218, (0.037, 0.917))   # ends short of the elbow's blend, or a bent arm left its rim standing off
		back_patch(B, 0.95, 0.12, 0.066)
		slim_trunk(B, lod)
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
			pouch(B, (x, -0.088, 0.662), (0.058, 0.046, 0.104), "Torso", "flap", "camo", dye=0.2, lod=lod)
		# side marker in the side's full colour on the upper back (the armbands are in military_arms, the helmet band in head_mil)
		back_patch(B, 0.83, 0.12, 0.068)


def export(out):
	os.makedirs(out, exist_ok=True)
	name = "fc_" + BODY
	for fmt, fn in (("JPEG", name + ".glb"), ("WEBP", name + ".webp.glb")):
		bpy.ops.export_scene.gltf(filepath=os.path.join(out, fn), export_format="GLB", export_image_format=fmt,
			export_jpeg_quality=85, export_image_quality=85, export_image_add_webp=False, export_image_webp_fallback=False,
			export_yup=True, export_skins=True, export_animations=False, export_vertex_color="MATERIAL")


main()
