#!/usr/bin/env python3
"""Makes the app icon in all sizes: the snake from logo.py on a dark tile.

    python3 artwork/make_icon.py

Needs numpy, scipy, Pillow, pycairo and librsvg (gir1.2-rsvg-2.0).
"""
import io
import os

import cairo
import gi
from PIL import Image

import logo

gi.require_version("Rsvg", "2.0")
from gi.repository import Rsvg  # noqa: E402

ICONS = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "open_razer_syn", "icons", "hicolor")
NAME = "org.openrazersyn.App"
SIZES = (16, 22, 24, 32, 48, 64, 96, 128, 256, 512)
GREEN = "#44d62c"


def icon(snake):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256">
<defs>
<linearGradient id="tile" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#232629"/><stop offset="1" stop-color="#0a0b0c"/></linearGradient>
<linearGradient id="rim" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".22"/><stop offset="1" stop-color="#fff" stop-opacity=".05"/></linearGradient>
</defs>
<rect x="12" y="12" width="232" height="232" rx="54" fill="url(#tile)"/>
<rect x="13" y="13" width="230" height="230" rx="53" fill="none" stroke="url(#rim)" stroke-width="2"/>
{logo.svg(GREEN, snake)}
</svg>
"""


def draw(text, size):
    """Drawn much larger and then made smaller, which keeps tiny icons clean."""
    big = max(size, 1024 // size * size)
    surface, area = cairo.ImageSurface(cairo.FORMAT_ARGB32, big, big), Rsvg.Rectangle()
    area.x, area.y, area.width, area.height = 0, 0, big, big
    Rsvg.Handle.new_from_data(text.encode()).render_document(cairo.Context(surface), area)
    data = io.BytesIO()
    surface.write_to_png(data)
    return Image.open(data).convert("RGBA").resize((size, size), Image.LANCZOS)


def folder(name):
    path = f"{ICONS}/{name}/apps"
    os.makedirs(path, exist_ok=True)
    return path


def main():
    for size in SIZES:
        draw(icon(1.1 if size <= 24 else 1), size).save(f"{folder(f'{size}x{size}')}/{NAME}.png", optimize=True)
    with open(f"{folder('scalable')}/{NAME}.svg", "w") as f:        # for every size in between
        f.write(icon(1))
    print("icons written to", ICONS)


if __name__ == "__main__":
    main()
