"""Uses the purple pages for a headset and a microphone that OpenRazer doesn't support, with pretend sound devices.

Must run with tests/simulate.sh (see README.md), so that no real sound device is touched.
"""
import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.dont_write_bytecode = True
if "SYN_SOUND" not in os.environ:
    sys.exit("Run this test with tests/simulate.sh only.")
from open_razer_syn.__main__ import App, purple_too  # noqa: E402  (sets the GTK version)
from gi.repository import Gio, GLib, Gtk  # noqa: E402
from open_razer_syn import barracuda, sound  # noqa: E402
from pretend_sound import device, save  # noqa: E402

signal.alarm(50)
FILE = os.environ["SYN_SOUND"]
HEADSET, MIC = device(50, "1532:0550", "Razer Barracuda X 2.4", 65, 80), device(60, "1532:056A", "Razer Seiren V3 Mini", None, 90)
KRAKEN = device(70, "1532:0520", "Razer Kraken Tournament Edition", 50, 50)   # OpenRazer supports this one
OTHER = device(80, "046D:0A87", "Another headset", 50, 50)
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
        time.sleep(.004)


def look():
    """What the app does every two seconds while it is in front."""
    window.sound_backend.reload()
    run_for(.1)
    while window.sound_backend.busy:
        run_for(.02)
    run_for(.1)


def log():
    lines = open(FILE + ".log").read().splitlines() if os.path.exists(FILE + ".log") else []
    open(FILE + ".log", "w").close()
    return lines


def press(view, text):
    def tree(widget):
        yield widget
        child = widget.get_first_child()
        while child:
            yield from tree(child)
            child = child.get_next_sibling()
    next(w for w in tree(view) if isinstance(w, Gtk.Button) and w.get_label() == text).emit("clicked")


# --- the battery: a pretend headset that counts how often it is asked ---------------
receiver, asked, answer = os.path.join(os.environ["XDG_RUNTIME_DIR"], "receiver"), [], {"percent": 60, "charging": False}
open(receiver, "w").close()
barracuda._receiver = lambda: receiver


def ask(path):
    asked.append(path)
    if answer is None:
        raise TimeoutError("no answer")
    return dict(answer)


barracuda._ask = ask
barracuda.refresh()
check("a receiver that was just plugged in is left alone", asked, [])
barracuda.SETTLE = 0

# --- the dashboard and the pages ------------------------------------------------------
save(HEADSET + MIC + KRAKEN + OTHER)
app = App(Gio.ApplicationFlags.NON_UNIQUE)
app.register()
app.activate()
window = app.get_active_window()
deadline = time.monotonic() + 8
while not (window.views and window.sound_views) and time.monotonic() < deadline:
    run_for(.05)
look()
views = {view.name: view for view in window.sound_views.values()}
check("only Razer devices without OpenRazer support get a purple page", sorted(views), ["Barracuda X", "Seiren V3 Mini"])
check("they are in the bar next to the others", (set(window.sound_views) < set(window.buttons), len(window.sound_views)), (True, 2))
check("a headset and a microphone are told apart", [views[n].state["type"] for n in sorted(views)], ["headset", "microphone"])
headset, mic = views["Barracuda X"], views["Seiren V3 Mini"]
check("the dashboard comes first", (window.current, window.has_css_class("purple")), ("home", False))
window.open("card.50")
check("the headset page is purple", window.has_css_class("purple"), True)
check("the microphone has no volume for listening and no battery", (mic.volume, mic.dial), (None, None))
rules = purple_too(".a, .b:hover { color: @green; }\n.c { color: red; }")
check("every green rule has a purple one", rules.split("}")[-2].strip(), ".purple .a, .purple .b:hover { color: @purple;")

# --- volume -----------------------------------------------------------------------------
check("the page shows the volumes", (headset.volume.value.get_text(), headset.input.value.get_text(), mic.input.value.get_text()), ("65%", "80%", "90%"))
log()
headset.volume.scale.set_value(40)
run_for(.2)
check("the slider changes the volume", log(), ["wpctl set-volume 51 0.40"])
for value in range(41, 60):
    headset.volume.scale.set_value(value)
    run_for(.008)
run_for(.2)
lines = log()
check("moving it only sends some values, and the last one", (len(lines) < 8, lines[-1]), (True, "wpctl set-volume 51 0.59"))
look()
check("it stays where you put it", headset.volume.value.get_text(), "59%")
headset.input.mute.switch.set_active(True)
run_for(.2)
check("muting the microphone works", log(), ["wpctl set-mute 52 1"])
headset.volume.touched = headset.input.touched = 0
save(device(50, "1532:0550", "Razer Barracuda X 2.4", 20, 80) + MIC)
look()
check("changes from the volume keys are followed", (headset.volume.value.get_text(), round(headset.volume.scale.get_value())), ("20%", 20))
check("... also for mute, without sending it back", (headset.input.mute.switch.get_active(), log()), (False, []))

