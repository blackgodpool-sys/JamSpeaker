/*
 * tft.h -- the SPI TFT on connector J4, first light.
 *
 * Wiring (hardware doc section 4.7):
 *   SCK D14 · SDI/MOSI D13 · SDO/MISO D23 · CS D22 · DC D4 · RESET D16
 *   touch T_CS D32 (held high here: the touch chip shares MISO) · T_IRQ D34
 *   LED on 3V3 for now, so the backlight is always on.
 *
 * The menu (tft_ui.c) drives the panel from boot.  These console commands are
 * for bring-up and wiring faults; TEST and PIN pause the menu until TFT UI:
 *
 *   TFT ID     reset the panel and read its controller ID through MISO
 *   TFT TEST   bring it up and draw eight colour bars with a corner marker
 *              options: ROT0..ROT3 (quarter turns; odd ones are landscape),
 *              INV (the opposite colour inversion), SLOW (2 MHz), MODE3 (SPI
 *              mode 3), and a chip name (ST7789, ILI9341, ILI9488) to override
 *              what the ID read says
 *   TFT PIN x  hold one signal (CS DC RST SDI SCK) at 3.3 V and the rest at 0 V,
 *              for checking each wire with a multimeter at the panel
 *
 * The panel on this project is a 2.8" 240 x 320 ST7789 with XPT2046 touch, so
 * a test draws for that when the ID cannot be read.
 *
 * The colour bars answer the two questions a new panel always raises: whether
 * red and blue come out swapped (the RGB/BGR bit) and whether the colours are
 * inverted (some controllers start that way).  The white square says which
 * corner is the origin.
 */

#ifndef TFT_H
#define TFT_H

#include <stdbool.h>
#include <stddef.h>

#include "freertos/FreeRTOS.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Handles a console line starting with "TFT".  False for anything else.
 *   TFT UI         put the menu back after a TEST or PIN, which pause it
 *   TFT GAMMA ON|OFF  bring the ST7789 up with or without the panel-maker
 *                  voltage and gamma set (on by default), and redraw the menu
 *   TFT TOUCH      one raw reading of the touch controller, with a hint when the
 *                  numbers say a wire is missing
 *   TFT TOUCH CAL  the three-cross calibration on the screen (it also runs by
 *                  itself at the first touch when none is saved)
 *   TFT TOUCH LOG ON|OFF  a line on the console for every press and release */
bool tft_handle_command(const char *line);

/* --- for the menu (tft_ui.c) ---------------------------------------------- */

/* One reading of the XPT2046 touch controller, raw 12-bit (0..4095).  x and y
 * are the medians of five conversions on the controller's own X and Y axes,
 * which are not the screen's: tft_ui.c calibrates.  z1 and z2 are the pressure
 * readings; pressed is true when they say a finger (or stylus) is down. */
typedef struct {
    int  x, y, z1, z2;
    bool pressed;
} tft_touch_t;

/* Lock held.  False when the bus cannot be brought up. */
bool tft_touch_read(tft_touch_t *t);

/* Creates the lock.  Call once at boot, before the console and the menu. */
void tft_init(void);

/* The menu task and the console both drive the panel; whoever holds the lock
 * owns it.  Every call below needs it held. */
bool tft_lock(TickType_t wait);
void tft_unlock(void);

/* True while a TFT TEST or TFT PIN is on, until TFT UI. */
bool tft_held(void);

/* Brings the panel up at the given rotation unless it already is.  Returns true
 * when it had to, so the caller knows the whole screen must be drawn again. */
bool tft_prepare(int rot, int *w, int *h);

/* One full-screen frame: begin, then the pixels in order, big-endian RGB565,
 * in as many writes as convenient; the last one ends the frame. */
void tft_frame_begin(void);
void tft_frame_write(const void *buf, size_t len, bool last);

#ifdef __cplusplus
}
#endif

#endif /* TFT_H */
