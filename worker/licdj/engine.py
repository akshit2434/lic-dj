"""Offline remix engine: everything is placed on a master beat grid.

Core idea: a source segment is defined by its *own detected beats*; it is warped with Rubber Band
(time-map mode) so each source beat lands exactly on a master-grid beat. That gives sample-accurate
beatmatching even when the source tempo wobbles, and tempo ramps come for free.
"""
from __future__ import annotations

import json
import os
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import numpy as np
import pyrubberband as prb
import soundfile as sf
from pedalboard import Delay, Pedalboard, Reverb
from scipy.signal import butter, sosfilt

from .common import DATA, SR, audio_path

STEMS = ("drums", "bass", "other", "vocals")


# ----------------------------------------------------------------------------- sources
def smooth_beats(b: np.ndarray, half: int = 8, keep_ms: float = 40.0) -> np.ndarray:
    """Remove the beat tracker's 20 ms frame quantisation before warping.

    Detected beats jitter by 5-15 ms around the true (studio-steady) pulse; warping onto them makes the playback
    rate wobble every beat, heard as lag/choppiness. Each beat is replaced by a local linear fit over +-`half`
    beats; beats that sit far off the fit (real tempo breaks, pauses) keep their detected time.
    """
    out = b.astype(float).copy()
    n = len(b)
    for i in range(n):
        lo, hi = max(0, i - half), min(n, i + half + 1)
        if hi - lo < 5:
            continue
        x = np.arange(lo, hi)
        p = np.polyfit(x, b[lo:hi], 1)
        r = b[lo:hi] - np.polyval(p, x)
        if np.abs(r).max() * 1000 > keep_ms:  # a break inside the window: refit on the side without it
            ok = np.abs(r) * 1000 <= keep_ms
            if ok.sum() < 5 or not ok[i - lo]:
                continue
            p = np.polyfit(x[ok], b[lo:hi][ok], 1)
        out[i] = np.polyval(p, i)
    return out


POOL = ThreadPoolExecutor(max(2, min(8, (os.cpu_count() or 4) - 1)), thread_name_prefix="stretch")


@lru_cache(maxsize=12)
def _read_int16(path: Path) -> np.ndarray:
    return sf.read(path, dtype="int16", always_2d=True)[0]


def read_audio(path: Path) -> np.ndarray:
    """(n, 2) float32. Recently used files stay in memory (as int16, ~35 MB each), which keeps live renders fast."""
    return _read_int16(path).astype(np.float32) / 32768.0


class Song:
    def __init__(self, slug: str):
        self.slug = slug
        self.a = json.loads((DATA / "analysis" / f"{slug}.json").read_text(encoding="utf-8"))
        self.raw_beats = np.asarray(self.a["beats"])
        self.beats = smooth_beats(self.raw_beats)
        self.beats = self.beats + self.a.get("beatShift", 0.0)     # measured by onsets.py: where the drums really hit
        self.downbeats = np.asarray(self.a["downbeats"])
        self._audio: dict[str, np.ndarray] = {}
        self._onsets = None
        self.title = self.a.get("meta", {}).get("title", slug)
        # loudness match: bring every song to about -9 LUFS integrated
        self.gain = float(10 ** ((-9.0 - self.a["loudness"]["integratedLufs"]) / 20))

    def audio(self, stems=None) -> np.ndarray:
        """(n, 2) float32. stems=None -> full mix; else sum of the named stems."""
        key = "mix" if stems is None else "+".join(sorted(stems))
        if key not in self._audio:
            if stems is None:
                y = read_audio(audio_path(DATA / "raw" / self.slug))
            else:
                y = sum(read_audio(audio_path(DATA / "stems" / "htdemucs" / self.slug / s)) for s in stems)
            self._audio[key] = y
        return self._audio[key]

    def beat_index(self, t: float) -> int:
        """Index of the beat nearest to time t."""
        return int(np.argmin(np.abs(self.beats - t)))

    def downbeat_index(self, t: float) -> int:
        """Beat index of the downbeat nearest to t."""
        d = self.downbeats[np.argmin(np.abs(self.downbeats - t))]
        return self.beat_index(d)

    def words(self):
        for ln in self.a.get("lyrics", {}).get("lines", []):
            for w in ln.get("words", []):
                yield ln, w

    def find_word(self, roman_prefix: str, after: float = 0.0, min_score: float = 0.0):
        for ln, w in self.words():
            if w["start"] >= after and w["roman"].startswith(roman_prefix) and w["score"] >= min_score:
                return w
        raise KeyError(f"{self.slug}: word {roman_prefix!r} after {after}")

    def refine_onset(self, word: dict, search=(-0.12, 0.25)) -> dict:
        """Snap a word's start to the strongest vocal-stem onset near the aligned start.

        CTC alignment boundaries can sit in the gap before a syllable; a stutter slice that starts
        there catches silence or bleed instead of the word.
        """
        if self._onsets is None:
            p = DATA / "onsets" / f"{self.slug}.json"
            self._onsets = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        hit = self._onsets.get(f"{word['start']:.3f}")
        if hit is not None and search == (-0.12, 0.25):
            return {**word, "start": hit, "alignedStart": word["start"]}
        import librosa
        a = max(0, int((word["start"] + search[0]) * SR))
        b = int((word["start"] + search[1]) * SR)
        env = librosa.onset.onset_strength(y=self.audio(["vocals"])[a:b].mean(1), sr=SR, hop_length=256)
        if len(env) == 0 or env.max() <= 0:
            return dict(word)
        t = a / SR + librosa.frames_to_time(int(np.argmax(env)), sr=SR, hop_length=256) - 0.01
        return {**word, "start": float(t), "alignedStart": word["start"]}

    def find_line(self, roman_contains: str, after: float = 0.0):
        for ln in self.a.get("lyrics", {}).get("lines", []):
            if ln.get("words") and ln["start"] >= after and roman_contains in ln.get("roman", ""):
                return ln
        raise KeyError(f"{self.slug}: line {roman_contains!r} after {after}")


