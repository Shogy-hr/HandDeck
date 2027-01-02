"""Stream Deck pages in HandDeck: any Stream Deck model (+, XL, MK.2, Mini, Neo, + XL, Galleon, Mobile).

A "deck" is HandDeck's own description of a Stream Deck profile:

    {"version": 1, "name": "StarDeck Plus", "deck": "plus", "cols": 4, "rows": 2, "dials": 4,
     "pages": [{"name": "Flight", "label": "PILOT", "role": "flight", "tab": true,
                "keys": [cols*rows keys or null], "dials": [dials or null]}]}

It comes from one of three places:
  * StarDeck's standard profile for that model (decks/<id>.json, built from CIG's StarDeck profiles)
  * the user's own Stream Deck: the Stream Deck app's profile folder on this PC, read live (sync)
  * a deck.json made with the HandDeck editor (also from an uploaded .streamDeckProfile), or a profile file
    imported from the tray icon (right-click > Import Stream Deck profile ...)

StarDeck's keys (CIG's Star Citizen plugin) are mirrored: they talk to the game through its telemetry, like
HandDeck. A key of another plugin works when HandDeck has that plugin too (CUSTOMIZE HANDDECK > PLUGINS, sdplugins.py:
it gets the key's own settings); without the plugin it shows its title and picture, greyed out, and does nothing. It
keeps its action and settings, so it works as soon as you add that plugin (live() makes it a plugin key).
The Stream Deck app's own Open (a program, a file, a folder) and Website keys work too, and a Multi Action (or Multi
Action Switch) whose steps are plugin actions and waits: HandDeck runs them one after another. A Multi Action with a
key press (Hotkey, Text) or a game action stays grey: HandDeck never presses keys, and never sends game actions as a
macro (CIG's rules).
"""
import glob
import hashlib
import json
import os
import re

PLUGIN = "com.cloudimperiumgames.stardeck."
OPEN_CHILD = "com.elgato.streamdeck.profile.openchild"
BACK_TO_PARENT = "com.elgato.streamdeck.profile.backtoparent"
SYS_OPEN = "com.elgato.streamdeck.system.open"            # Open: a program, a file, a folder or a shortcut
SYS_WEB = "com.elgato.streamdeck.system.website"          # Website: in the browser, or a request in the background
MULTI = "com.elgato.streamdeck.multiactions.routine"       # Multi Action: its steps one after another
MULTI_SWITCH = "com.elgato.streamdeck.multiactions.routine2"   # Multi Action Switch: one list, then the other
MULTI_DELAY = "com.elgato.streamdeck.multiactions.delay"   # a wait between two steps
KEY_PRESSES = {"com.elgato.streamdeck.system.hotkey", "com.elgato.streamdeck.system.hotkeyswitch",
               "com.elgato.streamdeck.system.text", "com.elgato.streamdeck.system.multimedia"}
MAX_STEPS = 20
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
_CTX = re.compile(r"^[A-Za-z0-9_~.-]{4,80}$")

# Stream Deck models: Device.Model in a profile -> (id, columns, rows, dials, name)
MODELS = {
    "20GBD9901": ("plus", 4, 2, 4, "Stream Deck +"),
    "20GBX9901": ("plus-xl", 9, 4, 6, "Stream Deck + XL"),
    "20GAT9901": ("xl", 8, 4, 0, "Stream Deck XL"), "20GAT9902": ("xl", 8, 4, 0, "Stream Deck XL"),
    "20GBA9901": ("mk2", 5, 3, 0, "Stream Deck MK.2"), "20GAA9901": ("mk2", 5, 3, 0, "Stream Deck"),
    "20GAA9902": ("mk2", 5, 3, 0, "Stream Deck"), "20GBA9902": ("mk2", 5, 3, 0, "Stream Deck MK.2"),
    "20GAI9901": ("mini", 3, 2, 0, "Stream Deck Mini"), "20GAI9902": ("mini", 3, 2, 0, "Stream Deck Mini"),
    "20GBJ9901": ("neo", 4, 2, 0, "Stream Deck Neo"),
    "GRETSCH": ("galleon", 3, 4, 4, "Galleon 100 SD"),
    "VSD/WiFi": ("mobile", 5, 3, 0, "Stream Deck Mobile"),
    "UI Stream Deck": ("virtual", 3, 4, 0, "Virtual Stream Deck"),
}
DANGER = {"v_eject", "v_emergency_exit", "v_self_destruct", "v_jettison_volatile_cargo"}
ROLES = {"flight": "flight", "pilot": "flight", "ship": "ship", "on foot": "foot", "foot": "foot", "self": "foot",
         "mining": "mining", "salvage": "salvage", "scanning": "scanning"}
PANEL_OF = {"encoder-pilot": "pilot", "encoder-navigation": "nav", "encoder-mission": "mission",
            "encoder-instruments": "flight", "encoder-game": "game", "encoder-ship": "ship",
            "pilot": "pilot", "navigation": "nav", "mission": "mission", "flight-instrument": "flight",
            "game": "game", "ship-status": "ship"}
