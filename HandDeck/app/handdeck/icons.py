"""Small line icons for the buttons, drawn with Pillow (our own simple shapes).

Every icon is drawn on a 100 x 100 grid at 4x size and scaled down, so the lines come out smooth.
"""
import math

from PIL import Image, ImageDraw

_CACHE = {}
SS = 4   # supersampling


class _Pen:
    def __init__(self, size, color):
        self.s = size * SS / 100.0
        self.img = Image.new("RGBA", (size * SS, size * SS), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.img)
        self.c = color

    def p(self, x, y):
        return (x * self.s, y * self.s)

    def line(self, pts, w=7):
        q = [self.p(x, y) for x, y in pts]
        ww = max(1, int(w * self.s))
        self.d.line(q, fill=self.c, width=ww, joint="curve")
        for pt in (q[0], q[-1]):      # round ends
            r = ww / 2
            self.d.ellipse((pt[0] - r, pt[1] - r, pt[0] + r, pt[1] + r), fill=self.c)

    def circle(self, cx, cy, r, w=7, fill=False):
        box = (*self.p(cx - r, cy - r), *self.p(cx + r, cy + r))
        if fill:
            self.d.ellipse(box, fill=self.c)
        else:
            self.d.ellipse(box, outline=self.c, width=max(1, int(w * self.s)))

    def arc(self, cx, cy, r, a0, a1, w=7):
        """Angles in degrees, 0 = right, clockwise (Pillow's convention)."""
        box = (*self.p(cx - r, cy - r), *self.p(cx + r, cy + r))
        self.d.arc(box, a0, a1, fill=self.c, width=max(1, int(w * self.s)))

    def poly(self, pts, fill=True, w=7):
        q = [self.p(x, y) for x, y in pts]
        if fill:
            self.d.polygon(q, fill=self.c)
        else:
            self.line(pts + [pts[0]], w)

    def rect(self, x0, y0, x1, y1, w=7, fill=False, r=6):
        box = (*self.p(x0, y0), *self.p(x1, y1))
        if fill:
            self.d.rounded_rectangle(box, radius=r * self.s, fill=self.c)
        else:
            self.d.rounded_rectangle(box, radius=r * self.s, outline=self.c, width=max(1, int(w * self.s)))

    def text(self, x, y, t, size=34):
        from .panel import font
        f = font(int(size * self.s))
        l, tp, r, b = self.d.textbbox((0, 0), t, font=f)
        cx, cy = self.p(x, y)
        self.d.text((cx - (r - l) / 2 - l, cy - (b - tp) / 2 - tp), t, font=f, fill=self.c)

    def arrow(self, x0, y0, x1, y1, w=7, head=14):
        self.line([(x0, y0), (x1, y1)], w)
        a = math.atan2(y1 - y0, x1 - x0)
        for da in (2.5, -2.5):
            self.line([(x1, y1), (x1 + head * math.cos(a + da), y1 + head * math.sin(a + da))], w)


# --- the icons ------------------------------------------------------------------------------------
def _gear(p):          # landing gear: leg, brace and wheel
    p.line([(18, 12), (82, 12)], 7)
    p.line([(50, 12), (50, 50)], 9)
    p.line([(50, 30), (72, 12)], 6)
    p.circle(50, 68, 20, 9)
    p.circle(50, 68, 6, fill=True)


def _vtol(p):          # engine pod with thrust pointing down
    p.rect(26, 16, 74, 40, 7, r=10)
    for x in (36, 50, 64):
        p.arrow(x, 50, x, 86, 6, 10)


def _lights(p):        # lamp with beams
    p.arc(36, 50, 24, 90, 270, 8)
    p.line([(36, 26), (36, 74)], 8)
    for y in (30, 50, 70):
        p.line([(52, y), (86, y + (y - 50) * 0.3)], 7)


def _navscm(p):        # compass
    p.circle(50, 50, 36, 7)
    p.poly([(50, 20), (60, 50), (50, 80), (40, 50)], fill=False, w=6)
    p.poly([(50, 20), (60, 50), (40, 50)])


def _decouple(p):      # ship outline drifting with a sideways arrow
    p.poly([(30, 20), (44, 60), (16, 60)], fill=False, w=6)
    p.arrow(50, 46, 86, 46, 7, 12)
    p.line([(30, 70), (30, 86)], 6)


def _cruise(p):        # speedometer
    p.arc(50, 60, 36, 180, 360, 8)
    p.line([(50, 60), (72, 36)], 8)
    p.circle(50, 60, 6, fill=True)
    p.line([(18, 74), (82, 74)], 6)


def _power(p):
    p.arc(50, 54, 30, -50, 230, 8)
    p.line([(50, 14), (50, 50)], 9)


def _quantum(p):       # speed chevrons
    for x in (18, 42, 66):
        p.line([(x, 22), (x + 18, 50), (x, 78)], 9)


