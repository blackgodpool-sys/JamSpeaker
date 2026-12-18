"""
Builds the results deck as a .pptx for import into Canva.

Canva imports PowerPoint natively and keeps every element editable, which is a
far safer route than driving its canvas editor element by element.

    python build_deck.py            -> docs/ESP32_Latency_Results.pptx
"""

import os
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                   "ESP32_Latency_Results.pptx")

# Palette carried over from the results page, so the deck and the web version
# read as one piece of work.  The four data hues are the validated categorical
# slots; dark ground dominates and orange is the single sharp accent, because
# orange marks the finding (debounce) that the whole deck builds toward.
INK        = RGBColor(0x10, 0x17, 0x20)
GROUND     = RGBColor(0x0E, 0x12, 0x16)
PAPER      = RGBColor(0xF2, 0xF5, 0xF8)
CARD       = RGBColor(0xFF, 0xFF, 0xFF)
CARD_DK    = RGBColor(0x1A, 0x1A, 0x19)
MUTED      = RGBColor(0x74, 0x81, 0x8F)
MUTED_DK   = RGBColor(0xA8, 0xB4, 0xC0)
LINE       = RGBColor(0xD5, 0xDD, 0xE6)

CH1 = RGBColor(0x2A, 0x78, 0xD6)   # radio + host
CH2 = RGBColor(0xEB, 0x68, 0x34)   # debounce + poll   (the accent)
CH3 = RGBColor(0x1B, 0xAF, 0x7A)   # ringbuffer
CH4 = RGBColor(0xED, 0xA1, 0x00)   # i2s dma
PASS = RGBColor(0x1A, 0x7F, 0x45)
WARN = RGBColor(0x9A, 0x5B, 0x00)

# Tahoma covers Thai on every Windows install and keeps stable metrics;
# Consolas gives the figures a tabular, instrument-panel feel.
SANS = "Tahoma"
MONO = "Consolas"

W, H = 13.333, 7.5
M = 0.75                      # slide margin, comfortably over the 0.5" floor


def txt(slide, x, y, w, h, text, size=16, bold=False, color=INK,
        font=SANS, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP,
        space_after=0, line=None):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    lines = text.split("\n") if isinstance(text, str) else text
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.space_after = Pt(space_after)
        if line:
            p.line_spacing = line
        r = p.add_run()
        r.text = ln
        r.font.size = Pt(size)
        r.font.bold = bold
        r.font.color.rgb = color
        r.font.name = font
    return box


def rect(slide, x, y, w, h, fill, radius=None, lineclr=None):
    shape = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if radius:
        s.adjustments[0] = radius
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    if lineclr:
        s.line.color.rgb = lineclr
        s.line.width = Pt(1)
    else:
        s.line.fill.background()
    s.shadow.inherit = False
    s.text_frame.text = ""
    return s


def circle(slide, x, y, d, fill):
    s = slide.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y),
                               Inches(d), Inches(d))
    s.fill.solid()
    s.fill.fore_color.rgb = fill
    s.line.fill.background()
    s.shadow.inherit = False
    return s


def blank(prs, dark=False):
    s = prs.slides.add_slide(prs.slide_layouts[6])
    bg = s.background.fill
    bg.solid()
    bg.fore_color.rgb = GROUND if dark else PAPER
    return s


def heading(slide, kicker, title, dark=False):
    txt(slide, M, 0.62, 10, 0.28, kicker, size=11, bold=True,
        color=MUTED_DK if dark else MUTED, font=MONO)
    txt(slide, M, 0.98, W - 2 * M, 0.75, title, size=30, bold=True,
        color=PAPER if dark else INK)


def stat(slide, x, y, w, value, unit, label, color, dark=False):
    """Large figure with its unit and caption — the deck's repeating motif."""
    txt(slide, x, y, w, 1.0, value, size=52, bold=True, color=color, font=MONO)
    txt(slide, x, y + 0.96, w, 0.3, unit, size=14,
        color=MUTED_DK if dark else MUTED, font=MONO)
    txt(slide, x, y + 1.30, w, 0.8, label, size=13,
        color=PAPER if dark else INK, line=1.25)


