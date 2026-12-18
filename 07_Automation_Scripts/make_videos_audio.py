# -*- coding: utf-8 -*-
"""Music and sound effects for the two JamSpeaker videos, with room left for a
voice-over the intern records himself, plus the timed script to record from.

    .venv_video\\Scripts\\python.exe make_videos_audio.py        both videos
    .venv_video\\Scripts\\python.exe make_videos_audio.py 2      only the second

Writes, for each video:
    01_Presentation/Media/<name>_music_sfx.mp4    pictures + music + effects (H.264/AAC)
    01_Presentation/Media/stems/<name>_music.wav  the music alone
    01_Presentation/Media/stems/<name>_sfx.wav    the effects alone
and once:
    01_Presentation/Speech_Scripts/บทพากย์วิดีโอ_JamSpeaker.txt   the lines with their times

Scene lengths are the ones make_videos_voice.py worked out from the AI voice,
so every line has room to be said at a normal pace.  The music is generated
here (chords, bass, a soft beat), so nothing in it belongs to anyone else; it
sits low, at about -26 dB RMS, so a voice laid on top stays clear.  Effects are
placed at the moments the pictures report through make_videos.CUES.
"""
import os
import subprocess
import sys
import wave

import numpy as np
from scipy.signal import butter, sosfilt

import make_videos as mv
import make_videos_voice as vv

SR = 48000
FFMPEG = vv.FFMPEG
MEDIA = mv.OUT_DIR
STEMS = os.path.join(MEDIA, "stems")
SCRIPT_DIR = os.path.join(mv.ROOT, "01_Presentation", "Speech_Scripts")
rng = np.random.default_rng(11)


def db(x):
    return 10 ** (x / 20)


def midi(n):
    return 440.0 * 2 ** ((n - 69) / 12)


def env_adsr(n, a, r):
    e = np.ones(n, np.float32)
    na, nr = int(a * SR), int(r * SR)
    if na:
        e[:na] = np.linspace(0, 1, na)
    if nr:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


def add(buf, start_s, sig):
    i = int(start_s * SR)
    if i >= len(buf):
        return
    j = min(len(buf), i + len(sig))
    buf[i:j] += sig[:j - i]


# ------------------------------------------------------------------ music

PROGRESSIONS = {
    # (bass note, chord tones) per two bars
    1: [(48, [60, 64, 67, 71]), (45, [57, 60, 64, 67]), (41, [57, 60, 64, 65]), (43, [55, 59, 62, 67])],
    2: [(41, [57, 60, 64, 65]), (43, [55, 59, 62, 67]), (40, [55, 59, 62, 64]), (45, [57, 60, 64, 69])],
}
BPM = 92


