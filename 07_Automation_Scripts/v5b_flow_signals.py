# -*- coding: utf-8 -*-
"""Mini plots for the step-by-step Phantom Center slide.

Every trace is a real signal from the synthetic test song (vocal_cut_figs.
build_mix) run through sep_mirror.process with the production CUT settings --
the same maths as sep_stft.c.  One 40 ms window where the voice is singing.

    v5b_flow_1.png  input: left and right of the mix
    v5b_flow_2.png  principle: voice L vs R (identical), guitar L vs R (not)
    v5b_flow_3.png  processing: what was taken out vs the voice on its own
    v5b_flow_4.png  output: left after the cut vs left before

    python -W ignore v5b_flow_signals.py
"""
import os

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as _fm

import sep_mirror as sm
import vocal_cut_figs as vc

HERE = os.path.dirname(os.path.abspath(__file__))
_FONTS = os.path.join(HERE, os.pardir, "01_Presentation", "Fonts")
for _w in (400, 700):
    _fm.fontManager.addfont(os.path.join(_FONTS, "IBMPlexSansThai-%d.ttf" % _w))
matplotlib.rcParams["font.family"] = "IBM Plex Sans Thai"

INK, BODY, MUTED, LINE = "#17304D", "#38506B", "#7E91A8", "#D7E0EC"
PRI, PRI_L, TEAL, TEAL_L, WARM = "#2F6FB3", "#9FC6EC", "#2E9E8F", "#9ED3CB", "#D98E3A"

T0, T1 = 1.00, 1.04          # seconds: the voice is singing here


def axes(n, h=1.55):
    fig, axs = plt.subplots(n, 1, figsize=(2.55, h), sharex=True,
                            gridspec_kw={"hspace": 0.35})
    axs = np.atleast_1d(axs)
    for a in axs:
        a.set_yticks([])
        a.set_xticks([])
        for sp in a.spines.values():
            sp.set_visible(False)
        a.axhline(0, color=LINE, lw=0.6, zorder=0)
    return fig, axs


def tag(ax, s, col):
    ax.text(0.0, 1.02, s, transform=ax.transAxes, fontsize=7.6, color=col,
            fontweight="bold", va="bottom")


def save(fig, name):
    fig.savefig(os.path.join(HERE, name), dpi=240, bbox_inches="tight", pad_inches=0.03,
                facecolor="white")
    plt.close(fig)


def main():
    left, right, parts = vc.build_mix()
    lo, ro, _s, makeup = sm.process(left, right, sm.CUT)
    a, b = int(T0 * sm.RATE), int(T1 * sm.RATE)
    t = np.arange(b - a)
    lim = 1.08 * max(np.abs(left[a:b]).max(), np.abs(right[a:b]).max())

    fig, (x1, x2) = axes(2)
    x1.plot(t, left[a:b], color=PRI, lw=0.8)
    x2.plot(t, right[a:b], color=PRI_L, lw=0.8)
    tag(x1, "ช่องซ้าย (L)", PRI)
    tag(x2, "ช่องขวา (R)", PRI)
    for x in (x1, x2):
        x.set_ylim(-lim, lim)
    save(fig, "v5b_flow_1.png")

    vl, vr = parts["voice"]
    gl, gr = parts["guitar"]
    fig, (x1, x2) = axes(2)
    x1.plot(t, vl[a:b], color=WARM, lw=2.2, alpha=0.45)
    x1.plot(t, vr[a:b], color=WARM, lw=0.8, ls=(0, (3, 2)))
    x2.plot(t, gl[a:b], color=TEAL, lw=0.9)
    x2.plot(t, gr[a:b], color=TEAL_L, lw=0.9)
    tag(x1, "เสียงร้อง: L กับ R ทับกันสนิท", WARM)
    tag(x2, "กีตาร์: L ดังกว่า R", TEAL)
    vlim = 1.08 * max(np.abs(vl[a:b]).max(), np.abs(gl[a:b]).max())
    for x in (x1, x2):
        x.set_ylim(-vlim, vlim)
    save(fig, "v5b_flow_2.png")

    removed = left - lo          # what the cut took out of the left channel
    fig, (x1, x2) = axes(2)
    x1.plot(t, removed[a:b], color=WARM, lw=0.9)
    x2.plot(t, vl[a:b], color=MUTED, lw=0.9)
    tag(x1, "ส่วนที่ถูกสกัดออก (w·M)", WARM)
    tag(x2, "เทียบ: เสียงร้องอย่างเดียว", MUTED)
    for x in (x1, x2):
        x.set_ylim(-vlim, vlim)
    save(fig, "v5b_flow_3.png")

    fig, (x1, x2) = axes(2)
    x1.plot(t, left[a:b], color=LINE, lw=1.6)
    x1.plot(t, lo[a:b] * makeup, color=TEAL, lw=0.8)
    x2.plot(t, right[a:b], color=LINE, lw=1.6)
    x2.plot(t, ro[a:b] * makeup, color=TEAL, lw=0.8)
    tag(x1, "L หลังตัด (เทา = ก่อนตัด)", TEAL)
    tag(x2, "R หลังตัด", TEAL)
    for x in (x1, x2):
        x.set_ylim(-lim, lim)
    save(fig, "v5b_flow_4.png")

    corr = np.corrcoef(removed[a:b], vl[a:b])[0, 1]
    print("removed vs voice correlation in window: %.3f" % corr)


if __name__ == "__main__":
    main()
