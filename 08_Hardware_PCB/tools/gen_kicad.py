# -*- coding: utf-8 -*-
"""gen_kicad.py -- build the KiCad project for JamAmp v1 from one source table.

Everything downstream (symbol library, schematic, netlist, BOM) is generated
from COMPONENTS below, so the connection document and the KiCad files cannot
drift apart: change the table, run this, and all of them move together.

    python tools/gen_kicad.py

The schematic is drawn in "label style": every pin gets a short stub and a
global label carrying the net name, instead of wires running across the sheet.
It is less pretty than a hand-drawn schematic and much harder to get wrong,
which matters because this file is written by a script and not by a person
looking at it.

Written for the KiCad 8 file format; KiCad 9 opens it and offers to update.
"""
import csv
import hashlib
import io
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "KiCad", "JamAmp_v1")
LIBNAME = "JamAmp"
PROJECT = "JamAmp_v1"

# Footprints are placeholders where the part is a module on pin sockets: the
# names must be checked against the installed KiCad footprint libraries before
# the board is sent out.
FP = {
    "hdr15": "Connector_PinSocket_2.54mm:PinSocket_1x15_P2.54mm_Vertical",
    "hdr9":  "Connector_PinSocket_2.54mm:PinSocket_1x09_P2.54mm_Vertical",
    "hdr7":  "Connector_PinSocket_2.54mm:PinSocket_1x07_P2.54mm_Vertical",
    "hdr4":  "Connector_PinSocket_2.54mm:PinSocket_1x04_P2.54mm_Vertical",
    "hdr2":  "Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical",
    "term2": "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-2-5.08_1x02_P5.08mm_Horizontal",
    "jack":  "Connector_BarrelJack:BarrelJack_Horizontal",
    "r":     "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal",
    "cer":   "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm",
    "el100": "Capacitor_THT:CP_Radial_D6.3mm_P2.50mm",
    "el1000": "Capacitor_THT:CP_Radial_D10.0mm_P5.00mm",
    "led":   "LED_THT:LED_D3.0mm",
    "sma":   "Diode_SMD:D_SMA",
    "ptc":   "Resistor_THT:R_Axial_DIN0309_L9.0mm_D3.2mm_P12.70mm_Horizontal",
    "btn":   "Button_Switch_THT:SW_PUSH_6mm",
    "tp":    "TestPoint:TestPoint_Pad_D2.0mm",
}

NC = None          # pin left unconnected on purpose

