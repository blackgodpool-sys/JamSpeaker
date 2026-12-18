# -*- coding: utf-8 -*-
"""Pictures and numbers for the two slides that explain the vocal cut (15 Dec).

  v5b_why_stage.png  where each part sits between the speakers, with its real
                     left / right waveforms from the test song
  v5b_why_band.png   voice and guitar spectra: they share the same band
  v5b_how_1..3.png   one real 23 ms frame: L and R, the centre score, the result
  vocal_methods.json the same song through three methods, change of each part

All of it runs on the test song of vocal_cut_figs.py, through sep_mirror.py with
the settings the firmware plays music with.  Figures are drawn at the size they
are placed, so a font size here is the point size on the slide.

    python v5b_vocal_explain.py
"""
import io
import json
import os

import numpy as np
from scipy import signal

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Ellipse, FancyBboxPatch, Wedge

import sep_mirror as sm
import vocal_cut_figs as vc

HERE = vc.HERE
INK, BODY, MUTED, LINE = vc.INK, vc.BODY, vc.MUTED, vc.LINE
PRI, PRI_S, WARM, TEAL = vc.PRI, vc.PRI_S, vc.WARM, vc.TEAL
WARM_S, TEAL_S = "#FAEEDD", "#D9EFEB"
FS = sm.RATE


def save(fig, name):
    # fixed size (no tight box): the slide relies on figure inches = slide inches
    fig.savefig(os.path.join(HERE, name), dpi=220, facecolor="white")
    plt.close(fig)
    print(name)


def rms(x):
    return float(np.sqrt(np.mean(x ** 2)))


# ------------------------------------------------------------------ numbers
def band_removed(x, lo, hi):
    spec = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1.0 / FS)
    spec[(f >= lo) & (f <= hi)] = 0.0
    return np.fft.irfft(spec, len(x))


def methods(left, right, parts):
    names = list(parts)
    lo, hi = sm.CUT["low_hz"], sm.CUT["high_hz"]
    _l, _r, shadow, _m = sm.process(left, right, sm.CUT, shadows=[parts[k] for k in names])
    out = {"band_hz": [lo, hi], "parts": {}}
    for i, k in enumerate(names):
        a, b = parts[k]
        notch = vc.energy_db((band_removed(a, lo, hi), band_removed(b, lo, hi)), (a, b))
        out["parts"][k] = {
            "band_cut_db": round(float(notch), 3),
            "l_minus_r_db": round(float(max(vc.energy_db((a - b, b - a), (a, b)), -99.0)), 3),
            "ours_db": round(float(vc.energy_db(shadow[i], (a, b))), 6),
            "energy_in_band_pct": round(100.0 * (1.0 - 10.0 ** (notch / 10.0)), 1),
            "left_rms": rms(a), "right_rms": rms(b),
        }
    io.open(os.path.join(HERE, "vocal_methods.json"), "w", encoding="utf-8").write(
        json.dumps(out, ensure_ascii=False, indent=1))
    for k, v in out["parts"].items():
        print("  %-7s" % k, v)
    return out


