/*
 * ble_hid.c -- BLE HID keyboard half of the combo firmware.
 *
 * Adapted from ble_hid_wasd.  The controller, Bluedroid and NVS are brought up
 * in main.c and shared with the A2DP sink, so nothing here touches them.
 */

#include <stdio.h>
#include <string.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "esp_bt_defs.h"
#include "esp_gap_ble_api.h"
#include "esp_gatts_api.h"
#include "esp_gatt_defs.h"
#include "driver/gpio.h"

#include "esp_hidd_prf_api.h"
#include "hid_dev.h"
#include "ble_hid.h"
#include "audio.h"
#include "latency_probe.h"
#include "ui_menu.h"

#define TAG "ble_hid"

/* Ask the host for a faster connection interval once the link is up.
 *
 * Leave this at 0 for the first measurement run so the numbers are a baseline
 * of the firmware as it stands, then set it to 1 and re-run: the difference is
 * what the connection interval alone was costing.  The advertising data already
 * carries a preferred range, but that is only a hint and Windows routinely
 * ignores it. */
#define LP_REQUEST_FAST_CONN_PARAMS  0

#define BLE_DEVICE_NAME     "ESP32 Combo HID"
#define BTN_LONG_PRESS_MS   700          /* hold E this long to open the EQ menu */

/* The five buttons (W A S D E on GPIO 17 5 18 19 21) were taken off on 30 Nov
 * 2026: the touch screen does everything they did (tft_ui.c).  With this at 0
 * their task is never started and those pins are left alone.  The HID service
 * itself stays up, so the latency probe can still send keys from the console;
 * set this to 1 to bring the buttons back for a measurement run. */
#define HID_BUTTONS_ENABLED 0

#define BTN_POLL_PERIOD_MS  5
#define BTN_DEBOUNCE_MS     20
#define BTN_COUNT           5
#define KEY_REPORT_MAX      6

static uint16_t hid_conn_id = 0;
static bool     sec_conn    = false;

/* Radio sharing.  Classic A2DP and BLE take turns on one antenna, so every BLE
 * connection event and every advertising burst is time the audio stream does not
 * get.  While music plays the BLE side is asked to stay out of the way. */
#define BLE_ITVL_FAST_MIN   12      /* units of 1.25 ms:  15 ms */
#define BLE_ITVL_FAST_MAX   24      /*                    30 ms */
#define BLE_ITVL_SLOW_MIN   64      /*                    80 ms */
#define BLE_ITVL_SLOW_MAX   80      /*                   100 ms */
#define BLE_SLOW_LATENCY     4      /* skipped connection events */
#define BLE_TIMEOUT_UNITS  600      /* units of 10 ms: 6 s, > (1+latency)*max*2 */

static esp_bd_addr_t s_peer;
static bool          s_peer_valid = false;
static bool          s_adv_wanted = true;   /* false while music plays */
static bool          s_slow_conn  = false;  /* the interval asked for now */

/* What a press does locally, on top of always sending its HID key.  Keeping the
   HID report unconditional is what lets a demo run double as a measurement run.
   What a key means locally is up to ui_menu, which knows whether the EQ menu is
   open. */
typedef struct {
    gpio_num_t   gpio;
    uint8_t      keycode;
    ui_key_t     key;            /* short press */
    ui_key_t     long_key;       /* used only when has_long */
    bool         has_long;       /* if set, a short press acts on release */
    uint8_t      raw;
    uint8_t      stable;
    TickType_t   last_edge;
    int64_t      press_edge_us;  /* us of the FIRST falling edge of this press */
    TickType_t   pressed_at;     /* tick at which debounce accepted the press */
    bool         long_fired;
} button_t;

static button_t s_buttons[BTN_COUNT] = {
    { .gpio = GPIO_NUM_17, .keycode = HID_KEY_W, .key = UI_KEY_UP,    .raw = 1, .stable = 1 },
    { .gpio = GPIO_NUM_5,  .keycode = HID_KEY_A, .key = UI_KEY_LEFT,  .raw = 1, .stable = 1 },
    { .gpio = GPIO_NUM_18, .keycode = HID_KEY_S, .key = UI_KEY_DOWN,  .raw = 1, .stable = 1 },
    { .gpio = GPIO_NUM_19, .keycode = HID_KEY_D, .key = UI_KEY_RIGHT, .raw = 1, .stable = 1 },
    { .gpio = GPIO_NUM_21, .keycode = HID_KEY_E, .key = UI_KEY_OK,    .raw = 1, .stable = 1,
      .long_key = UI_KEY_OK_LONG, .has_long = true },
};

