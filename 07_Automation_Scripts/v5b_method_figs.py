# -*- coding: utf-8 -*-
"""Pictures for the two "how we test" slides (14 Dec, after being asked how the
tests were run and what "ผ่าน 7/7" or "32/32" counts):

  - five icons for the test loop (PC command -> test tone -> real code ->
    compare with the limit -> log line)
  - one real log line from 2026-10-19_eq7_selftest.log, each part labelled
  - one dot per check for 63/63, 7/7 (427 points), 32/32 and the dropout runs

    python v5b_method_figs.py
"""
import os

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Circle, Rectangle

import v5b_icons as vi                # canvas, save, rbox and the line style
import vocal_cut_figs as vc           # fonts

HERE = vc.HERE
INK, BODY, MUTED, LINE = vc.INK, vc.BODY, vc.MUTED, vc.LINE
PRI, PRI_S, WARM, TEAL = vc.PRI, vc.PRI_S, vc.WARM, vc.TEAL
LW = vi.LW
MONO = "DejaVu Sans Mono"


# ------------------------------------------------------------------ icons
def ic_pc():
    fig, ax = vi.canvas()
    vi.rbox(ax, 12, 34, 76, 48, r=5, fc="#1D3350")
    ax.text(20, 66, ">_", fontsize=30, color="#7FE0C8", fontweight="bold", family=MONO,
            va="center")
    ax.plot([4, 96], [28, 28], color=INK, lw=LW + 1.5, solid_capstyle="round")
    ax.plot([30, 70], [34, 34], color=INK, lw=LW)
    vi.save(fig, "v5b_icon_pc.png")


def ic_sine():
    fig, ax = vi.canvas()
    vi.rbox(ax, 8, 20, 84, 60, r=8, fc=PRI_S, ec=PRI)
    x = np.linspace(14, 86, 300)
    ax.plot(x, 50 + 20 * np.sin((x - 14) / 72 * 2 * np.pi * 2.5), color=PRI, lw=LW + 0.6)
    vi.save(fig, "v5b_icon_sine.png")


def ic_chip():
    fig, ax = vi.canvas()
    ax.add_patch(Rectangle((26, 26), 48, 48, fc=INK, ec=INK))
    for i in range(5):
        p = 31 + i * 9.5
        for a, b in (((p, p), (26, 16)), ((p, p), (74, 84)), ((26, 16), (p, p)), ((74, 84), (p, p))):
            ax.plot(a, b, color=INK, lw=LW)
    ax.text(50, 50, "DSP", ha="center", va="center", color="white", fontsize=17,
            fontweight="bold")
    vi.save(fig, "v5b_icon_chip.png")


def ic_compare():
    fig, ax = vi.canvas()
    ax.plot([10, 90], [42, 42], color=WARM, lw=LW, ls=(0, (4, 2)))
    for i, h in enumerate((28, 34, 31, 36, 30)):
        ax.add_patch(Rectangle((14 + i * 15, 16), 10, h, fc=PRI, ec="none"))
    ax.add_patch(Circle((72, 72), 16, fc=TEAL, ec="none"))
    ax.plot([64, 70, 81], [72, 65, 79], color="white", lw=LW + 1.6, solid_capstyle="round",
            solid_joinstyle="round")
    vi.save(fig, "v5b_icon_compare.png")


def ic_log():
    fig, ax = vi.canvas()
    vi.rbox(ax, 20, 8, 60, 84, r=5, fc="white")
    for i in range(6):
        y = 78 - i * 11
        ax.plot([28, 62], [y, y], color=LINE, lw=LW + 1, solid_capstyle="round")
        ax.text(70, y, "ok", ha="center", va="center", fontsize=10, color=TEAL,
                fontweight="bold", family=MONO)
    vi.save(fig, "v5b_icon_log.png")