START_KEY = {"pilot": "pld_start", "nav": "navd_start", "mission": "msd_start", "flight": "fd_start", "game": "gmd_start",
             "ship": "ssd_start"}


def _fields():
    from .fields import FIELDS
    return FIELDS


def _labels():
    from .labels import LABELS
    return LABELS


PLUGIN_LOOKUP = None     # set by HandDeck: action UUID -> the uuid of a plugin HandDeck has for it (sdplugins), or None
LOCKED = None            # set by HandDeck: action UUID -> the name of a locked plugin it belongs to (the Marketplace's)
PICTURES = None          # set by HandDeck: (picture bytes, file name, key title, tags) -> a "pack:" picture, or None
PICTURE_KINDS = ("trigger", "toggle", "goto", "master_mode", "quantum", "plugin", "foreign", "open", "web",
                 "multi")                                   # keys that show the picture you gave them on the Stream Deck


def split_command(cmd):
    """An Open key's command as the Stream Deck app keeps it -> (what to open, its arguments):
    '"C:\\...\\Update.exe" --processStart Discord.exe' -> ('C:\\...\\Update.exe', '--processStart Discord.exe')."""
    cmd = str(cmd or "").strip()
    if cmd.startswith('"'):
        end = cmd.find('"', 1)
        if end > 0:
            return cmd[1:end].strip(), cmd[end + 1:].strip()
        return cmd.strip('"').strip(), ""
    return cmd, ""


def open_name(cmd):
    """A short name for an Open key: 'DISCORD' for Discord's Update.exe --processStart Discord.exe, else the file's or
    folder's own name ('STARCITIZEN' for StarCitizen.url)."""
    target, args = split_command(cmd)
    m = re.search(r"--processStart\s+\"?([^\s\"]+)", args)
    base = m.group(1) if m else os.path.basename(target.replace("\\", "/").rstrip("/")) or target
    return os.path.splitext(base)[0] or base


def web_name(url):
    """A short name for a Website key: its site ('ELGATO.COM'), or what it opens ('MICROSOFT-EDGE')."""
    u = str(url or "").strip()
    m = re.match(r"^[a-z][a-z0-9+.-]*://(?:www\.)?([^/:?#]+)", u, re.I)
    return m.group(1) if m else u.split(":", 1)[0]


def map_key(action, settings, title=None, pages=None, folders=None):
    """One Stream Deck key or dial -> a HandDeck key (dict) or None.
    action: the action's UUID (StarDeck's, Elgato's folder actions, or another plugin's); settings: its settings.
    Another plugin's key works when HandDeck has that plugin (CUSTOMIZE HANDDECK > PLUGINS); else it shows greyed out."""
    s = settings or {}
    F = _fields()
    if not action.startswith(PLUGIN) and action not in (OPEN_CHILD, BACK_TO_PARENT) and PLUGIN_LOOKUP:
        pl = PLUGIN_LOOKUP(action)
        if pl:
            k = {"kind": "plugin", "plugin": pl, "action": action, "ctx": "sd-pending",
                 "label": (title or action.rsplit(".", 1)[-1])[:12].upper(), "settings": s if isinstance(s, dict) else {}}
            if title:
                k["title"] = title[:80]
            return k
    if action == OPEN_CHILD:
        target = (folders or {}).get(str(s.get("ProfileUUID", "")).lower())
        return {"kind": "goto", "target": target, "label": (title or target or "FOLDER")[:12].upper()} if target else None
    if action == BACK_TO_PARENT:
        return {"kind": "back", "label": "< BACK"}
    if action == SYS_OPEN:
        cmd = str(s.get("path") or "").strip()
        return {"kind": "open", "path": cmd[:1000], "label": (title or open_name(cmd) or "OPEN")[:12].upper()} if cmd else None
    if action == SYS_WEB:
        url = str(s.get("path") or "").strip()
        if not url:
            return None
        k = {"kind": "web", "url": url[:2000], "label": (title or web_name(url) or "WEBSITE")[:12].upper()}
        if s.get("openInBrowser") is False:
            k["bg"] = True                       # "access in background": a request, no browser
        return k
    if not action.startswith(PLUGIN):
        return _foreign(action, s, title)
    a = action[len(PLUGIN):]
    if a == "trigger":
        act = s.get("action_name")
        if not act:
            return None
        k = {"kind": "trigger", "action": act, "label": (_labels().get(act) or act[:12]).upper()}
        if s.get("press_hold") == "held":
            k["hold_ms"] = 1500
        if act in DANGER:
            k["hold"] = True
        return k
    if a == "state-toggle":
        f = s.get("field_id")
        if f not in F or "action" not in F[f]:
            return None
        return {"kind": "toggle", "field": f, "label": F[f]["label"]}
    if a == "gauge" or a == "boost":
        f = "boost_reserves" if a == "boost" else s.get("field_id")
        if f not in F:
            return None
        vis = s.get("visual", "progress" if a == "boost" else "none")
        look = {"ring": "ring", "rings": "ring", "led_arc": "arc", "pointer": "arc", "vu": "bar", "bars": "bar",
                "tape": "bar"}.get(vis)
        if vis == "progress":
            look = "fill" if s.get("progress_layout", "fill") == "fill" else "bar"
        k = {"kind": "gauge", "field": f, "label": F[f]["label"], "look": look or "number"}
        if s.get("range_min") not in (None, "") and s.get("range_max") not in (None, ""):
            try:
                k["range"] = [float(s["range_min"]), float(s["range_max"])]
            except ValueError:
                pass
        if s.get("accent_color"):
            k["color"] = str(s["accent_color"])[:9]
        return k
    if a == "annunciator":
        f = s.get("field_id")
        return {"kind": "annunciator", "field": f, "label": F[f]["label"]} if f in F else None
    if a == "quantum-drive":
        return {"kind": "quantum", "label": "QUANTUM"}
    if a in ("master-mode", "encoder-master-mode"):
        return {"kind": "master_mode", "label": "NAV / SCM"}
    if a == "operator-mode":
        return {"kind": "opmode", "label": "OPER"}
    if a == "status":
        return {"kind": "status", "label": "LINK"}
    if a == "page-nav":
        n = s.get("nav_page")
        try:
            target = (pages or [])[int(n) - 1]
        except (TypeError, ValueError, IndexError):
            return None
        return {"kind": "goto", "target": target, "label": str(s.get("nav_label") or target)[:12].upper()}
    if a in PANEL_OF:
        p = PANEL_OF[a]
        k = {"kind": "panel", "panel": p, "label": {"pilot": "PILOT", "nav": "NAVIGATION", "mission": "MISSION",
                                                     "flight": "FLIGHT", "game": "GAME", "ship": "SHIP"}[p]}
        st = s.get(START_KEY[p]) or s.get("fi_metric")
        if st:
            k["start"] = str(st).split(":")[0].upper()
        if p == "flight" and s.get("fd_view_space"):
            k["start"] = "AUTO"
        return k
    return {"kind": "foreign", "label": (title or a)[:12].upper()}


