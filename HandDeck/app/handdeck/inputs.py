"""What you press to open the panel on the desktop (OVERLAY KEY) or to move through its keys (HAT NAVIGATION):
keyboard keys, mouse buttons, and the buttons and hats of joysticks, HOTAS, HOSAS and gamepads, alone or together.

HandDeck only reads them. The keyboard and the mouse: their key state (GetAsyncKeyState), only for the keys that
are bound (all of them for the few seconds while you set a key). Game controllers: Windows' Raw Input, read in the
background. Nothing is ever sent: no key, no button, no click, to the game or to anything else.

An input is a short text: "mouse4", "key:F5", "key:LCONTROL", "joy:231D-0200-1:button5", "joy:231D-0200-1:hat1_up"
(joy:VID-PID-n, n counts identical sticks, so two of the same in a HOSAS are -1 and -2). A binding is one or more
inputs held together ("key:LCONTROL+key:LSHIFT+mouse2"); it is on while all of them are down, also when other keys
are held too (you keep flying while you press it).
"""
import ctypes
import queue
import re
import struct
import sys
import threading
import time

# --- names ----------------------------------------------------------------------------------------
MOUSE_VK = {"mouse1": 0x01, "mouse2": 0x02, "mouse3": 0x04, "mouse4": 0x05, "mouse5": 0x06}
MOUSE_LABEL = {"mouse1": "LEFT CLICK", "mouse2": "RIGHT CLICK", "mouse3": "MIDDLE CLICK", "mouse4": "MOUSE 4",
               "mouse5": "MOUSE 5"}
KEYS = {  # key name (as in Windows) -> (virtual key, label, Star Citizen's name)
    "LSHIFT": (0xA0, "LEFT SHIFT", "lshift"), "RSHIFT": (0xA1, "RIGHT SHIFT", "rshift"),
    "LCONTROL": (0xA2, "LEFT CTRL", "lctrl"), "RCONTROL": (0xA3, "RIGHT CTRL", "rctrl"),
    "LMENU": (0xA4, "LEFT ALT", "lalt"), "RMENU": (0xA5, "RIGHT ALT", "ralt"),
    "LWIN": (0x5B, "LEFT WIN", None), "RWIN": (0x5C, "RIGHT WIN", None), "APPS": (0x5D, "MENU KEY", None),
    "SPACE": (0x20, "SPACE", "space"), "RETURN": (0x0D, "ENTER", "enter"), "TAB": (0x09, "TAB", "tab"),
    "BACK": (0x08, "BACKSPACE", "backspace"), "CAPITAL": (0x14, "CAPS LOCK", "capslock"),
    "INSERT": (0x2D, "INSERT", "insert"), "DELETE": (0x2E, "DELETE", "delete"), "HOME": (0x24, "HOME", "home"),
    "END": (0x23, "END", "end"), "PRIOR": (0x21, "PAGE UP", "pgup"), "NEXT": (0x22, "PAGE DOWN", "pgdn"),
    "LEFT": (0x25, "LEFT ARROW", "left"), "UP": (0x26, "UP ARROW", "up"), "RIGHT": (0x27, "RIGHT ARROW", "right"),
    "DOWN": (0x28, "DOWN ARROW", "down"), "PAUSE": (0x13, "PAUSE", "pause"), "SCROLL": (0x91, "SCROLL LOCK", "scrolllock"),
    "NUMLOCK": (0x90, "NUM LOCK", "numlock"), "SNAPSHOT": (0x2C, "PRINT SCREEN", "print"),
    "MULTIPLY": (0x6A, "NUM *", "np_multiply"), "ADD": (0x6B, "NUM +", "np_add"), "SUBTRACT": (0x6D, "NUM -", "np_subtract"),
    "DECIMAL": (0x6E, "NUM .", "np_period"), "DIVIDE": (0x6F, "NUM /", "np_divide"),
    "OEM_1": (0xBA, ";", "semicolon"), "OEM_PLUS": (0xBB, "=", "equals"), "OEM_COMMA": (0xBC, ",", "comma"),
    "OEM_MINUS": (0xBD, "-", "minus"), "OEM_PERIOD": (0xBE, ".", "period"), "OEM_2": (0xBF, "/", "slash"),
    "OEM_3": (0xC0, "`", "grave"), "OEM_4": (0xDB, "[", "lbracket"), "OEM_5": (0xDC, "\\", "backslash"),
    "OEM_6": (0xDD, "]", "rbracket"), "OEM_7": (0xDE, "'", "apostrophe"), "OEM_102": (0xE2, "< >", None),
}
for _c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789":
    KEYS[_c] = (ord(_c), _c, _c.lower())
