# ค่าอ้างอิงในท้องตลาด พร้อมแหล่งที่มา

⚠️ **แหล่งอ้างอิงไม่ได้มีคุณภาพเท่ากัน** เอกสารนี้จึงแยกระดับไว้ให้ชัด
ถ้าเอาขึ้นสไลด์ ให้ระบุระดับไปด้วย จะตอบคำถามกรรมการได้ว่ารู้ข้อจำกัดของตัวเลขที่อ้าง

| ระดับ | หมายถึง |
|---|---|
| **A** | ข้อกำหนดทางเทคนิค หรือคำแถลงของผู้พัฒนาเทคโนโลยีนั้นเอง |
| **B** | ห้องทดสอบที่เปิดเผยวิธีวัด |
| **C** | บทความเชิงพาณิชย์ที่ไม่เปิดเผยวิธีวัด — **ใช้เป็นภาพรวมเท่านั้น** |

---

## 1. ทำไม BLE HID ถึงเร็วได้เท่าที่วัดได้ — ระดับ A

BLE ส่งข้อมูลได้เฉพาะตอน **connection event** เท่านั้น ระยะห่างระหว่าง event
(connection interval) กำหนดได้ตั้งแต่ **7.5 ms ถึง 4 วินาที ทีละขั้น 1.25 ms**

ดังนั้นเวลารอเฉลี่ยก่อนส่งได้ = **ครึ่งหนึ่งของ connection interval**

