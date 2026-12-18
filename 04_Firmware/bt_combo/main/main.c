/*
 * bt_combo -- A2DP sink and BLE HID keyboard on one ESP32.
 *
 * The two halves used to be separate firmwares because each released the other
 * radio's memory at boot: bt_speaker dropped BLE, ble_hid_wasd dropped Classic.
 * Running both means the controller has to come up in dual mode (BTDM) and
 * neither release may happen, which is the single most important difference
 * between this file and the two it replaces.
 *
 * Bring-up order matters: controller, then Bluedroid, then the profiles.  Both
 * profile modules assume a running stack and register onto it.
 */

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "esp_log.h"
#include "esp_err.h"
#include "esp_system.h"
#include "esp_heap_caps.h"
#include "nvs_flash.h"
#include "nvs.h"

#include "esp_bt.h"
#include "esp_bt_main.h"
#include "esp_bt_device.h"
#include "esp_gap_bt_api.h"

#include "audio.h"
#include "litejam.h"
#include "latency_probe.h"
#include "ui_menu.h"
#include "tft_ui.h"

static const char *TAG = "bt_combo";

#define BT_CLASSIC_NAME "ESP32 Speaker LEx"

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

static void bluetooth_setup(void)
{
    /* No esp_bt_controller_mem_release here.  Both radios are in use, and
       releasing either one is exactly what made the two original firmwares
       mutually exclusive. */
    esp_bt_controller_config_t bt_cfg = BT_CONTROLLER_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_bt_controller_init(&bt_cfg));
    ESP_ERROR_CHECK(esp_bt_controller_enable(ESP_BT_MODE_BTDM));

    ESP_ERROR_CHECK(esp_bluedroid_init());
    ESP_ERROR_CHECK(esp_bluedroid_enable());

    ESP_ERROR_CHECK(esp_bt_gap_set_device_name(BT_CLASSIC_NAME));

    audio_bt_register();     /* A2DP sink + AVRC, Classic */
    litejam_init();          /* BLE central: lights on a Lite Jam guitar.
                                The BLE HID keyboard was removed on 5 Dec 2026:
                                its buttons were gone, and the RAM it held is
                                what the guitar link needs. */
}

void app_main(void)
{
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);

    log_reset_reason();      /* after nvs_flash_init: it uses NVS for the counter */

    ESP_ERROR_CHECK(audio_init());
    ui_menu_init();
    bluetooth_setup();
    tft_ui_start();          /* the menu on the screen; harmless with none attached */

    latency_probe_init(NULL);   /* no HID any more: auto-fire is off */

    /* Dual mode is the memory-hungry configuration, and running out of heap
       shows up later as a Bluetooth link that will not come up rather than as
       an obvious allocation failure.  Print what is left so the cause is
       visible at boot instead of being guessed at. */
    ESP_LOGI(TAG, "free heap after bring-up: %u bytes (largest block %u)",
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL),
             (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL));
}
