"""Shows the battery icons in the top bar. Runs in the background, only while at least one icon is switched on.

The top bar asks for icons over D-Bus: every icon is a StatusNotifierItem with a small menu (com.canonical.dbusmenu).
Both are written out here instead of using a library, because those libraries need GTK 3 and much more memory.
"""
import os
import signal
import subprocess
import threading

from gi.repository import Gio, GLib

from . import barracuda, battery_icons
from .helper import log, tell_systemd

SIZES = (16, 22, 24, 32, 48, 64)
WATCHER = "org.kde.StatusNotifierWatcher"
FIRST_TRY = 30          # s until a mouse that sleeps is asked again if its level was never known; doubles every time
RETRY = (120, 240, 480)  # s until the headset is asked again after the 1st, 2nd and 3rd question without an answer
SETTLE = 2              # s to wait after OpenRazer found or lost a device
BY_HAND = 60            # s that have to be between two questions to the headset, even with "Check now"
FOLDER = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))

ITEM = Gio.DBusNodeInfo.new_for_xml("""<node><interface name="org.kde.StatusNotifierItem">
  <property name="Category" type="s" access="read"/><property name="Id" type="s" access="read"/>
  <property name="Title" type="s" access="read"/><property name="Status" type="s" access="read"/>
  <property name="WindowId" type="i" access="read"/><property name="IconThemePath" type="s" access="read"/>
  <property name="Menu" type="o" access="read"/><property name="ItemIsMenu" type="b" access="read"/>
  <property name="IconName" type="s" access="read"/><property name="IconPixmap" type="a(iiay)" access="read"/>
  <property name="IconAccessibleDesc" type="s" access="read"/>
  <property name="OverlayIconName" type="s" access="read"/><property name="OverlayIconPixmap" type="a(iiay)" access="read"/>
  <property name="AttentionIconName" type="s" access="read"/><property name="AttentionIconPixmap" type="a(iiay)" access="read"/>
  <property name="AttentionMovieName" type="s" access="read"/>
  <property name="ToolTip" type="(sa(iiay)ss)" access="read"/>
  <property name="XAyatanaLabel" type="s" access="read"/><property name="XAyatanaLabelGuide" type="s" access="read"/>
  <signal name="NewTitle"/><signal name="NewIcon"/><signal name="NewToolTip"/>
  <signal name="NewStatus"><arg type="s"/></signal>
  <signal name="XAyatanaNewLabel"><arg type="s"/><arg type="s"/></signal>
</interface></node>""").interfaces[0]
MENU = Gio.DBusNodeInfo.new_for_xml("""<node><interface name="com.canonical.dbusmenu">
  <property name="Version" type="u" access="read"/><property name="TextDirection" type="s" access="read"/>
  <property name="Status" type="s" access="read"/><property name="IconThemePath" type="as" access="read"/>
  <method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
    <arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/></method>
  <method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/><arg type="a(ia{sv})" direction="out"/></method>
  <method name="GetProperty"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
  <method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/><arg type="u" direction="in"/></method>
  <method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
  <method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
  <method name="AboutToShowGroup"><arg type="ai" direction="in"/><arg type="ai" direction="out"/><arg type="ai" direction="out"/></method>
  <signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
  <signal name="ItemsPropertiesUpdated"><arg type="a(ia{sv})"/><arg type="a(ias)"/></signal>
</interface></node>""").interfaces[0]