for _n in range(1, 25):
    KEYS["F%d" % _n] = (0x6F + _n, "F%d" % _n, "f%d" % _n)
for _n in range(10):
    KEYS["NUMPAD%d" % _n] = (0x60 + _n, "NUM %d" % _n, "np_%d" % _n)
ESCAPE = 0x1B                       # cancels setting a key; never a key of its own
MODS = {"LSHIFT", "RSHIFT", "LCONTROL", "RCONTROL", "LMENU", "RMENU", "LWIN", "RWIN"}
JOY_RE = re.compile(r"^joy:([0-9A-F]{4})-([0-9A-F]{4})-(\d+):(button(\d+)|hat(\d+)_(up|down|left|right))$")
HAT_DIRS = ("up", "right", "down", "left")


def split(binding):
    """'a+b+c' -> ['a', 'b', 'c'] (an empty binding is none)."""
    return [p for p in (binding or "").split("+") if p] if binding and binding != "none" else []


def join(inputs):
    """Modifiers first, then the rest, in a fixed order (so the same combination is always the same text)."""
    def order(i):
        if i.startswith("key:") and i[4:] in MODS:
            return (0, i)
        return (1 if i.startswith("key:") else 2 if i.startswith("mouse") else 3, i)
    return "+".join(sorted(set(inputs), key=order))


def label(inp, devices=None, short=False, named=True):
    """How one input is shown on the panel (short: the stick's name cut, for a SET row; named=False: no stick name,
    when there is only one stick)."""
    if inp in MOUSE_LABEL:
        return MOUSE_LABEL[inp]
    if inp.startswith("key:"):
        k = KEYS.get(inp[4:])
        return k[1] if k else inp[4:]
    m = JOY_RE.match(inp)
    if m:
        dev = (devices or {}).get("joy:%s-%s-%s" % m.group(1, 2, 3))
        name = (dev or "STICK %s:%s" % m.group(1, 2)).upper()
        if short and len(name) > 12:
            name = name[:11].rstrip() + "\u2026"
        if m.group(3) != "1":
            name += " %s" % m.group(3)
        what = "BUTTON %s" % m.group(5) if m.group(5) else "HAT %s %s" % (m.group(6), m.group(7).upper())
        return "%s: %s" % (name, what) if named else what
    return inp.upper()


def stick_name(inp, devices=None):
    """The name of the stick an input is on ('VKB GLADIATOR NXT EVO R'; a second one of the same kind '... 2'), or
    None for a key or a mouse button."""
    m = JOY_RE.match(inp)
    if not m:
        return None
    name = ((devices or {}).get("joy:%s-%s-%s" % m.group(1, 2, 3)) or "STICK %s:%s" % m.group(1, 2)).upper()
    return name + (" %s" % m.group(3) if m.group(3) != "1" else "")


def describe(binding, devices=None, short=False, named=True):
    """A whole binding, as the panel shows it: 'LEFT CTRL + MOUSE 4', or OFF."""
    parts = split(binding)
    if not parts:
        return "OFF"
    if not named:
        return " + ".join(label(p, devices, short, False) for p in parts)
    lab = lambda p: label(p, devices, short)          # noqa: E731
    joy = [p for p in parts if p.startswith("joy:")]
    if len(joy) > 1 and len({p.rsplit(":", 1)[0] for p in joy}) == 1:     # one stick: its name once
        head = lab(joy[0]).rsplit(": ", 1)[0]
        rest = [lab(p) for p in parts if not p.startswith("joy:")]
        return " + ".join(rest + [head + ": " + " + ".join(lab(p).rsplit(": ", 1)[1] for p in joy)])
    return " + ".join(lab(p) for p in parts)


