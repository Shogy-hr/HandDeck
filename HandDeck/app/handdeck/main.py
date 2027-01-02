"""HandDeck: a SteamVR panel for Star Citizen that you press with your finger.

Unofficial fan project; not made, endorsed or supported by Cloud Imperium Games or RSI.
It reads the game's telemetry and sends only the game actions you press, through the game's own
telemetry interface (Options > Comms, FOIP, VR & Head Tracking > Game Telemetry / Game Telemetry Actions).
"""
import argparse
import configparser
import glob
import io
import json
import math
import os
import re
import struct
import sys
import time
import wave

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from handdeck import alerts, icons, inputs, model, panel, settings, winstart  # noqa: E402
from handdeck.telemetry import DEFAULT_ADDR, Telemetry, find_passphrase  # noqa: E402
from handdeck import telemetry  # noqa: E402

HOME = os.path.dirname(ROOT)   # the HandDeck folder: log and config.ini live here
LOG_PATH = os.path.join(HOME, "HandDeck_log.txt")
# one HandDeck at a time, whichever copy (installed, zip): a new one writes this file and the running one closes
_SHARED = os.path.join(os.environ.get("LOCALAPPDATA") or HOME, "ShoGy-HandDeck")
try:
    os.makedirs(_SHARED, exist_ok=True)
except OSError:
    _SHARED = HOME
TAKEOVER = os.path.join(_SHARED, "take_over.flag")
_log_f = None


def log(msg):
    global _log_f
    line = time.strftime("%H:%M:%S ") + msg
    print(line, flush=True)
    try:
        if _log_f is None:
            _log_f = open(LOG_PATH, "a", encoding="utf-8")
        _log_f.write(line + "\n")
        _log_f.flush()
    except OSError:
        pass


def seat_foot_change(st, where, now, busy):
    """SEAT / ON FOOT: returns "seat" or "foot" once, when the game has reported a new place for a second (and you
    aren't moving or calibrating the panel), else None. st keeps what was seen and what was done."""
    if where is None:
        return None
    seen = st.get("loco_seen")
    if not seen or seen[0] != where:
        st["loco_seen"] = (where, now, False)
        return None
    if seen[2] or now - seen[1] < 1.0 or busy:
        return None
    st["loco_seen"] = (where, seen[1], True)
    if st.get("loco_done") == where:
        return None                                 # already placed for this (also right after a start)
    st["loco_done"] = where
    return where


VERSION = "1.0.4-test.10"      # testers quote it in bug reports; the setup and the update check use it too
LASER_SEEN_S = 3.0        # SteamVR's laser stays on this long after it last touched the panel ...
LASER_OFF_S = 1.0         # ... and turns off only after this long without a reason
LOGO_TAPS_S = 2.0         # three taps on the HandDeck logo within this long: the MEMORY tab shows or hides

DEFAULTS = """[panel]
; handdeck, military, navy, pirate, alien, argo, arccorp, crusader, hurston, microtech or greycat
theme = handdeck
; world = in front of you; left / right = on that forearm (shows when you raise the arm; the other hand presses)
anchor = world
; panel on the forearm: how far it leans back towards you (degrees)
wrist_tilt_deg = 20
; panel on the forearm: gap between the watch on your wrist and the panel's lower edge (cm); the panel sits
; centred over the watch
arm_gap_cm = 5
; on the wrist of the arm panel: watch = a digital watch (time, LINKED / DECK OUT; tap it to bring the panel back
; onto the arm); band = a slim glowing band instead
wrist = watch
; seat / on foot: 1 = AUTO (in a seat the panel is in front of you, on foot it goes onto the arm with the watch);
; 0 = it stays where PANEL ON puts it
auto_place = 1
; the beam of light from the watch up to the panel: 0 (off) to 1 (bright)
beam = 0.5
; 1 = the watch shows on the palm side instead of the back of the hand (turn it on if it does)
watch_flip = 0
; where the panel appears, from your head when HandDeck starts or when you hold RECENTER
forward_m = 0.42
right_m = 0.0
down_m = 0.30
tilt_deg = 45
width_m = 0.34
; SIDE PAGES: pages beside the panel (pull its left or right edge out with a pinch, or SET > SIDE PAGES), the page
; each shows (tap its tabs to change it); only while the panel is in front of you, 3 pages in all
side_left =
side_right =
; how the panel picture reaches SteamVR: auto (a DirectX texture, else files; the default) or raw
upload = auto
; 0.3 (see-through) to 1.0 (solid)
opacity = 1.0
; the panel in front of you fades while you look away, and comes back when you look at it (the watch never fades):
; off, light (to half) or strong (almost gone)
gaze_fade = light
; handdeck = HandDeck's own pages (4 x 4 keys); streamdeck = the pages and shape of a Stream Deck (see [streamdeck])
layout = handdeck
; 1 = the panel can't be moved by grabbing its handle (RECENTER still works)
locked = 0
; handdeck = HandDeck's own panel in front of you, for finger and laser (hidden while the SteamVR dashboard is open)
; steamvr = the panel as HandDeck's tab in the SteamVR dashboard: pin it with Float in World, use the laser
; Restart HandDeck after changing it.
window = handdeck
; 1 = finger presses on the window pinned with Float in World (test)
finger_when_pinned = 1

[pages]
; the order of the tabs, and which ones the < > arrows show together ("|" starts the next group). Empty = the
; standard order (flying, on foot and BLUEPRINTS first, MEMORY last once it shows). Use the names on the tabs; a tab
; you leave out is hidden. example: hd_order = PILOT, FOOT, BLUEPRINTS | SHIP, WORK, SOCIAL | INFO, MY, MEMORY
hd_order =
; the same for the Stream Deck layouts, e.g. sd_order = PILOT, SELF, BLUEPRINTS, SHIP | WEP, IFCS, SOCIAL, MINE, SALV, SCAN
sd_order =
; 1 = the MEMORY tab (a game of pairs) shows. Hidden at first: tap the HandDeck logo 3 times to show it or hide it.
memory = 0

[touch]
; the fingertip counts as pressing this close to the panel (mm); it must come back this far to let go
press_mm = 6
release_mm = 20
; seconds to hold the red-edged buttons (eject, exit seat) and RECENTER
hold_s = 1.5
click_sound = 1

[alerts]
; small warnings on the watch (or band), from what the game reports (nothing is sent to the game):
; off, light (the watch shows it) or sound (the watch shows it and you hear it)
; PULL UP (gear up, the ground in under 5 s) and ALTITUDE (gear up, under 100 m and going down): sound = the voice
; says "PULL UP, PULL UP" (again and again while it lasts) and "ALTITUDE, ALTITUDE" (every 3 s)
pull_up = sound
altitude = sound
; gear down or coming down (landing): no PULL UP or ALTITUDE, but beeps from 30 m, faster down to the ground: 1 = on
landing_beeps = 1
; the voice says "GEAR GOING DOWN" / "GEAR GOING UP" when the gear starts to move: 1 = on
gear_callouts = 1
; a new blueprint arrived (from the game's log): NEW BP on the watch and a band on the panel
new_blueprint = sound
; incoming missile (the ship's missile warning light)
missile = sound
decoupled = light
door_open = light
landed = light
health = light
; the hull almost gone: "HULL CRITICAL. EJECT, EJECT"
hull_critical = sound
; hits: a shield side dropping glows on that side of your view (front = top, rear = bottom, left, right) and sound
; says "SHIELDS FRONT" ...; on foot the whole edge flashes when your health drops (the game gives no direction)
hits = light
oxygen = off
; hydrogen under 15 % or quantum fuel under 10 %
bingo_fuel = off
; the quantum drive is ready again (after its cooldown, or switched on)
quantum_ready = off
; the power, thruster or cooler warning light on MAJOR
overheat = off
; a soft red glow at the edge of your view while a red alert (PULL UP, EJECT, MISSILE, HEALTH / HULL LOW) is on: 1 = on
edge_glow = 0
; the voice: female or male (Windows' own voices, made on your PC), or the name of a folder of your own in
; HandDeck\\voices (see VOICES_README.txt there)
voice = female
; 1 = the voices sound like a cockpit radio; 0 = as they are
radio_effect = 1
; 1 = sounds play together (a voice over a beep); 0 = one at a time, the more important one first
sounds_together = 1
; where HandDeck's sounds play: empty = Windows' default output, or an output's name as Customize HandDeck shows it
; (right-click the HandDeck icon > Customize HandDeck... > Settings > Voice & sound)
sound_output =
; how loud HandDeck's sounds are, 0 to 100 (Customize HandDeck > Settings > Voice & sound)
volume = 100
; 1 = while you fly lower than 150 m, a line a second in HandDeck_log.txt (height, vertical speed, ground rising)
flight_log = 1

[hands]
; which hand presses when both are at the panel: right, left or both
primary_hand = right
; when the game links: ask = offer CALIBRATE FINGER for a few seconds; always = start it; off = never
calibrate_at_start = ask
; keep a hand's last fingertip this long when tracking drops for a moment (milliseconds)
grace_ms = 250
; steadies a shaky fingertip (lower = steadier, a little slower; 0 = off)
smooth_hz = 1.2
; bare hands: move the fingertip on along the index finger (cm, -3 to 8), if the dot sits short of your real
; fingertip; below 0 it moves back towards the hand, if the dot sits beyond your fingertip
tip_reach_cm = 3
; 1 = HandDeck draws your bare hands in the game as an outline (the game itself draws no hands in VR: a Quest's
; hands, a PC stream with OBS); the Steam Frame's own recorder already shows its hands
show_hands = 0
; off (default: SteamVR draws your controllers while you use them); while you hold and move a controller:
; tip = a thin gold line and dot where it presses the panel; full = also a
; glowing outline of the controller (only while SteamVR doesn't draw the controllers itself); off. It fades when the
; controller lies still.
controller_ghost = off
; a Meta Quest through Virtual Desktop (its STREAMING tab: Forward tracking data to PC + Emulate Index controllers):
; auto = your hands work as bare hands while hand tracking drives them, and as controllers once you pick the
; controllers up; hands = always bare hands; controllers = always controllers
quest_hands = auto
; a small dot where HandDeck sees your fingertip (gold on the main hand): off, panel (near the panel) or
; always (wherever your hands are; with SHOW HANDS it sits on the drawn index finger)
finger_dot = off
; 1 = finger data straight from UmeFrame's driver on this PC (debug_skeleton = 1 in its driver.txt), because SteamVR
; holds it back from HandDeck while a game has the focus
umeframe_fingers = 1
; 1 = point index and middle finger together for a laser (a finger gun): lift the thumb up to cock it, bring it down
; onto the index finger to click; with bare hands SteamVR's own laser then stays off the panel
two_finger_laser = 1
; finger gun trigger (cm, thumb tip to the side of the index finger): above thumb_up_cm = cocked,
; below thumb_down_cm = click, back above thumb_release_cm lets go of a held key
thumb_up_cm = 5
thumb_down_cm = 3.5
thumb_release_cm = 4
; a controller without finger data: fingertip offset from its pose (metres, x y z)
fallback_tip_offset = 0.0 -0.03 -0.12
; a bare hand without finger data, until HandDeck has learnt your hand: fingertip offset from the hand's pose
hand_tip_offset = 0.0 0.0 -0.12

[app]
; 1 = SteamVR starts HandDeck by itself; it then shows the panel only while Star Citizen is running
autostart = 0
; 1 = HandDeck starts quietly with Windows (its icon next to the clock) and waits for the game; it never starts
; SteamVR. Your Windows user only, no administrator; uninstalling HandDeck takes it away.
win_start = 0
; 1 = look for a new HandDeck at start, every 15 minutes and when you open SET (only shogy-hr.com/handdeck/version.json is downloaded,
; nothing is sent); installing one is always your choice: SET > UPDATE, tap twice
update_check = 1

[desktop]
; the panel without VR (HandDeck started without SteamVR), or beside VR on a second screen:
; overlay = over the game, shown and hidden with overlay_key; window = always there (a second screen, a touch
; screen); off. The game must run in Borderless or Windowed mode. The panel never takes the focus from the game.
panel = overlay
; what opens it: a key, a mouse button, or a button or hat of a joystick, HOTAS or gamepad, alone or together
; (SET > OVERLAY KEY: press it). Examples: mouse4, key:F10, key:LCONTROL+key:LSHIFT+mouse2, joy:231D-0200-1:button5
; It works while Star Citizen is in front (in a browser MOUSE 4 is BACK); the panel goes away when you switch to
; another program and comes back with the game.
overlay_key = mouse4
; toggle = press once to open, once to close; hold = shown while you hold it
overlay_mode = toggle
; its size (1 = the panel picture's own size) and place on the screen; 0 and -1 = HandDeck picks them
size = 0
x = -1
y = -1
; HAT NAVIGATION: a hat (or four buttons) moves a gold frame over the keys, nav_press presses the key it is on,
; on the desktop panel and on the VR panel; empty = off (SET > HAT NAVIGATION: push the hat, then the button)
nav_up =
nav_down =
nav_left =
nav_right =
nav_press =

[phone]
; 1 = the panel on a phone or a tablet in its browser, in your home network only (SET > SHOW PHONE CODE, or
; right-click HandDeck's icon > Connect a phone or tablet: scan the code)
phone = 0
port = 8642
; the secret a phone needs (made by HandDeck; SET > NEW PHONE CODE makes a new one and locks every phone out)
code =

[streamdeck]
; where the Stream Deck pages come from (layout = streamdeck):
;   sync = your own Stream Deck: HandDeck reads the Stream Deck app's profile and follows every change you make there
;   file = deck.json in the HandDeck folder (made or uploaded in the editor: shogy-hr.com/handdeck/editor)
;   plus, xl, mk2, plus-xl, mini, neo, galleon, mobile = StarDeck's standard pages for that Stream Deck
source = sync
; sync: the name of the Stream Deck profile to follow (empty = the one with the most StarDeck keys)
profile =

[game]
address = 127.0.0.1:2942
; leave empty to read it from the game profile; else paste it from Options > Comms, FOIP, VR & Head Tracking
passphrase =
; extra Star Citizen folders to search for the profile (separate with ;)
game_dirs =
"""


def cfg_parser():
    """How config.ini is read: ; starts a comment, also after a value; a setting written twice counts once (the last
    one); a % in a value is just a %."""
    return configparser.ConfigParser(inline_comment_prefixes=(";",), strict=False, interpolation=None)


def mend_cfg(path):
    """A config.ini that can't be read never stops HandDeck; returns what was done (for the log).

    1.0.0 - 1.0.2 wrote a vertical tab into a comment of a new config.ini ("HandDeck\\voices" in a normal Python string
    is "HandDeck" + \\v + "oices"), and the first setting saved after that cut the line in two there: from the next start
    on HandDeck stopped at once, every time. That line is joined again. Any other line that can't be read (typed by
    hand, half a line) becomes a comment; Notepad's byte order mark goes, and a file saved as ANSI is UTF-8 again. If
    the file still can't be read, it is kept as config.ini.unreadable.txt and HandDeck starts with its standard
    settings."""
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return []
    notes, out = [], []
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", errors="replace")         # saved by Notepad as ANSI
        notes.append("config.ini was not UTF-8 (saved as ANSI?): it is UTF-8 again")
    for line in settings.ini_lines(text):
        if line.startswith("oices (see VOICES_README.txt") and out and out[-1].rstrip().endswith("HandDeck"):
            out[-1] = out[-1].rstrip() + "\\voices" + line[len("oices"):]
            notes.append("config.ini: the line HandDeck 1.0.0 - 1.0.2 cut in two is whole again")
            continue
        out.append(line.replace("\x0b", "\\v"))
    if "\x0b" in text:
        notes.append("config.ini: the vertical tab HandDeck 1.0.0 - 1.0.2 wrote into a comment is gone")
    for _ in range(50):
        try:
            cfg_parser().read_string("\n".join(out))
            break
        except configparser.MissingSectionHeaderError as e:
            bad = [e.lineno]
        except configparser.ParsingError as e:
            bad = sorted({n for n, _line in e.errors})
        except configparser.Error:
            bad = []
        bad = [n for n in bad if 0 < n <= len(out) and not out[n - 1].lstrip().startswith(";")]
        if not bad:
            break
        for n in bad:
            notes.append("config.ini line %d could not be read, it is a comment now: %s" % (n, out[n - 1].strip()[:80]))
            out[n - 1] = "; " + out[n - 1]
    try:
        cfg_parser().read_string("\n".join(out))
    except configparser.Error as e:
        try:
            os.replace(path, path + ".unreadable.txt")
            with open(path, "w", encoding="utf-8") as f:
                f.write(DEFAULTS)
            return notes + ["config.ini could not be read (%s): it is kept as config.ini.unreadable.txt and HandDeck "
                            "starts with its standard settings" % str(e).splitlines()[0][:160]]
        except OSError as e2:
            return notes + ["config.ini could not be read and not replaced (%r)" % e2]
    if notes or raw.startswith(b"\xef\xbb\xbf") or "\n".join(out) != "\n".join(settings.ini_lines(text)):
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(out).rstrip() + "\n")
        except OSError as e:
            notes.append("config.ini could not be written (%r)" % e)
    return notes


def add_missing_keys(path):
    """Copies settings added in newer versions (with their comments) into an older config.ini, keeping the user's values."""
    try:
        text = open(path, encoding="utf-8-sig").read()
    except OSError:
        return
    user = cfg_parser()
    try:
        user.read_string(text)
    except configparser.Error:
        return
    lines, changed = settings.ini_lines(text), False
    section, comments = None, []
    for line in settings.ini_lines(DEFAULTS):
        t = line.strip()
        if t.startswith("[") and t.endswith("]"):
            section, comments = t[1:-1], []
            continue
        if t.startswith(";"):
            comments.append(line)
            continue
        if "=" not in t or section is None:
            comments = []
            continue
        key = t.split("=")[0].strip()
        if not user.has_section(section):
            lines += ["", "[%s]" % section]
            user.add_section(section)
        if not user.has_option(section, key):
            at = next(i for i, l in enumerate(lines) if l.strip() == "[%s]" % section) + 1
            while at < len(lines) and not lines[at].strip().startswith("["):
                at += 1
            while at > 0 and not lines[at - 1].strip():
                at -= 1
            lines[at:at] = comments + [line]
            user.set(section, key, "")
            changed = True
        comments = []
    if changed:
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines).rstrip() + "\n")


def no_quick_edit():
    """Windows pauses a console program while text is being selected in its window (title "Select ...").
    Turn that off so a stray click in the HandDeck window can't freeze the panel."""
    if os.name != "nt":
        return
    try:
        import ctypes
        k = ctypes.windll.kernel32
        h = k.GetStdHandle(-10)
        mode = ctypes.c_uint32()
        if k.GetConsoleMode(h, ctypes.byref(mode)):
            k.SetConsoleMode(h, (mode.value & ~0x0040) | 0x0080)   # no QUICK_EDIT, keep EXTENDED_FLAGS
    except Exception:
        pass


def make_icon_png(path):
    """The dashboard tab icon, made from handdeck.ico (again whenever the .ico is newer)."""
    ico_path = os.path.join(HOME, "handdeck.ico")
    if os.path.exists(path) and (not os.path.exists(ico_path) or os.path.getmtime(path) >= os.path.getmtime(ico_path)):
        return
    try:
        from PIL import Image
        os.makedirs(os.path.dirname(path), exist_ok=True)
        ico = Image.open(ico_path)
        ico.size = max(ico.ico.sizes())
        ico.convert("RGBA").resize((256, 256)).save(path)
    except Exception as e:
        log("no dashboard icon (%r)" % e)


def finger_dot_mode(v):
    """config.ini value -> off / panel / always (up to 0.9.17 FINGER DOT was 1 / 0: 1 = at the panel)."""
    v = str(v).strip().lower()
    if v in ("1", "yes", "true", "on", "panel"):
        return "panel"
    return "always" if v == "always" else "off"


def ctlghost_mode(v):
    from handdeck import ctlghost
    return ctlghost.mode_of(v)


