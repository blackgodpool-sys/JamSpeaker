# -*- coding: utf-8 -*-
"""Logo concepts for the amplifier project.

Six directions, all drawn to the same 100x100 box so they can be compared
fairly, in the deck's own palette. The wordmark is a placeholder — the
product name is the company's call.
"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
from matplotlib.path import Path
from matplotlib.patches import PathPatch, Circle, Wedge, FancyBboxPatch, Polygon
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
WARM = "#D98E3A"
WHITE = "#FFFFFF"
MUTED = "#7E91A8"

WORDMARK = "JAMAMP"
TAGLINE = "smart bluetooth amplifier"


def pick_path(cx=50, cy=46, s=1.0):
    """A guitar plectrum, centred on (cx, cy)."""
    def p(x, y):
        return (cx + (x - 50) * s, cy + (y - 46) * s)
    verts = [p(20, 70), p(30, 86), p(70, 86), p(80, 70),
             p(86, 52), p(64, 20), p(50, 10),
             p(36, 20), p(14, 52), p(20, 70)]
    codes = [Path.MOVETO, Path.CURVE4, Path.CURVE4, Path.CURVE4,
             Path.CURVE4, Path.CURVE4, Path.CURVE4,
             Path.CURVE4, Path.CURVE4, Path.CURVE4]
    return Path(verts, codes)


def arcs(ax, cx, cy, radii, color, lw, t0=35, t1=145, zorder=6):
    for r in radii:
        ax.add_patch(Wedge((cx, cy), r, t0, t1, width=lw, facecolor=color,
                           edgecolor="none", zorder=zorder))


def bar(ax, x, y, w, h, color, zorder=6):
    ax.add_patch(FancyBboxPatch((x - w / 2, y), w, h,
                                boxstyle="round,pad=0,rounding_size=%f" % (w / 2),
                                fc=color, ec="none", zorder=zorder))


# ------------------------------------------------------------------ concepts
def eq_set(ax, cx, cy, heights, w, gap, colors, hi=None):
    n = len(heights)
    span = n * w + (n - 1) * gap
    x0 = cx - span / 2 + w / 2
    for i, h in enumerate(heights):
        col = colors[i] if isinstance(colors, (list, tuple)) else colors
        if hi is not None and i == hi:
            col = MINT
        bar(ax, x0 + i * (w + gap), cy - h / 2, w, h, col, zorder=6)


def c1_pick_eq(ax):
    """Pick with equaliser bars inside — guitar plus tone control."""
    ax.add_patch(PathPatch(pick_path(), fc=NAVY, ec="none", zorder=4))
    eq_set(ax, 50, 46, [18, 30, 42, 26, 14], 6.5, 4.5, WHITE, hi=2)


def c2_eq_ring(ax):
    """Equaliser bars rising inside a ring."""
    ax.add_patch(Circle((50, 50), 40, fc="none", ec=NAVY, lw=7, zorder=4))
    eq_set(ax, 50, 50, [16, 26, 38, 30, 20], 7.5, 4.5, BLUE, hi=2)


def c3_speaker(ax):
    """A speaker cone with sound leaving to the right."""
    ax.add_patch(Polygon([(22, 36), (38, 36), (56, 18), (56, 82), (38, 64), (22, 64)],
                         closed=True, fc=NAVY, ec="none", zorder=5,
                         joinstyle="round"))
    for r, col in ((16, BLUE), (26, TEAL), (36, MINT)):
        ax.add_patch(Wedge((56, 50), r, -38, 38, width=5.5,
                           facecolor=col, edgecolor="none", zorder=4))


def c4_sound_to_light(ax):
    """Bars growing left to right: sound turning into light."""
    n = 11
    for i in range(n):
        x = 14 + i * 7.2
        env = np.sin(np.pi * (i + 0.6) / (n + 0.2))
        h = 14 + 52 * env ** 1.3
        frac = i / (n - 1.0)
        col = BLUE if frac < 0.55 else (TEAL if frac < 0.8 else MINT)
        bar(ax, x, 50 - h / 2, 5.0, h, col)


def c5_app_icon(ax):
    """Squircle app mark carrying the sound-to-light bars."""
    ax.add_patch(FancyBboxPatch((8, 8), 84, 84,
                                boxstyle="round,pad=0,rounding_size=22",
                                fc=NAVY, ec="none", zorder=4))
    n = 7
    for i in range(n):
        x = 29 + i * 7.0
        env = np.sin(np.pi * (i + 0.6) / (n + 0.2))
        h = 14 + 40 * env ** 1.2
        col = WHITE if i < 4 else MINT
        bar(ax, x, 50 - h / 2, 5.0, h, col, zorder=6)


def c6_pick_negative(ax):
    """Pick cut out of a filled circle, bars in the negative space."""
    ax.add_patch(Circle((50, 50), 42, fc=BLUE, ec="none", zorder=4))
    ax.add_patch(PathPatch(pick_path(50, 52, 0.80), fc=WHITE, ec="none", zorder=5))
    eq_set(ax, 50, 50, [14, 24, 34, 21, 12], 5.0, 3.6, BLUE, hi=2)


CONCEPTS = [
    ("1 · Pick + EQ", "ปิ๊กกีตาร์กับแท่งปรับเสียง — บอกทั้งดนตรีและการแต่งเสียง", c1_pick_eq),
    ("2 · EQ Ring", "แท่ง EQ ในวงกลม — สื่อถึงการปรับแต่งเสียง", c2_eq_ring),
    ("3 · Speaker", "ลำโพงกับคลื่นเสียงที่ออกมา — ตรงไปตรงมาที่สุด", c3_speaker),
    ("4 · Sound to Light", "แท่งไล่ระดับจากน้ำเงินไปมิ้นต์ — เสียงกลายเป็นไฟ", c4_sound_to_light),
    ("5 · App Tile", "ทรงไอคอนแอป ใช้บนหน้าจอหรือสติกเกอร์ได้", c5_app_icon),
    ("6 · Pick Negative", "ปิ๊กเป็นพื้นที่ว่างในวงกลม — จำง่ายแม้ย่อเล็ก", c6_pick_negative),
]


def sheet():
    fig = plt.figure(figsize=(13.33, 7.4), dpi=150)
    fig.patch.set_facecolor("#F7F9FC")
    fig.text(0.055, 0.935, "แนวคิดโลโก้", fontname=TH, fontsize=26,
             fontweight="bold", color=NAVY)
    fig.text(0.055, 0.880, "6 ทิศทาง · ชื่อ JAMAMP เป็นชื่อสมมติไว้ดูสัดส่วน ยังเปลี่ยนได้",
             fontname=TH, fontsize=13, color=MUTED)

    for i, (title, note, draw) in enumerate(CONCEPTS):
        col, row = i % 3, i // 3
        left = 0.055 + col * 0.315
        bottom = 0.50 - row * 0.44

        ax = fig.add_axes([left, bottom, 0.145, 0.30])
        ax.set_xlim(0, 100); ax.set_ylim(0, 100); ax.axis("off")
        ax.set_aspect("equal")
        draw(ax)

        tx = fig.add_axes([left + 0.158, bottom, 0.148, 0.30])
        tx.set_xlim(0, 100); tx.set_ylim(0, 100); tx.axis("off")
        tx.text(0, 70, WORDMARK, fontname=TH, fontsize=21, fontweight="bold", color=NAVY)
        tx.text(0, 56, TAGLINE, fontname=TH, fontsize=8.5, color=MUTED)
        tx.plot([0, 34], [48, 48], color=MINT, lw=2.4, solid_capstyle="round")
        tx.text(0, 30, title, fontname=TH, fontsize=11.5, fontweight="bold", color=BLUE)
        tx.text(0, 4, note, fontname=TH, fontsize=9, color="#38506B", wrap=True)

    fig.savefig(os.path.join(HERE, "logo_sheet.png"), facecolor="#F7F9FC")
    plt.close(fig)
    print("logo_sheet.png")


def single(idx, name):
    """One concept at poster size, plus a tiny version to check it still reads."""
    title, note, draw = CONCEPTS[idx]
    fig = plt.figure(figsize=(6, 6), dpi=200)
    fig.patch.set_alpha(0)
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, 100); ax.set_ylim(0, 100)
    ax.axis("off"); ax.set_aspect("equal")
    draw(ax)
    fig.savefig(os.path.join(HERE, name + ".png"), transparent=True)
    fig.savefig(os.path.join(HERE, name + ".svg"), transparent=True)
    plt.close(fig)
    print(name + ".png / .svg")


if __name__ == "__main__":
    sheet()
