# -*- coding: utf-8 -*-
"""Before / after pictures for the four test slides, in the style of the vocal
stages slide (waveform beside spectrum), so the audience sees what each test
changed rather than reading about it (14 Dec).

Every curve comes from the firmware's own maths or from a board log:

  test 1  the song from vocal_cut_figs.py through eq_model.py (the same RBJ
          biquads as eq_dsp.c) with the BASS preset; bottom row is the board's
          EQ SWEEP of that preset (eq_sweep_measured.json).
  test 2  sine tones through sep_mirror.py (matches SEPTEST to 0.01 dB); the
          bar chart is the board's SEPTEST log of 19 Oct, not the mirror.
  test 3  a drum hit moved by the measured 11.6 ms; the bars are the measured
          delay and CPU figures.
  test 4  the same song, quiet verse then loud chorus, through the old level
          formula (fixed -45..-6 dBFS scale, 50 ms) and the current one in
          litejam.c (mid + 2x bass, scale follows the song's average, 60 ms).

    python v5b_test_signals.py
"""
import io
import json
import os
import re

import numpy as np
from scipy import signal

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import eq_model
import sep_mirror as sm
import vocal_cut_figs as vc          # fonts, colours, the test song, frame()

HERE = vc.HERE
INK, BODY, MUTED, LINE = vc.INK, vc.BODY, vc.MUTED, vc.LINE
PRI, PRI_S, WARM, TEAL = vc.PRI, vc.PRI_S, vc.WARM, vc.TEAL
GREY = "#B9C5D4"
FS = sm.RATE
LOGS = os.path.join(HERE, os.pardir, "04_Firmware", "bt_combo", "test_logs")


def title(ax, s):
    ax.set_title(s, loc="left", fontsize=10.5, fontweight="bold", color=INK, pad=4)


def xlabel(ax, s):
    ax.set_xlabel(s, fontsize=9, color=MUTED)


def legend(ax, loc="lower right"):
    leg = ax.legend(frameon=False, fontsize=7.8, loc=loc, handlelength=2.0, borderaxespad=0.2)
    for tx in leg.get_texts():
        tx.set_color(BODY)


def save(fig, name):
    vc.save(fig, os.path.join(HERE, name))
    print(name)


SONG_L = None


def song():
    global SONG_L
    if SONG_L is None:
        SONG_L = vc.build_mix()
    return SONG_L


# ------------------------------------------------------------------ test 1
def biquads(x, gains):
    y = x.astype(float)
    for b0, b1, b2, a1, a2 in eq_model.design(gains):
        y = signal.lfilter([b0, b1, b2], [1.0, a1, a2], y)
    return y


def fig_eq():
    left, _right, _p = song()
    gains = eq_model.PRESETS["BASS"]
    after = biquads(left, gains)
    fig = plt.figure(figsize=(8.0, 5.2), dpi=210, layout="constrained")
    fig.patch.set_alpha(0)
    gs = fig.add_gridspec(3, 2, width_ratios=[1.0, 1.2])
    t0, t1 = 2.0, 3.4
    sl = slice(int(t0 * FS), int(t1 * FS))
    tt = np.arange(sl.stop - sl.start) / FS + t0
    lim = 1.05 * max(np.max(np.abs(left[sl])), np.max(np.abs(after[sl]))) / 32767.0
    _, p_ref = signal.welch(left, FS, nperseg=4096)
    ref = np.max(p_ref)
    f, p_b = vc.psd_db(left, ref)
    _, p_a = vc.psd_db(after, ref)
    for row, (sig, name) in enumerate(((left, "ก่อน EQ · เพลงต้นฉบับ"),
                                       (after, "หลัง EQ · พรีเซ็ต BASS (ยกเสียงต่ำ)"))):
        axw = fig.add_subplot(gs[row, 0]); axs = fig.add_subplot(gs[row, 1])
        vc.frame(axw); vc.frame(axs)
        axw.plot(tt, sig[sl] / 32767.0, color=PRI if row == 0 else TEAL, lw=0.45)
        axw.set_ylim(-lim, lim); axw.set_xlim(t0, t1); axw.set_yticks([])
        axw.set_xticklabels([])
        title(axw, name)
        axs.axvspan(20, 400, color=PRI_S, lw=0, zorder=0)
        if row == 1:
            axs.semilogx(f, p_b, color=GREY, lw=1.0, zorder=2, label="ก่อน EQ")
        axs.semilogx(f, p_a if row else p_b, color=PRI if row == 0 else TEAL, lw=1.2,
                     zorder=3, label="หลัง EQ" if row else None)
        if row == 1:
            legend(axs, "upper right")
        axs.set_xlim(40, 16000); axs.set_ylim(-75, 12)
        axs.set_xticks([100, 1000, 10000])
        axs.set_xticklabels(["100", "1k", "10k"] if row else []); axs.minorticks_off()
    xlabel(fig.axes[2], "เวลา (วินาที) · ช่องซ้าย")

    # bottom row: the board's own sweep of the same preset
    data = json.load(io.open(os.path.join(HERE, "eq_sweep_measured.json"), encoding="utf-8"))
    case = [c for c in data["cases"] if c["key"] == "preset_bass"][0]
    hz = [p[0] for p in case["points"]]
    got = [p[1] for p in case["points"]]
    want = [p[2] for p in case["points"]]
    ax = fig.add_subplot(gs[2, :])
    vc.frame(ax)
    ax.axvspan(20, 400, color=PRI_S, lw=0, zorder=0)
    ax.axhline(0, color=LINE, lw=0.8)
    ax.semilogx(hz, want, color=TEAL, lw=1.6, label="ที่ออกแบบไว้", zorder=2)
    ax.semilogx(hz, got, "o", ms=3.2, color=INK, label="บอร์ดวัดได้จริง", zorder=3)
    ax.set_xlim(20, 20000); ax.set_ylim(-2, 10)
    ax.set_xticks([20, 100, 1000, 10000, 20000])
    ax.set_xticklabels(["20", "100", "1k", "10k", "20k"]); ax.minorticks_off()
    ax.set_ylabel("dB", fontsize=9, color=MUTED)
    title(ax, "เสียงเปลี่ยนไปเท่าไร · วัดบนบอร์ดจริง")
    legend(ax, "upper right")
    xlabel(ax, "ความถี่ (Hz) · แถบฟ้าคือเสียงต่ำที่ถูกยก")
    save(fig, "v5b_sig_eq.png")


