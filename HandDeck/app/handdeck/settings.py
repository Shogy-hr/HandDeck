"""The settings you can change in VR (SET page on the panel, and HandDeck's tab in the SteamVR dashboard).

Each one lives in config.ini; a change is written back there straight away, keeping the file's comments.
"""
import re

# key in cfg, ini section, ini key, label, kind, (min, max, step) or choices
THEMES = ("handdeck", "military", "navy", "pirate", "alien", "argo", "arccorp", "crusader", "hurston", "microtech", "greycat")
THEME_LABEL = {"handdeck": "HANDDECK", "military": "MILITARY", "navy": "NAVY", "pirate": "PIRATE", "alien": "ALIEN",
               "argo": "ARGO", "arccorp": "ARCCORP", "crusader": "CRUSADER", "hurston": "HURSTON", "microtech": "MICROTECH",
               "greycat": "GREYCAT"}

# where the Stream Deck pages come from: your Stream Deck (sync), the editor's deck.json, or StarDeck's standard pages
SD_SOURCES = ("sync", "file", "plus", "xl", "mk2", "plus-xl", "mini", "neo", "galleon", "mobile")
SD_LABEL = {"sync": "MY STREAM DECK", "file": "DECK.JSON", "plus": "STANDARD +", "xl": "STANDARD XL",
            "mk2": "STANDARD MK.2", "plus-xl": "STANDARD + XL", "mini": "STANDARD MINI", "neo": "STANDARD NEO",
            "galleon": "GALLEON", "mobile": "MOBILE"}

VOICE_CHOICES = ["female", "male"]      # + your own voice folders (HandDeck finds them at start)
# alerts that are spoken (LIGHT + VOICE); the others sound a tone
VOICE_KEYS = {"al_pullup", "al_altitude", "al_missile", "al_eject", "al_hits", "al_oxygen", "al_fuel", "al_qt",
              "al_overheat", "al_health", "al_decoupled", "al_blueprint"}

