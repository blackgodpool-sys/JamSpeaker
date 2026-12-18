# BLE Latency Lab

วัด 2 อย่าง กับ ESP32 firmware ของคุณเอง:

1. **BLE HID input lag** — จากวินาทีที่ปุ่มถูกกด → จน OS ส่ง keydown ให้แอป
2. **Bluetooth audio latency** — จากตอนสั่งเล่นเสียง → จนเสียงออกจากลำโพงจริง

พร้อม serial log monitor ในตัว

---

## หลักการ (ทำไมถึงวัดได้จริง)

ปัญหาของการวัด input lag คือ **มันมี 2 นาฬิกา** — นาฬิกาของ ESP32 กับนาฬิกาของ PC
ถ้าไม่ sync กัน ตัวเลขที่ได้จะรวม serial transport delay เข้าไปด้วย

วิธีแก้: ใช้ **Cristian's algorithm** ผ่านสาย serial เอง
PC ส่ง `PING` → ESP32 ตอบ `PONG <t_us>` ทันที → PC วัด round trip
ทำ 60 ครั้ง เอาอันที่ RTT ต่ำสุด (asymmetry น้อยสุด) มาคำนวณ offset

```
browser_time = esp_us / 1000 - offset_ms
input_lag    = keydown_time - browser_time(t_trigger)
```

ผลลัพธ์: serial delay **หายไปจากสมการทั้งหมด** เหลือ error floor แค่ `minRTT/2` (ปกติ 0.3–1.5 ms)
ตัวเลขนี้แสดงเป็น `uncertainty` บนหน้าเว็บทุกครั้ง

**Auto-fire mode** — ESP32 trigger ตัวเองตามเวลาที่ตั้ง ไม่ต้องมีคนกด
ตัดความไม่แน่นอนของมือมนุษย์และ debounce ออกไปหมด เก็บได้ 100 samples ใน 30 วินาที

---

## ไฟล์ในโปรเจกต์

```
ble-latency-lab/
├── firmware/ble_latency_probe/ble_latency_probe.ino   ESP32 probe
├── web/index.html  app.js  style.css                   หน้าเว็บทดสอบ
├── host/logger.py                                      ทางเลือก: CLI แม่นกว่าเบราว์เซอร์
└── README.md
```

---

## ออกแบบการทดลอง

ถ้าจะวัด **จอย BLE เชิงพาณิชย์** หรือ **ลำโพง/หูฟังไร้สายยี่ห้ออื่น**
(อุปกรณ์ที่แทรกโค้ดเข้าไปไม่ได้) ให้อ่าน [EXPERIMENT.md](EXPERIMENT.md) ก่อน
มีวิธีสร้าง t₀ จากภายนอก เงื่อนไขที่ต้องคุม และแบบฟอร์มบันทึกผล

---

## ทำงานใน VS Code (แนะนำ)

### เปิดด้วยไฟล์ workspace

เปิด **`D:\esp32-lab.code-workspace`** (File → Open Workspace from File)
ซึ่งรวมทั้งสี่โฟลเดอร์ไว้ด้วยกันและมี task ครบทุกโปรเจกต์

