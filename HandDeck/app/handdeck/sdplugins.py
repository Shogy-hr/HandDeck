"""STREAM DECK PLUGINS on HandDeck's keys: HandDeck runs the plugins you add, the way the Stream Deck app does.

A plugin is a folder <uuid>.sdPlugin (a .streamDeckPlugin file is a zip of one) with a manifest.json and its program:
JavaScript that Node.js runs (the plugins made today), a Windows program (.exe), or a web page (older plugins: run in
Microsoft Edge with no window, from CUSTOMIZE HANDDECK's server on this PC). HandDeck starts the plugins your
keys use, tells them which of their keys show, passes your presses to them and draws what they send back (pictures,
titles, the OK and alert marks). A plugin's own settings page opens in CUSTOMIZE HANDDECK when you pick its key.

What a plugin does is up to the plugin and to you. HandDeck only passes your own presses on: it never presses a
plugin's key by itself, and nothing a plugin draws makes HandDeck do anything. A plugin that presses keys in Star
Citizen for you may be against the game's rules; that is the plugin's and your responsibility.

Files (all in the HandDeck folder):
  plugins\\<uuid>.sdPlugin   the plugins you added
  plugins\\settings.json     each plugin key's settings, kept apart from your layouts (a layout you share from the
                             editor never carries a plugin's settings)
  plugins\\logs\\<uuid>.log  what each plugin printed, for when one doesn't work
  runtime\\node-v...\\       Node.js, fetched from nodejs.org the first time a plugin needs it (checked by SHA-256)
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile

from . import sdimage, wsock

DEVICE = "HANDDECK"
DEVICE_TYPE = 11                    # Stream Deck's "Virtual Stream Deck": a deck on a screen
PLUGIN_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
CTX = re.compile(r"^[A-Za-z0-9_~.-]{4,80}$")
MAX_PLUGIN = 600 * 1024 * 1024      # one plugin, unpacked (Node plugins carry their packages)
MAX_FILES = 60000
OK_SECS = 1.6                       # how long the OK / alert mark shows on a key
UP_AFTER = 0.15                     # a press with no news from the finger for this long has ended (keyUp)
RESTARTS = 3                        # a plugin that stops this often in a minute is left stopped
NODE = {                            # the Node.js HandDeck fetches: nodejs.org's Windows zip, by its SHA-256
    "24": ("24.24.0", "97cde0e6f2bfc44422cdb37ea507ca06f257b8bd70852ee532d44684e46561fc"),
}
NODE_DEFAULT = "24"
SD_VERSION = (7, 1)                 # the Stream Deck version HandDeck answers to (more if a plugin needs it)
RISKY = re.compile(r"hot ?keys?|key ?strokes?|key ?press|press(?:es)? keys|send ?keys|keyboard|macros?|"
                   r"multi.?actions?|key ?logic|auto ?click|simulat", re.I)
MONITOR_EVERY = 3.0
LOCK_MAGIC = b"ELGATO"          # a manifest the Stream Deck Marketplace locked: only the Stream Deck app can read it


def is_locked(folder):
    """A plugin folder whose manifest is locked (encrypted by the Stream Deck Marketplace): HandDeck can't run it, and
    never tries to open it (Wave Link, Discord, StarDeck and others installed from the Marketplace, 2026)."""
    try:
        with open(os.path.join(folder, "manifest.json"), "rb") as f:
            return f.read(len(LOCK_MAGIC)) == LOCK_MAGIC
    except OSError:
        return False


def pretty(uuid):
    """A name for a plugin HandDeck can't read: com.elgato.wave-link -> Wave Link."""
    last = str(uuid).rsplit(".", 1)[-1].replace("-", " ").replace("_", " ").strip()
    return " ".join(w[:1].upper() + w[1:] for w in last.split()) or str(uuid)


def app_plugins_dir():
    """The Stream Deck app's plugin folder on this PC (it may not exist)."""
    a = os.environ.get("APPDATA", "")
    return os.path.join(a, "Elgato", "StreamDeck", "Plugins") if a else None


# --- a plugin's manifest ----------------------------------------------------------------------------------------
class State:
    def __init__(self, d):
        d = d if isinstance(d, dict) else {}
        self.image = d.get("Image") if isinstance(d.get("Image"), str) else None
        self.title = d.get("Title") if isinstance(d.get("Title"), str) else ""
        self.show_title = d.get("ShowTitle", True) is not False
        self.align = d.get("TitleAlignment") if d.get("TitleAlignment") in ("top", "middle", "bottom") else "bottom"
        self.color = d.get("TitleColor") if isinstance(d.get("TitleColor"), str) else "#FFFFFF"
        try:
            self.size = max(6, min(40, int(d.get("FontSize") or 12)))
        except (TypeError, ValueError):
            self.size = 12
        self.bold = "Bold" in str(d.get("FontStyle") or "")


class Action:
    def __init__(self, d, plugin_pi):
        self.uuid = str(d.get("UUID") or "")
        self.name = (str(d.get("Name") or "").strip() or self.uuid)[:60]
        self.icon = d.get("Icon") if isinstance(d.get("Icon"), str) else None
        self.tooltip = str(d.get("Tooltip") or "")[:200]
        st = d.get("States") if isinstance(d.get("States"), list) else []
        self.states = [State(x) for x in st[:8]] or [State({})]
        pi = d.get("PropertyInspectorPath")
        self.pi = pi if isinstance(pi, str) and pi else plugin_pi
        ctl = d.get("Controllers") if isinstance(d.get("Controllers"), list) else ["Keypad"]
        self.keypad = "Keypad" in ctl or not ctl
        self.visible = d.get("VisibleInActionsList", True) is not False
        self.auto_states = len(self.states) == 2 and not d.get("DisableAutomaticStates")
        self.user_title = d.get("UserTitleEnabled", True) is not False


