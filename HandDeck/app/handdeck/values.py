"""Reads and formats StarDeck's fields (fields.py) the way StarDeck does: sentinel, transform, deadband,
summarize, precision, unit; words, levels, short forms; warning thresholds. Display only."""
import math

from . import model
from .fields import FIELDS


def raw(frame, fid):
    """The field's value in this frame: a number, bool, enum name, text, a (current, max) gauge, or None."""
    f = FIELDS.get(fid)
    if f is None or frame is None:
        return None
    ex = f.get("extract")
    if ex:
        return _extract(frame, ex)
    if fid == "h2_fuel" and model.engines_off(frame):
        return "OFF"                  # the game sends 0 % with the engines off: OFF, not a red empty tank
    path = f["path"]
    v = model._get(frame, path)
    if v is None:
        return None
    if f["kind"] == "Gauge":
        return (float(v.current), float(v.max)) if getattr(v, "max", 0) else None
    if hasattr(v, "enabled") and hasattr(v, "active"):        # Availability (IFCS settings)
        return "NOT FITTED" if not v.enabled else ("ON" if v.active else "OFF")
    if isinstance(v, bool):
        return v
    if isinstance(v, int) and f["kind"] == "Enum":
        return model._enum_name(frame, path, v) or "UNSPECIFIED"
    if hasattr(v, "display_name"):
        return v.display_name or None
    return v


def _extract(frame, ex):
    g = model._get
    if ex.startswith("ShieldFace("):
        sh = g(frame, "vehicle.state.shields")
        i = ("FRONT", "BACK", "LEFT", "RIGHT").index(ex[11:-1])
        return float(sh.faces[i]) if sh is not None and len(sh.faces) > i else None
    if ex in ("LocationLocal", "LocationSystem"):
        loc = g(frame, "actor.state.location")
        names = [n.display_name for n in loc.hierarchy if n.display_name] if loc is not None else []
        return (names[-1] if ex == "LocationLocal" else names[0]) if names else None
    if ex == "LocationJurisdiction":
        loc = g(frame, "actor.state.location")
        return loc.jurisdiction.display_name if loc is not None and loc.HasField("jurisdiction") else None
    if ex.startswith("CountermeasureAmount("):
        w = g(frame, "weapons")
        want = ex[21:-1]
        if w is None:
            return None
        for c in w.countermeasures:
            if model._enum_name(c, "type", c.type) == want:
                return c.amount
        return 0
    if ex in ("ReadyWeaponCount", "TotalWeaponCount"):
        w = g(frame, "weapons")
        if w is None:
            return None
        return sum(1 for x in w.weapons if x.ready_to_fire) if ex == "ReadyWeaponCount" else len(w.weapons)
    if ex == "ActivePresetName":
        w = g(frame, "weapons")
        return (w.preset_name or None) if w is not None else None
    if ex == "AllPowerOn":
        return {model.ON: True, model.OFF: False}.get(model.read_state(frame, {"path": "@all_power"}))
    if ex.startswith("FirstPresent("):
        return {model.ON: True, model.OFF: False}.get(model.read_state(frame, {"path": "@light_amp"}))
    return None


def number(fid, v):
    """The value as the number StarDeck compares and draws (after transform), or None."""
    f = FIELDS[fid]
    if isinstance(v, tuple):
        v = v[0]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    v = float(v)
    t = f.get("transform")
    if t:
        v *= t.get("multiply", 1)
    return v