static uint8_t hidd_service_uuid128[] = {
    0xfb, 0x34, 0x9b, 0x5f, 0x80, 0x00, 0x00, 0x80,
    0x00, 0x10, 0x00, 0x00, 0x12, 0x18, 0x00, 0x00,
};

static esp_ble_adv_data_t hidd_adv_data = {
    .set_scan_rsp = false,
    .include_name = true,
    .include_txpower = true,
    .min_interval = ESP_BLE_GAP_CONN_ITVL_MS(7.5),
    .max_interval = ESP_BLE_GAP_CONN_ITVL_MS(20),
    .appearance = 0x03c0,           /* HID Generic */
    .manufacturer_len = 0,
    .p_manufacturer_data = NULL,
    .service_data_len = 0,
    .p_service_data = NULL,
    .service_uuid_len = sizeof(hidd_service_uuid128),
    .p_service_uuid = hidd_service_uuid128,
    .flag = 0x6,
};

static esp_ble_adv_params_t hidd_adv_params = {
    .adv_int_min       = ESP_BLE_GAP_ADV_ITVL_MS(20),
    .adv_int_max       = ESP_BLE_GAP_ADV_ITVL_MS(30),
    .adv_type          = ADV_TYPE_IND,
    .own_addr_type     = BLE_ADDR_TYPE_PUBLIC,
    .channel_map       = ADV_CHNL_ALL,
    .adv_filter_policy = ADV_FILTER_ALLOW_SCAN_ANY_CON_ANY,
};

/* ------------------------------------------------------------------ */

static void apply_conn_interval(bool slow)
{
    if (!sec_conn || !s_peer_valid) {
        s_slow_conn = slow;             /* remembered for the next connection */
        return;
    }
    esp_ble_conn_update_params_t p = {
        .min_int = slow ? BLE_ITVL_SLOW_MIN : BLE_ITVL_FAST_MIN,
        .max_int = slow ? BLE_ITVL_SLOW_MAX : BLE_ITVL_FAST_MAX,
        .latency = slow ? BLE_SLOW_LATENCY : 0,
        .timeout = BLE_TIMEOUT_UNITS,
    };
    memcpy(p.bda, s_peer, sizeof(esp_bd_addr_t));
    esp_err_t err = esp_ble_gap_update_conn_params(&p);
    s_slow_conn = slow;
    ESP_LOGI(TAG, "ขอ BLE interval %s (%d-%d x1.25ms latency %d) -> %s",
             slow ? "ยาว" : "สั้น", p.min_int, p.max_int, p.latency,
             err == ESP_OK ? "ส่งแล้ว" : esp_err_to_name(err));
}

void ble_hid_audio_active(bool active)
{
    if (s_adv_wanted == !active && s_slow_conn == active) {
        return;                         /* already in that state */
    }
    s_adv_wanted = !active;

    if (active) {
        /* Advertising is the expensive half when nothing is connected: it keeps
           transmitting on three channels whether or not anyone is listening. */
        esp_ble_gap_stop_advertising();
    } else if (!sec_conn) {
        esp_ble_gap_start_advertising(&hidd_adv_params);
    }
    apply_conn_interval(active);
    ESP_LOGI(TAG, "เพลง%s -> BLE %s", active ? "เล่น" : "หยุด",
             active ? "หลบให้เสียง (หยุดโฆษณา, interval ยาว)" : "กลับเป็นปกติ");
}

void ble_hid_send_key(uint8_t keycode, bool down)
{
    uint8_t keys[KEY_REPORT_MAX] = {0};
    uint8_t num_key = 0;

    if (down) {
        keys[0] = keycode;
        num_key = 1;
    }
    esp_hidd_send_keyboard_value(hid_conn_id, 0, keys, num_key);
}

