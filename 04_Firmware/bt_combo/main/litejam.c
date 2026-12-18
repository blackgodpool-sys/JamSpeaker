/* litejam.c -- see litejam.h. */

#include "litejam.h"

#include <ctype.h>
#include <inttypes.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <strings.h>

#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "nvs.h"
#include "esp_gap_ble_api.h"
#include "esp_gattc_api.h"
#include "esp_gatt_defs.h"

#include "audio.h"

static const char *TAG = "litejam";

#define LJ_APP_ID          0x4A
#define LJ_SVC_UUID        0x00EE
#define LJ_CHR_SETUP       0xEE05
#define LJ_CHR_LEVEL       0xEE06
/* One radio carries both the A2DP music (Classic) and this link (BLE), and
   every BLE event is air time the music does not get.  14 Dec: with a 30-50 ms
   interval, a write every 50 ms and a 19 % duty scan, turning the lights on made
   the music drop out.  So: a 60-75 ms interval, a write only when the level has
   moved, a 9 % scan in shorter bursts, and the controller's auto latency on. */
#define LJ_PERIOD_MS       60          /* level checked ~16 times a second */
#define LJ_CONN_MIN        48          /* 60 ms (1.25 ms units) */
#define LJ_CONN_MAX        60          /* 75 ms */
#define LJ_CONN_TIMEOUT    400         /* 4 s (10 ms units) */
#define LJ_KEEPALIVE_MS    1000        /* an unchanged level is re-sent this often */
#define LJ_SCAN_S          10          /* one scan burst ... */
#define LJ_SCAN_REST_MS    10000       /* ... then a rest, so A2DP gets the air */
#define LJ_NAME_MATCH      "lite jam"

/* The level scale.  14 Dec: a fixed -45..-6 dBFS scale sat at ~80 the whole
   song (modern masters barely move in loudness), so the bar stood still near the
   top.  Now the scale follows the song: a slow average of its loudness shows as
   LJ_AVG_AT, and each beat lifts the bar from there -- LJ_SPAN_DB above the
   average is full.  Below LJ_GATE_DB it is silence. */
#define LJ_GATE_DB         (-55.0f)
#define LJ_AVG_AT          35.0f       /* where the song's average loudness sits, % */
#define LJ_SPAN_DB         7.0f        /* dB above the average to fill the bar */
#define LJ_AVG_TAU_S       4.0f        /* how fast the scale follows the song */
#define LJ_BASS_WEIGHT     2.0f        /* kick and bass count extra: they carry the beat */
#define LJ_RELEASE         0.55f       /* per tick: the bar keeps 55 % of its height */

/* ------------------------------------------------------------------ state */

static portMUX_TYPE   s_mux = portMUX_INITIALIZER_UNLOCKED;
static lj_status_t    s_st = { .state = LJ_OFF, .mode = 1, .brightness = 80 };
static esp_gatt_if_t  s_gattc_if = ESP_GATT_IF_NONE;
static uint16_t       s_conn_id;
static esp_bd_addr_t  s_peer;
/* tuning from the console (LJ PERIOD / LJ ITVL / LJ HOLD), to find by measurement
   the fastest light updates the music can share the radio with */
static uint32_t       s_period_ms = LJ_PERIOD_MS;
static bool           s_hold;                 /* stay connected, send no levels */
static bool           s_connected;
static uint16_t       s_svc_start, s_svc_end;
static uint16_t       s_h_setup, s_h_level;
static bool           s_scanning;
static int64_t        s_rest_until_us;
static bool           s_setup_dirty;          /* EE05 needs (re)sending */
static volatile bool  s_congested;            /* the stack's send queue is full */

/* energy from the audio writer, read and cleared by the sender task */
static portMUX_TYPE   s_emux = portMUX_INITIALIZER_UNLOCKED;
static double         s_energy, s_energy_bass;
static uint32_t       s_energy_n;

/* how the level moved since the last "LJ" query: tells a lively bar from a stuck one */
static float          s_q_sum, s_q_sq, s_q_db_avg;
static uint32_t       s_q_n, s_q_sent0;
static int64_t        s_q_since_us;

static void set_state(lj_state_t s)
{
    portENTER_CRITICAL(&s_mux);
    lj_state_t was = s_st.state;
    s_st.state = s;
    portEXIT_CRITICAL(&s_mux);
    if (was != s) {
        ESP_LOGI(TAG, "%s -> %s", litejam_state_name(was), litejam_state_name(s));
    }
}

