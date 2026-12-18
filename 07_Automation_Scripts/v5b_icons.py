# -*- coding: utf-8 -*-
"""Line icons for the goal and process slides (14 Dec: pictures instead of
paragraphs).  Drawn with matplotlib so they match the deck colours and need no
icon font.

    python v5b_icons.py
"""
import os

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Circle, Rectangle, Arc, Ellipse, Polygon

HERE = os.path.dirname(os.path.abspath(__file__))
INK, PRI, TEAL, WARM, RED, LINE = "#17304D", "#2F6FB3", "#2E9E8F", "#D98E3A", "#C8553D", "#D7E0EC"
LW = 3.2


def canvas():
    fig, ax = plt.subplots(figsize=(2, 2), dpi=200)
    ax.set_xlim(0, 100); ax.set_ylim(0, 100); ax.set_aspect("equal"); ax.axis("off")
    fig.patch.set_alpha(0)
    fig.subplots_adjust(0, 0, 1, 1)
    return fig, ax


def save(fig, name):
    fig.savefig(os.path.join(HERE, name), transparent=True)
    plt.close(fig)
    print(name)


def rbox(ax, x, y, w, h, r=6, ec=INK, fc="none", lw=LW):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=%g" % r,
                                fc=fc, ec=ec, lw=lw))


def waves(ax, x, y, color, n=3, step=9, flip=False):
    for i in range(n):
        r = 10 + i * step
        a = (135, 225) if flip else (-45, 45)
        ax.add_patch(Arc((x, y), r, r * 1.2, theta1=a[0], theta2=a[1], color=color, lw=LW))


# ------------------------------------------------------------------ pieces
def speaker(ax, x, y, w=34, h=50, color=INK):
    rbox(ax, x, y, w, h, ec=color, fc="white")
    ax.add_patch(Circle((x + w / 2, y + h * 0.36), w * 0.30, fc="none", ec=color, lw=LW))
    ax.add_patch(Circle((x + w / 2, y + h * 0.36), w * 0.08, fc=color, ec="none"))
    ax.add_patch(Circle((x + w / 2, y + h * 0.78), w * 0.12, fc="none", ec=color, lw=LW))


def phone(ax, x, y, w=24, h=44, color=INK):
    rbox(ax, x, y, w, h, r=5, ec=color, fc="white")
    ax.plot([x + w * 0.38, x + w * 0.62], [y + h - 5, y + h - 5], color=color, lw=LW,
            solid_capstyle="round")


def sliders(ax, n, color, x0=14, x1=86, y0=18, y1=82, vals=None):
    xs = np.linspace(x0, x1, n)
    vals = vals or [0.5 + 0.32 * np.sin(i * 1.3 + 0.4) for i in range(n)]
    for x, v in zip(xs, vals):
        ax.plot([x, x], [y0, y1], color=LINE, lw=LW + 1, solid_capstyle="round")
        yy = y0 + (y1 - y0) * v
        ax.plot([x, x], [y0, yy], color=color, lw=LW + 1, solid_capstyle="round")
        ax.add_patch(FancyBboxPatch((x - 5.5, yy - 3.2), 11, 6.4,
                                    boxstyle="round,pad=0,rounding_size=2.5",
                                    fc="white", ec=INK, lw=LW - 0.6))


def mic(ax, x, y, color=INK):
    rbox(ax, x - 10, y, 20, 34, r=10, ec=color, fc="white")
    ax.add_patch(Arc((x, y + 10), 32, 32, theta1=200, theta2=340, color=color, lw=LW))
    ax.plot([x, x], [y - 6, y - 16], color=color, lw=LW)
    ax.plot([x - 9, x + 9], [y - 16, y - 16], color=color, lw=LW, solid_capstyle="round")


def neck(ax, x, y, w, h, frets=8, lit=6):
    rbox(ax, x, y, w, h, r=4, ec=INK, fc="#F3F1EC")
    cols = ["#E0B23A", "#B8DA3A", "#5BD64A", "#3AD6A0", "#3AC4E0", "#3A8AE0", "#3A55E0", "#7A4AE0"]
    for i in range(frets):
        cx = x + (i + 0.5) * w / frets
        for s in range(3):
            cy = y + (s + 0.5) * h / 3
            on = i < lit
            ax.add_patch(Circle((cx, cy), min(w / frets, h / 3) * 0.26,
                                fc=cols[i % 8] if on else "#E3E0D8", ec="none"))