# ------------------------------------------------------------------ why: the stage
def fig_stage(parts, info):
    w, h = 6.10, 4.34
    fig = plt.figure(figsize=(w, h))
    ax = fig.add_axes([0, 0.43, 1, 0.57])
    ax.set_xlim(0, w); ax.set_ylim(0, h * 0.57); ax.axis("off")

    def speaker(x, lab):
        ax.add_patch(FancyBboxPatch((x - 0.24, 1.42), 0.48, 0.80, fc="#E9EEF5", ec=INK, lw=1.8,
                                    boxstyle="round,pad=0,rounding_size=0.06"))
        ax.add_patch(Circle((x, 1.68), 0.16, fc="white", ec=INK, lw=1.6))
        ax.add_patch(Circle((x, 2.02), 0.07, fc="white", ec=INK, lw=1.4))
        ax.text(x, 1.30, lab, ha="center", va="top", fontsize=12, color=BODY, fontweight="bold")

    speaker(0.42, "ลำโพงซ้าย")
    speaker(w - 0.42, "ลำโพงขวา")
    # listener
    lx, ly = w / 2, 0.30
    ax.add_patch(Circle((lx, ly), 0.17, fc=INK, ec="none"))
    for s in (-1, 1):
        ax.add_patch(Ellipse((lx + s * 0.185, ly), 0.07, 0.13, fc=INK, ec="none"))
    ax.text(lx + 0.34, ly, "คนฟัง", ha="left", va="center", fontsize=12, color=BODY,
            fontweight="bold")
    for sx in (0.72, w - 0.72):
        ax.annotate("", xy=(lx + (0.28 if sx > lx else -0.28), ly + 0.16), xytext=(sx, 1.38),
                    arrowprops=dict(arrowstyle="-|>", color=LINE, lw=1.8, mutation_scale=12))

    def part(x, y, r, fc, ec, name, sub, ls="-"):
        ax.add_patch(Circle((x, y), r, fc=fc, ec=ec, lw=2.0, ls=ls))
        ax.text(x, y + 0.07, name, ha="center", va="center", fontsize=12.5, color=ec,
                fontweight="bold")
        ax.text(x, y - 0.17, sub, ha="center", va="center", fontsize=10, color=ec)

    part(1.60, 1.78, 0.43, TEAL_S, TEAL, "กีตาร์", "ค่อนซ้าย")
    part(w / 2, 1.78, 0.56, WARM_S, WARM, "เสียงร้อง", "แพนกลาง", ls=(0, (4, 2)))
    part(w - 1.60, 1.78, 0.43, TEAL_S, TEAL, "คีย์บอร์ด", "ค่อนขวา")

    # under each part: what the two speakers really play
    t0 = 2.02
    n = int(0.030 * FS)
    s = slice(int(t0 * FS), int(t0 * FS) + n)
    tt = np.arange(n) / FS * 1000
    cols = [("guitar", TEAL), ("voice", WARM), ("keys", TEAL)]
    cw = 0.293
    for i, (k, col) in enumerate(cols):
        x0 = 0.035 + i * (cw + 0.028)
        a, b = parts[k]
        lim = 1.08 * max(np.max(np.abs(a[s])), np.max(np.abs(b[s])))
        big = max(info["parts"][k]["left_rms"], info["parts"][k]["right_rms"])
        for j, (sig, lab, lev) in enumerate(((a, "ซ้าย", info["parts"][k]["left_rms"]),
                                             (b, "ขวา", info["parts"][k]["right_rms"]))):
            sub = fig.add_axes([x0, 0.262 - j * 0.146, cw, 0.092])
            sub.plot(tt, sig[s], color=col, lw=1.3)
            sub.set_xlim(0, tt[-1]); sub.set_ylim(-lim, lim); sub.axis("off")
            fig.text(x0, 0.262 - j * 0.146 + 0.096, "%s %.0f %%" % (lab, 100 * lev / big),
                     fontsize=11, color=INK, fontweight="bold", ha="left", va="bottom")
        same = k == "voice"
        fig.text(x0 + cw / 2, 0.036, "เหมือนกันทุกจุด" if same else "ดังไม่เท่ากัน",
                 ha="center", va="bottom", fontsize=12.5, color=col, fontweight="bold")
    save(fig, "v5b_why_stage.png")


