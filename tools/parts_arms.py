"""The arms fix_parts.py builds or mends: one sleeve that bends at the elbow (military), a soft elbow on the kit's own arm (SWAT),
and SWAT's trunk gear taken in. check_arms.py holds the finished files to it."""
import bmesh, math
from mathutils import Vector
from fix_fingers import smoothstep
from parts_builder import CAMO_SPAN
from parts_tiles import CELL, tile

ARM_DYE = 0.45   # sleeves carry the side colour: TDM sides did not read from afar (FC judge)
# military sleeve: (|x|, y, z, radius) from the shoulder ball to the wrist; the blend reaches half_w either side of the elbow
SLEEVE = ((0.085, 0.017, 0.832, 0.046), (0.170, 0.017, 0.833, 0.042), (0.206, 0.0172, 0.835, 0.041), (0.2235, 0.0176, 0.837, 0.040),
	(0.241, 0.018, 0.839, 0.039), (0.2585, 0.0184, 0.841, 0.038), (0.279, 0.0187, 0.843, 0.037), (0.320, 0.019, 0.846, 0.034),
	(0.392, 0.019, 0.846, 0.030))
SLEEVE_HALF_W = 0.038


def elbow_x(ob, side):
	arm = ob.find_armature()
	bone = arm.data.bones.get("LowerArm." + side) or arm.data.bones["LowerArm_" + side]
	return abs((ob.matrix_world.inverted() @ arm.matrix_world @ bone.head_local).x)


def _bend(B, v, side, lower, total=1.0):
	v[B.dl].clear()
	if lower < 1.0:
		v[B.dl][B.vg["UpperArm." + side]] = (1.0 - lower) * total
	if lower > 0.0:
		v[B.dl][B.vg["LowerArm." + side]] = lower * total


def sleeve(B, side, sgn, seg, lod):
	"""One tube from shoulder to wrist. Two rigid cones stepped and opened at the bent elbow (the dark notch)."""
	e = elbow_x(B.ob, side)
	rows = SLEEVE if lod < 2 else tuple(SLEEVE[i] for i in (0, 2, 4, 5, 6, 7, 8))
	rings = [[B.bm.verts.new((sgn * x, y + r * math.sin(2 * math.pi * i / seg), z + r * math.cos(2 * math.pi * i / seg)))
		for i in range(seg)] for x, y, z, r in rows]
	faces = []
	for k in range(len(rings) - 1):
		for i in range(seg):
			j = (i + 1) % seg
			quad = (rings[k][i], rings[k][j], rings[k + 1][j], rings[k + 1][i])
			faces.append((B.bm.faces.new(quad if sgn < 0 else quad[::-1]), k))
	ends = [B.bm.faces.new(rings[0] if sgn > 0 else rings[0][::-1]), B.bm.faces.new(rings[-1][::-1] if sgn > 0 else rings[-1])]
	B.bm.normal_update()
	B.part([v for r in rings for v in r], "UpperArm." + side, "camo", ARM_DYE)
	for row, ring in zip(rows, rings):
		for v in ring:
			_bend(B, v, side, smoothstep(e - SLEEVE_HALF_W, e + SLEEVE_HALF_W, row[0]))
	# wrap the camo round the sleeve (angle round the arm, length along it) instead of the planar projection
	col, row = tile("camo")
	for f, k in faces:
		cy, cz = (rows[k][1] + rows[k + 1][1]) / 2, (rows[k][2] + rows[k + 1][2]) / 2
		# one angle per face (its centre) plus the loop's offset, so the face on the seam does not smear the whole tile
		fc = f.calc_center_median()
		fa = math.atan2(fc.y - cy, fc.z - cz)
		for l in f.loops:
			da = (math.atan2(l.vert.co.y - cy, l.vert.co.z - cz) - fa + math.pi) % (2 * math.pi) - math.pi
			ang = 0.5 + (fa + da) / (2 * math.pi)
			along = (abs(l.vert.co.x) - (rows[0][0] + rows[-1][0]) / 2) / CAMO_SPAN + 0.5
			l[B.uv].uv = ((col * CELL + 3 + (0.05 + ang * 0.9) * (CELL - 6)) / B.W, (row * CELL + 3 + along * (CELL - 6)) / B.H)
	for f in ends:
		f.smooth = False
	return ends


def soft_elbows(B, lod):
	"""The kit's sleeve went from upper arm to forearm in one long triangle, so a bent elbow folded it through itself and
	opened a dark slit. Cut rings across the elbow and blend the two bones over them."""
	half_w = 0.045
	cuts = {0: (-0.03, -0.015, 0.0, 0.015, 0.03), 1: (-0.022, 0.0, 0.022), 2: (-0.022, 0.022)}[lod]
	for sgn, side in ((1, "L"), (-1, "R")):
		bones = ("UpperArm." + side, "LowerArm." + side)
		ids = [B.vg[b] for b in bones]
		e = elbow_x(B.ob, side)
		for d in cuts:
			x = sgn * (e + d)
			# by place too: the kit's forearm triangles end on wrist-held corners
			faces = [f for f in B.bm.faces if any(B.top_bone(v) in bones for v in f.verts) and min(sgn * v.co.x for v in f.verts) > 0.15
				and min(sgn * v.co.x for v in f.verts) < e + d < max(sgn * v.co.x for v in f.verts)]
			geom = list({v for f in faces for v in f.verts}) + list({g for f in faces for g in f.edges}) + faces
			bmesh.ops.bisect_plane(B.bm, geom=geom, dist=1e-5, plane_co=(x, 0, 0), plane_no=(1, 0, 0))
		n = 0
		for v in B.bm.verts:
			total = sum(v[B.dl].get(i, 0.0) for i in ids)
			if total > 0.5 and sgn * v.co.x > e - half_w:
				others = [(i, w) for i, w in v[B.dl].items() if i not in ids]
				_bend(B, v, side, smoothstep(e - half_w, e + half_w, sgn * v.co.x), total)
				for i, w in others:
					v[B.dl][i] = w
				n += 1
		print("soft elbow", side, lod, "elbow x", round(e, 3), "verts", n)


def elbow_verts(ob):
	"""The rings at both elbows, which LOD2's collapse has to leave alone or the sleeve folds again."""
	held = set()
	for side in "LR":
		e = elbow_x(ob, side)
		ids = {ob.vertex_groups[n + side].index for n in ("UpperArm.", "LowerArm.")}
		held |= {v.index for v in ob.data.vertices if abs(abs(v.co.x) - e) < 0.05 and sum(g.weight for g in v.groups if g.group in ids) > 0.5}
	return held


def slim_trunk(B, lod):
	"""SWAT read squat: carrier, plates and bags made the trunk as deep as two military ones. What stands off the body's
	core comes most of the way back to it, front and back, and the hip pouches come in."""
	mid, core, keep = 0.015, 0.06, 0.55
	n = 0
	for v in B.bm.verts:
		if (B.top_bone(v) or "") not in ("Hips", "Abdomen", "Torso", "Chest", "Spine") or not 0.6 < v.co.z < 1.0:
			continue
		off = v.co.y - mid
		if abs(off) > core:
			v.co.y = mid + math.copysign(core + (abs(off) - core) * keep, off)
			n += 1
		if v.co.z < 0.86 and abs(v.co.x) > 0.095:
			v.co.x = math.copysign(0.095 + (abs(v.co.x) - 0.095) * keep, v.co.x)
	print("trunk slimmed", lod, n)
