"""Lining up lyrics with a singing voice: which word is sung when (CTC forced alignment, same method as ctc-forced-aligner)."""
from __future__ import annotations

import re
from functools import lru_cache

import numpy as np

from .models import aligner, device

NASAL = re.compile("[\u0901\u0902\u0a01\u0a02]")      # the Indic dots that send a vowel through the nose
RATE = 16000        # what the speech model listens to
FRAME = 320         # samples per model frame: 20 ms
WINDOW, CONTEXT = 30 * RATE, 2 * RATE


def letters(word: str, lang: str) -> str:
    """The word in plain a-z, the only letters the model knows. Works for any script."""
    word = NASAL.sub("n", word)
    return re.sub(r"[^a-z']", "", _romanizer().romanize_string(word.replace("’", "'"), lcode=lang).lower())


def readable(plain: str, lang: str) -> str:
    """How people would write it: transliteration spells every long vowel twice ("soohaniaan")."""
    return plain if lang == "eng" else re.sub(r"([a-z])\1", r"\1", plain).strip("'")


@lru_cache
def _romanizer():
    from uroman import Uroman
    return Uroman()


def emissions(voice: np.ndarray, sr: int) -> np.ndarray:
    """(frames, letters + 1) log-probabilities. Window by window: a whole song at once needs 12 GB of memory. The extra last column is
    the wildcard, which matches anything: it sits between all words and soaks up what the lyrics leave out."""
    import soxr
    import torch
    model, _ = aligner()
    y = soxr.resample(voice.astype(np.float32), sr, RATE)
    n = len(y) // FRAME
    y = np.pad(y, (CONTEXT, CONTEXT + WINDOW))
    out = []
    for a in range(0, n * FRAME, WINDOW):
        x = torch.from_numpy(y[a: a + WINDOW + 2 * CONTEXT].copy())[None].to(device())
        with torch.inference_mode():
            p = torch.log_softmax(model(x).logits[0].float(), -1).cpu().numpy()
        out.append(p[CONTEXT // FRAME: (CONTEXT + WINDOW) // FRAME])
    p = np.concatenate(out)[:n]
    return np.concatenate([p, np.zeros((len(p), 1), p.dtype)], 1)


def best_path(logp: np.ndarray, tokens: np.ndarray, blank: int) -> np.ndarray:
    """Viterbi: for every frame the state it is in. State 2i + 1 is token i, the even ones are the blanks around them."""
    T, S = len(logp), 2 * len(tokens) + 1
    label = np.full(S, blank)
    label[1::2] = tokens
    may_skip = np.zeros(S, bool)        # from one token straight to the next, unless it is the same letter twice
    may_skip[3::2] = tokens[1:] != tokens[:-1]
    score = np.full(S, -np.inf)
    score[:2] = logp[0, label[:2]]
    back = np.zeros((T, S), np.uint8)
    for t in range(1, T):
        one = np.r_[-np.inf, score[:-1]]
        two = np.where(may_skip, np.r_[-np.inf, -np.inf, score[:-2]], -np.inf)
        step = np.where(one > score, 1, 0)
        best = np.maximum(score, one)
        step[two > best] = 2
        back[t], score = step, np.maximum(best, two) + logp[t, label]
    s = S - 1 if score[-1] >= score[-2] else S - 2
    if not np.isfinite(score[s]):
        raise ValueError("more lyrics than fit into the song")
    path = np.empty(T, int)
    for t in range(T - 1, -1, -1):
        path[t] = s
        s -= int(back[t, s])
    return path


def align(logp: np.ndarray, words: list[str]) -> list[tuple[float, float, float]]:
    """(start, end, confidence 0..1) of every word, given as plain letters."""
    _, vocab = aligner()
    blank, star = vocab["<blank>"], logp.shape[1] - 1
    tokens, spans = [], []
    for w in words:
        ids = [vocab[c] for c in w if c in vocab]
        tokens += [star, *ids]
        spans.append((len(tokens) - len(ids), len(tokens) - 1))
    path = best_path(logp, np.array(tokens), blank)
    on = np.where(path % 2 == 1, np.array([*tokens, 0])[np.minimum(path // 2, len(tokens))], blank)
    conf = logp[np.arange(len(path)), on]
    first, last = (np.searchsorted(path, np.arange(2 * len(tokens) + 1), side=s) for s in ("left", "right"))     # frames of every state
    out = []
    for a, b in spans:
        i, j = first[2 * a + 1], last[2 * b + 1]
        # the silence on either side is shared with the neighbour
        i -= (first[2 * a + 1] - first[2 * a]) // 2
        j += (last[2 * b + 2] - first[2 * b + 2]) // 2
        out.append((i * FRAME / RATE, j * FRAME / RATE, float(np.exp(conf[i:j].mean()))))
    return out
