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
    px_m = VR.px_m
    _main_wh = VR._main_wh
    main_x0, main_w = 0, None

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
        t0 = time.time()
        try:
            ok, note = fn()
        except Exception as e:                      # a crash is a failure too
            ok, note = False, "crashed: %r" % e
        RESULTS.append((item, name, ok, note))
        # as it goes (a test that hangs on the build machine shows which one it is)
        print("  #%s %s (%.1f s)" % (item, "ok" if ok else "FAILED", time.time() - t0), flush=True)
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


@test(12, "FINGER DOT is off unless turned on; OFF / AT THE PANEL / ALWAYS (0.9.17's 1 = at the panel)")
def _():
    s = open(os.path.join(os.path.dirname(M.__file__), "main.py"), encoding="utf-8").read()
    i = s.find("\nfinger_dot = ")
    line = s[i + 1:s.find("\n", i + 1)].strip()
    modes = [M.finger_dot_mode(x) for x in ("0", "1", "off", "panel", "always", "junk")]
    ok = line == "finger_dot = off" and modes == ["off", "panel", "off", "panel", "always", "off"] and \
        settings.BY_KEY["finger_dot"][5] == ("off", "panel", "always")
    i = s.find("\ntip_reach_cm = ")
    rng_ok = settings.BY_KEY["tip_reach_m"][5][:2] == (-0.03, 0.08) and settings.show("tip_reach_m", -0.015) == "-1.5 cm" \
        and settings.show("tip_reach_m", 0.03) == "+3.0 cm" and settings.show("tip_reach_m", 0.0) == "0.0 cm" \
        and "-3 to 8" in s[i - 200:i]
    return ok and rng_ok, "%s; %s; FINGER REACH -3..+8 cm %s" % (line, modes, "ok" if rng_ok else "WRONG")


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


@test("42", "tab row: RECENTER wide with its name, then SET (gear) and PHONE at the end, 5 page tabs still fit; laser grabs on the header")
def _():
    from handdeck import panel
    L = panel.relayout()
    rec, st, ph = L.tabs["RECENTER"], L.tabs["SET"], L.tabs["PHONE"]
    names = list(L.tabs)
    pages = [n for n in names if n not in ("RECENTER", "SET", "PHONE", "PAGE<", "PAGE>")]
    tw = L.tabs[pages[0]][2] - L.tabs[pages[0]][0]
    order = names[-3:] == ["RECENTER", "SET", "PHONE"]
    wide = rec[2] - rec[0] > 1.3 * tw and st[2] - st[0] < tw + 10 and ph[2] - ph[0] < tw + 10
    fits = ph[2] <= L.W - panel.PAD + 1 and st[2] < ph[0] and rec[2] < st[0]
    five = len(pages) >= 5
    hx = L.logo_box[2] + 40                                  # the header beside the logo (the logo is a key: MEMORY)
    head = L.hit_laser(hx, panel.PAD + 20) == ("move", None) and L.hit(hx, panel.PAD + 20) is None
    tap = L.hit((ph[0] + ph[2]) / 2, (ph[1] + ph[3]) / 2) == ("tab", "PHONE")
    img = panel.render({"page": "SET", "set_page": 0, "values": {"anchor": "world"}}, None, set(), "demo")
    return order and wide and fits and five and head and tap and img is not None, \
        "RECENTER %d px, SET %d px, PHONE %d px, %d page tabs of %d px, header grab %s" % (
            rec[2] - rec[0], st[2] - st[0], ph[2] - ph[0], len(pages), tw, head)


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
            "own list file, a new Game.log, EMPTY LIST")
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
    res["mission: Marlin owned, listed last"] = m[-1] == ("Marlin", "log")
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
    res["EMPTY LIST: empty, then only new ones count"] = empty and sorted(b2.owned) == ["s00 hofstede"]
    b2.close()
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("50", "BLUEPRINTS on the panel: the MISSION panel's BP view, its tap opens the list, < BACK a page back (not out "
            "of the list), EMPTY LIST held 3 s, NEW BLUEPRINT band opens RECENTLY RECEIVED, PLEASE STAND BY while reading")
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
    back = (deck.ui["page"], deck.ui["bp_page"])
    L = panel.LAYOUT
    L.bpnew_name, L.bpnew_until = "Marlin", time.time() + 20
    sl, ok = L.bpnew_box()
    hit = L.hit((sl[0] + sl[2]) / 2, (sl[1] + sl[3]) / 2)
    img_band = panel.render(deck.ui, f, set(), "streaming")
    deck.ui["page"] = "INFO"
    deck.press(hit, False)
    plan = deck._bp_plan()
    opened = (deck.ui["page"], plan[deck.ui["bp_page"]][1])
    L.bpnew_until = 0.0
    b.close()
    panel.BP = None
    for name, im in (("bp-stand-by", stand), ("bp-stand-by-list", stand_list), ("bp-list", img_list), ("bp-band", img_band)):
        im.save(os.path.join(tempfile.gettempdir(), "hd-test-%s.png" % name))
    ok_ = views == ["OBJ", "BP", "BPLIST"] and held == "hold" and hold_s == 3.0 and back == ("BPLIST", 0) \
        and hit == ("bpnew", "list") and opened == ("BPLIST", "recent") and deck.ui["views"].get(("INFO", mi)) == "MSN"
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
    res["BLUEPRINTS tab"] = deck.ui["page"] == "BPLIST" and deck.ui.get("bp_page") == 0
    img = panel.render(deck.ui, None, set(), "demo")
    img.save(os.path.join(tempfile.gettempdir(), "hd-test-tabs.png"))
    for m in ("plus-xl", "plus", "mini", "xl", "mk2", "neo", "galleon", "mobile"):
        model.set_deck(streamdeck.load_standard(m))
        model.set_style("streamdeck")
        L = panel.relayout("Flight")
        first = [model.tab_label(t) for t in L.groups[0][:3]]
        if first != ["PILOT", "SELF", "BLUEPRINTS"] or sum(len(g) for g in L.groups) != len(model.tab_order()):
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
    done.wait(60)                       # Windows' speech voice makes the other lines: 5-7 s on the build machine, once over 10
    p = got.get("v_pullup", "")
    res["own voice used"] = "voices_own_plain" in p and 0.4 < voices.duration(p) < 0.7
    loaded = mixer.load_wav(os.path.join(d, "v_pullup.wav"))
    res["44.1 kHz stereo read"] = abs(len(loaded) - int(0.5 * mixer.RATE)) < 5
    snd = M.Sounds()
    class FakeMix:
        ok, samples, played, device, volume = True, {}, [], "", 1.0
        def add(self, k, p): self.samples[k] = 1
        def play(self, k, prio, gain=1.0, one=False): self.played.append(k); return True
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
                                 _tex=lambda a: a.astype(np.uint8).tobytes(), set_tex=lambda o, name, a: None)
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
                              BELT_FORWARD_M=VR.BELT_FORWARD_M, BELT_TURN_DEG=VR.BELT_TURN_DEG, _ov_m=lambda m: m)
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



@test("60", "Quest through Virtual Desktop: a controller only when its fingers are drawn from the buttons (one grip "
            "value, the index at 0 or on the trigger) and it moves; a hand the Quest lost (frozen) stays a hand; "
            "an open hand, a lost hand and the HOTAS stay hands; moving fingers or a lost track end a controller; "
            "no finger data = controller; the panel says which; SteamVR laser off at touch distance")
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
    for name, val in VR.__dict__.items():
        if name.startswith("QUEST_") or name in ("HAND_TYPES", "_scan_hand_devices", "_hand_devices", "quest_hand",
                                                  "quest_sides", "_q", "_quest_tick", "_quest_seen", "_quest_switch",
                                                  "bare_hand_sure", "quest_free_hands"):
            setattr(Q, name, val)
    q = Q()
    q.sys, q.cfg, q.log = Sys(), {"quest_hands": "auto"}, LOG.append
    q._hands_static, q._quest_ctl, q._qm, q.quest_events = {}, {}, {}, []
    q.tracked, q.still, q._laser_input = {3: True, 4: True}, {3: False, 4: False}, False
    q.pose_ok = lambda idx: q.tracked.get(idx, False)
    q._resting = lambda idx, now, rest_s=4.0: q.still.get(idx, False)
    res["UmeFrame's unconnected hands skipped"] = q._hand_devices(0.0) == {"left": 3, "right": 4}
    res["Quest devices found; not sorted out yet = hands"] = q._quest_ctl == {"left": 3, "right": 4}
    res["not sorted out yet: no calibration offered (0.9.17 offered it at the desk)"] = not q.bare_hand_sure()
    res["... and no SteamVR laser (both free)"] = q.quest_free_hands()
    rng = np.random.default_rng(7)
    ctl_tips = np.array([[0.02, -0.03, -0.12], [0.01, -0.05, -0.11], [0.0, -0.06, -0.10], [-0.01, -0.07, -0.09]])
    thumb_ctl = 0.135                                     # thumb tip to index tip on a controller (seen 12-14 cm)

    def feed(curls, t0, secs, side="left", tips=None, jitter=0.0, ti=thumb_ctl, move=0.001, ok=True):
        t = t0
        while t < t0 + secs:
            c = curls(t) if callable(curls) else curls
            tp = (ctl_tips if tips is None else tips) + (rng.normal(0, jitter, (4, 3)) if jitter else 0.0)
            pos = np.array([0.2 + move * np.sin(7 * t), 1.0, -0.3])
            q._quest_seen(side, c, t, ti=ti, tips4=tp, pos=pos, ok=ok)
            t += 1 / 90.0
        return t

    def mode(side="left"):
        return q._qm[side]["mode"]
    # numbers from the Quest test (Virtual Desktop 1.34, Emulate Index controllers)
    hand_vals = [[0.26, 0.32, 0.03, 0.05, 0.11], [0.17, 0.04, 0.02, 0.04, 0.04], [0.30, 0.66, 0.08, 0.05, 0.07],
                 [0.22, 0.15, 0.02, 0.04, 0.08], [0.37, 0.66, 0.27, 0.21, 0.11], [0.26, 0.60, 0.10, 0.05, 0.02]]
    wobble = lambda t: hand_vals[int(t * 9) % len(hand_vals)]       # noqa: E731
    t = feed([0.02, 0.0, 0.0, 0.0, 0.0], 1.0, 1.0)                  # the controllers in your hand, nothing pressed
    res["controller in the hand: controller after 0.8 s"] = mode() == "ctl" and "left" not in q._hand_devices(t)
    res["a controller in use: not free hands (SteamVR laser allowed)"] = not q.quest_free_hands()
    res["the panel says QUEST: CONTROLLER"] = q.quest_events == ["QUEST: CONTROLLER"]
    t = feed([0.05, 0.7, 0.0, 0.0, 0.0], t, 1.0)                    # pulling the trigger
    t = feed([0.05, 0.0, 0.6, 0.6, 0.6], t, 1.0)                    # the grip
    t = feed([0.05, 0.0, 0.0, 0.0, 0.0], t, 1.0)
    res["trigger and grip pressed: still a controller"] = mode() == "ctl"
    t = feed(wobble, t, 0.6, jitter=0.002, ti=0.08)                 # controllers down, bare hand
    res["controllers down, bare hand: hand"] = mode() == "hand" and q._hand_devices(t).get("left") == 3
    res["a sure hand: calibration may be offered"] = q.bare_hand_sure()
    res["the panel says QUEST: HANDS"] = q.quest_events[-1:] == ["QUEST: HANDS"]
    t = feed([0.10, 0.0, 0.0, 0.0, 0.0], t, 3.0, jitter=0.0008)     # an open flat hand, thumb out (fingers at 0)
    res["open flat hand (fingers at 0, trembling) stays a hand"] = mode() == "hand"
    t = feed([0.10, 0.0, 0.0, 0.0, 0.0], t, 3.0, move=0.0)          # tracking lost: fingers and pose frozen
    res["a lost, frozen hand doesn't become a controller"] = mode() == "hand"
    t = feed([0.8, 0.9, 0.95, 0.9, 0.85], t, 3.0, jitter=0.001, ti=0.05)    # gripping the HOTAS
    res["hands on the HOTAS stay hands"] = mode() == "hand"
    t = feed([0.05, 0.0, 0.0, 0.0, 0.0], t, 0.5)
    res["picked up: not yet after 0.5 s"] = mode() == "hand"
    t = feed([0.05, 0.0, 0.0, 0.0, 0.0], t, 0.4)
    res["picked up: controller after 0.8 s"] = mode() == "ctl"
    t = feed([0.10, 0.0, 0.0, 0.0, 0.0], t, 0.6, jitter=0.0015)     # the drawn fingertips move with the controller
    res["fingers at 0, the drawn fingertips moving: still a controller (0.9.18: a hand)"] = mode() == "ctl"
    t = feed([0.12, 0.06, 0.25, 0.30, 0.36], t, 0.6, jitter=0.0015)  # a finger bends on its own
    res["a finger bends on its own: back to a hand"] = mode() == "hand"
    t = feed([0.05, 0.0, 0.0, 0.0, 0.0], t, 1.0)
    t = feed([0.62, 0.09, 1.0, 1.0, 1.0], t, 0.6, jitter=0.001, ti=0.04)    # controllers down, pointing at once
    res["pointing: back to a hand"] = mode() == "hand"
    # 0.9.18 Quest test (black box): the Quest loses the hand; Virtual Desktop straightens the fingers and holds the
    # hand where it was (it moved 3 mm on the way). 0.9.18 took that for a controller and switched the laser on
    t = feed(wobble, t, 0.6, jitter=0.002, ti=0.08)
    k0 = t
    while t < k0 + 3.0:
        pos = np.array([0.2, 1.0, -0.3 + 0.003 * min(1.0, (t - k0) / 0.1)])
        q._quest_seen("left", [0.111, 0.0, 0.0, 0.0, 0.0], t, ti=0.13, tips4=ctl_tips + 0.05, pos=pos, ok=True)
        t += 1 / 90.0
    res["the Quest loses the hand (fingers straightened, frozen where it was): still a hand"] = mode() == "hand"
    # a controller picked up: Virtual Desktop draws the fingers from its buttons (index on the trigger 0.2, thumb on
    # the stick 0.766); it moves fast, and SteamVR's drawn fingertips jitter a few mm with it
    t = feed([0.766, 0.2, 0.0, 0.0, 0.0], t, 1.0, jitter=0.002, move=0.05)
    res["a controller in the hand (index 0.2 on the trigger, moving fast): controller"] = mode() == "ctl"
    t = feed([0.017, 0.0, 0.0, 0.0, 0.0], t, 1.0, tips=ctl_tips + np.array([0.05, -0.06, -0.08]), jitter=0.002,
             move=0.05)
    res["... the index finger off the trigger, the drawn fingertip jumps 8 cm: still a controller (0.9.18: a hand)"] = \
        mode() == "ctl"
    t = feed([0.766, 0.0, 1.0, 1.0, 1.0], t, 1.0, jitter=0.001, move=0.03)
    res["... grip held, thumb on the stick: still a controller (0.9.18: pointing, a hand)"] = mode() == "ctl"
    t = feed([0.766, 0.6, 0.0, 0.0, 0.0], t, 0.5, move=0.03)
    res["... the trigger pulled: still a controller"] = mode() == "ctl"
    # the Quest menu (or a controller the Quest lost): Virtual Desktop holds the pose; frozen 0.5 s = sorted out again
    q.device_m = lambda idx: np.array([[1.0, 0, 0, 0.2], [0, 1.0, 0, 1.0], [0, 0, 1.0, -0.3]])
    for k in range(60):
        q._quest_tick(t + k / 90.0)
    del q.device_m
    t += 60 / 90.0
    res["a controller frozen where it was for 0.5 s: sorted out again (as a hand)"] = mode() == "unknown"
    t = feed([0.766, 0.2, 0.0, 0.0, 0.0], t, 1.0, jitter=0.002, move=0.05)
    t = feed([0.05, 0.0, 0.0, 0.0, 0.0], t, 1.0)
    q.tracked[3] = False
    for k in range(60):                                             # the controller's tracking lost for 0.66 s
        q._quest_tick(t + k / 90.0)
    q.tracked[3] = True
    t += 0.7
    res["tracking lost 0.5 s: sorted out again (as a hand)"] = mode() == "unknown" and q._hand_devices(t).get("left") == 3
    q.still[3] = True
    res["not sorted out and lying still: neither"] = "left" not in q._hand_devices(t)
    q.still[3] = False
    for k in range(200):                                            # moving, no finger data, SteamVR laser off
        q._quest_tick(t + k / 90.0)
    t += 200 / 90.0
    res["no finger data (no Emulate Index): controller"] = mode() == "ctl"
    q._qm.clear()
    q._laser_input = True
    for k in range(200):                                            # SteamVR's laser keeps the data back: no verdict
        q._quest_tick(t + k / 90.0)
    t += 200 / 90.0
    res["no data while SteamVR's laser is on: not a controller"] = q._qm["left"]["mode"] == "unknown"
    q.cfg["quest_hands"] = "hands"
    hands_mode = q.quest_hand("right", t) and q._hand_devices(t) == {"left": 3, "right": 4} and q.quest_sides() == {}
    q.cfg["quest_hands"] = "controllers"
    res["QUEST HANDS = HANDS / CONTROLLERS"] = hands_mode and q._hand_devices(t) == {}
    q.cfg["quest_hands"] = "auto"

    class P:                                       # the panel: 40 cm wide, 1 m ahead, facing you
        panel_m = np.array([[1.0, 0, 0, 0.0], [0, 1.0, 0, 1.2], [0, 0, 1.0, -1.0]])
        tex_w, tex_h, dash_mode, cfg = 800, 600, False, {"width_m": 0.4, "anchor": "world"}
        main_x0, main_w = 0, None
    for name in ("near_panel", "panel_depth", "width_m", "side_bounds_m", "px_m", "_main_wh"):
        setattr(P, name, VR.__dict__[name])
    p = P()
    at = lambda z: {"left": np.array([0.05, 1.2, -1.0 + z])}        # noqa: E731
    near12 = M.quest_at_panel(p, at(0.12), True, False)
    res["Quest hand 12 cm from the panel: at the panel (SteamVR laser off)"] = near12 is not None and \
        near12[0] == "left" and abs(near12[1] - 0.12) < 1e-6
    res["... 20 cm: not yet"] = M.quest_at_panel(p, at(0.20), True, False) is None
    res["... once near, stays near till 25 cm"] = M.quest_at_panel(p, at(0.20), True, True) is not None and \
        M.quest_at_panel(p, at(0.30), True, True) is None
    res["... a finger pushed 8 cm through the panel is still at it"] = M.quest_at_panel(p, at(-0.08), True, False) is not None
    res["panel not shown: no"] = M.quest_at_panel(p, at(0.05), False, False) is None
    res["no Quest: no"] = M.quest_at_panel(p, {}, True, False) is None
    res["SteamVR laser: on 3 s after the panel, off after 1 s more"] = M.LASER_SEEN_S == 3.0 and M.LASER_OFF_S == 1.0
    res["QUEST HANDS in SET"] = settings.BY_KEY["quest_hands"][5] == ("auto", "hands", "controllers")
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("66", "SteamVR laser with a Quest (0.9.17 test): no blinking at the panel, even if the point jumped with the "
            "laser; at the panel at least 1.5 s; off at once when both are hands again; a controller lying still "
            "while its laser is on the panel keeps it")
def _():
    res = {}
    rng = np.random.default_rng(3)

    def zone(depth, wider):
        if depth is None:
            return None
        return ("left", depth) if -(0.20 if wider else 0.10) <= depth <= (0.25 if wider else 0.15) else None

    # a controller in use (right); the left hand comes to the panel and stays at the edge of the touch zone. Even
    # with a point that jumps 6 cm when the laser goes on or off (what blinked in 0.9.17), it can't blink now
    g = M.LaserGate(LOG.append)
    on, switches = None, 0
    for k in range(900):                                    # 10 s at 90 frames a second
        t = k / 90.0
        base = 0.15 + 0.012 * np.sin(t * 9) + rng.normal(0, 0.004)
        d = base + (0.06 if on else 0.0)
        new = g.update(t, True, False, zone(d, False), zone(d, True))
        switches += on is not None and new != on
        on = new
    res["hand at the edge of the touch zone: %d switch(es) in 10 s (0.9.17: 6 a second)" % switches] = switches <= 3
    # at the panel for a moment only: the laser stays off 1.5 s, then comes back (the controller is still in use)
    g = M.LaserGate(LOG.append)
    seq = {}
    for k in range(300):
        t = k / 90.0
        d = 0.10 if t < 0.2 else 0.60
        seq[round(t, 2)] = g.update(t, True, False, zone(d, False), zone(d, True))
    res["a touch: SteamVR laser off at least 1.5 s"] = not seq[0.1] and not seq[1.0] and not seq[1.4]
    res["... and back on after (the controller is in use)"] = seq[2.5]
    # the controller put down (0.9.17, 12:50): its laser hovered the panel and kept itself on 10 s
    g = M.LaserGate(LOG.append)
    off_at = None
    on = False
    for k in range(720):                                    # 8 s
        t = k / 90.0
        if on and t < 7.0:
            g.saw_laser(t)                                  # SteamVR's laser lies on the panel while it is on
        on = g.update(t, t < 5.0, t >= 5.0, None, None)
        if t >= 5.0 and not on and off_at is None:
            off_at = t
    res["controller down, both Quest devices hands: laser off within 1 s (off at %.1f s)" % (off_at or -1)] = \
        off_at is not None and off_at <= 6.05
    # a Quest controller lying still while you read: its laser on the panel keeps it on (as before)
    g = M.LaserGate(LOG.append)
    on = False
    for k in range(450):
        t = k / 90.0
        if on:
            g.saw_laser(t)
        on = g.update(t, t < 1.0, False, None, None)
    res["controller still, laser on the panel: stays on"] = on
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


@test("62", "CALIBRATE FINGER: CANCEL key with a countdown (60 s), only CANCEL / SKIP react to a click while "
            "calibrating, the keys under it don't")
def _():
    from handdeck import panel
    res = {}
    panel.relayout("PILOT")
    now = time.time()
    c = {"step": 0, "side": "right", "t0": now - 15, "prog": 0.0}
    cb = panel.calib_cancel_box()
    mid = ((cb[0] + cb[2]) / 2, (cb[1] + cb[3]) / 2)
    res["CANCEL hit"] = panel.calib_hit(c, *mid) == "cancel"
    dots = panel.calib_points()
    res["the dots and the keys under it: nothing"] = all(panel.calib_hit(c, u, v) is None for u, v in dots) and \
        panel.calib_hit(c, 1404, 119) is None
    res["CANCEL clear of the dots"] = all(not (cb[0] - 40 <= u <= cb[2] + 40 and cb[1] - 40 <= v <= cb[3] + 40)
                                          for u, v in dots)
    res["60 s, counts down"] = panel.CALIB_TIMEOUT_S == 60 and panel.calib_left(c, now) == 45 and \
        panel.calib_left(c, now + 50) == 0
    press = dict(c, stage="press", dips=[])
    _key, sk = panel.press_boxes()
    res["press test: SKIP"] = panel.calib_hit(press, (sk[0] + sk[2]) / 2, (sk[1] + sk[3]) / 2) == "skip" and \
        panel.calib_hit(press, *mid) is None
    ui = {"page": "PILOT", "hover": None, "pressed": None, "hold": None, "toast": "", "toast_until": 0, "calib": c,
          "values": {}}
    img = panel.render(ui, None, set(), "demo")
    img.save(os.path.join(tempfile.gettempdir(), "hd-test-calib.png"))
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("63", "alert light (edge glow): its picture goes to SteamVR as a file (raw pixels were refused), one per side; "
            "SHOW HANDS in SET")
def _():
    res = {}

    class Ov:
        def __init__(self):
            self.calls = []
        def createOverlay(self, key, name):
            return 77
        def setOverlayWidthInMeters(self, o, w): pass
        def setOverlaySortOrder(self, o, n): pass
        def setOverlayFromFile(self, o, path):
            self.calls.append(("file", path))
        def setOverlayRaw(self, *a):
            self.calls.append(("raw",))
            raise RuntimeError("raw refused")
        def setOverlayTransformAbsolute(self, *a): pass
        def setOverlayColor(self, *a): pass
        def setOverlayAlpha(self, *a): pass
        def showOverlay(self, o):
            self.calls.append(("show",))
        def hideOverlay(self, o):
            self.calls.append(("hide",))

    class E:
        pass
    for name in ("edge_glow", "_edge_set_picture", "edge_picture"):
        setattr(E, name, VR.__dict__[name])
    e = E()
    e.ov, e.cfg, e.log = Ov(), {"actions_dir": tempfile.mkdtemp()}, LOG.append
    e.hmd_m = lambda: np.hstack([np.eye(3), np.array([[0.0], [1.6], [0.0]])])
    e.edge_glow(0.8, (255, 40, 40), None)
    files = [c[1] for c in e.ov.calls if c[0] == "file"]
    res["picture from a file, shown"] = len(files) == 1 and os.path.exists(files[0]) and ("show",) in e.ov.calls
    res["no raw pixels"] = ("raw",) not in e.ov.calls
    from PIL import Image
    im = np.asarray(Image.open(files[0]))
    res["glow at the edge, clear in the middle"] = im.shape == (288, 512, 4) and im[0, 256, 3] > 150 and im[144, 256, 3] == 0
    e.edge_glow(0.8, (255, 40, 40), "left")
    files = [c[1] for c in e.ov.calls if c[0] == "file"]
    res["one side: its own picture"] = len(files) == 2 and files[1].endswith("edge_left.png")
    e.edge_glow(0.0)
    res["hidden at 0"] = e.ov.calls[-1] == ("hide",)
    res["no error logged"] = not [x for x in LOG if "edge glow" in x]
    res["SHOW HANDS in SET"] = settings.BY_KEY["show_hands"][3] == "SHOW HANDS"
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("64", "CUSTOMIZE HANDDECK: the editor window's server (this PC only, with its key), Save to HandDeck writes "
            "deck.json / layout.json and the panel switches, profiles, your own key pictures drawn on the panel")
def _():
    import base64
    import io
    import json as _json
    import urllib.request
    from PIL import Image
    from handdeck import customize, icons, model, panel, streamdeck
    res = {}
    home = tempfile.mkdtemp()
    cur = {"kind": "deck", "name": "StarDeck Plus", "data": streamdeck.load_standard("plus"), "source": "file"}
    cz = customize.Customize(home, LOG.append, M.VERSION, lambda: cur)
    res["server starts"] = cz.start() and cz.port

    def call(path, body=None, token=cz.token, host=None):
        h = {"Content-Type": "application/json"}
        if token:
            h["X-HandDeck-Token"] = token
        if host:
            h["Host"] = host
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (cz.port, path),
                                   data=None if body is None else _json.dumps(body).encode(), headers=h)
        try:
            with urllib.request.urlopen(r, timeout=5) as f:
                raw = f.read()
                return f.status, (_json.loads(raw) if path.startswith("/api") else raw)
        except urllib.error.HTTPError as e:
            return e.code, {}
    st, page = call("/")
    res["the editor page, in its window mode"] = st == 200 and b"Customize HandDeck" in page and b"X-HandDeck-Token" in page
    res["no key or another host: refused"] = call("/api/state", token=None)[0] == 403 and \
        call("/api/state", host="example.com:%d" % cz.port)[0] == 403 and call("/api/save", {"kind": "deck"}, token="x")[0] == 403
    st, s = call("/api/state")
    res["state: what HandDeck uses now"] = st == 200 and s["current"]["name"] == "StarDeck Plus" and s["profiles"] == []
    st, s = call("/api/save", {"kind": "deck", "name": "My XL", "data": streamdeck.load_standard("xl")})
    res["save a deck: profile + deck.json, the panel switches"] = st == 200 and s["file"] == "my-xl" and \
        cz.take_apply() == ("deck", "My XL") and streamdeck.clean(_json.load(open(os.path.join(home, "deck.json"))))["cols"] == 8
    bio = io.BytesIO()
    Image.new("RGBA", (300, 200), (230, 120, 30, 255)).save(bio, "PNG")
    st, s = call("/api/icon", {"name": "My Logo.png", "png": "data:image/png;base64," + base64.b64encode(bio.getvalue()).decode()})
    res["your picture: 144 px at most"] = st == 200 and s["icon"] == "my:my-logo" and \
        Image.open(os.path.join(home, "icons", "my-logo.png")).size == (144, 96)
    res["not a picture: refused"] = call("/api/icon", {"name": "x.png", "png": base64.b64encode(b"nope").decode()})[0] == 400
    lay = {"pages": {"PILOT": [{"kind": "trigger", "action": "v_flightready", "label": "READY", "icon": "my:my-logo"}]}}
    st, s = call("/api/save", {"kind": "layout", "name": "Logo page", "data": lay})
    res["save HandDeck pages: layout.json"] = st == 200 and cz.take_apply() == ("layout", "Logo page") and \
        _json.load(open(os.path.join(home, "layout.json")))["pages"]["PILOT"][0]["icon"] == "my:my-logo"
    res["a path as a profile: refused"] = call("/api/use", {"file": "../config"})[0] == 400 and \
        call("/api/delete", {"file": "..\\\\x"})[0] == 400
    st, s = call("/api/profile", {"file": "my-xl"})
    res["open a profile"] = st == 200 and s["kind"] == "deck" and len(s["data"]["pages"]) > 5
    st, s = call("/api/delete", {"file": "my-xl"})
    res["delete a profile"] = st == 200 and [p["file"] for p in s["profiles"]] == ["logo-page"]
    # HandDeck reads the layout again (Save to HandDeck while it runs) and draws your picture on the key
    model.set_style("handdeck")
    model.load_layout(os.path.join(home, "layout.json"), LOG.append)
    icons.MY_DIR = os.path.join(home, "icons")
    res["the layout's key"] = model.HD_PAGES["PILOT"][0]["icon"] == "my:my-logo"
    pic = icons.get("my:my-logo", 58, (255, 255, 255))
    res["your picture as the key's icon, its own colours"] = pic is not None and pic.size == (58, 58) and \
        pic.getpixel((29, 29))[:3] == (230, 120, 30)
    panel.relayout("PILOT")
    ui = {"page": "PILOT", "hover": None, "pressed": None, "hold": None, "toast": "", "toast_until": 0, "values": {}}
    img = panel.render(ui, None, set(), "demo").convert("RGB")
    b = panel.LAYOUT.box(("btn", 0))
    px = [img.getpixel((x, y)) for x in range(int(b[0]), int(b[2]), 3) for y in range(int(b[1]), int(b[3]), 3)]
    res["drawn on the panel"] = any(abs(p[0] - 230) < 12 and abs(p[1] - 120) < 12 and abs(p[2] - 30) < 12 for p in px)
    model.reset_layout()
    res["HandDeck's own pages again"] = model.HD_PAGES["PILOT"][0].get("icon") != "my:my-logo"
    icons.MY_DIR = None
    cz.server.shutdown()
    cz.server.server_close()
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("65", "SIDE PAGES and SIZE like a window: pull a side edge out (pinch) and a page stands beside the panel, the "
            "panel itself stays put; its own tabs and keys work; push it back and it goes; a corner resizes with the "
            "opposite corner still; SET > SIDE PAGES")
