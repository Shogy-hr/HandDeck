"""Draws the panel texture with Pillow and maps texture coordinates to buttons."""
import math
import os
import sys
import time

from PIL import Image, ImageDraw, ImageFont

from . import icons, model, settings

W, H = 768, 720
PAD = 16
HEAD_H = 64
LOGO_PX = 54             # HandDeck's logo in the header (three taps on it: MEMORY shows or hides)
TAB_H = 60
GAP = 10
TAB_MIN = 66           # a tab is at least this wide; the rest of the tabs wait behind the < > arrows
STRIP_H = 230          # the Stream Deck + touch strip (dial panels)

BG = (8, 24, 24, 235)
EDGE = (36, 80, 76, 255)
INK = (213, 236, 232, 255)
DIM = (110, 150, 145, 255)
GOLD = (226, 207, 120, 255)
COL = {
    model.ON: ((26, 92, 60, 255), (121, 224, 180, 255)),
    model.OFF: ((22, 40, 40, 255), (110, 150, 145, 255)),
    model.DEPLOYING: ((90, 70, 18, 255), (240, 210, 100, 255)),
    model.RETRACTING: ((90, 70, 18, 255), (240, 210, 100, 255)),
    model.UNKNOWN: ((18, 30, 30, 255), (70, 95, 92, 255)),
    "trigger": ((16, 52, 58, 255), (140, 220, 230, 255)),
}
HOLD_RED = (230, 90, 70, 255)
TAB = (19, 47, 46, 255)
ACCENT_DARK = (42, 45, 20, 255)
PRESS = (235, 245, 240, 255)
PRESS_INK = (20, 30, 28, 255)
MID = (14, 36, 36, 255)
EMPTY = (20, 44, 42, 255)
HANDLE = (70, 110, 105, 255)
OK = (121, 224, 180, 255)
UPDATE_COL = (255, 160, 60, 255)
ARROW_COL = (255, 138, 42, 255)   # the < > arrows of the tab row
WARN = (240, 150, 90, 255)


def _c(*rgb):
    return tuple(rgb) + (255,)


# Themes: colours only (no logos). The company ones follow the colours of the Strata armour editions.
# bg, edge, ink, dim, accent, tab, accent_dark, on (base, lamp), off (base, lamp), trigger (base, lamp)
THEMES = {
    "handdeck":  ((8, 24, 24), (36, 80, 76), (213, 236, 232), (110, 150, 145), (226, 207, 120), (19, 47, 46), (42, 45, 20),
                  ((26, 92, 60), (121, 224, 180)), ((22, 40, 40), (110, 150, 145)), ((16, 52, 58), (140, 220, 230))),
    "military":  ((14, 20, 12), (64, 84, 46), (222, 230, 204), (140, 154, 112), (196, 204, 96), (30, 40, 24), (56, 64, 24),
                  ((58, 96, 40), (166, 232, 112)), ((26, 32, 22), (130, 146, 106)), ((36, 50, 30), (186, 212, 146))),
    "navy":      ((8, 16, 32), (44, 74, 122), (222, 232, 250), (132, 152, 190), (226, 200, 120), (18, 34, 62), (50, 46, 26),
                  ((30, 82, 142), (146, 204, 255)), ((14, 26, 46), (120, 140, 176)), ((22, 46, 82), (156, 204, 242))),
    "pirate":    ((14, 6, 6), (116, 24, 24), (240, 226, 220), (164, 122, 116), (226, 52, 44), (38, 10, 10), (72, 14, 14),
                  ((124, 22, 22), (255, 116, 96)), ((30, 12, 12), (150, 110, 104)), ((52, 14, 14), (242, 156, 146))),
    "alien":     ((10, 6, 22), (96, 44, 156), (232, 222, 255), (152, 132, 194), (124, 255, 124), (26, 14, 46), (30, 62, 32),
                  ((42, 112, 52), (134, 255, 144)), ((22, 14, 38), (132, 116, 172)), ((44, 22, 74), (194, 156, 255))),
    "argo":      ((20, 14, 6), (146, 84, 22), (250, 236, 215), (172, 142, 102), (255, 142, 24), (42, 28, 10), (74, 42, 8),
                  ((132, 72, 12), (255, 174, 64)), ((32, 22, 12), (156, 128, 92)), ((52, 34, 12), (255, 192, 124))),
    "arccorp":   ((24, 8, 8), (134, 42, 38), (245, 228, 220), (172, 132, 122), (242, 202, 62), (50, 14, 14), (72, 58, 14),
                  ((122, 30, 28), (255, 212, 84)), ((36, 14, 14), (160, 120, 110)), ((62, 18, 18), (250, 172, 152))),
    "crusader":  ((10, 20, 40), (64, 104, 172), (236, 242, 255), (142, 162, 202), (242, 246, 255), (20, 40, 80), (62, 82, 124),
                  ((42, 92, 172), (232, 242, 255)), ((16, 30, 56), (128, 150, 192)), ((26, 54, 100), (202, 222, 255))),
    "hurston":   ((22, 22, 22), (92, 92, 92), (236, 236, 236), (152, 152, 152), (236, 192, 42), (40, 40, 40), (72, 60, 16),
                  ((82, 82, 82), (255, 206, 62)), ((32, 32, 32), (140, 140, 140)), ((50, 50, 50), (232, 232, 232))),
    "microtech": ((226, 232, 238), (122, 152, 192), (22, 42, 72), (92, 112, 142), (30, 112, 222), (204, 214, 226), (172, 202, 242),
                  ((162, 202, 250), (20, 92, 202)), ((212, 220, 230), (92, 112, 142)), ((192, 208, 226), (30, 82, 162))),
    "greycat":   ((24, 18, 8), (152, 112, 32), (250, 240, 220), (172, 152, 112), (246, 182, 42), (46, 34, 12), (82, 60, 14),
                  ((142, 102, 22), (255, 212, 92)), ((34, 26, 12), (160, 140, 100)), ((56, 42, 16), (250, 216, 142))),
}
THEME_NAMES = tuple(THEMES)
THEME = "handdeck"


def apply_theme(name):
    """Switches every colour the panel and the dashboard page use."""
    global BG, EDGE, INK, DIM, GOLD, TAB, ACCENT_DARK, PRESS, PRESS_INK, MID, EMPTY, HANDLE, COL, THEME, OK, WARN
    name = name if name in THEMES else "handdeck"
    bg, edge, ink, dim, acc, tab, accd, on, off, trig = THEMES[name]
    light = sum(bg) > 400
    BG, EDGE, INK, DIM, GOLD = bg + (235,), _c(*edge), _c(*ink), _c(*dim), _c(*acc)
    TAB, ACCENT_DARK, MID = _c(*tab), _c(*accd), _c(*[min(255, int(c * 0.8 + t * 0.2)) for c, t in zip(bg, tab)])
    PRESS = _c(*acc) if light else _c(*[min(255, int(c * 0.25 + 190)) for c in ink])
    PRESS_INK = (255, 255, 255, 255) if light else _c(*[int(c * 0.6) for c in bg])
    EMPTY = _c(*[int(b * 0.5 + e * 0.5) for b, e in zip(bg, tab)])
    HANDLE = _c(*[int(d * 0.7 + b * 0.3) for d, b in zip(dim, bg)])
    OK, WARN = ((20, 140, 90, 255), (200, 90, 20, 255)) if light else ((121, 224, 180, 255), (240, 150, 90, 255))
    COL = {
        model.ON: (_c(*on[0]), _c(*on[1])),
        model.OFF: (_c(*off[0]), _c(*off[1])),
        model.DEPLOYING: ((90, 70, 18, 255), (240, 210, 100, 255)),
        model.RETRACTING: ((90, 70, 18, 255), (240, 210, 100, 255)),
        model.UNKNOWN: (_c(*[int(c * 0.85 + t * 0.15) for c, t in zip(bg, off[0])]), _c(*[int(d * 0.6 + b * 0.4) for d, b in zip(dim, bg)])),
        "trigger": (_c(*trig[0]), _c(*trig[1])),
    }
    THEME = name

_FONT_CACHE = {}


