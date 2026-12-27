import os
import sys

import gi

gi.require_version("Gdk", "4.0")
gi.require_version("Gtk", "4.0")
from gi.repository import Gdk, Gio, GLib, Gtk  # noqa: E402

APP_ID = "org.openrazersyn.App"
HERE = os.path.dirname(os.path.realpath(__file__))


def load_style():
    display = Gdk.Display.get_default()
    settings = Gtk.Settings.get_default()
    settings.set_property("gtk-theme-name", "Default")
    settings.set_property("gtk-application-prefer-dark-theme", True)
    provider = Gtk.CssProvider()
    provider.load_from_path(os.path.join(HERE, "style.css"))
    Gtk.StyleContext.add_provider_for_display(display, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER)
    Gtk.IconTheme.get_for_display(display).add_search_path(os.path.join(HERE, "icons"))


class App(Gtk.Application):
    def __init__(self, flags=Gio.ApplicationFlags.DEFAULT_FLAGS):
        super().__init__(application_id=APP_ID, flags=flags)

    def do_activate(self):
        from .backend import Backend
        from .window import Window
        window = self.get_active_window()
        if window is None:
            load_style()
            window = Window(self, Backend)
        window.present()


def main():
    GLib.set_prgname(APP_ID)
    GLib.set_application_name("Open Razer Syn")
    return App().run(sys.argv)


if __name__ == "__main__":
    sys.exit(main())
