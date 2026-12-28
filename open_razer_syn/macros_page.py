"""The page where macros are recorded and changed."""
from gi.repository import GLib, Gtk, Pango, PangoCairo

from . import buttons, macros, profiles
from .keys import Recorder, step_name
from .widgets import GREEN, Card, Segmented, box, clear, label, short_name


def used_by(number):
    """Where a macro is used, like 'Viper V3 Pro SE, front side button'"""
    names = {name: text.lower() for name, text, _, _ in buttons.BUTTONS}
    everything = [(d["name"], d["buttons"], "") for d in buttons.load()]
    everything += [(d["name"], d["settings"].get("buttons") or {}, f" in {p['name']}") for p in profiles.load() for d in p["devices"]]
    return list(dict.fromkeys(f"{short_name(mouse)[0]}, {names[button]}{where}" for mouse, actions, where in everything
                              for button, action in actions.items() if action.get("do") == "macro" and action.get("value") == number))


class Timeline(Gtk.DrawingArea):
    """One line for every key, with a bar for as long as it is held."""
    LINE, MOST, SIDE = 22, 8, 92

    def __init__(self, macro):
        super().__init__(hexpand=True, margin_top=4, margin_bottom=4)
        self.bars, down, now = {}, {}, 0  # code -> [(from, to)]
        for kind, value in macros.timeline(macro):
            if kind == "wait":
                now += value
            elif kind == "down":
                down[value] = now
                self.bars.setdefault(value, [])
            else:
                self.bars[value].append((down[value], now))
        self.length = max(macros.length(macro), 1)
        self.set_content_height(min(len(self.bars), self.MOST) * self.LINE)
        self.set_draw_func(self._draw)

    def _draw(self, _area, c, width, _height):
        space = width - self.SIDE - 4
        for i, (code, bars) in enumerate(list(self.bars.items())[:self.MOST]):
            y = i * self.LINE
            text = self.create_pango_layout(step_name(self.get_display(), code))
            text.set_width((self.SIDE - 10) * Pango.SCALE)
            text.set_ellipsize(Pango.EllipsizeMode.END)
            c.set_source_rgb(.8, .8, .8)
            c.move_to(0, y + (self.LINE - text.get_pixel_size()[1]) / 2)
            PangoCairo.show_layout(c, text)
            c.set_source_rgb(.16, .16, .16)
            c.rectangle(self.SIDE, y + 4, space, self.LINE - 8)
            c.fill()
            c.set_source_rgb(*GREEN)
            for start, end in bars:
                c.rectangle(self.SIDE + start / self.length * space, y + 4, max((end - start) / self.length * space, 3), self.LINE - 8)
            c.fill()


