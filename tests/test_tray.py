"""Plays the top bar for the battery icons, with a simulated mouse and a pretend headset.

Must run with tests/simulate.sh and one simulated Viper V3 Pro SE (see README.md), so that no real device is touched.
It has three parts, mouse, headset and app. Name one to run only that; they can run at the same time.
"""
import glob
import json
import math
import os
import signal
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.dont_write_bytecode = True
if "SYN_SYSTEMCTL" not in os.environ:
    sys.exit("Run this test with tests/simulate.sh only.")
from open_razer_syn.__main__ import App  # noqa: E402  (sets the GTK version)
from gi.repository import Gio, GLib  # noqa: E402
from open_razer_syn import barracuda, battery_icons, service, tray  # noqa: E402

signal.alarm(75)
PARTS = sys.argv[1:] or ["mouse", "headset", "app"]
RUN, MOUSE, HEADSET = os.environ["XDG_RUNTIME_DIR"], ["1532:00DE", "1532:00DF"], ["1532:0550"]
WATCHER = "org.kde.StatusNotifierWatcher"
# The real program, except that a "minute" takes 0.4 s and that it talks to a pretend headset: the receiver is a file,
# "answer" holds what the headset says, and every question is written down in "questions".
PROGRAM = f"""
import json, os, sys, time
sys.path.insert(0, {service.FOLDER!r}); sys.dont_write_bytecode = True
from open_razer_syn import barracuda, tray
run = {RUN!r} + "/"
def ask(receiver):
    open(run + "questions", "a").write("asked\\n"); print("asked at %.2f" % time.time(), flush=True); time.sleep(.3)
    answer = json.load(open(run + "answer")); open(run + "questions", "a").write("finished\\n")
    if answer is None: raise TimeoutError("off")
    return answer
barracuda._receiver = lambda: run + "receiver" if os.path.exists(run + "receiver") else None
barracuda._ask, barracuda.SETTLE = ask, 0
tray.Icon.seconds = property(lambda self: self.settings["minutes"] * .4)
tray.RETRY, tray.BY_HAND, tray.SETTLE, tray.FIRST_TRY = (1, 2, 3), 5, 1, .5
tray.main()
"""
passed, program, daemon = 0, None, None


def check(what, got, wanted):
    global passed
    if got != wanted:
        if program and program.poll() is None:
            program.kill()
        sys.exit(f"FAILED: {what}\n  got    {got}\n  wanted {wanted}\n--- the program said:\n" + (open(RUN + "/log").read() if program else ""))
    passed += 1
    print("ok  ", what, flush=True)


def run_for(seconds):
    context, end = GLib.MainContext.default(), time.monotonic() + seconds
    while time.monotonic() < end:
        while context.pending():
            context.iteration(False)
        time.sleep(.004)


def until(function, seconds=4):
    """Wait until function() is true."""
    end = time.monotonic() + seconds
    while not function() and time.monotonic() < end:
        run_for(.03)
    return bool(function())


# --- a pretend top bar --------------------------------------------------------------
bus, items, signals = Gio.bus_get_sync(Gio.BusType.SESSION), {}, []
bus.register_object("/StatusNotifierWatcher", Gio.DBusNodeInfo.new_for_xml(
    f'<node><interface name="{WATCHER}"><method name="RegisterStatusNotifierItem"><arg type="s" direction="in"/></method></interface></node>'
).interfaces[0], lambda _b, sender, _p, _i, _m, values, call: (items.__setitem__(values.unpack()[0], sender), call.return_value(None)), None, None)
bus.signal_subscribe(None, "org.kde.StatusNotifierItem", None, None, None, Gio.DBusSignalFlags.NONE,
                     lambda _b, _s, path, _i, name, _v: signals.append((path, name)))
menu_texts = []
bus.signal_subscribe(None, "com.canonical.dbusmenu", "ItemsPropertiesUpdated", None, None, Gio.DBusSignalFlags.NONE,
                     lambda _b, _s, _p, _i, _n, values: menu_texts.append(values.unpack()[0][0][1]["label"]))


def call(path, interface, method, values=None):
    result = bus.call_sync(items[path], path, interface, method, values, None, Gio.DBusCallFlags.NONE, 3000, None)
    return result.unpack()


