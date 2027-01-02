"""What the panel shows: pages of buttons, how each button reads its state from a telemetry frame,
and which game action a press sends.

Field paths, toggle actions and the on/off reading of each state follow CIG's StarDeck
(sc-field-catalog/fields.toml and keys/state_toggle.rs), so a button here behaves like the same key
on a Stream Deck.
"""
import re

# Mirrored states of a toggle
UNKNOWN, OFF, ON, DEPLOYING, RETRACTING = "unknown", "off", "on", "deploying", "retracting"

_ENUM_STATE = {   # enum member name (prefix stripped) -> mirrored state, as StarDeck's of_enum
    "RETRACTED": OFF, "DEPLOYED": ON, "DEPLOYING": DEPLOYING, "RETRACTING": RETRACTING,
    "OPENED": ON, "CLOSED": OFF,
    "UNLOCKED": OFF, "LOCKED": ON,   # the action locks, so LOCKED is on
}


def _get(msg, path):
    """Follows a dotted path through protobuf messages; None when a message on the way is absent."""
    cur = msg
    for part in path.split("."):
        if cur is None:
            return None
        try:
            if cur.HasField(part) is False:
                return None
        except ValueError:   # scalar field without presence: always readable
            pass
        cur = getattr(cur, part, None)
    return cur


def _enum_name(msg, path, value):
    """'VEHICLE_COMPONENT_DEPLOYMENT_STATE_DEPLOYED' -> 'DEPLOYED' style member name, or None."""
    parent_path, _, field = path.rpartition(".")
    parent = _get(msg, parent_path) if parent_path else msg
    if parent is None:
        return None
    fd = parent.DESCRIPTOR.fields_by_name[field]
    ev = fd.enum_type.values_by_number.get(value) if fd.enum_type else None
    if ev is None:
        return None
    prefix = _snake_upper(fd.enum_type.name) + "_"
    return ev.name[len(prefix):] if ev.name.startswith(prefix) else ev.name


def _snake_upper(name):
    out = ""
    for i, c in enumerate(name):
        if c.isupper() and i and not name[i - 1].isupper():
            out += "_"
        out += c.upper()
    return out


def read_state(frame, field):
    """Mirrored state of a toggle field in a frame."""
    if frame is None:
        return UNKNOWN
    path = field["path"]
    if path == "@all_power":
        p = _get(frame, "vehicle.state.power")
        if p is None:
            return UNKNOWN
        # POWER follows the power plant, like the game's own power button (1.0.0 wanted all 9 systems on and said
        # OFF while the ship ran with one system off)
        st = ON if p.powerplants else OFF
    elif path == "@light_amp":
        if frame.HasField("turret"):
            st = ON if frame.turret.light_amplification else OFF
        else:
            s = _get(frame, "vehicle.state.flight.settings")
            if s is None:
                return UNKNOWN
            st = ON if s.flight_light_amplification else OFF
    else:
        v = _get(frame, path)
        if v is None:
            return UNKNOWN
        if isinstance(v, bool):
            st = ON if v else OFF
        elif isinstance(v, int):
            name = _enum_name(frame, path, v)
            st = _ENUM_STATE.get(name, UNKNOWN) if name else UNKNOWN
        elif hasattr(v, "enabled") and hasattr(v, "active"):   # Availability: enabled = the pilot's setting
            st = ON if v.enabled else OFF
        else:
            return UNKNOWN
    if field.get("invert") and st != UNKNOWN:
        st = {ON: OFF, OFF: ON, DEPLOYING: RETRACTING, RETRACTING: DEPLOYING}[st]
    return st


def engines_off(frame):
    """True when the ship's engines are switched off (the game then sends 0 % hydrogen fuel)."""
    p = _get(frame, "vehicle.state.power") if frame is not None else None
    return p is not None and not p.engines


def enum_text(frame, path):
    v = _get(frame, path) if frame is not None else None
    if v is None or not isinstance(v, int):
        return None
    return _enum_name(frame, path, v)


# --- fields (as StarDeck's fields.toml) ------------------------------------------------------------
F = {
    "gear":        {"path": "vehicle.state.flight.state.gear", "action": "v_toggle_landing_system"},
    "vtol":        {"path": "vehicle.state.flight.state.vtol", "action": "v_vtol_toggle"},
    "lights":      {"path": "vehicle.state.lights_enabled", "action": "v_lights"},
    "light_amp":   {"path": "@light_amp", "action": "v_light_amplification_toggle"},
    "decouple":    {"path": "vehicle.state.flight.settings.ifcs_coupled", "action": "v_ifcs_vector_decoupling_toggle", "invert": True},
    "cruise":      {"path": "vehicle.state.flight.settings.ifcs_cruise_mode", "action": "v_ifcs_throttle_swap_mode"},
    "pwr_all":     {"path": "@all_power", "action": "v_power_toggle"},
    "pwr_eng":     {"path": "vehicle.state.power.engines", "action": "v_power_toggle_thrusters"},
    "pwr_shld":    {"path": "vehicle.state.power.shield_generators", "action": "v_power_toggle_shields"},
    "pwr_wpn":     {"path": "vehicle.state.power.weapons", "action": "v_power_toggle_weapons"},
    "doors":       {"path": "vehicle.state.doors.open_state", "action": "v_toggle_all_doors"},
    "door_lock":   {"path": "vehicle.state.doors.lock_state", "action": "v_toggle_all_doorlocks"},
    "g_safe":      {"path": "vehicle.state.flight.settings.ifcs_g_safe", "action": "v_ifcs_toggle_gforce_safety"},
    "esp":         {"path": "vehicle.state.flight.settings.ifcs_esp", "action": "v_ifcs_toggle_esp"},
    "spd_lim":     {"path": "vehicle.state.flight.settings.ifcs_speed_limiter", "action": "v_ifcs_speed_limiter_toggle"},
    "prox":        {"path": "vehicle.state.flight.settings.ifcs_proximity_assist", "action": "v_ifcs_proximity_assist_toggle"},
    "gravcomp":    {"path": "vehicle.state.flight.settings.ifcs_gravity_compensation", "action": "v_ifcs_gravity_compensation_toggle"},
    "gimbal":      {"path": "weapons.settings.gimbals_locked", "action": "v_weapon_gimbals_state_toggle", "invert": True},
}


