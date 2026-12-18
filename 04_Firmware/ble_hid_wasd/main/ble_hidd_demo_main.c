/*
 * SPDX-FileCopyrightText: 2021-2025 Espressif Systems (Shanghai) CO LTD
 *
 * SPDX-License-Identifier: Unlicense OR CC0-1.0
 */

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/event_groups.h"
#include "esp_system.h"
#include "esp_wifi.h"
#include "esp_event.h"
#include "esp_log.h"
#include "nvs_flash.h"
#include "esp_bt.h"

#include "esp_hidd_prf_api.h"
#include "esp_bt_defs.h"
#include "esp_gap_ble_api.h"
#include "esp_gatts_api.h"
#include "esp_gatt_defs.h"
#include "esp_bt_main.h"
#include "esp_bt_device.h"
#include "driver/gpio.h"
#include "esp_timer.h"
#include "hid_dev.h"
#include "latency_probe.h"

/* Ask the host for a faster connection interval once the link is up.
 *
 * Leave this at 0 for the first measurement run: it keeps the firmware exactly
 * as it was, so the numbers you collect are a baseline of the real thing.
 * Then set it to 1, flash again, and re-run -- the difference is what the
 * connection interval alone was costing.
 *
 * The advertising data already carries a preferred range, but that is only a
 * hint; Windows in particular routinely ignores it and picks its own interval.
 * This sends an explicit request after connecting instead. */
#define LP_REQUEST_FAST_CONN_PARAMS  0

/**
 * Brief:
 * This example Implemented BLE HID device profile related functions, in which the HID device
 * has 4 Reports (1 is mouse, 2 is keyboard and LED, 3 is Consumer Devices, 4 is Vendor devices).
 * Users can choose different reports according to their own application scenarios.
 * BLE HID profile inheritance and USB HID class.
 */

/**
 * Note:
 * 1. Win10 does not support vendor report , So SUPPORT_REPORT_VENDOR is always set to FALSE, it defines in hidd_le_prf_int.h
 * 2. Update connection parameters are not allowed during iPhone HID encryption, slave turns
 * off the ability to automatically update connection parameters during encryption.
 * 3. After our HID device is connected, the iPhones write 1 to the Report Characteristic Configuration Descriptor,
 * even if the HID encryption is not completed. This should actually be written 1 after the HID encryption is completed.
 * we modify the permissions of the Report Characteristic Configuration Descriptor to `ESP_GATT_PERM_READ | ESP_GATT_PERM_WRITE_ENCRYPTED`.
 * if you got `GATT_INSUF_ENCRYPTION` error, please ignore.
 */

#define HID_DEMO_TAG "HID_DEMO"


static uint16_t hid_conn_id = 0;
static bool sec_conn = false;
#define CHAR_DECLARATION_SIZE   (sizeof(uint8_t))

/* ---------------------------------------------------------------------------
 * Button -> keyboard key mapping (ESP32 Dev Module)
 *
 * Each button connects its GPIO to GND. The internal pull-up keeps the pin
 * high while the button is released, so a pressed button reads level 0
 * (active-low).
 * ------------------------------------------------------------------------- */
#define BTN_POLL_PERIOD_MS      5       /* how often the task samples the pins */
#define BTN_DEBOUNCE_MS         20      /* level must stay stable this long    */
#define BTN_COUNT               5
#define KEY_REPORT_MAX          6       /* HID boot keyboard: 6 keycodes max   */

typedef struct {
    gpio_num_t  gpio;           /* pin the button is wired to                  */
    uint8_t     keycode;        /* HID usage sent for this button              */
    uint8_t     raw;            /* last raw sample                             */
    uint8_t     stable;         /* debounced level (0 = pressed, active-low)   */
    TickType_t  last_edge;      /* tick of the last raw level change           */
    int64_t     press_edge_us;  /* us of the FIRST falling edge of this press  */
} button_t;

static button_t s_buttons[BTN_COUNT] = {
    { GPIO_NUM_17, HID_KEY_W, 1, 1, 0, 0 },
    { GPIO_NUM_5,  HID_KEY_A, 1, 1, 0, 0 },
    { GPIO_NUM_18, HID_KEY_S, 1, 1, 0, 0 },
    { GPIO_NUM_19, HID_KEY_D, 1, 1, 0, 0 },
    { GPIO_NUM_21, HID_KEY_E, 1, 1, 0, 0 },
};

