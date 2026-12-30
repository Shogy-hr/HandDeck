"""START WITH WINDOWS: one value named HandDeck in HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run (for your
Windows user only, no administrator). Windows then starts HandDeck quietly (--winstart): its icon next to the clock,
no panel until the overlay key, waiting for the game. It never starts SteamVR. Off by default; turning it off, and
uninstalling HandDeck, takes the value away again.
"""
import os
import sys

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "HandDeck"
MAIN_PY = os.path.join(os.path.dirname(os.path.abspath(__file__)), "main.py")


def command():
    """What Windows runs: this copy of HandDeck, without a console window."""
    exe = sys.executable
    d, b = os.path.split(exe)
    if b.lower() == "python.exe" and os.path.exists(os.path.join(d, "pythonw.exe")):
        exe = os.path.join(d, "pythonw.exe")
    return '"%s" "%s" --winstart' % (exe, MAIN_PY)


def current():
    """The value there now (None: none)."""
    if sys.platform != "win32":
        return None
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            return winreg.QueryValueEx(k, NAME)[0]
    except OSError:
        return None


def ours(value):
    """True when the value starts this copy of HandDeck (another copy's value is left alone)."""
    return bool(value) and os.path.normcase(MAIN_PY) in os.path.normcase(str(value))


def apply(on, log=lambda m: None):
    """Writes or removes the value. False when Windows refused (the setting then stays as it was)."""
    if sys.platform != "win32":
        return False
    import winreg
    try:
        with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE | winreg.KEY_QUERY_VALUE) as k:
            if on:
                winreg.SetValueEx(k, NAME, 0, winreg.REG_SZ, command())
            else:
                try:
                    winreg.DeleteValue(k, NAME)
                except FileNotFoundError:
                    pass
        log("start with Windows: %s" % ("on" if on else "off"))
        return True
    except OSError as e:
        log("start with Windows: could not change it (%r)" % e)
        return False


def sync(want, log=lambda m: None):
    """At every start: the value as the setting says (its path follows HandDeck when it was installed elsewhere);
    off takes away only a value that starts this copy."""
    cur = current()
    if want and cur != command():
        apply(True, log)
    elif not want and ours(cur):
        apply(False, log)