const char *litejam_state_name(lj_state_t s)
{
    static const char *const N[] = { "off", "scanning", "connecting", "discovering",
                                     "streaming", "no-light-service" };
    return (unsigned)s < sizeof(N) / sizeof(N[0]) ? N[s] : "?";
}

void litejam_status(lj_status_t *out)
{
    portENTER_CRITICAL(&s_mux);
    *out = s_st;
    portEXIT_CRITICAL(&s_mux);
}

/* ------------------------------------------------------------------ settings */

static void save_settings(void)
{
    nvs_handle_t h;
    if (nvs_open("litejam", NVS_READWRITE, &h) == ESP_OK) {
        nvs_set_u8(h, "on", s_st.enabled ? 1 : 0);
        nvs_set_u8(h, "mode", s_st.mode);
        nvs_set_u8(h, "bright", s_st.brightness);
        nvs_commit(h);
        nvs_close(h);
    }
}

static void load_settings(void)
{
    nvs_handle_t h;
    if (nvs_open("litejam", NVS_READONLY, &h) == ESP_OK) {
        uint8_t v;
        if (nvs_get_u8(h, "on", &v) == ESP_OK) s_st.enabled = v != 0;
        if (nvs_get_u8(h, "mode", &v) == ESP_OK && v >= 1 && v <= 3) s_st.mode = v;
        if (nvs_get_u8(h, "bright", &v) == ESP_OK && v <= 100) s_st.brightness = v;
        nvs_close(h);
    }
}

/* ------------------------------------------------------------------ scanning */

static esp_ble_scan_params_t s_scan_params = {
    .scan_type          = BLE_SCAN_TYPE_ACTIVE,      /* the name is in the scan response */
    .own_addr_type      = BLE_ADDR_TYPE_PUBLIC,
    .scan_filter_policy = BLE_SCAN_FILTER_ALLOW_ALL,
    .scan_interval      = 0x200,                     /* 320 ms ... */
    .scan_window        = 0x30,                      /* ... listening 30 ms of it: ~9 % */
    .scan_duplicate     = BLE_SCAN_DUPLICATE_DISABLE,
};

static void start_scan(void)
{
    if (s_scanning || s_connected || !s_st.enabled) {
        return;
    }
    set_state(LJ_SCANNING);
    esp_ble_gap_set_scan_params(&s_scan_params);  /* scanning starts on its completion */
}

static bool name_matches(const uint8_t *name, uint8_t len)
{
    char buf[32];
    size_t n = len < sizeof(buf) - 1 ? len : sizeof(buf) - 1;
    for (size_t i = 0; i < n; i++) {
        buf[i] = (char)tolower(name[i]);
    }
    buf[n] = '\0';
    return strstr(buf, LJ_NAME_MATCH) != NULL || strstr(buf, "litejam") != NULL;
}