def valid(binding):
    """A binding HandDeck can use: known inputs, not the left click alone (every click would open the panel)."""
    parts = split(binding)
    if not parts or len(parts) > 4:
        return False
    for p in parts:
        if not (p in MOUSE_VK or (p.startswith("key:") and p[4:] in KEYS) or JOY_RE.match(p)):
            return False
    return parts != ["mouse1"]


# --- Star Citizen's own binds (only read: USER\Client\0\Profiles\default\actionmaps.xml) ---------
def sc_instances(xml):
    """{(VID, PID): [instance, ...]} from actionmaps.xml: which js<n> is which stick. The game writes each one as
    <options type="joystick" instance="1" Product="Name {PPPPVVVV-0000-0000-0000-504944564944}">."""
    out = {}
    for m in re.finditer(r'<options\b[^>]*>', xml):
        tag = m.group(0)
        if 'type="joystick"' not in tag:
            continue
        inst = re.search(r'instance="(\d+)"', tag)
        g = re.search(r'\{([0-9A-Fa-f]{4})([0-9A-Fa-f]{4})-', tag)
        if inst and g:
            out.setdefault((g.group(2).upper(), g.group(1).upper()), []).append(int(inst.group(1)))
    return out


def sc_binds(xml):
    """[(action, input)] of every <rebind input="..."> in actionmaps.xml (the binds you changed in the game)."""
    out = []
    for am in re.finditer(r'<action\s+name="([^"]+)"\s*>(.*?)</action>', xml, re.S):
        for rb in re.finditer(r'<rebind\b[^>]*\binput="([^"]+)"', am.group(2)):
            v = rb.group(1).strip()
            if v and not v.endswith("_ "):
                out.append((am.group(1), v))
    return out


def sc_names(inp, instances):
    """The names Star Citizen gives this input (a stick can be one of several js<n>)."""
    if inp in MOUSE_VK:
        return ["mo1_" + inp]
    if inp.startswith("key:"):
        k = KEYS.get(inp[4:])
        return ["kb1_" + k[2]] if k and k[2] else []
    m = JOY_RE.match(inp)
    if not m:
        return []
    insts = instances.get((m.group(1), m.group(2))) or []
    what = "button%s" % m.group(5) if m.group(5) else "hat%s_%s" % (m.group(6), m.group(7))
    return ["js%d_%s" % (n, what) for n in insts] or ["js?_" + what]


def _sc_parts(inp):
    """'kb1_lalt+n' -> {('kb1', 'lalt'), ('kb1', 'n')}: the game writes a combination with the device once."""
    inp = inp.lower().replace(" ", "")
    m = re.match(r"^([a-z]+\d+)_(.+)$", inp)
    if not m:
        return set()
    return {(m.group(1), t) for t in m.group(2).split("+") if t}


def conflicts(binding, xml):
    """The game actions in your own SC binds that use one of this binding's inputs: [(action, sc input)]."""
    if not xml:
        return []
    inst = sc_instances(xml)
    binds = [(a, i, _sc_parts(i)) for a, i in sc_binds(xml)]
    out = []
    for p in split(binding):
        for name in sc_names(p, inst):
            dev, tok = name.split("_", 1)
            for action, inp, parts in binds:
                hit = any(t == tok and (d == dev or (dev == "js?" and d.startswith("js"))) for d, t in parts)
                if hit and (action, inp) not in out:
                    out.append((action, inp))
    return out


# --- game controllers: HID reports -> buttons and hats -------------------------------------------
def hat_dirs(value, lo, hi):
    """A hat switch's value -> its directions ({'up'}, {'up', 'right'}, ...). Outside lo..hi = centred. Eight
    positions (0 up, 1 up-right, 2 right ...), or four (0 up, 1 right, 2 down, 3 left)."""
    n = hi - lo + 1
    i = value - lo
    if n not in (4, 8) or not 0 <= i < n:
        return set()
    if n == 4:
        return {HAT_DIRS[i]}
    return [{"up"}, {"up", "right"}, {"right"}, {"right", "down"}, {"down"}, {"down", "left"}, {"left"}, {"left", "up"}][i]