static void hidd_event_callback(esp_hidd_cb_event_t event, esp_hidd_cb_param_t *param);

#define HIDD_DEVICE_NAME            "HID"
static uint8_t hidd_service_uuid128[] = {
    /* LSB <--------------------------------------------------------------------------------> MSB */
    //first uuid, 16bit, [12],[13] is the value
    0xfb, 0x34, 0x9b, 0x5f, 0x80, 0x00, 0x00, 0x80, 0x00, 0x10, 0x00, 0x00, 0x12, 0x18, 0x00, 0x00,
};

static esp_ble_adv_data_t hidd_adv_data = {
    .set_scan_rsp = false,
    .include_name = true,
    .include_txpower = true,
    .min_interval = ESP_BLE_GAP_CONN_ITVL_MS(7.5), //slave connection min interval
    .max_interval = ESP_BLE_GAP_CONN_ITVL_MS(20), //slave connection max interval
    .appearance = 0x03c0,       //HID Generic,
    .manufacturer_len = 0,
    .p_manufacturer_data =  NULL,
    .service_data_len = 0,
    .p_service_data = NULL,
    .service_uuid_len = sizeof(hidd_service_uuid128),
    .p_service_uuid = hidd_service_uuid128,
    .flag = 0x6,
};

static esp_ble_adv_params_t hidd_adv_params = {
    .adv_int_min        = ESP_BLE_GAP_ADV_ITVL_MS(20),
    .adv_int_max        = ESP_BLE_GAP_ADV_ITVL_MS(30),
    .adv_type           = ADV_TYPE_IND,
    .own_addr_type      = BLE_ADDR_TYPE_PUBLIC,
    //.peer_addr            =
    //.peer_addr_type       =
    .channel_map        = ADV_CHNL_ALL,
    .adv_filter_policy = ADV_FILTER_ALLOW_SCAN_ANY_CON_ANY,
};


static void hidd_event_callback(esp_hidd_cb_event_t event, esp_hidd_cb_param_t *param)
{
    switch(event) {
        case ESP_HIDD_EVENT_REG_FINISH: {
            if (param->init_finish.state == ESP_HIDD_INIT_OK) {
                //esp_bd_addr_t rand_addr = {0x04,0x11,0x11,0x11,0x11,0x05};
                esp_ble_gap_set_device_name(HIDD_DEVICE_NAME);
                esp_ble_gap_config_adv_data(&hidd_adv_data);

            }
            break;
        }
        case ESP_BAT_EVENT_REG: {
            break;
        }
        case ESP_HIDD_EVENT_DEINIT_FINISH:
	     break;
		case ESP_HIDD_EVENT_BLE_CONNECT: {
            ESP_LOGI(HID_DEMO_TAG, "ESP_HIDD_EVENT_BLE_CONNECT");
            hid_conn_id = param->connect.conn_id;
            break;
        }
        case ESP_HIDD_EVENT_BLE_DISCONNECT: {
            sec_conn = false;
            latency_probe_set_connected(false);
            ESP_LOGI(HID_DEMO_TAG, "ESP_HIDD_EVENT_BLE_DISCONNECT");
            esp_ble_gap_start_advertising(&hidd_adv_params);
            break;
        }
        case ESP_HIDD_EVENT_BLE_VENDOR_REPORT_WRITE_EVT: {
            ESP_LOGI(HID_DEMO_TAG, "%s, ESP_HIDD_EVENT_BLE_VENDOR_REPORT_WRITE_EVT", __func__);
            ESP_LOG_BUFFER_HEX(HID_DEMO_TAG, param->vendor_write.data, param->vendor_write.length);
            break;
        }
        case ESP_HIDD_EVENT_BLE_LED_REPORT_WRITE_EVT: {
            ESP_LOGI(HID_DEMO_TAG, "ESP_HIDD_EVENT_BLE_LED_REPORT_WRITE_EVT");
            ESP_LOG_BUFFER_HEX(HID_DEMO_TAG, param->led_write.data, param->led_write.length);
            break;
        }
        default:
            break;
    }
    return;
}

