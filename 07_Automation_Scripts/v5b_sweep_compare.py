# -*- coding: utf-8 -*-
"""Frequency-response comparison: board-measured sine sweep vs theory.

Measured: eq_sweep_measured.json, written on 2 Nov 2026 by
04_Firmware/bt_combo/tools/eq_sweep_measure.py.  The board generates a sine at
each of 61 log-spaced frequencies (20 Hz - 20 kHz), runs it through the
production filter loop (eq_dsp_process, float32), and reports the RMS level
change in dB.

Theory: computed here, independently of the board, with scipy.signal.freqz on
the RBJ biquad formulas in float64 -- the curve a textbook would draw.

Writes eq_sweep_vs_theory.json (every point, measured, theory, difference) and
v5b_sweep_compare.png for the slide.

    python -W ignore v5b_sweep_compare.py
"""
import io
import json
import os

import numpy as np
from scipy import signal
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as _fm

HERE = os.path.dirname(os.path.abspath(__file__))
_FONTS = os.path.join(HERE, os.pardir, "01_Presentation", "Fonts")
for _w in (400, 700):
    _fm.fontManager.addfont(os.path.join(_FONTS, "IBMPlexSansThai-%d.ttf" % _w))
matplotlib.rcParams["font.family"] = "IBM Plex Sans Thai"

INK, BODY, MUTED, LINE = "#17304D", "#38506B", "#7E91A8", "#D7E0EC"
PRI, TEAL, WARM, DARK = "#2F6FB3", "#2E9E8F", "#D98E3A", "#1A4A75"

FS = 44100.0
BAND_HZ = [100, 200, 400, 800, 1600, 3200, 6400]
SHELF_S, PEAK_Q = 1.0, 1.41          # eq_dsp.h
TOL_DB = 0.15                        # SELFTEST_TOL_DB in eq.c


def rbj(kind, f0, gain_db, q):
    A = 10 ** (gain_db / 40.0)
    w = 2 * np.pi * f0 / FS
    c, s = np.cos(w), np.sin(w)
    if kind == "peak":
        al = s / (2 * q)
        b = [1 + al * A, -2 * c, 1 - al * A]
        a = [1 + al / A, -2 * c, 1 - al / A]
    else:
        al = s / 2 * np.sqrt((A + 1 / A) * (1 / q - 1) + 2)
        sa = 2 * np.sqrt(A) * al
        if kind == "low":
            b = [A * ((A + 1) - (A - 1) * c + sa), 2 * A * ((A - 1) - (A + 1) * c),
                 A * ((A + 1) - (A - 1) * c - sa)]
            a = [(A + 1) + (A - 1) * c + sa, -2 * ((A - 1) + (A + 1) * c),
                 (A + 1) + (A - 1) * c - sa]
        else:
            b = [A * ((A + 1) + (A - 1) * c + sa), -2 * A * ((A - 1) + (A + 1) * c),
                 A * ((A + 1) + (A - 1) * c - sa)]
            a = [(A + 1) - (A - 1) * c + sa, 2 * ((A - 1) - (A + 1) * c),
                 (A + 1) - (A - 1) * c - sa]
    return np.array(b) / a[0], np.array(a) / a[0]


def theory_db(gains, f):
    h_total = np.ones(len(f), complex)
    for i, (f0, g) in enumerate(zip(BAND_HZ, gains)):
        kind = "low" if i == 0 else ("high" if i == len(BAND_HZ) - 1 else "peak")
        b, a = rbj(kind, f0, g, SHELF_S if kind != "peak" else PEAK_Q)
        _, h = signal.freqz(b, a, worN=f, fs=FS)
        h_total *= h
    return 20 * np.log10(np.abs(h_total))


