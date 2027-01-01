"""Connection to Star Citizen's telemetry service (gRPC on 127.0.0.1:2942).

Same protocol and rules as CIG's sc-telemetry-client: every call carries
"authorization: Bearer <passphrase>", the stream sends ~20 frames a second, and only actions the
game lists in ListTriggerableActions can be sent. Nothing is ever sent unless the player pressed a
button.
"""
import glob
import os
import re
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "proto"))

import grpc  # noqa: E402
from sc.game.telemetry.v1 import api_pb2, api_pb2_grpc  # noqa: E402

DEFAULT_ADDR = "127.0.0.1:2942"
# Every connection starts fresh: gRPC shares one connection per address between channels and waits longer and
# longer between tries (up to 2 minutes) while the game isn't there. HandDeck started before the game then
# showed NO GAME for up to 2 minutes after the game was ready (1.0.0). Now it looks every second.
CHANNEL_OPTIONS = [("grpc.max_receive_message_length", 1 << 20), ("grpc.enable_http_proxy", 0),
                   ("grpc.use_local_subchannel_pool", 1), ("grpc.initial_reconnect_backoff_ms", 500),
                   ("grpc.min_reconnect_backoff_ms", 500), ("grpc.max_reconnect_backoff_ms", 2000)]


def port_open(addr, timeout=0.5):
    """Does something listen on the game's telemetry port? A plain connect: cheap, and it says nothing to the game."""
    host, _, port = addr.rpartition(":")
    try:
        with socket.create_connection((host.strip("[]") or "127.0.0.1", int(port)), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False
PASS_ATTR = "GameTelemetryPassphrase"

STATUS_NAMES = {v.number: v.name.replace("TRIGGER_GAME_ACTION_STATUS_", "")
                for v in api_pb2.TriggerGameActionStatus.DESCRIPTOR.values}
# in the game: where the two telemetry settings are
ACTIONS_SETTING = "OPTIONS > COMMS, FOIP, VR & HEAD TRACKING > GAME TELEMETRY ACTIONS = YES"
# the game's answer to a press, as the panel says it (anything else: the answer's own name)
SAY = {"FILTERED": "THE GAME REFUSED IT · " + ACTIONS_SETTING,
       "PERMISSION_DENIED": "THE GAME REFUSED IT · " + ACTIONS_SETTING,
       "MAP_INACTIVE": "NOT POSSIBLE WHERE YOU ARE NOW",
       "UNKNOWN_ACTION": "THE GAME DOESN'T KNOW THIS ACTION",
       "HOLD_NOT_ALLOWED": "THE GAME TAKES NO HOLD FOR THIS",
       "RATE_LIMITED": "TOO FAST: AGAIN IN A MOMENT",
       "FAILED": "THE GAME COULDN'T DO IT",
       "NO GAME": "NO GAME"}


# ... when the game did an action this session: Game Telemetry Actions is on, so a refusal is for this action alone
SAY_ON = {"FILTERED": "THE GAME DIDN'T ALLOW THIS ONE", "PERMISSION_DENIED": "THE GAME DIDN'T ALLOW THIS ONE"}


def say(label, answer, acted=False):
    """(text, seconds) for the panel's message after a press the game didn't do. acted: the game did an action this
    session, so its Game Telemetry Actions is on and a refusal is about this action (an emote it filters, say)."""
    text = (SAY_ON.get(answer) if acted else None) or SAY.get(answer, answer)
    return "%s: %s" % (label, text), (7.0 if ACTIONS_SETTING in text else 3.0)


def find_passphrase(roots, log=print):
    """Reads the passphrase the game saved in USER/Client/*/Profiles/default/attributes.xml (newest first)."""
    files = []
    for root in roots:
        for f in glob.glob(os.path.join(root, "USER", "Client", "*", "Profiles", "default", "attributes.xml")):
            try:
                files.append((os.path.getmtime(f), f))
            except OSError:
                pass
    for _, f in sorted(files, reverse=True):
        try:
            xml = open(f, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        m = re.search(r'<Attr\b[^>]*\bname="%s"[^>]*\bvalue="([^"]*)"' % PASS_ATTR, xml) or \
            re.search(r'<Attr\b[^>]*\bvalue="([^"]*)"[^>]*\bname="%s"' % PASS_ATTR, xml)
        if m:
            p = m.group(1).replace("&amp;", "&").replace("&quot;", '"').replace("&lt;", "<").replace("&gt;", ">").replace("&apos;", "'").strip()
            if p and len(p) <= 128 and all(32 <= ord(c) < 127 for c in p):
                log("passphrase read from the game profile (%s)" % os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(f)))))
                return p
    return None


