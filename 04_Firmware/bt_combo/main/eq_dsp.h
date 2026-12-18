/*
 * eq_dsp.h -- the filter maths behind the tone controls, and nothing else.
 *
 * No ESP-IDF, no FreeRTOS, no globals: every function takes its state
 * explicitly.  That is what lets tools/eq_design_check.py mirror it on a PC,
 * and what lets EQ TEST run the production sample loop on a scratch state
 * without touching live playback.
 *
 * Filters: RBJ Audio-EQ-Cookbook biquads, run as transposed direct form II in
 * float32 on int16-scale samples.
 *
 * Loudness: a boost is a real boost.  There is no fixed cut ahead of the
 * filters -- that made every boost sound like the whole track getting quieter.
 * A stereo-linked peak limiter after the filters turns the gain down only on
 * frames that would pass full scale, then lets it recover.
 *
 * Change a constant here, change it in the Python check too, and run it again.
 */

#ifndef EQ_DSP_H
#define EQ_DSP_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Seven bands an octave apart, the spacing a graphic equaliser normally uses.
 * The reference product the mentor pointed at (K4) exposes the same seven, and
 * octave spacing is what makes a row of sliders read as a frequency curve. */
typedef enum {
    EQ_BAND_100 = 0,
    EQ_BAND_200,
    EQ_BAND_400,
    EQ_BAND_800,
    EQ_BAND_1K6,
    EQ_BAND_3K2,
    EQ_BAND_6K4,
    EQ_BAND_COUNT
} eq_band_t;

/* Karaoke.  A singer sits in the middle of the stereo image, so the sum of the
 * two channels holds the voice at full level while anything panned to a side
 * partly cancels in it.  Subtracting that sum removes the voice -- and with it
 * the bass and the kick drum, which are also centred, and the stereo image.
 *
 * So the centre is split instead: a low pass keeps everything under the voice
 * band, a high pass keeps everything over it, and what is left -- centre minus
 * those two -- is the voice.  Removing only that leaves the bass, the cymbals
 * and the sides alone.  The voice is worked out by subtracting the kept parts
 * rather than by band-passing the centre directly, because a band pass shifts
 * the phase of what it passes, and subtracting a phase-shifted copy cancels
 * properly only near one frequency: measured -35 dB at 1 kHz but only -2 dB at
 * 3 kHz.  Done this way the cancellation holds across the whole band.
 *
 * The reverse, keeping only that voice estimate, gives a rough vocal-only
 * track: what is left is the voice plus every other centred instrument, so it
 * is audibly worse than the cut.  Neither needs a buffer: both work sample by
 * sample, so they add no delay at all. */
typedef enum {
    EQ_KARAOKE_OFF = 0,
    EQ_KARAOKE_CUT_VOCAL,    /* music, voice removed */
    EQ_KARAOKE_ONLY_VOCAL,   /* voice, most of the music removed */
    EQ_KARAOKE_COUNT
} eq_karaoke_t;

/* Centre frequencies, in the order of eq_band_t.  The lowest is a low shelf and
 * the highest a high shelf, so the ends of the row still reach the bass and the
 * air above the last centre; the five in between are peaking filters. */
#define EQ_BAND_FREQS   { 100.0, 200.0, 400.0, 800.0, 1600.0, 3200.0, 6400.0 }
#define EQ_SHELF_SLOPE           1.0    /* S = 1: steepest shelf with no overshoot */
#define EQ_PEAK_Q               1.41    /* one octave wide, matching the spacing */
#define EQ_GRID_POINTS            48    /* log points, 20 Hz .. 20 kHz, for the peak search */

/* Limiter.  Attack is instant, so no sample ever passes the ceiling; release
 * brings the gain back with this time constant.  No lookahead, so the limiter
 * adds no delay.  At ordinary volume it never acts at all. */
#define EQ_LIMIT_CEILING      32000.0f  /* about -0.2 dBFS */
#define EQ_LIMIT_RELEASE_MS     200.0

/* Where the voice band starts and ends.  Centre content below EQ_KAR_LOW_HZ
 * (bass, kick) and above EQ_KAR_HIGH_HZ (cymbals, air) survives the cut. */
#define EQ_KAR_LOW_HZ           150.0
#define EQ_KAR_HIGH_HZ         8000.0
/* Vocal-only starts higher: the centre also holds the kick and the bass line,
 * and at 150 Hz those came through hard enough to overload a small speaker. */
