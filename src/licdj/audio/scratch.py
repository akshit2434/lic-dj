"""Turntable scratching: a hand moves the record, the other hand works the crossfader, a needle plays what is left.

Numbers come from measured DJs (Hansen 2002; Hansen & Bresin 2003; Hansen, Fabiani & Bresin 2009, KTH), technique shapes from the
Turntablist Transcription Method guide, and both were checked against spectrograms of KTH's recordings:
  - every stroke is an arch: pitch and loudness swell as the hand speeds up and die as it stops. That swoop IS the scratch. Strokes at
    constant speed with hard gaps sound like a buffering glitch
  - a stroke takes about 0.2 s, so push + pull is about a beat; half beats are the fast accents
  - the word is let go and heard at normal speed first (and now and then), otherwise nobody knows what is being scratched
  - fader cuts are short clicks in the arch, long silences are rare
  - no echo or reverb: the sound stops when the hand does
"""
import numpy as np
from scipy.signal import bilinear, butter, lfilter, resample_poly, sosfilt, sosfiltfilt

from ..paths import SR

OS = 2                  # the sample is read at twice the rate, then filtered down: fast strokes stay clean
HAND_S = 0.024          # nothing the hand does is sharper than this
FADER_S = 0.0015
CLICK_S = 0.018         # how long a fader click keeps the sound off
EARLY_S = 0.012         # the record turns a touch before the beat, so the sound is there on it