static void gap_event_handler(esp_gap_ble_cb_event_t event, esp_ble_gap_cb_param_t *param)
{
    switch (event) {
    case ESP_GAP_BLE_ADV_DATA_SET_COMPLETE_EVT:
        esp_ble_gap_start_advertising(&hidd_adv_params);
        break;
     case ESP_GAP_BLE_SEC_REQ_EVT:
        for(int i = 0; i < ESP_BD_ADDR_LEN; i++) {
             ESP_LOGD(HID_DEMO_TAG, "%x:",param->ble_security.ble_req.bd_addr[i]);
        }
        esp_ble_gap_security_rsp(param->ble_security.ble_req.bd_addr, true);
	 break;
     case ESP_GAP_BLE_AUTH_CMPL_EVT:
        esp_bd_addr_t bd_addr;
        memcpy(bd_addr, param->ble_security.auth_cmpl.bd_addr, sizeof(esp_bd_addr_t));
        ESP_LOGI(HID_DEMO_TAG, "remote BD_ADDR: %08x%04x",\
                (bd_addr[0] << 24) + (bd_addr[1] << 16) + (bd_addr[2] << 8) + bd_addr[3],
                (bd_addr[4] << 8) + bd_addr[5]);
        ESP_LOGI(HID_DEMO_TAG, "address type = %d", param->ble_security.auth_cmpl.addr_type);
        ESP_LOGI(HID_DEMO_TAG, "pair status = %s",param->ble_security.auth_cmpl.success ? "success" : "fail");
        if (param->ble_security.auth_cmpl.success) {
            sec_conn = true;
            latency_probe_set_connected(true);
            ESP_LOGI(HID_DEMO_TAG, "secure connection established.");
#if LP_REQUEST_FAST_CONN_PARAMS
            {
                esp_ble_conn_update_params_t p = { .min_int = 6, .max_int = 6,   /* 7.5 ms */
                                                   .latency = 0, .timeout = 400 };
                memcpy(p.bda, bd_addr, sizeof(esp_bd_addr_t));
                esp_ble_gap_update_conn_params(&p);
            }
#endif
        } else {
            ESP_LOGE(HID_DEMO_TAG, "pairing failed, reason = 0x%x",
                     param->ble_security.auth_cmpl.fail_reason);
        }
        break;
    /* The interval the host actually granted -- usually the largest single
       term in the radio half of the measurement, and frequently not the value
       requested in the advertising data. */
    case ESP_GAP_BLE_UPDATE_CONN_PARAMS_EVT:
        latency_probe_note_conn_params(param->update_conn_params.conn_int,
                                       param->update_conn_params.latency,
                                       param->update_conn_params.timeout);
        break;
    default:
        break;
    }
}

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
    }
}

/* Build and send the report describing every key that is currently held.
   A HID keyboard report always carries the full set of pressed keys, so the
   same call covers both a press (key added) and a release (key removed);
   with no key held the report is all-zero, which the host reads as "all up". */
static void hid_send_current_keys(void)
{
    uint8_t keys[KEY_REPORT_MAX] = {0};
    uint8_t num_key = 0;

    for (int i = 0; i < BTN_COUNT && num_key < KEY_REPORT_MAX; i++) {
        if (s_buttons[i].stable == 0) {         /* active-low: 0 = pressed */
            keys[num_key++] = s_buttons[i].keycode;
        }
    }

    esp_hidd_send_keyboard_value(hid_conn_id, 0, keys, num_key);
}

/* Used by the latency probe's auto-fire, which deliberately bypasses the GPIO
   path so it measures the radio and host stack without the debounce window. */
static void lp_send_key(uint8_t keycode, bool down)
{
    uint8_t keys[KEY_REPORT_MAX] = {0};
    uint8_t num_key = 0;

    if (down) {
        keys[0] = keycode;
        num_key = 1;
    }
    esp_hidd_send_keyboard_value(hid_conn_id, 0, keys, num_key);
}

void hid_buttons_task(void *pvParameters)
{
    /* At the default 100 Hz FreeRTOS tick one tick is 10 ms, so a period
       shorter than that rounds down to zero ticks -- which trips an assert
       inside xTaskDelayUntil(). Clamp both intervals to at least one tick so
       the task works whatever CONFIG_FREERTOS_HZ is set to. */
    TickType_t poll_ticks     = pdMS_TO_TICKS(BTN_POLL_PERIOD_MS);
    TickType_t debounce_ticks = pdMS_TO_TICKS(BTN_DEBOUNCE_MS);
    if (poll_ticks == 0) {
        poll_ticks = 1;
    }
    if (debounce_ticks == 0) {
        debounce_ticks = 1;
    }

    TickType_t last_wake = xTaskGetTickCount();

    hid_buttons_gpio_init();

    while (1) {
        TickType_t now = xTaskGetTickCount();
        bool changed = false;
        int64_t pressed_edge_us = 0;
        uint8_t pressed_keycode = 0;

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
                } else {
                    btn->press_edge_us = 0;   /* released: arm for the next press */
                }
                ESP_LOGI(HID_DEMO_TAG, "GPIO%d key 0x%02x %s",
                         btn->gpio, btn->keycode, level == 0 ? "pressed" : "released");
            }
        }

        if (changed && sec_conn) {
            hid_send_current_keys();
            if (pressed_edge_us != 0) {
                latency_probe_report_press(pressed_edge_us, esp_timer_get_time(),
                                           pressed_keycode);
            }
        }

        vTaskDelayUntil(&last_wake, poll_ticks);
    }
}