def table(slide, x, y, w, headers, rows, colw, head_color=INK,
          row_h=0.34, size=12):
    """Plain grid: header rule, hairline row rules, no zebra fill."""
    cx = x
    for i, htext in enumerate(headers):
        al = PP_ALIGN.LEFT if i == 0 else PP_ALIGN.RIGHT
        txt(slide, cx, y, colw[i], 0.26, htext, size=10, bold=True,
            color=MUTED, font=MONO, align=al)
        cx += colw[i]
    ln = rect(slide, x, y + 0.30, w, 0.02, RGBColor(0xB6, 0xC2, 0xCE))

    ry = y + 0.40
    for row in rows:
        cx = x
        for i, cell in enumerate(row):
            al = PP_ALIGN.LEFT if i == 0 else PP_ALIGN.RIGHT
            val, clr, bold = cell if isinstance(cell, tuple) else (cell, INK, False)
            txt(slide, cx, ry + 0.04, colw[i], 0.26, val, size=size, bold=bold,
                color=clr, font=SANS if i == 0 else MONO, align=al)
            cx += colw[i]
        rect(slide, x, ry + row_h - 0.02, w, 0.01, LINE)
        ry += row_h
    return ry


def note(slide, x, y, w, text, color=CH2, dark=False):
    """Boxed takeaway. A tinted card with an icon dot — never an edge stripe."""
    h = 0.30 + 0.26 * (text.count("\n") + 1)
    card = rect(slide, x, y, w, h, CARD_DK if dark else CARD, radius=0.08,
                lineclr=RGBColor(0x2C, 0x33, 0x3B) if dark else LINE)
    circle(slide, x + 0.22, y + 0.24, 0.16, color)
    txt(slide, x + 0.55, y + 0.16, w - 0.8, h - 0.3, text, size=13,
        color=PAPER if dark else INK, line=1.3)
    return card


# ─────────────────────────────────────────────────────────────── build ──

prs = Presentation()
prs.slide_width = Inches(W)
prs.slide_height = Inches(H)

# 1 ── title -------------------------------------------------------------
s = blank(prs, dark=True)
txt(s, M, 1.55, 11.5, 0.35, "ผลการทดลอง · สิงหาคม 2026", size=13, bold=True,
    color=CH2, font=MONO)
txt(s, M, 2.05, 11.2, 1.9,
    "การวัด Latency ของ\nBLE Controller และ Bluetooth Speaker",
    size=44, bold=True, color=PAPER, line=1.12)
txt(s, M, 4.25, 9.6,
    0.9,
    "วัดสองเส้นทางแยกกันบน ESP32 ตัวเดียว โดยให้อุปกรณ์สแตมป์เวลาเอง "
    "แล้วเทียบนาฬิกากับ PC ผ่านสาย serial",
    size=16, color=MUTED_DK, line=1.4)

for i, (k, v) in enumerate([("ตัวอย่างรวม", "960"), ("Packet loss", "0.00%"),
                            ("Conn interval", "11.25 ms"),
                            ("Uncertainty", "±2.54 ms")]):
    x = M + i * 2.95
    txt(s, x, 5.55, 2.7, 0.24, k, size=10, bold=True, color=MUTED, font=MONO)
    txt(s, x, 5.85, 2.7, 0.4, v, size=22, bold=True, color=PAPER, font=MONO)

# 2 ── method ------------------------------------------------------------
s = blank(prs)
heading(s, "วิธีวัด", "ทำไมตัวเลขชุดนี้ถึงเชื่อได้")
txt(s, M, 1.85, 6.1,
    1.5,
    "ปัญหาของการวัด latency คือมีนาฬิกาสองเรือน — ของ ESP32 กับของ PC\n"
    "ถ้าไม่เทียบกันก่อน เวลาเดินทางของสาย serial จะถูกนับรวมเข้าไปในผล",
    size=15, color=INK, line=1.45)

