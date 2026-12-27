#!/usr/bin/env python3
"""Renders the device pictures of the app.

    python3 artwork/make_art.py                 all pictures, final quality (a few minutes)
    python3 artwork/make_art.py --draft mouse   a quick look at one of them
    python3 artwork/make_art.py --out FOLDER    save them somewhere else, to compare

Needs g++, numpy, scipy and Pillow. The app itself does not need any of these, it only uses the results.
The shapes are modelled from published measurements. No logos or pictures of Razer are used.
"""
import argparse
import os
import subprocess
import sys
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from scipy.ndimage import gaussian_filter

import logo

HERE = os.path.dirname(os.path.realpath(__file__))
OUT = os.path.join(os.path.dirname(HERE), "open_razer_syn", "art")
KINDS = ["mouse", "keyboard", "keypad", "headset", "microphone", "mousemat", "generic"]
UNIT = 19.05  # millimetres from key to key
FONT = "/usr/share/fonts/truetype/ubuntu/Ubuntu-M.ttf"


def row(y, x, names, widths=None):
    keys = []
    for i, name in enumerate(names):
        w = (widths or {}).get(i, 1)
        keys.append((x, y, w, 1, name))
        x += w
    return keys


def full_keyboard():
    keys = row(0, 0, ["esc"]) + row(0, 2, ["F1", "F2", "F3", "F4"]) + row(0, 6.5, ["F5", "F6", "F7", "F8"])
    keys += row(0, 11, ["F9", "F10", "F11", "F12"]) + row(0, 15.25, ["prt", "scr", "pau"])
    keys += [(18.5 + i, 0, 1, 1, None) for i in range(4)]
    keys += row(1.25, 0, list("`1234567890-=") + ["back"], {13: 2}) + row(1.25, 15.25, ["ins", "hm", "pu"]) + row(1.25, 18.5, ["num", "/", "*", "-"])
    keys += row(2.25, 0, ["tab"] + list("QWERTYUIOP[]\\"), {0: 1.5, 13: 1.5}) + row(2.25, 15.25, ["del", "end", "pd"]) + row(2.25, 18.5, list("789"))
    keys += [(21.5, 2.25, 1, 2, "+")]
    keys += row(3.25, 0, ["caps"] + list("ASDFGHJKL;'") + ["enter"], {0: 1.75, 12: 2.25}) + row(3.25, 18.5, list("456"))
    keys += row(4.25, 0, ["shift"] + list("ZXCVBNM,./") + ["shift"], {0: 2.25, 11: 2.75}) + row(4.25, 16.25, ["^"]) + row(4.25, 18.5, list("123"))
    keys += [(21.5, 4.25, 1, 2, "ent")]
    keys += row(5.25, 0, ["ctrl", "win", "alt", "", "alt", "fn", "mnu", "ctrl"], {0: 1.25, 1: 1.25, 2: 1.25, 3: 6.25, 4: 1.25, 5: 1.25, 6: 1.25, 7: 1.25})
    keys += row(5.25, 15.25, ["<", "v", ">"]) + row(5.25, 18.5, ["0", "."], {0: 2})
    return keys, 22.5, 6.25, 0, True


def small_keypad():
    keys = []
    for r in range(4):
        keys += row(r, 0, [f"{r * 5 + c + 1:02d}" for c in range(5)])
    return keys, 5, 4, 72, False


def write_keys(folder, layout):
    keys, width, height, rest, roller = layout
    scale = 8  # pixels per millimetre, as in others.h
    image = Image.new("L", (int(width * UNIT * scale), int(height * UNIT * scale)))
    draw = ImageDraw.Draw(image)
    with open(f"{folder}/keys.txt", "w") as f:
        print(width * UNIT, height * UNIT, rest, int(roller), file=f)
        for x, y, w, h, name in keys:
            cx, cy = (x + w / 2) * UNIT, (y + h / 2) * UNIT
            if name is None:
                print(cx, -cy, 6.4, 6.4, 1, file=f)
                continue
            print(cx, -cy, w * UNIT / 2 - .45, h * UNIT / 2 - .45, 0, file=f)
            font = ImageFont.truetype(FONT, int((4.9 if len(name) == 1 else 3.7 if len(name) == 2 else 3.1) * scale))
            draw.text((cx * scale, (y * UNIT + 6.6) * scale), name, 255, font, "mm")
    with open(f"{folder}/legends.raw", "wb") as f:
        np.array(image.size, np.int32).tofile(f)
        np.array(image).tofile(f)
    return [f"{folder}/keys.txt", f"{folder}/legends.raw"]


