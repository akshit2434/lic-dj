"""Reading a song like a DJ: where a line starts, which bars loop well, which word is worth repeating."""
from __future__ import annotations

import numpy as np
from pedalboard import Pedalboard, Reverb

from ..paths import SR
from ..song import Song

TONICS = {n: i for i, ns in enumerate(("C", "C# Db", "D", "D# Eb", "E", "F", "F# Gb", "G", "G# Ab", "A", "A# Bb", "B")) for n in ns.split()}


def tonic_hz(c, lo=261.6):
    """The song's home note in the octave starting at lo (a C)."""
    return lo * 2 ** (TONICS.get(c["key"]["tonic"].replace("♯", "#").replace("♭", "b"), 0) / 12)


def B(bar, beat=0):
    return bar * 4 + beat


def bar_s(c, n):
    return n * 240 / c["bpm"]


def phrase_at(c, bar):
    for p in c["phrases"]:
        if p["startBar"] <= bar < p["endBar"]:
            return p
    return c["phrases"][-1]


def is_hit(p):
    """A section worth building up to: a chorus or drop that is actually loud (some are labelled so but are nearly empty)."""
    return p["label"] in ("chorus", "drop") and p["energy"] >= 0.5


def lead_in(c, pay):
    """How many bars before the hit a hard cut should come in: the build in front of it, 4 to 8 bars."""
    if pay < 4:
        return pay
    p = phrase_at(c, pay - 1)
    return min(8, max(4, pay - p["startBar"]), pay)


def punjabi(c):
    labs = " ".join((c["mood"].get("labels") or []) + [c["mood"].get("summary") or ""]).lower()
    return any(k in labs for k in ("bhangra", "punjabi", "dhol"))


def lines_ok(song):
    return [l for l in song.lines if l.get("words") and l.get("ok", True)]


def line_head(song, b_lo, b_hi):
    """First trusted lyric line that STARTS inside source bars [b_lo, b_hi) (a beat of pickup allowed)."""
    bars = song.a["bars"]
    if b_lo < 0 or b_hi > len(bars):
        return None
    beat = 60 / song.a["tempo"]["bpm"]
    t_lo, t_hi = bars[b_lo]["start"] - 0.5 * beat, bars[min(b_hi, len(bars) - 1)]["start"] - 0.25 * beat
    for ln in lines_ok(song):
        if t_lo <= ln["start"] < t_hi:
            return ln
    return None


def instr_ok(song, bar):
    bars = song.a["bars"]
    return 0 <= bar < len(bars) and bars[bar].get("vocalRatio", 0) < 0.95


_DRUMS = {}


def drums_at(c, b0, b1, song=None):
    """Weakest bar's drum level in [b0, b1), relative to the song's typical drum bar (1.0 = normal groove)."""
    slug = c["slug"]
    if slug not in _DRUMS:
        sg = song or Song(slug)
        d = sg.audio(["drums"]).mean(1)
        rms = np.array([np.sqrt(np.mean(d[int(b["start"] * SR): int(b["end"] * SR)] ** 2) + 1e-12) for b in sg.a["bars"]])
        _DRUMS[slug] = rms / np.median(rms)
    r = _DRUMS[slug][max(0, b0): max(b0 + 1, b1)]
    return float(r.min()) if len(r) else 0.0


_HOLES = {}


