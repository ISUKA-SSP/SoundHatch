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
RARITY_WEIGHTS = {"N": 92.0, "R": 8.0}  # 通常抽選。先にこの割合でレア度を引く
CATEGORY_BONUS = 3.0      # 色卵: 引いたレア度の中で、同じカテゴリの重みを何倍にするか
GOLD = "gold"             # 抽選には入らず、決まった組み合わせの金卵からだけ孵る
COMPLETE = "complete"     # 抽選には入らず、N・R・金卵の全種類を見つけた次の、金卵以外の卵で孵る
FUSION = "fusion"         # 配合限定。レシピが追加したときだけ抽選に入る
AFFINITY_BONUS = 2.0      # 相性が最高のとき、重みは 1+この値 倍

# 孵化の言い訳。条件に合う候補があるとき、この割合でそちらから選ぶ
CONDITIONAL_CHANCE = 0.5
RECENT_SECONDS = 5.0      # 「最後の一撃」とみなす、孵化までの秒数
SUDDEN_IMPACT = 0.4       # 急に大きくなったとみなす衝撃の強さ（0〜1）
LOW_SHARE = 0.75          # 低音（約380Hz以下）がこの割合を超えたら「低音が強い」
HIGH_SHARE = 0.25         # 高音（約3.6kHz以上）がこの割合を超えたら「高音が目立つ」
QUIET_DB = -32.0          # 平均の音量がこれより小さければ「静か」
FLAT_DB = 3.0             # 音量のばらつき（標準偏差）がこれより小さければ「変わらない」
DYNAMIC_DB = 8.0          # これより大きければ「強弱が大きい」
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
    category: str     # 空なら「なし」

    @property
    def label(self) -> str:
        return f"配合No.{self.no:02d}" if self.rarity == FUSION else f"No.{self.no:03d}"


@dataclass(frozen=True)
class Recipe:
    pair: frozenset[str]
    boost: dict[str, float]  # 既存の候補の重みを何倍にするか
    add: dict[str, float]    # 配合限定の候補と、その重み（通常の1種類は1）
    gold: str = ""           # 金卵なら、確定で孵る種類


def load_catalog(path: Path = HERE / "catalog.json") -> list[Entry]:
    raw = json.loads(path.read_text("utf-8"))["entries"]
    entries, counts = [], {True: 0, False: 0}
    for item in raw:  # 配合限定は別の番号にして、通常のNo.をずらさない
        limited = item["rarity"] == FUSION
        counts[limited] += 1
        entries.append(Entry(no=counts[limited], **item))
    if len({e.id for e in entries}) != len(entries):
        raise ValueError("catalog.json の id が重複しています")
    return entries


def load_categories(entries: list[Entry], path: Path = HERE / "catalog.json") -> dict[str, str]:
    """カテゴリ名と、色卵の殻の色。"""
    colors = json.loads(path.read_text("utf-8"))["categories"]
    missing = {e.category for e in entries} - {""} - set(colors)
    if missing:
        raise ValueError(f"catalog.json の categories に色がありません: {', '.join(sorted(missing))}")
    return colors


def load_recipes(entries: list[Entry], path: Path = HERE / "recipes.json") -> list[Recipe]:
    rarity = {e.id: e.rarity for e in entries}
    recipes: list[Recipe] = []
    for raw in json.loads(path.read_text("utf-8"))["recipes"]:
        recipe = Recipe(frozenset(raw["pair"]), raw.get("boost", {}), raw.get("add", {}), raw.get("gold", ""))
        where = f"recipes.json の {' + '.join(raw['pair'])}"
        unknown = [i for i in (*recipe.pair, *recipe.boost, *recipe.add, *filter(None, [recipe.gold])) if i not in rarity]
        if unknown:
            raise ValueError(f"{where}: 図鑑にないidです: {', '.join(unknown)}")
        if len(raw["pair"]) != 2 or len(recipe.pair) != 2:
            raise ValueError(f"{where}: 異なる2種類を指定してください")
        if any(rarity[i] != FUSION for i in recipe.add):
            raise ValueError(f"{where}: add には rarity が {FUSION} の項目だけを書けます")
        if recipe.gold and (rarity[recipe.gold] != GOLD or recipe.boost or recipe.add):
            raise ValueError(f"{where}: gold には rarity が {GOLD} の項目を、単独で書いてください")
        if any(w < 0 for w in (*recipe.boost.values(), *recipe.add.values())):
            raise ValueError(f"{where}: 重みは0以上にしてください")
        if any(r.pair == recipe.pair for r in recipes):
            raise ValueError(f"{where}: 同じ組み合わせが重複しています")
        recipes.append(recipe)
    return recipes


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
    parents: list[str] = field(default_factory=list)  # 配合した2種類のid。通常の卵は空
    last_impact: float = 0.0
    since_impact: float = 1e6     # 最後の衝撃からの秒数
    level_seconds: float = 0.0    # 音量を記録した秒数（旧版で育てた分は含まない）
    level_sum: float = 0.0        # 音量(dB) × 秒
    level_square: float = 0.0     # 音量(dB)の2乗 × 秒

    def grow(self, frame: Frame, speed: float = 1.0) -> None:
        if not frame.audible:
            return
        self.seconds += frame.seconds
        self.bands = [a + float(b) * frame.seconds for a, b in zip(self.bands, frame.bands)]
        self.impact += frame.impact
        self.level_seconds += frame.seconds
        self.level_sum += frame.db * frame.seconds
        self.level_square += frame.db ** 2 * frame.seconds
        self.since_impact += frame.seconds
        if frame.impact:
            self.last_impact, self.since_impact = frame.impact, 0.0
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

    def level(self) -> tuple[float, float] | None:
        """平均の音量とばらつき(dB)。卵の大半を測れていなければNone。"""
        if not self.seconds or self.level_seconds < self.seconds * 0.9:
            return None
        mean = self.level_sum / self.level_seconds
        return mean, max(0.0, self.level_square / self.level_seconds - mean ** 2) ** 0.5

    def conditions(self) -> list[str]:
        """この卵で確かめられた、孵化の言い訳の条件。"""
        shares, level = self.shares(), self.level()
        recent = self.since_impact <= RECENT_SECONDS
        checks = {
            "last_low": recent and self.last_impact_low,
            "sudden": recent and self.last_impact >= SUDDEN_IMPACT,
            "low": shares["low"] >= LOW_SHARE,
            "high": shares["high"] >= HIGH_SHARE,
            "quiet": level is not None and level[0] <= QUIET_DB,
            "flat": level is not None and level[1] <= FLAT_DB,
            "dynamic": level is not None and level[1] >= DYNAMIC_DB,
        }
        return [name for name, met in checks.items() if met]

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
    parents: list[str] = field(default_factory=list)


