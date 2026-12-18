# -*- coding: utf-8 -*-
"""
Stage 3: add a Latency Benchmark slide - explicit numeric targets split
by use case (general listening vs live monitoring), with an honest
comparison against what was actually measured.
"""
from pptx import Presentation
from pptx.util import Emu, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.enum.shapes import MSO_SHAPE

SRC = "./_work2.pptx"
OUT = "./_work3.pptx"

NAVY = RGBColor(0x0E, 0x2A, 0x55)
BLUE = RGBColor(0x1B, 0x5F, 0xAF)
MUTED = RGBColor(0x6E, 0x7F, 0x99)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
INK = RGBColor(0x16, 0x23, 0x3A)
ICE = RGBColor(0xE4, 0xEE, 0xFA)
GREEN = RGBColor(0x1E, 0x8E, 0x5A)
AMBER = RGBColor(0xC7, 0x7A, 0x0E)
ICE_AMBER = RGBColor(0xFB, 0xEF, 0xDD)
FONT = "Leelawadee UI"

prs = Presentation(SRC)
blank = prs.slide_layouts[6]
sl = prs.slides.add_slide(blank)

bg = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, prs.slide_width, prs.slide_height)
bg.fill.solid(); bg.fill.fore_color.rgb = WHITE; bg.line.fill.background()
bg.shadow.inherit = False


def textbox(x, y, w, h):
    box = sl.shapes.add_textbox(x, y, w, h)
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    return tf


def add_run(tf, text, size, bold=False, color=INK, align=PP_ALIGN.LEFT, first=True, italic=False, line_spacing=1.2):
    par = tf.paragraphs[0] if first else tf.add_paragraph()
    par.alignment = align
    par.line_spacing = line_spacing
    r = par.add_run()
    r.text = text
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    r.font.color.rgb = color
    return r


kicker = textbox(Emu(685800), Emu(475488), Emu(10820095), Emu(658368))
add_run(kicker, "เกณฑ์ความหน่วงเป้าหมาย", 30, bold=True, color=NAVY)
subtitle = textbox(Emu(685800), Emu(1097280), Emu(10820095), Emu(329184))
add_run(subtitle, "Latency Benchmark by Use Case", 15, color=MUTED)


def usecase_card(x, w, fill, badge_color, badge_text, title, target, note, ring_text, ring_color):
    y = Emu(1750000)
    h = Emu(2500000)
    card = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
    try:
        card.adjustments[0] = 0.08
    except Exception:
        pass
    card.fill.solid(); card.fill.fore_color.rgb = fill; card.line.fill.background()
    card.shadow.inherit = False

    badge = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Emu(int(x) + 300000), Emu(int(y) + 250000),
                                 Emu(2400000), Emu(420000))
    try:
        badge.adjustments[0] = 0.5
    except Exception:
        pass
    badge.fill.solid(); badge.fill.fore_color.rgb = badge_color; badge.line.fill.background()
    badge.shadow.inherit = False
    btf = badge.text_frame
    btf.margin_left = btf.margin_right = Emu(60000)
    btf.vertical_anchor = MSO_ANCHOR.MIDDLE
    bp = btf.paragraphs[0]; bp.alignment = PP_ALIGN.CENTER
    br = bp.add_run(); br.text = badge_text
    br.font.name = FONT; br.font.size = Pt(12); br.font.bold = True; br.font.color.rgb = WHITE

    ttl = textbox(Emu(int(x) + 300000), Emu(int(y) + 800000), Emu(int(w) - 600000), Emu(400000))
    add_run(ttl, title, 16, bold=True, color=NAVY)

    tgt = textbox(Emu(int(x) + 300000), Emu(int(y) + 1220000), Emu(int(w) - 600000), Emu(600000))
    add_run(tgt, target, 26, bold=True, color=ring_color)

    nt = textbox(Emu(int(x) + 300000), Emu(int(y) + 1850000), Emu(int(w) - 600000), Emu(550000))
    add_run(nt, note, 11.5, color=MUTED, line_spacing=1.25)


usecase_card(Emu(685800), Emu(5227167), ICE, BLUE, "ฟังเพลงทั่วไป · General Listening",
             "เกณฑ์ที่ยอมรับได้", "≤ 100 ms",
             "ค่าอ้างอิงทั่วไปในอุตสาหกรรมเสียง/วิดีโอ สำหรับความหน่วงที่หูมนุษย์เริ่มสังเกตได้ชัดขณะฟังเพลงทั่วไป",
             None, BLUE)

usecase_card(Emu(6278727), Emu(5227167), ICE_AMBER, AMBER, "เล่นดนตรีสด/มอนิเตอร์ · Live Monitoring",
             "เกณฑ์ที่ยอมรับได้", "≤ 20–30 ms",
             "เข้มงวดกว่ามาก เพราะนักดนตรีต้องได้ยินเสียงตัวเองพร้อมมือที่เล่น ความหน่วงเกินนี้จะรบกวนจังหวะการเล่น",
             None, AMBER)

# ---- what we actually measured vs the general-listening target ----
result_card = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Emu(685800), Emu(4450000), Emu(10820095), Emu(1150000))
try:
    result_card.adjustments[0] = 0.1
except Exception:
    pass
result_card.fill.solid(); result_card.fill.fore_color.rgb = NAVY; result_card.line.fill.background()
result_card.shadow.inherit = False
rtf = result_card.text_frame
rtf.margin_left = Emu(350000); rtf.margin_right = Emu(350000)
rtf.margin_top = rtf.margin_bottom = Emu(150000)
rtf.vertical_anchor = MSO_ANCHOR.MIDDLE
p = rtf.paragraphs[0]
r = p.add_run(); r.text = "ระบบนี้ออกแบบมาสำหรับ \"ฟังเพลงทั่วไป\" ไม่ใช่ monitoring เล่นดนตรีสด"
r.font.name = FONT; r.font.size = Pt(14); r.font.bold = True; r.font.color.rgb = WHITE
p2 = rtf.add_paragraph()
r2 = p2.add_run()
r2.text = ("ผลวัดจริง: 53.9 ms ตอนเริ่มเล่น (ผ่านเกณฑ์) แต่ 145.1 ms ระหว่างเล่นต่อเนื่อง (เกินเกณฑ์ 100 ms) "
           "— เป็นจุดที่ต้องปรับปรุงต่อ โดยลดขนาดบัฟเฟอร์เสียงลง")
r2.font.name = FONT; r2.font.size = Pt(12.5); r2.font.color.rgb = RGBColor(0xC7, 0xDB, 0xF2)

# ---- footer citation note ----
note = textbox(Emu(685800), Emu(5750000), Emu(10820095), Emu(400000))
add_run(note, "* ตัวเลขเกณฑ์เป็นค่าที่ใช้อ้างอิงทั่วไปในงานด้านเสียง ควรระบุแหล่งอ้างอิงที่ตรวจสอบได้ในเล่มรายงานฉบับเต็ม",
        10.5, color=MUTED, italic=True)

xml_slides = prs.slides._sldIdLst
elems = list(xml_slides)
new_elem = elems[-1]
xml_slides.remove(new_elem)
xml_slides.insert(10, new_elem)

prs.save(OUT)
print("saved", OUT, "| total slides:", len(prs.slides._sldIdLst))
