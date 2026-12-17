"""Big moments: word loops, the DJ solo, melts and fake drops."""
from __future__ import annotations

import numpy as np
from pedalboard import Pedalboard, Reverb

from ..audio.drums import drum_layer, fill, kick
from ..audio.dsp import apply_fx, fade, short_rms
from ..audio.fx import boom, crash, noise_riser, reverse_cymbal
from ..audio.melt import MELT_CURVES, melt
from ..audio.scratch import best_syllable
from ..grid import _at
from ..paths import SR
from ..theory import tempo_ratio
from .catalog import SOLO_BARS
from .listen import B, best_loop, first_hook, full_beat, hook_line, strong_word, tonic_hz

# how a word loop says its word: (what it sounds like: whole, half, quarter; note lengths in beats)
WORD_LOOPS = (("{w}... {w}... {h}-{h}-{q}-{q}", [2, 2, 1, 1, 1, 1] + [0.5] * 8 + [1, 1]),
              ("{w} {w} {w}!  {h}-{h} {w}!", [1, 1, 2, 1, 1, 2, 0.5, 0.5, 1, 0.5, 0.5, 1, 1, 1]),
              ("{w}... {w}, {w}, {q}-{q}-{q}", [2, 2, 2, 2, 1, 1] + [1 / 3] * 6 + [0.25] * 8))


