"""Changes mouse buttons in the app, then lets the real helper run them on a pretend mouse.

Must run against simulated devices (see README.md). It refuses to run on real ones.
"""
import json
import os
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.dont_write_bytecode = True
from open_razer_syn.__main__ import App  # noqa: E402  (sets the GTK version)
from gi.repository import Gio, GLib, Gtk  # noqa: E402
from open_razer_syn import backend, buttons, helper, service  # noqa: E402
from open_razer_syn.pages import KeyPicker  # noqa: E402

if "SYN_SYSTEMCTL" not in os.environ:
    sys.exit("Run this test with tests/simulate.sh only.")
signal.alarm(40)
VIPER, CABLE = "1532:00DF", "1532:00DE"
LEFT, RIGHT, MIDDLE, BACK, FORWARD = 0x110, 0x111, 0x112, 0x113, 0x114
passed = 0


def check(what, got, wanted):
    global passed
    if got != wanted:
        sys.exit(f"FAILED: {what}\n  got    {got}\n  wanted {wanted}")
    passed += 1
    print("ok  ", what, flush=True)


def run_for(seconds):
    context, end = GLib.MainContext.default(), time.monotonic() + seconds
    while time.monotonic() < end:
        while context.pending():
            context.iteration(False)
        time.sleep(.005)


def settle():
    run_for(.05)
    while window.backend.busy:
        run_for(.02)
    run_for(.05)


def asked():
    """What the app told systemd since the last time."""
    log = os.environ["SYN_SYSTEMCTL"]
    text = open(log).read().splitlines() if os.path.exists(log) else []
    open(log, "w").close()
    return [line.removeprefix("--user ").replace(" " + service.BUTTONS.name, "") for line in text]


def tree(widget):
    yield widget
    child = widget.get_first_child()
    while child:
        yield from tree(child)
        child = child.get_next_sibling()


def click(text):
    next(w for w in tree(page.right) if isinstance(w, Gtk.ToggleButton) and w.get_label() == text).set_active(True)
    settle()


# --- the app -----------------------------------------------------------------
app = App(Gio.ApplicationFlags.NON_UNIQUE)
app.register()
app.activate()
window = app.get_active_window()
deadline = time.monotonic() + 8
while not window.views and time.monotonic() < deadline:
    run_for(.05)
view = next(v for v in window.views.values() if v.state["usb"] == VIPER)
if not view.state["serial"].startswith("XX"):
    sys.exit("These are real devices. Run this test against simulated ones only.")
page = view.pages["Buttons"]
settle()
check("nothing is started while every button is normal", (asked(), os.path.exists(service.BUTTONS.path)), ([], False))
check("the mouse is known by cable and without", backend.same_mouse(VIPER), [CABLE, VIPER])

page.choose("back")
click("Mouse click")
check("looking around changes nothing", buttons.load(), [])
click("Middle click")
check("a button can click like another one", buttons.of(VIPER), {"back": {"do": "mouse", "value": "middle"}})
check("it also counts by cable", buttons.of(CABLE), buttons.of(VIPER))
check("the helper is started", asked(), ["daemon-reload", "enable", "restart"])
check("the helper starts from this folder", f"WorkingDirectory={service.FOLDER}\n" in open(service.BUTTONS.path).read(), True)

page.choose("forward")
click("Keyboard")
picker = next(w for w in tree(page.right) if isinstance(w, KeyPicker))
picker.pressed(29)
check("the shortcut is shown while choosing", picker.get_label(), "Ctrl + …")
picker.pressed(46)
settle()
check("a shortcut is saved", buttons.of(VIPER)["forward"], {"do": "keys", "value": [29, 46], "label": "Ctrl + C"})
check("the page shows it", page.rows["forward"][1].get_text(), "Ctrl + C")
check("a running helper isn't restarted", asked(), ["is-active --quiet"])
picker = next(w for w in tree(page.right) if isinstance(w, KeyPicker))
picker.pressed(42)
picker.released(42)
settle()
check("Shift alone works too", buttons.of(VIPER)["forward"], {"do": "keys", "value": [42], "label": "Shift"})