def device_key(path, paths):
    """'joy:VVVV-PPPP-n' for a device path (n: its place among sticks with the same VID and PID)."""
    m = re.search(r"VID_([0-9A-Fa-f]{4}).*?PID_([0-9A-Fa-f]{4})", path or "")
    if not m:
        return None
    vid, pid = m.group(1).upper(), m.group(2).upper()
    same = sorted(p for p in paths if re.search(r"VID_%s.*?PID_%s" % (vid, pid), p or "", re.I))
    n = same.index(path) + 1 if path in same else 1
    return "joy:%s-%s-%d" % (vid, pid, n)


if sys.platform == "win32":
    import ctypes.wintypes as wt

    _u32 = ctypes.WinDLL("user32", use_last_error=True)
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    try:
        _hid = ctypes.WinDLL("hid")
    except OSError:
        _hid = None
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                    ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                    ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]

    class RAWINPUTDEVICE(ctypes.Structure):
        _fields_ = [("usUsagePage", wt.USHORT), ("usUsage", wt.USHORT), ("dwFlags", wt.DWORD), ("hwndTarget", wt.HWND)]

    class RAWINPUTDEVICELIST(ctypes.Structure):
        _fields_ = [("hDevice", wt.HANDLE), ("dwType", wt.DWORD)]

    class HIDP_CAPS(ctypes.Structure):
        _fields_ = [("Usage", wt.USHORT), ("UsagePage", wt.USHORT), ("InputReportByteLength", wt.USHORT),
                    ("OutputReportByteLength", wt.USHORT), ("FeatureReportByteLength", wt.USHORT),
                    ("Reserved", wt.USHORT * 17), ("NumberLinkCollectionNodes", wt.USHORT),
                    ("NumberInputButtonCaps", wt.USHORT), ("NumberInputValueCaps", wt.USHORT),
                    ("NumberInputDataIndices", wt.USHORT), ("NumberOutputButtonCaps", wt.USHORT),
                    ("NumberOutputValueCaps", wt.USHORT), ("NumberOutputDataIndices", wt.USHORT),
                    ("NumberFeatureButtonCaps", wt.USHORT), ("NumberFeatureValueCaps", wt.USHORT),
                    ("NumberFeatureDataIndices", wt.USHORT)]

    _u32.DefWindowProcW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    _u32.DefWindowProcW.restype = LRESULT
    _u32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
    _u32.RegisterClassExW.restype = wt.ATOM
    _u32.CreateWindowExW.argtypes = [wt.DWORD, wt.LPCWSTR, wt.LPCWSTR, wt.DWORD, ctypes.c_int, ctypes.c_int,
                                     ctypes.c_int, ctypes.c_int, wt.HWND, wt.HMENU, wt.HINSTANCE, wt.LPVOID]
    _u32.CreateWindowExW.restype = wt.HWND
    _u32.GetMessageW.argtypes = [ctypes.POINTER(wt.MSG), wt.HWND, wt.UINT, wt.UINT]
    _u32.GetMessageW.restype = wt.BOOL
    _u32.DispatchMessageW.argtypes = [ctypes.POINTER(wt.MSG)]
    _u32.DispatchMessageW.restype = LRESULT
    _u32.TranslateMessage.argtypes = [ctypes.POINTER(wt.MSG)]
    _u32.PostMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    _u32.PostMessageW.restype = wt.BOOL
    _u32.SetTimer.argtypes = [wt.HWND, ctypes.c_size_t, wt.UINT, ctypes.c_void_p]
    _u32.SetTimer.restype = ctypes.c_size_t
    _u32.DestroyWindow.argtypes = [wt.HWND]
    _u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _u32.GetAsyncKeyState.restype = ctypes.c_short
    _u32.RegisterRawInputDevices.argtypes = [ctypes.POINTER(RAWINPUTDEVICE), wt.UINT, wt.UINT]
    _u32.RegisterRawInputDevices.restype = wt.BOOL
    _u32.GetRawInputData.argtypes = [wt.HANDLE, wt.UINT, ctypes.c_void_p, ctypes.POINTER(wt.UINT), wt.UINT]
    _u32.GetRawInputData.restype = wt.UINT
    _u32.GetRawInputDeviceInfoW.argtypes = [wt.HANDLE, wt.UINT, ctypes.c_void_p, ctypes.POINTER(wt.UINT)]
    _u32.GetRawInputDeviceInfoW.restype = wt.UINT
    _u32.GetRawInputDeviceList.argtypes = [ctypes.POINTER(RAWINPUTDEVICELIST), ctypes.POINTER(wt.UINT), wt.UINT]
    _u32.GetRawInputDeviceList.restype = wt.UINT
    _k32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
    _k32.GetModuleHandleW.restype = wt.HMODULE
    _k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, wt.LPVOID, wt.DWORD, wt.DWORD, wt.HANDLE]
    _k32.CreateFileW.restype = wt.HANDLE
    _k32.CloseHandle.argtypes = [wt.HANDLE]
    if _hid is not None:
        _hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
        _hid.HidP_GetCaps.restype = ctypes.c_long
        _hid.HidP_GetValueCaps.argtypes = [ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(wt.USHORT), ctypes.c_void_p]
        _hid.HidP_GetValueCaps.restype = ctypes.c_long
        _hid.HidP_MaxUsageListLength.argtypes = [ctypes.c_int, wt.USHORT, ctypes.c_void_p]
        _hid.HidP_MaxUsageListLength.restype = wt.ULONG
        _hid.HidP_GetUsages.argtypes = [ctypes.c_int, wt.USHORT, wt.USHORT, ctypes.POINTER(wt.USHORT),
                                        ctypes.POINTER(wt.ULONG), ctypes.c_void_p, ctypes.c_char_p, wt.ULONG]
        _hid.HidP_GetUsages.restype = ctypes.c_long
        _hid.HidP_GetUsageValue.argtypes = [ctypes.c_int, wt.USHORT, wt.USHORT, wt.USHORT, ctypes.POINTER(wt.ULONG),
                                            ctypes.c_void_p, ctypes.c_char_p, wt.ULONG]
        _hid.HidP_GetUsageValue.restype = ctypes.c_long
        _hid.HidD_GetProductString.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.ULONG]
        _hid.HidD_GetProductString.restype = wt.BOOLEAN

