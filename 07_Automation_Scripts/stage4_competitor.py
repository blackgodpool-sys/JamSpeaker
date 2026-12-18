# -*- coding: utf-8 -*-
"""
Stage 4: add a competitor/market-landscape slide comparing existing
product categories against this prototype, to answer "why not just buy
one off the shelf" and show the gap this project fills.
"""
from pptx import Presentation
from pptx.util import Emu, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

SRC = "./_work3.pptx"
OUT = "./_work4.pptx"

NAVY = RGBColor(0x0E, 0x2A, 0x55)
BLUE = RGBColor(0x1B, 0x5F, 0xAF)
MUTED = RGBColor(0x6E, 0x7F, 0x99)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
INK = RGBColor(0x16, 0x23, 0x3A)
ICE2 = RGBColor(0xF2, 0xF7, 0xFD)
GREEN = RGBColor(0x1E, 0x8E, 0x5A)
RED = RGBColor(0xB0, 0x3A, 0x2E)
FONT = "Leelawadee UI"

from pptx.enum.shapes import MSO_SHAPE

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


def add_run(tf, text, size, bold=False, color=INK, align=PP_ALIGN.LEFT, first=True, italic=False):
    par = tf.paragraphs[0] if first else tf.add_paragraph()
    par.alignment = align
    r = par.add_run()
    r.text = text
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.italic = italic
    r.font.color.rgb = color
    return r


kicker = textbox(Emu(685800), Emu(475488), Emu(10820095), Emu(658368))
add_run(kicker, "เปรียบเทียบกับตลาด", 30, bold=True, color=NAVY)
subtitle = textbox(Emu(685800), Emu(1097280), Emu(10820095), Emu(329184))
add_run(subtitle, "Competitor / Market Landscape", 15, color=MUTED)

TABLE_TOP = Emu(1700000)
TABLE_W = Emu(10820095)
TABLE_H = Emu(3500000)
rows, cols = 5, 4
gtable = sl.shapes.add_table(rows, cols, Emu(685800), TABLE_TOP, TABLE_W, TABLE_H)
table = gtable.table
col_widths = [Emu(2800000), Emu(2300000), Emu(2300000), Emu(3420095)]
for i, w in enumerate(col_widths):
    table.columns[i].width = w

headers = ["กลุ่มผลิตภัณฑ์", "ควบคุมผ่านแอป", "ปรับ EQ ละเอียดได้", "ข้อจำกัด"]
data = [
    ("แอมป์ฝึกซ้อมพื้นฐาน", "ทั่วไปในตลาด", "✗", "✗", "มีแค่ปุ่มเสียง/ทุ้มแหลมพื้นฐาน ไม่มี Bluetooth ปรับแต่งอะไรเพิ่มไม่ได้เลย"),
    ("ลำโพงบลูทูธทั่วไป", "รวมถึงรุ่นที่บริษัทขายอยู่แล้ว", "บางรุ่น (จำกัด)", "✗", "เป็นระบบปิด ปรับได้แค่ preset ที่มีมาให้ ต่อยอด/เชื่อมกับอุปกรณ์อื่นไม่ได้"),
    ("แอมป์ Smart หลายเอฟเฟกต์ระดับสูง", "เช่นกลุ่ม Modeling Amp ราคาสูง", "✓", "✓", "ราคาสูงกว่ามาก และไม่เชื่อมกับ ecosystem ของ Litejam"),
    ("ต้นแบบของโครงงานนี้", "", "✓", "✓", "ปรับ EQ ได้ทั้งที่ตัวเครื่องและแอป เชื่อมควบคุมไฟ LED กีตาร์ Litejam ได้ ต้นทุนต่ำกว่า"),
]

