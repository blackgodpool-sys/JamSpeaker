# -*- coding: utf-8 -*-
"""Draw the schematic of the prototype as actually built, EasyEDA-sheet style.

Pin numbers come from the firmware (04_Firmware/bt_combo/main/audio.c, tft.c),
not from the July EasyEDA sheets, which used an ESP32-S3 (no Classic
Bluetooth, so no A2DP) and a single amplifier.

    python draw_schematic.py   ->  ../02_Schematics_Images/Schematic_JamSpeaker_actual.png
"""
import os
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle, Polygon, Circle
import matplotlib.font_manager as _fm

_FONTS = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, "01_Presentation", "Fonts")
for _w in (400, 700):
    _fm.fontManager.addfont(os.path.join(_FONTS, "IBMPlexSansThai-%d.ttf" % _w))

TH = "IBM Plex Sans Thai"
FRAME = "#8B1A1A"
BOX = "#8B1A1A"
PIN = "#1A1AA6"
TXT = "#1A1AA6"
RED, BLK = "#E01010", "#202020"
C_LRC, C_BCLK, C_DIN = "#E040E0", "#00C8E0", "#D4B800"
C_SPI = ["#2E7D32", "#1565C0", "#EF6C00", "#6A1B9A", "#00897B", "#5D4037", "#C2185B"]

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir,
                   "02_Schematics_Images", "Schematic_JamSpeaker_actual.png")

fig = plt.figure(figsize=(11.69, 8.27), dpi=200)
ax = fig.add_axes([0, 0, 1, 1])
ax.set_xlim(0, 297)
ax.set_ylim(0, 210)
ax.set_aspect("equal")
ax.axis("off")


def T(x, y, s, size=6.5, color=TXT, ha="left", va="center", bold=False, **kw):
    ax.text(x, y, s, fontsize=size, color=color, ha=ha, va=va, fontfamily=[TH, "DejaVu Sans"],
            fontweight="bold" if bold else "normal", **kw)


def W(pts, color=BLK, lw=1.1):
    xs, ys = zip(*pts)
    ax.plot(xs, ys, color=color, lw=lw, solid_capstyle="round", zorder=3)


def dot(x, y, color=BLK):
    ax.add_patch(Circle((x, y), 0.9, color=color, zorder=5))


def box(x0, y0, x1, y1, ref, name, sub=None):
    ax.add_patch(Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, ec=BOX, lw=1.2, zorder=4))
    T(x0, y1 + 2.6, ref + "   " + name, 6.3, BLK)
    if sub:
        T((x0 + x1) / 2, y0 - 2.8, sub, 6, BLK, ha="center")


def pin_l(x, y, label, num=None):          # pin on the left edge, stub going left
    W([(x - 5, y), (x, y)], PIN, 0.9)
    T(x + 1.2, y, label, 5.6)
    if num:
        T(x - 4.6, y + 1.6, num, 4.8, PIN)


def pin_r(x, y, label, num=None):          # pin on the right edge, stub going right
    W([(x, y), (x + 5, y)], PIN, 0.9)
    T(x - 1.2, y, label, 5.6, ha="right")
    if num:
        T(x + 0.6, y + 1.6, num, 4.8, PIN)


def pin_t(x, y, label):                    # pin on the top edge, stub going up
    W([(x, y), (x, y + 5)], PIN, 0.9)
    T(x, y - 1.8, label, 5.2, ha="center")


def pin_b(x, y, label):
    W([(x, y), (x, y - 5)], PIN, 0.9)
    T(x, y + 1.8, label, 5.2, ha="center")


def vcc(x, y, name, up=True):              # power flag: bar with net name
    d = 1 if up else -1
    W([(x, y), (x, y + 3 * d)], RED)
    W([(x - 2.2, y + 3 * d), (x + 2.2, y + 3 * d)], RED, 1.4)
    T(x, y + 5.3 * d, name, 5.6, RED, ha="center", bold=True)


def vcc_r(x, y, name):                     # power flag pointing right
    W([(x, y), (x + 3, y)], RED)
    W([(x + 3, y - 2.2), (x + 3, y + 2.2)], RED, 1.4)
    T(x + 4.2, y, name, 5.6, RED, bold=True)


def vcc_l(x, y, name):                     # power flag pointing left
    W([(x, y), (x - 3, y)], RED)
    W([(x - 3, y - 2.2), (x - 3, y + 2.2)], RED, 1.4)
    T(x - 4.2, y, name, 5.6, RED, ha="right", bold=True)


