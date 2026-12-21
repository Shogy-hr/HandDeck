"""What the panel shows: pages of buttons, how each button reads its state from a telemetry frame,
and which game action a press sends.

Field paths, toggle actions and the on/off reading of each state follow CIG's StarDeck
(sc-field-catalog/fields.toml and keys/state_toggle.rs), so a button here behaves like the same key
on a Stream Deck.
"""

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
        on = all([p.powerplants, p.engines, p.weapons, p.coolers, p.life_support,
                  p.gravity_generators, p.sensors, p.shield_generators, p.shield_emitters])
        st = ON if on else OFF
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
    part = _EMOTES[n * 15:(n + 1) * 15]
    keys = [trigger(lab, act) for lab, act in part] + [None] * (15 - len(part))
    return keys + [goto("MORE", "SOCIAL%d" % ((n + 1) % 3 + 1))]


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
PAGE_ORDER = ["PILOT", "SHIP", "WORK", "FOOT", "SOCIAL"]
GROUPS = {"WORK": ("MINE", "SALV", "SCAN"), "SOCIAL": ("SOCIAL1", "SOCIAL2", "SOCIAL3")}
COLS, ROWS = 4, 4


def tab_of(page):
    for tab, pages in GROUPS.items():
        if page in pages:
            return tab
    return page


def context_page(frame):
    """The page that fits where the player is (display only: it never sends anything to the game)."""
    if frame is None or not frame.HasField("actor") or not frame.actor.HasField("state"):
        return None
    st = frame.actor.state
    loco = enum_text(frame, "actor.state.locomotion")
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
        f = F[btn["field"]]
        st = read_state(frame, f)
        act = f["action"]
        ok = (allowed is None or act in allowed) and st in (ON, OFF)
        sub = {ON: "ON", OFF: "OFF", DEPLOYING: "MOVING", RETRACTING: "MOVING", UNKNOWN: "--"}[st]
        if btn["field"] == "gear" and st in (ON, OFF):
            sub = "DOWN" if st == ON else "UP"
        if btn["field"] == "doors" and st in (ON, OFF):
            sub = "OPEN" if st == ON else "CLOSED"
        if btn["field"] == "door_lock" and st in (ON, OFF):
            sub = "LOCKED" if st == ON else "UNLOCKED"
        return st, sub, act, ok
    if kind == "goto":
        return "trigger", "", None, True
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
    if kind == "quantum":
        q = enum_text(frame, "vehicle.state.quantum_travel.state")
        act = "v_toggle_qdrive_engagement"
        ok = q is not None and q != "UNSPECIFIED" and (allowed is None or act in allowed)
        sub = {"OFF": "OFF", "IDLE": "READY", "ALIGNING": "ALIGN", "TRAVELING": "TRAVEL", "COOLDOWN": "COOLDOWN"}.get(q, "--")
        st = ON if q in ("ALIGNING", "TRAVELING") else (OFF if q in ("OFF", "IDLE", "COOLDOWN") else UNKNOWN)
        return st, sub, act, ok
    return None
