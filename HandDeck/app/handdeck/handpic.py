"""SHOW HANDS (0.9.18): each bare hand as one picture, in the spirit of a Quest's own hands but our own look.

The outline of the whole hand (a thin bright line with a soft glow), a faint glass fill that gets a little brighter
towards the edge, a fine line where one finger lies over another, and the whole of it fading out towards the wrist.
Drawn from the hand's bones as your eyes see them: the picture stands at the hand and is turned towards your eyes,
so the hand looks solid. Display only: nothing is sent to the game.
"""
import numpy as np

N = 256              # the picture (px)
NS = 128             # the shape is worked out at half the size and scaled up (its distance field is smooth)
SIZE_M = 0.30        # the picture covers 30 x 30 cm round the hand
LINE = np.array((228.0, 244.0, 255.0), np.float32)
FILL = np.array((185.0, 222.0, 255.0), np.float32)

# OpenVR hand skeleton: 1 wrist, 2-5 thumb, 6-10 index, 11-15 middle, 16-20 ring, 21-25 little finger
# (6, 11, 16, 21 sit at the base of the palm; the knuckles are 7, 12, 17, 22)
FINGERS = ((2, 3, 4, 5), (7, 8, 9, 10), (12, 13, 14, 15), (17, 18, 19, 20), (22, 23, 24, 25))
# finger thickness in metres, from the base to the tip (thumb first)
THICK = ((0.024, 0.021, 0.018), (0.019, 0.017, 0.015), (0.020, 0.018, 0.015), (0.019, 0.017, 0.014),
         (0.017, 0.015, 0.013))
PALM_BONES = (1, 2, 6, 7, 11, 12, 16, 17, 21, 22)
PALM_ROUND_M = 0.009          # the palm's corners are rounded this much


def _segments():
    """Finger pieces: (bone a, bone b, radius a, radius b, finger 0..4 thumb first)."""
    out = []
    for f, chain in enumerate(FINGERS):
        for k in range(3):
            r0 = THICK[f][k] / 2
            r1 = THICK[f][k + 1] / 2 if k < 2 else THICK[f][2] / 2 * 0.95
            out.append((chain[k], chain[k + 1], r0, r1, f))
    return out


SEGS = _segments()
_IA = np.array([s[0] for s in SEGS])
_IB = np.array([s[1] for s in SEGS])
_RA = np.array([s[2] for s in SEGS], np.float32)
_RB = np.array([s[3] for s in SEGS], np.float32)
_GRP = np.array([s[4] for s in SEGS])


def place(pts, eye):
    """Where the picture stands: (m 3x4, distance), centred on the hand and facing the eyes; None if too close."""
    c = pts[[1, 7, 12, 17, 22]].mean(axis=0) * 0.6 + pts[[10, 15]].mean(axis=0) * 0.4
    n = c - eye
    d = float(np.linalg.norm(n))
    if d < 0.08:
        return None
    z = -n / d                                        # the picture faces the eyes
    x = np.cross(np.array([0.0, 1.0, 0.0]), z)
    if float(np.linalg.norm(x)) < 1e-4:
        x = np.array([1.0, 0.0, 0.0])
    x = x / float(np.linalg.norm(x))
    y = np.cross(z, x)
    m = np.zeros((3, 4))
    m[:, 0], m[:, 1], m[:, 2], m[:, 3] = x, y, z, c
    return m, d


def _hull(p):
    """Convex hull (counter-clockwise in picture coordinates) of a few 2D points."""
    p = sorted(set(map(tuple, np.round(p, 4))))
    if len(p) < 3:
        return np.array(p, np.float32)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for q in p:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], q) <= 0:
            lo.pop()
        lo.append(q)
    for q in reversed(p):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], q) <= 0:
            hi.pop()
        hi.append(q)
    return np.array(lo[:-1] + hi[:-1], np.float32)


def _poly_sdf(gx, gy, poly):
    """Signed distance to a convex polygon (negative inside; outside a lower bound, exact along the edges)."""
    s = np.full(gx.shape, -1e9, np.float32)
    n = len(poly)
    area2 = sum(poly[i, 0] * poly[(i + 1) % n, 1] - poly[(i + 1) % n, 0] * poly[i, 1] for i in range(n))
    sgn = 1.0 if area2 > 0 else -1.0
    for i in range(n):
        a, b = poly[i], poly[(i + 1) % n]
        e = b - a
        ln = float(np.hypot(e[0], e[1]))
        if ln < 1e-6:
            continue
        nx, ny = sgn * e[1] / ln, -sgn * e[0] / ln            # outward normal
        s = np.maximum(s, (gx - a[0]) * nx + (gy - a[1]) * ny)
    return s


def _blur(f, r):
    """Box blur of radius r (both ways), from cumulative sums."""
    k = 2 * r + 1
    p = np.pad(f, r, mode="edge")
    c = np.cumsum(np.pad(p, ((1, 0), (0, 0))), 0)
    v = (c[k:] - c[:-k]) / k
    c = np.cumsum(np.pad(v, ((0, 0), (1, 0))), 1)
    return (c[:, k:] - c[:, :-k]) / k


def _up2(f):
    """Bilinear x2 of a field."""
    h, w = f.shape

    def axis(n):
        s = (np.arange(2 * n, dtype=np.float32) + 0.5) / 2.0 - 0.5
        i0 = np.clip(np.floor(s).astype(int), 0, n - 1)
        return i0, np.clip(i0 + 1, 0, n - 1), np.clip(s - i0, 0, 1).astype(np.float32)
    r0, r1, rw = axis(h)
    c0, c1, cw = axis(w)
    rows = f[r0] * (1 - rw)[:, None] + f[r1] * rw[:, None]
    return rows[:, c0] * (1 - cw)[None, :] + rows[:, c1] * cw[None, :]