def toggle(label, field):
    return {"kind": "toggle", "label": label, "field": field}


def trigger(label, action, hold=False):
    return {"kind": "trigger", "label": label, "action": action, "hold": hold}


def special(label, what):
    return {"kind": what, "label": label}


# --- display keys: they show the game's state and never send anything to the game ------------------
# gauges and lamps read StarDeck's fields (fields.py); "qt" is HandDeck's own quantum travel tile
GAUGE_LOOKS = ("number", "fill", "ring", "arc", "bar")
# the Stream Deck + dials (here: panels you tap for the next view) and their views
PANELS = {"pilot": ("PILOT", "LAW", "SEAT"), "nav": ("LOC", "QT"), "mission": ("MSN", "OBJ", "BP"),
          "flight": ("ALL", "HDG", "SPD", "ALT", "ATM", "G"), "game": ("STATE", "PERF", "LOAD", "NET"),
          "ship": ("ALL", "DEF", "FUEL")}
PANEL_LABEL = {"pilot": "PILOT", "nav": "NAVIGATION", "mission": "MISSION", "flight": "FLIGHT", "game": "GAME", "ship": "SHIP"}
DISPLAY = ("gauge", "annunciator", "panel", "status", "foreign")
LIVE = ("gauge", "annunciator", "panel", "status", "opmode", "quantum")   # keys that show the game: drawn again as it
                                                                       # changes (a grey key shows nothing of it)


def _field_label(fid):
    from .fields import FIELDS
    return "QUANTUM" if fid == "qt" else FIELDS[fid]["label"]


def gauge(field, look="number"):
    return {"kind": "gauge", "label": _field_label(field), "field": field, "look": look}


def lamp(field):
    return {"kind": "annunciator", "label": _field_label(field), "field": field}


def dial(what, start=None):
    b = {"kind": "panel", "label": PANEL_LABEL[what], "panel": what}
    if start:
        b["start"] = start
    return b


def opmode():
    """Shows the operator mode (FLIGHT, MINING ...); a press steps to the next one."""
    return {"kind": "opmode", "label": "OPER"}


# --- pages: 4 columns x 4 rows ---------------------------------------------------------------------
# Actions and labels follow StarDeck's catalogue (actions.toml / assets.toml, CIG, Star Citizen Developer Terms).
def goto(label, page):
    """A key that opens another page (MINE / SALV / SCAN, MORE emotes)."""
    return {"kind": "goto", "label": label, "target": page}


def held(label, action, ms=1500):
    """A key that holds the game action down for ms (like holding the key), e.g. SCAN."""
    return {"kind": "trigger", "label": label, "action": action, "hold_ms": ms}


_WORK_TABS = [goto("MINE", "MINE"), goto("SALVAGE", "SALV"), goto("SCAN", "SCAN")]
_EMOTES = [("WAVE", "emote_wave"), ("SALUTE", "emote_salute"), ("GREET", "emote_greet"), ("AGREE", "emote_agree"),
           ("DISAGREE", "emote_disagree"), ("CHEER", "emote_cheer"), ("CLAP", "emote_clap"), ("LAUGH", "emote_laugh"),
           ("POINT", "emote_point"), ("COME", "emote_come"), ("WAIT", "emote_wait"), ("DANCE", "emote_dance"),
           ("BOW", "emote_bow"), ("SIT", "emote_sit"), ("FLEX", "emote_flex"),
           ("AT EASE", "emote_atease"), ("ATTENTION", "emote_attention"), ("THREATEN", "emote_threaten"),
           ("TAUNT", "emote_taunt"), ("GLOAT", "emote_gloat"), ("RUDE", "emote_rude"), ("ANGRY", "emote_angry"),
           ("CRY", "emote_cry"), ("GASP", "emote_gasp"), ("FAILURE", "emote_failure"), ("BORED", "emote_bored"),
           ("SLEEP", "emote_sleep"), ("BLAH", "emote_blah"), ("BURP", "emote_burp"), ("SMELL", "emote_smell"),
           ("WHISTLE", "emote_whistle"), ("FLIRT", "emote_flirt"), ("CHICKEN", "emote_chicken"), ("LAUNCH", "emote_launch")]


def _emote_page(n):
    """12 emotes, then < BACK, which page of how many, NEXT > (three pages, round and round)."""
    part = _EMOTES[n * 12:(n + 1) * 12]
    keys = [trigger(lab, act) for lab, act in part] + [None] * (12 - len(part))
    info = {"kind": "pageinfo", "label": "SOCIAL %d / 3" % (n + 1)}
    return keys + [goto("< BACK", "SOCIAL%d" % ((n - 1) % 3 + 1)), info, info, goto("NEXT >", "SOCIAL%d" % ((n + 1) % 3 + 1))]


