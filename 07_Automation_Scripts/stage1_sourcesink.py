# -*- coding: utf-8 -*-
"""
Stage 1: add a new "Source / Sink & Litejam relationship" clarity slide
right after System Overview (slide 8), to fix the exact confusion the
committee raised: audio comes from phone/computer via Bluetooth A2DP
(NOT from the guitar), and the guitar only receives LED control commands
via a separate Bluetooth channel, not audio.
"""
from pptx import Presentation
from pptx.util import Emu, Pt, Inches
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR

SRC = "./_base.pptx"
OUT = "./_work1.pptx"

NAVY = RGBColor(0x0E, 0x2A, 0x55)
BLUE = RGBColor(0x1B, 0x5F, 0xAF)
SKY = RGBColor(0x4E, 0x93, 0xDC)
AMBER = RGBColor(0xC7, 0x7A, 0x0E)
MUTED = RGBColor(0x6E, 0x7F, 0x99)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
INK = RGBColor(0x16, 0x23, 0x3A)
ICE = RGBColor(0xE4, 0xEE, 0xFA)
ICE_AMBER = RGBColor(0xFB, 0xEF, 0xDD)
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


def add_run(tf, text, size, bold=False, color=INK, align=PP_ALIGN.LEFT,
            first=True, line_spacing=1.2, italic=False):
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


def rrect(x, y, w, h, fill, line_color=None, radius=0.08):
    sh = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
    try:
        sh.adjustments[0] = radius
    except Exception:
        pass
    sh.fill.solid(); sh.fill.fore_color.rgb = fill
    if line_color:
        sh.line.color.rgb = line_color
        sh.line.width = Pt(1.25)
    else:
        sh.line.fill.background()
    sh.shadow.inherit = False
    return sh


def badge(x, y, w, h, text, fill, text_color=WHITE, size=11):
    sh = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, x, y, w, h)
    try:
        sh.adjustments[0] = 0.5
    except Exception:
        pass
    sh.fill.solid(); sh.fill.fore_color.rgb = fill; sh.line.fill.background()
    sh.shadow.inherit = False
    tf = sh.text_frame
    tf.margin_left = tf.margin_right = Emu(45720)
    tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = True
    r.font.color.rgb = text_color
    return sh


def arrow(x1, y1, x2, y2, color, dashed=False, width=2.25):
    conn = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, x1, y1, x2, y2)
    conn.line.color.rgb = color
    conn.line.width = Pt(width)
    line = conn.line._get_or_add_ln()
    from lxml import etree
    if dashed:
        dash = etree.SubElement(line, '{http://schemas.openxmlformats.org/drawingml/2006/main}prstDash')
        dash.set('val', 'dash')
    tail = etree.SubElement(line, '{http://schemas.openxmlformats.org/drawingml/2006/main}tailEnd')
    tail.set('type', 'triangle')
    tail.set('w', 'med')
    tail.set('len', 'med')
    return conn


# ---- header ----
kicker = textbox(Emu(685800), Emu(475488), Emu(10820095), Emu(658368))
add_run(kicker, "Source / Sink คืออะไร และเกี่ยวอะไรกับกีตาร์ Litejam", 26, bold=True, color=NAVY)
subtitle = textbox(Emu(685800), Emu(1130000), Emu(10820095), Emu(329184))
add_run(subtitle, "Signal Flow Clarification", 15, color=MUTED)

# ============= PANEL A: Audio path (left) =============
PA_X = Emu(685800)
PA_W = Emu(5227167)
PANEL_Y = Emu(1750000)
PANEL_H = Emu(3550000)

rrect(PA_X, PANEL_Y, PA_W, PANEL_H, ICE)
badge(Emu(int(PA_X) + 350000), Emu(int(PANEL_Y) + 220000), Emu(1450000), Emu(420000), "เสียง (Audio)", BLUE)

