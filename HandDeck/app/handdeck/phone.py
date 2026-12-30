"""The panel on a phone or a tablet, in its web browser (SET > PHONE / TABLET: ON, then scan the code).

HandDeck serves one small page in your home network only: it answers private addresses (192.168.x.x, 10.x.x.x,
172.16-31.x.x) and nothing from the internet. A phone gets in only with the secret code from the QR code: the page
hands it over once and keeps a cookie instead (the code itself is never in an address the phone asks for);
NEW PHONE CODE locks every phone out. The page shows the panel picture as it is now and sends where you touch, nothing else.
Windows asks once whether HandDeck may use the network: allow it on private networks.
"""
import hashlib
import hmac
import io
import ipaddress
import json
import os
import queue
import re
import secrets
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8642
CODE_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"     # no 0/O, 1/I: easy to type from the screen
PAGE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "phone", "index.html")


class _Server(ThreadingHTTPServer):
    # Windows' SO_REUSEADDR lets a second program take a port that is still listening; without it Windows still
    # lets HandDeck take its port again after a restart
    allow_reuse_address = sys.platform != "win32"


def new_code():
    return "".join(secrets.choice(CODE_CHARS) for _ in range(8))


def token_for(code):
    """The cookie a paired phone keeps: made from the code, so NEW PHONE CODE turns every old one away."""
    return hmac.new(code.encode(), b"handdeck-phone", hashlib.sha256).hexdigest()[:40]


def private(ip):
    try:
        a = ipaddress.ip_address(ip.split("%")[0])
    except ValueError:
        return False
    if a.version == 6 and a.ipv4_mapped:
        a = a.ipv4_mapped
    return a.is_private or a.is_loopback or a.is_link_local


