"""STREAM DECK ICON PACKS on HandDeck's keys.

Two places hold icon packs (a folder <pack id>.sdIconPack with manifest.json, icons.json and an icons folder):
  - the Stream Deck app's own folder (%APPDATA%\\Elgato\\StreamDeck\\IconPacks): the packs you got for your Stream
    Deck, free or bought on Elgato Marketplace. HandDeck reads them where they are and never changes them.
  - HandDeck's iconpacks folder: packs you add to HandDeck yourself (a .streamDeckIconPack file), for a PC without
    the Stream Deck app.
A key's picture from a pack is "pack:<pack id>/<file in its icons folder>" (an animated GIF or WEBP moves on the
panel). HandDeck only reads the pictures on this PC: nothing of a pack is copied anywhere else or sent anywhere.
Each pack's own licence (license.txt in the pack) says how you may use its icons.
"""
import json
import os
import re
import shutil
import tempfile
import zipfile

PACK_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$")
ICON_PATH = re.compile(r"^[^\\:*?\"<>|]{1,200}$")
MAX_PACK = 300 * 1024 * 1024        # all the files of one pack, unpacked
MAX_FILES = 20000
PIC_EXTS = (".png", ".svg", ".gif", ".jpg", ".jpeg", ".webp")


def app_dir():
    """The Stream Deck app's icon pack folder on this PC (it may not exist)."""
    a = os.environ.get("APPDATA", "")
    return os.path.join(a, "Elgato", "StreamDeck", "IconPacks") if a else None


def own_dir(home):
    return os.path.join(home, "iconpacks")


def _read_json(path, limit=8 * 1024 * 1024):
    try:
        if os.path.getsize(path) > limit:
            return None
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


_DIRS = {"t": 0.0, "home": None, "list": []}
_RES = {}                           # "pack:..." -> (when, file): the panel asks every frame for moving icons


def _pack_dirs(home):
    """(id, folder, where) for every pack: HandDeck's own first (it wins on the same id), then the Stream Deck app's.
    Read again every few seconds (a pack added in the Stream Deck app shows up by itself)."""
    import time
    now = time.time()
    if _DIRS["home"] == home and now - _DIRS["t"] < 3.0:
        return _DIRS["list"]
    out = _scan_dirs(home)
    _DIRS.update(t=now, home=home, list=out)
    _RES.clear()
    return out


def forget():
    """After a pack was added or removed: read the folders again now."""
    _DIRS["t"] = 0.0
    _RES.clear()


def _scan_dirs(home):
    out, seen = [], set()
    for where, base in (("own", own_dir(home)), ("app", app_dir())):
        if not base or not os.path.isdir(base):
            continue
        try:
            names = sorted(os.listdir(base))
        except OSError:
            continue
        for n in names:
            if not n.lower().endswith(".sdiconpack"):
                continue
            pid = n[:-len(".sdIconPack")]
            d = os.path.join(base, n)
            if PACK_ID.match(pid) and pid not in seen and os.path.isfile(os.path.join(d, "manifest.json")):
                seen.add(pid)
                out.append((pid, d, where))
    return out


def find_dir(home, pid):
    if not PACK_ID.match(str(pid or "")):
        return None
    for p, d, _w in _pack_dirs(home):
        if p == pid:
            return d
    return None


def _icons_list(d):
    """[(path in the icons folder, name, tags)] from icons.json, or from the folder itself when that is missing."""
    meta = _read_json(os.path.join(d, "icons.json"))
    out = []
    if isinstance(meta, list):
        for e in meta:
            if not isinstance(e, dict) or not isinstance(e.get("path"), str):
                continue
            p = e["path"].replace("\\", "/").lstrip("/")
            if not ICON_PATH.match(p) or ".." in p.split("/"):
                continue
            tags = [str(t)[:40] for t in (e.get("tags") or []) if isinstance(t, (str, int))][:20]
            out.append((p, str(e.get("name") or os.path.splitext(os.path.basename(p))[0])[:60], tags))
    if not out:
        base = os.path.join(d, "icons")
        for root, _dirs, files in os.walk(base):
            for f in sorted(files):
                if f.lower().endswith(PIC_EXTS):
                    rel = os.path.relpath(os.path.join(root, f), base).replace("\\", "/")
                    out.append((rel, os.path.splitext(f)[0][:60], []))
            if len(out) > 5000:
                break
    return out