class Telemetry:
    """Keeps the newest frame and the list of allowed actions; reconnects by itself."""

    def __init__(self, addr, passphrase, log=print):
        self.addr, self.passphrase, self.log = addr, passphrase, log
        self.frame = None
        self.frame_time = 0.0
        self.allowed = None          # set of action names the game accepts, None until known
        self.acted = False           # the game did an action since it connected (so Game Telemetry Actions is on)
        self.status = "starting"     # starting | no game | no passphrase | wrong passphrase | connected | streaming
        self.version = 0             # bumps on every new frame / status change
        self._stop = threading.Event()
        self._pool = ThreadPoolExecutor(max_workers=2)
        self._chan = None
        self._stub = None
        self._lock = threading.Lock()
        self._last_fire = {}
        self._contract = None        # (revision, ContractDetails) of the tracked contract, kept between frames
        threading.Thread(target=self._run, daemon=True, name="telemetry").start()

    def keep_contract(self, fr):
        """The game sends the tracked contract's details once per revision, and only its revision in the other
        frames ("keep the last details received"). Keeps them and puts them back into every frame, so the panel
        shows the mission all the time. No tracked contract (or revision 0) forgets it."""
        st = fr.actor.state if fr.HasField("actor") and fr.actor.HasField("state") else None
        tc = st.tracked_contract if st is not None and st.HasField("tracked_contract") else None
        if tc is None or tc.revision == 0:
            if self._contract is not None:
                self.log("contract: none tracked")
            self._contract = None
            return fr
        if tc.HasField("details"):
            if self._contract is None or self._contract[0] != tc.revision:
                d = tc.details
                self.log("contract: %s (%d/%d, revision %d, id %s, giver %s)" % (
                    d.title or "?", d.objectives_completed, d.objectives_total, tc.revision, d.contract_id or "-",
                    d.giver_name or "-"))
            kept = type(tc.details)()
            kept.CopyFrom(tc.details)
            self._contract = (tc.revision, kept)
        elif self._contract is not None:
            tc.details.CopyFrom(self._contract[1])   # a newer revision's details may still be on the way
        return fr

    def _md(self):
        return (("authorization", "Bearer " + (self.passphrase or "")),)

    def _set(self, status):
        if status != self.status:
            self.log("telemetry: " + status)
            self.status = status
            self.version += 1

    def _run(self):
        while not self._stop.is_set():
            if not self.passphrase:
                self._set("no passphrase")
                self._stop.wait(2)
                continue
            if not port_open(self.addr):
                self._set("no game")                 # the game isn't running (or not that far yet): look every second
                self._stop.wait(1)
                continue
            chan = grpc.insecure_channel(self.addr, options=CHANNEL_OPTIONS)
            pause = 1.0
            try:
                grpc.channel_ready_future(chan).result(timeout=5)
                stub = api_pb2_grpc.GameTelemetryServiceStub(chan)
                with self._lock:
                    self._chan, self._stub = chan, stub
                self._set("connected")
                self.acted = False
                ok = True
                try:
                    acts = stub.ListTriggerableActions(api_pb2.ListTriggerableActionsRequest(), metadata=self._md(), timeout=5)
                    self.allowed = {a.action_name for a in acts.actions}
                    self.log("game accepts %d actions%s" % (len(self.allowed), "" if self.allowed else
                             " (in the game: Options > Comms, FOIP, VR & Head Tracking > Game Telemetry Actions = Yes?)"))
                    self.version += 1
                except grpc.RpcError as e:
                    self.log("ListTriggerableActions: %s %s" % (e.code().name, e.details()))
                    if e.code() == grpc.StatusCode.UNAUTHENTICATED:
                        self._set("wrong passphrase")
                        pause, ok = 3.0, False
                if ok:
                    self._contract = None
                    for fr in stub.TelemetryStream(api_pb2.TelemetryStreamRequest(), metadata=self._md()):
                        try:
                            fr = self.keep_contract(fr)
                        except Exception as e:      # never lose the frame over this
                            self.log("contract: %r" % e)
                        self.frame, self.frame_time = fr, time.time()
                        self.version += 1
                        if self.status != "streaming":
                            self._set("streaming")
                        if self._stop.is_set():
                            break
            except grpc.FutureTimeoutError:
                self._set("no game")
            except grpc.RpcError as e:
                code = e.code()
                if code == grpc.StatusCode.UNAUTHENTICATED:
                    self._set("wrong passphrase")
                    pause = 3.0
                elif code == grpc.StatusCode.UNAVAILABLE:
                    self._set("no game")
                else:
                    self.log("stream: %s %s" % (code.name, e.details()))
                    self._set("no game")
            except Exception as e:  # keep running whatever happens
                self.log("stream error: %r" % e)
                self._set("no game")
            finally:
                with self._lock:
                    self._stub = None
                    self._chan = None
                try:
                    chan.close()                     # 1.0.0 left every failed channel open
                except Exception:
                    pass
                self.frame = None
                self.version += 1
            self._stop.wait(pause)

    def fire(self, action, hold_ms=None, done=None):
        """Sends one action the player pressed. done(status_text) is called from a worker thread."""
        now = time.time()
        if now - self._last_fire.get(action, 0) < 0.25:   # the game rate-limits too; don't spam it
            if done:
                done("RATE_LIMITED")
            return
        self._last_fire[action] = now

        def call():
            with self._lock:
                stub = self._stub
            if stub is None:
                r = "NO GAME"
            else:
                try:
                    req = api_pb2.TriggerGameActionRequest(action_name=action)
                    if hold_ms:
                        req.hold_ms = hold_ms
                    resp = stub.TriggerGameAction(req, metadata=self._md(), timeout=5)
                    r = STATUS_NAMES.get(resp.status, str(resp.status))
                except grpc.RpcError as e:
                    r = e.code().name
            if r == "OK":
                self.acted = True
            self.log("action %s -> %s" % (action, r))
            if done:
                done(r)
        self._pool.submit(call)

    def stop(self):
        self._stop.set()
