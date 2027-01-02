"""The panel on the desktop, for playing without VR (or beside VR, on a second screen).

OVERLAY: over the game, shown and hidden with the OVERLAY KEY. WINDOW: always there, for a second screen or a touch
screen. Either way it is a Windows layered window that never takes the focus from the game, so clicking or touching
it doesn't stop your flight input. Drag its top bar to move it; the mouse wheel over it makes it bigger or smaller.
Place and size go back to config.ini through events() ("placed").

The game must run in Borderless or Windowed mode: nothing can be shown over a game in exclusive Fullscreen.
"""
import ctypes
import queue
import sys
import threading
import time

MIN_SCALE, MAX_SCALE = 0.25, 3.0

if sys.platform == "win32":
    import ctypes.wintypes as wt

    _u32 = ctypes.WinDLL("user32", use_last_error=True)
    _g32 = ctypes.WinDLL("gdi32", use_last_error=True)
    _k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    LRESULT = ctypes.c_ssize_t
    WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM)

    class WNDCLASSEXW(ctypes.Structure):
        _fields_ = [("cbSize", wt.UINT), ("style", wt.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                    ("cbWndExtra", ctypes.c_int), ("hInstance", wt.HINSTANCE), ("hIcon", wt.HICON),
                    ("hCursor", wt.HANDLE), ("hbrBackground", wt.HBRUSH), ("lpszMenuName", wt.LPCWSTR),
                    ("lpszClassName", wt.LPCWSTR), ("hIconSm", wt.HICON)]

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wt.DWORD), ("biWidth", wt.LONG), ("biHeight", wt.LONG), ("biPlanes", wt.WORD),
                    ("biBitCount", wt.WORD), ("biCompression", wt.DWORD), ("biSizeImage", wt.DWORD),
                    ("biXPelsPerMeter", wt.LONG), ("biYPelsPerMeter", wt.LONG), ("biClrUsed", wt.DWORD),
                    ("biClrImportant", wt.DWORD)]

    class BLENDFUNCTION(ctypes.Structure):
        _fields_ = [("BlendOp", ctypes.c_ubyte), ("BlendFlags", ctypes.c_ubyte), ("SourceConstantAlpha", ctypes.c_ubyte),
                    ("AlphaFormat", ctypes.c_ubyte)]

    class TRACKMOUSEEVENT(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("dwFlags", wt.DWORD), ("hwndTrack", wt.HWND), ("dwHoverTime", wt.DWORD)]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [("cbSize", wt.DWORD), ("rcMonitor", wt.RECT), ("rcWork", wt.RECT), ("dwFlags", wt.DWORD)]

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
    _u32.SendMessageW.argtypes = [wt.HWND, wt.UINT, wt.WPARAM, wt.LPARAM]
    _u32.SendMessageW.restype = LRESULT
    _u32.ShowWindow.argtypes = [wt.HWND, ctypes.c_int]
    _u32.SetWindowPos.argtypes = [wt.HWND, wt.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, wt.UINT]
    _u32.UpdateLayeredWindow.argtypes = [wt.HWND, wt.HDC, ctypes.POINTER(wt.POINT), ctypes.POINTER(wt.SIZE), wt.HDC,
                                         ctypes.POINTER(wt.POINT), wt.COLORREF, ctypes.POINTER(BLENDFUNCTION), wt.DWORD]
    _u32.UpdateLayeredWindow.restype = wt.BOOL
    _u32.GetDC.argtypes = [wt.HWND]
    _u32.GetDC.restype = wt.HDC
    _u32.ReleaseDC.argtypes = [wt.HWND, wt.HDC]
    _u32.SetCapture.argtypes = [wt.HWND]
    _u32.ReleaseCapture.argtypes = []
    _u32.GetCursorPos.argtypes = [ctypes.POINTER(wt.POINT)]
    _u32.TrackMouseEvent.argtypes = [ctypes.POINTER(TRACKMOUSEEVENT)]
    _u32.LoadCursorW.argtypes = [wt.HINSTANCE, ctypes.c_void_p]
    _u32.LoadCursorW.restype = wt.HANDLE
    _u32.SetPropW.argtypes = [wt.HWND, wt.LPCWSTR, wt.HANDLE]
    _u32.MonitorFromPoint.argtypes = [wt.POINT, wt.DWORD]
    _u32.MonitorFromPoint.restype = wt.HMONITOR
    _u32.MonitorFromRect.argtypes = [ctypes.POINTER(wt.RECT), wt.DWORD]
    _u32.MonitorFromRect.restype = wt.HMONITOR
    _u32.GetMonitorInfoW.argtypes = [wt.HMONITOR, ctypes.POINTER(MONITORINFO)]
    _u32.DestroyWindow.argtypes = [wt.HWND]
    _u32.SetTimer.argtypes = [wt.HWND, ctypes.c_size_t, wt.UINT, ctypes.c_void_p]
    _u32.SetTimer.restype = ctypes.c_size_t
    _u32.IsWindowVisible.argtypes = [wt.HWND]
    _u32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _u32.GetAsyncKeyState.restype = ctypes.c_short
    _g32.CreateCompatibleDC.argtypes = [wt.HDC]
    _g32.CreateCompatibleDC.restype = wt.HDC
    _g32.CreateDIBSection.argtypes = [wt.HDC, ctypes.c_void_p, wt.UINT, ctypes.POINTER(ctypes.c_void_p), wt.HANDLE, wt.DWORD]
    _g32.CreateDIBSection.restype = wt.HBITMAP
    _g32.SelectObject.argtypes = [wt.HDC, wt.HGDIOBJ]
    _g32.SelectObject.restype = wt.HGDIOBJ
    _g32.DeleteObject.argtypes = [wt.HGDIOBJ]
    _g32.DeleteDC.argtypes = [wt.HDC]
    _k32.GetModuleHandleW.argtypes = [wt.LPCWSTR]
    _k32.GetModuleHandleW.restype = wt.HMODULE

