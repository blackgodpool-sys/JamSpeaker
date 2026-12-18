# -*- coding: utf-8 -*-
"""Artwork for the v5 deck.

Drawn in the deck's own palette: a soft blue-white canvas, deep desaturated
navy ink and one calm blue accent, so the figures sit on the slides without
shouting. Backgrounds are transparent and text is sized for a projector.
"""
import os
import cv2
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as _fm
# The only two weights the project keeps; the deck asks for no others.
_FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                      os.pardir, "01_Presentation", "Fonts")
for _w in (400, 700):
    _fm.fontManager.addfont(os.path.join(_FONTS, "IBMPlexSansThai-%d.ttf" % _w))
matplotlib.rcParams["font.family"] = "IBM Plex Sans Thai"
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
FR = os.path.join(HERE, "frames")
TH = "IBM Plex Sans Thai"

CANVAS = "#F7F9FC"
INK = "#17304D"
BODY = "#38506B"
MUTED = "#7E91A8"
PRI = "#2F6FB3"
PRI_S = "#DEEAF7"
TEAL = "#2E9E8F"
TEAL_S = "#D9EFEB"
WARM = "#D98E3A"
WARM_S = "#FAEEDD"
LINE = "#D7E0EC"
WHITE = "#FFFFFF"


def out(name):
    return os.path.join(HERE, name)


