"""Apply the fixes of fix_parts.py that need no kit source to FINISHED bodies.

    blender -b --factory-startup --python tools/patch_bodies.py -- <body: swat|military> <in finished .glb> <out dir>

SWAT: the goggles' opaque visor, its arms and strap go (the face had no eyes), the face tile under them becomes
face_swat.png, and the dark cloth is lifted. Military: the underarm plugs. Both: the gloves are lifted. Run ONCE on a body built before these changes:
the lifts add up. fix_parts.py already does all of it for a new build. Then `models.py stage`, `pin`, `check --files`.
"""
import bpy, sys, os
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from parts_tiles import CELL, GLOVE_LIFT, lift_shade, face_tile, paint_strip, tile
from parts_builder import Builder
from fix_fingers import Glb
from fix_proportions import write_json

argv = sys.argv[sys.argv.index("--") + 1:]
BODY, SRC, OUT = argv[0], argv[1], argv[2]


def cell(px, name):
	c, r = tile(name)
	return px[r * CELL:(r + 1) * CELL, c * CELL:(c + 1) * CELL]


def relight(mat):
	node = [n for n in mat.node_tree.nodes if n.type == "TEX_IMAGE"][0]
	old = node.image
	W, H = old.size
	px = np.array(old.pixels[:], dtype=np.float32).reshape(H, W, 4)
	if BODY == "swat":
		keep = {n: cell(px, n).copy() for n in ("skin", "face", "glove")}
		px[..., :3] = lift_shade(px[..., :3])
		for n, was in keep.items():
			cell(px, n)[...] = was
	if BODY == "swat":
		cell(px, "face")[..., :3] = face_tile(None)
	glove = cell(px, "glove")
	glove[..., :3] = np.clip(glove[..., :3] * GLOVE_LIFT, 0, 1)
	img = bpy.data.images.new("team_atlas_new", W, H, alpha=False)
	img.pixels.foreach_set(px.ravel())
	tmp = os.path.join(OUT, "_atlas_tmp.png")
	img.filepath_raw, img.file_format = tmp, "PNG"
	img.save()
	bpy.data.images.remove(img)
	img = bpy.data.images.load(tmp)
	img.pack()
	os.remove(tmp)
	node.image = img
	bpy.data.images.remove(old)
	img.name = "team_atlas"
	return W, H


def tile_of(B, f):
	x, y = B.uv_px(f)
	return (int(x) // CELL, int(y) // CELL) if y < 2 * CELL else None


def open_eyes(B):
	n = B.delete_faces(lambda f: tile_of(B, f) == tile("eye"))
	s = B.delete_faces(lambda f: tile_of(B, f) == tile("webbing") and B.top_bone(f.verts[0]) == "Head"
		and all(1.093 < v.co.z < 1.109 for v in f.verts))
	print("visor faces removed", n, "arm and strap faces", s)


def inside(f, x0, x1, y0, y1, z0, z1):
	return all(x0 <= abs(v.co.x) <= x1 and y0 <= v.co.y <= y1 and z0 <= v.co.z <= z1 for v in f.verts)


def tidy_face(B):
	"""The flat brow bars (over the drawn brows) and the dark block over the nose go; the nose piece, one flat skin colour
	that read as a bar, takes the face tile's picture straight from the front, as the face round it has it."""
	B.bm.faces.ensure_lookup_table()
	brows = B.delete_faces(lambda f: tile_of(B, f) == tile("skin") and inside(f, 0.009, 0.041, -0.040, -0.020, 1.111, 1.129))
	bridge = B.delete_faces(lambda f: tile_of(B, f) not in (tile("face"), tile("skin")) and inside(f, 0.0, 0.012, -0.058, -0.018, 1.050, 1.100))
	face = [(l.vert.co.x, l.vert.co.z, l[B.uv].uv.x, l[B.uv].uv.y) for f in B.bm.faces if tile_of(B, f) == tile("face") for l in f.loops]
	a = np.array(face)
	fit = np.linalg.lstsq(np.c_[a[:, 0], a[:, 1], np.ones(len(a))], a[:, 2:], rcond=None)[0]
	nose = [f for f in B.bm.faces if tile_of(B, f) == tile("skin") and inside(f, 0.0, 0.012, -0.050, -0.022, 1.055, 1.108)]
	for f in nose:
		for l in f.loops:
			l[B.uv].uv = tuple(np.array((l.vert.co.x, l.vert.co.z, 1.0)) @ fit)
	print("brow faces", brows, "bridge faces", bridge, "nose faces retextured", len(nose))


def underarm(B, lod):
	for sgn in (1, -1):
		B.ellipsoid((sgn * 0.064, 0.016, 0.797), (0.034, 0.056, 0.058), "Torso", "camo", 12 if lod == 0 else 8, 8 if lod == 0 else 6, dye=0.45)


def keep_marks(src, out):
	"""The source's asset.extras (the mend marks): a re-export drops them, and a second mend would thicken the body again."""
	was, now = Glb(src).json["asset"].get("extras", {}), Glb(out)
	now.json["asset"].setdefault("extras", {}).update(was)
	write_json(now, out)


def main():
	os.makedirs(OUT, exist_ok=True)
	bpy.ops.wm.read_factory_settings(use_empty=True)
	bpy.ops.import_scene.gltf(filepath=SRC)
	paint_strip(np.random.default_rng(7), BODY)   # fills the tile table; the pixels stay the body's own
	obs = [bpy.data.objects[n] for n in ("LOD0", "LOD1", "LOD2")]
	size = relight(obs[0].data.materials[0])
	for lod, ob in enumerate(obs):
		B = Builder(ob, size)
		if BODY == "swat":
			open_eyes(B)
			tidy_face(B)
		else:
			underarm(B, lod)
		B.finish()
	name = "fc_" + BODY
	for fmt, fn in (("JPEG", name + ".glb"), ("WEBP", name + ".webp.glb")):
		bpy.ops.export_scene.gltf(filepath=os.path.join(OUT, fn), export_format="GLB", export_image_format=fmt,
			export_jpeg_quality=85, export_image_quality=85, export_image_add_webp=False, export_image_webp_fallback=False,
			export_yup=True, export_skins=True, export_animations=False, export_vertex_color="MATERIAL")
		keep_marks(SRC, os.path.join(OUT, fn))


main()
