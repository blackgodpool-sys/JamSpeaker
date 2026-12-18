#!/usr/bin/env python3
"""
run_experiment.py -- runs the whole BLE input-lag experiment unattended.

Drives the bt_combo probe over serial, captures keydown at the OS level, and
writes one CSV per condition plus a summary table in the shape of
docs/results-template.md.

Why this exists next to the web page: the browser adds a few milliseconds of
its own event plumbing, and it cannot run a four-condition sweep with an ABA
control without someone sitting there clicking.  Same measurement, same clock
sync, no operator.

    pip install pyserial pynput
    python run_experiment.py --port COM6

Requires: bt_combo flashed, and Windows paired with "ESP32 Combo HID" over BLE.
The Classic/audio side is not involved.
"""

import argparse
import csv
import os
import statistics
import sys
import threading
import time
from collections import deque

import serial
from pynput import keyboard

# ----------------------------------------------------------------- mapping --

# Auto-fire walks HID usages 104..115 (F13..F24).  Windows reports those as
# virtual keys 0x7C..0x87, and the physical buttons send a..e as 0x41..0x45.
# Mapping HID -> VK directly avoids depending on pynput's Key enum, which does
# not name F21..F24 on every platform.
def hid_to_vk(hid):
    if 104 <= hid <= 115:
        return 0x7C + (hid - 104)      # F13..F24
    if 4 <= hid <= 29:
        return 0x41 + (hid - 4)        # a..z
    return None


def event_vk(key):
    vk = getattr(key, "vk", None)
    if vk is not None:
        return vk
    val = getattr(key, "value", None)
    return getattr(val, "vk", None) if val is not None else None


# ------------------------------------------------------------------- probe --

