"""Offline remix engine: everything is placed on a master beat grid.

Core idea: a source segment is defined by its *own detected beats*; it is warped with Rubber Band
(time-map mode) so each source beat lands exactly on a master-grid beat. That gives sample-accurate
beatmatching even when the source tempo wobbles, and tempo ramps come for free.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pyrubberband as prb
import soundfile as sf
from pedalboard import Delay, Pedalboard, Reverb
from scipy.signal import butter, sosfilt

from .analyze import DATA, SR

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


class Song:
    def __init__(self, slug: str):
        self.slug = slug
        self.a = json.loads((DATA / "analysis" / f"{slug}.json").read_text())
        self.raw_beats = np.asarray(self.a["beats"])
        self.beats = smooth_beats(self.raw_beats)
        self.downbeats = np.asarray(self.a["downbeats"])
        self._audio: dict[str, np.ndarray] = {}
        self.title = self.a.get("meta", {}).get("title", slug)
        # loudness match: bring every song to about -9 LUFS integrated
        self.gain = float(10 ** ((-9.0 - self.a["loudness"]["integratedLufs"]) / 20))

    def audio(self, stems=None) -> np.ndarray:
        """(n, 2) float32. stems=None -> full mix; else sum of the named stems."""
        key = "mix" if stems is None else "+".join(sorted(stems))
        if key not in self._audio:
            if stems is None:
                y, _ = sf.read(DATA / "raw" / f"{self.slug}.wav", dtype="float32", always_2d=True)
            else:
                y = sum(sf.read(DATA / "stems" / "htdemucs" / self.slug / f"{s}.wav", dtype="float32", always_2d=True)[0] for s in stems)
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
        import librosa
        v = self.audio(["vocals"]).mean(1)
        a = max(0, int((word["start"] + search[0]) * SR))
        b = int((word["start"] + search[1]) * SR)
        env = librosa.onset.onset_strength(y=v[a:b], sr=SR, hop_length=256)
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
    post: list = field(default_factory=list)   # (y, t, gain) layers added after the gaps are cut

    def __post_init__(self):
        self.buf = np.zeros((int(self.seconds * SR) + SR * 10, 2), np.float32)

    def add(self, y: np.ndarray, at: float, gain: float = 1.0):
        i = int(round(at * SR))
        n = min(len(y), len(self.buf) - i)
        self.buf[i : i + n] += y[:n] * gain

    def event(self, t, type, label, end=None, slug=None, detail=None):
        self.events.append({k: v for k, v in dict(t=round(t, 3), end=None if end is None else round(end, 3), type=type, label=label, slug=slug, detail=detail).items() if v is not None})

    def place(self, song: Song, src_beat: int, n_beats: int, grid: Grid, at_beat: int, stems=None, gain=1.0,
              fade_in=0.0, fade_out=0.0, hp=None, lp=None, low_cut=False, pitch=0.0, label=None, lyrics=True,
              tail_beats: float = 0.0, fx=None, env=None) -> np.ndarray:
        """Warp source beats [src_beat, src_beat+n_beats] onto grid beats [at_beat, at_beat+n_beats].

        fade_in/fade_out in beats. hp/lp = (f0, f1) sweep over the whole placement. fx: pedalboard chain
        applied with a tail of tail_beats.
        """
        sb = song.beats
        src = sb[src_beat : src_beat + n_beats + 1]
        if len(src) < n_beats + 1:  # extrapolate past last beat
            step = np.median(np.diff(sb[-9:]))
            src = np.r_[src, src[-1] + step * np.arange(1, n_beats + 2 - len(src))]
        dst = np.array([grid[at_beat + k] for k in range(n_beats + 1)])
        y = song.audio(stems)
        i0 = int(src[0] * SR)
        seg = warp(y[i0 : int(src[-1] * SR) + 1], src, dst, pitch)
        beat = (dst[-1] - dst[0]) / n_beats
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
            tail_s = max(tail_beats * beat, fx_tail_seconds(fx))
            tail_beats = tail_s / beat
            seg = apply_fx(seg, fx, tail_s)
        self.add(seg, dst[0], gain * song.gain)
        self.segments.append({
            "slug": song.slug, "start": round(dst[0], 3), "end": round(dst[-1] + tail_beats * beat, 3),
            "srcStart": round(src[0], 3), "srcEnd": round(src[-1], 3), "rate": round((src[-1] - src[0]) / (dst[-1] - dst[0]), 4),
            "stems": stems or ["mix"], "label": label or song.title, "pitch": pitch,
        })
        if lyrics:
            self._map_lyrics(song, src, dst, stems)
        return seg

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
            slice_len = min(note * beat * 0.97, max(word["end"] - word["start"], 0.12) + 0.02)
            s = y[int(w0 * SR) : int((w0 + slice_len) * SR)]
            if pitch_rise:
                semis = pitch_rise * k / max(len(pattern) - 1, 1)
                if abs(semis) > 0.05:
                    s = prb.pitch_shift(s, SR, semis).astype(np.float32)
            s = fade(s, int(0.003 * SR), int(min(0.02, slice_len / 3) * SR), curve="lin")
            self.add(s, t, gain)
            t += note * beat
            total += note
        self.event(grid[at_beat], "stutter", label or f"STUTTER '{word['roman']}'", end=t, slug=song.slug,
                   detail={"pattern": pattern, "word": word["roman"]})
        return t

    def loop(self, song: Song, src_beat: int, loop_beats: int, repeats: int, grid: Grid, at_beat: int, stems=None, gain=1.0,
             lp=None, hp=None, label=None):
        """Beat-repeat: the same source beats repeated, each repeat warped onto the next grid slot."""
        for r in range(repeats):
            seg = self.place(song, src_beat, loop_beats, grid, at_beat + r * loop_beats, stems=stems, gain=gain, lyrics=False,
                             label=f"loop {r + 1}/{repeats}")
        # filter the loop region in place for sweeps (applied on the master buffer slice is too coarse; do post)
        end = grid[at_beat + repeats * loop_beats]
        self.event(grid[at_beat], "loop", label or f"LOOP {loop_beats} beats x{repeats}", end=end, slug=song.slug)
        return end

    def mute(self, t0: float, t1: float, ramp: float = 0.01):
        """Hard silence on the master buffer (for holds); call before placing what comes after."""
        i0, i1, r = int(t0 * SR), int(t1 * SR), int(ramp * SR)
        self.buf[i0:i1] = 0
        if r and i0 - r > 0:
            self.buf[i0 - r : i0] *= np.linspace(1, 0, r)[:, None]

    def gap(self, t0: float, t1: float, label: str = "GAP"):
        """Cut the whole bed to silence between t0 and t1 (applied at master time, so order doesn't matter)."""
        self.gaps.append((t0, t1))
        self.event(t0, "gap", label, end=t1)

    def add_post(self, y: np.ndarray, at: float, gain: float = 1.0):
        """Layer that survives gaps (risers/shouts that live inside a drop gap)."""
        self.post.append((y, at, gain))

    def master(self, out_wav: Path, end_seconds: float):
        r = int(0.006 * SR)
        for t0, t1 in self.gaps:
            i0, i1 = int(t0 * SR), int(t1 * SR)
            self.buf[i0 - r: i0] *= np.linspace(1, 0, r)[:, None]
            self.buf[i0:i1] = 0
            self.buf[i1: i1 + r] *= np.linspace(0, 1, r)[:, None]
        for y_, at, g_ in self.post:
            self.add(y_, at, g_)
        y = self.buf[: int(end_seconds * SR)].copy()
        nf = int(1.5 * SR)
        y[-nf:] *= np.linspace(1, 0, nf)[:, None] ** 2  # the set always ends on a fade, never a hard stop
        board = Pedalboard([])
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
