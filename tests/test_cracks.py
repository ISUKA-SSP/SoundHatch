import numpy as np
import pytest

from soundhatch.analysis import BANDS, FRAME, IMPACT_RISE_DB, SAMPLE_RATE, Analyzer, Frame
from soundhatch.cracks import EGG, STROKES, CrackDisplay, make_strokes
from soundhatch.model import Egg

STEP = FRAME / SAMPLE_RATE


def simulate(seconds, impact_every=None, impact=0.2):
    """ひびが走った時刻と本数を返す。"""
    egg, display, runs, now = Egg(), CrackDisplay(), [], 0.0
    for i in range(int(seconds / STEP)):
        hit = impact if impact_every and i and i % round(impact_every / STEP) == 0 else 0.0
        frame = Frame(STEP, -20, np.full(BANDS, 1 / BANDS), hit)
        egg.grow(frame)
        before = display.count
        if display.feed(egg.progress, frame, now):
            runs.append((now / 1000, display.count - before, hit))
        now += STEP * 1000
    return egg, display, runs


def test_quiet_music_stores_progress_then_cracks():
    egg, display, runs = simulate(60)
    times = [t for t, _, _ in runs]
    assert len(runs) == 2 and all(n == 3 for _, n, _ in runs)
    assert np.diff(times) == pytest.approx([24], abs=0.2)  # 走る間は長く止まっている
    assert egg.progress * STROKES > display.count          # 内部は少しずつ進んでいる


def test_cracks_run_on_impacts():
    _, _, runs = simulate(60, impact_every=3.0)
    assert len(runs) > 3
    assert all(hit for _, _, hit in runs)


def test_run_is_short_then_stops():
    _, display, runs = simulate(24.1)
    start = runs[0][0] * 1000
    assert 0 < display.ratio(0, start + 20) < 1
    assert display.running(start + 100) and not display.running(start + 250)
    assert all(display.ratio(i, start + 250) == 1 for i in range(display.count))
    assert display.ratio(display.count, start + 9999) == 0


def test_restore_shows_saved_cracks_at_once():
    display = CrackDisplay()
    display.restore(0.5)
    assert display.count == STROKES // 2 and not display.running(0)
    assert display.ratio(display.count - 1, 0) == 1


@pytest.mark.parametrize("seed", range(20))
def test_crack_shapes(seed):
    strokes = make_strokes(seed)
    assert len(strokes) == STROKES and strokes == make_strokes(seed)
    # はみ出すのは縁で止まった終点だけ
    assert all(EGG.contains(p) for s in strokes for p in s[:-1])


def test_meter_crosses_line_exactly_on_impact():
    t = np.arange(SAMPLE_RATE * 5) / SAMPLE_RATE
    beat = 0.7 * np.sin(2 * np.pi * 70 * t) * np.exp(-8 * np.mod(t, 0.5))
    frames = Analyzer().feed(beat.astype(np.float32))
    assert any(f.impact for f in frames)
    assert all((f.rise >= IMPACT_RISE_DB) == (f.impact > 0) for f in frames)
