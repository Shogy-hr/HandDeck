"""The real setup on a clean Windows machine, used the way a player uses it (run by the setup workflow before
anything is published; any failure stops the release).

1. The version players have now (shogy-hr.com/handdeck/version.json, checked by SHA-256) is installed silently and
   starts by itself, as after a first install.
2. The new setup updates it the way HandDeck's own update does (silently over the running copy): the old HandDeck
   must close, and the new one must start by itself (--updated) and reach the desktop mode without an error.
3. A Stream Deck plugin on a key (the test bench's plugin, made with Elgato's SDK): HandDeck starts it with Node.js,
   it connects, and it stops with HandDeck (no plugin outlives HandDeck).
4. STOP HANDDECK, then a start like the Start menu shortcut, then one like START WITH WINDOWS (--winstart).
5. The uninstaller removes the program and START WITH WINDOWS.

HandDeck 1.0.1 stopped at every start; this test stops such a version before it reaches anyone.

    python installer/smoke_test.py dist/HandDeck-Setup-1.2.3.exe 1.2.3
"""
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.request

SITE = "https://shogy-hr.com/handdeck/version.json"
DIR = os.path.join(os.environ.get("RUNNER_TEMP") or os.environ.get("TEMP") or ".", "HandDeckSmoke", "HandDeck")
LOG = os.path.join(DIR, "HandDeck_log.txt")
EXE = os.path.join(DIR, "py", "HandDeck.exe")
MAIN = os.path.join(DIR, "app", "handdeck", "main.py")
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/DIR=" + DIR]
BAD = ("HandDeck stopped by an error", "Traceback (most recent call last)")
RESULTS = []


def say(ok, what, more=""):
    RESULTS.append((ok, what))
    print("%s  %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + more + ")") if more else ""), flush=True)
    return ok


def log_text():
    try:
        with open(LOG, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def wait_for(start, words, secs=90):
    """Waits until the log after offset start holds every one of words (or an error); returns that part."""
    t0 = time.time()
    part = ""
    while time.time() - t0 < secs:
        part = log_text()[start:]
        if any(b in part for b in BAD) or all(w in part for w in words):
            break
        time.sleep(1)
    return part


def running():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq HandDeck.exe", "/NH"], capture_output=True, text=True).stdout
    out2 = subprocess.run(["tasklist", "/FI", "IMAGENAME eq pythonw.exe", "/NH"], capture_output=True, text=True).stdout
    return "HandDeck.exe" in out or "pythonw.exe" in out2


def stop(label):
    start = len(log_text())
    exe = EXE if os.path.exists(EXE) else os.path.join(DIR, "py", "pythonw.exe")
    subprocess.run([exe, MAIN, "--stop"], cwd=DIR, timeout=60)
    part = wait_for(start, ["=== HandDeck stop ==="], 30)
    time.sleep(2)
    return say("=== HandDeck stop ===" in part and not running(), "%s: STOP HANDDECK closes it" % label)


def clean(part):
    bad = [b for b in BAD if b in part]
    return not bad, (part[part.find(bad[0]):][:1500] if bad else "")


def cfg_readable():
    import configparser
    try:
        cp = configparser.ConfigParser(inline_comment_prefixes=(";",))
        cp.read(os.path.join(DIR, "config.ini"), encoding="utf-8")
        return cp
    except configparser.Error:
        return None


def node_count():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq node.exe", "/NH"], capture_output=True, text=True).stdout
    return out.lower().count("node.exe")


def plugin_check():
    import shutil
    node = shutil.which("node")
    if not node:
        say(True, "a Stream Deck plugin (skipped: no Node.js on this machine)")
        return
    fix = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "HandDeck", "tests", "fixtures",
                       "com.handdeck.test.sdPlugin")
    if not os.path.isdir(fix) or not os.path.isfile(os.path.join(DIR, "app", "handdeck", "sdplugins.py")):
        say(True, "a Stream Deck plugin (skipped: this version has no plugins)")
        return
    dest = os.path.join(DIR, "plugins", "com.handdeck.test.sdPlugin")
    shutil.rmtree(dest, ignore_errors=True)
    shutil.copytree(fix, dest)
    lay = os.path.join(DIR, "layout.json")
    with open(lay, "w", encoding="utf-8") as f:
        json.dump({"version": 1, "name": "plugin test", "pages": {"PILOT": [
            {"kind": "plugin", "plugin": "com.handdeck.test", "action": "com.handdeck.test.counter",
             "ctx": "smoke0001", "label": "COUNTER"}]}}, f)
    before = node_count()                               # node.exe that runs already (not HandDeck's)
    start = len(log_text())
    env = dict(os.environ, HANDDECK_NODE=node)          # the build machine's Node.js (players get nodejs.org's)
    subprocess.Popen([EXE, MAIN], cwd=DIR, env=env)
    part = wait_for(start, ["runs without VR", "plugins: HandDeck Test connected"], 120)
    ok, why = clean(part)
    say(ok and "plugins: HandDeck Test connected" in part, "a Stream Deck plugin on a key starts and connects", why or
        ("" if "connected" in part else part[-1200:]))
    say(node_count() > before, "the plugin runs (node.exe)", "%d node.exe before, %d now" % (before, node_count()))
    stop("with a plugin")
    time.sleep(3)
    say(node_count() <= before, "the plugin stops with HandDeck", "%d node.exe before, %d now" % (before, node_count()))
    os.remove(lay)


