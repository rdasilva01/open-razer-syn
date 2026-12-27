"""The pages for one device: Performance, Lighting, Power and Device."""
from gi.repository import Gdk, GLib, Gtk

from . import backend as be
from .widgets import (DPI_MIN, GREEN, BatteryDial, Card, DeviceArt, Segmented, SwitchRow, box, clear,
                      dpi_to_position, label, position_to_dpi, rgb_to_rgba, rgba_to_rgb, set_quietly, slider)

MAX_STAGES = 5
APPLY_DELAY = 200  # ms after the last slider movement before the device is changed


class Page(Gtk.Box):
    """Settings on the left and right, the device in the middle."""

    def __init__(self, backend, state):
        super().__init__(spacing=24, homogeneous=False)
        self.add_css_class("page")
        self.backend, self.state, self.serial = backend, state, state["serial"]
        self._timers = {}

    def columns(self, left, right, caption=None):
        self.art = DeviceArt(self.state["type"], width=250, height=330, lit=bool(self.state["zones"]))
        middle = box(self.art, vertical=True, spacing=4)
        middle.set_hexpand(True)
        if caption:
            middle.append(caption)
        for column, width in ((left, 420), (middle, 250), (right, 320)):
            if column is not middle:
                scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=column,
                                              width_request=width, hexpand=False)
                self.append(scroller)
            else:
                self.append(column)

    def later(self, key, function):
        """Run function shortly, restarting the wait when called again."""
        if key in self._timers:
            GLib.source_remove(self._timers[key])

        def run():
            del self._timers[key]
            function()
            return False
        self._timers[key] = GLib.timeout_add(APPLY_DELAY, run)

    @property
    def pending(self):
        return bool(self._timers)


# --- Performance -------------------------------------------------------------------

class DpiLine(Gtk.Box):
    """Slider and number box for one DPI value."""

    def __init__(self, value, top, on_change, prefix=None, name="DPI"):
        super().__init__(spacing=10)
        self.top, self._on_change, self.value = top, on_change, value
        if prefix:
            self.append(label(prefix, "axis"))
        self.scale = slider(0, 1, .01, self._slid)
        self.scale.update_property([Gtk.AccessibleProperty.LABEL], [name])
        self.entry = Gtk.Entry(width_chars=6, max_width_chars=6, max_length=5, xalign=.5, input_purpose=Gtk.InputPurpose.DIGITS)
        self.entry.add_css_class("number")
        self.entry.update_property([Gtk.AccessibleProperty.LABEL], [name])
        self.entry.connect("activate", lambda *_: self._typed())
        focus = Gtk.EventControllerFocus()
        focus.connect("leave", lambda *_: self._typed())
        self.entry.add_controller(focus)
        self.append(self.scale)
        self.append(self.entry)
        self.show(value)

    def show(self, value):
        self.value = value
        set_quietly(self.scale, dpi_to_position(value, self.top))
        self.entry.set_text(str(value))

    def _slid(self, position):
        value = position_to_dpi(position, self.top)
        if value != self.value:
            self.value = value
            self.entry.set_text(str(value))
            self._on_change(value)

    def _typed(self):
        text = self.entry.get_text().strip()
        if not text.isdigit():
            self.entry.set_text(str(self.value))
            return
        value = min(max(int(text), DPI_MIN), self.top)
        changed = value != self.value
        self.show(value)
        if changed:
            self._on_change(value)


