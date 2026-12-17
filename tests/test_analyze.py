import numpy as np
import pytest

pytest.importorskip("librosa")

from licdj.ingest.analyze import one_count, regularize_downbeats, steady_part, without_extras  # noqa: E402


def counted(period, parts):
    """Beats and bars as the model gives them when it changes its mind. parts: (slow beats, counts double?)"""
    beats, bars, t = [], [], 0.5
    for n, double in parts:
        step = period / 2 if double else period
        for i in range(n * 2 if double else n):
            beats.append(t + i * step)
            if i % 4 == 0:
                bars.append(t + i * step)
        t += n * period
    return np.array(beats), np.array(bars)


@pytest.mark.parametrize("slow,expect", [(79, 158), (86, 86)])
@pytest.mark.parametrize("parts", [[(64, True), (96, False)], [(64, False), (48, True), (64, False)], [(32, True), (32, False), (64, True)]])
def test_one_count_for_the_whole_song(slow, expect, parts):
    beats, bars = one_count(*counted(60 / slow, parts))
    assert np.allclose(np.diff(beats), 60 / expect, atol=0.002)
    assert np.allclose(np.diff(regularize_downbeats(beats, bars)), 240 / expect, atol=0.005)


def test_steady_songs_stay_as_they_are():
    beats, bars = counted(0.5, [(128, False)])
    got, got_bars = one_count(beats, bars)
    assert np.array_equal(got, beats) and np.array_equal(got_bars, bars)


def test_a_missed_beat_is_filled_in():
    beats, bars = counted(0.5, [(128, False)])
    got, _ = one_count(np.delete(beats, 50), bars)
    assert np.allclose(got, beats)


def test_a_beat_marked_twice_counts_once():
    beats, _ = counted(0.43, [(64, False)])
    noisy = np.sort(np.r_[beats, beats[20] - 0.09, beats[40] + 0.08, beats[41] - 0.1])
    assert np.allclose(without_extras(noisy), beats)


def test_only_the_steady_part_of_a_song_is_used():
    fast = np.arange(260) * 0.58
    slow = fast[-1] + np.arange(1, 90) * 0.76
    got = steady_part(np.r_[fast, slow])
    assert abs(len(got) - 260) <= 5 and np.allclose(np.diff(got)[:-5], 0.58)
    changing = np.r_[np.arange(100) * 0.8, 80 + np.arange(130) * 0.63]
    assert len(steady_part(changing)) == len(changing)