**อย่าเปิด `D:\` เป็น workspace root เฉยๆ** — ESP-IDF extension มองหา
`CMakeLists.txt` ที่ root ของ workspace ซึ่ง `D:\` ไม่มี ปุ่ม build จึงขึ้น
*Something went wrong while trying to build the project* โดยไม่บอกสาเหตุ
และ `.vscode/` ของแต่ละโปรเจกต์ก็จะไม่ถูกอ่านด้วย เพราะ VS Code อ่านจาก root เท่านั้น

task ใน workspace เรียก IDF CLI ตรงๆ ผ่าน `idf-env.bat` จึงทำงานได้
ไม่ว่า ESP-IDF extension จะตั้งค่าไว้ยังไง:

| Task | ทำอะไร |
|---|---|
| `bt_combo: build` | ปุ่ม build เริ่มต้น (**Ctrl+Shift+B**) |
| `bt_combo: flash` / `monitor` | และมีชุดเดียวกันของ `bt_speaker`, `ble_hid_wasd` |


### task ของโฟลเดอร์ `ble-latency-lab`

โฟลเดอร์นี้มี `.vscode/` ของตัวเองอยู่แล้ว ใช้ได้เมื่อเปิดผ่านไฟล์ workspace
ด้านบน หรือเปิดโฟลเดอร์นี้เดี่ยวๆ — กด **Ctrl+Shift+P → Tasks: Run Task**:

| Task | ทำอะไร |
|---|---|
| `lab: start everything` | build + upload firmware แล้วเปิดเว็บเซิร์ฟเวอร์ให้ในทีเดียว |
| `firmware: build` / `upload` | ปุ่ม build เริ่มต้นคือ **Ctrl+Shift+B** |
| `firmware: serial monitor` | `pio device monitor` พร้อม timestamp ทุกบรรทัด |
| `firmware: list serial ports` | หาว่า ESP32 อยู่ COM ไหน |
| `web: serve on localhost:8080` | เสิร์ฟหน้าเว็บผ่าน localhost (secure context) |
| `host: run latency logger` | รัน CLI logger แล้วเซฟ CSV ลง `runs/` |
| `host: install python deps` | ติดตั้ง pyserial + pynput |

**F5** = debug `logger.py` พร้อม breakpoint ได้เต็มรูปแบบ (ถาม COM port ตอนรัน)

เลือกบอร์ดจากแถบ status bar ล่างสุดของ VS Code — มีให้ 2 env:
`esp32-s3-devkitc-1` (ดีฟอลต์) กับ `esp32dev`

### ⚠️ กฎข้อเดียวที่ห้ามลืม

**COM port เปิดได้ทีละที่เท่านั้น** และมันกัดได้ทั้งสองทาง:

| อาการ | ใครถือพอร์ตอยู่ | แก้ |
|---|---|---|
| หน้าเว็บกด Connect ไม่ได้ | `idf.py monitor` / `pio device monitor` / Serial Monitor extension | ปิด terminal นั้น |
| `idf.py flash` ขึ้น `Could not open COM6, the port is busy` | **หน้าเว็บ** | กดปุ่ม **Disconnect** บนหน้าเว็บ |

Web Serial ถือพอร์ตไว้ตราบเท่าที่หน้าเว็บยังเปิดอยู่ — กด Connect ครั้งเดียวแล้ว
พอร์ตจะถูกล็อกจนกว่าจะกด **Disconnect** หรือปิดแท็บ นี่เป็นสาเหตุที่ flash ไม่ได้
ทั้งที่ดูเหมือนไม่มีอะไรรันอยู่เลย

**ลำดับที่ปลอดภัย:** Disconnect บนเว็บ → flash → Connect ใหม่ → Sync clock

### คำสั่งของ ESP-IDF extension ที่ต้องใช้

status bar ของ extension จะโผล่**ก็ต่อเมื่อมัน activate แล้ว** ถ้ายังไม่เห็นอะไรเลย
ที่มุมล่างซ้าย แปลว่ามันยังไม่ทำงาน — เรียกคำสั่งจาก Command Palette
(**Ctrl+Shift+P**) สักอันหนึ่งก่อน แล้ว status bar จะปรากฏ

ชื่อคำสั่งที่ต้องพิมพ์ (ตรวจจาก extension v2.2.0 ที่ติดตั้งอยู่):

| ต้องการ | พิมพ์ใน Command Palette |
|---|---|
| เลือกโฟลเดอร์ที่จะ build | `ESP-IDF: Pick a Workspace Folder` |
| แก้ error พอร์ต undefined | `ESP-IDF: Select Port to Use (COM, tty, usbserial)` |
| ให้มันหาพอร์ตเอง | `ESP-IDF: Detect Serial Port` |
| ตรวจว่าตั้งค่าครบไหม | `ESP-IDF: Doctor Command` |

ทั้งสี่คำสั่งไม่ถูกซ่อนด้วย `when` clause ใดๆ จึงพิมพ์หาเจอได้เสมอ

> ถ้าไม่อยากยุ่งกับ extension เลย ใช้ task ใน workspace แทนได้ทั้งหมด —
> มันส่ง `-p COM6` ตรงๆ และเรียก IDF CLI โดยไม่ผ่าน extension

### ถ้าขึ้น `command 'espIdf.xxx' not found`

แปลว่า extension host พังระหว่างทาง ไม่ใช่ extension เสีย — คำสั่งจะถูกลงทะเบียน
ตอน `activate()` เท่านั้น ถ้า host กำลังรีสตาร์ทอยู่ คำสั่งจะหายไปทั้งชุด

สาเหตุที่พบบนเครื่องนี้ (จาก `exthost.log`): ตอนสลับ workspace ไปมา
extension สอง**ตัวอื่น** deactivate ไม่สำเร็จ —

```
platformio.platformio-ide     TypeError: this.disposeInternals is not a function
ms-python.vscode-python-envs  TypeError: Cannot read properties of undefined (reading 'subscriptions')
```

ทั้งคู่เป็นบั๊กของ extension เอง ไม่เกี่ยวกับ ESP-IDF แต่มันทำให้การปิด host
ไม่สะอาด ตัว ESP-IDF จึงพลอยได้รับผลไปด้วย

**แก้:** ปิด VS Code ให้สนิทแล้วเปิดใหม่ (**ไม่ใช่** Reload Window —
Reload ใช้ host เดิมที่พังอยู่)

**ลดโอกาสเกิดซ้ำ:** โฟลเดอร์ `ble-latency-lab` มี `platformio.ini` อยู่
ทำให้ PlatformIO ถูกปลุกขึ้นมาในหน้าต่างเดียวกับ ESP-IDF ถ้าไม่ได้ใช้ probe
ตัว PlatformIO แล้ว (ซึ่งตอนนี้ไม่จำเป็นแล้ว) ให้ปิดมันเฉพาะ workspace นี้:
Extensions → PlatformIO IDE → เฟือง → **Disable (Workspace)**

ดู log เองได้ที่ `%APPDATA%\Code\logs\<ล่าสุด>\window1\exthost\exthost.log`

### หมายเหตุเรื่อง ESP-IDF extension

เครื่องนี้มีทั้ง ESP-IDF extension และ PlatformIO ติดตั้งอยู่ ทั้งคู่อยากคุม build
ของโฟลเดอร์ ESP32 เหมือนกัน `.vscode/settings.json` เลยตั้งให้ PlatformIO
เป็นตัวคุม IntelliSense (`C_Cpp.default.configurationProvider`) และปิด
onboarding ของ IDF ไว้ ถ้า IDF เด้งขึ้นมาถามให้ configure workspace ให้กด **ปิดไป**

---

## ขั้นตอนที่ 1 — Flash firmware

**ใน VS Code:** กด Ctrl+Shift+B (หรือ task `firmware: upload`) — PlatformIO
ดึง NimBLE-Arduino กับ ESP32-BLE-Keyboard ให้เองจาก `lib_deps` ไม่ต้องติดตั้งมือ

**ถ้าใช้ Arduino IDE:** Library Manager ติดตั้ง **NimBLE-Arduino** และโหลด zip
ของ **ESP32-BLE-Keyboard** (T-vK) จาก GitHub มา Add .ZIP Library
แล้วเปิด `firmware/ble_latency_probe/ble_latency_probe.ino` flash ตามปกติ

ถ้าคุณมี firmware ของตัวเองอยู่แล้ว ให้ merge แค่ 3 อย่างนี้เข้าไป:

| สิ่งที่ต้องเพิ่ม | ทำอะไร |
|---|---|
| `esp_timer_get_time()` ใน ISR ตอนกดปุ่ม | เก็บ timestamp ระดับ µs ณ วินาทีที่ trigger |
| `Serial.printf("EVT PRESS %u %lld %lld\n", ...)` | รายงาน timestamp ออก serial |
| `PING` → `PONG <id> <t_us>` ตอบทันทีใน loop | ให้ host sync นาฬิกาได้ |

**สำคัญมาก — connection interval คือตัวการหลักของ input lag**
firmware ขอ 7.5 ms (`CONN_ITVL_MIN_UNITS 6`) ถ้า host ให้ interval 30 ms
คุณจะเสียเวลา *เฉลี่ย 15 ms* ไปกับการรอ radio slot เฉยๆ โดยไม่เกี่ยวกับโค้ดคุณเลย
สั่ง `INFO` ในแท็บ Serial monitor เพื่อดูค่าจริงที่ host อนุมัติให้

---

## ขั้นตอนที่ 2 — เปิดเว็บ

Web Serial กับ getUserMedia ต้องการ **secure context** — `file://` ใช้ไม่ได้ ต้องเสิร์ฟผ่าน localhost

