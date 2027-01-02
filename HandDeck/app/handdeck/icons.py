"""Small line icons for the buttons, drawn with Pillow (our own simple shapes).

Every icon is drawn on a 100 x 100 grid at 4x size and scaled down, so the lines come out smooth.
"""
import math
import time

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


# --- work, social and more ------------------------------------------------------------------------
def _gem(p):           # mining: a crystal
    p.poly([(30, 34), (50, 14), (70, 34), (50, 88)], fill=False, w=6)
    p.line([(30, 34), (70, 34)], 5)
    p.line([(42, 34), (50, 88), (58, 34)], 4)


def _flask(n):         # mining module n
    def draw(p):
        p.line([(40, 12), (40, 38), (22, 80), (78, 80), (60, 38), (60, 12)], 7)
        p.line([(34, 12), (66, 12)], 7)
        p.text(50, 62, str(n), 30)
    return draw


def _cog(p):           # permanent modifier
    for k in range(8):
        a = math.radians(k * 45)
        p.line([(50 + 26 * math.cos(a), 50 + 26 * math.sin(a)), (50 + 38 * math.cos(a), 50 + 38 * math.sin(a))], 10)
    p.circle(50, 50, 24, 7)
    p.circle(50, 50, 8, 6)


def _bolt(p):          # laser type
    p.poly([(56, 10), (26, 54), (48, 54), (40, 90), (74, 42), (52, 42)])


def _jettison(p):      # cargo box thrown out
    p.rect(14, 40, 54, 80, 7, r=4)
    p.line([(14, 54), (54, 54)], 5)
    p.arrow(58, 46, 88, 18, 7, 12)


def _beam(p):          # salvage beam onto a plate
    p.poly([(20, 16), (36, 16), (60, 70), (44, 70)])
    p.line([(14, 84), (86, 84)], 7)
    p.line([(64, 64), (80, 56)], 5)
    p.line([(66, 74), (86, 72)], 5)


def _crack(p):         # fracture
    p.rect(14, 14, 86, 86, 6, r=8)
    p.line([(50, 14), (42, 36), (58, 50), (44, 66), (52, 86)], 6)


def _dust(p):          # disintegrate
    p.rect(14, 14, 54, 86, 6, r=6)
    for x, y in ((66, 24), (78, 40), (64, 52), (84, 62), (70, 76), (86, 86)):
        p.circle(x, y, 4, fill=True)


def _chevrons(d):
    def draw(p):
        if d == "L":
            for x in (60, 36):
                p.line([(x + 16, 22), (x - 8, 50), (x + 16, 78)], 9)
        else:
            for x in (24, 48):
                p.line([(x, 22), (x + 24, 50), (x, 78)], 9)
    return draw


def _cube(p):          # structural
    p.poly([(50, 14), (84, 32), (84, 70), (50, 88), (16, 70), (16, 32)], fill=False, w=6)
    p.line([(16, 32), (50, 50), (84, 32)], 6)
    p.line([(50, 50), (50, 88)], 6)


def _three(p):         # focus all heads
    for x in (24, 50, 76):
        p.line([(x, 14), (x, 60)], 7)
    p.line([(14, 82), (86, 82)], 7)
    p.circle(50, 68, 5, fill=True)


def _space(out):
    def draw(p):
        p.line([(50, 14), (50, 86)], 5)
        if out:
            p.arrow(40, 50, 12, 50, 7, 12)
            p.arrow(60, 50, 88, 50, 7, 12)
        else:
            p.arrow(10, 50, 38, 50, 7, 12)
            p.arrow(90, 50, 62, 50, 7, 12)
    return draw


def _axis(p):
    p.arc(50, 50, 32, 30, 300, 7)
    p.line([(78, 26), (78, 44), (60, 40)], 7)


def _reset(p):
    p.arc(50, 52, 32, 300, 210, 7)
    p.line([(20, 22), (22, 40), (40, 36)], 7)
    p.circle(50, 52, 6, fill=True)


