/*
 * ESP32 Bluetooth Wireless Speaker
 * ---------------------------------
 * A2DP Sink (ลำโพงบลูทูธ) -> I2S -> MAX98357A -> ลำโพง 4 ohm 3W
 *
 * การต่อสาย (โหมด STEREO - MAX98357A สองตัว):
 *   ทั้งสองตัวรับสัญญาณ I2S ชุดเดียวกัน ต่อขนานขาต่อขา
 *
 *   ESP32 GPIO27 (D27) -> LRC  ของทั้งสองตัว
 *   ESP32 GPIO26 (D26) -> BCLK ของทั้งสองตัว
 *   ESP32 GPIO25 (D25) -> DIN  ของทั้งสองตัว
 *   (ย้ายขาเมื่อ 27 พ.ย. 2026 จากเดิม DIN=33 BCLK=25 LRC=26)
 *   ESP32 GND          -> GND  ของทั้งสองตัว   (ต้องต่อร่วมกัน)
 *   5V                 -> VIN  ของทั้งสองตัว
 *   GAIN               -> ปล่อยลอย = 9dB (เหมาะกับลำโพง 4ohm 3W)
 *
 *   สิ่งที่ต่างกันมีแค่ขา SD ซึ่งเป็นตัวเลือกแชนเนล:
 *     ตัวลำโพงซ้าย : SD -> 5V โดยตรง
 *     ตัวลำโพงขวา  : SD -> 5V ผ่านตัวต้านทาน 1 Mohm
 *
 *   ขา SD มี pulldown 100k อยู่ภายในชิป จึงเกิดวงจรแบ่งแรงดันขึ้น
 *   แรงดันที่ขา SD เป็นตัวบอกโหมด (ตาม datasheet MAX98357A):
 *     < 0.16V        = ปิดการทำงาน (shutdown)
 *     0.16V - 0.77V  = แชนเนลขวา       -> 1M ให้ 5 x 100k/1.1M = 0.45V
 *     0.77V - 1.4V   = (L+R)/2
 *     > 1.4V         = แชนเนลซ้าย      -> ต่อตรง 5V
 *
 * ถ้าใช้ MAX98357A ตัวเดียว ให้ตั้ง APP_MONO_DOWNMIX เป็น 1 ด้านล่าง
 */

#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>
#include <math.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/ringbuf.h"

#include "esp_log.h"
#include "esp_err.h"
#include "esp_idf_version.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "nvs_flash.h"
#include "nvs.h"

#include "esp_bt.h"
#include "esp_bt_main.h"
#include "esp_bt_device.h"
#include "esp_gap_bt_api.h"
#include "esp_a2dp_api.h"
#include "esp_avrc_api.h"

#include "driver/i2s_std.h"
#include "driver/gpio.h"

#include "latency_probe.h"
#include "audio.h"
#include "litejam.h"
#include "eq.h"
#include "sep_stft.h"

/* ------------------------------------------------------------------ */
/*                            การตั้งค่า                                */
/* ------------------------------------------------------------------ */

#define BT_DEVICE_NAME      "ESP32 Speaker LEx"   /* ชื่อที่จะเห็นตอนค้นหาบลูทูธ */

/* ย้ายขา I2S เมื่อ 13 ต.ค. 2026 ตามการเดินสายบนบอร์ดใหม่
   ขา 27 ที่ว่างลงถูกใช้เป็นไฟหลังจอ TFT แทนขา 33 */
#define I2S_DOUT_GPIO       GPIO_NUM_25       /* D25 -> DIN  */
#define I2S_BCLK_GPIO       GPIO_NUM_26       /* D26 -> BCLK */
#define I2S_LRCK_GPIO       GPIO_NUM_27       /* D27 -> LRC  */

/* โหมดลำโพง
 *   0 = STEREO : ใช้ MAX98357A สองตัว ต่อ DIN/BCLK/LRC ขาเดียวกันทั้งคู่
 *                ต่างกันแค่ขา SD (ตัวซ้าย SD->5V, ตัวขวา SD->5V ผ่าน R 1M)
 *   1 = MONO   : ใช้ MAX98357A ตัวเดียว รวม L+R ในซอฟต์แวร์ก่อนส่งออก
 *
 * หมายเหตุ: ห้ามตั้งชื่อแมโครขึ้นต้นด้วย CONFIG_ เพราะชนกับ namespace ของ Kconfig
 */
#define APP_MONO_DOWNMIX    0

#define DEFAULT_SAMPLE_RATE 44100
/* 64 KB is 372 ms at 44.1 kHz stereo.  It was half that until a PC was used as
   the source on 2 Nov 2026 and the buffer overflowed 14 to 40 times in every
   40 second run: a phone paces its sending to the playback rate, a PC sends in
   bursts and expects the sink to hold them.
   Cut to 40 KB (232 ms) on 1 Dec 2026, after the TFT menu went in: with 64 KB
   the heap fell to 3 KB while an iPhone connected, the Bluetooth stack could
   not get its 4 KB SDP buffers, and the remote-control channel never came up
   (no play/pause, no phone volume).  A PC source may overflow again; a phone
   paces itself and does not need the room. */
#define RINGBUF_SIZE        (40 * 1024)       /* บัฟเฟอร์เสียงกันสะดุด */
#define WRITE_CHUNK         (1024)            /* ต้องเป็นจำนวนเท่าของ 4 */
#define IDLE_STOP_ROUNDS    5                 /* 5 x 100ms = หยุดคล็อกหลังเงียบ 0.5 วิ */

/* How much has to pile up before the writer starts draining it again.  Without
   this the writer empties the buffer as fast as it arrives and sits at zero,
   so the very next gap in the radio is heard; measured on 2 Nov the buffer ran
   at 0 to 11 ms out of the 372 ms available.  Waiting for a cushion first
   costs that much delay once, at the moment playback starts, and then buys the
   same amount of protection against every gap after it. */
