"""Holds how light a finished body's own colours are: the trunk (vest and sleeves), the head (hood and helmet) and the gloves.
SWAT's kit drew near black in the shade of a real match and the gloves dark brown (owner footage), while military, painted
lighter, read fine. The measure is the atlas's texels under LOD0's triangles, weighted by their area on the body (luma of the
stored colour; median, lower quarter and, for the trunk, tenth percentile); no lighting, so the floors are for the albedo. `models.py check --files` runs it.
Needs numpy and Pillow (the atlas is a PNG or WebP).
  python3 tools/check_look.py <body.glb> [...]"""
import io
import sys

from fix_fingers import Glb
from check_arms import indices

# (part, quantile) -> lowest luma. Set between what read black in a match (SWAT trunk 0.23, head 0.14, gloves 0.24) and what
# read fine (military trunk 0.28). The tenth percentile holds the patches: a near black vest and backpack (military 0.069 in
# pack 0.1.2) hide behind a fine median.
FLOORS = {("trunk", 0.5): 0.25, ("trunk", 0.25): 0.19, ("trunk", 0.1): 0.12, ("head", 0.5): 0.16, ("gloves", 0.5): 0.27}
HANDS = ("Hand", "Index", "Middle", "Pinky", "Thumb")


def part(bone):
    if bone.startswith(HANDS):
        return "gloves"
    if bone.startswith(("Head", "Neck")):
        return "head"
    return None if "Leg" in bone or "Foot" in bone else "trunk"


def lumas(path):
    """{part: (sorted luma samples, their cumulative share of the part's area)}."""
    import numpy as np
    from PIL import Image

    glb = Glb(path)
    node = next(n for n in glb.json["nodes"] if n.get("name") == "LOD0" and "mesh" in n)
    joints = [glb.json["nodes"][n]["name"] for n in glb.json["skins"][node["skin"]]["joints"]]
    view = glb.json["bufferViews"][glb.json["images"][0]["bufferView"]]
    at = glb.bin + view.get("byteOffset", 0)
    atlas = Image.open(io.BytesIO(bytes(glb.data[at:at + view["byteLength"]]))).convert("RGB")
    luma = np.array(atlas, float) @ (0.299, 0.587, 0.114) / 255.0
    height, width = luma.shape
    rng = np.random.default_rng(1)
    samples = {}
    for prim in glb.json["meshes"][node["mesh"]]["primitives"]:
        attr = prim["attributes"]
        pos = np.array(glb.read(attr["POSITION"], 3))
        uv = np.array(glb.read(attr["TEXCOORD_0"], 2))
        held = glb.read(attr["JOINTS_0"], 4)
        weights = glb.read(attr["WEIGHTS_0"], 4)
        tris = np.array(indices(glb, prim["indices"])).reshape(-1, 3)
        areas = np.linalg.norm(np.cross(pos[tris[:, 1]] - pos[tris[:, 0]], pos[tris[:, 2]] - pos[tris[:, 0]]), axis=1)
        for tri, area in zip(tris, areas):
            corner = tri[0]
            name = part(joints[held[corner][max(range(4), key=lambda i: weights[corner][i])]])
            if name is None:
                continue
            points = rng.dirichlet((1, 1, 1), 8) @ uv[tri]
            x = np.clip((points[:, 0] * width).astype(int), 0, width - 1)
            y = np.clip((points[:, 1] * height).astype(int), 0, height - 1)
            samples.setdefault(name, []).extend((v, area) for v in luma[y, x])
    out = {}
    for name, pairs in samples.items():
        values = np.array(pairs)
        values = values[values[:, 0].argsort()]
        out[name] = (values[:, 0], values[:, 1].cumsum() / values[:, 1].sum())
    return out


def errors(path):
    found = lumas(path)
    out = []
    for (name, share), floor in FLOORS.items():
        if name not in found:
            out.append("no %s triangles" % name)
            continue
        values, cumulative = found[name]
        got = float(values[min(cumulative.searchsorted(share), len(values) - 1)])
        if got < floor:
            out.append("%s too dark: luma %.3f at quantile %.2f, floor %.2f" % (name, got, share, floor))
    return out


def main():
    bad = 0
    for path in sys.argv[1:]:
        for message in errors(path):
            print("%s: %s" % (path, message))
            bad += 1
    print("check_look: %d files, %d errors" % (len(sys.argv[1:]), bad))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