ใน VS Code: รัน task **`web: serve on localhost:8080`** แล้วเปิด `http://localhost:8080`

หรือสั่งเองก็ได้:

```bash
cd /d/ble-latency-lab/web && python -m http.server 8080
```

เปิดด้วย **Chrome หรือ Edge** เท่านั้น

> Firefox และ Safari ไม่รองรับ Web Serial — ต้องใช้ Chromium เท่านั้น

---

## ขั้นตอนที่ 3 — วัด BLE input lag ของ `ble_hid_wasd`

คีย์บอร์ดจริงของคุณอยู่ที่ `D:\ble_hid_wasd` (WASD+E บน GPIO 17/5/18/19/21)
และถูกใส่ instrument ไว้แล้วด้วย `main/latency_probe.c` + `.h`
โดยแตะ `ble_hidd_demo_main.c` 6 จุด

### สิ่งที่เจอตอนอ่านโค้ด ก่อนวัดด้วยซ้ำ

| จุด | ปัญหา | ราคา |
|---|---|---|
| `BTN_POLL_PERIOD_MS 5` | `CONFIG_FREERTOS_HZ=100` → 1 tick = 10 ms, `pdMS_TO_TICKS(5)` = 0 แล้วถูก clamp เป็น 1 tick | เฉลี่ย **+5 ms** (ค่า 5 ไม่มีผลจริง) |
| `BTN_DEBOUNCE_MS 20` | ต้องรอ level นิ่ง 2 ticks แล้วยังต้องรอ poll รอบถัดไป | **+20–30 ms คงที่** |
| connection interval | `hidd_adv_data` เป็นแค่คำใบ้ ไม่มี `esp_ble_gap_update_conn_params` | Windows เลือกเองได้ตามใจ |

