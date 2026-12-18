/* sep_stft.c -- see sep_stft.h.  Parameters chosen by sep_prototype.py. */

#include "sep_stft.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "esp_timer.h"

#include "audio.h"

#define TAG          "sep"
#define SEP_PI       3.14159265358979323846
#define SEP_BINS     (SEP_N / 2 + 1)
/* Root-Hann applied on the way in and on the way out is a Hann window overall,
   and a Hann window at half-window hop adds up to exactly one. */
#define SEP_OLA_NORM 1.0f

/* --- tables, built once ---------------------------------------------------- */
static float s_tw[SEP_N];               /* N/2 complex twiddles, interleaved */
static float s_win[SEP_N];              /* Hann */
static bool  s_ready = false;

/* --- settings: written by any task, picked up by the writer ---------------- */
static portMUX_TYPE      s_mux      = portMUX_INITIALIZER_UNLOCKED;
static sep_cfg_t         s_cfg      = { .mode = EQ_KARAOKE_OFF, .mix = 1.0f };
static uint32_t          s_rate     = 44100;
static volatile uint32_t s_gen      = 1;

/* --- writer task only ----------------------------------------------------- */
static sep_cfg_t s_act;                 /* the settings in force */
static uint32_t  s_act_gen  = 0;
static uint32_t  s_act_rate = 44100;
static float     s_gate[SEP_BINS];      /* which bins the voice band covers */
static float     s_makeup   = 1.0f;

static int16_t s_hist[2][SEP_N];        /* the last N input samples per channel */
static float   s_ola[2][SEP_N];         /* overlap-add accumulator */
static float   s_z[2 * SEP_N];          /* one complex frame: L in re, R in im */
static int16_t s_stage[2][SEP_HOP];     /* input waiting for the next frame */
static size_t  s_stage_fill = 0;
static int16_t s_fifo[2 * SEP_HOP * 2]; /* finished output, interleaved stereo */
static size_t  s_fifo_head = 0, s_fifo_count = 0;

static uint64_t s_stat_frames, s_stat_us_sum;
static uint32_t s_stat_us_max;

/* ------------------------------------------------------------------------- */
/*                                  FFT                                      */
/* ------------------------------------------------------------------------- */

static void build_twiddles(float *tw, unsigned log2n)
{
    unsigned n = 1u << log2n;
    for (unsigned j = 0; j < n / 2; j++) {
        double a = -2.0 * SEP_PI * (double)j / (double)n;
        tw[2 * j]     = (float)cos(a);
        tw[2 * j + 1] = (float)sin(a);
    }
}

static void bit_reverse(float *d, unsigned log2n)
{
    unsigned n = 1u << log2n;
    for (unsigned i = 1, j = 0; i < n; i++) {
        unsigned bit = n >> 1;
        for (; j & bit; bit >>= 1) {
            j ^= bit;
        }
        j |= bit;
        if (i < j) {
            float tr = d[2 * i],     ti = d[2 * i + 1];
            d[2 * i]     = d[2 * j]; d[2 * i + 1] = d[2 * j + 1];
            d[2 * j]     = tr;       d[2 * j + 1] = ti;
        }
    }
}

/* In-place radix-2 complex FFT.  Written out rather than taken from a library so
 * the firmware keeps its one-directory build and so sep_self_test() can check it
 * against a direct transform on the board itself. */
static void fft_forward(float *d, unsigned log2n, const float *tw)
{
    unsigned n = 1u << log2n;
    bit_reverse(d, log2n);

    for (unsigned s = 1; s <= log2n; s++) {
        unsigned m    = 1u << s;
        unsigned half = m >> 1;
        unsigned step = n / m;
        for (unsigned k = 0; k < n; k += m) {
            /* Walking the twiddle table instead of multiplying out its index
               every iteration: this loop runs 5120 times per frame. */
            const float *w = tw;
            float *a = &d[2 * k];
            float *b = &d[2 * (k + half)];
            for (unsigned j = 0; j < half; j++, a += 2, b += 2, w += 2 * step) {
                const float wr = w[0];
                const float wi = w[1];
                float tr = b[0] * wr - b[1] * wi;
                float ti = b[0] * wi + b[1] * wr;
                b[0] = a[0] - tr;
                b[1] = a[1] - ti;
                a[0] += tr;
                a[1] += ti;
            }
        }
    }
}

/* The inverse is the forward transform of the conjugate, conjugated and scaled:
 * one routine covers both directions, so there is only one to get right. */
