"""Profiles: other settings for your devices while a certain game is in front.

Two files:
    profiles.json   the profiles, with the settings of every device in them. The app writes it.
    normal.json     your normal settings, but only while a device has the ones of a profile. switcher.py writes it
                    before it changes anything, so they come back even after a crash or a power cut.

Not in a profile: low power mode and the sleep timer. They have nothing to do with a game, and OpenRazer can't
set every value that a device came with.
"""
import json
import os
import tempfile
import threading
import uuid

from . import backend, buttons

SIMPLE = ("scroll_mode", "scroll_acceleration", "scroll_smart_reel")
_lock = threading.RLock()


class Asleep(Exception):
    """The device doesn't answer at the moment."""


def path():
    return os.path.join(os.path.dirname(buttons.path()), "profiles.json")


def normal_path():
    folder = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(folder, "open-razer-syn", "normal.json")


# --- files ------------------------------------------------------------------------

def _write(file, content):
    folder = os.path.dirname(file)
    os.makedirs(folder, exist_ok=True)
    handle, new = tempfile.mkstemp(dir=folder, prefix="." + os.path.basename(file) + "-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as f:
            json.dump(content, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())  # so that it survives a power cut
        os.replace(new, file)
    except BaseException:
        os.unlink(new)
        raise


def _read(file, key, clean):
    try:
        with open(file, encoding="utf-8") as f:
            return [clean(entry) for entry in json.load(f)[key]]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"{file} can't be read: {error}", flush=True)
        return []


def _clean_device(device):
    return {"name": str(device["name"]), "usb": sorted(str(usb).upper() for usb in device["usb"]), "settings": dict(device["settings"])}


def _clean(profile):
    programs = [{k: str(p[k]) for k in ("name", "steam", "class", "title") if k in p} for p in profile["programs"]]
    return {"id": str(profile["id"]), "name": str(profile["name"]), "programs": [p for p in programs if len(p) > 1],
            "devices": [_clean_device(d) for d in profile["devices"]]}


def load():
    """Every profile as {"id", "name", "programs": see games.py, "devices": [{"name", "usb", "settings"}]}"""
    return _read(path(), "profiles", _clean)


def load_normal():
    return _read(normal_path(), "devices", _clean_device)


def save_normal(devices):
    if devices:
        _write(normal_path(), {"devices": devices})
    elif os.path.exists(normal_path()):
        os.unlink(normal_path())


def of(number):
    return next((p for p in load() if p["id"] == number), None)


def change(number, function):
    """Change one profile with function(profile). Nothing happens if it was deleted in the meantime."""
    with _lock:
        everything = load()
        for profile in everything:
            if profile["id"] == number:
                function(profile)
                _write(path(), {"profiles": everything})


def add(program):
    """A new profile without settings. Returns its id."""
    with _lock:
        number = uuid.uuid4().hex[:8]
        _write(path(), {"profiles": load() + [{"id": number, "name": program["name"], "programs": [program], "devices": []}]})
    return number


def delete(number):
    with _lock:
        _write(path(), {"profiles": [p for p in load() if p["id"] != number]})


def entry(devices, usb):
    """The part for the device with this USB id"""
    return next((d for d in devices if usb in d["usb"]), None)


def store(number, device):
    """Put the present settings of a device into a profile."""
    settings, usb = read(device), backend.usb_of(device)

    def put(profile):
        old = entry(profile["devices"], usb)
        if old:
            old["settings"] = settings
        else:
            profile["devices"].append({"name": str(device.name), "usb": backend.same_mouse(usb), "settings": settings})
    change(number, put)


# --- devices ----------------------------------------------------------------------

def _plain(value):
    """The way it looks after it was in a file: lists instead of tuples"""
    return json.loads(json.dumps(value))


def read(device):
    """The settings of a device that belong in a profile."""
    if not backend.is_awake(device):
        raise Asleep(str(device.name))
    try:
        settings = {"buttons": buttons.of(backend.usb_of(device))}
        if device.has("dpi"):
            settings["dpi"] = [int(v) for v in device.dpi]
            if not any(settings["dpi"]):
                raise Asleep(str(device.name))
        if device.has("dpi_stages"):
            active, stages = device.dpi_stages
            settings["stages"] = [int(active), [[int(x), int(y)] for x, y in stages]]
        if device.has("poll_rate"):
            settings["poll_rate"] = int(device.poll_rate)
        for name in SIMPLE:
            if device.has(name):
                settings[name] = getattr(device, name)
        zones = {zone["id"]: {key: zone[key] for key in ("effect", "colours", "extra", "brightness")} for zone in backend.read_zones(device)}
    except Asleep:
        raise
    except Exception as error:
        if backend.not_answering(error):
            raise Asleep(str(device.name)) from error
        raise
    if zones:
        settings["zones"] = zones
    return _plain(settings)


def apply(device, wanted, now=None):
    """Bring a device to these settings. Only sends what is different, because some of it is stored in the device.
    now: its present settings if they were read a moment ago; asking a wireless mouse takes a while."""
    now = now or read(device)
    try:
        if "poll_rate" in now and wanted.get("poll_rate") not in (None, now["poll_rate"]):
            backend.set_poll_rate(device, wanted["poll_rate"])
        dpi = now.get("dpi")
        if now.get("stages") and wanted.get("stages") and wanted["stages"] != now["stages"]:
            active, stages = wanted["stages"]
            backend.set_stages(device, active, stages)
            dpi = stages[active - 1]
        if dpi and wanted.get("dpi") and wanted["dpi"] != dpi:
            backend.set_dpi(device, wanted["dpi"])
        for name in SIMPLE:
            if name in now and wanted.get(name) not in (None, now[name]):
                setattr(device, name, wanted[name])
        for zone, light in wanted.get("zones", {}).items():
            before = now.get("zones", {}).get(zone)
            if before is None:
                continue
            count = backend.EFFECT_INFO[light["effect"]][2] if light["effect"] in backend.EFFECT_INFO else 0
            if light["effect"] and [light["effect"], light["extra"], light["colours"][:count]] != [before["effect"], before["extra"], before["colours"][:count]]:
                backend.set_effect(device, zone, light["effect"], light["colours"], light["extra"])
            if light["brightness"] not in (None, before["brightness"]):
                backend.set_brightness(device, zone, light["brightness"])
    except Exception as error:
        if backend.not_answering(error):
            raise Asleep(str(device.name)) from error
        raise
    if buttons.clean(wanted.get("buttons", {})) != now["buttons"]:
        buttons.save(str(device.name), backend.same_mouse(backend.usb_of(device)), wanted.get("buttons", {}))
