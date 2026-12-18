# -*- coding: utf-8 -*-
"""Cover artwork: a duotone shot of the prototype that fades into the page.

The fade is baked into the PNG's alpha so the photo can bleed off the slide
edge without an overlay shape on top of it.
"""
import os
import cv2
import numpy as np
from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
FR = os.path.join(HERE, "frames")

DARK = np.array([0x0A, 0x1B, 0x33], dtype=np.float32)   # shadow tone
LIGHT = np.array([0xD8, 0xEC, 0xFB], dtype=np.float32)  # highlight tone


def duotone(src, crop, ar, name, width=1700, fade=0.42, gamma=0.50):
    img = cv2.imread(os.path.join(FR, src))
    x0, y0, x1, y1 = crop
    cut = img[y0:y1, x0:x1]
    h, w = cut.shape[:2]
    if w / h > ar:
        nw = int(round(h * ar)); off = (w - nw) // 2
        cut = cut[:, off:off + nw]
    else:
        nh = int(round(w / ar)); off = (h - nh) // 2
        cut = cut[off:off + nh, :]
    cut = cv2.resize(cut, (width, int(round(width / ar))), interpolation=cv2.INTER_AREA)

    grey = cv2.cvtColor(cut, cv2.COLOR_BGR2GRAY).astype(np.float32) / 255.0
    grey = np.power(grey, gamma)
    lo, hi = np.percentile(grey, 4), np.percentile(grey, 97)
    grey = np.clip((grey - lo) / max(hi - lo, 1e-3), 0, 1)
    rgb = DARK[None, None, :] + (LIGHT - DARK)[None, None, :] * grey[..., None]
    out = Image.fromarray(rgb.astype(np.uint8), "RGB").convert("RGBA")

    W, H = out.size
    ramp = np.ones((H, W), dtype=np.float32)
    edge = int(W * fade)
    ramp[:, :edge] = np.linspace(0.0, 1.0, edge)[None, :] ** 1.5
    bottom = int(H * 0.16)
    ramp[H - bottom:, :] *= np.linspace(1.0, 0.25, bottom)[:, None]
    out.putalpha(Image.fromarray((ramp * 255).astype(np.uint8), "L"))
    out.save(os.path.join(HERE, name))
    print(name, out.size)


if __name__ == "__main__":
    duotone("raw05.png", (330, 250, 2267, 2160), 0.897, "v5b_cover_photo.png")
