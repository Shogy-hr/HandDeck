"""MEMORY: a small game of pairs for the quiet moments (a quantum jump, a lift ride, waiting for the crew).

Twelve cards on the panel's keys, six pairs of pictures (HandDeck's own drawings, or pictures of your own from the
memory folder in the HandDeck folder). Tap two: a pair stays open, two that differ close again. The bottom row:
NEW GAME, the moves, the time and your best game (fewest moves, then the fastest). The time only runs while the
MEMORY page is on show. Nothing of it goes to the game.
"""
import hashlib
import io
import json
import math
import os
import random
import stat
import struct
import time
import wave

PAIRS = 6
CARDS = 2 * PAIRS            # on the keys 0 to 11; the bottom row (12 to 15) is NEW GAME, MOVES, TIME, BEST
SHOW_S = 1.0                 # two cards that differ stay open this long (the next tap closes them at once)
# the pictures (icons.py draws them, "mem_<name>"), and their colours: six of them in a game, a new six each game
PICS = ("planet", "star", "moon", "comet", "rocket", "satellite", "galaxy", "ufo")
PIC_COL = {"planet": (255, 150, 50), "star": (250, 222, 70), "moon": (170, 208, 255), "comet": (80, 222, 232),
           "rocket": (242, 84, 72), "satellite": (112, 222, 112), "galaxy": (190, 124, 255), "ufo": (255, 128, 196)}
NEW_GAME, MOVES, TIME, BEST = 12, 13, 14, 15
# pictures of your own (the memory folder): six a game, a new six each game; fewer than six: HandDeck's fill in
OWN = "own:"                 # a card of your own picture is "own:<file name>"
OWN_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
OWN_MAX_FILES = 300          # the folder is read up to this many pictures (by name)
OWN_MAX_BYTES = 40 * 2 ** 20
OWN_MAX_PIXELS = 60 * 10 ** 6
OWN_README = """Pictures of your own for HandDeck's MEMORY game (the last tab).

Put PNG, JPG, WEBP, GIF or BMP pictures into this folder. Each game takes six of them (a new six every game);
with fewer than six, HandDeck's own pictures fill in. Tap NEW GAME to see new ones.
A photo fills its card; a picture with a transparent background is shown whole.
The pictures stay on your PC, and uninstalling HandDeck leaves them in this folder.
"""


