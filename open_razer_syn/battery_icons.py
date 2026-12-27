"""The battery icons for the top bar: their settings and how they look. The program that shows them is tray.py."""
import json
import math
import os
import tempfile
import threading

import cairo

from . import barracuda, buttons

DESIGNS = {"symbol": "Symbol and number", "dot": "Dot", "line": "Line", "split": "Split line", "level": "Level line",
           "ring": "Ring", "battery": "Battery"}
MINUTES = (1, 5, 10, 30)           # choices for the time between two checks
MINUTES_HEADSET = (10, 15, 30, 60)  # asking the Barracuda X more often can mute it
GREY = (.62, .62, .62)
_saving = threading.Lock()


# --- settings ---------------------------------------------------------------------

def path():
    return os.path.join(os.path.dirname(buttons.path()), "battery-icons.json")


def choices(usb):
    return MINUTES_HEADSET if barracuda.USB in usb else MINUTES


def _clean(icon):
    usb = sorted(str(u).upper() for u in icon["usb"])
    minutes = icon.get("minutes")
    return {"name": str(icon.get("name", "")), "type": str(icon.get("type", "mouse")), "usb": usb, "show": icon.get("show") is True,
            "design": icon["design"] if icon.get("design") in DESIGNS else "symbol",
            "minutes": minutes if minutes in choices(usb) else 10}


def load():
    """Every device whose icon was ever changed, as a list of {"name", "type", "usb", "show", "design", "minutes"}."""
    try:
        with open(path(), encoding="utf-8") as file:
            return [_clean(icon) for icon in json.load(file)["icons"]]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"{path()} can't be read, so there are no battery icons: {error}", flush=True)
        return []


def of(usb, name="", kind="mouse"):
    """The settings of one device, or the usual ones."""
    return next((icon for icon in load() if usb in icon["usb"]), _clean({"name": name, "type": kind, "usb": [usb]}))


def save(icon):
    with _saving:
        icons = [i for i in load() if not set(icon["usb"]) & set(i["usb"])] + [_clean(icon)]
        folder = os.path.dirname(path())
        os.makedirs(folder, exist_ok=True)
        # Written next to it and then swapped, so the program that shows the icons never sees half a file.
        handle, new = tempfile.mkstemp(dir=folder, prefix=".battery-icons-")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump({"icons": icons}, file, indent=2, ensure_ascii=False)
            os.replace(new, path())
        except BaseException:
            os.unlink(new)
            raise


# --- drawing ----------------------------------------------------------------------
# Everything is drawn in a square from 0 to 1. A level of None means that it isn't known.

def colour(level, charging):
    return (GREY if level is None else (0, 1, 1) if charging else (1, .24, .24) if level < 20
            else (1, .86, 0) if level < 50 else (0, .9, 0))


def text(level):
    return "–" if level is None else str(level)


def _bar(c, x, y, width, height, radius):
    radius = min(radius, width / 2, height / 2)
    c.new_sub_path()
    c.arc(x + width - radius, y + radius, radius, -math.pi / 2, 0)
    c.arc(x + width - radius, y + height - radius, radius, 0, math.pi / 2)
    c.arc(x + radius, y + height - radius, radius, math.pi / 2, math.pi)
    c.arc(x + radius, y + radius, radius, math.pi, 3 * math.pi / 2)
    c.close_path()


def _number(c, level, middle, width):
    c.select_font_face("DejaVu Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    c.set_font_size(1)
    wide = c.text_extents(text(level)).width
    size = min(.75, width / wide)
    c.set_font_size(size)
    digit = c.text_extents("0")  # so that every number stands on the same line
    drawn = c.text_extents(text(level))
    c.move_to(.5 - drawn.width / 2 - drawn.x_bearing, middle - digit.y_bearing / 2 - (digit.height + digit.y_bearing) / 2)
    c.set_source_rgb(1, 1, 1)
    c.show_text(text(level))


def _symbol(c, kind):
    if kind == "headset":
        c.arc(.5, .49, .33, math.pi, 0)
        c.set_line_width(.085)
        c.stroke()
        for x in (.08, .68):
            _bar(c, x, .47, .24, .42, .09)
        c.fill()
    elif kind in ("keyboard", "keypad"):
        c.set_line_width(.075)
        _bar(c, .06, .22, .88, .56, .12)
        c.stroke()
        for x, y, width in ((.2, .36, .1), (.38, .36, .1), (.56, .36, .1), (.74, .36, .08), (.28, .56, .44)):
            _bar(c, x, y, width, .09, .03)
        c.fill()
    else:
        c.set_line_width(.08)
        _bar(c, .23, .07, .54, .86, .27)
        c.stroke()
        _bar(c, .46, .22, .08, .21, .04)
        c.fill()


def draw(c, design, kind, level, charging):
    shown = colour(level, charging)
    part = (level or 0) / 100
    if design == "symbol":  # the number stands next to it, see tray.py
        c.set_source_rgb(*shown)
        _symbol(c, kind)
    elif design == "battery":
        c.set_source_rgb(1, 1, 1)
        c.set_line_width(.065)
        _bar(c, .045, .25, .83, .5, .13)
        c.stroke()
        _bar(c, .91, .4, .065, .2, .03)
        c.fill()
        c.set_source_rgb(*shown)
        if level is not None:
            _bar(c, .12, .325, max(.68 * part, .07), .35, .055)
            c.fill()
    elif design == "ring":
        c.set_line_width(.1)
        c.set_source_rgb(.38, .38, .38)
        c.arc(.5, .5, .445, 0, 2 * math.pi)
        c.stroke()
        c.set_source_rgb(*shown)
        c.arc(.5, .5, .445, -math.pi / 2, -math.pi / 2 + 2 * math.pi * part)
        c.stroke()
        _number(c, level, .5, .65)
    else:
        _number(c, level, .385, .98)
        c.set_source_rgb(*shown)
        if design == "dot":
            c.arc(.5, .87, .11, 0, 2 * math.pi)
        elif design == "split":
            _bar(c, .03, .8, .4, .16, .08)
            _bar(c, .57, .8, .4, .16, .08)
        elif design == "level":
            c.set_source_rgb(.43, .43, .43)
            _bar(c, .03, .8, .94, .16, .08)
            c.fill()
            c.set_source_rgb(*shown)
            _bar(c, .03, .8, max(.94 * part, .16) if level is not None else 0, .16, .08)
        else:
            _bar(c, .03, .8, .94, .16, .08)
        c.fill()


def pixels(size, *what):
    """The icon the way the top bar wants it: size x size pixels of alpha, red, green, blue."""
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
    c = cairo.Context(surface)
    c.scale(size, size)
    draw(c, *what)
    surface.flush()
    drawn = memoryview(surface.get_data()).cast("I")
    result = bytearray()
    for pixel in drawn:
        alpha = pixel >> 24
        if alpha:  # cairo stores colours that are already darkened by the transparency
            result += bytes([alpha, *(min(255, (pixel >> shift & 255) * 255 // alpha) for shift in (16, 8, 0))])
        else:
            result += b"\0\0\0\0"
    return bytes(result)
