/*
 * latency_probe.c -- see latency_probe.h for what this measures and why.
 *
 * Serial protocol (UART0, shared with the normal ESP_LOG output; the host
 * ignores any line it does not recognise)
 *
 *   host -> probe
 *     PING <id>              clock sample -- answer as fast as possible
 *     FIRE <count> <gap_ms> [jitter_ms]
 *                            auto-fire N synthetic presses, no GPIO involved.
 *                            Gap is randomised by +/-jitter (default gap/4) so
 *                            shots cannot alias against the connection interval.
 *     STOP                   cancel auto-fire
 *     HOLD <ms>              how long to hold each synthetic key
 *     INFO                   firmware and link state
 *
 *   probe -> host
 *     PONG <id> <t_us>
 *     EVT PRESS <seq> <t_trigger_us> <t_sent_us> <hid_keycode>
 *     EVT REL   <seq> <t_us>
 *     LOG  <text>            "autofire done" ends a run
 *     INFO conn=.. itvl_ms=.. hold=.. poll_ms=.. debounce_ms=..
 */

#include "latency_probe.h"

#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <inttypes.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_timer.h"
#include "esp_log.h"
#include "esp_random.h"
#include "driver/uart.h"
#include "driver/gpio.h"

#define LP_MAX_PINS   8

#define LP_TAG        "lat"
#define LP_CMD_MAX    64

/* HID usage for F13.  hid_dev.h only defines up to F12, and F13 is the useful
 * choice here: every desktop OS delivers it, and nothing is bound to it, so
 * an auto-fire run cannot trip a shortcut or type into the page.
 *
 * Auto-fire walks F13..F24 in a cycle rather than repeating one key, which buys
 * two things.  It makes report loss visible -- a gap in the cycle is a report
 * the host never saw -- and it lets the host pair each keydown with the shot it
 * really belongs to.  Pairing by arrival order instead would mean one lost
 * report shifts every later pairing by one, quietly corrupting the rest of the
 * run instead of costing a single sample. */
#define LP_AUTOFIRE_KEYCODE   104
#define LP_AUTOFIRE_KEYS      12

static lp_send_key_fn   s_send_key   = NULL;
static volatile bool    s_connected  = false;

static volatile uint32_t s_seq       = 0;
static volatile uint32_t s_hold_ms   = 20;

static bool     s_autofire      = false;
static uint32_t s_fire_remaining = 0;
static uint32_t s_fire_gap_ms   = 250;
static uint32_t s_fire_jitter_ms = 60;
static int64_t  s_next_fire_us  = 0;

static int      s_pins[LP_MAX_PINS];
static int      s_pin_count     = 0;
static uint8_t  s_pin_last[LP_MAX_PINS];
static bool     s_pins_watch    = false;

static uint16_t s_itvl_units    = 0;
static uint16_t s_conn_latency  = 0;
static uint16_t s_timeout_units = 0;

/* ------------------------------------------------------------------ */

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

void latency_probe_report_press(int64_t edge_us, int64_t sent_us, uint8_t keycode)
{
    printf("EVT PRESS %" PRIu32 " %lld %lld %u\n",
           ++s_seq, (long long)edge_us, (long long)sent_us, keycode);
}

/* ------------------------------------------------------------------ */

/* Raw pin levels, straight from the GPIO matrix.  Pull-ups are enabled and the
 * buttons pull to ground, so an idle pin reads 1 and a held button reads 0.
 * A pin that never leaves 1 is not wired to the button you think it is;
 * a pin stuck at 0 is shorted or floating into a low. */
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

static void print_info(void)
{
    printf("INFO conn=%d itvl_units=%u itvl_ms=%.2f hold=%" PRIu32
           " poll_ms=%d debounce_ms=%d tick_ms=%d\n",
           s_connected ? 1 : 0, s_itvl_units, s_itvl_units * 1.25f, s_hold_ms,
           /* What the poll loop actually achieves, not what the constant says.
              pdMS_TO_TICKS rounds down, so any period shorter than one tick
              collapses to a single tick -- at 100 Hz that turned a nominal 5 ms
              poll into 10 ms.  Report the real numbers so the measurement is
              interpreted against what the firmware does, not what it claims. */
           (int)(1000 / configTICK_RATE_HZ),
           (int)(pdMS_TO_TICKS(20) * (1000 / configTICK_RATE_HZ)),
           (int)(1000 / configTICK_RATE_HZ));
}

static void autofire_shot(void)
{
    if (s_send_key == NULL) {
        return;
    }
    uint8_t keycode = LP_AUTOFIRE_KEYCODE + (uint8_t)(s_seq % LP_AUTOFIRE_KEYS);
    int64_t t_trigger = esp_timer_get_time();

    s_send_key(keycode, true);
    int64_t t_sent = esp_timer_get_time();

    /* Trigger and send are the same instant here by construction: there is no
       GPIO, no debounce and no poll wait, so the gap is pure firmware cost. */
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

static void handle_command(char *line)
{
    if (!strncmp(line, "PING", 4)) {
        int64_t t = esp_timer_get_time();
        char *id = line + 4;
        while (*id == ' ') id++;
        printf("PONG %s %lld\n", id, (long long)t);

    } else if (!strncmp(line, "FIRE", 4)) {
        unsigned int n = 30, gap = 250, jitter = 0;
        int parsed = sscanf(line + 4, "%u %u %u", &n, &gap, &jitter);
        s_fire_remaining = n;
        s_fire_gap_ms    = gap < 5 ? 5 : gap;
        /* A fixed interval can alias against the BLE connection interval: if
           the gap is a whole multiple of it every shot lands on the same phase
           of the connection event, and the measured spread collapses to something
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

    } else if (!strncmp(line, "INFO", 4)) {
        print_info();
    }
}

static void latency_console_task(void *arg)
{
    char cmd[LP_CMD_MAX];
    size_t cmd_len = 0;

    uart_driver_install(UART_NUM_0, 256, 0, 0, NULL, 0);
    ESP_LOGI(LP_TAG, "latency probe ready (tick=%d ms)", (int)(1000 / configTICK_RATE_HZ));

    while (1) {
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

        if (s_autofire && s_fire_remaining) {
            if (!s_connected) {
                continue;
            }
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
    }
}

void latency_probe_init(lp_send_key_fn send_key, const int *btn_gpios, int btn_count)
{
    s_send_key = send_key;

    s_pin_count = (btn_count > LP_MAX_PINS) ? LP_MAX_PINS : btn_count;
    for (int i = 0; i < s_pin_count; i++) {
        s_pins[i] = btn_gpios[i];
        s_pin_last[i] = 1;
    }

    /* Priority above the button task so a scheduled shot is not delayed by a
       poll cycle, but the stack itself always wins. */
    xTaskCreate(latency_console_task, "lat_probe", 4096, NULL, 6, NULL);
}
