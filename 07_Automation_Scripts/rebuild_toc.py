# -*- coding: utf-8 -*-
"""
1) Fix stray Heading-styled paragraphs that are really body text.
2) Rebuild all TOC entries with a REAL right-aligned dot-leader tab stop
   (previous attempt set w:pos in EMU instead of twips, so the tab stop
   was invalid and Word/LO fell back to default tabs = no dots).
"""
import docx
from docx.shared import Pt, Inches, Twips, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

PATH = r"C:\Users\SOMDUI\Downloads\Final_Report_Draft.docx"
FONT = "AngsanaUPC"

# A4 11906tw - left 2275tw - right 1138tw = 8493tw usable
TAB_POS = Twips(8493)

d = docx.Document(PATH)


def set_font(r, size, bold=False):
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = bold
    r.font.color.rgb = RGBColor(0, 0, 0)
    rpr = r._element.get_or_add_rPr()
    rFonts = rpr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = OxmlElement('w:rFonts')
        rpr.insert(0, rFonts)
    for tag in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
        rFonts.set(qn(tag), FONT)


# ---------- 1) fix stray heading styles ----------
fixed_styles = []
for i, p in enumerate(d.paragraphs):
    if not p.style.name.startswith('Heading'):
        continue
    t = p.text.strip()
    # empty heading paragraph, or a heading holding a long sentence = body text
    looks_like_body = (len(t) > 90) or (t == '')
    if looks_like_body:
        p.style = d.styles['Normal']
        if t:
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            p.paragraph_format.first_line_indent = Inches(0.5)
            p.paragraph_format.line_spacing = 1.3
            p.paragraph_format.space_after = Pt(6)
            for r in p.runs:
                set_font(r, 16, bold=False)
        fixed_styles.append((i, t[:45]))

# ---------- 2) rebuild TOC entries ----------
ENTRIES = [
    (0, "บทคัดย่อ"),
    (0, "บทที่ 1 บทนำ"),
    (1, "1.1  ความสำคัญและที่มาของโครงงาน"),
    (1, "1.2  วัตถุประสงค์ของโครงงาน"),
    (1, "1.3  ประโยชน์และผลที่คาดว่าจะได้รับจากงานโครงงาน"),
    (1, "1.4  ขอบเขตของโครงงาน"),
    (1, "1.5  แนวทางการออกแบบ/แนวทางการดำเนินงาน"),
    (1, "1.6  แผนการดำเนินงาน"),
    (1, "1.7  งบประมาณ"),
    (0, "บทที่ 2 ทฤษฎี/งานวิจัยที่เกี่ยวข้อง"),
    (1, "2.1  การสื่อสารแบบ Bluetooth Low Energy (BLE) และรอบเวลาการเชื่อมต่อ"),
    (1, "2.2  โปรไฟล์ HID over GATT"),
    (1, "2.3  A2DP และ Audio Codec สำหรับบลูทูธ"),
    (1, "2.4  งานวัดความหน่วงที่มีอยู่เดิม"),
    (1, "2.5  ความแตกต่างของงานนี้จากงานวัดผลที่มีอยู่เดิม"),
    (0, "บทที่ 3 การออกแบบฮาร์ดแวร์และซอฟต์แวร์"),
    (1, "3.1  ภาพรวมทั้งระบบ"),
    (1, "3.2  ความชัดเจนของ Source, Sink และความสัมพันธ์กับกีตาร์ Litejam"),
    (1, "3.3  การออกแบบระบบ (สถาปัตยกรรมฮาร์ดแวร์)"),
    (1, "3.4  เครื่องมือ ซอฟต์แวร์ และอุปกรณ์"),
    (1, "3.5  การพัฒนาจอยเกมบลูทูธ"),
    (1, "3.6  การพัฒนาเครื่องเสียงไร้สาย"),
    (1, "3.7  การรวมสองระบบไว้ในบอร์ดเดียว"),
    (1, "3.8  วิธีทดสอบและวิธีวัดผล"),
    (1, "3.9  ฟังก์ชันของอุปกรณ์"),
    (0, "บทที่ 4 การทดลองและผล"),
    (1, "4.1  ชิ้นงานที่ส่งมอบ"),
    (1, "4.2  ผลทดสอบความเข้ากันได้ของจอย"),
    (1, "4.3  เส้นทางส่งเสียงที่เลือกใช้"),
    (1, "4.4  ความหน่วงฝั่งปุ่มกด"),
    (1, "4.5  ความหน่วงฝั่งเสียง"),
    (1, "4.6  เกณฑ์ความหน่วงเป้าหมายเทียบกับผลที่วัดได้"),
    (1, "4.7  ข้อค้นพบจากผลการวัด"),
    (1, "4.8  เปรียบเทียบกับผลิตภัณฑ์ในตลาด"),
    (0, "บทที่ 5 สรุปและข้อเสนอแนะ"),
    (1, "5.1  สรุปโครงงาน"),
    (1, "5.2  สรุปหน้าที่และความรับผิดชอบของสมาชิกในกลุ่ม"),
    (1, "5.3  ปัญหาและข้อเสนอแนะ"),
    (0, "เอกสารอ้างอิง"),
    (0, "ภาคผนวก"),
    (1, "ภาคผนวก ก  ระดับความน่าเชื่อถือของแหล่งอ้างอิง"),
    (1, "ภาคผนวก ข  แผนผังวงจรและการต่อสายโดยละเอียด"),
]

# find TOC heading
toc_i = next(i for i, p in enumerate(d.paragraphs) if p.text.strip() == 'สารบัญ')
start = toc_i + 1

# carry over existing page numbers where present (refreshed later anyway)
existing_pages = []
for k in range(len(ENTRIES)):
    txt = d.paragraphs[start + k].text
    digits = ''
    for ch in reversed(txt):
        if ch.isdigit():
            digits = ch + digits
        elif digits:
            break
    existing_pages.append(digits or '0')

for k, (level, label) in enumerate(ENTRIES):
    p = d.paragraphs[start + k]
    pf = p.paragraph_format
    pf.tab_stops.clear_all()
    pf.tab_stops.add_tab_stop(TAB_POS, WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
    pf.left_indent = Inches(0.4) if level else None
    pf.space_after = Pt(4)
    pf.line_spacing = 1.15
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    # single clean run
    for r in p.runs[1:]:
        r._element.getparent().remove(r._element)
    if not p.runs:
        p.add_run("")
    run = p.runs[0]
    run.text = f"{label}\t{existing_pages[k]}"
    set_font(run, 16 if level == 0 else 15, bold=(level == 0))

d.save(PATH)
print("fixed stray heading styles:", fixed_styles)
print("rebuilt", len(ENTRIES), "TOC entries with dot-leader tab stops at", int(TAB_POS.twips), "twips")