static void fft_inverse(float *d, unsigned log2n, const float *tw)
{
    unsigned n = 1u << log2n;
    for (unsigned i = 0; i < n; i++) {
        d[2 * i + 1] = -d[2 * i + 1];
    }
    fft_forward(d, log2n, tw);
    float scale = 1.0f / (float)n;
    for (unsigned i = 0; i < n; i++) {
        d[2 * i]     =  d[2 * i] * scale;
        d[2 * i + 1] = -d[2 * i + 1] * scale;
    }
}

/* ------------------------------------------------------------------------- */
/*                              settings                                     */
/* ------------------------------------------------------------------------- */

static void build_gate(void)
{
    double bin_hz = (double)s_act_rate / (double)SEP_N;
    double lo = s_act.low_hz  ? s_act.low_hz  : 200.0;
    double hi = s_act.high_hz ? s_act.high_hz : 6000.0;

    for (int k = 0; k < SEP_BINS; k++) {
        double f = k * bin_hz;
        double g;
        if (f < lo / 1.5 || f > hi * 1.5) {
            g = 0.0;
        } else if (f < lo) {
            g = (f - lo / 1.5) / (lo - lo / 1.5);     /* fade in over half an octave */
        } else if (f > hi) {
            g = 1.0 - (f - hi) / (hi * 0.5);          /* and out again */
        } else {
            g = 1.0;
        }
        s_gate[k] = (float)(g < 0.0 ? 0.0 : (g > 1.0 ? 1.0 : g));
    }
}

static void clear_state(void)
{
    memset(s_hist, 0, sizeof(s_hist));
    memset(s_ola, 0, sizeof(s_ola));
    memset(s_stage, 0, sizeof(s_stage));
    s_stage_fill = 0;
    s_fifo_head = s_fifo_count = 0;
}

static void pick_up_settings(void)
{
    if (s_gen == s_act_gen) {
        return;
    }
    uint8_t was = s_act.mode;

    portENTER_CRITICAL(&s_mux);
    s_act      = s_cfg;
    s_act_rate = s_rate;
    s_act_gen  = s_gen;
    portEXIT_CRITICAL(&s_mux);

    if (s_act.power < 1) {
        s_act.power = 1;
    } else if (s_act.power > SEP_POWER_MAX) {
        s_act.power = SEP_POWER_MAX;
    }
    if (s_act.floor < 0.0f) s_act.floor = 0.0f;
    if (s_act.floor > 0.9f) s_act.floor = 0.9f;
    if (s_act.dom < 0.0f)   s_act.dom   = 0.0f;
    if (s_act.dom > 1.0f)   s_act.dom   = 1.0f;

    build_gate();
    s_makeup = powf(10.0f, s_act.makeup_db / 20.0f);

    /* Coming back from off, the history holds audio from minutes ago. */
    if (was == EQ_KARAOKE_OFF && s_act.mode != EQ_KARAOKE_OFF) {
        clear_state();
    }
}

esp_err_t sep_init(uint32_t sample_rate)
{
    if (sample_rate) {
        s_rate = sample_rate;
    }
    build_twiddles(s_tw, SEP_LOG2_N);
    for (unsigned i = 0; i < SEP_N; i++) {
        double hann = 0.5 * (1.0 - cos(2.0 * SEP_PI * (double)i / (double)SEP_N));
        s_win[i] = (float)sqrt(hann);
    }
    s_act      = s_cfg;
    s_act_rate = s_rate;
    s_act_gen  = s_gen;
    build_gate();
    clear_state();
    s_ready = true;
    ESP_LOGI(TAG, "แยกเสียงตามความถี่พร้อม: หน้าต่าง %u จุด หน่วง %.1f ms",
             (unsigned)SEP_N, 1000.0 * (double)(SEP_N - SEP_HOP + SEP_HOP) / (double)s_rate);
    return ESP_OK;
}

void sep_set(const sep_cfg_t *cfg)
{
    if (cfg == NULL) {
        return;
    }
    portENTER_CRITICAL(&s_mux);
    s_cfg = *cfg;
    s_gen++;
    portEXIT_CRITICAL(&s_mux);
}

void sep_get(sep_cfg_t *out)
{
    portENTER_CRITICAL(&s_mux);
    *out = s_cfg;
    portEXIT_CRITICAL(&s_mux);
}

