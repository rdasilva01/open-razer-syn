"""Plays games that don't exist and checks which settings the simulated devices have.

Must run with tests/simulate.sh, a simulated Viper V3 Pro SE and a Basilisk V3 (see README.md).
It has three parts, switch, safety and app. Name one to run only that; they can run at the same time.
"""
import json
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
from gi.repository import Gio, GLib, Gtk  # noqa: E402
from open_razer_syn import backend, buttons, games, profiles, service  # noqa: E402
from openrazer.client import DeviceManager  # noqa: E402

signal.alarm(90)
PARTS = sys.argv[1:] or ["switch", "safety", "app"]
RUN = os.environ["XDG_RUNTIME_DIR"]
VIPER, BASILISK = "Razer Viper V3 Pro SE (Wireless)", "Razer Basilisk V3"
SHOOTER, STRATEGY = {"name": "Pretend Shooter", "steam": "111"}, {"name": "Pretend Strategy", "class": "strategy"}
# The real program, but the windows come from a pipe, and the mouse sleeps while the file "asleep" exists.
PROGRAM = f"""
import json, os, sys
sys.path.insert(0, {service.FOLDER!r}); sys.dont_write_bytecode = True
from open_razer_syn import backend, switcher
class Windows:
    def __init__(self):
        self.fd, self.window = os.open({RUN!r} + "/windows", os.O_RDWR | os.O_NONBLOCK), None
    def watch(self): pass
    def changed(self):
        self.window = json.loads(os.read(self.fd, 65536).decode().splitlines()[-1])
        return True
    def front(self): return self.window
awake = backend.is_awake
backend.is_awake = lambda device: awake(device) and not (os.path.exists({RUN!r} + "/asleep") and "Viper" in str(device.name))
switcher.Switcher.__init__.__defaults__ = (Windows,)
switcher.main()
"""
passed, program = 0, None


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
    end = time.monotonic() + seconds
    while not function() and time.monotonic() < end:
        run_for(.03)
    return bool(function())


def device(name=VIPER):
    return next(d for d in DeviceManager().devices if d.name == name)


def now(name=VIPER):
    """(active stage, stages in X, Hz)"""
    d = device(name)
    return d.dpi_stages[0], [x for x, _ in d.dpi_stages[1]], d.poll_rate


def light():
    d = device(BASILISK)
    return str(d.fx.misc.logo.effect), list(d.fx.misc.logo.colors)[:3]


def set_mouse(name, active, stages, rate):
    d = device(name)
    backend.set_poll_rate(d, rate)
    backend.set_stages(d, active, [(s, s) for s in stages])


def front(kind):
    """Another window comes to the front."""
    window = {"game": {"class": "steam_app_111", "title": "Pretend Shooter", "steam": None}, "strategy": {"class": "Strategy 1.2", "title": "x", "steam": None},
              "browser": {"class": "Chromium", "title": "News", "steam": None}, "app": {"class": "org.openrazersyn.App", "title": "", "steam": None}, "nothing": None}[kind]
    pipe = os.open(RUN + "/windows", os.O_RDWR | os.O_NONBLOCK)
    os.write(pipe, (json.dumps(window) + "\n").encode())
    os.close(pipe)


def start():
    global program
    if not os.path.exists(RUN + "/windows"):
        os.mkfifo(RUN + "/windows")
        start.pipe = os.open(RUN + "/windows", os.O_RDWR | os.O_NONBLOCK)  # keeps it open
    program = subprocess.Popen([sys.executable, "-c", PROGRAM], stdout=open(RUN + "/log", "a"), stderr=subprocess.STDOUT)
    if not until(lambda: Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
            "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner", GLib.Variant("(s)", (backend.SWITCHER[0],)),
            None, 0, 3000, None).unpack()[0], 6):
        check("the program starts", False, True)


