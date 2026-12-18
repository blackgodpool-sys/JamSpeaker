# -*- coding: utf-8 -*-
"""Preview pictures of enclosure v3 straight from its STL files (no CAD needed).

    python preview_v3.py

front.png  the front as a person sees it: body, grille, the screen behind it
rear.png   the baffle from inside, with the screen module and the speakers in
           place, to check the mount
"""
import os
import struct

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
STL = os.path.join(os.path.dirname(HERE), "STL_for_3D_Print", "JAMSPEAKER_v3_landscape")
OUT = os.path.join(os.path.dirname(HERE), "Renders_v3")
GRILLE_OFS = np.array([15.2, 10.2, 0.0])


def load(name, ofs=None):
    b = open(os.path.join(STL, name), "rb").read()
    if b[:5] == b"solid" and b"facet" in b[:400]:
        v = [list(map(float, l.split()[1:])) for l in b.decode(errors="ignore").splitlines()
             if l.strip().startswith("vertex")]
        t = np.array(v, float).reshape(-1, 3, 3)
    else:
        n = struct.unpack("<I", b[80:84])[0]
        a = np.frombuffer(b[84:84 + n * 50], dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]))
        t = a["v"].reshape(-1, 3, 3).astype(float)
    if ofs is not None:
        t = t + ofs
    return t


def render(parts, view, path, scale=4.0, pad=20, clip=None):
    """parts: [(triangles, rgb)].  view 'front' looks along +z (viewer's right is -x),
    'rear' looks along -z.  clip=(zmin, zmax) keeps only triangles inside."""
    allv = np.concatenate([p[0].reshape(-1, 3) for p in parts])
    xmin, xmax = allv[:, 0].min(), allv[:, 0].max()
    ymin, ymax = allv[:, 1].min(), allv[:, 1].max()
    Wp = int((xmax - xmin) * scale) + 2 * pad
    Hp = int((ymax - ymin) * scale) + 2 * pad
    im = Image.new("RGB", (Wp, Hp), (246, 248, 251))
    d = ImageDraw.Draw(im)
    light = np.array([0.35, 0.5, -0.8]) if view == "front" else np.array([-0.35, 0.5, 0.8])
    light /= np.linalg.norm(light)
    items = []
    for tris, rgb in parts:
        if clip is not None:
            zc = tris[:, :, 2].mean(1)
            tris = tris[(zc >= clip[0]) & (zc <= clip[1])]
        n = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
        ln = np.linalg.norm(n, axis=1)
        ok = ln > 1e-9
        tris, n = tris[ok], n[ok] / ln[ok, None]
        facing = n[:, 2] < 0 if view == "front" else n[:, 2] > 0
        tris, n = tris[facing], n[facing]
        shade = 0.45 + 0.55 * np.clip(n @ light * (1 if view == "front" else 1), 0, 1)
        depth = tris[:, :, 2].mean(1)
        if view == "rear" and clip is not None:
            # from inside, deeper surfaces are darker, so pockets and bosses read
            shade = shade * (0.55 + 0.45 * np.clip((depth - 4) / 8, 0, 1))
        for t, s, z in zip(tris, shade, depth):
            items.append((z, t, tuple(int(c * s) for c in rgb)))
    # far first: from the front that is large z, from behind small z
    items.sort(key=lambda e: -e[0] if view == "front" else e[0])
    for _, t, col in items:
        if view == "front":
            xs = pad + (xmax - t[:, 0]) * scale
        else:
            xs = pad + (t[:, 0] - xmin) * scale
        ys = pad + (ymax - t[:, 1]) * scale
        d.polygon(list(zip(xs, ys)), fill=col)
    im.save(path)
    return im


def main():
    os.makedirs(OUT, exist_ok=True)
    body = load("01_Body_TFT_landscape_front-down.stl")
    grille = load("03_Grille_landscape_front-down.stl", GRILLE_OFS)
    screen = load("_check_screen_module.stl")
    spk = [load("_check_speaker_%d.stl" % i) for i in (0, 1)]
    render([(body, (236, 238, 242)), (grille, (52, 56, 64)), (screen, (40, 120, 200))],
           "front", os.path.join(OUT, "front.png"))
    # from inside: only the front 15 mm of the body, so the baffle shows
    render([(body, (225, 228, 234)), (screen, (40, 120, 200))] + [(s, (150, 110, 70)) for s in spk],
           "rear", os.path.join(OUT, "rear_with_parts.png"), clip=(-1, 40))
    render([(body, (225, 228, 234))], "rear", os.path.join(OUT, "rear_baffle.png"), clip=(-1, 15))
    print("wrote", OUT)


if __name__ == "__main__":
    main()
