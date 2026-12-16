"""The mix buffer. Core idea: a piece of a song is defined by its own detected beats and warped so that each of them lands exactly on a beat of
the master grid. That keeps songs locked together even when their tempo wobbles, and tempo ramps come for free.
"""
from __future__ import annotations

import os
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field

import numpy as np
import pyrubberband as prb

from .audio.dsp import apply_fx, eq_cut_lows, fade, fx_tail_seconds, sweep_filter, warp
from .grid import Grid
from .paths import SR
from .song import Song

POOL = ThreadPoolExecutor(max(2, min(8, (os.cpu_count() or 4) - 1)), thread_name_prefix="stretch")


@dataclass
class Mix:
    seconds: float
    buf: np.ndarray = None
    events: list = field(default_factory=list)
    lyrics: list = field(default_factory=list)
    gaps: list = field(default_factory=list)   # (t0, t1) silences cut into the bed at master time (drop gaps)
    pending: list = field(default_factory=list)   # (future, t, gain) placements still being stretched
    thins: list = field(default_factory=list)  # (t0, t1, fc) stretches where the bass is swept out of the bed
    post: list = field(default_factory=list)   # (y, t, gain) layers added after the gaps are cut

    def __post_init__(self):
        self.buf = np.zeros((int(self.seconds * SR) + SR * 10, 2), np.float32)

    def add(self, y: np.ndarray, at: float, gain: float = 1.0):
        i = int(round(at * SR))
        if i < 0:       # a pick-up that would start before this block does
            y, i = y[-i:], 0
        n = min(len(y), len(self.buf) - i)
        if n > 0:
            self.buf[i : i + n] += y[:n] * gain

    def event(self, t, type, label, end=None, slug=None, detail=None):
        self.events.append({k: v for k, v in dict(t=round(t, 3), end=None if end is None else round(end, 3), type=type, label=label, slug=slug, detail=detail).items() if v is not None})

    def place(self, song: Song, src_beat: int, n_beats: int, grid: Grid, at_beat: int, stems=None, gain=1.0,
              fade_in=0.0, fade_out=0.0, hp=None, lp=None, low_cut=False, pitch=0.0, label=None, lyrics=True,
              tail_beats: float = 0.0, fx=None, env=None) -> Future:
        """Warp source beats [src_beat, src_beat+n_beats] onto grid beats [at_beat, at_beat+n_beats].

        fade_in/fade_out in beats. hp/lp = (f0, f1) sweep over the whole placement. fx: pedalboard chain
        applied with a tail of tail_beats. The audio is worked out in the background: .result() of the
        returned future is the placed segment, and flush() adds everything to the mix.
        """
        sb = song.beats
        src = sb[src_beat : src_beat + n_beats + 1]
        if len(src) < n_beats + 1:  # extrapolate past last beat
            step = np.median(np.diff(sb[-9:]))
            src = np.r_[src, src[-1] + step * np.arange(1, n_beats + 2 - len(src))]
        dst = np.array([grid[at_beat + k] for k in range(n_beats + 1)])
        y = song.audio(stems)
        i0 = int(src[0] * SR)
        beat = (dst[-1] - dst[0]) / n_beats
        tail_s = 0.0
        if fx is not None:
            tail_s = max(tail_beats * beat, fx_tail_seconds(fx))
            tail_beats = tail_s / beat
        job = POOL.submit(self._stretch, y[i0 : int(src[-1] * SR) + 1], src, dst, pitch, beat, n_beats, fade_in, fade_out, hp, lp, low_cut,
                          fx, tail_s, env)
        self.pending.append((job, dst[0], gain * song.gain))
        if lyrics:
            self._map_lyrics(song, src, dst, stems)
        return job

    @staticmethod
    def _stretch(y, src, dst, pitch, beat, n_beats, fade_in, fade_out, hp, lp, low_cut, fx, tail_s, env):
        """The slow part of place(): runs on POOL so that a block's stretches happen side by side."""
        seg = warp(y, src, dst, pitch)
        if low_cut:
            seg = eq_cut_lows(seg)
        if hp:
            seg = sweep_filter(seg, "hp", *hp)
        if lp:
            seg = sweep_filter(seg, "lp", *lp)
        seg = fade(seg, int(fade_in * beat * SR), int(fade_out * beat * SR))
        if env:
            # gain automation: points (beat_offset, gain) mapped through the warped beat positions
            xs = np.array([np.interp(b, np.arange(n_beats + 1), dst - dst[0]) * SR for b, _ in env])
            ys = np.array([g_ for _, g_ in env])
            seg = seg * np.interp(np.arange(len(seg)), xs, ys)[:, None].astype(np.float32)
        if fx is not None:
            seg = apply_fx(seg, fx, tail_s)
        return seg

    def flush(self):
        """Wait for the placements still being stretched and lay them into the mix."""
        jobs, self.pending = self.pending, []
        for job, at, gain in jobs:
            self.add(job.result(), at, gain)

    def _map_lyrics(self, song: Song, src, dst, stems):
        if stems is not None and "vocals" not in stems:
            return
        for ln in song.lines:
            if not ln.get("words") or not ln.get("ok", True):
                continue
            if src[0] <= ln["start"] and ln["end"] <= src[-1]:
                m = lambda t: float(np.interp(t, src, dst))
                self.lyrics.append({"t": round(m(ln["start"]), 3), "end": round(m(ln["end"]), 3), "text": ln.get("roman") or ln["text"],
                                    "slug": song.slug, "words": [{"t": round(m(w["start"]), 3), "w": w["roman"]} for w in ln["words"]]})

    def stutter(self, song: Song, word: dict, grid: Grid, at_beat: int, pattern, stems=("vocals",), gain=1.0, pitch_rise=0.0, label=None):
        """Retrigger the start of a word on a rhythmic pattern (list of note lengths in beats).

        The slice length is min(note, word length). pitch_rise: semitones added progressively.
        """
        y = song.audio(list(stems) if stems else None)
        gain = gain * song.gain
        w0 = word["start"] - 0.015
        t = grid[at_beat]
        total = 0.0
        for k, note in enumerate(pattern):
            beat = grid.beat_len(min(int(at_beat + total), grid.n - 1))
            slice_len = min(note * beat + 0.004, max(word["end"] - word["start"], 0.12) + 0.02)
            s = y[int(w0 * SR) : int((w0 + slice_len) * SR)]
            if pitch_rise:
                semis = pitch_rise * k / max(len(pattern) - 1, 1)
                if abs(semis) > 0.05:
                    s = prb.pitch_shift(s, SR, semis).astype(np.float32)
            s = fade(s, int(0.003 * SR), int(min(0.008, slice_len / 3) * SR), curve="lin")
            self.add(s, t - 0.015, gain)     # the slice starts 15 ms ahead of the hit, so the hit itself is on the beat
            t += note * beat
            total += note
        self.event(grid[at_beat], "stutter", label or f"STUTTER '{word['roman']}'", end=t, slug=song.slug,
                   detail={"pattern": pattern, "word": word["roman"]})
        return t

    def loop(self, song: Song, src_beat: int, loop_beats: int, repeats: int, grid: Grid, at_beat: int, stems=None, gain=1.0,
             lp=None, hp=None, label=None):
        """Beat-repeat: the same source beats repeated, each repeat warped onto the next grid slot."""
        for r in range(repeats):
            self.place(song, src_beat, loop_beats, grid, at_beat + r * loop_beats, stems=stems, gain=gain, lyrics=False,
                       label=f"loop {r + 1}/{repeats}")
        # filter the loop region in place for sweeps (applied on the master buffer slice is too coarse; do post)
        end = grid[at_beat + repeats * loop_beats]
        self.event(grid[at_beat], "loop", label or f"LOOP {loop_beats} beats x{repeats}", end=end, slug=song.slug)
        return end

    def mute(self, t0: float, t1: float, ramp: float = 0.01):
        """Hard silence on the master buffer (for holds); call before placing what comes after."""
        self.flush()
        i0, i1, r = int(t0 * SR), int(t1 * SR), int(ramp * SR)
        self.buf[i0:i1] = 0
        if r and i0 - r > 0:
            self.buf[i0 - r : i0] *= np.linspace(1, 0, r)[:, None]

    def gap(self, t0: float, t1: float, label: str = "GAP"):
        """Cut the whole bed to silence between t0 and t1 (applied at master time, so order doesn't matter)."""
        self.gaps.append((t0, t1))
        self.event(t0, "gap", label, end=t1)

    def thin(self, t0: float, t1: float, fc: float = 220.0, label: str = "BASS OUT"):
        """Sweep the lows out of the whole bed up to t1, where they slam back. Contrast before a drop without any dead air."""
        self.thins.append((t0, t1, fc))
        self.event(t0, "filter", label, end=t1)

    def add_post(self, y: np.ndarray, at: float, gain: float = 1.0):
        """Layer that survives gaps (risers/shouts that live inside a drop gap)."""
        self.post.append((y, at, gain))

    def bed(self) -> np.ndarray:
        """Apply the planned gaps, then the layers that live inside them. Returns the raw (un-mastered) buffer."""
        if getattr(self, "_bedded", False):
            return self.buf
        self.flush()
        r = int(0.006 * SR)
        for t0, t1, fc in self.thins:
            i0, i1 = int(t0 * SR), int(t1 * SR)
            pre = min(i0, int(0.1 * SR))        # let the filter settle before it is heard
            wet = sweep_filter(self.buf[i0 - pre: i1].copy(), "hp", 30, fc)[pre:]
            x = np.ones(len(wet), np.float32)
            x[:2 * r], x[-r:] = np.linspace(0, 1, 2 * r), np.linspace(1, 0, r)
            self.buf[i0:i1] = self.buf[i0:i1] * (1 - x[:, None]) + wet * x[:, None]
        for t0, t1 in self.gaps:
            i0, i1 = int(t0 * SR), int(t1 * SR)
            self.buf[i0 - r: i0] *= np.linspace(1, 0, r)[:, None]
            self.buf[i0:i1] = 0
            self.buf[i1: i1 + r] *= np.linspace(0, 1, r)[:, None]
        for y_, at, g_ in self.post:
            self.add(y_, at, g_)
        self._bedded = True
        return self.buf