PAGES = {
    "PILOT": [
        toggle("GEAR", "gear"), toggle("VTOL", "vtol"), toggle("LIGHTS", "lights"), special("NAV / SCM", "master_mode"),
        toggle("DECOUPLE", "decouple"), toggle("CRUISE", "cruise"), toggle("POWER", "pwr_all"), special("QUANTUM", "quantum"),
        toggle("DOORS", "doors"), toggle("DOOR LOCK", "door_lock"), trigger("FLIGHT RDY", "v_flightready"), trigger("PING", "v_invoke_ping"),
        trigger("ATC", "v_atc_request"), trigger("HAIL", "v_target_hail"), toggle("NIGHT VIS", "light_amp"), trigger("EXIT SEAT", "v_emergency_exit", hold=True),
    ],
    "SHIP": [
        toggle("ENGINES", "pwr_eng"), toggle("SHIELDS", "pwr_shld"), toggle("WEAPONS", "pwr_wpn"), toggle("GIMBAL", "gimbal"),
        toggle("G-SAFE", "g_safe"), toggle("ESP", "esp"), toggle("SPEED LIM", "spd_lim"), toggle("PROX ASST", "prox"),
        toggle("GRAV COMP", "gravcomp"), trigger("TURRET 1", "v_enter_remote_turret_1"), trigger("TURRET 2", "v_enter_remote_turret_2"), trigger("TURRET 3", "v_enter_remote_turret_3"),
        trigger("REFUEL", "v_set_refuel_mode"), trigger("DOCKING", "v_toggle_docking_request"), trigger("SCAN MODE", "v_set_scan_mode"), trigger("EJECT", "v_eject", hold=True),
    ],
    "MINE": _WORK_TABS + [special("QUANTUM", "quantum"),
        trigger("MODULE 1", "v_mining_use_consumable1"), trigger("MODULE 2", "v_mining_use_consumable2"), trigger("MODULE 3", "v_mining_use_consumable3"), trigger("PERM MOD", "v_mining_use_permanent_modifier"),
        trigger("FRAC / EXT", "v_toggle_mining_laser_type"), held("SCAN", "v_scanning_trigger_scan"), trigger("PING", "v_invoke_ping"), toggle("LIGHTS", "lights"),
        toggle("GEAR", "gear"), trigger("ATC", "v_atc_request"), special("NAV / SCM", "master_mode"), trigger("JETTISON", "v_jettison_volatile_cargo", hold=True),
    ],
    "SALV": _WORK_TABS + [special("QUANTUM", "quantum"),
        trigger("GIMBAL", "v_salvage_toggle_gimbal_mode"), trigger("GMB RESET", "v_salvage_reset_gimbal"), trigger("FRACTURE", "v_salvage_focus_fracture"), trigger("DISINTEGR", "v_salvage_focus_disintegrate"),
        trigger("MOD LEFT", "v_salvage_cycle_modifiers_left"), trigger("MOD RIGHT", "v_salvage_cycle_modifiers_right"), trigger("MOD STRUCT", "v_salvage_cycle_modifiers_structural"), trigger("FOCUS ALL", "v_salvage_focus_all_heads"),
        trigger("SPACING -", "v_salvage_decrease_beam_spacing"), trigger("SPACING +", "v_salvage_increase_beam_spacing"), trigger("AXIS", "v_salvage_toggle_beam_spacing_axis"), trigger("TRACTOR IN", "tractor_beam_vehicle_decrease_distance"),
    ],
    "SCAN": _WORK_TABS + [special("QUANTUM", "quantum"),
        held("SCAN", "v_scanning_trigger_scan"), trigger("FOCUS +", "v_inc_scan_focus_level"), trigger("FOCUS -", "v_dec_scan_focus_level"), trigger("PING", "v_invoke_ping"),
        toggle("GEAR", "gear"), toggle("VTOL", "vtol"), toggle("LIGHTS", "lights"), toggle("NIGHT VIS", "light_amp"),
        toggle("DECOUPLE", "decouple"), toggle("CRUISE", "cruise"), trigger("ATC", "v_atc_request"), special("NAV / SCM", "master_mode"),
    ],
    "FOOT": [
        trigger("HELMET", "toggleEquipHelmet"), trigger("FLASHLIGHT", "toggle_flashlight"), trigger("MOBIGLAS", "mobiglas"), trigger("STARMAP", "v_starmap"),
        trigger("VISOR WIPE", "visor_wipe"), trigger("INVENTORY", "pc_pit_inventory"), trigger("VR RECENTER", "hmd_recenter"), trigger("THEATER", "hmd_theater_mode_toggle"),
        trigger("CHANNEL", "foip_cyclechannel"), trigger("SELF CAM", "foip_viewownplayer"), trigger("HEAD TRACK", "headtrack_enabled"), trigger("HT RECENTER", "headtrack_recenter_device"),
        trigger("WAVE", "emote_wave"), trigger("SALUTE", "emote_salute"), trigger("POINT", "emote_point"), goto("EMOTES", "SOCIAL1"),
    ],
    "SOCIAL1": _emote_page(0),
    "SOCIAL2": _emote_page(1),
    "SOCIAL3": _emote_page(2),
}
# the tabs along the top; WORK and SOCIAL open the page of that group you used last
PAGES["INFO"] = [                   # gauges, lights and panels: display only (a panel's tap shows its next view)
    gauge("health"), gauge("oxygen", "ring"), gauge("breathable"), gauge("ambient_radiation", "arc"),
    lamp("ann_hit"), lamp("ann_prox"), lamp("ann_misl"), gauge("h2_fuel", "bar"),
    gauge("boost_reserves", "bar"), gauge("shields", "bar"), gauge("hull", "bar"), gauge("qt"),
    dial("pilot"), dial("nav"), dial("mission"), dial("flight", "AUTO"),
]
PAGES["MY"] = [None] * 16            # your own page: build it in the editor (shogy-hr.com/handdeck/editor/)
# the tabs, in the order the bar shows them (the < > arrows page through them a group at a time): flying, on foot
# and BLUEPRINTS always come first. BPLIST is the BLUEPRINTS page (its tab says BLUEPRINTS). MEMGAME, the game of
# pairs (memory.py, its tab says MEMORY), is always last.
BP_TAB = "BPLIST"
MEM_TAB = "MEMGAME"
SPECIAL = ("SET", BP_TAB, MEM_TAB)   # pages HandDeck draws itself (not keys of a page); never a side page
MEM_ON = False           # the MEMORY tab shows: hidden at first, tap the HandDeck logo 3 times (config.ini [pages] memory)
PAGE_ORDER = ["PILOT", "FOOT", BP_TAB, "SHIP", "WORK", "SOCIAL", "INFO", "MY", MEM_TAB]
GROUPS = {"WORK": ("MINE", "SALV", "SCAN"), "SOCIAL": ("SOCIAL1", "SOCIAL2", "SOCIAL3")}
COLS, ROWS = 4, 4
HD_PAGES, HD_ORDER, HD_GROUPS = PAGES, PAGE_ORDER, GROUPS
# your own pages (CUSTOMIZE HANDDECK > + NEW PAGE): OWN1 ... OWN12, with the names you gave them, as tabs after MY.
# The id stays when a page is renamed or moved, so a key that opens it keeps working.
MAX_OWN = 12
OWN_ID = re.compile(r"^OWN([1-9]|1[0-2])$")
HD_LABELS = {}


