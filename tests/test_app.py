"""Clicks through the app like a person would and checks what OpenRazer received.

Must run against simulated devices (see README.md). It refuses to run on real ones.
"""
import configparser
import json
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.dont_write_bytecode = True
from open_razer_syn.__main__ import App  # noqa: E402  (sets the GTK version)
from gi.repository import Gio, GLib  # noqa: E402
from open_razer_syn.widgets import Picture  # noqa: E402

PROBE = """
import json
from openrazer.client import DeviceManager
print(json.dumps({d.name: {
    "serial": d.serial,
    "dpi": d.dpi if d.has("dpi") else None,
    "stages": d.dpi_stages if d.has("dpi_stages") else None,
    "rate": d.poll_rate if d.has("poll_rate") else None,
    "idle": d.get_idle_time() if d.has("idle_time") else None,
    "low": d.get_low_battery_threshold() if d.has("low_battery_threshold") else None,
    "scroll": d.scroll_mode if d.has("scroll_mode") else None,
    "effect": str(d.fx.effect) if d.has("lighting_static") else None,
    "colours": list(d.fx.colors) if d.has("lighting_static") else None,
    "brightness": d.brightness if d.has("brightness") else None,
    "logo": str(d.fx.misc.logo.effect) if d.fx.misc.logo else None,
} for d in DeviceManager().devices}))
"""
VIPER, BASILISK = "Razer Viper V3 Pro SE (Wireless)", "Razer Basilisk V3"


def probe():
    return json.loads(subprocess.run([sys.executable, "-c", PROBE], capture_output=True, text=True, check=True).stdout)


def run_for(seconds):
    context, end = GLib.MainContext.default(), time.monotonic() + seconds
    while time.monotonic() < end:
        while context.pending():
            context.iteration(False)
        time.sleep(.005)


def settle(window):
    run_for(.3)  # longer than the delay before a change is sent
    while window.backend.busy:
        run_for(.02)
    run_for(.1)


passed = 0


def check(what, got, wanted):
    global passed
    if got != wanted:
        sys.exit(f"FAILED: {what}\n  got    {got}\n  wanted {wanted}")
    passed += 1
    print("ok  ", what)


before = probe()
if any(not d["serial"].startswith("XX") for d in before.values()):
    sys.exit("These are real devices. Run this test against simulated ones only.")

app = App(Gio.ApplicationFlags.NON_UNIQUE)
app.register()
app.activate()
window = app.get_active_window()
deadline = time.monotonic() + 8
while not window.views and time.monotonic() < deadline:
    run_for(.05)
views = {v.state["name"]: v for v in window.views.values()}
check("all simulated devices are shown", sorted(views), sorted(before))
check("no Lighting tab for a mouse without lights", list(views[VIPER].pages), ["Performance", "Buttons", "Power", "Device"])
check("opening the app changed nothing", probe(), before)
check("every kind of device has a picture", {k: Picture.of(k).width > 200 for k in ("mouse", "keyboard", "keypad", "headset", "mousemat")},
      dict.fromkeys(("mouse", "keyboard", "keypad", "headset", "mousemat"), True))
check("unknown kinds get the general picture", Picture.of("accessory") is Picture.of("generic"), True)
check("only a device with lights glows by itself", (views[VIPER].pages["Performance"].art.lit, views[BASILISK].pages["Performance"].art.lit), (False, True))

page = views[VIPER].pages["Performance"]
window.open(views[VIPER].state["serial"])


def line(index, axis=0):
    row = page.rows.get_first_child()
    for _ in range(index):
        row = row.get_next_sibling()
    item = row.get_first_child().get_next_sibling().get_first_child()
    for _ in range(axis):
        item = item.get_next_sibling()
    return item


def saved():
    config = configparser.ConfigParser()
    config.read(os.environ["SYN_PERSISTENCE"])
    section = config[views[VIPER].state["serial"]]
    return int(section["dpi_x"]), int(section["poll_rate"])


entry = line(0).entry
entry.set_text("1234")
entry.emit("activate")
settle(window)
check("typing a DPI", probe()[VIPER]["stages"], [1, [[1234, 1234], [1500, 1500]]])
check("the active stage is also the current DPI", probe()[VIPER]["dpi"], [1234, 1234])

entry.set_text("99999999"[:5])
entry.emit("activate")
settle(window)
check("a DPI that is too high is limited", probe()[VIPER]["stages"][1][0], [35000, 35000])
entry.set_text("abc")
entry.emit("activate")
check("letters are rejected", entry.get_text(), "35000")
line(0).scale.set_value(0)
settle(window)
check("dragging the slider to the left end", probe()[VIPER]["stages"][1][0], [100, 100])

for value in (.1, .2, .3, .4):
    line(0).scale.set_value(value)
settle(window)
dragged = probe()[VIPER]["stages"][1][0][0]
check("slider values are multiples of 50", dragged % 50, 0)