class Item:
    """One icon in the top bar with its menu. It knows nothing about batteries except how to show them."""

    def __init__(self, bus, number, actions):
        self.bus, self.path, self.menu_path = bus, f"/org/openrazersyn/icon{number}", f"/org/openrazersyn/icon{number}/menu"
        self.actions = actions  # [(text, function)]
        self.look, self.title, self.visible = ("symbol", "mouse", None, False), "", False
        self.number = number
        self.registered = [bus.register_object(self.path, ITEM, None, self._property, None),
                           bus.register_object(self.menu_path, MENU, self._call, self._menu_property, None)]

    def announce(self):
        """Tell the top bar about this icon. Needed again whenever the desktop restarts."""
        def done(bus, result):
            try:
                bus.call_finish(result)
            except GLib.Error as error:
                log(f"The top bar didn't take the icon: {error.message}")
        self.bus.call(WATCHER, "/StatusNotifierWatcher", WATCHER, "RegisterStatusNotifierItem", GLib.Variant("(s)", (self.path,)),
                      None, Gio.DBusCallFlags.NONE, -1, None, done)

    def show(self, look, title, visible):
        """look: what battery_icons.draw() needs"""
        new_label = self._label(look) != self._label(self.look)
        changed = [("NewIcon", None)] if look != self.look else []
        if title != self.title:
            changed += [("NewTitle", None), ("NewToolTip", None)]
        if visible != self.visible:
            changed.append(("NewStatus", GLib.Variant("(s)", ("Active" if visible else "Passive",))))
        self.look, self.title, self.visible = look, title, visible
        if new_label:
            changed.append(("XAyatanaNewLabel", GLib.Variant("(ss)", (self._label(look), "100"))))
        for name, values in changed:
            self._signal(self.path, ITEM.name, name, values)
        if ("NewTitle", None) in changed:
            self._signal(self.menu_path, MENU.name, "ItemsPropertiesUpdated", GLib.Variant("(a(ia{sv})a(ias))", ([next(self._entries())], [])))

    def close(self):
        self.show(self.look, self.title, False)
        for number in self.registered:
            self.bus.unregister_object(number)

    def _signal(self, path, interface, name, values):
        self.bus.emit_signal(None, path, interface, name, values)

    @staticmethod
    def _label(look):
        return battery_icons.text(look[2]) if look[0] == "symbol" else ""

    def _property(self, _bus, _sender, _path, _interface, name):
        nothing = GLib.Variant("a(iiay)", [])
        if name == "IconPixmap":
            return GLib.Variant("a(iiay)", [(size, size, battery_icons.pixels(size, *self.look)) for size in SIZES])
        return {"Category": GLib.Variant("s", "Hardware"), "Id": GLib.Variant("s", f"open-razer-syn-{self.number}"),
                "Title": GLib.Variant("s", self.title), "Status": GLib.Variant("s", "Active" if self.visible else "Passive"),
                "WindowId": GLib.Variant("i", 0), "Menu": GLib.Variant("o", self.menu_path), "ItemIsMenu": GLib.Variant("b", True),
                "IconAccessibleDesc": GLib.Variant("s", self.title), "OverlayIconPixmap": nothing, "AttentionIconPixmap": nothing,
                "ToolTip": GLib.Variant("(sa(iiay)ss)", ("", [], self.title, "")),
                "XAyatanaLabel": GLib.Variant("s", self._label(self.look)), "XAyatanaLabelGuide": GLib.Variant("s", "100"),
                }.get(name, GLib.Variant("s", ""))

    # -- the menu ---------------------------------------------------------------------
    def _entries(self):
        yield 1, {"label": GLib.Variant("s", self.title.replace("_", "__")), "enabled": GLib.Variant("b", False)}
        for i, (text, _function) in enumerate(self.actions):
            yield i + 2, {"label": GLib.Variant("s", text)}

    def _menu_property(self, _bus, _sender, _path, _interface, name):
        return {"Version": GLib.Variant("u", 3), "TextDirection": GLib.Variant("s", "ltr"),
                "Status": GLib.Variant("s", "normal"), "IconThemePath": GLib.Variant("as", [])}[name]

    def _clicked(self, entry, event):
        if event == "clicked" and 0 <= entry - 2 < len(self.actions):
            self.actions[entry - 2][1]()

    def _call(self, _bus, _sender, _path, _interface, method, values, call):
        values = values.unpack()
        answer = None
        if method == "GetLayout":
            top = values[0] == 0
            entries = [GLib.Variant("(ia{sv}av)", (i, e, [])) for i, e in self._entries()] if top and values[1] != 0 else []
            own = {"children-display": GLib.Variant("s", "submenu")} if top else dict(self._entries()).get(values[0], {})
            answer = GLib.Variant("(u(ia{sv}av))", (1, (values[0], own, entries)))
        elif method == "GetGroupProperties":
            answer = GLib.Variant("(a(ia{sv}))", ([(i, e) for i, e in self._entries() if not values[0] or i in values[0]],))
        elif method == "GetProperty":
            found = dict(self._entries()).get(values[0], {}).get(values[1])
            if found is None:
                call.return_dbus_error("com.canonical.dbusmenu.Error", "There is no such property")
                return
            answer = GLib.Variant("(v)", (found,))
        elif method == "Event":
            self._clicked(values[0], values[1])
        elif method == "EventGroup":
            for entry, event, _data, _time in values[0]:
                self._clicked(entry, event)
            answer = GLib.Variant("(ai)", ([],))
        elif method == "AboutToShow":
            answer = GLib.Variant("(b)", (False,))
        elif method == "AboutToShowGroup":
            answer = GLib.Variant("(aiai)", ([], []))
        call.return_value(answer)