WM_DESTROY, WM_CLOSE, WM_MOUSEACTIVATE, WM_TIMER, WM_CAPTURECHANGED = 0x0002, 0x0010, 0x0021, 0x0113, 0x0215
WM_MOUSEMOVE, WM_LBUTTONDOWN, WM_LBUTTONUP, WM_MOUSEWHEEL, WM_MOUSELEAVE = 0x0200, 0x0201, 0x0202, 0x020A, 0x02A3
WM_DISPLAYCHANGE = 0x007E
WM_APP_PIC, WM_APP_STATE, WM_APP_DRAG = 0x8000 + 31, 0x8000 + 32, 0x8000 + 33
MA_NOACTIVATE = 3
WS_POPUP = 0x80000000
WS_EX_LAYERED, WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_TOPMOST = 0x00080000, 0x00000080, 0x08000000, 0x00000008
SW_HIDE, SW_SHOWNOACTIVATE = 0, 4
HWND_TOPMOST, HWND_NOTOPMOST = -1, -2
SWP_NOSIZE, SWP_NOMOVE, SWP_NOZORDER, SWP_NOACTIVATE = 0x0001, 0x0002, 0x0004, 0x0010
ULW_ALPHA, AC_SRC_ALPHA = 2, 1
TME_LEAVE = 2
MONITOR_DEFAULTTONULL, MONITOR_DEFAULTTOPRIMARY = 0, 1


def fit(pic_w, pic_h, work):
    """Size and place when nothing is saved yet: 42 % of the screen's height, on its right side."""
    x0, y0, x1, y1 = work
    sw, sh = x1 - x0, y1 - y0
    scale = max(MIN_SCALE, min(MAX_SCALE, 0.42 * sh / pic_h, 0.9 * sw / pic_w))
    w, h = int(round(pic_w * scale)), int(round(pic_h * scale))
    return scale, x1 - w - 32, y0 + (sh - h) // 2


def wheel_scale(scale, delta):
    """One notch of the wheel (120) = 10 % bigger or smaller."""
    return max(MIN_SCALE, min(MAX_SCALE, scale * 1.1 ** (delta / 120.0)))


