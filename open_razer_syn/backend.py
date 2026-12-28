"""Everything that talks to OpenRazer.

All D-Bus calls run on one worker thread, so a slow or sleeping device never freezes the window.
Results come back to the GTK thread through GLib.idle_add.
"""
import re
import threading
import traceback
from collections import OrderedDict

from gi.repository import Gio, GLib

from . import barracuda, battery_icons, buttons, macros, profiles, service, sound, startup

SWITCHER = ("org.openrazersyn.Profiles", "/org/openrazersyn/profiles", "org.openrazersyn.Profiles")  # see switcher.py

# (method on the OpenRazer client, label, number of colours, extra setting)
EFFECTS = [
    ("none", "Off", 0, None),
    ("on", "On", 0, None),
    ("static", "Static", 1, None),
    ("spectrum", "Spectrum", 0, None),
    ("wave", "Wave", 0, "direction"),
    ("wheel", "Wheel", 0, "direction"),
    ("breath_single", "Breathing", 1, None),
    ("breath_dual", "Breathing · 2 colours", 2, None),
    ("breath_triple", "Breathing · 3 colours", 3, None),
    ("breath_random", "Breathing · random", 0, None),
    ("breath_mono", "Breathing", 0, None),
    ("reactive", "Reactive", 1, "reaction"),
    ("ripple", "Ripple", 1, None),
    ("ripple_random", "Ripple · random", 0, None),
    ("starlight_single", "Starlight", 1, "starlight"),
    ("starlight_dual", "Starlight · 2 colours", 2, "starlight"),
    ("starlight_random", "Starlight · random", 0, "starlight"),
    ("blinking", "Blinking", 1, None),
    ("pulsate", "Pulsate", 1, None),
]
EFFECT_INFO = {effect[0]: effect for effect in EFFECTS}

# switches of the whole program -> their names in OpenRazer's settings file
SWITCHES = {"sync_effects": "sync_effects_enabled", "turn_off_on_screensaver": "devices_off_on_screensaver"}

# (id used in capability names, label, attribute on fx.misc)
ZONES = [
    ("", "Whole device", None),
    ("logo", "Logo", "logo"),
    ("scroll", "Scroll wheel", "scroll_wheel"),
    ("left", "Left", "left"),
    ("right", "Right", "right"),
    ("backlight", "Backlight", "backlight"),
    ("charging", "Charging", "charging"),
    ("fast_charging", "Fast charging", "fast_charging"),
    ("fully_charged", "Fully charged", "fully_charged"),
]


def _camel_to_snake(name):
    return "".join("_" + c.lower() if c.isupper() else c for c in name).lstrip("_")


def _zone_target(device, zone):
    if zone == "":
        return device.fx
    attribute = next(z[2] for z in ZONES if z[0] == zone)
    return getattr(device.fx.misc, attribute)


def read_zones(device):
    """List the light zones a device really has, with the effects each one supports."""
    zones = []
    for zone, label, _ in ZONES:
        prefix = f"lighting_{zone}_" if zone else "lighting_"
        try:
            target = _zone_target(device, zone)
        except AttributeError:
            continue
        if target is None:
            continue
        effects = [e[0] for e in EFFECTS if device.has(prefix + e[0]) and hasattr(target, e[0])]
        brightness = None
        try:
            if zone == "" and device.has("brightness"):
                brightness = float(device.brightness)
            elif zone and device.has(prefix + "brightness"):
                brightness = float(target.brightness)
        except Exception:
            traceback.print_exc()
        if not effects and brightness is None:
            continue
        current, colours, extra = None, [], None
        try:
            current = _camel_to_snake(str(target.effect))
            raw = bytes(target.colors)
            colours = [tuple(raw[i:i + 3]) for i in range(0, len(raw) - 2, 3)]
            setting = EFFECT_INFO[current][3] if current in effects else None
            extra = (int(target.wave_dir if setting == "direction" else target.speed) or None) if setting else None
        except Exception:
            pass  # some devices cannot report their current effect
        zones.append({"id": zone, "label": label, "effects": effects, "brightness": brightness,
                      "effect": current if current in effects else None, "colours": colours, "extra": extra})
    return zones


def not_answering(error):
    """A wireless device that sleeps or is out of reach makes OpenRazer time out."""
    return "timed out" in str(error) or "TimeoutError" in str(error)


def usb_of(device):
    return f"{int(getattr(device, '_vid', 0)):04X}:{int(getattr(device, '_pid', 0)):04X}"


def is_awake(device):
    try:
        if device.has("battery"):
            # Right after waking up, the level can be 0 for a moment.
            return device.battery_level > 0 or device.is_charging
        if device.has("dpi"):
            device.dpi
    except Exception as error:
        if not_answering(error):
            return False
        traceback.print_exc()
    return True