รวมแล้ว **firmware กิน 25–40 ms ก่อน HID report จะถูกส่งด้วยซ้ำ** ซึ่งมักมากกว่า
ค่าใช้จ่ายของวิทยุ BLE ทั้งหมด

### วิธีวัด

1. flash `ble_hid_wasd` (ดูขั้นตอนที่ 6) แล้วปิด monitor
2. Windows → จับคู่กับอุปกรณ์ชื่อ **HID**
3. หน้าเว็บ → **Connect probe** → **Sync clock** รอ badge เขียว
4. แท็บ **1 · BLE input lag**

> **ไม่ต้องเลือกคีย์แล้ว** — firmware บอกมาด้วยว่าส่งคีย์อะไร หน้าเว็บจึงจับคู่เอง
> auto-fire วน **F13–F24** ส่วนปุ่มจริงส่ง **w a s d e**
> ช่องว่างในลำดับนับเป็น *report loss* ส่วนคีย์ที่คุณพิมพ์เองนับเป็น *stray*

| ปุ่มบนบอร์ด | GPIO | คีย์ที่ส่ง |
|---|---|---|
| W | 17 | `w` |
| A | 5 | `a` |
| S | 18 | `s` |
| D | 19 | `d` |
| E | 21 | `e` |

**รอบที่ 1 — Auto-fire** (Shots 60, Gap 250) กด **Run auto-fire test**
ข้าม GPIO ทั้งหมด ได้ค่าวิทยุ + host stack ล้วนๆ

**รอบที่ 2 — Manual** กด **Arm for manual button** แล้วกดปุ่มจริงบนบอร์ด 30–50 ครั้ง
**Arm for manual button** แล้วกดปุ่มจริง 30–50 ครั้ง

> **ห้ามสลับหน้าต่าง**ระหว่างวัด — keydown จะไปเข้าหน้าต่างอื่นแทน

### อ่านผล

**ส่วนต่างของสองรอบ = ต้นทุนของ debounce + poll** แยกออกจาก BLE ชัดเจน

ในรอบ manual ตารางล่างยังแยกให้อีกชั้น: `Trigger → HID queued` คือ debounce+poll,
`HID queued → OS keydown` คือวิทยุ + host stack

พิมพ์ `INFO` ในแท็บ 3 เพื่อดู **connection interval ที่ Windows อนุมัติจริง**

**ตัวเลขอ้างอิง:** BLE HID ที่ tune แล้วบน Windows ได้ median ~15–25 ms,
p99 ~40–60 ms ส่วน 2.4 GHz dongle เกมมิ่งอยู่ 2–8 ms — BLE แพ้ตรงนี้โดยธรรมชาติ

### ลด latency แล้ววัดซ้ำ

`LP_REQUEST_FAST_CONN_PARAMS` ใน `ble_hidd_demo_main.c` ตั้งไว้ **0 โดยตั้งใจ**
เพื่อให้รอบแรกเป็น baseline ของ firmware ตามสภาพจริง เปลี่ยนเป็น 1 แล้ว flash ใหม่
ส่วนต่างคือสิ่งที่ connection interval กินไป

ลำดับที่คุ้มที่สุดในการไล่แก้: **debounce → tick rate → connection interval**

---

## ขั้นตอนที่ 4 — วัด audio latency ของ `bt_speaker`

ลำโพงของคุณเองคือเครื่องมือวัดที่แม่นที่สุด เพราะมันรู้ระดับ sample ว่าเสียง
มาถึงเมื่อไหร่และถูกส่งเข้า I2S DMA เมื่อไหร่ — **ไม่ต้องใช้ไมค์เลย**

`D:\bt_speaker` ถูกใส่ instrument ไว้แล้ว โดยเพิ่มไฟล์ `main/latency_probe.c`
กับ `.h` และแตะ `main.c` แค่ 5 จุด (include, hook 2 จุดในสายเสียง,
`latency_probe_set_rate`, และ `latency_probe_init`)

probe ตรวจจับเสียง transient ตัวเดียวกันที่สองจุดในไปป์ไลน์:

```
A2DP decode ──► [ringbuffer] ──► i2s_channel_write ──► [DMA] ──► DAC
             ▲                ▲                              ▲
            AIN              AOUT                   AOUT + dma_ms
```

### งบ latency ของคุณตอนนี้

จากค่าใน `main.c` ปัจจุบัน — นี่คือสิ่งที่ผมเห็นตอนอ่านโค้ด และเป็นเหตุผลว่า
ทำไมวิธีนี้ถึงมีประโยชน์กว่าการจับด้วยไมค์:

| ส่วน | ค่าปัจจุบัน | คุมได้จาก |
|---|---|---|
| Ringbuffer | **สูงสุด 186 ms** | `RINGBUF_SIZE` = 32 KB |
| I2S DMA | **43.5 ms** | `I2S_DMA_DESC_NUM` × `I2S_DMA_FRAME_NUM` = 8 × 240 |
| BT transport + SBC decode | วัดได้จากส่วนต่าง | อยู่ใน Bluedroid แก้ไม่ได้ |

