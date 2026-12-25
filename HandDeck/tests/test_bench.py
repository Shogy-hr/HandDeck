"""HandDeck test bench: a pretend SteamVR and pretend hands, so the hand and panel logic can be checked in a
second, without a headset. Each test plays one situation (a fist closing on the panel, a pointing finger, a
tracking drop ...) frame by frame at 90 Hz and checks what HandDeck does.

    python tests/test_bench.py          (from the HandDeck folder that holds app/)

What it can't check: how well the real Frame tracks real hands. That stays a short check in VR.
"""
import math
import os
import sys
import tempfile
import time
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "app"))
from handdeck import main as M, settings  # noqa: E402
from handdeck.vr import VR  # noqa: E402

LOG = []
M.log = LOG.append


class Clock:
    def __init__(self):
        self.t = 1000.0

    def time(self):
        return self.t

    def sleep(self, s):
        self.t += s


CLOCK = Clock()
M.time = types.SimpleNamespace(time=CLOCK.time, sleep=CLOCK.sleep)


# --- pretend hands ------------------------------------------------------------------------------------------
def hand_bones(curl, thumb_up=False):
    """31 OpenVR hand bones in the hand's own space. curl: 4 values for index, middle, ring, little
    (0 = straight, 1 = fully bent). Fingers point along -z (forward), the back of the hand is +y."""
    b = np.zeros((31, 3))
    b[1] = (0, 0, 0.0)                                   # wrist
    for k, f0 in enumerate((6, 11, 16, 21)):
        x = 0.03 - k * 0.02
        p = np.array([x, 0.0, -0.09])                   # knuckle
        b[f0] = p
        b[f0 + 1] = p
        ang = 0.0
        for seg, ln in enumerate((0.045, 0.028, 0.02)):
            ang += curl[k] * math.radians(80)          # each joint bends further down (-y)
            d = np.array([0.0, -math.sin(ang), -math.cos(ang)])
            p = p + d * ln
            b[f0 + 2 + seg] = p
    b[2:6] = [(0.04, -0.01, -0.03), (0.05, -0.01, -0.05), (0.055, 0.01 if thumb_up else -0.01, -0.07),
              (0.06, 0.02 if thumb_up else -0.012, -0.085)]
    return b


FIST = (1, 1, 1, 1)
OPEN = (0, 0, 0, 0)
POINT = (0, 1, 1, 1)                                     # index straight, the rest bent


class FakeVR:
    """The parts of VR that the hand and panel logic use, without SteamVR."""
    fist = VR.fist
    _straight = staticmethod(VR._straight)
    watch_frame = VR.watch_frame
    to_panel = VR.to_panel

    def __init__(self):
        self.cfg = {"anchor": "world", "watch_flip": 0}
        self.hand_bones = {}
        self._fist = {}
        self.dev_pose = {}
        self.trig = {}
        self.tex_w, self.tex_h = 768, 720
        self.dash_mode = False
        self.panel_m = np.hstack([np.eye(3), np.array([[0.0], [1.2], [-0.45]])])
        self.moves = 0

    def width_m(self):
        return 0.34

    def device_m(self, dev):
        p = self.dev_pose.get(dev)
        return None if p is None else np.hstack([np.eye(3), np.asarray(p, float).reshape(3, 1)])

    def set_hand(self, side, pos, curl, t=None, thumb_up=False):
        dev = 1 if side == "left" else 2
        self.dev_pose[dev] = pos
        self.hand_bones[side] = (dev, hand_bones(curl, thumb_up), CLOCK.t if t is None else t)

    def trigger_down(self, dev):
        return self.trig.get(dev, False)

    def move_panel(self, p):
        self.panel_m = self.panel_m.copy()
        self.panel_m[:, 3] = p
        self.moves += 1

    def restore_panel(self, m):
        self.panel_m = m.copy()

    def panel_offsets(self):
        return (0.45, 0.0, 0.3)


def new_mover(anchor="world", detached=True):
    ini = os.path.join(tempfile.mkdtemp(), "config.ini")
    open(ini, "w").write("[panel]\n")
    cfg = {"locked": False, "anchor": anchor, "cfg_path": ini}
    mv = M.Mover(cfg)
    mv.detached = lambda: detached
    vr = FakeVR()
    vr.cfg["anchor"] = anchor
    return mv, vr, cfg


