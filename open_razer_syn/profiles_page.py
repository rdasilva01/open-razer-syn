"""The page with your profiles: which game switches to which settings."""
from gi.repository import GLib, Gtk, Pango

from . import buttons, games, profiles
from .backend import EFFECT_INFO
from .widgets import Card, box, clear, label, short_name


def summary(settings):
    """The settings of one device in a few words"""
    active, stages = settings.get("stages") or (0, [])
    dpi = settings.get("dpi")
    words = []
    if len(stages) > 1:
        words.append(" · ".join(_dpi(s) for s in stages) + f" DPI, starts at {_dpi(stages[active - 1])}")
    elif dpi or stages:
        words.append(_dpi(stages[0] if stages else dpi) + " DPI")
    if settings.get("poll_rate"):
        words.append(f"{settings['poll_rate']} Hz")
    changed = len(settings.get("buttons") or ())
    if changed:
        words.append(f"{changed} changed button" + ("s" if changed > 1 else ""))
    effects = dict.fromkeys(EFFECT_INFO[z["effect"]][1] for z in settings.get("zones", {}).values() if z["effect"] in EFFECT_INFO)
    if effects:
        words.append("Lighting: " + ", ".join(effects).lower())
    return words


def _dpi(value):
    x, y = value
    return str(x) if not y or x == y else f"{x} × {y}"


def _of_state(state):
    """What the window knows about a device, in the form that profiles use"""
    return {"stages": state["stages"], "dpi": state["dpi"], "poll_rate": state["poll_rate"], "buttons": buttons.of(state["usb"]),
            "zones": {z["id"]: z for z in state["zones"]}}