/* A HID keyboard report always carries the full set of pressed keys, so the
   same call covers a press and a release; with nothing held the report is
   all-zero, which the host reads as "all up". */
static void hid_send_current_keys(void)
{
    uint8_t keys[KEY_REPORT_MAX] = {0};
    uint8_t num_key = 0;

    for (int i = 0; i < BTN_COUNT && num_key < KEY_REPORT_MAX; i++) {
        if (s_buttons[i].stable == 0) {
            keys[num_key++] = s_buttons[i].keycode;
        }
    }
    esp_hidd_send_keyboard_value(hid_conn_id, 0, keys, num_key);
}

/* ------------------------------------------------------------------ */

static void hidd_event_callback(esp_hidd_cb_event_t event, esp_hidd_cb_param_t *param)
{
    switch (event) {
    case ESP_HIDD_EVENT_REG_FINISH:
        if (param->init_finish.state == ESP_HIDD_INIT_OK) {
            esp_ble_gap_set_device_name(BLE_DEVICE_NAME);
            esp_ble_gap_config_adv_data(&hidd_adv_data);
        }
        break;

    case ESP_HIDD_EVENT_BLE_CONNECT:
        hid_conn_id = param->connect.conn_id;
        ESP_LOGI(TAG, "BLE HID connected");
        break;

    case ESP_HIDD_EVENT_BLE_DISCONNECT:
        sec_conn = false;
        s_peer_valid = false;
        latency_probe_set_connected(false);
        ESP_LOGI(TAG, "BLE HID disconnected");
        /* Do not come back on the air in the middle of a track. */
        if (s_adv_wanted) {
            esp_ble_gap_start_advertising(&hidd_adv_params);
        }
        break;

    default:
        break;
    }
}

static void gap_event_handler(esp_gap_ble_cb_event_t event, esp_ble_gap_cb_param_t *param)
{
    switch (event) {
    case ESP_GAP_BLE_ADV_DATA_SET_COMPLETE_EVT:
        if (s_adv_wanted) {
            esp_ble_gap_start_advertising(&hidd_adv_params);
        }
        break;

    case ESP_GAP_BLE_SEC_REQ_EVT:
        esp_ble_gap_security_rsp(param->ble_security.ble_req.bd_addr, true);
        break;

    case ESP_GAP_BLE_AUTH_CMPL_EVT: {
        esp_bd_addr_t bd_addr;
        memcpy(bd_addr, param->ble_security.auth_cmpl.bd_addr, sizeof(esp_bd_addr_t));
        if (param->ble_security.auth_cmpl.success) {
            sec_conn = true;
            memcpy(s_peer, bd_addr, sizeof(esp_bd_addr_t));
            s_peer_valid = true;
            latency_probe_set_connected(true);
            ESP_LOGI(TAG, "BLE secure connection established");
            /* A host that connects while music is playing gets the long
               interval straight away, not after the next track change. */
            if (s_slow_conn) {
                apply_conn_interval(true);
            }
#if LP_REQUEST_FAST_CONN_PARAMS
            {
                esp_ble_conn_update_params_t p = { .min_int = 6, .max_int = 6,
                                                   .latency = 0, .timeout = 400 };
                memcpy(p.bda, bd_addr, sizeof(esp_bd_addr_t));
                esp_ble_gap_update_conn_params(&p);
            }
#endif
        } else {
            ESP_LOGE(TAG, "BLE pairing failed, reason = 0x%x",
                     param->ble_security.auth_cmpl.fail_reason);
        }
        break;
    }

    /* The interval the host actually granted -- usually the largest single term
       in the radio half of the measurement, and frequently not what was asked
       for in the advertising data. */
    case ESP_GAP_BLE_UPDATE_CONN_PARAMS_EVT:
        latency_probe_note_conn_params(param->update_conn_params.conn_int,
                                       param->update_conn_params.latency,
                                       param->update_conn_params.timeout);
        break;

    default:
        break;
    }
}

/* ------------------------------------------------------------------ */

