"""The panel away from VR: on the desktop (desk.py), on a phone or tablet (phone.py), and the keys and buttons that
open it or move through its keys (inputs.py). The main loop calls service() every pass, with or without SteamVR,
and picture() with each new panel picture.

A click, a touch or HAT NAVIGATION's press goes through the same Deck.press() as a finger in VR: the same keys, the
same hold for red-edged keys, the same telemetry actions. Nothing here sends anything to the game by itself.
"""
import os
import sys
import time

from handdeck import inputs, panel

GAME_EXE = "starcitizen.exe"          # the game's program (Bin64\StarCitizen.exe)
_W = {}


def foreground_exe():
    """The program of the window in front, as a lower-case file name; "" for HandDeck's own windows (its tray menu,
    the panel); None when Windows doesn't say (or not on Windows)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes as wt
        if not _W:
            u, k = ctypes.WinDLL("user32"), ctypes.WinDLL("kernel32")
            u.GetForegroundWindow.restype = wt.HWND
            u.GetWindowThreadProcessId.argtypes = (wt.HWND, ctypes.POINTER(wt.DWORD))
            k.OpenProcess.restype = wt.HANDLE
            k.OpenProcess.argtypes = (wt.DWORD, wt.BOOL, wt.DWORD)
            k.QueryFullProcessImageNameW.argtypes = (wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD))
            k.CloseHandle.argtypes = (wt.HANDLE,)
            u.GetWindowTextW.argtypes = (wt.HWND, wt.LPWSTR, ctypes.c_int)
            _W.update(u=u, k=k)
        u, k = _W["u"], _W["k"]
        hwnd = u.GetForegroundWindow()
        if not hwnd:
            return None
        pid = wt.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == os.getpid():
            return ""
        h = k.OpenProcess(0x1000, False, pid.value)          # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            # a program that can't be looked at (the game's anti-cheat may refuse): its window title says
            t = ctypes.create_unicode_buffer(256)
            u.GetWindowTextW(hwnd, t, 256)
            return GAME_EXE if t.value.strip().lower().startswith("star citizen") else None
        try:
            buf = ctypes.create_unicode_buffer(1024)
            n = wt.DWORD(1024)
            if not k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
                return None
            return os.path.basename(buf.value).lower()
        finally:
            k.CloseHandle(h)
    except Exception:
        return None


LEARN_KEYS = ("desk_key", "nav")
OWN_KEYS = ("desk_key", "nav", "phone_show", "phone_new")   # handled by setting()
NAV_DIRS = ("nav_up", "nav_down", "nav_left", "nav_right")
NAV_REPEAT = (0.45, 0.16)             # a held direction moves again after 0.45 s, then every 0.16 s


def short(text, n=28):
    """A SET value that fits its cell."""
    return text if len(text) <= n else text[:n - 1].rstrip() + "\u2026"


def nav_step(cur, direction, cells, tabs):
    """The key next to cur in that direction ("up", "down", "left", "right"): the nearest one whose middle lies that
    way, preferring keys straight in line. cur: ("btn", i) | ("tab", name) | None. Returns the new target."""
    boxes = [(("btn", i), b) for i, b in enumerate(cells)] + [(("tab", n), b) for n, b in tabs.items()]
    if not boxes:
        return None
    here = dict(boxes).get(cur) if cur else None
    if here is None:
        return boxes[0][0]
    cx, cy = (here[0] + here[2]) / 2, (here[1] + here[3]) / 2
    best = None
    for t, b in boxes:
        if t == cur:
            continue
        x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        dx, dy = x - cx, y - cy
        main, side = {"up": (-dy, dx), "down": (dy, dx), "left": (-dx, dy), "right": (dx, dy)}[direction]
        if main <= 4:
            continue
        score = main + 2.5 * abs(side)
        if best is None or score < best[0]:
            best = (score, t)
    return best[1] if best else cur


class Pointer:
    """A mouse, a touch or HAT NAVIGATION's press on the panel: press at once, or hold a red-edged key."""

    def __init__(self, deck, click):
        self.deck, self.click = deck, click
        self.hover = None
        self.down = None              # (target, t0, src)
        self.pressed = None

    def target_at(self, x, y):
        x -= panel.main_x0() if panel.SIDES_ON and panel.side_count() else 0
        return panel.hit_any(x, y, laser=True)

    def press(self, t, src, now):
        """A press on target t. Returns 'drag' (the panel's handle, from the desktop), 'recenter' or None."""
        if t is None or self.deck.ui.get("calib"):
            return None
        if t[0] == "move":
            return "drag" if src == "desk" else None
        r = self.deck.press(t, False)
        if r == "hold":
            self.down = (t, now, src)
        else:
            self.click()
        self.pressed = t
        return r if r == "recenter" else None

    def release(self):
        self.down = None
        self.pressed = None

    def tick(self, now):
        """Holds: fires a held key once it has been held long enough. Returns 'recenter' when that was RECENTER."""
        if not self.down:
            return None
        t, t0, _src = self.down
        frac = (now - t0) / max(0.05, self.deck.hold_for(t))
        self.deck.ui["hold"] = (t, frac)
        if frac >= 1:
            self.down = None
            r = self.deck.press(t, True)
            self.click()
            return r if r == "recenter" else None
        return None