class BigMoments:
    """The moments everything stops for. Mixed into SetRenderer."""

    def word_just_heard(self, a):
        """The strongest word of the last sung lines (or one beat, if nobody sang): (word, its stems, its sound, gain).
        The word carries the moment, so it is made as loud as the song was."""
        sA, cA = self.songs[a.slug], self.cues[a.slug]
        ln = hook_line(cA, a.exit - 4, a.exit) or hook_line(cA, a.exit - 8, a.exit) or first_hook(cA)
        if ln:
            w, stems = sA.refine_onset(dict(strong_word(sA, ln))), ("vocals",)
            w["end"] = min(max(w["end"], w["start"] + 0.35), w["start"] + 1.1)
        else:
            k = self.sbeat(a.slug, a.exit - 1)
            w, stems = {"start": sA.beats[k], "end": sA.beats[k + 1], "roman": "(beat)"}, None
        v = sA.audio(list(stems) if stems else None)[int(w["start"] * SR): int(w["end"] * SR)]
        i = int(sA.beats[self.sbeat(a.slug, max(0, a.exit - 4))] * SR)
        ref = np.sqrt(np.mean(sA.audio(None)[i: i + 6 * SR] ** 2))
        return w, stems, v, float(np.clip(0.95 * ref / (np.percentile(short_rms(v), 85) + 1e-6), 0.7, 2.6))

    def word_loop(self, a, b):
        """The word the crowd just heard, again and again: whole, then halves, then chopped, climbing three semitones while the beat closes
        down underneath. For the last two beats the music is gone and the word is said once, alone. Then the drop."""
        mix, g, rng = self.mix, self.g, self.rng
        sA, cA, cB = self.songs[a.slug], self.cues[a.slug], self.cues[b.slug]
        m = self.m[a.slug]["exit"]
        w, stems, v, gain = self.word_just_heard(a)
        name, pattern = WORD_LOOPS[int(rng.integers(len(WORD_LOOPS)))]
        r = w["roman"]
        text = name.format(w=r, h=r[: max(3, len(r) * 2 // 3)], q=r[: max(2, len(r) // 3)])
        # the beat stays for two bars behind a closing filter, then only a pulse and the snares
        bed = best_loop(sA, a.exit - 2, ["drums"])
        near = tempo_ratio(cA["bpm"], cB["bpm"]) <= 0.2
        if near:
            mix.place(sA, self.sbeat(a.slug, bed), 8, g, B(m), stems=["drums"], lp=(14000, 400), gain=0.9, lyrics=False, label=f"{cA['title']} drums closing")
        mix.place(sA, self.sbeat(a.slug, a.exit), 8, g, B(m), stems=["bass", "other"], lp=(5000, 250), env=[(0, 0.7), (8, 0)], lyrics=False, label=f"{cA['title']} music leaves")
        for q in range(0 if not near else 8, 14):
            mix.add(kick(0.28 + 0.015 * q, f0=110, f1=44, decay=0.35), g[B(m) + q])
        fill(mix, g, B(m + 4), "snare", n_beats=8, gain=0.8)
        mix.stutter(sA, w, g, B(m), pattern, stems=stems, gain=gain, pitch_rise=3.0, label=f"WORD LOOP: '{text}' (just heard)")
        hall = Pedalboard([Reverb(room_size=0.9, wet_level=0.35, dry_level=0.0)])
        say = fade(v, int(0.004 * SR), int(0.04 * SR))
        for q in (0, 4):
            mix.add(apply_fx(say, hall, tail_s=2.0), g[B(m) + q], sA.gain * gain * 0.6)
        mix.add(noise_riser(g[B(m + 4)] - g[B(m)], gain=0.3), g[B(m)])
        # last two beats: just the word, big and in the clear
        p = g[B(m + 4) - 2]
        mix.gap(p, g[B(m + 4)], f"ALONE: '{r}', then the drop")
        mix.add_post(apply_fx(say, Pedalboard([Reverb(room_size=0.8, wet_level=0.3, dry_level=1.0)]), tail_s=1.5), p - 0.004, sA.gain * gain * 1.05)
        rc = reverse_cymbal(g[B(m + 4)] - p, gain=0.28)
        mix.add_post(rc, g[B(m + 4)] - len(rc) / SR)
        self.payoff(m + 4, b.slug, fill_kind=None)
        mix.add(boom(tonic_hz(cB, 32.7), 2.0, 0.6), g[B(m + 4)])

    def dj_solo(self, a, b):
        """The DJ plays with the word just heard on top of A's groove, faster over a beat that speeds towards B, then B's drums and riff
        alone, then the drop. The beat never stops: an earlier version went quiet for half a minute and killed the party."""
        mix, g = self.mix, self.g
        sA, cA, cB, sB = self.songs[a.slug], self.cues[a.slug], self.cues[b.slug], self.songs[b.slug]
        a1, a2, b1 = SOLO_BARS
        m = self.m[a.slug]["exit"]
        mid, mb, pay = m + a1, m + a1 + a2, m + a1 + a2 + b1
        w, stems, _, gain = self.word_just_heard(a)
        bed = self.sbeat(a.slug, best_loop(sA, a.exit - 2, ["drums"]))
        mix.place(sA, bed, B(a1), g, B(m), stems=["drums", "bass", "other"], gain=0.85, lyrics=False, label=f"{cA['title']} groove, no voice")
        if tempo_ratio(cA["bpm"], cB["bpm"]) <= 0.2:
            mix.place(sA, bed, B(a2), g, B(mid), stems=["drums"], hp=(30, 500), gain=0.9, lyrics=False, label=f"{cA['title']} drums thinning out")
        drum_layer(mix, g, B(mid), a2, "four", level=0.8, fade_bars=0, label="DJ DRUMS carry the tempo over")
        mix.stutter(sA, w, g, B(m), [2, 1, 1, 2, 1, 1] + [1, 1, 0.5, 0.5, 1] + [0.5] * 8, stems=stems, gain=gain,
                    label=f"DJ SOLO: '{w['roman']}' over the groove, then faster")
        mix.add(noise_riser(g[B(mb)] - g[B(mid)], gain=0.22), g[B(mid)])
        fill(mix, g, B(mb), "snare", n_beats=4, gain=0.6)
        # B's beat arrives with a hit of its own, its riff opens up over four bars
        mix.add(crash(gain=0.18), g[B(mb)])
        mix.add(boom(tonic_hz(cB, 32.7), 1.2, 0.5), g[B(mb)])
        self.beats_only(b.slug, b.pay, b1, B(mb), env=((0, 1), (1, 1)), label=f"{cB['title']} BEATS ONLY")
        drum_layer(mix, g, B(mb), b1, self.style_for(b.slug), level=0.8, fade_bars=0, label="DJ DRUMS under the beat-only section")
        mix.place(sB, self.sbeat(b.slug, b.pay), B(b1), g, B(mb), stems=["other"], hp=(1200, 120), env=[(0, 0.4), (B(b1), 0.9)], lyrics=False,
                  label=f"{cB['title']} riff opening up")
        mix.event(g[B(mb)], "solo", f"{cB['title']}'s beat and riff, then the drop", end=g[B(pay)], slug=b.slug)
        self.payoff(pay, b.slug)

    def melt_source(self, slug, kind, bar, scratched=False):
        """(audio, anchor sample, how long the repeated bit lasts, name) for the bit that will repeat, heard just before source bar `bar`."""
        s, c = self.songs[slug], self.cues[slug]
        ln = hook_line(c, bar - 8, bar) or first_hook(c)
        if kind == "word" and ln:
            w = self.melt_word = best_syllable(s, ln["words"]) if scratched else s.refine_onset(dict(ln["words"][0]))
            return s.audio(["vocals"]), int((w["start"] - 0.015) * SR), min(0.7, max(0.35, w["end"] - w["start"] + 0.05)), f"'{w['roman']}'"
        self.melt_word = None
        k = full_beat(s, bar - 1, ["other"] if kind == "riff" else None)
        i = max(0, int((s.beats[k] - 0.005) * SR))
        y = s.audio(None)
        if kind == "riff":
            riff, n = s.audio(["other"]), int(60 / c["bpm"] * SR)
            if np.std(riff[i: i + n]) > 0.3 * np.std(y[i: i + n]):      # otherwise there is no riff here to repeat
                y = riff
            else:
                kind = "mix"
        return y, i, 4 * 60 / c["bpm"], "the riff" if kind == "riff" else "the beat"

    def lay_melt(self, slug, kind, bar, at_beat, steps, note_beats, f_note, path, climb, level, post=False, wet=0.3, drop=None, scratched=False):
        """Render a melt whose first repeat falls on master beat at_beat. Returns (time the note starts, its end, what repeats)."""
        g = self.g
        y, anchor, dur, name = self.melt_source(slug, kind, bar, scratched)
        pos = at_beat + np.r_[0, np.cumsum(steps)]
        t0 = _at(g, pos[0])
        t_note, t_end = _at(g, float(round(pos[-1], 6))), _at(g, float(round(pos[-1] + note_beats, 6)))
        out = melt(y, anchor, dur, [_at(g, float(p)) - t0 for p in pos[:-1]], t_note - t0, t_end - t0, f_note, path, climb)
        # loudness follows the song that was playing, not how loud this one word happened to be
        refs = []
        for sl, at in [(slug, bar - 4)] + ([drop] if drop else []):
            so = self.songs[sl]
            i = int(so.beats[self.sbeat(sl, max(0, at))] * SR)
            refs.append(np.sqrt(np.mean(so.audio(None)[i: i + 6 * SR] ** 2)) * so.gain)
        ref = min(refs)     # never louder than what it drops into
        out *= min(8.0, level * ref / (np.percentile(short_rms(out), 95) + 1e-6))
        n_note = int((t_note - t0) * SR)
        out[n_note:] *= min(1.0, 0.8 * level * ref / (np.sqrt(np.mean(out[n_note:] ** 2)) + 1e-6))
        out *= np.linspace(0.75, 1.0, len(out))[:, None].astype(np.float32)     # keeps growing, but the drop stays the loudest moment
        if wet:
            out = apply_fx(out, Pedalboard([Reverb(room_size=0.85, wet_level=wet, dry_level=1.0)]), tail_s=1.5)
        (self.mix.add_post if post else self.mix.add)(out, t0)
        return t_note, t_end, name

    def melt_device(self, a, b):
        """The insane drops: see MELT. Repeats on A's tempo, then the note (which has no tempo, so it hides the tempo jump),
        which runs into the drop (or into a scratch or a second wind-up that does). No dead air anywhere."""
        mix, g = self.mix, self.g
        sA, cA, cB = self.songs[a.slug], self.cues[a.slug], self.cues[b.slug]
        sp, dev = self.spec[b.slug], a.device
        m, n = self.m[a.slug]["exit"], sp["bars"]
        ka = self.sbeat(a.slug, a.exit)
        note_b, _ = sp["tail"]
        p_tail, p_pay = B(m + n), B(self.m[b.slug]["pay"])
        steps = MELT_CURVES[sp["curve"]](n)
        f = tonic_hz(cB)

        # behind the repeats
        if sp["bed"] == "loud":
            stems = ["bass", "other"] if sp["src"] == "mix" else ["drums", "bass", "other"]
            for k in range(0, n, 2):
                mix.place(sA, ka, 8, g, B(m + k), stems=stems if k == 0 else ["drums"], hp=(40 + 250 * k, 400 + 500 * k), gain=0.6, lyrics=False,
                          label=f"{cA['title']} pushed up")
            pos = 0.0
            for st in steps:    # the kick chases the repeats until it is too fast to be a kick
                if st >= 0.24:
                    mix.add(kick(0.28 + 0.25 * pos / B(n), f0=150 + 10 * pos, decay=min(0.3, st * 0.35)), _at(g, B(m) + pos))
                pos += st
            fill(mix, g, p_tail, ["snare", "triplet"][int(sp["curve"] == "triplets")], n_beats=min(8, B(n)), gain=0.8)
        else:
            mix.place(sA, ka, 4, g, B(m), stems=["drums", "bass", "other"], lp=(7000, 250), env=[(0, 0.9), (4, 0)], lyrics=False,
                      label=f"{cA['title']} music vanishes")
            if sp["bed"] == "under":
                for k in range(n):
                    mix.place(sA, ka, 4, g, B(m + k), stems=["other"], lp=(700 + 250 * k, 900 + 250 * k), gain=0.45, fade_in=0.1, fade_out=0.1,
                              lyrics=False, label="muffled loop")
                    mix.add(kick(0.3, f0=110, f1=42, decay=0.4), g[B(m + k)])
        t_note, t_end, name = self.lay_melt(a.slug, sp["src"], a.exit, B(m), steps, note_b, f, sp["path"], sp["climb"],
                                            0.75 if sp["bed"] == "loud" else 0.85, wet=0.0 if dev == "crab_drop" else 0.12 if sp["src"] == "mix" else 0.3, drop=(b.slug, b.pay), scratched=dev == "crab_drop")
        mix.add(noise_riser(g[p_pay] - g[B(m)], gain=0.22 if sp["bed"] == "loud" else 0.16), g[B(m)])
        how = {"up": "climbs", "down": "dives into the bass", "hold": "holds"}[sp["path"]]
        mix.event(g[B(m)], "solo", f"SPEED UP ({sp['curve']}): {name} repeats faster and faster", end=t_note, slug=a.slug)
        mix.event(t_note, "riser", f"ONE NOTE: the repeats fuse into {cB['key']['tonic']} and it {how}", end=t_end, slug=b.slug)

        # the last bar
        t_pay = g[p_pay]
        if dev in ("crab_drop", "fake_drop"):   # B's own beat opens up under the scratch / second wind-up
            mix.place(self.songs[b.slug], self.sbeat(b.slug, b.pay), 4, g, p_pay - 4, stems=["drums", "other"],
                      hp=(700, 200) if dev == "crab_drop" else (2500, 300), env=[(0, 0.6), (4, 1.0)], lyrics=False, label=f"{cB['title']} opening up")
        if dev == "crab_drop":
            # the wind-up has just stopped: without a pulse the scratch hangs in thin air and sounds like an error
            drum_layer(mix, g, p_pay - 4, 1, "four", level=0.7, fade_bars=0, label="DJ DRUMS under the crab scratch")
            fill(mix, g, p_pay, "snare", n_beats=4, gain=0.45)
            self.scratch(a.slug, a.exit, p_pay - 4, phrase="crab_build", post=True, into=" into the drop", word=self.melt_word)
        elif dev == "fake_drop":    # everyone expects it here... B's voice instead, winds up again, and then it lands
            kind = "word" if first_hook(cB) else "mix"
            _, _, nm = self.lay_melt(b.slug, kind, b.pay + 8, p_tail + 4, [1, 0.5, 0.5, 0.25, 0.25] + [0.125] * 4, 1.0, f, "up", 5, 0.8, post=True)
            mix.event(g[p_tail + 4], "tease", f"FAKE DROP: {cB['title']}'s {nm} teases, winds up again", end=t_pay, slug=b.slug)
        rc = reverse_cymbal(g[p_pay] - g[p_pay - 2], gain=0.25)
        mix.add_post(rc, t_pay - len(rc) / SR)

        if sp["drop"] == "bass":
            f_sub = tonic_hz(cB, 32.7)
            for k, (bar, gn) in enumerate(((0, 0.8), (2, 0.6))):
                mix.add(boom(f_sub, 2.4, gn), g[p_pay + B(bar)])
            mix.event(t_pay, "drums", "FULL BASS: long 808 under the drop", end=g[min(g.n, p_pay + 12)], slug=b.slug)
        self.payoff(self.m[b.slug]["pay"], b.slug, fill_kind=None)