# ------------------------------------------------------------------ test 2
def septest():
    rows = {}
    txt = io.open(os.path.join(LOGS, "2026-10-19_sep_hq_test.log"), encoding="utf-8-sig").read()
    for m in re.finditer(r"SEPTEST CUT\s+(\d+) Hz\s+centre\s+([-+\d.]+) dB ok\s+side\s+([-+\d.]+)", txt):
        rows[int(m.group(1))] = (float(m.group(2)), float(m.group(3)))
    return rows


def fig_vocal():
    n = int(0.6 * FS)
    t = np.arange(n) / FS
    tone = 0.4 * 32767 * np.sin(2 * np.pi * 1000 * t)
    c_l, c_r, _s, _m = sm.process(tone, tone, sm.SEPTEST_CUT)          # centre: L = R
    s_l, s_r, _s, _m = sm.process(tone, -tone, sm.SEPTEST_CUT)         # side: L = -R
    fig = plt.figure(figsize=(8.0, 5.2), dpi=210, layout="constrained")
    fig.patch.set_alpha(0)
    gs = fig.add_gridspec(2, 2, width_ratios=[1.0, 1.25])
    w0 = int(0.30 * FS)
    win = slice(w0, w0 + int(0.004 * FS))
    ms = (np.arange(win.stop - win.start)) / FS * 1000
    for row, (out, name, col) in enumerate(((c_l, "Phantom Center 1 kHz · แทนเสียงร้อง", WARM),
                                            (s_l, "แพนด้านข้าง 1 kHz · แทนดนตรี", TEAL))):
        ax = fig.add_subplot(gs[row, 0])
        vc.frame(ax)
        ax.plot(ms, tone[win] / 32767, color=GREY, lw=2.4, label="ก่อน")
        ax.plot(ms, out[win] / 32767, color=col, lw=1.4, label="หลัง")
        ax.set_ylim(-0.48, 0.66); ax.set_yticks([])
        title(ax, name)
        ax.text(0.01, 0.97, "เทา = ก่อน", transform=ax.transAxes, ha="left", va="top",
                fontsize=8.2, color=MUTED, fontweight="bold")
        if row == 1:
            xlabel(ax, "เวลา (มิลลิวินาที)")
        else:
            ax.set_xticklabels([])
        lv = 20 * np.log10(np.sqrt(np.mean(out[w0:w0 + 8192] ** 2)) /
                           np.sqrt(np.mean(tone[w0:w0 + 8192] ** 2)) + 1e-12)
        ax.text(0.98, 0.96, "หายไป" if lv < -40 else "อยู่ครบ", transform=ax.transAxes,
                ha="right", va="top", fontsize=10, fontweight="bold", color=col)

    rows = septest()
    fr = sorted(rows)
    ax = fig.add_subplot(gs[:, 1])
    vc.frame(ax)
    x = np.arange(len(fr))
    cen = [max(rows[f][0], -95) for f in fr]
    sid = [rows[f][1] for f in fr]
    ax.bar(x - 0.19, cen, 0.36, color=WARM, label="Phantom Center (เสียงร้อง)")
    ax.bar(x + 0.19, [min(v, -0.6) for v in sid], 0.36, color=TEAL, label="แพนด้านข้าง (ดนตรี)")
    ax.axhline(-20, color=WARM, lw=1, ls=(0, (4, 2)))
    ax.text(len(fr) - 0.5, -21.5, "ต้องลดเกิน 20 dB", ha="right", va="top", fontsize=7.8, color=WARM)
    ax.axhline(0, color=LINE, lw=0.8)
    for i, v in enumerate(cen):
        ax.text(i - 0.19, v - 2, "%.0f" % abs(rows[fr[i]][0]) if v > -1 else "%.0f" % rows[fr[i]][0],
                ha="center", va="top", fontsize=7.6, color=INK)
    ax.set_xticks(x)
    ax.set_xticklabels(["%g k" % (f / 1000) if f >= 1000 else "%d" % f for f in fr])
    ax.set_ylim(-102, 6)
    ax.set_ylabel("ระดับที่เหลือ (dB)", fontsize=9, color=MUTED)
    xlabel(ax, "ความถี่ของเสียงทดสอบ (Hz) · ย่านที่ตัดในการทดสอบ 200–6000 Hz")
    title(ax, "วัดบนบอร์ดจริง · ทุกความถี่")
    leg = ax.legend(frameon=False, fontsize=7.8, loc="lower left", bbox_to_anchor=(0, 0.0))
    for tx in leg.get_texts():
        tx.set_color(BODY)
    save(fig, "v5b_sig_vocal.png")


