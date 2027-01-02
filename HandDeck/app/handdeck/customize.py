"""CUSTOMIZE HANDDECK: the key editor in a window on this PC (tray icon > Customize HandDeck...).

The same editor as shogy-hr.com/handdeck/editor, shipped with HandDeck and served only to this PC
(127.0.0.1, with a random key in the window's address). What it changes goes straight into HandDeck:
SAVE TO HANDDECK writes deck.json (Stream Deck shape) or layout.json (HandDeck's own 4 x 4 pages) and the panel
in VR switches at once. Saved profiles live in the profiles folder, your own key pictures in the icons folder
(PNG, made 144 px at most). SETTINGS: the same settings as SET on the panel, in pages (settings.WINDOW_GROUPS), and
SOUND OUTPUT; a change goes to HandDeck's main loop, which uses it as SET does. Nothing goes on the internet.
"""
import base64
import hmac
import io
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

EDITOR_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "editor")
PORTS = (27874, 27875, 27876, 27877, 27878)   # the same port each time when free, so the window keeps its own settings
MAX_BODY = 3 * 1024 * 1024
MAX_ICON = 1024 * 1024
ICON_PX = 144
SLUG = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
TYPES = {".html": "text/html; charset=utf-8", ".json": "application/json", ".png": "image/png",
         ".txt": "text/plain; charset=utf-8", ".ico": "image/x-icon", ".woff2": "font/woff2"}
# a plugin's own files (its pictures and its settings pages)
PLUGIN_TYPES = dict(TYPES, **{".htm": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
                              ".mjs": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
                              ".svg": "image/svg+xml", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif",
                              ".webp": "image/webp", ".woff": "font/woff", ".ttf": "font/ttf", ".otf": "font/otf"})
MAX_UPLOAD = {"plugin": 400 * 1024 * 1024, "pack": 300 * 1024 * 1024, "keypic": 4 * 1024 * 1024}
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")


class _Server(ThreadingHTTPServer):
    # Windows' SO_REUSEADDR lets a second program take a port that is still listening (the window would talk to the
    # wrong one); without it Windows still lets HandDeck take its port again after a restart
    allow_reuse_address = sys.platform != "win32"


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")[:40]
    return s or "my-deck"


def edge_path():
    """Microsoft Edge (on every Windows 10 / 11): it opens the editor as a window of its own (no tabs, no address bar)."""
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")):
        if base:
            p = os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")
            if os.path.exists(p):
                return p
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\msedge.exe") as k:
            p = winreg.QueryValue(k, None)
            return p if p and os.path.exists(p) else None
    except Exception:
        return None