# ===================================================== system overview diagram
def system_overview():
    fig, ax = plt.subplots(figsize=(11.6, 4.9), dpi=190)
    ax.set_xlim(0, 116); ax.set_ylim(0, 49); ax.axis("off")
    fig.patch.set_alpha(0)

    def zone(x, y, w, h, label):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.6",
                                    fc="#EEF3F9", ec="none", zorder=1))
        ax.text(x + w / 2, y + h - 2.0, label, ha="center", va="center",
                fontname=TH, fontsize=11, color=MUTED, zorder=3)

    def box(x, y, w, h, title, sub=None, ec=LINE, fc=WHITE, tc=INK,
            lw=1.5, ls="solid", fs=12.5):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.3",
                                    fc=fc, ec=ec, lw=lw, linestyle=ls, zorder=4))
        ax.text(x + w / 2, y + h / 2 + (1.5 if sub else 0), title, ha="center", va="center",
                fontname=TH, fontsize=fs, fontweight="bold", color=tc, zorder=5)
        if sub:
            ax.text(x + w / 2, y + h / 2 - 2.1, sub, ha="center", va="center",
                    fontname=TH, fontsize=9.5, color=MUTED, zorder=5)

    def arrow(p1, p2, color=BODY, ls="solid", lw=1.7):
        ax.add_patch(FancyArrowPatch(p1, p2, arrowstyle="-|>", mutation_scale=15,
                                     color=color, lw=lw, linestyle=ls,
                                     shrinkA=2, shrinkB=2, zorder=6))

    def tag(x, y, text, color=BODY, fs=9.5):
        ax.text(x, y, text, ha="center", va="center", fontname=TH, fontsize=fs,
                color=color, zorder=8,
                bbox=dict(fc=CANVAS, ec="none", pad=2.0))

    zone(0.5, 2, 20, 45, "ระบบเดิมของ Litejam")
    zone(23, 2, 92.5, 45, "ลำโพงบลูทูธที่พัฒนาในโครงการนี้")

    box(2.5, 32, 16, 10, "กีตาร์ Litejam", "ไฟ LED บนคอกีตาร์", ec=TEAL, fs=12)
    box(2.5, 8, 16, 10, "สมาร์ตโฟน", "ต้นทางเพลง", fs=12)

    box(33.5, 7.5, 26, 35, "", None, ec=PRI, lw=1.8)
    ax.text(46.5, 39.4, "บอร์ด ESP32", ha="center", va="center", fontname=TH,
            fontsize=14, fontweight="bold", color=INK, zorder=5)
    ax.text(46.5, 36.3, "สมองของระบบ", ha="center", va="center", fontname=TH,
            fontsize=9.5, color=MUTED, zorder=5)
    for i, (t, c, tc) in enumerate([
            ("รับเพลงบลูทูธ (A2DP sink)", PRI, WHITE),
            ("ปรับเสียง EQ 7 ย่าน · พรีเซ็ต", PRI, WHITE),
            ("คาราโอเกะ ตัดร้อง / เหลือร้อง", PRI, WHITE),
            ("จอสัมผัส · ชื่อเพลงจาก AVRC", PRI_S, INK)]):
        yy = 29 - i * 5.6
        ax.add_patch(FancyBboxPatch((35.5, yy), 22, 4.3,
                                    boxstyle="round,pad=0,rounding_size=0.9",
                                    fc=c, ec="none", zorder=5))
        ax.text(46.5, yy + 2.15, t, ha="center", va="center", fontname=TH,
                fontsize=9.5, color=tc, zorder=6)

    box(65.5, 27.5, 22, 10, "MAX98357A", "แปลงเสียง + ขยาย", fs=12)
    box(92.5, 27.5, 21, 10, "ลำโพง", "เสียงที่ออกจริง", fs=12)
    box(65.5, 9.5, 48, 9, "จอสัมผัส TFT 2.8 นิ้ว", "แตะสั่งงานทุกอย่าง · แสดงชื่อเพลงและเวลา", fs=12)

    arrow((59.5, 32.5), (65.5, 32.5)); tag(62.5, 34.9, "I2S")
    arrow((87.5, 32.5), (92.5, 32.5))
    # the touch screen replaced the five buttons on 1 Dec: one SPI link, both ways
    ax.add_patch(FancyArrowPatch((59.5, 14), (65.5, 14), arrowstyle="<|-|>",
                                 mutation_scale=15, color=BODY, lw=1.7,
                                 shrinkA=1, shrinkB=1, zorder=6))
    tag(62.5, 16.4, "SPI")

    arrow((18.5, 13.5), (33.5, 19.5)); tag(26, 22.5, "เพลง · บลูทูธ A2DP")
    arrow((33.5, 14.5), (18.5, 9.5), color=MUTED); tag(24, 6.2, "เล่น/หยุด · AVRC", color=MUTED)
    arrow((33.5, 31.5), (18.5, 35), color=TEAL, lw=1.9)
    tag(25.5, 38.5, "คุมไฟ LED · BLE", color=TEAL, fs=9.5)

    # power sits under the whole system rather than being wired to one box
    ax.add_patch(FancyBboxPatch((38.0, 1.4), 75.5, 4.4,
                                boxstyle="round,pad=0,rounding_size=1.1",
                                fc=WARM_S, ec=WARM, lw=1.3, zorder=4))
    ax.text(75.75, 3.6, "ไฟเลี้ยง · แบตเตอรี่ลิเธียม 18650 สองเซลล์ 7.4 V 2.6 Ah · "
            "ชาร์จผ่าน USB-C · เรกูเลเตอร์ 5 V", ha="center", va="center",
            fontname=TH, fontsize=9.5, color=INK, zorder=5)

    fig.savefig(out("v5b_overview.png"), transparent=True,
                bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)
    print("v5b_overview.png")


# ============================================================ audio charts
# Measured on the board with EQ TEST on 2026-10-19, 44100 Hz, 63/63 ok
# (04_Firmware/bt_combo/test_logs/2026-10-19_eq7_selftest.log).
F = [60, 100, 200, 400, 800, 1600, 3200, 6400, 12000]
PRESETS = {
    "FLAT":     [0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00],
    "POP":      [1.82, 1.18, 1.10, 0.06, -0.72, 1.19, 2.24, 1.34, 1.98],
    "ROCK":     [3.67, 2.51, 3.00, -0.74, -1.79, 1.17, 3.30, 2.49, 3.94],
    "JAZZ":     [1.82, 1.20, 1.17, 0.45, 1.43, 2.37, 1.39, 0.22, 0.03],
    "ACOUSTIC": [1.82, 1.20, 1.17, 0.46, 1.47, 2.55, 2.44, 0.88, 1.02],
    "VOCAL":    [-2.73, -1.80, -1.86, 1.29, 3.69, 3.74, 1.64, 0.27, 0.04],
    "BASS":     [7.36, 5.25, 7.08, 4.18, 0.78, 0.16, 0.04, 0.01, 0.00],
}