def packs(home):
    """Every icon pack HandDeck can use: [{id, name, author, version, where, count, has_license}]."""
    out = []
    for pid, d, where in _pack_dirs(home):
        m = _read_json(os.path.join(d, "manifest.json")) or {}
        lic = m.get("License") if isinstance(m.get("License"), str) else "license.txt"
        out.append({"id": pid, "name": str(m.get("Name") or pid)[:60], "author": str(m.get("Author") or "")[:60],
                    "version": str(m.get("Version") or "")[:20], "where": where, "count": len(_icons_list(d)),
                    "has_license": os.path.isfile(os.path.join(d, os.path.basename(lic)))})
    return out


def icons(home, pid):
    """The icons of one pack: [{path, name, tags, animated}] (animated GIF / WEBP show their preview PNG in lists)."""
    d = find_dir(home, pid)
    if not d:
        return []
    out = []
    for p, name, tags in _icons_list(d):
        f = os.path.join(d, "icons", *p.split("/"))
        if not os.path.isfile(f):
            continue
        anim = p.lower().endswith((".gif", ".webp"))
        out.append({"path": p, "name": name, "tags": tags, "animated": anim})
    return out


def license_text(home, pid):
    d = find_dir(home, pid)
    if not d:
        return None
    m = _read_json(os.path.join(d, "manifest.json")) or {}
    lic = m.get("License") if isinstance(m.get("License"), str) else "license.txt"
    p = os.path.join(d, os.path.basename(lic))
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read(64 * 1024)
    except OSError:
        return None


def pack_icon(home, pid):
    """The pack's own picture (icon.svg / icon.png), for the list of packs."""
    d = find_dir(home, pid)
    if not d:
        return None
    m = _read_json(os.path.join(d, "manifest.json")) or {}
    for name in ([m["Icon"]] if isinstance(m.get("Icon"), str) else []) + ["icon.svg", "icon.png", "icon.jpg"]:
        p = os.path.join(d, os.path.basename(name))
        if os.path.isfile(p):
            return p
    return None


def is_pack(ref):
    return isinstance(ref, str) and ref.startswith("pack:")


def split(ref):
    """"pack:<id>/<path>" -> (id, path) or None."""
    if not is_pack(ref):
        return None
    rest = ref[5:]
    if "/" not in rest:
        return None
    pid, p = rest.split("/", 1)
    if not PACK_ID.match(pid) or not ICON_PATH.match(p) or ".." in p.replace("\\", "/").split("/"):
        return None
    return pid, p.replace("\\", "/")


def resolve(home, ref, preview=False):
    """The picture file of a "pack:" key picture, or None (the pack was removed, say). preview: an animated icon's
    still preview PNG when there is one."""
    import time
    hit = _RES.get((ref, preview))
    if hit is not None and time.time() - hit[0] < 3.0:
        return hit[1]
    out = _resolve(home, ref, preview)
    _RES[(ref, preview)] = (time.time(), out)
    return out


def _resolve(home, ref, preview):
    sp = split(ref)
    if not sp:
        return None
    d = find_dir(home, sp[0])
    if not d:
        return None
    f = os.path.join(d, "icons", *sp[1].split("/"))
    base = os.path.realpath(os.path.join(d, "icons"))
    if not os.path.realpath(f).startswith(base + os.sep):
        return None
    if preview and f.lower().endswith((".gif", ".webp")):
        pv = os.path.splitext(f)[0] + ".png"
        if os.path.isfile(pv):
            return pv
    return f if os.path.isfile(f) else None


# --- adding and removing HandDeck's own packs ------------------------------------------------------------------
def _safe_members(z, limit_bytes, limit_files):
    """The zip's files, checked: no file outside the folder it unpacks to, not too many, not too big."""
    infos = [i for i in z.infolist() if not i.is_dir()]
    if len(infos) > limit_files:
        raise ValueError("that file holds too many files")
    if sum(i.file_size for i in infos) > limit_bytes:
        raise ValueError("that file is too big unpacked")
    out = []
    for i in infos:
        n = i.filename.replace("\\", "/")
        parts = [p for p in n.split("/") if p not in ("", ".")]
        if not parts or n.startswith("/") or ".." in parts or ":" in parts[0]:
            raise ValueError("that file has a path HandDeck won't unpack (%s)" % n[:60])
        out.append((i, parts))
    return out