class MacrosPage(Gtk.Box):
    def __init__(self, backend):
        super().__init__(spacing=24)
        self.add_css_class("page")
        self.backend, self.chosen, self.step, self.recorder, self.shown = backend, "", None, None, None
        self.list, self.right = box(vertical=True, spacing=8), box(vertical=True, spacing=16)
        card = Card("Macros", "Keys and clicks that a mouse button plays for you.")
        card.append(self.list)
        new = Gtk.Button(label="+  New macro")
        new.add_css_class("ghost")
        new.connect("clicked", lambda *_: self.add())
        card.append(new)
        card.append(label("Some online games don't allow macros and can ban you for them. Check the rules of your game first.", "hint", "notice", wrap=True))
        for column, width in ((box(card, vertical=True), 420), (self.right, 480)):
            self.append(Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=column, width_request=width, hexpand=column is self.right))
        self.macros = macros.load()
        self.refresh()

    def show(self):
        """Something may have changed on other pages. Doesn't disturb a recording or someone who is typing."""
        if self.recorder and self.recorder.grab:
            return
        if self.backend.busy:  # a button may just be getting a macro
            GLib.timeout_add(50, lambda: self.show() and False)
            return
        if self.shown != self._state():
            self.refresh()

    def _state(self):
        return [(m, used_by(m["id"])) for m in self.macros]

    def refresh(self):
        self.shown = self._state()
        if self.chosen not in [m["id"] for m in self.macros]:
            self.chosen, self.step = self.macros[0]["id"] if self.macros else "", None
        clear(self.list)
        self.rows = {}
        for macro in self.macros:
            name = label(macro["name"], "row-title")
            name.set_ellipsize(Pango.EllipsizeMode.END)
            name.set_hexpand(True)
            hint = label(macros.describe(macro), "hint", xalign=1)
            row = Gtk.Button(child=box(name, hint, spacing=12))
            row.add_css_class("stage")
            if macro["id"] == self.chosen:
                row.add_css_class("active")
            row.connect("clicked", lambda _b, number=macro["id"]: self.choose(number))
            self.rows[macro["id"]] = row, name, hint
            self.list.append(row)
        self._details()

    def choose(self, number):
        self.chosen, self.step = number, None
        self.refresh()

    def add(self):
        taken = [m["name"] for m in self.macros]
        macro = macros.new(next(name for name in (f"Macro {i}" for i in range(1, 9999)) if name not in taken))
        self.macros.append(macro)
        self.backend.save_macro(macro)
        self.choose(macro["id"])

    @property
    def macro(self):
        return next(m for m in self.macros if m["id"] == self.chosen)

    def _save(self, **changes):
        macro = self.macro
        macro.update(changes)
        self.backend.save_macro(macro)
        _, name, hint = self.rows[macro["id"]]
        name.set_text(macro["name"])
        hint.set_text(macros.describe(macro))
        self.shown = self._state()

    # -- one macro ----------------------------------------------------------------------
    def _details(self):
        clear(self.right)
        self.recorder = None
        if not self.macros:
            card = Card("How it works")
            for number, text in enumerate(("Press “New macro”, then “Record”.", "Press the keys you want, then stop the recording.",
                                           "Open the Buttons page of your mouse and give the macro to a button."), 1):
                card.append(box(label(str(number), "stage-number", xalign=.5), label(text, "row-title", wrap=True), spacing=12))
            self.right.append(card)
            return
        macro = self.macro
        card = Card("Macro")
        self.entry = Gtk.Entry(text=macro["name"], max_length=40, hexpand=True)
        self.entry.add_css_class("number")
        self.entry.update_property([Gtk.AccessibleProperty.LABEL], ["Name"])
        self.entry.connect("changed", lambda e: self._save(name=e.get_text().strip() or "Macro"))
        self.delete = Gtk.Button(label="Delete macro")
        self.delete.add_css_class("ghost")
        self.delete.connect("clicked", lambda *_: self._delete())
        card.append(box(self.entry, self.delete, spacing=8))
        used = used_by(macro["id"])
        card.append(label("Used by: " + "; ".join(used) if used else "No button plays it yet. Choose it on the Buttons page of your mouse.", "hint", wrap=True))
        self.recorder = Recorder(self._recorded, "Record again" if macro["steps"] else "Record")
        card.append(self.recorder)
        card.append(label("Recording again replaces the steps below." if macro["steps"] else
                          "Don't record passwords. Macros are saved as readable text on this computer.", "hint", wrap=True))
        self.right.append(card)
        if macro["steps"]:
            self.steps_card = box(vertical=True)
            self.right.append(self.steps_card)
            self._show_steps()

    def _recorded(self, steps):
        self.step = None
        self._save(steps=steps)
        self._details()

    def _show_steps(self):
        clear(self.steps_card)
        macro, fixed = self.macro, self.macro["fixed"]
        card = Card("Steps")
        card.append(Timeline(macro))
        chips = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, column_spacing=4, row_spacing=4, max_children_per_line=30)
        self.chips = {}
        for i, (kind, value) in enumerate(macro["steps"]):
            if kind == "wait" and fixed is not None:
                continue
            text = f"{value} ms" if kind == "wait" else ("↓ " if kind == "down" else "↑ ") + step_name(self.get_display(), value)
            chip = self.chips[i] = Gtk.Button(label=text)
            chip.add_css_class("chip")
            chip.add_css_class(kind)
            if i == self.step:
                chip.add_css_class("active")
            chip.connect("clicked", lambda _b, n=i: self._choose_step(n))
            chips.append(chip)
            chip.get_parent().set_focusable(False)
        card.append(chips)
        if self.step in self.chips:
            card.append(self._step_row(*macro["steps"][self.step]))
        else:
            card.append(label("↓ goes down, ↑ comes up. Click on a step to change it.", "hint"))
        card.append(Gtk.Separator())
        card.append(label("Pauses between the steps", "row-title"))
        kinds = Segmented([("recorded", "As recorded"), ("fixed", "Always the same")], self._pick_pauses, columns=2)
        kinds.select("recorded" if fixed is None else "fixed")
        card.append(kinds)
        if fixed is not None:
            card.append(self._time_row("Pause", fixed, macros.FIXED[0], macros.FIXED[1], lambda v: self._save(fixed=v)))
        self.steps_card.append(card)

    @staticmethod
    def _time_row(text, value, low, high, on_change, *more):
        title = label(text, "row-title")
        title.set_hexpand(True)
        spin = Gtk.SpinButton.new_with_range(low, high, 10)
        spin.set_value(value)
        spin.connect("value-changed", lambda s: on_change(s.get_value_as_int()))
        return box(title, spin, label("ms", "hint"), *more, spacing=8)

    def _step_row(self, kind, value):
        remove = Gtk.Button(label="Remove")
        remove.add_css_class("ghost")
        remove.connect("clicked", lambda *_: self._remove_step())
        if kind == "wait":
            return self._time_row("Pause", value, 1, macros.MAX_WAIT, self._change_wait, remove)
        text = label(step_name(self.get_display(), value) + (" goes down" if kind == "down" else " comes up"), "row-title")
        text.set_hexpand(True)
        remove.set_tooltip_text("Takes out the press and its release")
        return box(text, remove, spacing=8)

    def _choose_step(self, number):
        self.step = None if number == self.step else number
        self._show_steps()

    def _change_wait(self, value):
        steps = [list(s) for s in self.macro["steps"]]
        steps[self.step] = ["wait", value]
        self._save(steps=steps)
        self.chips[self.step].set_label(f"{value} ms")

    def _remove_step(self):
        steps, self.step = macros.without(self.macro["steps"], self.step), None
        self._save(steps=steps)
        self._show_steps() if steps else self._details()

    def _pick_pauses(self, kind):
        self.step = None
        self._save(fixed=macros.FIXED[2] if kind == "fixed" else None)
        self._show_steps()

    def _delete(self):
        if self.delete.get_label() == "Delete macro" and (self.macro["steps"] or used_by(self.chosen)):
            self.delete.set_label("Really delete it?")
            return
        self.backend.delete_macro(self.chosen)
        self.macros = [m for m in self.macros if m["id"] != self.chosen]
        self.refresh()
