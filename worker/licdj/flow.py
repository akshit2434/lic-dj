"""The shape of the whole set: which song comes next, how hard the transition into it may hit, how long it stays.

An endless set moves in waves (docs/TRANSITION-ENGINE.md, section g): build, lift, peak, release, a soft pocket, rebuild. The place in
the wave is worked out from what was actually played, so a song the user picks simply moves the wave to where that song belongs.

Three rules keep it from tiring or killing the vibe:
  - a big drop has to be earned: after one, the next transition is gentle; after several gentle ones, a big one is due
  - soft songs come together in a pocket, reached and left in steps, never as a single dip between two bangers
  - on the way down transitions are blends, not drops
"""
from __future__ import annotations

import copy
import math

from .planner import key_score, tempo_ratio

#         name        arousal  impact  seconds a song stays
WAVE = (("build",     0.80,    2.0,    (50, 62)),
        ("build",     0.86,    2.6,    (46, 58)),
        ("lift",      0.90,    3.4,    (42, 52)),
        ("peak",      0.94,    4.6,    (32, 44)),
        ("peak",      0.97,    3.4,    (30, 42)),
        ("release",   0.82,    1.8,    (46, 58)),
        ("soft",      0.62,    1.2,    (58, 74)),
        ("soft",      0.48,    1.0,    (60, 78)),
        ("rebuild",   0.76,    2.2,    (50, 62)))

# how hard a transition hits, 1 (you hardly notice it) to 5 (everything stops for it)
IMPACT = {"medley": 1.6, "dissolve": 1.0, "vocal_first": 1.8, "beat_bridge": 2.0, "loop_vocal": 2.6, "echo_cut": 2.6, "loop_tease": 3.0,
          "scratch_vocal": 3.2, "long_tease": 4.0, "word_loop": 4.0, "rewind": 4.2, "dj_solo": 4.3, "word_spiral": 4.7, "beat_melt": 4.8,
          "dive_bomb": 4.9, "crab_drop": 5.0, "fake_drop": 5.0}
BIG_HIT = 3.9
LOW, HIGH = 0.45, 0.97      # span of the wave


def heat(c):
    """How charged a song feels, 0..1 (from its mood, not its loudness: sad songs are mastered as loud as bangers)."""
    return c["mood"].get("arousal") or 0.8


class Flow:
    def __init__(self, cues, history=()):
        """history: [(slug, device it came in with or None)], oldest first."""
        self.cues, self.slugs, self.hits, self.pos = cues, [], [], None
        # the wave is relative to the library: its calmest song is the bottom, its wildest the top, whatever the genre
        raw = {s: heat(c) for s, c in cues.items()}
        lo, hi = min(raw.values()), max(raw.values())
        self.h = {s: LOW + (HIGH - LOW) * (v - lo) / (hi - lo) if hi - lo > 0.15 else v for s, v in raw.items()}
        for slug, dev in history:
            self.push(slug, dev)

    def push(self, slug, device):
        h = self.h[slug]
        n = len(WAVE)
        if self.pos is None:
            self.pos = min((k for k in range(n) if WAVE[k][0] in ("build", "rebuild", "soft", "lift")), key=lambda k: abs(WAVE[k][1] - h))
        else:   # normally one step on; further (or staying put) when the song played belongs somewhere else
            self.pos = min(((self.pos + d) % n for d in range(0, n)), key=lambda k: abs(WAVE[k][1] - h) + 0.035 * abs(((k - self.pos) % n) - 1))
        self.slugs.append(slug)
        if device:
            self.hits.append(IMPACT[device])

    def copy(self):
        f = copy.copy(self)
        f.slugs, f.hits, f.pos = list(self.slugs), list(self.hits), self.pos
        return f

    @property
    def phase(self):
        return WAVE[self.pos][0]

    def seconds(self, rng):
        return float(rng.uniform(*WAVE[self.pos][3]))

    def want(self, slug):
        """How hard the transition into `slug` should hit."""
        f = self.copy()
        f.push(slug, None)
        w = WAVE[f.pos][2]
        step = self.h[slug] - self.h[self.slugs[-1]]
        if step > 0.18:
            w = max(w, 3.4)                         # coming out of a soft pocket deserves a real lift
        if len(self.hits) >= 3 and max(self.hits[-3:]) < BIG_HIT and self.h[slug] >= 0.8:
            w = max(w, 4.4)                         # three transitions without a big moment: the floor is waiting
        if self.hits and self.hits[-1] >= BIG_HIT:
            w = min(w, 2.2)                         # let the last one breathe
        elif self.hits and self.hits[-1] >= 2.9 and w < 4:
            w -= 1.2                                # and never the same push twice running: push, ease, push
        if step < -0.1 or self.h[slug] < 0.65:
            w = min(w, 1.3)                         # never slam into a softer song
        return w

    def pick(self, rng, depth=2, exclude=()):
        """The next song: fits the wave, mixes well with this one, and leaves a good next step open."""
        best, best_s = None, -1e9
        for s in self._cands(exclude):
            sc = self._score(s) + float(rng.normal(0, 0.25))
            if depth > 1:
                f = self.copy()
                f.push(s, None)
                sc += 0.5 * max(f._score(t) for t in f._cands())
            if sc > best_s:
                best, best_s = s, sc
        return best

    def _cands(self, exclude=()):
        cur = self.slugs[-1] if self.slugs else None
        keep = min(7, len(self.cues) - 2)
        fresh = [s for s in self.cues if s not in self.slugs[-keep:] and s not in exclude]
        return fresh or [s for s in self.cues if s != cur]

    def _score(self, s):
        cb, ca = self.cues[s], self.cues[self.slugs[-1]]
        ha, hb = self.h[self.slugs[-1]], self.h[s]
        r = tempo_ratio(ca["bpm"], cb["bpm"])
        # closest step of the wave within reach: usually the next one, the one after it at a small cost
        n = len(WAVE)
        arc = min(abs(WAVE[(self.pos + d) % n][1] - hb) + 0.04 * abs(d - 1) for d in (1, 2))
        sc = -7.0 * arc
        sc += 1.3 if r <= 0.07 else 1.0 if r <= 0.13 else 0.0
        sc += 0.7 * key_score(ca["key"]["camelot"], cb["key"]["camelot"])
        sc -= 0.5 * abs((cb["mood"].get("valence") or 0.5) - (ca["mood"].get("valence") or 0.5))
        sc -= 11.0 * max(0.0, abs(hb - ha) - 0.2)                   # no big jumps in mood, either way
        if len(self.slugs) >= 2:                                    # no seesaw: soft, hard, soft
            before = ha - self.h[self.slugs[-2]]
            if before * (hb - ha) < 0 and min(abs(before), abs(hb - ha)) > 0.1:
                sc -= 1.5
        if s not in self.slugs:
            sc += min(1.5, 0.07 * len(self.slugs))                  # nothing in the library is forgotten
        else:
            sc -= 1.5 * math.exp(-(self.slugs[::-1].index(s) - 7) / 5)
        return sc