/* 150 ms took a phone from 101 dropouts per 40 s down to 8, and a PC to none.
   The 8 that were left are gaps longer than the cushion plus the DMA buffer,
   so the cushion was raised to 300 ms to see whether they go too.  That is
   53 KB of the 64 KB buffer, leaving only 71 ms of room above it for a source
   that bursts -- watch the overrun counter, not just the underrun one.
   Back to 150 ms (26 KB) with the 40 KB buffer of 1 Dec: 300 ms would not fit. */
#define PREROLL_MS          150
#define PREROLL_BYTES       ((DEFAULT_SAMPLE_RATE * 4 * PREROLL_MS) / 1000)
/* A source that never gets ahead would otherwise hold the writer forever, so
   start anyway once this long has passed with the cushion still short.  It has
   to be comfortably longer than the cushion itself or it would always fire. */
#define PREROLL_GIVEUP_US   (900 * 1000)

/* ความลึกของคิว DMA - แยกออกมาเป็นแมโครเพราะ latency_probe ต้องใช้ค่าเดียวกัน
   ในการแปลงเป็นมิลลิวินาที ถ้าสองที่ไม่ตรงกันตัวเลข latency จะเพี้ยนทันที

   8 x 240 = 1920 เฟรม = 43.5 ms ที่ 44100 Hz
   ลดลงได้ถ้าอยากได้ latency ต่ำ แต่เสี่ยง underrun มากขึ้น */
#define I2S_DMA_DESC_NUM    8
#define I2S_DMA_FRAME_NUM   240

static const char *TAG = "bt_speaker";

/* ------------------------------------------------------------------ */
/*                            สถานะภายใน                               */
/* ------------------------------------------------------------------ */

static i2s_chan_handle_t s_tx_chan      = NULL;
static RingbufHandle_t   s_audio_rb     = NULL;
static volatile uint32_t s_rate_current = DEFAULT_SAMPLE_RATE;
static volatile uint32_t s_rate_request = DEFAULT_SAMPLE_RATE;
static volatile int      s_volume       = 96;   /* 0..127 (AVRC absolute volume) */
static volatile bool     s_playing      = false;
static uint32_t          s_drop_count   = 0;
/* Underrun and overrun are opposite faults with opposite fixes, and both are
   heard as the same stutter.  Counting them separately is the only way to tell
   which one you have: overrun means audio arrives faster than I2S drains it
   (ringbuffer too small, or the writer starved of CPU); underrun means audio
   is not arriving fast enough (radio contention, or the source stalling). */
static uint32_t          s_underrun_count = 0;

/* "Arriving late" and "not arriving at all" are heard the same way and used to
   be counted the same way, which cost an hour on 26 Oct 2026: the source had
   stopped sending while still reporting its stream as STARTED, and the writer
   went on counting an underrun every 100 ms and cycling the I2S clock every
   500 ms, so the logs looked like a board fault rather than a silent source.
   They are separated here: a gap shorter than AUDIO_STALL_US is a real
   underrun, a longer one is a stall and is counted and logged once. */
#define AUDIO_STALL_US   (1000 * 1000)
static volatile bool     s_prerolling     = false;  /* building the cushion */
static volatile int64_t  s_last_data_us   = 0;      /* 0 = nothing has arrived yet */
static uint32_t          s_stall_count    = 0;
static volatile bool     s_stalled        = false;

/* AVRC controller state.  Transport commands go back to whatever is playing on
   the source, so they work with any phone or PC without the BLE side being
   paired at all -- which is what a real Bluetooth speaker does. */
static volatile bool     s_avrc_ct_connected = false;
static volatile bool     s_volume_notify     = false;  /* phone asked to hear about volume changes */
static uint8_t           s_avrc_tl           = 0;
static bool              s_i2s_running  = false;  /* แตะจาก i2s_writer_task เท่านั้น */

/* Now playing.  Written from the Bluedroid callbacks, read by the screen. */
static portMUX_TYPE       s_track_mux = portMUX_INITIALIZER_UNLOCKED;
static audio_track_t      s_track;
static esp_timer_handle_t s_status_timer;

/* Transaction labels: AVRC matches each reply to its request by a 4-bit
   label, so the background requests get labels of their own and the button
   commands cycle through the rest -- one cannot answer for another. */
#define TL_PT_COUNT   12             /* passthrough: 0..11 */
#define TL_META       12
#define TL_RN_CAPS    13
#define TL_RN         14
#define TL_STATUS     15
#define STATUS_POLL_US (1000 * 1000)

/* ------------------------------------------------------------------ */
/*                               I2S                                   */
/* ------------------------------------------------------------------ */

static void i2s_setup(void)
{
    i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_0, I2S_ROLE_MASTER);
    chan_cfg.auto_clear    = true;   /* เคลียร์ DMA เมื่อ underrun เพื่อไม่ให้มีเสียงซ้ำ */
    chan_cfg.dma_desc_num  = I2S_DMA_DESC_NUM;
    chan_cfg.dma_frame_num = I2S_DMA_FRAME_NUM;
    ESP_ERROR_CHECK(i2s_new_channel(&chan_cfg, &s_tx_chan, NULL));

    i2s_std_config_t std_cfg = {
        .clk_cfg  = I2S_STD_CLK_DEFAULT_CONFIG(DEFAULT_SAMPLE_RATE),
        .slot_cfg = I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT,
                                                        I2S_SLOT_MODE_STEREO),
        .gpio_cfg = {
            .mclk = I2S_GPIO_UNUSED,       /* MAX98357A ไม่ต้องใช้ MCLK */
            .bclk = I2S_BCLK_GPIO,
            .ws   = I2S_LRCK_GPIO,
            .dout = I2S_DOUT_GPIO,
            .din  = I2S_GPIO_UNUSED,
            .invert_flags = {
                .mclk_inv = false,
                .bclk_inv = false,
                .ws_inv   = false,
            },
        },
    };
    ESP_ERROR_CHECK(i2s_channel_init_std_mode(s_tx_chan, &std_cfg));

    /* ตั้งใจไม่ enable ตรงนี้ - ปล่อยให้ i2s_writer_task เปิดเมื่อมีข้อมูลจริงเท่านั้น
       ถ้า enable ทิ้งไว้ BCLK/LRC จะวิ่งตลอดเวลา MAX98357A ก็จะตื่นอยู่ตลอด
       และขยายสัญญาณรบกวนออกลำโพงทั้งที่ไม่มีเพลง */
    ESP_LOGI(TAG, "I2S พร้อม: BCLK=%d LRC=%d DIN=%d @ %d Hz",
             I2S_BCLK_GPIO, I2S_LRCK_GPIO, I2S_DOUT_GPIO, DEFAULT_SAMPLE_RATE);
}