def _foreign(action, settings, title):
    """A key of a plugin HandDeck hasn't (or a Stream Deck action it doesn't do): grey, but it keeps what it is."""
    if not (title or action):
        return None
    k = {"kind": "foreign", "label": (title or action.rsplit(".", 1)[-1])[:12].upper()}
    if _ID.match(action or ""):
        k["action"] = action
        if isinstance(settings, dict) and settings and _small(settings):
            k["settings"] = settings
    if title:
        k["title"] = str(title)[:80]
    return k


def _small(d, most=64 * 1024):
    try:
        return len(json.dumps(d)) <= most
    except (TypeError, ValueError):
        return False


def multi_key(a, title):
    """A Multi Action (or Multi Action Switch) -> a "multi" key: its steps are plugin actions and waits, which HandDeck
    runs one after another. One key press (Hotkey, Text) or game action in it, and it stays grey: HandDeck never
    presses keys, and never sends game actions as a macro (CIG's rules)."""
    switch = a.get("UUID") == MULTI_SWITCH
    label = (title or ("MULTI SWITCH" if switch else "MULTI ACTION"))[:12].upper()
    lists, why = [], None
    for lst in (a.get("Actions") or [])[:2 if switch else 1]:
        steps = []
        for st in ((lst.get("Actions") or []) if isinstance(lst, dict) else [])[:MAX_STEPS]:
            u = str(st.get("UUID") or "") if isinstance(st, dict) else ""
            s = st.get("Settings") if isinstance(st.get("Settings"), dict) else {}
            if u == MULTI_DELAY:
                try:
                    steps.append({"delay": max(0, min(int(s.get("delay") or 0), 60000))})
                except (TypeError, ValueError):
                    pass
            elif u.startswith(PLUGIN):
                why = why or "GAME STEPS"
            elif u in KEY_PRESSES:
                why = why or "KEY PRESSES"
            elif u.startswith("com.elgato.streamdeck."):
                why = why or "STREAM DECK STEPS"
            elif _ID.match(u):
                step = {"action": u, "settings": s if _small(s, 16 * 1024) else {}}
                if st.get("State") in (0, 1):
                    step["state"] = st["State"]
                steps.append(step)
        lists.append(steps)
    if why or not any(any("action" in x for x in lst) for lst in lists):
        return {"kind": "foreign", "label": label, "why": why or "NO STEPS"}
    k = {"kind": "multi", "label": label, "lists": lists}
    if switch and len(lists) == 2:
        k["switch"] = True
        if a.get("State") == 1:
            k["state"] = 1                       # the list the Stream Deck app was at
    if title:
        k["title"] = str(title)[:80]
    return k


