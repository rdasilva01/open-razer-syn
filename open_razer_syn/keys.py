"""Everything that listens to keys: choosing a shortcut and recording a macro. Only while the app is in front."""
import time

from gi.repository import Gdk, Gtk

from . import buttons, macros
from .widgets import box, label

MODIFIERS = {29: "Ctrl", 97: "Ctrl", 42: "Shift", 54: "Shift", 56: "Alt", 100: "AltGr", 125: "Super", 126: "Super"}
KEY_NAMES = {"Return": "Enter", "Escape": "Esc", "BackSpace": "Backspace", "space": "Space", "Page_Up": "Page up",
             "Page_Down": "Page down", "Caps_Lock": "Caps lock", "ISO_Left_Tab": "Tab"}


def key_name(display, code):
    """What is printed on a key, for the keyboard layout in use."""
    if code in MODIFIERS:
        return MODIFIERS[code]
    found, keys, values = display.map_keycode(code + 8)
    value = next((v for k, v in zip(keys, values) if k.group == 0 and k.level == 0), 0) if found else 0
    text = chr(Gdk.keyval_to_unicode(value) or 0)
    if text.isprintable() and not text.isspace():
        return text.upper()
    name = Gdk.keyval_name(value) or f"Key {code}"
    return KEY_NAMES.get(name, name.replace("_", " "))


def step_name(display, code):
    return buttons.CLICKS[buttons.CLICK_CODES[code]] if code in buttons.CLICK_CODES else key_name(display, code)


class KeyGrab:
    """Gets all keys, also Super and Alt + Tab, until it is closed or another window comes to the front."""
    QUESTION = 1  # s; on Wayland, GNOME may ask first if this app is allowed to do that

    def __init__(self, window, pressed, released, lost):
        start = time.monotonic()
        self.window, self.keys = window, Gtk.EventControllerKey(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        self.keys.connect("key-pressed", lambda c, _value, code, _state: pressed(code - 8, c.get_current_event_time()) or True)
        self.keys.connect("key-released", lambda c, _value, code, _state: released(code - 8, c.get_current_event_time()))
        window.add_controller(self.keys)
        window.get_surface().inhibit_system_shortcuts(None)
        self.active = window.connect("notify::is-active", lambda w, _: w.is_active() or time.monotonic() - start < self.QUESTION or lost())

    def close(self):
        self.window.remove_controller(self.keys)
        self.window.disconnect(self.active)
        if self.window.get_surface():
            self.window.get_surface().restore_system_shortcuts()


class KeyPicker(Gtk.Button):
    """Click it, then press a key or a shortcut."""

    def __init__(self, on_keys):
        super().__init__()
        self.add_css_class("ghost")
        self.on_keys, self.held, self.grab = on_keys, [], None
        self.connect("clicked", lambda *_: self.stop() if self.grab else self.start())
        self.connect("unmap", lambda *_: self.stop())
        self.stop()

    def start(self):
        self.held, self.grab = [], KeyGrab(self.get_root(), self.pressed, self.released, self.stop)
        self.add_css_class("listening")
        self.set_label("Press a key or shortcut now")

    def stop(self):
        if self.grab:
            self.grab.close()
        self.grab = None
        self.remove_css_class("listening")
        self.set_label("Choose a key or shortcut")

    def pressed(self, code, _time=0):
        if code in MODIFIERS:
            if code not in self.held:
                self.held.append(code)
            self.set_label(" + ".join([MODIFIERS[c] for c in self.held] + ["…"]))
        elif 0 < code <= buttons.MAX_KEY:
            self._done(self.held + [code])

    def released(self, code, _time=0):
        if code in self.held:  # only Ctrl, Shift or the like
            self._done(self.held)

    def _done(self, keys):
        self.stop()
        self.on_keys(keys, " + ".join(key_name(self.get_display(), code) for code in keys))


class Recorder(Gtk.Box):
    """Records keys, and clicks on its field, with the time between them."""
    BUTTONS = {1: 0x110, 2: 0x112, 3: 0x111, 8: 0x113, 9: 0x114}  # how GTK counts mouse buttons
    SHOWN = 7

    def __init__(self, on_done, text):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.on_done, self.text, self.grab, self.steps, self.down, self.last = on_done, text, None, [], [], None
        self.big = label("", "big-number", xalign=.5, wrap=True)
        self.small = label("", "hint", xalign=.5, wrap=True)
        self.small.set_justify(Gtk.Justification.CENTER)
        self.pad = box(self.big, self.small, vertical=True, spacing=6, classes=("pad", "listening"))
        self.big.set_vexpand(True)
        self.pad.set_vexpand(False)
        clicks = Gtk.EventControllerLegacy()
        clicks.connect("event", self._clicked)
        self.pad.add_controller(clicks)
        self.button = Gtk.Button()
        self.button.connect("clicked", lambda *_: self.stop() if self.grab else self.start())
        self.connect("unmap", lambda *_: self.stop())
        self.append(self.pad)
        self.append(self.button)
        self._show()

    def _show(self):
        self.pad.set_visible(bool(self.grab))
        self.button.set_label("Stop recording" if self.grab else self.text)
        self.button.set_css_classes(["stop"] if self.grab else ["primary"])
        names = [step_name(self.get_display(), value) for kind, value in self.steps if kind == "down"]
        self.big.set_text(" · ".join((["…"] if len(names) > self.SHOWN else []) + names[-self.SHOWN:]) or "Recording")
        self.small.set_text("Press your keys now. Clicks count inside this field.")

    def start(self):
        self.steps, self.down, self.last = [], [], None
        self.grab = KeyGrab(self.get_root(), self.pressed, self.released, self.stop)
        self._show()

    def stop(self):
        if self.grab:
            self.grab.close()
            self.grab = None
            self._show()
            steps = macros.clean_steps(self.steps)
            if steps:
                self.on_done(steps)

    def _add(self, kind, code, time):
        if self.last is not None and time > self.last:
            self.steps.append(["wait", time - self.last])
        self.last = time
        self.steps.append([kind, code])
        self._show()

    def pressed(self, code, time):
        if code not in self.down and (0 < code <= buttons.MAX_KEY or code in buttons.CLICK_CODES):  # a held key repeats
            self.down.append(code)
            self._add("down", code, time)

    def released(self, code, time):
        if code in self.down:  # not one that was pressed before the recording started
            self.down.remove(code)
            self._add("up", code, time)

    def _clicked(self, controller, _event):
        event = controller.get_current_event()  # some versions of PyGObject pass None instead of the event
        kind = event.get_event_type() if event else None
        if self.grab and kind in (Gdk.EventType.BUTTON_PRESS, Gdk.EventType.BUTTON_RELEASE):
            if kind == Gdk.EventType.BUTTON_PRESS:
                # On X11, GTK still sends the first click after a side button to the place of that one.
                place = self._place(event)
                if place is not self.pad:
                    if place is self.button:
                        self.stop()
                    return False
            code = self.BUTTONS.get(event.get_button())
            if code:
                (self.pressed if kind == Gdk.EventType.BUTTON_PRESS else self.released)(code, event.get_time())
            return True
        return False

    def _place(self, event):
        """The part of this recorder that the pointer is on"""
        _, x, y = event.get_position()
        left, top = self.get_native().get_surface_transform()
        spot = self.get_root().pick(x - left, y - top, Gtk.PickFlags.DEFAULT)
        return next((part for part in (self.pad, self.button) if spot and (spot is part or spot.is_ancestor(part))), None)
