"""Starts the helper for the mouse buttons with your session, and removes it when no button is changed."""
import os
import subprocess

from . import buttons

NAME = "open-razer-syn-buttons.service"
FOLDER = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
TEXT = f"""[Unit]
Description=Mouse buttons for Open Razer Syn
PartOf=graphical-session.target
After=graphical-session.target

[Service]
Type=notify
WorkingDirectory={FOLDER.replace('%', '%%')}
ExecStart=/usr/bin/python3 -m open_razer_syn.helper
Restart=on-failure
RestartSec=1
TimeoutStartSec=10

[Install]
WantedBy=graphical-session.target
"""


def path():
    folder = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(folder, "systemd", "user", NAME)


def _systemctl(*arguments, check=True):
    done = subprocess.run(["systemctl", "--user", *arguments], capture_output=True, text=True, timeout=30)
    if check and done.returncode:
        reason = done.stderr.strip().splitlines()
        raise RuntimeError(f"the helper for the buttons didn't start ({reason[0] if reason else 'unknown reason'})")
    return done.returncode == 0


def sync():
    """Make the helper run exactly when it is needed. It notices new settings by itself."""
    try:
        with open(path(), encoding="utf-8") as file:
            now = file.read()
    except FileNotFoundError:
        now = None
    if any(d["buttons"] for d in buttons.load()):
        if now != TEXT:  # new, or the folder was moved
            os.makedirs(os.path.dirname(path()), exist_ok=True)
            with open(path(), "w", encoding="utf-8") as file:
                file.write(TEXT)
            _systemctl("daemon-reload")
            _systemctl("enable", NAME)
            _systemctl("restart", NAME)
        elif not _systemctl("is-active", "--quiet", NAME, check=False):
            _systemctl("reset-failed", NAME, check=False)
            _systemctl("enable", "--now", NAME)
    elif now is not None:
        _systemctl("disable", "--now", NAME, check=False)
        os.unlink(path())
        _systemctl("daemon-reload", check=False)