def find_recipe(parents: list[str], recipes: list[Recipe]) -> Recipe | None:
    return next((r for r in recipes if r.pair == set(parents)), None)


def egg_category(entries: list[Entry], parents: list[str], recipes: list[Recipe]) -> str:
    """色卵ならそのカテゴリ。金卵などレシピのある組み合わせと、カテゴリが揃わないものは空。"""
    if not parents or find_recipe(parents, recipes):
        return ""
    categories = {e.id: e.category for e in entries}
    first, second = (categories.get(i, "") for i in parents)
    return first if first == second else ""


def chances(entries: list[Entry], egg: Egg, tier: str, recipes: list[Recipe] = ()) -> list[tuple[Entry, float]]:
    """1つのレア度の中での候補と重み。音との相性と、配合のレシピを反映する。"""
    features = egg.features()
    recipe = find_recipe(egg.parents, recipes)
    category = egg_category(entries, egg.parents, recipes)
    boost, add = (recipe.boost, recipe.add) if recipe else ({}, {})
    pool = [(e, e.weight * boost.get(e.id, 1.0) * (CATEGORY_BONUS if category and e.category == category else 1.0))
            for e in entries if e.rarity == tier]
    if tier == "N":
        pool += [(e, add[e.id]) for e in entries if e.id in add]
    return [(e, w * (1 + AFFINITY_BONUS * features.get(e.affinity, 0.0))) for e, w in pool]


def draw(entries: list[Entry], egg: Egg, rng: random.Random, found: set[str] = frozenset(),
         recipes: list[Recipe] = ()) -> Entry:
    """レア度を先に抽選し、その枠の中で音との相性や配合に応じて選ぶ。金卵は抽選しない。"""
    recipe = find_recipe(egg.parents, recipes)
    if recipe and recipe.gold:
        return next(e for e in entries if e.id == recipe.gold)
    rewards = [e for e in entries if e.rarity == COMPLETE and e.id not in found]
    if rewards and all(e.id in found for e in entries if e.rarity in (*RARITY_WEIGHTS, GOLD)):
        return rewards[0]
    tiers = [r for r in RARITY_WEIGHTS if any(e.rarity == r for e in entries)]
    tier = rng.choices(tiers, [RARITY_WEIGHTS[r] for r in tiers])[0]
    pool, weights = zip(*chances(entries, egg, tier, recipes))
    return rng.choices(pool, weights)[0]


def pick_excuse(excuses: dict, conditions: list[str], rng: random.Random) -> str:
    if conditions and rng.random() < CONDITIONAL_CHANCE:
        return rng.choice(excuses[rng.choice(conditions)])
    return rng.choice(excuses["any"])


def make_hatch(entry: Entry, egg: Egg, texts: dict, rng: random.Random, previous: str = "") -> Hatch:
    conditions = egg.conditions() + (["same"] if entry.id == previous else [])
    remarks = texts["remarks"]
    remarks = remarks.get(entry.id) or remarks["*title" if entry.kind == "title" else "*"]
    return Hatch(
        entry_id=entry.id,
        at=datetime.now().astimezone().isoformat(timespec="seconds"),
        seconds=egg.seconds,
        tracks=egg.tracks,
        excuse=pick_excuse(texts["excuses"], conditions, rng),
        remark=rng.choice(remarks).format(name=entry.name),
        parents=egg.parents,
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
