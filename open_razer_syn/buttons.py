"""What each mouse button does: the names, the codes and the settings file.

Used by the app, which writes the file, and by the helper, which follows it.

An action is one of
    {"do": "mouse", "value": "middle"}                       click like another mouse button
    {"do": "keys", "value": [29, 46], "label": "Ctrl + C"}   hold these keys (Linux key codes)
    {"do": "dpi", "value": "up"}                             change the DPI stage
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


def save(name, usb, actions):
    """usb: all ids of this mouse; it can have one by cable and another one without."""
    devices = [d for d in load() if not set(usb) & set(d["usb"])]
    if clean(actions):
        devices.append({"name": name, "usb": sorted(usb), "buttons": clean(actions)})
    folder = os.path.dirname(path())
    os.makedirs(folder, exist_ok=True)
    # Written next to it and then swapped, so the helper never sees half a file.
    handle, new = tempfile.mkstemp(dir=folder, prefix=".buttons-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as file:
            json.dump({"devices": devices}, file, indent=2, ensure_ascii=False)
        os.replace(new, path())
    except BaseException:
        os.unlink(new)
        raise
