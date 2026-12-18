/* latency_probe.c -- see latency_probe.h for the protocol and what it measures. */

#include "latency_probe.h"

#include <stdio.h>
#include <string.h>
#include <strings.h>
#include <stdlib.h>
#include <inttypes.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/queue.h"
#include "esp_timer.h"
#include "esp_log.h"
#include "esp_random.h"
#include "esp_system.h"
#include "esp_heap_caps.h"
#include "driver/uart.h"
#include "driver/gpio.h"
#include "nvs.h"
#include "esp_err.h"

#include "audio.h"
#include "litejam.h"
#include "tft.h"
#include "eq.h"
#include "ui_menu.h"

#define LP_TAG            "lat"
#define LP_CMD_MAX        64
#define LP_MAX_PINS       8
#define LP_EVT_QUEUE_LEN  16
#define LP_BLANK_US       400000   /* ignore the decaying tail of a transient */
#define LP_BUF_PERIOD_MS  200

/* HID usage for F13.  hid_dev.h stops at F12, and F13 is the useful choice
 * here: every desktop OS delivers it and nothing is bound to it, so a run
 * cannot trip a shortcut or type into the page.
 *
 * Auto-fire walks F13..F24 in a cycle rather than repeating one key.  That
 * makes report loss visible -- a gap in the cycle is a report the host never
 * saw -- and lets the host pair each keydown with the shot it really belongs
 * to.  Pairing by arrival order instead would mean one lost report shifts every
 * later pairing by one, quietly corrupting the rest of the run. */
#define LP_AUTOFIRE_KEYCODE  104
#define LP_AUTOFIRE_KEYS     12

typedef struct {
    char     kind;        /* 'I' = A2DP in, 'O' = I2S out */
    uint32_t seq;
    int64_t  t_us;
    int32_t  peak;
    uint32_t rb_bytes;
} lp_evt_t;

/* --- input path ---------------------------------------------------- */
static lp_send_key_fn    s_send_key    = NULL;
static volatile bool     s_connected   = false;
static volatile uint32_t s_seq         = 0;
static volatile uint32_t s_hold_ms     = 20;

static bool     s_autofire       = false;
static uint32_t s_fire_remaining = 0;
static uint32_t s_fire_gap_ms    = 250;
static uint32_t s_fire_jitter_ms = 60;
static int64_t  s_next_fire_us   = 0;

static uint16_t s_itvl_units     = 0;
static uint16_t s_conn_latency   = 0;
static uint16_t s_timeout_units  = 0;

static int      s_pins[LP_MAX_PINS];
static int      s_pin_count      = 0;
static uint8_t  s_pin_last[LP_MAX_PINS];
static bool     s_pins_watch     = false;

/* --- audio path ---------------------------------------------------- */
static RingbufHandle_t   s_rb          = NULL;
static size_t            s_rb_capacity = 0;
static int               s_dma_frames  = 0;
static volatile uint32_t s_rate        = 44100;

static QueueHandle_t     s_evt_q       = NULL;
static volatile bool     s_lat_on      = false;
static volatile bool     s_buf_on      = false;
static volatile int32_t  s_threshold   = 6000;

static volatile uint32_t s_marker_seq  = 0;
static int64_t s_blank_in_until  = 0;
static int64_t s_blank_out_until = 0;

/* ------------------------------------------------------------------ */
/*                            helpers                                  */
/* ------------------------------------------------------------------ */

/* 16-bit stereo: 4 bytes per frame. */
static inline float bytes_to_ms(uint32_t bytes)
{
    uint32_t rate = s_rate ? s_rate : 44100;
    return (float)(bytes / 4u) * 1000.0f / (float)rate;
}

static inline float dma_ms(void)
{
    uint32_t rate = s_rate ? s_rate : 44100;
    return (float)s_dma_frames * 1000.0f / (float)rate;
}

