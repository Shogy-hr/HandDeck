"""Just enough of a WebSocket server (RFC 6455) for the Stream Deck plugins HandDeck runs, and their settings pages.

Text messages only (JSON); pings are answered; a message may come in parts. No compression is offered, so a client
(Node's "ws", a browser) talks plainly. The server listens on this PC only (127.0.0.1). Who may stay connected is
decided by the plugin host: a connection that doesn't register with a key HandDeck gave out is closed.
"""
import base64
import collections
import hashlib
import socket
import struct
import threading

GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MSG = 16 * 1024 * 1024           # one message (a plugin's picture, base64): a few hundred kB at most in practice
MAX_BACKLOG = 32 * 1024 * 1024       # what waits to be sent to a client that doesn't read: more, and it is closed


class Closed(Exception):
    pass


class Conn:
    def __init__(self, sock, origin):
        self.sock = sock
        self.origin = origin
        self._send_lock = threading.Lock()
        self.closed = False
        self.who = None                  # set by the host once the connection registered
        # what goes out waits here and a thread of the connection's own sends it: a client that doesn't read
        # never holds up HandDeck (the panel, the plugin host)
        self._out = collections.deque()
        self._out_bytes = 0
        self._out_cv = threading.Condition()
        self._writer = None

    def _read(self, n):
        buf = b""
        while len(buf) < n:
            chunk = self.sock.recv(n - len(buf))
            if not chunk:
                raise Closed()
            buf += chunk
        return buf

    def _frame(self, op, data):
        n = len(data)
        hdr = bytes([0x80 | op])
        if n < 126:
            hdr += bytes([n])
        elif n < 65536:
            hdr += bytes([126]) + struct.pack(">H", n)
        else:
            hdr += bytes([127]) + struct.pack(">Q", n)
        with self._send_lock:
            self.sock.sendall(hdr + data)

    def send(self, text):
        """One text message, queued (it never waits for the client); False when the connection is gone."""
        if self.closed:
            return False
        data = text.encode("utf-8") if isinstance(text, str) else text
        with self._out_cv:
            if self._out_bytes + len(data) > MAX_BACKLOG:
                over = True
            else:
                over = False
                self._out.append(data)
                self._out_bytes += len(data)
                if self._writer is None:
                    self._writer = threading.Thread(target=self._write, name="plugins-ws-out", daemon=True)
                    self._writer.start()
                self._out_cv.notify()
        if over:
            self.close()                                        # it doesn't read what it gets: not a working client
            return False
        return True

    def _write(self):
        while True:
            with self._out_cv:
                while not self._out and not self.closed:
                    self._out_cv.wait(1.0)
                if self.closed:
                    return
                data = self._out.popleft()
                self._out_bytes -= len(data)
            try:
                self._frame(0x1, data)
            except OSError:
                self.close()
                return

    def recv(self):
        """The next text message (str), or None when the connection closed."""
        parts, total = [], 0
        try:
            while True:
                b0, b1 = self._read(2)
                fin, op = b0 & 0x80, b0 & 0x0F
                masked, n = b1 & 0x80, b1 & 0x7F
                if n == 126:
                    n = struct.unpack(">H", self._read(2))[0]
                elif n == 127:
                    n = struct.unpack(">Q", self._read(8))[0]
                if n > MAX_MSG or total + n > MAX_MSG:
                    raise Closed()
                mask = self._read(4) if masked else None
                data = self._read(n) if n else b""
                if mask:
                    data = bytes(b ^ mask[i % 4] for i, b in enumerate(data)) if n < 4096 else _unmask(data, mask)
                if op == 0x8:                                  # close: answer it and stop
                    try:
                        self._frame(0x8, data[:2] if len(data) >= 2 else b"")
                    except OSError:
                        pass
                    raise Closed()
                if op == 0x9:                                  # ping -> pong
                    self._frame(0xA, data)
                    continue
                if op == 0xA:
                    continue
                if op in (0x1, 0x2, 0x0):
                    parts.append(data)
                    total += n
                    if fin:
                        return b"".join(parts).decode("utf-8", "replace")
                    continue
                raise Closed()                                 # an op code no client of ours sends
        except (Closed, OSError, ValueError):
            self.close()
            return None

    def close(self):
        if self.closed:
            return
        self.closed = True
        with self._out_cv:
            self._out.clear()
            self._out_bytes = 0
            self._out_cv.notify_all()
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


