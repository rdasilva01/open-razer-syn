"""Starts the two background programs with your session, and removes them when they have nothing to do."""
import os
import subprocess
import threading

from . import __version__, battery_icons, buttons

FOLDER = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def _systemctl(*arguments, check=None):
    """check: the program that can't start if this goes wrong"""
    done = subprocess.run(["systemctl", "--user", *arguments], capture_output=True, text=True, timeout=30)
    if check and done.returncode:
        reason = done.stderr.strip().splitlines()
        raise RuntimeError(f"{check} didn't start ({reason[0] if reason else 'unknown reason'})")
    return done.returncode == 0


class Service:
    def __init__(self, name, title, what, module, needed):
        self.name, self.what, self.needed, self._lock = f"open-razer-syn-{name}.service", what, needed, threading.Lock()
        # The version is in there so that a new version of the app also restarts them.
        self.text = f"""# Open Razer Syn {__version__}
[Unit]
Description={title} for Open Razer Syn
PartOf=graphical-session.target
After=graphical-session.target

[Service]
Type=notify
WorkingDirectory={FOLDER.replace('%', '%%')}
ExecStart=/usr/bin/python3 -m open_razer_syn.{module}
Restart=on-failure
RestartSec=1
TimeoutStartSec=10

[Install]
WantedBy=graphical-session.target
"""

    @property
    def path(self):
        folder = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        return os.path.join(folder, "systemd", "user", self.name)

    def sync(self):
        """Make the program run exactly when it is needed. It notices new settings by itself."""
        with self._lock:
            try:
                with open(self.path, encoding="utf-8") as file:
                    now = file.read()
            except FileNotFoundError:
                now = None
            if self.needed():
                if now != self.text:  # new, updated, or the folder was moved
                    os.makedirs(os.path.dirname(self.path), exist_ok=True)
                    with open(self.path, "w", encoding="utf-8") as file:
                        file.write(self.text)
                    _systemctl("daemon-reload", check=self.what)
                    _systemctl("enable", self.name, check=self.what)
                    _systemctl("restart", self.name, check=self.what)
                elif not _systemctl("is-active", "--quiet", self.name):
                    _systemctl("reset-failed", self.name)
                    _systemctl("enable", "--now", self.name, check=self.what)
            elif now is not None:
                _systemctl("disable", "--now", self.name)
                os.unlink(self.path)
                _systemctl("daemon-reload")


BUTTONS = Service("buttons", "Mouse buttons", "the helper for the buttons", "helper", lambda: any(d["buttons"] for d in buttons.load()))
ICONS = Service("battery-icons", "Battery icons", "the program for the battery icons", "tray", lambda: any(i["show"] for i in battery_icons.load()))
