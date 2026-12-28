"""A mouse and a keyboard that only exist in the tests of the helper."""
import os

from open_razer_syn import buttons, helper


class PretendMouse(helper.Mouse):
    """Has the kernel's table and only wakes the helper up for the codes it asked for."""
    plugged_in = {}

    def __init__(self, path, usb):
        self.path, self.usb, self.actions, self.held = path, usb, {}, {}
        self.fd, self.wire = os.pipe()
        os.set_blocking(self.fd, False)
        self.table = {number: code for _, _, number, code in buttons.BUTTONS}
        self.plugged_in[path] = self

    def _code(self, number):
        return self.table[number]

    def _set_code(self, number, code):
        self.table[number] = code

    def codes(self):
        return list(self.table.values())

    def push(self, name, *values):
        code = self.table[dict((b[0], b[2]) for b in buttons.BUTTONS)[name]]
        for value in values:
            if code >= helper.UNKNOWN:
                os.write(self.wire, helper.EVENT.pack(0, 0, helper.EV_KEY, code, value) + helper.EVENT.pack(0, 0, 0, 0, 0))


class PretendKeyboard(helper.Keyboard):
    allowed = True

    def __init__(self):
        super().__init__()
        self.sent, self.clicks = [], False

    def ready(self, clicks=False):
        self.clicks |= clicks
        return self.allowed

    def _send(self, key, value):
        self.sent.append((key, value))
