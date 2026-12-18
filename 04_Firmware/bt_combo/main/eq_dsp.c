/* eq_dsp.c -- see eq_dsp.h.  Mirrored by tools/eq_design_check.py. */

#include "eq_dsp.h"

#include <math.h>
#include <string.h>

#define EQ_PI 3.14159265358979323846

/* Named by centre frequency: with seven bands "bass/mid/treble" stops meaning
   anything, and the numbers are what the sliders are labelled with. */
static const char *const BAND_NAMES[EQ_BAND_COUNT] = {
    "100", "200", "400", "800", "1600", "3200", "6400"
};

typedef enum {
    KIND_LOW_SHELF,
    KIND_PEAK,
    KIND_HIGH_SHELF,
    KIND_HIGH_PASS,     /* karaoke centre path: gain_db unused */
    KIND_LOW_PASS,
} filter_kind_t;

/* RBJ Audio-EQ-Cookbook.  Worked in double, because it only runs when a
 * setting changes, and stored as float for the sample loop. */
static void design_biquad(eq_biquad_t *out, filter_kind_t kind, double f0, double fs,
                          double gain_db, double q_or_slope)
{
    double A  = pow(10.0, gain_db / 40.0);
    double w0 = 2.0 * EQ_PI * f0 / fs;
    double c  = cos(w0);
    double s  = sin(w0);
    double b0, b1, b2, a0, a1, a2;

    if (kind == KIND_HIGH_PASS || kind == KIND_LOW_PASS) {
        double alpha = s / (2.0 * q_or_slope);
        a0 = 1.0 + alpha;
        a1 = -2.0 * c;
        a2 = 1.0 - alpha;
        if (kind == KIND_LOW_PASS) {
            b0 = (1.0 - c) / 2.0;
            b1 =  1.0 - c;
            b2 = (1.0 - c) / 2.0;
        } else {
            b0 =  (1.0 + c) / 2.0;
            b1 = -(1.0 + c);
            b2 =  (1.0 + c) / 2.0;
        }
    } else if (kind == KIND_PEAK) {
        double alpha = s / (2.0 * q_or_slope);
        b0 = 1.0 + alpha * A;
        b1 = -2.0 * c;
        b2 = 1.0 - alpha * A;
        a0 = 1.0 + alpha / A;
        a1 = -2.0 * c;
        a2 = 1.0 - alpha / A;
    } else {
        double alpha = s / 2.0 * sqrt((A + 1.0 / A) * (1.0 / q_or_slope - 1.0) + 2.0);
        double sa    = 2.0 * sqrt(A) * alpha;
        if (kind == KIND_LOW_SHELF) {
            b0 =        A * ((A + 1.0) - (A - 1.0) * c + sa);
            b1 =  2.0 * A * ((A - 1.0) - (A + 1.0) * c);
            b2 =        A * ((A + 1.0) - (A - 1.0) * c - sa);
            a0 =             (A + 1.0) + (A - 1.0) * c + sa;
            a1 = -2.0 *     ((A - 1.0) + (A + 1.0) * c);
            a2 =             (A + 1.0) + (A - 1.0) * c - sa;
        } else {
            b0 =        A * ((A + 1.0) + (A - 1.0) * c + sa);
            b1 = -2.0 * A * ((A - 1.0) + (A + 1.0) * c);
            b2 =        A * ((A + 1.0) + (A - 1.0) * c - sa);
            a0 =             (A + 1.0) - (A - 1.0) * c + sa;
            a1 =  2.0 *     ((A - 1.0) - (A + 1.0) * c);
            a2 =             (A + 1.0) - (A - 1.0) * c - sa;
        }
    }

    out->b0 = (float)(b0 / a0);
    out->b1 = (float)(b1 / a0);
    out->b2 = (float)(b2 / a0);
    out->a1 = (float)(a1 / a0);
    out->a2 = (float)(a2 / a0);
}

