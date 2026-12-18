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
 *   ESP32 GND          -> GND  ของทั้งสองตัว   (ต้องต่อร่วมกัน)
 *   5V                 -> VIN  ของทั้งสองตัว
 *   GAIN               -> ปล่อยลอย = 9dB (เหมาะกับลำโพง 4ohm 3W)
 *
 *   ทั้งสามขาเป็น GPIO ธรรมดา ไม่ใช่ขา strapping จึงไม่มีปัญหาตอนบูต
 *   (ขา 25/26 ใช้งานเป็น DAC ได้ด้วย แต่ที่นี่ใช้เป็นเอาต์พุต I2S ล้วน)
 *
 *   สิ่งที่ต่างกันมีแค่ขา SD ซึ่งเป็นตัวเลือกแชนเนล:
 *     ตัวลำโพงซ้าย : SD -> 5V โดยตรง            (ได้ 5V = แชนเนลซ้าย)
 *     ตัวลำโพงขวา  : ต้องทำให้ SD อยู่ในช่วง 0.16 - 0.77V
 *
 *   แรงดันที่ขา SD เป็นตัวบอกโหมด (ตาม datasheet MAX98357A):
 *     < 0.16V        = ปิดการทำงาน (shutdown)
 *     0.16V - 0.77V  = แชนเนลขวา
 *     0.77V - 1.4V   = (L+R)/2
 *     > 1.4V         = แชนเนลซ้าย
 *
 *   ระวัง: ค่าตัวต้านทานที่ต้องใช้ขึ้นกับบอร์ด breakout ที่ใช้ เพราะหลายรุ่น
 *   ใส่ตัวต้านทานบนบอร์ดมาให้แล้ว (ที่เจอมาคือมี pull-up 1M ติดมา ทำให้สูตร
 *   1M + pulldown 100k ในดาทาชีตใช้ไม่ได้) จึงต้อง "วัดแรงดันจริงที่ขา SD"
 *   แล้วปรับให้อยู่ราว 0.45V อย่าเชื่อค่าตัวต้านทานจากสูตรเพียว ๆ
 *
 * ถ้าใช้ MAX98357A ตัวเดียว ให้ตั้ง APP_MONO_DOWNMIX เป็น 1 ด้านล่าง
 */

#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <inttypes.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/ringbuf.h"

#include "esp_log.h"
#include "esp_err.h"
#include "esp_idf_version.h"
#include "esp_system.h"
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

/* ------------------------------------------------------------------ */
/*                            การตั้งค่า                                */
/* ------------------------------------------------------------------ */

#define BT_DEVICE_NAME      "ESP32 Speaker LEx"   /* ชื่อที่จะเห็นตอนค้นหาบลูทูธ */

#define I2S_LRCK_GPIO       GPIO_NUM_27       /* D27 -> LRC  */
#define I2S_BCLK_GPIO       GPIO_NUM_26       /* D26 -> BCLK */
#define I2S_DOUT_GPIO       GPIO_NUM_25       /* D25 -> DIN  */

/* โหมดลำโพง
 *   0 = STEREO : ใช้ MAX98357A สองตัว ต่อ DIN/BCLK/LRC ขาเดียวกันทั้งคู่
 *                ต่างกันแค่ขา SD (ตัวซ้าย SD->5V, ตัวขวา SD->5V ผ่าน R 1M)
 *   1 = MONO   : ใช้ MAX98357A ตัวเดียว รวม L+R ในซอฟต์แวร์ก่อนส่งออก
 *
 * หมายเหตุ: ห้ามตั้งชื่อแมโครขึ้นต้นด้วย CONFIG_ เพราะชนกับ namespace ของ Kconfig
 */
#define APP_MONO_DOWNMIX    0

#define DEFAULT_SAMPLE_RATE 44100
#define RINGBUF_SIZE        (32 * 1024)       /* บัฟเฟอร์เสียงกันสะดุด */
#define WRITE_CHUNK         (1024)            /* ต้องเป็นจำนวนเท่าของ 4 */
#define IDLE_STOP_ROUNDS    5                 /* 5 x 100ms = หยุดคล็อกหลังเงียบ 0.5 วิ */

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
static bool              s_i2s_running  = false;  /* แตะจาก i2s_writer_task เท่านั้น */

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
    if (was_running) {
        i2s_start();
    }
    ESP_LOGI(TAG, "เปลี่ยน sample rate เป็น %" PRIu32 " Hz", rate);
}

