"""Holds a finished body's elbows to one sleeve that bends: rings blended between the two arm bones, and no triangle that
jumps from one bone to the other (what opened SWAT's inner-elbow slit and stepped the military sleeve). `models.py check --files` runs it.
  python3 tools/check_arms.py <body.glb> [...]"""
import struct
import sys

from fix_fingers import Glb, inverse_origin

NEAR = 0.035    # model units either side of the elbow joint
JUMP = 0.8      # most the forearm's share may differ between two corners of a triangle there
BLENDED = 8     # fewest corners near each elbow that both bones hold
INDEX = {5121: "B", 5123: "H", 5125: "I"}


def indices(glb, index):
    acc = glb.json["accessors"][index]
    view = glb.json["bufferViews"][acc["bufferView"]]
    at = glb.bin + view.get("byteOffset", 0) + acc.get("byteOffset", 0)
    return struct.unpack_from("<%d%s" % (acc["count"], INDEX[acc["componentType"]]), glb.data, at)


def errors(path):
    glb = Glb(path)
    out = []
    for node in glb.json["nodes"]:
        if "mesh" not in node or "skin" not in node:
            continue
        skin = glb.json["skins"][node["skin"]]
        names = [glb.json["nodes"][n]["name"].replace("_", ".") for n in skin["joints"]]
        origin = {n: inverse_origin(m) for n, m in zip(names, glb.read(skin["inverseBindMatrices"], 16))}
        for side in "LR":
            elbow = origin["LowerArm." + side][0]
            upper, lower = names.index("UpperArm." + side), names.index("LowerArm." + side)
            blended, jumps = 0, 0
            for prim in glb.json["meshes"][node["mesh"]]["primitives"]:
                attr = prim["attributes"]
                pos = glb.read(attr["POSITION"], 3)
                joints, weights = glb.read(attr["JOINTS_0"], 4), glb.read(attr["WEIGHTS_0"], 4)
                share = []
                for j, w in zip(joints, weights):
                    full = 65535.0 if max(w) > 255 else 255.0 if max(w) > 1.0 else 1.0
                    held = {upper: 0.0, lower: 0.0}
                    for bone, value in zip(j, w):
                        if bone in held:
                            held[bone] += value / full
                    total = held[upper] + held[lower]
                    share.append(held[lower] / total if total > 0.5 else None)
                near = [abs(p[0] - elbow) < NEAR for p in pos]
                blended += sum(1 for s, n in zip(share, near) if n and s is not None and 0.1 < s < 0.9)
                idx = indices(glb, prim["indices"])
                for k in range(0, len(idx), 3):
                    tri = idx[k:k + 3]
                    got = [share[i] for i in tri if share[i] is not None]
                    if len(got) == 3 and any(near[i] for i in tri) and max(got) - min(got) > JUMP:
                        jumps += 1
            if blended < BLENDED or jumps:
                out.append("%s %s elbow %s: %d blended corners (need %d), %d triangles jump between the arm bones"
                           % (path.rsplit("/", 1)[-1], node.get("name"), side, blended, BLENDED, jumps))
    return out


if __name__ == "__main__":
    found = [e for p in sys.argv[1:] for e in errors(p)]
    for line in found:
        print(line, file=sys.stderr)
    print("check_arms: %d files, %d errors" % (len(sys.argv) - 1, len(found)))
    sys.exit(1 if found else 0)
