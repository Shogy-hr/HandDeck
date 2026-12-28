"""BLACK BOX (0.9.18): the last 2 minutes of tracking, kept in memory, saved to a file when something odd happens
(SteamVR's laser switching on and off again and again, a Quest hand going back and forth between hand and
controller) or when you ask for it (tray icon > Save the last 2 minutes for a bug report).

What it keeps: where the headset, the panel and your hands or controllers are, how your fingers bend, and what
HandDeck made of it (hand or controller, SteamVR's laser on or off). No picture of the game, no sound, no names.
The files stay in the HandDeck folder (blackbox) until you send one; HandDeck keeps the newest 10. The test bench
plays such a file through HandDeck's own code again, so a problem found in a game becomes a test that keeps it from
coming back.
"""
import collections
import glob
import json
import os
import time

import numpy as np

HZ = 30.0             # frames kept a second
SECONDS = 120.0       # how far back
KEEP = 10             # files kept
AUTO_EVERY_S = 300.0  # an automatic save at most this often
SIDES = ("left", "right")
MODES = {"unknown": 0, "hand": 1, "ctl": 2}


def _m(a):
    out = np.full((3, 4), np.nan, np.float32)
    if a is not None:
        out[...] = a
    return out


class Recorder:
    def __init__(self, folder, log, version=""):
        self.folder, self.log, self.version = folder, log, version
        self.frames = collections.deque(maxlen=int(HZ * SECONDS))
        self.t_last = 0.0
        self.t_auto = -1e9
        self.flips = collections.deque(maxlen=16)        # when SteamVR's laser went on or off
        self.switches = collections.deque(maxlen=16)     # when a Quest hand changed between hand and controller
        self.laser = None
        self.modes = {}

    # --- every frame -----------------------------------------------------------------------------
    def add(self, now, vr, visible, ctl_active=False, near=None):
        """Keeps one frame (at most HZ a second). Returns why it wants to save now (odd behaviour), or None."""
        laser = bool(getattr(vr, "_laser_input", False))
        if self.laser is not None and laser != self.laser:
            self.flips.append(now)
        self.laser = laser
        qm = getattr(vr, "_qm", {}) or {}
        for s in SIDES:
            mode = (qm.get(s) or {}).get("mode")
            if s in self.modes and mode != self.modes[s] and mode in ("hand", "ctl"):
                self.switches.append(now)
            self.modes[s] = mode
        if now - self.t_last >= 1.0 / HZ - 0.002:
            self.t_last = now
            self.frames.append(self._frame(now, vr, visible, laser, ctl_active, near))
        why = None
        if len([t for t in self.flips if now - t <= 2.0]) >= 5:
            why = "SteamVR's laser switched %d times in 2 s" % len([t for t in self.flips if now - t <= 2.0])
        elif len([t for t in self.switches if now - t <= 10.0]) >= 5:
            why = "a Quest hand changed between hand and controller %d times in 10 s" % len(
                [t for t in self.switches if now - t <= 10.0])
        if why and now - self.t_auto >= AUTO_EVERY_S:
            self.t_auto = now
            return why
        return None

    def _frame(self, now, vr, visible, laser, ctl_active, near):
        f = {"t": now, "hmd": _m(vr.hmd_m()), "panel": _m(getattr(vr, "panel_m", None)), "vis": bool(visible),
             "laser": laser, "ctl": bool(ctl_active), "near": {"left": 1, "right": 2}.get(near, 0)}
        quest = getattr(vr, "_quest_ctl", {}) or {}
        qm = getattr(vr, "_qm", {}) or {}
        rq = getattr(vr, "_rec_q", {}) or {}
        last = getattr(vr, "_last", {}) or {}
        hands = getattr(vr, "_hands", None) or {}
        for s in SIDES:
            dev = quest.get(s, hands.get(s))
            q = rq.get(s)
            fresh = q is not None and now - q[0] < 0.05
            lt = last.get(s)
            f[s] = {"dev": -1 if dev is None else int(dev),
                    "m": _m(vr.device_m(dev) if dev is not None else None),
                    "ok": bool(dev is not None and vr.pose_ok(dev)),
                    "mode": MODES.get((qm.get(s) or {}).get("mode"), -1),
                    "curls": np.array(q[1] if fresh else [np.nan] * 5, np.float32),
                    "tips4": np.array(q[2] if fresh and q[2] is not None else np.full((4, 3), np.nan), np.float32),
                    "ti": np.float32(q[3] if fresh and q[3] is not None else np.nan),
                    "tip": np.array(lt[0] if lt is not None and now - lt[1] < 0.1 else [np.nan] * 3, np.float32),
                    "bare": bool(lt is not None and len(lt) > 2 and lt[2])}
        return f

    # --- to a file -------------------------------------------------------------------------------
    def save(self, why, cfg=None, extra=None):
        """Writes the frames kept so far to blackbox/blackbox_<date>_<time>.npz. Returns the file name or None."""
        frames = list(self.frames)
        if not frames:
            self.log("black box: nothing to save yet")
            return None
        try:
            os.makedirs(self.folder, exist_ok=True)
            name = "blackbox_%s.npz" % time.strftime("%Y%m%d_%H%M%S")
            path = os.path.join(self.folder, name)
            data = {"t": np.array([f["t"] for f in frames]),
                    "hmd": np.stack([f["hmd"] for f in frames]),
                    "panel": np.stack([f["panel"] for f in frames]),
                    "vis": np.array([f["vis"] for f in frames]),
                    "laser": np.array([f["laser"] for f in frames]),
                    "ctl": np.array([f["ctl"] for f in frames]),
                    "near": np.array([f["near"] for f in frames], np.int8)}
            for s in SIDES:
                p = s[0] + "_"
                for k in ("dev", "m", "ok", "mode", "curls", "tips4", "ti", "tip", "bare"):
                    data[p + k] = np.stack([np.asarray(f[s][k]) for f in frames])
            meta = {"version": self.version, "why": why, "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "seconds": round(frames[-1]["t"] - frames[0]["t"], 1), "frames": len(frames)}
            meta.update({k: cfg.get(k) for k in ("quest_hands", "tip_reach_m", "show_hands", "finger_dot",
                                                  "primary_hand") if cfg and k in cfg})
            if extra:
                meta.update(extra)
            data["meta"] = np.array(json.dumps(meta, default=str))
            np.savez_compressed(path, **data)
            self._prune()
            self.log("black box: saved %s (%s; %d s)" % (name, why, round(meta["seconds"])))
            return name
        except Exception as e:
            self.log("black box: can't save (%r)" % (e,))
            return None

    def _prune(self):
        """Keeps the newest KEEP files (only HandDeck's own blackbox_*.npz in its own folder)."""
        files = sorted(glob.glob(os.path.join(self.folder, "blackbox_*.npz")))
        for old in files[:-KEEP]:
            try:
                os.remove(old)
            except OSError:
                pass


def load(path):
    """A saved black box as a dict of arrays plus 'meta' (dict)."""
    with np.load(path, allow_pickle=False) as z:
        d = {k: z[k] for k in z.files}
    d["meta"] = json.loads(str(d["meta"]))
    return d