class ProfilesPage(Gtk.Box):
    def __init__(self, backend, edit):
        super().__init__(spacing=24)
        self.add_css_class("page")
        self.backend, self.edit, self.states, self.active, self.chosen, self.adding = backend, edit, [], "", "", None
        self.list, self.right = box(vertical=True, spacing=8), box(vertical=True, spacing=16)
        card = Card("Profiles", "Your devices switch to other settings by themselves while a game is in front.")
        card.append(self.list)
        new = Gtk.Button(label="+  New profile")
        new.add_css_class("ghost")
        new.connect("clicked", lambda *_: self.choose_game())
        card.append(new)
        for column, width in ((box(card, vertical=True), 420), (self.right, 480)):
            scroller = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER, child=column, width_request=width, hexpand=column is self.right)
            self.append(scroller)

    def show(self, states, active):
        self.states, self.active = states, active
        self.set_sensitive(True)
        self.refresh()

    def refresh(self):
        self.profiles = profiles.load()
        if self.chosen not in [p["id"] for p in self.profiles]:
            self.chosen = ""
        clear(self.list)
        self.rows = {}
        for number, name, programs in [("", "Normal", [])] + [(p["id"], p["name"], p["programs"]) for p in self.profiles]:
            text = label(name, "row-title")
            text.set_ellipsize(Pango.EllipsizeMode.END)
            text.set_hexpand(True)
            row = Gtk.Button(child=box(self._icon(programs[0] if programs else None, 28), text, label("ACTIVE" if number == self.active else "", "now"), spacing=12))
            row.add_css_class("stage")
            if number == self.chosen and self.adding is None:
                row.add_css_class("active")
            row.connect("clicked", lambda _b, n=number: self.choose(n))
            self.rows[number] = row
            self.list.append(row)
        if self.adding is None:
            self._details()

    def choose(self, number):
        self.chosen, self.adding = number, None
        self.refresh()

    def _icon(self, program, size):
        theme = Gtk.IconTheme.get_for_display(self.get_display())
        names = [f"steam_icon_{program['steam']}"] if program and "steam" in program else [program["class"], program["class"].split(".")[-1]] if program and "class" in program else []
        names += ["input-gaming-symbolic"] if program else ["input-mouse-symbolic"]
        image = Gtk.Image.new_from_icon_name(next((n for n in names if theme.has_icon(n)), names[-1]))
        image.set_pixel_size(size)
        return image

    # -- one profile ------------------------------------------------------------------
    def _details(self):
        clear(self.right)
        profile = next((p for p in self.profiles if p["id"] == self.chosen), None)
        now = {s["usb"]: _of_state(s) for s in self.states if not s["asleep"]}
        if profile is None:
            card = Card("Normal", "Used whenever none of your games is in front. You change it on the pages of your devices, as always.")
            if not self.active:
                for state in self.states:
                    card.append(self._device(state["name"], summary(now[state["usb"]]) if state["usb"] in now else ["asleep"]))
            self.right.append(card)
            if not self.profiles:
                self.right.append(self._how())
            return

        card = Card("Switches on with")
        for program in profile["programs"]:
            kind = label("Steam game" if "steam" in program else "Window", "hint", xalign=1)
            kind.set_hexpand(True)
            row = box(self._icon(program, 24), label(program["name"], "row-title"), kind, spacing=12, classes=("stage",))
            remove = Gtk.Button(icon_name="window-close-symbolic", valign=Gtk.Align.CENTER, tooltip_text=f"Remove {program['name']}",
                                sensitive=len(profile["programs"]) > 1)
            remove.add_css_class("remove")
            remove.connect("clicked", lambda _b, p=program: self._remove(profile["id"], p))
            row.append(remove)
            card.append(row)
        more = Gtk.Button(label="+  Another game or program")
        more.add_css_class("ghost")
        more.connect("clicked", lambda *_: self.choose_game(profile["id"]))
        card.append(more)
        self.right.append(card)

        card = Card("Settings")
        for device in profile["devices"]:
            card.append(self._device(device["name"], summary(device["settings"])))
        same = all(summary(d["settings"]) == summary(now[u]) for d in profile["devices"] for u in d["usb"] if u in now)
        if same and not self.active:
            card.append(label("These are still your normal settings. Change them to make a difference in the game.", "hint", "notice", wrap=True))
        change = Gtk.Button(label="Change these settings")
        change.add_css_class("primary")
        change.connect("clicked", lambda *_: self.edit(profile["id"]))
        self.delete = Gtk.Button(label="Delete profile")
        self.delete.add_css_class("ghost")
        self.delete.connect("clicked", lambda *_: self._delete(profile["id"]))
        actions = box(change, self.delete, spacing=8)
        change.set_hexpand(True)
        card.append(actions)
        self.right.append(card)

    @staticmethod
    def _device(name, words):
        text = box(label(short_name(name)[0], "row-title"), vertical=True, spacing=2)
        for word in words:
            text.append(label(word, "hint", wrap=True))
        return text

    @staticmethod
    def _how():
        card = Card("How it works")
        for number, text in enumerate(("Press “New profile” and choose a game.", "Change the settings you want to have in that game.",
                                       "Play. Your normal settings come back when you leave the game."), 1):
            card.append(box(label(str(number), "stage-number", xalign=.5), label(text, "row-title", wrap=True), spacing=12))
        return card

    def _remove(self, number, program):
        self.backend.change_profile(number, lambda p: p["programs"].remove(program))
        self._soon()

    def _delete(self, number):
        if self.delete.get_label() != "Really delete it?":
            self.delete.set_label("Really delete it?")
            return
        self.backend.change_profile(number, None)
        self.chosen = ""
        self._soon()

    def _soon(self):
        """Show the change once it is saved."""
        def look():
            if self.backend.busy:
                return True
            self.refresh()
            return False
        GLib.timeout_add(30, look)

    # -- choosing a game ------------------------------------------------------------------
    def choose_game(self, number=""):
        """number: the profile that gets another game, or "" for a new one"""
        self.adding = number
        self.refresh()
        clear(self.right)
        used = [program for p in self.profiles for program in p["programs"]]
        steam = [g for g in games.steam_games() if not any(games.same(g, u) for u in used)]
        opened = [g for g in games.open_now() if not any(games.same(g, u) for u in used + steam)]
        for title, hint, found in (("Steam games", None, steam), ("Open right now", "Not in the list? Start the game, then press “Look again”.", opened)):
            card = Card(title, hint)
            for program in found:
                row = Gtk.Button(child=box(self._icon(program, 24), label(program["name"], "row-title"), spacing=12))
                row.add_css_class("stage")
                row.connect("clicked", lambda _b, p=program: self._picked(p))
                card.append(row)
            if found is opened:
                again = Gtk.Button(label="Look again")
                again.add_css_class("ghost")
                again.connect("clicked", lambda *_: self.choose_game(number))
                card.append(again)
            if found or found is opened:
                self.right.append(card)

    def _picked(self, program):
        number, self.adding = self.adding, None
        if number:
            self.backend.change_profile(number, lambda p: p["programs"].append(program))
            self._soon()
        else:
            self.backend.add_profile(program, self._added)

    def _added(self, number):
        self.choose(number)
        return False
