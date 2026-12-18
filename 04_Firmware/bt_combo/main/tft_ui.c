/* tft_ui.c -- see tft_ui.h. */

#include "tft_ui.h"

#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "nvs.h"

#include "audio.h"
#include "litejam.h"
#include "eq.h"
#include "font_plex.h"
#include "tft.h"
#include "ui_menu.h"

static const char *TAG = "tft_ui";

#define UI_ROTATION   1            /* landscape, pin header on the right */

/* How often the task looks at the touch panel (and at the state): often enough
 * that a drag follows the finger, rarely enough to cost nothing when idle. */
#define POLL_MS       50
#define POLL_TOUCH_MS 20

/* Changes made on the screen go to flash this long after the last touch, so a
 * drag through twenty values is one flash write, not twenty. */
#define SAVE_AFTER_MS 3000

/* The frame is built 8 rows at a time in this buffer and sent while the next
 * strip is composed: 5 KB (it was 16 rows and 10 KB until the 1 Dec RAM squeeze), against 150 KB for a whole frame the board does
 * not have.  Every strip is drawn complete -- background, then everything on
 * top -- so nothing is ever cleared on screen and nothing flickers. */
#define STRIP_ROWS    8

/* Colours as 0xRRGGBB, packed to RGB565 at compile time. */
#define RGB(c) ((uint16_t)((((c) >> 8) & 0xF800) | (((c) >> 5) & 0x07E0) | (((c) >> 3) & 0x001F)))
#define C_BG       RGB(0x0E1B2C)
#define C_HEADER   RGB(0x14263D)
#define C_CARD     RGB(0x17293F)
#define C_SELECT   RGB(0x234570)
#define C_PRESS    RGB(0x30609A)
#define C_TEXT     RGB(0xE8EEF6)
#define C_MUTED    RGB(0x8195AE)
#define C_TRACK    RGB(0x2C4160)
#define C_ACCENT   RGB(0x5CB0F2)
#define C_BOOST    RGB(0x3B8EDB)
#define C_CUT      RGB(0xE0913C)
#define C_TEAL     RGB(0x2EB39F)
#define C_OFF      RGB(0x4A5B70)

static TaskHandle_t s_task;
static uint16_t    *s_strip;        /* big-endian pixels, as the panel takes them */
static int          s_w, s_h;
static int          s_y0, s_rows;   /* the strip being composed */

/* ------------------------------------------------------------------ painting */

/* Everything below draws only the part that falls inside the current strip, so
 * the layout can be written as if for a whole screen and run once per strip. */

static void fill(int x, int y, int w, int h, uint16_t c)
{
    int x1 = x + w, y1 = y + h;
    if (x < 0) x = 0;
    if (x1 > s_w) x1 = s_w;
    if (y < s_y0) y = s_y0;
    if (y1 > s_y0 + s_rows) y1 = s_y0 + s_rows;
    if (x >= x1 || y >= y1) {
        return;
    }
    uint16_t be = __builtin_bswap16(c);
    for (int yy = y; yy < y1; yy++) {
        uint16_t *row = s_strip + (yy - s_y0) * s_w;
        for (int xx = x; xx < x1; xx++) {
            row[xx] = be;
        }
    }
}

/* A triangle w wide and h tall pointing right (or left), one span per row. */
static void triangle(int x, int y, int w, int h, bool right, uint16_t c)
{
    for (int r = 0; r < h; r++) {
        int d    = abs(2 * r - (h - 1));
        int span = w * (h - d) / h;
        fill(right ? x : x + w - span, y + r, span, 1, c);
    }
}

/* fg over whatever is already in the strip, by 4-bit coverage a */
static inline uint16_t blend(uint16_t dst_be, uint16_t fg, int a)
{
    if (a >= 15) {
        return __builtin_bswap16(fg);
    }
    uint16_t d = __builtin_bswap16(dst_be);
    int dr = d >> 11, dg = (d >> 5) & 63, db = d & 31;
    int fr = fg >> 11, fgr = (fg >> 5) & 63, fb = fg & 31;
    int r = dr + (fr - dr) * a / 15;
    int g = dg + (fgr - dg) * a / 15;
    int b = db + (fb - db) * a / 15;
    return __builtin_bswap16((uint16_t)((r << 11) | (g << 5) | b));
}

/* Text is UTF-8: the menu's own labels are ASCII, but song titles and artists
 * come from the phone and are often Thai. */
static uint32_t utf8_next(const char **p)
{
    const uint8_t *s = (const uint8_t *)*p;
    uint32_t cp;
    int extra;
    if (s[0] < 0x80)                { cp = s[0];        extra = 0; }
    else if ((s[0] & 0xE0) == 0xC0) { cp = s[0] & 0x1F; extra = 1; }
    else if ((s[0] & 0xF0) == 0xE0) { cp = s[0] & 0x0F; extra = 2; }
    else if ((s[0] & 0xF8) == 0xF0) { cp = s[0] & 0x07; extra = 3; }
    else                            { *p += 1; return '?'; }
    for (int i = 1; i <= extra; i++) {
        if ((s[i] & 0xC0) != 0x80) {     /* cut short: take what is there */
            *p += i;
            return '?';
        }
        cp = (cp << 6) | (s[i] & 0x3F);
    }
    *p += 1 + extra;
    return cp;
}

/* Anything the font does not have -- Chinese, Japanese, emoji -- shows as '?',
 * so a title is never silently shorter than it is. */
static const font_glyph_t *glyph(const font_t *f, uint32_t cp)
{
    for (int r = 0; r < f->nranges; r++) {
        const font_range_t *rg = &f->ranges[r];
        if (cp >= rg->first && cp < (uint32_t)rg->first + rg->count) {
            return &rg->glyphs[cp - rg->first];
        }
    }
    return (cp == '?') ? NULL : glyph(f, '?');
}

/* Thai marks drawn above a letter.  A tone mark over an upper vowel has to
 * clear it; the font does that with mark-on-mark positioning, which a bitmap
 * font has no room for, so it is done here by lifting the tone mark. */
static bool thai_upper_vowel(uint32_t cp)
{
    return cp == 0x0E31 || (cp >= 0x0E34 && cp <= 0x0E37) || cp == 0x0E47 || cp == 0x0E4D;
}

static bool thai_tone(uint32_t cp)
{
    return cp >= 0x0E48 && cp <= 0x0E4C;
}

static int text_width(const font_t *f, const char *s)
{
    int w = 0;
    while (*s) {
        const font_glyph_t *g = glyph(f, utf8_next(&s));
        w += g ? g->adv : 0;
    }
    return w;
}

