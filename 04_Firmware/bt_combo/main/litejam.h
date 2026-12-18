/*
 * litejam.h -- drive the lights on a Lite Jam guitar from the music.
 *
 * The guitar (embeded-guitar firmware, "Lite Jam RGB 24" and siblings) is a BLE
 * peripheral with a sound-react effect that takes its loudness from outside:
 *
 *   service 0x00EE
 *     EE05  sound-react setup, 9 bytes:
 *           mode (1 bar along the frets, 2 from the centre, 3 waterfall),
 *           brightness 0..100, colour mode (0 rainbow, 1 random, 2 custom),
 *           R G B, inlay R G B
 *     EE06  loudness, 1 byte 0..100, as often as we like (write without response)
 *
 * The speaker is the BLE central here: it scans for a device whose name
 * contains "Lite Jam", connects, writes EE05 once and then EE06 every 50 ms
 * with the level of the music it is playing.
 *
 * Two things only the person holding the guitar can do, and the guitar does
 * not tell us about either:
 *   - double-click its button to put it in BLE mode (logo turns blue);
 *     until then it accepts our writes and silently ignores them;
 *   - it takes one connection at a time, so its phone app cannot be connected.
 *
 * The level is taken after the karaoke stage and before EQ and volume, so the
 * lights follow the music, not the volume knob.
 */

#ifndef LITEJAM_H
#define LITEJAM_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef enum {
    LJ_OFF = 0,            /* not looking for a guitar */
    LJ_SCANNING,           /* looking */
    LJ_CONNECTING,
    LJ_DISCOVERING,        /* connected, finding EE05 / EE06 */
    LJ_STREAMING,          /* sending the level */
    LJ_NO_SERVICE,         /* connected to something without the light service */
} lj_state_t;

typedef struct {
    lj_state_t state;
    bool       enabled;
    uint8_t    mode;        /* 1..3 */
    uint8_t    brightness;  /* 0..100 */
    uint8_t    level;       /* last level sent, 0..100 */
    char       name[24];    /* the guitar's advertised name, "" until found */
    int        rssi;
    uint32_t   sent;        /* EE06 writes since connecting */
    uint32_t   send_fail;
} lj_status_t;

/* Registers the GATT client and the BLE GAP callback.  Call after Bluedroid is
 * enabled.  Starts disabled unless NVS says otherwise. */
void litejam_init(void);

/* Look for a guitar and keep it lit (true), or let it go (false).  Saved. */
void litejam_enable(bool on);

/* Light pattern and brightness; sent to the guitar at once if connected.  Saved. */
void litejam_set_mode(uint8_t mode);
void litejam_set_brightness(uint8_t pct);

void litejam_status(lj_status_t *out);
const char *litejam_state_name(lj_state_t s);

/* From the I2S writer: one block of interleaved stereo.  Cheap -- it only
 * accumulates the energy; the BLE side reads it every 50 ms. */
void litejam_feed(const int16_t *stereo, size_t frames);

/* Console: "LJ" (status), "LJ ON|OFF", "LJ MODE 1..3", "LJ BRIGHT 0..100". */
bool litejam_handle_command(const char *line);

#ifdef __cplusplus
}
#endif

#endif /* LITEJAM_H */