def _tractor(p):       # magnet pulling in
    p.arc(50, 40, 24, 180, 360, 9)
    p.line([(26, 40), (26, 58)], 9)
    p.line([(74, 40), (74, 58)], 9)
    p.arrow(50, 92, 50, 62, 6, 10)


def _magnify(sign):
    def draw(p):
        p.circle(42, 42, 26, 7)
        p.line([(62, 62), (86, 86)], 10)
        p.line([(30, 42), (54, 42)], 6)
        if sign == "+":
            p.line([(42, 30), (42, 54)], 6)
    return draw


def _docking(p):
    p.rect(36, 10, 64, 40, 6, r=4)
    p.arrow(50, 92, 50, 52, 7, 12)
    p.line([(20, 46), (80, 46)], 5)


def _radio(p):         # channel
    p.rect(30, 34, 70, 88, 7, r=8)
    p.line([(40, 34), (40, 10)], 6)
    p.line([(42, 52), (58, 52)], 5)
    p.line([(42, 66), (58, 66)], 5)


def _camera(p):
    p.rect(12, 30, 70, 74, 7, r=8)
    p.poly([(70, 44), (90, 32), (90, 72), (70, 60)], fill=False, w=6)
    p.circle(41, 52, 10, 6)


def _head(p):
    p.circle(50, 38, 20, 7)
    p.arc(50, 92, 32, 200, 340, 7)


def _head_reset(p):
    p.circle(50, 46, 18, 7)
    p.arc(50, 46, 36, 200, 340, 5)
    p.line([(84, 34), (86, 46), (74, 46)], 5)


def _phone(p):         # a phone with waves: connect a phone or a tablet
    p.rect(22, 10, 58, 90, 7, r=9)
    p.line([(34, 21), (46, 21)], 6)
    p.circle(40, 78, 4, fill=True)
    p.arc(60, 50, 18, 300, 60, 6)
    p.arc(60, 50, 31, 300, 60, 6)


def _plug(p):          # a plug: a key of a Stream Deck plugin
    p.line([(36, 10), (36, 30)], 8)
    p.line([(64, 10), (64, 30)], 8)
    p.rect(22, 30, 78, 58, 7, fill=True, r=10)
    p.line([(50, 58), (50, 74), (40, 90)], 8)


def _ok_mark(p):       # a plugin's OK
    p.circle(50, 50, 42, 8)
    p.line([(30, 52), (44, 66), (72, 36)], 10)


def _alert_mark(p):    # a plugin's alert
    p.poly([(50, 10), (92, 86), (8, 86)], fill=False, w=8)
    p.line([(50, 38), (50, 60)], 10)
    p.circle(50, 74, 5, fill=True)


def _face(p):          # emotes
    p.circle(50, 50, 38, 7)
    p.circle(36, 40, 5, fill=True)
    p.circle(64, 40, 5, fill=True)
    p.arc(50, 52, 22, 20, 160, 7)


DRAW.update({
    "goto_mine": _gem, "goto_salv": _beam, "goto_scan": _scan, "goto_social": _face, "emote": _face,
    "v_mining_use_consumable1": _flask(1), "v_mining_use_consumable2": _flask(2), "v_mining_use_consumable3": _flask(3),
    "v_mining_use_permanent_modifier": _cog, "ui_settings": _cog, "v_toggle_mining_laser_type": _bolt, "v_jettison_volatile_cargo": _jettison,
    "v_scanning_trigger_scan": _scan, "v_inc_scan_focus_level": _magnify("+"), "v_dec_scan_focus_level": _magnify("-"),
    "v_salvage_toggle_gimbal_mode": _gimbal, "v_salvage_reset_gimbal": _reset, "v_salvage_focus_fracture": _crack,
    "v_salvage_focus_disintegrate": _dust, "v_salvage_cycle_modifiers_left": _chevrons("L"),
    "v_salvage_cycle_modifiers_right": _chevrons("R"), "v_salvage_cycle_modifiers_structural": _cube,
    "v_salvage_focus_all_heads": _three, "v_salvage_decrease_beam_spacing": _space(False),
    "v_salvage_increase_beam_spacing": _space(True), "v_salvage_toggle_beam_spacing_axis": _axis,
    "tractor_beam_vehicle_decrease_distance": _tractor, "v_toggle_docking_request": _docking,
    "foip_cyclechannel": _radio, "foip_viewownplayer": _camera, "headtrack_enabled": _head,
    "headtrack_recenter_device": _head_reset, "ui_phone": _phone, "ui_plugin": _plug, "ui_ok": _ok_mark, "ui_alert": _alert_mark,
})