# Source box
SRC_W = Emu(1900000)
SRC_H = Emu(1050000)
SRC_X = Emu(int(PA_X) + 300000)
SRC_Y = Emu(int(PANEL_Y) + 900000)
src_box = rrect(SRC_X, SRC_Y, SRC_W, SRC_H, WHITE, line_color=BLUE)
tf = src_box.text_frame
tf.margin_left = tf.margin_right = Emu(120000)
tf.vertical_anchor = MSO_ANCHOR.MIDDLE
p = tf.paragraphs[0]
p.alignment = PP_ALIGN.CENTER
r = p.add_run(); r.text = "Source"; r.font.name = FONT; r.font.size = Pt(15); r.font.bold = True; r.font.color.rgb = BLUE
p2 = tf.add_paragraph(); p2.alignment = PP_ALIGN.CENTER
r2 = p2.add_run(); r2.text = "สมาร์ตโฟน / คอมพิวเตอร์"; r2.font.name = FONT; r2.font.size = Pt(11.5); r2.font.color.rgb = INK

# Sink box
SNK_X = Emu(int(PA_X) + int(PA_W) - 300000 - int(SRC_W))
SNK_Y = SRC_Y
snk_box = rrect(SNK_X, SNK_Y, SRC_W, SRC_H, NAVY)
tf = snk_box.text_frame
tf.margin_left = tf.margin_right = Emu(120000)
tf.vertical_anchor = MSO_ANCHOR.MIDDLE
p = tf.paragraphs[0]
p.alignment = PP_ALIGN.CENTER
r = p.add_run(); r.text = "Sink"; r.font.name = FONT; r.font.size = Pt(15); r.font.bold = True; r.font.color.rgb = WHITE
p2 = tf.add_paragraph(); p2.alignment = PP_ALIGN.CENTER
r2 = p2.add_run(); r2.text = "แอมป์ / ลำโพงตัวนี้"; r2.font.name = FONT; r2.font.size = Pt(11.5); r2.font.color.rgb = RGBColor(0xC7, 0xDB, 0xF2)

