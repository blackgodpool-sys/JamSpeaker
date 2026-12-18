# -*- coding: utf-8 -*-
"""JamSpeaker enclosure v3: the v2 design widened for the 2.8" screen in landscape.

    ..\\..\\07_Automation_Scripts\\.venv_video\\Scripts\\python.exe build_v3_landscape.py

Why: v2 (made in FreeCAD, 5 Oct 2026) had a portrait window 38 x 56 mm between
the speakers.  The screen that went in on 30 Nov is a 2.8" module used in
landscape (320 x 240, ROT1): its visible area alone is 59.45 mm wide and its
board 86 mm, while v2 leaves 55 mm between the speaker holes.

How: v2's own STEP files are the starting point, so every detail of them is
kept.  Body and back plate are stretched in their plain middle (a slice taken
where the cross-section does not change, checked by slab volumes), the right
speaker moves out with the right half, and the front grille is split at its
centre with the seam hidden under a new solid bezel.  Then the front baffle
gets the screen mount: window, glass pocket, relief for the board's front-side
solder, four bosses with M3 pilot holes.

Screen numbers are from the MSP2807 outline drawing (LCDwiki, V1.0 2024-04-11),
the standard red 14-pin board this module matches.  MEASURE THE REAL BOARD
before printing: PCB 86 x 50, hole pitch 76.08 x 44, glass 69.2 x 50.

Coordinates are v2's "front-down" frame: front face on z = 0, y up, and seen
from the front the viewer's right is -x.  The header end of the board is on the
viewer's right, as tft_ui.c draws it (UI_ROTATION 1).
"""
import os

import cadquery as cq

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, "STEP_for_CAD", "JAMAMP_v2")
OUT_STEP = os.path.join(ROOT, "STEP_for_CAD", "JAMSPEAKER_v3_landscape")
OUT_STL = os.path.join(ROOT, "STL_for_3D_Print", "JAMSPEAKER_v3_landscape")

# ---------------------------------------------------------------- the screen
PCB_L, PCB_W, PCB_T = 86.0, 50.0, 1.6
HOLE_D = 3.2
HOLE_FROM_SD, HOLE_PITCH_L, HOLE_PITCH_W = 3.0, 76.08, 44.0
GLASS_L, GLASS_W, GLASS_FROM_SD = 69.2, 50.0, 6.40
VA_L, VA_W, VA_FROM_SD = 59.45, 45.2, 8.45
STACK = 5.6                       # glass front to PCB back, header excluded
GLASS_TO_PCB_FRONT = STACK - PCB_T

# ---------------------------------------------------------------- v2 facts
W0 = 200.0                        # v2 width
SPK_C = (45.0, 155.0)             # speaker centres (x), holes 55 mm
SPK_HALF = 28.5                   # half the speaker frame: screw holes end at 27.5
BAFFLE_Z = (5.0, 10.0)            # the plate the speakers bolt to
FRONT_Y = (10.0, 76.0)            # the grille opening
GRILLE_OFS = (15.2, 10.2)         # grille origin in body coordinates
GRILLE_W0 = 169.6

CLEAR = 2.0                       # board edge to speaker frame

# The visible area is centred on the front; the board then reaches
# VA_FROM_SD + VA_L/2 towards its SD end and the rest towards the header.
VA_C_ON_PCB = VA_FROM_SD + VA_L / 2                  # from the SD end
REACH_HEADER = PCB_L - VA_C_ON_PCB                   # 47.8
REACH_SD = VA_C_ON_PCB                               # 38.2
REACH = max(REACH_HEADER, REACH_SD)
# both speakers move out evenly by DELTA/2 relative to the new centre
DELTA = round(2 * max(0.0, REACH + CLEAR - ((SPK_C[1] - SPK_C[0]) / 2 - SPK_HALF)) + 0.49)
W = W0 + DELTA
XC, YC = W / 2, (FRONT_Y[0] + FRONT_Y[1]) / 2

# board position: header end towards -x (viewer's right)
X_SD = XC + REACH_SD              # SD end of the board
X_HEADER = X_SD - PCB_L


def box(x0, x1, y0, y1, z0, z1):
    return cq.Solid.makeBox(x1 - x0, y1 - y0, z1 - z0, cq.Vector(x0, y0, z0))


def load(name):
    return cq.importers.importStep(os.path.join(SRC, name)).val()