/* x is the pen position, base the baseline */
static void text(int x, int base, const font_t *f, uint16_t c, const char *s)
{
    bool upper = false;             /* the current letter already carries an upper vowel */
    while (*s) {
        uint32_t cp = utf8_next(&s);
        const font_glyph_t *g = glyph(f, cp);
        if (!g) {
            continue;
        }
        int lift = 0;
        if (thai_tone(cp) && upper) {
            lift = f->ascent / 4;
        }
        if (g->adv) {
            upper = false;          /* a new letter */
        } else if (thai_upper_vowel(cp)) {
            upper = true;
        }
        int gx0 = x + g->x, gy0 = base + g->y - lift;
        int r0 = s_y0 - gy0, r1 = s_y0 + s_rows - gy0;
        if (r0 < 0) r0 = 0;
        if (r1 > g->h) r1 = g->h;
        int stride = (g->w + 1) / 2;
        for (int r = r0; r < r1; r++) {
            const uint8_t *src = f->bits + g->offset + r * stride;
            uint16_t *row = s_strip + (gy0 + r - s_y0) * s_w;
            for (int col = 0; col < g->w; col++) {
                int sx = gx0 + col;
                int a = (col & 1) ? (src[col >> 1] & 0x0F) : (src[col >> 1] >> 4);
                if (a && sx >= 0 && sx < s_w) {
                    row[sx] = blend(row[sx], c, a);
                }
            }
        }
        x += g->adv;
    }
}

static void text_centre(int cx, int base, const font_t *f, uint16_t c, const char *s)
{
    text(cx - text_width(f, s) / 2, base, f, c, s);
}

static void text_right(int rx, int base, const font_t *f, uint16_t c, const char *s)
{
    text(rx - text_width(f, s), base, f, c, s);
}

/* s shortened to fit max_w px, ending in "..." when it had to be cut.  Cuts
 * only in front of a character that moves the pen, so a Thai letter never
 * loses its vowel or tone mark. */
static void text_fit(char *out, size_t size, const font_t *f, const char *s, int max_w)
{
    if (text_width(f, s) <= max_w) {
        snprintf(out, size, "%s", s);
        return;
    }
    int room = max_w - text_width(f, "...");
    const char *p = s, *cut = s;
    int w = 0;
    while (*p) {
        const char *at = p;
        const font_glyph_t *g = glyph(f, utf8_next(&p));
        int adv = g ? g->adv : 0;
        if (adv) {
            if (w + adv > room) {
                break;
            }
            cut = at;               /* everything before this letter fits */
        }
        w += adv;
        if (!*p) {
            cut = p;
        }
    }
    /* the letter before `cut` keeps the marks that follow it */
    const char *end = cut;
    while (*end) {
        const char *q = end;
        const font_glyph_t *g = glyph(f, utf8_next(&q));
        if (g && g->adv) {
            break;
        }
        end = q;
    }
    size_t n = (size_t)(end - s);
    if (n > size - 4) {
        n = size - 4;
    }
    memcpy(out, s, n);
    memcpy(out + n, "...", 4);
}

/* ------------------------------------------------------------------ widgets */

/* Landscape 320 x 240:
 *
 *   header      0..26    name, unsaved dot, PLAYING/STANDBY, volume
 *   page       28..200   one of three, chosen by the tabs
 *   tabs      202..240   PLAY | EQ | KARAOKE
 *
 * Every control the finger can hit is one row of this table, which both the
 * drawing and the hit test read, so what is drawn and what responds cannot
 * drift apart.  Targets are at least 40 px: a resistive panel calibrated by a
 * fingertip is good to about +/-5 px, and a finger covers ten times that. */

enum { PG_PLAY = 0, PG_EQ, PG_KAR, PG_LIGHT, PG_COUNT, PG_ALL = 0xFF };

enum {
    W_NONE = 0,
    W_HEADER,
    W_TAB_PLAY, W_TAB_EQ, W_TAB_KAR, W_TAB_LIGHT,
    W_PREV, W_PLAY, W_NEXT,
    W_VOL_DN, W_VOL, W_VOL_UP,
    W_BAND0,
    W_BAND_LAST = W_BAND0 + EQ_BAND_COUNT - 1,
    W_PRESET_DN, W_PRESET, W_PRESET_UP, W_EQ_ON,
    W_KAR_OFF, W_KAR_CUT, W_KAR_VOICE,
    W_HQ, W_FAST, W_MIX,
    W_LJ_ON, W_LJ_BAR, W_LJ_CENTRE, W_LJ_FALL, W_LJ_BRIGHT,
};

typedef struct {
    uint8_t page, id;
    int16_t x, y, w, h;
} widget_t;

#define BAND_W        44
#define BAND_X0       6
#define BAND(b)       { PG_EQ, W_BAND0 + (b), BAND_X0 + (b) * BAND_W, 28, BAND_W, 124 }

static const widget_t WIDGETS[] = {
    { PG_ALL,  W_HEADER,      0,   0, 320,  27 },
    /* four tabs since the guitar's lights got a page of their own (5 Dec) */
    { PG_ALL,  W_TAB_PLAY,    0, 202,  79,  38 },
    { PG_ALL,  W_TAB_EQ,     80, 202,  79,  38 },
    { PG_ALL,  W_TAB_KAR,   160, 202,  80,  38 },
    { PG_ALL,  W_TAB_LIGHT, 241, 202,  79,  38 },

    { PG_PLAY, W_PREV,       14, 106,  92,  46 },
    { PG_PLAY, W_PLAY,      114, 106,  92,  46 },
    { PG_PLAY, W_NEXT,      214, 106,  92,  46 },
    { PG_PLAY, W_VOL_DN,     14, 158,  44,  40 },
    { PG_PLAY, W_VOL,        62, 154, 196,  46 },
    { PG_PLAY, W_VOL_UP,    262, 158,  44,  40 },

    BAND(0), BAND(1), BAND(2), BAND(3), BAND(4), BAND(5), BAND(6),
    { PG_EQ,   W_PRESET_DN,   6, 154,  40,  44 },
    { PG_EQ,   W_PRESET,     48, 154, 128,  44 },
    { PG_EQ,   W_PRESET_UP, 178, 154,  40,  44 },
    { PG_EQ,   W_EQ_ON,     226, 154,  88,  44 },

    { PG_KAR,  W_KAR_OFF,    14,  50,  94,  54 },
    { PG_KAR,  W_KAR_CUT,   113,  50,  94,  54 },
    { PG_KAR,  W_KAR_VOICE, 212,  50,  94,  54 },
    { PG_KAR,  W_HQ,         14, 132,  72,  44 },
    { PG_KAR,  W_FAST,       90, 132,  72,  44 },
    { PG_KAR,  W_MIX,       166, 128, 146,  52 },

    { PG_LIGHT, W_LJ_ON,     14,  34, 110,  56 },
    { PG_LIGHT, W_LJ_BAR,    14, 100,  94,  48 },
    { PG_LIGHT, W_LJ_CENTRE,113, 100,  94,  48 },
    { PG_LIGHT, W_LJ_FALL,  212, 100,  94,  48 },
    { PG_LIGHT, W_LJ_BRIGHT, 96, 152, 216,  48 },
};
#define N_WIDGETS (sizeof(WIDGETS) / sizeof(WIDGETS[0]))
_Static_assert(EQ_BAND_COUNT == 7, "the EQ page lays out seven band columns");

