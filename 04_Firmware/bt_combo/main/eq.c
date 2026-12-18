/* eq.c -- see eq.h for the thread model and how boosts are kept from clipping. */

#include "eq.h"

#include <inttypes.h>
#include <math.h>
#include <stddef.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "nvs.h"

#include "audio.h"
#include "sep_stft.h"

#define TAG                "eq"
#define EQ_NVS_NAMESPACE   "eq"
#define EQ_NVS_KEY         "cfg"
#define EQ_NVS_VERSION     6       /* 6 widened the EQ from three bands to seven */

/* Self-test.  Tones at a quarter of full scale stay under the limiter's
 * ceiling for every preset, so it stays out of the measurement; the window
 * is a whole number of cycles so RMS is exact. */
#define SELFTEST_RATE      44100
#define SELFTEST_AMP       8192.0f
#define SELFTEST_WARMUP    2048
#define SELFTEST_MIN_LEN   4096
#define SELFTEST_BLOCK     256          /* frames per call, as the I2S writer uses */
#define SELFTEST_TOL_DB    0.15f

/* EQ SWEEP: the response plot.  31 points is six per octave over the audible
 * range, enough for the shape of a shelf to be unmistakable, and takes about
 * 20 s on the board. */
#define SWEEP_POINTS       31
#define SWEEP_POINTS_MAX   121
#define SWEEP_LOW_HZ       20.0f
#define SWEEP_HIGH_HZ      20000.0f
/* Half the level EQ TEST uses, which buys 6 dB more headroom.  It matters here
 * and not there: EQ TEST only visits the band centres of the presets, whose
 * largest boost is +8.02 dB, while the sweep is run with sliders anywhere,
 * including +12 dB on every band.  At 8192 a +12 dB boost reaches 32613, past
 * the 32000 limiter ceiling, so the limiter would take back 0.16 dB and the
 * sweep would report it as a filter error -- which it is not.  At 4096 the
 * worst case is 16306, so the limiter never acts and what comes out is the
 * filter alone.  The limiter has its own test. */
#define SWEEP_AMP          4096.0f
#define EQ_TWO_PI          6.2831853f

static const uint16_t SELFTEST_FREQS[] = { 60, 100, 200, 400, 800, 1600, 3200, 6400, 12000 };

/* Karaoke test tones.  Lower amplitude than the EQ test: the cut subtracts one
 * signal from another, which can momentarily add up to twice the input. */
#define KARTEST_AMP        6000.0f
static const uint16_t KARTEST_FREQS[] = { 60, 200, 500, 1000, 3000, 8000, 12000 };

/* Gain per band in dB, in the order 100 200 400 800 1.6k 3.2k 6.4k Hz.
 * Kept inside +-8 dB so the limiter has room to work at full volume. */
static const int8_t PRESET_GAINS[EQ_PRESET_CUSTOM][EQ_BAND_COUNT] = {
    /*                      100  200  400  800  1k6  3k2  6k4 */
    [EQ_PRESET_FLAT]     = {   0,   0,   0,   0,   0,   0,   0 },
    [EQ_PRESET_POP]      = {   2,   1,   0,  -1,   1,   2,   2 },
    [EQ_PRESET_ROCK]     = {   4,   3,  -1,  -2,   1,   3,   4 },
    [EQ_PRESET_JAZZ]     = {   2,   1,   0,   1,   2,   1,   0 },
    [EQ_PRESET_ACOUSTIC] = {   2,   1,   0,   1,   2,   2,   1 },
    [EQ_PRESET_VOCAL]    = {  -3,  -2,   1,   3,   3,   1,   0 },
    [EQ_PRESET_BASS]     = {   8,   6,   3,   0,   0,   0,   0 },
};

static const char *const PRESET_NAMES[EQ_PRESET_COUNT] = {
    "FLAT", "POP", "ROCK", "JAZZ", "ACOUSTIC", "VOCAL", "BASS", "CUSTOM",
};

/* What goes to flash.  The preset is not stored: it is derived from the gains,
 * so it can never disagree with them after a load. */
typedef struct __attribute__((packed)) {
    uint8_t version;
    uint8_t enabled;
    int8_t  gain_db[EQ_BAND_COUNT];
    uint8_t  karaoke;
    uint8_t  kar_mix_pct;
    uint16_t kar_low_hz[EQ_KARAOKE_COUNT - 1];
    uint16_t kar_high_hz[EQ_KARAOKE_COUNT - 1];
    uint8_t  kar_method;
    uint8_t  kar_power[EQ_KARAOKE_COUNT - 1];
    uint8_t  kar_floor_pct[EQ_KARAOKE_COUNT - 1];
    int8_t   kar_makeup_db[EQ_KARAOKE_COUNT - 1];
    uint8_t  kar_dom_pct[EQ_KARAOKE_COUNT - 1];
} eq_nvs_blob_t;

/* --- shared state, guarded by s_mux --------------------------------------- */
static portMUX_TYPE      s_mux            = portMUX_INITIALIZER_UNLOCKED;
static eq_settings_t     s_settings       = {
    .enabled = true, .preset = EQ_PRESET_FLAT,
    .karaoke = EQ_KARAOKE_OFF, .kar_mix_pct = 100,
    .kar_method = EQ_KAR_METHOD_HQ,
    /* The band the PC sweep liked, per mode: CUT then VOICE.  The cut was
       narrowed by ear on 26 Oct 2026 so that the bass under 250 Hz and the
       cymbals over 5 kHz are left alone entirely -- those were the parts of the
       backing that had been losing their weight. */
    .kar_low_hz  = { 250,  200  },
    .kar_high_hz = { 5000, 6000 },
    .kar_power     = { SEP_CUT_POWER, SEP_VOICE_POWER },
    .kar_floor_pct = { (uint8_t)(SEP_CUT_FLOOR * 100.0f), (uint8_t)(SEP_VOICE_FLOOR * 100.0f) },
    .kar_makeup_db = { (int8_t)SEP_CUT_MAKEUP_DB, (int8_t)SEP_VOICE_MAKEUP_DB },
    .kar_dom_pct   = { SEP_CUT_DOM_PCT, SEP_VOICE_DOM_PCT },
};
static uint32_t          s_settings_gen   = 1;
static uint32_t          s_rate           = 44100;
static bool              s_dirty          = false;
static eq_design_t       s_pending;
static volatile uint32_t s_publish_seq    = 0;

/* --- I2S writer task only ------------------------------------------------- */
static eq_design_t       s_active;
static uint32_t          s_active_seq     = 0;
static eq_state_t        s_state;
static bool              s_bypassed       = true;