void sep_set_rate(uint32_t sample_rate)
{
    if (sample_rate == 0) {
        return;
    }
    portENTER_CRITICAL(&s_mux);
    if (sample_rate != s_rate) {
        s_rate = sample_rate;
        s_gen++;
    }
    portEXIT_CRITICAL(&s_mux);
}

bool sep_active(void)
{
    sep_cfg_t c;
    sep_get(&c);
    return s_ready && c.mode != EQ_KARAOKE_OFF;
}

uint32_t sep_delay_frames(void)
{
    return sep_active() ? (SEP_N - SEP_HOP) : 0;
}

/* ------------------------------------------------------------------------- */
/*                          one analysis frame                               */
/* ------------------------------------------------------------------------- */

/* How centred one bin is, 0..1, with the decision shaped by floor and power. */
static inline float centre_weight(float lre, float lim, float rre, float rim,
                                  float fl, int power, float dom)
{
    float cross = lre * rre + lim * rim;            /* Re(L * conj(R)) */
    if (cross <= 0.0f) {
        return 0.0f;                                 /* out of phase: not centred */
    }
    float den = lre * lre + lim * lim + rre * rre + rim * rim + 1e-9f;
    float m   = 2.0f * cross / den;
    if (m > 1.0f) {
        m = 1.0f;
    }

    /* The second question: how much louder is the middle than the sides?  An
       instrument panned a little agrees well between the channels and scores
       high on m alone, but it still leaves plenty of energy in the difference. */
    if (dom > 0.0f) {
        float mre = 0.5f * (lre + rre), mim = 0.5f * (lim + rim);
        float sre = 0.5f * (lre - rre), sim = 0.5f * (lim - rim);
        float me  = mre * mre + mim * mim;
        float se  = sre * sre + sim * sim;
        float d   = (me - se) / (me + se + 1e-9f);
        if (d < 0.0f) {
            d = 0.0f;
        }
        m *= (1.0f - dom) + dom * d;
    }
    if (fl > 0.0f) {
        m = (m - fl) / (1.0f - fl);
        if (m <= 0.0f) {
            return 0.0f;
        }
    }
    float out = m;
    for (int i = 1; i < power; i++) {
        out *= m;
    }
    return out;
}

static void separate_spectrum(void)
{
    const int   mode  = s_act.mode;
    const float g     = s_act.mix;
    const float fl    = s_act.floor;
    const int   power = s_act.power;
    const float dom   = s_act.dom;

    /* The two channels went in as one complex signal (L + jR), so each bin k of
       the transform has to be paired with bin N-k to get the two spectra back:
         L[k] = (Z[k] + conj(Z[N-k])) / 2
         R[k] = (Z[k] - conj(Z[N-k])) / 2j
       The pair is then modified and written straight back, which is why no
       second pair of spectrum buffers is needed. */
    for (int k = 0; k <= SEP_N / 2; k++) {
        int kk = (k == 0) ? 0 : (SEP_N - k);
        float zr = s_z[2 * k],  zi = s_z[2 * k + 1];
        float yr = s_z[2 * kk], yi = s_z[2 * kk + 1];

        float lre = 0.5f * (zr + yr);
        float lim = 0.5f * (zi - yi);
        float rre = 0.5f * (zi + yi);
        float rim = 0.5f * (yr - zr);

        float w = s_gate[k];
        if (w > 0.0f) {
            w *= centre_weight(lre, lim, rre, rim, fl, power, dom);
        }

        float mre = 0.5f * (lre + rre);              /* the centre of the image */
        float mim = 0.5f * (lim + rim);
        if (mode == EQ_KARAOKE_CUT_VOCAL) {
            float a = g * w;                         /* take the centre out */
            lre -= a * mre;  lim -= a * mim;
            rre -= a * mre;  rim -= a * mim;
        } else {
            /* Vocal-only keeps w times the centre and nothing else, so a band
               that is only half centred fades out instead of staying put --
               which is what the PC prototype measured and chose. */
            lre += g * (w * mre - lre);  lim += g * (w * mim - lim);
            rre += g * (w * mre - rre);  rim += g * (w * mim - rim);
        }

        /* Z[k] = L + jR, and the mirror bin carries the conjugates. */
        s_z[2 * k]      = lre - rim;
        s_z[2 * k + 1]  = lim + rre;
        if (kk != k) {
            s_z[2 * kk]     =  lre + rim;
            s_z[2 * kk + 1] = -lim + rre;
        }
    }
}

