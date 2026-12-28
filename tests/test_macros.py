"""Plays macros on a pretend mouse, then records and changes some in the app.

Must run with tests/simulate.sh and a simulated Viper V3 Pro SE (see README.md).
It has two parts, play and app. Name one to run only that; they can run at the same time.
"""
import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.dont_write_bytecode = True
if "SYN_SYSTEMCTL" not in os.environ:
    sys.exit("Run this test with tests/simulate.sh only.")
from open_razer_syn.__main__ import App  # noqa: E402  (sets the GTK version)
from gi.repository import Gdk, Gio, GLib, Graphene, Gtk  # noqa: E402
from open_razer_syn import buttons, helper, macros, macros_page, profiles  # noqa: E402
from pretend_mouse import PretendKeyboard, PretendMouse  # noqa: E402

signal.alarm(60)
VIPER, A, B, SHIFT, LEFT = "1532:00DF", 30, 48, 42, 0x110
passed = 0


def check(what, got, wanted):
    global passed
    if got != wanted:
        sys.exit(f"FAILED: {what}\n  got    {got}\n  wanted {wanted}")
    passed += 1
    print("ok  ", what, flush=True)


def test_play():
    class PretendScreen(helper.Screen):
        EVERY, answer = .05, False

        def _ask(self):
            return self.answer

    class Clock(PretendKeyboard):
        def _send(self, key, value):
            self.sent.append((key, value, time.monotonic()))

    keyboard, screen = Clock(), PretendScreen()
    present = {"/dev/input/event900": VIPER}
    runner = helper.Helper(keyboard, find=lambda wanted: [(p, u) for p, u in present.items() if u in wanted], mouse=PretendMouse, screen=screen)

    def play_for(seconds):
        """What came out in this time, as (key, value)"""
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            runner.step(max(end - time.monotonic(), 0))
        play_for.times = [t for *_, t in keyboard.sent]
        sent = [(key, value) for key, value, _ in keyboard.sent]
        keyboard.sent.clear()
        return sent

    def use(steps, play="once", fixed=None, **more):
        macros.save({"id": "m", "name": "Test", "steps": steps, "fixed": fixed})
        buttons.save("Viper", [VIPER], {"back": {"do": "macro", "value": "m", "play": play, **more}})
        play_for(.06)
        return PretendMouse.plugged_in["/dev/input/event900"]

    TAP_A = [["down", A], ["wait", 40], ["up", A]]
    ONE = [(A, 1), (A, 0)]
    mouse = use([["down", SHIFT], ["wait", 50], ["down", A], ["wait", 100], ["up", A], ["wait", 30], ["up", SHIFT]])
    mouse.push("back", 1, 0)
    check("a macro plays from start to end", play_for(.3), [(SHIFT, 1), (A, 1), (A, 0), (SHIFT, 0)])
    pauses = [round((b - a) * 1000) for a, b in zip(play_for.times, play_for.times[1:])]
    print("     pauses:", pauses, "ms, recorded: [50, 100, 30]")
    check("the pauses are as recorded", all(0 <= got - wanted <= 8 for got, wanted in zip(pauses, (50, 100, 30))), True)
    mouse.push("back", 1, 0, 1, 0)
    check("pressing again while it plays doesn't mix it up", play_for(.35), [(SHIFT, 1), (A, 1), (A, 0), (SHIFT, 0)])
    check("no virtual mouse without clicks", keyboard.clicks, False)

    use([["down", A], ["wait", 900], ["up", A], ["wait", 900], ["down", B], ["up", B]], fixed=20)
    mouse.push("back", 1, 0)
    sent = play_for(.2)
    pauses = [round((b - a) * 1000) for a, b in zip(play_for.times, play_for.times[1:])]
    check("equal pauses replace the recorded ones", (sent, all(20 <= p <= 28 for p in pauses)), (ONE + [(B, 1), (B, 0)], True))

    use([["down", LEFT], ["wait", 10], ["up", LEFT]], "times", times=3)
    check("clicks get a virtual mouse", keyboard.clicks, True)
    mouse.push("back", 1, 0)
    check("several times", play_for(.3), [(LEFT, 1), (LEFT, 0)] * 3)
    use(TAP_A, "times", times=50)
    mouse.push("back", 1, 0)
    play_for(.1)
    mouse.push("back", 1, 0)
    play_for(.05)
    check("... and pressing again stops it", (play_for(.2), keyboard.down[A], runner.players), ([], 0, {}))

    use(TAP_A, "hold")
    mouse.push("back", 1)
    sent = play_for(.33)
    check("while held it starts over", (sent[:4], 4 <= sent.count((A, 1)) <= 6), (ONE * 2, True))
    mouse.push("back", 0)
    play_for(.05)
    check("letting go stops it at once and lets go of the key", (play_for(.2), keyboard.down[A]), ([], 0))

    use(TAP_A, "toggle")
    mouse.push("back", 1, 0)
    check("on / off goes on after letting go", play_for(.3).count((A, 1)) >= 4, True)
    mouse.push("back", 1, 0)
    play_for(.05)
    check("... until the next press", (play_for(.2), keyboard.down[A]), ([], 0))

    mouse.push("back", 1, 0)
    play_for(.1)
    screen.answer = True
    play_for(.25)
    check("locking the screen stops it", (play_for(.2), keyboard.down[A], runner.players), ([], 0, {}))
    screen.answer = False
    mouse.push("back", 1, 0)
    check("after unlocking it works again", play_for(.2).count((A, 1)) >= 2, True)
    macros.save({"id": "m", "name": "Test", "steps": [["down", B], ["wait", 10], ["up", B]], "fixed": None})
    play_for(.05)
    check("changing a macro stops it", (play_for(.15), keyboard.down[A]), ([], 0))
    mouse.push("back", 1, 0)
    check("... and the next press plays the new one", play_for(.1)[:2], [(B, 1), (B, 0)])
    macros.delete("m")
    play_for(.05)
    check("without its macro a button works as usual", (runner.players, mouse.codes(), keyboard.down[B]), ({}, [0x110, 0x111, 0x112, 0x114, 0x113], 0))

    mouse = use([["down", A], ["wait", 60000], ["up", A]])
    mouse.push("back", 1, 0)
    play_for(.05)
    os.close(mouse.wire)
    check("unplugging the mouse in the middle lets go of the key", (play_for(.1), runner.players), ([(A, 0)], {}))
    runner.look_at = time.monotonic()
    play_for(.05)
    mouse = PretendMouse.plugged_in["/dev/input/event900"]
    mouse.push("back", 1, 0)
    play_for(.05)
    runner.stop()
    check("so does stopping the program", ([(k, v) for k, v, _ in keyboard.sent], mouse.codes()[4]), ([(A, 0)], 0x113))