def load_cfg():
    path = os.path.join(HOME, "config.ini")
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            f.write(DEFAULTS)
    for note in mend_cfg(path):
        log(note)
    add_missing_keys(path)
    cp = cfg_parser()
    cp.read_string(DEFAULTS)
    cp.read(path, encoding="utf-8-sig")
    g = lambda s, k: cp.get(s, k, fallback="").strip()  # noqa: E731
    return {
        "forward_m": float(g("panel", "forward_m")), "right_m": float(g("panel", "right_m")),
        "down_m": float(g("panel", "down_m")), "tilt_deg": float(g("panel", "tilt_deg")),
        "width_m": float(g("panel", "width_m")),
        "side_left": [x.strip().upper() for x in g("panel", "side_left").split(",") if x.strip()][:2],
        "side_right": [x.strip().upper() for x in g("panel", "side_right").split(",") if x.strip()][:2],
        "upload": "raw" if g("panel", "upload").lower().strip() == "raw" else "auto",    # "file" (until 0.9.18) = auto
        "opacity": min(1.0, max(0.3, float(g("panel", "opacity") or 1))),
        "theme": g("panel", "theme").lower() if g("panel", "theme").lower() in settings.THEMES else "handdeck",
        "layout": "streamdeck" if g("panel", "layout").lower() == "streamdeck" else "handdeck",
        "hd_order": g("pages", "hd_order"), "sd_order": g("pages", "sd_order"),
        "memory": g("pages", "memory") in ("1", "yes", "true"),
        "sd_source": g("streamdeck", "source").lower() if g("streamdeck", "source").lower() in settings.SD_SOURCES else "sync",
        "sd_profile": g("streamdeck", "profile"),
        "anchor": g("panel", "anchor").lower() if g("panel", "anchor").lower() in ("left", "right") else "world",
        "wrist_tilt_deg": float(g("panel", "wrist_tilt_deg") or 20),
        "arm_gap_m": float(g("panel", "arm_gap_cm") or 5) / 100.0,
        "wrist_look": "band" if g("panel", "wrist").lower() == "band" else "watch",
        "auto_place": g("panel", "auto_place") not in ("0", "no", "false"),
        "edge_glow": g("alerts", "edge_glow") in ("1", "yes", "true"),
        "al_beeps": g("alerts", "landing_beeps") not in ("0", "no", "false"),
        "al_callouts": g("alerts", "gear_callouts") not in ("0", "no", "false"),
        "gaze_fade": g("panel", "gaze_fade").lower() if g("panel", "gaze_fade").lower() in ("off", "light", "strong") else "light",
        **{key: (g("alerts", ini).lower() if g("alerts", ini).lower() in alerts.MODES else alerts.DEFAULTS[key])
           for key, ini in (("al_pullup", "pull_up"), ("al_altitude", "altitude"), ("al_missile", "missile"),
                            ("al_blueprint", "new_blueprint"), ("al_decoupled", "decoupled"),
                            ("al_doors", "door_open"), ("al_landed", "landed"), ("al_health", "health"),
                            ("al_eject", "hull_critical"), ("al_hits", "hits"), ("al_oxygen", "oxygen"),
                            ("al_fuel", "bingo_fuel"), ("al_qt", "quantum_ready"), ("al_overheat", "overheat"))},
        "voice": g("alerts", "voice") or "female",
        "radio_fx": g("alerts", "radio_effect") not in ("0", "no", "false"),
        "mix_sounds": g("alerts", "sounds_together") not in ("0", "no", "false"),
        "sound_out": (g("alerts", "sound_output") or "").strip()[:64],
        "volume": max(0, min(100, int(round(_num(g("alerts", "volume"), 100))))),
        "flight_log": g("alerts", "flight_log") not in ("0", "no", "false"),
        "calib_start": g("hands", "calibrate_at_start").lower() if g("hands", "calibrate_at_start").lower() in
                       ("ask", "always", "off") else "ask",
        "beam": min(1.0, max(0.0, float(g("panel", "beam") or 0.5))),
        "watch_flip": g("panel", "watch_flip") in ("1", "yes", "true"),
        "thumb_arm_m": float(g("hands", "thumb_up_cm") or 5) / 100.0,
        "thumb_fire_m": float(g("hands", "thumb_down_cm") or 3.5) / 100.0,
        "thumb_release_m": float(g("hands", "thumb_release_cm") or 4) / 100.0,
        "arm_style": "wrist",     # on an arm the panel is a hologram on the hand (ARM PANEL only shows it now)
        "two_finger_laser": g("hands", "two_finger_laser") not in ("0", "no", "false"),
        "locked": g("panel", "locked") in ("1", "yes", "true"),
        "window": "steamvr" if g("panel", "window").lower() == "steamvr" else "handdeck",
        "finger_when_pinned": g("panel", "finger_when_pinned") not in ("0", "no", "false"),
        "panel_size": (panel.W, panel.H), "ctl_off_s": None,
        "autostart": g("app", "autostart") in ("1", "yes", "true"),
        "win_start": g("app", "win_start") in ("1", "yes", "true"),
        "update_check": g("app", "update_check") not in ("0", "no", "false"),
        "home": HOME, "cfg_path": path,
        "icon_png": os.path.join(ROOT, "input", "icon.png"), "dash_size": (panel.DW, panel.DH),
        "press_m": float(g("touch", "press_mm")) / 1000, "release_m": float(g("touch", "release_mm")) / 1000,
        "hold_s": float(g("touch", "hold_s")), "click": g("touch", "click_sound") not in ("0", "no", "false"),
        "fallback_tip_offset": [float(x) for x in g("hands", "fallback_tip_offset").split()],
        "hand_tip_offset": [float(x) for x in g("hands", "hand_tip_offset").split()],
        "primary_hand": (g("hands", "primary_hand").lower() if g("hands", "primary_hand").lower() in ("left", "right", "both") else "right"),
        "grace_s": max(0.0, float(g("hands", "grace_ms") or 250) / 1000),
        "smooth_hz": float(g("hands", "smooth_hz") or 1.2),
        "tip_reach_m": max(-0.03, min(0.08, float(g("hands", "tip_reach_cm") or 0) / 100)),
        "show_hands": g("hands", "show_hands") in ("1", "yes", "true"),
        "ctl_ghost": ctlghost_mode(g("hands", "controller_ghost")),
        "quest_hands": g("hands", "quest_hands").lower() if g("hands", "quest_hands").lower() in
                       ("auto", "hands", "controllers") else "auto",
        "finger_dot": finger_dot_mode(g("hands", "finger_dot")),
        "umeframe_fingers": g("hands", "umeframe_fingers") not in ("0", "no", "false"),
        "offsets_path": os.path.join(HOME, "hand_offsets.json"),
        "address": g("game", "address") or DEFAULT_ADDR, "passphrase": g("game", "passphrase"),
        "game_dirs": [d.strip() for d in g("game", "game_dirs").split(";") if d.strip()],
        "actions_dir": os.path.join(ROOT, "input"),
        "desk_mode": g("desktop", "panel").lower() if g("desktop", "panel").lower() in ("overlay", "window", "off") else "overlay",
        "desk_key": g("desktop", "overlay_key") if inputs.valid(g("desktop", "overlay_key")) else "mouse4",
        "desk_hold": "hold" if g("desktop", "overlay_mode").lower() == "hold" else "toggle",
        "desk_scale": _num(g("desktop", "size"), 0.0),
        "desk_x": int(_num(g("desktop", "x"), -1)), "desk_y": int(_num(g("desktop", "y"), -1)),
        **{k: (g("desktop", k) if inputs.valid(g("desktop", k)) else "")
           for k in ("nav_up", "nav_down", "nav_left", "nav_right", "nav_press")},
        "phone": g("phone", "phone") in ("1", "yes", "true", "on"),
        "phone_port": int(_num(g("phone", "port"), 8642)),
        "phone_code": g("phone", "code").upper() if re.fullmatch(r"[A-Z2-9]{8}", g("phone", "code").upper()) else "",
    }


def _num(text, default):
    try:
        return float(text)
    except (TypeError, ValueError):
        return default


def game_roots(extra):
    """Star Citizen install folders (LIVE, PTU, ...) on every drive, plus the ones named in config.ini."""
    roots = list(extra)
    for drive in "CDEFGHIJKLMNOPQRSTUVWXYZ":
        d = drive + ":\\"
        if not os.path.exists(d):
            continue
        for pat in [r"*\Roberts Space Industries\StarCitizen\*", r"Roberts Space Industries\StarCitizen\*",
                    r"*\*\Roberts Space Industries\StarCitizen\*"]:
            roots += [p for p in glob.glob(os.path.join(d, pat)) if os.path.isdir(p)]
    return roots


# --- click sound ---------------------------------------------------------------------------------
def make_click(path):
    rate, n = 22050, 900
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"".join(struct.pack("<h", int(9000 * math.exp(-i / 140) * math.sin(i * 2 * math.pi * 1900 / rate))) for i in range(n)))
    with open(path, "wb") as f:
        f.write(buf.getvalue())


GAZE_LEVEL = {"off": 1.0, "light": 0.5, "strong": 0.12}    # FADE WHEN NOT LOOKING: how far the panel fades
BP_SAY = {"marked": "%s: MARKED AS YOURS", "unmarked": "%s: YOUR MARK IS OFF",       # a held BLUEPRINTS row
          "denied": "%s: MARKED AS NOT YOURS", "undenied": "%s: BACK TO WHAT THE GAME SAYS"}
# EMPTY LIST on the BLUEPRINTS page: what it does (said as soon as you touch it), done, taken back
BP_EMPTY_HOLD = ("KEEP HOLDING TO EMPTY THE LIST (AFTER A GAME WIPE): FROM THEN ON ONLY BLUEPRINTS YOU GET COUNT, "
                 "AND YOUR OWN MARKS GO TOO. YOU CAN UNDO IT FOR %d S.")
BP_EMPTIED = "LIST EMPTIED: ONLY BLUEPRINTS YOU GET FROM NOW ON COUNT. TAP UNDO WITHIN %d S TO GET IT BACK."
BP_UNDONE = "THE BLUEPRINT LIST IS BACK AS IT WAS"


def grey_why(btn):
    """What a press on a grey key says: why HandDeck can't do it."""
    label, why = btn.get("label") or "THIS KEY", btn.get("why")
    if why == "LOCKED":
        return "%s: %s ONLY RUNS IN THE STREAM DECK APP (LOCKED BY THE MARKETPLACE)" % (label, str(btn.get("by")).upper())
    if why == "DIAL":
        return "%s: PLUGINS' DIALS DON'T RUN IN HANDDECK YET" % label
    if why == "KEY PRESSES":
        return "%s: A MULTI ACTION WITH KEY PRESSES: HANDDECK NEVER PRESSES KEYS" % label
    if why == "GAME STEPS":
        return "%s: A MULTI ACTION WITH GAME ACTIONS: NEVER AS A MACRO (CIG'S RULES)" % label
    if why or str(btn.get("action") or "").startswith("com.elgato.streamdeck."):
        return "%s: A STREAM DECK APP ACTION HANDDECK DOESN'T DO" % label
    return "%s: ITS PLUGIN ISN'T IN HANDDECK (CUSTOMIZE HANDDECK > PLUGINS & ICONS)" % label
# which sound wins when two come at once (Windows plays one at a time): a more important one cuts in, a less
# important one waits for the next time
PRIO = {"pull_up": 100, "eject": 98, "missile": 95, "health": 90, "hull": 90, "oxygen": 85, "altitude": 80,
        "hit": 70, "overheat": 65, "fuel": 62, "doors": 60, "decoupled": 60, "coupled": 58, "gear_down": 55,
        "gear_up": 55, "beep": 40, "landed": 35, "blueprint": 30, "qt_ready": 30}


class Sounds:
    """HandDeck's sounds. SOUNDS TOGETHER (the default): HandDeck's own mixer plays them over each other, so GEAR
    GOING DOWN is heard over PULL UP. ONE AT A TIME (or when Windows refuses the mixer): Windows plays one at a time
    and the more important one wins."""

    def __init__(self):
        self.files, self.dur = {}, {}
        self.busy_until, self.prio = 0.0, 0
        self.mixer = None            # mixer.Mixer, set by HandDeck
        self.together = True

    @property
    def have(self):
        return set(self.files)

    def add(self, files):
        from handdeck import voices
        for k, p in files.items():
            if p:
                self.files[k], self.dur[k] = p, voices.duration(p) or 0.3
                if self.mixer is not None:
                    self.mixer.add(k, p)

    def mixing(self):
        """HandDeck's own mixer plays: SOUNDS TOGETHER, or a chosen SOUND OUTPUT or VOLUME (Windows' one-at-a-time
        sound only knows its default output, at full volume)."""
        return self.mixer is not None and self.mixer.ok and (self.together or bool(self.mixer.device) or
                                                             self.mixer.volume < 0.999)

    def busy(self, now=None):
        if self.mixing():
            return False
        return (time.time() if now is None else now) < self.busy_until

    def play(self, name, prio):
        p = self.files.get(name)
        if not p:
            return False
        if self.mixing() and name in self.mixer.samples:
            return self.mixer.play(name, prio, one=not self.together)
        now = time.time()
        if now < self.busy_until and prio < self.prio:
            return False
        _play(p)
        self.busy_until, self.prio = now + self.dur.get(name, 0.3), prio
        return True


SOUNDS = Sounds()


def play(path, on):
    """The click: with sounds together it plays over anything; one at a time, never over a voice or an alert."""
    if not on:
        return
    if SOUNDS.mixing() and "click" in SOUNDS.mixer.samples:
        SOUNDS.mixer.play("click", 10, 0.8, one=not SOUNDS.together)
        return
    if SOUNDS.busy():
        return
    _play(path)


def _play(path):
    try:
        import winsound
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT)
    except Exception:
        pass