static inline int16_t to_i16(float v)
{
    int32_t s = (int32_t)(v >= 0.0f ? v + 0.5f : v - 0.5f);
    if (s > INT16_MAX) return INT16_MAX;
    if (s < INT16_MIN) return INT16_MIN;
    return (int16_t)s;
}

static void frame_step(void)
{
    int64_t t0 = esp_timer_get_time();

    for (int ch = 0; ch < 2; ch++) {
        memmove(s_hist[ch], s_hist[ch] + SEP_HOP, (SEP_N - SEP_HOP) * sizeof(int16_t));
        memcpy(s_hist[ch] + SEP_N - SEP_HOP, s_stage[ch], SEP_HOP * sizeof(int16_t));
    }

    for (unsigned n = 0; n < SEP_N; n++) {
        float w = s_win[n];
        s_z[2 * n]     = (float)s_hist[0][n] * w;
        s_z[2 * n + 1] = (float)s_hist[1][n] * w;
    }

    fft_forward(s_z, SEP_LOG2_N, s_tw);
    separate_spectrum();
    fft_inverse(s_z, SEP_LOG2_N, s_tw);

    for (unsigned n = 0; n < SEP_N; n++) {
        float w = s_win[n] * SEP_OLA_NORM;
        s_ola[0][n] += s_z[2 * n]     * w;
        s_ola[1][n] += s_z[2 * n + 1] * w;
    }

    /* The oldest SEP_HOP samples have now had every overlapping frame added to
       them, so they are finished and can go out. */
    for (unsigned n = 0; n < SEP_HOP; n++) {
        size_t slot = (s_fifo_head + s_fifo_count) % (2 * SEP_HOP);
        s_fifo[2 * slot]     = to_i16(s_ola[0][n] * s_makeup);
        s_fifo[2 * slot + 1] = to_i16(s_ola[1][n] * s_makeup);
        if (s_fifo_count < 2 * SEP_HOP) {
            s_fifo_count++;
        } else {
            s_fifo_head = (s_fifo_head + 1) % (2 * SEP_HOP);   /* cannot happen */
        }
    }

    for (int ch = 0; ch < 2; ch++) {
        memmove(s_ola[ch], s_ola[ch] + SEP_HOP, (SEP_N - SEP_HOP) * sizeof(float));
        memset(s_ola[ch] + SEP_N - SEP_HOP, 0, SEP_HOP * sizeof(float));
    }

    uint32_t dt = (uint32_t)(esp_timer_get_time() - t0);
    s_stat_frames++;
    s_stat_us_sum += dt;
    if (dt > s_stat_us_max) {
        s_stat_us_max = dt;
    }
}

void sep_process(int16_t *pcm, size_t frames)
{
    pick_up_settings();

    if (!s_ready || s_act.mode == EQ_KARAOKE_OFF) {
        return;
    }

    for (size_t i = 0; i < frames; i++) {
        s_stage[0][s_stage_fill] = pcm[2 * i];
        s_stage[1][s_stage_fill] = pcm[2 * i + 1];
        if (++s_stage_fill == SEP_HOP) {
            s_stage_fill = 0;
            frame_step();
        }

        if (s_fifo_count > 0) {
            pcm[2 * i]     = s_fifo[2 * s_fifo_head];
            pcm[2 * i + 1] = s_fifo[2 * s_fifo_head + 1];
            s_fifo_head    = (s_fifo_head + 1) % (2 * SEP_HOP);
            s_fifo_count--;
        } else {
            /* Only while the first window fills, right after switching on. */
            pcm[2 * i] = pcm[2 * i + 1] = 0;
        }
    }
}

/* ------------------------------------------------------------------------- */
/*                             diagnostics                                   */
/* ------------------------------------------------------------------------- */

void sep_print_stat(bool reset)
{
    uint64_t f = s_stat_frames, us = s_stat_us_sum;
    uint32_t mx = s_stat_us_max;
    double avg = f ? (double)us / (double)f : 0.0;
    /* One frame of work has to fit in the time one hop of audio lasts. */
    double budget = 1e6 * (double)SEP_HOP / (double)s_act_rate;

    printf("SEP STAT active=%d frames=%llu avg_us=%.1f max_us=%" PRIu32
           " budget_us=%.0f load_pct=%.2f delay_ms=%.1f window=%u\n",
           sep_active() ? 1 : 0, (unsigned long long)f, avg, mx, budget,
           budget > 0 ? 100.0 * avg / budget : 0.0,
           1000.0 * (double)sep_delay_frames() / (double)s_act_rate, (unsigned)SEP_N);

    if (reset) {
        s_stat_frames = s_stat_us_sum = 0;
        s_stat_us_max = 0;
        printf("LOG SEP stats reset\n");
    }
}