def _unmask(data, mask):
    # XOR a long message 8 bytes at a time (fast enough for a picture of a few hundred kB)
    n = len(data)
    m8 = int.from_bytes(mask * 2, "little")
    whole = n // 8 * 8
    out = bytearray(n)
    mv = memoryview(data)
    for i in range(0, whole, 8):
        out[i:i + 8] = (int.from_bytes(mv[i:i + 8], "little") ^ m8).to_bytes(8, "little")
    for i in range(whole, n):
        out[i] = data[i] ^ mask[i % 4]
    return bytes(out)


class Server:
    """serve(on_message, on_close, origin_ok): on_message(conn, text), on_close(conn) run on the connection's thread.
    origin_ok(origin or None) -> may this client connect (a web page elsewhere must not)."""

    def __init__(self, on_message, on_close, origin_ok, log=print):
        self.on_message, self.on_close, self.origin_ok, self.log = on_message, on_close, origin_ok, log
        self.sock = None
        self.port = None
        self._stop = False
        self.conns = set()
        self._lock = threading.Lock()

    def start(self, port=0):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)   # Windows: no other program on our port
        s.bind(("127.0.0.1", port))
        s.listen(16)
        self.sock = s
        self.port = s.getsockname()[1]
        threading.Thread(target=self._accept, name="plugins-ws", daemon=True).start()
        return self.port

    def _accept(self):
        while not self._stop:
            try:
                c, _addr = self.sock.accept()
            except OSError:
                if self._stop:
                    return
                continue
            threading.Thread(target=self._serve, args=(c,), name="plugins-ws-conn", daemon=True).start()

    def _handshake(self, c):
        c.settimeout(10)
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = c.recv(4096)
            if not chunk:
                return None
            data += chunk
            if len(data) > 16384:
                return None
        head = data.split(b"\r\n\r\n", 1)[0].decode("latin-1")
        lines = head.split("\r\n")
        if not lines[0].startswith("GET "):
            return None
        hdrs = {}
        for ln in lines[1:]:
            if ":" in ln:
                k, v = ln.split(":", 1)
                hdrs[k.strip().lower()] = v.strip()
        key = hdrs.get("sec-websocket-key")
        if not key or "websocket" not in hdrs.get("upgrade", "").lower():
            return None
        origin = hdrs.get("origin")
        if not self.origin_ok(origin):
            c.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            return None
        acc = base64.b64encode(hashlib.sha1(key.encode("ascii") + GUID).digest()).decode("ascii")
        c.sendall(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   "Sec-WebSocket-Accept: %s\r\n\r\n" % acc).encode("ascii"))
        c.settimeout(None)
        return Conn(c, origin)

    def _serve(self, c):
        try:
            conn = self._handshake(c)
        except (OSError, ValueError, UnicodeError):
            conn = None
        if conn is None:
            try:
                c.close()
            except OSError:
                pass
            return
        with self._lock:
            self.conns.add(conn)
        try:
            while True:
                msg = conn.recv()
                if msg is None:
                    break
                try:
                    self.on_message(conn, msg)
                except Exception as e:                       # one bad message never stops the others
                    self.log("plugins: a message could not be handled (%r)" % e)
        finally:
            conn.close()
            with self._lock:
                self.conns.discard(conn)
            try:
                self.on_close(conn)
            except Exception as e:
                self.log("plugins: closing a connection: %r" % e)

    def stop(self):
        self._stop = True
        try:
            self.sock.close()
        except (OSError, AttributeError):
            pass
        with self._lock:
            conns = list(self.conns)
        for c in conns:
            c.close()
