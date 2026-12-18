# -*- coding: utf-8 -*-
"""check_kicad_sch.py -- read the generated schematic back and prove it matches.

gen_kicad.py writes the schematic from a table; believing the output because
the script "looks right" is exactly the mistake this project keeps paying for.
So this reads JamAmp_v1.kicad_sch as a stranger would: it parses the file,
works out where every pin physically lands on the sheet, follows the stub wires
to the labels, rebuilds the net list from geometry alone, and compares that with
the source table.

    python tools/check_kicad_sch.py

What it can prove: the geometry connects the pins to the nets intended, every
symbol used exists in the file's own library, and the parentheses balance.
What it cannot prove: that KiCad itself accepts the file.  That needs KiCad,
which is not installed on this machine -- open the project once and confirm.
"""
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import gen_kicad                                     # the source of truth

SCH = os.path.join(os.path.dirname(HERE), "KiCad", "JamAmp_v1", "JamAmp_v1.kicad_sch")
TOL = 0.001                                          # mm, for comparing coordinates


# --- the smallest s-expression reader that does the job -------------------
def parse(text):
    tokens, i, n = [], 0, len(text)
    stack, cur = [], []
    while i < n:
        c = text[i]
        if c == "(":
            stack.append(cur)
            cur = []
            i += 1
        elif c == ")":
            if not stack:
                raise ValueError("ปิดวงเล็บเกินที่ตำแหน่ง %d" % i)
            parent = stack.pop()
            parent.append(cur)
            cur = parent
            i += 1
        elif c == '"':
            j = i + 1
            out = []
            while j < n and text[j] != '"':
                if text[j] == "\\":
                    out.append(text[j + 1])
                    j += 2
                else:
                    out.append(text[j])
                    j += 1
            cur.append("".join(out))
            i = j + 1
        elif c.isspace():
            i += 1
        else:
            j = i
            while j < n and not text[j].isspace() and text[j] not in '()"':
                j += 1
            cur.append(text[i:j])
            i = j
    if stack:
        raise ValueError("วงเล็บเปิดค้างอยู่ %d อัน" % len(stack))
    return cur


def tag(node):
    return node[0] if node and isinstance(node[0], str) else None


def children(node, name):
    return [c for c in node if isinstance(c, list) and tag(c) == name]


def first(node, name):
    got = children(node, name)
    return got[0] if got else None


def prop(node, name):
    for p in children(node, "property"):
        if len(p) > 2 and p[1] == name:
            return p[2]
    return None


def key(x, y):
    return (round(float(x) / TOL), round(float(y) / TOL))


