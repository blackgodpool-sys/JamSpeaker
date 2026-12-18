/* ui_menu.c -- see ui_menu.h for the key map. */

#include "ui_menu.h"

#include <stdio.h>
#include <string.h>
#include <strings.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/semphr.h"
#include "esp_log.h"

#include "audio.h"

#define TAG               "ui"
#define UI_MENU_IDLE_MS   10000
#define UI_VOLUME_STEP    8             /* of the 0..127 AVRC range, as before */

_Static_assert(UI_ITEM_BAND_FIRST == 0 && UI_ITEM_PRESET == (int)EQ_BAND_COUNT,
               "the first menu items must line up with the EQ bands");

/* Only the items after the bands need names of their own: a band item is named
   by eq_band_name(), so the two lists can never drift apart. */
static const char *const TAIL_NAMES[] = { "preset", "karaoke", "eq" };
_Static_assert(UI_ITEM_COUNT - EQ_BAND_COUNT ==
               (int)(sizeof(TAIL_NAMES) / sizeof(TAIL_NAMES[0])),
               "every menu item needs a name");

/* Keys arrive from two tasks (buttons, and BTN on the console), so the state
   machine runs under a mutex.  A mutex rather than a critical section because
   the actions block: AVRC waits ~30 ms, saving writes flash. */
static SemaphoreHandle_t s_lock;
static ui_mode_t         s_mode     = UI_MODE_PLAYBACK;
static ui_item_t         s_selected = UI_ITEM_BAND_FIRST;
static TickType_t        s_last_key;
static ui_render_fn      s_render;

/* ------------------------------------------------------------------------ */

static void render_serial(const ui_view_t *v)
{
    /* "+2,+1,0,-1,+1,+2,+2" -- seven numbers read as the shape of the curve, and
       stay one line wide however many bands there turn out to be. */
    char curve[8 * EQ_BAND_COUNT];
    size_t at = 0;
    for (int b = 0; b < EQ_BAND_COUNT && at + 6 < sizeof(curve); b++) {
        at += (size_t)snprintf(curve + at, sizeof(curve) - at, "%s%+d",
                               b ? "," : "", v->eq.gain_db[b]);
    }
    curve[at] = '\0';

    printf("UI mode=%s sel=%s bands=%s preset=%s kar=%s mix=%u eq=%d "
           "peak_db=%.1f vol=%d playing=%d unsaved=%d\n",
           v->mode == UI_MODE_EQ ? "eq" : "playback",
           v->mode == UI_MODE_EQ ? ui_item_name(v->selected) : "-",
           curve, eq_preset_name((eq_preset_t)v->eq.preset),
           eq_karaoke_name((eq_karaoke_t)v->eq.karaoke), v->eq.kar_mix_pct,
           v->eq.enabled ? 1 : 0, v->peak_db, v->volume,
           v->playing ? 1 : 0, v->unsaved ? 1 : 0);
}

/* lock held.  Zeroed first, padding included, so two views of the same state
   compare equal byte for byte -- the TFT redraws only when they do not. */
static void fill_view(ui_view_t *v)
{
    memset(v, 0, sizeof(*v));
    v->mode     = s_mode;
    v->selected = s_selected;
    eq_get(&v->eq);
    v->peak_db  = eq_peak_db();
    v->volume   = audio_get_volume();
    v->playing  = audio_is_playing();
    v->unsaved  = eq_dirty();
}

/* lock held.  The serial line goes out whether or not a screen is attached:
   board_eq_test.py, audio_eq_test.py and the web console all read it. */
static void render(void)
{
    ui_view_t v;
    fill_view(&v);
    render_serial(&v);
    if (s_render) {
        s_render(&v);
    }
}

