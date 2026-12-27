"""The two battery cards on the Power pages: how full it is, and the icon in the top bar."""
from gi.repository import Gio, Gtk

from . import battery_icons
from .widgets import GREEN, BatteryDial, Card, Segmented, SwitchRow, box, label

ICON = 24   # px, about as large as in the top bar


class BatteryCard(Card):
    def __init__(self, accent=GREEN):
        super().__init__("Battery")
        self.dial = BatteryDial(size=170, accent=accent)
        self.level, self.status = label("", "dial-number", xalign=.5), label("", "caption", xalign=.5)
        middle = box(self.level, self.status, vertical=True)
        middle.set_valign(Gtk.Align.CENTER)
        overlay = Gtk.Overlay(child=self.dial)
        overlay.add_overlay(middle)
        self.append(overlay)

    def show_level(self, level, charging):
        self.dial.show_level(level, charging)
        self.level.set_text("–" if level is None else f"{level}%")
        self.status.set_text("" if level is None else "CHARGING" if charging else "LOW BATTERY" if level < 20 else "ON BATTERY")


class IconCard(Card):
    """Switches the battery icon of one device on and changes how it looks and how often it checks."""

    def __init__(self, backend, usb, name, kind):
        super().__init__("Battery icon")
        self.backend, self.battery = backend, (None, False)
        self.icon = battery_icons.of(usb, name, kind)
        self.switch = SwitchRow("Show it in the top bar", None, self.icon["show"], lambda on: self._change(show=on))
        self.append(self.switch)

        self.chosen = label("", "design-name", xalign=1)
        self.chosen.set_hexpand(True)
        tiles, self.designs, self.drawings, self.numbers, first = box(spacing=4), {}, [], [], None
        for design, text in battery_icons.DESIGNS.items():
            drawing = Gtk.DrawingArea(content_width=ICON, content_height=ICON, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
            drawing.set_draw_func(self._paint, design)
            self.drawings.append(drawing)
            inside = box(drawing, spacing=5)
            inside.set_halign(Gtk.Align.CENTER)
            if design == "symbol":
                self.numbers.append(label("", "design-number"))
                inside.append(self.numbers[-1])
            tile = Gtk.ToggleButton(child=inside, tooltip_text=text, hexpand=True, active=design == self.icon["design"])
            tile.update_property([Gtk.AccessibleProperty.LABEL], [text])
            tile.add_css_class("design")
            if first:
                tile.set_group(first)
            first = first or tile
            tile.connect("toggled", lambda t, d=design: t.get_active() and self._change(design=d))
            self.designs[design] = tile
            tiles.append(tile)
        self.minutes = Segmented([(m, f"{m} min") for m in battery_icons.choices([usb])], lambda m: self._change(minutes=m), columns=4)
        self.minutes.select(self.icon["minutes"])
        self.details = box(box(box(label("Design", "hint"), self.chosen), tiles, vertical=True, spacing=6),
                           box(label("Check the battery every", "hint"), self.minutes, vertical=True, spacing=6), vertical=True, spacing=12)
        self.append(self.details)
        self.missing = label("Your desktop doesn't show such icons. On GNOME, install the extension “AppIndicator and KStatusNotifierItem Support”.",
                             "hint", "notice", wrap=True)
        self.missing.set_visible(False)
        self.append(self.missing)
        watch = Gio.bus_watch_name(Gio.BusType.SESSION, "org.kde.StatusNotifierWatcher", Gio.BusNameWatcherFlags.NONE,
                                   lambda *_: self.missing.set_visible(False), lambda *_: self.missing.set_visible(True))
        self.connect("destroy", lambda *_: Gio.bus_unwatch_name(watch))
        self._show()

    def _change(self, **change):
        if all(self.icon[key] == value for key, value in change.items()):
            return
        self.icon = {**self.icon, **change}
        self._show()
        self.backend.save_icon(self.icon)

    def _show(self):
        self.chosen.set_text(battery_icons.DESIGNS[self.icon["design"]])
        self.details.set_sensitive(self.icon["show"])
        (self.details.remove_css_class if self.icon["show"] else self.details.add_css_class)("off")

    def show_level(self, level, charging):
        self.battery = level, charging
        for drawing in self.drawings:
            drawing.queue_draw()
        for number in self.numbers:
            number.set_text(battery_icons.text(level))

    def _paint(self, _area, c, width, height, design):
        c.scale(width, height)
        battery_icons.draw(c, design, self.icon["type"], *self.battery)
