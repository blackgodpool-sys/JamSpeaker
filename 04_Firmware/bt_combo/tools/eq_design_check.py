# -*- coding: utf-8 -*-
"""
eq_design_check.py -- numeric check of the bt_combo tone controls on a PC.

Mirrors main/eq_dsp.c: seven RBJ Audio-EQ-Cookbook biquads an octave apart
(low shelf 100 Hz, peaking 200/400/800/1600/3200 Hz, high shelf 6400 Hz) run as
transposed direct form II in float32 on int16-scale samples, then a
stereo-linked peak limiter with instant attack and 200 ms release.  Change
eq_dsp.c, change this, run it again:

    python tools/eq_design_check.py

Standard library only.  Exit code 0 means every check passed.  Section 5 prints
the table that EQ TEST on the board must reproduce.
"""
import math
import struct
import sys

# Seven centres an octave apart: band 0 is a low shelf, band 6 a high shelf,
# and the five between them peaking filters, exactly as in eq_dsp.c.
BAND_FREQS = (100.0, 200.0, 400.0, 800.0, 1600.0, 3200.0, 6400.0)
BANDS = len(BAND_FREQS)
BAND_NAMES = ("100", "200", "400", "800", "1600", "3200", "6400")
SHELF_SLOPE, PEAK_Q = 1.0, 1.41
GRID_POINTS = 48
LIMIT_CEILING = 32000.0
LIMIT_RELEASE_MS = 200.0

#                      100  200  400  800  1k6  3k2  6k4
PRESETS = {
    "FLAT":     (0, 0, 0, 0, 0, 0, 0),
    "POP":      (2, 1, 0, -1, 1, 2, 2),
    "ROCK":     (4, 3, -1, -2, 1, 3, 4),
    "JAZZ":     (2, 1, 0, 1, 2, 1, 0),
    "ACOUSTIC": (2, 1, 0, 1, 2, 2, 1),
    "VOCAL":    (-3, -2, 1, 3, 3, 1, 0),
    "BASS":     (8, 6, 3, 0, 0, 0, 0),
}
FLAT = PRESETS["FLAT"]
GAIN_MIN, GAIN_MAX, GAIN_STEP = -12, 12, 1
RATES = (44100, 48000)
TEST_RATE = 44100
TEST_FREQS = (60, 100, 200, 400, 800, 1600, 3200, 6400, 12000)
TEST_AMP = 8192.0
TEST_WARMUP, TEST_MIN_LEN = 2048, 4096

KAR_PASS_Q, KAR_STAGES = 0.707, 2
# each mode has its own voice band: the cut sounds thin if it reaches too
# wide, and vocal-only has to start above the kick drum
KAR_BAND = {"CUT": (150.0, 8000.0), "VOICE": (250.0, 8000.0)}
KAR_TEST_FREQS = (60, 200, 500, 1000, 3000, 8000, 12000)
KAR_TEST_AMP = 6000.0
KAR_WARMUP, KAR_TEST_LEN = 2048, 4096

failures = []


def check(ok, msg):
    if not ok:
        failures.append(msg)
    return ok


def f32(x):
    return struct.unpack("<f", struct.pack("<f", x))[0]


# --------------------------------------------------------------- design ----
def centres(fs):
    # 16 kHz SBC puts 6.4 kHz close to Nyquist, so hold every centre clear of it
    edge = 0.45 * fs
    return tuple(min(f, edge) for f in BAND_FREQS)