def music(seconds, which):
    n = int(seconds * SR) + SR
    L = np.zeros(n, np.float32)
    R = np.zeros(n, np.float32)
    beat = 60.0 / BPM
    bar = 4 * beat
    prog = PROGRESSIONS[which]
    t_chord = 2 * bar
    k = 0
    while k * t_chord < seconds + t_chord:
        bass, tones = prog[k % len(prog)]
        t0 = k * t_chord
        m = int(t_chord * SR)
        tt = np.arange(m) / SR
        # pad: each tone as three slightly detuned sines, spread left and right
        pad_l = np.zeros(m, np.float32)
        pad_r = np.zeros(m, np.float32)
        for tone in tones:
            f = midi(tone)
            for dt, side in ((-0.003, "l"), (0.0, "c"), (0.003, "r")):
                s = np.sin(2 * np.pi * f * (1 + dt) * tt).astype(np.float32)
                if side in "lc":
                    pad_l += s
                if side in "rc":
                    pad_r += s
        e = env_adsr(m, 0.9, 0.9) * (0.85 + 0.15 * np.sin(2 * np.pi * 0.25 * tt)).astype(np.float32)
        add(L, t0, pad_l * e * 0.05)
        add(R, t0, pad_r * e * 0.05)
        # bass on beats 1 and 3
        for b in range(8):
            if b % 2:
                continue
            bt = np.arange(int(beat * 1.9 * SR)) / SR
            fb = midi(bass)
            s = (np.sin(2 * np.pi * fb * bt) + 0.25 * np.sin(4 * np.pi * fb * bt)) * np.exp(-bt * 2.2)
            add(L, t0 + b * beat, (s * 0.22).astype(np.float32))
            add(R, t0 + b * beat, (s * 0.22).astype(np.float32))
        # a quiet arpeggio on the eighths, an octave up
        arp = tones + [tones[1] + 12]
        for e8 in range(16):
            at = np.arange(int(0.35 * SR)) / SR
            f = midi(arp[e8 % len(arp)] + 12)
            s = (np.sin(2 * np.pi * f * at) + 0.3 * np.sin(6 * np.pi * f * at)) * np.exp(-at * 9)
            pan = 0.35 + 0.3 * ((e8 * 3) % 5) / 4
            add(L, t0 + e8 * beat / 2, (s * 0.035 * (1 - pan)).astype(np.float32))
            add(R, t0 + e8 * beat / 2, (s * 0.035 * pan).astype(np.float32))
        # soft kick on 1 and 3, hat on the off-beats
        for b in range(8):
            if b % 2 == 0:
                kt = np.arange(int(0.3 * SR)) / SR
                ph = 2 * np.pi * np.cumsum(45 + 75 * np.exp(-kt * 30)) / SR
                s = np.sin(ph) * np.exp(-kt * 11)
                add(L, t0 + b * beat, (s * 0.16).astype(np.float32))
                add(R, t0 + b * beat, (s * 0.16).astype(np.float32))
            hn = int(0.05 * SR)
            hat = rng.standard_normal(hn).astype(np.float32) * np.exp(-np.arange(hn) / SR * 70)
            add(L, t0 + b * beat + beat / 2, hat * 0.012)
            add(R, t0 + b * beat + beat / 2, hat * 0.012)
        k += 1
    sos = butter(2, 3500, "low", fs=SR, output="sos")
    L, R = sosfilt(sos, L), sosfilt(sos, R)
    L, R = L[:int(seconds * SR)], R[:int(seconds * SR)]
    fade = env_adsr(len(L), 2.0, 3.0)
    L, R = L * fade, R * fade
    rms = np.sqrt(np.mean(np.concatenate([L, R]) ** 2)) or 1.0
    g = db(-26) / rms                               # a bed, not a feature
    return (L * g).astype(np.float32), (R * g).astype(np.float32)


# ------------------------------------------------------------------ effects

def fx_whoosh():
    n = int(0.7 * SR)
    x = rng.standard_normal(n).astype(np.float32)
    lo = sosfilt(butter(2, [250, 1400], "band", fs=SR, output="sos"), x)
    hi = sosfilt(butter(2, [1400, 5000], "band", fs=SR, output="sos"), x)
    t = np.arange(n) / SR
    rise = np.clip(t / 0.4, 0, 1)
    e = np.sin(np.pi * np.clip(t / 0.7, 0, 1)) ** 2
    s = (lo * (1 - 0.6 * rise) + hi * rise * 0.7) * e
    return (s / np.max(np.abs(s)) * db(-20)).astype(np.float32)


def fx_pop():
    t = np.arange(int(0.09 * SR)) / SR
    f = 900 * np.exp(-t * 18) + 380
    s = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t * 45)
    return (s * db(-27)).astype(np.float32)


def fx_tap():
    t = np.arange(int(0.05 * SR)) / SR
    click = rng.standard_normal(len(t)) * np.exp(-t * 900)
    tone = np.sin(2 * np.pi * 2300 * t) * np.exp(-t * 120)
    s = 0.5 * click + tone
    return (s / np.max(np.abs(s)) * db(-21)).astype(np.float32)


def fx_chime():
    t = np.arange(int(1.1 * SR)) / SR
    s = (np.sin(2 * np.pi * 1046.5 * t) + 0.7 * np.sin(2 * np.pi * 1568.0 * t)
         + 0.15 * np.sin(2 * np.pi * 1046.5 * 2.76 * t)) * np.exp(-t * 4.5)
    s *= np.clip(t / 0.004, 0, 1)
    return (s / np.max(np.abs(s)) * db(-21)).astype(np.float32)


