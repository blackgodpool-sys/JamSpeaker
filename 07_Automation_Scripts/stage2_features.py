# -*- coding: utf-8 -*-
"""
Stage 2: add a Feature/Function table slide - hardware (box + speaker
inside + front TFT touchscreen) and audio functions (bass boost, band
gain, pitch, voice change) controllable from either the touchscreen or
the mobile app. Inserted right after the Source/Sink clarity slide.
"""
from pptx import Presentation
from pptx.util import Emu, Pt, Inches
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.enum.shapes import MSO_SHAPE

SRC = "./_work1.pptx"
OUT = "./_work2.pptx"

NAVY = RGBColor(0x0E, 0x2A, 0x55)
BLUE = RGBColor(0x1B, 0x5F, 0xAF)
MUTED = RGBColor(0x6E, 0x7F, 0x99)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
INK = RGBColor(0x16, 0x23, 0x3A)
ICE = RGBColor(0xE4, 0xEE, 0xFA)
ICE2 = RGBColor(0xF2, 0xF7, 0xFD)
GREEN = RGBColor(0x1E, 0x8E, 0x5A)
FONT = "Leelawadee UI"


def In(v):
    return Inches(v)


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


def add_run(tf, text, size, bold=False, color=INK, align=PP_ALIGN.LEFT, first=True):
    par = tf.paragraphs[0] if first else tf.add_paragraph()
    par.alignment = align
    r = par.add_run()
    r.text = text
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = color
    return r


# ---- header ----
kicker = textbox(Emu(685800), Emu(475488), Emu(10820095), Emu(658368))
add_run(kicker, "ฟังก์ชันของอุปกรณ์", 30, bold=True, color=NAVY)
subtitle = textbox(Emu(685800), Emu(1097280), Emu(10820095), Emu(329184))
add_run(subtitle, "Hardware & Feature Summary", 15, color=MUTED)

# ---- hardware summary strip ----
hw_card = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, Emu(685800), Emu(1650000), Emu(10820095), Emu(750000))
try:
    hw_card.adjustments[0] = 0.15
except Exception:
    pass
hw_card.fill.solid(); hw_card.fill.fore_color.rgb = ICE; hw_card.line.fill.background()
hw_card.shadow.inherit = False
hw_tf = hw_card.text_frame
hw_tf.margin_left = Emu(300000); hw_tf.margin_right = Emu(300000)
hw_tf.vertical_anchor = MSO_ANCHOR.MIDDLE
p = hw_tf.paragraphs[0]
r = p.add_run()
r.text = "ฮาร์ดแวร์: กล่องแอมป์ทรงตั้งโต๊ะ ซ่อนลำโพงไว้ด้านใน พร้อมจอ TFT Touchscreen ด้านหน้าสำหรับควบคุมโดยตรง"
r.font.name = FONT; r.font.size = Pt(14); r.font.bold = True; r.font.color.rgb = NAVY

# ---- feature table ----
TABLE_TOP = Emu(2600000)
TABLE_W = Emu(10820095)
TABLE_H = Emu(3200000)
rows, cols = 5, 3
gtable = sl.shapes.add_table(rows, cols, Emu(685800), TABLE_TOP, TABLE_W, TABLE_H)
table = gtable.table

col_widths = [Emu(4900000), Emu(2960047), Emu(2960048)]
for i, w in enumerate(col_widths):
    table.columns[i].width = w

headers = ["ฟังก์ชันปรับแต่งเสียง", "ควบคุมที่ตัวเครื่อง (TFT)", "ควบคุมผ่านแอปมือถือ"]
data = [
    ("Bass Boost", "เพิ่มเสียงทุ้ม", "✓", "✓"),
    ("Band Gain (EQ)", "เพิ่ม/ลดเกนเฉพาะย่านความถี่", "✓", "✓"),
    ("Pitch Shift", "ปรับระดับเสียงสูง-ต่ำ", "✓", "✓"),
    ("Voice / Tone Change", "เปลี่ยนโทนเสียง", "✓", "✓"),
]

for c, htext in enumerate(headers):
    cell = table.cell(0, c)
    cell.fill.solid(); cell.fill.fore_color.rgb = NAVY
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf = cell.text_frame
    tf.margin_left = Emu(150000); tf.margin_top = tf.margin_bottom = Emu(80000)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER
    r = p.add_run()
    r.text = htext
    r.font.name = FONT; r.font.size = Pt(13); r.font.bold = True; r.font.color.rgb = WHITE

for ri, (title, desc, tft, app) in enumerate(data, start=1):
    row_fill = ICE2 if ri % 2 == 0 else WHITE
    # col 0: function name + short desc
    cell0 = table.cell(ri, 0)
    cell0.fill.solid(); cell0.fill.fore_color.rgb = row_fill
    cell0.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf0 = cell0.text_frame
    tf0.margin_left = Emu(150000); tf0.margin_top = tf0.margin_bottom = Emu(60000)
    p0 = tf0.paragraphs[0]
    r0 = p0.add_run(); r0.text = title
    r0.font.name = FONT; r0.font.size = Pt(13); r0.font.bold = True; r0.font.color.rgb = NAVY
    p1 = tf0.add_paragraph()
    r1 = p1.add_run(); r1.text = desc
    r1.font.name = FONT; r1.font.size = Pt(11); r1.font.color.rgb = MUTED

    for ci, val in ((1, tft), (2, app)):
        cell = table.cell(ri, ci)
        cell.fill.solid(); cell.fill.fore_color.rgb = row_fill
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = cell.text_frame
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run(); r.text = val
        r.font.name = FONT; r.font.size = Pt(16); r.font.bold = True; r.font.color.rgb = GREEN

# remove default table style banding/border noise by setting first row/col off
tbl_el = gtable._element.graphic.graphicData.tbl
tblPr = tbl_el.find('{http://schemas.openxmlformats.org/drawingml/2006/main}tblPr')
if tblPr is not None:
    tblPr.set('firstRow', '0')
    tblPr.set('bandRow', '0')

# ---- footer note ----
note = textbox(Emu(685800), Emu(6000000), Emu(10820095), Emu(500000))
add_run(note, "ทุกฟังก์ชันปรับได้ทั้งสองทาง — จะกดที่ตัวเครื่องหรือปรับผ่านแอปก็ได้ผลลัพธ์เดียวกัน",
        13, color=MUTED)

# ---- move to position right after Source/Sink slide (now index 8) ----
xml_slides = prs.slides._sldIdLst
elems = list(xml_slides)
new_elem = elems[-1]
xml_slides.remove(new_elem)
xml_slides.insert(9, new_elem)

prs.save(OUT)
print("saved", OUT, "| total slides:", len(prs.slides._sldIdLst))