# --- tests ------------------------------------------------------------------------------
for text, left, right in (("Left", True, False), ("Right", False, True), ("Both", True, True)):
    press(headset, text)
    run_for(.35)
    line = log()[-1]
    peaks = eval(line.split(" peaks ")[1].split(" file ")[0])
    check(f"the test sound for {text.lower()} is right", ("--target 1051" in line, [p > 1000 for p in peaks]), (True, [left, right]))
    check("... and quiet", max(peaks) < 32768 * .25, True)
window.open("card.60")
mic.record_button.emit("clicked")
run_for(.3)
check("the level moves while recording", (mic.meter.get_value() > .5, mic.record_button.get_label()), (True, "Stop"))
run_for(2.2)
check("a recording can be listened to", (mic.listen_button.get_sensitive(), mic.heard.get_text()), (True, "That sounded fine. Press Listen to hear it."))
check("it is 5 seconds long", len(mic.recording[0]), sound.SECONDS * sound.RATE * 2)
log()
mic.listen_button.emit("clicked")
run_for(.4)
line = log()[0]
check("it plays on the usual loudspeaker", ("--target" in line, eval(line.split(" peaks ")[1].split(" file ")[0])[0] > 9000), (False, True))
check("nothing stays behind", [n for n in os.listdir(os.environ["XDG_RUNTIME_DIR"]) if n.endswith(".wav")], [])
for loud, text in ((0, "Nothing was recorded"), (.003, "That was very quiet"), (1, "That was too loud")):
    open(FILE + ".loud", "w").write(str(loud))
    mic.record_button.emit("clicked")
    run_for(2.5)
    check(f"it says: {text}", mic.heard.get_text().startswith(text), True)
mic.record_button.emit("clicked")
run_for(.4)
process = mic.test._process
window.open("home")
run_for(.5)
check("leaving the page stops the recording", (process.poll() is not None, mic.record_button.get_label()), (True, "Record"))

# --- battery ----------------------------------------------------------------------------
check("the headset was asked once, however often the app looked", len(asked), 1)
check("the page shows the battery", (headset.dial.level.get_text(), headset.dial.status.get_text()), ("60%", "ON BATTERY"))


def later(seconds):
    barracuda._share({**barracuda.json.load(open(barracuda.SHARED)), "asked": time.time() - seconds})
    look()
    look()


later(barracuda.EVERY - 30)
check("it isn't asked again too early", len(asked), 1)
answer = {"percent": 17, "charging": True}
later(barracuda.EVERY + 1)
check("... but after 10 minutes", (len(asked), headset.dial.level.get_text(), headset.dial.status.get_text()), (2, "17%", "CHARGING"))
answer = None
later(barracuda.EVERY + 1)
check("a headset that is off is shown as such", (len(asked), headset.dial.level.get_text(), "off or didn't answer" in headset.checked.get_text()), (3, "–", True))
barracuda._share({"asked": time.time() - 100, "percent": 44, "charging": False})
look()
check("an answer another program got is used", (len(asked), headset.dial.level.get_text()), (3, "44%"))
open(barracuda.SHARED, "w").write("{broken")
answer = {"percent": 50, "charging": None}
look()
look()
check("a damaged file is replaced", (len(asked), headset.dial.level.get_text()), (4, "50%"))

# --- plugging in and out ------------------------------------------------------------------
save(HEADSET)
look()
check("an unplugged microphone disappears", ([v.name for v in window.sound_views.values()], [k for k in window.buttons if k in window.sound_views] == list(window.sound_views)), (["Barracuda X"], True))
check("the other page is still the same one", next(iter(window.sound_views.values())) is headset, True)
save(HEADSET + MIC)
look()
check("it comes back when it is plugged in", len(window.sound_views), 2)
window.show_problem("daemon", "")
check("without OpenRazer the message is green again", window.has_css_class("purple"), False)
window.backend.reload()
run_for(1.2)
check("... and everything comes back with it", (len(window.sound_views), set(window.sound_views) < set(window.buttons)), (2, True))
log()
sound.set_volume(51, 30)
try:
    sound.set_volume(999, 30)
    problem = None
except RuntimeError as error:
    problem = str(error)
check("a problem is passed on", problem, "Object '999' not found")
os.environ["PATH"] = "/nowhere"
check("without PipeWire there are just no purple pages", sound.find(), [])
print(f"All {passed} checks passed.", flush=True)
os._exit(0)
