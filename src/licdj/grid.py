"""The master beat grid everything is placed on."""
from __future__ import annotations

import numpy as np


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


def _at(grid, beat_pos: float) -> float:
    b = int(np.floor(beat_pos))
    return grid[b] + (beat_pos - b) * grid.beat_len(b)