static const widget_t *widget(int id)
{
    for (size_t i = 0; i < N_WIDGETS; i++) {
        if (WIDGETS[i].id == id) {
            return &WIDGETS[i];
        }
    }
    return &WIDGETS[0];
}

/* The two sliders: where the track runs, and the range it covers. */
#define VOL_TRACK_X   74
#define VOL_TRACK_W   172
#define VOL_TRACK_Y   176
#define VOL_MAX       127
#define VOL_STEP      8              /* of 0..127, as the W/S buttons did */
#define MIX_TRACK_X   178
#define MIX_TRACK_W   122
#define MIX_TRACK_Y   156
#define LJB_TRACK_X   108
#define LJB_TRACK_W   190
#define LJB_TRACK_Y   176

/* The EQ page's vertical scale: 3 px per dB, so +/-12 dB is 36 px either side. */
#define PX_PER_DB     3
#define BAR_ZERO      94

/* Everything one frame shows.  Zeroed before it is filled, padding included,
 * so two frames of the same state compare equal byte for byte and the task
 * redraws only when something on screen would change. */
typedef struct {
    ui_view_t base;                 /* EQ, volume, playing, unsaved */
    int  page;
    int  pressed;                   /* the control under the finger, or W_NONE */
    int  active_band;               /* the band being touched, or -1 */
    int  drag_vol;                  /* the volume slider while dragged, or -1 */
    int  cal_step;                  /* -1, or the calibration point being asked for */
    bool cal_retry;
    /* now playing, already cut to fit, so each strip does not measure again */
    bool track_known;
    char title[100];
    char artist[100];
    int  pos_s, len_s;              /* whole seconds; len_s 0 when unknown */
    /* the guitar link, filled only on the LIGHT page */
    int  lj_state, lj_mode, lj_bright, lj_level;
    bool lj_on;
    char lj_name[24];
} screen_t;

/* The track block on the PLAY page: title, artist, a progress bar and the
 * times, full width.  No cover picture: decoding one needs RAM the Bluetooth
 * stack cannot spare (decided 1 Dec 2026). */
#define INFO_X        14
#define INFO_W        292

static int  s_page = PG_PLAY;
static int  s_pressed = W_NONE;
static int  s_active_band = -1;
static int  s_drag_vol = -1;
static int  s_drag_bright = -1;     /* the guitar brightness slider while dragged */

/* ------------------------------------------------------------------ drawing */

static int slider_pos(int x, int w, int value, int max)
{
    return x + value * w / max;
}

static void slider(int x, int w, int y, int value, int max, bool on)
{
    int k = slider_pos(x, w, value, max);
    fill(x, y, w, 4, C_TRACK);
    fill(x, y, k - x, 4, on ? C_ACCENT : C_OFF);
    fill(k - 5, y - 9, 10, 22, on ? C_TEXT : C_OFF);
}

static uint16_t box_colour(const screen_t *s, int id, bool on)
{
    return s->pressed == id ? C_PRESS : on ? C_SELECT : C_CARD;
}

static void box(const screen_t *s, int id, bool on)
{
    const widget_t *w = widget(id);
    fill(w->x, w->y, w->w, w->h, box_colour(s, id, on));
}

static int volume_shown(const screen_t *s)
{
    return s->drag_vol >= 0 ? s->drag_vol : s->base.volume;
}

static void draw_header(const screen_t *s)
{
    fill(0, 0, s_w, 26, C_HEADER);
    text(10, 19, &FONT_M, C_TEXT, "JamSpeaker");
    if (s->base.unsaved) {
        /* a change not yet in flash: it goes there 3 s after the last touch */
        fill(10 + text_width(&FONT_M, "JamSpeaker") + 6, 9, 6, 6, C_CUT);
    }
    char vol[16];
    snprintf(vol, sizeof(vol), "VOL %d%%", (volume_shown(s) * 100 + 63) / VOL_MAX);
    text_right(s_w - 10, 18, &FONT_S, C_TEXT, vol);
    int rx = s_w - 10 - text_width(&FONT_S, vol) - 14;
    text_right(rx, 18, &FONT_S, s->base.playing ? C_TEAL : C_MUTED,
               s->base.playing ? "PLAYING" : "STANDBY");
}

static void draw_tabs(const screen_t *s)
{
    static const char *const NAMES[PG_COUNT] = { "PLAY", "EQ", "KARAOKE", "LIGHT" };
    fill(0, 201, s_w, 39, C_BG);
    for (int p = 0; p < PG_COUNT; p++) {
        const widget_t *w = widget(W_TAB_PLAY + p);
        bool on = s->page == p;
        fill(w->x, w->y, w->w, w->h,
             s->pressed == w->id ? C_PRESS : on ? C_SELECT : C_HEADER);
        /* 80 px a tab: KARAOKE does not fit in the large font any more */
        text_centre(w->x + w->w / 2, w->y + 24, &FONT_S, on ? C_ACCENT : C_MUTED, NAMES[p]);
    }
}

static void mmss(char *out, size_t size, int secs)
{
    unsigned u = secs < 0 ? 0u : (unsigned)secs;
    if (u > 99u * 60u + 59u) {
        u = 99u * 60u + 59u;        /* 99:59 at most; also keeps the compiler sure it fits */
    }
    snprintf(out, size, "%u:%02u", u / 60u, u % 60u);
}

static void draw_track(const screen_t *s)
{
    if (!s->track_known) {
        text(INFO_X, 50, &FONT_M, C_MUTED, s->base.playing ? "Playing" : "Nothing playing");
        text(INFO_X, 70, &FONT_S, C_MUTED, "Title and artist come from the phone");
        return;
    }
    text(INFO_X, 50, &FONT_M, C_TEXT, s->title);
    text(INFO_X, 70, &FONT_S, C_MUTED, s->artist);

    int k = s->len_s ? INFO_W * s->pos_s / s->len_s : 0;
    fill(INFO_X, 80, INFO_W, 4, C_TRACK);
    fill(INFO_X, 80, k, 4, C_ACCENT);
    char a[12], b[12];
    mmss(a, sizeof(a), s->pos_s);
    text(INFO_X, 99, &FONT_S, C_TEXT, a);
    if (s->len_s) {
        mmss(b, sizeof(b), s->len_s);
        text_right(INFO_X + INFO_W, 99, &FONT_S, C_MUTED, b);
    }
}

