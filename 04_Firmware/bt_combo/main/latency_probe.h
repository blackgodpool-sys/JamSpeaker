/*
 * latency_probe.h -- one probe for both halves of the combo firmware.
 *
 * Input lag and audio latency are measured against the same esp_timer clock,
 * so a single PING/PONG sync on the host covers both and the two results are
 * directly comparable rather than being two separate experiments.
 *
 *   input   contact closes ─► debounce ─► poll ─► HID report ─► host keydown
 *   audio   A2DP decode ─► [ringbuffer] ─► i2s write ─► [DMA] ─► DAC
 *
 * Serial protocol (UART0, shared with ESP_LOG; the host ignores lines it does
 * not recognise)
 *
 *   host -> probe
 *     PING <id>              clock sample
 *     FIRE <n> <gap> [jit]   auto-fire n synthetic presses, no GPIO involved
 *     STOP                   cancel auto-fire
 *     HOLD <ms>              how long to hold each synthetic key
 *     PINS [ON|OFF]          raw button levels, or watch them for changes
 *     LAT ON|OFF             audio transient detection
 *     BUF ON|OFF             periodic buffer-depth telemetry
 *     THRESH <counts>        audio onset threshold in raw PCM counts
 *     STAT [RESET]           buffer snapshot; RESET zeroes the dropout counters
 *     PLAY                   toggle play/pause on the source (AVRC)
 *     NEXT | PREV            skip track on the source (AVRC)
 *     VOL <0..127>           set A2DP volume
 *     HIDSTAT                CCCD state -- did the host subscribe to HID reports?
 *     INFO                   link state and pipeline geometry
 *     EQ [ON|OFF]            tone controls; also EQ BASS|MID|TREBLE <dB>,
 *                            EQ PRESET <name>, EQ SAVE, EQ STAT [RESET], EQ TEST,
 *                            EQ SWEEP [points]
 *     KAR [OFF|CUT|VOICE]    karaoke: remove the voice, or keep only the voice;
 *                            also KAR METHOD FAST|HQ, KAR MIX <0..100>,
 *                            KAR BAND <lo> <hi>, KAR SHARP, KAR FLOOR, KAR GAIN,
 *                            KAR STAT, KAR TEST
 *     BLE [SLOW|FAST|ADV ..] how much radio time the BLE side may take
 *     BTN W|S|A|D|E|EL       press a button in software (menu only, no HID report)
 *     UI                     print the menu state
 *
 *   probe -> host
 *     PONG <id> <t_us>
 *     EVT PRESS <seq> <t_trigger_us> <t_sent_us> <hid_keycode>
 *     EVT REL   <seq> <t_us>
 *     EVT AIN   <seq> <t_us> <peak> <rb_bytes>
 *     EVT AOUT  <seq> <t_us> <peak> <rb_bytes>
 *     EVT BUF   <t_us> <rb_bytes> <rb_ms> <dma_ms> <underruns> <overruns>
 *     PINS GPIOn=v ...
 *     INFO key=value ...
 *     EQ on=<0|1> bands=<dB x7, comma separated> preset=<name> kar=<mode> ...
 *     EQTEST ...             self-test rows, then EQTEST RESULT PASS|FAIL n/m
 *     UI mode=<playback|eq> sel=<item> ...
 */

#ifndef LATENCY_PROBE_H
#define LATENCY_PROBE_H

#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef void (*lp_send_key_fn)(uint8_t keycode, bool down);

/* Call after both profiles are registered: the probe reads the pipeline
 * geometry from audio.h and the button pins from ble_hid.h itself, so there is
 * only one copy of those constants and they cannot drift apart. */
void latency_probe_init(lp_send_key_fn send_key);

/* --- input path ------------------------------------------------------ */

/* Call right after the HID report for a physical button has been queued.
 * edge_us is the first falling edge of that press -- the moment the contact
 * actually closed, not the moment debounce accepted it. */
void latency_probe_report_press(int64_t edge_us, int64_t sent_us, uint8_t keycode);

void latency_probe_set_connected(bool connected);
void latency_probe_note_conn_params(uint16_t itvl_units, uint16_t latency, uint16_t timeout_units);

/* --- audio path ------------------------------------------------------ */

/* From the A2DP data callback, with freshly decoded PCM.  Runs in the
 * Bluetooth task: the scan is O(n) over a few hundred bytes and never blocks. */
void latency_probe_on_a2dp_in(const uint8_t *pcm, uint32_t len);

/* From the I2S writer, BEFORE volume scaling, so both detection points see the
 * same amplitude scale. */
void latency_probe_on_i2s_write(const uint8_t *pcm, size_t len);

void latency_probe_set_rate(uint32_t sample_rate);

#ifdef __cplusplus
}
#endif

#endif /* LATENCY_PROBE_H */
