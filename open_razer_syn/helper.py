"""Runs in the background and gives the mouse buttons their new jobs. Only needed while a button is changed.

The kernel has a table for every mouse that says what each button means. This program changes that table:

- A button that should click like another one needs nothing else. The kernel does it alone.
- Any other button gets a code that no program knows. The kernel wakes this helper up for those codes
  only, and it presses the keys on a virtual keyboard, plays a macro or changes the DPI.

So moving, scrolling and normal clicks never pass through here and can't become slower.
When it stops, it puts the table back.
"""
import ctypes
import fcntl
import glob
import os
import queue
import select
import signal
import socket
import struct
import sys
import threading
import time
from collections import Counter

from . import buttons, macros

SETTLE = 1.5      # s to wait after a mouse is plugged in, so that the desktop sees its normal buttons first
LATE = .25        # s that a macro may be behind; more means that the computer was asleep
RETRY = 10        # s until the virtual keyboard is tried again
UNKNOWN = 0x2e8   # first of the codes that no program knows
EV_SYN, EV_KEY, EV_REL = 0, 1, 2

EVENT = struct.Struct("llHHi")
KEYMAP = struct.Struct("BBHI32s")   # flags, length, index, code, number of the button
GET_KEYCODE = 2 << 30 | KEYMAP.size << 16 | ord("E") << 8 | 0x04
SET_KEYCODE = 1 << 30 | KEYMAP.size << 16 | ord("E") << 8 | 0x04
SET_MASK = 1 << 30 | 16 << 16 | ord("E") << 8 | 0x93


def log(*text):
    print(*text, flush=True)


