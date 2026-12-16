"""Turntable scratching: a hand moves the record, the other hand works the crossfader, a needle plays what is left.

Numbers come from measured DJs (Hansen 2002; Hansen & Bresin 2003; Hansen, Fabiani & Bresin 2009, KTH) and technique shapes from
the Turntablist Transcription Method guide:
  - the record moves at about normal speed (0.65-1.5x for most strokes), pull-backs about 11% faster than pushes
  - strokes stay at the start of the sample, so faster strokes are shorter, not squeaky
  - 5-6 tones a second, half of them under 1/16 note, sound only 55-70% of the time
  - the record is already moving (~50 ms) when the fader opens, so cuts start hard; the fader is a switch, not a fade
  - techniques are mixed within a phrase, never one repeated
  - no echo or reverb: the sound has to stop when the hand does
"""
import numpy as np
from scipy.signal import bilinear, butter, lfilter, resample_poly, sosfilt, sosfiltfilt

from .engine import SR

OS = 2                  # the sample is read at twice the rate, then filtered down: fast strokes stay clean
SMOOTH = {"baby", "tear"}
HAND_S = 0.030          # how long the hand needs to turn the record around
FADER_S = 0.0015
CLICK_S = 0.020         # how long a fader click keeps the sound off
EARLY_S = 0.012         # the record turns a touch before the beat, so the sound is at full speed on it

# A phrase is a list of (technique, beats). Each adds up to 4 and has a rhythm of its own.
PHRASES = {
    "flares":     [("flare", 1), ("chirp", .5), ("chirp", .5), ("flare2", 1), ("stab", .5), ("stab", .5)],
    "chirps":     [("chirp", .5), ("chirp", .5), ("stab", .25), ("stab", .25), ("chirp", .5), ("chirp", .5), ("chirp", .5), ("tear", 1)],
    "tresillo":   [("stab", .75), ("stab", .75), ("chirp", .5), ("stab", .75), ("stab", .75), ("crab", .5)],
    "transform":  [("transform", 2), ("chirp", .5), ("chirp", .5), ("crab", .5), ("stab", .5)],
    "baby":       [("baby", .5), ("baby", .5), ("stab", .5), ("stab", .5), ("baby", .5), ("baby", .5), ("tear", 1)],
    "crab":       [("crab", .5), ("stab", .5), ("crab", .5), ("chirp", .5), ("crab", .5), ("crab", .5), ("flare", .5), ("stab", .5)],
    "crab_build": [("stab", .5), ("crab", .5), ("stab", .5), ("crab", .5), ("crab", .5), ("crab", .5), ("crab", .5), ("crab", .5)],
    "scribble":   [("stab", .5), ("chirp", .5), ("scribble", 1), ("stab", .5), ("chirp", .5), ("crab", .5), ("stab", .5)],
    "drop":       [("release", 1), ("chirp", .5), ("chirp", .5), ("release", 1), ("flare", .5), ("crab", .5)],
}


# ----------------------------------------------------------------------------- the record
def _riaa():
    """Playback equaliser of a phono preamp. A record pulled at another speed goes through it at the wrong place: that is the vinyl tone."""
    t1, t2, t3 = 3180e-6, 318e-6, 75e-6
    b, a = bilinear([t2, 1], np.polymul([t1, 1], [t3, 1]), fs=SR * OS)
    g = abs(np.polyval(b, np.exp(2j * np.pi * 1000 / (SR * OS))) / np.polyval(a, np.exp(2j * np.pi * 1000 / (SR * OS))))
    return b / g, a


def _breath(x, rng, n=256):
    """The same syllable whispered: same colour over time, no sung note. DJs scratch breathy or noisy sounds for a reason,
    a clear note turns into a siren when the record speeds up and slows down."""
    hop, win = n // 4, np.hanning(n)
    out, norm = np.zeros(len(x) + n), np.zeros(len(x) + n)
    p = np.r_[x, np.zeros(n)]
    for i in range(0, len(x), hop):
        mag = np.abs(np.fft.rfft(p[i:i + n] * win))
        out[i:i + n] += np.fft.irfft(mag ** 0.75 * np.exp(2j * np.pi * rng.random(len(mag))), n) * win
        norm[i:i + n] += win ** 2
    return out[:len(x)] / np.maximum(norm[:len(x)], 1e-3)


