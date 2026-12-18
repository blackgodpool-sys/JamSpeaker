#!/usr/bin/env python3
"""
logger.py -- headless BLE input-lag measurement against the ESP32 probe.

The web UI is nicer to look at, but the browser adds a few milliseconds of its
own event plumbing on top of the OS.  This script hooks the OS keyboard
directly (pynput -> low-level Windows hook / X11 / CGEvent tap), so it is the
better number to quote and a useful cross-check on the browser result.

Usage
    pip install pyserial pynput
    python logger.py --port COM7 --count 100 --gap 250 --csv run1.csv

It performs the same clock sync as the web page, then drives the probe's
auto-fire and pairs each EVT PRESS with the next OS key event.
"""

import argparse
import csv
import statistics
import sys
import threading
import time
from collections import deque

import serial
from pynput import keyboard

PROBE_KEY_DEFAULT = "f13"


class Probe:
    def __init__(self, port, baud=921600):
        self.ser = serial.Serial(port, baud, timeout=0.05)
        self.offset_ms = None          # esp_ms - host_ms
        self.uncertainty_ms = None
        self.pending = deque()
        self.samples = []
        self.lost = 0
        self.pongs = {}
        self.running = True
        self.verbose = False
        self._lock = threading.Lock()
        threading.Thread(target=self._read_loop, daemon=True).start()

    # ---------------------------------------------------------------- io --

    def send(self, line):
        self.ser.write((line + "\n").encode())

    def _read_loop(self):
        buf = b""
        while self.running:
            try:
                chunk = self.ser.read(256)
            except serial.SerialException:
                break
            if not chunk:
                continue
            buf += chunk
            while b"\n" in buf:
                raw, buf = buf.split(b"\n", 1)
                self._handle(raw.decode(errors="replace").strip())

    def _handle(self, line):
        if not line:
            return
        if self.verbose:
            print("  <", line, file=sys.stderr)
        p = line.split()

        if p[0] == "PONG" and len(p) >= 3:
            self.pongs[p[1]] = (int(p[2]), time.perf_counter() * 1000)

        elif p[0] == "EVT" and p[1] == "PRESS" and len(p) >= 5:
            if self.offset_ms is None:
                return
            seq, t_trig, t_sent = int(p[2]), int(p[3]), int(p[4])
            with self._lock:
                self.pending.append({
                    "seq": seq,
                    "t_trigger": t_trig / 1000.0 - self.offset_ms,
                    "t_sent": t_sent / 1000.0 - self.offset_ms,
                    "firmware": (t_sent - t_trig) / 1000.0,
                })
                self._expire()

        elif p[0] == "LOG" and "autofire done" in line:
            self.done = True

    def _expire(self):
        cutoff = time.perf_counter() * 1000 - 600
        while self.pending and self.pending[0]["t_trigger"] < cutoff:
            self.pending.popleft()
            self.lost += 1

    # ------------------------------------------------------------- sync --

    def sync_clock(self, n=60):
        """Cristian's algorithm: the smallest round trip has the least
        asymmetry, so its offset estimate is the most trustworthy one."""
        samples = []
        for i in range(n):
            key = f"S{i}"
            self.pongs.pop(key, None)
            t1 = time.perf_counter() * 1000
            self.send(f"PING {key}")
            deadline = time.perf_counter() + 0.8
            while key not in self.pongs and time.perf_counter() < deadline:
                time.sleep(0.0005)
            if key not in self.pongs:
                continue
            esp_us, t2 = self.pongs[key]
            samples.append((t2 - t1, esp_us / 1000.0 - (t1 + t2) / 2))
            time.sleep(0.01)

        if len(samples) < 5:
            raise RuntimeError("clock sync failed -- is the probe running?")

        samples.sort()
        best = samples[: max(3, len(samples) // 7)]
        self.offset_ms = statistics.median(o for _, o in best)
        self.uncertainty_ms = best[0][0] / 2
        print(f"clock synced: n={len(samples)} minRTT={best[0][0]:.2f} ms "
              f"-> uncertainty ±{self.uncertainty_ms:.2f} ms")

    # -------------------------------------------------------- key events --

    def on_key(self, key):
        t_key = time.perf_counter() * 1000
        name = getattr(key, "name", None) or getattr(key, "char", None) or str(key)
        if self.want_key != "*" and name.lower() != self.want_key:
            return
        with self._lock:
            self._expire()
            if not self.pending:
                return
            shot = self.pending.popleft()
        self.samples.append({
            "seq": shot["seq"],
            "total": t_key - shot["t_trigger"],
            "firmware": shot["firmware"],
            "radio_host": t_key - shot["t_sent"],
        })
        print(f"\rshot {len(self.samples):4d}  {self.samples[-1]['total']:7.2f} ms", end="")

    # ------------------------------------------------------------- test --

    def run(self, count, gap, hold, want_key):
        self.want_key = want_key.lower()
        self.done = False
        listener = keyboard.Listener(on_press=self.on_key, suppress=False)
        listener.start()

        self.send(f"HOLD {hold}")
        time.sleep(0.1)
        self.send(f"FIRE {count} {gap}")

        deadline = time.perf_counter() + (count * (gap + hold) / 1000.0) + 10
        while not self.done and time.perf_counter() < deadline:
            time.sleep(0.05)
        time.sleep(0.7)
        listener.stop()
        print()


def report(p):
    v = sorted(s["total"] for s in p.samples)
    if not v:
        print("no samples captured -- check pairing and that the key matches")
        return
    q = lambda f: v[min(len(v) - 1, int(f * len(v)))]
    fw = statistics.median(s["firmware"] for s in p.samples)
    rh = statistics.median(s["radio_host"] for s in p.samples)

    print(f"\n  samples      {len(v)}   (lost {p.lost})")
    print(f"  min          {v[0]:7.2f} ms")
    print(f"  median       {statistics.median(v):7.2f} ms")
    print(f"  p95          {q(0.95):7.2f} ms")
    print(f"  p99          {q(0.99):7.2f} ms")
    print(f"  max          {v[-1]:7.2f} ms")
    print(f"  jitter (sd)  {statistics.pstdev(v):7.2f} ms")
    print(f"  uncertainty  ±{p.uncertainty_ms:.2f} ms")
    print(f"\n  firmware trigger -> HID queued   {fw:6.2f} ms")
    print(f"  HID queued -> OS key event       {rh:6.2f} ms")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", required=True, help="serial port, e.g. COM7 or /dev/ttyUSB0")
    ap.add_argument("--baud", type=int, default=921600)
    ap.add_argument("--count", type=int, default=100)
    ap.add_argument("--gap", type=int, default=250, help="ms between shots")
    ap.add_argument("--hold", type=int, default=20, help="ms to hold the key")
    ap.add_argument("--key", default=PROBE_KEY_DEFAULT, help="expected key name, or * for any")
    ap.add_argument("--csv", help="write per-shot results here")
    ap.add_argument("-v", "--verbose", action="store_true", help="echo every serial line")
    a = ap.parse_args()

    p = Probe(a.port, a.baud)
    p.verbose = a.verbose
    time.sleep(1.5)                      # let the probe finish booting
    p.send("INFO")
    time.sleep(0.3)

    p.sync_clock()
    print(f"firing {a.count} shots, {a.gap} ms apart -- do not touch the keyboard")
    p.run(a.count, a.gap, a.hold, a.key)
    report(p)

    if a.csv:
        with open(a.csv, "w", newline="") as f:
            w = csv.DictWriter(f, ["seq", "total", "firmware", "radio_host"])
            w.writeheader()
            w.writerows(p.samples)
        print(f"\nwrote {a.csv}")

    p.running = False


if __name__ == "__main__":
    main()