# The shape of each band on its own, straight out of the design the board
# runs: generated from 04_Firmware/bt_combo/tools/eq_design_check.py, which
# EQ TEST checks against the real sample loop.
BAND_HZ = [100, 200, 400, 800, 1600, 3200, 6400]
EQ_CURVE_HZ = [40.0, 44.3, 49.0, 54.2, 60.0, 66.5, 73.6, 81.4, 90.1, 99.8, 110.4, 122.2, 135.3, 149.8, 165.8, 183.5, 203.1, 224.8, 248.8, 275.4, 304.9, 337.5, 373.5, 413.4, 457.6, 506.6, 560.7, 620.6, 687.0, 760.4, 841.7, 931.6, 1031.2, 1141.4, 1263.4, 1398.5, 1548.0, 1713.4, 1896.5, 2099.3, 2323.6, 2572.0, 2846.9, 3151.2, 3488.0, 3860.8, 4273.5, 4730.3, 5235.9, 5795.5, 6415.0, 7100.7, 7859.6, 8699.7, 9629.6, 10658.8, 11798.1, 13059.1, 14455.0, 16000.0]

# Each band on its own at +6 dB, from the same design the board runs
EQ_BAND_CURVES = [
    [5.84, 5.76, 5.65, 5.49, 5.27, 4.98, 4.60, 4.13, 3.59, 3.01, 2.43, 1.89, 1.42, 1.04, 0.74, 0.52, 0.36, 0.24, 0.16, 0.11, 0.07, 0.05, 0.03, 0.02, 0.01, 0.01, 0.01, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00],   # 100 Hz
    [0.14, 0.17, 0.21, 0.27, 0.33, 0.42, 0.53, 0.68, 0.87, 1.13, 1.49, 1.98, 2.65, 3.54, 4.63, 5.64, 5.99, 5.38, 4.29, 3.25, 2.42, 1.81, 1.37, 1.05, 0.81, 0.63, 0.49, 0.39, 0.31, 0.25, 0.20, 0.16, 0.13, 0.10, 0.08, 0.07, 0.06, 0.04, 0.04, 0.03, 0.02, 0.02, 0.02, 0.01, 0.01, 0.01, 0.01, 0.01, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00],   # 200 Hz
    [0.03, 0.04, 0.05, 0.06, 0.08, 0.09, 0.12, 0.14, 0.18, 0.22, 0.28, 0.35, 0.44, 0.55, 0.71, 0.91, 1.19, 1.56, 2.08, 2.79, 3.72, 4.82, 5.77, 5.94, 5.20, 4.09, 3.08, 2.30, 1.72, 1.30, 1.00, 0.77, 0.60, 0.47, 0.37, 0.30, 0.24, 0.19, 0.15, 0.12, 0.10, 0.08, 0.06, 0.05, 0.04, 0.03, 0.03, 0.02, 0.02, 0.01, 0.01, 0.01, 0.01, 0.01, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00],   # 400 Hz
    [0.01, 0.01, 0.01, 0.02, 0.02, 0.02, 0.03, 0.03, 0.04, 0.05, 0.06, 0.08, 0.10, 0.12, 0.15, 0.18, 0.23, 0.29, 0.36, 0.45, 0.58, 0.74, 0.95, 1.24, 1.64, 2.18, 2.93, 3.90, 5.01, 5.87, 5.87, 5.01, 3.90, 2.92, 2.18, 1.63, 1.24, 0.95, 0.73, 0.57, 0.45, 0.35, 0.28, 0.22, 0.18, 0.14, 0.11, 0.09, 0.07, 0.06, 0.04, 0.04, 0.03, 0.02, 0.02, 0.01, 0.01, 0.01, 0.00, 0.00],   # 800 Hz
    [0.00, 0.00, 0.00, 0.00, 0.00, 0.01, 0.01, 0.01, 0.01, 0.01, 0.02, 0.02, 0.02, 0.03, 0.04, 0.04, 0.05, 0.07, 0.08, 0.10, 0.12, 0.15, 0.19, 0.24, 0.30, 0.37, 0.47, 0.60, 0.77, 0.99, 1.29, 1.71, 2.29, 3.07, 4.08, 5.19, 5.94, 5.76, 4.81, 3.69, 2.75, 2.04, 1.52, 1.15, 0.87, 0.67, 0.52, 0.40, 0.31, 0.24, 0.19, 0.15, 0.11, 0.09, 0.07, 0.05, 0.03, 0.02, 0.02, 0.01],   # 1600 Hz
    [0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.01, 0.01, 0.01, 0.01, 0.01, 0.02, 0.02, 0.02, 0.03, 0.04, 0.04, 0.05, 0.07, 0.08, 0.10, 0.12, 0.15, 0.19, 0.24, 0.30, 0.38, 0.48, 0.61, 0.78, 1.01, 1.32, 1.76, 2.35, 3.17, 4.22, 5.34, 5.99, 5.62, 4.54, 3.40, 2.49, 1.81, 1.33, 0.98, 0.73, 0.54, 0.40, 0.29, 0.21, 0.15, 0.10, 0.07, 0.04],   # 3200 Hz
    [0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.01, 0.01, 0.02, 0.03, 0.04, 0.06, 0.09, 0.13, 0.19, 0.29, 0.43, 0.63, 0.91, 1.28, 1.77, 2.36, 3.02, 3.69, 4.32, 4.86, 5.28, 5.58, 5.77, 5.89, 5.95, 5.98],   # 6400 Hz
]