class Manifest:
    """A plugin's manifest.json, read and checked (raises ValueError when it isn't a plugin HandDeck can read)."""

    def __init__(self, folder):
        self.dir = folder
        try:
            with open(os.path.join(folder, "manifest.json"), encoding="utf-8-sig") as f:
                m = json.load(f)
        except (OSError, ValueError) as e:
            raise ValueError("no readable manifest.json (%s)" % type(e).__name__)
        if not isinstance(m, dict):
            raise ValueError("the manifest is not a plugin's")
        base = os.path.basename(folder.rstrip("\\/"))
        self.uuid = str(m.get("UUID") or (base[:-len(".sdPlugin")] if base.lower().endswith(".sdplugin") else base))
        if not PLUGIN_ID.match(self.uuid):
            raise ValueError("the plugin's id can't be used (%r)" % self.uuid[:60])
        # a blank name (Elgato's own Tutorial plugin has " ") becomes the category, else the id
        self.name = (str(m.get("Name") or "").strip() or str(m.get("Category") or "").strip() or self.uuid)[:60]
        self.version = str(m.get("Version") or "")[:20]
        self.author = str(m.get("Author") or "")[:60]
        self.description = str(m.get("Description") or "")[:400]
        self.category = (str(m.get("Category") or "").strip() or self.name)[:60]
        self.icon = m.get("Icon") if isinstance(m.get("Icon"), str) else None
        self.url = str(m.get("URL") or "")[:200]
        self.sdk = m.get("SDKVersion")
        sw = m.get("Software") if isinstance(m.get("Software"), dict) else {}
        self.min_version = str(sw.get("MinimumVersion") or "6.4")[:10]
        oses = [o.get("Platform") for o in (m.get("OS") or []) if isinstance(o, dict)]
        self.windows = not oses or "windows" in oses
        code = m.get("CodePathWin") or m.get("CodePath")
        self.code = code if isinstance(code, str) and code else None
        node = m.get("Nodejs") if isinstance(m.get("Nodejs"), dict) else None
        low = (self.code or "").lower()
        if low.endswith((".js", ".mjs", ".cjs")):
            self.kind = "node"
        elif low.endswith(".exe"):
            self.kind = "exe"
        elif low.endswith((".html", ".htm")):
            self.kind = "html"
        else:
            self.kind = None
        self.node = str(node.get("Version")) if node and node.get("Version") else (NODE_DEFAULT if self.kind == "node" else None)
        pi = m.get("PropertyInspectorPath")
        self.pi = pi if isinstance(pi, str) and pi else None
        apps = m.get("ApplicationsToMonitor") if isinstance(m.get("ApplicationsToMonitor"), dict) else {}
        self.monitor = [str(a).lower() for a in (apps.get("windows") or []) if isinstance(a, str)][:20]
        self.actions = {}
        for a in m.get("Actions") or []:
            if isinstance(a, dict) and a.get("UUID"):
                act = Action(a, self.pi)
                self.actions[act.uuid] = act
        words = " ".join([self.name, self.description, self.category] +
                         ["%s %s" % (a.name, a.tooltip) for a in self.actions.values()])
        self.risky = bool(RISKY.search(words))

    def problem(self):
        """Why this plugin can't run in HandDeck on Windows (None when it can)."""
        if not self.windows:
            return "made for Mac only"
        if self.kind is None:
            return "no program for Windows in it"
        code = os.path.join(self.dir, *self.code.replace("\\", "/").split("/"))
        if not os.path.isfile(code):
            return "its program is missing (%s)" % self.code[:60]
        if self.kind == "exe" and os.name != "nt":
            return "a Windows program"
        return None

    def file(self, rel):
        """A path in the plugin's folder (None if it would leave the folder)."""
        if not rel:
            return None
        p = os.path.realpath(os.path.join(self.dir, *rel.replace("\\", "/").split("/")))
        if not (p + os.sep).startswith(os.path.realpath(self.dir) + os.sep):
            return None
        return p

    def summary(self):
        return {"uuid": self.uuid, "name": self.name, "version": self.version, "author": self.author,
                "category": self.category, "description": self.description, "kind": self.kind, "node": self.node,
                "problem": self.problem(), "risky": self.risky, "url": self.url,
                "actions": [{"uuid": a.uuid, "name": a.name, "tooltip": a.tooltip, "states": len(a.states),
                             "pi": bool(a.pi), "keypad": a.keypad, "title": a.states[0].title}
                            for a in self.actions.values() if a.visible]}


# --- Node.js ----------------------------------------------------------------------------------------------------
class Node:
    """HandDeck's own Node.js for JavaScript plugins: runtime\\node-v<version>-win-x64\\node.exe."""

    def __init__(self, home, log):
        self.home, self.log = home, log
        self.busy = None              # {"major", "got", "total"} while fetching
        self.error = None
        self._lock = threading.Lock()

    def folder(self, major):
        ver = NODE.get(major, NODE[NODE_DEFAULT])[0]
        return os.path.join(self.home, "runtime", "node-v%s-win-x64" % ver)

    def path(self, major):
        """node.exe for this major version (the nearest HandDeck has), or None."""
        over = os.environ.get("HANDDECK_NODE")                     # the test bench's own Node
        if over and os.path.isfile(over):
            return over
        for m in ([major] if major in NODE else []) + [NODE_DEFAULT]:
            p = os.path.join(self.folder(m), "node.exe")
            if os.path.isfile(p) and os.path.isfile(p + ".ok"):
                return p
        return None

    def status(self):
        return {"have": [m for m in NODE if os.path.isfile(os.path.join(self.folder(m), "node.exe.ok"))],
                "busy": dict(self.busy) if self.busy else None, "error": self.error,
                "version": NODE[NODE_DEFAULT][0], "mb": 34}

    def fetch(self, major=NODE_DEFAULT, done=None):
        """Fetches Node.js from nodejs.org in the background (checked by its SHA-256). done(ok) after."""
        major = major if major in NODE else NODE_DEFAULT
        with self._lock:
            if self.busy:
                return False
            self.busy = {"major": major, "got": 0, "total": 0}
            self.error = None
        threading.Thread(target=self._fetch, args=(major, done), name="node-fetch", daemon=True).start()
        return True

    def _fetch(self, major, done):
        import urllib.request
        ver, want = NODE[major]
        name = "node-v%s-win-x64" % ver
        url = "https://nodejs.org/dist/v%s/%s.zip" % (ver, name)
        rt = os.path.join(self.home, "runtime")
        ok = False
        tmp = None
        try:
            os.makedirs(rt, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix="node-", suffix=".zip", dir=rt)
            h = hashlib.sha256()
            self.log("plugins: fetching Node.js %s from nodejs.org" % ver)
            with os.fdopen(fd, "wb") as out, urllib.request.urlopen(url, timeout=30) as r:
                self.busy["total"] = int(r.headers.get("Content-Length") or 0)
                while True:
                    b = r.read(1 << 16)
                    if not b:
                        break
                    h.update(b)
                    out.write(b)
                    self.busy["got"] += len(b)
            got = h.hexdigest()
            if got != want:
                raise ValueError("the download is not the Node.js HandDeck expects (SHA-256 %s)" % got)
            dest = self.folder(major)
            os.makedirs(dest, exist_ok=True)
            with zipfile.ZipFile(tmp) as z:
                for member, target in ((name + "/node.exe", "node.exe"), (name + "/LICENSE", "LICENSE")):
                    with z.open(member) as src, open(os.path.join(dest, target + ".part"), "wb") as o:
                        shutil.copyfileobj(src, o, 1 << 20)
                    os.replace(os.path.join(dest, target + ".part"), os.path.join(dest, target))
            with open(os.path.join(dest, "node.exe.ok"), "w") as f:
                f.write("%s %s\n" % (ver, want))
            self.log("plugins: Node.js %s is ready (%s)" % (ver, dest.replace(self.home, "HandDeck")))
            ok = True
        except Exception as e:
            self.error = str(e)[:200] or type(e).__name__
            self.log("plugins: Node.js could not be fetched: %s" % self.error)
        finally:
            if tmp:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            self.busy = None
        if done:
            try:
                done(ok)
            except Exception:
                pass


# --- each key's settings ----------------------------------------------------------------------------------------
class Store:
    def __init__(self, path, log):
        self.path, self.log = path, log
        self.data = {"version": 1, "keys": {}, "global": {}}
        self.dirty_at = None
        try:
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
            if isinstance(d, dict) and isinstance(d.get("keys"), dict) and isinstance(d.get("global"), dict):
                self.data = d
        except FileNotFoundError:
            pass
        except (OSError, ValueError) as e:
            log("plugins: settings.json could not be read (%r): starting with none" % e)

    def key(self, ctx):
        return self.data["keys"].setdefault(ctx, {"settings": {}, "state": 0})

    def has(self, ctx):
        return ctx in self.data["keys"]

    def glob(self, uuid):
        g = self.data["global"].get(uuid)
        return g if isinstance(g, dict) else {}

    def set_glob(self, uuid, s):
        self.data["global"][uuid] = s
        self.touch()

    def touch(self):
        if self.dirty_at is None:
            self.dirty_at = time.time()

    def flush(self, force=False):
        if self.dirty_at is None or (not force and time.time() - self.dirty_at < 1.0):
            return
        self.dirty_at = None
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=1)
            os.replace(tmp, self.path)
        except OSError as e:
            self.log("plugins: settings.json could not be written (%r)" % e)


# --- a key of a plugin, as HandDeck shows it --------------------------------------------------------------------
class Key:
    def __init__(self, ctx, plugin, action):
        self.ctx, self.plugin, self.action = ctx, plugin, action
        self.page, self.col, self.row = None, 0, 0
        self.title = None             # the title you gave it (CUSTOMIZE HANDDECK)
        self.icon = None              # the picture you gave it (yours or an icon pack's)
        self.appeared = False         # the plugin was told it shows (willAppear)
        self.staged = False           # only shown in CUSTOMIZE (its settings page is open), not on the panel
        self.img = {}                 # state -> Pic the plugin sent (setImage)
        self.ptitle = {}              # state -> title the plugin sent (setTitle)
        self.mark = None              # ("ok" | "alert", until)
        self.down = None              # last time the finger was still on it (pressed)
        self.rev = 0
        self.in_multi = False         # a step of a Multi Action key (never drawn; it runs when that key is pressed)