def run(mv, vr, secs, each=None):
    """Plays secs of frames at 90 Hz; each(t) may change the hands first. Returns True if a move started."""
    started = False
    for _ in range(int(secs * 90)):
        CLOCK.t += 1 / 90
        if each:
            each(CLOCK.t)
        if mv.on:
            mv.update(vr, {})
        elif mv.try_pinch(vr):
            started = True
    return started


ON_PANEL = (0.0, 1.2, -0.43)           # 2 cm in front of the panel's middle (world)


def hand_at(p):
    """Hand pose so that the palm (knuckle middle) lands on world point p."""
    palm = np.mean(hand_bones(FIST)[[7, 12, 17, 22]], axis=0)
    return np.asarray(p) - palm


# --- the tests ----------------------------------------------------------------------------------------------
RESULTS = []


def test(item, name):
    def wrap(fn):
        LOG.clear()
        try:
            ok, note = fn()
        except Exception as e:                      # a crash is a failure too
            ok, note = False, "crashed: %r" % e
        RESULTS.append((item, name, ok, note))
        return fn
    return wrap


@test(16, "a fist closed on the panel grabs it at once")
def _():
    mv, vr, _ = new_mover()
    vr.set_hand("right", hand_at(ON_PANEL), OPEN)
    run(mv, vr, 0.3, lambda t: vr.set_hand("right", hand_at(ON_PANEL), OPEN))
    t0 = CLOCK.t
    got = run(mv, vr, 0.5, lambda t: vr.set_hand("right", hand_at(ON_PANEL), FIST))
    dt = mv.on["t0"] - t0 if mv.on else -1
    return got and mv.on["mode"] == "fist" and dt < 0.25, "grabbed %.2f s after closing" % dt


@test(16, "a fist closed a moment before reaching the panel still grabs")
def _():
    mv, vr, _ = new_mover()
    far = (0.0, 1.2, -0.10)
    run(mv, vr, 0.2, lambda t: vr.set_hand("right", hand_at(far), FIST))       # closed 35 cm in front
    got = run(mv, vr, 0.3, lambda t: vr.set_hand("right", hand_at(ON_PANEL), FIST))
    return bool(got), "closed 0.2 s before arriving"


@test(17, "a fist that stays closed and arrives late does not grab")
def _():
    mv, vr, _ = new_mover()
    far = (0.0, 1.2, -0.10)
    run(mv, vr, 1.0, lambda t: vr.set_hand("right", hand_at(far), FIST))       # closed a full second away
    got = run(mv, vr, 0.5, lambda t: vr.set_hand("right", hand_at(ON_PANEL), FIST))
    return not got, "not grabbed" if not got else "grabbed by mistake"


@test(17, "a fist 20 cm in front of the panel does not grab")
def _():
    mv, vr, _ = new_mover()
    p = (0.0, 1.2, -0.25)
    run(mv, vr, 0.2, lambda t: vr.set_hand("right", hand_at(p), OPEN))
    got = run(mv, vr, 1.0, lambda t: vr.set_hand("right", hand_at(p), FIST))
    why = [l for l in LOG if "not grabbed" in l]
    return not got and bool(why), why[0] if why else "no log line"


@test(17, "a 0.1 s flicker of 'fist' in the tracking does not grab")
def _():
    mv, vr, _ = new_mover()
    seq = lambda t: vr.set_hand("right", hand_at(ON_PANEL), FIST if (t % 1.0) < 0.1 else OPEN)
    got = run(mv, vr, 3.0, seq)
    return not got, "3 flickers, no grab" if not got else "grabbed by mistake"


@test(11, "the hand that carries the panel never grabs it")
def _():
    mv, vr, _ = new_mover(anchor="left", detached=False)
    run(mv, vr, 0.2, lambda t: vr.set_hand("left", hand_at(ON_PANEL), OPEN))
    got = run(mv, vr, 1.0, lambda t: vr.set_hand("left", hand_at(ON_PANEL), FIST))
    return not got, "left hand (carrying) made a fist on the panel: no grab" if not got else "grabbed by mistake"


