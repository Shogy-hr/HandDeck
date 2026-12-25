"""ALERTS: small warnings you see on the watch (or band) and hear, without looking at the panel.

Display only: everything here comes from what the game reports, and nothing is ever sent back to the game.

Each alert has a mode in SET: OFF, LIGHT (the watch shows it) or SOUND (the watch shows it and you hear it).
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
    ("health", "HEALTH LOW", RED, True, "al_health"),
    ("hull", "HULL LOW", RED, True, "al_health"),
    ("gear", "GEAR UP", AMBER, True, "al_gear"),
    ("decoupled", "DECOUPLED", AMBER, False, "al_decoupled"),
    ("doors", "DOOR OPEN", AMBER, False, "al_doors"),
    ("landed", "LANDED", GREEN, False, "al_landed"),
)
BY_KIND = {k[0]: k for k in KINDS}
MODES = ("off", "light", "sound")
DEFAULTS = {"al_pullup": "sound", "al_health": "light", "al_gear": "sound", "al_decoupled": "light",
            "al_doors": "light", "al_landed": "light"}

PULL_UP_TTI_S = 5.0          # PULL UP: the ground is less than this many seconds away at the present sink rate
PULL_UP_MAX_M = 300.0        # ... and closer than this (radar altitude)
SINK_M_S = 4.0               # sinking faster than this (m/s); with the gear down (landing) 8 m/s
SINK_GEAR_M_S = 8.0
GEAR_UP_M = 20.0             # GEAR UP: this low over the ground, sinking, gear retracted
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
    if role not in (None, "PILOT"):
        return out                    # flying alerts are for the pilot's seat
    landed = model._get(frame, "vehicle.state.flight.state.is_landed")
    gear = model.read_state(frame, model.F["gear"])          # on = deployed, off = retracted
    radar = _num(model._get(frame, "vehicle.state.flight.instruments.radar_altitude"))
    vsi = _num(model._get(frame, "vehicle.state.flight.instruments.vertical_speed_indicator"))
    if landed:
        out["landed"] = True
    else:
        if radar is not None and vsi is not None and 0 <= radar < PULL_UP_MAX_M:
            sink = SINK_GEAR_M_S if gear == model.ON else SINK_M_S
            if vsi < -sink and radar / -vsi < PULL_UP_TTI_S:
                out["pull_up"] = True
            if gear == model.OFF and radar < GEAR_UP_M and vsi < -0.5:
                out["gear"] = True
        if model.read_state(frame, model.F["doors"]) == model.ON:
            out["doors"] = True
    if model.read_state(frame, model.F["decouple"]) == model.ON:     # decouple is ifcs_coupled turned round
        out["decoupled"] = True
    return out


class Alerts:
    """Steadies the raw alerts (an alert shows after ON_S, goes after OFF_S), picks the one for the watch and says
    when to sound."""
    ON_S = {"pull_up": 0.25, "landed": 0.6}
    OFF_S = 1.0

    def __init__(self, cfg, log=None):
        self.cfg = cfg
        self.log = log or (lambda m: None)
        self.since = {}       # kind -> first time seen true (not yet shown)
        self.active = {}      # kind -> time it started showing
        self.last_true = {}
        self.beeped = {}      # kind -> last time it sounded

    def mode(self, kind):
        return self.cfg.get(BY_KIND[kind][4], DEFAULTS[BY_KIND[kind][4]])

    def update(self, frame, now=None):
        """Returns a list of sounds to play now: [kind, ...]."""
        now = time.time() if now is None else now
        r = raw(frame)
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
        # PULL UP keeps sounding while it lasts
        if "pull_up" in self.active and self.mode("pull_up") == "sound" and now - self.beeped.get("pull_up", 0) > 1.2:
            sounds.append("pull_up")
            self.beeped["pull_up"] = now
        return sounds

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
        for kind in ("pull_up", "health", "hull"):
            if kind in self.active:
                k = 0.55 + 0.45 * math.sin((now - self.active[kind]) * math.pi * (3.0 if kind == "pull_up" else 1.2))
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
             "green": os.path.join(folder, "alert_green.wav")}
    if not os.path.exists(files["red"]):
        tone([(1250, 0.11, 11000), (0, 0.06, 0), (1250, 0.11, 11000)], files["red"])
    if not os.path.exists(files["amber"]):
        tone([(880, 0.12, 7000), (660, 0.16, 7000)], files["amber"])
    if not os.path.exists(files["green"]):
        tone([(520, 0.18, 6000)], files["green"])
    return files


def sound_for(kind):
    col = BY_KIND[kind][2]
    return "red" if col == RED else ("amber" if col == AMBER else "green")