def fig_band(parts, info):
    fig = plt.figure(figsize=(4.90, 1.62))
    ax = fig.add_axes([0.015, 0.24, 0.97, 0.74])
    vc.frame(ax)
    ax.spines["left"].set_visible(False)
    lo, hi = info["band_hz"]
    ax.axvspan(lo, hi, color=PRI_S, lw=0, zorder=0)
    grid = np.geomspace(70, 9000, 260)
    for k, col, lab, xy in (("guitar", TEAL, "กีตาร์", (92, 0.80)),
                            ("voice", WARM, "เสียงร้อง", (900, 1.0))):
        f, p = signal.welch(parts[k][0], FS, nperseg=8192)
        # third-octave smoothing: the shape of the part, not its single partials
        y = np.array([np.mean(p[(f >= g / 2 ** (1 / 5)) & (f <= g * 2 ** (1 / 5))]) * g
                      for g in grid])
        y = np.clip(10 * np.log10(y / y.max()) / 30 + 1, 0, None)
        ax.fill_between(grid, y, color=col, alpha=0.28, lw=0)
        ax.plot(grid, y, color=col, lw=1.8)
        ax.text(xy[0], xy[1], lab, color=col, fontsize=12, fontweight="bold", va="bottom",
                ha="center")
    ax.text(1118, 0.07, "ย่านที่ระบบทำงาน", color=PRI, fontsize=11, fontweight="bold",
            va="bottom", ha="center")
    ax.set_xscale("log"); ax.set_xlim(70, 9000); ax.set_ylim(0, 1.30); ax.set_yticks([])
    ax.set_xticks([100, 250, 1000, 5000])
    ax.set_xticklabels(["100", "250", "1k", "5k Hz"]); ax.minorticks_off()
    ax.tick_params(labelsize=10.5)
    save(fig, "v5b_why_band.png")


