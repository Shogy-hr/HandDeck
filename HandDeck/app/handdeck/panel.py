"""Draws the panel texture with Pillow and maps texture coordinates to buttons."""
import os
import time

from PIL import Image, ImageDraw, ImageFont

from . import icons, model, settings

W, H = 768, 720
PAD = 16
HEAD_H = 64
TAB_H = 60
GAP = 10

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
    def __init__(self):
        self.tabs = {}
        x = PAD
        names = model.PAGE_ORDER + ["SET", "RECENTER"]
        tw = (W - 2 * PAD - (len(names) - 1) * GAP) // len(names)
        # grab handle: the middle of the header (hold it, or pinch it, to move the panel)
        self.handle = (W // 2 - 130, PAD - 4, W // 2 + 130, PAD + HEAD_H - 6)
        for name in names:
            self.tabs[name] = (x, PAD + HEAD_H, x + tw, PAD + HEAD_H + TAB_H)
            x += tw + GAP
        top = PAD + HEAD_H + TAB_H + GAP + 4
        bw = (W - 2 * PAD - (model.COLS - 1) * GAP) // model.COLS
        bh = (H - top - PAD - (model.ROWS - 1) * GAP) // model.ROWS
        self.cells = []
        for r in range(model.ROWS):
            for c in range(model.COLS):
                x0 = PAD + c * (bw + GAP)
                y0 = top + r * (bh + GAP)
                self.cells.append((x0, y0, x0 + bw, y0 + bh))

    def hit(self, u, v):
        x0, y0, x1, y1 = self.handle
        if x0 <= u <= x1 and y0 <= v <= y1:
            return ("move", None)
        for name, (x0, y0, x1, y1) in self.tabs.items():
            if x0 <= u <= x1 and y0 <= v <= y1:
                return ("tab", name)
        for i, (x0, y0, x1, y1) in enumerate(self.cells):
            if x0 <= u <= x1 and y0 <= v <= y1:
                return ("btn", i)
        return None


    def box(self, target):
        kind, val = target
        if kind == "move":
            return self.handle
        if kind == "tab":
            return self.tabs.get(val)
        return self.cells[val] if 0 <= val < len(self.cells) else None

    def near(self, target, u, v, margin):
        """True when (u, v) is on target or within margin pixels of it."""
        b = self.box(target)
        return b is not None and b[0] - margin <= u <= b[2] + margin and b[1] - margin <= v <= b[3] + margin


LAYOUT = Layout()
SET_ROWS = 3      # settings per SET page; the 4th row pages through them


def set_pages():
    return (len(settings.ITEMS) + SET_ROWS - 1) // SET_ROWS


def _center(d, box, text, f, fill):
    x0, y0, x1, y1 = box
    l, t, r, b = d.textbbox((0, 0), text, font=f)
    d.text(((x0 + x1 - (r - l)) / 2 - l, (y0 + y1 - (b - t)) / 2 - t), text, font=f, fill=fill)


def render(ui, frame, allowed, status):
    """ui: dict(page, hover, pressed, hold, toast, toast_until). Returns an RGBA Image."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, W - 1, H - 1), radius=22, fill=BG, outline=EDGE, width=3)

    # header: name, ship, link status
    d.text((PAD + 4, PAD + 2), "HANDDECK", font=font(30), fill=GOLD)
    ship = ""
    if frame is not None and frame.HasField("vehicle"):
        ship = frame.vehicle.state.name or frame.vehicle.state.class_name
    d.text((PAD + 4, PAD + 36), (ship or "unofficial fan tool")[:40], font=font(18, False), fill=DIM)
    st_txt = {"streaming": "LINKED", "connected": "LINKED", "no game": "NO GAME", "no passphrase": "NO PASSPHRASE",
              "wrong passphrase": "WRONG PASSPHRASE", "starting": "STARTING", "demo": "DEMO"}.get(status, status.upper())
    st_col = (121, 224, 180, 255) if status in ("streaming", "connected", "demo") else (240, 150, 90, 255)
    f = font(20)
    tw = d.textlength(st_txt, font=f)
    bx = (W - PAD - tw - 34, PAD + 8, W - PAD, PAD + 42)
    d.rounded_rectangle(bx, radius=16, outline=st_col, width=2)
    d.ellipse((bx[0] + 10, bx[1] + 11, bx[0] + 22, bx[1] + 23), fill=st_col)
    d.text((bx[0] + 28, bx[1] + 6), st_txt, font=f, fill=st_col)
    # grab handle (middle of the header)
    hx0, hy0, hx1, hy1 = LAYOUT.handle
    moving = ui.get("moving")
    hov_h = ui.get("hover") == ("move", None)
    hc = GOLD if (moving or hov_h) else (70, 110, 105, 255)
    if moving:
        d.rounded_rectangle(LAYOUT.handle, radius=12, fill=(42, 45, 20, 255), outline=GOLD, width=2)
    for i in range(6):
        for j in range(2):
            cx, cy = (hx0 + hx1) / 2 - 50 + i * 20, hy0 + 14 + j * 12
            d.ellipse((cx - 3, cy - 3, cx + 3, cy + 3), fill=hc)
    if ui.get("toast") and time.time() < ui.get("toast_until", 0):
        _center(d, (hx0, hy0 + 30, hx1, hy1), ui["toast"][:30], font(17), INK)
    else:
        _center(d, (hx0, hy0 + 30, hx1, hy1), "LOCKED" if ui.get("locked") else ("MOVING" if moving else "MOVE"), font(15), hc)
    hold = ui.get("hold")
    if hold and hold[0] == ("move", None):
        frac = max(0.0, min(1.0, hold[1]))
        d.rounded_rectangle((hx0 + 10, hy1 - 6, hx0 + 10 + (hx1 - hx0 - 20) * frac, hy1 - 1), radius=2, fill=GOLD)

    # tabs
    for name, box in LAYOUT.tabs.items():
        on = name == ui["page"]
        hov = ui.get("hover") == ("tab", name)
        prs = ui.get("pressed") == ("tab", name)
        fill = (226, 207, 120, 255) if prs else (42, 45, 20, 255) if on else (19, 47, 46, 255)
        d.rounded_rectangle(box, radius=10, fill=fill, outline=GOLD if (on or hov) else EDGE, width=3 if hov else 2)
        _center(d, box, name, font(21), (20, 20, 10, 255) if prs else GOLD if on else INK)
        hold = ui.get("hold")
        if hold and hold[0] == ("tab", name):
            frac = max(0.0, min(1.0, hold[1]))
            d.rounded_rectangle((box[0] + 4, box[3] - 10, box[0] + 4 + (box[2] - box[0] - 8) * frac, box[3] - 4), radius=3, fill=HOLD_RED)

    if ui["page"] == "SET":
        _render_set(d, img, ui)
        return img

    # buttons
    page = model.PAGES[ui["page"]]
    for i, box in enumerate(LAYOUT.cells):
        btn = page[i] if i < len(page) else None
        if btn is None:
            d.rounded_rectangle(box, radius=14, outline=(20, 44, 42, 255), width=1)
            continue
        state, sub, _act, ok = model.button_view(btn, frame, allowed)
        base, lamp = COL.get(state, COL[model.UNKNOWN])
        if not ok and state == "trigger":
            base, lamp = COL[model.UNKNOWN]
        hov = ui.get("hover") == ("btn", i)
        prs = ui.get("pressed") == ("btn", i)
        fill = (235, 245, 240, 255) if prs else base
        outline = GOLD if hov else (HOLD_RED if btn.get("hold") else EDGE)
        d.rounded_rectangle(box, radius=14, fill=fill, outline=outline, width=4 if hov else 2)
        x0, y0, x1, y1 = box
        hold = ui.get("hold")
        if hold and hold[0] == ("btn", i):   # hold-to-confirm progress
            frac = max(0.0, min(1.0, hold[1]))
            d.rounded_rectangle((x0 + 4, y1 - 14, x0 + 4 + (x1 - x0 - 8) * frac, y1 - 6), radius=4, fill=HOLD_RED)
        ink = (20, 30, 28, 255) if prs else (INK if ok else DIM)
        ic = icons.get(icons.key_for(btn), 38, ink)
        if ic is not None:
            img.alpha_composite(ic, (int((x0 + x1) / 2 - 19), int(y0 + 10)))
        _center(d, (x0, y0 + 50, x1, y0 + 80), btn["label"], font(23), ink)
        if state != "trigger" or sub:
            lc = lamp if ok or state != "trigger" else DIM
            d.ellipse((x0 + 14, y1 - 33, x0 + 26, y1 - 21), fill=lc if state in (model.ON, model.DEPLOYING, model.RETRACTING) else None, outline=lc, width=2)
            d.text((x0 + 33, y1 - 37), sub, font=font(18), fill=(20, 30, 28, 255) if prs else lc)
    return img


def set_action(i, set_page):
    """What a cell on the SET page does: ("dec"|"inc", key), ("page", +-1) or None."""
    row, col = divmod(i, model.COLS)
    if row < SET_ROWS:
        n = set_page * SET_ROWS + row
        if n >= len(settings.ITEMS) or col in (1, 2):
            return None
        return ("dec" if col == 0 else "inc", settings.ITEMS[n][0])
    if col == 0:
        return ("page", -1)
    if col == 3:
        return ("page", 1)
    return None


def _render_set(d, img, ui):
    vals = ui.get("values", {})
    sp = ui.get("set_page", 0) % set_pages()
    cells = LAYOUT.cells
    for row in range(model.ROWS):
        left, mid0, mid1, right = cells[row * 4:row * 4 + 4]
        mid = (mid0[0], mid0[1], mid1[2], mid1[3])
        if row < SET_ROWS:
            n = sp * SET_ROWS + row
            if n >= len(settings.ITEMS):
                for b in (left, mid, right):
                    d.rounded_rectangle(b, radius=14, outline=(20, 44, 42, 255), width=1)
                continue
            key, _sec, _ik, label, kind, _spec = settings.ITEMS[n]
            d.rounded_rectangle(mid, radius=14, fill=(14, 36, 36, 255), outline=EDGE, width=2)
            _center(d, (mid[0], mid[1] + 8, mid[2], mid[1] + 50), label, font(22), DIM)
            val = vals.get(key)
            txt = settings.show(key, val) if (val is not None or kind == "action") else "--"
            _center(d, (mid[0], mid[1] + 48, mid[2], mid[3] - 10), txt, font(34 if len(txt) <= 10 else 24), GOLD)
            signs = ("\u2013", "+") if kind == "num" else ("<", ">")
            for b, sign, i in ((left, signs[0], row * 4), (right, signs[1], row * 4 + 3)):
                hov = ui.get("hover") == ("btn", i)
                prs = ui.get("pressed") == ("btn", i)
                d.rounded_rectangle(b, radius=14, fill=(235, 245, 240, 255) if prs else (19, 47, 46, 255),
                                    outline=GOLD if hov else EDGE, width=4 if hov else 2)
                _center(d, b, sign, font(54), (20, 30, 28, 255) if prs else INK)
        else:
            d.rounded_rectangle(mid, radius=14, outline=EDGE, width=1)
            _center(d, mid, "SETTINGS %d / %d" % (sp + 1, set_pages()), font(22), DIM)
            for b, text, i in ((left, "< BACK", row * 4), (right, "NEXT >", row * 4 + 3)):
                hov = ui.get("hover") == ("btn", i)
                prs = ui.get("pressed") == ("btn", i)
                d.rounded_rectangle(b, radius=14, fill=(235, 245, 240, 255) if prs else (19, 47, 46, 255),
                                    outline=GOLD if hov else EDGE, width=4 if hov else 2)
                _center(d, b, text, font(22), (20, 30, 28, 255) if prs else INK)


# --- SteamVR dashboard page -------------------------------------------------------------------------
DW = 1024
DH = 220 + 60 * sum(1 for it in settings.ITEMS if it[4] != "action")


class DashLayout:
    """The page in HandDeck's tab of the SteamVR dashboard (used with the laser pointer)."""

    def __init__(self):
        self.buttons = {"show": (40, 110, 340, 180), "recenter": (362, 110, 662, 180), "reset": (684, 110, 984, 180)}
        self.rows = []
        y = 210
        for it in settings.ITEMS:
            if it[4] == "action":
                continue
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
    img = Image.new("RGBA", (DW, DH), (8, 24, 24, 255))
    d = ImageDraw.Draw(img)
    d.rectangle((0, 0, DW - 1, DH - 1), outline=EDGE, width=3)
    d.text((40, 28), "HANDDECK", font=font(44), fill=GOLD)
    d.text((40, 76), "Star Citizen finger panel · unofficial fan tool by ShoGy-HR", font=font(20, False), fill=DIM)
    st = {"streaming": "GAME LINKED", "connected": "GAME LINKED", "demo": "DEMO"}.get(status, "NO GAME" if status == "no game" else status.upper())
    d.text((DW - 40 - d.textlength(st, font=font(24)), 40), st, font=font(24),
           fill=(121, 224, 180, 255) if status in ("streaming", "connected", "demo") else (240, 150, 90, 255))
    for name, text in (("show", "HIDE PANEL" if shown else "SHOW PANEL"), ("recenter", "RECENTER PANEL"), ("reset", "RESET POSITION")):
        b = DASH.buttons[name]
        hov = hover == (name, None)
        d.rounded_rectangle(b, radius=12, fill=(42, 45, 20, 255) if hov else (19, 47, 46, 255), outline=GOLD if hov else EDGE, width=3)
        _center(d, b, text, font(26), GOLD if hov else INK)
    for key, y, dec, inc in DASH.rows:
        it = settings.BY_KEY[key]
        d.line((40, y - 4, DW - 40, y - 4), fill=(20, 44, 42, 255), width=1)
        d.text((40, y + 14), it[3], font=font(26), fill=INK)
        v = values.get(key)
        _center(d, (400, y, 710, y + 56), settings.show(key, v) if v is not None else "--", font(26), GOLD)
        signs = ("\u2013", "+") if it[4] == "num" else ("<", ">")
        for which, b, sign in (("dec", dec, signs[0]), ("inc", inc, signs[1])):
            hov = hover == (which, key)
            d.rounded_rectangle(b, radius=10, fill=(42, 45, 20, 255) if hov else (19, 47, 46, 255), outline=GOLD if hov else EDGE, width=2)
            _center(d, b, sign, font(34), GOLD if hov else INK)
    return img