class Mouse:
    """One input device of a mouse; most mice have two or three."""

    def __init__(self, path, usb):
        self.path, self.usb, self.actions, self.held = path, usb, {}, {}
        self.fd = os.open(path, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            self._code(buttons.BUTTONS[0][2])  # fails if this one has no mouse buttons
            for kind in range(1, 0x16):        # wake up for nothing ...
                self._listen(kind, ())
            self._listen(EV_KEY, range(UNKNOWN, UNKNOWN + len(buttons.BUTTONS)))  # ... but our own codes
        except OSError:
            os.close(self.fd)
            raise

    def _listen(self, kind, codes):
        bits = (ctypes.c_ubyte * 96)()
        for code in codes:
            bits[code // 8] |= 1 << code % 8
        fcntl.ioctl(self.fd, SET_MASK, struct.pack("IIQ", kind, len(bits), ctypes.addressof(bits)))

    def _code(self, number):
        data = bytearray(KEYMAP.pack(0, 4, 0, 0, struct.pack("I", number)))
        fcntl.ioctl(self.fd, GET_KEYCODE, data)
        return KEYMAP.unpack(data)[3]

    def _set_code(self, number, code):
        fcntl.ioctl(self.fd, SET_KEYCODE, KEYMAP.pack(0, 4, 0, code, struct.pack("I", number)))

    def assign(self, actions):
        """Write the kernel's table."""
        self.actions = actions
        usual = {name: code for name, _, _, code in buttons.BUTTONS}
        for i, (name, _, number, code) in enumerate(buttons.BUTTONS):
            action = actions.get(name)
            if action:
                code = usual[action["value"]] if action["do"] == "mouse" else UNKNOWN + i
            try:
                if self._code(number) != code:
                    self._set_code(number, code)
            except OSError as error:
                if name not in actions:
                    continue  # a mouse without this button
                log(f"{self.path}: {name} can't be changed: {error.strerror}")

    def read(self):
        """The buttons that were pressed or released, as (name, pressed)."""
        try:
            data = os.read(self.fd, EVENT.size * 64)
        except BlockingIOError:
            return []
        if not data:
            raise OSError("closed")
        return [(buttons.NAMES[code - UNKNOWN], bool(value)) for _, _, kind, code, value in EVENT.iter_unpack(data)
                if kind == EV_KEY and 0 <= code - UNKNOWN < len(buttons.NAMES)]

    def close(self):
        os.close(self.fd)


def find_mice(wanted):
    """The input devices of the mice with these USB ids, as (path, id)."""
    for folder in glob.glob("/sys/class/input/event*/device/id"):
        try:
            with open(folder + "/vendor") as vendor, open(folder + "/product") as product:
                usb = f"{vendor.read().strip()}:{product.read().strip()}".upper()
        except OSError:
            continue  # unplugged at this moment
        if usb in wanted:
            yield "/dev/input/" + folder.split("/")[4], usb


class Keyboard:
    """A virtual keyboard, and a virtual mouse for macros with clicks. They appear when the first button needs them."""
    NAME, MOUSE = b"Open Razer Syn buttons", b"Open Razer Syn clicks"
    WITHOUT = (116, 142, 143, 205)  # power, sleep, wake up, suspend

    def __init__(self):
        self.fd, self.mouse, self.down, self.told = None, None, Counter(), False

    def ready(self, clicks=False):
        try:
            if self.fd is None:
                self.fd = self._create(self.NAME, set(range(1, buttons.MAX_KEY + 1)) - set(self.WITHOUT))
            if clicks and self.mouse is None:
                self.mouse = self._create(self.MOUSE, buttons.CLICK_CODES, moves=True)
        except OSError as error:
            if not self.told:
                log(f"Keyboard keys, media keys and macros don't work: /dev/uinput: {error.strerror}")
            self.told = True
            return False
        return True

    @staticmethod
    def _create(name, codes, moves=False):
        fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK | os.O_CLOEXEC)
        fcntl.ioctl(fd, 0x40045564, EV_KEY)
        for code in codes:
            fcntl.ioctl(fd, 0x40045565, code)
        if moves:  # it never moves, but Linux only takes something for a mouse if it could
            fcntl.ioctl(fd, 0x40045564, EV_REL)
            for axis in (0, 1):
                fcntl.ioctl(fd, 0x40045566, axis)
        fcntl.ioctl(fd, 0x405c5503, struct.pack("HHHH80sI", 6, 0, 0, 1, name, 0))
        fcntl.ioctl(fd, 0x5501)
        return fd

    def _send(self, key, value):
        os.write(self.mouse if key in buttons.CLICK_CODES else self.fd, EVENT.pack(0, 0, EV_KEY, key, value) + EVENT.pack(0, 0, EV_SYN, 0, 0))

    def press(self, keys):
        for key in keys:
            self.down[key] += 1
            if self.down[key] == 1:
                self._send(key, 1)

    def release(self, keys):
        for key in reversed(keys):  # two buttons can hold the same key; it goes up with the last one
            self.down[key] -= 1
            if self.down[key] == 0:
                self._send(key, 0)

    def close(self):
        for fd in (self.fd, self.mouse):
            if fd is not None:
                os.close(fd)
        self.fd = self.mouse = None


class Player:
    """Plays one macro. It belongs to the button that started it."""

    def __init__(self, keyboard, action, now):
        self.keyboard, self.steps, self.play = keyboard, action["steps"], action["play"]
        self.left = {"once": 1, "times": action.get("times")}.get(self.play)  # None: until it is stopped
        self.place, self.due, self.down = 0, now, []

    def run(self, now):
        """Do everything that is due. Returns False at the end of the macro."""
        if now - self.due > LATE:
            self.due = now  # the computer was asleep or very busy: go on from here instead of catching up
        while self.due <= now:
            if self.place == len(self.steps):
                self.let_go()
                self.place = 0
                if self.left is not None:
                    self.left -= 1
                    if not self.left:
                        return False
            kind, value = self.steps[self.place]
            self.place += 1
            if kind == "wait":
                self.due += value / 1000
            elif kind == "down":
                self.down.append(value)
                self.keyboard.press([value])
            elif value in self.down:
                self.down.remove(value)
                self.keyboard.release([value])
        return True

    def let_go(self):
        self.keyboard.release(self.down)
        self.down = []


class Screen:
    """Knows if the screen is locked. A macro that goes on by itself would type into the password field."""
    EVERY = 1  # s

    def __init__(self):
        self.locked, self.asked, self.wake, self.thread = False, 0, threading.Event(), None

    def start(self):
        """A macro begins; what was found out before may be old."""
        self.locked, self.asked = False, 0

    def is_locked(self, now):
        """The answer comes from another thread, because playing can't wait for it."""
        if now - self.asked > self.EVERY:
            self.asked = now
            if self.thread is None:
                self.thread = threading.Thread(target=self._run, daemon=True)
                self.thread.start()
            self.wake.set()
        return self.locked

    def _run(self):
        while True:
            self.wake.wait()
            self.wake.clear()
            try:
                self.locked = self._ask()
            except Exception:
                self.locked = False  # this desktop doesn't tell

    @staticmethod
    def _ask():
        import dbus
        session = dbus.SystemBus().get_object("org.freedesktop.login1", "/org/freedesktop/login1/session/auto")
        return bool(session.Get("org.freedesktop.login1.Session", "LockedHint", dbus_interface="org.freedesktop.DBus.Properties"))


class Dpi:
    """Changes the DPI stage through OpenRazer, in its own thread because the mouse needs a moment to answer."""

    def __init__(self):
        self.jobs, self.devices, self.thread = queue.SimpleQueue(), {}, None

    def do(self, usb, step):
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, daemon=True)
            self.thread.start()
        self.jobs.put((usb, step))

    def _run(self):
        while True:
            usb, step = self.jobs.get()
            try:
                self._change(usb, step)
            except Exception as error:
                self.devices.clear()  # OpenRazer may have been restarted
                log(f"The DPI stage couldn't be changed: {error}")

    def _device(self, usb):
        if usb not in self.devices:
            import dbus  # comes with OpenRazer; only needed here
            bus = dbus.SessionBus()
            for serial in dbus.Interface(bus.get_object("org.razer", "/org/razer"), "razer.devices").getDevices():
                device = bus.get_object("org.razer", f"/org/razer/device/{serial}")
                found = "%04X:%04X" % tuple(dbus.Interface(device, "razer.device.misc").getVidPid())
                self.devices[found] = dbus.Interface(device, "razer.device.dpi")
        return self.devices[usb]

    def _change(self, usb, step):
        device = self._device(usb)
        active, stages = device.getDPIStages()
        last = len(stages)
        new = {"up": min(active + 1, last), "down": max(active - 1, 1), "cycle": active % last + 1}[step]
        if new != active:
            device.setDPIStages(new, stages)
            device.setDPI(*stages[new - 1])  # OpenRazer only remembers the DPI when it is set directly


