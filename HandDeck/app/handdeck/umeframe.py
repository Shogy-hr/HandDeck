"""Finger data straight from UmeFrame's SteamVR driver, for when SteamVR keeps it from HandDeck.

While a game has input focus, SteamVR hands an overlay app like HandDeck almost no skeletal (finger) data. UmeFrame's
driver can also send each hand, every update, to a viewer on the same PC: its "debug skeleton view"
(UmeFrame include/fht/debug_view.h, turned on with debug_skeleton = 1 in the driver's driver.txt, read live, no SteamVR
restart). The packet holds each SteamVR bone's position as games get it and the hand device's pose, both in the
driver's tracking space, so HandDeck turns the bones into the device's own space: the same numbers SteamVR's skeletal
input would give, whoever has the focus.

Only listens on 127.0.0.1. Nothing is sent back.
"""
import os
import socket
import struct
import threading
import time

import numpy as np

PORT = 27873                    # fht::debugview::kPort
MAGIC = 0x44544846              # "FHTD"
JOINTS, BONES = 26, 31
_HEAD = struct.Struct("<IIBBBBq")
_SIZE = _HEAD.size + 4 * 3 * (JOINTS + BONES) + 4 * 7 + 4 * 3 * BONES + 4 * 3 * JOINTS + 4 * 4 * BONES   # 1912
MARK = "# added by HandDeck"


def _quat_m(w, x, y, z):
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


class Fingers:
    def __init__(self, log):
        self.log = log
        self.hands = {}         # side -> (time, valid, held, bones in device space (31x3))
        self.count = 0
        self._sock = None
        self._stop = False

    def start(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.bind(("127.0.0.1", PORT))
            s.settimeout(0.5)
        except OSError as e:
            self.log("UmeFrame finger data: UDP %d is taken (%s); is UmeFrame's fht_handview running on this PC?" % (PORT, e))
            return False
        self._sock = s
        threading.Thread(target=self._run, name="umeframe-fingers", daemon=True).start()
        self.log("UmeFrame finger data: listening on 127.0.0.1:%d" % PORT)
        return True

    def stop(self):
        self._stop = True

    def _run(self):
        first = True
        while not self._stop:
            try:
                data = self._sock.recv(4096)
            except socket.timeout:
                continue
            except OSError:
                return
            if len(data) < _SIZE:
                continue
            magic, version, side, valid, held, _pad, _ns = _HEAD.unpack_from(data)
            if magic != MAGIC or version < 1:
                continue
            o = _HEAD.size + 4 * 3 * JOINTS
            bones = np.frombuffer(data, "<f4", BONES * 3, o).reshape(BONES, 3).astype(float)
            o += 4 * 3 * BONES
            dev = np.frombuffer(data, "<f4", 7, o).astype(float)
            name = "left" if side == 0 else "right"
            if valid:
                r = _quat_m(*dev[3:7])
                local = (bones - dev[:3]) @ r          # into the hand device's own space (= skeletal "model" space)
            else:
                local = None
            self.hands[name] = (time.time(), bool(valid), bool(held), local)
            self.count += 1
            if first:
                first = False
                self.log("UmeFrame finger data: first packet (version %d)" % version)

    def get(self, side, max_age=0.15):
        """Bones (31x3, the hand device's space) of a hand UmeFrame sees right now, or None."""
        h = self.hands.get(side)
        if not h or time.time() - h[0] > max_age or not h[1] or h[2]:
            return None
        return h[3]


def driver_txt():
    base = os.environ.get("LOCALAPPDATA")
    return os.path.join(base, "FrameHandTracking", "driver.txt") if base else None


def set_debug_skeleton(on, log):
    """Turns UmeFrame's debug skeleton view on (or, if HandDeck turned it on, off) in the PC driver's driver.txt.
    UmeFrame reads the file live. Returns True if the file now says what we want."""
    path = driver_txt()
    if not path or not os.path.isfile(path):
        log("UmeFrame finger data: no %s (UmeFrame not installed on this PC?)" % (path or "driver.txt"))
        return False
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError as e:
        log("UmeFrame finger data: can't read driver.txt (%r)" % e)
        return False
    want = "1" if on else "0"
    found, ours, changed = False, False, False
    out = []
    for i, ln in enumerate(lines):
        key = ln.split("#", 1)[0].split("=", 1)
        if len(key) == 2 and key[0].strip() == "debug_skeleton":
            found = True
            ours = i > 0 and lines[i - 1].strip().startswith(MARK)
            cur = key[1].strip()
            if on and cur not in ("1", "true", "yes"):
                ln, changed = "debug_skeleton = 1", True
                if not ours:            # mark it, so turning UMEFRAME FINGERS off puts it back
                    out.append(MARK + ": UmeFrame sends finger data to HandDeck on this PC (SET > UMEFRAME FINGERS)")
            elif not on and ours and cur != "0":
                ln, changed = "debug_skeleton = 0", True
        out.append(ln)
    if on and not found:
        out += ["", MARK + ": UmeFrame sends finger data to HandDeck on this PC (SET > UMEFRAME FINGERS)", "debug_skeleton = 1"]
        changed = True
    if not changed:
        return True
    try:
        tmp = path + ".handdeck.tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(out) + "\n")
        os.replace(tmp, path)
    except OSError as e:
        log("UmeFrame finger data: can't write driver.txt (%r)" % e)
        return False
    log("UmeFrame finger data: debug_skeleton = %s in %s" % (want, path))
    return True