def main():
    text = io.open(SCH, encoding="utf-8").read()
    top = parse(text)[0]
    if tag(top) != "kicad_sch":
        print("FAIL: ไฟล์ไม่ได้เริ่มด้วย kicad_sch")
        return 1

    # 1. library symbols inside the file: pin offsets per symbol
    lib = {}
    libnode = first(top, "lib_symbols")
    if libnode is None:
        print("FAIL: ไม่มี lib_symbols ในไฟล์")
        return 1
    for sym in children(libnode, "symbol"):
        name = sym[1]
        pins = {}
        for sub in children(sym, "symbol"):
            for pin in children(sub, "pin"):
                at = first(pin, "at")
                num = first(pin, "number")
                if at and num:
                    pins[num[1]] = (float(at[1]), float(at[2]))
        if pins:
            lib[name] = pins

    # 2. where each instance puts its pins
    pin_at = {}                                      # point -> list of (ref, pin)
    instances = 0
    missing_lib = []
    for sym in children(top, "symbol"):
        lib_id = first(sym, "lib_id")
        at = first(sym, "at")
        if not lib_id or not at:
            continue
        ref = prop(sym, "Reference")
        name = lib_id[1]
        if name not in lib:
            missing_lib.append((ref, name))
            continue
        instances += 1
        ox, oy = float(at[1]), float(at[2])
        for num, (px, py) in lib[name].items():
            pin_at.setdefault(key(ox + px, oy - py), []).append((ref, num))

    # 3. wires and labels
    edges = []
    for w in children(top, "wire"):
        pts = first(w, "pts")
        xy = children(pts, "xy") if pts else []
        if len(xy) == 2:
            edges.append((key(xy[0][1], xy[0][2]), key(xy[1][1], xy[1][2])))
    label_at = {}
    for lab in children(top, "global_label") + children(top, "label"):
        at = first(lab, "at")
        if at:
            label_at.setdefault(key(at[1], at[2]), []).append(lab[1])

    # 4. follow the wires: union-find over points
    parent = {}

    def find(a):
        parent.setdefault(a, a)
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a, b):
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb

    for a, b in edges:
        union(a, b)
    for p in list(pin_at) + list(label_at):
        find(p)

    groups = {}
    for p in parent:
        groups.setdefault(find(p), []).append(p)

    # 5. rebuild the nets from geometry
    built = {}
    orphan_pins, nameless, clashes = [], [], []
    for root, pts in groups.items():
        names, pins = set(), []
        for p in pts:
            names.update(label_at.get(p, []))
            pins.extend(pin_at.get(p, []))
        if not pins:
            continue
        if not names:
            orphan_pins.extend(pins)
            continue
        if len(names) > 1:
            clashes.append((sorted(names), pins))
            continue
        built.setdefault(names.pop(), set()).update(pins)
    for p, names in label_at.items():
        if not any(q in pin_at for q in groups.get(find(p), [])):
            nameless.extend(names)

    # 6. the same nets straight from the table, plus the pins meant to stay open
    want = {}
    want_open = set()
    for ref, _sym, _v, _fp, pins in gen_kicad.COMPONENTS:
        for i, (_pn, net) in enumerate(pins):
            if net is None:
                want_open.add((ref, str(i + 1)))
            else:
                want.setdefault(net, set()).add((ref, str(i + 1)))

    # A pin with neither wire nor label is simply an unconnected pin.  That is a
    # fault only if the table expected it to be connected.
    really_orphan = sorted(set(orphan_pins) - want_open)
    left_open = sorted(set(orphan_pins) & want_open)

    ok = True
    print("ชิ้นส่วนที่วางในไฟล์            %d (ตาราง %d)"
          % (instances, len(gen_kicad.COMPONENTS)))
    print("สัญลักษณ์ในไฟล์                %d แบบ" % len(lib))
    print("เส้นลวด                       %d" % len(edges))
    print("ป้ายชื่อสัญญาณ                 %d" % sum(len(v) for v in label_at.values()))
    print("สัญญาณที่สร้างได้จากเรขาคณิต     %d (ตาราง %d)" % (len(built), len(want)))

    if missing_lib:
        ok = False
        print("FAIL: ใช้สัญลักษณ์ที่ไม่มีในไฟล์:", missing_lib[:5])
    for net in sorted(set(list(built) + list(want))):
        a, b = built.get(net, set()), want.get(net, set())
        if a != b:
            ok = False
            print("FAIL: สัญญาณ %s ไม่ตรง" % net)
            if b - a:
                print("      ขาที่ควรมีแต่หาไม่เจอ:", sorted(b - a))
            if a - b:
                print("      ขาที่เกินมา:", sorted(a - b))
    if really_orphan:
        ok = False
        print("FAIL: ขาที่ควรต่อแต่ไม่มีป้ายชื่อ:", really_orphan[:10])
    if len(left_open) != len(want_open):
        ok = False
        print("FAIL: ขาที่ตั้งใจปล่อยว่างไม่ครบ: พบ %d ควรเป็น %d"
              % (len(left_open), len(want_open)))
    if clashes:
        ok = False
        print("FAIL: จุดที่มีป้ายชื่อชนกัน:", clashes[:3])
    if nameless:
        print("หมายเหตุ: ป้ายชื่อที่ไม่ได้ต่อขาใด:", sorted(set(nameless))[:10])

    # pins deliberately left open
    nc = sum(1 for _r, _s, _v, _f, pins in gen_kicad.COMPONENTS
             for _pn, net in pins if net is None)
    print("ขาที่ตั้งใจปล่อยว่าง              %d" % nc)
    print()
    print("RESULT:", "PASS - ไฟล์ตรงกับตารางทุกเส้น" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