class PerformancePage(Page):
    title = "Performance"

    def __init__(self, backend, state):
        super().__init__(backend, state)
        self.changes = 0
        left, right = box(vertical=True, spacing=16), box(vertical=True, spacing=16)
        self.dpi_label = label("", "big-number", xalign=.5)
        self.stage_label = label("", "caption", xalign=.5)
        self.rows, self.rate = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8), None

        if state["dpi"]:
            if state["stages"] and state["stages"][1]:
                self.active, stages = state["stages"]
                self.stages = [list(s) for s in stages]
                self.active = min(max(self.active, 1), len(self.stages))
                card = Card("Sensitivity stages", "Press the DPI button on your mouse to switch between stages.")
            else:
                self.active, self.stages = 1, [list(state["dpi"])]
                card = Card("Sensitivity")
            self.staged = bool(state["stages"])
            self.split = any(x != y for x, y in self.stages if y)
            if state["available_dpi"]:
                self.fixed = Segmented([(d, str(d)) for d in state["available_dpi"]], self._pick_fixed)
                self.fixed.select(state["dpi"][0])
                card.append(self.fixed)
            else:
                self.fixed = None
                card.append(self.rows)
                if self.staged:
                    self.add = Gtk.Button(label="+  Add stage")
                    self.add.add_css_class("ghost")
                    self.add.connect("clicked", lambda *_: self._add_stage())
                    card.append(self.add)
                card.append(Gtk.Separator())
                self.split_row = SwitchRow("Separate X and Y sensitivity", None, self.split, self._set_split)
                card.append(self.split_row)
                self._build_rows()
            left.append(card)
            self._show_dpi(state["dpi"])

        if state["poll_rates"] and state["poll_rate"]:
            card = Card("Polling rate", "How often the mouse reports its position. Higher feels smoother and uses more battery."
                        if state["battery"] is not None else "How often the device reports to your computer.")
            self.rate = Segmented([(r, f"{r} Hz") for r in state["poll_rates"]], self._set_rate)
            self.rate.select(state["poll_rate"])
            card.append(self.rate)
            right.append(card)
        self._scroll_card(right)
        self.columns(left, right, box(self.dpi_label, self.stage_label, vertical=True) if state["dpi"] else None)

    @staticmethod
    def wanted(state):
        return bool(state["dpi"] or state["poll_rates"])

    def _scroll_card(self, column):
        s = self.state
        if s["scroll_mode"] is None and s["scroll_acceleration"] is None and s["scroll_smart_reel"] is None:
            return
        card = Card("Scroll wheel")
        if s["scroll_mode"] is not None:
            mode = Segmented([(0, "Tactile"), (1, "Free spin")],
                             lambda v: self.backend.method(self.serial, "scroll_mode", "scroll_mode", v), columns=2)
            mode.select(s["scroll_mode"])
            card.append(mode)
        for key, title, hint in (("scroll_acceleration", "Scroll acceleration", "Scrolls further the faster you spin."),
                                 ("scroll_smart_reel", "Smart-Reel", "Switches to free spin when you scroll fast.")):
            if s[key] is not None:
                card.append(SwitchRow(title, hint, s[key],
                                      lambda v, k=key: self.backend.method(self.serial, k, k, v)))
        column.append(card)

    # -- DPI ------------------------------------------------------------------
    def _build_rows(self):
        clear(self.rows)
        self.lines = []
        top = self.state["max_dpi"]
        for index, (x, y) in enumerate(self.stages):
            row = box(spacing=10, classes=("stage",))
            if index + 1 == self.active:
                row.add_css_class("active")
            if self.staged:
                pick = Gtk.Button(label=str(index + 1), valign=Gtk.Align.CENTER, tooltip_text=f"Use stage {index + 1}")
                pick.add_css_class("stage-number")
                pick.connect("clicked", lambda _b, i=index: self._activate(i))
                row.append(pick)
            lines = box(vertical=True, spacing=4)
            values = [("X", x), ("Y", y or x)] if self.split else [(None, x)]
            for axis, (prefix, value) in enumerate(values):
                line = DpiLine(value, top, lambda v, i=index, a=axis: self._changed(i, a, v), prefix,
                               f"Stage {index + 1} {prefix or ''} DPI")
                self.lines.append(line)
                lines.append(line)
            row.append(lines)
            if self.staged:
                remove = Gtk.Button(icon_name="window-close-symbolic", valign=Gtk.Align.CENTER, tooltip_text=f"Remove stage {index + 1}")
                remove.add_css_class("remove")
                remove.set_sensitive(len(self.stages) > 1)
                remove.connect("clicked", lambda _b, i=index: self._remove(i))
                row.append(remove)
            self.rows.append(row)
        if self.staged:
            self.add.set_visible(len(self.stages) < MAX_STAGES)

    def _show_dpi(self, dpi):
        x, y = dpi
        self.dpi_label.set_text(f"{x} DPI" if not y or x == y else f"{x} × {y} DPI")
        if not self.staged:
            text = "CURRENT SENSITIVITY"
        elif x == self.stages[self.active - 1][0]:
            text = f"STAGE {self.active} OF {len(self.stages)}"
        else:
            text = "NOT ONE OF YOUR STAGES"
        self.stage_label.set_text(text)

    def _changed(self, index, axis, value):
        self.stages[index][axis] = value
        if not self.split:
            self.stages[index][1] = value
        self._apply()

    def _activate(self, index):
        self.active = index + 1
        self._build_rows()
        self._apply()

    def _add_stage(self):
        x, y = self.stages[-1]
        self.stages.append([min(x * 2, self.state["max_dpi"]), min((y or x) * 2, self.state["max_dpi"])])
        self._build_rows()
        self._apply()

    def _remove(self, index):
        del self.stages[index]
        if self.active > index + 1 or self.active > len(self.stages):
            self.active -= 1
        self._build_rows()
        self._apply()

    def _set_split(self, split):
        self.split = split
        if not split:
            self.stages = [[x, x] for x, _ in self.stages]
        self._build_rows()
        self._apply()

    def _apply(self):
        self._show_dpi(self.stages[self.active - 1])
        self.later("dpi", self._send)

    def _send(self):
        self.changes += 1
        stages = [tuple(s) for s in self.stages]
        if self.staged:
            self.backend.change(self.serial, "dpi", be.set_stages, self.active, stages)
        else:
            self.backend.change(self.serial, "dpi", be.set_dpi, stages[0])

    def _pick_fixed(self, dpi):
        self._show_dpi((dpi, 0))
        self.backend.change(self.serial, "dpi", be.set_dpi, (dpi, 0))

    def _set_rate(self, rate):
        self.state["poll_rate"] = rate
        self.backend.change(self.serial, "poll_rate", be.set_poll_rate, rate)

    def live(self, values, changes):
        """Follow changes made on the device itself, such as its DPI button.

        changes is the value of self.changes when the reading started. A reading that started
        before the latest change was sent is out of date and must not undo it.
        """
        if self.pending or self.backend.busy or changes != self.changes or not self.state["dpi"] or self.fixed:
            return
        if any(line.entry.get_text() != str(line.value) for line in self.lines):
            return  # someone is typing a number
        if values.get("stages") and values["stages"][1]:
            active, stages = values["stages"]
            stages = [list(s) for s in stages]
            if (active, stages) != (self.active, self.stages) and 1 <= active <= len(stages):
                self.active, self.stages = active, stages
                self._build_rows()
        if values.get("dpi"):
            self._show_dpi(values["dpi"])