static void hid_buttons_gpio_init(void)
{
    uint64_t pin_mask = 0;
    for (int i = 0; i < BTN_COUNT; i++) {
        pin_mask |= (1ULL << s_buttons[i].gpio);
    }

    gpio_config_t io_conf = {
        .pin_bit_mask = pin_mask,
        .mode         = GPIO_MODE_INPUT,
        .pull_up_en   = GPIO_PULLUP_ENABLE,     /* buttons are wired to GND */
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type    = GPIO_INTR_DISABLE,
    };
    ESP_ERROR_CHECK(gpio_config(&io_conf));

    /* Seed the debounce state with the level the pins actually have now, so a
       button already held at boot is not reported as a fresh press. */
    TickType_t now = xTaskGetTickCount();
    for (int i = 0; i < BTN_COUNT; i++) {
        uint8_t level = (uint8_t)gpio_get_level(s_buttons[i].gpio);
        s_buttons[i].raw       = level;
        s_buttons[i].stable    = level;
        s_buttons[i].last_edge = now;
        /* A key held at boot must not grow into a long press either (hold E =
           open the menu), and letting it go must not count as a short press. */
        s_buttons[i].pressed_at = now;
        s_buttons[i].long_fired = (level == 0);
    }
}

static void hid_buttons_task(void *arg)
{
    TickType_t poll_ticks     = pdMS_TO_TICKS(BTN_POLL_PERIOD_MS);
    TickType_t debounce_ticks = pdMS_TO_TICKS(BTN_DEBOUNCE_MS);
    TickType_t long_ticks     = pdMS_TO_TICKS(BTN_LONG_PRESS_MS);
    if (poll_ticks == 0)     poll_ticks = 1;
    if (debounce_ticks == 0) debounce_ticks = 1;

    TickType_t last_wake = xTaskGetTickCount();
    hid_buttons_gpio_init();

    while (1) {
        TickType_t now             = xTaskGetTickCount();
        bool       changed         = false;
        int64_t    pressed_edge_us = 0;
        uint8_t    pressed_keycode = 0;
        ui_key_t   keys[BTN_COUNT];
        int        key_count       = 0;

        for (int i = 0; i < BTN_COUNT; i++) {
            button_t *btn = &s_buttons[i];
            uint8_t level = (uint8_t)gpio_get_level(btn->gpio);

            if (level != btn->raw) {
                /* Bouncing: restart the settle window, never block here. */
                btn->raw = level;
                btn->last_edge = now;
                /* The first falling edge while still considered released is the
                   moment the contact actually closed.  Later bounces must not
                   overwrite it, or the measurement would flatter the firmware
                   by hiding part of the debounce window. */
                if (level == 0 && btn->stable == 1 && btn->press_edge_us == 0) {
                    btn->press_edge_us = esp_timer_get_time();
                }
                continue;
            }

            if (level != btn->stable && (now - btn->last_edge) >= debounce_ticks) {
                btn->stable = level;
                changed = true;
                if (level == 0) {
                    pressed_edge_us = btn->press_edge_us;
                    pressed_keycode = btn->keycode;
                    btn->pressed_at = now;
                    btn->long_fired = false;
                    if (!btn->has_long) {
                        keys[key_count++] = btn->key;
                    }
                } else {
                    btn->press_edge_us = 0;   /* released: arm for the next press */
                    /* A key with a long-press meaning can only tell a short press
                       once it is let go before the long press fired. */
                    if (btn->has_long && !btn->long_fired) {
                        keys[key_count++] = btn->key;
                    }
                }
            } else if (btn->has_long && btn->stable == 0 && !btn->long_fired &&
                       (now - btn->pressed_at) >= long_ticks) {
                btn->long_fired = true;
                keys[key_count++] = btn->long_key;
            }
        }

        /* HID first, and the measurement with it.  The menu actions below can
           block for tens of milliseconds -- AVRC waits on the phone, closing the
           menu writes flash -- and doing them first would fold that wait into
           the number the probe reports. */
        if (changed && sec_conn) {
            hid_send_current_keys();
            if (pressed_edge_us != 0) {
                latency_probe_report_press(pressed_edge_us, esp_timer_get_time(),
                                           pressed_keycode);
            }
        }

        /* Local actions run whether or not a BLE host is attached, so the
           speaker still works as a speaker with nothing paired over BLE. */
        for (int k = 0; k < key_count; k++) {
            ui_menu_key(keys[k]);
        }
        ui_menu_tick();

        vTaskDelayUntil(&last_wake, poll_ticks);
    }
}

