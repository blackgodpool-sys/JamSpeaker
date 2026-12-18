# -*- coding: utf-8 -*-
"""
Stage 6: add real hyperlinks to the References table (slide with
"เอกสารอ้างอิง") so each source name is clickable and opens the actual
article. URLs verified via web search before adding.
"""
from pptx import Presentation
from pptx.dml.color import RGBColor

PATH = "C:/Users/SOMDUI/Downloads/BLE_JoyController_Presentation_v3.pptx"

LINK_BLUE = RGBColor(0x1B, 0x5F, 0xAF)

URLS = {
    "Punch Through — BLE Connection Parameters": "https://punchthrough.com/ble-connection-parameters-guide/",
    "Memfault — A Practical Guide to BLE Throughput": "https://interrupt.memfault.com/blog/ble-throughput-primer",
    "Qualcomm — aptX Low Latency": "https://www.aptx.com/aptx-low-latency",
    "audioXpress — LC3 และ LE Audio": "https://audioxpress.com/article/low-latency-gaming-and-hearing-aids-next-drivers-for-bluetooth-low-energy-and-le-audio",
    "RTINGS — Bluetooth Connectivity Tests": "https://www.rtings.com/headphones/tests/connectivity/bluetooth-connection",
}

prs = Presentation(PATH)

target_slide = None
for sl in prs.slides:
    for sh in sl.shapes:
        if sh.has_text_frame and "เอกสารอ้างอิง" in sh.text_frame.text and sh.shape_type is not None and "References" not in sh.text_frame.text:
            pass
for sl in prs.slides:
    has_table = any(sh.has_table for sh in sl.shapes if sh.shape_type == 19)
    has_title = any(sh.has_text_frame and "แยกระดับความน่าเชื่อถือของแหล่ง" in sh.text_frame.text for sh in sl.shapes)
    if has_table and has_title:
        target_slide = sl
        break

assert target_slide is not None, "references slide not found"

table_shape = None
for sh in target_slide.shapes:
    if sh.shape_type == 19:  # TABLE
        table_shape = sh
        break
assert table_shape is not None

table = table_shape.table
linked = 0
for row in table.rows:
    cell = row.cells[1]  # "แหล่งอ้างอิง" column
    text = cell.text_frame.text.strip()
    if text in URLS:
        url = URLS[text]
        for p in cell.text_frame.paragraphs:
            for r in p.runs:
                if r.text.strip():
                    r.hyperlink.address = url
                    r.font.underline = True
                    r.font.color.rgb = LINK_BLUE
        linked += 1
        print("linked:", text, "->", url)

print("total linked:", linked)
prs.save(PATH)
print("saved back to", PATH)
