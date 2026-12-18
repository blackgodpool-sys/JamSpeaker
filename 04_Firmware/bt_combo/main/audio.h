/*
 * audio.h -- A2DP sink -> I2S -> MAX98357A, split out of the original
 * bt_speaker main.c so that the Bluetooth controller and Bluedroid can be
 * brought up once in main.c and shared with the BLE HID side.
 */

#ifndef AUDIO_H
#define AUDIO_H

#include <stdint.h>
#include <stddef.h>
#include <stdbool.h>
#include "esp_err.h"
#include "freertos/FreeRTOS.h"
#include "freertos/ringbuf.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Ringbuffer, I2S channel and writer task.  Call before audio_bt_register. */
esp_err_t audio_init(void);

/* Registers A2DP sink and AVRC on an already-running Bluedroid stack. */
void audio_bt_register(void);

/* Volume is 0..127 to match AVRC absolute volume.  The HID side calls the
 * setter so the buttons and the phone's volume keys drive the same value. */
int  audio_get_volume(void);

/* Test tone straight into the speaker path, replacing the music for a while.
 * mode: 0 off, 1 left only, 2 right only, 3 both in phase, 4 both in opposite
 * phase.  Mode 4 is the one that identifies an amplifier strapped to (L+R)/2:
 * such an amplifier averages the two channels, and two opposite signals average
 * to silence, so it alone goes quiet.  Needs music playing, because the tone is
 * written over the samples on their way to I2S. */
/* A test tone in place of the music, for a few seconds.  level_pct is the
 * amplitude as a percentage of full scale, clamped to 1..100: 25 is the level
 * the speaker-channel checks have always used, while 100 is the heaviest load
 * the amplifiers can be given and is what the supply has to survive -- a
 * continuous sine at full scale draws far more current than music, which only
 * touches full scale on peaks. */
void audio_tone(int mode, int freq_hz, int ms, int level_pct);
const char *audio_tone_name(int mode);
void audio_set_volume(int vol);

/* Transport control, sent back to the source over AVRC.  Works whenever a
 * phone or PC is connected for audio -- the BLE side is not involved. */
void audio_media_play_pause(void);
void audio_media_next(void);
void audio_media_prev(void);
bool audio_is_playing(void);

/* What the phone says is playing, over AVRC: asked for when the remote-control
 * channel comes up and again at every track change, and the position polled
 * once a second while connected.  Strings are UTF-8 as the phone sent them
 * (Thai included), cut short at a character boundary, empty when not known. */
typedef struct {
    char     title[96];
    char     artist[64];
    char     album[64];
    uint32_t length_ms;             /* 0 when the phone has not said */
    uint32_t pos_ms;                /* position at pos_at_us */
    int64_t  pos_at_us;             /* esp_timer time of that position */
    bool     known;                 /* the phone has sent anything about this track */
} audio_track_t;

void audio_get_track(audio_track_t *out);

/* The position now, in ms: the last one the phone reported, run on by the
 * clock while the stream plays, never past the length. */
uint32_t audio_track_position(const audio_track_t *t);

/* Dropout accounting.  Underrun = the writer had nothing to play while the
 * stream was running; overrun = the A2DP callback could not fit its PCM into
 * the ringbuffer.  Both sound identical; only the counters tell them apart. */
uint32_t audio_underrun_count(void);
uint32_t audio_drop_count(void);

/* A stall is the other way a stream goes wrong, and it looks nothing like an
 * underrun once you can see it: the source still reports its stream as running
 * but sends no PCM at all.  Chasing that as if it were a dropout costs real
 * time, so it is counted and reported on its own.  audio_silent_ms() is how
 * long nothing has arrived, 0 when the stream is not running. */
uint32_t audio_stall_count(void);
bool     audio_source_stalled(void);
uint32_t audio_silent_ms(void);

void     audio_reset_counters(void);

/* Pipeline geometry, so latency_probe can turn buffered bytes into ms without
 * a second copy of the constants that could drift out of step. */
RingbufHandle_t audio_ringbuf(void);
size_t          audio_ringbuf_size(void);
int             audio_dma_desc_num(void);
int             audio_dma_frame_num(void);
uint32_t        audio_sample_rate(void);

#ifdef __cplusplus
}
#endif

#endif /* AUDIO_H */