/* --- statistics: written by the writer, read by the console.  The races are
       harmless here: a torn read shows a slightly wrong diagnostic number. --- */
static uint64_t          s_stat_chunks, s_stat_frames, s_stat_us_sum;
static uint32_t          s_stat_us_max, s_stat_clipped;
static uint64_t          s_stat_limited;
static float             s_stat_min_gain = 1.0f;

/* ------------------------------------------------------------------------ */

/* "+2,+1,0,-1,+1,+2,+2" -- หนึ่งบรรทัดที่อ่านเป็นรูปร่างของเส้นโค้งได้ */
static void bands_to_text(const int8_t gains[EQ_BAND_COUNT], char *out, size_t len)
{
    size_t at = 0;
    for (int b = 0; b < EQ_BAND_COUNT && at + 6 < len; b++) {
        at += (size_t)snprintf(out + at, len - at, "%s%+d", b ? "," : "", gains[b]);
    }
    out[at < len ? at : len - 1] = '\0';
}

static int clamp_gain(int db)
{
    if (db < EQ_GAIN_MIN_DB) return EQ_GAIN_MIN_DB;
    if (db > EQ_GAIN_MAX_DB) return EQ_GAIN_MAX_DB;
    return db;
}

/* One press moves a band along the EQ_GAIN_STEP_DB grid.  A value off the grid
 * (typed as "EQ BASS 5", or saved by an older firmware) goes to the next grid
 * point in the direction pressed, so the menu is back in step after one press
 * instead of walking 5 -> 8 -> 11 -> 12. */
static int nudge_on_grid(int db, int delta)
{
    int step  = EQ_GAIN_STEP_DB;
    int below = (db >= 0) ? (db / step) * step : -(((-db) + step - 1) / step) * step;
    if (delta == 0 || below == db) {
        return db + delta;
    }
    return (delta > 0) ? below + step : below;
}

static eq_preset_t match_preset(const int8_t gains[EQ_BAND_COUNT])
{
    for (int p = 0; p < EQ_PRESET_CUSTOM; p++) {
        if (memcmp(gains, PRESET_GAINS[p], EQ_BAND_COUNT) == 0) {
            return (eq_preset_t)p;
        }
    }
    return EQ_PRESET_CUSTOM;
}

/* The trig in eq_dsp_design takes milliseconds, far too long for a critical
 * section, so the design is built from a snapshot and published only if nobody
 * changed the settings meanwhile.  If they did, their own call is on its way
 * with the newer design, so dropping this one loses nothing. */
static void rebuild_and_publish(void)
{
    eq_settings_t snap;
    uint32_t      gen, rate;

    portENTER_CRITICAL(&s_mux);
    snap = s_settings;
    gen  = s_settings_gen;
    rate = s_rate;
    portEXIT_CRITICAL(&s_mux);

    /* "EQ off" is designed in as three flat bands rather than kept as a separate
       flag, so a flat design is the one and only thing the writer has to test to
       know it can take the untouched path -- and karaoke still works with the
       tone controls switched off. */
    /* Exactly one of the two karaoke paths is armed; the other is told to do
       nothing, so a mode change can never leave both of them processing. */
    const int8_t zero[EQ_BAND_COUNT] = { 0 };
    eq_design_t  d;
    eq_karaoke_cfg_t kar = { .mode = EQ_KARAOKE_OFF, .mix = (float)snap.kar_mix_pct / 100.0f };
    sep_cfg_t        sep = { .mode = EQ_KARAOKE_OFF, .mix = (float)snap.kar_mix_pct / 100.0f,
                            .power = SEP_CUT_POWER, .floor = SEP_CUT_FLOOR };

    if (snap.karaoke != EQ_KARAOKE_OFF) {
        int i = snap.karaoke - 1;
        if (snap.kar_method == EQ_KAR_METHOD_HQ) {
            sep.mode      = snap.karaoke;
            sep.low_hz    = snap.kar_low_hz[i];
            sep.high_hz   = snap.kar_high_hz[i];
            sep.power     = snap.kar_power[i];
            sep.floor     = (float)snap.kar_floor_pct[i] / 100.0f;
            sep.makeup_db = (float)snap.kar_makeup_db[i];
            sep.dom       = (float)snap.kar_dom_pct[i] / 100.0f;
        } else {
            kar.mode    = snap.karaoke;
            kar.low_hz  = snap.kar_low_hz[i];
            kar.high_hz = snap.kar_high_hz[i];
        }
    }

    eq_dsp_design(&d, snap.enabled ? snap.gain_db : zero, &kar, rate);
    sep_set(&sep);

    portENTER_CRITICAL(&s_mux);
    if (gen == s_settings_gen) {
        s_pending = d;
        s_publish_seq++;
    }
    portEXIT_CRITICAL(&s_mux);
}

/* ------------------------------------------------------------------------ */
/*                                settings                                  */
/* ------------------------------------------------------------------------ */

void eq_get(eq_settings_t *out)
{
    portENTER_CRITICAL(&s_mux);
    *out = s_settings;
    portEXIT_CRITICAL(&s_mux);
}

void eq_set_enabled(bool on)
{
    bool changed;
    portENTER_CRITICAL(&s_mux);
    changed = (s_settings.enabled != on);
    if (changed) {
        s_settings.enabled = on;
        s_settings_gen++;
        s_dirty = true;
    }
    portEXIT_CRITICAL(&s_mux);
    if (changed) {
        rebuild_and_publish();
    }
}

static void set_band_locked_then_publish(eq_band_t band, int new_db, bool relative)
{
    bool changed = false;
    portENTER_CRITICAL(&s_mux);
    int target = clamp_gain(relative ? nudge_on_grid(s_settings.gain_db[band], new_db) : new_db);
    if (s_settings.gain_db[band] != target) {
        s_settings.gain_db[band] = (int8_t)target;
        s_settings.preset        = match_preset(s_settings.gain_db);
        s_settings_gen++;
        s_dirty = true;
        changed = true;
    }
    portEXIT_CRITICAL(&s_mux);
    if (changed) {
        rebuild_and_publish();
    }
}

void eq_set_band(eq_band_t band, int gain_db)
{
    if ((unsigned)band < EQ_BAND_COUNT) {
        set_band_locked_then_publish(band, gain_db, false);
    }
}

void eq_nudge_band(eq_band_t band, int delta_db)
{
    if ((unsigned)band < EQ_BAND_COUNT) {
        set_band_locked_then_publish(band, delta_db, true);
    }
}

