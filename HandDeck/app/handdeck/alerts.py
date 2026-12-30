"""ALERTS: small warnings you see on the watch (or band) and hear, without looking at the panel.

Display only: everything here comes from what the game reports, and nothing is ever sent back to the game.

Each alert has a mode in SET: OFF, LIGHT (the watch shows it) or SOUND (the watch shows it and you hear it).
Near the ground, as in a fighter jet: with the gear up the voice says "ALTITUDE, ALTITUDE" (low and coming closer,
again every 3 s) and "PULL UP, PULL UP" (the ground in under 5 s, without a pause until you climb). "Coming closer"
is sinking, or the ground rising under you while you fly level towards a hill (the radar altitude falling); with the gear down or
coming down you are landing, so those stay quiet and LANDING BEEPS count you down to the ground. GEAR CALLOUTS say
"GEAR GOING DOWN" / "GEAR GOING UP" when the gear starts to move. NEW BP: a blueprint just arrived (bpstore.py).
"""
import io
import math
import struct
import time
import wave

from . import model

RED, AMBER, GREEN = (255, 70, 60), (255, 170, 40), (90, 220, 120)

# key, label on the watch, colour, blink, settings key; the first active one in this order is the one shown
KINDS = (
    ("pull_up", "PULL UP", RED, True, "al_pullup"),
    ("eject", "EJECT", RED, True, "al_eject"),
    ("missile", "MISSILE", RED, True, "al_missile"),
    ("hit", "HIT", RED, False, "al_hits"),
    ("health", "HEALTH LOW", RED, True, "al_health"),
    ("hull", "HULL LOW", RED, True, "al_health"),
    ("oxygen", "OXYGEN LOW", RED, True, "al_oxygen"),
    ("altitude", "ALTITUDE", AMBER, False, "al_altitude"),
    ("overheat", "OVERHEAT", AMBER, True, "al_overheat"),
    ("fuel", "BINGO FUEL", AMBER, False, "al_fuel"),
    ("decoupled", "DECOUPLED", AMBER, False, "al_decoupled"),
    ("doors", "DOOR OPEN", AMBER, False, "al_doors"),
    ("qt_ready", "QT READY", GREEN, False, "al_qt"),
    ("landed", "LANDED", GREEN, False, "al_landed"),
    ("blueprint", "NEW BP", GREEN, True, "al_blueprint"),
)
BY_KIND = {k[0]: k for k in KINDS}
MODES = ("off", "light", "sound")
DEFAULTS = {"al_pullup": "sound", "al_missile": "sound", "al_health": "light", "al_altitude": "sound",
            "al_decoupled": "light", "al_doors": "light", "al_landed": "light", "al_blueprint": "sound",
            "al_eject": "sound", "al_hits": "light", "al_oxygen": "off", "al_fuel": "off", "al_qt": "off",
            "al_overheat": "off"}
# spoken (voices.py makes them with the PC's own Windows voice, or your own; the colour tone when there is none)
VOICE = {"pull_up": "v_pullup", "altitude": "v_altitude", "missile": "v_missile", "eject": "v_eject",
         "hull": "v_hull", "health": "v_health", "oxygen": "v_oxygen", "fuel": "v_fuel", "overheat": "v_overheat",
         "qt_ready": "v_qt_ready", "decoupled": "v_decoupled", "coupled": "v_coupled", "blueprint": "v_blueprint"}
# while it lasts it is said again: PULL UP without a pause (the voice's own length), ALTITUDE every 3 s ...
REPEAT = {"pull_up": None, "altitude": 3.0, "missile": 1.2, "eject": 4.0}
RED_KINDS = ("pull_up", "eject", "missile", "health", "hull", "oxygen")

