# -*- coding: utf-8 -*-
"""A second copy of the deck with the demo clip embedded in the demo slide.

The clip is 252 MB, so this copy is for presenting from a laptop; the plain
deck stays small enough to email or upload.
"""
import os
from pptx import Presentation
from pptx.util import Inches
from pptx.enum.shapes import MSO_SHAPE_TYPE

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "v5b_deck_plain.pptx")
DST = os.path.join(HERE, "v5b_deck_video.pptx")
VIDEO = r"D:\BLE_JoyController_Internship\01_Presentation\Media\IMG_6207.mp4"
POSTER = os.path.join(HERE, "v5b_ph_demo.png")

prs = Presentation(SRC)
demo = list(prs.slides)[14]
photo = next(sh for sh in demo.shapes if sh.shape_type == MSO_SHAPE_TYPE.PICTURE)
left, top, width = photo.left, photo.top, photo.width
photo._element.getparent().remove(photo._element)

height = int(width * 9 / 16)
demo.shapes.add_movie(VIDEO, left, top, width, height,
                      poster_frame_image=POSTER, mime_type="video/mp4")
prs.save(DST)
print("saved", DST, round(os.path.getsize(DST) / 1e6, 1), "MB")