void eq_apply_preset(eq_preset_t preset)
{
    if ((unsigned)preset >= EQ_PRESET_CUSTOM) {
        return;
    }
    bool changed;
    portENTER_CRITICAL(&s_mux);
    changed = memcmp(s_settings.gain_db, PRESET_GAINS[preset], EQ_BAND_COUNT) != 0;
    if (changed) {
        memcpy(s_settings.gain_db, PRESET_GAINS[preset], EQ_BAND_COUNT);
        s_settings_gen++;
        s_dirty = true;
    }
    s_settings.preset = (uint8_t)preset;
    portEXIT_CRITICAL(&s_mux);
    if (changed) {
        rebuild_and_publish();
    }
}

void eq_set_karaoke(eq_karaoke_t mode)
{
    if ((unsigned)mode >= EQ_KARAOKE_COUNT) {
        return;
    }
    bool changed;
    portENTER_CRITICAL(&s_mux);
    changed = (s_settings.karaoke != (uint8_t)mode);
    if (changed) {
        s_settings.karaoke = (uint8_t)mode;
        s_settings_gen++;
        s_dirty = true;
    }
    portEXIT_CRITICAL(&s_mux);
    if (changed) {
        rebuild_and_publish();
    }
}

void eq_cycle_karaoke(int direction)
{
    eq_settings_t s;
    eq_get(&s);
    int n = EQ_KARAOKE_COUNT;
    int next = ((int)s.karaoke + (direction > 0 ? 1 : -1) + n) % n;
    eq_set_karaoke((eq_karaoke_t)next);
}

void eq_set_kar_mix(int percent)
{
    if (percent < 0)   percent = 0;
    if (percent > 100) percent = 100;
    bool changed;
    portENTER_CRITICAL(&s_mux);
    changed = (s_settings.kar_mix_pct != (uint8_t)percent);
    if (changed) {
        s_settings.kar_mix_pct = (uint8_t)percent;
        s_settings_gen++;
        s_dirty = true;
    }
    portEXIT_CRITICAL(&s_mux);
    if (changed) {
        rebuild_and_publish();
    }
}

void eq_set_kar_band(int low_hz, int high_hz)
{
    if (low_hz < (int)EQ_KAR_EDGE_MIN_HZ)  low_hz  = (int)EQ_KAR_EDGE_MIN_HZ;
    if (high_hz > (int)EQ_KAR_EDGE_MAX_HZ) high_hz = (int)EQ_KAR_EDGE_MAX_HZ;
    if (high_hz < low_hz * 3 / 2) {
        high_hz = low_hz * 3 / 2;          /* eq_dsp_design clamps the same way */
    }

    bool changed = false;
    portENTER_CRITICAL(&s_mux);
    if (s_settings.karaoke != EQ_KARAOKE_OFF) {
        int i = s_settings.karaoke - 1;
        changed = (s_settings.kar_low_hz[i] != (uint16_t)low_hz ||
                   s_settings.kar_high_hz[i] != (uint16_t)high_hz);
        if (changed) {
            s_settings.kar_low_hz[i]  = (uint16_t)low_hz;
            s_settings.kar_high_hz[i] = (uint16_t)high_hz;
            s_settings_gen++;
            s_dirty = true;
        }
    }
    portEXIT_CRITICAL(&s_mux);
    if (changed) {
        rebuild_and_publish();
    }
}

/* The HQ knobs all follow the same shape: change one byte of the mode that is
 * switched on, bump the generation, republish. */
static void set_kar_byte(size_t offset, uint8_t value, bool per_mode)
{
    bool changed = false;
    portENTER_CRITICAL(&s_mux);
    uint8_t *base = (uint8_t *)&s_settings + offset;
    uint8_t *slot = per_mode ? base + (s_settings.karaoke ? s_settings.karaoke - 1 : 0) : base;
    if (!per_mode || s_settings.karaoke != EQ_KARAOKE_OFF) {
        changed = (*slot != value);
        if (changed) {
            *slot = value;
            s_settings_gen++;
            s_dirty = true;
        }
    }
    portEXIT_CRITICAL(&s_mux);
    if (changed) {
        rebuild_and_publish();
    }
}

void eq_set_kar_method(eq_kar_method_t method)
{
    if ((unsigned)method < EQ_KAR_METHOD_COUNT) {
        set_kar_byte(offsetof(eq_settings_t, kar_method), (uint8_t)method, false);
    }
}

void eq_set_kar_power(int power)
{
    if (power < 1)               power = 1;
    if (power > SEP_POWER_MAX)   power = SEP_POWER_MAX;
    set_kar_byte(offsetof(eq_settings_t, kar_power), (uint8_t)power, true);
}

void eq_set_kar_floor(int percent)
{
    if (percent < 0)  percent = 0;
    if (percent > 90) percent = 90;
    set_kar_byte(offsetof(eq_settings_t, kar_floor_pct), (uint8_t)percent, true);
}

void eq_set_kar_makeup(int db)
{
    if (db < -6) db = -6;
    if (db > 12) db = 12;
    set_kar_byte(offsetof(eq_settings_t, kar_makeup_db), (uint8_t)(int8_t)db, true);
}

void eq_set_kar_dom(int percent)
{
    if (percent < 0)   percent = 0;
    if (percent > 100) percent = 100;
    set_kar_byte(offsetof(eq_settings_t, kar_dom_pct), (uint8_t)percent, true);
}

const char *eq_kar_method_name(eq_kar_method_t method)
{
    return (method == EQ_KAR_METHOD_HQ) ? "HQ" : "FAST";
}

void eq_cycle_preset(int direction)
{
    eq_settings_t s;
    eq_get(&s);
    int n = EQ_PRESET_CUSTOM;
    int next;
    if (s.preset >= EQ_PRESET_CUSTOM) {
        /* From a hand-made setting, "next" starts at the first preset and
           "previous" at the last, rather than jumping somewhere arbitrary. */
        next = (direction > 0) ? 0 : n - 1;
    } else {
        next = ((int)s.preset + (direction > 0 ? 1 : -1) + n) % n;
    }
    eq_apply_preset((eq_preset_t)next);
}

float eq_peak_db(void)
{
    float pk;
    portENTER_CRITICAL(&s_mux);
    pk = s_pending.peak_db;
    portEXIT_CRITICAL(&s_mux);
    return pk;
}

const char *eq_preset_name(eq_preset_t preset)
{
    return ((unsigned)preset < EQ_PRESET_COUNT) ? PRESET_NAMES[preset] : "?";
}

bool eq_dirty(void)
{
    bool d;
    portENTER_CRITICAL(&s_mux);
    d = s_dirty;
    portEXIT_CRITICAL(&s_mux);
    return d;
}