def resistor_h(x0, x1, y, label):
    m = (x0 + x1) / 2
    W([(x0, y), (m - 3.5, y)])
    W([(m + 3.5, y), (x1, y)])
    ax.add_patch(Rectangle((m - 3.5, y - 1.3), 7, 2.6, fill=False, ec=BLK, lw=1, zorder=4))
    T(m, y + 3, label, 5, BLK, ha="center")


def gnd(x, y):
    W([(x, y), (x, y - 3)])
    for i, w in enumerate((2.6, 1.7, 0.8)):
        W([(x - w, y - 3 - i * 1.0), (x + w, y - 3 - i * 1.0)], BLK, 1.0)


def gnd_r(x, y):
    W([(x, y), (x + 3, y)])
    for i, h in enumerate((2.6, 1.7, 0.8)):
        W([(x + 3 + i * 1.0, y - h), (x + 3 + i * 1.0, y + h)], BLK, 1.0)


def nc(x, y):
    ax.plot([x - 1.3, x + 1.3], [y - 1.3, y + 1.3], color=RED, lw=1, zorder=6)
    ax.plot([x - 1.3, x + 1.3], [y + 1.3, y - 1.3], color=RED, lw=1, zorder=6)


def resistor_v(x, y0, y1, label):
    m = (y0 + y1) / 2
    W([(x, y0), (x, m - 3.5)])
    W([(x, m + 3.5), (x, y1)])
    ax.add_patch(Rectangle((x - 1.3, m - 3.5), 2.6, 7, fill=False, ec=BLK, lw=1, zorder=4))
    T(x + 2.2, m, label, 5.4, BLK)


def speaker(x, y, ref, name):
    ax.add_patch(Rectangle((x, y - 3), 3, 6, fill=False, ec=BOX, lw=1.1, zorder=4))
    ax.add_patch(Polygon([(x + 3, y - 3), (x + 9, y - 8), (x + 9, y + 8), (x + 3, y + 3)],
                         fill=False, ec=BOX, lw=1.1, zorder=4))
    T(x - 2, y + 11, ref + "  " + name, 5.4, BLK)
    T(x + 1.5, y + 1.6, "+", 5, BLK, ha="center")
    T(x + 1.5, y - 1.6, "−", 5, BLK, ha="center")


# ---------------------------------------------------------------- sheet frame
ax.add_patch(Rectangle((5, 5), 287, 200, fill=False, ec=FRAME, lw=1.4))
ax.add_patch(Rectangle((9, 9), 279, 192, fill=False, ec=FRAME, lw=0.8))
for i in range(6):
    x = 9 + (i + 0.5) * 279 / 6
    for yy in (7, 203):
        T(x, yy, str(i + 1), 6, FRAME, ha="center")
    if i:
        for y0, y1 in ((5, 9), (201, 205)):
            ax.plot([9 + i * 279 / 6] * 2, [y0, y1], color=FRAME, lw=0.8)
for i, L in enumerate("ABCD"):
    y = 201 - (i + 0.5) * 192 / 4
    for xx in (7, 290):
        T(xx, y, L, 6, FRAME, ha="center")
    if i:
        for x0, x1 in ((5, 9), (288, 292)):
            ax.plot([x0, x1], [201 - i * 192 / 4] * 2, color=FRAME, lw=0.8)

# ---------------------------------------------------------------- ESP32
EX0, EX1, EY0, EY1 = 112, 142, 50, 150
box(EX0, EY0, EX1, EY1, "U1", "ESP32 DevKit V1 (ESP32-WROOM-32)",
    "Classic BT (A2DP) + BLE ในชิปเดียว")
pin_l(EX0, 144, "VIN (5V)")
pin_l(EX0, 134, "GND")
pin_l(EX0, 124, "3V3")
vcc(EX0 - 5, 144, "5V_MCU")
gnd(EX0 - 5, 134)
vcc_l(EX0 - 5, 124, "3V3")

I2S = [("GPIO27", "LRC", 144, C_LRC), ("GPIO26", "BCLK", 137, C_BCLK), ("GPIO25", "DIN", 130, C_DIN)]
SPI = [("GPIO14", "SCLK", 102), ("GPIO13", "MOSI", 95), ("GPIO23", "MISO", 88),
       ("GPIO22", "TFT_CS", 81), ("GPIO4", "DC", 74), ("GPIO16", "RST", 67), ("GPIO32", "T_CS", 60)]
for g, _, y, _c in I2S:
    pin_r(EX1, y, g)
for g, _, y in SPI:
    pin_r(EX1, y, g)

# ---------------------------------------------------------------- amplifiers
AX0, AX1 = 205, 228


