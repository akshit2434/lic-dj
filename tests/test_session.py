import time

import numpy as np
import pytest
import soundfile as sf

from licdj.dj.catalog import DEVICES, allowed_devices
from licdj.live.session import Session
from licdj.paths import SR


def wait(session, blocks, seconds=120):
    end = time.time() + seconds
    while len(session.blocks) < blocks:
        assert not session.error, session.error
        assert time.time() < end, "the mixer didn't finish"
        time.sleep(0.02)
        if session.blocks and not session.rendering:
            b = session.blocks[-1]
            session.report(b["uid"], b["playDur"] - 5, False)


def audio(session, i):
    return sf.read(session.dir / session.blocks[i]["url"].rsplit("/", 1)[1])[0]


def test_a_set_goes_on_by_itself(music):
    s = Session(3)
    s.start("first")
    wait(s, 4)
    assert s.blocks[0]["song"] == "first"
    for i, (a, b) in enumerate(zip(s.blocks, s.blocks[1:])):
        assert b["from"] == a["song"] != b["song"]
        assert np.abs(audio(s, i + 1)).max() > 0.1
    for i, b in enumerate(s.blocks):
        assert len(audio(s, i)) == pytest.approx(b["dur"] * SR, abs=10)


@pytest.mark.parametrize("device", DEVICES)
def test_every_transition(music, device):
    s = Session(5)
    if device not in allowed_devices(s.cues["first"], s.cues["second"]):
        pytest.skip("not possible between these two")
    s.start("first")
    s.add("second", device)
    wait(s, 2)
    assert s.blocks[1]["device"] == device and s.blocks[1]["song"] == "second"


def test_dj_solo_keeps_the_energy(music):
    """It once took 40 seconds and went silent in the middle."""
    s = Session(5)
    s.start("first")
    s.add("second", "dj_solo")
    wait(s, 2)
    y, lands = audio(s, 1), s.blocks[1]["landsAt"]
    assert lands <= 8.1 * 240 / min(s.cues["first"]["bpm"], s.cues["second"]["bpm"])
    level = [np.sqrt((y[i: i + SR] ** 2).mean()) for i in range(0, int((lands - 1) * SR), SR // 2)]
    after = np.sqrt((y[int(lands * SR): int((lands + 4) * SR)] ** 2).mean())
    assert min(level) > 0.25 * after


def test_transition_now_cuts_the_playing_song(music):
    s = Session(1)
    s.start("first")
    wait(s, 1)
    planned = s.blocks[0]["playDur"]
    s.report(s.blocks[0]["uid"], 1.0, True)
    s.transition_now("third")
    end = time.time() + 60
    while len(s.blocks) < 2 and time.time() < end:
        time.sleep(0.02)
    assert s.blocks[1]["song"] == "third" and s.blocks[0]["playDur"] < planned


def test_two_players_never_share_audio(music):
    a = Session(1)
    a.start("first")
    wait(a, 1)
    b = Session(1)
    b.start("second")
    wait(b, 1)
    b.start("third")
    assert a.root != b.root and len(audio(a, 0)) > SR


def test_needs_two_songs(music):
    s = Session(1)
    s.cues = {"first": s.cues["first"]}
    with pytest.raises(ValueError):
        s.start()
