# -*- coding: utf-8 -*-
"""Four small pictures that say what each test does, for the left card of the
main-deck test slides (the words moved to the backup section, 14 Dec).

    python v5b_testfigs.py
"""
import os

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as _fm
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch, Circle, Rectangle, Arc, Wedge

HERE = os.path.dirname(os.path.abspath(__file__))
_FONTS = os.path.join(HERE, os.pardir, "01_Presentation", "Fonts")
for _w in (400, 700):
    _fm.fontManager.addfont(os.path.join(_FONTS, "IBMPlexSansThai-%d.ttf" % _w))
matplotlib.rcParams["font.family"] = "IBM Plex Sans Thai"

INK, BODY, MUTED, LINE = "#17304D", "#38506B", "#7E91A8", "#D7E0EC"
PRI, PRI_S, TEAL, TEAL_S = "#2F6FB3", "#DEEAF7", "#2E9E8F", "#D9EFEB"
WARM, WARM_S, RED = "#D98E3A", "#FAEEDD", "#C8553D"


def canvas():
    fig, ax = plt.subplots(figsize=(3.6, 2.6), dpi=220)
    ax.set_xlim(0, 100); ax.set_ylim(0, 72); ax.axis("off")
    fig.patch.set_alpha(0)
    return fig, ax


def save(fig, name):
    fig.savefig(os.path.join(HERE, name), transparent=True, bbox_inches="tight", pad_inches=0.02)
    plt.close(fig)
    print(name)


def tile(ax, x, y, w, h, fc=PRI_S, ec=PRI):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=3",
                                fc=fc, ec=ec, lw=1.4))


def arrow(ax, a, b, color=MUTED):
    ax.add_patch(FancyArrowPatch(a, b, arrowstyle="-|>", mutation_scale=11, color=color, lw=1.5))


def label(ax, x, y, s, size=8.6, color=INK, bold=True):
    ax.text(x, y, s, ha="center", va="top", fontsize=size, color=color,
            fontweight="bold" if bold else "normal", linespacing=1.15)


# ------------------------------------------------------------------ 1: EQ
def fig_eq():
    fig, ax = canvas()
    # test tone
    tile(ax, 2, 34, 26, 26)
    xs = np.linspace(5, 25, 200)
    ax.plot(xs, 47 + 7 * np.sin((xs - 5) ** 1.6 / 6), color=PRI, lw=1.6)
    label(ax, 15, 30, "เสียงทดสอบ\n20 Hz–20 kHz")
    arrow(ax, (29.5, 47), (36, 47))
    # board
    tile(ax, 37, 34, 26, 26, fc="#E9EEF5", ec=INK)
    ax.add_patch(Rectangle((43, 40), 14, 14, fc=INK, ec=INK))
    for i in range(4):
        for side in (-1, 1):
            yy = 42 + i * 3.4
            ax.plot([50 + side * 7, 50 + side * 9], [yy, yy], color=INK, lw=1.2)
    ax.text(50, 47, "EQ", ha="center", va="center", color="white", fontsize=8, fontweight="bold")
    label(ax, 50, 30, "ตัวกรองจริง\nบนบอร์ด")
    arrow(ax, (64.5, 47), (71, 47))
    # compare
    tile(ax, 72, 34, 26, 26, fc=TEAL_S, ec=TEAL)
    fx = np.linspace(75, 95, 60)
    ax.plot(fx, 41 + 12 / (1 + np.exp((fx - 85) / 2.2)), color=TEAL, lw=1.6)
    for x0 in np.linspace(76, 94, 7):
        ax.scatter(x0, 41 + 12 / (1 + np.exp((x0 - 85) / 2.2)), s=10, color=INK, zorder=3)
    label(ax, 85, 30, "เทียบกับ\nที่ออกแบบไว้")
    ax.text(50, 6, "เส้น = ที่ออกแบบ   จุด = ที่บอร์ดวัดได้", ha="center", va="center",
            fontsize=8, color=MUTED)
    save(fig, "v5b_testfig_eq.png")


# ------------------------------------------------------------------ 2: vocal cut
def speaker(ax, x, y):
    ax.add_patch(FancyBboxPatch((x - 6, y - 9), 12, 18, boxstyle="round,pad=0,rounding_size=2",
                                fc="#E9EEF5", ec=INK, lw=1.3))
    ax.add_patch(Circle((x, y - 2.5), 3.6, fc="white", ec=INK, lw=1.2))
    ax.add_patch(Circle((x, y + 5), 1.5, fc="white", ec=INK, lw=1.0))


def person(ax, x, y, color):
    ax.add_patch(Circle((x, y + 6), 3.4, fc=color, ec="none"))
    ax.add_patch(Wedge((x, y - 4), 7, 0, 180, fc=color, ec="none"))


def note(ax, x, y):
    """An eighth note, drawn: the font has no music glyph."""
    ax.add_patch(matplotlib.patches.Ellipse((x - 1.6, y - 3), 5, 3.6, angle=20, fc=TEAL, ec="none"))
    ax.plot([x + 0.7, x + 0.7], [y - 2.6, y + 7], color=TEAL, lw=1.6)
    ax.plot([x + 0.7, x + 4], [y + 7, y + 3.5], color=TEAL, lw=1.6)