page.choose("left")
click("Off")
check("the only left click can't be taken away", ("left" in buttons.of(VIPER), page.actions.get("left")), (False, None))
page.choose("right")
click("Mouse click")
click("Left click")
page.choose("left")
click("Mouse click")
click("Right click")
check("left and right can be swapped", [buttons.of(VIPER)[n]["value"] for n in ("left", "right")], ["right", "left"])
page.choose("right")
click("Normal")
check("... and not end up without a left click", buttons.of(VIPER)["right"]["value"], "left")
page.choose("middle")
click("Media")
click("Volume up")
check("media keys work", (buttons.of(VIPER)["middle"]["value"], page.kind("middle")), ([115], "media"))
page.reset.emit("clicked")
settle()
check("everything can be set back", (buttons.load(), page.reset.get_sensitive()), ([], False))
check("then the helper is removed", (asked()[-2:], os.path.exists(service.BUTTONS.path)), (["disable --now", "daemon-reload"], False))
buttons.save("A", [VIPER], {"back": {"do": "off"}})
buttons.save("B", ["1532:0099"], {"back": {"do": "off"}})
buttons.save("A", [VIPER], {})
check("another mouse keeps its buttons", [d["name"] for d in buttons.load()], ["B"])


# --- the helper --------------------------------------------------------------
class PretendMouse(helper.Mouse):
    """Has the kernel's table and only wakes the helper up for the codes it asked for."""
    plugged_in = {}

    def __init__(self, path, usb):
        self.path, self.usb, self.actions, self.held = path, usb, {}, {}
        self.fd, self.wire = os.pipe()
        os.set_blocking(self.fd, False)
        self.table = {number: code for _, _, number, code in buttons.BUTTONS}
        self.plugged_in[path] = self

    def _code(self, number):
        return self.table[number]

    def _set_code(self, number, code):
        self.table[number] = code

    def codes(self):
        return list(self.table.values())

    def push(self, name, *values):
        code = self.table[dict((b[0], b[2]) for b in buttons.BUTTONS)[name]]
        for value in values:
            if code >= helper.UNKNOWN:
                os.write(self.wire, helper.EVENT.pack(0, 0, helper.EV_KEY, code, value) + helper.EVENT.pack(0, 0, 0, 0, 0))


class PretendKeyboard(helper.Keyboard):
    allowed, sent = True, []

    def ready(self):
        return self.allowed

    def _send(self, key, value):
        self.sent.append((key, value))


def keys(steps=3):
    """The keys the helper pressed and released since the last time."""
    for _ in range(steps):
        runner.step(.02)
    sent = list(keyboard.sent)
    keyboard.sent.clear()
    return sent


def use(actions):
    buttons.save("Viper", [VIPER], actions)
    return keys()