# --- the interaction ----------------------------------------------------------------------------
class Deck:
    def __init__(self, cfg, tele):
        self.cfg, self.tele = cfg, tele
        self.ui = {"page": "PILOT", "hover": None, "pressed": None, "hold": None, "toast": "", "toast_until": 0,
                   "set_page": 0, "values": {}, "locked": cfg["locked"], "moving": False, "views": {}}
        self.on_setting = None   # set by main(): on_setting(key, +1|-1)
        self.on_phone = None     # set by main(): the PHONE key (the phone code at once)
        self.on_side_change = None   # set by main(): a side page shows another page now (saved)
        self.plugins = None      # set by main(): the Stream Deck plugin host (sdplugins.Host)
        self.mem = None          # the MEMORY game (memory.Memory), made when its page first opens
        self.logo_taps = []      # when the HandDeck logo was tapped (3 taps: MEMORY shows or hides)
        self.last = {}           # group tab -> the page of it used last
        self.prev = {}           # folder page -> the page that opened it (its BACK key goes there)
        self.ctx = None
        self.hands = {}          # side -> {"state": far|armed|down, "target", "t0", "fired"}
        self.last_press = (None, 0.0)   # a shaky fingertip must not press the same button twice in a row
        self.click = os.path.join(ROOT, "input", "click.wav")
        os.makedirs(os.path.dirname(self.click), exist_ok=True)
        make_click(self.click)

    def follow_context(self):
        c = model.context_page(self.tele.frame)
        if c and c != self.ctx:
            self.ctx = c
            if c != self.ui["page"] and self.ui["page"] not in model.SPECIAL:
                log("context: %s page" % c)
                self.ui["page"] = c
                self.last[model.tab_of(c)] = c
                panel.LAYOUT.show_tab(model.tab_of(c))      # the bar goes to the group of that page

    def toast(self, text, secs=2.0):
        self.ui["toast"], self.ui["toast_until"] = text, time.time() + secs

    def _on_side(self, key, fn):
        """Runs fn() as if the side page `key` were the panel's page (its keys, its tab bar), then puts the panel's
        own page back; a page the side page opens (a tab, a goto key) stays on that side page."""
        e = panel.side_entry(key)
        if e is None:
            return "done"
        keep = (self.ui["page"], panel.LAYOUT, dict(self.last))
        self.ui["page"], panel.LAYOUT = e["page"], e["layout"]
        try:
            return fn()
        finally:
            newp = self.ui["page"]
            changed = panel.side_pages_ok(newp) and newp != e["page"]
            if changed:
                e["page"] = newp
                e["layout"].page = newp
            self.ui["page"], panel.LAYOUT = keep[0], keep[1]
            self.last.update(keep[2])
            if changed and self.on_side_change:
                self.on_side_change()

    def press(self, target, held):
        """A deliberate finger press on target. held: True once a hold button has been held long enough."""
        if self.ui.get("phone_qr"):                 # the phone code on the panel: a tap anywhere closes it
            self.ui.pop("phone_qr", None)
            return "done"
        if target and target[0] == "side":          # a key or a tab on a side page
            return self._on_side(target[1], lambda: self.press(target[2], held))
        kind, val = target
        if kind == "offer":                        # CALIBRATE FINGER? after the game linked
            log("press: calibrate offer: %s" % val)
            panel.LAYOUT.offer_until = 0.0
            if val == "start" and self.on_setting:
                self.on_setting("calibrate", 1)
            return "done"
        if kind == "bpnew":                        # NEW BLUEPRINT band: SEE LIST or OK
            log("press: new blueprint band: %s" % val)
            panel.LAYOUT.bpnew_until = 0.0
            if val == "list":
                self.open_bplist("recent")               # the new one is under RECENTLY RECEIVED
            return "done"
        if kind == "update":                       # the UPDATE badge in the header: SET > UPDATES
            log("press: UPDATE badge")
            self.ui["page"] = "SET"
            n = [i for i, it in enumerate(settings.SET_LIST) if it and it[0] == "update"]
            if n:
                self.ui["set_page"] = n[0] // panel.SET_ROWS
            return "done"
        if kind == "bprow":                        # BLUEPRINTS: hold a row and it is yours (hold again: not any more)
            if panel.BP is None or not any(n == val for _b, n, _h in panel.LAYOUT.bp_rows):
                return "done"
            log("press: blueprint row: %s%s" % (val, " (held)" if held else ""))
            if not held:
                return "hold"
            self.toast(BP_SAY[panel.BP.toggle_mark(val)] % val.upper(), 4)
            return "done"
        if self.ui["page"] == model.MEM_TAB and kind == "btn":     # MEMORY: a card, or NEW GAME
            return self._press_memory(val, held)
        if kind == "logo":                                          # 3 taps on the logo: MEMORY shows or hides
            return self._logo_tap()
        tab = None if kind != "tab" else val if model.tab_label(val).lower() == val.lower() else "%s (%s)" % (val, model.tab_label(val))
        log("press: %s%s" % (tab if kind == "tab" else "MOVE" if kind == "move" else self._label(val), " (held)" if held else ""))
        if kind == "move":
            if self.cfg["locked"]:
                self.toast("POSITION LOCKED")
                return "done"
            return "grab" if held else "hold"
        if self.ui["page"] == "SET" and kind == "btn":
            act = panel.set_action(val, self.ui["set_page"])
            if act is None:
                return "done"
            if act[0] == "page":
                self.ui["set_page"] = (self.ui["set_page"] + act[1]) % panel.set_pages()
            elif act[0] == "set":
                if self.ui["values"].get(act[1]) == act[2]:
                    self.toast("%s: %s" % (settings.BY_KEY[act[1]][3], settings.show(act[1], act[2])))
                elif self.on_setting:
                    self.on_setting(act[1], ("=", act[2]))
            elif act[1] in settings.HOLD_KEYS and not held:
                return "hold"
            elif self.on_setting:
                self.on_setting(act[1], 1 if act[0] == "inc" else -1)
            return "done"
        if self.ui["page"] == "BPLIST" and kind == "btn":
            act = panel.bp_action(val)
            if act is None:
                return "done"
            plan = self._bp_plan()
            pg = max(0, min(self.ui.get("bp_page", 0), len(plan) - 1))
            if act[0] == "page":                   # < BACK and NEXT >: a page back or on, not past the first or the last
                self.ui["bp_page"] = max(0, min(len(plan) - 1, pg + act[1]))
            elif act[0] == "jump":                 # GO TO: the first page of the next part of the list
                j = panel.bp_jump(plan, pg)
                self.ui["bp_page"] = j[0] if j else pg
            elif act[0] == "undo":
                if panel.BP is not None and panel.BP.undo_reset():
                    self.toast(BP_UNDONE, 4)
            elif act[0] == "reset" and panel.BP is not None:
                from handdeck import bpstore
                if not held:                       # touched: what it does, while you hold it
                    self.toast(BP_EMPTY_HOLD % bpstore.UNDO_S, 7)
                    return "hold"
                panel.BP.reset()
                self.ui["bp_page"] = 0
                self.toast(BP_EMPTIED % bpstore.UNDO_S, 7)
            return "done"
        if kind == "tab":
            if val == "RECENTER":
                return "recenter" if held else "hold"
            if val == "PHONE":                             # the phone code (QR) at once; a tap on it closes it
                if self.on_phone:
                    self.on_phone()
                return "done"
            if val in ("PAGE<", "PAGE>"):                  # the arrows only change what the bar shows
                panel.LAYOUT.page_tabs(-1 if val == "PAGE<" else 1)
                return "done"
            if val == model.BP_TAB:
                self.open_bplist()
                return "done"
            if val == model.MEM_TAB:
                self.memory()
                self.ui["page"] = val
                return "done"
            # WORK and SOCIAL open the page of that group you used last; tapping the tab you are on (or tapping it
            # twice) goes back to its first page
            if val in model.GROUPS:
                first = model.GROUPS[val][0]
                again = model.tab_of(self.ui["page"]) == val
                self.ui["page"] = first if again else self.last.get(val, first)
                self.last[val] = self.ui["page"]
            else:
                self.ui["page"] = val
            return "done"
        page = model.PAGES[self.ui["page"]]
        btn = page[val] if val < len(page) else None
        if btn is not None and btn["kind"] == "panel":       # a dial panel: tap for its next view (display only)
            data = model.strip_data(self.tele.frame)
            cur = panel.view_of(self.ui, self.ui["page"], val, btn, data)
            if btn["panel"] == "mission" and cur == "BP":      # BLUEPRINTS: the BP view opens the list
                self.ui.setdefault("views", {})[(self.ui["page"], val)] = "MSN"   # back here: MSN, then OBJ, BP
                self.open_bplist()
                return "done"
            views = model.PANELS[btn["panel"]]
            nxt = views[(views.index(cur) + 1) % len(views)] if cur in views else views[0]
            self.ui.setdefault("views", {})[(self.ui["page"], val)] = nxt
            return "done"
        if btn is not None and btn["kind"] == "foreign":     # a grey key: why it can't do anything here
            self.toast(grey_why(btn), 5)
            return "done"
        if btn is not None and btn["kind"] in model.DISPLAY:
            return "done"               # display only
        if btn is not None and btn["kind"] == "plugin":   # a Stream Deck plugin's key: your press goes to the plugin
            note = self.plugins.key_down(btn["ctx"]) if self.plugins is not None else "PLUGINS OFF"
            if note:
                self.toast("%s: %s" % (btn.get("label") or "PLUGIN", note))
            return "done"
        if btn is not None and btn["kind"] == "multi":    # a Multi Action: its plugin steps, one after another
            return self._press_multi(btn)
        if btn is not None and btn["kind"] in ("open", "web"):   # the Stream Deck app's Open and Website keys
            return self._press_open(btn, held)
        if btn is not None and btn["kind"] == "back":
            t = btn.get("target")
            self.ui["page"] = t if t in model.PAGES else self.prev.get(self.ui["page"], model.first_page())
            return "done"
        view = model.button_view(btn, self.tele.frame, self.tele.allowed)
        if not view:
            return "done"
        _st, _sub, act, ok = view
        if btn["kind"] == "pageinfo":
            return "done"
        if btn["kind"] == "goto":
            if btn["target"] not in model.PAGES:
                return "done"
            self.prev[btn["target"]] = self.ui["page"]
            self.ui["page"] = btn["target"]
            self.last[model.tab_of(btn["target"])] = btn["target"]
            return "done"
        if btn.get("hold") and not held:
            return "hold"
        if not ok:
            if self.tele.allowed is not None and not self.tele.allowed:    # linked, but the game takes no action at all
                self.toast(btn["label"] + ": THE GAME TAKES NO ACTIONS · " + telemetry.ACTIONS_SETTING, 7)
            else:
                self.toast(btn["label"] + ": NOT AVAILABLE")
            return "done"
        label = btn["label"]
        self.tele.fire(act, hold_ms=btn.get("hold_ms"),
                       done=lambda r, label=label: self.toast(*telemetry.say(label, r, getattr(self.tele, "acted", False)))
                       if r != "OK" else None)
        return "done"

    def choose(self, tips, vr):
        """The main hand wins at the panel: when it is close to the panel, the other hand can't press.
        Away from the panel the other hand works as usual. Returns (tips that may press, main hand)."""
        anchor = self.cfg.get("anchor", "world")
        if anchor in ("left", "right") and not vr.dash_mode and self.ui.get("attached", True) \
                and self.cfg.get("arm_style", "front") == "wrist":
            other = "right" if anchor == "left" else "left"     # the arm with the panel can't press it
            for side in list(self.hands):
                if side != other and self.hands[side]["state"] != "far":
                    self.hands[side].update(state="far", target=None)
            return ({other: tips[other]} if other in tips else {}), other
        main = self.cfg["primary_hand"]
        if main in ("left", "right") and main in tips and vr.near_panel(tips[main]):
            for side in list(self.hands):
                if side != main and self.hands[side]["state"] != "far":
                    self.hands[side].update(state="far", target=None)
            return {main: tips[main]}, main
        return tips, main

    def step(self, tips, vr):
        """One frame of finger input. tips: {side: world point}. Returns 'recenter' when asked."""
        hover = None
        pressed = None
        hold = None
        result = None
        nearest = None
        for side, p in tips.items():
            u, v, z, inside = vr.to_panel(p)
            h = self.hands.setdefault(side, {"state": "far", "target": None, "t0": 0, "fired": False})
            target = panel.hit_any(u, v) if inside else None
            if nearest is None or abs(z) < nearest[0]:
                nearest = (abs(z), p, inside, side)
            near = inside and -0.03 < z < (0.12 if h.get("near") else 0.08)
            if near and not h.get("near"):
                log("%s fingertip at the panel (%.0f mm in front)" % (side, z * 1000))
            h["near"] = near
            if h["state"] == "down":
                h["z"] = z
                holding = h["target"] is not None and not h["fired"]
                # a held button forgives a shaky finger: it may come off the panel up to 4 cm and slide off the edge
                rel = max(self.cfg["release_m"], 0.04) if holding else self.cfg["release_m"]
                on_it = holding and panel.near_any(h["target"], u, v, 45)
                if z > rel or (not inside and not on_it):
                    h["state"] = "armed" if (inside and z > 0) else "far"
                    h["target"] = None
                    continue
                if h["target"] is not None:
                    pressed = h["target"]
                    if not h["fired"]:
                        frac = (time.time() - h["t0"]) / self.hold_for(h["target"])
                        hold = (h["target"], frac)
                        if frac >= 1 and panel.near_any(h["target"], u, v, 45):
                            r = self.press(h["target"], True)
                            h["fired"] = True
                            play(self.click, self.cfg["click"])
                            if r == "recenter":
                                result = "recenter"
                            elif r == "grab":
                                result = ("grab", side)
                continue
            # not pressing
            if not inside or z > 0.08 or z < -0.015:
                h["state"], h["z"] = "far", z
                continue
            if z > self.cfg["press_m"] + 0.008:
                h["state"] = "armed"
            if target and z < 0.06:
                hover = target
            last_z, h["z"] = h.get("z", 1.0), z
            # a press is the fingertip crossing the panel surface from the front, not a hand coming from behind
            bounce = target == self.last_press[0] and time.time() - self.last_press[1] < 0.35
            if h["state"] == "armed" and z <= self.cfg["press_m"] and last_z > self.cfg["press_m"] and z > -0.015 and target and not bounce:
                self.last_press = (target, time.time())
                h["state"], h["target"], h["t0"], h["fired"] = "down", target, time.time(), False
                r = self.press(target, False)
                if r == "hold":
                    h["fired"] = False
                else:
                    h["fired"] = True
                    play(self.click, self.cfg["click"])
                pressed = target
        self.ui["hover"], self.ui["pressed"], self.ui["hold"] = hover, pressed, hold
        return result, nearest

    def _press_multi(self, btn):
        label = btn.get("label") or "MULTI ACTION"
        if btn.get("locked"):                 # Šogi, 1.0.4-test.8: his mic key (Wave Link + Discord) said ADD ITS PLUGINS
            self.toast("%s: %s ONLY RUN%s IN THE STREAM DECK APP (LOCKED BY THE MARKETPLACE)"
                       % (label, " AND ".join(btn["locked"]).upper(), "" if len(btn["locked"]) > 1 else "S"), 6)
            return "done"
        if not btn.get("ready"):
            self.toast("%s: ADD ITS PLUGINS IN CUSTOMIZE HANDDECK (PLUGINS & ICONS)" % label, 5)
            return "done"
        if self.plugins is None:
            self.toast("%s: PLUGINS OFF" % label)
            return "done"
        from handdeck import streamdeck
        lists = [[{"delay": st["delay"]} if "delay" in st else {"ctx": streamdeck.step_ctx(btn["ctx"], li, si),
                                                              "state": st.get("state")}
                  for si, st in enumerate(lst)] for li, lst in enumerate(btn.get("lists") or [])]
        note = self.plugins.run_multi(btn["ctx"], lists, bool(btn.get("switch")), btn.get("state", 0))
        if note:
            self.toast("%s: %s" % (label, note))
        return "done"

    def _press_open(self, btn, held):
        """Open and Website keys: a command HandDeck hasn't opened before needs a hold, once (the panel says what)."""
        from handdeck import opener
        home = self.cfg.get("home") or HOME
        label = btn.get("label") or opener.name(btn).upper()
        if opener.needs_ok(home, btn):
            if not held:                 # the key's name, and the file that really runs (a name can say anything)
                self.toast("%s: HOLD TO OPEN %s (HANDDECK ASKS ONCE)" % (label, opener.name(btn).upper()[:40]), 6)
                return "hold"
            opener.confirm(home, btn)
        opener.run(btn, log, self.cfg.get("open_starter"))
        self.toast("OPENING %s" % label, 3)
        return "done"

    def memory(self):
        """The MEMORY game (made when its page first opens; your best game is kept in memory.json)."""
        if self.mem is None:
            from handdeck import memory
            home = self.cfg.get("home") or HOME
            folder = os.path.join(home, "memory")          # pictures of your own (README.txt says how)
            try:
                os.makedirs(folder, exist_ok=True)
                readme = os.path.join(folder, "README.txt")
                if not os.path.exists(readme):
                    with open(readme, "w", encoding="utf-8", newline="\r\n") as f:
                        f.write(memory.OWN_README)
            except OSError as e:
                log("memory: no memory folder (%r)" % e)
            self.mem = memory.Memory(os.path.join(home, "memory.json"), log, folder=folder)
            panel.MEM = self.mem
        return self.mem

    def _logo_tap(self):
        """The HandDeck logo: three taps within LOGO_TAPS_S show the MEMORY tab (and open it), or hide it."""
        now = time.time()
        self.logo_taps = [t for t in self.logo_taps if now - t < LOGO_TAPS_S] + [now]
        if len(self.logo_taps) >= 3:
            self.logo_taps = []
            self.show_memory(not model.MEM_ON)
        return "done"

    def show_memory(self, on, why="the logo tapped 3 times"):
        """The MEMORY tab on (it opens at once) or off (kept in config.ini, [pages] memory)."""
        model.MEM_ON = bool(on)
        self.cfg["memory"] = model.MEM_ON
        if self.cfg.get("cfg_path"):
            try:
                settings.save(self.cfg["cfg_path"], "pages", "memory", "1" if on else "0")
            except OSError as e:
                log("memory: config.ini not saved (%r)" % e)
        if on:
            self.memory()
            self.ui["page"] = model.MEM_TAB
        elif self.ui["page"] == model.MEM_TAB:
            self.ui["page"] = model.first_page()
        panel.relayout(self.ui["page"])
        self.toast("MEMORY: A GAME OF PAIRS (TAP THE LOGO 3 TIMES TO HIDE IT)" if on else
                   "MEMORY HIDDEN (TAP THE LOGO 3 TIMES TO BRING IT BACK)", 4)
        log("memory: the MEMORY tab %s (%s)" % ("shown" if on else "hidden", why))

    def _press_memory(self, i, held):
        """MEMORY: a card turns (a pair found: a chime, all pairs: three notes); NEW GAME deals again, held while a
        game is under way so a slip doesn't end it."""
        from handdeck import memory
        m = self.memory()
        if not isinstance(i, int):
            return "done"
        if i < memory.CARDS:
            r = m.tap(i)
            if r in ("match", "won") and self.cfg.get("click"):
                SOUNDS.play("mem_won" if r == "won" else "mem_match", 20)
            return "done"
        if i == memory.NEW_GAME:
            if m.playing() and not held:
                self.toast("HOLD NEW GAME TO START AGAIN (THIS GAME ISN'T FINISHED)", 4)
                return "hold"
            m.new_game()
            m.show(True)
            log("memory: a new game")
        return "done"

    def open_bplist(self, part=None):
        """The BLUEPRINTS list at its first page, or at the first page of a part of it ("recent", say). You leave it
        by the tab bar: < BACK is a page back (Šogi, 1.0.4-test.6: BACK threw him out of the list)."""
        self.ui["page"], self.ui["bp_page"] = "BPLIST", 0
        if part:
            self.ui["bp_page"] = next((i for i, p in enumerate(self._bp_plan()) if p[1] == part), 0)
        panel.LAYOUT.show_tab(model.BP_TAB)

    def _bp_plan(self):
        m = model.strip_data(self.tele.frame).get("msn") if self.tele.frame is not None else None
        return panel.bp_plan(m, panel.BP is not None and panel.BP.state in ("starting", "scanning"))

    def hold_for(self, target):
        """Seconds to hold a key: the handle half a second (a laser shot grabs at once), others HOLD TIME."""
        if target and target[0] == "side":
            return self._on_side(target[1], lambda: self.hold_for(target[2]))
        if target and target[0] == "move":
            return 0.5                     # a fingertip on the handle: half a second, so a brush doesn't move it
        if target and target[0] == "btn" and self.ui["page"] == "SET":
            a = panel.set_action(target[1], self.ui["set_page"])
            if a and a[0] in ("inc", "dec") and a[1] in settings.HOLD_KEYS:
                return max(self.cfg["hold_s"], 1.0)    # WINDOW / START WITH STEAMVR never flip by a brush
        if target and target[0] == "btn" and self.ui["page"] == "BPLIST" and panel.bp_action(target[1]) == ("reset",):
            return 3.0                     # EMPTY LIST: three seconds (Šogi, 1.0.4-test.6: not by a slip)
        if target and target[0] == "bprow":
            return max(self.cfg["hold_s"], 1.0)      # a blueprint row: never marked by a brush
        if target and target[0] == "btn" and self.ui["page"] == model.MEM_TAB:
            return max(self.cfg["hold_s"], 1.0)      # NEW GAME while a game is under way
        if target and target[0] == "btn" and self.ui["page"] in model.PAGES:
            p = model.PAGES[self.ui["page"]]
            b = p[target[1]] if isinstance(target[1], int) and 0 <= target[1] < len(p) else None
            if b and b.get("kind") in ("open", "web"):
                return max(self.cfg["hold_s"], 1.5)  # the first time an Open key opens something: a real hold
        return self.cfg["hold_s"]

    def _label(self, i):
        if self.ui["page"] == "SET":
            a = panel.set_action(i, self.ui["set_page"])
            return " ".join(str(x) for x in a) if a else "SET"
        if self.ui["page"] == "BPLIST":
            a = panel.bp_action(i)
            return "blueprints " + " ".join(str(x) for x in a) if a else "BLUEPRINTS"
        if self.ui["page"] == model.MEM_TAB:
            return "memory " + ("card %d" % (i + 1) if i < 12 else ("new game", "moves", "time", "best")[i - 12])
        page = model.PAGES[self.ui["page"]]
        return page[i]["label"] if i < len(page) and page[i] else "empty slot"

    def _disp_sig(self, page):
        """What a side page's gauges and lights show (it is drawn again when that changes)."""
        if not any(b and b["kind"] in model.LIVE for b in page):
            return None
        from handdeck import values
        fr = self.tele.frame
        return (repr(model.strip_data(fr)), repr(model.info_view(fr).get("qt")),
                tuple((values.text(b["field"], values.raw(fr, b["field"])), values.level(b["field"], values.raw(fr, b["field"])))
                      if b and b["kind"] in ("gauge", "annunciator") and b["field"] != "qt" else None for b in page))

    def reset_hands(self):
        for h in self.hands.values():
            h.update(state="far", target=None)

    def plugin_ctx(self, target):
        """The plugin key (its ctx) at a target of the panel or a side page, or None."""
        if not target:
            return None
        page, t = model.PAGES.get(self.ui["page"], []), target
        if target[0] == "side":
            e = panel.side_entry(target[1])
            if e is None:
                return None
            page, t = model.PAGES.get(e["page"], []), target[2]
        if t and t[0] == "btn" and isinstance(t[1], int) and 0 <= t[1] < len(page):
            b = page[t[1]]
            return b.get("ctx") if b and b.get("kind") == "plugin" else None
        return None

    def _live_sig(self, pages):
        """What the plugin keys and the moving icon pack pictures of these pages show now."""
        ctxs, anim = [], []
        for name in pages:
            for b in model.PAGES.get(name, []):
                if not b:
                    continue
                if b.get("kind") == "plugin":
                    ctxs.append(b["ctx"])
                if b.get("kind") == "multi" and b.get("switch") and self.plugins is not None:
                    anim.append(("multi", b["ctx"], self.plugins.multi_state(b["ctx"], b.get("state", 0))))
                ic = b.get("icon")
                if ic and icons.animated(ic):
                    anim.append(icons.frame_no(ic))
        if not ctxs and not anim:
            return None
        return (self.plugins.sig(ctxs) if self.plugins is not None and ctxs else None, tuple(anim))

    def signature(self):
        page = model.PAGES.get(self.ui["page"], [])
        views = tuple(model.button_view(b, self.tele.frame, self.tele.allowed)[:2] if b else None for b in page)
        ship = self.tele.frame.vehicle.state.name if self.tele.frame is not None and self.tele.frame.HasField("vehicle") else ""
        hold = (self.ui["hold"][0], round(self.ui["hold"][1], 1)) if self.ui["hold"] else None
        toast = self.ui["toast"] if time.time() < self.ui["toast_until"] else ""
        disp = any(b and b["kind"] in model.LIVE for b in page)     # 1.0.4-test.8: grey keys drew it 15 times a second
        info = None
        if disp:
            from handdeck import values
            fr = self.tele.frame
            info = (repr(model.strip_data(fr)), repr(model.info_view(fr).get("qt")),
                    tuple((values.text(b["field"], values.raw(fr, b["field"])), values.level(b["field"], values.raw(fr, b["field"])))
                          if b and b["kind"] in ("gauge", "annunciator") and b["field"] != "qt" else None for b in page),
                    tuple(sorted((str(k), v) for k, v in self.ui.get("views", {}).items())))
        # redraw for blinking only while a warning light really flashes
        flashing = bool(info) and any(x and str(x[1]).endswith("blink") for x in info[2])
        blink = int(time.time() * 3) % 2 if flashing else 0
        mem = None
        if self.mem is not None:
            self.mem.show(self.ui["page"] == model.MEM_TAB)
            if self.ui["page"] == model.MEM_TAB:
                mem = self.mem.sig()
        st = self.tele.status
        if st not in ("streaming", "demo") and self.ui["page"] not in model.SPECIAL:
            blink = int(time.time() * 8)                       # the stand-by animation
        elif time.time() - self.ui.get("linked_at", 0) < 2.6:
            blink = ("linked", int(time.time() - self.ui["linked_at"] > 2.5))
        cal = self.ui.get("calib")
        if cal:
            blink = (cal["step"], round(cal.get("prog", 0), 1), cal.get("msg"), cal.get("stage"), len(cal.get("dips") or []),
                     panel.calib_left(cal) if cal.get("stage") != "press" else 0)     # the CANCEL key counts down
        b = panel.BP
        bp = (b.state, b.progress, len(b.owned), len(b.denied), len(b.session), b.log_contract,
              math.ceil(b.undo_left()), b.today()) if b is not None else None   # UNDO counts down; (YOU) ends with the day
        left = panel.LAYOUT.bpnew_until - time.time()
        band = (int(left), panel.LAYOUT.bpnew_name) if left > 0 else None
        sides = None
        if panel.SIDES_ON and panel.side_count():
            sides = []
            for where in ("left", "right"):
                for e in panel.SIDES[where]:
                    sp = model.PAGES.get(e["page"], [])
                    sides.append((where, e["page"], e["layout"].view,
                                  tuple(model.button_view(b, self.tele.frame, self.tele.allowed)[:2] if b else None for b in sp),
                                  self._disp_sig(sp)))
            sides = tuple(sides)
        return (sides, self.ui.get("handles"), self.ui.get("handle_hot"),
                self.ui["page"], self.ui["hover"], self.ui["pressed"], hold, toast, views, ship, self.tele.status, info, blink,
                self.tele.allowed is not None, self.ui["set_page"], tuple(sorted(self.ui["values"].items())),
                self.ui["locked"], self.ui["moving"], self.ui.get("move_msg"), round(self.ui.get("move_frac") or 0, 1),
                self.ui.get("bp_page"), self.ui.get("update_to"), bp, band, panel.LAYOUT.view, len(panel.LAYOUT.groups), mem,
                self.ui.get("hdr_alert"), (self.ui.get("phone_qr") or {}).get("url"),
                self._live_sig([self.ui["page"]] + ([e["page"] for w in ("left", "right") for e in panel.SIDES[w]]
                                                    if panel.SIDES_ON and panel.side_count() else [])))


class Resizer:
    """The panel's edges and corners like a window's, by hand: a fingertip near an edge shows gold handles; pinch
    one (thumb and index finger together) and pull. A side edge pulled out puts another page beside the panel
    (SIDE PAGES, 3 pages in all; push it back and the page goes), a corner makes the panel bigger or smaller (SET
    SIZE). Only while the panel is in front of you (not on the arm)."""
    NEAR_PX = 70          # a fingertip this close to an edge (panel pixels, about 3.5 cm) shows the handles
    GRAB_PX = 60          # a pinch this close to a handle takes it (not over the keys)
    PINCH_ON, PINCH_OFF = 0.025, 0.045
    ALL = frozenset(("left", "right", "corner-lt", "corner-rt", "corner-lb", "corner-rb"))

    def __init__(self, cfg):
        self.cfg = cfg
        self.on = None
        self.pinch_since = {}
        self.shown_since = None
        self.on_sides = None        # main(): the side pages changed (saved, the SET value follows)
        self.on_size = None         # main(): the size changed (saved, SET SIZE follows)
        self.toast = None

    @staticmethod
    def handle_at(vr, u, v, z, px):
        """The handle at (u, v) (panel pixels; side pages beyond 0..W) with the point z in front, or None."""
        if not (-0.05 < z < 0.10) or vr.tex_w is None:
            return None
        x0, x1, y1 = -vr.main_x0, vr.tex_w - vr.main_x0, vr.tex_h
        nx0, nx1 = abs(u - x0) < px, abs(u - x1) < px
        ny0, ny1 = abs(v) < px, abs(v - y1) < px
        if (nx0 or nx1) and (ny0 or ny1):
            return "corner-%s%s" % ("l" if nx0 else "r", "t" if ny0 else "b")
        if 0.15 * y1 < v < 0.85 * y1:
            if nx1:
                return "right"
            if nx0:
                return "left"
        return None

    def update(self, vr, deck, tips, now, allowed):
        """One frame. Returns True while a handle is held (no key presses meanwhile)."""
        if not allowed:
            if self.on:
                self.end(vr, deck, "panel gone")
            deck.ui["handles"] = deck.ui["handle_hot"] = None
            self.shown_since = None
            return False
        if self.on:
            return self._drag(vr, deck, now)
        near = None
        for side, p in tips.items():
            u, v, z, _inside = vr.to_panel(p)
            near = near or self.handle_at(vr, u, v, z, self.NEAR_PX)
        grab = None
        for side, pv in list(vr.pinch.items()):
            if pv[0] >= self.PINCH_ON:
                self.pinch_since.pop(side, None)
                continue
            u, v, z, _inside = vr.to_panel(pv[1])
            h = self.handle_at(vr, u, v, z, self.GRAB_PX)
            if h is None:
                self.pinch_since.pop(side, None)
                continue
            near = h
            was = self.pinch_since.get(side)
            if was is None or was[0] != h:
                self.pinch_since[side] = (h, now)
            elif now - was[1] >= 0.15 and self.shown_since and now - self.shown_since >= 0.2:
                grab = (side, h, pv[1], u)
        if near:
            self.shown_since = self.shown_since or now
        else:
            self.shown_since = None
        deck.ui["handles"] = self.ALL if near else None
        deck.ui["handle_hot"] = near
        if grab:
            self.start(vr, deck, *grab, now=now)
            return True
        return False

    def start(self, vr, deck, side, handle, p, u, now):
        s = vr.px_m()
        x0, x1, y0, y1 = vr.side_bounds_m()
        if handle.startswith("corner"):
            ox = x1 if handle[7] == "l" else x0          # the opposite corner stays where it is
            oy = y0 if handle[8] == "t" else y1
            m = vr.panel_m
            opp = m[:, 3] + m[:, 0] * ox + m[:, 1] * oy
            loc = m[:, :3].T @ (p - opp)
            self.on = {"side": side, "handle": handle, "opp": opp, "d0": max(float(np.hypot(loc[0], loc[1])), 0.05),
                       "w0": self.cfg["width_m"], "lost": None, "t0": now}
        else:
            self.on = {"side": side, "handle": handle, "u0": u, "n0": len(panel.SIDES[handle]), "lost": None,
                       "t0": now, "step": (panel.W + panel.SIDE_GAP) * 1.0}
        deck.ui["handle_hot"] = handle
        deck.reset_hands()
        log("handle taken: %s (%s hand, pinch)%s" % (handle, side, "" if handle.startswith("corner") else
                                                    ", %d side page(s) there" % self.on["n0"]))
        _ = s

    def _drag(self, vr, deck, now):
        m = self.on
        deck.ui["handles"], deck.ui["handle_hot"] = self.ALL, m["handle"]
        deck.ui["hover"] = deck.ui["pressed"] = deck.ui["hold"] = None
        pv = vr.pinch.get(m["side"])
        if pv is None:
            m["lost"] = m["lost"] or now
            if now - m["lost"] > 0.5:
                self.end(vr, deck, "hand lost")
                return False
            return True
        m["lost"] = None
        if pv[0] > self.PINCH_OFF:
            self.end(vr, deck, "let go")
            return False
        if m["handle"].startswith("corner"):
            pm = vr.panel_m
            loc = pm[:, :3].T @ (pv[1] - m["opp"])
            k = max(float(np.hypot(loc[0], loc[1])), 0.02) / m["d0"]
            lo, hi, st = settings.BY_KEY["width_m"][5]
            w = round(min(hi, max(lo, m["w0"] * k)), 3)
            if abs(w - self.cfg["width_m"]) >= 0.002:
                keep = pm[:, :3].T @ (m["opp"] - pm[:, 3])
                vr.resize_live(w, keep)
                if self.toast:
                    self.toast("SIZE %d cm" % round(w * 100), 1.0)
            return True
        u = vr.to_panel(pv[1])[0]
        d = (u - m["u0"]) if m["handle"] == "right" else (m["u0"] - u)
        other = len(panel.SIDES["left" if m["handle"] == "right" else "right"])
        want = max(0, min(panel.MAX_SIDES - other, m["n0"] + int(math.floor(d / m["step"] + 0.6))))
        have = len(panel.SIDES[m["handle"]])
        if want != have:
            while len(panel.SIDES[m["handle"]]) < want:
                panel.side_add(m["handle"], deck.ui["page"])
            while len(panel.SIDES[m["handle"]]) > want:
                panel.side_remove(m["handle"])
            # the pages beside it changed: the panel itself stays put, so the pinch point keeps its place
            n = 1 + panel.side_count()
            log("side pages: %d page%s in all (%s edge pulled)" % (n, "s" if n > 1 else "", m["handle"]))
            if self.toast:
                self.toast("%d PAGES" % n if n > 1 else "ONE PAGE", 1.2)
            if self.on_sides:
                self.on_sides()
        return True

    def end(self, vr, deck, why):
        m = self.on
        self.on = None
        self.pinch_since = {}
        deck.ui["handle_hot"] = None
        if m and m["handle"].startswith("corner"):
            log("panel size: %d cm (%s)" % (round(self.cfg["width_m"] * 100), why))
            if self.on_size:
                self.on_size()
        else:
            log("handle let go (%s)" % why)


