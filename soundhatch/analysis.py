"""再生中の音を、卵が反応する数値（8帯域・音量・衝撃）に変換する。"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

SAMPLE_RATE = 44100
FRAME = 2048
BANDS = 8
BAND_EDGES = np.geomspace(40, 16000, BANDS + 1)

SILENCE_DB = -55.0       # これより小さい音は無音とみなす
IMPACT_RISE_DB = 6.0     # 直近の平均よりこれだけ大きくなったら衝撃
IMPACT_FULL_DB = 24.0    # ここで衝撃の強さが最大になる
BASELINE_SECONDS = 1.5   # 「直近の平均」の時定数


@dataclass(frozen=True)
class Frame:
    seconds: float
    db: float
    bands: np.ndarray  # 合計1の帯域比率。無音なら全部0
    impact: float      # 0〜1
    rise: float = 0.0  # 直近の平均より何dB大きいか。IMPACT_RISE_DB 以上で衝撃になる

    @property
    def audible(self) -> bool:
        return self.db > SILENCE_DB


class Analyzer:
    def __init__(self) -> None:
        self._window = np.hanning(FRAME)
        freqs = np.fft.rfftfreq(FRAME, 1 / SAMPLE_RATE)
        index = np.searchsorted(BAND_EDGES, freqs, side="right") - 1
        self._masks = [index == b for b in range(BANDS)]
        self.reset()

    def reset(self) -> None:
        """曲やシーク位置が変わったとき、前後の音をつなげて扱わないようにする。"""
        self._pending = np.empty(0, dtype=np.float32)
        self._baseline: float | None = None

    def feed(self, samples: np.ndarray) -> list[Frame]:
        data = np.concatenate([self._pending, samples])
        count = len(data) // FRAME
        self._pending = data[count * FRAME:].copy()
        return [self._analyze(data[i * FRAME:(i + 1) * FRAME]) for i in range(count)]

    def _analyze(self, block: np.ndarray) -> Frame:
        seconds = FRAME / SAMPLE_RATE
        block = np.nan_to_num(block.astype(np.float64))
        db = 10 * np.log10(np.mean(block ** 2) + 1e-12)
        if db <= SILENCE_DB:
            self._baseline = None
            return Frame(seconds, db, np.zeros(BANDS), 0.0)

        impact = rise = 0.0
        if self._baseline is None:  # 鳴り始めは衝撃に数えない
            self._baseline = db
        else:
            rise = db - self._baseline
            if rise >= IMPACT_RISE_DB:
                span = IMPACT_FULL_DB - IMPACT_RISE_DB
                impact = min(1.0, 0.1 + 0.9 * (rise - IMPACT_RISE_DB) / span)
                self._baseline = db  # 同じ立ち上がりを何度も数えない
            else:
                self._baseline += rise * min(1.0, seconds / BASELINE_SECONDS)

        power = np.abs(np.fft.rfft(block * self._window)) ** 2
        bands = np.array([power[mask].sum() for mask in self._masks])
        total = bands.sum()
        return Frame(seconds, db, bands / total if total > 0 else bands, impact, max(0.0, rise))
