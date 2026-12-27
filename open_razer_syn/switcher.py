"""Switches the profile when a game comes to the front. Runs in the background, only while there are profiles.

It never asks around: the X server says when another window comes to the front. The app can hold a profile over D-Bus
while someone changes its settings. When this program stops, all devices get their normal settings back.
"""
import os
import signal
import threading

from gi.repository import Gio, GLib

from . import backend, games, profiles
from .helper import log, tell_systemd
from .windows import Windows

NAME, PATH = "org.openrazersyn.Profiles", "/org/openrazersyn/profiles"
APP = "org.openrazersyn.app"
LEAVE = 2          # s that a game has to be away from the front, so that a quick Alt+Tab changes nothing
NEW_WINDOW = 1     # s after which a new window is looked at again; some get their name late
SETTLE = 1.5       # s to leave a device alone after it was plugged in
RETRY = (1, 2, 4, 8)  # s until a device that didn't answer is tried again
FAREWELL = 8       # s to bring the normal settings back when this program is stopped
NO_X = 30          # s until the X server is tried again

INTERFACE = Gio.DBusNodeInfo.new_for_xml(f"""<node><interface name="{NAME}">
  <method name="Hold"><arg type="s" direction="in"/></method>
  <method name="Release"/>
  <method name="State"><arg type="s" direction="out"/><arg type="b" direction="out"/></method>
  <signal name="Changed"><arg type="s"/><arg type="b"/></signal>
</interface></node>""").interfaces[0]


class Worker(threading.Thread):
    """Brings the devices to the wanted profile, in the background because they need a moment to answer."""

    def __init__(self, done):
        super().__init__(daemon=True)
        self.done, self.target, self.order, self.ending = done, "", 0, False
        self.wake = threading.Condition()

    def bring(self, target):
        """target: the id of a profile, or "" for the normal settings"""
        with self.wake:
            self.target, self.order = target, self.order + 1
            self.wake.notify()

    def end(self):
        with self.wake:
            self.target, self.order, self.ending = "", self.order + 1, True
            self.wake.notify()

    def run(self):
        finished, tries = 0, 0
        while True:
            with self.wake:
                if self.order == finished:
                    if self.ending:
                        return
                    self.wake.wait()
                    tries = 0
                target, order = self.target, self.order
            if order == finished:
                continue
            try:
                complete = self.step(target)
            except Exception as error:
                log(f"The profile couldn't be switched: {error!r}")
                complete = False
            if complete:
                finished = order
                self.done(target)
                continue
            with self.wake:  # try again later, or at once if something else is wanted now
                if self.order == order:
                    self.wake.wait(RETRY[min(tries, len(RETRY) - 1)])
                tries = 0 if self.order != order else tries + 1

    @staticmethod
    def step(target):
        """Returns True when every device has the settings it should have."""
        from openrazer.client import DaemonNotFound, DeviceManager
        profile = profiles.of(target) if target else None
        wished = profile["devices"] if profile else []
        if not wished and not profiles.load_normal():
            return True  # everything is normal already
        try:
            devices = list(DeviceManager().devices)
        except DaemonNotFound:
            return False
        complete = True
        for device in devices:
            usb = backend.usb_of(device)
            normal = profiles.load_normal()
            kept, wish = profiles.entry(normal, usb), profiles.entry(wished, usb)
            try:
                if wish:
                    now = profiles.read(device)
                    if not kept:  # its present settings are the normal ones: keep them safe before anything changes
                        profiles.save_normal(normal + [{"name": str(device.name), "usb": backend.same_mouse(usb), "settings": now}])
                    profiles.apply(device, wish["settings"], now)
                elif kept:
                    profiles.apply(device, kept["settings"])
                    profiles.save_normal([d for d in normal if d is not kept])
            except profiles.Asleep:
                complete = False
        return complete


