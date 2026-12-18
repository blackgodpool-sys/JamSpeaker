# -*- coding: utf-8 -*-
"""Two drawn figures for the deck and report: the vocal-cut processing flow,
and the concept for driving the guitar's LEDs from the music.

The flow follows sep_stft.c step by step, with the one formula that matters
written on the box that does it.  The LED figure draws the three sound-react
patterns exactly as the Lite Jam guitar's own firmware renders them
(led_effects_soundreact.c, RGB24: 6 strings x 25 frets = 150 LEDs on the neck,
4 more in the logo).  The speaker only sends one level, 0-100; the guitar draws.

    python diagrams.py
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.font_manager as _fm
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

HERE = os.path.dirname(os.path.abspath(__file__))
REPORT_FIGS = os.path.join(HERE, os.pardir, "02_Schematics_Images")
_FONTS = os.path.join(HERE, os.pardir, "01_Presentation", "Fonts")
for _w in (400, 700):
    _fm.fontManager.addfont(os.path.join(_FONTS, "IBMPlexSansThai-%d.ttf" % _w))
matplotlib.rcParams["font.family"] = "IBM Plex Sans Thai"
TH = "IBM Plex Sans Thai"

INK, BODY, MUTED, LINE = "#17304D", "#38506B", "#7E91A8", "#D7E0EC"
PRI, PRI_S, TEAL, TEAL_S = "#2F6FB3", "#DEEAF7", "#2E9E8F", "#D9EFEB"
WARM, WARM_S, WHITE = "#D98E3A", "#FAEEDD", "#FFFFFF"


def save(fig, name):
    path = os.path.join(HERE, name)
    fig.savefig(path, transparent=True, bbox_inches="tight", pad_inches=0.05)
    if os.path.isdir(REPORT_FIGS):
        fig.savefig(os.path.join(REPORT_FIGS, name), transparent=True,
                    bbox_inches="tight", pad_inches=0.05)
    plt.close(fig)
    print(name)


# ------------------------------------------------------------ vocal-cut flow
def vocal_flow():
    fig, ax = plt.subplots(figsize=(11.0, 3.0), dpi=200)
    fig.patch.set_alpha(0)
    ax.set_xlim(0, 110)
    ax.set_ylim(0, 30)
    ax.axis("off")

    steps = [
        ("รับเสียง L และ R", "สเตอริโอ 16 บิต", None, LINE, WHITE),
        ("ตัดเป็นหน้าต่าง", "1024 จุด root-Hann", "เลื่อนทุก 11.6 ms", LINE, WHITE),
        ("แปลงด้วย FFT", "ได้ 513 ย่าน", "ต่อช่อง ต่อหน้าต่าง", LINE, WHITE),
        ("ตรวจทีละย่าน", "1. L, R เหมือนกันไหม", "2. กลางดังกว่าข้างไหม", PRI, PRI_S),
        ("ลบ Phantom Center", "L' = L − w·M", "R' = R − w·M", PRI, PRI_S),
        ("แปลงกลับ IFFT", "ต่อด้วย overlap-add", "ได้ L' และ R'", LINE, WHITE),
    ]
    w, h, gap, y = 15.6, 15.0, 3.0, 12.0
    x0 = (110 - (6 * w + 5 * gap)) / 2
    for i, (title, l1, l2, edge, fill) in enumerate(steps):
        x = x0 + i * (w + gap)
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=1.4",
                                    fc=fill, ec=edge, lw=1.3))
        ax.text(x + w / 2, y + h - 3.4, title, ha="center", va="center",
                fontname=TH, fontsize=11.5, fontweight="bold", color=INK)
        ax.text(x + w / 2, y + h - 7.6, l1, ha="center", va="center",
                fontname=TH, fontsize=8.4, color=BODY)
        if l2:
            ax.text(x + w / 2, y + h - 11.0, l2, ha="center", va="center",
                    fontname=TH, fontsize=8.4, color=BODY)
        if i < len(steps) - 1:
            ax.add_patch(FancyArrowPatch((x + w + 0.3, y + h / 2), (x + w + gap - 0.3, y + h / 2),
                                         arrowstyle="-|>", mutation_scale=11, color=MUTED, lw=1.2))

    # what M and w are, under the two boxes that use them
    x4 = x0 + 3 * (w + gap)
    ax.add_patch(FancyBboxPatch((x4, 1.0), 3 * w + 2 * gap, 8.6,
                                boxstyle="round,pad=0,rounding_size=1.2",
                                fc="#F3F7FC", ec="none"))
    ax.text(x4 + 1.4, 7.0, "M = (L + R) / 2  คือส่วนที่เหมือนกันสองฝั่ง (Phantom Center)",
            ha="left", va="center", fontname=TH, fontsize=9.2, color=INK)
    ax.text(x4 + 1.4, 3.4, "w = 0 ถึง 1 จากผลตรวจสองข้อ · พื้น 20 % · ยกกำลัง 4 · เฉพาะ 250–5000 Hz",
            ha="left", va="center", fontname=TH, fontsize=8.6, color=BODY)
    save(fig, "v5b_vocal_flow.png")


# ------------------------------------------------------------ LED concept
STRINGS, FRETS = 6, 25


def neck(ax, lit, title, rule, note):
    """lit(s, f) -> colour or None, for string s (0 = low E) and fret f."""
    ax.set_xlim(-0.8, FRETS - 0.2)
    ax.set_ylim(-0.9, STRINGS - 0.1)
    ax.axis("off")
    ax.add_patch(FancyBboxPatch((-0.6, -0.6), FRETS - 0.2, STRINGS + 0.2,
                                boxstyle="round,pad=0,rounding_size=0.5",
                                fc="#F3F1EC", ec=LINE, lw=1.0, zorder=0))
    for s in range(STRINGS):
        ax.plot([-0.6, FRETS - 0.8], [s, s], color="#C9C4B8", lw=0.6 + 0.25 * (STRINGS - s),
                zorder=1)
    for f in range(FRETS):
        for s in range(STRINGS):
            c = lit(s, f)
            ax.scatter(f, s, s=34, color=c if c else "#E3E0D8",
                       edgecolor="none", zorder=2)
    ax.text(-0.8, STRINGS + 0.55, title, ha="left", va="bottom",
            fontname=TH, fontsize=11.5, fontweight="bold", color=INK)
    ax.text(FRETS - 0.2, STRINGS + 0.55, rule, ha="right", va="bottom",
            fontname=TH, fontsize=9.2, color=BODY)
    ax.text(-0.8, -1.1, note, ha="left", va="top", fontname=TH, fontsize=8.6, color=MUTED)


def level_colour(f, n):
    """Green up to 60 % of the bar, amber to 85 %, warm red after: a VU scale."""
    frac = f / max(n, 1)
    return TEAL if frac < 0.6 else (WARM if frac < 0.85 else "#C8553D")


def fret_rainbow(f):
    """The guitar's colour for fret f: a rainbow over two thirds of the hue
    circle, as led_utility_make_rainbow_gradient_rang(..., 0.66) builds it."""
    import colorsys
    r, g, b = colorsys.hsv_to_rgb(0.66 * f / (FRETS - 1), 0.85, 0.92)
    return (r, g, b)


def led_patterns():
    fig, axes = plt.subplots(3, 1, figsize=(8.8, 6.2), dpi=200)
    fig.patch.set_alpha(0)
    lv = 0.65                                   # the example level, 65 of 100

    cur = FRETS - 1 - int(lv * (FRETS - 1) + 0.5)          # task_soundreact_sweep
    peak = cur - 3
    neck(axes[0], lambda s, f: fret_rainbow(f) if f >= cur or f in (peak, peak + 1) else None,
         "BAR · แถบไล่ตามเฟร็ต",
         "ระดับ → ความยาวแถบ · จุดยอดค้าง 1 วินาทีแล้วค่อยลง",
         "แถบยืดจากเฟร็ตสุดท้ายเข้าหาเฟร็ตแรก ยิ่งเพลงตีหนักยิ่งยาว")

    lo = 8 - int(lv * 8 + 0.5)                              # task_soundreact_starburst_waves
    hi = 10 + int(lv * 14 + 0.5)
    neck(axes[1], lambda s, f: fret_rainbow(f) if lo <= f <= 8 or 10 <= f <= hi else None,
         "CENTRE · ออกจากกลางคอ",
         "แถบสองข้างเริ่มที่เฟร็ต 8 และ 10 แล้วยืดออกไปสองทาง",
         "ข้างหนึ่งยาวได้ 8 เฟร็ต อีกข้าง 14 เฟร็ต ตามระดับเดียวกัน")

    blocks = [(24, 6), (15, 4), (8, 3)]                     # task_soundreact_waterfall
    neck(axes[2], lambda s, f: fret_rainbow(f) if any(p - h < f <= p for p, h in blocks) else None,
         "FALL · น้ำตก",
         "ค่าที่ส่งไปสร้างก้อนไฟสูง 2–8 เฟร็ตตามระดับ แล้วไหลไปตามคอ",
         "ก้อนใหญ่คือจังหวะที่ดัง ก้อนเล็กคือช่วงเบา เว้นระยะกันชนกันอย่างน้อย 2 เฟร็ต")

    fig.text(axes[2].get_position().x0, 0.035,
             "วาดตามโค้ดในเฟิร์มแวร์กีตาร์ Lite Jam RGB 24 ที่ระดับ 65 · คอกีตาร์ 6 สาย × 25 เฟร็ต = 150 ดวง "
             "และโลโก้อีก 4 ดวง · ลำโพงส่งแค่ระดับ 0–100 กีตาร์วาดรูปแบบเอง",
             ha="left", va="top", fontname=TH, fontsize=9, color=MUTED)
    fig.subplots_adjust(hspace=0.75)
    save(fig, "v5b_led_patterns.png")


if __name__ == "__main__":
    vocal_flow()
    led_patterns()