def live(deck, lookup=None):
    """The deck as it works with the plugins HandDeck has now: a grey key of a plugin you have added since becomes
    that plugin's key (with its settings); a Multi Action's steps learn their plugins (ready when all are there)."""
    lookup = lookup or PLUGIN_LOOKUP
    if not isinstance(deck, dict):
        return deck
    out = dict(deck, pages=[])
    for p in deck.get("pages") or []:
        q = dict(p)
        for part in ("keys", "dials"):
            q[part] = [_live_key(k, lookup, "%s|%s|%s|%d" % (deck.get("name"), p.get("name"), part, i), part == "dials")
                       for i, k in enumerate(p.get(part) or [])]
        out["pages"].append(q)
    return out


def _live_key(k, lookup, seed, dial):
    if not isinstance(k, dict):
        return k
    if k.get("kind") == "foreign" and k.get("action") and not dial:
        pl = lookup(k["action"]) if lookup else None
        by = LOCKED(k["action"]) if LOCKED and not pl and not k.get("why") else None
        if by:                                   # a plugin the Marketplace locked: only the Stream Deck app runs it
            return dict(k, why="LOCKED", by=by)
        if pl:
            b = {"kind": "plugin", "plugin": pl, "action": k["action"],
                 "ctx": k.get("ctx") or "sd" + hashlib.sha1((seed + k["action"]).encode("utf-8")).hexdigest()[:16],
                 "label": k.get("label") or k["action"].rsplit(".", 1)[-1][:12].upper()}
            for f in ("title", "settings", "icon"):
                if k.get(f) is not None:
                    b[f] = k[f]
            return b
    if k.get("kind") == "multi":
        b = dict(k, lists=[[dict(st, plugin=(lookup(st["action"]) if lookup else None)) if "action" in st else dict(st)
                            for st in lst] for lst in k.get("lists") or []])
        needs = sorted({st["action"] for lst in b["lists"] for st in lst if "action" in st and not st.get("plugin")})
        b["ready"] = not needs
        if needs:
            b["needs"] = needs
            locked = sorted({LOCKED(a) for a in needs if LOCKED and LOCKED(a)})
            if locked:
                b["locked"] = locked             # it can't run here: those plugins only run in the Stream Deck app
        if not b.get("ctx"):
            b["ctx"] = "sd" + hashlib.sha1((seed + "multi").encode("utf-8")).hexdigest()[:16]
        return b
    return k


def step_ctx(ctx, li, si):
    """The plugin host's context for step si of list li of a Multi Action key."""
    return "%s-m%d%d" % (ctx, li, si)


def _role(name):
    return ROLES.get(name.strip().lower())


def _at(at):
    c, r = at.split(",")
    return int(c), int(r)


# --- StarDeck's standard profiles (profiles/<id>.toml, CIG) -----------------------------------------
def from_stardeck_toml(prof, dev):
    cols, rows, ndial = dev["columns"], dev["rows"], dev.get("encoders", 0)
    folders = {f["name"]: f for f in prof.get("folder", [])}

    def conv(entry):
        kind, s = entry.get("kind"), dict(entry.get("settings", {}))
        if kind == "trigger":
            s["action_name"] = entry["game_action"]
            return map_key(PLUGIN + "trigger", s)
        if kind in ("state-toggle", "gauge", "annunciator"):
            s["field_id"] = entry["field"]
            return map_key(PLUGIN + kind, s)
        if kind == "status":
            return map_key(PLUGIN + "status", s)
        if kind == "page":
            target = entry["target"]
            label = entry.get("label") or next((p.get("label") for p in prof["page"] if p["name"] == target), target)
            return {"kind": "goto", "target": target, "label": label.upper()[:12]}
        if kind == "folder":
            f = folders.get(entry["target"], {})
            return {"kind": "goto", "target": entry["target"], "label": (f.get("label") or entry["target"]).upper()[:12]}
        if entry.get("action"):
            return map_key(PLUGIN + entry["action"], s)
        return None

    def page(p, tab, parent=None):
        keys, dials = [None] * (cols * rows), [None] * ndial
        for e in p.get("key", []):
            c, r = _at(e["at"])
            if c < cols and r < rows:
                keys[r * cols + c] = conv(e)
        if parent:
            keys[0] = {"kind": "back", "label": "< BACK", "target": parent}
        for e in p.get("dial", []):
            i = int(e["at"])
            if i < ndial:
                d = dict(e.get("settings", {}))
                dials[i] = map_key(PLUGIN + e["dial"], d) if e.get("dial") else map_key(PLUGIN + "encoder-instruments", d)
        return {"name": p["name"], "label": (p.get("label") or p["name"]).upper()[:8], "role": _role(p["name"]),
                "tab": tab, "keys": keys, "dials": dials}

    pages = [page(p, True) for p in prof.get("page", [])]
    pages += [page(f, False, f.get("parent")) for f in prof.get("folder", [])]
    return {"version": 1, "name": prof.get("name", dev["label"]), "deck": dev["id"], "cols": cols, "rows": rows,
            "dials": ndial, "pages": pages, "source": "StarDeck standard (%s)" % dev["label"]}