ITEMS = [
    ("theme", "panel", "theme", "THEME", "choice", THEMES),
    ("layout", "panel", "layout", "LAYOUT", "choice", ("handdeck", "streamdeck")),
    ("sd_source", "streamdeck", "source", "STREAM DECK", "choice", SD_SOURCES),
    ("anchor", "panel", "anchor", "PANEL ON", "choice", ("world", "left", "right")),
    ("auto_place", "panel", "auto_place", "SEAT / ON FOOT", "bool", None),   # AUTO: seat = in front, on foot = arm
    ("arm_style", None, None, "ARM PANEL", "info", None),   # shows only: follows PANEL ON (no keys)
    ("wrist_look", "panel", "wrist", "ON THE WRIST", "choice", ("watch", "band")),
    ("beam", "panel", "beam", "BEAM", "num", (0.0, 1.0, 0.25)),
    ("opacity", "panel", "opacity", "OPACITY", "num", (0.3, 1.0, 0.1)),
    ("gaze_fade", "panel", "gaze_fade", "FADE WHEN NOT LOOKING", "choice", ("off", "light", "strong")),
    ("width_m", "panel", "width_m", "SIZE", "num", (0.24, 0.50, 0.02)),
    ("tilt_deg", "panel", "tilt_deg", "TILT", "num", (0, 80, 5)),
    ("down_m", "panel", "down_m", "HEIGHT", "num", (-0.50, 0.80, -0.02)),     # + raises the panel
    ("forward_m", "panel", "forward_m", "DISTANCE", "num", (0.15, 1.20, 0.02)),
    ("reset_pos", None, None, "RESET POSITION", "action", None),
    ("tip_reach_m", "hands", "tip_reach_cm", "FINGER REACH", "num", (-0.03, 0.08, 0.005)),
    ("calibrate", None, None, "CALIBRATE FINGER", "action", None),
    ("calib_start", "hands", "calibrate_at_start", "CALIBRATE AT START", "choice", ("ask", "always", "off")),
    ("show_hands", "hands", "show_hands", "SHOW HANDS", "bool", None),
    ("ctl_ghost", "hands", "controller_ghost", "CONTROLLER GHOST", "choice", ("off", "tip", "full")),
    ("quest_hands", "hands", "quest_hands", "QUEST HANDS", "choice", ("auto", "hands", "controllers")),
    ("finger_dot", "hands", "finger_dot", "FINGER DOT", "choice", ("off", "panel", "always")),
    ("umeframe_fingers", "hands", "umeframe_fingers", "UMEFRAME FINGERS", "bool", None),
    ("two_finger_laser", "hands", "two_finger_laser", "TWO-FINGER LASER", "bool", None),
    ("hold_s", "touch", "hold_s", "HOLD TIME", "num", (0.3, 3.0, 0.1)),
    ("primary_hand", "hands", "primary_hand", "MAIN HAND", "choice", ("right", "left", "both")),
    ("click", "touch", "click_sound", "CLICK SOUND", "bool", None),
    # ALERTS on the watch (or band): OFF / LIGHT / LIGHT + SOUND each (display only)
    ("al_pullup", "alerts", "pull_up", "ALERT: PULL UP", "choice", ("off", "light", "sound")),
    ("al_altitude", "alerts", "altitude", "ALERT: ALTITUDE", "choice", ("off", "light", "sound")),
    ("al_beeps", "alerts", "landing_beeps", "LANDING BEEPS", "bool", None),
    ("al_callouts", "alerts", "gear_callouts", "GEAR CALLOUTS", "bool", None),
    ("al_missile", "alerts", "missile", "ALERT: MISSILE", "choice", ("off", "light", "sound")),
    ("al_decoupled", "alerts", "decoupled", "ALERT: DECOUPLED", "choice", ("off", "light", "sound")),
    ("al_doors", "alerts", "door_open", "ALERT: DOOR OPEN", "choice", ("off", "light", "sound")),
    ("al_landed", "alerts", "landed", "ALERT: LANDED", "choice", ("off", "light", "sound")),
    ("al_health", "alerts", "health", "ALERT: HEALTH / HULL", "choice", ("off", "light", "sound")),
    ("al_eject", "alerts", "hull_critical", "ALERT: HULL CRITICAL / EJECT", "choice", ("off", "light", "sound")),
    ("al_hits", "alerts", "hits", "ALERT: HITS (SHIELD SIDE)", "choice", ("off", "light", "sound")),
    ("al_oxygen", "alerts", "oxygen", "ALERT: OXYGEN LOW", "choice", ("off", "light", "sound")),
    ("al_fuel", "alerts", "bingo_fuel", "ALERT: BINGO FUEL", "choice", ("off", "light", "sound")),
    ("al_qt", "alerts", "quantum_ready", "ALERT: QUANTUM READY", "choice", ("off", "light", "sound")),
    ("al_overheat", "alerts", "overheat", "ALERT: OVERHEAT", "choice", ("off", "light", "sound")),
    ("al_blueprint", "alerts", "new_blueprint", "ALERT: NEW BLUEPRINT", "choice", ("off", "light", "sound")),
    ("edge_glow", "alerts", "edge_glow", "EDGE GLOW", "bool", None),
    # the voices: Windows' FEMALE or MALE voice, or a folder of your own in HandDeck\voices (added at start)
    ("voice", "alerts", "voice", "VOICE", "choice", VOICE_CHOICES),
    ("radio_fx", "alerts", "radio_effect", "RADIO EFFECT", "bool", None),
    ("mix_sounds", "alerts", "sounds_together", "SOUNDS", "bool", None),
    ("locked", "panel", "locked", "LOCK POSITION", "bool", None),
    ("autostart", "app", "autostart", "START WITH STEAMVR", "bool", None),
    ("win_start", "app", "win_start", "START WITH WINDOWS", "bool", None),
    ("update_check", "app", "update_check", "UPDATES", "bool", None),
    ("update", None, None, "CHECK FOR UPDATES", "action", None),
    # the panel without VR: on the desktop (over the game, or a window) and on a phone or a tablet
    ("desk_mode", "desktop", "panel", "DESKTOP PANEL", "choice", ("overlay", "window", "off")),
    ("desk_key", "desktop", "overlay_key", "OVERLAY KEY", "learn", None),
    ("desk_hold", "desktop", "overlay_mode", "OVERLAY KEY MODE", "choice", ("toggle", "hold")),
    ("desk_scale", "desktop", "size", "DESKTOP SIZE", "num", (0.3, 2.5, 0.1)),
    ("nav", None, None, "HAT NAVIGATION", "learn", None),
    ("phone", "phone", "phone", "PHONE / TABLET", "bool", None),
    ("phone_show", None, None, "SHOW PHONE CODE", "action", None),
    ("phone_new", None, None, "NEW PHONE CODE", "action", None),
    # SteamVR's own setting (kept by SteamVR, not in config.ini)
    ("ctl_off_s", None, None, "CONTROLLERS OFF AFTER", "choice", (15, 30, 60, 120, 300, 600)),
    ("side_pages", None, None, "SIDE PAGES", "choice", (0, 1, 2)),   # pages beside the panel (or pull its edge)
    ("window", "panel", "window", "WINDOW", "choice", ("handdeck", "steamvr")),
    ("restart", None, None, "RESTART HANDDECK", "action", None),
    ("quit", None, None, "QUIT HANDDECK", "action", None),
]
BY_KEY = {it[0]: it for it in ITEMS}