# --- the one source of truth ---------------------------------------------
# ref, symbol name, value, footprint, [(pin name, net or NC), ...]
COMPONENTS = [
    ("U1A", "DEVKIT_L", "ESP32 DevKit V1 (แถวซ้าย)", FP["hdr15"], [
        ("3V3", "V3"), ("EN", NC), ("GPIO36", NC), ("GPIO39", NC),
        ("GPIO34", "TFT_TIRQ"), ("GPIO35", NC), ("GPIO32", "TFT_TCS"),
        ("GPIO33", "TFT_BLCTL"), ("GPIO25", "AMP_DIN"), ("GPIO26", "AMP_BCLK"),
        ("GPIO27", "AMP_LRC"), ("GPIO14", "TFT_SCLK"), ("GPIO12", NC),
        ("GPIO13", "TFT_MOSI"), ("GND", "GND"),
    ]),
    ("U1B", "DEVKIT_R", "ESP32 DevKit V1 (แถวขวา)", FP["hdr15"], [
        ("VIN_5V", "V5_MCU"), ("GND", "GND"), ("GPIO23", "TFT_MISO"),
        ("GPIO22", "TFT_CS"), ("GPIO1_TX", NC), ("GPIO3_RX", NC),
        ("GPIO21", "BTN_E"), ("GPIO19", "BTN_D"), ("GPIO18", "BTN_S"),
        ("GPIO5", "BTN_A"), ("GPIO17", "BTN_W"), ("GPIO16", "TFT_RST"),
        ("GPIO4", "TFT_DC"), ("GPIO0", NC), ("GPIO2", NC),
    ]),
    ("U2", "AMP", "MAX98357A ซ้าย", FP["hdr9"], [
        ("LRC", "AMP_LRC"), ("BCLK", "AMP_BCLK"), ("DIN", "AMP_DIN"),
        ("GAIN", "GAIN_L"), ("SD", "SD_L"), ("GND", "GND"), ("VIN", "V5"),
        ("OUT_P", "SPK_L_P"), ("OUT_N", "SPK_L_N"),
    ]),
    ("U3", "AMP", "MAX98357A ขวา", FP["hdr9"], [
        ("LRC", "AMP_LRC"), ("BCLK", "AMP_BCLK"), ("DIN", "AMP_DIN"),
        ("GAIN", "GAIN_R"), ("SD", "SD_R"), ("GND", "GND"), ("VIN", "V5"),
        ("OUT_P", "SPK_R_P"), ("OUT_N", "SPK_R_N"),
    ]),
    ("PS1", "MOD4", "โมดูลลดแรงดัน 5V 3A", FP["hdr4"], [
        ("IN_P", "BUCK_IN"), ("IN_N", "GND"), ("OUT_P", "V5"), ("OUT_N", "GND"),
    ]),
    ("CH1", "MOD4", "TP5100 ชาร์จ 2 เซลล์", FP["hdr4"], [
        ("IN_P", "DCIN"), ("IN_N", "GND"), ("BAT_P", "VBAT"), ("BAT_N", "GND"),
    ]),
    ("J1", "CONN2", "ขั้วแบตเตอรี่ 2S", FP["term2"], [("1", "VBAT"), ("2", "GND")]),
    ("J6", "CONN2", "แจ็ค DC 12V เข้าชาร์จ", FP["jack"], [("1", "DCIN"), ("2", "GND")]),
    ("SW1", "CONN2", "สวิตช์เปิดปิด (ต่อสายออกหน้ากล่อง)", FP["hdr2"],
     [("1", "VBAT"), ("2", "SW_OUT")]),
    ("F1", "FUSE", "ฟิวส์ PTC 3A", FP["ptc"], [("1", "SW_OUT"), ("2", "BUCK_IN")]),
    ("D1", "DIODE", "SS34", FP["sma"], [("A", "V5"), ("K", "D1_K")]),
    ("JP1", "CONN2", "จัมเปอร์ตัดไฟ DevKit (ถอดก่อนเสียบ USB)", FP["hdr2"],
     [("1", "D1_K"), ("2", "V5_MCU")]),
    ("C1", "CPOL", "100uF 16V", FP["el100"], [("+", "BUCK_IN"), ("-", "GND")]),
    ("C2", "CAP", "100nF", FP["cer"], [("1", "BUCK_IN"), ("2", "GND")]),
    ("C3", "CPOL", "1000uF 10V low ESR", FP["el1000"], [("+", "V5"), ("-", "GND")]),
    ("C4", "CAP", "100nF", FP["cer"], [("1", "V5"), ("2", "GND")]),
    ("C5", "CPOL", "100uF 10V (ขาแอมป์ซ้าย)", FP["el100"], [("+", "V5"), ("-", "GND")]),
    ("C6", "CAP", "100nF", FP["cer"], [("1", "V5"), ("2", "GND")]),
    ("C7", "CPOL", "100uF 10V (ขาแอมป์ขวา)", FP["el100"], [("+", "V5"), ("-", "GND")]),
    ("C8", "CAP", "100nF", FP["cer"], [("1", "V5"), ("2", "GND")]),
    ("R1", "RES", "10k (เลือกช่องซ้าย)", FP["r"], [("1", "SD_L"), ("2", "V5")]),
    ("R2", "RES", "1M (เลือกช่องขวา)", FP["r"], [("1", "SD_R"), ("2", "V5")]),
    ("R3", "RES", "100k ไม่ใส่ก็ได้ (เกน 6dB ซ้าย)", FP["r"], [("1", "GAIN_L"), ("2", "V5")]),
    ("R13", "RES", "100k ไม่ใส่ก็ได้ (เกน 6dB ขวา)", FP["r"], [("1", "GAIN_R"), ("2", "V5")]),
    ("R4", "RES", "1k", FP["r"], [("1", "V5"), ("2", "LED_A")]),
    ("D2", "LED", "LED เขียว แสดงเปิดเครื่อง", FP["led"], [("A", "LED_A"), ("K", "GND")]),
    ("R7", "RES", "1k (ไฟหลังจอ)", FP["r"], [("1", "TFT_BLCTL"), ("2", "TFT_BL")]),
    ("J2", "CONN2", "ลำโพงซ้าย", FP["term2"], [("1", "SPK_L_P"), ("2", "SPK_L_N")]),
    ("J3", "CONN2", "ลำโพงขวา", FP["term2"], [("1", "SPK_R_P"), ("2", "SPK_R_N")]),
    ("J4", "CONN9", "คอนเนกเตอร์จอ TFT (SPI)", FP["hdr9"], [
        ("3V3", "V3"), ("GND", "GND"), ("CS", "TFT_CS"), ("DC", "TFT_DC"),
        ("RST", "TFT_RST"), ("SCLK", "TFT_SCLK"), ("MOSI", "TFT_MOSI"),
        ("MISO", "TFT_MISO"), ("BL", "TFT_BL"),
    ]),
    ("J5", "CONN2", "ทัชสกรีน", FP["hdr2"], [("1", "TFT_TCS"), ("2", "TFT_TIRQ")]),
    ("TP1", "TP", "จุดวัด V5", FP["tp"], [("1", "V5")]),
    ("TP2", "TP", "จุดวัด VBAT", FP["tp"], [("1", "VBAT")]),
    ("TP3", "TP", "จุดวัด GND", FP["tp"], [("1", "GND")]),
    ("TP4", "TP", "จุดวัด 3V3", FP["tp"], [("1", "V3")]),
]