class Customize:
    """The editor's little server and what it does with HandDeck's files. main() reads take_apply() every frame."""

    def __init__(self, home, log, version, current, settings=None, plugins=None):
        self.home, self.log, self.version = home, log, version
        self.current = current            # () -> what HandDeck uses now: {"kind", "name", "data", "source"}
        self.settings = settings          # SETTINGS: .describe() -> {"vr", "pages"}, .devices(), .now(key)
        self.plugins = plugins            # the Stream Deck plugin host (sdplugins.Host), or None
        self.token = secrets.token_urlsafe(24)
        self.server = None
        self.port = None
        self._apply = []
        self._lock = threading.Lock()
        self.profiles_dir = os.path.join(home, "profiles")
        self.icons_dir = os.path.join(home, "icons")

    # --- the window ------------------------------------------------------------------------------
    def url(self):
        return "http://127.0.0.1:%d/?t=%s" % (self.port, self.token)

    def start(self):
        if self.server is not None:
            return True
        for port in PORTS + (0,):
            try:
                self.server = _Server(("127.0.0.1", port), self._handler())
                break
            except OSError:
                self.server = None
        if self.server is None:
            self.log("customize: no port free for the editor window")
            return False
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        if self.plugins is not None:      # a plugin's settings page (shown in this window) may talk to its plugin
            self.plugins.origins.update({"http://127.0.0.1:%d" % self.port, "http://localhost:%d" % self.port})
        threading.Thread(target=self.server.serve_forever, name="customize", daemon=True).start()
        self.log("customize: editor ready on this PC only (127.0.0.1:%d)" % self.port)
        return True

    def open_window(self):
        if not self.start():
            return False
        url = self.url()
        edge = edge_path()
        if edge:
            try:
                flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                subprocess.Popen([edge, "--app=" + url, "--window-size=1400,920", "--no-first-run",
                                  "--no-default-browser-check"], close_fds=True, creationflags=flags)
                self.log("customize: editor window opened (Microsoft Edge)")
                return True
            except OSError as e:
                self.log("customize: Edge didn't start (%r), opening the browser" % e)
        import webbrowser
        webbrowser.open(url)
        self.log("customize: editor opened in the browser")
        return True

    def take_apply(self):
        """What the editor asked HandDeck to do (main thread): ("deck" | "layout", name), ("setting", (key,
        direction)), ("sound_test", None) or None."""
        with self._lock:
            return self._apply.pop(0) if self._apply else None

    def _queue(self, what):
        with self._lock:
            self._apply.append(what)

    # --- SETTINGS --------------------------------------------------------------------------------
    def setting(self, key, value=None, step=None):
        """A setting changed in the window: checked here, used by HandDeck's main loop (as a SET key)."""
        from handdeck import settings as setmod
        if self.settings is None:
            raise ValueError("no settings here")
        key, direction = setmod.window_check(key, value, step, self.settings.devices(), self.settings.now("sound_out"))
        self._queue(("setting", (key, direction)))
        return {"queued": key}

    # --- files -----------------------------------------------------------------------------------
    def icons(self):
        try:
            return sorted("my:" + f[:-4] for f in os.listdir(self.icons_dir)
                          if f.endswith(".png") and SLUG.match(f[:-4]))
        except OSError:
            return []

    def profiles(self):
        out = []
        try:
            names = sorted(os.listdir(self.profiles_dir))
        except OSError:
            return out
        for f in names:
            if not f.endswith(".json") or not SLUG.match(f[:-5]):
                continue
            try:
                with open(os.path.join(self.profiles_dir, f), encoding="utf-8") as fh:
                    p = json.load(fh)
                d = p.get("data") or {}
                pages = len(d.get("pages") or {})
                shape = "%dx%d%s" % (d["cols"], d["rows"], " + %d dials" % d["dials"] if d.get("dials") else "") \
                    if p.get("kind") == "deck" else "HandDeck 4x4"
                out.append({"file": f[:-5], "name": str(p.get("name") or f[:-5])[:60], "kind": p.get("kind"),
                            "shape": shape, "pages": pages, "saved": p.get("saved", "")})
            except (OSError, ValueError, KeyError, TypeError):
                continue
        return out

    def check(self, kind, data):
        """The editor's work checked the way HandDeck reads it: (clean data, works, foreign, pages) or an error."""
        if kind == "deck":
            from . import streamdeck
            d = streamdeck.clean(data)
            if not d:
                raise ValueError("that is not a Stream Deck deck HandDeck can use")
            works, foreign = streamdeck.key_counts(d)
            return d, works, foreign, len(d["pages"])
        if kind == "layout":
            from . import model
            pages = (data or {}).get("pages") if isinstance(data, dict) else None
            if not isinstance(pages, dict):
                raise ValueError("that is not a HandDeck layout")
            own = model.clean_own(data.get("own"))
            # a key may open HandDeck's pages and the own pages of THIS layout (not those HandDeck shows now)
            targets = {p for p in model.HD_PAGES if not model.OWN_ID.match(p)} | {pid for pid, _nm, _k in own}
            out, n = {}, 0
            for name, keys in pages.items():
                if name in model.EDITABLE and isinstance(keys, list):
                    out[name] = [model.key_to_json(model._key_from_json(k, targets)) for k in (keys + [None] * 16)[:16]]
                    n += sum(1 for k in out[name] if k)
            clean = {"version": 1, "name": str(data.get("name") or "My layout")[:60], "pages": out}
            if own:
                clean["own"] = []
                for pid, nm, keys in own:
                    ks = [model.key_to_json(model._key_from_json(k, targets)) for k in keys]
                    clean["own"].append({"id": pid, "name": nm, "keys": ks})
                    n += sum(1 for k in ks if k)
            if data.get("theme"):
                clean["theme"] = str(data["theme"])[:20]
            return clean, n, 0, len(out) + len(own)
        raise ValueError("unknown kind")

    def save(self, kind, name, data, use=True, file=None, new=False):
        clean, works, foreign, pages = self.check(kind, data)
        name = str(name or clean.get("name") or "My deck").strip()[:60]
        clean["name"] = name
        os.makedirs(self.profiles_dir, exist_ok=True)
        if file and SLUG.match(str(file)) and not new:
            base = file                                     # the profile you opened: saved over
        else:
            base = s = slug(name)
            k = 1
            while new and os.path.exists(os.path.join(self.profiles_dir, s + ".json")):
                k += 1
                s = "%s-%d" % (base, k)
            base = s
        prof = {"kind": kind, "name": name, "saved": time.strftime("%Y-%m-%d %H:%M"), "data": clean}
        with open(os.path.join(self.profiles_dir, base + ".json"), "w", encoding="utf-8") as f:
            json.dump(prof, f, indent=1)
        self.log("customize: profile '%s' saved (%s, %d pages)" % (name, kind, pages))
        if use:
            self.use(base)
        return {"file": base, "works": works, "foreign": foreign, "pages": pages}

    def use(self, file):
        if not SLUG.match(str(file)):
            raise ValueError("no such profile")
        with open(os.path.join(self.profiles_dir, file + ".json"), encoding="utf-8") as f:
            prof = json.load(f)
        kind = prof.get("kind")
        clean = self.check(kind, prof.get("data"))[0]
        target = os.path.join(self.home, "deck.json" if kind == "deck" else "layout.json")
        if kind == "deck":
            clean["source"] = "customized: %s" % prof.get("name", file)
        with open(target, "w", encoding="utf-8") as f:
            json.dump(clean, f, indent=1)
        with self._lock:
            self._apply.append((kind, prof.get("name") or file))
        self.log("customize: HandDeck switches to '%s' (%s)" % (prof.get("name", file), kind))
        return {"kind": kind}

    def profile(self, file):
        if not SLUG.match(str(file)):
            raise ValueError("no such profile")
        with open(os.path.join(self.profiles_dir, file + ".json"), encoding="utf-8") as f:
            prof = json.load(f)
        return {"kind": prof.get("kind"), "name": prof.get("name") or file, "data": prof.get("data") or {}}

    def delete(self, file):
        if not SLUG.match(str(file)):
            raise ValueError("no such profile")
        os.remove(os.path.join(self.profiles_dir, file + ".json"))
        self.log("customize: profile file '%s' deleted (in the editor)" % file)
        return {}

    def add_icon(self, name, b64):
        from PIL import Image
        raw = base64.b64decode(str(b64).split(",")[-1], validate=False)
        if len(raw) > MAX_ICON:
            raise ValueError("that picture is too big (1 MB at most)")
        try:
            im = Image.open(io.BytesIO(raw))
            im.load()
        except Exception:
            raise ValueError("that is not a picture HandDeck can read (PNG, JPG)")
        im = im.convert("RGBA")
        im.thumbnail((ICON_PX, ICON_PX), Image.LANCZOS)
        os.makedirs(self.icons_dir, exist_ok=True)
        base = slug(os.path.splitext(str(name or "icon"))[0])[:30]
        k, s = 1, base
        while os.path.exists(os.path.join(self.icons_dir, s + ".png")):
            k += 1
            s = "%s-%d" % (base, k)
        im.save(os.path.join(self.icons_dir, s + ".png"))
        self.log("customize: your picture '%s' added (%dx%d)" % (s, im.width, im.height))
        return {"icon": "my:" + s}

    def state(self):
        return {"version": self.version, "current": self.current(), "profiles": self.profiles(), "icons": self.icons(),
                "plugins_on": self.plugins is not None}

    # --- PLUGINS & ICONS -------------------------------------------------------------------------------------
    def plugin_state(self):
        from . import iconpacks
        out = self.plugins.describe() if self.plugins is not None else {"plugins": [], "bad": [], "app": [], "node": None}
        out["packs"] = iconpacks.packs(self.home)
        out["packs_app"] = bool(iconpacks.app_dir() and os.path.isdir(iconpacks.app_dir()))
        return out

    def upload(self, kind, path, name, title="", tag=""):
        """A file you chose in the window (a plugin or an icon pack), saved to a temporary file: added to HandDeck.
        keypic: the picture of a key of a Stream Deck profile opened in the window (kept in "My Stream Deck keys")."""
        from . import iconpacks
        if kind == "keypic":
            with open(path, "rb") as f:
                ref = iconpacks.keep_picture(self.home, f.read(), name, title, [tag] if tag else [])
            if not ref:
                raise ValueError("that is not a picture HandDeck can show")
            return {"icon": ref}
        if kind == "pack":
            pid = iconpacks.import_file(self.home, path, self.log)
            return {"pack": pid}
        if self.plugins is None:
            raise ValueError("plugins are off")
        summ = self.plugins.install(path)
        self._node_if_needed(summ)
        return {"plugin": summ}

    def plugin_api(self, what, body):
        """The window's PLUGINS & ICONS requests (POST /api/<what>)."""
        from . import iconpacks
        pl = self.plugins
        if what == "plugins":
            return self.plugin_state()
        if what == "pack":
            return {"pack_icons": iconpacks.icons(self.home, body.get("id"))}
        if what == "pack_license":
            return {"text": iconpacks.license_text(self.home, body.get("id")) or "This icon pack has no licence file."}
        if what == "pack_remove":
            iconpacks.remove(self.home, body.get("id"), self.log)
            return self.plugin_state()
        if pl is None:
            raise ValueError("plugins are off")
        if what == "plugin_import":
            summ = pl.import_app(body.get("uuid"))
            self._node_if_needed(summ)
            self._queue(("plugins", summ.get("uuid")))   # grey keys of that plugin work now: the pages are read again
            return dict(self.plugin_state(), plugin=summ)
        if what == "plugins_import":                     # "Use these plugins in HandDeck" (a Stream Deck profile's)
            done, errors = [], []
            for uuid in (body.get("uuids") or [])[:40]:
                try:
                    summ = pl.import_app(uuid)
                    self._node_if_needed(summ)
                    done.append(summ.get("uuid"))
                except ValueError as e:
                    errors.append("%s: %s" % (uuid, e))
            if done:
                self._queue(("plugins", ",".join(done)))
            return dict(self.plugin_state(), added=done, errors=errors)
        if what == "plugin_remove":
            pl.remove(body.get("uuid"))
            self._queue(("plugins", body.get("uuid")))
            return self.plugin_state()
        if what == "plugin_restart":
            pl.restart(body.get("uuid"))
            return self.plugin_state()
        if what == "node":
            pl.node.fetch(str(body.get("major") or "24"), done=pl.node_ready)
            return self.plugin_state()
        if what == "pi":
            url, _pid = pl.pi_open(body.get("ctx"), body.get("plugin"), body.get("action"), body.get("page"),
                                   body.get("col") or 0, body.get("row") or 0, body.get("title"))
            return {"url": url}
        raise ValueError("unknown")

    def _node_if_needed(self, summ):
        if summ.get("kind") == "node" and self.plugins.node.path(summ.get("node")) is None:
            self.plugins.node.fetch(summ.get("node") or "24", done=self.plugins.node_ready)

    # --- the server ------------------------------------------------------------------------------
    def _handler(self):
        cz = self

        class H(BaseHTTPRequestHandler):
            server_version = "HandDeck"

            def log_message(self, *a):
                pass

            def _host_ok(self):
                # only this PC, by its own address (a web page can't reach it through a name that points here)
                return self.headers.get("Host", "") in ("127.0.0.1:%d" % cz.port, "localhost:%d" % cz.port)

            def _send(self, code, body, ctype="application/json", cache=False, extra=None):
                if isinstance(body, (dict, list)):
                    body = json.dumps(body).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "max-age=3600" if cache else "no-store")
                for k, v in (extra or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def _file(self, path):
                ext = os.path.splitext(path)[1].lower()
                if ext not in TYPES or not os.path.isfile(path):
                    return self._send(404, {"ok": False, "error": "not found"})
                with open(path, "rb") as f:
                    data = f.read()
                self._send(200, data, TYPES[ext], cache=ext in (".png", ".woff2"))

            def do_GET(self):
                if not self._host_ok():
                    return self._send(403, {"ok": False, "error": "this PC only"})
                path = self.path.split("?", 1)[0]
                if path.startswith("/api/"):
                    if not self._authed():
                        return self._send(403, {"ok": False, "error": "no key"})
                    if path == "/api/state":
                        return self._send(200, dict(cz.state(), ok=True))
                    if path == "/api/settings" and cz.settings is not None:
                        return self._send(200, dict(cz.settings.describe(), ok=True))
                    return self._send(404, {"ok": False, "error": "unknown"})
                if path in ("/", "/index.html"):
                    return self._file(os.path.join(EDITOR_DIR, "index.html"))
                m = re.match(r"^/myicons/([a-z0-9][a-z0-9_-]{0,39})\.png$", path)
                if m:
                    return self._file(os.path.join(cz.icons_dir, m.group(1) + ".png"))
                if path.startswith(("/plugin/", "/plugin-icon/", "/plugin-key/", "/pack/", "/pack-icon/")):
                    return self._plugin_get(path, self.path.split("?", 1)[1] if "?" in self.path else "")
                m = re.match(r"^/(icons/[A-Za-z0-9_]{1,60}\.png|catalog\.json|decks\.json|LICENSE-CIG-Developer-Terms\.txt)$", path)
                if m:
                    return self._file(os.path.join(EDITOR_DIR, *m.group(1).split("/")))
                if path == "/favicon.ico":
                    return self._file(os.path.join(cz.home, "handdeck.ico"))
                if path.startswith("/assets/fonts/") or path == "/favicon-32.png":
                    return self._send(204, b"", "text/plain")       # the website's fonts: Windows' own font is used
                return self._send(404, {"ok": False, "error": "not found"})

            def _png(self, data):
                if data is None:
                    return self._send(404, {"ok": False, "error": "not found"})
                self._send(200, data, "image/png")

            def _plugin_get(self, path, query):
                from urllib.parse import unquote, parse_qs
                from . import iconpacks, sdimage
                pl = cz.plugins
                m = re.match(r"^/plugin/([^/]+)/(.+)$", path)
                if m and pl is not None:
                    uuid, rel = unquote(m.group(1)), unquote(m.group(2))
                    f = pl.plugin_file(uuid, rel) if ID.match(uuid) else None
                    ext = os.path.splitext(f or "")[1].lower()
                    if not f or ext not in PLUGIN_TYPES:
                        return self._send(404, {"ok": False, "error": "not found"})
                    with open(f, "rb") as fh:
                        data = fh.read()
                    extra = {}
                    if ext in (".html", ".htm"):
                        extra["Content-Security-Policy"] = "frame-ancestors 'self'"
                        qs = parse_qs(query)
                        pid = (qs.get("pi") or [""])[0]
                        run = (qs.get("run") or [""])[0]
                        boot = pl.pi_bootstrap(pid) if re.match(r"^[0-9A-F]{32}$", pid) else \
                            pl.run_bootstrap(run) if re.match(r"^[0-9A-F]{32}$", run) else None
                        if boot:
                            text = data.decode("utf-8", "replace")
                            i = text.lower().rfind("</body>")
                            text = text[:i] + boot + text[i:] if i >= 0 else text + boot
                            data = text.encode("utf-8")
                    return self._send(200, data, PLUGIN_TYPES[ext], cache=False, extra=extra)
                m = re.match(r"^/plugin-icon/([^/]+)/([^/]+)\.png$", path)
                if m and pl is not None:
                    f = pl.action_icon(unquote(m.group(1)), unquote(m.group(2)))
                    pic = sdimage.load(f, 72) if f else None
                    return self._png(sdimage.png_bytes(pic.frames[0]) if pic else None)
                m = re.match(r"^/plugin-key/([A-Za-z0-9_~.-]{4,80})\.png$", path)
                if m and pl is not None:
                    from . import panel
                    im = panel.plugin_key_picture(m.group(1))
                    return self._png(sdimage.png_bytes(im) if im is not None else None)
                m = re.match(r"^/pack/([^/]+)/(.+)$", path)
                if m:
                    ref = "pack:%s/%s" % (unquote(m.group(1)), unquote(m.group(2)))
                    f = iconpacks.resolve(cz.home, ref)
                    if not f:
                        return self._send(404, {"ok": False, "error": "not found"})
                    ext = os.path.splitext(f)[1].lower()
                    if ext == ".svg":                                 # drawn here: an SVG never runs in this window
                        pic = sdimage.load(f, 144)
                        return self._png(sdimage.png_bytes(pic.frames[0]) if pic else None)
                    if ext not in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
                        return self._send(404, {"ok": False, "error": "not found"})
                    with open(f, "rb") as fh:
                        return self._send(200, fh.read(), PLUGIN_TYPES[ext], cache=True)
                m = re.match(r"^/pack-icon/([^/]+)\.png$", path)
                if m:
                    f = iconpacks.pack_icon(cz.home, unquote(m.group(1)))
                    pic = sdimage.load(f, 72) if f else None
                    return self._png(sdimage.png_bytes(pic.frames[0]) if pic else None)
                return self._send(404, {"ok": False, "error": "not found"})

            def _upload(self, query):
                """A plugin or icon pack file from the window (its bytes as the body): added to HandDeck."""
                from urllib.parse import parse_qs
                import tempfile
                q = parse_qs(query)
                kind = (q.get("kind") or [""])[0]
                name = (q.get("name") or ["file"])[0][:120]
                title = (q.get("title") or [""])[0][:60]
                tag = (q.get("tag") or [""])[0][:60]
                n = int(self.headers.get("Content-Length") or 0)
                if kind not in MAX_UPLOAD:
                    return self._send(400, {"ok": False, "error": "unknown kind"})
                if n <= 0 or n > MAX_UPLOAD[kind]:
                    return self._send(413, {"ok": False, "error": "that file is too big"})
                fd, tmp = tempfile.mkstemp(prefix="upload-", suffix=".zip")
                try:
                    with os.fdopen(fd, "wb") as out:
                        left = n
                        while left > 0:
                            b = self.rfile.read(min(left, 1 << 20))
                            if not b:
                                break
                            out.write(b)
                            left -= len(b)
                    out_ = cz.upload(kind, tmp, name, title, tag)
                except (ValueError, OSError, KeyError) as e:
                    return self._send(400, {"ok": False, "error": str(e)[:300]})
                finally:
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
                return self._send(200, dict(out_, ok=True, **(cz.plugin_state() if kind != "keypic" else {})))

            def _authed(self):
                t = self.headers.get("X-HandDeck-Token", "")
                return bool(t) and hmac.compare_digest(t, cz.token)

            def do_POST(self):
                if not self._host_ok() or not self._authed():
                    return self._send(403, {"ok": False, "error": "this PC only"})
                if self.path.split("?", 1)[0] == "/api/upload":
                    return self._upload(self.path.split("?", 1)[1] if "?" in self.path else "")
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > MAX_BODY:
                    return self._send(413, {"ok": False, "error": "too big"})
                try:
                    body = json.loads(self.rfile.read(n).decode("utf-8"))
                except ValueError:
                    return self._send(400, {"ok": False, "error": "not JSON"})
                path = self.path.split("?", 1)[0]
                try:
                    if path == "/api/save":
                        out = cz.save(body.get("kind"), body.get("name"), body.get("data"), bool(body.get("use", True)),
                                      body.get("file"), bool(body.get("new")))
                    elif path == "/api/profile":
                        out = cz.profile(body.get("file"))
                    elif path == "/api/use":
                        out = cz.use(body.get("file"))
                    elif path == "/api/delete":
                        out = cz.delete(body.get("file"))
                    elif path == "/api/icon":
                        out = cz.add_icon(body.get("name"), body.get("png"))
                    elif path == "/api/setting":
                        out = cz.setting(body.get("key"), body.get("value"), body.get("step"))
                    elif path == "/api/sound_test":
                        cz._queue(("sound_test", None))
                        out = {"queued": "sound_test"}
                    elif path.startswith("/api/plugin") or path.startswith("/api/pack") or path in ("/api/node", "/api/pi"):
                        out = cz.plugin_api(path[5:], body)
                    else:
                        return self._send(404, {"ok": False, "error": "unknown"})
                except (ValueError, OSError, KeyError, TypeError) as e:
                    return self._send(400, {"ok": False, "error": str(e)[:200]})
                return self._send(200, dict(out, ok=True, profiles=cz.profiles(), icons=cz.icons()))

        return H