# --- Lighting ------------------------------------------------------------------------

PRESETS = [(68, 214, 44), (255, 255, 255), (255, 30, 30), (255, 120, 0), (255, 220, 0), (0, 200, 255), (30, 60, 255), (200, 0, 255)]
EXTRAS = {
    "direction": ("Direction", [(2, "← Left"), (1, "Right →")], 1),
    "reaction": ("Fade time", [(1, "0.5 s"), (2, "1 s"), (3, "1.5 s"), (4, "2 s")], 2),
    "starlight": ("Speed", [(3, "Slow"), (2, "Normal"), (1, "Fast")], 2),
}
RAINBOW = [(1, .15, .2), (.95, .85, .1), (.2, .9, .25), (.1, .6, 1), (.75, .2, 1)]


class LightingPage(Page):
    title = "Lighting"

    @staticmethod
    def wanted(state):
        return bool(state["zones"])

    def __init__(self, backend, state):
        super().__init__(backend, state)
        self.left, self.right = box(vertical=True, spacing=16), box(vertical=True, spacing=16)
        self.columns(self.left, self.right)
        self.choices = {}
        for zone in state["zones"]:
            colours = list(zone["colours"]) + PRESETS[:3]
            self.choices[zone["id"]] = {"effect": zone["effect"], "colours": colours[:3],
                                        "extra": {k: v[2] for k, v in EXTRAS.items()}}
        self._show_zone(state["zones"][0]["id"])

    def _show_zone(self, zone_id):
        self.zone = next(z for z in self.state["zones"] if z["id"] == zone_id)
        clear(self.left)
        if len(self.state["zones"]) > 1:
            card = Card("Light zone")
            zones = Segmented([(z["id"], z["label"]) for z in self.state["zones"]], self._show_zone, columns=3)
            zones.select(zone_id)
            card.append(zones)
            self.left.append(card)
        if self.zone["effects"]:
            card = Card("Effect")
            effects = Segmented([(e, be.EFFECT_INFO[e][1]) for e in self.zone["effects"]], self._pick_effect, columns=2)
            effects.select(self.choices[zone_id]["effect"])
            card.append(effects)
            self.left.append(card)
        self._show_settings()

    def _show_settings(self):
        clear(self.right)
        choice = self.choices[self.zone["id"]]
        if self.zone["brightness"] is not None:
            card = Card("Brightness")
            value = label(f"{round(self.zone['brightness'])}%", "value", xalign=1)

            def changed(v, zone=self.zone):
                zone["brightness"] = v
                value.set_text(f"{round(v)}%")
                self._show_light()
                self.later("brightness" + zone["id"],
                           lambda: self.backend.change(self.serial, "brightness" + zone["id"], be.set_brightness, zone["id"], v))
            scale = slider(0, 100, 1, changed)
            scale.update_property([Gtk.AccessibleProperty.LABEL], ["Brightness"])
            set_quietly(scale, self.zone["brightness"])
            card.append(box(scale, value, spacing=12))
            self.right.append(card)
        if choice["effect"]:
            _, _, count, extra = be.EFFECT_INFO[choice["effect"]]
            if count:
                card = Card("Colour" if count == 1 else "Colours")
                for index in range(count):
                    card.append(self._colour_row(choice, index))
                self.right.append(card)
            if extra:
                title, options, _ = EXTRAS[extra]
                card = Card(title)
                buttons = Segmented(options, lambda v: self._set_extra(extra, v), columns=2)
                buttons.select(choice["extra"][extra])
                card.append(buttons)
                self.right.append(card)
        self._show_light()

    def _colour_row(self, choice, index):
        button = Gtk.ColorDialogButton(dialog=Gtk.ColorDialog(title="Choose a colour", with_alpha=False),
                                       rgba=rgb_to_rgba(choice["colours"][index]), hexpand=True)
        button.set_tooltip_text("Choose any colour")
        button.connect("notify::rgba", lambda b, _: self._set_colour(choice, index, rgba_to_rgb(b.get_rgba())))
        swatches = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, min_children_per_line=8, max_children_per_line=8, column_spacing=4)
        for preset in PRESETS:
            swatch = Gtk.Button(tooltip_text="#%02X%02X%02X" % preset)
            swatch.add_css_class("swatch")
            fill = Gtk.DrawingArea(content_width=20, content_height=20)
            fill.set_draw_func(lambda _a, c, w, h, p=preset: (c.set_source_rgb(*(v / 255 for v in p)), c.paint()))
            swatch.set_child(fill)
            swatch.connect("clicked", lambda _b, p=preset: button.set_rgba(rgb_to_rgba(p)))
            swatches.append(swatch)
            swatch.get_parent().set_focusable(False)
        return box(button, swatches, vertical=True, spacing=8)

    def _pick_effect(self, effect):
        self.choices[self.zone["id"]]["effect"] = effect
        self._show_settings()
        self._send()

    def _set_colour(self, choice, index, rgb):
        choice["colours"][index] = rgb
        self._show_light()
        self.later("colour", self._send)

    def _set_extra(self, extra, value):
        self.choices[self.zone["id"]]["extra"][extra] = value
        self._send()

    def _send(self):
        choice, zone = self.choices[self.zone["id"]], self.zone["id"]
        extra = be.EFFECT_INFO[choice["effect"]][3]
        self.backend.change(self.serial, "effect" + zone, be.set_effect, zone, choice["effect"],
                            list(choice["colours"]), choice["extra"].get(extra))

    def _show_light(self):
        choice = self.choices[self.zone["id"]]
        effect, level = choice["effect"], self.zone["brightness"]
        dim = .25 + .75 * (level if level is not None else 100) / 100
        if effect == "none" or level == 0:
            colours = []
        elif effect and be.EFFECT_INFO[effect][2]:
            colours = [tuple(v / 255 * dim for v in rgb) for rgb in choice["colours"][:be.EFFECT_INFO[effect][2]]]
        elif effect in ("spectrum", "wave", "wheel", "breath_random", "ripple_random", "starlight_random"):
            colours = [tuple(v * dim for v in rgb) for rgb in RAINBOW]
        else:
            colours = [tuple(v * dim for v in GREEN)]
        self.art.set_colours(colours)