def gamepad(ax):
    ax.add_patch(FancyBboxPatch((12, 30), 76, 40, boxstyle="round,pad=0,rounding_size=18",
                                fc="white", ec=INK, lw=LW))
    ax.plot([26, 38], [50, 50], color=INK, lw=LW + 1, solid_capstyle="round")
    ax.plot([32, 32], [44, 56], color=INK, lw=LW + 1, solid_capstyle="round")
    for cx, cy, c in ((66, 56, PRI), (74, 48, TEAL), (66, 40, WARM), (58, 48, RED)):
        ax.add_patch(Circle((cx, cy), 3.6, fc=c, ec="none"))


def touchscreen(ax):
    rbox(ax, 8, 26, 84, 54, r=6, fc="white")
    ax.add_patch(Rectangle((14, 32), 72, 42, fc="#1D3350", ec="none"))
    for i, c in enumerate((PRI, TEAL, WARM, PRI)):
        ax.add_patch(Rectangle((16 + i * 17.5, 34), 15.5, 7, fc=c if i == 3 else "#2B4A70", ec="none"))
    for i, v in enumerate((0.5, 0.8, 0.35, 0.65, 0.45)):
        ax.add_patch(Rectangle((22 + i * 12, 46), 5, 22 * v, fc=PRI, ec="none"))
    # a tap on the last tab
    ax.add_patch(Circle((79, 37), 7, fc="none", ec=TEAL, lw=LW))
    ax.add_patch(Circle((79, 37), 2.6, fc=TEAL, ec="none"))


# ------------------------------------------------------------------ icons
def ic_speaker_bt():
    fig, ax = canvas()
    phone(ax, 8, 28, color=PRI)
    waves(ax, 34, 50, PRI, n=2)
    speaker(ax, 54, 22)
    save(fig, "v5b_icon_receive.png")


def ic_sound():
    fig, ax = canvas()
    sliders(ax, 7, TEAL, vals=[0.75, 0.6, 0.4, 0.3, 0.45, 0.65, 0.8])
    save(fig, "v5b_icon_sound.png")


def ic_lights():
    fig, ax = canvas()
    speaker(ax, 4, 34, w=28, h=50)
    waves(ax, 34, 59, WARM, n=2, step=8)
    neck(ax, 46, 34, 50, 50, frets=5, lit=4)
    save(fig, "v5b_icon_lights.png")


def ic_hid():
    fig, ax = canvas()
    gamepad(ax)
    waves(ax, 88, 76, PRI, n=2, step=7)
    save(fig, "v5b_icon_hid.png")


def ic_a2dp():
    ic = "v5b_icon_a2dp.png"
    fig, ax = canvas()
    phone(ax, 10, 28, color=PRI)
    ax.annotate("", xy=(54, 50), xytext=(38, 50),
                arrowprops=dict(arrowstyle="-|>", color=PRI, lw=LW, mutation_scale=22))
    speaker(ax, 58, 22)
    save(fig, ic)


def ic_eq3():
    fig, ax = canvas()
    sliders(ax, 3, PRI, x0=24, x1=76, vals=[0.7, 0.35, 0.6])
    save(fig, "v5b_icon_eq3.png")


def ic_karaoke():
    fig, ax = canvas()
    mic(ax, 50, 42)
    ax.plot([20, 80], [20, 84], color=RED, lw=LW + 1.6, solid_capstyle="round")
    save(fig, "v5b_icon_karaoke.png")


def ic_eq7():
    fig, ax = canvas()
    sliders(ax, 7, PRI)
    save(fig, "v5b_icon_eq7.png")


def ic_touch_guitar():
    fig, ax = canvas()
    touchscreen(ax)
    save(fig, "v5b_icon_touch.png")


if __name__ == "__main__":
    for f in (ic_speaker_bt, ic_sound, ic_lights, ic_hid, ic_a2dp, ic_eq3, ic_karaoke,
              ic_eq7, ic_touch_guitar):
        f()
