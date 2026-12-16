"""Every transition the DJ knows ("devices"): what it is, how hard it hits, when it is possible.

Transition devices (overlap = both songs share a beat grid; cut = free time between them):
  loop_vocal    overlap 8   A's instrumental loops, B's vocal line comes in over it, B's beat drops
  loop_tease    overlap 8   A's line loops (2 -> 1 bar -> stutter), B's riff teases under it, slam
  vocal_first   overlap 8   B's voice rides A's groove for a few bars, then B's beat drops
  beat_bridge   overlap 8   both songs strip to drums, kits swap, B's music + voice rebuild on top
  long_tease    overlap 16  A and B's hook trade bars, A loops while B's beat takes over, pitch climbs, drop
  scratch_vocal cut         A's word gets scratched, B's line comes in a cappella, beat drops
  rewind        cut         A spins back like a vinyl rewind, B's build plays, drop
  echo_cut      cut         A's last word echo-throws on B's tempo, B's build plays, drop
  medley        8-24 bars   mashup: B's singer takes over A's music for a verse or two, then the bands swap underneath, B plays on
  dissolve      4 + 4-8     soft handover across any tempo: A melts into reverb, B's voice and melody step out of it, drums last
  word_loop     4 bars      one strong word just heard: full, full, half, half, chopped up while the beat closes, said once alone, DROP
  dj_solo       15 bars     tension break: A tones down to one word repeating faster and faster, B's riff rises,
                            drums only, then the drop
  MELT family   5-6 bars    a word / the beat / the riff repeats faster and faster until it fuses into one note
                            (tuned to B's key), which climbs, dives or holds; straight into the DROP (or a scratch first)
"""
from __future__ import annotations

from ..audio.melt import MELT_CURVES
from .listen import first_hook
from ..theory import key_score, tempo_ratio

OVERLAP = {"loop_vocal": 8, "loop_tease": 8, "vocal_first": 8, "beat_bridge": 8, "long_tease": 16}


SOLO_BARS = (4, 4, 7)  # dj_solo: A tones down | single word repeats (tempo ramps) | silence, B rises, beats only


DEVICES = ("loop_vocal", "loop_tease", "vocal_first", "beat_bridge", "long_tease", "scratch_vocal", "rewind", "echo_cut", "dj_solo",
           "medley", "dissolve", "word_loop", "word_spiral", "beat_melt", "dive_bomb", "crab_drop", "fake_drop")


# The melt family: one engine (Set.melt_device), five characters. Everything in a tuple is rolled per transition.
#   src   what repeats: a word just heard, the full beat, or the riff
#   bed   what happens behind it: music vanishes / a muffled loop stays under it / everything gets louder with it
#   path  where the note goes once the repeats have fused
#   tail  (beats of note, beats of scratching) after the repeats, on B's tempo. Never silence: energy has to peak at the drop
MELT = {
    "word_spiral": {"src": ("word",), "bed": ("vanish", "under"), "path": ("up", "up", "hold"), "curve": tuple(MELT_CURVES),
                    "climb": (5, 9, 12), "tail": ((4, 0), (8, 0)), "drop": ("plain", "bass")},
    "beat_melt": {"src": ("mix",), "bed": ("loud",), "path": ("up",), "curve": ("halving", "triplets", "yoyo"),
                  "climb": (0, 5, 7), "tail": ((4, 0),), "drop": ("plain", "bass")},
    "dive_bomb": {"src": ("word", "riff"), "bed": ("vanish", "loud"), "path": ("down",), "curve": ("halving", "triplets", "bouncing"),
                  "climb": (-5, 0, 7), "tail": ((4, 0), (8, 0)), "drop": ("bass",)},
    "crab_drop": {"src": ("word", "mix"), "bed": ("vanish", "under"), "path": ("up", "hold"), "curve": ("halving", "triplets", "yoyo"),
                  "climb": (0, 7), "tail": ((4, 4),), "drop": ("plain", "bass")},
    "fake_drop": {"src": ("word", "mix"), "bed": ("under", "loud"), "path": ("up",), "curve": ("halving", "bouncing"),
                  "climb": (5, 9), "tail": ((4, 0),), "drop": ("bass",)},
}


BIG = {"long_tease", "rewind", "dj_solo", "word_loop", *MELT}     # wind-ups that need a real chorus or drop to land on


SING_OVER = {"medley", "vocal_first", "loop_vocal", "beat_bridge", "dissolve"}      # B sings over A: A should be done singing


WORDY = {"word_loop", "word_spiral", "crab_drop", "fake_drop", "loop_tease", "echo_cut", "scratch_vocal", "dj_solo"}   # needs a last word


# how hard a transition hits, 1 (you hardly notice it) to 5 (everything stops for it)
IMPACT = {"medley": 1.6, "dissolve": 1.0, "vocal_first": 1.8, "beat_bridge": 2.0, "loop_vocal": 2.6, "echo_cut": 2.6, "loop_tease": 3.0,
          "scratch_vocal": 3.2, "long_tease": 4.0, "word_loop": 4.0, "rewind": 4.2, "dj_solo": 4.3, "word_spiral": 4.7, "beat_melt": 4.8,
          "dive_bomb": 4.9, "crab_drop": 5.0, "fake_drop": 5.0}


BIG_HIT = 3.9


DEVICE_INFO = {
    "loop_vocal": "Loop + vocal: the music loops, the next singer comes in, beat drops",
    "loop_tease": "Loop + tease: the line loops, the next riff teases underneath",
    "vocal_first": "Vocals first: the next voice rides this groove, then its beat drops",
    "beat_bridge": "Beat bridge: both strip to drums, kits swap, music rebuilds",
    "long_tease": "Long tease: the next song's hook keeps answering, beat takes over, octave climb, drop",
    "scratch_vocal": "Scratch + vocal: scratch, a cappella line, drop",
    "rewind": "Rewind: vinyl spin-back, next build plays, drop",
    "echo_cut": "Echo cut: last word echoes out, next build plays, drop",
    "medley": "Medley: the next singer takes over this beat for a verse or two, then the bands swap",
    "dissolve": "Dissolve: melts into reverb, the next song steps out softly (any tempo)",
    "word_loop": "Word loop: one word just heard, whole, halved, chopped, said once alone, drop",
    "dj_solo": "DJ solo: tone down, one word repeating, silence, riser, beats only, drop",
    "word_spiral": "INSANE word spiral: a word repeats faster and faster into one climbing note, drop",
    "beat_melt": "INSANE beat melt: the whole beat speeds up LOUD into one note, sudden drop",
    "dive_bomb": "INSANE dive bomb: speeds up into a note that falls into the bass, full-bass drop",
    "crab_drop": "INSANE crab drop: speeds up into a note, crab scratch over the riser, drop",
    "fake_drop": "INSANE fake drop: the drop doesn't come, the next voice winds up again, then it lands",
}


def allowed_devices(ca, cb):
    r = tempo_ratio(ca["bpm"], cb["bpm"])
    out = []
    for d in DEVICES:
        if d in OVERLAP and r > 0.13:
            continue
        if d == "medley" and r > 0.13:
            continue
        if d in ("dj_solo", "word_loop") and not first_hook(ca):
            continue
        out.append(d)
    return out


def compat(ca, cb):
    r = tempo_ratio(ca["bpm"], cb["bpm"])
    k = key_score(ca["key"]["camelot"], cb["key"]["camelot"])
    if r <= 0.07 and k >= 0.85:
        return "smooth"
    if r <= 0.13:
        return "ok"
    return "jump"
