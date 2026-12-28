"""HandDeck test bench: a pretend SteamVR and pretend hands, so the hand and panel logic can be checked in a
second, without a headset. Each test plays one situation (a fist closing on the panel, a pointing finger, a
tracking drop ...) frame by frame at 90 Hz and checks what HandDeck does.

    python tests/test_bench.py          (from the HandDeck folder that holds app/)

What it can't check: how well the real Frame tracks real hands. That stays a short check in VR.
"""
import json
import threading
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

    def _ctl_watch_frame(self, side, now):        # no controllers in these tests
        return None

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


@test(18, "holding still 2 s pins the panel (a twitch doesn't start the count again), DISTANCE/HEIGHT take the new place")
def _():
    mv, vr, cfg = new_mover()
    run(mv, vr, 0.2, lambda t: vr.set_hand("right", hand_at(ON_PANEL), OPEN))
    run(mv, vr, 0.3, lambda t: vr.set_hand("right", hand_at(ON_PANEL), FIST))
    LOG.clear()
    t_start = CLOCK.t
    run(mv, vr, 1.0, lambda t: vr.set_hand("right", hand_at(ON_PANEL), FIST))
    # a 0.1 s twitch of 6 cm (a shaky hand or a tracking jump), then still again
    run(mv, vr, 0.1, lambda t: vr.set_hand("right", hand_at(ON_PANEL + np.array([0.06, 0.0, 0.0])), FIST))
    run(mv, vr, 1.5, lambda t: vr.set_hand("right", hand_at(ON_PANEL), FIST))
    held = [l for l in LOG if "held still" in l]
    took = CLOCK.t - t_start
    return mv.on is None and held and cfg.get("forward_m") == 0.45 and cfg.get("down_m") == 0.3, \
        "pinned after holding still (with a twitch) within %.1f s; forward 0.45 m, down 0.30 m saved" % took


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


