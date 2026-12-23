#!/usr/bin/env python3
"""Give a finished team body's rigid fingers their joints.

  python3 tools/fix_fingers.py FILE.glb...           mend in place
  python3 tools/fix_fingers.py --check FILE.glb...   list rigid vertices, change nothing, exit 1 if any

The kit skeleton has no ring finger, and the prepared bodies skin it (and at LOD1 and LOD2 every finger) to `Middle1`,
which is the palm's bone: those fingers stick out straight from a closed hand. This hands the `Middle1` weight of the
vertices past the knuckle to `Middle2` and `Middle3` along the finger (the rule game-fatal-contact's
game/fc_body_fingers.gd applies at load time). Only the joint and weight bytes change, so the file keeps its size.
A file with no rigid vertex is not written, so running it twice is safe. `models.py stage` runs it.
"""
import json
import struct
import sys

PALM, KNUCKLE, TIP = "Middle1", "Middle2", "Middle3"
BLEND = 0.12        # how far to each side of a joint the skin blends, as a share of the palm bone's length
MIN_WEIGHT = 0.02   # the least weight worth moving
FLOAT, UBYTE, USHORT = 5126, 5121, 5123
FMT = {FLOAT: "f", UBYTE: "B", USHORT: "H"}


class Glb:
    def __init__(self, path):
        with open(path, "rb") as f:
            self.data = bytearray(f.read())
        if self.data[:4] != b"glTF":
            raise ValueError("%s: not a GLB" % path)
        length = struct.unpack_from("<I", self.data, 12)[0]
        self.json = json.loads(self.data[20:20 + length])
        self.bin = 20 + length + 8

    def rows(self, index, width):
        """(byte offset, struct format) of every element of an accessor of `width` components."""
        acc = self.json["accessors"][index]
        view = self.json["bufferViews"][acc["bufferView"]]
        fmt = "<%d%s" % (width, FMT[acc["componentType"]])
        start = self.bin + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
        stride = view.get("byteStride", struct.calcsize(fmt))
        return [(start + i * stride, fmt) for i in range(acc["count"])]

    def read(self, index, width):
        return [list(struct.unpack_from(fmt, self.data, at)) for at, fmt in self.rows(index, width)]


def inverse_origin(m):
    """The bone's origin in skin space, from its column-major inverse bind matrix."""
    a = [[m[c * 4 + r] for c in range(3)] for r in range(3)]
    t = [m[12], m[13], m[14]]

    def det(x):
        return (x[0][0] * (x[1][1] * x[2][2] - x[1][2] * x[2][1])
                - x[0][1] * (x[1][0] * x[2][2] - x[1][2] * x[2][0])
                + x[0][2] * (x[1][0] * x[2][1] - x[1][1] * x[2][0]))

    d = det(a)
    out = []
    for col in range(3):
        swapped = [[-t[r] if c == col else a[r][c] for c in range(3)] for r in range(3)]
        out.append(det(swapped) / d)
    return out


def smoothstep(lo, hi, x):
    s = min(1.0, max(0.0, (x - lo) / (hi - lo)))
    return s * s * (3.0 - 2.0 * s)


def chains(glb, skin):
    """Per hand: the three joint indices, the palm bone's origin, the finger's axis and the two joints' distances."""
    names = [glb.json["nodes"][n].get("name", "").replace("_", ".") for n in skin["joints"]]
    matrices = glb.read(skin["inverseBindMatrices"], 16)
    out = []
    for side in (".L", ".R"):
        if not all(bone + side in names for bone in (PALM, KNUCKLE, TIP)):
            continue
        ids = [names.index(bone + side) for bone in (PALM, KNUCKLE, TIP)]
        root, knuckle, tip = (inverse_origin(matrices[i]) for i in ids)
        v = [knuckle[k] - root[k] for k in range(3)]
        first = sum(x * x for x in v) ** 0.5
        axis = [x / first for x in v]
        second = sum((tip[k] - root[k]) * axis[k] for k in range(3))
        out.append((ids, root, axis, first, second))
    return out