static void draw_play(const screen_t *s)
{
    const ui_view_t *v = &s->base;
    draw_track(s);
    for (int id = W_PREV; id <= W_NEXT; id++) {
        box(s, id, false);
    }
    /* icons, 24 px tall, centred in their buttons */
    const widget_t *p = widget(W_PREV), *pl = widget(W_PLAY), *n = widget(W_NEXT);
    int cy = p->y + p->h / 2 - 12;
    int px = p->x + p->w / 2;
    fill(px - 13, cy, 4, 24, C_TEXT);
    triangle(px - 9, cy, 22, 24, false, C_TEXT);
    int qx = pl->x + pl->w / 2;
    if (v->playing) {
        fill(qx - 10, cy, 7, 24, C_TEXT);
        fill(qx + 3, cy, 7, 24, C_TEXT);
    } else {
        triangle(qx - 9, cy, 22, 24, true, C_TEXT);
    }
    int nx = n->x + n->w / 2;
    triangle(nx - 13, cy, 22, 24, true, C_TEXT);
    fill(nx + 9, cy, 4, 24, C_TEXT);

    /* volume: the percentage is in the header */
    int vol = volume_shown(s);
    const widget_t *dn = widget(W_VOL_DN), *up = widget(W_VOL_UP);
    box(s, W_VOL_DN, false);
    box(s, W_VOL_UP, false);
    int my = dn->y + dn->h / 2;
    fill(dn->x + dn->w / 2 - 9, my - 1, 18, 3, C_TEXT);
    fill(up->x + up->w / 2 - 9, my - 1, 18, 3, C_TEXT);
    fill(up->x + up->w / 2 - 1, my - 9, 3, 18, C_TEXT);
    slider(VOL_TRACK_X, VOL_TRACK_W, VOL_TRACK_Y, vol, VOL_MAX, true);
}

static const char *const BAND_LABELS[EQ_BAND_COUNT] = {
    "100", "200", "400", "800", "1.6k", "3.2k", "6.4k"
};

static void draw_eq(const screen_t *s)
{
    const ui_view_t *v = &s->base;
    for (int b = 0; b < EQ_BAND_COUNT; b++) {
        const widget_t *w = widget(W_BAND0 + b);
        int  cx  = w->x + w->w / 2;
        bool act = s->active_band == b;
        int  g   = v->eq.gain_db[b];

        if (act) {
            fill(w->x + 1, w->y, w->w - 2, w->h, C_SELECT);
        }
        char val[16] = "0";
        if (g) {
            snprintf(val, sizeof(val), "%+d", g);
        }
        text_centre(cx, 46, act ? &FONT_M : &FONT_S, act || g ? C_TEXT : C_MUTED, val);

        fill(cx - 1, BAR_ZERO - 12 * PX_PER_DB - 1, 2, 24 * PX_PER_DB + 3, C_TRACK);
        fill(cx - 9, BAR_ZERO, 18, 1, C_MUTED);
        uint16_t bar = !v->eq.enabled ? C_OFF : g > 0 ? (act ? C_ACCENT : C_BOOST) : C_CUT;
        int h = g * PX_PER_DB;
        if (h > 0) {
            fill(cx - 6, BAR_ZERO - h, 12, h, bar);
        } else if (h < 0) {
            fill(cx - 6, BAR_ZERO + 1, 12, -h, bar);
        }
        text_centre(cx, 148, &FONT_S, act ? C_TEXT : C_MUTED, BAND_LABELS[b]);
    }

    const widget_t *dn = widget(W_PRESET_DN), *pr = widget(W_PRESET), *up = widget(W_PRESET_UP);
    box(s, W_PRESET_DN, false);
    box(s, W_PRESET, false);
    box(s, W_PRESET_UP, false);
    int ay = dn->y + dn->h / 2 - 8;
    triangle(dn->x + dn->w / 2 - 5, ay, 10, 16, false, C_TEXT);
    triangle(up->x + up->w / 2 - 5, ay, 10, 16, true, C_TEXT);
    text(pr->x + 8, pr->y + 15, &FONT_S, C_MUTED, "PRESET");
    text(pr->x + 8, pr->y + 38, &FONT_M, C_TEXT, eq_preset_name((eq_preset_t)v->eq.preset));

    const widget_t *on = widget(W_EQ_ON);
    box(s, W_EQ_ON, false);
    text(on->x + 8, on->y + 15, &FONT_S, C_MUTED, "EQ");
    text(on->x + 8, on->y + 38, &FONT_M, v->eq.enabled ? C_TEAL : C_CUT,
         v->eq.enabled ? "ON" : "OFF");
}

static void draw_kar(const screen_t *s)
{
    static const char *const MAIN[3] = { "OFF", "CUT", "VOICE" };
    static const char *const SUB[3]  = { "normal", "no vocal", "vocal only" };
    const ui_view_t *v = &s->base;
    int  mode = v->eq.karaoke;
    bool live = mode != EQ_KARAOKE_OFF;

    text(14, 42, &FONT_S, C_MUTED, "MODE");
    for (int m = 0; m < 3; m++) {
        const widget_t *w = widget(W_KAR_OFF + m);
        bool sel = mode == m;
        box(s, w->id, sel);
        text_centre(w->x + w->w / 2, w->y + 28, &FONT_M, sel ? C_ACCENT : C_TEXT, MAIN[m]);
        text_centre(w->x + w->w / 2, w->y + 46, &FONT_S, C_MUTED, SUB[m]);
    }

    /* method and amount only mean something while a mode is on */
    uint16_t label = live ? C_MUTED : C_OFF;
    text(14, 124, &FONT_S, label, "METHOD");
    text(170, 124, &FONT_S, label, "AMOUNT");
    char pct[16];
    snprintf(pct, sizeof(pct), "%u%%", (unsigned)v->eq.kar_mix_pct);
    text_right(306, 124, &FONT_S, live ? C_TEXT : C_OFF, pct);
    for (int m = 0; m < 2; m++) {
        int id = m ? W_FAST : W_HQ;
        const widget_t *w = widget(id);
        bool sel = live && v->eq.kar_method == (m ? EQ_KAR_METHOD_FAST : EQ_KAR_METHOD_HQ);
        box(s, id, sel);
        text_centre(w->x + w->w / 2, w->y + 29, &FONT_M,
                    !live ? C_OFF : sel ? C_ACCENT : C_TEXT, m ? "FAST" : "HQ");
    }
    slider(MIX_TRACK_X, MIX_TRACK_W, MIX_TRACK_Y, v->eq.kar_mix_pct, 100, live);

    if (live) {
        char band[48];
        snprintf(band, sizeof(band), "Voice band %u - %u Hz",
                 (unsigned)v->eq.kar_low_hz[mode - 1], (unsigned)v->eq.kar_high_hz[mode - 1]);
        text_centre(s_w / 2, 196, &FONT_S, C_MUTED, band);
    }
}