static void gap_cb(esp_gap_ble_cb_event_t event, esp_ble_gap_cb_param_t *p)
{
    switch (event) {
    case ESP_GAP_BLE_SCAN_PARAM_SET_COMPLETE_EVT:
        if (s_st.enabled && !s_connected) {
            esp_ble_gap_start_scanning(LJ_SCAN_S);
        }
        break;

    case ESP_GAP_BLE_SCAN_START_COMPLETE_EVT:
        s_scanning = p->scan_start_cmpl.status == ESP_BT_STATUS_SUCCESS;
        if (!s_scanning) {
            ESP_LOGW(TAG, "scan did not start: %d", p->scan_start_cmpl.status);
        }
        break;

    case ESP_GAP_BLE_SCAN_RESULT_EVT: {
        struct ble_scan_result_evt_param *r = &p->scan_rst;
        if (r->search_evt == ESP_GAP_SEARCH_INQ_CMPL_EVT) {
            /* the burst ran out without a guitar: rest, then try again */
            s_scanning = false;
            s_rest_until_us = esp_timer_get_time() + LJ_SCAN_REST_MS * 1000LL;
            break;
        }
        if (r->search_evt != ESP_GAP_SEARCH_INQ_RES_EVT || s_connected) {
            break;
        }
        uint8_t len = 0;
        uint8_t *name = esp_ble_resolve_adv_data_by_type(r->ble_adv, r->adv_data_len + r->scan_rsp_len,
                                                         ESP_BLE_AD_TYPE_NAME_CMPL, &len);
        if (!name) {
            name = esp_ble_resolve_adv_data_by_type(r->ble_adv, r->adv_data_len + r->scan_rsp_len,
                                                    ESP_BLE_AD_TYPE_NAME_SHORT, &len);
        }
        if (!name || !name_matches(name, len)) {
            break;
        }
        portENTER_CRITICAL(&s_mux);
        size_t n = len < sizeof(s_st.name) - 1 ? len : sizeof(s_st.name) - 1;
        memcpy(s_st.name, name, n);
        s_st.name[n] = '\0';
        s_st.rssi = r->rssi;
        portEXIT_CRITICAL(&s_mux);
        ESP_LOGI(TAG, "found \"%s\" rssi %d, connecting", s_st.name, r->rssi);
        esp_ble_gap_stop_scanning();
        s_scanning = false;
        set_state(LJ_CONNECTING);
        {
            /* open straight at the final interval, and listen for the guitar at
               the scan's duty -- the default open listens 50 % of the time */
            static const esp_ble_conn_params_t cp = {
                .scan_interval = 0x100, .scan_window = 0x30,
                .interval_min = LJ_CONN_MIN, .interval_max = LJ_CONN_MAX,
                .latency = 0, .supervision_timeout = LJ_CONN_TIMEOUT,
            };
            esp_ble_gatt_creat_conn_params_t o = {
                .remote_addr_type = r->ble_addr_type, .is_direct = true, .is_aux = false,
                .own_addr_type = BLE_ADDR_TYPE_PUBLIC, .phy_mask = ESP_BLE_PHY_1M_PREF_MASK,
                .phy_1m_conn_params = &cp,
            };
            memcpy(o.remote_bda, r->bda, sizeof(esp_bd_addr_t));
            esp_ble_gattc_enh_open(s_gattc_if, &o);
        }
        break;
    }

    case ESP_GAP_BLE_UPDATE_CONN_PARAMS_EVT:
        /* the guitar may ask for its own interval: log it, it costs music air time */
        ESP_LOGI(TAG, "interval now %u x 1.25 ms (status %d)",
                 (unsigned)p->update_conn_params.conn_int, p->update_conn_params.status);
        break;

    case ESP_GAP_BLE_SCAN_STOP_COMPLETE_EVT:
        s_scanning = false;
        break;

    default:
        break;
    }
}

/* ------------------------------------------------------------------ GATT */

static void send_setup(void)
{
    if (!s_connected || !s_h_setup) {
        return;
    }
    /* mode, brightness, colour mode (0 = rainbow), RGB, inlay RGB */
    uint8_t v[9] = { s_st.mode, s_st.brightness, 0, 0, 255, 0, 255, 255, 255 };
    esp_err_t err = esp_ble_gattc_write_char(s_gattc_if, s_conn_id, s_h_setup, sizeof(v), v,
                                             ESP_GATT_WRITE_TYPE_RSP, ESP_GATT_AUTH_REQ_NONE);
    s_setup_dirty = err != ESP_OK;
    ESP_LOGI(TAG, "setup sent: mode %u brightness %u (%s)", s_st.mode, s_st.brightness,
             esp_err_to_name(err));
}

static uint16_t find_char(uint16_t uuid16)
{
    esp_bt_uuid_t u = { .len = ESP_UUID_LEN_16, .uuid = { .uuid16 = uuid16 } };
    esp_gattc_char_elem_t el;
    uint16_t count = 1;
    if (esp_ble_gattc_get_char_by_uuid(s_gattc_if, s_conn_id, s_svc_start, s_svc_end, u,
                                       &el, &count) == ESP_GATT_OK && count > 0) {
        return el.char_handle;
    }
    return 0;
}