#define EQ_KAR_VOICE_LOW_HZ     250.0
#define EQ_KAR_VOICE_HIGH_HZ   8000.0
#define EQ_KAR_EDGE_MIN_HZ       40.0   /* the band edges are tunable at runtime */
#define EQ_KAR_EDGE_MAX_HZ    16000.0
#define EQ_KAR_PASS_Q           0.707   /* Butterworth: flat in each kept part */
/* Each of the two filters runs twice.  A gentle slope leaves part of the voice
 * inside the kept parts, so it survives the cut: with one stage each the cut
 * reached only -9 dB at 3 kHz, with two it reaches -38 dB. */
#define EQ_KAR_STAGES              2

/* What the karaoke stage should do.  The band edges are part of it because the
 * right ones are a matter of taste and of the material: they are tuned by ear
 * over the serial port, and each mode keeps its own pair. */
typedef struct {
    uint8_t  mode;                      /* eq_karaoke_t */
    float    mix;                       /* 0..1 */
    uint16_t low_hz, high_hz;           /* the voice band */
} eq_karaoke_cfg_t;

typedef struct {
    float b0, b1, b2, a1, a2;           /* normalised so a0 = 1 */
} eq_biquad_t;

typedef struct {
    eq_biquad_t band[EQ_BAND_COUNT];
    eq_biquad_t kar_lo, kar_hi;         /* the parts of the centre that are kept */
    uint8_t     karaoke;                /* eq_karaoke_t */
    float       kar_mix;                /* 0..1, how much of the centre is acted on */
    uint16_t    kar_low_hz, kar_high_hz;/* the band actually used, after clamping */
    float       peak_db;                /* highest point of the combined response, >= 0 */
    float       release_coef;           /* limiter recovery per frame */
    bool        flat;                   /* nothing to do at all: a pass-through */
} eq_design_t;

typedef struct {
    float z1, z2;
} eq_tdf2_t;

typedef struct {
    eq_tdf2_t ch[2][EQ_BAND_COUNT];     /* [channel][band] */
    eq_tdf2_t kar[2 * EQ_KAR_STAGES];   /* centre path: low pass stages, then high */
    float     limiter_gain;             /* 1.0 = no reduction */
} eq_state_t;

typedef struct {
    uint32_t limited_frames;            /* frames the limiter turned down by 0.01 dB or more */
    uint32_t clipped;                   /* samples still clamped to int16 -- should stay 0 */
    float    min_gain;                  /* deepest limiter gain seen, 1.0 if none */
} eq_dsp_report_t;

/* Builds the three filters for one setting at one sample rate.  Takes a few
 * milliseconds: call it when a setting changes, never from the sample loop. */
void        eq_dsp_design(eq_design_t *out, const int8_t gains_db[EQ_BAND_COUNT],
                          const eq_karaoke_cfg_t *karaoke, uint32_t sample_rate);

/* Combined response of the three filters at one frequency. */
float       eq_dsp_response_db(const eq_design_t *design, float freq_hz, uint32_t sample_rate);

/* What the karaoke stage does to a sound sitting exactly in the middle, at one
 * frequency, in dB.  Sides are untouched by the cut (0 dB) and silenced by
 * vocal-only, so they need no function.  Mirrored by tools/eq_design_check.py
 * and checked against real samples by KAR TEST on the board. */
float       eq_dsp_karaoke_centre_db(const eq_design_t *design, float freq_hz,
                                     uint32_t sample_rate);

const char *eq_karaoke_name(eq_karaoke_t mode);   /* "OFF", "CUT", "VOICE" */

/* Clears the filter memory and releases the limiter. */
void        eq_dsp_reset(eq_state_t *state);

/* Filters interleaved 16-bit stereo in place, multiplies by gain (the volume),
 * limits, rounds and clamps to int16.  report may be NULL. */
void        eq_dsp_process(eq_state_t *state, const eq_design_t *design,
                           int16_t *pcm, size_t frames, float gain,
                           eq_dsp_report_t *report);

const char *eq_band_name(eq_band_t band);   /* "bass", "mid", "treble" */

#ifdef __cplusplus
}
#endif

#endif /* EQ_DSP_H */