/* ------------------------------------------------------------------ calibration */

/* The touch controller reports its own raw axes, 0..4095, which may be swapped
 * and reversed against the screen and never quite span it.  Three taps on known
 * points fix that: the first two differ only in screen x, which shows which raw
 * axis follows x and its scale; the first and third differ only in screen y.
 * The result is kept in NVS, so it is done once per screen. */
static const int CAL_PTS[3][2] = { { 24, 24 }, { 296, 24 }, { 24, 216 } };

typedef struct {
    uint8_t ver, swap;
    int16_t xr0, xr1;               /* raw reading at CAL_PTS x[0] and x[1] */
    int16_t yr0, yr1;               /* raw reading at CAL_PTS y[0] and y[2] */
} touch_cal_t;
#define CAL_VER       1
#define CAL_NS        "tft"
#define CAL_KEY       "touch_cal"

static touch_cal_t    s_cal;
static bool           s_have_cal;
static int            s_cal_step = -1;          /* -1: not calibrating */
static int            s_cal_raw[3][2];
static bool           s_cal_retry;
static volatile bool  s_cal_request;
static volatile bool  s_touch_log;

static void cal_load(void)
{
    nvs_handle_t h;
    if (nvs_open(CAL_NS, NVS_READONLY, &h) != ESP_OK) {
        return;
    }
    size_t len = sizeof(s_cal);
    if (nvs_get_blob(h, CAL_KEY, &s_cal, &len) == ESP_OK && len == sizeof(s_cal) &&
        s_cal.ver == CAL_VER && s_cal.xr1 != s_cal.xr0 && s_cal.yr1 != s_cal.yr0) {
        s_have_cal = true;
        ESP_LOGI(TAG, "touch calibration loaded: swap=%d x %d..%d y %d..%d",
                 s_cal.swap, s_cal.xr0, s_cal.xr1, s_cal.yr0, s_cal.yr1);
    }
    nvs_close(h);
}

static void cal_save(void)
{
    nvs_handle_t h;
    esp_err_t err = nvs_open(CAL_NS, NVS_READWRITE, &h);
    if (err == ESP_OK) {
        err = nvs_set_blob(h, CAL_KEY, &s_cal, sizeof(s_cal));
        if (err == ESP_OK) {
            err = nvs_commit(h);
        }
        nvs_close(h);
    }
    if (err != ESP_OK) {
        ESP_LOGW(TAG, "touch calibration not saved: %s", esp_err_to_name(err));
    }
}

static void cal_start(void)
{
    s_cal_step  = 0;
    s_cal_retry = false;
    ESP_LOGI(TAG, "touch calibration: tap the three crosses");
}

/* After the third point.  Rejects a set whose points do not line up the way
   the crosses do -- a tap well off a cross, or a slip of the finger. */
static void cal_finish(void)
{
    int (*r)[2] = s_cal_raw;
    bool swap = abs(r[1][1] - r[0][1]) > abs(r[1][0] - r[0][0]);
    int  a = swap ? 1 : 0, b = swap ? 0 : 1;
    int  dx = r[1][a] - r[0][a], dy = r[2][b] - r[0][b];
    bool ok = abs(dx) > 1200 && abs(dy) > 900 &&
              abs(r[2][a] - r[0][a]) < abs(dx) / 5 &&      /* point 3 straight below 1 */
              abs(r[1][b] - r[0][b]) < abs(dy) / 5;        /* point 2 level with 1 */
    printf("TOUCH cal raw (%d,%d) (%d,%d) (%d,%d) -> swap=%d %s\n",
           r[0][0], r[0][1], r[1][0], r[1][1], r[2][0], r[2][1], swap, ok ? "OK" : "rejected");
    if (!ok) {
        s_cal_step  = 0;
        s_cal_retry = true;
        return;
    }
    s_cal = (touch_cal_t){ CAL_VER, swap, (int16_t)r[0][a], (int16_t)r[1][a],
                           (int16_t)r[0][b], (int16_t)r[2][b] };
    s_have_cal = true;
    s_cal_step = -1;
    cal_save();
}

static void touch_to_screen(int rx, int ry, int *sx, int *sy)
{
    int a = s_cal.swap ? ry : rx, b = s_cal.swap ? rx : ry;
    int x = CAL_PTS[0][0] + (a - s_cal.xr0) * (CAL_PTS[1][0] - CAL_PTS[0][0]) / (s_cal.xr1 - s_cal.xr0);
    int y = CAL_PTS[0][1] + (b - s_cal.yr0) * (CAL_PTS[2][1] - CAL_PTS[0][1]) / (s_cal.yr1 - s_cal.yr0);
    *sx = x < 0 ? 0 : x >= s_w ? s_w - 1 : x;
    *sy = y < 0 ? 0 : y >= s_h ? s_h - 1 : y;
}

static void draw_calibration(const screen_t *s)
{
    int step = s->cal_step;
    for (int i = 0; i < step && i < 3; i++) {
        fill(CAL_PTS[i][0] - 3, CAL_PTS[i][1] - 3, 7, 7, C_TEAL);   /* done */
    }
    if (step >= 0 && step < 3) {
        int cx = CAL_PTS[step][0], cy = CAL_PTS[step][1];
        fill(cx - 14, cy, 29, 1, C_ACCENT);
        fill(cx, cy - 14, 1, 29, C_ACCENT);
        fill(cx - 5, cy - 5, 11, 1, C_ACCENT);
        fill(cx - 5, cy + 5, 11, 1, C_ACCENT);
        fill(cx - 5, cy - 5, 1, 11, C_ACCENT);
        fill(cx + 5, cy - 5, 1, 11, C_ACCENT);
    }
    char n[] = "1 / 3";
    n[0] = (char)('1' + (step < 0 ? 0 : step > 2 ? 2 : step));
    text_centre(s_w / 2, 110, &FONT_M, C_TEXT, "Touch calibration");
    text_centre(s_w / 2, 136, &FONT_S, s->cal_retry ? C_CUT : C_MUTED,
                s->cal_retry ? "Those did not line up - once more"
                             : "Tap the centre of the cross");
    text_centre(s_w / 2, 160, &FONT_S, C_ACCENT, n);
}