class Switcher:
    def __init__(self, bus, make_windows=Windows):
        self.bus, self.make_windows = bus, make_windows
        self.profiles, self.wanted, self.active, self.held, self.holder = [], "", None, None, 0
        self.leaving = self.later = self.settle = 0
        self.windows = None
        self.worker = Worker(lambda target: GLib.idle_add(self._done, target))
        self.worker.start()
        bus.register_object(PATH, INTERFACE, self._call, None, None)
        self.monitor = Gio.File.new_for_path(profiles.path()).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
        self.monitor.connect("changed", lambda *_: self.load())
        for name in ("device_added", "device_removed"):
            bus.signal_subscribe("org.razer", "razer.devices", name, "/org/razer", None, Gio.DBusSignalFlags.NONE, lambda *_: self._devices_changed())
        Gio.bus_watch_name_on_connection(bus, "org.razer", Gio.BusNameWatcherFlags.AUTO_START, lambda *_: self._devices_changed(), None)
        self.profiles = profiles.load()
        self.worker.bring("")  # after a crash there can be settings to bring back
        self._connect()

    # -- windows ----------------------------------------------------------------------
    def _connect(self):
        try:
            self.windows = self.make_windows()
        except OSError as error:
            log(f"Games can't be recognised: {error}")
            GLib.timeout_add_seconds(NO_X, self._connect)
            return False
        self.windows.watch()
        GLib.unix_fd_add_full(GLib.PRIORITY_DEFAULT, self.windows.fd, GLib.IOCondition.IN, self._window_event)
        self.look()
        return False

    def _window_event(self, _fd, _condition):
        if self.windows.changed():
            self.look()
            if self.later:
                GLib.source_remove(self.later)
            self.later = GLib.timeout_add(int(NEW_WINDOW * 1000), self._look_again)
        return True

    def _look_again(self):
        self.later = 0
        self.look()
        return False

    def look(self):
        """Decide which profile belongs to the window in front."""
        if self.held is not None or self.windows is None:
            return
        window = self.windows.front()
        found = next((p["id"] for p in self.profiles if any(games.matches(program, window) for program in p["programs"])), "") if window else ""
        if found or window and window["class"].lower() == APP:  # in this app you always see your normal settings
            self._want(found)
        elif self.wanted and not self.leaving:
            self.leaving = GLib.timeout_add(int(LEAVE * 1000), self._left)

    def _left(self):
        self.leaving = 0
        self._want("")
        return False

    # -- switching ----------------------------------------------------------------------
    def _stay(self):
        if self.leaving:
            GLib.source_remove(self.leaving)
            self.leaving = 0

    def _want(self, number):
        self._stay()
        if number != self.wanted:
            self.wanted = number
            self.worker.bring(number)

    def _done(self, target):
        if target == self.wanted and (target, self.held is not None) != self.active:
            if self.active is None or target != self.active[0]:
                log(f"Now active: {next((p['name'] for p in self.profiles if p['id'] == target), 'Normal')}")
            self.active = target, self.held is not None
            self.bus.emit_signal(None, PATH, NAME, "Changed", GLib.Variant("(sb)", self.active))
        return False

    def _devices_changed(self):
        def again():
            self.settle = 0
            self.worker.bring(self.wanted)
            return False
        if self.settle:
            GLib.source_remove(self.settle)
        self.settle = GLib.timeout_add(int(SETTLE * 1000), again)

    def load(self):
        """The profiles were changed. The settings in them are not sent again: the app has done that already."""
        self.profiles = profiles.load()
        if self.wanted and self.wanted not in [p["id"] for p in self.profiles]:
            self._release()
            self._want("")
        self.look()

    # -- the app --------------------------------------------------------------------------
    def _call(self, _bus, sender, _path, _interface, method, values, call):
        if method == "Hold":
            self._forget_holder()
            self._stay()  # the game may have been left just now
            self.held = values.unpack()[0]
            self.holder = Gio.bus_watch_name_on_connection(self.bus, sender, Gio.BusNameWatcherFlags.NONE, None, lambda *_: self._release())
            self.wanted = self.held
            self.worker.bring(self.held)
        elif method == "Release":
            self._release()
        call.return_value(GLib.Variant("(sb)", self.active or ("", False)) if method == "State" else None)

    def _forget_holder(self):
        if self.holder:
            Gio.bus_unwatch_name(self.holder)
            self.holder = 0

    def _release(self):
        """Also when the app was closed or crashed"""
        if self.held is None:
            return
        self._forget_holder()
        self.held = None
        self._want("")
        self.look()

    def stop(self):
        self.worker.end()
        self.worker.join(FAREWELL)


def main():
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    loop = GLib.MainLoop()
    switcher = Switcher(bus)
    for number in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, number, loop.quit)
    Gio.bus_own_name_on_connection(bus, NAME, Gio.BusNameOwnerFlags.NONE, lambda *_: tell_systemd("READY=1"),
                                    lambda *_: os._exit(1))  # another one is running already, or the session is over
    loop.run()
    switcher.stop()


if __name__ == "__main__":
    main()
