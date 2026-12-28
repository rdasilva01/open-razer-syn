"""Macros: keys and mouse clicks that are played one after another.

The app writes macros.json, the helper plays what is in it. A macro is
    {"id": "1a2b3c4d", "name": "Copy all", "fixed": null, "steps": [["down", 30], ["wait", 80], ["up", 30]]}
Keys and mouse buttons have their Linux codes, a pause is in milliseconds. If "fixed" is a number, it is used between
all steps instead of the recorded pauses.
"""
import json
import os
import threading
import uuid

from . import buttons

PLAY = {"once": "Once", "times": "Several times", "hold": "While held", "toggle": "On / off"}
MAX_STEPS, MAX_WAIT, MAX_TIMES = 500, 60000, 99
FIXED = (10, 5000, 50)  # ms: shortest, longest, at first
GAP = 20                # ms before it starts over, so that every repetition counts and nothing runs wild
_lock = threading.RLock()


def path():
    return os.path.join(os.path.dirname(buttons.path()), "macros.json")


def _is_code(code):
    return type(code) is int and (0 < code <= buttons.MAX_KEY or code in buttons.CLICK_CODES)


def clean_steps(steps):
    """Pauses only between two steps and never two in a row. Everything that goes down also comes up again."""
    result, down = [], []
    for step in steps:
        kind, value = step
        if kind == "wait" and type(value) is int and value > 0 and result:
            if result[-1][0] == "wait":
                value += result.pop()[1]
            result.append(["wait", min(value, MAX_WAIT)])
        elif kind == "down" and _is_code(value) and value not in down and len(result) < MAX_STEPS:
            down.append(value)
            result.append([kind, value])
        elif kind == "up" and value in down:
            down.remove(value)
            result.append([kind, value])
    if result and result[-1][0] == "wait":
        result.pop()
    return result + [["up", code] for code in reversed(down)]


def clean(macro):
    fixed = macro.get("fixed")
    return {"id": str(macro["id"]), "name": str(macro["name"]), "steps": clean_steps(macro["steps"]),
            "fixed": min(max(fixed, FIXED[0]), FIXED[1]) if type(fixed) is int else None}


def timeline(macro):
    """The steps with the pauses they are played with, also the one before it starts over."""
    if macro["fixed"] is None:
        return macro["steps"] + [["wait", GAP]] if macro["steps"] else []
    return [part for step in macro["steps"] if step[0] != "wait" for part in (step, ["wait", macro["fixed"]])]


def length(macro):
    """In milliseconds, from the first step to the last"""
    return sum(value for kind, value in timeline(macro)[:-1] if kind == "wait")


def uses_mouse(steps):
    return any(kind == "down" and value in buttons.CLICK_CODES for kind, value in steps)


def without(steps, index):
    """Take out one step. A press and its release belong together."""
    kind, value = steps[index]
    gone = {index}
    if kind == "down":
        gone.add(next(i for i in range(index, len(steps)) if steps[i] == ["up", value]))
    elif kind == "up":
        gone.add(next(i for i in range(index, -1, -1) if steps[i] == ["down", value]))
    return clean_steps([s for i, s in enumerate(steps) if i not in gone])


def load():
    try:
        with open(path(), encoding="utf-8") as file:
            return [clean(macro) for macro in json.load(file)["macros"]]
    except FileNotFoundError:
        return []
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print(f"{path()} can't be read: {error}", flush=True)
        return []


def new(name):
    return {"id": uuid.uuid4().hex[:8], "name": name, "steps": [], "fixed": None}


def save(macro):
    """Add this macro, or replace the one with the same id."""
    with _lock:
        everything, macro = load(), clean(macro)
        place = next((i for i, m in enumerate(everything) if m["id"] == macro["id"]), len(everything))
        everything[place:place + 1] = [macro]
        buttons.write(path(), {"macros": everything})


def delete(number):
    with _lock:
        buttons.write(path(), {"macros": [m for m in load() if m["id"] != number]})


def describe(macro):
    """'4 presses · 850 ms'"""
    count = sum(kind == "down" for kind, _ in macro["steps"])
    if not count:
        return "empty"
    time = length(macro)
    return f"{count} press{'es' if count > 1 else ''} · " + (f"{time} ms" if time < 1000 else f"{time / 1000:.1f} s")