/* ------------------------------------------------------------------ */
/*                        ประมวลผลตัวอย่างเสียง                          */
/* ------------------------------------------------------------------ */

static inline void audio_process(int16_t *samples, size_t frame_count)
{
    const int vol = s_volume;

#if APP_MONO_DOWNMIX
    for (size_t i = 0; i < frame_count; i++) {
        int32_t mix = ((int32_t)samples[2 * i] + (int32_t)samples[2 * i + 1]) / 2;
        mix = (mix * vol) >> 7;
        samples[2 * i]     = (int16_t)mix;
        samples[2 * i + 1] = (int16_t)mix;
    }
#else
    if (vol >= 127) {
        return;
    }
    for (size_t i = 0; i < frame_count * 2; i++) {
        samples[i] = (int16_t)(((int32_t)samples[i] * vol) >> 7);
    }
#endif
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

    int idle_rounds = 0;

    while (1) {
        size_t got = 0;
        uint8_t *item = (uint8_t *)xRingbufferReceiveUpTo(s_audio_rb, &got,
                                                          pdMS_TO_TICKS(100),
                                                          WRITE_CHUNK);
        if (item == NULL) {
            /* ไม่มีข้อมูลติดกันเกิน IDLE_STOP_ROUNDS รอบ -> พักแอมป์ */
            if (++idle_rounds >= IDLE_STOP_ROUNDS) {
                idle_rounds = IDLE_STOP_ROUNDS;
                i2s_stop();
            }
            continue;
        }
        idle_rounds = 0;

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

static void avrc_ct_cb(esp_avrc_ct_cb_event_t event, esp_avrc_ct_cb_param_t *param)
{
    if (event == ESP_AVRC_CT_CONNECTION_STATE_EVT) {
        ESP_LOGI(TAG, "AVRC controller %s",
                 param->conn_stat.connected ? "connected" : "disconnected");
    }
}

static void avrc_tg_cb(esp_avrc_tg_cb_event_t event, esp_avrc_tg_cb_param_t *param)
{
    switch (event) {
    case ESP_AVRC_TG_CONNECTION_STATE_EVT:
        ESP_LOGI(TAG, "AVRC target %s",
                 param->conn_stat.connected ? "connected" : "disconnected");
        break;

    case ESP_AVRC_TG_SET_ABSOLUTE_VOLUME_CMD_EVT: {
        s_volume = param->set_abs_vol.volume;   /* 0..127 */
        ESP_LOGI(TAG, "ตั้งระดับเสียง = %d/127 (%d%%)", s_volume, s_volume * 100 / 127);
        break;
    }

    case ESP_AVRC_TG_REGISTER_NOTIFICATION_EVT:
        if (param->reg_ntf.event_id == ESP_AVRC_RN_VOLUME_CHANGE) {
            esp_avrc_rn_param_t rn = { .volume = (uint8_t)s_volume };
            esp_avrc_tg_send_rn_rsp(ESP_AVRC_RN_VOLUME_CHANGE, ESP_AVRC_RN_RSP_INTERIM, &rn);
        }
        break;

    default:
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

static void bluetooth_setup(void)
{
    /* คืนหน่วยความจำส่วนของ BLE เพราะใช้แค่ Classic BT
       (ถ้าคอนโทรลเลอร์ถูกคอมไพล์เป็น BR/EDR only อยู่แล้ว จะคืนไม่ได้ - ไม่ใช่ error) */
    esp_err_t mem_err = esp_bt_controller_mem_release(ESP_BT_MODE_BLE);
    if (mem_err != ESP_OK) {
        ESP_LOGD(TAG, "ข้ามการคืนหน่วยความจำ BLE (%s)", esp_err_to_name(mem_err));
    }

    esp_bt_controller_config_t bt_cfg = BT_CONTROLLER_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_bt_controller_init(&bt_cfg));
    ESP_ERROR_CHECK(esp_bt_controller_enable(ESP_BT_MODE_CLASSIC_BT));

    ESP_ERROR_CHECK(esp_bluedroid_init());
    ESP_ERROR_CHECK(esp_bluedroid_enable());

    ESP_ERROR_CHECK(esp_bt_gap_register_callback(gap_cb));

#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 2, 0)
    ESP_ERROR_CHECK(esp_bt_gap_set_device_name(BT_DEVICE_NAME));
#else
    ESP_ERROR_CHECK(esp_bt_dev_set_device_name(BT_DEVICE_NAME));
#endif

    /* AVRC controller (รับ metadata / ปุ่มควบคุม) */
    ESP_ERROR_CHECK(esp_avrc_ct_init());
    ESP_ERROR_CHECK(esp_avrc_ct_register_callback(avrc_ct_cb));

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

    /* เปิดให้ค้นหาและเชื่อมต่อได้ */
    ESP_ERROR_CHECK(esp_bt_gap_set_scan_mode(ESP_BT_CONNECTABLE, ESP_BT_GENERAL_DISCOVERABLE));

    ESP_LOGI(TAG, "พร้อมใช้งาน - ค้นหาบลูทูธชื่อ \"%s\" จากมือถือได้เลย", BT_DEVICE_NAME);
}

/* ------------------------------------------------------------------ */
/*                              app_main                               */
/* ------------------------------------------------------------------ */

/* พิมพ์สาเหตุการบูตครั้งนี้ - ใช้แยกว่า "บลูทูธหลุด" เกิดจากบอร์ดรีบูตหรือแค่ลิงก์ล้ม */
static void log_reset_reason(void)
{
    esp_reset_reason_t reason = esp_reset_reason();

    switch (reason) {
    case ESP_RST_BROWNOUT:
        ESP_LOGE(TAG, "บูตครั้งก่อนดับเพราะไฟตก (brownout) - แหล่งจ่ายไม่พอแน่นอน");
        break;
    case ESP_RST_PANIC:
        ESP_LOGE(TAG, "บูตครั้งก่อนดับเพราะโปรแกรม panic");
        break;
    case ESP_RST_POWERON:
        ESP_LOGI(TAG, "บูตจากการเปิดไฟใหม่");
        break;
    case ESP_RST_SW:
        ESP_LOGI(TAG, "บูตจากการสั่งรีเซ็ตด้วยซอฟต์แวร์");
        break;
    case ESP_RST_TASK_WDT:
    case ESP_RST_INT_WDT:
    case ESP_RST_WDT:
        ESP_LOGW(TAG, "บูตครั้งก่อนดับเพราะ watchdog");
        break;
    default:
        ESP_LOGI(TAG, "สาเหตุการบูต: %d", reason);
        break;
    }

    /* เก็บจำนวนครั้งที่ดับเพราะไฟตกไว้ใน NVS เพราะตอนใช้แบตจะดู log สดไม่ได้
       ปล่อยให้มันรันด้วยแบตสักพัก แล้วค่อยเสียบ USB มาอ่านตัวเลขสะสมทีหลัง */
    nvs_handle_t nvs;
    if (nvs_open("diag", NVS_READWRITE, &nvs) == ESP_OK) {
        uint32_t brownouts = 0;
        nvs_get_u32(nvs, "brownout", &brownouts);
        if (reason == ESP_RST_BROWNOUT) {
            brownouts++;
            nvs_set_u32(nvs, "brownout", brownouts);
            nvs_commit(nvs);
        }
        if (brownouts > 0) {
            ESP_LOGW(TAG, "นับ brownout สะสมได้ %" PRIu32 " ครั้ง", brownouts);
        }
        nvs_close(nvs);
    }
}

void app_main(void)
{
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);

    log_reset_reason();     /* ต้องเรียกหลัง nvs_flash_init เพราะใช้ NVS เก็บตัวนับ */

    s_audio_rb = xRingbufferCreate(RINGBUF_SIZE, RINGBUF_TYPE_BYTEBUF);
    if (s_audio_rb == NULL) {
        ESP_LOGE(TAG, "สร้าง ringbuffer ไม่สำเร็จ");
        return;
    }

    i2s_setup();

    latency_probe_init(s_audio_rb, RINGBUF_SIZE,
                       I2S_DMA_DESC_NUM, I2S_DMA_FRAME_NUM, DEFAULT_SAMPLE_RATE);

    /* ปักหมุด task ไว้ที่ core 1 ให้พ้นทางสแตก Bluetooth ที่รันบน core 0 */
    xTaskCreatePinnedToCore(i2s_writer_task, "i2s_writer", 4096, NULL, 5, NULL, 1);

    bluetooth_setup();
}