def test_app():
    def run_for(seconds):
        context, end = GLib.MainContext.default(), time.monotonic() + seconds
        while time.monotonic() < end:
            while context.pending():
                context.iteration(False)
            time.sleep(.004)

    def settle():
        run_for(.08)
        while window.backend.busy:
            run_for(.02)
        run_for(.12)

    def tree(widget):
        yield widget
        child = widget.get_first_child()
        while child:
            yield from tree(child)
            child = child.get_next_sibling()

    def texts(where):
        return [w.get_text() for w in tree(where) if isinstance(w, Gtk.Label) and w.get_text()]

    def click(where, text):
        widget = next(w for w in tree(where) if isinstance(w, Gtk.Button) and (w.get_label() == text or text in texts(w)))
        widget.set_active(True) if isinstance(widget, Gtk.ToggleButton) else widget.emit("clicked")
        settle()

    check("odd steps are put right", macros.clean_steps([["wait", 50], ["up", A], ["down", A], ["down", A], ["wait", 5], ["wait", 7], ["down", 9999], ["down", B], ["up", A], ["wait", 90]]),
          [["down", A], ["wait", 12], ["down", B], ["up", A], ["up", B]])
    check("a press goes together with its release", macros.without([["down", A], ["wait", 10], ["down", B], ["wait", 20], ["up", A], ["wait", 30], ["up", B]], 4),
          [["down", B], ["wait", 50], ["up", B]])
    app = App(Gio.ApplicationFlags.NON_UNIQUE)
    app.register()
    app.activate()
    window = app.get_active_window()
    end = time.monotonic() + 8
    while not window.views and time.monotonic() < end:
        run_for(.05)
    settle()
    window.open("macros")
    page = window.macros_page
    check("at first there are no macros", (page.rows, "HOW IT WORKS" in texts(page)), ({}, True))
    click(page, "+  New macro")
    check("a new macro is empty", [(m["name"], m["steps"]) for m in macros.load()], [("Macro 1", [])])
    click(page.right, "Record")
    recorder = page.recorder
    check("the recording has a field for clicks", (recorder.pad.get_mapped(), recorder.button.get_label()), (True, "Stop recording"))
    recorder.released(A, 900)  # it was held when the recording started
    recorder.pressed(SHIFT, 1000)
    recorder.pressed(A, 1080)
    for repeat in range(1580, 1700, 30):  # a held key repeats
        recorder.pressed(A, repeat)
    check("the keys are shown while recording", recorder.big.get_text(), "Shift · A")
    window.show_devices(window.states, window.manager)
    check("a new device doesn't end the recording", (window.macros_page.recorder is recorder, bool(recorder.grab)), (True, True))
    recorder.released(A, 1700)
    recorder.pressed(LEFT, 1800)
    recorder.released(LEFT, 1850)
    recorder.button.emit("clicked")
    settle()
    made = macros.load()[0]
    check("the recording is saved with its pauses, and Shift comes up", made["steps"],
          [["down", SHIFT], ["wait", 80], ["down", A], ["wait", 620], ["up", A], ["wait", 100], ["down", LEFT], ["wait", 50], ["up", LEFT], ["up", SHIFT]])
    check("the page shows the steps", [c.get_label() for c in page.chips.values()],
          ["↓ Shift", "80 ms", "↓ A", "620 ms", "↑ A", "100 ms", "↓ Left click", "50 ms", "↑ Left click", "↑ Shift"])
    check("the list says how long it is", page.rows[made["id"]][2].get_text(), "3 presses · 850 ms")

    class Click:
        """A click that GTK sends to the field, wherever the pointer really is"""
        def __init__(self, kind, button, widget, at):
            self.values, self.widget = (kind, button, at), widget

        def get_position(self):
            ok, spot = self.widget.compute_point(window, Graphene.Point().init(20, 20))
            return ok, *(a + b for a, b in zip((spot.x, spot.y), window.get_surface_transform()))
        get_event_type, get_button, get_time = (lambda self, i=i: self.values[i] for i in range(3))
        get_current_event = lambda self: self  # noqa: E731

    page.recorder.start()
    run_for(.3)
    recorder = page.recorder
    for kind, at in ((Gdk.EventType.BUTTON_PRESS, 5000), (Gdk.EventType.BUTTON_RELEASE, 5070)):
        recorder._clicked(Click(kind, 8, recorder.pad, at), None)
    check("a click on the field is recorded", recorder.steps, [["down", 0x113], ["wait", 70], ["up", 0x113]])
    recorder.steps = []
    recorder._clicked(Click(Gdk.EventType.BUTTON_PRESS, 1, page.entry, 5200), None)
    check("a click somewhere else isn't", (recorder.steps, bool(recorder.grab)), ([], True))
    recorder._clicked(Click(Gdk.EventType.BUTTON_PRESS, 1, recorder.button, 5300), None)
    check("a click on Stop stops, even if it arrives at the field", (recorder.steps, recorder.grab), ([], None))
    click(page.right, "Record again")
    page.recorder.button.emit("clicked")
    settle()
    check("a recording without keys keeps the old one", macros.load()[0]["steps"], made["steps"])
    page.chips[3].emit("clicked")
    next(w for w in tree(page.right) if isinstance(w, Gtk.SpinButton)).set_value(200)
    settle()
    check("a pause can be changed", (macros.load()[0]["steps"][3], page.chips[3].get_label()), (["wait", 200], "200 ms"))
    page.chips[3].emit("clicked")
    page.chips[6].emit("clicked")
    click(page.right, "Remove")
    check("a step can be taken out", macros.load()[0]["steps"], [["down", SHIFT], ["wait", 80], ["down", A], ["wait", 200], ["up", A], ["wait", 150], ["up", SHIFT]])
    click(page.right, "Always the same")
    check("equal pauses hide the recorded ones", (macros.load()[0]["fixed"], [c.get_label() for c in page.chips.values()]), (50, ["↓ Shift", "↓ A", "↑ A", "↑ Shift"]))
    click(page.right, "As recorded")
    check("... which come back", (macros.load()[0]["fixed"], len(page.chips)), (None, 7))
    page.entry.set_text("Shift and A")
    settle()
    check("it gets a name", (macros.load()[0]["name"], page.rows[made["id"]][1].get_text()), ("Shift and A",) * 2)

    serial, view = next((s, v) for s, v in window.views.items() if v.state["usb"] == VIPER)
    if not serial.startswith("XX"):
        sys.exit("These are real devices. Run this test against simulated ones only.")
    window.open(serial)
    view.open("Buttons")
    side = view.pages["Buttons"]
    side.choose("back")
    click(side.right, "Macro")
    check("looking changes nothing", buttons.load(), [])
    click(side.right, "Shift and A")
    check("a button gets the macro", buttons.of(VIPER), {"back": {"do": "macro", "value": made["id"], "play": "once"}})
    check("the page shows it", side.rows["back"][1].get_text(), "Macro: Shift and A")
    click(side.right, "Several times")
    next(w for w in tree(side.right) if isinstance(w, Gtk.SpinButton)).set_value(5)
    run_for(.3)
    settle()
    check("it can play several times", buttons.of(VIPER)["back"], {"do": "macro", "value": made["id"], "play": "times", "times": 5})
    click(side.right, "While held")
    check("... or while the button is held", buttons.of(VIPER)["back"]["play"], "hold")
    click(side.right, "Change your macros")
    check("from there to the macro", (window.current, page.chosen, [t for t in texts(page.right) if t.startswith("Used by")]),
          ("macros", made["id"], ["Used by: Viper V3 Pro SE, rear side button"]))
    page.entry.set_text("Renamed")
    window.open(serial)
    check("a new name shows up at once", side.rows["back"][1].get_text(), "Macro: Renamed")
    settle()

    number = profiles.add({"name": "Pretend Game", "steam": "111"})
    profiles.store(number, next(iter(window.backend._devices.values())))
    check("a profile keeps the macro too", macros_page.used_by(made["id"])[1:], ["Viper V3 Pro SE, rear side button in Pretend Game"])
    window.open("macros")
    settle()
    click(page.right, "Delete macro")
    check("deleting asks first", (len(macros.load()), page.delete.get_label()), (1, "Really delete it?"))
    click(page.right, "Really delete it?")
    run_for(.5)
    settle()
    check("then its buttons are normal again, in profiles too",
          (macros.load(), buttons.load(), [d["settings"]["buttons"] for d in profiles.of(number)["devices"]]), ([], [], [{}]))
    check("... and the page knows", next(v for v in window.views.values() if v.state["usb"] == VIPER).pages["Buttons"].rows["back"][1].get_text(), "Back")
    with open(macros.path(), "w") as file:
        file.write("{ not finished")
    check("a damaged file doesn't stop the app", macros.load(), [])


for part in sys.argv[1:] or ["play", "app"]:
    print(f"--- {part}")
    {"play": test_play, "app": test_app}[part]()
print(f"All {passed} checks passed.", flush=True)
os._exit(0)
