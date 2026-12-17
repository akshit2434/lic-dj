"""Inside a song: sections, small moves at phrase ends, teasers of the next song."""
from __future__ import annotations

from pedalboard import Delay, Pedalboard, Reverb

from ..audio.drums import drum_layer, fill
from ..audio.dsp import apply_fx, fade
from ..audio.fx import boom, crash, noise_riser, reverse_cymbal, sub_drop
from ..paths import SR
from .listen import B, first_hook, full_beat, holes, hook_line, phrase_at, tonic_hz


class SongBody:
    """What happens inside a song: its sections, the small moves at phrase ends, teasers of the next song. Mixed into SetRenderer."""

    def body(self, leg, nxt):
        mix, g = self.mix, self.g
        s, c = self.songs[leg.slug], self.cues[leg.slug]
        mb = self.m[leg.slug]["pay"]
        if leg.egg and leg.egg["kind"] == "drums" and holes(self.songs[nxt.slug], nxt.pay, 1, ["drums"]) > 0.3:
            leg.egg["kind"] = "riff"        # decided before the song makes room for the other drums, or its own bar would be missing
        for j, (src, n, tag) in enumerate(leg.body):
            mv = leg.moves.get(j)
            egg = leg.egg if leg.egg and leg.egg["chunk"] == j else None
            tail = {"drum_cut": 1, "filter_rise": 2, "hook_stutter": 1, "beat_roll": 1, "speed_up": 2}.get(mv, 0)
            if egg and egg["kind"] == "drums":
                tail = 1
            if tag == "skip":
                mix.event(g[B(mb)], "edit", f"SKIP THE VERSE: jump to the next {phrase_at(c, src)['label']}", slug=leg.slug)
            mix.place(s, self.sbeat(leg.slug, src), B(n - tail), g, B(mb), fade_in=0.03 if tag == "skip" else 0,
                      fade_out=0.08 if tail else (0.03 if j + 1 < len(leg.body) and leg.body[j + 1][2] == "skip" else 0),
                      label=f"{c['title']} {phrase_at(c, src)['label']}")
            t_end = B(mb + n)
            sb_tail = self.sbeat(leg.slug, src + n - tail)
            if mv == "drum_cut":
                mix.place(s, sb_tail, 4, g, t_end - 4, stems=["other", "vocals"], fade_in=0.08, label=f"{c['title']} drums out (1 bar)")
                mix.add(crash(gain=0.16), g[t_end])
                drum_layer(mix, g, t_end, 1, self.style_for(leg.slug), level=0.9, fade_bars=1, label="DJ DRUMS slam back (1 bar)")
                mix.event(g[t_end - 4], "move", "DRUM CUT: beat drops out for a bar, slams back", end=g[t_end], slug=leg.slug)
            elif mv == "filter_rise":
                mix.place(s, sb_tail, 8, g, t_end - 8, hp=(30, 1400), label=f"{c['title']} filter rise")
                fill(mix, g, t_end, ["snare", "triplet"][int(self.rng.integers(2))], n_beats=8, gain=0.75)
                mix.add(crash(gain=0.18), g[t_end])
                mix.add(sub_drop(gain=0.5), g[t_end])
                mix.event(g[t_end - 8], "move", "FILTER RISE into the next phrase", end=g[t_end], slug=leg.slug)
            elif mv == "bass_out":
                t0 = g[t_end - 4]
                mix.thin(t0, g[t_end], 400, label="BASS OUT: one bar, then it slams back")
                rc = reverse_cymbal(g[t_end] - t0, gain=0.3)
                mix.add_post(rc, g[t_end] - len(rc) / SR)
                mix.add(crash(gain=0.16), g[t_end])
            elif mv == "beat_roll":
                kr = full_beat(s, src + n - 1)
                w = {"start": s.beats[kr], "end": s.beats[kr] + g.beat_len(t_end - 4), "roman": "(beat)"}
                mix.stutter(s, w, g, t_end - 4, [1, 1, 0.5, 0.5, 0.25, 0.25, 0.25, 0.25], stems=None, gain=1.0, label="BEAT ROLL into the next phrase")
                mix.add(crash(gain=0.16), g[t_end])
            elif mv == "speed_up":
                self.speed_up(leg, src + n, t_end, sb_tail)
            elif mv == "scratch_fill":
                mix.place(s, sb_tail, 4, g, t_end - 4, stems=["drums", "bass"], fade_in=0.08, label=f"{c['title']} (beat under the scratch)", lyrics=False)
                mix.place(s, sb_tail, 4, g, t_end - 4, stems=["other"], fade_in=0.08, gain=0.6, label=f"{c['title']} (music under the scratch)", lyrics=False)
                self.scratch(leg.slug, src + n, t_end - 4)
                mix.add(crash(gain=0.14), g[t_end])
            elif mv == "hook_stutter":
                ln = hook_line(c, src + n - 2, src + n)
                mix.place(s, sb_tail, 4, g, t_end - 4, stems=["drums", "bass", "other"], fade_in=0.08, label=f"{c['title']} (vocals to stutter)", lyrics=False)
                w = s.refine_onset(dict(ln["words"][0]))
                mix.stutter(s, w, g, t_end - 4, [1, 1, 0.5, 0.5, 1], stems=("vocals",), gain=1.05, label=f"STUTTER '{w['roman']}' (hook just heard)")
                mix.add(crash(gain=0.14), g[t_end])
            if egg:
                self.easter_egg(leg, nxt, egg, t_end, sb_tail)
            mb += n

    def easter_egg(self, a, b, egg, t_end, sb_tail):
        """One bar of the next song slipped in early: its riff, its drums, or its hook word echoing."""
        mix, g = self.mix, self.g
        sA, cA, sB, cB = self.songs[a.slug], self.cues[a.slug], self.songs[b.slug], self.cues[b.slug]
        kind = egg["kind"]
        if kind == "riff":
            mix.place(sB, self.sbeat(b.slug, b.pay), 4, g, t_end - 4, stems=["other"], hp=(400, 250), gain=0.55, fade_in=0.5, fade_out=1,
                      lyrics=False, label=f"EGG: {cB['title']} riff")
            label = f"EASTER EGG: a bar of {cB['title']}'s riff slips in"
        elif kind == "drums":
            mix.place(sA, sb_tail, 4, g, t_end - 4, stems=["bass", "other", "vocals"], fade_in=0.08, label=f"{cA['title']} (drums swapped out)")
            mix.place(sB, self.sbeat(b.slug, b.pay), 4, g, t_end - 4, stems=["drums"], gain=0.9, fade_in=0.05, lyrics=False,
                      label=f"EGG: {cB['title']} drums")
            label = f"EASTER EGG: {cB['title']}'s beat plays under {cA['title']} for one bar"
        else:
            h = first_hook(cB)
            w = sB.refine_onset(dict(h["words"][0]))
            v = sB.audio(["vocals"])[int(w["start"] * SR): int((w["start"] + max(0.35, w["end"] - w["start"] + 0.08)) * SR)]
            beatA = g.beat_len(t_end - 1)
            tail = apply_fx(fade(v, 0, int(0.03 * SR)), Pedalboard([Delay(delay_seconds=beatA, feedback=0.45, mix=0.55),
                                                                    Reverb(room_size=0.7, wet_level=0.35, dry_level=0.9)]))
            mix.add(tail, g[t_end - 2], sB.gain * 0.7)
            label = f"EASTER EGG: '{w['roman']}' from {cB['title']} echoes over {cA['title']}"
        mix.event(g[t_end - 4], "egg", label, end=g[t_end], slug=b.slug)

    def speed_up(self, leg, bar, t_end, sb_tail):
        """In-song move: 2 bars where a word or the beat speeds up into a note that runs right into the song slamming back."""
        mix, g, rng = self.mix, self.g, self.rng
        s, c = self.songs[leg.slug], self.cues[leg.slug]
        kind = "word" if hook_line(c, bar - 8, bar) and rng.random() < 0.6 else "mix"
        loud = rng.random() < 0.5
        if loud:
            mix.place(s, sb_tail, 8, g, t_end - 8, stems=["drums"], hp=(60, 2500), fade_in=0.05, lyrics=False, label=f"{c['title']} drums thinning out")
        else:
            mix.place(s, sb_tail, 4, g, t_end - 8, stems=["drums", "bass", "other"], lp=(6000, 300), env=[(0, 0.8), (4, 0)], lyrics=False,
                      label=f"{c['title']} music vanishes")
        path = ("up", "down")[int(rng.random() < 0.35)]
        _, _, name = self.lay_melt(leg.slug, kind, bar, t_end - 8, [1, 1, 0.5, 0.5] + [0.25] * 8 + [0.125] * 8, 2.0, tonic_hz(c), path,
                                   7 if path == "up" else -3, 0.7)
        mix.add(noise_riser(g[t_end] - g[t_end - 8], gain=0.14), g[t_end - 8])
        mix.thin(g[t_end - 2], g[t_end], 100 if path == "down" else 220)
        mix.add(crash(), g[t_end])
        mix.add(boom(tonic_hz(c, 32.7) if path == "down" else 46, 1.6, 0.6), g[t_end])
        mix.event(g[t_end - 8], "move", f"SPEED UP: {name} repeats faster and faster into one note, then slams back", end=g[t_end], slug=leg.slug)