for i, (n, t, d) in enumerate([
        ("1", "เทียบนาฬิกา",
         "PC ส่ง PING · ESP32 ตอบ PONG พร้อม timestamp\nทำ 60 รอบ เลือกรอบที่ไป-กลับเร็วที่สุด"),
        ("2", "อุปกรณ์สแตมป์เวลาเอง",
         "บอร์ดบันทึกไมโครวินาทีที่เหตุการณ์เกิดจริง\nไม่ใช่ตอนที่ PC ได้ยิน"),
        ("3", "หักเวลาสายออก",
         "ผลที่เหลือคือความหน่วงของระบบล้วน\nเหลือความคลาดเคลื่อนเพียง ±2.54 ms")]):
    y = 3.6 + i * 1.18
    circle(s, M, y, 0.42, CH1)
    txt(s, M + 0.13, y + 0.09, 0.3, 0.3, n, size=15, bold=True, color=PAPER,
        font=MONO)
    txt(s, M + 0.68, y + 0.02, 5.6, 0.3, t, size=15, bold=True, color=INK)
    txt(s, M + 0.68, y + 0.35, 5.6, 0.62, d, size=12, color=MUTED, line=1.3)

card = rect(s, 7.35, 1.85, 5.25, 4.55, CARD, radius=0.05, lineclr=LINE)
txt(s, 7.75, 2.2, 4.45, 0.3, "สองเส้นทางที่วัดแยกกัน", size=14, bold=True,
    color=INK)
for i, (lbl, sub, clr) in enumerate([
        ("INPUT", "ปุ่ม → BLE HID → คีย์ที่ Windows", CH1),
        ("AUDIO", "PC → A2DP → I2S → ลำโพง", CH3)]):
    y = 2.85 + i * 1.75
    rect(s, 7.75, y, 4.45, 1.45, PAPER, radius=0.06)
    circle(s, 8.0, y + 0.28, 0.22, clr)
    txt(s, 8.35, y + 0.22, 3.7, 0.3, lbl, size=13, bold=True, color=clr,
        font=MONO)
    txt(s, 8.0, y + 0.72, 4.0, 0.55, sub, size=12, color=MUTED, line=1.3)

# 3 ── headline finding --------------------------------------------------
s = blank(prs)
heading(s, "ผลหลัก", "เวลาไปอยู่ไหน")

stat(s, M, 1.95, 3.4, "20.55", "ms", "debounce + poll\nในโค้ดของเราเอง", CH2)
stat(s, 4.55, 1.95, 3.4, "10.63", "ms", "วิทยุ + host stack\nของ Bluetooth", CH1)
stat(s, 8.35, 1.95, 3.4, "45.09", "ms", "รวมที่ผู้ใช้รู้สึก\nตอนกดปุ่มจริง", INK)

txt(s, M, 4.15, 11.5, 0.3, "สัดส่วนของเวลาตอนกดปุ่มจริง", size=12, bold=True,
    color=MUTED, font=MONO)
total = 45.09
bw = 11.8
rect(s, M, 4.5, bw * 20.55 / total, 0.52, CH2, radius=0.12)
rect(s, M + bw * 20.55 / total + 0.03, 4.5, bw * 24.53 / total - 0.03, 0.52,
     CH1, radius=0.12)
txt(s, M + 0.2, 4.63, 3.0, 0.28, "debounce + poll  20.55", size=12, bold=True,
    color=PAPER, font=MONO)
txt(s, M + bw * 20.55 / total + 0.25, 4.63, 3.4, 0.28,
    "วิทยุ + host  24.53", size=12, bold=True, color=PAPER, font=MONO)

