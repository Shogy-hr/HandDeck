"""The real setup on a clean Windows machine, used the way a player uses it (run by the setup workflow before
anything is published; any failure stops the release).

1. A first install of the new setup: it starts by itself; a setting is saved the way HandDeck saves one; after STOP
   HANDDECK a start like the Start menu shortcut must work and keep the setting (after a new install of 1.0.0 - 1.0.2
   the first saved setting broke config.ini, and HandDeck stopped at every start after it); then the uninstaller.
2. An update from every public version (GitHub releases from 1.0.0 on, not test builds, each checked by its SHA-256,
   and the one on shogy-hr.com/handdeck/version.json): it is installed and starts, a setting is saved by that
   version's own code (1.0.0 - 1.0.2 broke config.ini that way), then the new setup runs over the running copy the
   way HandDeck's own update runs it: the new HandDeck must start by itself (--updated), mend config.ini, keep the
   setting and run without an error; then the uninstaller.
3. After the update from the version players have now (the one on the site), also:
   - a Stream Deck plugin on a key (the test bench's plugin, made with Elgato's SDK): HandDeck starts it with
     Node.js, it connects, and it stops with HandDeck (no plugin outlives HandDeck);
   - a start like the Start menu shortcut, then one like START WITH WINDOWS (--winstart);
   - a minute with the pretend game (--demo) without an error in the log;
   - the uninstaller removes the program and START WITH WINDOWS.

HandDeck 1.0.1 stopped at every start, and 1.0.0 - 1.0.2 after the first saved setting: this test stops such a
version before it reaches anyone.

    python installer/smoke_test.py dist/HandDeck-Setup-1.2.3.exe 1.2.3
"""
import configparser
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

SITE = "https://shogy-hr.com/handdeck/version.json"
RELEASES = "https://api.github.com/repos/Shogy-hr/HandDeck/releases?per_page=100"
DIR = os.path.join(os.environ.get("RUNNER_TEMP") or os.environ.get("TEMP") or ".", "HandDeckSmoke", "HandDeck")
DOWN = os.path.dirname(DIR)
LOG = os.path.join(DIR, "HandDeck_log.txt")
CFG = os.path.join(DIR, "config.ini")
EXE = os.path.join(DIR, "py", "HandDeck.exe")
MAIN = os.path.join(DIR, "app", "handdeck", "main.py")
SILENT = ["/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/SP-", "/DIR=" + DIR]
# a crash, a traceback, or an error in one of HandDeck's threads (threading.excepthook writes "error in <thread>:")
BAD = re.compile(r"HandDeck stopped by an error|Traceback \(most recent call last\)|^\d\d:\d\d:\d\d error in ", re.M)
BROKE_CFG = ("1.0.0", "1.0.1", "1.0.2")     # their own save of a setting broke a new config.ini
RESULTS = []


def say(ok, what, more=""):
    ok = bool(ok)
    RESULTS.append((ok, what))
    print("%s  %s%s" % ("PASS" if ok else "FAIL", what, ("  (" + more + ")") if more else ""), flush=True)
    return ok


def get(url, timeout=60):
    """A download asked like HandDeck asks (its own name: the site turns Python's default away); GitHub's API with
    the workflow's token when there is one (the build machines share an address and its hourly limit)."""
    headers = {"User-Agent": "HandDeck-install-test", "Cache-Control": "no-cache"}
    if url.startswith("https://api.github.com/") and os.environ.get("GH_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GH_TOKEN"]
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=timeout)


def vkey(v):
    core, _sep, test = v.partition("-")
    nums = [int(x) for x in core.split(".")]
    return tuple(nums) + ((0, int(test.rsplit(".", 1)[-1])) if test else (1, 0))