def stretch(solid, split_x, plain_from, delta):
    """Cut at split_x, move the right side by delta, and fill the gap with a
    copy of the slice [plain_from, plain_from + delta], whose cross-section is
    the same all the way along (so the fill matches both halves)."""
    big = 1000.0
    left = solid.intersect(box(-big, split_x, -big, big, -big, big))
    right = solid.intersect(box(split_x, big, -big, big, -big, big)).translate(cq.Vector(delta, 0, 0))
    mid = solid.intersect(box(plain_from, plain_from + delta, -big, big, -big, big))
    mid = mid.translate(cq.Vector(split_x - plain_from, 0, 0))
    return left.fuse(mid).fuse(right).clean()


def holes_xy():
    xs = (X_SD - HOLE_FROM_SD, X_SD - HOLE_FROM_SD - HOLE_PITCH_L)
    ys = (YC - HOLE_PITCH_W / 2, YC + HOLE_PITCH_W / 2)
    return [(x, y) for x in xs for y in ys]


def body():
    b = stretch(load("00_Body_original_front-down.step"), 100.0, 76.5, DELTA)
    z0, z1 = BAFFLE_Z
    skin = 0.8                                       # in front of the glass
    # ABS shrinks about 0.5-0.7 %: 0.35-0.5 mm over the 69 mm glass, so the
    # glass pocket gets 0.5 mm a side rather than the 0.3 that suits PLA
    va_m, glass_m, pcb_m = 0.5, 0.5, 0.5
    # window through the baffle, the size of the visible area
    b = b.cut(box(XC - VA_L / 2 - va_m, XC + VA_L / 2 + va_m,
                  YC - VA_W / 2 - va_m, YC + VA_W / 2 + va_m, z0 - 1, z1 + 1))
    # pocket for the glass from behind, so the glass sits 0.8 mm behind the baffle front
    g0 = X_SD - GLASS_FROM_SD - GLASS_L
    b = b.cut(box(g0 - glass_m, g0 + GLASS_L + glass_m,
                  YC - GLASS_W / 2 - glass_m, YC + GLASS_W / 2 + glass_m,
                  z0 + skin, z1 + 1))
    # 2 mm relief under the rest of the board (header solder, SD pads) ...
    relief = box(X_HEADER - pcb_m, X_SD + pcb_m, YC - PCB_W / 2 - pcb_m, YC + PCB_W / 2 + pcb_m,
                 z1 - 2.0, z1 + 1)
    # ... except four bosses the board rests on, level with the baffle back
    for x, y in holes_xy():
        relief = relief.cut(cq.Solid.makeCylinder(2.8, 2.0, cq.Vector(x, y, z1 - 2.0)))
    b = b.cut(relief)
    # M3 self-tapping pilot holes, blind, from behind
    for x, y in holes_xy():
        b = b.cut(cq.Solid.makeCylinder(1.25, 4.4, cq.Vector(x, y, z1 - 4.4)))
    return b.clean()


def back_plate():
    return stretch(load("02_Back_plate-down.step"), 60.0, 36.5, DELTA)


def grille():
    g0 = load("03_Grille_front-down.step")
    c = GRILLE_W0 / 2
    big = 1000.0
    left = g0.intersect(box(-big, c, -big, big, -big, big))
    right = g0.intersect(box(c, big, -big, big, -big, big)).translate(cq.Vector(DELTA, 0, 0))
    gc = c + DELTA / 2                               # = XC in body coordinates
    gy = (FRONT_Y[1] - FRONT_Y[0] - 2 * 0.2) / 2     # grille centre in y
    win_m = 1.0
    wx, wy = VA_L / 2 + win_m, VA_W / 2 + win_m
    # solid bezel over the old window and the seam, as tall as the frame opening
    half = max(wx + 11.5, c - 67.0 + 1.0 + DELTA / 2)
    bezel = box(gc - half, gc + half, 4.0, 65.6 - 4.0, 0.0, 5.0)
    g = left.fuse(right).fuse(bezel)
    # the frame's top and bottom bars over the gap
    g = g.fuse(box(c - 1, c + DELTA + 1, 0.0, 4.0, 0.0, 5.0))
    g = g.fuse(box(c - 1, c + DELTA + 1, 65.6 - 4.0, 65.6, 0.0, 5.0))
    g = g.cut(box(gc - wx, gc + wx, gy - wy, gy + wy, -1, 6))
    return g.clean()