class OpenRazer:
    """Batteries that OpenRazer can read."""

    def __init__(self, bus, usb):
        self.bus, self.usb, self.wait = bus, usb, FIRST_TRY

    def _get(self, path, interface, method):
        return self.bus.call_sync("org.razer", path, interface, method, None, None, Gio.DBusCallFlags.NO_AUTO_START, 15000, None).unpack()[0]

    def read(self, _seconds, _by_hand):
        """Returns (connected?, (level, charging) or None). Can take a few seconds."""
        try:
            paths = [f"/org/razer/device/{serial}" for serial in self._get("/org/razer", "razer.devices", "getDevices")]
            paths = [p for p in paths if "%04X:%04X" % tuple(self._get(p, "razer.device.misc", "getVidPid")) in self.usb]
        except GLib.Error as error:
            log(f"OpenRazer didn't answer: {error.message}")
            return False, None
        for path in paths:  # two when a wireless mouse is on its cable and the receiver is still plugged in
            try:
                level = self._get(path, "razer.device.power", "getBattery")
                charging = self._get(path, "razer.device.power", "isCharging")
            except GLib.Error:  # asleep
                continue
            if level > 0 or charging:  # 0 means that it sleeps or just woke up
                return True, (min(int(level), 100), bool(charging))  # rounded like in the app
        return bool(paths), None

    def next(self, seconds, connected, known):
        if known or not connected:  # OpenRazer tells when it finds a device
            self.wait = FIRST_TRY
            return seconds
        self.wait *= 2
        return min(self.wait / 2, seconds)


class Headset:
    """The Barracuda X. The app and this program share the answers, so that it isn't asked too often."""

    def __init__(self):
        self.failures, self.seen = 0, None

    def _gap(self, seconds):
        """Shorter for a while after it didn't answer: it was probably off, and then a question can't mute it."""
        return min(seconds, RETRY[self.failures - 1]) if 0 < self.failures <= len(RETRY) else seconds

    def read(self, seconds, by_hand):
        barracuda.refresh(BY_HAND if by_hand else self._gap(seconds))
        found, connected = barracuda.last(), barracuda.connected()
        if found and (found["asked"], found["percent"]) != self.seen:  # a new answer
            self.seen = found["asked"], found["percent"]
            self.failures = self.failures + 1 if found["percent"] is None else 0
        return connected, (found["percent"], bool(found["charging"])) if connected and found and found["percent"] is not None else None

    def next(self, seconds, _connected, _known):
        return barracuda.wait(self._gap(seconds)) + 1


class Icon:
    """One device: asks for its battery at the right times and keeps its Item up to date."""

    def __init__(self, bus, number, settings, open_app):
        self.item = Item(bus, number, [("Check now", lambda: self.check(by_hand=True)), ("Open the app", open_app)])
        self.is_headset = barracuda.USB in settings["usb"]
        self.source = Headset() if self.is_headset else OpenRazer(bus, settings["usb"])
        self.settings, self.battery, self.connected = settings, None, False
        self.timer, self.thread, self.again = 0, None, False

    @property
    def seconds(self):
        return self.settings["minutes"] * 60

    def use(self, settings):
        """New settings, from the app"""
        before, self.settings = self.settings, settings
        self.show()
        if not settings["show"]:
            self._schedule(None)
        elif not before["show"] or before["minutes"] != settings["minutes"]:
            self.check()

    def _schedule(self, seconds):
        if self.timer:
            GLib.source_remove(self.timer)
        self.timer = GLib.timeout_add(int(seconds * 1000), self._due) if seconds is not None else 0

    def _due(self):
        self.timer = 0
        self.check()
        return False

    def check(self, by_hand=False):
        if self.thread:  # still waiting for an answer
            self.again = not self.is_headset
            return
        self._schedule(None)
        # Not a daemon: when this program is stopped, the headset still gets the end of a question.
        self.thread = threading.Thread(target=self._read, args=(self.seconds, by_hand), daemon=not self.is_headset)
        self.thread.start()

    def _read(self, seconds, by_hand):
        try:
            connected, battery = self.source.read(seconds, by_hand)
        except Exception as error:
            log(f"{self.settings['name']}: the battery can't be read: {error!r}")
            connected, battery = self.connected, None
        GLib.idle_add(self._done, connected, battery)

    def _done(self, connected, battery):
        self.thread = None
        if battery or not connected or self.is_headset:
            self.battery = battery
        self.connected = connected  # a mouse that sleeps keeps showing its last level
        self.show()
        if self.again:
            self.again = False
            self.check()
        elif self.settings["show"]:
            self._schedule(self.source.next(self.seconds, connected, self.battery is not None))
        return False

    def show(self):
        level, charging = self.battery or (None, False)
        text = f"{self.settings['name']}: " + ("no answer" if level is None else f"{level}%" + (" (charging)" if charging else ""))
        self.item.show((self.settings["design"], self.settings["type"], level, charging), text, self.connected and self.settings["show"])