# ----------------------------------------------------------------------------- grid
class Grid:
    """Master beat grid built from tempo segments (constant, ramp) and free-time gaps."""

    def __init__(self, start: float = 0.0):
        self.t = [start]
        self.bpm_at: list[float] = []

    def add(self, n_beats: int, bpm: float, bpm_end: float | None = None):
        bpm_end = bpm if bpm_end is None else bpm_end
        for i in range(n_beats):
            b = bpm + (bpm_end - bpm) * (i / max(n_beats - 1, 1))
            self.t.append(self.t[-1] + 60.0 / b)
            self.bpm_at.append(b)
        return self

    def gap(self, seconds: float):
        """Free time: shift the following beats by `seconds` (beat count unchanged)."""
        self.t[-1] += seconds
        return self

    def __getitem__(self, i: int) -> float:
        return self.t[i]

    def beat_len(self, i: int) -> float:
        return self.t[i + 1] - self.t[i]

    @property
    def n(self):
        return len(self.t) - 1


# ----------------------------------------------------------------------------- dsp helpers
def fade(y: np.ndarray, n_in: int = 0, n_out: int = 0, curve="equal") -> np.ndarray:
    y = y.copy()
    if n_in > 0:
        r = np.linspace(0, 1, n_in)
        y[:n_in] *= (np.sin(r * np.pi / 2) if curve == "equal" else r)[:, None]
    if n_out > 0:
        r = np.linspace(1, 0, n_out)
        y[-n_out:] *= (np.sin(r * np.pi / 2) if curve == "equal" else r)[:, None]
    return y


def sweep_filter(y: np.ndarray, kind: str, f0: float, f1: float, block: int = 512, order: int = 2) -> np.ndarray:
    """Time-varying Butterworth HP/LP, exponential cutoff sweep f0 -> f1, state carried across blocks."""
    out = np.empty_like(y)
    n_blocks = int(np.ceil(len(y) / block))
    zi = None
    for b in range(n_blocks):
        frac = b / max(n_blocks - 1, 1)
        fc = float(np.clip(f0 * (f1 / f0) ** frac, 20, SR / 2 - 100))
        sos = butter(order, fc, btype="highpass" if kind == "hp" else "lowpass", fs=SR, output="sos")
        if zi is None:
            zi = np.zeros((sos.shape[0], 2, y.shape[1]))
        seg = y[b * block : (b + 1) * block]
        o, zi = sosfilt(sos, seg, axis=0, zi=zi)
        out[b * block : (b + 1) * block] = o
    return out


def eq_cut_lows(y: np.ndarray, fc: float = 180.0) -> np.ndarray:
    return sosfilt(butter(2, fc, btype="highpass", fs=SR, output="sos"), y, axis=0)


def warp(y: np.ndarray, src_times: np.ndarray, dst_times: np.ndarray, pitch: float = 0.0) -> np.ndarray:
    """Rubber Band time-map warp of y (which starts at src_times[0]) so src beat i lands on dst beat i."""
    src = np.round((src_times - src_times[0]) * SR).astype(int)
    dst = np.round((dst_times - dst_times[0]) * SR).astype(int)
    src[-1] = min(src[-1], len(y))
    seg = y[: src[-1]]
    # R2 engine on purpose: the R3 "--fine" engine (rubberband CLI 4.0) shifts output ~55 ms early
    # in timemap/tempo mode (measured with Beat This! re-tracking); R2 lands within ~7 ms.
    rb = {"--formant": ""} if abs(pitch) > 0 else {}
    if abs(pitch) > 0:
        rb["--pitch"] = str(pitch)
    tm = list(zip(src.tolist(), dst.tolist()))
    out = prb.timemap_stretch(seg, SR, tm, rbargs=rb)
    return out.astype(np.float32)


def noise_riser(seconds: float, gain: float = 0.25) -> np.ndarray:
    n = int(seconds * SR)
    rng = np.random.default_rng(7)
    y = rng.standard_normal((n, 2)).astype(np.float32) * 0.5
    y = sweep_filter(y, "hp", 300, 9000)
    env = np.linspace(0, 1, n) ** 2.2
    return (y * env[:, None] * gain).astype(np.float32)