def holes(song, bar, n_bars, stems=None):
    """Longest stretch (seconds) of near-silence in these stems over [bar, bar + n_bars): songs stop for a breath more often than you'd think,
    which is fine once but becomes a hole in the mix when that bar is looped or stripped further."""
    key = (song.slug, bar, n_bars, tuple(stems or ()))
    if key not in _HOLES:
        bars = song.a["bars"]
        if bar < 0 or bar + n_bars > len(bars):
            return 99.0
        full = song.audio(None)
        h = int(0.02 * SR)
        lv = lambda y: np.sqrt((y[: len(y) // h * h].reshape(-1, h * 2) ** 2).mean(1))
        ref = np.median(lv(full[int(bars[max(0, bar - 8)]["start"] * SR): int(bars[bar + n_bars - 1]["end"] * SR)]))
        x = lv(song.audio(stems)[int(bars[bar]["start"] * SR): int(bars[bar + n_bars - 1]["end"] * SR)])
        run = best = 0
        for q in x < ref * 0.12:        # about 18 dB under the groove
            run = run + 1 if q else 0
            best = max(best, run)
        _HOLES[key] = best * 0.02
    return _HOLES[key]


_LOOPS = {}


def best_loop(song, bar, stems=None, back=12, ahead=0):
    """The 2 bars around source bar `bar` that loop best: full sound, no hole (least of all in the last beat), and the song's own
    next bar resembles the loop's first one, so the jump back is not noticed. Recent bars win ties."""
    key = (song.slug, bar, tuple(stems or ()), back, ahead)
    if key in _LOOPS:
        return _LOOPS[key]
    bars, y = song.a["bars"], song.audio(stems)
    lo, hi = max(0, bar - back), min(bar + ahead, len(bars) - 3)

    def env(b0, n, cells):          # level of `cells` equal slices over n bars
        a, z = int(bars[b0]["start"] * SR), int(bars[b0 + n - 1]["end"] * SR)
        e = np.interp(np.linspace(0, 1, cells * 64), np.linspace(0, 1, z - a), (y[a:z] ** 2).mean(1))
        return 10 * np.log10(e.reshape(cells, 64).mean(1) + 1e-7)

    def quiet(b):                   # share of the loop that is (nearly) nothing: what makes a loop sound like it stops and starts
        a, z = int(bars[b]["start"] * SR), int(bars[b + 1]["end"] * SR)
        h = int(0.02 * SR)
        x = 10 * np.log10((y[a: a + (z - a) // h * h].reshape(-1, h * 2) ** 2).mean(1) + 1e-9)
        return float(np.mean(x < np.percentile(x, 80) - 14))

    ref = np.percentile([np.mean(env(b, 1, 8)) for b in range(max(0, lo - 8), hi + 2)], 75)
    best, best_s = min(bar, max(hi, 0)), 1e9
    for b in range(lo, hi + 1):
        e = env(b, 2, 16)           # eighth notes
        thin = max(0.0, ref - np.mean(e))
        tail = max(0.0, max(np.mean(e) - np.mean(e[14:]), np.mean(e[8:]) - np.mean(e[14:])) - 2)
        seam = np.mean(np.abs(env(b + 2, 1, 16) - env(b, 1, 16)))
        s = 40 * max(0.0, holes(song, b, 2, stems) - 0.06) + 25 * quiet(b) + thin + tail + 0.5 * seam + 0.15 * abs(bar - b) + (1.0 if (bar - b) % 2 else 0)
        if s < best_s:
            best, best_s = b, s
    _LOOPS[key] = best
    return best


def hook_line(c, b0, b1):
    cands = [l for l in c["loops"] if b0 <= l["bar"] < b1]
    cands.sort(key=lambda l: (not l["hook"], -l["bar"]))
    return cands[0] if cands else None


def full_beat(song, bar, stems=None, back=3):
    """Index of the beat near the end of source bar `bar` that stays loud all the way through: rolls and risers repeat one beat dozens
    of times, so a beat that is a hit followed by nothing turns into a stutter of silences."""
    y, k1 = song.audio(stems), song.beat_index(song.a["bars"][min(bar, len(song.a["bars"]) - 1)]["start"]) + 4
    best, best_s = max(0, k1 - 4), -1e9
    h = int(0.02 * SR)
    for k in range(max(0, k1 - 4 * (back + 1)), min(k1, len(song.beats) - 1)):
        s = y[int(song.beats[k] * SR): int(song.beats[k + 1] * SR)]
        x = 10 * np.log10((s[: len(s) // h * h].reshape(-1, h * 2) ** 2).mean(1) + 1e-9)
        sc = np.percentile(x, 15) + 0.5 * x.max() + (1.5 if (k1 - k) % 4 == 0 else 0)      # a downbeat if it is about as good
        if sc > best_s:
            best, best_s = k, sc
    return best


def glue():
    """A little room sound: fills the cracks between drum hits and carries each pass of a loop into the next."""
    return Pedalboard([Reverb(room_size=0.45, damping=0.4, wet_level=0.16, dry_level=0.92)])


def strong_word(song, ln):
    """The word of this line worth repeating: long enough to be understood, sung loud, and as late in the line as possible."""
    v = song.audio(["vocals"])
    best, best_s = ln["words"][0], -1e9
    for k, w in enumerate(ln["words"]):
        d = w["end"] - w["start"]
        y = v[int(w["start"] * SR): int(max(w["end"], w["start"] + 0.2) * SR)]
        s = min(d, 0.7) * 3 + 0.12 * min(len(w["roman"]), 7) + 0.25 * 20 * np.log10(np.sqrt(np.mean(y ** 2)) + 1e-5) / 6 + 0.1 * k
        if s > best_s:
            best, best_s = w, s
    return best


def sung(song, b0, b1):
    """Share of bars in [b0, b1) with someone singing."""
    bars = song.a["bars"][max(0, b0): max(0, b1)]
    return float(np.mean([b.get("vocalRatio", 0) > 0.35 for b in bars])) if bars else 0.0


def medley_bars(song, pay, longest=24):
    """How many bars before its landing B's voice can ride on A's music: it has to start on the head of a line and keep singing."""
    for v in (24, 16, 12, 8):
        if v > longest or pay < v or sung(song, pay - v, pay) < 0.65:
            continue
        ln = line_head(song, pay - v, pay - v + 3)
        if ln is not None and ln["start"] > song.a["bars"][pay - v]["start"] - 0.08:     # no pick-up cut off
            return v
    return 0


def first_hook(c):
    hs = [l for l in c["loops"] if l["hook"]] or c["loops"]
    return hs[0] if hs else None
