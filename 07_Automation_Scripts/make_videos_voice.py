# -*- coding: utf-8 -*-
"""The two JamSpeaker videos with a Thai voice-over.

    .venv_video\\Scripts\\python.exe make_videos_voice.py        both
    .venv_video\\Scripts\\python.exe make_videos_voice.py 2      only the second

Builds on make_videos.py (the pictures).  For every scene there is a line of
narration; it is spoken by Microsoft's Thai neural voice through edge-tts (the
text goes to Microsoft's speech service), cached in video_audio/, and each
scene is lengthened if its narration needs more time than the pictures did.
The screen demo has one line per step; a step whose line runs long holds on its
last frame until the line ends, rather than the demo being cut short.

The silent picture track is rendered first, then ffmpeg (from imageio-ffmpeg)
lays the voice under it and re-encodes to H.264 + AAC, which PowerPoint plays.

Needs the venv: edge-tts and imageio-ffmpeg are not in the ESP-IDF Python.
"""
import asyncio
import hashlib
import os
import subprocess
import sys

import numpy as np
import edge_tts
import imageio_ffmpeg

import make_videos as mv

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "video_audio")
VOICE = "th-TH-NiwatNeural"      # Premwadee refuses some Thai lines outright (1 Dec 2026)
RATE = "+0%"
SR = 48000
LEAD = 0.7          # s of picture before the voice starts in a scene
TAIL = 1.2          # s after it ends
FFMPEG = imageio_ffmpeg.get_ffmpeg_exe()