@test(20, "a pointing hand (index straight) is never a fist")
def _():
    mv, vr, _ = new_mover()
    got = run(mv, vr, 1.5, lambda t: vr.set_hand("right", hand_at(ON_PANEL), POINT))
    half = (0.65, 1, 1, 1)                          # index only half bent (straightness about 0.76)
    got2 = run(mv, vr, 1.0, lambda t: vr.set_hand("right", hand_at(ON_PANEL), half))
    return not got and not got2, "pointing and half-pointing: no grab" if not (got or got2) else "grabbed"


@test(3, "pressing keys (pointing) all over the SET page grabs nothing")
def _():
    mv, vr, _ = new_mover()
    def wander(t):
        x = 0.15 * math.sin(t * 2.0)
        y = 1.2 + 0.12 * math.cos(t * 1.3)
        vr.set_hand("right", hand_at((x, y, -0.44)), POINT)
    got = run(mv, vr, 5.0, wander)
    return not got, "5 s of pressing: no grab" if not got else "grabbed"


@test(23, "close and open at once: the panel stays exactly where it was")
def _():
    mv, vr, _ = new_mover()
    start = vr.panel_m.copy()
    run(mv, vr, 0.2, lambda t: vr.set_hand("right", hand_at(ON_PANEL), OPEN))
    p = [0.0]
    def grab_and_yank(t):
        p[0] += 0.004                                  # the hand moves 36 cm/s while the fist is closed
        vr.set_hand("right", hand_at((p[0], 1.2, -0.43)), FIST)
    run(mv, vr, 0.25, grab_and_yank)
    run(mv, vr, 0.2, lambda t: vr.set_hand("right", hand_at((p[0], 1.2, -0.43)), OPEN))
    same = np.allclose(vr.panel_m, start)
    return same and mv.on is None and any("opened at once" in l for l in LOG), \
        "panel back at its place" if same else "panel moved %.0f cm" % (100 * np.linalg.norm(vr.panel_m[:, 3] - start[:, 3]))


@test(16, "a real grab moves the panel and opening the hand puts it down")
def _():
    mv, vr, cfg = new_mover()
    start = vr.panel_m[:, 3].copy()
    run(mv, vr, 0.2, lambda t: vr.set_hand("right", hand_at(ON_PANEL), OPEN))
    p = [0.0]
    def move(t):
        p[0] = min(p[0] + 0.003, 0.25)
        vr.set_hand("right", hand_at((p[0], 1.2, -0.43)), FIST)
    run(mv, vr, 1.2, move)
    run(mv, vr, 0.2, lambda t: vr.set_hand("right", hand_at((p[0], 1.2, -0.43)), OPEN))
    moved = float(np.linalg.norm(vr.panel_m[:, 3] - start))
    saved = "forward_m" in open(cfg["cfg_path"]).read()
    return mv.on is None and moved > 0.2 and saved, "moved %.0f cm, put down, position saved" % (moved * 100)


@test(18, "holding still 2.5 s pins the panel, DISTANCE/HEIGHT take the new place")
def _():
    mv, vr, cfg = new_mover()
    run(mv, vr, 0.2, lambda t: vr.set_hand("right", hand_at(ON_PANEL), OPEN))
    run(mv, vr, 0.3, lambda t: vr.set_hand("right", hand_at(ON_PANEL), FIST))
    run(mv, vr, 3.0, lambda t: vr.set_hand("right", hand_at(ON_PANEL), FIST))
    held = any("held still" in l for l in LOG)
    return mv.on is None and held and cfg.get("forward_m") == 0.45 and cfg.get("down_m") == 0.3, \
        "pinned after holding still; forward 0.45 m, down 0.30 m saved"


@test(19, "laser: push the controller forward and the panel goes far; shoot again to pin")
def _():
    mv, vr, _ = new_mover()
    vr.dev_pose[3] = (0.0, 1.2, 0.3)                    # controller 75 cm behind the panel's middle
    mv.start(None, "ray", np.array([0.0, 1.2, -0.45]), vr, dev=3)
    vr.trig[3] = False
    def push(t):
        z = vr.dev_pose[3][2] - 0.003
        vr.dev_pose[3] = (0.0, 1.2, max(z, 0.0))       # 30 cm forward
    run(mv, vr, 1.2, push)
    dist = float(np.linalg.norm(vr.panel_m[:, 3] - np.array(vr.dev_pose[3])))
    vr.trig[3] = True
    run(mv, vr, 0.05)
    return mv.on is None and dist > 1.4, "panel %.1f m away after a 30 cm push, pinned by the second shot" % dist


