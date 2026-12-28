"""The main window: top bar, dashboard, device view, settings and messages."""
import subprocess
import time

from gi.repository import Gio, GLib, Gtk

from . import __version__, profiles
from .macros_page import MacrosPage
from .pages import ButtonsPage, DevicePage, LightingPage, PerformancePage, PowerPage
from .profiles_page import ProfilesPage
from .sound_page import KINDS, SoundView, sound_name
from .widgets import PURPLE, Card, DeviceArt, SwitchRow, box, clear, label, short_name, tab

LIVE_SECONDS = 3        # how often the DPI is re-read while the Performance page is in front
BATTERY_SECONDS = 300   # how often the battery is re-read while the window is open
SOUND_SECONDS = 2       # how often volumes and new headsets or microphones are looked up while the window is in front
EDIT_PATIENCE = 4000    # ms until the app says that a device has to be woken up to change a profile
ASLEEP_SECONDS = 10     # how often a sleeping device is tried again; moving the mouse tries at once


class DeviceView(Gtk.Box):
    """Sub-navigation, the pages and the status bar for one device."""

    def __init__(self, backend, state, in_profile=False):
        """in_profile: only show the pages whose settings belong to a profile"""
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.backend, self.state = backend, state
        self.name, self.connection = short_name(state["name"])
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=140, vexpand=True)
        self.tabs, self.pages = {}, {}
        if state["asleep"]:
            self.append(self._sleep_page())
            return
        nav = box(classes=("subnav",))
        for kind in (PerformancePage, ButtonsPage, LightingPage) if in_profile else (PerformancePage, ButtonsPage, LightingPage, PowerPage, DevicePage):
            if kind.wanted(state):
                self.pages[kind.title] = page = kind(backend, state)
                self.stack.add_named(page, kind.title)
                self.tabs[kind.title] = button = tab(kind.title, lambda t=kind.title: self.open(t))
                nav.append(button)
        self.append(nav)
        self.append(self.stack)
        self.append(self._status_bar())
        if self.pages:
            self.open(next(iter(self.pages)))

    def open(self, title):
        self.stack.set_visible_child_name(title)
        for name, button in self.tabs.items():
            button.set_active(name == title)

    def _sleep_page(self):
        art = DeviceArt(self.state["type"], width=230, height=300)
        art.set_colours([])
        art.set_opacity(.55)
        title = f"{self.name} is asleep" if self.state["wireless"] else f"{self.name} isn't answering"
        text = ("Move it or press a button to wake it up. If nothing happens, check that it's switched on and charged."
                if self.state["wireless"] else "Unplug it and plug it back in.")
        body = label(text, "message-text", xalign=.5, wrap=True)
        body.set_justify(Gtk.Justification.CENTER)
        body.set_max_width_chars(60)
        page = box(art, label(title, "message-title", xalign=.5, wrap=True), body, vertical=True, spacing=12)
        page.set_vexpand(True)
        page.set_valign(Gtk.Align.CENTER)
        page.set_halign(Gtk.Align.CENTER)
        return page

    def _status_bar(self):
        bar = Gtk.CenterBox()
        bar.add_css_class("statusbar")
        bar.set_start_widget(box(label("●", "dot"), label(self.name, "status-name"),
                                 label(self.connection.upper(), "caption"), spacing=10))
        self.battery = label("", "status-name")
        self.battery_bar = Gtk.LevelBar(min_value=0, max_value=100, valign=Gtk.Align.CENTER, width_request=64)
        for offset in ("low", "high", "full"):
            self.battery_bar.remove_offset_value(offset)
        if self.state["battery"] is not None:
            bar.set_end_widget(box(self.battery_bar, self.battery, spacing=10))
            self.show_battery(self.state["battery"], self.state["charging"])
        return bar

    def show_battery(self, level, charging):
        self.battery_bar.set_value(level)
        for name in ("charging", "low", "medium"):
            self.battery_bar.remove_css_class(name)
        state = "charging" if charging else "low" if level < 20 else "medium" if level < 50 else None
        if state:
            self.battery_bar.add_css_class(state)
        self.battery.set_text(f"{level}%" + (" · Charging" if charging else ""))
        if "Power" in self.pages:
            self.pages["Power"].show_battery(level, charging)