# --- Power ------------------------------------------------------------------------------

class PowerPage(Page):
    title = "Power"

    @staticmethod
    def wanted(state):
        return state["battery"] is not None

    def __init__(self, backend, state):
        super().__init__(backend, state)
        self.dial = BatteryDial()
        self.level = label("", "dial-number", xalign=.5)
        self.status = label("", "caption", xalign=.5)
        middle = box(self.level, self.status, vertical=True)
        middle.set_valign(Gtk.Align.CENTER)
        overlay = Gtk.Overlay(child=self.dial, margin_top=8)
        overlay.add_overlay(middle)
        card = Card("Battery")
        card.append(overlay)
        left = box(card, vertical=True)

        right = box(vertical=True, spacing=16)
        if state["idle_time"] is not None:
            right.append(self._setting("Sleep when idle", "The mouse sleeps after this long without moving. Shorter saves battery.",
                                       1, 15, state["idle_time"] / 60, lambda v: f"{v} min", "idle_time",
                                       lambda v: ("set_idle_time", v * 60)))
        if state["low_battery"] is not None:
            right.append(self._setting("Low power mode", "Saves power once the battery drops below this level.",
                                       5, 25, state["low_battery"], lambda v: f"{v}%", "low_battery",
                                       lambda v: ("set_low_battery_threshold", v)))
        self.columns(left, right)
        self.show_battery(state["battery"], state["charging"])

    def _setting(self, title, hint, low, high, now, text, key, call):
        card = Card(title, hint)
        value = label("", "value", xalign=1)

        def changed(v):
            v = round(v)
            value.set_text(text(v))
            self.later(key, lambda: self.backend.method(self.serial, key, *call(v)))
        scale = slider(low, high, 1, changed)
        scale.set_round_digits(0)
        scale.update_property([Gtk.AccessibleProperty.LABEL], [title])
        now = round(now)
        set_quietly(scale, min(max(now, low), high))
        value.set_text(text(now))
        card.append(box(scale, value, spacing=12))
        if not low <= now <= high:                                  # set by other software or in the factory
            card.append(label(f"It's at {text(now)} now. OpenRazer can only set {text(low)} to {text(high)}, "
                              f"so you can't go back to {text(now)} after changing it.", "hint", "notice", wrap=True))
        return card

    def show_battery(self, level, charging):
        self.dial.show_level(level, charging)
        self.level.set_text(f"{level}%")
        self.status.set_text("CHARGING" if charging else "LOW BATTERY" if level < 20 else "ON BATTERY")


# --- Device --------------------------------------------------------------------------------

class DevicePage(Page):
    title = "Device"

    @staticmethod
    def wanted(_state):
        return True

    def __init__(self, backend, state):
        super().__init__(backend, state)
        card = Card("Device information")
        grid = Gtk.Grid(row_spacing=12, column_spacing=24)
        rows = [("Name", state["name"]), ("Type", state["type"].capitalize()), ("Firmware", state["firmware"] or "Unknown"),
                ("USB ID", state["usb"]), ("Driver", state["driver"])]
        for i, (name, value) in enumerate(rows):
            text = label(value, "row-title", wrap=True)
            text.set_selectable(True)
            grid.attach(label(name, "hint"), 0, i, 1, 1)
            grid.attach(text, 1, i, 1, 1)
        serial = Gtk.Button(label="Copy serial number")
        serial.add_css_class("ghost")

        def copy(button):
            Gdk.Display.get_default().get_clipboard().set(state["serial"])
            button.set_label("Copied")
            GLib.timeout_add(1500, lambda: button.set_label("Copy serial number"))
        serial.connect("clicked", copy)
        card.append(grid)
        card.append(serial)
        self.columns(box(card, vertical=True), box(vertical=True))