# The SET pages in VR: RESTART and QUIT always sit together on the last page (with WINDOW), whatever settings are
# added; a page that isn't full gets empty rows.
LAST_PAGE = ("window", "restart", "quit")


# settings that only mean something in VR: SET leaves them out while HandDeck runs without SteamVR
VR_ONLY = {"anchor", "auto_place", "arm_style", "wrist_look", "beam", "gaze_fade", "width_m", "tilt_deg", "down_m",
           "forward_m", "tip_reach_m", "calibrate", "calib_start", "show_hands", "ctl_ghost", "quest_hands",
           "finger_dot", "umeframe_fingers", "two_finger_laser", "primary_hand", "edge_glow", "autostart",
           "ctl_off_s", "window", "locked", "local_addon"}


# without SteamVR the desktop and phone settings come first; in VR only HAT NAVIGATION of them (the rest is for
# the desktop panel and the phone, set while HandDeck runs without SteamVR, or in config.ini)
DESK_FIRST = ("desk_mode", "desk_key", "desk_hold", "desk_scale", "nav", "phone", "phone_show", "phone_new")
DESK_ONLY = set(DESK_FIRST) - {"nav"}


def set_list(rows=3, desk=False):
    """The SET rows, page by page. desk: without SteamVR (no VR-only settings, the desktop ones first)."""
    keep = lambda k: not (k in VR_ONLY if desk else k in DESK_ONLY)        # noqa: E731
    rest = [it for it in ITEMS if it[0] not in LAST_PAGE and keep(it[0])]
    if desk:
        rest = [BY_KEY[k] for k in DESK_FIRST] + [it for it in rest if it[0] not in DESK_FIRST]
    rest += [None] * (-len(rest) % rows)
    last = [BY_KEY[k] for k in LAST_PAGE if k in BY_KEY and keep(k)]
    return rest + last + [None] * (-len(last) % rows)


SET_LIST = set_list()


def add_local_item(label="TEST LIST"):
    """ON/OFF for a private add-on of your own: shown in SET only when HandDeck found local/addon.py."""
    if "local_addon" in BY_KEY:
        return
    it = ("local_addon", "app", "local_addon", label, "bool", None)
    ITEMS.insert(ITEMS.index(BY_KEY["ctl_off_s"]) + 1, it)
    BY_KEY[it[0]] = it
    SET_LIST[:] = set_list()
DEFAULT_POSITION = {"forward_m": 0.42, "right_m": 0.0, "down_m": 0.30}


# settings whose < > keys must be held (like EXIT SEAT), so a stray tap or laser click can't change them
HOLD_KEYS = {"window", "autostart", "win_start", "umeframe_fingers", "phone_new"}   # UMEFRAME FINGERS off = no finger data at all
# settings chosen with one key per value on the SET page (left key, the two middle cells, right key)
DIRECT = {"anchor": ("left", None, None, "right")}   # the middle only shows where the panel is