def sub_drop(seconds: float = 1.4, f0: float = 90, f1: float = 32, gain: float = 0.7) -> np.ndarray:
    n = int(seconds * SR)
    t = np.arange(n) / SR
    f = f0 * (f1 / f0) ** (t / seconds)
    ph = 2 * np.pi * np.cumsum(f) / SR
    env = np.exp(-t * 2.2)
    y = np.sin(ph) * env * gain
    return np.stack([y, y], 1).astype(np.float32)


def air_horn(seconds: float = 1.1, gain: float = 0.22) -> np.ndarray:
    """Synth air horn (detuned saw stack) — a placeholder meme drop until a real meme library exists."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    y = np.zeros(n)
    for f in (466.16, 469.0, 587.33, 590.5, 698.46):
        y += 2 * ((t * f) % 1.0) - 1
    y = sosfilt(butter(2, [300, 3500], btype="bandpass", fs=SR, output="sos"), y)
    env = np.minimum(1, t / 0.02) * np.minimum(1, (seconds - t) / 0.15)
    # three pulses
    pulse = ((t % 0.37) < 0.3).astype(float) if seconds > 0.8 else 1
    y = y * env * pulse
    y = y / (np.abs(y).max() + 1e-9) * gain
    return np.stack([y, y], 1).astype(np.float32)


def crash(seconds: float = 1.6, gain: float = 0.18) -> np.ndarray:
    """Noise-burst crash cymbal substitute: bright noise, fast attack, exponential decay."""
    n = int(seconds * SR)
    rng = np.random.default_rng(3)
    y = rng.standard_normal((n, 2)).astype(np.float32)
    y = sosfilt(butter(2, 5000, btype="highpass", fs=SR, output="sos"), y, axis=0)
    env = np.exp(-np.arange(n) / SR * 3.2)
    return (y * env[:, None] * gain / 3).astype(np.float32)


def brake(y: np.ndarray, seconds: float) -> np.ndarray:
    """Turntable stop: playback rate decays to 0 over `seconds` (applied to the head of y)."""
    n_out = int(seconds * SR)
    rate = np.linspace(1, 0, n_out) ** 1.3
    pos = np.cumsum(rate)
    pos = pos[pos < len(y) - 1]
    i = pos.astype(int)
    fr = (pos - i)[:, None]
    out = y[i] * (1 - fr) + y[i + 1] * fr
    return fade(out.astype(np.float32), 0, int(0.05 * SR))


# ----------------------------------------------------------------------------- mix
@dataclass
class Mix:
    seconds: float
    title: str = "LICDJ remix"
    buf: np.ndarray = None
    segments: list = field(default_factory=list)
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
        self.segments.append({
            "slug": song.slug, "start": round(dst[0], 3), "end": round(dst[-1] + tail_beats * beat, 3),
            "srcStart": round(src[0], 3), "srcEnd": round(src[-1], 3), "rate": round((src[-1] - src[0]) / (dst[-1] - dst[0]), 4),
            "stems": stems or ["mix"], "label": label or song.title, "pitch": pitch,
        })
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
        for ln in song.a.get("lyrics", {}).get("lines", []):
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
        t_beat = at_beat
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

    def master(self, out_wav: Path, end_seconds: float):
        self.bed()
        y = self.buf[: int(end_seconds * SR)].copy()
        nf = int(1.5 * SR)
        y[-nf:] *= np.linspace(1, 0, nf)[:, None] ** 2  # the set always ends on a fade, never a hard stop
        peak = np.abs(y).max()
        # simple bus glue: soft clip + normalise to about -1 dBFS
        y = np.tanh(y * 1.1 / max(peak, 1e-9) * 1.4) / np.tanh(1.4 * 1.1)
        y = y * 0.89
        sf.write(out_wav, y, SR)
        return y


def echo_fx(beat: float, feedback=0.55, mix=0.45, reverb=0.25):
    return Pedalboard([Delay(delay_seconds=beat * 0.75, feedback=feedback, mix=mix), Reverb(room_size=0.6, wet_level=reverb, dry_level=1 - reverb / 2)])


def fx_tail_seconds(board) -> float:
    """How long an effect keeps ringing after its input stops: delay repeats down to -60 dB + reverb decay."""
    t = 0.0
    for p in board:
        if isinstance(p, Delay) and p.feedback > 0:
            t += p.delay_seconds * (np.log(1e-3) / np.log(min(p.feedback, 0.95)))
        elif isinstance(p, Reverb):
            t += 0.5 + 3.0 * p.room_size
    return t


def apply_fx(y: np.ndarray, board, tail_s: float | None = None) -> np.ndarray:
    """Run y through an effect with room for its full tail, and fade the tail's end so it never stops dead."""
    tail_s = fx_tail_seconds(board) if tail_s is None else tail_s
    pad = np.zeros((int(tail_s * SR), 2), np.float32)
    out = board(np.concatenate([y, pad]).T.astype(np.float32), SR).T.astype(np.float32)
    n_f = int(min(len(pad), max(0.5 * len(pad), 0.3 * SR)))
    return fade(out, 0, n_f, curve="lin")


# ----------------------------------------------------------------------------- DJ drum kit (synthesised layers over the track)
def _hp(y, fc):
    return sosfilt(butter(2, fc, btype="highpass", fs=SR, output="sos"), y, axis=0)