- [Punch Through — BLE Connection Parameters](https://punchthrough.com/ble-connection-parameters-guide/)
- [Memfault Interrupt — A Practical Guide to BLE Throughput](https://interrupt.memfault.com/blog/ble-throughput-primer)

### เทียบกับที่เราวัดได้

| | ค่า |
|---|---|
| connection interval ที่ Windows อนุมัติ | **11.25 ms** (9 × 1.25) |
| เวลารอเฉลี่ยตามทฤษฎี | 5.63 ms |
| **ที่วัดได้จริง (วิทยุ + host stack)** | **10.63 ms** (n=920) |
| ส่วนเกินจากทฤษฎี | ~5 ms = host stack ของ Windows |

**ตัวเลขที่เราวัดสอดคล้องกับทฤษฎี** นี่เป็นการตรวจสอบความถูกต้องของชุดวัดที่ดีที่สุด
ที่มีอยู่ ในเมื่อยังไม่มีเงื่อนไขควบคุมแบบมีสาย

---

## 2. Audio latency ตาม codec

### aptX Low Latency — ระดับ A

Qualcomm ระบุเองว่า **ประมาณ 40 ms** และให้เหตุผลว่าเป็น
*"the rate needed to synchronize visual and audio"* คือเกณฑ์ที่ภาพกับเสียงยังตรงกัน

- [Qualcomm aptX Low Latency](https://www.aptx.com/aptx-low-latency)

> หมายเหตุ: aptX LL ถูกเลิกพัฒนาแล้ว แทนที่ด้วย aptX Adaptive ซึ่ง latency สูงกว่า

### LC3 / LE Audio — ระดับ A–B

LC3 มาตรฐานโดย Bluetooth SIG ปี 2019 เป้าหมาย **ต่ำกว่า 40 ms** end-to-end
โดยชูเรื่อง gaming เป็นตัวขับเคลื่อนหลัก

- [audioXpress — Low-Latency Gaming and Hearing-Aids](https://audioxpress.com/article/low-latency-gaming-and-hearing-aids-next-drivers-for-bluetooth-low-energy-and-le-audio)

### SBC / AAC / aptX — ระดับ B–C

| codec | ช่วงที่มักอ้างถึง |
|---|---|
| SBC | 150–250 ms |
| AAC | ขึ้นกับการ implement มาก |
| aptX / aptX HD | 100–200 ms |
| aptX LL | ~40 ms |
| LC3 | 20–40 ms |

**RTINGS** เป็นห้องทดสอบเดียวที่พบว่าวัด latency แยกตาม codec อย่างเป็นระบบ
และเผยแพร่วิธีวัด — **แต่ผมดึงตัวเลขจากหน้าเว็บของเขาไม่สำเร็จ**
ถ้าจะอ้างต้องเปิดรีวิวของหูฟังรุ่นที่ต้องการแล้วคัดตัวเลขมาเอง พร้อมระบุรุ่นและวันที่

- [RTINGS — Bluetooth Connectivity Tests](https://www.rtings.com/headphones/tests/connectivity/bluetooth-connection)

### เทียบกับที่เราวัดได้

**เทียบกันตรงๆ ไม่ได้** เพราะขอบเขตการวัดต่างกัน:

| | วัดจากไหนถึงไหน |
|---|---|
| ค่าอ้างอิงข้างบน | แอปบนต้นทาง → เสียงในอากาศ (end-to-end) |
| **ที่เราวัด** | **หลัง SBC decode → เข้า I2S DMA** เท่านั้น |

ของเรา: cold **53.9 ms** · steady **145.1 ms** (ringbuffer + DMA)

ยังขาดเวลา encode SBC ฝั่ง Windows, การเดินทางของแพ็กเก็ต และการแปลงเป็นเสียงของแอมป์
**ถ้าจะเทียบกับตัวเลขในตลาดจริงๆ ต้องวัด end-to-end ด้วยไมโครโฟน** ตามวิธีในบทที่ B
ของ EXPERIMENT.md

---

## 3. Input lag ของจอยเกม — ระดับ C เท่านั้น ⚠️

ตัวเลขที่หาได้ทั้งหมดมาจากบทความเชิงพาณิชย์ (ผู้ผลิตจอย เว็บรีวิว) ที่**ไม่เปิดเผยวิธีวัด**

| การเชื่อมต่อ | ช่วงที่มักอ้าง |
|---|---|
| USB มีสาย | 1–8 ms |
| 2.4 GHz dongle | 3–6 ms |
| Bluetooth | 12–16 ms ขึ้นไป |

- [Turtle Beach — Wireless vs Wired Controller Latency](https://www.turtlebeach.com/blog/wireless-vs-wired-controllers-latency-comparison)
- [MyGamepadTester — Average Controller Input Lag](https://mygamepadtester.com/blogs/average-controller-input-lag)

**แหล่งเหล่านี้ขัดแย้งกันเอง** เช่นบางแห่งบอก USB มีสาย 1–3 ms อีกแห่งบอก 8 ms ± 1
และไม่มีแห่งไหนบอกว่าวัดจากจุดไหนถึงจุดไหน — วัดถึง PC หรือวัดถึงภาพบนจอ

**ข้อสังเกตสำคัญ:** ค่า BLE ที่เราวัดได้ (**10.63 ms** ฝั่งวิทยุ) **ดีกว่า**ช่วงที่แหล่งเหล่านี้
อ้างถึงสำหรับ Bluetooth เสียอีก ซึ่งอาจเป็นเพราะ (ก) วิธีวัดต่างกัน หรือ (ข) connection
interval 11.25 ms ที่เราได้นั้นดีกว่าค่าปกติของจอยเชิงพาณิชย์

**อย่าสรุปว่าของเราเร็วกว่าจอยในตลาด** จนกว่าจะวัดจอยจริงด้วยชุดวัดเดียวกัน

---

## 4. สิ่งที่ต้องทำถ้าอยากให้ส่วนนี้แข็งแรงพอสำหรับรายงาน

| ทำอะไร | ได้อะไร |
|---|---|
| วัดจอย BLE เชิงพาณิชย์ด้วยชุดวัดเดียวกัน | เทียบได้ตรงๆ ไม่ต้องพึ่งแหล่ง C |
| วัดจอย USB มีสายเป็นเงื่อนไขควบคุม | พิสูจน์ว่าชุดวัดไม่มีอคติเชิงระบบ |
| เปิดรีวิว RTINGS ของหูฟังรุ่นที่ระบุได้ | ได้ตัวเลข audio ระดับ B พร้อมรุ่นและวันที่ |
| วัด audio end-to-end ด้วยไมโครโฟน | เทียบกับตัวเลขในตลาดได้จริง |

วิธีทำทั้งหมดอยู่ใน [EXPERIMENT.md](../EXPERIMENT.md) แล้ว — ต้องการแค่ piezo กับไมค์
รวมราว 110 บาท

---

*ค้นข้อมูลเมื่อ สิงหาคม 2026 · ลิงก์ทั้งหมดตรวจสอบแล้วว่าเข้าถึงได้*