def tone(c, exposure):
    c = np.clip(c * exposure, 0, None)
    c = np.clip(c / (1 + c * .25), 0, 1) ** (1 / 2.2)
    return np.clip(c * c * (3 - 2 * c) * .45 + c * .55 - .012, 0, 1)


def smooth(channel, guide, amount):
    """Removes the last grain without blurring edges."""
    result, weight = np.zeros_like(channel), np.zeros(channel.shape)
    for dy in range(-2, 3):
        for dx in range(-2, 3):
            near = np.roll(guide, (dy, dx), (0, 1))
            w = np.exp(-(dx * dx + dy * dy) / 4 - ((near - guide) / amount) ** 2)
            result += np.roll(channel, (dy, dx), (0, 1)) * w
            weight += w
    return result / weight


def finish(raw, kind, reduce, out):
    with open(raw, "rb") as f:
        width, height = np.fromfile(f, np.int32, 2)
        a = np.fromfile(f, np.float32).reshape(height, width, 6).astype(np.float64)
    alpha = a[..., 5]
    cover = np.maximum(alpha, 1e-3)[..., None]
    body = tone(a[..., :3] / cover, .72)
    light = tone(np.sqrt(a[..., 3:4] / cover) ** 2, .8)[..., 0]
    glow = tone(a[..., 4:5] / cover, 1.15)[..., 0]
    guide = gaussian_filter(body.mean(2), .8)
    body = np.dstack([smooth(body[..., c], guide, .035) for c in range(3)])
    light, glow = smooth(light, gaussian_filter(light, .7), .05), smooth(glow, gaussian_filter(glow, 1.2), .05)

    ys, xs = np.where(alpha > .02)
    pad = 6
    top, bottom, left, right = max(ys.min() - pad, 0), ys.max() + pad, max(xs.min() - pad, 0), xs.max() + pad
    if ys.min() == 0 or xs.min() == 0 or ys.max() == height - 1 or xs.max() == width - 1:
        print(f"warning: {kind} is cut off at the edge")

    def picture(values):
        image = Image.fromarray((np.clip(values, 0, 1) * 255 + .5).astype(np.uint8)).crop((left, top, right, bottom))
        return image.resize((round(image.width / reduce), round(image.height / reduce)), Image.LANCZOS)
    base = picture(np.dstack([body, alpha]))
    base.save(f"{out}/{kind}.png", optimize=True)
    for name, values in (("light", light), ("glow", glow)):         # tinted by the app, stored as transparency
        mask = picture(values * alpha)
        Image.merge("LA", (Image.new("L", mask.size, 255), mask)).save(f"{out}/{kind}-{name}.png", optimize=True)
    print(kind, base.size, flush=True)


def main():
    options = argparse.ArgumentParser()
    options.add_argument("kinds", nargs="*", default=KINDS)
    options.add_argument("--draft", action="store_true")
    options.add_argument("--out", default=OUT)
    options = options.parse_args()
    os.makedirs(options.out, exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        logo.write_header(f"{folder}/logo.h")
        subprocess.run(["g++", "-O3", f"-I{folder}", "-march=native", "-ffast-math", "-fopenmp", "-o", f"{folder}/render", f"{HERE}/render.cpp"], check=True)
        threads = str(max((os.cpu_count() or 2) - 2, 1))
        for kind in options.kinds:
            extra = write_keys(folder, full_keyboard() if kind == "keyboard" else small_keypad()) if kind in ("keyboard", "keypad") else []
            samples, scale = ("40", ".6") if options.draft else ("200", "1")
            subprocess.run(["nice", f"{folder}/render", kind, f"{folder}/{kind}.raw", samples, scale, *extra], check=True, env={**os.environ, "OMP_NUM_THREADS": threads})
            finish(f"{folder}/{kind}.raw", kind, 1, options.out)


if __name__ == "__main__":
    sys.exit(main())