/* หยุดคล็อก I2S -> MAX98357A ตรวจไม่พบคล็อกแล้วเข้าโหมด shutdown เอง = เงียบสนิท */
static void i2s_stop(void)
{
    if (s_i2s_running) {
        ESP_ERROR_CHECK(i2s_channel_disable(s_tx_chan));
        s_i2s_running = false;
        ESP_LOGI(TAG, "หยุดคล็อก I2S (แอมป์เข้าโหมดพัก)");
    }
}

static void i2s_start(void)
{
    if (!s_i2s_running) {
        ESP_ERROR_CHECK(i2s_channel_enable(s_tx_chan));
        s_i2s_running = true;
    }
}

static void i2s_apply_sample_rate(uint32_t rate)
{
    i2s_std_clk_config_t clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(rate);
    bool was_running = s_i2s_running;

    i2s_stop();                                  /* reconfig ได้เฉพาะตอนช่องปิดอยู่ */
    ESP_ERROR_CHECK(i2s_channel_reconfig_std_clock(s_tx_chan, &clk_cfg));
    s_rate_current = rate;
    latency_probe_set_rate(rate);     /* byte -> ms ต้องใช้ rate ปัจจุบัน */
    eq_set_sample_rate(rate);         /* filter coefficients depend on the rate */
    sep_set_rate(rate);               /* and which bins the voice band covers */
    if (was_running) {
        i2s_start();
    }
    ESP_LOGI(TAG, "เปลี่ยน sample rate เป็น %" PRIu32 " Hz", rate);
}

/* ------------------------------------------------------------------ */
/*                        ประมวลผลตัวอย่างเสียง                          */
/* ------------------------------------------------------------------ */

/* --- test tone ---------------------------------------------------------- */
static volatile int      s_tone_mode   = 0;
static volatile float    s_tone_amp    = 8000.0f;   /* about 25 % of full scale */
static volatile uint32_t s_tone_left   = 0;      /* frames still to write */
static volatile uint32_t s_tone_done   = 0;      /* frames written so far */
static volatile uint32_t s_tone_freq   = 1000;
static float             s_tone_phase  = 0.0f;

void audio_tone(int mode, int freq_hz, int ms, int level_pct)
{
    if (mode < 0 || mode > 4) {
        mode = 0;
    }
    if (freq_hz < 50)    freq_hz = 50;
    if (freq_hz > 15000) freq_hz = 15000;
    if (ms < 100)        ms = 100;
    if (ms > 30000)      ms = 30000;
    if (level_pct < 1)   level_pct = 1;
    if (level_pct > 100) level_pct = 100;

    s_tone_freq  = (uint32_t)freq_hz;
    s_tone_amp   = 32767.0f * (float)level_pct / 100.0f;
    s_tone_phase = 0.0f;
    s_tone_done  = 0;
    s_tone_left  = (mode == 0) ? 0 : (uint32_t)((uint64_t)ms * s_rate_current / 1000);
    s_tone_mode  = mode;
    ESP_LOGI(TAG, "เสียงทดสอบ: %s %d Hz %d ms ระดับ %d%%",
             audio_tone_name(mode), freq_hz, ms, level_pct);
}

const char *audio_tone_name(int mode)
{
    switch (mode) {
    case 1:  return "ซ้ายเท่านั้น";
    case 2:  return "ขวาเท่านั้น";
    case 3:  return "สองข้างเฟสเดียวกัน";
    case 4:  return "สองข้างกลับเฟส";
    default: return "ปิด";
    }
}

/* Overwrites the music with the tone while one is running. */
static inline void tone_fill(int16_t *samples, size_t frame_count)
{
    const float amp = s_tone_amp;
    const float w   = 2.0f * 3.14159265f * (float)s_tone_freq / (float)s_rate_current;
    int   mode = s_tone_mode;
    size_t n   = frame_count;
    if (s_tone_left < n) {
        n = s_tone_left;
    }
    /* Ramp the first and last 5 ms: switching a tone on at full level puts a
       step in the waveform, which is heard as a click and would be easy to
       mistake for the dropouts we are hunting. */
    const uint32_t ramp = s_rate_current / 200;
    for (size_t i = 0; i < n; i++) {
        uint32_t left_after = s_tone_left - (uint32_t)i;
        uint32_t elapsed    = s_tone_done + (uint32_t)i;
        float    env        = 1.0f;
        if (elapsed < ramp) {
            env = (float)elapsed / (float)ramp;
        }
        if (left_after < ramp) {
            float out = (float)left_after / (float)ramp;
            if (out < env) {
                env = out;
            }
        }
        int16_t v = (int16_t)(amp * env * sinf(s_tone_phase));
        s_tone_phase += w;
        if (s_tone_phase > 2.0f * 3.14159265f) {
            s_tone_phase -= 2.0f * 3.14159265f;
        }
        samples[2 * i]     = (mode == 1 || mode == 3 || mode == 4) ? v : 0;
        samples[2 * i + 1] = (mode == 2 || mode == 3) ? v : (mode == 4 ? (int16_t)-v : 0);
    }
    s_tone_left -= n;
    s_tone_done += n;
    if (s_tone_left == 0) {
        s_tone_mode = 0;
        ESP_LOGI(TAG, "เสียงทดสอบจบแล้ว");
    }
}

