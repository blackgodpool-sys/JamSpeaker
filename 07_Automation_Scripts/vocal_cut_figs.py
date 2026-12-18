# -*- coding: utf-8 -*-
"""Before / removed / after pictures of the vocal cut, in time and in frequency.

The mentor asked to see real signals at each stage rather than a description.
The board cannot hand its processed audio back to a PC, so this runs the cut
through sep_mirror.py, which reproduces the board's own SEPTEST results to the
hundredth of a dB (python sep_mirror.py), with the production CUT settings.

The input is a stereo mix built here from separately generated parts, laid out
the way a studio mix usually is: voice in the centre with a reverb tail that
differs between left and right, guitar panned left, keys panned right, bass,
kick and hi-hat in the centre.  Because each part exists on its own, the
figure can show the voice that was really there next to what the cut took out,
and the script can say exactly how much of each part survived.

    python vocal_cut_figs.py                      # the built-in mix
    python vocal_cut_figs.py --wav song.wav       # any 16-bit stereo WAV
                                                  # (no per-part figures then)

Writes v5b_vocal_stages.png, v5b_vocal_spectrogram.png and
vocal_cut_measured.json here, and copies the figures to 02_Schematics_Images.
"""
import argparse
import io
import json
import os

import numpy as np
from scipy import signal
from scipy.io import wavfile

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as _fm

import sep_mirror as sm

HERE = os.path.dirname(os.path.abspath(__file__))
REPORT_FIGS = os.path.join(HERE, os.pardir, "02_Schematics_Images")
_FONTS = os.path.join(HERE, os.pardir, "01_Presentation", "Fonts")
for _w in (400, 700):
    _fm.fontManager.addfont(os.path.join(_FONTS, "IBMPlexSansThai-%d.ttf" % _w))
matplotlib.rcParams["font.family"] = "IBM Plex Sans Thai"
TH = "IBM Plex Sans Thai"

INK, BODY, MUTED, LINE = "#17304D", "#38506B", "#7E91A8", "#D7E0EC"
PRI, PRI_S, WARM, TEAL = "#2F6FB3", "#DEEAF7", "#D98E3A", "#2E9E8F"
WHITE = "#FFFFFF"

FS = sm.RATE
DUR = 6.0
RNG = np.random.default_rng(2026)


# ------------------------------------------------------------------ the mix
def envelope(n, attack, release):
    e = np.ones(n)
    a, r = int(attack * FS), int(release * FS)
    e[:a] = np.linspace(0.0, 1.0, a)
    e[-r:] = np.linspace(1.0, 0.0, r)
    return e


def voice():
    """A sung "aa": harmonics of a moving pitch, shaped by three formants."""
    notes = [196.0, 220.0, 247.0, 262.0, 247.0, 220.0, 196.0, 175.0]
    n = int(DUR * FS)
    f0 = np.zeros(n)
    amp = np.zeros(n)
    t0 = int(0.3 * FS)
    seg = int(0.7 * FS)
    for i, f in enumerate(notes):
        s = t0 + i * seg
        e = min(s + seg - int(0.06 * FS), n)
        if s >= n:
            break
        tt = np.arange(e - s) / FS
        vib = 1.0 + 0.012 * np.sin(2 * np.pi * 5.5 * tt) * np.clip((tt - 0.25) / 0.1, 0, 1)
        f0[s:e] = f * vib
        amp[s:e] = envelope(e - s, 0.04, 0.06)
    f0[f0 == 0] = notes[0]
    phase = 2 * np.pi * np.cumsum(f0) / FS
    out = np.zeros(n)
    formants = [(730.0, 90.0, 1.0), (1090.0, 110.0, 0.6), (2440.0, 170.0, 0.35)]
    for h in range(1, 60):
        fh = h * f0
        if np.min(fh) > 8000.0:
            break
        gain = 0.02 + sum(w / np.sqrt(1.0 + ((fh - F) / (B / 2.0)) ** 2)
                          for F, B, w in formants)
        out += np.where(fh < 9000.0, gain / h, 0.0) * np.sin(h * phase)
    breath = signal.sosfilt(signal.butter(4, [2000, 6000], "bandpass", fs=FS,
                                          output="sos"), RNG.standard_normal(n))
    out = out * amp + 0.025 * breath * amp
    return out / np.sqrt(np.mean(out ** 2))