static void gattc_cb(esp_gattc_cb_event_t event, esp_gatt_if_t gattc_if, esp_ble_gattc_cb_param_t *p)
{
    switch (event) {
    case ESP_GATTC_REG_EVT:
        if (p->reg.status == ESP_GATT_OK) {
            s_gattc_if = gattc_if;
            ESP_LOGI(TAG, "GATT client ready");
            start_scan();
        }
        break;

    case ESP_GATTC_OPEN_EVT:
        if (p->open.status != ESP_GATT_OK) {
            ESP_LOGW(TAG, "connect failed: %d", p->open.status);
            set_state(s_st.enabled ? LJ_SCANNING : LJ_OFF);
            s_rest_until_us = esp_timer_get_time() + 2000000LL;
            break;
        }
        s_conn_id = p->open.conn_id;
        memcpy(s_peer, p->open.remote_bda, sizeof(esp_bd_addr_t));
        s_connected = true;
        s_svc_start = s_svc_end = s_h_setup = s_h_level = 0;
        s_congested = false;
        set_state(LJ_DISCOVERING);
        {
            esp_bt_uuid_t svc = { .len = ESP_UUID_LEN_16, .uuid = { .uuid16 = LJ_SVC_UUID } };
            esp_ble_gattc_search_service(gattc_if, s_conn_id, &svc);
        }
        break;

    case ESP_GATTC_SEARCH_RES_EVT:
        if (p->search_res.srvc_id.uuid.len == ESP_UUID_LEN_16 &&
            p->search_res.srvc_id.uuid.uuid.uuid16 == LJ_SVC_UUID) {
            s_svc_start = p->search_res.start_handle;
            s_svc_end = p->search_res.end_handle;
        }
        break;

    case ESP_GATTC_SEARCH_CMPL_EVT:
        if (s_svc_start) {
            s_h_setup = find_char(LJ_CHR_SETUP);
            s_h_level = find_char(LJ_CHR_LEVEL);
        }
        if (!s_h_setup || !s_h_level) {
            ESP_LOGW(TAG, "no light service (EE05/EE06) on this device; disconnecting");
            set_state(LJ_NO_SERVICE);
            esp_ble_gattc_close(gattc_if, s_conn_id);
            break;
        }
        ESP_LOGI(TAG, "light service found: EE05 handle %u, EE06 handle %u", s_h_setup, s_h_level);
        portENTER_CRITICAL(&s_mux);
        s_st.sent = s_st.send_fail = 0;
        portEXIT_CRITICAL(&s_mux);
        send_setup();
        set_state(LJ_STREAMING);
        ESP_LOGI(TAG, "if the guitar's lights do not move: double-click its button "
                      "(logo turns blue) -- it ignores us in its local mode");
        break;

    case ESP_GATTC_WRITE_CHAR_EVT:
        if (p->write.handle == s_h_setup && p->write.status != ESP_GATT_OK) {
            ESP_LOGW(TAG, "setup refused by the guitar: %d", p->write.status);
            s_setup_dirty = true;
        }
        break;

    case ESP_GATTC_CONNECT_EVT:
        ESP_LOGI(TAG, "connected, interval %u x 1.25 ms, timeout %u x 10 ms",
                 (unsigned)p->connect.conn_params.interval, (unsigned)p->connect.conn_params.timeout);
        break;

    case ESP_GATTC_CONGEST_EVT:
        s_congested = p->congest.congested;
        break;

    case ESP_GATTC_DISCONNECT_EVT:
    case ESP_GATTC_CLOSE_EVT:
        if (s_connected) {
            /* 0x08 supervision timeout (radio lost), 0x13 the guitar ended it,
               0x16 we ended it, 0x3E failed to establish */
            if (event == ESP_GATTC_DISCONNECT_EVT) {
                ESP_LOGI(TAG, "guitar disconnected, reason 0x%02x after %u level writes",
                         (unsigned)p->disconnect.reason, (unsigned)s_st.sent);
            } else {
                ESP_LOGI(TAG, "guitar connection closed");
            }
        }
        s_connected = false;
        s_h_setup = s_h_level = 0;
        set_state(s_st.enabled ? LJ_SCANNING : LJ_OFF);
        s_rest_until_us = esp_timer_get_time() + 1000000LL;
        break;

    default:
        break;
    }
}

/* ------------------------------------------------------------------ level */

void litejam_feed(const int16_t *stereo, size_t frames)
{
    if (!s_st.enabled || frames == 0) {
        return;
    }
    /* mean square of the mid signal, and of its bass below ~150 Hz (one-pole
       low-pass, Q15: 2*pi*150/44100 = 0.0214), in integers: a few cycles a sample */
    static int32_t lp;
    int64_t acc = 0, acc_b = 0;
    for (size_t i = 0; i < frames; i++) {
        int32_t m = ((int32_t)stereo[2 * i] + stereo[2 * i + 1]) >> 1;
        acc += (int64_t)m * m;
        lp += ((m - lp) * 701) >> 15;
        acc_b += (int64_t)lp * lp;
    }
    portENTER_CRITICAL(&s_emux);
    s_energy += (double)acc;
    s_energy_bass += (double)acc_b;
    s_energy_n += (uint32_t)frames;
    portEXIT_CRITICAL(&s_emux);
}

