"""ALERTS: small warnings you see on the watch (or band) and hear, without looking at the panel.

Display only: everything here comes from what the game reports, and nothing is ever sent back to the game.

Each alert has a mode in SET: OFF, LIGHT (the watch shows it) or SOUND (the watch shows it and you hear it).
Near the ground, as in a fighter jet: with the gear up the voice says "ALTITUDE, ALTITUDE" (low and going down, again
every 3 s) and "PULL UP, PULL UP" (the ground in under 5 s, without a pause until you climb); with the gear down or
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
    ("missile", "MISSILE", RED, True, "al_missile"),
    ("health", "HEALTH LOW", RED, True, "al_health"),
    ("hull", "HULL LOW", RED, True, "al_health"),
    ("altitude", "ALTITUDE", AMBER, False, "al_altitude"),
    ("decoupled", "DECOUPLED", AMBER, False, "al_decoupled"),
    ("doors", "DOOR OPEN", AMBER, False, "al_doors"),
    ("landed", "LANDED", GREEN, False, "al_landed"),
    ("blueprint", "NEW BP", GREEN, True, "al_blueprint"),
)
BY_KIND = {k[0]: k for k in KINDS}
MODES = ("off", "light", "sound")
DEFAULTS = {"al_pullup": "sound", "al_missile": "sound", "al_health": "light", "al_altitude": "sound",
            "al_decoupled": "light", "al_doors": "light", "al_landed": "light", "al_blueprint": "sound"}
# spoken (voices.py makes them with the PC's own Windows voice; the colour tone when there is no voice)
VOICE = {"pull_up": "v_pullup", "altitude": "v_altitude"}
# while it lasts it is said again: PULL UP without a pause (the voice's own length), ALTITUDE every 3 s
REPEAT = {"pull_up": None, "altitude": 3.0, "missile": 1.2}
RED_KINDS = ("pull_up", "missile", "health", "hull")

PULL_UP_TTI_S = 5.0          # PULL UP: the ground is less than this many seconds away at the present sink rate
PULL_UP_MAX_M = 300.0        # ... and closer than this (radar altitude)
SINK_M_S = 4.0               # ... sinking faster than this (m/s)
ALTITUDE_M = 100.0           # ALTITUDE: this low over the ground and sinking (SINK_ALT_M_S), gear up
SINK_ALT_M_S = 1.0
BEEP_FROM_M = 30.0           # LANDING BEEPS (gear down): from this high, faster and faster down to the ground
BEEP_STEADY_M = 1.0          # ... and a steady tone below this
BEEP_SINK_M_S = 0.3          # only while you go down (quiet while you hover)
# with the gear down or coming down you are landing: no PULL UP / ALTITUDE, the beeps instead
LANDING_GEAR = (model.ON, model.DEPLOYING)
NOT_FLYING = ("GROUND", "GRAVLEV", "BOAT")      # vehicle types the ground alerts are not for
MISSILE_ON = (3, 4, 5, 6)    # the missile annunciator: minor or major, flashing or steady
HEALTH_LOW = 0.40
HULL_LOW = 0.35


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def raw(frame):
    """The alerts that are true in this frame: {kind: True}."""
    out = {}
    if frame is None:
        return out
    h = model._gauge(frame, "actor.vitals.health")
    if h is not None and h[1] < HEALTH_LOW:
        out["health"] = True
    loco = model.enum_text(frame, "actor.state.locomotion")
    role = model.enum_text(frame, "actor.state.crew_role")
    if loco != "SEATED" or not frame.HasField("vehicle"):
        return out
    hull = model._ratio(frame, "vehicle.state.health")
    if hull is not None and hull < HULL_LOW:
        out["hull"] = True
    misl = model._get(frame, "vehicle.state.annunciators.misl")
    if isinstance(misl, int) and misl in MISSILE_ON:
        out["missile"] = True
    if role not in (None, "PILOT"):
        return out                    # flying alerts are for the pilot's seat
    landed = model._get(frame, "vehicle.state.flight.state.is_landed")
    if landed:
        out["landed"] = True
    else:
        g = _ground(frame)
        if g is not None:
            radar, vsi, gear = g
            if gear not in LANDING_GEAR:              # flying: the gear is up
                if vsi < -SINK_M_S and radar < PULL_UP_MAX_M and radar / -vsi < PULL_UP_TTI_S:
                    out["pull_up"] = True
                elif vsi < -SINK_ALT_M_S and radar < ALTITUDE_M:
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


class Alerts:
    """Steadies the raw alerts (an alert shows after ON_S, goes after OFF_S), picks the one for the watch and says
    when to sound."""
    ON_S = {"pull_up": 0.25, "landed": 0.6, "blueprint": 0.0}
    OFF_S = 1.0

    def __init__(self, cfg, log=None):
        self.cfg = cfg
        self.log = log or (lambda m: None)
        self.since = {}       # kind -> first time seen true (not yet shown)
        self.active = {}      # kind -> time it started showing
        self.last_true = {}
        self.beeped = {}      # kind -> last time it sounded
        self.beep_t = -1e9    # last landing beep
        self.ext = {}         # kind -> until: alerts from outside the telemetry (NEW BP)
        self.gear_was = None  # the gear state in the last frame (for GEAR CALLOUTS)
        self.repeat = dict(REPEAT)    # HandDeck sets PULL UP's to the length of its voice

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

    def update(self, frame, now=None):
        """Returns a list of sounds to play now: [kind, ...]."""
        now = time.time() if now is None else now
        r = raw(frame)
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
                        self.log("alert: %s" % BY_KIND[kind][1])
                        if self.mode(kind) == "sound":
                            sounds.append(kind)
                            self.beeped[kind] = now
            else:
                self.since.pop(kind, None)
                if kind in self.active and now - self.last_true.get(kind, 0) > self.OFF_S:
                    self.active.pop(kind)
                    self.log("alert over: %s" % BY_KIND[kind][1])
        # PULL UP, ALTITUDE and MISSILE are said (or sound) again while they last; PULL UP takes over from ALTITUDE
        for kind, every in self.repeat.items():
            if kind == "altitude" and "pull_up" in self.active:
                continue
            if kind in self.active and self.mode(kind) == "sound" and kind not in sounds \
                    and now - self.beeped.get(kind, 0) >= (every if every else 1.2):
                sounds.append(kind)
                self.beeped[kind] = now
        return sounds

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
                return lab, col, lit
        return None

    def edge(self, now=None):
        """How strongly the edge of your view should glow (0..1) and its colour: red alerts only, pulsing."""
        now = time.time() if now is None else now
        for kind in RED_KINDS:
            if kind in self.active:
                fast = kind in ("pull_up", "missile")
                k = 0.55 + 0.45 * math.sin((now - self.active[kind]) * math.pi * (3.0 if fast else 1.2))
                return max(0.15, k), RED
        return 0.0, None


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
    col = BY_KIND[kind][2]
    return "red" if col == RED else ("amber" if col == AMBER else "green")