# --- emotes: one picture per emote -------------------------------------------------------------------
def _face(p, eyes="dots", mouth="smile", extra=None):
    p.circle(50, 52, 36, 6)
    if eyes == "dots":
        p.circle(37, 44, 4, fill=True); p.circle(63, 44, 4, fill=True)
    elif eyes == "closed":
        p.arc(37, 46, 7, 200, 340, 5); p.arc(63, 46, 7, 200, 340, 5)
    elif eyes == "happy":
        p.line([(30, 46), (37, 40), (44, 46)], 5); p.line([(56, 46), (63, 40), (70, 46)], 5)
    elif eyes == "flat":
        p.line([(30, 44), (44, 44)], 5); p.line([(56, 44), (70, 44)], 5)
    elif eyes == "x":
        for cx in (37, 63):
            p.line([(cx - 6, 38), (cx + 6, 50)], 5); p.line([(cx + 6, 38), (cx - 6, 50)], 5)
    elif eyes == "wink":
        p.circle(37, 44, 4, fill=True); p.line([(56, 45), (70, 45)], 5)
    elif eyes == "angry":
        p.line([(28, 36), (44, 42)], 5); p.line([(72, 36), (56, 42)], 5)
        p.circle(38, 47, 3, fill=True); p.circle(62, 47, 3, fill=True)
    if mouth == "smile":
        p.arc(50, 56, 16, 20, 160, 5)
    elif mouth == "frown":
        p.arc(50, 76, 14, 200, 340, 5)
    elif mouth == "open":
        p.d.chord((*p.p(36, 58), *p.p(64, 80)), 0, 180, fill=p.c)
    elif mouth == "o":
        p.circle(50, 68, 7, 5)
    elif mouth == "flat":
        p.line([(38, 68), (62, 68)], 5)
    elif mouth == "tongue":
        p.line([(38, 64), (62, 64)], 5); p.arc(52, 66, 8, 0, 180, 5)
    elif mouth == "smirk":
        p.line([(40, 68), (54, 68)], 5); p.arc(56, 60, 8, 20, 120, 5)
    if extra:
        extra(p)


def _hand_open(p, x=50, y=56, s=1.0):
    p.rect(x - 16 * s, y - 6 * s, x + 16 * s, y + 24 * s, 6, r=8 * s)
    for i, dx in enumerate((-12, -4, 4, 12)):
        p.line([(x + dx * s, y - 6 * s), (x + dx * s, y - (26 - abs(dx) * 0.6) * s)], 6)
    p.line([(x - 16 * s, y + 6 * s), (x - 28 * s, y - 6 * s)], 6)


def _thumb(up):
    def draw(p):
        y0, y1 = (44, 84) if up else (16, 56)
        p.rect(26, y0, 64, y1, 6, r=8)
        if up:
            p.line([(44, 44), (44, 20), (52, 14)], 7)
            for yy in (56, 66, 76):
                p.line([(64, yy), (72, yy)], 5)
        else:
            p.line([(44, 56), (44, 80), (52, 86)], 7)
            for yy in (24, 34, 44):
                p.line([(64, yy), (72, yy)], 5)
    return draw