/* ------------------------------------------------------------------ */

void ble_hid_register(void)
{
    ESP_ERROR_CHECK(esp_hidd_profile_init());
    ESP_ERROR_CHECK(esp_ble_gap_register_callback(gap_event_handler));
    ESP_ERROR_CHECK(esp_hidd_register_callbacks(hidd_event_callback));

    esp_ble_auth_req_t auth_req = ESP_LE_AUTH_BOND;
    esp_ble_io_cap_t   iocap    = ESP_IO_CAP_NONE;
    uint8_t key_size = 16;
    uint8_t init_key = ESP_BLE_ENC_KEY_MASK | ESP_BLE_ID_KEY_MASK;
    uint8_t rsp_key  = ESP_BLE_ENC_KEY_MASK | ESP_BLE_ID_KEY_MASK;
    esp_ble_gap_set_security_param(ESP_BLE_SM_AUTHEN_REQ_MODE, &auth_req, sizeof(uint8_t));
    esp_ble_gap_set_security_param(ESP_BLE_SM_IOCAP_MODE, &iocap, sizeof(uint8_t));
    esp_ble_gap_set_security_param(ESP_BLE_SM_MAX_KEY_SIZE, &key_size, sizeof(uint8_t));
    esp_ble_gap_set_security_param(ESP_BLE_SM_SET_INIT_KEY, &init_key, sizeof(uint8_t));
    esp_ble_gap_set_security_param(ESP_BLE_SM_SET_RSP_KEY, &rsp_key, sizeof(uint8_t));

#if HID_BUTTONS_ENABLED
    /* 4 KB: key handling can now reach the EQ and NVS code. */
    xTaskCreate(hid_buttons_task, "hid_buttons", 4096, NULL, 5, NULL);
#else
    (void)hid_buttons_task;
    ESP_LOGI(TAG, "physical buttons off: the touch screen is the control");
#endif

    ESP_LOGI(TAG, "BLE HID พร้อม - ค้นหาชื่อ \"%s\"", BLE_DEVICE_NAME);
    ESP_LOGI(TAG, "ปุ่ม: W=เสียงขึ้น  S=เสียงลง  A=เพลงก่อนหน้า  D=เพลงถัดไป  E=เล่น/หยุด  กด E ค้าง=เมนู EQ");
}

bool ble_hid_handle_command(const char *line)
{
    if (strncasecmp(line, "BLE", 3) != 0 || (line[3] != '\0' && line[3] != ' ')) {
        return false;
    }

    char word[16] = "", arg[16] = "";
    int  n = sscanf(line + 3, "%15s %15s", word, arg);

    if (n <= 0 || strcasecmp(word, "STAT") == 0) {
        /* nothing to set: fall through to the state line below */

    } else if (strcasecmp(word, "SLOW") == 0) {
        apply_conn_interval(true);

    } else if (strcasecmp(word, "FAST") == 0) {
        apply_conn_interval(false);

    } else if (strcasecmp(word, "ADV") == 0 && n >= 2) {
        s_adv_wanted = (strcasecmp(arg, "ON") == 0);
        if (s_adv_wanted && !sec_conn) {
            esp_ble_gap_start_advertising(&hidd_adv_params);
        } else if (!s_adv_wanted) {
            esp_ble_gap_stop_advertising();
        }

    } else {
        printf("LOG BLE commands: BLE | BLE SLOW | BLE FAST | BLE ADV ON|OFF\n");
        return true;
    }

    printf("BLE conn=%d slow=%d adv_wanted=%d\n",
           sec_conn ? 1 : 0, s_slow_conn ? 1 : 0, s_adv_wanted ? 1 : 0);
    return true;
}

int ble_hid_button_gpio(int index)
{
    return (index >= 0 && index < BTN_COUNT) ? (int)s_buttons[index].gpio : -1;
}

int ble_hid_button_count(void) { return BTN_COUNT; }