def own_name(text):
    """A page name as the tab shows it: capitals, digits, space and & + / . - (at most 10)."""
    t = re.sub(r"[^A-Z0-9 &+/.\-]", "", str(text or "").upper())
    return re.sub(r"\s+", " ", t).strip()[:10]


def own_pages():
    """Your own pages in tab order: [(id, name), ...]."""
    return [(p, HD_LABELS[p]) for p in HD_ORDER if p in HD_LABELS]


def _forget_own():
    for pid in list(HD_LABELS):
        HD_PAGES.pop(pid, None)
        if pid in HD_ORDER:
            HD_ORDER.remove(pid)
    HD_LABELS.clear()
_BUILTIN_HD = None          # HandDeck's own pages, kept before a layout.json changes them (reset_layout)


# --- STREAM DECK style: any Stream Deck model, from StarDeck's standard profile or the user's own --------
# A deck (streamdeck.py) has pages of cols x rows keys and a strip of dials; here a page is one list:
# the keys first, then the dials. Pages that are folders have no tab (a key opens them).
DECK = None
SD_PAGES, SD_ROLES, SD_LABELS, SD_TABS = {}, {}, {}, []
STYLE = "handdeck"


def set_deck(deck):
    """Uses this deck (from streamdeck.py) for the Stream Deck style: with the plugins HandDeck has now (a grey key of a
    plugin added since works, a Multi Action learns its plugins)."""
    global DECK, SD_PAGES, SD_ROLES, SD_LABELS, SD_TABS
    from . import streamdeck
    deck = streamdeck.live(deck)
    DECK = deck
    SD_PAGES = {p["name"]: list(p["keys"]) + list(p["dials"]) for p in deck["pages"]}
    SD_ROLES = {p["name"]: p.get("role") for p in deck["pages"]}
    SD_LABELS = {p["name"]: p["label"] for p in deck["pages"]}
    tabs = [p["name"] for p in deck["pages"] if p.get("tab", True)]
    first = [n for want in ("flight", "foot") for n in tabs if SD_ROLES.get(n) == want][:2]
    SD_TABS = first + [BP_TAB] + [n for n in tabs if n not in first and n != MEM_TAB] + [MEM_TAB]
    if STYLE == "streamdeck":
        set_style("streamdeck")


def set_style(style):
    """'handdeck' (4 x 4 keys) or 'streamdeck' (the shape and pages of a Stream Deck)."""
    global PAGES, PAGE_ORDER, GROUPS, STYLE
    STYLE = "streamdeck" if style == "streamdeck" and DECK else "handdeck"
    if STYLE == "streamdeck":
        PAGES, PAGE_ORDER, GROUPS = dict(SD_PAGES), list(SD_TABS), {}
    else:
        PAGES, PAGE_ORDER, GROUPS = HD_PAGES, HD_ORDER, HD_GROUPS


def is_sd(page):
    return STYLE == "streamdeck" and page in SD_PAGES


def shape():
    """(columns, rows, dials) of the pages on show."""
    if STYLE == "streamdeck":
        return DECK["cols"], DECK["rows"], DECK["dials"]
    return COLS, ROWS, 0


def tab_label(name):
    if name == BP_TAB:
        return "BLUEPRINTS"
    if name == MEM_TAB:
        return "MEMORY"
    return SD_LABELS.get(name, name) if STYLE == "streamdeck" else HD_LABELS.get(name, name)


# your own order and groups of the tabs (config.ini [pages]; later the web editor): {"handdeck": [[tab, ...], ...]}
CUSTOM_GROUPS = {}


def parse_order(text):
    """'PILOT, FOOT, BLUEPRINTS | SHIP, WORK' -> [["PILOT", "FOOT", "BLUEPRINTS"], ["SHIP", "WORK"]] (None when empty)."""
    groups = [[x.strip() for x in g.split(",") if x.strip()] for g in (text or "").split("|")]
    groups = [g for g in groups if g]
    return groups or None


def tab_order():
    """The tabs in their order, without MEMORY while it is hidden."""
    return [t for t in PAGE_ORDER if t != MEM_TAB or MEM_ON]


