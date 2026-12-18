# -*- coding: utf-8 -*-
"""Build the v5 progress deck from scratch.

Only the storytelling order is borrowed from the mentor's example — why the
work is being done, what is being done now, what the result is. Every slide
here is drawn in this deck's own design system: a soft blue-white canvas,
deep desaturated navy ink, one calm blue accent, and type sized to be read
from the back of a room.
"""
import io
import json
import os

from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.ns import qn
from pptx.oxml import parse_xml

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "v5b_deck.pptx")

# ----------------------------------------------------------------- palette
CANVAS = RGBColor(0xF7, 0xF9, 0xFC)
INK = RGBColor(0x17, 0x30, 0x4D)
BODY = RGBColor(0x38, 0x50, 0x6B)
MUTED = RGBColor(0x7E, 0x91, 0xA8)
PRI = RGBColor(0x2F, 0x6F, 0xB3)
PRI_S = RGBColor(0xDE, 0xEA, 0xF7)
TEAL = RGBColor(0x2E, 0x9E, 0x8F)
TEAL_S = RGBColor(0xD9, 0xEF, 0xEB)
WARM = RGBColor(0xD9, 0x8E, 0x3A)
WARM_S = RGBColor(0xFA, 0xEE, 0xDD)
LINE = RGBColor(0xD7, 0xE0, 0xEC)
RED = RGBColor(0xC2, 0x45, 0x3D)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
DEEP = RGBColor(0x14, 0x2E, 0x4E)

FONT = "IBM Plex Sans Thai"

# cover / closing palette — deeper than the body slides so the photo can bleed
COVER_BG = RGBColor(0x0A, 0x1B, 0x33)
ACCENT = RGBColor(0x45, 0xC7, 0xC0)
COVER_DIM = RGBColor(0x7F, 0xA6, 0xD0)
COVER_SOFT = RGBColor(0x9F, 0xC6, 0xEC)

# ------------------------------------------------------------------- grid
SW, SH = 13.333, 7.5
MX = 0.80                      # side margin
CW = SW - 2 * MX               # content width  = 11.733
TITLE_Y = 0.62
RULE_Y = 1.32
BODY_Y = 1.72
BODY_B = 6.62                  # bottom of the content band
FOOT_Y = 6.80


# --------------------------------------------------------------- utilities
def no_shadow(shape):
    spPr = shape._element.spPr
    for tag in ("a:effectLst", "a:effectRef"):
        for node in spPr.findall(qn(tag)):
            spPr.remove(node)
    spPr.append(parse_xml('<a:effectLst xmlns:a="http://schemas.openxmlformats.org/'
                          'drawingml/2006/main"/>'))


def rect(sl, x, y, w, h, fill=None, line=None, radius=None, lw=1.0):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    sh = sl.shapes.add_shape(shape_type, Inches(x), Inches(y), Inches(w), Inches(h))
    if radius:
        sh.adjustments[0] = min(0.5, radius / min(w, h))
    if fill is None:
        sh.fill.background()
    else:
        sh.fill.solid()
        sh.fill.fore_color.rgb = fill
    if line is None:
        sh.line.fill.background()
    else:
        sh.line.color.rgb = line
        sh.line.width = Pt(lw)
    no_shadow(sh)
    sh.text_frame.word_wrap = True
    return sh


def oval(sl, x, y, d, fill):
    sh = sl.shapes.add_shape(MSO_SHAPE.OVAL, Inches(x), Inches(y), Inches(d), Inches(d))
    sh.fill.solid(); sh.fill.fore_color.rgb = fill
    sh.line.fill.background()
    no_shadow(sh)
    return sh


def _style(run, size, bold, color, italic=False, spacing=None):
    run.font.name = FONT
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    rPr.set("lang", "th-TH")
    for tag in ("a:latin", "a:ea", "a:cs"):
        el = rPr.find(qn(tag))
        if el is None:
            el = parse_xml('<%s xmlns:a="http://schemas.openxmlformats.org/'
                           'drawingml/2006/main" typeface="%s"/>' % (tag.replace("a:", "a:"), FONT))
            rPr.append(el)
        el.set("typeface", FONT)
    if spacing:
        rPr.set("spc", str(int(spacing * 100)))


def text(sl, x, y, w, h, content, size=14.5, bold=False, color=BODY,
         align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, italic=False,
         spacing=None, line_spacing=1.28, space_after=0, shape=None):
    """content: a string, a list of paragraphs, or a list of run-tuples."""
    sh = shape
    if sh is None:
        sh = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = sh.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = 0
    tf.margin_top = tf.margin_bottom = 0

    paras = content if isinstance(content, list) else [content]
    for i, item in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        p.line_spacing = line_spacing
        p.space_after = Pt(space_after)
        pieces = item if isinstance(item, list) else [(item, bold, color, size)]
        for piece in pieces:
            t = piece[0]
            b = piece[1] if len(piece) > 1 else bold
            c = piece[2] if len(piece) > 2 else color
            s = piece[3] if len(piece) > 3 else size
            r = p.add_run()
            r.text = t
            _style(r, s, b, c, italic, spacing)
    return sh


def bullets(sl, x, y, w, h, items, size=14, color=BODY, dot=PRI, gap=0.50):
    for i, item in enumerate(items):
        yy = y + i * gap
        oval(sl, x, yy + 0.085, 0.085, dot)
        text(sl, x + 0.26, yy - 0.02, w - 0.26, gap, item, size=size, color=color)


# ------------------------------------------------------------ slide chrome
def new_slide(prs):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    bg = rect(sl, 0, 0, SW, SH, fill=CANVAS)
    bg._element.getparent().remove(bg._element)
    sl.shapes._spTree.insert(2, bg._element)
    return sl


def header(sl, title, eyebrow=None, accent=PRI):
    pic(sl, "logo_out/logo_mark.png", SW - MX - 0.36, 0.46, w=0.36)
    if eyebrow:
        text(sl, MX, 0.38, CW, 0.28, eyebrow.upper(), size=11.5, bold=True,
             color=accent, spacing=1.6)
    text(sl, MX, TITLE_Y, CW, 0.62, title, size=29, bold=True, color=INK)
    rect(sl, MX, RULE_Y, 0.62, 0.055, fill=accent, radius=0.028)


def footnote(sl, note, color=MUTED):
    text(sl, MX, FOOT_Y, CW - 0.9, 0.42, note, size=12, color=color, italic=True)


def page_no(sl, n, total):
    text(sl, SW - MX - 1.0, FOOT_Y, 1.0, 0.32, "%02d / %02d" % (n, total),
         size=11, color=MUTED, align=PP_ALIGN.RIGHT)


def pic(sl, name, x, y, w=None, h=None):
    kw = {}
    if w:
        kw["width"] = Inches(w)
    if h:
        kw["height"] = Inches(h)
    return sl.shapes.add_picture(os.path.join(HERE, name), Inches(x), Inches(y), **kw)


