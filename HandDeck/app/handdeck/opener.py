"""The Stream Deck app's Open and Website keys, done by HandDeck (1.0.5 plan, in 1.0.4-test.8).

Open: a program, a file, a folder or a shortcut, opened the way Windows opens it (the same command the Stream Deck
app keeps, arguments included). Website: a page in your browser, or with "access in background" a request and no
browser. Nothing here ever touches Star Citizen.

A profile can come from someone else, and an Open key can run anything: so a command HandDeck hasn't opened before
needs a hold first (the panel says what it opens), once. The ones you confirmed are kept in opened.json. A web page
(http or https, in your browser) opens at once, like any link.
"""
import json
import os
import threading
import urllib.request

from . import streamdeck

MAX_KEPT = 500


def _file(home):
    return os.path.join(home, "opened.json")


def _kept(home):
    try:
        with open(_file(home), encoding="utf-8") as f:
            d = json.load(f)
        return [x for x in d.get("ok", []) if isinstance(x, str)] if isinstance(d, dict) else []
    except (OSError, ValueError):
        return []


def what(btn):
    """What an Open or Website key does, as HandDeck keeps it: the command, or the address (bg: 'bg ' in front)."""
    if btn.get("kind") == "open":
        return str(btn.get("path") or "")
    return ("bg " if btn.get("bg") else "") + str(btn.get("url") or "")


def is_page(btn):
    """A web page for your browser (http or https): it opens at once."""
    u = str(btn.get("url") or "").lower()
    return btn.get("kind") == "web" and not btn.get("bg") and (u.startswith("https://") or u.startswith("http://"))


def needs_ok(home, btn):
    """True when this key's command hasn't been confirmed yet (it then needs a hold, once)."""
    return not is_page(btn) and what(btn) not in _kept(home)


def confirm(home, btn):
    """You held the key: HandDeck opens it from now on without asking."""
    w = what(btn)
    kept = [x for x in _kept(home) if x != w] + [w]
    try:
        tmp = _file(home) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"about": "Open and Website keys you confirmed with a hold (HandDeck opens them without asking)",
                       "ok": kept[-MAX_KEPT:]}, f, indent=1)
        os.replace(tmp, _file(home))
    except OSError:
        pass


def name(btn):
    """Only the name for the panel and the log: a file's name (never its folder: a path can carry your user name),
    a site's name."""
    if btn.get("kind") == "open":
        target, _args = streamdeck.split_command(btn.get("path"))
        return os.path.basename(target.replace("\\", "/").rstrip("/")) or target
    return streamdeck.web_name(btn.get("url"))


def run(btn, log, starter=None):
    """Opens it (in the background: never holds up the panel). starter: for the tests, instead of Windows."""
    def go():
        try:
            if btn.get("kind") == "open":
                target, args = streamdeck.split_command(btn.get("path"))
                target = os.path.expandvars(target)
                if starter:
                    starter(target, args)
                elif os.name == "nt":
                    if args:
                        os.startfile(target, "open", args)
                    else:
                        os.startfile(target)
                log("open: %s%s" % (name(btn), " (with its arguments)" if args else ""))
            elif btn.get("bg"):
                url = str(btn.get("url") or "")
                if not url.lower().startswith(("https://", "http://")):
                    log("website: %s: only http and https work in the background" % name(btn))
                    return
                if starter:
                    starter(url, "bg")
                else:
                    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "HandDeck"}),
                                                timeout=8) as r:
                        r.read(65536)
                log("website (in the background): %s" % name(btn))
            else:
                url = str(btn.get("url") or "")
                if starter:
                    starter(url, "")
                elif os.name == "nt":
                    os.startfile(url)              # your default browser (or the app a link like steam:// belongs to)
                else:
                    import webbrowser
                    webbrowser.open(url)
                log("website: %s" % name(btn))
        except Exception as e:                      # a missing file, no browser, no network: said in the log
            log("open %s: it didn't open (%s)" % (name(btn), type(e).__name__))
    threading.Thread(target=go, name="open", daemon=True).start()
