# -*- coding: utf-8 -*-
"""Trim the enclosure renders to the object itself.

The renders come out of the Three.js page on a 2400x1350 transparent canvas
with the model sitting in the middle, so a lot of each file is empty. Cropping
to the alpha bounding box lets the slides place them by real size.
"""
import os
from PIL import Image

SRC = r"D:\BLE_JoyController_Internship\01_Presentation\Media\3D_Renders"
HERE = os.path.dirname(os.path.abspath(__file__))
PAD = 14

for name in ("01_hero_front", "02_front_straight", "03_xray_inside",
             "04_cutaway_top", "05_exploded"):
    im = Image.open(os.path.join(SRC, name + ".png")).convert("RGBA")
    box = im.split()[-1].getbbox()
    box = (max(0, box[0] - PAD), max(0, box[1] - PAD),
           min(im.width, box[2] + PAD), min(im.height, box[3] + PAD))
    out = im.crop(box)
    path = os.path.join(HERE, "rnd_" + name[3:] + ".png")
    out.save(path)
    print(os.path.basename(path), out.size, "AR %.2f" % (out.width / out.height))
