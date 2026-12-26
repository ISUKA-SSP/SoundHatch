import json
import random
from collections import Counter

import numpy as np
import pytest

from soundhatch.analysis import FRAME, SAMPLE_RATE, Analyzer
from soundhatch.model import (COMPLETE, Egg, Entry, State, Track, draw, load_catalog, load_texts, make_hatch)
from soundhatch.store import Store


def sine(freq, seconds, amp=0.3):
    return (amp * np.sin(2 * np.pi * freq * np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE)).astype(np.float32)


def beat(seconds, bpm=120):
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    kick = 0.7 * np.sin(2 * np.pi * 70 * t) * np.exp(-8 * np.mod(t, 60 / bpm))
    return (kick + 0.1 * np.sin(2 * np.pi * 440 * t)).astype(np.float32)


def raise_egg(samples):
    egg, analyzer = Egg(tracks=[Track("t")]), Analyzer()
    for frame in analyzer.feed(samples):
        egg.grow(frame)
    return egg


@pytest.mark.parametrize("freq,key", [(70, "low"), (900, "mid"), (8000, "high")])
def test_band_classification(freq, key):
    shares = raise_egg(sine(freq, 2)).shares()
    assert shares[key] > 0.95


def test_chunk_size_does_not_change_result():
    data = beat(5)
    whole = Analyzer().feed(data)
    split = Analyzer()
    parts = [f for i in range(0, len(data), 777) for f in split.feed(data[i:i + 777])]
    assert len(whole) == len(parts) == len(data) // FRAME
    assert [f.impact for f in whole] == [f.impact for f in parts]


def test_silence_does_not_grow():
    egg = raise_egg(np.zeros(SAMPLE_RATE * 5, np.float32))
    assert egg.progress == 0 and egg.seconds == 0


def test_hatch_time_is_around_three_minutes():
    def minutes(samples):
        egg = raise_egg(samples)
        return egg.seconds / egg.progress / 60
    steady, beats = minutes(sine(440, 30)), minutes(beat(30))
    assert steady == pytest.approx(4, abs=0.1)
    assert 1.5 < beats < steady


def test_sudden_loudness_jumps_but_start_of_sound_does_not():
    quiet_then_loud = np.concatenate([sine(440, 2, 0.01), sine(440, 1, 0.5)])
    assert sum(f.impact > 0 for f in Analyzer().feed(quiet_then_loud)) in (1, 2)
    start = np.concatenate([np.zeros(FRAME * 4, np.float32), sine(440, 1, 0.5)])
    assert not any(f.impact for f in Analyzer().feed(start))


def test_affinity_changes_odds_but_never_excludes():
    low, high = raise_egg(sine(70, 2)), raise_egg(sine(8000, 2))
    entries, rng = load_catalog(), random.Random(1)
    a = Counter(draw(entries, low, rng).id for _ in range(20000))
    b = Counter(draw(entries, high, rng).id for _ in range(20000))
    assert a["dumbbell"] > b["dumbbell"] * 1.8
    assert set(a) == set(b) == {e.id for e in entries if e.rarity != COMPLETE}


def test_complete_reward_hatches_once_after_everything_else():
    entries, rng = load_catalog(), random.Random(1)
    (reward,) = [e for e in entries if e.rarity == COMPLETE]
    others = {e.id for e in entries} - {reward.id}
    assert draw(entries, Egg(), rng, others) == reward
    for found in (others - {"cursor"}, others | {reward.id}):
        assert all(draw(entries, Egg(), rng, found) != reward for _ in range(300))


def test_rare_tier_is_drawn_first():
    def entry(no, rarity):
        return Entry(no, str(no), "motif", "", "", "", "", rarity, 1, "mid")
    entries = [entry(0, "rare")] + [entry(i, "normal") for i in range(1, 50)]
    rng = random.Random(1)
    rares = sum(draw(entries, Egg(), rng).rarity == "rare" for _ in range(10000))
    assert 400 < rares < 600


def test_save_roundtrip_and_broken_file(tmp_path):
    store = Store(tmp_path)
    entry, egg = next(e for e in load_catalog() if e.id == "dumbbell"), raise_egg(beat(3))
    state = State(egg=egg)
    state.hatches.append(make_hatch(entry, egg, load_texts(), random.Random(1)))
    store.save(state)
    loaded, message = store.load()
    assert loaded == state and not message
    assert loaded.is_new_kind(entry.id)

    store.path.write_text('{"version": 1, "egg"', "utf-8")
    fresh, message = store.load()
    assert not fresh.hatches and message
    assert [p.read_text("utf-8") for p in tmp_path.glob("save-broken-*")] == ['{"version": 1, "egg"']


def test_every_entry_can_make_a_record():
    for entry in load_catalog():
        json.dumps(make_hatch(entry, Egg(), load_texts(), random.Random()).__dict__)
