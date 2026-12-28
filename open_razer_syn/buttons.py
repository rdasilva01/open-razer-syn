"""What each mouse button does: the names, the codes and the settings file.

Used by the app, which writes the file, and by the helper, which follows it.

An action is one of
    {"do": "mouse", "value": "middle"}                       click like another mouse button
    {"do": "keys", "value": [29, 46], "label": "Ctrl + C"}   hold these keys (Linux key codes)
    {"do": "dpi", "value": "up"}                             change the DPI stage
    {"do": "macro", "value": "1a2b3c4d", "play": "once"}     play this macro, see macros.py; "times": 3 if it plays several times
    {"do": "off"}                                            nothing
"""
import json
import os
import tempfile

# (name, label, number the mouse uses for it, what Linux makes of it)
BUTTONS = [
    ("left", "Left button", 0x90001, 0x110),
    ("right", "Right button", 0x90002, 0x111),
    ("middle", "Wheel click", 0x90003, 0x112),
    ("forward", "Front side button", 0x90005, 0x114),
    ("back", "Rear side button", 0x90004, 0x113),
]
NAMES = [button[0] for button in BUTTONS]
CLICK_CODES = {code: name for name, _, _, code in BUTTONS}
CLICKS = {"left": "Left click", "right": "Right click", "middle": "Middle click", "forward": "Forward", "back": "Back"}
STAGES = {"up": "Next stage", "down": "Previous stage", "cycle": "Next, then start over"}
MEDIA = [("Volume up", [115]), ("Volume down", [114]), ("Mute sound", [113]), ("Mute microphone", [190]),
         ("Play / pause", [164]), ("Next track", [163]), ("Previous track", [165])]
MAX_KEY = 248  # the last ordinary keyboard key


def path():
    folder = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(folder, "open-razer-syn", "buttons.json")


def _valid(action):
    if not isinstance(action, dict):
        return False
    kind, value = action.get("do"), action.get("value")
    if kind == "keys":
        return isinstance(value, list) and 0 < len(value) <= 8 and all(type(k) is int and 0 < k <= MAX_KEY for k in value)
    if kind == "macro":
        return isinstance(value, str) and action.get("play") in ("once", "times", "hold", "toggle") and \
            (action["play"] != "times" or type(action.get("times")) is int and 0 < action["times"] < 100)
    return kind == "off" or isinstance(value, str) and value in {"mouse": CLICKS, "dpi": STAGES}.get(kind, ())


def can_click(actions):
    """Without a left click anywhere, the mouse could no longer be used to undo it."""
    return any(actions.get(name, {"do": "mouse", "value": name}) == {"do": "mouse", "value": "left"} for name in NAMES)


def clean(actions):
    """Only the buttons that really do something else than usual. Anything odd is left out."""
    actions = {name: action for name, action in (actions.items() if isinstance(actions, dict) else ())
               if name in NAMES and _valid(action) and action != {"do": "mouse", "value": name}}
    if not can_click(actions):
        actions.pop("left", None)
    return actions


def load():
    """Every mouse in the settings file, as a list of {"name", "usb", "buttons"}."""
    try:
        with open(path(), encoding="utf-8") as file:
            devices = json.load(file)["devices"]
        return [{"name": str(d.get("name", "")), "usb": [str(usb).upper() for usb in d["usb"]], "buttons": clean(d["buttons"])}
                for d in devices]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"{path()} can't be read, so all buttons work as usual: {error}", flush=True)
        return []


def of(usb):
    """The changed buttons of the mouse with this USB id, such as 1532:00DF."""
    return next((d["buttons"] for d in load() if usb in d["usb"]), {})


def write(file, content):
    """Written next to it and then swapped, so nobody ever sees half a file."""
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


def save(name, usb, actions):
    """usb: all ids of this mouse; it can have one by cable and another one without."""
    devices = [d for d in load() if not set(usb) & set(d["usb"])]
    if clean(actions):
        devices.append({"name": name, "usb": sorted(usb), "buttons": clean(actions)})
    write(path(), {"devices": devices})