# ------------------------------------------------------------------ the log line
def log_line():
    line = "EQTEST BASS   100 Hz  got +5.25 dB  want +5.25 dB  ok"
    parts = [  # (text, label, colour)
        ("EQTEST", "คำสั่ง", MUTED),
        ("BASS", "พรีเซ็ต", MUTED),
        ("100 Hz", "ความถี่ของ\nเสียงทดสอบ", PRI),
        ("got +5.25 dB", "บอร์ดวัดได้", PRI),
        ("want +5.25 dB", "ค่าที่ออกแบบไว้", PRI),
        ("ok", "ต่างกันไม่เกิน\n0.15 dB = ผ่าน", TEAL),
    ]
    fig, ax = plt.subplots(figsize=(12.0, 2.2), dpi=200)
    fig.patch.set_alpha(0)
    ax.set_xlim(0, 100); ax.set_ylim(0, 22); ax.axis("off")
    fig.subplots_adjust(0, 0, 1, 1)
    ax.add_patch(FancyBboxPatch((0.3, 12.2), 99.4, 8.6, boxstyle="round,pad=0,rounding_size=1.6",
                                fc="#1D3350", ec="none"))
    cw = 1.25                                   # one character, in axis units
    x0 = 50 - len(line) * cw / 2
    pos = 0
    for txt, lab, col in parts:
        i = line.index(txt, pos)
        pos = i + len(txt)
        a, b = x0 + i * cw, x0 + pos * cw
        for k, ch in enumerate(txt):
            ax.text(a + (k + 0.5) * cw, 16.5, ch, ha="center", va="center", family=MONO,
                    fontsize=18, fontweight="bold",
                    color="#7FE0C8" if col == TEAL else ("white" if col == PRI else "#9FB3CC"))
        ax.plot([a + 0.2, a + 0.2, b - 0.2, b - 0.2], [10.6, 9.6, 9.6, 10.6], color=col, lw=1.6)
        ax.text((a + b) / 2, 8.4, lab, ha="center", va="top", fontsize=13.5, color=col,
                fontweight="bold", linespacing=1.1)
    vi.save(fig, "v5b_logline.png")


# ------------------------------------------------------------------ dot counts
def dots(name, rows, cols, row_labels, col_labels=None, size=46, color=TEAL, w=3.0, h=2.5,
         gaps=()):
    fig, ax = plt.subplots(figsize=(w, h), dpi=220)
    fig.patch.set_alpha(0)
    ax.axis("off")
    xs = []
    for c in range(cols):
        xs.append(c + sum(0.7 for g in gaps if c >= g))
    for r in range(rows):
        ax.scatter(xs, [rows - 1 - r] * cols, s=size, color=color, lw=0, zorder=3)
        ax.text(-0.9, rows - 1 - r, row_labels[r], ha="right", va="center", fontsize=10,
                color=BODY)
    if col_labels:
        for c, lab in enumerate(col_labels):
            ax.text(xs[c], rows - 0.25, lab, ha="center", va="bottom", fontsize=8.6,
                    color=MUTED, rotation=0)
    ax.set_xlim(-xs[-1] * 0.62 - 1.5, xs[-1] + 0.8)
    ax.set_ylim(-0.7, rows + 0.4)
    fig.subplots_adjust(0, 0, 1, 1)
    vc.save(fig, os.path.join(HERE, name))


def counts():
    presets = ["FLAT", "POP", "ROCK", "JAZZ", "ACOUSTIC", "VOCAL", "BASS"]
    freqs = ["60 Hz"] + [""] * 3 + ["9 ความถี่"] + [""] * 3 + ["12k"]
    dots("v5b_count_63.png", 7, 9, presets, freqs, size=70)
    sets = ["แบนราบ", "100 Hz +12", "100 Hz −12", "800 Hz +12", "6400 Hz +12", "BASS", "VOCAL"]
    dots("v5b_count_7.png", 7, 61, sets, ["20 Hz"] + [""] * 29 + ["61 ความถี่"] + [""] * 29 + ["20k"],
         size=4.5)
    # 32 = 2 code checks + 5 tones x (2 modes x 3 checks)
    fig, ax = plt.subplots(figsize=(3.0, 2.5), dpi=220)
    fig.patch.set_alpha(0)
    ax.axis("off")
    tones = ["100", "500", "1k", "3k", "12k"]
    for r, tname in enumerate(tones):
        y = 4 - r
        ax.text(-0.6, y, tname, ha="right", va="center", fontsize=10, color=BODY)
        for c in range(6):
            x = c + (0.8 if c >= 3 else 0)
            ax.scatter(x, y, s=58, color=WARM if c < 3 else PRI, lw=0)
    ax.text(1, 5.0, "ตัดเสียงร้อง", ha="center", fontsize=9, color=WARM, fontweight="bold")
    ax.text(4.8, 5.0, "เหลือเสียงร้อง", ha="center", fontsize=9, color=PRI, fontweight="bold")
    ax.scatter([8.0, 8.0], [3.0, 2.0], s=58, color=MUTED, lw=0)
    ax.text(8.0, 5.0, "โค้ด", ha="center", fontsize=9, color=MUTED, fontweight="bold")
    for c, lab in enumerate(("กลาง", "ข้าง", "L=R") * 2):
        ax.text(c + (0.8 if c >= 3 else 0), 4.45, lab, ha="center", va="bottom",
                fontsize=7, color=MUTED)
    ax.set_xlim(-2.2, 8.8); ax.set_ylim(-0.6, 5.7)
    fig.subplots_adjust(0, 0, 1, 1)
    vc.save(fig, os.path.join(HERE, "v5b_count_32.png"))


if __name__ == "__main__":
    for f in (ic_pc, ic_sine, ic_chip, ic_compare, ic_log):
        f()
    log_line()
    counts()