void app_main(void)
{
    esp_err_t ret;

    // Initialize NVS.
    ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }
    ESP_ERROR_CHECK( ret );

    ESP_ERROR_CHECK(esp_bt_controller_mem_release(ESP_BT_MODE_CLASSIC_BT));

    esp_bt_controller_config_t bt_cfg = BT_CONTROLLER_INIT_CONFIG_DEFAULT();
    ret = esp_bt_controller_init(&bt_cfg);
    if (ret) {
        ESP_LOGE(HID_DEMO_TAG, "%s initialize controller failed", __func__);
        return;
    }

    ret = esp_bt_controller_enable(ESP_BT_MODE_BLE);
    if (ret) {
        ESP_LOGE(HID_DEMO_TAG, "%s enable controller failed", __func__);
        return;
    }

    esp_bluedroid_config_t cfg = BT_BLUEDROID_INIT_CONFIG_DEFAULT();
    ret = esp_bluedroid_init_with_cfg(&cfg);
    if (ret) {
        ESP_LOGE(HID_DEMO_TAG, "%s init bluedroid failed", __func__);
        return;
    }

    ret = esp_bluedroid_enable();
    if (ret) {
        ESP_LOGE(HID_DEMO_TAG, "%s init bluedroid failed", __func__);
        return;
    }

    if((ret = esp_hidd_profile_init()) != ESP_OK) {
        ESP_LOGE(HID_DEMO_TAG, "%s init bluedroid failed", __func__);
    }

    ///register the callback function to the gap module
    esp_ble_gap_register_callback(gap_event_handler);
    esp_hidd_register_callbacks(hidd_event_callback);

    /* set the security iocap & auth_req & key size & init key response key parameters to the stack*/
    esp_ble_auth_req_t auth_req = ESP_LE_AUTH_BOND;     //bonding with peer device after authentication
    esp_ble_io_cap_t iocap = ESP_IO_CAP_NONE;           //set the IO capability to No output No input
    uint8_t key_size = 16;      //the key size should be 7~16 bytes
    uint8_t init_key = ESP_BLE_ENC_KEY_MASK | ESP_BLE_ID_KEY_MASK;
    uint8_t rsp_key = ESP_BLE_ENC_KEY_MASK | ESP_BLE_ID_KEY_MASK;
    esp_ble_gap_set_security_param(ESP_BLE_SM_AUTHEN_REQ_MODE, &auth_req, sizeof(uint8_t));
    esp_ble_gap_set_security_param(ESP_BLE_SM_IOCAP_MODE, &iocap, sizeof(uint8_t));
    esp_ble_gap_set_security_param(ESP_BLE_SM_MAX_KEY_SIZE, &key_size, sizeof(uint8_t));
    /* If your BLE device act as a Slave, the init_key means you hope which types of key of the master should distribute to you,
    and the response key means which key you can distribute to the Master;
    If your BLE device act as a master, the response key means you hope which types of key of the slave should distribute to you,
    and the init key means which key you can distribute to the slave. */
    esp_ble_gap_set_security_param(ESP_BLE_SM_SET_INIT_KEY, &init_key, sizeof(uint8_t));
    esp_ble_gap_set_security_param(ESP_BLE_SM_SET_RSP_KEY, &rsp_key, sizeof(uint8_t));

    int lp_gpios[BTN_COUNT];
    for (int i = 0; i < BTN_COUNT; i++) {
        lp_gpios[i] = (int)s_buttons[i].gpio;
    }
    latency_probe_init(lp_send_key, lp_gpios, BTN_COUNT);

    xTaskCreate(&hid_buttons_task, "hid_buttons", 3072, NULL, 5, NULL);
}