def render(pts, eye):
    """pts: the hand's 26 bones in the world (26 x 3), eye: the headset's position.
    Returns (picture N x N x 4 uint8, place m 3x4) or None."""
    pl = place(pts, eye)
    if pl is None:
        return None
    m, dc = pl
    x, y, c = m[:, 0], m[:, 1], m[:, 3]
    n = -m[:, 2]
    w = pts - eye
    depth = np.maximum(w @ n, 0.05)
    k = dc / depth                                    # perspective: nearer parts a little bigger
    q = eye + w * k[:, None]
    s = NS / SIZE_M
    u = ((q - c) @ x / SIZE_M + 0.5) * NS
    v = (0.5 - (q - c) @ y / SIZE_M) * NS
    uv = np.stack([u, v], 1).astype(np.float32)
    ra = _RA * k[_IA].astype(np.float32) * s
    rb = _RB * k[_IB].astype(np.float32) * s
    # work only in the box round the hand
    allp = np.concatenate([uv[_IA], uv[_IB], uv[list(PALM_BONES)]])
    pad = float(max(ra.max(), rb.max())) + 8.0
    bx0 = int(max(0, np.floor(allp[:, 0].min() - pad)))
    by0 = int(max(0, np.floor(allp[:, 1].min() - pad)))
    bx1 = int(min(NS, np.ceil(allp[:, 0].max() + pad)))
    by1 = int(min(NS, np.ceil(allp[:, 1].max() + pad)))
    if bx1 - bx0 < 4 or by1 - by0 < 4:
        return None
    gy, gx = np.mgrid[by0:by1, bx0:bx1].astype(np.float32) + 0.5
    hb, wb = gx.shape
    X, Y = gx.ravel()[None, :], gy.ravel()[None, :]
    A, B = uv[_IA], uv[_IB]
    pax, pay = X - A[:, 0:1], Y - A[:, 1:2]
    bax, bay = (B[:, 0] - A[:, 0])[:, None], (B[:, 1] - A[:, 1])[:, None]
    bb = np.maximum(bax * bax + bay * bay, 1e-6)
    h = np.clip((pax * bax + pay * bay) / bb, 0.0, 1.0)
    dx, dy = pax - bax * h, pay - bay * h
    d = np.sqrt(dx * dx + dy * dy) - (ra[:, None] + (rb - ra)[:, None] * h)         # (pieces, pixels)
    fing = np.stack([d[_GRP == f].min(0) for f in range(5)]).reshape(5, hb, wb)
    palm = _poly_sdf(gx, gy, _hull(uv[list(PALM_BONES)])) - PALM_ROUND_M * s * float(k[1])
    union = np.minimum(palm, fing.min(0))
    # a fine line where one finger lies over another (or the thumb over the fingers)
    inner = np.zeros((hb, wb), np.float32)
    for f in range(5):
        others = np.minimum(np.delete(fing, f, axis=0).min(0), np.float32(1e9))
        lf = np.exp(-(fing[f] / 0.6) ** 2) * np.clip((-others - 0.5) / 1.0, 0, 1)
        inner = np.maximum(inner, lf)
    inner *= np.clip((-union - 1.5) / 1.0, 0, 1)
    # the glass is a little brighter near the outline (from a blurred silhouette, not from the pieces inside it)
    solid = (union < 0).astype(np.float32)
    rim = np.clip(1.0 - _blur(solid, 4) * 1.15, 0, 1) * solid
    # to the full size
    ins = -_up2(union) * 2.0
    inner2 = _up2(inner)
    rim2 = _up2(rim)
    at, half_w = 2.6, 1.35
    line = np.exp(-((ins - at) / half_w) ** 2)
    halo = np.exp(-((ins - at) / 5.5) ** 2) * 0.30
    fill = np.where(ins > at, 0.07 + 0.22 * rim2, 0.0)
    lit = np.maximum(np.maximum(line * 0.95, halo), inner2 * 0.42)
    alpha = np.clip(lit + fill * (1 - lit), 0, 1)
    # fading out towards the wrist: from nothing at the wrist to full a third of the way to the knuckles
    wr = uv[1]
    kn = uv[[7, 12, 17, 22]].mean(axis=0)
    ax = kn - wr
    L = float(np.hypot(ax[0], ax[1]))
    if L > 1e-3:
        ax = ax / L
        g2y, g2x = np.mgrid[2 * by0:2 * by1, 2 * bx0:2 * bx1].astype(np.float32) * 0.5 + 0.25
        t = ((g2x - wr[0]) * ax[0] + (g2y - wr[1]) * ax[1]) / L
        fade = np.clip((t + 0.02) / 0.36, 0, 1)
        alpha *= fade * fade * (3 - 2 * fade)
    kcol = np.where(alpha > 0, lit / np.maximum(alpha, 1e-6), 0.0)[..., None]
    out = np.zeros((N, N, 4), np.uint8)
    blk = out[2 * by0:2 * by1, 2 * bx0:2 * bx1]
    blk[..., :3] = np.clip(LINE * kcol + FILL * (1 - kcol), 0, 255).astype(np.uint8)
    blk[..., 3] = np.clip(alpha * 255, 0, 255).astype(np.uint8)
    return out, m