EQ_PRESET_BASS_CURVE = [7.93, 7.86, 7.75, 7.59, 7.36, 7.06, 6.67, 6.21, 5.72, 5.26, 4.89, 4.70, 4.80, 5.23, 5.99, 6.80, 7.06, 6.48, 5.55, 4.79, 4.40, 4.31, 4.31, 4.05, 3.44, 2.70, 2.05, 1.54, 1.16, 0.89, 0.68, 0.53, 0.42, 0.33, 0.26, 0.21, 0.17, 0.13, 0.11, 0.09, 0.07, 0.06, 0.05, 0.04, 0.03, 0.02, 0.02, 0.02, 0.01, 0.01, 0.01, 0.01, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00, 0.00]
EQ_PRESET_VOCAL_CURVE = [-2.96, -2.93, -2.89, -2.82, -2.73, -2.61, -2.45, -2.25, -2.03, -1.81, -1.61, -1.48, -1.45, -1.53, -1.71, -1.88, -1.84, -1.49, -0.97, -0.41, 0.13, 0.63, 1.06, 1.37, 1.56, 1.76, 2.06, 2.52, 3.10, 3.58, 3.70, 3.48, 3.21, 3.11, 3.26, 3.56, 3.76, 3.57, 3.07, 2.52, 2.12, 1.89, 1.78, 1.67, 1.45, 1.16, 0.87, 0.65, 0.48, 0.36, 0.27, 0.20, 0.15, 0.11, 0.08, 0.06, 0.04, 0.03, 0.02, 0.01]

KF = [100, 500, 1000, 3000, 12000]
CENTRE = [-0.03, -69.71, -72.39, -90.67, -0.00]
SIDE = [-0.01, 0.00, 0.00, -0.00, -0.00]


def _frame(ax):
    ax.set_facecolor("none")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(LINE)
    ax.tick_params(colors=MUTED, labelsize=11)
    ax.grid(True, color=LINE, lw=0.8)
    ax.set_axisbelow(True)