class Extras:
    """The desktop panel, the phone and the input bindings, for main(). cfg keys: desk_mode, desk_key, desk_hold,
    desk_scale, desk_x, desk_y, nav_up/down/left/right/press, phone, phone_code; save(section, key, text) writes
    config.ini; say(text, secs) shows a line on the panel."""

    def __init__(self, cfg, log, version, deck, click, save, say, roots=lambda: []):
        self.cfg, self.log, self.version, self.deck = cfg, log, version, deck
        self.save, self.say, self.roots = save, say, roots
        self.pointer = Pointer(deck, click)
        self.desk = None
        self.phone = None
        self.inp = inputs.Inputs(log)
        self.nav = None               # the key HAT NAVIGATION is on
        self.nav_held = {}            # direction -> (since, next repeat)
        self.nav_on = False           # HAT NAVIGATION reaches the panel now (it is shown)
        self.learning = None          # ("desk_key"|"nav", step)
        self.placed = None            # (x, y, scale, since): saved a moment after you stop moving it
        self.force = False            # draw a new picture now (the desktop panel was just shown, a phone came)
        self._wanted = False
        self._qr_wait = 0.0           # the phone code was asked for while the phone server was still opening
        self._pairs_seen = 0          # phones paired so far (a new one closes the code: PHONE CONNECTED)
        self.demo = False             # main() sets it: the pretend game (the overlay key works everywhere then)
        self.front = foreground_exe   # which program is in front (tests put in their own)
        self._fg = (None, 0.0)        # (program in front, when looked)
        self._fg_seen = None          # the program in front the last time the panel followed the game
        self._away = False            # the panel went away when you left the game; it comes back with the game

    # --- start, settings
    def start(self):
        from handdeck import desk
        self.desk = desk.DeskPanel(self.log)
        self.desk.start()
        self.inp.start()
        self.apply()

    def apply(self):
        """Settings -> the desktop window, the bindings and the phone server."""
        c = self.cfg
        if self.desk is not None:
            self.desk.configure(c["desk_mode"], c["desk_scale"], c["desk_x"], c["desk_y"], c["opacity"])
        self.inp.bind("overlay", c["desk_key"] if c["desk_mode"] == "overlay" else "")
        for k in NAV_DIRS + ("nav_press",):
            self.inp.bind(k, c.get(k, ""))
        if c["phone"]:
            if not c.get("phone_code"):
                from handdeck import phone as phonemod
                c["phone_code"] = phonemod.new_code()
                self.save("phone", "code", c["phone_code"])
            if self.phone is None:
                from handdeck import phone as phonemod
                self.phone = phonemod.Phone(self.log, c["phone_code"], c.get("phone_port", phonemod.PORT), self.version)
            self.phone.start()
        elif self.phone is not None:
            self.phone.stop()
            self.phone = None
        self.values()

    def values(self):
        """What SET shows for these settings."""
        v = self.deck.ui["values"]
        devs = self.inp.devices
        one = len(devs) <= 1                     # one stick (or none): its name isn't needed

        def with_sticks(text, bindings):
            """The inputs on the first line; with two or more sticks, which stick on a second line (a name cut
            short would cut off the button number)."""
            names = []
            for b in bindings:
                for p in inputs.split(b):
                    n = inputs.stick_name(p, devs)
                    if n and n not in names:
                        names.append(n)
            return short(text) if one or not names else short(text) + "\n" + short(" + ".join(names))
        v["desk_key"] = with_sticks(inputs.describe(self.cfg["desk_key"], devs, named=False), [self.cfg["desk_key"]])
        nav = [self.cfg.get(k, "") for k in NAV_DIRS]
        if not any(nav):
            v["nav"] = "OFF"
        else:
            m = [inputs.JOY_RE.match(b) for b in nav]
            if all(m) and all(x.group(6) for x in m) and len({b.rsplit("_", 1)[0] for b in nav}) == 1:
                head = inputs.label(nav[0], devs, named=False).rsplit(" ", 1)[0]     # "HAT 1"
            else:
                head = "%d KEYS" % sum(1 for b in nav if b)
            press = self.cfg.get("nav_press")
            v["nav"] = with_sticks(head + (" + " + inputs.describe(press, devs, named=False) if press else ""),
                                   nav + [press or ""])
        for k in ("desk_mode", "desk_hold", "desk_scale", "phone"):
            v[k] = self.cfg[k]
        if self.phone is not None and self.phone.error:
            v["phone_show"] = self.phone.error.upper()
        else:
            v["phone_show"] = ("CODE " + self.cfg["phone_code"][:4] + "-" + self.cfg["phone_code"][4:]) \
                if self.cfg.get("phone_code") and self.cfg["phone"] else ""

    # --- SET page: OVERLAY KEY, HAT NAVIGATION, PHONE CODE
    def setting(self, key, direction):
        """A SET key for one of these settings. Returns True when it was one of them."""
        c = self.cfg
        if key == "desk_key":
            if direction < 0:
                self._set_binding("desk_key", "desktop", "overlay_key", "mouse4")
                self.say("OVERLAY KEY: MOUSE 4", 3)
            else:
                self._learn("desk_key", 0)
            return True
        if key == "nav":
            if direction < 0:
                for k in NAV_DIRS + ("nav_press",):
                    self._set_binding(k, "desktop", k, "")
                self.nav = None
                self.say("HAT NAVIGATION: OFF", 3)
            else:
                self._learn("nav", 0)
            return True
        if key in ("phone_show", "phone_new"):
            if not c["phone"] or self.phone is None:
                self.say("TURN ON PHONE / TABLET FIRST", 3)
            elif key == "phone_show":
                self.show_code()
            else:
                from handdeck import phone as phonemod
                c["phone_code"] = phonemod.new_code()
                self.save("phone", "code", c["phone_code"])
                self.phone.new_code(c["phone_code"])
                self.log("phone: new code (every paired phone must pair again)")
                self.show_code()
            self.values()
            return True
        return False

    def show_code(self, secs=60.0):
        """The QR code on the panel (scan it with the phone: the code is in it, nothing to type), with the address
        and the code to type by hand. Asked for while the phone server is still opening (a moment after PHONE ON),
        it comes as soon as the server listens (1.0.0 showed nothing then)."""
        if self.phone is None:
            return
        if not self.phone.url:
            self._qr_wait = time.time() + 15
            return
        self._qr_wait = 0.0
        self.deck.ui["phone_qr"] = {"url": self.phone.pair_url(), "addr": self.phone.url,
                                    "code": self.cfg["phone_code"][:4] + "-" + self.cfg["phone_code"][4:],
                                    "until": time.time() + secs}

    def _set_binding(self, key, sec, ini, binding):
        self.cfg[key] = binding
        self.save(sec, ini, binding)
        self.apply()

    def _learn(self, what, step):
        self.learning = (what, step)
        if what == "desk_key":
            self.inp.learn("desk_key")
            self.say("PRESS YOUR OVERLAY KEY NOW (KEY, MOUSE OR STICK) · ESC CANCELS", 10)
        elif step < 4:
            name = NAV_DIRS[step]
            self.inp.learn(name, single=True)
            self.say("HAT NAVIGATION: PUSH %s · ESC CANCELS" % name[4:].upper(), 10)
        else:
            self.inp.learn("nav_press", single=True)
            self.say("HAT NAVIGATION: PRESS THE BUTTON THAT PRESSES KEYS", 10)
        self.log("setting %s: waiting for a key or button" % ("the overlay key" if what == "desk_key" else "hat navigation"))

    def _learned(self, name, binding):
        what, step = self.learning or (None, 0)
        devs = self.inp.devices
        if what == "desk_key" and name == "desk_key":
            self.learning = None
            self._set_binding("desk_key", "desktop", "overlay_key", binding)
            text = inputs.describe(binding, devs)
            self.log("overlay key: %s (%s)" % (text, binding))
            hits = self._conflicts(binding)
            self.say(("OVERLAY KEY: %s" % text) + (" · ALSO IN YOUR SC BINDS: %s" % hits[0][0].upper() if hits else ""), 5)
            return
        if what != "nav":
            return
        if name in NAV_DIRS:
            m = inputs.JOY_RE.match(binding)
            if step == 0 and m and m.group(6):        # a hat: its four directions at once
                base = binding.rsplit("_", 1)[0]
                for d, k in zip(("up", "down", "left", "right"), NAV_DIRS):
                    self._set_binding(k, "desktop", k, "%s_%s" % (base, d))
                self._learn("nav", 4)
                return
            self._set_binding(name, "desktop", name, binding)
            self._learn("nav", step + 1)
            return
        if name == "nav_press":
            self.learning = None
            self._set_binding("nav_press", "desktop", "nav_press", binding)
            text = self.deck.ui["values"].get("nav", "")
            all_b = "+".join(self.cfg.get(k, "") for k in NAV_DIRS + ("nav_press",) if self.cfg.get(k))
            hits = self._conflicts(all_b)
            self.log("hat navigation: %s" % ", ".join("%s=%s" % (k, self.cfg.get(k)) for k in NAV_DIRS + ("nav_press",)))
            self.say(("HAT NAVIGATION: %s" % text) + (" · ALSO IN YOUR SC BINDS: %s" % hits[0][0].upper() if hits else ""), 5)

    def _conflicts(self, binding):
        """Your own SC binds (actionmaps.xml) that use the same input: only read, never changed."""
        xml = ""
        for root in self.roots():
            p = os.path.join(root, "USER", "Client", "0", "Profiles", "default", "actionmaps.xml")
            try:
                with open(p, encoding="utf-8", errors="replace") as f:
                    xml += f.read()
            except OSError:
                pass
        hits = inputs.conflicts(binding, xml)
        if hits:
            self.log("also in your Star Citizen binds: %s" % ", ".join("%s (%s)" % h for h in hits[:6]))
        return hits

    # --- every pass of the main loop
    def wants_picture(self):
        return bool((self.desk and self.desk.visible) or (self.phone and self.phone.clients()))

    def picture(self, img):
        if self.desk is not None and self.desk.mode != "off":
            self.desk.picture(img)
        if self.phone is not None:
            self.phone.picture(img)

    def service(self, now, vr_shown=False):
        """Clicks, touches, the overlay key and HAT NAVIGATION; holds; the desktop panel's place. Returns 'recenter'
        when RECENTER was pressed on the desktop or the phone."""
        res = None
        self.nav_on = bool(self.desk and self.desk.visible) or vr_shown
        for ev in self.inp.events():
            kind, name = ev[0], ev[1]
            if kind == "learned":
                self._learned(name, ev[2])
            elif kind == "learn_failed":
                self.learning = None
                self.say("CANCELLED" if ev[2] == "cancelled" else "NOTHING PRESSED: TRY AGAIN", 3)
            elif kind == "learn_hint":
                self.say(ev[2], 3)
            elif name == "overlay" and self.desk is not None:
                if kind == "down" and not self.game_in_front(now):
                    continue                  # MOUSE 4 is BACK in a browser: the key works only with the game in front
                self._away = False
                if self.cfg["desk_hold"] == "hold":
                    self.desk.set_shown(kind == "down")
                elif kind == "down":
                    self.desk.set_shown(not self.desk.shown)
            elif name in NAV_DIRS:
                if kind == "down":
                    self.nav_held[name] = (now, now + NAV_REPEAT[0])
                    self._nav_move(name)
                else:
                    self.nav_held.pop(name, None)
            elif name == "nav_press" and self.nav_on:
                if kind == "down" and self.nav is None:
                    self._nav_move("nav_down")            # the first press only shows where you are
                elif kind == "down":
                    r = self.pointer.press(self.nav, "nav", now)
                    res = res or r
                elif kind == "up":
                    self.pointer.release()
        for name, (since, nxt) in list(self.nav_held.items()):
            if now >= nxt:
                self.nav_held[name] = (since, now + NAV_REPEAT[1])
                self._nav_move(name)
        for src, box in (("desk", self.desk), ("phone", self.phone)):
            if box is None:
                continue
            for ev in box.events():
                if ev[0] == "placed":
                    self.placed = (ev[1], ev[2], ev[3], now)
                    continue
                kind, x, y = ev[0], ev[1], ev[2]
                if kind == "move":
                    self.pointer.hover = self.pointer.target_at(x, y) if src == "desk" else None
                    if self.pointer.down and self.pointer.down[2] == src:
                        t = self.pointer.down[0]
                        if not panel.near_any(t, x - (panel.main_x0() if panel.SIDES_ON and panel.side_count() else 0), y, 45):
                            self.pointer.release()           # slid off a held key: nothing happens
                elif kind == "leave":
                    self.pointer.hover = None
                    if self.pointer.down and self.pointer.down[2] == src:
                        self.pointer.release()
                elif kind == "down":
                    t = self.pointer.target_at(x, y)
                    r = self.pointer.press(t, src, now)
                    if r == "drag" and src == "desk":
                        self.desk.start_drag()
                    elif r:
                        res = res or r
                elif kind == "up":
                    if self.pointer.down and self.pointer.down[2] == src:
                        self.pointer.release()
                    else:
                        self.pointer.pressed = None
        r = self.pointer.tick(now)
        res = res or r
        self._follow_game(now)
        # where the panel is shown: HAT NAVIGATION and the hover highlight only there
        want = self.wants_picture()
        if want and not self._wanted:
            self.force = True
        self._wanted = want
        if self.placed and now - self.placed[3] > 1.0:
            x, y, s, _t = self.placed
            self.placed = None
            self.cfg["desk_x"], self.cfg["desk_y"], self.cfg["desk_scale"] = int(x), int(y), round(s, 3)
            self.save("desktop", "x", str(int(x)))
            self.save("desktop", "y", str(int(y)))
            self.save("desktop", "size", "%.3f" % s)
            self.deck.ui["values"]["desk_scale"] = self.cfg["desk_scale"]
        if self._qr_wait:
            if self.phone is not None and self.phone.url:
                self.show_code()
            elif self.phone is None or now > self._qr_wait:
                self._qr_wait = 0.0
                err = (getattr(self.phone, "error", "") if self.phone is not None else "") or "not ready (see HandDeck_log.txt)"
                self.say("PHONE: " + err.upper(), 5)
        pairs = getattr(self.phone, "pairs", 0) if self.phone is not None else self._pairs_seen
        if pairs != self._pairs_seen:
            self._pairs_seen = pairs
            if self.deck.ui.pop("phone_qr", None) is not None or self._qr_wait:
                self._qr_wait = 0.0
                self.say("PHONE CONNECTED", 3)
        qr = self.deck.ui.get("phone_qr")
        if qr and (now > qr["until"] or (self.phone is not None and self.phone.clients() and now - self.phone.paired_at < 2)):
            self.deck.ui.pop("phone_qr", None)        # gone after a minute, or as soon as a phone connected
        return res

    def _front_now(self, now):
        """The program in front, looked up at most 4 times a second."""
        if now - self._fg[1] >= 0.25 or now < self._fg[1]:
            self._fg = (self.front(), now)
        return self._fg[0]

    def game_in_front(self, now):
        """Star Citizen is the program in front (or HandDeck can't tell, or it runs the pretend game)."""
        fg = self._front_now(now)
        return self.demo or fg is None or fg == GAME_EXE

    def _follow_game(self, now):
        """The panel over the game goes away when you switch from the game to another program, and comes back when
        you switch back (only if it was open). HandDeck's own windows change nothing; neither does a panel you
        opened from the tray icon while another program was in front."""
        if self.desk is None or self.desk.mode != "overlay" or self.demo:
            return
        fg = self._front_now(now)
        if fg is None or fg == "":
            return
        last, self._fg_seen = self._fg_seen, fg
        if fg == last:
            return
        if fg == GAME_EXE:
            if self._away:
                self._away = False
                self.desk.set_shown(True)
        elif last == GAME_EXE and self.desk.shown:
            self._away = True
            self.desk.set_shown(False)

    def ui_overlay(self):
        """For the panel picture: where the hover highlight and a key held down are (desktop, phone, hat)."""
        ui = self.deck.ui
        if ui.get("hover") is None:
            ui["hover"] = self.pointer.hover or (self.nav if self.nav_on else None)
        if ui.get("pressed") is None and self.pointer.pressed is not None:
            ui["pressed"] = self.pointer.pressed

    def _nav_move(self, name):
        if not self.nav_on:
            return
        lay = panel.LAYOUT
        self.nav = nav_step(self.nav, name[4:], lay.cells, lay.tabs)

    def reset_place(self):
        """RESET POSITION on the desktop: the size and place it starts with."""
        self.cfg["desk_x"] = self.cfg["desk_y"] = -1
        self.cfg["desk_scale"] = 0.0
        for k, v in (("x", "-1"), ("y", "-1"), ("size", "0")):
            self.save("desktop", k, v)
        self.apply()

    def close(self):
        for x in (self.desk, self.inp):
            try:
                x.close()
            except Exception:
                pass
        if self.phone is not None:
            self.phone.stop()