def _figure(p, arms, legs="stand", x=50, head_y=20):
    p.circle(x, head_y, 9, fill=True)
    p.line([(x, head_y + 10), (x, head_y + 44)], 6)
    for a in arms:
        p.line(a, 6)
    if legs == "stand":
        p.line([(x, head_y + 44), (x - 10, head_y + 72)], 6); p.line([(x, head_y + 44), (x + 10, head_y + 72)], 6)
    elif legs == "wide":
        p.line([(x, head_y + 44), (x - 18, head_y + 72)], 6); p.line([(x, head_y + 44), (x + 18, head_y + 72)], 6)
    elif legs == "together":
        p.line([(x - 3, head_y + 44), (x - 3, head_y + 72)], 6); p.line([(x + 3, head_y + 44), (x + 3, head_y + 72)], 6)


def _wave(p):
    _hand_open(p, 46, 58)
    p.arc(46, 52, 40, 300, 340, 5); p.arc(46, 52, 48, 300, 340, 5)
    p.arc(46, 52, 40, 200, 240, 5)


def _salute(p):                            # figure with the right hand at the brow
    _figure(p, [[(50, 38), (70, 30), (60, 16)], [(50, 38), (40, 62)]], "together")


def _greet(p):                             # handshake
    p.line([(8, 40), (34, 40), (50, 54)], 7)
    p.line([(92, 40), (66, 40), (50, 54)], 7)
    p.rect(34, 46, 66, 70, 6, r=8)
    p.line([(42, 58), (58, 58)], 4)


def _cheer(p):
    _figure(p, [[(50, 38), (28, 14)], [(50, 38), (72, 14)]], "wide")


def _clap(p):
    p.poly([(36, 80), (28, 40), (40, 22), (50, 40)], fill=False, w=6)
    p.poly([(64, 80), (72, 40), (60, 22), (50, 40)], fill=False, w=6)
    for a, b in (((50, 14), (50, 4)), ((30, 16), (22, 8)), ((70, 16), (78, 8))):
        p.line([a, b], 5)


def _point(p):
    p.rect(14, 44, 50, 76, 6, r=8)
    p.line([(50, 50), (88, 50)], 7)
    p.line([(30, 44), (36, 34)], 6)


def _come(p):
    _hand_open(p, 36, 56, 0.85)
    p.arrow(92, 56, 62, 56, 7, 12)


def _wait(p):
    _hand_open(p, 50, 58, 1.15)


def _dance(p):
    _figure(p, [[(40, 38), (22, 26)], [(40, 38), (56, 50)]], "wide", x=40)
    p.line([(78, 18), (78, 52)], 5); p.circle(72, 54, 6, fill=True); p.line([(78, 18), (90, 24)], 5)


def _bow(p):                               # bent at the waist
    p.circle(24, 48, 9, fill=True)
    p.line([(32, 44), (60, 34)], 6)        # back, bent forward
    p.line([(36, 46), (36, 66)], 6)        # arm hanging
    p.line([(60, 34), (56, 90)], 6)
    p.line([(60, 34), (68, 90)], 6)


def _sit(p):
    p.circle(40, 18, 9, fill=True)
    p.line([(40, 28), (40, 56), (66, 56), (66, 84)], 6)
    p.line([(40, 40), (58, 48)], 6)
    p.line([(28, 40), (28, 86)], 5); p.line([(28, 62), (72, 62)], 5)


def _flex(p):                              # double biceps
    _figure(p, [[(50, 36), (26, 36), (24, 14)], [(50, 36), (74, 36), (76, 14)]], "wide")
    p.circle(20, 12, 5, fill=True); p.circle(80, 12, 5, fill=True)


def _atease(p):
    _figure(p, [[(50, 38), (38, 52), (50, 58)], [(50, 38), (62, 52), (50, 58)]], "wide")


def _attention(p):
    _figure(p, [[(50, 32), (42, 58)], [(50, 32), (58, 58)]], "together")


def _fist(p):
    p.rect(22, 30, 74, 72, 6, r=10)
    for x in (35, 48, 61):
        p.line([(x, 30), (x, 46)], 4)
    p.line([(22, 52), (40, 52)], 6)


def _threaten(p):
    _fist(p)
    p.line([(80, 20), (90, 12)], 5); p.line([(84, 32), (96, 30)], 5)