/* |H(e^jw)|^2 of one biquad, straight from its (float) coefficients. */
static double biquad_mag2(const eq_biquad_t *q, double w)
{
    double c1 = cos(w);
    double c2 = cos(2.0 * w);
    double b0 = q->b0, b1 = q->b1, b2 = q->b2, a1 = q->a1, a2 = q->a2;

    double num = b0 * b0 + b1 * b1 + b2 * b2
               + 2.0 * (b0 * b1 + b1 * b2) * c1 + 2.0 * b0 * b2 * c2;
    double den = 1.0 + a1 * a1 + a2 * a2
               + 2.0 * (a1 + a1 * a2) * c1 + 2.0 * a2 * c2;
    return num / den;
}

static double response_db(const eq_design_t *d, double freq_hz, double fs)
{
    double w    = 2.0 * EQ_PI * freq_hz / fs;
    double mag2 = 1.0;
    for (int b = 0; b < EQ_BAND_COUNT; b++) {
        mag2 *= biquad_mag2(&d->band[b], w);
    }
    if (mag2 < 1e-24) {
        mag2 = 1e-24;
    }
    return 10.0 * log10(mag2);
}

void eq_dsp_design(eq_design_t *out, const int8_t gains_db[EQ_BAND_COUNT],
                   const eq_karaoke_cfg_t *karaoke, uint32_t sample_rate)
{
    double fs   = sample_rate ? (double)sample_rate : 44100.0;
    /* SBC can arrive at 16 kHz, where a 6 kHz shelf is close to Nyquist; keep
       every centre frequency clear of it. */
    double edge = 0.45 * fs;
    static const double CENTRES[EQ_BAND_COUNT] = EQ_BAND_FREQS;
    double f0[EQ_BAND_COUNT];

    for (int b = 0; b < EQ_BAND_COUNT; b++) {
        /* 16 kHz SBC puts 6.4 kHz close to Nyquist, so hold every centre clear. */
        f0[b] = fmin(CENTRES[b], edge);
        filter_kind_t kind = (b == 0)                  ? KIND_LOW_SHELF
                           : (b == EQ_BAND_COUNT - 1)  ? KIND_HIGH_SHELF
                                                       : KIND_PEAK;
        double shape = (kind == KIND_PEAK) ? EQ_PEAK_Q : EQ_SHELF_SLOPE;
        design_biquad(&out->band[b], kind, f0[b], fs, gains_db[b], shape);
    }

    /* The band edges come in from the settings, so clamp them here rather than
       trusting the caller: 16 kHz SBC would otherwise push them past Nyquist. */
    uint8_t mode = (karaoke && (unsigned)karaoke->mode < EQ_KARAOKE_COUNT)
                 ? karaoke->mode : (uint8_t)EQ_KARAOKE_OFF;
    double  mix  = karaoke ? karaoke->mix : 1.0;
    double  lo   = karaoke && karaoke->low_hz  ? (double)karaoke->low_hz  : EQ_KAR_LOW_HZ;
    double  hi_f = karaoke && karaoke->high_hz ? (double)karaoke->high_hz : EQ_KAR_HIGH_HZ;

    lo   = fmax(EQ_KAR_EDGE_MIN_HZ, fmin(lo, edge));
    hi_f = fmax(lo * 1.5, fmin(fmin(hi_f, EQ_KAR_EDGE_MAX_HZ), edge));

    /* The two modes need opposite filters.  The cut works out the voice by
       subtracting the parts of the centre it wants to keep, so it needs those
       parts: a low pass and a high pass, in parallel.  Vocal-only keeps the
       voice itself, and nothing is subtracted, so it can band-pass the centre
       directly -- a high pass into a low pass, in series.  Deriving it by
       subtraction instead put a +4 dB bump just under the lower edge, which is
       exactly where the kick drum sits. */
    if (mode == EQ_KARAOKE_ONLY_VOCAL) {
        design_biquad(&out->kar_lo, KIND_HIGH_PASS, lo,   fs, 0.0, EQ_KAR_PASS_Q);
        design_biquad(&out->kar_hi, KIND_LOW_PASS,  hi_f, fs, 0.0, EQ_KAR_PASS_Q);
    } else {
        design_biquad(&out->kar_lo, KIND_LOW_PASS,  lo,   fs, 0.0, EQ_KAR_PASS_Q);
        design_biquad(&out->kar_hi, KIND_HIGH_PASS, hi_f, fs, 0.0, EQ_KAR_PASS_Q);
    }
    out->karaoke     = mode;
    out->kar_mix     = (mix < 0.0) ? 0.0f : (mix > 1.0 ? 1.0f : (float)mix);
    out->kar_low_hz  = (uint16_t)(lo + 0.5);
    out->kar_high_hz = (uint16_t)(hi_f + 0.5);

    bool any_gain = false;
    for (int b = 0; b < EQ_BAND_COUNT; b++) {
        if (gains_db[b] != 0) any_gain = true;
    }
    out->flat = (!any_gain && out->karaoke == EQ_KARAOKE_OFF);

    /* The remaining gain reduction shrinks by 1/e every EQ_LIMIT_RELEASE_MS. */
    out->release_coef = (float)exp(-1000.0 / (EQ_LIMIT_RELEASE_MS * fs));

    /* Informational: how far above the input a steady tone can come out, i.e.
       how hard the limiter may have to work at full volume. */
    double hi   = fmin(20000.0, edge);
    double peak = 0.0;
    for (int i = 0; i < EQ_GRID_POINTS; i++) {
        double f = 20.0 * pow(hi / 20.0, (double)i / (double)(EQ_GRID_POINTS - 1));
        double r = response_db(out, f, fs);
        if (r > peak) {
            peak = r;
        }
    }
    for (int b = 0; b < EQ_BAND_COUNT; b++) {
        double r = response_db(out, f0[b], fs);
        if (r > peak) {
            peak = r;
        }
    }
    out->peak_db = (float)peak;
}