# arrow source -> sink
arrow(Emu(int(SRC_X) + int(SRC_W)), Emu(int(SRC_Y) + int(SRC_H) // 2),
      Emu(int(SNK_X)), Emu(int(SNK_Y) + int(SRC_H) // 2), BLUE)
alabel = textbox(Emu(int(SRC_X) + int(SRC_W) + 30000), Emu(int(SRC_Y) + int(SRC_H) // 2 - 260000),
                  Emu(int(SNK_X) - int(SRC_X) - int(SRC_W) - 60000), Emu(240000))
add_run(alabel, "Bluetooth A2DP", 11, bold=True, color=BLUE, align=PP_ALIGN.CENTER)

# explanatory line under boxes
exp1 = textbox(Emu(int(PA_X) + 300000), Emu(int(SRC_Y) + int(SRC_H) + 150000), Emu(int(PA_W) - 600000), Emu(900000))
add_run(exp1, "เสียงเพลงส่งตรงจากมือถือหรือคอมพิวเตอร์ ผ่านบลูทูธ A2DP เข้ามาที่แอมป์ตัวนี้โดยตรง "
              "ไม่ได้ผ่านกีตาร์เลยครับ", 13, color=INK, line_spacing=1.3)

# ============= PANEL B: Control path (right) =============
PB_X = Emu(6278727)
PB_W = Emu(5227167)

rrect(PB_X, PANEL_Y, PB_W, PANEL_H, ICE_AMBER)
badge(Emu(int(PB_X) + 350000), Emu(int(PANEL_Y) + 220000), Emu(1750000), Emu(420000), "การควบคุม (Control)", AMBER)

CTL_W = Emu(1900000)
CTL_H = Emu(1050000)
CTL_X = Emu(int(PB_X) + 300000)
CTL_Y = Emu(int(PANEL_Y) + 900000)
ctl_box = rrect(CTL_X, CTL_Y, CTL_W, CTL_H, WHITE, line_color=AMBER)
tf = ctl_box.text_frame
tf.margin_left = tf.margin_right = Emu(120000)
tf.vertical_anchor = MSO_ANCHOR.MIDDLE
p = tf.paragraphs[0]
p.alignment = PP_ALIGN.CENTER
r = p.add_run(); r.text = "แอมป์ (ESP32)"; r.font.name = FONT; r.font.size = Pt(15); r.font.bold = True; r.font.color.rgb = AMBER
p2 = tf.add_paragraph(); p2.alignment = PP_ALIGN.CENTER
r2 = p2.add_run(); r2.text = "ตัวส่งคำสั่ง"; r2.font.name = FONT; r2.font.size = Pt(11.5); r2.font.color.rgb = INK

GTR_X = Emu(int(PB_X) + int(PB_W) - 300000 - int(CTL_W))
GTR_Y = CTL_Y
gtr_box = rrect(GTR_X, GTR_Y, CTL_W, CTL_H, AMBER)
tf = gtr_box.text_frame
tf.margin_left = tf.margin_right = Emu(120000)
tf.vertical_anchor = MSO_ANCHOR.MIDDLE
p = tf.paragraphs[0]
p.alignment = PP_ALIGN.CENTER
r = p.add_run(); r.text = "กีตาร์ Litejam"; r.font.name = FONT; r.font.size = Pt(15); r.font.bold = True; r.font.color.rgb = WHITE
p2 = tf.add_paragraph(); p2.alignment = PP_ALIGN.CENTER
r2 = p2.add_run(); r2.text = "LED Fretboard"; r2.font.name = FONT; r2.font.size = Pt(11.5); r2.font.color.rgb = WHITE

arrow(Emu(int(CTL_X) + int(CTL_W)), Emu(int(CTL_Y) + int(CTL_H) // 2),
      Emu(int(GTR_X)), Emu(int(GTR_Y) + int(CTL_H) // 2), AMBER, dashed=True)
blabel = textbox(Emu(int(CTL_X) + int(CTL_W) - 80000), Emu(int(CTL_Y) - 340000),
                  Emu(int(GTR_X) - int(CTL_X) - int(CTL_W) + 160000), Emu(300000))
add_run(blabel, "คำสั่งควบคุมไฟ", 10.5, bold=True, color=AMBER, align=PP_ALIGN.CENTER)
add_run(blabel, "(ไม่ใช่เสียง)", 9.5, bold=False, color=AMBER, align=PP_ALIGN.CENTER, first=False)

exp2 = textbox(Emu(int(PB_X) + 300000), Emu(int(CTL_Y) + int(CTL_H) + 150000), Emu(int(PB_W) - 600000), Emu(900000))
add_run(exp2, "แอมป์ส่งคำสั่งผ่านบลูทูธไปควบคุมไฟ LED บนคอกีตาร์ Litejam ให้โชว์ตำแหน่งคอร์ด/สเกล "
              "เป็นคนละช่องทางกับเสียงเพลงเลยครับ", 13, color=INK, line_spacing=1.3)

# ---- bottom summary strip ----
sumbox = textbox(Emu(685800), Emu(int(PANEL_Y) + int(PANEL_H) + 150000), Emu(10820095), Emu(500000))
add_run(sumbox, "สรุป: แอมป์นี้ไม่ได้รับเสียงจากกีตาร์ — รับเสียงจากมือถือ/คอมพิวเตอร์โดยตรง "
                "ส่วนกีตาร์เป็นแค่อุปกรณ์ที่แอมป์ส่งคำสั่งไปควบคุมไฟ LED เท่านั้นครับ",
        13.5, bold=True, color=NAVY, align=PP_ALIGN.LEFT, italic=True)

# ---- move to position right after System Overview (index 8, 0-based) ----
xml_slides = prs.slides._sldIdLst
elems = list(xml_slides)
new_elem = elems[-1]
xml_slides.remove(new_elem)
xml_slides.insert(8, new_elem)

prs.save(OUT)
print("saved", OUT, "| total slides:", len(prs.slides._sldIdLst))