/* --- self test ----------------------------------------------------------- */

#define SEP_TEST_LOG2  6                    /* 64 points: small enough for a DFT */
#define SEP_TEST_BLOCK 256
#define SEP_TEST_AMP   6000.0f

static uint32_t s_rnd = 12345;
static float test_rand(void)
{
    s_rnd = s_rnd * 1664525u + 1013904223u;
    return ((float)((s_rnd >> 8) & 0xFFFF) / 32768.0f) - 1.0f;
}

/* The FFT against the definition, on random data.  A wrong twiddle or a wrong
 * butterfly shows up here and nowhere else. */
static float fft_vs_dft_db(void)
{
    const unsigned n = 1u << SEP_TEST_LOG2;
    float tw[1u << SEP_TEST_LOG2];
    float d[2 * (1u << SEP_TEST_LOG2)];
    float ref_re[1u << SEP_TEST_LOG2], ref_im[1u << SEP_TEST_LOG2];

    build_twiddles(tw, SEP_TEST_LOG2);
    for (unsigned i = 0; i < n; i++) {
        d[2 * i]     = test_rand();
        d[2 * i + 1] = test_rand();
    }
    for (unsigned k = 0; k < n; k++) {
        double sr = 0.0, si = 0.0;
        for (unsigned i = 0; i < n; i++) {
            double a = -2.0 * SEP_PI * (double)k * (double)i / (double)n;
            sr += d[2 * i] * cos(a) - d[2 * i + 1] * sin(a);
            si += d[2 * i] * sin(a) + d[2 * i + 1] * cos(a);
        }
        ref_re[k] = (float)sr;
        ref_im[k] = (float)si;
    }

    fft_forward(d, SEP_TEST_LOG2, tw);

    double err = 0.0, sig = 0.0;
    for (unsigned k = 0; k < n; k++) {
        double dr = d[2 * k] - ref_re[k], di = d[2 * k + 1] - ref_im[k];
        err += dr * dr + di * di;
        sig += (double)ref_re[k] * ref_re[k] + (double)ref_im[k] * ref_im[k];
    }
    return (float)(10.0 * log10(fmax(err, 1e-30) / fmax(sig, 1e-30)));
}

/* Feeds a signal through the real streaming path and measures the output level
 * against the input level, once the delay has passed.  Both channels are
 * measured: an earlier version only looked at the left one, which would have let
 * a fault in the right channel through unnoticed. */
static float run_tone(const sep_cfg_t *cfg, float freq, bool centre, float *right_db)
{
    static int16_t blk[SEP_TEST_BLOCK * 2];
    const uint32_t rate = 44100;
    const uint32_t skip = SEP_N * 4;                /* delay plus settling */
    const uint32_t meas = rate / 4;

    sep_cfg_t old;
    sep_get(&old);
    sep_set(cfg);
    /* A switch from off clears the state; force it either way. */
    pick_up_settings();
    clear_state();

    double w = 2.0 * SEP_PI * (double)freq / (double)rate;
    double phase = 0.0;
    double e_in = 0.0, e_out = 0.0, e_out_r = 0.0;
    uint32_t done = 0;

    while (done < skip + meas) {
        for (int j = 0; j < SEP_TEST_BLOCK; j++) {
            float v = SEP_TEST_AMP * (float)sin(phase);
            phase += w;
            if (phase > 2.0 * SEP_PI) {
                phase -= 2.0 * SEP_PI;
            }
            blk[2 * j]     = to_i16(v);
            blk[2 * j + 1] = centre ? to_i16(v) : to_i16(-v);
            if (done + j >= skip) {
                e_in += (double)v * v;
            }
        }
        sep_process(blk, SEP_TEST_BLOCK);
        for (int j = 0; j < SEP_TEST_BLOCK; j++) {
            if (done + j >= skip) {
                e_out   += (double)blk[2 * j]     * blk[2 * j];
                e_out_r += (double)blk[2 * j + 1] * blk[2 * j + 1];
            }
        }
        done += SEP_TEST_BLOCK;
        vTaskDelay(1);
    }

    if (right_db) {
        *right_db = (float)(10.0 * log10(fmax(e_out_r, 1e-12) / fmax(e_in, 1e-12)));
    }
    sep_set(&old);
    pick_up_settings();
    clear_state();
    return (float)(10.0 * log10(fmax(e_out, 1e-12) / fmax(e_in, 1e-12)));
}