static inline void audio_process(int16_t *samples, size_t frame_count)
{
    if (s_tone_mode && s_tone_left) {
        tone_fill(samples, frame_count);
    }

#if APP_MONO_DOWNMIX
    for (size_t i = 0; i < frame_count; i++) {
        int16_t mix = (int16_t)(((int32_t)samples[2 * i] + (int32_t)samples[2 * i + 1]) / 2);
        samples[2 * i]     = mix;
        samples[2 * i + 1] = mix;
    }
#endif
    /* Karaoke first when the high quality path is in use -- it needs the
       untouched stereo image to tell the centre from the sides -- then the tone
       controls, the volume and the limiter in one pass. */
    sep_process(samples, frame_count);
    /* the guitar's lights follow the music as it is after the karaoke stage,
       before EQ and volume: turning the volume down does not dim the guitar */
    litejam_feed(samples, frame_count);
    eq_process(samples, frame_count, s_volume);
}

/* ------------------------------------------------------------------ */
/*                    Task เขียนข้อมูลลง I2S                            */
/* ------------------------------------------------------------------ */

static void i2s_writer_task(void *arg)
{
    uint8_t *buf = malloc(WRITE_CHUNK);
    if (buf == NULL) {
        ESP_LOGE(TAG, "จองหน่วยความจำ writer buffer ไม่สำเร็จ");
        vTaskDelete(NULL);
        return;
    }

    int     idle_rounds = 0;
    int64_t fill_since  = 0;

    while (1) {
        /* Build the cushion once per stream, not after every gap.  A source
           sends a burst when playback starts and then paces itself to real
           time, so this is the only moment the buffer can get ahead; trying to
           rebuild it mid-stream would just add silence to a source that is
           already struggling.  s_prerolling is set by the A2DP state callback
           when a stream starts. */
        if (s_prerolling) {
            UBaseType_t waiting = 0;
            vRingbufferGetInfo(s_audio_rb, NULL, NULL, NULL, NULL, &waiting);
            if (fill_since == 0) {
                fill_since = esp_timer_get_time();
            }
            bool enough = waiting >= PREROLL_BYTES;
            bool waited = (esp_timer_get_time() - fill_since) > PREROLL_GIVEUP_US;
            if (!enough && !waited) {
                vTaskDelay(pdMS_TO_TICKS(5));
                continue;
            }
            ESP_LOGI(TAG, "เริ่มเล่นโดยมีเสียงสำรอง %.0f ms%s",
                     1000.0 * (double)waiting / (double)(s_rate_current * 4),
                     enough ? "" : " (ต้นทางส่งไม่ทันจนครบ จึงเริ่มเท่าที่มี)");
            s_prerolling = false;
            fill_since = 0;
        }

        size_t got = 0;
        uint8_t *item = (uint8_t *)xRingbufferReceiveUpTo(s_audio_rb, &got,
                                                          pdMS_TO_TICKS(100),
                                                          WRITE_CHUNK);
        if (item == NULL) {
            /* Nothing to play while A2DP still says the stream is running is a
               genuine underrun, not idleness -- that is the audible dropout.
               But once the source has sent nothing at all for AUDIO_STALL_US it
               is not stuttering, it is silent, and counting one more underrun
               every 100 ms says nothing new.  Report the stall once instead. */
            if (s_playing) {
                int64_t gap = esp_timer_get_time() - s_last_data_us;
                if (s_last_data_us != 0 && gap >= AUDIO_STALL_US) {
                    if (!s_stalled) {
                        s_stalled = true;
                        s_stall_count++;
                        ESP_LOGW(TAG, "ต้นทางหยุดส่งข้อมูลเสียง แต่ยังบอกว่าสตรีมเล่นอยู่ "
                                      "(เงียบมา %.1f วินาที) - ปัญหาอยู่ฝั่งเครื่องส่ง",
                                 (double)gap / 1e6);
                    }
                } else {
                    s_underrun_count++;
                }
            }
            /* ไม่มีข้อมูลติดกันเกิน IDLE_STOP_ROUNDS รอบ -> พักแอมป์ */
            if (++idle_rounds >= IDLE_STOP_ROUNDS) {
                idle_rounds = IDLE_STOP_ROUNDS;
                i2s_stop();
            }
            continue;
        }
        idle_rounds = 0;
        if (s_stalled) {
            s_stalled = false;
            ESP_LOGI(TAG, "ต้นทางกลับมาส่งข้อมูลแล้ว");
        }

        if (s_rate_request != s_rate_current) {
            i2s_apply_sample_rate(s_rate_request);
        }
        i2s_start();

        memcpy(buf, item, got);
        vRingbufferReturnItem(s_audio_rb, item);

        /* ต้องเรียกก่อน audio_process เพื่อให้จุดตรวจทั้งสองเห็นแอมพลิจูดสเกลเดียวกัน
           (ถ้าเรียกหลัง ค่าจะถูกลดตามระดับเสียงจนตรวจไม่เจอตอนเสียงเบา) */
        latency_probe_on_i2s_write(buf, got);

        audio_process((int16_t *)buf, got / 4);

        size_t written = 0;
        i2s_channel_write(s_tx_chan, buf, got, &written, portMAX_DELAY);
    }
}

/* ------------------------------------------------------------------ */
/*                       A2DP callbacks                                */
/* ------------------------------------------------------------------ */