WM_INPUT, WM_INPUT_DEVICE_CHANGE, WM_TIMER, WM_CLOSE, WM_DESTROY = 0x00FF, 0x00FE, 0x0113, 0x0010, 0x0002
WM_APP_REG = 0x8000 + 21
RID_INPUT, RIDI_DEVICENAME, RIDI_PREPARSEDDATA = 0x10000003, 0x20000007, 0x20000005
RIM_TYPEHID = 2
RIDEV_INPUTSINK, RIDEV_REMOVE, RIDEV_DEVNOTIFY = 0x100, 0x1, 0x2000
HIDP_INPUT, HIDP_OK = 0, 0x00110000
HEADER = 24                         # RAWINPUTHEADER on 64-bit Windows
GAME_USAGES = ((0x01, 0x04), (0x01, 0x05), (0x01, 0x08))    # joystick, gamepad, multi-axis controller


class Stick:
    """One game controller seen through Raw Input: its name, and how to read buttons and hats from its reports."""

    def __init__(self, handle, path, key, name, pre, hats):
        self.handle, self.path, self.key, self.name = handle, path, key, name
        self.pre = pre                    # HID preparsed data (ctypes buffer)
        self.hats = hats                  # [(link collection, logical min, logical max)]
        self.reports = {}                 # report id -> the newest report (bytes)
        self.down = set()
        self.btn_max = _hid.HidP_MaxUsageListLength(HIDP_INPUT, 0x09, pre) if _hid is not None else 0

    def read(self):
        """The inputs down now, from the newest report of each kind."""
        if _hid is None:
            return set()
        down, buttons_seen = set(), False
        n = max(1, self.btn_max)
        for rep in list(self.reports.values()):
            usages, length = (wt.USHORT * n)(), wt.ULONG(n)
            if _hid.HidP_GetUsages(HIDP_INPUT, 0x09, 0, usages, ctypes.byref(length), self.pre, rep, len(rep)) == HIDP_OK:
                buttons_seen = True
                for i in range(length.value):
                    down.add("%s:button%d" % (self.key, usages[i]))
            for h, (link, lo, hi) in enumerate(self.hats, 1):
                val = wt.ULONG(0)
                if _hid.HidP_GetUsageValue(HIDP_INPUT, 0x01, link, 0x39, ctypes.byref(val), self.pre, rep, len(rep)) == HIDP_OK:
                    for d in hat_dirs(val.value, lo, hi):
                        down.add("%s:hat%d_%s" % (self.key, h, d))
        if not buttons_seen:
            down |= {d for d in self.down if ":button" in d}       # this report had no buttons: keep the last ones
        self.down = down
        return down


