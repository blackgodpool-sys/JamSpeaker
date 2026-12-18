# -*- coding: utf-8 -*-
"""Read the EQ frequency response off the board, one setting at a time.

The board's own EQ SWEEP runs the production filter code on a steady tone at
each of 31 log-spaced frequencies and prints the level change it measures.  This
drives it through a handful of settings -- flat, one band pushed to each end of
its range, and two presets -- and saves both the raw console log and a JSON file
for plot_eq_sweep.py to draw.

    python tools/eq_sweep_measure.py            # all cases, 61 points
    python tools/eq_sweep_measure.py --points 31   # quicker, coarser

Nothing may be playing: the sweep shares a core with the Bluetooth stack and
refuses while a stream is running.  The board is left flat and saved, the way a
fresh flash would be.
"""
import argparse
import io
import json
import os
import re
import sys
import time

import serial
import serial.tools.list_ports

# The case labels are Thai and the Windows console defaults to cp1252, which
# cannot encode them; without this the run dies on its first progress line.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
PROJ = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))   # ...\_Internship
OUT_JSON = os.path.join(PROJ, "07_Automation_Scripts", "eq_sweep_measured.json")
LOG_DIR = os.path.join(os.path.dirname(HERE), "test_logs")

# Each case: the label that goes on the plot, and the commands that set it up.
# The two extremes of band 1 and the top of band 7 are the ones worth showing:
# they prove the shelves move the whole end of the range, not just the one
# frequency the band is named after.
CASES = [
    ("flat",      "แบนราบ (0 dB ทุกย่าน)",      ["EQ RESET"]),
    ("b1_up",     "100 Hz +12 dB",              ["EQ RESET", "EQ BAND 1 12"]),
    ("b1_down",   "100 Hz -12 dB",              ["EQ RESET", "EQ BAND 1 -12"]),
    ("b7_up",     "6400 Hz +12 dB",             ["EQ RESET", "EQ BAND 7 12"]),
    ("b4_up",     "800 Hz +12 dB",              ["EQ RESET", "EQ BAND 4 12"]),
    # every preset, so the slide can show what each one actually does to the
    # response rather than only listing its name
    ("preset_pop",      "POP",                  ["EQ PRESET POP"]),
    ("preset_rock",     "ROCK",                 ["EQ PRESET ROCK"]),
    ("preset_jazz",     "JAZZ",                 ["EQ PRESET JAZZ"]),
    ("preset_acoustic", "ACOUSTIC",             ["EQ PRESET ACOUSTIC"]),
    ("preset_vocal",    "VOCAL",                ["EQ PRESET VOCAL"]),
    ("preset_bass",     "BASS",                 ["EQ PRESET BASS"]),
]

RX_POINT = re.compile(r"^EQSWEEP\s+([\d.]+)\s+([+-][\d.]+)\s+([+-][\d.]+)\s*$")
RX_BEGIN = re.compile(r"^EQSWEEP begin .*bands=([-+\d,]+)")
RX_END = re.compile(r"^EQSWEEP end max_err=([\d.]+) .*?(PASS|FAIL)")


def pick_port():
    port = os.environ.get("BOARD_PORT", "")
    if port:
        return port
    ports = [p.device for p in serial.tools.list_ports.comports()]
    if not ports:
        raise SystemExit("no serial port found - is the board plugged in?")
    if len(ports) > 1:
        sys.stderr.write("ports: %s - using %s\n" % (", ".join(ports), ports[0]))
    return ports[0]


class Board(object):
    def __init__(self, port):
        self.s = serial.Serial()
        self.s.port, self.s.baudrate, self.s.timeout = port, 115200, 0.05
        self.s.dtr = False          # do not reset the board on open
        self.s.rts = False
        self.s.open()
        self.log = []

    def send(self, line):
        self.log.append("> " + line)
        print("> " + line, flush=True)
        self.s.write((line + "\n").encode("utf-8"))

    def read_until(self, rx, timeout):
        """Collect lines until one matches; returns (match, lines)."""
        seen, pending = [], b""
        end = time.time() + timeout
        while time.time() < end:
            n = self.s.in_waiting
            pending += self.s.read(n if n else 1)
            while b"\n" in pending:
                raw, pending = pending.split(b"\n", 1)
                line = raw.decode("utf-8", "replace").rstrip("\r")
                seen.append(line)
                self.log.append(line)
                m = rx.search(line)
                if m:
                    return m, seen
        return None, seen

    def close(self):
        self.s.close()


def sweep(board, points, timeout):
    board.send("EQ SWEEP %d" % points)
    m, lines = board.read_until(RX_END, timeout)
    if m is None:
        raise SystemExit("the board did not finish the sweep within %d s -- "
                         "is something still playing?" % timeout)
    pts = []
    bands = ""
    for line in lines:
        mb = RX_BEGIN.match(line)
        if mb:
            bands = mb.group(1)
        mp = RX_POINT.match(line)
        if mp:
            pts.append([float(mp.group(1)), float(mp.group(2)), float(mp.group(3))])
    return {
        "bands": bands,
        "points": pts,
        "max_err_db": float(m.group(1)),
        "verdict": m.group(2),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--points", type=int, default=61)
    ap.add_argument("--port", default="")
    args = ap.parse_args()

    port = args.port or pick_port()
    print("port %s, %d points per sweep" % (port, args.points), flush=True)
    board = Board(port)

    # 0.6 s per point measured on the board, plus room for a slow start
    timeout = int(args.points * 1.5) + 30
    out = {"points_per_sweep": args.points, "cases": []}
    try:
        for key, label, setup in CASES:
            print("--- %s ---" % label, flush=True)
            for cmd in setup:
                board.send(cmd)
                board.read_until(re.compile(r"^EQ on="), 5)
            res = sweep(board, args.points, timeout)
            res["key"], res["label"] = key, label
            out["cases"].append(res)
            print("    %s  max_err %.3f dB  %s"
                  % (res["bands"], res["max_err_db"], res["verdict"]), flush=True)

        board.send("EQ RESET")
        board.read_until(re.compile(r"^EQ on="), 5)
        board.send("EQ SAVE")
        board.read_until(re.compile(r"^EQ on="), 5)
    finally:
        stamp = time.strftime("%Y-%m-%d_%H%M")
        if not os.path.isdir(LOG_DIR):
            os.makedirs(LOG_DIR)
        log_path = os.path.join(LOG_DIR, "%s_eq_sweep.log" % stamp)
        io.open(log_path, "w", encoding="utf-8").write("\n".join(board.log) + "\n")
        board.close()
        print("log:", log_path)

    worst = max(c["max_err_db"] for c in out["cases"]) if out["cases"] else 0.0
    out["worst_err_db"] = worst
    out["verdict"] = "PASS" if all(c["verdict"] == "PASS" for c in out["cases"]) else "FAIL"
    io.open(OUT_JSON, "w", encoding="utf-8").write(
        json.dumps(out, ensure_ascii=False, indent=1))
    print("data:", OUT_JSON)
    print("RESULT %s  %d cases  worst error %.3f dB"
          % (out["verdict"], len(out["cases"]), worst))


if __name__ == "__main__":
    main()