PULL_UP_TTI_S = 5.0          # PULL UP: the ground is less than this many seconds away at the present closing rate
PULL_UP_MAX_M = 300.0        # ... and closer than this (radar altitude)
SINK_M_S = 4.0               # ... coming closer faster than this (m/s): sinking, or the ground rising under you
ALTITUDE_M = 100.0           # ALTITUDE: this low over the ground and coming closer (SINK_ALT_M_S), gear up
SINK_ALT_M_S = 1.0
CLOSURE_WINDOW_S = 0.6       # the ground's closing rate: radar altitude over this long (as a real GPWS "TERRAIN")
CLOSURE_JUMP_M = 25.0        # radar altitude jumping more than this in one step (over a cliff or a building edge):
                             # not counted as the ground rising
FLIGHT_LOG_M = 150.0         # below this: a line in the log every second (to see later why a warning came or not)
BEEP_FROM_M = 30.0           # LANDING BEEPS (gear down): from this high, faster and faster down to the ground
BEEP_STEADY_M = 1.0          # ... and a steady tone below this
BEEP_SINK_M_S = 0.3          # only while you go down (quiet while you hover)
# with the gear down or coming down you are landing: no PULL UP / ALTITUDE, the beeps instead
LANDING_GEAR = (model.ON, model.DEPLOYING)
NOT_FLYING = ("GROUND", "GRAVLEV", "BOAT")      # vehicle types the ground alerts are not for
MISSILE_ON = (3, 4, 5, 6)    # the missile annunciator: minor or major, flashing or steady
HEALTH_LOW = 0.40
HULL_LOW = 0.35
HULL_EJECT = 0.15            # EJECT: the hull is almost gone
OXYGEN_LOW = 0.25
H2_BINGO = 0.15              # BINGO FUEL: hydrogen (or quantum fuel under QT_BINGO)
QT_BINGO = 0.10
SHIELD_HIT = 0.06            # a shield side dropping this much within SHIELD_WINDOW_S: hit from that side
SHIELD_WINDOW_S = 1.2
FOOT_HIT = 0.03              # on foot: health dropping this much within 0.6 s (the game gives no direction)
SIDES = ("front", "rear", "left", "right")     # the order of the shield faces in the telemetry
HOT = ("MAJOR_ON", "MAJOR_FLASHING")


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def raw(frame, closure=None):
    """The alerts that are true in this frame: {kind: True}. closure: how fast the ground comes up under the ship
    (m/s, from the radar altitude), for PULL UP / ALTITUDE also when you fly level towards rising ground."""
    out = {}
    if frame is None:
        return out
    h = model._gauge(frame, "actor.vitals.health")
    if h is not None and h[1] < HEALTH_LOW:
        out["health"] = True
    o = model._gauge(frame, "actor.vitals.oxygen")
    if o is not None and o[1] < OXYGEN_LOW:
        out["oxygen"] = True
    loco = model.enum_text(frame, "actor.state.locomotion")
    role = model.enum_text(frame, "actor.state.crew_role")
    if loco != "SEATED" or not frame.HasField("vehicle"):
        return out
    hull = model._ratio(frame, "vehicle.state.health")
    if hull is not None and hull < HULL_EJECT:
        out["eject"] = True
    elif hull is not None and hull < HULL_LOW:
        out["hull"] = True
    misl = model._get(frame, "vehicle.state.annunciators.misl")
    if isinstance(misl, int) and misl in MISSILE_ON:
        out["missile"] = True
    if any(model.enum_text(frame, "vehicle.state.annunciators." + k) in HOT for k in ("pwr", "thr", "cool")):
        out["overheat"] = True
    if role not in (None, "PILOT"):
        return out                    # flying alerts are for the pilot's seat
    f2 = model._ratio(frame, "vehicle.state.flight.instruments.hydrogen_fuel")
    fq = model._ratio(frame, "vehicle.state.flight.instruments.quantum_fuel")
    if (f2 is not None and 0 < f2 < H2_BINGO) or (fq is not None and 0 < fq < QT_BINGO):
        out["fuel"] = True
    landed = model._get(frame, "vehicle.state.flight.state.is_landed")
    if landed:
        out["landed"] = True
    else:
        g = _ground(frame)
        if g is not None:
            radar, vsi, gear = g
            if gear not in LANDING_GEAR:              # flying: the gear is up
                rate = max(-vsi, closure or 0.0)      # sinking, or the ground rising under you
                if rate > SINK_M_S and radar < PULL_UP_MAX_M and radar / rate < PULL_UP_TTI_S:
                    out["pull_up"] = True
                elif rate > SINK_ALT_M_S and radar < ALTITUDE_M:
                    out["altitude"] = True
        if model.read_state(frame, model.F["doors"]) == model.ON:
            out["doors"] = True
    if model.read_state(frame, model.F["decouple"]) == model.ON:     # decouple is ifcs_coupled turned round
        out["decoupled"] = True
    return out