note(s, M, 5.42,  11.8,
     "เกือบครึ่งของความหน่วงมาจาก BTN_DEBOUNCE_MS 20 ในเฟิร์มแวร์ของเราเอง ไม่ใช่จาก Bluetooth\n"
     "และช่วงนี้นิ่งมาก — วัด 40 ครั้งได้ 19.99 ถึง 20.68 ms กว้างเพียง 0.69 ms")

# 4 ── input table -------------------------------------------------------
s = blank(prs)
heading(s, "ช่องวัดที่ 1 · Input", "BLE HID input latency")
txt(s, M, 1.82, 11.5, 0.3,
    "บอร์ดยิงคำสั่งกดเอง ข้ามปุ่มและ debounce ทั้งหมด ค่าที่ได้จึงเป็นวิทยุกับ host stack ล้วน",
    size=14, color=MUTED)

end_y = table(s, M, 2.42, 11.8,
              ["เงื่อนไข", "gap (ms)", "ตรึง gap", "n", "loss", "average",
               "median", "p95", "p99", "sd"],
              [["C1", "1000", "ไม่", "120", ("0.00%", PASS, True), "10.63",
                ("10.08", INK, True), "14.95", "26.10", "6.78"],
               ["C2", "250", "ไม่", "200", ("0.00%", PASS, True), "11.41",
                ("11.28", INK, True), "15.79", "26.64", "5.77"],
               ["C3", "50", "ใช่", "200", ("0.00%", PASS, True), "10.25",
                ("9.98", INK, True), "17.47", "34.20", "6.37"],
               ["C4", "10", "ใช่", "200", ("0.00%", PASS, True), "11.58",
                ("9.85", INK, True), "17.35", "54.60", "6.59"],
               ["C2 ซ้ำ", "250", "ไม่", "200", ("0.00%", PASS, True), "10.91",
                ("10.91", INK, True), "16.00", "23.24", "3.70"]],
              [2.0, 1.25, 1.05, 0.8, 1.0, 1.15, 1.15, 1.15, 1.15, 1.1])

note(s, M, end_y + 0.35, 5.75,
     "ยิงรวม 920 ช็อต ได้กลับครบ 920\nไม่มี report หายแม้แต่ตัวเดียว ทุกอัตรา", PASS)
note(s, M + 6.05, end_y + 0.35, 5.75,
     "ยิงถี่ขึ้นค่ากลางไม่แย่ลง แต่หางกว้างขึ้น\nที่ 10 ms ค่า p99 ขึ้นไปถึง 54.60 ms", CH4)

# 5 ── average vs median -------------------------------------------------
s = blank(prs)
heading(s, "การอ่านผล", "ทำไมตัวเลขเดียวไม่พอ")

card = rect(s, M, 1.95, 5.7, 3.35, CARD, radius=0.05, lineclr=LINE)
txt(s, M + 0.42, 2.25, 4.9, 0.3, "ชุดกดปุ่มจริง · 40 ครั้ง", size=13, bold=True,
    color=MUTED, font=MONO)
txt(s, M + 0.42, 2.7, 2.3, 0.75, "71.73", size=40, bold=True, color=CH2,
    font=MONO)
txt(s, M + 0.42, 3.50, 2.3, 0.25, "average", size=13, color=MUTED, font=MONO)
txt(s, M + 3.15, 2.7, 2.3, 0.75, "45.09", size=40, bold=True, color=CH1,
    font=MONO)
txt(s, M + 3.15, 3.50, 2.3, 0.25, "median", size=13, color=MUTED, font=MONO)
txt(s, M + 0.42, 3.95, 5.0, 1.1,
    "ห่างกัน 26.6 ms เพราะการกด 33% ใช้เวลาเกิน 60 ms\n"
    "ทำให้หางด้านช้าดึงค่าเฉลี่ยขึ้นไป",
    size=13, color=INK, line=1.35)