def clock_text(secs):
    """0:42, 12:05 (minutes and seconds)."""
    s = max(0, int(secs))
    return "%d:%02d" % (s // 60, s % 60)


class Memory:
    def __init__(self, path=None, log=None, rng=None, clock=time.time, folder=None):
        self.path = path                 # memory.json in the HandDeck folder: your best game (None: not kept)
        self.folder = folder             # the memory folder: pictures of your own (None: HandDeck's only)
        self.log = log or (lambda m: None)
        self.rng = rng or random.Random()
        self.clock = clock
        self.best, self.played = self._load()
        self.on_show = False
        self._own_img = {}               # file name -> ((mtime, size), the picture, at most 640 px)
        self._scaled = {}                # (card, w, h) -> the picture as the card shows it
        self._own_seen = None            # how many of your own pictures the folder had (logged when it changes)
        self.new_game()

    # --- the game ---------------------------------------------------------------------------------------
    def new_game(self):
        mine = self._deal_own()
        pics = mine + self.rng.sample(PICS, PAIRS - len(mine))
        self.cards = pics * 2
        self.rng.shuffle(self.cards)
        self.found = set()               # the cards of the pairs found
        self.open = []                   # the open cards of this move (one, or two that differ)
        self.wrong_until = 0.0           # two that differ: open until then
        self.moves = 0
        self.t_acc, self.t_run = 0.0, None   # the time: what ran before, and since when it runs (None: it stands)
        self.started = self.done = self.new_best = False
        self.last = None                 # what the last tap did (the panel and the sounds)

    def playing(self):
        """A game is under way: started and not finished (NEW GAME then needs a hold)."""
        return self.started and not self.done

    def tap(self, i):
        """A card tapped. Returns what happened: 'flip', 'match', 'miss', 'won', or '' (nothing to do)."""
        if self.done or not 0 <= i < len(self.cards) or i in self.found:
            return ""
        now = self.clock()
        if len(self.open) == 2:          # the two that differ close now
            self.open = []
            self.wrong_until = 0.0
        if i in self.open:
            return ""
        if not self.started:
            self.started = True
            self.t_run = now if self.on_show else None
        self.open.append(i)
        if len(self.open) == 1:
            self.last = "flip"
            return "flip"
        a, b = self.open
        self.moves += 1
        if self.cards[a] != self.cards[b]:
            self.wrong_until = now + SHOW_S
            self.last = "miss"
            return "miss"
        self.found.update((a, b))
        self.open = []
        if len(self.found) < len(self.cards):
            self.last = "match"
            return "match"
        self._stop(now)
        self.done, self.last = True, "won"
        self._record()
        return "won"

    def tick(self, now=None):
        """Two cards that differ close when their time is up."""
        now = self.clock() if now is None else now
        if len(self.open) == 2 and now >= self.wrong_until:
            self.open = []

    def show(self, on, now=None):
        """The MEMORY page is on show (True) or not: the time only runs while it is."""
        now = self.clock() if now is None else now
        self.on_show = bool(on)
        if on and self.playing() and self.t_run is None:
            self.t_run = now
        elif not on and self.t_run is not None:
            self._stop(now)

    def _stop(self, now):
        if self.t_run is not None:
            self.t_acc += max(0.0, now - self.t_run)
            self.t_run = None

    def elapsed(self, now=None):
        now = self.clock() if now is None else now
        return self.t_acc + (max(0.0, now - self.t_run) if self.t_run is not None else 0.0)

    def face(self, i, now=None):
        """How card i shows: 'down', 'up' (open), 'wrong' (open, and it differs) or 'found'."""
        self.tick(now)
        if i in self.found:
            return "found"
        if i in self.open:
            return "wrong" if len(self.open) == 2 else "up"
        return "down"

    def sig(self, now=None):
        """What the page shows now (the panel is drawn again when it changes; the time by the second)."""
        now = self.clock() if now is None else now
        self.tick(now)
        return (tuple(self.cards), tuple(sorted(self.found)), tuple(self.open), self.moves, int(self.elapsed(now)),
                self.done, self.new_best, self.best and (self.best["moves"], int(self.best["secs"])))

    # --- pictures of your own ----------------------------------------------------------------------------
    def _own_files(self):
        """The pictures in the memory folder (by name, each picture once even under two names)."""
        if not self.folder:
            return []
        try:
            names = sorted(os.listdir(self.folder), key=str.lower)
        except OSError:
            return []
        out, seen = [], set()
        for n in names:
            if len(out) >= OWN_MAX_FILES:
                break
            if os.path.splitext(n)[1].lower() not in OWN_EXT:
                continue
            try:
                st = os.stat(os.path.join(self.folder, n))
                if not stat.S_ISREG(st.st_mode) or not 0 < st.st_size <= OWN_MAX_BYTES:
                    continue
                with open(os.path.join(self.folder, n), "rb") as f:
                    key = (st.st_size, hashlib.sha1(f.read(65536)).hexdigest())
            except OSError:
                continue
            if key not in seen:
                seen.add(key)
                out.append(n)
        return out

    def _deal_own(self):
        """Up to six of your own pictures for a new game (ones that can't be read are left out)."""
        files = self._own_files()
        if len(files) != self._own_seen:
            self._own_seen = len(files)
            if files or self.folder:
                self.log("memory: %d picture%s of your own in the memory folder" % (len(files), "" if len(files) == 1 else "s"))
        self.rng.shuffle(files)
        mine = []
        for n in files:
            if len(mine) == PAIRS:
                break
            if self._prepare(n) is not None:
                mine.append(OWN + n)
        keep = {c[len(OWN):] for c in mine}
        self._own_img = {k: v for k, v in self._own_img.items() if k in keep}
        self._scaled = {}
        return mine

    def _prepare(self, name):
        """Reads one of your pictures (a photo turned the way the phone held it), at most 640 px."""
        from PIL import Image, ImageOps
        p = os.path.join(self.folder, name)
        try:
            st = os.stat(p)
            key = (st.st_mtime, st.st_size)
            had = self._own_img.get(name)
            if had and had[0] == key:
                return had[1]
            with Image.open(p) as im:
                if im.width * im.height > OWN_MAX_PIXELS:
                    raise ValueError("%d x %d pixels" % im.size)
                im.draft("RGB", (1280, 1280))            # a big JPEG: read at a smaller size (fast)
                im = ImageOps.exif_transpose(im).convert("RGBA")
                im.thumbnail((640, 640))
            self._own_img[name] = (key, im)
            return im
        except Exception as e:                           # a spoilt or odd file: left out, the game goes on
            self.log("memory: %s can't be shown (%s)" % (name, type(e).__name__))
            return None

    def picture(self, card, w, h):
        """Your picture for a card, w x h at most: a photo fills it (cut to fit), one with a transparent
        background is shown whole. None for HandDeck's own pictures."""
        if not card.startswith(OWN) or w < 4 or h < 4:
            return None
        key = (card, int(w), int(h))
        if key in self._scaled:
            return self._scaled[key]
        had = self._own_img.get(card[len(OWN):])
        if not had:
            return None
        from PIL import Image, ImageDraw
        src = had[1]
        sw, sh = src.size
        opaque = src.getextrema()[3][0] >= 250
        w, h = int(w), int(h)
        if opaque:                                        # cover the card
            f = max(w / sw, h / sh)
            im = src.resize((max(1, round(sw * f)), max(1, round(sh * f))), Image.LANCZOS)
            x, y = (im.width - w) // 2, (im.height - h) // 2
            im = im.crop((x, y, x + w, y + h))
            mask = Image.new("L", im.size, 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=10, fill=255)
            im.putalpha(mask)
        else:                                             # the whole picture
            f = min(w / sw, h / sh)
            im = src.resize((max(1, round(sw * f)), max(1, round(sh * f))), Image.LANCZOS)
        if len(self._scaled) > 64:
            self._scaled = {}
        self._scaled[key] = im
        return im

    # --- the best game ------------------------------------------------------------------------------------
    def _record(self):
        secs = round(self.elapsed(), 1)
        self.played += 1
        b = self.best
        self.new_best = b is None or (self.moves, secs) < (b["moves"], b["secs"])
        if self.new_best:
            self.best = {"moves": self.moves, "secs": secs}
        self.log("memory: all %d pairs in %d moves, %s%s" % (PAIRS, self.moves, clock_text(secs),
                                                             " (a new best)" if self.new_best else
                                                             " (best: %d moves, %s)" % (b["moves"], clock_text(b["secs"]))))
        self._save()

    def _load(self):
        if not self.path:
            return None, 0
        try:
            with open(self.path, encoding="utf-8") as f:
                data = json.load(f)
            b = data.get("best")
            best = {"moves": int(b["moves"]), "secs": float(b["secs"])} if isinstance(b, dict) else None
            if best and not (PAIRS <= best["moves"] < 10000 and 0 <= best["secs"] < 10 ** 6):
                best = None
            return best, max(0, int(data.get("played", 0)))
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            return None, 0

    def _save(self):
        if not self.path:
            return
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"best": self.best, "played": self.played}, f)
            os.replace(tmp, self.path)
        except OSError as e:
            self.log("memory: the best game could not be kept (%r)" % e)


def make_sounds(folder):
    """A pair found: two rising notes. All pairs: three. (wav, written once)"""
    rate = 22050
    files = {"mem_match": os.path.join(folder, "memory_pair.wav"), "mem_won": os.path.join(folder, "memory_won.wav")}

    def tone(notes, path):
        frames = []
        for f, dur in notes:
            n = int(rate * dur)
            for i in range(n):
                env = min(1.0, i / (rate * 0.005)) * math.exp(-3.2 * i / n)
                frames.append(int(6500 * env * (math.sin(2 * math.pi * f * i / rate) +
                                                 0.3 * math.sin(4 * math.pi * f * i / rate)) / 1.3))
        buf = io.BytesIO()
        with wave.open(buf, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(rate)
            w.writeframes(b"".join(struct.pack("<h", v) for v in frames))
        with open(path, "wb") as fh:
            fh.write(buf.getvalue())

    os.makedirs(folder, exist_ok=True)
    if not os.path.exists(files["mem_match"]):
        tone([(784, 0.09), (1175, 0.16)], files["mem_match"])
    if not os.path.exists(files["mem_won"]):
        tone([(784, 0.11), (988, 0.11), (1319, 0.32)], files["mem_won"])
    return files
