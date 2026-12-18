# -*- coding: utf-8 -*-
import docx
from docx.shared import Pt, Emu, Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml.ns import qn
from docx.oxml import OxmlElement
import copy

PATH = r"C:\Users\SOMDUI\Downloads\Final_Report_Draft.docx"
FONT = "AngsanaUPC"

d = docx.Document(PATH)

TOC_TAB_POS = Inches((7560945 - 1444625 - 722630) / 914400.0)

ENTRIES = [
    (0, "บทคัดย่อ", 2, True),
    (0, "บทที่ 1 บทนำ", 4, True),
    (1, "1.1  ความสำคัญและที่มาของโครงงาน", 4, False),
    (1, "1.2  วัตถุประสงค์ของโครงงาน", 4, False),
    (1, "1.3  ประโยชน์และผลที่คาดว่าจะได้รับจากงานโครงงาน", 5, False),
    (1, "1.4  ขอบเขตของโครงงาน", 5, False),
    (1, "1.5  แนวทางการออกแบบ/แนวทางการดำเนินงาน", 5, False),
    (1, "1.6  แผนการดำเนินงาน", 6, False),
    (1, "1.7  งบประมาณ", 6, False),
    (0, "บทที่ 2 ทฤษฎี/งานวิจัยที่เกี่ยวข้อง", 8, True),
    (1, "2.1  การสื่อสารแบบ Bluetooth Low Energy (BLE) และรอบเวลาการเชื่อมต่อ", 8, False),
    (1, "2.2  โปรไฟล์ HID over GATT", 8, False),
    (1, "2.3  A2DP และ Audio Codec สำหรับบลูทูธ", 8, False),
    (1, "2.4  งานวัดความหน่วงที่มีอยู่เดิม", 8, False),
    (1, "2.5  ความแตกต่างของงานนี้จากงานวัดผลที่มีอยู่เดิม", 8, False),
    (0, "บทที่ 3 การออกแบบฮาร์ดแวร์และซอฟต์แวร์", 10, True),
    (1, "3.1  ภาพรวมทั้งระบบ", 10, False),
    (1, "3.2  ความชัดเจนของ Source, Sink และความสัมพันธ์กับกีตาร์ Litejam", 10, False),
    (1, "3.3  การออกแบบระบบ (สถาปัตยกรรมฮาร์ดแวร์)", 10, False),
    (1, "3.4  เครื่องมือ ซอฟต์แวร์ และอุปกรณ์", 10, False),
    (1, "3.5  การพัฒนาจอยเกมบลูทูธ", 11, False),
    (1, "3.6  การพัฒนาเครื่องเสียงไร้สาย", 11, False),
    (1, "3.7  การรวมสองระบบไว้ในบอร์ดเดียว", 11, False),
    (1, "3.8  วิธีทดสอบและวิธีวัดผล", 11, False),
    (1, "3.9  ฟังก์ชันของอุปกรณ์", 12, False),
    (0, "บทที่ 4 การทดลองและผล", 13, True),
    (1, "4.1  ชิ้นงานที่ส่งมอบ", 13, False),
    (1, "4.2  ผลทดสอบความเข้ากันได้ของจอย", 13, False),
    (1, "4.3  เส้นทางส่งเสียงที่เลือกใช้", 13, False),
    (1, "4.4  ความหน่วงฝั่งปุ่มกด", 13, False),
    (1, "4.5  ความหน่วงฝั่งเสียง", 14, False),
    (1, "4.6  เกณฑ์ความหน่วงเป้าหมายเทียบกับผลที่วัดได้", 14, False),
    (1, "4.7  ข้อค้นพบจากผลการวัด", 14, False),
    (1, "4.8  เปรียบเทียบกับผลิตภัณฑ์ในตลาด", 15, False),
    (0, "บทที่ 5 สรุปและข้อเสนอแนะ", 16, True),
    (1, "5.1  สรุปโครงงาน", 16, False),
    (1, "5.2  สรุปหน้าที่และความรับผิดชอบของสมาชิกในกลุ่ม", 16, False),
    (1, "5.3  ปัญหาและข้อเสนอแนะ", 16, False),
    (0, "เอกสารอ้างอิง", 18, True),
    (0, "ภาคผนวก", 19, True),
    (1, "ภาคผนวก ก  ระดับความน่าเชื่อถือของแหล่งอ้างอิง", 19, False),
    (1, "ภาคผนวก ข  แผนผังวงจรและการต่อสายโดยละเอียด", 19, False),
]


def set_font(r, size=16, bold=False):
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = bold
    rpr = r._element.get_or_add_rPr()
    rFonts = rpr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = OxmlElement('w:rFonts')
        rpr.insert(0, rFonts)
    for tag in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
        rFonts.set(qn(tag), FONT)


def make_toc_paragraph(indent, text, page, bold):
    p = OxmlElement('w:p')
    pPr = OxmlElement('w:pPr')
    tabs = OxmlElement('w:tabs')
    tab = OxmlElement('w:tab')
    tab.set(qn('w:val'), 'right')
    tab.set(qn('w:leader'), 'dot')
    tab.set(qn('w:pos'), str(int(TOC_TAB_POS)))
    tabs.append(tab)
    pPr.append(tabs)
    if indent:
        ind = OxmlElement('w:ind')
        ind.set(qn('w:left'), str(Inches(0.4)))
        pPr.append(ind)
    spacing = OxmlElement('w:spacing')
    spacing.set(qn('w:after'), '80')
    pPr.append(spacing)
    p.append(pPr)

    r = OxmlElement('w:r')
    rPr = OxmlElement('w:rPr')
    rFonts = OxmlElement('w:rFonts')
    for tag in ('w:ascii', 'w:hAnsi', 'w:eastAsia', 'w:cs'):
        rFonts.set(qn(tag), FONT)
    rPr.append(rFonts)
    sz = OxmlElement('w:sz'); sz.set(qn('w:val'), '32' if not indent else '30')  # half-points: 16pt / 15pt
    rPr.append(sz)
    szCs = OxmlElement('w:szCs'); szCs.set(qn('w:val'), '32' if not indent else '30')
    rPr.append(szCs)
    if bold:
        b = OxmlElement('w:b'); rPr.append(b)
        bCs = OxmlElement('w:bCs'); rPr.append(bCs)
    r.append(rPr)
    t = OxmlElement('w:t')
    t.set(qn('xml:space'), 'preserve')
    t.text = text + "\t" + str(page)
    r.append(t)
    p.append(r)
    return p


toc_field_para = d.paragraphs[28]
assert toc_field_para.text == ''
anchor = toc_field_para._element

new_elements = [make_toc_paragraph(indent, text, page, bold) for (indent, text, page, bold) in ENTRIES]
for el in new_elements:
    anchor.addprevious(el)
anchor.getparent().remove(anchor)

d.save(PATH)
print("TOC written with", len(ENTRIES), "entries")