/* ถูกเรียกจาก BT task ทุกครั้งที่มี PCM ถอดรหัสเสร็จ - ห้ามบล็อกนาน */
static void a2d_data_cb(const uint8_t *data, uint32_t len)
{
    if (s_audio_rb == NULL || len == 0) {
        return;
    }
    s_last_data_us = esp_timer_get_time();
    latency_probe_on_a2dp_in(data, len);
    if (xRingbufferSend(s_audio_rb, data, len, 0) != pdTRUE) {
        if ((++s_drop_count % 100) == 1) {
            ESP_LOGW(TAG, "ringbuffer เต็ม ทิ้งข้อมูลเสียงไปแล้ว %" PRIu32 " ครั้ง", s_drop_count);
        }
    }
}

/* ตั้งแต่ ESP-IDF v6.0 เป็นต้นไป CIE ของ SBC เป็น struct bitfield (esp_a2d_cie_sbc_t)
   ไม่ใช่ byte array เหมือน v5.x แล้ว จึงอ่านจากฟิลด์ samp_freq โดยตรง */
static uint32_t sbc_sample_rate(const esp_a2d_cie_sbc_t *sbc)
{
    if (sbc->samp_freq & ESP_A2D_SBC_CIE_SF_48K) return 48000;
    if (sbc->samp_freq & ESP_A2D_SBC_CIE_SF_44K) return 44100;
    if (sbc->samp_freq & ESP_A2D_SBC_CIE_SF_32K) return 32000;
    return 16000;
}

static const char *sbc_ch_mode_name(uint8_t ch_mode)
{
    if (ch_mode & ESP_A2D_SBC_CIE_CH_MODE_MONO)         return "MONO";
    if (ch_mode & ESP_A2D_SBC_CIE_CH_MODE_DUAL_CHANNEL) return "DUAL";
    if (ch_mode & ESP_A2D_SBC_CIE_CH_MODE_STEREO)       return "STEREO";
    if (ch_mode & ESP_A2D_SBC_CIE_CH_MODE_JOINT_STEREO) return "JOINT STEREO";
    return "UNKNOWN";
}

static void a2d_event_cb(esp_a2d_cb_event_t event, esp_a2d_cb_param_t *param)
{
    switch (event) {
    case ESP_A2D_CONNECTION_STATE_EVT: {
        uint8_t *bda = param->conn_stat.remote_bda;
        const char *state[] = { "DISCONNECTED", "CONNECTING", "CONNECTED", "DISCONNECTING" };
        ESP_LOGI(TAG, "A2DP connection: %s  [%02x:%02x:%02x:%02x:%02x:%02x]",
                 state[param->conn_stat.state],
                 bda[0], bda[1], bda[2], bda[3], bda[4], bda[5]);

        if (param->conn_stat.state == ESP_A2D_CONNECTION_STATE_DISCONNECTED) {
            s_playing = false;
            /* disc_rsn บอกว่าหลุดเองเพราะสัญญาณขาด หรือถูกสั่งตัดตามปกติ
               ถ้าเห็น ABNORMAL บ่อย ๆ แปลว่าลิงก์วิทยุล้ม มักมาจากไฟเลี้ยงตก */
            if (param->conn_stat.disc_rsn == ESP_A2D_DISC_RSN_ABNORMAL) {
                ESP_LOGW(TAG, "หลุดแบบผิดปกติ (สัญญาณขาด) - ให้สงสัยไฟเลี้ยงตกก่อน");
            } else {
                ESP_LOGI(TAG, "ตัดการเชื่อมต่อตามปกติ");
            }
            /* เปิดให้เครื่องอื่นค้นเจอได้อีกครั้ง */
            esp_bt_gap_set_scan_mode(ESP_BT_CONNECTABLE, ESP_BT_GENERAL_DISCOVERABLE);
        } else if (param->conn_stat.state == ESP_A2D_CONNECTION_STATE_CONNECTED) {
            /* ซ่อนตัวไม่ให้เครื่องอื่นมาแย่งเชื่อม */
            esp_bt_gap_set_scan_mode(ESP_BT_NON_CONNECTABLE, ESP_BT_NON_DISCOVERABLE);
        }
        break;
    }

    case ESP_A2D_AUDIO_STATE_EVT:
        s_playing = (param->audio_stat.state == ESP_A2D_AUDIO_STATE_STARTED);
        ESP_LOGI(TAG, "A2DP audio state: %s", s_playing ? "STARTED" : "STOPPED/SUSPENDED");
        /* A fresh start gets a fresh clock: without this the gap measured from
           the previous song would read as a stall the moment playback resumes.
           It also gets a fresh cushion, which is the one chance to build one. */
        s_last_data_us = s_playing ? esp_timer_get_time() : 0;
        s_stalled      = false;
        s_prerolling   = s_playing;
        break;

    case ESP_A2D_AUDIO_CFG_EVT:
        ESP_LOGI(TAG, "A2DP audio codec = %d", param->audio_cfg.mcc.type);
        if (param->audio_cfg.mcc.type == ESP_A2D_MCT_SBC) {
            const esp_a2d_cie_sbc_t *sbc = &param->audio_cfg.mcc.cie.sbc_info;
            s_rate_request = sbc_sample_rate(sbc);
            ESP_LOGI(TAG, "SBC: %" PRIu32 " Hz, %s, bitpool %u-%u",
                     s_rate_request, sbc_ch_mode_name(sbc->ch_mode),
                     sbc->min_bitpool, sbc->max_bitpool);
        }
        break;

    case ESP_A2D_PROF_STATE_EVT:
        ESP_LOGI(TAG, "A2DP profile %s",
                 param->a2d_prof_stat.init_state == ESP_A2D_INIT_SUCCESS ? "init" : "deinit");
        break;

    default:
        break;
    }
}

/* ------------------------------------------------------------------ */
/*                       AVRC (ปุ่ม/ระดับเสียง)                          */
/* ------------------------------------------------------------------ */

/* --- now playing ------------------------------------------------------- */

static void track_clear(void)
{
    portENTER_CRITICAL(&s_track_mux);
    memset(&s_track, 0, sizeof(s_track));
    portEXIT_CRITICAL(&s_track_mux);
}

