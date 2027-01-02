"""BLUEPRINTS: which blueprints you have, which ones you just got, and which ones the mission you are doing can give.

Display only. Everything comes from two places, and nothing is ever sent anywhere:
- the game's own log (Game.log, and the older ones in logbackups): Star Citizen writes a line "Received Blueprint: X"
  for every blueprint you get, and the contract id (contractDefinitionId) of the missions you do. Only those lines
  are read; the rest of the log (your handle and everything else) is not kept.
- a small table from shogy-hr.com/handdeck/contracts.json (made from the game's files): for each contract id, the
  blueprints it can reward. HandDeck keeps the last copy, so it also works offline.

HandDeck keeps its own list per game version folder (blueprints_LIVE.json, blueprints_PTU.json ...) in its folder.
The first start reads all your old logs (PLEASE STAND BY); after that only new ones, in a second. The list is also
the file the Fabrication Kiosk (shogy-hr.com/blueprints) can import.

The game doesn't write every blueprint down (one it gave without the notification, one from a log that is gone), and a
row can be wrong the other way too (a mark of yours by mistake), so the list on the panel takes your word: hold a row of
THIS MISSION CAN GIVE and it changes. NOT YET becomes yours ("m": 1 in the list); one that is yours (by the game's log,
or every player's from the start) becomes NOT YET (YOU), kept under "denied" (with the game's own entry, for the way
back); holding again goes back. When the game later says "Received Blueprint" for one you said you don't have, its word
wins. The blueprints every player has from the start ("default" in contracts.json) count as yours without a word in
the log. The Fabrication Kiosk imports "owned", so it gets your word too.
"""
import calendar
import json
import os
import re
import threading
import time
import urllib.request

CONTRACTS_URL = "https://shogy-hr.com/handdeck/contracts.json"
RECEIVED = re.compile(rb'^<([^>]+)>[^\n]*?Added notification "Received Blueprint: (.+?): "', re.M)
CONTRACT = re.compile(rb'contractDefinitionId\[([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\]')
NEEDLE = b"Received Blueprint"
UNDO_S = 59                   # EMPTY LIST can be taken back (UNDO) for this long (Šogi: just under a minute)
CHUNK = 8 << 20


CODE = re.compile(r"^[A-Z]{3,4} -[A-Z]{3} -\d-[A-Z] -")    # "SHLD -IND -3-B -Barbican": the game's item code first
# The blueprints every player has from the start (game data 5.0.0-LIVE.13486822); the game writes no line for them.
# The mission table's "default" takes their place when it has one (a game update may change them).
STARTERS = ("Field Recon Suit Arms", "Field Recon Suit Core", "Field Recon Suit Helmet", "Field Recon Suit Legs",
            "P4-AR Magazine (40 cap)", "P4-AR Rifle", "S-38 Magazine (20 cap)", "S-38 Pistol")


def _day(t):
    """The day, on this PC's clock, of a time as the list keeps it (2027-01-02T01:05:00Z): (y, m, d), or None."""
    try:
        return time.localtime(calendar.timegm(time.strptime(str(t)[:19], "%Y-%m-%dT%H:%M:%S")))[:3]
    except (ValueError, TypeError, OverflowError):
        return None


def clean(name):
    """The name as the game shows it in the shop: without the item code some ship parts carry in the log."""
    return CODE.sub("", " ".join(name.split())).strip() or name.strip()


def _norm(name):
    return clean(name).lower()


def scan_bytes(data):
    """[(time, name)] of the blueprints received in this piece of log, in order."""
    out = []
    for m in RECEIVED.finditer(data):
        out.append((m.group(1).decode("utf-8", "replace"), clean(m.group(2).decode("utf-8", "replace"))))
    return out


def scan_file(path, stop=None):
    """[(time, name)] from a whole log file, reading it in pieces (a log can be hundreds of MB)."""
    found, carry = [], b""
    with open(path, "rb") as f:
        while True:
            if stop is not None and stop.is_set():
                break
            block = f.read(CHUNK)
            if not block:
                if carry and NEEDLE in carry:
                    found += scan_bytes(carry)
                break
            data = carry + block
            cut = data.rfind(b"\n") + 1
            part, carry = data[:cut], data[cut:]
            if NEEDLE in part:
                found += scan_bytes(part)
    return found