/* ------------------------------------------------------------------------ */
/*                                   NVS                                    */
/* ------------------------------------------------------------------------ */

static void load_from_nvs(void)
{
    nvs_handle_t h;
    if (nvs_open(EQ_NVS_NAMESPACE, NVS_READONLY, &h) != ESP_OK) {
        return;                          /* first boot: nothing saved yet */
    }
    eq_nvs_blob_t blob;
    size_t len = sizeof(blob);
    esp_err_t err = nvs_get_blob(h, EQ_NVS_KEY, &blob, &len);
    nvs_close(h);
    if (err != ESP_OK || len != sizeof(blob) || blob.version != EQ_NVS_VERSION) {
        return;
    }

    eq_settings_t s = { .enabled = (blob.enabled != 0) };
    for (int i = 0; i < EQ_BAND_COUNT; i++) {
        s.gain_db[i] = (int8_t)clamp_gain(blob.gain_db[i]);
    }
    s.preset      = (uint8_t)match_preset(s.gain_db);
    s.karaoke     = (blob.karaoke < EQ_KARAOKE_COUNT) ? blob.karaoke : EQ_KARAOKE_OFF;
    s.kar_mix_pct = (blob.kar_mix_pct <= 100) ? blob.kar_mix_pct : 100;
    s.kar_method = (blob.kar_method < EQ_KAR_METHOD_COUNT) ? blob.kar_method
                                                          : s_settings.kar_method;
    for (int i = 0; i < EQ_KARAOKE_COUNT - 1; i++) {
        /* A zero edge means "use the built-in default", which is also what a
           blob written before the edges existed would look like. */
        s.kar_low_hz[i]  = blob.kar_low_hz[i]  ? blob.kar_low_hz[i]
                                               : s_settings.kar_low_hz[i];
        s.kar_high_hz[i] = blob.kar_high_hz[i] ? blob.kar_high_hz[i]
                                               : s_settings.kar_high_hz[i];
        s.kar_power[i]     = (blob.kar_power[i] >= 1 && blob.kar_power[i] <= SEP_POWER_MAX)
                           ? blob.kar_power[i] : s_settings.kar_power[i];
        s.kar_floor_pct[i] = (blob.kar_floor_pct[i] <= 90) ? blob.kar_floor_pct[i]
                                                           : s_settings.kar_floor_pct[i];
        s.kar_makeup_db[i] = (blob.kar_makeup_db[i] >= -6 && blob.kar_makeup_db[i] <= 12)
                           ? blob.kar_makeup_db[i] : s_settings.kar_makeup_db[i];
        s.kar_dom_pct[i]   = (blob.kar_dom_pct[i] <= 100) ? blob.kar_dom_pct[i]
                                                         : s_settings.kar_dom_pct[i];
    }

    portENTER_CRITICAL(&s_mux);
    s_settings = s;
    s_settings_gen++;
    s_dirty = false;
    portEXIT_CRITICAL(&s_mux);

    char curve[64];
    bands_to_text(s.gain_db, curve, sizeof(curve));
    ESP_LOGI(TAG, "โหลดค่า EQ ที่บันทึกไว้: %s [%s] (%s) คาราโอเกะ=%s",
             s.enabled ? "เปิด" : "ปิด", curve,
             PRESET_NAMES[s.preset], eq_karaoke_name((eq_karaoke_t)s.karaoke));
}

esp_err_t eq_save(void)
{
    eq_settings_t s;
    eq_get(&s);

    eq_nvs_blob_t blob = { .version = EQ_NVS_VERSION, .enabled = s.enabled ? 1 : 0,
                           .karaoke = s.karaoke, .kar_mix_pct = s.kar_mix_pct };
    memcpy(blob.gain_db, s.gain_db, EQ_BAND_COUNT);
    memcpy(blob.kar_low_hz, s.kar_low_hz, sizeof(blob.kar_low_hz));
    memcpy(blob.kar_high_hz, s.kar_high_hz, sizeof(blob.kar_high_hz));
    blob.kar_method = s.kar_method;
    memcpy(blob.kar_power, s.kar_power, sizeof(blob.kar_power));
    memcpy(blob.kar_floor_pct, s.kar_floor_pct, sizeof(blob.kar_floor_pct));
    memcpy(blob.kar_makeup_db, s.kar_makeup_db, sizeof(blob.kar_makeup_db));
    memcpy(blob.kar_dom_pct, s.kar_dom_pct, sizeof(blob.kar_dom_pct));

    nvs_handle_t h;
    esp_err_t err = nvs_open(EQ_NVS_NAMESPACE, NVS_READWRITE, &h);
    if (err != ESP_OK) {
        return err;
    }
    err = nvs_set_blob(h, EQ_NVS_KEY, &blob, sizeof(blob));
    if (err == ESP_OK) {
        err = nvs_commit(h);
    }
    nvs_close(h);

    if (err == ESP_OK) {
        /* Only clear the flag if nothing changed while the write was running. */
        portENTER_CRITICAL(&s_mux);
        if (memcmp(&s, &s_settings, sizeof(s)) == 0) {
            s_dirty = false;
        }
        portEXIT_CRITICAL(&s_mux);
    }
    return err;
}

/* ------------------------------------------------------------------------ */
/*                               audio path                                 */
/* ------------------------------------------------------------------------ */

void eq_set_sample_rate(uint32_t sample_rate)
{
    if (sample_rate == 0) {
        return;
    }
    bool changed;
    portENTER_CRITICAL(&s_mux);
    changed = (sample_rate != s_rate);
    if (changed) {
        s_rate = sample_rate;
        s_settings_gen++;               /* coefficients depend on the rate */
    }
    portEXIT_CRITICAL(&s_mux);
    if (changed) {
        rebuild_and_publish();
    }
}