def tab_groups(slots):
    """The tabs in groups of at most `slots` (one group = what the bar shows at a time)."""
    order = tab_order()
    custom = CUSTOM_GROUPS.get(STYLE)
    if custom:
        def find(word):
            w = word.strip().upper()
            for t in order:
                if w in (t.upper(), tab_label(t).upper()):
                    return t
            return None
        out, used = [], set()
        for g in custom:
            names = [t for t in (find(w) for w in g) if t and t not in used]
            used.update(names)
            for i in range(0, len(names), slots):
                out.append(names[i:i + slots])
        if out:
            mine = [t for t in order if t in HD_LABELS and t not in used]   # pages of your own the order doesn't name
            for i in range(0, len(mine), slots):                            # (made in Customize later): after the rest
                out.append(mine[i:i + slots])
            return out
    return [order[i:i + slots] for i in range(0, len(order), slots)] or [[]]


def first_page():
    return PAGE_ORDER[0] if PAGE_ORDER[0] not in GROUPS else GROUPS[PAGE_ORDER[0]][0]


def _add_stardeck_toggles():
    """Every switch StarDeck knows (fields.py) can be a toggle key too, by its StarDeck field id."""
    from .fields import FIELDS
    for fid, f in FIELDS.items():
        if "action" in f and fid not in F:
            path = f.get("path") or ("@all_power" if f.get("extract") == "AllPowerOn" else "@light_amp")
            F[fid] = {"path": path, "action": f["action"]}
            if f.get("invert"):
                F[fid]["invert"] = True
            if f.get("back"):
                F[fid]["back"] = f["back"]


_add_stardeck_toggles()


def tab_of(page):
    for tab, pages in GROUPS.items():
        if page in pages:
            return tab
    return page


def context_page(frame):
    """The page that fits where the player is (display only: it never sends anything to the game)."""
    if frame is None or not frame.HasField("actor") or not frame.actor.HasField("state"):
        return None
    loco = enum_text(frame, "actor.state.locomotion")
    if STYLE == "streamdeck":
        op = enum_text(frame, "actor.state.operator_mode")
        crew = enum_text(frame, "actor.state.crew_role")
        role = None
        if loco in ("ON_FOOT", "EVA"):
            role = "foot"
        elif loco == "SEATED":
            role = {"MINING": "mining", "SALVAGE": "salvage", "SCANNING": "scanning"}.get(op) or \
                ("ship" if crew in ("GUNNER", "CREW") else "flight")
        for want in (role, "flight" if role in ("mining", "salvage", "scanning", "ship") else None):
            for name, r in SD_ROLES.items():
                if want and r == want:
                    return name
        return None
    if loco in ("ON_FOOT", "EVA"):
        return "FOOT"
    if loco == "SEATED":
        op = enum_text(frame, "actor.state.operator_mode")
        if op in ("MINING", "SALVAGE", "SCANNING"):
            return {"MINING": "MINE", "SALVAGE": "SALV", "SCANNING": "SCAN"}[op]
        role = enum_text(frame, "actor.state.crew_role")
        if role == "PILOT":
            return "PILOT"
        if role in ("GUNNER", "CREW"):
            return "SHIP"
    return None


def button_view(btn, frame, allowed):
    """(state, sub_text, action_to_send, enabled) for one button in the current frame."""
    if btn is None:
        return None
    kind = btn["kind"]
    if kind == "toggle":
        f = F.get(btn["field"])
        if f is None:
            return UNKNOWN, "--", None, False
        st = read_state(frame, f)
        act = f["back"] if f.get("back") and st == ON else f["action"]
        ok = (allowed is None or act in allowed) and st in (ON, OFF)
        sub = {ON: "ON", OFF: "OFF", DEPLOYING: "MOVING", RETRACTING: "MOVING", UNKNOWN: "--"}[st]
        if btn["field"] == "gear" and st in (ON, OFF):
            sub = "DOWN" if st == ON else "UP"
        if btn["field"] == "doors" and st in (ON, OFF):
            sub = "OPEN" if st == ON else "CLOSED"
        if btn["field"] == "door_lock" and st in (ON, OFF):
            sub = "LOCKED" if st == ON else "UNLOCKED"
        return st, sub, act, ok
    if kind in ("goto", "back"):
        return "trigger", "", None, True
    if kind == "pageinfo":
        return "trigger", "", None, False
    if kind == "trigger":
        act = btn["action"]
        ok = allowed is None or act in allowed
        return "trigger", ("HOLD" if btn.get("hold") else ""), act, ok
    if kind == "master_mode":
        m = enum_text(frame, "vehicle.state.master_mode.mode")
        act = "v_master_mode_set_nav" if m == "SCM" else "v_master_mode_set_scm"
        ok = m in ("SCM", "NAVIGATION") and (allowed is None or act in allowed)
        sub = {"SCM": "SCM", "NAVIGATION": "NAV", "STEALTH": "STEALTH"}.get(m, "--")
        return (ON if m == "NAVIGATION" else OFF if m == "SCM" else UNKNOWN), sub, act, ok
    if kind in DISPLAY:
        return "display", "", None, False
    if kind == "plugin":
        return "plugin", "", None, True
    if kind in ("open", "web"):
        return "trigger", "", None, True
    if kind == "multi":
        return ("trigger" if btn.get("ready") else UNKNOWN), "", None, bool(btn.get("ready"))
    if kind == "opmode":
        op = enum_text(frame, "actor.state.operator_mode")
        act = "v_operator_mode_cycle_forward"
        ok = op is not None and (allowed is None or act in allowed)
        sub = {None: "---", "UNSPECIFIED": "---", "INACTIVE": "---", "QUANTUM_NAVIGATION": "QT NAV"}.get(op, op)
        return "trigger", sub, act, ok
    if kind == "quantum":
        q = enum_text(frame, "vehicle.state.quantum_travel.state")
        act = "v_toggle_qdrive_engagement"
        ok = q is not None and q != "UNSPECIFIED" and (allowed is None or act in allowed)
        sub = {"OFF": "OFF", "IDLE": "READY", "ALIGNING": "ALIGN", "TRAVELING": "TRAVEL", "COOLDOWN": "COOLDOWN"}.get(q, "--")
        st = ON if q in ("ALIGNING", "TRAVELING") else (OFF if q in ("OFF", "IDLE", "COOLDOWN") else UNKNOWN)
        return st, sub, act, ok
    return None