PIN_S = 2.0          # hold the moving panel still this long and it is pinned where it is
PIN_MOVE_M = 0.04    # ... "still": the hand (averaged over PIN_AVG_S) stays within this of where it stopped
PIN_AVG_S = 0.3
PIN_TWITCH_S = 0.25  # a twitch or a tracking jump shorter than this doesn't start the count again


class Mover:
    """Moving the panel: pinch its handle (thumb and index together), or hold the handle with a fingertip.
    A pinch drops the panel when you open your fingers; a held fingertip drops it when it stays still for a second."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.on = None
        self.on_moved = None
        self.on_start = None
        self.snap = None              # fist next to the watch? (then opening it puts the panel back on the arm)
        self.toast = None
        self.detached = lambda: False
        self.dropped_at = 0.0
        self.msg = None               # (text, 0..1 pinning) shown across the panel while it moves
        self.gun_ray = lambda side: None
        self.on_cancel = None
        self.on_snap = None
        self.on_drop = None           # put down after a real move (an arm panel taken off the arm is then IN FRONT)
        self._closed = {}
        self._closed_at = {}
        self._why_t = 0.0

    def try_pinch(self, vr):
        if self.cfg["locked"] or self.on:
            return False
        # a fist closed on the panel grabs it (wherever on the panel); opening the hand puts it down
        now = time.time()
        for side in ("right", "left"):
            if side == self.cfg["anchor"] and not self.detached():
                continue                  # the hand that carries the panel doesn't grab it while it is on the arm
            fs = vr.fist(side, now)
            was = self._closed.get(side)
            self._closed[side] = fs[0] if fs else False
            if fs and fs[0] and not was:
                self._closed_at[side] = now
            # a hand that closed in the last half second grabs as soon as it is on the panel (closing a little
            # before the hand gets there, or pushing it a bit through the panel, still counts)
            # closed for at least 0.12 s (a flicker of the tracking is not a fist), and not more than 0.6 s ago
            if fs and fs[0] and 0.12 < now - self._closed_at.get(side, 0) < 0.6:
                u, v, z, inside = vr.to_panel(fs[1])
                if -0.12 < z < 0.12 and -80 - vr.main_x0 < u < vr.tex_w - vr.main_x0 + 80 and -80 < v < vr.tex_h + 80:
                    self._closed_at[side] = 0
                    self.start(side, "fist", fs[1], vr)
                    return True
                if now - self._closed_at.get(side, 0) > 0.55 and now - self._why_t > 3 and abs(z) < 0.4:
                    self._why_t = now           # for the log: a fist near the panel that did not grab, and why
                    log("%s fist near the panel, not grabbed: %.0f cm %s it, %s" % (
                        side, abs(z) * 100, "in front of" if z > 0 else "behind",
                        "over the panel" if -80 - vr.main_x0 < u < vr.tex_w - vr.main_x0 + 80 and -80 < v < vr.tex_h + 80 else "beside it"))
        # (no pinch grab any more: pressing a key near the top bar with thumb and finger close grabbed the panel
        # by mistake; the fist does it, and a fingertip held on the handle)
        return False

    def start(self, side, mode, pt, vr, dev=None):
        now = time.time()
        if self.on_start:
            self.on_start()
        self.on = {"side": side, "mode": mode, "offset": vr.panel_m[:, 3] - pt, "anchor": pt, "still_since": now,
                   "start_m": vr.panel_m.copy(), "was_detached": self.detached(),
                   "lost": None, "dev": dev, "t0": now, "seen_down": False}
        self.msg = ("MOVING: HOLD STILL TO PIN IT", 0.0)
        if mode == "ray":
            # shot with a laser (controller or finger gun): the panel hangs on the beam where it was hit, swings
            # with it, goes further when you push your hand forward (and closer when you pull it back), until you
            # shoot again
            m = self.on
            if dev is not None:
                dm = vr.device_m(dev)
                o, R = dm[:, 3], dm[:, :3]
                loc = R.T @ (pt - o)
                m["dist0"] = max(float(np.linalg.norm(loc)), 0.1)
                m["dirl"] = loc / m["dist0"]
                m["dir0"] = R @ m["dirl"]
            else:
                g = self.gun_ray(side)
                o = g["o"]
                m["dist0"] = max(float(np.linalg.norm(pt - o)), 0.1)
                m["dir0"] = (pt - o) / m["dist0"]
            m["o0"], m["released"], m["trig"] = o, False, True
            self.msg = (("PULL THE TRIGGER AGAIN" if dev is not None else "SHOOT AGAIN") + " TO PIN IT \u00b7 PUSH YOUR HAND = FURTHER", 0.0)
        log("moving the panel (%s)" % ("laser, device %s" % dev if mode in ("laser", "ray") and dev is not None else
                                       "%s, %s hand" % ({"pinch": "pinch", "fist": "fist", "ray": "finger gun"}.get(mode, "held handle"), side)))

    def update(self, vr, tips):
        """Moves the panel with the hand. Returns True while moving."""
        m = self.on
        if not m:
            return False
        now = time.time()
        if m["mode"] == "ray":
            if m["dev"] is not None:
                dm = vr.device_m(m["dev"])
                if dm is None:
                    return True
                o, d = dm[:, 3], dm[:, :3] @ m["dirl"]
                trig = vr.trigger_down(m["dev"])
            else:
                g = self.gun_ray(m["side"])
                if g is None:                 # the finger gun is lost for a moment: the panel waits where it is
                    return True
                o, d, trig = g["o"], g["d"], g["trigger"]
            if trig is False:
                m["released"] = True
            elif trig and m["released"] and not m["trig"]:
                m["trig"] = True
                return self.drop(vr, "shot again")
            m["trig"] = bool(trig)
            dist = max(0.15, m["dist0"] + 3.0 * float((o - m["o0"]) @ m["dir0"]))
            vr.move_panel(o + d * dist + m["offset"])
            return True
        if m["mode"] == "laser":          # the panel follows the controller until the laser button is let go
            dm = vr.device_m(m["dev"])
            pt = dm[:, 3] if dm is not None else None
            down = vr.trigger_down(m["dev"])
            if down:
                m["seen_down"] = True
            elif down is False and m.get("seen_down"):
                return self.drop(vr)          # let go: put down, even if the panel's own "button up" got lost
        elif m["mode"] == "fist":          # follows the closed hand; opening it puts the panel down
            fs = vr.fist(m["side"], now)
            if fs is not None and not fs[0]:
                if m.get("near") and self.on_snap:      # opened next to the watch: back onto the arm
                    self.on = None
                    self.on_snap()
                    return False
                if now - m["t0"] < 0.4:                 # closed and opened at once: an accident, undo it
                    self.on = None
                    self.msg = None
                    vr.restore_panel(m["start_m"])
                    log("fist opened at once: panel left where it was (%s hand)" % m["side"])
                    if self.on_cancel:
                        self.on_cancel(m["was_detached"])
                    return False
                return self.drop(vr)
            pt = fs[1] if fs is not None else None
            if self.snap is not None:
                m["near"] = self.snap(pt)
        elif m["mode"] == "pinch":
            pv = vr.pinch.get(m["side"])
            if pv is not None and pv[0] > 0.045:
                return self.drop(vr)
            pt = pv[1] if pv is not None else None
        else:
            pt = tips.get(m["side"])
        if pt is None:
            m["lost"] = m["lost"] or now
            if now - m["lost"] > 0.6:
                return self.drop(vr)
            return True
        m["lost"] = None
        # every way of moving by hand: hold still PIN_S seconds and the panel is pinned there (a countdown shows it).
        # "Still" goes by where the hand is on average over the last PIN_AVG_S, and only a move that lasts longer
        # than PIN_TWITCH_S starts the count again: a shaky hand or a tracking jump doesn't
        hist = m.setdefault("hist", [])
        hist.append((now, pt))
        while hist and now - hist[0][0] > PIN_AVG_S:
            hist.pop(0)
        avg = np.mean([h[1] for h in hist], axis=0)
        if np.linalg.norm(avg - m["anchor"]) > PIN_MOVE_M:
            if m.get("away") is None:
                m["away"] = now
            elif now - m["away"] >= PIN_TWITCH_S:
                m["anchor"], m["still_since"], m["away"] = avg, now, None
        else:
            m["away"] = None
        still = now - m["still_since"]
        if still > PIN_S:
            return self.drop(vr, "held still")
        how = {"fist": "OPEN YOUR HAND", "laser": "LET GO"}.get(m["mode"], "")
        if still > 0.35:
            self.msg = ("PINNING IT HERE  %d" % (int(PIN_S - still) + 1), (still - 0.35) / (PIN_S - 0.35))
        else:
            self.msg = ("MOVING: HOLD STILL TO PIN IT" + (" (OR %s)" % how if how else ""), 0.0)
        # the panel follows the hand (or finger, or controller) every way: sideways, up and down, further away and
        # closer; holding still pins it
        vr.move_panel(pt + m["offset"])
        return True

    def drop(self, vr, why=None):
        self.on = None
        self.msg = None
        self.dropped_at = time.time()
        if why:
            log("panel put down (%s)" % why)
        if self.on_drop:
            self.on_drop()
        off = vr.panel_offsets()
        if off:
            for key, val in zip(("forward_m", "right_m", "down_m"), off):
                self.cfg[key] = round(val, 3)
                settings.save(self.cfg["cfg_path"], "panel", key, "%.3f" % val)
            log("panel put down: %.2f m ahead, %.2f m right, %.2f m down (saved)" % off)
            if self.on_moved:
                self.on_moved()
        return False


def end_our_python(pydir):
    """Ends the Python programs started from this HandDeck's own py folder (not this one, nothing else)."""
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.windll.kernel32
        pids = (wintypes.DWORD * 4096)()
        got = wintypes.DWORD()
        if not ctypes.windll.psapi.EnumProcesses(pids, ctypes.sizeof(pids), ctypes.byref(got)):
            return
        want = os.path.normcase(os.path.abspath(pydir)) + os.sep
        for pid in pids[: got.value // ctypes.sizeof(wintypes.DWORD)]:
            if pid in (0, os.getpid()):
                continue
            h = k32.OpenProcess(0x1000 | 0x0001, False, pid)      # QUERY_LIMITED_INFORMATION | TERMINATE
            if not h:
                continue
            try:
                buf = ctypes.create_unicode_buffer(1024)
                n = wintypes.DWORD(1024)
                if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) and \
                        os.path.normcase(buf.value).startswith(want):
                    k32.TerminateProcess(h, 0)
                    log("ended HandDeck process %d (it did not close by itself)" % pid)
            finally:
                k32.CloseHandle(h)
    except Exception as e:
        log("could not end HandDeck processes (%r)" % e)


def quest_at_panel(vr, points, visible, was):
    """(side, depth) of the Quest hand or controller (QUEST HANDS on AUTO) nearest the visible panel while one is at
    touch distance, else None. points come from the poses alone (vr.quest_points), so they don't jump when SteamVR's
    laser goes on or off. In: 15 cm in front of the panel to 10 cm behind it, 8 cm round it; once in, it stays in
    till 25 cm in front, 20 cm behind or 15 cm round it."""
    if not (visible and points):
        return None
    best = None
    for side, p in points.items():
        if p is None:
            continue
        if was:
            ok = vr.near_panel(p, front=0.25, margin=0.15, back=0.20)
        else:
            ok = vr.near_panel(p, front=0.15, margin=0.08, back=0.10)
        if ok:
            d = vr.panel_depth(p)
            if best is None or abs(d) < abs(best[1]):
                best = (side, d)
    return best


class LaserGate:
    """When SteamVR's own laser is on the panel.

    On while a controller is in use, or while its laser was on the panel in the last 3 s (a controller lying still
    while you read), off only after 1 s without either: turning it off makes SteamVR send "leave", and a laser that
    followed the hover blinked on and off. Not for a Quest whose devices are both hands: then it goes off at once
    (in 0.9.17 the "laser on the panel lately" rule kept it on 10 s after the controller was put down, and the
    hands got no finger data meanwhile). Off while a Quest hand or controller is at touch distance, so SteamVR sends
    the finger data again: it stays "at the panel" at least 1.5 s and leaves only after 0.5 s out of the wider zone,
    so it can't blink."""
    HOLD_S = 1.5
    AWAY_S = 0.5

    def __init__(self, log):
        self.log = log
        self.want = -1e9
        self.seen = -1e9
        self.near = None          # (side, depth) at the panel, or None
        self.near_t = -1e9
        self.in_t = -1e9

    def saw_laser(self, now):
        self.seen = now

    def update(self, now, ctl_active, free_hands, at_panel, inside=None, matters=True):
        """at_panel: quest_at_panel() with was=False (the touch zone); inside: with was=True (the wider zone).
        matters: a controller works (only then the switching is logged). True: SteamVR's laser on the panel."""
        if ctl_active or (now - self.seen < LASER_SEEN_S and not free_hands):
            self.want = now
        if self.near is None:
            if at_panel is not None:
                self.near, self.near_t, self.in_t = at_panel, now, now
                if matters:
                    self.log("Quest %s hand at the panel (%.0f cm in front): SteamVR laser off, the finger data comes "
                             "in" % (at_panel[0], 100 * at_panel[1]))
        else:
            keep = inside if inside is not None else at_panel
            if keep is not None:
                self.in_t = now
                self.near = keep
            elif now - self.near_t >= self.HOLD_S and now - self.in_t >= self.AWAY_S:
                if matters:
                    self.log("Quest %s hand away from the panel again (after %.1f s)" % (self.near[0], now - self.near_t))
                self.near = None
        if self.near is not None:
            self.want = -1e9
            self.seen = -1e9          # a laser seen before doesn't bring it back the moment the hand leaves
        return now - self.want < LASER_OFF_S


DESK_MUTEX = "Local\\ShoGyHandDeckDesktop"     # held while a HandDeck runs without VR


class NoSteamVR(Exception):
    """SteamVR isn't running. HandDeck then never calls OpenVR: starting an overlay app starts SteamVR."""


def _kernel32():
    import ctypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateMutexW.restype = k.OpenMutexW.restype = k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    return k


def instance_hold(name):
    """A named mutex this HandDeck holds while it runs without VR, so a new one can find it."""
    return _kernel32().CreateMutexW(None, False, name) if sys.platform == "win32" else None


def instance_release(h):
    if h and sys.platform == "win32":
        _kernel32().CloseHandle(h)


def instance_other(name):
    """True when another HandDeck holds that mutex."""
    if sys.platform != "win32":
        return False
    k = _kernel32()
    h = k.OpenMutexW(0x00100000, False, name)        # SYNCHRONIZE: only to see whether it is there
    if h:
        k.CloseHandle(h)
        return True
    return False


def instance_wait(name, restarted):
    """Another HandDeck runs without VR: ask it to close (not the one that just restarted us: it closes by itself)
    and wait until it has, up to 6 s. True when there was one."""
    if not instance_other(name):
        return False
    if not restarted:
        try:
            with open(TAKEOVER, "w") as f:
                f.write(str(os.getpid()))
        except OSError:
            pass
    for _ in range(60):
        time.sleep(0.1)
        if not instance_other(name):
            break
    return True


def steamvr_running():
    """Is SteamVR's server running? Looked up in the process list: cheap, and it never starts SteamVR."""
    if sys.platform != "win32":
        return True
    import ctypes
    import ctypes.wintypes as wt

    class PE(ctypes.Structure):
        _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                    ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                    ("szExeFile", ctypes.c_wchar * 260)]
    k = _kernel32()
    snap = k.CreateToolhelp32Snapshot(0x2, 0)
    if not snap or snap == ctypes.c_void_p(-1).value:
        return False                  # can't tell: look again in 2 s (1.0.0 said yes, and could start SteamVR)
    try:
        pe = PE()
        pe.dwSize = ctypes.sizeof(PE)
        ok = k.Process32FirstW(ctypes.c_void_p(snap), ctypes.byref(pe))
        while ok:
            if pe.szExeFile.lower() == "vrserver.exe":
                return True
            ok = k.Process32NextW(ctypes.c_void_p(snap), ctypes.byref(pe))
        return False
    finally:
        k.CloseHandle(snap)


def crash_message(t, v):
    """HandDeck stopped by an error: say so on the screen (1.0.1 closed without a word, and it looked as if it
    didn't start at all). The details stay in HandDeck_log.txt. Not for Ctrl+C, and not outside Windows."""
    if sys.platform != "win32" or t in (KeyboardInterrupt, SystemExit):
        return
    try:
        import ctypes
        what = ("%s: %s" % (t.__name__, v))[:300]
        text = ("HandDeck %s stopped because of an error:\n\n%s\n\nThe details are in HandDeck_log.txt in the HandDeck "
                "folder (right-click the Start menu entry \"HandDeck folder\").\n\nThe version before this one: "
                "https://github.com/Shogy-hr/HandDeck/releases\nPlease tell us: https://shogy-hr.com/handdeck/feedback"
                % (VERSION, what))
        ctypes.windll.user32.MessageBoxW(None, text, "HandDeck", 0x10 | 0x10000)     # MB_ICONERROR | MB_SETFOREGROUND
    except Exception:
        pass


def stop_requested(started):
    """STOP HANDDECK (tray icon of another copy, Start menu, uninstaller) asked every HandDeck to close."""
    try:
        if os.path.getmtime(TAKEOVER) > started:
            with open(TAKEOVER) as f:
                return f.read().startswith("stop ")
    except OSError:
        pass
    return False