def biquad(kind, f0, fs, gain_db, qs):
    A = 10.0 ** (gain_db / 40.0)
    w0 = 2.0 * math.pi * f0 / fs
    c, s = math.cos(w0), math.sin(w0)
    if kind == "peak":
        alpha = s / (2.0 * qs)
        b0, b1, b2 = 1.0 + alpha * A, -2.0 * c, 1.0 - alpha * A
        a0, a1, a2 = 1.0 + alpha / A, -2.0 * c, 1.0 - alpha / A
    else:
        alpha = s / 2.0 * math.sqrt((A + 1.0 / A) * (1.0 / qs - 1.0) + 2.0)
        sa = 2.0 * math.sqrt(A) * alpha
        if kind == "lowshelf":
            b0 = A * ((A + 1) - (A - 1) * c + sa)
            b1 = 2 * A * ((A - 1) - (A + 1) * c)
            b2 = A * ((A + 1) - (A - 1) * c - sa)
            a0 = (A + 1) + (A - 1) * c + sa
            a1 = -2 * ((A - 1) + (A + 1) * c)
            a2 = (A + 1) + (A - 1) * c - sa
        else:
            b0 = A * ((A + 1) + (A - 1) * c + sa)
            b1 = -2 * A * ((A - 1) + (A + 1) * c)
            b2 = A * ((A + 1) + (A - 1) * c - sa)
            a0 = (A + 1) - (A - 1) * c + sa
            a1 = 2 * ((A - 1) - (A + 1) * c)
            a2 = (A + 1) - (A - 1) * c - sa
    return tuple(f32(v) for v in (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0))


def mag2(q, w):
    b0, b1, b2, a1, a2 = q
    c1, c2 = math.cos(w), math.cos(2.0 * w)
    num = b0 * b0 + b1 * b1 + b2 * b2 + 2.0 * (b0 * b1 + b1 * b2) * c1 + 2.0 * b0 * b2 * c2
    den = 1.0 + a1 * a1 + a2 * a2 + 2.0 * (a1 + a1 * a2) * c1 + 2.0 * a2 * c2
    return num / den


def response_db(coefs, f, fs):
    w = 2.0 * math.pi * f / fs
    m = 1.0
    for q in coefs:
        m *= mag2(q, w)
    return 10.0 * math.log10(max(m, 1e-24))


def grid(fs, n):
    hi = min(20000.0, 0.45 * fs)
    return [20.0 * (hi / 20.0) ** (i / (n - 1)) for i in range(n)] + list(centres(fs))


def band_kind(b):
    return "lowshelf" if b == 0 else "highshelf" if b == BANDS - 1 else "peak"


def design(gains, fs):
    f0 = centres(fs)
    coefs = []
    for b in range(BANDS):
        kind = band_kind(b)
        shape = PEAK_Q if kind == "peak" else SHELF_SLOPE
        coefs.append(biquad(kind, f0[b], fs, gains[b], shape))
    peak = max(0.0, max(response_db(coefs, f, fs) for f in grid(fs, GRID_POINTS)))
    rel = f32(math.exp(-1000.0 / (LIMIT_RELEASE_MS * fs)))
    return coefs, peak, rel


def stable(q):
    _, _, _, a1, a2 = q
    return abs(a2) < 1.0 and abs(a1) < 1.0 + a2


# ---------------------------------------------------------- sample loop ----
def run(coefs, gain, rel, samples):
    """eq_dsp_process for a signal on both channels, float32 op by op."""
    z = [[0.0, 0.0] for _ in coefs]
    g = 1.0
    out, clips, limited, min_gain = [], 0, 0, 1.0
    for s in samples:
        x = float(s)
        for k, (b0, b1, b2, a1, a2) in enumerate(coefs):
            z1, z2 = z[k]
            y = f32(f32(b0 * x) + z1)
            z[k][0] = f32(f32(f32(b1 * x) - f32(a1 * y)) + z2)
            z[k][1] = f32(f32(b2 * x) - f32(a2 * y))
            x = y
        y = f32(x * gain)
        pk = abs(y)
        g = f32(1.0 - f32(f32(1.0 - g) * rel))
        if f32(pk * g) > LIMIT_CEILING:
            g = f32(LIMIT_CEILING / pk)
        if g < 0.999:
            limited += 1
            min_gain = min(min_gain, g)
        y = f32(y * g)
        v = math.trunc(f32(y + 0.5)) if y >= 0.0 else math.trunc(f32(y - 0.5))
        if v > 32767:
            v, clips = 32767, clips + 1
        elif v < -32768:
            v, clips = -32768, clips + 1
        out.append(v)
    return out, clips, limited, min_gain