32 KB ที่ 44100 Hz stereo 16-bit = 176400 bytes/วินาที → **ถ้า ringbuffer เต็ม
คุณจะมี latency 186 ms จากบัฟเฟอร์ตัวเดียว** หน้าเว็บแสดง occupancy สดให้ดู
ว่าจริงๆ แล้วมันอยู่ที่เท่าไหร่ ซึ่งเป็นตัวเลขที่ตัดสินใจได้ทันทีว่าควรลดหรือไม่

### วิธีรัน

1. build + flash `bt_speaker` (ดูขั้นตอนที่ 6)
2. จับคู่ Windows กับ **ESP32 Speaker LEx** แล้วตั้งเป็น output device
3. เปิดหน้าเว็บ → **Connect probe** → **Sync clock**
4. แท็บ Audio latency → detector = **ESP32 A2DP sink** → **Enable audio**
5. **เร่งเสียงให้ดัง** เพราะ click ต้องรอดจาก SBC encoding แล้วยังเกิน threshold
6. กด **Measure Bluetooth speaker** (ไม่ต้องกด reference — ไม่มีความหน่วงไมค์ให้หักล้าง)

ผลที่ได้แยกเป็น **app → DAC**, **ringbuffer**, **i2s dma**, และ **bt transport**
ทำให้รู้ทันทีว่าควรไปลดตรงไหน

ถ้า `no AOUT` ทุกช็อต แปลว่า threshold สูงไป ลดค่าในช่อง Threshold
(ดีฟอลต์ 6000 จาก 32767) หรือเร่ง volume ขึ้น

### โหมดไมค์ (สำหรับลำโพง Bluetooth ยี่ห้ออื่น)

ถ้าจะวัดลำโพงที่ไม่ใช่ของคุณ ใช้ detector = **PC microphone** ซึ่งวัด end-to-end
จริงถึงเสียงในอากาศ แต่มีความหน่วงขาเข้าของไมค์ที่วัดตรงๆ ไม่ได้
จึงต้องยิงสองรอบ (ลำโพงมีสาย แล้วลำโพง BT) แล้วดูค่า **bluetooth extra**
ซึ่งหักล้างตัวแปรนั้นไปแล้ว

ตัวเลขอ้างอิงของลำโพงเชิงพาณิชย์: SBC ~150–250 ms, AAC ~150–200 ms,
aptX ~80–120 ms, aptX LL / LE Audio LC3 ~40–70 ms

---

## ขั้นตอนที่ 5 — Serial monitor

แท็บที่ 3 คือ log สดจากพอร์ต พร้อมช่องส่งคำสั่งดิบ

| คำสั่ง | ทำอะไร |
|---|---|
| `INFO` | firmware version + **connection interval ที่ host อนุมัติจริง** |
| `FIRE 50 200` | ยิง 50 ครั้ง ห่างกัน 200 ms |
| `HOLD 20` | ระยะเวลากดค้าง |
| `AUDIO ON` / `AUDIO OFF` | เปิด/ปิด ADC onset detection |
| `THRESH 250` | ปรับ threshold ของไมค์ ESP32 |
| `STOP` | หยุด auto-fire |

---

## ขั้นตอนที่ 6 — บอร์ดตัวเดียว สลับ firmware

ESP32 ตัวนี้รันได้ทีละอย่าง — `bt_speaker` ใช้ Bluedroid แบบ Classic BT ส่วน
`ble_hid_wasd` ใช้ Bluedroid แบบ BLE-only และ release หน่วยความจำของอีกฝั่งทิ้ง
ตอน boot จึงอยู่ในไบนารีเดียวกันไม่ได้

**บอร์ดนี้เข้า download mode เองไม่ได้** (วงจร auto-reset ของ CH340 ดึง GPIO0
ไม่ลง) ทุกครั้งที่จะ flash ต้องทำมือ:

> **กด BOOT ค้าง → แตะ EN/RST หนึ่งที → ปล่อย BOOT** → แล้วค่อยสั่ง flash

ตั้ง environment ก่อนหนึ่งครั้งต่อเทอร์มินัล — **ใช้คนละคำสั่งตาม shell**

ใน **PowerShell** (มี `PS` นำหน้า prompt):

```bash
. C:\Espressif\tools\Microsoft.v6.0.1.PowerShell_profile.ps1
```

ใน **Command Prompt** (prompt เป็น `D:\...>` เฉยๆ):

```bash
D:\ble-latency-lab\idf-env.bat
```

> `.` ข้างหน้าเป็นไวยากรณ์ dot-sourcing ของ PowerShell ถ้าพิมพ์ใน cmd จะได้
> `'.' is not recognized as an internal or external command`
>
> ส่วน `esp-idf\export.bat` ที่มากับ IDF **ใช้กับเครื่องนี้ไม่ได้** เพราะตัวติดตั้ง
> รุ่นใหม่ (EIM) วาง venv ไว้ที่ `tools\python\v6.0.1\venv` แต่ export.bat
> ยังไปหาที่ `tools\python_env\idf6.0_py3.11_env` แบบเก่า
> `idf-env.bat` จึงเซ็ตให้เองทั้งหมด