def fx_blip():
    t = np.arange(int(0.07 * SR)) / SR
    s = np.sin(2 * np.pi * 1320 * t) * np.exp(-t * 60) * np.clip(t / 0.003, 0, 1)
    return (s * db(-28)).astype(np.float32)


FX = {"whoosh": fx_whoosh(), "pop": fx_pop(), "tap": fx_tap(), "chime": fx_chime(), "blip": fx_blip()}
LEADIN = {"whoosh": 0.35}         # a whoosh peaks on the cut, so it starts a little before


def effects(seconds, cues):
    buf = np.zeros(int(seconds * SR) + SR, np.float32)
    last = {}
    for t, kind in sorted(cues):
        # a run of pops within a few frames is one sound, not a rattle
        if kind == "pop" and t - last.get("pop", -9) < 0.25:
            continue
        last[kind] = t
        add(buf, max(0.0, t - LEADIN.get(kind, 0.0)), FX[kind])
    return buf[:int(seconds * SR)]


# ------------------------------------------------------------------ files

def write_wav(path, chans):
    data = np.stack(chans, axis=1) if len(chans) > 1 else chans[0][:, None]
    data = np.clip(data, -1, 1)
    with wave.open(path, "wb") as w:
        w.setnchannels(data.shape[1])
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((data * 32767).astype(np.int16).tobytes())


SPOKEN_TO_WRITTEN = [
    ("แจมสปีกเกอร์", "JamSpeaker"), ("อีเอสพีสามสอง", "ESP32"), ("ไลท์แจม", "Litejam"),
    ("อีคิว", "EQ"), ("ไอโฟน", "iPhone"), ("บีแอลอี", "BLE"), ("แอลอีดี", "LED"),
]


def written(line):
    """The spoken spelling back to how the names are written, with a space each side."""
    for a, b in SPOKEN_TO_WRITTEN:
        line = line.replace(a, " " + b + " ")
    return " ".join(line.split())