def _ground(frame):
    """(radar altitude m, vertical speed m/s, gear state) while flying a ship near the ground, else None."""
    if model.enum_text(frame, "vehicle.state.type") in NOT_FLYING:
        return None
    radar = _num(model._get(frame, "vehicle.state.flight.instruments.radar_altitude"))
    vsi = _num(model._get(frame, "vehicle.state.flight.instruments.vertical_speed_indicator"))
    if radar is None or vsi is None or radar <= 0.05:
        return None                       # 0 = no ground under you (space)
    return radar, vsi, model.read_state(frame, model.F["gear"])


def beep_gap(frame):
    """LANDING BEEPS: seconds between beeps now (0 = steady tone), or None for quiet. Pilot's seat, gear down or
    coming down, not landed, going down within BEEP_FROM_M of the ground."""
    if frame is None or model.enum_text(frame, "actor.state.locomotion") != "SEATED" or not frame.HasField("vehicle"):
        return None
    if model.enum_text(frame, "actor.state.crew_role") not in (None, "PILOT"):
        return None
    if model._get(frame, "vehicle.state.flight.state.is_landed"):
        return None
    g = _ground(frame)
    if g is None:
        return None
    radar, vsi, gear = g
    if gear not in LANDING_GEAR or radar >= BEEP_FROM_M or vsi > -BEEP_SINK_M_S:
        return None
    if radar < BEEP_STEADY_M:
        return 0.0
    return 0.12 + 0.88 * (radar - BEEP_STEADY_M) / (BEEP_FROM_M - BEEP_STEADY_M)


def _seated_pilot(frame):
    return frame is not None and model.enum_text(frame, "actor.state.locomotion") == "SEATED" and \
        frame.HasField("vehicle") and model.enum_text(frame, "actor.state.crew_role") in (None, "PILOT")