static void track_ask_metadata(void)
{
    esp_avrc_ct_send_metadata_cmd(TL_META, ESP_AVRC_MD_ATTR_TITLE | ESP_AVRC_MD_ATTR_ARTIST |
                                           ESP_AVRC_MD_ATTR_ALBUM | ESP_AVRC_MD_ATTR_PLAYING_TIME);
}

/* Copies n bytes of UTF-8 into dst, shortened if need be to the last whole
   character that fits -- a title cut in the middle of a Thai letter would
   otherwise end in a broken byte sequence. */
static void utf8_copy(char *dst, size_t size, const uint8_t *src, int n)
{
    size_t len = (n < 0) ? 0 : (size_t)n;
    if (len > size - 1) {
        len = size - 1;
        while (len > 0 && (src[len] & 0xC0) == 0x80) {
            len--;                  /* src[len] continues a character: drop it all */
        }
    }
    memcpy(dst, src, len);
    dst[len] = '\0';
}

static void track_metadata(const esp_avrc_ct_cb_param_t *p)
{
    char tmp[16];
    portENTER_CRITICAL(&s_track_mux);
    switch (p->meta_rsp.attr_id) {
    case ESP_AVRC_MD_ATTR_TITLE:
        utf8_copy(s_track.title, sizeof(s_track.title), p->meta_rsp.attr_text, p->meta_rsp.attr_length);
        break;
    case ESP_AVRC_MD_ATTR_ARTIST:
        utf8_copy(s_track.artist, sizeof(s_track.artist), p->meta_rsp.attr_text, p->meta_rsp.attr_length);
        break;
    case ESP_AVRC_MD_ATTR_ALBUM:
        utf8_copy(s_track.album, sizeof(s_track.album), p->meta_rsp.attr_text, p->meta_rsp.attr_length);
        break;
    case ESP_AVRC_MD_ATTR_PLAYING_TIME:
        /* the track's length in ms, as decimal text */
        utf8_copy(tmp, sizeof(tmp), p->meta_rsp.attr_text, p->meta_rsp.attr_length);
        s_track.length_ms = (uint32_t)strtoul(tmp, NULL, 10);
        break;
    default:
        break;
    }
    s_track.known = true;
    portEXIT_CRITICAL(&s_track_mux);
}

static void status_poll(void *arg)
{
    (void)arg;
    if (s_avrc_ct_connected) {
        esp_avrc_ct_send_get_play_status_cmd(TL_STATUS);
    }
}

void audio_get_track(audio_track_t *out)
{
    portENTER_CRITICAL(&s_track_mux);
    *out = s_track;
    portEXIT_CRITICAL(&s_track_mux);
}

uint32_t audio_track_position(const audio_track_t *t)
{
    if (t->pos_at_us == 0) {
        return 0;
    }
    uint64_t pos = t->pos_ms;
    if (s_playing) {
        pos += (uint64_t)(esp_timer_get_time() - t->pos_at_us) / 1000;
    }
    if (t->length_ms && pos > t->length_ms) {
        pos = t->length_ms;
    }
    return (uint32_t)pos;
}

static void avrc_ct_cb(esp_avrc_ct_cb_event_t event, esp_avrc_ct_cb_param_t *param)
{
    switch (event) {
    case ESP_AVRC_CT_CONNECTION_STATE_EVT:
        s_avrc_ct_connected = param->conn_stat.connected;
        ESP_LOGI(TAG, "AVRC controller %s",
                 param->conn_stat.connected ? "connected" : "disconnected");
        track_clear();
        if (param->conn_stat.connected) {
            /* what the phone can notify about decides what we subscribe to */
            esp_avrc_ct_send_get_rn_capabilities_cmd(TL_RN_CAPS);
            track_ask_metadata();
            if (s_status_timer) {
                esp_timer_stop(s_status_timer);
                esp_timer_start_periodic(s_status_timer, STATUS_POLL_US);
            }
        } else if (s_status_timer) {
            esp_timer_stop(s_status_timer);
        }
        break;

    case ESP_AVRC_CT_GET_RN_CAPABILITIES_RSP_EVT:
        if (esp_avrc_rn_evt_bit_mask_operation(ESP_AVRC_BIT_MASK_OP_TEST,
                                               &param->get_rn_caps_rsp.evt_set,
                                               ESP_AVRC_RN_TRACK_CHANGE)) {
            esp_avrc_ct_send_register_notification_cmd(TL_RN, ESP_AVRC_RN_TRACK_CHANGE, 0);
        } else {
            ESP_LOGW(TAG, "AVRC: the phone cannot announce track changes");
        }
        break;

    case ESP_AVRC_CT_CHANGE_NOTIFY_EVT:
        if (param->change_ntf.event_id == ESP_AVRC_RN_TRACK_CHANGE) {
            /* A notification is good for one change; ask again, then fetch
               the new track's details. */
            esp_avrc_ct_send_register_notification_cmd(TL_RN, ESP_AVRC_RN_TRACK_CHANGE, 0);
            track_clear();
            track_ask_metadata();
            status_poll(NULL);
        }
        break;

    case ESP_AVRC_CT_METADATA_RSP_EVT:
        track_metadata(param);
        break;

    case ESP_AVRC_CT_PLAY_STATUS_RSP_EVT:
        portENTER_CRITICAL(&s_track_mux);
        /* 0xFFFFFFFF means "not supported" */
        if (param->play_status_rsp.song_length != 0xFFFFFFFF) {
            s_track.length_ms = param->play_status_rsp.song_length;
        }
        if (param->play_status_rsp.song_position != 0xFFFFFFFF) {
            s_track.pos_ms    = param->play_status_rsp.song_position;
            s_track.pos_at_us = esp_timer_get_time();
        }
        portEXIT_CRITICAL(&s_track_mux);
        break;
    case ESP_AVRC_CT_REMOTE_FEATURES_EVT:
        /* What the phone's SDP record says it can do as a target.  Play/pause
           and next/previous only reach a phone whose mask has the target bit
           (0x0002); Bluedroid will not send them otherwise. */
        ESP_LOGI(TAG, "AVRC remote features (CT side): mask=0x%04" PRIx32 " tg_flag=0x%04x",
                 param->rmt_feats.feat_mask, param->rmt_feats.tg_feat_flag);
        break;
    case ESP_AVRC_CT_PASSTHROUGH_RSP_EVT:
        ESP_LOGI(TAG, "AVRC passthrough reply: key=0x%02x state=%d rsp=%d",
                 param->psth_rsp.key_code, param->psth_rsp.key_state, param->psth_rsp.rsp_code);
        break;
    default:
        break;
    }
}