/* lock held */
static void close_menu(const char *why)
{
    s_mode = UI_MODE_PLAYBACK;
    if (eq_dirty()) {
        esp_err_t err = eq_save();
        ESP_LOGI(TAG, "ปิดเมนู EQ (%s) - บันทึกค่า%s", why,
                 err == ESP_OK ? "แล้ว" : esp_err_to_name(err));
    } else {
        ESP_LOGI(TAG, "ปิดเมนู EQ (%s) - ค่าไม่เปลี่ยน", why);
    }
}

/* lock held */
static void adjust_selected(int direction)
{
    if (s_selected <= UI_ITEM_BAND_LAST) {
        eq_nudge_band((eq_band_t)s_selected, direction * EQ_GAIN_STEP_DB);
        return;
    }
    switch (s_selected) {
    case UI_ITEM_PRESET:
        eq_cycle_preset(direction);
        break;
    case UI_ITEM_KARAOKE:
        eq_cycle_karaoke(direction);
        break;
    case UI_ITEM_ENABLE: {
        eq_settings_t s;
        eq_get(&s);
        eq_set_enabled(!s.enabled);
        break;
    }
    default:
        break;
    }
}

/* lock held */
static void reset_selected(void)
{
    if (s_selected <= UI_ITEM_BAND_LAST) {
        eq_set_band((eq_band_t)s_selected, 0);
        return;
    }
    switch (s_selected) {
    case UI_ITEM_PRESET:
        eq_apply_preset(EQ_PRESET_FLAT);
        break;
    case UI_ITEM_KARAOKE:
        eq_set_karaoke(EQ_KARAOKE_OFF);
        break;
    case UI_ITEM_ENABLE:
        eq_set_enabled(true);
        break;
    default:
        break;
    }
}

/* ------------------------------------------------------------------------ */

void ui_menu_init(void)
{
    if (s_lock == NULL) {
        s_lock = xSemaphoreCreateMutex();
    }
    s_last_key = xTaskGetTickCount();
}

void ui_menu_set_renderer(ui_render_fn fn)
{
    s_render = fn;
}

void ui_menu_view(ui_view_t *out)
{
    if (s_lock == NULL) {
        memset(out, 0, sizeof(*out));
        return;
    }
    xSemaphoreTake(s_lock, portMAX_DELAY);
    fill_view(out);
    xSemaphoreGive(s_lock);
}

/* lock held.  A touch on an item opens the menu on that item, as a hold of E
   followed by A/D would, and counts as a press for the 10 s idle close. */
static void touch_begin(ui_item_t item)
{
    s_last_key = xTaskGetTickCount();
    if (s_mode != UI_MODE_EQ) {
        s_mode = UI_MODE_EQ;
        ESP_LOGI(TAG, "เปิดเมนู EQ จากการแตะจอ");
    }
    s_selected = item;
}

void ui_menu_select(ui_item_t item)
{
    if (s_lock == NULL || (unsigned)item >= UI_ITEM_COUNT) {
        return;
    }
    xSemaphoreTake(s_lock, portMAX_DELAY);
    touch_begin(item);
    render();
    xSemaphoreGive(s_lock);
}

void ui_menu_set_gain(ui_item_t band, int gain_db)
{
    if (s_lock == NULL || (unsigned)band > UI_ITEM_BAND_LAST) {
        return;
    }
    xSemaphoreTake(s_lock, portMAX_DELAY);
    touch_begin(band);
    eq_set_band((eq_band_t)band, gain_db);
    render();
    xSemaphoreGive(s_lock);
}

void ui_menu_activate(ui_item_t item)
{
    if (s_lock == NULL || (unsigned)item >= UI_ITEM_COUNT) {
        return;
    }
    xSemaphoreTake(s_lock, portMAX_DELAY);
    touch_begin(item);
    adjust_selected(+1);
    render();
    xSemaphoreGive(s_lock);
}

