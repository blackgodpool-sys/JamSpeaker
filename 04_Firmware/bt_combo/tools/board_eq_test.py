# -*- coding: utf-8 -*-
"""On-board acceptance run for the EQ + button menu (plan steps 1, 2 and 5).

Needs nothing playing over Bluetooth.  Leaves the board with the EQ flat and
saved, exactly as a fresh flash would be.
"""
import re
import sys
import time

import serial

PORT = sys.argv[1] if len(sys.argv) > 1 else "COM6"
results = []


def verdict(name, ok, detail=""):
    results.append((name, ok))
    print("[%s] %s %s" % ("PASS" if ok else "FAIL", name, detail))


class Board:
    def __init__(self, port):
        self.s = serial.Serial(port, 115200, timeout=0.05)
        self.log = []

    def reset(self):
        self.s.dtr = False
        self.s.rts = False
        time.sleep(0.2)
        self.s.rts = True
        time.sleep(0.15)
        self.s.rts = False
        self.s.reset_input_buffer()

    def pump(self, seconds):
        end = time.time() + seconds
        buf = b""
        while time.time() < end:
            n = self.s.in_waiting
            buf += self.s.read(n if n else 1)
        lines = buf.decode("utf-8", errors="replace").splitlines()
        self.log.extend(lines)
        return lines

    def until(self, pattern, timeout):
        """Read until a line matches; returns (match_line or None, lines seen)."""
        rx = re.compile(pattern)
        seen, pending = [], b""
        end = time.time() + timeout
        while time.time() < end:
            n = self.s.in_waiting
            pending += self.s.read(n if n else 1)
            while b"\n" in pending:
                raw, pending = pending.split(b"\n", 1)
                line = raw.decode("utf-8", errors="replace").rstrip("\r")
                seen.append(line)
                self.log.append(line)
                if rx.search(line):
                    return line, seen
        return None, seen

    def cmd(self, text, pattern, timeout=3.0):
        self.s.reset_input_buffer()
        self.s.write((text + "\n").encode())
        return self.until(pattern, timeout)

    def close(self):
        self.s.close()


BAD = re.compile(r"Guru Meditation|panic|abort\(\)|stack overflow|assert failed|Backtrace")

b = Board(PORT)

# 1) boot ---------------------------------------------------------------
b.reset()
boot = b.pump(7.0)
crash = [l for l in boot if BAD.search(l)]
verdict("boot without crash", not crash, crash[0] if crash else "")
eq_line = next((l for l in boot if l.startswith("EQ on=")), None)
verdict("EQ state printed at boot", eq_line is not None, eq_line or "")
heap = next((l for l in boot if "free heap after bring-up" in l), "")
m = re.search(r"(\d+) bytes", heap)
free = int(m.group(1)) if m else 0
# The same firmware boots to one of two heap levels about 2.9 KB apart
# (repeated boots, 2026-09-16), so a single snapshot cannot be held to the
# plan's 5 KB budget alone: allow for that spread as well.
#
# The baseline stepped down once, on 2026-09-28, when the HQ separation
# started allocating its transform buffers: 125.8 KB before, 85.4 KB after
# (test_logs/2026-09-28_hq_separation_board_test.log).  Widening the EQ from
# three bands to seven on 2026-10-19 cost nothing measurable -- 86.6 KB -- so
# the floor is set below the HQ baseline, not the old one.
verdict("free heap >= 80 KB (85364 at the HQ baseline - 5 KB budget)", free >= 80000, "free=%d" % free)
compile_line = next((l for l in boot if "Compile time" in l), "")
print("   ", compile_line.strip())

# 2) EQ TEST ------------------------------------------------------------
line, seen = b.cmd("EQ TEST", r"EQTEST RESULT|EQ TEST refused", timeout=90)
for l in seen:
    if l.startswith("EQTEST"):
        print("   ", l)
verdict("EQ TEST passes", bool(line) and "PASS" in line, line or "no result line")

line, _ = b.cmd("EQ STAT", r"^EQ STAT")
verdict("EQ STAT answers", line is not None, line or "")

# 5) menu through the serial buttons, then persistence across a reset ----
# Start from FLAT whatever was saved before, so the expected values are known.
b.cmd("EQ PRESET FLAT", r"^EQ on=")
steps = [
    ("BTN EL", r"^UI mode=eq sel=100", "hold E opens the menu on the 100 Hz band"),
    ("BTN W", r"^UI mode=eq sel=100 bands=\+1,", "W raises 100 Hz to +1"),
    ("BTN W", r"^UI mode=eq sel=100 bands=\+2,", "W raises 100 Hz to +2"),
    ("BTN W", r"^UI mode=eq sel=100 bands=\+3,", "W raises 100 Hz to +3"),
    ("BTN D", r"^UI mode=eq sel=200 ", "D moves to the 200 Hz band"),
    ("BTN E", r"^UI mode=playback .*unsaved=0", "E closes the menu and saves"),
]
for text, pattern, name in steps:
    line, _ = b.cmd(text, pattern)
    verdict(name, line is not None, line or "")

line, _ = b.cmd("EQ", r"^EQ on=")
verdict("EQ reports 100 Hz +3 saved", bool(line) and "bands=+3," in line and "saved=1" in line, line or "")

b.reset()
boot2 = b.pump(7.0)
crash = [l for l in boot2 if BAD.search(l)]
eq_line = next((l for l in boot2 if l.startswith("EQ on=")), "")
verdict("100 Hz +3 survives a reset", "bands=+3," in eq_line and not crash, eq_line)

# restore ---------------------------------------------------------------
b.cmd("EQ PRESET FLAT", r"^EQ on=")
line, _ = b.cmd("EQ SAVE", r"^EQ on=")
verdict("restored to FLAT and saved", bool(line) and "preset=FLAT" in line and "saved=1" in line, line or "")

b.close()
with open("board_eq_test.log", "w", encoding="utf-8") as fh:
    fh.write("\n".join(b.log))

passed = sum(1 for _, ok in results if ok)
print("\nSUMMARY %d/%d passed  (full serial log: board_eq_test.log)" % (passed, len(results)))
sys.exit(0 if passed == len(results) else 1)