present = {"/dev/input/event900": VIPER}
NORMAL = [LEFT, RIGHT, MIDDLE, FORWARD, BACK]
CTRL_C, CTRL_V = ({"do": "keys", "value": [29, k]} for k in (46, 47))
os.unlink(buttons.path())
keyboard = PretendKeyboard()
runner = helper.Helper(keyboard, find=lambda wanted: [(p, u) for p, u in present.items() if u in wanted], mouse=PretendMouse)
runner.apply()
check("a mouse without changes is left alone", PretendMouse.plugged_in, {})
use({"left": {"do": "mouse", "value": "right"}, "right": {"do": "mouse", "value": "left"}, "back": CTRL_C, "forward": CTRL_V, "middle": {"do": "off"}})
mouse = PretendMouse.plugged_in["/dev/input/event900"]
check("the kernel swaps clicks by itself", mouse.codes()[:2], [RIGHT, LEFT])
check("the others get codes nobody knows", mouse.codes()[2:], [0x2ea, 0x2eb, 0x2ec])
mouse.push("back", 1)
check("a shortcut goes down in order", keys(), [(29, 1), (46, 1)])
mouse.push("forward", 1)
check("a shared key isn't pressed twice", keys(), [(47, 1)])
mouse.push("back", 0)
check("... and stays down for the other button", keys(), [(46, 0)])
mouse.push("forward", 0)
check("... until that one is released", keys(), [(47, 0), (29, 0)])
mouse.push("middle", 1, 0)
check("a button that is off does nothing", keys(), [])
mouse.push("back", *[1, 0] * 50)
sent = keys(steps=6)
check("50 fast clicks all arrive", (len(sent), sent[:4]), (200, [(29, 1), (46, 1), (46, 0), (29, 0)]))
mouse.push("back", 1)
keys()
check("changing a button that is held lets go of its keys", use({"back": CTRL_V}), [(46, 0), (29, 0)])
check("buttons that are normal again work as usual", mouse.codes()[:4], NORMAL[:4])
mouse.push("back", 1)
keys()
os.close(mouse.wire)
check("unplugging a mouse lets go of its keys", (keys(), runner.mice), ([(47, 0), (29, 0)], {}))
runner.look_at = time.monotonic()  # as when Linux shows a new input device
runner.step(.02)
check("a mouse that is plugged in gets its buttons", runner.mice["/dev/input/event900"].codes()[4], 0x2ec)
with open(buttons.path(), "w") as file:
    file.write('{"devices": [{"usb": 5')
keys()
check("a damaged file means normal buttons", PretendMouse.plugged_in["/dev/input/event900"].codes(), NORMAL)
json.dump({"devices": [{"usb": [VIPER], "buttons": {"left": {"do": "off"}, "back": {"do": "keys", "value": [9999]}, "nose": {"do": "off"},
                                                    "forward": {"do": "off"}}}]}, open(buttons.path(), "w"))
check("wrong entries are left out, others are used", buttons.of(VIPER), {"forward": {"do": "off"}})
keyboard.allowed = False
use({"back": CTRL_C, "forward": {"do": "mouse", "value": "middle"}})
mouse = PretendMouse.plugged_in["/dev/input/event900"]
check("without a virtual keyboard those buttons stay normal", mouse.codes(), [LEFT, RIGHT, MIDDLE, MIDDLE, BACK])
keyboard.allowed = True
runner.look_at = time.monotonic()
runner.step(.02)
check("... until it is allowed", mouse.codes()[4], 0x2ec)


# --- DPI, with the simulated OpenRazer ----------------------------------------
def stage():
    text = subprocess.run([sys.executable, "-c", "from openrazer.client import DeviceManager\n"
                           "print(next(d for d in DeviceManager().devices if d.has('dpi_stages')).dpi_stages)"], capture_output=True, text=True).stdout
    return eval(text)


def press(name, times=1):
    mouse.push(name, *[1, 0] * times)
    keys()
    time.sleep(.6)
    return stage()[0]


view.backend.change(view.state["serial"], "stages", backend.set_stages, 1, [(400, 400), (800, 800), (1600, 1600)])
settle()
use({"back": {"do": "dpi", "value": "down"}, "forward": {"do": "dpi", "value": "up"}, "middle": {"do": "dpi", "value": "cycle"}})
check("a button goes to the next DPI stage", press("forward"), 2)
check("it stops at the last stage", press("forward", 3), 3)
check("starting over works", press("middle"), 1)
check("it stops at the first stage", press("back"), 1)
check("the stages themselves stay the same", stage()[1], [(400, 400), (800, 800), (1600, 1600)])
mouse.push("back", 1)
keys()
runner.stop()
check("stopping puts every button back", mouse.codes(), NORMAL)
print(f"All {passed} checks passed.", flush=True)
os._exit(0)