void eq_process(int16_t *pcm, size_t frames, int volume)
{
    /* Unlocked peek: a 32-bit read is atomic here, and a change landing just
       after it is simply picked up on the next chunk. */
    if (s_publish_seq != s_active_seq) {
        portENTER_CRITICAL(&s_mux);
        s_active     = s_pending;
        s_active_seq = s_publish_seq;
        portEXIT_CRITICAL(&s_mux);
    }

    if (s_active.flat) {
        /* The volume path exactly as it was before the EQ existed. */
        s_bypassed = true;
        if (volume >= 127) {
            return;
        }
        for (size_t i = 0; i < frames * 2; i++) {
            pcm[i] = (int16_t)(((int32_t)pcm[i] * volume) >> 7);
        }
        return;
    }

    if (s_bypassed) {
        /* Filter memory from the last time the EQ ran belongs to audio that is
           long gone; carrying it over would put a click on the first chunk. */
        eq_dsp_reset(&s_state);
        s_bypassed = false;
    }

    float gain = (volume >= 127) ? 1.0f : (float)volume / 128.0f;

    eq_dsp_report_t rep;
    int64_t  t0 = esp_timer_get_time();
    eq_dsp_process(&s_state, &s_active, pcm, frames, gain, &rep);
    uint32_t dt = (uint32_t)(esp_timer_get_time() - t0);

    s_stat_chunks++;
    s_stat_frames  += frames;
    s_stat_us_sum  += dt;
    if (dt > s_stat_us_max) {
        s_stat_us_max = dt;
    }
    s_stat_clipped += rep.clipped;
    s_stat_limited += rep.limited_frames;
    if (rep.min_gain < s_stat_min_gain) {
        s_stat_min_gain = rep.min_gain;
    }
}

/* ------------------------------------------------------------------------ */
/*                              diagnostics                                 */
/* ------------------------------------------------------------------------ */

void eq_print_state(void)
{
    eq_settings_t s;
    float    hr;
    uint32_t rate;
    bool     dirty;

    portENTER_CRITICAL(&s_mux);
    s     = s_settings;
    hr    = s_pending.peak_db;
    rate  = s_rate;
    dirty = s_dirty;
    portEXIT_CRITICAL(&s_mux);

    int band = (s.karaoke != EQ_KARAOKE_OFF) ? s.karaoke - 1 : 0;
    char curve[8 * EQ_BAND_COUNT];
    bands_to_text(s.gain_db, curve, sizeof(curve));
    printf("EQ on=%d bands=%s preset=%s kar=%s method=%s mix=%u "
           "band=%u-%u sharp=%u floor=%u dom=%u gain=%+d delay_ms=%.1f "
           "peak_db=%.2f rate=%" PRIu32 " saved=%d\n",
           s.enabled ? 1 : 0, curve, PRESET_NAMES[s.preset],
           eq_karaoke_name((eq_karaoke_t)s.karaoke),
           eq_kar_method_name((eq_kar_method_t)s.kar_method), s.kar_mix_pct,
           s.kar_low_hz[band], s.kar_high_hz[band], s.kar_power[band],
           s.kar_floor_pct[band], s.kar_dom_pct[band], s.kar_makeup_db[band],
           1000.0 * (double)sep_delay_frames() / (double)(rate ? rate : 44100),
           hr, rate, dirty ? 0 : 1);
}

void eq_print_stat(bool reset)
{
    uint64_t chunks = s_stat_chunks;
    uint64_t frames = s_stat_frames;
    uint64_t us_sum = s_stat_us_sum;
    uint32_t rate;

    portENTER_CRITICAL(&s_mux);
    rate = s_rate;
    portEXIT_CRITICAL(&s_mux);

    double avg_us     = chunks ? (double)us_sum / (double)chunks : 0.0;
    double avg_frames = chunks ? (double)frames / (double)chunks : 0.0;
    /* Real time available for one chunk: how long that chunk lasts when played. */
    double budget_us  = (rate && avg_frames > 0) ? avg_frames * 1e6 / (double)rate : 0.0;

    double limited_pct = frames ? 100.0 * (double)s_stat_limited / (double)frames : 0.0;

    printf("EQ STAT active=%d chunks=%llu avg_us=%.1f max_us=%" PRIu32
           " budget_us=%.0f load_pct=%.2f limited_pct=%.2f min_gain_db=%.1f clipped=%" PRIu32 "\n",
           s_active.flat ? 0 : 1, (unsigned long long)chunks,
           avg_us, s_stat_us_max, budget_us, budget_us > 0 ? 100.0 * avg_us / budget_us : 0.0,
           limited_pct, 20.0 * log10((double)s_stat_min_gain), s_stat_clipped);

    if (reset) {
        s_stat_chunks = s_stat_frames = s_stat_us_sum = s_stat_limited = 0;
        s_stat_us_max = s_stat_clipped = 0;
        s_stat_min_gain = 1.0f;
        printf("LOG EQ stats reset\n");
    }
}

/* One steady tone through the production sample loop, measured the way a signal
 * generator and a level meter would: energy out over energy in, over a whole
 * number of cycles, after the filter state has settled.  Returns the level
 * change in dB and adds to the processing-time totals the caller keeps. */
static float selftest_tone_db(const eq_design_t *d, float f, float amp,
                              uint64_t *proc_us, uint64_t *proc_frames)
{
    /* static: keeps a kilobyte of samples off the console task's stack */
    static int16_t blk[SELFTEST_BLOCK * 2];

    uint32_t cycles  = (uint32_t)ceilf((float)SELFTEST_MIN_LEN * f / (float)SELFTEST_RATE);
    if (cycles == 0) {
        cycles = 1;
    }
    uint32_t n_meas  = (uint32_t)lroundf((float)cycles * (float)SELFTEST_RATE / f);
    uint32_t n_total = SELFTEST_WARMUP + n_meas;
    float    w       = EQ_TWO_PI * f / (float)SELFTEST_RATE;
    float    phase   = 0.0f;
    float    e_in    = 0.0f, e_out = 0.0f;

    eq_state_t st;
    eq_dsp_reset(&st);

    for (uint32_t i = 0; i < n_total;) {
        uint32_t n = n_total - i;
        if (n > SELFTEST_BLOCK) {
            n = SELFTEST_BLOCK;
        }
        for (uint32_t j = 0; j < n; j++) {
            int16_t v = (int16_t)lroundf(amp * sinf(phase));
            phase += w;
            if (phase >= EQ_TWO_PI) {
                phase -= EQ_TWO_PI;
            }
            blk[2 * j]     = v;
            blk[2 * j + 1] = v;
            if (i + j >= SELFTEST_WARMUP) {
                e_in += (float)v * (float)v;
            }
        }

        int64_t t0 = esp_timer_get_time();
        eq_dsp_process(&st, d, blk, n, 1.0f, NULL);
        *proc_us     += (uint64_t)(esp_timer_get_time() - t0);
        *proc_frames += n;

        for (uint32_t j = 0; j < n; j++) {
            if (i + j >= SELFTEST_WARMUP) {
                float y = (float)blk[2 * j];
                e_out += y * y;
            }
        }
        i += n;
        vTaskDelay(1);          /* the Bluetooth stack runs on this core too */
    }

    return 10.0f * log10f(e_out / e_in);
}

