"""The few settings that OpenRazer reads from its own file when it starts.

Some changes only last until OpenRazer stops. Writing them here as well makes them last.
Everything else in the file, comments included, stays as it is.
"""
import configparser
import os
import re
import shutil
import tempfile

EXAMPLE = "/usr/share/openrazer/razer.conf.example"  # OpenRazer starts with a copy of this
SECTION = "Startup"


class NotSaved(Exception):
    """The change works now, but OpenRazer won't know about it after a restart."""


def path():
    folder = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.realpath(os.path.join(folder, "openrazer", "razer.conf"))


def _replace(text, option, value):
    """The text with one option changed, or added if it isn't there."""
    new, section, header, lines = f"{option} = {value}", None, None, text.splitlines()
    for i, line in enumerate(lines):
        found = re.match(r"\[(.+)\]", line)
        if found:
            section = found.group(1)
            header = i if section == SECTION else header
        elif section == SECTION and re.match(rf"{option}\s*[=:]", line, re.IGNORECASE):
            lines[i] = new
            break
    else:
        if header is None:
            lines += ["", f"[{SECTION}]", new]
        else:
            lines.insert(header + 1, new)
    return "\n".join(lines) + "\n"


def save(option, value):
    """Set an on/off option for the next time OpenRazer starts."""
    file = path()
    try:
        exists = os.path.exists(file)
        source = file if exists else EXAMPLE
        text = ""
        if os.path.exists(source):
            with open(source, encoding="utf-8") as f:
                text = f.read()
        parser = configparser.ConfigParser()
        parser.read_string(text)
        if exists and parser.getboolean(SECTION, option, fallback=None) == value:
            return
        os.makedirs(os.path.dirname(file), exist_ok=True)
        # Written next to it and then swapped, so the file is never half finished.
        handle, new = tempfile.mkstemp(dir=os.path.dirname(file), prefix=".razer.conf-")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as f:
                f.write(_replace(text, option, value))
            if exists:
                shutil.copymode(file, new)
            else:
                os.chmod(new, 0o644)
            os.replace(new, file)
        except BaseException:
            os.unlink(new)
            raise
    except (OSError, ValueError, configparser.Error) as error:
        raise NotSaved(str(error).splitlines()[0]) from error
