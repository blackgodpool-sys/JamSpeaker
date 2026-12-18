/*
 * latency_probe.h -- instrumentation for measuring this keyboard's input lag
 *
 * The board is both the device under test and the reference clock: it stamps
 * the microsecond a key event starts and reports it over UART0.  The host
 * syncs its own clock to esp_timer across the serial link (PING/PONG), so
 * serial transport delay drops out of the result entirely and the residual
 * error is bounded by half the smallest round trip.
 *
 * Two paths are measured, and the difference between them is the point:
 *
 *   manual button   physical contact ─► debounce ─► poll ─► HID report ─► host
 *                   \_________________________________________/
 *                          everything this firmware controls
 *
 *   auto-fire       (skips GPIO entirely) ─► HID report ─► host
 *                                            \_______________/
 *                                       radio + host stack only
 *
 * Run both and subtract: what is left is exactly what the debounce window and
 * the poll period are costing you, separated from the BLE link.
 *
 * Serial protocol matches the bt_speaker probe, so the same web page drives both.
 */

#ifndef LATENCY_PROBE_H
#define LATENCY_PROBE_H

#include <stdint.h>
#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Sends `keycode` as a HID report, or an empty report when down == false.
 * Provided by main.c because only it knows the current connection id. */
typedef void (*lp_send_key_fn)(uint8_t keycode, bool down);

/* btn_gpios lets the `PINS` command read the button pins directly, without
 * going through debounce or the HID path.  That separates "this pin never
 * changes level" from "this pin works but the key never reaches the host",
 * which are completely different faults with completely different fixes. */
void latency_probe_init(lp_send_key_fn send_key, const int *btn_gpios, int btn_count);

/* Call right after the HID report for a physical button has been queued.
 * edge_us is the timestamp of the first falling edge of that press, i.e. the
 * moment the contact actually closed -- not the moment debounce accepted it. */
void latency_probe_report_press(int64_t edge_us, int64_t sent_us, uint8_t keycode);

/* Track link state so auto-fire refuses to run while disconnected. */
void latency_probe_set_connected(bool connected);

/* Record the negotiated connection interval, which usually dominates the
 * radio half of the measurement.  Units are the raw BLE 1.25 ms steps. */
void latency_probe_note_conn_params(uint16_t itvl_units, uint16_t latency, uint16_t timeout_units);

#ifdef __cplusplus
}
#endif

#endif /* LATENCY_PROBE_H */
