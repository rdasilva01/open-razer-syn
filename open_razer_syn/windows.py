"""Which window is in front, asked from the X server.

This also finds games on a Wayland desktop as long as they run through Xwayland, like Steam's Windows games do.
Uses libX11 directly, so nothing else has to be installed.
"""
import ctypes
import os
from ctypes import c_char_p, c_int, c_long, c_ulong, c_void_p

PROPERTY_CHANGE_MASK, PROPERTY_NOTIFY = 1 << 22, 28


class _Event(ctypes.Structure):
    """XPropertyEvent, filled up to the size of any XEvent"""
    _fields_ = [("type", c_int), ("serial", c_ulong), ("send_event", c_int), ("display", c_void_p), ("window", c_ulong),
                ("atom", c_ulong), ("rest", c_long * 24)]


_ON_ERROR = ctypes.CFUNCTYPE(c_int, c_void_p, c_void_p)
_ignore = _ON_ERROR(lambda _display, _error: 0)  # a window can close while it is being looked at


class Windows:
    def __init__(self):
        self.x = x = ctypes.CDLL("libX11.so.6")
        for name, result, arguments in (
                ("XOpenDisplay", c_void_p, [c_char_p]), ("XCloseDisplay", c_int, [c_void_p]), ("XDefaultRootWindow", c_ulong, [c_void_p]),
                ("XInternAtom", c_ulong, [c_void_p, c_char_p, c_int]), ("XSelectInput", c_int, [c_void_p, c_ulong, c_long]),
                ("XConnectionNumber", c_int, [c_void_p]), ("XPending", c_int, [c_void_p]), ("XNextEvent", c_int, [c_void_p, c_void_p]),
                ("XFree", c_int, [c_void_p]), ("XSetErrorHandler", c_void_p, [_ON_ERROR]),
                ("XGetWindowProperty", c_int, [c_void_p, c_ulong, c_ulong, c_long, c_long, c_int, c_ulong, c_void_p, c_void_p, c_void_p, c_void_p, c_void_p])):
            function = getattr(x, name)
            function.restype, function.argtypes = result, arguments
        self.display = x.XOpenDisplay(None)
        if not self.display:
            raise OSError("there is no X server")
        x.XSetErrorHandler(_ignore)
        self.root, self.atoms = x.XDefaultRootWindow(self.display), {}
        self.fd = x.XConnectionNumber(self.display)  # readable when something changed

    def close(self):
        self.x.XCloseDisplay(self.display)

    def _atom(self, name):
        if name not in self.atoms:
            self.atoms[name] = self.x.XInternAtom(self.display, name.encode(), False)
        return self.atoms[name]

    def _property(self, window, name):
        """The value as bytes, or as a list of numbers"""
        kind, size, count, left, data = c_ulong(), c_int(), c_ulong(), c_ulong(), c_void_p()
        if self.x.XGetWindowProperty(self.display, window, self._atom(name), 0, 4096, False, 0, *map(ctypes.byref, (kind, size, count, left, data))) or not data:
            return None
        try:
            if size.value == 32:  # numbers of 32 bits come as longs
                return list(ctypes.cast(data, ctypes.POINTER(c_ulong))[:count.value])
            return ctypes.string_at(data, count.value)
        finally:
            self.x.XFree(data)

    def watch(self):
        """From now on fd becomes readable when another window comes to the front."""
        self.x.XSelectInput(self.display, self.root, PROPERTY_CHANGE_MASK)
        self._atom("_NET_ACTIVE_WINDOW")
        self.x.XPending(self.display)  # sends it

    def changed(self):
        """Read what arrived. True if it could be another window now."""
        event, found = _Event(), False
        while self.x.XPending(self.display):
            self.x.XNextEvent(self.display, ctypes.byref(event))
            found |= event.type == PROPERTY_NOTIFY and event.atom == self._atom("_NET_ACTIVE_WINDOW")
        return found

    def _describe(self, window):
        names = (self._property(window, "WM_CLASS") or b"").split(b"\0")
        title = self._property(window, "_NET_WM_NAME") or self._property(window, "WM_NAME") or b""
        pid = self._property(window, "_NET_WM_PID")
        return {"class": (names[1] if len(names) > 1 else b"").decode(errors="replace"), "title": title.decode(errors="replace") if isinstance(title, bytes) else "",
                "steam": steam_id(pid[0]) if pid else None}

    def front(self):
        """The window in front as {"class", "title", "steam"}, or None"""
        window = (self._property(self.root, "_NET_ACTIVE_WINDOW") or [0])[0]
        return self._describe(window) if window else None

    def everything(self):
        return [self._describe(window) for window in self._property(self.root, "_NET_CLIENT_LIST") or []]


def steam_id(pid):
    """Steam tells every game its number."""
    try:
        if os.stat(f"/proc/{pid}").st_uid != os.getuid():
            return None
        with open(f"/proc/{pid}/environ", "rb") as file:
            for entry in file.read().split(b"\0"):
                if entry.startswith(b"SteamAppId=") and entry[11:].isdigit() and int(entry[11:]):
                    return entry[11:].decode()
    except OSError:
        pass
    return None