def _chicken(p):
    p.circle(50, 54, 26, 6)
    p.poly([(76, 54), (92, 60), (76, 64)])
    p.circle(58, 48, 4, fill=True)
    p.arc(44, 24, 8, 180, 360, 5); p.arc(56, 24, 8, 180, 360, 5)
    p.line([(46, 80), (42, 92)], 5); p.line([(56, 80), (60, 92)], 5)


def _launch(p):                            # rocket
    p.poly([(50, 8), (64, 30), (64, 66), (36, 66), (36, 30)], fill=False, w=6)
    p.circle(50, 38, 6, 5)
    p.poly([(36, 50), (22, 70), (36, 66)]); p.poly([(64, 50), (78, 70), (64, 66)])
    p.line([(44, 74), (42, 90)], 5); p.line([(56, 74), (58, 90)], 5)


def _zz(p):
    p.line([(70, 10), (86, 10), (70, 26), (86, 26)], 4)


def _tear(p):
    p.poly([(36, 54), (31, 66), (36, 70), (41, 66)])


def _note(p):
    p.line([(80, 22), (80, 46)], 4); p.circle(75, 48, 5, fill=True); p.line([(80, 22), (90, 28)], 4)


def _heart(p):
    p.circle(76, 20, 6, fill=True); p.circle(87, 20, 6, fill=True); p.poly([(70, 23), (93, 23), (81.5, 36)])


def _cloud(p):
    p.circle(80, 70, 8, 4); p.circle(88, 60, 6, 4)


def _waves(p):
    for y in (16, 26):
        p.line([(68, y), (74, y - 4), (80, y), (86, y - 4), (92, y)], 4)


def _grawlix(p):
    p.text(80, 18, "#!", 26)


EMOTES = {
    "emote_wave": _wave, "emote_salute": _salute, "emote_greet": _greet,
    "emote_agree": _thumb(True), "emote_disagree": _thumb(False),
    "emote_cheer": _cheer, "emote_clap": _clap,
    "emote_laugh": lambda p: _face(p, "happy", "open"), "emote_point": _point, "emote_come": _come,
    "emote_wait": _wait, "emote_dance": _dance, "emote_bow": _bow, "emote_sit": _sit, "emote_flex": _flex,
    "emote_atease": _atease, "emote_attention": _attention, "emote_threaten": _threaten,
    "emote_taunt": lambda p: _face(p, "wink", "tongue"), "emote_gloat": lambda p: _face(p, "flat", "smirk"),
    "emote_rude": lambda p: _face(p, "angry", "frown", _grawlix), "emote_angry": lambda p: _face(p, "angry", "frown"),
    "emote_cry": lambda p: _face(p, "closed", "frown", _tear), "emote_gasp": lambda p: _face(p, "dots", "o"),
    "emote_failure": lambda p: _face(p, "x", "frown"), "emote_bored": lambda p: _face(p, "flat", "flat"),
    "emote_sleep": lambda p: _face(p, "closed", "flat", _zz), "emote_blah": lambda p: _face(p, "flat", "tongue"),
    "emote_burp": lambda p: _face(p, "closed", "open", _cloud), "emote_smell": lambda p: _face(p, "closed", "frown", _waves),
    "emote_whistle": lambda p: _face(p, "dots", "o", _note), "emote_flirt": lambda p: _face(p, "wink", "smile", _heart),
    "emote_chicken": _chicken, "emote_launch": _launch,
}
DRAW.update(EMOTES)


# --- MEMORY (memory.py): the pictures on its cards, filled shapes that read at a glance, and the back --------
def _erase(p, fn):
    """Draws fn with the pen clear (it cuts a gap into what is there), then the colour again."""
    c, p.c = p.c, (0, 0, 0, 0)
    try:
        fn()
    finally:
        p.c = c


def _ell(cx, cy, rx, ry, rot, t0, t1, n=36):
    a = math.radians(rot)
    out = []
    for k in range(n + 1):
        t = t0 + (t1 - t0) * k / n
        x, y = rx * math.cos(t), ry * math.sin(t)
        out.append((cx + x * math.cos(a) - y * math.sin(a), cy + x * math.sin(a) + y * math.cos(a)))
    return out