static void avrc_tg_cb(esp_avrc_tg_cb_event_t event, esp_avrc_tg_cb_param_t *param)
{
    switch (event) {
    case ESP_AVRC_TG_CONNECTION_STATE_EVT:
        ESP_LOGI(TAG, "AVRC target %s",
                 param->conn_stat.connected ? "connected" : "disconnected");
        if (!param->conn_stat.connected) {
            s_volume_notify = false;
        }
        break;

    case ESP_AVRC_TG_SET_ABSOLUTE_VOLUME_CMD_EVT: {
        s_volume = param->set_abs_vol.volume;   /* 0..127 */
        ESP_LOGI(TAG, "มือถือตั้งระดับเสียง = %d/127 (%d%%)", s_volume, s_volume * 100 / 127);
        break;
    }

    case ESP_AVRC_TG_REGISTER_NOTIFICATION_EVT:
        if (param->reg_ntf.event_id == ESP_AVRC_RN_VOLUME_CHANGE) {
            /* The phone wants to hear when the volume changes here.  Without
               answering that, a change from the buttons never reaches the
               phone, which keeps its old value and puts it back the next time
               it sends one -- heard as the volume moving by itself. */
            s_volume_notify = true;
            esp_avrc_rn_param_t rn = { .volume = (uint8_t)s_volume };
            esp_avrc_tg_send_rn_rsp(ESP_AVRC_RN_VOLUME_CHANGE, ESP_AVRC_RN_RSP_INTERIM, &rn);
            ESP_LOGI(TAG, "AVRC: phone registered for volume changes");
        }
        break;

    case ESP_AVRC_TG_REMOTE_FEATURES_EVT:
        ESP_LOGI(TAG, "AVRC remote features (TG side): mask=0x%04" PRIx32 " ct_flag=0x%04x",
                 param->rmt_feats.feat_mask, param->rmt_feats.ct_feat_flag);
        break;

    default:
        ESP_LOGI(TAG, "AVRC TG event %d", (int)event);
        break;
    }
}

/* ------------------------------------------------------------------ */
/*                              GAP                                    */
/* ------------------------------------------------------------------ */

static void gap_cb(esp_bt_gap_cb_event_t event, esp_bt_gap_cb_param_t *param)
{
    switch (event) {
    case ESP_BT_GAP_AUTH_CMPL_EVT:
        if (param->auth_cmpl.stat == ESP_BT_STATUS_SUCCESS) {
            ESP_LOGI(TAG, "จับคู่สำเร็จกับ \"%s\"", param->auth_cmpl.device_name);
        } else {
            ESP_LOGE(TAG, "จับคู่ไม่สำเร็จ (status %d)", param->auth_cmpl.stat);
        }
        break;

    /* ตั้งแต่ v6.0 Secure Simple Pairing เปิดใช้งานเสมอ ไม่มี Kconfig ให้ปิดแล้ว
       จึงไม่ต้องมี #if CONFIG_BT_SSP_ENABLED ครอบ (ถ้าครอบไว้จะถูกตัดทิ้ง = จับคู่ค้าง) */
    case ESP_BT_GAP_CFM_REQ_EVT:
        ESP_LOGI(TAG, "ยืนยันรหัสจับคู่: %" PRIu32, param->cfm_req.num_val);
        esp_bt_gap_ssp_confirm_reply(param->cfm_req.bda, true);
        break;

    case ESP_BT_GAP_KEY_NOTIF_EVT:
        ESP_LOGI(TAG, "Passkey: %" PRIu32, param->key_notif.passkey);
        break;

    case ESP_BT_GAP_MODE_CHG_EVT:
        ESP_LOGI(TAG, "power mode change: %d", param->mode_chg.mode);
        break;

    default:
        break;
    }
}

/* ------------------------------------------------------------------ */
/*                            Bluetooth init                           */
/* ------------------------------------------------------------------ */

/* Registers only the audio profiles.  The controller, Bluedroid and the device
   name are set up once in main.c, because in dual mode they are shared with the
   BLE HID side and must not be initialised twice. */
void audio_bt_register(void)
{
    /* AVRC controller (รับ metadata / ปุ่มควบคุม) */
    ESP_ERROR_CHECK(esp_avrc_ct_init());
    ESP_ERROR_CHECK(esp_avrc_ct_register_callback(avrc_ct_cb));
    const esp_timer_create_args_t poll = { .callback = status_poll, .name = "avrc_pos" };
    ESP_ERROR_CHECK(esp_timer_create(&poll, &s_status_timer));

    /* AVRC target (รองรับการปรับระดับเสียงจากมือถือ) */
    ESP_ERROR_CHECK(esp_avrc_tg_init());
    ESP_ERROR_CHECK(esp_avrc_tg_register_callback(avrc_tg_cb));

    esp_avrc_rn_evt_cap_mask_t evt_set = { 0 };
    esp_avrc_rn_evt_bit_mask_operation(ESP_AVRC_BIT_MASK_OP_SET, &evt_set,
                                       ESP_AVRC_RN_VOLUME_CHANGE);
    ESP_ERROR_CHECK(esp_avrc_tg_set_rn_evt_cap(&evt_set));

    /* A2DP sink */
    ESP_ERROR_CHECK(esp_a2d_register_callback(a2d_event_cb));
    ESP_ERROR_CHECK(esp_a2d_sink_register_data_callback(a2d_data_cb));
    ESP_ERROR_CHECK(esp_a2d_sink_init());

    ESP_ERROR_CHECK(esp_bt_gap_register_callback(gap_cb));
    ESP_ERROR_CHECK(esp_bt_gap_set_scan_mode(ESP_BT_CONNECTABLE, ESP_BT_GENERAL_DISCOVERABLE));

    /* The Classic name is set once in main.c so it cannot drift out of step
       with what is advertised; do not repeat it here. */
    ESP_LOGI(TAG, "A2DP sink พร้อม");
}