# CUSTOMIZE HANDDECK > SETTINGS (the window on the PC): the same settings as SET, in pages, each with a line on what
# it does. SOUND OUTPUT and VOLUME are only here (set once, not in VR).
WINDOW_GROUPS = (
    ("Panel", ("theme", "layout", "sd_source", "opacity", "gaze_fade", "side_pages", "locked", "window")),
    ("Place in VR", ("anchor", "auto_place", "arm_style", "wrist_look", "beam", "width_m", "tilt_deg", "down_m",
                     "forward_m")),
    ("Hands & touch", ("primary_hand", "hold_s", "tip_reach_m", "calib_start", "show_hands", "finger_dot",
                       "ctl_ghost", "quest_hands", "two_finger_laser", "umeframe_fingers")),
    ("Alerts", ("al_pullup", "al_altitude", "al_beeps", "al_callouts", "al_missile", "al_eject", "al_health",
                "al_hits", "al_oxygen", "al_fuel", "al_overheat", "al_decoupled", "al_doors", "al_landed", "al_qt",
                "al_blueprint", "edge_glow")),
    ("Voice & sound", ("sound_out", "volume", "voice", "radio_fx", "mix_sounds", "click")),
    ("Desktop & phone", ("desk_mode", "desk_key", "desk_hold", "desk_scale", "nav", "phone")),
    ("App", ("update_check", "autostart", "win_start", "ctl_off_s", "local_addon")),
)
NEEDS_VR = {"autostart", "ctl_off_s", "side_pages"}     # SteamVR has to run for these to change
HINTS = {
    "theme": "The panel's colours.",
    "layout": "HandDeck's own pages, or the pages of a Stream Deck.",
    "sd_source": "Where the Stream Deck pages come from: your Stream Deck app (live), deck.json saved here, or a "
                 "standard set.",
    "anchor": "Where the panel opens in VR: in front of you, or on your left or right arm.",
    "auto_place": "AUTO: in a seat the panel opens in front of you, on foot it goes on your arm.",
    "arm_style": "How the panel on an arm looks. It follows PANEL ON.",
    "wrist_look": "What you see on your wrist with the panel on an arm: a watch or a band.",
    "beam": "The light from the watch to the panel's lower corners.",
    "opacity": "How see-through the panel is.",
    "gaze_fade": "The panel fades while you look away from it.",
    "width_m": "The panel's size in VR.",
    "tilt_deg": "How far the panel leans back.",
    "down_m": "How high the panel opens in front of you.",
    "forward_m": "How far in front of you the panel opens.",
    "side_pages": "Pages standing beside the panel (you can also pull its side edge out in VR).",
    "locked": "Keeps the panel where it is, so it can't be moved by accident.",
    "window": "HandDeck's own panel, or a tab in the SteamVR dashboard. Restart HandDeck to switch.",
    "primary_hand": "Which hand presses when both hands are at the panel.",
    "hold_s": "How long you hold a red-edged key (EXIT SEAT, EJECT) before it works.",
    "tip_reach_m": "Moves the fingertip point forward or back when presses land too early or too late.",
    "calib_start": "When the game links: offer CALIBRATE FINGER (ASK), always start it, or never.",
    "show_hands": "An outline of your hands in VR.",
    "finger_dot": "The gold dot on your fingertip: off, only at the panel, or always.",
    "ctl_ghost": "An outline of a controller you hold: off, only its tip, or all of it.",
    "quest_hands": "Meta Quest: HandDeck tells hands and controllers apart by itself (AUTO), or always takes one.",
    "two_finger_laser": "Point with two fingers for a laser to the panel.",
    "umeframe_fingers": "Finger data from UmeFrame hand tracking. OFF: hands from the hand pose only.",
    "al_pullup": "Gear up and the ground coming fast.",
    "al_altitude": "Gear up, low and sinking.",
    "al_beeps": "Gear down: beeps faster and faster down to the ground.",
    "al_callouts": "Says GEAR GOING DOWN and GEAR GOING UP.",
    "al_missile": "A missile is coming at you.",
    "al_eject": "The hull is almost gone: EJECT.",
    "al_health": "Your health or the hull is low.",
    "al_hits": "A hit: the side of the shield that was hit glows, and the voice says it.",
    "al_oxygen": "Your oxygen is low.",
    "al_fuel": "Hydrogen or quantum fuel almost empty.",
    "al_overheat": "A power, thruster or cooler warning light on MAJOR.",
    "al_decoupled": "The ship is in decoupled mode.",
    "al_doors": "A door of your ship is open.",
    "al_landed": "You have landed.",
    "al_qt": "The quantum drive is ready again.",
    "al_blueprint": "A new blueprint has arrived.",
    "edge_glow": "A soft red glow at the edge of your view during red alerts.",
    "sound_out": "Where HandDeck's voices, alert sounds and clicks play. Windows can change its default output by "
                 "itself; one chosen here stays.",
    "volume": "How loud HandDeck's voices, alert sounds and clicks are. The game's own volume stays as it is.",
    "voice": "Windows' female or male voice, or a voice of your own (a folder in HandDeck\\voices).",
    "radio_fx": "The voices sound like a cockpit radio.",
    "mix_sounds": "TOGETHER: a voice can play over a beep. ONE AT A TIME: the more important sound first.",
    "click": "A click for every key you press.",
    "desk_mode": "Without VR: the panel over the game (shown with the overlay key), in a window of its own, or off.",
    "desk_key": "The key that shows the panel over the game. It works while Star Citizen is in front (in a "
                "browser MOUSE 4 is BACK); the panel goes away when you switch to another program and comes back "
                "with the game.",
    "desk_hold": "Press the overlay key to open and close the panel, or hold it to show the panel.",
    "desk_scale": "The size of the panel on the desktop (the mouse wheel over it works too).",
    "nav": "A hat or stick that moves from key to key and presses them.",
    "phone": "The panel on a phone or tablet in your home network.",
    "update_check": "HandDeck looks for a new version now and then.",
    "autostart": "HandDeck starts by itself when SteamVR starts.",
    "win_start": "HandDeck starts quietly with Windows (its icon next to the clock) and waits for the game. It never "
                 "starts SteamVR.",
    "ctl_off_s": "SteamVR's own setting: controllers switch off after this long unused.",
    "local_addon": "Your own add-on on this PC.",
}