class DeskPanel:
    """The desktop window. From the main loop: configure(), set_shown(), picture(), start_drag(), events(), close().
    events(): ("move" | "down" | "up", x, y) in panel picture pixels, ("leave", 0, 0), ("placed", x, y, scale)."""

    def __init__(self, log):
        self.log = log
        self.q = queue.Queue()
        self.mode, self.shown = "off", False
        self.scale, self.pos, self.opacity = 0.0, None, 1.0
        self.hwnd = None
        self.ok = False
        self._lock = threading.Lock()
        self._pic = None
        self._pic_posted = False
        self._size = (0, 0)              # window size now
        self._drag = None                # (the mouse, the panel's place, since when) while you move the panel
        self._pic_waiting = False        # a picture came while you moved it: drawn when you let go
        self._drag_moves = 0
        self._tracking = False
        self._dib = None
        self._thread = None

    @property
    def visible(self):
        return self.ok and self.mode != "off" and (self.mode == "window" or self.shown)

    # --- from the main loop
    def start(self):
        if sys.platform != "win32" or self._thread:
            return
        self._thread = threading.Thread(target=self._run, name="desktop panel", daemon=True)
        self._thread.start()
        for _ in range(100):              # the window exists within a moment (so it can be shown at once)
            if self.hwnd or not self._thread.is_alive():
                break
            time.sleep(0.01)

    def configure(self, mode, scale, x, y, opacity):
        with self._lock:
            self.mode = mode if mode in ("off", "overlay", "window") else "off"
            self.scale = scale if scale and MIN_SCALE <= scale <= MAX_SCALE else 0.0
            self.pos = (int(x), int(y)) if x is not None and y is not None and (x, y) != (-1, -1) else None
            self.opacity = max(0.2, min(1.0, opacity))
        self._post(WM_APP_STATE)

    def set_shown(self, shown):
        if bool(shown) != self.shown:
            self.shown = bool(shown)
            self._post(WM_APP_STATE)

    def picture(self, img):
        """The newest panel picture (PIL RGBA); drawn by the window's thread."""
        with self._lock:
            self._pic = img
            post = not self._pic_posted and self._drag is None    # while you move it: drawn once you let go
            self._pic_posted = self._pic_posted or post
            self._pic_waiting = self._drag is not None
        if post:
            self._post(WM_APP_PIC)

    def start_drag(self):
        self._post(WM_APP_DRAG)

    def events(self):
        out = []
        while True:
            try:
                out.append(self.q.get_nowait())
            except queue.Empty:
                return out

    def close(self):
        self._post(WM_CLOSE)

    def _post(self, msg):
        if self.hwnd:
            _u32.PostMessageW(self.hwnd, msg, 0, 0)

    # --- the window's thread
    def _run(self):
        try:
            _u32.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))     # per-monitor: real pixels everywhere
        except Exception:
            pass
        self._proc = WNDPROC(self._wndproc)
        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._proc
        wc.hInstance = _k32.GetModuleHandleW(None)
        wc.hCursor = _u32.LoadCursorW(None, ctypes.c_void_p(32512))     # the arrow
        wc.lpszClassName = "ShoGyHandDeckDesktop"
        _u32.RegisterClassExW(ctypes.byref(wc))
        hwnd = _u32.CreateWindowExW(WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE, wc.lpszClassName, "HandDeck",
                                    WS_POPUP, 0, 0, 1, 1, None, None, wc.hInstance, None)
        if not hwnd:
            self.log("desktop panel: no window (error %d)" % ctypes.get_last_error())
            return
        _u32.SetPropW(hwnd, "MicrosoftTabletPenServiceProperty", wt.HANDLE(1))   # touch: no press-and-hold right click
        self._screen = _u32.GetDC(None)
        self._mem = _g32.CreateCompatibleDC(self._screen)
        self.hwnd = hwnd
        self.ok = True
        _u32.SetTimer(hwnd, 1, 2000, None)
        msg = wt.MSG()
        while _u32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            _u32.TranslateMessage(ctypes.byref(msg))
            _u32.DispatchMessageW(ctypes.byref(msg))

    def _work_area(self, pt=None):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        mon = _u32.MonitorFromPoint(pt or wt.POINT(0, 0), MONITOR_DEFAULTTOPRIMARY)
        if not _u32.GetMonitorInfoW(mon, ctypes.byref(mi)):
            return (0, 0, 1920, 1040)
        r = mi.rcWork
        return (r.left, r.top, r.right, r.bottom)

    def _on_screen(self, x, y, w, h):
        r = wt.RECT(x + 40, y + 20, x + w - 40, y + min(h, 60))      # its top bar must be on some screen
        return bool(_u32.MonitorFromRect(ctypes.byref(r), MONITOR_DEFAULTTONULL))

    def _draw(self):
        with self._lock:
            img, self._pic_posted = self._pic, False
            scale, pos = self.scale, self.pos
        if img is None:
            return
        pw, ph = img.size
        if not scale:
            scale, x, y = fit(pw, ph, self._work_area())
            with self._lock:
                self.scale, self.pos = scale, (x, y)
            pos = (x, y)
            self.q.put(("placed", x, y, scale))
        w, h = max(1, int(round(pw * scale))), max(1, int(round(ph * scale)))
        if pos is None or not self._on_screen(pos[0], pos[1], w, h):
            _s, x, y = fit(pw, ph, self._work_area())
            pos = (x, y)
            with self._lock:
                self.pos = pos
            self.q.put(("placed", x, y, scale))
        from PIL import Image
        pic = img if (w, h) == (pw, ph) else img.resize((w, h), Image.LANCZOS if scale < 1 else Image.BILINEAR)
        data = pic.convert("RGBa").tobytes("raw", "BGRa")        # premultiplied, as layered windows want it
        if self._dib is None or self._size != (w, h):
            bmi = BITMAPINFOHEADER()
            bmi.biSize, bmi.biWidth, bmi.biHeight = ctypes.sizeof(BITMAPINFOHEADER), w, -h      # top-down
            bmi.biPlanes, bmi.biBitCount = 1, 32
            bits = ctypes.c_void_p()
            dib = _g32.CreateDIBSection(self._mem, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
            if not dib:
                self.log("desktop panel: no picture memory (%dx%d)" % (w, h))
                return
            old = _g32.SelectObject(self._mem, dib)
            if self._dib is not None:
                _g32.DeleteObject(self._dib[0])
            elif old:
                self._first_obj = old
            self._dib, self._size = (dib, bits), (w, h)
        ctypes.memmove(self._dib[1], data, len(data))
        self._push(pos)

    def _push(self, pos):
        w, h = self._size
        if not w:
            return False
        blend = BLENDFUNCTION(0, 0, int(round(255 * self.opacity)), AC_SRC_ALPHA)
        ok = _u32.UpdateLayeredWindow(self.hwnd, self._screen, ctypes.byref(wt.POINT(*pos)), ctypes.byref(wt.SIZE(w, h)),
                                      self._mem, ctypes.byref(wt.POINT(0, 0)), 0, ctypes.byref(blend), ULW_ALPHA)
        if not ok and not getattr(self, "_said_ulw", False):
            self._said_ulw = True
            self.log("desktop panel: Windows refused the picture (error %d)" % ctypes.get_last_error())
        return ok

    def _state(self):
        with self._lock:
            mode, vis = self.mode, self.visible
        top = HWND_TOPMOST if mode == "overlay" else HWND_NOTOPMOST
        _u32.SetWindowPos(self.hwnd, top, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
        if vis:
            if self._pic is not None:
                self._draw()                     # the newest picture, at the size and place set now
            _u32.ShowWindow(self.hwnd, SW_SHOWNOACTIVATE)
        else:
            _u32.ShowWindow(self.hwnd, SW_HIDE)
            self._drag = None

    def _drag_done(self):
        """You let go of the panel: its place is kept, and a picture that came meanwhile is drawn now."""
        took = time.time() - self._drag[2]
        self._drag = None
        self.q.put(("placed", self.pos[0], self.pos[1], self.scale))
        if took > 0.4:                      # how smoothly it went (Šogi, 1.0.4-test.8: "as if it weighed 50 kg")
            self.log("desktop panel: moved in %.1f s (%d mouse steps)" % (took, self._drag_moves))
        with self._lock:
            waiting, self._pic_waiting = self._pic_waiting, False
        if waiting and self._pic is not None:
            self._draw()
        else:
            self._push(self.pos)

    @property
    def dragging(self):
        return self._drag is not None

    def _xy(self, lp):
        x = ctypes.c_short(lp & 0xFFFF).value
        y = ctypes.c_short((lp >> 16) & 0xFFFF).value
        s = self.scale or 1.0
        return x / s, y / s

    def _wndproc(self, hwnd, msg, wp, lp):
        try:
            if msg == WM_MOUSEACTIVATE:
                return MA_NOACTIVATE                 # a click never takes the focus from the game
            if msg == WM_MOUSEMOVE:
                if not self._tracking:
                    tme = TRACKMOUSEEVENT(ctypes.sizeof(TRACKMOUSEEVENT), TME_LEAVE, hwnd, 0)
                    self._tracking = bool(_u32.TrackMouseEvent(ctypes.byref(tme)))
                if self._drag:                  # only the window moves: its picture isn't blended again for each step
                    cur = wt.POINT()
                    _u32.GetCursorPos(ctypes.byref(cur))
                    (cx, cy), (wx, wy) = self._drag[:2]
                    self.pos = (wx + cur.x - cx, wy + cur.y - cy)
                    _u32.SetWindowPos(hwnd, None, self.pos[0], self.pos[1], 0, 0,
                                      SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE)
                    self._drag_moves += 1
                    return 0
                x, y = self._xy(lp)
                self.q.put(("move", x, y))
                return 0
            if msg == WM_LBUTTONDOWN:
                _u32.SetCapture(hwnd)
                x, y = self._xy(lp)
                self.q.put(("down", x, y))
                return 0
            if msg == WM_LBUTTONUP:
                _u32.ReleaseCapture()
                x, y = self._xy(lp)
                if self._drag:
                    self._drag_done()
                self.q.put(("up", x, y))
                return 0
            if msg == WM_CAPTURECHANGED:
                if self._drag:
                    self._drag_done()
                return 0
            if msg == WM_MOUSELEAVE:
                self._tracking = False
                self.q.put(("leave", 0, 0))
                return 0
            if msg == WM_MOUSEWHEEL and self.pos and self._pic is not None:
                delta = ctypes.c_short((wp >> 16) & 0xFFFF).value
                cur = wt.POINT()
                _u32.GetCursorPos(ctypes.byref(cur))
                old, new = self.scale, wheel_scale(self.scale, delta)
                if new != old:                       # the point under the mouse stays where it is
                    k = new / old
                    with self._lock:
                        self.scale = new
                        self.pos = (int(round(cur.x - (cur.x - self.pos[0]) * k)), int(round(cur.y - (cur.y - self.pos[1]) * k)))
                    self._draw()
                    self.q.put(("placed", self.pos[0], self.pos[1], self.scale))
                return 0
            if msg == WM_APP_PIC:
                if self.visible or self._dib is None:
                    self._draw()
                else:
                    with self._lock:
                        self._pic_posted = False
                return 0
            if msg == WM_APP_STATE:
                self._state()
                return 0
            if msg == WM_APP_DRAG:
                if self.pos and _u32.GetAsyncKeyState(0x01) & 0x8000:     # the left button is still down
                    cur = wt.POINT()
                    _u32.GetCursorPos(ctypes.byref(cur))
                    self._drag = ((cur.x, cur.y), self.pos, time.time())
                    self._drag_moves = 0
                return 0
            if msg == WM_TIMER:
                if self.mode == "overlay" and self.visible:     # stay over the game (a game can push itself up)
                    _u32.SetWindowPos(hwnd, HWND_TOPMOST, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
                return 0
            if msg == WM_DISPLAYCHANGE:
                self._pic_posted = True
                _u32.PostMessageW(hwnd, WM_APP_PIC, 0, 0)
            if msg == WM_CLOSE:
                _u32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                if self._dib is not None:
                    _g32.DeleteObject(self._dib[0])
                _g32.DeleteDC(self._mem)
                _u32.ReleaseDC(None, self._screen)
                self.ok = False
                ctypes.windll.user32.PostQuitMessage(0)
                return 0
        except Exception as e:
            self.log("desktop panel: %r" % e)
        return _u32.DefWindowProcW(hwnd, msg, wp, lp)