def _bp(y, lo, hi):
    return sosfilt(butter(2, [lo, hi], btype="bandpass", fs=SR, output="sos"), y, axis=0)


def kick(gain: float = 0.55, f0: float = 150, f1: float = 48, decay: float = 0.32) -> np.ndarray:
    n = int(0.45 * SR)
    t = np.arange(n) / SR
    f = f1 + (f0 - f1) * np.exp(-t / 0.035)
    ph = 2 * np.pi * np.cumsum(f) / SR
    body = np.sin(ph) * np.exp(-t / decay)
    click = np.random.default_rng(1).standard_normal(n) * np.exp(-t / 0.003) * 0.3
    y = np.tanh((body + click) * 1.6)
    return (np.stack([y, y], 1) / np.abs(y).max() * gain).astype(np.float32)


def clap(gain: float = 0.32, seed: int = 2) -> np.ndarray:
    n = int(0.3 * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(seed)
    env = sum(np.exp(-np.clip(t - d, 0, None) / 0.008) * (t >= d) for d in (0, 0.011, 0.022)) + np.exp(-np.clip(t - 0.03, 0, None) / 0.11) * (t >= 0.03)
    y = _bp(rng.standard_normal((n, 2)), 900, 4500) * env[:, None]
    return (y / np.abs(y).max() * gain).astype(np.float32)


def snare(gain: float = 0.35, tone: float = 190, seed: int = 3) -> np.ndarray:
    n = int(0.22 * SR)
    t = np.arange(n) / SR
    rng = np.random.default_rng(seed)
    noise = _hp(rng.standard_normal((n, 2)), 1500) * np.exp(-t / 0.07)[:, None]
    body = (np.sin(2 * np.pi * tone * t) * np.exp(-t / 0.05))[:, None]
    y = noise + body * 0.8
    return (y / np.abs(y).max() * gain).astype(np.float32)


def snare_roll(grid, at_beat: int, n_beats: int = 8, gain0: float = 0.06, gain1: float = 0.4):
    """Classic build roll ending on at_beat + n_beats: quarters -> eighths -> sixteenths, rising in level and pitch.
    Returns [(y, t)] hits in master time."""
    hits = []
    total = n_beats
    pos = 0.0
    while pos < total - 1e-6:
        frac = pos / total
        step = 1.0 if frac < 0.25 else 0.5 if frac < 0.5 else 0.25 if frac < 0.875 else 0.125
        b = at_beat + int(pos)
        t = grid[b] + (pos - int(pos)) * grid.beat_len(b)
        g_ = gain0 + (gain1 - gain0) * frac ** 1.5
        hits.append((snare(g_, tone=180 + 140 * frac, seed=int(pos * 8)), t))
        pos += step
    return hits


def reinforce(mix, grid, at_beat: int, bars: int = 4, kick_gain: float = 0.5, clap_gain: float = 0.28, fade_bars: int = 2):
    """Layer a DJ kick on every beat + clap on 2 and 4 over the incoming drop, fading out over the last bars."""
    nb = bars * 4
    for k in range(nb):
        left = nb - k
        lvl = min(1.0, left / (fade_bars * 4)) if fade_bars else 1.0
        t = grid[at_beat + k]
        mix.add(kick(kick_gain * lvl * (1.15 if k == 0 else 1.0)), t)
        if k % 4 in (1, 3):
            mix.add(clap(clap_gain * lvl, seed=k), t)
    mix.event(grid[at_beat], "drums", f"DJ DRUMS: extra kick + clap layered over the drop ({bars} bars)", end=grid[at_beat + nb])


# ----------------------------------------------------------------------------- FX kit (synthesised, beat-aware)
def whoosh(seconds: float, up: bool = True, gain: float = 0.22) -> np.ndarray:
    """Band-passed noise sweep with a swell; up=True rises into the target downbeat."""
    n = int(seconds * SR)
    rng = np.random.default_rng(11)
    y = rng.standard_normal((n, 2)).astype(np.float32)
    f0, f1 = (400, 8000) if up else (8000, 300)
    y = sweep_filter(sweep_filter(y, "hp", f0 * 0.5, f1 * 0.5), "lp", f0 * 2, f1 * 2)
    t = np.linspace(0, 1, n)
    env = (np.sin(t * np.pi / 2) ** 3) if up else (np.cos(t * np.pi / 2) ** 2)
    # stereo movement
    pan = 0.5 + 0.4 * np.sin(t * np.pi * 2)
    y[:, 0] *= env * (1 - pan) * 2
    y[:, 1] *= env * pan * 2
    return (y / (np.abs(y).max() + 1e-9) * gain).astype(np.float32)


def reverse_cymbal(seconds: float, gain: float = 0.3) -> np.ndarray:
    """Reversed crash swelling into the next downbeat (place it so it ENDS on the downbeat)."""
    return crash(seconds, gain=gain)[::-1].copy()


def scratch(src: np.ndarray, beat: float, pattern=("fwd", "back", "fwd", "back"), gain: float = 0.9) -> np.ndarray:
    """Baby-scratch a short source slice: each stroke is half a beat, playback rate follows a smooth hand motion."""
    seg = src[: int(0.25 * SR)]
    out = []
    for stroke in pattern:
        n = int(beat / 2 * SR)
        t = np.linspace(0, 1, n)
        vel = np.sin(t * np.pi)  # hand accelerates then stops
        pos = np.cumsum(vel)
        pos = pos / pos[-1] * (len(seg) - 2)
        if stroke == "back":
            pos = pos[::-1]
        i = pos.astype(int)
        fr = (pos - i)[:, None]
        s = seg[i] * (1 - fr) + seg[i + 1] * fr
        s = s * (0.3 + 0.7 * vel)[:, None]
        out.append(s)
    y = np.concatenate(out).astype(np.float32)
    y = sosfilt(butter(2, 250, btype="highpass", fs=SR, output="sos"), y, axis=0)
    return (y / (np.abs(y).max() + 1e-9) * gain).astype(np.float32)


def envelope(n: int, points: list[tuple[float, float]], total: float) -> np.ndarray:
    """Piecewise-linear gain envelope; points are (fraction 0..1 of `total`, gain)."""
    xs = np.array([p[0] for p in points]) * n
    ys = np.array([p[1] for p in points])
    return np.interp(np.arange(n), xs, ys).astype(np.float32)


# ----------------------------------------------------------------------------- more kit: dhol, hats, toms, patterns, fills
def dhol(kind: str = "dagga", gain: float = 0.45, seed: int = 5) -> np.ndarray:
    """Synth dhol: 'dagga' = the deep bass side, 'tilli' = the sharp stick slap."""
    rng = np.random.default_rng(seed)
    if kind == "dagga":
        n = int(0.5 * SR)
        t = np.arange(n) / SR
        f = 62 + 55 * np.exp(-t / 0.03)
        body = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.28)
        slap = _bp(rng.standard_normal(n), 300, 1800) * np.exp(-t / 0.012) * 0.5
        y = np.tanh((body + slap) * 1.4)
    else:
        n = int(0.16 * SR)
        t = np.arange(n) / SR
        y = _bp(rng.standard_normal(n), 1800, 6500) * np.exp(-t / 0.03) + np.sin(2 * np.pi * 420 * t) * np.exp(-t / 0.025) * 0.6
    y = np.stack([y, y], 1)
    return (y / np.abs(y).max() * gain).astype(np.float32)