void sep_self_test(void)
{
    if (audio_is_playing()) {
        printf("LOG SEP TEST refused: pause playback first\n");
        return;
    }

    int pass = 0, total = 0;

    float fft_err = fft_vs_dft_db();
    bool ok = fft_err < -100.0f;
    printf("SEPTEST fft_vs_dft %+.1f dB  %s\n", fft_err, ok ? "ok" : "FAIL");
    pass += ok; total++;

    /* With the decision disabled the chain must give the input straight back. */
    sep_cfg_t pass_through = { .mode = EQ_KARAOKE_CUT_VOCAL, .mix = 0.0f,
                               .low_hz = 200, .high_hz = 6000,
                               .power = SEP_CUT_POWER, .floor = SEP_CUT_FLOOR,
                               .makeup_db = 0.0f };
    float rt_r = 0.0f;
    float rt = run_tone(&pass_through, 1000.0f, true, &rt_r);
    ok = fabsf(rt) < 0.2f && fabsf(rt_r) < 0.2f;
    printf("SEPTEST round_trip left %+.2f dB  right %+.2f dB (want 0.00)  %s\n",
           rt, rt_r, ok ? "ok" : "FAIL");
    pass += ok; total++;

    const struct { const char *name; uint8_t mode; uint8_t power; float floor; } MODES[] = {
        { "CUT",   EQ_KARAOKE_CUT_VOCAL,  SEP_CUT_POWER,   SEP_CUT_FLOOR   },
        { "VOICE", EQ_KARAOKE_ONLY_VOCAL, SEP_VOICE_POWER, SEP_VOICE_FLOOR },
    };
    /* Chosen clear of the band edges: the gate fades over half an octave either
       side, so 7 kHz would be half in and half out and prove nothing. */
    const uint16_t FREQS[] = { 100, 500, 1000, 3000, 12000 };

    for (size_t m = 0; m < sizeof(MODES) / sizeof(MODES[0]); m++) {
        sep_cfg_t cfg = { .mode = MODES[m].mode, .mix = 1.0f,
                          .low_hz = 200, .high_hz = 6000,
                          .power = MODES[m].power, .floor = MODES[m].floor,
                          .makeup_db = 0.0f };
        for (size_t f = 0; f < sizeof(FREQS) / sizeof(FREQS[0]); f++) {
            float centre_r = 0.0f, side_r = 0.0f;
            float centre = run_tone(&cfg, (float)FREQS[f], true, &centre_r);
            float side   = run_tone(&cfg, (float)FREQS[f], false, &side_r);
            /* In band, a centred tone must go down a lot for the cut and stay for
               vocal-only; a side tone is the other way round. */
            bool in_band = (FREQS[f] >= 200 && FREQS[f] <= 6000);
            bool c_ok, s_ok;
            if (MODES[m].mode == EQ_KARAOKE_CUT_VOCAL) {
                c_ok = in_band ? (centre < -20.0f) : (centre > -3.0f);
                s_ok = side > -0.5f;
            } else {
                c_ok = in_band ? (centre > -3.0f) : (centre < -10.0f);
                s_ok = side < -20.0f;
            }
            /* A centred tone is identical in both channels, so both channels
               have to come out identical too.  Without this check a fault that
               only affected one speaker would pass the whole suite. */
            bool bal_ok = fabsf(centre - centre_r) < 0.2f && fabsf(side - side_r) < 0.2f;
            printf("SEPTEST %-5s %5u Hz  centre %+7.2f dB %s   side %+7.2f dB %s   "
                   "L-R centre %+.2f dB side %+.2f dB %s\n",
                   MODES[m].name, (unsigned)FREQS[f], centre, c_ok ? "ok" : "FAIL",
                   side, s_ok ? "ok" : "FAIL", centre - centre_r, side - side_r,
                   bal_ok ? "ok" : "FAIL");
            pass += (c_ok ? 1 : 0) + (s_ok ? 1 : 0) + (bal_ok ? 1 : 0);
            total += 3;
        }
    }

    sep_print_stat(false);
    printf("SEPTEST RESULT %s %d/%d\n", pass == total ? "PASS" : "FAIL", pass, total);
}