# Narration.  English names are spelt the way they should be said.
N1 = [
    "สวัสดีครับ วิดีโอนี้จะอธิบายหลักการทำงานของ แจมสปีกเกอร์ ลำโพงบลูทูธที่พัฒนาบนชิป อีเอสพีสามสอง "
    "สำหรับระบบไลท์แจม",
    "แจมสปีกเกอร์ทำได้สี่อย่าง หนึ่ง รับเพลงจากมือถือผ่านบลูทูธ สอง ปรับแต่งเสียงด้วยอีคิวเจ็ดช่วง "
    "สาม โหมดคาราโอเกะที่ลดเสียงร้องได้ และสี่ ควบคุมทุกอย่างผ่านจอสัมผัสที่ตัวเครื่อง",
    "ภาพรวมของระบบ เริ่มจากมือถือส่งเพลงมาทางบลูทูธ บอร์ดอีเอสพีสามสองรับเพลง ปรับเสียง และตัดเสียงร้อง "
    "ทั้งหมดในชิปตัวเดียว จากนั้นส่งต่อไปชิปขยายเสียง ออกลำโพงซ้ายและขวา ผู้ใช้สั่งงานผ่านจอสัมผัส "
    "และบอร์ดยังส่งคำสั่งให้ไฟบนคอกีตาร์ไลท์แจมกระพริบตามเพลงด้วย",
    "มาดูเส้นทางของเสียงทีละขั้น มือถือบีบอัดเพลงแล้วส่งมา บอร์ดคลายการบีบอัดกลับเป็นเสียงดิจิทัล "
    "แล้วพักเสียงไว้ล่วงหน้าหนึ่งร้อยห้าสิบมิลลิวินาที เพื่อไม่ให้เพลงขาดเวลาคลื่นสะดุด "
    "จากนั้นผ่านอีคิว ผ่านโหมดคาราโอเกะ ปรับระดับเสียง แล้วส่งไปชิปขยายเสียงออกลำโพง "
    "ส่วนทางกลับ เมื่อแตะจอ บอร์ดจะส่งคำสั่งเล่น หยุด หรือข้ามเพลงกลับไปที่มือถือ "
    "และมือถือก็ส่งชื่อเพลงกับเวลามาแสดงบนจอ",
    "อีคิวเปรียบเหมือนปุ่มปรับเสียงทุ้มแหลม แต่แบ่งละเอียดเป็นเจ็ดช่วง ตั้งแต่ทุ้มลึกหนึ่งร้อยเฮิรตซ์ "
    "ถึงแหลมหกพันสี่ร้อยเฮิรตซ์ ดันแท่งขึ้น ช่วงนั้นก็ดังขึ้น ดึงลงก็เบาลง ได้ช่วงละสิบสองเดซิเบล "
    "ส่วนพรีเซ็ตคือชุดค่าที่ตั้งไว้ให้แล้ว เช่น ร็อก เน้นทุ้มกับแหลม หรือโวคอล เน้นช่วงเสียงคน "
    "และอีคิวนี้ไม่ทำให้เสียงช้าลงเลย",
    "หลักการตัดเสียงร้อง อาศัยการที่นักร้องมักถูกวางไว้ตรงกลาง เสียงร้องจึงออกจากลำโพงซ้ายและขวาเท่ากัน "
    "ขณะที่เครื่องดนตรีมักถูกวางเยื้องไปข้างใดข้างหนึ่ง ถ้าเราหาส่วนที่ซ้ายกับขวาเหมือนกันได้ ก็จะเจอเสียงร้อง "
    "แล้วลดส่วนนั้นลง แต่เบสกับกลองก็อยู่ตรงกลางเหมือนกัน จึงทำเฉพาะช่วงเสียงร้อง "
    "สองร้อยห้าสิบ ถึงห้าพันเฮิรตซ์",
    "ในทางปฏิบัติ บอร์ดตัดเพลงเป็นช่วงสั้นๆ ทุกสิบเอ็ดจุดหกมิลลิวินาที แล้วแยกแต่ละช่วงออกเป็น "
    "ห้าร้อยสิบสามระดับเสียง เหมือนแยกแสงขาวออกเป็นสีรุ้ง ระดับเสียงไหนที่ซ้ายกับขวาเหมือนกัน "
    "น่าจะเป็นเสียงร้อง ก็ลดลงเหลือยี่สิบเปอร์เซ็นต์ ส่วนที่ต่างกันเป็นดนตรี ก็ปล่อยไว้ "
    "แล้วรวมกลับเป็นเพลง โดยเสียงช้าลงแค่สิบเอ็ดจุดหกมิลลิวินาที",
    "การควบคุมทั้งหมดอยู่บนจอสัมผัสขนาดสองจุดแปดนิ้ว แตะเพื่อเล่น หยุด ข้ามเพลง และปรับเสียง "
    "ลากแท่งอีคิว และเลือกโหมดคาราโอเกะได้ ชื่อเพลงและเวลาส่งมาจากมือถือ "
    "และค่าที่ปรับไว้จะถูกจำไว้ ปิดเครื่องแล้วก็ไม่หาย",
    "ข้อจำกัดสำคัญของอีเอสพีสามสองคือหน่วยความจำ เปรียบเหมือนพื้นที่บนโต๊ะทำงาน ซึ่งว่างอยู่ไม่ถึงเจ็ดสิบกิโลไบต์ "
    "พอต่อมือถือ บลูทูธต้องใช้พื้นที่เพิ่มอีกราวสี่สิบสามกิโลไบต์ ก่อนแก้ เหลือพื้นที่แค่สามกิโลไบต์ "
    "บลูทูธจึงทำงานไม่ครบ กดเล่นหยุดบนจอแล้วมือถือไม่ตอบ เราแก้โดยลดพื้นที่พักเสียงและพื้นที่วาดจอลง "
    "จนเหลือยี่สิบห้าจุดแปดกิโลไบต์ ทุกอย่างจึงทำงานได้ครบ",
    "ส่วนที่เชื่อมกับระบบไลท์แจม ลำโพงจะวัดความดังของเพลงในแต่ละช่วงเสียง แล้วส่งคำสั่งผ่านบีแอลอี "
    "ให้ไฟแอลอีดีหนึ่งร้อยห้าสิบสี่ดวงบนคอกีตาร์เต้นตามเพลง โดยไม่ต้องถอดโน้ตหรือคอร์ด "
    "กีตาร์เป็นฝ่ายรับคำสั่งไฟอย่างเดียว ส่วนเสียงเพลงยังมาจากมือถือเหมือนเดิม",
    "ในวิดีโอถัดไป จะเป็นผลการทำงานที่วัดได้จริงครับ",
]

