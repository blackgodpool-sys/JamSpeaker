/*
 * ui_menu.h -- what the five buttons do, as a small state machine that knows
 * nothing about GPIO and nothing about any particular screen.
 *
 * Playback mode (the default, same as before the menu existed)
 *   W  volume +          S  volume -
 *   A  previous track    D  next track
 *   E  play / pause      hold E  open the EQ menu
 *
 * EQ menu
 *   A / D   choose: 100 Hz -> 200 -> 400 -> 800 -> 1600 -> 3200 -> 6400 ->
 *           preset -> karaoke -> eq on/off
 *   W / S   change the chosen item (bands move 1 dB per press)
 *   E       close and save            hold E  reset the chosen item
 *   the menu also closes and saves by itself after 10 s without a press
 *
 * Every change prints a key=value line on the serial port, which the test tools
 * read, and also calls the renderer set with ui_menu_set_renderer() -- the TFT
 * menu (tft_ui.c) uses it to wake its drawing task.
 *
 * Every physical press still sends its HID report and its latency timestamp
 * exactly as before, whichever mode the menu is in, so measurement runs stay
 * comparable with the earlier ones.
 */

#ifndef UI_MENU_H
#define UI_MENU_H

#include <stdbool.h>
#include "eq.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    UI_KEY_UP = 0,      /* W */
    UI_KEY_DOWN,        /* S */
    UI_KEY_LEFT,        /* A */
    UI_KEY_RIGHT,       /* D */
    UI_KEY_OK,          /* E, short press (acts on release) */
    UI_KEY_OK_LONG,     /* E, held */
} ui_key_t;

typedef enum {
    UI_MODE_PLAYBACK = 0,
    UI_MODE_EQ,
} ui_mode_t;

/* The first EQ_BAND_COUNT items are the EQ bands and share their numbering with
 * eq_band_t, so a band item can be cast straight to a band; ui_menu.c checks it.
 * Widening the EQ from three bands to seven therefore widens this menu too:
 * six items became ten. */
typedef enum {
    UI_ITEM_BAND_FIRST = 0,                     /* 100 Hz */
    UI_ITEM_BAND_LAST  = EQ_BAND_COUNT - 1,     /* 6400 Hz */
    UI_ITEM_PRESET     = EQ_BAND_COUNT,
    UI_ITEM_KARAOKE,
    UI_ITEM_ENABLE,
    UI_ITEM_COUNT
} ui_item_t;

/* Everything a screen needs to draw one frame. */
typedef struct {
    ui_mode_t     mode;
    ui_item_t     selected;         /* meaningful in UI_MODE_EQ */
    eq_settings_t eq;
    float         peak_db;          /* highest boost in the response */
    int           volume;           /* 0..127 */
    bool          playing;
    bool          unsaved;
} ui_view_t;

typedef void (*ui_render_fn)(const ui_view_t *view);

/* Call before the button task starts. */
void        ui_menu_init(void);

/* A second renderer called after every change, e.g. to wake the TFT task.  The
 * serial line is printed either way, because test tools read it.  It runs with
 * the menu's lock held, so it must return quickly; NULL removes it. */
void        ui_menu_set_renderer(ui_render_fn fn);

/* Everything a screen needs, built under the menu's lock.  For changes that do
 * not come through the buttons -- phone volume, EQ commands on the console. */
void        ui_menu_view(ui_view_t *out);

/* From the button task, or from the BTN serial command.  May block for a few
 * tens of milliseconds (AVRC commands, saving to flash). */
void        ui_menu_key(ui_key_t key);

/* From the touch screen (tft_ui.c).  Each opens the EQ menu if it is closed,
 * selects the item, and counts as a press for the idle close:
 *   select    -- just select it (a finger landing on a band or a card)
 *   set_gain  -- set a band to an absolute gain (a finger dragging a band)
 *   activate  -- what W does to it: next preset, next karaoke mode, EQ on/off */
void        ui_menu_select(ui_item_t item);
void        ui_menu_set_gain(ui_item_t band, int gain_db);
void        ui_menu_activate(ui_item_t item);

/* Call regularly (every button poll is fine); closes an idle menu. */
void        ui_menu_tick(void);

ui_mode_t   ui_menu_mode(void);
const char *ui_item_name(ui_item_t item);

/* Console: "BTN W|S|A|D|E|EL" presses a button in software (menu only -- no
 * HID report, no timestamp), "UI" redraws.  Returns false for other lines. */
bool        ui_menu_handle_command(const char *line);

#ifdef __cplusplus
}
#endif

#endif /* UI_MENU_H */