def mmss(s):
    return "%d:%04.1f" % (int(s // 60), s % 60)


def script_rows(video):
    """[(scene no., scene name, start, end, line)] in the video's own timing."""
    scenes = mv.VIDEO1 if video == 1 else mv.VIDEO2
    lines = vv.N1 if video == 1 else vv.N2
    planned, _, total = vv.plan(video)
    rows, g = [], 0.0
    for k, ((dur, fn), line) in enumerate(zip(planned, lines)):
        name = scenes[k][1].__name__
        if line is None:
            clips = [vv.pcm(t) for _, t in vv.DEMO_LINES]
            _, starts, _ = vv.demo_warp(vv.DEMO_LINES, clips)
            ends = starts[1:] + [dur]
            for (dt, txt), s, e in zip(vv.DEMO_LINES, starts, ends):
                rows.append((k + 1, name, g + s + 0.3, g + e - 0.2, txt))
        else:
            rows.append((k + 1, name, g + vv.LEAD, g + dur - 0.4, line))
        g += dur
    return rows, total


SCENE_TITLES = {
    "v1_title": "เปิดเรื่อง", "v1_what": "ทำอะไรได้บ้าง", "v1_overview": "ภาพรวม", "v1_path": "เส้นทางเสียง",
    "v1_eq": "หลักการ EQ", "v1_phantom": "ตัดเสียงร้อง: Phantom Center", "v1_stft": "ตัดสินทีละความถี่",
    "v1_screen": "จอสัมผัส", "v1_ram": "หน่วยความจำ", "v1_next": "เชื่อมกับ Litejam: ไฟบนกีตาร์", "f": "ปิดท้าย",
    "v2_title": "เปิดเรื่อง", "v2_demo": "เดโมหน้าจอ", "v2_eq": "ผล EQ", "v2_vocal": "ผลคาราโอเกะ",
    "v2_fixes": "ปัญหาที่แก้แล้ว", "v2_open": "สิ่งที่ยังไม่ได้ทำ",
}


def write_script():
    os.makedirs(SCRIPT_DIR, exist_ok=True)
    out = ["บทพากย์วิดีโอ JamSpeaker",
           "=" * 60,
           "",
           "วิธีใช้",
           "  - เวลา [เริ่ม – จบ] คือช่วงที่ภาพของประโยคนั้นอยู่บนจอ ให้เริ่มพูดราวเวลา 'เริ่ม'",
           "    และพูดจบก่อนเวลา 'จบ' พูดช้าหรือเร็วกว่านี้นิดหน่อยได้ ภาพจะไม่ตัดกลางประโยค",
           "  - 'ใช้เวลาราว' คือความยาวตอนเสียง AI อ่าน ใช้เทียบจังหวะ ไม่ต้องตรงเป๊ะ",
           "  - อัดในห้องเงียบ ปิดพัดลม/แอร์ ไมค์ห่างปากราวหนึ่งฝ่ามือ อัดทีละตอนหรือทีละประโยคก็ได้",
           "  - ถ้าอัดทีละประโยค ตั้งชื่อไฟล์เป็น v1_01.wav, v1_02.wav ... (ตามลำดับในบทนี้)",
           "    ส่งมาให้ผม ผมวางให้ตรงเวลาและผสมกับดนตรีให้ได้",
           "  - ถ้าตัดต่อเอง: ใช้ไฟล์ *_music_sfx.mp4 เป็นภาพ แล้ววางเสียงพากย์ทับตามเวลาในบทนี้",
           "    ดนตรีอยู่ต่ำไว้แล้ว ถ้ายังดังไป ใช้ไฟล์แยกใน Media/stems ปรับเองได้",
           ""]
    for video in (1, 2):
        rows, total = script_rows(video)
        out += ["", "#" * 60,
                "ตอนที่ %d  %s  (ยาว %s)" % (video, "หลักการทำงาน" if video == 1 else "ผลการทำงาน", mmss(total)),
                "ไฟล์ภาพ: JamSpeaker_video%d_%s_music_sfx.mp4" % (video, "principles" if video == 1 else "results"),
                "#" * 60, ""]
        last_scene = None
        for n, (k, name, s, e, line) in enumerate(rows, 1):
            if k != last_scene:
                out.append("--- ฉาก %d · %s ---" % (k, SCENE_TITLES.get(name, name)))
                last_scene = k
            ref = len(vv.pcm(line)) / vv.SR
            out.append("[%s – %s]  v%d_%02d   ใช้เวลาราว %.0f วินาที" % (mmss(s), mmss(e), video, n, ref))
            out.append("    " + written(line))
            out.append("")
    path = os.path.join(SCRIPT_DIR, "บทพากย์วิดีโอ_JamSpeaker.txt")
    with open(path, "w", encoding="utf-8-sig", newline="\r\n") as f:
        f.write("\n".join(out))
    print("wrote", path)


def build(video):
    name = "JamSpeaker_video1_principles" if video == 1 else "JamSpeaker_video2_results"
    label = "JamSpeaker · วิดีโอ 1/2 หลักการทำงาน" if video == 1 else "JamSpeaker · วิดีโอ 2/2 ผลการทำงาน"
    scenes, _, total = vv.plan(video)
    silent = os.path.join(vv.CACHE, name + "_silent.mp4")
    mv.render(scenes, silent, label)          # also fills mv.CUES
    cues = list(mv.CUES)
    print("  %d sound cues" % len(cues), flush=True)

    mL, mR = music(total, video)
    fx = effects(total, cues)
    os.makedirs(STEMS, exist_ok=True)
    write_wav(os.path.join(STEMS, name + "_music.wav"), [mL, mR])
    write_wav(os.path.join(STEMS, name + "_sfx.wav"), [fx])
    mix = os.path.join(vv.CACHE, name + "_mix.wav")
    write_wav(mix, [mL + fx, mR + fx])

    final = os.path.join(MEDIA, name + "_music_sfx.mp4")
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", silent, "-i", mix,
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", final],
                   check=True)
    print("wrote %s  %.1f MB" % (final, os.path.getsize(final) / 1e6), flush=True)


def main():
    which = [int(a) for a in sys.argv[1:] if a in ("1", "2")] or [1, 2]
    write_script()
    for v in which:
        build(v)


if __name__ == "__main__":
    main()