N2 = [
    "วิดีโอนี้เป็นผลการทำงานปัจจุบันของแจมสปีกเกอร์ ตัวเลขทุกตัววัดจากบอร์ดจริง "
    "หรือจากแบบจำลองที่ตรวจแล้วว่าตรงกับบอร์ด",
    None,   # the screen demo: DEMO_LINES below
    "ผลของอีคิว เราปล่อยเสียงทดสอบหกสิบเอ็ดความถี่ผ่านบอร์ดจริง แล้ววัดว่าแต่ละความถี่ดังขึ้นหรือเบาลงเท่าไร "
    "จุดสีส้มคือค่าที่บอร์ดวัดได้ ทับเส้นสีน้ำเงินที่ออกแบบไว้ทุกจุด ผ่านทั้งเจ็ดค่าตั้ง "
    "คลาดมากที่สุดเพียงศูนย์จุดศูนย์ศูนย์หนึ่งเดซิเบล",
    "ผลของโหมดคาราโอเกะ เสียงร้องเบาลงห้าจุดเก้าเดซิเบล มากที่สุดในทุกส่วน ขณะที่กีตาร์และคีย์บอร์ด "
    "เบาลงเพียงราวหนึ่งเดซิเบล เบสกับกลองแทบไม่เปลี่ยน การแยกเสียงทำให้เสียงช้าลงแค่สิบเอ็ดจุดหกมิลลิวินาที "
    "และใช้กำลังชิปรวมกับอีคิวสี่สิบสี่จุดสองเปอร์เซ็นต์ ค่าตั้งนี้เลือกให้ดนตรีเสียหายน้อย "
    "แลกกับเสียงร้องที่ลดลงน้อยกว่าเดิม",
    "ระหว่างพัฒนาเจอปัญหาหลายข้อ บอร์ดรีเซ็ตเพราะไฟตกตอนเสียงดัง จากหกครั้งเหลือศูนย์ "
    "เสียงขาดลดจากหนึ่งร้อยเอ็ดครั้ง เหลือแปดครั้งต่อสี่สิบวินาที หน่วยความจำต่ำสุดขณะต่อไอโฟน "
    "จากสามกิโลไบต์ เป็นยี่สิบห้าจุดแปดกิโลไบต์ และการแตะจอที่ลงช่องว่างระหว่างปุ่ม "
    "เจ็ดจากสี่สิบเก้าครั้ง แก้แล้ว แต่ยังไม่ได้นับซ้ำ",
    "สิ่งที่ยังไม่ได้ทำ ได้แก่ วัดเสียงขาดซ้ำด้วยค่าตั้งใหม่ วัดความหน่วงตั้งแต่แตะจอ "
    "เทียบกับเครื่องคาราโอเกะจริงในตลาด ภาพปกเพลง "
    "และแก้ไฟล์แผ่นวงจรให้รองรับจอสัมผัส",
    "ขอบคุณครับ",
]

# one line per step of the screen demo, keyed by the demo's own caption times
DEMO_LINES = [
    (0.0, "ครั้งแรกที่ใช้งาน แตะกากบาทสามจุด เพื่อปรับเทียบจอสัมผัส ทำครั้งเดียวก็พอ"),
    (6.0, "ตอนนี้ยังไม่มีมือถือต่ออยู่"),
    (9.0, "พอต่อไอโฟน ชื่อเพลง ศิลปิน และเวลา ก็ขึ้นบนจอ รองรับภาษาไทยด้วย"),
    (15.0, "กดหยุดบนจอ ไอโฟนก็หยุดเพลงจริง กดอีกครั้งก็เล่นต่อ"),
    (22.0, "กดข้ามเพลง ชื่อเพลงบนจอก็เปลี่ยนตาม"),
    (28.0, "ลากแถบเสียงบนจอ ไอโฟนก็ได้ค่าใหม่"),
    (33.0, "และถ้ากดปุ่มเสียงข้างไอโฟน ตัวเลขบนจอก็เปลี่ยนตามเหมือนกัน"),
    (36.5, "ในแท็บอีคิว ลากแท่งขึ้นลงเพื่อปรับทีละเดซิเบล จุดสีส้มหมายถึงยังไม่ได้บันทึก"),
    (43.5, "ไม่แตะจอสามวินาที ค่าจะถูกบันทึกเอง จุดสีส้มก็หายไป"),
    (47.0, "กดลูกศร เพื่อเปลี่ยนพรีเซ็ตได้เจ็ดแบบ"),
    (53.5, "ในแท็บคาราโอเกะ เลือกตัดเสียงร้อง ปรับความแรงได้ และเปลี่ยนโหมดแล้วเสียงไม่ขาด"),
    (66.0, "ตอนนี้ทุกอย่างสั่งจากจอได้แล้ว และถอดปุ่มกดห้าปุ่มเดิมออก"),
]
DEMO_END = 70.0


# ------------------------------------------------------------------ speech

def clip_path(text):
    h = hashlib.sha1(("%s|%s|%s" % (VOICE, RATE, text)).encode("utf-8")).hexdigest()[:16]
    return os.path.join(CACHE, h + ".mp3")