def amp(y0, y1, ref, name, left_y, right_y, sd_direct):
    box(AX0, y0, AX1, y1, ref, name)
    for lab, y in zip(("LRC", "BCLK", "DIN"), left_y):
        pin_l(AX0, y, lab)
    vin, sd, gain, g, op, on = right_y
    for lab, y in (("VIN", vin), ("SD", sd), ("GAIN", gain), ("GND", g), ("OUT+", op), ("OUT−", on)):
        pin_r(AX1, y, lab)
    vcc_r(AX1 + 5, vin, "5V_AMP")
    if sd_direct:
        vcc_r(AX1 + 5, sd, "5V_AMP  (ตรง = ช่องซ้าย)")
    else:
        resistor_h(AX1 + 5, AX1 + 17, sd, "1MΩ")
        vcc_r(AX1 + 17, sd, "5V_AMP  (ผ่าน 1MΩ = ช่องขวา)")
    nc(AX1 + 5, gain)
    T(AX1 + 7.5, gain, "ปล่อยลอย = เกน 9 dB", 5, "#455A64")
    gnd_r(AX1 + 5, g)
    sx = AX1 + 40
    W([(AX1 + 5, op), (sx, op), (sx, (op + on) / 2 + 1.5)], RED)
    W([(AX1 + 5, on), (sx, on), (sx, (op + on) / 2 - 1.5)], BLK)
    return sx, (op + on) / 2


sx, sy = amp(110, 148, "U3", "MAX98357A ช่องขวา", (144, 137, 130), (145, 139, 133, 127, 120, 114), False)
speaker(sx, sy, "LS2", "ลำโพงขวา 4Ω 3W")
sx, sy = amp(155, 193, "U2", "MAX98357A ช่องซ้าย", (188, 181, 174), (189, 183, 177, 171, 164, 158), True)
speaker(sx, sy, "LS1", "ลำโพงซ้าย 4Ω 3W")

# I2S: straight to U3, vertical buses up to U2 (dots = joined)
BUS = {"LRC": (166, 188), "BCLK": (173, 181), "DIN": (180, 174)}
for g, lab, y, c in I2S:
    W([(EX1 + 5, y), (AX0 - 5, y)], c, 1.3)
    xb, yu = BUS[lab]
    W([(xb, y), (xb, yu), (AX0 - 5, yu)], c, 1.3)
    dot(xb, y, c)
    T(EX1 + 7, y + 1.6, lab, 5.2, c, bold=True)
T(EX1 + 7, 196, "I2S ต่อขนานเข้าแอมป์ทั้งสองตัว", 5.6, BLK, bold=True)

# ---------------------------------------------------------------- TFT
TX0, TX1, TY0, TY1 = 205, 240, 54, 104
box(TX0, TY0, TX1, TY1, "U4", "จอ TFT 2.8\" ST7789 + ทัช XPT2046",
    "ขาทัช T_CLK / T_DIN / T_DO ต่อร่วมกับ SCK / SDI / SDO")
tft_lab = ["SCK + T_CLK", "SDI + T_DIN", "SDO + T_DO", "CS", "DC", "RESET", "T_CS"]
for i, ((g, lab, y), tl) in enumerate(zip(SPI, tft_lab)):
    pin_l(TX0, y, tl)
    W([(EX1 + 5, y), (TX0 - 5, y)], C_SPI[i], 1.2)
    T(EX1 + 7, y + 1.6, lab, 5.2, C_SPI[i], bold=True)
T(EX1 + 7, 108, "SPI", 5.6, BLK, bold=True)
for lab, y, kind in (("VCC", 99, "3v3"), ("LED", 91, "3v3"), ("GND", 83, "gnd"), ("T_IRQ", 70, "nc")):
    pin_r(TX1, y, lab)
    if kind == "3v3":
        vcc_r(TX1 + 5, y, "3V3")
    elif kind == "gnd":
        gnd_r(TX1 + 5, y)
    else:
        nc(TX1 + 5, y)
T(TX1 + 2, 64, "ไฟหลังจอต่อ 3V3 ตรง\nT_IRQ ไม่ใช้", 5.2, "#455A64", va="top")

# ---------------------------------------------------------------- power
BX = 24
T(14, 190, "ภาคจ่ายไฟ", 7.5, BLK, bold=True)
W([(BX, 152), (BX, 150)], RED)
for y in (150, 145):
    W([(BX - 4, y), (BX + 4, y)], BLK, 1.6)
    W([(BX - 2.2, y - 2), (BX + 2.2, y - 2)], BLK, 3)