card = rect(s, 7.35, 1.95, 5.25, 3.35, CARD, radius=0.05, lineclr=LINE)
txt(s, 7.75, 2.25, 4.45, 0.3, "ชุด auto-fire · 920 ช็อต", size=13, bold=True,
    color=MUTED, font=MONO)
txt(s, 7.75, 2.7, 2.0, 0.75, "10.99", size=40, bold=True, color=CH2, font=MONO)
txt(s, 7.75, 3.50, 2.0, 0.25, "average", size=13, color=MUTED, font=MONO)
txt(s, 10.1, 2.7, 2.0, 0.75, "10.63", size=40, bold=True, color=CH1, font=MONO)
txt(s, 10.1, 3.50, 2.0, 0.25, "median", size=13, color=MUTED, font=MONO)
txt(s, 7.75, 3.95, 4.45, 1.1,
    "ห่างกันเพียง 0.36 ms เพราะไม่มีมือมนุษย์\nและระยะห่างระหว่างช็อตถูกคุมไว้",
    size=13, color=INK, line=1.35)

note(s, M, 5.55, 11.8,
     "รายงานแต่ average จะบอกว่าระบบช้ากว่าที่ผู้ใช้รู้สึกจริง\n"
     "รายงานแต่ median จะซ่อนว่าหนึ่งในสามของการกดช้ากว่านั้นมาก — ต้องรายงานคู่กับ p95 และ p99 เสมอ")

# 6 ── audio -------------------------------------------------------------
s = blank(prs)
heading(s, "ช่องวัดที่ 2 · Audio", "A2DP audio latency")
txt(s, M, 1.82, 11.5, 0.3,
    "ลำโพงสแตมป์เวลาให้เสียงชุดเดียวกันสองจุด ไม่ใช้ไมโครโฟน จึงไม่มีความหน่วงขาเข้าที่ต้องหักล้าง",
    size=14, color=MUTED)

for i, (title_, rb, dma, tot, clr, sub) in enumerate([
        ("Cold — คลิกเดี่ยวบนความเงียบ", 10.39, 43.54, 53.93, CH3,
         "บัฟเฟอร์ว่าง เสียงผ่านเกือบทันที"),
        ("Steady — เพลงเล่นต่อเนื่อง", 101.60, 43.54, 145.14, CH3,
         "ringbuffer สะสมไว้กันสะดุด")]):
    y = 2.42 + i * 1.92
    txt(s, M, y, 6.0, 0.3, title_, size=15, bold=True, color=INK)
    txt(s, M, y + 0.34, 6.0, 0.25, sub, size=12, color=MUTED)
    scale = 11.8 / 145.14
    rect(s, M, y + 0.72, rb * scale, 0.5, CH3, radius=0.12)
    rect(s, M + rb * scale + 0.03, y + 0.72, dma * scale - 0.03, 0.5, CH4,
         radius=0.12)
    if rb > 40:
        txt(s, M + 0.2, y + 0.84, 3.0, 0.26, f"ringbuffer  {rb:.2f}", size=12,
            bold=True, color=PAPER, font=MONO)
    txt(s, M + rb * scale + 0.25, y + 0.84, 3.0, 0.26, f"I2S DMA  {dma:.2f}",
        size=12, bold=True, color=PAPER, font=MONO)
    txt(s, 11.05, y + 0.02, 1.55, 0.52, f"{tot:.1f}", size=26, bold=True,
        color=INK, font=MONO, align=PP_ALIGN.RIGHT)
    txt(s, 11.05, y + 0.56, 1.55, 0.25, "ms รวมในบอร์ด", size=11, color=MUTED,
        font=MONO, align=PP_ALIGN.RIGHT)

note(s, M, 6.08, 11.8,
     "ตัวเลขนี้ยังไม่ใช่ end-to-end — วัดจากหลัง SBC decode ถึงเข้า I2S DMA เท่านั้น\n"
     "ยังไม่รวมเวลาที่ Windows เข้ารหัส การเดินทางของแพ็กเก็ต และการแปลงเป็นเสียงของแอมป์", WARN)