# --- INFO page: what StarDeck shows on its gauges (display only) ----------------------------------
def _ratio(frame, path):
    v = _get(frame, path) if frame is not None else None
    return None if v is None else max(0.0, min(1.0, float(v)))


def _gauge(frame, path):
    g = _get(frame, path) if frame is not None else None
    if g is None or not g.max:
        return None
    return float(g.current), max(0.0, min(1.0, g.current / g.max))


def _dur(s):
    s = int(round(s))
    h, m, sec = s // 3600, s % 3600 // 60, s % 60
    return "%d:%02d:%02d" % (h, m, sec) if h else "%d:%02d" % (m, sec)


def _dist(m):
    if m < 1000:
        return "%d m" % m
    for div, unit in ((1e9, "Gm"), (1e6, "Mm"), (1e3, "km")):
        if m >= div:
            return "%.2f %s" % (m / div, unit) if unit != "km" else "%.1f km" % (m / div)
    return "%d m" % m


def _level(frac, warn=0.5, bad=0.25):
    if frac is None:
        return "none"
    return "bad" if frac <= bad else "warn" if frac <= warn else "ok"


def info_view(frame):
    """Every INFO tile as (title, big text, small text, bar 0..1 or None, level: ok/warn/bad/none/lit)."""
    t = {}
    h = _gauge(frame, "actor.vitals.health")
    t["health"] = ("HEALTH", "%.1f" % h[0] if h else "--", "", h[1] if h else None, _level(h[1] if h else None))
    o = _gauge(frame, "actor.vitals.oxygen")
    t["oxygen"] = ("OXYGEN", "%d%%" % round(o[1] * 100) if o else "--", "", o[1] if o else None, _level(o[1] if o else None))
    env = _get(frame, "actor.environment") if frame is not None else None
    if env is not None:
        t["breath"] = ("BREATH", "AIR OK" if env.breathable_atmosphere else "NO AIR", "", None,
                       "ok" if env.breathable_atmosphere else "warn")
        r = env.ambient_radiation_rate
        t["rad"] = ("RAD", "%.3f" % r, "SAFE" if r < 0.05 else "RADIATION", None, "ok" if r < 0.05 else "bad")
    else:
        t["breath"] = ("BREATH", "--", "", None, "none")
        t["rad"] = ("RAD", "--", "", None, "none")
    for k, lab in (("hit", "HIT"), ("prox", "PROX"), ("misl", "MISL")):
        n = enum_text(frame, "vehicle.state.annunciators." + k)
        lvl = {"NOMINAL": "ok", "OFF": "none", "MINOR_ON": "warn", "MINOR_FLASHING": "warnblink",
               "MAJOR_ON": "bad", "MAJOR_FLASHING": "badblink"}.get(n, "none")
        t[k] = (lab, "", "", None, lvl)
    fq = _ratio(frame, "vehicle.state.flight.instruments.quantum_fuel")
    t["qfuel"] = ("QT FUEL", "%d%%" % round(fq * 100) if fq is not None else "--", "", fq, _level(fq, 0.5, 0.2))
    f2 = _ratio(frame, "vehicle.state.flight.instruments.hydrogen_fuel")
    if engines_off(frame):            # the game sends 0 % with the engines off: say OFF, not a red empty tank
        t["h2"] = ("H2 FUEL", "OFF", "", None, "none")
    else:
        t["h2"] = ("H2 FUEL", "%d%%" % round(f2 * 100) if f2 is not None else "--", "", f2, _level(f2, 0.5, 0.2))
    b = _ratio(frame, "vehicle.state.flight.instruments.boost.reserves")
    t["boost"] = ("BOOST", "%d%%" % round(b * 100) if b is not None else "--", "", b, _level(b, 0.3, 0.1))
    sh = _ratio(frame, "vehicle.state.shields.level")
    t["shields"] = ("SHIELDS", "%d%%" % round(sh * 100) if sh is not None else "--", "", sh, _level(sh))
    hu = _ratio(frame, "vehicle.state.health")
    t["hull"] = ("HULL", "%d%%" % round(hu * 100) if hu is not None else "--", "", hu, _level(hu))
    q = enum_text(frame, "vehicle.state.quantum_travel.state")
    qt = _get(frame, "vehicle.state.quantum_travel") if frame is not None else None
    if qt is not None and qt.HasField("eta_seconds"):
        small = _dist(qt.remaining_distance_m) if qt.HasField("remaining_distance_m") else ""
        t["qt"] = ({"ALIGNING": "ALIGNING", "TRAVELING": "TRAVELING"}.get(q, "QUANTUM"), _dur(qt.eta_seconds), small, None, "lit")
    else:
        t["qt"] = ("QUANTUM", {"IDLE": "READY", "OFF": "OFF", "COOLDOWN": "COOLDOWN"}.get(q, "--"), "", None,
                   "ok" if q == "IDLE" else "none")
    st = _get(frame, "actor.state") if frame is not None else None
    if st is not None:
        crime = st.crime_stat
        t["pilot"] = (st.player_name or "--", "CLEAN" if crime == 0 else "CRIMESTAT %d" % crime, crime)
        names = [n.display_name for n in st.location.hierarchy if n.display_name] if st.HasField("location") else []
        jur = st.location.jurisdiction.display_name if st.HasField("location") and st.location.HasField("jurisdiction") else ""
        arm = st.HasField("location") and st.location.armistice_zone
        t["where"] = (" / ".join(names[:-1])[:28], (names[-1] if names else "--")[:20],
                      ("ARMISTICE" if arm else (jur.upper() if jur else "")))
        if st.HasField("tracked_contract") and st.tracked_contract.HasField("details"):
            d = st.tracked_contract.details
            obj = d.current_objective.text if d.HasField("current_objective") else ""
            t["mission"] = (d.giver_name.upper()[:24], d.title[:30], "%d/%d  %s" % (d.objectives_completed, d.objectives_total, obj[:26]))
        else:
            t["mission"] = ("MISSION", "NO CONTRACT", "")
    else:
        t["pilot"], t["where"], t["mission"] = ("--", "", 0), ("", "--", ""), ("MISSION", "--", "")
    return t