def chart_eq():
    """Seven bands, one line each at +6 dB.

    Showing the bands rather than the presets is what makes "seven" readable at
    slide size: the lines are told apart by where they sit on the frequency
    axis, so colour only has to follow that order -- light for the low bands,
    dark for the high ones -- instead of carrying seven separate identities.
    One preset is drawn over the top to show that a preset is just a particular
    set of seven slider positions.
    """
    fig, ax = plt.subplots(figsize=(5.5, 3.2), dpi=210)
    fig.patch.set_alpha(0)
    _frame(ax)

    RAMP = ["#A8C8E8", "#8DB8E0", "#6FA5D6", "#5191CB",
            "#3A7CBB", "#2A6399", "#1A4A75"]
    for i, row in enumerate(EQ_BAND_CURVES):
        ax.semilogx(EQ_CURVE_HZ, row, "-", color=RAMP[i], lw=2.2,
                    label="แต่ละย่านเมื่อยก +6 dB" if i == 0 else None)
    ax.semilogx(EQ_CURVE_HZ, EQ_PRESET_BASS_CURVE, "--", color=WARM, lw=2.2,
                label="พรีเซ็ต BASS")

    ax.set_xlim(40, 16000)
    ax.set_xticks(BAND_HZ)
    ax.set_xticklabels(["100", "200", "400", "800", "1.6k", "3.2k", "6.4k"])
    ax.minorticks_off()
    ax.set_ylim(-1.5, 9.5)
    ax.set_yticks([0, 3, 6, 9])
    ax.set_xlabel("ความถี่ (Hz) · หนึ่งแถบเลื่อนต่อหนึ่งเส้น",
                  fontname=TH, fontsize=11, color=MUTED)
    ax.set_ylabel("การขยาย (dB)", fontname=TH, fontsize=11, color=MUTED)
    leg = ax.legend(frameon=False, fontsize=10.5, ncol=2, loc="upper center",
                    bbox_to_anchor=(0.5, 1.18))
    for t in leg.get_texts():
        t.set_color(BODY)
    fig.savefig(out("v5b_chart_eq.png"), transparent=True, bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)
    print("v5b_chart_eq.png")


def chart_karaoke():
    fig, ax = plt.subplots(figsize=(5.5, 3.2), dpi=210)
    fig.patch.set_alpha(0)
    _frame(ax)
    x = np.arange(len(KF)); w = 0.36
    ax.bar(x - w / 2, CENTRE, w, color=PRI, label="Phantom Center (เสียงร้อง)")
    ax.bar(x + w / 2, SIDE, w, color=TEAL, label="แพนซ้าย-ขวา (ดนตรี)")
    ax.plot(x + w / 2, [v - 0.4 for v in SIDE], "s", color=TEAL, ms=8, clip_on=False)
    for i, v in enumerate(CENTRE):
        if v < -5:
            ax.text(i - w / 2, v + 4, "%.0f" % v, ha="center", va="top",
                    fontname=TH, fontsize=10, color=WHITE)
    ax.axhline(-20, color=WARM, ls="--", lw=1.5)
    ax.text(4.45, -17.5, "เกณฑ์ -20 dB", ha="right", va="bottom",
            fontname=TH, fontsize=10, color=WARM)
    ax.set_xticks(x); ax.set_xticklabels(["100", "500", "1k", "3k", "12k"])
    ax.set_ylim(-100, 10)
    ax.set_xlabel("ความถี่ทดสอบ (Hz)", fontname=TH, fontsize=11, color=MUTED)
    ax.set_ylabel("ระดับที่เหลือ (dB)", fontname=TH, fontsize=11, color=MUTED)
    leg = ax.legend(frameon=False, fontsize=10.5, ncol=2, loc="upper center",
                    bbox_to_anchor=(0.5, 1.18))
    for t in leg.get_texts():
        t.set_color(BODY)
    fig.savefig(out("v5b_chart_kar.png"), transparent=True, bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)
    print("v5b_chart_kar.png")


