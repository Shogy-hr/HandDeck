"""The HandDeck watch: a digital watch (or a slim glowing band) on the wrist that carries the arm panel.

It sits on the hand's wrist (from the finger tracking bones), in the colour of the panel theme, and shows whether
the panel is on the arm (LINKED) or somewhere else in the room (DECK OUT). Tap it with the other hand's finger to
bring a panel you put down somewhere back onto the arm. While the panel sits on the arm a beam of light goes from
the watch up to the panel (BEAM sets how bright, OFF hides it).
"""
import ctypes
import math
import time

import numpy as np
import openvr
from PIL import Image, ImageDraw

from . import panel

TAP_M = 0.045        # a fingertip (or knuckle) this close to the watch face is a tap
TAP_AWAY_M = 0.075   # and it has to move this far away before the next tap

# watch colour per theme (bright enough to read on a dark face); other themes use the theme's own light colour
WATCH_RGB = {"handdeck": (140, 220, 230), "crusader": (120, 170, 255), "pirate": (255, 110, 90),
             "navy": (146, 204, 255), "military": (166, 232, 112), "alien": (194, 156, 255), "argo": (255, 174, 64),
             "arccorp": (255, 212, 84), "hurston": (255, 206, 62), "microtech": (90, 170, 255), "greycat": (255, 212, 92)}

N_STRAP = 16            # strap pieces round the wrist
RX, RY = 0.031, 0.024   # wrist half width (thumb side to little finger side) and half thickness (m)
STRAP_W = 0.018         # strap width along the arm (m); the band is thinner
BAND_W = 0.007
FACE_D = 0.038          # watch face diameter (m)
BACK_FROM_WRIST = 0.035  # the watch sits this far from the wrist joint towards the elbow (m)


def _m34(m):
    out = openvr.HmdMatrix34_t()
    for r in range(3):
        for c in range(4):
            out.m[r][c] = float(m[r, c])
    return out