for c, htext in enumerate(headers):
    cell = table.cell(0, c)
    cell.fill.solid(); cell.fill.fore_color.rgb = NAVY
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf = cell.text_frame
    tf.margin_left = Emu(150000); tf.margin_top = tf.margin_bottom = Emu(80000)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.LEFT if c in (0, 3) else PP_ALIGN.CENTER
    r = p.add_run()
    r.text = htext
    r.font.name = FONT; r.font.size = Pt(12.5); r.font.bold = True; r.font.color.rgb = WHITE

for ri, (name, sub, app, eq, limit) in enumerate(data, start=1):
    is_us = (ri == len(data))
    row_fill = RGBColor(0xE4, 0xEE, 0xFA) if is_us else (ICE2 if ri % 2 == 0 else WHITE)

    cell0 = table.cell(ri, 0)
    cell0.fill.solid(); cell0.fill.fore_color.rgb = row_fill
    cell0.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf0 = cell0.text_frame
    tf0.margin_left = Emu(150000); tf0.margin_top = tf0.margin_bottom = Emu(60000)
    p0 = tf0.paragraphs[0]
    r0 = p0.add_run(); r0.text = name
    r0.font.name = FONT; r0.font.size = Pt(13); r0.font.bold = True
    r0.font.color.rgb = BLUE if is_us else NAVY
    if sub:
        p1 = tf0.add_paragraph()
        r1 = p1.add_run(); r1.text = sub
        r1.font.name = FONT; r1.font.size = Pt(10); r1.font.color.rgb = MUTED

    for ci, val in ((1, app), (2, eq)):
        cell = table.cell(ri, ci)
        cell.fill.solid(); cell.fill.fore_color.rgb = row_fill
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        tf = cell.text_frame
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run(); r.text = val
        r.font.name = FONT
        r.font.size = Pt(15 if val in ("✓", "✗") else 11)
        r.font.bold = val in ("✓", "✗")
        r.font.color.rgb = (GREEN if val == "✓" else RED if val == "✗" else MUTED)

    cell3 = table.cell(ri, 3)
    cell3.fill.solid(); cell3.fill.fore_color.rgb = row_fill
    cell3.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf3 = cell3.text_frame
    tf3.margin_left = Emu(120000); tf3.margin_top = tf3.margin_bottom = Emu(60000)
    p3 = tf3.paragraphs[0]
    r3 = p3.add_run(); r3.text = limit
    r3.font.name = FONT; r3.font.size = Pt(10.5); r3.font.color.rgb = INK

tbl_el = gtable._element.graphic.graphicData.tbl
tblPr = tbl_el.find('{http://schemas.openxmlformats.org/drawingml/2006/main}tblPr')
if tblPr is not None:
    tblPr.set('firstRow', '0')
    tblPr.set('bandRow', '0')

note = textbox(Emu(685800), Emu(5350000), Emu(10820095), Emu(700000))
add_run(note, "ช่องว่างที่โครงงานนี้เข้าไปเติม: ตลาดมีทางเลือกแค่ 'ปรับได้แต่แพงและไม่ผูกกับ Litejam' "
              "หรือ 'ราคาถูกแต่ปรับอะไรไม่ได้เลย' — ไม่มีตัวเลือกตรงกลางที่ทั้งปรับแต่งได้และเชื่อมกับระบบของแบรนด์เอง",
        13, bold=True, color=NAVY)
note2 = textbox(Emu(685800), Emu(5950000), Emu(10820095), Emu(400000))
add_run(note2, "* เป็นการจัดกลุ่มตามหมวดตลาดทั่วไป ควรตรวจสอบสเปกของรุ่นที่จะอ้างอิงจริงให้ครบก่อนใส่ในเล่มรายงาน",
        10.5, color=MUTED, italic=True)

xml_slides = prs.slides._sldIdLst
elems = list(xml_slides)
new_elem = elems[-1]
xml_slides.remove(new_elem)
xml_slides.insert(11, new_elem)

prs.save(OUT)
print("saved", OUT, "| total slides:", len(prs.slides._sldIdLst))