# ==================================================================== gantt
def gantt():
    """Plan vs what really happened, read in one glance: one row per task, the bar is
    the planned window, its colour is the outcome, and the right-hand column says it
    in words.  Months are shaded bands so a bar's position reads without gridlines."""
    GREY = "#C3CDD8"
    # name, plan start, plan length (months from 1 Jul), status, finished-late x or None
    tasks = [
        ("ศึกษา BLE · วัดความหน่วงจอยเกม", 0.0, 2.0, "done", None),
        ("รับเพลงจากมือถือ · ออกลำโพง", 1.4, 1.4, "done", None),
        ("EQ 3 ย่าน · ปุ่มกด 5 ปุ่ม", 2.2, 1.1, "done", None),
        ("โหมดคาราโอเกะ · วัดผลบนบอร์ด", 2.7, 0.9, "done", None),
        ("EQ 7 ย่าน · พรีเซ็ตแนวเพลง", 3.5, 0.5, "done", None),
        ("แบตเตอรี่ · ชาร์จ USB-C", 3.6, 0.7, "done", None),
        ("ปรับคุณภาพการตัดเสียงร้อง", 3.9, 0.8, "done", None),
        ("จอสัมผัสแทนปุ่ม · ชื่อเพลง", 4.3, 0.6, "late", (5.02, "1 ธ.ค.")),
        ("ไฟคอกีตาร์ Litejam", 4.0, 0.8, "late", (5.45, "14 ธ.ค.")),
        ("ประกอบกล่อง · เขียนรายงาน", 4.4, 0.6, "done", None),
    ]
    n = len(tasks)
    fig, ax = plt.subplots(figsize=(11.6, 4.9), dpi=180)
    fig.patch.set_alpha(0)
    ax.set_facecolor("none")
    X_STATUS = 6.25
    top = n - 0.25
    # month bands, labels on top
    months = ["ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]
    for k, m in enumerate(months):
        if k % 2 == 0:
            ax.add_patch(plt.Rectangle((k, -0.6), 1, top + 0.6, color="#EEF2F7", lw=0, zorder=0))
        ax.text(k + 0.5, top + 0.35, m, ha="center", va="center", fontname=TH, fontsize=13,
                color=BODY, fontweight="bold")
    ax.text(X_STATUS, top + 0.35, "ผล", ha="left", va="center", fontname=TH,
            fontsize=13, color=BODY, fontweight="bold")
    # end of internship
    ax.plot([5.0, 5.0], [-0.6, top], color=WARM, ls="--", lw=1.8, zorder=1)
    ax.text(4.96, -0.95, "ฝึกงานจบ 30 พ.ย.", ha="right", va="center", fontname=TH,
            fontsize=11.5, color=WARM, fontweight="bold")
    colours = {"done": TEAL, "late": PRI, "skip": GREY}
    words = {"done": "เสร็จ", "late": "เสร็จหลังฝึกงาน", "skip": "ไม่ได้ทำ"}
    for i, (name, start, dur, st, late) in enumerate(tasks):
        y = n - 1 - i
        col = colours[st]
        ax.barh(y, dur, left=start, height=0.52, color=col, zorder=3,
                hatch="///" if st == "skip" else None, edgecolor="white" if st == "skip" else col, lw=0)
        ax.text(-0.12, y, name, ha="right", va="center", fontname=TH, fontsize=12.5,
                color=INK if st != "skip" else MUTED)
        if late:
            x, lab = late
            ax.plot([start + dur, x], [y, y], color=PRI, ls=":", lw=2, zorder=2)
            ax.plot(x, y, "D", color=INK, ms=9, zorder=5)
            ax.text(x + 0.14, y, lab, ha="left", va="center", fontname=TH, fontsize=12,
                    color=INK, fontweight="bold")
        ax.text(X_STATUS, y, words[st], ha="left", va="center", fontname=TH, fontsize=12.5,
                color={"done": "#1F7A6E", "late": PRI, "skip": MUTED}[st], fontweight="bold", zorder=4)
    ax.set_xlim(0, 7.7); ax.set_ylim(-1.2, top + 0.7)
    ax.set_xticks([]); ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(False)
    fig.savefig(out("v5b_gantt.png"), transparent=True, bbox_inches="tight", pad_inches=0.08)
    plt.close(fig)
    print("v5b_gantt.png")


# =========================================================== litejam sync flow
def sync_flow():
    fig, ax = plt.subplots(figsize=(5.2, 4.4), dpi=210)
    ax.set_xlim(0, 100); ax.set_ylim(0, 86); ax.axis("off")
    fig.patch.set_alpha(0)
    steps = [
        ("ลำโพงเล่นเพลงอยู่", "เพลงมาจากมือถือผ่าน A2DP", PRI, False),
        ("วัดจังหวะจากเสียง", "ความดังเทียบค่าเฉลี่ยของเพลง เน้นกลองและเบส", PRI, False),
        ("ส่งระดับ 0–100 ผ่าน BLE", "ESP32 เป็น BLE central ส่ง 16 ครั้งต่อวินาที", TEAL, False),
        ("ไฟบนคอกีตาร์เต้นตามเพลง", "กีตาร์ Lite Jam วาดรูปแบบไฟเอง", TEAL, False),
    ]
    top = 84
    for i, (t, s, col, planned) in enumerate(steps):
        y = top - i * 20
        ax.add_patch(FancyBboxPatch((3, y - 15), 94, 15,
                                    boxstyle="round,pad=0,rounding_size=2.2",
                                    fc=TEAL_S if planned else PRI_S, ec=col, lw=1.6,
                                    linestyle=(0, (4, 3)) if planned else "solid"))
        ax.text(50, y - 5.4, t, ha="center", va="center", fontname=TH,
                fontsize=13.5, fontweight="bold", color=INK)
        ax.text(50, y - 11.2, s, ha="center", va="center", fontname=TH,
                fontsize=10.5, color=MUTED)
        if i < 3:
            ax.add_patch(FancyArrowPatch((50, y - 15), (50, y - 20),
                                         arrowstyle="-|>", mutation_scale=14,
                                         color=MUTED, lw=1.5))
    ax.text(50, 0.5, "ทำงานได้แล้ว · ทดสอบกับกีตาร์ Lite Jam RGB 24 เมื่อ 14 ธ.ค.",
            ha="center", va="bottom", fontname=TH, fontsize=10, color=TEAL)
    fig.savefig(out("v5b_sync.png"), transparent=True, bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)
    print("v5b_sync.png")


# ==================================================================== photos
def enhance(img, gamma=0.70, sat=1.10):
    lut = np.array([((i / 255.0) ** gamma) * 255 for i in range(256)]).astype("uint8")
    img = cv2.LUT(img, lut)
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV).astype("float32")
    hsv[..., 1] = np.clip(hsv[..., 1] * sat, 0, 255)
    return cv2.cvtColor(hsv.astype("uint8"), cv2.COLOR_HSV2BGR)