def cut_sample(y: np.ndarray, start: float, rng, length: float = 0.42, breath: float = 0.6) -> np.ndarray:
    """Press a syllable (mono) onto the record: hard start, even level, the room sound of the original recording cut off."""
    i = max(0, int(start * SR))
    x = y[i: i + int(length * SR)]
    x = (x.mean(1) if x.ndim > 1 else x).astype(np.float64)
    if len(x) < int(0.1 * SR) or np.abs(x).max() < 1e-4:
        return np.zeros(int(length * SR))
    x = sosfiltfilt(butter(2, 130, btype="highpass", fs=SR, output="sos"), x)
    env = np.sqrt(np.convolve(x ** 2, np.ones(882) / 882, mode="same")) + 1e-9
    hot = np.flatnonzero(env > 0.3 * env.max())[0]         # skip the soft run-up, start where it speaks
    x, env = x[hot:], env[hot:]
    x = x * (env.max() / np.maximum(env, 0.12 * env.max())) ** 0.7 * (env > 0.05 * env.max())
    w = _breath(x, rng)
    x = x / (np.std(x) + 1e-9) * (1 - breath) + w / (np.std(w) + 1e-9) * breath
    n, tail = len(x), int(0.08 * SR)
    x[:44] *= np.linspace(0, 1, 44)
    x[n - min(n, tail):] *= np.linspace(1, 0, min(n, tail)) ** 2
    return x / np.abs(x).max()


