# -*- coding: utf-8 -*-
"""
Stage 5: fix Timeline slide - cap internship deliverables at end of
November (not January), split the PCB task into an in-scope "working
modular prototype" segment (through Nov) and an explicitly post-
internship "full single-board PCB" segment (Dec-Jan, visually lighter),
add an internship-end marker line, and annotate EQ scope/latency impact.
"""
from pptx import Presentation
from pptx.util import Emu, Pt
from pptx.dml.color import RGBColor
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.enum.shapes import MSO_SHAPE

SRC = "./_work4.pptx"
OUT = "./_work5.pptx"

NAVY = RGBColor(0x0E, 0x2A, 0x55)
BLUE = RGBColor(0x1B, 0x5F, 0xAF)
MUTED = RGBColor(0x6E, 0x7F, 0x99)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
INK = RGBColor(0x16, 0x23, 0x3A)
LIGHT_GREY = RGBColor(0xD8, 0xDE, 0xE8)
AMBER = RGBColor(0xC7, 0x7A, 0x0E)
FONT = "Leelawadee UI"

prs = Presentation(SRC)
sl = list(prs.slides)[27]


def find_shape(sl, shape_id):
    for sh in sl.shapes:
        if sh.shape_id == shape_id:
            return sh
    return None


# ---- 1) subtitle: make the Nov internship-end boundary explicit ----
sub = find_shape(sl, 537)
sub_p = sub.text_frame.paragraphs[0]
sub_runs = sub_p.runs
sub_runs[0].text = (
    "Work Plan and Timeline · เริ่ม 1 กรกฎาคม · ปัจจุบัน 30 สิงหาคม · "
    "ส่งมอบภายในฝึกงาน 30 พฤศจิกายน · แผนต่อยอดถึงมกราคม"
)
for extra_r in sub_runs[1:]:
    extra_r.text = ""
print("subtitle updated, cleared", len(sub_runs) - 1, "extra runs")

# ---- 2) split the PCB bar (id 589) into in-scope + post-internship ----
pcb_bar = find_shape(sl, 589)
NOV_END_X = Emu(9138600)   # boundary between พ.ย. and ธ.ค. columns = end of November
orig_left = pcb_bar.left
orig_width = pcb_bar.width
orig_top = pcb_bar.top
orig_height = pcb_bar.height

# shrink the original bar to just the in-scope (through Nov) portion
pcb_bar.width = Emu(int(NOV_END_X) - int(orig_left))
pcb_bar.fill.solid(); pcb_bar.fill.fore_color.rgb = NAVY
for p in pcb_bar.text_frame.paragraphs:
    for r in p.runs:
        r.text = ""
tf = pcb_bar.text_frame
tf.paragraphs[0].runs[0].text if tf.paragraphs[0].runs else None

# add label directly for the in-scope segment
inscope_label = sl.shapes.add_textbox(Emu(int(orig_left) + 40000), orig_top, pcb_bar.width, orig_height)
tf = inscope_label.text_frame
tf.margin_left = Emu(60000); tf.vertical_anchor = MSO_ANCHOR.MIDDLE
p = tf.paragraphs[0]
r = p.add_run(); r.text = "ต้นแบบพร้อมใช้งาน"
r.font.name = FONT; r.font.size = Pt(10.5); r.font.bold = True; r.font.color.rgb = WHITE

# post-internship segment: lighter, outlined, hatch-like (dashed border)
post_left = NOV_END_X
post_width = Emu(int(orig_left) + int(orig_width) - int(NOV_END_X))
post_bar = sl.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, post_left, orig_top, post_width, orig_height)
try:
    post_bar.adjustments[0] = 0.5
except Exception:
    pass
post_bar.fill.solid(); post_bar.fill.fore_color.rgb = LIGHT_GREY
post_bar.line.color.rgb = MUTED
post_bar.line.width = Pt(1)
from lxml import etree
ln = post_bar.line._get_or_add_ln()
dash = etree.SubElement(ln, '{http://schemas.openxmlformats.org/drawingml/2006/main}prstDash')
dash.set('val', 'dash')
post_bar.shadow.inherit = False
tf2 = post_bar.text_frame
tf2.margin_left = Emu(50000); tf2.vertical_anchor = MSO_ANCHOR.MIDDLE
p2 = tf2.paragraphs[0]
r2 = p2.add_run(); r2.text = "PCB รวมแผ่นเดียว (หลังฝึกงาน)"
r2.font.name = FONT; r2.font.size = Pt(9.5); r2.font.bold = True; r2.font.color.rgb = MUTED

print("PCB bar split into in-scope + post-internship segments")

# ---- 3) internship-end vertical marker line + label ----
marker = sl.shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(int(NOV_END_X) - 8000), Emu(1911240),
                              Emu(16000), Emu(4018000))
marker.fill.solid(); marker.fill.fore_color.rgb = AMBER
marker.line.fill.background()
marker.shadow.inherit = False

mk_label = sl.shapes.add_textbox(Emu(int(NOV_END_X) - 750000), Emu(1398960), Emu(1500000), Emu(218880))
tf = mk_label.text_frame
tf.word_wrap = False
p = tf.paragraphs[0]
p.alignment = PP_ALIGN.CENTER
r = p.add_run(); r.text = "สิ้นสุดฝึกงาน · 30 พ.ย."
r.font.name = FONT; r.font.size = Pt(10); r.font.bold = True; r.font.color.rgb = AMBER

print("internship-end marker added")

# ---- 4) EQ scope / latency-impact annotation ----
eq_note = sl.shapes.add_textbox(Emu(3200400), Emu(4980000), Emu(4200000), Emu(300000))
tf = eq_note.text_frame
tf.word_wrap = True
p = tf.paragraphs[0]
r = p.add_run()
r.text = "ขอบเขต EQ: ปรับ 3 ย่านความถี่หลัก (เบส/กลาง/แหลม) ~3 สัปดาห์ · คาดเพิ่มความหน่วง < 5 ms"
r.font.name = FONT; r.font.size = Pt(9.5); r.font.italic = True; r.font.color.rgb = MUTED

print("EQ scope note added")

prs.save(OUT)
print("saved", OUT)