def _doors(p):
    p.rect(26, 12, 74, 88, 7, r=4)
    p.line([(26, 88), (60, 80), (60, 20), (26, 12)], 6)
    p.circle(54, 52, 4, fill=True)


def _lock(p):
    p.arc(50, 40, 18, 180, 360, 8)
    p.line([(32, 40), (32, 48)], 8)
    p.line([(68, 40), (68, 48)], 8)
    p.rect(22, 46, 78, 88, 7, r=8)
    p.circle(50, 64, 6, fill=True)


def _flightready(p):   # check mark in a circle
    p.circle(50, 50, 36, 7)
    p.line([(32, 52), (45, 65), (70, 36)], 9)


def _ping(p):          # radar pulse
    p.circle(50, 76, 7, fill=True)
    for r in (22, 40, 58):
        p.arc(50, 76, r, 225, 315, 7)


def _atc(p):           # tower
    p.poly([(36, 36), (64, 36), (58, 50), (42, 50)], fill=False, w=6)
    p.line([(46, 50), (40, 88)], 7)
    p.line([(54, 50), (60, 88)], 7)
    p.line([(50, 36), (50, 18)], 6)
    p.arc(50, 18, 16, 200, 340, 5)


def _hail(p):          # speech bubble
    p.rect(14, 18, 86, 66, 7, r=12)
    p.line([(32, 66), (26, 86), (48, 66)], 7)
    for x in (34, 50, 66):
        p.circle(x, 42, 4, fill=True)


def _nightvis(p):      # eye
    p.arc(50, 74, 44, 210, 330, 7)
    p.arc(50, 26, 44, 30, 150, 7)
    p.circle(50, 50, 12, 7)


def _exitseat(p):      # seat with arrow out
    p.line([(20, 18), (24, 62), (54, 62)], 8)
    p.line([(24, 62), (24, 84)], 7)
    p.arrow(58, 40, 90, 40, 7, 12)


def _engines(p):       # nozzle with flame
    p.poly([(18, 34), (52, 26), (52, 74), (18, 66)], fill=False, w=6)
    p.poly([(56, 36), (88, 50), (56, 64)])


def _shields(p):
    p.poly([(50, 12), (82, 24), (78, 58), (50, 88), (22, 58), (18, 24)], fill=False, w=7)


def _weapons(p):       # crosshair
    p.circle(50, 50, 26, 7)
    for a, b in (((50, 10), (50, 32)), ((50, 68), (50, 90)), ((10, 50), (32, 50)), ((68, 50), (90, 50))):
        p.line([a, b], 7)


def _gimbal(p):        # rings that turn
    p.circle(50, 50, 34, 6)
    p.arc(50, 50, 18, 0, 360, 6)
    p.line([(50, 8), (50, 22)], 6)
    p.line([(50, 78), (50, 92)], 6)
    p.circle(50, 50, 5, fill=True)


def _gsafe(p):
    p.circle(50, 50, 36, 7)
    p.text(50, 50, "G", 46)


def _esp(p):           # aim assist: crosshair pulled to a dot
    p.arc(50, 50, 32, 30, 150, 6)
    p.arc(50, 50, 32, 210, 330, 6)
    p.circle(50, 50, 9, fill=True)
    p.line([(10, 50), (28, 50)], 6)
    p.line([(72, 50), (90, 50)], 6)


def _speedlim(p):      # limit sign
    p.circle(50, 50, 38, 9)
    p.text(50, 52, "MAX", 28)


def _prox(p):          # waves on both sides of a ship
    p.poly([(50, 28), (60, 72), (40, 72)])
    p.arc(50, 50, 26, 130, 230, 6)
    p.arc(50, 50, 40, 140, 220, 6)
    p.arc(50, 50, 26, -50, 50, 6)
    p.arc(50, 50, 40, -40, 40, 6)


def _gravcomp(p):      # down arrow onto a bar
    p.arrow(50, 12, 50, 64, 8, 14)
    p.line([(20, 82), (80, 82)], 8)


def _turret(n):
    def draw(p):
        p.arc(40, 66, 24, 180, 360, 7)
        p.line([(14, 66), (66, 66)], 7)
        p.line([(46, 46), (76, 26)], 8)
        p.text(80, 74, str(n), 40)
    return draw


def _refuel(p):        # drop
    p.line([(50, 12), (28, 52)], 7)
    p.line([(50, 12), (72, 52)], 7)
    p.arc(50, 60, 23, 335, 205, 7)


def _portlock(p):      # plug in a port
    p.rect(14, 30, 48, 70, 7, r=6)
    p.line([(48, 42), (64, 42)], 6)
    p.line([(48, 58), (64, 58)], 6)
    p.arc(78, 46, 9, 180, 360, 5)
    p.rect(66, 46, 90, 66, 5, fill=True, r=3)