def _proc_list():
    """Names (lower case) of the programs running on this PC: for plugins that watch an app (OBS, say)."""
    if os.name != "nt":
        return set()
    import ctypes
    from ctypes import wintypes

    class PE(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]
    k32 = ctypes.windll.kernel32
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    k32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PE)]
    k32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PE)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    if not snap or snap == wintypes.HANDLE(-1).value:
        return set()
    out = set()
    try:
        e = PE()
        e.dwSize = ctypes.sizeof(PE)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out.add(e.szExeFile.lower())
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return out


class _Job:
    """Windows: a plugin and every program it starts run in a job of their own: stopping the plugin ends them all,
    and the job closes with HandDeck, so no plugin outlives HandDeck."""

    def __init__(self):
        self.h = None
        if os.name != "nt":
            return
        try:
            import ctypes
            from ctypes import wintypes

            class BASIC(ctypes.Structure):
                _fields_ = [("PerProcessUserTimeLimit", ctypes.c_longlong), ("PerJobUserTimeLimit", ctypes.c_longlong),
                            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                            ("SchedulingClass", wintypes.DWORD)]

            class IOC(ctypes.Structure):
                _fields_ = [(n, ctypes.c_ulonglong) for n in ("r", "w", "o", "rb", "wb", "ob")]

            class EXT(ctypes.Structure):
                _fields_ = [("Basic", BASIC), ("Io", IOC), ("ProcessMemoryLimit", ctypes.c_size_t),
                            ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                            ("PeakJobMemoryUsed", ctypes.c_size_t)]
            k32 = ctypes.windll.kernel32
            k32.CreateJobObjectW.restype = wintypes.HANDLE
            k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
            k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
            k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            k32.TerminateJobObject.argtypes = [wintypes.HANDLE, wintypes.UINT]
            k32.CloseHandle.argtypes = [wintypes.HANDLE]
            h = k32.CreateJobObjectW(None, None)
            info = EXT()
            info.Basic.LimitFlags = 0x2000                     # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if h and k32.SetInformationJobObject(h, 9, ctypes.byref(info), ctypes.sizeof(info)):
                self.h = h
                self.k32 = k32
        except Exception:
            self.h = None

    def add(self, popen):
        if self.h is None:
            return False
        try:
            return bool(self.k32.AssignProcessToJobObject(self.h, int(popen._handle)))
        except Exception:
            return False

    def end(self):
        """Ends every program in the job (the plugin and what it started) and lets the job go."""
        if self.h is None:
            return
        try:
            self.k32.TerminateJobObject(self.h, 1)
            self.k32.CloseHandle(self.h)
        except Exception:
            pass
        self.h = None


class Proc:
    """One running plugin."""

    def __init__(self, man):
        self.man = man
        self.reg = secrets.token_hex(16).upper()        # the plugin registers with this (only HandDeck knows it)
        self.popen = None
        self.conn = None
        self.state = "stopped"        # starting | running | stopped | waiting | failed
        self.why = None
        self.stops = []               # when it stopped by itself (a plugin that keeps stopping is left stopped)
        self.next_try = 0.0
        self.log = None
        self.job = None
        self.started = 0.0
        self.apps = set()             # watched apps that run now (applicationDidLaunch sent)