def give(joints, weights, bone, share):
    """Adds `share` of `bone` to one vertex: its own slot, or the lightest when that is lighter."""
    if share <= 0.0:
        return
    for i in range(len(joints)):
        if joints[i] == bone and weights[i] > 0.0:
            weights[i] += share
            return
    least = weights.index(min(weights))
    if weights[least] < share:
        joints[least] = bone
        weights[least] = share


def mend(path, write):
    """Mends one file; returns {mesh name: rigid vertices found}."""
    glb = Glb(path)
    found = {}
    for node in glb.json["nodes"]:
        if "mesh" not in node or "skin" not in node:
            continue
        hands = chains(glb, glb.json["skins"][node["skin"]])
        for prim in glb.json["meshes"][node["mesh"]]["primitives"]:
            attrs = prim["attributes"]
            if glb.json["accessors"][attrs["WEIGHTS_0"]]["componentType"] != FLOAT:
                raise ValueError("%s: only float weights are handled" % path)
            points = glb.read(attrs["POSITION"], 3)
            joints = glb.read(attrs["JOINTS_0"], 4)
            weights = glb.read(attrs["WEIGHTS_0"], 4)
            along = [{h: sum((p[k] - hand[1][k]) * hand[2][k] for k in range(3)) for h, hand in enumerate(hands)}
                     for p in points]
            # A finger bent at the skin's own blend keeps some palm weight; only a mostly-palm vertex well past the
            # knuckle is rigid.
            rigid = 0
            for v in range(len(points)):
                for h, (ids, _, _, first, _) in enumerate(hands):
                    held = sum(w for j, w in zip(joints[v], weights[v]) if j == ids[0])
                    if held > 0.5 and along[v][h] > first * (1.0 + BLEND):
                        rigid += 1
            found[node.get("name", "?")] = found.get(node.get("name", "?"), 0) + rigid
            if not rigid or not write:
                continue
            joint_rows = glb.rows(attrs["JOINTS_0"], 4)
            weight_rows = glb.rows(attrs["WEIGHTS_0"], 4)
            for v in range(len(points)):
                changed = False
                for h, (ids, _, _, first, second) in enumerate(hands):
                    for slot in range(4):
                        share = weights[v][slot]
                        if joints[v][slot] != ids[0] or share < MIN_WEIGHT:
                            continue
                        past = smoothstep(first * (1.0 - BLEND), first * (1.0 + BLEND), along[v][h])
                        if past <= 0.0:
                            continue
                        tip = smoothstep(second - first * BLEND, second + first * BLEND, along[v][h]) * past
                        weights[v][slot] = share * (1.0 - past)
                        give(joints[v], weights[v], ids[1], share * (past - tip))
                        give(joints[v], weights[v], ids[2], share * tip)
                        changed = True
                if not changed:
                    continue
                total = max(sum(weights[v]), 0.0001)
                weights[v] = [w / total for w in weights[v]]
                joints[v] = [j if w > 0.0 else 0 for j, w in zip(joints[v], weights[v])]
                struct.pack_into(joint_rows[v][1], glb.data, joint_rows[v][0], *joints[v])
                struct.pack_into(weight_rows[v][1], glb.data, weight_rows[v][0], *weights[v])
    if write and any(found.values()):
        with open(path, "wb") as f:
            f.write(glb.data)
    return found


def main(argv):
    check = "--check" in argv
    paths = [a for a in argv if a != "--check"]
    if not paths:
        print(__doc__, file=sys.stderr)
        return 2
    bad = 0
    for path in paths:
        found = mend(path, not check)
        total = sum(found.values())
        detail = ", ".join("%s %d" % kv for kv in sorted(found.items()))
        print("%s: %d rigid finger vertices%s (%s)" % (path, total, "" if check or not total else " mended", detail))
        bad += bool(check and total)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