@test(22, "the watch stays on the wrist through a 0.6 s tracking drop, goes after 1 s")
def _():
    vr = FakeVR()
    vr.set_hand("left", (0.0, 1.0, -0.3), OPEN, t=CLOCK.t)
    a = vr.watch_frame("left", CLOCK.t + 0.6)
    b = vr.watch_frame("left", CLOCK.t + 1.2)
    return a is not None and b is None, "kept at 0.6 s, gone at 1.2 s" if a is not None and b is None else "wrong"


@test(13, "START WITH STEAMVR and WINDOW need at least 1 s, even with HOLD TIME 0.3")
def _():
    d = types.SimpleNamespace(cfg={"hold_s": 0.3}, ui={"page": "SET", "set_page": 0})
    from handdeck import panel
    # find the SET page and key that holds START WITH STEAMVR
    for pg in range(len(settings.SET_LIST) // 3 + 1):
        for b in range(12):
            a = panel.set_action(("btn", b)[1], pg)
            if a and a[0] in ("inc", "dec") and a[1] == "autostart":
                d.ui["set_page"] = pg
                s = M.Deck.hold_for(d, ("btn", b))
                other = None
                for b2 in range(12):
                    a2 = panel.set_action(b2, pg)
                    if a2 and a2[0] in ("inc", "dec") and a2[1] not in settings.HOLD_KEYS:
                        other = M.Deck.hold_for(d, ("btn", b2))
                        break
                return s >= 1.0 and (other is None or other == 0.3), \
                    "START WITH STEAMVR %.1f s, other keys %s s" % (s, other)
    return False, "START WITH STEAMVR not found on the SET pages"


@test(12, "FINGER DOT is off unless turned on")
def _():
    s = open(os.path.join(os.path.dirname(M.__file__), "main.py"), encoding="utf-8").read()
    i = s.find("finger_dot = ")
    return s[i:i + 14].strip().endswith("0"), s[i:i + 14].strip()


@test(39, "Stop HandDeck reaches a HandDeck that still waits for SteamVR")
def _():
    d = tempfile.mkdtemp()
    M.TAKEOVER = os.path.join(d, "take_over.flag")
    started = 100.0
    open(M.TAKEOVER, "w").write("stop 1234")
    os.utime(M.TAKEOVER, (200, 200))
    yes = M.stop_requested(started)
    open(M.TAKEOVER, "w").write("5678")                # another copy taking over is not a stop
    os.utime(M.TAKEOVER, (300, 300))
    no = M.stop_requested(started)
    return yes and not no, "stop seen; a take-over is not taken for a stop"


@test("2b", "PANEL ON: left key = LEFT ARM, right key = RIGHT ARM; the middle only shows where the panel is")
def _():
    from handdeck import panel
    n = [i for i, x in enumerate(settings.SET_LIST) if x and x[0] == "anchor"][0]
    pg, row = divmod(n, panel.SET_ROWS)
    acts = [panel.set_action(row * 4 + c, pg) for c in range(4)]
    want = [("set", "anchor", "left"), None, None, ("set", "anchor", "right")]
    direct = settings.step("anchor", "world", ("=", "right")) == "right"
    others = panel.set_action(((n + 1) % panel.SET_ROWS) * 4, pg) if n + 1 < len(settings.SET_LIST) else None
    ok = acts == want and direct and (others is None or others[0] in ("dec", "page"))
    return ok, "SET page %d: %s" % (pg + 1, ", ".join(a[2] if a else "(shows)" for a in acts))


@test("40", "taking the panel off the arm: IN FRONT from the grab on (on_start); an accidental grab is undone")
def _():
    mv, vr, cfg = new_mover("left", detached=False)
    ev = []
    mv.on_start = lambda: ev.append(("start", vr.moves))
    mv.on_drop = lambda: ev.append(("drop", vr.moves))
    mv.on_cancel = lambda was: ev.append(("undo", vr.moves))
    # an accidental fist (closed and opened at once): started, then undone, no drop
    vr.set_hand("right", hand_at(ON_PANEL), OPEN)
    run(mv, vr, 0.3)
    run(mv, vr, 0.2, lambda t: vr.set_hand("right", hand_at(ON_PANEL), FIST))
    run(mv, vr, 0.3, lambda t: vr.set_hand("right", hand_at(ON_PANEL), OPEN))
    accident = [e[0] for e in ev]
    ev.clear()
    # a real move: closed, moved 20 cm, opened: switched before the panel moved, one drop
    run(mv, vr, 0.2, lambda t: vr.set_hand("right", hand_at(ON_PANEL), FIST))
    run(mv, vr, 0.6, lambda t: vr.set_hand("right", hand_at((0.2, 1.2, -0.43)), FIST))
    run(mv, vr, 0.3, lambda t: vr.set_hand("right", hand_at((0.2, 1.2, -0.43)), OPEN))
    real = [e[0] for e in ev]
    first_move = ev[0][1] if ev else -1
    ok = accident == ["start", "undo"] and real == ["start", "drop"] and mv.on is None
    ok = ok and ev[1][1] > first_move          # it switched before the panel moved
    return ok, "accident: %s; real move: %s" % (" > ".join(accident), " > ".join(real))


@test("40b", "ARM PANEL only shows (ON HAND on an arm, OPENS IN FRONT in front): no keys on its row")
def _():
    from handdeck import panel
    n = [i for i, x in enumerate(settings.SET_LIST) if x and x[0] == "arm_style"][0]
    pg, row = divmod(n, panel.SET_ROWS)
    acts = [panel.set_action(row * 4 + c, pg) for c in range(4)]
    on_arm = settings.show("arm_style", panel.info_value("arm_style", {"anchor": "left"}))
    front = settings.show("arm_style", panel.info_value("arm_style", {"anchor": "world"}))
    return acts == [None] * 4 and on_arm == "ON HAND" and front == "OPENS IN FRONT", "%s / %s, keys %s" % (on_arm, front, acts)


@test("41", "watch tap: a fingertip or knuckle within 4.5 cm taps once; 8 cm away re-arms; far does nothing")
def _():
    from handdeck import watch as W
    w = W.Watch.__new__(W.Watch)
    w.frame = (np.array([0.0, 1.0, -0.3]), None, None, None)
    w.tap_armed, w.flash_t = True, 0.0
    c = w.frame[0]
    far = w.tapped(c + (0, 0.09, 0), [c + (0.1, 0, 0)])
    knuckle = w.tapped(None, [c + (0.2, 0, 0), c + (0, 0.04, 0)])        # index tip lost, a knuckle on the face
    again = w.tapped(c + (0, 0.02, 0))                                     # still there: no second tap
    w.tapped(c + (0, 0.09, 0))                                             # away
    tip = w.tapped(c + (0.03, 0.0, 0.0))
    ok = not far and knuckle and not again and tip
    return ok, "far %s, knuckle %s, held %s, tip after moving away %s" % (far, knuckle, again, tip)


@test("42", "tab row: RECENTER is a wide key with its name, SET a small gear at the end; laser grabs on the header")
def _():
    from handdeck import panel
    L = panel.relayout()
    rec, st = L.tabs["RECENTER"], L.tabs["SET"]
    names = list(L.tabs)
    pages = [n for n in names if n not in ("RECENTER", "SET")]
    tw = L.tabs[pages[0]][2] - L.tabs[pages[0]][0]
    order = names[-2:] == ["RECENTER", "SET"]
    wide = rec[2] - rec[0] > 1.8 * tw and st[2] - st[0] < tw + 10
    fits = st[2] <= L.W - panel.PAD + 1
    head = L.hit_laser(40, panel.PAD + 20) == ("move", None) and L.hit(40, panel.PAD + 20) is None
    img = panel.render({"page": "SET", "set_page": 0, "values": {"anchor": "world"}}, None, set(), "demo")
    return order and wide and fits and head and img is not None, "RECENTER %d px, SET %d px, page tab %d px, header grab %s" % (
        rec[2] - rec[0], st[2] - st[0], tw, head)


@test("43", "SEAT / ON FOOT: one placement per change, after a second, not while busy, not again on the same place")
def _():
    st = {}
    f = M.seat_foot_change
    out = []
    out.append(f(st, "seat", 0.0, False))           # first seen
    out.append(f(st, "seat", 0.5, False))           # not a second yet
    out.append(f(st, "seat", 1.1, True))            # busy (moving the panel)
    out.append(f(st, "seat", 1.2, False))           # -> seat
    out.append(f(st, "seat", 5.0, False))           # nothing more
    out.append(f(st, None, 6.0, False))             # unknown: ignored
    out.append(f(st, "foot", 7.0, False))           # stood up: wait
    out.append(f(st, "seat", 7.4, False))           # sat again before a second: flicker
    out.append(f(st, "seat", 8.5, False))           # same place as already done: nothing
    out.append(f(st, "foot", 9.0, False))
    out.append(f(st, "foot", 10.1, False))          # -> foot
    want = [None, None, None, "seat", None, None, None, None, None, None, "foot"]
    return out == want, " ".join(str(x) for x in out)


@test("44", "CALIBRATE FINGER? band: START and LATER are keys while it shows, gone after its time; update check is fresh")
def _():
    from handdeck import panel, updater
    L = panel.relayout()
    L.offer_until = time.time() + 5
    st, la = L.offer_box()
    a = L.hit((st[0] + st[2]) / 2, (st[1] + st[3]) / 2)
    b = L.hit((la[0] + la[2]) / 2, (la[1] + la[3]) / 2)
    img = panel.render({"page": "PILOT" if "PILOT" in panel.model.PAGES else panel.model.PAGE_ORDER[0], "values": {}},
                       None, set(), "demo")
    L.offer_until = 0.0
    c = L.hit((st[0] + st[2]) / 2, (st[1] + st[3]) / 2)
    u = updater.Updater.__new__(updater.Updater)
    u.url = "https://example.org/v.json"
    fresh = u.fresh_url().startswith("https://example.org/v.json?t=")
    ok = a == ("offer", "start") and b == ("offer", "later") and (c is None or c[0] != "offer") and fresh and img is not None
    return ok, "start %s, later %s, after %s, fresh url %s" % (a, b, c, fresh)


def _alert_frame(seated=True, gear=1, radar=500.0, vsi=0.0, landed=False, coupled=True, doors=False, health=100.0,
                 hull=1.0, misl=1, vtype=None):
    from handdeck import mock_game as MG
    T = MG.T
    f = MG.api_pb2.TelemetryStreamResponse()
    f.actor.vitals.health.current, f.actor.vitals.health.max = health, 100.0
    if not seated:
        f.actor.state.locomotion = T.ActorLocomotionState.Value("ACTOR_LOCOMOTION_STATE_ON_FOOT")
        return f
    f.actor.state.locomotion = T.ActorLocomotionState.Value("ACTOR_LOCOMOTION_STATE_SEATED")
    f.actor.state.crew_role = T.ActorCrewRole.Value("ACTOR_CREW_ROLE_PILOT")
    v = f.vehicle.state
    v.name = "Test"
    v.health = hull
    v.flight.state.gear = gear                    # 1 retracted, 3 deployed
    v.flight.state.is_landed = landed
    v.flight.settings.ifcs_coupled.CopyFrom(T.Availability(enabled=coupled, active=coupled))
    v.flight.instruments.radar_altitude, v.flight.instruments.vertical_speed_indicator = radar, vsi
    v.doors.open_state = T.VehicleDoorState.DoorOpenState.Value("DOOR_OPEN_STATE_OPENED" if doors else "DOOR_OPEN_STATE_CLOSED")
    v.annunciators.misl = misl
    if vtype:
        v.type = T.VehicleType.Value("VEHICLE_TYPE_" + vtype)
    return f


@test("45", "ALERTS: PULL UP (and its beeps), no false alarm when landing with the gear down, GEAR UP, LANDED, DECOUPLED, HEALTH, OFF")
def _():
    from handdeck import alerts as AL
    raw = AL.raw
    res = {
        "pull": raw(_alert_frame(radar=60, vsi=-20)).get("pull_up", False),
        "landing ok": not raw(_alert_frame(gear=3, radar=10, vsi=-3)),
        "gear": raw(_alert_frame(radar=10, vsi=-2)).get("gear", False),
        "landed": raw(_alert_frame(landed=True)).get("landed", False),
        "decoupled": raw(_alert_frame(coupled=False)).get("decoupled", False),
        "doors": raw(_alert_frame(doors=True, radar=200)).get("doors", False),
        "no doors landed": "doors" not in raw(_alert_frame(doors=True, landed=True)),
        "health": raw(_alert_frame(seated=False, health=30)).get("health", False),
        "high and level": not raw(_alert_frame()),
    }
    cfg = dict(AL.DEFAULTS)
    a = AL.Alerts(cfg)
    fr = _alert_frame(radar=60, vsi=-20)
    s0 = a.update(fr, 0.0)
    s1 = a.update(fr, 0.3)                          # shows after 0.25 s, and sounds
    top = a.top(0.31)
    s2 = a.update(fr, 1.0)
    s3 = a.update(fr, 1.6)                          # beeps again after 1.2 s
    k, col = a.edge(1.0)
    res["steady + beeps"] = s0 == [] and s1 == ["pull_up"] and s2 == [] and s3 == ["pull_up"]
    res["watch"] = top is not None and top[0] == "PULL UP" and top[1] == AL.RED
    res["edge"] = k > 0 and col == AL.RED
    a.update(_alert_frame(), 2.0)
    a.update(_alert_frame(), 3.1)                   # gone a second after it stopped
    res["over"] = a.top(3.2) is None
    cfg["al_landed"] = "off"
    b = AL.Alerts(cfg)
    b.update(_alert_frame(landed=True), 0.0)
    b.update(_alert_frame(landed=True), 1.0)
    res["off"] = b.top(1.0) is None
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("46", "mission: the contract details (sent once per revision) stay on the panel; untracked clears them")
def _():
    from handdeck import mock_game as MG, telemetry as TL, model
    t = TL.Telemetry.__new__(TL.Telemetry)
    t._contract, t.log = None, (lambda m: None)

    def fr(rev, title=None, tracked=True):
        f = MG.api_pb2.TelemetryStreamResponse()
        f.actor.state.player_name = "x"
        if tracked:
            f.actor.state.tracked_contract.revision = rev
            if title:
                f.actor.state.tracked_contract.details.title = title
                f.actor.state.tracked_contract.details.objectives_total = 2
        return f
    seen = []
    for f in (fr(1, "Ship In Distress"), fr(1), fr(1), fr(2), fr(2, "Ship In Distress (2)"), fr(2), fr(0, tracked=False), fr(3)):
        g = t.keep_contract(f)
        seen.append(model.info_view(g)["mission"][1])
    want = ["Ship In Distress", "Ship In Distress", "Ship In Distress", "Ship In Distress",
            "Ship In Distress (2)", "Ship In Distress (2)", "NO CONTRACT", "NO CONTRACT"]
    return seen == want, " | ".join(seen)


@test("47", "near the ground: ALTITUDE / PULL UP only with the gear up; gear down (or coming down) = LANDING BEEPS, "
            "faster lower, steady at the bottom, quiet hovering / landed / in a rover; MISSILE")
def _():
    from handdeck import alerts as AL
    raw, gap = AL.raw, AL.beep_gap
    deploying = 2
    res = {
        "altitude": raw(_alert_frame(radar=80, vsi=-2)).get("altitude", False),
        "no altitude level": "altitude" not in raw(_alert_frame(radar=80, vsi=0)),
        "pull up, not altitude": (lambda r: r.get("pull_up") and "altitude" not in r)(raw(_alert_frame(radar=60, vsi=-20))),
        "gear down quiet": not raw(_alert_frame(gear=3, radar=60, vsi=-20)),
        "gear coming down quiet": not raw(_alert_frame(gear=deploying, radar=40, vsi=-9)),
        "space quiet": not raw(_alert_frame(radar=0.0, vsi=-20)),
        "rover quiet": not raw(_alert_frame(radar=1.0, vsi=-3, vtype="GROUND")),
        "beeps at 20 m": gap(_alert_frame(gear=3, radar=20, vsi=-2)) is not None,
        "faster lower": (gap(_alert_frame(gear=3, radar=5, vsi=-2)) or 9) < (gap(_alert_frame(gear=3, radar=25, vsi=-2)) or 0),
        "steady at 0.5 m": gap(_alert_frame(gear=3, radar=0.5, vsi=-1)) == 0.0,
        "quiet above 30 m": gap(_alert_frame(gear=3, radar=40, vsi=-2)) is None,
        "quiet hovering": gap(_alert_frame(gear=3, radar=10, vsi=0.0)) is None,
        "quiet gear up": gap(_alert_frame(gear=1, radar=10, vsi=-2)) is None,
        "quiet landed": gap(_alert_frame(gear=3, radar=0.5, vsi=-1, landed=True)) is None,
        "missile": raw(_alert_frame(misl=5)).get("missile", False),
        "no missile": "missile" not in raw(_alert_frame(misl=1)),
    }
    cfg = dict(AL.DEFAULTS)
    cfg["al_beeps"] = True
    a = AL.Alerts(cfg)
    fr = _alert_frame(gear=3, radar=10, vsi=-2)
    g = gap(fr)
    b = [a.beep(fr, t) for t in (0.0, g / 2, g + 0.01)]
    res["beep timing"] = b == ["pip", None, "pip"]
    cfg["al_beeps"] = False
    res["beeps off"] = AL.Alerts(cfg).beep(fr, 0.0) is None
    m = AL.Alerts(dict(AL.DEFAULTS))
    mf = _alert_frame(misl=6)
    s = [m.update(mf, t) for t in (0.0, 0.6, 1.0, 1.9)]
    res["missile sounds + repeats"] = s[1] == ["missile"] and s[3] == ["missile"] and m.top(0.61)[0] == "MISSILE"
    res["missile edge"] = m.edge(1.0)[1] == AL.RED
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("48", "smooth show / hide, and FADE WHEN NOT LOOKING (in front only, never while a hand works on it)")
def _():
    class Stub:
        dash_mode, FADE_S = False, VR.FADE_S

        def __init__(self):
            self.cfg = {"opacity": 1.0}
            self.alpha = None
            self.panel_m = np.hstack([np.eye(3), np.array([[0.0], [1.2], [-0.6]])])
            self.look = np.array([0.0, 0.0, -1.0])

        def hmd_m(self):
            z = -self.look / np.linalg.norm(self.look)
            x = np.cross(np.array([0.0, 1.0, 0.0]), z)
            x /= np.linalg.norm(x)
            y = np.cross(z, x)
            return np.column_stack([x, y, z, np.array([0.0, 1.2, 0.0])])

        def set_alpha(self, a):
            self.alpha = a

    def run(st, t0, t1, want=True, world=True, busy=False, level=0.5):
        t = t0
        shown = None
        while t <= t1 + 1e-9:
            shown = VR.fade(st, want, world, t, busy, level)
            t += 0.02
        return shown

    st = Stub()
    run(st, 0.0, 0.1)
    mid = st.alpha
    run(st, 0.12, 0.6)
    full = st.alpha
    st.look = np.array([1.0, 0.0, 0.0])           # look 90 degrees away
    run(st, 0.62, 3.0)
    dim = st.alpha
    run(st, 3.02, 4.0, busy=True)
    busy = st.alpha
    st.look = np.array([0.0, 0.0, -1.0])
    st2 = Stub()
    st2.look = np.array([1.0, 0.0, 0.0])
    run(st2, 0.0, 2.0, world=False)
    arm = st2.alpha
    gone = run(st, 4.02, 4.6, want=False)
    ok = 0 < mid < 0.9 and full > 0.99 and abs(dim - 0.5) < 0.03 and busy > 0.99 and arm > 0.99 and gone is False \
        and st.alpha == 0.0
    return ok, "fade-in %.2f, full %.2f, looking away %.2f, hand on it %.2f, arm panel %.2f, hidden %s" % (
        mid, full, dim, busy, arm, gone is False)


if __name__ == "__main__":
    bad = 0
    for item, name, ok, note in RESULTS:
        bad += not ok
        print("%s  #%-3s %s  (%s)" % ("PASS" if ok else "FAIL", item, name, note))
    print("\n%d of %d passed" % (len(RESULTS) - bad, len(RESULTS)))
    sys.exit(1 if bad else 0)
