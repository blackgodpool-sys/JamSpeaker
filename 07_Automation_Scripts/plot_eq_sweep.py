# -*- coding: utf-8 -*-
"""Draw the EQ response curves that the board itself measured.

Input is eq_sweep_measured.json, written by
04_Firmware/bt_combo/tools/eq_sweep_measure.py, which asks the board to sweep a
tone across the audible range for each setting and reads the level back over the
serial port.  Two figures come out:

    v5b_sweep_bands.png    one band moved to each end of its range
    v5b_sweep_presets.png  two of the genre presets

The line is what the filter design says the curve should be; the markers are
what the board measured on its own samples.  They land on top of each other,
which is the point of the picture -- the slider really does move the response,
by the amount it claims.

    python plot_eq_sweep.py
"""
import argparse
import io
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as _fm

import eq_model

HERE = os.path.dirname(os.path.abspath(__file__))
_FONTS = os.path.join(HERE, os.pardir, "01_Presentation", "Fonts")
for _w in (400, 700):
    _fm.fontManager.addfont(os.path.join(_FONTS, "IBMPlexSansThai-%d.ttf" % _w))
matplotlib.rcParams["font.family"] = "IBM Plex Sans Thai"
TH = "IBM Plex Sans Thai"

INK = "#17304D"
BODY = "#38506B"
MUTED = "#7E91A8"
LINE = "#D7E0EC"
PRI = "#2F6FB3"
TEAL = "#2E9E8F"
WARM = "#D98E3A"

DATA = os.path.join(HERE, "eq_sweep_measured.json")
# The report pulls its figures from here rather than from this folder, so each
# figure is written to both; otherwise a fresh measurement updates the slide and
# silently leaves the report showing the previous one.
REPORT_FIGS = os.path.join(HERE, os.pardir, "02_Schematics_Images")
BAND_HZ = [100, 200, 400, 800, 1600, 3200, 6400]

# key -> (colour, dash pattern).  The two directions of the same band get the
# same hue family as the slider that moved, and the cut is dashed so the pair
# reads as one band pushed both ways rather than as two unrelated settings.
STYLE = {
    "flat":         (MUTED, (0, (1, 2))),
    "b1_up":        ("#1A4A75", "solid"),
    "b1_down":      ("#1A4A75", (0, (5, 2))),
    "b4_up":        (PRI, "solid"),
    "b7_up":        ("#8DB8E0", "solid"),
}
MARKERS = {"flat": "o", "b1_up": "o", "b1_down": "^", "b4_up": "o", "b7_up": "o"}

# Drawn as small multiples rather than seven curves on one pair of axes: the
# question each preset answers is "what shape is this one", which is read far
# faster side by side than untangled from a legend.
PRESET_ORDER = [
    ("preset_pop",      "POP"),
    ("preset_rock",     "ROCK"),
    ("preset_jazz",     "JAZZ"),
    ("preset_acoustic", "ACOUSTIC"),
    ("preset_vocal",    "VOCAL"),
    ("preset_bass",     "BASS"),
]


def frame(ax):
    ax.set_facecolor("none")
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(LINE)
    ax.tick_params(colors=MUTED, labelsize=10.5, length=3)
    ax.grid(True, axis="y", color=LINE, lw=0.8)
    ax.set_axisbelow(True)