async def _speak_all(texts):
    for t in texts:
        p = clip_path(t)
        if os.path.exists(p):
            continue
        # the service drops a request now and then; it is fine on a retry
        for attempt in range(5):
            try:
                await edge_tts.Communicate(t, VOICE, rate=RATE).save(p + ".part")
                os.replace(p + ".part", p)
                print("  spoke  %s  (%d chars)" % (os.path.basename(p), len(t)), flush=True)
                break
            except Exception as e:      # noqa: BLE001 -- any failure: wait and retry
                print("  retry %d: %s" % (attempt + 1, type(e).__name__), flush=True)
                await asyncio.sleep(3 + attempt * 3)
        else:
            raise SystemExit("speech service kept failing for: " + t[:40])


def speak_all(texts):
    os.makedirs(CACHE, exist_ok=True)
    asyncio.run(_speak_all([t for t in texts if t]))


def pcm(text):
    """The clip as mono float32 at SR."""
    out = subprocess.run([FFMPEG, "-v", "error", "-i", clip_path(text), "-f", "s16le", "-ac", "1",
                          "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(out, dtype=np.int16).astype(np.float32) / 32768.0


# ------------------------------------------------------------------ timing

def demo_warp(lines, clips):
    """New segment lengths for the demo, and a function from video time to demo time:
    each step plays at normal speed, then holds until its line has been said."""
    segs = []
    for i, (t0, _) in enumerate(lines):
        t1 = lines[i + 1][0] if i + 1 < len(lines) else DEMO_END
        g = t1 - t0
        n = max(g, 0.3 + len(clips[i]) / SR + 0.6)
        segs.append((t0, g, n))
    starts, acc = [], 0.0
    for t0, g, n in segs:
        starts.append(acc)
        acc += n

    def warp(t):
        for (t0, g, n), s in zip(segs, starts):
            if t < s + n:
                return t0 + min(t - s, g - 1e-3)
        return DEMO_END
    return warp, starts, acc


def plan(video):
    """(scenes with final durations, [(start s, samples)]) for one video."""
    if video == 1:
        scenes, lines = list(mv.VIDEO1), N1
    else:
        scenes, lines = list(mv.VIDEO2), N2
    assert len(scenes) == len(lines), "one narration line per scene"
    out, voice, g = [], [], 0.0
    for (dur, fn), line in zip(scenes, lines):
        if line is None:                    # the demo
            clips = [pcm(t) for _, t in DEMO_LINES]
            warp, starts, total = demo_warp(DEMO_LINES, clips)

            def demo(t, _w=warp):
                return mv.v2_demo(_w(t))
            demo.__name__ = "v2_demo"
            dur = max(dur, total + 0.5)
            out.append((dur, demo))
            for s, c in zip(starts, clips):
                voice.append((g + s + 0.3, c))
        else:
            c = pcm(line)
            dur = max(dur, LEAD + len(c) / SR + TAIL)
            out.append((dur, fn))
            voice.append((g + LEAD, c))
        g += dur
    return out, voice, g


# ------------------------------------------------------------------ build

def build(video):
    name = "JamSpeaker_video1_principles" if video == 1 else "JamSpeaker_video2_results"
    label = "JamSpeaker · วิดีโอ 1/2 หลักการทำงาน" if video == 1 else "JamSpeaker · วิดีโอ 2/2 ผลการทำงาน"
    scenes, voice, total = plan(video)
    print("video %d: %.0f s with voice" % (video, total), flush=True)

    silent = os.path.join(CACHE, name + "_silent.mp4")
    mv.render(scenes, silent, label)

    track = np.zeros(int(total * SR) + SR, dtype=np.float32)
    for start, c in voice:
        i = int(start * SR)
        track[i:i + len(c)] += c[:max(0, len(track) - i)]
    peak = float(np.max(np.abs(track))) or 1.0
    track = np.clip(track * (0.89 / peak), -1, 1)
    wav = os.path.join(CACHE, name + ".wav")
    import wave
    with wave.open(wav, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((track * 32767).astype(np.int16).tobytes())

    final = os.path.join(mv.OUT_DIR, name + ".mp4")
    subprocess.run([FFMPEG, "-y", "-v", "error", "-i", silent, "-i", wav,
                    "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", final],
                   check=True)
    print("wrote %s  %.1f MB" % (final, os.path.getsize(final) / 1e6), flush=True)


def main():
    which = [int(a) for a in sys.argv[1:] if a in ("1", "2")] or [1, 2]
    texts = [t for t in N1 + N2 if t] + [t for _, t in DEMO_LINES]
    speak_all(texts)
    for v in which:
        build(v)


if __name__ == "__main__":
    main()