# --- the user's own Stream Deck (the Stream Deck app's profiles on this PC) ---------------------------
def profile_roots():
    app = os.environ.get("APPDATA", "")
    return [os.path.join(app, "Elgato", "StreamDeck", d) for d in ("ProfilesV3", "ProfilesV2") if app]


def _read(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def list_profiles(roots=None):
    """[(name, folder, model, stardeck_key_count, modified)] for every Stream Deck profile with StarDeck keys."""
    out = []
    for root in roots or profile_roots():
        for d in glob.glob(os.path.join(root, "*.sdProfile")):
            m = _read(os.path.join(d, "manifest.json"))
            if not m:
                continue
            n, newest = 0, 0.0
            for pm in glob.glob(os.path.join(d, "Profiles", "*", "manifest.json")):
                try:
                    newest = max(newest, os.path.getmtime(pm))
                    with open(pm, encoding="utf-8-sig") as f:
                        n += f.read().count('"' + PLUGIN)
                except OSError:
                    pass
            if n:
                out.append((m.get("Name", os.path.basename(d)), d, (m.get("Device") or {}).get("Model", ""), n, newest))
    return out


def pick_profile(profiles, wanted=""):
    """The named profile, else the one with the most StarDeck keys (newest first on a tie)."""
    if wanted:
        for p in profiles:
            if p[0].lower() == wanted.lower():
                return p
    return max(profiles, key=lambda p: (p[3], p[4]), default=None)


def stamp(folder):
    """Changes whenever the profile changes (so HandDeck can follow it live)."""
    t = 0.0
    for pm in glob.glob(os.path.join(folder, "manifest.json")) + glob.glob(os.path.join(folder, "Profiles", "*", "manifest.json")):
        try:
            t = max(t, os.path.getmtime(pm))
        except OSError:
            pass
    return t


def _safe_rel(rel):
    parts = [p for p in str(rel or "").replace("\\", "/").split("/") if p not in ("", ".")]
    return parts if parts and ".." not in parts and ":" not in parts[0] else None


def from_profile_dir(folder):
    """A Stream Deck app profile folder (*.sdProfile) -> deck, or None."""
    m = _read(os.path.join(folder, "manifest.json"))
    if not m:
        return None

    def read_file(pid, rel):                   # a key's picture: next to its page's manifest.json
        parts = _safe_rel(rel)
        if not parts:
            return None
        p = os.path.join(os.path.dirname(_page_path(folder, pid)), *parts)
        try:
            if os.path.getsize(p) > 4 * 1024 * 1024:
                return None
            with open(p, "rb") as f:
                return f.read()
        except OSError:
            return None
    return from_manifests(m, lambda pid: _read(_page_path(folder, pid)), os.path.basename(folder), read_file)


def from_profile_file(path):
    """A file you choose: a profile exported from the Stream Deck app (*.streamDeckProfile, a zip of the profile's
    *.sdProfile folder, read straight from the zip) or a HandDeck deck.json -> a checked deck, or None."""
    if path.lower().endswith(".json"):
        d = _read(path)
        return clean(d) if isinstance(d, dict) else None
    import zipfile
    with zipfile.ZipFile(path) as z:
        names = {n.replace("\\", "/"): n for n in z.namelist() if not n.endswith("/")}
        lower = {k.lower(): v for k, v in names.items()}

        def rd(name):
            try:
                info = z.getinfo(name)
                if info.file_size > 4 * 1024 * 1024:       # a page manifest is a few kB
                    return None
                return json.loads(z.read(name).decode("utf-8-sig"))
            except (KeyError, ValueError, OSError, zipfile.BadZipFile):
                return None
        # the profile's own manifest.json (it lists the pages): the one nearest the top
        top = topm = None
        for k in sorted((k for k in lower if k.endswith("manifest.json")), key=len)[:50]:
            m = rd(lower[k])
            if isinstance(m, dict) and ("Pages" in m or "Device" in m) and "Controllers" not in m:
                top, topm = k, m
                break
        if top is None:
            return None
        base = top[:-len("manifest.json")]
        pref = base + "profiles/"

        def page_key(pid):
            exact = pref + pid.lower() + "/manifest.json"
            if exact in lower:
                return exact
            for k in lower:                    # ProfilesV2 spells the page folder differently
                if k.startswith(pref) and k.endswith("/manifest.json") and k[len(pref):].startswith(pid.lower()[:8]):
                    return k
            return None

        def read_page(pid):
            k = page_key(pid)
            return rd(lower[k]) if k else None

        def read_file(pid, rel):               # a key's picture: next to its page's manifest.json in the zip
            k, parts = page_key(pid), _safe_rel(rel)
            if not k or not parts:
                return None
            n = lower.get((k[:-len("manifest.json")] + "/".join(parts)).lower())
            try:
                if n is None or z.getinfo(n).file_size > 4 * 1024 * 1024:
                    return None
                return z.read(n)
            except (KeyError, OSError, zipfile.BadZipFile):
                return None
        d = from_manifests(topm, read_page, os.path.splitext(os.path.basename(path))[0], read_file)
    return clean(d) if d else None


def key_counts(deck):
    """(keys that work in HandDeck, keys of other plugins or Stream Deck's own hotkeys, which show greyed out)."""
    works = foreign = 0
    for p in (deck or {}).get("pages") or []:
        for k in (p.get("keys") or []) + (p.get("dials") or []):
            if not k:
                continue
            if k.get("kind") == "foreign":
                foreign += 1
            elif k.get("kind") not in ("goto", "back", "pageinfo"):
                works += 1
    return works, foreign


def _page_path(folder, pid):
    p = os.path.join(folder, "Profiles", pid.upper(), "manifest.json")
    if os.path.exists(p):
        return p
    # ProfilesV2 spells the page folder differently: find the page whose folder name matches any spelling
    for cand in glob.glob(os.path.join(folder, "Profiles", "*", "manifest.json")):
        if os.path.basename(os.path.dirname(cand)).lower().startswith(pid.lower()[:8]):
            return cand
    return p


def from_manifests(top, read_page, fallback_name="", read_file=None):
    """Converts a profile: top = the profile's manifest.json, read_page(page_uuid) -> that page's manifest,
    read_file(page_uuid, path) -> the bytes of a file next to it (a key's own picture; HandDeck keeps it, PICTURES)."""
    model = (top.get("Device") or {}).get("Model", "")
    did, cols, rows, ndial, label = MODELS.get(model, ("custom", 0, 0, 0, model or "Stream Deck"))
    listed = [p.lower() for p in (top.get("Pages") or {}).get("Pages", [])]
    pages_raw = []
    for pid in listed:
        pm = read_page(pid)
        if pm is not None:
            pages_raw.append((pid, pm))
    # folders: unlisted pages that an "open folder" key points at
    folder_ids = []
    for _pid, pm in pages_raw:
        for c in pm.get("Controllers") or []:
            for a in (c.get("Actions") or {}).values():
                if a.get("UUID") == OPEN_CHILD:
                    fid = str((a.get("Settings") or {}).get("ProfileUUID", "")).lower()
                    if fid and fid not in listed and fid not in folder_ids:
                        folder_ids.append(fid)
    folders_raw = [(fid, read_page(fid)) for fid in folder_ids]
    folders_raw = [(fid, pm) for fid, pm in folders_raw if pm is not None]
    if not cols:     # unknown model: size the grid from the keys it uses
        for _pid, pm in pages_raw + folders_raw:
            for c in pm.get("Controllers") or []:
                for at in (c.get("Actions") or {}):
                    x, y = _at(at)
                    if c.get("Type") == "Encoder":
                        ndial = max(ndial, x + 1)
                    else:
                        cols, rows = max(cols, x + 1), max(rows, y + 1)
        cols, rows = max(cols, 1), max(rows, 1)
    names, seen = [], set()
    for i, (pid, pm) in enumerate(pages_raw):
        n = (pm.get("Name") or "PAGE %d" % (i + 1)).strip()
        while n in seen:
            n += "+"
        seen.add(n)
        names.append(n)
    fnames = {}
    for i, (fid, pm) in enumerate(folders_raw):
        n = (pm.get("Name") or "FOLDER %d" % (i + 1)).strip()
        while n in seen:
            n += "+"
        seen.add(n)
        fnames[fid] = n

    pictures = {}

    def picture(pid, st, title, page_name):
        """The picture you put on a Stream Deck key, kept by HandDeck (PICTURES): a "pack:" picture or None."""
        img = st.get("Image") if isinstance(st, dict) else None
        if not (img and isinstance(img, str) and read_file and PICTURES):
            return None
        if (pid, img) not in pictures:
            raw = read_file(pid, img)
            try:
                pictures[(pid, img)] = PICTURES(raw, img, title, [top.get("Name") or fallback_name, page_name]) if raw else None
            except Exception:
                pictures[(pid, img)] = None
        return pictures[(pid, img)]

    def page(name, pm, tab, pid=None):
        keys, dials = [None] * (cols * rows), [None] * ndial
        for c in pm.get("Controllers") or []:
            for at, a in (c.get("Actions") or {}).items():
                x, y = _at(at)
                states = a.get("States") or [{}]
                st = states[min(a.get("State", 0) or 0, len(states) - 1)] or {}
                title = st.get("Title") or a.get("Name")
                own = st.get("Title") if isinstance(st.get("Title"), str) and st.get("Title").strip() else None
                if a.get("UUID") in (MULTI, MULTI_SWITCH) and c.get("Type") != "Encoder":
                    k = multi_key(a, own)                # its name is "Multi Action": your title, or none
                elif a.get("UUID") in (SYS_OPEN, SYS_WEB):
                    k = map_key(a["UUID"], a.get("Settings"), own)    # "Open": your title, else what it opens
                else:
                    k = map_key(a.get("UUID", ""), a.get("Settings"), title, names, fnames)
                if k and k.get("kind") in PICTURE_KINDS and c.get("Type") != "Encoder" and not k.get("icon"):
                    if k.get("switch"):                 # a Multi Action Switch shows the picture of the list it runs next
                        pics = [picture(pid, x or {}, title, name) for x in (states + [{}, {}])[:2]]
                        if any(pics):
                            k["icons"] = pics
                            k["icon"] = pics[min(int(a.get("State") or 0), 1)] or next(x for x in pics if x)
                    else:
                        pic = picture(pid, st, title, name)
                        if pic:
                            k["icon"] = pic
                if k and k.get("kind") == "plugin" and c.get("Type") == "Encoder":
                    k = dict(_foreign(k["action"], a.get("Settings"), title), why="DIAL")   # plugins' dials: not yet
                if k and k.get("kind") in ("plugin", "foreign", "multi") and c.get("Type") != "Encoder":
                    seed = "%s|%s|%s|%s" % (top.get("Name") or fallback_name, name, at, k.get("action") or a.get("UUID", ""))
                    k["ctx"] = "sd" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:16]   # the same key keeps its settings
                if c.get("Type") == "Encoder":
                    if x < ndial:
                        dials[x] = k
                elif x < cols and y < rows:
                    keys[y * cols + x] = k
        return {"name": name, "label": _short(name), "role": _role(name), "tab": tab, "keys": keys, "dials": dials}

    pages = [page(n, pm, True, pid) for n, (pid, pm) in zip(names, pages_raw)]
    pages += [page(fnames[fid], pm, False, fid) for fid, pm in folders_raw]
    if not pages:
        return None
    return {"version": 1, "name": top.get("Name") or fallback_name, "deck": did, "cols": cols, "rows": rows,
            "dials": ndial, "pages": pages, "source": "Stream Deck profile: %s" % (top.get("Name") or fallback_name)}