def reverb(dry):
    """A tail that differs between left and right, as a studio reverb does."""
    t = np.arange(int(1.2 * FS)) / FS
    decay = np.exp(-6.9 * t / 1.0)
    out = []
    for _ in range(2):
        ir = RNG.standard_normal(len(t)) * decay
        ir[: int(0.02 * FS)] = 0.0                       # pre-delay
        wet = signal.fftconvolve(dry, ir)[: len(dry)]
        out.append(wet / np.sqrt(np.mean(wet ** 2)))
    return out


def pluck(freq, n):
    """Karplus-Strong string."""
    d = max(int(round(FS / freq)), 2)
    a = np.zeros(d + 2)
    a[0] = 1.0
    a[d] = a[d + 1] = -0.4985
    x = np.zeros(n)
    x[:d] = RNG.uniform(-1, 1, d)
    return signal.lfilter([1.0], a, x)


CHORDS = [  # guitar voicing, keys voicing, bass root
    ([82.4, 123.5, 164.8, 196.0, 246.9, 329.6], [329.6, 392.0, 493.9], 82.4),
    ([130.8, 164.8, 196.0, 261.6, 329.6],       [261.6, 329.6, 392.0], 65.4),
    ([98.0, 123.5, 146.8, 196.0, 246.9, 392.0], [293.7, 392.0, 493.9], 98.0),
    ([146.8, 220.0, 293.7, 370.0],              [293.7, 370.0, 440.0], 73.4),
]