def hat(gain: float = 0.12, open_: bool = False, seed: int = 7) -> np.ndarray:
    n = int((0.25 if open_ else 0.06) * SR)
    t = np.arange(n) / SR
    y = _hp(np.random.default_rng(seed).standard_normal((n, 2)), 7000) * np.exp(-t / (0.09 if open_ else 0.015))[:, None]
    return (y / np.abs(y).max() * gain).astype(np.float32)


def tom(f: float = 140, gain: float = 0.35) -> np.ndarray:
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    fr = f + f * 0.6 * np.exp(-t / 0.04)
    y = np.sin(2 * np.pi * np.cumsum(fr) / SR) * np.exp(-t / 0.18)
    y = np.stack([y, y], 1)
    return (y / np.abs(y).max() * gain).astype(np.float32)


def _at(grid, beat_pos: float) -> float:
    b = int(np.floor(beat_pos))
    return grid[b] + (beat_pos - b) * grid.beat_len(b)


# beat positions inside one 4-beat bar
PATTERNS = {
    "four":    {"kick": [0, 1, 2, 3], "clap": [1, 3], "hat": [0.5, 1.5, 2.5, 3.5]},
    "stomp":   {"kick": [0, 2], "clap": [1, 3], "tom": [3.5], "hat": [0.5, 1.5, 2.5, 3.5]},
    "bhangra": {"dagga": [0, 1.5, 2, 3.5], "tilli": [0.75, 1, 2.75, 3]},
    "trap":    {"kick": [0, 1.75, 2.5], "clap": [2], "hat": [x / 4 for x in range(16)]},
    "garage":  {"kick": [0, 1.75, 2.5], "clap": [1, 3], "hat": [0.5, 1.25, 2.5, 3.25, 3.75]},
}


def drum_layer(mix, grid, at_beat: int, bars: int, style: str = "four", level: float = 1.0, fade_bars: int = 2, label: str | None = None):
    """Layer a synthesised groove over the track (DJ drums), fading out over the last `fade_bars`."""
    p = PATTERNS[style]
    nb = bars * 4
    for bar in range(bars):
        left = bars - bar
        lv = level * (min(1.0, left / fade_bars) if fade_bars else 1.0)
        for kind, poss in p.items():
            for pos in poss:
                t = _at(grid, at_beat + bar * 4 + pos)
                first = bar == 0 and pos == 0
                if kind == "kick":
                    mix.add(kick(0.5 * lv * (1.15 if first else 1)), t)
                elif kind == "clap":
                    mix.add(clap(0.27 * lv, seed=int(pos * 4) + bar), t)
                elif kind == "hat":
                    mix.add(hat(0.08 * lv, seed=int(pos * 16)), t)
                elif kind == "tom":
                    mix.add(tom(110, 0.3 * lv), t)
                elif kind == "dagga":
                    mix.add(dhol("dagga", 0.5 * lv, seed=bar), t)
                elif kind == "tilli":
                    mix.add(dhol("tilli", 0.28 * lv, seed=int(pos * 4)), t)
    mix.event(grid[at_beat], "drums", label or f"DJ DRUMS: {style} groove layered over the drop ({bars} bars)", end=grid[at_beat + nb])