class Watch:
    """Tells when input devices appear and when the settings files change (inotify)."""

    def __init__(self):
        os.makedirs(os.path.dirname(buttons.path()), exist_ok=True)
        self.files = [os.path.basename(p) for p in (buttons.path(), macros.path())]
        libc = ctypes.CDLL(None, use_errno=True)
        self.fd = libc.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)
        self.input = libc.inotify_add_watch(self.fd, b"/dev/input", 0x104)  # created, permissions changed
        self.settings = libc.inotify_add_watch(self.fd, os.path.dirname(buttons.path()).encode(), 0x88)  # written, swapped
        if min(self.fd, self.input, self.settings) < 0:
            raise OSError(ctypes.get_errno(), os.strerror(ctypes.get_errno()))

    def read(self):
        """Returns (new input device?, new settings?)"""
        data, position, devices, settings = os.read(self.fd, 65536), 0, False, False
        while position < len(data):
            watch, _, _, length = struct.unpack_from("iIII", data, position)
            name = data[position + 16:position + 16 + length].rstrip(b"\0").decode(errors="replace")
            position += 16 + length
            devices |= watch == self.input and name.startswith("event")
            settings |= watch == self.settings and name in self.files
        return devices, settings


class Helper:
    def __init__(self, keyboard=None, dpi=None, watch=None, find=find_mice, mouse=Mouse, screen=None):
        self.keyboard, self.dpi, self.watch, self.screen = keyboard or Keyboard(), dpi or Dpi(), watch or Watch(), screen or Screen()
        self.players = {}  # (path of the mouse, button) -> its macro
        self.find, self.make_mouse = find, mouse
        self.mice, self.wanted, self.look_at = {}, {}, None
        self.poll = select.poll()
        self.poll.register(self.watch.fd, select.POLLIN)

    def apply(self):
        """Read the settings and bring every connected mouse in line with them."""
        steps = {m["id"]: macros.timeline(m) for m in macros.load()}
        self.wanted = {usb: self._with_macros(d["buttons"], steps) for d in buttons.load() for usb in d["usb"]}
        self.look_at = None
        typing = [a for actions in self.wanted.values() for a in actions.values() if a["do"] in ("keys", "macro")]
        if typing and not self.keyboard.ready(clicks=any(macros.uses_mouse(a.get("steps", ())) for a in typing)):
            self.wanted = {usb: buttons.clean({n: a for n, a in actions.items() if a not in typing})
                           for usb, actions in self.wanted.items()}
            self.look_at = time.monotonic() + RETRY
        self.wanted = {usb: actions for usb, actions in self.wanted.items() if actions}
        for path, usb in self.find(self.wanted):
            if path not in self.mice:
                try:
                    mouse = self.make_mouse(path, usb)
                except OSError:
                    continue  # no mouse buttons, or not allowed yet: then its permissions change in a moment
                self.mice[path] = mouse
                self.poll.register(mouse.fd, select.POLLIN)
        for mouse in list(self.mice.values()):
            actions = self.wanted.get(mouse.usb, {})
            if actions != mouse.actions:
                self.let_go(mouse)
                mouse.assign(actions)
            if not actions:
                self.forget(mouse)

    @staticmethod
    def _with_macros(actions, steps):
        """Put the steps into the actions. Better a button that works as usual than one that does nothing,
        so a macro that is empty or was deleted is left out."""
        return buttons.clean({n: {**a, "steps": steps[a["value"]]} if a["do"] == "macro" else a
                              for n, a in actions.items() if a["do"] != "macro" or steps.get(a["value"])})

    def let_go(self, mouse):
        for key in [key for key in self.players if key[0] == mouse.path]:
            self.end(key)
        for keys in mouse.held.values():
            self.keyboard.release(keys)
        mouse.held.clear()

    def forget(self, mouse):
        self.let_go(mouse)
        self.poll.unregister(mouse.fd)
        mouse.close()
        del self.mice[mouse.path]

    def button(self, mouse, name, pressed):
        action = mouse.actions.get(name, {"do": "off"})
        if action["do"] == "macro":
            self.macro((mouse.path, name), action, pressed)
        elif not pressed:
            self.keyboard.release(mouse.held.pop(name, ()))
        elif action["do"] == "keys" and name not in mouse.held:
            mouse.held[name] = action["value"]
            self.keyboard.press(action["value"])
        elif action["do"] == "dpi":
            self.dpi.do(mouse.usb, action["value"])

    def macro(self, key, action, pressed):
        play, running = action["play"], key in self.players
        if running and (not pressed if play == "hold" else pressed and play != "once"):
            self.end(key)  # let go, or pressed once more
        elif pressed and not running:
            self.screen.start()
            self.players[key] = Player(self.keyboard, action, time.monotonic())

    def end(self, key):
        self.players.pop(key).let_go()

    def _play(self):
        now = time.monotonic()
        for key, player in list(self.players.items()):
            if player.play in ("toggle", "times") and self.screen.is_locked(now) or not player.run(now):
                self.end(key)

    def step(self, timeout=None):
        """Wait for something to happen and deal with it."""
        if self.players:
            left = min(max(min(p.due for p in self.players.values()) - time.monotonic(), 0), self.screen.EVERY)
            timeout = left if timeout is None else min(timeout, left)
        if self.look_at is not None:
            left = max(self.look_at - time.monotonic(), 0)
            timeout = left if timeout is None else min(timeout, left)
        for fd, _ in self.poll.poll(None if timeout is None else timeout * 1000):
            if fd == self.watch.fd:
                devices, settings = self.watch.read()
                if settings:
                    self.apply()
                elif devices:
                    self.look_at = time.monotonic() + SETTLE
                continue
            mouse = next((m for m in self.mice.values() if m.fd == fd), None)
            if mouse is None:
                continue  # forgotten a moment ago
            try:
                changes = mouse.read()
            except OSError:  # unplugged
                self.forget(mouse)
                continue
            for name, pressed in changes:
                self.button(mouse, name, pressed)
        self._play()
        if self.look_at is not None and time.monotonic() >= self.look_at:
            self.apply()

    def stop(self):
        for mouse in list(self.mice.values()):
            try:
                mouse.assign({})
            finally:
                self.forget(mouse)
        self.keyboard.close()


def tell_systemd(text):
    address = os.environ.get("NOTIFY_SOCKET")
    if address:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as s:
            s.sendto(text.encode(), "\0" + address[1:] if address[0] == "@" else address)


def main():
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    helper = Helper()
    try:
        helper.apply()
        tell_systemd("READY=1")
        while True:
            helper.step()
    except KeyboardInterrupt:
        pass
    finally:
        helper.stop()


if __name__ == "__main__":
    main()