### โหมดลำโพง — วัด audio latency

```bash
idf.py -C D:\bt_speaker -p COM6 flash
```

### โหมดคีย์บอร์ด — วัด BLE input lag

```bash
idf.py -C D:\ble_hid_wasd -p COM6 flash
```

flash กลับไปกลับมาได้เรื่อยๆ ไม่มีอะไรเสียหาย ตราบใดที่ source ทั้งสองยังอยู่

### firmware ตัวที่สามใน `firmware/` คืออะไร

`firmware/ble_latency_probe/` เป็น BLE keyboard แบบ NimBLE ที่ผมเขียนไว้ตอนยัง
ไม่รู้ว่าคุณมี `ble_hid_wasd` อยู่แล้ว — **ไม่จำเป็นต้องใช้** เก็บไว้เป็นตัวเทียบ
ได้ถ้าอยากรู้ว่า NimBLE กับ Bluedroid ต่างกันแค่ไหนบน host เดียวกัน
flash ด้วย `pio run -e esp32dev -t upload`

---

## รันการทดลองทั้งชุดด้วยคำสั่งเดียว

`host/run_experiment.py` ไล่รันทุกเงื่อนไขเอง แล้วเขียน CSV กับตารางสรุปออกมา
โดยไม่ต้องมีคนนั่งกดหน้าเว็บ

```bash
python host/run_experiment.py --port COM6
```

ใช้เวลาราว 5 นาที รันครบ 5 เงื่อนไข (1 s / 250 ms / 50 ms / 10 ms / 250 ms ซ้ำ)
ได้ไฟล์ใน `runs/` และ `runs/summary.md` ที่วางลง `docs/results-template.md` ได้ทันที

ลองสั้นๆ ก่อนได้ด้วย `--quick` (20 ช็อตต่อเงื่อนไข ~1 นาที)

**สิ่งที่มันทำให้อัตโนมัติ:**

- sync นาฬิกา แล้วรายงาน uncertainty
- ยิงครบทุกอัตรา พร้อม jitter ที่ถูกต้องต่อเงื่อนไข
- จับ keydown ที่ระดับ OS (แม่นกว่าเบราว์เซอร์ ~1–5 ms)
- จับคู่ด้วย keycode → นับ **packet loss** ได้จริง
- **ตรวจ ABA ให้เอง** — รัน C2 ซ้ำท้ายชุด ถ้าสองรอบต่างกันเกิน tolerance
  มันจะบอกว่า `DRIFTED -- discard this session`

**ต้องเตรียมก่อนรัน:** flash `bt_combo`, จับคู่ Windows กับ **ESP32 Combo HID**
(ฝั่ง BLE) และปิดหน้าเว็บไม่ให้ถือ COM6 อยู่

> ระหว่างรัน **อย่าพิมพ์อะไร** คีย์ที่พิมพ์แทรกจะถูกนับเป็น `stray` และทำให้ช็อตนั้นเสียเปล่า

`host/logger.py` เป็นตัวเก่าที่ใช้โปรโตคอลก่อนหน้า — ใช้ `run_experiment.py` แทน

---

## ทางเลือก — CLI ที่แม่นกว่า

เบราว์เซอร์เพิ่ม overhead ของ event loop ตัวเองประมาณ 1–5 ms
ถ้าอยากได้เลขที่สะอาดกว่านี้ ใช้ `host/logger.py` ซึ่ง hook คีย์บอร์ดระดับ OS ตรงๆ

```bash
pip install pyserial pynput
```

```bash
python host/logger.py --port COM7 --count 100 --gap 250 --csv run1.csv
```

รันทั้งสองแบบแล้วเทียบกัน — ส่วนต่างคือ overhead ของเบราว์เซอร์ ซึ่งเป็นข้อมูลที่มีประโยชน์ในตัวมันเอง

---

## ข้อควรระวังเรื่องความแม่นยำ

- **Error floor** = `minRTT/2` จาก clock sync แสดงอยู่บนหน้าเว็บ ถ้าเกิน 2 ms ให้ sync ใหม่ตอนที่ USB ว่าง
- **Sync ใหม่ทุก ~10 นาที** — คริสตัลของ ESP32 กับ PC drift ต่างกันประมาณ 20–40 ppm
- **ปิด USB selective suspend** ใน Windows power settings ไม่งั้น serial จะมี spike
- **อย่าใช้ USB hub** ต่อตรงเข้าเครื่อง
- ถ้าใช้บอร์ด **ESP32-S3 native USB CDC** baud rate ไม่มีผล (เป็น USB จริง ไม่ใช่ UART bridge) — ดีกว่า CP2102 พอสมควร
- `getOutputTimestamp()` ในเบราว์เซอร์แม่นยำไม่เท่ากันทุกแพลตฟอร์ม ค่า **differential** (BT ลบ reference) เชื่อถือได้กว่าค่าดิบเสมอ