static uint32_t rb_used_bytes(void)
{
    if (s_rb == NULL) {
        return 0;
    }
    size_t free_bytes = xRingbufferGetCurFreeSize(s_rb);
    return (free_bytes > s_rb_capacity) ? 0 : (uint32_t)(s_rb_capacity - free_bytes);
}

/* First sample above the threshold, or 0 if the chunk is quiet.  Deliberately
 * cheap: this runs inside the Bluetooth callback. */
static int32_t scan_transient(const uint8_t *pcm, size_t len)
{
    const int16_t *s = (const int16_t *)pcm;
    size_t n = len / 2;
    int32_t thresh = s_threshold;

    for (size_t i = 0; i < n; i++) {
        int32_t v = s[i] < 0 ? -(int32_t)s[i] : (int32_t)s[i];
        if (v >= thresh) {
            return v;
        }
    }
    return 0;
}

static void post_event(char kind, uint32_t seq, int64_t t_us, int32_t peak, uint32_t rb)
{
    if (s_evt_q == NULL) {
        return;
    }
    lp_evt_t e = { .kind = kind, .seq = seq, .t_us = t_us, .peak = peak, .rb_bytes = rb };
    xQueueSend(s_evt_q, &e, 0);   /* never block an audio path on reporting */
}

/* ------------------------------------------------------------------ */
/*                        pipeline hooks                               */
/* ------------------------------------------------------------------ */

void latency_probe_on_a2dp_in(const uint8_t *pcm, uint32_t len)
{
    if (!s_lat_on || len == 0) {
        return;
    }
    int64_t now = esp_timer_get_time();
    if (now < s_blank_in_until) {
        return;
    }
    int32_t peak = scan_transient(pcm, len);
    if (peak == 0) {
        return;
    }
    s_blank_in_until = now + LP_BLANK_US;
    post_event('I', ++s_marker_seq, now, peak, rb_used_bytes());
}

void latency_probe_on_i2s_write(const uint8_t *pcm, size_t len)
{
    if (!s_lat_on || len == 0) {
        return;
    }
    int64_t now = esp_timer_get_time();
    if (now < s_blank_out_until) {
        return;
    }
    int32_t peak = scan_transient(pcm, len);
    if (peak == 0) {
        return;
    }
    s_blank_out_until = now + LP_BLANK_US;
    /* Pairs with the most recent AIN: the blanking window is longer than any
     * plausible buffer latency, so the two cannot get out of step. */
    post_event('O', s_marker_seq, now, peak, rb_used_bytes());
}

void latency_probe_set_rate(uint32_t sample_rate)
{
    if (sample_rate) {
        s_rate = sample_rate;
    }
}

void latency_probe_report_press(int64_t edge_us, int64_t sent_us, uint8_t keycode)
{
    printf("EVT PRESS %" PRIu32 " %lld %lld %u\n",
           ++s_seq, (long long)edge_us, (long long)sent_us, keycode);
}

void latency_probe_set_connected(bool connected)
{
    s_connected = connected;
    if (!connected) {
        s_autofire = false;
        s_fire_remaining = 0;
        s_itvl_units = 0;
    }
}

void latency_probe_note_conn_params(uint16_t itvl_units, uint16_t latency, uint16_t timeout_units)
{
    s_itvl_units    = itvl_units;
    s_conn_latency  = latency;
    s_timeout_units = timeout_units;
    printf("INFO itvl_units=%u itvl_ms=%.2f conn_latency=%u timeout_ms=%u\n",
           itvl_units, itvl_units * 1.25f, latency, timeout_units * 10);
}

/* ------------------------------------------------------------------ */
/*                          reporting                                  */
/* ------------------------------------------------------------------ */

/* Raw pin levels straight from the GPIO matrix.  Pull-ups are on and the
 * buttons pull to ground, so idle reads 1 and held reads 0.  A pin that never
 * leaves 1 is not wired to the button you think it is; one stuck at 0 is
 * shorted or floating low. */