def prepare():
    """Normal settings, and a profile for each of two games"""
    set_mouse(VIPER, 2, [800, 1000], 1000)
    set_mouse(BASILISK, 1, [900, 1800], 500)
    backend.set_effect(device(BASILISK), "logo", "static", [(0, 255, 0)], None)
    shooter, strategy = profiles.add(SHOOTER), profiles.add(STRATEGY)
    for number, changes in ((shooter, {VIPER: {"stages": [1, [[400, 400], [1600, 1600]]], "dpi": [400, 400], "poll_rate": 500, "buttons": {"back": {"do": "off"}}},
                                       BASILISK: {"zones": {"logo": {"effect": "static", "colours": [[255, 0, 0]], "extra": None, "brightness": None}}}}),
                            (strategy, {VIPER: {"stages": [1, [[2000, 2000]]], "dpi": [2000, 2000]}})):
        for name, change in changes.items():
            profiles.store(number, device(name))
            profiles.change(number, lambda p, c=change: p["devices"][-1]["settings"].update(c))
    return shooter, strategy


NORMAL, IN_SHOOTER, IN_STRATEGY = (2, [800, 1000], 1000), (1, [400, 1600], 500), (1, [2000], 1000)


def test_switch():
    prepare()
    low, idle = device().get_low_battery_threshold(), device().get_idle_time()
    start()
    front("browser")
    run_for(.5)
    check("an ordinary window changes nothing", (now(), os.path.exists(profiles.normal_path())), (NORMAL, False))
    since = time.monotonic()
    front("game")
    check("the game gets its own settings", until(lambda: now() == IN_SHOOTER), True)
    print(f"     after {time.monotonic() - since:.2f} s")
    check("... on every device, lights and buttons too", (until(lambda: light() == ("static", [255, 0, 0])), buttons.of("1532:00DF"), now(BASILISK)),
          (True, {"back": {"do": "off"}}, (1, [900, 1800], 500)))
    check("the normal settings are safe on disk", {d["name"]: d["settings"]["stages"] for d in profiles.load_normal()},
          {VIPER: [2, [[800, 800], [1000, 1000]]], BASILISK: [1, [[900, 900], [1800, 1800]]]})
    front("browser")
    run_for(1.2)
    front("game")
    run_for(1.5)
    check("a quick Alt+Tab changes nothing", now(), IN_SHOOTER)
    backend.set_stages(device(), 2, [(400, 400), (1600, 1600)])  # the DPI button on the mouse
    front("strategy")
    check("from one game to another", until(lambda: now() == IN_STRATEGY), True)
    check("what isn't in that profile is normal", (until(lambda: light() == ("static", [0, 255, 0])), buttons.of("1532:00DF")), (True, {}))
    front("game")
    check("the DPI button in the game wasn't saved", until(lambda: now() == IN_SHOOTER), True)
    front("browser")
    check("leaving the game brings everything back", (until(lambda: now() == NORMAL and light() == ("static", [0, 255, 0])), buttons.of("1532:00DF")), (True, {}))
    check("... and nothing is left on disk", until(lambda: not os.path.exists(profiles.normal_path())), True)
    set_mouse(VIPER, 1, [700, 1400, 2800], 125)
    front("game")
    until(lambda: now() == IN_SHOOTER)
    front("nothing")
    check("normal means the newest settings, not older ones", until(lambda: now() == (1, [700, 1400, 2800], 125)), True)
    front("game")
    until(lambda: now() == IN_SHOOTER)
    since = time.monotonic()
    front("app")
    check("in the app they come back at once", (until(lambda: now() == (1, [700, 1400, 2800], 125)), time.monotonic() - since < 1.8), (True, True))
    check("low power mode and the sleep timer stay as they are", (device().get_low_battery_threshold(), device().get_idle_time()), (low, idle))
    with open(f"/proc/{program.pid}/status") as file:
        print("     %.0f MB of memory" % next(int(line.split()[1]) / 1024 for line in file if line.startswith("VmRSS")))
    program.terminate()
    check("it stops when it is told to", program.wait(10), 0)


