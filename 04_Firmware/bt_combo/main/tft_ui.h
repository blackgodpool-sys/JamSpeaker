/*
 * tft_ui.h -- the touch screen: the speaker's only control since the five
 * buttons came off on 1 Dec 2026.
 *
 * Landscape, 320 x 240, pin header on the right (rotation 1), three tabs:
 *
 *   PLAY     title, artist - album, progress and times (from the phone over
 *            AVRC, Thai included); previous / play-pause / next; volume
 *   EQ       seven band columns, dragged up or down; preset arrows; EQ on/off
 *   KARAOKE  off / cut / voice; HQ or FAST; amount slider
 *
 * Changes made on the screen are saved to flash 3 s after the last touch.  The
 * touch panel is calibrated once with three crosses (kept in NVS); holding the
 * header for 4 s, or TFT TOUCH CAL on the console, does it again.
 *
 * A task owns the panel: it reads the touch controller every 20-50 ms and
 * redraws -- a whole frame, 74-76 ms -- only when something shown has changed,
 * which also catches changes that never pass through the screen (the phone's
 * volume, EQ commands on the console).
 */

#ifndef TFT_UI_H
#define TFT_UI_H

#include <stdbool.h>

#ifdef __cplusplus
extern "C" {
#endif

/* Starts the drawing task.  Call once at boot, after the menu and the audio
 * are up; harmless with no screen attached. */
void tft_ui_start(void);

/* Ask for a look at the state now rather than at the next tick. */
void tft_ui_poke(void);

/* Touch: start the three-cross calibration (it also starts by itself at the
 * first touch when none is saved), and a console line per press and release. */
void tft_ui_calibrate(void);
void tft_ui_touch_log(bool on);

#ifdef __cplusplus
}
#endif

#endif /* TFT_UI_H */
