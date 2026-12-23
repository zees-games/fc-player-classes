"""Holds a finished body's underarms shut: no hole under either shoulder that shows the inside of the mesh.
The military jacket was open below the armpit, so from the front quarter you looked through the body's side (a notch in the
silhouette in a match). The measure: around each shoulder, from six yaws with the arms held out, half down and down, the
pixels that nothing covers once back faces are culled (as the game draws it) but something does when they are not. Summed per
LOD; the limit allows the slivers between sleeve and jacket. `models.py check --files` runs it. Needs numpy.
  python3 tools/check_armpit.py <body.glb> [...]"""
import math
import sys

from fix_fingers import Glb, inverse_origin
from check_arms import indices

LIMIT = 4200    # hole pixels per LOD: the open jacket read 4851 to 8644, the closed one and SWAT 537 to 3965
DOWN = (0, 45, 70)                  # degrees the arms are lowered from the bind pose
YAWS = (0, 45, -45, 180, 135, -135)
WIDE, BELOW, ABOVE = 0.07, 0.10, 0.05    # the window around the shoulder joint, model units
PIXELS = 280                        # across the window
ARM = ("UpperArm", "LowerArm", "Middle", "Pinky", "Index", "Thumb", "Hand")


def lod_mesh(glb, node):
    """(positions, {side: each vertex's share of that arm}, triangles, {bone: origin}) of one LOD."""
    import numpy as np

    skin = glb.json["skins"][node["skin"]]
    names = [glb.json["nodes"][n]["name"].replace("_", ".") for n in skin["joints"]]
    origin = {n: inverse_origin(m) for n, m in zip(names, glb.read(skin["inverseBindMatrices"], 16))}
    arm = {side: np.array([n.startswith(ARM) and n.endswith("." + side) for n in names]) for side in "LR"}
    pos, shares, tris, base = [], {"L": [], "R": []}, [], 0
    for prim in glb.json["meshes"][node["mesh"]]["primitives"]:
        attr = prim["attributes"]
        pos.append(np.array(glb.read(attr["POSITION"], 3)))
        joints = np.array(glb.read(attr["JOINTS_0"], 4))
        weights = np.array(glb.read(attr["WEIGHTS_0"], 4), float)
        weights /= weights.sum(1)[:, None]
        for side in "LR":
            shares[side].append((weights * arm[side][joints]).sum(1))
        tris.append(np.array(indices(glb, prim["indices"])).reshape(-1, 3) + base)
        base += len(pos[-1])
    return np.vstack(pos), {s: np.concatenate(v) for s, v in shares.items()}, np.vstack(tris), origin


def lowered(pos, shares, origin, degrees):
    """The vertices with both arms turned down about their shoulders."""
    import numpy as np

    out = pos.copy()
    for side in "LR":
        o = np.array(origin["UpperArm." + side])
        angle = -math.copysign(math.radians(degrees), o[0])
        turn = np.array([[math.cos(angle), -math.sin(angle), 0], [math.sin(angle), math.cos(angle), 0], [0, 0, 1]])
        out += shares[side][:, None] * ((out - o) @ turn.T + o - out)
    return out


def holes(pos, tris, shoulder, yaw):
    """Pixels of the window that only back faces cover."""
    import numpy as np

    a = math.radians(yaw)
    across = pos[:, 0] * math.cos(a) - pos[:, 2] * math.sin(a)
    centre = shoulder[0] * math.cos(a) - shoulder[2] * math.sin(a)
    scale = PIXELS / (2 * WIDE)
    height = int((BELOW + ABOVE) * scale)
    xs = ((across - (centre - WIDE)) * scale)[tris]
    ys = ((shoulder[1] + ABOVE - pos[:, 1]) * scale)[tris]
    near = (xs.max(1) >= 0) & (xs.min(1) < PIXELS) & (ys.max(1) >= 0) & (ys.min(1) < height)
    front, any_face = np.zeros((height, PIXELS), bool), np.zeros((height, PIXELS), bool)
    for x, y in zip(xs[near], ys[near]):
        d = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
        left, right = max(int(x.min()), 0), min(int(x.max()) + 2, PIXELS)
        top, bottom = max(int(y.min()), 0), min(int(y.max()) + 2, height)
        if abs(d) < 1e-9 or left >= right or top >= bottom:
            continue
        gx, gy = np.arange(left, right) + 0.5, np.arange(top, bottom)[:, None] + 0.5
        l0 = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / d
        l1 = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / d
        inside = (l0 >= -1e-6) & (l1 >= -1e-6) & (1 - l0 - l1 >= -1e-6)
        any_face[top:bottom, left:right] |= inside
        if d < 0:    # anticlockwise on screen (y runs down): the side glTF draws
            front[top:bottom, left:right] |= inside
    return int((any_face & ~front).sum())


def errors(path):
    glb = Glb(path)
    out = []
    for node in glb.json["nodes"]:
        if "mesh" not in node or "skin" not in node:
            continue
        pos, shares, tris, origin = lod_mesh(glb, node)
        total = 0
        for degrees in DOWN:
            posed = lowered(pos, shares, origin, degrees)
            total += sum(holes(posed, tris, origin["UpperArm." + side], yaw) for side in "LR" for yaw in YAWS)
        if total > LIMIT:
            out.append("%s %s: underarm open, %d hole pixels (limit %d)" % (path.rsplit("/", 1)[-1], node.get("name"), total, LIMIT))
    return out


if __name__ == "__main__":
    found = [e for p in sys.argv[1:] for e in errors(p)]
    for line in found:
        print(line, file=sys.stderr)
    print("check_armpit: %d files, %d errors" % (len(sys.argv) - 1, len(found)))
    sys.exit(1 if found else 0)