def window_list(cur, in_vr, devices=(), skip=None):
    """CUSTOMIZE HANDDECK > SETTINGS: the pages and their settings with what they are now. cur(key): the value now
    (for OVERLAY KEY and HAT NAVIGATION the text the panel shows). devices: Windows' sound outputs. skip: {key:
    choices the window leaves out}."""
    skip = skip or {}
    pages = []
    for name, keys in WINDOW_GROUPS:
        items = []
        for key in keys:
            if key == "sound_out":
                now = str(cur(key) or "")
                ch = [{"v": "", "t": "WINDOWS DEFAULT"}] + [{"v": d, "t": d} for d in devices]
                if now and now not in devices:
                    ch.append({"v": now, "t": now + " (NOT CONNECTED NOW)"})
                items.append({"key": key, "label": "SOUND OUTPUT", "kind": "device", "value": now, "hint": HINTS[key],
                              "text": [c["t"] for c in ch if c["v"] == now][0], "choices": ch})
                continue
            if key == "volume":
                v = cur(key)
                v = 100 if v is None else int(v)
                items.append({"key": key, "label": "VOLUME", "kind": "range", "value": v, "min": 0, "max": 100,
                              "step": 5, "text": "%d %%" % v, "hint": HINTS[key]})
                continue
            it = BY_KEY.get(key)
            if it is None:
                continue
            label, kind, spec = it[3], it[4], it[5]
            v = cur(key)
            d = {"key": key, "label": label, "kind": kind, "hint": HINTS.get(key, ""), "hold": key in HOLD_KEYS}
            if key in NEEDS_VR and not in_vr:
                d["off"] = "Change it while SteamVR runs."
            elif key in VR_ONLY and not in_vr:
                d["note"] = "Used in VR."
            if kind == "learn":
                d["text"] = str(v or "OFF")
                d["off"] = "Set it on the panel: SET > %s." % label
            elif kind == "info":
                d["text"] = show(key, v)
            elif kind == "bool":
                d["value"] = bool(v)
                d["text"] = show(key, bool(v))
                d["choices"] = [{"v": False, "t": show(key, False)}, {"v": True, "t": show(key, True)}]
            elif kind == "choice":
                d["value"] = v
                d["text"] = show(key, v) if v is not None else "--"
                d["choices"] = [{"v": c, "t": show(key, c)} for c in spec if c not in skip.get(key, ())]
            elif kind == "num":
                d["value"] = v
                d["text"] = show(key, v) if v is not None else "--"
            else:
                continue
            items.append(d)
        if items:
            pages.append({"name": name, "items": items})
    return pages


