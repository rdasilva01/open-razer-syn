"""Battery of the Razer Barracuda X (2022) with its wireless receiver, 1532:0550.

The part that talks to the headset (_ask) is based on battery.py from
https://github.com/AEmirhannn/razer-barracuda-x-linux (commit d3914ee), licensed under the
GNU General Public License version 3, see LICENSE-GPL-3. So this file is under version 3, too.
Changed: it sends as few commands as possible, and the fallback that estimates the level from the voltage is gone.

Asking this headset too often has been reported to mute it until it is switched off and on. So this asks at most
once in 11 minutes. The answer is kept in a small file that other battery programs can use and write as well,
so that several of them together don't ask more often.
"""
import binascii
import fcntl
import json
import os
import pathlib
import select
import time

USB = "1532:0550"
EVERY = 11 * 60   # s between two questions
SETTLE = 20       # s to leave a receiver alone after it was plugged in
SHARED = os.path.join(os.environ.get("XDG_RUNTIME_DIR") or "/tmp", "razer-headset-battery.json")


def _receiver():
    for device in pathlib.Path("/sys/class/hidraw").glob("hidraw*"):
        try:
            if "HID_ID=0003:00001532:00000550" in (device / "device/uevent").read_text():
                return "/dev/" + device.name
        except OSError:
            continue
    return None


def allowed():
    """Linux only lets programs ask the headset after a udev rule was added, see README.md."""
    receiver = _receiver()
    return receiver is None or os.access(receiver, os.R_OK | os.W_OK)


def last():
    """The last known answer: {"asked": time, "percent": 0-100 or None, "charging": True, False or None}
    or None before the first one."""
    try:
        with open(SHARED, encoding="utf-8") as file:
            found = json.load(file)
        if found.get("waiting"):
            return None
        percent = found.get("percent")
        return {"asked": float(found["asked"]), "charging": found.get("charging"),
                "percent": percent if isinstance(percent, int) and 0 <= percent <= 100 else None}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None


def _share(values):
    new = f"{SHARED}.{os.getpid()}"
    with open(new, "w", encoding="utf-8") as file:
        json.dump(values, file)
    os.replace(new, SHARED)


def refresh():
    """Ask again if the last answer is old enough. Takes a few seconds, so call it from a thread."""
    receiver, now = _receiver(), time.time()
    if receiver is None or not allowed() or now - os.stat(receiver).st_ctime < SETTLE:
        return
    try:
        with open(SHARED, encoding="utf-8") as file:
            before = json.load(file)
        if 0 <= now - before["asked"] < EVERY:
            return
    except (OSError, ValueError, KeyError, TypeError):
        before = {"waiting": True}
    _share({**before, "asked": now})  # first, so that nobody else asks at the same time
    try:
        answer = _ask(receiver)
    except (OSError, RuntimeError, IndexError):
        answer = None  # switched off or out of reach
    _share({**(answer or {"percent": None, "charging": None}), "asked": now})


def _ask(receiver):
    fd = os.open(receiver, os.O_RDWR | os.O_NONBLOCK)
    count = 0

    def query(group, *body, customer_id=None):
        nonlocal count
        count += 1
        payload = bytes([0x50, 0x41, group, count, *body])
        frame = bytearray(bytes([2, 128, len(payload), 0, 0]) + payload)
        frame.extend(bytes(64 - len(frame)))
        frame[3:5] = binascii.crc_hqx(frame, 0).to_bytes(2, "little")
        for _ in range(5):
            os.write(fd, frame)
            status = bytearray(64)
            status[0] = 2
            fcntl.ioctl(fd, 0xC040480A, status, True)
            if status[1] == ord("O"):
                break
            if status[1] != ord("F"):
                raise RuntimeError("unexpected answer from the receiver")
            time.sleep(.05)
        else:
            raise TimeoutError("the receiver stayed busy")
        end, stream = time.monotonic() + 2, bytearray()
        while time.monotonic() < end and select.select([fd], [], [], max(0, end - time.monotonic()))[0]:
            report = os.read(fd, 64)
            if len(report) < 2 or report[0] != 2 or report[1] > len(report) - 2:
                continue
            stream.extend(report[2:2 + report[1]])
            while len(stream) >= 10:
                if stream[:2] != b"PI":
                    del stream[0]
                    continue
                size = 10 + int.from_bytes(stream[8:10], "little")
                if len(stream) < size:
                    break
                message = stream[:size]
                del stream[:size]
                if customer_id is not None:
                    if len(message) >= 14 and message[2] == 8 and message[10:12] == bytes([customer_id, 1]) and message[12] >= 1:
                        return message
                elif len(message) >= 13 and message[10:12] == bytes([group, 128 | count]):
                    return message
        raise TimeoutError("no answer from the headset")

    try:
        fcntl.flock(fd, fcntl.LOCK_EX)  # one program at a time
        try:
            if query(14, 2, 225, 1)[12] != 0:
                return None
            percent = query(8, 3, 0x21, 0, 0, customer_id=0x21)[13]
            try:
                cable = query(8, 3, 0x2A, 0, 0, customer_id=0x2A)[13]
            except (OSError, RuntimeError):
                cable = None
            return {"percent": percent, "charging": bool(cable) if cable in (0, 1) else None} if percent <= 100 else None
        finally:
            query(14, 2, 225, 0)  # back to normal, whatever happened
    finally:
        os.close(fd)