def backing():
    n = int(DUR * FS)
    gtr, keys, bass, kick, hats = (np.zeros(n) for _ in range(5))
    bar = int(1.4 * FS)
    for c, (g_notes, k_notes, root) in enumerate(CHORDS):
        s = int(0.3 * FS) + c * bar
        for i, f in enumerate(g_notes):                 # strummed, 12 ms a string
            o = s + int(i * 0.012 * FS)
            if o < n:
                gtr[o:o + bar] += pluck(f, min(bar, n - o))
        for half in range(2):                           # keys twice a bar
            o = s + half * (bar // 2)
            if o >= n:
                continue
            m = min(bar // 2, n - o)
            tt = np.arange(m) / FS
            for f in k_notes:
                for p, w in ((1, 1.0), (2, 0.35), (3, 0.15)):
                    keys[o:o + m] += w * np.sin(2 * np.pi * p * f * tt) * np.exp(-tt / 0.8)
        for q in range(4):                              # bass in quarter notes
            o = s + q * (bar // 4)
            if o >= n:
                continue
            m = min(bar // 4, n - o)
            tt = np.arange(m) / FS
            bass[o:o + m] += ((np.sin(2 * np.pi * root * tt)
                               + 0.3 * np.sin(4 * np.pi * root * tt))
                              * envelope(m, 0.01, 0.05))
    beat = int(0.5 * FS)
    tt = np.arange(int(0.25 * FS)) / FS
    k = np.sin(2 * np.pi * np.cumsum(45.0 + 65.0 * np.exp(-tt / 0.03)) / FS) * np.exp(-tt / 0.09)
    hp = signal.butter(4, 7000, "highpass", fs=FS, output="sos")
    for o in range(int(0.3 * FS), n - len(tt), beat):
        kick[o:o + len(tt)] += k
    for o in range(int(0.3 * FS), n - 2000, beat // 2):
        burst = signal.sosfilt(hp, RNG.standard_normal(2000)) * np.exp(-np.arange(2000) / FS / 0.03)
        hats[o:o + 2000] += burst
    norm = lambda x: x / np.sqrt(np.mean(x ** 2))
    return {k_: norm(v) for k_, v in (("guitar", gtr), ("keys", keys), ("bass", bass),
                                       ("kick", kick), ("hats", hats))}


def build_mix():
    """Each part as (left, right), panned and levelled, and the mix of them."""
    v = voice()
    rl, rr = reverb(v)
    b = backing()
    db = lambda x: 10.0 ** (x / 20.0)
    parts = {
        "voice":   (v, v),                                          # dead centre
        "reverb":  (db(-12) * rl, db(-12) * rr),                    # decorrelated
        "guitar":  (db(-5) * 0.85 * b["guitar"], db(-5) * 0.35 * b["guitar"]),
        "keys":    (db(-7) * 0.30 * b["keys"], db(-7) * 0.85 * b["keys"]),
        "bass":    (db(-4) * b["bass"], db(-4) * b["bass"]),
        "kick":    (db(-3) * b["kick"], db(-3) * b["kick"]),
        "hats":    (db(-18) * 0.55 * b["hats"], db(-18) * 0.85 * b["hats"]),
    }
    left = sum(p[0] for p in parts.values())
    right = sum(p[1] for p in parts.values())
    scale = 0.9 * 32767.0 / max(np.max(np.abs(left)), np.max(np.abs(right)))
    parts = {k: (a * scale, b_ * scale) for k, (a, b_) in parts.items()}
    return left * scale, right * scale, parts


# ------------------------------------------------------------------ figures
def frame(ax):
    ax.set_facecolor("none")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(LINE)
    ax.tick_params(colors=MUTED, labelsize=8.5, length=2.5)


def psd_db(x, ref):
    f, p = signal.welch(x, FS, nperseg=4096)
    return f, 10.0 * np.log10(np.maximum(p, 1e-20) / ref)


STAGE_NAMES = ("ก่อนตัด · เพลงต้นฉบับ", "ส่วนที่ถูกตัดออก", "หลังตัด")


def stages_figure(before, removed, after, overlays, path):
    """Three rows: waveform on the left, spectrum on the right."""
    fig, axes = plt.subplots(3, 2, figsize=(6.8, 5.2), dpi=210,
                             gridspec_kw={"width_ratios": [1.0, 1.2]},
                             layout="constrained")
    fig.patch.set_alpha(0)
    t0, t1 = 2.0, 3.4
    sl = slice(int(t0 * FS), int(t1 * FS))
    tt = np.arange(sl.stop - sl.start) / FS + t0
    lim = 1.05 * np.max(np.abs(before[sl])) / 32767.0
    _, p_ref = signal.welch(before, FS, nperseg=4096)
    ref = np.max(p_ref)
    for row, (sig, name) in enumerate(zip((before, removed, after), STAGE_NAMES)):
        axw, axs = axes[row]
        frame(axw)
        frame(axs)
        axw.plot(tt, sig[sl] / 32767.0, color=PRI, lw=0.45)
        axw.set_ylim(-lim, lim)
        axw.set_xlim(t0, t1)
        axw.set_yticks([])
        axw.set_title(name, loc="left", fontname=TH, fontsize=10.5,
                      fontweight="bold", color=INK, pad=4)
        f, p = psd_db(sig, ref)
        axs.axvspan(sm.CUT["low_hz"], sm.CUT["high_hz"], color=PRI_S, lw=0, zorder=0)
        axs.semilogx(f, p, color=PRI, lw=1.2, zorder=3)
        for label, ov, colour in overlays.get(row, ()):
            fo, po = psd_db(ov, ref)
            axs.semilogx(fo, po, color=colour, lw=1.1, ls=(0, (4, 2)), zorder=2,
                         label=label)
        if overlays.get(row):
            # bottom right is the one corner every curve has left by -60 dB
            leg = axs.legend(frameon=False, fontsize=7.8, loc="lower right",
                             handlelength=2.0, borderaxespad=0.2)
            for tx in leg.get_texts():
                tx.set_color(BODY)
        axs.set_xlim(50, 16000)
        axs.set_ylim(-75, 3)
        axs.set_xticks([100, 1000, 10000])
        axs.set_xticklabels(["100", "1k", "10k"] if row == 2 else [])
        axs.minorticks_off()
        if row < 2:
            axw.set_xticklabels([])
    axes[2][0].set_xlabel("เวลา (วินาที) · ช่องซ้าย", fontname=TH, fontsize=9, color=MUTED)
    axes[2][1].set_xlabel("ความถี่ (Hz) · แถบฟ้าคือย่านที่ตัด 250–5000 Hz",
                          fontname=TH, fontsize=9, color=MUTED)
    axes[1][1].set_ylabel("ระดับ (dB)", fontname=TH, fontsize=9, color=MUTED)
    save(fig, path)


def spectrogram_figure(before, removed, after, path):
    fig, axes = plt.subplots(1, 3, figsize=(6.8, 2.5), dpi=210, sharey=True,
                             layout="constrained")
    fig.patch.set_alpha(0)
    specs = []
    for sig in (before, removed, after):
        f, t, z = signal.stft(sig, FS, nperseg=2048, noverlap=2048 - 256)
        specs.append((f, t, 20.0 * np.log10(np.abs(z) + 1e-9)))
    top = max(np.max(s[2]) for s in specs)
    for ax, (f, t, z), name in zip(axes, specs, STAGE_NAMES):
        keep = (f >= 60) & (f <= 12000)
        ax.pcolormesh(t, f[keep], z[keep], cmap="Blues", vmin=top - 70, vmax=top,
                      shading="auto", rasterized=True)
        ax.set_yscale("log")
        ax.set_ylim(60, 12000)
        for edge in (sm.CUT["low_hz"], sm.CUT["high_hz"]):
            ax.axhline(edge, color=WARM, lw=0.8, ls=(0, (3, 2)))
        ax.set_yticks([100, 1000, 10000])
        ax.set_yticklabels(["100", "1k", "10k"])
        ax.minorticks_off()
        ax.tick_params(colors=MUTED, labelsize=8, length=2)
        for s in ax.spines.values():
            s.set_color(LINE)
        ax.set_title(name, loc="left", fontname=TH, fontsize=10,
                     fontweight="bold", color=INK, pad=4)
    axes[0].set_ylabel("ความถี่ (Hz)", fontname=TH, fontsize=9, color=MUTED)
    axes[1].set_xlabel("เวลา (วินาที) · เส้นประส้มคือขอบย่านที่ตัด",
                       fontname=TH, fontsize=9, color=MUTED)
    save(fig, path)


# The settings the board has actually used, and the range around them.  "before"
# is the state line logged on 19 Oct (band=200-6000 sharp=2 floor=0 dom=0); the
# shipped one is what has been logged since the 26 Oct listening session.
TRADEOFF = [
    ("หลวมสุด", dict(power=1, floor=0.0, dom=0.0)),
    ("", dict(power=2, floor=0.0, dom=0.0)),
    ("", dict(power=4, floor=0.2, dom=0.0)),
    ("ค่าที่ใช้จริง", dict(power=4, floor=0.2, dom=0.6)),
    ("เข้มสุด", dict(power=8, floor=0.7, dom=1.0)),
]
BEFORE = ("ค่าเดิมก่อน 26 ต.ค.", dict(low_hz=200.0, high_hz=6000.0, power=2, floor=0.0, dom=0.0))


def part_changes(left, right, parts, cfg):
    names = list(parts)
    _, _, sh, _ = sm.process(left, right, cfg, shadows=[parts[k] for k in names])
    e = lambda lr: sum(np.sum(x ** 2) for x in lr)
    out = {k: 10.0 * np.log10(e(sh[i]) / e(parts[k])) for i, k in enumerate(names)}
    inst_b = e(parts["guitar"]) + e(parts["keys"])
    inst_a = e(sh[names.index("guitar")]) + e(sh[names.index("keys")])
    out["panned"] = 10.0 * np.log10(inst_a / inst_b)
    return out


def tradeoff_figure(left, right, parts, path):
    """Voice removed against panned instruments lost, one point per setting."""
    rows = []
    for label, over in TRADEOFF + [BEFORE]:
        ch = part_changes(left, right, parts, dict(sm.CUT, **over))
        rows.append((label, -ch["panned"], -ch["voice"], ch))
    fig, ax = plt.subplots(figsize=(5.4, 3.4), dpi=210)
    fig.patch.set_alpha(0)
    frame(ax)
    ax.grid(True, color=LINE, lw=0.7)
    ax.set_axisbelow(True)
    fam = rows[:len(TRADEOFF)]
    ax.plot([r[1] for r in fam], [r[2] for r in fam], color=MUTED, lw=1.2, zorder=2)
    for label, x, y, _ in fam:
        shipped = label == "ค่าที่ใช้จริง"
        ax.scatter(x, y, s=70 if shipped else 34, color=PRI if shipped else WHITE,
                   edgecolor=PRI, lw=1.4, zorder=3)
        if label:
            ax.annotate(label, (x, y), xytext=(8, -3), textcoords="offset points",
                        fontname=TH, fontsize=9.5, color=INK if shipped else BODY,
                        fontweight="bold" if shipped else "normal")
    label, x, y, _ = rows[-1]
    ax.scatter(x, y, s=46, marker="s", color=WARM, zorder=3)
    ax.annotate(label, (x, y), xytext=(8, 4), textcoords="offset points",
                fontname=TH, fontsize=9.5, color=WARM)
    ax.set_xlabel("ดนตรีที่แพนไว้หายไป (dB) · กีตาร์และคีย์บอร์ด",
                  fontname=TH, fontsize=9.5, color=MUTED)
    ax.set_ylabel("เสียงร้องถูกตัดออก (dB)", fontname=TH, fontsize=9.5, color=MUTED)
    ax.set_xlim(0, max(r[1] for r in rows) * 1.25)
    ax.set_ylim(0, max(r[2] for r in rows) * 1.15)
    ax.tick_params(labelsize=9)
    save(fig, path)
    return rows


def save(fig, path):
    fig.savefig(path, transparent=True, bbox_inches="tight", pad_inches=0.05)
    if os.path.isdir(REPORT_FIGS):
        fig.savefig(os.path.join(REPORT_FIGS, os.path.basename(path)),
                    transparent=True, bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    print(os.path.basename(path))


# ------------------------------------------------------------------ main
def energy_db(after_lr, before_lr):
    e_b = sum(np.sum(x ** 2) for x in before_lr)
    e_a = sum(np.sum(x ** 2) for x in after_lr)
    return 10.0 * np.log10(max(e_a, 1e-20) / e_b)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--wav", help="16-bit stereo WAV to use instead of the built-in mix")
    ap.add_argument("--start", type=float, default=30.0, help="seconds into the WAV")
    args = ap.parse_args()

    if args.wav:
        rate, data = wavfile.read(args.wav)
        if rate != FS or data.ndim != 2:
            raise SystemExit("need a 44.1 kHz stereo WAV")
        s = int(args.start * FS)
        clip = data[s:s + int(DUR * FS)].astype(float)
        left, right, parts = clip[:, 0], clip[:, 1], {}
    else:
        left, right, parts = build_mix()

    names = list(parts)
    out_l, out_r, shadow, makeup = sm.process(left, right, sm.CUT,
                                              shadows=[parts[k] for k in names])
    removed = left - out_l

    overlays = {}
    result = {"settings": sm.CUT, "source": args.wav or "built-in mix",
              "makeup_db_not_in_figures": sm.CUT["makeup_db"]}
    if parts:
        backing_l = sum(parts[k][0] for k in names if k not in ("voice", "reverb"))
        overlays = {1: [("เสียงร้องจริง (ส่วนที่แยกไว้)", parts["voice"][0], WARM)],
                    2: [("ดนตรีอย่างเดียว (ส่วนที่แยกไว้)", backing_l, TEAL)]}
        loss = {k: round(energy_db(shadow[i], parts[k]), 2) for i, k in enumerate(names)}
        result["part_change_db"] = loss
        print("change in each part after the cut (makeup not included):")
        for k, v in loss.items():
            print("   %-7s %+7.2f dB" % (k, v))

    stages_figure(left, removed, out_l, overlays, os.path.join(HERE, "v5b_vocal_stages.png"))
    spectrogram_figure(left, removed, out_l, os.path.join(HERE, "v5b_vocal_spectrogram.png"))
    if parts:
        rows = tradeoff_figure(left, right, parts, os.path.join(HERE, "v5b_vocal_tradeoff.png"))
        result["tradeoff"] = [
            {"label": lab or "-", "voice_db": round(ch["voice"], 2),
             "guitar_db": round(ch["guitar"], 2), "keys_db": round(ch["keys"], 2),
             "panned_db": round(ch["panned"], 2), "bass_db": round(ch["bass"], 2)}
            for lab, _x, _y, ch in rows]
        for r in result["tradeoff"]:
            print("   %-22s voice %+6.2f  guitar %+6.2f  keys %+6.2f" %
                  (r["label"], r["voice_db"], r["guitar_db"], r["keys_db"]))
    io.open(os.path.join(HERE, "vocal_cut_measured.json"), "w", encoding="utf-8").write(
        json.dumps(result, ensure_ascii=False, indent=1))
    print("vocal_cut_measured.json")


if __name__ == "__main__":
    main()
