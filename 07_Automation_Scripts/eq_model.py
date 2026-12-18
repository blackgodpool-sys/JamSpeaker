# -*- coding: utf-8 -*-
"""The EQ filter design, mirrored from 04_Firmware/bt_combo/main/eq_dsp.c.

Only the maths that turns slider positions into a frequency response: RBJ
Audio-EQ-Cookbook biquads, a low shelf on the bottom band, a high shelf on the
top one and peaking filters between, all in series.  It exists so a figure can
show the designed curve of every preset even before the board has measured it;
plot_eq_sweep.py checks it against the board's own design column every time it
runs, so the two cannot drift apart unnoticed.

    from eq_model import response_db, PRESETS
"""
import math

RATE = 44100.0
BAND_HZ = (100.0, 200.0, 400.0, 800.0, 1600.0, 3200.0, 6400.0)
SHELF_SLOPE = 1.0          # EQ_SHELF_SLOPE
PEAK_Q = 1.41              # EQ_PEAK_Q

#           100  200  400  800  1k6  3k2  6k4      eq.c PRESET_GAINS
PRESETS = {
    "FLAT":     (0, 0, 0, 0, 0, 0, 0),
    "POP":      (2, 1, 0, -1, 1, 2, 2),
    "ROCK":     (4, 3, -1, -2, 1, 3, 4),
    "JAZZ":     (2, 1, 0, 1, 2, 1, 0),
    "ACOUSTIC": (2, 1, 0, 1, 2, 2, 1),
    "VOCAL":    (-3, -2, 1, 3, 3, 1, 0),
    "BASS":     (8, 6, 3, 0, 0, 0, 0),
}


def biquad(kind, f0, gain_db, shape, fs=RATE):
    """(b0, b1, b2, a1, a2), normalised by a0, exactly as design_biquad()."""
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / fs
    c, s = math.cos(w0), math.sin(w0)
    if kind == "peak":
        alpha = s / (2.0 * shape)
        b0, b1, b2 = 1.0 + alpha * A, -2.0 * c, 1.0 - alpha * A
        a0, a1, a2 = 1.0 + alpha / A, -2.0 * c, 1.0 - alpha / A
    else:
        alpha = s / 2.0 * math.sqrt((A + 1.0 / A) * (1.0 / shape - 1.0) + 2.0)
        sa = 2.0 * math.sqrt(A) * alpha
        if kind == "lowshelf":
            b0 = A * ((A + 1.0) - (A - 1.0) * c + sa)
            b1 = 2.0 * A * ((A - 1.0) - (A + 1.0) * c)
            b2 = A * ((A + 1.0) - (A - 1.0) * c - sa)
            a0 = (A + 1.0) + (A - 1.0) * c + sa
            a1 = -2.0 * ((A - 1.0) + (A + 1.0) * c)
            a2 = (A + 1.0) + (A - 1.0) * c - sa
        else:
            b0 = A * ((A + 1.0) + (A - 1.0) * c + sa)
            b1 = -2.0 * A * ((A - 1.0) + (A + 1.0) * c)
            b2 = A * ((A + 1.0) + (A - 1.0) * c - sa)
            a0 = (A + 1.0) - (A - 1.0) * c + sa
            a1 = 2.0 * ((A - 1.0) - (A + 1.0) * c)
            a2 = (A + 1.0) - (A - 1.0) * c - sa
    return (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0)


def design(gains, fs=RATE):
    out = []
    for b, g in enumerate(gains):
        if b == 0:
            out.append(biquad("lowshelf", BAND_HZ[b], g, SHELF_SLOPE, fs))
        elif b == len(gains) - 1:
            out.append(biquad("highshelf", BAND_HZ[b], g, SHELF_SLOPE, fs))
        else:
            out.append(biquad("peak", BAND_HZ[b], g, PEAK_Q, fs))
    return out


def response_db(gains, f, fs=RATE):
    """Level change at frequency f, in dB, for the seven slider positions."""
    w = 2.0 * math.pi * f / fs
    z1 = complex(math.cos(w), -math.sin(w))
    z2 = z1 * z1
    h = 1.0 + 0.0j
    for b0, b1, b2, a1, a2 in design(gains, fs):
        h *= (b0 + b1 * z1 + b2 * z2) / (1.0 + a1 * z1 + a2 * z2)
    return 20.0 * math.log10(max(abs(h), 1e-12))