static uint8_t take_level(void)
{
    static float shown, avg_db;
    static bool have_avg;
    portENTER_CRITICAL(&s_emux);
    double e = s_energy, eb = s_energy_bass;
    uint32_t n = s_energy_n;
    s_energy = s_energy_bass = 0;
    s_energy_n = 0;
    portEXIT_CRITICAL(&s_emux);

    float target = 0.0f;
    if (n && audio_is_playing()) {
        float ms = (float)((e + LJ_BASS_WEIGHT * eb) / n) / (32768.0f * 32768.0f);
        float db = 10.0f * log10f(ms + 1e-12f);
        if (db > LJ_GATE_DB) {
            if (!have_avg) {
                avg_db = db;                    /* a song starts: take its loudness at once */
                have_avg = true;
            }
            avg_db += (db - avg_db) * (s_period_ms / 1000.0f / LJ_AVG_TAU_S);
            target = LJ_AVG_AT + (db - avg_db) * ((100.0f - LJ_AVG_AT) / LJ_SPAN_DB);
            if (target < 0) target = 0;
            if (target > 100) target = 100;
            s_q_db_avg = avg_db;
        }
    } else {
        have_avg = false;                       /* paused: the next song sets its own scale */
    }
    /* rise at once, fall fast enough to show the next beat: the guitar holds the peak */
    shown = target > shown ? target : shown * LJ_RELEASE + target * (1.0f - LJ_RELEASE);
    if (s_st.state == LJ_STREAMING) {
        s_q_sum += shown;
        s_q_sq += shown * shown;
        s_q_n++;
    }
    return (uint8_t)(shown + 0.5f);
}

static void lj_task(void *arg)
{
    (void)arg;
    TickType_t last = xTaskGetTickCount();
    for (;;) {
        vTaskDelayUntil(&last, pdMS_TO_TICKS(s_period_ms));
        if (s_st.enabled && !s_connected && !s_scanning && s_gattc_if != ESP_GATT_IF_NONE &&
            esp_timer_get_time() >= s_rest_until_us &&
            (s_st.state == LJ_SCANNING || s_st.state == LJ_OFF || s_st.state == LJ_NO_SERVICE)) {
            start_scan();
        }
        if (s_st.state != LJ_STREAMING || !s_connected) {
            take_level();                       /* keep the accumulator from growing */
            continue;
        }
        if (s_setup_dirty) {
            send_setup();
        }
        static uint8_t last_sent = 0xFF;
        static int64_t last_us;
        uint8_t lv = take_level();
        int64_t now = esp_timer_get_time();
        portENTER_CRITICAL(&s_mux);
        s_st.level = lv;
        portEXIT_CRITICAL(&s_mux);
        /* the guitar draws exactly the last value it got, with no smoothing of
           its own, so every change goes out; only a repeat is skipped */
        if (s_hold || s_congested || (lv == last_sent && now - last_us < LJ_KEEPALIVE_MS * 1000LL)) {
            continue;
        }
        esp_err_t err = esp_ble_gattc_write_char(s_gattc_if, s_conn_id, s_h_level, 1, &lv,
                                                 ESP_GATT_WRITE_TYPE_NO_RSP, ESP_GATT_AUTH_REQ_NONE);
        if (err == ESP_OK) {
            last_sent = lv;
            last_us = now;
        }
        portENTER_CRITICAL(&s_mux);
        if (err == ESP_OK) s_st.sent++; else s_st.send_fail++;
        portEXIT_CRITICAL(&s_mux);
    }
}

/* ------------------------------------------------------------------ API */

void litejam_init(void)
{
    load_settings();
    s_st.state = LJ_OFF;
    ESP_ERROR_CHECK(esp_ble_gap_register_callback(gap_cb));
    ESP_ERROR_CHECK(esp_ble_gattc_register_callback(gattc_cb));
    ESP_ERROR_CHECK(esp_ble_gattc_app_register(LJ_APP_ID));
    /* core 0 with the Bluetooth stack; the audio owns core 1 */
    xTaskCreatePinnedToCore(lj_task, "litejam", 3072, NULL, 3, NULL, 0);
    ESP_LOGI(TAG, "Lite Jam link %s", s_st.enabled ? "on: will look for a guitar" : "off");
}