# 7 ── validity ----------------------------------------------------------
s = blank(prs)
heading(s, "ความน่าเชื่อถือ", "ตรวจสอบก่อนเชื่อผล")

items = [("ผ่าน", PASS, "ABA control",
          "รันเงื่อนไข 250 ms ซ้ำท้ายชุด ได้ 11.28 เทียบ 10.91\nต่างกัน 0.37 ms ไม่มี drift ตลอด 5 นาที"),
         ("ผ่าน", PASS, "ตรงกับทฤษฎี BLE",
          "connection interval 11.25 ms → รอเฉลี่ย 5.63 ms\nวัดได้ 10.63 ms ส่วนเกินคือ host stack"),
         ("ผ่าน", PASS, "ไม่มี report หาย",
          "920 ช็อตได้กลับครบ 920 ยืนยันด้วยการวนคีย์\n12 ตัว ช่องว่างในลำดับจึงตรวจจับได้"),
         ("ยังไม่มี", WARN, "เงื่อนไขควบคุมแบบมีสาย",
          "ยังไม่ได้วัดจอย USB เป็นพื้นอ้างอิง จึงยังไม่ได้\nพิสูจน์ว่าชุดวัดไม่มีอคติเชิงระบบ")]
for i, (st_, clr, title_, desc) in enumerate(items):
    x = M + (i % 2) * 6.05
    y = 2.0 + (i // 2) * 2.2
    rect(s, x, y, 5.75, 1.9, CARD, radius=0.05, lineclr=LINE)
    circle(s, x + 0.35, y + 0.35, 0.2, clr)
    txt(s, x + 0.72, y + 0.29, 3.0, 0.28, st_, size=11, bold=True, color=clr,
        font=MONO)
    txt(s, x + 0.35, y + 0.72, 5.05, 0.3, title_, size=15, bold=True, color=INK)
    txt(s, x + 0.35, y + 1.12, 5.05, 0.7, desc, size=12, color=MUTED, line=1.3)

note(s, M, 6.38, 11.8,
     "ข้อที่สองสำคัญที่สุด — ตัวเลขที่วัดได้ตรงกับสเปกของ Bluetooth โดยที่เราไม่ได้ปรับอะไรให้เข้าหากัน",
     PASS)

# 8 ── reference ---------------------------------------------------------
s = blank(prs)
heading(s, "เทียบค่าอ้างอิง", "ค่าในตลาด และคุณภาพของแหล่ง")

for i, (g, clr, d) in enumerate([("A", PASS, "สเปกหรือคำแถลงของผู้พัฒนาเอง"),
                                 ("B", WARN, "ห้องทดสอบที่เปิดเผยวิธีวัด"),
                                 ("C", RGBColor(0xB3, 0x26, 0x1E),
                                  "บทความพาณิชย์ที่ไม่บอกวิธีวัด")]):
    x = M + i * 3.95
    circle(s, x, 1.85, 0.34, clr)
    txt(s, x + 0.1, 1.92, 0.3, 0.24, g, size=13, bold=True, color=PAPER,
        font=MONO)
    txt(s, x + 0.5, 1.9, 3.3, 0.3, d, size=12, color=INK)

end_y = table(s, M, 2.6, 11.8,
              ["รายการ", "ค่าอ้างอิง", "ระดับ", "ที่เราวัดได้"],
              [["BLE connection interval", "7.5 ms – 4 s", ("A", PASS, True),
                "11.25 ms"],
               ["BLE HID — ช่วงวิทยุ", "ครึ่งหนึ่งของ interval", ("A", PASS, True),
                ("10.63 ms", INK, True)],
               ["จอย USB มีสาย", "1 – 8 ms", ("C", RGBColor(0xB3, 0x26, 0x1E), True),
                ("ยังไม่ได้วัด", MUTED, False)],
               ["จอย 2.4 GHz dongle", "3 – 6 ms", ("C", RGBColor(0xB3, 0x26, 0x1E), True),
                ("ยังไม่ได้วัด", MUTED, False)],
               ["จอย Bluetooth", "12 – 16 ms ขึ้นไป", ("C", RGBColor(0xB3, 0x26, 0x1E), True),
                ("10.63 ms", INK, True)],
               ["เสียง SBC", "150 – 250 ms", ("B", WARN, True), "53.9 / 145.1 ms"],
               ["เสียง aptX Low Latency", "≈ 40 ms", ("A", PASS, True),
                ("—", MUTED, False)],
               ["เสียง LE Audio LC3", "20 – 40 ms", ("A", PASS, True),
                ("—", MUTED, False)]],
              [4.6, 3.0, 1.4, 2.8], row_h=0.36)

note(s, M, end_y + 0.28, 11.8,
     "ค่าจอยทั้งหมดเป็นระดับ C และแหล่งขัดแย้งกันเอง — อย่าสรุปว่าของเราเร็วกว่าจอยในตลาด\n"
     "จนกว่าจะวัดจอยจริงด้วยชุดวัดเดียวกัน  ·  ค่าเสียงเทียบตรงไม่ได้เพราะวัดคนละช่วง",
     RGBColor(0xB3, 0x26, 0x1E))

# 9 ── limits & next -----------------------------------------------------
s = blank(prs, dark=True)
heading(s, "สรุป", "สิ่งที่ยังตอบไม่ได้ และก้าวต่อไป", dark=True)

txt(s, M, 2.05, 5.6, 0.3, "ข้อจำกัดของผลชุดนี้", size=15, bold=True, color=CH2)
for i, t in enumerate([
        "ไม่มีเงื่อนไขควบคุมแบบมีสาย จึงยังไม่ได้พิสูจน์ว่าชุดวัดไม่มีอคติ",
        "ชุดกดปุ่มมีเพียง 40 ตัวอย่าง และยังไม่ทราบ connection interval",
        "เสียงยังไม่ได้วัด end-to-end ถึงหูผู้ฟัง",
        "วัดบนเครื่องเดียว ไม่ได้คุมสภาพคลื่นรบกวน"]):
    y = 2.55 + i * 0.72
    circle(s, M + 0.02, y + 0.08, 0.11, CH2)
    txt(s, M + 0.4, y, 5.3, 0.6, t, size=13, color=MUTED_DK, line=1.3)

txt(s, 7.35, 2.05, 5.3, 0.3, "ก้าวต่อไปที่คุ้มที่สุด", size=15, bold=True,
    color=CH3)
for i, (n, t) in enumerate([
        ("1", "วัดจอย USB มีสายเป็นพื้นอ้างอิง"),
        ("2", "ลด BTN_DEBOUNCE_MS แล้ววัดซ้ำ"),
        ("3", "วัดเสียง end-to-end ด้วยไมโครโฟน"),
        ("4", "วัดจอย BLE เชิงพาณิชย์ด้วยชุดวัดเดียวกัน")]):
    y = 2.55 + i * 0.72
    circle(s, 7.35, y + 0.02, 0.28, CH3)
    txt(s, 7.44, y + 0.06, 0.3, 0.24, n, size=12, bold=True, color=PAPER,
        font=MONO)
    txt(s, 7.8, y, 4.85, 0.6, t, size=13, color=MUTED_DK, line=1.3)

txt(s, M, 6.35, 11.8, 0.3,
    "ข้อมูลดิบทั้งหมดอยู่ใน runs/  ·  ระเบียบวิธีอยู่ใน EXPERIMENT.md",
    size=12, color=MUTED, font=MONO)

prs.save(OUT)
print("wrote", OUT, os.path.getsize(OUT), "bytes,", len(prs.slides.__iter__.__self__._sldIdLst), "slides")