class Watch:
    def __init__(self, vr, cfg, log):
        self.vr, self.cfg, self.log = vr, cfg, log
        self.ov = vr.ov
        self.made = False
        self.strap, self.face, self.cone = [], None, None
        self.face_sig = None
        self.cone_aspect = None
        self.status = "LINKED"
        self.alert = None          # (label, rgb, lit) from ALERTS: shown on the face instead of the status
        self.frame = None          # (face centre, its normal) of the last drawn watch, for taps and the beam
        self.flash_t = 0.0
        self.tap_armed = True
        self._bufs = []

    # --- textures ------------------------------------------------------------------------------------------
    def colour(self):
        th = panel.THEME
        if th in WATCH_RGB:
            return WATCH_RGB[th]
        return panel.THEMES.get(th, panel.THEMES["handdeck"])[9][1]

    def _raw(self, img):
        raw = img.tobytes()
        buf = (ctypes.c_ubyte * len(raw)).from_buffer_copy(raw)
        self._bufs = (self._bufs + [buf])[-8:]
        return buf

    def _set_img(self, o, img):
        self.ov.setOverlayRaw(o, self._raw(img), img.width, img.height, 4)

    def _strap_img(self, style, col):
        w = 64
        if style == "band":            # a glowing line, soft edges
            h = max(8, int(round(w * BAND_W / (2 * math.pi * math.hypot(RX, RY) / math.sqrt(2) / N_STRAP))))
            a = np.zeros((h, w, 4), np.uint8)
            y = (np.arange(h) + 0.5) / h * 2 - 1
            core = np.clip(1 - np.abs(y) * 1.15, 0, 1) ** 1.5
            for c in range(3):
                a[..., c] = np.clip(col[c] * 0.7 + 255 * 0.3 * core[:, None], 0, 255)
            a[..., 3] = (core[:, None] * 255).astype(np.uint8)
            return Image.fromarray(a, "RGBA")
        h = int(round(w * STRAP_W / (2 * math.pi * math.hypot(RX, RY) / math.sqrt(2) / N_STRAP)))
        img = Image.new("RGBA", (w, h), (24, 30, 34, 255))
        d = ImageDraw.Draw(img)
        d.rectangle((0, 0, w, 2), fill=col + (255,))
        d.rectangle((0, h - 3, w, h), fill=col + (255,))
        d.line((w // 2, 6, w // 2, h - 7), fill=tuple(int(c * 0.35) for c in col) + (255,), width=2)
        return img

    def _face_img(self, col, status, bright, alert=None):
        n = 256
        img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        bg = panel.THEMES.get(panel.THEME, panel.THEMES["handdeck"])[0]
        d.ellipse((2, 2, n - 3, n - 3), fill=(20, 26, 30, 255), outline=col + (255,), width=5)
        d.ellipse((22, 22, n - 23, n - 23), fill=tuple(int(c * 0.8) for c in bg) + (255,))
        sec = time.localtime().tm_sec
        cx = cy = n / 2
        for i in range(48):              # the ring fills up with the seconds
            a = -math.pi / 2 + i * 2 * math.pi / 48
            on = i <= sec * 48 // 60
            c = col if on else tuple(int(v * 0.25) for v in col)
            d.line((cx + 92 * math.cos(a), cy + 92 * math.sin(a), cx + 104 * math.cos(a), cy + 104 * math.sin(a)),
                   fill=c + (255,), width=5)
        t = time.strftime("%H:%M")
        f = panel.font(58, True)
        tw = d.textlength(t, font=f)
        d.text((cx - tw / 2, cy - 44), t, font=f, fill=col + (255,))
        ok = (121, 224, 180) if status == "LINKED" else ((255, 255, 255) if status == "ATTACH" else (240, 150, 90))
        if alert:                          # ALERTS: the warning in its colour, and the rim lit with it
            status, ok = alert[0], (alert[1] if alert[2] else tuple(int(v * 0.35) for v in alert[1]))
            if alert[2]:
                d.ellipse((2, 2, n - 3, n - 3), outline=alert[1] + (255,), width=12)
        f2 = panel.font(24 if len(status) <= 8 else 20, True)
        sw = d.textlength(status, font=f2)
        d.ellipse((cx - sw / 2 - 18, cy + 30, cx - sw / 2 - 6, cy + 42), fill=ok + (255,))
        d.text((cx - sw / 2, cy + 22), status, font=f2, fill=ok + (255,))
        f3 = panel.font(16, True)
        d.text((cx - d.textlength("HANDDECK", font=f3) / 2, cy + 56), "HANDDECK", font=f3, fill=col + (150,))
        if bright:                        # snapping / just tapped: a bright rim
            d.ellipse((2, 2, n - 3, n - 3), outline=(255, 255, 255, 255), width=8)
        return img

    def _node_img(self, col, status, bright, alert=None):
        n = 64
        yy, xx = np.mgrid[0:n, 0:n] + 0.5
        r = np.hypot(xx - n / 2, yy - n / 2) / (n / 2)
        a = np.zeros((n, n, 4), np.uint8)
        core = np.clip(1.6 - r * 3.2, 0, 1)
        glow = np.clip(1 - r, 0, 1) ** 2
        k = 1.0 if status == "LINKED" or bright else 0.55
        if alert:                          # ALERTS: the band's node glows in the warning colour
            col, k = alert[1], (1.0 if alert[2] else 0.3)
        for c in range(3):
            a[..., c] = np.clip(col[c] * (1 - core) + 255 * core, 0, 255)
        a[..., 3] = np.clip((glow * 0.8 + core) * 255 * k, 0, 255).astype(np.uint8)
        return Image.fromarray(a, "RGBA")

    def _cone_img(self, col, aspect):
        w = 256
        h = max(16, int(round(w / max(aspect, 0.5))))
        yy, xx = np.mgrid[0:h, 0:w] + 0.5
        t = yy / h                                  # 0 at the watch (top), 1 at the panel (bottom)
        half = 0.02 + 0.48 * t
        x = np.abs(xx / w - 0.5)
        inside = np.clip((half - x) * w / 2, 0, 1)
        edge = np.clip(1 - np.abs(half - x) * w / 2.5, 0, 1) * (x < half + 0.01)
        alpha = inside * (0.55 - 0.4 * t) + edge * 0.6
        base = np.clip(1 - (h - yy) / 3, 0, 1)      # a bright line where it meets the panel
        alpha = np.clip(alpha + base * 0.9, 0, 1)
        a = np.zeros((h, w, 4), np.uint8)
        for c in range(3):
            a[..., c] = col[c]
        a[..., 3] = (alpha * 255).astype(np.uint8)
        return Image.fromarray(a, "RGBA")

    # --- overlays ------------------------------------------------------------------------------------------
    def _make(self):
        if self.made:
            return bool(self.face)
        self.made = True
        try:
            for i in range(N_STRAP):
                o = self.ov.createOverlay("shogy.handdeck.watch.strap.%d" % i, "HandDeck watch")
                self.ov.setOverlaySortOrder(o, 8)
                self.strap.append({"o": o, "kind": "strap", "w": 0.0, "u": 1.0, "shown": False})
            o = self.ov.createOverlay("shogy.handdeck.watch.face", "HandDeck watch")
            self.ov.setOverlaySortOrder(o, 9)
            self.face = {"o": o, "kind": "face", "w": 0.0, "u": 1.0, "shown": False}
            o = self.ov.createOverlay("shogy.handdeck.watch.beam", "HandDeck watch beam")
            self.ov.setOverlaySortOrder(o, 7)
            self.cone = {"o": o, "kind": "cone", "w": 0.0, "u": 1.0, "shown": False, "a": -1}
            self.style_sig = None
        except openvr.OpenVRError as e:
            self.log("can't draw the watch (%r)" % e)
            self.face = None
        return bool(self.face)

    def _textures(self, style, bright):
        col = self.colour()
        if style == "band" and self.alert:      # ALERTS: the whole band glows in the warning colour
            col = self.alert[1] if self.alert[2] else tuple(int(v * 0.35) for v in self.alert[1])
        sig = (style, col)
        if sig != self.style_sig:
            img = self._strap_img(style, col)
            for s in self.strap:
                self._set_img(s["o"], img)
            self.style_sig = sig
            self.face_sig = None
            self.cone_aspect = None
        fsig = (style, col, self.status, bright, time.strftime("%H:%M:%S") if style == "watch" else "", self.alert)
        if fsig != self.face_sig:
            self._set_img(self.face["o"], self._face_img(col, self.status, bright, self.alert) if style == "watch"
                          else self._node_img(col, self.status, bright, self.alert))
            self.face_sig = fsig

    def hide(self):
        if not self.made or not self.face:
            return
        try:
            for s in self.strap + [self.face, self.cone]:
                self.vr._hide(s)
        except openvr.OpenVRError:
            pass
        self.frame = None

    def draw(self, side, status, beam_to=None, snapping=False, alert=None):
        """Draws the watch on that hand's wrist. beam_to = (panel bottom middle, panel right axis, panel width) to
        draw the beam to the panel. alert = (label, rgb, lit) from ALERTS. Hidden without finger data for that
        hand."""
        self.status = status
        self.alert = alert
        fr = self.vr.watch_frame(side)
        h = self.vr.hmd_m()
        if fr is None or h is None or not self._make():
            self.hide()
            return
        centre, along, dorsal, across = fr
        eye = h[:, 3]
        style = self.cfg.get("wrist_look", "watch")
        now = time.time()
        bright = snapping or now - self.flash_t < 0.4
        self.vr.attach_dev = self.vr.watch_device(side)     # strap and face ride on the hand (see vr._place)
        try:
            self._textures(style, bright)
            # the strap: pieces round the wrist, only the ones turned towards your eyes (the arm hides the rest)
            circ = 2 * math.pi * math.hypot(RX, RY) / math.sqrt(2)
            for i, s in enumerate(self.strap):
                th = (i + 0.5) / N_STRAP * 2 * math.pi
                p = centre + dorsal * RY * math.cos(th) + across * RX * math.sin(th)
                nrm = dorsal * math.cos(th) / RY + across * math.sin(th) / RX
                nrm /= np.linalg.norm(nrm)
                if float(nrm @ (eye - p)) < -0.005 or (style == "watch" and abs(math.sin(th / 2)) < 0.22):
                    self.vr._hide(s)      # behind the arm, or under the watch face
                    continue
                tan = np.cross(along, nrm)
                m = np.zeros((3, 4))
                m[:, 0], m[:, 1], m[:, 2], m[:, 3] = tan, along, nrm, p
                self.vr._place(s, m, circ / N_STRAP * 1.08)
            # the face: on the back of the wrist, text upright for your eyes
            fp = centre + dorsal * (RY + 0.004)
            z = dorsal
            y = np.array([0.0, 1.0, 0.0]) - z * z[1]
            if np.linalg.norm(y) < 0.2:          # face pointing straight up: "up" is away from you
                y = (fp - eye) - z * float((fp - eye) @ z)
            y /= max(float(np.linalg.norm(y)), 1e-6)
            x = np.cross(y, z)
            m = np.zeros((3, 4))
            m[:, 0], m[:, 1], m[:, 2], m[:, 3] = x, y, z, fp
            if float(z @ (eye - fp)) > -0.01:
                self.vr._place(self.face, m, FACE_D if style == "watch" else 0.016)
            else:
                self.vr._hide(self.face)
            self.frame = (fp, z)
            self.vr.attach_dev = None                       # the beam joins the panel: placed in the room
            self._beam(fp, beam_to, eye)
        except openvr.OpenVRError:
            pass
        finally:
            self.vr.attach_dev = None

    def _beam(self, fp, beam_to, eye):
        level = float(self.cfg.get("beam", 0.5))
        if beam_to is None or level <= 0:
            self.vr._hide(self.cone)
            return
        mid, rx, pw = beam_to
        v = fp - mid                        # from the panel's lower edge down to the watch
        x = rx - v * float(rx @ v) / max(float(v @ v), 1e-9)
        x /= max(float(np.linalg.norm(x)), 1e-6)
        hgt = float(np.linalg.norm(v))
        if hgt < 0.01:
            self.vr._hide(self.cone)
            return
        yv = v / hgt                         # the top of the picture (the narrow end) points at the watch
        z = np.cross(x, yv)
        if float(z @ (eye - mid)) < 0:
            x, z = -x, -z
        base = pw                            # the beam reaches the panel's lower corners
        aspect = base / hgt
        if self.cone_aspect is None or abs(aspect / self.cone_aspect - 1) > 0.15:
            self._set_img(self.cone["o"], self._cone_img(self.colour(), aspect))
            self.cone_aspect = aspect
        # the picture's height follows its width and shape; its centre is half way between panel and watch
        m = np.zeros((3, 4))
        m[:, 0], m[:, 1], m[:, 2], m[:, 3] = x, yv, z, mid + v / 2
        self.vr._place(self.cone, m, base)
        a = min(1.0, 0.25 + 0.75 * level) * level
        if abs(self.cone.get("a", -1) - a) > 0.01:
            self.ov.setOverlayAlpha(self.cone["o"], a)
            self.cone["a"] = a

    # --- tapping the watch ----------------------------------------------------------------------------------
    def tapped(self, tip, pts=None):
        """True once when the other hand touches the watch face: its index fingertip, or any fingertip or knuckle
        of it (pts, from finger tracking). It must move away again before the next tap. A generous zone, because
        with the hands this close the tracking often loses the tapping finger for a moment."""
        cands = [p for p in ([tip] + (list(pts) if pts is not None else [])) if p is not None]
        if not cands or self.frame is None:
            if not cands:
                self.tap_armed = True
            return False
        d = min(float(np.linalg.norm(p - self.frame[0])) for p in cands)
        if d > TAP_AWAY_M:
            self.tap_armed = True
        elif d < TAP_M and self.tap_armed:
            self.tap_armed = False
            self.flash_t = time.time()
            return True
        return False

    def near(self, p, dist=0.15):
        return self.frame is not None and p is not None and float(np.linalg.norm(p - self.frame[0])) < dist