float eq_dsp_response_db(const eq_design_t *design, float freq_hz, uint32_t sample_rate)
{
    double fs = sample_rate ? (double)sample_rate : 44100.0;
    return (float)response_db(design, (double)freq_hz, fs);
}

/* H(e^jw) of one biquad, as a complex number.  The karaoke cut subtracts a
 * filtered copy of the signal from it, so the phase matters: |1 - H| is not
 * something |H| alone can answer. */
static void biquad_response(const eq_biquad_t *q, double w, double *re, double *im)
{
    double c1 = cos(w), s1 = sin(w), c2 = cos(2.0 * w), s2 = sin(2.0 * w);
    double nr = q->b0 + q->b1 * c1 + q->b2 * c2;
    double ni =       - q->b1 * s1 - q->b2 * s2;
    double dr = 1.0   + q->a1 * c1 + q->a2 * c2;
    double di =       - q->a1 * s1 - q->a2 * s2;
    double d  = dr * dr + di * di;
    if (d < 1e-30) {
        d = 1e-30;
    }
    *re = (nr * dr + ni * di) / d;
    *im = (ni * dr - nr * di) / d;
}

float eq_dsp_karaoke_centre_db(const eq_design_t *design, float freq_hz, uint32_t sample_rate)
{
    double fs = sample_rate ? (double)sample_rate : 44100.0;
    double w  = 2.0 * EQ_PI * (double)freq_hz / fs;
    double hr, hi, lr, li;

    biquad_response(&design->kar_lo, w, &lr, &li);
    biquad_response(&design->kar_hi, w, &hr, &hi);
    /* Both filters run EQ_KAR_STAGES times, so square their responses. */
    for (int st = 1; st < EQ_KAR_STAGES; st++) {
        double r = lr * lr - li * li, i = 2.0 * lr * li;
        lr = r; li = i;
        r = hr * hr - hi * hi; i = 2.0 * hr * hi;
        hr = r; hi = i;
    }
    double br, bi;
    if (design->karaoke == EQ_KARAOKE_ONLY_VOCAL) {
        br = lr * hr - li * hi;             /* the two in series: a band pass */
        bi = lr * hi + li * hr;
    } else {
        br = 1.0 - lr - hr;                 /* centre minus what is kept: the voice */
        bi =     - li - hi;
    }

    double mix = design->kar_mix, tr, ti;
    if (design->karaoke == EQ_KARAOKE_ONLY_VOCAL) {
        tr = 1.0 - mix + mix * br;          /* fade from untouched to band only */
        ti = mix * bi;
    } else if (design->karaoke == EQ_KARAOKE_CUT_VOCAL) {
        tr = 1.0 - mix * br;                /* subtract the band */
        ti = -mix * bi;
    } else {
        tr = 1.0;
        ti = 0.0;
    }

    double m2 = tr * tr + ti * ti;
    return (float)(10.0 * log10(m2 < 1e-24 ? 1e-24 : m2));
}