static void print_pins(void)
{
    if (s_pin_count == 0) {
        printf("LOG no pins registered\n");
        return;
    }
    printf("PINS");
    for (int i = 0; i < s_pin_count; i++) {
        printf(" GPIO%d=%d", s_pins[i], gpio_get_level(s_pins[i]));
    }
    printf("   (1=released 0=pressed)\n");
}

static void poll_pins_watch(void)
{
    if (!s_pins_watch) {
        return;
    }
    bool changed = false;
    for (int i = 0; i < s_pin_count; i++) {
        uint8_t lvl = (uint8_t)gpio_get_level(s_pins[i]);
        if (lvl != s_pin_last[i]) {
            s_pin_last[i] = lvl;
            changed = true;
        }
    }
    if (changed) {
        print_pins();
    }
}

static void print_stat(void)
{
    uint32_t used = rb_used_bytes();
    printf("EVT BUF %lld %" PRIu32 " %.2f %.2f %" PRIu32 " %" PRIu32 "\n",
           (long long)esp_timer_get_time(), used, bytes_to_ms(used), dma_ms(),
           audio_underrun_count(), audio_drop_count());
}

static void print_info(void)
{
    printf("INFO conn=%d itvl_units=%u itvl_ms=%.2f hold=%" PRIu32
           " tick_ms=%d poll_ms=%d debounce_ms=%d\n",
           s_connected ? 1 : 0, s_itvl_units, s_itvl_units * 1.25f, s_hold_ms,
           (int)(1000 / configTICK_RATE_HZ),
           (int)(pdMS_TO_TICKS(5)  * (1000 / configTICK_RATE_HZ)),
           (int)(pdMS_TO_TICKS(20) * (1000 / configTICK_RATE_HZ)));
    printf("INFO rate=%" PRIu32 " rb_cap=%u rb_ms_max=%.2f dma_frames=%d dma_ms=%.2f "
           "thresh=%" PRId32 " lat=%d buf=%d volume=%d\n",
           s_rate, (unsigned)s_rb_capacity, bytes_to_ms((uint32_t)s_rb_capacity),
           s_dma_frames, dma_ms(), s_threshold,
           s_lat_on ? 1 : 0, s_buf_on ? 1 : 0, audio_get_volume());
    /* src says which of the three the stream is in, because the first two are
       heard the same way and the fix for each is somewhere else entirely:
         ok       data is flowing
         slow     data arrives, but late -- radio contention or a busy source
         stalled  the source reports a running stream and sends nothing */
    printf("INFO underruns=%" PRIu32 " overruns=%" PRIu32 " stalls=%" PRIu32
           " src=%s silent_ms=%" PRIu32 "\n",
           audio_underrun_count(), audio_drop_count(), audio_stall_count(),
           !audio_is_playing()    ? "idle"
           : audio_source_stalled() ? "stalled"
           : audio_underrun_count() ? "slow" : "ok",
           audio_silent_ms());
    /* The low-water mark matters more than the current figure: on 1 Dec the
       heap fell to 3 KB while an iPhone connected, the stack's 4 KB SDP buffers
       failed, and play/pause and phone volume silently stopped working. */
    printf("INFO heap free=%u min=%u largest=%u\n",
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_8BIT),
           (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_8BIT),
           (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_8BIT));
    eq_print_state();
}

/* ------------------------------------------------------------------ */
/*                           auto-fire                                 */
/* ------------------------------------------------------------------ */

static void autofire_shot(void)
{
    if (s_send_key == NULL) {
        return;
    }
    uint8_t keycode = LP_AUTOFIRE_KEYCODE + (uint8_t)(s_seq % LP_AUTOFIRE_KEYS);
    int64_t t_trigger = esp_timer_get_time();

    s_send_key(keycode, true);
    int64_t t_sent = esp_timer_get_time();

    /* Trigger and send are the same instant here by construction: no GPIO, no
       debounce, no poll wait, so the gap is pure firmware cost. */
    printf("EVT PRESS %" PRIu32 " %lld %lld %u\n",
           ++s_seq, (long long)t_trigger, (long long)t_sent, keycode);

    /* The hold has to finish before the next shot, otherwise press and release
       interleave and the host sees a nonsense key sequence. */
    uint32_t hold = s_hold_ms;
    if (hold >= s_fire_gap_ms) {
        hold = s_fire_gap_ms / 2;
    }
    if (hold) {
        vTaskDelay(pdMS_TO_TICKS(hold));
    }

    s_send_key(keycode, false);
    printf("EVT REL %" PRIu32 " %lld\n", s_seq, (long long)esp_timer_get_time());
}