class Host:
    """The plugins and their keys. main() calls: set_layout() when the keys change, set_visible() every frame,
    key_down() / hold() for presses, tick() every frame; panel.py reads view() and sig(); CUSTOMIZE HANDDECK uses
    describe(), install(), import_app(), remove(), restart(), pi_open(), serve_file()."""

    def __init__(self, home, log, version="0"):
        self.home, self.log, self.version = home, log, version
        self.dir = os.path.join(home, "plugins")
        self.logs = os.path.join(self.dir, "logs")
        self.store = Store(os.path.join(self.dir, "settings.json"), log)
        self.node = Node(home, log)
        self.lock = threading.RLock()
        self.mans = {}                # uuid -> Manifest (installed in HandDeck)
        self.bad = {}                 # folder name -> why it can't be read
        self.keys = {}                # ctx -> Key
        self.procs = {}               # uuid -> Proc
        self.pis = {}                 # PI id -> {"ctx", "conn"}
        self.visible = set()
        self.cols, self.rows = 4, 4
        self.ws = None
        self.origins = set()          # web pages that may connect (CUSTOMIZE HANDDECK's settings pages)
        self.rev = 0
        self._last_mon = 0.0
        self.enabled = True
        self._vis_dirty = False
        self.web = None               # set by HandDeck: () -> CUSTOMIZE HANDDECK's address (web-page plugins run from it)
        self.runs = []                # a Multi Action's steps still to come: (when, step ctx, userDesiredState or None)
        self._locked, self._locked_at = {}, 0.0
        self.scan()

    # --- start and stop --------------------------------------------------------------------------------------
    def start(self):
        if self.ws is not None:
            return True
        self.ws = wsock.Server(self._on_message, self._on_close, self._origin_ok, self.log)
        try:
            port = self.ws.start()
        except OSError as e:
            self.log("plugins: no port for the plugins (%r)" % e)
            self.ws = None
            return False
        self.log("plugins: host ready on this PC only (127.0.0.1:%d), %d plugin(s) installed" % (port, len(self.mans)))
        return True

    def stop(self):
        with self.lock:
            self.enabled = False     # nothing starts again while HandDeck closes (1.0.4-test.8: ShoGy AFK started
            self.closing = True      # once more between its stop and the host's, on a restart from the tray icon)
            procs = list(self.procs.values())
        for p in procs:
            self._kill(p, "HandDeck closes")
        if self.ws:
            self.ws.stop()
            self.ws = None
        self.store.flush(force=True)

    @property
    def port(self):
        return self.ws.port if self.ws else None

    def _origin_ok(self, origin):
        return origin is None or origin in self.origins

    def scan(self):
        """Reads the plugins in HandDeck's plugins folder."""
        mans, bad = {}, {}
        try:
            names = sorted(os.listdir(self.dir))
        except OSError:
            names = []
        for n in names:
            d = os.path.join(self.dir, n)
            if not n.lower().endswith(".sdplugin") or not os.path.isdir(d):
                continue
            try:
                m = Manifest(d)
                mans[m.uuid] = m
            except ValueError as e:
                bad[n] = str(e)
        with self.lock:
            self.mans, self.bad = mans, bad
        return mans

    def plugin_for_action(self, action):
        """The plugin HandDeck has for a Stream Deck action (a key of an imported profile), or None."""
        with self.lock:
            for m in self.mans.values():
                a = m.actions.get(action)
                if a is not None and a.keypad:
                    return m.uuid
        return None

    # --- the keys --------------------------------------------------------------------------------------------
    def set_layout(self, keys, cols=4, rows=4):
        """keys: [{ctx, plugin, action, page, col, row, title, icon, settings}] - every plugin key of the pages HandDeck
        uses now. Starts the plugins they need; stops the ones no key needs."""
        with self.lock:
            self.cols, self.rows = cols, rows
            seen = set()
            for k in keys:
                ctx = str(k.get("ctx") or "")
                if not CTX.match(ctx) or ctx in seen:
                    continue
                seen.add(ctx)
                key = self.keys.get(ctx)
                if key is None or key.plugin != k.get("plugin") or key.action != k.get("action"):
                    if key is not None and key.appeared:
                        self._send_disappear(key)
                    key = Key(ctx, k.get("plugin"), k.get("action"))
                    self.keys[ctx] = key
                key.staged = False
                moved = (key.page, key.col, key.row) != (k.get("page"), k.get("col", 0), k.get("row", 0))
                key.page, key.col, key.row = k.get("page"), int(k.get("col", 0)), int(k.get("row", 0))
                if moved and key.appeared:                    # moved to another key: it shows again, somewhere else
                    self._send_disappear(key)
                old_title = key.title
                key.in_multi = bool(k.get("in_multi"))
                key.title = k.get("title") if isinstance(k.get("title"), str) else None
                key.icon = k.get("icon") if isinstance(k.get("icon"), str) else None
                if not self.store.has(ctx):
                    st = self.store.key(ctx)
                    if isinstance(k.get("settings"), dict):
                        st["settings"] = k["settings"]
                    st["plugin"], st["action"] = key.plugin, key.action
                    self.store.touch()
                if old_title != key.title and key.appeared:
                    self._send_title_params(key)
                key.rev += 1
            for ctx in list(self.keys):
                key = self.keys[ctx]
                if ctx not in seen and not key.staged:
                    if key.appeared:
                        self._send_disappear(key)
                    del self.keys[ctx]
            need = {k.plugin for k in self.keys.values()}
            if need and self.ws is None:
                self.start()
            for uuid in need:
                if uuid in self.mans and uuid not in self.procs:
                    self.procs[uuid] = Proc(self.mans[uuid])
            for uuid in list(self.procs):
                if uuid not in need:
                    self._kill(self.procs.pop(uuid), "no key uses it now")
            self.rev += 1
            self._vis_dirty = True

    def set_visible(self, ctxs):
        """The plugin keys that show now (the page on the panel and its side pages)."""
        ctxs = set(ctxs)
        if ctxs == self.visible and not self._vis_dirty:
            return
        with self.lock:
            self.visible = ctxs
            self._vis_dirty = False
            for key in self.keys.values():
                want = key.ctx in ctxs or key.staged or any(p["ctx"] == key.ctx for p in self.pis.values())
                if want and not key.appeared:
                    self._send_appear(key)
                elif not want and key.appeared:
                    self._send_disappear(key)

    def _payload(self, key, extra=None):
        st = self.store.key(key.ctx)
        p = {"settings": st.get("settings") or {}, "controller": "Keypad", "isInMultiAction": key.in_multi, "resources": {}}
        if not key.in_multi:                          # a Multi Action's step has no place of its own on the deck
            p["coordinates"] = {"column": key.col, "row": key.row}
        act = self._action(key)
        if act and len(act.states) > 1:
            p["state"] = int(st.get("state") or 0)
        if extra:
            p.update(extra)
        return p

    def _action(self, key):
        m = self.mans.get(key.plugin)
        return m.actions.get(key.action) if m else None

    def _send_key(self, key, event, payload=True, **more):
        proc = self.procs.get(key.plugin)
        if not proc or not proc.conn:
            return False
        msg = {"event": event, "action": key.action, "context": key.ctx, "device": DEVICE}
        if payload:
            msg["payload"] = self._payload(key) if payload is True else payload
        msg.update(more)
        return proc.conn.send(json.dumps(msg))

    def _send_appear(self, key):
        if self._send_key(key, "willAppear"):
            key.appeared = True
            self._send_title_params(key)

    def _send_disappear(self, key):
        if key.appeared:
            self._send_key(key, "willDisappear")
        key.appeared = False

    def _send_title_params(self, key):
        act = self._action(key)
        st = int(self.store.key(key.ctx).get("state") or 0)
        s = act.states[min(st, len(act.states) - 1)] if act else State({})
        title = key.title if key.title is not None else s.title
        self._send_key(key, "titleParametersDidChange", self._payload(key, {
            "title": title, "titleParameters": {"fontFamily": "", "fontSize": s.size, "fontStyle": "Bold" if s.bold else "",
                                                "fontUnderline": False, "showTitle": s.show_title,
                                                "titleAlignment": s.align, "titleColor": s.color}}))

    # --- presses ---------------------------------------------------------------------------------------------
    def key_down(self, ctx):
        """Your press on a plugin key (only ever from your finger, laser, mouse or phone). Returns what to show:
        None (sent), or a short note for the panel."""
        with self.lock:
            key = self.keys.get(ctx)
            if key is None:
                return "NOT SET UP"
            proc = self.procs.get(key.plugin)
            if key.plugin not in self.mans:
                return "PLUGIN NOT ADDED"
            if not proc or not proc.conn:
                return "PLUGIN STARTING" if proc and proc.state in ("starting", "waiting") else "PLUGIN STOPPED"
            if not key.appeared:
                self._send_appear(key)
            if key.down is not None:
                self._key_up(key)
            key.down = time.time()
            self._send_key(key, "keyDown")
            key.rev += 1
            return None

    def run_multi(self, ctx, lists, switch=False, first=0):
        """Your press on a Multi Action key: its steps one after another, as the Stream Deck app runs them (a plugin
        action gets keyDown and keyUp, a wait waits). A Multi Action Switch runs one list, the next press the other.
        lists: [[{"ctx": step's ctx, "state": 0 | 1 | None} | {"delay": ms}]]. Returns None (it runs) or a short note."""
        with self.lock:
            n = self.multi_state(ctx, first) if switch and len(lists) > 1 else 0
            steps = lists[min(n, len(lists) - 1)] if lists else []
            for st in steps:                            # every plugin it needs must be running, or nothing runs
                if "ctx" not in st:
                    continue
                key = self.keys.get(st["ctx"])
                if key is None:
                    return "NOT SET UP"
                if key.plugin not in self.mans:
                    return "PLUGIN NOT ADDED"
                proc = self.procs.get(key.plugin)
                if not proc or not proc.conn:
                    return "PLUGIN STARTING" if proc and proc.state in ("starting", "waiting") else "PLUGIN STOPPED"
            t = time.time()
            for st in steps:
                if "delay" in st:
                    t += max(0, min(int(st["delay"]), 60000)) / 1000.0
                elif "ctx" in st:
                    self.runs.append((t, st["ctx"], st.get("state")))
            if switch and len(lists) > 1:
                self.store.key(ctx)["state"] = 1 - n
                self.store.touch()
            self.rev += 1
        return None

    def locked_apps(self):
        """The Stream Deck app's plugins the Marketplace locked: {uuid: name} (read again at most every 30 s)."""
        now = time.time()
        if now - self._locked_at < 30:
            return self._locked
        out = {}
        ad = app_plugins_dir()
        try:
            for n in os.listdir(ad) if ad and os.path.isdir(ad) else []:
                if n.lower().endswith(".sdplugin") and is_locked(os.path.join(ad, n)):
                    out[n[:-len(".sdPlugin")]] = pretty(n[:-len(".sdPlugin")])
        except OSError:
            pass
        self._locked, self._locked_at = out, now
        return out

    def locked_name(self, action):
        """The name of the locked plugin a key's action belongs to (None: not one of those)."""
        a = str(action or "")
        for u, name in self.locked_apps().items():
            if a == u or a.startswith(u + "."):
                return name
        return None

    def multi_state(self, ctx, first=0):
        """Which list of a Multi Action Switch runs next (0 or 1); first: the one the Stream Deck app was at."""
        e = self.store.data["keys"].get(ctx)
        return int(e.get("state") or 0) if isinstance(e, dict) and "state" in e else (1 if first == 1 else 0)

    def _step(self, ctx, state):
        key = self.keys.get(ctx)
        if key is None:
            return
        if not key.appeared:
            self._send_appear(key)
        p = self._payload(key, {"userDesiredState": state} if state in (0, 1) else None)
        self._send_key(key, "keyDown", p)
        self._send_key(key, "keyUp", p)
        key.rev += 1

    def hold(self, ctxs, now=None):
        """The keys a finger (or the mouse, the laser) is still on: their press goes on."""
        now = now or time.time()
        with self.lock:
            for c in ctxs:
                key = self.keys.get(c)
                if key is not None and key.down is not None:
                    key.down = now

    def _key_up(self, key):
        key.down = None
        self._send_key(key, "keyUp")
        act = self._action(key)
        if act and act.auto_states:                         # a two-state key turns over by itself, as on a Stream Deck
            st = self.store.key(key.ctx)
            st["state"] = 1 - int(st.get("state") or 0)
            self.store.touch()
        key.rev += 1

    # --- every frame -----------------------------------------------------------------------------------------
    def tick(self, now=None):
        now = now or time.time()
        with self.lock:
            if self.runs:                                   # a Multi Action's steps whose time has come, in order
                due = sorted((r for r in self.runs if r[0] <= now), key=lambda r: r[0])
                self.runs = [r for r in self.runs if r[0] > now]
                for _t, ctx, state in due:
                    self._step(ctx, state)
            for key in self.keys.values():
                if key.down is not None and now - key.down > UP_AFTER:
                    self._key_up(key)
                if key.mark and now > key.mark[1]:
                    key.mark = None
                    key.rev += 1
            for proc in list(self.procs.values()):
                self._run(proc, now)
            if now - self._last_mon > MONITOR_EVERY and any(p.man.monitor and p.conn for p in self.procs.values()):
                self._last_mon = now
                self._watch_apps()
        self.store.flush()

    def _run(self, proc, now):
        if proc.popen is not None and proc.popen.poll() is not None:     # it stopped
            code = proc.popen.returncode
            proc.popen = None
            if proc.conn:
                proc.conn.close()
                proc.conn = None
            self._ended(proc)
            if proc.state != "stopped":
                proc.stops = [t for t in proc.stops if now - t < 60] + [now]
                self.log("plugins: %s stopped by itself (exit code %s)%s" % (
                    proc.man.name, code, "" if len(proc.stops) < RESTARTS else "; it keeps stopping: left stopped"))
                if len(proc.stops) >= RESTARTS:
                    proc.state, proc.why = "failed", "it keeps stopping (see plugins\\logs\\%s.log)" % proc.man.uuid
                else:
                    proc.state, proc.next_try = "waiting", now + 2.0
                for key in self.keys.values():
                    if key.plugin == proc.man.uuid:
                        key.appeared = False
                        key.rev += 1
        if proc.popen is None and proc.state in ("stopped", "waiting") and now >= proc.next_try and self.enabled:
            self._launch(proc)
        if proc.state == "starting" and proc.conn is None and proc.popen is not None and now - proc.started > 30:
            self.log("plugins: %s didn't connect in 30 s: stopped" % proc.man.name)
            self._kill(proc, "didn't connect")
            proc.state, proc.why = "failed", "it didn't connect to HandDeck (see plugins\\logs\\%s.log)" % proc.man.uuid

    def _info(self, man):
        mv = man.min_version.split(".")
        try:
            need = (int(mv[0]), int(mv[1]) if len(mv) > 1 else 0)
        except ValueError:
            need = SD_VERSION
        ver = max(SD_VERSION, need)
        return {"application": {"font": "Segoe UI", "language": "en", "platform": "windows",
                                "platformVersion": "10.0", "version": "%d.%d.0.0" % ver},
                "colors": {"buttonMouseOverBackgroundColor": "#464646FF", "buttonPressedBackgroundColor": "#303030FF",
                           "buttonPressedBorderColor": "#646464FF", "buttonPressedTextColor": "#969696FF",
                           "highlightColor": "#D9A441FF"},
                "devicePixelRatio": 2,
                "devices": [{"id": DEVICE, "name": "HandDeck", "size": {"columns": self.cols, "rows": self.rows},
                             "type": DEVICE_TYPE}],
                "plugin": {"uuid": man.uuid, "version": man.version}}

    def _launch(self, proc):
        if getattr(self, "closing", False):
            return
        man = proc.man
        why = man.problem()
        if why:
            proc.state, proc.why = "failed", why
            return
        if self.ws is None:
            return
        code = man.file(man.code)
        proc.reg = secrets.token_hex(16).upper()
        if man.kind == "html":                              # an older web-page plugin: Edge with no window runs it
            br = browser_path()
            base = self.web() if self.web else None
            if not br or not base:
                proc.state, proc.why = "failed", "needs Microsoft Edge" if not br else "CUSTOMIZE HANDDECK's server didn't start"
                return
            prof = os.path.join(self.dir, "web", man.uuid)
            os.makedirs(prof, exist_ok=True)
            url = "%s/plugin/%s/%s?run=%s" % (base, man.uuid, man.code.replace("\\", "/").lstrip("/"), proc.reg)
            cmd = [br, "--headless=new", "--disable-gpu", "--no-first-run", "--no-default-browser-check",
                   "--disable-extensions", "--disable-background-networking", "--disable-sync",
                   "--disable-component-update", "--no-pings",
                   "--user-data-dir=" + prof] + os.environ.get("HANDDECK_BROWSER_ARGS", "").split() + [url]
        else:
            if man.kind == "node":
                node = self.node.path(man.node)
                if node is None:
                    proc.state, proc.why = "failed", "needs Node.js"
                    return
                cmd = [node, code]
            else:
                cmd = [code]
            cmd += ["-port", str(self.port), "-pluginUUID", proc.reg, "-registerEvent", "registerPlugin",
                    "-info", json.dumps(self._info(man))]
        os.makedirs(self.logs, exist_ok=True)
        try:
            lp = os.path.join(self.logs, man.uuid + ".log")
            try:
                if os.path.exists(lp) and os.path.getsize(lp) > 2 * 1024 * 1024:
                    os.replace(lp, lp + ".old")             # the log keeps its last 2 MB and the 2 MB before them
            except OSError:
                pass
            proc.log = open(lp, "a", encoding="utf-8", errors="replace")
            proc.log.write("\n=== %s: HandDeck %s starts %s %s ===\n" % (time.strftime("%Y-%m-%d %H:%M:%S"), self.version,
                                                                         man.name, man.version))
            proc.log.flush()
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            env = dict(os.environ)
            env.pop("NODE_OPTIONS", None)                     # nothing of HandDeck's own changes how a plugin runs
            proc.popen = subprocess.Popen(cmd, cwd=man.dir, stdout=proc.log, stderr=subprocess.STDOUT,
                                          stdin=subprocess.DEVNULL, creationflags=flags, env=env)
        except OSError as e:
            proc.state, proc.why = "failed", "it didn't start (%s)" % e
            self.log("plugins: %s didn't start (%r)" % (man.name, e))
            return
        proc.job = _Job()
        proc.job.add(proc.popen)
        proc.state, proc.why, proc.started = "starting", None, time.time()
        self.log("plugins: %s %s started (%s)" % (man.name, man.version, {"node": "Node.js", "html": "web page, in Edge"}.get(
            man.kind, "program")))

    def _kill(self, proc, why):
        proc.state = "stopped"
        if proc.conn:
            proc.conn.close()
            proc.conn = None
        if proc.popen is not None:
            try:
                proc.popen.terminate()
                proc.popen.wait(3)
            except Exception:
                try:
                    proc.popen.kill()
                except Exception:
                    pass
            proc.popen = None
            self.log("plugins: %s stopped (%s)" % (proc.man.name, why))
        self._ended(proc)
        for key in self.keys.values():
            if key.plugin == proc.man.uuid:
                key.appeared = False
                key.rev += 1

    def _ended(self, proc):
        """After a plugin ended: what it started ends too, its log file closes."""
        if proc.job is not None:
            proc.job.end()
            proc.job = None
        if proc.log:
            try:
                proc.log.close()
            except (OSError, ValueError):
                pass
            proc.log = None
        self._vis_dirty = True

    def _watch_apps(self):
        running = _proc_list()
        for proc in self.procs.values():
            if not proc.conn or not proc.man.monitor:
                continue
            for app in proc.man.monitor:
                on = app in running
                if on and app not in proc.apps:
                    proc.apps.add(app)
                    proc.conn.send(json.dumps({"event": "applicationDidLaunch", "payload": {"application": app}}))
                elif not on and app in proc.apps:
                    proc.apps.discard(app)
                    proc.conn.send(json.dumps({"event": "applicationDidTerminate", "payload": {"application": app}}))

    # --- the plugins' messages -------------------------------------------------------------------------------
    def _on_message(self, conn, text):
        try:
            msg = json.loads(text)
        except ValueError:
            return
        if not isinstance(msg, dict):
            return
        ev = msg.get("event")
        if ev == "setImage" and isinstance(msg.get("payload"), dict) and msg["payload"].get("image"):
            # the picture is read before the lock: a first SVG can take a moment (Windows' fonts)
            msg["_pic"] = sdimage.from_data_url(msg["payload"].get("image"), 144)
        with self.lock:
            if conn.who is None:
                self._register(conn, msg)
                return
            kind, ref = conn.who
            if kind == "plugin":
                proc = self.procs.get(ref)
                if proc is None or proc.conn is not conn:
                    conn.close()
                    return
                self._from_plugin(proc, ev, msg)
            else:
                pi = self.pis.get(ref)
                if pi is None or pi["conn"] is not conn:
                    conn.close()
                    return
                self._from_pi(ref, pi, ev, msg)

    def _register(self, conn, msg):
        ev, uuid = msg.get("event"), str(msg.get("uuid") or "")
        if ev == "registerPlugin":
            for proc in self.procs.values():
                if uuid and hmac.compare_digest(uuid.encode("utf-8"), proc.reg.encode("utf-8")) and proc.conn is None:
                    conn.who = ("plugin", proc.man.uuid)
                    proc.conn, proc.state, proc.apps = conn, "running", set()
                    self.log("plugins: %s connected" % proc.man.name)
                    conn.send(json.dumps({"event": "deviceDidConnect", "device": DEVICE, "deviceInfo": {
                        "name": "HandDeck", "size": {"columns": self.cols, "rows": self.rows}, "type": DEVICE_TYPE}}))
                    for key in self.keys.values():
                        if key.plugin == proc.man.uuid and (key.ctx in self.visible or key.staged):
                            self._send_appear(key)
                    self._last_mon = 0.0
                    return
        elif ev == "registerPropertyInspector":
            pi = self.pis.get(uuid)
            if pi is not None and pi["conn"] is None:
                conn.who = ("pi", uuid)
                pi["conn"] = conn
                key = self.keys.get(pi["ctx"])
                if key is not None:
                    if not key.appeared:
                        self._send_appear(key)
                    self._send_key(key, "propertyInspectorDidAppear", payload=False)
                return
        conn.close()                                        # not one of ours

    def _from_plugin(self, proc, ev, msg):
        ctx = msg.get("context")
        key = self.keys.get(ctx) if isinstance(ctx, str) else None
        if key is not None and key.plugin != proc.man.uuid:
            key = None                                      # another plugin's key: not this plugin's to change
        p = msg.get("payload") if isinstance(msg.get("payload"), dict) else {}
        if ev == "setSettings" and key and isinstance(msg.get("payload"), dict):
            st = self.store.key(key.ctx)
            st["settings"], st["plugin"], st["action"] = msg["payload"], key.plugin, key.action
            self.store.touch()
            self._to_pis(key.ctx, {"event": "didReceiveSettings", "action": key.action, "context": key.ctx,
                                   "device": DEVICE, "payload": self._payload(key)})
        elif ev == "getSettings" and key:
            self._send_key(key, "didReceiveSettings", **({"id": msg["id"]} if msg.get("id") else {}))
        elif ev == "setGlobalSettings" and isinstance(msg.get("payload"), dict):
            self.store.set_glob(proc.man.uuid, msg["payload"])
            for pid, pi in self.pis.items():
                k = self.keys.get(pi["ctx"])
                if k and k.plugin == proc.man.uuid and pi["conn"]:
                    pi["conn"].send(json.dumps({"event": "didReceiveGlobalSettings",
                                                "payload": {"settings": msg["payload"]}}))
        elif ev == "getGlobalSettings":
            out = {"event": "didReceiveGlobalSettings", "payload": {"settings": self.store.glob(proc.man.uuid)}}
            if msg.get("id"):
                out["id"] = msg["id"]
            proc.conn.send(json.dumps(out))
        elif ev == "setTitle" and key:
            states = self._states(key, p.get("state"))
            for s in states:
                if p.get("title") is None:
                    key.ptitle.pop(s, None)
                else:
                    key.ptitle[s] = str(p.get("title"))[:80]
            key.rev += 1
        elif ev == "setImage" and key:
            states = self._states(key, p.get("state"))
            pic = msg.get("_pic") if p.get("image") else None
            for s in states:
                if pic is None:
                    key.img.pop(s, None)
                else:
                    key.img[s] = pic
            key.rev += 1
        elif ev == "setState" and key:
            act = self._action(key)
            try:
                s = int(p.get("state"))
            except (TypeError, ValueError):
                return
            if act and 0 <= s < len(act.states):
                self.store.key(key.ctx)["state"] = s
                self.store.touch()
                key.rev += 1
        elif ev in ("showOk", "showAlert") and key:
            key.mark = ("ok" if ev == "showOk" else "alert", time.time() + OK_SECS)
            key.rev += 1
        elif ev == "openUrl":
            self._open_url(proc.man, p.get("url"))
        elif ev == "logMessage":
            if proc.log:
                try:
                    proc.log.write("[logMessage] %s\n" % str(p.get("message"))[:2000])
                    proc.log.flush()
                except (OSError, ValueError):
                    pass
        elif ev == "sendToPropertyInspector" and key:
            self._to_pis(key.ctx, {"event": "sendToPropertyInspector", "action": key.action, "context": key.ctx,
                                   "payload": msg.get("payload")})
        elif ev == "getResources" and key:
            self._send_key(key, "didReceiveResources", **({"id": msg["id"]} if msg.get("id") else {}))
        elif ev in ("setFeedback", "setFeedbackLayout", "setTriggerDescription", "switchToProfile", "setResources"):
            pass                                            # dials, profiles: nothing like them on HandDeck

    def _states(self, key, state):
        act = self._action(key)
        n = len(act.states) if act else 1
        try:
            s = int(state)
            return [s] if 0 <= s < n else []
        except (TypeError, ValueError):
            return list(range(n))

    def _open_url(self, man, url):
        if not isinstance(url, str) or not re.match(r"^https?://", url, re.I) or len(url) > 2000:
            self.log("plugins: %s wanted to open something that isn't a web address: ignored" % man.name)
            return
        self.log("plugins: %s opens a web page (%s)" % (man.name, url.split("?")[0][:120]))
        try:
            import webbrowser
            webbrowser.open(url)
        except Exception:
            pass

    def _to_pis(self, ctx, msg):
        text = json.dumps(msg)
        for pi in self.pis.values():
            if pi["ctx"] == ctx and pi["conn"]:
                pi["conn"].send(text)

    def _from_pi(self, pid, pi, ev, msg):
        key = self.keys.get(pi["ctx"])
        if key is None:
            return
        proc = self.procs.get(key.plugin)
        if ev == "setSettings" and isinstance(msg.get("payload"), dict):
            st = self.store.key(key.ctx)
            st["settings"], st["plugin"], st["action"] = msg["payload"], key.plugin, key.action
            self.store.touch()
            self._send_key(key, "didReceiveSettings")
        elif ev == "getSettings":
            out = {"event": "didReceiveSettings", "action": key.action, "context": key.ctx, "device": DEVICE,
                   "payload": self._payload(key)}
            if msg.get("id"):
                out["id"] = msg["id"]
            pi["conn"].send(json.dumps(out))
        elif ev == "setGlobalSettings" and isinstance(msg.get("payload"), dict):
            self.store.set_glob(key.plugin, msg["payload"])
            if proc and proc.conn:
                proc.conn.send(json.dumps({"event": "didReceiveGlobalSettings", "payload": {"settings": msg["payload"]}}))
        elif ev == "getGlobalSettings":
            out = {"event": "didReceiveGlobalSettings", "payload": {"settings": self.store.glob(key.plugin)}}
            if msg.get("id"):
                out["id"] = msg["id"]
            pi["conn"].send(json.dumps(out))
        elif ev == "sendToPlugin":
            if proc and proc.conn:
                proc.conn.send(json.dumps({"event": "sendToPlugin", "action": key.action, "context": key.ctx,
                                           "payload": msg.get("payload")}))
        elif ev == "openUrl":
            p = msg.get("payload") if isinstance(msg.get("payload"), dict) else {}
            m = self.mans.get(key.plugin)
            if m:
                self._open_url(m, p.get("url"))
        elif ev == "logMessage":
            if proc and proc.log:
                try:
                    p = msg.get("payload") if isinstance(msg.get("payload"), dict) else {}
                    proc.log.write("[settings page] %s\n" % str(p.get("message"))[:2000])
                    proc.log.flush()
                except (OSError, ValueError):
                    pass

    def _on_close(self, conn):
        with self.lock:
            if conn.who is None:
                return
            kind, ref = conn.who
            if kind == "plugin":
                proc = self.procs.get(ref)
                if proc and proc.conn is conn:
                    proc.conn = None
                    for key in self.keys.values():
                        if key.plugin == ref:
                            key.appeared = False
                            key.rev += 1
            else:
                pi = self.pis.pop(ref, None)
                if pi:
                    key = self.keys.get(pi["ctx"])
                    if key is not None:
                        self._send_key(key, "propertyInspectorDidDisappear", payload=False)
                        if not any(p["ctx"] == key.ctx for p in self.pis.values()):
                            if key.staged:
                                self._send_disappear(key)
                                del self.keys[key.ctx]
                            elif key.ctx not in self.visible:
                                self._send_disappear(key)

    # --- what the panel draws --------------------------------------------------------------------------------
    def view(self, ctx, now=None):
        """What a plugin key shows: {pic (RGBA image or None), title, align, color, size, show, mark, note}."""
        now = now or time.time()
        with self.lock:
            key = self.keys.get(ctx)
            if key is None:
                return {"pic": None, "title": "", "note": "NOT SET UP", "mark": None, "show": True,
                        "align": "middle", "color": "#FFFFFF", "size": 12, "bold": False}
            man = self.mans.get(key.plugin)
            act = man.actions.get(key.action) if man else None
            st = int(self.store.key(ctx).get("state") or 0)
            s = act.states[min(st, len(act.states) - 1)] if act else State({})
            pic = key.img.get(st)
            frame = pic.frame_at(now) if pic else None
            if frame is None and key.icon:
                from . import icons
                frame = icons.get(key.icon, 144, (255, 255, 255, 255))
            if frame is None and man and act:
                f = sdimage.find(man.file(s.image)) if s.image else None
                f = f or (sdimage.find(man.file(act.icon)) if act.icon else None)
                p2 = sdimage.load(f, 144) if f else None
                frame = p2.frame_at(now) if p2 else None
            title = key.ptitle.get(st)
            if title is None:
                title = key.title if key.title is not None else s.title
            note = None
            proc = self.procs.get(key.plugin)
            if man is None:
                note = "PLUGIN NOT ADDED"
            elif proc is None or proc.conn is None:
                note = {"starting": "STARTING", "waiting": "STARTING"}.get(proc.state if proc else "", None)
                if proc and proc.state == "failed":
                    note = "NEEDS NODE.JS" if proc.why == "needs Node.js" else "PLUGIN STOPPED"
                elif note is None:
                    note = "STARTING"
            mark = key.mark[0] if key.mark and now <= key.mark[1] else None
            return {"pic": frame, "title": title or "", "align": s.align, "color": s.color, "size": s.size,
                    "bold": s.bold, "show": s.show_title, "mark": mark, "note": note,
                    "pressed": key.down is not None}

    def sig(self, ctxs, now=None):
        """Changes whenever one of these keys would look different (the panel draws again then)."""
        now = now or time.time()
        out = []
        with self.lock:
            for c in ctxs:
                key = self.keys.get(c)
                if key is None:
                    out.append(None)
                    continue
                proc = self.procs.get(key.plugin)
                st = int(self.store.key(c).get("state") or 0)
                pic = key.img.get(st)
                out.append((key.rev, st, bool(proc and proc.conn), proc.state if proc else None,
                            pic.index_at(now) if pic and pic.animated else 0))
        return tuple(out)

    def node_ready(self, ok=True):
        """Node.js arrived: the plugins that waited for it start."""
        if not ok:
            return
        with self.lock:
            for proc in self.procs.values():
                if proc.state == "failed" and proc.why == "needs Node.js":
                    proc.state, proc.why, proc.next_try, proc.stops = "stopped", None, 0.0, []

    def needs_node(self):
        """A plugin HandDeck has runs on Node.js and HandDeck has no Node.js yet."""
        return any(m.kind == "node" and self.node.path(m.node) is None for m in self.mans.values())

    # --- CUSTOMIZE HANDDECK ----------------------------------------------------------------------------------
    def describe(self):
        with self.lock:
            out = []
            for m in self.mans.values():
                d = m.summary()
                proc = self.procs.get(m.uuid)
                d["running"] = bool(proc and proc.conn)
                d["state"] = proc.state if proc else "not used"
                d["why"] = proc.why if proc else None
                d["keys"] = sum(1 for k in self.keys.values() if k.plugin == m.uuid and not k.staged)
                out.append(d)
            bad = [{"folder": k, "why": v} for k, v in self.bad.items()]
        app = []
        ad = app_plugins_dir()
        if ad and os.path.isdir(ad):
            try:
                for n in sorted(os.listdir(ad)):
                    d = os.path.join(ad, n)
                    if n.lower().endswith(".sdplugin") and os.path.isfile(os.path.join(d, "manifest.json")):
                        try:
                            m = Manifest(d)
                        except ValueError:
                            if is_locked(d):              # said, so the player knows why its keys stay grey
                                u = n[:-len(".sdPlugin")]
                                app.append({"uuid": u, "name": pretty(u), "version": "", "author": "", "added": False,
                                            "problem": "locked by the Stream Deck Marketplace: only the Stream Deck "
                                                       "app can run it", "kind": None, "risky": False, "actions": [],
                                            "locked": True})
                            continue
                        if m.uuid.startswith("com.elgato.") and not m.actions:
                            continue
                        app.append({"uuid": m.uuid, "name": m.name, "version": m.version, "author": m.author,
                                    "problem": m.problem(), "added": m.uuid in self.mans, "kind": m.kind,
                                    "risky": m.risky, "actions": sorted(a for a, x in m.actions.items() if x.keypad)})
            except OSError:
                pass
        return {"plugins": out, "bad": bad, "app": app, "node": self.node.status(), "port": self.port}

    def _install_dir(self, src_dir, how):
        """Copies a checked plugin folder in as HandDeck's own. Returns its Manifest."""
        m = Manifest(src_dir)
        os.makedirs(self.dir, exist_ok=True)
        final = os.path.join(self.dir, m.uuid + ".sdPlugin")
        with self.lock:
            proc = self.procs.pop(m.uuid, None)
        if proc:
            self._kill(proc, "a new copy is added")
        tmp = tempfile.mkdtemp(prefix="add-", dir=self.dir)
        try:
            dest = os.path.join(tmp, m.uuid + ".sdPlugin")
            shutil.copytree(src_dir, dest, ignore=shutil.ignore_patterns("logs", "*.log"))
            if os.path.isdir(final):
                shutil.rmtree(final)
            os.replace(dest, final)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.scan()
        m = self.mans.get(m.uuid) or Manifest(final)
        self.log("plugins: %s %s by %s added (%s)%s" % (m.name, m.version, m.author or "?", how,
                                                       "" if not m.problem() else "; it can't run: " + m.problem()))
        with self.lock:
            if any(k.plugin == m.uuid for k in self.keys.values()):
                self.procs[m.uuid] = Proc(m)
        return m

    def install(self, path):
        """A .streamDeckPlugin file (a zip of <uuid>.sdPlugin) -> added. Returns the plugin's summary."""
        from . import iconpacks
        try:
            z = zipfile.ZipFile(path)
        except (OSError, zipfile.BadZipFile):
            raise ValueError("that is not a Stream Deck plugin file (.streamDeckPlugin)")
        with z:
            members = iconpacks._safe_members(z, MAX_PLUGIN, MAX_FILES)
            roots = {parts[0] for _i, parts in members if len(parts) > 1 and parts[0].lower().endswith(".sdplugin")}
            if len(roots) != 1:
                raise ValueError("no plugin (one <name>.sdPlugin folder) in that file")
            root = roots.pop()
            os.makedirs(self.dir, exist_ok=True)
            tmp = tempfile.mkdtemp(prefix="unpack-", dir=self.dir)
            try:
                for info, parts in members:
                    if parts[0] != root:
                        continue
                    target = os.path.join(tmp, *parts)
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    with z.open(info) as src, open(target, "wb") as out:
                        shutil.copyfileobj(src, out, 1 << 20)
                m = self._install_dir(os.path.join(tmp, root), "from a file")
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        return m.summary()

    def import_app(self, uuid):
        """One of the Stream Deck app's plugins copied into HandDeck (the app's own copy is never changed)."""
        ad = app_plugins_dir()
        if not ad or not PLUGIN_ID.match(str(uuid or "")):
            raise ValueError("no such plugin")
        for n in os.listdir(ad):
            d = os.path.join(ad, n)
            if n.lower().endswith(".sdplugin") and os.path.isdir(d):
                try:
                    if Manifest(d).uuid == uuid:
                        return self._install_dir(d, "from the Stream Deck app").summary()
                except ValueError:
                    continue
        raise ValueError("the Stream Deck app has no such plugin")

    def remove(self, uuid):
        if uuid not in self.mans:
            raise ValueError("no such plugin")
        with self.lock:
            proc = self.procs.pop(uuid, None)
        if proc:
            self._kill(proc, "removed")
        shutil.rmtree(self.mans[uuid].dir, ignore_errors=True)
        self.log("plugins: %s removed from HandDeck" % self.mans[uuid].name)
        self.scan()
        return True

    def restart(self, uuid):
        with self.lock:
            proc = self.procs.get(uuid)
            if proc is None:
                return False
            self._kill(proc, "restart")
            proc.stops, proc.next_try, proc.state, proc.why = [], 0.0, "stopped", None
            if uuid in self.mans:
                proc.man = self.mans[uuid]
        return True

    def pi_open(self, ctx, plugin=None, action=None, page=None, col=0, row=0, title=None):
        """CUSTOMIZE HANDDECK opens a key's settings page: (url path of the page, PI id) or an error."""
        self.start()
        with self.lock:
            key = self.keys.get(ctx)
            if key is None:
                if not CTX.match(str(ctx or "")) or plugin not in self.mans:
                    raise ValueError("that key's plugin isn't in HandDeck")
                key = Key(ctx, plugin, action)                  # a key placed in the editor, not saved yet
                key.staged, key.page, key.col, key.row = True, page, int(col or 0), int(row or 0)
                key.title = title if isinstance(title, str) else None
                self.keys[ctx] = key
                if plugin not in self.procs:
                    self.procs[plugin] = Proc(self.mans[plugin])
            man = self.mans.get(key.plugin)
            act = man.actions.get(key.action) if man else None
            if not act or not act.pi:
                raise ValueError("this key has no settings of its own")
            for pid in [p for p, v in self.pis.items() if v["ctx"] == ctx]:
                old = self.pis.pop(pid)
                if old["conn"]:
                    old["conn"].close()
            pid = secrets.token_hex(16).upper()
            self.pis[pid] = {"ctx": ctx, "conn": None, "at": time.time()}
            if self.procs.get(key.plugin) and self.procs[key.plugin].conn and not key.appeared:
                self._send_appear(key)
        return "/plugin/%s/%s?pi=%s" % (key.plugin, act.pi.replace("\\", "/").lstrip("/"), pid), pid

    def pi_bootstrap(self, pid):
        """The script that starts a settings page (what Stream Deck calls connectElgatoStreamDeckSocket)."""
        with self.lock:
            pi = self.pis.get(pid)
            key = self.keys.get(pi["ctx"]) if pi else None
            if key is None or self.port is None:
                return None
            man = self.mans.get(key.plugin)
            info = self._info(man)
            action_info = {"action": key.action, "context": key.ctx, "device": DEVICE, "payload": self._payload(key)}
        args = json.dumps([str(self.port), pid, "registerPropertyInspector", json.dumps(info), json.dumps(action_info)])
        return ("<script>(function(){var a=%s,n=0;function go(){if(typeof window.connectElgatoStreamDeckSocket"
                "==='function'){window.connectElgatoStreamDeckSocket.apply(window,a)}else if(n++<200){setTimeout(go,50)}}"
                "if(document.readyState==='complete'){go()}else{window.addEventListener('load',go)}})();</script>"
                % args.replace("</", "<\\/"))

    def run_bootstrap(self, reg):
        """The script that starts a web-page plugin in Edge (its connectElgatoStreamDeckSocket, as Stream Deck calls it)."""
        with self.lock:
            proc = next((p for p in self.procs.values() if p.man.kind == "html" and
                         hmac.compare_digest(p.reg.encode("utf-8"), str(reg).encode("utf-8"))), None)
            if proc is None or self.port is None:
                return None
            args = json.dumps([str(self.port), proc.reg, "registerPlugin", json.dumps(self._info(proc.man))])
        return ("<script>(function(){var a=%s,n=0;function go(){if(typeof window.connectElgatoStreamDeckSocket"
                "==='function'){window.connectElgatoStreamDeckSocket.apply(window,a)}else if(n++<200){setTimeout(go,50)}}"
                "if(document.readyState==='complete'){go()}else{window.addEventListener('load',go)}})();</script>"
                % args.replace("</", "<\\/"))

    def plugin_file(self, uuid, rel):
        """A file of an added plugin for CUSTOMIZE HANDDECK (pictures, its settings pages): path or None."""
        m = self.mans.get(uuid)
        if m is None or not rel:
            return None
        parts = rel.replace("\\", "/").split("/")
        if any(p in ("", "..", ".") for p in parts) or parts[0].lower() == "logs":
            return None
        p = m.file(rel)
        return p if p and os.path.isfile(p) else None

    def action_icon(self, uuid, action):
        """The picture an action shows in lists (its Icon, else its first state's Image): file path or None."""
        m = self.mans.get(uuid)
        a = m.actions.get(action) if m else None
        if a is None:
            return None
        for base in (a.states[0].image, a.icon, m.icon):
            f = sdimage.find(m.file(base)) if base else None
            if f:
                return f
        return None

    def key_png(self, ctx, px=144):
        """The key's picture now (CUSTOMIZE HANDDECK shows it live): PNG bytes or None."""
        v = self.view(ctx)
        return sdimage.png_bytes(v["pic"]) if v.get("pic") is not None else None


def browser_path():
    """Microsoft Edge (every Windows 10 / 11 has it), for web-page plugins; HANDDECK_BROWSER for the test bench."""
    over = os.environ.get("HANDDECK_BROWSER")
    if over and os.path.isfile(over):
        return over
    try:
        from .customize import edge_path
        return edge_path()
    except Exception:
        return None


def is_plugin_key(btn):
    return isinstance(btn, dict) and btn.get("kind") == "plugin"


def new_ctx():
    return secrets.token_hex(8)