SHORT = {"flight": "PILOT", "on foot": "SELF", "mining": "MINE", "salvage": "SALV", "scanning": "SCAN",
         "ship weapons": "WEP", "ship ifcs": "IFCS"}


def _short(name):
    return SHORT.get(name.lower(), name.upper()[:8])


# --- checking a deck (from a file or the editor) ------------------------------------------------------
KINDS = ("trigger", "toggle", "gauge", "annunciator", "panel", "quantum", "master_mode", "opmode", "status", "goto",
         "back", "pageinfo", "foreign", "plugin", "open", "web", "multi")


def clean(deck):
    """A deck from outside (deck.json, a shared link) checked: wrong parts become empty, never an error."""
    if not isinstance(deck, dict):
        return None
    try:
        cols, rows, nd = int(deck.get("cols", 0)), int(deck.get("rows", 0)), int(deck.get("dials", 0))
    except (TypeError, ValueError):
        return None
    if not (1 <= cols <= 10 and 1 <= rows <= 6 and 0 <= nd <= 8):
        return None
    F = _fields()
    pages, names = [], set()
    for p in deck.get("pages") or []:
        if not isinstance(p, dict) or not isinstance(p.get("name"), str) or p["name"] in names:
            continue
        names.add(p["name"])
    for p in deck.get("pages") or []:
        if not isinstance(p, dict) or not isinstance(p.get("name"), str) or any(q["name"] == p["name"] for q in pages):
            continue
        keys = (list(p.get("keys") or []) + [None] * (cols * rows))[:cols * rows]
        dials = (list(p.get("dials") or []) + [None] * nd)[:nd]
        pages.append({"name": p["name"][:40], "label": str(p.get("label") or p["name"]).upper()[:8],
                      "role": p.get("role") if p.get("role") in set(ROLES.values()) else None, "tab": bool(p.get("tab", True)),
                      "keys": [_clean_key(k, names, F) for k in keys], "dials": [_clean_key(k, names, F) for k in dials]})
        if len(pages) >= 40:
            break
    if not pages:
        return None
    return {"version": 1, "name": str(deck.get("name") or "My deck")[:60], "deck": str(deck.get("deck") or "custom")[:20],
            "cols": cols, "rows": rows, "dials": nd, "pages": pages, "source": str(deck.get("source") or "deck.json")[:80]}