def window_check(key, value=None, step=None, devices=(), now=None):
    """A change the window asks for: (key, direction) for the SET code (("=", value) or +1 / -1), or ValueError."""
    if key == "volume":
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
            raise ValueError("a volume is 0 to 100")
        return key, ("=", value)
    if key == "sound_out":
        v = str(value if value is not None else "").strip()
        if len(v) > 64 or (v and v not in devices and v != now):
            raise ValueError("that sound output isn't there")
        return key, ("=", v)
    it = BY_KEY.get(key)
    if it is None or it[4] in ("action", "learn", "info"):
        raise ValueError("not a setting the window changes")
    kind, spec = it[4], it[5]
    if kind == "num":
        if step not in (1, -1) or isinstance(step, bool):
            raise ValueError("a step is +1 or -1")
        return key, step
    if kind == "bool":
        if not isinstance(value, bool):
            raise ValueError("ON or OFF")
        return key, ("=", value)
    if isinstance(value, bool) or value not in list(spec):
        raise ValueError("not one of its choices")
    return key, ("=", value)


def show(key, value):
    """Text for a value, as the panel shows it."""
    kind = BY_KEY[key][4]
    if key == "opacity":
        return "%d %%" % round(value * 100)
    if key == "width_m":
        return "%d cm" % round(value * 100)
    if key == "tilt_deg":
        return "%d deg" % round(value)
    if key == "hold_s":
        return "%.1f s" % value
    if key == "down_m":
        cm = round(value * 100)
        return "AT EYE LEVEL" if cm == 0 else ("%d cm BELOW EYES" % cm if cm > 0 else "%d cm ABOVE EYES" % -cm)
    if key == "forward_m":
        return "%d cm" % round(value * 100)
    if key == "tip_reach_m":
        return "%+.1f cm" % (value * 100) if abs(value) >= 0.0005 else "0.0 cm"
    if key == "update":
        return value or "TAP TO CHECK"
    if key == "desk_mode":
        return {"overlay": "OVER THE GAME", "window": "WINDOW", "off": "OFF"}.get(value, str(value).upper())
    if key == "desk_hold":
        return "HOLD TO SHOW" if value == "hold" else "PRESS: OPEN / CLOSE"
    if key == "desk_scale":
        return "AUTO" if not value else "%d %%" % round(value * 100)
    if kind == "learn":
        return value or "OFF"
    if key == "phone_show":
        return value or "PHONE IS OFF"
    if key == "phone_new":
        return "LOCKS PHONES OUT"
    if key == "al_beeps":
        return "ON (GEAR DOWN)" if value else "OFF"
    if key == "al_callouts":
        return "ON (VOICE)" if value else "OFF"
    if key == "finger_dot":
        return {"off": "OFF", "panel": "AT THE PANEL", "always": "ALWAYS"}.get(value, str(value).upper())
    if key == "gaze_fade":
        return {"off": "OFF", "light": "LIGHT", "strong": "STRONG"}.get(value, str(value).upper())
    if key == "al_hits":
        return {"off": "OFF", "light": "SIDE GLOW", "sound": "GLOW + VOICE"}.get(value, str(value).upper())
    if key in VOICE_KEYS:
        return {"off": "OFF", "light": "LIGHT", "sound": "LIGHT + VOICE"}.get(value, str(value).upper())
    if key == "voice":
        return str(value).upper()
    if key == "radio_fx":
        return "ON (COCKPIT RADIO)" if value else "OFF"
    if key == "ctl_ghost":
        return {"off": "OFF", "tip": "TIP ONLY", "full": "FULL"}.get(value, str(value).upper())
    if key == "mix_sounds":
        return "TOGETHER" if value else "ONE AT A TIME"
    if key.startswith("al_"):
        return {"off": "OFF", "light": "LIGHT", "sound": "LIGHT + SOUND"}.get(value, str(value).upper())
    if key == "edge_glow":
        return "ON (RED ALERTS)" if value else "OFF"
    if key == "auto_place":
        return "AUTO" if value else "MANUAL"
    if key == "calib_start":
        return {"ask": "ASK", "always": "ALWAYS", "off": "OFF"}.get(value, str(value).upper())
    if key == "update_check":
        return "CHECK FOR NEW" if value else "OFF"
    if kind == "action":
        return "TAP TWICE" if key in ("restart", "quit") else "TAP < or >"
    if key == "side_pages":
        return {0: "OFF", 1: "1 (2 PAGES)", 2: "2 (3 PAGES)"}.get(value, "--")
    if key == "ctl_off_s":
        if value is None:
            return "--"
        return "%d s" % value if value < 60 else "%g min" % (value / 60)
    if key == "anchor":
        return {"world": "IN FRONT", "left": "LEFT ARM", "right": "RIGHT ARM"}.get(value, str(value).upper())
    if key == "wrist_look":
        return "WATCH" if value == "watch" else "BAND"
    if key == "beam":
        return "OFF" if value <= 0 else "%d %%" % round(value * 100)
    if key == "arm_style":
        return "OPENS IN FRONT" if value == "front" else "ON HAND"
    if key == "theme":
        return THEME_LABEL.get(value, str(value).upper())
    if key == "layout":
        return "STREAM DECK" if value == "streamdeck" else "HANDDECK"
    if key == "sd_source":
        return SD_LABEL.get(value, str(value).upper())
    if key == "window":
        return "STEAMVR TAB" if value == "steamvr" else "OWN PANEL"
    if kind == "bool":
        return "ON" if value else "OFF"
    return str(value).upper()