def photo(src, crop, ar, name, width=1500, radius=26, gamma=0.70):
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
    cut = enhance(cut, gamma)
    cut = cv2.resize(cut, (width, int(round(width / ar))), interpolation=cv2.INTER_AREA)
    im = Image.fromarray(cv2.cvtColor(cut, cv2.COLOR_BGR2RGB)).convert("RGBA")
    mask = Image.new("L", im.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, im.width - 1, im.height - 1], radius, fill=255)
    im.putalpha(mask)
    im.save(out(name))
    print(name, im.size)


if __name__ == "__main__":
    system_overview()
    chart_eq()
    chart_karaoke()
    gantt()
    sync_flow()
    # The three photos are cut from frames of the demo clip.  frames/ is a
    # scratch folder, so when it is not there the finished v5b_ph_*.png are
    # reused instead of being re-cut -- the deck builds either way.
    if os.path.isdir(FR):
        photo("raw05.png", (300, 560, 2160, 2100), 1.45, "v5b_ph_board.png")
        photo("raw02.png", (1700, 120, 3200, 1980), 0.80, "v5b_ph_pair.png", width=1100, gamma=0.80)
        photo("raw05.png", (140, 60, 3700, 2120), 1.70, "v5b_ph_demo.png", gamma=0.76)
    else:
        print("frames/ not present - keeping the existing v5b_ph_*.png")
