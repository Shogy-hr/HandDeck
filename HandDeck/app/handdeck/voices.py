"""The spoken alerts ("PULL UP, PULL UP", "ALTITUDE, ALTITUDE", "GEAR GOING DOWN", "MISSILE, MISSILE" ...).

Made once on your PC with Windows' own speech voice (VOICE in SET: FEMALE, as in fighter jets, or MALE), then
given a little cockpit-radio sound (RADIO EFFECT). No recording of anyone else is used or shipped. Your own voices:
a folder in HandDeck\\voices with a wav file for each line (see VOICES_README); a line without a file keeps the
Windows voice. Where Windows has no voice, the alerts keep their tones.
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
    "v_missile": "Missile! Missile!",
    "v_eject": "Hull critical. Eject! Eject!",
    "v_hull": "Hull damage.",
    "v_health": "Health low.",
    "v_oxygen": "Oxygen low.",
    "v_fuel": "Bingo fuel.",
    "v_overheat": "Overheat.",
    "v_qt_ready": "Quantum ready.",
    "v_decoupled": "Decoupled.",
    "v_coupled": "Coupled.",
    "v_blueprint": "Blueprint received.",
    "v_shield_front": "Shields front.",
    "v_shield_rear": "Shields rear.",
    "v_shield_left": "Shields left.",
    "v_shield_right": "Shields right.",
    "v_sound_check": "HandDeck sound check.",     # TEST in Customize HandDeck > Settings > Voice & sound
}
MADE_WITH = "voices v2"      # a change here makes them again
GENDERS = ("female", "male")
VOICES_README = """HandDeck - your own voices
==========================

Make a folder here for each voice (for example voices\\Sam), put the wav files in it and restart HandDeck.
SET > VOICE then offers the folder's name (after FEMALE and MALE).