def strip_data(frame):
    """Everything the dial panels show (display only), as plain values; None where the game sends nothing."""
    d = {"online": frame is not None}
    st = _get(frame, "actor.state") if frame is not None else None
    d["name"] = st.player_name if st is not None and st.player_name else None
    d["crime"] = st.crime_stat if st is not None else None
    d["role"] = enum_text(frame, "actor.state.crew_role")
    d["loco"] = enum_text(frame, "actor.state.locomotion")
    d["seat"] = st.seat_name if st is not None and st.seat_name else None
    d["opmode"] = enum_text(frame, "actor.state.operator_mode")
    loc = _get(frame, "actor.state.location") if frame is not None else None
    d["places"] = [n.display_name for n in loc.hierarchy if n.display_name] if loc is not None else []
    d["jur"] = loc.jurisdiction.display_name if loc is not None and loc.HasField("jurisdiction") else None
    d["armistice"] = bool(loc.armistice_zone) if loc is not None else None
    qt = _get(frame, "vehicle.state.quantum_travel") if frame is not None else None
    d["qt"] = enum_text(frame, "vehicle.state.quantum_travel.state")
    d["qt_dest"] = qt.destination.display_name if qt is not None and qt.HasField("destination") else None
    d["qt_eta"] = qt.eta_seconds if qt is not None and qt.HasField("eta_seconds") else None
    d["qt_dist"] = qt.remaining_distance_m if qt is not None and qt.HasField("remaining_distance_m") else None
    d["qt_spool"] = qt.spool_ratio if qt is not None else None
    c = _get(frame, "actor.state.tracked_contract.details") if frame is not None else None
    if c is not None:
        d["msn"] = {"giver": c.giver_name, "title": c.title, "done": c.objectives_completed, "total": c.objectives_total,
                    "id": c.contract_id,
                    "obj": c.current_objective.text if c.HasField("current_objective") else "",
                    "ends": c.ends_at_unix_ms / 1000.0 if c.HasField("ends_at_unix_ms") else None}
    else:
        d["msn"] = None
    ins = _get(frame, "vehicle.state.flight.instruments") if frame is not None else None
    if ins is not None:
        g = ins.g_meter if ins.HasField("g_meter") else None
        d["ins"] = {"speed": ins.speed, "alt": ins.altitude if ins.HasField("altitude") else None, "radar": ins.radar_altitude,
                    "vsi": ins.vertical_speed_indicator, "atm": ins.atmospheric_density, "hdg": ins.heading,
                    "g": g.current if g is not None else None, "gpeak": g.max if g is not None else None}
    else:
        d["ins"] = None
    gm = _get(frame, "game") if frame is not None else None
    if gm is not None:
        dbg = gm.debug if gm.HasField("debug") else None
        d["game"] = {"state": enum_text(frame, "game.state"), "menu": gm.menu_open, "mode": gm.game_mode,
                     "fps": dbg.fps if dbg else None, "ft": dbg.frame_time_ms if dbg else None,
                     "main": dbg.main_thread_ms if dbg else None, "render": dbg.render_thread_ms if dbg else None,
                     "gpu": dbg.gpu_ms if dbg is not None and dbg.HasField("gpu_ms") else None,
                     "vram": (dbg.vram.used_mb, dbg.vram.budget_mb) if dbg is not None and dbg.HasField("vram") else None,
                     "ping": dbg.network.ping_ms if dbg is not None and dbg.HasField("network") else None,
                     "loss": dbg.network.packet_loss_percent if dbg is not None and dbg.HasField("network") else None,
                     "sfps": dbg.server.fps if dbg is not None and dbg.HasField("server") else None,
                     "shard": dbg.shard_name if dbg is not None and dbg.HasField("shard_name") else None}
    else:
        d["game"] = None
    v = _get(frame, "vehicle.state") if frame is not None else None
    d["ship"] = (v.name or v.class_name) if v is not None else None
    return d


# --- your own layout (layout.json from the editor) -----------------------------------------------
EDITABLE = ("PILOT", "SHIP", "MINE", "SALV", "SCAN", "FOOT", "SOCIAL1", "SOCIAL2", "SOCIAL3", "INFO", "MY")


def key_to_json(btn):
    if btn is None:
        return None
    out = {k: v for k, v in btn.items() if v not in (None, False)}
    return out


def _fields():
    from .fields import FIELDS
    return FIELDS