/* Runs the production filter code on generated tones and compares the gain it
 * measures with the gain the coefficients promise.  A mismatch means the sample
 * loop disagrees with the maths -- a wrong index, a channel mix-up, a state
 * update in the wrong order -- which no amount of reading the coefficients
 * would reveal.  The expected values come from tools/eq_design_check.py. */
void eq_self_test(void)
{
    if (audio_is_playing()) {
        printf("LOG EQ TEST refused: pause playback first -- the test shares a core "
               "with the Bluetooth stack\n");
        return;
    }

    int      pass = 0, total = 0;
    uint64_t proc_us = 0, proc_frames = 0;

    for (int p = 0; p < EQ_PRESET_CUSTOM; p++) {
        eq_design_t d;
        eq_dsp_design(&d, PRESET_GAINS[p], NULL, SELFTEST_RATE);   /* karaoke off */
        printf("EQTEST preset=%s peak_db=%.2f\n", PRESET_NAMES[p], d.peak_db);

        for (size_t k = 0; k < sizeof(SELFTEST_FREQS) / sizeof(SELFTEST_FREQS[0]); k++) {
            float f    = (float)SELFTEST_FREQS[k];
            float got  = selftest_tone_db(&d, f, SELFTEST_AMP, &proc_us, &proc_frames);
            float want = eq_dsp_response_db(&d, f, SELFTEST_RATE);
            bool  ok   = fabsf(got - want) <= SELFTEST_TOL_DB;
            printf("EQTEST %-6s %5u Hz  got %+6.2f dB  want %+6.2f dB  %s\n",
                   PRESET_NAMES[p], (unsigned)SELFTEST_FREQS[k], got, want, ok ? "ok" : "FAIL");
            pass += ok ? 1 : 0;
            total++;
        }
    }

    if (proc_frames) {
        double us_per_block = (double)proc_us * SELFTEST_BLOCK / (double)proc_frames;
        double budget       = SELFTEST_BLOCK * 1e6 / SELFTEST_RATE;
        printf("EQTEST cpu %.1f us per %d stereo frames, budget %.0f us (%.2f%% of real time)\n",
               us_per_block, SELFTEST_BLOCK, budget, 100.0 * us_per_block / budget);
    }
    printf("EQTEST RESULT %s %d/%d\n", pass == total ? "PASS" : "FAIL", pass, total);
}

/* The same measurement as EQ TEST, but across the whole audible range and with
 * whatever the sliders are set to right now, so the curve can be read off the
 * serial port and drawn.  EQ TEST answers "do the filters match the maths at the
 * band centres"; this answers "show me the shape the listener is hearing", which
 * is what a frequency-response plot of a real equaliser looks like.
 *
 * Karaoke is left out of the design on purpose: it is not a fixed filter, so a
 * steady tone cannot characterise it.  SEPTEST covers that stage. */
void eq_sweep(int points)
{
    if (audio_is_playing()) {
        printf("LOG EQ SWEEP refused: pause playback first -- the sweep shares a core "
               "with the Bluetooth stack\n");
        return;
    }
    if (points < 2) {
        points = SWEEP_POINTS;
    }
    if (points > SWEEP_POINTS_MAX) {
        points = SWEEP_POINTS_MAX;
    }

    eq_settings_t s;
    eq_get(&s);

    eq_design_t d;
    eq_dsp_design(&d, s.gain_db, NULL, SELFTEST_RATE);

    char curve[64];
    bands_to_text(s.gain_db, curve, sizeof(curve));
    printf("EQSWEEP begin points=%d rate=%d on=%d bands=%s peak_db=%.2f amp=%.0f\n",
           points, SELFTEST_RATE, s.enabled ? 1 : 0, curve, d.peak_db, SWEEP_AMP);

    uint64_t proc_us = 0, proc_frames = 0;
    float    worst = 0.0f;

    for (int i = 0; i < points; i++) {
        /* log spacing: equal numbers of points per octave, the way a response
         * plot is read, instead of crowding everything above 10 kHz */
        float f = SWEEP_LOW_HZ * powf(SWEEP_HIGH_HZ / SWEEP_LOW_HZ,
                                      (float)i / (float)(points - 1));
        float got  = selftest_tone_db(&d, f, SWEEP_AMP, &proc_us, &proc_frames);
        float want = eq_dsp_response_db(&d, f, SELFTEST_RATE);
        float err  = fabsf(got - want);
        if (err > worst) {
            worst = err;
        }
        printf("EQSWEEP %8.1f %+7.2f %+7.2f\n", f, got, want);
    }

    printf("EQSWEEP end max_err=%.3f dB tol=%.2f dB %s\n",
           worst, SELFTEST_TOL_DB, worst <= SELFTEST_TOL_DB ? "PASS" : "FAIL");
}

/* One karaoke case: a tone panned dead centre (both channels identical) or hard
 * to the sides (one channel inverted), through the production sample loop with
 * the tone controls flat.  Returns the level change of the left channel in dB. */
static float kar_measure(const eq_design_t *d, float f, bool centre,
                         uint64_t *proc_us, uint64_t *proc_frames)
{
    static int16_t blk[SELFTEST_BLOCK * 2];

    uint32_t cycles  = (uint32_t)ceilf((float)SELFTEST_MIN_LEN * f / (float)SELFTEST_RATE);
    if (cycles == 0) {
        cycles = 1;
    }
    uint32_t n_meas  = (uint32_t)lroundf((float)cycles * (float)SELFTEST_RATE / f);
    uint32_t n_total = SELFTEST_WARMUP + n_meas;
    float    w       = EQ_TWO_PI * f / (float)SELFTEST_RATE;
    float    phase   = 0.0f;
    float    e_in    = 0.0f, e_out = 0.0f;

    eq_state_t st;
    eq_dsp_reset(&st);

    for (uint32_t i = 0; i < n_total;) {
        uint32_t n = n_total - i;
        if (n > SELFTEST_BLOCK) {
            n = SELFTEST_BLOCK;
        }
        for (uint32_t j = 0; j < n; j++) {
            int16_t v = (int16_t)lroundf(KARTEST_AMP * sinf(phase));
            phase += w;
            if (phase >= EQ_TWO_PI) {
                phase -= EQ_TWO_PI;
            }
            blk[2 * j]     = v;
            blk[2 * j + 1] = centre ? v : (int16_t)-v;
            if (i + j >= SELFTEST_WARMUP) {
                e_in += (float)v * (float)v;
            }
        }

        int64_t t0 = esp_timer_get_time();
        eq_dsp_process(&st, d, blk, n, 1.0f, NULL);
        *proc_us     += (uint64_t)(esp_timer_get_time() - t0);
        *proc_frames += n;

        for (uint32_t j = 0; j < n; j++) {
            if (i + j >= SELFTEST_WARMUP) {
                float y = (float)blk[2 * j];
                e_out += y * y;
            }
        }
        i += n;
        vTaskDelay(1);                  /* the Bluetooth stack runs on this core too */
    }

    if (e_out <= 0.0f) {
        return -120.0f;                 /* silence: report a floor, not -inf */
    }
    return 10.0f * log10f(e_out / e_in);
}