static void draw_light(const screen_t *s)
{
    static const char *const MAIN[3] = { "BAR", "CENTRE", "FALL" };
    static const char *const SUB[3]  = { "along the frets", "from the middle", "waterfall" };
    bool on = s->lj_on;

    /* on / off */
    const widget_t *t = widget(W_LJ_ON);
    box(s, W_LJ_ON, on);
    text(t->x + 10, t->y + 20, &FONT_S, C_MUTED, "GUITAR LIGHTS");
    text(t->x + 10, t->y + 46, &FONT_M, on ? C_TEAL : C_TEXT, on ? "ON" : "OFF");

    /* what the link is doing, in words a player can act on */
    const char *l1 = "Off", *l2 = "Tap ON to find the guitar";
    uint16_t c1 = C_MUTED;
    switch ((lj_state_t)s->lj_state) {
    case LJ_SCANNING:    l1 = "Looking for the guitar..."; l2 = "Guitar on and nearby?"; c1 = C_ACCENT; break;
    case LJ_CONNECTING:  l1 = "Connecting...";  l2 = s->lj_name; c1 = C_ACCENT; break;
    case LJ_DISCOVERING: l1 = "Connected";      l2 = s->lj_name; c1 = C_ACCENT; break;
    case LJ_STREAMING:   l1 = s->lj_name;       l2 = "Still? Double-click guitar"; c1 = C_TEAL; break;
    case LJ_NO_SERVICE:  l1 = "Not a Lite Jam light"; l2 = "Looking again..."; c1 = C_CUT; break;
    default: break;
    }
    text(134, 54, &FONT_S, c1, l1);
    text(134, 74, &FONT_S, C_MUTED, l2);
    /* the level being sent, so it is visible that the music reaches the link */
    fill(134, 82, 172, 4, C_TRACK);
    if (s->lj_state == LJ_STREAMING) {
        fill(134, 82, 172 * s->lj_level / 100, 4, C_TEAL);
    }

    /* pattern */
    for (int m = 0; m < 3; m++) {
        const widget_t *w = widget(W_LJ_BAR + m);
        bool sel = s->lj_mode == m + 1;
        box(s, w->id, sel);
        text_centre(w->x + w->w / 2, w->y + 24, &FONT_M, sel ? C_ACCENT : C_TEXT, MAIN[m]);
        text_centre(w->x + w->w / 2, w->y + 41, &FONT_S, C_MUTED, SUB[m]);
    }

    /* brightness */
    char pct[16];
    snprintf(pct, sizeof(pct), "%d%%", s->lj_bright);
    text(14, 172, &FONT_S, C_MUTED, "BRIGHTNESS");
    text(14, 192, &FONT_M, C_TEXT, pct);
    slider(LJB_TRACK_X, LJB_TRACK_W, LJB_TRACK_Y, s->lj_bright, 100, true);
}

static void layout(const screen_t *s)
{
    if (s->cal_step >= 0) {
        draw_calibration(s);
        return;
    }
    draw_header(s);
    switch (s->page) {
    case PG_PLAY: draw_play(s); break;
    case PG_EQ:   draw_eq(s);   break;
    case PG_KAR:  draw_kar(s);  break;
    default:      draw_light(s); break;
    }
    draw_tabs(s);
}

/* lock held */
static void draw_frame(const screen_t *s)
{
    if (!s_strip) {
        s_strip = heap_caps_malloc((size_t)s_w * STRIP_ROWS * 2, MALLOC_CAP_DMA);
        if (!s_strip) {
            ESP_LOGE(TAG, "no memory for the strip buffer");
            return;
        }
    }
    tft_frame_begin();
    for (s_y0 = 0; s_y0 < s_h; s_y0 += STRIP_ROWS) {
        s_rows = (s_h - s_y0 < STRIP_ROWS) ? s_h - s_y0 : STRIP_ROWS;
        fill(0, s_y0, s_w, s_rows, C_BG);
        layout(s);
        tft_frame_write(s_strip, (size_t)s_w * s_rows * 2, s_y0 + s_rows >= s_h);
    }
}

/* ------------------------------------------------------------------ touch */

/* What a finger does:
 *   buttons (tabs, transport, presets, modes)  act when it lifts, still on them
 *   volume - / +    act at once, then repeat while held
 *   sliders         follow the finger from the moment it lands
 *   a band column   selects on landing; moving up or down by more than a few
 *                   pixels then sets the gain to the finger's height, on the
 *                   scale the bar is drawn on -- a tap never moves a band
 *   the header      held for 4 s: calibrate the touch again */
#define DRAG_START_PX   8
#define REPEAT_FIRST_MS 500
#define REPEAT_MS       150
#define VOL_SEND_MS     80             /* AVRC volume is a round trip; not faster */
#define RECAL_HOLD_MS   4000

static struct {
    bool       down, ignore, dragging;
    int        x, y, y0;
    int        target, last_val;
    TickType_t t_down, t_next;
    int        hits, misses;
    int        n, sx, sy;           /* calibration: raw sums while pressed */
} g;

static TickType_t s_last_touch;
static bool       s_touch_dirty;    /* EQ changed from the screen, not yet saved */
static TickType_t s_vol_sent_at;

/* The control under the point, or failing that the nearest one within
 * HIT_SLOP px.  On 1 Dec, 7 of 49 presses landed in the few pixels between two
 * controls -- mostly between the preset arrows and the tabs -- and did nothing;
 * a finger that close to a control meant that control. */
#define HIT_SLOP 12

static int hit(int x, int y)
{
    int best = W_NONE, best_d = HIT_SLOP * HIT_SLOP + 1;
    for (size_t i = 0; i < N_WIDGETS; i++) {
        const widget_t *w = &WIDGETS[i];
        if (w->page != PG_ALL && w->page != s_page) {
            continue;
        }
        int dx = x < w->x ? w->x - x : x >= w->x + w->w ? x - (w->x + w->w - 1) : 0;
        int dy = y < w->y ? w->y - y : y >= w->y + w->h ? y - (w->y + w->h - 1) : 0;
        int d  = dx * dx + dy * dy;
        if (d == 0) {
            return w->id;
        }
        if (d < best_d) {
            best_d = d;
            best = w->id;
        }
    }
    return best;
}

