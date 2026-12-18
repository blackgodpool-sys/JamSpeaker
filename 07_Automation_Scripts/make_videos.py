# -*- coding: utf-8 -*-
"""Two explainer videos for JamSpeaker, drawn frame by frame and written as MP4.

    video 1  how the system works  (signal path, EQ, vocal cut, screen, RAM)
    video 2  what it does now      (screen demo, measured results, open items)

    python make_videos.py            both
    python make_videos.py 1          only the first
    python make_videos.py 2 --still  one PNG per scene instead of a video

No narration: everything is on screen as text.  The screen demo is drawn from the
same layout as the firmware (tft_ui.c) and says so on screen; every number shown
is one measured on the board or on the PC model checked against it, as in the
report.  Charts come from the figures the deck and report already use.

Encoder: OpenCV's MPEG-4 Part 2 ('mp4v'), the one available on this machine.
"""
import math
import os
import random
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from eq_model import PRESETS, response_db

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
FONTS = os.path.join(ROOT, "01_Presentation", "Fonts")
OUT_DIR = os.path.join(ROOT, "01_Presentation", "Media")

W, H, FPS = 1280, 720, 30
FADE = 0.35

# deck palette
BG = (243, 246, 250)
WHITE = (255, 255, 255)
INK = (23, 48, 77)
BODY = (56, 80, 107)
MUTED = (126, 145, 168)
PRI = (47, 111, 179)
PRI_S = (222, 234, 247)
TEAL = (46, 158, 143)
TEAL_S = (217, 239, 235)
WARM = (217, 142, 58)
WARM_S = (250, 238, 221)
LINE = (215, 224, 236)
RED = (200, 80, 70)

_fonts = {}


def font(size, bold=False):
    key = (size, bold)
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(
            os.path.join(FONTS, "IBMPlexSansThai-%d.ttf" % (700 if bold else 400)), size)
    return _fonts[key]


def clamp(x, lo=0.0, hi=1.0):
    return lo if x < lo else hi if x > hi else x


def ease(x):
    x = clamp(x)
    return x * x * (3 - 2 * x)


def mix(a, b, k):
    """colour a faded toward b by k (k=1 -> a, 0 -> b)"""
    return tuple(int(b[i] + (a[i] - b[i]) * k) for i in range(3))


def appear(t, t0, dur=0.5):
    return ease((t - t0) / dur)


# PIL here has no complex-script shaping (no raqm), so a Thai tone mark over an
# upper vowel lands on top of it ("ที่").  Lines with that pattern are drawn a
# character at a time with the tone mark lifted, as tft_ui.c does on the device.
TH_UPPER = set("ัิีึื็ํ")
TH_TONE = set("่้๊๋์")


def draw_line(d, xy, s, f, fill, anchor="la"):
    if not any(s[i] in TH_TONE and s[i - 1] in TH_UPPER for i in range(1, len(s))):
        d.text(xy, s, font=f, fill=fill, anchor=anchor)
        return
    x, y = xy
    w = sum(f.getlength(c) for c in s)
    if anchor[0] == "m":
        x -= w / 2
    elif anchor[0] == "r":
        x -= w
    prev = ""
    for c in s:
        dy = -f.size * 0.2 if (c in TH_TONE and prev in TH_UPPER) else 0
        d.text((x, y + dy), c, font=f, fill=fill, anchor="l" + anchor[1])
        x += f.getlength(c)
        prev = c


def text(d, x, y, s, size=22, bold=False, color=INK, anchor="la", alpha=1.0, on=BG,
         spacing=1.38):
    """Multi-line text; lines are broken by hand, Thai has no spaces to wrap on."""
    f = font(size, bold)
    c = mix(color, on, alpha)
    lh = int(size * spacing)
    for i, line in enumerate(s.split("\n")):
        draw_line(d, (x, y + i * lh), line, f, c, anchor)
    return y + len(s.split("\n")) * lh


def wrap(s, size, maxw, bold=False):
    """Greedy wrap on spaces; Thai phrases in the captions are space separated."""
    f = font(size, bold)
    out = []
    for para in s.split("\n"):
        line = ""
        for word in para.split(" "):
            cand = (line + " " + word) if line else word
            if f.getlength(cand) <= maxw or not line:
                line = cand
            else:
                out.append(line)
                line = word
        out.append(line)
    return "\n".join(out)


def width(s, size, bold=False):
    return max(font(size, bold).getlength(l) for l in s.split("\n"))


def rrect(d, box, r=14, fill=WHITE, outline=None, w=1):
    d.rounded_rectangle(box, radius=r, fill=fill, outline=outline, width=w)


_img = {}


def load(name):
    if name not in _img:
        _img[name] = Image.open(os.path.join(HERE, name)).convert("RGBA")
    return _img[name]


def paste_fit(im, name, box, alpha=1.0, card=True, pad=14):
    """Fit an image into box (x0,y0,x1,y1), on a white card, faded in by alpha."""
    x0, y0, x1, y1 = box
    d = ImageDraw.Draw(im)
    if card:
        rrect(d, box, 16, fill=mix(WHITE, BG, alpha), outline=mix(LINE, BG, alpha))
    src = load(name)
    bw, bh = x1 - x0 - 2 * pad, y1 - y0 - 2 * pad
    k = min(bw / src.width, bh / src.height)
    sm = src.resize((max(1, int(src.width * k)), max(1, int(src.height * k))), Image.LANCZOS)
    px = x0 + pad + (bw - sm.width) // 2
    py = y0 + pad + (bh - sm.height) // 2
    if alpha < 1:
        a = sm.getchannel("A").point(lambda v: int(v * alpha))
        sm = sm.copy()
        sm.putalpha(a)
    im.paste(sm, (px, py), sm)


# ---------------------------------------------------------------- chrome

class Clock:
    total = 1.0
    now = 0.0
    label = ""
    scene = 0


# Sound cues.  Drawing code calls cue() when something appears on screen; the
# audio script (make_videos_audio.py) turns the list into effects at exactly
# those moments.  A key makes each cue fire once however many frames show it.
CUES = []
_cue_keys = set()
_finger_down = {}


def cue(kind, key):
    k = (Clock.scene, kind) + tuple(key if isinstance(key, tuple) else (key,))
    if k not in _cue_keys:
        _cue_keys.add(k)
        CUES.append((Clock.now, kind))


def reset_cues():
    CUES.clear()
    _cue_keys.clear()
    _finger_down.clear()


def chrome(eyebrow, title, t):
    im = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(im)
    if eyebrow:
        text(d, 64, 40, eyebrow.upper(), 15, True, PRI)
    if title:
        text(d, 64, 62, title, 34, True, INK)
    # where we are in the video
    text(d, 64, H - 34, Clock.label, 14, False, MUTED)
    d.rectangle((0, H - 4, W, H), fill=LINE)
    d.rectangle((0, H - 4, int(W * Clock.now / Clock.total), H), fill=PRI)
    return im, d


def bullets(d, x, y, items, t, start, step=2.2, size=22, gap=14, color=BODY, dot=PRI, on=BG):
    for i, s in enumerate(items):
        a = appear(t, start + i * step)
        if a <= 0:
            break
        cue("pop", ("b", x, y if i == 0 else i, i))
        off = int((1 - a) * 10)
        d.ellipse((x, y + off + size * 0.42, x + 9, y + off + size * 0.42 + 9), fill=mix(dot, on, a))
        y = text(d, x + 24, y + off, s, size, False, color, alpha=a, on=on) + gap - off
    return y


def stat(d, x, y, big, small, t, t0, color=PRI, w=250, on=BG):
    a = appear(t, t0)
    if a <= 0:
        return
    cue("chime", ("s", x, y))
    text(d, x, y, big, 40, True, color, alpha=a, on=on)
    text(d, x, y + 52, small, 17, False, BODY, alpha=a, on=on)


# ------------------------------------------------------------ the screen
# Same layout and colours as tft_ui.c, 320 x 240, drawn at 1x then scaled.

def rgb(h):
    return ((h >> 16) & 255, (h >> 8) & 255, h & 255)


S = dict(BG=rgb(0x0E1B2C), HEADER=rgb(0x14263D), CARD=rgb(0x17293F), SELECT=rgb(0x234570),
         PRESS=rgb(0x30609A), TEXT=rgb(0xE8EEF6), MUTED=rgb(0x8195AE), TRACK=rgb(0x2C4160),
         ACCENT=rgb(0x5CB0F2), BOOST=rgb(0x3B8EDB), CUT=rgb(0xE0913C), TEAL=rgb(0x2EB39F),
         OFF=rgb(0x4A5B70))
SF, SM = None, None
PRESET_ORDER = ["FLAT", "POP", "ROCK", "JAZZ", "ACOUSTIC", "VOCAL", "BASS"]

# hit boxes, as in WIDGETS[] in tft_ui.c (page, x, y, w, h)
WID = {
    "tab0": (None, 0, 202, 106, 38), "tab1": (None, 107, 202, 106, 38), "tab2": (None, 214, 202, 106, 38),
    "prev": (0, 14, 106, 92, 46), "play": (0, 114, 106, 92, 46), "next": (0, 214, 106, 92, 46),
    "vdn": (0, 14, 158, 44, 40), "vol": (0, 62, 154, 196, 46), "vup": (0, 262, 158, 44, 40),
    "pdn": (1, 6, 154, 40, 44), "pre": (1, 48, 154, 128, 44), "pup": (1, 178, 154, 40, 44),
    "eqon": (1, 226, 154, 88, 44),
    "k0": (2, 14, 50, 94, 54), "k1": (2, 113, 50, 94, 54), "k2": (2, 212, 50, 94, 54),
    "hq": (2, 14, 132, 72, 44), "fast": (2, 90, 132, 72, 44), "mix": (2, 166, 128, 146, 52),
}
for b in range(7):
    WID["b%d" % b] = (1, 6 + 44 * b, 28, 44, 124)


def centre(name):
    _, x, y, w, h = WID[name]
    return x + w / 2, y + h / 2