void eq_karaoke_self_test(void)
{
    if (audio_is_playing()) {
        printf("LOG KAR TEST refused: pause playback first -- the test shares a core "
               "with the Bluetooth stack\n");
        return;
    }

    const int8_t flat[EQ_BAND_COUNT] = { 0 };
    int      pass = 0, total = 0;
    uint64_t proc_us = 0, proc_frames = 0;

    eq_settings_t live;
    eq_get(&live);

    /* Each mode is measured at full strength, with the band edges that mode is
       set to right now, so retuning by ear can be verified straight away. */
    for (int m = EQ_KARAOKE_CUT_VOCAL; m < EQ_KARAOKE_COUNT; m++) {
        eq_karaoke_cfg_t cfg = { .mode = (uint8_t)m, .mix = 1.0f,
                                 .low_hz  = live.kar_low_hz[m - 1],
                                 .high_hz = live.kar_high_hz[m - 1] };
        eq_design_t d;
        eq_dsp_design(&d, flat, &cfg, SELFTEST_RATE);
        printf("KARTEST mode=%s mix=100 voice_band=%u-%u Hz\n",
               eq_karaoke_name((eq_karaoke_t)m), d.kar_low_hz, d.kar_high_hz);

        for (size_t k = 0; k < sizeof(KARTEST_FREQS) / sizeof(KARTEST_FREQS[0]); k++) {
            float f = (float)KARTEST_FREQS[k];

            for (int centre = 1; centre >= 0; centre--) {
                float got  = kar_measure(&d, f, centre != 0, &proc_us, &proc_frames);
                float want;
                float tol;
                if (centre) {
                    want = eq_dsp_karaoke_centre_db(&d, f, SELFTEST_RATE);
                    /* Where the cancellation is deep, what is left is the small
                       difference of two nearly equal numbers, so float32 noise
                       shows up as a larger error in dB. */
                    tol  = (want < -20.0f) ? 1.5f : 0.3f;
                } else if (m == EQ_KARAOKE_CUT_VOCAL) {
                    want = 0.0f;        /* the cut must not touch the sides at all */
                    tol  = 0.05f;
                } else {
                    want = -120.0f;     /* vocal-only at full mix silences the sides */
                    tol  = 60.0f;
                }
                bool ok = fabsf(got - want) <= tol;
                printf("KARTEST %-5s %-6s %5u Hz  got %+7.2f dB  want %+7.2f dB  %s\n",
                       eq_karaoke_name((eq_karaoke_t)m), centre ? "centre" : "side",
                       (unsigned)KARTEST_FREQS[k], got, want, ok ? "ok" : "FAIL");
                pass += ok ? 1 : 0;
                total++;
            }
        }
    }

    if (proc_frames) {
        double us_per_block = (double)proc_us * SELFTEST_BLOCK / (double)proc_frames;
        double budget       = SELFTEST_BLOCK * 1e6 / SELFTEST_RATE;
        printf("KARTEST cpu %.1f us per %d stereo frames, budget %.0f us (%.2f%% of real time)\n",
               us_per_block, SELFTEST_BLOCK, budget, 100.0 * us_per_block / budget);
    }
    printf("KARTEST added_delay_frames 0 (no buffering: every sample is finished "
           "before the next one is read)\n");
    printf("KARTEST RESULT %s %d/%d\n", pass == total ? "PASS" : "FAIL", pass, total);
}

/* ------------------------------------------------------------------------ */
/*                               commands                                   */
/* ------------------------------------------------------------------------ */

static void karaoke_command(const char *rest)
{
    char word[16] = "";
    char arg[16]  = "";
    int  n        = sscanf(rest, "%15s %15s", word, arg);

    if (n <= 0 || strcasecmp(word, "SHOW") == 0) {
        eq_print_state();

    } else if (strcasecmp(word, "OFF") == 0) {
        eq_set_karaoke(EQ_KARAOKE_OFF);
        eq_print_state();

    } else if (strcasecmp(word, "CUT") == 0) {
        eq_set_karaoke(EQ_KARAOKE_CUT_VOCAL);
        eq_print_state();

    } else if (strcasecmp(word, "VOICE") == 0) {
        eq_set_karaoke(EQ_KARAOKE_ONLY_VOCAL);
        eq_print_state();

    } else if (strcasecmp(word, "MIX") == 0) {
        char *end = NULL;
        long  pct = (n >= 2) ? strtol(arg, &end, 10) : 0;
        if (n < 2 || end == arg || *end != '\0') {
            printf("LOG usage: KAR MIX <0..100>\n");
        } else {
            eq_set_kar_mix((int)pct);
            eq_print_state();
        }

    } else if (strcasecmp(word, "BAND") == 0) {
        int lo = 0, hi = 0;
        if (sscanf(rest, "%*s %d %d", &lo, &hi) != 2 || lo <= 0 || hi <= 0) {
            printf("LOG usage: KAR BAND <low Hz> <high Hz>   (%d..%d, sets the mode "
                   "that is on now)\n", (int)EQ_KAR_EDGE_MIN_HZ, (int)EQ_KAR_EDGE_MAX_HZ);
        } else {
            eq_settings_t s;
            eq_get(&s);
            if (s.karaoke == EQ_KARAOKE_OFF) {
                printf("LOG KAR BAND needs a mode: switch KAR CUT or KAR VOICE on first\n");
            } else {
                eq_set_kar_band(lo, hi);
                eq_print_state();
            }
        }

    } else if (strcasecmp(word, "METHOD") == 0) {
        if (n >= 2 && strcasecmp(arg, "HQ") == 0) {
            eq_set_kar_method(EQ_KAR_METHOD_HQ);
            eq_print_state();
        } else if (n >= 2 && strcasecmp(arg, "FAST") == 0) {
            eq_set_kar_method(EQ_KAR_METHOD_FAST);
            eq_print_state();
        } else {
            printf("LOG usage: KAR METHOD FAST|HQ   (FAST = no delay, HQ = per-frequency)\n");
        }

    } else if (strcasecmp(word, "SHARP") == 0 || strcasecmp(word, "FLOOR") == 0 ||
               strcasecmp(word, "GAIN") == 0 || strcasecmp(word, "DOM") == 0) {
        char *end = NULL;
        long  v   = (n >= 2) ? strtol(arg, &end, 10) : 0;
        eq_settings_t s;
        eq_get(&s);
        if (n < 2 || end == arg || *end != '\0') {
            printf("LOG usage: KAR SHARP <1..%d> | KAR FLOOR <0..90> | KAR GAIN <-6..12>\n",
                   SEP_POWER_MAX);
        } else if (s.karaoke == EQ_KARAOKE_OFF) {
            printf("LOG that setting belongs to a mode: switch KAR CUT or KAR VOICE on first\n");
        } else {
            if (strcasecmp(word, "SHARP") == 0)      eq_set_kar_power((int)v);
            else if (strcasecmp(word, "FLOOR") == 0) eq_set_kar_floor((int)v);
            else if (strcasecmp(word, "DOM") == 0)   eq_set_kar_dom((int)v);
            else                                     eq_set_kar_makeup((int)v);
            eq_print_state();
        }

    } else if (strcasecmp(word, "STAT") == 0) {
        sep_print_stat(strcasecmp(arg, "RESET") == 0);

    } else if (strcasecmp(word, "TEST") == 0) {
        eq_settings_t s;
        eq_get(&s);
        /* Test whichever method is selected: they are measured differently, the
           one through biquads and the one through the transform. */
        if (s.kar_method == EQ_KAR_METHOD_HQ && strcasecmp(arg, "FAST") != 0) {
            sep_self_test();
        } else {
            eq_karaoke_self_test();
        }

    } else {
        printf("LOG KAR commands: KAR | KAR OFF|CUT|VOICE | KAR METHOD FAST|HQ | "
               "KAR MIX <0..100> | KAR BAND <low> <high> | KAR SHARP <1..%d> | "
               "KAR FLOOR <0..90> | KAR GAIN <dB> | KAR STAT [RESET] | KAR TEST [FAST]\n",
               SEP_POWER_MAX);
    }
}