class Tray:
    def __init__(self, bus):
        self.bus, self.icons, self.bar, self.settle = bus, {}, False, 0
        self.files = [self._watch(battery_icons.path(), self.load), self._watch(barracuda.SHARED, self._headset_answered)]
        for name in ("device_added", "device_removed"):
            bus.signal_subscribe("org.razer", "razer.devices", name, "/org/razer", None, Gio.DBusSignalFlags.NONE,
                                 lambda *_: self._devices_changed())
        Gio.bus_watch_name_on_connection(bus, "org.razer", Gio.BusNameWatcherFlags.AUTO_START,
                                         lambda *_: self._devices_changed(), lambda *_: self._devices_changed())
        Gio.bus_watch_name_on_connection(bus, WATCHER, Gio.BusNameWatcherFlags.NONE, lambda *_: self._bar_appeared(), lambda *_: self._bar_gone())
        self.load()

    @staticmethod
    def _watch(path, function):
        waiting = []

        def later():
            waiting.clear()
            function()
            return False

        def changed(*_):
            if not waiting:  # one change makes several messages
                waiting.append(GLib.timeout_add(80, later))
        monitor = Gio.File.new_for_path(path).monitor_file(Gio.FileMonitorFlags.WATCH_MOVES, None)
        monitor.set_rate_limit(100)
        monitor.connect("changed", changed)
        return monitor

    def load(self):
        for settings in battery_icons.load():
            key = tuple(settings["usb"])
            if key in self.icons:
                if settings != self.icons[key].settings:
                    self.icons[key].use(settings)
            elif settings["show"]:
                self.icons[key] = icon = Icon(self.bus, len(self.icons) + 1, settings, open_app)
                if self.bar:
                    icon.item.announce()
                icon.check()

    def _bar_appeared(self):
        self.bar = True
        for icon in self.icons.values():
            icon.item.announce()

    def _bar_gone(self):
        self.bar = False

    def _devices_changed(self):
        def check():
            self.settle = 0
            for icon in self.icons.values():
                if not icon.is_headset and icon.settings["show"]:
                    icon.check()
            return False
        if self.settle:
            GLib.source_remove(self.settle)
        self.settle = GLib.timeout_add_seconds(SETTLE, check)

    def _headset_answered(self):
        """The app asked the headset, or this program itself did."""
        for icon in self.icons.values():
            if icon.is_headset and icon.settings["show"]:
                icon.check()  # finds the fresh answer and doesn't ask again

    def stop(self):
        for icon in self.icons.values():
            icon.item.close()
        self.bus.flush_sync()


def open_app():
    # As a program of its own: otherwise it would be closed together with this one when the last icon is switched off.
    subprocess.Popen(["systemd-run", "--user", "--collect", "--quiet", os.path.join(FOLDER, "open-razer-syn")])


def main():
    bus = Gio.bus_get_sync(Gio.BusType.SESSION)
    loop = GLib.MainLoop()
    tray = Tray(bus)
    for number in (signal.SIGTERM, signal.SIGINT):
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, number, loop.quit)
    tell_systemd("READY=1")
    loop.run()
    tray.stop()


if __name__ == "__main__":
    main()
