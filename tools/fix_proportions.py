#!/usr/bin/env python3
"""Thicken a finished team body's thin limbs and trunk.

  python3 tools/fix_proportions.py FILE.glb...           mend in place
  python3 tools/fix_proportions.py --check FILE.glb...   change nothing, exit 1 if a file is not mended

The kit bodies read as stick figures at play distance, most of all head on. Each vertex is pushed away from the
axis of the bones it is skinned to, by its skin weights, so joints stay smooth, the skeleton, hands and clips do not
change, and every LOD gets the same shape. Only POSITION values (and their bounds) change. The file is
marked (asset.extras.fc_proportions), so running it twice is safe. `models.py stage` runs it.
"""
import json
import struct
import sys

from fix_fingers import Glb, inverse_origin, smoothstep

MARK = "fc_proportions"
VERSION = 1
# Limbs: bone -> (the bone at the far end, thickness factor, where along the bone it is fully in, where it starts to
# fade out). The upper arm eases in so the shoulder pads do not balloon; the forearm fades out so the wrist keeps the
# size the hand was modelled for; the shin does not fade, because the military boot shaft is the thinnest part of it.
LIMBS = {
    "UpperArm": ("LowerArm", 1.20, 0.45, None),
    "LowerArm": ("Middle1", 1.18, 0.0, 0.6),
    "UpperLeg": ("LowerLeg", 1.18, 0.0, None),
    "LowerLeg": ("Foot", 1.22, 0.0, None),
}
# The trunk, scaled about the vertical axis through each bone: (width, depth).
TRUNK = {"Hips": (1.08, 1.05), "Abdomen": (1.08, 1.05), "Torso": (1.08, 1.05)}
FOOT_WIDTH = 1.16
INWARD = 0.3        # how much of a leg's growth toward the other leg is kept, so the thighs do not merge


def shape(names, origins):
    """One function per joint index: vertex -> the displacement that bone asks for (or None)."""
    at = dict(zip(names, origins))

    def limb(bone, side):
        end, factor, full, fade = LIMBS[bone]
        a, b = at[bone + side], at[end + side]
        axis = [b[k] - a[k] for k in range(3)]
        length2 = sum(x * x for x in axis)

        def move(v):
            t = sum((v[k] - a[k]) * axis[k] for k in range(3)) / length2
            grow = factor - 1.0
            if full > 0.0:
                grow *= smoothstep(0.1, full, t)
            if fade is not None:
                grow *= 1.0 - smoothstep(fade, 1.0, t)
            t = min(1.0, max(0.0, t))
            out = [grow * (v[k] - a[k] - t * axis[k]) for k in range(3)]
            if bone.endswith("Leg") and out[0] * a[0] < 0.0:
                out[0] *= INWARD
            return out
        return move

    def trunk(bone):
        origin, (width, depth) = at[bone], TRUNK[bone]
        return lambda v: [(width - 1.0) * (v[0] - origin[0]), 0.0, (depth - 1.0) * (v[2] - origin[2])]

    def foot(side):
        x = at["Foot" + side][0]
        return lambda v: [(FOOT_WIDTH - 1.0) * (v[0] - x), 0.0, 0.0]

    moves = []
    for name in names:
        bone, side = name[:-2], name[-2:]
        if bone in LIMBS and side in (".L", ".R"):
            moves.append(limb(bone, side))
        elif bone == "Foot":
            moves.append(foot(side))
        elif name in TRUNK:
            moves.append(trunk(name))
        else:
            moves.append(None)
    return moves


def write_json(glb, path):
    """Writes the file with its (changed) JSON chunk; the binary chunk is kept as it is."""
    text = json.dumps(glb.json, separators=(",", ":")).encode()
    text += b" " * (-len(text) % 4)
    rest = glb.data[glb.bin - 8:]
    head = struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(text) + len(rest))
    with open(path, "wb") as f:
        f.write(head + struct.pack("<I4s", len(text), b"JSON") + text + rest)


def mend(path, write):
    """Mends one file; returns the number of vertices moved (0 when it is already mended)."""
    glb = Glb(path)
    extras = glb.json["asset"].get("extras", {})
    if extras.get(MARK) == VERSION:
        return 0
    if MARK in extras:
        raise ValueError("%s: mended with other numbers; start from the kit file" % path)
    done, moved = set(), 0
    for node in glb.json["nodes"]:
        if "mesh" not in node or "skin" not in node:
            continue
        skin = glb.json["skins"][node["skin"]]
        names = [glb.json["nodes"][n].get("name", "").replace("_", ".") for n in skin["joints"]]
        moves = shape(names, [inverse_origin(m) for m in glb.read(skin["inverseBindMatrices"], 16)])
        for prim in glb.json["meshes"][node["mesh"]]["primitives"]:
            attrs = prim["attributes"]
            index = attrs["POSITION"]
            if index in done:
                continue
            done.add(index)
            points = glb.read(index, 3)
            joints = glb.read(attrs["JOINTS_0"], 4)
            weights = glb.read(attrs["WEIGHTS_0"], 4)
            for v, (at, fmt) in enumerate(glb.rows(index, 3)):
                out = list(points[v])
                for j, w in zip(joints[v], weights[v]):
                    if w > 0.0 and moves[j]:
                        d = moves[j](points[v])
                        out = [out[k] + w * d[k] for k in range(3)]
                struct.pack_into(fmt, glb.data, at, *out)
                moved += out != points[v]
            after = glb.read(index, 3)
            accessor = glb.json["accessors"][index]
            accessor["min"] = [min(p[k] for p in after) for k in range(3)]
            accessor["max"] = [max(p[k] for p in after) for k in range(3)]
    if write and moved:
        glb.json["asset"].setdefault("extras", {})[MARK] = VERSION
        write_json(glb, path)
    return moved


def main(argv):
    check = "--check" in argv
    paths = [a for a in argv if a != "--check"]
    if not paths:
        print(__doc__, file=sys.stderr)
        return 2
    bad = 0
    for path in paths:
        moved = mend(path, not check)
        print("%s: %d vertices %s" % (path, moved, "to move" if check else "moved"))
        bad += bool(check and moved)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