def look(path):
    """What the top bar shows: None for a hidden icon, otherwise (label, title)"""
    everything = call(path, "org.freedesktop.DBus.Properties", "GetAll", GLib.Variant("(s)", ("org.kde.StatusNotifierItem",)))[0]
    if everything["Status"] != "Active":
        return None
    return everything["XAyatanaLabel"], everything["Title"]


def picture(path, size=24):
    pictures = call(path, "org.freedesktop.DBus.Properties", "Get", GLib.Variant("(ss)", ("org.kde.StatusNotifierItem", "IconPixmap")))[0]
    return next(bytes(data) for width, _height, data in pictures if width == size)


def menu(path):
    _revision, (_id, _own, entries) = call(path + "/menu", "com.canonical.dbusmenu", "GetLayout", GLib.Variant("(iias)", (0, -1, [])))
    return entries


def click(path, text):
    entry = next(number for number, own, _ in menu(path) if own["label"] == text)
    call(path + "/menu", "com.canonical.dbusmenu", "Event", GLib.Variant("(isvu)", (entry, "clicked", GLib.Variant("i", 0), 0)))


def call_menu_owner():
    items.update({path + "/menu": owner for path, owner in items.items() if not path.endswith("/menu")})


def mouse(level=None, charging=None):
    for name, value in (("charge_level", level and math.ceil(level * 2.55)), ("charge_status", charging)):
        if value is not None:
            for file in glob.glob(os.environ["W"] + "/test/*/" + name):
                os.chmod(file, 0o644)
                open(file, "w").write(str(value))


def headset(percent, charging=False):
    with open(RUN + "/answer.new", "w") as file:
        json.dump(percent if percent is None else {"percent": percent, "charging": charging}, file)
    os.replace(RUN + "/answer.new", RUN + "/answer")


def questions():
    return open(RUN + "/questions").read().split() if os.path.exists(RUN + "/questions") else []


def settings(name="mouse", show=True, design="symbol", minutes=5):
    battery_icons.save({"name": "Viper V3 Pro SE" if name == "mouse" else "Barracuda X", "type": name,
                        "usb": MOUSE if name == "mouse" else HEADSET, "show": show, "design": design, "minutes": minutes})


def start():
    global program
    items.clear()
    program = subprocess.Popen([sys.executable, "-c", PROGRAM], stdout=open(RUN + "/log", "a"), stderr=subprocess.STDOUT)


# --- the three parts ---------------------------------------------------------------
owned = Gio.bus_own_name_on_connection(bus, WATCHER, Gio.BusNameOwnerFlags.NONE, None, None)


