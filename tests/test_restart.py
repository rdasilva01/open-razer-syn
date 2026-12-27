"""Changes settings in the app, crashes OpenRazer, starts it again and checks that they are back.

Must run against simulated devices (see README.md). It refuses to run on real ones.
"""
import glob
import os
import shlex
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.dont_write_bytecode = True
from open_razer_syn.__main__ import App  # noqa: E402  (sets the GTK version)
from gi.repository import Gio, GLib, Gtk  # noqa: E402
from open_razer_syn import backend, startup  # noqa: E402

AUTOSAVE = 11  # OpenRazer writes to disk every 10 seconds
RED = (255, 0, 0)
VIPER, BASILISK, BLACKWIDOW = "Razer Viper V3 Pro SE (Wireless)", "Razer Basilisk V3", "Razer BlackWidow V4"
SIMULATED = os.environ["W"] + "/test"


def run_for(seconds):
    context, end = GLib.MainContext.default(), time.monotonic() + seconds
    while time.monotonic() < end:
        while context.pending():
            context.iteration(False)
        time.sleep(.005)


def settle():
    run_for(.3)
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


def device(name):
    return next(d for d in window.backend._devices.values() if d.name == name)


def switches(widget):
    """All switches in a part of the window, from top to bottom."""
    found, child = [widget] if isinstance(widget, Gtk.Switch) else [], widget.get_first_child()
    while child:
        found += switches(child)
        child = child.get_next_sibling()
    return found


def sent_effects():
    """The lighting effects that reached the devices."""
    result = {}
    for file in glob.glob(f"{SIMULATED}/**/*matrix_effect_*", recursive=True):
        with open(file, "rb") as f:
            content = f.read()
        if content:
            result[file[len(SIMULATED):]] = content
    return result


def forget(names):
    """Empty the memory of the simulated devices."""
    for name in names:
        for file in glob.glob(f"{SIMULATED}/**/*{name}*", recursive=True):
            os.chmod(file, 0o660)
            open(file, "wb").close()


def wait_for_devices(count):
    end = time.monotonic() + 10
    while time.monotonic() < end and (len(window.views) != count or window.stack.get_visible_child_name() == "message"):
        run_for(.05)
    settle()


app = App(Gio.ApplicationFlags.NON_UNIQUE)
app.register()
app.activate()
window = app.get_active_window()
wait_for_devices(3)
serials = {v.state["name"]: serial for serial, v in window.views.items()}
if any(not serial.startswith("XX") for serial in serials.values()):
    sys.exit("These are real devices. Run this test against simulated ones only.")
with open(startup.path()) as f:
    config_before = f.read()
check("OpenRazer's own settings are the usual ones", ("restore_persistence = False" in config_before, window.manager["sync"], window.manager["screensaver"]), (True, True, True))

window.open("settings")
sync, screensaver = switches(window.stack.get_visible_child())
sync.set_active(False)
screensaver.set_active(False)
settle()
forget(["matrix_effect_"])
change = window.backend.change
change(serials[BLACKWIDOW], "effect", backend.set_effect, "", "wave", [], 2)
change(serials[BLACKWIDOW], "brightness", backend.set_brightness, "", 40)
change(serials[BASILISK], "effect", backend.set_effect, "logo", "static", [RED], None)
change(serials[VIPER], "rate", backend.set_poll_rate, 125)
settle()
check("no message about a problem", window.revealer.get_reveal_child(), False)
effects = sent_effects()
check("both effects reached their device", sorted(os.path.basename(f) for f in effects), ["logo_matrix_effect_static", "matrix_effect_wave"])
with open(startup.path()) as f:
    config = f.read()
wanted = config_before
for option in ("sync_effects_enabled = True", "devices_off_on_screensaver = True"):
    wanted = wanted.replace(option, option.replace("True", "False"))
wanted = wanted.replace("restore_persistence = False", "restore_persistence = True", 1)
check("only these three lines changed in OpenRazer's settings file", config.splitlines(), wanted.splitlines())
check("nothing else is left in its folder", os.listdir(os.path.dirname(startup.path())), ["razer.conf"])

run_for(AUTOSAVE)
os.kill(int(os.environ["SYN_DAEMON"]), signal.SIGKILL)
run_for(1)
check("OpenRazer has crashed", window.stack.get_visible_child_name(), "message")
forget(["matrix_effect_", "matrix_brightness", "poll_rate"])
daemon = subprocess.Popen(shlex.split(os.environ["SYN_START"]), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    window.backend.reload()
    wait_for_devices(3)
    after = sent_effects()
    check("the effects are back on the devices", {f: after.get(f) for f in effects}, effects)
    check("with the same colour", device(BASILISK).fx.misc.logo.colors[:3], bytes(RED))
    check("the brightness is back", round(device(BLACKWIDOW).brightness), 40)
    check("the polling rate is back", device(VIPER).poll_rate, 125)
    check("both switches are still off", (window.manager["sync"], window.manager["screensaver"]), (False, False))
    window.open("settings")
    check("and the app shows that", [s.get_active() for s in switches(window.stack.get_visible_child())], [False, False])

    os.chmod(os.path.dirname(startup.path()), 0o550)                # now the file can't be saved
    switches(window.stack.get_visible_child())[0].set_active(True)
    settle()
    check("a file that can't be saved is explained", (window.revealer.get_reveal_child(), "won't be kept after a restart" in window.toast.get_text()), (True, True))
    check("but the change still works", window.backend._manager.sync_effects, True)
finally:
    daemon.terminate()
print(f"\nAll {passed} checks passed")