class Inputs:
    """Reads the bound inputs in a thread of its own and tells the main loop when a binding goes on or off.

    bind(name, binding) / unbind(name); learn(name, single=False) waits for what you press next (single: the first
    input only, for one direction of a hat); events() -> [("down"|"up", name) | ("learned", name, binding) |
    ("learn_failed", name, why)]."""

    def __init__(self, log):
        self.log = log
        self.bindings = {}               # name -> frozenset of inputs
        self.on = set()                  # bindings that are on now
        self.q = queue.Queue()
        self.devices = {}                # "joy:VVVV-PPPP-n" -> product name
        self.sticks = {}                 # raw input handle -> Stick
        self.learning = None             # {"name", "single", "armed", "seen", "order", "until"}
        self.hwnd = None
        self.ok = False
        self.down = set()
        self._lock = threading.Lock()
        self._registered = False
        self._thread = None
        self._scan_soon = 0.0

    # --- from the main loop
    def start(self):
        if sys.platform != "win32" or self._thread:
            return
        self._thread = threading.Thread(target=self._run, name="inputs", daemon=True)
        self._thread.start()

    def bind(self, name, binding):
        with self._lock:
            if valid(binding):
                self.bindings[name] = frozenset(split(binding))
            else:
                self.bindings.pop(name, None)
            self.on.discard(name)
        self._want_sticks()

    def learn(self, name, single=False, secs=10.0):
        with self._lock:
            self.learning = {"name": name, "single": single, "armed": False, "seen": set(), "order": [],
                             "until": time.time() + secs}
        self._want_sticks()

    def cancel_learn(self):
        with self._lock:
            self.learning = None
        self._want_sticks()

    def events(self):
        out = []
        while True:
            try:
                out.append(self.q.get_nowait())
            except queue.Empty:
                return out

    def close(self):
        if self.hwnd:
            _u32.PostMessageW(self.hwnd, WM_CLOSE, 0, 0)

    # --- the thread
    def _uses_sticks(self):
        with self._lock:
            return bool(self.learning) or any(i.startswith("joy:") for b in self.bindings.values() for i in b)

    def _want_sticks(self):
        if self.hwnd:
            _u32.PostMessageW(self.hwnd, WM_APP_REG, 0, 0)

    def _register(self, on):
        if on == self._registered:
            return
        devs = (RAWINPUTDEVICE * len(GAME_USAGES))()
        for i, (page, usage) in enumerate(GAME_USAGES):
            devs[i].usUsagePage, devs[i].usUsage = page, usage
            devs[i].dwFlags = (RIDEV_INPUTSINK | RIDEV_DEVNOTIFY) if on else RIDEV_REMOVE
            devs[i].hwndTarget = self.hwnd if on else None
        if _u32.RegisterRawInputDevices(devs, len(devs), ctypes.sizeof(RAWINPUTDEVICE)):
            self._registered = on
            if on:
                self._scan()
            else:
                self.sticks.clear()
        else:
            self.log("inputs: game controllers can't be read (error %d)" % ctypes.get_last_error())

    def _scan(self):
        """Every game controller there is now (names for the panel; how to read each one)."""
        n = wt.UINT(0)
        _u32.GetRawInputDeviceList(None, ctypes.byref(n), ctypes.sizeof(RAWINPUTDEVICELIST))
        lst = (RAWINPUTDEVICELIST * max(1, n.value))()
        got = _u32.GetRawInputDeviceList(lst, ctypes.byref(n), ctypes.sizeof(RAWINPUTDEVICELIST))
        if got == 0xFFFFFFFF:
            return
        hids = [lst[i].hDevice for i in range(got) if lst[i].dwType == RIM_TYPEHID]
        paths = {h: _dev_path(h) for h in hids}
        for h in hids:
            if h not in self.sticks:
                st = _make_stick(h, paths[h], list(paths.values()))
                if st:
                    self.sticks[h] = st
                    self.devices[st.key] = st.name
        names = ", ".join("%s (%s)" % (s.name, s.key[4:]) for s in self.sticks.values())
        self.log("inputs: game controllers: %s" % (names or "none"))

    def _run(self):
        self._proc = WNDPROC(self._wndproc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._proc
        wc.hInstance = _k32.GetModuleHandleW(None)
        wc.lpszClassName = "ShoGyHandDeckInputs"
        _u32.RegisterClassExW(ctypes.byref(wc))
        self.hwnd = _u32.CreateWindowExW(0, wc.lpszClassName, "HandDeck inputs", 0, 0, 0, 0, 0,
                                         wt.HWND(-3), None, wc.hInstance, None)       # a message-only window
        if not self.hwnd:
            self.log("inputs: no window (error %d)" % ctypes.get_last_error())
            return
        self.ok = True
        _u32.SetTimer(self.hwnd, 1, 10, None)
        self._register(self._uses_sticks())
        msg = wt.MSG()
        while _u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            _u32.TranslateMessage(ctypes.byref(msg))
            _u32.DispatchMessageW(ctypes.byref(msg))

    def _wndproc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_INPUT:
                self._on_input(lp)
            elif msg == WM_TIMER:
                self._tick()
                return 0
            elif msg == WM_APP_REG:
                self._register(self._uses_sticks())
                return 0
            elif msg == WM_INPUT_DEVICE_CHANGE:
                self._scan_soon = time.time() + 0.5
                return 0
            elif msg == WM_CLOSE:
                self._register(False)
                _u32.DestroyWindow(hwnd)
                return 0
            elif msg == WM_DESTROY:
                ctypes.windll.user32.PostQuitMessage(0)
                return 0
        except Exception as e:
            self.log("inputs: %r" % e)
        return _u32.DefWindowProcW(hwnd, msg, wp, lp)

    def _on_input(self, lp):
        size = wt.UINT(0)
        _u32.GetRawInputData(lp, RID_INPUT, None, ctypes.byref(size), HEADER)
        if size.value < HEADER + 8:
            return
        buf = ctypes.create_string_buffer(size.value)
        if _u32.GetRawInputData(lp, RID_INPUT, buf, ctypes.byref(size), HEADER) != size.value:
            return
        kind, _sz, dev = struct.unpack_from("<IIQ", buf.raw, 0)
        if kind != RIM_TYPEHID:
            return
        st = self.sticks.get(dev)
        if st is None:
            return
        each, count = struct.unpack_from("<II", buf.raw, HEADER)
        data = buf.raw[HEADER + 8:HEADER + 8 + each * count]
        for i in range(count):                    # keep only the newest report of each kind; read 100 times a second
            rep = data[i * each:(i + 1) * each]
            st.reports[rep[0] if rep else 0] = rep

    def _poll_keys(self, all_keys):
        down = set()
        with self._lock:
            want = set().union(*self.bindings.values()) if self.bindings else set()
        for name, vk in MOUSE_VK.items():
            if (all_keys or name in want) and _u32.GetAsyncKeyState(vk) & 0x8000:
                down.add(name)
        for name, k in KEYS.items():
            inp = "key:" + name
            if (all_keys or inp in want) and _u32.GetAsyncKeyState(k[0]) & 0x8000:
                down.add(inp)
        if all_keys and _u32.GetAsyncKeyState(ESCAPE) & 0x8000:
            down.add("escape")
        return down

    def _tick(self):
        if self._scan_soon and time.time() > self._scan_soon:
            self._scan_soon = 0
            if self._registered:
                old = set(self.sticks)
                self.sticks = {h: s for h, s in self.sticks.items() if _dev_path(h)}
                self._scan()
                if set(self.sticks) != old:
                    self.log("inputs: a game controller was plugged in or out")
        with self._lock:
            lrn = self.learning
        down = self._poll_keys(bool(lrn))
        for st in list(self.sticks.values()):
            down |= st.read()
        self.down = down
        self._update(down)

    def _update(self, down):
        """What is down now -> bindings on and off (or the next step of setting a key)."""
        with self._lock:
            lrn = self.learning
        if lrn:
            self._learn_step(lrn, down)
            return
        with self._lock:
            for name, need in self.bindings.items():
                on = need <= down
                if on and name not in self.on:
                    self.on.add(name)
                    self.q.put(("down", name))
                elif not on and name in self.on:
                    self.on.discard(name)
                    self.q.put(("up", name))

    def _learn_step(self, lrn, down):
        if "escape" in down:
            self._learn_end(lrn, None, "cancelled")
            return
        if time.time() > lrn["until"]:
            self._learn_end(lrn, None, "nothing pressed")
            return
        if not lrn["armed"]:                  # first everything up (the tap that started it, a held key)
            lrn["armed"] = not down
            return
        for d in sorted(down):
            if d not in lrn["order"]:
                lrn["order"].append(d)
        lrn["seen"] |= down
        if lrn["single"] and lrn["order"]:
            self._learn_end(lrn, lrn["order"][0], None)
            return
        if lrn["seen"] and not down:          # all let go: what was held together is the binding
            b = join(lrn["seen"])
            if not valid(b):
                lrn["seen"], lrn["order"] = set(), []
                self.q.put(("learn_hint", lrn["name"], "LEFT CLICK ALONE CAN'T BE USED" if b == "mouse1" else
                            "AT MOST 4 KEYS TOGETHER"))
                return
            self._learn_end(lrn, b, None)

    def _learn_end(self, lrn, binding, why):
        with self._lock:
            self.learning = None
        self.q.put(("learned", lrn["name"], binding) if binding else ("learn_failed", lrn["name"], why))
        if self.hwnd:
            self._register(self._uses_sticks())


def _dev_path(h):
    size = wt.UINT(0)
    _u32.GetRawInputDeviceInfoW(h, RIDI_DEVICENAME, None, ctypes.byref(size))
    if not size.value:
        return ""
    buf = ctypes.create_unicode_buffer(size.value + 1)
    if _u32.GetRawInputDeviceInfoW(h, RIDI_DEVICENAME, buf, ctypes.byref(size)) == 0xFFFFFFFF:
        return ""
    return buf.value


def _product(path):
    if _hid is None or not path:
        return ""
    h = _k32.CreateFileW(path, 0, 3, None, 3, 0, None)       # no access needed: only its name
    if not h or h == wt.HANDLE(-1).value:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(128)
        return buf.value.strip() if _hid.HidD_GetProductString(h, buf, ctypes.sizeof(buf)) else ""
    finally:
        _k32.CloseHandle(h)


def _make_stick(h, path, paths):
    """A Stick for a joystick, gamepad or multi-axis controller (not for other HID devices)."""
    if _hid is None:
        return None
    size = wt.UINT(0)
    _u32.GetRawInputDeviceInfoW(h, RIDI_PREPARSEDDATA, None, ctypes.byref(size))
    if not size.value:
        return None
    pre = ctypes.create_string_buffer(size.value)
    if _u32.GetRawInputDeviceInfoW(h, RIDI_PREPARSEDDATA, pre, ctypes.byref(size)) == 0xFFFFFFFF:
        return None
    caps = HIDP_CAPS()
    if _hid.HidP_GetCaps(pre, ctypes.byref(caps)) != HIDP_OK or caps.UsagePage != 0x01 or \
            caps.Usage not in (0x04, 0x05, 0x08):
        return None
    hats = []
    if caps.NumberInputValueCaps:
        n = wt.USHORT(caps.NumberInputValueCaps)
        vc = ctypes.create_string_buffer(72 * n.value)
        if _hid.HidP_GetValueCaps(HIDP_INPUT, vc, ctypes.byref(n), pre) == HIDP_OK:
            for i in range(n.value):
                page, = struct.unpack_from("<H", vc.raw, 72 * i)
                link, = struct.unpack_from("<H", vc.raw, 72 * i + 6)
                is_range = vc.raw[72 * i + 12]
                lo, hi = struct.unpack_from("<ii", vc.raw, 72 * i + 40)
                usage, = struct.unpack_from("<H", vc.raw, 72 * i + 56)
                if page == 0x01 and not is_range and usage == 0x39:
                    hats.append((link, lo, hi))
    key = device_key(path, paths)
    if not key:
        return None
    name = _product(path) or "JOYSTICK %s" % key[4:13]
    return Stick(h, path, key, name, pre, hats)