def import_file(home, path, log=print):
    """A .streamDeckIconPack file (a zip of <id>.sdIconPack) -> added to HandDeck's own packs. Returns the pack id."""
    try:
        z = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile):
        raise ValueError("that is not an icon pack file (.streamDeckIconPack)")
    with z:
        members = _safe_members(z, MAX_PACK, MAX_FILES)
        roots = {parts[0] for _i, parts in members if len(parts) > 1 and parts[0].lower().endswith(".sdiconpack")}
        root = None
        if len(roots) == 1:
            root = roots.pop()
        elif not roots and any(parts == ["manifest.json"] for _i, parts in members):
            root = ""                                           # the pack's files at the top of the zip
        if root is None:
            raise ValueError("no icon pack (a <name>.sdIconPack folder) in that file")
        pid = root[:-len(".sdIconPack")] if root else os.path.splitext(os.path.basename(path))[0]
        if not PACK_ID.match(pid):
            raise ValueError("that icon pack's name can't be a folder name")
        os.makedirs(own_dir(home), exist_ok=True)
        tmp = tempfile.mkdtemp(prefix="pack-", dir=own_dir(home))
        try:
            dest = os.path.join(tmp, pid + ".sdIconPack")
            for info, parts in members:
                rel = parts[1:] if root else parts
                if not rel:
                    continue
                target = os.path.join(dest, *rel)
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out, 1 << 20)
            if not os.path.isfile(os.path.join(dest, "manifest.json")):
                raise ValueError("that icon pack has no manifest.json")
            final = os.path.join(own_dir(home), pid + ".sdIconPack")
            if os.path.isdir(final):
                shutil.rmtree(final)
            os.replace(dest, final)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    forget()
    n = len(_icons_list(os.path.join(own_dir(home), pid + ".sdIconPack")))
    log("icon packs: '%s' added to HandDeck (%d icons)" % (pid, n))
    return pid


# --- the pictures on your Stream Deck's keys ---------------------------------------------------------------------
MINE = "com.handdeck.mystreamdeck"     # HandDeck's own pack of the pictures your Stream Deck profiles' keys carry
_KEEP_LOCK = None


def keep_picture(home, raw, rel, name="", tags=()):
    """A picture of a key of a Stream Deck profile you open (or follow live): kept in HandDeck's own pack "My Stream
    Deck keys" (once; the same picture again is the same file), so the key shows it on HandDeck too. Returns its
    "pack:" picture, or None when it isn't a picture HandDeck can show."""
    import hashlib
    import threading
    from . import sdimage
    global _KEEP_LOCK
    if _KEEP_LOCK is None:
        _KEEP_LOCK = threading.Lock()
    ext = os.path.splitext(str(rel or ""))[1].lower()
    if ext not in PIC_EXTS or not raw or len(raw) > sdimage.MAX_FILE // 2:
        return None
    if sdimage.from_bytes(raw, 72, svg=ext == ".svg") is None:
        return None
    fn = hashlib.sha1(raw).hexdigest()[:16] + (".jpg" if ext == ".jpeg" else ext)
    d = os.path.join(own_dir(home), MINE + ".sdIconPack")
    with _KEEP_LOCK:
        os.makedirs(os.path.join(d, "icons"), exist_ok=True)
        p = os.path.join(d, "icons", fn)
        if not os.path.exists(p):
            with open(p + ".part", "wb") as f:
                f.write(raw)
            os.replace(p + ".part", p)
        mp = os.path.join(d, "manifest.json")
        if not os.path.exists(mp):
            with open(mp, "w", encoding="utf-8") as f:
                json.dump({"Name": "My Stream Deck keys", "Version": "1.0", "Author": "your Stream Deck profiles",
                           "Description": "The pictures on the keys of the Stream Deck profiles you opened in HandDeck"}, f)
        ip = os.path.join(d, "icons.json")
        meta = _read_json(ip)
        meta = meta if isinstance(meta, list) else []
        if not any(isinstance(e, dict) and e.get("path") == fn for e in meta):
            meta.append({"path": fn, "name": str(name or fn[:8])[:60], "tags": [str(t)[:40] for t in tags if t][:6]})
            with open(ip + ".part", "w", encoding="utf-8") as f:
                json.dump(meta, f, indent=1)
            os.replace(ip + ".part", ip)
            forget()
    return "pack:%s/%s" % (MINE, fn)


def remove(home, pid, log=print):
    """Removes one of HandDeck's own packs (never one of the Stream Deck app's)."""
    if not PACK_ID.match(str(pid or "")):
        raise ValueError("no such icon pack")
    d = os.path.join(own_dir(home), pid + ".sdIconPack")
    if not os.path.isdir(d):
        raise ValueError("that icon pack is the Stream Deck app's: remove it there")
    shutil.rmtree(d)
    forget()
    log("icon packs: '%s' removed from HandDeck" % pid)
    return True
