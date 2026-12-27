"""Open the app, visit every page and save a picture of each one.

    python3 tests/screenshot.py OUTPUT_FOLDER

Run it against simulated devices, see README.md.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
sys.dont_write_bytecode = True
from open_razer_syn.__main__ import App  # noqa: E402  (sets the GTK version)
from gi.repository import Gio, GLib, Graphene, Gsk, Gtk  # noqa: E402

out = sys.argv[1]
os.makedirs(out, exist_ok=True)
app = App(Gio.ApplicationFlags.NON_UNIQUE)


def save(window, name):
    width, height = window.get_width(), window.get_height()
    snapshot = Gtk.Snapshot()
    Gtk.WidgetPaintable.new(window).snapshot(snapshot, width, height)
    renderer = Gsk.CairoRenderer()
    renderer.realize_for_display(window.get_display())
    renderer.render_texture(snapshot.to_node(), Graphene.Rect().init(0, 0, width, height)).save_to_png(f"{out}/{name}.png")
    renderer.unrealize()
    print("saved", name, width, height, flush=True)


def tour():
    window = app.get_active_window()
    if not window or not window.views:
        return True
    steps = [("home", lambda: window.open("home")), ("settings", lambda: window.open("settings"))]
    for key, view in window.sound_views.items():
        for title in view.tabs or [None]:
            steps.append((f"{view.name}{'-' + title if title else ''}".replace(" ", "_"),
                          lambda k=key, v=view, t=title: (window.open(k), t and v.open(t))))
    for serial, view in window.views.items():
        if not view.pages:
            steps.append((f"{view.name}-asleep".replace(" ", "_"), lambda s=serial: window.open(s)))
        for title in view.pages:
            steps.append((f"{view.name}-{title}".replace(" ", "_"), lambda s=serial, v=view, t=title: (window.open(s), v.open(t))))

    def finish(name):
        try:
            save(window, name)
        except Exception:
            app.quit()
            raise
        GLib.idle_add(step) if steps else app.quit()
        return False

    def step():
        name, action = steps.pop(0)
        action()
        GLib.timeout_add(350, finish, name)
        return False
    step()
    return False


GLib.timeout_add(300, tour)
sys.exit(app.run([]))
