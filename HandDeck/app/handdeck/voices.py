"""The spoken alerts ("PULL UP, PULL UP", "ALTITUDE, ALTITUDE", "GEAR GOING DOWN", "GEAR GOING UP").

Made once on your PC with Windows' own speech voice (a woman's voice when Windows has one, as in fighter jets), then
given a little cockpit-radio sound. No recording of anyone else is used or shipped. Where Windows has no voice, the
alerts keep their tones.
"""
import os
import subprocess
import sys
import tempfile
import threading
import wave

import numpy as np

LINES = {
    "v_pullup": "Pull up! Pull up!",
    "v_altitude": "Altitude! Altitude!",
    "v_gear_down": "Gear going down.",
    "v_gear_up": "Gear going up.",
}
MADE_WITH = "voices v1"      # a change here makes them again
RATE = 22050


def _read_wav(path):
    with wave.open(path, "rb") as w:
        n, ch, sw, fr = w.getnframes(), w.getnchannels(), w.getsampwidth(), w.getframerate()
        raw = w.readframes(n)
    if sw != 2:
        raise ValueError("not 16-bit")
    a = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
    if ch > 1:
        a = a.reshape(-1, ch).mean(axis=1)
    return a, fr


def radio(a, fr):
    """A cockpit-radio voice: 22 kHz, only 300-3400 Hz, a touch of drive, the silence trimmed, loud and even."""
    if fr != RATE:
        x = np.linspace(0, len(a) - 1, int(len(a) * RATE / fr))
        a = np.interp(x, np.arange(len(a)), a).astype(np.float32)
    nz = np.nonzero(np.abs(a) > 0.02)[0]
    if len(nz):
        a = a[max(0, nz[0] - int(0.02 * RATE)):nz[-1] + int(0.08 * RATE)]
    n = 1 << int(np.ceil(np.log2(max(len(a), 2))))
    f = np.fft.rfft(a, n)
    hz = np.fft.rfftfreq(n, 1.0 / RATE)
    f[(hz < 300) | (hz > 3400)] = 0
    a = np.fft.irfft(f, n)[:len(a)]
    peak = float(np.max(np.abs(a))) or 1.0
    a = np.tanh(2.2 * a / peak) / np.tanh(2.2)          # a little drive: it cuts through engine noise
    fade = int(0.005 * RATE)
    if len(a) > 2 * fade:
        a[:fade] *= np.linspace(0, 1, fade)
        a[-fade:] *= np.linspace(1, 0, fade)
    return (a * 0.85 * 32767).astype("<i2")


def _write_wav(path, samples):
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(samples.tobytes())


def duration(path):
    try:
        with wave.open(path, "rb") as w:
            return w.getnframes() / float(w.getframerate())
    except (OSError, wave.Error, EOFError):
        return 0.0


def _speak_windows(raw):
    """Windows' speech (System.Speech) says each line into a wav file. True when it worked."""
    lines = []
    for key, path in raw.items():
        lines.append("$s.SetOutputToWaveFile('%s'); $s.Speak('%s')" % (path.replace("'", "''"), LINES[key].replace("'", "''")))
    ps = ("Add-Type -AssemblyName System.Speech\n"
          "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
          "try { $s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::Female) } catch { }\n"
          "$s.Rate = 1\n$s.Volume = 100\n" + "\n".join(lines) + "\n$s.SetOutputToNull()\n$s.Dispose()\n")
    script = os.path.join(tempfile.gettempdir(), "handdeck-voices.ps1")
    with open(script, "w", encoding="utf-8") as f:
        f.write(ps)
    try:
        flags = 0x08000000 if sys.platform == "win32" else 0         # CREATE_NO_WINDOW
        r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script],
                           capture_output=True, timeout=60, creationflags=flags)
        return r.returncode == 0
    finally:
        try:
            os.remove(script)
        except OSError:
            pass


def make(folder, log, done=None):
    """Makes the voices in folder (once; in the background). done(files) is called with {name: path} of the
    voices that exist."""
    def work():
        files = {k: os.path.join(folder, k + ".wav") for k in LINES}
        mark = os.path.join(folder, "voices.txt")
        try:
            ok = os.path.exists(mark) and open(mark).read().strip() == MADE_WITH and all(os.path.exists(p) for p in files.values())
        except OSError:
            ok = False
        if not ok and sys.platform == "win32":
            raw = {k: os.path.join(tempfile.gettempdir(), "handdeck-%s-raw.wav" % k) for k in LINES}
            try:
                if _speak_windows(raw):
                    for k in LINES:
                        a, fr = _read_wav(raw[k])
                        _write_wav(files[k], radio(a, fr))
                    with open(mark, "w") as f:
                        f.write(MADE_WITH)
                    log("voices: made with Windows' speech voice (%s)" % ", ".join(LINES[k] for k in LINES))
                else:
                    log("voices: Windows' speech voice did not work; the alerts keep their tones")
            except Exception as e:
                log("voices: not made (%r); the alerts keep their tones" % e)
            finally:
                for p in raw.values():
                    try:
                        os.remove(p)
                    except OSError:
                        pass
        have = {k: p for k, p in files.items() if os.path.exists(p)}
        if done:
            done(have)
    threading.Thread(target=work, name="voices", daemon=True).start()