def sine(freq, fs, amp, n):
    return [int(round(amp * math.sin(2.0 * math.pi * freq * i / fs))) for i in range(n)]


def rms(xs):
    return math.sqrt(sum(float(v) * v for v in xs) / len(xs))


def db20(x):
    return 20.0 * math.log10(max(x, 1e-12))


# ----------------------------------------------------------------- run ----
print("1) 0 dB on every band is an exact pass-through")
for fs in RATES:
    coefs, _, _ = design(FLAT, fs)
    dev = max(abs(response_db(coefs, f, fs)) for f in grid(fs, 400))
    check(dev < 1e-4, "flat not identity @%d: %.6f dB" % (fs, dev))
    print("   fs=%d  max deviation %.2e dB" % (fs, dev))

print("2) every slider-reachable setting (1 dB steps) is stable")
# The bands run in series and each biquad is built from its own gain alone, so
# one band at a time covers every one of the 25**7 positions the sliders reach.
n_settings, n_unstable = 0, 0
for fs in RATES:
    for b in range(BANDS):
        for g in range(GAIN_MIN, GAIN_MAX + 1, GAIN_STEP):
            gains = tuple(g if k == b else 0 for k in range(BANDS))
            q = design(gains, fs)[0][b]
            n_settings += 1
            if not stable(q):
                n_unstable += 1
                check(False, "unstable band %s at %+d dB @%d" % (BAND_NAMES[b], g, fs))
    # and the corners, where all seven sit at an end stop at once
    for gains in (tuple([GAIN_MAX] * BANDS), tuple([GAIN_MIN] * BANDS),
                  tuple(GAIN_MAX if k % 2 == 0 else GAIN_MIN for k in range(BANDS))):
        coefs = design(gains, fs)[0]
        n_settings += 1
        if not all(stable(q) for q in coefs):
            n_unstable += 1
            check(False, "unstable %s @%d" % (gains, fs))
