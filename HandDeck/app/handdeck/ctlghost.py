"""CONTROLLER GHOST: a glowing outline of each controller, where the controller is, while you hold and move it.

Star Citizen doesn't draw VR controllers, and SteamVR no longer lets other apps draw a controller's 3D model over a
game, so HandDeck builds a ghost of flat pieces placed in space like the hands for OBS: the body (as long and as thick
as the real controller, from SteamVR's own model file of it), a ring round its front, and a gold dot at the point that
presses the panel. It fades in when you pick a controller up and move it, and fades out when it lies still.
Display only: nothing is sent to the game.
"""
import json
import math
import os
import time

import numpy as np
import openvr

TEAL = (110, 224, 176)
GOLD = (232, 200, 106)
FADE_IN_S = 0.3
FADE_OUT_S = 1.0
STILL_S = 1.5             # still this long: it fades out
MOVE_M_S = 0.06           # moving faster than this (or turning faster than MOVE_RAD_S): in your hand
MOVE_RAD_S = 0.5
DEFAULT_SHAPE = {"front": np.array([0.0, -0.005, 0.02]), "back": np.array([0.0, -0.01, 0.14]),
                 "r_front": 0.028, "r_back": 0.022, "thumb": None}


def shape_from_obj(path, json_path=None):
    """The controller's size and direction from SteamVR's model file of it (an .obj): the long axis from its front
    (the end nearer the controller's origin, where it points) to its back, and how thick it is at each end."""
    v = []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("v "):
                p = line.split()
                v.append((float(p[1]), float(p[2]), float(p[3])))
    v = np.array(v)
    if len(v) < 50:
        raise ValueError("too few points in %s" % path)
    c = v.mean(axis=0)
    _u, _s, vt = np.linalg.svd(v[::max(1, len(v) // 4000)] - c, full_matrices=False)
    ax = vt[0] / np.linalg.norm(vt[0])
    t = (v - c) @ ax
    lo, hi = np.percentile(t, 3), np.percentile(t, 97)
    a, b = c + ax * lo, c + ax * hi
    if np.linalg.norm(b) < np.linalg.norm(a):        # the front is the end nearer the origin (where it points from)
        a, b, ax, lo, hi, t = b, a, -ax, -hi, -lo, -t
    perp = np.linalg.norm((v - c) - np.outer(t, ax), axis=1)
    span = hi - lo
    rf = float(np.percentile(perp[t < lo + span * 0.35], 70)) if np.any(t < lo + span * 0.35) else 0.025
    rb = float(np.percentile(perp[t > hi - span * 0.35], 70)) if np.any(t > hi - span * 0.35) else 0.02
    thumb = None
    if json_path and os.path.exists(json_path):
        try:
            comp = json.load(open(json_path, encoding="utf-8")).get("components", {})
            if "thumbstick" in comp:
                thumb = np.array(comp["thumbstick"]["component_local"]["origin"], dtype=float)
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return {"front": a, "back": b, "r_front": max(0.01, min(rf, 0.05)), "r_back": max(0.008, min(rb, 0.05)),
            "thumb": thumb}


def _textures():
    """A glowing body piece (bright edges, faint inside: a ghost), a ring, a round dot; teal and gold."""
    def rgba(alpha, col):
        a = np.zeros(alpha.shape + (4,))
        a[..., 0], a[..., 1], a[..., 2] = col
        a[..., 3] = np.clip(alpha, 0, 1) * 255
        return a
    bw, bh = 256, 64
    yy, _xx = np.mgrid[0:bh, 0:bw] + 0.5
    e = np.abs(yy - bh / 2) / (bh / 2)                         # 0 in the middle, 1 at the edges
    body = 0.08 + 0.92 * np.exp(-((e - 0.84) / 0.15) ** 2)     # an outline: bright edges, almost clear inside
    body[e > 1.0] = 0
    rw, rh = 512, 8                                            # the ray: long and thin
    ry, _rx = np.mgrid[0:rh, 0:rw] + 0.5
    re_ = np.abs(ry - rh / 2) / (rh / 2)
    n = 128
    yy, xx = np.mgrid[0:n, 0:n] + 0.5
    d = np.hypot(xx - n / 2, yy - n / 2) / (n / 2)
    ring = np.exp(-((d - 0.86) / 0.07) ** 2)
    dot = np.clip((1 - d) * 3, 0, 1) ** 0.7
    glow = np.clip(1 - d, 0, 1) ** 2 * 0.5
    return {"body": (rgba(body, TEAL), bw, bh), "ring": (rgba(ring, TEAL), n, n),
            "thumb": (rgba(np.maximum(dot * 0.9, glow), TEAL), n, n),
            "tip": (rgba(np.maximum(dot, glow), GOLD), n, n), "ray": (rgba(0.85 * np.exp(-(re_ / 0.6) ** 2), GOLD), rw, rh)}


MODES = ("off", "tip", "full")
TIP_PARTS = ("ray", "tip")


def mode_of(value):
    """config.ini value -> off / tip / full (0.9.13 wrote 1 / 0)."""
    v = str(value).strip().lower()
    # 1 was only 0.9.13's default: from 0.9.15 the ghost is OFF unless you choose TIP ONLY or FULL
    return {"1": "off", "0": "off", "on": "tip", "yes": "tip", "no": "off", "false": "off", "true": "tip"}.get(v, v if v in MODES else "off")


class Ghosts:
    PARTS = (("body_front", "body"), ("body_back", "body"), ("ring", "ring"), ("thumb", "thumb"), ("ray", "ray"),
             ("tip", "tip"))

    def __init__(self, vr, log=None):
        self.vr = vr
        self.log = log or (lambda m: None)
        self.tex = None
        self.ov = {}          # side -> [slot]
        self.state = {}       # side -> {"dev", "alpha", "moved", "shape"}
        self.shapes = {}      # render model name -> shape
        self.failed = False
        self.steamvr_draws = None     # SteamVR draws the controllers itself (its laser mode): then only the tip

    # --- the controller's shape ---
    def shape(self, dev):
        try:
            name = self.vr.sys.getStringTrackedDeviceProperty(dev, openvr.Prop_RenderModelName_String)
        except Exception:
            name = ""
        if name in self.shapes:
            return self.shapes[name]
        shp = dict(DEFAULT_SHAPE)
        try:
            path = openvr.VRRenderModels().getRenderModelOriginalPath(name) if name else ""
            if path and os.path.isdir(path):
                path = os.path.join(path, os.path.basename(os.path.normpath(path)) + ".obj")
            if path and os.path.isfile(path):
                shp = shape_from_obj(path, os.path.splitext(path)[0] + ".json")
                self.log("controller ghost: %s is %.0f cm long, %.1f / %.1f cm thick (from SteamVR's model)" % (
                    name, 100 * float(np.linalg.norm(shp["back"] - shp["front"])), 200 * shp["r_front"], 200 * shp["r_back"]))
            else:
                self.log("controller ghost: no model file for '%s'; a standard size" % name)
        except Exception as e:
            self.log("controller ghost: model of '%s' not read (%r); a standard size" % (name, e))
        self.shapes[name] = shp
        return shp

    # --- overlays ---
    def _slots(self, side):
        if side in self.ov:
            return self.ov[side]
        if self.tex is None:
            self.tex = _textures()
        out = []
        try:
            for i, (part, kind) in enumerate(self.PARTS):
                o = self.vr.ov.createOverlay("shogy.handdeck.ghost.%s.%d" % (side, i), "HandDeck controller ghost")
                # the picture goes to SteamVR as a file (0.9.17: SteamVR refused it as raw pixels)
                self.vr.set_tex(o, "ghost_" + kind, self.tex[kind][0])
                self.vr.ov.setOverlaySortOrder(o, 11)
                out.append({"o": o, "part": part, "kind": kind, "w": 0.0, "u": 1.0, "a": -1.0, "shown": False})
        except openvr.OpenVRError as e:
            if not self.failed:
                self.log("controller ghost: can't make it (%r)" % e)
            self.failed = True
            out = []
        self.ov[side] = out
        return out

    def _put(self, slot, dev, m, width, alpha, u=None):
        """m: the piece in the controller's own frame (3x4). Attached to the controller, so it moves with it every
        frame even when HandDeck is late."""
        ov = self.vr.ov
        o = slot["o"]
        if u is not None and abs(u - slot["u"]) > 0.01:
            b = openvr.VRTextureBounds_t()
            b.uMin, b.uMax, b.vMin, b.vMax = 0.5 - u / 2, 0.5 + u / 2, 0.0, 1.0
            ov.setOverlayTextureBounds(o, b)
            slot["u"] = u
        if abs(width - slot["w"]) > 0.0005:
            ov.setOverlayWidthInMeters(o, width)
            slot["w"] = width
        if abs(alpha - slot["a"]) > 0.02:
            ov.setOverlayAlpha(o, float(alpha))
            slot["a"] = alpha
        from handdeck.vr import np_to_m34
        ov.setOverlayTransformTrackedDeviceRelative(o, dev, np_to_m34(m))
        if not slot["shown"]:
            ov.showOverlay(o)
            slot["shown"] = True

    def _hide(self, side):
        for slot in self.ov.get(side, []):
            if slot["shown"]:
                try:
                    self.vr.ov.hideOverlay(slot["o"])
                except openvr.OpenVRError:
                    pass
                slot["shown"] = False

    @staticmethod
    def _facing(axis, at, eye):
        """A frame whose x runs along axis and whose face turns towards the eye (for a bar)."""
        x = axis / max(float(np.linalg.norm(axis)), 1e-6)
        z = eye - at
        z = z - x * float(z @ x)
        n = float(np.linalg.norm(z))
        if n < 1e-6:
            return None
        z = z / n
        return x, np.cross(z, x), z

    @staticmethod
    def _billboard(at, eye):
        z = eye - at
        z = z / max(float(np.linalg.norm(z)), 1e-6)
        x = np.cross(np.array([0.0, 1.0, 0.0]), z)
        if float(np.linalg.norm(x)) < 1e-6:
            x = np.array([1.0, 0.0, 0.0])
        x = x / float(np.linalg.norm(x))
        return x, np.cross(z, x), z

    def update(self, mode, now=None):
        """Every frame: shows or fades the ghost of each controller that is on. mode: off, tip (the gold line and dot
        where the controller presses) or full (the outline too, unless SteamVR draws the controllers itself)."""
        now = now or time.time()
        vr = self.vr
        if self.failed:
            return
        if mode is True:
            mode = "full"
        on = mode in ("tip", "full")
        full = mode == "full"
        if full:
            try:
                draws = bool(vr.sys.isSteamVRDrawingControllers())
            except Exception:
                draws = False
            if draws != self.steamvr_draws:
                self.steamvr_draws = draws
                self.log("controller ghost: SteamVR %s the controllers itself%s" % (
                    "draws" if draws else "doesn't draw", " (only the gold tip now)" if draws else " (the outline shows)"))
            full = not draws
        hm = vr.hmd_m()
        for side in ("left", "right"):
            st = self.state.setdefault(side, {"dev": None, "alpha": 0.0, "moved": -1e9, "t": now})
            dev = vr.ctl_index(side) if on else None
            dm = vr.device_m(dev) if dev is not None and vr.pose_ok(dev) else None
            if dm is None or hm is None:
                st["alpha"] = 0.0
                self._hide(side)
                continue
            if st["dev"] != dev:
                st.update(dev=dev, shape=self.shape(dev), moved=-1e9)
            try:
                p = vr.poses[dev]
                if math.sqrt(sum(x * x for x in p.vVelocity.v)) > MOVE_M_S or \
                        math.sqrt(sum(x * x for x in p.vAngularVelocity.v)) > MOVE_RAD_S:
                    st["moved"] = now
            except (AttributeError, IndexError, TypeError):
                pass
            dt = max(1e-3, min(0.2, now - st["t"]))
            st["t"] = now
            target = 1.0 if now - st["moved"] < STILL_S else 0.0
            if target > st["alpha"]:
                st["alpha"] = min(1.0, st["alpha"] + dt / FADE_IN_S)
            else:
                st["alpha"] = max(0.0, st["alpha"] - dt / FADE_OUT_S)
            a = st["alpha"]
            if a <= 0.01:
                self._hide(side)
                continue
            slots = self._slots(side)
            if not slots:
                continue
            R, t = dm[:, :3], dm[:, 3]
            eye = R.T @ (hm[:, 3] - t)                 # your eyes, in the controller's own frame
            shp = st["shape"]
            fr, bk = shp["front"], shp["back"]
            mid = fr + (bk - fr) * 0.45
            tip = vr.ctl_tip_offset(side)
            try:
                for slot in slots:
                    part = slot["part"]
                    if not full and part not in TIP_PARTS:
                        if slot["shown"]:
                            vr.ov.hideOverlay(slot["o"])
                            slot["shown"] = False
                        continue
                    m = np.zeros((3, 4))
                    if part in ("body_front", "body_back", "ray"):
                        a0, a1, thick = {"body_front": (fr, mid, 1.8 * shp["r_front"]),
                                         "body_back": (mid, bk, 1.8 * shp["r_back"]),
                                         "ray": (fr, tip, 0.004)}[part]
                        v = a1 - a0
                        ln = float(np.linalg.norm(v))
                        fa = self._facing(v, (a0 + a1) / 2, eye) if ln > 0.004 else None
                        if fa is None:
                            continue
                        m[:, 0], m[:, 1], m[:, 2], m[:, 3] = fa[0], fa[1], fa[2], (a0 + a1) / 2
                        u = min(1.0, (ln / thick) / ((512 / 8.0) if part == "ray" else (256 / 64.0)))
                        self._put(slot, dev, m, ln, a * (0.7 if part == "ray" else 0.9), u)
                    elif part == "ring":              # a real ring round the front: it turns with the controller
                        ax = (bk - fr) / max(float(np.linalg.norm(bk - fr)), 1e-6)
                        x = np.cross(ax, np.array([0.0, 1.0, 0.0]))
                        if float(np.linalg.norm(x)) < 1e-6:
                            x = np.array([1.0, 0.0, 0.0])
                        x = x / float(np.linalg.norm(x))
                        m[:, 0], m[:, 1], m[:, 2], m[:, 3] = x, np.cross(ax, x), ax, fr + ax * 0.01
                        self._put(slot, dev, m, 2.3 * shp["r_front"], a)
                    elif part == "thumb":
                        if shp.get("thumb") is None:
                            continue
                        bb = self._billboard(shp["thumb"], eye)
                        m[:, 0], m[:, 1], m[:, 2], m[:, 3] = bb[0], bb[1], bb[2], shp["thumb"]
                        self._put(slot, dev, m, 0.016, a)
                    else:                              # the tip: where it presses the panel
                        bb = self._billboard(tip, eye)
                        m[:, 0], m[:, 1], m[:, 2], m[:, 3] = bb[0], bb[1], bb[2], tip
                        self._put(slot, dev, m, 0.022, a)
            except openvr.OpenVRError:
                pass

    def close(self):
        for side in list(self.ov):
            for slot in self.ov[side]:
                try:
                    self.vr.ov.destroyOverlay(slot["o"])
                except openvr.OpenVRError:
                    pass
        self.ov = {}