class Alerts:
    """Steadies the raw alerts (an alert shows after ON_S, goes after OFF_S), picks the one for the watch and says
    when to sound."""
    ON_S = {"pull_up": 0.3, "landed": 0.6, "blueprint": 0.0, "hit": 0.0, "qt_ready": 0.0, "eject": 0.3}
    OFF_DEFAULT = 1.0
    OFF_S = {"pull_up": 1.5, "altitude": 1.5}     # a little longer, so they don't flick between each other

    def __init__(self, cfg, log=None):
        self.cfg = cfg
        self.log = log or (lambda m: None)
        self.since = {}       # kind -> first time seen true (not yet shown)
        self.active = {}      # kind -> time it started showing
        self.last_true = {}
        self.beeped = {}      # kind -> last time it sounded
        self.beep_t = -1e9    # last landing beep
        self.ext = {}         # kind -> until: alerts from outside the telemetry (NEW BP, hits, QT READY)
        self.gear_was = None  # the gear state in the last frame (for GEAR CALLOUTS)
        self.repeat = dict(REPEAT)    # HandDeck sets PULL UP's to the length of its voice
        self.radar_hist = []  # [(t, radar altitude)] for the ground's closing rate
        self.closure = None
        self.shield_hist = []     # [(t, (front, rear, left, right))]
        self.health_hist = []
        self.hit_side = None      # "front" ... or None (on foot: no direction)
        self.hit_said = {}
        self.qt_was = None
        self.flight_log_t = 0.0

    def mode(self, kind):
        return self.cfg.get(BY_KIND[kind][4], DEFAULTS[BY_KIND[kind][4]])

    def push(self, kind, secs=6.0, now=None):
        """An alert that doesn't come from the telemetry (a new blueprint): shows (and sounds) for secs."""
        now = time.time() if now is None else now
        self.ext[kind] = now + secs

    def callout(self, frame):
        """GEAR CALLOUTS: "gear_down" when the gear starts to come down, "gear_up" when it starts to go up, else
        None. Only on a change seen between two frames (not when HandDeck links to a ship whose gear is moving)."""
        if frame is None or model.enum_text(frame, "actor.state.locomotion") != "SEATED" or not frame.HasField("vehicle"):
            self.gear_was = None
            return None
        g = model.read_state(frame, model.F["gear"])
        was, self.gear_was = self.gear_was, g
        if not self.cfg.get("al_callouts", True) or was is None or was == model.UNKNOWN or g == was:
            return None
        if g == model.DEPLOYING or (g == model.ON and was == model.OFF):
            return "gear_down"
        if g == model.RETRACTING or (g == model.OFF and was == model.ON):
            return "gear_up"
        return None

    # --- what needs a little history ---
    def _closure(self, frame, now):
        """How fast the ground comes up under the ship (m/s; minus: it falls away), from the radar altitude."""
        g = _ground(frame) if _seated_pilot(frame) else None
        if g is None:
            self.radar_hist, self.closure = [], None
            return None
        r = g[0]
        if self.radar_hist and (abs(r - self.radar_hist[-1][1]) > CLOSURE_JUMP_M or now - self.radar_hist[-1][0] > 0.5):
            self.radar_hist = []              # a cliff or building edge, or a gap: start again
        self.radar_hist.append((now, r))
        self.radar_hist = [x for x in self.radar_hist if now - x[0] <= CLOSURE_WINDOW_S]
        if len(self.radar_hist) < 3 or self.radar_hist[-1][0] - self.radar_hist[0][0] < CLOSURE_WINDOW_S * 0.5:
            self.closure = None
            return None
        t = [x[0] - now for x in self.radar_hist]
        v = [x[1] for x in self.radar_hist]
        mt, mv = sum(t) / len(t), sum(v) / len(v)
        den = sum((a - mt) ** 2 for a in t)
        slope = sum((a - mt) * (b - mv) for a, b in zip(t, v)) / den if den else 0.0
        self.closure = -slope
        return self.closure

    def _hits(self, frame, now):
        """Shield side dropping (hit from that side), or on foot health dropping: pushes HIT."""
        if frame is None:
            return
        if model.enum_text(frame, "actor.state.locomotion") == "SEATED" and frame.HasField("vehicle"):
            sh = model._get(frame, "vehicle.state.shields")
            faces = tuple(float(sh.faces[i]) for i in range(4)) if sh is not None and len(sh.faces) >= 4 else None
            self.health_hist = []
            if faces is None:
                self.shield_hist = []
                return
            pw = model._get(frame, "vehicle.state.power")
            if pw is not None and not (pw.shield_generators and pw.shield_emitters):
                self.shield_hist = []                 # shields switched off: they drain, nothing hit you
                return
            self.shield_hist = [x for x in self.shield_hist if now - x[0] <= SHIELD_WINDOW_S] + [(now, faces)]
            drops = [max(x[1][i] for x in self.shield_hist) - faces[i] for i in range(4)]
            i = max(range(4), key=lambda j: drops[j])
            # all four sides falling together is the shields going down (switched off, power), not a hit from
            # one side (1.0.0 said SHLD FRONT then)
            together = min(drops) >= SHIELD_HIT * 0.6 and min(drops) >= 0.7 * drops[i]
            if drops[i] >= SHIELD_HIT and not together:
                self.hit_side = SIDES[i]
                self.push("hit", 1.5, now)
            return
        self.shield_hist = []
        h = model._gauge(frame, "actor.vitals.health")
        if h is None:
            self.health_hist = []
            return
        self.health_hist = [x for x in self.health_hist if now - x[0] <= 0.6] + [(now, h[1])]
        if max(x[1] for x in self.health_hist) - h[1] >= FOOT_HIT:
            self.hit_side = None
            self.push("hit", 0.8, now)

    def _quantum(self, frame, now):
        q = model.enum_text(frame, "vehicle.state.quantum_travel.state") if frame is not None and _seated_pilot(frame) else None
        if q == "IDLE" and self.qt_was in ("COOLDOWN", "OFF"):
            self.push("qt_ready", 3.0, now)
        self.qt_was = q

    def _flight_log(self, frame, now):
        if not self.cfg.get("flight_log", True) or now - self.flight_log_t < 1.0 or not _seated_pilot(frame) or model._get(frame, "vehicle.state.flight.state.is_landed"):
            return
        g = _ground(frame)
        if g is None or g[0] >= FLIGHT_LOG_M:
            return
        self.flight_log_t = now
        radar, vsi, gear = g
        self.log("flight: %.0f m over the ground, vertical speed %+.1f m/s, ground coming up %s, gear %s" % (
            radar, vsi, "%+.1f m/s" % self.closure if self.closure is not None else "--",
            "DOWN" if gear in LANDING_GEAR else "UP"))

    def update(self, frame, now=None):
        """Returns a list of sounds to play now: [kind, ...]."""
        now = time.time() if now is None else now
        closure = self._closure(frame, now)
        self._hits(frame, now)
        self._quantum(frame, now)
        self._flight_log(frame, now)
        r = raw(frame, closure)
        for k, until in list(self.ext.items()):
            if now < until:
                r[k] = True
            else:
                self.ext.pop(k)
        sounds = []
        for kind, _lab, _col, _blink, _key in KINDS:
            if self.mode(kind) == "off":
                r.pop(kind, None)
            if r.get(kind):
                self.last_true[kind] = now
                if kind not in self.active:
                    t0 = self.since.setdefault(kind, now)
                    if now - t0 >= self.ON_S.get(kind, 0.5):
                        self.active[kind] = now
                        self.since.pop(kind, None)
                        self.log("alert: %s" % (self.label(kind)))
                        if self.mode(kind) == "sound" and (kind != "hit" or self.hit_side):
                            sounds.append(kind)
                            self.beeped[kind] = now
                            if kind == "hit":
                                self.hit_said[self.hit_side] = now
            else:
                self.since.pop(kind, None)
                if kind in self.active and now - self.last_true.get(kind, 0) > self.OFF_S.get(kind, self.OFF_DEFAULT):
                    self.active.pop(kind)
                    self.log("alert over: %s" % BY_KIND[kind][1])
                    if kind == "decoupled" and self.mode(kind) == "sound":
                        sounds.append("coupled")      # back to coupled: "COUPLED"
        # a hit from another side (or the same side again after a while) is said again
        if "hit" in self.active and self.hit_side and self.mode("hit") == "sound" and "hit" not in sounds \
                and now - self.hit_said.get(self.hit_side, -1e9) > 4.0 and now - self.beeped.get("hit", 0) > 1.5:
            sounds.append("hit")
            self.beeped["hit"] = self.hit_said[self.hit_side] = now
        # PULL UP, ALTITUDE, MISSILE and EJECT are said (or sound) again while they last; PULL UP takes over
        for kind, every in self.repeat.items():
            if kind == "altitude" and "pull_up" in self.active:
                continue
            if kind in self.active and self.mode(kind) == "sound" and kind not in sounds \
                    and now - self.beeped.get(kind, 0) >= (every if every else 1.2):
                sounds.append(kind)
                self.beeped[kind] = now
        return sounds

    def label(self, kind):
        if kind == "hit":
            return "SHLD " + self.hit_side.upper() if self.hit_side else "HIT"
        return BY_KIND[kind][1]

    def sound_name(self, kind, have=()):
        """The sound for an alert now (a hit says its side)."""
        if kind == "hit" and self.hit_side:
            v = "v_shield_" + self.hit_side
            return v if v in have else "red"
        return sound_for(kind, have)

    def beep(self, frame, now=None):
        """LANDING BEEPS: "pip" or "steady" when one is due now, else None."""
        if not self.cfg.get("al_beeps", True):
            return None
        now = time.time() if now is None else now
        gap = beep_gap(frame)
        if gap is None:
            return None
        if gap == 0.0:
            if now - self.beep_t >= 0.3:
                self.beep_t = now
                return "steady"
            return None
        if now - self.beep_t >= gap:
            self.beep_t = now
            return "pip"
        return None

    def top(self, now=None):
        """(label, rgb, lit) for the watch, or None. lit goes on and off for blinking alerts."""
        now = time.time() if now is None else now
        for kind, lab, col, blink, _key in KINDS:
            if kind in self.active:
                lit = True
                if blink:
                    rate = 4.0 if col == RED else 2.0
                    lit = int((now - self.active[kind]) * rate * 2) % 2 == 0
                return self.label(kind), col, lit
        return None

    def edge(self, now=None, red=True):
        """The glow round the edge of your view: (0..1, colour, side). A hit glows on its side (front = top, rear =
        bottom, left, right; on foot all round) while HITS isn't OFF; red alerts pulse all round when red (EDGE
        GLOW) is on."""
        now = time.time() if now is None else now
        if "hit" in self.active and self.mode("hit") != "off":
            left = self.ext.get("hit", now) - now
            k = max(0.2, min(1.0, left / 1.0))
            return k, RED, self.hit_side
        if red:
            for kind in RED_KINDS:
                if kind in self.active:
                    fast = kind in ("pull_up", "missile", "eject")
                    k = 0.55 + 0.45 * math.sin((now - self.active[kind]) * math.pi * (3.0 if fast else 1.2))
                    return max(0.15, k), RED, None
        return 0.0, None, None


