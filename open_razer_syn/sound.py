"""Razer headsets and microphones that OpenRazer doesn't support: finding them, their volume and a test.

They are normal sound devices for Linux, so this asks PipeWire, the sound system of most Linux desktops,
with the small programs that come with it: pw-dump, pw-cat and wpctl.
"""
import array
import importlib
import json
import math
import os
import pkgutil
import signal
import subprocess
import tempfile
import threading
import wave

RAZER = "0x1532"
RATE = 48000
SECONDS = 5  # length of a test recording


# --- finding them and their volume ---------------------------------------------

def known_to_openrazer():
    """The USB ids of everything OpenRazer supports, whether it is connected or not."""
    try:
        from openrazer_daemon import hardware
        modules = [importlib.import_module(f"{hardware.__name__}.{m.name}") for m in pkgutil.iter_modules(hardware.__path__)]
    except Exception:
        return set()
    return {f"{kind.USB_VID:04X}:{kind.USB_PID:04X}" for module in modules for kind in vars(module).values()
            if isinstance(kind, type) and getattr(kind, "USB_PID", None)}


def _node(item):
    info = item["info"]
    values = next((v for v in info.get("params", {}).get("Props", []) if "channelVolumes" in v), {})
    volume = max(values.get("channelVolumes") or [0]) ** (1 / 3)  # as shown by every volume slider on Linux
    return {"id": item["id"], "serial": info["props"].get("object.serial", item["id"]), "volume": round(volume * 100),
            "mute": bool(values.get("mute"))}


def find(known=()):
    """Razer sound devices that aren't in known, each with its output (what you hear) and input (what it records)."""
    try:
        items = json.loads(subprocess.run(["pw-dump"], capture_output=True, timeout=5).stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return []  # no PipeWire here
    nodes, found = {}, []
    for item in items:
        props = (item.get("info") or {}).get("props") or {}
        if item["type"].endswith(":Node") and props.get("media.class") in ("Audio/Sink", "Audio/Source"):
            nodes.setdefault(props.get("device.id"), {})[props["media.class"]] = _node(item)
    for item in items:
        props = (item.get("info") or {}).get("props") or {}
        if not item["type"].endswith(":Device") or str(props.get("device.vendor.id")).lower() != RAZER or item["id"] not in nodes:
            continue
        usb = f"{RAZER[2:]}:{props.get('device.product.id', '')[2:]}".upper()
        output, record = (nodes[item["id"]].get(kind) for kind in ("Audio/Sink", "Audio/Source"))
        if usb not in known:
            name = props.get("device.description") or props.get("device.product.name") or "Razer sound device"
            found.append({"key": props.get("device.name", usb), "usb": usb, "name": name, "output": output, "input": record,
                          "type": "microphone" if not output else "headset" if record else "speaker"})
    return sorted(found, key=lambda device: device["name"])


def _wpctl(*arguments):
    done = subprocess.run(["wpctl", *map(str, arguments)], capture_output=True, text=True, timeout=5)
    if done.returncode:
        raise RuntimeError((done.stderr.strip() or done.stdout.strip() or "the sound system refused it").splitlines()[0])


def set_volume(node, percent):
    _wpctl("set-volume", node, f"{percent / 100:.2f}")


def set_mute(node, mute):
    _wpctl("set-mute", node, int(mute))


# --- testing them ----------------------------------------------------------------

def chime(left=True, right=True):
    """A soft sound of two notes, for one ear or both."""
    samples = array.array("h")
    for i in range(int(RATE * .9)):
        value = 0
        for start, pitch in ((0, 659.3), (.16, 987.8)):
            t = i / RATE - start
            if t > 0:
                value += math.sin(2 * math.pi * pitch * t) * math.exp(-5.5 * t) * min(t / .006, 1)
        value = int(value * 4200)  # quiet on purpose: the volume may be at 100 %
        samples.extend((value * left, value * right))
    return samples.tobytes(), 2


def level(samples):
    """How loud 16-bit samples are, from 0 to 1. Ears work in decibels, so this does too."""
    peak = max(map(abs, array.array("h", samples[:len(samples) // 2 * 2])), default=0)
    return min(max(1 + 20 * math.log10(max(peak, 1) / 32768) / 60, 0), 1)


class Test:
    """Plays or records something in the background. Only one runs at a time, a new one stops the last."""

    def __init__(self):
        self._process = None

    def stop(self):
        process, self._process = self._process, None
        if process and process.poll() is None:
            process.send_signal(signal.SIGINT)

    def _start(self, arguments, work, on_end):
        self.stop()
        process = self._process = subprocess.Popen(["pw-cat", *arguments], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

        def run():
            result = work(process)
            process.wait()
            process.stdout.close()
            on_end(result, process is self._process)  # False: stopped before the end
        threading.Thread(target=run, daemon=True).start()

    def play(self, sound, on_end, target=None):
        """sound: (samples, channels). It goes to the usual output without a target."""
        samples, channels = sound
        # The runtime folder is in memory, so a recording never reaches the disk.
        handle, name = tempfile.mkstemp(suffix=".wav", dir=os.environ.get("XDG_RUNTIME_DIR"))
        with os.fdopen(handle, "wb") as raw, wave.open(raw, "wb") as file:
            file.setnchannels(channels)
            file.setsampwidth(2)
            file.setframerate(RATE)
            file.writeframes(samples)

        def work(process):
            process.wait()
            os.unlink(name)
            return process.returncode == 0
        try:
            self._start(["-p", *(["--target", str(target)] if target is not None else []), name], work, on_end)
        except OSError:
            os.unlink(name)
            raise

    def record(self, source, on_level, on_end):
        """Records SECONDS and gives back the sound. Reports the level about 20 times a second."""
        help_text = subprocess.run(["pw-cat", "--help"], capture_output=True, text=True, timeout=5).stdout
        raw = ["--raw"] if "--raw" in help_text else []  # newer versions want to be told

        def work(process):
            samples, step = b"", RATE // 20 * 2
            while len(samples) < SECONDS * RATE * 2 and process is self._process:
                part = process.stdout.read(step)
                if not part:
                    break
                samples += part
                on_level(level(part), len(samples) / (SECONDS * RATE * 2))
            if process.poll() is None:
                process.send_signal(signal.SIGINT)
            return samples, 1
        self._start(["-r", *raw, "--target", str(source), "--rate", str(RATE), "--channels", "1", "--format", "s16",
                     "--latency", "20ms", "-"], work, on_end)