def _clean_key(k, names, F):
    if not isinstance(k, dict) or k.get("kind") not in KINDS:
        return None
    kind = k["kind"]
    label = str(k.get("label", "")).upper()[:12]
    o = {"kind": kind, "label": label}
    if kind == "plugin":
        from . import model
        o = model.plugin_key(k)
        if o is None:
            return None
    elif kind in ("foreign", "open", "web", "multi"):
        o = clean_extra(k, o)
        if o is None:
            return None
    elif kind == "trigger":
        a = k.get("action")
        if not isinstance(a, str) or not a.replace("_", "").isalnum() or len(a) > 80:
            return None
        o["action"] = a
        if k.get("hold"):
            o["hold"] = True
        if isinstance(k.get("hold_ms"), (int, float)) and 50 <= k["hold_ms"] <= 5000:
            o["hold_ms"] = int(k["hold_ms"])
    elif kind in ("toggle", "gauge", "annunciator"):
        f = k.get("field")
        if f not in F or (kind == "toggle" and "action" not in F[f]):
            from . import model
            if not (kind == "toggle" and f in model.F) and not (kind == "gauge" and f == "qt"):
                return None
        o["field"] = f
        if kind == "gauge":
            o["look"] = k.get("look") if k.get("look") in ("number", "fill", "ring", "arc", "bar") else "number"
            r = k.get("range")
            if isinstance(r, list) and len(r) == 2 and all(isinstance(x, (int, float)) for x in r):
                o["range"] = [float(r[0]), float(r[1])]
            if isinstance(k.get("color"), str) and k["color"].startswith("#") and len(k["color"]) in (4, 7, 9):
                o["color"] = k["color"]
    elif kind == "panel":
        from .model import PANELS
        if k.get("panel") not in PANELS:
            return None
        o["panel"] = k["panel"]
        if isinstance(k.get("start"), str):
            o["start"] = k["start"].upper()[:8]
    elif kind in ("goto", "back"):
        t = k.get("target")
        if kind == "goto" and t not in names:
            return None
        if isinstance(t, str) and t in names:
            o["target"] = t
    if isinstance(k.get("icon"), str) and len(k["icon"]) < (240 if k["icon"].startswith("pack:") else 60):
        o["icon"] = k["icon"]
    return o