def main():
    setup, version = os.path.abspath(sys.argv[1]), sys.argv[2]
    os.makedirs(os.path.dirname(DIR), exist_ok=True)
    try:
        steps(setup, version)
    except Exception:
        import traceback
        say(False, "the test went on to its end", traceback.format_exc().strip())
        if running():
            stop("after the test stopped")
    bad = [w for ok, w in RESULTS if not ok]
    print("\n%d of %d passed" % (len(RESULTS) - len(bad), len(RESULTS)))
    if bad:
        print("\nthe HandDeck log, last part:\n" + log_text()[-6000:])
    return 1 if bad else 0


def steps(setup, version):
    # 1. the version players have now
    # asked the way HandDeck's own update check asks (its name, not Python's: the site turns Python's default away)
    ask = urllib.request.Request(SITE, headers={"User-Agent": "HandDeck/%s" % version, "Cache-Control": "no-cache"})
    info = json.load(urllib.request.urlopen(ask, timeout=30))["stable"]
    old = os.path.join(os.path.dirname(DIR), "HandDeck-Setup-%s.exe" % info["version"])
    urllib.request.urlretrieve(info["url"], old)
    with open(old, "rb") as f:
        got = hashlib.sha256(f.read()).hexdigest()
    if not say(got == info["sha256"], "the setup players have now (%s) matches its SHA-256" % info["version"]):
        return
    subprocess.run([old] + SILENT, timeout=600, check=True)
    part = wait_for(0, ["=== HandDeck start === version %s" % info["version"], "runs without VR"])
    ok, why = clean(part)
    say(ok and "runs without VR" in part, "%s installed and started by itself" % info["version"], why)

    # 1b. what players of 1.0.0 - 1.0.2 have after their first saved setting: that version's own save cut a line of the
    #     new config.ini in two, and HandDeck stopped at every start after it. The update has to mend it.
    cfg_ini = os.path.join(DIR, "config.ini")
    code = ("import sys; sys.path.insert(0, %r); from handdeck import settings; "
            "settings.save(%r, 'panel', 'opacity', '0.85')" % (os.path.join(DIR, "app"), cfg_ini))
    subprocess.run([os.path.join(DIR, "py", "python.exe"), "-c", code], cwd=DIR, timeout=60, check=True)
    if info["version"] in ("1.0.0", "1.0.1", "1.0.2"):
        say(cfg_readable() is None, "%s's own save of a setting leaves config.ini broken (as players have it)" % info["version"])
    else:
        say(cfg_readable() is not None, "%s's own save of a setting keeps config.ini readable" % info["version"])

    # 2. the update, the way HandDeck's own update runs the new setup (silently, over the running copy)
    start = len(log_text())
    subprocess.run([setup] + SILENT, timeout=600, check=True)
    part = wait_for(start, ["=== HandDeck start === version %s" % version, "runs without VR"])
    ok, why = clean(part)
    say(ok and ("=== HandDeck start === version %s" % version) in part and "runs without VR" in part,
        "update %s -> %s: the new HandDeck starts by itself and runs" % (info["version"], version), why)
    say(os.path.exists(EXE), "HandDeck.exe is there")
    cp = cfg_readable()
    say(cp is not None and cp.get("panel", "opacity", fallback="").split(";")[0].strip() == "0.85",
        "the update mended config.ini and kept the setting", "log: " + "; ".join(
            l for l in part.splitlines() if "config.ini" in l)[:300])
    time.sleep(8)                                   # a few seconds of running: the desktop loop, the tray, the phone
    part = log_text()[start:]
    ok, why = clean(part)
    say(ok, "no error while it runs", why)
    stop("after the update")

    # 3. a Stream Deck plugin on a key: started, connected, and gone with HandDeck
    plugin_check()

    # 4. a start like the Start menu shortcut, then like START WITH WINDOWS
    for label, extra, words in (("Start menu", [], ["runs without VR"]), ("START WITH WINDOWS", ["--winstart"], ["runs without VR"])):
        start = len(log_text())
        subprocess.Popen([EXE, MAIN] + extra, cwd=DIR)
        part = wait_for(start, ["=== HandDeck start === version %s" % version] + words)
        time.sleep(5)
        part = log_text()[start:]
        ok, why = clean(part)
        say(ok and all(w in part for w in words), "%s start: it runs" % label, why)
        stop(label)

    # 5. the uninstaller
    import winreg
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0,
                            winreg.KEY_SET_VALUE) as k:   # as if START WITH WINDOWS were on
        winreg.SetValueEx(k, "HandDeck", 0, winreg.REG_SZ, '"%s" "%s" --winstart' % (EXE, MAIN))
    unins = os.path.join(DIR, "unins000.exe")
    subprocess.run([unins, "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=300)
    for _ in range(60):
        if not os.path.exists(os.path.join(DIR, "py")):
            break
        time.sleep(1)
    say(not os.path.exists(os.path.join(DIR, "py")) and not os.path.exists(os.path.join(DIR, "app")),
        "the uninstaller removes the program")
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run") as k:
            winreg.QueryValueEx(k, "HandDeck")
        gone = False
    except OSError:
        gone = True
    say(gone, "the uninstaller removes START WITH WINDOWS")


if __name__ == "__main__":
    sys.exit(main())