def read_device(device):
    """Read everything the window shows about one device.

    "asleep" is True when the device did not answer; the other values are then incomplete.
    """
    asleep = not is_awake(device)

    def get(capability, reader):
        nonlocal asleep
        if asleep or not device.has(capability):
            return None
        try:
            return reader()
        except Exception as error:
            if not_answering(error):
                asleep = True
            else:
                traceback.print_exc()
            return None

    state = {
        "serial": str(device.serial),
        "name": str(device.name),
        "type": str(device.type),
        "firmware": get("firmware_version", lambda: str(device.firmware_version)),
        "driver": str(device.driver_version),
        "usb": usb_of(device),
        "dpi": get("dpi", lambda: tuple(device.dpi)),
        "max_dpi": get("dpi", lambda: int(device.max_dpi)),
        "available_dpi": get("available_dpi", lambda: [int(d) for d in device.available_dpi]),
        "stages": get("dpi_stages", lambda: device.dpi_stages),
        "poll_rate": get("poll_rate", lambda: device.poll_rate),
        "poll_rates": get("supported_poll_rates", lambda: device.supported_poll_rates),
        "battery": get("battery", lambda: device.battery_level),
        "charging": get("battery", lambda: device.is_charging),
        "idle_time": get("idle_time", device.get_idle_time),
        "low_battery": get("low_battery_threshold", device.get_low_battery_threshold),
        "scroll_mode": get("scroll_mode", lambda: device.scroll_mode),
        "scroll_acceleration": get("scroll_acceleration", lambda: device.scroll_acceleration),
        "scroll_smart_reel": get("scroll_smart_reel", lambda: device.scroll_smart_reel),
        "zones": [] if asleep else read_zones(device),
        "wireless": device.has("battery"),
    }
    state["asleep"] = asleep
    return state


# --- changes -----------------------------------------------------------------

def _remember(device):
    """Make OpenRazer write the current DPI and polling rate to disk within seconds.

    After a stage or polling rate change it otherwise waits for a clean shutdown, so a crash or
    power cut would bring the old values back. Setting the DPI directly triggers the save.
    """
    if device.has("dpi"):
        device.dpi = tuple(device.dpi)


def set_stages(device, active, stages):
    device.dpi_stages = (active, [tuple(s) for s in stages])
    device.dpi = tuple(stages[active - 1])


def set_dpi(device, dpi):
    device.dpi = tuple(dpi)


def set_poll_rate(device, rate):
    device.poll_rate = rate
    _remember(device)


def set_brightness(device, zone, value):
    if zone == "":
        device.brightness = value
    else:
        _zone_target(device, zone).brightness = value


def set_effect(device, zone, effect, colours, extra):
    """extra is the direction (1/2) or the speed, for the effects that take one."""
    _, _, wanted, setting = EFFECT_INFO[effect]
    arguments = [channel for colour in colours[:wanted] for channel in colour]
    if setting:
        arguments.append(extra)
    getattr(_zone_target(device, zone), effect)(*arguments)
    startup.save("restore_persistence", True)  # OpenRazer remembers effects, but by default doesn't apply them again


def same_mouse(usb):
    """All USB ids of a mouse. By cable it often has another one than without."""
    try:
        from openrazer_daemon.hardware import mouse
        ids = {name: f"{kind.USB_VID:04X}:{kind.USB_PID:04X}" for name, kind in vars(mouse).items()
               if isinstance(kind, type) and getattr(kind, "USB_PID", None)}
    except Exception:
        return [usb]
    model = {re.sub(r"(Wired|Wireless|Receiver)(_Alternate)?$", "", name) for name, own in ids.items() if own == usb}
    return sorted({usb} | {own for name, own in ids.items() if re.sub(r"(Wired|Wireless|Receiver)(_Alternate)?$", "", name) in model})


class Jobs:
    """Runs jobs one at a time in the background; a newer job with the same key replaces one still waiting."""

    def __init__(self, on_error):
        self.on_error = on_error
        self._jobs = OrderedDict()
        self._running = False
        self._wake = threading.Condition()
        threading.Thread(target=self._run, daemon=True).start()

    def _submit(self, key, job):
        with self._wake:
            self._jobs.pop(key, None)
            self._jobs[key] = job
            self._wake.notify()

    def _run(self):
        while True:
            with self._wake:
                while not self._jobs:
                    self._wake.wait()
                _, job = self._jobs.popitem(last=False)
                self._running = True
            try:
                job()
            except startup.NotSaved as error:
                GLib.idle_add(self.on_error, f"This works now, but won't be kept after a restart: {error}")
            except Exception as error:
                if not_answering(error):
                    text = "the device isn't answering. Move it to wake it up, then try again."
                else:
                    traceback.print_exc()
                    text = str(error).strip().splitlines()[-1] if str(error).strip() else repr(error)
                GLib.idle_add(self.on_error, f"That change didn't go through: {text}")
                self.reload()  # show what the device really uses
            self._running = False

    def save_icon(self, icon):
        """The battery icon of one device, see battery_icons.py."""
        def job():
            battery_icons.save({**icon, "usb": sorted({usb for own in icon["usb"] for usb in same_mouse(own)})})
            service.ICONS.sync()
        self._submit(("icon", tuple(icon["usb"])), job)

    @property
    def busy(self):
        return self._running or bool(self._jobs)


