#!/usr/bin/env python3
"""
run_manual.py -- input-lag measurement driven by real button presses.

Auto-fire needs firmware that can send a keycode the host will accept; this
does not, because the buttons already send w/a/s/d/e and those are inside the
report descriptor's declared usage range.  It is also the more honest number:
it includes the debounce and poll cost that a synthetic shot skips.

    python run_manual.py --port COM6 --count 40

Press any board button when prompted.  Do not type on the PC keyboard.
"""

import argparse
import csv
import os
import statistics
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from run_experiment import Probe, summarise, fmt          # noqa: E402
from pynput import keyboard                               # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default="COM6")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--count", type=int, default=40, help="presses to collect")
    ap.add_argument("--timeout", type=float, default=180.0)
    ap.add_argument("--out", default="runs")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)

    print(f"opening {a.port}")
    p = Probe(a.port, a.baud)

    # The port toggles DTR/RTS on open, which resets the board and drops BLE.
    print("  waiting for BLE to reconnect")
    deadline = time.perf_counter() + 45
    while time.perf_counter() < deadline:
        p.info.pop("conn", None)
        p.send("INFO")
        time.sleep(1.0)
        if p.info.get("conn") == "1":
            break
    if p.info.get("conn") != "1":
        print("  BLE never came up -- check the pairing")
        p.running = False
        sys.exit(2)
    print("  BLE up")

    p.sync_clock()

    listener = keyboard.Listener(on_press=p.on_key, suppress=False)
    listener.start()
    p.armed = True

    print(f"\nPRESS ANY BOARD BUTTON {a.count} TIMES.")
    print("Vary which button and leave ~1 s between presses.")
    print("Do not touch the PC keyboard -- stray keys are counted separately.\n")

    end = time.perf_counter() + a.timeout
    last = 0
    while len(p.samples) < a.count and time.perf_counter() < end:
        if len(p.samples) != last:
            last = len(p.samples)
            s = p.samples[-1]
            print(f"  {last:3d}/{a.count}   {s['total']:7.2f} ms   "
                  f"(firmware {s['firmware']:.2f} + radio/host {s['radio_host']:.2f})")
        time.sleep(0.05)

    p.armed = False
    listener.stop()
    p.running = False

    if not p.samples:
        print("\nno presses captured -- were the buttons pressed?")
        sys.exit(1)

    st = summarise([s["total"] for s in p.samples])
    fw = summarise([s["firmware"] for s in p.samples])
    rh = summarise([s["radio_host"] for s in p.samples])

    print(f"\n  n            {st['n']}   (lost {p.lost}, stray {p.stray})")
    print(f"  average      {fmt(st['avg'])} ms")
    print(f"  median       {fmt(st['median'])} ms")
    print(f"  min / max    {fmt(st['min'])} / {fmt(st['max'])} ms")
    print(f"  p95 / p99    {fmt(st['p95'])} / {fmt(st['p99'])} ms")
    print(f"  sd           {fmt(st['sd'])} ms")
    print(f"  uncertainty  ±{fmt(p.uncertainty_ms)} ms")
    print(f"\n  contact closed -> HID queued   {fmt(fw['median'])} ms  (debounce + poll)")
    print(f"  HID queued -> OS keydown       {fmt(rh['median'])} ms  (radio + host stack)")
    print(f"  connection interval            {p.info.get('itvl_ms', '?')} ms")

    path = os.path.join(a.out, "manual_input_lag.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        for k, v in (("mode", "manual button press"), ("n", st["n"]),
                     ("lost", p.lost), ("stray", p.stray),
                     ("average_ms", fmt(st["avg"])), ("median_ms", fmt(st["median"])),
                     ("p95_ms", fmt(st["p95"])), ("p99_ms", fmt(st["p99"])),
                     ("sd_ms", fmt(st["sd"])),
                     ("firmware_median_ms", fmt(fw["median"])),
                     ("radio_host_median_ms", fmt(rh["median"])),
                     ("clock_uncertainty_ms", fmt(p.uncertainty_ms)),
                     ("conn_interval_ms", p.info.get("itvl_ms", ""))):
            w.writerow([f"# {k}", v])
        w.writerow(["seq", "hid", "total_ms", "firmware_ms", "radio_and_host_ms"])
        for s in p.samples:
            w.writerow([s["seq"], s["hid"], f"{s['total']:.3f}",
                        f"{s['firmware']:.3f}", f"{s['radio_host']:.3f}"])
    print(f"\nwrote {path}")


if __name__ == "__main__":
    main()