def _msgbox(text):
    try:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "HandDeck (ShoGy-HR)", 0x40 | 0x10000)   # info, in front
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--demo", action="store_true", help="use a built-in pretend game instead of Star Citizen")
    ap.add_argument("--preview", metavar="PNG", help="draw the panel once to a PNG and quit (no VR)")
    ap.add_argument("--steamvr", action="store_true", help="started by SteamVR (START WITH STEAMVR)")
    ap.add_argument("--restarted", action="store_true", help="started by RESTART HANDDECK: wait for the old copy to close")
    ap.add_argument("--updated", action="store_true", help="started by the setup after an update")
    ap.add_argument("--after-vr", action="store_true", help="SteamVR closed: back to the desktop (waits until it is gone)")
    ap.add_argument("--winstart", action="store_true", help="started with Windows (START WITH WINDOWS): quiet, in the tray")
    ap.add_argument("--stop", action="store_true", help="close every running HandDeck (SteamVR and the game keep running)")
    ap.add_argument("--force", action="store_true", help="with --stop (the uninstaller): end a HandDeck of this folder "
                    "that did not close by itself")
    args = ap.parse_args()
    if args.stop:
        with open(TAKEOVER, "w") as f:
            f.write("stop %d" % os.getpid())
        for _ in range(10):        # wait (up to 5 s) until a running HandDeck says it has closed
            time.sleep(0.5)
            try:
                if open(TAKEOVER).read().startswith("stopped"):
                    break
            except OSError:
                break
        else:
            if args.force:
                end_our_python(os.path.join(HOME, "py"))
        if args.force:                  # the uninstaller: START WITH WINDOWS goes with HandDeck
            # (no import here: a local import made winstart a local name of main(), and 1.0.1 stopped at its start)
            if winstart.ours(winstart.current()):
                winstart.apply(False)
        return
    if args.updated:
        args.restarted = True
    if args.after_vr:
        # the HandDeck that was in VR started us as it closed: wait until SteamVR has really gone, so nothing here
        # talks to it while it closes (that could start it again)
        for _ in range(60):
            if not steamvr_running():
                break
            time.sleep(0.5)

    no_quick_edit()
    import threading
    import traceback

    def _hook(t, v, tb):
        log("HandDeck stopped by an error:\n" + "".join(traceback.format_exception(t, v, tb)).rstrip())
        crash_message(t, v)
    sys.excepthook = _hook
    threading.excepthook = lambda a: log("error in %s:\n%s" % (a.thread.name if a.thread else "a thread",
                                         "".join(traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)).rstrip()))
    log("=== HandDeck start === version %s" % VERSION)
    cfg = load_cfg()
    log("main hand: %s%s" % (cfg["primary_hand"], "; started by SteamVR" if args.steamvr else ""))
    mock = None
    if args.demo:
        from handdeck.mock_game import MockGame
        mock = MockGame(port=0)
        cfg["address"], pas = "127.0.0.1:%d" % mock.port, mock.passphrase
        log("demo mode: pretend game on %s" % cfg["address"])
    else:
        pas = cfg["passphrase"] or find_passphrase(game_roots(cfg["game_dirs"]), log)
        if not pas:
            log("no telemetry passphrase found yet: in the game open Options > Comms, FOIP, VR & Head Tracking, "
                "set Game Telemetry and Game Telemetry Actions to Yes")
    tele = Telemetry(cfg["address"], pas, log)
    deck = Deck(cfg, tele)
    # STREAM DECK PLUGINS and ICON PACKS (CUSTOMIZE HANDDECK): the host starts a plugin only when a key uses it
    from handdeck import sdplugins, streamdeck as _sdm, icons as _icons0
    _icons0.HOME = HOME
    plug = sdplugins.Host(HOME, log, VERSION)
    deck.plugins = panel.PLUGINS = plug
    _sdm.PLUGIN_LOOKUP = plug.plugin_for_action
    _sdm.LOCKED = plug.locked_name          # plugins the Marketplace locked: their keys say they run only in the app
    from handdeck import iconpacks as _ipk                  # the pictures on your Stream Deck's keys come along
    _sdm.PICTURES = lambda raw, rel, name, tags: _ipk.keep_picture(HOME, raw, rel, name, tags)
    if plug.mans:
        log("plugins: %s" % ", ".join("%s %s" % (m.name, m.version) for m in plug.mans.values()))
    model.load_layout(os.path.join(HOME, "layout.json"), log)
    from handdeck import voices as _v
    try:                                         # HandDeck\voices: your own voices (with how to make them)
        os.makedirs(os.path.join(HOME, "voices"), exist_ok=True)
        rd = os.path.join(HOME, "voices", "VOICES_README.txt")
        if not os.path.exists(rd) or open(rd, encoding="utf-8").read() != _v.readme_text():
            with open(rd, "w", encoding="utf-8") as f:
                f.write(_v.readme_text())
    except OSError:
        pass
    for name in _v.packs(HOME):
        if name not in settings.VOICE_CHOICES:
            settings.VOICE_CHOICES.append(name)
    if len(settings.VOICE_CHOICES) > 2:
        log("your own voices: %s" % ", ".join(settings.VOICE_CHOICES[2:]))
    deck.ui["values"] = {k: cfg[k] for k in settings.BY_KEY if k in cfg}
    panel.apply_theme(cfg["theme"])
    sd = {"folder": None, "stamp": 0.0, "checked": 0.0}

    def load_deck(toast=False):
        """The Stream Deck pages: from the user's Stream Deck, deck.json, or StarDeck's standard pages."""
        from handdeck import streamdeck
        src, deck_, why = cfg["sd_source"], None, ""
        sd["folder"] = None
        try:
            if src == "sync":
                p = streamdeck.pick_profile(streamdeck.list_profiles(), cfg["sd_profile"])
                if p:
                    deck_ = streamdeck.clean(streamdeck.from_profile_dir(p[1]))
                    sd["folder"], sd["stamp"] = p[1], streamdeck.stamp(p[1])
                else:
                    why = "no Stream Deck profile with StarDeck keys on this PC"
            elif src == "file":
                with open(os.path.join(HOME, "deck.json"), encoding="utf-8") as f:
                    deck_ = streamdeck.clean(json.load(f))
                why = "" if deck_ else "deck.json is not a HandDeck deck"
            else:
                deck_ = streamdeck.load_standard(src)
        except (OSError, ValueError) as e:
            why = repr(e)
        if not deck_:
            deck_ = streamdeck.load_standard("plus")
            log("Stream Deck pages: %s; using StarDeck's standard Stream Deck + pages" % (why or "nothing found"))
        else:
            log("Stream Deck pages: %s (%s, %dx%d keys, %d dials, %d pages)" % (
                deck_.get("source", ""), deck_.get("deck"), deck_["cols"], deck_["rows"], deck_["dials"], len(deck_["pages"])))
        model.set_deck(deck_)
        if toast:
            deck.toast("STREAM DECK SYNCED" if sd["folder"] else "STREAM DECK PAGES")
        return deck_

    def apply_layout():
        model.set_style(cfg["layout"])
        model.MEM_ON = bool(cfg.get("memory"))
        model.CUSTOM_GROUPS = {"handdeck": model.parse_order(cfg.get("hd_order")),
                               "streamdeck": model.parse_order(cfg.get("sd_order"))}
        panel.relayout(deck.ui["page"])
        if deck.ui["page"] not in model.SPECIAL and deck.ui["page"] not in model.PAGES:
            deck.ui["page"] = model.first_page()
            panel.LAYOUT.show_tab(model.tab_of(deck.ui["page"]))
        deck.ctx = None
        deck.ui["views"] = {}
        cfg["panel_size"] = (panel.W, panel.H)
        if cfg["layout"] == "streamdeck":
            log("layout: Stream Deck (%s), panel picture %dx%d" % (model.DECK.get("name"), panel.W, panel.H))
        sync_plugins()

    def sync_plugins():
        """Every plugin key of the pages in use goes to the plugin host (it starts the plugins they need)."""
        keys = []
        cols, rows, _nd = model.shape()
        for name, page in model.PAGES.items():
            pc = cols if model.is_sd(name) else 4
            for i, b in enumerate(page):
                if b and b.get("kind") == "plugin":
                    keys.append({"ctx": b["ctx"], "plugin": b["plugin"], "action": b["action"], "page": name,
                                 "col": i % pc, "row": i // pc, "title": b.get("title"), "icon": b.get("icon"),
                                 "settings": b.get("settings")})
                elif b and b.get("kind") == "multi" and b.get("ctx"):
                    for li, lst in enumerate(b.get("lists") or []):
                        for si, st in enumerate(lst):
                            if st.get("plugin"):
                                keys.append({"ctx": _sdm.step_ctx(b["ctx"], li, si), "plugin": st["plugin"],
                                             "action": st["action"], "page": name, "col": i % pc, "row": i // pc,
                                             "settings": st.get("settings"), "in_multi": True})
        plug.set_layout(keys, cols if model.STYLE == "streamdeck" else 4, rows if model.STYLE == "streamdeck" else 4)
        if keys:
            log("plugins: %d key(s) of %d plugin(s) on the pages" % (len(keys), len({k["plugin"] for k in keys})))

    plug_err = {"t": 0.0}

    def plugins_pass(now, held):
        """Every pass: which plugin keys show, which a finger is still on, and the plugins' own work. A fault in the
        plugin part never stops HandDeck (it is written to the log, at most once a minute)."""
        if not plug.keys and not plug.procs:
            return
        try:
            vis = set()
            pages = [deck.ui["page"]]
            if panel.SIDES_ON and panel.side_count():
                pages += [e["page"] for where in ("left", "right") for e in panel.SIDES[where]]
            for name in pages:
                for b in model.PAGES.get(name, []):
                    if b and b.get("kind") == "plugin":
                        vis.add(b["ctx"])
                    elif b and b.get("kind") == "multi" and b.get("ctx"):    # its steps show with it
                        vis.update(_sdm.step_ctx(b["ctx"], li, si) for li, lst in enumerate(b.get("lists") or [])
                                   for si, st in enumerate(lst) if st.get("plugin"))
            plug.set_visible(vis)
            plug.hold({c for c in (deck.plugin_ctx(t) for t in held if t) if c}, now)
            plug.tick(now)
        except Exception:
            if now - plug_err["t"] > 60:
                plug_err["t"] = now
                log("plugins: error, carrying on:\n" + traceback.format_exc().rstrip())

    load_deck()
    apply_layout()
    panel.set_sides(cfg["side_left"], cfg["side_right"], deck.ui["page"])
    deck.ui["values"]["side_pages"] = panel.side_count()
    if panel.side_count():
        log("side pages: %s | panel | %s" % (", ".join(reversed(panel.side_names()[0])) or "-", ", ".join(panel.side_names()[1]) or "-"))

    def save_sides():
        """The side pages (how many, which page each shows) into config.ini; SET > SIDE PAGES follows."""
        left, right = panel.side_names()
        cfg["side_left"], cfg["side_right"] = left, right
        deck.ui["values"]["side_pages"] = len(left) + len(right)
        settings.save(cfg["cfg_path"], "panel", "side_left", ",".join(left))
        settings.save(cfg["cfg_path"], "panel", "side_right", ",".join(right))
    deck.on_side_change = save_sides
    imported = {}

    def import_profile(path):
        """Tray icon > Import Stream Deck profile ...: the chosen file (a profile exported from the Stream Deck app,
        or a HandDeck deck.json) becomes deck.json in the HandDeck folder; the panel switches to it (apply_import, on
        the main loop). Only reads that file."""
        from handdeck import streamdeck
        try:
            d = streamdeck.from_profile_file(path)
        except Exception as e:
            log("import: %s could not be read (%r)" % (os.path.basename(path), e))
            d = None
        if not d:
            tray.notify("HandDeck could not read that file as a Stream Deck profile.")
            return
        works, foreign = streamdeck.key_counts(d)
        d["source"] = "imported: %s" % d.get("name", "")
        with open(os.path.join(HOME, "deck.json"), "w", encoding="utf-8") as f:
            json.dump(d, f, indent=1)
        log("import: '%s' (%s, %d pages, %d keys that work, %d of other plugins) saved as deck.json" % (
            d.get("name"), d.get("deck"), len(d["pages"]), works, foreign))
        imported["deck"] = (d.get("name") or "profile", len(d["pages"]), works, foreign)

    def apply_import():
        """Switches the panel to an imported profile (main thread)."""
        imp = imported.pop("deck", None)
        if not imp:
            return
        for key, val in (("layout", "streamdeck"), ("sd_source", "file")):
            cfg[key] = deck.ui["values"][key] = val
            _k, sec, ini_key, _label, _kind, _spec = settings.BY_KEY[key]
            settings.save(cfg["cfg_path"], sec, ini_key, settings.ini_text(key, val))
        load_deck()
        apply_layout()
        name, pages, works, foreign = imp
        deck.toast("IMPORTED: %s" % name.upper()[:24], 4)
        if works == 0 and foreign:
            tray.notify("Imported '%s', but its keys are keyboard shortcuts or other plugins: HandDeck can only press "
                        "StarDeck keys, so they show greyed out." % name)
        else:
            tray.notify("Imported '%s': %d pages, %d keys that work%s. HandDeck shows it now (SET > STREAM DECK: "
                        "DECK.JSON)." % (name, pages, works, ", %d greyed out (other plugins)" % foreign if foreign else ""))

    def current_profile():
        """What HandDeck uses now, for CUSTOMIZE HANDDECK to open: the Stream Deck deck or your HandDeck pages."""
        if cfg["layout"] == "streamdeck" and model.DECK:
            d = json.loads(json.dumps(model.DECK))
            return {"kind": "deck", "name": d.get("name") or "Stream Deck", "data": d, "source": cfg["sd_source"],
                    "theme": cfg["theme"]}
        lay = {}
        try:
            with open(os.path.join(HOME, "layout.json"), encoding="utf-8") as f:
                lay = json.load(f)
        except (OSError, ValueError):
            pass
        return {"kind": "layout", "name": (lay or {}).get("name") or "HandDeck", "data": lay or {"pages": {}},
                "source": "layout.json" if lay else "HandDeck's own pages", "theme": cfg["theme"]}

    from handdeck import customize, icons as _icons
    from handdeck import mixer as mixermod

    def in_vr():
        """True while HandDeck runs in VR (SET's keys go to on_setting), False on the desktop."""
        try:
            return deck.on_setting is not None and deck.on_setting is not desk_setting
        except NameError:
            return False

    class WindowSettings:
        """CUSTOMIZE HANDDECK > SETTINGS: what the window shows (read from its own thread)."""

        @staticmethod
        def now(key):
            vals = deck.ui.get("values", {})
            if key == "side_pages":
                return panel.side_count()
            if key in ("desk_key", "nav"):
                return vals.get(key)
            if key == "ctl_off_s":
                return vals.get(key, cfg.get(key))
            return cfg.get(key)

        @staticmethod
        def devices():
            return mixermod.devices()

        def describe(self):
            skip = {} if os.path.exists(os.path.join(HOME, "deck.json")) else {"sd_source": ("file",)}
            return {"vr": in_vr(), "version": VERSION,
                    "pages": settings.window_list(self.now, in_vr(), self.devices(), skip)}

    _icons.MY_DIR = os.path.join(HOME, "icons")
    cz = customize.Customize(HOME, log, VERSION, current_profile, WindowSettings(), plug)
    plug.web = lambda: ("http://127.0.0.1:%d" % cz.port) if cz.start() else None    # web-page plugins run from it

    def sound_check():
        """TEST in Customize HandDeck (and a new SOUND OUTPUT): "HandDeck sound check." where the sounds play now."""
        for name in ("v_sound_check", "green", "click"):
            if SOUNDS.play(name, 99):
                return name
        return None

    def window_setting(key, direction):
        """A setting changed in CUSTOMIZE HANDDECK > SETTINGS: used just as SET uses it (main thread)."""
        if key == "sound_out":
            val = direction[1]
            cfg["sound_out"] = val
            settings.save(cfg["cfg_path"], "alerts", "sound_output", val)
            if SOUNDS.mixer is not None:
                SOUNDS.mixer.set_device(val)
            log("setting: sound_output = %s" % (val or "(Windows' default output)"))
            deck.toast("SOUND OUTPUT: %s" % (val.upper()[:26] if val else "WINDOWS DEFAULT"), 3)
            sound_check()
            return
        if key == "volume":
            val = direction[1]
            cfg["volume"] = val
            settings.save(cfg["cfg_path"], "alerts", "volume", str(val))
            if SOUNDS.mixer is not None:
                SOUNDS.mixer.volume = val / 100.0
            log("setting: volume = %d" % val)
            deck.toast("VOLUME: %d %%" % val, 2)
            sound_check()
            return
        if not in_vr() and key in settings.VR_ONLY:
            if key in settings.NEEDS_VR:
                return
            val = settings.step(key, cfg[key], direction)     # used when SteamVR starts (no VR here to show it)
            cfg[key] = deck.ui["values"][key] = val
            _k, sec, ini_key, _label, _kind, _spec = settings.BY_KEY[key]
            settings.save(cfg["cfg_path"], sec, ini_key, settings.ini_text(key, val))
            log("setting: %s = %s (Customize HandDeck; used in VR)" % (ini_key, settings.ini_text(key, val)))
            return
        if deck.on_setting is not None:
            deck.on_setting(key, direction)

    def apply_customize():
        """CUSTOMIZE HANDDECK saved something for HandDeck to use: switch the panel to it now (main thread)."""
        got = cz.take_apply()
        if not got:
            return
        kind, name = got
        if kind == "setting":
            window_setting(*name)
            return
        if kind == "sound_test":
            log("sound check (Customize HandDeck): %s on %s" % (sound_check() or "no sound",
                                                               cfg["sound_out"] or "Windows' default output"))
            return
        if kind == "plugins":                          # a plugin added or removed: its keys work (or go grey) now
            model.reset_layout()
            model.load_layout(os.path.join(HOME, "layout.json"), log)
            load_deck()
            apply_layout()
            return
        if kind == "deck":
            vals = (("layout", "streamdeck"), ("sd_source", "file"))
        else:
            model.reset_layout()
            model.load_layout(os.path.join(HOME, "layout.json"), log)
            vals = (("layout", "handdeck"),)
        for key, val in vals:
            cfg[key] = deck.ui["values"][key] = val
            _k, sec, ini_key, _label, _kind, _spec = settings.BY_KEY[key]
            settings.save(cfg["cfg_path"], sec, ini_key, settings.ini_text(key, val))
        if kind == "deck":
            load_deck()
        apply_layout()
        deck.ui["views"] = {}
        deck.toast("CUSTOMIZED: %s" % str(name).upper()[:24], 3)

    if args.preview:
        time.sleep(2.0)
        deck.follow_context()
        panel.render(deck.ui, tele.frame, tele.allowed, tele.status).save(args.preview)
        log("preview saved: " + args.preview)
        os._exit(0)

    import openvr
    from handdeck.vr import VR, AlreadyRunning, probe as vr_probe
    make_icon_png(cfg["icon_png"])
    from handdeck import updater
    upd = updater.Updater(VERSION, HOME, log, cfg["update_check"])
    upd.last = time.time() - updater.EVERY_S + 20      # first look 20 s after the start, not during it
    from handdeck import tray as tray_mod
    tray = tray_mod.Tray(VERSION, HOME, log, upd)
    if not args.demo:
        winstart.sync(cfg["win_start"], log)          # START WITH WINDOWS as config.ini says (its path follows HandDeck)
    tray.win_start = lambda: cfg["win_start"]

    def _restart_now():               # before SteamVR is connected: start a new HandDeck and close this one
        import subprocess
        plug.stop()
        argv = [sys.executable] + [a for a in sys.argv if a != "--restarted"] + ["--restarted"]
        subprocess.Popen(argv, cwd=HOME, close_fds=True)
        log("restarting HandDeck (tray icon)")
        tray.close()
        os._exit(0)

    def _stop_now():
        log("closed from the tray icon")
        plug.stop()
        tray.close()
        os._exit(0)

    def _update_now():
        log("closing for the update")
        plug.stop()
        tray.close()
        os._exit(0)
    tray.restart, tray.stop, tray.leave_for_update = _restart_now, _stop_now, _update_now
    tray.import_profile = import_profile
    tray.customize = cz.open_window
    tray.start()
    tray.set_status("waiting for SteamVR")
    takeover = TAKEOVER
    started = time.time()
    alerter = alerts.Alerts(cfg, log)            # ALERTS on the watch (or the panel's header), and their sounds
    SOUNDS.mixer = mixermod.Mixer(log)           # SOUNDS: TOGETHER (HandDeck's own mixer) or ONE AT A TIME
    SOUNDS.together = cfg["mix_sounds"]
    SOUNDS.mixer.set_device(cfg["sound_out"])    # SOUND OUTPUT (Customize HandDeck): "" = Windows' default
    SOUNDS.mixer.volume = cfg["volume"] / 100.0  # VOLUME (Customize HandDeck)
    try:
        SOUNDS.add(alerts.make_sounds(os.path.join(ROOT, "input")))
        SOUNDS.add({"click": deck.click})
        from handdeck import memory as _memory
        SOUNDS.add(_memory.make_sounds(os.path.join(ROOT, "input")))      # MEMORY: a pair, all pairs
    except OSError as e:
        log("alert sounds: %r" % e)
    from handdeck import voices

    def _voices_ready(have):
        SOUNDS.add(have)
        if "v_pullup" in have:                     # PULL UP is said again as soon as it has been said
            alerter.repeat["pull_up"] = voices.duration(have["v_pullup"]) + 0.1
        if "v_missile" in have:
            alerter.repeat["missile"] = max(1.2, voices.duration(have["v_missile"]) + 0.3)

    def reload_voices():
        v = cfg.get("voice") or "female"
        voices.make(os.path.join(ROOT, "input"), log, _voices_ready, gender=v if v in voices.GENDERS else "female",
                    pack=None if v in voices.GENDERS else v, home=HOME, radio_fx=cfg["radio_fx"])
    reload_voices()
    # BLUEPRINTS: your list from the game's logs, and what the tracked mission can give (display only)
    from handdeck import bpstore
    bp = bpstore.Blueprints(HOME, lambda: game_roots(cfg["game_dirs"]), log, VERSION)
    panel.BP = bp
    bp.start()
    deck.ui["version"] = VERSION

    def alert_sounds(now):
        """The alerts' sounds, and a new blueprint's band (with SteamVR and without)."""
        fr_now = tele.frame if tele.status in ("streaming", "connected") else None
        for name in bp.take_events():            # a blueprint arrived: the NEW BLUEPRINT band and the watch
            panel.LAYOUT.bpnew_name = name
            panel.LAYOUT.bpnew_until = now + 20
            alerter.push("blueprint", 6.0, now)
        for kind in alerter.update(fr_now):
            SOUNDS.play(alerter.sound_name(kind, SOUNDS.have), PRIO.get(kind, 50))
        co = alerter.callout(fr_now)             # GEAR CALLOUTS: "gear going down" / "gear going up"
        if co:
            SOUNDS.play("v_" + co, PRIO[co])
        pip = alerter.beep(fr_now)               # LANDING BEEPS (gear down): faster and faster down to the ground
        if pip:
            SOUNDS.play(pip, PRIO["beep"])

    def sd_sync(now):
        """sync: follow the Stream Deck profile live (a change in the Stream Deck app shows here within 2 s)."""
        if cfg["sd_source"] == "sync" and now - sd["checked"] > 2:
            sd["checked"] = now
            if sd["folder"]:
                from handdeck import streamdeck
                st = streamdeck.stamp(sd["folder"])
                if st and st != sd["stamp"]:
                    log("the Stream Deck profile changed: reading it again")
                    load_deck(toast=True)
                    if cfg["layout"] == "streamdeck":
                        apply_layout()

    # --- the panel away from VR: the desktop (over the game or a window), a phone or a tablet, HAT NAVIGATION ---
    from handdeck import desktop
    if instance_wait(DESK_MUTEX, args.restarted):
        log("another HandDeck was running without VR: it closed")
    ex = desktop.Extras(cfg, log, VERSION, deck, lambda: play(deck.click, cfg["click"]),
                        lambda sec, key, text: settings.save(cfg["cfg_path"], sec, key, text),
                        lambda text, secs=2.0: deck.toast(text, secs), lambda: game_roots(cfg["game_dirs"]))
    ex.demo = bool(args.demo)
    ex.start()

    def phone_key():
        """PHONE (the key next to SET): the phone code at once, to scan; turns PHONE / TABLET on first if it was off."""
        if not cfg["phone"]:
            cfg["phone"] = deck.ui["values"]["phone"] = True
            settings.save(cfg["cfg_path"], "phone", "phone", "1")
            ex.apply()
            log("setting: phone = 1 (PHONE key)")
        ex.show_code()
    deck.on_phone = phone_key
    tray.show_desktop = lambda: state_q.append("desk_show")
    tray.connect_phone = lambda: state_q.append("phone")
    tray.toggle_win_start = lambda: state_q.append("win_start")
    state_q = []                                  # wishes from the tray icon's thread, done on the main loop
    dstate = {"confirm": None, "confirm_t": 0.0, "leave": None, "last_sig": None, "last_draw": 0.0, "since": None,
              "tray_t": 0.0, "flag_check": 0.0, "pass_check": time.time(), "tele_was": None, "mutex": None}

    def set_win_start(on):
        """START WITH WINDOWS from the tray icon (SET and CUSTOMIZE go through the SET path)."""
        if not winstart.apply(on, log):
            deck.toast("START WITH WINDOWS: FAILED")
            return
        cfg["win_start"] = deck.ui["values"]["win_start"] = bool(on)
        settings.save(cfg["cfg_path"], "app", "win_start", "1" if on else "0")
        deck.toast("START WITH WINDOWS: %s" % ("ON" if on else "OFF"))
        log("setting: win_start = %d (tray icon)" % bool(on))

    def tray_wishes():
        while state_q:
            w = state_q.pop(0)
            if w == "desk_show" and ex.desk is not None:
                if cfg["desk_mode"] == "off":
                    cfg["desk_mode"] = deck.ui["values"]["desk_mode"] = "window"
                    settings.save(cfg["cfg_path"], "desktop", "panel", "window")
                    ex.apply()
                ex.desk.set_shown(not ex.desk.shown if cfg["desk_mode"] == "overlay" else True)
            elif w == "win_start":
                set_win_start(not cfg["win_start"])
            elif w == "phone":
                if not cfg["phone"]:
                    cfg["phone"] = deck.ui["values"]["phone"] = True
                    settings.save(cfg["cfg_path"], "phone", "phone", "1")
                    ex.apply()
                if ex.phone is not None and ex.phone.url:
                    import webbrowser
                    webbrowser.open("http://127.0.0.1:%d/connect" % ex.phone.port)
                    ex.show_code()

    def desk_setting(key, direction):
        """A SET key while HandDeck runs without SteamVR; with SteamVR, on_setting hands the desktop and phone keys
        to here too."""
        if key in desktop.OWN_KEYS:
            ex.setting(key, direction)
            return
        it = settings.BY_KEY.get(key)
        if it is None or it[4] == "info":
            return
        if key in settings.VR_ONLY:
            deck.toast("IN VR ONLY")
            return
        if key == "reset_pos":
            ex.reset_place()
            deck.toast("POSITION RESET")
            return
        if key == "side_pages":
            want = settings.step(key, panel.side_count(), direction)
            while panel.side_count() < want and panel.side_add("right", deck.ui["page"]):
                pass
            while panel.side_count() > want:
                panel.side_remove("right" if panel.SIDES["right"] else "left")
            save_sides()
            log("side pages: %d (SET)" % panel.side_count())
            return
        if key == "update":
            if upd.state == "available" and upd.can_install():
                if dstate["confirm"] == key and time.time() - dstate["confirm_t"] < 3:
                    dstate["confirm"] = None
                    upd.install(lambda: dstate.update(leave="update"))
                    deck.toast("DOWNLOADING HANDDECK %s" % upd.info["version"], 3)
                    log("update to %s chosen on the panel" % upd.info["version"])
                else:
                    dstate["confirm"], dstate["confirm_t"] = key, time.time()
                    deck.toast("TAP AGAIN TO INSTALL %s" % upd.info["version"], 3)
            elif upd.state == "available":
                deck.toast("NEW HANDDECK: SHOGY-HR.COM/HANDDECK", 4)
            elif upd.state in ("downloading", "starting", "checking"):
                deck.toast(upd.text(), 2)
            else:
                upd.on = True
                upd.check()
                deck.toast("CHECKING FOR A NEW HANDDECK", 2)
            return
        if key in ("restart", "quit"):
            if dstate["confirm"] == key and time.time() - dstate["confirm_t"] < 3:
                dstate["confirm"] = None
                dstate["leave"] = key
                deck.toast("RESTARTING" if key == "restart" else "BYE")
            else:
                dstate["confirm"], dstate["confirm_t"] = key, time.time()
                deck.toast("TAP AGAIN TO " + ("RESTART" if key == "restart" else "QUIT"), 3)
            return
        old = cfg[key]
        if key == "desk_scale" and not old:
            old = (ex.desk.scale if ex.desk is not None and ex.desk.scale else 1.0)
        val = settings.step(key, old, direction)
        if key == "sd_source" and val == "file" and not os.path.exists(os.path.join(HOME, "deck.json")):
            val = settings.step(key, val, direction)     # no deck.json (made in the editor) here: skip "file"
        if key == "update_check":
            upd.on = bool(val)
            if val:
                upd.check()
        if key == "win_start" and not winstart.apply(val, log):
            deck.toast("START WITH WINDOWS: FAILED")
            return
        cfg[key] = val
        if key in ("voice", "radio_fx"):
            reload_voices()
        if key == "mix_sounds":
            SOUNDS.together = bool(val)
        _k, sec, ini_key, label, _kind, _spec = it
        settings.save(cfg["cfg_path"], sec, ini_key, settings.ini_text(key, val))
        if key == "theme":
            panel.apply_theme(val)
        elif key == "layout":
            apply_layout()
        elif key == "sd_source":
            load_deck()
            apply_layout()
        if key in ("desk_mode", "desk_hold", "desk_scale", "opacity", "phone"):
            ex.apply()
        deck.ui["values"][key] = val
        if key == "phone" and val:
            ex.show_code()                       # the code at once, to scan
        deck.toast("%s: %s" % (label, settings.show(key, val)))
        log("setting: %s = %s" % (ini_key, settings.ini_text(key, val)))

    def desk_pass():
        """One pass without SteamVR: the game, alerts, updates, the desktop panel and the phone. False = close."""
        now = time.time()
        if dstate.get("leave"):
            return False
        if now - dstate["tray_t"] > 2:
            dstate["tray_t"] = now
            tray.set_status("running without VR, demo game" if args.demo else
                            "running without VR, game linked" if tele.status in ("streaming", "connected") else
                            "running without VR, waiting for the game")
        upd.tick(now)
        if deck.ui["page"] == "SET" and not dstate.get("in_set") and upd.on and now - upd.last > 60:
            upd.check()
        dstate["in_set"] = deck.ui["page"] == "SET"
        ut = upd.text()
        if deck.ui["values"].get("update") != ut:
            deck.ui["values"]["update"] = ut
        if upd.news:
            upd.news = False
            deck.toast("NEW HANDDECK %s: SET > CHECK FOR UPDATES" % upd.info["version"], 5)
            tray.notify("HandDeck %s is out. Install it on the panel (SET > CHECK FOR UPDATES) or right-click this icon."
                        % upd.info["version"] if upd.can_install() else
                        "HandDeck %s is out: shogy-hr.com/handdeck" % upd.info["version"])
        if now - dstate["flag_check"] > 1:
            dstate["flag_check"] = now
            if stop_requested(started):
                dstate["leave"] = "stop"
                return False
            try:
                if os.path.getmtime(takeover) > started and open(takeover).read().strip() != str(os.getpid()):
                    dstate["leave"] = "takeover"
                    return False
            except OSError:
                pass
        tray_wishes()
        deck.follow_context()
        apply_import()
        apply_customize()
        sd_sync(now)
        if tele.status == "streaming" and dstate["tele_was"] != "streaming":
            deck.ui["linked_at"] = now
            log("connection established")
        dstate["tele_was"] = tele.status
        alert_sounds(now)
        deck.ui["hdr_alert"] = alerter.top()      # no watch without VR: the panel's header shows the alerts
        deck.ui["update_to"] = upd.info["version"] if upd.state == "available" and upd.info else None
        deck.ui["hover"] = deck.ui["pressed"] = deck.ui["hold"] = None
        if ex.service(now) == "recenter":
            deck.toast("RECENTER: IN VR")
        plugins_pass(now, [ex.pointer.pressed])
        ex.ui_overlay()
        if ex.wants_picture() or ex.force:
            sig = deck.signature()
            if (sig != dstate["last_sig"] or ex.force) and now - dstate["last_draw"] > 0.05:
                dstate["last_draw"], dstate["last_sig"] = now, sig
                ex.force = False
                ex.picture(panel.render(deck.ui, tele.frame, tele.allowed, tele.status))
        if not args.demo and tele.status in ("no passphrase", "wrong passphrase") and now - dstate["pass_check"] > 10:
            dstate["pass_check"] = now
            p = cfg["passphrase"] or find_passphrase(game_roots(cfg["game_dirs"]), lambda m: None)
            if p and p != tele.passphrase:
                log("new passphrase found in the game profile")
                tele.passphrase = p
        return True

    def desk_leave():
        why = dstate.get("leave") or "?"
        log({"restart": "restarting HandDeck", "update": "closing for the update (the setup starts the new HandDeck)",
             "quit": "closed from the panel (QUIT HANDDECK)", "stop": "closed by STOP HANDDECK",
             "takeover": "another HandDeck was started: this one closes"}.get(why, "closing (%s)" % why))
        ex.close()
        tele.stop()
        bp.close()
        plug.stop()
        if why == "restart":
            import subprocess
            argv = [sys.executable] + [a for a in sys.argv if a != "--restarted"] + ["--restarted"]
            subprocess.Popen(argv, cwd=HOME, close_fds=True)
        if why == "stop":
            try:
                with open(TAKEOVER, "w") as f:
                    f.write("stopped")
            except OSError:
                pass
        log("=== HandDeck stop ===")
        tray.close()
        os._exit(0)

    def desk_mode_on(why=None):
        """SteamVR isn't there: HandDeck runs without VR until it comes (then it switches to VR by itself)."""
        dstate["since"] = time.time()
        dstate["mutex"] = instance_hold(DESK_MUTEX)
        settings.SET_LIST[:] = settings.set_list(desk=True)
        deck.ui["set_page"] = 0
        panel.SIDES_ON = True
        deck.on_setting = desk_setting
        tray.set_status("running without VR")
        cause = ("SteamVR is not running" if why is None or isinstance(why, NoSteamVR) else
                 "SteamVR is not ready (%r)" % (why,))
        log("%s: HandDeck runs without VR (desktop panel: %s, overlay key: %s, phone: %s); it switches to VR when "
            "SteamVR is ready" % (cause, settings.show("desk_mode", cfg["desk_mode"]),
                                  inputs.describe(cfg["desk_key"], ex.inp.devices), "on" if cfg["phone"] else "off"))
        if not args.restarted and not args.after_vr and not args.winstart:
            tray.notify("HandDeck runs without VR. %s, or start SteamVR to use it in VR." % (
                "Press %s for the panel over the game" % inputs.describe(cfg["desk_key"], ex.inp.devices).title()
                if cfg["desk_mode"] == "overlay" else "The panel is on your desktop"))
        if cfg["desk_mode"] == "overlay" and not args.winstart:
            # once at the start, so you see where it is; after RESTART, an update and SteamVR closing too (1.0.0
            # kept it hidden after a restart, and it looked as if HandDeck had gone). Started with Windows: quiet.
            ex.desk.set_shown(True)
            if args.after_vr:
                deck.toast("STEAMVR CLOSED: PANEL ON THE DESKTOP", 4)
            elif args.restarted:
                deck.toast("HANDDECK RESTARTED" if not args.updated else "HANDDECK %s" % VERSION, 3)

    vr = None
    tries = 0
    while vr is None:
        try:
            if not args.steamvr and not steamvr_running():
                raise NoSteamVR()             # the player plays without VR: never start SteamVR for them
            if not args.steamvr:
                vr_probe()                    # running and answering? (asks in a way that can't start SteamVR)
            vr = VR(cfg, log)
        except AlreadyRunning:
            # one started by SteamVR stays; one started by hand asks the running one to close and takes its place
            if dstate["since"] is not None:
                log("HandDeck runs in VR now (SteamVR started it): this copy closes")
                dstate["leave"] = "takeover"
                desk_leave()
            tries += 1
            if args.restarted and tries <= 20:
                time.sleep(1)             # the copy that restarted us is still closing
                continue
            if args.steamvr or tries > 10:
                log("HandDeck is already running: this copy closes")
                os._exit(0)
            if tries == 1:
                log("another HandDeck is running (maybe SteamVR started it): asking it to close")
                with open(takeover, "w") as f:
                    f.write(str(os.getpid()))
            time.sleep(1)
        except (openvr.OpenVRError, NoSteamVR) as e:
            if not args.steamvr:
                if dstate["since"] is None:
                    desk_mode_on(e)
                elif not isinstance(e, NoSteamVR):
                    dstate["vr_fails"] = dstate.get("vr_fails", 0) + 1
                    if dstate["vr_fails"] in (1, 10, 100):
                        log("SteamVR is running but not ready (%r): still without VR, trying again" % e)
                # SteamVR not running: look every 2 s; running but not ready (headset not connected yet): try every 5 s
                look = time.time() + (2 if isinstance(e, NoSteamVR) else 5)
                while True:
                    if not desk_pass():
                        desk_leave()
                    time.sleep(1 / 60)
                    tn = time.time()
                    if tn >= look:
                        look = tn + 2
                        if steamvr_running():
                            break
                continue
            log("SteamVR is not running yet (%r); trying again in 5 s" % e)
            for _ in range(10):           # wait 5 s, but close at once if asked to (Stop HandDeck, uninstall)
                apply_import()
                if stop_requested(started):
                    log("closed by STOP HANDDECK (was waiting for SteamVR)")
                    try:
                        with open(TAKEOVER, "w") as f:
                            f.write("stopped")
                    except OSError:
                        pass
                    tray.close()
                    os._exit(0)
                time.sleep(0.5)
    if dstate["since"] is not None:              # from the desktop to VR: the VR settings come back to SET
        log("SteamVR started: HandDeck switches to VR")
        instance_release(dstate.pop("mutex", None))
        settings.SET_LIST[:] = settings.set_list()
        deck.ui["set_page"] = 0
        ex.desk.set_shown(False)
        ex._away = False                         # it doesn't come back over the game by itself in VR
    elif instance_wait(DESK_MUTEX, False):
        log("a HandDeck without VR was running: it closed")
    from handdeck.obs import OBS
    obs = OBS(log)
    vr.make_rec(panel.rec_thumb(False))
    log("SteamVR connected; window: %s" % ("HandDeck tab in the SteamVR dashboard" if vr.dash_mode else "own panel"))
    tray.set_status("running")
    t = vr.controller_timeout()
    if t is not None:
        cfg["ctl_off_s"] = deck.ui["values"]["ctl_off_s"] = int(round(t))
        log("SteamVR turns controllers off after %d s" % t)
    if cfg["autostart"]:
        vr.set_autostart(True)
    from handdeck import umeframe
    if cfg["umeframe_fingers"]:
        vr.ume = umeframe.Fingers(log)
        if vr.ume.start():
            umeframe.set_debug_skeleton(True, log)
        else:
            vr.ume = None

    def watch_side():
        """The watch's wrist: the arm that carries the panel; for a panel taken off an arm, that arm; else the hand
        that isn't the main hand (left)."""
        if cfg["anchor"] in ("left", "right"):
            return cfg["anchor"]
        if state.get("back_arm") in ("left", "right"):
            return state["back_arm"]
        return "right" if cfg.get("primary_hand") == "left" else "left"

    def set_anchor(val, why):
        """PANEL ON changed by what you did with the panel (not in SET): saved, and SET shows it."""
        prev_w = vr.width_m()
        cfg["anchor"] = val
        settings.save(cfg["cfg_path"], "panel", "anchor", settings.ini_text("anchor", val))
        deck.ui["values"]["anchor"] = val
        vr.ease_width(prev_w)              # arm size <-> in-front size, smoothly
        vr.set_width(cfg["width_m"])
        log("panel on: %s (%s)" % (settings.show("anchor", val), why))

    def recenter():
        """RECENTER: on an arm panel that you moved off the arm, it goes back onto the arm; otherwise in front of you."""
        if cfg["anchor"] != "world" and not vr.dash_mode:
            if state.get("detached"):
                state["detached"] = False
                deck.ui["attached"] = True
                deck.toast("BACK ON YOUR ARM")
                log("panel back on the %s arm" % cfg["anchor"])
            else:
                deck.toast("RAISE YOUR %s HAND" % cfg["anchor"].upper())
            return
        vr.place_panel()

    def reset_position():
        for k, v in settings.DEFAULT_POSITION.items():
            cfg[k] = v
            settings.save(cfg["cfg_path"], "panel", k, "%.2f" % v)
        deck.ui["values"].update({k: cfg[k] for k in ("down_m", "forward_m")})
        if cfg["anchor"] != "world":
            state["detached"] = False
            deck.ui["attached"] = True
        else:
            vr.place_panel()
        deck.toast("POSITION RESET")
        log("panel position reset to the start values")

    def restart_self():
        """Starts a new HandDeck (same way, same window or none) and closes this one. SteamVR keeps running."""
        import subprocess
        argv = [sys.executable] + [a for a in sys.argv if a != "--restarted"] + ["--restarted"]
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0) if os.path.basename(sys.executable).lower() == "python.exe" else 0
        subprocess.Popen(argv, cwd=HOME, creationflags=flags, close_fds=True)
        log("restarting HandDeck")

    def on_setting(key, direction):
        """A setting changed in VR: use it now and write it to config.ini."""
        if settings.BY_KEY.get(key, (0, 0, 0, 0, ""))[4] == "info":
            return                                 # shows only (ARM PANEL)
        if key in desktop.OWN_KEYS or key in ("desk_mode", "desk_hold", "desk_scale", "phone"):
            return desk_setting(key, direction)    # the desktop panel and the phone: the same as without VR
        if key == "reset_pos":
            reset_position()
            return
        if key == "side_pages":
            want = settings.step(key, panel.side_count(), direction)
            while panel.side_count() < want and panel.side_add("right", deck.ui["page"]):
                pass
            while panel.side_count() > want:
                panel.side_remove("right" if panel.SIDES["right"] else "left")
            save_sides()
            log("side pages: %d (SET)" % panel.side_count())
            if not panel.SIDES_ON:
                deck.toast("SIDE PAGES SHOW WITH THE PANEL IN FRONT OF YOU", 3)
            return
        if key == "calibrate":
            side = cfg["primary_hand"] if cfg["primary_hand"] in ("left", "right") else "right"
            deck.ui["calib"] = {"step": 0, "side": side, "deltas": [], "hist": [], "t0": time.time(), "prog": 0.0}
            log("finger calibration started (%s hand)" % side)
            return
        if key == "update":
            if upd.state == "available" and upd.can_install():
                if state.get("confirm") == key and time.time() - state.get("confirm_t", 0) < 3:
                    state["confirm"] = None
                    upd.install(lambda: state.update(leave="update"))
                    deck.toast("DOWNLOADING HANDDECK %s" % upd.info["version"], 3)
                    log("update to %s chosen in VR" % upd.info["version"])
                else:
                    state["confirm"], state["confirm_t"] = key, time.time()
                    deck.toast("TAP AGAIN TO INSTALL %s" % upd.info["version"], 3)
            elif upd.state == "available":
                deck.toast("NEW HANDDECK: SHOGY-HR.COM/HANDDECK", 4)
            elif upd.state in ("downloading", "starting", "checking"):
                deck.toast(upd.text(), 2)
            else:
                upd.on = True
                upd.check()
                deck.toast("CHECKING FOR A NEW HANDDECK", 2)
            return
        if key in ("restart", "quit"):
            # tap twice within 3 s, so a stray tap doesn't close HandDeck
            if state.get("confirm") == key and time.time() - state.get("confirm_t", 0) < 3:
                state["confirm"] = None
                state["leave"] = key
                deck.toast("RESTARTING" if key == "restart" else "BYE")
            else:
                state["confirm"], state["confirm_t"] = key, time.time()
                deck.toast("TAP AGAIN TO " + ("RESTART" if key == "restart" else "QUIT"), 3)
            return
        if key == "ctl_off_s":
            val = settings.step(key, cfg[key] if cfg[key] in settings.BY_KEY[key][5] else 300, direction)
            if vr.set_controller_timeout(val):
                cfg[key] = deck.ui["values"][key] = val
                deck.toast("CONTROLLERS OFF AFTER " + settings.show(key, val))
            return
        old = cfg[key]
        w_before = vr.width_m()
        val = settings.step(key, old, direction)
        if key == "sd_source" and val == "file" and not os.path.exists(os.path.join(HOME, "deck.json")):
            val = settings.step(key, val, direction)     # no deck.json (made in the editor) here: skip "file"
        if key == "autostart" and not vr.set_autostart(val):
            deck.toast("START WITH STEAMVR: FAILED")
            return
        if key == "win_start" and not winstart.apply(val, log):
            deck.toast("START WITH WINDOWS: FAILED")
            return
        if key == "umeframe_fingers":
            from handdeck import umeframe
            if val and vr.ume is None:
                vr.ume = umeframe.Fingers(log)
                if not vr.ume.start():
                    vr.ume = None
            if not umeframe.set_debug_skeleton(bool(val), log) and val:
                deck.toast("UMEFRAME NOT FOUND ON THIS PC")
            if not val and vr.ume is not None:
                vr.ume.stop()
                vr.ume = None
            if not val:
                deck.toast("FINGER DATA OFF: HANDS FROM THE HAND POSE ONLY", 4)
        if key == "update_check":
            upd.on = bool(val)
            if val:
                upd.check()
        cfg[key] = val
        if key in ("voice", "radio_fx") and state.get("reload_voices"):
            state["reload_voices"]()             # the new voice is made in the background (a few seconds)
        if key == "mix_sounds":
            SOUNDS.together = bool(val)
        _k, sec, ini_key, label, _kind, _spec = settings.BY_KEY[key]
        settings.save(cfg["cfg_path"], sec, ini_key, settings.ini_text(key, val))
        if key == "opacity":
            vr.set_alpha(val)
            ex.apply()
        elif key == "width_m":
            vr.set_width(val)
        elif key == "tilt_deg":
            vr.retilt()
        elif key in ("down_m", "forward_m"):
            # DISTANCE / HEIGHT move the panel from where it is now (also after you moved it by hand)
            moved = vr.nudge_panel(val - old if key == "forward_m" else 0.0, val - old if key == "down_m" else 0.0)
            if not moved:
                vr.place_panel()
        elif key == "arm_style":
            vr._watch = {"on": False, "since": 0.0, "pos": None}
        elif key == "anchor":
            state["detached"] = False
            state.pop("back_arm", None)
            vr.ease_width(w_before)
            vr.set_width(cfg["width_m"])
            if val == "world":
                vr.place_panel()
        elif key == "locked":
            deck.ui["locked"] = val
        elif key == "theme":
            panel.apply_theme(val)          # the watch follows the theme colour by itself
            state["dash_sig"] = None
        elif key == "layout":
            apply_layout()
        elif key == "sd_source":
            load_deck()
            apply_layout()
        deck.ui["values"][key] = val
        deck.toast("RESTART HANDDECK TO SWITCH" if key == "window" else "%s: %s" % (label, settings.show(key, val)))
        log("setting: %s = %s" % (ini_key, settings.ini_text(key, val)))

    deck.on_setting = on_setting
    if args.updated:
        deck.toast("UPDATED TO HANDDECK %s" % VERSION, 5)
        log("started after an update: now %s" % VERSION)
    mover = Mover(cfg)
    mover.on_moved = lambda: deck.ui["values"].update({k: cfg[k] for k in ("down_m", "forward_m")})

    def _detach():
        """Taking the panel off the arm: from that moment it is IN FRONT (PANEL ON shows it, the size eases to the
        in-front size); the watch stays on that arm, and a tap on it or the magnet puts the panel back."""
        if cfg["anchor"] in ("left", "right"):
            arm = cfg["anchor"]
            state["taken_from"] = state["back_arm"] = arm
            state["detached"] = False
            deck.ui["attached"] = False
            set_anchor("world", "taken off the %s arm" % arm)
            deck.toast("PANEL ON: IN FRONT")
    mover.on_start = _detach
    from handdeck import watch as watchmod
    wwatch = watchmod.Watch(vr, cfg, log)
    from handdeck import ctlghost
    ghosts = ctlghost.Ghosts(vr, log)            # CONTROLLER GHOST: an outline of each controller you hold
    vr.ctl_shape = ghosts.shape                  # the controller's size (from SteamVR's model) for the watch on it

    def _snap_test(pt):
        near = (cfg["anchor"] == "world" or state.get("detached")) and wwatch.near(pt)
        if near and not state.get("snap"):
            deck.toast("OPEN YOUR HAND TO ATTACH", 3)
        state["snap"] = bool(near)
        return near

    def _snapped():
        state["snap"] = False
        state["snapped"] = True
        state["snap_t"] = time.time()
        state["detached"] = False
        state.pop("taken_from", None)
        if cfg["anchor"] == "world":
            arm = watch_side()
            state.pop("back_arm", None)
            set_anchor(arm, "put down at the watch")
        deck.ui["attached"] = True
        vr._watch = {"on": True, "since": 0.0, "pos": None}
        wwatch.flash_t = time.time()
        log("panel back on the %s arm (put down at the watch)" % cfg["anchor"])
    mover.snap, mover.on_snap = _snap_test, _snapped

    def _dropped():
        state.pop("taken_from", None)             # put down for real: no undo back onto the arm any more
    mover.on_drop = _dropped

    def seat_or_foot():
        """SEAT / ON FOOT: AUTO: sitting down puts the panel in front of you, standing up puts it onto the arm with
        the watch. Only on a change the game reports (held for a second), never while you move or calibrate it;
        what you choose in PANEL ON in between stays until the next change. Display only: nothing goes to the game."""
        if not cfg.get("auto_place") or tele.status not in ("streaming", "connected") or vr.dash_mode:
            state.pop("loco_seen", None)
            return
        fr = tele.frame
        loco = model.enum_text(fr, "actor.state.locomotion") if fr is not None and fr.HasField("actor") else None
        where = "seat" if loco == "SEATED" else ("foot" if loco in ("ON_FOOT", "EVA") else None)
        where = seat_foot_change(state, where, time.time(), mover.on is not None or bool(deck.ui.get("calib")))
        if where == "seat" and cfg["anchor"] in ("left", "right"):
            state["back_arm"] = cfg["anchor"]
            set_anchor("world", "you sat down")
            vr.place_panel()
            deck.toast("SEATED: PANEL IN FRONT")
        elif where == "foot" and cfg["anchor"] == "world":
            arm = watch_side()
            state.pop("back_arm", None)
            state["detached"] = False
            set_anchor(arm, "you are on foot")
            deck.ui["attached"] = True
            deck.toast("ON FOOT: PANEL ON YOUR ARM")

    def run_self_check():
        """SELF-CHECK once, a few seconds after the first panel picture: into the log; on the panel only if
        something doesn't work."""
        if state.get("self_checked") or not getattr(vr, "uploads", 0):
            return
        state["self_t0"] = state.get("self_t0") or time.time()
        if time.time() - state["self_t0"] < 4.0:
            return
        state["self_checked"] = True
        res = [("panel picture", getattr(vr, "uploads", 0) > 0 and not getattr(vr, "upload_fails", 0),
                "%d accepted" % getattr(vr, "uploads", 0))]
        res += vr.self_check()
        from handdeck import customize as _cz
        res.append(("Customize editor files", os.path.isfile(os.path.join(_cz.EDITOR_DIR, "index.html")), ""))
        bad = [r for r in res if not r[1]]
        log("self-check: %d of %d ok (%s); game: %s; finger data: %s" % (
            len(res) - len(bad), len(res), ", ".join(r[0] + (" " + r[2] if r[2] and r[1] else "") for r in res if r[1]),
            tele.status, "ready" if getattr(vr, "inp", None) is not None else "none"))
        for r in bad:
            log("self-check: %s FAILED (%s)" % (r[0], r[2]))
        if bad:
            deck.toast("SELF-CHECK: %d PROBLEM%s (SEE LOG)" % (len(bad), "" if len(bad) == 1 else "S"), 4)

    def offer_calibration():
        """CALIBRATE AT START: the first time the panel shows after the game linked, ASK offers CALIBRATE FINGER
        for 12 seconds (START / LATER), ALWAYS starts it."""
        if tele.status not in ("streaming", "connected"):
            state.pop("calib_offered", None)
            return
        if state.get("calib_offered") or not state.get("panel_shown") or vr.dash_mode or mover.on is not None:
            return
        now = time.time()
        # controllers point with the laser: no calibration to offer; a Quest device not sorted out yet doesn't count
        # (0.9.17 offered it 2 s after the start, while you were still at the desk)
        if not (vr.bare_hands_tracked(now) and vr.bare_hand_sure()):
            state["bare_since"] = None
            if not state.get("calib_wait_logged"):
                state["calib_wait_logged"] = True
                log("calibrate at start: waiting for a bare hand (controllers don't need it)")
            return
        state["bare_since"] = state.get("bare_since") or now
        if now - state["bare_since"] < 2.0:
            return
        state["calib_offered"] = True
        mode = cfg.get("calib_start", "ask")
        if mode == "always":
            log("calibrate at start: starting")
            on_setting("calibrate", 1)
        elif mode == "ask":
            log("calibrate at start: offered")
            panel.LAYOUT.offer_until = time.time() + 12
    mover.toast = deck.toast
    resizer = Resizer(cfg)
    resizer.toast = deck.toast
    resizer.on_sides = save_sides

    def _size_saved():
        deck.ui["values"]["width_m"] = cfg["width_m"]
        settings.save(cfg["cfg_path"], "panel", "width_m", settings.ini_text("width_m", cfg["width_m"]))
    resizer.on_size = _size_saved
    # a private add-on of your own, if the HandDeck folder has local/addon.py (not part of HandDeck, never shipped)
    addon = None
    try:
        ldir = os.path.join(os.path.dirname(cfg["cfg_path"]), "local")
        if os.path.isfile(os.path.join(ldir, "addon.py")):
            import importlib.util
            spec = importlib.util.spec_from_file_location("handdeck_local_addon", os.path.join(ldir, "addon.py"))
            addon = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(addon)
            addon.start(vr, cfg, log, ldir)
            cp = cfg_parser()
            cp.read(cfg["cfg_path"], encoding="utf-8-sig")
            settings.add_local_item(getattr(addon, "LABEL", "TEST LIST"))
            cfg["local_addon"] = cp.get("app", "local_addon", fallback="1") not in ("0", "no", "false")
            deck.ui["values"]["local_addon"] = cfg["local_addon"]
            log("local add-on loaded (local/addon.py), %s" % ("on" if cfg["local_addon"] else "off"))
    except Exception as e:
        log("local add-on not loaded: %r" % e)
        addon = None
    addon_box = [addon]
    mover.detached = lambda: bool(state.get("detached"))

    def _cancel(was_detached):
        state["detached"] = was_detached           # an accidental grab of the arm panel leaves it on the arm
        state["cancelled"] = True
        arm = state.pop("taken_from", None)
        if arm:
            state.pop("back_arm", None)
            set_anchor(arm, "accidental grab undone")
    mover.on_cancel = _cancel
    mover.gun_ray = lambda side: (state.get("gun_rays") or {}).get(side)
    state = {"placed": False, "last_sig": None, "last_pass_check": time.time(), "last_draw": 0.0,
             "laser_hover": None, "laser_hold": None, "laser_down": None, "gun": None,
             "user_shown": True, "dash_hover": None, "dash_sig": None}
    state["reload_voices"] = reload_voices

    def game_up():
        return args.demo or not args.steamvr or tele.status in ("streaming", "connected")

    def laser(events):
        """The controller laser (or the Frame's side button) on the panel."""
        for kind, x, y in events:
            if kind == "down":
                log("laser click at (%d, %d)%s" % (x, y, "; window pinned or in dashboard: %s" % (
                    "dashboard open" if vr.dashboard_open() else "dashboard closed") if vr.dash_mode else ""))
            if not vr.dash_mode:
                x -= vr.main_x0               # side pages: SteamVR counts from the left of the whole picture
            hit = panel.hit_any(x, y, laser=True) if kind != "leave" else None   # the whole header is the handle
            if kind != "leave":
                # the laser is on the panel; a "leave" doesn't count: turning SteamVR's laser off sends one
                gate.saw_laser(time.time())
            if kind in ("move", "leave"):
                state["laser_hover"] = hit
            elif deck.ui.get("calib"):
                if kind == "down":
                    calib_tap(x, y, "laser")       # only CANCEL works; no key under the calibration reacts
                state["laser_hold"] = state["laser_down"] = None
                continue
            elif mover.on:
                # while the panel hangs on the beam, the next laser click anywhere on it pins it (the same click that
                # grabbed it, so no need to pull the trigger all the way); the mover also reads the trigger itself
                m = mover.on
                if kind == "down" and m["mode"] == "ray" and m.get("dev") is not None and time.time() - m["t0"] > 0.3:
                    mover.drop(vr, "clicked again")
                    state["laser_hold"] = state["laser_down"] = None
                continue
            elif kind == "down" and time.time() - mover.dropped_at < 0.4:
                continue                          # the click that just pinned the panel presses nothing
            elif kind == "down" and hit:
                state["laser_src"] = ("ctl", None, (x, y))
                r = deck.press(hit, False)
                play(deck.click, cfg["click"]) if r != "hold" else None
                state["laser_hold"] = (hit, time.time()) if r == "hold" else None
                state["laser_down"] = hit
            elif kind == "up":
                state["laser_hold"] = state["laser_down"] = None
        lh = state.get("laser_hold")
        if lh:
            frac = 1.0 if lh[0][0] == "move" else (time.time() - lh[1]) / deck.hold_for(lh[0])   # the laser drags at once
            deck.ui["hold"] = (lh[0], frac)
            if frac >= 1:
                state["laser_hold"] = None
                r = deck.press(lh[0], True)
                play(deck.click, cfg["click"])
                if r == "grab":
                    src = state.get("laser_src") or ("ctl", None, None)
                    if vr.dash_mode:
                        deck.toast("MOVE IT WITH STEAMVR")
                    elif src[0] == "gun" and mover.gun_ray(src[1]) is not None:
                        mover.start(src[1], "ray", src[2], vr)
                        deck.ui["moving"] = True
                    else:
                        dev = vr.pick_pointer(lh[0])
                        if dev is None:
                            deck.toast("NO CONTROLLER FOUND")
                        else:
                            x, y = src[2] or ((panel.LAYOUT.handle[0] + panel.LAYOUT.handle[2]) / 2, (panel.LAYOUT.handle[1] + panel.LAYOUT.handle[3]) / 2)
                            pt = vr.panel_point(x, y)
                            mover.start(None, "ray", pt, vr, dev)
                            deck.ui["moving"] = True

    def rec_tab():
        """REC tab: one big button that starts / stops OBS recording."""
        for kind, x, y in vr.rec_events():
            if kind == "move":
                state["rec_hover"] = 60 <= x <= 580 and 50 <= y <= 290
            elif kind == "leave":
                state["rec_hover"] = False
            elif kind == "down" and 40 <= x <= 600 and 30 <= y <= 310:
                log("REC pressed (%s)" % ("stop" if obs.recording else "start"))
                obs.toggle()
        vis = vr.rec_visible()
        now = time.time()
        if vis and not state.get("rec_vis"):
            obs.refresh()                     # is OBS already recording?
        state["rec_vis"] = vis
        blink = int(now * 2) % 2 if obs.recording else 0
        tsig = (obs.recording, blink)
        if tsig != state.get("rec_tsig"):
            state["rec_tsig"] = tsig
            vr.set_rec_thumb(panel.rec_thumb(obs.recording, blink == 0))
        if vis:
            psig = (obs.recording, obs.status, state.get("rec_hover"), int(now) if obs.recording else 0)
            if psig != state.get("rec_psig") and vr.upload_rec(panel.rec_page(obs.recording, obs.since, obs.status, state.get("rec_hover"))):
                state["rec_psig"] = psig

    gate = LaserGate(log)
    from handdeck import blackbox
    rec = blackbox.Recorder(os.path.join(HOME, "blackbox"), log, VERSION)
    tray.save_blackbox = lambda: state.update(bb_save=True)

    def two_finger(tips, visible):
        """Two fingers out and together: a laser from them; the thumb pressed down clicks (a finger gun).
        Returns the side whose hand is pointing, or None. SteamVR's own laser stays off the panel with bare hands."""
        state["gun_hit"] = None
        state["gun_rays"] = {}
        now = time.time()
        # SteamVR's laser on the panel only while you use a controller: while it is on, SteamVR draws the controllers
        # over the game (and the game gets no controller input), so a controller lying on the desk for 2 s turns it
        # off and the controllers disappear from the game
        if vr.dash_mode:
            vr.set_laser_input(True)
            return None
        # a Quest (Virtual Desktop): hand and controller are one device, and while SteamVR's laser is on the panel
        # SteamVR keeps the finger data back. A Quest hand or controller at touch distance turns it off, so the
        # fingers are seen again (LaserGate). Not while the panel hangs on the laser (moving it).
        pts = {} if mover.on else vr.quest_points()
        ctl = state["ctl_active"] = vr.controllers_active(now, rest_s=2.0)
        vr.set_laser_input(gate.update(now, ctl, vr.quest_free_hands(), quest_at_panel(vr, pts, visible, False),
                                       quest_at_panel(vr, pts, visible, True), matters=ctl or not vr.quest_free_hands()))
        if not cfg["two_finger_laser"]:
            return None
        if not visible:              # no panel to point at: no beam in the game
            vr.draw_beam()
            state["gun_down"] = False
            return None
        best = None
        for side in ("right", "left"):
            g = vr.two_finger(side, now)
            if g is None:
                continue
            hit = vr.ray_panel(g["o"], g["d"]) if visible else None
            if best is None or (hit and not best[2]):
                best = (side, g, hit)
        if best is None:
            vr.draw_beam()
            if state.get("gun_down"):
                state["laser_hold"] = state["laser_down"] = None
            state["gun_down"] = False
            return None
        side, g, hit = best
        state["gun_rays"] = {side: g}
        end = hit[2] if hit else g["o"] + g["d"] * 1.2
        vr.draw_beam(g["o"], end, bool(hit), g.get("armed") or g["trigger"])
        if mover.on:                          # the panel hangs on this beam: its shots only pin it (the mover)
            state["gun_down"] = bool(g["trigger"])
            return side
        if deck.ui.get("calib"):              # calibrating: the finger gun only reaches CANCEL
            if g["trigger"] and not state.get("gun_down"):
                state["gun_down"] = True
                if hit:
                    calib_tap(hit[0], hit[1], "finger gun")
            elif not g["trigger"]:
                state["gun_down"] = False
            return side
        key = panel.hit_any(hit[0], hit[1], laser=True) if hit else None
        if hit:
            state["gun_hit"] = (key, hit[2])
        if g["trigger"] and not state.get("gun_down"):
            state["gun_down"] = True
            log("finger gun: click at %s (thumb %.1f cm)" % (key, 100 * g["thumb"]))
            if key:
                state["laser_src"] = ("gun", side, hit[2])
                r = deck.press(key, False)
                if r != "hold":
                    play(deck.click, cfg["click"])
                state["laser_hold"] = (key, time.time()) if r == "hold" else None
                state["laser_down"] = key
        elif not g["trigger"] and state.get("gun_down"):
            state["gun_down"] = False
            state["laser_hold"] = state["laser_down"] = None
        return side

    def dashboard():
        rec_tab()
        if vr.dash_mode:
            return laser(vr.dash_events())
        laser(vr.panel_events())
        for kind, x, y in vr.dash_events():
            if kind == "leave":
                state["dash_hover"] = None
                continue
            hit = panel.DASH.hit(x, y)
            if kind == "move":
                state["dash_hover"] = hit
            elif hit:
                what, key = hit
                log("dashboard: %s %s" % (what, key or ""))
                if what == "show":
                    state["user_shown"] = not state["user_shown"]
                elif what == "recenter":
                    recenter()
                elif what == "reset":
                    reset_position()
                elif what in ("dec", "inc"):
                    on_setting(key, 1 if what == "inc" else -1)
        if vr.dash_visible():
            sig = (tuple(sorted(deck.ui["values"].items())), state["user_shown"], tele.status, state["dash_hover"])
            if sig != state["dash_sig"] and vr.upload_dash(panel.render_dash(deck.ui["values"], state["user_shown"], tele.status, state["dash_hover"])):
                state["dash_sig"] = sig

    def calib_stop(why, toast="CALIBRATION CANCELLED"):
        deck.ui.pop("calib", None)
        deck.ui["hover"] = deck.ui["pressed"] = deck.ui["hold"] = None
        state["laser_hold"] = state["laser_down"] = None
        deck.toast(toast, 2)
        log("finger calibration: %s" % why)

    def calib_tap(u, v, how):
        """A laser or finger-gun click while calibrating: only CANCEL (or SKIP in the press test) does something,
        the keys under the calibration screen don't react. Returns True (the click is used up either way)."""
        c = deck.ui.get("calib")
        if not c:
            return False
        what = panel.calib_hit(c, u, v)
        if what == "skip":
            calib_stop("press test skipped (%s)" % how, "PRESS TEST SKIPPED")
        elif what == "cancel":
            calib_stop("cancelled (%s)" % how)
        return True

    def calib_cancel_touch(c, tips):
        """CANCEL pressed with a finger (either hand) or a controller's front: in and out of the key, like SKIP."""
        if vr.panel_m is None:
            return False
        cb = panel.calib_cancel_box()
        for side, tip in tips.items():
            if tip is None:
                continue
            u, v, z, _inside = vr.to_panel(tip)
            inb = cb[0] - 15 <= u <= cb[2] + 15 and cb[1] - 15 <= v <= cb[3] + 15
            dips = c.setdefault("cancel_dip", {})
            if inb and z < 0.020:
                dips[side] = True
            elif dips.get(side) and z > 0.035:
                dips.pop(side, None)
                if inb:
                    calib_stop("cancelled (%s finger)" % side)
                    return True
            elif not inb:
                dips.pop(side, None)
        return False

    def calibrate(tips):
        """Finger calibration: hold the fingertip still on each of three dots; no key presses meanwhile."""
        c = deck.ui["calib"]
        now = time.time()
        deck.ui["hover"] = deck.ui["pressed"] = deck.ui["hold"] = None
        if c.get("stage") != "press" and now - c["t0"] > panel.CALIB_TIMEOUT_S:
            deck.ui.pop("calib", None)
            deck.toast("CALIBRATION STOPPED")
            log("finger calibration: stopped (took too long)")
            return
        side = c["side"]
        tip = tips.get(side)
        vr.show_dot(tip)
        if c.get("stage") == "press":
            press_test(c, tip, now)
            return
        if calib_cancel_touch(c, tips):
            return
        u, v = panel.calib_points()[c["step"]]
        target = vr.panel_point(u, v) if vr.panel_m is not None else None
        # no bare hand on this side, a controller in it: the front of the controller goes on the dot (where you
        # want it to press), held still 1.5 s; HandDeck then knows where on the controller the press point is
        ci = None if vr.bare_hands_tracked(now) else vr.ctl_index(side)
        cdm = vr.device_m(ci) if ci is not None and vr.pose_ok(ci) else None
        c["ctl"] = cdm is not None
        if cdm is not None:
            front = ghosts.shape(ci)["front"]
            tip = cdm[:, :3] @ front + cdm[:, 3]
        if tip is None or target is None:
            c["hist"], c["prog"], c["msg"] = [], 0.0, "HandDeck can't see your %s hand" % side if tip is None else ""
            return
        c["hist"] = [h for h in c["hist"] if now - h[0] < (1.6 if c["ctl"] else 1.0)] + [(now, tip)]
        pts = np.array([h[1] for h in c["hist"]])
        mean = pts.mean(axis=0)
        spread = float(np.max(np.linalg.norm(pts - mean, axis=1)))
        far = float(np.linalg.norm(mean - target))
        if far > (0.05 if c["ctl"] else 0.12):
            c["prog"], c["msg"] = 0.0, "closer to the dot"
            return
        if spread > 0.008:
            c["prog"], c["msg"] = 0.0, "hold still"
            c["hist"] = c["hist"][-2:]
            return
        c["msg"] = ""
        c["prog"] = (c["hist"][-1][0] - c["hist"][0][0]) / (1.5 if c["ctl"] else 0.9)
        if c["prog"] < 1:
            return
        cap = vr.calib_capture(side, target, controller=c["ctl"])
        if cap is None:
            c["hist"], c["prog"], c["msg"] = [], 0.0, "HandDeck can't see your %s hand or controller" % side
            return
        c["deltas"].append(cap)
        c["step"] += 1
        c["hist"], c["prog"] = [], 0.0
        play(deck.click, cfg["click"])
        log("finger calibration: dot %d, %s" % (c["step"], "the tip is %.1f cm off" % (100 * float(np.linalg.norm(cap["tip"])))
                                                 if cap["tip"] is not None else ("controller" if cap.get("ctl") is not None
                                                                                 else "no finger data, hand pose only")))
        if c["step"] >= 3:
            ok = vr.calib_set(side, c["deltas"])
            if ok:            # then PRESS TEST: how deep you press (or SKIP)
                c.update(stage="press", dips=[], dip=None, t_press=now, msg="")
                log("finger calibration: press test (press the gold key 3 times, or SKIP)")
            else:
                deck.ui.pop("calib", None)
                deck.toast("CALIBRATION FAILED: TRY AGAIN", 3)

    def press_test(c, tip, now):
        """PRESS TEST (after the three dots): press the gold key three times as you always press keys. HandDeck
        sees how deep your finger goes and sets when a press counts (TOUCH: press / release), or SKIP."""
        if now - c["t_press"] > 30:
            deck.ui.pop("calib", None)
            deck.toast("PRESS TEST SKIPPED", 2)
            log("finger calibration: press test skipped (no presses in 30 s)")
            return
        if tip is None or vr.panel_m is None:
            c["msg"] = "HandDeck can't see your finger"
            return
        u, v, z, _inside = vr.to_panel(tip)
        key, skip = panel.press_boxes()
        dip = c.get("dip")
        if dip is None:
            if z < 0.030 and -40 < u < panel.W + 40 and -40 < v < panel.H + 40:
                c["dip"] = {"z": z, "u": u, "v": v}
        else:
            if z < dip["z"]:
                dip.update(z=z, u=u, v=v)
            if z > 0.045:                      # the finger came back: one press
                c["dip"] = None
                inb = lambda b: b[0] - 20 <= dip["u"] <= b[2] + 20 and b[1] - 20 <= dip["v"] <= b[3] + 20  # noqa: E731
                if inb(skip):
                    deck.ui.pop("calib", None)
                    deck.toast("PRESS TEST SKIPPED", 2)
                    log("finger calibration: press test skipped")
                    return
                if inb(key):
                    c["dips"].append(dip["z"])
                    play(deck.click, cfg["click"])
                    log("finger calibration: press %d, the fingertip got to %.0f mm %s the panel" % (
                        len(c["dips"]), abs(dip["z"]) * 1000, "in front of" if dip["z"] > 0 else "behind"))
                    c["msg"] = ""
                else:
                    c["msg"] = "press the gold key"
        if len(c["dips"]) >= 3:
            ds = sorted(c["dips"])
            deep = ds[1]                        # the middle one of the three
            press = min(0.025, max(0.006, deep + 0.008))      # a press counts 8 mm before your usual deepest point
            release = press + 0.014
            deck.ui.pop("calib", None)
            for key_, val_ in (("press_m", press), ("release_m", release)):
                cfg[key_] = val_
            settings.save(cfg["cfg_path"], "touch", "press_mm", "%d" % round(press * 1000))
            settings.save(cfg["cfg_path"], "touch", "release_mm", "%d" % round(release * 1000))
            deck.toast("FINGER CALIBRATED  -  PRESS AT %d mm" % round(press * 1000), 3)
            log("finger calibration: press test done: presses at %.0f mm, releases at %.0f mm (middle press %.0f mm)" % (
                press * 1000, release * 1000, deep * 1000))

    def draw():
        sig = deck.signature()
        now = time.time()
        if (sig != state["last_sig"] or ex.force) and now - state["last_draw"] > 0.066:     # at most 15 a second
            state["last_draw"] = now
            img = panel.render(deck.ui, tele.frame, tele.allowed, tele.status)
            if ex.wants_picture() or ex.force:   # the desktop panel or a phone shows the same picture
                ex.force = False
                ex.picture(img)
                state["ex_sig"] = sig
            if vr.upload_panel(img, (panel.main_x0(), panel.W)):
                state["last_sig"] = sig          # on a refusal, draw again next time

    def ex_draw():
        """The panel hidden in VR, but shown on the desktop or a phone: their picture only."""
        sig = deck.signature()
        now = time.time()
        if (ex.wants_picture() and sig != state.get("ex_sig")) or ex.force:
            if now - state["last_draw"] > 0.066:
                state["last_draw"], state["ex_sig"] = now, sig
                ex.force = False
                ex.picture(panel.render(deck.ui, tele.frame, tele.allowed, tele.status))

    # the tray icon's menu now goes through the running loop (closes the panel cleanly)
    tray.restart = lambda: state.update(leave="restart")
    tray.stop = lambda: state.update(leave="tray")
    tray.leave_for_update = lambda: state.update(leave="update")

    def frame():
        """One pass: hands, presses, panel picture, dashboard. Returns False when SteamVR is closing."""
        if vr.quit_requested():
            log("SteamVR is closing")
            state["steamvr_gone"] = True
            return False
        if vr.heal == "restart" and not state.get("leave"):
            vr.heal = "asked"
            healed = os.environ.get("HANDDECK_HEALED", "")
            if not healed.isdigit() or time.time() - int(healed) > 600:
                # the panel picture refused for long: a new start always got it back (SteamVR keeps running)
                os.environ["HANDDECK_HEALED"] = str(int(time.time()))       # the new HandDeck inherits it
                state["leave"] = "restart"
            else:
                log("SteamVR keeps refusing the panel picture, also after HandDeck started again: restart SteamVR "
                    "when you can; HandDeck keeps trying")
                tray.notify("SteamVR shows an old picture of the HandDeck panel (it refuses new ones). Restart "
                            "SteamVR when you can; HandDeck keeps trying.")
        if state.get("leave"):
            draw()
            if state["leave"] == "restart":
                restart_self()
            elif state["leave"] == "update":
                log("closing for the update (the setup starts the new HandDeck)")
            elif state["leave"] == "tray":
                log("closed from the tray icon (Stop HandDeck)")
            else:
                log("closed from VR (QUIT HANDDECK)")
            return False
        now = time.time()
        if now - state.get("tray_t", 0) > 2:
            state["tray_t"] = now
            tray.set_status("running, demo game" if args.demo else
                            "running, game linked" if tele.status in ("streaming", "connected") else
                            "running, waiting for the game")
        upd.tick(now)
        if deck.ui["page"] == "SET" and not state.get("in_set"):      # SET opened: look for a new version now
            if upd.on and now - upd.last > 60:
                upd.check()
        state["in_set"] = deck.ui["page"] == "SET"
        ut = upd.text()
        if deck.ui["values"].get("update") != ut:
            deck.ui["values"]["update"] = ut
        if upd.news:
            upd.news = False
            deck.toast("NEW HANDDECK %s: SET > CHECK FOR UPDATES" % upd.info["version"], 5)
            tray.notify("HandDeck %s is out. Install it in VR (SET > CHECK FOR UPDATES) or right-click this icon."
                        % upd.info["version"] if upd.can_install() else
                        "HandDeck %s is out: shogy-hr.com/handdeck" % upd.info["version"])
        if now - state.get("flag_check", 0) > 1:
            state["flag_check"] = now
            try:
                if os.path.getmtime(takeover) > started and open(takeover).read().strip() != str(os.getpid()):
                    if open(takeover).read().startswith("stop "):
                        log("closed by STOP HANDDECK")
                        state["stopped_flag"] = True
                    else:
                        log("another HandDeck was started by hand: this one closes")
                    return False
            except OSError:
                pass
        vr.update_poses()
        tray_wishes()
        if ex.service(now, bool(state.get("panel_shown"))) == "recenter":
            recenter()
        dashboard()
        if not state["placed"]:
            state["placed"] = vr.place_panel()
            if not state["placed"]:
                time.sleep(0.2)
                return True
            vr.upload_panel(panel.render(deck.ui, tele.frame, tele.allowed, tele.status), (panel.main_x0(), panel.W))
        # one window at a time: the panel steps aside while the SteamVR dashboard is open
        visible = state["user_shown"] and game_up() and (vr.dash_mode or not vr.dashboard_open())
        deck.ui["attached"] = cfg["anchor"] != "world" and not state.get("detached")
        panel.SIDES_ON = not vr.dash_mode and not deck.ui["attached"]
        base_vis = visible
        belt = False
        if visible and not vr.dash_mode and deck.ui["attached"] and not mover.on:
            if vr.arm_trackable(cfg["anchor"]):
                visible = vr.follow_wrist(cfg["anchor"])    # on the forearm: only while the arm is raised
            else:                                            # nothing to hang it on: the VIRTUAL BELT at your waist
                visible = vr.follow_belt()
                belt = True
        if belt != state.get("belt"):
            state["belt"] = belt
            log("panel on the virtual belt (no hand tracking, no controller in your hand)" if belt else
                "panel back on the %s arm" % cfg["anchor"] if deck.ui["attached"] else "virtual belt: off")
        busy = bool(mover.on or deck.ui.get("calib") or now - getattr(vr, "wrist_busy", 0.0) < 1.0)
        vr.show_panel(vr.fade(visible, not deck.ui["attached"] or belt, now, busy, GAZE_LEVEL.get(cfg.get("gaze_fade"), 1.0)))
        state["panel_shown"] = visible
        # the watch on the arm that carries the panel, with the beam up to the panel while it sits there
        if base_vis and not vr.dash_mode:            # the watch is always there (DECK OUT while the panel is in front)
            beam_to = None
            if visible and deck.ui["attached"] and cfg["arm_style"] == "wrist" and not mover.on and vr.panel_m is not None:
                pw = vr.width_m()
                ph = pw * vr.tex_h / vr.tex_w
                beam_to = (vr.panel_m[:, 3] - vr.panel_m[:, 1] * ph / 2, vr.panel_m[:, 0], pw)
            status = "ATTACH" if state.get("snap") else ("LINKED" if deck.ui["attached"] else "DECK OUT")
            wwatch.draw(watch_side(), status, beam_to, bool(state.get("snap")), alerter.top())
        else:
            wwatch.hide()
        # no watch to show the alerts (no hand tracking, no controller in your hand): the panel's header shows them
        deck.ui["hdr_alert"] = alerter.top() if vr.watch_frame(watch_side()) is None else None
        vr.width_tick()
        vr.flip()
        vr.follow_dash()
        if vr.dash_mode and vr.panel_m is None:
            visible = False          # window closed: nothing to press with a finger
        deck.follow_context()
        apply_import()            # a profile imported from the tray icon
        apply_customize()         # saved in CUSTOMIZE HANDDECK (the editor window on the PC)
        while vr.quest_events:    # a Quest switched between hands and controller: say so on the panel
            ev = vr.quest_events.pop(0)
            if ev != state.get("quest_toast") or now - state.get("quest_toast_t", 0) > 3:
                deck.toast(ev, 1.5)
                state["quest_toast"], state["quest_toast_t"] = ev, now
        sd_sync(now)
        if tele.status == "streaming" and state.get("tele_was") != "streaming":
            deck.ui["linked_at"] = time.time()
            log("connection established")
        state["tele_was"] = tele.status
        seat_or_foot()
        offer_calibration()
        run_self_check()
        alert_sounds(now)
        deck.ui["update_to"] = upd.info["version"] if upd.state == "available" and upd.info else None
        if not vr.dash_mode:                     # hits glow on their side; red alerts all round with EDGE GLOW
            vr.edge_glow(*alerter.edge(red=bool(cfg.get("edge_glow"))))
        else:
            vr.edge_glow(0)
        tips = vr.fingertips()
        if addon_box[0] is not None:
            try:
                addon_box[0].frame(tips, bool(state.get("panel_shown")) and not vr.dash_mode and cfg.get("local_addon", True))
            except Exception as e:
                log("local add-on stopped: %r" % e)
                addon_box[0] = None
        if not vr.dash_mode:
            other = "right" if watch_side() == "left" else "left"
            busy_mv = mover.on is not None or time.time() - max(mover.dropped_at, state.get("snap_t", 0.0)) < 0.8
            if wwatch.tapped(None if busy_mv else tips.get(other), None if busy_mv else vr.hand_points(other)):
                log("watch tapped")
                if cfg["anchor"] == "world" and state.get("back_arm"):
                    arm = state.pop("back_arm")        # taken off an arm: the watch puts it back on that arm
                    state["detached"] = False
                    set_anchor(arm, "watch tapped")
                    vr._watch = {"on": True, "since": 0.0, "pos": None}
                    deck.toast("BACK ON YOUR ARM")
                elif cfg["anchor"] == "world":
                    recenter()                         # the panel comes in front of you
                    deck.toast("PANEL IN FRONT OF YOU")
                elif state.get("detached"):
                    recenter()
                else:
                    deck.toast("PANEL IS ON YOUR ARM")
        vr.draw_hands(cfg["show_hands"] and game_up())
        ghosts.update("off" if vr.dash_mode else cfg["ctl_ghost"])      # CONTROLLER GHOST (SteamVR draws them itself in its dashboard)
        gun = two_finger(tips, visible)
        state["shown"] = bool(visible)
        # BLACK BOX: the last 2 minutes of tracking; saved when something odd happens or you ask (tray icon)
        why = rec.add(time.time(), vr, visible, state.get("ctl_active", False), gate.near[0] if gate.near else None)
        if state.pop("bb_save", None):
            why = "you asked (tray icon)"
        if why:
            name = rec.save(why, cfg)
            if name and why.startswith("you asked"):
                deck.toast("SAVED: HANDDECK FOLDER > BLACKBOX", 3)
        if not visible:
            deck.reset_hands()
            if vr.dash_mode:
                deck.ui["hover"] = state["laser_hover"]
                deck.ui["pressed"] = None
                ex.ui_overlay()
                draw()
            else:
                ex.ui_overlay()
                ex_draw()
            time.sleep(1 / 30)
            return True
        if not vr.dash_mode and (mover.on or mover.try_pinch(vr)):
            deck.reset_hands()
            deck.ui["handles"] = deck.ui["handle_hot"] = None
            deck.ui["moving"] = mover.update(vr, tips)
            mm = mover.msg if deck.ui["moving"] else None
            off = vr.panel_offsets() if deck.ui["moving"] else None
            if off:                                  # DISTANCE and HEIGHT follow the panel while you move it
                deck.ui["values"]["forward_m"], deck.ui["values"]["down_m"] = round(off[0], 2), round(off[2], 2)
            deck.ui["move_msg"], deck.ui["move_frac"] = (mm[0], mm[1]) if mm else (None, 0.0)
            deck.ui["hover"] = deck.ui["pressed"] = deck.ui["hold"] = None
            if not deck.ui["moving"] and not state.pop("cancelled", False):
                deck.toast("BACK ON YOUR ARM" if state.pop("snapped", False) else "PINNED HERE")
            nearest = None
        elif deck.ui["moving"]:                  # put down from elsewhere (a laser click)
            deck.ui["moving"] = False
            deck.ui["move_msg"], deck.ui["move_frac"] = None, 0.0
            deck.toast("PINNED HERE")
        elif deck.ui.get("calib"):
            vr.wrist_busy = time.time()          # the arm panel stays while you calibrate on it
            calibrate(tips)
            nearest = None
        elif resizer.update(vr, deck, tips, time.time(), panel.SIDES_ON and not belt and gun is None):
            vr.wrist_busy = time.time()          # pinching a handle: side pages or size, no key presses
            deck.reset_hands()
            nearest = None
        else:
            if gun:
                tips = {s: p for s, p in tips.items() if s != gun}     # the laser hand doesn't press with its finger
            tips, main_hand = deck.choose(tips, vr)
            res, nearest = deck.step(tips, vr)
            if res == "recenter":
                recenter()
            elif isinstance(res, tuple) and res[0] == "grab" and res[1] in tips and not vr.dash_mode:
                mover.start(res[1], "poke", tips[res[1]], vr)
                deck.ui["moving"] = True
            if vr.dash_mode and isinstance(res, tuple) and res[0] == "grab":
                deck.toast("MOVE IT WITH STEAMVR")
            if deck.ui["hover"] is None and state["laser_hover"] is not None:
                deck.ui["hover"] = state["laser_hover"]
            if state["laser_hold"]:
                deck.ui["hold"] = (state["laser_hold"][0], (time.time() - state["laser_hold"][1]) / deck.hold_for(state["laser_hold"][0]))
            # fingertip marker near the panel, so you can see where HandDeck thinks your finger is
            if nearest and nearest[0] < 0.12:
                vr.wrist_busy = time.time()        # a hand works on the panel: the arm panel stays
            fd = cfg["finger_dot"]
            show = bool(fd != "off" and nearest and nearest[0] < 0.15 and nearest[2])
            vr.show_dot(nearest[1] if show else None, dim=show and main_hand in ("left", "right") and nearest[3] != main_hand)
            # FINGER DOT ALWAYS: a dot on each bare hand's fingertip wherever your hands are (gold on the main hand,
            # faint on the other; with MAIN HAND on BOTH both gold). The one at the panel stays as above.
            if fd == "always":
                main = cfg["primary_hand"] if cfg["primary_hand"] in ("left", "right") else None
                bt = vr.bare_tips()
                if show:
                    first = nearest[3]
                elif main is not None:
                    first = main if main in bt else None
                else:
                    first = "right" if "right" in bt else ("left" if "left" in bt else None)
                if not show:
                    vr.show_dot(bt[first] if first else None, facing=True)
                others = [sd for sd in bt if sd != first]
                vr.show_dot2(bt[others[0]] if others else None, gold=bool(others) and (main is None or others[0] == main))
            else:
                vr.show_dot2(None)
            if state.get("gun_hit") is not None:
                vr.wrist_busy = time.time()
                deck.ui["hover"] = state["gun_hit"][0]
                vr.show_dot(state["gun_hit"][1])
        if mover.on:
            vr.show_dot(None)
            vr.show_dot2(None)
        plugins_pass(time.time(), [deck.ui.get("pressed"), state.get("laser_down"), ex.pointer.pressed])
        ex.ui_overlay()
        draw()
        now = time.time()
        if not args.demo and tele.status in ("no passphrase", "wrong passphrase") and now - state["last_pass_check"] > 10:
            state["last_pass_check"] = now
            p = cfg["passphrase"] or find_passphrase(game_roots(cfg["game_dirs"]), lambda m: None)
            if p and p != tele.passphrase:
                log("new passphrase found in the game profile")
                tele.passphrase = p
        time.sleep(1 / 90)
        return True

    errors = 0
    if sys.platform == "win32":
        try:     # a little above normal: the watch and the panel keep up while the game loads (not "high")
            import ctypes
            ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x00008000)
            log("process priority: above normal")
        except Exception as e:
            log("process priority not changed (%r)" % e)
    pace = {"t": time.time(), "n": 0, "said": 0.0}
    try:
        while True:
            try:
                if not frame():
                    break
                errors = 0
                pace["n"] += 1
                tn = time.time()
                if not state.get("shown"):
                    pace["t"], pace["n"] = tn, 0     # hidden panel: HandDeck runs slower on purpose (30 a second)
                elif tn - pace["t"] >= 5:
                    rate = pace["n"] / (tn - pace["t"])
                    if rate < 30 and tn - pace["said"] > 60:
                        pace["said"] = tn
                        log("HandDeck slowed down: %.0f passes a second for 5 s (the PC or the game is very busy)" % rate)
                    pace["t"], pace["n"] = tn, 0
            except Exception as e:
                # one bad frame (SteamVR busy, headset asleep, a bug) must not close HandDeck
                if not isinstance(e, openvr.OpenVRError) and errors in (0, 9):
                    log("error, carrying on:\n" + traceback.format_exc().rstrip())
                errors += 1
                if errors in (1, 10) or errors % 100 == 0:
                    log("SteamVR error (%r), carrying on (%d)" % (e, errors))
                if errors > 900:          # about 15 s of nothing but errors: SteamVR is gone
                    log("SteamVR keeps failing; stopping")
                    state["steamvr_gone"] = True
                    break
                time.sleep(1 / 60)
    except KeyboardInterrupt:
        pass
    finally:
        ex.close()
        tele.stop()
        bp.close()
        plug.stop()
        try:
            ghosts.close()
        except Exception:
            pass
        try:
            vr.shutdown()
        except Exception:
            pass
        back = state.get("steamvr_gone") and not state.get("leave") and not args.demo and (
            not args.steamvr or cfg.get("win_start"))
        if back:
            # started by hand (or with Windows): SteamVR closed, HandDeck goes back to the desktop and the phone
            # (1.0.0 closed). Started by SteamVR: it closes with it, as before.
            import subprocess
            argv = [sys.executable] + [a for a in sys.argv if a not in ("--restarted", "--updated", "--after-vr",
                                                                         "--steamvr")] + ["--after-vr"]
            try:
                subprocess.Popen(argv, cwd=HOME, close_fds=True)
                log("SteamVR closed: HandDeck goes back to the desktop")
            except OSError as e:
                log("SteamVR closed; HandDeck could not start again without VR (%r)" % e)
        log("=== HandDeck stop ===")
        tray.close()
        if state.get("stopped_flag"):
            try:
                with open(takeover, "w") as f:
                    f.write("stopped")
            except OSError:
                pass
    os._exit(0)

if __name__ == "__main__":
    sys.exit(main())