# ---------------------------------------------------------------- print support
# Printed front-down, the baffle's front face is a 217 x 66 mm ceiling 5 mm above
# the bed (the recess the grille sits in), and without support it prints as
# spaghetti -- which it did, 8 Dec 2026, on a Bambu X1E with a 0.6 mm nozzle.
# So the body STL carries its own support: a lattice of single-line walls
# standing on the bed in that recess, one layer short of the baffle and clear of
# the frame on every side, so it is a separate shell that pulls out in one piece.
SUP_WALL = 0.7          # one 0.6 mm nozzle line
SUP_PITCH = 7.0         # bridge between walls
SUP_TOP_GAP = 0.6       # two 0.3 mm layers.  0.3 suited ABS; PETG (9 Dec) welds to a
                        # support one layer away, and this lattice must come out
SUP_SIDE_GAP = 0.4      # from the frame, so it does not weld to the body
RECESS_X = (15.0, 15.0 + 170.0 + 47.0)          # the grille opening, after the stretch


def support_lattice():
    x0, x1 = RECESS_X[0] + SUP_SIDE_GAP, RECESS_X[1] - SUP_SIDE_GAP
    y0, y1 = FRONT_Y[0] + SUP_SIDE_GAP, FRONT_Y[1] - SUP_SIDE_GAP
    h = BAFFLE_Z[0] - SUP_TOP_GAP
    t = SUP_WALL
    walls = [box(x0, x1, y0, y0 + t, 0, h), box(x0, x1, y1 - t, y1, 0, h),
             box(x0, x0 + t, y0, y1, 0, h), box(x1 - t, x1, y0, y1, 0, h)]
    x = x0 + SUP_PITCH
    while x < x1 - t:
        walls.append(box(x, x + t, y0, y1, 0, h))
        x += SUP_PITCH
    y = y0 + SUP_PITCH
    while y < y1 - t:
        walls.append(box(x0, x1, y, y + t, 0, h))
        y += SUP_PITCH
    lat = walls[0]
    for w in walls[1:]:
        lat = lat.fuse(w)
    # the opening's corners are rounded (r ~2.3 mm): keep the lattice out of them
    c = 4.0
    for cx, cy in ((x0, y0), (x1 - c, y0), (x0, y1 - c), (x1 - c, y1 - c)):
        lat = lat.cut(box(cx, cx + c, cy, cy + c, -1, h + 1))
    return lat.clean()


# ---------------------------------------------------------------- two-piece body
# The other way round the overhang: cut the 5 mm front frame off as its own part.
# The rest then stands on the baffle's flat front face -- nothing in the air at
# all -- and the frame is a flat ring.  Four 1.75 mm filament pegs line the two
# up when they are glued.
SPLIT_Z = BAFFLE_Z[0]
PEG_D = 1.75 + 0.25           # a filament offcut, with room for glue
PEG_DEPTH_RING, PEG_DEPTH_BODY = 4.0, 4.0
PEGS = [(7.5, 25.0), (7.5, 60.0), (W - 7.5, 25.0), (W - 7.5, 60.0)]   # in the 15 mm side bars


def split_body(b):
    big = 1000.0
    ring = b.intersect(box(-big, big, -big, big, -big, SPLIT_Z))
    rear = b.intersect(box(-big, big, -big, big, SPLIT_Z, big))
    for x, y in PEGS:
        ring = ring.cut(cq.Solid.makeCylinder(PEG_D / 2, PEG_DEPTH_RING + 1,
                                              cq.Vector(x, y, SPLIT_Z - PEG_DEPTH_RING)))
        rear = rear.cut(cq.Solid.makeCylinder(PEG_D / 2, PEG_DEPTH_BODY + 0.01,
                                              cq.Vector(x, y, SPLIT_Z - 0.01)))
    # print orientation: the rear part sits on its new flat face, the ring as it is
    rear = rear.translate(cq.Vector(0, 0, -SPLIT_Z))
    return ring.clean(), rear.clean()


def screen_dummy():
    """The module, for checking the fit: board, glass, and the header block."""
    z1 = BAFFLE_Z[1]
    pcb = box(X_HEADER, X_SD, YC - PCB_W / 2, YC + PCB_W / 2, z1, z1 + PCB_T)
    g0 = X_SD - GLASS_FROM_SD - GLASS_L
    glass = box(g0, g0 + GLASS_L, YC - GLASS_W / 2, YC + GLASS_W / 2, z1 - GLASS_TO_PCB_FRONT, z1)
    header = box(X_HEADER + 0.5, X_HEADER + 3.0, YC - 33.02 / 2 - 1.3, YC + 33.02 / 2 + 1.3,
                 z1 + PCB_T, z1 + PCB_T + 11.17)
    return pcb.fuse(glass).fuse(header)


