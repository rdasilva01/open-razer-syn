"""The simple purple page for a headset or microphone that OpenRazer doesn't support."""
import time

from gi.repository import GLib, Gtk

from . import barracuda, sound
from .widgets import PURPLE, BatteryDial, Card, DeviceArt, SwitchRow, box, clear, label, set_quietly, slider

KINDS = {"headset": "Headset", "microphone": "Microphone", "speaker": "Speaker"}
APPLY_DELAY = 60   # ms; a volume should follow the slider at once
HOLD = 2.5         # s after a change during which older values from the sound system are ignored


def sound_name(name):
    """'Razer Barracuda X 2.4' -> 'Barracuda X'; the 2.4 stands for its wireless receiver"""
    return name.removeprefix("Razer ").removesuffix(" 2.4")


class VolumeCard(Card):
    """Volume and mute of one output or input."""

    def __init__(self, title, hint, mute_text, backend, node):
        super().__init__(title, hint)
        self.backend, self.node, self.touched, self.timer = backend, node, 0, 0
        self.scale = slider(0, 100, 1, self._slid)
        self.scale.update_property([Gtk.AccessibleProperty.LABEL], [title])
        self.value = label("", "value", xalign=1)
        self.mute = SwitchRow(mute_text, None, node["mute"], self._muted)
        self.append(box(self.scale, self.value, spacing=12))
        self.append(Gtk.Separator())
        self.append(self.mute)
        self._show(node)

    def _show(self, node):
        set_quietly(self.scale, min(node["volume"], 100))
        self.value.set_text(f"{node['volume']}%")

    def _slid(self, percent):
        self.touched = time.monotonic()
        self.value.set_text(f"{round(percent)}%")
        if not self.timer:
            self.timer = GLib.timeout_add(APPLY_DELAY, self._apply)

    def _apply(self):
        self.timer = 0
        self.backend.change(("volume", self.node["id"]), sound.set_volume, self.node["id"], round(self.scale.get_value()))
        return False

    def _muted(self, mute):
        if mute != self.node["mute"]:
            self.touched, self.node["mute"] = time.monotonic(), mute
            self.backend.change(("mute", self.node["id"]), sound.set_mute, self.node["id"], mute)

    def live(self, node):
        """Follow changes made somewhere else, such as with the volume keys."""
        if time.monotonic() - self.touched < HOLD:
            self.node["id"], self.node["serial"] = node["id"], node["serial"]
            return
        self.node = node
        self._show(node)
        self.mute.switch.set_active(node["mute"])