def fill(mix, grid, end_beat: int, kind: str = "snare", n_beats: int = 8, gain: float = 1.0):
    """A fill that ends exactly on end_beat (the drop). kinds: snare, triplet, toms, dhol."""
    start = end_beat - n_beats
    if kind == "snare":
        for y, t in snare_roll(grid, start, n_beats, gain1=0.4 * gain):
            mix.add(y, t)
    elif kind == "triplet":
        pos = 0.0
        while pos < n_beats - 1e-6:
            frac = pos / n_beats
            step = 2 / 3 if frac < 0.5 else 1 / 3 if frac < 0.85 else 1 / 6
            mix.add(snare((0.08 + 0.32 * frac ** 1.4) * gain, tone=170 + 160 * frac, seed=int(pos * 6)), _at(grid, start + pos))
            pos += step
    elif kind == "toms":
        k = 0
        for pos in np.arange(max(0, n_beats - 4), n_beats, 0.25):
            f = 220 * (0.55 ** ((pos - (n_beats - 4)) / 4 * 1.6))
            mix.add(tom(f, 0.33 * gain), _at(grid, start + pos))
            k += 1
        for y, t in snare_roll(grid, start, max(0, n_beats - 4), gain0=0.05, gain1=0.22 * gain):
            mix.add(y, t)
    elif kind == "dhol":
        pos = 0.0
        while pos < n_beats - 1e-6:
            frac = pos / n_beats
            step = 0.5 if frac < 0.5 else 0.25 if frac < 0.875 else 0.125
            kind_ = "dagga" if (pos * 4) % 4 == 0 else "tilli"
            mix.add(dhol(kind_, (0.12 + 0.38 * frac) * gain, seed=int(pos * 8)), _at(grid, start + pos))
            pos += step
    mix.event(grid[start], "fill", f"{kind.upper()} FILL into the drop", end=grid[end_beat])


def spinback(y: np.ndarray, seconds: float = 1.2) -> np.ndarray:
    """Vinyl rewind: the last part of y plays backwards, speeding up from 1x to ~5x, then fades."""
    n = int(seconds * SR)
    rate = 1 + 4 * np.linspace(0, 1, n) ** 1.6
    pos = len(y) - 2 - np.cumsum(rate)
    pos = pos[pos > 0]
    i = pos.astype(int)
    fr = (pos - i)[:, None]
    out = y[i] * (1 - fr) + y[i + 1] * fr
    out = _hp(out, 120)
    return fade(out.astype(np.float32), int(0.01 * SR), int(0.35 * len(out)), curve="lin")


def reverse_swell(v: np.ndarray, seconds: float = 1.0, gain: float = 0.8) -> np.ndarray:
    """Reverse-reverb swell of a vocal's first word: place it so it ENDS where the vocal starts."""
    head = v[: int(0.6 * SR)]
    wet = Pedalboard([Reverb(room_size=0.95, wet_level=1.0, dry_level=0.0)])(
        np.concatenate([head, np.zeros((int(seconds * SR), 2), np.float32)]).T.astype(np.float32), SR).T
    sw = wet[::-1][-int(seconds * SR):].copy()
    sw = fade(sw, int(0.4 * len(sw)), int(0.02 * SR), curve="lin")
    return (sw / (np.abs(sw).max() + 1e-9) * gain * np.abs(head).max()).astype(np.float32)


def pitch_riser_loop(seg: np.ndarray, repeats: int, semis_total: float = 3.0) -> list[np.ndarray]:
    """Return `repeats` copies of seg, pitched progressively up (formants kept)."""
    out = []
    for r in range(repeats):
        st = semis_total * r / max(repeats - 1, 1)
        out.append(seg if abs(st) < 0.05 else prb.pitch_shift(seg, SR, st, rbargs={"--formant": ""}).astype(np.float32))
    return out


# ----------------------------------------------------------------------------- scratch styles
SCRATCH_STYLES = ("baby", "chirp", "transformer", "tear", "flare", "scribble", "release", "crab")