def main():
    src = json.load(io.open(os.path.join(HERE, "eq_sweep_measured.json"), encoding="utf-8"))
    cases, errs = [], []
    for c in src["cases"]:
        gains = [float(x) for x in c["bands"].split(",")]
        f = np.array([p[0] for p in c["points"]])
        meas = np.array([p[1] for p in c["points"]])
        th = theory_db(gains, f)
        d = meas - th
        errs.extend(np.abs(d))
        cases.append({"key": c["key"], "label": c["label"], "bands": c["bands"],
                      "f": f.tolist(), "measured": meas.tolist(),
                      "theory": np.round(th, 4).tolist(),
                      "max_abs_err": round(float(np.abs(d).max()), 4)})
    out = {"source": "measured: board EQ SWEEP, 2 Nov 2026 (eq_sweep_measured.json); "
                     "theory: scipy.signal.freqz of RBJ biquads, float64",
           "n_cases": len(cases), "n_points": len(errs),
           "max_abs_err": round(float(np.max(errs)), 4),
           "mean_abs_err": round(float(np.mean(errs)), 4),
           "tol_db": TOL_DB, "cases": cases}
    json.dump(out, io.open(os.path.join(HERE, "eq_sweep_vs_theory.json"), "w", encoding="utf-8"),
              ensure_ascii=False, indent=1)

    # ------------------------------------------------------------ figure
    show = [("preset_bass", "พรีเซ็ต BASS", TEAL, "solid"),
            ("preset_vocal", "พรีเซ็ต VOCAL", WARM, "solid"),
            ("b4_up", "800 Hz +12 dB", PRI, "solid"),
            ("b1_down", "100 Hz −12 dB", DARK, (0, (5, 2)))]
    by = {c["key"]: c for c in cases}
    fig, (ax, ex) = plt.subplots(2, 1, figsize=(7.0, 4.15), sharex=True,
                                 gridspec_kw={"height_ratios": [2.15, 1], "hspace": 0.12})
    fine = np.geomspace(20, 20000, 600)
    for key, lab, col, ls in show:
        c = by[key]
        gains = [float(x) for x in c["bands"].split(",")]
        ax.plot(fine, theory_db(gains, fine), color=col, lw=1.8, ls=ls, label=lab, zorder=2)
        ax.plot(c["f"][::2], c["measured"][::2], "o", ms=3.6, mfc="white", mec=col,
                mew=1.2, zorder=3)
    ax.set_ylim(-14, 17.5)
    ax.set_yticks([-12, -6, 0, 6, 12])
    ax.set_ylabel("ขนาด (dB)", fontsize=9, color=BODY)
    ax.legend(loc="upper left", ncol=4, fontsize=8, frameon=False,
              handlelength=1.8, columnspacing=1.2, labelcolor=BODY)

    ex.axhspan(-TOL_DB, TOL_DB, color="#D9EFEB", zorder=0)
    ex.axhline(0, color=MUTED, lw=0.8, zorder=1)
    for c in cases:
        d = np.array(c["measured"]) - np.array(c["theory"])
        ex.plot(c["f"], d, "o", ms=2.4, color=TEAL, alpha=0.75, zorder=2)
    ex.set_ylim(-0.2, 0.2)
    ex.set_yticks([-0.15, 0, 0.15])
    ex.set_yticklabels(["−0.15", "0", "+0.15"])
    ex.set_ylabel("วัดได้ − ทฤษฎี\n(dB)", fontsize=8.5, color=BODY)
    ex.text(0.012, 0.80, "แถบเขียว = เกณฑ์ผ่าน ±0.15 dB", transform=ex.transAxes,
            fontsize=8, color=TEAL)
    ex.text(0.988, 0.80, "ทั้ง %d จุด ต่างมากสุด %.3f dB" % (out["n_points"], out["max_abs_err"]),
            transform=ex.transAxes, fontsize=8, color=INK, ha="right", fontweight="bold")
    ex.set_xscale("log")
    ex.set_xlim(20, 20000)
    ex.set_xticks([20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000])
    ex.set_xticklabels(["20", "50", "100", "200", "500", "1k", "2k", "5k", "10k", "20k"])
    ex.set_xlabel("ความถี่ (Hz)", fontsize=9, color=BODY)
    for a in (ax, ex):
        a.grid(True, color=LINE, lw=0.6, zorder=0)
        a.grid(False, axis="x", which="minor")
        for sp in ("top", "right"):
            a.spines[sp].set_visible(False)
        for sp in ("left", "bottom"):
            a.spines[sp].set_color(LINE)
        a.tick_params(colors=MUTED, labelsize=8, length=0)
    fig.savefig(os.path.join(HERE, "v5b_sweep_compare.png"), dpi=220, bbox_inches="tight",
                pad_inches=0.04, facecolor="white")
    print("points %d  max %.4f dB  mean %.4f dB" % (out["n_points"], out["max_abs_err"],
                                                   out["mean_abs_err"]))


if __name__ == "__main__":
    main()
