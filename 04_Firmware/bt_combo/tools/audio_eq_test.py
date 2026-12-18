# -*- coding: utf-8 -*-
"""
audio_eq_test.py -- the EQ under real playback (plan step 3).

Plays nothing itself: pair "ESP32 Speaker LEx" and start music on the phone or
PC first.  Runs FLAT, BASS, FLAT again (A/B/A) and compares dropouts and the
EQ's CPU cost between them.  The board is NOT reset, so the Bluetooth audio
link stays up, and it is left on FLAT without touching the saved setting.

    python tools/audio_eq_test.py [COM6] [seconds_per_phase=45]
"""
import re
import sys
import time

import serial

PORT = sys.argv[1] if len(sys.argv) > 1 else "COM6"
PHASE_S = int(sys.argv[2]) if len(sys.argv) > 2 else 45
WAIT_PLAY_S = 180

s = serial.Serial()
s.port, s.baudrate, s.timeout = PORT, 115200, 0.05
s.dtr = False            # opening the port must not reset the board
s.rts = False
s.open()
log = []


def pump(seconds):
    end = time.time() + seconds
    buf = b""
    while time.time() < end:
        n = s.in_waiting
        buf += s.read(n if n else 1)
    log.extend(buf.decode("utf-8", errors="replace").splitlines())


def cmd(text, pattern, timeout=3.0):
    s.reset_input_buffer()
    s.write((text + "\n").encode())
    rx = re.compile(pattern)
    pending, end = b"", time.time() + timeout
    while time.time() < end:
        n = s.in_waiting
        pending += s.read(n if n else 1)
        while b"\n" in pending:
            raw, pending = pending.split(b"\n", 1)
            line = raw.decode("utf-8", errors="replace").rstrip("\r")
            log.append(line)
            if rx.search(line):
                return line
    return None


def kv(line):
    return dict(re.findall(r"(\w+)=(\S+)", line or ""))


print("waiting up to %d s for music to start on %s ..." % (WAIT_PLAY_S, PORT), flush=True)
deadline = time.time() + WAIT_PLAY_S
while time.time() < deadline:
    if kv(cmd("UI", r"^UI mode=")).get("playing") == "1":
        break
    time.sleep(2)
else:
    print("TIMEOUT: nothing is playing -- pair the speaker and start music, then run again")
    s.close()
    sys.exit(3)

print("music detected;", cmd("EQ", r"^EQ on="), flush=True)

rows = []
for label, preset in (("A  FLAT", "FLAT"), ("B  BASS", "BASS"), ("A' FLAT", "FLAT")):
    cmd("EQ PRESET " + preset, r"^EQ on=")
    cmd("STAT RESET", r"^EVT BUF")
    cmd("EQ STAT RESET", r"^LOG EQ stats reset")
    print("phase %s: %d s ..." % (label, PHASE_S), flush=True)
    pump(PHASE_S)

    buf = (cmd("STAT", r"^EVT BUF") or "").split()
    eq = kv(cmd("EQ STAT", r"^EQ STAT"))
    ui = kv(cmd("UI", r"^UI mode="))
    rows.append({
        "phase": label,
        "playing": ui.get("playing", "?"),
        "underruns": int(buf[6]) if len(buf) > 7 else -1,
        "overruns": int(buf[7]) if len(buf) > 7 else -1,
        "active": eq.get("active", "?"),
        "avg_us": float(eq.get("avg_us", "nan")),
        "max_us": int(eq.get("max_us", "-1")),
        "budget_us": float(eq.get("budget_us", "0")),
        "load_pct": float(eq.get("load_pct", "nan")),
        "clipped": int(eq.get("clipped", "-1")),
        "limited_pct": float(eq.get("limited_pct", "nan")),
        "min_gain_db": float(eq.get("min_gain_db", "nan")),
    })

cmd("EQ PRESET FLAT", r"^EQ on=")
s.close()

print()
print("%-8s %7s %9s %8s %6s %7s %7s %9s %7s" %
      ("phase", "playing", "underrun", "overrun", "eq", "avg_us", "max_us", "load_pct", "clipped"))
for r in rows:
    print("%-8s %7s %9d %8d %6s %7.1f %7d %9.2f %7d" %
          (r["phase"], r["playing"], r["underruns"], r["overruns"], r["active"],
           r["avg_us"], r["max_us"], r["load_pct"], r["clipped"]))

a, b, a2 = rows
checks = [
    ("music kept playing through all three phases", all(r["playing"] == "1" for r in rows)),
    ("EQ was actually running in phase B", b["active"] == "1"),
    ("no sample clipped with BASS", b["clipped"] == 0),
    ("EQ uses under 10% of real time", b["load_pct"] < 10.0),
    ("worst chunk finishes inside its real-time budget", 0 < b["max_us"] < b["budget_us"]),
    ("BASS adds no dropouts beyond the FLAT phases (+2 slack)",
     b["underruns"] <= max(a["underruns"], a2["underruns"]) + 2),
]
print()
for name, ok in checks:
    print("[%s] %s" % ("PASS" if ok else "FAIL", name))
print("limiter with BASS: active on %.2f%% of frames, deepest %.1f dB"
      % (b["limited_pct"], b["min_gain_db"]))
print("added delay from the EQ itself: %.2f ms average, %.2f ms worst chunk"
      % (b["avg_us"] / 1000.0, b["max_us"] / 1000.0))

with open("audio_eq_test.log", "w", encoding="utf-8") as fh:
    fh.write("\n".join(log))
sys.exit(0 if all(ok for _, ok in checks) else 1)