void ui_menu_key(ui_key_t key)
{
    if (s_lock == NULL) {
        return;
    }
    xSemaphoreTake(s_lock, portMAX_DELAY);
    s_last_key = xTaskGetTickCount();

    if (s_mode == UI_MODE_PLAYBACK) {
        switch (key) {
        case UI_KEY_UP:      audio_set_volume(audio_get_volume() + UI_VOLUME_STEP); break;
        case UI_KEY_DOWN:    audio_set_volume(audio_get_volume() - UI_VOLUME_STEP); break;
        case UI_KEY_LEFT:    audio_media_prev();       break;
        case UI_KEY_RIGHT:   audio_media_next();       break;
        case UI_KEY_OK:      audio_media_play_pause(); break;
        case UI_KEY_OK_LONG:
            s_mode     = UI_MODE_EQ;
            s_selected = UI_ITEM_BAND_FIRST;
            ESP_LOGI(TAG, "เปิดเมนู EQ - A/D เลือก  W/S ปรับ  E ปิดและบันทึก  กด E ค้าง รีเซ็ตรายการนี้");
            break;
        }
    } else {
        switch (key) {
        case UI_KEY_LEFT:    s_selected = (ui_item_t)((s_selected + UI_ITEM_COUNT - 1) % UI_ITEM_COUNT); break;
        case UI_KEY_RIGHT:   s_selected = (ui_item_t)((s_selected + 1) % UI_ITEM_COUNT);                 break;
        case UI_KEY_UP:      adjust_selected(+1);     break;
        case UI_KEY_DOWN:    adjust_selected(-1);     break;
        case UI_KEY_OK:      close_menu("กด E");      break;
        case UI_KEY_OK_LONG: reset_selected();        break;
        }
    }

    render();
    xSemaphoreGive(s_lock);
}

void ui_menu_tick(void)
{
    /* Cheap unlocked check first -- this runs every 5 ms -- and a proper one
       under the lock only when the menu really looks idle. */
    if (s_lock == NULL || s_mode != UI_MODE_EQ ||
        (xTaskGetTickCount() - s_last_key) < pdMS_TO_TICKS(UI_MENU_IDLE_MS)) {
        return;
    }
    xSemaphoreTake(s_lock, portMAX_DELAY);
    if (s_mode == UI_MODE_EQ &&
        (xTaskGetTickCount() - s_last_key) >= pdMS_TO_TICKS(UI_MENU_IDLE_MS)) {
        close_menu("ไม่มีการกด 10 วินาที");
        render();
    }
    xSemaphoreGive(s_lock);
}

ui_mode_t ui_menu_mode(void)
{
    return s_mode;
}

const char *ui_item_name(ui_item_t item)
{
    if ((unsigned)item >= UI_ITEM_COUNT) {
        return "?";
    }
    return (item <= UI_ITEM_BAND_LAST) ? eq_band_name((eq_band_t)item)
                                       : TAIL_NAMES[item - EQ_BAND_COUNT];
}

bool ui_menu_handle_command(const char *line)
{
    if (strncasecmp(line, "BTN", 3) == 0 && (line[3] == '\0' || line[3] == ' ')) {
        static const struct {
            const char *name;
            ui_key_t    key;
        } MAP[] = {
            { "W", UI_KEY_UP },   { "S", UI_KEY_DOWN }, { "A", UI_KEY_LEFT },
            { "D", UI_KEY_RIGHT }, { "E", UI_KEY_OK },  { "EL", UI_KEY_OK_LONG },
        };
        char name[8] = "";
        sscanf(line + 3, "%7s", name);
        for (size_t i = 0; i < sizeof(MAP) / sizeof(MAP[0]); i++) {
            if (strcasecmp(name, MAP[i].name) == 0) {
                ui_menu_key(MAP[i].key);
                return true;
            }
        }
        printf("LOG usage: BTN W|S|A|D|E|EL   (EL = hold E)\n");
        return true;
    }

    if (strncasecmp(line, "UI", 2) == 0 && (line[2] == '\0' || line[2] == ' ')) {
        if (s_lock != NULL) {
            xSemaphoreTake(s_lock, portMAX_DELAY);
            render();
            xSemaphoreGive(s_lock);
        }
        return true;
    }
    return false;
}