def _scan(p):          # sweep
    p.circle(50, 50, 36, 6)
    p.circle(50, 50, 18, 5)
    p.line([(50, 50), (78, 26)], 7)
    p.circle(64, 66, 5, fill=True)


def _eject(p):         # seat with arrow up
    p.line([(26, 40), (30, 78), (62, 78)], 8)
    p.arrow(66, 64, 66, 12, 7, 12)


def _helmet(p):
    p.arc(50, 52, 34, 180, 360, 8)
    p.line([(16, 52), (16, 70), (84, 70), (84, 52)], 8)
    p.rect(30, 40, 70, 58, 6, r=8)


def _flashlight(p):
    p.rect(12, 40, 48, 60, 7, r=4)
    p.poly([(48, 36), (60, 30), (60, 70), (48, 64)], fill=False, w=6)
    for y in (32, 50, 68):
        p.line([(68, 50 + (y - 50) * 0.5), (88, y)], 6)


def _mobiglas(p):      # wrist device
    p.rect(26, 26, 74, 74, 7, r=10)
    p.line([(38, 10), (62, 10)], 7)
    p.line([(38, 90), (62, 90)], 7)
    p.line([(38, 44), (62, 44)], 5)
    p.line([(38, 56), (54, 56)], 5)


def _starmap(p):       # planet with a tilted ring
    p.circle(50, 50, 20, 7)
    a = math.radians(-20)
    pts = []
    for i in range(0, 361, 10):
        t = math.radians(i)
        x, y = 40 * math.cos(t), 12 * math.sin(t)
        if 200 < i < 340:          # the back of the ring goes behind the planet
            if pts:
                p.line(pts, 6)
            pts = []
            continue
        pts.append((50 + x * math.cos(a) - y * math.sin(a), 50 + x * math.sin(a) + y * math.cos(a)))
    p.line(pts, 6)
    p.circle(84, 18, 4, fill=True)


def _wipe(p):          # visor and wiper
    p.arc(50, 70, 38, 190, 350, 7)
    p.line([(50, 70), (24, 40)], 7)
    p.line([(18, 82), (82, 82)], 6)


def _inventory(p):     # backpack
    p.rect(24, 26, 76, 88, 7, r=12)
    p.arc(50, 26, 12, 180, 360, 6)
    p.rect(36, 56, 64, 74, 5, r=4)


def _recenter(p):      # headset with turning arrow
    p.rect(16, 36, 84, 64, 7, r=12)
    p.circle(36, 50, 5, fill=True)
    p.circle(64, 50, 5, fill=True)
    p.arc(50, 50, 42, 200, 330, 5)
    p.line([(84, 26), (86, 36), (76, 38)], 5)


def _theater(p):       # screen
    p.rect(12, 20, 88, 70, 7, r=6)
    p.line([(36, 86), (64, 86)], 7)
    p.line([(50, 70), (50, 86)], 6)


DRAW = {
    "gear": _gear, "vtol": _vtol, "lights": _lights, "master_mode": _navscm, "decouple": _decouple,
    "cruise": _cruise, "pwr_all": _power, "quantum": _quantum, "doors": _doors, "door_lock": _lock,
    "v_flightready": _flightready, "v_invoke_ping": _ping, "v_atc_request": _atc, "v_target_hail": _hail,
    "light_amp": _nightvis, "v_emergency_exit": _exitseat,
    "pwr_eng": _engines, "pwr_shld": _shields, "pwr_wpn": _weapons, "gimbal": _gimbal, "g_safe": _gsafe,
    "esp": _esp, "spd_lim": _speedlim, "prox": _prox, "gravcomp": _gravcomp,
    "v_enter_remote_turret_1": _turret(1), "v_enter_remote_turret_2": _turret(2), "v_enter_remote_turret_3": _turret(3),
    "v_set_refuel_mode": _refuel, "v_toggle_all_portlocks": _portlock, "v_set_scan_mode": _scan, "v_eject": _eject,
    "toggleEquipHelmet": _helmet, "toggle_flashlight": _flashlight, "mobiglas": _mobiglas, "v_starmap": _starmap,
    "visor_wipe": _wipe, "pc_pit_inventory": _inventory, "hmd_recenter": _recenter, "hmd_theater_mode_toggle": _theater,
}


def key_for(btn):
    """Which icon a button uses: its field, action or special kind."""
    return btn.get("field") or btn.get("action") or btn.get("kind")


def get(name, size, color):
    """The icon as an RGBA image (None when there is no icon of that name)."""
    k = (name, size, color)
    if k in _CACHE:
        return _CACHE[k]
    fn = DRAW.get(name)
    if fn is None:
        return None
    pen = _Pen(size, color)
    fn(pen)
    im = pen.img.resize((size, size), Image.LANCZOS)
    _CACHE[k] = im
    return im