def font(size, bold=True):
    key = (size, bold)
    if key in _FONT_CACHE:
        return _FONT_CACHE[key]
    names = (["bahnschrift.ttf", "segoeuib.ttf", "arialbd.ttf"] if bold else ["bahnschrift.ttf", "segoeui.ttf", "arial.ttf"]) + \
            ["DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"]
    dirs = [os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts"), "/usr/share/fonts/truetype/dejavu"]
    f = None
    for n in names:
        for d in dirs:
            p = os.path.join(d, n)
            if os.path.exists(p):
                try:
                    f = ImageFont.truetype(p, size)
                    break
                except OSError:
                    pass
        if f:
            break
    _FONT_CACHE[key] = f or ImageFont.load_default()
    return _FONT_CACHE[key]


class Layout:
    """Where everything is on the panel picture. The HandDeck style is 4 x 4 keys; the Stream Deck style takes
    the shape of the deck (columns x rows keys, and a strip of dial panels below)."""

    def __init__(self):
        global W, H
        cols, rows, ndial = model.shape()
        self.sd = model.STYLE == "streamdeck"
        top = PAD + HEAD_H + TAB_H + GAP + 4
        if self.sd:
            kw = max(150, (768 - 2 * PAD - (cols - 1) * GAP) // cols)
            kh = 140
            W = 2 * PAD + cols * kw + (cols - 1) * GAP
            H = top + rows * kh + (rows - 1) * GAP + ((GAP + 8 + STRIP_H) if ndial else 0) + PAD
        else:
            W, H = 768, 720
        self.W, self.H = W, H
        self.page = None                          # set by HandDeck: which page the hits are for
        self.bp_rows = []                         # BLUEPRINTS: the rows you can hold, [(box, name, how)] as drawn
        # the tab row: < (tabs of one group) > RECENTER SET PHONE. The arrows page through the groups; the bar
        # always keeps its places, so nothing moves under your finger.
        sw, kw_, rw = 62, 62, 120                 # the arrows; SET and PHONE (an icon each); RECENTER (icon and name)
        if not self.sd and W < 900:               # the narrow HandDeck style: a little smaller, so 5 tabs still fit
            sw, kw_, rw = 54, 52, 98
        free = W - 2 * PAD - 2 * sw - 2 * kw_ - rw - 5 * GAP
        cap = max(3, (free + GAP) // (TAB_MIN + GAP))
        self.slots = max(1, min(cap, len(model.tab_order())))
        tw = (free - (self.slots - 1) * GAP) / self.slots
        y0, y1 = PAD + HEAD_H, PAD + HEAD_H + TAB_H
        self.fixed = {"PAGE<": (PAD, y0, PAD + sw, y1)}
        x = PAD + sw + GAP
        self.slot_boxes = []
        for _ in range(self.slots):
            self.slot_boxes.append((int(x), y0, int(x + tw), y1))
            x += tw + GAP
        self.fixed["PAGE>"] = (int(x), y0, int(x) + sw, y1)
        x = int(x) + sw + GAP
        self.fixed["RECENTER"] = (x, y0, W - PAD - 2 * kw_ - 2 * GAP, y1)
        self.fixed["SET"] = (W - PAD - 2 * kw_ - GAP, y0, W - PAD - kw_ - GAP, y1)
        self.fixed["PHONE"] = (W - PAD - kw_, y0, W - PAD, y1)    # the phone code (QR) at once, to connect a phone
        self.groups = model.tab_groups(self.slots)
        self.view = 0                             # which group the bar shows
        # grab handle: the middle of the header (hold it, or pinch it, to move the panel)
        self.handle = (W // 2 - 130, PAD - 4, W // 2 + 130, PAD + HEAD_H - 6)
        self.logo_box = (PAD - 4, PAD - 3, PAD + LOGO_PX + 4, PAD + LOGO_PX + 5)   # tapped 3 times: MEMORY shows or hides
        # the 4 x 4 grid (HandDeck pages, and SET in either style)
        bw = (W - 2 * PAD - 3 * GAP) / 4
        bh = (H - top - PAD - 3 * GAP) / 4
        self.grid4 = [(PAD + c * (bw + GAP), top + r * (bh + GAP), PAD + c * (bw + GAP) + bw, top + r * (bh + GAP) + bh)
                      for r in range(4) for c in range(4)]
        self.strip = None
        if self.sd:
            self.deck = [(PAD + c * (kw + GAP), top + r * (kh + GAP), PAD + c * (kw + GAP) + kw, top + r * (kh + GAP) + kh)
                         for r in range(rows) for c in range(cols)]
            if ndial:
                sy = top + rows * kh + (rows - 1) * GAP + GAP + 8
                dw = (W - 2 * PAD - (ndial - 1) * GAP) / ndial
                self.deck += [(PAD + i * (dw + GAP), sy, PAD + i * (dw + GAP) + dw, sy + STRIP_H) for i in range(ndial)]
                self.strip = (PAD - 6, sy - 6, W - PAD + 6, sy + STRIP_H + 6)
        else:
            self.deck = self.grid4

    @property
    def tabs(self):
        """name -> box of what the tab row shows now (the tabs of the group on view, the arrows, RECENTER, SET,
        PHONE)."""
        g = self.groups[self.view % len(self.groups)] if self.groups else []
        out = {"PAGE<": self.fixed["PAGE<"]}
        out.update({name: box for name, box in zip(g, self.slot_boxes)})
        for k in ("PAGE>", "RECENTER", "SET", "PHONE"):
            out[k] = self.fixed[k]
        return out

    def group_of(self, tab):
        for i, g in enumerate(self.groups):
            if tab in g:
                return i
        return None

    def show_tab(self, tab):
        """Puts the bar on the group that has this tab (when the game switched the page, say)."""
        i = self.group_of(tab)
        if i is not None:
            self.view = i

    def page_tabs(self, step):
        """The < > arrows: the next or the previous group (round)."""
        if self.groups:
            self.view = (self.view + step) % len(self.groups)

    @property
    def cells(self):
        return self.deck if (self.sd and model.is_sd(self.page)) else self.grid4

    offer_until = 0.0          # CALIBRATE FINGER? band: its two halves are keys while it shows
    update_box = None          # the UPDATE badge in the header (only while a new version is out)
    bpnew_until = 0.0          # NEW BLUEPRINT band: SEE LIST and OK are keys while it shows
    bpnew_name = ""

    def bpnew_box(self):
        """The NEW BLUEPRINT band: (see list half, ok half), or None when it isn't showing."""
        if time.time() > self.bpnew_until or self.offer_box():
            return None
        y0 = self.H - 176
        return (60, y0, self.W // 2 - 6, y0 + 140), (self.W // 2 + 6, y0, self.W - 60, y0 + 140)

    def offer_box(self):
        """The CALIBRATE FINGER? band: (start half, later half), or None when it isn't showing."""
        if time.time() > self.offer_until:
            return None
        y0 = self.H - 176
        return (60, y0, self.W // 2 - 6, y0 + 140), (self.W // 2 + 6, y0, self.W - 60, y0 + 140)

    def hit(self, u, v):
        ob = self.offer_box()
        if ob:
            for name, (x0, y0, x1, y1) in zip(("start", "later"), ob):
                if x0 <= u <= x1 and y0 <= v <= y1:
                    return ("offer", name)
        bb = self.bpnew_box()
        if bb:
            for name, (x0, y0, x1, y1) in zip(("list", "ok"), bb):
                if x0 <= u <= x1 and y0 <= v <= y1:
                    return ("bpnew", name)
        if self.update_box:
            x0, y0, x1, y1 = self.update_box
            if x0 <= u <= x1 and y0 <= v <= y1:
                return ("update", None)
        x0, y0, x1, y1 = self.handle
        if x0 <= u <= x1 and y0 <= v <= y1:
            return ("move", None)
        x0, y0, x1, y1 = self.logo_box
        if x0 <= u <= x1 and y0 <= v <= y1:
            return ("logo", None)
        for name, (x0, y0, x1, y1) in self.tabs.items():
            if x0 <= u <= x1 and y0 <= v <= y1:
                return ("tab", name)
        for (x0, y0, x1, y1), name, _how in self.bp_rows:       # by name: a row that moves keeps its press
            if x0 <= u <= x1 and y0 <= v <= y1:
                return ("bprow", name)
        for i, (x0, y0, x1, y1) in enumerate(self.cells):
            if x0 <= u <= x1 and y0 <= v <= y1:
                return ("btn", i)
        return None

    def hit_laser(self, u, v):
        """As hit, but for a laser the whole header strip is the handle (the small handle was hard to hit)."""
        if self.update_box:
            x0, y0, x1, y1 = self.update_box
            if x0 <= u <= x1 and y0 <= v <= y1:
                return ("update", None)
        x0, y0, x1, y1 = self.logo_box
        if x0 <= u <= x1 and y0 <= v <= y1:
            return ("logo", None)
        if PAD - 4 <= v <= PAD + HEAD_H - 4 and 0 <= u <= self.W:
            return ("move", None)
        return self.hit(u, v)

    def box(self, target):
        kind, val = target
        if kind == "move":
            return self.handle
        if kind == "offer":
            ob = self.offer_box()
            return (ob[0] if val == "start" else ob[1]) if ob else None
        if kind == "bpnew":
            bb = self.bpnew_box()
            return (bb[0] if val == "list" else bb[1]) if bb else None
        if kind == "update":
            return self.update_box
        if kind == "logo":
            return self.logo_box
        if kind == "tab":
            return self.tabs.get(val)
        if kind == "bprow":
            return next((b for b, name, _how in self.bp_rows if name == val), None)
        c = self.cells
        return c[val] if 0 <= val < len(c) else None

    def near(self, target, u, v, margin):
        """True when (u, v) is on target or within margin pixels of it."""
        b = self.box(target)
        return b is not None and b[0] - margin <= u <= b[2] + margin and b[1] - margin <= v <= b[3] + margin

LAYOUT = Layout()
apply_theme("handdeck")


def relayout(page=None):
    """After the style or the deck changed: new tabs, new shape (and a new picture size)."""
    global LAYOUT
    LAYOUT = Layout()
    LAYOUT.page = page
    if page:
        LAYOUT.show_tab(model.BP_TAB if page == "BPLIST" else model.tab_of(page))
    set_sides(*side_names())                 # the side pages take the new shape too
    return LAYOUT


# --- SIDE PAGES: pull the panel's left or right edge out and more pages stand beside it (3 pages in all) -------
SIDE_GAP = 20            # pixels between the panel and a side page
MAX_SIDES = 2
SIDES = {"left": [], "right": []}     # each: {"page", "layout", "hover", "pressed", "hold"}; [0] is next to the panel
SIDES_ON = True          # HandDeck turns them off while the panel is on the arm (or in the SteamVR dashboard)


def side_pages_ok(name):
    return name in model.PAGES and name not in model.SPECIAL


def _side_default(taken):
    """The page a new side page starts on: INFO if it isn't on show, else the next tab that isn't."""
    order = [p for t in model.PAGE_ORDER if t != model.BP_TAB for p in (model.GROUPS.get(t) or (t,))]
    for name in ["INFO"] + order:
        if side_pages_ok(name) and name not in taken:
            return name
    return order[0] if order else model.first_page()


def _side_entry(name):
    lay = Layout()
    lay.page = name
    lay.show_tab(model.tab_of(name))
    return {"page": name, "layout": lay, "hover": None, "pressed": None, "hold": None}


def side_names():
    return [e["page"] for e in SIDES["left"]], [e["page"] for e in SIDES["right"]]


def set_sides(left, right, main_page=None):
    """The side pages by name, next to the panel outwards (unknown names get a page of their own)."""
    taken = {main_page} if main_page else set()
    out = {"left": [], "right": []}
    for where, names in (("left", left), ("right", right)):
        for name in list(names)[:MAX_SIDES]:
            if sum(len(v) for v in out.values()) >= MAX_SIDES:
                break
            if not side_pages_ok(name):
                name = _side_default(taken | {e["page"] for v in out.values() for e in v})
            out[where].append(_side_entry(name))
            taken.add(name)
    SIDES["left"], SIDES["right"] = out["left"], out["right"]


def side_add(where, main_page=None):
    """One more page on that side (3 pages in all at most). Returns its name or None."""
    if side_count() >= MAX_SIDES:
        return None
    taken = {main_page} | {e["page"] for v in SIDES.values() for e in v}
    e = _side_entry(_side_default(taken))
    SIDES[where].append(e)
    return e["page"]


def side_remove(where):
    if SIDES[where]:
        SIDES[where].pop()


def side_count():
    return len(SIDES["left"]) + len(SIDES["right"])


def main_x0():
    """Where the panel itself starts in the panel picture (side pages on its left come first)."""
    return len(SIDES["left"]) * (W + SIDE_GAP) if SIDES_ON else 0


def full_size():
    n = side_count() if SIDES_ON else 0
    return W + n * (W + SIDE_GAP), H


def _side_at(u):
    """Which side page is at u (panel pixels, the panel itself from 0 to W): ((where, k), x0) or None."""
    if not SIDES_ON:
        return None
    for where, sign in (("right", 1), ("left", -1)):
        for k, _e in enumerate(SIDES[where]):
            x0 = W + SIDE_GAP + k * (W + SIDE_GAP) if sign > 0 else -(k + 1) * (W + SIDE_GAP)
            if x0 <= u <= x0 + W:
                return (where, k), x0
    return None


def side_entry(key):
    where, k = key
    s = SIDES.get(where) or []
    return s[k] if 0 <= k < len(s) else None


def _side_hit(e, u, v):
    """A tap on a side page: its tab bar (no RECENTER, SET, PHONE or BLUEPRINTS there) or a key."""
    L = e["layout"]
    for name, (x0, y0, x1, y1) in L.tabs.items():
        if name in ("RECENTER", "SET", "PHONE", model.BP_TAB, model.MEM_TAB):
            continue
        if x0 <= u <= x1 and y0 <= v <= y1:
            return ("tab", name)
    for i, (x0, y0, x1, y1) in enumerate(L.cells):
        if x0 <= u <= x1 and y0 <= v <= y1:
            return ("btn", i)
    return None


def hit_any(u, v, laser=False):
    """What is at (u, v): the panel's own targets (u from 0 to W), or ("side", (where, k), target) on a side page."""
    if -2 <= u <= W + 2 or not SIDES_ON:
        return LAYOUT.hit_laser(u, v) if laser else LAYOUT.hit(u, v)
    s = _side_at(u)
    if s is None:
        return None
    key, x0 = s
    t = _side_hit(side_entry(key), u - x0, v)
    return ("side", key, t) if t else None


def near_any(target, u, v, margin):
    if target and target[0] == "side":
        s = _side_at(u)
        e = side_entry(target[1])
        if e is None or s is None or s[0] != target[1]:
            return False
        return e["layout"].near(target[2], u - s[1], v, margin)
    return LAYOUT.near(target, u, v, margin)


def _render_side(e, num, ui, frame, allowed, status):
    """A side page: the same keys and tab bar as the panel, its own page; PAGE 2 / 3 instead of the header."""
    global LAYOUT
    keep = LAYOUT
    LAYOUT = e["layout"]
    try:
        sui = {"page": e["page"], "hover": e["hover"], "pressed": e["pressed"], "hold": e["hold"], "toast": "",
               "toast_until": 0, "values": ui.get("values", {}), "views": ui.setdefault("views", {}),
               "linked_at": ui.get("linked_at", 0)}
        img = _render(sui, frame, allowed, status)
    finally:
        LAYOUT = keep
    d = ImageDraw.Draw(img)
    L = e["layout"]
    d.rectangle((8, 8, W - 8, PAD + HEAD_H - 6), fill=BG)
    d.text((PAD + 4, PAD + 2), "PAGE %d" % num, font=font(28), fill=GOLD)
    d.text((PAD + 4, PAD + 36), "tap a tab to change it", font=font(16, False), fill=DIM)
    for name in ("RECENTER", "SET", "PHONE"):
        b = L.tabs.get(name)
        if b:
            d.rectangle((b[0] - 2, b[1] - 2, b[2] + 2, b[3] + 2), fill=BG)
    for t in (model.BP_TAB, model.MEM_TAB):  # BLUEPRINTS and MEMORY stay on the panel itself
        bpb = L.tabs.get(t)
        if bpb:
            d.rounded_rectangle(bpb, radius=10, fill=BG, outline=EMPTY, width=1)
    return img


def _draw_handles(img, ui, x_main):
    """Gold handles on the edges and corners while a fingertip is near one: pinch it (thumb and index finger)
    and pull. The side edges add or take away a side page; a corner makes the whole panel bigger or smaller."""
    hs = ui.get("handles")
    if not hs:
        return
    d = ImageDraw.Draw(img)
    w, h = img.size
    hot = ui.get("handle_hot")
    col = lambda name: GOLD if name == hot else _c(*[int(c * 0.8) for c in GOLD[:3]])    # noqa: E731
    if "left" in hs or "right" in hs:
        for name, x in (("left", 0), ("right", w - 12)):
            if name in hs:
                d.rounded_rectangle((x, h / 2 - 70, x + 12, h / 2 + 70), radius=6, fill=col(name))
    L = 64
    for name, (cx, cy, sx, sy) in (("corner-lt", (0, 0, 1, 1)), ("corner-rt", (w - 1, 0, -1, 1)),
                                    ("corner-lb", (0, h - 1, 1, -1)), ("corner-rb", (w - 1, h - 1, -1, -1))):
        if name in hs:
            c = col(name)
            d.line((cx, cy + sy * 4, cx + sx * L, cy + sy * 4), fill=c, width=10)
            d.line((cx + sx * 4, cy, cx + sx * 4, cy + sy * L), fill=c, width=10)
SET_ROWS = 3      # settings per SET page; the 4th row pages through them
BP = None         # the BLUEPRINTS store (bpstore.Blueprints), set by HandDeck
MEM = None        # the MEMORY game (memory.Memory), set by HandDeck when its page first opens
BP_ROWS = 8       # rows on a BLUEPRINTS page (its name and number are in the page's header)
# the parts of the BLUEPRINTS list, each on pages of its own: key, the pages' name, the name GO TO says
BP_PARTS = {"mission": ("THIS MISSION CAN GIVE", "MISSION"), "recent": ("RECENTLY RECEIVED", "RECENT"),
            "start": ("EVERY PLAYER HAS THESE FROM THE START", "STARTERS")}


def set_pages():
    return (len(settings.SET_LIST) + SET_ROWS - 1) // SET_ROWS


def _center(d, box, text, f, fill):
    x0, y0, x1, y1 = box
    if "\n" in text:                     # each line centred, the lines together in the middle of the box
        lines = text.split("\n")
        _l, t, _r, b = d.textbbox((0, 0), "HAG", font=f)
        lh, gap = b - t, max(4, int((b - t) * 0.55))
        y = (y0 + y1 - (lh * len(lines) + gap * (len(lines) - 1))) / 2
        for ln in lines:
            _center(d, (x0, y, x1, y + lh), ln, f, fill)
            y += lh + gap
        return
    l, t, r, b = d.textbbox((0, 0), text, font=f)
    d.text(((x0 + x1 - (r - l)) / 2 - l, (y0 + y1 - (b - t)) / 2 - t), text, font=f, fill=fill)


def _value(d, box, text, size, fill, smallest=14):
    """A value in its box: smaller type when it is long, two lines when it has two; cut with … only when even the
    smallest type is too wide."""
    x0, y0, x1, y1 = box
    maxw = x1 - x0 - 16
    lines = text.split("\n")
    s = min(_fit_size(d, ln, maxw, size, smallest) for ln in lines)
    if len(lines) > 1:
        s = max(smallest, min(s, int((y1 - y0) / (len(lines) * 1.45))))
    f = font(s)
    out = []
    for ln in lines:
        if d.textlength(ln, font=f) > maxw:
            while ln and d.textlength(ln + "\u2026", font=f) > maxw:
                ln = ln[:-1]
            ln += "\u2026"
        out.append(ln)
    _center(d, box, "\n".join(out), f, fill)


def render(ui, frame, allowed, status):
    """ui: dict(page, hover, pressed, hold, toast, toast_until). Returns an RGBA Image: the panel, with its side
    pages beside it when there are any (pulled out at an edge)."""
    img = _render(ui, frame, allowed, status)
    if ui.get("phone_qr"):
        _phone_overlay(img, ui["phone_qr"])
    elif ui.get("moving"):
        _moving_overlay(img, ui)
    elif LAYOUT.offer_box() and not ui.get("calib"):
        _offer_overlay(img, ui)
    elif LAYOUT.bpnew_box() and not ui.get("calib"):
        _bpnew_overlay(img, ui)
    if not (SIDES_ON and side_count()):
        _draw_handles(img, ui, 0)
        return img
    for where in ("left", "right"):          # the side pages' hover, press and hold come in as ("side", key, target)
        for k, e in enumerate(SIDES[where]):
            for part in ("hover", "pressed"):
                t = ui.get(part)
                e[part] = t[2] if t and t[0] == "side" and t[1] == (where, k) else None
            hd = ui.get("hold")
            e["hold"] = (hd[0][2], hd[1]) if hd and hd[0] and hd[0][0] == "side" and hd[0][1] == (where, k) else None
    fw, fh = full_size()
    out = Image.new("RGBA", (fw, fh), (0, 0, 0, 0))
    x_main = main_x0()
    out.alpha_composite(img, (x_main, 0))
    num = 2
    for where in ("right", "left"):
        for k, e in enumerate(SIDES[where]):
            x0 = x_main + (W + SIDE_GAP) * (k + 1) * (1 if where == "right" else -1)
            out.alpha_composite(_render_side(e, num, ui, frame, allowed, status), (x0, 0))
            num += 1
    _draw_handles(out, ui, x_main)
    return out


def _phone_overlay(img, qr):
    """SHOW PHONE CODE: the QR code to scan with the phone, the address and the code to type; a tap closes it."""
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((PAD, PAD, W - PAD, H - PAD), radius=18, fill=(4, 14, 13, 245), outline=GOLD, width=3)
    _center(d, (PAD, PAD + 16, W - PAD, PAD + 56), "SCAN WITH YOUR PHONE", font(30), GOLD)
    side = min(W, H) - 2 * PAD - 210
    try:
        from handdeck import phone
        q = phone.qr_image(qr["url"], side)
        img.alpha_composite(q, ((W - side) // 2, PAD + 66))
    except Exception:
        _center(d, (PAD, H // 2 - 20, W - PAD, H // 2 + 20), "QR CODE NOT AVAILABLE", font(26), INK)
    y = PAD + 76 + side
    _center(d, (PAD, y, W - PAD, y + 34), qr["addr"].replace("http://", "").rstrip("/"), font(26), INK)
    _center(d, (PAD, y + 34, W - PAD, y + 70), "CODE  " + qr["code"], font(30), GOLD)
    t1 = "SAME WI-FI AS THIS PC  ·  THE QR HAS THE CODE IN IT  ·  TAP TO CLOSE"
    _center(d, (PAD, y + 72, W - PAD, y + 98), t1, font(_fit_size(d, t1, W - 2 * PAD - 24, 18, 12)), DIM)
    t2 = "WINDOWS ASKS ABOUT %s? ALLOW IT (PRIVATE NETWORKS)" % APP_EXE_NAME
    _center(d, (PAD, y + 98, W - PAD, y + 122), t2, font(_fit_size(d, t2, W - 2 * PAD - 24, 16, 12)), DIM)


def _offer_overlay(img, ui):
    """After the game links: CALIBRATE FINGER? with START and LATER (it goes away by itself)."""
    st, la = LAYOUT.offer_box()
    band = Image.new("RGBA", img.size, (0, 0, 0, 0))
    b = ImageDraw.Draw(band)
    b.rounded_rectangle((40, st[1] - 62, W - 40, st[3] + 16), radius=20, fill=(6, 16, 16, 230), outline=GOLD, width=3)
    img.alpha_composite(band)
    d = ImageDraw.Draw(img)
    left = max(0, int(LAYOUT.offer_until - time.time()))
    _center(d, (40, st[1] - 56, W - 40, st[1] - 8), "CALIBRATE FINGER?  (%d)" % left, font(30), GOLD)
    for box, txt, key in ((st, "START", "start"), (la, "LATER", "later")):
        hov = ui.get("hover") == ("offer", key)
        prs = ui.get("pressed") == ("offer", key)
        d.rounded_rectangle(box, radius=14, fill=PRESS if prs else (MID if key == "start" else TAB),
                            outline=GOLD if (hov or key == "start") else EDGE, width=4 if hov else 2)
        _center(d, box, txt, font(34), PRESS_INK if prs else (GOLD if key == "start" else INK))


def _bpnew_overlay(img, ui):
    """NEW BLUEPRINT: its name, with SEE LIST and OK (it goes away by itself after 20 s)."""
    sl, ok = LAYOUT.bpnew_box()
    band = Image.new("RGBA", img.size, (0, 0, 0, 0))
    b = ImageDraw.Draw(band)
    b.rounded_rectangle((40, sl[1] - 92, W - 40, sl[3] + 16), radius=20, fill=(6, 16, 16, 235), outline=GOLD, width=3)
    img.alpha_composite(band)
    d = ImageDraw.Draw(img)
    left = max(0, int(LAYOUT.bpnew_until - time.time()))
    _center(d, (40, sl[1] - 88, W - 40, sl[1] - 54), "NEW BLUEPRINT  (%d)" % left, font(26), GOLD)
    name = (LAYOUT.bpnew_name or "").upper()
    _center(d, (40, sl[1] - 54, W - 40, sl[1] - 10), name, font(_fit_size(d, name, W - 120, 34, 18)), INK)
    for box, txt, key in ((sl, "SEE LIST", "list"), (ok, "OK", "ok")):
        hov = ui.get("hover") == ("bpnew", key)
        prs = ui.get("pressed") == ("bpnew", key)
        d.rounded_rectangle(box, radius=14, fill=PRESS if prs else (MID if key == "list" else TAB),
                            outline=GOLD if (hov or key == "list") else EDGE, width=4 if hov else 2)
        _center(d, box, txt, font(34), PRESS_INK if prs else (GOLD if key == "list" else INK))


def _moving_overlay(img, ui):
    """While the panel is being moved: its whole edge glows like a lit key, and a band says how to pin it,
    with a bar that fills while you hold still."""
    glow = Image.new("RGBA", img.size, (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    for k, a in ((18, 40), (12, 70), (7, 120), (3, 230)):
        g.rounded_rectangle((k // 2, k // 2, W - 1 - k // 2, H - 1 - k // 2), radius=22, outline=GOLD[:3] + (a,), width=k)
    img.alpha_composite(glow)
    msg, frac = ui.get("move_msg") or "MOVING", float(ui.get("move_frac") or 0.0)
    d = ImageDraw.Draw(img)
    bh = 92
    y0 = H // 2 - bh // 2
    band = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(band).rounded_rectangle((60, y0, W - 60, y0 + bh), radius=18, fill=(6, 16, 16, 215), outline=GOLD, width=3)
    img.alpha_composite(band)
    f = font(34 if len(msg) < 34 else 26)
    _center(d, (60, y0 + 6, W - 60, y0 + bh - 22), msg, f, GOLD)
    if frac > 0:
        x0, x1 = 100, W - 100
        d.rounded_rectangle((x0, y0 + bh - 18, x1, y0 + bh - 10), radius=4, fill=ACCENT_DARK)
        d.rounded_rectangle((x0, y0 + bh - 18, x0 + (x1 - x0) * max(0.0, min(1.0, frac)), y0 + bh - 10), radius=4, fill=GOLD)


_LOGO = {}
# the name Windows shows for HandDeck (the firewall question, the sound mixer): HANDDECK with the setup's
# HandDeck.exe, PYTHON in a copy that runs with pythonw.exe
APP_EXE_NAME = "HANDDECK" if os.path.basename(sys.executable).lower() == "handdeck.exe" else "PYTHON"


def logo(size):
    """HandDeck's own logo (the same as on the website), size x size; None if the picture is missing."""
    if size not in _LOGO:
        try:
            src = Image.open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "phone", "icon.png")).convert("RGBA")
            _LOGO[size] = src.resize((size, size), Image.LANCZOS)
        except (OSError, ValueError):
            _LOGO[size] = None
    return _LOGO[size]


def _ellipsis(d, text, f, maxw):
    """text cut to maxw pixels (with an ellipsis)."""
    if d.textlength(text, font=f) <= maxw:
        return text
    while text and d.textlength(text + "…", font=f) > maxw:
        text = text[:-1]
    return text.rstrip() + "…"


def _render(ui, frame, allowed, status):
    _SHIP_FRAME[0] = frame
    LAYOUT.page = ui["page"]
    if ui["page"] != "BPLIST" or ui.get("calib"):
        LAYOUT.bp_rows = []                  # the BLUEPRINTS rows are only there while that list shows
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, W - 1, H - 1), radius=22, fill=BG, outline=EDGE, width=3)

    # header: the logo and the name (as on the website), the ship, the link status
    lg = logo(LOGO_PX)
    tx = PAD + 4
    if lg is not None:
        img.alpha_composite(lg, (PAD, PAD + 1))
        tx = PAD + LOGO_PX + 10
    d.text((tx, PAD + 2), "HANDDECK", font=font(30), fill=GOLD)
    room = LAYOUT.handle[0] + 70 - tx          # up to the dots of HOLD & MOVE
    ship = ""
    if frame is not None and frame.HasField("vehicle"):
        ship = frame.vehicle.state.name or frame.vehicle.state.class_name
    ha = ui.get("hdr_alert")             # ALERTS here when there's no watch to show them (no hands, no controller)
    if ha:
        lab, rgb, lit = ha
        col = tuple(rgb) + (255,) if lit else tuple(int(v * 0.45) for v in rgb) + (255,)
        d.ellipse((tx, PAD + 40, tx + 14, PAD + 54), fill=col)
        d.text((tx + 20, PAD + 34), _ellipsis(d, lab[:22], font(20), room - 20), font=font(20), fill=col)
    else:
        d.text((tx, PAD + 36), _ellipsis(d, (ship or "unofficial fan tool")[:40], font(18, False), room),
               font=font(18, False), fill=DIM)
    st_txt = {"streaming": "LINKED", "connected": "LINKED", "no game": "NO GAME", "no passphrase": "NO PASSPHRASE",
              "wrong passphrase": "WRONG PASSPHRASE", "starting": "STARTING", "demo": "DEMO"}.get(status, status.upper())
    st_col = OK if status in ("streaming", "connected", "demo") else WARN
    f = font(20)
    tw = d.textlength(st_txt, font=f)
    bx = (W - PAD - tw - 34, PAD + 8, W - PAD, PAD + 42)
    d.rounded_rectangle(bx, radius=16, outline=st_col, width=2)
    d.ellipse((bx[0] + 10, bx[1] + 11, bx[0] + 22, bx[1] + 23), fill=st_col)
    d.text((bx[0] + 28, bx[1] + 6), st_txt, font=f, fill=st_col)
    # the version under the status, and an UPDATE badge left of it while a new version is out (a tap opens
    # SET > UPDATES)
    if ui.get("version"):
        vt = "current version  %s" % ui["version"]
        d.text((W - PAD - 4 - d.textlength(vt, font=font(14, False)), PAD + 45), vt, font=font(14, False), fill=DIM)
    LAYOUT.update_box = None
    if ui.get("update_to"):
        ux0, ux1 = LAYOUT.handle[2] + 4, bx[0] - 8
        if ux1 - ux0 >= 80:
            ub = (ux0, PAD + 4, ux1, PAD + 46)
            hov_u = ui.get("hover") == ("update", None)
            d.rounded_rectangle(ub, radius=10, fill=(60, 36, 12, 255) if hov_u else None, outline=UPDATE_COL, width=3 if hov_u else 2)
            a = "NEW %s" % ui["update_to"]
            d.text(((ub[0] + ub[2] - d.textlength(a, font=font(12))) / 2, PAD + 6), a, font=font(12), fill=UPDATE_COL)
            b = "UPDATE"
            d.text(((ub[0] + ub[2] - d.textlength(b, font=font(21))) / 2, PAD + 20), b, font=font(21), fill=UPDATE_COL)
            LAYOUT.update_box = ub
    # grab handle (middle of the header)
    hx0, hy0, hx1, hy1 = LAYOUT.handle
    moving = ui.get("moving")
    hov_h = ui.get("hover") == ("move", None)
    hc = GOLD if (moving or hov_h) else HANDLE
    if moving:
        d.rounded_rectangle(LAYOUT.handle, radius=12, fill=ACCENT_DARK, outline=GOLD, width=2)
    for i in range(6):
        for j in range(2):
            cx, cy = (hx0 + hx1) / 2 - 50 + i * 20, hy0 + 14 + j * 12
            d.ellipse((cx - 3, cy - 3, cx + 3, cy + 3), fill=hc)
    if ui.get("toast") and time.time() < ui.get("toast_until", 0) and _toast_fits(d, ui["toast"]):
        _center(d, (hx0, hy0 + 30, hx1, hy1), ui["toast"], font(17), INK)
    else:
        _center(d, (hx0, hy0 + 30, hx1, hy1), "LOCKED" if ui.get("locked") else ("MOVING" if moving else "HOLD & MOVE"), font(15), hc)
    hold = ui.get("hold")
    if hold and hold[0] == ("move", None):
        frac = max(0.0, min(1.0, hold[1]))
        d.rounded_rectangle((hx0 + 10, hy1 - 6, hx0 + 10 + (hx1 - hx0 - 20) * frac, hy1 - 1), radius=2, fill=GOLD)

    # tabs
    for name, box in LAYOUT.tabs.items():
        on = name == (model.BP_TAB if ui["page"] == "BPLIST" else model.tab_of(ui["page"]))
        hov = ui.get("hover") == ("tab", name)
        prs = ui.get("pressed") == ("tab", name)
        fill = GOLD if prs else ACCENT_DARK if on else TAB
        d.rounded_rectangle(box, radius=10, fill=fill, outline=GOLD if (on or hov) else EDGE, width=3 if hov else 2)
        ink_t = PRESS_INK if prs else GOLD if on else INK
        if name == "RECENTER":
            ic = icons.get("hmd_recenter", 30, ink_t)
            cy = int((box[1] + box[3]) / 2)
            img.alpha_composite(ic, (int((box[0] + box[2]) / 2 - 15), cy - 26))
            lab = "RECENTER"
            _center(d, (box[0], cy + 4, box[2], box[3] - 4), lab, font(_fit_size(d, lab, box[2] - box[0] - 10, 17)), ink_t)
        elif name == "SET":
            ic = icons.get("ui_settings", 40, ink_t)
            img.alpha_composite(ic, (int((box[0] + box[2]) / 2 - 20), int((box[1] + box[3]) / 2 - 20)))
        elif name == "PHONE":
            ic = icons.get("ui_phone", 42, GOLD if ui.get("phone_qr") and not prs else ink_t)
            img.alpha_composite(ic, (int((box[0] + box[2]) / 2 - 21), int((box[1] + box[3]) / 2 - 21)))
        elif name in ("PAGE<", "PAGE>"):
            n = len(LAYOUT.groups)
            col = PRESS_INK if prs else (ARROW_COL if n > 1 else EDGE)
            cx, cy, r = (box[0] + box[2]) / 2, box[1] + 24, 13
            pts = [(cx - r * 0.8, cy), (cx + r * 0.6, cy - r), (cx + r * 0.6, cy + r)] if name == "PAGE<" else \
                  [(cx + r * 0.8, cy), (cx - r * 0.6, cy - r), (cx - r * 0.6, cy + r)]
            d.polygon(pts, fill=col)
            if n > 1:
                _center(d, (box[0], box[3] - 20, box[2], box[3] - 4), "%d/%d" % (LAYOUT.view % n + 1, n), font(14), DIM)
        else:
            lab = model.tab_label(name)
            size = _fit_size(d, lab, box[2] - box[0] - 8, 18)
            two = ("BLUE", "PRINTS") if lab == "BLUEPRINTS" else _halves(lab)
            if size < 15 and two:                           # too narrow for one line: BLUE / PRINTS, OBS / STUDIO
                cy = (box[1] + box[3]) / 2
                f2 = font(min(_fit_size(d, two[0], box[2] - box[0] - 8, 17), _fit_size(d, two[1], box[2] - box[0] - 8, 17)))
                _center(d, (box[0], cy - 22, box[2], cy), two[0], f2, ink_t)
                _center(d, (box[0], cy, box[2], cy + 22), two[1], f2, ink_t)
            else:
                _center(d, box, lab, font(size), ink_t)
        hold = ui.get("hold")
        if hold and hold[0] == ("tab", name):
            frac = max(0.0, min(1.0, hold[1]))
            d.rounded_rectangle((box[0] + 4, box[3] - 10, box[0] + 4 + (box[2] - box[0] - 8) * frac, box[3] - 4), radius=3, fill=HOLD_RED)

    if ui.get("calib"):
        _render_calib(d, ui["calib"])
        return img
    if ui["page"] == "SET":
        _render_set(d, img, ui)
        _long_toast(d, ui)                   # a long message shows on these pages too (1.0.4-test.5: it didn't)
        return img
    if ui["page"] == "BPLIST":
        _render_bplist(d, img, ui, frame)
        _long_toast(d, ui)
        return img
    if ui["page"] == model.MEM_TAB:          # MEMORY: with the game linked or not
        _render_memory(d, img, ui)
        _long_toast(d, ui)
        return img
    if status not in ("streaming", "demo"):
        _render_connecting(d, img, status)
        return img
    if time.time() - ui.get("linked_at", 0) < 2.5:
        _render_linked(d, img)
        return img
    # keys (and, on a Stream Deck page, the dial panels of its touch strip)
    page = model.PAGES[ui["page"]]
    if ui["page"] == "MY" and not any(page):
        c = LAYOUT.grid4
        box = (c[0][0], c[0][1], c[15][2], c[15][3])
        d.rounded_rectangle(box, radius=16, outline=EDGE, width=2)
        _center(d, (box[0], box[1] + 150, box[2], box[1] + 200), "YOUR OWN PAGE", font(34), GOLD)
        _center(d, (box[0], box[1] + 210, box[2], box[1] + 245), "Build it in the HandDeck editor:", font(20), INK)
        _center(d, (box[0], box[1] + 250, box[2], box[1] + 285), "shogy-hr.com/handdeck/editor", font(22), GOLD)
        _center(d, (box[0], box[1] + 300, box[2], box[1] + 330), "and put layout.json in the HandDeck folder", font(18), DIM)
        return img
    cells = LAYOUT.cells
    sd = model.is_sd(ui["page"])
    if sd and LAYOUT.strip:
        d.rounded_rectangle(LAYOUT.strip, radius=16, fill=_c(*[int(c * 0.45) for c in BG[:3]]), outline=EDGE, width=2)
    data = None
    for i, box in enumerate(cells):
        btn = page[i] if i < len(page) else None
        if btn is not None and btn["kind"] in model.DISPLAY + ("opmode",) or (btn and btn["kind"] == "quantum" and sd):
            if data is None:
                data = model.strip_data(frame)
        _draw_cell(d, img, ui, frame, allowed, page, i, box, data, sd)
    _long_toast(d, ui)
    return img


def _halves(lab):
    """A tab name with spaces in two lines of about the same length ('OBS STUDIO' -> 'OBS', 'STUDIO'), or None."""
    words = lab.split()
    if len(words) < 2:
        return None
    best = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
    return " ".join(words[:best]), " ".join(words[best:])


def _toast_fits(d, text):
    """A message short enough for the header, under the grab handle (wider, it ran over the title)."""
    hx0, _y0, hx1, _y1 = LAYOUT.handle
    return d.textlength(text, font=font(17)) <= hx1 - hx0 - 8


def _long_toast(d, ui):
    """A message too long for the header (what to turn on in the game, say) shows over the top of the keys,
    in up to three lines, for its few seconds."""
    t = ui.get("toast")
    if not t or _toast_fits(d, t) or time.time() >= ui.get("toast_until", 0) or not LAYOUT.cells:
        return
    x0 = min(c[0] for c in LAYOUT.cells)
    x1 = max(c[2] for c in LAYOUT.cells)
    y0 = min(c[1] for c in LAYOUT.cells)
    f = font(19)
    lines = _wrap(d, t, f, x1 - x0 - 40, 3)
    h = 22 + 26 * len(lines)
    d.rounded_rectangle((x0, y0, x1, y0 + h), radius=14, fill=ACCENT_DARK, outline=GOLD, width=2)
    for n, line in enumerate(lines):
        _center(d, (x0, y0 + 11 + 26 * n, x1, y0 + 11 + 26 * (n + 1)), line, f, INK)


def _draw_cell(d, img, ui, frame, allowed, page, i, box, data, sd):
    btn = page[i] if i < len(page) else None
    if btn is None:
        d.rounded_rectangle(box, radius=14, outline=EMPTY, width=1)
        return
    kind = btn["kind"]
    hov = ui.get("hover") == ("btn", i)
    prs = ui.get("pressed") == ("btn", i)
    if kind == "panel":
        _draw_panel(d, img, box, btn, data, view_of(ui, ui["page"], i, btn, data), hov or prs)
        return
    if kind == "gauge":
        _draw_gauge(d, img, box, btn, frame, hov)
        return
    if kind == "annunciator":
        from . import values
        v = values.raw(frame, btn["field"])
        _light(d, box, btn.get("label") or "", values.level(btn["field"], v), hov)
        return
    if kind == "status":
        online = data and data.get("online")
        col = OK if online else WARN
        d.rounded_rectangle(box, radius=14, fill=COL[model.OFF][0], outline=GOLD if hov else EDGE, width=2)
        x0, y0, x1, y1 = box
        _center(d, (x0, y0 + 10, x1, y0 + 40), "TELEMETRY", font(17), DIM)
        _center(d, (x0, y0 + 40, x1, y1 - 20), "LINKED" if online else "OFFLINE", font(26), col)
        return
    if kind == "plugin":
        _draw_plugin_key(d, img, box, btn, hov, prs)
        return
    if kind == "foreign":
        if btn.get("icon"):                  # the picture you gave it on your Stream Deck, greyed out
            _draw_sd_key(d, img, box, btn, False, False, _grey_note(btn), dim=True)
            return
        x0, y0, x1, y1 = box
        d.rounded_rectangle(box, radius=14, outline=EMPTY, width=2)
        _center(d, (x0, y0 + 10, x1, y1 - 30), btn.get("label") or "", font(19), DIM)
        _center(d, (x0, y1 - 32, x1, y1 - 8), _grey_note(btn), font(13), HANDLE)
        return
    if kind in ("open", "web", "multi"):     # the Stream Deck app's Open and Website keys, a Multi Action
        b = btn
        if kind == "multi" and btn.get("icons") and PLUGINS is not None:
            n = PLUGINS.multi_state(btn.get("ctx"), btn.get("state", 0))
            b = dict(btn, icon=btn["icons"][n] or btn.get("icon"))
        ready = kind != "multi" or btn.get("ready")
        note = None if ready else ("STREAM DECK APP ONLY" if btn.get("locked") else "ADD ITS PLUGINS")
        _draw_sd_key(d, img, box, b, hov, prs, note, dim=not ready,
                     badge="ui_plugin" if kind == "multi" else None,
                     sub={"open": "OPEN", "web": "WEBSITE", "multi": "MULTI ACTION"}[kind])
        return
    if btn["kind"] == "pageinfo":            # which page of how many, across two keys
        if i > 0 and page[i - 1] is btn:
            return
        x0, y0, _x1, _y1 = box
        cells = LAYOUT.cells
        if i + 1 < len(page) and page[i + 1] is btn:
            box = (x0, y0, cells[i + 1][2], cells[i + 1][3])
        d.rounded_rectangle(box, radius=14, outline=EDGE, width=1)
        _center(d, box, btn["label"], font(24), DIM)
        return
    state, sub, _act, ok = model.button_view(btn, frame, allowed)
    if btn["kind"] == "goto" and btn.get("target") == ui["page"]:
        state = model.ON                       # the page you are on
    base, lamp = COL.get(state, COL[model.UNKNOWN])
    if not ok and state == "trigger":
        base, lamp = COL[model.UNKNOWN]
    fill = PRESS if prs else base
    outline = GOLD if hov else (HOLD_RED if btn.get("hold") else EDGE)
    d.rounded_rectangle(box, radius=14, fill=fill, outline=outline, width=4 if hov else 2)
    x0, y0, x1, y1 = box
    hold = ui.get("hold")
    if hold and hold[0] == ("btn", i):   # hold-to-confirm progress
        frac = max(0.0, min(1.0, hold[1]))
        d.rounded_rectangle((x0 + 4, y1 - 14, x0 + 4 + (x1 - x0 - 8) * frac, y1 - 6), radius=4, fill=HOLD_RED)
    ink = PRESS_INK if prs else (INK if ok else DIM)
    if kind == "opmode":
        _center(d, (x0, y0 + 10, x1, y0 + 40), btn.get("label") or "OPER", font(20), DIM if not prs else ink)
        _center(d, (x0, y0 + 40, x1, y1 - 14), _fit_text(d, sub or "---", x1 - x0 - 16, 28), font(_fit_size(d, sub or "---", x1 - x0 - 16, 28)), ink)
        return
    if kind == "quantum" and sd and data and data.get("qt") in ("ALIGNING", "TRAVELING") and not prs:
        _draw_qt_key(d, box, data, hov)
        return
    if btn["kind"] in ("goto", "back") and btn["label"] in ("< BACK", "NEXT >"):
        _center(d, box, btn["label"], font(24), ink)
        return
    big = (btn.get("action") or "").startswith("emote_") or icons.is_mine(btn.get("icon"))   # emotes, your pictures
    isz = 58 if big else 38
    ic = icons.get(icons.key_for(btn), isz, ink)
    if ic is not None:
        img.alpha_composite(ic, (int((x0 + x1) / 2 - isz / 2), int(y0 + 8)))
    label = btn["label"]
    if big:
        _center(d, (x0, y0 + 70, x1, y0 + 96), label, font(20), ink)
    else:
        _center(d, (x0, y0 + 50, x1, y0 + 80), label, font(_fit_size(d, label, x1 - x0 - 10, 23)), ink)
    if btn["kind"] in ("goto", "back"):
        pass
    elif state != "trigger" or sub:
        lc = lamp if ok or state != "trigger" else DIM
        d.ellipse((x0 + 14, y1 - 33, x0 + 26, y1 - 21), fill=lc if state in (model.ON, model.DEPLOYING, model.RETRACTING) else None, outline=lc, width=2)
        d.text((x0 + 33, y1 - 37), sub, font=font(18), fill=PRESS_INK if prs else lc)


# --- keys of Stream Deck plugins (sdplugins.py): what the plugin sends, drawn as on a Stream Deck key ------------
PLUGINS = None                 # set by HandDeck: the plugin host (None: no plugins)
_PIC_CACHE = {}


def _scaled(pic, side, dark):
    """A plugin's picture sized for the key, with rounded corners (cached while the picture stays the same)."""
    k = (id(pic), side, dark)
    hit = _PIC_CACHE.get(k)
    if hit is not None and hit[0] is pic:
        return hit[1]
    im = pic.convert("RGBA").resize((side, side), Image.LANCZOS)
    mask = Image.new("L", (side, side), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, side - 1, side - 1), radius=max(4, side // 9), fill=255)
    a = im.getchannel("A")
    from PIL import ImageChops
    im.putalpha(ImageChops.multiply(a, mask))
    if dark:
        shade = Image.new("RGBA", im.size, (0, 0, 0, 110))
        im = Image.alpha_composite(im, Image.composite(shade, Image.new("RGBA", im.size, (0, 0, 0, 0)), im.getchannel("A")))
    if len(_PIC_CACHE) > 96:
        _PIC_CACHE.clear()
    _PIC_CACHE[k] = (pic, im)
    return im


def _shade(img, box, radius, alpha):
    """A see-through dark band over part of the panel (blended: the panel itself stays solid)."""
    x0, y0, x1, y1 = [int(v) for v in box]
    if x1 <= x0 or y1 <= y0:
        return
    band = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
    ImageDraw.Draw(band).rounded_rectangle((0, 0, x1 - x0 - 1, y1 - y0 - 1), radius=radius, fill=(0, 0, 0, alpha))
    img.alpha_composite(band, (x0, y0))


def _plugin_title(d, v, px, py, side):
    """A plugin key's title over its picture, as a Stream Deck draws it (top, middle or bottom; its colour)."""
    title = v.get("title") or ""
    if not (v.get("show", True) and title):
        return
    size = max(12, min(40, int(round((v.get("size") or 12) * side / 72.0))))
    lines = title.split("\n")[:4]
    f = font(size, bold=True)
    while size > 12 and max(d.textlength(t, font=f) for t in lines) > side - 6:
        size -= 1
        f = font(size, bold=True)
    lh = size + 3
    total = lh * len(lines)
    al = v.get("align") or "bottom"
    ty = py + 4 if al == "top" else (py + side - total - 4 if al == "bottom" else py + (side - total) // 2)
    col = _hex(v.get("color"), (255, 255, 255, 255))
    for i, t in enumerate(lines):
        w = d.textlength(t, font=f)
        d.text((px + side / 2 - w / 2, ty + i * lh), t, font=f, fill=col, stroke_width=2, stroke_fill=(0, 0, 0, 255))


def plugin_key_picture(ctx, px=144):
    """A plugin key as the plugin shows it (its picture and title, no key frame) for CUSTOMIZE HANDDECK, or None."""
    if PLUGINS is None:
        return None
    v = PLUGINS.view(ctx)
    if v.get("pic") is None and not v.get("title"):
        return None
    img = Image.new("RGBA", (px, px), (10, 21, 21, 255))
    if v.get("pic") is not None:
        img.alpha_composite(_scaled(v["pic"], px, False), (0, 0))
    _plugin_title(ImageDraw.Draw(img), v, 0, 0, px)
    return img


def _grey_note(btn):
    """What a grey key says under its name: why HandDeck can't do it."""
    why = btn.get("why")
    if why:
        return {"KEY PRESSES": "HAS KEY PRESSES", "GAME STEPS": "HAS GAME ACTIONS", "STREAM DECK STEPS": "STREAM DECK ONLY",
                "NO STEPS": "NO STEPS", "DIAL": "DIAL: NOT YET", "LOCKED": "STREAM DECK APP ONLY"}.get(why, why)
    if str(btn.get("action") or "").startswith("com.elgato.streamdeck."):
        return "STREAM DECK ONLY"
    return "OTHER PLUGIN"


def _draw_sd_key(d, img, box, btn, hov, prs, note=None, dim=False, badge=None, sub=None):
    """A key from a Stream Deck profile (Open, Website, a Multi Action, a grey key of a plugin HandDeck hasn't): the
    picture you gave it on the Stream Deck, as a Stream Deck shows it (your title over it), else its name."""
    x0, y0, x1, y1 = [int(v) for v in box]
    d.rounded_rectangle(box, radius=14, fill=None if dim else COL[model.OFF][0],
                        outline=GOLD if hov else (EMPTY if dim else EDGE), width=4 if hov else 2)
    side = max(20, min(x1 - x0, y1 - y0) - 12)
    px, py = (x0 + x1) // 2 - side // 2, (y0 + y1) // 2 - side // 2
    pic = icons.get(btn["icon"], side, INK) if btn.get("icon") else None
    if pic is not None:
        im = _scaled(pic, side, bool(prs))
        if dim:
            im = im.copy()
            im.putalpha(im.getchannel("A").point(lambda a: a * 35 // 100))
        img.alpha_composite(im, (px, py))
        if btn.get("title") and btn.get("kind") != "foreign":
            _plugin_title(d, {"title": btn["title"], "show": True, "size": 11, "align": "bottom"}, px, py, side)
    else:
        if prs:
            d.rounded_rectangle((px, py, px + side, py + side), radius=max(4, side // 9), fill=PRESS)
        ink = DIM if dim else (PRESS_INK if prs else INK)
        label = btn.get("label") or ""
        _center(d, (x0 + 6, y0 + 10, x1 - 6, y1 - (34 if (sub or note) else 10)), label,
                font(_fit_size(d, label, x1 - x0 - 16, 21, 12)), ink)
        if sub and not note:
            _center(d, (x0, y1 - 34, x1, y1 - 12), sub, font(13), DIM if dim or not prs else PRESS_INK)
    if note:
        _shade(img, (x0 + 6, y1 - 30, x1 - 6, y1 - 6), 8, 170)
        _center(d, (x0 + 6, y1 - 30, x1 - 6, y1 - 6), note, font(_fit_size(d, note, x1 - x0 - 20, 14, 10)),
                HANDLE if dim else WARN)
    if badge:
        ic = icons.get(badge, 18, HANDLE)
        if ic is not None:
            img.alpha_composite(ic, (x0 + 7, y0 + 7))


def _draw_plugin_key(d, img, box, btn, hov, prs):
    x0, y0, x1, y1 = [int(v) for v in box]
    v = PLUGINS.view(btn["ctx"]) if PLUGINS is not None else {"pic": None, "title": btn.get("label") or "",
                                                               "note": "PLUGINS OFF", "mark": None, "show": True}
    down = prs or v.get("pressed")
    d.rounded_rectangle(box, radius=14, fill=COL[model.OFF][0], outline=GOLD if hov else EDGE, width=4 if hov else 2)
    side = max(20, min(x1 - x0, y1 - y0) - 12)
    px, py = (x0 + x1) // 2 - side // 2, (y0 + y1) // 2 - side // 2
    if v.get("pic") is not None:
        img.alpha_composite(_scaled(v["pic"], side, bool(down)), (px, py))
    elif down:
        d.rounded_rectangle((px, py, px + side, py + side), radius=max(4, side // 9), fill=PRESS)
    _plugin_title(d, v, px, py, side)
    note = v.get("note")
    if note:
        _shade(img, (x0 + 6, y1 - 30, x1 - 6, y1 - 6), 8, 170)
        _center(d, (x0 + 6, y1 - 30, x1 - 6, y1 - 6), note, font(_fit_size(d, note, x1 - x0 - 20, 15, 10)), WARN)
    mark = v.get("mark")
    if mark:
        ms = int(side * 0.6)
        ic = icons.get("ui_ok" if mark == "ok" else "ui_alert", ms, OK if mark == "ok" else WARN)
        if ic is not None:
            _shade(img, (px, py, px + side, py + side), max(4, side // 9), 150)
            img.alpha_composite(ic, ((x0 + x1) // 2 - ms // 2, (y0 + y1) // 2 - ms // 2))
    plug = icons.get("ui_plugin", 18, HANDLE)               # it is a plugin's key (not HandDeck's, not the game's)
    if plug is not None:
        img.alpha_composite(plug, (x0 + 7, y0 + 7))


# --- display keys: gauges, lamps and the dial panels (they never send anything to the game) ---------------
def _fit_size(d, text, maxw, size, smallest=12):
    while size > smallest and d.textlength(text, font=font(size)) > maxw:
        size -= 1
    return size


def _fit_text(d, text, maxw, size, smallest=14):
    """The text, shortened with … only when even the smallest size is too wide."""
    f = font(_fit_size(d, text, maxw, size, smallest))
    if d.textlength(text, font=f) <= maxw:
        return text
    while text and d.textlength(text + "…", font=f) > maxw:
        text = text[:-1]
    return text + "…"


def _wrap(d, text, f, maxw, lines):
    out, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if d.textlength(t, font=f) <= maxw:
            cur = t
        else:
            if cur:
                out.append(cur)
            cur = w
        if len(out) == lines:
            break
    if cur and len(out) < lines:
        out.append(cur)
    if len(out) == lines and " ".join(out) != " ".join(text.split()):
        last = out[-1]
        while last and d.textlength(last + "…", font=f) > maxw:
            last = last[:-1]
        out[-1] = last + "…"
    return out


def _hex(c, default):
    try:
        c = c.lstrip("#")
        if len(c) == 3:
            c = "".join(x * 2 for x in c)
        return (int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), 255)
    except (ValueError, AttributeError, IndexError):
        return default


def _draw_gauge(d, img, box, btn, frame, hov):
    from . import values
    x0, y0, x1, y1 = box
    fid, look = btn["field"], btn.get("look", "number")
    if fid == "qt":
        t = model.info_view(frame)["qt"]
        _tile(d, box, *t)
        if hov:
            d.rounded_rectangle(box, radius=14, outline=GOLD, width=3)
        return
    v = values.raw(frame, fid)
    txt = values.text(fid, v)
    lvl = values.level(fid, v)
    frac = values.fraction(fid, v, btn.get("range"))
    col = _lvl_col(lvl) if lvl != "none" else INK
    title = btn.get("label") or ""
    w, h = x1 - x0, y1 - y0
    if look == "fill" and frac is not None:
        accent = _hex(btn.get("color"), None) if btn.get("color") else None
        if accent is None:
            accent = _c(*[int(c * 0.55) for c in (col if lvl != "none" else GOLD)[:3]])
        d.rounded_rectangle(box, radius=14, fill=_c(*[int(c * 0.35) for c in accent[:3]]), outline=GOLD if hov else EDGE, width=3 if hov else 2)
        fy = y1 - 3 - (h - 6) * frac
        if frac > 0:
            d.rounded_rectangle((x0 + 3, max(y0 + 3, fy), x1 - 3, y1 - 3), radius=12, fill=accent)
        _center(d, (x0, y0 + 8, x1, y0 + 36), title, font(19), INK)
        _center(d, (x0, y0 + 34, x1, y1 - 8), txt, font(_fit_size(d, txt, w - 14, 34)), INK)
        return
    d.rounded_rectangle(box, radius=14, fill=COL[model.OFF][0], outline=GOLD if hov else (col if lvl.startswith("bad") else EDGE),
                        width=3 if (hov or lvl.startswith("bad")) else 2)
    _center(d, (x0, y0 + 6, x1, y0 + 32), title, font(18), DIM)
    if look in ("ring", "arc") and frac is not None:
        r = min(w, h - 34) / 2 - 8
        cx, cy = (x0 + x1) / 2, y0 + 34 + (h - 34) / 2 - 2
        n = 24
        span, start = (360, -90) if look == "ring" else (270, 135)
        lit = int(round(frac * n))
        for k in range(n):
            a0 = start + span * k / n
            a1 = a0 + span / n * 0.62
            d.arc((cx - r, cy - r, cx + r, cy + r), a0, a1, fill=col if k < lit else EMPTY, width=max(5, int(r * 0.2)))
        if look == "ring":
            _center(d, (cx - r, cy - r, cx + r, cy + r), txt, font(_fit_size(d, txt, r * 1.4, 22)), INK)
        else:
            _center(d, (cx - r, cy - r * 0.5, cx + r, cy + r * 0.35), txt, font(_fit_size(d, txt, r * 1.4, 18)), INK)
            word = {"ok": "SAFE", "warn": "WARNING", "bad": "DANGER", "badblink": "DANGER"}.get(lvl, "")
            _center(d, (cx - r, cy + r * 0.3, cx + r, cy + r * 0.8), word, font(13), col)
        return
    sm = 26 if (frac is not None) else 12
    _center(d, (x0, y0 + 30, x1, y1 - sm), txt, font(_fit_size(d, txt, w - 14, 32)), col if lvl not in ("none", "lit") else INK)
    if frac is not None:
        bx0, bx1, by = x0 + 12, x1 - 12, y1 - 20
        if look == "bar":
            n = 12
            sw = (bx1 - bx0) / n
            for k in range(n):
                on = k < int(round(frac * n))
                d.rectangle((bx0 + k * sw + 1, by, bx0 + (k + 1) * sw - 2, by + 9), fill=col if on and lvl != "none" else (DIM if on else EMPTY))
        else:
            d.rounded_rectangle((bx0, by, bx1, by + 8), radius=4, fill=EMPTY)
            d.rounded_rectangle((bx0, by, bx0 + max(6, (bx1 - bx0) * frac), by + 8), radius=4, fill=col if lvl != "none" else DIM)


def _draw_qt_key(d, box, data, hov):
    x0, y0, x1, y1 = box
    d.rounded_rectangle(box, radius=14, fill=COL[model.OFF][0], outline=GOLD if hov else LEVEL_COL["lit"], width=3)
    _center(d, (x0, y0 + 6, x1, y0 + 30), data["qt"], font(17), INK)
    eta = model._dur(data["qt_eta"]) if data.get("qt_eta") is not None else "--"
    _center(d, (x0, y0 + 28, x1, y0 + 44), "ETA", font(12), DIM)
    _center(d, (x0, y0 + 42, x1, y1 - 36), eta, font(32), GOLD)
    if data.get("qt_dist") is not None:
        _center(d, (x0, y1 - 38, x1, y1 - 20), model._dist(data["qt_dist"]).upper().replace(" ", " "), font(15), INK)
    d.line((x0 + 18, y1 - 12, x1 - 18, y1 - 12), fill=DIM, width=2)
    d.ellipse((x1 - 24, y1 - 17, x1 - 14, y1 - 7), outline=INK, width=2)


VIEW_ALIAS = {"SPEED": "SPD", "HEADING": "HDG", "ALTITUDE": "ALT", "ATMO": "ATM", "ATMOSPHERE": "ATM", "GFORCE": "G",
              "G-FORCE": "G", "LOCATION": "LOC", "CONTRACT": "MSN", "OBJECTIVE": "OBJ"}


def view_of(ui, page, i, btn, data):
    """The view a dial panel shows: the one tapped to, else its start view (AUTO: what fits the flight)."""
    views = model.PANELS[btn["panel"]]
    v = ui.get("views", {}).get((page, i))
    if v is None:
        st = VIEW_ALIAS.get(str(btn.get("start", "")).upper(), str(btn.get("start", "")).upper())
        if st == "AUTO" or (btn["panel"] == "flight" and st not in views):
            ins = (data or {}).get("ins") or {}
            st = "ALT" if ins.get("alt") is not None else "G"
        v = st if st in views else views[0]
    if btn["panel"] == "nav" and v == "LOC" and data and data.get("qt") in ("ALIGNING", "TRAVELING"):
        v = "QT"                                   # the quantum drive takes over while it spools or travels
    return v


def _chips(d, x0, y, x1, views, cur, compact):
    """The tab chips across the top of a dial panel (tap the panel for the next one)."""
    if compact:
        f = font(13)
        tw = d.textlength(cur, font=f) + 12
        d.rounded_rectangle((x1 - tw - 6, y, x1 - 6, y + 20), radius=4, fill=GOLD)
        _center(d, (x1 - tw - 6, y, x1 - 6, y + 20), cur, f, PRESS_INK)
        return
    f = font(12 if len(views) > 4 else 13)
    widths = [d.textlength(v, font=f) + 10 for v in views]
    x = x0 + 8
    if sum(widths) + 4 * len(views) > x1 - x0 - 12:
        f = font(10)
        widths = [d.textlength(v, font=f) + 7 for v in views]
    for v, w in zip(views, widths):
        on = v == cur
        d.rounded_rectangle((x, y, x + w, y + 20), radius=4, fill=GOLD if on else None, outline=GOLD if on else EDGE, width=1)
        _center(d, (x, y, x + w, y + 20), v, f, PRESS_INK if on else DIM)
        x += w + 4


def _draw_panel(d, img, box, btn, data, view, hot):
    x0, y0, x1, y1 = box
    h = y1 - y0
    compact = h < 200
    d.rounded_rectangle(box, radius=14, fill=_c(*[int(c * 0.7) for c in BG[:3]]), outline=GOLD if hot else EDGE, width=3 if hot else 2)
    d.text((x0 + 10, y0 + 7), btn.get("label") or "", font=font(15), fill=GOLD)
    p = btn["panel"]
    if compact:
        _chips(d, x0, y0 + 6, x1, model.PANELS[p], view, True)
        top = y0 + 30
    else:
        _chips(d, x0, y0 + 30, x1, model.PANELS[p], view, False)
        top = y0 + 58
    L, R = x0 + 10, x1 - 10
    cw = R - L
    data = data or {}
    if not data.get("online"):
        _center(d, (x0, top, x1, y1 - 10), "OFFLINE", font(24), DIM)
        return

    def line(y, text, size, col, center=False):
        if text == "":
            return y
        t = _fit_text(d, text or "--", cw, size, min(size, 14))
        f = font(_fit_size(d, t, cw, size, min(size, 14)))
        if center:
            _center(d, (L, y, R, y + size + 6), t, f, col)
        else:
            d.text((L, y), t, font=f, fill=col)
        return y + size + 6

    big = 30 if compact else 34
    y = top + (2 if compact else 8)
    if p == "pilot":
        if view == "PILOT":
            y = line(y, (data.get("name") or "--"), big - 6, INK)
            cs = data.get("crime")
            y = line(y + (0 if compact else 6), "CRIMESTAT", 14, DIM)
            line(y, "CLEAN" if not cs else "CS %d" % cs, 24, LEVEL_COL["ok"] if not cs else LEVEL_COL["bad"])
            if not compact:
                r = 30
                cx, cy = R - r, y1 - r - 14
                colb = LEVEL_COL["ok"] if not cs else LEVEL_COL["bad"]
                d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=colb, width=5)
                _center(d, (cx - r, cy - r, cx + r, cy + r), str(cs or 0), font(26), colb)
        elif view == "LAW":
            y = line(y, "JURISDICTION", 14, DIM)
            y = line(y, data.get("jur") or "UNGOVERNED", big - 8, INK)
            arm = data.get("armistice")
            line(y + 4, "ARMISTICE ZONE" if arm else "NO ARMISTICE", 17, LEVEL_COL["ok"] if arm else LEVEL_COL["warn"])
        else:
            loco = data.get("loco")
            role = {"PILOT": "PILOT", "GUNNER": "GUNNER", "CREW": "CREW"}.get(data.get("role")) if loco == "SEATED" else \
                {"ON_FOOT": "ON FOOT", "EVA": "EVA"}.get(loco, "--")
            y = line(y, role, big - 6, INK)
            y = line(y, (data.get("seat") or "").upper() or "NO SEAT", 15, DIM)
            if not compact:
                y = line(y, (data.get("ship") or "").upper(), 15, DIM)
                line(y + 4, "OPS: " + str(data.get("opmode") or "---").replace("_", " "), 15, GOLD)
    elif p == "nav":
        if view == "LOC":
            pl = data.get("places") or []
            y = line(y, " / ".join(pl[:-1]).upper(), 13, DIM)
            y = line(y, (pl[-1] if pl else "--").upper(), big - 6, INK)
            if not compact:
                y = line(y + 4, (data.get("jur") or "UNGOVERNED").upper(), 15, DIM)
                arm = data.get("armistice")
                line(y, "ARMISTICE" if arm else "", 15, LEVEL_COL["ok"])
            else:
                line(y, (data.get("jur") or "UNGOVERNED").upper(), 13, DIM)
        else:
            q = data.get("qt")
            y = line(y, "TO " + (data.get("qt_dest") or "--").upper(), 13, DIM)
            if q in ("ALIGNING", "TRAVELING") and data.get("qt_eta") is not None:
                y = line(y, model._dur(data["qt_eta"]), big, GOLD)
            else:
                word = {"IDLE": "READY", "OFF": "OFF", "COOLDOWN": "COOLDOWN", "ALIGNING": "SPOOLING"}.get(q, "--")
                y = line(y, word, big - 6, LEVEL_COL["ok"] if q == "IDLE" else INK)
            if data.get("qt_dist") is not None:
                y = line(y, model._dist(data["qt_dist"]).upper() + " LEFT", 15, INK)
            if not compact:
                ly = y1 - 22
                d.line((L + 8, ly, R - 10, ly), fill=INK, width=2)
                d.polygon([(L, ly - 6), (L + 14, ly), (L, ly + 6)], fill=GOLD)
                d.ellipse((R - 14, ly - 6, R - 2, ly + 6), outline=INK, width=2)
    elif p == "mission" and view == "BP":
        _draw_bp_view(d, (L, y, R, y1), data.get("msn"), compact)
    elif p == "mission":
        m = data.get("msn")
        if not m:
            _center(d, (x0, top, x1, y1 - 10), "NO CONTRACT", font(20), INK)
        elif view == "MSN":
            y = line(y, (m["giver"] or "").upper(), 13, GOLD)
            f = font(17 if compact else 20)
            for t in _wrap(d, (m["title"] or "").upper(), f, cw, 2 if compact else 4):
                d.text((L, y), t, font=f, fill=INK)
                y += (17 if compact else 20) + 4
            left = "NO TIME LIMIT"
            if m.get("ends"):
                import time as _t
                left = model._dur(max(0, m["ends"] - _t.time())) + " LEFT"
            d.text((L, y1 - 28), "%d/%d" % (m["done"], m["total"]), font=font(20), fill=INK)
            sz = _fit_size(d, left, cw - 50, 13)
            d.text((R - d.textlength(left, font=font(sz)), y1 - 24), left, font=font(sz), fill=DIM)
        else:
            y = line(y, "OBJECTIVE", 13, GOLD)
            f = font(16 if compact else 19)
            for t in _wrap(d, (m["obj"] or "--").upper(), f, cw, 3 if compact else 6):
                d.text((L, y), t, font=f, fill=INK)
                y += (16 if compact else 19) + 4
    elif p == "flight":
        ins = data.get("ins")
        if not ins:
            _center(d, (x0, top, x1, y1 - 10), "NOT FLYING", font(20), DIM)
        else:
            from . import values
            spd = values.text("speed", ins["speed"])
            alt = "--" if ins["alt"] is None else values.text("alt", ins["alt"])
            g = "--" if ins["g"] is None else "%.1f G" % ins["g"]
            if view == "ALL":
                rows = [("SPD", spd), ("ALT", alt), ("HDG", "%03d°" % round(ins["hdg"] or 0)), ("VSI", "%.0f m/s" % (ins["vsi"] or 0)),
                        ("ATM", "%.2f" % (ins["atm"] or 0)), ("G", g)]
                for lab, val in rows[:4 if compact else 6]:
                    d.text((L, y), lab, font=font(14), fill=DIM)
                    vv = _fit_text(d, val, cw - 44, 17)
                    d.text((R - d.textlength(vv, font=font(17)), y - 2), vv, font=font(17), fill=INK)
                    y += 22 if compact else 26
            elif view == "HDG":
                line(y + 10, "%03d°" % round(ins["hdg"] or 0), big + 4, INK, True)
            elif view == "SPD":
                line(y + 10, spd, big - 4, INK, True)
            elif view == "ALT":
                y = line(y + 4, alt, big - 4, INK, True)
                line(y, "VSI %.0f m/s" % (ins["vsi"] or 0), 15, DIM, True)
            elif view == "ATM":
                y = line(y + 4, "%.2f" % (ins["atm"] or 0), big - 2, INK, True)
                line(y, "kg/m³", 15, DIM, True)
            else:
                y = line(y + 2, g, big, GOLD, True)
                if ins.get("gpeak") is not None:
                    line(y, "PEAK %.1f" % ins["gpeak"], 14, DIM, True)
                # scale -3 .. +12, blue / yellow / red
                by = y1 - (26 if compact else 36)
                lo, hi = -3.0, 12.0
                for k in range(30):
                    gv = lo + (hi - lo) * k / 30
                    col = (90, 170, 220, 255) if gv < 6 else (230, 200, 70, 255) if gv < 9 else (230, 80, 70, 255)
                    xa = L + cw * k / 30
                    d.rectangle((xa, by, xa + cw / 30 - 1, by + 6), fill=col)
                if ins["g"] is not None:
                    xm = L + cw * (max(lo, min(hi, ins["g"])) - lo) / (hi - lo)
                    d.polygon([(xm - 6, by + 18), (xm + 6, by + 18), (xm, by + 6)], fill=INK)
                if not compact:
                    d.text((L, by + 10), "-3", font=font(12), fill=DIM)
                    d.text((R - 22, by + 10), "+12", font=font(12), fill=DIM)
    elif p == "game":
        gm = data.get("game")
        if not gm:
            _center(d, (x0, top, x1, y1 - 10), "NO DATA", font(20), DIM)
        elif view == "STATE":
            st = "PAUSED" if gm.get("menu") and gm.get("state") == "IN_GAME" else \
                {"IN_GAME": "IN GAME", "LOADING": "LOADING", "FRONT_END": "MENUS"}.get(gm.get("state"), "--")
            y = line(y, st, big - 6, INK)
            y = line(y, (gm.get("mode") or "").upper(), 14, DIM)
            if gm.get("shard") and not compact:
                line(y, gm["shard"].upper(), 13, DIM)
        else:
            def num(v, fmt):
                return "--" if v is None else fmt % v
            if view == "PERF":
                rows = [("FPS", num(gm.get("fps"), "%.0f")), ("FRAME", num(gm.get("ft"), "%.1f ms"))]
            elif view == "LOAD":
                vr_ = gm.get("vram")
                rows = [("MAIN", num(gm.get("main"), "%.1f ms")), ("RENDER", num(gm.get("render"), "%.1f ms")),
                        ("GPU", num(gm.get("gpu"), "%.1f ms")), ("VRAM", "%d/%d MB" % vr_ if vr_ else "--")]
            else:
                rows = [("PING", num(gm.get("ping"), "%.0f ms")), ("SRV FPS", num(gm.get("sfps"), "%.0f")),
                        ("LOSS", num(gm.get("loss"), "%.1f%%"))]
            if all(r[1] == "--" for r in rows):
                line(y, "DEBUG STATS OFF", 14, DIM)
                if not compact:
                    for t in _wrap(d, "In the game: server.game.telemetry.debug.displayinfo=1", font(13), cw, 3):
                        y += 20
                        d.text((L, y + 6), t, font=font(13), fill=DIM)
            else:
                for lab, val in rows[:3 if compact else 4]:
                    d.text((L, y), lab, font=font(14), fill=DIM)
                    vv = _fit_text(d, val, cw - 60, 18)
                    d.text((R - d.textlength(vv, font=font(18)), y - 2), vv, font=font(18), fill=INK)
                    y += 22 if compact else 28
    elif p == "ship":
        from . import values
        rows = {"ALL": ("shields", "hull", "h2_fuel", "qt_fuel"), "DEF": ("shields", "hull"), "FUEL": ("h2_fuel", "qt_fuel")}[view]
        y = line(y, (data.get("ship") or "NO SHIP").upper(), 15, INK)
        for fid in rows[:3 if compact else 4]:
            v = _SHIP_FRAME[0] and values.raw(_SHIP_FRAME[0], fid)
            frac = values.fraction(fid, v)
            d.text((L, y), values.FIELDS[fid]["label"], font=font(13), fill=DIM)
            vv = values.text(fid, v)
            d.text((R - d.textlength(vv, font=font(15)), y - 1), vv, font=font(15), fill=INK)
            y += 18
            d.rounded_rectangle((L, y, R, y + 6), radius=3, fill=EMPTY)
            if frac:
                d.rounded_rectangle((L, y, L + cw * frac, y + 6), radius=3, fill=_lvl_col(values.level(fid, v)))
            y += 12


_SHIP_FRAME = [None]       # the frame the ship panel reads (set by render)


def bp_contract(m):
    """The contract the BLUEPRINTS views are for: the tracked one (its id from the game, else from Game.log)."""
    if not m:
        return None
    return m.get("id") or (BP.log_contract if BP is not None else None)


def _bp_bar(d, x0, x1, y, frac, h=10):
    d.rounded_rectangle((x0, y, x1, y + h), radius=4, fill=ACCENT_DARK)
    if frac > 0:
        d.rounded_rectangle((x0, y, x0 + (x1 - x0) * max(0.0, min(1.0, frac)), y + h), radius=4, fill=GOLD)


def _draw_bp_view(d, box, m, compact):
    """MISSION panel, BP view: what this mission can give, how many you have, NEW, and a tap opens the list."""
    L, y, R, y1 = box
    if BP is None:
        _center(d, (L, y, R, y1 - 10), "NO DATA", font(20), DIM)
        return
    sm = BP.summary(bp_contract(m))
    if sm["state"] in ("starting", "scanning"):
        done, total = sm["progress"]
        frac = done / total if total else 0.0
        d.text((L, y + 2), "PLEASE STAND BY", font=font(15), fill=GOLD)
        d.text((L, y + 24), "UPDATING", font=font(19), fill=INK)
        d.text((L, y + 48), "BLUEPRINTS %d%%" % round(100 * frac), font=font(16), fill=INK)
        _bp_bar(d, L, R, y1 - 24, frac)
        return
    if sm["state"] == "no game":
        d.text((L, y + 2), "BLUEPRINTS", font=font(15), fill=GOLD)
        d.text((L, y + 26), "NO GAME LOG", font=font(19), fill=DIM)
        return
    ms = sm["mission"]
    if m and ms:
        n, have = ms
        d.text((L, y + 2), "THIS MISSION CAN GIVE", font=font(12), fill=GOLD)
        t = "%d BLUEPRINT%s" % (n, "" if n == 1 else "S")
        d.text((L, y + 20), t, font=font(_fit_size(d, t, R - L, 20, 14)), fill=INK)
        a = "%d NOT YET" % (n - have)
        d.text((L, y + 45), a, font=font(14), fill=GOLD)
        d.text((L + d.textlength(a, font=font(14)) + 8, y + 45), "%d OWNED" % have, font=font(14), fill=LEVEL_COL["ok"])
    else:
        d.text((L, y + 2), "BLUEPRINTS", font=font(12), fill=GOLD)
        d.text((L, y + 20), "NO CONTRACT" if not m else "NONE FROM THIS", font=font(18), fill=INK)
        d.text((L, y + 45), "%d OWNED" % sm["known"], font=font(14), fill=LEVEL_COL["ok"])
    by = y1 - 30
    if sm["new"]:
        t = "%d NEW" % sm["new"]
        w = d.textlength(t, font=font(14)) + 18
        d.rounded_rectangle((L, by, L + w, by + 20), radius=6, fill=GOLD)
        _center(d, (L, by, L + w, by + 20), t, font(14), PRESS_INK)
        d.text((L + w + 10, by + 2), "TAP: LIST", font=font(13), fill=DIM)
    else:
        d.text((L, by + 2), "TAP: LIST", font=font(13), fill=DIM)


def bp_sections(m, per=BP_ROWS):
    """The BLUEPRINTS list in its parts: [(key, rows, note)]. A row is ("bp", name, how) | ("recent", name, time, new)
    | ("start", name); note is what a part with no rows says instead (two lines)."""
    if BP is None:
        return []
    out = []
    ms = BP.mission(bp_contract(m)) if m else None
    if ms:
        out.append(("mission", [("bp", n, o) for n, o in ms], None))
    elif not m:
        out.append(("mission", [], ("NO CONTRACT TRACKED", "TRACK ONE IN THE GAME AND THE BLUEPRINTS IT CAN GIVE SHOW HERE")))
    elif BP.contracts is None and BP.state in ("starting", "scanning"):
        out.append(("mission", [], ("LOADING THE MISSION TABLE ...", "")))
    elif BP.contracts is None:
        out.append(("mission", [], ("NO MISSION TABLE YET", "IT COMES FROM SHOGY-HR.COM ONCE")))
    else:
        out.append(("mission", [], ("THIS MISSION GIVES NO BLUEPRINTS WE KNOW OF", "")))
    rec = BP.recent(per)                    # one page of the newest
    out.append(("recent", [("recent", n, t, new) for n, t, new in rec],
                None if rec else ("NO BLUEPRINTS RECEIVED YET", "THEY SHOW HERE WHEN THE GAME GIVES YOU ONE")))
    st = BP.starters()
    if st:                                  # as in the Fabrication Kiosk: yours without a word in the log
        out.append(("start", [("start", n) for n in st], None))
    return out


def bp_plan(m, scanning=False):
    """The pages of the list: [(part number, key, rows, note)]. Every part starts on a page of its own, so the
    page's header can name it and GO TO can take you there (Šogi, 1.0.4-test.6: seven pages, no names)."""
    per = BP_ROWS - (3 if scanning else 0)
    pages = []
    for n, (key, rows, note) in enumerate(bp_sections(m, per)):
        if not rows:
            pages.append((n, key, [], note))
        for k in range(0, len(rows), per):
            pages.append((n, key, rows[k:k + per], None))
    return pages or [(0, None, [], None)]


def bp_pages(m, scanning=False):
    return len(bp_plan(m, scanning))


def bp_jump(plan, pg):
    """GO TO: (the first page of the part after page pg's, that part's key); after the last part, the first.
    None when the list has only one part."""
    if len({p[0] for p in plan}) < 2:
        return None
    pg = max(0, min(pg, len(plan) - 1))
    nxt = next((i for i, p in enumerate(plan) if p[0] > plan[pg][0]), 0)
    return nxt, plan[nxt][1]


def bp_action(i):
    """What a key of the bottom row does on the BLUEPRINTS page: a page back, GO TO the next part, EMPTY LIST (held)
    or, for a while after it, UNDO, a page on."""
    if i == 14 and BP is not None and BP.undo_left() > 0:
        return ("undo",)
    return {12: ("page", -1), 13: ("jump",), 14: ("reset",), 15: ("page", 1)}.get(i)


def _when(t):
    """2026-12-25T05:45:50.918Z -> 05:45 today, else 24 DEC (shown in your PC's time zone)."""
    try:
        tt = time.strptime(t[:19], "%Y-%m-%dT%H:%M:%S")
        import calendar
        lt = time.localtime(calendar.timegm(tt))
        now = time.localtime()
        if lt.tm_year == now.tm_year and lt.tm_yday == now.tm_yday:
            return time.strftime("%H:%M", lt)
        if lt.tm_year == now.tm_year and now.tm_yday - lt.tm_yday == 1:
            return "YESTERDAY"
        return time.strftime("%d %b", lt).upper()
    except (ValueError, TypeError, OverflowError):
        return ""


def _bp_tag(how, today=False):
    """What an owned blueprint's row says (after a tick): OWNED, and (YOU) on the day you marked it yourself. After
    that day it looks like the rest, as do the ones every player has (Šogi, 1.0.4-test.6: one look for all)."""
    t = ("OWNED (YOU)" if how == "you" and today else "OWNED") if how else None
    return (t, LEVEL_COL["ok"]) if t else None


TICK_W = 22        # the tick before OWNED, and the room after it


def _tick(d, x, y, col, s=14):
    """A tick drawn with lines: Bahnschrift, the font HandDeck uses on Windows, has no tick mark (U+2713
    showed as a box, 1.0 to 1.0.4-test.6)."""
    d.line(((x, y + s * 0.55), (x + s * 0.38, y + s * 0.92), (x + s, y + s * 0.08)), fill=col, width=3, joint="curve")


def _mission_line(d, m, maxw):
    """The tracked contract for the header: 'TITLE · GIVER' when it fits at 13 or more, else the title alone (the
    giver is on the MISSION panel), shortened at 11 only when even that is too wide."""
    title, giver = (m.get("title") or "").upper(), (m.get("giver") or "").upper()
    for t in [x for x in ("%s  \u00b7  %s" % (title, giver) if title and giver else "", title or giver) if x]:
        size = _fit_size(d, t, maxw, 14, 13)
        if d.textlength(t, font=font(size)) <= maxw:
            return t, size
    t = title or giver
    return _fit_text(d, t, maxw, 13, 11), _fit_size(d, t, maxw, 13, 11)


def _render_bplist(d, img, ui, frame):
    m = model.strip_data(frame).get("msn") if frame is not None else None
    c = LAYOUT.grid4
    x0, y0, x1 = c[0][0], c[0][1], c[3][2]
    yb = c[11][3]
    d.rounded_rectangle((x0, y0, x1, yb), radius=16, fill=_c(*[int(v * 0.7) for v in BG[:3]]), outline=EDGE, width=2)
    scanning = BP is not None and BP.state in ("starting", "scanning")
    plan = bp_plan(m, scanning)
    pg = max(0, min(ui.get("bp_page", 0), len(plan) - 1))
    _part, key, ents, note = plan[pg]
    # the header: BLUEPRINTS and which page of how many; under it the name of the part this page shows
    d.text((x0 + 18, y0 + 10), "BLUEPRINTS", font=font(26), fill=GOLD)
    tx = x0 + 18 + d.textlength("BLUEPRINTS", font=font(26)) + 16
    num = "PAGE %d / %d" % (pg + 1, len(plan))
    d.text((tx, y0 + 18), num, font=font(17), fill=INK)
    if key == "mission" and m:
        left = tx + d.textlength(num, font=font(17)) + 24
        sub, size = _mission_line(d, m, x1 - 18 - left)
        d.text((x1 - 18 - d.textlength(sub, font=font(size)), y0 + 20 + (14 - size) // 2), sub, font=font(size), fill=DIM)
    if key:
        d.text((x0 + 18, y0 + 50), BP_PARTS[key][0], font=font(17), fill=INK)
    if key == "mission" and ents:
        hint = "HOLD A ROW TO CHANGE IT"
        d.text((x1 - 18 - d.textlength(hint, font=font(13)), y0 + 53), hint, font=font(13), fill=DIM)
    y = y0 + 80
    if scanning:
        done, total = BP.progress
        frac = done / total if total else 0.0
        d.rounded_rectangle((x0 + 12, y, x1 - 12, y + 92), radius=12, fill=(6, 16, 16, 255), outline=GOLD, width=2)
        _center(d, (x0 + 12, y + 6, x1 - 12, y + 34), "UPDATING BLUEPRINT RECORDS  -  PLEASE STAND BY", font(19), GOLD)
        _center(d, (x0 + 12, y + 38, x1 - 12, y + 62), "READING YOUR GAME LOGS: %d OF %d (FIRST TIME ONLY)" % (done, total), font(15), INK)
        _bp_bar(d, x0 + 44, x1 - 44, y + 70, frac, 12)
        y += 106
    if note:                                 # a part with nothing to list says why
        _center(d, (x0 + 12, y + 30, x1 - 12, y + 60), note[0], font(20), INK)
        if note[1]:
            _center(d, (x0 + 12, y + 64, x1 - 12, y + 90), note[1], font(16), DIM)
    rows, hold = [], ui.get("hold")
    for e in ents:
        row = (x0 + 12, y, x1 - 12, y + 34)
        new = e[0] == "recent" and e[3]
        me = ("bprow", e[1]) if e[0] == "bp" else None
        hov = me is not None and ui.get("hover") == me
        d.rounded_rectangle(row, radius=8, fill=MID, outline=GOLD if (new or hov) else EDGE, width=2 if (new or hov) else 1)
        tx = x0 + 26
        if new:
            d.rounded_rectangle((tx, y + 7, tx + 50, y + 27), radius=5, fill=GOLD)
            _center(d, (tx, y + 7, tx + 50, y + 27), "NEW", font(14), PRESS_INK)
            tx += 60
        tick = False
        if e[0] == "bp":
            today = BP.marked_today(e[1])
            tag = _bp_tag(e[2], today)
            tick = tag is not None
            tag, col = tag or (("CHECKING..." if scanning else "NOT YET (YOU)" if today and BP.is_denied(e[1]) else "NOT YET"),
                               DIM if scanning else GOLD)
            rows.append((row, e[1], e[2]))
        elif e[0] == "start":
            (tag, col), tick = _bp_tag("default"), True
        else:
            tag, col = _when(e[2]), DIM
        tw = d.textlength(tag, font=font(16)) + (TICK_W if tick else 0)
        nm = _fit_text(d, e[1].upper(), x1 - 40 - tw - tx, 19, 13)
        d.text((tx, y + 6), nm, font=font(_fit_size(d, nm, x1 - 40 - tw - tx, 19, 13)), fill=INK)
        if tick:
            _tick(d, x1 - 26 - tw, y + 10, col)
        d.text((x1 - 26 - tw + (TICK_W if tick else 0), y + 9), tag, font=font(16), fill=col)
        if me is not None and hold and hold[0] == me:        # held: the mark comes when the bar is full
            frac = max(0.0, min(1.0, hold[1]))
            d.rounded_rectangle((row[0] + 4, row[3] - 6, row[0] + 4 + (row[2] - row[0] - 8) * frac, row[3] - 2), radius=2, fill=GOLD)
        y += 40
    LAYOUT.bp_rows = rows
    # the bottom row: < BACK a page back, GO TO the next part, EMPTY LIST (held 3 s; then UNDO for a while), NEXT >
    jump = bp_jump(plan, pg)
    undo = BP.undo_left() if BP is not None else 0
    off = {12: pg == 0, 13: jump is None, 14: BP is None, 15: pg >= len(plan) - 1}   # nothing to do: dimmed
    hold = ui.get("hold")
    for i in (12, 13, 14, 15):
        b = c[i]
        bx0, by0, bx1, by1 = b
        hov = ui.get("hover") == ("btn", i) and not off[i]
        prs = ui.get("pressed") == ("btn", i) and not off[i]
        red = i == 14 and not undo
        edge = EMPTY if off[i] else (OK if i == 14 and undo else HOLD_RED if red else EDGE)
        d.rounded_rectangle(b, radius=14, fill=None if off[i] else (PRESS if prs else TAB),
                            outline=GOLD if hov else edge, width=4 if hov else 2)
        ink = DIM if off[i] else (PRESS_INK if prs else INK)
        if i in (12, 15):
            _center(d, b, "< BACK" if i == 12 else "NEXT >", font(24), ink)
        elif i == 13:
            _center(d, (bx0, by0 + 30, bx1, by0 + 56), "GO TO", font(15), PRESS_INK if prs else DIM)
            _center(d, (bx0, by0 + 58, bx1, by0 + 90), BP_PARTS[jump[1]][1] if jump else "---", font(24), ink)
        elif undo:
            _center(d, (bx0, by0 + 34, bx1, by0 + 66), "UNDO", font(26), ink)
            _center(d, (bx0, by0 + 70, bx1, by0 + 94), "%d S LEFT" % math.ceil(undo), font(15), PRESS_INK if prs else DIM)
        else:
            _center(d, (bx0, by0 + 22, bx1, by0 + 50), "EMPTY LIST", font(21), ink)
            _center(d, (bx0, by0 + 52, bx1, by0 + 74), "AFTER A WIPE", font(15), PRESS_INK if prs else DIM)
            lamp = DIM if off[i] else COL["trigger"][1]       # as on the other keys you hold: a ring and HOLD
            d.ellipse((bx0 + 14, by1 - 33, bx0 + 26, by1 - 21), outline=lamp, width=2)
            d.text((bx0 + 33, by1 - 37), "HOLD", font=font(18), fill=PRESS_INK if prs else lamp)
            if hold and hold[0] == ("btn", i):
                frac = max(0.0, min(1.0, hold[1]))
                d.rounded_rectangle((bx0 + 4, by1 - 14, bx0 + 4 + (bx1 - bx0 - 8) * frac, by1 - 6), radius=4, fill=HOLD_RED)


def _mem_col(name):
    """A card picture's colour: a darker one on a light theme, so it still stands out."""
    from . import memory
    c = memory.PIC_COL.get(name, (200, 200, 200))
    if sum(BG[:3]) > 400:
        c = tuple(int(v * 0.62) for v in c)
    return _c(*c)


def _render_memory(d, img, ui):
    """MEMORY: twelve cards on the keys 0 to 11 (their backs, or the picture: gold edge while open, red for a
    moment when the two differ, green with a tick once the pair is found); NEW GAME, MOVES, TIME and BEST below.
    All pairs found: a band says in how many moves and how long."""
    from . import memory
    c = LAYOUT.grid4
    m = MEM
    if m is None:
        _center(d, (c[0][0], c[0][1], c[15][2], c[15][3]), "MEMORY ISN'T READY", font(24), DIM)
        return
    now = m.clock()
    hov, prs, hold = ui.get("hover"), ui.get("pressed"), ui.get("hold")
    for i in range(memory.CARDS):
        box = c[i]
        x0, y0, x1, y1 = box
        side = min(x1 - x0, y1 - y0)
        f = m.face(i, now)
        if f == "down":
            h = hov == ("btn", i) and not m.done
            p = prs == ("btn", i) and not m.done
            d.rounded_rectangle(box, radius=14, fill=PRESS if p else TAB, outline=GOLD if h else EDGE, width=4 if h else 2)
            ink = PRESS_INK if p else HANDLE
            d.rounded_rectangle((x0 + 8, y0 + 8, x1 - 8, y1 - 8), radius=10, outline=ink, width=1)
            s = max(12, int(side * 0.32))
            img.alpha_composite(icons.get("mem_back", s, ink), (int((x0 + x1 - s) / 2), int((y0 + y1 - s) / 2)))
            continue
        edge = OK if f == "found" else HOLD_RED if f == "wrong" else GOLD
        d.rounded_rectangle(box, radius=14, fill=MID, outline=edge, width=3)
        own = m.picture(m.cards[i], x1 - x0 - 12, y1 - y0 - 12)       # a picture of your own (memory folder)
        if own is not None:
            img.alpha_composite(own, (int((x0 + x1 - own.width) / 2), int((y0 + y1 - own.height) / 2)))
            d.rounded_rectangle(box, radius=14, outline=edge, width=3)
        else:
            s = max(16, int(side * 0.7))
            img.alpha_composite(icons.get("mem_" + m.cards[i], s, _mem_col(m.cards[i])),
                                (int((x0 + x1 - s) / 2), int((y0 + y1 - s) / 2)))
        if f == "found":
            if own is not None:                  # on a photo: the tick on a dark disc
                d.ellipse((x1 - 38, y0 + 4, x1 - 6, y0 + 36), fill=(6, 16, 16, 230))
            _tick(d, x1 - 32, y0 + 10, OK, 18)
    # the bottom row: NEW GAME (held while a game is under way), MOVES, TIME, BEST (information only)
    k = max(0.5, min(1.0, (c[12][3] - c[12][1]) / 130.0))     # small keys (Stream Deck Mini): smaller writing
    fs = lambda n: max(11, int(n * k))                          # noqa: E731
    playing = m.playing()
    for i in (memory.NEW_GAME, memory.MOVES, memory.TIME, memory.BEST):
        box = c[i]
        x0, y0, x1, y1 = box
        kh = y1 - y0
        if i == memory.NEW_GAME:
            h, p = hov == ("btn", i), prs == ("btn", i)
            d.rounded_rectangle(box, radius=14, fill=PRESS if p else (ACCENT_DARK if m.done else TAB),
                                outline=GOLD if (h or m.done) else (HOLD_RED if playing else EDGE), width=4 if h else 2)
            ink = PRESS_INK if p else (GOLD if m.done else INK)
            if not playing:
                _center(d, box, "NEW GAME", font(fs(24)), ink)
                continue
            _center(d, (x0, y0, x1, y0 + kh * 0.6), "NEW GAME", font(fs(22)), ink)
            lamp = COL["trigger"][1]                  # as on the other keys you hold: a ring and HOLD
            ry = y1 - max(18, int(33 * k))
            d.ellipse((x0 + 14, ry, x0 + 26, ry + 12), outline=lamp, width=2)
            d.text((x0 + 33, ry - 4), "HOLD", font=font(fs(18)), fill=PRESS_INK if p else lamp)
            if hold and hold[0] == ("btn", i):
                frac = max(0.0, min(1.0, hold[1]))
                d.rounded_rectangle((x0 + 4, y1 - 12, x0 + 4 + (x1 - x0 - 8) * frac, y1 - 5), radius=4, fill=HOLD_RED)
            continue
        d.rounded_rectangle(box, radius=14, outline=EDGE, width=1)
        if i == memory.MOVES:
            title, value, sub = "MOVES", str(m.moves), "%d OF %d PAIRS" % (len(m.found) // 2, memory.PAIRS)
        elif i == memory.TIME:
            title, value = "TIME", memory.clock_text(m.elapsed(now))
            sub = "FINISHED" if m.done else ("TAP TWO CARDS" if not m.started else "")
        else:
            b = m.best
            title, value = "BEST", str(b["moves"]) if b else "---"
            sub = ("MOVES IN %s" % memory.clock_text(b["secs"])) if b else "NO GAME YET"
        _center(d, (x0, y0 + 4, x1, y0 + kh * 0.28), title, font(fs(15)), DIM)
        vc = GOLD if (i == memory.BEST and m.new_best and m.done) else INK
        _center(d, (x0, y0 + kh * 0.24, x1, y0 + kh * 0.76), value, font(_fit_size(d, value, x1 - x0 - 16, fs(38), 14)), vc)
        if sub:
            _center(d, (x0, y0 + kh * 0.72, x1, y1 - 4), sub, font(_fit_size(d, sub, x1 - x0 - 12, fs(14), 10)), DIM)
    if m.done:                                   # all pairs: how many moves, how long, and the best game
        x0, y0, x1, y1 = c[4][0] - 6, c[4][1] + 6, c[7][2] + 6, c[7][3] - 6
        band = Image.new("RGBA", img.size, (0, 0, 0, 0))
        ImageDraw.Draw(band).rounded_rectangle((x0, y0 - 36, x1, y1 + 36), radius=20, fill=(6, 16, 16, 235),
                                               outline=GOLD, width=3)
        img.alpha_composite(band)
        hh = y1 - y0 + 72
        top = y0 - 36
        _center(d, (x0, top + hh * 0.06, x1, top + hh * 0.34), "ALL PAIRS FOUND", font(fs(34)), GOLD)
        line = "%d MOVES  \u00b7  %s" % (m.moves, memory.clock_text(m.elapsed(now)))
        _center(d, (x0, top + hh * 0.36, x1, top + hh * 0.6), line, font(fs(26)), (235, 245, 240, 255))
        b = m.best
        note = "A NEW BEST!" if m.new_best else ("BEST: %d MOVES  \u00b7  %s" % (b["moves"], memory.clock_text(b["secs"])) if b else "")
        _center(d, (x0, top + hh * 0.62, x1, top + hh * 0.8), note, font(fs(20)), (121, 224, 180, 255) if m.new_best else (170, 190, 186, 255))
        _center(d, (x0, top + hh * 0.8, x1, top + hh * 0.96), "NEW GAME TO PLAY AGAIN", font(fs(15)), (170, 190, 186, 255))


def calib_points():
    """The three dots you touch to calibrate the finger: middle, upper left, lower right (texture pixels)."""
    c = LAYOUT.grid4
    x0, y0, x1, y1 = c[0][0], c[0][1], c[15][2], c[15][3]
    return [((x0 + x1) / 2, y0 + (y1 - y0) * 0.55), (x0 + (x1 - x0) * 0.16, y0 + (y1 - y0) * 0.14),
            (x0 + (x1 - x0) * 0.84, y0 + (y1 - y0) * 0.86)]


def press_boxes():
    """PRESS TEST: the gold key and the SKIP key (texture pixels)."""
    x0, y0, x1, y1 = _grid_box()
    cx, cy = (x0 + x1) / 2, y0 + (y1 - y0) * 0.45
    key = (cx - 110, cy - 70, cx + 110, cy + 70)
    skip = (x1 - 190, y1 - 90, x1 - 20, y1 - 20)
    return key, skip


CALIB_TIMEOUT_S = 60          # the three dots: stopped after this long (CANCEL any time)


def calib_cancel_box():
    """CALIBRATE FINGER: the CANCEL key, bottom left (the dots are in the middle, upper left and lower right)."""
    x0, y0, x1, y1 = _grid_box()
    return (x0 + 16, y1 - 78, x0 + 236, y1 - 14)


def calib_hit(c, u, v):
    """A click at texture pixel (u, v) while calibrating: "cancel" (the three dots), "skip" (the press test) or None
    (anything else: no key under the calibration screen reacts)."""
    if c.get("stage") == "press":
        b, what = press_boxes()[1], "skip"
    else:
        b, what = calib_cancel_box(), "cancel"
    return what if b[0] - 20 <= u <= b[2] + 20 and b[1] - 20 <= v <= b[3] + 20 else None


def calib_left(c, now=None):
    """Whole seconds left before the calibration stops by itself."""
    return max(0, int(CALIB_TIMEOUT_S - ((now or time.time()) - c.get("t0", 0)) + 0.999))


def _render_press(d, c):
    x0, y0, x1, y1 = _grid_box()
    key, skip = press_boxes()
    n = len(c.get("dips", []))
    _center(d, (x0, y0 + 24, x1, y0 + 60), "PRESS TEST  %d / 3" % min(n + 1, 3), font(28), GOLD)
    _center(d, (x0, y0 + 64, x1, y0 + 90), "Press the gold key 3 times, the way you always press keys", font(19), INK)
    _center(d, (x0, y0 + 92, x1, y0 + 116), c.get("msg") or "HandDeck sets how deep a press has to go for you", font(17, False), DIM)
    d.rounded_rectangle(key, radius=18, fill=ACCENT_DARK, outline=GOLD, width=4)
    _center(d, key, "PRESS", font(40), GOLD)
    for k in range(3):
        cx = (x0 + x1) / 2 - 40 + k * 40
        cy = key[3] + 40
        d.ellipse((cx - 10, cy - 10, cx + 10, cy + 10), fill=OK if k < n else None, outline=OK if k < n else DIM, width=2)
    d.rounded_rectangle(skip, radius=14, fill=TAB, outline=EDGE, width=2)
    _center(d, skip, "SKIP", font(26), INK)


def _render_calib(d, c):
    x0, y0, x1, y1 = _grid_box()
    d.rounded_rectangle((x0, y0, x1, y1), radius=16, fill=_c(*[int(v * 0.7) for v in BG[:3]]), outline=GOLD, width=3)
    if c.get("stage") == "press":
        _render_press(d, c)
        return
    step = c.get("step", 0)
    pts = calib_points()
    for k, (u, v) in enumerate(pts):
        if k < step:
            d.ellipse((u - 12, v - 12, u + 12, v + 12), fill=OK)
        elif k > step:
            d.ellipse((u - 10, v - 10, u + 10, v + 10), outline=DIM, width=2)
    u, v = pts[min(step, 2)]
    pr = max(0.0, min(1.0, c.get("prog", 0.0)))
    d.ellipse((u - 34, v - 34, u + 34, v + 34), outline=GOLD, width=3)
    d.line((u - 46, v, u + 46, v), fill=GOLD, width=2)
    d.line((u, v - 46, u, v + 46), fill=GOLD, width=2)
    d.ellipse((u - 8, v - 8, u + 8, v + 8), fill=GOLD)
    if pr > 0:
        d.arc((u - 44, v - 44, u + 44, v + 44), -90, -90 + 360 * pr, fill=OK, width=7)
    side = "LEFT" if c.get("side") == "left" else "RIGHT"
    ty = y0 + (y1 - y0) * (0.25 if step >= 2 else 0.68)
    _center(d, (x0, ty, x1, ty + 36), "CALIBRATE FINGER  %d / 3" % (min(step, 2) + 1), font(28), GOLD)
    _center(d, (x0, ty + 40, x1, ty + 66), ("Put the front of your %s controller on the gold dot" if c.get("ctl")
                                            else "Put your %s index fingertip on the gold dot") % side, font(20), INK)
    _center(d, (x0, ty + 68, x1, ty + 94), c.get("msg") or "and hold it still until the ring is full", font(18, False), DIM)
    cb = calib_cancel_box()
    d.rounded_rectangle(cb, radius=14, fill=TAB, outline=EDGE, width=2)
    _center(d, (cb[0], cb[1] + 6, cb[2], cb[1] + 38), "CANCEL", font(24), INK)
    _center(d, (cb[0], cb[1] + 38, cb[2], cb[3] - 4), "stops by itself in %d s" % calib_left(c), font(15, False), DIM)


def set_action(i, set_page):
    """What a cell on the SET page does: ("dec"|"inc", key), ("page", +-1) or None."""
    row, col = divmod(i, model.COLS)
    if row < SET_ROWS:
        n = set_page * SET_ROWS + row
        if n >= len(settings.SET_LIST) or settings.SET_LIST[n] is None:
            return None
        key = settings.SET_LIST[n][0]
        if settings.SET_LIST[n][4] == "info":     # ARM PANEL: shows what PANEL ON means, nothing to press
            return None
        if key in settings.DIRECT:                 # PANEL ON: LEFT ARM | (where it is now) | RIGHT ARM
            ch = settings.DIRECT[key][col]
            return ("set", key, ch) if ch is not None else None
        if col in (1, 2):
            return None
        return ("dec" if col == 0 else "inc", key)
    if col == 0:
        return ("page", -1)
    if col == 3:
        return ("page", 1)
    return None


def info_value(key, vals):
    """What a shows-only row shows: ARM PANEL follows PANEL ON (in front: opens in front; on an arm: on hand)."""
    if key == "arm_style":
        return "front" if vals.get("anchor", "world") == "world" else "wrist"
    return vals.get(key)


def _render_direct(d, ui, row, key, label, val, left, mid, right):
    """PANEL ON: LEFT ARM and RIGHT ARM keys (the chosen one is lit); the middle only shows where the panel is now
    (IN FRONT, LEFT ARM or RIGHT ARM), it is not a key."""
    choice = settings.DIRECT[key]
    # the middle: where the panel is now, no key frame
    d.rounded_rectangle(mid, radius=14, fill=MID, outline=EDGE, width=2)
    _center(d, (mid[0], mid[1] + 8, mid[2], mid[1] + 50), label, font(22), DIM)
    _center(d, (mid[0], mid[1] + 48, mid[2], mid[3] - 10), settings.show(key, val), font(34), GOLD)
    for b, ch, idx in ((left, choice[0], (row * 4,)), (right, choice[3], (row * 4 + 3,))):
        on = val == ch
        hov = ui.get("hover") in [("btn", i) for i in idx]
        prs = ui.get("pressed") in [("btn", i) for i in idx]
        d.rounded_rectangle(b, radius=14, fill=PRESS if prs else (MID if on else TAB),
                            outline=GOLD if (hov or on) else EDGE, width=4 if (hov or on) else 2)
        txt = settings.show(key, ch)
        ink = PRESS_INK if prs else (GOLD if on else INK)
        w1, w2 = txt.split(" ", 1) if " " in txt else (txt, "")
        cy = (b[1] + b[3]) // 2
        _center(d, (b[0], cy - 34, b[2], cy + 2), w1, font(26), ink)
        _center(d, (b[0], cy, b[2], cy + 34), w2, font(26), ink)


def _render_set(d, img, ui):
    vals = ui.get("values", {})
    sp = ui.get("set_page", 0) % set_pages()
    cells = LAYOUT.cells
    for row in range(model.ROWS):
        left, mid0, mid1, right = cells[row * 4:row * 4 + 4]
        mid = (mid0[0], mid0[1], mid1[2], mid1[3])
        if row < SET_ROWS:
            n = sp * SET_ROWS + row
            if n >= len(settings.SET_LIST) or settings.SET_LIST[n] is None:
                for b in (left, mid, right):
                    d.rounded_rectangle(b, radius=14, outline=EMPTY, width=1)
                continue
            key, _sec, _ik, label, kind, _spec = settings.SET_LIST[n]
            if key in settings.DIRECT:
                _render_direct(d, ui, row, key, label, vals.get(key), left, mid, right)
                continue
            if kind == "info":                   # ARM PANEL: only shows (IN FRONT: opens in front, on an arm: on hand)
                for b in (left, right):
                    d.rounded_rectangle(b, radius=14, outline=EMPTY, width=1)
                d.rounded_rectangle(mid, radius=14, fill=MID, outline=EDGE, width=2)
                _center(d, (mid[0], mid[1] + 8, mid[2], mid[1] + 50), label, font(22), DIM)
                _center(d, (mid[0], mid[1] + 48, mid[2], mid[3] - 10), settings.show(key, info_value(key, vals)), font(34), GOLD)
                continue
            d.rounded_rectangle(mid, radius=14, fill=MID, outline=EDGE, width=2)
            _center(d, (mid[0], mid[1] + 8, mid[2], mid[1] + 50), label, font(22), DIM)
            val = vals.get(key)
            txt = settings.show(key, val) if (val is not None or kind == "action") else "--"
            _value(d, (mid[0], mid[1] + 48, mid[2], mid[3] - 10), txt, 34 if len(txt) <= 10 else 24, GOLD)
            signs = ("\u2013", "+") if kind == "num" else ("<", ">")
            held = key in settings.HOLD_KEYS
            for b, sign, i in ((left, signs[0], row * 4), (right, signs[1], row * 4 + 3)):
                hov = ui.get("hover") == ("btn", i)
                prs = ui.get("pressed") == ("btn", i)
                d.rounded_rectangle(b, radius=14, fill=PRESS if prs else TAB,
                                    outline=GOLD if hov else (HOLD_RED if held else EDGE), width=4 if hov else 2)
                _center(d, b, sign, font(54), PRESS_INK if prs else INK)
                if held:                   # protected from a brush: say it has to be held
                    _center(d, (b[0], b[1] + 6, b[2], b[1] + 26), "HOLD", font(14), HOLD_RED)
                hold = ui.get("hold")
                if held and hold and hold[0] == ("btn", i):     # hold-to-confirm progress
                    frac = max(0.0, min(1.0, hold[1]))
                    d.rounded_rectangle((b[0] + 4, b[3] - 14, b[0] + 4 + (b[2] - b[0] - 8) * frac, b[3] - 6), radius=4, fill=HOLD_RED)
        else:
            d.rounded_rectangle(mid, radius=14, outline=EDGE, width=1)
            _center(d, mid, "SETTINGS %d / %d" % (sp + 1, set_pages()), font(22), DIM)
            for b, text, i in ((left, "< BACK", row * 4), (right, "NEXT >", row * 4 + 3)):
                hov = ui.get("hover") == ("btn", i)
                prs = ui.get("pressed") == ("btn", i)
                d.rounded_rectangle(b, radius=14, fill=PRESS if prs else TAB,
                                    outline=GOLD if hov else EDGE, width=4 if hov else 2)
                _center(d, b, text, font(22), PRESS_INK if prs else INK)


# --- SteamVR dashboard page -------------------------------------------------------------------------
DW = 1024
DH = 230 + 60 * sum(1 for it in settings.ITEMS if it[0] != "reset_pos" and it[0] not in settings.DESK_ONLY)


class DashLayout:
    """The page in HandDeck's tab of the SteamVR dashboard (used with the laser pointer)."""

    def __init__(self):
        self.buttons = {"show": (40, 110, 340, 180), "recenter": (362, 110, 662, 180), "reset": (684, 110, 984, 180)}
        self.rows = []
        y = 220
        for it in settings.ITEMS:
            if it[0] == "reset_pos" or it[0] in settings.DESK_ONLY:
                continue          # RESET POSITION has its own button at the top; the desktop ones aren't for VR
            if it[4] == "info":    # shows only
                self.rows.append((it[0], y, (0, 0, -1, -1), (0, 0, -1, -1)))
            else:
                self.rows.append((it[0], y, (720, y + 4, 830, y + 52), (860, y + 4, 970, y + 52)))
            y += 60

    def hit(self, x, y):
        for name, b in self.buttons.items():
            if b and b[0] <= x <= b[2] and b[1] <= y <= b[3]:
                return (name, None)
        for key, _y, dec, inc in self.rows:
            for which, b in (("dec", dec), ("inc", inc)):
                if b[0] <= x <= b[2] and b[1] <= y <= b[3]:
                    return (which, key)
        return None


DASH = DashLayout()


def render_dash(values, shown, status, hover=None):
    img = Image.new("RGBA", (DW, DH), BG[:3] + (255,))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, DW - 1, DH - 1), outline=EDGE, width=3)
    lg, tx = logo(80), 40
    if lg is not None:
        img.alpha_composite(lg, (36, 24))
        tx = 130
    d.text((tx, 28), "HANDDECK", font=font(44), fill=GOLD)
    d.text((tx, 76), "Star Citizen finger panel · unofficial fan tool by ShoGy-HR", font=font(20, False), fill=DIM)
    st = {"streaming": "GAME LINKED", "connected": "GAME LINKED", "demo": "DEMO"}.get(status, "NO GAME" if status == "no game" else status.upper())
    d.text((DW - 40 - d.textlength(st, font=font(24)), 40), st, font=font(24),
           fill=OK if status in ("streaming", "connected", "demo") else WARN)
    for name, text in (("show", "HIDE PANEL" if shown else "SHOW PANEL"), ("recenter", "RECENTER PANEL"), ("reset", "RESET POSITION")):
        b = DASH.buttons[name]
        hov = hover == (name, None)
        d.rounded_rectangle(b, radius=12, fill=ACCENT_DARK if hov else TAB, outline=GOLD if hov else EDGE, width=3)
        _center(d, b, text, font(26), GOLD if hov else INK)
    note = ("The panel is out of the way while this dashboard is open: close the dashboard to see it."
            if shown else "The panel is hidden. SHOW PANEL brings it back when you close the dashboard.")
    _center(d, (40, 184, DW - 40, 206), note, font(18, False), DIM)
    for key, y, dec, inc in DASH.rows:
        it = settings.BY_KEY[key]
        d.line((40, y - 4, DW - 40, y - 4), fill=EMPTY, width=1)
        d.text((40, y + 14), it[3], font=font(26), fill=INK)
        v = values.get(key)
        if it[4] == "info":
            _center(d, (400, y, 710, y + 56), settings.show(key, info_value(key, values)), font(26), GOLD)
            continue
        if it[4] != "action":
            _value(d, (400, y, 710, y + 56), settings.show(key, v) if v is not None else "--", 26, GOLD)
        if it[4] == "action":            # one button: tap it (twice for restart / quit)
            b = (dec[0], dec[1], inc[2], inc[3])
            hov = hover in (("dec", key), ("inc", key))
            d.rounded_rectangle(b, radius=10, fill=ACCENT_DARK if hov else TAB, outline=GOLD if hov else EDGE, width=2)
            _center(d, b, "TAP TWICE" if key in ("restart", "quit") else "TAP", font(24), GOLD if hov else INK)
            continue
        signs = ("\u2013", "+") if it[4] == "num" else ("<", ">")
        for which, b, sign in (("dec", dec, signs[0]), ("inc", inc, signs[1])):
            hov = hover == (which, key)
            d.rounded_rectangle(b, radius=10, fill=ACCENT_DARK if hov else TAB, outline=GOLD if hov else EDGE, width=2)
            _center(d, b, sign, font(34), GOLD if hov else INK)
    return img


# --- INFO page ----------------------------------------------------------------------------------------
LEVEL_COL = {"ok": (121, 224, 180, 255), "warn": (240, 200, 80, 255), "bad": (240, 80, 70, 255), "lit": (226, 207, 120, 255)}


def _lvl_col(level):
    if level.endswith("blink"):
        level = level[:-5] if int(time.time() * 3) % 2 else "none"
    return LEVEL_COL.get(level, DIM)


def _tile(d, box, title, big, small, bar, level):
    x0, y0, x1, y1 = box
    col = _lvl_col(level)
    d.rounded_rectangle(box, radius=14, fill=COL[model.OFF][0], outline=col if level in ("bad", "badblink") else EDGE, width=3 if level.startswith("bad") else 2)
    _center(d, (x0, y0 + 6, x1, y0 + 34), title, font(18), DIM)
    _center(d, (x0, y0 + 32, x1, y0 + (y1 - y0) - (34 if small or bar is not None else 14)), big, font(30 if len(big) <= 6 else 22), col if level != "none" else INK)
    if small:
        _center(d, (x0, y1 - 32, x1, y1 - 10), small, font(16), DIM)
    if bar is not None:
        bx0, bx1, by = x0 + 14, x1 - 14, y1 - 18
        d.rounded_rectangle((bx0, by, bx1, by + 8), radius=4, fill=EMPTY)
        d.rounded_rectangle((bx0, by, bx0 + max(6, (bx1 - bx0) * bar), by + 8), radius=4, fill=col if level != "none" else DIM)


def _light(d, box, title, level, hov=False):
    x0, y0, x1, y1 = box
    col = _lvl_col(level)
    lit = level not in ("none",) and col != DIM
    d.rounded_rectangle(box, radius=14, fill=COL[model.OFF][0], outline=GOLD if hov else EDGE, width=3 if hov else 2)
    inner = (x0 + 12, y0 + 12, x1 - 12, y1 - 12)
    d.rounded_rectangle(inner, radius=12, outline=col if lit else EDGE, width=5 if lit else 2)
    _center(d, inner, title, font(_fit_size(d, title, inner[2] - inner[0] - 10, 32)), col if lit else DIM)


# --- waiting for the game / link made ------------------------------------------------------------
def _grid_box():
    c = LAYOUT.grid4
    return (c[0][0], c[0][1], c[15][2], c[15][3])


def _render_connecting(d, img, status):
    """An animated stand-by screen until Star Citizen's telemetry answers."""
    x0, y0, x1, y1 = _grid_box()
    d.rounded_rectangle((x0, y0, x1, y1), radius=16, fill=_c(*[int(c * 0.7) for c in BG[:3]]), outline=EDGE, width=2)
    cx, cy, r = (x0 + x1) / 2, y0 + 150, 78
    t = time.time()
    # rotating ring of segments, brightest at the head
    for k in range(24):
        a0 = k * 15
        head = (t * 240) % 360
        dist = (head - a0) % 360
        fade = max(0.0, 1 - dist / 300)
        col = _c(*[int(g * (0.25 + 0.75 * fade) + b * (1 - (0.25 + 0.75 * fade))) for g, b in zip(GOLD[:3], BG[:3])])
        d.arc((cx - r, cy - r, cx + r, cy + r), a0 + 2, a0 + 12, fill=col, width=10)
    # inner pulse
    pr = 30 + 10 * (0.5 + 0.5 * math.sin(t * 4))
    d.ellipse((cx - pr, cy - pr, cx + pr, cy + pr), outline=EDGE, width=3)
    ic = icons.get("v_invoke_ping", 44, GOLD)
    img.alpha_composite(ic, (int(cx - 22), int(cy - 22)))
    dots = "." * (int(t * 2) % 4)
    _center(d, (x0, cy + r + 18, x1, cy + r + 60), "ESTABLISHING CONNECTION" + dots.ljust(3), font(30), INK)
    _center(d, (x0, cy + r + 62, x1, cy + r + 92), "PLEASE STAND BY", font(22), GOLD)
    why = {"no game": "Waiting for Star Citizen to start",
           "starting": "Looking for Star Citizen",
           "connected": "Star Citizen found, linking",
           "no passphrase": "In the game: Options > Comms, FOIP, VR & Head Tracking",
           "wrong passphrase": "The game refused the passphrase: start the game once more"}.get(status, status)
    _center(d, (x0, cy + r + 100, x1, cy + r + 126), why, font(19, False), DIM)
    if status == "no passphrase":
        _center(d, (x0, cy + r + 126, x1, cy + r + 152), "Game Telemetry = Yes, Game Telemetry Actions = Yes", font(19, False), DIM)
    _center(d, (x0, y1 - 40, x1, y1 - 14), "HANDDECK  ·  ShoGy-HR", font(18), HANDLE)


def _render_linked(d, img):
    x0, y0, x1, y1 = _grid_box()
    d.rounded_rectangle((x0, y0, x1, y1), radius=16, fill=_c(*[int(c * 0.7) for c in BG[:3]]), outline=OK, width=3)
    cx, cy = (x0 + x1) / 2, y0 + 160
    d.ellipse((cx - 70, cy - 70, cx + 70, cy + 70), outline=OK, width=8)
    d.line([(cx - 34, cy + 2), (cx - 8, cy + 28), (cx + 38, cy - 26)], fill=OK, width=12, joint="curve")
    _center(d, (x0, cy + 96, x1, cy + 140), "CONNECTION ESTABLISHED", font(32), OK)
    _center(d, (x0, cy + 142, x1, cy + 172), "Star Citizen is linked. Have a good flight!", font(20, False), INK)


# --- REC (OBS recording) -------------------------------------------------------------------------
def rec_thumb(recording, blink_on=True):
    """The REC icon in the SteamVR dashboard bar: a red dot and REC; brighter and filled while recording."""
    n = 256
    img = Image.new("RGBA", (n, n), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((8, 8, n - 8, n - 8), radius=40, fill=(20, 22, 26, 255), outline=(200, 40, 40, 255) if recording else (90, 90, 96, 255), width=8)
    on = recording and blink_on
    d.ellipse((n / 2 - 52, 46, n / 2 + 52, 150), fill=(235, 40, 40, 255) if (on or not recording) else (120, 24, 24, 255))
    _center(d, (0, 160, n, 236), "REC", font(64), (240, 240, 240, 255))
    return img


def rec_page(recording, since, status, hover=False):
    w, h = 640, 400
    img = Image.new("RGBA", (w, h), (12, 14, 18, 255))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, w - 1, h - 1), outline=(60, 60, 68, 255), width=3)
    box = (60, 50, w - 60, 290)
    d.rounded_rectangle(box, radius=40, fill=(40, 12, 12, 255) if recording else (26, 28, 34, 255),
                        outline=(255, 90, 80, 255) if hover else (200, 40, 40, 255), width=6)
    if recording:
        d.rounded_rectangle((110, 120, 190, 200), radius=10, fill=(240, 240, 240, 255))
        secs = int(time.time() - since)
        _center(d, (200, 80, w - 60, 170), "STOP", font(72), (240, 240, 240, 255))
        _center(d, (200, 160, w - 60, 240), "%d:%02d" % (secs // 60, secs % 60), font(54), (255, 110, 100, 255))
    else:
        d.ellipse((100, 110, 200, 210), fill=(235, 40, 40, 255))
        _center(d, (210, 90, w - 60, 230), "REC", font(96), (240, 240, 240, 255))
    _center(d, (0, 300, w, 340), status, font(26), (200, 200, 205, 255) if status in ("READY", "RECORDING") else (240, 170, 90, 255))
    _center(d, (0, 345, w, 385), "Records with OBS on this PC  ·  HandDeck", font(20, False), (130, 130, 140, 255))
    return img