def test_mouse():
    global daemon, owned
    mouse(78, 0)
    settings()
    start()
    check("the icon appears", until(lambda: items), True)
    VIPER = next(iter(items))
    check("it shows the battery of the mouse", (until(lambda: look(VIPER)), look(VIPER)), (True, ("78", "Viper V3 Pro SE: 78%")))
    call_menu_owner()
    check("the picture is the chosen design", picture(VIPER) == battery_icons.pixels(24, "symbol", "mouse", 78, False), True)
    check("the menu", [(own["label"], own.get("enabled", True)) for _, own, _ in menu(VIPER)],
          [("Viper V3 Pro SE: 78%", False), ("Check now", True), ("Open the app", True)])

    settings(design="dot")
    check("another design is used at once", until(lambda: picture(VIPER) == battery_icons.pixels(24, "dot", "mouse", 78, False), 1), True)
    check("a number inside the picture isn't shown twice", look(VIPER), ("", "Viper V3 Pro SE: 78%"))
    for design in battery_icons.DESIGNS:
        settings(design=design)
        if not until(lambda: picture(VIPER) == battery_icons.pixels(24, design, "mouse", 78, False), 1):
            check(f"design {design}", False, True)
    check("all seven designs", len(battery_icons.DESIGNS), 7)

    settings(minutes=30)
    run_for(.5)
    mouse(41)
    run_for(2.5)
    check("nothing is asked before its time", look(VIPER)[1], "Viper V3 Pro SE: 78%")
    click(VIPER, "Check now")
    check('"Check now" asks at once', until(lambda: look(VIPER)[1] == "Viper V3 Pro SE: 41%", 2), True)
    settings(minutes=1)
    run_for(.5)
    mouse(40, 1)
    check("later it asks by itself", until(lambda: look(VIPER)[1] == "Viper V3 Pro SE: 40% (charging)", 2), True)
    check("the menu says the same, and the top bar was told", (menu(VIPER)[0][1]["label"], menu_texts[-1]), ("Viper V3 Pro SE: 40% (charging)",) * 2)
    mouse(0, 0)
    run_for(1.2)
    check("a mouse that sleeps keeps its last level", look(VIPER)[1], "Viper V3 Pro SE: 40% (charging)")
    mouse(39, 0)
    until(lambda: "39%" in look(VIPER)[1], 2)
    run_for(.5)  # the messages about that change come right after it
    signals.clear()
    run_for(1.5)
    check("nothing is sent while nothing changes", signals, [])

    settings(show=False)
    check("switched off, it disappears", until(lambda: look(VIPER) is None, 1), True)
    settings(minutes=1)
    check("... and comes back", until(lambda: look(VIPER), 1), True)

    Gio.bus_unown_name(owned)
    run_for(.3)
    items.clear()
    owned = Gio.bus_own_name_on_connection(bus, WATCHER, Gio.BusNameOwnerFlags.NONE, None, None)
    check("after the top bar was restarted the icon comes back", until(lambda: items), True)
    call_menu_owner()

    os.kill(int(os.environ["SYN_DAEMON"]), signal.SIGTERM)
    check("without OpenRazer there is no icon", until(lambda: look(VIPER) is None, 5), True)
    daemon = subprocess.Popen(os.environ["SYN_START"].split(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    check("... until it is back", until(lambda: look(VIPER) == ("39", "Viper V3 Pro SE: 39%"), 12), True)

    def answer(path, _interface, method):
        """A mouse on its cable whose receiver is still plugged in, but doesn't answer any more"""
        if path.endswith("receiver") and method == "getBattery":
            raise GLib.Error("timed out")
        return {"getDevices": ["receiver", "cable"], "getVidPid": [0x1532, 0xDE], "getBattery": 64.7, "isCharging": True}[method]
    both = tray.OpenRazer(bus, MOUSE)
    both._get = answer
    check("on its cable the mouse is found although the receiver is silent", both.read(60, False), (True, (64, True)))

    click(VIPER, "Open the app")
    until(lambda: "systemd-run" in open(os.environ["SYN_SYSTEMCTL"]).read() if os.path.exists(os.environ["SYN_SYSTEMCTL"]) else False)
    check("the menu opens the app as a program of its own", open(os.environ["SYN_SYSTEMCTL"]).read().split()[-1], service.FOLDER + "/open-razer-syn")
    program.terminate()
    check("it stops when it is told to", program.wait(5), 0)


def test_headset():
    """In "minutes" of 0.4 s"""
    open(RUN + "/receiver", "w").close()
    headset(60)
    settings("headset", design="line", minutes=30)  # 12 s
    start()
    check("the icon appears", until(lambda: items), True)
    BARRACUDA = next(iter(items))
    call_menu_owner()
    check("it shows the battery of the headset", (until(lambda: look(BARRACUDA)), look(BARRACUDA)), (True, ("", "Barracuda X: 60%")))
    check("it was asked once", questions(), ["asked", "finished"])
    for design in ("ring", "dot", "symbol"):
        settings("headset", design=design, minutes=30)
        run_for(.2)
    settings("headset", show=False, minutes=30)
    run_for(.2)
    settings("headset", minutes=60)
    click(BARRACUDA, "Check now")
    run_for(1)
    check("changing settings or a hasty click never asks again", questions(), ["asked", "finished"])
    run_for(max(0, 5.1 - barracuda._before()[1]))
    headset(55)
    click(BARRACUDA, "Check now")
    check('"Check now" works after the pause', (until(lambda: look(BARRACUDA) == ("55", "Barracuda X: 55%"), 2), len(questions())), (True, 4))
    barracuda._share({"asked": time.time(), "percent": 52, "charging": True})
    check("an answer the app got is shown at once", (until(lambda: look(BARRACUDA)[1] == "Barracuda X: 52% (charging)", 1), len(questions())), (True, 4))

    headset(None)
    settings("headset", minutes=10)  # 4 s
    check("a headset that is off has no number", until(lambda: look(BARRACUDA) == ("–", "Barracuda X: no answer"), 7), True)
    before = len(questions())
    headset(51)
    since = time.monotonic()
    check("it is tried again sooner than usual", (until(lambda: look(BARRACUDA)[0] == "51", 4), time.monotonic() - since < 3.5, len(questions()) - before), (True, True, 2))
    os.unlink(RUN + "/receiver")
    click(BARRACUDA, "Check now")
    check("without its receiver there is no icon", until(lambda: look(BARRACUDA) is None, 2), True)

    open(RUN + "/receiver", "w").close()
    mouse(39, 0)
    settings(minutes=1)
    check("a second icon next to it", until(lambda: len([i for i in items if not i.endswith("menu")]) == 2), True)
    run_for(1)
    with open(f"/proc/{program.pid}/status") as file:
        memory = next(int(line.split()[1]) / 1024 for line in file if line.startswith("VmRSS"))
    print(f"     {memory:.0f} MB of memory")
    check("it needs little memory", memory < 45, True)
    with open(battery_icons.path(), "w") as file:
        file.write("{ not finished")
    run_for(.5)
    check("a damaged settings file doesn't stop it", program.poll(), None)
    os.unlink(battery_icons.path())
    os.unlink(barracuda.SHARED)
    os.unlink(RUN + "/questions")
    settings("headset", minutes=10)
    until(lambda: questions() == ["asked"], 3)
    program.terminate()
    check("stopping it lets a question to the headset finish", (program.wait(5), questions()), (0, ["asked", "finished"]))
    check("it had nothing to complain about", [line for line in open(RUN + "/log").read().splitlines() if not line.startswith("asked at") and "can't be read" not in line and "OpenRazer didn't answer" not in line], [])


def test_app():
    if os.path.exists(battery_icons.path()):
        os.unlink(battery_icons.path())
    open(os.environ["SYN_SYSTEMCTL"], "w").close()
    mouse(39, 0)
    app = App(Gio.ApplicationFlags.NON_UNIQUE)
    app.register()
    app.activate()
    window = app.get_active_window()


    def settle():
        run_for(.1)
        while window.backend.busy:
            run_for(.02)
        run_for(.05)


    def asked():
        log = os.environ["SYN_SYSTEMCTL"]
        lines = [line.removeprefix("--user ").replace(" " + service.ICONS.name, "") for line in open(log).read().splitlines()]
        open(log, "w").close()
        return lines


    until(lambda: window.views, 8)
    settle()
    view = next(iter(window.views.values()))
    card = view.pages["Power"].icon
    check("at first there is no icon", (card.switch.switch.get_active(), card.details.get_sensitive(), battery_icons.load(), asked()), (False, False, [], []))
    card.switch.switch.set_active(True)
    settle()
    saved = battery_icons.load()
    check("switching it on saves it, for cable and wireless", [(i["usb"], i["show"], i["design"], i["minutes"], i["name"], i["type"]) for i in saved],
          [(MOUSE, True, "symbol", 10, "Viper V3 Pro SE", "mouse")])
    check("... and starts the program, also after a restart", (asked(), os.path.exists(service.ICONS.path)), (["daemon-reload", "enable", "restart"], True))
    check("it starts from this folder", (f"WorkingDirectory={service.FOLDER}\n" in open(service.ICONS.path).read(),
                                         "-m open_razer_syn.tray\n" in open(service.ICONS.path).read()), (True, True))
    card.designs["ring"].set_active(True)
    card.minutes._buttons[1].set_active(True)
    settle()
    check("design and time are saved", [(i["design"], i["minutes"]) for i in battery_icons.load()], [("ring", 1)])
    check("the design has a name", card.chosen.get_text(), "Ring")
    check("the running program isn't restarted for that", set(asked()), {"is-active --quiet"})
    window.backend.reload()
    settle()
    card = next(iter(window.views.values())).pages["Power"].icon
    check("the app shows it again later", (card.switch.switch.get_active(), card.icon["design"], card.icon["minutes"]), (True, "ring", 1))
    check("the preview has the real level", card.numbers[0].get_text(), "39")
    check("no hint about missing icons here", card.missing.get_visible(), False)
    Gio.bus_unown_name(owned)
    check("without a place for icons the card says so", until(card.missing.get_visible, 1), True)
    card.switch.switch.set_active(False)
    settle()
    check("switching it off stops the program", (asked()[-2:], os.path.exists(service.ICONS.path)), (["disable --now", "daemon-reload"], False))
    check("... but keeps the choices", [(i["show"], i["design"], i["minutes"]) for i in battery_icons.load()], [(False, "ring", 1)])


for part in PARTS:
    print(f"--- {part}")
    {"mouse": test_mouse, "headset": test_headset, "app": test_app}[part]()
if daemon:
    daemon.terminate()
print(f"All {passed} checks passed.")