# ------------------------------------------------------------------ test 3
def fig_latency():
    fig = plt.figure(figsize=(8.0, 5.2), dpi=210, layout="constrained")
    fig.patch.set_alpha(0)
    gs = fig.add_gridspec(4, 1, height_ratios=[1, 1, 0.62, 0.62])
    n = int(0.060 * FS)
    t = np.arange(n) / FS * 1000
    hit = np.zeros(n)
    k0 = int(0.008 * FS)
    kk = np.arange(n - k0) / FS
    hit[k0:] = np.sin(2 * np.pi * (55 + 90 * np.exp(-kk * 60)) * kk) * np.exp(-kk * 45)
    d = int(round(0.0116 * FS))
    out = np.concatenate([np.zeros(d), hit[:-d]])
    for row, (sig, name, col) in enumerate(((hit, "เสียงเข้า · จังหวะกลอง", GREY),
                                            (out, "เสียงออก · หลังคาราโอเกะ + EQ", PRI))):
        ax = fig.add_subplot(gs[row])
        vc.frame(ax)
        ax.plot(t, sig, color=col if row else BODY, lw=1.2)
        ax.set_xlim(0, 60); ax.set_ylim(-1.1, 1.1); ax.set_yticks([])
        ax.axvline(8, color=MUTED, lw=0.9, ls=(0, (3, 2)))
        if row == 1:
            ax.axvline(8 + 11.6, color=PRI, lw=0.9, ls=(0, (3, 2)))
            ax.annotate("", xy=(8 + 11.6, 0.40), xytext=(8, 0.40),
                        arrowprops=dict(arrowstyle="<|-|>", color=INK, lw=1.2, mutation_scale=10))
            ax.text(8 + 5.8, 0.50, "ช้าลง 11.6 ms", ha="center", va="bottom", fontsize=9.5,
                    fontweight="bold", color=INK)
            xlabel(ax, "เวลา (มิลลิวินาที)")
        else:
            ax.set_xticklabels([])
        title(ax, name)

    def budget(ax, name, used, parts, limit, total, unit):
        vc.frame(ax)
        ax.spines["left"].set_visible(False)
        x0 = 0
        for v, c, lab in parts:
            ax.barh(0, v, left=x0, height=0.55, color=c)
            if lab:
                ax.text(x0 + v / 2, 0, lab, ha="center", va="center", fontsize=7.8,
                        color="white", fontweight="bold")
            x0 += v
        ax.barh(0, total - x0, left=x0, height=0.55, color="#EEF2F7")
        ax.axvline(limit, color=WARM, lw=1.6)
        ax.text(limit, 0.42, " เพดาน %g %s" % (limit, unit), ha="left", va="bottom", fontsize=8,
                color=WARM, fontweight="bold")
        ax.set_xlim(0, total); ax.set_ylim(-0.45, 0.75); ax.set_yticks([])
        ax.tick_params(labelsize=8)
        title(ax, "%s · ใช้ %g %s" % (name, used, unit))

    budget(fig.add_subplot(gs[2]), "ความหน่วง", 11.6, [(11.6, PRI, "11.6")], 30, 40, "ms")
    budget(fig.add_subplot(gs[3]), "CPU", 44.2,
           [(10.8, TEAL, "EQ 10.8"), (33.4, PRI, "คาราโอเกะ 33.4")], 60, 100, "%")
    save(fig, "v5b_sig_latency.png")