class Blueprints:
    def __init__(self, home, roots, log, version="0"):
        self.home = home
        self.roots = roots            # function -> the game's install folders (LIVE, PTU ...)
        self.log = log
        self.version = version
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.state = "starting"       # starting, scanning, ready, no game
        self.progress = (0, 0)        # (log files read, log files to read) while scanning
        self.branch = None            # LIVE, PTU ... (the folder of the newest Game.log)
        self.root = None
        self.owned = {}               # normalised name -> {"n": name, "t": time} (+ "m": 1 when you marked it)
        self.denied = {}              # ... you said you don't have it: {"n", "t" (when you said so), "was" (the game's)}
        self.defaults = {_norm(n): n for n in STARTERS}   # every player has these from the start: name by key
        self.scanned = {}             # log file name -> size already read
        self.since = ""               # after EMPTY LIST: only blueprints received from then on count
        self._undo = None             # EMPTY LIST: (until when, the list as it was) for UNDO
        self.session = []             # names received since HandDeck started, newest last
        self.events = []              # names received and not yet shown (the NEW BLUEPRINT band)
        self.log_contract = None      # the newest contractDefinitionId in Game.log
        self.contracts = None         # {"names": [...], "c": {id: [debug name, [name index]]}, "v": game version}
        self._offset = 0
        self._thread = None

    # --- files -----------------------------------------------------------------------------------
    def list_path(self):
        return os.path.join(self.home, "blueprints_%s.json" % (self.branch or "LIVE"))

    def _load_list(self):
        try:
            with open(self.list_path(), encoding="utf-8") as f:
                d = json.load(f)
            self.owned = {}
            for e in d.get("owned", []):                 # older lists may still have the item code in a name
                if e.get("n"):
                    k, t, m = _norm(e["n"]), e.get("t", ""), bool(e.get("m"))
                    cur = self.owned.get(k)              # the game's word beats your mark; else the oldest
                    if cur is None or (cur.get("m") and not m) or (bool(cur.get("m")) == m and t and t < cur["t"]):
                        self.owned[k] = dict({"n": clean(e["n"]), "t": t}, **({"m": 1} if m else {}))
            self.denied = {}
            for e in d.get("denied", []):
                if isinstance(e, dict) and isinstance(e.get("n"), str) and e["n"].strip():
                    k = _norm(e["n"])
                    was = e.get("was") if isinstance(e.get("was"), dict) and e["was"].get("n") else None
                    self.denied[k] = {"n": clean(e["n"]), "t": e.get("t", ""), "was": self.owned.pop(k, None) or was}
            self.scanned = {k: int(v) for k, v in (d.get("scanned") or {}).items()}
            self.since = str(d.get("since") or "")
        except (OSError, ValueError, KeyError, TypeError):
            self.owned, self.scanned, self.since = {}, {}, ""

    def save(self):
        with self.lock:
            items = sorted(self.owned.values(), key=lambda e: e.get("t", ""))
            data = {"handdeck_blueprints": 1, "branch": self.branch or "LIVE", "made_by": "HandDeck %s" % self.version,
                    "updated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "since": self.since, "owned": items, "denied": list(self.denied.values()), "scanned": dict(self.scanned)}
        tmp = self.list_path() + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=1, ensure_ascii=False)
            os.replace(tmp, self.list_path())
        except OSError as e:
            self.log("blueprints: could not save the list (%r)" % e)

    def _load_contracts(self):
        cache = os.path.join(self.home, "contracts_cache.json")
        try:
            with open(cache, encoding="utf-8") as f:
                self.contracts = json.load(f)
        except (OSError, ValueError):
            self.contracts = None
        self._take_defaults()
        try:
            req = urllib.request.Request(CONTRACTS_URL + "?t=%d" % int(time.time()),
                                         headers={"User-Agent": "HandDeck/%s" % self.version, "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=15) as r:
                data = json.loads(r.read(4 << 20).decode("utf-8"))
            if isinstance(data.get("c"), dict) and isinstance(data.get("names"), list):
                self.contracts = data
                self._take_defaults()
                with open(cache, "w", encoding="utf-8") as f:
                    json.dump(data, f, separators=(",", ":"))
                self.log("blueprints: mission table for game %s (%d missions)" % (data.get("v", "?"), len(data["c"])))
        except Exception as e:     # offline: the last copy (if any) keeps working
            self.log("blueprints: mission table not downloaded (%r); %s" % (e, "using the saved copy" if self.contracts else "none saved yet"))

    def _take_defaults(self):
        d = (self.contracts or {}).get("default") if isinstance(self.contracts, dict) else None
        if isinstance(d, list):                       # the table's own list (an empty one too)
            self.defaults = {_norm(n): n.strip() for n in d if isinstance(n, str) and n.strip()}
        else:
            self.defaults = {_norm(n): n for n in STARTERS}

    def starters(self):
        """The blueprints every player has from the start, by name."""
        return sorted(self.defaults.values(), key=str.lower)

    # --- the game folder -------------------------------------------------------------------------
    def _pick_root(self):
        best = None
        for r in self.roots():
            p = os.path.join(r, "Game.log")
            try:
                t = os.path.getmtime(p)
            except OSError:
                continue
            if best is None or t > best[0]:
                best = (t, r)
        return best[1] if best else None

    # --- the work --------------------------------------------------------------------------------
    def start(self):
        self._thread = threading.Thread(target=self._run, name="blueprints", daemon=True)
        self._thread.start()

    def close(self):
        self.stop.set()

    def _add(self, when, name, live):
        key = _norm(name)
        if self.since and when[:19] < self.since[:19]:
            return False                   # from before EMPTY LIST
        with self.lock:
            dn = self.denied.get(key)
            if dn is not None:
                if when <= dn.get("t", ""):              # from before you said you don't have it: keep for the way back
                    dn["was"] = dn.get("was") or {"n": name, "t": when}
                    return False
                del self.denied[key]                     # the game gave it after that: its word wins
            if key in self.owned and not self.owned[key].get("m"):
                return False
            self.owned[key] = {"n": name, "t": when}     # (a mark of yours: the game's word takes its place)
            if live:
                self.session.append(name)
                self.events.append(name)
        if live:
            self.log("blueprint received: %s" % name)
        return True

    def _run(self):
        stop = self.stop            # this run's own stop
        try:
            self._load_contracts()
            self.root = self._pick_root()
            if not self.root:
                self.state = "no game"
                self.log("blueprints: no Star Citizen folder with a Game.log found")
                return
            self.branch = os.path.basename(self.root.rstrip("\\/")) or "LIVE"
            self._load_list()
            first = not self.scanned
            self.state = "scanning"
            backups = os.path.join(self.root, "logbackups")
            todo = []
            try:
                for n in sorted(os.listdir(backups)):
                    if not n.lower().endswith(".log"):
                        continue
                    p = os.path.join(backups, n)
                    try:
                        sz = os.path.getsize(p)
                    except OSError:
                        continue
                    if self.scanned.get(n) != sz:
                        todo.append((n, p, sz))
            except OSError:
                pass
            self.progress = (0, len(todo))
            t0, before = time.time(), len(self.owned)
            for i, (n, p, sz) in enumerate(todo):
                if stop.is_set():
                    return
                try:
                    for when, name in scan_file(p, stop):
                        self._add(when, name, False)
                    self.scanned[n] = sz
                except OSError:
                    pass
                self.progress = (i + 1, len(todo))
            # the current Game.log, from its start: what you got in this game session so far
            gl = os.path.join(self.root, "Game.log")
            self._offset = 0
            self._tail(gl, live=False)
            self.state = "ready"
            self.save()
            self.log("blueprints (%s): %d known, %d new from %d log file(s) in %.0f s%s" % (
                self.branch, len(self.owned), len(self.owned) - before, len(todo), time.time() - t0,
                " (first time: all your old logs)" if first else ""))
            while not stop.wait(1.0):
                if self._tail(gl, live=True):
                    self.save()
        except Exception as e:
            self.state = "ready" if self.state == "scanning" else self.state
            self.log("blueprints: stopped (%r)" % e)

    def _tail(self, path, live):
        """Reads what Game.log got since last time. True when a blueprint was added."""
        try:
            size = os.path.getsize(path)
        except OSError:
            return False
        if size < self._offset:          # a new game session: the game started a new Game.log
            self._offset = 0
        if size == self._offset:
            return False
        added = False
        try:
            with open(path, "rb") as f:
                f.seek(self._offset)
                data = f.read(size - self._offset)
        except OSError:
            return False
        cut = data.rfind(b"\n") + 1      # a line still being written waits for the next look
        part = data[:cut]
        self._offset += cut
        if b"contractDefinitionId" in part:
            ids = CONTRACT.findall(part)
            if ids:
                self.log_contract = ids[-1].decode()
        if NEEDLE in part:
            for when, name in scan_bytes(part):
                added = self._add(when, name, live) or added
        return added

    # --- what the panel shows ------------------------------------------------------------------
    def take_events(self):
        with self.lock:
            ev, self.events = self.events, []
        return ev

    def owned_how(self, name):
        """How you have it: "log" (the game wrote it down), "you" (you marked it), "default" (everyone has it from
        the start), or False."""
        k = _norm(name)
        if k in self.denied:
            return False
        e = self.owned.get(k)
        if e:
            return "you" if e.get("m") else "log"
        return "default" if k in self.defaults else False

    def is_owned(self, name):
        return bool(self.owned_how(name))

    def is_denied(self, name):
        """You said you don't have it (NOT YET (YOU))."""
        return _norm(name) in self.denied

    @staticmethod
    def today():
        """The day on this PC's clock: (YOU) and RECENTLY RECEIVED change with it, so the panel is drawn again then."""
        return time.localtime()[:3]

    def marked_today(self, name):
        """You marked it (yours or not yours) today: the list says (YOU) until the day is over, then it looks like
        the rest (Šogi, 1.0.4-test.6)."""
        k = _norm(name)
        with self.lock:
            e = self.owned.get(k)
            t = e.get("t") if e and e.get("m") else (self.denied.get(k) or {}).get("t")
        return bool(t) and _day(t) in (None, self.today())

    def toggle_mark(self, name):
        """A held row changes what it says. NOT YET -> yours ("marked"); your mark -> off ("unmarked"); yours by the
        game's log or from the start -> NOT YET (YOU) ("denied"); that -> back to what the game says ("undenied")."""
        k = _norm(name)
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with self.lock:
            dn = self.denied.pop(k, None)
            e = self.owned.get(k)
            if dn is not None:
                if dn.get("was"):
                    self.owned[k] = dn["was"]
                res = "undenied"
            elif e and e.get("m"):
                del self.owned[k]
                res = "unmarked"
            elif e or k in self.defaults:
                self.denied[k] = {"n": clean(name), "t": now, "was": self.owned.pop(k, None)}
                res = "denied"
            else:
                self.owned[k] = {"n": clean(name), "t": now, "m": 1}
                res = "marked"
        self.save()
        self.log("blueprints: %s %s" % (clean(name), {"marked": "marked as yours", "unmarked": "no longer marked",
                                                      "denied": "marked as not yours",
                                                      "undenied": "back to what the game says"}[res]))
        return res

    def mission(self, contract_id):
        """The blueprints the contract can give: [(name, owned_how)], or None when it isn't known (or gives none)."""
        c = self.contracts or {}
        e = (c.get("c") or {}).get(contract_id or "")
        if not e:
            return None
        names = c.get("names") or []
        out = [(names[i], self.owned_how(names[i])) for i in e[1] if 0 <= i < len(names)]
        return sorted(out, key=lambda x: (bool(x[1]), x[0].lower()))     # the ones you don't have first

    def recent(self, n=50):
        """[(name, time, new)] newest first; new = received since HandDeck started. Your own marks join it from the
        day after you made them, with that day, so the list looks the same for all (Šogi, 1.0.4-test.6)."""
        today = self.today()
        with self.lock:
            items = sorted((e for e in self.owned.values() if not e.get("m") or (_day(e.get("t")) or today) < today),
                           key=lambda e: e.get("t", ""), reverse=True)[:n]
            new = {_norm(x) for x in self.session}
        return [(e["n"], e.get("t", ""), _norm(e["n"]) in new) for e in items]

    def summary(self, contract_id):
        """For the MISSION panel's BP view."""
        m = self.mission(contract_id)
        with self.lock:
            known = len(self.owned) + sum(1 for k in self.defaults if k not in self.owned and k not in self.denied)
        return {"state": self.state, "progress": self.progress,
                "mission": None if m is None else (len(m), sum(1 for _n, o in m if o)),
                "new": len(self.session), "known": known}

    def reset(self):
        """EMPTY LIST (after a wipe, say): the list starts empty, and only blueprints received from now on count
        (the old logs still name the ones from before). Your marks go too. UNDO_S seconds to take it back."""
        with self.lock:
            self._undo = (time.time() + UNDO_S, self.owned, self.denied, self.session, self.events, self.since)
            self.owned, self.denied, self.session, self.events = {}, {}, [], []
            self.since = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        self.save()
        self.log("blueprints: list emptied; from now on only new blueprints count (since %s UTC); %d s to undo"
                 % (self.since, UNDO_S))

    def undo_left(self):
        """Seconds left to take EMPTY LIST back (0: nothing to take back)."""
        u = self._undo
        return max(0.0, u[0] - time.time()) if u else 0.0

    def undo_reset(self):
        """UNDO: the list as it was before EMPTY LIST, with what the game gave you since. False when too late."""
        with self.lock:
            u, self._undo = self._undo, None
            if not u or time.time() > u[0]:
                return False
            _until, owned, denied, session, events, self.since = u
            for k, e in self.owned.items():          # received after EMPTY LIST: the game's word counts
                denied.pop(k, None)
                if k not in owned or owned[k].get("m"):
                    owned[k] = e
            self.owned, self.denied = owned, denied
            self.session, self.events = session + self.session, events + self.events
        self.save()
        self.log("blueprints: EMPTY LIST taken back (UNDO); the list is as it was")
        return True