def panel(cases, keys, path, xlabel, ncol=2):
    fig, ax = plt.subplots(figsize=(5.8, 3.3), dpi=210)
    fig.patch.set_alpha(0)
    frame(ax)

    worst = 0.0
    for key in keys:
        case = cases[key]
        hz = [p[0] for p in case["points"]]
        got = [p[1] for p in case["points"]]
        want = [p[2] for p in case["points"]]
        colour, dash = STYLE[key]
        ax.semilogx(hz, want, color=colour, lw=1.8, linestyle=dash, zorder=2,
                    label=case["label"])
        # about ten markers whatever the sweep length, so they read as
        # measurements rather than thickening the line they sit on
        step = max(1, len(hz) // 10)
        ax.semilogx(hz[::step], got[::step], MARKERS[key], color=colour, ms=5.0,
                    mfc="white", mew=1.6, zorder=3)
        worst = max(worst, case["max_err_db"])

    ax.set_xlim(20, 20000)
    ax.set_xticks([20, 100, 400, 1600, 6400, 20000])
    ax.set_xticklabels(["20", "100", "400", "1.6k", "6.4k", "20k"])
    ax.minorticks_off()
    ax.set_ylim(-14, 14)
    ax.set_yticks([-12, -6, 0, 6, 12])
    ax.set_xlabel(xlabel, fontname=TH, fontsize=11, color=MUTED)
    ax.set_ylabel("การขยาย (dB)", fontname=TH, fontsize=11, color=MUTED)
    # the size of the error belongs in the caption, not stamped across the
    # curves; the plot says only what the two kinds of mark mean
    ax.text(0.985, 0.04, "เส้น = ค่าที่ออกแบบ · จุด = ค่าที่บอร์ดวัดได้",
            transform=ax.transAxes, ha="right", va="bottom",
            fontname=TH, fontsize=9.5, color=MUTED)
    leg = ax.legend(frameon=False, fontsize=10.0, ncol=ncol, loc="upper center",
                    bbox_to_anchor=(0.5, 1.22), handlelength=1.8,
                    columnspacing=1.4)
    for t in leg.get_texts():
        t.set_color(BODY)
    fig.savefig(path, transparent=True, bbox_inches="tight", pad_inches=0.06)
    if os.path.isdir(REPORT_FIGS):
        fig.savefig(os.path.join(REPORT_FIGS, os.path.basename(path)),
                    transparent=True, bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)
    print(os.path.basename(path), "worst %.3f dB" % worst)


def check_model(cases):
    """The board's own design column against eq_model.py, point by point.

    The grid draws every preset's designed curve from eq_model, including the
    ones the board has not measured yet, so the mirror has to be shown to agree
    with the firmware's maths before its curves can stand in for them.
    """
    worst = 0.0
    for key, case in cases.items():
        gains = [int(v) for v in case["bands"].split(",")]
        for f, _got, want in case["points"]:
            worst = max(worst, abs(eq_model.response_db(gains, f) - want))
    print("eq_model vs board design column: worst %.3f dB over %d settings"
          % (worst, len(cases)))
    if worst > 0.05:
        sys.exit("eq_model.py disagrees with the firmware -- fix it before plotting")
    return worst


def preset_grid(cases, path):
    """One small panel per preset: the designed curve, and the board's
    measurement over it wherever the board has measured that preset.

    This is the "character of each preset" picture -- the shape is the answer,
    so every panel shares the same axes and the eye compares shapes directly.
    """
    have = PRESET_ORDER
    cols = 3
    rows = (len(have) + cols - 1) // cols
    fig, axes = plt.subplots(rows, cols, figsize=(2.15 * cols, 2.05 * rows),
                             dpi=210, sharex=True, sharey=True,
                             layout="constrained")
    fig.patch.set_alpha(0)
    axes = axes.ravel() if hasattr(axes, "ravel") else [axes]

    grid = [20.0 * 1000.0 ** (i / 120.0) for i in range(121)]
    worst, measured = 0.0, 0
    for ax, (key, name) in zip(axes, have):
        gains = eq_model.PRESETS[name]
        frame(ax)
        ax.axhline(0, color=LINE, lw=1.0)
        ax.semilogx(grid, [eq_model.response_db(gains, f) for f in grid],
                    color=PRI, lw=1.8, zorder=2)
        case = cases.get(key)
        if case:
            hz = [p[0] for p in case["points"]]
            got = [p[1] for p in case["points"]]
            step = max(1, len(hz) // 8)
            ax.semilogx(hz[::step], got[::step], "o", color=PRI, ms=3.6,
                        mfc="white", mew=1.2, zorder=3)
            worst = max(worst, case["max_err_db"])
            measured += 1
        # name and slider positions both sit above the axes, where no curve can
        # reach them -- BASS peaks top left, VOCAL peaks middle right, so any
        # fixed spot inside the panel collides with one preset or another
        ax.set_title(name, loc="left", fontname=TH, fontsize=11,
                     fontweight="bold", color=INK, pad=15)
        ax.text(0.0, 1.03, ",".join("%+d" % g if g else "0" for g in gains),
                transform=ax.transAxes, ha="left", va="bottom",
                fontname=TH, fontsize=7.5, color=MUTED)
    for ax in axes[len(have):]:
        ax.set_visible(False)

    axes[0].set_xlim(20, 20000)
    axes[0].set_xticks([100, 1000, 10000])
    axes[0].set_xticklabels(["100", "1k", "10k"])
    axes[0].minorticks_off()
    axes[0].set_ylim(-7, 11)
    axes[0].set_yticks([-6, 0, 6])
    fig.supxlabel("ความถี่ (Hz)", fontname=TH, fontsize=10.5, color=MUTED)
    fig.supylabel("การขยาย (dB)", fontname=TH, fontsize=10.5, color=MUTED)
    fig.savefig(path, transparent=True, bbox_inches="tight", pad_inches=0.06)
    if os.path.isdir(REPORT_FIGS):
        fig.savefig(os.path.join(REPORT_FIGS, os.path.basename(path)),
                    transparent=True, bbox_inches="tight", pad_inches=0.06)
    plt.close(fig)
    print(os.path.basename(path), "%d presets drawn, %d measured on the board, worst %.3f dB"
          % (len(have), measured, worst))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=DATA, help="the JSON the board filled in")
    ap.add_argument("--out-dir", default=HERE, help="where the PNGs go")
    args = ap.parse_args()

    if not os.path.exists(args.data):
        sys.exit("no %s yet -- run tools/eq_sweep_measure.py on the board first"
                 % os.path.basename(args.data))
    data = json.load(io.open(args.data, encoding="utf-8"))
    cases = {c["key"]: c for c in data["cases"]}
    check_model(cases)

    missing = [k for k in STYLE if k not in cases]
    if missing:
        print("note: no data for", ", ".join(missing))

    panel(cases, [k for k in ("flat", "b1_up", "b1_down", "b4_up", "b7_up")
                  if k in cases],
          os.path.join(args.out_dir, "v5b_sweep_bands.png"),
          "ความถี่ (Hz) · เลื่อนทีละย่าน", ncol=3)
    preset_grid(cases, os.path.join(args.out_dir, "v5b_sweep_presets.png"))

    print("RESULT %s  worst error %.3f dB across %d settings"
          % (data["verdict"], data["worst_err_db"], len(data["cases"])))


if __name__ == "__main__":
    main()