void litejam_enable(bool on)
{
    if (on == s_st.enabled) {
        return;
    }
    s_st.enabled = on;
    save_settings();
    if (on) {
        s_rest_until_us = 0;
        start_scan();
    } else {
        if (s_scanning) {
            esp_ble_gap_stop_scanning();
        }
        if (s_connected) {
            /* leave the guitar dark rather than frozen on the last level */
            uint8_t zero = 0;
            esp_ble_gattc_write_char(s_gattc_if, s_conn_id, s_h_level, 1, &zero,
                                     ESP_GATT_WRITE_TYPE_NO_RSP, ESP_GATT_AUTH_REQ_NONE);
            esp_ble_gattc_close(s_gattc_if, s_conn_id);
        }
        set_state(LJ_OFF);
    }
}

void litejam_set_mode(uint8_t mode)
{
    if (mode < 1 || mode > 3 || mode == s_st.mode) {
        return;
    }
    s_st.mode = mode;
    save_settings();
    s_setup_dirty = true;
}

void litejam_set_brightness(uint8_t pct)
{
    if (pct > 100) pct = 100;
    if (pct == s_st.brightness) {
        return;
    }
    s_st.brightness = pct;
    save_settings();
    s_setup_dirty = true;
}

bool litejam_handle_command(const char *line)
{
    if (strncasecmp(line, "LJ", 2) != 0 || (line[2] != '\0' && line[2] != ' ')) {
        return false;
    }
    const char *a = line + 2;
    while (*a == ' ') a++;
    if (!strncasecmp(a, "ON", 2)) {
        litejam_enable(true);
    } else if (!strncasecmp(a, "OFF", 3)) {
        litejam_enable(false);
    } else if (!strncasecmp(a, "MODE", 4)) {
        litejam_set_mode((uint8_t)atoi(a + 4));
    } else if (!strncasecmp(a, "BRIGHT", 6)) {
        litejam_set_brightness((uint8_t)atoi(a + 6));
    } else if (!strncasecmp(a, "PERIOD", 6)) {
        int ms = atoi(a + 6);
        if (ms >= 20 && ms <= 1000) s_period_ms = (uint32_t)ms;
        printf("LJ period=%u ms\n", (unsigned)s_period_ms);
    } else if (!strncasecmp(a, "HOLD", 4)) {
        s_hold = !strncasecmp(a + 4, " ON", 3);
        printf("LJ hold=%d\n", s_hold);
    } else if (!strncasecmp(a, "ITVL", 4) && s_connected) {
        /* LJ ITVL <min> <max>, 1.25 ms units */
        char *end;
        long lo = strtol(a + 4, &end, 10), hi = strtol(end, NULL, 10);
        if (lo >= 6 && hi >= lo && hi <= 400) {
            esp_ble_conn_update_params_t cp = { .min_int = (uint16_t)lo, .max_int = (uint16_t)hi,
                                                .latency = 0, .timeout = LJ_CONN_TIMEOUT };
            memcpy(cp.bda, s_peer, sizeof(esp_bd_addr_t));
            esp_ble_gap_update_conn_params(&cp);
        }
    }
    lj_status_t s;
    litejam_status(&s);
    printf("LJ state=%s enabled=%d name=\"%s\" rssi=%d mode=%u bright=%u level=%u sent=%" PRIu32
           " fail=%" PRIu32 "\n", litejam_state_name(s.state), s.enabled, s.name, s.rssi, s.mode,
           s.brightness, s.level, s.sent, s.send_fail);
    /* since the last query: mean and spread of the level, the song's loudness, write rate */
    int64_t now = esp_timer_get_time();
    float secs = s_q_since_us ? (now - s_q_since_us) / 1e6f : 0;
    if (s_q_n) {
        float mean = s_q_sum / s_q_n;
        float var = s_q_sq / s_q_n - mean * mean;
        printf("LJ level mean=%.1f sd=%.1f song_db=%.1f writes_per_s=%.1f over %.1f s\n",
               mean, var > 0 ? sqrtf(var) : 0, s_q_db_avg,
               secs > 0 ? (s.sent - s_q_sent0) / secs : 0, secs);
    }
    s_q_sum = s_q_sq = 0;
    s_q_n = 0;
    s_q_sent0 = s.sent;
    s_q_since_us = now;
    return true;
}