def fig_vocal():
    fig, ax = canvas()
    speaker(ax, 9, 50); speaker(ax, 91, 50)
    ax.text(9, 37, "L", ha="center", fontsize=8, color=MUTED, fontweight="bold")
    ax.text(91, 37, "R", ha="center", fontsize=8, color=MUTED, fontweight="bold")
    # centre: the voice, crossed out
    person(ax, 50, 46, PRI)
    ax.plot([42, 58], [38, 60], color=RED, lw=2.4)
    ax.plot([42, 58], [60, 38], color=RED, lw=2.4)
    label(ax, 50, 33, "เสียงร้องตรงกลาง\nตัดออก", color=RED)
    # sides: the band, kept
    for x in (24, 76):
        note(ax, x, 50)
        label(ax, x, 41, "ดนตรี\nเก็บไว้", color=TEAL, size=8)
    ax.text(50, 6, "แยกตามตำแหน่งในภาพเสียง ไม่ได้แยกตามความถี่", ha="center",
            va="center", fontsize=8, color=MUTED)
    save(fig, "v5b_testfig_vocal.png")


# ------------------------------------------------------------------ 3: latency
def fig_latency():
    fig, ax = canvas()
    tile(ax, 2, 36, 22, 20)
    label(ax, 13, 49.5, "เพลงเข้า", size=9)
    arrow(ax, (25, 46), (33, 46))
    tile(ax, 34, 30, 32, 34, fc=WARM_S, ec=WARM)
    ax.add_patch(Circle((50, 52), 7.5, fc="white", ec=INK, lw=1.6))
    ax.add_patch(Rectangle((48.6, 59.5), 2.8, 2.6, fc=INK))
    ax.plot([50, 50], [52, 57.5], color=INK, lw=1.6)
    ax.plot([50, 54], [52, 49.5], color=WARM, lw=1.8)
    label(ax, 50, 41.5, "คาราโอเกะ + EQ", size=8.4)
    arrow(ax, (67, 46), (75, 46))
    tile(ax, 76, 36, 22, 20, fc=TEAL_S, ec=TEAL)
    label(ax, 87, 49.5, "เพลงออก", size=9)
    ax.text(50, 20, "ช้าลงเท่าไร  ·  ใช้ CPU เท่าไร", ha="center", va="center",
            fontsize=10, color=INK, fontweight="bold")
    ax.text(50, 8, "จับเวลาด้วยนาฬิกาในบอร์ดเอง", ha="center", va="center",
            fontsize=8, color=MUTED)
    save(fig, "v5b_testfig_latency.png")


# ------------------------------------------------------------------ 4: guitar lights
def fig_guitar():
    fig, ax = canvas()
    # phone
    ax.add_patch(FancyBboxPatch((4, 32), 13, 26, boxstyle="round,pad=0,rounding_size=2.5",
                                fc="#E9EEF5", ec=INK, lw=1.3))
    ax.add_patch(Rectangle((6.2, 36), 8.6, 18, fc=PRI_S, ec="none"))
    label(ax, 10.5, 28, "iPhone", size=8)
    arrow(ax, (18.5, 45), (29, 45), color=PRI)
    ax.text(23.7, 49, "เพลง", ha="center", fontsize=7.6, color=PRI, fontweight="bold")
    # speaker
    ax.add_patch(FancyBboxPatch((30, 34), 24, 22, boxstyle="round,pad=0,rounding_size=2.5",
                                fc="#E9EEF5", ec=INK, lw=1.3))
    ax.add_patch(Circle((36, 45), 4, fc="white", ec=INK, lw=1.1))
    ax.add_patch(Circle((48, 45), 4, fc="white", ec=INK, lw=1.1))
    ax.add_patch(Rectangle((40.5, 41.5), 3, 7, fc=PRI, ec="none"))
    label(ax, 42, 30, "ลำโพง", size=8)
    # radio
    for r in (4, 7, 10):
        ax.add_patch(Arc((56, 45), r, r * 1.3, theta1=-45, theta2=45, color=TEAL, lw=1.4))
    ax.text(62, 53, "BLE", ha="center", fontsize=7.6, color=TEAL, fontweight="bold")
    # guitar neck with lit frets
    ax.add_patch(FancyBboxPatch((66, 38), 32, 14, boxstyle="round,pad=0,rounding_size=2",
                                fc="#F3F1EC", ec=LINE, lw=1.0))
    cols = ["#E0B23A", "#B8DA3A", "#5BD64A", "#3AD6A0", "#3AC4E0", "#3A8AE0", "#3A55E0"]
    for i in range(8):
        for s in range(3):
            lit = i >= 2
            ax.scatter(69 + i * 3.9, 41.5 + s * 3.6, s=9,
                       color=cols[min(i - 1, 6)] if lit else "#E3E0D8", zorder=3)
    label(ax, 82, 34, "ไฟคอกีตาร์", size=8)
    ax.text(50, 14, "เพลงต้องไม่ขาด  ·  ไฟต้องเต้นตามจังหวะ", ha="center", va="center",
            fontsize=9.6, color=INK, fontweight="bold")
    save(fig, "v5b_testfig_guitar.png")


if __name__ == "__main__":
    fig_eq()
    fig_vocal()
    fig_latency()
    fig_guitar()