def best_syllable(song, words) -> dict:
    """Which of these words scratches best: a hard, loud start with a lot of consonant noise in it."""
    v, best, best_s = song.audio(["vocals"]), None, -1e9
    for w in words:
        w = song.refine_onset(dict(w))
        x = v[max(0, int(w["start"] * SR)): int((w["start"] + 0.3) * SR)].mean(1)
        if len(x) < 4096:
            continue
        e = np.sqrt((x[: len(x) // 441 * 441].reshape(-1, 441) ** 2).mean(1)) + 1e-9
        p = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2 + 1e-12
        f = np.fft.rfftfreq(len(x), 1 / SR)
        p = p[(f > 200) & (f < 8000)]
        flat = np.log(np.exp(np.log(p).mean()) / p.mean())
        s = 20 * np.log10(e.max()) + 2.0 * flat + 12 * float(e[:8].max() / e.max()) - 25 * float((e < 0.1 * e.max()).mean())
        if s > best_s:
            best, best_s = w, s
    return best or dict(words[0])


# ----------------------------------------------------------------------------- the hands
def _cell(tech, t0, d, beat, rng, last):
    """One technique: ([(start, end, record speed)], [(fader opens, fader closes)])."""
    sp = float(np.clip(1.25 * rng.uniform(0.9, 1.12), 0.8, 1.6))
    t1, h = t0 + d, t0 + d * 0.53
    back = -sp * (h - t0) / (t1 - h)                            # always returns to where it started
    push = [(t0, h, sp), (h, t1, back)]
    c = CLICK_S / 2

    def clicked(a, b, at):
        cuts = [a] + [x for q in at for x in (a + (b - a) * q - c, a + (b - a) * q + c)] + [b]
        return list(zip(cuts[::2], cuts[1::2]))

    if tech == "baby":
        return push, [(t0, t1)]
    if tech == "stab":              # short push, silent return
        e = t0 + min(0.6 * d, 0.16)
        return [(t0, e + 0.03, sp * 1.15), (e + 0.03, t1, -sp * 1.15 * (e + 0.03 - t0) / (t1 - e - 0.03))], [(t0, e)]
    if tech == "chirp":             # the fader hides the turn of the record
        return push, [(t0, t0 + (h - t0) * 0.66), (h + (t1 - h) * 0.40, t1 - 0.012)]
    if tech == "flare":             # one click inside the push, one inside the pull; both turns are heard
        return push, clicked(t0, h, [0.5]) + clicked(h, t1, [0.5])
    if tech == "flare2":
        return push, clicked(t0, h, [0.36, 0.68]) + clicked(h, t1, [0.36, 0.68])
    if tech == "tear":              # one push, two pulls with a stop between them
        a, b = t0 + d * 0.45, t0 + d * 0.72
        v = -sp * (a - t0) / ((t1 - a) * 0.84)
        gap = (t1 - a) * 0.08
        return [(t0, a, sp), (a, b - gap, v), (b - gap, b + gap, 0.0), (b + gap, t1, v)], [(t0, a + 0.004), (a + 0.004, t1)]
    if tech == "crab":              # three or four fingers drum the fader open within one quick push, the last one rings
        k = 4 if d * 0.62 > 0.17 else 3
        e = t0 + min(0.62 * d, 0.22)
        u = (e - t0) / (k + 0.5)
        gates = [(t0 + j * u, t0 + j * u + u * 0.58) for j in range(k - 1)] + [(t0 + (k - 1) * u, e)]
        return [(t0, e + 0.02, sp), (e + 0.02, t1, -sp * (e + 0.02 - t0) / (t1 - e - 0.02))], gates
    if tech == "transform":         # slow strokes, the fader taps a rhythm: long short-short long short-short
        u = beat / 4
        gates, t = [], t0
        for s in [1, 1, 2, 1, 1, 2]:
            gates.append((t, t + s * u * 0.55))
            t += s * u
        m = t0 + d / 2
        return [(t0, m, 0.75), (m, t1, -0.75)], [(a, b) for a, b in gates if b <= t1]
    if tech == "scribble":          # the arm tenses: tiny, very fast pushes
        n = max(4, int(round(d / 0.075))) // 2 * 2
        s = np.linspace(t0, t1, n + 1)
        return [(a, b, 1.5 if j % 2 == 0 else -1.5) for j, (a, b) in enumerate(zip(s[:-1], s[1:]))], [(t0, t1 - 0.02)]
    if tech == "release":           # let go: the sample plays as it is, then is caught and pulled back unheard
        e = t0 + min(0.72 * d, 0.34)
        return [(t0, e, 1.0), (e, t1, -(e - t0) / (t1 - e))], [(t0, e - 0.01)]
    raise ValueError(tech)


def gesture(phrase, beat, rng):
    """(record speed at every output sample, fader 0..1) for a phrase; both at SR * OS, with the early start cut off."""
    fs, total = SR * OS, sum(d for _, d in phrase) * beat
    n, pre = int(total * fs), int(EARLY_S * fs)
    vel, gate = np.zeros(n + 2 * pre), np.zeros(n)
    t = 0.0
    for k, (tech, d) in enumerate(phrase):
        loose = rng.normal(0, 0.002) if k else 0.0              # nobody is a machine
        strokes, opens = _cell(tech, t + loose, d * beat - loose, beat, rng, k == len(phrase) - 1)
        for a, b, v in strokes:
            i, j = max(0, int(a * fs)), int(b * fs)
            vel[i:j] = v
            if tech in SMOOTH and j > i:                        # the turns are heard: speed swells and dies like an arm does
                s = np.minimum(1.0, 1.7 * np.sin(np.pi * (np.arange(j - i) + 0.5) / (j - i)))
                vel[i:j] *= s / s.mean()
        for a, b in opens:
            gate[max(0, int(a * fs)): max(0, int(b * fs))] = 1.0
        t += d * beat
    vel[n:] = vel[n - 1]
    w = np.hanning(int((0.014 if all(p[0] == "scribble" for p in phrase) else HAND_S) * fs))
    vel = np.convolve(np.r_[np.full(len(w), vel[0]), vel], w / w.sum(), mode="same")[len(w):]
    k = int(FADER_S * fs)
    gate = np.convolve(np.r_[np.zeros(k), gate, np.zeros(k)], np.ones(k) / k, mode="same")[k:-k]
    return vel[: n + pre], gate, pre


def scratch(sample: np.ndarray, beat: float, phrase="flares", rng=None, gain: float = 0.9) -> np.ndarray:
    """Scratch a `cut_sample` for one phrase. `beat` is seconds per beat. Stereo, starts on the beat, ends exactly with the phrase."""
    rng = rng or np.random.default_rng(0)
    cells = PHRASES[phrase] if isinstance(phrase, str) else phrase
    vel, gate, pre = gesture(cells, beat, rng)
    if np.abs(sample).max() < 1e-6:
        return np.zeros((len(gate) // OS, 2), np.float32)
    b, a = _riaa()
    groove = lfilter(a, b, resample_poly(sample, OS, 1))        # cut to vinyl
    sos = [None] + [butter(4, 19000 / r, fs=SR * OS, output="sos") for r in (1.5, 2.5)]
    layers = [groove if s is None else sosfiltfilt(s, groove) for s in sos]
    pos = np.cumsum(vel)
    # each phrase starts on the attack; a stroke that comes back too far just runs into the silence before it
    pos = pos - pos[pre]
    drift = np.linspace(0, pos[-1], len(pos))
    pos = pos - drift
    sp = np.abs(vel)
    out = np.zeros(len(pos))
    i = np.floor(pos).astype(int)
    ok, fr = (i >= 1) & (i < len(groove) - 2), pos - i
    pick = np.digitize(sp, (1.2, 2.0))
    for q, lay in enumerate(layers):
        m = ok & (pick == q)
        j, f = i[m], fr[m]
        p0, p1, p2, p3 = lay[j - 1], lay[j], lay[j + 1], lay[j + 2]
        out[m] = p1 + 0.5 * f * (p2 - p0 + f * (2 * p0 - 5 * p1 + 4 * p2 - p3 + f * (3 * (p1 - p2) + p3 - p0)))
    out = lfilter(b, a, out * sp)[pre:]                         # a needle's output follows the speed of the groove
    out = out[: len(gate)] * gate[: len(out)]
    out = resample_poly(out, 1, OS)
    out = sosfilt(butter(2, 160, btype="highpass", fs=SR, output="sos"), out)
    out = np.tanh(1.6 * out / (np.percentile(np.abs(out), 99.5) + 1e-9)) / np.tanh(1.6)     # mixer driven a little
    r = int(0.003 * SR)
    out[-r:] *= np.linspace(1, 0, r)
    return np.repeat((out * gain)[:, None], 2, axis=1).astype(np.float32)
