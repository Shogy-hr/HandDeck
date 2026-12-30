"""Updates: asks shogy-hr.com whether a newer HandDeck exists and, only when you choose it
(SET > CHECK FOR UPDATES, tap twice, or the tray icon menu), installs it.

What is sent: one plain download of a small version file (https://shogy-hr.com/handdeck/version.json), at start and
every 15 minutes (and when you open SET), with "HandDeck/<version>" as the browser name. Nothing about you, your PC or the game is sent.
SET > UPDATES = OFF stops it completely.

Installed HandDeck (made by HandDeck-Setup.exe): the new setup is downloaded from the address in the version file,
its SHA-256 checked against the version file, and run silently; it closes this HandDeck, installs over it and starts
the new one. SteamVR and the game keep running. A HandDeck from the zip only says that a new version is out.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request

URL = "https://shogy-hr.com/handdeck/version.json"
EVERY_S = 15 * 60          # a new version shows within a quarter of an hour (and when you open SET)


def vtuple(v):
    """A version to compare: "1.0.4" -> (1, 0, 4, 1, 0). A test build "1.0.4-test.2" -> (1, 0, 4, 0, 2): after 1.0.3 and
    after 1.0.4-test.1, but before 1.0.4 itself, so a tester is offered 1.0.4 when it is out (and never 1.0.3 again)."""
    core, _sep, test = str(v).strip().partition("-")
    nums = [int(x) for x in re.findall(r"\d+", core)[:3]]
    nums += [0] * (3 - len(nums))
    if not test:
        return tuple(nums) + (1, 0)
    n = re.findall(r"\d+", test)
    return tuple(nums) + (0, int(n[0]) if n else 0)


class Updater:
    def __init__(self, version, home, log, on=True):
        self.version, self.home, self.log, self.on = version, home, log, on
        self.url = URL
        try:          # for testing: a version file of your own (a https:// or file:/// address) in update_url.txt
            with open(os.path.join(home, "update_url.txt"), encoding="utf-8") as f:
                self.url = f.read().strip() or URL
            log("updates: test address %s" % self.url)
        except OSError:
            pass
        self.state = "idle"        # idle, checking, latest, available, downloading, failed, starting
        self.info = None
        self.frac = 0.0
        self.err = ""
        self.last = 0.0
        self.news = False          # a new version was just found (the frame loop shows a toast once)
        self.lock = threading.Lock()

    def installed(self):
        """Made by the setup (it leaves its uninstaller here): can update itself."""
        return os.path.exists(os.path.join(self.home, "unins000.exe"))

    def can_install(self):
        """This copy can install the new version itself: made by the setup, and the version file names a setup."""
        i = self.info or {}
        return bool(i.get("url")) and bool(i.get("sha256"))    # a zip copy runs the setup with its pages (below)

    def text(self):
        """What SET > CHECK FOR UPDATES shows."""
        if not self.on:
            return "UPDATES OFF"
        s = self.state
        if s == "checking":
            return "CHECKING ..."
        if s == "latest":
            return "UP TO DATE %s" % self.version
        if s == "available":
            v = self.info["version"]
            if not self.can_install():
                return "NEW: %s ON THE SITE" % v
            return ("INSTALL %s" % v) if self.installed() else ("INSTALL %s (SETUP)" % v)
        if s == "downloading":
            return "DOWNLOADING %d %%" % round(self.frac * 100)
        if s == "starting":
            return "INSTALLING ..."
        if s == "failed":
            return "FAILED: TAP TO RETRY"
        return "VERSION %s" % self.version

    # --- checking ------------------------------------------------------------------------------
    def tick(self, now):
        if self.on and self.state in ("idle", "latest", "failed", "available") and now - self.last > EVERY_S:
            self.check()

    def check(self):
        if self.state in ("checking", "downloading", "starting"):
            return
        self.last = time.time()
        self.state = "checking"
        threading.Thread(target=self._check, name="update check", daemon=True).start()

    def _get(self, url, timeout=15, fresh=False):
        headers = {"User-Agent": "HandDeck/%s" % self.version}
        if fresh:
            headers.update({"Cache-Control": "no-cache", "Pragma": "no-cache"})
        req = urllib.request.Request(url, headers=headers)
        return urllib.request.urlopen(req, timeout=timeout)

    def fresh_url(self):
        """The version file's address with a changing ?t=: a web cache can't hand back an old copy (a new version
        is seen at once, not up to 10 minutes after it is published)."""
        return self.url + ("&" if "?" in self.url else "?") + "t=%d" % int(time.time())

    def _check(self):
        try:
            with self._get(self.fresh_url(), fresh=True) as r:
                data = json.loads(r.read(65536).decode("utf-8"))
            info = data.get("stable", data)
            if not info or not info.get("version"):
                raise ValueError("no version in the version file")
            if vtuple(info["version"]) > vtuple(self.version):
                self.info = info
                self.state = "available"
                if getattr(self, "_said_out", None) != info["version"]:     # tell (and log) each new version once
                    self.news = True
                    self._said_out = info["version"]
                    self.log("updates: HandDeck %s is out (this is %s)" % (info["version"], self.version))
            else:
                self.state = "latest"
                if not getattr(self, "_said_latest", False):      # once, not every quarter of an hour
                    self.log("updates: up to date (%s)" % self.version)
                    self._said_latest = True
        except Exception as e:
            self.state, self.err = "failed", repr(e)
            self.log("updates: check failed (%r)" % e)

    # --- installing ----------------------------------------------------------------------------
    def install(self, on_started):
        """Downloads, checks and starts the new setup; on_started() then closes this HandDeck."""
        if self.state != "available" or not self.can_install():
            return False
        self.state, self.frac = "downloading", 0.0
        threading.Thread(target=self._install, args=(on_started,), name="update", daemon=True).start()
        return True

    def _install(self, on_started):
        info = self.info
        try:
            url, want = info["url"], info["sha256"].lower()
            if not (url.startswith("https://") or url.startswith("file:///")):
                raise ValueError("refusing a setup address that is not https")
            path = os.path.join(tempfile.gettempdir(), "HandDeck-Setup-%s.exe" % re.sub(r"[^0-9A-Za-z.]", "", info["version"]))
            h = hashlib.sha256()
            with self._get(url, timeout=30) as r, open(path, "wb") as f:
                total = int(r.headers.get("Content-Length") or info.get("size") or 0)
                got = 0
                while True:
                    b = r.read(1 << 16)
                    if not b:
                        break
                    f.write(b)
                    h.update(b)
                    got += len(b)
                    if total:
                        self.frac = min(1.0, got / total)
            if h.hexdigest() != want:
                os.remove(path)
                raise ValueError("the download does not match the version file (SHA-256): not installed")
            self.log("updates: setup %s downloaded and checked (SHA-256 ok); installing" % info["version"])
            flags = 0x00000008 | 0x00000200          # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP: it outlives us
            log = "/LOG=" + os.path.join(self.home, "HandDeck_update_log.txt")
            if self.installed():
                args = [path, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", log]
            else:
                # a HandDeck from the zip: the setup with its pages installs HandDeck for this Windows user (it then
                # updates itself from VR); this copy closes, your settings in its folder stay where they are
                args = [path, log]
                self.log("updates: this HandDeck is from the zip: starting the setup with its pages")
            subprocess.Popen(args, creationflags=flags if sys.platform == "win32" else 0, close_fds=True)
            self.state = "starting"
            on_started()
        except Exception as e:
            self.state, self.err = "failed", repr(e)
            self.log("updates: install failed (%r)" % e)