def make_sounds(folder):
    """Writes the alert sounds (wav) once: PULL UP a fast double beep, amber a soft two-tone chime, landed a low
    soft tone."""
    import os
    rate = 22050

    def tone(parts, path):
        frames = []
        for f, dur, vol in parts:
            n = int(rate * dur)
            for i in range(n):
                env = min(1.0, i / (rate * 0.006), (n - i) / (rate * 0.02))
                frames.append(int(vol * env * math.sin(2 * math.pi * f * i / rate)) if f else 0)
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(b"".join(struct.pack("<h", v) for v in frames))
        with open(path, "wb") as fh:
            fh.write(buf.getvalue())

    os.makedirs(folder, exist_ok=True)
    files = {"red": os.path.join(folder, "alert_red.wav"), "amber": os.path.join(folder, "alert_amber.wav"),
             "green": os.path.join(folder, "alert_green.wav"), "pip": os.path.join(folder, "beep_pip.wav"),
             "steady": os.path.join(folder, "beep_steady.wav")}
    if not os.path.exists(files["red"]):
        tone([(1250, 0.11, 11000), (0, 0.06, 0), (1250, 0.11, 11000)], files["red"])
    if not os.path.exists(files["amber"]):
        tone([(880, 0.12, 7000), (660, 0.16, 7000)], files["amber"])
    if not os.path.exists(files["green"]):
        tone([(520, 0.18, 6000)], files["green"])
    if not os.path.exists(files["pip"]):
        tone([(1600, 0.05, 7000)], files["pip"])
    if not os.path.exists(files["steady"]):
        tone([(1600, 0.34, 7000)], files["steady"])
    return files


def sound_for(kind, have=()):
    """The sound file for an alert: its voice when HandDeck has it, else the tone of its colour."""
    if kind in VOICE and VOICE[kind] in have:
        return VOICE[kind]
    if kind not in BY_KIND:
        return "green"
    col = BY_KIND[kind][2]
    return "red" if col == RED else ("amber" if col == AMBER else "green")