def _():
    from handdeck import model, panel
    res = {}
    model.set_style("handdeck")
    panel.SIDES_ON = True
    panel.relayout("PILOT")
    panel.set_sides([], [], "PILOT")
    W, H, G = panel.W, panel.H, panel.SIDE_GAP

    class Ov:
        def __init__(self):
            self.t = None
            self.w = None
        def setOverlayTransformAbsolute(self, h, u, m34):
            self.t = np.array([[m34.m[r][c] for c in range(4)] for r in range(3)])
        def setOverlayWidthInMeters(self, h, w):
            self.w = w
        def setOverlayMouseScale(self, h, sc): pass

    class FV:
        pass
    for name in ("to_panel", "px_m", "_main_wh", "_ov_m", "_apply_ov", "side_bounds_m", "resize_live", "panel_point",
                 "near_panel", "width_m", "_resized", "_panels"):
        setattr(FV, name, VR.__dict__[name])
    v = FV()
    v.ov, v.cfg, v.log, v.dash_mode = Ov(), {"width_m": 0.34, "anchor": "world"}, LOG.append, False
    v.panel, v.back, v._wease = 1, None, None
    v.panel_m = np.array([[1.0, 0, 0, 0.0], [0, 1.0, 0, 1.2], [0, 0, 1.0, -0.6]])
    v.tex_w, v.tex_h, v.main_x0, v.main_w = W, H, 0, W
    v.pinch = {}

    def show(img):                      # what upload_panel does with the picture's size and the panel's place in it
        v.tex_w, v.tex_h = img.size
        v.main_x0, v.main_w = panel.main_x0(), panel.W
        v._resized(*img.size)
        v._apply_ov()
    ui = {"page": "PILOT", "hover": None, "pressed": None, "hold": None, "toast": "", "toast_until": 0, "values": {}}
    show(panel.render(ui, None, set(), "demo"))
    centre = v.panel_point(W / 2, H / 2).copy()
    s = v.px_m()
    res["one page: as before"] = v.tex_w == W and abs(s - 0.34 / 768) < 1e-9 and np.allclose(v.ov.t[:, 3], centre)

    # pinch the right edge and pull it out by one page
    deck = M.Deck({"locked": False, "hold_s": 0.5, "click": False, "anchor": "world"}, types.SimpleNamespace(
        frame=None, allowed=set(), status="demo", fire=lambda *a, **k: fired.append(a)))
    fired = []
    saved = []
    rz = M.Resizer(v.cfg)
    rz.on_sides = lambda: saved.append(panel.side_names())
    edge = v.panel_point(W - 4, H / 2) + np.array([0.0, 0.0, 0.02])
    t = 100.0
    v.pinch = {}
    rz.update(v, deck, {"right": edge}, t, True)
    res["a fingertip at the edge shows the handles"] = deck.ui["handles"] == M.Resizer.ALL and deck.ui["handle_hot"] == "right"
    for k in range(30):                                   # pinch there for a moment: taken
        t += 1 / 60
        v.pinch = {"right": (0.012, edge)}
        held = rz.update(v, deck, {"right": edge}, t, True)
    res["pinched 0.15 s: the handle is held"] = held and rz.on and rz.on["handle"] == "right"
    for k in range(40):
        t += 1 / 60
        p = edge + np.array([(W + G) * s * (k + 1) / 40.0, 0.0, 0.0])
        v.pinch = {"right": (0.012, p)}
        rz.update(v, deck, {"right": p}, t, True)
        if panel.side_count() and v.tex_w != panel.full_size()[0]:
            show(panel.render(ui, None, set(), "demo"))
    img = panel.render(ui, None, set(), "demo")
    show(img)
    res["pulled out one page: a page beside it"] = panel.side_names() == ([], ["INFO"]) and saved[-1] == ([], ["INFO"]) \
        and img.size == (2 * W + G, H)
    res["the panel itself stayed put"] = np.allclose(v.panel_point(W / 2, H / 2), centre) and \
        np.allclose(v.ov.t[:, 3], centre + np.array([(W + G) / 2 * s, 0, 0]))
    u, vv, z, inside = v.to_panel(v.panel_point(W + G + W / 2, H / 2))
    res["the side page's middle"] = abs(u - (W + G + W / 2)) < 1e-6 and inside
    v.pinch = {"right": (0.08, p)}
    rz.update(v, deck, {}, t + 0.1, True)
    res["let go"] = rz.on is None
    img.save(os.path.join(tempfile.gettempdir(), "hd-test-sides.png"))
    # its own tabs and keys
    tb = panel.SIDES["right"][0]["layout"].tabs["MY"]
    hu = W + G + (tb[0] + tb[2]) / 2
    target = panel.hit_any(hu, (tb[1] + tb[3]) / 2)
    deck.press(target, False)
    res["its tab: that page there, the panel stays on PILOT"] = target == ("side", ("right", 0), ("tab", "MY")) and \
        panel.SIDES["right"][0]["page"] == "MY" and deck.ui["page"] == "PILOT"
    rc = panel.SIDES["right"][0]["layout"].tabs["RECENTER"]
    res["no RECENTER or SET there"] = panel.hit_any(W + G + (rc[0] + rc[2]) / 2, (rc[1] + rc[3]) / 2) is None
    pb = panel.SIDES["right"][0]["layout"].tabs["PHONE"]
    res["no PHONE there"] = panel.hit_any(W + G + (pb[0] + pb[2]) / 2, (pb[1] + pb[3]) / 2) is None
    panel.SIDES["right"][0]["page"] = "PILOT"
    deck.ui["page"] = "SHIP"
    ki = [i for i, b in enumerate(model.HD_PAGES["PILOT"]) if b and b["kind"] == "trigger" and not b.get("hold")][0]
    b0 = panel.SIDES["right"][0]["layout"].cells[ki]
    tgt = panel.hit_any(W + G + (b0[0] + b0[2]) / 2, (b0[1] + b0[3]) / 2)
    deck.tele.allowed = None
    deck.press(tgt, False)
    res["a key on it sends its own action"] = tgt == ("side", ("right", 0), ("btn", ki)) and fired and \
        fired[-1][0] == model.HD_PAGES["PILOT"][ki]["action"] and deck.ui["page"] == "SHIP"
    hd = deck.hold_for(tgt)
    res["hold time as on the panel"] = hd == 0.5
    # push it back
    v.pinch = {}
    rz2 = M.Resizer(v.cfg)
    rz2.on_sides = rz.on_sides
    edge2 = v.panel_point(W + G + W - 4, H / 2) + np.array([0.0, 0.0, 0.02])
    t += 1
    for k in range(30):
        t += 1 / 60
        v.pinch = {"right": (0.012, edge2)}
        rz2.update(v, deck, {"right": edge2}, t, True)
    for k in range(40):
        t += 1 / 60
        p = edge2 - np.array([(W + G) * s * (k + 1) / 40.0, 0.0, 0.0])
        v.pinch = {"right": (0.012, p)}
        rz2.update(v, deck, {"right": p}, t, True)
    v.pinch = {"right": (0.08, p)}
    rz2.update(v, deck, {}, t + 0.1, True)
    show(panel.render(ui, None, set(), "demo"))
    res["pushed back: one page again, in its place"] = panel.side_count() == 0 and v.tex_w == W and \
        np.allclose(v.ov.t[:, 3], centre)
    # a corner: bigger, the opposite corner stays
    opp = v.panel_point(0, 0).copy()
    corner = v.panel_point(W - 2, H - 2) + np.array([0.0, 0.0, 0.02])
    rz3 = M.Resizer(v.cfg)
    sizes = []
    rz3.on_size = lambda: sizes.append(v.cfg["width_m"])
    for k in range(30):
        t += 1 / 60
        v.pinch = {"left": (0.012, corner)}
        rz3.update(v, deck, {"left": corner}, t, True)
    d = corner - opp
    for k in range(30):
        t += 1 / 60
        p = opp + d * (1.0 + 0.25 * (k + 1) / 30.0)
        v.pinch = {"left": (0.012, p)}
        rz3.update(v, deck, {"left": p}, t, True)
    v.pinch = {"left": (0.08, p)}
    rz3.update(v, deck, {}, t + 0.1, True)
    res["corner: 25 % bigger (SIZE), saved"] = abs(v.cfg["width_m"] - 0.42) < 0.011 and sizes and sizes[-1] == v.cfg["width_m"]
    res["the opposite corner stayed"] = np.allclose(v.panel_point(0, 0), opp, atol=0.002)
    # SET > SIDE PAGES
    res["SET > SIDE PAGES (page 19)"] = settings.SET_LIST.index(settings.BY_KEY["side_pages"]) // 3 + 1 == 19 and \
        settings.show("side_pages", 2) == "2 (3 PAGES)"
    panel.set_sides([], [], "PILOT")
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)



def _hand_bones(center, right=(1.0, 0.0, 0.0), up=(0.0, 1.0, 0.0), toward=(0.0, 0.0, 1.0), point=False):
    """26 bones of a right hand (back towards you) round center; point: the index finger out, the rest curled."""
    right, up, toward = (np.array(v, float) for v in (right, up, toward))
    L = {1: (0, 0), 2: (-0.030, 0.020), 3: (-0.050, 0.048), 4: (-0.062, 0.075), 5: (-0.070, 0.097),
         6: (-0.012, 0.030), 7: (-0.022, 0.092), 8: (-0.027, 0.136), 9: (-0.030, 0.161), 10: (-0.032, 0.182),
         11: (0.000, 0.032), 12: (0.000, 0.097), 13: (0.001, 0.145), 14: (0.002, 0.172), 15: (0.002, 0.194),
         16: (0.012, 0.030), 17: (0.019, 0.093), 18: (0.024, 0.137), 19: (0.027, 0.162), 20: (0.029, 0.182),
         21: (0.022, 0.026), 22: (0.036, 0.085), 23: (0.045, 0.118), 24: (0.050, 0.138), 25: (0.054, 0.154)}
    pts = np.zeros((26, 3))
    pts[0] = center
    for i, (a, b) in L.items():
        pts[i] = center + right * a + up * b
    if point:
        for base, mid, dist, tip in ((12, 13, 14, 15), (17, 18, 19, 20), (22, 23, 24, 25)):
            k = pts[base]
            pts[mid] = k + up * 0.030 - toward * 0.020
            pts[dist] = k + up * 0.010 - toward * 0.042
            pts[tip] = k - up * 0.008 - toward * 0.045
    return pts


@test("67", "SHOW HANDS (0.9.18): each hand an outline picture drawn from its bones and facing your eyes (a bright "
            "line, faint glass inside, fading at the wrist), quick enough every frame; files when DirectX can't be "
            "used; not over a controller in your hand; the fingertip dot above it; DirectX texture on Windows")
def _():
    from handdeck import handpic
    res = {}
    eye = np.array([0.0, 1.6, 0.0])
    pts = _hand_bones(np.array([-0.05, 1.28, -0.42]))
    pic, m = handpic.render(pts, eye)
    a = pic[..., 3].astype(float)
    res["a %dx%d picture, 30 cm" % pic.shape[:2]] = pic.shape == (256, 256, 4) and handpic.SIZE_M == 0.30
    res["faces the eyes"] = float(m[:, 2] @ ((eye - m[:, 3]) / np.linalg.norm(eye - m[:, 3]))) > 0.999
    bright = (a > 200).sum()
    res["a bright outline (%d px)" % bright] = 400 < bright < 12000
    # the middle of the palm: faint glass; far from the hand: nothing
    c = m[:, 3]
    def px(p):
        x, y = m[:, 0], m[:, 1]
        return int(((p - c) @ x / 0.30 + 0.5) * 256), int((0.5 - (p - c) @ y / 0.30) * 256)
    pu, pv = px((pts[11] + pts[12] + pts[16] + pts[17]) / 4)
    res["palm: faint glass (alpha %d)" % a[pv, pu]] = 10 <= a[pv, pu] <= 90
    res["outside the hand: clear"] = a[5, 5] == 0 and a[250, 128] < 5
    wu, wv = px(pts[1])
    res["fades out at the wrist (alpha %d)" % a[min(wv, 255), wu]] = a[min(wv, 255), wu] < 30
    import time as _t
    t0 = _t.perf_counter()
    for k in range(10):
        handpic.render(_hand_bones(np.array([-0.05, 1.28, -0.42]) + 0.002 * k, point=k % 2 == 1), eye)
    ms = (_t.perf_counter() - t0) * 100
    res["quick: %.1f ms a hand" % ms] = ms < 15.0
    # draw_hands: DirectX not there (Linux) or refused -> files on two overlays in turn; hidden over a controller
    class Ov:
        def __init__(self):
            self.calls, self.n = [], 0
        def createOverlay(self, key, name):
            self.n += 1
            self.calls.append(("create", key))
            return self.n
        def setOverlayWidthInMeters(self, o, w): pass
        def setOverlaySortOrder(self, o, n):
            self.calls.append(("sort", o, n))
        def setOverlayFromFile(self, o, path):
            self.calls.append(("file", o, path))
        def setOverlayTransformAbsolute(self, *a): pass
        def showOverlay(self, o):
            self.calls.append(("show", o))
        def hideOverlay(self, o):
            self.calls.append(("hide", o))
    class H:
        pass
    for name in ("draw_hands", "_hand_slot", "_hand_hide", "_hand_show", "_hand_swap", "HAND_HZ", "HAND_FILE_HZ",
                 "HAND_FILE_SWAP_S"):
        setattr(H, name, VR.__dict__[name])
    h = H()
    h.ov, h.cfg, h.log = Ov(), {"actions_dir": tempfile.mkdtemp()}, LOG.append
    h.sys = types.SimpleNamespace(getDXGIOutputInfo=lambda: 0, getOutputDevice=lambda kind: 0)
    h._d3d, h._d3d_failed, h._hand_pics = None, (os.name != "nt"), {}
    dm = np.hstack([np.eye(3), np.zeros((3, 1))])
    h.device_m = lambda idx: dm
    h._head_frame = lambda: (eye, None, None, None)
    devs = {"right": 4}
    h._hand_devices = lambda now: dict(devs)
    h.hand_bones = {"right": (4, pts, _t.time())}
    if os.name == "nt":
        h._d3d_failed = True                         # this part checks the files way
    for k in range(40):
        h.hand_bones["right"] = (4, pts, _t.time())
        h.draw_hands(True)
        _t.sleep(0.02)
    files = [cl for cl in h.ov.calls if cl[0] == "file"]
    shows = [cl for cl in h.ov.calls if cl[0] == "show"]
    res["files: pictures handed over (%d), shown in turn" % len(files)] = len(files) >= 3 and len(shows) >= 2 and \
        os.path.exists(files[-1][2]) and len({cl[1] for cl in files}) == 2
    res["the hand below the fingertip dot (sort 12 < 20)"] = all(cl[2] == 12 for cl in h.ov.calls if cl[0] == "sort")
    devs.clear()                                     # the controller in that hand now (not a bare hand)
    n0 = len(h.ov.calls)
    h.draw_hands(True)
    res["a controller in the hand: no hand drawn"] = ("hide", 1) in h.ov.calls[n0:] or ("hide", 2) in h.ov.calls[n0:]
    res["no error logged"] = not [x for x in LOG if "SHOW HANDS: the" in x or "can't draw the right hand" in x]
    # Windows: the DirectX texture, written and read back (the software renderer, as on the build machine)
    if os.name == "nt":
        from handdeck import d3dtex
        dev = d3dtex.Device(warp=True)
        tex = dev.texture(handpic.N, handpic.N)
        dev.update(tex, pic)
        back = dev.read_back(tex, handpic.N, handpic.N)
        res["DirectX texture: the picture went in (level %x)" % dev.level] = np.array_equal(back, pic)
        dev.close()
        ads = d3dtex.adapters()
        res["graphics adapters listed (%s)" % "; ".join("%s %d MB%s" % (a[1], a[3] >> 20, " sw" if a[4] else "")
                                                        for a in ads)] = len(ads) >= 1
        dev2 = d3dtex.Device(luid=ads[0][2])
        t2 = dev2.texture(8, 8)
        dev2.update(t2, np.full((8, 8, 4), 200, np.uint8))
        res["device on the adapter by its LUID (%s)" % dev2.name] = dev2.name == ads[0][1] and \
            int(dev2.read_back(t2, 8, 8)[3, 3, 0]) == 200
        dev2.close()
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test("68", "BLACK BOX (0.9.18): the last 2 minutes of tracking in memory, saved to blackbox/ when SteamVR's laser "
            "blinks or you ask, newest 10 kept, played through HandDeck's own code again (no blinking with the "
            "0.9.18 laser rule); SELF-CHECK of the ways pictures go to SteamVR")
