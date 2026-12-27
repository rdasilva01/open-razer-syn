"""Changes stages while the app constantly re-reads the mouse, to prove no change gets lost.

Must run against simulated devices (see README.md). It refuses to run on real ones.
"""
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.dont_write_bytecode = True
from open_razer_syn.__main__ import App  # noqa: E402  (sets the GTK version)
from gi.repository import Gio, GLib  # noqa: E402

ROUNDS = 60


def run_for(seconds):
    context, end = GLib.MainContext.default(), time.monotonic() + seconds
    while time.monotonic() < end:
        while context.pending():
            context.iteration(False)
        time.sleep(.001)


app = App(Gio.ApplicationFlags.NON_UNIQUE)
app.register()
app.activate()
window = app.get_active_window()
while not window.views:
    run_for(.05)
serial, view = next((s, v) for s, v in window.views.items() if v.state["stages"])
if not serial.startswith("XX"):
    sys.exit("This is a real device. Run this test against simulated ones only.")
window.open(serial)
window.is_active = lambda: True
for wait in (3, 5, 7):
    GLib.timeout_add(wait, window._live)  # normally once every 3 seconds
page, device = view.pages["Performance"], window.backend._devices[serial]
random.seed(1)
undone = 0
follow = page.live


def watched(values, changes):
    """Nothing else changes the simulated mouse, so a reading must never alter what is shown."""
    global undone
    before = page.active, [list(s) for s in page.stages]
    follow(values, changes)
    undone += before != (page.active, page.stages)


page.live = watched
wrong = 0
for _ in range(ROUNDS):
    if len(page.stages) < 5 and random.random() < .5:
        page._add_stage()
    elif len(page.stages) > 1:
        page._remove(random.randrange(len(page.stages)))
    else:
        page._activate(0)
    wanted = (page.active, [tuple(s) for s in page.stages])
    run_for(.26)
    while page.pending or window.backend.busy:
        run_for(.005)
    wrong += device.dpi_stages != wanted
print(f"{undone} of {ROUNDS} changes undone on screen, {wrong} wrong on the mouse")
sys.exit(undone + wrong > 0)