static int clampi(int v, int lo, int hi)
{
    return v < lo ? lo : v > hi ? hi : v;
}

static bool karaoke_on(void)
{
    eq_settings_t e;
    eq_get(&e);
    return e.karaoke != EQ_KARAOKE_OFF;
}

static void vol_step(int dir)
{
    audio_set_volume(clampi(audio_get_volume() + dir * VOL_STEP, 0, VOL_MAX));
}

/* sliders and band drags, every sample while the finger is down */
static void track(int x, int y, bool first)
{
    TickType_t now = xTaskGetTickCount();
    if (g.target == W_VOL) {
        int v = clampi((x - VOL_TRACK_X) * VOL_MAX / VOL_TRACK_W, 0, VOL_MAX);
        s_drag_vol = v;
        if (v != g.last_val && (first || now - s_vol_sent_at >= pdMS_TO_TICKS(VOL_SEND_MS))) {
            audio_set_volume(v);
            g.last_val = v;
            s_vol_sent_at = now;
        }
    } else if (g.target == W_LJ_BRIGHT) {
        s_drag_bright = clampi((x - LJB_TRACK_X) * 100 / LJB_TRACK_W, 0, 100);
    } else if (g.target == W_MIX) {
        if (!karaoke_on()) {
            return;
        }
        int v = clampi((x - MIX_TRACK_X) * 100 / MIX_TRACK_W, 0, 100);
        if (v != g.last_val) {
            eq_set_kar_mix(v);
            g.last_val = v;
            s_touch_dirty = true;
        }
    } else if (g.target >= W_BAND0 && g.target <= W_BAND_LAST) {
        if (!g.dragging && abs(y - g.y0) > DRAG_START_PX) {
            g.dragging = true;
        }
        if (g.dragging) {
            int off = BAR_ZERO - y;
            int db  = (off >= 0 ? off + PX_PER_DB / 2 : off - PX_PER_DB / 2) / PX_PER_DB;
            db = clampi(db, EQ_GAIN_MIN_DB, EQ_GAIN_MAX_DB);
            if (db != g.last_val) {
                eq_set_band((eq_band_t)(g.target - W_BAND0), db);
                g.last_val = db;
                s_touch_dirty = true;
            }
        }
    } else if (g.target == W_VOL_DN || g.target == W_VOL_UP) {
        if (first || now >= g.t_next) {
            vol_step(g.target == W_VOL_UP ? +1 : -1);
            g.t_next = now + pdMS_TO_TICKS(first ? REPEAT_FIRST_MS : REPEAT_MS);
        }
    } else if (g.target == W_HEADER) {
        if (now - g.t_down >= pdMS_TO_TICKS(RECAL_HOLD_MS)) {
            cal_start();
            g.ignore = true;        /* this press started it; do not count it */
        }
    }
}

/* buttons, when the finger lifts on the control it landed on */
static void activate(int id)
{
    eq_settings_t e;
    eq_get(&e);
    bool live = e.karaoke != EQ_KARAOKE_OFF;
    switch (id) {
    case W_TAB_PLAY:  s_page = PG_PLAY;                    break;
    case W_TAB_EQ:    s_page = PG_EQ;                      break;
    case W_TAB_KAR:   s_page = PG_KAR;                     break;
    case W_TAB_LIGHT: s_page = PG_LIGHT;                   break;
    case W_LJ_ON: {
        lj_status_t ls;
        litejam_status(&ls);
        litejam_enable(!ls.enabled);
        break;
    }
    case W_LJ_BAR:    litejam_set_mode(1);                 break;
    case W_LJ_CENTRE: litejam_set_mode(2);                 break;
    case W_LJ_FALL:   litejam_set_mode(3);                 break;
    case W_PREV:      audio_media_prev();                  break;
    case W_PLAY:      audio_media_play_pause();            break;
    case W_NEXT:      audio_media_next();                  break;
    case W_PRESET_DN: eq_cycle_preset(-1);  s_touch_dirty = true; break;
    case W_PRESET:
    case W_PRESET_UP: eq_cycle_preset(+1);  s_touch_dirty = true; break;
    case W_EQ_ON:     eq_set_enabled(!e.enabled); s_touch_dirty = true; break;
    case W_KAR_OFF:   eq_set_karaoke(EQ_KARAOKE_OFF);        s_touch_dirty = true; break;
    case W_KAR_CUT:   eq_set_karaoke(EQ_KARAOKE_CUT_VOCAL);  s_touch_dirty = true; break;
    case W_KAR_VOICE: eq_set_karaoke(EQ_KARAOKE_ONLY_VOCAL); s_touch_dirty = true; break;
    case W_HQ:
        if (live) { eq_set_kar_method(EQ_KAR_METHOD_HQ);   s_touch_dirty = true; }
        break;
    case W_FAST:
        if (live) { eq_set_kar_method(EQ_KAR_METHOD_FAST); s_touch_dirty = true; }
        break;
    default:
        break;
    }
}

static bool is_button(int id)
{
    return id != W_NONE && id != W_HEADER && id != W_VOL && id != W_MIX && id != W_LJ_BRIGHT &&
           !(id >= W_BAND0 && id <= W_BAND_LAST);
}

static void touch_down(int x, int y, const tft_touch_t *t)
{
    g.down = true;
    g.ignore = false;
    g.dragging = false;
    g.y0 = y;
    g.target = hit(x, y);
    g.last_val = INT_MIN;
    g.t_down = xTaskGetTickCount();
    if (s_touch_log) {
        printf("TOUCH down %d %d raw %d %d z1=%d widget=%d\n", x, y, t->x, t->y, t->z1, g.target);
    }
    if (is_button(g.target)) {
        s_pressed = g.target;
    }
    if (g.target >= W_BAND0 && g.target <= W_BAND_LAST) {
        s_active_band = g.target - W_BAND0;
    }
    track(x, y, true);
}

static void touch_up(void)
{
    g.down = false;
    s_pressed = W_NONE;
    s_active_band = -1;
    if (s_drag_vol >= 0) {
        if (s_drag_vol != g.last_val) {
            audio_set_volume(s_drag_vol);   /* the last position always goes out */
        }
        s_drag_vol = -1;
    }
    if (s_drag_bright >= 0) {
        /* saved once, on release: each change is an NVS write */
        litejam_set_brightness((uint8_t)s_drag_bright);
        s_drag_bright = -1;
    }
    if (g.ignore) {
        g.ignore = false;
        return;
    }
    if (s_touch_log) {
        printf("TOUCH up %d %d widget=%d%s\n", g.x, g.y, g.target, g.dragging ? " drag" : "");
    }
    if (is_button(g.target) && g.target != W_VOL_DN && g.target != W_VOL_UP &&
        hit(g.x, g.y) == g.target) {
        activate(g.target);
    }
}