def text(fid, v, key=True):
    """The value as text, as on a Stream Deck key (key=True uses the short forms)."""
    f = FIELDS[fid]
    if v is None:
        return "--"
    if isinstance(v, bool):
        w = f.get("words", {})
        s = w.get("on" if v else "off", "ON" if v else "OFF")
        return f.get("short", {}).get(s, s) if key else s
    if isinstance(v, str):
        if v in ("UNSPECIFIED", "") and f.get("zero_sentinel"):
            return f["zero_sentinel"]
        s = f.get("words", {}).get(v, v.replace("_", " "))
        return f.get("short", {}).get(s, s) if key else s
    n = number(fid, v)
    if n is None:
        return "--"
    sen = f.get("sentinel")
    if sen and ((sen.get("also_non_finite") and not math.isfinite(n)) or ("abs_ge" in sen and abs(n) >= sen["abs_ge"])):
        return sen.get("render", "--")
    if n == 0 and f.get("zero_sentinel") and f["kind"] in ("Count", "Scalar"):
        return f["zero_sentinel"]
    if f.get("levels"):
        lv = f["levels"]
        s = lv[max(0, min(len(lv) - 1, int(n)))]
        return f.get("short", {}).get(s, s) if key else s
    sm = f.get("summarize")
    if sm == "duration":
        s = max(0, int(math.ceil(n)))
        h, m, sec = s // 3600, s % 3600 // 60, s % 60
        return "%d:%02d:%02d" % (h, m, sec) if h else "%d:%02d" % (m, sec)
    if sm == "distance":
        n = max(0.0, n)
        for div, unit, p in ((1e9, "Gm", 2), (1e6, "Mm", 2), (1e3, "km", 1)):
            if n >= div:
                return "%.*f %s" % (p, n / div, unit)
        return "%d m" % n
    unit = f.get("unit", "")
    if f["kind"] == "Ratio01" and not f.get("transform"):
        return "%d%%" % round(n * 100)
    if isinstance(sm, dict) and abs(n) >= sm["threshold"]:
        return "%.*f%s" % (sm.get("precision", 1), n / sm["divisor"], sm["suffix"]) + ((" " + unit) if unit and unit != "%" else "")
    if (f.get("compact") or {}).get("style") == "SiSuffix" and abs(n) >= 10000:
        for div, suf in ((1e9, "G"), (1e6, "M"), (1e3, "k")):
            if abs(n) >= div:
                return "%.1f%s" % (n / div, suf) + ((" " + unit) if unit else "")
    p = f.get("precision", 0 if f["kind"] in ("Count",) else 1)
    s = "%.*f" % (p, n)
    if unit == "%":
        return s + "%"
    return s + ((" " + unit) if unit else "")


def fraction(fid, v, rng=None):
    """0..1 for a bar, ring or arc; None when the field has no natural range."""
    f = FIELDS[fid]
    if isinstance(v, tuple):
        return max(0.0, min(1.0, v[0] / v[1])) if v[1] else None
    if f["kind"] == "Ratio01" and isinstance(v, (int, float)) and not isinstance(v, bool):
        return max(0.0, min(1.0, float(v)))
    n = number(fid, v)
    if n is None:
        return None
    if rng:
        lo, hi = rng
        return max(0.0, min(1.0, (n - lo) / (hi - lo))) if hi != lo else None
    if fid == "ambient_radiation":
        return max(0.0, min(1.0, n / 1.5))
    return None


def level(fid, v):
    """ok / warn / bad / none, from the field's thresholds (and the annunciator states)."""
    f = FIELDS[fid]
    if v is None:
        return "none"
    if fid.startswith("ann_"):
        return {"NOMINAL": "ok", "OFF": "none", "MINOR_ON": "warn", "MINOR_FLASHING": "warnblink",
                "MAJOR_ON": "bad", "MAJOR_FLASHING": "badblink"}.get(v, "none")
    if isinstance(v, bool):
        if fid == "breathable":
            return "ok" if v else "warn"
        return "lit" if v else "none"
    n = number(fid, v)
    if isinstance(v, tuple) and f["kind"] == "Gauge" and v[1]:
        n = 100.0 * v[0] / v[1] if fid != "health" else v[0]
    if n is None:
        return "none"
    lo, hi = f.get("low"), f.get("high")
    if lo:
        for name, lv in (("critical", "badblink"), ("danger", "bad"), ("warning", "warn")):
            if name in lo and n <= lo[name]:
                return lv
    if hi:
        for name, lv in (("critical", "badblink"), ("danger", "bad"), ("warning", "warn")):
            if name in hi and n >= hi[name]:
                return lv
    return "ok" if (lo or hi or f["kind"] in ("Ratio01", "Gauge")) else "none"
