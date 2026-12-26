"""卵の成長・抽選・図鑑の履歴。Qtには依存しない。"""
from __future__ import annotations

import json
import random
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

import numpy as np

from .analysis import BANDS, Frame

HERE = Path(__file__).parent

# --- 試作で調整する値 -------------------------------------------------
BASE_SECONDS = 240.0      # 強弱のない音だけで孵るまでの秒数。普通の曲で約3分を狙う
IMPACT_PROGRESS = 0.02    # 最大の衝撃1回で進む割合
RARITY_WEIGHTS = {"normal": 95.0, "rare": 5.0}
COMPLETE = "complete"     # 抽選には入らず、ほかを全部見つけた次の卵で孵る
AFFINITY_BONUS = 2.0      # 相性が最高のとき、重みは 1+この値 倍
# ---------------------------------------------------------------------

LOW, MID, HIGH = slice(0, 3), slice(3, 6), slice(6, 8)


@dataclass(frozen=True)
class Entry:
    no: int
    id: str
    kind: str         # title=タイトル画像を丸ごと使う枠 / motif=個別モチーフの枠
    source: str       # 候補表での呼び名
    name: str
    description: str
    url: str
    rarity: str
    weight: float
    affinity: str     # low / mid / high / punch / calm。空なら音に左右されない


def load_catalog(path: Path = HERE / "catalog.json") -> list[Entry]:
    raw = json.loads(path.read_text("utf-8"))["entries"]
    entries = [Entry(no=i, **item) for i, item in enumerate(raw, 1)]
    if len({e.id for e in entries}) != len(entries):
        raise ValueError("catalog.json の id が重複しています")
    return entries


def load_texts(path: Path = HERE / "texts.json") -> dict:
    return json.loads(path.read_text("utf-8"))


@dataclass
class Track:
    title: str
    artist: str = ""
    album: str = ""
    path: str = ""
    seconds: float = 0.0  # この卵に聴かせた時間


@dataclass
class Egg:
    progress: float = 0.0
    seconds: float = 0.0
    bands: list[float] = field(default_factory=lambda: [0.0] * BANDS)  # 秒数で重み付けした合計
    impact: float = 0.0
    last_impact_low: bool = False
    tracks: list[Track] = field(default_factory=list)
    seed: int = field(default_factory=lambda: random.randrange(2 ** 31))

    def grow(self, frame: Frame, speed: float = 1.0) -> None:
        if not frame.audible:
            return
        self.seconds += frame.seconds
        self.bands = [a + float(b) * frame.seconds for a, b in zip(self.bands, frame.bands)]
        self.impact += frame.impact
        if frame.impact:
            self.last_impact_low = bool(frame.bands[LOW].sum() > 0.5)
        step = frame.seconds / BASE_SECONDS + frame.impact * IMPACT_PROGRESS
        self.progress = min(1.0, self.progress + step * speed)
        if self.tracks:
            self.tracks[-1].seconds += frame.seconds

    def shares(self) -> dict[str, float]:
        bands = np.array(self.bands)
        total = bands.sum() or 1.0
        return {"low": float(bands[LOW].sum() / total),
                "mid": float(bands[MID].sum() / total),
                "high": float(bands[HIGH].sum() / total)}

    def features(self) -> dict[str, float]:
        """各相性がどれだけ強いか（0〜1）。均等な音なら low/mid/high は0。"""
        result = {}
        for (key, share), width in zip(self.shares().items(), (3, 3, 2)):
            even = width / BANDS
            result[key] = max(0.0, (share - even) / (1 - even))
        punch = min(1.0, self.impact / self.seconds / 0.15) if self.seconds else 0.0
        return result | {"punch": punch, "calm": 1.0 - punch}


@dataclass
class Hatch:
    entry_id: str
    at: str
    seconds: float
    tracks: list[Track]  # 再生順。最後の曲が孵化の瞬間に流れていた曲
    excuse: str
    remark: str
    seen: bool = False


def draw(entries: list[Entry], egg: Egg, rng: random.Random, found: set[str] = frozenset()) -> Entry:
    """レア度を先に抽選し、その枠の中で音との相性に応じて選ぶ。"""
    rewards = [e for e in entries if e.rarity == COMPLETE and e.id not in found]
    if rewards and all(e.id in found for e in entries if e.rarity != COMPLETE):
        return rewards[0]
    tiers = [r for r in RARITY_WEIGHTS if any(e.rarity == r for e in entries)]
    tier = rng.choices(tiers, [RARITY_WEIGHTS[r] for r in tiers])[0]
    pool = [e for e in entries if e.rarity == tier]
    features = egg.features()
    weights = [e.weight * (1 + AFFINITY_BONUS * features.get(e.affinity, 0.0)) for e in pool]
    return rng.choices(pool, weights)[0]


def make_hatch(entry: Entry, egg: Egg, texts: dict, rng: random.Random) -> Hatch:
    shares = egg.shares()
    key = "low_impact" if egg.last_impact_low else max(shares, key=shares.get)
    remarks = texts["remarks"]
    remarks = remarks.get(entry.id) or remarks["*title" if entry.kind == "title" else "*"]
    return Hatch(
        entry_id=entry.id,
        at=datetime.now().astimezone().isoformat(timespec="seconds"),
        seconds=egg.seconds,
        tracks=egg.tracks,
        excuse=rng.choice(texts["excuses"][key]),
        remark=rng.choice(remarks).format(name=entry.name),
    )


@dataclass
class State:
    egg: Egg = field(default_factory=Egg)
    hatches: list[Hatch] = field(default_factory=list)
    opened: list[str] = field(default_factory=list)  # 詳細を開いたことのある種類

    def of(self, entry_id: str) -> list[Hatch]:
        return [h for h in self.hatches if h.entry_id == entry_id]

    def is_new_kind(self, entry_id: str) -> bool:
        return entry_id not in self.opened and bool(self.of(entry_id))

    def to_json(self) -> dict:
        return {"version": 1} | asdict(self)

    @classmethod
    def from_json(cls, raw: dict) -> "State":
        def tracks(item: dict) -> dict:
            return item | {"tracks": [Track(**t) for t in item["tracks"]]}
        if raw["version"] != 1:
            raise ValueError(f"未対応の保存形式: {raw['version']}")
        return cls(egg=Egg(**tracks(raw["egg"])),
                   hatches=[Hatch(**tracks(h)) for h in raw["hatches"]],
                   opened=list(raw["opened"]))
