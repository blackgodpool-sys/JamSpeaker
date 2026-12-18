/*
 * ble_latency_probe.ino  --  ESP32 / ESP32-S3
 *
 * Reference probe for measuring BLE HID input lag and Bluetooth audio latency.
 *
 * The trick: the ESP32 is BOTH the thing being measured (it sends the BLE HID
 * key report) AND the reference clock (it stamps the exact microsecond the
 * trigger fired and reports it over USB serial).  The host syncs its clock to
 * the ESP32 clock over serial (Cristian's algorithm), so it can express
 * "when the key was physically pressed" in its own performance.now() timeline
 * and subtract that from "when the OS delivered the key event".
 *
 * Wiring
 *   BTN_PIN     -> momentary button to GND (BOOT button works on most devkits)
 *   MIC_ADC_PIN -> optional analog sound sensor / mic module (for audio test)
 *   LED_PIN     -> onboard LED, blinks on each key press
 *
 * Library
 *   ESP32-BLE-Keyboard by T-vK   https://github.com/T-vK/ESP32-BLE-Keyboard
 *   plus NimBLE-Arduino (required by USE_NIMBLE, and needed for ESP32-S3)
 *
 * Serial protocol (115200 or 921600, newline terminated)
 *   host -> probe
 *     PING <id>              request clock sample
 *     FIRE <count> <gap_ms>  auto-fire N key presses, gap_ms apart
 *     STOP                   cancel auto-fire
 *     HOLD <ms>              key hold duration (default 20)
 *     AUDIO ON|OFF           enable/disable analog onset detection
 *     THRESH <counts>        audio onset threshold above idle (default 300)
 *     INFO                   dump firmware / connection info
 *   probe -> host
 *     PONG  <id> <t_us>
 *     EVT PRESS <seq> <t_trigger_us> <t_ble_sent_us>
 *     EVT REL   <seq> <t_us>
 *     EVT MIC   <seq> <t_us> <peak_counts>
 *     LOG   <text>
 *     INFO  key=value key=value ...
 */

// PlatformIO passes -DUSE_NIMBLE from build_flags; the guard keeps the Arduino
// IDE (which has no build_flags) working from this file alone.
#ifndef USE_NIMBLE
#define USE_NIMBLE
#endif

// BleKeyboard.h pulls in NimBLECharacteristic.h and NimBLEHIDDevice.h but not
// NimBLEDevice.h, so the NimBLEDevice class and the ble_gap_* C API used by
// the connection-parameter code below are not declared without this.
#include <NimBLEDevice.h>
#include <BleKeyboard.h>
#include "esp_timer.h"

// ---------------------------------------------------------------- config ---

#define FW_VERSION      "1.0"
#define SERIAL_BAUD     921600      // ignored on native USB CDC (S2/S3/C3)

#define BTN_PIN         0           // BOOT button on most devkits
#define LED_PIN         2

#if CONFIG_IDF_TARGET_ESP32S3
  #define MIC_ADC_PIN   4           // ADC1 on S3: GPIO1..GPIO10
#else
  #define MIC_ADC_PIN   34          // ADC1 on classic ESP32, input-only pin
#endif

// F13 is a real HID keycode that Windows/macOS/Linux deliver to the browser
// but that nothing is bound to -- no menus, no shortcuts, no text input.
#define PROBE_KEY       KEY_F13

// Ask the central for the fastest connection interval it will grant.  This is
// usually THE dominant term in BLE input lag: a 30 ms interval alone costs you
// an average of 15 ms.  Windows commonly grants 7.5-15 ms, Android 7.5-11.25.
#define ENABLE_CONN_PARAM_TWEAK 1
#define CONN_ITVL_MIN_UNITS  6      // 6 * 1.25 ms = 7.5 ms
#define CONN_ITVL_MAX_UNITS  6
#define CONN_LATENCY         0
#define CONN_TIMEOUT_UNITS   400    // 400 * 10 ms = 4 s

// ----------------------------------------------------------------- state ---

BleKeyboard bleKeyboard("LatencyProbe", "LatencyLab", 100);

volatile uint32_t g_seq          = 0;
volatile int64_t  g_btnPressUs   = 0;
volatile int64_t  g_lastBtnUs    = 0;
volatile bool     g_btnPending   = false;

