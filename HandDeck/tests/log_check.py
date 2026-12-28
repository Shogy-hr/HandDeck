"""Reads a HandDeck_log.txt and reports what happened in a session (a tool for looking at testers' logs; it is not
part of HandDeck itself).

    python tests/log_check.py HandDeck_log.txt            the last session
    python tests/log_check.py HandDeck_log.txt --all      every session in the file

What it looks for: SteamVR's laser switching on and off (and how often within 2 s), Quest hands taken for
controllers and back (and for how long), finger data coming in, presses and what the game answered, refusals and
errors, the self-check, black box files, settings changed.
"""
import re
import sys
from collections import Counter, defaultdict


def _secs(ts):
    h, m, s = ts.split(":")
    return int(h) * 3600 + int(m) * 60 + int(s)


def sessions(lines):
    out, cur = [], None
    for ln in lines:
        if "=== HandDeck start ===" in ln:
            cur = [ln]
            out.append(cur)
        elif cur is not None:
            cur.append(ln)
    return out


def report(sess):
    head = sess[0]
    ver = re.search(r"version (\S+)", head)
    t0 = sess[0][:8]
    t1 = next((ln[:8] for ln in reversed(sess) if re.match(r"\d\d:\d\d:\d\d ", ln)), t0)
    r = ["HandDeck %s, %s to %s (%d lines)" % (ver.group(1) if ver else "?", t0, t1, len(sess))]
    # SteamVR's laser
    flips = [_secs(ln[:8]) for ln in sess if "SteamVR laser on the panel: o" in ln]
    worst = 0
    for i in range(len(flips)):
        j = i
        while j < len(flips) and flips[j] - flips[i] <= 2:
            j += 1
        worst = max(worst, j - i)
    r.append("SteamVR laser: %d switches, at most %d within 2 s%s" % (
        len(flips), worst, "  <-- BLINKING" if worst >= 5 else ""))
    near = [ln for ln in sess if "Quest" in ln and "at the panel" in ln]
    if near:
        r.append("Quest hand at the panel: %d times" % len(near))
    # Quest: hand or controller
    eps, cur = [], {}
    for ln in sess:
        m = re.match(r"(\d\d:\d\d:\d\d) (left|right) hand: Quest (hand tracking: works as a bare hand|controller in "
                     r"your hand: works as a controller)(?: \((.*)\))?", ln)
        if not m:
            continue
        t, side, what, why = _secs(m.group(1)), m.group(2), m.group(3), m.group(4) or ""
        if "controller" in what:
            cur[side] = (t, m.group(1), why)
        elif side in cur:
            s0, ts, w0 = cur.pop(side)
            eps.append((side, ts, t - s0, w0, why))
    for side, (s0, ts, w0) in cur.items():
        eps.append((side, ts, None, w0, "still a controller at the end"))
    if eps:
        r.append("Quest controller episodes:")
        for side, ts, dur, w0, why in eps:
            r.append("  %s %s: %s (%s) -> %s" % (ts, side, "%d s" % dur if dur is not None else "open", w0[:60], why[:50]))
    # finger data
    fd = [ln for ln in sess if "finger data in the last 30 s" in ln]
    lows = []
    for ln in fd:
        for side, pct in re.findall(r"(left|right) (\d+)%", ln):
            if int(pct) < 80:
                lows.append("%s %s %s%%" % (ln[:8], side, pct))
    r.append("finger data: %d reports, %d under 80%%%s" % (len(fd), len(lows), (": " + ", ".join(lows[:8])) if lows else ""))
    # presses and the game's answers
    presses = Counter(re.sub(r"^\d\d:\d\d:\d\d press: ", "", ln).strip() for ln in sess if " press: " in ln)
    answers = Counter(re.search(r"-> (\S+)", ln).group(1) for ln in sess if re.search(r" action \S+ -> \S+", ln))
    if presses:
        r.append("presses: %d (%s)" % (sum(presses.values()), ", ".join("%s x%d" % kv for kv in presses.most_common(10))))
    if answers:
        r.append("the game answered: %s" % ", ".join("%s x%d" % kv for kv in answers.most_common()))
    # problems
    probs = defaultdict(list)
    for ln in sess:
        low = ln.lower()
        if any(k in low for k in ("requestfailed", "can't", "refused", "traceback", "error", "exception", "failed")):
            if "self-check" in low and "failed" not in low:
                continue
            probs[re.sub(r"^\d\d:\d\d:\d\d ", "", ln).strip()[:110]].append(ln[:8])
    if probs:
        r.append("refusals and errors:")
        for msg, ts in sorted(probs.items(), key=lambda kv: kv[1][0]):
            r.append("  %s%s  %s" % (ts[0], " (x%d)" % len(ts) if len(ts) > 1 else "", msg))
    for ln in sess:
        if "self-check:" in ln or "black box:" in ln:
            r.append(ln.strip())
    sets = [re.sub(r"^\d\d:\d\d:\d\d setting: ", "", ln).strip() for ln in sess if " setting: " in ln]
    if sets:
        last = {}
        for sx in sets:
            k, _, v = sx.partition(" = ")
            last[k] = v
        r.append("settings changed (last value): %s" % ", ".join("%s = %s" % kv for kv in last.items()))
    return "\n".join(r)


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 2
    lines = open(argv[1], encoding="utf-8", errors="replace").read().splitlines()
    ss = sessions(lines)
    if not ss:
        print("no HandDeck session in this file")
        return 1
    for s in (ss if "--all" in argv else ss[-1:]):
        print(report(s))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