bool eq_handle_command(const char *line)
{
    if (strncasecmp(line, "KAR", 3) == 0 && (line[3] == '\0' || line[3] == ' ')) {
        karaoke_command(line + 3);
        return true;
    }

    if (strncasecmp(line, "EQ", 2) != 0 || (line[2] != '\0' && line[2] != ' ')) {
        return false;
    }

    char word[16] = "";
    char arg[16]  = "";
    int  n        = sscanf(line + 2, "%15s %15s", word, arg);

    if (n <= 0 || strcasecmp(word, "SHOW") == 0) {
        eq_print_state();

    } else if (strcasecmp(word, "ON") == 0 || strcasecmp(word, "OFF") == 0) {
        eq_set_enabled(strcasecmp(word, "ON") == 0);
        eq_print_state();

    } else if (strcasecmp(word, "RESET") == 0) {
        eq_apply_preset(EQ_PRESET_FLAT);          /* เหมือนปุ่มรีเซ็ต EQ ของ K4 */
        eq_print_state();

    } else if (strcasecmp(word, "BAND") == 0) {
        int idx = 0, db = 0;
        if (sscanf(line + 2, "%*s %d %d", &idx, &db) != 2 ||
            idx < 1 || idx > EQ_BAND_COUNT) {
            printf("LOG usage: EQ BAND <1..%d> <%d..%d>   (1=100Hz ... %d=6400Hz)\n",
                   EQ_BAND_COUNT, EQ_GAIN_MIN_DB, EQ_GAIN_MAX_DB, EQ_BAND_COUNT);
        } else {
            eq_set_band((eq_band_t)(idx - 1), db);
            eq_print_state();
        }

    } else if (strcasecmp(word, "PRESET") == 0) {
        int found = -1;
        for (int p = 0; p < EQ_PRESET_CUSTOM; p++) {
            if (strcasecmp(arg, PRESET_NAMES[p]) == 0) {
                found = p;
            }
        }
        if (found < 0) {
            printf("LOG usage: EQ PRESET");
            for (int p = 0; p < EQ_PRESET_CUSTOM; p++) {
                printf("%c%s", p ? '|' : ' ', PRESET_NAMES[p]);
            }
            printf("\n");
        } else {
            eq_apply_preset((eq_preset_t)found);
            eq_print_state();
        }

    } else if (strcasecmp(word, "SAVE") == 0) {
        esp_err_t err = eq_save();
        printf("LOG EQ save %s\n", err == ESP_OK ? "ok" : esp_err_to_name(err));
        eq_print_state();

    } else if (strcasecmp(word, "STAT") == 0) {
        eq_print_stat(strcasecmp(arg, "RESET") == 0);

    } else if (strcasecmp(word, "TEST") == 0) {
        eq_self_test();

    } else if (strcasecmp(word, "SWEEP") == 0) {
        eq_sweep((n >= 2) ? atoi(arg) : 0);

    } else {
        for (int b = 0; b < EQ_BAND_COUNT; b++) {
            if (strcasecmp(word, eq_band_name((eq_band_t)b)) == 0) {
                char *end = NULL;
                long  db  = (n >= 2) ? strtol(arg, &end, 10) : 0;
                /* atoi would read "EQ BASS abc" as 0 and flatten the band silently. */
                if (n < 2 || end == arg || *end != '\0') {
                    printf("LOG usage: EQ %s <%d..%d>\n", eq_band_name((eq_band_t)b),
                           EQ_GAIN_MIN_DB, EQ_GAIN_MAX_DB);
                } else {
                    eq_set_band((eq_band_t)b, (int)db);
                    eq_print_state();
                }
                return true;
            }
        }
        printf("LOG EQ commands: EQ | EQ ON|OFF | EQ BAND <1..%d> <%d..%d dB> | "
               "EQ <100|200|400|800|1600|3200|6400> <dB> | EQ RESET | "
               "EQ PRESET <name> | EQ SAVE | EQ STAT [RESET] | EQ TEST | "
               "EQ SWEEP [points]\n",
               EQ_BAND_COUNT, EQ_GAIN_MIN_DB, EQ_GAIN_MAX_DB);
    }
    return true;
}

/* ------------------------------------------------------------------------ */

esp_err_t eq_init(uint32_t sample_rate)
{
    if (sample_rate) {
        s_rate = sample_rate;
    }
    load_from_nvs();
    rebuild_and_publish();

    /* The writer task has not started yet, so the first design can be taken
       directly instead of through the hand-over. */
    s_active     = s_pending;
    s_active_seq = s_publish_seq;
    eq_dsp_reset(&s_state);

    eq_print_state();
    return ESP_OK;
}
