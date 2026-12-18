/*
 * sep_stft.h -- karaoke by frequency, the high quality path.
 *
 * Why this exists next to the karaoke stage in eq_dsp.c: that one decides once,
 * for the whole track, which frequencies the voice lives in, and subtracts the
 * centre of the stereo image across all of them.  Measured on a mix whose parts
 * are known, it takes the voice down 14.8 dB but also costs the panned guitar
 * 8.3 dB -- which is exactly what the first listening test said: "the singer is
 * still there and the music went flat".
 *
 * This module instead cuts the signal into 513 frequency bands every 11.6 ms and
 * asks of each band separately: is what is playing here sitting in the middle of
 * the stereo image right now?  Only bands that are act as the voice and only
 * those are removed.  The same mix scored voice down 15.4 dB, worst instrument
 * down 4.4 dB, average instrument down 1.8 dB -- but that was the PC prototype
 * with the settings of the time, before the 26 Oct tuning below, and the
 * prototype script no longer exists, so those figures cannot be re-checked.
 * The current settings are measured by 07_Automation_Scripts/sep_mirror.py,
 * which reproduces this file's SEPTEST results to the hundredth of a dB, run on
 * a mix with known parts by vocal_cut_figs.py: voice down 5.9 dB, panned guitar
 * and keys down 1.0 and 1.5 dB (the pre-tuning settings give 12.6 / 3.2 / 3.5).
 * The voice floor is set by its reverb tail, which is decorrelated between the
 * channels and so is not centre-panned; no separation by position removes it.
 *
 * Costs: 11.6 ms of delay once it is running, roughly 15% of one core, and
 * 30 KB of RAM.  The delay is one hop, not one window: a frame's first hop of
 * output is final as soon as the next frame has overlapped onto it, so the
 * newest sample that can be emitted is 512 samples old.  The full window does
 * have to fill before anything comes out at all, which is 23.2 ms, but that is
 * once at the start of a track, not per sample.  The mentor allowed up to 1-2 s
 * of buffering for effects, so both numbers are well inside budget.
 *
 * Parameters were chosen by tools/../scratchpad/sep_prototype.py on a synthetic
 * mix with known stems; sep_self_test() re-checks the maths on the board.
 */

#ifndef SEP_STFT_H
#define SEP_STFT_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"
#include "eq_dsp.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Window 1024, hop 512.  1024 was measured against 2048 and 4096 on the PC:
 * the difference in separation was 1.3 dB, while 2048 would have cost twice the
 * RAM on a chip that also runs two Bluetooth stacks. */
#define SEP_LOG2_N        10
#define SEP_N             (1u << SEP_LOG2_N)
/* Half-window hop.  A quarter-window hop was measured first and cost 66% of a
 * core, which is more than this chip can spare next to two Bluetooth stacks;
 * half costs 17% for the same frequency resolution.  The window is the square
 * root of a Hann window so that applying it on the way in and again on the way
 * out adds up to exactly one -- with a plain Hann window at this hop the sum
 * ripples and the output would be amplitude modulated. */
#define SEP_HOP           (SEP_N / 2)

#define SEP_POWER_MAX     8                 /* mask sharpness, integer exponent */

/* The cut used to take a gentle, unselective decision so it would catch the
 * whole voice.  Listening on 26 Oct 2026 with both speakers finally working,
 * the verdict was that the voice went but the backing lost its grip: a snare or
 * a bass recorded down the middle is just as centred as the singer, so it was
 * being removed too.  Four settings were compared by ear on the board and this
 * one was kept.  What actually fixed it was the centre-versus-sides test, which
 * had been switched off in this mode all along even though vocal-only has used
 * it at full strength from the start.
 *
 * The floor is a threshold on the way in, not a limit on the way out: a bin has
 * to read more than 20 % centred before the stage touches it at all, while a
 * dead-centre bin still maps to a full cut.  So raising it leaves the -70 dB
 * that KAR TEST measures on a centred tone exactly where it was. */
#define SEP_CUT_POWER     4
#define SEP_CUT_FLOOR     0.20f
#define SEP_CUT_MAKEUP_DB 3.0f              /* removing the centre costs level */
#define SEP_CUT_DOM_PCT   60
/* Stricter than the cut, and stricter again once the centre-versus-sides test
 * joined in: on the PC mix this took the panned guitar from -18.6 dB to
 * -29.3 dB while the voice only went from -2.3 dB to -5.4 dB. */
#define SEP_VOICE_POWER   8
#define SEP_VOICE_FLOOR   0.70f
#define SEP_VOICE_MAKEUP_DB 0.0f
#define SEP_VOICE_DOM_PCT 100

typedef struct {
    uint8_t  mode;          /* eq_karaoke_t; OFF means pass through */
    float    mix;           /* 0..1, how much of the decision to act on */
    uint16_t low_hz;        /* the band the voice is looked for in */
    uint16_t high_hz;
    uint8_t  power;         /* 1..SEP_POWER_MAX, how sharp the decision is */
    float    floor;         /* 0..0.9, below this a band counts as not centred */
    /* 0..1: how much a second, stricter question counts -- not just "do the two
     * channels agree here" but "is there far more energy in the middle than at
     * the sides".  Vocal-only needs it, because an instrument panned only a
     * little still agrees between channels; the vocal cut is left at 0, where
     * this term has no effect at all. */
    float    dom;
    float    makeup_db;     /* applied after separation, before the limiter */
} sep_cfg_t;

/* Allocates nothing: every buffer is static.  Safe to call before the audio
 * task starts; sample_rate only affects which bins the band covers. */
esp_err_t sep_init(uint32_t sample_rate);

void      sep_set(const sep_cfg_t *cfg);
void      sep_get(sep_cfg_t *out);
void      sep_set_rate(uint32_t sample_rate);

/* True when sep_process() is doing anything at all. */
bool      sep_active(void);

/* Frames of delay the separation adds, 0 when it is off. */
uint32_t  sep_delay_frames(void);

/* Interleaved 16-bit stereo, in place.  Hands back the separated signal delayed
 * by sep_delay_frames(); while off it does not touch the samples at all.  I2S
 * writer task only. */
void      sep_process(int16_t *pcm, size_t frames);

void      sep_print_stat(bool reset);

/* Checks the FFT against a direct transform, checks that the chain returns the
 * input unchanged when the decision is disabled, and measures what a centred
 * and a side-panned tone come out as.  Refuses while playing. */
void      sep_self_test(void);

#ifdef __cplusplus
}
#endif

#endif /* SEP_STFT_H */