bool     g_autoFire       = false;
uint32_t g_fireRemaining  = 0;
uint32_t g_fireGapMs      = 250;
int64_t  g_nextFireUs     = 0;
uint16_t g_holdMs         = 20;

bool     g_micOn          = false;
int      g_micIdle        = 0;
int      g_micThreshold   = 300;
int64_t  g_micBlankUntil  = 0;
uint32_t g_micSeq         = 0;

bool     g_wasConnected   = false;
bool     g_connParamsSent = false;

char     g_cmd[96];
uint8_t  g_cmdLen = 0;

// ------------------------------------------------------------------- ISR ---

void IRAM_ATTR onButtonEdge() {
  int64_t now = esp_timer_get_time();
  if (now - g_lastBtnUs < 25000) return;   // 25 ms debounce
  g_lastBtnUs  = now;
  g_btnPressUs = now;
  g_btnPending = true;
}

// ------------------------------------------------------------- key press ---

void sendKeyPress(int64_t tTriggerUs) {
  uint32_t seq = ++g_seq;

  digitalWrite(LED_PIN, HIGH);
  bleKeyboard.press(PROBE_KEY);
  int64_t tSent = esp_timer_get_time();

  // Emitted immediately so the host sees it as early as possible, but the
  // host does NOT use the arrival time -- it uses tTriggerUs mapped through
  // the synced clock offset.  Serial transport delay is therefore irrelevant.
  Serial.printf("EVT PRESS %u %lld %lld\n", seq, (long long)tTriggerUs, (long long)tSent);

  delay(g_holdMs);

  bleKeyboard.release(PROBE_KEY);
  int64_t tRel = esp_timer_get_time();
  digitalWrite(LED_PIN, LOW);
  Serial.printf("EVT REL %u %lld\n", seq, (long long)tRel);
}

// ------------------------------------------------------------ conn param ---

void requestFastConnParams() {
#if ENABLE_CONN_PARAM_TWEAK
  NimBLEServer *srv = NimBLEDevice::getServer();
  if (!srv) return;
  #ifdef NIMBLE_CPP_VERSION_MAJOR   // NimBLE-Arduino 2.x
    auto peers = srv->getPeerDevices();
    for (auto handle : peers) {
      srv->updateConnParams(handle, CONN_ITVL_MIN_UNITS, CONN_ITVL_MAX_UNITS,
                            CONN_LATENCY, CONN_TIMEOUT_UNITS);
    }
  #else                             // NimBLE-Arduino 1.x
    for (uint16_t h = 0; h < 4; h++) {
      ble_gap_conn_desc desc;
      if (ble_gap_conn_find(h, &desc) == 0) {
        srv->updateConnParams(h, CONN_ITVL_MIN_UNITS, CONN_ITVL_MAX_UNITS,
                              CONN_LATENCY, CONN_TIMEOUT_UNITS);
      }
    }
  #endif
  Serial.printf("LOG requested conn interval %.2f ms\n",
                CONN_ITVL_MIN_UNITS * 1.25f);
#endif
}

void reportConnParams() {
#if ENABLE_CONN_PARAM_TWEAK
  ble_gap_conn_desc desc;
  for (uint16_t h = 0; h < 4; h++) {
    if (ble_gap_conn_find(h, &desc) == 0) {
      Serial.printf("INFO conn_handle=%u itvl_units=%u itvl_ms=%.2f latency=%u timeout_ms=%u\n",
                    h, desc.conn_itvl, desc.conn_itvl * 1.25f,
                    desc.conn_latency, desc.supervision_timeout * 10);
      return;
    }
  }
#endif
  Serial.println("LOG no active connection");
}

// ----------------------------------------------------------------- audio ---

void calibrateMicIdle() {
  long sum = 0;
  for (int i = 0; i < 256; i++) { sum += analogRead(MIC_ADC_PIN); delayMicroseconds(200); }
  g_micIdle = sum / 256;
  Serial.printf("LOG mic idle=%d threshold=%d\n", g_micIdle, g_micThreshold);
}

void pollMic() {
  if (!g_micOn) return;
  int64_t now = esp_timer_get_time();
  if (now < g_micBlankUntil) return;

  int v = analogRead(MIC_ADC_PIN);
  int dev = abs(v - g_micIdle);
  if (dev > g_micThreshold) {
    g_micBlankUntil = now + 400000;   // 400 ms blanking, ignore the tail
    Serial.printf("EVT MIC %u %lld %d\n", ++g_micSeq, (long long)now, dev);
  }
}