## เสียงขาดๆ หายๆ — วิธีไล่หาสาเหตุ

**underrun กับ overrun ฟังเหมือนกันเป๊ะ แต่แก้คนละทางตรงข้ามกัน** `bt_combo`
จึงนับแยกให้:

| ตัวนับ | แปลว่า | แก้ที่ |
|---|---|---|
| **underrun** เพิ่ม | บัฟเฟอร์**แห้ง** — เสียงมาไม่ทัน | วิทยุ / ต้นทาง / ไฟเลี้ยง |
| **overrun** เพิ่ม | บัฟเฟอร์**ล้น** — ระบายไม่ทัน | `RINGBUF_SIZE` เล็กไป หรือ writer โดนแย่ง CPU |
| ทั้งคู่เป็น 0 | เสียงขาดที่ระดับวิทยุก่อนถึง A2DP | ระยะทาง / สัญญาณรบกวน / ไฟตก |

### ขั้นตอน

1. flash `bt_combo` ตัวใหม่
2. หน้าเว็บ แท็บ 3 พิมพ์ `STAT RESET` แล้ว `BUF ON`
3. เล่นเพลงสัก 60 วินาที รอให้เสียงขาดสัก 2–3 ครั้ง
4. พิมพ์ `STAT` แล้วอ่านตัวเลข

canvas ในแท็บ 2 แสดง occupancy ของ ringbuffer สดๆ พร้อมตัวนับทั้งสอง —
ถ้าเห็นเส้นวิ่งลงไปแตะ 0 ทุกครั้งที่เสียงขาด นั่นคือ underrun ชัดเจน

### การทดสอบที่ชี้ขาดที่สุด

`bt_speaker` ตัวเดิมยังอยู่และ build ได้ มันเป็น **BR/EDR อย่างเดียว ไม่มี BLE เลย**

```bash
idf.py -C D:t_speaker -p COM6 flash
```

ถ้า `bt_speaker` เสียงนิ่งแต่ `bt_combo` ขาด → **ยืนยันว่าเป็นการแย่งเวลาวิทยุ
ของ dual mode** ไม่ใช่เรื่องไฟหรือบัฟเฟอร์

นี่เป็นผลการทดลองที่มีค่าสำหรับพรีเซนต์: dual mode แลกคุณภาพเสียงกับความสะดวก
ที่ใช้บอร์ดเดียว และวัดออกมาเป็นตัวเลขได้

### ถ้ายืนยันว่าเป็น dual mode

BLE กินเวลาวิทยุสองทาง — **advertising** (ทุก 20–30 ms ตลอดเวลาที่ยังไม่มีใครต่อ)
และ **connection event** (ทุก connection interval) ลดได้ทั้งคู่ใน `ble_hid.c`:

| แก้ | ผลต่อเสียง | ผลต่อ input lag |
|---|---|---|
| `adv_int_min/max` ให้ห่างขึ้น (เช่น 100–200 ms) | ดีขึ้น | ไม่กระทบ (แค่หาเจอช้าลง) |
| connection interval ยาวขึ้น | ดีขึ้น | **แย่ลงตามตรง** |
| ใส่ slave latency | ดีขึ้นตอนไม่ได้กดปุ่ม | แทบไม่กระทบ |

อันแรกได้ของฟรี ทำก่อนเลย ส่วนสองอันหลังเป็น tradeoff ที่**วัดได้ด้วยเครื่องมือนี้เอง**
— เปลี่ยนแล้ววัด input lag ซ้ำ จะได้กราฟแลกเปลี่ยนจริงไปใส่สไลด์

---

## Troubleshooting

**`Wrong boot mode detected (0x13)! The chip needs to be in download mode`**
วงจร auto-reset ของบอร์ด CH340 ตัวนี้รีเซ็ตชิปได้ แต่ดึง GPIO0 ลง LOW ไม่ได้
ชิปจึงบูตเข้า flash แทน ROM downloader ทำมือทุกครั้ง:
**กด BOOT ค้าง → แตะ EN/RST → ปล่อย BOOT** แล้วค่อยสั่ง flash
(esptool เห็น banner `boot:0x13 (SPI_FAST_FLASH_BOOT)` จาก ROM จึงรายงานค่านี้)

**`'.' is not recognized as an internal or external command`**
คุณอยู่ใน Command Prompt แต่ `.` เป็น dot-sourcing ของ PowerShell
รัน `D:\ble-latency-lab\idf-env.bat` แทน หรือพิมพ์ `powershell` เพื่อเข้า
PowerShell ก่อนแล้วค่อย dot-source