for ref, _sym, _val, _fp, pins in COMPONENTS:
    pass

# buttons and their pull-ups / debounce caps, generated so the five stay identical
BUTTONS = [("W", "SW2", "R8", "C9"), ("A", "SW3", "R9", "C10"),
           ("S", "SW4", "R10", "C11"), ("D", "SW5", "R11", "C12"),
           ("E", "SW6", "R12", "C13")]
for name, sw, rp, cp in BUTTONS:
    net = "BTN_" + name
    COMPONENTS.append((sw, "BTN", "ปุ่ม " + name, FP["btn"], [("1", net), ("2", "GND")]))
    COMPONENTS.append((rp, "RES", "10k", FP["r"], [("1", net), ("2", "V3")]))
    COMPONENTS.append((cp, "CAP", "100nF", FP["cer"], [("1", net), ("2", "GND")]))

# --- symbol shapes --------------------------------------------------------
PITCH = 2.54


def uuid_for(text):
    """Stable UUIDs: regenerating the project must not churn every line."""
    h = hashlib.md5(text.encode("utf-8")).hexdigest()
    return "%s-%s-%s-%s-%s" % (h[0:8], h[8:12], h[12:16], h[16:20], h[20:32])


REF_PREFIX = {
    "DEVKIT_L": "U", "DEVKIT_R": "U", "AMP": "U", "MOD4": "PS",
    "RES": "R", "CAP": "C", "CPOL": "C", "LED": "D", "DIODE": "D",
    "BTN": "SW", "CONN2": "J", "CONN9": "J", "FUSE": "F", "TP": "TP",
}


def symbol_pins(sym):
    """Pin names per symbol type, taken from the first component that uses it."""
    for ref, s, _v, _f, pins in COMPONENTS:
        if s == sym:
            return [p for p, _n in pins]
    return []


def symbol_def(sym, inside_schematic):
    """One library symbol: a box with every pin on the left edge."""
    names = symbol_pins(sym)
    height = max(len(names), 1) * PITCH
    body_w = 25.4 if len(names) > 4 else 20.32
    name = ("%s:%s" % (LIBNAME, sym)) if inside_schematic else sym
    out = []
    out.append('    (symbol "%s" (pin_names (offset 0.508)) (exclude_from_sim no)'
               ' (in_bom yes) (on_board yes)' % name)
    out.append('      (property "Reference" "%s" (at 0 %.2f 0)'
               ' (effects (font (size 1.27 1.27)) (justify left)))'
               % (REF_PREFIX.get(sym, "X"), PITCH))
    out.append('      (property "Value" "%s" (at 0 %.2f 0)'
               ' (effects (font (size 1.27 1.27)) (justify left)))' % (sym, -height - PITCH))
    out.append('      (property "Footprint" "" (at 0 0 0)'
               ' (effects (font (size 1.27 1.27)) (hide yes)))')
    out.append('      (property "Datasheet" "" (at 0 0 0)'
               ' (effects (font (size 1.27 1.27)) (hide yes)))')
    out.append('      (property "Description" "" (at 0 0 0)'
               ' (effects (font (size 1.27 1.27)) (hide yes)))')
    out.append('      (symbol "%s_0_1"' % sym)
    out.append('        (rectangle (start 0 0) (end %.2f %.2f)'
               ' (stroke (width 0.254) (type default)) (fill (type background)))'
               % (body_w, -height - PITCH))
    out.append('      )')
    out.append('      (symbol "%s_1_1"' % sym)
    for i, pn in enumerate(names):
        y = -PITCH * (i + 1)
        out.append('        (pin passive line (at %.2f %.2f 0) (length 5.08)'
                   % (-5.08, y))
        out.append('          (name "%s" (effects (font (size 1.016 1.016))))' % pn)
        out.append('          (number "%d" (effects (font (size 1.016 1.016))))' % (i + 1))
        out.append('        )')
    out.append('      )')
    out.append('    )')
    return "\n".join(out)