T(BX - 6, 151, "+", 6, RED, bold=True)
T(BX + 6, 146, "BT1  18650 × 2 (2S)\n7.4V 2.6Ah\nมีวงจรป้องกันในแพ็ก", 5.4, BLK)
W([(BX, 143), (BX, 138)])
gnd(BX, 138)
W([(BX, 152), (BX, 168), (40, 168)], RED)
ax.add_patch(Circle((41, 168), 0.7, fill=False, ec=BLK, zorder=5))
W([(41.5, 168.3), (47.5, 171.5)], BLK, 1.1)
ax.add_patch(Circle((48.5, 168), 0.7, fill=False, ec=BLK, zorder=5))
T(38, 175, "SW1 เปิด/ปิด", 5.4, BLK)
W([(49, 168), (58, 168)], RED)
BUX0, BUX1 = 63, 90
box(BUX0, 150, BUX1, 175, "PS1", "ลดแรงดันแบบสวิตชิ่ง → 5V")
pin_l(BUX0, 168, "IN+")
pin_l(BUX0, 157, "IN−")
pin_r(BUX1, 168, "OUT+")
pin_r(BUX1, 157, "OUT−")
gnd(BUX0 - 5, 157)
gnd(BUX1 + 5, 157)
W([(BUX1 + 5, 168), (98, 168)], RED)
dot(98, 168, RED)
W([(98, 168), (98, 178)], RED)
vcc(98, 178, "5V_AMP")
W([(98, 168), (98, 160), (104, 160), (104, 164)], RED)
vcc(104, 164, "5V_MCU")
T(63, 146, "แยกสายไฟแอมป์กับบอร์ดตั้งแต่ขา OUT+\nแก้บอร์ดดับตอนเสียงดัง (ไฟตก 6 → 0 ครั้ง)", 5.2, "#455A64", va="top")

# charger: USB-C PD trigger (asks 12V) -> 2S charger -> battery +
box(14, 92, 40, 112, "J1", "USB-C PD ขอไฟ 12V")
pin_r(40, 106, "12V")
pin_r(40, 98, "GND")
box(55, 92, 82, 112, "CH1", "ชาร์จ Li-ion 2 เซลล์")
pin_l(55, 106, "IN+")
pin_l(55, 98, "IN−")
pin_r(82, 106, "BAT+")
pin_r(82, 98, "BAT−")
W([(45, 106), (50, 106)], RED)
W([(45, 98), (50, 98)])
W([(87, 106), (92, 106), (92, 122), (16, 122), (16, 160), (BX, 160)], RED)
dot(BX, 160, RED)
gnd(87, 98)

# ---------------------------------------------------------------- wireless links
ax.add_patch(Rectangle((14, 40), 80, 38, fill=False, ec="#607D8B", lw=0.9, ls=(0, (4, 2))))
T(18, 73, "การเชื่อมต่อไร้สาย (ไม่มีสาย)", 6.5, BLK, bold=True)
T(18, 65, "มือถือ / คอมพิวเตอร์  → A2DP (Classic BT) →  U1", 5.8, BLK)
T(18, 58, "U1  → BLE (Central) →  กีตาร์ Litejam", 5.8, BLK)
T(18, 51, "ส่งระดับจังหวะเพลง 0–100 ทุก 60 ms ไปช่อง EE06", 5.4, "#455A64")
T(18, 45, "ปุ่มกดห้าปุ่มถอดออก 1 ธ.ค. (ใช้จอสัมผัสแทน)", 5.4, "#455A64")

# ---------------------------------------------------------------- title block
TB = (190, 9, 288, 36)
ax.add_patch(Rectangle((TB[0], TB[1]), TB[2] - TB[0], TB[3] - TB[1], fill=False, ec=FRAME, lw=1))
for y in (27, 20, 14.5):
    ax.plot([TB[0], TB[2]], [y, y], color=FRAME, lw=0.8)
ax.plot([255, 255], [TB[1], TB[3]], color=FRAME, lw=0.8)
T(192, 33.5, "TITLE:", 5.6, BLK)
T(200, 30, "JamSpeaker — วงจรต้นแบบที่ประกอบจริง", 6.8, TXT, bold=True)
T(257, 31.5, "REV: 2.0", 6, BLK)
T(192, 23.5, "บริษัท:  BNK MUSICMALL", 5.8, BLK)
T(257, 23.5, "Sheet: 1/1", 5.8, BLK)
T(192, 17.2, "วันที่:  2026-12-18", 5.8, BLK)
T(257, 17.2, "INC 473", 5.8, BLK)
T(192, 11.8, "ขาทุกขาอ้างอิงจากเฟิร์มแวร์ audio.c และ tft.c", 5.2, "#455A64")
T(257, 11.8, "ผู้วาด: ธนชาติ ข.", 5.4, BLK)

fig.savefig(OUT, facecolor="white")
print("saved", os.path.abspath(OUT))
