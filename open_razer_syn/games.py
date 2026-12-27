"""Finds games: the ones installed with Steam, and any other program by its window.

A program is one of
    {"name": "Path of Exile 2", "steam": "2694490"}
    {"name": "Minecraft", "class": "minecraft"}          the class of its window, without a version number
    {"name": "Some game", "title": "Some game"}          for windows whose class says nothing
"""
import glob
import os
import re

from .windows import Windows

STEAM = ("~/.steam/steam", "~/.local/share/Steam", "~/.var/app/com.valvesoftware.Steam/.local/share/Steam", "~/snap/steam/common/.local/share/Steam")
TOOLS = re.compile(r"Proton\b|Steam Linux Runtime|Steamworks Common|SteamVR\b")
VAGUE = {"steam_app_0", "steam_app_default", "wine", "java", ""}
NOT_GAMES = {"org.openrazersyn.app", "gjs", "steam", "steamwebhelper"}  # this app, the desktop itself and Steam


def _values(path, key):
    try:
        with open(path, encoding="utf-8", errors="replace") as file:
            return re.findall(rf'^\s*"{key}"\s+"((?:[^"\\]|\\.)*)"', file.read(), re.MULTILINE | re.IGNORECASE)
    except OSError:
        return []


def steam_games():
    """Every installed Steam game as a program, in alphabetical order."""
    folders = []
    for steam in dict.fromkeys(os.path.realpath(os.path.expanduser(s)) for s in STEAM):
        folders += [steam] + [p.replace("\\\\", "\\") for p in _values(f"{steam}/steamapps/libraryfolders.vdf", "path")]
    found = {}
    for folder in dict.fromkeys(map(os.path.realpath, folders)):
        for file in glob.glob(glob.escape(folder) + "/steamapps/appmanifest_*.acf"):
            number, name = _values(file, "appid"), _values(file, "name")
            if number and name and not TOOLS.match(name[0]):
                found[number[0]] = name[0].replace('\\"', '"')
    return sorted(({"name": name, "steam": number} for number, name in found.items()), key=lambda g: g["name"].lower())


def _without_version(text):
    """'Minecraft* 1.21.4' -> 'Minecraft', so that an update of the game changes nothing"""
    return re.sub(r"[\s*]+v?\d+(\.\d+)+[\s*]*$", "", text).strip(" *") or text


def _nice(window_class, title):
    """A name for people. Window classes like csgo_linux64 or PathOfExile.exe aren't one, but then the title is."""
    if title and re.search(r"_|\.(exe|x86|x86_64)$", window_class, re.IGNORECASE):
        return _without_version(title)
    name = _without_version(window_class)
    name = name.split(".")[-1] if re.fullmatch(r"\w+(\.[\w-]+){2,}", name) else name
    return name[:1].upper() + name[1:]


def program_of(window):
    """How to recognise this window again."""
    number = window["steam"] or next(iter(re.findall(r"^steam_app_([1-9]\d*)$", window["class"])), None)
    title = window["title"].strip()
    if number:
        return {"name": title or f"Steam game {number}", "steam": number}
    if window["class"].lower() in VAGUE:
        return {"name": title, "title": title} if title else None
    return {"name": _nice(window["class"], title), "class": _without_version(window["class"]).lower()}


def matches(program, window):
    other = program_of(window) if window else None
    return bool(other) and any(key in program and program[key] == other.get(key) for key in ("steam", "class", "title"))


def open_now():
    """The programs that have a window at the moment."""
    try:
        windows = Windows()
    except OSError:
        return []
    try:
        everything = windows.everything()
    finally:
        windows.close()
    names, found = {g["steam"]: g["name"] for g in steam_games()}, []
    for window in everything:
        program = program_of(window) if window["class"].lower() not in NOT_GAMES else None
        if program and not any(same(program, p) for p in found):
            found.append({**program, "name": names.get(program.get("steam"), program["name"])})
    return sorted(found, key=lambda p: p["name"].lower())


def same(one, other):
    return any(key in one and one[key] == other.get(key) for key in ("steam", "class", "title"))
