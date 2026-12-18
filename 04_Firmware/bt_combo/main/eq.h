/*
 * eq.h -- tone controls for the amplifier: bass, mid and treble.
 *
 * Split in two on purpose.  eq_dsp.c is plain C with no ESP-IDF in it, so the
 * filter maths can be checked on a PC; this module is the firmware side: the
 * settings, the presets, saving to NVS, handing new coefficients to the audio
 * task, and the serial commands.
 *
 * Thread model
 *   setters      any task (button task, console task)
 *   eq_process   the I2S writer task only
 * A setter builds a complete coefficient set outside any lock and publishes it
 * in one short critical section.  The writer picks it up at the start of its
 * next chunk, so a chunk is never filtered with half-old, half-new coefficients.
 *
 * Loudness
 *   A boost is a real boost: bass +6 makes the bass 6 dB louder.  A peak
 *   limiter after the filters keeps a loud track from clipping by turning the
 *   gain down only on the moments that would pass full scale, recovering over
 *   ~200 ms; at ordinary volume it never acts.  A real boost does make the
 *   amplifier draw more current at high volume -- keep that in mind on battery.
 *
 * Karaoke
 *   The same module carries the vocal cut, because it runs in the same pass over
 *   the samples and shares the limiter.  See eq_dsp.h for what it does and why
 *   the two directions are not equally good.  It needs no buffer, so it adds no
 *   delay; switching it on is what makes an otherwise flat setting non-flat.
 */

#ifndef EQ_H
#define EQ_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_err.h"
#include "eq_dsp.h"

#ifdef __cplusplus
extern "C" {
#endif

#define EQ_GAIN_MIN_DB   (-12)
#define EQ_GAIN_MAX_DB   (12)
#define EQ_GAIN_STEP_DB  (1)        /* one slider step, and one button press */

/* Presets named after the kind of music rather than after what they do to the
 * filters, so someone can pick one without reading a frequency chart. */
typedef enum {
    EQ_PRESET_FLAT = 0,
    EQ_PRESET_POP,
    EQ_PRESET_ROCK,
    EQ_PRESET_JAZZ,
    EQ_PRESET_ACOUSTIC,
    EQ_PRESET_VOCAL,
    EQ_PRESET_BASS,
    EQ_PRESET_CUSTOM,               /* any setting that is not one of the above */
    EQ_PRESET_COUNT
} eq_preset_t;

/* Two ways to do the same job, kept side by side because they are not strictly
 * better and worse: FAST costs 3% of a core and adds no delay at all, HQ costs
 * 15% and 23 ms but leaves the backing music far more intact.  Measured numbers
 * are in sep_stft.h and in the test logs. */
typedef enum {
    EQ_KAR_METHOD_FAST = 0,         /* filters in the time domain, eq_dsp.c */
    EQ_KAR_METHOD_HQ,               /* per-frequency decisions, sep_stft.c */
    EQ_KAR_METHOD_COUNT
} eq_kar_method_t;

typedef struct {
    bool    enabled;
    int8_t  gain_db[EQ_BAND_COUNT];
    uint8_t preset;                 /* eq_preset_t, always derived from gain_db */
    uint8_t karaoke;                /* eq_karaoke_t */
    uint8_t kar_mix_pct;            /* 0..100: how strongly the centre is acted on */
    uint8_t kar_method;             /* eq_kar_method_t */
    /* HQ only, per mode (index = mode - 1): how sharp the "is this band centred"
     * decision is, where it starts counting, and the level put back afterwards. */
    uint8_t kar_power[EQ_KARAOKE_COUNT - 1];
    uint8_t kar_floor_pct[EQ_KARAOKE_COUNT - 1];
    int8_t  kar_makeup_db[EQ_KARAOKE_COUNT - 1];
    /* How much the "middle much louder than the sides" test counts, 0..100. */
    uint8_t kar_dom_pct[EQ_KARAOKE_COUNT - 1];
    /* The voice band, per mode (index = mode - 1, so CUT then VOICE).  Each mode
     * wants a different one: the cut sounds thin if it reaches too wide, while
     * vocal-only needs to start above the kick. */
    uint16_t kar_low_hz[EQ_KARAOKE_COUNT - 1];
    uint16_t kar_high_hz[EQ_KARAOKE_COUNT - 1];
} eq_settings_t;

/* Loads the saved settings from NVS and builds the first coefficient set.
 * Call after nvs_flash_init() and before the I2S writer task starts. */
esp_err_t eq_init(uint32_t sample_rate);

/* --- settings (any task) --------------------------------------------- */

void        eq_get(eq_settings_t *out);
void        eq_set_enabled(bool on);
void        eq_set_band(eq_band_t band, int gain_db);       /* clamped to the range */
void        eq_nudge_band(eq_band_t band, int delta_db);
void        eq_apply_preset(eq_preset_t preset);            /* CUSTOM is ignored */
void        eq_cycle_preset(int direction);                 /* +1 / -1 through the fixed presets */
float       eq_peak_db(void);                               /* highest boost in the response, >= 0 */
const char *eq_preset_name(eq_preset_t preset);

/* --- karaoke (any task) ----------------------------------------------- */

void        eq_set_karaoke(eq_karaoke_t mode);
void        eq_cycle_karaoke(int direction);                /* OFF -> CUT -> VOICE -> OFF */
void        eq_set_kar_mix(int percent);                    /* clamped to 0..100 */

/* Retunes the voice band of the mode that is switched on now.  Ignored while
 * karaoke is off, because there would be no mode to attach the band to. */
void        eq_set_kar_band(int low_hz, int high_hz);

/* HQ tuning, all for the mode that is switched on now. */
void        eq_set_kar_method(eq_kar_method_t method);
void        eq_set_kar_power(int power);        /* 1..8, sharpness of the decision */
void        eq_set_kar_floor(int percent);      /* 0..90 */
void        eq_set_kar_makeup(int db);          /* -6..12 */
void        eq_set_kar_dom(int percent);        /* 0..100 */
const char *eq_kar_method_name(eq_kar_method_t method);

/* Settings changed since they were last loaded or saved. */
bool        eq_dirty(void);

/* Writes to flash.  A flash write pauses code running from flash on both
 * cores, so call this on a deliberate action (closing the menu, EQ SAVE),
 * never on every button press. */
esp_err_t   eq_save(void);

/* --- audio path (I2S writer task only) ---------------------------------- */

void        eq_set_sample_rate(uint32_t sample_rate);

/* Filters interleaved 16-bit stereo in place and applies the volume (0..127).
 * With the EQ off or flat this is exactly the volume scaling the firmware had
 * before the EQ existed, at the same cost. */
void        eq_process(int16_t *pcm, size_t frames, int volume);

/* --- diagnostics and serial commands ------------------------------------ */

void        eq_print_state(void);                           /* "EQ on=1 bands=+6,0,... " */
void        eq_print_stat(bool reset);                      /* CPU cost per chunk */
void        eq_self_test(void);                             /* runs the real filter code on test tones */

/* Measures the response of the current setting at `points` log-spaced
 * frequencies from 20 Hz to 20 kHz and prints one line per point, so the curve
 * the listener is hearing can be read off the serial port and plotted.
 * 0 picks the built-in point count. */
void        eq_sweep(int points);

/* Measures the karaoke stage on synthesised centre-panned and side-panned tones
 * and compares each with what the coefficients promise. */
void        eq_karaoke_self_test(void);

/* Handles a console line starting with "EQ" or "KAR".  False for anything else. */
bool        eq_handle_command(const char *line);

#ifdef __cplusplus
}
#endif

#endif /* EQ_H */