def clean_extra(k, o=None):
    """A grey key, an Open, Website or Multi Action key from outside (deck.json, layout.json), checked; None if wrong."""
    kind = k.get("kind")
    o = dict(o or {"kind": kind, "label": str(k.get("label", "")).upper()[:12]})
    if isinstance(k.get("title"), str):
        o["title"] = k["title"][:80]
    if kind in ("foreign", "multi") and isinstance(k.get("ctx"), str) and _CTX.match(k["ctx"]):
        o["ctx"] = k["ctx"]
    if kind == "foreign":
        if isinstance(k.get("action"), str) and _ID.match(k["action"]):
            o["action"] = k["action"]
            if isinstance(k.get("settings"), dict) and _small(k["settings"]):
                o["settings"] = k["settings"]
        if isinstance(k.get("why"), str):
            o["why"] = k["why"].upper()[:20]
        return o
    if kind == "open":
        cmd = k.get("path")
        if not isinstance(cmd, str) or not cmd.strip() or len(cmd) > 1000 or "\n" in cmd or "\r" in cmd:
            return None
        o["path"] = cmd.strip()
        return o
    if kind == "web":
        url = k.get("url")
        if not isinstance(url, str) or not url.strip() or len(url) > 2000 or any(c in url for c in "\r\n\t "):
            return None
        o["url"] = url.strip()
        if k.get("bg"):
            o["bg"] = True
        return o
    # multi
    if "ctx" not in o:
        return None
    lists = []
    for lst in (k.get("lists") or [])[:2]:
        steps = []
        for st in (lst if isinstance(lst, list) else [])[:MAX_STEPS]:
            if not isinstance(st, dict):
                continue
            if "delay" in st and isinstance(st["delay"], (int, float)):
                steps.append({"delay": int(max(0, min(st["delay"], 60000)))})
            elif isinstance(st.get("action"), str) and _ID.match(st["action"]) and not st["action"].startswith(PLUGIN) \
                    and not st["action"].startswith("com.elgato.streamdeck."):
                x = {"action": st["action"], "settings": st["settings"] if isinstance(st.get("settings"), dict)
                     and _small(st["settings"], 16 * 1024) else {}}
                if st.get("state") in (0, 1):
                    x["state"] = st["state"]
                steps.append(x)
        lists.append(steps)
    if not any(any("action" in x for x in lst) for lst in lists):
        return None
    o["lists"] = lists
    if k.get("switch") and len(lists) == 2:
        o["switch"] = True
        if k.get("state") == 1:
            o["state"] = 1
    ics = k.get("icons")
    if isinstance(ics, list) and len(ics) == 2 and all(x is None or (isinstance(x, str) and len(x) < 240) for x in ics):
        o["icons"] = ics
    return o


def load_standard(deck_id):
    p = os.path.join(os.path.dirname(__file__), "decks", "%s.json" % deck_id)
    d = _read(p)
    return d


def standard_ids():
    return sorted(os.path.splitext(os.path.basename(p))[0] for p in glob.glob(os.path.join(os.path.dirname(__file__), "decks", "*.json")))
