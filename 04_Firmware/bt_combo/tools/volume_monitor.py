# -*- coding: utf-8 -*-
"""
volume_monitor.py -- watch the board while music plays and nobody touches it.

Tells apart the ways the volume can move "by itself":
  - the phone sends AVRC absolute volume   -> "มือถือตั้งระดับเสียง" line
  - a button (or a floating button pin)    -> "ปุ่มตั้งระดับเสียง" line, PINS lines
  - the board resets or the audio starves  -> rst: lines, underrun increases

Does not reset the board.  Every line is stamped with seconds since start, so a
moment the listener noticed ("about 50 s in it got quieter") can be matched up.

    python tools/volume_monitor.py [COM6] [seconds=150]
"""
import re
import sys
import time

import serial

PORT = sys.argv[1] if len(sys.argv) > 1 else "COM6"
DURATION = int(sys.argv[2]) if len(sys.argv) > 2 else 150

s = serial.Serial()
s.port, s.baudrate, s.timeout = PORT, 115200, 0.05
s.dtr = False            # opening the port must not reset the board
s.rts = False
s.open()


def send(text):
    s.write((text + "\n").encode())


INTERESTING = re.compile(
    r"ตั้งระดับเสียง|^UI |^EQ on=|A2DP audio state|A2DP connection|AVRC|^PINS|rst:|"
    r"brownout|Guru|panic|ringbuffer|บูต|เมนู EQ|หลุด|volume=")

t0 = time.time()
for command in ("INFO", "UI", "STAT RESET", "PINS ON"):
    send(command)
    time.sleep(0.2)
next_stat = t0 + 10

counts = {"phone": 0, "button": 0, "ui": 0, "pins": 0, "reset": 0}
last_underruns = None
underrun_jumps = []
pending = b""

with open("volume_monitor.log", "w", encoding="utf-8") as log:
    while time.time() - t0 < DURATION:
        n = s.in_waiting
        pending += s.read(n if n else 1)
        while b"\n" in pending:
            raw, pending = pending.split(b"\n", 1)
            line = raw.decode("utf-8", errors="replace").rstrip("\r")
            el = time.time() - t0
            log.write("%6.1f %s\n" % (el, line))
            if "มือถือตั้งระดับเสียง" in line:
                counts["phone"] += 1
            elif "ตั้งระดับเสียง" in line:
                counts["button"] += 1
            if line.startswith("UI "):
                counts["ui"] += 1
            if line.startswith("PINS") and el > 2:
                counts["pins"] += 1
            if "rst:" in line:
                counts["reset"] += 1
            if line.startswith("EVT BUF"):
                parts = line.split()
                if len(parts) > 7:
                    u = int(parts[6])
                    if last_underruns is not None and u > last_underruns:
                        underrun_jumps.append((round(el), u - last_underruns))
                    last_underruns = u
            if INTERESTING.search(line) and not line.startswith("EVT BUF"):
                print("%6.1f  %s" % (el, line[:170]), flush=True)
        if time.time() >= next_stat:
            send("STAT")
            next_stat += 10

    send("PINS OFF")
    time.sleep(0.3)
s.close()

print()
print("SUMMARY over %d s" % DURATION)
print("  volume set by the phone   : %d" % counts["phone"])
print("  volume set by the buttons : %d" % counts["button"])
print("  button pin changes        : %d" % counts["pins"])
print("  board resets              : %d" % counts["reset"])
print("  underrun increases        : %s" % (underrun_jumps or "none"))
