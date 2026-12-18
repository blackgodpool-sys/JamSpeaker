/*
 * ble_hid.h -- BLE HID keyboard, lifted out of ble_hid_wasd so it can run
 * alongside the A2DP sink on one chip.
 *
 * The buttons do two jobs at once here: they are the thing whose input lag we
 * measure, and they are the demo's volume control.  W raises the volume, S
 * lowers it, and every press is still reported to the latency probe, so a demo
 * run and a measurement run are the same run.
 */

#ifndef BLE_HID_H
#define BLE_HID_H

#include <stdint.h>
#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Registers the HID profile on an already-running Bluedroid stack and starts
 * the button task.  Call after esp_bluedroid_enable(). */
void ble_hid_register(void);

/* Sends one keycode as a HID report, or an all-zero report when down is false.
 * Used by the latency probe's auto-fire, which deliberately bypasses the GPIO
 * path so it measures the radio and host stack without the debounce window. */
void ble_hid_send_key(uint8_t keycode, bool down);

/* Button pin list, so the probe's PINS command can read the raw levels. */
/* Told by the audio side when A2DP playback starts and stops.  One radio serves
 * both halves, so while music is playing the BLE side gives way: advertising
 * stops and the live connection is asked for a longer interval.  Buttons keep
 * working -- a longer interval delays a keypress, it does not lose it. */
void ble_hid_audio_active(bool active);

/* "BLE" console commands: BLE (state), BLE SLOW, BLE FAST, BLE ADV ON|OFF.
 * SLOW/FAST override what ble_hid_audio_active() chose, which is what makes it
 * possible to measure the difference without reflashing. */
bool ble_hid_handle_command(const char *line);

int ble_hid_button_gpio(int index);
int ble_hid_button_count(void);

#ifdef __cplusplus
}
#endif

#endif /* BLE_HID_H */