class SoundBackend(Jobs):
    """Headsets and microphones that OpenRazer doesn't support. A mouse that sleeps doesn't hold these up."""

    def __init__(self, on_sounds, on_error):
        super().__init__(on_error)
        self._on_sounds, self._known, self._asking = on_sounds, None, None

    def reload(self):
        self._submit("look", self._look)

    def _look(self):
        if self._known is None:
            self._known = sound.known_to_openrazer()
        states = sound.find(self._known)
        for state in states:
            if state["usb"] == barracuda.USB:
                if not (self._asking and self._asking.is_alive()):
                    self._asking = threading.Thread(target=barracuda.refresh)  # not a daemon: it has to finish
                    self._asking.start()
                state["battery"], state["battery_allowed"] = barracuda.last(), barracuda.allowed()
        GLib.idle_add(self._on_sounds, states)

    def change(self, key, function, *arguments):
        self._submit(key, lambda: function(*arguments))


class Backend(Jobs):
    """Everything that goes through OpenRazer."""

    def __init__(self, on_devices, on_problem, on_error, on_profile):
        super().__init__(on_error)
        self._on_devices, self._on_problem, self._on_profile = on_devices, on_problem, on_profile
        self.editing = None  # the profile that every change goes into
        self._manager = None
        self._devices = {}
        self._submit("buttons", service.BUTTONS.sync)  # e.g. after the folder was moved
        self._submit("icons", service.ICONS.sync)
        self._submit("profiles", service.PROFILES.sync)
        self._bus = bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        bus.signal_subscribe(SWITCHER[2], SWITCHER[2], "Changed", SWITCHER[1], None, Gio.DBusSignalFlags.NONE,
                             lambda *arguments: self._profile_changed(*arguments[-1].unpack()))
        Gio.bus_watch_name_on_connection(bus, SWITCHER[0], Gio.BusNameWatcherFlags.NONE, lambda *_: self._ask_profile(),
                                         lambda *_: self._profile_changed("", False))
        for signal in ("device_added", "device_removed"):
            bus.signal_subscribe("org.razer", "razer.devices", signal, "/org/razer", None,
                                 Gio.DBusSignalFlags.NONE, lambda *_: self.reload())
        Gio.bus_watch_name_on_connection(bus, "org.razer", Gio.BusNameWatcherFlags.NONE,
                                         lambda *_: self.reload(), lambda *_: self._on_problem("daemon", ""))

    # -- jobs -----------------------------------------------------------------
    def reload(self):
        self._submit("reload", self._reload)

    def _reload(self):
        try:
            from openrazer.client import DaemonNotFound, DeviceManager
        except ImportError:
            GLib.idle_add(self._on_problem, "missing", "")
            return
        try:
            self._manager = DeviceManager()
            devices = list(self._manager.devices)
        except DaemonNotFound:
            GLib.idle_add(self._on_problem, "daemon", "")
            return
        self._devices = {str(d.serial): d for d in devices}
        manager = {"version": str(self._manager.daemon_version),
                   "sync": bool(self._manager.sync_effects),
                   "screensaver": bool(self._manager.turn_off_on_screensaver)}
        GLib.idle_add(self._on_devices, [read_device(d) for d in devices], manager)

    def check_awake(self, serial):
        """Read everything again if a sleeping device answers."""
        def job():
            device = self._devices.get(serial)
            if device is not None and is_awake(device):
                self._reload()
        self._submit((serial, "awake"), job)

    def change(self, serial, key, function, *arguments):
        """Apply a change to a device, e.g. change(serial, 'dpi', set_dpi, (800, 800))."""
        def job():
            device = self._devices.get(serial)
            if device is not None:
                function(device, *arguments)
                self._keep(device)
        self._submit((serial, key), job)

    def method(self, serial, key, name, value):
        """Call a setter method or property of the OpenRazer client device."""
        def apply(device):
            attribute = getattr(type(device), name, None)
            if isinstance(attribute, property):
                setattr(device, name, value)
            else:
                getattr(device, name)(value)
        self.change(serial, key, apply)

    def manager_option(self, name, value):
        """Turn one of the SWITCHES on or off, now and for the next start."""
        def job():
            setattr(self._manager, name, value)
            startup.save(SWITCHES[name], value)
        self._submit(("manager", name), job)

    def save_buttons(self, name, usb, actions):
        def job():
            buttons.save(name, same_mouse(usb), actions)
            for device in self._devices.values():
                if usb_of(device) == usb:
                    self._keep(device)
            service.BUTTONS.sync()
        self._submit(("buttons", usb), job)

    # -- macros ----------------------------------------------------------------
    def save_macro(self, macro):
        copy = {**macro, "steps": [list(s) for s in macro["steps"]]}
        self._submit(("macro", macro["id"]), lambda: macros.save(copy))

    def delete_macro(self, number):
        """Delete it, and set every button that plays it back to normal, in the profiles too."""
        def without(actions):
            return {name: a for name, a in actions.items() if a.get("do") != "macro" or a.get("value") != number}

        def in_profile(profile):
            for device in profile["devices"]:
                device["settings"]["buttons"] = without(device["settings"].get("buttons") or {})

        def job():
            for mouse in buttons.load():
                if without(mouse["buttons"]) != mouse["buttons"]:
                    buttons.save(mouse["name"], mouse["usb"], without(mouse["buttons"]))
            for profile in profiles.load():
                profiles.change(profile["id"], in_profile)
            macros.delete(number)
            service.BUTTONS.sync()
            self.reload()
        self._submit(("macro", number), job)

    # -- profiles --------------------------------------------------------------
    def _keep(self, device):
        """While a profile is being changed, every change also goes into it."""
        if self.editing:
            profiles.store(self.editing, device)

    def _ask_profile(self):
        def answered(bus, result):
            try:
                self._profile_changed(*bus.call_finish(result).unpack())
            except GLib.Error:
                pass  # it stopped again; the watch tells
        self._bus.call(*SWITCHER, "State", None, None, Gio.DBusCallFlags.NO_AUTO_START, 3000, None, answered)

    def _profile_changed(self, active, held):
        self.editing = active if held and active else None
        self._on_profile(active, held)

    def _switcher(self, method, values=None):
        self._bus.call_sync(*SWITCHER, method, values, None, Gio.DBusCallFlags.NO_AUTO_START, 5000, None)

    def add_profile(self, program, callback):
        """A new profile that starts with the present settings of every device."""
        def job():
            number = profiles.add(program)
            try:
                self._complete(number)
            finally:  # also when a device is asleep; it gets into the profile later
                GLib.idle_add(callback, number)
                service.PROFILES.sync()
        self._submit("add profile", job)

    def _complete(self, number):
        """Give a profile the present settings of the devices that aren't in it yet."""
        profile = profiles.of(number)
        for device in self._devices.values():
            if profile and not profiles.entry(profile["devices"], usb_of(device)):
                try:
                    profiles.store(number, device)
                except profiles.Asleep:
                    raise RuntimeError(f"{device.name} is asleep. Move it, then try again") from None

    def edit_profile(self, number):
        """Switch to a profile until finish_profile(). on_profile tells when the devices are ready."""
        def job():
            self._complete(number)
            service.PROFILES.sync()
            self._switcher("Hold", GLib.Variant("(s)", (number,)))
        self._submit("edit profile", job)

    def finish_profile(self):
        def job():
            number, self.editing = self.editing, None
            try:
                if number:
                    for device in self._devices.values():  # e.g. the DPI stage chosen with the button on the mouse
                        profiles.store(number, device)
            finally:
                self._switcher("Release")
        self._submit("finish profile", job)

    def change_profile(self, number, function):
        """function(profile) changes its name or its games; None deletes it."""
        def job():
            profiles.change(number, function) if function else profiles.delete(number)
            service.PROFILES.sync()
            service.BUTTONS.sync()
        self._submit(("profile", number), job)

    def read(self, serial, names, callback):
        """Re-read a few values: 'dpi', 'stages' or 'battery'."""
        def job():
            device = self._devices.get(serial)
            if device is None:
                return
            values = {}
            try:
                if "dpi" in names and device.has("dpi"):
                    values["dpi"] = tuple(device.dpi)
                if "stages" in names and device.has("dpi_stages"):
                    values["stages"] = device.dpi_stages
                if "battery" in names and device.has("battery"):
                    level, charging = device.battery_level, device.is_charging
                    if level > 0 or charging:
                        values["battery"], values["charging"] = level, charging
            except Exception as error:  # asleep or just unplugged; the next read tries again
                if not not_answering(error):
                    print("Reading the device failed:", error)
            GLib.idle_add(callback, serial, values)
        self._submit((serial, "read", tuple(names)), job)
