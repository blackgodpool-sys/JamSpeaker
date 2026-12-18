# -*- coding: utf-8 -*-
"""
wait_and_flash.py -- flash bt_combo on a board that cannot enter download mode by itself.

The DevKit resets through RTS, but nothing pulls GPIO0 low, so esptool alone fails
with "Wrong boot mode (0x13)".  This resets the board every ~1.6 s; hold BOOT for
about 3 s at any time, and flashing starts as soon as download mode is seen.

    idf.py build
    python tools/wait_and_flash.py
"""
import pathlib
import subprocess
import os
import sys
import time

import serial
import serial.tools.list_ports

# The COM number follows the USB socket, so it changes whenever the board is
# moved to another port; take whatever single port is there unless told.
PORT = os.environ.get("BOARD_PORT", "")
if not PORT:
    ports = [p.device for p in serial.tools.list_ports.comports()]
    if not ports:
        raise SystemExit("no serial port found - is the board plugged in?")
    PORT = ports[0]
    if len(ports) > 1:
        sys.stderr.write("ports: %s - using %s\n" % (", ".join(ports), PORT))
# BUILD_DIR picks another build folder, e.g. a one-off diagnostic build.
BUILD = str(pathlib.Path(__file__).resolve().parent.parent / os.environ.get("BUILD_DIR", "build"))
IDF_PY = "C:/Espressif/tools/python/v6.0.1/venv/Scripts/python.exe"
# How long to keep offering download mode.  The default suits someone standing
# at the board; pass a number of seconds to leave it waiting while you do
# something else.
WINDOW_S = int(sys.argv[1]) if len(sys.argv) > 1 else 240

# Open once with DTR/RTS released, so opening the port does not itself hold
# the chip in reset -- reopening every poll is what went wrong in August.
s = serial.Serial()
s.port, s.baudrate, s.timeout = PORT, 115200, 0.05
s.dtr = False
s.rts = False
s.open()

print("waiting up to %d s for download mode -- hold BOOT" % WINDOW_S, flush=True)
deadline = time.time() + WINDOW_S
found, tries = False, 0
while time.time() < deadline:
    tries += 1
    s.reset_input_buffer()
    s.rts = True
    time.sleep(0.1)
    s.rts = False
    buf, end = b"", time.time() + 1.2
    while time.time() < end:
        n = s.in_waiting
        buf += s.read(n if n else 1)
    txt = buf.decode("utf-8", errors="replace")
    if "DOWNLOAD_BOOT" in txt or "waiting for download" in txt:
        banner = [l for l in txt.splitlines() if "boot:" in l]
        print("download mode after %d resets: %s" % (tries, banner[0] if banner else ""), flush=True)
        found = True
        break
    time.sleep(0.3)
s.close()

if not found:
    print("TIMEOUT: BOOT was not held during any of %d resets" % tries)
    sys.exit(3)

t0 = time.time()
cmd = [IDF_PY, "-m", "esptool", "--chip", "esp32", "-p", PORT, "-b", "460800",
       "--before", "no-reset", "--after", "hard-reset", "write-flash", "@flash_args"]
r = subprocess.run(cmd, cwd=BUILD, capture_output=True, text=True)
for line in (r.stdout + r.stderr).splitlines():
    if any(k in line for k in ("Connected to", "Chip type", "Wrote", "Hash of data", "Hard resetting", "rror", "fatal")):
        print("  ", line.strip())
print("esptool exit %d (%.0f s)" % (r.returncode, time.time() - t0), flush=True)
sys.exit(0 if r.returncode == 0 else 4)