def _m_planet(p):        # a planet with a ring: the ring behind it, the planet, the ring in front
    p.line(_ell(50, 52, 45, 13, -18, 0, 2 * math.pi), 6)
    p.circle(50, 50, 25, fill=True)
    front = _ell(50, 52, 45, 13, -18, 0.15, math.pi - 0.15)
    _erase(p, lambda: p.line(front, 15))
    p.line(front, 6)


def _m_star(p):
    pts = [(50 + (41 if k % 2 == 0 else 17) * math.cos(math.radians(-90 + 36 * k)),
            54 + (41 if k % 2 == 0 else 17) * math.sin(math.radians(-90 + 36 * k))) for k in range(10)]
    p.poly(pts)


def _m_moon(p):          # a crescent
    p.circle(48, 52, 36, fill=True)
    _erase(p, lambda: p.circle(66, 40, 31, fill=True))


def _m_comet(p):         # a head and its tail
    p.poly([(56, 24), (76, 44), (14, 88)])
    p.circle(67, 33, 16, fill=True)
    _erase(p, lambda: p.line([(44, 30), (18, 56)], 6))
    p.line([(40, 24), (22, 42)], 5)
    p.line([(76, 58), (56, 80)], 5)


def _m_rocket(p):        # a plain rocket (no ship of the game): nose, body, fins, window, flame
    p.poly([(50, 8), (62, 26), (62, 62), (38, 62), (38, 26)])
    p.poly([(38, 40), (24, 66), (38, 64)])
    p.poly([(62, 40), (76, 66), (62, 64)])
    _erase(p, lambda: p.circle(50, 34, 7, fill=True))
    p.poly([(43, 68), (57, 68), (50, 90)])


def _m_satellite(p):     # a body, two solar panels and a dish
    p.rect(40, 40, 60, 62, fill=True, r=3)
    for x0, x1 in ((6, 34), (66, 94)):
        p.rect(x0, 42, x1, 60, 5, r=2)
        p.line([((x0 + x1) / 2, 42), ((x0 + x1) / 2, 60)], 4)
    p.line([(34, 51), (40, 51)], 5)
    p.line([(60, 51), (66, 51)], 5)
    p.line([(50, 40), (50, 26)], 5)
    p.arc(50, 16, 12, 20, 160, 6)


def _m_galaxy(p):        # two spiral arms round a bright middle
    for turn in (0.0, math.pi):
        pts = [(50 + (5 + 11 * t) * math.cos(t + turn), 50 + (5 + 11 * t) * math.sin(t + turn) * 0.8)
               for t in [k * 0.12 for k in range(32)]]
        p.line(pts, 7)
    p.circle(50, 50, 9, fill=True)


def _m_ufo(p):           # a flying saucer with its dome and lights
    box = (*p.p(8, 48), *p.p(92, 72))
    p.d.ellipse(box, fill=p.c)
    p.d.pieslice((*p.p(30, 28), *p.p(70, 68)), 180, 360, fill=p.c)
    _erase(p, lambda: p.line([(26, 48), (74, 48)], 5))
    for x in (28, 50, 72):
        _erase(p, lambda x=x: p.circle(x, 62, 4, fill=True))
    p.line([(36, 76), (30, 88)], 5)
    p.line([(64, 76), (70, 88)], 5)


def _m_back(p):          # the back of a card: a small four-point spark
    p.poly([(50, 18), (58, 42), (82, 50), (58, 58), (50, 82), (42, 58), (18, 50), (42, 42)])


DRAW.update({"mem_planet": _m_planet, "mem_star": _m_star, "mem_moon": _m_moon, "mem_comet": _m_comet,
             "mem_rocket": _m_rocket, "mem_satellite": _m_satellite, "mem_galaxy": _m_galaxy, "mem_ufo": _m_ufo,
             "mem_back": _m_back})