def _():
    from handdeck import blackbox as BB
    res = {}
    d = tempfile.mkdtemp()
    rec = BB.Recorder(os.path.join(d, "blackbox"), LOG.append, "0.9.18")
    panel_m = np.array([[1.0, 0, 0, 0.0], [0, 1.0, 0, 1.2], [0, 0, 1.0, -0.5]])
    left = {"m": None}

    class V:
        _quest_ctl = {"left": 3, "right": 4}
        _qm = {"left": {"mode": "hand"}, "right": {"mode": "ctl"}}
        _rec_q, _last, _hands = {}, {}, {"left": 3}
        def hmd_m(self):
            return np.array([[1.0, 0, 0, 0.0], [0, 1.0, 0, 1.6], [0, 0, 1.0, 0.0]])
        def device_m(self, idx):
            if idx == 3:
                return left["m"]
            return np.array([[1.0, 0, 0, 0.25], [0, 1.0, 0, 1.1], [0, 0, 1.0, -0.2]])
        def pose_ok(self, idx):
            return True
    v = V()
    v.panel_m = panel_m
    # 0.9.17's blinking: the left hand at the panel, SteamVR's laser on and off several times a second
    t = 1000.0
    saved = []
    for k in range(700):
        t += 1 / 90.0
        z = -0.5 + 0.13 + 0.01 * np.sin(k / 9.0)
        left["m"] = np.array([[1.0, 0, 0, -0.05], [0, 1.0, 0, 1.2], [0, 0, 1.0, z]])
        v._laser_input = True if k < 360 else (k // 20) % 2 == 0     # steady 4 s, then blinking
        v._rec_q["left"] = (t, [0.2, 0.1, 0.3, 0.2, 0.1], np.zeros((4, 3)), 0.06)
        v._last["left"] = (np.array([-0.05, 1.2, z - 0.1]), t, True)
        why = rec.add(t, v, True, True, "left")
        if why:
            saved.append(rec.save(why, {"quest_hands": "auto"}))
    res["laser blinking: saved by itself once (%s)" % (saved[:1],)] = len(saved) == 1 and saved[0] is not None
    for k in range(400):                                             # it goes on: no second file within 5 minutes
        t += 1 / 90.0
        v._laser_input = (k // 20) % 2 == 0
        if rec.add(t, v, True, True, "left"):
            saved.append("again")
    res["... not again within 5 minutes"] = len(saved) == 1
    files = sorted(os.listdir(os.path.join(d, "blackbox")))
    bb = BB.load(os.path.join(d, "blackbox", files[0]))
    n = len(bb["t"])
    res["%d frames (30 a second), 2 minutes at most" % n] = 100 <= n <= 30 * 120 and \
        abs((bb["t"][-1] - bb["t"][0]) * 30 - (n - 1)) < n * 0.2
    res["what it keeps: headset, panel, hands, fingers, laser"] = bb["hmd"].shape == (n, 3, 4) and \
        bb["l_m"].shape == (n, 3, 4) and bb["l_curls"].shape == (n, 5) and bb["laser"].dtype == bool and \
        bb["meta"]["why"].startswith("SteamVR's laser") and bb["meta"]["version"] == "0.9.18"
    # played through again: the left hand's point from its pose, with 0.9.18's laser rule: no blinking
    g = M.LaserGate(LOG.append)
    on, switches = None, 0
    for i in range(n):
        lm = bb["l_m"][i]
        p = lm[:, 3] + lm[:, :3] @ np.array([0.0, 0.0, -0.10])
        loc = panel_m[:, :3].T @ (p - panel_m[:, 3])
        def zone(wide):
            return ("left", float(loc[2])) if -(0.2 if wide else 0.1) <= loc[2] <= (0.25 if wide else 0.15) else None
        new = g.update(float(bb["t"][i]), bool(bb["ctl"][i]), False, zone(False), zone(True))
        switches += on is not None and new != on
        on = new
    res["played again with the 0.9.18 rule: %d switch(es) (recorded: %d)" % (
        switches, int(np.abs(np.diff(bb["laser"].astype(int))).sum()))] = switches <= 1
    # the newest 10 files kept
    for k in range(13):
        open(os.path.join(d, "blackbox", "blackbox_2026010%d_%06d.npz" % (k % 9 + 1, k)), "w").close()
    rec._prune()
    res["newest 10 kept"] = len(os.listdir(os.path.join(d, "blackbox"))) == 10
    res["tray icon: Save the last 2 minutes"] = "Save the last 2 minutes for a bug report" in \
        open(os.path.join(os.path.dirname(M.__file__), "tray.py"), encoding="utf-8").read()
    # SELF-CHECK: each way a picture goes to SteamVR, on a hidden overlay that is taken away again
    class Ov:
        def __init__(self):
            self.calls = []
        def createOverlay(self, k, n):
            return 5
        def setOverlayFromFile(self, o, p):
            self.calls.append(("file", p))
        def setOverlayRaw(self, *a):
            raise RuntimeError("raw refused")
        def setOverlayTexture(self, o, t):
            self.calls.append(("texture",))
        def destroyOverlay(self, o):
            self.calls.append(("destroy", o))
    class S:
        pass
    for name in ("self_check", "set_tex", "_edge_set_picture", "edge_picture", "_tex"):
        setattr(S, name, VR.__dict__[name])
    sc = S()
    sc.ov, sc.cfg, sc.log, sc._d3d = Ov(), {"actions_dir": d}, LOG.append, None
    sc.sys = types.SimpleNamespace(getDXGIOutputInfo=lambda: -1, getOutputDevice=lambda kind: 0)
    out = sc.self_check()
    names = [o[0] for o in out]
    res["self-check: files and alert light ok, overlay taken away"] = names[:2] == ["pictures through files", "alert light picture"] \
        and out[0][1] and out[1][1] and ("destroy", 5) in sc.ov.calls
    dx = [o for o in out if o[0].startswith("hand pictures")]
    res["self-check: DirectX %s here" % ("works" if dx and dx[0][1] else "not available")] = bool(dx) and \
        (dx[0][1] if os.name == "nt" else (not dx[0][1] and getattr(sc, "_d3d_failed", False)))
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(69, "the overlay key and hat navigation: keys, mouse buttons, stick buttons and hats, read only")
def _():
    from handdeck import inputs as I
    res = {}
    res["a combination is always written the same way"] = I.join({"mouse2", "key:LSHIFT", "key:LCONTROL"}) == \
        "key:LCONTROL+key:LSHIFT+mouse2"
    res["left click alone can't be the overlay key, with Ctrl it can"] = not I.valid("mouse1") and \
        I.valid("key:LCONTROL+mouse1") and I.valid("joy:231D-0200-1:button5") and \
        I.valid("joy:231D-0200-2:hat1_up") and not I.valid("foo") and not I.valid("mouse2+mouse3+mouse4+mouse5+key:A")
    devs = {"joy:231D-0200-1": "VKBsim Gladiator EVO R"}
    res["shown as words: %s" % I.describe("key:LCONTROL+key:LSHIFT+mouse2")] = \
        I.describe("key:LCONTROL+key:LSHIFT+mouse2") == "LEFT CTRL + LEFT SHIFT + RIGHT CLICK"
    two = I.describe("joy:231D-0200-1:button5+joy:231D-0200-1:hat1_up", devs)
    res["one stick named once: %s" % two] = two == "VKBSIM GLADIATOR EVO R: BUTTON 5 + HAT 1 UP"
    res["the second of two identical sticks: %s" % I.label("joy:231D-0200-2:button3", devs)] = \
        I.label("joy:231D-0200-2:button3", devs).startswith("STICK 231D:0200 2")
    res["hat: 8 positions, centred, 1-based, 4 positions"] = I.hat_dirs(0, 0, 7) == {"up"} and \
        I.hat_dirs(1, 0, 7) == {"up", "right"} and I.hat_dirs(8, 0, 7) == set() and I.hat_dirs(15, 0, 7) == set() \
        and I.hat_dirs(2, 1, 8) == {"up", "right"} and I.hat_dirs(0, 1, 8) == set() and I.hat_dirs(1, 0, 3) == {"right"}
    paths = [r"\\?\HID#VID_231D&PID_0200#9&b", r"\\?\HID#VID_231D&PID_0200#8&a", r"\\?\HID#VID_3344&PID_43F4#1"]
    res["HOSAS: two identical sticks are -1 and -2"] = I.device_key(paths[1], paths) == "joy:231D-0200-1" and \
        I.device_key(paths[0], paths) == "joy:231D-0200-2" and I.device_key(paths[2], paths) == "joy:3344-43F4-1"
    xml = """<ActionMaps><ActionProfiles profileName="default">
      <options type="joystick" instance="1" Product=" VKBsim Gladiator EVO R    {0200231D-0000-0000-0000-504944564944}"/>
      <actionmap name="spaceship_weapons"><action name="v_attack1"><rebind input="js1_button5"/></action></actionmap>
      <actionmap name="spaceship_movement"><action name="v_ifcs_toggle_vector_decoupling"><rebind input="kb1_lalt+c"/></action>
      <action name="v_toggle_landing_system"><rebind input="js1_ "/></action></actionmap>
      <actionmap name="player"><action name="foo_mouse"><rebind input="mo1_mouse4"/></action></actionmap>
    </ActionProfiles></ActionMaps>"""
    res["your SC binds: js1_button5 is the stick's button 5"] = I.conflicts("joy:231D-0200-1:button5", xml) == [("v_attack1", "js1_button5")]
    res["... MOUSE 4, C with Alt, nothing for button 6"] = I.conflicts("mouse4", xml) == [("foo_mouse", "mo1_mouse4")] and \
        I.conflicts("key:C", xml) == [("v_ifcs_toggle_vector_decoupling", "kb1_lalt+c")] and \
        I.conflicts("joy:231D-0200-1:button6", xml) == []
    # setting a key: first everything up (the click that started it), then what is held together
    inp = I.Inputs(LOG.append)
    inp.learn("desk_key")
    for down in ({"mouse1"}, {"mouse1"}, set(), {"key:LCONTROL"}, {"key:LCONTROL", "mouse4"}, {"mouse4"}, set()):
        inp._update(down)
    ev = inp.events()
    res["set: Ctrl + MOUSE 4 (%s)" % ev] = ev == [("learned", "desk_key", "key:LCONTROL+mouse4")]
    inp.learn("desk_key")
    for down in (set(), {"mouse1"}, set(), {"escape"}):
        inp._update(down)
    ev = inp.events()
    res["left click alone is refused, ESC cancels"] = ev[0][0] == "learn_hint" and ev[-1] == ("learn_failed", "desk_key", "cancelled")
    inp.learn("nav_up", single=True)
    for down in (set(), {"joy:231D-0200-1:hat1_up"}, {"joy:231D-0200-1:hat1_up", "joy:231D-0200-1:hat1_right"}):
        inp._update(down)
    res["one direction: the first that went down"] = inp.events() == [("learned", "nav_up", "joy:231D-0200-1:hat1_up")]
    inp.bind("overlay", "key:LCONTROL+mouse4")
    for down in ({"key:LCONTROL"}, {"key:LCONTROL", "mouse4", "key:W"}, {"key:LCONTROL", "mouse4"}, {"mouse4"}):
        inp._update(down)
    res["a binding goes on once (W held for flying too) and off once"] = inp.events() == [("down", "overlay"), ("up", "overlay")]
    src = open(os.path.join(os.path.dirname(I.__file__), "inputs.py"), encoding="utf-8").read()
    res["nothing is ever sent (no SendInput, keybd_event, mouse_event)"] = not any(
        w in src for w in ("SendInput(", "keybd_event(", "mouse_event(", "SetWindowsHookEx"))
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


class _FakeBox:
    """A pretend desktop window or phone: events go in, what HandDeck asked for is written down."""
    def __init__(self, visible=True):
        self.q, self.calls, self.visible, self.shown, self.mode = [], [], visible, False, "overlay"
        self.scale, self.paired_at, self.port, self.url, self.error = 1.0, 0.0, 8642, "http://192.168.1.9:8642/", ""
    def events(self):
        out, self.q = self.q, []
        return out
    def set_shown(self, v):
        self.shown = v
        self.calls.append(("shown", v))
    def configure(self, *a):
        self.calls.append(("configure",) + a)
    def start_drag(self):
        self.calls.append(("drag",))
    def picture(self, img):
        self.calls.append(("picture",))
    def clients(self):
        return 0
    def close(self):
        pass
    def stop(self):
        pass


def _extras():
    from handdeck import desktop as D
    pressed = []

    class Dk:
        ui = {"values": {}, "hover": None, "pressed": None, "hold": None, "page": "PILOT"}
        def press(self, t, held):
            pressed.append((t, held))
            return "hold" if (t == ("btn", 3) and not held) else "done"
        def hold_for(self, t):
            return 1.5
    saved, said = [], []
    cfg = {"desk_mode": "overlay", "desk_key": "mouse4", "desk_hold": "toggle", "desk_scale": 1.0, "desk_x": 10,
           "desk_y": 20, "opacity": 1.0, "phone": False, "phone_code": "", "nav_up": "", "nav_down": "", "nav_left": "",
           "nav_right": "", "nav_press": ""}
    ex = D.Extras(cfg, LOG.append, "0.9.19", Dk(), lambda: pressed.append("click"),
                  lambda sec, k, v: saved.append((sec, k, v)), lambda t, secs=2.0: said.append(t))

    class Inp:
        def __init__(self):
            self.q, self.devices, self.bound, self.learnt = [], {}, {}, []
        def events(self):
            out, self.q = self.q, []
            return out
        def bind(self, n, b):
            self.bound[n] = b
        def learn(self, n, single=False):
            self.learnt.append((n, single))
        def close(self):
            pass
    ex.inp, ex.desk = Inp(), _FakeBox()
    ex.front = lambda: D.GAME_EXE           # the game in front (on Windows the real one would be the test's window)
    return ex, pressed, saved, said, cfg


@test(70, "the panel on the desktop and a phone: clicks, holds, the overlay key, hat navigation")
def _():
    from handdeck import desktop as D, panel
    res = {}
    cells = [(c * 100, 100 + r * 100, c * 100 + 90, 190 + r * 100) for r in range(4) for c in range(4)]
    tabs = {"PILOT": (0, 0, 190, 60), "SHIP": (200, 0, 390, 60)}
    res["hat: right, down, from the top row up to a tab, nothing further left"] = \
        D.nav_step(("btn", 5), "right", cells, tabs) == ("btn", 6) and D.nav_step(("btn", 5), "down", cells, tabs) == ("btn", 9) \
        and D.nav_step(("btn", 0), "up", cells, tabs) == ("tab", "PILOT") and D.nav_step(("btn", 4), "left", cells, tabs) == ("btn", 4)
    ex, pressed, saved, said, cfg = _extras()
    ex.apply()
    res["MOUSE 4 is bound as the overlay key"] = ex.inp.bound.get("overlay") == "mouse4"
    ex.inp.q = [("down", "overlay")]
    ex.service(100.0)
    ex.inp.q = [("up", "overlay"), ("down", "overlay")]
    ex.service(100.1)
    res["TOGGLE: press once to open, once to close"] = ex.desk.calls[-2:] == [("shown", True), ("shown", False)]
    cfg["desk_hold"] = "hold"
    ex.inp.q = [("down", "overlay")]
    ex.service(100.2)
    ex.inp.q = [("up", "overlay")]
    ex.service(100.3)
    res["HOLD: shown while held"] = ex.desk.calls[-2:] == [("shown", True), ("shown", False)]
    lay = panel.LAYOUT
    hx, hy = (lay.handle[0] + lay.handle[2]) / 2, (lay.handle[1] + lay.handle[3]) / 2
    ex.desk.q = [("down", hx, hy), ("up", hx, hy)]
    ex.service(101.0)
    res["the top bar drags the desktop panel (no key pressed)"] = ("drag",) in ex.desk.calls and not pressed
    c0 = lay.cells[0]
    ex.desk.q = [("down", (c0[0] + c0[2]) / 2, (c0[1] + c0[3]) / 2), ("up", (c0[0] + c0[2]) / 2, (c0[1] + c0[3]) / 2)]
    ex.service(102.0)
    res["a click presses the key at once, with the click sound"] = pressed[:2] == [(("btn", 0), False), "click"]
    del pressed[:]
    c3 = lay.cells[3]
    mid3 = ((c3[0] + c3[2]) / 2, (c3[1] + c3[3]) / 2)
    ex.phone = _FakeBox()
    ex.phone.q = [("down",) + mid3]
    ex.service(103.0)
    ex.service(104.0)
    early = list(pressed)
    ex.service(104.6)
    res["a touch held on a red-edged key fires after HOLD TIME (%s)" % pressed] = \
        early == [(("btn", 3), False)] and pressed[-2:] == [(("btn", 3), True), "click"]
    del pressed[:]
    ex.phone.q = [("down",) + mid3, ("move", mid3[0] + 400, mid3[1]), ("up", mid3[0] + 400, mid3[1])]
    ex.service(110.0)
    ex.service(112.0)
    res["sliding off a held key: nothing happens"] = pressed == [(("btn", 3), False)]
    ex.phone.q = [("down", hx, hy)]
    del pressed[:]
    ex.service(113.0)
    res["the top bar does nothing on a phone"] = not pressed
    ex.phone = None
    # hat navigation: set by pushing the hat once (all four directions), then the button
    ex.setting("nav", 1)
    ex.inp.q = [("learned", "nav_up", "joy:231D-0200-1:hat1_up")]
    ex.service(120.0)
    res["one push of the hat sets all four directions"] = cfg["nav_down"] == "joy:231D-0200-1:hat1_down" and \
        cfg["nav_left"] == "joy:231D-0200-1:hat1_left" and ex.inp.learnt[-1] == ("nav_press", True)
    ex.inp.q = [("learned", "nav_press", "joy:231D-0200-1:button3")]
    ex.service(120.1)
    res["... then the button (%s)" % ex.deck.ui["values"].get("nav")] = cfg["nav_press"] == "joy:231D-0200-1:button3" \
        and ex.learning is None and ex.deck.ui["values"]["nav"].endswith("HAT 1 + BUTTON 3")
    del pressed[:]
    ex.desk.visible = True
    ex.inp.q = [("down", "nav_press")]                      # the first press only shows where you are
    ex.service(121.0)
    first = ex.nav
    ex.inp.q = [("down", "nav_right"), ("up", "nav_right"), ("down", "nav_press")]
    ex.service(121.2)
    res["hat moves the gold frame, the button presses that key (%s -> %s)" % (first, ex.nav)] = \
        first is not None and ex.nav != first and pressed and pressed[0][0] == ex.nav
    ex.inp.q = [("down", "nav_down")]
    ex.service(122.0)
    n1 = ex.nav
    ex.service(122.5)
    res["a held direction moves again"] = ex.nav != n1
    ex.inp.q = [("up", "nav_down")]
    ex.service(122.6)
    ex.desk.visible = False
    before = ex.nav
    ex.inp.q = [("down", "nav_left")]
    ex.service(123.0)
    res["not while the panel is hidden"] = ex.nav == before
    # the overlay key set by pressing it
    ex.setting("desk_key", 1)
    ex.inp.q = [("learned", "desk_key", "key:F10")]
    ex.service(124.0)
    res["OVERLAY KEY set to F10 and saved"] = cfg["desk_key"] == "key:F10" and ("desktop", "overlay_key", "key:F10") in saved \
        and ex.inp.bound["overlay"] == "key:F10" and any(t.startswith("OVERLAY KEY: F10") for t in said)
    ex.setting("desk_key", -1)
    res["< puts MOUSE 4 back"] = cfg["desk_key"] == "mouse4"
    ex.desk.q = [("placed", 300, 200, 0.8)]
    ex.service(130.0)
    ex.service(130.5)
    early = ("desktop", "x", "300") in saved
    ex.service(131.2)
    res["moved or resized: saved a moment later"] = not early and ("desktop", "x", "300") in saved and \
        ("desktop", "size", "0.800") in saved and cfg["desk_scale"] == 0.8
    # SET without SteamVR: no VR-only rows, the desktop ones first
    dl = settings.set_list(desk=True)
    keys = [it[0] for it in dl if it]
    res["SET without VR: %d rows, desktop first, no VR-only ones" % len(keys)] = keys[:3] == ["desk_mode", "desk_key", "desk_hold"] \
        and not (set(keys) & settings.VR_ONLY) and keys[-2:] == ["restart", "quit"] and len(dl) % 3 == 0
    res["the new rows read well"] = settings.show("desk_mode", "overlay") == "OVER THE GAME" and \
        settings.show("desk_scale", 0.0) == "AUTO" and settings.show("desk_scale", 0.8) == "80 %" and \
        settings.show("nav", "") == "OFF" and settings.show("phone_new", None) == "LOCKS PHONES OUT"
    # config.ini: the new settings with their defaults
    old_home = M.HOME
    try:
        M.HOME = tempfile.mkdtemp()
        cfg2 = M.load_cfg()
    finally:
        M.HOME = old_home
    res["config.ini: overlay, MOUSE 4, toggle, phone off"] = cfg2["desk_mode"] == "overlay" and cfg2["desk_key"] == "mouse4" \
        and cfg2["desk_hold"] == "toggle" and cfg2["phone"] is False and cfg2["desk_x"] == -1 and cfg2["nav_up"] == ""
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(71, "the phone: home network only, the secret code, the live picture, touches")
def _():
    import http.client
    import socket as so
    from handdeck import phone as P
    from PIL import Image
    res = {}
    s0 = so.socket()
    s0.bind(("127.0.0.1", 0))
    port = s0.getsockname()[1]
    s0.close()
    ph = P.Phone(LOG.append, "ABCDEFGH", port, "0.9.19")
    ph.start()
    for _ in range(100):
        if ph._srv:
            break
        time.sleep(0.05)
    res["listening"] = ph._srv is not None

    def req(method, path, body=None, cookie=None, host=None):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        h = {"Host": host or "127.0.0.1:%d" % port}
        if cookie:
            h["Cookie"] = cookie
        if body is not None:
            body = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
        c.request(method, path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        out = (r.status, dict(r.getheaders()), data)
        c.close()
        return out
    st, _h, body = req("GET", "/status")
    res["not paired yet"] = st == 200 and json.loads(body)["paired"] is False
    res["no picture, no touches without the code"] = req("GET", "/panel.png")[0] == 401 and \
        req("POST", "/touch", {"k": "down", "x": 0.5, "y": 0.5})[0] == 401
    page0 = req("GET", "/")[2]
    res["the page itself is served"] = b"HandDeck" in page0
    res["... with FULL SCREEN and TURN (a touch turned back to the panel's own place)"] = b'id="fs"' in page0 and \
        b'id="rot"' in page0 and b"rotate(" in page0 and b"lx / shown.w" in page0
    res["a web page elsewhere can't reach it by name"] = req("GET", "/status", host="evil.example:80")[0] == 403
    t0 = time.time()
    res["a wrong code is refused, slowly"] = req("POST", "/pair", {"code": "WRONGWRO"})[0] == 403 and time.time() - t0 >= 0.9
    st, hd, _b = req("POST", "/pair", {"code": "abcd-efgh"})
    ck = (hd.get("Set-Cookie") or "").split(";")[0]
    res["the right code gives a cookie (HttpOnly, SameSite)"] = st == 200 and ck.startswith("hd=") and \
        "HttpOnly" in hd.get("Set-Cookie", "") and "SameSite=Strict" in hd.get("Set-Cookie", "")
    res["no picture yet: 503"] = req("GET", "/panel.png", cookie=ck)[0] == 503
    ph.picture(Image.new("RGBA", (200, 100), (10, 20, 30, 255)))
    st, hd, data = req("GET", "/panel.png", cookie=ck)
    res["the panel picture (PNG)"] = st == 200 and data[:8] == b"\x89PNG\r\n\x1a\n" and hd.get("X-Sig") == "1"
    st = req("POST", "/touch", {"k": "down", "x": 0.25, "y": 0.5}, cookie=ck)[0]
    ev = ph.events()
    res["a touch arrives in picture pixels (%s)" % ev] = st == 204 and ev == [("down", 50.0, 50.0)]
    req("POST", "/touch", {"k": "fire", "x": 0.25, "y": 0.5}, cookie=ck)
    req("POST", "/touch", {"k": "down", "x": 9, "y": 0.5}, cookie=ck)
    res["anything else is ignored"] = ph.events() == []
    # live: the page hears about each new picture
    c = so.create_connection(("127.0.0.1", port), timeout=5)
    c.sendall(("GET /events HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nCookie: %s\r\n\r\n" % (port, ck)).encode())
    buf = b""
    t0 = time.time()
    while b"event: pic" not in buf and time.time() - t0 < 3:
        buf += c.recv(4096)
    ph.picture(Image.new("RGBA", (200, 100), (200, 20, 30, 255)))
    t0 = time.time()
    while b"data: 2," not in buf and time.time() - t0 < 3:
        buf += c.recv(4096)
    c.close()
    res["live: an event for each new picture"] = b"data: 1,200,100" in buf and b"data: 2,200,100" in buf
    st, _h, page = req("GET", "/connect")
    res["the code page on this PC shows the QR code"] = st == 200 and b"<svg" in page and b"ABCD-EFGH" in page
    ph.new_code("ZZZZ2222")
    res["NEW CODE: the old cookie no longer works"] = req("GET", "/panel.png", cookie=ck)[0] == 401
    res["only home-network addresses"] = P.private("192.168.1.5") and P.private("10.0.0.2") and P.private("172.20.1.1") \
        and P.private("127.0.0.1") and not P.private("8.8.8.8") and not P.private("100.64.0.1")
    q = P.qr_image("http://192.168.1.9:8642/#ABCDEFGH", 300)
    res["QR code picture for the panel"] = q.size == (300, 300)
    ph.stop()
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(74, "panel picture (0.9.19): a DirectX texture; refused 3 s: the other way; still refused: HandDeck starts "
            "again (the 0.9.18 Quest test showed an old picture for 5 minutes)")
def _():
    import openvr
    from PIL import Image
    res = {}
    refuse = {"tex": False, "file": False}

    class Ov:
        def __init__(self):
            self.calls = []
        def setOverlayTexture(self, o, vt):
            self.calls.append(("tex", o, vt.eType))
            if refuse["tex"]:
                raise openvr.error_code.OverlayError_RequestFailed(23)
        def setOverlayFromFile(self, o, path):
            self.calls.append(("file", o, os.path.basename(path)))
            if refuse["file"]:
                raise openvr.error_code.OverlayError_RequestFailed(23)
        def hideOverlay(self, o):
            self.calls.append(("hide", o))

    class D3D:
        name, level = "test card", 0xb000
        def __init__(self):
            self.made, self.updates, self.released = [], 0, 0
        def texture(self, w, h):
            t = types.SimpleNamespace(value=1000 + len(self.made))
            self.made.append((w, h))
            return t
        def update(self, tex, a):
            assert a.flags["C_CONTIGUOUS"] and a.dtype == np.uint8 and a.shape[2] == 4
            self.updates += 1
        def release(self, tex):
            self.released += 1

    class P:
        pass
    for name in ("upload_panel", "_panel_dx", "_panel_dx_put", "_heal", "upload_way", "REFUSED_S"):
        setattr(P, name, VR.__dict__[name])
    p = P()
    p.ov, p.log, p.cfg = Ov(), LOG.append, {"upload": "auto", "actions_dir": tempfile.mkdtemp()}
    p.panel, p.back, p._swap_at, p._queued, p._buf = 1, 2, 0.0, None, None
    p._ov_size, p.main_x0, p.main_w, p.tex_w, p.tex_h = (400, 300), 0, 400, 400, 300
    p._resized = lambda w, h: None
    p._apply_ov = lambda: None
    p.width_m = lambda: 0.4
    p._d3d, p._d3d_failed = D3D(), False
    p._ptex, p._panel_dx_failed = None, False
    p.upload_fails, p._refused_t0, p._heal_step, p.heal = 0, None, 0, None
    img = Image.new("RGBA", (400, 300), (10, 20, 30, 255))
    ok = p.upload_panel(img, (0, 400))
    res["a DirectX texture by default (%s)" % p.upload_way()] = ok and p.ov.calls[-1] == ("tex", 1, openvr.TextureType_DirectX) \
        and p._d3d.made == [(400, 300)] and p._d3d.updates == 1
    p.upload_panel(img, (0, 400))
    res["the same texture again (no new one per picture)"] = p._d3d.made == [(400, 300)] and p._d3d.updates == 2
    p._ov_size = (600, 300)
    p.upload_panel(Image.new("RGBA", (600, 300)), (100, 400))
    res["another size (side pages): a new texture, the old one let go"] = p._d3d.made[-1] == (600, 300) and \
        p._d3d.released == 1
    # SteamVR refuses it: 3 s later through files, 3 s more and HandDeck asks to start again
    refuse["tex"] = refuse["file"] = True
    t0 = time.time()
    real_time = time.time
    clock = [t0]
    time.time = lambda: clock[0]
    try:
        for k in range(40):                     # 15 pictures a second for 2.6 s
            clock[0] = t0 + k / 15.0
            p.upload_panel(img, (100, 400))
        res["refused under 3 s: still trying the DirectX way"] = p.upload_way() == "DirectX texture" and p.heal is None
        for k in range(40, 50):
            clock[0] = t0 + k / 15.0
            p.upload_panel(img, (100, 400))
        res["refused 3 s: through files now"] = p.upload_way() == "files" and p._panel_dx_failed and \
            p.ov.calls[-1][0] == "file" and p.heal is None
        for k in range(50, 110):
            clock[0] = t0 + k / 15.0
            p.upload_panel(img, (100, 400))
        res["refused that way too: HandDeck starts again"] = p.heal == "restart"
        refuse["file"] = False
        clock[0] += 1
        res["accepted again: counted, logged"] = p.upload_panel(img, (100, 400)) and p.upload_fails == 0 and \
            any("accepted again after" in x for x in LOG[-5:])
    finally:
        time.time = real_time
    res["each step in the log"] = any("refuses it as DirectX texture" in x for x in LOG) and \
        any("keeps refusing it" in x for x in LOG)
    # main: only once in 10 minutes (the new HandDeck knows from HANDDECK_HEALED); old configs' upload = file
    src = open(os.path.join(os.path.dirname(M.__file__), "main.py"), encoding="utf-8").read()
    res["main starts again once in 10 minutes, then says restart SteamVR"] = 'vr.heal == "restart"' in src and \
        "HANDDECK_HEALED" in src and "time.time() - int(healed) > 600" in src
    d = tempfile.mkdtemp()
    old_home = M.HOME
    try:
        M.HOME = d
        with open(os.path.join(d, "config.ini"), "w", encoding="utf-8") as f:
            f.write("[panel]\nupload = file\n")
        res["config.ini upload = file (0.9.18's default): auto now"] = M.load_cfg()["upload"] == "auto"
    finally:
        M.HOME = old_home
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(75, "CUSTOMIZE HANDDECK > SETTINGS (0.9.19): the same settings as SET in pages, each with a line on what it does; "
          "a change goes to HandDeck as a SET key; SOUND OUTPUT (an output by name, stays when Windows changes its "
          "default) with its TEST, and VOLUME")
def _():
    import json as _json
    import threading
    import urllib.request
    import numpy as np
    from handdeck import customize, mixer
    res = {}
    keys = [k for _n, ks in settings.WINDOW_GROUPS for k in ks]
    res["every SET setting is in the window (not the RESTART-like keys)"] = \
        [it[0] for it in settings.ITEMS if it[0] not in keys] == \
        ["reset_pos", "calibrate", "update", "phone_show", "phone_new", "restart", "quit"]
    res["each one says what it does"] = all(settings.HINTS.get(k) for k in keys if k != "local_addon")
    devs = ["Speakers (Realtek(R) Audio)", "Headphones (Steam Frame)"]
    vals = {"theme": "crusader", "al_hits": "light", "hold_s": 0.6, "desk_key": "MOUSE 4", "sound_out": "Old USB"}
    pages = settings.window_list(vals.get, False, devs)
    by = {it["key"]: it for p in pages for it in p["items"]}
    res["pages"] = [p["name"] for p in pages] == ["Panel", "Place in VR", "Hands & touch", "Alerts", "Voice & sound",
                                                   "Desktop & phone", "App"]
    res["a choice: its texts as the panel shows them"] = by["theme"]["text"] == "CRUSADER" and \
        {"v": "sound", "t": "GLOW + VOICE"} in by["al_hits"]["choices"]
    res["VR settings marked, the ones SteamVR must run for greyed"] = by["anchor"].get("note") and \
        by["autostart"].get("off") and not by["theme"].get("note")
    res["OVERLAY KEY: shown, set on the panel"] = by["desk_key"]["text"] == "MOUSE 4" and "SET > OVERLAY KEY" in by["desk_key"]["off"]
    so = by["sound_out"]
    res["SOUND OUTPUT: Windows' default, the outputs, a chosen one not there now"] = so["kind"] == "device" and \
        [c["v"] for c in so["choices"]] == ["", devs[0], devs[1], "Old USB"] and so["text"].endswith("(NOT CONNECTED NOW)")
    chk = settings.window_check
    res["a change as a SET key: = value, or a step"] = chk("al_hits", "sound") == ("al_hits", ("=", "sound")) and \
        chk("click", False) == ("click", ("=", False)) and chk("opacity", step=-1) == ("opacity", -1) and \
        chk("ctl_off_s", 60) == ("ctl_off_s", ("=", 60)) and chk("sound_out", devs[1], devices=devs) == ("sound_out", ("=", devs[1]))
    bad = 0
    for args in (("al_hits", "loud"), ("click", 1), ("opacity", None, 2), ("restart", True), ("desk_key", "x"),
                 ("side_pages", True), ("sound_out", "Not here"), ("nope", 1)):
        try:
            chk(*args, devices=devs, now="Old USB")
        except ValueError:
            bad += 1
    res["anything else: refused"] = bad == 8
    res["VOLUME: a slider 0 to 100 %"] = by["volume"]["kind"] == "range" and by["volume"]["value"] == 100 and \
        chk("volume", 70) == ("volume", ("=", 70))
    vbad = 0
    for v in (101, -5, "70", True, 7.5):
        try:
            chk("volume", v)
        except ValueError:
            vbad += 1
    res["VOLUME: only 0 to 100"] = vbad == 5
    half = [[np.full(100, 0.5, np.float32), 0, 1.0]]
    res["VOLUME in the mixer"] = abs(int(mixer.mix(half, 100, 0.5).max()) - 8191) <= 2

    class Prov:
        now = staticmethod(vals.get)
        devices = staticmethod(lambda: devs)
        describe = staticmethod(lambda: {"vr": False, "pages": pages})
    home = tempfile.mkdtemp()
    cz = customize.Customize(home, LOG.append, M.VERSION, lambda: {"kind": "layout", "name": "HandDeck", "data": {}}, Prov())
    cz.start()

    def call(path, body=None):
        r = urllib.request.Request("http://127.0.0.1:%d%s" % (cz.port, path), data=None if body is None else
                                   _json.dumps(body).encode(), headers={"Content-Type": "application/json",
                                                                       "X-HandDeck-Token": cz.token})
        try:
            with urllib.request.urlopen(r, timeout=5) as f:
                return f.status, _json.loads(f.read())
        except urllib.error.HTTPError as e:
            return e.code, {}
    st, j = call("/api/settings")
    res["the window reads them"] = st == 200 and len(j["pages"]) == 7
    st, _j = call("/api/setting", {"key": "al_missile", "value": "light"})
    res["a change goes to HandDeck's main loop"] = st == 200 and cz.take_apply() == ("setting", ("al_missile", ("=", "light")))
    st, _j = call("/api/setting", {"key": "sound_out", "value": devs[0]})
    res["SOUND OUTPUT too"] = st == 200 and cz.take_apply() == ("setting", ("sound_out", ("=", devs[0])))
    st, _j = call("/api/sound_test", {})
    res["TEST"] = st == 200 and cz.take_apply() == ("sound_test", None)
    res["a wrong one: 400, nothing for HandDeck"] = call("/api/setting", {"key": "voice", "value": "robot"})[0] == 400 and \
        cz.take_apply() is None
    cz.server.shutdown()
    cz.server.server_close()
    page = open(os.path.join(os.path.dirname(HERE), "app", "handdeck", "editor", "index.html"), encoding="utf-8").read()
    res["the window: KEYS and SETTINGS"] = 'id="vtabs"' in page and 'id="setView"' in page and 'api("settings")' in page \
        and 'api("sound_test",{})' in page
    # the mixer: a chosen output, and ONE AT A TIME through it
    m = mixer.Mixer(LOG.append)
    m.ok, m._thread = True, threading.current_thread()          # no wave output here: only what play() decides
    m.samples = {"voice": np.zeros(4000, np.float32), "beep": np.zeros(4000, np.float32)}
    m.set_device("Headphones (Steam Frame)")
    res["SOUND OUTPUT set: opened again on it"] = m.device == "Headphones (Steam Frame)" and m._device_new
    one = m.play("voice", 80, one=True) and not m.play("beep", 40, one=True) and m.play("beep", 90, one=True)
    res["ONE AT A TIME: the more important one"] = one and [v[3] for v in m.voices] == ["beep"]
    res["Windows' outputs: a list (none outside Windows)"] = isinstance(mixer.devices(), list) and \
        (sys.platform == "win32" or mixer.devices() == [])
    res["config.ini: sound_output (Windows' default) and volume 100"] = M.DEFAULTS.count("sound_output =") == 1 and \
        M.DEFAULTS.count("volume = 100") == 1
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(72, "the desktop window (Windows): over the game without taking its focus, clicks come through")
def _():
    if os.name != "nt":
        return True, "Windows only: not run here"
    import ctypes
    from handdeck import desk as DK
    from PIL import Image
    res = {}
    u = ctypes.windll.user32
    u.GetWindowLongW.restype = ctypes.c_long
    d = DK.DeskPanel(LOG.append)
    d.start()
    res["window made"] = bool(d.hwnd) and d.ok
    d.configure("window", 1.0, 100, 120, 1.0)
    d.picture(Image.new("RGBA", (200, 150), (30, 80, 70, 255)))
    time.sleep(0.5)
    res["shown"] = bool(u.IsWindowVisible(d.hwnd))
    ex = u.GetWindowLongW(d.hwnd, -20)
    res["layered, never takes the focus, not in the taskbar"] = bool(ex & DK.WS_EX_LAYERED) and bool(ex & DK.WS_EX_NOACTIVATE) \
        and bool(ex & DK.WS_EX_TOOLWINDOW)
    res["a click doesn't activate it"] = u.SendMessageW(d.hwnd, DK.WM_MOUSEACTIVATE, 0, 0) == DK.MA_NOACTIVATE
    lp = (40 << 16) | 50
    u.SendMessageW(d.hwnd, DK.WM_LBUTTONDOWN, 1, lp)
    u.SendMessageW(d.hwnd, DK.WM_LBUTTONUP, 0, lp)
    ev = [e for e in d.events() if e[0] in ("down", "up")]
    res["clicks come through in panel pixels (%s)" % ev] = ev == [("down", 50.0, 40.0), ("up", 50.0, 40.0)]
    d.configure("overlay", 2.0, 100, 120, 1.0)
    d.set_shown(True)
    time.sleep(0.5)
    ex = u.GetWindowLongW(d.hwnd, -20)
    res["OVER THE GAME: topmost"] = bool(ex & DK.WS_EX_TOPMOST) and bool(u.IsWindowVisible(d.hwnd))
    u.SendMessageW(d.hwnd, DK.WM_LBUTTONDOWN, 1, lp)
    u.SendMessageW(d.hwnd, DK.WM_LBUTTONUP, 0, lp)
    ev = [e for e in d.events() if e[0] == "down"]
    res["twice the size: the same key under the mouse"] = ev == [("down", 25.0, 20.0)]
    d.set_shown(False)
    time.sleep(0.3)
    res["hidden again"] = not u.IsWindowVisible(d.hwnd)
    d.close()
    from handdeck import inputs as I
    inp = I.Inputs(LOG.append)
    inp.start()
    time.sleep(0.5)
    inp.bind("x", "key:F24")
    inp.learn("y")
    time.sleep(0.3)
    inp.cancel_learn()
    time.sleep(0.2)
    res["inputs: reads in the background (game controllers: %s)" % (", ".join(inp.devices.values()) or "none")] = inp.ok
    inp.close()
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(73, "without SteamVR: HandDeck runs on the desktop (never starting SteamVR) and closes cleanly (Windows)")
def _():
    if os.name != "nt":
        return True, "Windows only: not run here"
    import subprocess
    home = os.path.dirname(os.path.dirname(M.__file__))
    home = os.path.dirname(home)
    logp = os.path.join(home, "HandDeck_log.txt")
    size0 = os.path.getsize(logp) if os.path.exists(logp) else 0
    main_py = os.path.join(os.path.dirname(M.__file__), "main.py")
    p = subprocess.Popen([sys.executable, main_py, "--demo"], cwd=home)
    text = ""
    t0 = time.time()
    while time.time() - t0 < 40 and "runs without VR" not in text:
        time.sleep(1)
        try:
            with open(logp, encoding="utf-8", errors="replace") as f:
                f.seek(size0)
                text = f.read()
        except OSError:
            pass
    res = {"it says it runs without VR": "runs without VR" in text,
           # OpenVR is never called while SteamVR isn't running (an overlay app's start would start SteamVR)
           "SteamVR not started: not even asked": "SteamVR is not running: HandDeck runs without VR" in text
           and "SteamVR is not ready" not in text}
    time.sleep(3)
    subprocess.call([sys.executable, main_py, "--stop"], cwd=home, timeout=30)
    try:
        p.wait(20)
    except subprocess.TimeoutExpired:
        p.kill()
    with open(logp, encoding="utf-8", errors="replace") as f:
        f.seek(size0)
        text = f.read()
    res["closed by STOP HANDDECK"] = "closed by STOP HANDDECK" in text and p.returncode is not None
    res["no errors"] = "Traceback" not in text and "desktop panel: no window" not in text
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad) + " | " + text[-600:].replace("\n", " / ")

@test(76, "1.0.1: HandDeck started long before the game links within 2 s of the game opening its port (1.0.0 waited up "
            "to 2 minutes: the 30.12. video), every failed connection closed")
def _():
    import socket as so
    from handdeck import telemetry as T, mock_game as MG
    res = {}
    s0 = so.socket()
    s0.bind(("127.0.0.1", 0))
    port = s0.getsockname()[1]
    s0.close()
    tele = T.Telemetry("127.0.0.1:%d" % port, "demo", LOG.append)
    time.sleep(12)                                   # the game loads (1.0.0 was waiting 4 s and more by now)
    res["no game while the port is closed"] = tele.status == "no game"
    t0 = time.time()
    mg = MG.MockGame(port=port)
    while tele.status != "streaming" and time.time() - t0 < 15:
        time.sleep(0.05)
    dt = time.time() - t0
    res["linked %.1f s after the game opened its port" % dt] = tele.status == "streaming" and dt < 2.0
    res["a fresh connection each time (no backoff left over)"] = ("grpc.use_local_subchannel_pool", 1) in T.CHANNEL_OPTIONS \
        and ("grpc.max_reconnect_backoff_ms", 2000) in T.CHANNEL_OPTIONS
    src = open(T.__file__, encoding="utf-8").read()
    res["failed channels are closed"] = "chan.close()" in src.split("def _run", 1)[1].split("def fire", 1)[0]
    mg.server.stop(0)
    t0 = time.time()
    while tele.status == "streaming" and time.time() - t0 < 10:
        time.sleep(0.05)
    res["the game closing is seen"] = tele.status == "no game"
    mg2 = MG.MockGame(port=port)
    t0 = time.time()
    while tele.status != "streaming" and time.time() - t0 < 10:
        time.sleep(0.05)
    res["and the next start of the game links again (%.1f s)" % (time.time() - t0)] = tele.status == "streaming" and \
        time.time() - t0 < 3.0
    tele.stop()
    mg2.server.stop(0)
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok: " + "; ".join(k for k in res if "s after" in k or "(" in k) if not bad else "failed: " + ", ".join(bad)


@test(77, "1.0.1: PHONE key (next to SET): the code at once, also when it turns PHONE / TABLET on and the server is still "
            "opening (1.0.0 showed nothing then); a phone that pairs closes it (PHONE CONNECTED); the stream says 'beat' "
            "while the panel stands still (1.0.0's comment line made the phone show RECONNECTING)")
def _():
    import socket as so
    from handdeck import phone as P, panel, model
    res = {}
    ex, pressed, saved, said, cfg = _extras()
    cfg["phone_code"] = "ABCDEFGH"
    slow = _FakeBox()
    slow.url = ""                                    # still opening
    slow.pairs = 0
    ex.phone = slow
    ex.show_code()
    res["nothing yet while the server opens"] = "phone_qr" not in ex.deck.ui
    ex.service(200.0)
    slow.url = "http://192.168.1.9:8642/"
    slow.pair_url = lambda: "http://192.168.1.9:8642/#ABCDEFGH"
    ex.service(200.2)
    qr = ex.deck.ui.get("phone_qr")
    res["the code as soon as it listens, the QR has the code in it"] = bool(qr) and qr["url"].endswith("#ABCDEFGH") and \
        qr["code"] == "ABCD-EFGH"
    slow.pairs = 1
    ex.service(200.4)
    res["a paired phone closes it: PHONE CONNECTED"] = "phone_qr" not in ex.deck.ui and "PHONE CONNECTED" in said
    model.set_style("handdeck")
    L = panel.relayout()
    ph = L.tabs["PHONE"]
    from handdeck import main as M
    import types
    deck = M.Deck({"locked": False, "hold_s": 0.5, "click": False}, types.SimpleNamespace(frame=None, allowed=None,
                                                                                            status="no game"))
    asked = []
    deck.on_phone = lambda: asked.append(1)
    deck.press(("tab", "PHONE"), False)
    res["the PHONE tab asks for the code"] = asked == [1]
    deck.ui["phone_qr"] = {"url": "x", "addr": "x", "code": "x", "until": 1e12}
    deck.press(("tab", "PHONE"), False)
    res["a second tap closes it"] = "phone_qr" not in deck.ui and asked == [1]
    # the stream: 'beat' events while the picture stands still
    s0 = so.socket()
    s0.bind(("127.0.0.1", 0))
    port = s0.getsockname()[1]
    s0.close()
    pp = P.Phone(LOG.append, "ABCDEFGH", port, "1.0.1")
    pp.start()
    for _ in range(100):
        if pp._srv:
            break
        time.sleep(0.05)
    import http.client
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request("POST", "/pair", body=json.dumps({"code": "ABCDEFGH"}).encode(),
              headers={"Host": "127.0.0.1:%d" % port, "Content-Type": "application/json"})
    r = c.getresponse()
    ck = (r.getheader("Set-Cookie") or "").split(";")[0]
    r.read()
    c.close()
    res["pairing counts (for PHONE CONNECTED)"] = pp.pairs == 1
    from PIL import Image
    pp.picture(Image.new("RGBA", (20, 10), (1, 2, 3, 255)))
    src = open(P.__file__, encoding="utf-8").read()
    res["'beat' every 10 s instead of a comment line, retry after 1 s"] = "event: beat" in src and "cond.wait(10)" in src \
        and "retry: 1000" in src and ": still here" not in src
    cs = so.create_connection(("127.0.0.1", port), timeout=5)
    cs.sendall(("GET /events HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nCookie: %s\r\n\r\n" % (port, ck)).encode())
    buf = b""
    t0 = time.time()
    while b"event: pic" not in buf and time.time() - t0 < 3:
        buf += cs.recv(4096)
    cs.close()
    res["the picture at once on (re)connect"] = b"retry: 1000" in buf and b"event: pic" in buf
    page = open(os.path.join(os.path.dirname(P.__file__), "phone", "index.html"), encoding="utf-8").read()
    res["the page listens for 'beat' and shows RECONNECTING only after 2 s"] = "addEventListener('beat'" in page and \
        "2000" in page.split("function offline", 1)[1][:300]
    pp.stop()
    img = panel.render({"page": "PILOT", "values": {}, "phone_qr": {"url": "http://192.168.1.9:8642/#ABCDEFGH",
                        "addr": "http://192.168.1.9:8642/", "code": "ABCD-EFGH"}}, None, set(), "no game")
    res["the QR overlay draws"] = img is not None
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(78, "1.0.1: the logo left of HANDDECK in the header; the 29.12. video fixes: no SHLD FRONT when the shields go "
            "off or all sides drop together, POWER follows the power plant, H2 FUEL says OFF with the engines off")
def _():
    from handdeck import panel, model, values, alerts
    from handdeck import mock_game as MG
    res = {}
    lg = panel.logo(panel.LOGO_PX)
    res["the logo is there"] = lg is not None and lg.size == (panel.LOGO_PX, panel.LOGO_PX)
    model.set_style("handdeck")
    panel.relayout()
    img = panel.render({"page": "PILOT", "values": {}}, None, set(), "no game")
    px = img.getpixel((panel.PAD + panel.LOGO_PX // 2, panel.PAD + 1 + panel.LOGO_PX // 2))
    res["drawn at the top left"] = px[3] == 255 and px[:3] != panel.BG[:3]
    mg = MG.MockGame(port=0)
    fr = mg._frame(1)
    p = fr.vehicle.state.power
    for k in ("powerplants", "engines", "weapons", "coolers", "life_support", "gravity_generators", "sensors",
              "shield_generators", "shield_emitters"):
        setattr(p, k, True)
    p.weapons = False
    res["POWER: ON with the power plant on, one system off"] = model.read_state(fr, model.F["pwr_all"]) == model.ON
    p.powerplants = False
    res["POWER: OFF with the power plant off"] = model.read_state(fr, model.F["pwr_all"]) == model.OFF
    p.powerplants = True
    p.engines = False
    res["H2 FUEL: OFF with the engines off"] = values.raw(fr, "h2_fuel") == "OFF" and \
        values.text("h2_fuel", values.raw(fr, "h2_fuel")) == "OFF" and values.level("h2_fuel", "OFF") == "none" and \
        model.info_view(fr)["h2"][1] == "OFF"
    p.engines = True
    res["H2 FUEL: a number with the engines on"] = values.raw(fr, "h2_fuel") != "OFF"
    mg.server.stop(0)
    # shields: all four sides falling together = shields going down, not a hit from the front
    al = alerts.Alerts({}, LOG.append)

    def frame(faces, gens=True):
        f = mg._frame(1)
        f.actor.state.locomotion = [v.number for v in type(f.actor.state).DESCRIPTOR.fields_by_name["locomotion"]
                                    .enum_type.values if v.name.endswith("SEATED")][0]
        del f.vehicle.state.shields.faces[:]
        f.vehicle.state.shields.faces.extend(faces)
        pw = f.vehicle.state.power
        pw.shield_generators = pw.shield_emitters = gens
        return f
    t = 1000.0
    al._hits(frame([1.0, 1.0, 1.0, 1.0]), t)
    al._hits(frame([0.8, 0.8, 0.8, 0.8]), t + 0.3)
    res["all sides together: no HIT"] = "hit" not in al.ext
    al.shield_hist = []
    al._hits(frame([1.0, 1.0, 1.0, 1.0], gens=False), t + 5)
    al._hits(frame([0.5, 0.6, 0.6, 0.6], gens=False), t + 5.3)
    res["shields switched off: no HIT"] = "hit" not in al.ext
    al.shield_hist = []
    al._hits(frame([1.0, 1.0, 1.0, 1.0]), t + 10)
    al._hits(frame([0.8, 1.0, 1.0, 1.0]), t + 10.3)
    res["one side dropping: HIT from that side"] = "hit" in al.ext and al.hit_side == "front"
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(79, "1.0.1: after RESTART (panel or tray) and after an update the desktop panel comes back (1.0.0 kept it hidden: "
            "it looked as if HandDeck had gone); SteamVR is asked as a background app first (that can't start it); "
            "SteamVR closing: back to the desktop when you started HandDeck yourself")
def _():
    from handdeck import main as M, vr as V
    res = {}
    src = open(M.__file__, encoding="utf-8").read()
    on = src.split("def desk_mode_on", 1)[1].split("    vr = None", 1)[0]
    res["the panel is shown after a restart too"] = "if cfg[\"desk_mode\"] == \"overlay\" and not args.winstart:" in on \
        and "HANDDECK RESTARTED" in on
    loop = src.split("while vr is None:", 1)[1].split("except AlreadyRunning", 1)[0]
    res["background probe before the overlay start (not when SteamVR started us)"] = \
        loop.index("vr_probe()") < loop.index("vr = VR(cfg, log)") and "if not args.steamvr:" in loop
    vsrc = open(V.__file__, encoding="utf-8").read()
    res["the probe is a background app"] = "openvr.init(openvr.VRApplication_Background)" in vsrc.split("def probe", 1)[1][:600]
    res["the process list failing never means 'running'"] = \
        "return False                  # can't tell" in src.split("def steamvr_running", 1)[1][:1200]
    fin = src.split("back = state.get(\"steamvr_gone\")", 1)[1][:900]
    res["SteamVR closing: a new HandDeck without VR (started by hand), not when SteamVR started it"] = \
        "not args.steamvr" in fin and "--after-vr" in fin
    res["--after-vr waits until SteamVR has gone"] = "if args.after_vr:" in src and "steamvr_running()" in \
        src.split("if args.after_vr:", 1)[1][:400]
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(80, "1.0.1: the overlay key works only with Star Citizen in front (MOUSE 4 is BACK in a browser); the panel goes "
            "away when you switch to another program and comes back with the game; START WITH WINDOWS (one value in "
            "HKCU Run, off at first, the uninstaller takes it away)")
def _():
    from handdeck import desktop as D, winstart as WS, settings as S
    res = {}
    ex, pressed, saved, said, cfg = _extras()
    ex.apply()
    front = {"exe": "chrome.exe"}
    ex.front = lambda: front["exe"]
    ex.inp.q = [("down", "overlay")]
    ex.service(300.0)
    res["browser in front: MOUSE 4 does nothing"] = ("shown", True) not in ex.desk.calls
    front["exe"] = D.GAME_EXE
    ex.inp.q = [("up", "overlay"), ("down", "overlay")]
    ex.service(301.0)
    res["the game in front: it opens the panel"] = ex.desk.calls[-1] == ("shown", True) and ex.desk.shown
    front["exe"] = "chrome.exe"
    ex.service(302.0)
    res["switch to the browser: the panel goes away"] = ex.desk.calls[-1] == ("shown", False)
    front["exe"] = ""
    ex.service(303.0)
    res["HandDeck's own window (tray menu) changes nothing"] = ex.desk.calls[-1] == ("shown", False)
    front["exe"] = D.GAME_EXE
    ex.service(304.0)
    res["back to the game: the panel comes back"] = ex.desk.calls[-1] == ("shown", True)
    ex.inp.q = [("up", "overlay"), ("down", "overlay")]
    ex.service(305.0)
    front["exe"] = "explorer.exe"
    ex.service(306.0)
    front["exe"] = D.GAME_EXE
    ex.service(307.0)
    res["closed with the key: it stays closed after a switch"] = ex.desk.calls[-1] == ("shown", False)
    front["exe"] = "explorer.exe"
    ex.service(308.0)
    ex.desk.set_shown(True)                    # the tray icon shows it while another program is in front
    ex.service(308.5)
    front["exe"] = "notepad.exe"
    ex.service(309.0)
    res["shown from the tray over another program: it stays"] = ex.desk.shown
    ex.demo = True
    front["exe"] = "chrome.exe"
    ex.desk.set_shown(False)
    ex.inp.q = [("down", "overlay")]
    ex.service(310.0)
    res["the demo: the key works everywhere"] = ex.desk.shown
    res["unknown front (not Windows): the key works"] = D.foreground_exe() is None if sys.platform != "win32" else \
        isinstance(D.foreground_exe(), (str, type(None)))
    res["START WITH WINDOWS in SET and CUSTOMIZE > App, hold to change"] = "win_start" in S.BY_KEY and \
        "win_start" in dict(S.WINDOW_GROUPS)["App"] and "win_start" in S.HOLD_KEYS and "win_start" not in S.VR_ONLY
    cmd = WS.command()
    res["the command starts this copy quietly"] = cmd.endswith("--winstart") and WS.ours(cmd) and not WS.ours(
        '"C:\\Other\\py\\HandDeck.exe" "C:\\Other\\app\\handdeck\\main.py" --winstart')
    if sys.platform == "win32":
        keep = WS.current()
        try:
            res["on: the value is there"] = WS.apply(True) and WS.current() == cmd
            WS.sync(False)
            res["off: it is gone"] = WS.current() is None
        finally:
            if keep:
                import winreg
                with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, WS.RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
                    winreg.SetValueEx(k, WS.NAME, 0, winreg.REG_SZ, keep)
    from handdeck import main as M
    src = open(M.__file__, encoding="utf-8").read()
    res["the uninstaller (--stop --force) takes it away"] = "winstart.ours(winstart.current())" in \
        src.split("if args.stop:", 1)[1][:1500]
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(81, "1.0.1: the phone's screen stays on (a silent second of video played over and over; the browser's wake lock "
            "needs https); HandDeck.exe in the setup (Windows says HandDeck, not Python)")
def _():
    import socket as so
    import http.client
    from handdeck import phone as P, panel
    res = {}
    here = os.path.dirname(P.__file__)
    page = open(os.path.join(here, "phone", "index.html"), encoding="utf-8").read()
    res["the page keeps the screen on from the first touch"] = "function keepAwake" in page and \
        "addEventListener('pointerdown', keepAwake" in page and "/awake.webm" in page and "/awake.mp4" in page
    s0 = so.socket()
    s0.bind(("127.0.0.1", 0))
    port = s0.getsockname()[1]
    s0.close()
    pp = P.Phone(LOG.append, "ABCDEFGH", port, "1.0.1")
    pp.start()
    for _ in range(100):
        if pp._srv:
            break
        time.sleep(0.05)
    for name, ctype in (("awake.webm", "video/webm"), ("awake.mp4", "video/mp4")):
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        c.request("GET", "/" + name, headers={"Host": "127.0.0.1:%d" % port})
        r = c.getresponse()
        data = r.read()
        c.close()
        res["%s served (%d bytes)" % (name, len(data))] = r.status == 200 and r.getheader("Content-Type") == ctype \
            and 200 < len(data) < 20000
    pp.stop()
    res["the QR screen names the program Windows asks about"] = panel.APP_EXE_NAME in ("HANDDECK", "PYTHON")
    repo = os.path.dirname(os.path.dirname(HERE)) if False else None
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(82, "1.0.2: main() never makes a module-level import a local name (1.0.1 imported winstart inside main() and "
            "stopped at every start with UnboundLocalError)")
def _():
    import ast
    from handdeck import main as M
    src = open(M.__file__, encoding="utf-8").read()
    top = set()
    for node in ast.parse(src).body:
        if isinstance(node, ast.Import):
            top.update((a.asname or a.name).split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            top.update(a.asname or a.name for a in node.names)
    c = M.main.__code__
    local = set(c.co_varnames) | set(c.co_cellvars)
    shadowed = sorted((top & local) - {"configparser"})     # configparser: imported right before its one use
    return not shadowed, "module names made local in main(): %s" % (shadowed or "none")


@test(83, "1.0.3 / 1.0.4: a crash says so on the screen (1.0.1 closed without a word); the phone page loads itself again "
            "when HandDeck was updated (an old page kept the screen from staying on)")
def _():
    from handdeck import main as M, phone as P
    res = {}
    src = open(M.__file__, encoding="utf-8").read()
    hook = src.split("def _hook(t, v, tb):", 1)[1][:300]
    res["the error hook shows the message"] = "crash_message(t, v)" in hook
    cm = src.split("def crash_message", 1)[1][:1400]
    res["... on Windows, with the log and the previous version"] = "MessageBoxW" in cm and "HandDeck_log.txt" in cm and \
        "releases" in cm and "KeyboardInterrupt" in cm
    if sys.platform == "win32":
        # the real message box would wait for a click that never comes on the build machine: the test catches it
        import ctypes
        u32 = ctypes.windll.user32
        real, seen = u32.MessageBoxW, []
        u32.MessageBoxW = lambda *a: seen.append(a) or 1
        try:
            M.crash_message(ValueError, ValueError("x"))
            M.crash_message(KeyboardInterrupt, KeyboardInterrupt())
        finally:
            u32.MessageBoxW = real
        res["Windows: one message, with the error and the version"] = len(seen) == 1 and \
            "ValueError: x" in seen[0][1] and M.VERSION in seen[0][1]
    else:
        M.crash_message(ValueError, ValueError("x"))       # not Windows: nothing happens, nothing breaks
    psrc = open(P.__file__, encoding="utf-8").read()
    res["/status says the version"] = '"v": self.app.version' in psrc
    page = open(os.path.join(os.path.dirname(P.__file__), "phone", "index.html"), encoding="utf-8").read()
    res["the page reloads on another version"] = "function sameVersion" in page and "location.reload()" in page and \
        "versionCheck();" in page
    bad = [k for k, val in res.items() if not val]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


# --- 1.0.4: STREAM DECK ICON PACKS and PLUGINS on HandDeck's keys ------------------------------------------------
FIX = os.path.join(HERE, "fixtures")


def _make_pack(base, pid="com.handdeck.testpack", bad_member=None):
    """A small icon pack (PNG, SVG, an animated GIF), zipped as a .streamDeckIconPack, for the tests."""
    import io
    import zipfile
    from PIL import Image, ImageDraw
    files = {}

    def png(im):
        b = io.BytesIO()
        im.save(b, "PNG")
        return b.getvalue()
    files["icons/rec.png"] = png(Image.new("RGBA", (144, 144), (200, 30, 30, 255)))
    files["icons/star.svg"] = (b'<svg xmlns="http://www.w3.org/2000/svg" width="144" height="144"><rect width="144" '
                               b'height="144" fill="#222"/><circle cx="72" cy="72" r="50" fill="#fc3"/></svg>')
    frames = []
    for k in range(4):
        im = Image.new("RGB", (144, 144), (20, 20, 20))
        ImageDraw.Draw(im).ellipse((60 - 10 * k, 60 - 10 * k, 84 + 10 * k, 84 + 10 * k), outline=(255, 80, 80), width=6)
        frames.append(im)
    gb = io.BytesIO()
    frames[0].save(gb, "GIF", save_all=True, append_images=frames[1:], duration=100, loop=0)
    files["icons/pulse.gif"] = gb.getvalue()
    files["icons/pulse.png"] = png(frames[0])
    files["icons.json"] = json.dumps([{"path": "rec.png", "name": "Rec", "tags": ["stream"]},
                                      {"path": "star.svg", "name": "Star", "tags": ["star"]},
                                      {"path": "pulse.gif", "name": "Pulse", "tags": ["anim"]}]).encode()
    files["manifest.json"] = json.dumps({"Name": "Test Icons", "Version": "1.0", "Author": "bench",
                                         "Icon": "icon.png", "License": "license.txt"}).encode()
    files["icon.png"] = png(Image.new("RGBA", (72, 72), (250, 200, 50, 255)))
    files["license.txt"] = b"Test licence."
    path = os.path.join(base, pid + ".streamDeckIconPack")
    with zipfile.ZipFile(path, "w") as z:
        for n, data in files.items():
            z.writestr(pid + ".sdIconPack/" + n, data)
        if bad_member:
            z.writestr(bad_member, b"x")
    return path


@test(84, "1.0.4: ICON PACKS: a .streamDeckIconPack is added safely and the Stream Deck app's packs are read where "
          "they are; their PNG, SVG and animated GIF icons go on keys ('pack:<id>/<file>'), the GIF moves")
def _():
    from handdeck import iconpacks, icons, sdimage
    res = {}
    home = tempfile.mkdtemp(prefix="hd-packs-")
    old_app = os.environ.get("APPDATA")
    os.environ["APPDATA"] = os.path.join(home, "appdata")
    try:
        app = os.path.join(home, "appdata", "Elgato", "StreamDeck", "IconPacks")
        os.makedirs(app)
        import zipfile
        with zipfile.ZipFile(_make_pack(home, "com.app.pack")) as z:
            z.extractall(app)                              # as the Stream Deck app keeps a pack
        pid = iconpacks.import_file(home, _make_pack(home), lambda m: None)
        res["added to HandDeck's own packs"] = pid == "com.handdeck.testpack" and \
            os.path.isdir(os.path.join(home, "iconpacks", pid + ".sdIconPack"))
        try:
            iconpacks.import_file(home, _make_pack(home, "com.evil.pack", bad_member="../../evil.txt"), lambda m: None)
            res["a file that would unpack outside is refused"] = False
        except ValueError:
            res["a file that would unpack outside is refused"] = not os.path.exists(os.path.join(home, "evil.txt"))
        ps = {p["id"]: p for p in iconpacks.packs(home)}
        res["both packs listed, with where they are"] = ps.get(pid, {}).get("where") == "own" and \
            ps.get("com.app.pack", {}).get("where") == "app" and ps[pid]["count"] == 3 and ps[pid]["has_license"]
        ic = {x["path"]: x for x in iconpacks.icons(home, pid)}
        res["icons with names, tags, animated"] = set(ic) == {"rec.png", "star.svg", "pulse.gif"} and \
            ic["pulse.gif"]["animated"] and ic["rec.png"]["tags"] == ["stream"]
        res["a path out of the pack is never a picture"] = iconpacks.resolve(home, "pack:%s/../manifest.json" % pid) is None \
            and iconpacks.resolve(home, "pack:../x/y.png") is None
        icons.HOME = home
        rec = icons.get("pack:%s/rec.png" % pid, 58, (255, 255, 255, 255))
        res["a PNG icon on a key"] = rec is not None and rec.size == (58, 58) and rec.getpixel((29, 29))[0] > 150
        try:
            import resvg_py  # noqa: F401
            star = icons.get("pack:%s/star.svg" % pid, 58, (255, 255, 255, 255))
            res["an SVG icon on a key"] = star is not None and star.getpixel((29, 29))[0] > 200
        except ImportError:
            res["an SVG icon on a key (resvg missing: skipped)"] = True
        g = "pack:%s/pulse.gif" % pid
        res["the GIF moves (its frames by time)"] = icons.animated(g) and not icons.animated("pack:%s/rec.png" % pid) and \
            [icons.frame_no(g, t) for t in (0.0, 0.11, 0.21, 0.31, 0.41)] == [0, 1, 2, 3, 0]
        res["the app's pack still the app's (remove refuses)"] = False
        try:
            iconpacks.remove(home, "com.app.pack", lambda m: None)
        except ValueError:
            res["the app's pack still the app's (remove refuses)"] = os.path.isdir(os.path.join(app, "com.app.pack.sdIconPack"))
        iconpacks.remove(home, pid, lambda m: None)
        res["HandDeck's own pack removed"] = not os.path.exists(os.path.join(home, "iconpacks", pid + ".sdIconPack"))
        d = sdimage.from_data_url("data:image/svg+xml;charset=utf8,%3Csvg%20xmlns%3D%22http%3A%2F%2Fwww.w3.org%2F2000%2Fsvg"
                                  "%22%20width%3D%2272%22%20height%3D%2272%22%3E%3Crect%20width%3D%2272%22%20height%3D%2272"
                                  "%22%20fill%3D%22%2300ff00%22%2F%3E%3C%2Fsvg%3E")
        try:
            import resvg_py  # noqa: F401,F811
            res["a plugin's SVG data URL becomes a picture"] = d is not None and d.frames[0].getpixel((70, 70))[1] > 200
        except ImportError:
            pass
        res["junk is no picture (never an error)"] = sdimage.from_data_url("data:image/png;base64,AAAA") is None and \
            sdimage.from_data_url("nonsense") is None and sdimage.from_bytes(b"<svg") is None
    finally:
        icons.HOME = None
        if old_app is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = old_app
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(85, "1.0.4: PLUGINS: a plugin's manifest is read as the Stream Deck app reads it (Node.js or a program, its keys, "
          "its states and settings page); what can't run says why; one that presses keys for you is flagged")
def _():
    from handdeck import sdplugins as S
    res = {}
    base = tempfile.mkdtemp(prefix="hd-man-")

    def mk(name, man, files=("bin/plugin.js",)):
        d = os.path.join(base, name + ".sdPlugin")
        os.makedirs(d)
        for f in files:
            os.makedirs(os.path.dirname(os.path.join(d, f)), exist_ok=True)
            open(os.path.join(d, f), "w").write("x")
        json.dump(man, open(os.path.join(d, "manifest.json"), "w"))
        return d
    m = S.Manifest(os.path.join(FIX, "com.handdeck.test.sdPlugin"))
    c = m.actions.get("com.handdeck.test.counter")
    t = m.actions.get("com.handdeck.test.toggle")
    res["the test plugin: Node.js 24, two keys, its settings page"] = m.kind == "node" and m.node == "24" and \
        m.uuid == "com.handdeck.test" and c and t and c.pi == "ui/settings.html" and m.problem() is None
    res["two states turn over by themselves"] = t.auto_states and not c.auto_states and c.states[0].align == "middle"
    res["it watches an app (applicationDidLaunch)"] = m.monitor == ["notepad.exe"]
    mac = S.Manifest(mk("com.x.mac", {"Name": "Mac", "CodePath": "bin/plugin.js", "OS": [{"Platform": "mac"}],
                                      "Actions": [{"UUID": "com.x.mac.a", "States": [{}]}]}))
    html = S.Manifest(mk("com.x.html", {"Name": "Old", "CodePath": "index.html", "Actions": []}, ("index.html",)))
    gone = S.Manifest(mk("com.x.gone", {"Name": "Gone", "CodePath": "bin/missing.js", "Actions": []}, ()))
    exe = S.Manifest(mk("com.x.exe", {"Name": "Exe", "CodePathWin": "p.exe", "CodePath": "p", "Actions": []}, ("p.exe",)))
    res["what can't run says why"] = "Mac" in (mac.problem() or "") and "missing" in (gone.problem() or "") and \
        exe.kind == "exe"
    res["an older web-page plugin runs (in Edge)"] = html.kind == "html" and html.problem() is None
    risky = S.Manifest(mk("com.x.keys", {"Name": "Super Macro", "CodePath": "bin/plugin.js",
                                         "Actions": [{"UUID": "com.x.keys.hotkey", "Name": "Hotkey", "States": [{}]}]}))
    res["a plugin that presses keys is flagged; the test plugin isn't"] = risky.risky and not m.risky
    dial = S.Manifest(mk("com.x.dial", {"Name": "Dial", "CodePath": "bin/plugin.js",
                                        "Actions": [{"UUID": "com.x.dial.d", "Controllers": ["Encoder"], "States": [{}]}]}))
    res["a dial-only action is no key here"] = not dial.actions["com.x.dial.d"].keypad
    try:
        S.Manifest(mk("bad id", {"UUID": "../evil", "Actions": []}))
        res["a bad plugin id is refused"] = False
    except ValueError:
        res["a bad plugin id is refused"] = True
    res["a file of the plugin never leaves its folder"] = m.file("../../etc/passwd") is None and \
        m.file("imgs/counter.png") is not None
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(86, "1.0.4: PLUGINS: the WebSocket the plugins talk on: this PC only, a web page from elsewhere is refused, "
          "messages of any size and in parts, pings answered")
def _():
    import base64
    import socket
    import struct
    from handdeck import wsock
    res = {}
    got, closed = [], []
    srv = wsock.Server(lambda c, m: (got.append(m), c.send("echo:" + m[:20])), lambda c: closed.append(c),
                       lambda o: o in (None, "http://127.0.0.1:1"))
    port = srv.start()

    def connect(origin=None):
        s = socket.create_connection(("127.0.0.1", port), timeout=5)
        key = base64.b64encode(os.urandom(16)).decode()
        h = "GET / HTTP/1.1\r\nHost: 127.0.0.1\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\n" \
            "Sec-WebSocket-Version: 13\r\n%s\r\n" % (key, "Origin: %s\r\n" % origin if origin else "")
        s.sendall(h.encode())
        r = b""
        while b"\r\n\r\n" not in r:
            c = s.recv(1024)
            if not c:
                break
            r += c
        return s, r

    def frame(op, data, fin=True):
        mask = os.urandom(4)
        n = len(data)
        hdr = bytes([(0x80 if fin else 0) | op])
        hdr += bytes([0x80 | n]) if n < 126 else (bytes([0xFE]) + struct.pack(">H", n) if n < 65536 else
                                                    bytes([0xFF]) + struct.pack(">Q", n))
        return hdr + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data))

    def recv(s):
        h = s.recv(2)
        n = h[1] & 0x7F
        if n == 126:
            n = struct.unpack(">H", s.recv(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", s.recv(8))[0]
        b = b""
        while len(b) < n:
            b += s.recv(n - len(b))
        return h[0] & 0x0F, b
    s, r = connect()
    res["a plugin (no Origin) connects"] = r.startswith(b"HTTP/1.1 101")
    s.sendall(frame(1, b"hello"))
    res["a short message"] = recv(s) == (1, b"echo:hello")
    big = ("x" * 70000).encode()
    s.sendall(frame(1, big))
    op, b = recv(s)
    res["a big one (a picture)"] = b == b"echo:" + b"x" * 20 and got[-1] == "x" * 70000
    s.sendall(frame(1, b"par", fin=False) + frame(0, b"ts"))
    res["a message in parts"] = recv(s) == (1, b"echo:parts")
    s.sendall(frame(9, b"ping!"))
    res["a ping is answered"] = recv(s) == (0xA, b"ping!")
    s.sendall(frame(8, struct.pack(">H", 1000)))
    time.sleep(0.2)
    res["a close closes"] = len(closed) == 1
    s.close()
    s2, r2 = connect("https://evil.example")
    res["a web page from elsewhere is refused"] = r2.startswith(b"HTTP/1.1 403")
    s2.close()
    s3, r3 = connect("http://127.0.0.1:1")
    res["CUSTOMIZE HANDDECK's own page may"] = r3.startswith(b"HTTP/1.1 101")
    s3.close()
    srv.stop()
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


def _plugin_home():
    import shutil
    home = tempfile.mkdtemp(prefix="hd-plug-")
    os.makedirs(os.path.join(home, "plugins"))
    shutil.copytree(os.path.join(FIX, "com.handdeck.test.sdPlugin"), os.path.join(home, "plugins", "com.handdeck.test.sdPlugin"))
    return home


@test(87, "1.0.4: PLUGINS: a real plugin (made with Elgato's own Stream Deck SDK) runs in HandDeck: its keys show what "
          "it sends, a press reaches it, its settings and its settings page work, it stops with HandDeck")
def _():
    import shutil
    import socket
    import base64
    import struct
    from handdeck import sdplugins as S
    node = shutil.which("node")
    if not node:
        return True, "skipped: no Node.js on this machine"
    os.environ["HANDDECK_NODE"] = node
    res = {}
    home = _plugin_home()
    logs = []
    h = S.Host(home, logs.append, "test")
    try:
        keys = [{"ctx": "ctxA0001", "plugin": "com.handdeck.test", "action": "com.handdeck.test.counter", "page": "MY",
                 "col": 0, "row": 0},
                {"ctx": "ctxB0001", "plugin": "com.handdeck.test", "action": "com.handdeck.test.toggle", "page": "MY",
                 "col": 1, "row": 0, "settings": {"from": "profile"}}]
        h.set_layout(keys)
        vis = {"ctxA0001", "ctxB0001"}

        def run(secs, cond):
            t0 = time.time()
            while time.time() - t0 < secs:
                h.set_visible(vis)
                h.tick()
                if cond():
                    return True
                time.sleep(0.02)
            return False
        res["it starts, connects and shows its title"] = run(20, lambda: h.view("ctxA0001")["title"] == "N 0")
        res["no note on a running key"] = h.view("ctxA0001")["note"] is None
        res["the first settings came from the profile"] = h.store.key("ctxB0001")["settings"] == {"from": "profile"}
        h.key_down("ctxA0001")
        seen = []
        res["a press: the plugin counts, saves it"] = run(5, lambda: (seen.append(h.view("ctxA0001")["mark"]) or True) and
                                                          h.view("ctxA0001")["title"] == "N 1" and
                                                          h.store.key("ctxA0001")["settings"] == {"count": 1})
        run(1, lambda: (seen.append(h.view("ctxA0001")["mark"]) or True) and "ok" in seen)
        res["... and shows its OK mark"] = "ok" in seen
        res["the release (keyUp): its new picture"] = run(5, lambda: bool(h.keys["ctxA0001"].img))
        h.key_down("ctxB0001")
        res["a two-state key turns over at the release"] = run(3, lambda: h.store.key("ctxB0001")["state"] == 1)
        res["its global settings kept"] = run(3, lambda: h.store.glob("com.handdeck.test").get("runs") == 1)
        moved = [dict(keys[0], col=2), keys[1]]
        h.set_layout(moved)
        res["a key moved to another place shows again there"] = run(3, lambda: h.keys["ctxA0001"].appeared and
                                                                   h.keys["ctxA0001"].col == 2)
        h.set_layout(keys)
        run(3, lambda: h.keys["ctxA0001"].appeared and h.keys["ctxA0001"].col == 0)
        # its settings page, as CUSTOMIZE HANDDECK opens it
        url, pid = h.pi_open("ctxA0001")
        boot = h.pi_bootstrap(pid)
        res["the settings page's address and start"] = url.startswith("/plugin/com.handdeck.test/ui/settings.html?pi=") and \
            "registerPropertyInspector" in boot and "</script>" in boot and boot.count("<script>") == 1
        s = socket.create_connection(("127.0.0.1", h.port), timeout=5)
        s.sendall(("GET / HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
                   "Sec-WebSocket-Version: 13\r\n\r\n" % base64.b64encode(os.urandom(16)).decode()).encode())
        r = b""
        while b"\r\n\r\n" not in r:
            r += s.recv(1024)

        def send(o):
            data = json.dumps(o).encode()
            n = len(data)
            m = os.urandom(4)
            s.sendall(bytes([0x81]) + (bytes([0x80 | n]) if n < 126 else bytes([0xFE]) + struct.pack(">H", n)) + m +
                      bytes(b ^ m[i % 4] for i, b in enumerate(data)))

        def recv_until(ev, secs=5):
            t0 = time.time()
            s.settimeout(0.2)
            while time.time() - t0 < secs:
                h.tick()
                try:
                    hd = s.recv(2)
                    n = hd[1] & 0x7F
                    if n == 126:
                        n = struct.unpack(">H", s.recv(2))[0]
                    b = b""
                    while len(b) < n:
                        b += s.recv(n - len(b))
                    msg = json.loads(b)
                    if msg.get("event") == ev:
                        return msg
                except socket.timeout:
                    pass
            return None
        send({"event": "registerPropertyInspector", "uuid": pid})
        send({"event": "getSettings", "context": pid})
        m = recv_until("didReceiveSettings")
        res["the page gets the key's settings"] = bool(m) and m["payload"]["settings"] == {"count": 1}
        send({"event": "setSettings", "context": pid, "payload": {"count": 5}})
        res["what the page sets reaches the plugin"] = run(5, lambda: h.view("ctxA0001")["title"] == "S 5")
        send({"event": "sendToPlugin", "context": pid, "action": "com.handdeck.test.counter", "payload": {"ask": "echo"}})
        m = recv_until("sendToPropertyInspector")
        res["page <-> plugin messages"] = bool(m) and m["payload"].get("echo") == "hello from the plugin"
        s.close()
        # a stranger registering is closed
        s2 = socket.create_connection(("127.0.0.1", h.port), timeout=5)
        s2.sendall(("GET / HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
                    "Sec-WebSocket-Version: 13\r\n\r\n" % base64.b64encode(os.urandom(16)).decode()).encode())
        time.sleep(0.1)
        s2.recv(4096)
        data = json.dumps({"event": "registerPlugin", "uuid": "GUESS"}).encode()
        mk = os.urandom(4)
        s2.sendall(bytes([0x81, 0x80 | len(data)]) + mk + bytes(b ^ mk[i % 4] for i, b in enumerate(data)))
        s2.settimeout(2)
        try:
            gone = s2.recv(10) == b""
        except OSError:
            gone = True
        res["someone guessing its way in is closed"] = gone
        s2.close()
        proc = h.procs["com.handdeck.test"].popen
        h.set_layout([])
        res["no key needs it: it stops"] = proc.poll() is not None or (proc.wait(5) is not None)
        h.set_layout(keys)
        run(20, lambda: h.view("ctxA0001")["note"] is None)
        proc = h.procs["com.handdeck.test"].popen
    finally:
        h.stop()
    res["it stops with HandDeck"] = proc is None or proc.poll() is not None
    with open(os.path.join(home, "plugins", "settings.json"), encoding="utf-8") as f:
        saved = json.load(f)
    res["settings written for the next start"] = saved["keys"]["ctxA0001"]["settings"] == {"count": 5}
    res["its own log file"] = os.path.isfile(os.path.join(home, "plugins", "logs", "com.handdeck.test.log"))
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(91, "1.0.4: PLUGINS: an older web-page plugin runs in Microsoft Edge with no window (from CUSTOMIZE HANDDECK's "
          "server, this PC only): it connects, shows its title, gets your press, and Edge closes with it")
def _():
    import shutil
    from handdeck import sdplugins as S, customize as CZ
    br = os.environ.get("HANDDECK_BROWSER") or S.browser_path() or shutil.which("google-chrome") or shutil.which("chromium")
    if not br:
        return True, "skipped: no Edge or Chrome on this machine"
    old_br, old_args = os.environ.get("HANDDECK_BROWSER"), os.environ.get("HANDDECK_BROWSER_ARGS")
    os.environ["HANDDECK_BROWSER"] = br
    if os.name != "nt" and hasattr(os, "geteuid") and os.geteuid() == 0:
        os.environ["HANDDECK_BROWSER_ARGS"] = "--no-sandbox"          # a Linux test machine running as root
    res = {}
    home = tempfile.mkdtemp(prefix="hd-web-")
    os.makedirs(os.path.join(home, "plugins"))
    shutil.copytree(os.path.join(FIX, "com.handdeck.webtest.sdPlugin"), os.path.join(home, "plugins", "com.handdeck.webtest.sdPlugin"))
    h = S.Host(home, lambda m: None, "test")
    cz = CZ.Customize(home, lambda m: None, "test", lambda: {}, None, h)
    h.web = lambda: ("http://127.0.0.1:%d" % cz.port) if cz.start() else None
    proc = None
    try:
        h.set_layout([{"ctx": "webk0001", "plugin": "com.handdeck.webtest", "action": "com.handdeck.webtest.tick", "page": "MY"}])

        def run(secs, cond):
            t0 = time.time()
            while time.time() - t0 < secs:
                h.set_visible({"webk0001"})
                h.tick()
                if cond():
                    return True
                time.sleep(0.05)
            return False
        res["it connects and shows its title"] = run(40, lambda: h.view("webk0001")["title"] == "WEB 0")
        h.key_down("webk0001")
        res["your press reaches it"] = run(5, lambda: h.view("webk0001")["title"] == "WEB 1")
        res["a page started without HandDeck's key isn't one"] = h.run_bootstrap("0" * 32) is None
        proc = h.procs["com.handdeck.webtest"].popen
    finally:
        h.stop()
        cz.server.shutdown()
        for k, v in (("HANDDECK_BROWSER", old_br), ("HANDDECK_BROWSER_ARGS", old_args)):
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    time.sleep(0.5)
    res["Edge closes with it"] = proc is None or proc.poll() is not None
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(88, "1.0.4: PLUGINS: a .streamDeckPlugin file is added safely, the Stream Deck app's plugins are copied (the app's "
          "stay), CUSTOMIZE HANDDECK serves their pictures and settings pages only from their own folder")
def _():
    import shutil
    import zipfile
    import urllib.request
    from handdeck import sdplugins as S, customize as CZ
    res = {}
    home = tempfile.mkdtemp(prefix="hd-add-")
    old_app = os.environ.get("APPDATA")
    os.environ["APPDATA"] = os.path.join(home, "appdata")
    try:
        app = os.path.join(home, "appdata", "Elgato", "StreamDeck", "Plugins")
        os.makedirs(app)
        shutil.copytree(os.path.join(FIX, "com.handdeck.test.sdPlugin"), os.path.join(app, "com.handdeck.test.sdPlugin"))
        h = S.Host(home, lambda m: None, "test")
        d = h.describe()
        res["the app's plugin is offered"] = [p["uuid"] for p in d["app"]] == ["com.handdeck.test"] and not d["plugins"]
        summ = h.import_app("com.handdeck.test")
        res["copied into HandDeck"] = summ["uuid"] == "com.handdeck.test" and "com.handdeck.test" in h.mans and \
            os.path.isdir(os.path.join(app, "com.handdeck.test.sdPlugin"))
        h.remove("com.handdeck.test")
        res["removed again (the app's copy stays)"] = not h.mans and os.path.isdir(os.path.join(app, "com.handdeck.test.sdPlugin"))
        zp = os.path.join(home, "t.streamDeckPlugin")
        with zipfile.ZipFile(zp, "w") as z:
            for root, _d, files in os.walk(os.path.join(FIX, "com.handdeck.test.sdPlugin")):
                for f in files:
                    full = os.path.join(root, f)
                    z.write(full, os.path.relpath(full, FIX))
        res["a .streamDeckPlugin file is added"] = h.install(zp)["uuid"] == "com.handdeck.test"
        evil = os.path.join(home, "evil.streamDeckPlugin")
        with zipfile.ZipFile(evil, "w") as z:
            z.writestr("com.x.sdPlugin/manifest.json", "{}")
            z.writestr("com.x.sdPlugin/../../../evil.txt", "x")
        try:
            h.install(evil)
            res["one that would unpack outside is refused"] = False
        except ValueError:
            res["one that would unpack outside is refused"] = not os.path.exists(os.path.join(home, "evil.txt"))
        two = os.path.join(home, "two.streamDeckPlugin")
        with zipfile.ZipFile(two, "w") as z:
            z.writestr("a.sdPlugin/manifest.json", "{}")
            z.writestr("b.sdPlugin/manifest.json", "{}")
        try:
            h.install(two)
            res["a file with two plugins is refused"] = False
        except ValueError:
            res["a file with two plugins is refused"] = True
        cz = CZ.Customize(home, lambda m: None, "test", lambda: {}, None, h)
        cz.start()
        base = "http://127.0.0.1:%d" % cz.port
        st = json.loads(urllib.request.urlopen(urllib.request.Request(
            base + "/api/plugins", data=b"{}", headers={"X-HandDeck-Token": cz.token, "Host": "127.0.0.1:%d" % cz.port})).read())
        res["the window gets the plugins"] = st["ok"] and [p["uuid"] for p in st["plugins"]] == ["com.handdeck.test"]

        def get(path):
            try:
                r = urllib.request.urlopen(base + path)
                return r.status, r.read(), r.headers
            except urllib.error.HTTPError as e:
                return e.code, b"", e.headers
        code, body, _hd = get("/plugin-icon/com.handdeck.test/com.handdeck.test.counter.png")
        res["an action's picture"] = code == 200 and body[:4] == b"\x89PNG"
        code, body, hdr = get("/plugin/com.handdeck.test/ui/settings.html")
        res["its settings page (no start without a page id)"] = code == 200 and b"registerPropertyInspector" not in body and \
            "frame-ancestors 'self'" in (hdr.get("Content-Security-Policy") or "")
        h.set_layout([{"ctx": "ctxZ0001", "plugin": "com.handdeck.test", "action": "com.handdeck.test.counter", "page": "MY"}])
        url, pid = h.pi_open("ctxZ0001")
        code, body, _hd = get(url)
        res["... with its start when the window opened it"] = code == 200 and b"registerPropertyInspector" in body and \
            body.lower().rfind(b"</body>") > body.find(b"connectElgatoStreamDeckSocket")
        res["nothing outside its folder"] = get("/plugin/com.handdeck.test/../../plugins/settings.json")[0] == 404 and \
            get("/plugin/com.handdeck.test/%2e%2e/%2e%2e/x")[0] == 404 and get("/plugin/com.handdeck.test/logs/a.log")[0] == 404
        req = urllib.request.Request(base + "/api/upload?kind=pack&name=t.streamDeckIconPack",
                                     data=open(_make_pack(home), "rb").read(),
                                     headers={"X-HandDeck-Token": cz.token, "Content-Type": "application/octet-stream"})
        up = json.loads(urllib.request.urlopen(req).read())
        res["an icon pack sent from the window"] = up.get("pack") == "com.handdeck.testpack" and \
            any(p["id"] == "com.handdeck.testpack" for p in up["packs"])
        code, body, _hd = get("/pack/com.handdeck.testpack/star.svg")
        try:
            import resvg_py  # noqa: F401
            res["an SVG icon comes as a PNG (no SVG runs in the window)"] = code == 200 and body[:4] == b"\x89PNG"
        except ImportError:
            pass
        noauth = urllib.request.Request(base + "/api/upload?kind=pack&name=x", data=b"x")
        try:
            urllib.request.urlopen(noauth)
            res["no upload without the window's key"] = False
        except urllib.error.HTTPError as e:
            res["no upload without the window's key"] = e.code == 403
        cz.server.shutdown()
        h.stop()
    finally:
        if old_app is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = old_app
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(89, "1.0.4: PLUGINS on the panel: a plugin key shows its picture and title (STARTING, PLUGIN STOPPED, the OK "
          "mark), only your press reaches the plugin, and a key of an imported Stream Deck profile works when HandDeck "
          "has that plugin")
def _():
    from handdeck import sdplugins as S, panel as P, model as Mo, streamdeck as SD, main as Mm
    from PIL import ImageDraw
    res = {}
    home = _plugin_home()
    h = S.Host(home, lambda m: None, "test")
    old = P.PLUGINS
    P.PLUGINS = h
    try:
        h.set_layout([{"ctx": "ctxP0001", "plugin": "com.handdeck.test", "action": "com.handdeck.test.counter", "page": "MY"},
                      {"ctx": "ctxP0002", "plugin": "com.nothere", "action": "com.nothere.x", "page": "MY"}])
        res["a key of a plugin HandDeck lacks says so"] = h.view("ctxP0002")["note"] == "PLUGIN NOT ADDED"
        v = h.view("ctxP0001")
        res["a key whose plugin starts: its manifest picture, STARTING"] = v["pic"] is not None and v["note"] == "STARTING"
        from PIL import Image
        img = Image.new("RGBA", (300, 200), (0, 0, 0, 255))
        P._draw_plugin_key(ImageDraw.Draw(img), img, (10, 10, 190, 140), {"kind": "plugin", "ctx": "ctxP0001"}, False, False)
        px = img.getpixel((60, 30))[:3]                     # the picture's corner, away from its title (fonts differ)
        res["drawn on the panel (%s)" % (px,)] = all(abs(a - b) < 40 for a, b in zip(px, (34, 68, 102)))
        h.keys["ctxP0001"].mark = ("ok", time.time() + 1)
        res["the OK mark"] = h.view("ctxP0001")["mark"] == "ok"
        s1 = h.sig(["ctxP0001"])
        h.keys["ctxP0001"].ptitle[0] = "HI"
        h.keys["ctxP0001"].rev += 1
        res["what it shows changes: the panel draws again"] = h.sig(["ctxP0001"]) != s1
        pic = P.plugin_key_picture("ctxP0001")
        res["CUSTOMIZE HANDDECK's picture of it"] = pic is not None and pic.size == (144, 144)
        note = h.key_down("ctxP0001")
        res["a press while it isn't connected: a note, nothing sent"] = note in ("PLUGIN STARTING", "PLUGIN STOPPED") and \
            h.keys["ctxP0001"].down is None
    finally:
        P.PLUGINS = old
        h.stop()
    k = Mo._key_from_json({"kind": "plugin", "plugin": "com.a.b", "action": "com.a.b.c", "ctx": "abcd1234",
                           "title": "Scene 1", "label": "scene", "icon": "pack:x/y.png", "settings": {"s": 1}})
    res["layout.json keeps a plugin key"] = k == {"kind": "plugin", "plugin": "com.a.b", "action": "com.a.b.c",
                                                  "ctx": "abcd1234", "label": "SCENE", "title": "Scene 1",
                                                  "settings": {"s": 1}, "icon": "pack:x/y.png"}
    res["... but not a broken one"] = Mo._key_from_json({"kind": "plugin", "plugin": "../x", "action": "a.b", "ctx": "abcd1234"}) is None \
        and Mo._key_from_json({"kind": "plugin", "plugin": "a.b", "action": "a.b.c", "ctx": "x"}) is None
    old_lookup = SD.PLUGIN_LOOKUP
    SD.PLUGIN_LOOKUP = lambda a: "com.elgato.obs" if a == "com.elgato.obs.scene" else None
    try:
        top = {"Name": "Stream", "Device": {"Model": "20GBA9901"}, "Pages": {"Pages": ["p1"]}}
        page = {"Name": "OBS", "Controllers": [{"Type": "Keypad", "Actions": {
            "0,0": {"UUID": "com.elgato.obs.scene", "Settings": {"scene": "Cockpit"}, "States": [{"Title": "Cockpit"}]},
            "1,0": {"UUID": "com.other.thing", "States": [{"Title": "Other"}]}}}]}
        d1 = SD.clean(SD.from_manifests(top, lambda pid: page))
        d2 = SD.clean(SD.from_manifests(top, lambda pid: page))
        k0, k1 = d1["pages"][0]["keys"][0], d1["pages"][0]["keys"][1]
        res["an imported profile's plugin key works, with its settings"] = k0["kind"] == "plugin" and \
            k0["plugin"] == "com.elgato.obs" and k0["settings"] == {"scene": "Cockpit"} and k0["title"] == "Cockpit"
        res["... the same key keeps its own id (its settings) at every import"] = k0["ctx"] == d2["pages"][0]["keys"][0]["ctx"]
        res["a plugin HandDeck lacks stays greyed out"] = k1["kind"] == "foreign"
    finally:
        SD.PLUGIN_LOOKUP = old_lookup
    src = open(Mm.__file__, encoding="utf-8").read()
    press = src.split('if btn is not None and btn["kind"] == "plugin":', 1)[1][:300] if 'btn["kind"] == "plugin"' in src else ""
    res["a press on a plugin key goes to the plugin (and nothing else)"] = "self.plugins.key_down(btn[\"ctx\"])" in press and \
        'return "done"' in press
    res["the pages' plugin keys reach the host"] = "sync_plugins()" in src.split("def apply_layout():", 1)[1][:1400]
    res["both loops: visible keys, held keys, the plugins' work"] = src.count("plugins_pass(") >= 3 and \
        'plugins_pass(now, [ex.pointer.pressed])' in src and 'state.get("laser_down"), ex.pointer.pressed])' in src
    res["they stop with HandDeck"] = src.count("plug.stop()") >= 5
    ed = open(os.path.join(os.path.dirname(Mm.__file__), "editor", "index.html"), encoding="utf-8").read()
    res["the window: PLUGINS & ICONS, the notice, cards, the settings page, the pack icons"] = \
        'data-v="plugins"' in ed and "Plugins are other people's programs." in ed and 'g:"Plugins"' in ed and \
        'id="piFrame"' in ed and "function packPick" in ed and 'k.kind==="plugin"&&ID_RE.test' in ed
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(90, "1.0.4: PLUGINS: Node.js for JavaScript plugins comes from nodejs.org and only when it matches its SHA-256 "
          "(on the build machine: fetched for real)")
def _():
    from handdeck import sdplugins as S
    res = {}
    ver, sha = S.NODE[S.NODE_DEFAULT]
    res["a fixed version and SHA-256"] = len(sha) == 64 and all(c in "0123456789abcdef" for c in sha) and ver.startswith("24.")
    src = open(S.__file__, encoding="utf-8").read().split("def _fetch(", 1)[1][:2600]
    res["checked before it is used"] = "if got != want:" in src and 'node.exe.ok' in src and "nodejs.org/dist/v" in src
    if os.environ.get("GITHUB_ACTIONS") and os.name == "nt":
        home = tempfile.mkdtemp(prefix="hd-node-")
        n = S.Node(home, lambda m: None)
        old = os.environ.pop("HANDDECK_NODE", None)
        try:
            done = []
            n.fetch(done=done.append)
            t0 = time.time()
            while not done and time.time() - t0 < 300:
                time.sleep(0.5)
            if n.error and ("SHA-256" in n.error):
                res["nodejs.org's file matches the SHA-256 (%s)" % n.error] = False
            elif n.error:
                res["(nodejs.org didn't answer: %s)" % n.error[:80]] = True
            else:
                import subprocess
                p = n.path("24")
                out = subprocess.run([p, "--version"], capture_output=True, text=True, timeout=30).stdout.strip()
                res["fetched, checked, runs (%s)" % out] = out == "v" + ver
        finally:
            if old:
                os.environ["HANDDECK_NODE"] = old
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(92, "1.0.4: the pictures you put on your Stream Deck's keys come along: a profile followed live, a profile file "
          "or one opened in CUSTOMIZE HANDDECK keeps them in HandDeck's own pack (once), and the keys show them")
def _():
    import io
    import zipfile
    from PIL import Image
    from handdeck import streamdeck as SD, iconpacks, icons, customize as CZ
    res = {}
    home = tempfile.mkdtemp(prefix="hd-keypics-")
    prof = os.path.join(home, "Stream.sdProfile")
    page_dir = os.path.join(prof, "Profiles", "P1UUID")
    os.makedirs(os.path.join(page_dir, "Images"))
    b = io.BytesIO()
    Image.new("RGBA", (144, 144), (10, 200, 90, 255)).save(b, "PNG")
    png = b.getvalue()
    open(os.path.join(page_dir, "Images", "QT.png"), "wb").write(png)
    json.dump({"Name": "Stream", "Device": {"Model": "20GBA9901"}, "Pages": {"Pages": ["p1uuid"]}},
              open(os.path.join(prof, "manifest.json"), "w"))
    json.dump({"Name": "Flight", "Controllers": [{"Type": "Keypad", "Actions": {
        "0,0": {"UUID": SD.PLUGIN + "trigger", "Settings": {"action_name": "v_toggle_quantum_mode"},
                "States": [{"Image": "Images/QT.png", "Title": "QT"}]},
        "1,0": {"UUID": SD.PLUGIN + "trigger", "Settings": {"action_name": "v_toggle_quantum_mode"},
                "States": [{"Image": "../../../../evil.png", "Title": "X"}]},
        "2,0": {"UUID": "com.other.thing", "States": [{"Image": "Images/QT.png", "Title": "Other"}]}}}]},
              open(os.path.join(page_dir, "manifest.json"), "w"))
    old = SD.PICTURES
    SD.PICTURES = lambda raw, rel, name, tags: iconpacks.keep_picture(home, raw, rel, name, tags)
    try:
        d = SD.clean(SD.from_profile_dir(prof))
        k0, k1, k2 = d["pages"][0]["keys"][:3]
        res["a followed profile's key picture is kept and shown"] = isinstance(k0.get("icon"), str) and \
            k0["icon"].startswith("pack:%s/" % iconpacks.MINE) and iconpacks.resolve(home, k0["icon"]) is not None
        res["... never one from outside the profile"] = not k1.get("icon")
        res["... a greyed-out key keeps its picture too (1.0.5 plan: it shows greyed out)"] = k2["kind"] == "foreign" \
            and k2.get("icon") == k0["icon"]
        again = SD.clean(SD.from_profile_dir(prof))["pages"][0]["keys"][0]["icon"]
        res["the same picture is the same file (kept once)"] = again == k0["icon"] and \
            len(iconpacks.icons(home, iconpacks.MINE)) == 1
        zp = os.path.join(home, "Stream.streamDeckProfile")
        with zipfile.ZipFile(zp, "w") as z:
            for root, _d, files in os.walk(prof):
                for f in files:
                    full = os.path.join(root, f)
                    z.write(full, os.path.relpath(full, home))
        dz = SD.from_profile_file(zp)
        res["a profile file brings it too"] = dz["pages"][0]["keys"][0].get("icon") == k0["icon"]
        icons.HOME = home
        ic = icons.get(k0["icon"], 58, (255, 255, 255, 255))
        res["the key draws it"] = ic is not None and ic.getpixel((29, 29))[1] > 150
        cz = CZ.Customize(home, lambda m: None, "test", lambda: {}, None, None)
        cz.start()
        import urllib.request
        b2 = io.BytesIO()
        Image.new("RGBA", (144, 144), (200, 20, 20, 255)).save(b2, "PNG")
        req = urllib.request.Request("http://127.0.0.1:%d/api/upload?kind=keypic&name=a.png&title=Rec&tag=Stream" % cz.port,
                                     data=b2.getvalue(), headers={"X-HandDeck-Token": cz.token,
                                                                  "Content-Type": "application/octet-stream"})
        up = json.loads(urllib.request.urlopen(req).read())
        res["a picture from a profile opened in the window"] = str(up.get("icon", "")).startswith("pack:" + iconpacks.MINE) and \
            len(iconpacks.icons(home, iconpacks.MINE)) == 2
        try:
            urllib.request.urlopen(urllib.request.Request(req.full_url, data=b"not a picture",
                                                          headers={"X-HandDeck-Token": cz.token}))
            res["... not something that isn't a picture"] = False
        except urllib.error.HTTPError as e:
            res["... not something that isn't a picture"] = e.code == 400
        cz.server.shutdown()
    finally:
        SD.PICTURES = old
        icons.HOME = None
    ed = open(os.path.join(os.path.dirname(SD.__file__), "editor", "index.html"), encoding="utf-8").read()
    res["the window's profile import sends them"] = "async function keyPictures(" in ed and "kind=keypic" in ed
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)



@test(93, "1.0.3: config.ini: a new one stays readable after settings are saved (1.0.0 - 1.0.2 wrote a vertical tab into "
          "a comment, the first save cut that line in two, and HandDeck stopped at every start after); one broken that "
          "way is mended at the start with your settings kept; a line typed wrong, Notepad's BOM or ANSI never stop it")
def _():
    import configparser
    res = {}
    cut = "\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"
    res["the standard settings hold no character a line could be cut at"] = not any(c in M.DEFAULTS for c in cut)
    res["... the voices comment reads HandDeck\\voices"] = "; HandDeck\\voices (see VOICES_README.txt there)" in M.DEFAULTS

    def strict_ok(path):
        try:
            configparser.ConfigParser(inline_comment_prefixes=(";",)).read(path, encoding="utf-8")
            return True
        except configparser.Error:
            return False

    old_home = M.HOME
    try:
        # a new config.ini, then settings saved the way the panel and SET save them
        M.HOME = home = tempfile.mkdtemp()
        ini = os.path.join(home, "config.ini")
        cfg = M.load_cfg()
        settings.save(ini, "panel", "forward_m", "0.450")
        settings.save(ini, "desktop", "x", "120")
        settings.save(ini, "alerts", "volume", "70")
        cfg = M.load_cfg()
        res["a new config.ini is still readable after saves (and keeps them)"] = strict_ok(ini) and \
            abs(cfg["forward_m"] - 0.45) < 1e-6 and cfg["volume"] == 70

        # exactly what 1.0.0 - 1.0.2 left: a new config.ini (vertical tab in the comment) and one save by their code
        old_text = M.DEFAULTS.replace("HandDeck\\voices", "HandDeck\x0boices")
        lines = old_text.splitlines()                       # 1.0.2's settings.save() cut lines like this
        lines = ["opacity = 0.8" if l.strip().startswith("opacity") else l for l in lines]
        M.HOME = home = tempfile.mkdtemp()
        ini = os.path.join(home, "config.ini")
        with open(ini, "w", encoding="utf-8") as f:
            f.write("\n".join(lines).rstrip() + "\n")
        res["... (the test makes the same broken file 1.0.2 made)"] = not strict_ok(ini)
        LOG.clear()
        try:
            cfg = M.load_cfg()
            started = True
        except Exception as e:
            started, cfg = False, {}
            res["HandDeck starts with it (%r)" % e] = False
        text = open(ini, encoding="utf-8").read()
        res["HandDeck starts with a config.ini broken by 1.0.0 - 1.0.2"] = started
        res["... it is mended (readable, the line whole again)"] = strict_ok(ini) and \
            "; HandDeck\\voices (see VOICES_README.txt there)" in text and "\noices" not in text
        res["... your settings stay (opacity 0.8)"] = abs(cfg.get("opacity", 0) - 0.8) < 1e-6
        res["... and the log says so"] = any("cut in two is whole again" in l for l in LOG)

        # a config.ini of 1.0.0 - 1.0.2 nothing was saved in yet: the vertical tab goes before it can do harm
        M.HOME = home = tempfile.mkdtemp()
        ini = os.path.join(home, "config.ini")
        with open(ini, "w", encoding="utf-8") as f:
            f.write(old_text)
        M.load_cfg()
        settings.save(ini, "panel", "opacity", "0.9")
        text = open(ini, encoding="utf-8").read()
        res["a 1.0.2 config.ini nothing was saved in loses the vertical tab, and saving stays safe"] = \
            "\x0b" not in text and strict_ok(ini) and "; HandDeck\\voices (see VOICES_README.txt there)" in text

        # typed by hand: a line without "=", a setting before any [section], a setting twice, a %, Notepad's BOM
        M.HOME = home = tempfile.mkdtemp()
        ini = os.path.join(home, "config.ini")
        typed = M.DEFAULTS.replace("[panel]\n", "beam = 0.2\n[panel]\nthis line is not a setting\n", 1)
        typed = typed.replace("\nvolume = 100\n", "\nvolume = 40\nvolume = 55\n", 1)
        typed = typed.replace("\nsound_output =\n", "\nsound_output = Speakers 100%\n", 1)
        with open(ini, "wb") as f:
            f.write(b"\xef\xbb\xbf" + typed.encode("utf-8"))
        LOG.clear()
        try:
            cfg = M.load_cfg()
            ok = True
        except Exception as e:
            ok, cfg = False, {}
            res["typed by hand: starts (%r)" % e] = False
        raw = open(ini, "rb").read()
        try:
            M.cfg_parser().read(ini, encoding="utf-8")       # (a setting typed twice stays: the last one counts)
            readable = True
        except configparser.Error:
            readable = False
        res["lines typed wrong become comments, HandDeck starts"] = ok and readable and \
            b"; this line is not a setting" in raw and b"; beam = 0.2" in raw
        res["... a setting twice: the last one counts; a % stays a %"] = cfg.get("volume") == 55 and \
            cfg.get("sound_out") == "Speakers 100%"
        res["... Notepad's BOM is gone"] = not raw.startswith(b"\xef\xbb\xbf")
        settings.save(ini, "panel", "opacity", "0.7")
        res["... and saving after it keeps one [panel]"] = open(ini, encoding="utf-8").read().count("[panel]") == 1

        # saved by Notepad as ANSI (a sound device with an é)
        M.HOME = home = tempfile.mkdtemp()
        ini = os.path.join(home, "config.ini")
        with open(ini, "wb") as f:
            f.write(M.DEFAULTS.replace("\nsound_output =\n", "\nsound_output = Haut-parleurs (Réaltek)\n", 1)
                    .encode("cp1252"))
        try:
            cfg = M.load_cfg()
            res["a config.ini saved as ANSI starts and keeps its é"] = cfg["sound_out"] == "Haut-parleurs (Réaltek)" \
                and open(ini, encoding="utf-8").read().count("Réaltek") == 1
        except Exception as e:
            res["a config.ini saved as ANSI starts (%r)" % e] = False

        # an older config.ini without the voice setting gets it with its whole comment
        M.HOME = home = tempfile.mkdtemp()
        ini = os.path.join(home, "config.ini")
        older = "\n".join(l for l in M.DEFAULTS.split("\n")
                          if not l.startswith("voice =") and "VOICES_README" not in l and "the voice: female" not in l)
        with open(ini, "w", encoding="utf-8") as f:
            f.write(older)
        M.load_cfg()
        text = open(ini, encoding="utf-8").read()
        res["an older config.ini gets new settings with their whole comments"] = strict_ok(ini) and \
            "; HandDeck\\voices (see VOICES_README.txt there)\nvoice = female" in text
    finally:
        M.HOME = old_home
    # nowhere else in HandDeck's code: a Windows path in a normal string that became a control character
    import ast
    found = []
    for root, _d, files in os.walk(os.path.dirname(M.__file__)):
        if os.sep + "proto" in root:
            continue
        for fn in files:
            if fn.endswith(".py"):
                for node in ast.walk(ast.parse(open(os.path.join(root, fn), encoding="utf-8").read())):
                    if isinstance(node, ast.Constant) and isinstance(node.value, str) and \
                            any(c in node.value for c in "\x07\x08" + cut) and node.value != "\x0b":
                        found.append("%s:%d" % (fn, node.lineno))
    res["no other string in HandDeck's code holds such a character" + (" (%s)" % ", ".join(found) if found else "")] = \
        not found
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)



@test(94, "1.0.4: test builds are named 1.2.3-test.4: they come after the version before and before their own release, "
          "so a tester is offered the release when it is out (and never the version before); the setup's Windows "
          "version fields take only the numbers")
def _():
    import re
    from handdeck import updater as U
    res = {}
    order = ["0.9.18", "1.0.0", "1.0.3", "1.0.4-test.1", "1.0.4-test.2", "1.0.4-test.10", "1.0.4", "1.0.5-test.1",
             "1.0.10", "1.1.0"]
    res["the order of versions"] = all(U.vtuple(a) < U.vtuple(b) for a, b in zip(order, order[1:]))
    res["HandDeck's own version is a release or a test build"] = bool(re.fullmatch(r"\d+\.\d+\.\d+(-test\.\d+)?", M.VERSION))

    # what a tester's HandDeck says about the site's version
    def offered(mine, site):
        u = U.Updater(mine, tempfile.mkdtemp(), LOG.append)

        class R:
            def __init__(self, b):
                self.b = b

            def read(self, n=-1):
                return self.b

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False
        u._get = lambda url, timeout=15, fresh=False: R(json.dumps({"stable": {"version": site}}).encode())
        u._check()
        return u.state == "available"
    res["a tester on 1.0.4-test.2 is not offered 1.0.3"] = not offered("1.0.4-test.2", "1.0.3")
    res["... and is offered 1.0.4 when it is out"] = offered("1.0.4-test.2", "1.0.4")
    res["a player on 1.0.3 is offered 1.0.4"] = offered("1.0.3", "1.0.4")
    res["... not 1.0.3 again"] = not offered("1.0.3", "1.0.3")
    repo = os.path.abspath(os.path.join(HERE, "..", ".."))
    st = os.path.join(repo, "installer", "stage.py")
    if os.path.exists(st):
        stage = open(st, encoding="utf-8").read()
        iss = open(os.path.join(repo, "installer", "handdeck.iss"), encoding="utf-8").read()
        la = open(os.path.join(repo, "installer", "launcher", "build_launcher.py"), encoding="utf-8").read()
        res["the build takes 1.2.3-test.4"] = r"(-test\.\d+)?" in stage and "HD_NUMVER" in stage
        res["... the setup's Windows version fields only the numbers"] = "VersionInfoVersion={#HD_NUMVER}.0" in iss and \
            "VersionInfoProductVersion={#HD_NUMVER}" in iss
        res["... and HandDeck.exe's"] = 'v.split("-")[0].split(".")' in la
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)



@test(95, "1.0.4: your own pages (CUSTOMIZE HANDDECK > + New page): a name of your own on their tab after MY, keys "
          "that open them, renamed or moved without breaking those keys, saved by CUSTOMIZE, gone with a layout that "
          "hasn't them; the editor makes, names, moves and deletes them (also on the website)")
def _():
    import json as _json
    from handdeck import customize, model, panel
    res = {}
    old_style = model.STYLE
    model.set_style("handdeck")
    home = tempfile.mkdtemp()
    lay = os.path.join(home, "layout.json")
    data = {"version": 1, "name": "mine", "pages": {
        "PILOT": [{"kind": "goto", "target": "OWN3", "label": "OBS"}] + [None] * 15},
        "own": [{"id": "OWN3", "name": "obs!", "keys": [{"kind": "trigger", "action": "v_atc_request", "label": "ATC"},
                                                       {"kind": "goto", "target": "OWN1", "label": "MUSIC"}]},
                {"id": "OWN1", "name": "Music & Stream", "keys": []},
                {"id": "OWN1", "name": "twice", "keys": []},                  # the same id again: left out
                {"id": "OWN13", "name": "too far", "keys": []},               # no such id: left out
                {"id": "OWN2", "name": "%%%", "keys": []}]}                  # no name left: left out
    with open(lay, "w", encoding="utf-8") as f:
        _json.dump(data, f)
    try:
        model.reset_layout()
        n = model.load_layout(lay, LOG.append)
        res["two pages of your own, in your order, after MY"] = model.own_pages() == [("OWN3", "OBS"), ("OWN1", "MUSIC & ST")] \
            and model.PAGE_ORDER[-3:] == ["OWN3", "OWN1", model.MEM_TAB] and model.PAGE_ORDER.index("MY") < model.PAGE_ORDER.index("OWN3")
        res["... their names on the tabs (capitals, at most 10)"] = model.tab_label("OWN3") == "OBS" and \
            model.tab_label("OWN1") == "MUSIC & ST"
        res["... a key on PILOT opens one, a key on it opens the other"] = \
            model.PAGES["PILOT"][0] == {"kind": "goto", "target": "OWN3", "label": "OBS"} and \
            model.PAGES["OWN3"][1] and model.PAGES["OWN3"][1]["target"] == "OWN1" and model.PAGES["OWN3"][0]["action"] == "v_atc_request"
        res["... the log says so"] = any("2 page(s) of your own (OBS, MUSIC & ST)" in l for l in LOG) and n == 3
        panel.relayout("OWN3")
        tabs = [t for g in panel.LAYOUT.groups for t in g]
        res["... the panel's tab bar has them (the arrows page through)"] = "OWN3" in tabs and "OWN1" in tabs and \
            len(panel.LAYOUT.groups) >= 2
        img = panel.render({"page": "OWN3", "values": {}, "views": {}}, None, None, "demo")
        res["... and draws the page"] = img.size == (panel.W, panel.H)
        saved_groups = dict(model.CUSTOM_GROUPS)
        model.CUSTOM_GROUPS = {"handdeck": model.parse_order("PILOT, FOOT | SHIP, OBS")}
        g = model.tab_groups(5)
        res["... with hd_order in config.ini: named ones where it says, the others after the rest"] = \
            g == [["PILOT", "FOOT"], ["SHIP", "OWN3"], ["OWN1"]]
        model.CUSTOM_GROUPS = saved_groups
        res["... a long name in two lines on its tab"] = panel._halves("OBS STUDIO") == ("OBS", "STUDIO") and \
            panel._halves("MUSIC & ST") == ("MUSIC", "& ST") and panel._halves("OBS") is None
        # a layout without them: they go
        model.reset_layout()
        with open(lay, "w", encoding="utf-8") as f:
            _json.dump({"version": 1, "pages": {}}, f)
        model.load_layout(lay, LOG.append)
        res["a layout without them: they are gone (and their tabs)"] = not model.own_pages() and "OWN3" not in model.PAGES \
            and "OWN3" not in model.PAGE_ORDER
        res["at most 12, names cleaned"] = model.own_name("  héllo   world!! ") == "HLLO WORLD" and model.MAX_OWN == 12 and \
            len(model.clean_own([{"id": "OWN%d" % i, "name": "P%d" % i} for i in range(1, 15)])) == 12

        # CUSTOMIZE keeps them (and a key that opens one of the NEW layout's pages), and HandDeck uses them at once
        cz = customize.Customize(home, LOG.append, M.VERSION, lambda: {"kind": "layout", "name": "HandDeck", "data": {}})
        clean, works, _f, pages = cz.check("layout", data)
        res["CUSTOMIZE keeps your pages and the keys that open them"] = [o["id"] for o in clean.get("own", [])] == ["OWN3", "OWN1"] \
            and clean["pages"]["PILOT"][0] == {"kind": "goto", "target": "OWN3", "label": "OBS"} and pages == 3 and works == 3
        cz.save("layout", "mine", data, use=True)
        model.reset_layout()
        model.load_layout(lay, LOG.append)
        res["... saved and read back"] = model.own_pages() == [("OWN3", "OBS"), ("OWN1", "MUSIC & ST")]
    finally:
        model.reset_layout()
        model.set_style(old_style)
        panel.relayout(model.first_page())

    # the editor (the same page in CUSTOMIZE HANDDECK and on the website)
    ed = open(os.path.join(os.path.dirname(M.__file__), "editor", "index.html"), encoding="utf-8").read()
    res["editor: + New page, its name, move, delete"] = all(x in ed for x in (
        'id="newPage"', 'id="pageName"', 'id="pageLeft"', 'id="pageRight"', 'id="pageDel"', "function cleanOwn(",
        "o.own=OWN.map(", "(c.own||[]).forEach(p=>strip(p.keys))", "forget(page)", "const MAX_OWN=12,OWN_RE=/^OWN([1-9]|1[0-2])$/"))
    res["editor: no two tabs with one name; your own page has no defaults to go back to"] = all(x in ed for x in (
        'There is a tab called "+v+" already', 'while(taken("PAGE "+m))m++', "if(!isSD()&&C.defaults[page]){",
        "std.pages.some(p=>p.name===page)"))
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(97, "1.0.4: BLUEPRINTS the game didn't write down: hold a row and it is yours (hold again: not), the game's word "
          "beats a mark, the ones every player has from the start, the list file (the Fabrication Kiosk's import), "
          "EMPTY LIST")
def _():
    import json as _json
    from handdeck import panel, model, bpstore, mock_game as MG
    bpstore.CONTRACTS_URL = "http://127.0.0.1:9/none.json"
    live, home, line = _bp_world()
    cpath = os.path.join(home, "contracts_cache.json")
    c = _json.load(open(cpath))
    c["default"] = ["RN-7s", 5, ""]                     # everyone has RN-7s (and junk is ignored)
    _json.dump(c, open(cpath, "w"))
    cid = "48c283cc-ab8f-45a8-ba52-20913315b90c"
    b = bpstore.Blueprints(home, lambda: [live], LOG.append, "test")
    panel.BP = b
    b.start()
    res = {"ready": _bp_wait(b)}
    m = dict(b.mission(cid))
    res["a starter blueprint counts as yours"] = m.get("RN-7s") == "default" and m.get("Marlin") is False
    model.set_style("handdeck")
    panel.relayout("INFO")
    f = MG.api_pb2.TelemetryStreamResponse()
    f.actor.state.player_name = "x"
    f.actor.state.tracked_contract.revision = 1
    dt = f.actor.state.tracked_contract.details
    dt.title, dt.giver_name, dt.contract_id = "Ship In Distress", "Battaglia", cid
    tele = types.SimpleNamespace(frame=f, allowed=set(), status="streaming")
    deck = M.Deck({"locked": False, "hold_s": 0.5, "click": False}, tele)
    deck.open_bplist()
    panel.render(deck.ui, f, set(), "streaming")
    L = panel.LAYOUT
    rows = {n: b_ for b_, n, _h in L.bp_rows}
    res["the mission's 4 rows can be held"] = sorted(rows) == ["Lawson Mining Laser", "Marlin", "RN-7s", "S00 Hofstede"]
    bx = rows.get("Marlin", (0, 0, 0, 0))
    hit = L.hit((bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2)
    res["a tap on a row hits it, not the key under it"] = hit == ("bprow", "Marlin") and L.near(hit, bx[0] - 10, bx[1], 20)
    res["a row wants holding (at least 1 s)"] = deck.press(hit, False) == "hold" and not b.is_owned("Marlin") \
        and deck.hold_for(hit) >= 1.0
    deck.ui["hold"] = (hit, 0.5)
    half = panel.render(deck.ui, f, set(), "streaming")
    deck.ui["hold"] = None
    deck.press(hit, True)
    res["held: marked as yours, said on the panel"] = b.owned_how("Marlin") == "you" and "MARKED AS YOURS" in deck.ui.get("toast", "")
    d = _json.load(open(os.path.join(home, "blueprints_LIVE.json")))
    mk = [e for e in d["owned"] if e["n"] == "Marlin"]
    res["kept in the list file (the Kiosk reads it as owned)"] = len(mk) == 1 and mk[0].get("m") == 1 and bool(mk[0].get("t"))
    res["not under RECENTLY RECEIVED"] = "Marlin" not in [n for n, _t, _new in b.recent(10)]
    img = panel.render(deck.ui, f, set(), "streaming")
    res["the row moved down, its press stays with it"] = L.box(hit) is not None and L.box(hit) != bx
    res["the row says OWNED (YOU)"] = dict((n, h) for _b, n, h in L.bp_rows).get("Marlin") == "you"
    deck.press(("bprow", "RN-7s"), True)
    res["a starter held: NOT YET (YOU), not yours"] = b.owned_how("RN-7s") is False and b.is_denied("RN-7s") \
        and "MARKED AS NOT YOURS" in deck.ui["toast"]
    deck.press(("bprow", "RN-7s"), True)
    res["... held again: every player's again"] = b.owned_how("RN-7s") == "default" and "BACK TO WHAT THE GAME SAYS" in deck.ui["toast"]
    deck.press(("bprow", "Marlin"), True)
    res["held again: the mark is off"] = b.owned_how("Marlin") is False and "MARK IS OFF" in deck.ui["toast"]
    deck.press(("bprow", "Marlin"), True)                  # marked again, then the game gives it
    with open(os.path.join(live, "Game.log"), "a") as fh:
        fh.write(line % ("2026-12-26T09:00:00.000Z", "Marlin"))
    time.sleep(1.6)
    res["the game gives it: its word replaces the mark, and it is NEW"] = b.owned_how("Marlin") == "log" \
        and b.take_events() == ["Marlin"]
    deck.press(("bprow", "Marlin"), True)                  # Šogi, 1.0.4-test.5: "I must be able to say I don't have it"
    d = _json.load(open(os.path.join(home, "blueprints_LIVE.json")))
    res["the game's one held: NOT YET (YOU), and the Kiosk's import doesn't get it"] = b.owned_how("Marlin") is False \
        and b.is_denied("Marlin") and "MARKED AS NOT YOURS" in deck.ui["toast"] \
        and "Marlin" not in [e["n"] for e in d["owned"]] and [e["n"] for e in d.get("denied", [])] == ["Marlin"]
    said = panel.render(dict(deck.ui, toast_until=time.time() + 5), f, set(), "streaming")   # (the bench's Deck has its own clock)
    quiet = dict(deck.ui, toast="", toast_until=0)
    res["... and the panel says so over the list (Šogi, 1.0.4-test.5: nothing showed)"] = \
        said.convert("RGB").tobytes() != panel.render(quiet, f, set(), "streaming").convert("RGB").tobytes()
    denied_img = said
    deck.press(("bprow", "Marlin"), True)
    res["held again: back to the game's word"] = b.owned_how("Marlin") == "log" and not b.is_denied("Marlin")
    deck.press(("bprow", "Marlin"), True)                  # not yours again, and then the game gives it once more
    with open(os.path.join(live, "Game.log"), "a") as fh:
        fh.write(line % ("2099-01-01T00:00:00.000Z", "Marlin"))
    time.sleep(1.6)
    res["the game gives it after you said no: its word wins, and it is NEW"] = b.owned_how("Marlin") == "log" \
        and not b.is_denied("Marlin") and b.take_events() == ["Marlin"]
    deck.press(("bprow", "Lawson Mining Laser"), True)
    b.toggle_mark("Arbor MH1 Mining Laser")                # the game's (not on this mission): you say no
    b.close()
    b2 = bpstore.Blueprints(home, lambda: [live], LOG.append, "test")
    b2.start()
    _bp_wait(b2)
    res["next start: your marks, your no and the starters kept"] = b2.owned_how("Lawson Mining Laser") == "you" \
        and b2.owned_how("RN-7s") == "default" and b2.is_denied("Arbor MH1 Mining Laser")
    b2.toggle_mark("Arbor MH1 Mining Laser")
    res["... your no taken back after a restart: the game's entry was kept"] = b2.owned_how("Arbor MH1 Mining Laser") == "log"
    b2.toggle_mark("Arbor MH1 Mining Laser")
    b2.reset()
    _bp_wait(b2)
    res["EMPTY LIST: your marks and your no go, starters stay"] = b2.owned_how("Lawson Mining Laser") is False \
        and not b2.is_denied("Arbor MH1 Mining Laser") and b2.owned_how("RN-7s") == "default"
    b2.close()
    deck.ui["page"] = "INFO"
    panel.render(deck.ui, f, set(), "streaming")
    res["the rows are gone with the list"] = panel.LAYOUT.bp_rows == []
    parts = panel.bp_sections(None)
    res["the list ends with the ones every player has from the start"] = parts[-1][0] == "start" \
        and parts[-1][1][-1] == ("start", "RN-7s")
    live3, home3, _l3 = _bp_world()                  # a mission table with no "default": HandDeck's own list of them
    b3 = bpstore.Blueprints(home3, lambda: [live3], LOG.append, "test")
    b3.start()
    _bp_wait(b3)
    panel.BP = b3
    st = b3.starters()
    sm = b3.summary(None)
    deck.open_bplist()
    deck.ui["bp_page"] = panel.bp_pages(None) - 1     # the last page of the list
    last = panel.render(deck.ui, None, set(), "streaming")
    res["no \"default\" in the table: the 8 HandDeck knows, counted as OWNED"] = len(st) == 8 and "P4-AR Rifle" in st \
        and b3.owned_how("S-38 Pistol") == "default" and sm["known"] == len(b3.owned) + 8
    b3.close()
    panel.BP = None
    for name, im in (("bp-hold-row", half), ("bp-marked", img), ("bp-starters", last), ("bp-not-yours", denied_img)):
        im.save(os.path.join(tempfile.gettempdir(), "hd-test-%s.png" % name))
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(96, "1.0.4: a plugin with a blank name (Elgato's own Tutorial) gets its category; when the game doesn't do a "
          "press, the panel says why in plain words, and what to turn on in the game when it refuses actions "
          "(Game Telemetry Actions), over the keys when it is too long for the header")
def _():
    import json as _json
    from handdeck import sdplugins, telemetry, panel, model
    res = {}
    d = tempfile.mkdtemp()
    pdir = os.path.join(d, "com.elgato.tutorial.sdPlugin")
    os.makedirs(pdir)
    with open(os.path.join(pdir, "manifest.json"), "w", encoding="utf-8") as f:
        _json.dump({"UUID": "com.elgato.tutorial", "Name": " ", "Category": "Tutorial", "Author": "Elgato Systems",
                    "Version": "1.0.4.3", "SDKVersion": 2, "CodePath": "app.html", "Icon": "icons/info",
                    "OS": [{"Platform": "windows", "MinimumVersion": "10"}], "Software": {"MinimumVersion": "5.0"},
                    "Actions": [{"UUID": "com.elgato.tutorial.pages", "Name": " Pages ", "VisibleInActionsList": False,
                                 "States": [{"Image": "x"}]}]}, f)
    m = sdplugins.Manifest(pdir)
    res["a blank name becomes the category"] = m.name == "Tutorial" and m.category == "Tutorial"
    res["... an action's name is trimmed"] = list(m.actions.values())[0].name == "Pages"
    t, secs = telemetry.say("GEAR", "FILTERED")
    res["FILTERED: the game refused it, and what to turn on"] = t.startswith("GEAR: THE GAME REFUSED IT") and \
        "GAME TELEMETRY ACTIONS = YES" in t and secs >= 6
    res["MAP_INACTIVE, RATE_LIMITED: plain words"] = telemetry.say("GEAR", "MAP_INACTIVE")[0] == "GEAR: NOT POSSIBLE WHERE YOU ARE NOW" \
        and telemetry.say("GEAR", "RATE_LIMITED")[0].endswith("AGAIN IN A MOMENT")
    res["... an answer it doesn't know: its own name"] = telemetry.say("GEAR", "DEADLINE_EXCEEDED")[0] == "GEAR: DEADLINE_EXCEEDED"
    t, secs = telemetry.say("AGREE", "FILTERED", True)
    res["the game did other actions: a refusal is for that one, no setting to turn on"] = \
        t == "AGREE: THE GAME DIDN'T ALLOW THIS ONE" and secs < 6

    # a press on a game key: linked, but the game takes no action at all (Game Telemetry Actions = No)
    old_style = model.STYLE
    model.set_style("handdeck")
    panel.relayout("PILOT")

    class T:
        allowed = set()
        frame = None
        fired = []

        def fire(self, act, hold_ms=None, done=None):
            self.fired.append(act)
            if done:
                done("FILTERED")
    tele = T()
    deck = M.Deck({"locked": False, "hold_s": 0.5, "click": False}, tele)
    deck.ui["page"] = "PILOT"
    said = []
    deck.toast = lambda text, secs=2.0: said.append((text, secs))
    gi = [i for i, k in enumerate(model.PAGES["PILOT"]) if k and k.get("kind") == "trigger" and not k.get("hold")][0]
    deck.press(("btn", gi), False)
    res["the game takes no actions: the panel says what to turn on (%s)" % (said[-1][0][:40] if said else "-")] = \
        bool(said) and "THE GAME TAKES NO ACTIONS" in said[-1][0] and "GAME TELEMETRY ACTIONS = YES" in said[-1][0] \
        and said[-1][1] >= 6 and not tele.fired
    tele.allowed = {k["action"] for k in model.PAGES["PILOT"] if k and k.get("kind") == "trigger"}
    said.clear()
    deck.press(("btn", gi), False)
    res["the game refuses one (FILTERED): the panel says so, and what to turn on"] = bool(said) and tele.fired and \
        "THE GAME REFUSED IT" in said[-1][0] and said[-1][1] >= 6
    tele.acted = True                          # the game did other actions (Šogi's AGREE emote, 1.0.4-test.4)
    said.clear()
    tele._last = 0
    deck.press(("btn", gi), False)
    res["... after other actions worked: just that it didn't allow this one"] = bool(said) and \
        "DIDN'T ALLOW THIS ONE" in said[-1][0] and "TELEMETRY ACTIONS" not in said[-1][0]
    model.set_style(old_style)
    # a long message shows over the keys, the header keeps short ones
    old = model.STYLE
    model.set_style("handdeck")
    panel.relayout("PILOT")
    import time as _t
    ui = {"page": "PILOT", "values": {}, "views": {}, "toast": "GEAR: THE GAME REFUSED IT · " + telemetry.ACTIONS_SETTING,
          "toast_until": _t.time() + 5}
    a = panel.render(ui, None, None, "demo")
    ui2 = dict(ui, toast_until=0)
    b = panel.render(ui2, None, None, "demo")
    c0 = panel.LAYOUT.cells[0]
    diff = sum(1 for x in range(int(c0[0]) + 10, int(c0[2]), 7) for y in range(int(c0[1]) + 4, int(c0[1]) + 60, 5)
               if a.getpixel((x, y)) != b.getpixel((x, y)))
    res["a long message shows over the top keys (%d points differ)" % diff] = diff > 20
    model.set_style(old)
    panel.relayout(model.first_page())
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(98, "1.0.4: the BLUEPRINTS page (Šogi, 1.0.4-test.6: seven pages, BACK threw him out, PAGE did NEXT, RESET "
          "said nothing): every part on pages of its own, named in the header with PAGE x / y; < BACK a page back and "
          "NEXT > a page on, dimmed at the ends; GO TO the next part; EMPTY LIST says what it does when touched, empties "
          "when held 3 s, then UNDO for 59 s (with what the game gave since); a drawn tick; only characters Bahnschrift has")
def _():
    import json as _json
    import re as _re
    from PIL import ImageDraw, ImageFont
    from handdeck import panel, model, bpstore, mock_game as MG
    bpstore.CONTRACTS_URL = "http://127.0.0.1:9/none.json"
    live, home, line = _bp_world()
    cid = "5b0c1f7e-2a44-4f7c-9a61-3d2f8c1e9b10"
    names = ["Reward %02d" % k for k in range(14)]
    cpath = os.path.join(home, "contracts_cache.json")
    c = _json.load(open(cpath))
    c["c"][cid] = ["Shubin_PurchaseOrder_Large", list(range(len(c["names"]), len(c["names"]) + 14))]
    c["names"] += names
    _json.dump(c, open(cpath, "w"))
    with open(os.path.join(live, "Game.log"), "a") as fh:
        for k in range(6):                                   # 6 of the mission's 14 from the game, and 12 others
            fh.write(line % ("2026-12-25T06:%02d:00.000Z" % k, names[8 + k]))
        for k in range(12):
            fh.write(line % ("2026-12-25T07:%02d:00.000Z" % k, "Other %02d" % k))
    b = bpstore.Blueprints(home, lambda: [live], LOG.append, "test")
    panel.BP = b
    b.start()
    res = {"ready": _bp_wait(b)}
    b.toggle_mark(names[0])                                  # and one marked by hand
    old_style = model.STYLE
    model.set_style("handdeck")
    panel.relayout("INFO")
    f = MG.api_pb2.TelemetryStreamResponse()
    f.actor.state.player_name = "x"
    f.actor.state.tracked_contract.revision = 1
    dt = f.actor.state.tracked_contract.details
    dt.title, dt.giver_name, dt.contract_id = "Lrg. Purchase Order: Ship Mined Ore", "Shubin Interstellar", cid
    tele = types.SimpleNamespace(frame=f, allowed=set(), status="streaming")
    deck = M.Deck({"locked": False, "hold_s": 0.5, "click": False}, tele)
    deck.ui["page"] = "PILOT"
    deck.open_bplist()
    plan = deck._bp_plan()
    shape = [(p[1], len(p[2])) for p in plan]
    res["4 pages: the mission's 14 on two, one page of the newest, the starters %s" % shape] = \
        shape == [("mission", 8), ("mission", 6), ("recent", 8), ("start", 8)]
    drawn = []
    orig = ImageDraw.ImageDraw.text

    def rec(self, xy, text, *a, **k):
        drawn.append(str(text))
        return orig(self, xy, text, *a, **k)

    pics, said = {}, {}
    ImageDraw.ImageDraw.text = rec
    try:
        for n in range(len(plan)):
            deck.ui["bp_page"] = n
            del drawn[:]
            pics[n] = panel.render(dict(deck.ui, toast="", toast_until=0), f, set(), "streaming")
            said[n] = list(drawn)
        deck.ui["bp_page"] = 0
        all_text = [t for n in said for t in said[n]]
        c12 = panel.LAYOUT.grid4[12]
        spot = (int(c12[0]) + 12, int((c12[1] + c12[3]) / 2))
        res["page 1: PAGE 1 / 4, THIS MISSION CAN GIVE, the mission, HOLD A ROW, GO TO RECENT, EMPTY LIST AFTER A WIPE "
            "with a HOLD ring"] = all(t in said[0] for t in ("PAGE 1 / 4", "THIS MISSION CAN GIVE", "HOLD A ROW TO CHANGE IT",
                                                              "GO TO", "RECENT", "EMPTY LIST", "AFTER A WIPE", "HOLD",
                                                              "< BACK", "NEXT >")) \
            and any(t.startswith("LRG. PURCHASE ORDER") for t in said[0])
        res["the mission's owned ones (NOT YET first) with a drawn tick, OWNED (YOU) for the mark"] = "PAGE 2 / 4" in said[1] \
            and "OWNED" in said[1] and "NOT YET" not in said[1] and "OWNED (YOU)" in said[0] + said[1] \
            and not any("\u2713" in t for t in all_text)
        res["page 3: RECENTLY RECEIVED, GO TO STARTERS; page 4: EVERY PLAYER ..., just OWNED, GO TO MISSION"] = \
            "RECENTLY RECEIVED" in said[2] and "STARTERS" in said[2] and "PAGE 4 / 4" in said[3] \
            and "EVERY PLAYER HAS THESE FROM THE START" in said[3] and "OWNED" in said[3] and "MISSION" in said[3] \
            and not any("(STARTER)" in t for t in all_text)
        res["a mark made today isn't under RECENTLY RECEIVED"] = names[0] not in [n for n, _t, _new in b.recent(50)]
        res["< BACK dimmed on the first page, NEXT > on the last"] = pics[0].getpixel(spot) != pics[1].getpixel(spot) \
            and pics[3].getpixel((int(panel.LAYOUT.grid4[15][0]) + 12, spot[1])) != pics[2].getpixel((int(panel.LAYOUT.grid4[15][0]) + 12, spot[1]))

        def go(i):
            deck.press(("btn", i), False)
            return deck.ui["bp_page"]
        seq = [go(12), go(15), go(15), go(15), go(15), go(12)]
        res["< BACK on page 1 stays, NEXT > to the last and no further, < BACK a page back %s" % seq] = \
            seq == [0, 1, 2, 3, 3, 2] and deck.ui["page"] == "BPLIST"
        deck.ui["bp_page"] = 0
        jumps = [go(13) for _ in range(4)]
        deck.ui["bp_page"] = 1
        res["GO TO: the next part, after the last the first %s; from the mission's 2nd page: RECENT" % jumps] = \
            jumps == [2, 3, 0, 2] and go(13) == 2
        # the day after: your mark and your "not mine" look like the rest (Šogi, 1.0.4-test.6: one look for all)
        b.toggle_mark(names[8])                              # the game's: not yours (NOT YET (YOU) today)
        deck.ui["bp_page"] = 0
        del drawn[:]
        panel.render(dict(deck.ui, toast="", toast_until=0), f, set(), "streaming")
        res["today: NOT YET (YOU) on the one you said isn't yours"] = "NOT YET (YOU)" in drawn
        y = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 86400))
        b.owned[bpstore._norm(names[0])]["t"] = y
        b.denied[bpstore._norm(names[8])]["t"] = y
        seen = []
        for n in (0, 1):
            deck.ui["bp_page"] = n
            del drawn[:]
            panel.render(dict(deck.ui, toast="", toast_until=0), f, set(), "streaming")
            seen += drawn
        rec = {n: t for n, t, _new in b.recent(50)}
        res["the next day: OWNED and NOT YET without (YOU), your mark under RECENTLY RECEIVED with its day"] = \
            not any("(YOU)" in t for t in seen) and "OWNED" in seen and "NOT YET" in seen \
            and rec.get(names[0]) == y and not b.marked_today(names[0]) and b.owned_how(names[0]) == "you"
        b.toggle_mark(names[8])                              # back to the game's word
        deck.ui["bp_page"] = 1
        n0 = len(b.owned)
        r = deck.press(("btn", 14), False)
        res["EMPTY LIST touched: held 3 s, it says what it does and that UNDO takes it back; nothing gone yet"] = \
            r == "hold" and deck.hold_for(("btn", 14)) == 3.0 and "KEEP HOLDING" in deck.ui["toast"] \
            and "UNDO" in deck.ui["toast"] and len(b.owned) == n0 > 0
        deck.press(("btn", 14), True)
        res["held: empty, said so, back on page 1, the key is UNDO"] = not b.owned and "LIST EMPTIED" in deck.ui["toast"] \
            and deck.ui["bp_page"] == 0 and panel.bp_action(14) == ("undo",) and 55 < b.undo_left() <= 59
        del drawn[:]
        pics["undo"] = panel.render(dict(deck.ui, toast="", toast_until=0), f, set(), "streaming")
        res["the UNDO key counts down"] = "UNDO" in drawn and any(_re.fullmatch(r"\d+ S LEFT", t) for t in drawn)
        s1 = deck.signature()
        b._undo = (b._undo[0] - 1.0,) + b._undo[1:]
        res["... and the panel is drawn again each second"] = deck.signature() != s1
        with open(os.path.join(live, "Game.log"), "a") as fh:
            fh.write(line % ("2099-01-01T00:00:00.000Z", "Fresh One"))
        time.sleep(1.6)
        got = b.owned_how("Fresh One")
        r = deck.press(("btn", 14), False)
        d = _json.load(open(os.path.join(home, "blueprints_LIVE.json")))
        res["UNDO is a tap: the list as it was (the mark too), the one received meanwhile kept, saved"] = \
            got == "log" and r == "done" and b.owned_how(names[0]) == "you" and b.owned_how(names[8]) == "log" \
            and b.owned_how("Fresh One") == "log" and "BACK AS IT WAS" in deck.ui["toast"] \
            and panel.bp_action(14) == ("reset",) and d["since"] == "" and len(d["owned"]) == n0 + 1
        b.reset()
        b._undo = (time.time() - 1,) + b._undo[1:]
        r = deck.press(("btn", 14), False)
        res["too late: no UNDO, and a tap on EMPTY LIST only says what it does"] = b.undo_left() == 0 \
            and not b.undo_reset() and r == "hold" and "KEEP HOLDING" in deck.ui["toast"] and not b.owned
        del drawn[:]
        none = panel.render(dict(deck.ui, toast="", toast_until=0), None, set(), "streaming")
        res["no contract tracked: its page says so, and how to get one"] = "NO CONTRACT TRACKED" in drawn \
            and any(t.startswith("TRACK ONE IN THE GAME") for t in drawn)
        all_text += drawn
    finally:
        ImageDraw.ImageDraw.text = orig
    b.close()
    panel.BP = None
    # every character the panel draws must be one Bahnschrift (HandDeck's font on Windows) has: it has no tick mark
    ok_chars = set("\u00b0\u00b3\u00b7\u2013\u2014\u2026\u0160\u0161\u010c\u010d\u0106\u0107\u0110\u0111\u017d\u017e")
    odd = sorted({ch for t in all_text for ch in t if ord(ch) > 127 and ch not in ok_chars})
    res["every character drawn here is one Bahnschrift has %s" % odd] = not odd
    src = set()
    app = os.path.join(os.path.dirname(HERE), "app", "handdeck")
    for n in sorted(os.listdir(app)):
        if n.endswith(".py") or n.endswith(".json"):
            txt = open(os.path.join(app, n), encoding="utf-8").read()
            src |= {ch for ch in txt if ord(ch) > 127} | {chr(int(h, 16)) for h in _re.findall(r"\\u([0-9a-fA-F]{4})", txt)}
    for n in sorted(os.listdir(os.path.join(app, "decks"))):
        txt = open(os.path.join(app, "decks", n), encoding="utf-8").read()
        src |= {ch for ch in txt if ord(ch) > 127}
    odd = sorted(ch for ch in src if ch not in ok_chars)
    res["the code has no other character outside ASCII (a new one: check Bahnschrift first) %s" % odd] = not odd
    fp = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", "bahnschrift.ttf")
    if os.path.exists(fp):                  # on Windows: the font itself (a missing glyph draws as its "no glyph" box)
        ft = ImageFont.truetype(fp, 24)
        box = lambda ch: (ft.getmask(ch).size, bytes(ft.getmask(ch)))
        none_box = box("\ue000")
        lack = sorted(ch for ch in ok_chars if box(ch) == none_box)
        res["Bahnschrift on this PC has them all %s, and lacks the tick (so the check sees a missing one)" % lack] = \
            not lack and box("\u2713") == none_box
    else:
        LOG.append("(#98: Bahnschrift is not on this machine: its own glyphs are checked on Windows)")
    model.set_style(old_style)
    panel.relayout(model.first_page())
    for k, im in pics.items():
        im.save(os.path.join(tempfile.gettempdir(), "hd-test-bp-page-%s.png" % k))
    none.save(os.path.join(tempfile.gettempdir(), "hd-test-bp-no-contract.png"))
    bad = [k for k, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(99, "1.0.5 plan (in 1.0.4-test.8): your Stream Deck profile opens and works: a grey key keeps its picture, "
          "action and settings (and works once you add its plugin); Open and Website keys; a Multi Action (Switch) runs "
          "its plugin steps and waits, one after another, but one with a key press or a game action stays grey; an Open "
          "key needs a hold the first time; Use these plugins in HandDeck; the editor reads a profile the same way")
def _():
    import json as _json
    import shutil
    import subprocess
    import io as _io
    from PIL import Image, ImageDraw
    from handdeck import streamdeck as SD, sdplugins as S, model as Mo, panel as P, customize as CZ
    res = {}
    MS, MU, DL = SD.MULTI_SWITCH, SD.MULTI, SD.MULTI_DELAY

    def png(c):
        b = _io.BytesIO()
        Image.new("RGBA", (72, 72), c).save(b, "PNG")
        return b.getvalue()
    pics = {"a.png": png((200, 40, 40, 255)), "b.png": png((40, 200, 40, 255)), "c.png": png((40, 40, 200, 255)),
            "d.png": png((200, 200, 40, 255))}
    top = {"Name": "Mine", "Device": {"Model": "20GBD9901"}, "Pages": {"Pages": ["p1"]}}
    page = {"Name": "Main", "Controllers": [{"Type": "Keypad", "Actions": {
        "0,0": {"UUID": MS, "State": 1, "Name": "Multi Action Switch", "States": [{"Image": "a.png"}, {"Image": "b.png"}],
                "Actions": [{"Actions": [{"UUID": "com.handdeck.test.toggle", "Settings": {"x": 1}, "State": 1},
                                         {"UUID": DL, "Settings": {"delay": 400}}, {"UUID": "com.handdeck.test.counter"}]},
                            {"Actions": [{"UUID": "com.handdeck.test.toggle", "State": 0}]}]},
        "1,0": {"UUID": MU, "States": [{"Title": "Macro"}], "Actions": [{"Actions": [
            {"UUID": "com.elgato.streamdeck.system.hotkey", "Settings": {}}, {"UUID": "com.handdeck.test.counter"}]}]},
        "2,0": {"UUID": SD.SYS_OPEN, "Name": "Open", "States": [{"Image": "c.png"}],
                "Settings": {"path": '"C:\\Users\\x\\AppData\\Local\\Discord\\Update.exe" --processStart Discord.exe'}},
        "3,0": {"UUID": SD.SYS_WEB, "Name": "Website", "States": [{}], "Settings": {"openInBrowser": True,
                                                                                  "path": "https://www.elgato.com/x"}},
        "0,1": {"UUID": "com.other.status", "Name": "Status", "Settings": {"a": 1}, "States": [{"Image": "d.png"}]},
        "1,1": {"UUID": SD.SYS_WEB, "States": [{"Title": "LIGHT"}], "Settings": {"openInBrowser": False,
                                                                               "path": "http://192.168.1.5/light?on=1"}},
        "2,1": {"UUID": MU, "Actions": [{"Actions": [{"UUID": "com.cloudimperiumgames.stardeck.trigger",
                                                      "Settings": {"action_name": "v_toggle_qdrive_engagement"}}]}]}}},
        {"Type": "Encoder", "Actions": {"0,0": {"UUID": "com.handdeck.test.counter", "Name": "Counter"}}}]}
    have = {"com.handdeck.test."}
    look = lambda a: next((x[:-1] for x in sorted(have) if a.startswith(x)), None)
    old = SD.PLUGIN_LOOKUP, SD.PICTURES
    SD.PLUGIN_LOOKUP, SD.PICTURES = look, (lambda raw, rel, name, tags: "pack:test/" + rel if raw else None)
    try:
        d = SD.clean(SD.from_manifests(top, lambda pid: page, "Mine", lambda pid, rel: pics.get(rel)))
    finally:
        SD.PLUGIN_LOOKUP, SD.PICTURES = old
    k = d["pages"][0]["keys"]
    dial = d["pages"][0]["dials"][0]
    res["a Multi Action Switch: both lists (plugin steps, a wait), both pictures, the list it was at"] = \
        k[0]["kind"] == "multi" and k[0].get("switch") and k[0].get("state") == 1 and bool(k[0].get("ctx")) \
        and k[0]["lists"] == [[{"action": "com.handdeck.test.toggle", "settings": {"x": 1}, "state": 1}, {"delay": 400},
                               {"action": "com.handdeck.test.counter", "settings": {}}],
                              [{"action": "com.handdeck.test.toggle", "settings": {}, "state": 0}]] \
        and k[0]["icons"] == ["pack:test/a.png", "pack:test/b.png"] and k[0]["icon"] == "pack:test/b.png"
    res["one with a key press stays grey and says why; one with a game action too (CIG's rules)"] = \
        {f: v for f, v in k[1].items() if f != "ctx"} == {"kind": "foreign", "label": "MACRO", "why": "KEY PRESSES"} \
        and k[6]["kind"] == "foreign" \
        and k[6]["why"] == "GAME STEPS"
    res["Open: named by what it opens (Discord), its picture"] = k[2]["kind"] == "open" and k[2]["label"] == "DISCORD" \
        and k[2]["path"].endswith("--processStart Discord.exe") and k[2]["icon"] == "pack:test/c.png"
    res["Website: named by its site; in the background when the Stream Deck says so"] = \
        k[3] == {"kind": "web", "label": "ELGATO.COM", "url": "https://www.elgato.com/x"} \
        and k[5] == {"kind": "web", "label": "LIGHT", "url": "http://192.168.1.5/light?on=1", "bg": True}
    res["a grey key keeps its picture, action, settings and own id"] = k[4]["kind"] == "foreign" and \
        k[4]["action"] == "com.other.status" and k[4]["settings"] == {"a": 1} and k[4]["icon"] == "pack:test/d.png" \
        and bool(k[4].get("ctx"))
    res["a plugin's dial: grey, DIAL: NOT YET"] = dial["kind"] == "foreign" and dial.get("why") == "DIAL"
    d2 = SD.clean(_json.loads(_json.dumps(d)))
    res["deck.json keeps all of it"] = d2 == d
    lv = SD.live(d, look)
    res["live: the Multi Action knows its plugin and is ready; the grey key stays grey"] = lv["pages"][0]["keys"][0]["ready"] \
        and lv["pages"][0]["keys"][0]["lists"][0][0]["plugin"] == "com.handdeck.test" and lv["pages"][0]["keys"][4]["kind"] == "foreign"
    have.add("com.other.")
    lv2 = SD.live(d, look)["pages"][0]["keys"][4]
    res["... its plugin added: the grey key works, same id, settings and picture"] = lv2["kind"] == "plugin" and \
        lv2["plugin"] == "com.other" and lv2["ctx"] == k[4]["ctx"] and lv2["settings"] == {"a": 1} and lv2["icon"] == k[4]["icon"]
    have.discard("com.other.")
    nolook = SD.live(d, lambda a: None)["pages"][0]["keys"][0]
    res["a Multi Action without its plugin: not ready, says which"] = not nolook["ready"] and \
        nolook["needs"] == ["com.handdeck.test.counter", "com.handdeck.test.toggle"]
    # the editor reads a profile the same way (its own JavaScript copy of the converter)
    node = shutil.which("node")
    if node:
        html = open(os.path.join(os.path.dirname(HERE), "app", "handdeck", "editor", "index.html"), encoding="utf-8").read()
        a = html.index('const PLUGIN="com.cloudimperiumgames.stardeck."')
        b = html.index("function mapKey(")
        js = "const newCtx=()=>'c0ffee00c0ffee00';const ID_RE=/^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$/;" + html[a:b] + \
             "const S=" + _json.dumps({"a": page["Controllers"][0]["Actions"]["0,0"], "b": page["Controllers"][0]["Actions"]["1,0"],
                                       "c": page["Controllers"][0]["Actions"]["2,1"], "cmd": k[2]["path"]}) + ";" + \
             "console.log(JSON.stringify({m:multiKey(S.a,null),x:multiKey(S.b,'Macro'),g:multiKey(S.c,null),o:openName(S.cmd)," \
             "w:webName('https://www.elgato.com/x'),e:webName('microsoft-edge:'),f:foreignKey('com.other.status',{a:1},'Status')}))"
        js = js.replace("const PLUGIN=", "var PLUGIN=", 1)
        r = subprocess.run([node, "-e", js], capture_output=True, text=True, timeout=30)
        try:
            j = _json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            j = {"error": (r.stderr or r.stdout)[-300:]}
        mk = dict(k[0])
        for f in ("ctx", "icon", "icons", "title"):
            mk.pop(f, None)
        jm = dict(j.get("m") or {})
        jm.pop("ctx", None)
        res["the editor's copy reads it the same: Multi Action, grey ones and why, names %s" % (j.get("error") or "")] = \
            jm == mk and j.get("x") == {"kind": "foreign", "label": "MACRO", "why": "KEY PRESSES"} and \
            (j.get("g") or {}).get("why") == "GAME STEPS" and j.get("o") == "Discord" and j.get("w") == "elgato.com" \
            and j.get("e") == "microsoft-edge" and j.get("f") == {"kind": "foreign", "label": "STATUS", "action": "com.other.status",
                                                                  "settings": {"a": 1}, "title": "Status"}
    # the plugin host runs a Multi Action's steps (a pretend connection to the plugin)
    home = _plugin_home()
    h = S.Host(home, lambda m: None, "test")
    sent = []

    class Conn:
        def send(self, t):
            sent.append(_json.loads(t))
            return True

        def close(self):
            pass
    mk = SD.live(d, look)["pages"][0]["keys"][0]
    steps = []
    for li, lst in enumerate(mk["lists"]):
        for si, st in enumerate(lst):
            if st.get("plugin"):
                steps.append({"ctx": SD.step_ctx(mk["ctx"], li, si), "plugin": st["plugin"], "action": st["action"],
                              "page": "Main", "settings": st.get("settings"), "in_multi": True})
    try:
        h.set_layout(steps)
        lists = [[{"delay": st["delay"]} if "delay" in st else {"ctx": SD.step_ctx(mk["ctx"], li, si), "state": st.get("state")}
                  for si, st in enumerate(lst)] for li, lst in enumerate(mk["lists"])]
        res["its plugin not running: a note, nothing runs"] = h.run_multi(mk["ctx"], lists, True, 1) in ("PLUGIN STARTING", "PLUGIN STOPPED") \
            and not h.runs
        h.procs["com.handdeck.test"].conn = Conn()
        h.set_visible({x["ctx"] for x in steps})
        appear = [m for m in sent if m["event"] == "willAppear"]
        res["its steps appear with it, as steps of a Multi Action (no place of their own)"] = len(appear) == 3 and \
            all(m["payload"]["isInMultiAction"] and "coordinates" not in m["payload"] for m in appear)
        del sent[:]
        t0 = time.time()
        r1 = h.run_multi(mk["ctx"], lists, True, 1)
        h.tick(t0 + 0.01)
        ev1 = [(m["event"], m["action"].rsplit(".", 1)[-1], m["payload"].get("userDesiredState")) for m in sent]
        res["a Switch at its second list runs that one first, then the other %s" % ev1] = r1 is None and \
            ev1 == [("keyDown", "toggle", 0), ("keyUp", "toggle", 0)] and h.multi_state(mk["ctx"], 1) == 0
        del sent[:]
        h.run_multi(mk["ctx"], lists, True, 1)
        h.tick(time.time() + 0.01)
        first = [(m["event"], m["action"].rsplit(".", 1)[-1]) for m in sent]
        h.tick(time.time() + 0.45)
        after = [(m["event"], m["action"].rsplit(".", 1)[-1]) for m in sent]
        res["... its first list: a step, the 0.4 s wait, the next step %s" % after] = \
            first == [("keyDown", "toggle"), ("keyUp", "toggle")] and after[2:] == [("keyDown", "counter"), ("keyUp", "counter")] \
            and sent[0]["payload"]["userDesiredState"] == 1 and h.multi_state(mk["ctx"], 1) == 1
    finally:
        h.stop()
    # on the panel and in a press
    img = Image.new("RGBA", (420, 200), (0, 0, 0, 255))
    dd = ImageDraw.Draw(img)
    model_style = Mo.STYLE
    try:
        from handdeck import icons as _ic
        old_get = _ic.get
        _ic.get = lambda name, size, color: Image.new("RGBA", (size, size), (255, 0, 0, 255)) if str(name).startswith("pack:") else old_get(name, size, color)
        P._draw_sd_key(dd, img, (10, 10, 190, 190), {"kind": "open", "icon": "pack:x/y.png", "label": "X"}, False, False)
        P._draw_sd_key(dd, img, (210, 10, 390, 190), {"kind": "foreign", "icon": "pack:x/y.png", "label": "X"}, False, False,
                       "OTHER PLUGIN", dim=True)
        bright, grey = img.getpixel((100, 60))[:3], img.getpixel((300, 60))[:3]
        res["drawn with its picture; a grey key's picture greyed out (%s, %s)" % (bright, grey)] = bright[0] > 200 and grey[0] < 140
    finally:
        _ic.get = old_get
    tmp = tempfile.mkdtemp(prefix="hd-open-")
    opened = []
    tele = types.SimpleNamespace(frame=None, allowed=set(), status="streaming")
    deck = M.Deck({"locked": False, "hold_s": 0.5, "click": False, "home": tmp,
                   "open_starter": lambda a, b: opened.append((a, b))}, tele)
    Mo.set_deck(SD.live(d, lambda a: None))
    Mo.set_style("streamdeck")
    deck.ui["page"] = "Main"
    try:
        r = deck.press(("btn", 2), False)
        res["Open, the first time: a hold, and the panel says what it opens"] = r == "hold" and \
            "DISCORD: HOLD TO OPEN UPDATE.EXE" in deck.ui["toast"] and deck.hold_for(("btn", 2)) >= 1.5 and not opened
        deck.press(("btn", 2), True)
        time.sleep(0.3)
        r2 = deck.press(("btn", 2), False)
        time.sleep(0.3)
        kept = _json.load(open(os.path.join(tmp, "opened.json")))
        res["held: it opens (with its arguments), kept; the next time at once"] = r2 == "done" and \
            opened[:2] == [("C:\\Users\\x\\AppData\\Local\\Discord\\Update.exe", "--processStart Discord.exe")] * 2 \
            and kept["ok"] == [k[2]["path"]] and "OPENING DISCORD" in deck.ui["toast"]
        res["the log names only the file (a path can carry your user name)"] = any(x.startswith("open: Update.exe") for x in LOG) \
            and not any("AppData" in x for x in LOG)
        del opened[:]
        r3 = deck.press(("btn", 3), False)
        time.sleep(0.3)
        res["a web page opens at once, in your browser"] = r3 == "done" and opened == [("https://www.elgato.com/x", "")]
        res["a request in the background needs a hold first"] = deck.press(("btn", 5), False) == "hold"
        deck.press(("btn", 0), False)
        res["a Multi Action without its plugins says where to add them"] = "ADD ITS PLUGINS" in deck.ui["toast"]
        res["a grey key does nothing"] = deck.press(("btn", 4), False) == "done"
    finally:
        Mo.set_style(model_style)
    # Use these plugins in HandDeck: the Stream Deck app's copies, added in one go; HandDeck reads its pages again
    app = tempfile.mkdtemp(prefix="hd-app-")
    os.makedirs(os.path.join(app, "Elgato", "StreamDeck", "Plugins"))
    shutil.copytree(os.path.join(FIX, "com.handdeck.test.sdPlugin"),
                    os.path.join(app, "Elgato", "StreamDeck", "Plugins", "com.handdeck.test.sdPlugin"))
    old_app = os.environ.get("APPDATA")
    os.environ["APPDATA"] = app
    h2 = S.Host(tempfile.mkdtemp(prefix="hd-plug2-"), lambda m: None, "test")
    try:
        cz = CZ.Customize(tempfile.mkdtemp(prefix="hd-cz-"), lambda m: None, "test", lambda: {}, None, h2)
        st = cz.plugin_api("plugins", {})
        entry = [x for x in st["app"] if x["uuid"] == "com.handdeck.test"]
        res["the Stream Deck app's plugins say which keys they make and if they look risky"] = entry and \
            "com.handdeck.test.counter" in entry[0]["actions"] and "risky" in entry[0]
        out = cz.plugin_api("plugins_import", {"uuids": ["com.handdeck.test", "com.nothere"]})
        res["... added in one go (one that isn't there: said), and HandDeck reads its pages again"] = \
            out["added"] == ["com.handdeck.test"] and len(out["errors"]) == 1 and "com.handdeck.test" in h2.mans \
            and cz.take_apply() == ("plugins", "com.handdeck.test")
    finally:
        h2.stop()
        if old_app is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = old_app
    ed = open(os.path.join(os.path.dirname(HERE), "app", "handdeck", "editor", "index.html"), encoding="utf-8").read()
    res["the editor: the banner, the import, the grey keys turned into plugin keys"] = all(x in ed for x in (
        'id="usePl"', "Use these plugins in HandDeck", 'api("plugins_import"', "function upgradeGrey", "x.p.risky"))
    bad = [k_ for k_, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(100, "1.0.4-test.8 follow-ups: a plugin the Stream Deck Marketplace locked (its manifest only the Stream Deck app "
           "can read: Wave Link, Discord) is said so, on the key, in a press and in Customize, instead of ADD ITS "
           "PLUGINS; a grey key's press says why; the plugin's settings box fits what it shows")
def _():
    import shutil
    from handdeck import streamdeck as SD, sdplugins as S, customize as CZ, model as Mo
    res = {}
    app = tempfile.mkdtemp(prefix="hd-app-")
    pl = os.path.join(app, "Elgato", "StreamDeck", "Plugins")
    for u in ("com.elgato.wave-link", "com.elgato.discord"):
        os.makedirs(os.path.join(pl, u + ".sdPlugin"))
        with open(os.path.join(pl, u + ".sdPlugin", "manifest.json"), "wb") as f:
            f.write(b"ELGATO" + os.urandom(300))        # as the Marketplace ships them: not JSON
    shutil.copytree(os.path.join(FIX, "com.handdeck.test.sdPlugin"), os.path.join(pl, "com.handdeck.test.sdPlugin"))
    old_app = os.environ.get("APPDATA")
    os.environ["APPDATA"] = app
    h = S.Host(tempfile.mkdtemp(prefix="hd-plug3-"), lambda m: None, "test")
    old_locked = SD.LOCKED
    try:
        res["the locked ones are found and named"] = h.locked_apps() == {"com.elgato.wave-link": "Wave Link",
                                                                        "com.elgato.discord": "Discord"} \
            and h.locked_name("com.elgato.wave-link.outputcontrol") == "Wave Link" and h.locked_name("com.other.x") is None
        cz = CZ.Customize(tempfile.mkdtemp(prefix="hd-cz2-"), lambda m: None, "test", lambda: {}, None, h)
        st = cz.plugin_api("plugins", {})
        lk = {x["uuid"]: x for x in st["app"] if x.get("locked")}
        res["Customize lists them as locked, with why (not left out)"] = set(lk) == {"com.elgato.wave-link", "com.elgato.discord"} \
            and all("only the Stream Deck app" in x["problem"] for x in lk.values()) \
            and any(x["uuid"] == "com.handdeck.test" and not x.get("locked") for x in st["app"])
        SD.LOCKED = h.locked_name
        deck = {"version": 1, "name": "Mine", "deck": "plus", "cols": 4, "rows": 2, "dials": 4, "pages": [{
            "name": "Main", "label": "MAIN", "role": None, "tab": True, "dials": [None] * 4, "keys": [
                {"kind": "multi", "label": "MIC", "ctx": "c0ffee0000000009", "switch": True, "lists": [
                    [{"action": "com.elgato.wave-link.channellevel", "settings": {}}, {"action": "com.elgato.discord.mute",
                                                                                        "settings": {}, "state": 1}],
                    [{"action": "com.elgato.wave-link.channellevel", "settings": {}}]]},
                {"kind": "foreign", "label": "OUTPUT CONTR", "action": "com.elgato.wave-link.outputcontrol", "ctx": "c0ffee000000000a"},
                {"kind": "foreign", "label": "STATUS", "action": "com.other.status", "ctx": "c0ffee000000000b"},
                {"kind": "foreign", "label": "MACRO", "why": "KEY PRESSES"}, None, None, None, None]}]}
        lv = SD.live(SD.clean(deck), lambda a: None)
        k = lv["pages"][0]["keys"]
        res["live: the Multi Action knows its plugins are locked; the grey key too"] = k[0]["locked"] == ["Discord", "Wave Link"] \
            and not k[0]["ready"] and k[1]["why"] == "LOCKED" and k[1]["by"] == "Wave Link" and not k[2].get("why")
        tele = types.SimpleNamespace(frame=None, allowed=set(), status="streaming")
        dk = M.Deck({"locked": False, "hold_s": 0.5, "click": False, "home": tempfile.mkdtemp(prefix="hd-o2-")}, tele)
        style = Mo.STYLE
        Mo.set_deck(SD.clean(deck))
        Mo.set_style("streamdeck")
        dk.ui["page"] = "Main"
        try:
            said = []
            for i in range(4):
                dk.press(("btn", i), False)
                said.append(dk.ui["toast"])
            from handdeck import mock_game as MG
            dk.ui["toast"], dk.ui["toast_until"] = "", 0
            sigs = []
            for seat in ("PILOT SEAT", "CO-PILOT SEAT"):            # the game changes; the grey keys show none of it
                fr = MG.api_pb2.TelemetryStreamResponse()
                fr.actor.state.player_name = "x"
                fr.actor.state.seat_name = seat
                dk.tele.frame = fr
                sigs.append(dk.signature())
            dk.tele.frame = None
            res["a page of grey keys isn't drawn again when the game changes (it was, 15 times a second)"] = sigs[0] == sigs[1]
            res["a press says why: only in the Stream Deck app (not ADD ITS PLUGINS), its plugin isn't here, key presses"] = \
                "DISCORD AND WAVE LINK ONLY RUN IN THE STREAM DECK APP" in said[0] and "ADD ITS PLUGINS" not in said[0] \
                and "WAVE LINK ONLY RUNS IN THE STREAM DECK APP" in said[1] and "ITS PLUGIN ISN'T IN HANDDECK" in said[2] \
                and "NEVER PRESSES KEYS" in said[3]
        finally:
            Mo.set_style(style)
    finally:
        SD.LOCKED = old_locked
        h.stop()
        if old_app is None:
            os.environ.pop("APPDATA", None)
        else:
            os.environ["APPDATA"] = old_app
    # closing: nothing starts again between the plugins' stop and the host's (ShoGy AFK did, on a restart)
    h2 = S.Host(_plugin_home(), lambda m: None, "test")
    h2.set_layout([{"ctx": "c0ffee000000000c", "plugin": "com.handdeck.test", "action": "com.handdeck.test.counter",
                    "page": "Main"}])
    h2.stop()
    pr = h2.procs.get("com.handdeck.test")
    if pr is not None:
        pr.state, pr.next_try = "waiting", 0.0
        h2._run(pr, time.time())
    res["closing: a plugin isn't started again"] = pr is None or pr.popen is None
    from handdeck import panel as P
    res["the key says it: STREAM DECK APP ONLY"] = P._grey_note({"why": "LOCKED"}) == "STREAM DECK APP ONLY"
    ed = open(os.path.join(os.path.dirname(HERE), "app", "handdeck", "editor", "index.html"), encoding="utf-8").read()
    res["Customize says which plugins are locked, on the keys and above them"] = all(x in ed for x in (
        "function lockedOf", "function usePlLocked", "only the Stream Deck app can run", '"STREAM DECK APP ONLY"'))
    res["the plugin's settings box fits what it shows (it no longer grows by itself)"] = "function piHeight" in ed \
        and "scrollHeight+8" not in ed
    bad = [k_ for k_, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)



@test(101, "MEMORY, the game of pairs: six pairs on twelve keys, two that differ close again, NEW GAME held while a "
           "game is under way, the time runs only while the page shows, the best game is kept; its tab is always "
           "last and never a side page; nothing goes to the game and the page isn't drawn with the game's changes")
def _():
    import random
    import wave
    from handdeck import memory as ME, model as Mo, panel as P
    res = {}

    class Clk:
        t = 100.0

        def __call__(self):
            return self.t
    clk = Clk()
    home = tempfile.mkdtemp(prefix="hd-mem-")
    path = os.path.join(home, "memory.json")
    m = ME.Memory(path, LOG.append, random.Random(5), clk)
    m.show(True)
    res["twelve cards: six pictures, each twice"] = len(m.cards) == 12 and len(set(m.cards)) == 6 \
        and all(m.cards.count(c) == 2 for c in m.cards) and set(m.cards) <= set(ME.PICS)
    pos = {}
    for i, c in enumerate(m.cards):
        pos.setdefault(c, []).append(i)
    pairs = list(pos.values())
    a, b = pairs[0][0], pairs[1][0]
    r1 = m.tap(a)
    r1b = m.tap(a)                                   # the open card again: nothing
    clk.t += 2
    r2 = m.tap(b)
    res["two that differ: both open and red, a move counted"] = (r1, r1b, r2) == ("flip", "", "miss") \
        and m.face(a) == "wrong" and m.face(b) == "wrong" and m.moves == 1
    clk.t += ME.SHOW_S + 0.05
    res["... and they close after a moment"] = m.face(a) == "down" and m.face(b) == "down"
    m.tap(a)
    clk.t += 0.5
    m.tap(b)                                         # differ again; a tap on another card closes them at once
    c = pairs[2][0]
    r3 = m.tap(c)
    res["a tap while two that differ are open closes them and opens the new card"] = r3 == "flip" \
        and m.face(a) == "down" and m.face(b) == "down" and m.face(c) == "up"
    r4 = m.tap(pairs[2][1])
    r5 = m.tap(pairs[2][0])
    res["a pair stays open (found) and can't be tapped again"] = r4 == "match" and r5 == "" \
        and m.face(pairs[2][0]) == "found" and m.face(pairs[2][1]) == "found"
    t_before = m.elapsed()
    m.show(False)                                   # another page: the time stands
    clk.t += 60
    t_away = m.elapsed()
    m.show(True)
    clk.t += 2
    res["the time runs only while the MEMORY page shows"] = abs(t_away - t_before) < 1e-6 \
        and abs(m.elapsed() - t_before - 2) < 1e-6
    rest = [pr for pr in pairs if pr[0] not in m.found]
    out = []
    for pr in rest:
        out += [m.tap(pr[0]), m.tap(pr[1])]
        clk.t += 1
    moves, secs = m.moves, m.elapsed()
    res["all pairs: won, the time stops, the best game is kept"] = out[-1] == "won" and m.done and m.new_best \
        and m.best == {"moves": moves, "secs": round(secs, 1)} and os.path.exists(path) \
        and any("memory: all 6 pairs in %d moves" % moves in x for x in LOG)
    clk.t += 30
    res["... and the time no longer runs"] = abs(m.elapsed() - secs) < 1e-6 and m.tap(0) == ""
    m2 = ME.Memory(path, LOG.append, random.Random(9), clk)
    res["the best game is there after a restart"] = m2.best == m.best and m2.played == 1
    m2.show(True)
    pos2 = {}
    for i, c in enumerate(m2.cards):
        pos2.setdefault(c, []).append(i)
    wrong = [pr[0] for pr in pos2.values()]
    for k in range(0, 10, 2):                        # a worse game (more moves) doesn't replace the best
        m2.tap(wrong[k % 6])
        m2.tap(wrong[(k + 1) % 6])
        clk.t += 2
    for pr in pos2.values():
        m2.tap(pr[0])
        m2.tap(pr[1])
    res["a worse game isn't the best"] = m2.done and not m2.new_best and m2.best == m.best and m2.played == 2
    with open(path, "w") as f:
        f.write("{not json")
    res["a spoilt memory.json: no best, no crash"] = ME.Memory(path, None, random.Random(1), clk).best is None
    snd = ME.make_sounds(os.path.join(home, "input"))
    durs = []
    for k in ("mem_match", "mem_won"):
        with wave.open(snd[k]) as w:
            durs.append(w.getnframes() / w.getframerate())
    res["its two sounds are written (a pair, all pairs)"] = 0.2 < durs[0] < 0.4 and 0.4 < durs[1] < 0.7
    res["MEMORY's tab: last, in both styles, never a side page"] = Mo.HD_ORDER[-1] == Mo.MEM_TAB \
        and Mo.tab_label(Mo.MEM_TAB) == "MEMORY" and not P.side_pages_ok(Mo.MEM_TAB) and Mo.MEM_TAB in Mo.SPECIAL
    # hidden at first: three taps on the HandDeck logo show its tab (and open it), three more hide it
    tele = types.SimpleNamespace(frame=None, allowed=set(), status="no game")
    ini = os.path.join(home, "config.ini")
    with open(ini, "w", encoding="utf-8") as f:
        f.write("[pages]\nhd_order =\nmemory = 0\n")
    dk = M.Deck({"locked": False, "hold_s": 0.5, "click": False, "home": home, "cfg_path": ini}, tele)
    old_mem, old_on = P.MEM, Mo.MEM_ON
    try:
        Mo.MEM_ON = False
        Mo.set_style("handdeck")
        Mo.CUSTOM_GROUPS = {}
        P.relayout("PILOT")
        dk.ui["page"] = "PILOT"
        res["hidden at first: no MEMORY tab"] = all(Mo.MEM_TAB not in g for g in P.LAYOUT.groups)
        lb = P.LAYOUT.logo_box
        lc = ((lb[0] + lb[2]) / 2, (lb[1] + lb[3]) / 2)
        res["the logo is a key of its own (finger, laser and mouse)"] = P.LAYOUT.hit(*lc) == ("logo", None) \
            and P.LAYOUT.hit_laser(*lc) == ("logo", None) and P.hit_any(lc[0], lc[1], laser=True) == ("logo", None)
        LOG.clear()
        t0 = CLOCK.t
        for k in range(2):
            dk.press(("logo", None), False)
            CLOCK.t += 0.4
        two = Mo.MEM_ON
        CLOCK.t += 3                                  # too slow: the count starts again
        dk.press(("logo", None), False)
        CLOCK.t += 0.4
        slow = Mo.MEM_ON
        dk.press(("logo", None), False)
        CLOCK.t += 0.4
        dk.press(("logo", None), False)
        res["two taps, or three too slow, do nothing"] = not two and not slow
        res["three taps show the tab and open the game (kept in config.ini)"] = Mo.MEM_ON and dk.ui["page"] == Mo.MEM_TAB \
            and any(Mo.MEM_TAB in g for g in P.LAYOUT.groups) and "memory = 1" in open(ini).read() \
            and "TAP THE LOGO 3 TIMES TO HIDE IT" in dk.ui["toast"] and dk.mem is not None \
            and any("memory: the MEMORY tab shown" in x for x in LOG) and not any("press: logo" in x for x in LOG)
        for k in range(3):
            CLOCK.t += 0.3
            dk.press(("logo", None), False)
        res["three more hide it again (and leave its page)"] = not Mo.MEM_ON and dk.ui["page"] == Mo.first_page() \
            and all(Mo.MEM_TAB not in g for g in P.LAYOUT.groups) and "memory = 0" in open(ini).read() \
            and "BRING IT BACK" in dk.ui["toast"]
        CLOCK.t = max(CLOCK.t, t0) + 5
        Mo.MEM_ON = True
        P.relayout("PILOT")
        dk.press(("tab", Mo.MEM_TAB), False)
        mm = dk.mem
        res["the tab opens the game (with the game not running too)"] = dk.ui["page"] == Mo.MEM_TAB and mm is not None \
            and P.MEM is mm
        sig0 = dk.signature()
        LOG.clear()
        dk.press(("btn", 3), False)
        sig1 = dk.signature()
        res["a card turns, the page is drawn again, and the card isn't in the log"] = mm.face(3) == "up" and sig0 != sig1 \
            and not any("memory card" in x for x in LOG)
        from handdeck import mock_game as MG
        sigs = []
        for seat in ("PILOT SEAT", "CO-PILOT SEAT"):
            fr = MG.api_pb2.TelemetryStreamResponse()
            fr.actor.state.player_name = "x"
            fr.actor.state.seat_name = seat
            dk.tele.frame = fr
            sigs.append(dk.signature())
        dk.tele.frame = None
        res["the game's changes don't draw the page again"] = sigs[0] == sigs[1]
        r = dk.press(("btn", ME.NEW_GAME), False)
        cards = list(mm.cards)
        res["NEW GAME while a game is under way: hold it (it says so), at least a second"] = r == "hold" \
            and "HOLD NEW GAME" in dk.ui["toast"] and dk.hold_for(("btn", ME.NEW_GAME)) >= 1.0 and mm.playing()
        dk.press(("btn", ME.NEW_GAME), True)
        res["... held: a new game"] = not mm.started and mm.moves == 0 and not mm.open \
            and any("memory: a new game" in x for x in LOG)
        r2 = dk.press(("btn", ME.NEW_GAME), False)
        res["before the first card a tap is enough"] = r2 == "done"
        res["the info keys do nothing"] = dk.press(("btn", ME.BEST), False) == "done" and not mm.started
        keep = dk.ui["page"]
        dk.ctx = None
        fr = MG.api_pb2.TelemetryStreamResponse()
        fr.actor.state.locomotion = 3                  # seated as the pilot: the context would go to PILOT
        fr.actor.state.crew_role = 1
        dk.tele.frame = fr
        want = Mo.context_page(fr)
        dk.follow_context()
        dk.tele.frame = None
        res["sitting down doesn't take you away from the game"] = want == "PILOT" and dk.ui["page"] == keep == Mo.MEM_TAB
        dk.press(("btn", 0), False)                    # the game is under way
        dk.press(("tab", "PILOT"), False)
        dk.signature()                                 # (each pass of HandDeck asks)
        t0 = mm.elapsed()
        res["another page: the game waits"] = dk.ui["page"] == "PILOT" and mm.playing() and mm.t_run is None
        img = P.render(dict(dk.ui, page=Mo.MEM_TAB), None, None, "no game")
        res["the page is drawn (HandDeck style)"] = img.size == (P.W, P.H) and t0 == mm.elapsed()
        glyphs = set("".join(t for t in ("ALL PAIRS FOUND", "%d MOVES  \u00b7  %s", "A NEW BEST!", "NEW GAME TO PLAY AGAIN",
                                          "MOVES", "TIME", "BEST", "FINISHED", "TAP TWO CARDS", "NO GAME YET", "MOVES IN",
                                          "OF", "PAIRS", "NEW GAME", "HOLD", "MEMORY")))
        res["its writing uses letters the panel's font has (ASCII and the middle dot)"] = all(ord(ch) < 128 or ch == "\u00b7"
                                                                                          for ch in glyphs)
    finally:
        P.MEM = old_mem
        Mo.MEM_ON = old_on
        P.relayout("PILOT")
    # your own pages come before MEMORY
    lay = os.path.join(home, "layout.json")
    with open(lay, "w", encoding="utf-8") as f:
        json.dump({"own": [{"id": "OWN1", "name": "CARGO", "keys": []}]}, f)
    try:
        Mo.load_layout(lay, LOG.append)
        res["a page of your own comes before MEMORY"] = Mo.HD_ORDER[-2:] == ["OWN1", Mo.MEM_TAB]
    finally:
        Mo.reset_layout()
    res["... and goes again"] = "OWN1" not in Mo.HD_ORDER and Mo.HD_ORDER[-1] == Mo.MEM_TAB
    bad = [k_ for k_, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)


@test(102, "MEMORY with pictures of your own (the memory folder in the HandDeck folder): HandDeck makes the folder with "
           "a README, six of your pictures a game (each picture once, a spoilt file left out), HandDeck's fill in when "
           "there are fewer, a photo fills its card (turned as the phone held it), one with a transparent background "
           "is shown whole, the log names only the file")
def _():
    import random
    from PIL import Image
    from handdeck import memory as ME, model as Mo, panel as P
    res = {}
    home = tempfile.mkdtemp(prefix="hd-mem2-")
    tele = types.SimpleNamespace(frame=None, allowed=set(), status="no game")
    dk = M.Deck({"locked": False, "hold_s": 0.5, "click": False, "home": home}, tele)
    old_mem, old_on = P.MEM, Mo.MEM_ON
    try:
        Mo.MEM_ON = True
        dk.press(("tab", Mo.MEM_TAB), False)
        folder = os.path.join(home, "memory")
        readme = os.path.join(folder, "README.txt")
        res["HandDeck makes the memory folder, with a README that says how"] = os.path.isdir(folder) \
            and os.path.exists(readme) and "PNG, JPG" in open(readme, encoding="utf-8").read()
        m = dk.mem
        res["with no pictures of your own: HandDeck's"] = all(not c.startswith(ME.OWN) for c in m.cards)
        cols = [(200, 40, 40), (40, 200, 40), (40, 40, 200), (200, 200, 40), (200, 40, 200)]
        for k, c in enumerate(cols[:3]):                       # three photos (opaque)
            Image.new("RGB", (400, 300), c).save(os.path.join(folder, "photo%d.jpg" % k), quality=95)
        LOG.clear()
        m.rng = random.Random(4)
        m.new_game()
        own = sorted({c for c in m.cards if c.startswith(ME.OWN)})
        res["three of your own: all three in the game, HandDeck's fill in the other three"] = \
            own == ["own:photo0.jpg", "own:photo1.jpg", "own:photo2.jpg"] and len(set(m.cards)) == 6 \
            and any("3 pictures of your own" in x for x in LOG)
        t = Image.new("RGBA", (300, 300), (0, 0, 0, 0))            # a picture with a transparent background
        t.paste((250, 250, 0, 255), (100, 50, 200, 250))
        t.save(os.path.join(folder, "logo.png"))
        Image.new("RGB", (400, 300), cols[3]).save(os.path.join(folder, "photo3.jpg"), quality=95)
        Image.new("RGB", (300, 400), (90, 90, 90)).save(os.path.join(folder, "photo4.webp"))
        with open(os.path.join(folder, "photo0.jpg"), "rb") as f:   # the same picture under another name
            data = f.read()
        with open(os.path.join(folder, "copy of photo0.jpg"), "wb") as f:
            f.write(data)
        # a phone photo held upright: stored 400 x 300, EXIF says turn it (6 = 90 degrees)
        ex = Image.Exif()
        ex[0x0112] = 6
        Image.new("RGB", (400, 300), cols[4]).save(os.path.join(folder, "phone.jpg"), exif=ex.tobytes(), quality=95)
        with open(os.path.join(folder, "broken.png"), "wb") as f:
            f.write(b"\x89PNG not a picture at all" * 50)
        with open(os.path.join(folder, "notes.txt"), "w") as f:
            f.write("not a picture")
        files = m._own_files()
        res["the folder: pictures only, each picture once (a copy under another name isn't a second)"] = \
            "notes.txt" not in files and ("photo0.jpg" in files) != ("copy of photo0.jpg" in files) and len(files) == 8
        LOG.clear()
        seen = set()
        for k in range(8):
            m.rng = random.Random(100 + k)
            m.new_game()
            cards = set(m.cards)
            seen |= cards
            if len(cards) != 6 or not all(c.startswith(ME.OWN) for c in cards):
                break
        res["six or more: every game takes six of yours, a spoilt one left out (and said, by its name only)"] = \
            len(cards) == 6 and all(c.startswith(ME.OWN) for c in cards) and "own:broken.png" not in seen \
            and any("memory: broken.png can't be shown" in x for x in LOG) and not any(home in x for x in LOG)
        res["... a new six each game"] = len(seen) > 6
        m._own_img.clear()
        m._prepare("phone.jpg")
        ph = m._own_img["phone.jpg"][1]
        res["a phone photo is turned as the phone held it"] = ph.size == (300, 400)
        m._prepare("photo1.jpg")
        cov = m.picture("own:photo1.jpg", 164, 118)
        res["a photo fills its card (cut to fit, rounded corners)"] = cov.size == (164, 118) \
            and cov.getpixel((82, 59))[:3] == cols[1] and cov.getpixel((0, 0))[3] == 0
        m._prepare("logo.png")
        con = m.picture("own:logo.png", 164, 118)
        res["a picture with a transparent background is shown whole"] = con.size == (118, 118)
        res["HandDeck's own pictures aren't pictures of yours"] = m.picture("planet", 164, 118) is None
        # on the panel: an open card shows your picture
        m.cards = ["own:photo1.jpg"] * 2 + list(m.cards[2:])
        m.found, m.open, m.done, m.started = set(), [0], False, True
        img = P.render(dict(dk.ui, page=Mo.MEM_TAB), None, None, "no game")
        b = P.LAYOUT.grid4[0]
        px = img.getpixel((int((b[0] + b[2]) / 2), int((b[1] + b[3]) / 2)))
        res["an open card on the panel shows your picture"] = tuple(px[:3]) == cols[1]
    finally:
        P.MEM = old_mem
        Mo.MEM_ON = old_on
    bad = [k_ for k_, v in res.items() if not v]
    return not bad, "all ok" if not bad else "failed: " + ", ".join(bad)

if __name__ == "__main__":
    bad = 0
    for item, name, ok, note in RESULTS:
        bad += not ok
        print("%s  #%-3s %s  (%s)" % ("PASS" if ok else "FAIL", item, name, note))
    print("\n%d of %d passed" % (len(RESULTS) - bad, len(RESULTS)))
    sys.exit(1 if bad else 0)