One file per line, named exactly like this (a line without a file keeps Windows' voice):
%s

The files: WAV, 16-bit PCM (8, 24 or 32-bit also work), mono or stereo, 22050 to 48000 Hz. Each at most 3 seconds,
starting right away (no silence at the start). Say each line once, clearly; HandDeck repeats PULL UP and ALTITUDE
itself while they last. RADIO EFFECT ON gives them the same cockpit-radio sound as the Windows voices; OFF keeps
your recording as it is (only made louder and trimmed). MP3 is not read (save as WAV).
Only use a voice you have the right to use (your own, or a friend's who agrees).
"""


def readme_text():
    return VOICES_README % "\n".join("  %-20s  %s" % (k + ".wav", v) for k, v in LINES.items())


def packs(home):
    """The names of your own voice folders in HandDeck\\voices (those with at least one known wav file)."""
    root = os.path.join(home, "voices")
    out = []
    try:
        for n in sorted(os.listdir(root)):
            d = os.path.join(root, n)
            if os.path.isdir(d) and any(os.path.exists(os.path.join(d, k + ".wav")) for k in LINES):
                out.append(n)
    except OSError:
        pass
    return out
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


def plain(a, fr):
    """No radio sound: the recording at 22 kHz, trimmed and made loud."""
    if fr != RATE:
        x = np.linspace(0, len(a) - 1, int(len(a) * RATE / fr))
        a = np.interp(x, np.arange(len(a)), a).astype(np.float32)
    nz = np.nonzero(np.abs(a) > 0.02)[0]
    if len(nz):
        a = a[max(0, nz[0] - int(0.02 * RATE)):nz[-1] + int(0.08 * RATE)]
    peak = float(np.max(np.abs(a))) if len(a) else 0.0
    return ((a / peak if peak > 0 else a) * 0.9 * 32767).astype("<i2")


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


def _speak_windows(raw, gender="female"):
    """Windows' speech (System.Speech) says each line into a wav file. (True when it worked, the voice's name)."""
    lines = []
    for key, path in raw.items():
        lines.append("$s.SetOutputToWaveFile('%s'); $s.Speak('%s')" % (path.replace("'", "''"), LINES[key].replace("'", "''")))
    g = "Male" if gender == "male" else "Female"
    ps = ("Add-Type -AssemblyName System.Speech\n"
          "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer\n"
          "try { $s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::%s) } catch { }\n"
          "Write-Output ('VOICE=' + $s.Voice.Name + '|' + $s.Voice.Gender)\n"
          "$s.Rate = 1\n$s.Volume = 100\n" % g + "\n".join(lines) + "\n$s.SetOutputToNull()\n$s.Dispose()\n")
    script = os.path.join(tempfile.gettempdir(), "handdeck-voices.ps1")
    with open(script, "w", encoding="utf-8") as f:
        f.write(ps)
    try:
        flags = 0x08000000 if sys.platform == "win32" else 0         # CREATE_NO_WINDOW
        r = subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", script],
                           capture_output=True, timeout=120, creationflags=flags)
        out = r.stdout.decode("utf-8", "replace")
        name = out.split("VOICE=", 1)[1].splitlines()[0].strip() if "VOICE=" in out else "?"
        return r.returncode == 0, name
    finally:
        try:
            os.remove(script)
        except OSError:
            pass


def make(folder, log, done=None, gender="female", pack=None, home=None, radio_fx=True):
    """Makes the voices (once; in the background) and calls done({name: path}) with the voices that exist.
    gender: Windows' FEMALE or MALE voice. pack: one of your own folders in home\\voices; its wav files take the place
    of the Windows voice line by line. radio_fx: the cockpit-radio sound (False: as recorded, only louder)."""
    def work():
        gender_ = gender if gender in GENDERS else "female"
        fx = "radio" if radio_fx else "plain"
        out_dir = os.path.join(folder, "voices_%s_%s" % (gender_, fx))
        os.makedirs(out_dir, exist_ok=True)
        files = {k: os.path.join(out_dir, k + ".wav") for k in LINES}
        mark = os.path.join(out_dir, "voices.txt")
        want = "%s %s %s" % (MADE_WITH, gender_, fx)
        try:
            ok = os.path.exists(mark) and open(mark).read().strip() == want and all(os.path.exists(p) for p in files.values())
        except OSError:
            ok = False
        if not ok and sys.platform == "win32":
            raw = {k: os.path.join(tempfile.gettempdir(), "handdeck-%s-raw.wav" % k) for k in LINES}
            try:
                worked, name = _speak_windows(raw, gender_)
                if worked:
                    for k in LINES:
                        a, fr = _read_wav(raw[k])
                        _write_wav(files[k], radio(a, fr) if radio_fx else plain(a, fr))
                    with open(mark, "w") as f:
                        f.write(want)
                    log("voices: made with Windows' speech voice %s (asked for %s, %s)" % (name, gender_.upper(),
                                                                                              "radio effect" if radio_fx else "no radio effect"))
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
        if pack and home:                          # your own voice: its files take the place of the Windows lines
            src = os.path.join(home, "voices", pack)
            dst = os.path.join(folder, "voices_own_%s" % fx)
            os.makedirs(dst, exist_ok=True)
            used = []
            for k in LINES:
                p = os.path.join(src, k + ".wav")
                if not os.path.exists(p):
                    continue
                try:
                    a, fr = _read_any(p)
                    q = os.path.join(dst, k + ".wav")
                    _write_wav(q, radio(a, fr) if radio_fx else plain(a, fr))
                    have[k] = q
                    used.append(k)
                except Exception as e:
                    log("voices: %s from your voice %s not read (%r)" % (k, pack, e))
            log("voices: your voice %s for %d of %d lines" % (pack, len(used), len(LINES)))
        if done:
            done(have)
    threading.Thread(target=work, name="voices", daemon=True).start()


def _read_any(path):
    """A wav file of yours (8/16/24/32-bit, mono or stereo, any rate) as float samples and its rate."""
    from handdeck import mixer
    a = mixer.load_wav(path)            # at the mixer's rate
    if len(a) > 3.5 * mixer.RATE:
        a = a[:int(3.5 * mixer.RATE)]
    return a, mixer.RATE