print("   %d designs (%d bands x %d steps x %d rates, plus the corners), unstable: %d"
      % (n_settings, BANDS, (GAIN_MAX - GAIN_MIN) // GAIN_STEP + 1, len(RATES), n_unstable))

print("3) each slider moves its own band and leaves the others alone (fs=44100)")
# For every band: +-6 dB on that slider must show up as +-6 dB where the band
# lives -- at the centre for a peaking band, out at the end of the range for a
# shelf -- and two octaves away a peaking band must be nearly out of the way.
targets = []
for b in range(BANDS):
    up = tuple(6 if k == b else 0 for k in range(BANDS))
    down = tuple(-6 if k == b else 0 for k in range(BANDS))
    kind = band_kind(b)
    at = 20.0 if kind == "lowshelf" else 20000.0 if kind == "highshelf" else BAND_FREQS[b]
    targets.append((up, at, 6.0, 1.0))
    targets.append((down, at, -6.0, 1.0))
    for away in (BAND_FREQS[b] / 4.0, BAND_FREQS[b] * 4.0):
        if kind == "peak" and 20.0 <= away <= 20000.0:
            targets.append((up, away, 0.0, 1.6))
for gains, f, want, tol in targets:
    got = response_db(design(gains, 44100)[0], f, 44100)
    ok = check(abs(got - want) <= tol, "%s @%d Hz: %.2f dB" % (gains, f, got))
    print("   %-28s %6d Hz  %+6.2f dB  (want %+.1f +-%.2f) %s"
          % (",".join("%+d" % g for g in gains), f, got, want, tol, "ok" if ok else "FAIL"))

print("4) at full scale the limiter keeps every sample inside int16")
cases = list(PRESETS.values()) + [
    tuple([12] * BANDS),
    tuple(12 if k % 2 == 0 else -12 for k in range(BANDS)),
    tuple(-12 if k % 2 == 0 else 12 for k in range(BANDS)),
] + [tuple(12 if k == b else 0 for k in range(BANDS)) for b in range(BANDS)]
for fs in RATES:
    for gains in cases:
        coefs, peak, rel = design(gains, fs)
        f_pk = max(grid(fs, 256), key=lambda f: response_db(coefs, f, fs))
        n = 3000
        signals = {
            "sin": sine(f_pk, fs, 32767, n),
            "cos": [int(round(32767 * math.cos(2.0 * math.pi * f_pk * i / fs))) for i in range(n)],
            "step": [32767] * n,
        }
        over, deepest = 0, 1.0
        for sig in signals.values():
            _, clips, _, mg = run(coefs, 1.0, rel, sig)
            over += clips
            deepest = min(deepest, mg)
        ok = check(over == 0, "overflow %s @%d: %d" % (gains, fs, over))
        print("   fs=%d %-28s boost peak %+6.2f dB  deepest limiting %+6.2f dB  overflow %d %s"
              % (fs, ",".join("%+d" % g for g in gains), peak, db20(deepest), over,
                 "ok" if ok else "FAIL"))

print("4b) at a normal level (-12 dBFS) the limiter never acts on any preset")
for name, gains in PRESETS.items():
    coefs, peak, rel = design(gains, TEST_RATE)
    f_pk = max(grid(TEST_RATE, 256), key=lambda f: response_db(coefs, f, TEST_RATE))
    _, _, limited, _ = run(coefs, 1.0, rel, sine(f_pk, TEST_RATE, TEST_AMP, 4000))
    ok = check(limited == 0, "limiter acted on %s at -12 dBFS: %d frames" % (name, limited))
    print("   %-9s at %7.1f Hz  limited frames %d %s" % (name, f_pk, limited, "ok" if ok else "FAIL"))

print("5) table EQ TEST must reproduce (gain in dB, fs=44100)")
expected = {}
print("   %-9s %8s" % ("preset", "peak") + "".join("%8d" % f for f in TEST_FREQS))
for name, gains in PRESETS.items():
    coefs, peak, rel = design(gains, TEST_RATE)
    row = [response_db(coefs, f, TEST_RATE) for f in TEST_FREQS]
    expected[name] = (coefs, rel, row)
    print("   %-9s %+8.2f" % (name, peak) + "".join("%+8.2f" % v for v in row))

print("6) the self-test's own measurement (RMS over whole cycles) agrees")
for name in PRESETS:
    coefs, rel, row = expected[name]
    for f, want in zip(TEST_FREQS, row):
        cycles = max(1, math.ceil(TEST_MIN_LEN * f / TEST_RATE))
        n = int(round(cycles * TEST_RATE / f))
        x = sine(f, TEST_RATE, TEST_AMP, TEST_WARMUP + n)
        y, _, _, _ = run(coefs, 1.0, rel, x)
        got = db20(rms(y[TEST_WARMUP:]) / rms(x[TEST_WARMUP:]))
        check(abs(got - want) < 0.1, "self-test method %s %d Hz: %.3f vs %.3f" % (name, f, got, want))
print("   %d preset x frequency cases compared" % (len(PRESETS) * len(TEST_FREQS)))


def band_level(coefs, lo, hi, n=200):
    pts = [lo * (hi / lo) ** (i / (n - 1)) for i in range(n)]
    return 10 * math.log10(sum(10 ** (response_db(coefs, f, TEST_RATE) / 10.0) for f in pts) / n)


print("7) what a listener gets, per band, vs FLAT (pink-noise average, below the limiter)")
# One column per slider, each covering the octave centred on that slider.
EDGES = [(f / math.sqrt(2.0), f * math.sqrt(2.0)) for f in BAND_FREQS]
print("   %-11s" % "setting" + "".join("%9s" % n for n in BAND_NAMES))
extra = [("%s +6" % BAND_NAMES[b], tuple(6 if k == b else 0 for k in range(BANDS)))
         for b in range(BANDS)]
for name, gains in list(PRESETS.items()) + extra:
    coefs, _, _ = design(gains, TEST_RATE)
    cells = [band_level(coefs, a, b) for a, b in EDGES]
    print("   %-11s" % name + "".join("%+9.2f" % c for c in cells))

# ------------------------------------------------------------- karaoke ----
# Mirrors the karaoke stage of eq_dsp.c: the centre (the average of the two
# channels) is split by a low pass and a high pass running in parallel, each
# repeated KAR_STAGES times for a steeper slope; what
# neither keeps is the voice, and that is subtracted from both channels (CUT) or
# faded towards (VOICE).  Sides cancel in the average, so the cut leaves them
# alone; only centred sound inside the voice band is removed.
def pass_biquad(kind, f0, fs, q):
    w0 = 2.0 * math.pi * f0 / fs
    c, s = math.cos(w0), math.sin(w0)
    alpha = s / (2.0 * q)
    a0, a1, a2 = 1.0 + alpha, -2.0 * c, 1.0 - alpha
    if kind == "lowpass":
        b0, b1, b2 = (1.0 - c) / 2.0, 1.0 - c, (1.0 - c) / 2.0
    else:
        b0, b1, b2 = (1.0 + c) / 2.0, -(1.0 + c), (1.0 + c) / 2.0
    return tuple(f32(v) for v in (b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0))


def kar_filters(mode, fs):
    """Filter A then filter B.  The cut needs the parts of the centre it keeps
    (low pass + high pass, in parallel); vocal-only band-passes the centre
    directly (high pass into low pass, in series)."""
    edge = 0.45 * fs
    low, high = KAR_BAND[mode]
    if mode == "VOICE":
        return (pass_biquad("highpass", min(low, edge), fs, KAR_PASS_Q),
                pass_biquad("lowpass", min(high, edge), fs, KAR_PASS_Q))
    return (pass_biquad("lowpass", min(low, edge), fs, KAR_PASS_Q),
            pass_biquad("highpass", min(high, edge), fs, KAR_PASS_Q))


def h_complex(q, w):
    b0, b1, b2, a1, a2 = q
    num = complex(b0 + b1 * math.cos(w) + b2 * math.cos(2 * w),
                  -(b1 * math.sin(w) + b2 * math.sin(2 * w)))
    den = complex(1.0 + a1 * math.cos(w) + a2 * math.cos(2 * w),
                  -(a1 * math.sin(w) + a2 * math.sin(2 * w)))
    return num / den


def kar_centre_db(mode, mix, f, fs):
    a_q, b_q = kar_filters(mode, fs)
    w = 2.0 * math.pi * f / fs
    ha = h_complex(a_q, w) ** KAR_STAGES
    hb = h_complex(b_q, w) ** KAR_STAGES
    voice = (ha * hb) if mode == "VOICE" else (1.0 - ha - hb)
    t = (1.0 - mix + mix * voice) if mode == "VOICE" else (1.0 - mix * voice)
    return 20.0 * math.log10(max(abs(t), 1e-12))


def run_kar(mode, mix, fs, xs_l, xs_r):
    """The karaoke part of eq_dsp_process, float32 op by op, left channel out.

    The tone controls are left flat, and flat biquads are an exact identity in
    float32 (b equals a term by term), so leaving them out changes nothing."""
    a_q, b_q = kar_filters(mode, fs)
    z = [[0.0, 0.0] for _ in range(2 * KAR_STAGES)]
    out = []
    for xl, xr in zip(xs_l, xs_r):
        xl, xr = float(xl), float(xr)
        m = f32(0.5 * f32(xl + xr))
        chain = []
        for side, (b0, b1, b2, a1, a2) in enumerate((a_q, b_q)):
            # filter B takes the centre when the two run in parallel (the cut),
            # and filter A's output when they run in series (vocal-only)
            x = m if (side == 0 or mode == "CUT") else chain[0]
            for st in range(KAR_STAGES):          # each filter runs KAR_STAGES times
                k = side * KAR_STAGES + st
                z1, z2 = z[k]
                y = f32(f32(b0 * x) + z1)
                z[k][0] = f32(f32(f32(b1 * x) - f32(a1 * y)) + z2)
                z[k][1] = f32(f32(b2 * x) - f32(a2 * y))
                x = y
            chain.append(x)
        if mode == "CUT":
            voice = f32(m - f32(chain[0] + chain[1]))
            y = f32(xl - f32(mix * voice))
        else:
            voice = chain[1]                      # the band-passed centre
            y = f32(xl + f32(mix * f32(voice - xl)))
        v = math.trunc(f32(y + 0.5)) if y >= 0.0 else math.trunc(f32(y - 0.5))
        out.append(max(-32768, min(32767, v)))
    return out


print("8) karaoke: the table KAR TEST must reproduce (mix 100, fs=44100)")
print("   %-6s %-7s %9s %9s" % ("mode", "pan", "expected", "measured"))
for mode in ("CUT", "VOICE"):
    for f in KAR_TEST_FREQS:
        cycles = max(1, math.ceil(KAR_TEST_LEN * f / TEST_RATE))
        n = int(round(cycles * TEST_RATE / f))
        x = sine(f, TEST_RATE, KAR_TEST_AMP, KAR_WARMUP + n)
        for pan in ("centre", "side"):
            xr = x if pan == "centre" else [-v for v in x]
            y = run_kar(mode, 1.0, TEST_RATE, x, xr)
            got = db20(rms(y[KAR_WARMUP:]) / rms(x[KAR_WARMUP:])) if any(y[KAR_WARMUP:]) else -120.0
            if pan == "centre":
                want = kar_centre_db(mode, 1.0, f, TEST_RATE)
                tol = 1.5 if want < -20.0 else 0.3
            elif mode == "CUT":
                want, tol = 0.0, 0.05      # the cut must not touch the sides
            else:
                want, tol = -120.0, 60.0   # vocal-only silences them
            ok = check(abs(got - want) <= tol,
                       "karaoke %s %s %d Hz: %.2f vs %.2f dB" % (mode, pan, f, got, want))
            print("   %-6s %-7s %+9.2f %+9.2f  %5d Hz %s"
                  % (mode, pan, want, got, f, "ok" if ok else "FAIL"))

print("9) karaoke keeps what it is supposed to keep (centre, mix 100)")
print("   bands: cut %.0f-%.0f Hz, vocal-only %.0f-%.0f Hz"
      % (KAR_BAND["CUT"][0], KAR_BAND["CUT"][1], KAR_BAND["VOICE"][0], KAR_BAND["VOICE"][1]))
for f, what in ((60, "bass/kick"), (100, "bass"), (1000, "voice"), (3000, "voice"),
                (10000, "air/cymbals")):
    cut = kar_centre_db("CUT", 1.0, f, TEST_RATE)
    print("   %5d Hz (%-11s) centre is %+6.2f dB after the vocal cut" % (f, what, cut))
for f in (400, 700, 1000, 2000, 3000):
    check(kar_centre_db("CUT", 1.0, f, TEST_RATE) < -12.0,
          "cut only reaches %.1f dB on the centre at %d Hz"
          % (kar_centre_db("CUT", 1.0, f, TEST_RATE), f))
# The kept parts are not free: a steeper split costs about 2 dB of centred
# content at 10 kHz, which is the price of cancelling the voice band properly.
check(kar_centre_db("CUT", 1.0, 60, TEST_RATE) > -1.0, "cut also removes the 60 Hz centre")
check(kar_centre_db("CUT", 1.0, 10000, TEST_RATE) > -3.0, "cut also removes the 10 kHz centre")

print()
print("RESULT:", "PASS" if not failures else "FAIL (%d)" % len(failures))
for msg in failures[:20]:
    print("  -", msg)
sys.exit(1 if failures else 0)