/* ------------------------------------------------------------------ */
/*                           commands                                  */
/* ------------------------------------------------------------------ */

static void handle_command(char *line)
{
    if (!strncmp(line, "PING", 4)) {
        /* As little work as possible between reading and stamping: the residual
           error of the host's clock sync is bounded by half of this round trip. */
        int64_t t = esp_timer_get_time();
        char *id = line + 4;
        while (*id == ' ') id++;
        printf("PONG %s %lld\n", id, (long long)t);

    } else if (!strncmp(line, "FIRE", 4)) {
        unsigned int n = 30, gap = 250, jitter = 0;
        int parsed = sscanf(line + 4, "%u %u %u", &n, &gap, &jitter);
        s_fire_remaining = n;
        s_fire_gap_ms    = gap < 5 ? 5 : gap;
        /* A fixed interval can alias against the BLE connection interval: if the
           gap is a whole multiple of it, every shot lands on the same phase of
           the connection event and the measured spread collapses to something
           far narrower than the truth.  Randomising the gap makes the sampled
           phase uniform, so the histogram is the real distribution. */
        s_fire_jitter_ms = (parsed >= 3) ? jitter : (s_fire_gap_ms / 4);
        s_autofire       = true;
        s_next_fire_us   = esp_timer_get_time() + 300000;
        if (s_fire_gap_ms < (uint32_t)(2000 / configTICK_RATE_HZ)) {
            printf("LOG WARNING gap=%" PRIu32 "ms is under two scheduler ticks "
                   "(tick=%dms) -- timing will be quantised\n",
                   s_fire_gap_ms, (int)(1000 / configTICK_RATE_HZ));
        }
        printf("LOG autofire count=%u gap=%" PRIu32 " jitter=%" PRIu32 " hold=%" PRIu32 "\n",
               n, s_fire_gap_ms, s_fire_jitter_ms, s_hold_ms);

    } else if (!strncmp(line, "STOP", 4)) {
        s_autofire = false;
        s_fire_remaining = 0;
        printf("LOG autofire stopped\n");

    } else if (!strncmp(line, "HOLD", 4)) {
        unsigned int ms = 20;
        sscanf(line + 4, "%u", &ms);
        s_hold_ms = ms;
        printf("LOG hold=%u\n", ms);

    } else if (!strncmp(line, "PINS", 4)) {
        if (strstr(line, "ON")) {
            for (int i = 0; i < s_pin_count; i++) {
                s_pin_last[i] = (uint8_t)gpio_get_level(s_pins[i]);
            }
            s_pins_watch = true;
            printf("LOG pins watch on -- press each button and watch which one moves\n");
            print_pins();
        } else if (strstr(line, "OFF")) {
            s_pins_watch = false;
            printf("LOG pins watch off\n");
        } else {
            print_pins();
        }

    } else if (!strncmp(line, "LAT", 3)) {
        s_lat_on = (strstr(line, "ON") != NULL);
        s_blank_in_until = s_blank_out_until = 0;
        printf("INFO lat=%d\n", s_lat_on ? 1 : 0);

    } else if (!strncmp(line, "BUF", 3)) {
        s_buf_on = (strstr(line, "ON") != NULL);
        printf("INFO buf=%d\n", s_buf_on ? 1 : 0);

    } else if (!strncmp(line, "THRESH", 6)) {
        int t = atoi(line + 6);
        if (t > 0 && t < 32768) {
            s_threshold = t;
        }
        printf("INFO thresh=%" PRId32 "\n", s_threshold);

    /* Transport control from the serial console as well as from the buttons,
       so the AVRC path can be exercised without depending on the GPIO wiring. */
    /* Whether the host ever subscribed to the HID reports.  Without this the
       only observable is "we called send and nothing happened", which cannot
       distinguish a stack fault from a host that never asked to be told. */
    } else if (!strncmp(line, "HIDSTAT", 7)) {
        printf("LOG BLE HID was removed on 5 Dec 2026\n");

    /* No DOWNLOAD command here on purpose: the newer ESP32 variants can be asked
       to reboot into flash download mode through an RTC register, but the
       original ESP32 has no such bit -- GPIO0 must be low at reset, and on this
       DevKit nothing drives it, so flashing means holding BOOT by hand. */

    /* Which speaker is which, and whether either of them averages the two
       channels instead of taking one: see audio_tone(). */
    } else if (!strncmp(line, "TONE", 4)) {
        char what[16] = "";
        unsigned int hz = 1000, ms = 3000, level = 25;
        int n = sscanf(line + 4, "%15s %u %u %u", what, &hz, &ms, &level);
        int mode = -1;
        if (n >= 1) {
            if (!strcasecmp(what, "OFF"))        mode = 0;
            else if (!strcasecmp(what, "L"))     mode = 1;
            else if (!strcasecmp(what, "R"))     mode = 2;
            else if (!strcasecmp(what, "BOTH"))  mode = 3;
            else if (!strcasecmp(what, "SIDE"))  mode = 4;
        }
        if (mode < 0) {
            printf("LOG usage: TONE L|R|BOTH|SIDE|OFF [Hz] [ms] [level 1..100 %%]   "
                   "(needs music playing; 100 is the heaviest load for the supply)\n");
        } else {
            audio_tone(mode, (int)hz, (int)ms, (int)level);
            printf("INFO tone=%s hz=%u ms=%u level=%u playing=%d\n",
                   audio_tone_name(mode), hz, ms, level, audio_is_playing() ? 1 : 0);
        }

    /* The brownout count is written at boot and was only ever printed there, so
       finding out whether a test run caused a reset meant scrolling the boot
       log.  Zero it before a supply measurement and the next read answers the
       question on its own. */
    } else if (!strncmp(line, "BROWNOUT", 8)) {
        char arg[16] = "";
        sscanf(line + 8, "%15s", arg);
        bool reset = !strcasecmp(arg, "RESET");
        nvs_handle_t nvs;
        uint32_t count = 0;
        esp_err_t err = nvs_open("diag", NVS_READWRITE, &nvs);
        if (err == ESP_OK) {
            nvs_get_u32(nvs, "brownout", &count);
            if (reset) {
                count = 0;
                nvs_set_u32(nvs, "brownout", count);
                nvs_commit(nvs);
            }
            nvs_close(nvs);
        }
        printf("INFO brownouts=%" PRIu32 " last_reset=%d err=%s\n",
               count, (int)esp_reset_reason(), esp_err_to_name(err));

    } else if (!strncmp(line, "PLAY", 4)) {
        audio_media_play_pause();
        printf("INFO playing=%d\n", audio_is_playing() ? 1 : 0);

    } else if (!strncmp(line, "NEXT", 4)) {
        audio_media_next();

    } else if (!strncmp(line, "PREV", 4)) {
        audio_media_prev();

    } else if (!strncmp(line, "VOL", 3)) {
        int v = atoi(line + 3);
        audio_set_volume(v);
        printf("INFO volume=%d\n", audio_get_volume());

    } else if (!strncmp(line, "STAT", 4)) {
        if (strstr(line, "RESET")) {
            audio_reset_counters();
            printf("LOG counters reset\n");
        }
        print_stat();

    } else if (litejam_handle_command(line)) {
        /* LJ ...  the Lite Jam guitar's lights, see litejam.h */

    } else if (eq_handle_command(line)) {
        /* EQ ...  tone controls, see eq.h */

    } else if (ui_menu_handle_command(line)) {
        /* BTN <key> / UI  -- drive the button menu without the wiring */

    } else if (tft_handle_command(line)) {
        /* TFT ID / TFT TEST  -- bring up the screen, see tft.h */

    } else if (!strncmp(line, "INFO", 4)) {
        print_info();
    }
}