def screen(st):
    global SF, SM
    if SF is None:
        SF, SM = font(13), font(18, True)
    im = Image.new("RGB", (320, 240), S["BG"])
    d = ImageDraw.Draw(im)

    def fill(x, y, w, h, c):
        if w > 0 and h > 0:
            d.rectangle((x, y, x + w - 1, y + h - 1), fill=S[c] if isinstance(c, str) else c)

    def tx(x, b, f, c, s):
        draw_line(d, (x, b), s, f, S[c], "ls")

    def tw(f, s):
        return d.textlength(s, font=f)

    def tc(cx, b, f, c, s):
        tx(cx - tw(f, s) / 2, b, f, c, s)

    def tr(rx, b, f, c, s):
        tx(rx - tw(f, s), b, f, c, s)

    def tri(x, y, w, h, right, c):
        p = [(x, y), (x, y + h), (x + w, y + h / 2)] if right else [(x + w, y), (x + w, y + h), (x, y + h / 2)]
        d.polygon(p, fill=S[c])

    def box(name, sel=False):
        _, x, y, w, h = WID[name]
        fill(x, y, w, h, "PRESS" if st.get("pressed") == name else "SELECT" if sel else "CARD")

    def slider(x, w, y, v, m, on):
        k = int(x + v * w / m)
        fill(x, y, w, 4, "TRACK")
        fill(x, y, k - x, 4, "ACCENT" if on else "OFF")
        fill(k - 5, y - 9, 10, 22, "TEXT" if on else "OFF")

    if st.get("cal", -1) >= 0:
        pts = [(24, 24), (296, 24), (24, 216)]
        step = st["cal"]
        for i in range(min(step, 3)):
            fill(pts[i][0] - 3, pts[i][1] - 3, 7, 7, "TEAL")
        if step < 3:
            cx, cy = pts[step]
            fill(cx - 14, cy, 29, 1, "ACCENT"); fill(cx, cy - 14, 1, 29, "ACCENT")
            d.rectangle((cx - 5, cy - 5, cx + 5, cy + 5), outline=S["ACCENT"])
        tc(160, 110, SM, "TEXT", "Touch calibration")
        tc(160, 136, SF, "MUTED", "Tap the centre of the cross")
        tc(160, 160, SF, "ACCENT", "%d / 3" % (min(step, 2) + 1))
        return im

    vol = st.get("vol", 96)
    fill(0, 0, 320, 26, "HEADER")
    tx(10, 19, SM, "TEXT", "JamSpeaker")
    if st.get("unsaved"):
        fill(10 + int(tw(SM, "JamSpeaker")) + 6, 9, 6, 6, "CUT")
    v = "VOL %d%%" % ((vol * 100 + 63) // 127)
    tr(310, 18, SF, "TEXT", v)
    playing = st.get("playing", False)
    tr(310 - tw(SF, v) - 14, 18, SF, "TEAL" if playing else "MUTED", "PLAYING" if playing else "STANDBY")

    page = st.get("page", 0)
    if page == 0:
        if st.get("title"):
            tx(14, 50, SM, "TEXT", st["title"])
            tx(14, 70, SF, "MUTED", st.get("artist", ""))
            ln, pos = st.get("len", 240), st.get("pos", 0)
            fill(14, 80, 292, 4, "TRACK"); fill(14, 80, int(292 * pos / ln), 4, "ACCENT")
            tx(14, 99, SF, "TEXT", "%d:%02d" % divmod(int(pos), 60))
            tr(306, 99, SF, "MUTED", "%d:%02d" % divmod(int(ln), 60))
        else:
            tx(14, 50, SM, "MUTED", "Nothing playing")
            tx(14, 70, SF, "MUTED", "Title and artist come from the phone")
        for n in ("prev", "play", "next"):
            box(n)
        cy = 117
        fill(47, cy, 4, 24, "TEXT"); tri(51, cy, 22, 24, False, "TEXT")
        if playing:
            fill(150, cy, 7, 24, "TEXT"); fill(163, cy, 7, 24, "TEXT")
        else:
            tri(151, cy, 22, 24, True, "TEXT")
        tri(247, cy, 22, 24, True, "TEXT"); fill(269, cy, 4, 24, "TEXT")
        box("vdn"); box("vup")
        fill(27, 177, 18, 3, "TEXT"); fill(275, 177, 18, 3, "TEXT"); fill(283, 169, 3, 18, "TEXT")
        slider(74, 172, 176, vol, 127, True)
    elif page == 1:
        labels = ["100", "200", "400", "800", "1.6k", "3.2k", "6.4k"]
        gains = st.get("gains", [0] * 7)
        on = st.get("eq_on", True)
        for b in range(7):
            x = 6 + 44 * b; cx = x + 22; act = st.get("band") == b; g = int(round(gains[b]))
            if act:
                fill(x + 1, 28, 42, 124, "SELECT")
            tc(cx, 46, SM if act else SF, "TEXT" if (act or g) else "MUTED", "%+d" % g if g else "0")
            fill(cx - 1, 94 - 37, 2, 75, "TRACK"); fill(cx - 9, 94, 18, 1, "MUTED")
            h = g * 3
            col = "OFF" if not on else ("ACCENT" if act else "BOOST") if g > 0 else "CUT"
            if h > 0:
                fill(cx - 6, 94 - h, 12, h, col)
            elif h < 0:
                fill(cx - 6, 95, 12, -h, col)
            tc(cx, 148, SF, "TEXT" if act else "MUTED", labels[b])
        box("pdn"); box("pre"); box("pup"); box("eqon")
        tri(21, 168, 10, 16, False, "TEXT"); tri(193, 168, 10, 16, True, "TEXT")
        tx(56, 169, SF, "MUTED", "PRESET"); tx(56, 192, SM, "TEXT", st.get("preset", "FLAT"))
        tx(234, 169, SF, "MUTED", "EQ"); tx(234, 192, SM, "TEAL" if on else "CUT", "ON" if on else "OFF")
    else:
        mode = st.get("kar", 0)
        live = mode != 0
        tx(14, 42, SF, "MUTED", "MODE")
        for m, (n, a, b) in enumerate((("k0", "OFF", "normal"), ("k1", "CUT", "no vocal"), ("k2", "VOICE", "vocal only"))):
            box(n, mode == m)
            _, x, y, w, h = WID[n]
            tc(x + w / 2, y + 28, SM, "ACCENT" if mode == m else "TEXT", a)
            tc(x + w / 2, y + 46, SF, "MUTED", b)
        tx(14, 124, SF, "MUTED" if live else "OFF", "METHOD")
        tx(170, 124, SF, "MUTED" if live else "OFF", "AMOUNT")
        amt = st.get("amount", 100)
        tr(306, 124, SF, "TEXT" if live else "OFF", "%d%%" % amt)
        meth = st.get("method", "HQ")
        for n, lab in (("hq", "HQ"), ("fast", "FAST")):
            sel = live and meth == lab
            box(n, sel)
            _, x, y, w, h = WID[n]
            tc(x + w / 2, y + 29, SM, "OFF" if not live else "ACCENT" if sel else "TEXT", lab)
        slider(178, 122, 156, amt, 100, live)
        if live:
            tc(160, 196, SF, "MUTED", "Voice band %s Hz" % ("250 - 5000" if mode == 1 else "200 - 6000"))
    names = ("PLAY", "EQ", "KARAOKE")
    for p in range(3):
        _, x, y, w, h = WID["tab%d" % p]
        on = page == p
        fill(x, y, w, h, "PRESS" if st.get("pressed") == "tab%d" % p else "SELECT" if on else "HEADER")
        tc(x + w / 2, y + 26, SM, "ACCENT" if on else "MUTED", names[p])
    return im


def device(im, st, x, y, scale, finger=None):
    """The screen in a dark bezel at (x, y), and the finger if one is down."""
    sw, sh = int(320 * scale), int(240 * scale)
    d = ImageDraw.Draw(im)
    rrect(d, (x - 18, y - 18, x + sw + 18, y + sh + 18), 26, fill=(28, 34, 44))
    scr = screen(st).resize((sw, sh), Image.NEAREST)
    im.paste(scr, (x, y))
    down_now = bool(finger and finger[2])
    if down_now and not _finger_down.get(Clock.scene):
        CUES.append((Clock.now, "tap"))
    _finger_down[Clock.scene] = down_now
    if finger:
        fx, fy, down, ring = finger
        px, py = x + fx * scale, y + fy * scale
        lay = Image.new("RGBA", im.size, (0, 0, 0, 0))
        ld = ImageDraw.Draw(lay)
        r = 15 * scale / 2
        if ring > 0:
            rr = r + 26 * ring
            ld.ellipse((px - rr, py - rr, px + rr, py + rr), outline=(255, 255, 255, int(160 * (1 - ring))), width=3)
        ld.ellipse((px - r, py - r, px + r, py + r), fill=(255, 255, 255, 150 if down else 70),
                   outline=(255, 255, 255, 220), width=2)
        im.paste(Image.alpha_composite(im.convert("RGBA"), lay).convert("RGB"))


# ------------------------------------------------------------ demo script
# The screen demo is a list of steps.  Each step starts at a time, may move
# the finger, and sets or tweens state.  state_at(t) replays them.

class Demo:
    def __init__(self, base):
        self.base = dict(base)
        self.sets = []      # (t, dict)
        self.tweens = []    # (t0, t1, key, v0, v1)  key may be "gains:3"
        self.touch = []     # (t0, t1, (x0, y0), (x1, y1))
        self.captions = []  # (t, head, body)

    def at(self, t, **kw):
        self.sets.append((t, kw))

    def tween(self, t0, t1, key, v0, v1):
        self.tweens.append((t0, t1, key, v0, v1))

    def tap(self, t, name, dur=0.35, **after):
        cx, cy = centre(name)
        self.touch.append((t, t + dur, (cx, cy), (cx, cy)))
        self.at(t, pressed=name)
        after["pressed"] = None
        self.at(t + dur, **after)

    def drag(self, t0, t1, p0, p1):
        self.touch.append((t0, t1, p0, p1))

    def caption(self, t, head, body):
        self.captions.append((t, head, body))

    def state(self, t):
        st = dict(self.base)
        st["gains"] = list(st.get("gains", [0] * 7))
        for tt, kw in sorted(self.sets, key=lambda e: e[0]):
            if tt <= t:
                for k, v in kw.items():
                    if k == "gains":
                        st["gains"] = list(v)
                    else:
                        st[k] = v
        for t0, t1, key, v0, v1 in self.tweens:
            # a finished drag gives way to anything set after it (a preset
            # replaces every band, including the one that was dragged)
            base_key = "gains" if key.startswith("gains:") else key
            if any(t1 <= ts <= t and base_key in kw for ts, kw in self.sets):
                continue
            if t >= t0:
                k = ease((t - t0) / max(t1 - t0, 1e-6)) if t < t1 else 1.0
                val = v0 + (v1 - v0) * k
                if key.startswith("gains:"):
                    st["gains"][int(key[6:])] = val
                else:
                    st[key] = val
        return st

    def finger(self, t):
        for t0, t1, p0, p1 in self.touch:
            if t0 - 0.25 <= t <= t1 + 0.35:
                if t < t0:
                    return (p0[0], p0[1], False, 0)
                if t > t1:
                    return (p1[0], p1[1], False, clamp((t - t1) / 0.35))
                k = ease((t - t0) / max(t1 - t0, 1e-6))
                return (p0[0] + (p1[0] - p0[0]) * k, p0[1] + (p1[1] - p0[1]) * k, True, 0)
        return None

    def caption_at(self, t):
        cur = None
        for c in self.captions:
            if c[0] <= t:
                cur = c
        return cur


# =================================================================== VIDEO 1

def v1_title(t):
    im, d = chrome(None, None, t)
    a = appear(t, 0.2, 0.8)
    text(d, 64, 190, "JamSpeaker", 72, True, INK, alpha=a)
    text(d, 64, 290, "หลักการทำงานของระบบ", 44, True, PRI, alpha=appear(t, 0.6, 0.8))
    text(d, 64, 370, "ลำโพงบลูทูธบนชิป ESP32 สำหรับระบบ Litejam\nEQ 7 ย่าน · คาราโอเกะตัดเสียงร้อง · จอสัมผัส",
         24, False, BODY, alpha=appear(t, 1.1, 0.8))
    text(d, 64, 520, "วิดีโอ 1 / 2  ·  ฝึกงาน BNK MUSICMALL  ·  ธันวาคม 2026", 17, False, MUTED,
         alpha=appear(t, 1.6, 0.8))
    return im


def v1_what(t):
    im, d = chrome("what it is", "ลำโพงบลูทูธอัจฉริยะ ทำอะไรได้บ้าง", t)
    cards = [
        ("1", "รับเพลงไร้สาย", "บลูทูธ A2DP จาก iPhone หรือ Android\nไม่ต้องต่อสาย", PRI, PRI_S),
        ("2", "ปรับแต่งเสียง", "EQ 7 ย่าน 100 Hz ถึง 6.4 kHz\nย่านละ ±12 dB · พรีเซ็ต 7 แบบ", PRI, PRI_S),
        ("3", "คาราโอเกะ", "ตัดเสียงร้องออก\nหรือเหลือไว้แต่เสียงร้อง", TEAL, TEAL_S),
        ("4", "ควบคุมที่ตัวเครื่อง", "จอสัมผัส 2.8 นิ้ว\nแสดงชื่อเพลง ศิลปิน เวลา", TEAL, TEAL_S),
    ]
    cw, ch = 560, 190
    for i, (n, head, body, col, soft) in enumerate(cards):
        a = appear(t, 0.6 + i * 1.6)
        if a <= 0:
            continue
        cue("pop", ("card", i))
        x = 64 + (i % 2) * (cw + 32)
        y = 150 + (i // 2) * (ch + 28) + int((1 - a) * 12)
        rrect(d, (x, y, x + cw, y + ch), 18, fill=mix(WHITE, BG, a), outline=mix(LINE, BG, a))
        d.ellipse((x + 28, y + 30, x + 80, y + 82), fill=mix(soft, BG, a))
        text(d, x + 54, y + 56, n, 26, True, col, anchor="mm", alpha=a, on=WHITE)
        text(d, x + 104, y + 34, head, 26, True, INK, alpha=a, on=WHITE)
        text(d, x + 104, y + 82, body, 20, False, BODY, alpha=a, on=WHITE)
    a = appear(t, 8.0)
    text(d, 64, 600, "เชื่อมกับระบบ Litejam: ส่งคำสั่งผ่าน BLE ให้ไฟ LED บนคอกีตาร์กระพริบตามเพลง",
         20, False, WARM, alpha=a)
    return im


def flow_dots(d, p0, p1, t, col, n=5, speed=0.45, r=6):
    """Dots running from p0 to p1, to show something travelling along a link."""
    for k in range(n):
        f = (t * speed + k / n) % 1.0
        x = p0[0] + (p1[0] - p0[0]) * f
        y = p0[1] + (p1[1] - p0[1]) * f
        d.ellipse((x - r, y - r, x + r, y + r), fill=col)


def rings(d, cx, cy, t, col, on=BG, n=3, period=1.6, rmax=70, r0=10):
    """Sound waves spreading out from a point."""
    for k in range(n):
        f = ((t / period) + k / n) % 1.0
        r = r0 + f * rmax
        d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=mix(col, on, 1 - f), width=3)


def node(d, box, head, sub, fill=WHITE, edge=LINE, hc=INK, sc=BODY, hs=24, ss=16, dashed=False):
    x0, y0, x1, y1 = box
    if dashed:
        rrect(d, box, 18, fill=fill)
        for x in range(int(x0) + 10, int(x1) - 10, 18):
            d.line((x, y0, x + 9, y0), fill=edge, width=2)
            d.line((x, y1, x + 9, y1), fill=edge, width=2)
    else:
        rrect(d, box, 18, fill=fill, outline=edge, w=2)
    cx = (x0 + x1) / 2
    text(d, cx, y0 + (y1 - y0) / 2 - (12 if sub else 0), head, hs, True, hc, anchor="mm", on=fill)
    if sub:
        text(d, cx, y0 + (y1 - y0) / 2 + 20, sub, ss, False, sc, anchor="mm", on=fill)


BIG_STEPS = [
    (0.0, "มือถือส่งเพลงมาทางบลูทูธ ไม่ต้องต่อสาย"),
    (5.0, "บอร์ด ESP32 รับเพลง แต่งเสียง และตัดเสียงร้อง ทั้งหมดในชิปตัวเดียว"),
    (10.0, "จากนั้นส่งไปชิปขยายเสียง แล้วออกลำโพงซ้ายและขวา"),
    (14.5, "ผู้ใช้สั่งงานทุกอย่างผ่านจอสัมผัส และจอแสดงชื่อเพลงจากมือถือ"),
    (18.5, "และส่งคำสั่งผ่าน BLE ให้ไฟบนคอกีตาร์ Litejam กระพริบตามเพลง"),
]


def v1_overview(t):
    im, d = chrome("big picture", "ภาพรวม: เพลงเดินทางอย่างไร", t)
    cur = [s for s in BIG_STEPS if s[0] <= t][-1]
    text(d, 64, 128, cur[1], 24, False, PRI, alpha=appear(t, cur[0], 0.5))

    phone = (64, 270, 250, 420)
    esp = (400, 210, 790, 500)
    amp = (900, 250, 1050, 350)
    spk = (1110, 230, 1216, 370)
    scr = (500, 560, 690, 650)
    gtr = (930, 540, 1216, 640)
    node(d, phone, "มือถือ", "iPhone / Android")
    rrect(d, esp, 22, fill=WHITE, outline=PRI, w=3)
    text(d, 595, 240, "บอร์ด ESP32", 26, True, INK, anchor="mm", on=WHITE)
    text(d, 595, 272, "สมองของลำโพง", 16, False, MUTED, anchor="mm", on=WHITE)
    inner = ["1  รับเพลงบลูทูธ", "2  แต่งเสียง (EQ 7 ช่วง)", "3  ตัดเสียงร้อง (คาราโอเกะ)"]
    hot = int((t - 5.0) / 1.6) % 3 if 5.0 <= t < 10.0 else -1
    for i, s in enumerate(inner):
        y = 300 + i * 62
        on = i == hot
        rrect(d, (430, y, 760, y + 48), 12, fill=PRI if on else PRI_S)
        text(d, 450, y + 24, s, 19, True, WHITE if on else INK, anchor="lm", on=PRI if on else PRI_S)
    node(d, amp, "ภาคขยาย", "MAX98357A × 2", hs=20, ss=14)
    rrect(d, spk, 18, fill=INK)
    d.ellipse((1163 - 26, 300 - 26, 1163 + 26, 300 + 26), fill=(70, 90, 115))
    text(d, 1163, 392, "ลำโพง", 18, True, INK, anchor="mm")
    # links
    arrow(d, 250, 345, 398, 345, LINE, 4, 10)
    arrow(d, 790, 300, 898, 300, LINE, 4, 10)
    arrow(d, 1050, 300, 1108, 300, LINE, 4, 10)
    flow_dots(d, (256, 345), (392, 345), t, PRI, 4, 0.5)
    if t > 9.0:
        flow_dots(d, (796, 300), (892, 300), t, TEAL, 3, 0.6)
        flow_dots(d, (1054, 300), (1104, 300), t, TEAL, 2, 0.6)
        rings(d, 1163, 300, t, TEAL, n=3, rmax=60, r0=30)
    # the screen
    a = appear(t, 14.0, 0.8)
    if a > 0:
        node(d, scr, "จอสัมผัส", "แตะสั่งงาน", fill=mix(TEAL_S, BG, a), edge=mix(TEAL, BG, a))
        d.line((595, 502, 595, 556), fill=mix(TEAL, BG, a), width=4)
        if t > 15.0:
            flow_dots(d, (595, 554), (595, 506), t, TEAL, 2, 0.7, 5)
            ph = (t - 15.0) % 2.4
            if ph < 0.5:
                rings(d, 668, 584, ph * 3.2, TEAL, on=TEAL_S, n=1, period=1.6, rmax=16, r0=4)
    # the guitar: the Litejam side of the system
    g = appear(t, 18.0, 0.8)
    if g > 0:
        node(d, gtr, "กีตาร์ Litejam", "ไฟ LED บนคอ · คุมผ่าน BLE", fill=mix(WARM_S, BG, g),
             edge=mix(WARM, BG, g), dashed=True)
        for i in range(0, 120, 14):
            x = 792 + i
            d.line((x, 500 + i * 0.35, x + 7, 500 + (i + 7) * 0.35), fill=mix(WARM, BG, g), width=3)
    return im


PATH_BOXES = [
    ("iPhone", "ต้นทางเพลง"),
    ("รับ A2DP", "ถอดรหัส SBC"),
    ("บัฟเฟอร์", "40 KB"),
    ("EQ 7 ย่าน", "biquad × 7"),
    ("คาราโอเกะ", "STFT"),
    ("ระดับเสียง", "+ กันเสียงแตก"),
    ("I2S", "MAX98357A × 2"),
    ("ลำโพง", "ซ้าย · ขวา"),
]
PATH_NOTES = [
    "มือถือบีบอัดเพลงให้เล็กลง แล้วส่งมาทางบลูทูธ",
    "บอร์ดคลายการบีบอัด ได้เสียงดิจิทัลกลับมาเหมือนเดิม",
    "พักเสียงไว้ล่วงหน้า 150 ms ก่อนเริ่มเล่น\nถ้าคลื่นบลูทูธสะดุดแวบหนึ่ง เพลงจะไม่ขาด",
    "ปรับความดังของแต่ละช่วงเสียง ทุ้ม กลาง แหลม ตามที่ผู้ใช้ตั้ง\nไม่ทำให้เสียงช้าลงเลย",
    "เมื่อเปิดโหมดคาราโอเกะ จะลดเสียงร้องลง\nเสียงช้าลงแค่ 11.6 ms ซึ่งหูแทบไม่รู้สึก",
    "ปรับเสียงดังหรือเบาตามจอหรือมือถือ\nและกันไม่ให้เสียงดังจนแตก",
    "ส่งเสียงดิจิทัลไปชิปขยายเสียง 2 ตัว ซ้ายหนึ่ง ขวาหนึ่ง",
    "ออกมาเป็นเสียงที่เราได้ยิน",
]


def arrow(d, x0, y0, x1, y1, col, w=3, head=9):
    d.line((x0, y0, x1, y1), fill=col, width=w)
    ang = math.atan2(y1 - y0, x1 - x0)
    p = [(x1, y1),
         (x1 - head * math.cos(ang) + head * 0.6 * math.sin(ang), y1 - head * math.sin(ang) - head * 0.6 * math.cos(ang)),
         (x1 - head * math.cos(ang) - head * 0.6 * math.sin(ang), y1 - head * math.sin(ang) + head * 0.6 * math.cos(ang))]
    d.polygon(p, fill=col)


def v1_path(t):
    im, d = chrome("signal path", "เส้นทางของเสียง จากมือถือถึงลำโพง", t)
    n = len(PATH_BOXES)
    bw, gap, y0, bh = 128, 18, 150, 92
    x0 = (W - (n * bw + (n - 1) * gap)) // 2
    step, first = 2.6, 1.0
    cur = int(clamp((t - first) / step, 0, n - 1)) if t >= first else -1
    if cur >= 0:
        cue("blip", ("path", cur))
    for i, (a, b) in enumerate(PATH_BOXES):
        x = x0 + i * (bw + gap)
        hot = i == cur
        inside = 1 <= i <= 6
        rrect(d, (x, y0, x + bw, y0 + bh), 14,
              fill=PRI if hot else (PRI_S if inside else WHITE), outline=PRI if hot else LINE, w=2)
        text(d, x + bw / 2, y0 + 34, a, 19, True, WHITE if hot else INK, anchor="mm")
        text(d, x + bw / 2, y0 + 64, b, 15, False, WHITE if hot else BODY, anchor="mm")
        if i < n - 1:
            arrow(d, x + bw + 2, y0 + bh / 2, x + bw + gap - 2, y0 + bh / 2, MUTED, 2, 7)
    # the ESP32 boundary
    ex0, ex1 = x0 + bw + gap // 2 - 6, x0 + 7 * (bw + gap) - gap // 2 + 6
    d.rounded_rectangle((ex0, y0 - 26, ex1, y0 + bh + 14), 16, outline=PRI, width=2)
    text(d, ex0 + 14, y0 - 22, "ในชิป ESP32", 15, True, PRI)
    # packets moving along
    span = n * bw + (n - 1) * gap
    for k in range(9):
        p = ((t * 0.12 + k / 9) % 1.0)
        px = x0 + p * span
        d.ellipse((px - 5, y0 + bh + 34 - 5, px + 5, y0 + bh + 34 + 5), fill=TEAL)
    d.line((x0, y0 + bh + 34, x0 + span, y0 + bh + 34), fill=LINE, width=2)
    # detail of the highlighted stage
    if cur >= 0:
        a = appear(t, first + cur * step, 0.4)
        rrect(d, (64, 320, W - 64, 430), 16, fill=WHITE, outline=LINE)
        text(d, 92, 338, "%d. %s" % (cur + 1, PATH_BOXES[cur][0]), 22, True, PRI, alpha=a, on=WHITE)
        text(d, 300, 338, PATH_NOTES[cur], 21, False, BODY, alpha=a, on=WHITE)
    # control path
    ct = first + n * step + 0.5
    a = appear(t, ct, 0.6)
    if a > 0:
        text(d, 64, 456, "เส้นทางควบคุม (ย้อนกลับ)", 22, True, INK, alpha=a)
        items = [("จอสัมผัส", "แตะสั่งงาน"), ("ESP32", "แปลงเป็นคำสั่ง"), ("AVRC", "บลูทูธ Classic"), ("iPhone", "เล่น / หยุด / ข้าม")]
        cx0 = 64
        for i, (p, q) in enumerate(items):
            x = cx0 + i * 300
            rrect(d, (x, 500, x + 236, 580), 14, fill=mix(TEAL_S, BG, a), outline=mix(TEAL, BG, a))
            text(d, x + 118, 528, p, 20, True, INK, anchor="mm", alpha=a, on=TEAL_S)
            text(d, x + 118, 556, q, 15, False, BODY, anchor="mm", alpha=a, on=TEAL_S)
            if i < 3:
                arrow(d, x + 240, 540, x + 296, 540, mix(TEAL, BG, a), 2, 7)
        b = appear(t, ct + 2.5)
        text(d, 64, 604, "ทางกลับจาก iPhone: ชื่อเพลง ศิลปิน ความยาวเพลง (ขอทุกครั้งที่เปลี่ยนเพลง) "
                         "ตำแหน่งเพลง (ถามทุก 1 วินาที) และระดับเสียง", 19, False, BODY, alpha=b)
    return im


EQ_SEQ = ["FLAT", "POP", "ROCK", "VOCAL", "BASS", "FLAT"]
FREQS = [20 * (1000 ** (i / 119)) for i in range(120)]


def eq_gains_at(t, start=2.0, hold=2.6, morph=1.2):
    k = (t - start) / (hold + morph)
    if k < 0:
        return list(PRESETS["FLAT"]), "FLAT"
    i = int(k)
    if i >= len(EQ_SEQ) - 1:
        return list(PRESETS[EQ_SEQ[-1]]), EQ_SEQ[-1]
    f = (k - i) * (hold + morph)
    a, b = PRESETS[EQ_SEQ[i]], PRESETS[EQ_SEQ[i + 1]]
    m = ease((f - hold) / morph) if f > hold else 0.0
    gains = [a[j] + (b[j] - a[j]) * m for j in range(7)]
    return gains, (EQ_SEQ[i + 1] if m > 0.5 else EQ_SEQ[i])


def v1_eq(t):
    im, d = chrome("equalizer", "หลักการ EQ 7 ย่าน", t)
    gains, name = eq_gains_at(t)
    # sliders
    rrect(d, (64, 140, 560, 480), 18, fill=WHITE, outline=LINE)
    text(d, 92, 156, "พรีเซ็ต", 18, False, MUTED, on=WHITE)
    text(d, 170, 150, name, 26, True, PRI, on=WHITE)
    labels = ["100", "200", "400", "800", "1.6k", "3.2k", "6.4k"]
    for b in range(7):
        cx = 112 + b * 66
        top, bot, zero = 220, 420, 320
        d.line((cx, top, cx, bot), fill=LINE, width=4)
        d.line((cx - 14, zero, cx + 14, zero), fill=MUTED, width=1)
        y = zero - gains[b] / 12 * 100
        col = PRI if gains[b] >= 0 else WARM
        d.line((cx, zero, cx, y), fill=col, width=8)
        d.ellipse((cx - 11, y - 11, cx + 11, y + 11), fill=WHITE, outline=col, width=3)
        text(d, cx, 200, "%+.0f" % gains[b] if abs(gains[b]) > 0.4 else "0", 15, True, INK, anchor="mm", on=WHITE)
        text(d, cx, 446, labels[b], 15, False, BODY, anchor="mm", on=WHITE)
    # response plot
    px0, py0, px1, py1 = 600, 140, W - 64, 480
    rrect(d, (px0, py0, px1, py1), 18, fill=WHITE, outline=LINE)
    gx0, gx1, gy0, gy1 = px0 + 60, px1 - 24, py0 + 46, py1 - 46
    text(d, px0 + 24, py0 + 14, "ผลรวมของตัวกรองทั้ง 7 ตัว (dB)", 17, True, INK, on=WHITE)

    def X(f):
        return gx0 + (math.log10(f) - math.log10(20)) / 3 * (gx1 - gx0)

    def Y(db):
        return gy0 + (12 - db) / 24 * (gy1 - gy0)
    for db in (-12, -6, 0, 6, 12):
        d.line((gx0, Y(db), gx1, Y(db)), fill=LINE if db else MUTED, width=1)
        text(d, gx0 - 10, Y(db), "%+d" % db if db else "0", 13, False, MUTED, anchor="rm", on=WHITE)
    for f, lab in ((100, "100"), (1000, "1k"), (10000, "10k")):
        d.line((X(f), gy0, X(f), gy1), fill=LINE, width=1)
        text(d, X(f), gy1 + 16, lab + " Hz", 13, False, MUTED, anchor="mm", on=WHITE)
    pts = [(X(f), Y(clamp(response_db(gains, f), -13, 13))) for f in FREQS]
    d.line(pts, fill=PRI, width=4, joint="curve")
    bullets(d, 64, 500, [
        "เหมือนปุ่มปรับเสียงทุ้ม-แหลม แต่แบ่งละเอียด 7 ช่วง ตั้งแต่ทุ้มลึก 100 Hz ถึงแหลม 6.4 kHz",
        "ดันขึ้น = ช่วงนั้นดังขึ้น  ·  ดึงลง = เบาลง  ·  ช่วงละไม่เกิน ±12 dB",
        "พรีเซ็ตคือชุดค่าที่ตั้งไว้ให้ เช่น ROCK เน้นทุ้มกับแหลม  VOCAL เน้นช่วงเสียงคน",
    ], t, 1.0, 3.0, 20, 8)
    text(d, 64, 640, "ทางเทคนิค: ตัวกรอง biquad 7 ตัวต่อกัน ตามสูตร RBJ Audio EQ Cookbook · "
                     "100 Hz low shelf · 200–3.2k peaking Q 1.41 · 6.4k high shelf", 15, False, MUTED,
         alpha=appear(t, 10.0))
    return im


def v1_phantom(t):
    im, d = chrome("vocal cut · idea", "หลักการตัดเสียงร้อง: Phantom Center", t)
    # stage: two speakers, a listener, sources between them
    rrect(d, (64, 140, 620, 600), 18, fill=WHITE, outline=LINE)
    Lx, Rx, sy = 140, 544, 210
    for x, lab in ((Lx, "L"), (Rx, "R")):
        rrect(d, (x - 32, sy - 44, x + 32, sy + 44), 10, fill=INK)
        d.ellipse((x - 18, sy - 18, x + 18, sy + 18), fill=(70, 90, 115))
        text(d, x, sy + 68, "ลำโพง" + (" ซ้าย" if lab == "L" else " ขวา"), 16, False, BODY, anchor="mm", on=WHITE)
    d.ellipse((342 - 30, 520 - 30, 342 + 30, 520 + 30), fill=PRI_S, outline=PRI, width=2)
    text(d, 342, 570, "ผู้ฟัง", 16, False, BODY, anchor="mm", on=WHITE)
    cut = appear(t, 11.0, 1.2)
    srcs = [(342, 300, "เสียงร้อง", WARM, True), (205, 360, "กีตาร์", PRI, False),
            (480, 360, "คีย์บอร์ด", TEAL, False), (342, 420, "เบส · กลอง", MUTED, False)]
    for i, (x, y, lab, col, vocal) in enumerate(srcs):
        a = appear(t, 0.6 + i * 1.0)
        if a <= 0:
            continue
        r = 26
        k = a * (1 - 0.75 * cut) if vocal else a
        d.ellipse((x - r, y - r, x + r, y + r), fill=mix(col, WHITE, k * 0.9))
        text(d, x, y - r - 14, lab, 16, True, INK, anchor="mm", alpha=a, on=WHITE)
        if vocal and cut > 0.5:
            text(d, x, y, "ลดลง", 14, True, WHITE, anchor="mm", alpha=(cut - 0.5) * 2, on=col)
    # sound leaving both speakers
    rings(d, Lx, sy, t, PRI, on=WHITE, n=3, rmax=60, r0=56)
    rings(d, Rx, sy, t + 0.4, PRI, on=WHITE, n=3, rmax=60, r0=56)
    bullets(d, 660, 150, [
        "นักร้องมักถูกวางไว้ตรงกลาง\nเสียงร้องจึงออกจากลำโพงซ้ายและขวาเท่ากัน",
        "เครื่องดนตรีมักถูกวางเยื้องไปทางซ้ายหรือขวา",
        "ถ้าหาส่วนที่ซ้ายกับขวาเหมือนกันได้ ก็เจอเสียงร้อง\nแล้วค่อยลดส่วนนั้นลง",
        "แต่เบสกับกลองก็อยู่ตรงกลางเหมือนกัน\nจึงทำเฉพาะช่วงเสียงร้อง 250 ถึง 5000 Hz",
    ], t, 1.0, 2.8, 21, 18)
    return im


rng = random.Random(7)
BINS = []
for i in range(54):
    f = 60 * (16000 / 60) ** (i / 53)
    mag = 0.35 + 0.5 * math.exp(-((math.log10(f) - 3.0) ** 2) / 0.5) + rng.uniform(-0.08, 0.12)
    centre_like = (250 <= f <= 5000) and rng.random() < 0.62
    BINS.append((f, clamp(mag, 0.15, 0.95), centre_like))


def v1_stft(t):
    im, d = chrome("vocal cut · per frequency", "ตัดสินทีละย่านความถี่ด้วย STFT", t)
    px0, py0, px1, py1 = 64, 140, 700, 520
    rrect(d, (px0, py0, px1, py1), 18, fill=WHITE, outline=LINE)
    gx0, gx1, gy0, gy1 = px0 + 30, px1 - 24, py0 + 84, py1 - 74

    def X(f):
        return gx0 + (math.log10(f) - math.log10(60)) / (math.log10(16000) - math.log10(60)) * (gx1 - gx0)
    # the vocal band
    band_a = appear(t, 3.0)
    if band_a > 0:
        d.rectangle((X(250), gy0 - 10, X(5000), gy1), fill=mix(WARM_S, WHITE, band_a))
        text(d, (X(250) + X(5000)) / 2, gy0 - 22, "ย่านเสียงร้อง 250–5000 Hz", 15, True, WARM,
             anchor="mm", alpha=band_a, on=WHITE)
    mark = appear(t, 7.0, 1.0)
    act = appear(t, 11.5, 1.6)
    bw = (gx1 - gx0) / len(BINS) * 0.72
    for j, (f, mag0, c) in enumerate(BINS):
        x = X(f)
        # the music keeps moving: each band rises and falls on its own
        mag = mag0 * (0.82 + 0.18 * math.sin(t * 3.1 + j * 1.7) * math.sin(t * 1.3 + j * 0.6))
        g = 1.0 - (0.8 * act if c else 0.0)
        h = mag * g * (gy1 - gy0)
        col = mix(WARM, PRI, mark) if c else PRI
        d.rectangle((x - bw / 2, gy1 - h, x + bw / 2, gy1), fill=col)
        if c and act > 0.05:
            ho = mag * (gy1 - gy0)
            d.rectangle((x - bw / 2, gy1 - ho, x + bw / 2, gy1 - h), outline=mix(WARM, WHITE, 0.6), width=1)
    d.line((gx0, gy1, gx1, gy1), fill=MUTED, width=1)
    for f, lab in ((100, "100"), (1000, "1k"), (10000, "10k")):
        text(d, X(f), gy1 + 18, lab + " Hz", 13, False, MUTED, anchor="mm", on=WHITE)
    text(d, px0 + 24, py0 + 14, "513 ย่านต่อหน้าต่าง (ภาพนี้แสดงบางส่วน)", 16, True, INK, on=WHITE)
    lg = appear(t, 7.0)
    if lg > 0:
        d.rectangle((px0 + 24, py1 - 30, px0 + 38, py1 - 16), fill=mix(WARM, WHITE, lg))
        text(d, px0 + 46, py1 - 34, "ย่านที่ซ้ายกับขวาเหมือนกัน และกลางดังกว่าข้าง (ถูกลด)", 15, False, BODY,
             alpha=lg, on=WHITE)
    bullets(d, 740, 150, [
        "ตัดเพลงเป็นช่วงสั้น ๆ ทุก 11.6 ms",
        "แยกแต่ละช่วงออกเป็น 513 ระดับเสียง\nเหมือนแยกแสงขาวออกเป็นสีรุ้ง",
        "ระดับเสียงไหนซ้ายกับขวาเหมือนกัน\n= น่าจะเป็นเสียงร้อง → ลดเหลือ 20 %",
        "ระดับเสียงไหนซ้ายกับขวาต่างกัน\n= ดนตรี → ปล่อยไว้เหมือนเดิม",
        "แล้วรวมกลับเป็นเพลง ช้าลงแค่ 11.6 ms",
    ], t, 1.0, 3.0, 20, 14)
    text(d, 64, 548, "ทางเทคนิค: STFT หน้าต่าง 1024 จุด เลื่อนทีละ 512 · ตรวจสองข้อ (ซ้ายขวาคล้ายกัน และกลางดังกว่าข้าง) · "
                     "ไม่ลดถึงศูนย์เพื่อไม่ให้เกิดเสียงฟู่ · ใช้ CPU 33.4 % (รวม EQ 44.2 %)",
         15, False, MUTED, alpha=appear(t, 15.0))
    text(d, 64, 574, "ข้อจำกัด: เพลงโมโน (ซ้ายขวาเหมือนกันทั้งเพลง) ทุกอย่างในช่วง 250–5000 Hz จะถูกลดหมด",
         15, False, WARM, alpha=appear(t, 17.0))
    return im


def v1_flow(t):
    im, d = chrome("vocal cut · in the firmware", "ขั้นตอนทั้งหมดในเฟิร์มแวร์", t)
    paste_fit(im, "v5b_vocal_flow.png", (64, 150, W - 64, 470), alpha=appear(t, 0.3, 0.8))
    d = ImageDraw.Draw(im)
    bullets(d, 64, 500, [
        "เสียงช้าลง 11.6 ms (หนึ่งช่วงเลื่อนหน้าต่าง) ต่ำกว่าเพดาน 30 ms ที่ตั้งไว้สำหรับการฟังเพลง",
        "ใช้ CPU 33.4 % · รวมกับ EQ เป็น 44.2 % ต่ำกว่าเพดาน 60 %",
        "เพลงโมโนใช้ไม่ได้: ซ้ายขวาเหมือนกันทั้งเพลง ทุกอย่างในย่าน 250–5000 Hz จึงถูกลดหมด",
    ], t, 2.0, 3.2, 19, 8)
    return im


def touch_loop_demo():
    dm = Demo(dict(page=0, playing=True, vol=96, title="เพลงตัวอย่าง", artist="ศิลปินตัวอย่าง - อัลบั้ม",
                   pos=62, len=214, gains=list(PRESETS["ROCK"]), preset="ROCK", eq_on=True,
                   kar=0, method="HQ", amount=100))
    dm.tween(0, 30, "pos", 62, 92)
    dm.tap(2.0, "tab1", page=1)
    dm.drag(3.4, 5.0, centre("b0"), (28, 94 - 6 * 3))
    dm.at(3.4, band=0)
    dm.tween(3.6, 5.0, "gains:0", 4, 6)
    dm.at(5.3, band=None, preset="CUSTOM")
    dm.tap(6.8, "tab2", page=2)
    dm.tap(8.2, "k1", kar=1)
    dm.tap(10.4, "tab0", page=0)
    return dm


_loop = touch_loop_demo()


def v1_screen(t):
    im, d = chrome("touch screen", "จอสัมผัสและการควบคุม", t)
    tt = t % 13.0
    device(im, _loop.state(tt), 84, 168, 1.5, _loop.finger(tt))
    d = ImageDraw.Draw(im)
    bullets(d, 640, 160, [
        "แตะเพื่อเล่น หยุด ข้ามเพลง และปรับเสียง\nใช้แทนปุ่มกด 5 ปุ่มแบบเดิม",
        "ลากแท่ง EQ และเลือกโหมดคาราโอเกะได้บนจอ",
        "คำสั่งเล่น/หยุดส่งกลับไปที่มือถือ\nส่วนชื่อเพลงและเวลาส่งมาจากมือถือ",
        "ค่าที่ปรับจำไว้เอง ปิดเครื่องแล้วไม่หาย",
    ], t, 1.0, 3.2, 21, 18)
    text(d, 640, 560, "ทางเทคนิค: จอ 2.8 นิ้ว ST7789 + ทัช XPT2046 ใช้สาย SPI ร่วมกัน\n"
                      "คุยกับมือถือผ่าน AVRC · วาดทั้งจอ 74–76 ms", 15, False, MUTED, alpha=appear(t, 13.0))
    text(d, 84, 560, "ภาพจำลองจากพิกัดเดียวกับเฟิร์มแวร์", 15, False, MUTED)
    return im


def bar(d, x, y, w, frac, col, h=34, bg=LINE):
    d.rounded_rectangle((x, y, x + w, y + h), 8, fill=bg)
    if frac > 0.005:
        d.rounded_rectangle((x, y, x + max(int(w * frac), 12), y + h), 8, fill=col)


def v1_ram(t):
    im, d = chrome("memory budget", "หน่วยความจำ: ข้อจำกัดหลักของ ESP32", t)
    full, scale_w = 75.0, 760
    rows = [("ก่อนแก้", 45.6, 3.0, RED, 1.0), ("หลังแก้", 69.6, 25.8, TEAL, 6.0)]
    for i, (lab, boot, low, col, t0) in enumerate(rows):
        y = 170 + i * 150
        a = appear(t, t0, 0.6)
        if a <= 0:
            continue
        text(d, 64, y, lab, 24, True, INK, alpha=a)
        g = appear(t, t0 + 0.4, 1.2)
        text(d, 230, y - 2, "ตอนบูตว่าง %.1f KB" % boot, 17, False, BODY, alpha=a)
        bar(d, 230, y + 28, scale_w, boot / full * g, PRI_S)
        s = appear(t, t0 + 2.0, 1.4)
        bar(d, 230, y + 72, scale_w, (boot - (boot - low) * s) / full, col)
        text(d, 230 + scale_w + 18, y + 76, "%.1f KB" % (boot - (boot - low) * s), 24, True, col, alpha=s)
        text(d, 230, y + 112, "ขณะต่อ iPhone และเล่นเพลง (ค่าต่ำสุด)", 15, False, MUTED, alpha=s)
    text(d, 64, 122, "หน่วยความจำ (RAM) เหมือนพื้นที่บนโต๊ะทำงานของบอร์ด ว่างอยู่ไม่ถึง 70 KB",
         20, False, PRI, alpha=appear(t, 0.2))
    a = appear(t, 9.5)
    rrect(d, (64, 480, W - 64, 660), 16, fill=mix(WHITE, BG, a), outline=mix(LINE, BG, a))
    bullets(d, 92, 500, [
        "พอต่อมือถือ บลูทูธต้องใช้พื้นที่เพิ่มอีกราว 43 KB",
        "ก่อนแก้ เหลือแค่ 3 KB → บลูทูธทำงานไม่ครบ กดเล่น/หยุดบนจอแล้วมือถือไม่ตอบ และเสียงขาด",
        "แก้โดยลดที่พักเสียงจาก 64 เหลือ 40 KB และพื้นที่วาดจอลงครึ่งหนึ่ง → เหลือ 25.8 KB ใช้งานได้ครบ",
    ], t, 10.0, 2.6, 19, 8, on=WHITE)
    return im


def music_level(t, band):
    """A made-up but lively level per band, 0..1, for the visualiser."""
    beat = max(0.0, math.sin(t * 2 * math.pi * 2.0)) ** 3 if band < 2 else 0.0
    v = 0.35 + 0.25 * math.sin(t * (1.7 + band * 0.9) + band) + 0.2 * math.sin(t * (4.3 + band) + 2 * band)
    return clamp(v + 0.45 * beat, 0.05, 1.0)


def v1_next(t):
    im, d = chrome("litejam system", "เชื่อมกับ Litejam: ไฟบนกีตาร์เต้นตามเพลง", t)
    # left: what the speaker measures
    rrect(d, (64, 140, 470, 430), 18, fill=WHITE, outline=LINE)
    text(d, 88, 156, "ลำโพงวัดความดังแต่ละช่วงเสียง", 18, True, INK, on=WHITE)
    labs = ["100", "200", "400", "800", "1.6k", "3.2k", "6.4k"]
    for b in range(7):
        x = 96 + b * 52
        lv = music_level(t, b)
        h = int(lv * 200)
        d.rounded_rectangle((x, 400 - h, x + 34, 400), 6, fill=mix(PRI, TEAL, b / 6))
        text(d, x + 17, 412, labs[b], 13, False, MUTED, anchor="mm", on=WHITE)
    # middle: the BLE link
    arrow(d, 484, 285, 560, 285, WARM, 4, 10)
    text(d, 522, 252, "BLE", 18, True, WARM, anchor="mm")
    flow_dots(d, (488, 285), (552, 285), t, WARM, 3, 0.8, 5)
    # right: the guitar neck with 140 LEDs in two rows
    nx0, nx1, ny0, ny1 = 580, W - 64, 230, 340
    d.rounded_rectangle((nx0, ny0, nx1, ny1), 30, fill=(92, 62, 40))
    level = sum(music_level(t, b) for b in range(7)) / 7
    lit = int(70 * clamp(level * 1.25))
    for row in range(2):
        for i in range(70):
            x = nx0 + 24 + i * (nx1 - nx0 - 48) / 69
            y = ny0 + 36 + row * 38
            on = i < lit
            col = mix(TEAL, WARM, 1 - i / 69) if on else (70, 50, 35)
            d.ellipse((x - 4, y - 4, x + 4, y + 4), fill=col)
    text(d, (nx0 + nx1) / 2, ny1 + 26, "คอกีตาร์ Litejam · LED 154 ดวง (ภาพจำลอง)", 15, False, MUTED, anchor="mm")
    bullets(d, 64, 470, [
        "ลำโพงดูว่าเพลงดังแค่ไหนในแต่ละช่วงเสียง แล้วส่งคำสั่งผ่าน BLE ไปที่กีตาร์",
        "ไฟ LED 154 ดวงเต้นตามความดังของเพลง ไม่ได้ฟังว่าเป็นโน้ตหรือคอร์ดอะไร",
        "กีตาร์เป็นฝ่ายรับคำสั่งไฟอย่างเดียว เสียงเพลงยังมาจากมือถือ",
    ], t, 1.5, 3.0, 20, 10)
    text(d, 64, 640, "ส่วนนี้ออกแบบแล้ว ยังไม่ได้ทดสอบกับกีตาร์จริง (รอเอกสารวิธีสั่งไฟจากแบรนด์)",
         15, False, MUTED, alpha=appear(t, 8.0))
    return im


def end_card(lines, sub):
    def f(t):
        im, d = chrome(None, None, t)
        text(d, 64, 260, lines, 44, True, INK, alpha=appear(t, 0.2, 0.8))
        text(d, 64, 380, sub, 22, False, BODY, alpha=appear(t, 0.8, 0.8))
        return im
    return f


VIDEO1 = [
    (6, v1_title), (14, v1_what), (23, v1_overview), (30, v1_path), (30, v1_eq),
    (20, v1_phantom), (24, v1_stft), (22, v1_screen), (22, v1_ram),
    (16, v1_next),
    (6, end_card("วิดีโอถัดไป:\nผลการทำงานที่วัดได้", "JamSpeaker · วิดีโอ 2 / 2")),
]


# =================================================================== VIDEO 2

def v2_title(t):
    im, d = chrome(None, None, t)
    text(d, 64, 190, "JamSpeaker", 72, True, INK, alpha=appear(t, 0.2, 0.8))
    text(d, 64, 290, "ผลการทำงานปัจจุบัน", 44, True, TEAL, alpha=appear(t, 0.6, 0.8))
    text(d, 64, 370, "ตัวเลขทุกตัวในวิดีโอนี้วัดจากบอร์ดจริง หรือจากแบบจำลองบนคอมพิวเตอร์\n"
                     "ที่ตรวจแล้วว่าให้ผลตรงกับบอร์ด", 22, False, BODY, alpha=appear(t, 1.1, 0.8))
    text(d, 64, 520, "วิดีโอ 2 / 2  ·  ทดสอบบนบอร์ดวันที่ 1 ธันวาคม 2026", 17, False, MUTED,
         alpha=appear(t, 1.6, 0.8))
    return im


def full_demo():
    dm = Demo(dict(page=0, playing=False, vol=96, gains=[0] * 7, preset="FLAT", eq_on=True,
                   kar=0, method="HQ", amount=100))
    # calibration (first boot only)
    dm.at(0.0, cal=0)
    dm.caption(0.0, "ปรับเทียบทัชครั้งแรก", "แตะกากบาท 3 จุด ค่าเก็บไว้ในหน่วยความจำถาวร\nรีบูตแล้วไม่ต้องทำอีก")
    for i, (x, y) in enumerate(((24, 24), (296, 24), (24, 216))):
        dm.touch.append((1.2 + i * 1.5, 1.6 + i * 1.5, (x, y), (x, y)))
        dm.at(1.6 + i * 1.5, cal=i + 1)
    dm.at(6.0, cal=-1)
    # phone connects
    dm.caption(6.0, "ยังไม่มีมือถือ", "จอแสดง STANDBY · บูตแล้วหน่วยความจำว่าง 69.6 KB")
    dm.at(9.0, playing=True, title="เพลงตัวอย่าง ภาษาไทย", artist="ศิลปินตัวอย่าง - อัลบั้มตัวอย่าง",
          pos=0, len=226)
    dm.caption(9.0, "ต่อ iPhone แล้ว", "ชื่อเพลง ศิลปิน อัลบั้ม และเวลา ส่งมาจาก iPhone ผ่าน AVRC\n"
                                       "รองรับภาษาไทย · ตำแหน่งเพลงถามทุก 1 วินาที")
    dm.tween(9.0, 21.0, "pos", 0, 12)
    # pause / play
    dm.caption(15.0, "เล่น / หยุด", "กดบนจอแล้ว iPhone ตอบรับคำสั่งและหยุดจริง\n(ก่อนแก้ RAM คำสั่งนี้ไม่ไปถึง iPhone เลย)")
    dm.tap(16.0, "play", playing=False)
    dm.at(16.0, pos=12)
    dm.tween(16.0, 18.5, "pos", 12, 12)
    dm.tap(18.5, "play", playing=True)
    dm.tween(18.5, 23.0, "pos", 12, 17)
    # next track
    dm.caption(22.0, "ข้ามเพลง", "iPhone เปลี่ยนเพลงแล้วแจ้งกลับ\nบอร์ดขอชื่อเพลงใหม่ จอเปลี่ยนตาม")
    dm.tap(23.0, "next")
    dm.at(23.6, title="เพลงถัดไป (ตัวอย่าง)", artist="ศิลปินอีกคน - ซิงเกิล", pos=0, len=198)
    dm.tween(23.6, 60.0, "pos", 0, 36)
    # volume
    dm.caption(28.0, "ระดับเสียงตรงกันสองทาง", "ลากแถบบนจอ → iPhone ได้ค่าใหม่\nกดปุ่มข้าง iPhone → ตัวเลขบนจอเปลี่ยนตาม")
    dm.drag(29.0, 31.0, (74 + 172 * 96 / 127, 176), (74 + 172 * 60 / 127, 176))
    dm.tween(29.0, 31.0, "vol", 96, 60)
    dm.tween(33.0, 34.5, "vol", 60, 79)
    dm.caption(33.0, "ระดับเสียงตรงกันสองทาง", "กดปุ่มข้าง iPhone (ไม่ได้แตะจอ)\nตัวเลข VOL บนจอเปลี่ยนตามเอง")
    # EQ
    dm.caption(36.5, "แท็บ EQ", "ลากแท่งขึ้นลงปรับทีละ 1 dB\nจุดสีส้มข้างชื่อ = ยังไม่บันทึก")
    dm.tap(37.0, "tab1", page=1)
    dm.drag(38.6, 40.4, centre("b0"), (28, 94 - 6 * 3))
    dm.at(38.6, band=0)
    dm.tween(38.8, 40.4, "gains:0", 0, 6)
    dm.at(40.7, band=None, preset="CUSTOM", unsaved=True)
    dm.drag(41.4, 42.8, centre("b5"), (248, 94 - 3 * 3))
    dm.at(41.4, band=5)
    dm.tween(41.6, 42.8, "gains:5", 0, 3)
    dm.at(43.1, band=None)
    dm.caption(43.5, "บันทึกอัตโนมัติ", "ไม่แตะจอ 3 วินาที → เขียนลงแฟลชเอง จุดสีส้มหายไป")
    dm.at(46.1, unsaved=False)
    dm.caption(47.0, "พรีเซ็ต", "ลูกศรเลื่อนพรีเซ็ต 7 แบบ\nFLAT POP ROCK JAZZ ACOUSTIC VOCAL BASS")
    for i, p in enumerate(("FLAT", "POP", "ROCK")):
        tt = 48.0 + i * 1.6
        dm.tap(tt, "pup", preset=p, gains=list(PRESETS[p]), unsaved=True)
    # karaoke
    dm.caption(53.5, "แท็บ KARAOKE", "เลือกตัดเสียงร้อง วิธี HQ และความแรง\nเปลี่ยนโหมดแล้วเสียงไม่ขาด (หลังแก้ RAM)")
    dm.tap(54.0, "tab2", page=2, unsaved=False)
    dm.tap(55.6, "k1", kar=1)
    dm.drag(57.4, 59.0, (178 + 122, 156), (178 + 122 * 0.6, 156))
    dm.tween(57.4, 59.0, "amount", 100, 60)
    dm.drag(59.6, 60.8, (178 + 122 * 0.6, 156), (178 + 122, 156))
    dm.tween(59.6, 60.8, "amount", 60, 100)
    dm.tap(62.0, "k2", kar=2)
    dm.tap(64.0, "k0", kar=0)
    dm.tap(66.0, "tab0", page=0)
    dm.caption(66.0, "ทุกอย่างสั่งจากจอ", "ถอดปุ่มกด 5 ปุ่มออกแล้ว (1 ธ.ค.)\nคำสั่ง serial เหลือไว้ใช้ทดสอบอัตโนมัติ")
    return dm


_full = full_demo()


def v2_demo(t):
    im, d = chrome("live screen", "หน้าจอที่ใช้งานได้ตอนนี้", t)
    device(im, _full.state(t), 84, 150, 2.0, _full.finger(t))
    d = ImageDraw.Draw(im)
    cap = _full.caption_at(t)
    if cap:
        a = appear(t, cap[0], 0.4)
        rrect(d, (790, 150, W - 64, 520), 18, fill=WHITE, outline=LINE)
        text(d, 818, 176, wrap(cap[1], 26, 370, True), 26, True, PRI, alpha=a, on=WHITE)
        text(d, 818, 236, wrap(cap[2], 20, 370), 20, False, BODY, alpha=a, on=WHITE, spacing=1.5)
    text(d, 64, 662, "ภาพจำลองจากพิกัดเดียวกับเฟิร์มแวร์ · ทุกขั้นที่แสดงทดสอบบนบอร์ดจริงกับ iPhone วันที่ 1 ธ.ค. 2026",
         15, False, MUTED)
    return im


import json as _json
SWEEP = _json.load(open(os.path.join(HERE, "eq_sweep_measured.json"), encoding="utf-8"))


def v2_eq(t):
    im, d = chrome("result · equalizer", "EQ: บอร์ดทำได้ตรงกับที่ออกแบบ", t)
    cases = SWEEP["cases"]
    per = 20.0 / len(cases)
    i = min(int(t / per), len(cases) - 1)
    cue("blip", ("case", i))
    c = cases[i]
    lt = t - i * per
    px0, py0, px1, py1 = 64, 140, 760, 560
    rrect(d, (px0, py0, px1, py1), 18, fill=WHITE, outline=LINE)
    text(d, px0 + 24, py0 + 16, "ค่าตั้ง %d / %d :  %s" % (i + 1, len(cases), c["label"]), 20, True, INK, on=WHITE)
    gx0, gx1, gy0, gy1 = px0 + 64, px1 - 28, py0 + 90, py1 - 60

    def X(f):
        return gx0 + (math.log10(f) - math.log10(20)) / 3 * (gx1 - gx0)

    def Y(db):
        return gy0 + (13 - db) / 26 * (gy1 - gy0)
    for db in (-12, -6, 0, 6, 12):
        d.line((gx0, Y(db), gx1, Y(db)), fill=LINE if db else MUTED, width=1)
        text(d, gx0 - 12, Y(db), "%+d" % db if db else "0", 14, False, MUTED, anchor="rm", on=WHITE)
    for f, lab in ((20, "20"), (100, "100"), (1000, "1k"), (10000, "10k"), (20000, "20k")):
        text(d, X(f), gy1 + 18, lab, 14, False, MUTED, anchor="mm", on=WHITE)
    text(d, (gx0 + gx1) / 2, gy1 + 42, "ความถี่ (Hz)  ·  แกนตั้ง = ดังขึ้น/เบาลง (dB)", 14, False, MUTED,
         anchor="mm", on=WHITE)
    pts = c["points"]
    d.line([(X(p[0]), Y(p[2])) for p in pts], fill=PRI_S, width=6)
    d.line([(X(p[0]), Y(p[2])) for p in pts], fill=PRI, width=2)
    shown = int(len(pts) * clamp(lt / (per * 0.7)))
    for p in pts[:shown]:
        x, y = X(p[0]), Y(p[1])
        d.ellipse((x - 4, y - 4, x + 4, y + 4), fill=WARM)
    d.line((px0 + 28, py0 + 62, px0 + 58, py0 + 62), fill=PRI, width=3)
    text(d, px0 + 66, py0 + 52, "ที่ออกแบบ", 15, False, BODY, on=WHITE)
    d.ellipse((px0 + 170, py0 + 58, px0 + 178, py0 + 66), fill=WARM)
    text(d, px0 + 186, py0 + 52, "ที่บอร์ดวัดได้จริง", 15, False, BODY, on=WHITE)
    if shown == len(pts):
        text(d, px1 - 24, py0 + 18, "คลาด %.3f dB · ผ่าน" % c["max_err_db"], 18, True, TEAL, anchor="ra", on=WHITE)
    bullets(d, 800, 150, [
        "ปล่อยเสียงทดสอบ 61 ความถี่\nผ่าน EQ บนบอร์ดจริง",
        "วัดว่าแต่ละความถี่ดังขึ้นหรือเบาลง\nเท่าไร แล้วเทียบกับที่ออกแบบ",
        "จุดส้มทับเส้นน้ำเงินทุกจุด\n= บอร์ดทำได้ตรงตามแบบ",
    ], t, 0.8, 3.0, 20, 14)
    stat(d, 800, 430, "7 / 7 ผ่าน", "คลาดมากสุด 0.001 dB", t, 12.0, TEAL)
    return im


VOCAL_PARTS = [("เสียงร้อง", -5.85, WARM), ("เสียงก้อง", -1.31, MUTED), ("คีย์บอร์ด", -1.45, PRI),
               ("กีตาร์", -1.01, PRI), ("เบส", -0.05, TEAL), ("กลองเตะ", -0.01, TEAL), ("ฉาบ", -0.05, TEAL)]


def v2_vocal(t):
    im, d = chrome("result · karaoke", "คาราโอเกะ: เสียงร้องลดมากกว่าดนตรี", t)
    rrect(d, (64, 140, 700, 560), 18, fill=WHITE, outline=LINE)
    text(d, 92, 158, "ระดับที่เปลี่ยนไปของแต่ละส่วนหลังตัดเสียงร้อง (dB)", 18, True, INK, on=WHITE)
    zx, sc = 250, 62
    for i, (lab, v, col) in enumerate(VOCAL_PARTS):
        y = 214 + i * 46
        a = appear(t, 0.8 + i * 0.5, 0.9)
        text(d, 92, y + 4, lab, 18, False, BODY, on=WHITE)
        w = -v * sc * a
        d.rounded_rectangle((zx, y, zx + max(w, 3), y + 28), 6, fill=col)
        if a > 0.6:
            text(d, zx + w + 12, y + 2, "%.2f" % v, 18, True, col, on=WHITE)
    d.line((zx, 206, zx, 540), fill=MUTED, width=1)
    stat(d, 740, 150, "−5.9 dB", "เสียงร้องเบาลงมากที่สุด", t, 5.0, WARM)
    stat(d, 740, 250, "−1.0 / −1.5 dB", "กีตาร์ / คีย์บอร์ด เบาลงนิดเดียว", t, 7.0, PRI)
    stat(d, 740, 350, "11.6 ms", "เสียงช้าลงจากการแยกเสียง", t, 9.0, PRI)
    stat(d, 740, 450, "44.2 %", "ใช้กำลังชิปรวม EQ (เพดานที่ตั้งไว้ 60 %)", t, 11.0, TEAL)
    text(d, 64, 584, "วัดด้วยแบบจำลองบนคอมพิวเตอร์ที่ให้ผลตรงกับบอร์ด (SEPTEST) และเพลงทดสอบที่แยกส่วนไว้\n"
                     "ค่าตั้งนี้เลือกให้ดนตรีเสียน้อย แลกกับเสียงร้องที่ลดน้อยลงจากเดิม −12.6 dB",
         17, False, MUTED, alpha=appear(t, 13.0))
    return im


FIXES = [
    ("บอร์ดรีเซ็ตเพราะไฟตกตอนเสียงดัง", "6 → 0 ครั้ง", 6, 0, 6, "แยกเส้นไฟภาคขยายออกจากบอร์ด"),
    ("เสียงขาดต่อ 40 วินาที", "101 → 8 ครั้ง", 101, 8, 101, "สะสมเสียง 150 ms (300 ms ได้ 2 ครั้ง)"),
    ("หน่วยความจำต่ำสุดขณะต่อ iPhone", "3 → 25.8 KB", 3, 25.8, 30, "บัฟเฟอร์ 64 → 40 KB · แถบวาดจอ 10 → 5 KB"),
    ("แตะจอลงช่องว่างระหว่างปุ่ม", "7 จาก 49 ครั้ง", 7, None, 49, "เผื่อระยะ 12 px · ยังไม่ได้นับซ้ำ"),
]


def v2_fixes(t):
    im, d = chrome("problems solved", "ปัญหาที่เจอและผลหลังแก้", t)
    for i, (lab, badge, before, after, full, how) in enumerate(FIXES):
        y = 140 + i * 128
        a = appear(t, 0.5 + i * 3.0, 0.6)
        if a <= 0:
            continue
        cue("pop", ("fix", i))
        if appear(t, 1.2 + i * 3.0, 1.2) >= 1.0:
            cue("chime", ("fixdone", i))
        rrect(d, (64, y, W - 64, y + 112), 16, fill=mix(WHITE, BG, a), outline=mix(LINE, BG, a))
        text(d, 92, y + 18, lab, 21, True, INK, alpha=a, on=WHITE)
        text(d, 92, y + 56, how, 17, False, BODY, alpha=a, on=WHITE)
        g = appear(t, 1.2 + i * 3.0, 1.2)
        bx, bw = 640, 380
        d.rounded_rectangle((bx, y + 22, bx + bw, y + 46), 6, fill=LINE)
        d.rounded_rectangle((bx, y + 22, bx + max(int(bw * before / full), 6), y + 46), 6, fill=RED)
        text(d, bx - 10, y + 24, "ก่อน", 14, False, MUTED, anchor="ra", on=WHITE)
        if after is not None:
            d.rounded_rectangle((bx, y + 60, bx + bw, y + 84), 6, fill=LINE)
            d.rounded_rectangle((bx, y + 60, bx + max(int(bw * after / full * g), 6), y + 84), 6, fill=TEAL)
            text(d, bx - 10, y + 62, "หลัง", 14, False, MUTED, anchor="ra", on=WHITE)
        text(d, W - 84, y + 40, badge, 22, True, TEAL if after is not None else WARM, anchor="ra",
             alpha=g, on=WHITE)
    return im


def v2_open(t):
    im, d = chrome("not done yet", "สิ่งที่ยังไม่ได้ทำหรือยังไม่ได้วัด", t)
    bullets(d, 64, 150, [
        "วัดเสียงขาดซ้ำด้วยค่าตั้งใหม่ (บัฟเฟอร์ 40 KB สะสม 150 ms) · ตอนนี้ยังเป็นค่าคาดการณ์",
        "วัดความหน่วงตั้งแต่แตะจอจนเสียงเปลี่ยน",
        "เทียบคุณภาพการตัดเสียงร้องกับเครื่องคาราโอเกะจริงในตลาด",
        "ภาพปกเพลง: iPhone ส่งได้ แต่หน่วยความจำไม่พอถอดรหัสภาพ",
        "แก้ไฟล์ PCB ให้มีขาทัช 5 ขา ก่อนสั่งทำแผ่นจริง",
    ], t, 0.8, 1.6, 25, 24, dot=WARM)
    return im


VIDEO2 = [
    (7, v2_title), (70, v2_demo), (22, v2_eq), (24, v2_vocal), (22, v2_fixes), (14, v2_open),
    (6, end_card("ขอบคุณครับ", "JamSpeaker · ลำโพงบลูทูธสำหรับระบบ Litejam")),
]


# ------------------------------------------------------------------ render

def render(scenes, path, label, still=False):
    Clock.total = sum(s[0] for s in scenes)
    Clock.label = label
    bg = Image.new("RGB", (W, H), BG)
    if still:
        base = os.path.splitext(path)[0]
        g = 0.0
        for i, (dur, fn) in enumerate(scenes):
            Clock.now = g + dur * 0.85
            fn(dur * 0.85).save("%s_scene%02d.png" % (base, i + 1))
            g += dur
        print("stills:", base + "_scene*.png")
        return
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), FPS, (W, H))
    if not vw.isOpened():
        raise SystemExit("cannot open the video writer")
    g = 0.0
    reset_cues()
    for k, (dur, fn) in enumerate(scenes):
        Clock.scene = k
        if k:
            CUES.append((g, "whoosh"))
        n = int(round(dur * FPS))
        for i in range(n):
            t = i / FPS
            Clock.now = g + t
            frame = fn(t)
            a = min(1.0, t / FADE, (dur - t) / FADE)
            if a < 1:
                frame = Image.blend(bg, frame, max(a, 0.0))
            vw.write(cv2.cvtColor(np.asarray(frame), cv2.COLOR_RGB2BGR))
        g += dur
        print("  %-14s %5.1f s  (%.0f / %.0f)" % (fn.__name__, dur, g, Clock.total), flush=True)
    vw.release()
    print("wrote", path, "%.0f s" % Clock.total)


def main():
    which = [a for a in sys.argv[1:] if a in ("1", "2")] or ["1", "2"]
    still = "--still" in sys.argv
    os.makedirs(OUT_DIR, exist_ok=True)
    if "1" in which:
        render(VIDEO1, os.path.join(OUT_DIR, "JamSpeaker_video1_principles.mp4"),
               "JamSpeaker · วิดีโอ 1/2 หลักการทำงาน", still)
    if "2" in which:
        render(VIDEO2, os.path.join(OUT_DIR, "JamSpeaker_video2_results.mp4"),
               "JamSpeaker · วิดีโอ 2/2 ผลการทำงาน", still)


if __name__ == "__main__":
    main()
