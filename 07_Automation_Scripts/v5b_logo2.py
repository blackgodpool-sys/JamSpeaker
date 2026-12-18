# -*- coding: utf-8 -*-
"""Logo concepts, round two.

Round one was one idea (equaliser bars) drawn six ways. These six come from
six different places instead: a letterform, a control, the product itself, an
abstract idea, a piece of guitar hardware, and a texture.

Everything is built from filled patches rather than strokes, so a mark looks
identical whether it is printed across a page or shrunk to a favicon.
"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
from matplotlib.patches import Circle, Wedge, FancyBboxPatch, Polygon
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


def rrect(ax, x, y, w, h, color, r=None, z=5):
    r = r if r is not None else min(w, h) / 2
    ax.add_patch(FancyBboxPatch((x, y), w, h,
                                boxstyle="round,pad=0,rounding_size=%f" % r,
                                fc=color, ec="none", zorder=z))


def ring(ax, cx, cy, r, width, color, t0=0, t1=360, z=5):
    ax.add_patch(Wedge((cx, cy), r, t0, t1, width=width,
                       facecolor=color, edgecolor="none", zorder=z))


# ------------------------------------------------------------------ concepts
def c1_monogram(ax):
    """Letter A whose crossbar is the speaker slot."""
    ax.add_patch(Polygon([(47, 90), (58, 90), (36, 10), (20, 10)],
                         closed=True, fc=NAVY, ec="none", zorder=5))
    ax.add_patch(Polygon([(42, 90), (53, 90), (80, 10), (64, 10)],
                         closed=True, fc=NAVY, ec="none", zorder=5))
    rrect(ax, 30, 28, 40, 10, MINT, r=5, z=6)
    rrect(ax, 35, 46, 30, 6, NAVY, r=3, z=6)
    rrect(ax, 39, 58, 22, 6, NAVY, r=3, z=6)


def c2_knob(ax):
    """A tone knob — the thing you actually reach for on an amp."""
    ring(ax, 50, 50, 48, 5.5, TEAL, t0=212, t1=328, z=4)
    ax.add_patch(Circle((50, 50), 36, fc=NAVY, ec="none", zorder=5))
    ax.add_patch(Circle((50, 50), 27, fc=CANVAS, ec="none", zorder=6))
    rrect(ax, 46.5, 52, 7, 24, MINT, r=3.5, z=7)
    for ang in (212, 250, 290, 328):
        a = np.radians(ang)
        ax.add_patch(Circle((50 + 44 * np.cos(a), 50 + 44 * np.sin(a)), 2.6,
                            fc=NAVY, ec="none", zorder=6))


def c3_device(ax):
    """The amplifier itself, seen from the front."""
    rrect(ax, 8, 24, 84, 54, NAVY, r=12, z=4)
    rrect(ax, 12, 28, 76, 46, CANVAS, r=9, z=5)
    ax.add_patch(Circle((38, 51), 17, fc=NAVY, ec="none", zorder=6))
    for r in (13.5, 9.5, 5.5):
        ring(ax, 38, 51, r, 2.4, CANVAS, z=7)
    ax.add_patch(Circle((72, 62), 7, fc=NAVY, ec="none", zorder=6))
    ax.add_patch(Circle((72, 40), 5, fc=MINT, ec="none", zorder=6))


def c4_split(ax):
    """Half of the ring is sound, half is light leaving the box."""
    ring(ax, 50, 50, 42, 10, NAVY, t0=100, t1=260, z=5)
    for i in range(7):
        a = np.radians(-74 + i * 24.6)
        rad = 3.2 + 1.5 * np.sin(np.pi * i / 6)
        ax.add_patch(Circle((50 + 37 * np.cos(a), 50 + 37 * np.sin(a)), rad,
                            fc=MINT, ec="none", zorder=6))
    ax.add_patch(Circle((50, 50), 9, fc=NAVY, ec="none", zorder=6))


def c5_jack(ax):
    """A quarter-inch guitar plug — pure amp hardware."""
    rrect(ax, 10, 42, 12, 16, MINT, r=5, z=5)
    rrect(ax, 20, 34, 34, 32, NAVY, r=9, z=5)
    rrect(ax, 52, 43, 34, 14, NAVY, r=7, z=5)
    rrect(ax, 62, 43, 5, 14, CANVAS, r=2.2, z=6)
    rrect(ax, 73, 43, 5, 14, CANVAS, r=2.2, z=6)


def c6_grille(ax):
    """Speaker-grille texture with the signal cutting across it."""
    step, r0 = 9.2, 38.0
    for row in range(-5, 6):
        y = 50 + row * step * 0.88
        offset = (step / 2) if row % 2 else 0
        for col in range(-5, 6):
            x = 50 + col * step + offset
            if (x - 50) ** 2 + (y - 50) ** 2 > r0 ** 2:
                continue
            band = (x - 50) + (y - 50)
            if -14 < band < 14:
                ax.add_patch(Circle((x, y), 4.0, fc=MINT, ec="none", zorder=6))
            else:
                ax.add_patch(Circle((x, y), 3.0, fc=NAVY, ec="none", zorder=5))


CONCEPTS = [
    ("1 · Monogram A", "ตัว A ที่ขีดกลางกลายเป็นช่องลำโพง|เป็นตัวอักษร ไม่ใช่ไอคอนทั่วไป",
     c1_monogram),
    ("2 · Tone Knob", "ปุ่มหมุนปรับเสียง เป็นของที่มีจริง|บนแอมป์ ดูจับต้องได้",
     c2_knob),
    ("3 · The Device", "หน้าตาตัวเครื่องเอง ลำโพงกับไฟสถานะ|บอกว่าเป็นสินค้า ไม่ใช่แอป",
     c3_device),
    ("4 · Sound & Light", "ครึ่งวงทึบคือเสียง อีกครึ่งเป็นจุด|คือไฟที่ส่งไปให้กีตาร์",
     c4_split),
    ("5 · Jack Plug", "หัวแจ็คกีตาร์ บอกทันทีว่าเป็น|เครื่องเสียงสำหรับนักดนตรี",
     c5_jack),
    ("6 · Grille", "ลายรูตะแกรงลำโพง มีแถบสัญญาณพาด|เน้นพื้นผิวมากกว่ารูปทรง",
     c6_grille),
]


def sheet(name="logo_sheet2.png"):
    fig = plt.figure(figsize=(13.33, 7.4), dpi=150)
    fig.patch.set_facecolor(CANVAS)
    fig.text(0.055, 0.935, "แนวคิดโลโก้ · รอบที่ 2", fontname=TH, fontsize=26,
             fontweight="bold", color=NAVY)
    fig.text(0.055, 0.880, "คราวนี้มาจากคนละที่มากัน — ตัวอักษร ปุ่มหมุน ตัวเครื่อง "
                           "แนวคิด อุปกรณ์กีตาร์ และพื้นผิว",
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
        tx.text(0, 57, TAGLINE, fontname=TH, fontsize=8.5, color=MUTED)
        tx.plot([0, 34], [49, 49], color=MINT, lw=2.4, solid_capstyle="round")
        tx.text(0, 32, title, fontname=TH, fontsize=11.5, fontweight="bold", color=BLUE)
        for k, line in enumerate(note.split("|")):
            tx.text(0, 14 - k * 11, line, fontname=TH, fontsize=9, color=BODY)

    fig.savefig(os.path.join(HERE, name), facecolor=CANVAS)
    plt.close(fig)
    print(name)


if __name__ == "__main__":
    sheet()