def pin_xy(origin_x, origin_y, index):
    """Where a pin lands on the sheet.

    Library Y counts upwards, sheet Y counts downwards, so the sign flips."""
    return origin_x - 5.08, origin_y + PITCH * (index + 1)


# --- file writers ---------------------------------------------------------
def write_symbol_library(path):
    syms = []
    seen = set()
    for _ref, sym, _v, _f, _p in COMPONENTS:
        if sym not in seen:
            seen.add(sym)
            syms.append(symbol_def(sym, inside_schematic=False))
    body = "\n".join(syms)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write('(kicad_symbol_lib (version 20231120) (generator "jamamp_gen")'
                ' (generator_version "8.0")\n%s\n)\n' % body)


def layout():
    """Place the components in columns; returns ref -> (x, y)."""
    pos = {}
    x, y = 40.0, 30.0
    col_w = 70.0
    for ref, sym, _v, _f, pins in COMPONENTS:
        h = (len(pins) + 3) * PITCH
        if y + h > 390.0:                 # A2 sheet is 594 x 420 mm
            y = 30.0
            x += col_w
        pos[ref] = (x, y)
        y += h
    return pos


def write_schematic(path):
    pos = layout()
    seen = set()
    lib_syms = []
    for _ref, sym, _v, _f, _p in COMPONENTS:
        if sym not in seen:
            seen.add(sym)
            lib_syms.append(symbol_def(sym, inside_schematic=True))

    parts, wires, labels = [], [], []
    for ref, sym, value, fp, pins in COMPONENTS:
        ox, oy = pos[ref]
        uid = uuid_for("sym" + ref)
        p = []
        p.append('  (symbol (lib_id "%s:%s") (at %.2f %.2f 0) (unit 1)'
                 % (LIBNAME, sym, ox, oy))
        p.append('    (exclude_from_sim no) (in_bom yes) (on_board yes) (dnp no)')
        p.append('    (uuid "%s")' % uid)
        p.append('    (property "Reference" "%s" (at %.2f %.2f 0)'
                 ' (effects (font (size 1.27 1.27)) (justify left)))'
                 % (ref, ox, oy - 2.54))
        p.append('    (property "Value" "%s" (at %.2f %.2f 0)'
                 ' (effects (font (size 1.27 1.27)) (justify left)))'
                 % (value, ox, oy - 0.5))
        p.append('    (property "Footprint" "%s" (at %.2f %.2f 0)'
                 ' (effects (font (size 1.27 1.27)) (hide yes)))' % (fp, ox, oy))
        p.append('    (property "Datasheet" "" (at %.2f %.2f 0)'
                 ' (effects (font (size 1.27 1.27)) (hide yes)))' % (ox, oy))
        for i, _pn in enumerate(pins):
            p.append('    (pin "%d" (uuid "%s"))' % (i + 1, uuid_for("pin%s%d" % (ref, i))))
        p.append('    (instances (project "%s" (path "/" (reference "%s") (unit 1))))'
                 % (PROJECT, ref))
        p.append('  )')
        parts.append("\n".join(p))

        for i, (_pn, net) in enumerate(pins):
            if net is None:
                continue
            px, py = pin_xy(ox, oy, i)
            lx = px - 5.08
            wires.append('  (wire (pts (xy %.2f %.2f) (xy %.2f %.2f))'
                         ' (stroke (width 0) (type default)) (uuid "%s"))'
                         % (px, py, lx, py, uuid_for("w%s%d" % (ref, i))))
            labels.append('  (global_label "%s" (shape bidirectional) (at %.2f %.2f 180)'
                          ' (fields_autoplaced yes)'
                          ' (effects (font (size 1.27 1.27)) (justify right))'
                          ' (uuid "%s")\n'
                          '    (property "Intersheetrefs" "${INTERSHEET_REFS}"'
                          ' (at %.2f %.2f 0) (effects (font (size 1.27 1.27)) (hide yes)))\n  )'
                          % (net, lx, py, uuid_for("l%s%d" % (ref, i)), lx, py))

    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write('(kicad_sch (version 20231120) (generator "jamamp_gen")'
                ' (generator_version "8.0")\n')
        f.write('  (uuid "%s")\n' % uuid_for("sheet"))
        f.write('  (paper "A2")\n')
        f.write('  (title_block (title "JamAmp v1 - แอมป์ไร้สาย Litejam")'
                ' (date "2026-10-08") (rev "v1")'
                ' (comment 1 "สร้างโดย tools/gen_kicad.py จากตารางเชื่อมต่อ")'
                ' (comment 2 "ตรวจ footprint และลำดับขา DevKit ก่อนสั่งผลิต"))\n')
        f.write('  (lib_symbols\n%s\n  )\n' % "\n".join(lib_syms))
        f.write("\n".join(wires) + "\n")
        f.write("\n".join(labels) + "\n")
        f.write("\n".join(parts) + "\n")
        f.write('  (sheet_instances (path "/" (page "1")))\n')
        f.write(')\n')