# ------------------------------------------------------------------ how: one real frame
def frames(left, right, parts):
    g = sm.gate(sm.CUT)
    f = np.arange(sm.N // 2 + 1) * FS / sm.N
    for s in range(int(0.4 * FS), int(5.4 * FS), sm.HOP):
        A = np.fft.rfft(left[s:s + sm.N] * sm.WINDOW)
        B = np.fft.rfft(right[s:s + sm.N] * sm.WINDOW)
        w = g * sm.centre_weight(A, B, sm.CUT)
        yield s, f, A, B, w


def pick(left, right, parts):
    """A frame with a clear voice partial (score near 1) and a clear side
    partial (score near 0) that are both loud and well apart."""
    best = None
    for s, f, A, B, w in frames(left, right, parts):
        mag = np.abs(A) + np.abs(B)
        ref = mag[(f > 250) & (f < 1700)].max()
        band = [i for i in range(1, len(f) - 1) if 420 < f[i] < 1450
                and mag[i] > mag[i - 1] and mag[i] > mag[i + 1] and mag[i] > 0.22 * ref]
        vo = [i for i in band if w[i] > 0.85]
        si = [i for i in band if w[i] < 0.06]
        for v in vo:
            for d in si:
                if abs(f[v] - f[d]) < 380:
                    continue
                score = (mag[v] * mag[d]) ** 0.5 / ref + 0.25 * min(len(vo), 4)
                if best is None or score > best[0]:
                    best = (score, s, v, d)
    return best


def fig_bins(left, right, parts):
    _sc, s0, v, d = pick(left, right, parts)
    s, f, A, B, w = next(x for x in frames(left, right, parts) if x[0] == s0)
    M = 0.5 * (A + B)
    A2, B2 = A - w * M, B - w * M
    show = (f >= 230) & (f <= 1700)
    ref = max(np.abs(A[show]).max(), np.abs(B[show]).max())
    pc = lambda x: 100 * np.abs(x) / ref
    before, after = np.sqrt((pc(A) ** 2 + pc(B) ** 2) / 2), np.sqrt((pc(A2) ** 2 + pc(B2) ** 2) / 2)
    info = {"t": round(s / FS, 2)}
    for k, i in (("voice", v), ("side", d)):
        info[k] = dict(hz=round(float(f[i])), L=round(float(pc(A)[i])), R=round(float(pc(B)[i])),
                       w=round(float(w[i]), 2), L2=round(float(pc(A2)[i])),
                       R2=round(float(pc(B2)[i])))
        # which part of the mix is really in that bin: share of its energy
        pw = {n: sum(float(np.abs(np.fft.rfft(c[s:s + sm.N] * sm.WINDOW)[i])) ** 2 for c in pr)
              for n, pr in parts.items()}
        info[k]["share_pct"] = {n: round(100 * q / sum(pw.values())) for n, q in pw.items()
                                if q / sum(pw.values()) > 0.02}
    print("  frame", info)

    # one picture per step, so each sits inside its own card
    figs = [plt.figure(figsize=(7.10, 1.40)) for _ in range(3)]
    axes = [g.add_axes([0.015, 0.215, 0.97, 0.775]) for g in figs]
    x, half = f[show], 0.5 * FS / sm.N
    for ax in axes:
        vc.frame(ax)
        ax.spines["left"].set_visible(False)
        ax.set_yticks([]); ax.set_xlim(230, 1700)
        ax.axvspan(f[v] - 1.7 * half, f[v] + 1.7 * half, color=WARM_S, lw=0, zorder=0)
        ax.axvspan(f[d] - 1.7 * half, f[d] + 1.7 * half, color=TEAL_S, lw=0, zorder=0)
        ax.set_xticks([500, 1000, 1500])
        ax.set_xticklabels(["500", "1000", "1500 Hz"]); ax.tick_params(labelsize=10)
    a0, a1, a2 = axes
    a0.bar(x - 0.42 * half, pc(A)[show], 0.80 * half, color=PRI, label="ซ้าย")
    a0.bar(x + 0.42 * half, pc(B)[show], 0.80 * half, color="#9DB4CE", label="ขวา")
    a1.bar(x, w[show], 1.5 * half,
           color=[WARM if q > 0.5 else "#C9D3DF" for q in w[show]])
    a1.axhline(1.0, color=LINE, lw=0.8)
    a2.bar(x, before[show], 1.6 * half, color="#DDE4EC", label="ก่อน")
    a2.bar(x, after[show], 1.6 * half, color=TEAL, label="หลัง")
    a0.set_ylim(0, 196); a1.set_ylim(0, 1.45); a2.set_ylim(0, 145)
    for ax in (a0, a2):
        leg = ax.legend(frameon=False, fontsize=11, loc="upper right", ncol=2, handlelength=1.0,
                        columnspacing=1.2, borderaxespad=0.0)
        for tx in leg.get_texts():
            tx.set_color(BODY)

    def tag(ax, i, y, txt, col):
        ax.text(f[i], y, txt, ha="center", va="bottom", fontsize=11.5, fontweight="bold",
                color=col, linespacing=0.95, zorder=6)
    V, D = info["voice"], info["side"]
    tag(a0, v, 104, "เสียงร้อง\nซ้าย %d  ขวา %d" % (V["L"], V["R"]), WARM)
    tag(a0, d, 104, "คีย์บอร์ด\nซ้าย %d  ขวา %d" % (D["L"], D["R"]), TEAL)
    tag(a1, v, 1.05, "คะแนน %.2f" % V["w"], WARM)
    tag(a1, d, 1.05, "คะแนน %.2f" % D["w"], TEAL)
    tag(a2, v, 104, "เหลือ %d, %d" % (V["L2"], V["R2"]), WARM)
    tag(a2, d, 104, "เหลือ %d, %d" % (D["L2"], D["R2"]), TEAL)
    for k, g in enumerate(figs):
        save(g, "v5b_how_%d.png" % (k + 1))
    return info


def main():
    left, right, parts = vc.build_mix()
    info = methods(left, right, parts)
    fig_stage(parts, info)
    fig_band(parts, info)
    info["frame"] = fig_bins(left, right, parts)
    io.open(os.path.join(HERE, "vocal_methods.json"), "w", encoding="utf-8").write(
        json.dumps(info, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