def _key_from_json(k, targets=None):
    """One key from layout.json, checked: anything unknown becomes an empty slot. targets: the pages a key may
    open (default: the pages there are, HandDeck's own and your own included)."""
    if not isinstance(k, dict):
        return None
    kind = k.get("kind")
    label = str(k.get("label", "")).upper()[:12]
    icon = k.get("icon") if isinstance(k.get("icon"), str) else None
    if kind == "trigger" and isinstance(k.get("action"), str) and k["action"]:
        b = trigger(label or k["action"][:12].upper(), k["action"], hold=bool(k.get("hold")))
        ms = k.get("hold_ms")
        if isinstance(ms, (int, float)) and 50 <= ms <= 5000:
            b["hold_ms"] = int(ms)
    elif kind == "toggle" and k.get("field") in F:
        b = toggle(label or k["field"].upper(), k["field"])
    elif kind in ("master_mode", "quantum"):
        b = special(label or ("NAV / SCM" if kind == "master_mode" else "QUANTUM"), kind)
    elif kind == "goto" and k.get("target") in (targets if targets is not None else set(PAGES) | set(HD_PAGES)) \
            and k.get("target") not in ("INFO",):
        b = goto(label or k["target"], k["target"])
    elif kind == "pageinfo":
        b = {"kind": "pageinfo", "label": label}
    elif kind == "gauge" and (k.get("field") in _fields() or k.get("field") == "qt"):
        b = gauge(k["field"], k.get("look") if k.get("look") in GAUGE_LOOKS else "number")
        b["label"] = label or b["label"]
    elif kind == "annunciator" and str(k.get("field")).startswith("ann_") and k.get("field") in _fields():
        b = lamp(k["field"])
        b["label"] = label or b["label"]
    elif kind == "panel" and k.get("panel") in PANELS:
        b = dial(k["panel"], k.get("start") if k.get("start") in PANELS[k["panel"]] + ("AUTO",) else None)
        b["label"] = label or b["label"]
    elif kind == "opmode":
        b = opmode()
    elif kind == "plugin":
        b = plugin_key(k)
        if b is None:
            return None
    elif kind in ("open", "web", "multi"):           # the Stream Deck app's Open and Website keys, a Multi Action
        from . import streamdeck
        b = streamdeck.clean_extra(k)
        if b is None:
            return None
        if kind == "multi":
            b = streamdeck._live_key(b, streamdeck.PLUGIN_LOOKUP, "layout", False)
    else:
        return None
    if icon:
        b["icon"] = icon
    return b


_PLUGIN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_CTX = re.compile(r"^[A-Za-z0-9_~.-]{4,80}$")


def plugin_key(k):
    """A key of a Stream Deck plugin (sdplugins.py), checked; None when something is wrong with it."""
    if not isinstance(k, dict):
        return None
    pl, act, ctx = k.get("plugin"), k.get("action"), k.get("ctx")
    if not all(isinstance(x, str) and _PLUGIN_ID.match(x) for x in (pl, act)) or not (isinstance(ctx, str) and _CTX.match(ctx)):
        return None
    b = {"kind": "plugin", "plugin": pl, "action": act, "ctx": ctx,
         "label": str(k.get("label") or act.rsplit(".", 1)[-1]).upper()[:12]}
    if isinstance(k.get("title"), str):
        b["title"] = k["title"][:80]
    if isinstance(k.get("settings"), dict):
        import json
        try:
            if len(json.dumps(k["settings"])) <= 64 * 1024:
                b["settings"] = k["settings"]          # only the first settings: HandDeck keeps them after that
        except (TypeError, ValueError):
            pass
    return b


def reset_layout():
    """HandDeck's own pages again (before a new layout.json from CUSTOMIZE HANDDECK is read)."""
    import copy
    _forget_own()
    if _BUILTIN_HD is not None:
        for name, keys in _BUILTIN_HD.items():
            HD_PAGES[name] = copy.deepcopy(keys)


def load_layout(path, log):
    """Replaces the pages named in layout.json (made with the HandDeck editor). Returns how many pages."""
    import copy
    import json
    global _BUILTIN_HD
    if _BUILTIN_HD is None:
        _BUILTIN_HD = {k: copy.deepcopy(v) for k, v in HD_PAGES.items()}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return 0
    except (OSError, ValueError) as e:
        log("layout.json could not be read (%r); using the built-in pages" % e)
        return 0
    pages = data.get("pages", {}) if isinstance(data, dict) else {}
    pages = pages if isinstance(pages, dict) else {}
    own = clean_own(data.get("own") if isinstance(data, dict) else None)
    _forget_own()
    for pid, name, _keys in own:                     # first the ids, so a key on any page may open one of them
        HD_PAGES[pid] = [None] * 16
        HD_LABELS[pid] = name
        HD_ORDER.insert(HD_ORDER.index(MEM_TAB) if MEM_TAB in HD_ORDER else len(HD_ORDER), pid)   # MEMORY stays last
    n = 0
    targets = set(HD_PAGES)
    for name, keys in pages.items():
        if name not in EDITABLE or not isinstance(keys, list):
            continue
        keys = (keys + [None] * 16)[:16]
        HD_PAGES[name] = [_key_from_json(k, targets) for k in keys]
        n += 1
    for pid, _name, keys in own:
        HD_PAGES[pid] = [_key_from_json(k, targets) for k in keys]
    log("layout.json: %d page(s) changed, %d page(s) of your own%s" % (
        n, len(own), (" (" + ", ".join(nm for _p, nm, _k in own) + ")") if own else ""))
    return n + len(own)


def clean_own(own):
    """The own pages of a layout.json, checked: [(id, name, 16 keys as written), ...] in tab order."""
    out, seen = [], set()
    for p in (own if isinstance(own, list) else []):
        if len(out) >= MAX_OWN:
            break
        if not isinstance(p, dict):
            continue
        pid, name = str(p.get("id") or ""), own_name(p.get("name"))
        if not OWN_ID.match(pid) or pid in seen or not name:
            continue
        seen.add(pid)
        keys = p.get("keys") if isinstance(p.get("keys"), list) else []
        out.append((pid, name, (keys + [None] * 16)[:16]))
    return out