// -------------------------------------------------------------- commands ---

void handleCommand(char *line) {
  if (!strncmp(line, "PING", 4)) {
    // Answer with the least possible work between reading and stamping.
    int64_t t = esp_timer_get_time();
    char *id = line + 4;
    while (*id == ' ') id++;
    Serial.printf("PONG %s %lld\n", id, (long long)t);

  } else if (!strncmp(line, "FIRE", 4)) {
    unsigned int n = 30, gap = 250;
    sscanf(line + 4, "%u %u", &n, &gap);
    g_fireRemaining = n;
    g_fireGapMs     = gap < 60 ? 60 : gap;   // leave room for hold + BLE
    g_autoFire      = true;
    g_nextFireUs    = esp_timer_get_time() + 300000;
    Serial.printf("LOG autofire count=%u gap=%ums hold=%ums\n", n, g_fireGapMs, g_holdMs);

  } else if (!strncmp(line, "STOP", 4)) {
    g_autoFire = false; g_fireRemaining = 0;
    Serial.println("LOG autofire stopped");

  } else if (!strncmp(line, "HOLD", 4)) {
    unsigned int ms = 20;
    sscanf(line + 4, "%u", &ms);
    g_holdMs = ms;
    Serial.printf("LOG hold=%ums\n", ms);

  } else if (!strncmp(line, "AUDIO", 5)) {
    g_micOn = (strstr(line, "ON") != nullptr);
    if (g_micOn) calibrateMicIdle();
    Serial.printf("LOG audio=%s\n", g_micOn ? "on" : "off");

  } else if (!strncmp(line, "THRESH", 6)) {
    int t = 300;
    sscanf(line + 6, "%d", &t);
    g_micThreshold = t;
    Serial.printf("LOG threshold=%d\n", t);

  } else if (!strncmp(line, "INFO", 4)) {
    Serial.printf("INFO fw=%s chip=%s hold=%u connected=%d\n",
                  FW_VERSION, ESP.getChipModel(), g_holdMs,
                  bleKeyboard.isConnected() ? 1 : 0);
    reportConnParams();
  }
}

void pollSerial() {
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      if (g_cmdLen) { g_cmd[g_cmdLen] = 0; handleCommand(g_cmd); g_cmdLen = 0; }
    } else if (g_cmdLen < sizeof(g_cmd) - 1) {
      g_cmd[g_cmdLen++] = c;
    }
  }
}

// -------------------------------------------------------------- lifecycle ---

void setup() {
  Serial.begin(SERIAL_BAUD);
  pinMode(LED_PIN, OUTPUT);
  pinMode(BTN_PIN, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(BTN_PIN), onButtonEdge, FALLING);

  analogReadResolution(12);

  bleKeyboard.setDelay(0);      // do not sleep between HID reports
  bleKeyboard.begin();

  Serial.printf("LOG boot fw=%s chip=%s\n", FW_VERSION, ESP.getChipModel());
  Serial.println("LOG waiting for BLE host to pair with 'LatencyProbe'");
}

void loop() {
  pollSerial();                 // keep this first: PING latency is our error floor
  pollMic();

  bool conn = bleKeyboard.isConnected();
  if (conn && !g_wasConnected) {
    Serial.println("LOG ble connected");
    g_connParamsSent = false;
  } else if (!conn && g_wasConnected) {
    Serial.println("LOG ble disconnected");
  }
  g_wasConnected = conn;

  if (conn && !g_connParamsSent) {
    delay(300);                 // let the link settle before renegotiating
    requestFastConnParams();
    reportConnParams();
    g_connParamsSent = true;
  }

  if (g_btnPending) {
    g_btnPending = false;
    if (conn) sendKeyPress(g_btnPressUs);
    else Serial.println("LOG press ignored, not connected");
  }

  if (g_autoFire && g_fireRemaining && conn) {
    int64_t now = esp_timer_get_time();
    if (now >= g_nextFireUs) {
      sendKeyPress(now);        // trigger instant == now, no button involved
      g_fireRemaining--;
      g_nextFireUs = now + (int64_t)g_fireGapMs * 1000;
      if (!g_fireRemaining) { g_autoFire = false; Serial.println("LOG autofire done"); }
    }
  }
}