def step(key, value, direction):
    """The next value up (+1) or down (-1); bools and choices go round. ("=", value) sets that value."""
    if isinstance(direction, tuple):
        return direction[1]
    _k, _s, _i, _l, kind, spec = BY_KEY[key]
    if kind == "bool":
        return not value
    if kind == "choice":
        i = spec.index(value) if value in spec else 0
        return spec[(i + direction) % len(spec)]
    if kind in ("action", "learn"):
        return value
    lo, hi, st = spec
    v = round((value + direction * st) / st) * st
    return round(min(hi, max(lo, v)), 3)


def ini_text(key, value):
    kind = BY_KEY[key][4]
    if kind == "bool":
        return "1" if value else "0"
    if key in ("width_m", "down_m", "forward_m"):
        return "%.2f" % value
    if key == "tip_reach_m":
        return "%g" % round(value * 100, 1)
    if key == "desk_scale":
        return "%.3f" % value
    if kind == "num":
        return ("%g" % round(value, 3))
    return str(value)


def ini_lines(text):
    """The lines of an ini file as configparser reads them: only a line break ends a line. (str.splitlines() also cuts
    at \\v, \\f and a few more, and 1.0.0 - 1.0.2 wrote such a cut file back: it could no longer be read.)"""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def save(path, section, key, text):
    """Sets key = text in [section] of an ini file, keeping everything else (comments too) as it is."""
    try:
        lines = ini_lines(open(path, encoding="utf-8-sig").read())
    except OSError:
        lines = []
    sec = None
    start = end = None
    for i, line in enumerate(lines):
        t = line.strip()
        if t.startswith("[") and t.endswith("]"):
            if sec == section and end is None:
                end = i
            sec = t[1:-1]
            if sec == section:
                start = i
            continue
        if sec == section and re.match(r"\s*%s\s*=" % re.escape(key), line):
            lines[i] = "%s = %s" % (key, text)
            break
    else:
        if start is None:
            lines += ["", "[%s]" % section, "%s = %s" % (key, text)]
        else:
            at = end if end is not None else len(lines)
            while at > start + 1 and not lines[at - 1].strip():
                at -= 1
            lines.insert(at, "%s = %s" % (key, text))
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines).rstrip() + "\n")