class SoundView(Gtk.Box):
    def __init__(self, backend, state):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.backend, self.state, self.name = backend, state, sound_name(state["name"])
        self.test, self.recording = sound.Test(), None
        self.connect("unmap", lambda *_: self.test.stop())
        kind, has_battery = KINDS[state["type"]], state["usb"] == barracuda.USB
        works = "its volume" + (", a test and its battery" if has_battery else " and a test")
        sign = label("!", "warning-sign", xalign=.5)
        sign.set_valign(Gtk.Align.CENTER)
        self.append(box(sign, label("Not supported by OpenRazer", "banner-title"),
                        label(f"This {kind.lower()} only has simple controls here: {works}.", "hint"), spacing=12, classes=("banner",)))

        left, right = box(vertical=True, spacing=16), box(vertical=True, spacing=16)
        self.volume = self.input = self.dial = None
        if state["output"]:
            self.volume = VolumeCard("Volume", "How loud you hear everything.", "Mute", backend, state["output"])
            left.append(self.volume)
            left.append(self._sound_card())
        if state["input"]:
            self.input = VolumeCard("Microphone", "How loud others hear you.", "Mute the microphone", backend, state["input"])
            left.append(self.input)
        if has_battery:
            right.append(self._battery_card())
        if state["input"]:
            right.append(self._record_card())

        self.art = DeviceArt(state["type"], width=250, height=330)
        self.art.set_colours([PURPLE])
        middle = box(self.art, vertical=True)
        middle.set_hexpand(True)
        page = box(spacing=24, classes=("page",))
        page.set_vexpand(True)
        for column, width in ((left, 380), (middle, 250), (right, 360)):
            page.append(column if column is middle else
                        Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=column, width_request=width))
        self.append(page)
        bar = Gtk.CenterBox()
        bar.add_css_class("statusbar")
        bar.set_start_widget(box(label("●", "dot"), label(self.name, "status-name"), label(kind.upper(), "caption"), spacing=10))
        self.battery = label("", "status-name")
        bar.set_end_widget(self.battery)
        self.append(bar)
        self.show(state)

    # -- cards ----------------------------------------------------------------------
    def _battery_card(self):
        card = Card("Battery")
        self.dial = BatteryDial(size=170, accent=PURPLE)
        self.level, self.charge = label("", "dial-number", xalign=.5), label("", "caption", xalign=.5)
        middle = box(self.level, self.charge, vertical=True)
        middle.set_valign(Gtk.Align.CENTER)
        overlay = Gtk.Overlay(child=self.dial)
        overlay.add_overlay(middle)
        self.checked = label("", "hint", xalign=.5, wrap=True)
        self.checked.set_justify(Gtk.Justification.CENTER)
        card.append(overlay)
        card.append(self.checked)
        return card

    def _sound_card(self):
        card = Card("Test the sound", "Plays a short, quiet sound.")
        buttons = box(spacing=6)
        buttons.set_homogeneous(True)
        for text, sides in (("Left", (True, False)), ("Both", (True, True)), ("Right", (False, True))):
            button = Gtk.Button(label=text)
            button.add_css_class("segment")
            button.connect("clicked", lambda _b, s=sides: self._play(sound.chime(*s), self.state["output"]["serial"]))
            buttons.append(button)
        card.append(buttons)
        return card

    def _record_card(self):
        card = Card("Test the microphone", f"Records {sound.SECONDS} seconds, then you can listen to it. The recording is never saved.")
        self.meter = Gtk.LevelBar(min_value=0, max_value=1)
        for offset in ("low", "high", "full"):
            self.meter.remove_offset_value(offset)
        self.record_button = Gtk.Button(label="Record")
        self.record_button.add_css_class("primary")
        self.record_button.connect("clicked", lambda *_: self._record())
        self.listen_button = Gtk.Button(label="Listen", sensitive=False)
        self.listen_button.add_css_class("ghost")
        self.listen_button.connect("clicked", lambda *_: self._play(self.recording, self.state["output"] and self.state["output"]["serial"]))
        self.heard = label("", "hint", wrap=True)
        buttons = box(self.record_button, self.listen_button, spacing=6)
        buttons.set_homogeneous(True)
        for widget in (self.meter, buttons, self.heard):
            card.append(widget)
        self.heard.set_visible(False)
        return card

    # -- tests ----------------------------------------------------------------------
    def _try(self, start):
        try:
            start()
        except (OSError, ValueError) as error:
            self.backend.on_error(f"The test didn't start: {error}")

    def _play(self, samples, target):
        self._try(lambda: self.test.play(samples, lambda *_: None, target))

    def _record(self):
        if self.record_button.get_label() == "Stop":
            self.test.stop()
            return
        self.recording, self.loudest = None, 0
        self._try(lambda: self.test.record(self.state["input"]["serial"], lambda *v: GLib.idle_add(self._recording, *v),
                                           lambda *v: GLib.idle_add(self._recorded, *v)))
        self.record_button.set_label("Stop")
        self.listen_button.set_sensitive(False)
        self._tell("Say something …")

    def _tell(self, text):
        self.heard.set_text(text)
        self.heard.set_visible(bool(text))

    def _recording(self, level, _part):
        self.loudest = max(self.loudest, level)
        self.meter.set_value(max(level, self.meter.get_value() - .06))  # falls slowly, so you can follow it
        return False

    def _recorded(self, recording, _finished):
        self.record_button.set_label("Record")
        self.meter.set_value(0)
        if len(recording[0]) < sound.RATE // 5:
            self._tell("")
            return False
        self.recording = recording
        self.listen_button.set_sensitive(True)
        if self.loudest == 0:
            self._tell("Nothing was recorded. Check the mute button on the device itself.")
        elif self.loudest < .35:
            self._tell("That was very quiet. Speak closer to the microphone or turn its volume up.")
        elif self.loudest > .985:
            self._tell("That was too loud in places. Turn the microphone volume down a little.")
        else:
            self._tell("That sounded fine. Press Listen to hear it.")
        return False

    # -- live values ------------------------------------------------------------------
    def show(self, state):
        """The newest values from the sound system."""
        self.state = state
        for card, node in ((self.volume, state["output"]), (self.input, state["input"])):
            if card and node:
                card.live(node)
        if self.dial:
            self._show_battery(state.get("battery"), state.get("battery_allowed", True))

    def _show_battery(self, battery, allowed):
        percent = battery["percent"] if battery else None
        self.dial.show_level(percent, bool(battery and battery["charging"]))
        self.level.set_text("–" if percent is None else f"{percent}%")
        self.charge.set_text("" if percent is None else "CHARGING" if battery["charging"] else "ON BATTERY")
        self.battery.set_text("" if percent is None else f"{percent}%" + (" · Charging" if battery["charging"] else ""))
        at = time.strftime("%H:%M", time.localtime(battery["asked"])) if battery else ""
        self.checked.set_text("Linux doesn't let this app ask the headset yet. The README says how to allow it." if not allowed and percent is None
                              else "Checking …" if not battery
                              else f"The headset is off or didn't answer at {at}." if percent is None
                              else f"Checked at {at}, about every 10 minutes.")
