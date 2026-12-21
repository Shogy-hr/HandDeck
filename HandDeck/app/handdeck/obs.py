"""Start and stop OBS recording from VR (the REC key in the SteamVR dashboard).

Talks to OBS on this PC through OBS's own WebSocket server (OBS 28+: Tools > WebSocket Server Settings).
The port and password are read from OBS's settings file, so nothing has to be typed in. Only localhost.
A small WebSocket client with the standard library: no extra packages.
"""
import base64
import hashlib
import json
import os
import socket
import struct
import threading
import time


def obs_settings():
    """(enabled, port, password) from OBS's obs-websocket settings, or None when OBS isn't set up on this PC."""
    path = os.path.join(os.environ.get("APPDATA", ""), "obs-studio", "plugin_config", "obs-websocket", "config.json")
    try:
        with open(path, encoding="utf-8") as f:
            c = json.load(f)
    except (OSError, ValueError):
        return None
    pw = c.get("server_password", "") if c.get("auth_required", True) else ""
    return bool(c.get("server_enabled", False)), int(c.get("server_port", 4455)), pw


class _WS:
    """Just enough WebSocket (RFC 6455) for obs-websocket: text frames, client masking, ping/close."""

    def __init__(self, port, timeout=3.0):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        req = ("GET / HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
               "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Protocol: obswebsocket.json\r\n\r\n"
               % (port, key))
        self.s.sendall(req.encode())
        head = b""
        while b"\r\n\r\n" not in head:
            chunk = self.s.recv(1024)
            if not chunk:
                raise ConnectionError("OBS closed the connection")
            head += chunk
        if b" 101 " not in head.split(b"\r\n", 1)[0]:
            raise ConnectionError("OBS refused the WebSocket connection")
        self.buf = head.split(b"\r\n\r\n", 1)[1]

    def send(self, obj):
        data = json.dumps(obj).encode()
        hdr = bytearray([0x81])
        n = len(data)
        if n < 126:
            hdr.append(0x80 | n)
        elif n < 65536:
            hdr.append(0x80 | 126)
            hdr += struct.pack(">H", n)
        else:
            hdr.append(0x80 | 127)
            hdr += struct.pack(">Q", n)
        mask = os.urandom(4)
        self.s.sendall(bytes(hdr) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.s.recv(65536)
            if not chunk:
                raise ConnectionError("OBS closed the connection")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def recv(self):
        while True:
            b0, b1 = self._read(2)
            op, n = b0 & 0x0F, b1 & 0x7F
            if n == 126:
                n = struct.unpack(">H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self._read(8))[0]
            if b1 & 0x80:
                self._read(4)
            data = self._read(n)
            if op == 0x1:
                return json.loads(data.decode())
            if op == 0x8:
                raise ConnectionError("OBS closed the connection")
            if op == 0x9:                       # ping -> pong
                self.s.sendall(bytes([0x8A, 0x80]) + os.urandom(4))

    def close(self):
        try:
            self.s.sendall(bytes([0x88, 0x82]) + b"\0\0\0\0" + struct.pack(">H", 1000))   # close frame, masked with zeros
        except OSError:
            pass
        try:
            self.s.close()
        except OSError:
            pass


class OBS:
    """Recording on/off. Everything runs in a background thread; read .recording / .status / .since."""

    def __init__(self, log):
        self.log = log
        self.recording = False
        self.since = 0.0
        self.status = "not checked"
        self._busy = False

    def toggle(self):
        if self._busy:
            return
        self._busy = True
        threading.Thread(target=self._toggle, daemon=True, name="obs").start()

    def refresh(self):
        if not self._busy:
            self._busy = True
            threading.Thread(target=self._toggle, args=(False,), daemon=True, name="obs").start()

    def _toggle(self, change=True):
        try:
            cfg = obs_settings()
            if cfg is None:
                self.status = "OBS not found on this PC"
                return
            enabled, port, pw = cfg
            if not enabled:
                self.status = "In OBS: Tools > WebSocket Server Settings > Enable"
                return
            try:
                ws = _WS(port)
            except OSError:
                self.status = "Start OBS first"
                return
            try:
                hello = ws.recv()
                ident = {"rpcVersion": 1}
                auth = hello.get("d", {}).get("authentication")
                if auth:
                    secret = base64.b64encode(hashlib.sha256((pw + auth["salt"]).encode()).digest()).decode()
                    ident["authentication"] = base64.b64encode(
                        hashlib.sha256((secret + auth["challenge"]).encode()).digest()).decode()
                ws.send({"op": 1, "d": ident})
                try:
                    ok = ws.recv()
                except ConnectionError:
                    ok = {}
                if ok.get("op") != 2:
                    self.status = "OBS refused the password"
                    return

                def req(kind):
                    rid = "hd%d" % int(time.time() * 1000)
                    ws.send({"op": 6, "d": {"requestType": kind, "requestId": rid}})
                    while True:
                        m = ws.recv()
                        if m.get("op") == 7 and m["d"].get("requestId") == rid:
                            return m["d"]
                st = req("GetRecordStatus")
                active = bool(st.get("responseData", {}).get("outputActive"))
                if change:
                    r = req("StopRecord" if active else "StartRecord")
                    if not r.get("requestStatus", {}).get("result"):
                        self.status = "OBS: " + r.get("requestStatus", {}).get("comment", "could not change recording")
                        return
                    active = not active
                    self.log("OBS recording %s" % ("started" if active else "stopped"))
                if active and not self.recording:
                    self.since = time.time()
                self.recording = active
                self.status = "RECORDING" if active else "READY"
            finally:
                ws.close()
        except Exception as e:
            self.status = "OBS: %s" % e
        finally:
            self._busy = False