def lan_address():
    """This PC's address in the home network (the one the phone reaches)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.168.0.1", 9))            # no packet is sent: only picks the network card for that route
        ip = s.getsockname()[0]
    except OSError:
        ip = ""
    finally:
        s.close()
    if not ip or ip.startswith("127."):
        try:
            ip = socket.gethostbyname(socket.gethostname())
        except OSError:
            ip = "127.0.0.1"
    return ip


def qr_svg(text, px=8):
    """The code as an SVG picture (for the page on the PC that shows it)."""
    from qrcodegen import QrCode
    qr = QrCode.encode_text(text, QrCode.Ecc.MEDIUM)
    n, b = qr.get_size(), 4
    parts = []
    for y in range(n):
        for x in range(n):
            if qr.get_module(x, y):
                parts.append("M%d,%dh1v1h-1z" % (x + b, y + b))
    s = n + 2 * b
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 %d %d" width="%d" height="%d" shape-rendering="crispEdges">'
            '<rect width="100%%" height="100%%" fill="#fff"/><path d="%s" fill="#000"/></svg>' % (s, s, s * px, s * px, " ".join(parts)))


_QR = {}


def qr_image(text, size):
    """The code as a picture (for the panel itself): black on white, size x size pixels."""
    if (text, size) in _QR:
        return _QR[(text, size)]
    from PIL import Image
    from qrcodegen import QrCode
    qr = QrCode.encode_text(text, QrCode.Ecc.MEDIUM)
    n, b = qr.get_size(), 4
    img = Image.new("L", (n + 2 * b, n + 2 * b), 255)
    px = img.load()
    for y in range(n):
        for x in range(n):
            if qr.get_module(x, y):
                px[x + b, y + b] = 0
    out = img.resize((size, size), Image.NEAREST).convert("RGBA")
    _QR.clear()
    _QR[(text, size)] = out
    return out


class Phone:
    """The server. picture(img) gives it the newest panel picture; events() -> [("down"|"move"|"up"|"leave", x, y)]
    in panel picture pixels; clients() -> how many phones are watching now."""

    def __init__(self, log, code, port=PORT, version=""):
        self.log, self.code, self.port, self.version = log, code, port, version
        self.q = queue.Queue()
        self.cond = threading.Condition()
        self.sig = 0
        self._pic = None                  # (sig, PIL image)
        self._png = (None, b"")           # (sig, PNG bytes), made when a phone asks
        self._watchers = 0
        self._fails = {}                  # ip -> (wrong codes, since)
        self._srv = None
        self._starting = False
        self.address = ""
        self.error = ""
        self.paired_at = 0.0
        self.pairs = 0                    # phones paired with the code (each one closes the code on the panel)
        self._conns = []                  # when phones (re)connected, the last minute: to see a link that keeps dropping
        self._drop_logged = 0.0

    @property
    def url(self):
        return "http://%s:%d/" % (self.address, self.port) if self.address else ""

    def pair_url(self):
        return (self.url + "#" + self.code) if self.url else ""

    def clients(self):
        return self._watchers

    def start(self):
        """Opens the server in the background (a HandDeck that is closing may hold the port a few seconds)."""
        if self._srv or self._starting:
            return True
        self._starting, self.error = True, ""
        threading.Thread(target=self._open, name="phone start", daemon=True).start()
        return True

    def _open(self):
        phone = self

        class H(Handler):
            app = phone
        last = None
        for _ in range(30):
            try:
                srv = _Server(("0.0.0.0", self.port), H)
                break
            except OSError as e:
                last = e
                time.sleep(0.5)
        else:
            self._starting = False
            self.error = "port %d is taken" % self.port
            self.log("phone: can't listen on port %d (%r)" % (self.port, last))
            return
        srv.daemon_threads = True
        self.address = lan_address()
        self._srv, self._starting = srv, False
        threading.Thread(target=srv.serve_forever, name="phone", daemon=True).start()
        self.log("phone: open at %s (home network only, with the code)" % self.url)

    def stop(self):
        if self._srv:
            srv, self._srv = self._srv, None
            threading.Thread(target=lambda: (srv.shutdown(), srv.server_close()), daemon=True).start()
            with self.cond:
                self.cond.notify_all()
            self.log("phone: closed")

    def new_code(self, code):
        self.code = code
        with self.cond:
            self.cond.notify_all()         # watching phones drop out and must pair again

    def picture(self, img):
        with self.cond:
            self.sig += 1
            self._pic = (self.sig, img)
            self.cond.notify_all()

    def png(self):
        pic = self._pic
        if pic is None:
            return None, b""
        if self._png[0] != pic[0]:
            buf = io.BytesIO()
            pic[1].save(buf, "PNG", compress_level=1)
            self._png = (pic[0], buf.getvalue())
        return self._png

    def events(self):
        out = []
        while True:
            try:
                out.append(self.q.get_nowait())
            except queue.Empty:
                return out


class Handler(BaseHTTPRequestHandler):
    app = None
    server_version = "HandDeck"
    sys_version = ""

    def log_message(self, fmt, *args):     # the log stays readable: HandDeck writes what matters itself
        pass

    def _ok_host(self):
        """Only a plain address (or localhost) in the Host header: a web page elsewhere can't reach HandDeck by name."""
        h = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]")
        if h == "localhost":
            return True
        try:
            ipaddress.ip_address(h)
            return True
        except ValueError:
            return False

    def _allowed(self):
        if not private(self.client_address[0]) or not self._ok_host():
            self._send(403, "text/plain", b"HandDeck answers only in your home network.")
            return False
        return True

    def _paired(self):
        c = self.headers.get("Cookie") or ""
        m = re.search(r"(?:^|;\s*)hd=([0-9a-f]{40})", c)
        return bool(m) and hmac.compare_digest(m.group(1), token_for(self.app.code))

    def _send(self, code, ctype, body, extra=()):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in extra:
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        if not self._allowed():
            return
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            try:
                with open(PAGE, "rb") as f:
                    page = f.read()
            except OSError:
                page = b"<!DOCTYPE html><title>HandDeck</title><p>The phone page is missing: reinstall HandDeck.</p>"
            self._send(200, "text/html; charset=utf-8", page, (
                ("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                 "script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'"),))
            return
        if path == "/manifest.json":
            m = {"name": "HandDeck", "short_name": "HandDeck", "start_url": "/", "display": "standalone",
                 "orientation": "any", "background_color": "#071413", "theme_color": "#071413",
                 "icons": [{"src": "/icon.png", "sizes": "256x256", "type": "image/png"}]}
            self._send(200, "application/manifest+json", json.dumps(m).encode())
            return
        if path in ("/icon.png", "/awake.webm", "/awake.mp4"):
            # awake.*: a silent second of black, played over and over while the panel is open: the phone's screen
            # stays on (the browser's own wake lock needs https, which a home-network address doesn't have)
            name = path[1:]
            ctype = {"png": "image/png", "webm": "video/webm", "mp4": "video/mp4"}[name.rsplit(".", 1)[1]]
            p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "phone", name)
            try:
                with open(p, "rb") as f:
                    self._send(200, ctype, f.read(), (("Cache-Control", "max-age=86400"),))
            except OSError:
                self._send(404, "text/plain", b"")
            return
        if path == "/status":
            # v: HandDeck's version; the page loads itself again when it changed (an update brings a new page)
            self._send(200, "application/json", json.dumps({"paired": self._paired(), "v": self.app.version}).encode())
            return
        if path == "/connect":                 # the QR code page: only for this PC itself (the tray icon opens it)
            if ipaddress.ip_address(self.client_address[0].split("%")[0]).is_loopback:
                self._send(200, "text/html; charset=utf-8", connect_page(self.app, self.app.version).encode("utf-8"))
            else:
                self._send(403, "text/plain", b"")
            return
        if not self._paired():
            self._send(401, "text/plain", b"Scan the code in HandDeck first (SET > PHONE / TABLET).")
            return
        if path == "/panel.png":
            sig, data = self.app.png()
            if not data:
                self._send(503, "text/plain", b"no picture yet")
                return
            self._send(200, "image/png", data, (("X-Sig", str(sig)),))
            return
        if path == "/events":
            self._events()
            return
        self._send(404, "text/plain", b"")

    def _events(self):
        """Server-sent events: 'pic <n>,<w>,<h>' each time the panel changes, and 'beat' every 10 s while it doesn't
        (1.0.0 sent a comment line, which the phone's browser never reports: a panel that stood still 35 s looked
        like a lost link, and the phone showed RECONNECTING)."""
        app = self.app
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        code = app.code
        ip = self.client_address[0]
        now = time.time()
        app._watchers += 1
        if app._watchers == 1 or now - app.paired_at > 5:
            app.log("phone: a phone is watching (%s)" % ip)
        app.paired_at = now
        app._conns = [t for t in app._conns if now - t < 60] + [now]
        if len(app._conns) >= 6 and now - app._drop_logged > 60:
            app._drop_logged = now
            app.log("phone: the link to %s dropped %d times in a minute (weak Wi-Fi, or the phone saves power)"
                    % (ip, len(app._conns) - 1))
        seen = -1
        why = "the phone went away"
        try:
            self.wfile.write(b"retry: 1000\n\n")            # the browser tries again after a second, not three
            while app._srv is not None and app.code == code:
                with app.cond:
                    if app.sig == seen:
                        app.cond.wait(10)
                    pic = app._pic
                if app._srv is None:
                    why = "phone connection turned off"
                    break
                if app.code != code:
                    why = "new phone code"
                    break
                if pic and pic[0] != seen:
                    seen = pic[0]
                    w, h = pic[1].size
                    self.wfile.write(("event: pic\ndata: %d,%d,%d\n\n" % (seen, w, h)).encode())
                else:
                    self.wfile.write(b"event: beat\ndata: 1\n\n")
                self.wfile.flush()
        except (OSError, ValueError):
            pass
        finally:
            app._watchers = max(0, app._watchers - 1)
            dur = time.time() - now
            if dur > 30 and time.time() - app._drop_logged > 10:
                app._drop_logged = time.time()
                app.log("phone: %s stopped watching after %d s (%s)" % (ip, dur, why))

    def _raw_body(self, limit=4096):
        """What the request sent, read whole even when it isn't used: closing with it unread makes Windows reset the
        connection, and the phone never gets the answer. None when there is nothing (or too much: not read)."""
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = 0
        if n <= 0:
            return None
        if n > limit:
            self.close_connection = True
            return None
        return self.rfile.read(n)

    @staticmethod
    def _json(raw):
        try:
            return json.loads(raw.decode("utf-8")) if raw else None
        except (ValueError, UnicodeDecodeError):
            return None

    def do_POST(self):
        raw = self._raw_body()
        if not self._allowed():
            return
        path = self.path.split("?", 1)[0]
        app = self.app
        if path == "/pair":
            ip = self.client_address[0]
            n, since = app._fails.get(ip, (0, time.time()))
            if n >= 10 and time.time() - since < 600:
                self._send(429, "text/plain", b"Too many wrong codes: wait 10 minutes.")
                return
            d = self._json(raw)
            d = d if isinstance(d, dict) else {}
            code = str(d.get("code", "")).strip().upper().replace("-", "")
            if code and hmac.compare_digest(code, app.code):
                app._fails.pop(ip, None)
                app.pairs += 1
                app.log("phone: a phone paired (%s)" % ip)
                self._send(200, "application/json", b'{"ok":true}', (
                    ("Set-Cookie", "hd=%s; Path=/; Max-Age=31536000; HttpOnly; SameSite=Strict" % token_for(app.code)),))
            else:
                app._fails[ip] = (n + 1, since if n else time.time())
                time.sleep(1.0)                    # wrong codes come slowly
                self._send(403, "application/json", b'{"ok":false}')
            return
        if not self._paired():
            self._send(401, "text/plain", b"")
            return
        if path == "/touch":
            d = self._json(raw)
            pic = app._pic
            if not isinstance(d, dict) or pic is None:
                self._send(400, "text/plain", b"")
                return
            kind = d.get("k")
            try:
                x, y = float(d.get("x", 0)), float(d.get("y", 0))
            except (TypeError, ValueError):
                self._send(400, "text/plain", b"")
                return
            if kind in ("down", "move", "up", "leave") and -0.1 <= x <= 1.1 and -0.1 <= y <= 1.1:
                w, h = pic[1].size
                app.q.put((kind, x * w, y * h))
            self._send(204, "text/plain", b"")
            return
        self._send(404, "text/plain", b"")

    do_HEAD = do_GET


def connect_page(phone, version):
    """The page the tray icon opens on this PC: the QR code to scan, the address and the code to type."""
    if not phone.url:
        return "<!DOCTYPE html><meta charset=utf-8><title>HandDeck</title><p>The phone connection is off.</p>"
    svg = qr_svg(phone.pair_url(), 8)
    code = phone.code[:4] + "-" + phone.code[4:]
    return """<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>HandDeck: connect a phone</title>
<style>body{margin:0;background:#071413;color:#d5ece8;font:18px/1.5 Segoe UI,system-ui,sans-serif;display:flex;
justify-content:center}main{max-width:720px;padding:32px 24px}h1{font-size:28px;letter-spacing:.06em;margin:0 0 6px}
.qr{background:#fff;padding:12px;border-radius:10px;display:inline-block;margin:16px 0}code{font-size:22px;color:#e2cf78;
white-space:nowrap}
p{color:#b9d6d1}small{color:#7fa7a2}</style></head><body><main><h1>HANDDECK ON YOUR PHONE</h1>
<p>Scan this with the phone's camera (same Wi-Fi as this PC). The panel opens in the phone's browser.</p>
<div class="qr">%s</div>
<p>Or open <code>%s</code> on the phone and type the code <code>%s</code>.</p>
<p><small>HandDeck %s answers only in your home network, and only a phone with this code. SET &gt; NEW PHONE CODE
(hold) locks every phone out. If the phone can't reach it, allow HandDeck (%s) in the Windows firewall on
private networks, and check that Windows treats this network as private.</small></p></main></body></html>""" % (
        svg, phone.url, code, version, "HandDeck.exe" if os.path.basename(sys.executable).lower() == "handdeck.exe"
        else "Python")
