# -*- coding: utf-8 -*-
"""Logo round three — developing the grille direction.

The dot field stays (it reads as a speaker grille, which is the product).
What changes between these six is what the mint dots spell out inside it, so
the mark says something about this project rather than "audio" in general.

Each variant is also drawn at favicon size, because a dot texture is the kind
of thing that turns to mush when it shrinks.
"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
from matplotlib.patches import Circle, FancyBboxPatch
from matplotlib.path import Path
from matplotlib.transforms import Affine2D
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
for w in (400, 500, 600, 700):
    fm.fontManager.addfont(os.path.join(HERE, "fonts", "IBMPlexSansThai-%d.ttf" % w))
matplotlib.rcParams["font.family"] = "IBM Plex Sans Thai"
TH = "IBM Plex Sans Thai"

NAVY = "#17304D"
BLUE = "#2F6FB3"
TEAL = "#2E9E8F"
MINT = "#45C7C0"
WHITE = "#FFFFFF"
MUTED = "#7E91A8"
BODY = "#38506B"
CANVAS = "#F7F9FC"

WORDMARK = "JAMAMP"
TAGLINE = "smart bluetooth amplifier"

STEP = 8.4          # grid pitch
R_BASE = 2.9        # plain grille dot
R_MARK = 4.0        # dot that carries the message


# ------------------------------------------------------------------ helpers
def hex_grid(step=STEP, half=7):
    for row in range(-half, half + 1):
        y = 50 + row * step * 0.88
        offset = (step / 2) if row % 2 else 0.0
        for col in range(-half, half + 1):
            yield 50 + col * step + offset, y


def in_circle(x, y, r=39.0):
    return (x - 50) ** 2 + (y - 50) ** 2 <= r ** 2


def in_squircle(x, y, r=40.0, n=4):
    return abs(x - 50) ** n + abs(y - 50) ** n <= r ** n


PICK = Path([(50, 86), (66, 86), (84, 58), (84, 44),
             (84, 24), (62, 10), (50, 4),
             (38, 10), (16, 24), (16, 44),
             (16, 58), (34, 86), (50, 86)],
            [Path.MOVETO, Path.CURVE4, Path.CURVE4, Path.CURVE4,
             Path.CURVE4, Path.CURVE4, Path.CURVE4,
             Path.CURVE4, Path.CURVE4, Path.CURVE4,
             Path.CURVE4, Path.CURVE4, Path.CURVE4])


def in_letter_a(x, y):
    if not (12 <= y <= 84):
        return False
    t = (y - 12) / 72.0
    half = 26 * (1 - t) + 4
    left_c, right_c = 50 - half, 50 + half
    if abs(x - left_c) <= 7 or abs(x - right_c) <= 7:
        return True
    return 30 <= y <= 42 and left_c <= x <= right_c


def draw_dots(ax, inside, mark, r_base=R_BASE, r_mark=R_MARK,
              base_color=NAVY, mark_color=MINT, step=STEP):
    for x, y in hex_grid(step):
        if not inside(x, y):
            continue
        if mark(x, y):
            ax.add_patch(Circle((x, y), r_mark, fc=mark_color, ec="none", zorder=6))
        else:
            ax.add_patch(Circle((x, y), r_base, fc=base_color, ec="none", zorder=5))


# ----------------------------------------------------------------- variants
def v1_wave(ax):
    """A sound wave travelling across the grille."""
    def mark(x, y):
        return abs(y - (50 + 15 * np.sin((x - 12) / 17.0))) < 6.5
    draw_dots(ax, in_circle, mark)


def v2_pulse(ax):
    """Rings spreading out — music arriving over the air."""
    def mark(x, y):
        d = np.hypot(x - 50, y - 50)
        return d < 5 or abs(d - 17) < 3.4 or abs(d - 31) < 3.4
    draw_dots(ax, in_circle, mark)


def v3_strings(ax):
    """Three guitar strings crossing the grille."""
    rows = [50 + k * STEP * 0.88 for k in (-2, 0, 2)]

    def mark(x, y):
        return any(abs(y - r) < 1.5 for r in rows)
    draw_dots(ax, in_circle, mark)


def v4_beam(ax):
    """Sound comes in small and dark, leaves bright — the light output."""
    for x, y in hex_grid():
        if not in_circle(x, y):
            continue
        f = np.clip((x - 12) / 76.0, 0, 1)
        col = BLUE if f < 0.4 else (TEAL if f < 0.68 else MINT)
        spread = abs(y - 50) / 40.0
        r = 2.3 + 2.4 * f * (1 - 0.5 * spread)
        ax.add_patch(Circle((x, y), r, fc=col, ec="none", zorder=5))


def v5_device(ax):
    """The grille sitting in the shape of the box, with its status light."""
    def mark(x, y):
        return abs(y - (50 + 12 * np.sin((x - 16) / 16.0))) < 5.0

    draw_dots(ax, lambda x, y: in_squircle(x, y, 40.0, n=6), mark, step=8.0)
    ax.add_patch(Circle((74, 74), 5.4, fc=MINT, ec="none", zorder=7))
    ax.add_patch(Circle((74, 74), 5.4, fc=CANVAS, ec="none", zorder=6.5))


def v6_wave_out(ax):
    """Music comes in as a wave, leaves on the right as light."""
    for x, y in hex_grid():
        if not in_circle(x, y):
            continue
        on_wave = abs(y - (50 + 13 * np.sin((x - 14) / 16.0))) < 6.0
        if x > 62 and on_wave:
            f = (x - 62) / 28.0
            ax.add_patch(Circle((x, y + (y - 50) * 0.30 * f), 3.5 + 1.1 * f,
                                fc=MINT, ec="none", zorder=6))
        elif on_wave:
            ax.add_patch(Circle((x, y), R_MARK, fc=TEAL, ec="none", zorder=6))
        else:
            ax.add_patch(Circle((x, y), R_BASE, fc=NAVY, ec="none", zorder=5))


VARIANTS = [
    ("6A · Wave", "คลื่นเสียงวิ่งผ่านตะแกรง|บอกว่าเป็นเครื่องเสียงชัดเจน", v1_wave),
    ("6B · Pulse", "วงคลื่นกระจายออกจากกลาง|เพลงที่ส่งเข้ามาแบบไร้สาย", v2_pulse),
    ("6C · Strings", "สายกีตาร์สามเส้นพาดผ่านตะแกรง|ดนตรีกับเครื่องเสียงในภาพเดียว", v3_strings),
    ("6D · Beam", "จุดเล็กมืดด้านซ้าย ใหญ่สว่างด้านขวา|เสียงเข้ามาแล้วกลายเป็นไฟ", v4_beam),
    ("6E · Device", "ตะแกรงอยู่ในทรงตัวเครื่อง|มีไฟสถานะมุมขวาบน", v5_device),
    ("6F · Wave to Light", "เสียงเข้ามาเป็นคลื่น ออกไปทางขวาเป็นไฟ|เล่าสิ่งที่เครื่องนี้ทำทั้งหมด", v6_wave_out),
]


def sheet(name="logo_sheet3.png"):
    fig = plt.figure(figsize=(13.33, 7.6), dpi=150)
    fig.patch.set_facecolor(CANVAS)
    fig.text(0.055, 0.945, "แนว Grille · พัฒนาต่อ 6 แบบ", fontname=TH, fontsize=25,
             fontweight="bold", color=NAVY)
    fig.text(0.055, 0.898, "ตะแกรงลำโพงเหมือนเดิม แต่เปลี่ยนว่าจุดสีมิ้นต์ประกอบเป็นอะไร "
                           "· วงเล็กคือขนาดเท่าไอคอนจริง",
             fontname=TH, fontsize=12.5, color=MUTED)

    for i, (title, note, draw) in enumerate(VARIANTS):
        col, row = i % 3, i // 3
        left = 0.055 + col * 0.315
        bottom = 0.55 - row * 0.455

        ax = fig.add_axes([left, bottom, 0.135, 0.285])
        ax.set_xlim(0, 100); ax.set_ylim(0, 100); ax.axis("off"); ax.set_aspect("equal")
        draw(ax)

        sm = fig.add_axes([left + 0.142, bottom + 0.205, 0.032, 0.066])
        sm.set_xlim(0, 100); sm.set_ylim(0, 100); sm.axis("off"); sm.set_aspect("equal")
        draw(sm)

        tx = fig.add_axes([left + 0.142, bottom, 0.16, 0.20])
        tx.set_xlim(0, 100); tx.set_ylim(0, 100); tx.axis("off")
        tx.text(0, 84, WORDMARK, fontname=TH, fontsize=19, fontweight="bold", color=NAVY)
        tx.text(0, 68, TAGLINE, fontname=TH, fontsize=8, color=MUTED)
        tx.plot([0, 30], [58, 58], color=MINT, lw=2.2, solid_capstyle="round")
        tx.text(0, 38, title, fontname=TH, fontsize=11, fontweight="bold", color=BLUE)
        for k, line in enumerate(note.split("|")):
            tx.text(0, 18 - k * 14, line, fontname=TH, fontsize=8.5, color=BODY)

    fig.savefig(os.path.join(HERE, name), facecolor=CANVAS)
    plt.close(fig)
    print(name)


if __name__ == "__main__":
    sheet()
