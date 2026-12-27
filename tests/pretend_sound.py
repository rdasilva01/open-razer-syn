#!/usr/bin/env python3
"""Stands in for pw-dump, wpctl and pw-cat in the tests, so no real sound device is ever used.

$SYN_SOUND is a file with the pretend devices. Everything that is asked for is written to $SYN_SOUND.log.
"""
import json
import math
import os
import struct
import sys
import time
import wave

name, arguments, file = os.path.basename(sys.argv[0]), sys.argv[1:], os.environ["SYN_SOUND"]


def device(number, usb, name, output, record):
    items = [{"id": number, "type": "PipeWire:Interface:Device", "info": {"props": {
        "device.vendor.id": "0x" + usb[:4], "device.product.id": "0x" + usb[5:].lower(), "device.description": name, "device.name": f"card.{number}"}}}]
    for i, (kind, volume) in enumerate((("Audio/Sink", output), ("Audio/Source", record)), 1):
        if volume is not None:
            items.append({"id": number + i, "type": "PipeWire:Interface:Node", "info": {
                "props": {"media.class": kind, "device.id": number, "object.serial": 1000 + number + i},
                "params": {"Props": [{"channelVolumes": [(volume / 100) ** 3] * 2, "mute": False}, {"params": []}]}}})
    return items


def save(items):
    with open(file + ".new", "w") as f:
        json.dump(items, f)
    os.replace(file + ".new", file)


if __name__ == "__main__":
    if arguments != ["--help"] and name != "pw-dump":
        sound = ""
        if name == "pw-cat" and "-p" in arguments:
            with wave.open(arguments[-1]) as f:
                samples = struct.unpack(f"<{f.getnframes() * f.getnchannels()}h", f.readframes(f.getnframes()))
                sound = f" peaks {[max(map(abs, samples[c::f.getnchannels()])) for c in range(f.getnchannels())]} file {arguments[-1]}"
        with open(file + ".log", "a") as f:
            f.write(" ".join([name, *arguments[:-1 if sound else None]]) + sound + "\n")
    items = json.load(open(file))
    if name == "pw-dump":
        print(json.dumps(items))
    elif name == "wpctl":
        node = next((i for i in items if i["id"] == int(arguments[1])), None)
        if node is None:
            sys.exit(f"Object '{arguments[1]}' not found")
        values = node["info"]["params"]["Props"][0]
        if arguments[0] == "set-volume":
            values["channelVolumes"] = [float(arguments[2]) ** 3] * 2
        else:
            values["mute"] = arguments[2] == "1"
        save(items)
    elif "-r" in arguments:  # five times faster than real time
        loud = float(open(file + ".loud").read()) if os.path.exists(file + ".loud") else .3
        for i in range(200):
            sys.stdout.buffer.write(b"".join(struct.pack("<h", int(32767 * loud * math.sin((i * 2400 + n) / 20))) for n in range(2400)))
            sys.stdout.flush()
            time.sleep(.01)