/* ------------------------------------------------------------------ */
/*                          audio_init                                 */
/* ------------------------------------------------------------------ */

RingbufHandle_t audio_ringbuf(void) { return s_audio_rb; }
size_t          audio_ringbuf_size(void) { return RINGBUF_SIZE; }
int             audio_dma_desc_num(void) { return I2S_DMA_DESC_NUM; }
int             audio_dma_frame_num(void) { return I2S_DMA_FRAME_NUM; }
uint32_t        audio_sample_rate(void) { return DEFAULT_SAMPLE_RATE; }

/* One passthrough command is a press followed by a release, and consecutive
   commands must use different transaction labels or the target ignores them.
   The label is 4 bits, so it wraps at 16. */
static esp_err_t avrc_pt(uint8_t key_code)
{
    if (!s_avrc_ct_connected) {
        ESP_LOGW(TAG, "AVRC ยังไม่เชื่อมต่อ - สั่งควบคุมเพลงไม่ได้");
        return ESP_ERR_INVALID_STATE;
    }

    uint8_t tl = s_avrc_tl;
    s_avrc_tl = (uint8_t)((s_avrc_tl + 1) % TL_PT_COUNT);
    esp_err_t err = esp_avrc_ct_send_passthrough_cmd(tl, key_code,
                                                     ESP_AVRC_PT_CMD_STATE_PRESSED);
    if (err != ESP_OK) {
        return err;
    }
    /* Targets expect a real press-and-release gesture; sending the release in
       the same breath is what stops a command from being read as a key held
       down, which some phones treat as fast-forward instead of next-track. */
    vTaskDelay(pdMS_TO_TICKS(30));

    tl = s_avrc_tl;
    s_avrc_tl = (uint8_t)((s_avrc_tl + 1) % TL_PT_COUNT);
    return esp_avrc_ct_send_passthrough_cmd(tl, key_code,
                                            ESP_AVRC_PT_CMD_STATE_RELEASED);
}

bool audio_is_playing(void) { return s_playing; }

void audio_media_play_pause(void)
{
    /* s_playing follows ESP_A2DP_AUDIO_STATE_EVT, i.e. what the source is
       actually doing, so the toggle stays correct even when the phone was
       paused from its own screen. */
    if (s_playing) {
        ESP_LOGI(TAG, "AVRC: pause");
        avrc_pt(ESP_AVRC_PT_CMD_PAUSE);
    } else {
        ESP_LOGI(TAG, "AVRC: play");
        avrc_pt(ESP_AVRC_PT_CMD_PLAY);
    }
}

void audio_media_next(void)
{
    ESP_LOGI(TAG, "AVRC: next track");
    avrc_pt(ESP_AVRC_PT_CMD_FORWARD);
}

void audio_media_prev(void)
{
    ESP_LOGI(TAG, "AVRC: previous track");
    avrc_pt(ESP_AVRC_PT_CMD_BACKWARD);
}

int      audio_get_volume(void)     { return s_volume; }
uint32_t audio_underrun_count(void) { return s_underrun_count; }
uint32_t audio_drop_count(void)     { return s_drop_count; }
uint32_t audio_stall_count(void)    { return s_stall_count; }
bool     audio_source_stalled(void) { return s_stalled; }

uint32_t audio_silent_ms(void)
{
    if (!s_playing || s_last_data_us == 0) {
        return 0;
    }
    return (uint32_t)((esp_timer_get_time() - s_last_data_us) / 1000);
}

void audio_reset_counters(void)
{
    s_underrun_count = 0;
    s_drop_count     = 0;
    s_stall_count    = 0;
}

void audio_set_volume(int vol)
{
    if (vol < 0)   vol = 0;
    if (vol > 127) vol = 127;
    s_volume = vol;
    ESP_LOGI(TAG, "ปุ่มตั้งระดับเสียง = %d/127 (%d%%)", s_volume, s_volume * 100 / 127);

    /* AVRCP allows one CHANGED per registration; the phone registers again
       straight after receiving it. */
    if (s_volume_notify) {
        s_volume_notify = false;
        esp_avrc_rn_param_t rn = { .volume = (uint8_t)s_volume };
        esp_avrc_tg_send_rn_rsp(ESP_AVRC_RN_VOLUME_CHANGE, ESP_AVRC_RN_RSP_CHANGED, &rn);
    }
}

esp_err_t audio_init(void)
{
    s_audio_rb = xRingbufferCreate(RINGBUF_SIZE, RINGBUF_TYPE_BYTEBUF);
    if (s_audio_rb == NULL) {
        ESP_LOGE(TAG, "สร้าง ringbuffer ไม่สำเร็จ");
        return ESP_ERR_NO_MEM;
    }

    ESP_ERROR_CHECK(sep_init(DEFAULT_SAMPLE_RATE));  /* before the writer task uses them */
    ESP_ERROR_CHECK(eq_init(DEFAULT_SAMPLE_RATE));
    i2s_setup();

    /* ปักหมุด task ไว้ที่ core 1 ให้พ้นทางสแตก Bluetooth ที่รันบน core 0 */
    xTaskCreatePinnedToCore(i2s_writer_task, "i2s_writer", 4096, NULL, 5, NULL, 1);
    return ESP_OK;
}