@test("45", "ALERTS: PULL UP (and its beeps), no false alarm when landing with the gear down, LANDED, DECOUPLED, HEALTH, OFF")
def _():
    from handdeck import alerts as AL
    raw = AL.raw
    res = {
        "pull": raw(_alert_frame(radar=60, vsi=-20)).get("pull_up", False),
        "landing ok": not raw(_alert_frame(gear=3, radar=10, vsi=-3)),
        "no GEAR UP any more": "gear" not in raw(_alert_frame(radar=10, vsi=-2)),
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
    k, col, _side = a.edge(1.0)
    res["steady + beeps"] = s0 == [] and s1 == ["pull_up"] and s2 == [] and s3 == ["pull_up"]
    res["watch"] = top is not None and top[0] == "PULL UP" and top[1] == AL.RED
    res["edge"] = k > 0 and col == AL.RED
    a.update(_alert_frame(), 2.0)
    a.update(_alert_frame(), 2.9)
    still = a.top(2.95) is not None                 # PULL UP stays 1.5 s after it stopped (so it doesn't flick)
    a.update(_alert_frame(), 3.7)
    res["over after 1.5 s"] = still and a.top(3.75) is None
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

def _bp_world():
    """A pretend Star Citizen folder: an old log in logbackups and the current Game.log."""
    base = tempfile.mkdtemp()
    live = os.path.join(base, "StarCitizen", "LIVE")
    os.makedirs(os.path.join(live, "logbackups"))
    home = os.path.join(base, "home")
    os.makedirs(home)
    line = '<%s> [Notice] <SHUDEvent_OnNotification> Added notification "Received Blueprint: %s: " [43] to queue.\n'
    with open(os.path.join(live, "logbackups", "Game Build(1) 24 Dec.log"), "w") as f:
        f.write("<2026-12-24T10:00:00.000Z> Log started\n" + "x" * 100 + "\n")
        f.write(line % ("2026-12-24T10:05:00.000Z", "Arbor MH1 Mining Laser"))
        f.write('<2026-12-24T10:05:01.000Z>    "Received Blueprint: Arbor MH1 Mining Laser: " [43]\n')   # the echo line
    with open(os.path.join(live, "Game.log"), "w") as f:
        f.write("<2026-12-25T05:00:00.000Z> Log started\n")
        f.write("<2026-12-25T05:01:00.000Z> [Notice] <CLocalMissionPhaseMarker::CreateMarker> contract [Battaglia_BoardShip_VeryEasy], "
                "contractDefinitionId[48c283cc-ab8f-45a8-ba52-20913315b90c], objectiveId []\n")
        f.write(line % ("2026-12-25T05:45:50.918Z", "R97 Shotgun"))
    contracts = {"v": "test", "names": ["Lawson Mining Laser", "Marlin", "RN-7s", "S00 Hofstede"],
                 "c": {"48c283cc-ab8f-45a8-ba52-20913315b90c": ["Battaglia_BoardShip_VeryEasy", [0, 1, 2, 3]]}}
    json.dump(contracts, open(os.path.join(home, "contracts_cache.json"), "w"))
    return live, home, line


def _bp_wait(b, state="ready", secs=10):
    t0 = time.time()
    while time.time() - t0 < secs and b.state != state:
        time.sleep(0.05)
    return b.state == state


@test("49", "BLUEPRINTS: old logs read once (then only new ones), Game.log followed live, NEW, mission lookup, "
            "own list file, a new Game.log, RESET LIST")
def _():
    import json as _json
    from handdeck import bpstore
    bpstore.CONTRACTS_URL = "http://127.0.0.1:9/none.json"          # offline: the saved table is used
    live, home, line = _bp_world()
    logs = []
    b = bpstore.Blueprints(home, lambda: [live], logs.append, "test")
    b.start()
    ok_ready = _bp_wait(b)
    res = {"ready": ok_ready, "branch LIVE": b.branch == "LIVE",
           "old + current, no echo duplicates": sorted(e["n"] for e in b.owned.values()) == ["Arbor MH1 Mining Laser", "R97 Shotgun"],
           "nothing NEW at start": b.recent(5)[0][2] is False and not b.take_events(),
           "contract from Game.log": b.log_contract == "48c283cc-ab8f-45a8-ba52-20913315b90c"}
    m = b.mission(b.log_contract)
    res["mission: 4, none owned"] = m is not None and len(m) == 4 and not any(o for _n, o in m)
    with open(os.path.join(live, "Game.log"), "a") as f:
        f.write(line % ("2026-12-25T22:10:00.000Z", "Marlin"))
    time.sleep(1.6)
    ev = b.take_events()
    m = b.mission("48c283cc-ab8f-45a8-ba52-20913315b90c")
    res["live: Marlin NEW"] = ev == ["Marlin"] and b.recent(1)[0][:1] == ("Marlin",) and b.recent(1)[0][2] is True
    res["mission: Marlin owned, listed last"] = m[-1] == ("Marlin", True)
    res["unknown contract: None"] = b.mission("00000000-0000-0000-0000-000000000000") is None
    d = _json.load(open(os.path.join(home, "blueprints_LIVE.json")))
    res["list file"] = d.get("handdeck_blueprints") == 1 and len(d["owned"]) == 3 and len(d["scanned"]) == 1
    # the game starts again: a shorter Game.log; the old one is now in logbackups
    with open(os.path.join(live, "Game.log"), "w") as f:
        f.write(line % ("2026-12-25T06:00:00.000Z", "RN-7s"))
    time.sleep(1.6)
    res["new Game.log followed"] = b.take_events() == ["RN-7s"]
    b.close()
    # next start: old logs already read (nothing to read), the list is loaded
    b2 = bpstore.Blueprints(home, lambda: [live], logs.append, "test")
    b2.start()
    _bp_wait(b2)
    res["second start: no old logs to read"] = b2.progress == (0, 0) and len(b2.owned) == 4
    b2.reset()
    _bp_wait(b2, "ready")
    empty = len(b2.owned) == 0
    with open(os.path.join(live, "Game.log"), "a") as f:
        f.write(line % ("2099-01-01T10:00:00.000Z", "S00 Hofstede"))
    time.sleep(1.6)
    res["RESET LIST: empty, then only new ones count"] = empty and sorted(b2.owned) == ["s00 hofstede"]
    b2.close()
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("50", "BLUEPRINTS on the panel: the MISSION panel's BP view, its tap opens the list, BACK, RESET LIST held, "
            "NEW BLUEPRINT band, PLEASE STAND BY while reading")
def _():
    from handdeck import panel, model, bpstore, mock_game as MG
    bpstore.CONTRACTS_URL = "http://127.0.0.1:9/none.json"
    live, home, _line = _bp_world()
    b = bpstore.Blueprints(home, lambda: [live], LOG.append, "test")
    panel.BP = b
    b.state, b.progress = "scanning", (412, 1060)
    model.set_style("handdeck")
    panel.relayout("INFO")
    f = MG.api_pb2.TelemetryStreamResponse()
    f.actor.state.player_name = "x"
    f.actor.state.tracked_contract.revision = 1
    dt = f.actor.state.tracked_contract.details
    dt.title, dt.giver_name, dt.contract_id = "Ship In Distress", "Battaglia", "48c283cc-ab8f-45a8-ba52-20913315b90c"
    tele = types.SimpleNamespace(frame=f, allowed=set(), status="streaming")
    deck = M.Deck({"locked": False, "hold_s": 0.5, "click": False}, tele)
    deck.ui["page"] = "INFO"
    mi = [i for i, k in enumerate(model.PAGES["INFO"]) if k and k.get("panel") == "mission"][0]
    stand = panel.render(deck.ui, f, set(), "streaming")
    deck.ui["page"] = "BPLIST"
    stand_list = panel.render(deck.ui, f, set(), "streaming")
    deck.ui["page"] = "INFO"
    b.start()
    _bp_wait(b)
    views = []
    for _ in range(3):
        deck.press(("btn", mi), False)
        views.append(deck.ui["page"] if deck.ui["page"] == "BPLIST" else deck.ui["views"].get(("INFO", mi)))
    img_list = panel.render(deck.ui, f, set(), "streaming")
    held = deck.press(("btn", 14), False)
    hold_s = deck.hold_for(("btn", 14))
    deck.press(("btn", 12), False)
    back = deck.ui["page"]
    L = panel.LAYOUT
    L.bpnew_name, L.bpnew_until = "Marlin", time.time() + 20
    sl, ok = L.bpnew_box()
    hit = L.hit((sl[0] + sl[2]) / 2, (sl[1] + sl[3]) / 2)
    img_band = panel.render(deck.ui, f, set(), "streaming")
    deck.press(hit, False)
    opened = deck.ui["page"]
    L.bpnew_until = 0.0
    b.close()
    panel.BP = None
    for name, im in (("bp-stand-by", stand), ("bp-stand-by-list", stand_list), ("bp-list", img_list), ("bp-band", img_band)):
        im.save(os.path.join(tempfile.gettempdir(), "hd-test-%s.png" % name))
    ok_ = views == ["OBJ", "BP", "BPLIST"] and held == "hold" and hold_s == 2.0 and back == "INFO" and hit == ("bpnew", "list") \
        and opened == "BPLIST" and deck.ui["views"].get(("INFO", mi)) == "MSN"
    return ok_, "taps %s, reset %s (%.0f s), back %s, band %s -> %s" % (views, held, hold_s, back, hit, opened)


@test("51", "voices: radio sound; one sound at a time (PULL UP cuts in, a click never over a voice); PULL UP and "
            "ALTITUDE said again while they last; GEAR GOING DOWN / UP only on a change")
def _():
    from handdeck import alerts as AL, voices
    t = np.arange(0, 1.0, 1 / 16000.0)
    a = (0.4 * np.sin(2 * np.pi * 220 * t) * (t > 0.2) * (t < 0.8)).astype(np.float32)
    out = voices.radio(a, 16000)
    trimmed = 0.55 < len(out) / 22050.0 < 0.75 and int(np.max(np.abs(out))) > 20000
    played = []
    M._play = played.append
    snd = M.Sounds()
    snd.files.update({"v_altitude": "alt.wav", "v_pullup": "pu.wav", "pip": "pip.wav"})
    snd.dur.update({"v_altitude": 1.0, "v_pullup": 0.9, "pip": 0.05})
    a1 = snd.play("v_altitude", M.PRIO["altitude"])
    a2 = snd.play("pip", M.PRIO["beep"])                 # less important: waits
    a3 = snd.play("v_pullup", M.PRIO["pull_up"])         # more important: cuts in
    M.SOUNDS.busy_until = time.time() + 1
    M.play("click.wav", True)                            # never over a voice
    M.SOUNDS.busy_until = 0
    prio = a1 and not a2 and a3 and played == ["alt.wav", "pu.wav"]
    cfg = dict(AL.DEFAULTS)
    al = AL.Alerts(cfg)
    al.repeat["pull_up"] = 1.0
    fr = _alert_frame(radar=80, vsi=-2)                  # ALTITUDE
    s0 = [al.update(fr, x) for x in (0.0, 0.6, 2.0, 3.7)]
    rep_alt = s0[1] == ["altitude"] and s0[2] == [] and s0[3] == ["altitude"]
    fr2 = _alert_frame(radar=60, vsi=-20)                # PULL UP (ALTITUDE quiet meanwhile)
    s1 = [al.update(fr2, x) for x in (10.0, 10.3, 11.0, 11.4)]
    rep_pu = s1[1] == ["pull_up"] and s1[2] == [] and s1[3] == ["pull_up"]
    names = (AL.sound_for("pull_up", {"v_pullup"}), AL.sound_for("pull_up", set()))
    co = AL.Alerts(dict(AL.DEFAULTS))
    seq = [co.callout(_alert_frame(gear=g)) for g in (3, 3, 4, 1, 1, 2, 3)]   # 3 deployed, 4 retracting, 1 retracted, 2 deploying
    callouts = seq == [None, None, "gear_up", None, None, "gear_down", None]
    ok = trimmed and prio and rep_alt and rep_pu and names == ("v_pullup", "red") and callouts
    return ok, "radio %s, priority %s, ALTITUDE again %s, PULL UP again %s, voice/tone %s, callouts %s" % (
        trimmed, prio, rep_alt, rep_pu, names, seq)


@test("52", "header: current version under the status; UPDATE badge while a new one is out, a tap opens SET > UPDATES")
def _():
    from handdeck import panel, model
    model.set_style("handdeck")
    panel.relayout("PILOT")
    tele = types.SimpleNamespace(frame=None, allowed=set(), status="streaming")
    deck = M.Deck({"locked": False, "hold_s": 0.5}, tele)
    deck.ui.update(version="0.9.11", update_to=None)
    panel.render(deck.ui, None, set(), "demo")
    none_box = panel.LAYOUT.update_box
    deck.ui["update_to"] = "0.9.12"
    img = panel.render(deck.ui, None, set(), "demo")
    ub = panel.LAYOUT.update_box
    hit = panel.LAYOUT.hit((ub[0] + ub[2]) / 2, (ub[1] + ub[3]) / 2) if ub else None
    hit_l = panel.LAYOUT.hit_laser((ub[0] + ub[2]) / 2, (ub[1] + ub[3]) / 2) if ub else None
    deck.press(hit, False)
    n = [i for i, it in enumerate(settings.SET_LIST) if it and it[0] == "update"][0]
    img.save(os.path.join(tempfile.gettempdir(), "hd-test-header.png"))
    ok = none_box is None and ub is not None and hit == ("update", None) and hit_l == ("update", None) \
        and deck.ui["page"] == "SET" and deck.ui["set_page"] == n // panel.SET_ROWS
    return ok, "badge %s, hit %s, laser %s, SET page %d" % (ub, hit, hit_l, deck.ui["set_page"] + 1)


@test("53", "PRESS TEST: three presses set when a press counts (never under 6 mm, 8 mm before your usual deepest "
            "point); SKIP; the zip copy installs with the setup's pages")
def _():
    from handdeck import panel, updater
    panel.relayout("PILOT")
    key, skip = panel.press_boxes()
    # the press-depth rule, as main.press_test uses it
    rule = lambda deep: min(0.025, max(0.006, deep + 0.008))      # noqa: E731
    r = [round(rule(d) * 1000) for d in (-0.030, 0.0, 0.010, 0.040)]
    u = updater.Updater.__new__(updater.Updater)
    u.home, u.on, u.state, u.version = tempfile.mkdtemp(), True, "available", "0.9.11"
    u.info = {"version": "0.9.12", "url": "https://example.org/s.exe", "sha256": "ab"}
    zip_txt = (u.can_install(), u.installed(), u.text())
    open(os.path.join(u.home, "unins000.exe"), "w").close()
    inst_txt = u.text()
    ok = r == [6, 8, 18, 25] and key[2] - key[0] > 100 and skip[0] > key[2] and zip_txt == (True, False, "INSTALL 0.9.12 (SETUP)") \
        and inst_txt == "INSTALL 0.9.12"
    return ok, "press at %s mm for deepest -30/0/10/40 mm; zip copy %s; installed %s" % (r, zip_txt, inst_txt)


@test("54", "page arrows: the bar shows a group of tabs (PILOT, on foot, BLUEPRINTS first), < > change only the bar, "
            "the game's page switch moves the bar, BLUEPRINTS tab opens the list, every Stream Deck, own order")
def _():
    from handdeck import panel, model, streamdeck
    res = {}
    model.set_style("handdeck")
    model.CUSTOM_GROUPS = {}
    L = panel.relayout("PILOT")
    res["handdeck groups"] = L.groups == [["PILOT", "FOOT", model.BP_TAB, "SHIP", "WORK"], ["SOCIAL", "INFO", "MY"]]
    tele = types.SimpleNamespace(frame=None, allowed=set(), status="streaming")
    deck = M.Deck({"locked": False, "hold_s": 0.5, "click": False}, tele)
    deck.ui["page"] = "PILOT"
    nb = panel.LAYOUT.tabs["PAGE>"]
    hit = panel.LAYOUT.hit((nb[0] + nb[2]) / 2, (nb[1] + nb[3]) / 2)
    deck.press(hit, False)
    res["> shows group 2, page stays"] = panel.LAYOUT.view == 1 and deck.ui["page"] == "PILOT" and "INFO" in panel.LAYOUT.tabs \
        and "PILOT" not in panel.LAYOUT.tabs
    deck.press(("tab", "PAGE>"), False)
    res["round"] = panel.LAYOUT.view == 0
    deck.press(("tab", "PAGE<"), False)
    deck.press(("tab", "INFO"), False)
    res["tap a tab"] = deck.ui["page"] == "INFO"
    deck.press(("tab", "PAGE>"), False)                     # back on group 1
    deck.ctx = None
    tele.frame = _alert_frame(seated=False)                 # on foot: the game says FOOT
    deck.follow_context()
    res["game switch moves the bar"] = deck.ui["page"] == "FOOT" and panel.LAYOUT.view == 0
    panel.LAYOUT.page_tabs(1)
    tele.frame = _alert_frame()                             # sat down as pilot
    deck.follow_context()
    res["... back to PILOT's group"] = deck.ui["page"] == "PILOT" and panel.LAYOUT.view == 0
    deck.press(("tab", model.BP_TAB), False)
    res["BLUEPRINTS tab"] = deck.ui["page"] == "BPLIST" and deck.ui.get("bp_back") == "PILOT"
    img = panel.render(deck.ui, None, set(), "demo")
    img.save(os.path.join(tempfile.gettempdir(), "hd-test-tabs.png"))
    for m in ("plus-xl", "plus", "mini", "xl", "mk2", "neo", "galleon", "mobile"):
        model.set_deck(streamdeck.load_standard(m))
        model.set_style("streamdeck")
        L = panel.relayout("Flight")
        first = [model.tab_label(t) for t in L.groups[0][:3]]
        if first != ["PILOT", "SELF", "BLUEPRINTS"] or sum(len(g) for g in L.groups) != len(model.PAGE_ORDER):
            res["stream deck " + m] = False
        panel.render({"page": "Flight", "values": {}, "views": {}}, None, set(), "demo")
    model.set_style("handdeck")
    model.CUSTOM_GROUPS = {"handdeck": model.parse_order("blueprints, PILOT | foot, ship, work, social | info")}
    L = panel.relayout("PILOT")
    res["own order (config.ini)"] = L.groups == [[model.BP_TAB, "PILOT"], ["FOOT", "SHIP", "WORK", "SOCIAL"], ["INFO"]]
    model.CUSTOM_GROUPS = {}
    panel.relayout("PILOT")
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("55", "ground warnings: flying level towards rising ground warns (radar altitude falling), a cliff edge doesn't, "
            "a flight line in the log below 150 m, PULL UP / ALTITUDE don't flick")
def _():
    from handdeck import alerts as AL
    res = {}
    logs = []
    a = AL.Alerts(dict(AL.DEFAULTS), logs.append)
    seen = []
    t = 0.0
    for i in range(25):                          # level (vsi 0), the ground rising 15 m/s: 80 m -> 44 m
        seen += a.update(_alert_frame(radar=80 - 15 * t, vsi=0.0), t)
        t += 0.1
    res["level towards a hill: PULL UP"] = "pull_up" in a.active and "pull_up" in seen
    res["closure about 15 m/s"] = a.closure is not None and 13 < a.closure < 17
    res["flight log"] = any(l.startswith("flight: ") and "ground coming up +15" in l for l in logs)
    b = AL.Alerts(dict(AL.DEFAULTS))
    t = 0.0
    for i in range(10):                          # level over flat ground, then over a 40 m building edge, flat again
        r = 90.0 if i < 5 else 50.0
        b.update(_alert_frame(radar=r, vsi=0.0), t)
        t += 0.1
    res["cliff edge: quiet"] = not b.active
    c = AL.Alerts(dict(AL.DEFAULTS))
    changes, last = 0, None
    t = 0.0
    for i in range(40):                          # sinking right on the line between ALTITUDE and PULL UP
        vsi = -20.0 if i % 4 < 2 else -6.0
        c.update(_alert_frame(radar=90, vsi=vsi), t)
        top = c.top(t)
        if top and top[0] != last:
            changes += 1
            last = top[0]
        t += 0.25
    res["no flicking (%d changes)" % changes] = changes <= 2
    d = AL.Alerts(dict(AL.DEFAULTS))
    for i in range(8):                           # landing: gear down, the ground rising: no warning
        d.update(_alert_frame(gear=3, radar=40 - 4 * i * 0.1, vsi=-2.0), i * 0.1)
    res["gear down: quiet"] = "pull_up" not in d.active and "altitude" not in d.active
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("56", "new alerts: a shield side dropping glows on that side and says SHIELDS FRONT ..., on foot a health drop "
            "flashes all round (no voice), EJECT, OXYGEN, BINGO FUEL, OVERHEAT, QUANTUM READY, COUPLED")
def _():
    from handdeck import alerts as AL
    from handdeck import mock_game as MG
    T = MG.T
    res = {}
    cfg = dict(AL.DEFAULTS, al_hits="sound")
    a = AL.Alerts(cfg)

    def shields(front, rear=1.0, left=1.0, right=1.0):
        f = _alert_frame()
        f.vehicle.state.shields.level = 1.0
        f.vehicle.state.shields.faces.extend([front, rear, left, right])
        return f
    a.update(shields(1.0, 1.0, 1.0, 1.0), 0.0)
    s1 = a.update(shields(1.0, 0.85, 1.0, 1.0), 0.3)       # the rear shield drops 15 %: hit from behind
    k, col, side = a.edge(0.35)
    res["rear hit"] = s1 == ["hit"] and a.hit_side == "rear" and side == "rear" and k > 0 and \
        a.sound_name("hit", {"v_shield_rear"}) == "v_shield_rear" and a.top(0.35)[0] == "SHLD REAR"
    a.update(shields(1.0, 0.85, 1.0, 1.0), 1.0)
    s2 = a.update(shields(0.80, 0.85, 1.0, 1.0), 2.0)      # now the front
    res["front hit, said again"] = a.hit_side == "front" and s2 == ["hit"]
    b = AL.Alerts(dict(AL.DEFAULTS, al_hits="sound"))
    b.update(_alert_frame(seated=False, health=100.0), 0.0)
    s3 = b.update(_alert_frame(seated=False, health=90.0), 0.2)
    k2, _c, side2 = b.edge(0.25)
    res["on foot: flash all round, no voice"] = "hit" in b.active and side2 is None and k2 > 0 and s3 == []
    c = AL.Alerts(dict(AL.DEFAULTS))
    c.update(_alert_frame(hull=0.1), 0.0)
    s4 = c.update(_alert_frame(hull=0.1), 0.4)
    res["EJECT (sound by default)"] = s4 == ["eject"] and c.top(0.4)[0] == "EJECT" and "hull" not in c.active
    on = dict(AL.DEFAULTS, al_oxygen="sound", al_fuel="sound", al_overheat="sound", al_qt="sound", al_decoupled="sound")
    f = _alert_frame()
    f.actor.vitals.oxygen.current, f.actor.vitals.oxygen.max = 10.0, 100.0
    f.vehicle.state.flight.instruments.hydrogen_fuel = 0.1
    f.vehicle.state.annunciators.cool = T.AnnunciatorState.Value("ANNUNCIATOR_STATE_MAJOR_ON") if hasattr(T, "AnnunciatorState") else 5
    r = AL.raw(f)
    res["oxygen, fuel, overheat"] = r.get("oxygen") and r.get("fuel") and r.get("overheat")
    q = AL.Alerts(on)
    f1 = _alert_frame()
    f1.vehicle.state.quantum_travel.state = 5
    names = {v.name: v.number for v in f1.vehicle.state.quantum_travel.DESCRIPTOR.fields_by_name["state"].enum_type.values}
    f1.vehicle.state.quantum_travel.state = [n for k_, n in names.items() if k_.endswith("COOLDOWN")][0]
    q.update(f1, 0.0)
    f2 = _alert_frame()
    f2.vehicle.state.quantum_travel.state = [n for k_, n in names.items() if k_.endswith("IDLE")][0]
    s5 = q.update(f2, 0.1)
    res["QUANTUM READY after cooldown"] = "qt_ready" in s5
    d = AL.Alerts(on)
    d.update(_alert_frame(coupled=False), 0.0)
    d.update(_alert_frame(coupled=False), 0.6)
    s6 = d.update(_alert_frame(coupled=True), 1.0) + d.update(_alert_frame(coupled=True), 2.2)
    res["COUPLED when back"] = "coupled" in s6 and AL.sound_for("coupled", {"v_coupled"}) == "v_coupled"
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("57", "sounds together (mixer), your own voices (folder, readme, wav of any kind), blueprint names without "
            "the game's item code")
def _():
    from handdeck import mixer, voices, bpstore
    import wave as _w
    res = {}
    a = np.full(1000, 0.6, np.float32)
    b = np.full(500, 0.6, np.float32)
    vs = [[a, 0, 1.0], [b, 0, 1.0]]
    out = mixer.mix(vs, 800)
    res["two at once, limited"] = out.dtype == np.int16 and int(out.max()) <= 32767 and int(out[0]) > int(0.6 * 32767) \
        and len(vs) == 1 and vs[0][1] == 800
    home = tempfile.mkdtemp()
    d = os.path.join(home, "voices", "Sam")
    os.makedirs(d)
    sr = 44100
    tt = np.arange(int(0.5 * sr)) / sr
    st = (np.stack([np.sin(2 * np.pi * 300 * tt)] * 2, axis=1) * 0.5 * 32767).astype("<i2")
    with _w.open(os.path.join(d, "v_pullup.wav"), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(st.tobytes())
    res["packs"] = voices.packs(home) == ["Sam"] and "v_shield_left.wav" in voices.readme_text()
    got = {}
    done = threading.Event()
    voices.make(os.path.join(home, "input"), lambda m: None, lambda h: (got.update(h), done.set()), pack="Sam", home=home,
                radio_fx=False)
    done.wait(10)
    p = got.get("v_pullup", "")
    res["own voice used"] = "voices_own_plain" in p and 0.4 < voices.duration(p) < 0.7
    loaded = mixer.load_wav(os.path.join(d, "v_pullup.wav"))
    res["44.1 kHz stereo read"] = abs(len(loaded) - int(0.5 * mixer.RATE)) < 5
    snd = M.Sounds()
    class FakeMix:
        ok, samples, played = True, {}, []
        def add(self, k, p): self.samples[k] = 1
        def play(self, k, prio, gain=1.0): self.played.append(k); return True
    snd.mixer = FakeMix()
    snd.add({"red": os.path.join(d, "v_pullup.wav"), "v_altitude": os.path.join(d, "v_pullup.wav")})
    snd.play("v_altitude", 80)
    snd.play("red", 10)
    res["together: both play"] = snd.mixer.played == ["v_altitude", "red"] and not snd.busy()
    snd.together = False
    res["one at a time: busy"] = (snd.play("v_altitude", 80) and snd.busy()) or not snd.files
    res["names"] = bpstore.clean("SHLD -IND -3-B -Barbican") == "Barbican" and bpstore.clean("R97 Shotgun") == "R97 Shotgun"
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("58", "CONTROLLER GHOST: size from SteamVR's model file, shows while a controller moves, fades when it lies "
            "still, OFF / TIP ONLY / FULL (tip only while SteamVR draws the controllers); controller calibration; "
            "SteamVR laser stays on without tracked hands")
def _():
    from handdeck import ctlghost as G
    import openvr as _ov
    res = {}
    # a pretend controller model: a 12 cm body along +z, thicker at the front (near the origin)
    pts = []
    for z in np.linspace(0.02, 0.14, 60):
        r = 0.026 - 0.008 * (z - 0.02) / 0.12
        for a in np.linspace(0, 2 * math.pi, 24, endpoint=False):
            pts.append((r * math.cos(a), r * math.sin(a), z))
    d = tempfile.mkdtemp()
    path = os.path.join(d, "ctl.obj")
    with open(path, "w") as f:
        f.write("".join("v %f %f %f\n" % p for p in pts))
    shp = G.shape_from_obj(path)
    ln = float(np.linalg.norm(shp["back"] - shp["front"]))
    res["shape (%.1f cm, %.1f / %.1f cm)" % (ln * 100, shp["r_front"] * 200, shp["r_back"] * 200)] = \
        0.10 < ln < 0.13 and shp["front"][2] < shp["back"][2] and shp["r_front"] > shp["r_back"]

    class Ov:
        def __init__(self):
            self.n, self.shown, self.alpha = 0, set(), {}
        def createOverlay(self, k, n):
            self.n += 1
            return self.n
        def setOverlayRaw(self, *a): pass
        def setOverlaySortOrder(self, *a): pass
        def setOverlayTextureBounds(self, *a): pass
        def setOverlayWidthInMeters(self, *a): pass
        def setOverlayAlpha(self, o, a): self.alpha[o] = a
        def setOverlayTransformTrackedDeviceRelative(self, *a): pass
        def showOverlay(self, o): self.shown.add(o)
        def hideOverlay(self, o): self.shown.discard(o)
        def destroyOverlay(self, o): pass
    pose = types.SimpleNamespace(vVelocity=types.SimpleNamespace(v=[0.0, 0.0, 0.0]),
                                 vAngularVelocity=types.SimpleNamespace(v=[0.0, 0.0, 0.0]))
    poses = {4: pose}
    hm = np.zeros((3, 4))
    hm[:, :3], hm[:, 3] = np.eye(3), (0, 1.6, 0)
    dm = np.zeros((3, 4))
    dm[:, :3], dm[:, 3] = np.eye(3), (0.1, 1.2, -0.3)
    fake = types.SimpleNamespace(ov=Ov(), sys=None, poses=poses, hmd_m=lambda: hm, pose_ok=lambda i: True,
                                 device_m=lambda i: dm, ctl_index=lambda side: 4 if side == "right" else None,
                                 ctl_tip_offset=lambda side: np.array([0.0, -0.03, -0.12]),
                                 _tex=lambda a: a.astype(np.uint8).tobytes())
    g = G.Ghosts(fake)
    g.shapes[""] = shp
    g.shape = lambda dev: shp
    import handdeck.vr as _vrm
    _vrm.np_to_m34 = getattr(_vrm, "np_to_m34")
    pose.vVelocity.v = [0.3, 0.0, 0.0]                 # picked up and moving
    t = 100.0
    for i in range(10):
        g.update(True, t)
        t += 0.05
    shown_moving = len(fake.ov.shown)
    res["moving: shown (%d pieces)" % shown_moving] = shown_moving >= 5 and g.state["right"]["alpha"] > 0.9
    pose.vVelocity.v = [0.0, 0.0, 0.0]                 # put down
    g.update(True, t + 1.0)
    still_there = len(fake.ov.shown) > 0
    for i in range(30):
        g.update(True, t + 1.6 + i * 0.05)
    res["still 1.5 s: fades, then hidden"] = still_there and len(fake.ov.shown) == 0
    pose.vVelocity.v = [0.3, 0.0, 0.0]
    g.update(True, t + 5.0)
    g.update(False, t + 5.1)
    res["off: hidden"] = len(fake.ov.shown) == 0
    g2 = G.Ghosts(fake)
    g2.shape = lambda dev: shp
    for i in range(10):
        g2.update("tip", t + 10 + i * 0.05)
    res["TIP ONLY: line and dot only"] = len(fake.ov.shown) == 2
    fake.sys = types.SimpleNamespace(isSteamVRDrawingControllers=lambda: True)
    g3 = G.Ghosts(fake)
    g3.shape = lambda dev: shp
    for i in range(10):
        g3.update("full", t + 20 + i * 0.05)
    res["FULL while SteamVR draws them: tip only"] = len(fake.ov.shown) == 4 and g3.steamvr_draws is True
    res["config values"] = [G.mode_of(x) for x in ("1", "0", "full", "tip", "off", "junk")] == ["off", "off", "full", "tip", "off", "off"]
    # controller calibration (no bare hand): where the controller's tip touches
    ns = types.SimpleNamespace(calib={}, calib_pose={}, calib_ctl={}, calib_path=os.path.join(d, "fc.json"),
                               log=lambda m: None, cfg={"fallback_tip_offset": [0.0, -0.03, -0.12]})
    caps = [{"tip": None, "pose": None, "ctl": np.array([0.0, -0.02, -0.08]) + np.array(e)}
            for e in ((0.002, 0, 0), (-0.002, 0, 0), (0, 0.002, 0))]
    ok = VR.calib_set(ns, "right", caps)
    off = VR.ctl_tip_offset(ns, "right")
    off_l = VR.ctl_tip_offset(ns, "left")
    saved = json.load(open(ns.calib_path))
    res["controller calibrated"] = ok and abs(off[2] + 0.08) < 0.003 and abs(off_l[0] - (-off[0])) < 1e-9 and "right_ctl" in saved
    # SteamVR's laser: hand devices that aren't tracked (hand tracking off) don't count as bare hands
    tracked = {"ok": False}
    hv = types.SimpleNamespace(_hand_devices=lambda now: {"left": 1, "right": 2}, pose_ok=lambda i: tracked["ok"])
    a = VR.bare_hands_tracked(hv, 10.0)
    tracked["ok"] = True
    b = VR.bare_hands_tracked(hv, 11.0)
    tracked["ok"] = False
    c = VR.bare_hands_tracked(hv, 13.0)
    dd = VR.bare_hands_tracked(hv, 15.0)
    res["laser: no tracked hands = laser on"] = (not a) and b and c and not dd
    _ov  # noqa: B018
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("59", "no hand tracking: VIRTUAL BELT at the waist (turns with you only past 40 deg), watch on the controller in "
            "your hand, alerts in the panel header; SteamVR laser only while a controller is used; update check 15 min")
def _():
    from handdeck import panel, updater
    res = {}
    head = np.array([0.0, 1.7, 0.0])
    state = {"fwd": np.array([0.0, 0.0, -1.0])}

    class Ov:
        def setOverlayTransformAbsolute(self, *a): pass
        def showOverlay(self, *a): pass
    def head_frame():
        f = state["fwd"]
        up = np.array([0.0, 1.0, 0.0])
        return head, f, np.cross(f, up), up
    b = types.SimpleNamespace(_head_frame=head_frame, ov=Ov(), panel=1, shown=True, BELT_DOWN_M=VR.BELT_DOWN_M,
                              BELT_FORWARD_M=VR.BELT_FORWARD_M, BELT_TURN_DEG=VR.BELT_TURN_DEG)
    VR.follow_belt(b, 100.0)
    for i in range(20):
        VR.follow_belt(b, 100.05 + i * 0.05)
    pos = b.panel_m[:, 3]
    n = b.panel_m[:, 2]
    res["at the waist (%.2f m down, %.2f m ahead)" % (head[1] - pos[1], -pos[2])] = \
        abs(head[1] - pos[1] - 0.58) < 0.02 and abs(-pos[2] - 0.35) < 0.02 and float(n @ (head - pos)) > 0
    a = math.radians(25)                        # a look to the side: the belt stays
    state["fwd"] = np.array([math.sin(a), 0.0, -math.cos(a)])
    for i in range(20):
        VR.follow_belt(b, 101.1 + i * 0.05)
    res["a look aside: stays"] = abs(b._belt["yaw"]) < 1e-6
    a = math.radians(90)                        # you turned round: it comes with you
    state["fwd"] = np.array([math.sin(a), 0.0, -math.cos(a)])
    for i in range(60):
        VR.follow_belt(b, 102.2 + i * 0.05)
    res["turned 90 deg: follows (now %.0f deg)" % math.degrees(b._belt["yaw"])] = 55 < math.degrees(b._belt["yaw"]) < 95
    # the watch on a controller you hold
    dm = np.zeros((3, 4))
    dm[:, :3], dm[:, 3] = np.eye(3), (0.2, 1.1, -0.3)
    cv = types.SimpleNamespace(ctl_in_hand=lambda side, now: 4, device_m=lambda i: dm, cfg={},
                               ctl_shape=lambda i: {"front": np.array([0.0, 0.0, 0.02]), "back": np.array([0.0, 0.0, 0.14])})
    wf = VR._ctl_watch_frame(cv, "right", 0.0)
    res["watch behind the grip"] = wf is not None and abs(wf[0][2] - (-0.3 + 0.19)) < 1e-6 and wf[1][2] < -0.99
    cv.ctl_in_hand = lambda side, now: None
    res["controller on the desk: no watch"] = VR._ctl_watch_frame(cv, "right", 0.0) is None
    # what the arm panel can follow
    tv = types.SimpleNamespace(_hand_devices=lambda now: {"right": 2}, pose_ok=lambda i: False,
                               bare_hands_tracked=lambda now: False, ctl_in_hand=lambda side, now=None: None)
    a1 = VR.arm_trackable(tv, "right", 0.0)
    tv.ctl_in_hand = lambda side, now=None: 4
    res["arm: nothing -> belt, controller -> arm"] = (not a1) and VR.arm_trackable(tv, "right", 0.0)
    # alerts in the header
    panel.relayout("PILOT")
    img = panel.render({"page": "PILOT", "values": {}, "views": {}, "version": "0.9.15",
                        "hdr_alert": ("PULL UP", (255, 70, 60), True)}, None, set(), "demo")
    img.save(os.path.join(tempfile.gettempdir(), "hd-test-header-alert.png"))
    hdr = np.array(img.convert("RGB").crop((panel.PAD, panel.PAD + 30, panel.PAD + 200, panel.PAD + 60)))
    red = (hdr[..., 0] > 180) & (hdr[..., 1] < 120) & (hdr[..., 2] < 120)
    res["header alert drawn (%d red pixels)" % int(red.sum())] = int(red.sum()) > 80
    res["update check every 15 min"] = updater.EVERY_S == 900
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)



@test("60", "Quest through Virtual Desktop: hands work as bare hands, controllers as controllers (from the finger "
            "data); UmeFrame's unconnected hands are skipped; SteamVR laser timing")
def _():
    import openvr
    res = {}

    class Sys:
        dev = {1: ("fht_hand", "fht", 1, False), 2: ("fht_hand", "fht", 2, False),
               3: ("knuckles", "oculus", 1, True), 4: ("knuckles", "oculus", 2, True)}
        def getTrackedDeviceClass(self, i):
            return openvr.TrackedDeviceClass_Controller if i in self.dev else openvr.TrackedDeviceClass_Invalid
        def isTrackedDeviceConnected(self, i):
            return self.dev[i][3]
        def getStringTrackedDeviceProperty(self, i, prop):
            if prop == openvr.Prop_ControllerType_String:
                return self.dev[i][0]
            if prop == openvr.Prop_TrackingSystemName_String:
                return self.dev[i][1]
            return ""
        def getInt32TrackedDeviceProperty(self, i, prop):
            return self.dev[i][2]

    class Q:
        pass
    for name in ("HAND_TYPES", "QUEST_SYSTEMS", "QUEST_FLAT", "QUEST_TO_CTL_S", "QUEST_SPREAD", "QUEST_TO_HAND_S",
                 "_scan_hand_devices", "_hand_devices", "quest_hand", "_quest_seen", "_quest_switch"):
        setattr(Q, name, VR.__dict__[name])
    q = Q()
    q.sys, q.cfg, q.log = Sys(), {"quest_hands": "auto"}, LOG.append
    q._hands_static, q._quest_ctl, q._qm = {}, {}, {}
    res["UmeFrame's unconnected hands skipped"] = q._hand_devices(0.0) == {}
    res["Quest devices found"] = q._quest_ctl == {"left": 3, "right": 4}

    def feed(curls, t0, secs, side="left"):
        t = t0
        while t < t0 + secs:
            c = curls(t) if callable(curls) else curls
            q._quest_seen(side, c, t)
            t += 1 / 90.0
        return t
    # numbers from the Quest test (Virtual Desktop 1.34, Emulate Index controllers)
    hand_vals = [[0.26, 0.32, 0.03, 0.05, 0.11], [0.17, 0.04, 0.02, 0.04, 0.04], [0.30, 0.66, 0.08, 0.05, 0.07],
                 [0.22, 0.15, 0.02, 0.04, 0.08], [0.37, 0.66, 0.27, 0.21, 0.11], [0.26, 0.60, 0.10, 0.05, 0.02]]
    wobble = lambda t: hand_vals[int(t * 9) % len(hand_vals)]       # noqa: E731
    t = feed([0.02, 0.0, 0.0, 0.0, 0.0], 1.0, 1.0)                  # the controllers in your hand, nothing pressed
    res["controllers at rest: controller"] = q._qm["left"]["mode"] == "ctl" and q._hand_devices(t) == {}
    t = feed(wobble, t, 0.6)
    res["controllers down, bare hand: hand (device 3)"] = q._qm["left"]["mode"] == "hand" and q._hand_devices(t) == {"left": 3}
    t = feed([0.27, 0.27, 0.0, 0.0, 0.0], t, 0.6)                   # an open hand: three fingers at 0
    res["open hand stays a hand"] = q._qm["left"]["mode"] == "hand"
    t = feed([0.62, 0.09, 1.0, 1.0, 1.0], t, 2.0)                   # pointing (three fingers in, clamped at 1)
    res["pointing stays a hand"] = q._qm["left"]["mode"] == "hand"
    t = feed([0.05, 0.0, 0.0, 0.0, 0.0], t, 0.5)
    res["picked up: not yet after 0.5 s"] = q._qm["left"]["mode"] == "hand"
    t = feed([0.05, 0.0, 0.0, 0.0, 0.0], t, 0.4)
    res["picked up: controller after 0.8 s"] = q._qm["left"]["mode"] == "ctl" and q._hand_devices(t) == {}
    t = feed([0.05, 0.7, 0.0, 0.0, 0.0], t, 2.0)                    # pulling the trigger
    t = feed([0.05, 0.0, 0.6, 0.6, 0.6], t, 2.0)                    # the grip
    res["trigger and grip pressed: still a controller"] = q._qm["left"]["mode"] == "ctl"
    t = feed([0.62, 0.09, 1.0, 1.0, 1.0], t, 0.6)                   # controllers down, pointing straight away
    res["pointing: back to a hand"] = q._qm["left"]["mode"] == "hand"
    res["no finger data for 1 s: not a hand"] = not q.quest_hand("left", t + 1.2)
    q.cfg["quest_hands"] = "hands"
    hands_mode = q.quest_hand("right", t) and q._hand_devices(t) == {"left": 3, "right": 4}
    q.cfg["quest_hands"] = "controllers"
    res["QUEST HANDS = HANDS / CONTROLLERS"] = hands_mode and q._hand_devices(t) == {}
    res["SteamVR laser: on 3 s after the panel, off after 1 s more"] = M.LASER_SEEN_S == 3.0 and M.LASER_OFF_S == 1.0
    res["QUEST HANDS in SET"] = settings.BY_KEY["quest_hands"][5] == ("auto", "hands", "controllers")
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("61", "Import Stream Deck profile (tray icon): a .streamDeckProfile read straight from the zip, the same as "
            "the Stream Deck app's folder; deck.json too; other files refused")
def _():
    import zipfile
    from handdeck import streamdeck as S
    res = {}
    d = tempfile.mkdtemp()
    prof = "1A2B3C4D-0000-4000-8000-00000000000A.sdProfile"
    top = {"Name": "My test deck", "Device": {"Model": "20GBD9901"}, "Pages": {"Pages": ["aaaa1111-0000-4000-8000-000000000001"]},
           "Version": "3.0"}
    page = {"Name": "Flight", "Controllers": [{"Type": "Keypad", "Actions": {
        "0,0": {"UUID": "com.cloudimperiumgames.stardeck.trigger", "Settings": {"action_name": "v_toggle_landing_system"},
                "States": [{"Title": "GEAR"}]},
        "1,0": {"UUID": "com.elgato.streamdeck.system.hotkey", "Settings": {}, "States": [{"Title": "N"}]}}}]}
    os.makedirs(os.path.join(d, prof, "Profiles", "AAAA1111-0000-4000-8000-000000000001"))
    with open(os.path.join(d, prof, "manifest.json"), "w") as f:
        json.dump(top, f)
    with open(os.path.join(d, prof, "Profiles", "AAAA1111-0000-4000-8000-000000000001", "manifest.json"), "w") as f:
        json.dump(page, f)
    zp = os.path.join(d, "My test deck.streamDeckProfile")
    with zipfile.ZipFile(zp, "w") as z:
        for root, _dirs, files in os.walk(os.path.join(d, prof)):
            for fn in files:
                full = os.path.join(root, fn)
                z.write(full, os.path.relpath(full, d))
    a = S.from_profile_file(zp)
    b = S.clean(S.from_profile_dir(os.path.join(d, prof)))
    res["read from the zip"] = bool(a) and a["deck"] == "plus" and a["cols"] == 4 and len(a["pages"]) == 1
    res["same as the folder"] = json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    res["1 key works, 1 greyed out (hotkey)"] = S.key_counts(a) == (1, 1)
    jp = os.path.join(d, "deck.json")
    with open(jp, "w") as f:
        json.dump(a, f)
    res["deck.json too"] = json.dumps(S.from_profile_file(jp), sort_keys=True) == json.dumps(a, sort_keys=True)
    other = os.path.join(d, "other.zip")
    with zipfile.ZipFile(other, "w") as z:
        z.writestr("readme.txt", "not a profile")
    res["a zip without a profile: refused"] = S.from_profile_file(other) is None
    junk = os.path.join(d, "junk.streamDeckProfile")
    with open(junk, "wb") as f:
        f.write(b"not a zip")
    try:
        S.from_profile_file(junk)
        res["a broken file: an error HandDeck catches"] = False
    except zipfile.BadZipFile:
        res["a broken file: an error HandDeck catches"] = True
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


if __name__ == "__main__":
    bad = 0
    for item, name, ok, note in RESULTS:
        bad += not ok
        print("%s  #%-3s %s  (%s)" % ("PASS" if ok else "FAIL", item, name, note))
    print("\n%d of %d passed" % (len(RESULTS) - bad, len(RESULTS)))
    sys.exit(1 if bad else 0)