page._activate(1)
settle(window)
check("switching stage", (probe()[VIPER]["stages"][0], probe()[VIPER]["dpi"]), (2, [1500, 1500]))
page._add_stage()
settle(window)
check("adding a stage", probe()[VIPER]["stages"], [2, [[dragged] * 2, [1500, 1500], [3000, 3000]]])
page._remove(0)
settle(window)
check("removing a stage keeps the same DPI", probe()[VIPER]["stages"], [1, [[1500, 1500], [3000, 3000]]])
check("and it stays the current DPI", probe()[VIPER]["dpi"], [1500, 1500])
page.split_row.switch.set_active(True)
run_for(.1)
line(0, 1).entry.set_text("900")
line(0, 1).entry.emit("activate")
settle(window)
check("separate X and Y", probe()[VIPER]["dpi"], [1500, 900])
page.split_row.switch.set_active(False)
settle(window)
check("X and Y together again", probe()[VIPER]["dpi"], [1500, 1500])
page.rate._buttons[1000].set_active(True)
settle(window)
check("polling rate", probe()[VIPER]["rate"], 1000)

power = views[VIPER].pages["Power"]
card = power.get_last_child().get_child().get_child().get_first_child()
card.get_last_child().get_first_child().set_value(3)
card.get_next_sibling().get_last_child().get_first_child().set_value(20)
settle(window)
check("sleep and low power", (probe()[VIPER]["idle"], probe()[VIPER]["low"]), (180, 20))

subprocess.run([sys.executable, "-c", "from openrazer.client import DeviceManager as D\n"
                f"[d for d in D().devices if d.name=={VIPER!r}][0].set_low_battery_threshold(30)"], check=True)
window.backend.reload()
settle(window)
views = {v.state["name"]: v for v in window.views.values()}
page = views[VIPER].pages["Performance"]
card = views[VIPER].pages["Power"].get_last_child().get_child().get_child().get_first_child().get_next_sibling()
row = card.get_last_child().get_prev_sibling()
check("a value the slider can't reach is shown as it is, with a note", (row.get_last_child().get_text(), card.get_last_child().has_css_class("notice")), ("30%", True))
check("and showing it does not change it", probe()[VIPER]["low"], 30)

light = views[BASILISK].pages["Lighting"]
light._pick_effect("static")
light._set_colour(light.choices[""], 0, (10, 20, 30))
settle(window)
result = probe()[BASILISK]
check("static colour", (result["effect"], result["colours"][:3]), ("static", [10, 20, 30]))
light._show_zone("logo")
light._pick_effect("spectrum")
settle(window)
check("a single light zone", (probe()[BASILISK]["logo"], probe()[BASILISK]["effect"]), ("spectrum", "static"))
views[BASILISK].pages["Performance"]
window.backend.method(views[BASILISK].state["serial"], "scroll_mode", "scroll_mode", 1)
settle(window)
check("scroll wheel mode", probe()[BASILISK]["scroll"], 1)

subprocess.run([sys.executable, "-c", "from openrazer.client import DeviceManager as D\n"
                f"d=[d for d in D().devices if d.name=={VIPER!r}][0]; d.dpi_stages=(2,[(700,700),(1600,1600)]); d.dpi=(1600,1600)"], check=True)
line(0).entry.grab_focus()
line(0).entry.set_text("12")
window.is_active = lambda: True
window._live()
settle(window)
check("a number being typed is left alone", line(0).entry.get_text(), "12")
line(0).entry.set_text(str(line(0).value))
window.is_active = lambda: True
window._live()
settle(window)
check("following a change made on the mouse", (page.active, page.stages, page.dpi_label.get_text()), (2, [[700, 700], [1600, 1600]], "1600 DPI"))

views[VIPER].open("Power")
window.backend.method(views[VIPER].state["serial"], "poll_rate", "poll_rate", 123)
settle(window)
settle(window)
viper = window.views[views[VIPER].state["serial"]]
check("a refused change shows a message", window.revealer.get_reveal_child(), True)
check("and the page shows the real values again, on the same tab",
      (viper is not views[VIPER], viper.stack.get_visible_child_name(), viper.state["poll_rate"]), (True, "Power", 1000))


class Asleep:
    """Stands in for a value that a sleeping mouse does not send."""
    def __get__(self, device, _type):
        raise RuntimeError("TimeoutError: [Errno 110] Connection timed out")


kind = type(window.backend._devices[viper.state["serial"]])
kind.battery_level = Asleep()
window.backend.reload()
settle(window)
sleeper = window.views[viper.state["serial"]]
check("a sleeping mouse is recognised", (sleeper.state["asleep"], list(sleeper.pages)), (True, []))
window._last_try = 0
window._moved()
settle(window)
check("it stays that way while it sleeps", window.views[viper.state["serial"]] is sleeper, True)
del kind.battery_level
window._last_try = 0
window._moved()
settle(window)
check("moving it brings everything back", list(window.views[viper.state["serial"]].pages), ["Performance", "Buttons", "Power", "Device"])
check("the other devices kept working", list(window.views[views[BASILISK].state["serial"]].pages), ["Performance", "Buttons", "Lighting", "Device"])
os.kill(int(os.environ["SYN_DAEMON"]), 15)
run_for(2)
check("OpenRazer stopping is explained", window.stack.get_visible_child_name(), "message")
check("DPI and polling rate are saved for the next login", saved(), (1600, 1000))
print(f"\nAll {passed} checks passed")