def log_text():
    try:
        with open(LOG, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def clean(part):
    m = BAD.search(part)
    return m is None, (part[m.start():][:1500] if m else "")


def wait_for(start, words, secs=90):
    """Waits until the log after offset start holds every one of words (or an error); returns that part."""
    t0 = time.time()
    part = ""
    while time.time() - t0 < secs:
        part = log_text()[start:]
        if BAD.search(part) or all(w in part for w in words):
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


def started(start, version, what, extra=()):
    """The log after start says this version started and runs without VR (and what else is asked), with no error."""
    words = ["=== HandDeck start === version %s" % version, "runs without VR"] + list(extra)
    part = wait_for(start, words)
    ok, why = clean(part)
    return say(ok and all(w in part for w in words), what, why or ("" if all(w in part for w in words) else part[-1200:]))


def cfg_opacity():
    """The opacity setting in config.ini, read the strict way (None: the file can't be read)."""
    try:
        cp = configparser.ConfigParser(inline_comment_prefixes=(";",))
        cp.read(CFG, encoding="utf-8")
        return cp.get("panel", "opacity", fallback="").strip()
    except configparser.Error:
        return None


def save_setting(value):
    """A setting saved by the installed version's own code, the way HandDeck saves one (the panel moved, SET)."""
    code = ("import sys; sys.path.insert(0, %r); from handdeck import settings; "
            "settings.save(%r, 'panel', 'opacity', %r)" % (os.path.join(DIR, "app"), CFG, value))
    subprocess.run([os.path.join(DIR, "py", "python.exe"), "-c", code], cwd=DIR, timeout=60, check=True)


def install(setup):
    subprocess.run([setup] + SILENT, timeout=600, check=True)


def uninstall(label, winstart=False):
    """The uninstaller (with START WITH WINDOWS on first, when asked): the program and START WITH WINDOWS go."""
    import winreg
    run_key = r"Software\Microsoft\Windows\CurrentVersion\Run"
    if winstart:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, run_key, 0, winreg.KEY_SET_VALUE) as k:
            winreg.SetValueEx(k, "HandDeck", 0, winreg.REG_SZ, '"%s" "%s" --winstart' % (EXE, MAIN))
    subprocess.run([os.path.join(DIR, "unins000.exe"), "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], timeout=300)
    for _ in range(90):
        if not os.path.exists(os.path.join(DIR, "py")) and not os.path.exists(os.path.join(DIR, "unins000.exe")):
            break
        time.sleep(1)
    say(not os.path.exists(os.path.join(DIR, "py")) and not os.path.exists(os.path.join(DIR, "app")),
        "%s: the uninstaller removes the program" % label)
    if winstart:
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, run_key) as k:
                winreg.QueryValueEx(k, "HandDeck")
            gone = False
        except OSError:
            gone = True
        say(gone, "%s: the uninstaller removes START WITH WINDOWS" % label)
    time.sleep(2)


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
    shutil.rmtree(dest, ignore_errors=True)


def first_install(setup, version):
    start = len(log_text())
    install(setup)
    started(start, version, "first install of %s: it starts by itself" % version)
    save_setting("0.85")
    stop("first install")
    start = len(log_text())
    subprocess.Popen([EXE, MAIN], cwd=DIR)
    started(start, version, "first install: after a saved setting it starts again (Start menu)")
    say(cfg_opacity() == "0.85", "first install: config.ini stays readable and keeps the setting",
        "opacity %r" % (cfg_opacity(),))
    stop("first install, second start")
    uninstall("first install")


def public_versions(site_info):
    """Every public version from 1.0.0 on (not test builds), oldest first, with its setup and SHA-256 addresses."""
    out = {site_info["version"]: {"url": site_info["url"], "sha256": site_info["sha256"]}}
    try:
        with get(RELEASES) as r:
            rel = json.loads(r.read().decode("utf-8"))
        for x in rel:
            v = str(x.get("tag_name", "")).lstrip("v")
            if x.get("draft") or x.get("prerelease") or not re.fullmatch(r"\d+\.\d+\.\d+", v) or vkey(v) < (1, 0, 0):
                continue
            a = {y["name"]: y["browser_download_url"] for y in x.get("assets", [])}
            exe = "HandDeck-Setup-%s.exe" % v
            if exe in a and exe + ".sha256" in a and v not in out:
                out[v] = {"url": a[exe], "sha_url": a[exe + ".sha256"]}
    except Exception as e:
        print("note: GitHub's list of releases could not be read (%r): only the site's version is updated from" % e)
    return sorted(out.items(), key=lambda kv: vkey(kv[0]))


def update_from(old_v, info, setup, version, full):
    old = os.path.join(DOWN, "HandDeck-Setup-%s.exe" % old_v)
    with get(info["url"], 300) as r, open(old, "wb") as f:
        f.write(r.read())
    sha = info.get("sha256")
    if not sha:
        with get(info["sha_url"]) as r:
            sha = r.read().decode("ascii", "replace").split()[0]
    with open(old, "rb") as f:
        got = hashlib.sha256(f.read()).hexdigest()
    if not say(got == sha.lower(), "%s: the setup matches its SHA-256" % old_v):
        return
    start = len(log_text())
    install(old)
    started(start, old_v, "%s installed and started by itself" % old_v)
    save_setting("0.85")
    if old_v in BROKE_CFG:
        say(cfg_opacity() is None, "%s's own save of a setting leaves config.ini broken (as players have it)" % old_v)
    else:
        say(cfg_opacity() == "0.85", "%s's own save of a setting keeps config.ini readable" % old_v)

    # the update, the way HandDeck's own update runs the new setup (silently, over the running copy)
    start = len(log_text())
    install(setup)
    started(start, version, "update %s -> %s: the new HandDeck starts by itself and runs" % (old_v, version))
    say(os.path.exists(EXE), "update %s: HandDeck.exe is there" % old_v)
    part = log_text()[start:]
    say(cfg_opacity() == "0.85", "update %s: config.ini is readable and keeps the setting" % old_v,
        "; ".join(l for l in part.splitlines() if "config.ini" in l)[:300])
    time.sleep(8)                                   # a few seconds of running: the desktop loop, the tray, the phone
    ok, why = clean(log_text()[start:])
    say(ok, "update %s: no error while it runs" % old_v, why)
    stop("after the update from %s" % old_v)
    if not full:
        uninstall("update from %s" % old_v)
        return

    # the version players have now: everything else too
    plugin_check()
    for label, extra in (("Start menu", []), ("START WITH WINDOWS", ["--winstart"])):
        start = len(log_text())
        subprocess.Popen([EXE, MAIN] + extra, cwd=DIR)
        started(start, version, "%s start: it runs" % label)
        time.sleep(5)
        ok, why = clean(log_text()[start:])
        say(ok, "%s start: no error after a few seconds" % label, why)
        stop(label)
    start = len(log_text())
    subprocess.Popen([EXE, MAIN, "--demo"], cwd=DIR)
    started(start, version, "a minute with the pretend game: it starts", ["demo mode: pretend game"])
    time.sleep(60)
    part = log_text()[start:]
    ok, why = clean(part)
    say(ok and "telemetry: streaming" in part, "a minute with the pretend game: linked, no error in the log",
        why or ("" if "telemetry: streaming" in part else part[-1200:]))
    stop("after a minute with the pretend game")
    uninstall("update from %s" % old_v, winstart=True)


def steps(setup, version):
    with get(SITE, 30) as r:
        site_info = json.loads(r.read().decode("utf-8"))["stable"]

    # 1. a first install on a clean PC, a saved setting, a second start
    first_install(setup, version)

    # 2. + 3. an update from every public version; everything else after the one players have now
    olds = [(v, i) for v, i in public_versions(site_info) if vkey(v) < vkey(version)]
    print("updating from: %s (the one on the site: %s)" % (", ".join(v for v, _i in olds), site_info["version"]),
          flush=True)
    for v, info in olds:
        update_from(v, info, setup, version, full=(v == site_info["version"]))
    if site_info["version"] not in [v for v, _i in olds]:
        say(False, "the version on the site (%s) is older than this one" % site_info["version"])


def main():
    setup, version = os.path.abspath(sys.argv[1]), sys.argv[2]
    os.makedirs(DOWN, exist_ok=True)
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


if __name__ == "__main__":
    sys.exit(main())