**`ERROR: ESP-IDF Python virtual environment ... not found`**
มาจากการเรียก `esp-idf\export.bat` ซึ่งเข้ากันไม่ได้กับตัวติดตั้งรุ่นใหม่บนเครื่องนี้
ใช้ `idf-env.bat` แทน

**`TypeError: expected string or bytes-like object, got 'NoneType'` ตอนรัน idf.py**
ขาด `ESP_IDF_VERSION` — `idf_component_manager` เรียก `Version.coerce()` กับค่านั้น
`idf-env.bat` เซ็ตให้แล้ว

**`Failed to connect to ESP32-S3`**
บอร์ดที่ต่ออยู่เป็น ESP32 ตัวธรรมดา ไม่ใช่ S3 — ต้องใช้ env `esp32dev`
ซึ่งตั้งเป็นค่าเริ่มต้นให้แล้ว ถ้าเผลอเลือก S3 จาก status bar ของ VS Code
esptool จะปฏิเสธเพราะชิปไม่ตรง แม้จะเข้า download mode ได้แล้วก็ตาม

**อยากรู้ว่าบอร์ดเป็นชิปอะไรโดยไม่ต้องเข้า download mode**
รีเซ็ตผ่าน DTR/RTS แล้วอ่าน banner ที่ ROM พิมพ์ออกมา 115200 baud —
มันบอกทั้งชื่อชิป, revision, ขนาด flash และชื่อ project ที่รันอยู่

**`'NimBLEDevice' has not been declared`** (แก้ไปแล้วในโค้ดชุดนี้)
`BleKeyboard.h` include แค่ `NimBLECharacteristic.h` กับ `NimBLEHIDDevice.h`
แล้วใช้ `#define BLEDevice NimBLEDevice` พึ่งให้ sketch include เอง
ถ้าคุณเอาโค้ด conn-param ไปใส่ firmware ตัวเอง อย่าลืม `#include <NimBLEDevice.h>`
**ก่อน** `#include <BleKeyboard.h>`

**firmware compile error ที่ `ble_gap_conn_find` หรือ `getPeerDevices`**
NimBLE-Arduino 1.x กับ 2.x มี API ต่างกัน ถ้า compile ไม่ผ่าน ให้ตั้ง
`#define ENABLE_CONN_PARAM_TWEAK 0` — เสียแค่ความสามารถในการอ่าน/ขอ connection
interval ส่วนการวัด latency ยังทำงานปกติทุกอย่าง

**badge ขึ้น `sync failed`**
ดู log ในแท็บ 3 — หน้าเว็บจะบอกสาเหตุที่แยกได้ 3 แบบ:

| ข้อความ | สาเหตุ | แก้ |
|---|---|---|
| `the board sent nothing at all` | ผิดพอร์ต หรือบอร์ดไม่ทำงาน | เช็ค COM port |
| `bytes arrived but they are not readable text` | **baud ไม่ตรง** | เปลี่ยนช่อง Baud แล้ว connect ใหม่ |
| `readable lines arrived but no PONG` | firmware ที่รันอยู่ยังไม่มี probe | flash ใหม่ |

**baud ที่ถูกต้อง** — สองอย่างนี้ไม่เท่ากัน:

| firmware | baud |
|---|---|
| `bt_speaker`, `ble_hid_wasd` (ESP-IDF) | **115200** |
| `firmware/ble_latency_probe` (PlatformIO) | **921600** |

ESP-IDF ตั้งค่านี้ที่ `CONFIG_ESP_CONSOLE_UART_BAUDRATE` ในหน้าเว็บมีช่อง Baud
ให้เลือก ดีฟอลต์เป็น 115200 แล้ว

**อยากได้ความแม่นยำมากกว่านี้** — ที่ 115200 บรรทัด PONG ใช้เวลาส่ง ~2 ms
ทำให้ `uncertainty` อยู่ราว 1–2 ms ถ้าอยากลดลง ให้เพิ่ม console baud:

```bash
idf.py -C D:\ble_hid_wasd menuconfig
```

ไปที่ *Component config → ESP System Settings → Channel for console output →
UART console baud rate* ตั้งเป็น 921600 แล้ว flash ใหม่ อย่าลืมเปลี่ยนช่อง Baud
ในหน้าเว็บให้ตรงกันด้วย

**เก็บ sample ได้น้อยกว่าจำนวนที่ยิง / log ขึ้น `shot N lost`**
keydown ไม่ถึงหน้าเว็บ ตรวจว่าหน้าต่างยัง focus อยู่ และ BLE ยังไม่หลุด
(ดู `LOG ble disconnected` ในแท็บ 3)

**Audio: `no onset` ทุกช็อต**
ไมค์ไกลเกินไปหรือ threshold สูงเกิน ดู canvas "Live mic level" ว่าเส้นประสีเหลือง
อยู่ต่ำกว่ายอดคลื่นตอนมีเสียงหรือเปล่า แล้วเร่ง volume ลำโพงขึ้น