def test_safety():
    shooter, _ = prepare()
    start()
    front("game")
    until(lambda: now() == IN_SHOOTER and light()[1] == [255, 0, 0])
    program.kill()
    program.wait()
    check("after a crash the devices still have the settings of the game", now(), IN_SHOOTER)
    start()
    check("... until the program is back", until(lambda: now() == NORMAL and light() == ("static", [0, 255, 0]), 6), True)

    front("game")
    until(lambda: now() == IN_SHOOTER and light()[1] == [255, 0, 0])
    program.terminate()
    check("stopping it in the game brings the normal settings back first", (program.wait(10), now(), light(), buttons.of("1532:00DF")), (0, NORMAL, ("static", [0, 255, 0]), {}))

    open(RUN + "/asleep", "w").close()
    start()
    front("game")
    run_for(1.5)
    check("a mouse that sleeps isn't touched", (now(), [d["name"] for d in profiles.load_normal()]), (NORMAL, [BASILISK]))
    os.unlink(RUN + "/asleep")
    check("once it wakes up it gets the settings", until(lambda: now() == IN_SHOOTER, 6), True)
    open(RUN + "/asleep", "w").close()
    front("browser")
    run_for(3)
    check("if it sleeps when the game ends, its normal settings stay on disk", (now(), [d["name"] for d in profiles.load_normal()]), (IN_SHOOTER, [VIPER]))
    os.unlink(RUN + "/asleep")
    check("... and come back when it wakes up", until(lambda: now() == NORMAL and not profiles.load_normal(), 10), True)

    front("game")
    until(lambda: now() == IN_SHOOTER)
    profiles.delete(shooter)
    check("deleting the active profile brings the normal settings back", until(lambda: now() == NORMAL), True)
    with open(profiles.path(), "w") as file:
        file.write("{ not finished")
    run_for(.5)
    check("a damaged file doesn't stop it", program.poll(), None)
    os.unlink(profiles.path())

    shooter, _ = prepare()

    def hold():
        return subprocess.Popen([sys.executable, "-c", "from gi.repository import Gio, GLib\nimport time\nb = Gio.bus_get_sync(Gio.BusType.SESSION)\n"
                                 f"b.call_sync(*{backend.SWITCHER!r}, 'Hold', GLib.Variant('(s)', ({shooter!r},)), None, 0, 3000, None)\ntime.sleep(60)"])
    holder = hold()
    check("the app can hold a profile", until(lambda: now() == IN_SHOOTER), True)
    front("browser")
    run_for(2.6)
    check("then the windows don't matter", now(), IN_SHOOTER)
    holder.kill()
    until(lambda: now() == NORMAL)
    front("strategy")
    until(lambda: now() == IN_STRATEGY)
    front("browser")
    run_for(.5)
    holder = hold()
    run_for(3)
    check("also right after a game was left", now(), IN_SHOOTER)
    holder.kill()
    check("if the app crashes, the normal settings come back", until(lambda: now() == NORMAL), True)

    front("game")
    until(lambda: now() == IN_SHOOTER and light()[1] == [255, 0, 0])
    os.kill(int(os.environ["SYN_DAEMON"]), signal.SIGTERM)
    run_for(1.5)
    daemon = subprocess.Popen(os.environ["SYN_START"].split(), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def answers():
        try:
            return now() == IN_SHOOTER
        except Exception:
            return False
    check("OpenRazer can be restarted during a game", until(answers, 10), True)
    front("browser")
    check("... and the normal settings still come back", until(lambda: now() == NORMAL and light() == ("static", [0, 255, 0]), 6), True)
    program.terminate()
    program.wait(10)
    daemon.terminate()


def tree(widget):
    yield widget
    child = widget.get_first_child()
    while child:
        yield from tree(child)
        child = child.get_next_sibling()


def find(where, kind, text):
    return next(w for w in tree(where) if isinstance(w, kind) and (w.get_label() == text or any(
        isinstance(c, Gtk.Label) and c.get_text() == text for c in tree(w))))


def texts(where):
    return [w.get_text() for w in tree(where) if isinstance(w, Gtk.Label) and w.get_text()]


def test_app():
    steam = os.path.expanduser("~/.local/share/Steam/steamapps")
    os.makedirs(steam)
    for number, name in (("111", "Pretend Shooter"), ("222", "Proton 9.0"), ("333", "Another Game")):
        with open(f"{steam}/appmanifest_{number}.acf", "w") as file:
            file.write(f'"AppState"\n{{\n\t"appid"\t\t"{number}"\n\t"name"\t\t"{name}"\n}}\n')
    check("Steam games are found, Steam's own tools are left out", games.steam_games(), [{"name": "Another Game", "steam": "333"}, SHOOTER])
    window_names = {"steam_app_111": {"name": "T", "steam": "111"}, "steam_app_0": {"name": "T", "title": "T"}, "Minecraft* 1.21.4": {"name": "Minecraft", "class": "minecraft"},
                    "csgo_linux64": {"name": "T", "class": "csgo_linux64"}, "org.gnome.Nautilus": {"name": "Nautilus", "class": "org.gnome.nautilus"}}
    check("windows get a name", {c: games.program_of({"class": c, "title": "T", "steam": None}) for c in window_names}, window_names)
    check("a new version is still the same game", games.matches({"class": "minecraft"}, {"class": "Minecraft* 1.22.0", "title": "", "steam": None}), True)
    games.open_now = lambda: [{"name": "Minecraft", "class": "minecraft"}]
    set_mouse(VIPER, 2, [800, 1000], 1000)
    app = App(Gio.ApplicationFlags.NON_UNIQUE)
    app.register()
    app.activate()
    window = app.get_active_window()

    def settle():
        run_for(.3)
        while window.backend.busy:
            run_for(.02)
        run_for(.15)
    until(lambda: window.views, 8)
    settle()
    log = os.environ["SYN_SYSTEMCTL"]
    check("without profiles nothing runs in the background", [s for s in (open(log).read().splitlines() if os.path.exists(log) else []) if "profiles" in s], [])
    window.open("profiles")
    page = window.profiles_page
    check("at first there is only Normal", (list(page.rows), "HOW IT WORKS" in texts(page)), ([""], True))
    find(page, Gtk.Button, "+  New profile").emit("clicked")
    check("games to choose from", [t for t in texts(page.right) if t in ("Pretend Shooter", "Another Game", "Minecraft", "Proton 9.0")], ["Another Game", "Pretend Shooter", "Minecraft"])
    find(page.right, Gtk.Button, "Pretend Shooter").emit("clicked")
    settle()
    made = profiles.load()
    check("a new profile starts with the normal settings of every device", [(p["name"], p["programs"], sorted(d["name"] for d in p["devices"])) for p in made],
          [("Pretend Shooter", [SHOOTER], [BASILISK, VIPER])])
    check("... and says so", any("still your normal settings" in t for t in texts(page.right)), True)
    check("the program that switches is started", [s.split()[1] for s in open(log).read().splitlines() if "profiles" in s and "is-active" not in s], ["enable", "restart"])
    number = made[0]["id"]

    start()
    front("app")
    settle()
    page.edit(number)
    check("changing it opens the device", (until(lambda: window.editing), settle(), window.current in window.views), (True, None, True))
    serial, view = next((s, v) for s, v in window.views.items() if v.state["name"] == VIPER)
    check("only the pages that belong to a profile", (list(view.pages), view.get_sensitive()), (["Performance", "Buttons"], True))
    check("a banner says which profile it is", (window.banner.get_visible(), "Changing the profile Pretend Shooter" in texts(window.banner)), (True, True))
    performance = view.pages["Performance"]
    performance.lines[0].entry.set_text("450")
    performance.lines[0]._typed()
    performance._activate(0)
    settle()
    view.pages["Buttons"]._set({"do": "off"})  # the left button can't be switched off
    view.pages["Buttons"].choose("back")
    view.pages["Buttons"]._set({"do": "off"})
    settle()
    check("the mouse uses it already", now(), (1, [450, 1000], 1000))
    performance.lines[1].entry.set_text("1700")
    performance.lines[1]._typed()
    find(window.banner, Gtk.Button, "Done").emit("clicked")  # right after the last change
    check("afterwards everything is normal again", (until(lambda: not window.editing and now() == NORMAL), settle(), buttons.of("1532:00DF")), (True, None, {}))
    saved = profiles.entry(profiles.of(number)["devices"], "1532:00DF")["settings"]
    check("the profile has the changes, also the last one", (saved["stages"], saved["buttons"]), ([1, [[450, 450], [1700, 1700]]], {"back": {"do": "off"}}))
    check("the page shows them", (window.current, "450 · 1700 DPI, starts at 450" in texts(page.right)), ("profiles", True))
    check("all pages are back", list(next(v for v in window.views.values() if v.state["name"] == VIPER).pages), ["Performance", "Buttons", "Power", "Device"])

    front("game")
    check("in the game the profile is used", until(lambda: now() == (1, [450, 1700], 1000)), True)
    settle()
    check("meanwhile the pages can't be changed by mistake", ([v.get_sensitive() for v in window.views.values()], window.banner.get_visible()), ([False, False], True))
    check("the list shows what is active", [n for n, row in page.rows.items() if "ACTIVE" in texts(row)], [number])
    front("app")
    check("back in the app they can", (until(lambda: now() == NORMAL), settle(), [v.get_sensitive() for v in window.views.values()], window.banner.get_visible()), (True, None, [True, True], False))
    check("the pages show the normal settings", next(v for v in window.views.values() if v.state["name"] == VIPER).pages["Performance"].stages, [[800, 800], [1000, 1000]])

    find(page.right, Gtk.Button, "+  Another game or program").emit("clicked")
    check("a used game isn't offered again", "Pretend Shooter" in [t for t in texts(page.right)], False)
    find(page.right, Gtk.Button, "Minecraft").emit("clicked")
    settle()
    check("a profile can have several games", [p["name"] for p in profiles.of(number)["programs"]], ["Pretend Shooter", "Minecraft"])
    page.delete.emit("clicked")
    settle()
    check("deleting asks first", (len(profiles.load()), page.delete.get_label()), (1, "Really delete it?"))
    page.delete.emit("clicked")
    settle()
    awake, lines = profiles.backend.is_awake, len(open(log).read().splitlines())
    profiles.backend.is_awake = lambda d: "Viper" not in str(d.name) and awake(d)
    window.backend.add_profile(SHOOTER, page._added)
    settle()
    profiles.backend.is_awake = awake
    check("a profile can be made while the mouse sleeps, and the app says so",
          ([d["name"] for d in profiles.load()[0]["devices"]], "asleep" in window.toast.get_text(),
           any("enable" in s and "profiles" in s for s in open(log).read().splitlines()[lines:])), ([BASILISK], True, True))
    profiles.delete(profiles.load()[0]["id"])
    window.backend.change_profile("", None)
    page._soon()
    settle()
    check("then the profile is gone, and the program too", (profiles.load(), list(page.rows), [s.split()[1] for s in open(log).read().splitlines() if "profiles" in s][-1]), ([], [""], "disable"))
    program.terminate()
    program.wait(10)
    check("the mouse is as it was", now(), NORMAL)


for part in PARTS:
    print(f"--- {part}")
    {"switch": test_switch, "safety": test_safety, "app": test_app}[part]()
problems = [line for line in open(RUN + "/log").read().splitlines() if not line.startswith("Now active: ") and "can't be read" not in line]
check("the program had nothing to complain about", problems, [])
print(f"All {passed} checks passed.")
