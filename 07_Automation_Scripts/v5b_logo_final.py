# -*- coding: utf-8 -*-
"""Final logo assets — the "Beam" grille mark.

Dots on a speaker-grille pattern grow and brighten from left to right: the
signal enters small and dark, leaves large and lit. Everything is built from
circles, so the mark is resolution independent and survives being shrunk.

Outputs PNG (transparent) and SVG for: full colour, one colour, reversed for
dark backgrounds, a horizontal and a vertical lockup, and an app icon.
"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as fm
from matplotlib.patches import Circle, FancyBboxPatch
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
OUTDIR = os.path.join(HERE, "logo_out")
os.makedirs(OUTDIR, exist_ok=True)
# The only two weights the project keeps; the logo asks for no others.
FONTS = os.path.join(HERE, os.pardir, "01_Presentation", "Fonts")
for w in (400, 700):
    fm.fontManager.addfont(os.path.join(FONTS, "IBMPlexSansThai-%d.ttf" % w))
matplotlib.rcParams["font.family"] = "IBM Plex Sans Thai"
matplotlib.rcParams["svg.fonttype"] = "path"      # text travels as outlines
TH = "IBM Plex Sans Thai"

NAVY = "#17304D"
BLUE = "#2F6FB3"
TEAL = "#2E9E8F"
MINT = "#45C7C0"
WHITE = "#FFFFFF"
MUTED = "#7E91A8"
BODY = "#38506B"
CANVAS = "#F7F9FC"
DEEP = "#0A1B33"

WORDMARK = "JAMAMP"
TAGLINE = "smart bluetooth amplifier"

STEP = 8.4
R_MIN, R_MAX = 2.2, 4.0


def grid(step=STEP, half=7):
    for row in range(-half, half + 1):
        y = 50 + row * step * 0.88
        offset = (step / 2) if row % 2 else 0.0
        for col in range(-half, half + 1):
            yield 50 + col * step + offset, y


def beam_dots(ax, palette=None, flat=None, r_scale=1.0):
    """palette: list of 4 colours left→right. flat: one colour for every dot."""
    palette = palette or [BLUE, BLUE, TEAL, MINT]
    for x, y in grid():
        if (x - 50) ** 2 + (y - 50) ** 2 > 39.0 ** 2:
            continue
        f = float(np.clip((x - 12) / 76.0, 0, 1))
        spread = abs(y - 50) / 40.0
        r = (R_MIN + (R_MAX - R_MIN) * f * (1 - 0.45 * spread)) * r_scale
        col = flat or palette[min(3, int(f * 4))]
        ax.add_patch(Circle((x, y), r, fc=col, ec="none"))


def mark_axes(fig, rect):
    ax = fig.add_axes(rect)
    ax.set_xlim(0, 100); ax.set_ylim(0, 100)
    ax.axis("off"); ax.set_aspect("equal")
    return ax


def save(fig, name, transparent=True, face=None):
    # passing facecolor=None explicitly defeats transparent=True, so only
    # pass it when there really is a background colour to paint
    extra = {"facecolor": face} if face else {}
    for ext in ("png", "svg"):
        fig.savefig(os.path.join(OUTDIR, "%s.%s" % (name, ext)),
                    transparent=transparent, **extra)
    plt.close(fig)
    print(name + ".png / .svg")


# ------------------------------------------------------------------- assets
def mark(name, flat=None, palette=None, size=6.0):
    fig = plt.figure(figsize=(size, size), dpi=300)
    beam_dots(mark_axes(fig, [0, 0, 1, 1]), palette=palette, flat=flat)
    save(fig, name)


def icon():
    fig = plt.figure(figsize=(6, 6), dpi=300)
    ax = mark_axes(fig, [0, 0, 1, 1])
    ax.add_patch(FancyBboxPatch((0, 0), 100, 100,
                                boxstyle="round,pad=0,rounding_size=23",
                                fc=DEEP, ec="none"))
    beam_dots(ax, palette=["#5A86BE", "#5A86BE", TEAL, MINT], r_scale=0.82)
    save(fig, "logo_icon", transparent=False, face=DEEP)


def horizontal(name="logo_horizontal", flat=None, word_col=NAVY,
               tag_col=MUTED, face=None):
    fig = plt.figure(figsize=(10.4, 3.0), dpi=300)
    beam_dots(mark_axes(fig, [0.015, 0.06, 0.27, 0.88]), flat=flat)
    tx = fig.add_axes([0.325, 0.06, 0.66, 0.88])
    tx.set_xlim(0, 100); tx.set_ylim(0, 100); tx.axis("off")
    tx.text(0, 56, WORDMARK, fontname=TH, fontsize=40, fontweight="bold",
            color=word_col, va="center")
    tx.text(1.5, 24, TAGLINE, fontname=TH, fontsize=13.5, color=tag_col, va="center")
    save(fig, name, transparent=face is None, face=face)


def vertical():
    fig = plt.figure(figsize=(5.4, 6.4), dpi=300)
    beam_dots(mark_axes(fig, [0.17, 0.40, 0.66, 0.56]))
    tx = fig.add_axes([0.02, 0.02, 0.96, 0.36])
    tx.set_xlim(0, 100); tx.set_ylim(0, 100); tx.axis("off")
    tx.text(50, 62, WORDMARK, fontname=TH, fontsize=34, fontweight="bold",
            color=NAVY, ha="center", va="center")
    tx.text(50, 24, TAGLINE, fontname=TH, fontsize=12, color=MUTED,
            ha="center", va="center")
    save(fig, "logo_vertical")


# ------------------------------------------------------------- usage sheet
def spec_sheet():
    fig = plt.figure(figsize=(13.33, 7.5), dpi=150)
    fig.patch.set_facecolor(CANVAS)
    fig.text(0.055, 0.935, "ชุดโลโก้ · Beam", fontname=TH, fontsize=26,
             fontweight="bold", color=NAVY)
    fig.text(0.055, 0.888, "จุดเล็กและเข้มทางซ้ายคือเสียงที่รับเข้ามา "
                           "จุดใหญ่และสว่างทางขวาคือไฟที่ส่งออกไปที่กีตาร์",
             fontname=TH, fontsize=13, color=MUTED)

    def caption(x, y, title, note):
        fig.text(x, y, title, fontname=TH, fontsize=12.5, fontweight="bold", color=BLUE)
        fig.text(x, y - 0.042, note, fontname=TH, fontsize=10.5, color=BODY)

    beam_dots(mark_axes(fig, [0.055, 0.50, 0.17, 0.30]))
    caption(0.055, 0.44, "สีหลัก", "ใช้บนพื้นขาวหรือพื้นฟ้าอ่อน")

    beam_dots(mark_axes(fig, [0.255, 0.50, 0.17, 0.30]), flat=NAVY)
    caption(0.255, 0.44, "สีเดียว", "งานขาวดำ ปั๊มกล่อง สกรีนเสื้อ")

    dark = fig.add_axes([0.455, 0.50, 0.17, 0.30])
    dark.set_xlim(0, 100); dark.set_ylim(0, 100); dark.axis("off")
    dark.set_aspect("equal")
    dark.add_patch(FancyBboxPatch((-8, -8), 116, 116,
                                  boxstyle="round,pad=0,rounding_size=8",
                                  fc=DEEP, ec="none"))
    beam_dots(dark, palette=["#6E97CA", "#6E97CA", MINT, MINT])
    caption(0.455, 0.44, "บนพื้นเข้ม", "ใช้บนปกสไลด์และหน้าปกเล่ม")

    ic = fig.add_axes([0.655, 0.50, 0.17, 0.30])
    ic.set_xlim(0, 100); ic.set_ylim(0, 100); ic.axis("off"); ic.set_aspect("equal")
    ic.add_patch(FancyBboxPatch((0, 0), 100, 100,
                                boxstyle="round,pad=0,rounding_size=23",
                                fc=DEEP, ec="none"))
    beam_dots(ic, palette=["#5A86BE", "#5A86BE", TEAL, MINT], r_scale=0.82)
    caption(0.655, 0.44, "ไอคอน", "ใช้บนจอ TFT หรือทำสติกเกอร์")

    sizes = fig.add_axes([0.855, 0.50, 0.11, 0.30])
    sizes.set_xlim(0, 100); sizes.set_ylim(0, 100); sizes.axis("off")
    for i, s in enumerate((1.0, 0.55, 0.3)):
        sub = fig.add_axes([0.855, 0.50 + 0.22 - i * 0.105, 0.085 * s, 0.085 * s * 1.78])
        sub.set_xlim(0, 100); sub.set_ylim(0, 100); sub.axis("off")
        sub.set_aspect("equal")
        beam_dots(sub)
    caption(0.855, 0.44, "ย่อขนาด", "เล็กสุด 12 มม. ยังอ่านออก")

    # lockups
    beam_dots(mark_axes(fig, [0.055, 0.10, 0.10, 0.18]))
    lk = fig.add_axes([0.165, 0.10, 0.30, 0.18])
    lk.set_xlim(0, 100); lk.set_ylim(0, 100); lk.axis("off")
    lk.text(0, 62, WORDMARK, fontname=TH, fontsize=30, fontweight="bold",
            color=NAVY, va="center")
    lk.text(1, 28, TAGLINE, fontname=TH, fontsize=10.5, color=MUTED, va="center")
    caption(0.055, 0.055, "วางแนวนอน", "ใช้บนหัวกระดาษและมุมสไลด์")

    beam_dots(mark_axes(fig, [0.60, 0.155, 0.085, 0.15]))
    vt = fig.add_axes([0.555, 0.085, 0.175, 0.07])
    vt.set_xlim(0, 100); vt.set_ylim(0, 100); vt.axis("off")
    vt.text(50, 70, WORDMARK, fontname=TH, fontsize=24, fontweight="bold",
            color=NAVY, ha="center", va="center")
    vt.text(50, 24, TAGLINE, fontname=TH, fontsize=9, color=MUTED,
            ha="center", va="center")
    caption(0.78, 0.17, "วางแนวตั้ง", "ใช้บนหน้าปกและโปสเตอร์")
    fig.text(0.78, 0.09, "พื้นที่ว่างรอบโลโก้", fontname=TH, fontsize=12.5,
             fontweight="bold", color=BLUE)
    fig.text(0.78, 0.048, "เว้นอย่างน้อยเท่ากับความสูงของตัว J รอบด้าน",
             fontname=TH, fontsize=10.5, color=BODY)

    fig.savefig(os.path.join(OUTDIR, "logo_spec.png"), facecolor=CANVAS)
    plt.close(fig)
    print("logo_spec.png")


if __name__ == "__main__":
    mark("logo_mark")
    mark("logo_mark_mono", flat=NAVY)
    mark("logo_mark_white", flat=WHITE)
    mark("logo_mark_dark", palette=["#6E97CA", "#6E97CA", MINT, MINT])
    icon()
    horizontal()
    horizontal("logo_horizontal_dark", flat=None, word_col=WHITE,
               tag_col="#9FC6EC", face=DEEP)
    vertical()
    spec_sheet()