# ============================================================ slide builders
def pill(sl, x, y, w, label, color=ACCENT, size=11.5, h=0.34):
    rect(sl, x, y, w, h, fill=None, line=color, radius=h / 2, lw=1.0)
    text(sl, x, y, w, h, label, size=size, bold=True, color=color,
         align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    return x + w


def cover(prs):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    rect(sl, 0, 0, SW, SH, fill=COVER_BG)
    # a soft pool of light so the white enclosure lifts off the navy
    for d, col in ((6.6, RGBColor(0x11, 0x24, 0x40)), (5.0, RGBColor(0x15, 0x2C, 0x4C))):
        oval(sl, 9.95 - d / 2, 4.55 - d / 2, d, col)
    pic(sl, "rnd_hero_front.png", 6.05, 2.62, w=7.05)
    rect(sl, 0, 0, 0.14, SH, fill=ACCENT)

    pic(sl, "logo_out/logo_mark_dark.png", 1.05, 0.60, w=0.52)
    text(sl, 1.72, 0.68, 6.0, 0.28, "BNK MUSICMALL   ×   LITEJAM",
         size=11.5, bold=True, color=ACCENT, spacing=2.2)
    text(sl, 1.72, 0.96, 6.0, 0.30, "รายงานฉบับสมบูรณ์ · วิชา INC 473 โครงงานแบบบูรณาการ 2",
         size=13, color=COVER_DIM)

    text(sl, 1.05, 1.92, 5.60, 1.90,
         ["ลำโพงบลูทูธ", "อัจฉริยะ"],
         size=44, bold=True, color=WHITE, line_spacing=1.12)
    rect(sl, 1.05, 3.92, 1.30, 0.045, fill=ACCENT)
    text(sl, 1.05, 4.18, 5.60, 0.40, "Smart Bluetooth Speaker for Litejam",
         size=17, color=COVER_SOFT)

    x = 1.05
    for label, w in (("ESP32", 0.95), ("A2DP Sink", 1.34), ("EQ 7 ย่าน", 1.22),
                     ("คาราโอเกะ", 1.30)):
        x = pill(sl, x, 4.86, w, label) + 0.16

    rect(sl, 1.05, 5.78, 0.035, 0.92, fill=ACCENT)
    text(sl, 1.30, 5.78, 5.2, 0.34,
         [[("ผู้จัดทำ   ", False, COVER_DIM, 12.5),
           ("นาย ธนชาติ ขวกเขียว  ·  66070501420", True, WHITE, 14.5)]])
    text(sl, 1.30, 6.18, 5.2, 0.34,
         [[("ที่ปรึกษา   ", False, COVER_DIM, 12.5),
           ("ผศ.ดร.สันติ นุราช", True, WHITE, 14.5)]])
    text(sl, 1.30, 6.58, 5.2, 0.30, "16 ธันวาคม 2026", size=12, color=COVER_DIM)
    return sl


def agenda(prs):
    sl = new_slide(prs)
    header(sl, "สิ่งที่จะเล่าวันนี้", "agenda")
    items = [
        ("01", "ทำไมต้องทำ", "Litejam มีกีตาร์ไฟ LED และแอปอยู่แล้ว\nแต่ยังไม่มีเครื่องเสียงเป็นของตัวเอง", PRI, PRI_S),
        ("02", "ตอนนี้ทำอะไรอยู่", "ต้นแบบรับเพลงผ่านบลูทูธ ปรับเสียง 7 ย่าน\nและตัดเสียงร้องเพื่อร้องคาราโอเกะได้แล้ว", TEAL, TEAL_S),
        ("03", "ผลลัพธ์เป็นอย่างไร", "วัดผลเป็นตัวเลขทุกข้อ\nรวมถึงไฟคอกีตาร์ Litejam ที่เต้นตามเพลงแล้ว", WARM, WARM_S),
    ]
    w, gap = 3.64, 0.42
    for i, (num, title, desc, accent, tint) in enumerate(items):
        x = MX + i * (w + gap)
        rect(sl, x, BODY_Y + 0.10, w, 3.95, fill=WHITE, line=LINE, radius=0.16)
        rect(sl, x, BODY_Y + 0.10, w, 0.10, fill=accent, radius=0.05)
        rect(sl, x + 0.42, BODY_Y + 0.62, 0.92, 0.92, fill=tint, radius=0.18)
        text(sl, x + 0.42, BODY_Y + 0.62, 0.92, 0.92, num, size=26, bold=True,
             color=accent, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        text(sl, x + 0.42, BODY_Y + 1.82, w - 0.84, 0.44, title, size=19, bold=True, color=INK)
        text(sl, x + 0.42, BODY_Y + 2.38, w - 0.84, 1.4, desc.replace("\n", " "),
             size=14, color=BODY, line_spacing=1.36)
    footnote(sl, "เนื้อหาเทคนิคเชิงลึกอยู่ในหน้า Backup ท้ายสไลด์ สำหรับตอบคำถาม")
    return sl


def why(prs):
    sl = new_slide(prs)
    header(sl, "ทำไมต้องทำโครงการนี้", "why")
    w = (CW - 0.42) / 2
    rect(sl, MX, BODY_Y, w, 3.30, fill=WHITE, line=LINE, radius=0.16)
    rect(sl, MX, BODY_Y, 0.10, 3.30, fill=WARM, radius=0.05)
    text(sl, MX + 0.46, BODY_Y + 0.34, w - 0.9, 0.4, "ปัญหาที่เจอตอนนี้",
         size=18, bold=True, color=INK)
    bullets(sl, MX + 0.46, BODY_Y + 0.98, w - 0.9, 2.2, [
        "ผู้เล่นกีตาร์ Litejam ต้องไปหาลำโพงบลูทูธยี่ห้ออื่นมาต่อเอง",
        "ไฟบนคอกีตาร์กับเสียงเพลงไม่ได้อยู่ในระบบเดียวกัน",
        "แบรนด์ยังไม่มีสินค้าเครื่องเสียงที่ขายคู่กับกีตาร์ได้",
    ], dot=WARM, gap=0.72)

    x2 = MX + w + 0.42
    rect(sl, x2, BODY_Y, w, 3.30, fill=WHITE, line=LINE, radius=0.16)
    rect(sl, x2, BODY_Y, 0.10, 3.30, fill=TEAL, radius=0.05)
    text(sl, x2 + 0.46, BODY_Y + 0.34, w - 0.9, 0.4, "สิ่งที่โครงการนี้ทำ",
         size=18, bold=True, color=INK)
    bullets(sl, x2 + 0.46, BODY_Y + 0.98, w - 0.9, 2.2, [
        "ทำลำโพงบลูทูธของแบรนด์เอง รับเพลงจากมือถือโดยตรง",
        "ปรับโทนเสียงและตัดเสียงร้องได้ที่ตัวเครื่อง",
        "สั่งไฟบนคอกีตาร์ให้เต้นตามเพลง",
    ], dot=TEAL, gap=0.72)

    rect(sl, MX, 5.42, CW, 1.00, fill=DEEP, radius=0.16)
    text(sl, MX + 0.55, 5.42, CW - 1.1, 1.00,
         "ปลายทางคือระบบเดียวกัน — กีตาร์ แอป และลำโพง ของ Litejam ทำงานร่วมกันได้",
         size=17, bold=True, color=WHITE, anchor=MSO_ANCHOR.MIDDLE)
    return sl


def goal(prs):
    """Three goals, one picture each (14 Dec: icons instead of paragraphs)."""
    sl = new_slide(prs)
    header(sl, "เป้าหมายโครงการ", "goal")
    text(sl, MX, BODY_Y - 0.06, CW, 0.5,
         "ลำโพงบลูทูธของ Litejam ที่ทำได้ 3 อย่างในเครื่องเดียว",
         size=20, bold=True, color=INK)

    cards = [
        ("รับเพลง", "Bluetooth Speaker", "เปิดเพลงจากมือถือ\nคุมด้วยจอสัมผัส",
         "v5b_icon_receive.png", PRI, PRI_S),
        ("แต่งเสียง", "Sound Processing", "EQ 7 ย่าน\nตัดเสียงร้องคาราโอเกะ",
         "v5b_icon_sound.png", TEAL, TEAL_S),
        ("สั่งไฟ", "Litejam Sync", "ไฟคอกีตาร์\nเต้นตามจังหวะเพลง",
         "v5b_icon_lights.png", WARM, WARM_S),
    ]
    w, gap = 3.64, 0.42
    top = BODY_Y + 0.66
    ch = 4.06
    for i, (th, en, desc, icon, accent, tint) in enumerate(cards):
        x = MX + i * (w + gap)
        rect(sl, x, top, w, ch, fill=WHITE, line=LINE, radius=0.16)
        rect(sl, x + 0.30, top + 0.30, w - 0.60, 1.74, fill=tint, radius=0.14)
        shape = pic(sl, icon, x, top + 0.40, h=1.54)
        shape.left = Inches(x + (w - shape.width / 914400.0) / 2)
        text(sl, x + 0.30, top + 2.22, w - 0.60, 0.46, th, size=21, bold=True,
             color=accent, align=PP_ALIGN.CENTER)
        text(sl, x + 0.30, top + 2.70, w - 0.60, 0.30, en, size=11.5, bold=True,
             color=MUTED, align=PP_ALIGN.CENTER, spacing=1.1)
        text(sl, x + 0.30, top + 3.08, w - 0.60, 0.80, desc.split(chr(10)), size=14.5, color=BODY,
             align=PP_ALIGN.CENTER, line_spacing=1.3)
    footnote(sl, "ฝึกงานจบ 30 พ.ย. 2026 · ไฟกีตาร์ทำต่อหลังจากนั้น ทดสอบผ่าน 14 ธ.ค.")
    return sl


def overview(prs):
    sl = new_slide(prs)
    header(sl, "ภาพรวมระบบ", "system overview")
    rect(sl, MX, BODY_Y, CW, 4.92, fill=WHITE, line=LINE, radius=0.16)
    pic(sl, "v5b_overview.png", MX + 0.28, BODY_Y + 0.20, w=CW - 0.56)
    footnote(sl, "ภาพนี้คือระบบเต็มเมื่อประกอบลงกล่อง · การวัดผลทั้งหมดยังทำบนบอร์ดทดลอง")
    return sl


def prototype(prs):
    sl = new_slide(prs)
    header(sl, "ต้นแบบที่ทำได้แล้ว", "prototype")
    pw = 6.30
    pic(sl, "v5b_ph_board.png", MX, BODY_Y + 0.12, w=pw)
    text(sl, MX, BODY_Y + 4.58, pw, 0.3,
         "ต้นแบบบนบอร์ดทดลอง · ถ่าย 13 ก.ย. 2026 ก่อนเปลี่ยนเป็นจอสัมผัส",
         size=11.5, color=MUTED, italic=True)

    x = MX + pw + 0.55
    w = SW - MX - x
    rows = [
        ("รับเพลง", "บลูทูธ A2DP จากมือถือหรือแท็บเล็ต ไม่ต้องต่อสาย"),
        ("ขับลำโพง", "ส่งออกทาง I2S เข้าชิป MAX98357A"),
        ("ปรับเสียง", "EQ 7 ย่าน และพรีเซ็ตตามแนวเพลงเจ็ดชุด"),
        ("คาราโอเกะ", "ตัดเสียงร้อง หรือเหลือเฉพาะเสียงร้อง"),
        ("ควบคุม", "จอสัมผัส 4 แท็บ แสดงชื่อเพลง บันทึกค่าไว้ข้ามการปิดเครื่อง"),
    ]
    top = BODY_Y + 0.05
    for i, (k, v) in enumerate(rows):
        y = top + i * 0.92
        rect(sl, x, y, w, 0.78, fill=WHITE if i % 2 == 0 else RGBColor(0xF2, 0xF6, 0xFB),
             line=LINE, radius=0.13)
        text(sl, x + 0.34, y, 1.45, 0.78, k, size=14, bold=True, color=PRI,
             anchor=MSO_ANCHOR.MIDDLE)
        text(sl, x + 1.80, y, w - 2.10, 0.78, v, size=13.5, color=BODY,
             anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.2)
    return sl


def enclosure(prs):
    sl = new_slide(prs)
    header(sl, "แบบตัวเครื่อง 3D", "enclosure design")
    shots = [
        ("ด้านหน้า v3 · จอแนวนอน", "v5b_enclosure_v3_front.png", 2.86),
        ("ภายในเครื่อง (แบบ v2)", "rnd_cutaway_top.png", 1.63),
        ("แยกชิ้นส่วน (แบบ v2)", "rnd_exploded.png", 1.37),
    ]
    w, gap, h = 3.63, 0.42, 3.05
    for i, (label, img, ar) in enumerate(shots):
        x = MX + i * (w + gap)
        rect(sl, x, BODY_Y, w, h, fill=WHITE, line=LINE, radius=0.16)
        text(sl, x + 0.30, BODY_Y + 0.24, w - 0.60, 0.32, label,
             size=14, bold=True, color=INK)
        box_w, box_h = w - 0.60, 2.00
        iw = min(box_w, box_h * ar)
        ih = iw / ar
        pic(sl, img, x + (w - iw) / 2, BODY_Y + 0.72 + (box_h - ih) / 2, w=iw)

    specs = [("ขนาดตัวเครื่อง v3", "247 × 80 × 85 มม."),
             ("ลำโพง", "คู่ซ้าย-ขวา ด้านหน้า"),
             ("จอ TFT 2.8 นิ้ว", "แนวนอน กลางเครื่อง"),
             ("ฝาหลัง", "ถอดได้ สำหรับเข้าถึงบอร์ด")]
    sy = BODY_Y + h + 0.22
    rect(sl, MX, sy, CW, 1.02, fill=PRI_S, radius=0.15)
    cw = CW / 4
    for i, (k, v) in enumerate(specs):
        x = MX + i * cw
        text(sl, x + 0.42, sy + 0.20, cw - 0.6, 0.28, k, size=11.5, bold=True, color=PRI)
        text(sl, x + 0.42, sy + 0.52, cw - 0.6, 0.34, v, size=13.5, color=INK)
    footnote(sl, "v3 ขยายกว้างจาก 200 เป็น 247 มม. ให้แผงจอ 86 มม. วางแนวนอนได้ เช็กด้วยโมเดลจอแล้วไม่ชนกัน · "
                 "พิมพ์ ABS พัง 2 ครั้ง จึงแยกตัวกล่องเป็น 2 ชิ้นที่ไม่ต้องใช้ support และเปลี่ยนเป็น PETG · "
                 "การวัดผลทั้งหมดยังทำบนบอร์ดทดลอง")
    return sl


def hardware(prs):
    sl = new_slide(prs)
    header(sl, "อุปกรณ์หลักบนบอร์ด", "hardware")
    cards = [
        ("ESP32 DevKit", "รับเพลงบลูทูธ ประมวลผลเสียง\nและส่งคำสั่ง BLE", PRI),
        ("MAX98357A", "รับเสียงดิจิทัลทาง I2S แล้วแปลงและขยายออกลำโพง", PRI),
        ("ลำโพง 4 โอห์ม", "เสียงที่ออกจริง\nใช้ทดสอบการฟัง", PRI),
        ("จอสัมผัส 2.8 นิ้ว", "ST7789 + ทัช XPT2046\nควบคุมทั้งหมดแทนปุ่มกด", TEAL),
        ("แบตเตอรี่ 18650", "สองเซลล์อนุกรม 7.4 V 2.6 Ah\nชาร์จผ่าน USB-C", TEAL),
        ("หน้าเว็บแผงควบคุม", "ปรับค่าและดูผลวัด\nผ่านสาย USB", MUTED),
    ]
    # six cards across the content width, same gap at both margins
    n = len(cards)
    gap = 0.24
    w = (CW - (n - 1) * gap) / n
    pad = 0.24
    top = BODY_Y + 0.35
    for i, (name, desc, accent) in enumerate(cards):
        x = MX + i * (w + gap)
        rect(sl, x, top, w, 2.92, fill=WHITE, line=LINE, radius=0.16)
        rect(sl, x + pad, top + 0.34, 0.50, 0.50, fill=PRI_S if accent != MUTED
             else RGBColor(0xEC, 0xF0, 0xF5), radius=0.14)
        text(sl, x + pad, top + 0.34, 0.50, 0.50, str(i + 1), size=15, bold=True,
             color=accent, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        text(sl, x + pad, top + 1.02, w - 2 * pad, 0.52, name, size=13.5, bold=True, color=INK)
        text(sl, x + pad, top + 1.68, w - 2 * pad, 1.1, desc.replace("\n", " "), size=11.5,
             color=BODY, line_spacing=1.34)

    rect(sl, MX, 5.52, CW, 0.86, fill=PRI_S, radius=0.15)
    text(sl, MX + 0.5, 5.52, CW - 1.0, 0.86,
         "1 ธ.ค. ถอดปุ่มกด 5 ปุ่มออก ทุกอย่างสั่งจากจอสัมผัสได้ "
         "ทั้งเล่น/หยุด/ข้ามเพลง ระดับเสียง EQ และคาราโอเกะ ส่วนคำสั่ง serial ยังใช้ทดสอบอัตโนมัติ",
         size=13.5, color=INK, anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.25)
    return sl


def process(prs):
    """Six steps on a timeline, an icon and a few words each."""
    sl = new_slide(prs)
    header(sl, "ขั้นตอนการพัฒนา", "process")
    steps = [
        ("ก.ค.", "จอยเกม", "เรียนรู้บลูทูธ BLE", "v5b_icon_hid.png"),
        ("ส.ค.", "รับเพลง", "จากมือถือ ออกลำโพง", "v5b_icon_a2dp.png"),
        ("ก.ย.", "EQ 3 ย่าน", "พร้อมเมนูปุ่มกด", "v5b_icon_eq3.png"),
        ("ก.ย.", "คาราโอเกะ", "ตัดเสียงร้อง", "v5b_icon_karaoke.png"),
        ("ต.ค.", "EQ 7 ย่าน", "พรีเซ็ตตามแนวเพลง", "v5b_icon_eq7.png"),
        ("พ.ย.–ธ.ค.", "จอ + ไฟกีตาร์", "จอทัชแทนปุ่มกด", "v5b_icon_touch.png"),
    ]
    n = len(steps)
    gap = 0.22
    w = (CW - (n - 1) * gap) / n
    top = BODY_Y + 0.62
    rect(sl, MX + 0.28, top + 0.24, CW - 0.56, 0.035, fill=LINE)
    for i, (when, title, desc, icon) in enumerate(steps):
        x = MX + i * (w + gap)
        accent = TEAL if i == n - 1 else PRI
        oval(sl, x + w / 2 - 0.13, top + 0.115, 0.26, accent)
        text(sl, x, top - 0.42, w, 0.3, when, size=12.5, bold=True, color=accent,
             align=PP_ALIGN.CENTER)
        rect(sl, x, top + 0.62, w, 3.30, fill=WHITE, line=LINE, radius=0.16)
        shape = pic(sl, icon, x, top + 0.80, h=1.30)
        shape.left = Inches(x + (w - shape.width / 914400.0) / 2)
        text(sl, x + 0.12, top + 2.24, w - 0.24, 0.80, title, size=14, bold=True,
             color=INK, align=PP_ALIGN.CENTER, line_spacing=1.2)
        text(sl, x + 0.12, top + 3.00, w - 0.24, 0.80, desc, size=12, color=BODY,
             align=PP_ALIGN.CENTER, line_spacing=1.25)
    footnote(sl, "งานเสียงทุกขั้นวัดผลเป็นตัวเลขด้วยคำสั่งทดสอบในเฟิร์มแวร์")
    return sl


def test_how(prs):
    """How every test runs, as five pictures and one real log line."""
    sl = new_slide(prs)
    header(sl, "เราทดสอบกันอย่างไร", "how every test works")
    steps = [
        ("v5b_icon_pc.png", "1 · คอมสั่ง", "พิมพ์คำสั่ง\nเช่น EQ TEST"),
        ("v5b_icon_sine.png", "2 · บอร์ดสร้างเสียง", "คลื่นไซน์\nทีละความถี่"),
        ("v5b_icon_chip.png", "3 · ผ่านโค้ดจริง", "โค้ดเดียวกับ\nตอนเล่นเพลง"),
        ("v5b_icon_compare.png", "4 · เทียบเกณฑ์", "วัดได้ ห่างจาก\nที่ออกแบบเท่าไร"),
        ("v5b_icon_log.png", "5 · พิมพ์ผล", "เข้าเกณฑ์ = ok\nเก็บเป็นไฟล์ log"),
    ]
    n = len(steps)
    gap = 0.34
    w = (CW - (n - 1) * gap) / n
    ch = 1.98
    for i, (icon, head, desc) in enumerate(steps):
        x = MX + i * (w + gap)
        rect(sl, x, BODY_Y, w, ch, fill=WHITE, line=LINE, radius=0.14)
        shape = pic(sl, icon, x, BODY_Y + 0.12, h=0.86)
        shape.left = Inches(x + (w - shape.width / 914400.0) / 2)
        text(sl, x + 0.08, BODY_Y + 1.02, w - 0.16, 0.30, head, size=13, bold=True,
             color=INK, align=PP_ALIGN.CENTER)
        text(sl, x + 0.08, BODY_Y + 1.36, w - 0.16, 0.56, desc.split(chr(10)), size=10.5,
             color=BODY, align=PP_ALIGN.CENTER, line_spacing=1.1)
        if i < n - 1:
            text(sl, x + w, BODY_Y + 0.30, gap, 0.5, "›", size=26, bold=True, color=MUTED,
                 align=PP_ALIGN.CENTER)
    text(sl, MX, BODY_Y + 2.16, CW, 0.30,
         "ผลลัพธ์ 1 บรรทัด จากไฟล์ log จริงวันที่ 19 ต.ค.", size=12.5, bold=True, color=MUTED)
    shape = pic(sl, "v5b_logline.png", MX, BODY_Y + 2.52, w=CW)
    footnote(sl, "บอร์ดวัดสัญญาณดิจิทัลในชิปเอง ไม่ได้ใช้ไมโครโฟน · "
                 "ไม่ต้องตัดสินด้วยหู และวัดซ้ำได้ทุกครั้งที่แก้โค้ด")
    return sl


def test_counts(prs):
    """What 63/63, 7/7, 32/32 and "both" count: one dot per check."""
    sl = new_slide(prs)
    header(sl, "ตัวเลข \"ผ่าน x/y\" นับอะไร", "reading the results")
    text(sl, MX, BODY_Y - 0.10, CW, 0.44,
         [[("x/y", True, PRI, 20), ("  =  ผ่านเกณฑ์ x ข้อ จากที่ตรวจทั้งหมด y ข้อ  ·  "
           "1 จุดในภาพ = ตรวจ 1 ครั้ง", True, INK, 15)]])
    cards = [
        ("63/63", "จุด", "EQ · 7 พรีเซ็ต × 9 ความถี่", "v5b_count_63.png", TEAL),
        ("7/7", "ค่าตั้ง", "EQ · แต่ละค่าตั้งไล่ 61 ความถี่\nรวม 427 จุด ผ่านทุกจุด", "v5b_count_7.png", TEAL),
        ("32/32", "ข้อ", "ตัดเสียงร้อง · 5 ความถี่ × 2 โหมด\n× 3 การตรวจ + ตรวจโค้ด 2", "v5b_count_32.png", WARM),
        ("ผ่านทั้งสองข้อ", "", "เกณฑ์มี 2 ข้อ และผ่านทั้งคู่", None, PRI),
    ]
    gap = 0.24
    w = (CW - 3 * gap) / 4
    top = BODY_Y + 0.52
    ch = 4.26
    for i, (big, unit, cap, img, col) in enumerate(cards):
        x = MX + i * (w + gap)
        rect(sl, x, top, w, ch, fill=WHITE, line=LINE, radius=0.14)
        text(sl, x + 0.22, top + 0.16, w - 0.44, 0.56,
             [[(big, True, col, 24 if len(big) < 8 else 19), ("  " + unit, True, MUTED, 13)]],
             anchor=MSO_ANCHOR.MIDDLE)
        if img:
            shape = pic(sl, img, x + 0.12, top + 0.86, w=w - 0.24)
            if shape.height / 914400.0 > 2.4:
                k = Inches(2.4) / shape.height
                shape.height = Inches(2.4)
                shape.width = int(shape.width * k)
                shape.left = Inches(x + (w - shape.width / 914400.0) / 2)
        else:
            checks = [("ทดสอบ 3", ["เสียงช้าลง ≤ 30 ms", "ใช้ CPU ≤ 60 %"]),
                      ("ทดสอบ 4", ["เสียงขาด 0 ครั้ง", "ไฟแกว่ง SD > 10"])]
            y = top + 0.92
            for head, items in checks:
                text(sl, x + 0.26, y, w - 0.52, 0.28, head, size=12, bold=True, color=MUTED)
                y += 0.34
                for it in items:
                    oval(sl, x + 0.30, y + 0.06, 0.20, TEAL)
                    text(sl, x + 0.30, y + 0.02, 0.20, 0.24, "✓", size=9, bold=True,
                         color=WHITE, align=PP_ALIGN.CENTER)
                    text(sl, x + 0.62, y, w - 0.86, 0.30, it, size=12.5, color=INK)
                    y += 0.40
                y += 0.18
        text(sl, x + 0.20, top + ch - 0.84, w - 0.40, 0.70, cap.split(chr(10)), size=11,
             color=BODY, align=PP_ALIGN.CENTER, line_spacing=1.15)
    footnote(sl, "log ของ EQ และการตัดเสียงร้องอยู่ใน 04_Firmware/bt_combo/test_logs/ · "
                 "รายละเอียดแต่ละการทดสอบอยู่ในหน้า Backup")
    return sl


def numbers(prs):
    sl = new_slide(prs)
    header(sl, "ตัวเลขสำคัญ", "backup · key numbers")
    # the size is per tile: "11.6 ms" is two words and wrapped onto its own
    # caption at 36 pt, which is exactly the overlap the mentor pointed at
    tiles = [
        ("32/32", "ข้อทดสอบการตัดเสียงร้อง\nผ่านทั้งหมด", PRI, PRI_S, 36),
        ("11.6 ms", "ความหน่วงที่เพิ่มขึ้น\nจากการแยกเสียง", TEAL, TEAL_S, 29),
        ("44.2 %", "ภาระ CPU · คาราโอเกะ\nพร้อม EQ 7 ย่าน", WARM, WARM_S, 34),
        ("101 → 8", "เสียงขาดต่อ 40 วินาที\nหลังสะสมเสียง 150 ms", PRI, PRI_S, 30),
    ]
    w, gap = 2.68, 0.337
    top = BODY_Y + 0.18
    for i, (big, small, accent, tint, big_pt) in enumerate(tiles):
        x = MX + i * (w + gap)
        rect(sl, x, top, w, 2.42, fill=WHITE, line=LINE, radius=0.16)
        rect(sl, x, top, w, 0.10, fill=accent, radius=0.05)
        text(sl, x + 0.34, top + 0.48, w - 0.68, 0.78, big, size=big_pt, bold=True, color=accent)
        text(sl, x + 0.34, top + 1.40, w - 0.68, 0.9, small.replace("\n", " "), size=13,
             color=BODY, line_spacing=1.34)

    rect(sl, MX, top + 2.78, CW, 1.22, fill=WHITE, line=LINE, radius=0.16)
    text(sl, MX + 0.5, top + 3.00, CW - 1.0, 0.34,
         "เกณฑ์ที่ตั้งไว้และผลที่ได้", size=15, bold=True, color=INK)
    text(sl, MX + 0.5, top + 3.42, CW - 1.0, 0.5,
         "ความหน่วงไม่เกิน 30 ms เพราะใช้ฟังเพลง ไม่ใช่เล่นสด   ·   "
         "CPU ไม่เกิน 60 % เพื่อเหลือไว้ให้บลูทูธและไฟกีตาร์",
         size=13, color=BODY, line_spacing=1.3)
    footnote(sl, "วัดบน ESP32 DevKit V1 · ESP-IDF v6.0.1 · 27 ก.ย. ถึง 2 พ.ย. 2026  ·  "
                 "ไฟตกเหลือ 0 ครั้งหลังแยกเส้นทางไฟ")
    return sl


def table_slide(prs, title, eyebrow, rows, widths, note, body_pt=13, head_pt=13.5,
                top=None, height=None):
    sl = new_slide(prs)
    header(sl, title, eyebrow)
    top = top or BODY_Y + 0.10
    height = height or 4.20
    shape = sl.shapes.add_table(len(rows), len(rows[0]), Inches(MX), Inches(top),
                                Inches(CW), Inches(height))
    tbl = shape.table
    tbl.first_row = True
    tbl.horz_banding = False
    for i, ww in enumerate(widths):
        tbl.columns[i].width = Inches(ww)
    row_h = height / len(rows)
    for r, vals in enumerate(rows):
        tbl.rows[r].height = Inches(row_h)
        for c, val in enumerate(vals):
            cell = tbl.cell(r, c)
            cell.fill.solid()
            if r == 0:
                cell.fill.fore_color.rgb = DEEP
            else:
                cell.fill.fore_color.rgb = WHITE if r % 2 else RGBColor(0xF2, 0xF6, 0xFB)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Inches(0.18)
            cell.margin_right = Inches(0.12)
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER
            p.line_spacing = 1.2
            run = p.add_run()
            run.text = val
            _style(run, head_pt if r == 0 else body_pt, r == 0 or c == 0,
                   WHITE if r == 0 else (INK if c == 0 else BODY))
    footnote(sl, note)
    return sl


def problems(prs, title, eyebrow, cards, note):
    sl = new_slide(prs)
    header(sl, title, eyebrow)
    w, gap = (CW - 0.42) / 2, 0.42
    for i, (head, desc, accent) in enumerate(cards):
        x = MX + (i % 2) * (w + gap)
        y = BODY_Y + (i // 2) * 2.32
        rect(sl, x, y, w, 2.06, fill=WHITE, line=LINE, radius=0.16)
        rect(sl, x, y, 0.10, 2.06, fill=accent, radius=0.05)
        text(sl, x + 0.44, y + 0.30, w - 0.88, 0.42, head, size=16, bold=True, color=INK,
             line_spacing=1.2)
        text(sl, x + 0.44, y + 0.86, w - 0.88, 1.06, desc, size=13.5, color=BODY,
             line_spacing=1.36)
    footnote(sl, note)
    return sl


def litejam_link(prs):
    """The guitar light link, working since 14 Dec (litejam.c)."""
    sl = new_slide(prs)
    header(sl, "การเชื่อมกับระบบ Litejam · ไฟคอกีตาร์", "litejam link")
    pw = 4.90
    pic(sl, "v5b_sync.png", MX + 0.10, BODY_Y + 0.05, h=4.36)

    x = MX + pw + 0.55
    w = SW - MX - x
    rect(sl, x, BODY_Y, w, 2.12, fill=WHITE, line=LINE, radius=0.16)
    rect(sl, x, BODY_Y, 0.10, 2.12, fill=TEAL, radius=0.05)
    text(sl, x + 0.44, BODY_Y + 0.26, w - 0.88, 0.36, "ทำงานอย่างไร",
         size=16, bold=True, color=INK)
    bullets(sl, x + 0.44, BODY_Y + 0.80, w - 0.88, 1.2, [
        "ลำโพงหากีตาร์แล้วต่อเอง",
        "ส่งจังหวะเพลงเป็นตัวเลข 0–100",
        "เลือกรูปแบบไฟได้ที่จอ",
    ], size=15, dot=TEAL, gap=0.42)

    y2 = BODY_Y + 2.32
    rect(sl, x, y2, w, 2.12, fill=WHITE, line=LINE, radius=0.16)
    rect(sl, x, y2, 0.10, 2.12, fill=WARM, radius=0.05)
    text(sl, x + 0.44, y2 + 0.26, w - 0.88, 0.36, "เงื่อนไขของกีตาร์",
         size=16, bold=True, color=INK)
    bullets(sl, x + 0.44, y2 + 0.80, w - 0.88, 1.2, [
        "ดับเบิลคลิกกีตาร์ให้โลโก้เป็นสีน้ำเงินก่อน",
        "ต่อได้ทีละเครื่อง",
        "ไฟ 154 ดวง (คอ 150 + โลโก้ 4)",
    ], size=15, dot=WARM, gap=0.42)
    footnote(sl, "ไฟเต้นตามจังหวะเพลง ไม่ได้ถอดโน้ตหรือคอร์ด · โปรโตคอลอยู่ในหน้า Backup")
    return sl


def timeline(prs):
    sl = new_slide(prs)
    header(sl, "แผนงานและวันที่ทำได้จริง", "timeline")
    rect(sl, MX, BODY_Y, CW, 4.30, fill=WHITE, line=LINE, radius=0.16)
    pic(sl, "v5b_gantt.png", MX + 0.24, BODY_Y + 0.20, w=CW - 0.48)
    footnote(sl, "แท่งคือช่วงที่วางแผนไว้ · สีบอกผล: เขียว = เสร็จ · "
                 "น้ำเงิน + เพชร = เสร็จหลังฝึกงาน (วันที่เสร็จจริง)")
    return sl


def demo(prs):
    sl = new_slide(prs)
    header(sl, "การสาธิต", "live demo")
    pw = 7.10
    pic(sl, "v5b_ph_demo.png", MX, BODY_Y + 0.30, w=pw)

    x = MX + pw + 0.55
    w = SW - MX - x
    items = [
        ("01", "เชื่อมมือถือกับลำโพงผ่านบลูทูธแล้วเล่นเพลง"),
        ("02", "แตะจอปรับ EQ และสลับพรีเซ็ตที่ตัวเครื่อง"),
        ("03", "เปิดโหมดคาราโอเกะ ตัดเสียงร้องออกจากเพลง"),
    ]
    for i, (num, label) in enumerate(items):
        y = BODY_Y + 0.35 + i * 1.28
        rect(sl, x, y, w, 1.06, fill=WHITE, line=LINE, radius=0.15)
        rect(sl, x + 0.28, y + 0.28, 0.50, 0.50, fill=PRI_S, radius=0.14)
        text(sl, x + 0.28, y + 0.28, 0.50, 0.50, num, size=13.5, bold=True, color=PRI,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        text(sl, x + 0.94, y, w - 1.22, 1.06, label, size=14, color=BODY,
             anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.3)
    footnote(sl, "ภาพจากคลิป IMG_6207.mp4 ก่อนเปลี่ยนเป็นจอสัมผัส · ความยาว 1 นาที 15 วินาที")
    return sl


def thanks(prs):
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    rect(sl, 0, 0, SW, SH, fill=COVER_BG)
    for d, col in ((6.2, RGBColor(0x11, 0x24, 0x40)),):
        oval(sl, 9.95 - d / 2, 4.10 - d / 2, d, col)
    pic(sl, "rnd_front_straight.png", 6.95, 3.18, w=5.95)
    rect(sl, 0, 0, 0.14, SH, fill=ACCENT)
    pic(sl, "logo_out/logo_mark_dark.png", 1.05, 1.62, w=0.62)
    text(sl, 1.05, 2.42, 5.6, 0.3, "Q & A", size=11.5, bold=True, color=ACCENT, spacing=2.2)
    text(sl, 1.05, 2.86, 5.6, 1.1, "ขอบคุณครับ", size=46, bold=True, color=WHITE)
    rect(sl, 1.05, 4.08, 1.30, 0.045, fill=ACCENT)
    text(sl, 1.05, 4.34, 5.6, 0.44, "ยินดีรับคำถามและข้อเสนอแนะ", size=17,
         color=COVER_SOFT)
    text(sl, 1.05, 5.26, 5.6, 0.34, "นาย ธนชาติ ขวกเขียว · 66070501420", size=13.5,
         color=COVER_DIM)
    text(sl, 1.05, 5.66, 5.6, 0.34, "หน้าถัดไปเป็นข้อมูลเทคนิคสำหรับตอบคำถาม", size=12.5,
         color=RGBColor(0x6C, 0x91, 0xBA))
    return sl


def divider(prs, title, subtitle):
    sl = new_slide(prs)
    rect(sl, 0, 0, SW, SH, fill=PRI_S)
    rect(sl, 0, 0, 0.16, SH, fill=PRI)
    text(sl, 1.4, 3.00, 9.0, 0.9, title, size=38, bold=True, color=INK)
    text(sl, 1.4, 4.02, 9.0, 0.5, subtitle, size=16, color=BODY)
    return sl


def latency_detail(prs):
    sl = new_slide(prs)
    header(sl, "ความหน่วงแต่ละจุดในระบบ", "backup · latency")
    rows = [
        ("บัฟเฟอร์เสียง DMA", "43.5 ms", "ขนาดบัฟเฟอร์ที่กันเสียงสะดุด ไม่ใช่ความหน่วงที่ได้ยิน", PRI),
        ("การแยกเสียงคาราโอเกะ", "11.6 ms", "หน้าต่าง 1024 จุด ที่ 44.1 kHz", TEAL),
        ("ตัวกรอง EQ 7 ย่าน", "0.63 ms", "เวลาที่ CPU ใช้ต่อ 256 เฟรม · biquad ไม่หน่วงเสียง", PRI),
        ("เขียนค่าลงหน่วยความจำ", "≈ 9 ms", "แย่สุด 15 ms · น้อยกว่าบัฟเฟอร์หลายเท่า จึงไม่สะดุด", WARM),
        ("วาดจอใหม่ทั้งจอ", "74–76 ms", "ไม่อยู่บนเส้นทางเสียง · ความหน่วงการแตะยังไม่ได้วัด", MUTED),
    ]
    top = BODY_Y + 0.10
    for i, (name, value, desc, accent) in enumerate(rows):
        y = top + i * 0.94
        rect(sl, MX, y, CW, 0.80, fill=WHITE, line=LINE, radius=0.14)
        rect(sl, MX, y, 0.09, 0.80, fill=accent, radius=0.045)
        text(sl, MX + 0.42, y, 3.5, 0.80, name, size=14.5, bold=True, color=INK,
             anchor=MSO_ANCHOR.MIDDLE)
        text(sl, MX + 4.00, y, 1.5, 0.80, value, size=17, bold=True, color=accent,
             anchor=MSO_ANCHOR.MIDDLE)
        text(sl, MX + 5.70, y, CW - 6.1, 0.80, desc, size=13, color=BODY,
             anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.2)
    footnote(sl, "ความหน่วงจากการประมวลผลคือ 11.6 ms มาจากการแยกเสียงล้วน ๆ · "
                 "0.63 ms คือเวลาที่ CPU ใช้ ไม่ใช่ความหน่วง · ต่ำกว่าเกณฑ์ 30 ms ที่ตั้งไว้")
    return sl


def method(prs):
    sl = new_slide(prs)
    header(sl, "วัดอย่างไร", "backup · method")
    pw = 3.42
    pic(sl, "v5b_ph_pair.png", MX, BODY_Y + 0.05, h=4.28)
    text(sl, MX, BODY_Y + 4.42, pw + 1.2, 0.3, "มือถือเห็นทั้ง ESP32 Combo HID และ ESP32 Speaker",
         size=11.5, color=MUTED, italic=True)

    x = MX + pw + 0.55
    w = SW - MX - x
    blocks = [
        ("ป้อนสัญญาณที่รู้คำตอบ", "สร้างคลื่นไซน์ป้อนเข้าโปรแกรมประมวลผลตัวจริงบนบอร์ด "
                                 "แล้วเทียบพลังงานเข้ากับออก", PRI),
        ("เทียบกับค่าที่คำนวณฝั่ง PC", "คำนวณค่าที่ควรจะได้ด้วยสคริปต์บนคอมพิวเตอร์ "
                                      "แล้วเทียบกับที่บอร์ดทำได้จริง", TEAL),
        ("เปิดเพลงจริงแล้วนับปัญหา", "สตรีมเพลงจากมือถือ 20 วินาทีต่อโหมด "
                                    "แล้วนับจำนวนครั้งที่เสียงขาด", WARM),
    ]
    for i, (head, desc, accent) in enumerate(blocks):
        y = BODY_Y + 0.05 + i * 1.52
        rect(sl, x, y, w, 1.30, fill=WHITE, line=LINE, radius=0.15)
        rect(sl, x, y, 0.09, 1.30, fill=accent, radius=0.045)
        text(sl, x + 0.42, y + 0.22, w - 0.84, 0.34, head, size=15.5, bold=True, color=INK)
        text(sl, x + 0.42, y + 0.66, w - 0.84, 0.56, desc, size=13, color=BODY,
             line_spacing=1.32)
    footnote(sl, "log ของการทดสอบ EQ และการตัดเสียงร้องอยู่ใน 04_Firmware/bt_combo/test_logs/")
    return sl


def references(prs):
    sl = new_slide(prs)
    header(sl, "เอกสารอ้างอิง", "backup · references")
    groups = [
        ("มาตรฐานและเอกสารเทคนิค", [
            ("Punch Through — BLE Connection Parameters",
             "https://punchthrough.com/ble-connection-parameters-guide/"),
            ("Memfault — A Practical Guide to BLE Throughput",
             "https://interrupt.memfault.com/blog/ble-throughput-primer"),
            ("Qualcomm — aptX Low Latency",
             "https://www.aptx.com/aptx-low-latency"),
            ("audioXpress — LC3 และ LE Audio",
             "https://audioxpress.com/article/low-latency-gaming-and-hearing-aids-"
             "next-drivers-for-bluetooth-low-energy-and-le-audio"),
        ], PRI),
        ("แหล่งข้อมูลที่ใช้เทียบเกณฑ์", [
            ("RTINGS — Bluetooth Connectivity Tests",
             "https://www.rtings.com/headphones/tests/connectivity/bluetooth-connection"),
            ("ESP-IDF v6.0 — A2DP Sink API", None),
            ("Espressif — ESP32 Wi-Fi / BT Coexistence", None),
        ], TEAL),
    ]
    w, gap = (CW - 0.42) / 2, 0.42
    for i, (head, items, accent) in enumerate(groups):
        x = MX + i * (w + gap)
        rect(sl, x, BODY_Y, w, 4.30, fill=WHITE, line=LINE, radius=0.16)
        rect(sl, x, BODY_Y, 0.10, 4.30, fill=accent, radius=0.05)
        text(sl, x + 0.44, BODY_Y + 0.30, w - 0.88, 0.36, head, size=16, bold=True, color=INK)
        for j, (label, url) in enumerate(items):
            y = BODY_Y + 0.92 + j * 0.82
            oval(sl, x + 0.46, y + 0.09, 0.085, accent)
            box = text(sl, x + 0.72, y - 0.04, w - 1.2, 0.7, label, size=13,
                       color=PRI if url else BODY, line_spacing=1.28)
            if url:
                run = box.text_frame.paragraphs[0].runs[0]
                run.hyperlink.address = url
                run.font.color.rgb = PRI
                run.font.underline = True
    footnote(sl, "ลิงก์ทุกอันตรวจสอบแล้วว่าเปิดได้ · ตัวเลขเกณฑ์ความหน่วงเป็นค่าอ้างอิงทั่วไปในงานด้านเสียง")
    return sl


# ==================================================================== build
def label_rows(sl, x, y, w, h, pairs, size=12.5, gap_pt=5):
    """A block of "label  value" paragraphs, the labels bold.

    Used instead of bullets wherever the value may wrap: the paragraphs flow, so
    a long line pushes the next one down instead of landing on top of it.
    """
    return text(sl, x, y, w, h,
                [[("%s  " % lab, True, INK, size), (val, False, BODY, size)]
                 for lab, val in pairs],
                size=size, line_spacing=1.24, space_after=gap_pt)


DETAILS = []     # full test designs, drawn again in the backup section


def test_page(prs, title, eyebrow, setup, metric, verdict,
              result_img=None, result_rows=None, note="", img_h=2.72,
              brief="", crit="", keep=3, fig=None, signals=None, sig_note="", sig_rows=None):
    """Main-deck test slide: what was tested in one line, the pass line, and at
    most three big numbers.  The full design (setup, every result row, the
    caveats) is kept for the backup section, where test_detail draws it."""
    DETAILS.append((title.replace("การทดสอบที่", "รายละเอียดการทดสอบที่"),
                    "backup · " + eyebrow, setup, metric, verdict,
                    dict(result_img=result_img, result_rows=result_rows, note=note, img_h=img_h)))
    sl = new_slide(prs)
    header(sl, title, eyebrow)
    if signals:
        # page-13 layout (14 Dec, the audience liked seeing the signal change):
        # before / after picture on the left, the measured numbers on the right
        pw = 7.55
        rect(sl, MX, BODY_Y, pw, 4.78, fill=WHITE, line=LINE, radius=0.16)
        shape = pic(sl, signals, MX + 0.18, BODY_Y + 0.14, h=4.50)
        if shape.width / 914400.0 > pw - 0.36:
            k = Inches(pw - 0.36) / shape.width
            shape.width = Inches(pw - 0.36)
            shape.height = int(shape.height * k)
        shape.left = Inches(MX + (pw - shape.width / 914400.0) / 2)
        x = MX + pw + 0.30
        w = SW - MX - x
        done = not verdict.startswith("รอ")
        rect(sl, x, BODY_Y, w, 4.78, fill=WHITE, line=LINE, radius=0.16)
        text(sl, x + 0.30, BODY_Y + 0.24, w - 1.9, 0.30, "ผลที่วัดได้", size=13.5,
             bold=True, color=INK)
        pill(sl, x + w - 2.14, BODY_Y + 0.20, 1.86, verdict,
             color=TEAL if done else WARM, size=11)
        rows = (sig_rows or result_rows or [])[:keep]
        for i, (name, value, _desc) in enumerate(rows):
            y = BODY_Y + 0.80 + i * 0.80
            text(sl, x + 0.30, y, w - 0.60, 0.30, name, size=11.5, color=BODY)
            text(sl, x + 0.30, y + 0.28, w - 0.60, 0.42, value, size=19, bold=True,
                 color=TEAL if done else MUTED)
        my = BODY_Y + 4.78 - 1.30
        rect(sl, x + 0.22, my, w - 0.44, 1.10, fill=PRI_S, radius=0.12)
        text(sl, x + 0.40, my + 0.12, w - 0.80, 0.26, "เกณฑ์ผ่าน", size=10.5, bold=True,
             color=PRI, spacing=1.2)
        text(sl, x + 0.40, my + 0.40, w - 0.80, 0.64, crit.split("\n"), size=12, bold=True,
             color=INK, line_spacing=1.2)
        footnote(sl, sig_note or "วิธีทดสอบอย่างละเอียดและตัวเลขทั้งหมด อยู่ในหน้า Backup ท้ายเล่ม")
        return sl
    lw, gapx = 4.30, 0.36
    rw = CW - lw - gapx
    rx = MX + lw + gapx
    ch = 4.78

    rect(sl, MX, BODY_Y, lw, ch, fill=WHITE, line=LINE, radius=0.16)
    rect(sl, MX, BODY_Y, 0.10, ch, fill=PRI, radius=0.05)
    text(sl, MX + 0.42, BODY_Y + 0.30, lw - 0.84, 0.32, "ทดสอบอะไร",
         size=15.5, bold=True, color=INK)
    my = BODY_Y + ch - 1.50
    if fig:
        # a picture of the test instead of a paragraph (14 Dec: less text)
        shape = pic(sl, fig, MX + 0.30, BODY_Y + 0.74, h=my - BODY_Y - 0.86)
        if shape.width / 914400.0 > lw - 0.50:
            k = Inches(lw - 0.50) / shape.width
            shape.width = Inches(lw - 0.50)
            shape.height = int(shape.height * k)
        shape.left = Inches(MX + (lw - shape.width / 914400.0) / 2)
    else:
        text(sl, MX + 0.42, BODY_Y + 0.82, lw - 0.84, 1.9, brief, size=15, color=BODY,
             line_spacing=1.4)
    rect(sl, MX + 0.30, my, lw - 0.60, 1.30, fill=PRI_S, radius=0.12)
    text(sl, MX + 0.52, my + 0.18, lw - 1.04, 0.28, "เกณฑ์ผ่าน",
         size=12, bold=True, color=PRI, spacing=1.2)
    text(sl, MX + 0.52, my + 0.52, lw - 1.04, 0.70, crit, size=15, bold=True, color=INK,
         line_spacing=1.25)

    done = not verdict.startswith("รอ")
    rect(sl, rx, BODY_Y, rw, ch, fill=WHITE, line=LINE, radius=0.16)
    rect(sl, rx, BODY_Y, 0.10, ch, fill=TEAL if done else WARM, radius=0.05)
    text(sl, rx + 0.42, BODY_Y + 0.30, rw - 2.40, 0.32, "ผลที่วัดได้",
         size=15.5, bold=True, color=INK)
    pill(sl, rx + rw - 2.28, BODY_Y + 0.26, 1.86, verdict,
         color=TEAL if done else WARM, size=12)
    if result_img:
        shape = pic(sl, result_img, rx + 0.44, BODY_Y + 0.84, h=img_h)
        shape.left = Inches(rx + (rw - shape.width / 914400.0) / 2)
    elif result_rows:
        rows = result_rows[:keep]
        rh = 3.5 / len(rows)
        for i, (name, value, _desc) in enumerate(rows):
            y = BODY_Y + 1.02 + i * rh
            if i:
                rect(sl, rx + 0.44, y - 0.02, rw - 0.88, 0.012, fill=LINE)
            text(sl, rx + 0.44, y, rw - 3.30, rh - 0.1, name, size=15, bold=True,
                 color=INK, anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.2)
            text(sl, rx + rw - 2.86, y, 2.42, rh - 0.1, value, size=22, bold=True,
                 color=TEAL if done else MUTED, align=PP_ALIGN.RIGHT,
                 anchor=MSO_ANCHOR.MIDDLE)
    footnote(sl, "วิธีทดสอบอย่างละเอียดและตัวเลขทั้งหมด อยู่ในหน้า Backup ท้ายเล่ม")
    return sl


def test_detail(prs, title, eyebrow, setup, metric, verdict,
                result_img=None, result_rows=None, note="", img_h=2.72):
    """One test per slide: how it was set up on the left, what came out on the
    right, and the line that decides pass or fail spelled out in between -- the
    shape the mentor asked for at the rehearsal."""
    sl = new_slide(prs)
    header(sl, title, eyebrow)

    lw, gapx = 4.62, 0.36
    rw = CW - lw - gapx
    rx = MX + lw + gapx
    ch = 4.78

    # ---- left: the design of the test
    rect(sl, MX, BODY_Y, lw, ch, fill=WHITE, line=LINE, radius=0.16)
    rect(sl, MX, BODY_Y, 0.10, ch, fill=PRI, radius=0.05)
    text(sl, MX + 0.42, BODY_Y + 0.26, lw - 0.84, 0.32, "ออกแบบการทดสอบอย่างไร",
         size=15.5, bold=True, color=INK)
    label_rows(sl, MX + 0.42, BODY_Y + 0.72, lw - 0.84, 2.80, setup, size=11.5)

    my = BODY_Y + ch - 1.14
    rect(sl, MX + 0.30, my, lw - 0.60, 1.02, fill=PRI_S, radius=0.12)
    text(sl, MX + 0.52, my + 0.14, lw - 1.04, 0.26, "เกณฑ์ตัดสินผ่าน / ไม่ผ่าน",
         size=11, bold=True, color=PRI, spacing=1.2)
    text(sl, MX + 0.52, my + 0.42, lw - 1.04, 0.56, metric, size=11.5, color=INK,
         line_spacing=1.26)

    # ---- right: what the board reported
    done = not verdict.startswith("รอ")
    rect(sl, rx, BODY_Y, rw, ch, fill=WHITE, line=LINE, radius=0.16)
    rect(sl, rx, BODY_Y, 0.10, ch, fill=TEAL if done else WARM, radius=0.05)
    text(sl, rx + 0.42, BODY_Y + 0.26, rw - 2.40, 0.32, "ผลที่วัดได้",
         size=15.5, bold=True, color=INK)
    pill(sl, rx + rw - 2.28, BODY_Y + 0.22, 1.86, verdict,
         color=TEAL if done else WARM, size=12)

    if result_img:
        # centred in the card: the figure is wider than it is tall, so sizing it
        # by height leaves a margin whose width depends on the picture
        shape = pic(sl, result_img, rx + 0.44, BODY_Y + 0.80, h=img_h)
        shape.left = Inches(rx + (rw - shape.width / 914400.0) / 2)
    if result_rows:
        # name and what it means stacked on the left, the number alone on the
        # right, so the column of numbers can be read straight down
        y0 = BODY_Y + (0.92 + img_h if result_img else 0.82)
        rh = 0.76
        for i, (name, value, desc) in enumerate(result_rows):
            y = y0 + i * rh
            text(sl, rx + 0.44, y + 0.02, rw - 2.70, 0.30, name, size=12.5,
                 bold=True, color=INK)
            text(sl, rx + 0.44, y + 0.32, rw - 2.70, 0.38, desc, size=11,
                 color=MUTED, line_spacing=1.24)
            text(sl, rx + rw - 2.20, y, 1.76, 0.66, value, size=15, bold=True,
                 color=TEAL if done else MUTED, align=PP_ALIGN.RIGHT,
                 anchor=MSO_ANCHOR.MIDDLE)
    footnote(sl, note)
    return sl


def filter_spec(prs):
    """Every filter in the system, named the way a DSP examiner asks for it:
    FIR or IIR, the family, the order and the parameter.  "Low pass" alone is
    not an answer on a digital system."""
    sl = new_slide(prs)
    header(sl, "ตัวกรองดิจิทัลที่ใช้ในระบบ · ชนิดและสเปก", "filter design")

    rows = [["ใช้ที่ไหน", "FIR / IIR", "ชนิดและลักษณะเฉพาะ", "อันดับ · พารามิเตอร์"],
            ["EQ ย่าน 1 · 100 Hz", "IIR", "Low shelf (RBJ cookbook)", "อันดับ 2 · S = 1 ไม่มี overshoot"],
            ["EQ ย่าน 2–6 · 200–3200 Hz", "IIR", "Peaking (RBJ cookbook)", "อันดับ 2 · Q = 1.41 กว้าง 1 ออกเทฟ"],
            ["EQ ย่าน 7 · 6400 Hz", "IIR", "High shelf (RBJ cookbook)", "อันดับ 2 · S = 1 ไม่มี overshoot"],
            ["คาราโอเกะ FAST", "IIR",
             "Linkwitz–Riley (Butterworth × 2)",
             "อันดับ 4 · LP 250 Hz และ HP 5000 Hz"],
            ["คาราโอเกะ HQ (ค่าเริ่มต้น)", "ไม่ใช่ทั้งสอง",
             "STFT · หน้าต่าง root-Hann 1024 จุด",
             "513 ย่าน · ตัวคูณ 0–1 ใหม่ทุก 11.6 ms"],
            ["ไฟกีตาร์ · แยกเบส", "IIR", "One-pole low-pass", "อันดับ 1 · fc ≈ 152 Hz"]]
    top, height = BODY_Y - 0.10, 2.96
    widths = [3.05, 1.55, 3.85, 3.283]
    shape = sl.shapes.add_table(len(rows), 4, Inches(MX), Inches(top), Inches(CW), Inches(height))
    tbl = shape.table
    tbl.first_row = True
    tbl.horz_banding = False
    for k, ww in enumerate(widths):
        tbl.columns[k].width = Inches(ww)
    for r, vals in enumerate(rows):
        tbl.rows[r].height = Inches(height / len(rows))
        for c, val in enumerate(vals):
            cell = tbl.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = (DEEP if r == 0 else
                                        (WHITE if r % 2 else RGBColor(0xF2, 0xF6, 0xFB)))
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Inches(0.16)
            cell.margin_right = Inches(0.10)
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if c == 1 else PP_ALIGN.LEFT
            run = p.add_run()
            run.text = val
            iir = c == 1 and r > 0
            _style(run, 12.5, r == 0 or c == 0 or iir,
                   WHITE if r == 0 else (TEAL if iir and val == "IIR" else
                                         (WARM if iir else (INK if c == 0 else BODY))))

    y2 = top + height + 0.20
    h2 = BODY_B - y2 - 0.02
    w2 = (CW - 0.30) / 2
    cards = [
        ("ทำไมเลือก IIR ไม่ใช้ FIR", TEAL,
         ["IIR: 5 สัมประสิทธิ์ต่อย่าน · CPU 10.83 % · ไม่หน่วง",
          "FIR รูปเดียวกัน: 2,047–4,095 tap · หน่วง 23–46 ms · คำนวณมากกว่า 60–120 เท่า"]),
        ("ทำไมไม่ใช้ Chebyshev · Elliptic · Kaiser", PRI,
         ["Chebyshev · Elliptic มีริปเปิล ตั้ง EQ ราบแล้วเสียงก็ยังไม่ราบ",
          "Kaiser เป็นหน้าต่างออกแบบ FIR · ระบบนี้ไม่มี FIR"]),
    ]
    for k, (head, col, lines) in enumerate(cards):
        x = MX + k * (w2 + 0.30)
        rect(sl, x, y2, w2, h2, fill=WHITE, line=LINE, radius=0.14)
        rect(sl, x, y2, 0.10, h2, fill=col, radius=0.05)
        text(sl, x + 0.34, y2 + 0.14, w2 - 0.5, 0.30, head, size=13.5, bold=True, color=INK)
        bullets(sl, x + 0.34, y2 + 0.52, w2 - 0.55, h2 - 0.6, lines, size=12, dot=col, gap=0.40)
    footnote(sl, "ออกแบบด้วย bilinear transform สูตร RBJ [12] · transposed direct form II · float32 · "
                 "โพลไกลสุด 0.995 อยู่ในวงกลมหนึ่งหน่วย จึงเสถียร")
    speak(sl, [
        "• ทุกตัวเป็นดิจิทัล · ส่วนใหญ่เป็น IIR",
        "• EQ 7 ย่าน = biquad อันดับ 2 ต่ออนุกรม · ปลายสองข้างเป็น shelf · กลางห้าย่านเป็น peaking Q 1.41",
        "• สูตร RBJ cookbook = bilinear transform จากต้นแบบอนาล็อก · S = 1 คือ maximally flat",
        "• คาราโอเกะ FAST: Butterworth Q 0.707 ซ้อนสองชั้น = Linkwitz–Riley อันดับ 4 "
        "(−6 dB ที่ความถี่ตัด · LP + HP รวมกันราบภายใน 0.003 dB)",
        "• HQ ค่าเริ่มต้น: ไม่ใช่ FIR/IIR · เป็น STFT หน้าต่าง root-Hann · ตัวคูณเปลี่ยนทุก 11.6 ms",
        "• ไฟกีตาร์: one-pole IIR อันดับ 1 แยกเบส ~152 Hz",
        "• ทำไมไม่ FIR: EQ ทั้งชุดถ้าทำเป็น FIR ตัวเดียว ต้อง 2,047–4,095 tap เทียบ IIR 35 ตัวคูณ · หน่วง 23–46 ms",
        "• ถ้าถามเรื่อง Kaiser: เป็นหน้าต่างออกแบบ FIR · ระบบไม่มี FIR · หน้าต่างที่ใช้จริงคือ root-Hann ใน HQ",
    ])
    return sl


def vocal_data():
    """Numbers behind the two pages below, written by v5b_vocal_explain.py."""
    import json
    with open(os.path.join(HERE, "vocal_methods.json"), encoding="utf-8") as f:
        return json.load(f)


def db(v):
    """A change in dB as the slides write it; a part that is gone says so."""
    if v <= -60:
        return "หายหมด"
    return ("%.2f" % (v + 0.0)).replace("-0.00", "0").replace("-", "−")


def speak(sl, lines):
    sl.notes_slide.notes_text_frame.text = chr(10).join(lines)


def vocal_why(prs):
    """Why the voice can be found at all: it plays the same in both speakers.
    Then why not by frequency, and how the three methods compare on one song."""
    d = vocal_data()["parts"]
    sl = new_slide(prs)
    header(sl, "ทำไมถึงตัดเสียงร้องออกจากเพลงได้", "vocal cut · phantom center, not mid frequency")

    lw, ch = 6.30, 4.90
    rect(sl, MX, BODY_Y - 0.12, lw, ch, fill=WHITE, line=LINE, radius=0.16)
    text(sl, MX + 0.28, BODY_Y + 0.02, lw - 0.5, 0.32,
         "1 · เสียงร้องอยู่กลางภาพสเตอริโอ (Phantom Center)", size=15, bold=True, color=INK)
    pic(sl, "v5b_why_stage.png", MX + 0.12, BODY_Y + 0.36, w=6.06)

    x = MX + lw + 0.24
    w = SW - MX - x
    h1 = 2.28
    rect(sl, x, BODY_Y - 0.12, w, h1, fill=WHITE, line=LINE, radius=0.16)
    text(sl, x + 0.24, BODY_Y + 0.02, w - 0.4, 0.32,
         "2 · แยกด้วยความถี่ไม่ได้ เพราะอยู่ย่านเดียวกัน", size=15, bold=True, color=INK)
    pic(sl, "v5b_why_band.png", x + 0.14, BODY_Y + 0.44, w=w - 0.28)

    y2 = BODY_Y - 0.12 + h1 + 0.20
    h2 = ch - h1 - 0.20
    rect(sl, x, y2, w, h2, fill=WHITE, line=LINE, radius=0.16)
    text(sl, x + 0.24, y2 + 0.13, w - 0.4, 0.32,
         "3 · เทียบ 3 วิธี กับเพลงเดียวกัน", size=15, bold=True, color=INK)
    cols = [("voice", "เสียงร้อง"), ("guitar", "กีตาร์"), ("keys", "คีย์บอร์ด"), ("bass", "เบส")]
    rows = [("ตัดย่านความถี่", "band_cut_db"), ("ซ้ายลบขวา", "l_minus_r_db"),
            ("วิธีที่ใช้", "ours_db")]
    x0, cw = x + 1.64, (w - 1.76) / 4
    for k, (_key, lab) in enumerate(cols):
        text(sl, x0 + k * cw, y2 + 0.54, cw, 0.28, lab, size=11.5, bold=True,
             color=WARM if k == 0 else TEAL, align=PP_ALIGN.CENTER)
    for r, (lab, field) in enumerate(rows):
        y = y2 + 0.86 + r * 0.37
        ours = r == 2
        if ours:
            rect(sl, x + 0.12, y - 0.02, w - 0.24, 0.36, fill=PRI_S, radius=0.08)
        text(sl, x + 0.24, y, 1.45, 0.32, lab, size=12.5, bold=True,
             color=PRI if ours else INK, anchor=MSO_ANCHOR.MIDDLE)
        for k, (key, _lab) in enumerate(cols):
            v = d[key][field]
            bad = k > 0 and v <= -6.0
            text(sl, x0 + k * cw, y, cw, 0.32, db(v), size=12.5, bold=ours or bad,
                 color=RED if bad else INK, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    text(sl, x + 0.24, y2 + 2.02, w - 0.4, 0.28,
         "หน่วย dB · แดงคือดนตรีเสียเกินเกณฑ์ 6 dB", size=11, color=MUTED)
    footnote(sl, "เพลงทดสอบที่สร้างขึ้นเอง แยกเสียงแต่ละชิ้นไว้ จึงวัดได้ว่าแต่ละชิ้นหายไปเท่าไร · "
                 "คำนวณบนคอมด้วยค่าตั้งเดียวกับบอร์ด")
    speak(sl, [
        "ตอนมิกซ์เพลง เสียงร้องมักถูกวางไว้ตรงกลาง แปลว่าลำโพงซ้ายและขวาเล่นเสียงร้องเหมือนกันทุกจุด "
        "ส่วนกีตาร์กับคีย์บอร์ดถูกวางเอียงไปข้างหนึ่ง จึงดังไม่เท่ากัน ดูได้จากคลื่นด้านล่าง",
        "ถ้าตัดด้วยความถี่ กีตาร์จะหายไปด้วย เพราะใช้ย่านเดียวกับเสียงร้อง",
        "ถ้าเอาซ้ายลบขวาทั้งเพลง เสียงร้องหายหมดจริง แต่เบสที่อยู่กลางก็หายหมดด้วย และเพลงกลายเป็นโมโน",
        "วิธีที่ใช้จึงดูทีละย่านความถี่ว่าซ้ายกับขวาเหมือนกันแค่ไหน แล้วลบเฉพาะส่วนที่เหมือน "
        "เสียงร้องเหลืออยู่บ้าง แต่ดนตรีเสียไม่เกิน 1.5 dB",
        "",
        "ถ้าถามว่า ทำไมลดได้แค่ 5.9 dB ทั้งที่ทดสอบได้ 70 dB",
        "70 dB วัดจากเสียงไซน์ที่อยู่กลางอย่างเดียว ในเพลงมีดนตรีซ้อนอยู่ในย่านเดียวกัน "
        "ระบบจึงลบน้อยลงเพื่อไม่ให้ดนตรีเสีย และเราเลือกค่านี้จากการฟังเทียบบนบอร์ด",
        "",
        "ถ้าถามว่า เพลงโมโนใช้ได้ไหม",
        "ใช้ไม่ได้ เพราะทุกเสียงอยู่กลางหมด ระบบแยกไม่ออกว่าเสียงไหนคือเสียงร้อง",
    ])
    return sl


def vocal_steps(prs):
    """The cut as a numbered flow, in the order the examiners asked for:
    input L/R, the principle (centre = same amplitude and phase), the
    processing, and the output.  Every mini plot is a real trace from the
    test song through the production settings (v5b_flow_signals.py)."""
    sl = new_slide(prs)
    header(sl, "ขั้นตอนการตัดเสียงร้อง · Step by Step", "vocal cut · processing flow")

    by = BODY_Y - 0.14
    rect(sl, MX, by, CW, 0.52, fill=WARM_S, radius=0.12)
    text(sl, MX + 0.26, by, CW - 0.5, 0.52,
         [[("สิ่งที่ตัดคือ Center-Panned Signal (Phantom Center) ในมิติสเตอริโอ  ", True, INK, 14),
           ("ไม่ใช่ความถี่ช่วงกลางของ 20 Hz – 20 kHz", True, RED, 14)]],
         anchor=MSO_ANCHOR.MIDDLE)

    steps = [
        ("สัญญาณอินพุต", PRI,
         "รับเพลงสเตอริโอ แยกช่องซ้าย L และขวา R · ตัดช่วงละ 23 ms แล้ว FFT เป็น 513 ย่านความถี่",
         "L(f),  R(f)", "v5b_flow_1.png"),
        ("หลักการแยกแยะ", WARM,
         "เสียงร้องนำมิกซ์ไว้กลาง: L กับ R เท่ากันทั้งแอมพลิจูดและเฟส · ดนตรีแพนซ้าย-ขวา: ไม่เท่ากัน",
         "s = 2·Re(L·R*) / (|L|² + |R|²)", "v5b_flow_2.png"),
        ("การประมวลผล", TEAL,
         "ส่วนที่เหมือนกันทั้งสองฝั่ง M ถูกสกัดออกตามคะแนน w (0–1) ของแต่ละย่าน",
         "L' = L − w·M ,  M = (L+R)/2", "v5b_flow_3.png"),
        ("ผลลัพธ์", DEEP,
         "เหลือดนตรีด้านข้างเป็นสเตอริโอ · แปลงกลับและต่อช่วง ทุก 11.6 ms",
         "ร้อง −5.9 · กีตาร์ −1.0 dB", "v5b_flow_4.png"),
    ]
    gap = 0.26
    cw = (CW - gap * 3) / 4
    top = by + 0.52 + 0.18
    ch = BODY_B - top
    for k, (title, col, body_, formula, img) in enumerate(steps):
        x = MX + k * (cw + gap)
        rect(sl, x, top, cw, ch, fill=WHITE, line=LINE, radius=0.14)
        rect(sl, x + 0.16, top + 0.16, 0.38, 0.38, fill=col, radius=0.19)
        text(sl, x + 0.16, top + 0.16, 0.38, 0.38, str(k + 1), size=13, bold=True, color=WHITE,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        text(sl, x + 0.64, top + 0.16, cw - 0.74, 0.38, title, size=14, bold=True, color=INK,
             anchor=MSO_ANCHOR.MIDDLE)
        text(sl, x + 0.18, top + 0.68, cw - 0.34, 0.95, body_, size=11, color=BODY,
             line_spacing=1.22)
        rect(sl, x + 0.16, top + 1.66, cw - 0.32, 0.40, fill=CANVAS, line=LINE, radius=0.08)
        text(sl, x + 0.16, top + 1.66, cw - 0.32, 0.40, formula, size=11, bold=True, color=col,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        pic(sl, img, x + 0.14, top + 2.18, w=cw - 0.28)
        if k < 3:
            text(sl, x + cw, top + 0.12, gap, 0.44, "›", size=20, bold=True, color=MUTED,
                 align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    footnote(sl, "กราฟทุกช่องเป็นสัญญาณช่วง 40 ms ของเพลงทดสอบสังเคราะห์ ผ่านค่าตั้งเดียวกับบอร์ด · "
                 "ส่วนที่ถูกสกัดออกสัมพันธ์กับเสียงร้องต้นฉบับ r = 0.85")
    speak(sl, [
        "• ย้ำก่อน: ตัด Phantom Center = สัญญาณที่แพนไว้กลางในมิติสเตอริโอ ไม่ใช่ความถี่ช่วงกลาง",
        "• 1 อินพุต: สเตอริโอจากบลูทูธ แยก L R · ตัดช่วง 1024 ตัวอย่าง = 23 ms · FFT 513 ย่าน",
        "• 2 หลักการ: เสียงร้องนำ L = R ทั้งแอมพลิจูดและเฟส (กราฟส้มทับกันสนิท) · กีตาร์ L ดังกว่า R",
        "  s = 2Re(LR*)/(|L|²+|R|²) → 1 เมื่อ L = R · → 0 เมื่อดังต่างกันหรือกลับเฟส",
        "• 3 ประมวลผล: M = (L+R)/2 คือส่วนที่เหมือนกัน · ลบ w·M ออกจากทั้งสองช่อง",
        "  กราฟส้มคือที่ถูกสกัดออก เทียบกับเสียงร้องจริง สัมพันธ์ r = 0.85",
        "• 4 ผลลัพธ์: ยังเป็นสเตอริโอ · ช้าลง 11.6 ms · เสียงร้อง −5.9 dB กีตาร์ −1.0 คีย์ −1.5",
    ])
    return sl


def vocal_how(prs):
    """The three steps beside the same 23 ms of the song going through them."""
    f = vocal_data()["frame"]
    V, S = f["voice"], f["side"]
    sl = new_slide(prs)
    header(sl, "ระบบรู้ได้อย่างไรว่าต้องลบตรงไหน", "vocal cut · how it decides")

    top, rh, gap = BODY_Y - 0.12, 1.54, 0.14
    fx = MX + 4.46
    steps = [
        ("แยกเสียงเป็นย่านความถี่",
         "ตัดเพลงเป็นช่วงสั้น 23 ms แล้วแยกเป็น 513 ย่าน จากนั้นวัดว่าแต่ละย่าน "
         "ลำโพงซ้ายและขวาดังเท่าไร", PRI),
        ("คะแนน Phantom Center",
         "ซ้ายกับขวาเท่ากัน ได้เกือบ 1\nดังต่างกันมาก ได้เกือบ 0", WARM),
        ("ลบตามคะแนน",
         "คะแนนสูงลบมาก คะแนนต่ำแทบไม่ลบ แล้วต่อทุกช่วงกลับเป็นเพลง "
         "ช้าลง 11.6 ms", TEAL),
    ]
    for i, (head, desc, col) in enumerate(steps):
        y = top + i * (rh + gap)
        rect(sl, MX, y, CW, rh, fill=WHITE, line=LINE, radius=0.16)
        oval(sl, MX + 0.24, y + 0.22, 0.42, col)
        text(sl, MX + 0.24, y + 0.22, 0.42, 0.42, str(i + 1), size=15, bold=True, color=WHITE,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.0)
        text(sl, MX + 0.80, y + 0.24, 3.5, 0.40, head, size=15.5, bold=True, color=INK)
        text(sl, MX + 0.80, y + 0.64, 3.45, 0.86, desc.split(chr(10)), size=12, color=BODY,
             line_spacing=1.22)
        pic(sl, "v5b_how_%d.png" % (i + 1), fx, y + 0.07, w=7.10)
    footnote(sl, "ตัวอย่าง 1 ช่วง ที่วินาที %.2f ของเพลงทดสอบ · คำนวณด้วยค่าตั้งเดียวกับบอร์ด · "
                 "สูตรเต็มอยู่หน้า Backup" % f["t"])
    speak(sl, [
        "ภาพขวาคือเสียงช่วงเดียวกัน 23 มิลลิวินาที ผ่านสามขั้นจากบนลงล่าง",
        "แถบสีส้มที่ %d เฮิรตซ์คือเสียงร้อง ซ้าย %d ขวา %d เกือบเท่ากัน ได้คะแนน %.2f "
        "หลังลบเหลือ %d กับ %d" % (V["hz"], V["L"], V["R"], V["w"], V["L2"], V["R2"]),
        "แถบสีเขียวที่ %d เฮิรตซ์คือคีย์บอร์ด ซ้าย %d ขวา %d ต่างกันมาก ได้คะแนน %.2f "
        "หลังลบเหลือ %d กับ %d แทบไม่เปลี่ยน" % (S["hz"], S["L"], S["R"], S["w"], S["L2"], S["R2"]),
        "ทำแบบนี้ทุก 11.6 มิลลิวินาทีตลอดเพลง",
        "",
        "ถ้าถามว่า รู้ได้อย่างไรว่าแถบไหนเป็นเสียงอะไร",
        "เพลงทดสอบแยกเสียงแต่ละชิ้นไว้ ตรวจแล้วย่านส้มเป็นเสียงร้อง %d %% ย่านเขียวเป็นคีย์บอร์ด %d %%"
        % (V["share_pct"]["voice"], S["share_pct"]["keys"]),
        "",
        "ถ้าถามว่า ทำไมทำเฉพาะ 250 ถึง 5000 เฮิรตซ์",
        "เพราะเบสกับกลองเตะก็อยู่ตรงกลางเหมือนเสียงร้อง ถ้าไม่จำกัดย่าน สองเสียงนี้จะหายไปด้วย",
    ])
    return sl


def vocal_theory_detail(prs):
    """Backup: the signal chain with its formulas, as a flow.

    The rehearsal feedback: stop saying "the middle frequencies" -- listeners
    hear 20 Hz to 20 kHz and assume the middle of that.  What is removed is the
    centre of the stereo image, the phantom centre, so the title says it and the
    flow shows the one formula that does it.
    """
    sl = new_slide(prs)
    header(sl, "การตัด Phantom Center · ขั้นตอนและสูตร", "backup · vocal cut")
    rect(sl, MX, BODY_Y, CW, 3.18, fill=WHITE, line=LINE, radius=0.16)
    pic(sl, "v5b_vocal_flow.png", MX + 0.20, BODY_Y + 0.14, w=CW - 0.40)

    y2 = BODY_Y + 3.38
    w = (CW - 2 * 0.30) / 3
    cards = [
        ("ทำไมตัดด้วยย่านความถี่ไม่ได้",
         "เสียงร้อง 85–255 Hz และฮาร์มอนิกถึง ~10 kHz ทับย่านเดียวกับกีตาร์ เปียโน สแนร์", WARM),
        ("Phantom Center คืออะไร",
         "เสียงที่ L กับ R ดังเท่ากันและเฟสตรงกัน หูจึงได้ยินว่าอยู่ตรงกลาง", PRI),
        ("root-Hann คืออะไร",
         "เฟดเข้าเฟดออกของแต่ละช่วงเสียง คูณก่อน FFT และหลังแปลงกลับ ให้ต่อกันเนียน", TEAL),
    ]
    for i, (head, body_, accent) in enumerate(cards):
        x = MX + i * (w + 0.30)
        rect(sl, x, y2, w, 1.40, fill=WHITE, line=LINE, radius=0.15)
        rect(sl, x, y2, 0.10, 1.40, fill=accent, radius=0.05)
        text(sl, x + 0.30, y2 + 0.18, w - 0.45, 0.30, head, size=13.5, bold=True, color=INK)
        text(sl, x + 0.30, y2 + 0.56, w - 0.45, 0.78, body_, size=11.5, color=BODY,
             line_spacing=1.25)
    footnote(sl, "นี่คือโหมด HQ · หลักการเดียวกับงานของ Avendano [6] และ Avendano & Jot [7] "
                 "ที่เทียบ L กับ R ทีละย่านในโดเมนความถี่")
    return sl


def fixes(prs):
    """Main deck: four problems, each in a few words -- what happened, the number
    before and after, why, and what fixed it.  fixes_detail has the full story."""
    sl = new_slide(prs)
    header(sl, "ปัญหาและแนวทางการแก้ไข", "problems and how they were solved", WARM)
    c1, w1 = MX + 0.42, 3.50
    c2, w2 = MX + 4.10, 3.50
    c3, w3 = MX + 7.80, CW - 8.10
    for x, w, lab in ((c1, w1, "ปัญหาที่พบ"), (c2, w2, "สาเหตุ"), (c3, w3, "แก้โดย")):
        text(sl, x, BODY_Y, w, 0.26, lab, size=11, bold=True, color=MUTED, spacing=1.3)
    rows = [
        ("ไฟตกเมื่อเร่งเสียงดัง", "6 → 0 ครั้ง",
         "ลำโพงกระชากไฟ บอร์ดรีเซ็ต", "แยกสายไฟภาคขยายออกจากบอร์ด", WARM),
        ("เสียงขาดขณะเล่นเพลง", "101 → 8 ครั้ง",
         "ไม่มีเสียงสำรองในบัฟเฟอร์", "สะสมเสียง 150 ms ก่อนเริ่มเล่น", PRI),
        ("ดนตรีหายไปกับเสียงร้อง", "กีตาร์ −3.2 → −1.0 dB",
         "ดนตรีที่อยู่ใกล้กลางถูกตัดด้วย", "ตัดเฉพาะเสียงที่อยู่กลางชัด ๆ", TEAL),
        ("เสียงขาดเมื่อเปิดไฟกีตาร์", "ได้ยิน → 0 ครั้ง",
         "เพลงกับไฟแย่งวิทยุตัวเดียวกัน", "ให้ไฟใช้วิทยุน้อยลง", PRI),
    ]
    top = BODY_Y + 0.36
    rh, gapy = 1.02, 0.12
    for i, (title, badge, cause, fix, accent) in enumerate(rows):
        y = top + i * (rh + gapy)
        rect(sl, MX, y, CW, rh, fill=WHITE, line=LINE, radius=0.15)
        rect(sl, MX, y, 0.10, rh, fill=accent, radius=0.05)
        text(sl, c1, y + 0.14, w1, 0.40, title, size=15, bold=True, color=INK)
        text(sl, c1, y + 0.56, w1, 0.34, badge, size=14, bold=True, color=accent)
        text(sl, c2, y, w2, rh, cause, size=14, color=BODY, anchor=MSO_ANCHOR.MIDDLE)
        text(sl, c3, y, w3, rh, fix, size=14, color=INK, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    footnote(sl, "ไฟตกและเสียงขาดนับด้วยตัวนับในเฟิร์มแวร์ · กีตาร์คำนวณจากแบบจำลอง · "
                 "สาเหตุที่วัดได้และตัวเลขละเอียดอยู่ในหน้า Backup")
    return sl


def fixes_detail(prs):
    """ปัญหาและแนวทางการแก้ไข -- three problems, each with the measurement that
    found it and the change that answered it.  Named as the rehearsal asked, so
    the page ends on what was done rather than on what went wrong."""
    sl = new_slide(prs)
    header(sl, "ปัญหาและการแก้ไข · รายละเอียด", "backup · problems", WARM)

    c1, w1 = MX + 0.42, 2.92
    c2, w2 = MX + 3.62, 3.44
    c3, w3 = MX + 7.34, CW - 7.76
    heads = [(c1, w1, "ปัญหาที่พบ"), (c2, w2, "สาเหตุที่วัดได้"),
             (c3, w3, "แนวทางแก้ไขและผล")]
    for x, w, lab in heads:
        text(sl, x, BODY_Y, w, 0.26, lab, size=11, bold=True, color=MUTED, spacing=1.3)

    rows = [
        ("ไฟตกเมื่อเร่งเสียงดัง", "6 → 0 ครั้ง",
         "ESP32 กับภาคขยายใช้รางไฟ 5 V เส้นเดียวกัน จังหวะเบสทำให้ภาคขยาย "
         "กระชากกระแส แรงดันตกต่ำกว่า 2.43 V บอร์ดจึงรีเซ็ตตัวเอง นับได้ 6 ครั้ง",
         "แยกเส้นทางไฟของภาคขยายออกจากบอร์ด เหลือ 0 ครั้ง  ข้อเสนอแนะคือวัดกระแส "
         "ขณะเร่งสุดจริง เพื่อเลือกโมดูลจ่ายไฟและตัวเก็บประจุให้พอ", WARM),
        ("เสียงขาดขณะสตรีมเพลง", "101 → 8 ครั้ง",
         "เดาผิดสองรอบ ปิด BLE แล้วแย่ลง 77 → 84 ครั้ง  ตัวจริงคือบัฟเฟอร์ไม่มี "
         "กันชน เล่นออกเร็วเท่าที่รับเข้า เหลือเสียงสำรองเพียง 0–11 ms จาก 185 ms",
         "สะสมเสียงก่อนเริ่มเล่น 150 ms เหลือ 8 · 300 ms เหลือ 2 ครั้งต่อ 40 วินาที  "
         "หลังใส่จอ RAM ไม่พอ ตอนนี้ใช้ 150 ms กับบัฟเฟอร์ 40 KB ยังไม่ได้วัดซ้ำ", PRI),
        ("ดนตรีหายไปพร้อมเสียงร้อง", "กีตาร์ −3.2 → −1.0 dB",
         "ย่านที่เสียงร้องกับเครื่องดนตรีอยู่ร่วมกันถูกนับว่าอยู่กลางไปด้วย "
         "กีตาร์และคีย์ที่แพนไว้นิดเดียวจึงหายไปพร้อมเสียงร้อง",
         "เปิดตัวตรวจที่สอง กลางดังกว่าข้าง และตั้งพื้น 20 % กีตาร์ −3.2 → −1.0 "
         "คีย์ −3.5 → −1.5 dB แลกกับเสียงร้องที่ลดน้อยลง −12.6 → −5.9 dB", TEAL),
    ]
    top = BODY_Y + 0.34
    rh, gapy = 1.44, 0.12
    for i, (title, badge, cause, fix, accent) in enumerate(rows):
        y = top + i * (rh + gapy)
        rect(sl, MX, y, CW, rh, fill=WHITE, line=LINE, radius=0.15)
        rect(sl, MX, y, 0.10, rh, fill=accent, radius=0.05)
        text(sl, c1, y + 0.24, w1, 0.56, title, size=14.5, bold=True, color=INK,
             line_spacing=1.20)
        text(sl, c1, y + 0.76, w1, 0.30, badge, size=13, bold=True, color=accent)
        text(sl, c2, y + 0.16, w2, rh - 0.32, cause, size=11.5, color=BODY,
             anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.26)
        text(sl, c3, y + 0.16, w3, rh - 0.32, fix, size=11.5, color=BODY,
             anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.26)
    footnote(sl, "ไฟตกและเสียงขาดนับด้วยตัวนับในเฟิร์มแวร์ หน้าต่างละ 40 วินาที "
                 "วัดก่อนและหลังแก้ด้วยวิธีเดียวกัน ไม่ได้ตัดสินด้วยการฟัง")
    return sl


def touch_ui(prs):
    """The touch screen that replaced the five buttons (30 Nov - 1 Dec)."""
    sl = new_slide(prs)
    header(sl, "หน้าจอสัมผัสที่ตัวเครื่อง", "touch screen")
    img_w = CW
    img_h = img_w * 528 / 2680
    top = BODY_Y + 0.02
    pic(sl, "v5b_touch_ui.png", MX, top, w=img_w)
    caps = [
        ("PLAY", "ชื่อเพลงและศิลปิน · เล่น หยุด ข้ามเพลง · ระดับเสียง"),
        ("EQ", "ลากปรับเสียง 7 ย่าน · เลือกพรีเซ็ต"),
        ("KARAOKE", "ตัดเสียงร้อง หรือเหลือแต่เสียงร้อง"),
        ("LIGHT", "เปิดไฟกีตาร์ · เลือกรูปแบบไฟ"),
    ]
    cy = top + img_h + 0.10
    for i, (k, v) in enumerate(caps):
        x = MX + (24 + i * 664) / 2680 * img_w
        w = 640 / 2680 * img_w
        text(sl, x, cy, w, 0.30, k, size=12.5, bold=True, color=PRI)
        text(sl, x, cy + 0.32, w, 0.66, v, size=12.5, color=BODY, line_spacing=1.2)
    sy = cy + 1.06
    rect(sl, MX, sy, CW, 0.78, fill=PRI_S, radius=0.15)
    text(sl, MX + 0.4, sy, CW - 0.8, 0.78,
         "ทุกอย่างสั่งจากจอได้ ไม่ต้องมีปุ่มกด  ·  ค่าที่ปรับบันทึกเอง",
         size=15, bold=True, color=INK, anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.25)
    footnote(sl, "จอ 2.8 นิ้ว 320 × 240 จุด · ภาพวาดจากพิกัดเดียวกับเฟิร์มแวร์")
    return sl


def ram_backup(prs):
    """RAM ran out while an iPhone connected, after the screen went in (1 Dec)."""
    return problems(prs, "หน่วยความจำหมดตอนต่อ iPhone", "backup · RAM", [
        ("อาการหลังใส่จอ",
         "กดเล่น/หยุดบนจอแล้ว iPhone ไม่ตอบ  ปรับเสียงที่ iPhone แล้วจอไม่เปลี่ยน  "
         "เตือนว่าต้นทางเงียบ 12 ครั้งใน 5 นาที", WARM),
        ("ต้นเหตุจาก log ของสแตกบลูทูธ",
         "ตอนต่อ iPhone หน่วยความจำเหลือ 3 KB  บัฟเฟอร์ SDP 4 KB จองไม่ได้ "
         "ช่องควบคุมเพลง (AVRC) จึงไม่เคยเปิด", WARM),
        ("สิ่งที่แก้",
         "บัฟเฟอร์เสียง 64 → 40 KB  สะสมก่อนเล่น 300 → 150 ms  "
         "แถบวาดจอ 16 → 8 แถว  คืนได้ราว 29 KB", PRI),
        ("ผลที่วัดได้",
         "ต่ำสุด 3 → 25.8 KB  ตอนบูต 45.6 → 69.6 KB  เล่น/หยุด ระดับเสียง ชื่อเพลงทำงาน  "
         "เตือนต้นทางเงียบ 0 ครั้งใน 2.5 นาที", TEAL),
    ], "ค่าต่ำสุดอ่านจากคำสั่ง INFO (heap ต่ำสุดตั้งแต่บูต) ขณะต่อ iPhone เล่นเพลง · "
       "log ของสแตกเปิดเฉพาะเฟิร์มแวร์รุ่นตรวจสอบ เพราะกิน RAM")


def techniques(prs):
    """Where this sits among the techniques in the literature.

    The earlier version ranked machines by price with nothing to back it, which
    the mentor rightly threw out.  This one compares techniques, each row cites
    where it is described, and the price question is answered by saying there
    is no source that ties a technique to a price.
    """
    sl = new_slide(prs)
    header(sl, "เทคนิคตัดเสียงร้องที่มีในงานอ้างอิง", "backup · where this sits")
    tiers = [
        ("ลบ L − R ตรง ๆ", "โดเมนเวลา",
         "เบสและกลองที่อยู่กลางหายด้วย ผลลัพธ์เป็นโมโน ต้องเป็นสเตอริโอแท้", "[9] [10]", MUTED, False),
        ("ลบ Phantom Center เฉพาะย่าน", "โดเมนเวลา + ตัวกรอง",
         "กำหนดย่านเสียงร้องได้ ดนตรีนอกย่านรอด ในย่านยังหายด้วย", "[9]", MUTED, False),
        ("ตัดสินทีละย่านด้วย STFT", "โดเมนความถี่",
         "เทียบ L กับ R ทุกย่านทุกหน้าต่าง ตัดเฉพาะส่วนที่อยู่กลาง ภาพสเตอริโอยังอยู่",
         "[6] [7] [8]", TEAL, True),
        ("โครงข่ายประสาทเทียม", "เรียนรู้จากเพลงที่แยกส่วนไว้",
         "ใกล้ระดับดีที่สุดบนชุดทดสอบ musdb18 แต่ต้องใช้ GPU รันบน ESP32 ไม่ได้", "[11]", MUTED, False),
    ]
    top = BODY_Y
    rh, gapy = 0.98, 0.14
    for i, (name, domain, desc, cite, accent, ours) in enumerate(tiers):
        y = top + i * (rh + gapy)
        rect(sl, MX, y, CW, rh, fill=TEAL_S if ours else WHITE,
             line=accent if ours else LINE, radius=0.14, lw=1.8 if ours else 1.0)
        text(sl, MX + 0.36, y, 3.30, rh, [[(name, True, INK, 14)], [(domain, False, MUTED, 11)]],
             anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.2)
        text(sl, MX + 3.85, y, 6.10, rh, desc, size=12, color=BODY,
             anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.28)
        text(sl, MX + CW - 1.55, y, 1.25, rh, cite, size=12, bold=True,
             color=TEAL if ours else MUTED, align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)
        if ours:
            pill(sl, MX + 2.72, y + 0.34, 0.95, "ระบบนี้", color=TEAL, size=11, h=0.30)
    footnote(sl, "ไม่ได้เทียบราคา เพราะไม่มีแหล่งข้อมูลที่ตรวจสอบได้ว่าเครื่องรุ่นใดใช้เทคนิคใด · "
                 "เลขในวงเล็บตรงกับเอกสารอ้างอิงในเล่มรายงาน")
    return sl


def preset_slide(prs):
    """Every preset's shape, and its specification against what the board does.

    The rehearsal asked for the character of each preset and a check that the
    hardware matches the specification.  The curves come from the filter design
    (eq_model.py, checked against the board's own design to 0.009 dB); the right
    column is EQ TEST on the board, nine frequencies per preset.
    """
    sl = new_slide(prs)
    header(sl, "พรีเซ็ตทั้งเจ็ดแบบ · สเปกเทียบกับที่บอร์ดทำได้จริง", "eq presets")
    pw = 6.30
    rect(sl, MX, BODY_Y, pw, 4.78, fill=WHITE, line=LINE, radius=0.16)
    pic(sl, "v5b_sweep_presets.png", MX + 0.22, BODY_Y + 0.22, w=pw - 0.44)

    x = MX + pw + 0.30
    rows = [["พรีเซ็ต", "ลักษณะเสียง", "คลาดจากสเปก"],
            ["FLAT", "ราบ ไม่ปรับอะไร", "0.000 dB"],
            ["POP", "ยกทุ้มและแหลมเล็กน้อย ลดกลาง", "0.000 dB"],
            ["ROCK", "ยกทุ้มและแหลมชัด กลางยุบ รูปตัว V", "0.000 dB"],
            ["JAZZ", "อุ่น ยกทุ้มถึงกลาง ไม่ยกแหลมบนสุด", "0.010 dB"],
            ["ACOUSTIC", "ยก 1.6–3.2 kHz ให้เสียงสายชัด", "0.000 dB"],
            ["VOCAL", "ลดทุ้ม ยก 800–1600 Hz ให้เสียงร้องเด่น", "0.000 dB"],
            ["BASS", "ยกทุ้ม 100–400 Hz สูงสุด +8 dB", "0.000 dB"]]
    shape = sl.shapes.add_table(len(rows), 3, Inches(x), Inches(BODY_Y),
                                Inches(SW - MX - x), Inches(3.72))
    tbl = shape.table
    tbl.first_row = True
    tbl.horz_banding = False
    widths = [1.12, 2.89, 1.12]
    for i, ww in enumerate(widths):
        tbl.columns[i].width = Inches(ww)
    for r, vals in enumerate(rows):
        tbl.rows[r].height = Inches(3.72 / len(rows))
        for c, val in enumerate(vals):
            cell = tbl.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = (DEEP if r == 0 else
                                        (WHITE if r % 2 else RGBColor(0xF2, 0xF6, 0xFB)))
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Inches(0.10)
            cell.margin_right = Inches(0.08)
            tf = cell.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.RIGHT if c == 2 else PP_ALIGN.LEFT
            p.line_spacing = 1.1
            run = p.add_run()
            run.text = val
            _style(run, 11.5 if r else 12, r == 0 or c == 0,
                   WHITE if r == 0 else (INK if c == 0 else BODY))
    text(sl, x, BODY_Y + 3.86, SW - MX - x, 0.9,
         "คอลัมน์ขวาคือคำสั่ง EQ TEST บนบอร์ด ป้อนไซน์ 9 ความถี่ต่อพรีเซ็ต "
         "รวม 63 จุด เกณฑ์ไม่เกิน 0.15 dB · ผ่านทั้งหมด",
         size=11, color=MUTED, line_spacing=1.28)
    footnote(sl, "เส้นในกราฟคือสเปกจากการออกแบบตัวกรอง · จุดคือค่าที่บอร์ดวัดเองด้วย EQ SWEEP "
                 "ซึ่งวัดไว้แล้วสองพรีเซ็ต ที่เหลือรอวัดเพิ่ม")
    return sl


def vocal_signals(prs):
    """The signal at each stage, in time and in frequency, plus how much of each
    part of the mix survived.  Drawn from sep_mirror.py, which gives the board's
    own SEPTEST figures to the hundredth of a dB."""
    sl = new_slide(prs)
    header(sl, "สัญญาณสามขั้น · ก่อนตัด ส่วนที่ถูกตัด หลังตัด", "time and frequency domain")
    pw = 7.55
    rect(sl, MX, BODY_Y, pw, 4.78, fill=WHITE, line=LINE, radius=0.16)
    pic(sl, "v5b_vocal_stages.png", MX + 0.18, BODY_Y + 0.14, h=4.50)

    x = MX + pw + 0.30
    w = SW - MX - x
    rect(sl, x, BODY_Y, w, 4.78, fill=WHITE, line=LINE, radius=0.16)
    text(sl, x + 0.30, BODY_Y + 0.22, w - 0.60, 0.30, "แต่ละส่วนของเพลงเหลือเท่าไร",
         size=13.5, bold=True, color=INK)
    parts = [("เสียงร้อง (แพนกลาง)", "−5.9 dB", WARM),
             ("เสียงก้อง (กระจาย)", "−1.3 dB", MUTED),
             ("กีตาร์ (แพนซ้าย)", "−1.0 dB", TEAL),
             ("คีย์บอร์ด (แพนขวา)", "−1.5 dB", TEAL),
             ("เบส (แพนกลาง ใต้ 250 Hz)", "−0.05 dB", MUTED),
             ("กลองเตะ (แพนกลาง)", "−0.01 dB", MUTED),
             ("ไฮแฮท (สูงกว่า 5 kHz)", "−0.05 dB", MUTED)]
    for i, (name, val, accent) in enumerate(parts):
        y = BODY_Y + 0.72 + i * 0.46
        text(sl, x + 0.30, y, w - 1.55, 0.36, name, size=11.5, color=BODY,
             anchor=MSO_ANCHOR.MIDDLE)
        text(sl, x + w - 1.30, y, 1.0, 0.36, val, size=12.5, bold=True, color=accent,
             align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE)
    text(sl, x + 0.30, BODY_Y + 4.02, w - 0.60, 0.66,
         "เบส กลอง ไฮแฮท แทบไม่เปลี่ยน เพราะอยู่นอกย่าน 250–5000 Hz",
         size=10.5, color=MUTED, line_spacing=1.25)
    footnote(sl, "แบบจำลองให้ผล SEPTEST −69.71 / −72.50 / −90.62 dB เทียบบอร์ด −69.71 / −72.39 / "
                 "−90.67 · เพลงทดสอบสังเคราะห์ที่แยกแต่ละส่วนไว้")
    return sl


def vocal_tradeoff(prs):
    """Why the voice only drops 5.9 dB: the setting is a point on a curve."""
    sl = new_slide(prs)
    header(sl, "ตัดเสียงร้องให้ลึก แลกกับดนตรีที่หายไป", "the trade-off")
    pw = 6.50
    rect(sl, MX, BODY_Y, pw, 4.78, fill=WHITE, line=LINE, radius=0.16)
    pic(sl, "v5b_vocal_tradeoff.png", MX + 0.25, BODY_Y + 0.25, w=pw - 0.50)

    x = MX + pw + 0.30
    w = SW - MX - x
    rows = [["ค่าตั้ง", "เสียงร้อง", "กีตาร์", "คีย์"],
            ["ก่อน 26 ต.ค.", "−12.6", "−3.2", "−3.5"],
            ["ที่ใช้จริง", "−5.9", "−1.0", "−1.5"]]
    shape = sl.shapes.add_table(3, 4, Inches(x), Inches(BODY_Y), Inches(w), Inches(1.40))
    tbl = shape.table
    tbl.first_row = True
    tbl.horz_banding = False
    for i, ww in enumerate([1.55, 1.15, 0.95, w - 3.65]):
        tbl.columns[i].width = Inches(ww)
    for r, vals in enumerate(rows):
        tbl.rows[r].height = Inches(1.40 / 3)
        for c, val in enumerate(vals):
            cell = tbl.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = DEEP if r == 0 else (WHITE if r == 1 else PRI_S)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Inches(0.10)
            p = cell.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if c == 0 else PP_ALIGN.CENTER
            run = p.add_run()
            run.text = val
            _style(run, 12, r == 0 or c == 0 or r == 2, WHITE if r == 0 else INK)
    text(sl, x, BODY_Y + 1.52, w, 0.24, "หน่วย dB · ค่าลบคือส่วนที่หายไป",
         size=10, color=MUTED)
    label_rows(sl, x, BODY_Y + 2.00, w, 2.70, [
        ("ทำไมเลือกค่านี้", "ฟังเทียบสี่ค่าบนบอร์ดเมื่อ 26 ต.ค. ค่าเดิมเสียงร้องหายจริง "
                          "แต่ดนตรีแบนจนฟังแย่กว่าเสียงร้องที่เหลืออยู่"),
        ("ได้อะไร", "ดนตรีที่แพนไว้เสียหายน้อยลงราว 2 dB"),
        ("เสียอะไร", "เสียงร้องลดน้อยลงจาก −12.6 เหลือ −5.9 dB"),
    ], size=11.5)
    footnote(sl, "ค่าตั้งทั้งหมดอ่านจากบรรทัดสถานะของบอร์ดใน log วันที่ 19 ต.ค. และ 2 พ.ย. · "
                 "วัดด้วยแบบจำลองเดียวกัน เพลงเดียวกัน")
    return sl


def led_concept(prs):
    """How the music would drive the guitar's lights -- a visualiser, not a
    transcriber.  The mentor fixed the scope: no pitch or chord detection."""
    sl = new_slide(prs)
    header(sl, "รูปแบบไฟบนคอกีตาร์", "audio visualizer")
    pw = 7.40
    rect(sl, MX, BODY_Y, pw, 4.78, fill=WHITE, line=LINE, radius=0.16)
    shape = pic(sl, "v5b_led_patterns.png", MX + 0.22, BODY_Y + 0.16, h=4.46)
    shape.left = Inches(MX + (pw - shape.width / 914400.0) / 2)

    x = MX + pw + 0.30
    w = SW - MX - x
    rect(sl, x, BODY_Y, w, 2.20, fill=WARM_S, radius=0.16)
    text(sl, x + 0.32, BODY_Y + 0.22, w - 0.64, 0.30, "สิ่งที่ระบบไม่ได้ทำ",
         size=14, bold=True, color=INK)
    text(sl, x + 0.32, BODY_Y + 0.62, w - 0.64, 1.50,
         "ไม่ถอดโน้ต ไม่ถอดคอร์ดจากเพลง (ไม่มี pitch detection) "
         "และไม่ได้แยกพลังงานทีละย่าน ส่งไปเพียงค่าเดียว",
         size=12, color=BODY, line_spacing=1.30)
    rect(sl, x, BODY_Y + 2.40, w, 2.38, fill=WHITE, line=LINE, radius=0.16)
    text(sl, x + 0.32, BODY_Y + 2.62, w - 0.64, 0.30, "สิ่งที่ใช้สั่งไฟ",
         size=14, bold=True, color=INK)
    bullets(sl, x + 0.32, BODY_Y + 3.10, w - 0.64, 1.6, [
        "ความดังเทียบค่าเฉลี่ยของเพลง",
        "เบสต่ำกว่า 150 Hz นับหนักขึ้น",
        "แถบตกเร็ว ให้ทันจังหวะถัดไป",
    ], size=12.5, dot=PRI, gap=0.46)
    footnote(sl, "วาดตามโค้ดเฟิร์มแวร์กีตาร์ Lite Jam RGB 24 ที่ระดับ 65 · 6 สาย × 25 เฟร็ต = 150 ดวง "
                 "และโลโก้ 4 ดวง · ลำโพงส่งแค่ระดับ 0–100 กีตาร์วาดรูปแบบเอง")
    return sl


def spectrogram_backup(prs):
    sl = new_slide(prs)
    header(sl, "สเปกโตรแกรมสามขั้น", "backup · spectrogram")
    rect(sl, MX, BODY_Y, CW, 4.78, fill=WHITE, line=LINE, radius=0.16)
    pic(sl, "v5b_vocal_spectrogram.png", MX + 0.25, BODY_Y + 0.35, w=CW - 0.50)
    footnote(sl, "ภาพกลางคือส่วนที่ถูกตัดออก เห็นโน้ตแปดตัวของเสียงร้องพร้อมฮาร์มอนิกและการสั่น "
                 "อยู่ระหว่างเส้นประส้ม 250 กับ 5000 Hz")
    return sl


def references_vocal(prs):
    sl = new_slide(prs)
    header(sl, "เอกสารอ้างอิง · การตัดเสียงร้องและตัวกรอง", "backup · references")
    refs = [
        ("[6]", "C. Avendano, Frequency-domain source identification and manipulation in stereo "
                "mixes, IEEE WASPAA 2003, pp. 55–58",
         "https://www.ee.columbia.edu/~dpwe/papers/Aven03-unmix.pdf"),
        ("[7]", "C. Avendano and J.-M. Jot, A frequency-domain approach to multichannel upmix, "
                "J. Audio Eng. Soc., vol. 52, no. 7/8, pp. 740–749, 2004",
         "https://www.aes.org/e-lib/browse.cfm?elib=13016"),
        ("[8]", "E. Vickers, Frequency-domain two- to three-channel upmix for center channel "
                "derivation, AES 127th Convention, 2009",
         "https://www.aes.org/e-lib/browse.cfm?elib=15112"),
        ("[9]", "Audacity Team, Vocal Reduction and Isolation, Audacity Manual",
         "https://manual.audacityteam.org/man/vocal_reduction_and_isolation.html"),
        ("[10]", "US Patent 8,219,390 B1, Pitch-based frequency domain voice removal",
         "https://image-ppubs.uspto.gov/dirsearch-public/print/downloadPdf/8219390"),
        ("[11]", "R. Hennequin et al., Spleeter: a fast and efficient music source separation tool "
                "with pre-trained models, JOSS, vol. 5, no. 50, 2154, 2020",
         "https://joss.theoj.org/papers/10.21105/joss.02154"),
        ("[12]", "R. Bristow-Johnson, Audio EQ Cookbook, W3C Working Group Note, 2021",
         "https://www.w3.org/TR/audio-eq-cookbook/"),
    ]
    for i, (tag, label, url) in enumerate(refs):
        y = BODY_Y + i * 0.68
        text(sl, MX, y, 0.62, 0.60, tag, size=12.5, bold=True, color=PRI)
        box = text(sl, MX + 0.70, y, CW - 0.70, 0.60, label, size=12, color=BODY,
                   line_spacing=1.22)
        run = box.text_frame.paragraphs[0].runs[0]
        run.hyperlink.address = url
        run.font.color.rgb = PRI
        run.font.underline = True
    footnote(sl, "ทุกรายการตรวจสอบว่ามีอยู่จริงแล้ว · ตัวเลขผลวัดในเล่มเป็นของงานนี้เอง ไม่ได้ยกมาจากเอกสารเหล่านี้")
    return sl
def sweep_result():
    """What the board's EQ SWEEP reported, if it has been run.

    The figure and the one table row that depend on it are the only places the
    deck needs it, and both say plainly when it is still missing rather than
    quietly showing the design curve as though it had been measured.
    """
    path = os.path.join(HERE, "eq_sweep_measured.json")
    img = os.path.join(HERE, "v5b_sweep_bands.png")
    if not (os.path.exists(path) and os.path.exists(img)):
        return None
    data = json.load(io.open(path, encoding="utf-8"))
    return {
        "worst": data["worst_err_db"],
        "cases": len(data["cases"]),
        "points": data["points_per_sweep"],
        "verdict": data["verdict"],
    }


def sweep_compare(prs):
    """Frequency-response comparison, the way the examiners asked for it:
    a sine sweep through the board's own filter, measured at the filter's
    output, set against the theoretical curve, with the difference in dB.
    Data: eq_sweep_vs_theory.json from v5b_sweep_compare.py."""
    data = json.load(io.open(os.path.join(HERE, "eq_sweep_vs_theory.json"), encoding="utf-8"))
    sl = new_slide(prs)
    header(sl, "วัดผล EQ ด้วย Frequency Response Comparison", "test 1 · sine sweep vs theory")

    steps = [("Sine sweep", "20 Hz–20 kHz · 61 ความถี่"),
             ("เข้าตัวกรองจริงบนบอร์ด", "โค้ดเดียวกับตอนเล่นเพลง"),
             ("วัดที่เอาต์พุตฟิลเตอร์", "20·log₁₀(RMS ออก ÷ เข้า)"),
             ("เทียบกราฟทฤษฎี", "|H(e^jω)| จาก scipy บน PC")]
    gap = 0.30
    sw_ = (CW - gap * 3) / 4
    y0, h0 = BODY_Y - 0.16, 0.80
    for k, (t1, t2) in enumerate(steps):
        x = MX + k * (sw_ + gap)
        rect(sl, x, y0, sw_, h0, fill=WHITE, line=LINE, radius=0.12)
        rect(sl, x + 0.16, y0 + 0.22, 0.36, 0.36, fill=PRI if k < 3 else TEAL, radius=0.18)
        text(sl, x + 0.16, y0 + 0.22, 0.36, 0.36, str(k + 1), size=12.5, bold=True, color=WHITE,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
        text(sl, x + 0.64, y0 + 0.10, sw_ - 0.72, 0.30, t1, size=12.5, bold=True, color=INK)
        text(sl, x + 0.64, y0 + 0.42, sw_ - 0.72, 0.30, t2, size=10.5, color=BODY)
        if k < 3:
            text(sl, x + sw_, y0 + 0.20, gap, 0.40, "›", size=20, bold=True, color=MUTED,
                 align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)

    top = y0 + h0 + 0.20
    hh = BODY_B - top
    lw = 7.05
    rect(sl, MX, top, lw, hh, fill=WHITE, line=LINE, radius=0.14)
    pic(sl, "v5b_sweep_compare.png", MX + 0.20, top + 0.10, h=hh - 0.20)

    rx = MX + lw + 0.25
    rw = CW - lw - 0.25
    rect(sl, rx, top, rw, hh, fill=WHITE, line=LINE, radius=0.14)
    text(sl, rx + 0.22, top + 0.12, rw - 0.4, 0.30, "ตัวอย่างค่าจริง · พรีเซ็ต BASS",
         size=13, bold=True, color=INK)
    bass = [c for c in data["cases"] if c["key"] == "preset_bass"][0]
    want = (20, 50, 100, 200, 399, 1002, 5024)
    rows = [["ความถี่", "ทฤษฎี", "วัดได้", "ต่าง"]]
    for f, th, me in zip(bass["f"], bass["theory"], bass["measured"]):
        if int(round(f)) in want:
            lab = ("%.0f Hz" % f) if f < 1000 else ("%.0f kHz" % (f / 1000))
            rows.append([lab, "%+.3f" % th, "%+.2f" % me, "%+.3f" % (me - th)])
    tw = rw - 0.40
    th_ = 2.08
    shape = sl.shapes.add_table(len(rows), 4, Inches(rx + 0.20), Inches(top + 0.50),
                                Inches(tw), Inches(th_))
    tbl = shape.table
    tbl.first_row = True
    tbl.horz_banding = False
    for k in range(4):
        tbl.columns[k].width = Inches(tw / 4)
    for r, vals in enumerate(rows):
        tbl.rows[r].height = Inches(th_ / len(rows))
        for c, val in enumerate(vals):
            cell = tbl.cell(r, c)
            cell.fill.solid()
            cell.fill.fore_color.rgb = (DEEP if r == 0 else
                                        (WHITE if r % 2 else RGBColor(0xF2, 0xF6, 0xFB)))
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = Inches(0.06)
            cell.margin_right = Inches(0.06)
            cell.margin_top = Inches(0.0)
            cell.margin_bottom = Inches(0.0)
            pp = cell.text_frame.paragraphs[0]
            pp.alignment = PP_ALIGN.CENTER
            run = pp.add_run()
            run.text = val
            _style(run, 11.5, r == 0 or c == 3,
                   WHITE if r == 0 else (TEAL if c == 3 else (INK if c == 0 else BODY)))
    text(sl, rx + 0.22, top + 0.50 + th_ + 0.04, rw - 0.4, 0.26, "หน่วย dB · ต่าง = วัดได้ − ทฤษฎี",
         size=9.5, color=MUTED)

    yb = top + 0.50 + th_ + 0.34
    text(sl, rx + 0.22, yb, rw - 0.4, 0.50,
         [[("%.3f dB" % data["max_abs_err"], True, TEAL, 24)]], size=24)
    text(sl, rx + 0.22, yb + 0.48, rw - 0.4, 0.60,
         ["ต่างมากสุด ทั้ง %d จุด (7 ค่าตั้ง × 61 ความถี่)" % data["n_points"],
          "เฉลี่ย %.3f dB · เกณฑ์ ≤ 0.15 dB → ผ่าน" % data["mean_abs_err"]],
         size=10.5, color=BODY, line_spacing=1.2)
    footnote(sl, "สร้างไซน์ในชิป วัดที่เอาต์พุตดิจิทัลของฟิลเตอร์ (ไม่รวม DAC แอมป์ ลำโพง) · "
                 "ความละเอียด 0.01 dB · วัดบนบอร์ด 2 พ.ย. 2026")
    speak(sl, [
        "• เกณฑ์อาจารย์: Frequency Response Comparison · ส่ง sine sweep เข้าตัวกรอง วัดเอาต์พุต เทียบทฤษฎี เป็น dB",
        "• 1 · sweep: ไซน์ความถี่เดียวทีละจุด (stepped sine) 61 จุด 20 Hz–20 kHz เว้นแบบลอการิทึม",
        "• 2 · เข้าโค้ดตัวกรองตัวจริง (eq_dsp_process) บนบอร์ด ไม่ใช่โปรแกรมจำลอง",
        "• 3 · วัด RMS ที่เอาต์พุตฟิลเตอร์ หลังตัวกรองเข้าที่ → 20 log10(out/in) เป็น dB",
        "• 4 · ทฤษฎีคำนวณแยกบน PC ด้วย scipy freqz (float64) ไม่ได้เอาค่าจากบอร์ด",
        "• ผล: 7 ค่าตั้ง 427 จุด ต่างมากสุด 0.009 dB เฉลี่ย 0.002 dB · เกณฑ์ 0.15 dB",
        "• ชี้ตาราง: BASS 100 Hz ทฤษฎี +5.237 วัดได้ +5.24 ต่าง 0.003 dB",
        "• ถ้าถามว่าทำไมไม่ส่งเสียงจากภายนอก: บลูทูธบีบอัดด้วย SBC ซึ่งจะบวกความคลาดของตัวเข้ารหัสเข้ามา "
        "· วัดในชิปเลยแยกได้ว่าคลาดที่ตัวกรองเท่านั้น",
        "• ข้อจำกัด: ไม่รวม DAC แอมป์ ลำโพง · ถ้าจะวัดทั้งเครื่องต้องใช้ไมค์วัดเสียงในห้องเงียบ",
    ])
    return sl


def main():
    prs = Presentation()
    prs.slide_width = Inches(SW)
    prs.slide_height = Inches(SH)
    sw = sweep_result()

    cover(prs)
    agenda(prs)
    why(prs)
    goal(prs)
    overview(prs)
    prototype(prs)
    enclosure(prs)
    hardware(prs)
    touch_ui(prs)
    process(prs)
    preset_slide(prs)
    filter_spec(prs)
    vocal_why(prs)
    vocal_steps(prs)
    vocal_how(prs)
    vocal_signals(prs)
    test_how(prs)
    test_counts(prs)
    table_slide(
        prs, "สรุปผลการทดสอบ", "results",
        [["หัวข้อที่วัด", "เกณฑ์ที่ตั้งไว้", "ผลที่วัดได้", "วิธีวัด"],
         ["ความถูกต้องของ EQ ที่จุดกลางย่าน", "คลาด ≤ 0.15 dB", "ผ่าน 63/63 คลาด ≤ 0.01 dB", "คำสั่ง EQ TEST"],
         ["รูปเส้นตอบสนอง 20 Hz – 20 kHz",
          "คลาด ≤ 0.15 dB",
          ("ผ่าน %d ค่าตั้ง คลาด ≤ %.3f dB" % (sw["cases"], sw["worst"]))
          if sw else "ยังไม่ได้วัด",
          "คำสั่ง EQ SWEEP"],
         ["ความถูกต้องของการตัดเสียงร้อง", "ผ่านทุกข้อ", "ผ่าน 32/32 ข้อ", "คำสั่ง SEPTEST"],
         ["ลด Phantom Center ย่าน 0.5–3 kHz", "ลดลง ≥ 20 dB", "ลดลง 70–91 dB", "สัญญาณไซน์ทดสอบ"],
         ["ดนตรีที่แพนไว้ต้องไม่เสียหาย", "เสียหาย ≤ 6 dB", "กีตาร์ −1.0 · คีย์ −1.5 dB", "แบบจำลองตรงกับบอร์ด"],
         ["ความหน่วงที่เพิ่มจากการแยกเสียง", "ไม่เกิน 30 ms", "11.6 ms", "ค่าจากเฟิร์มแวร์"],
         ["ภาระ CPU · คาราโอเกะ + EQ 7 ย่าน", "น้อยกว่า 60 %", "44.2 %", "นาฬิกาในบอร์ด"]],
        [4.23, 2.20, 3.00, 2.30],
        "วัดบนบอร์ดทุกแถว ยกเว้นดนตรีที่แพนไว้ ซึ่งคำนวณจากแบบจำลองบนคอม", body_pt=12.5)

    test_page(
        prs, "การทดสอบที่ 1 · การปรับเสียง EQ 7 ย่าน", "test 1 · equaliser",
        [("สัญญาณทดสอบ", "คลื่นไซน์ที่ความถี่คงที่ ไล่ตั้งแต่ 20 Hz ถึง 20 kHz "
                         "%s จุด เว้นระยะเท่ากันในสเกลลอการิทึม"
                         % (sw["points"] if sw else 61)),
         ("ป้อนเข้าที่ไหน", "เข้าโปรแกรมกรองเสียงตัวจริงบนบอร์ด ไม่ใช่โปรแกรมจำลองบน PC "
                           "และไม่ใช่การอ่านค่าสัมประสิทธิ์มาคำนวณ"),
         ("วัดอย่างไร", "เทียบพลังงานที่ออกมากับที่ป้อนเข้า หลังตัวกรองเข้าที่แล้ว "
                        "คิดเป็นเดซิเบล แล้วส่งกลับมาทางพอร์ตซีเรียลทีละจุด"),
         ("ทดสอบกี่แบบ", "7 แบบ · แบนราบ · ยก 100 Hz +12 · ลด 100 Hz −12 · "
                         "ยก 800 Hz +12 · ยก 6400 Hz +12 · พรีเซ็ต BASS · พรีเซ็ต VOCAL")],
        "ค่าที่บอร์ดวัดได้ ต้องต่างจากค่าที่การออกแบบตัวกรองกำหนดไว้ "
        "ไม่เกิน 0.15 dB ที่ทุกจุด ทุกค่าตั้ง",
        ("ผ่าน %d/%d ค่าตั้ง" % (sw["cases"], sw["cases"])) if sw else "รอวัด",
        result_img="v5b_sweep_bands.png" if sw else None,
        result_rows=None if sw else [
            ("จุดกลางย่าน 7 พรีเซ็ต", "63/63", "คลาดเคลื่อนไม่เกิน 0.01 dB · คำสั่ง EQ TEST"),
            ("เส้นตอบสนองเต็มช่วง", "รอวัด", "ต้องแฟลชเฟิร์มแวร์ที่มีคำสั่ง EQ SWEEP ก่อน"),
        ],
        note=("เส้นคือค่าที่การออกแบบกำหนด จุดคือค่าที่บอร์ดวัดได้เอง · "
              "ต่างกันมากที่สุด %.3f dB ซึ่งต่ำกว่าเกณฑ์ 0.15 dB" % sw["worst"]) if sw else
             "กราฟจะขึ้นเมื่อรันคำสั่ง EQ SWEEP บนบอร์ดแล้ว · "
             "ตอนนี้แสดงเฉพาะผลที่จุดกลางย่านซึ่งวัดไว้แล้ว",
        img_h=3.46,
        fig="v5b_testfig_eq.png", signals="v5b_sig_eq.png",
        sig_rows=[("ค่าตั้งที่ทดสอบ", "ผ่าน %d/%d" % (sw["cases"], sw["cases"]) if sw else "รอวัด", ""),
                  ("ต่างจากที่ออกแบบมากสุด", ("%.3f dB" % sw["worst"]) if sw else "รอวัด", ""),
                  ("จุดกลางย่าน 7 พรีเซ็ต", "63/63", "")],
        sig_note="บนซ้ายขวา: เพลงทดสอบผ่านสูตรตัวกรองเดียวกับบอร์ด · ล่าง: บอร์ดวัดพรีเซ็ต BASS เอง",
        brief="ป้อนเสียงทดสอบตั้งแต่ 20 Hz ถึง 20 kHz เข้าตัวกรองจริงบนบอร์ด "
              "แล้วเทียบกับค่าที่ออกแบบไว้ 7 แบบ",
        crit="ต่างจากที่ออกแบบ\nไม่เกิน 0.15 dB ทุกจุด")
    sweep_compare(prs)

    test_page(
        prs, "การทดสอบที่ 2 · การตัดเสียงร้อง", "test 2 · vocal cut",
        [("สัญญาณทดสอบ", "คลื่นไซน์ 5 ความถี่ · 100 Hz 500 Hz 1 kHz 3 kHz 12 kHz"),
         ("สองตำแหน่ง", "วางไว้กลางภาพสเตอริโอ (สองช่องเหมือนกัน) แทนเสียงร้อง "
                        "และวางไว้ด้านข้าง (สองช่องกลับเฟส) แทนเครื่องดนตรี"),
         ("วัดอย่างไร", "วัดระดับที่เหลือของแต่ละตำแหน่งหลังผ่านการแยกเสียง "
                        "ด้วยคำสั่ง SEPTEST บนบอร์ด ย่าน 200–6000 Hz ปิดตัวตรวจที่สอง"),
         ("ทดสอบกับเพลงด้วย", "เพลงสังเคราะห์ที่รู้ว่าแต่ละเครื่องดนตรีอยู่ตำแหน่งใด "
                               "จึงวัดได้ว่าอะไรถูกตัดไปเท่าไร")],
        "สัญญาณ Phantom Center (L = R) ต้องลดลงอย่างน้อย 20 dB "
        "และเสียงที่อยู่ด้านข้างต้องเสียหายไม่เกิน 6 dB",
        "ผ่าน 32/32 ข้อ",
        result_rows=[
            ("Phantom Center 0.5–3 kHz", "−70 ถึง −91 dB", "ไซน์บนบอร์ด · เกณฑ์ลดอย่างน้อย 20 dB"),
            ("เสียงด้านข้าง ทุกความถี่", "เสียหาย < 1 dB", "ไซน์บนบอร์ด · เกณฑ์ไม่เกิน 6 dB"),
            ("เสียงร้องในเพลงทดสอบ", "−5.9 dB", "แบบจำลองที่ผล SEPTEST ตรงกับบอร์ด"),
            ("กีตาร์ / คีย์ ที่แพนไว้", "−1.0 / −1.5", "หน่วย dB · เบส กลอง ไฮแฮท ไม่ถึง 0.1 dB"),
            ("ข้อทดสอบบนบอร์ด", "32/32", "5 ความถี่ × 2 โหมด × 3 การตรวจ + 2"),
        ],
        note="เสียงร้องไม่ได้หายหมด 100 % · วิธีที่แยกด้วยตำแหน่งตัดหางเสียงก้องไม่ได้ เพราะก้องซ้ายกับขวา"
             "ไม่สัมพันธ์กัน [7] · การตัดให้หมดต้องใช้โครงข่ายประสาทเทียม [11]",
        fig="v5b_testfig_vocal.png", signals="v5b_sig_vocal.png",
        sig_note="วัดบนบอร์ด 19 ต.ค. ใช้ย่าน 200–6000 Hz และปิดตัวตรวจที่สอง · "
                 "ตอนเล่นเพลงใช้ 250–5000 Hz และเปิดตัวตรวจที่สอง",
        brief="วางเสียงไว้ที่ Phantom Center (L = R) แทนเสียงร้อง และวางไว้ด้านข้างแทนดนตรี "
              "แล้ววัดว่าแต่ละตำแหน่งเหลือเท่าไร",
        crit="Phantom Center ลดลง ≥ 20 dB\nดนตรีด้านข้างเสียหาย ≤ 6 dB")

    vocal_tradeoff(prs)

    test_page(
        prs, "การทดสอบที่ 3 · ความหน่วงและภาระ CPU", "test 3 · latency and load",
        [("วัดอะไร", "เวลาที่เสียงถูกถ่วงออกไปจากการประมวลผล และสัดส่วนเวลา CPU "
                     "ที่ใช้ไปต่อหนึ่งก้อนเสียง"),
         ("วัดอย่างไร", "นาฬิกาความละเอียดไมโครวินาทีในบอร์ด จับเวลาคร่อมโปรแกรม "
                        "ประมวลผลจริง วัดคาราโอเกะกับ EQ แยกกันแล้วนำมารวม"),
         ("ขนาดก้อนที่ใช้", "256 เฟรมสเตอริโอต่อครั้ง ซึ่งเป็นขนาดเดียวกับที่ "
                            "ตัวเขียน I2S ใช้ตอนเล่นเพลงจริง"),
         ("ทำไมต้องมีเพดาน", "ต้องเหลือ CPU ให้สแตก Bluetooth ทั้ง Classic และ BLE "
                             "และงานส่งจังหวะไปคุมไฟกีตาร์ Litejam")],
        "ความหน่วงที่เพิ่มขึ้นต้องไม่เกิน 30 ms เพราะเป็นการฟังเพลง ไม่ใช่เล่นสด  "
        "และภาระ CPU ต้องต่ำกว่า 60 %",
        "ผ่านทั้งสองข้อ",
        result_rows=[
            ("ความหน่วงจากการแยกเสียง", "11.6 ms", "เท่ากับหนึ่ง hop · เพดาน 30 ms"),
            ("ตัวกรอง EQ 7 ย่าน", "0 ms", "biquad ไม่ถ่วงเสียง · ใช้ CPU 10.83 %"),
            ("ภาระ CPU รวมสองอย่าง", "44.2 %", "คาราโอเกะ HQ + EQ · เพดาน 60 %"),
            ("หน่วงครั้งแรกตอนเริ่มเพลง", "23.2 ms", "รอหน้าต่างแรกเต็ม ครั้งเดียวต่อเพลง"),
            ("หน่วยความจำต่ำสุด", "25.8 KB", "ขณะต่อ iPhone และเล่นเพลง"),
        ],
        note="ความหน่วงที่ได้ยินคือ 11.6 ms มาจากการแยกเสียงล้วน ๆ · "
             "0.63 ms ของ EQ คือเวลาที่ CPU ใช้ ไม่ใช่ความหน่วงของเสียง",
        fig="v5b_testfig_latency.png", signals="v5b_sig_latency.png",
        sig_note="ภาพเสียงกลองเลื่อนตามค่าที่วัดได้ 11.6 ms · CPU วัดบนบอร์ดแยกกันสองส่วนแล้วนำมารวม",
        brief="จับเวลาการประมวลผลจริงบนบอร์ด วัดคาราโอเกะกับ EQ แยกกันแล้วนำมารวม",
        crit="เสียงช้าลงไม่เกิน 30 ms\nใช้ CPU ไม่เกิน 60 %")

    fixes(prs)
    litejam_link(prs)
    test_page(
        prs, "การทดสอบที่ 4 · ไฟคอกีตาร์กับเสียงเพลง", "test 4 · guitar lights",
        [("วัดอะไร", "เสียงขาดเมื่อเพลงกับไฟกีตาร์ใช้วิทยุตัวเดียวกัน "
                     "และไฟเต้นตามเพลงจริงหรือค้างนิ่ง"),
         ("วัดอย่างไร", "iPhone เล่นเพลงพร้อมต่อกีตาร์ Lite Jam RGB 24 สลับการตั้งค่า "
                        "ช่วงละ 30 วินาที อ่านตัวนับจากบอร์ด"),
         ("ปัญหาที่แก้", "เดิมเปิดไฟแล้วเสียงขาด และแถบไฟค้างที่ราว 80 ตลอดเพลง "
                         "เพราะใช้สเกลความดังตายตัว"),
         ("วิธีแก้", "รอบเชื่อมต่อ 75 ms · สแกน 9 % · auto latency · "
                     "สเกลตามความดังเฉลี่ยของเพลง เน้นเบส"),
         ("โปรโตคอล", "0x00EE · EE05 รูปแบบ · EE06 ระดับไฟ")],
        "เสียงขาด 0 ครั้งขณะไฟทำงาน  และระดับไฟต้องแกว่งตามเพลง "
        "(ส่วนเบี่ยงเบนมาตรฐานมากกว่า 10)",
        "ผ่านทั้งสองข้อ",
        result_rows=[
            ("เสียงขาดขณะไฟทำงาน", "0 ครั้ง", "ใน 90 วินาที · ส่ง 0, 8 และ 16 ครั้ง/วินาที"),
            ("ไฟแกว่งตามเพลง (SD)", "20", "ระดับเฉลี่ย 40 จาก 100 · เดิมค้างที่ราว 80"),
            ("ส่งค่าไปกีตาร์", "16 ครั้ง/วิ", "ทุก 60 ms · ส่งไม่สำเร็จ 0 ครั้ง"),
            ("หน่วยความจำต่ำสุด", "20.8 KB", "ต่อ iPhone และกีตาร์พร้อมกัน"),
        ],
        note="ผู้ทดสอบฟังแล้วไม่ได้ยินเสียงขาด และเห็นว่าไฟสวยขึ้น · "
             "ช่วงเทียบตอนปิดไฟวัดไม่ครบเพราะเพลงจบก่อน",
        fig="v5b_testfig_guitar.png", signals="v5b_sig_guitar.png",
        sig_note="กราฟคำนวณด้วยสูตรระดับไฟเดิมกับสูตรใหม่ในเฟิร์มแวร์ · ตัวเลขด้านขวาวัดจากบอร์ดขณะเล่นเพลงจาก iPhone",
        brief="เล่นเพลงจาก iPhone พร้อมเปิดไฟกีตาร์ แล้วนับว่าเสียงขาดกี่ครั้ง "
              "และไฟเต้นตามเพลงหรือค้างนิ่ง",
        crit="เสียงขาด 0 ครั้ง\nไฟแกว่งตามจังหวะเพลง")
    led_concept(prs)
    timeline(prs)
    demo(prs)
    thanks(prs)

    divider(prs, "ข้อมูลสำหรับตอบคำถาม", "Backup · รายละเอียดการวัดและข้อจำกัดของวิธีที่ใช้")
    numbers(prs)
    table_slide(
        prs, "ผลการวัดแบบละเอียด", "backup · measurements",
        [["รายการ", "เงื่อนไขทดสอบ", "ผลที่วัดได้", "ไฟล์บันทึก"],
         ["EQ 7 พรีเซ็ต × 9 ความถี่", "ไซน์ 60–12000 Hz", "ผ่าน 63/63 คลาด ≤ 0.01 dB", "2026-10-19_eq7_selftest"],
         ["เส้นตอบสนอง 7 ค่าตั้ง", "ไซน์ 61 จุด 20–20000 Hz",
          ("ผ่าน 7/7 คลาด ≤ %.3f dB" % sw["worst"]) if sw else "ยังไม่ได้วัด",
          "2026-11-02_2023_eq_sweep"],
         ["แยกเสียงตามความถี่ (HQ)", "ไซน์ 5 ความถี่ 2 ตำแหน่ง", "ผ่าน 32/32 ข้อ", "2026-10-19_sep_hq_test"],
         ["ภาระ CPU · EQ 7 ย่านอย่างเดียว", "256 เฟรมสเตอริโอ", "10.83 % ของเวลาจริง", "2026-10-19_eq7_selftest"],
         ["ภาระ CPU · แยกเสียง HQ", "หน้าต่าง 1024 จุด", "33.4 % สูงสุด 5.46 ms", "2026-10-19_sep_hq_test"],
         ["เวลาเขียนค่าลงหน่วยความจำ", "ปิดเมนู 6 ครั้ง", "≈ 9 ms แย่สุด 15 ms", "karaoke_listen_test"],
         ["หน่วยความจำตอนบูต", "หลังเปิดครบทุกโปรไฟล์ รวมจอ", "69.6 KB", "boot log 1 ธ.ค."],
         ["หน่วยความจำต่ำสุด", "ต่อ iPhone เล่นเพลง 2 นาที", "25.8 KB (เดิม 3 KB)", "INFO heap 1 ธ.ค."]],
        [3.30, 2.65, 2.78, 3.00],
        "ไฟล์อยู่ใน 04_Firmware/bt_combo/test_logs/ · หน่วยความจำสองแถวล่างยังไม่มีไฟล์ log แยกเก็บ", body_pt=12.5)
    for title, eyebrow, setup, metric, verdict, kw in DETAILS:
        test_detail(prs, title, eyebrow, setup, metric, verdict, **kw)
    fixes_detail(prs)
    vocal_theory_detail(prs)
    techniques(prs)
    latency_detail(prs)
    ram_backup(prs)
    problems(prs, "ข้อจำกัดของการตัดเสียงร้อง", "backup · limitations", [
        ("แยกด้วยตำแหน่ง ไม่ใช่ชนิดเสียง",
         "สิ่งที่ถูกลดคือทุกอย่างที่อยู่กลางในย่าน 250–5000 Hz ซึ่งมักเป็นเสียงร้อง "
         "แต่กลองสแนร์ที่วางไว้กลางก็โดนด้วย เบสกับกลองเตะรอดเพราะอยู่ใต้ 250 Hz", PRI),
        ("เพลงโมโนใช้โหมดนี้ไม่ได้",
         "สองช่องเหมือนกันเป๊ะ ทุกอย่างจึงถูกนับว่าอยู่กลางหมด ระบบลดทั้งย่าน "
         "250–5000 Hz ทิ้ง ทั้งเสียงร้องและดนตรี เสียงที่ออกมากลวง ไม่ใช่การแยกเสียง", PRI),
        ("โหมดเหลือเสียงร้องคุณภาพต่ำกว่า",
         "สิ่งที่เหลือคือทุกอย่างที่อยู่ Phantom Center ไม่ใช่เสียงร้องล้วน "
         "จึงได้ยินดนตรีปนมาชัดกว่าโหมดตัดเสียงร้อง", WARM),
        ("ยังไม่ได้เทียบเครื่องคาราโอเกะจริง",
         "เกณฑ์ที่พี่เลี้ยงตั้งไว้คือต้องเทียบเท่าเครื่องคาราโอเกะในตลาด "
         "ซึ่งต้องนั่งฟังเทียบและเก็บผลเป็นตัวเลขก่อน", WARM),
    ], "ข้อจำกัดเหล่านี้เป็นของวิธีแยกเสียงตามตำแหน่ง ไม่ใช่ข้อผิดพลาดของการเขียนโปรแกรม")
    spectrogram_backup(prs)
    method(prs)
    references(prs)
    references_vocal(prs)

    total = len(prs.slides._sldIdLst)
    # page numbers on every slide except the full-bleed ones
    for i, sl in enumerate(prs.slides, 1):
        first_fill = sl.shapes[0].fill
        try:
            dark = first_fill.fore_color.rgb in (DEEP, COVER_BG)
        except Exception:
            dark = False
        if not dark:
            page_no(sl, i, total)

    prs.save(OUT)
    print("saved", OUT, total, "slides", round(os.path.getsize(OUT) / 1e6, 2), "MB")


if __name__ == "__main__":
    main()