def speaker_dummies():
    out = []
    for cx in (SPK_C[0], SPK_C[1] + DELTA):
        frame = box(cx - SPK_HALF, cx + SPK_HALF, YC - SPK_HALF, YC + SPK_HALF,
                    BAFFLE_Z[1], BAFFLE_Z[1] + 3.0)
        magnet = cq.Solid.makeCylinder(20.0, 25.0, cq.Vector(cx, YC, BAFFLE_Z[1] + 3.0))
        out.append(frame.fuse(magnet))
    return out


def main():
    os.makedirs(OUT_STEP, exist_ok=True)
    os.makedirs(OUT_STL, exist_ok=True)
    print("DELTA %.0f mm  ->  width %.0f mm" % (DELTA, W), flush=True)
    print("board x %.2f..%.2f (header at %.2f), visible area x %.2f..%.2f"
          % (X_HEADER, X_SD, X_HEADER, XC - VA_L / 2, XC + VA_L / 2), flush=True)
    parts = {
        "01_Body_TFT_landscape_front-down": body(),
        "02_Back_plate-down": back_plate(),
        "03_Grille_landscape_front-down": grille(),
    }
    dummy = screen_dummy()
    spk = speaker_dummies()
    # fit checks: the module against the body and against both speakers
    clash_body = dummy.intersect(parts["01_Body_TFT_landscape_front-down"]).Volume()
    clash_spk = sum(dummy.intersect(s).Volume() for s in spk)
    print("module vs body: %.2f mm3   module vs speakers: %.2f mm3" % (clash_body, clash_spk), flush=True)
    for name, solid in parts.items():
        bb = solid.BoundingBox()
        cq.exporters.export(cq.Workplane().add(solid), os.path.join(OUT_STEP, name + ".step"))
        cq.exporters.export(cq.Workplane().add(solid), os.path.join(OUT_STL, name + ".stl"),
                            tolerance=0.02, angularTolerance=0.15)
        print("%-34s %.1f x %.1f x %.1f mm  vol %.0f mm3  valid %s"
              % (name, bb.xlen, bb.ylen, bb.zlen, solid.Volume(), solid.isValid()), flush=True)
    # the body as it should be printed: with its own break-away support, two
    # separate shells in one file so the slicer keeps them where they belong
    body_solid = parts["01_Body_TFT_landscape_front-down"]
    lattice = support_lattice()
    touch = lattice.intersect(body_solid).Volume()
    print("support lattice vol %.0f mm3, overlap with body %.3f mm3 (must be 0)"
          % (lattice.Volume(), touch), flush=True)
    both = cq.Compound.makeCompound([body_solid, lattice])
    cq.exporters.export(cq.Workplane().add(both),
                        os.path.join(OUT_STL, "01_Body_TFT_landscape_front-down_PRINT_with_support.stl"),
                        tolerance=0.02, angularTolerance=0.15)
    ring, rear = split_body(body_solid)
    for name, solid in (("01a_Front_ring_PRINT", ring), ("01b_Body_rear_PRINT_no_support", rear)):
        cq.exporters.export(cq.Workplane().add(solid), os.path.join(OUT_STL, name + ".stl"),
                            tolerance=0.02, angularTolerance=0.15)
        cq.exporters.export(cq.Workplane().add(solid), os.path.join(OUT_STEP, name + ".step"))
        bb = solid.BoundingBox()
        print("%-34s %.1f x %.1f x %.1f mm  vol %.0f mm3  valid %s"
              % (name, bb.xlen, bb.ylen, bb.zlen, solid.Volume(), solid.isValid()), flush=True)
    cq.exporters.export(cq.Workplane().add(dummy), os.path.join(OUT_STEP, "_check_screen_module.step"))
    cq.exporters.export(cq.Workplane().add(dummy), os.path.join(OUT_STL, "_check_screen_module.stl"))
    for i, s in enumerate(spk):
        cq.exporters.export(cq.Workplane().add(s), os.path.join(OUT_STL, "_check_speaker_%d.stl" % i))
    # the badge is unchanged
    badge = load("04_Badge_JAMAMP.step")
    cq.exporters.export(cq.Workplane().add(badge), os.path.join(OUT_STEP, "04_Badge_JAMAMP.step"))
    cq.exporters.export(cq.Workplane().add(badge), os.path.join(OUT_STL, "04_Badge_JAMAMP.stl"))


if __name__ == "__main__":
    main()
    os._exit(0)          # OCP can crash while Python shuts down on Windows