/* ------------------------------------------------------------------ */
/*                          console task                               */
/* ------------------------------------------------------------------ */

static void latency_console_task(void *arg)
{
    char cmd[LP_CMD_MAX];
    size_t cmd_len = 0;
    int64_t next_buf = 0;

    /* RX only; ESP_LOG keeps writing through the normal console path. */
    uart_driver_install(UART_NUM_0, 256, 0, 0, NULL, 0);

    ESP_LOGI(LP_TAG, "probe ready: rb %.0f ms max, dma %.1f ms, tick %d ms",
             bytes_to_ms((uint32_t)s_rb_capacity), dma_ms(),
             (int)(1000 / configTICK_RATE_HZ));

    while (1) {
        /* Measurement events first -- they are the time-critical output. */
        lp_evt_t e;
        while (xQueueReceive(s_evt_q, &e, 0) == pdTRUE) {
            printf("EVT %s %" PRIu32 " %lld %" PRId32 " %" PRIu32 "\n",
                   e.kind == 'I' ? "AIN" : "AOUT",
                   e.seq, (long long)e.t_us, e.peak, e.rb_bytes);
        }

        uint8_t ch;
        if (uart_read_bytes(UART_NUM_0, &ch, 1, pdMS_TO_TICKS(5)) == 1) {
            if (ch == '\n' || ch == '\r') {
                if (cmd_len) {
                    cmd[cmd_len] = '\0';
                    handle_command(cmd);
                    cmd_len = 0;
                }
            } else if (cmd_len < sizeof(cmd) - 1) {
                cmd[cmd_len++] = (char)ch;
            }
        }

        poll_pins_watch();

        if (s_autofire && s_fire_remaining && s_connected) {
            int64_t now = esp_timer_get_time();
            if (now >= s_next_fire_us) {
                autofire_shot();
                int32_t jit = 0;
                if (s_fire_jitter_ms) {
                    jit = (int32_t)(esp_random() % (s_fire_jitter_ms * 2 + 1))
                          - (int32_t)s_fire_jitter_ms;
                }
                s_next_fire_us = now + ((int64_t)s_fire_gap_ms + jit) * 1000;
                if (--s_fire_remaining == 0) {
                    s_autofire = false;
                    printf("LOG autofire done\n");
                }
            }
        }

        if (s_buf_on) {
            int64_t now = esp_timer_get_time();
            if (now >= next_buf) {
                next_buf = now + LP_BUF_PERIOD_MS * 1000;
                print_stat();
            }
        }
    }
}

void latency_probe_init(lp_send_key_fn send_key)
{
    s_send_key    = send_key;
    s_rb          = audio_ringbuf();
    s_rb_capacity = audio_ringbuf_size();
    s_dma_frames  = audio_dma_desc_num() * audio_dma_frame_num();
    s_rate        = audio_sample_rate();

    s_pin_count = 0;            /* the five buttons were removed on 1 Dec 2026 */

    s_evt_q = xQueueCreate(LP_EVT_QUEUE_LEN, sizeof(lp_evt_t));
    if (s_evt_q == NULL) {
        ESP_LOGE(LP_TAG, "event queue alloc failed, probe disabled");
        return;
    }

    /* Core 0 alongside the Bluetooth stack so the I2S writer on core 1 keeps
       the audio path to itself.  Low priority: reporting must never preempt
       playback, but it sits above the button task so a scheduled shot is not
       delayed by a poll cycle. */
    /* 6 KB: EQ TEST and saving the EQ to NVS also run on this task. */
    xTaskCreatePinnedToCore(latency_console_task, "lat_probe", 6144, NULL, 6, NULL, 0);
}
