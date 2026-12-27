"""Custom widgets: device artwork, cards, sliders and segmented buttons."""
import math
import os

import cairo
from gi.repository import Gdk, Gtk, Pango

GREEN = (68 / 255, 214 / 255, 44 / 255)
PURPLE = (176 / 255, 102 / 255, 1)     # for devices that OpenRazer doesn't support
DPI_MIN = 100
DPI_STEP = 50


# --- DPI slider scale ---------------------------------------------------------
# Sliders are logarithmic: 400-3200 DPI gets most of the track instead of a sliver of it.

def dpi_to_position(dpi, top):
    dpi = min(max(dpi, DPI_MIN), top)
    return math.log(dpi / DPI_MIN) / math.log(top / DPI_MIN)


def position_to_dpi(position, top):
    raw = DPI_MIN * (top / DPI_MIN) ** min(max(position, 0), 1)
    return int(min(max(round(raw / DPI_STEP) * DPI_STEP, DPI_MIN), top))


# --- small helpers --------------------------------------------------------------

def label(text="", *classes, xalign=0.0, wrap=False):
    widget = Gtk.Label(label=text, xalign=xalign)
    for name in classes:
        widget.add_css_class(name)
    if wrap:
        widget.set_wrap(True)
        widget.set_wrap_mode(Pango.WrapMode.WORD_CHAR)
    return widget


def box(*children, vertical=False, spacing=0, classes=()):
    widget = Gtk.Box(orientation=Gtk.Orientation.VERTICAL if vertical else Gtk.Orientation.HORIZONTAL, spacing=spacing)
    for child in children:
        widget.append(child)
    for name in classes:
        widget.add_css_class(name)
    return widget


def clear(container):
    while child := container.get_first_child():
        container.remove(child)


def slider(low, high, step, on_change):
    """A slider that ignores the scroll wheel, so scrolling past it never changes a setting."""
    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, low, high, step)
    scale.set_draw_value(False)
    scale.set_hexpand(True)
    for controller in list(scale.observe_controllers()):
        if isinstance(controller, Gtk.EventControllerScroll):
            scale.remove_controller(controller)
    scale.handler = scale.connect("value-changed", lambda s: on_change(s.get_value()))
    return scale


def set_quietly(widget, value):
    """Move a slider without reporting it as a change made by the user."""
    widget.handler_block(widget.handler)
    widget.set_value(value)
    widget.handler_unblock(widget.handler)


def short_name(name):
    """'Razer Viper V3 Pro SE (Wireless)' -> ('Viper V3 Pro SE', 'Wireless')"""
    connection = ""
    if name.endswith(")") and " (" in name:
        name, connection = name[:-1].rsplit(" (", 1)
        if connection.lower() not in ("wireless", "wired"):
            name, connection = f"{name} ({connection})", ""
    return name.removeprefix("Razer "), connection


def tab(text, on_click, *classes):
    button = Gtk.ToggleButton(label=text.upper())
    button.add_css_class("tab")
    for name in classes:
        button.add_css_class(name)
    button.connect("clicked", lambda *_: on_click())
    return button