def scratch_style(src: np.ndarray, beat: float, style: str = "baby", n_strokes: int = 8, stroke_beats: float = 0.5,
                  gain: float = 0.9, grab: float = 0.28) -> np.ndarray:
    """Turntablist scratch on the first `grab` seconds of src.

    Each stroke lasts stroke_beats; odd strokes pull the record back. Styles shape the hand (position curve)
    and the crossfader (gate):
      baby        plain forward/back strokes, fader open
      chirp       fader snaps shut at the end of every forward stroke, back strokes silent
      transformer fader chops on/off at 1/16 notes over baby strokes
      tear        forward stroke split in two pushes (a hitch in the middle)
      flare       fader clicks off twice inside every stroke
      scribble    tight fast wiggle of the record over a slow push
      crab        four fingers roll the fader inside every stroke: a fast burst of clicks
      release     forward strokes let the sample play out at normal speed, quick pull-backs
    """
    seg = src[: int(grab * SR)]
    if len(seg) < 64:
        return np.zeros((int(n_strokes * stroke_beats * beat * SR), 2), np.float32)
    L = len(seg) - 2
    out = []
    for k in range(n_strokes):
        n = int(stroke_beats * beat * SR)
        t = np.linspace(0, 1, n)
        back = k % 2 == 1
        if style == "tear":
            vel = np.where(t < 0.5, np.sin(t * 2 * np.pi), 0.8 * np.sin((t - 0.5) * 2 * np.pi)) ** 2 + 1e-4
        elif style == "release" and not back:
            vel = np.ones(n)
        elif style == "release":
            vel = np.sin(t * np.pi) ** 2 + 1e-4
            vel[: n // 2] = 0
            vel += 1e-4
        else:
            vel = np.sin(t * np.pi) + 1e-4
        pos = np.cumsum(vel)
        span = L if style != "release" or back else min(L, n - 1)
        pos = pos / pos[-1] * span
        if style == "scribble":
            pos = np.clip(pos * 0.6 + 0.012 * SR * np.sin(2 * np.pi * 28 * t * stroke_beats * beat), 0, L - 1)
        if back:
            pos = pos[::-1]
        i = np.clip(pos.astype(int), 0, L - 1)
        fr = (pos - i)[:, None]
        s = seg[i] * (1 - fr) + seg[i + 1] * fr
        speed = np.abs(np.gradient(pos))
        s = s * np.clip(0.25 + 0.75 * speed / (speed.max() + 1e-9), 0, 1)[:, None]
        gate = np.ones(n)
        if style == "chirp":
            gate = (t < 0.6).astype(float) if not back else np.zeros(n)
        elif style == "transformer":
            sixteenth = 0.25 * beat * SR
            gate = ((np.arange(n) // max(1, int(sixteenth / 2))) % 2 == 0).astype(float)
        elif style == "flare":
            gate = ~(((t > 0.3) & (t < 0.36)) | ((t > 0.63) & (t < 0.69)))
        elif style == "crab":
            gate = ((t * 4) % 1) < 0.62
        g_s = np.convolve(gate.astype(float), np.ones(64) / 64, mode="same")  # de-click the fader
        out.append(s * g_s[:, None])
    y = np.concatenate(out).astype(np.float32)
    y = sosfilt(butter(2, 200, btype="highpass", fs=SR, output="sos"), y, axis=0)
    return (y / (np.abs(y).max() + 1e-9) * gain).astype(np.float32)


# ----------------------------------------------------------------------------- melt: a loop that speeds up until it is a note
def _halving(bars):
    return {2: [1, 1] + [0.5] * 4 + [0.25] * 8 + [0.125] * 16, 4: [1] * 4 + [0.5] * 8 + [0.25] * 16 + [0.125] * 32}[bars]


def _triplets(bars):
    return {2: [1, 1] + [2 / 3] * 3 + [1 / 3] * 6 + [1 / 6] * 12, 4: [1] * 4 + [2 / 3] * 6 + [1 / 3] * 12 + [1 / 6] * 24}[bars]


def _bouncing(bars):
    """A dropped ball: every repeat a little shorter than the one before, sliding off the grid and resolving on time."""
    n = 14 * bars // 2 + 4
    x = np.geomspace(1.0, 0.07, n)
    return list(x / x.sum() * bars * 4)


def _yoyo(bars):
    """Speeds up, slows back down, then goes all the way."""
    if bars == 2:
        return [0.5] * 4 + [0.25] * 4 + [0.5] * 2 + [0.25] * 4 + [0.125] * 16
    return [1, 1] + [0.5] * 4 + [0.25] * 8 + [0.125] * 8 + [0.25] * 4 + [0.5] * 4 + [0.25] * 8 + [0.125] * 16


def short_rms(y: np.ndarray, win_s: float = 0.05) -> np.ndarray:
    """Loudness over time in win_s windows, every 10 ms."""
    k = int(win_s * SR)
    return np.sqrt(np.convolve((y ** 2).mean(1), np.ones(k) / k, mode="same")[::441])


MELT_CURVES = {"halving": _halving, "triplets": _triplets, "bouncing": _bouncing, "yoyo": _yoyo}


def melt(src: np.ndarray, anchor: int, word_s: float, hits, t_note: float, t_end: float, f_note: float, path: str = "up",
         climb: float = 7.0, tone: float = 0.5) -> np.ndarray:
    """The same bit of audio repeated faster and faster until the repeats fuse into one sustained note.

    src/anchor   audio and the sample where the repeated bit starts; word_s is how long it lasts
    hits         start times of the repeats (seconds, hits[0] == 0), the last one ending at t_note
    t_note..t_end  the repeats are now fast enough to be heard as a pitch: it glides to f_note by the middle, and then
                 path 'up' bends an octave further up, 'down' falls all the way into the sub, 'hold' stays on the note
    climb        semitones the repeats themselves move while they speed up (negative = sink)
    tone         how much synth doubles the note (0..1)
    """
    n0, n1 = int(t_note * SR), int(t_end * SR)
    out = np.zeros((n1, 2), np.float32)
    ends = list(hits[1:]) + [t_note]
    mono = src.mean(1)
    for k, (a, b) in enumerate(zip(hits, ends)):   # rhythmic part: one slice per hit, vinyl-style pitch
        r = 2 ** (climb * a / max(t_note, 1e-6) / 12)
        n = int(min((b - a), word_s / r) * SR)
        pos = anchor + np.arange(n) * r
        pos = pos[pos < len(src) - 2]
        i = pos.astype(int)
        fr = (pos - i)[:, None].astype(np.float32)
        s = src[i] * (1 - fr) + src[i + 1] * fr
        s = fade(s.astype(np.float32), int(0.002 * SR), min(int(0.012 * SR), len(s) // 4), curve="lin")
        i0 = int(a * SR)
        s = s[: n1 - i0]
        out[i0: i0 + len(s)] += s
    ref = 0.8 * np.percentile(short_rms(out[: max(n0, 1)]), 90) + 1e-6

    # note part: one running phase drives both the sample (read once per cycle) and the synth double
    m = n1 - n0
    x = np.linspace(0, 1, m)
    f0 = 1 / max(ends[-1] - hits[-1], 1e-3)
    g1 = 0.5 if path != "hold" else 0.6
    lf = np.interp(x, [0, g1], [np.log2(f0), np.log2(f_note)])
    if path == "up":
        lf += np.clip((x - 0.7) / 0.3, 0, 1) ** 2
    elif path == "down":
        lf += np.clip((x - 0.55) / 0.45, 0, 1) ** 1.3 * (np.log2(38) - np.log2(f_note))
    f = 2 ** lf
    ph = np.cumsum(f) / SR
    win = mono[anchor: anchor + int(min(0.7, max(word_s, 0.1)) * SR)]     # loudest spot of the word: a tiny loop needs a vowel, not a breath
    w = int(0.02 * SR)
    loud = int(np.argmax(np.convolve(win ** 2, np.ones(w) / w, mode="valid"))) if len(win) > w else 0
    cyc = ph % 1.0
    r = 2 ** (climb / 12)
    pos = anchor + np.interp(x, [0, 0.3], [0, loud]) + cyc / f * r * SR
    pos = np.clip(pos, 0, len(src) - 2)
    i = pos.astype(int)
    fr = (pos - i)[:, None]
    edge = np.clip(np.minimum(cyc, 1 - cyc) / 0.12, 0, 1)[:, None]
    grain = (src[i] * (1 - fr) + src[i + 1] * fr) * edge
    saw = sum(np.sin(2 * np.pi * h * ph) / h * np.clip((9000 - h * f) / 2000, 0, 1) for h in range(1, 13))
    side = sum(np.sin(2 * np.pi * h * ph * 1.006) / h * np.clip((9000 - h * f) / 2000, 0, 1) for h in range(1, 9))
    syn = np.stack([saw + 0.6 * side, saw - 0.6 * side], 1)
    sub = np.sin(2 * np.pi * ph)[:, None] * np.clip((140 - f) / 60, 0, 1)[:, None]

    def level(y, win_s=0.05):   # even out the loudness: grains jump around a lot as they shrink
        k = int(win_s * SR)
        e = np.sqrt(np.convolve((y ** 2).mean(1), np.ones(k) / k, mode="same") + 1e-9)
        return y / np.maximum(e, 0.15 * e.max())[:, None]

    fuse = np.clip((f - 25) / 90, 0, 1)[:, None]                # below ~25 Hz they are still separate hits
    y = level(grain) * (1 - tone * 0.6 * fuse) + syn * tone * fuse * 0.9
    if path == "down":
        y = y + sub * 1.6 * np.clip(x / g1, 0, 1)[:, None] * (x > g1)[:, None]
    swell = np.interp(x, [0, 0.5, 1], [0.8, 1.0, 1.15 if path != "down" else 1.3])[:, None]
    y = np.tanh(y / (np.sqrt(np.mean(y ** 2)) + 1e-9) * 0.5) * 2 * ref * swell
    out[n0:n1] += fade(y.astype(np.float32), int(0.002 * SR), int(0.004 * SR), curve="lin")
    return out


def boom(f: float = 46, seconds: float = 2.2, gain: float = 0.75) -> np.ndarray:
    """A long 808: the 'full bass' under a drop."""
    n = int(seconds * SR)
    t = np.arange(n) / SR
    fr = f * (1 + 1.8 * np.exp(-t / 0.03))
    y = np.tanh(1.8 * np.sin(2 * np.pi * np.cumsum(fr) / SR)) * np.exp(-t / (seconds * 0.4))
    y = fade(np.stack([y, y], 1).astype(np.float32), int(0.001 * SR), int(0.2 * SR), curve="lin")
    return (y / np.abs(y).max() * gain).astype(np.float32)


def live_master(y: np.ndarray, drive: float = 0.6) -> np.ndarray:
    """Fixed-gain bus for live blocks (no per-block normalisation, so loudness is continuous across blocks)."""
    return np.clip(0.89 * np.tanh(1.2 * drive * y) / np.tanh(1.2), -0.999, 0.999).astype(np.float32)
