# -*- coding: utf-8 -*-
"""The vocal cut (HQ, spectral) mirrored from 04_Firmware/bt_combo/main/sep_stft.c.

Same window (root-Hann, 1024 points, half-window hop), same voice-band gate,
same per-bin decision (agreement of the two channels, then centre-over-sides
dominance, then floor and power), same subtraction of the weighted centre.  It
exists because the board has no way to hand its processed audio back to a PC,
so the before/removed/after pictures the mentor asked for have to be drawn from
a mirror -- and a mirror is only worth drawing from once it has been shown to
give the board's own answers.  Running this file does exactly that check:

    python sep_mirror.py

It repeats the board's SEPTEST tone cases and compares with the board log.
The one deliberate difference from the firmware: the board packs L and R into
one complex FFT (L + jR) to halve the work; here each channel gets its own real
FFT.  The two are mathematically identical.
"""
import sys

import numpy as np

N = 1024
HOP = N // 2
RATE = 44100

# Production CUT settings: sep_stft.h and the per-mode band in eq.c.
CUT = dict(low_hz=250.0, high_hz=5000.0, power=4, floor=0.20, dom=0.60,
           makeup_db=3.0, mix=1.0)

# What SEPTEST runs with: band 200-6000, dominance left at zero, no makeup.
SEPTEST_CUT = dict(low_hz=200.0, high_hz=6000.0, power=4, floor=0.20, dom=0.0,
                   makeup_db=0.0, mix=1.0)

# 2026-09-28_hq_separation_board_test.log, CUT rows: (Hz, centre dB, side dB)
BOARD_SEPTEST_CUT = [(100, -0.03, -0.01), (500, -69.71, 0.00), (1000, -72.39, 0.00),
                     (3000, -90.67, -0.00), (12000, -0.00, -0.00)]

WINDOW = np.sqrt(0.5 * (1.0 - np.cos(2.0 * np.pi * np.arange(N) / N)))


def gate(cfg, rate=RATE):
    """build_gate(): 1 inside the band, fading out over half an octave each side."""
    f = np.arange(N // 2 + 1) * rate / N
    lo, hi = cfg["low_hz"], cfg["high_hz"]
    g = np.zeros_like(f)
    g[(f >= lo) & (f <= hi)] = 1.0
    rise = (f >= lo / 1.5) & (f < lo)
    g[rise] = (f[rise] - lo / 1.5) / (lo - lo / 1.5)
    fall = (f > hi) & (f <= hi * 1.5)
    g[fall] = 1.0 - (f[fall] - hi) / (hi * 0.5)
    return np.clip(g, 0.0, 1.0)


def centre_weight(L, R, cfg):
    """centre_weight(), vectorised over bins: how centred each bin is, 0..1."""
    cross = (L * np.conj(R)).real
    den = np.abs(L) ** 2 + np.abs(R) ** 2 + 1e-9
    m = np.minimum(2.0 * cross / den, 1.0)
    m[cross <= 0.0] = 0.0
    if cfg["dom"] > 0.0:
        me = np.abs(0.5 * (L + R)) ** 2
        se = np.abs(0.5 * (L - R)) ** 2
        d = np.maximum((me - se) / (me + se + 1e-9), 0.0)
        m = m * ((1.0 - cfg["dom"]) + cfg["dom"] * d)
    if cfg["floor"] > 0.0:
        m = (m - cfg["floor"]) / (1.0 - cfg["floor"])
    m = np.where(m > 0.0, m, 0.0)
    return m ** cfg["power"]


def process(left, right, cfg, shadows=(), rate=RATE):
    """Run the cut over whole signals.

    shadows: extra (left, right) pairs that receive the weights decided from the
    main signal, without taking part in the decision.  Given separately recorded
    parts of a mix, this tells how much of each part the cut removed -- the way
    the original PC prototype measured voice and instrument loss.

    Returns (left_out, right_out, [shadow outputs]) before the makeup gain, and
    the makeup gain separately, so input = removed + output holds exactly.
    """
    g = gate(cfg, rate)
    pad = N
    sigs = [(left, right)] + list(shadows)
    n = len(left)
    padded = [(np.pad(a, (pad, pad)), np.pad(b, (pad, pad))) for a, b in sigs]
    outs = [(np.zeros(n + 2 * pad), np.zeros(n + 2 * pad)) for _ in sigs]
    for start in range(0, n + pad, HOP):
        spec = [(np.fft.rfft(a[start:start + N] * WINDOW),
                 np.fft.rfft(b[start:start + N] * WINDOW)) for a, b in padded]
        Lm, Rm = spec[0]
        a_w = cfg["mix"] * g * centre_weight(Lm, Rm, cfg)
        for (Ls, Rs), (ol, orr) in zip(spec, outs):
            M = 0.5 * (Ls + Rs)
            ol[start:start + N] += np.fft.irfft(Ls - a_w * M, N) * WINDOW
            orr[start:start + N] += np.fft.irfft(Rs - a_w * M, N) * WINDOW
    trimmed = [(ol[pad:pad + n], orr[pad:pad + n]) for ol, orr in outs]
    makeup = 10.0 ** (cfg["makeup_db"] / 20.0)
    return trimmed[0][0], trimmed[0][1], trimmed[1:], makeup


def run_tone(cfg, freq, centre, rate=RATE):
    """run_tone(): a steady tone through the cut, int16 in and out like the
    board, level change of each channel in dB after the settling time."""
    amp, skip, meas = 6000.0, N * 4, rate // 4
    # The tone carries on for two windows past the end of the measurement.  On
    # the board it never stops while being measured; stopping it inside the
    # measured stretch puts a broadband step there whose out-of-band part is
    # not cut, and that step -- not the cut -- would set the result.
    t = np.arange(skip + meas + 2 * N)
    v = amp * np.sin(2.0 * np.pi * freq * t / rate)
    li = np.round(v)
    ri = np.round(v if centre else -v)
    lo, ro, _, makeup = process(li, ri, cfg, rate=rate)
    lo = np.clip(np.round(lo * makeup), -32768, 32767)
    ro = np.clip(np.round(ro * makeup), -32768, 32767)
    span = slice(skip, skip + meas)
    e_in = np.sum(v[span] ** 2)

    def db(x):
        return 10.0 * np.log10(max(np.sum(x[span] ** 2), 1e-12) / e_in)
    return db(lo), db(ro)


def self_check():
    print("mirror vs board, SEPTEST CUT settings")
    print("   Hz   centre: board  mirror    side: board  mirror")
    ok = True
    for hz, b_c, b_s in BOARD_SEPTEST_CUT:
        m_c, _ = run_tone(SEPTEST_CUT, hz, True)
        m_s, _ = run_tone(SEPTEST_CUT, hz, False)
        in_band = 200 <= hz <= 6000
        # In band both sit at the rounding floor of 16-bit audio, where the exact
        # figure depends on the order of float operations; what has to match is
        # that the tone is gone.  Everywhere else they must agree closely.
        c_ok = (m_c < -60.0) if in_band else abs(m_c - b_c) < 0.2
        s_ok = abs(m_s - b_s) < 0.2
        ok &= c_ok and s_ok
        print("%6d   %+8.2f  %+8.2f %s   %+8.2f  %+8.2f %s"
              % (hz, b_c, m_c, "ok" if c_ok else "FAIL",
                 b_s, m_s, "ok" if s_ok else "FAIL"))
    print("RESULT", "PASS" if ok else "FAIL")
    return ok


if __name__ == "__main__":
    sys.exit(0 if self_check() else 1)