class Probe:
    def __init__(self, port, baud=115200, verbose=False):
        # A short timeout is not enough on its own: read(N) waits for N bytes or
        # the timeout, so asking for a fixed block makes every reply sit in the
        # buffer until the timeout expires.  That delay lands directly in the
        # clock-sync round trip and inflates the reported uncertainty.
        self.ser = serial.Serial(port, baud, timeout=0.01)
        self.verbose = verbose
        self.offset_ms = None          # esp_ms - host_ms
        self.uncertainty_ms = None
        self.pongs = {}
        self.info = {}

        self.lock = threading.Lock()
        self.pending = deque()
        # The firmware hands the report to the radio and only then prints its
        # EVT PRESS line, so a keydown can beat its own announcement to the host.
        # Without somewhere to park those, an early key looks like a stray and
        # its shot later looks lost -- inflating both counters on a link that
        # never actually dropped anything.
        self.early = deque()
        self.samples = []
        self.sent = self.lost = self.stray = 0
        self.armed = False
        self.done = False
        self.running = True
        threading.Thread(target=self._read_loop, daemon=True).start()

    # -- io ----------------------------------------------------------------

    def send(self, line):
        self.ser.write((line + "\n").encode())

    def _read_loop(self):
        buf = b""
        while self.running:
            try:
                waiting = self.ser.in_waiting
                chunk = self.ser.read(waiting if waiting else 1)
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

        elif p[0] == "EVT" and len(p) >= 6 and p[1] == "PRESS":
            if self.offset_ms is None or not self.armed:
                return
            seq, t_trig, t_sent, hid = int(p[2]), int(p[3]), int(p[4]), int(p[5])
            vk = hid_to_vk(hid)
            shot = {
                "seq": seq, "vk": vk, "hid": hid,
                "t_trigger": t_trig / 1000.0 - self.offset_ms,
                "t_sent": t_sent / 1000.0 - self.offset_ms,
                "firmware": (t_sent - t_trig) / 1000.0,
            }
            with self.lock:
                self._expire()
                self.sent += 1
                # Its keydown may already be waiting.
                for i, (evk, t_key) in enumerate(self.early):
                    if evk == vk:
                        del self.early[i]
                        self._complete(shot, t_key)
                        return
                self.pending.append(shot)

        elif p[0] == "INFO":
            for kv in p[1:]:
                if "=" in kv:
                    k, v = kv.split("=", 1)
                    self.info[k] = v

        elif p[0] == "LOG" and "autofire done" in line:
            self.done = True

    def _expire(self):
        """A shot with no keydown after 600 ms is gone.  Short enough that the
        12-key cycle cannot wrap round and let a later shot match a stale entry."""
        now = time.perf_counter() * 1000
        cutoff = now - 600
        while self.pending and self.pending[0]["t_trigger"] < cutoff:
            self.pending.popleft()
            self.lost += 1
        # A key that never found its shot within 300 ms really did come from the
        # keyboard, not from the probe.
        while self.early and self.early[0][1] < now - 300:
            self.early.popleft()
            self.stray += 1

    def _complete(self, shot, t_key):
        """Caller holds the lock."""
        latency = t_key - shot["t_trigger"]
        if latency < -max(5.0, (self.uncertainty_ms or 0) * 3):
            self.lost += 1          # clock offset is wrong, not a fast link
            return
        self.samples.append({
            "seq": shot["seq"], "hid": shot["hid"], "total": latency,
            "firmware": shot["firmware"], "radio_host": t_key - shot["t_sent"],
        })

    # -- clock -------------------------------------------------------------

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
            raise RuntimeError("clock sync failed -- is bt_combo running on this port?")

        samples.sort()
        best = samples[: max(3, len(samples) // 7)]
        self.offset_ms = statistics.median(o for _, o in best)
        self.uncertainty_ms = best[0][0] / 2
        print(f"  clock synced: n={len(samples)}  minRTT={best[0][0]:.2f} ms"
              f"  -> uncertainty ±{self.uncertainty_ms:.2f} ms")

    # -- keys --------------------------------------------------------------

    def on_key(self, key):
        if not self.armed:
            return
        t_key = time.perf_counter() * 1000
        vk = event_vk(key)
        if vk is None:
            return

        with self.lock:
            self._expire()
            idx = next((i for i, s in enumerate(self.pending) if s["vk"] == vk), None)
            if idx is None:
                # Either it beat its own EVT PRESS line, or it came from the
                # keyboard.  Park it and let _expire decide which.
                self.early.append((vk, t_key))
                return
            # BLE HID reports arrive in order, so anything still queued ahead of
            # the match was sent earlier and never arrived.  Pairing by arrival
            # order instead would shift every later reading by one.
            for _ in range(idx):
                self.pending.popleft()
                self.lost += 1
            self._complete(self.pending.popleft(), t_key)


# ------------------------------------------------------------------ stats --

def summarise(values):
    if not values:
        return {k: None for k in
                ("n", "min", "avg", "median", "p95", "p99", "max", "sd")}
    v = sorted(values)
    q = lambda f: v[min(len(v) - 1, int(f * len(v)))]
    return {
        "n": len(v), "min": v[0], "avg": statistics.fmean(v),
        "median": statistics.median(v), "p95": q(0.95), "p99": q(0.99),
        "max": v[-1], "sd": statistics.pstdev(v) if len(v) > 1 else 0.0,
    }


def fmt(x):
    return "--" if x is None else f"{x:.2f}"


# ------------------------------------------------------------- conditions --

def run_condition(p, label, count, gap, jitter, outdir):
    hold = min(20, max(1, gap // 2))
    print(f"\n[{label}]  n={count} gap={gap}ms jitter=±{jitter}ms hold={hold}ms")

    with p.lock:
        p.pending.clear()
    p.samples, p.sent, p.lost, p.stray, p.done = [], 0, 0, 0, False

    p.send(f"HOLD {hold}")
    time.sleep(0.1)
    p.armed = True
    p.send(f"FIRE {count} {gap} {jitter}")

    budget = count * (gap + jitter + hold) / 1000.0 + 15
    deadline = time.perf_counter() + budget
    last = 0
    while not p.done and time.perf_counter() < deadline:
        if len(p.samples) != last:
            last = len(p.samples)
            print(f"\r  captured {last}/{count}", end="", flush=True)
        time.sleep(0.05)
    time.sleep(0.8)
    p.armed = False
    print(f"\r  captured {len(p.samples)}/{count}   ")

    st = summarise([s["total"] for s in p.samples])
    st["label"] = label
    st["gap"] = gap
    st["jitter"] = jitter
    st["sent"] = p.sent
    st["lost"] = p.lost
    st["stray"] = p.stray
    st["loss_pct"] = (100.0 * p.lost / p.sent) if p.sent else None
    st["firmware"] = summarise([s["firmware"] for s in p.samples])["median"]
    st["radio_host"] = summarise([s["radio_host"] for s in p.samples])["median"]
    st["uncertainty"] = p.uncertainty_ms
    st["conn_itvl_ms"] = p.info.get("itvl_ms", "")

    path = os.path.join(outdir, f"{label.replace(' ', '_')}.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        for k in ("label", "gap", "jitter", "sent", "lost", "loss_pct",
                  "avg", "median", "p95", "p99", "sd", "uncertainty",
                  "conn_itvl_ms"):
            w.writerow([f"# {k}", st[k]])
        w.writerow(["seq", "hid", "total_ms", "firmware_ms", "radio_and_host_ms"])
        for s in p.samples:
            w.writerow([s["seq"], s["hid"], f"{s['total']:.3f}",
                        f"{s['firmware']:.3f}", f"{s['radio_host']:.3f}"])
    print(f"  median {fmt(st['median'])} ms   avg {fmt(st['avg'])} ms   "
          f"loss {fmt(st['loss_pct'])}%   -> {os.path.basename(path)}")
    return st


def print_summary(results, outdir):
    hdr = ("| เงื่อนไข | gap | fixed? | n ที่ยิง | n ที่ได้ | loss % | average | "
           "median | p95 | p99 | sd | uncertainty |")
    sep = "|" + "---|" * 12
    lines = [hdr, sep]
    for r in results:
        lines.append(
            f"| {r['label']} | {r['gap']} | {'ใช่' if r['jitter'] == 0 else 'ไม่'} "
            f"| {r['sent']} | {r['n'] or 0} | {fmt(r['loss_pct'])} | {fmt(r['avg'])} "
            f"| {fmt(r['median'])} | {fmt(r['p95'])} | {fmt(r['p99'])} | {fmt(r['sd'])} "
            f"| ±{fmt(r['uncertainty'])} |")
    table = "\n".join(lines)
    print("\n" + table)

    path = os.path.join(outdir, "summary.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("# ผลการทดลอง Input Latency\n\n" + table + "\n\n")
        f.write("## แยกส่วนของ latency (median)\n\n")
        f.write("| เงื่อนไข | firmware (debounce+poll) | radio + host | รวม |\n|---|---|---|---|\n")
        for r in results:
            f.write(f"| {r['label']} | {fmt(r['firmware'])} | {fmt(r['radio_host'])} "
                    f"| {fmt(r['median'])} |\n")
        f.write(f"\nconnection interval ที่ host อนุมัติ: "
                f"{results[0]['conn_itvl_ms'] or 'ไม่ทราบ'} ms\n")
    print(f"\nwrote {path}")

    # The ABA check is the cheapest way to catch a session that drifted.
    ctrl = [r for r in results if r["label"].startswith("C2")]
    if len(ctrl) == 2 and ctrl[0]["median"] and ctrl[1]["median"]:
        d = abs(ctrl[0]["median"] - ctrl[1]["median"])
        tol = max(3.0, 2 * (ctrl[0]["uncertainty"] or 1))
        verdict = "OK" if d <= tol else "DRIFTED -- discard this session"
        print(f"ABA control check: |{ctrl[0]['median']:.2f} - {ctrl[1]['median']:.2f}| "
              f"= {d:.2f} ms  (tolerance {tol:.2f})  -> {verdict}")


# ------------------------------------------------------------------- main --

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM6")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--out", default="runs")
    ap.add_argument("--quick", action="store_true",
                    help="short run for a smoke test (20 shots per condition)")
    ap.add_argument("--link-timeout", type=float, default=45.0,
                    help="seconds to wait for BLE to reconnect after the reset")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    os.makedirs(a.out, exist_ok=True)

    n = 20 if a.quick else None
    conditions = [
        ("C1 BLE 1s",        n or 120, 1000, 250),
        ("C2 BLE 250ms",     n or 200,  250,  60),
        ("C3 BLE 50ms",      n or 200,   50,   0),
        ("C4 BLE 10ms",      n or 200,   10,   0),
        ("C2 BLE 250ms rpt", n or 200,  250,  60),
    ]

    print(f"opening {a.port} @ {a.baud}")
    p = Probe(a.port, a.baud, a.verbose)

    # Opening the port toggles DTR/RTS, which resets the board.  BLE then has
    # to re-pair, and firing during that window loses every shot for no reason,
    # so wait for the link to come back rather than assuming it is up.
    print("  board resets on port open -- waiting for BLE to reconnect")
    deadline = time.perf_counter() + a.link_timeout
    while time.perf_counter() < deadline:
        p.info.pop("conn", None)
        p.send("INFO")
        time.sleep(1.0)
        if p.info.get("conn") == "1":
            break
        print(f"  waiting... {deadline - time.perf_counter():.0f}s left")

    if p.info.get("conn") != "1":
        print("  BLE is not connected -- every shot would be counted as lost.")
        print("  Check that Windows still shows the device as connected, then retry.")
        p.running = False
        sys.exit(2)
    print("  BLE up. connection interval = "
          + str(p.info.get("itvl_ms", "not reported yet")) + " ms")

    p.sync_clock()

    listener = keyboard.Listener(on_press=p.on_key, suppress=False)
    listener.start()
    print("\nDo not type while this runs -- stray keys are counted but waste shots.")

    results = []
    try:
        for label, count, gap, jitter in conditions:
            results.append(run_condition(p, label, count, gap, jitter, a.out))
            time.sleep(1.0)
    finally:
        listener.stop()
        p.send("STOP")
        p.running = False

    print_summary(results, a.out)


if __name__ == "__main__":
    main()
