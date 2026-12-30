"""Pictures in Stream Deck's formats, for the icon packs and the plugins HandDeck runs.

A Stream Deck picture is a PNG, JPG, GIF, WEBP or SVG file (a plugin's manifest names it without the extension: the
host picks @2x.png, .png, .svg or .gif), or a data URL a plugin sends with setImage ("data:image/png;base64,...",
"data:image/svg+xml;charset=utf8,<svg ...>"). Everything comes out as RGBA Pillow pictures; an animated GIF or WEBP
as all of its frames with their times. SVG needs the resvg_py package (bundled with HandDeck); without it an SVG is
simply no picture.

Nothing here is ever sent anywhere: the pictures are read on this PC and drawn on the panel.
"""
import base64
import io
import os
import re
import threading
import urllib.parse

MAX_FILE = 8 * 1024 * 1024          # a key picture is a few kB; anything this big is not one
MAX_PIXELS = 4096 * 4096            # nor is a picture this large (a "bomb" that unpacks to gigabytes)
MAX_FRAMES = 150
EXTS = (".png", ".svg", ".gif", ".jpg", ".jpeg", ".webp")
TRY_ORDER = ("@2x.png", ".png", ".svg", ".gif", ".jpg", ".jpeg", ".webp", "@2x.jpg")

_lock = threading.Lock()
_cache = {}                         # (path, mtime, size, px) -> Pic
_CACHE_MAX = 400


class Pic:
    """A picture: frames (RGBA images, all the same size) and how long each shows (seconds); one frame = still."""

    def __init__(self, frames, durations=None):
        self.frames = frames
        self.durations = durations or [0.1] * len(frames)
        self.total = sum(self.durations) if len(frames) > 1 else 0.0

    @property
    def animated(self):
        return len(self.frames) > 1 and self.total > 0

    @property
    def size(self):
        return self.frames[0].size

    def index_at(self, t):
        """Which frame shows at time t (seconds, any clock): animations loop."""
        if not self.animated:
            return 0
        x = t % self.total
        for i, d in enumerate(self.durations):
            if x < d:
                return i
            x -= d
        return len(self.frames) - 1

    def frame_at(self, t):
        return self.frames[self.index_at(t)]


def _fit(im, px):
    """im made to fit a px x px square (kept in shape, centred on a clear square)."""
    from PIL import Image
    im = im.convert("RGBA")
    if px is None:
        return im
    if im.size != (px, px):
        w, h = im.size
        s = min(px / max(1, w), px / max(1, h))
        nw, nh = max(1, round(w * s)), max(1, round(h * s))
        im = im.resize((nw, nh), Image.LANCZOS)
        if (nw, nh) != (px, px):
            sq = Image.new("RGBA", (px, px), (0, 0, 0, 0))
            sq.alpha_composite(im, ((px - nw) // 2, (px - nh) // 2))
            im = sq
    return im


def svg_png(svg, px):
    """SVG text (str or bytes) -> PNG bytes drawn px wide (in its own shape), or None (no resvg here, or not an SVG)."""
    try:
        import resvg_py
    except ImportError:
        return None
    if isinstance(svg, bytes):
        svg = svg.decode("utf-8", "replace")
    if len(svg) > MAX_FILE or "<svg" not in svg.lower():
        return None
    try:
        return bytes(resvg_py.svg_to_bytes(svg_string=svg, width=int(px or 144)))
    except Exception:
        return None


def from_bytes(raw, px=144, svg=None):
    """Picture bytes (PNG, JPG, GIF, WEBP or SVG) -> Pic fitted to px x px (None = as it is), or None."""
    from PIL import Image, ImageSequence
    if not raw or len(raw) > MAX_FILE:
        return None
    head = raw[:512].lstrip().lower()
    if svg or head.startswith(b"<?xml") or head.startswith(b"<svg") or b"<svg" in head:
        png = svg_png(raw, px)
        if png is None:
            return None
        raw = png
    try:
        im = Image.open(io.BytesIO(raw))
        if im.size[0] * im.size[1] > MAX_PIXELS:
            return None
        n = getattr(im, "n_frames", 1)
        if n > 1:
            frames, durs = [], []
            for k, fr in enumerate(ImageSequence.Iterator(im)):
                if k >= MAX_FRAMES:
                    break
                frames.append(_fit(fr.copy(), px))
                durs.append(max(0.02, (fr.info.get("duration") or im.info.get("duration") or 100) / 1000.0))
            return Pic(frames, durs)
        im.load()
        return Pic([_fit(im, px)])
    except Exception:
        return None


DATA_URL = re.compile(r"^data:([a-z0-9.+/-]*)((?:;[^,;]*)*?)(;base64)?,(.*)$", re.I | re.S)


def from_data_url(url, px=144):
    """A plugin's setImage picture: a data URL (PNG / JPG / GIF / WEBP / SVG, base64 or plain text) -> Pic or None.
    A bare <svg ...> text works too (some plugins send that)."""
    if not isinstance(url, str) or not url:
        return None
    if len(url) > MAX_FILE * 4 // 3 + 1024:
        return None
    s = url.strip()
    if s.startswith("<"):
        return from_bytes(s.encode("utf-8"), px, svg=True)
    m = DATA_URL.match(s)
    if not m:
        return None
    mime, _params, b64, data = m.group(1).lower(), m.group(2), m.group(3), m.group(4)
    try:
        if b64:
            raw = base64.b64decode(data + "=" * (-len(data) % 4), validate=False)
        else:
            raw = urllib.parse.unquote_to_bytes(data)
    except (ValueError, TypeError):
        return None
    return from_bytes(raw, px, svg="svg" in mime)


def find(base):
    """A manifest's picture path (extension left out, or given) -> the file to use, or None."""
    if not base:
        return None
    if os.path.splitext(base)[1].lower() in EXTS and os.path.isfile(base):
        return base
    for ext in TRY_ORDER:
        p = base + ext
        if os.path.isfile(p):
            return p
    return None


def load(path, px=144):
    """A picture file -> Pic (cached; read again when the file changes), or None."""
    if not path:
        return None
    try:
        st = os.stat(path)
    except OSError:
        return None
    if st.st_size > MAX_FILE:
        return None
    key = (path, st.st_mtime, st.st_size, px)
    with _lock:
        pic = _cache.get(key)
    if pic is not None:
        return pic
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return None
    pic = from_bytes(raw, px, svg=path.lower().endswith(".svg"))
    if pic is not None:
        with _lock:
            if len(_cache) >= _CACHE_MAX:
                for k in list(_cache)[:_CACHE_MAX // 4]:
                    _cache.pop(k, None)
            _cache[key] = pic
    return pic


def png_bytes(im):
    out = io.BytesIO()
    im.save(out, "PNG")
    return out.getvalue()