class Window(Gtk.ApplicationWindow):
    def __init__(self, application, make_backend, make_sound_backend):
        super().__init__(application=application, title="Open Razer Syn", default_width=1160, default_height=720)
        self.set_size_request(1020, 600)
        self.add_css_class("syn")
        self.views, self.manager, self.current = {}, None, "home"
        self.states, self.sounds, self.sound_views = [], [], {}
        self.active, self.editing, self.profiles_page, self.macros_page = "", False, None, None  # active: the profile the devices have now
        self.nav = box(classes=("nav",))
        self.set_titlebar(self._top_bar())
        self.stack = Gtk.Stack(transition_type=Gtk.StackTransitionType.CROSSFADE, transition_duration=140)
        self.toast = label("", "toast", xalign=.5, wrap=True)
        self.revealer = Gtk.Revealer(child=self.toast, halign=Gtk.Align.CENTER, valign=Gtk.Align.END, margin_bottom=64,
                                     transition_type=Gtk.RevealerTransitionType.CROSSFADE, can_target=False)
        overlay = Gtk.Overlay(child=self.stack)
        overlay.add_overlay(self.revealer)
        action = Gio.SimpleAction.new("macro", GLib.VariantType.new("s"))  # the Buttons page opens a macro with it
        action.connect("activate", lambda _a, number: self._open_macro(number.unpack()))
        self.add_action(action)
        self.banner = box(spacing=12, classes=("banner",))
        self.banner.set_visible(False)
        overlay.set_vexpand(True)
        self.set_child(box(self.banner, overlay, vertical=True))
        self._message("Looking for your devices…", "")
        self.sound_backend = make_sound_backend(self.show_sounds, self.show_error)
        self.sound_backend.reload()
        self.backend = make_backend(self.show_devices, self.show_problem, self.show_error, self.show_profile)
        GLib.timeout_add_seconds(SOUND_SECONDS, self._look_for_sounds)
        GLib.timeout_add_seconds(LIVE_SECONDS, self._live)
        GLib.timeout_add_seconds(BATTERY_SECONDS, self._battery)
        GLib.timeout_add_seconds(ASLEEP_SECONDS, self._wake_up)
        motion = Gtk.EventControllerMotion(propagation_phase=Gtk.PropagationPhase.CAPTURE)
        motion.connect("motion", lambda *_: self._moved())
        self.add_controller(motion)
        self._last_try = 0

    def _top_bar(self):
        logo = Gtk.Image.new_from_icon_name("org.openrazersyn.App")
        logo.set_pixel_size(24)
        self.settings = Gtk.ToggleButton(icon_name="emblem-system-symbolic", tooltip_text="Settings")
        self.settings.add_css_class("icon-button")
        self.settings.connect("clicked", lambda *_: self.open("settings"))
        bar = Gtk.CenterBox()
        bar.add_css_class("topbar")
        bar.set_start_widget(box(logo, label("OPEN RAZER SYN", "brand"), spacing=10))
        bar.set_center_widget(self.nav)
        bar.set_end_widget(box(self.settings, Gtk.WindowControls(side=Gtk.PackType.END), spacing=8))
        return Gtk.WindowHandle(child=bar)

    # -- content ------------------------------------------------------------------
    def _put(self, name, widget):
        old = self.stack.get_child_by_name(name)
        if old:
            self.stack.remove(old)
        self.stack.add_named(widget, name)

    def show_devices(self, states, manager):
        previous = self.current
        tabs = {s: v.stack.get_visible_child_name() for s, v in self.views.items() if v.pages}
        self.manager, self.states, self.views, self.buttons = manager, states, {}, {}
        focus = self.get_focus()
        if focus and (focus is self.settings or focus.is_ancestor(self.nav)):
            self.set_focus(None)  # otherwise the settings button gets an outline although nobody chose it
        clear(self.nav)
        if not states and not self.sounds:
            self._message("No Razer device found",
                          "Plug in your device or its wireless receiver. It appears here as soon as OpenRazer detects it. "
                          "If it stays empty, OpenRazer may not support your device yet.")
            self._settings_page()
            return False
        self.buttons["home"] = tab("Dashboard", lambda: self.open("home"))
        self.nav.append(self.buttons["home"])
        if states:
            self._profiles_page()
        if any(ButtonsPage.wanted(s) for s in states):
            self._macros_page()
        for state in states:
            view = DeviceView(self.backend, state, in_profile=self.editing)
            view.set_sensitive(self.editing or not self.active)
            self.views[state["serial"]] = view
            if tabs.get(state["serial"]) in view.pages:
                view.open(tabs[state["serial"]])
            self._put(state["serial"], view)
            self.buttons[state["serial"]] = button = tab(view.name, lambda s=state["serial"]: self.open(s))
            self.nav.append(button)
        self._sound_pages()
        (self.nav.add_css_class if len(self.buttons) > 5 else self.nav.remove_css_class)("many")
        self._put("home", self._dashboard())
        self._settings_page()
        self._show_banner()
        devices = [name for name in self.buttons if name not in ("home", "profiles", "macros")]
        if previous not in self.buttons and previous != "settings" or previous == "home" and len(devices) == 1:
            previous = devices[0] if len(devices) == 1 else "home"
        self.open(previous)
        return False

    # -- profiles -----------------------------------------------------------------
    def _profiles_page(self):
        if self.profiles_page is None:
            self.profiles_page = ProfilesPage(self.backend, self._edit_profile)
            self.stack.add_named(self.profiles_page, "profiles")
        self.profiles_page.show(self.states, self.active)
        self.buttons["profiles"] = tab("Profiles", lambda: self.open("profiles"))
        self.nav.append(self.buttons["profiles"])

    def _macros_page(self):
        if self.macros_page is None:
            self.macros_page = MacrosPage(self.backend)
            self.stack.add_named(self.macros_page, "macros")
        self.macros_page.show()
        self.buttons["macros"] = tab("Macros", lambda: self.open("macros"))
        self.nav.append(self.buttons["macros"])

    def _open_macro(self, number):
        self.open("macros")
        if number in self.macros_page.rows:
            self.macros_page.choose(number)

    def show_profile(self, active, held):
        """The devices have the settings of another profile now, or of none."""
        started = held and active and not self.editing
        finished = self.editing and not held
        if (active, bool(held and active)) == (self.active, self.editing):
            return
        self.active, self.editing = active, bool(held and active)
        for view in self.views.values():
            view.set_sensitive(False)  # it still shows the settings from before
        self._show_banner()
        if started and self.views:
            self.open(next(iter(self.views)))
        elif finished and "profiles" in self.buttons:
            self.open("profiles")
        self.backend.reload()

    def _edit_profile(self, number):
        self.profiles_page.set_sensitive(False)
        self.backend.edit_profile(number)

        def late():
            self.profiles_page.set_sensitive(True)
            if self.active != number:
                self.show_error("Your device isn't answering. Move it to wake it up.")
            return False
        GLib.timeout_add(EDIT_PATIENCE, late)

    def _finish_profile(self):
        for view in self.views.values():
            for page in view.pages.values():
                page.flush()
            view.set_sensitive(False)
        self.backend.finish_profile()

    def _show_banner(self):
        clear(self.banner)
        profile = profiles.of(self.active) if self.active and self.views else None
        self.banner.set_visible(bool(profile))
        if not profile:
            return
        text = label("Changes on these pages only count in this profile." if self.editing else
                     "It was in front a moment ago. Your normal settings come back in a second.", "hint")
        text.set_hexpand(True)
        self.banner.append(label(f"Changing the profile {profile['name']}" if self.editing else f"{profile['name']} is active", "banner-title"))
        self.banner.append(text)
        if self.editing:
            done = Gtk.Button(label="Done", valign=Gtk.Align.CENTER)
            done.add_css_class("primary")
            done.add_css_class("small")
            done.connect("clicked", lambda *_: self._finish_profile())
            self.banner.append(done)

    def _sound_pages(self):
        """The purple pages. They stay the same while a device stays connected, so a test isn't interrupted."""
        for key in set(self.sound_views) - {s["key"] for s in self.sounds}:
            self.stack.remove(self.sound_views.pop(key))
        for state in self.sounds:
            key = state["key"]
            if key not in self.sound_views:
                self.sound_views[key] = SoundView(self.sound_backend, state)
                self.stack.add_named(self.sound_views[key], key)
            self.buttons[key] = button = tab(sound_name(state["name"]), lambda k=key: self.open(k))
            self.nav.append(button)

    def show_sounds(self, sounds):
        new = [(s["key"], s["type"]) for s in sounds] != [(s["key"], s["type"]) for s in self.sounds]
        before, self.sounds = [self._sound_details(s) for s in self.sounds], sounds
        if self.manager is None:
            return False  # OpenRazer comes first
        for state in sounds:
            if state["key"] in self.sound_views and not new:
                self.sound_views[state["key"]].show(state)
        if new:
            self.show_devices(self.states, self.manager)
        elif before != [self._sound_details(s) for s in sounds] and "home" in self.buttons:
            self._put("home", self._dashboard())
            self.open(self.current)
        return False

    @staticmethod
    def _sound_details(state):
        percent = (state.get("battery") or {}).get("percent")
        return KINDS[state["type"]] + (f" · {percent}% battery" if percent is not None else "")

    def _look_for_sounds(self):
        if self.is_active() and not self.sound_backend.busy:
            self.sound_backend.reload()
        return True

    def open(self, name):
        self.current = name
        self.stack.set_visible_child_name(name)
        for key, button in getattr(self, "buttons", {}).items():
            button.set_active(key == name)
        self.settings.set_active(name == "settings")
        if name == "macros":
            self.macros_page.show()
        elif name in self.views and "Buttons" in self.views[name].pages:
            self.views[name].pages["Buttons"].show_macros(self.macros_page.macros)
        (self.add_css_class if name in self.sound_views else self.remove_css_class)("purple")

    def _dashboard(self):
        tiles = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER,
                            column_spacing=20, row_spacing=20, homogeneous=True,
                            max_children_per_line=min(len(self.views) + len(self.sounds), 4))
        for serial, view in self.views.items():
            state = view.state
            details = [view.connection or state["type"].capitalize()]
            if state["asleep"]:
                details.append("Asleep" if state["wireless"] else "Not answering")
            elif state["battery"] is not None:
                details.append(f"{state['battery']}% battery")
            art = DeviceArt(state["type"], width=230, height=210, lit=bool(state["zones"]))
            tile = Gtk.Button(child=box(art, label(view.name, "tile-name", xalign=.5, wrap=True),
                                        label(" · ".join(details), "hint", xalign=.5), vertical=True, spacing=4))
            if self.sounds:
                tile.get_child().append(label("", "limited"))  # keeps the names in one line
            tile.add_css_class("tile")
            tile.connect("clicked", lambda _b, s=serial: self.open(s))
            tiles.append(tile)
            tile.get_parent().set_focusable(False)
        for state in self.sounds:
            art = DeviceArt(state["type"], width=230, height=210)
            art.set_colours([PURPLE])
            tile = Gtk.Button(child=box(art, label(sound_name(state["name"]), "tile-name", xalign=.5, wrap=True),
                                        label(self._sound_details(state), "hint", xalign=.5),
                                        label("SIMPLE CONTROLS", "limited", xalign=.5), vertical=True, spacing=4))
            tile.add_css_class("tile")
            tile.set_tooltip_text("Not supported by OpenRazer")
            tile.connect("clicked", lambda _b, k=state["key"]: self.open(k))
            tiles.append(tile)
            tile.get_parent().set_focusable(False)
            tile.get_parent().add_css_class("purple")
        page = box(label("YOUR DEVICES", "heading", xalign=.5), tiles, vertical=True, spacing=24)
        page.set_valign(Gtk.Align.CENTER)
        return Gtk.ScrolledWindow(child=page)

    def _settings_page(self):
        options = Card("Lighting")
        options.append(SwitchRow("Sync lighting effects", "Use the same effect on every device that supports it.",
                                 self.manager["sync"], lambda v: self.backend.manager_option("sync_effects", v)))
        options.append(Gtk.Separator())
        options.append(SwitchRow("Turn lights off with the screensaver", None, self.manager["screensaver"],
                                 lambda v: self.backend.manager_option("turn_off_on_screensaver", v)))
        about = Card("About")
        about.append(label(f"Open Razer Syn {__version__} · OpenRazer {self.manager['version']}", "row-title", wrap=True))
        about.append(label("This is not an official Razer app. It is an independent project that works through OpenRazer, "
                           "not made, supported or approved by Razer Inc. Use it at your own risk, it comes without any warranty.", "hint", wrap=True))
        page = box(label("SETTINGS", "heading"), options, about, vertical=True, spacing=16)
        page.set_size_request(560, -1)
        page.set_halign(Gtk.Align.CENTER)
        page.set_margin_top(40)
        self._put("settings", Gtk.ScrolledWindow(child=page))

    def _message(self, title, text, button=None):
        page = box(label(title, "message-title", xalign=.5, wrap=True), vertical=True, spacing=14, classes=("message",))
        if text:
            body = label(text, "message-text", xalign=.5, wrap=True)
            body.set_justify(Gtk.Justification.CENTER)
            body.set_max_width_chars(60)
            page.append(body)
        if button:
            page.append(button)
        page.set_valign(Gtk.Align.CENTER)
        page.set_halign(Gtk.Align.CENTER)
        self._put("message", page)
        self.stack.set_visible_child_name("message")

    def show_problem(self, problem, _detail):
        clear(self.nav)
        self.views, self.buttons, self.manager = {}, {}, None
        self.remove_css_class("purple")
        if problem == "missing":
            self._message("OpenRazer isn't installed", "Install OpenRazer first (the openrazer-meta package), then start this app again.")
            return False
        start = Gtk.Button(label="Start OpenRazer", halign=Gtk.Align.CENTER)
        start.add_css_class("primary")

        def run(button):
            button.set_sensitive(False)
            subprocess.Popen(["systemctl", "--user", "start", "openrazer-daemon"])
            GLib.timeout_add_seconds(2, lambda: self.backend.reload())
        start.connect("clicked", run)
        self._message("OpenRazer isn't running", "The background service that talks to your device has stopped.", start)
        return False

    def show_error(self, text):
        self.toast.set_text(text)
        self.revealer.set_reveal_child(True)
        GLib.timeout_add_seconds(6, lambda: self.revealer.set_reveal_child(False))
        return False

    # -- live values ----------------------------------------------------------------
    def _wake_up(self):
        for serial, view in self.views.items():
            if view.state["asleep"]:
                self._last_try = time.monotonic()
                self.backend.check_awake(serial)
        return True

    def _moved(self):
        if time.monotonic() - self._last_try > 1 and not self.backend.busy:
            self._wake_up()

    def _live(self):
        view = self.views.get(self.current)
        if view and view.pages and self.is_active() and not self.backend.busy and view.stack.get_visible_child_name() == "Performance" and view.state["dpi"]:
            page = view.pages["Performance"]
            changes = page.changes
            self.backend.read(self.current, ("dpi", "stages"), lambda _serial, values: page.live(values, changes))
        return True

    def _battery(self):
        for serial, view in self.views.items():
            if view.state["battery"] is not None:
                self.backend.read(serial, ("battery",), self._battery_values)
        return True

    def _battery_values(self, serial, values):
        view = self.views.get(serial)
        if view and "battery" in values:
            view.show_battery(values["battery"], values["charging"])
        return False