static void cal_release(void)
{
    g.down = false;
    if (g.ignore) {
        g.ignore = false;
        return;
    }
    int n = g.n - 2;                /* the first two samples are the landing */
    if (n >= 3) {
        s_cal_raw[s_cal_step][0] = g.sx / n;
        s_cal_raw[s_cal_step][1] = g.sy / n;
        if (++s_cal_step == 3) {
            cal_finish();
        }
    }
}

static void handle_touch(const tft_touch_t *t)
{
    if (!t->pressed) {
        g.hits = 0;
        if (g.down && ++g.misses >= 2) {        /* two misses in a row: lifted */
            if (s_cal_step >= 0) {
                cal_release();
            } else {
                touch_up();
            }
        }
        return;
    }
    g.misses = 0;
    if (!g.down && ++g.hits < 2) {              /* two hits in a row: landed */
        return;
    }
    s_last_touch = xTaskGetTickCount();

    if (s_cal_step >= 0) {
        if (!g.down) {
            g.down = true;
            g.n = g.sx = g.sy = 0;
        }
        if (!g.ignore && ++g.n > 2) {
            g.sx += t->x;
            g.sy += t->y;
        }
        return;
    }
    if (!s_have_cal) {
        /* no calibration yet, so this touch cannot be placed: calibrate first,
           and let this press go without acting on it */
        if (!g.down) {
            g.down = g.ignore = true;
            cal_start();
        }
        return;
    }

    int x, y;
    touch_to_screen(t->x, t->y, &x, &y);
    g.x = x;
    g.y = y;
    if (!g.down) {
        touch_down(x, y, t);
        return;
    }
    if (g.ignore) {
        return;
    }
    /* a button shows pressed only while the finger is still on it */
    if (is_button(g.target)) {
        s_pressed = hit(x, y) == g.target ? g.target : W_NONE;
    }
    track(x, y, false);
}

/* One flash write a few seconds after the last change made on the screen. */
static void autosave(void)
{
    if (!s_touch_dirty || g.down ||
        xTaskGetTickCount() - s_last_touch < pdMS_TO_TICKS(SAVE_AFTER_MS)) {
        return;
    }
    s_touch_dirty = false;
    if (eq_dirty()) {
        esp_err_t err = eq_save();
        ESP_LOGI(TAG, "settings from the screen saved: %s", esp_err_to_name(err));
    }
}

/* ------------------------------------------------------------------ task */

static void on_menu_change(const ui_view_t *v)
{
    (void)v;                        /* called with the menu's lock held: just wake */
    tft_ui_poke();
}

static void build(screen_t *s)
{
    memset(s, 0, sizeof(*s));
    ui_menu_view(&s->base);
    s->page        = s_page;
    s->pressed     = s_pressed;
    s->active_band = s_active_band;
    s->drag_vol    = s_drag_vol;
    s->cal_step    = s_cal_step;
    s->cal_retry   = s_cal_retry;

    if (s_page == PG_LIGHT) {
        lj_status_t ls;
        litejam_status(&ls);
        s->lj_state  = ls.state;
        s->lj_on     = ls.enabled;
        s->lj_mode   = ls.mode;
        s->lj_bright = s_drag_bright >= 0 ? s_drag_bright : ls.brightness;
        /* in steps of 5, or the page would redraw at 20 Hz for a level bar */
        s->lj_level  = ls.level / 5 * 5;
        snprintf(s->lj_name, sizeof(s->lj_name), "%s", ls.name);
    }

    /* Only the PLAY page shows the track, and its clock ticks every second;
       leaving it out elsewhere keeps the other pages from redrawing for it. */
    if (s_page == PG_PLAY) {
        static audio_track_t t;     /* static: 240 bytes this task's stack can spare less */
        audio_get_track(&t);
        s->track_known = t.known && (t.title[0] || t.artist[0]);
        if (s->track_known) {
            char who[132];
            if (t.artist[0] && t.album[0]) {
                snprintf(who, sizeof(who), "%s - %s", t.artist, t.album);
            } else {
                snprintf(who, sizeof(who), "%s", t.artist[0] ? t.artist : t.album);
            }
            text_fit(s->title, sizeof(s->title), &FONT_M, t.title[0] ? t.title : "Unknown title", INFO_W);
            text_fit(s->artist, sizeof(s->artist), &FONT_S, who, INFO_W);
            s->len_s = (int)(t.length_ms / 1000);
            s->pos_s = (int)(audio_track_position(&t) / 1000);
        }
    }
}

static void ui_task(void *arg)
{
    (void)arg;
    screen_t shown, now;
    bool have = false;
    cal_load();
    for (;;) {
        ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(g.down ? POLL_TOUCH_MS : POLL_MS));
        if (tft_held()) {
            have = false;           /* a test pattern is up: redraw all on return */
            g.down = false;
            continue;
        }
        if (s_cal_request) {
            s_cal_request = false;
            cal_start();
        }
        build(&now);
        if (!tft_lock(pdMS_TO_TICKS(50))) {
            continue;
        }
        bool fresh = tft_prepare(UI_ROTATION, &s_w, &s_h);
        if (fresh || !have || memcmp(&now, &shown, sizeof(now)) != 0) {
            int64_t t0 = esp_log_timestamp();
            draw_frame(&now);
            if (!have) {
                ESP_LOGI(TAG, "frame %dx%d drawn in %u ms", s_w, s_h,
                         (unsigned)(esp_log_timestamp() - t0));
            }
            shown = now;
            have = true;
        }
        tft_touch_t t;
        bool got = tft_touch_read(&t);
        tft_unlock();
        /* acted on with the panel unlocked: AVRC calls wait on the phone and a
           save writes flash, and the console should not have to wait for those */
        if (got) {
            handle_touch(&t);       /* shown on the next pass, 20 ms on */
        }
        autosave();
    }
}

void tft_ui_poke(void)
{
    if (s_task) {
        xTaskNotifyGive(s_task);
    }
}

void tft_ui_calibrate(void)
{
    s_cal_request = true;
    tft_ui_poke();
}

void tft_ui_touch_log(bool on)
{
    s_touch_log = on;
}

void tft_ui_start(void)
{
    tft_init();
    /* Core 0, low priority: the I2S writer and the vocal cut own core 1, and the
     * Bluetooth stack on core 0 must always be able to pre-empt a frame. */
    xTaskCreatePinnedToCore(ui_task, "tft_ui", 5120, NULL, 2, &s_task, 0);
    ui_menu_set_renderer(on_menu_change);
}
