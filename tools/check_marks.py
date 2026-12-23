"""Holds a finished body's side markers and gloves: armbands end before the elbow's blend (a rigid rim over bending cloth stood
off the arm), the helmet band goes all the way round (open at the front it read as two patches), and both hands draw the painted
glove tile, not the kit's own texels, ending at the wrist. `models.py check --files` runs it.
  python3 tools/check_marks.py <body.glb> [...]"""
import math
import sys

from fix_fingers import Glb, inverse_origin

BLEND = 0.045     # model units before the elbow joint where parts_arms.soft_elbows starts bending the cloth
MAX_GAP = 45.0    # widest degrees of the helmet without a band vertex
CUFF = 0.06       # model units short of the knuckles the glove may reach up the forearm
STRIP = 256       # parts_tiles.STRIP: the painted tile rows added at the atlas's bottom (glTF v runs down)
FINGERS = ("Pinky", "Middle", "Index", "Thumb")


def unit(row):
    top = max(row)
    full = 65535.0 if top > 255 else 255.0 if top > 1.0 else 1.0
    return [v / full for v in row]


def atlas_height(glb):
    """Pixel height of the body's one atlas, read from the PNG, JPEG or WebP header."""
    view = glb.json["bufferViews"][glb.json["images"][0]["bufferView"]]
    at = glb.bin + view.get("byteOffset", 0)
    data = bytes(glb.data[at:at + view["byteLength"]])
    if data[:4] == b"\x89PNG":
        return int.from_bytes(data[20:24], "big")
    if data[12:16] == b"VP8 ":
        return int.from_bytes(data[28:30], "little") & 0x3FFF
    if data[12:16] == b"VP8L":
        return (int.from_bytes(data[21:25], "little") >> 14 & 0x3FFF) + 1
    if data[12:16] == b"VP8X":
        return int.from_bytes(data[27:30], "little") + 1
    i = 2
    while i < len(data):   # JPEG: walk the segments to the frame header
        if data[i + 1] in (0xC0, 0xC1, 0xC2):
            return int.from_bytes(data[i + 5:i + 7], "big")
        i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
    raise ValueError("unknown atlas format")


def vertices(glb, mesh):
    """(position, uv, colour, {joint index: weight}) of every vertex of a mesh."""
    for prim in glb.json["meshes"][mesh]["primitives"]:
        attr = prim["attributes"]
        colour = glb.json["accessors"][attr["COLOR_0"]]
        rows = zip(glb.read(attr["POSITION"], 3), glb.read(attr["TEXCOORD_0"], 2),
                   glb.read(attr["COLOR_0"], 3 if colour["type"] == "VEC3" else 4),
                   glb.read(attr["JOINTS_0"], 4), glb.read(attr["WEIGHTS_0"], 4))
        for pos, uv, col, joints, weights in rows:
            held = {}
            for j, w in zip(joints, unit(weights)):
                held[j] = held.get(j, 0.0) + w
            yield pos, uv, unit(col), held


def widest_gap(points):
    """Degrees of the widest turn round the points' middle (seen from above) that holds none of them."""
    xs, zs = [p[0] for p in points], [p[2] for p in points]
    cx, cz = (min(xs) + max(xs)) / 2, (min(zs) + max(zs)) / 2
    turns = sorted(math.degrees(math.atan2(p[0] - cx, p[2] - cz)) for p in points)
    return max(b - a for a, b in zip(turns, turns[1:] + [turns[0] + 360.0]))


def errors(path):
    glb = Glb(path)
    out = []
    height = atlas_height(glb)
    strip_v = 1.0 - STRIP / height

    def cell(uv):
        return int(uv[0] * 8), int((1.0 - uv[1]) * height / 128)   # parts_tiles: 128 px tiles on a 1024 px wide atlas

    for node in glb.json["nodes"]:
        if "mesh" not in node or "skin" not in node:
            continue
        where = "%s %s" % (path.rsplit("/", 1)[-1], node.get("name"))
        skin = glb.json["skins"][node["skin"]]
        names = [glb.json["nodes"][n]["name"].replace("_", ".") for n in skin["joints"]]
        origin = {n: inverse_origin(m) for n, m in zip(names, glb.read(skin["inverseBindMatrices"], 16))}
        reach = {side: 0.0 for side in "LR"}
        head, bare, hands = [], 0, 0
        gloved, forearm = set(), []
        for pos, uv, col, held in vertices(glb, node["mesh"]):
            bone = names[max(held, key=held.get)]
            marker = col[0] < 0.1 and col[1] > 0.9 and col[2] < 0.5
            if marker and bone.startswith(("UpperArm", "LowerArm")):
                reach[bone[-1]] = max(reach[bone[-1]], abs(pos[0]))
            if marker and bone == "Head":
                head.append(pos)
            if bone.startswith(FINGERS):
                hands += 1
                bare += uv[1] < strip_v
                gloved.add(cell(uv))
            if bone.startswith("LowerArm") and not marker:
                forearm.append((abs(pos[0]), uv))
        for side in "LR":
            end = abs(origin["LowerArm." + side][0]) - BLEND
            if not reach[side] or reach[side] > end + 0.003:
                out.append("%s armband %s: reaches |x| %.3f, must be a band ending by %.3f" % (where, side, reach[side], end))
        gap = widest_gap(head) if head else 360.0
        if gap > MAX_GAP:
            out.append("%s helmet band: open over %.0f degrees (at most %.0f)" % (where, gap, MAX_GAP))
        if not hands or bare:
            out.append("%s gloves: %d of %d finger corners still draw the kit's own texels" % (where, bare, hands))
        cuff = abs(origin["Middle1.L"][0]) - CUFF
        low = min((x for x, uv in forearm if uv[1] >= strip_v and cell(uv) in gloved), default=cuff)
        if low < cuff:
            out.append("%s gloves: run up the forearm to |x| %.3f, must start past %.3f" % (where, low, cuff))
    return out


if __name__ == "__main__":
    found = [e for p in sys.argv[1:] for e in errors(p)]
    for line in found:
        print(line, file=sys.stderr)
    print("check_marks: %d files, %d errors" % (len(sys.argv) - 1, len(found)))
    sys.exit(1 if found else 0)
