"""HandDeck's own little sound mixer: several sounds at once (a voice over a beep, GEAR GOING DOWN over PULL UP).

Windows' PlaySound plays one sound at a time, so a new one cuts off the last. Here every sound is read once into
memory and HandDeck adds the ones that are playing together, a few hundredths of a second at a time, into one
stream for Windows' own wave output (winmm). Nothing is installed for it. If Windows refuses the wave output,
HandDeck falls back to one sound at a time.
"""
import ctypes
import sys
import threading
import time
import wave

import numpy as np

RATE = 22050
BLOCK = 1024              # samples per buffer (46 ms); 4 buffers = about 0.2 s from play() to the speakers
NBUF = 4
MAX_AT_ONCE = 4           # more than this: the least important one that is playing stops


def load_wav(path):
    """A wav file as float32 mono samples at RATE (any rate, 8/16-bit, mono or stereo)."""
    with wave.open(path, "rb") as w:
        n, ch, sw, fr = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(n)
    if sw == 2:
        a = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    elif sw == 1:
        a = (np.frombuffer(raw, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
    elif sw == 3:
        b = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
        a = ((b[:, 0].astype(np.int32) | (b[:, 1].astype(np.int32) << 8) | (b[:, 2].astype(np.int32) << 16))
             << 8 >> 8).astype(np.float32) / 8388608.0
    elif sw == 4:
        a = np.frombuffer(raw, dtype="<i4").astype(np.float32) / 2147483648.0
    else:
        raise ValueError("unsupported sample width %d" % sw)
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    if fr != RATE and len(a) > 1:
        x = np.linspace(0, len(a) - 1, max(1, int(len(a) * RATE / fr)))
        a = np.interp(x, np.arange(len(a)), a).astype(np.float32)
    return a.astype(np.float32)


def mix(voices, n):
    """Adds the playing sounds into n samples. voices: list of [samples, pos, gain]; their pos moves on, the ones
    that ended are removed. Returns int16 samples (soft-limited, so two loud sounds don't crackle)."""
    out = np.zeros(n, np.float32)
    for v in voices:
        a, pos, gain = v[0], v[1], v[2]
        part = a[pos:pos + n]
        out[:len(part)] += part * gain
        v[1] = pos + n
    voices[:] = [v for v in voices if v[1] < len(v[0])]     # (not list.remove: it compares the sample arrays)
    peak = float(np.max(np.abs(out))) if n else 0.0
    if peak > 0.95:
        out = np.tanh(out / peak * 1.4) / np.tanh(1.4) * 0.95
    return (out * 32767).astype("<i2")


class _WAVEFORMATEX(ctypes.Structure):
    _fields_ = [("wFormatTag", ctypes.c_ushort), ("nChannels", ctypes.c_ushort), ("nSamplesPerSec", ctypes.c_uint),
                ("nAvgBytesPerSec", ctypes.c_uint), ("nBlockAlign", ctypes.c_ushort), ("wBitsPerSample", ctypes.c_ushort),
                ("cbSize", ctypes.c_ushort)]


class _WAVEHDR(ctypes.Structure):
    _fields_ = [("lpData", ctypes.c_void_p), ("dwBufferLength", ctypes.c_uint), ("dwBytesRecorded", ctypes.c_uint),
                ("dwUser", ctypes.c_size_t), ("dwFlags", ctypes.c_uint), ("dwLoops", ctypes.c_uint),
                ("lpNext", ctypes.c_void_p), ("reserved", ctypes.c_size_t)]


WHDR_DONE = 1


class Mixer:
    """play(name) starts a sound; sounds already playing go on. The wave output is opened at the first sound and
    closed again after a few quiet seconds."""

    def __init__(self, log=None):
        self.log = log or (lambda m: None)
        self.samples = {}            # name -> float32 samples
        self.prio = {}
        self.voices = []             # [samples, pos, gain, name, prio]
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.ok = sys.platform == "win32"
        self.failed = None
        self._thread = None
        self._stop = False

    def add(self, name, path):
        try:
            self.samples[name] = load_wav(path)
            return True
        except Exception as e:
            self.log("sound %s not loaded (%r)" % (name, e))
            return False

    def length(self, name):
        a = self.samples.get(name)
        return len(a) / float(RATE) if a is not None else 0.0

    def playing(self, name=None):
        with self.lock:
            return any(v[3] == name for v in self.voices) if name else bool(self.voices)

    def play(self, name, prio=50, gain=1.0):
        a = self.samples.get(name)
        if a is None or not self.ok:
            return False
        with self.lock:
            if any(v[3] == name and v[1] < len(a) * 0.5 for v in self.voices):
                return False                       # the same sound just started: not twice on top of itself
            if len(self.voices) >= MAX_AT_ONCE:
                i = min(range(len(self.voices)), key=lambda j: self.voices[j][4])
                if self.voices[i][4] > prio:
                    return False
                del self.voices[i]
            self.voices.append([a, 0, gain, name, prio])
        if self._thread is None or not self._thread.is_alive():
            self._thread = threading.Thread(target=self._run, name="mixer", daemon=True)
            self._thread.start()
        self.wake.set()
        return True

    def close(self):
        self._stop = True
        self.wake.set()

    # --- the wave output (Windows) ---
    def _run(self):
        try:
            winmm = ctypes.WinDLL("winmm")
        except Exception as e:
            self._fail("no winmm (%r)" % e)
            return
        fmt = _WAVEFORMATEX(1, 1, RATE, RATE * 2, 2, 16, 0)
        while not self._stop:
            self.wake.wait(1.0)
            self.wake.clear()
            if not self.playing():
                continue
            h = ctypes.c_void_p()
            r = winmm.waveOutOpen(ctypes.byref(h), ctypes.c_uint(0xFFFFFFFF), ctypes.byref(fmt), 0, 0, 0)
            if r != 0:
                self._fail("waveOutOpen error %d" % r)
                return
            bufs = [(ctypes.c_short * BLOCK)() for _ in range(NBUF)]
            hdrs = [_WAVEHDR() for _ in range(NBUF)]
            for b, hd in zip(bufs, hdrs):
                hd.lpData, hd.dwBufferLength, hd.dwFlags = ctypes.cast(b, ctypes.c_void_p), BLOCK * 2, 0
                winmm.waveOutPrepareHeader(h, ctypes.byref(hd), ctypes.sizeof(hd))
                hd.dwFlags |= WHDR_DONE
            quiet_since = None
            i = 0
            while not self._stop:
                hd = hdrs[i]
                if not hd.dwFlags & WHDR_DONE:
                    time.sleep(0.005)
                    continue
                with self.lock:
                    busy = bool(self.voices)
                    data = mix(self.voices, BLOCK) if busy else None
                if not busy:
                    quiet_since = quiet_since or time.time()
                    if time.time() - quiet_since > 3.0:
                        break                      # quiet for a while: give the wave output back
                    data = np.zeros(BLOCK, "<i2")
                else:
                    quiet_since = None
                ctypes.memmove(bufs[i], data.ctypes.data, BLOCK * 2)
                hd.dwFlags &= ~WHDR_DONE
                winmm.waveOutWrite(h, ctypes.byref(hd), ctypes.sizeof(hd))
                i = (i + 1) % NBUF
            t0 = time.time()
            while not all(hd.dwFlags & WHDR_DONE for hd in hdrs) and time.time() - t0 < 1.0:
                time.sleep(0.01)
            winmm.waveOutReset(h)
            for hd in hdrs:
                winmm.waveOutUnprepareHeader(h, ctypes.byref(hd), ctypes.sizeof(hd))
            winmm.waveOutClose(h)

    def _fail(self, why):
        self.ok = False
        self.failed = why
        self.log("sounds together: not possible here (%s); one sound at a time" % why)