class Card(Gtk.Box):
    def __init__(self, title, hint=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        self.add_css_class("card")
        self.append(label(title.upper(), "card-title"))
        if hint:
            self.append(label(hint, "hint", wrap=True))


class Segmented(Gtk.FlowBox):
    """A set of buttons where exactly one is active."""

    def __init__(self, options, on_select, columns=3):
        super().__init__(selection_mode=Gtk.SelectionMode.NONE, homogeneous=True, column_spacing=6, row_spacing=6,
                         min_children_per_line=min(columns, max(len(options), 1)),
                         max_children_per_line=min(columns, max(len(options), 1)))
        self._buttons, self._quiet = {}, False
        first = None
        for value, text in options:
            button = Gtk.ToggleButton(label=text)
            button.add_css_class("segment")
            button.get_child().set_ellipsize(Pango.EllipsizeMode.END)
            button.set_tooltip_text(text if len(text) > 14 else None)
            if first:
                button.set_group(first)
            first = first or button
            button.connect("toggled", self._toggled, value, on_select)
            self._buttons[value] = button
            self.append(button)
            button.get_parent().set_focusable(False)

    def _toggled(self, button, value, on_select):
        if button.get_active() and not self._quiet:
            on_select(value)

    def select(self, value):
        self._quiet = True
        for key, button in self._buttons.items():
            button.set_active(key == value)
        self._quiet = False


class SwitchRow(Gtk.Box):
    def __init__(self, title, hint, active, on_change):
        super().__init__(spacing=16)
        text = box(label(title, "row-title", wrap=True), vertical=True, spacing=2)
        if hint:
            text.append(label(hint, "hint", wrap=True))
        text.set_hexpand(True)
        self.switch = Gtk.Switch(active=active, valign=Gtk.Align.CENTER)
        self.switch.update_property([Gtk.AccessibleProperty.LABEL], [title])
        self.switch.connect("notify::active", lambda s, _: on_change(s.get_active()))
        self.append(text)
        self.append(self.switch)


# --- drawings ---------------------------------------------------------------------

class Picture:
    """The rendered picture of one kind of device, see the artwork folder.

    The body is a normal picture. The light it sends out itself and the light it catches from the
    floor are masks, so the app can give them any colour.
    """
    FOLDER = os.path.join(os.path.dirname(os.path.realpath(__file__)), "art")
    # where the light on the floor is, as part of the picture: centre x, centre y, radius x, radius y
    POOLS = {"mouse": (.5, .56, .92, .60), "keyboard": (.5, .56, .60, .95), "keypad": (.5, .5, .85, .68),
             "headset": (.5, .92, .66, .16), "microphone": (.5, .90, .95, .22), "mousemat": (.5, .52, .64, .68), "generic": (.5, .66, .78, .58)}
    _loaded = {}

    def __init__(self, kind):
        self.pool = self.POOLS[kind]
        self.body, self.light, self.glow = (cairo.ImageSurface.create_from_png(os.path.join(self.FOLDER, kind + part + ".png"))
                                            for part in ("", "-light", "-glow"))
        self.width, self.height = self.body.get_width(), self.body.get_height()

    @classmethod
    def of(cls, kind):
        kind = kind if kind in cls.POOLS else "generic"
        if kind not in cls._loaded:
            cls._loaded[kind] = cls(kind)
        return cls._loaded[kind]


class DeviceArt(Gtk.DrawingArea):
    """A picture of the device, standing on a pool of coloured light."""

    def __init__(self, kind, width=240, height=360, lit=False):
        """lit: the device has lights of its own, so its logo or keys glow too."""
        super().__init__(content_width=width, content_height=height, hexpand=True, vexpand=True)
        self.picture, self.lit = Picture.of(kind), lit
        self.colours = [GREEN]
        self._shrunk, self._shrunk_for = {}, None
        self.markers, self.marked, self._placed = {}, None, []
        self.set_draw_func(self._paint)

    def set_markers(self, markers, on_pick):
        """Numbered dots on the picture: {name: (x, y)} as part of the picture. They can be clicked."""
        self.markers = markers

        def clicked(_gesture, _count, x, y):
            near = min(self._placed, key=lambda m: math.hypot(m[1] - x, m[2] - y), default=None)
            if near and math.hypot(near[1] - x, near[2] - y) < 18:
                on_pick(near[0])
        click = Gtk.GestureClick()
        click.connect("pressed", clicked)
        self.add_controller(click)

    def mark(self, name):
        self.marked = name
        self.queue_draw()

    def set_colours(self, colours):
        """Colours of the light, from left to right; an empty list turns it off."""
        self.colours = colours
        self.queue_draw()

    def _light(self, width, strength=1.0):
        """The colours as one smooth band across the given width."""
        band = cairo.LinearGradient(0, 0, width, 0)
        last = max(len(self.colours) - 1, 1)
        for i, colour in enumerate(self.colours):
            band.add_color_stop_rgba(.12 + .76 * i / last, *colour, strength)
        return band

    def _paint(self, _area, c, width, height):
        art = self.picture
        w, h = art.width, art.height
        scale = min(width * (.97 if w > h * 1.3 else .84) / w, height * .88 / h)
        c.save()
        c.translate((width - w * scale) / 2, (height - h * scale) / 2)
        c.scale(scale, scale)
        if self._shrunk_for != (scale, self.get_scale_factor()):
            self._shrunk, self._shrunk_for = {}, (scale, self.get_scale_factor())
        if self.colours:
            self._paint_floor(c, width / scale, height / scale)
        self._put(c, art.body)
        if self.colours:
            c.set_operator(cairo.OPERATOR_ADD)
            self._put(c, art.glow, self._light(w, .75))
            if self.lit:
                self._put(c, art.light, self._light(w))
                c.set_operator(cairo.OPERATOR_OVER)
                self._put(c, art.light, cairo.SolidPattern(1, 1, 1, .16))    # bright lights look almost white
            c.set_operator(cairo.OPERATOR_OVER)
        c.restore()
        self._placed = [(name, (width - w * scale) / 2 + x * w * scale, (height - h * scale) / 2 + y * h * scale)
                        for name, (x, y) in self.markers.items()]
        for number, (name, x, y) in enumerate(self._placed, 1):
            self._paint_marker(c, x, y, str(number), name == self.marked)

    def _paint_marker(self, c, x, y, text, active):
        c.new_path()
        if active:
            halo = cairo.RadialGradient(x, y, 8, x, y, 26)
            halo.add_color_stop_rgba(0, *GREEN, .7)
            halo.add_color_stop_rgba(1, *GREEN, 0)
            c.set_source(halo)
            c.arc(x, y, 26, 0, 2 * math.pi)
            c.fill()
        c.arc(x, y, 12, 0, 2 * math.pi)
        c.set_source_rgba(*(GREEN if active else (.05, .05, .05)), .95)
        c.fill_preserve()
        c.set_source_rgba(*GREEN, 1)
        c.set_line_width(1.6)
        c.stroke()
        c.select_font_face("sans-serif", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        c.set_font_size(13)
        size = c.text_extents(text)
        c.move_to(x - size.width / 2 - size.x_bearing, y - size.height / 2 - size.y_bearing)
        c.set_source_rgb(*((0, 0, 0) if active else (1, 1, 1)))
        c.show_text(text)

    def _shrink(self, surface):
        """The surface at the size it has on screen. Doing this well is slow, so it is done once per size."""
        if surface not in self._shrunk:
            scale = self._shrunk_for[0] * self._shrunk_for[1]
            small = cairo.ImageSurface(cairo.FORMAT_ARGB32, math.ceil(surface.get_width() * scale), math.ceil(surface.get_height() * scale))
            c = cairo.Context(small)
            c.scale(scale, scale)
            c.set_source_surface(surface)
            c.get_source().set_filter(cairo.FILTER_BEST)            # no jagged edges
            c.paint()
            small.set_device_scale(scale, scale)
            self._shrunk[surface] = small
        return self._shrunk[surface]

    def _put(self, c, surface, colour=None):
        """Draws the surface, or the colour through the surface used as a mask."""
        pattern = cairo.SurfacePattern(self._shrink(surface))
        if colour is None:
            c.set_source(pattern)
            c.paint()
        else:
            c.set_source(colour)
            c.mask(pattern)

    def _paint_floor(self, c, room_x, room_y):
        art = self.picture
        x, y, rx, ry = (v * size for v, size in zip(art.pool, (art.width, art.height) * 2))
        rx, ry = min(rx, room_x / 2), min(ry, (room_y + art.height) / 2 - y)   # fade out before the edge
        shape = cairo.RadialGradient(0, 0, 0, 0, 0, 1)
        for i in range(11):                                         # a soft falloff without a visible rim
            r = i / 10
            shape.add_color_stop_rgba(r, 0, 0, 0, .55 * (1 - r) ** 1.7 * (1 + 1.2 * r))
        shape.set_matrix(cairo.Matrix(1 / rx, 0, 0, 1 / ry, -x / rx, -y / ry))
        c.set_source(self._light(art.width))
        c.mask(shape)


class BatteryDial(Gtk.DrawingArea):
    """The battery level as a glowing ring with a scale around it."""

    def __init__(self, size=200, accent=GREEN):
        super().__init__(content_width=size, content_height=size, halign=Gtk.Align.CENTER)
        self.level, self.charging, self.accent = None, False, accent
        self.set_draw_func(self._paint)

    def show_level(self, level, charging):
        self.level, self.charging = level, charging
        self.queue_draw()

    def _paint(self, _area, c, width, height):
        outer, start, sweep = min(width, height) / 2 - 2, math.pi * .75, math.pi * 1.5
        radius, level = outer - 17, self.level or 0
        colour = battery_colour(level, self.charging, self.accent)
        c.translate(width / 2, height / 2)
        for i in range(51):                                         # scale: one line per 2 %, longer every 10 %
            angle, inner = start + sweep * i / 50, outer - (7 if i % 5 == 0 else 4)
            on = self.level is not None and i * 2 <= level
            c.set_source_rgba(*(colour if on else (1, 1, 1)), .9 if on else .16)
            c.set_line_width(1.4)
            c.move_to(math.cos(angle) * inner, math.sin(angle) * inner)
            c.line_to(math.cos(angle) * outer, math.sin(angle) * outer)
            c.stroke()
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.set_line_width(10)
        c.set_source_rgb(.105, .105, .105)
        c.arc(0, 0, radius, start, start + sweep)
        c.stroke()
        if self.level is None:
            return
        end = start + sweep * max(level, 1) / 100
        halo = cairo.RadialGradient(0, 0, radius - 26, 0, 0, radius + 16)       # light around the ring
        for stop, alpha in ((0, 0), (.62, .22), (1, 0)):
            halo.add_color_stop_rgba(stop, *colour, alpha)
        c.set_source(halo)
        c.set_line_width(42)
        c.set_line_cap(cairo.LINE_CAP_BUTT)
        c.arc(0, 0, radius - 5, start, end)
        c.stroke()
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        steps = max(int((end - start) / .05), 1)                    # from dark to full colour along the ring
        for i in range(steps, 0, -1):
            strength = .42 + .58 * i / steps
            c.set_source_rgb(*(v * strength for v in colour))
            c.set_line_width(8)
            c.arc(0, 0, radius, start, start + (end - start) * i / steps)
            c.stroke()
        c.arc(math.cos(end) * radius, math.sin(end) * radius, 2.4, 0, 2 * math.pi)
        c.set_source_rgba(1, 1, 1, .92)
        c.fill()


def battery_colour(level, charging, accent=GREEN):
    if charging:
        return (0, .82, 1)
    return (1, .25, .25) if level < 20 else (1, .80, 0) if level < 50 else accent


def rgb_to_rgba(rgb):
    colour = Gdk.RGBA()
    colour.red, colour.green, colour.blue, colour.alpha = (*(v / 255 for v in rgb), 1)
    return colour


def rgba_to_rgb(rgba):
    return tuple(round(v * 255) for v in (rgba.red, rgba.green, rgba.blue))