# ------------------------------------------------------------------ test 4
def levels(mid, period_ms, new):
    """Level 0-100 every period, as take_level() in litejam.c (new) or as it
    was before 14 Dec (fixed -45..-6 dBFS scale on the plain mid energy)."""
    step = int(FS * period_ms / 1000)
    lp = 0.0
    a = 701 / 32768.0
    bass = np.empty_like(mid)
    for i, m in enumerate(mid):
        lp += (m - lp) * a
        bass[i] = lp
    shown, avg, have = 0.0, 0.0, False
    out = []
    for s in range(0, len(mid) - step, step):
        e = np.mean(mid[s:s + step] ** 2)
        eb = np.mean(bass[s:s + step] ** 2)
        if new:
            db = 10 * np.log10((e + 2.0 * eb) / 32768.0 ** 2 + 1e-12)
            tgt = 0.0
            if db > -55:
                if not have:
                    avg, have = db, True
                avg += (db - avg) * (period_ms / 1000 / 4.0)
                tgt = min(100, max(0, 35 + (db - avg) * (65 / 7.0)))
            shown = tgt if tgt > shown else shown * 0.55 + tgt * 0.45
        else:
            db = 10 * np.log10(e / 32768.0 ** 2 + 1e-12)
            tgt = min(100, max(0, (db + 45) / 39 * 100))
            shown = tgt if tgt > shown else shown * 0.75 + tgt * 0.25
        out.append(shown)
    return np.arange(len(out)) * period_ms / 1000, np.array(out)


def fig_guitar():
    left, right, _p = song()
    mid = (left + right) / 2
    seg = np.concatenate([mid * 10 ** (-8 / 20), mid * 10 ** (-8 / 20), mid, mid])
    # the phone's song measured -9..-12 dB on the board: put the chorus there
    chorus = seg[len(seg) // 2:]
    seg *= 10 ** ((-10.0 - 10 * np.log10(np.mean(chorus ** 2) / 32768.0 ** 2)) / 20)
    fig = plt.figure(figsize=(8.0, 5.2), dpi=210, layout="constrained")
    fig.patch.set_alpha(0)
    gs = fig.add_gridspec(3, 1, height_ratios=[0.8, 1, 1])
    ax = fig.add_subplot(gs[0])
    vc.frame(ax)
    tt = np.arange(len(seg)) / FS
    ax.plot(tt[::20], seg[::20] / 32768, color=GREY, lw=0.4)
    ax.set_xlim(0, tt[-1]); ax.set_yticks([]); ax.set_xticklabels([])
    ax.text(tt[-1] * 0.25, 1.02, "ท่อนเบา", ha="center", va="bottom", fontsize=8.5, color=MUTED,
            transform=ax.get_xaxis_transform())
    ax.text(tt[-1] * 0.75, 1.02, "ท่อนดัง", ha="center", va="bottom", fontsize=8.5, color=MUTED,
            transform=ax.get_xaxis_transform())
    title(ax, "เพลงที่เล่น")
    for row, (new, name, col) in enumerate(((False, "ก่อนแก้ · ไฟค้างเกือบเต็มตลอด", WARM),
                                            (True, "หลังแก้ · ไฟขึ้นลงตามจังหวะ", TEAL))):
        t, lv = levels(seg, 60 if new else 50, new)
        ax = fig.add_subplot(gs[row + 1])
        vc.frame(ax)
        ax.fill_between(t, lv, color=col, alpha=0.25, lw=0)
        ax.plot(t, lv, color=col, lw=1.0)
        ax.set_xlim(0, tt[-1]); ax.set_ylim(0, 105); ax.set_yticks([0, 50, 100])
        ax.set_ylabel("ระดับไฟ", fontsize=9, color=MUTED)
        q = lv[len(lv) // 8:]
        ax.text(0.99, 0.06, "จำลอง · เฉลี่ย %.0f · แกว่ง (SD) %.0f" % (q.mean(), q.std()),
                transform=ax.transAxes, ha="right", va="bottom", fontsize=8.6,
                fontweight="bold", color=INK,
                bbox=dict(fc="white", ec="none", alpha=0.85, pad=1.5))
        title(ax, name)
        if row == 1:
            xlabel(ax, "เวลา (วินาที) · คำนวณด้วยสูตรเดียวกับเฟิร์มแวร์")
        else:
            ax.set_xticklabels([])
        print("  guitar %s mean %.1f sd %.1f" % ("new" if new else "old", q.mean(), q.std()))
    save(fig, "v5b_sig_guitar.png")


if __name__ == "__main__":
    fig_eq()
    fig_vocal()
    fig_latency()
    fig_guitar()
