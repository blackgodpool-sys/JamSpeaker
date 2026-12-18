# -*- coding: utf-8 -*-
"""The finished video: the intern's own voice-over, with the music and effects.

    .venv_video\\Scripts\\python.exe make_videos_final.py 1 <folder or files...>

Takes one recording per line of the script, in script order (v1_01 ... ), and:
  * cleans each take: rumble filtered out, silence trimmed off both ends,
    levelled so every line sits at the same loudness (speech RMS -20 dBFS,
    peaks below -1 dBFS);
  * lengthens any scene whose take is longer than the room the script gave it,
    so the pictures wait for the voice instead of the voice being cut;
  * re-renders the pictures to those lengths, so the sound cues still land on
    what they belong to;
  * lowers the music by about 9 dB while someone is talking, then mixes voice,
    music and effects and writes H.264/AAC.

Output: 01_Presentation/Media/<name>.mp4  (the AI-voice version stays as *_AIvoice.mp4)
"""
import os
import subprocess
import sys

import numpy as np
from scipy.signal import butter, sosfilt

import make_videos as mv
import make_videos_voice as vv
import make_videos_audio as va

SR = va.SR
FFMPEG = vv.FFMPEG
LEAD, TAIL = 0.7, 1.0


def load(path):
    raw = subprocess.run([FFMPEG, "-v", "error", "-i", path, "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0


def clean(x):
    """High-pass, trim the silence at both ends, level to a common loudness."""
    x = sosfilt(butter(2, 80, "high", fs=SR, output="sos"), x).astype(np.float32)
    hop = int(0.02 * SR)
    frames = len(x) // hop
    rms = np.sqrt(np.mean(x[:frames * hop].reshape(frames, hop) ** 2, axis=1) + 1e-12)
    rdb = 20 * np.log10(rms)
    floor = np.percentile(rdb, 10)
    thr = max(floor + 12, np.max(rdb) - 40)
    active = np.where(rdb > thr)[0]
    if len(active) == 0:
        return x, {"trim": (0, len(x) / SR), "gain_db": 0.0}
    a = max(0, active[0] * hop - int(0.12 * SR))
    b = min(len(x), (active[-1] + 1) * hop + int(0.25 * SR))
    y = x[a:b]
    speech = rms[active[0]:active[-1] + 1]
    speech = speech[20 * np.log10(speech) > thr]
    s_rms = float(np.sqrt(np.mean(speech ** 2)))
    gain = min(va.db(-20) / s_rms, va.db(-1) / (float(np.max(np.abs(y))) + 1e-9))
    y = y * gain
    # fade the cut edges so they do not click
    f = int(0.01 * SR)
    y[:f] *= np.linspace(0, 1, f)
    y[-f:] *= np.linspace(1, 0, f)
    return y.astype(np.float32), {"trim": (a / SR, b / SR), "gain_db": 20 * np.log10(gain)}


def expected_lines(video):
    """How many takes a video needs: one per scene, one per step of the screen demo."""
    lines = vv.N1 if video == 1 else vv.N2
    return sum(len(vv.DEMO_LINES) if l is None else 1 for l in lines)


def plan(video, takes):
    """Scenes lengthened where a take needs it; [(start, take)] for the voice.
    A missing take (None) leaves its scene at the length it had and silent."""
    base, _, _ = vv.plan(video)           # lengths that suited the AI voice
    lines = vv.N1 if video == 1 else vv.N2
    scenes, voice, g, i = [], [], 0.0, 0
    for (dur, fn), line in zip(base, lines):
        if line is None:
            # the screen demo: each step plays, then holds until its line ends
            steps = takes[i:i + len(vv.DEMO_LINES)]
            i += len(vv.DEMO_LINES)
            sized = [t if t is not None else np.zeros(int(2 * SR), np.float32) for t in steps]
            warp, starts, total = vv.demo_warp(vv.DEMO_LINES, sized)

            def demo(t, _w=warp):
                return mv.v2_demo(_w(t))
            demo.__name__ = "v2_demo"
            new = total + 0.5
            if abs(new - dur) > 0.05:
                print("  scene %-12s %5.1f -> %5.1f s to fit the takes" % ("v2_demo", dur, new))
            for s, t in zip(starts, steps):
                if t is not None:
                    voice.append((g + s + 0.3, t))
            scenes.append((new, demo))
            g += new
            continue
        take = takes[i]
        i += 1
        if take is not None:
            need = LEAD + len(take) / SR + TAIL
            if need > dur:
                print("  scene %-12s %5.1f -> %5.1f s to fit the take" % (fn.__name__, dur, need))
                dur = need
            voice.append((g + LEAD, take))
        else:
            print("  scene %-12s no take yet: music only" % fn.__name__)
        scenes.append((dur, fn))
        g += dur
    return scenes, voice, g


def duck_gain(voice_buf):
    """Music gain: 1 when nobody talks, about -9 dB while someone does."""
    env = np.abs(voice_buf)
    hop = int(0.01 * SR)
    n = len(env) // hop
    e = env[:n * hop].reshape(n, hop).max(axis=1)
    talk = (e > va.db(-40)).astype(np.float32)
    # hold through the gaps between words, then smooth both edges
    hold = int(0.35 / 0.01)
    talk = np.convolve(talk, np.ones(hold), "same") > 0
    g = np.where(talk, va.db(-9), 1.0).astype(np.float32)
    sm = int(0.25 / 0.01)
    g = np.convolve(g, np.ones(sm) / sm, "same")
    g = np.repeat(g, hop)
    out = np.ones(len(voice_buf), np.float32)
    out[:len(g)] = g[:len(out)]
    return out


def build(video, paths):
    name = "JamSpeaker_video1_principles" if video == 1 else "JamSpeaker_video2_results"
    label = "JamSpeaker · วิดีโอ 1/2 หลักการทำงาน" if video == 1 else "JamSpeaker · วิดีโอ 2/2 ผลการทำงาน"
    need = expected_lines(video)
    if len(paths) != need:
        raise SystemExit("video %d has %d lines; got %d recordings" % (video, need, len(paths)))
    takes = []
    for k, p in enumerate(paths, 1):
        if p is None:
            takes.append(None)
            print("  v%d_%02d  (missing)" % (video, k))
            continue
        t, info = clean(load(p))
        takes.append(t)
        print("  v%d_%02d  %-34s trimmed %.2f..%.2f s -> %.1f s, gain %+.1f dB"
              % (video, k, os.path.basename(p)[:34], info["trim"][0], info["trim"][1],
                 len(t) / SR, info["gain_db"]))
    scenes, voice, total = plan(video, takes)
    print("  total %.1f s" % total)

    silent = os.path.join(vv.CACHE, name + "_own_silent.mp4")
    mv.render(scenes, silent, label)
    cues = list(mv.CUES)

    n = int(total * SR)
    vbuf = np.zeros(n + SR, np.float32)
    for start, t in voice:
        va.add(vbuf, start, t)
    vbuf = vbuf[:n]
    mL, mR = va.music(total, video)
    fx = va.effects(total, cues)
    duck = duck_gain(vbuf)[:n]
    L = vbuf + mL * duck + fx * (0.5 + 0.5 * duck)
    R = vbuf + mR * duck + fx * (0.5 + 0.5 * duck)
    peak = max(float(np.max(np.abs(L))), float(np.max(np.abs(R))))
    if peak > va.db(-1):
        L, R = L * (va.db(-1) / peak), R * (va.db(-1) / peak)
    os.makedirs(va.STEMS, exist_ok=True)
    va.write_wav(os.path.join(va.STEMS, name + "_voice.wav"), [vbuf])
    mix = os.path.join(vv.CACHE, name + "_own_mix.wav")
    va.write_wav(mix, [L, R])

    final = os.path.join(mv.OUT_DIR, name + ".mp4")
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", silent, "-i", mix,
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", final],
                   check=True)
    print("wrote %s  %.1f MB  %.1f s" % (final, os.path.getsize(final) / 1e6, total), flush=True)


def main():
    video = int(sys.argv[1])
    paths = sys.argv[2:]
    if len(paths) == 1 and os.path.isdir(paths[0]):
        # a folder of v<video>_<nn>.<ext>; a number with no file is a line not recorded yet
        d = paths[0]
        have = {os.path.splitext(f)[0].lower(): os.path.join(d, f) for f in os.listdir(d)
                if f.lower().endswith((".wav", ".m4a", ".mp3"))}
        paths = [have.get("v%d_%02d" % (video, k)) for k in range(1, expected_lines(video) + 1)]
    build(video, paths)


if __name__ == "__main__":
    main()
