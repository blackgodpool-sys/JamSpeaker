/*
 * latency_probe.c -- see latency_probe.h for what this measures and why.
 *
 * Serial protocol (UART0, shares the port with the normal ESP_LOG output;
 * the host parser ignores any line it does not recognise)
 *
 *   host -> probe
 *     PING <id>            clock sample
 *     LAT ON | LAT OFF     enable/disable transient detection
 *     THRESH <0..32767>    onset threshold in raw PCM counts (default 6000)
 *     BUF ON | BUF OFF     periodic buffer-depth telemetry
 *     STAT                 one-shot buffer snapshot
 *     INFO                 pipeline geometry
 *
 *   probe -> host
 *     PONG <id> <t_us>
 *     EVT AIN  <seq> <t_us> <peak> <rb_bytes>    transient entered the ringbuffer
 *     EVT AOUT <seq> <t_us> <peak> <rb_bytes>    same transient handed to I2S DMA
 *     EVT BUF  <t_us> <rb_bytes> <rb_ms> <dma_ms>
 *     INFO rate=.. rb_cap=.. rb_ms_max=.. dma_ms=.. thresh=.. lat=..
 */

#include "latency_probe.h"

#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <inttypes.h>

#include "freertos/task.h"
#include "freertos/queue.h"
#include "esp_timer.h"
#include "esp_log.h"
#include "driver/uart.h"

#define LP_TAG            "lat"
#define LP_EVT_QUEUE_LEN  16
#define LP_CMD_MAX        64
#define LP_BLANK_US       400000   /* ignore the decaying tail of a transient */
#define LP_BUF_PERIOD_MS  200

typedef struct {
    char     kind;        /* 'I' = A2DP in, 'O' = I2S out */
    uint32_t seq;
    int64_t  t_us;
    int32_t  peak;
    uint32_t rb_bytes;
} lp_evt_t;

static RingbufHandle_t s_rb          = NULL;
static size_t          s_rb_capacity = 0;
static int             s_dma_frames  = 0;      /* desc_num * frame_num */
static volatile uint32_t s_rate      = 44100;

static QueueHandle_t   s_evt_q       = NULL;
static volatile bool   s_lat_on      = false;
static volatile bool   s_buf_on      = false;
static volatile int32_t s_threshold  = 6000;   /* raw int16 counts */

static volatile uint32_t s_marker_seq = 0;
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

/* Scan for the first sample above the threshold.  Returns its peak magnitude,
 * or 0 if the chunk is quiet.  Deliberately cheap: this runs inside the
 * Bluetooth callback. */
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

/* ------------------------------------------------------------------ */
/*                          console task                               */
/* ------------------------------------------------------------------ */

static void print_info(void)
{
    printf("INFO rate=%" PRIu32 " rb_cap=%u rb_ms_max=%.2f dma_frames=%d dma_ms=%.2f "
           "thresh=%" PRId32 " lat=%d buf=%d\n",
           s_rate, (unsigned)s_rb_capacity, bytes_to_ms((uint32_t)s_rb_capacity),
           s_dma_frames, dma_ms(), s_threshold, s_lat_on ? 1 : 0, s_buf_on ? 1 : 0);
}

static void print_stat(void)
{
    uint32_t used = rb_used_bytes();
    printf("EVT BUF %lld %" PRIu32 " %.2f %.2f\n",
           (long long)esp_timer_get_time(), used, bytes_to_ms(used), dma_ms());
}

static void handle_command(char *line)
{
    if (!strncmp(line, "PING", 4)) {
        /* Answer with as little work as possible between reading and stamping,
         * because the residual error of the host's clock sync is minRTT/2. */
        int64_t t = esp_timer_get_time();
        char *id = line + 4;
        while (*id == ' ') id++;
        printf("PONG %s %lld\n", id, (long long)t);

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

    } else if (!strncmp(line, "STAT", 4)) {
        print_stat();

    } else if (!strncmp(line, "INFO", 4)) {
        print_info();
    }
}

static void latency_console_task(void *arg)
{
    char cmd[LP_CMD_MAX];
    size_t cmd_len = 0;
    int64_t next_buf = 0;

    /* RX only; ESP_LOG keeps writing through the normal console path. */
    uart_driver_install(UART_NUM_0, 256, 0, 0, NULL, 0);

    ESP_LOGI(LP_TAG, "latency probe ready (rb %.0f ms max, dma %.1f ms)",
             bytes_to_ms((uint32_t)s_rb_capacity), dma_ms());

    while (1) {
        /* Drain measurement events first -- they are the time-critical output. */
        lp_evt_t e;
        while (xQueueReceive(s_evt_q, &e, 0) == pdTRUE) {
            printf("EVT %s %" PRIu32 " %lld %" PRId32 " %" PRIu32 "\n",
                   e.kind == 'I' ? "AIN" : "AOUT",
                   e.seq, (long long)e.t_us, e.peak, e.rb_bytes);
        }

        uint8_t ch;
        int got = uart_read_bytes(UART_NUM_0, &ch, 1, pdMS_TO_TICKS(10));
        if (got == 1) {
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

        if (s_buf_on) {
            int64_t now = esp_timer_get_time();
            if (now >= next_buf) {
                next_buf = now + LP_BUF_PERIOD_MS * 1000;
                print_stat();
            }
        }
    }
}

void latency_probe_init(RingbufHandle_t rb, size_t rb_capacity,
                        int dma_desc_num, int dma_frame_num, uint32_t sample_rate)
{
    s_rb          = rb;
    s_rb_capacity = rb_capacity;
    s_dma_frames  = dma_desc_num * dma_frame_num;
    s_rate        = sample_rate ? sample_rate : 44100;

    s_evt_q = xQueueCreate(LP_EVT_QUEUE_LEN, sizeof(lp_evt_t));
    if (s_evt_q == NULL) {
        ESP_LOGE(LP_TAG, "event queue alloc failed, probe disabled");
        return;
    }

    /* Core 0 alongside the Bluetooth stack, so the I2S writer on core 1 keeps
     * the audio path to itself.  Low priority: reporting must never preempt
     * playback. */
    xTaskCreatePinnedToCore(latency_console_task, "lat_probe", 4096, NULL, 2, NULL, 0);
}