# A phrase is a list of (technique, beats), 4 beats in all. It says the word first, then plays with it.
PHRASES = {
    "baby":       [("release", 1), ("baby", 1), ("baby", .5), ("baby", .5), ("release", 1)],
    "chirps":     [("release", 1), ("baby", 1), ("chirp", 1), ("chirp", .5), ("baby", .5)],
    "flares":     [("release", 1), ("flare", 1), ("baby", .5), ("baby", .5), ("flare2", 1)],
    "tears":      [("release", 1), ("tear", 1), ("baby", 1), ("baby", .5), ("chirp", .5)],
    "transform":  [("release", 1), ("baby", 1), ("transform", 2)],
    "crab":       [("release", 1), ("baby", 1), ("crab", 1), ("baby", .5), ("baby", .5)],
    "drop":       [("release", 1), ("baby", .5), ("baby", .5), ("release", 1), ("chirp", 1)],
    "crab_build": [("release", 1), ("crab", 1), ("crab", 1), ("baby", .5), ("baby", .5)],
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


def cut_sample(y: np.ndarray, start: float, rng, length: float = 0.75, breath: float = 0.3) -> np.ndarray:
    """Press a syllable (mono) onto the record: hard start, even level, the room sound of the original recording cut off."""
    i = max(0, int(start * SR))
    x = y[i: i + int(length * SR)]
    x = (x.mean(1) if x.ndim > 1 else x).astype(np.float64)
    if len(x) < int(0.1 * SR) or np.abs(x).max() < 1e-4:
        return np.zeros(int(length * SR))
    x = sosfiltfilt(butter(2, 130, btype="highpass", fs=SR, output="sos"), x)
    env = np.sqrt(np.convolve(x ** 2, np.ones(882) / 882, mode="same")) + 1e-9
    hot = np.flatnonzero(env > 0.3 * env[: int(0.3 * SR)].max())[0]         # skip the soft run-up, start where it speaks
    x, env = x[hot:], env[hot:]
    x = x * (env.max() / np.maximum(env, 0.12 * env.max())) ** 0.35 * (env > 0.05 * env.max())
    w = _breath(x, rng)
    x = x / (np.std(x) + 1e-9) * (1 - breath) + w / (np.std(w) + 1e-9) * breath
    n, tail = len(x), int(0.08 * SR)
    x[:44] *= np.linspace(0, 1, 44)
    x[n - min(n, tail):] *= np.linspace(1, 0, min(n, tail)) ** 2
    return x / np.abs(x).max()


def best_syllable(song, words) -> dict:
    """Which of these words scratches best: a hard, loud start, and a sound that then lasts (a stroke needs something to move over)."""
    v, best, best_s = song.audio(["vocals"]), None, -1e9
    for w in words:
        w = song.refine_onset(dict(w))
        x = v[max(0, int(w["start"] * SR)): int((w["start"] + 0.45) * SR)].mean(1)
        if len(x) < 4096:
            continue
        e = np.sqrt((x[: len(x) // 441 * 441].reshape(-1, 441) ** 2).mean(1)) + 1e-9
        p = np.abs(np.fft.rfft(x * np.hanning(len(x)))) ** 2 + 1e-12
        f = np.fft.rfftfreq(len(x), 1 / SR)
        p = p[(f > 200) & (f < 8000)]
        flat = np.log(np.exp(np.log(p).mean()) / p.mean())
        s = 20 * np.log10(e.max()) + flat + 12 * float(e[:8].max() / e.max()) - 25 * float((e < 0.15 * e.max()).mean())
        if s > best_s:
            best, best_s = w, s
    return best or song.refine_onset(dict(words[0]))


# ----------------------------------------------------------------------------- the hands
def _cell(tech, t0, d, beat, rng):
    """One technique: ([(start, end, mean record speed)], [(fader opens, fader closes)])."""
    sp = float(np.clip(1.2 * rng.uniform(0.9, 1.1), 0.9, 1.4))
    sp *= min(1.0, 0.36 / (0.5 * d))                            # a slow song means slow strokes, not longer sounds
    t1, h = t0 + d, t0 + d * 0.52
    push = [(t0, h, sp), (h, t1, -sp * (h - t0) / (t1 - h))]    # always returns to where it started
    c = CLICK_S / 2

    def clicked(a, b, at):
        cuts = [a] + [x for q in at for x in (a + (b - a) * q - c, a + (b - a) * q + c)] + [b]
        return list(zip(cuts[::2], cuts[1::2]))

    if tech == "baby":
        return push, [(t0, t1)]
    if tech == "chirp":             # the fader hides the turn at the top, and only that
        return push, [(t0, h - 0.16 * (h - t0)), (h + 0.16 * (t1 - h), t1)]
    if tech == "flare":             # one click inside the push, one inside the pull; both turns are heard
        return push, clicked(t0, h, [0.5]) + clicked(h, t1, [0.5])
    if tech == "flare2":
        return push, clicked(t0, h, [0.36, 0.66]) + clicked(h, t1, [0.36, 0.66])
    if tech == "tear":              # one push, two pulls with a stop between them
        a, b = t0 + d * 0.44, t0 + d * 0.72
        v = -sp * (a - t0) / (t1 - a)
        return [(t0, a, sp), (a, b, v), (b, t1, v)], [(t0, t1)]
    if tech == "crab":              # the fingers roll over the fader while the record moves fast: clicks close together, a whole pull back
        k = 3 if h - t0 > 0.17 else 2
        return push, clicked(t0, h, np.linspace(0.28, 0.76, k)) + [(h, t1)]
    if tech == "transform":         # the word plays slowly forward and back, the fader taps a rhythm on it
        gates, t, u = [], t0, beat / 4
        for s in (2, 1, 1, 2, 1, 1):
            gates.append((t, t + s * u - min(0.35 * u, 0.045)))
            t += s * u
        m = t0 + d / 2
        v = min(1.0, 0.6 / (d / 2))
        return [(t0, m, v), (m, t1, -v)], gates
    if tech == "release":           # let go: the word plays as it is, then is caught and pulled back unheard
        e = t0 + max(0.8 * d, d - 0.12)
        return [(t0, e, 1.0), (e, t1, -(e - t0) / (t1 - e))], [(t0, e - 0.02)]
    raise ValueError(tech)


def gesture(phrase, beat, rng):
    """(record speed at every output sample, fader 0..1) for a phrase; both at SR * OS, with the early start cut off."""
    fs, total = SR * OS, sum(d for _, d in phrase) * beat
    n, pre = int(total * fs), int(EARLY_S * fs)
    vel, gate = np.zeros(n + 2 * pre), np.zeros(n)
    t = 0.0
    for k, (tech, d) in enumerate(phrase):
        loose = rng.normal(0, 0.003) if k else 0.0              # nobody is a machine
        strokes, opens = _cell(tech, t + loose, d * beat - loose, beat, rng)
        for a, b, v in strokes:
            i, j = max(0, int(a * fs)), int(b * fs)
            s = np.ones(max(0, j - i))
            if tech not in ("release", "transform"):            # the arch
                s = np.sin(np.pi * (np.arange(j - i) + 0.5) / (j - i)) ** 0.9
            vel[i:j] = (v * s / s.mean())[: len(vel[i:j])]
        for a, b in opens:
            gate[max(0, int(a * fs)): max(0, int(b * fs))] = 1.0
        t += d * beat
    vel[n:] = vel[n - 1]
    w = np.hanning(int(HAND_S * fs))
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
    pick = np.digitize(sp, (1.3, 2.0))
    for q, lay in enumerate(layers):
        m = ok & (pick == q)
        j, f = i[m], fr[m]
        p0, p1, p2, p3 = lay[j - 1], lay[j], lay[j + 1], lay[j + 2]
        out[m] = p1 + 0.5 * f * (p2 - p0 + f * (2 * p0 - 5 * p1 + 4 * p2 - p3 + f * (3 * (p1 - p2) + p3 - p0)))
    out = lfilter(b, a, out * sp)[pre:]                         # a needle's output follows the speed of the groove
    out = out[: len(gate)] * gate[: len(out)]
    out = resample_poly(out, 1, OS)
    out = sosfilt(butter(2, 160, btype="highpass", fs=SR, output="sos"), out)
    out = np.tanh(0.9 * out / (np.percentile(np.abs(out), 99.5) + 1e-9)) / np.tanh(0.9)     # catches stray peaks only
    r = int(0.003 * SR)
    out[-r:] *= np.linspace(1, 0, r)
    return np.repeat((out * gain)[:, None], 2, axis=1).astype(np.float32)
