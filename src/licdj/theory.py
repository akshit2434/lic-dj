"""Which keys and tempos go together."""
from __future__ import annotations

import math


def camelot_dist(a: str, b: str) -> tuple[int, bool]:
    na, la, nb, lb = int(a[:-1]), a[-1], int(b[:-1]), b[-1]
    d = min((na - nb) % 12, (nb - na) % 12)
    return d, la == lb


def key_score(a, b):
    d, same = camelot_dist(a, b)
    if d == 0:
        return 1.0 if same else 0.9  # identical or relative major/minor
    if d == 1 and same:
        return 0.85
    if d == 2 and same:
        return 0.5
    return 0.25


def tempo_ratio(a, b):
    return abs(math.log(b / a))