# StarDeck's field ids (Stream Deck keys) -> HandDeck's icons
FIELD_ICON = {"ifcs_coupled": "decouple", "ifcs_cruise": "cruise", "doors_open": "doors", "doors_lock": "door_lock",
              "pwr_engines": "pwr_eng", "pwr_shields": "pwr_shld", "pwr_weapons": "pwr_wpn", "ifcs_g_safe": "g_safe",
              "ifcs_esp": "esp", "ifcs_speed_limiter": "spd_lim", "ifcs_prox_assist": "prox", "ifcs_gravity_comp": "gravcomp",
              "wpn_gimbal": "gimbal", "flight_light_amp": "light_amp", "turret_light_amp": "light_amp"}
PAGE_ICON = {"flight": "master_mode", "pilot": "master_mode", "mining": "goto_mine", "salvage": "goto_salv",
             "scanning": "goto_scan", "social": "goto_social", "on foot": "mobiglas", "ship": "pwr_all"}


MY_DIR = None        # the HandDeck folder's icons folder: your own key pictures (CUSTOMIZE HANDDECK), "my:<name>"


HOME = None          # the HandDeck folder: icon packs ("pack:<pack id>/<file>", iconpacks.py)


def is_mine(name):
    """A picture of your own: one you added ("my:<name>") or one from an icon pack ("pack:<pack id>/<file>")."""
    return isinstance(name, str) and (name.startswith("my:") or name.startswith("pack:"))


def animated(name):
    """The icon pack picture moves (an animated GIF or WEBP): the panel draws it again ~10 times a second."""
    if not (isinstance(name, str) and name.startswith("pack:") and name.lower().endswith((".gif", ".webp"))):
        return False
    pic = _pack_pic(name, 72)
    return bool(pic and pic.animated)


def frame_no(name, now=None):
    """Which frame of a moving pack picture shows now (part of what makes the panel draw again)."""
    import time
    pic = _pack_pic(name, 72)
    return pic.index_at(time.time() if now is None else now) if pic and pic.animated else 0


def key_for(btn):
    """Which icon a button uses: one chosen in the editor (or your own picture), else its field, action, page or
    special kind."""
    if btn.get("icon") in DRAW or is_mine(btn.get("icon")):
        return btn["icon"]
    if btn.get("kind") == "goto":
        t = str(btn.get("target", ""))
        n = "goto_" + t.rstrip("123").lower()
        return n if n in DRAW else PAGE_ICON.get(t.lower())
    a = btn.get("action") or ""
    if a in DRAW:
        return a
    if a.startswith("emote_"):
        return "emote"
    f = btn.get("field")
    return FIELD_ICON.get(f, f) or a or btn.get("kind")


def get(name, size, color):
    """The icon as an RGBA image (None when there is no icon of that name)."""
    if isinstance(name, str) and name.startswith("pack:"):
        pic = _pack_pic(name, size)
        return pic.frame_at(time.time()) if pic else None
    if is_mine(name):
        return _mine(name[3:], size)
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


def _mine(base, size):
    """Your own picture (PNG in HandDeck\\icons), fitted into size x size, its own colours. None if it's gone."""
    import os
    import re
    if MY_DIR is None or not re.match(r"^[a-z0-9][a-z0-9_-]{0,39}$", base):
        return None
    path = os.path.join(MY_DIR, base + ".png")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return None
    k = ("my", base, size, mt)
    if k in _CACHE:
        return _CACHE[k]
    try:
        im = Image.open(path).convert("RGBA")
    except Exception:
        return None
    im.thumbnail((size, size), Image.LANCZOS)
    out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    out.alpha_composite(im, ((size - im.width) // 2, (size - im.height) // 2))
    _CACHE[k] = out
    return out


def _pack_pic(name, size):
    """An icon pack picture (still or moving), fitted into size x size, its own colours; None if the pack is gone."""
    if HOME is None:
        return None
    from . import iconpacks, sdimage
    path = iconpacks.resolve(HOME, name)
    return sdimage.load(path, size) if path else None