def nets_from_table():
    nets = {}
    for ref, _sym, _v, _f, pins in COMPONENTS:
        for i, (_pn, net) in enumerate(pins):
            if net is None:
                continue
            nets.setdefault(net, []).append((ref, i + 1))
    return nets


def write_netlist(path):
    nets = nets_from_table()
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write('(export (version "E")\n')
        f.write('  (design (source "%s.kicad_sch") (date "2026-10-08")'
                ' (tool "jamamp_gen"))\n' % PROJECT)
        f.write('  (components\n')
        for ref, sym, value, fp, _pins in COMPONENTS:
            f.write('    (comp (ref "%s") (value "%s") (footprint "%s")\n'
                    '      (libsource (lib "%s") (part "%s") (description ""))\n'
                    '      (sheetpath (names "/") (tstamps "/")) (tstamps "%s"))\n'
                    % (ref, value, fp, LIBNAME, sym, uuid_for("sym" + ref)))
        f.write('  )\n  (nets\n')
        for code, (net, nodes) in enumerate(sorted(nets.items()), start=1):
            f.write('    (net (code "%d") (name "%s")\n' % (code, net))
            for ref, pin in nodes:
                f.write('      (node (ref "%s") (pin "%d") (pintype "passive"))\n' % (ref, pin))
            f.write('    )\n')
        f.write('  )\n)\n')


def write_project(path):
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write('{\n  "board": {},\n  "libraries": {"pinned_footprint_libs": [],'
                ' "pinned_symbol_libs": []},\n'
                '  "meta": {"filename": "%s.kicad_pro", "version": 1},\n'
                '  "schematic": {},\n'
                '  "sheets": [["%s", "Root"]],\n  "text_variables": {}\n}\n'
                % (PROJECT, uuid_for("sheet")))


def write_lib_table(path):
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write('(sym_lib_table\n  (version 7)\n'
                '  (lib (name "%s")(type "KiCad")(uri "${KIPRJMOD}/library/%s.kicad_sym")'
                '(options "")(descr "สัญลักษณ์เฉพาะของโปรเจกต์ JamAmp"))\n)\n'
                % (LIBNAME, LIBNAME))


def write_bom(path):
    rows = {}
    for ref, _sym, value, fp, _pins in COMPONENTS:
        rows.setdefault((value, fp), []).append(ref)
    with io.open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["ค่า/อุปกรณ์", "จำนวน", "ตำแหน่งบนบอร์ด", "footprint"])
        for (value, fp), refs in sorted(rows.items()):
            w.writerow([value, len(refs), " ".join(sorted(refs)), fp])


def main():
    os.makedirs(os.path.join(OUT, "library"), exist_ok=True)
    write_symbol_library(os.path.join(OUT, "library", LIBNAME + ".kicad_sym"))
    write_schematic(os.path.join(OUT, PROJECT + ".kicad_sch"))
    write_netlist(os.path.join(OUT, PROJECT + ".net"))
    write_project(os.path.join(OUT, PROJECT + ".kicad_pro"))
    write_lib_table(os.path.join(OUT, "sym-lib-table"))
    write_bom(os.path.join(OUT, "BOM.csv"))

    nets = nets_from_table()
    single = [n for n, v in nets.items() if len(v) < 2]
    print("ชิ้นส่วน %d ตัว, สัญญาณ %d เส้น, ขาที่ต่อ %d ขา"
          % (len(COMPONENTS), len(nets), sum(len(v) for v in nets.values())))
    if single:
        print("เส้นที่มีขาเดียว (ตรวจดู):", ", ".join(single))
    print("เขียนไฟล์ลง", OUT)


if __name__ == "__main__":
    main()