const char *eq_karaoke_name(eq_karaoke_t mode)
{
    switch (mode) {
    case EQ_KARAOKE_CUT_VOCAL:  return "CUT";
    case EQ_KARAOKE_ONLY_VOCAL: return "VOICE";
    case EQ_KARAOKE_OFF:        return "OFF";
    default:                    return "?";
    }
}

void eq_dsp_reset(eq_state_t *state)
{
    memset(state, 0, sizeof(*state));
    state->limiter_gain = 1.0f;
}

static inline float snap_denormal(float z)
{
    return (z > -1e-15f && z < 1e-15f) ? 0.0f : z;
}

static inline int16_t to_i16(float y, uint32_t *clipped)
{
    int32_t v = (int32_t)(y >= 0.0f ? y + 0.5f : y - 0.5f);
    if (v > INT16_MAX) {
        (*clipped)++;
        return INT16_MAX;
    }
    if (v < INT16_MIN) {
        (*clipped)++;
        return INT16_MIN;
    }
    return (int16_t)v;
}

void eq_dsp_process(eq_state_t *state, const eq_design_t *design,
                    int16_t *pcm, size_t frames, float gain,
                    eq_dsp_report_t *report)
{
    const eq_biquad_t *klo = &design->kar_lo;
    const eq_biquad_t *khi = &design->kar_hi;
    const float        rel = design->release_coef;
    const int          kar = design->karaoke;
    const float        kmix = design->kar_mix;

    /* Filter memory copied into plain locals: nothing can alias them, so the
       compiler is free to keep them in registers instead of reloading the
       struct through a pointer on every one of the seven bands. */
    eq_tdf2_t *L = state->ch[0];
    eq_tdf2_t *R = state->ch[1];
    float lz1[EQ_BAND_COUNT], lz2[EQ_BAND_COUNT];
    float rz1[EQ_BAND_COUNT], rz2[EQ_BAND_COUNT];
    for (int b = 0; b < EQ_BAND_COUNT; b++) {
        lz1[b] = L[b].z1; lz2[b] = L[b].z2;
        rz1[b] = R[b].z1; rz2[b] = R[b].z2;
    }
    float kla1 = state->kar[0].z1,     kla2 = state->kar[0].z2;
    float klb1 = state->kar[1].z1,     klb2 = state->kar[1].z2;
    float kha1 = state->kar[2].z1,     kha2 = state->kar[2].z2;
    float khb1 = state->kar[3].z1,     khb2 = state->kar[3].z2;

    float    g        = state->limiter_gain;
    float    min_gain = 1.0f;
    uint32_t limited  = 0;
    uint32_t clipped  = 0;

    for (size_t i = 0; i < frames; i++) {
        float xl = (float)pcm[2 * i];
        float xr = (float)pcm[2 * i + 1];
        float y;

        /* Karaoke first, so the tone controls and the limiter act on what the
           listener will actually hear.  The centre is the average of the two
           channels; the voice is that centre minus the parts of it kept by the
           two filters, which run in parallel on it, not in series. */
        if (kar != EQ_KARAOKE_OFF) {
            float m  = 0.5f * (xl + xr);
            float lo, hh, in2;

            lo  = klo->b0 * m + kla1;        /* filter A: see eq_dsp_design */
            kla1 = klo->b1 * m - klo->a1 * lo + kla2;
            kla2 = klo->b2 * m - klo->a2 * lo;
            y   = klo->b0 * lo + klb1;
            klb1 = klo->b1 * lo - klo->a1 * y + klb2;
            klb2 = klo->b2 * lo - klo->a2 * y;
            lo  = y;

            /* Filter B takes the centre when the two run in parallel (the cut)
               and filter A's output when they run in series (vocal-only). */
            in2 = (kar == EQ_KARAOKE_CUT_VOCAL) ? m : lo;
            hh  = khi->b0 * in2 + kha1;
            kha1 = khi->b1 * in2 - khi->a1 * hh + kha2;
            kha2 = khi->b2 * in2 - khi->a2 * hh;
            y   = khi->b0 * hh + khb1;
            khb1 = khi->b1 * hh - khi->a1 * y + khb2;
            khb2 = khi->b2 * hh - khi->a2 * y;
            hh  = y;

            if (kar == EQ_KARAOKE_CUT_VOCAL) {
                y   = m - (lo + hh);        /* what neither filter kept: the voice */
                xl -= kmix * y;             /* take it out, keep the sides */
                xr -= kmix * y;
            } else {
                y   = hh;                   /* the band-passed centre: the voice */
                xl += kmix * (y - xl);      /* fade the other way: keep the voice */
                xr += kmix * (y - xr);
            }
        }

        /* Seven bands in series, both channels, transposed direct form II. */
        for (int b = 0; b < EQ_BAND_COUNT; b++) {
            const eq_biquad_t *q = &design->band[b];
            y      = q->b0 * xl + lz1[b];
            lz1[b] = q->b1 * xl - q->a1 * y + lz2[b];
            lz2[b] = q->b2 * xl - q->a2 * y;
            xl     = y;
            y      = q->b0 * xr + rz1[b];
            rz1[b] = q->b1 * xr - q->a1 * y + rz2[b];
            rz2[b] = q->b2 * xr - q->a2 * y;
            xr     = y;
        }
        xl *= gain;
        xr *= gain;

        /* Stereo-linked so the image does not shift: recover toward unity,
           then pull the gain down at once if this frame would pass the
           ceiling.  Instant attack means the ceiling is never exceeded. */
        float al = fabsf(xl);
        float ar = fabsf(xr);
        float pk = (al > ar) ? al : ar;
        g = 1.0f - (1.0f - g) * rel;
        if (pk * g > EQ_LIMIT_CEILING) {
            g = EQ_LIMIT_CEILING / pk;
        }
        if (g < 0.999f) {
            limited++;
            if (g < min_gain) {
                min_gain = g;
            }
        }

        pcm[2 * i]     = to_i16(xl * g, &clipped);
        pcm[2 * i + 1] = to_i16(xr * g, &clipped);
    }

    /* Digital silence lets the filter memory decay toward denormal values,
       which floating-point hardware handles very slowly.  Once per chunk is
       plenty to stop that. */
    for (int b = 0; b < EQ_BAND_COUNT; b++) {
        L[b].z1 = snap_denormal(lz1[b]);
        L[b].z2 = snap_denormal(lz2[b]);
        R[b].z1 = snap_denormal(rz1[b]);
        R[b].z2 = snap_denormal(rz2[b]);
    }
    state->kar[0].z1     = snap_denormal(kla1);
    state->kar[0].z2     = snap_denormal(kla2);
    state->kar[1].z1     = snap_denormal(klb1);
    state->kar[1].z2     = snap_denormal(klb2);
    state->kar[2].z1     = snap_denormal(kha1);
    state->kar[2].z2     = snap_denormal(kha2);
    state->kar[3].z1     = snap_denormal(khb1);
    state->kar[3].z2     = snap_denormal(khb2);
    state->limiter_gain  = g;

    if (report != NULL) {
        report->limited_frames = limited;
        report->clipped        = clipped;
        report->min_gain       = min_gain;
    }
}

const char *eq_band_name(eq_band_t band)
{
    return ((unsigned)band < EQ_BAND_COUNT) ? BAND_NAMES[band] : "?";
}
