"""レア度・色卵・配合レシピの出やすさを計算して表示する。 python -m soundhatch.odds"""
from __future__ import annotations

from .analysis import BANDS
from .model import RARITY_WEIGHTS, Egg, chances, egg_category, load_catalog, load_categories, load_recipes

SOUNDS = {  # 音の例: 8帯域の比率と、1秒あたりの衝撃
    "偏りなし": ([1] * BANDS, 0.075),
    "静か・平坦": ([1] * BANDS, 0.0),
    "低音・強弱大": ([10, 10, 10, 1, 1, 1, 1, 1], 0.15),
}


def odds(entries, recipes, parents=(), sound="偏りなし") -> dict[str, float]:
    """金卵と報酬を除いた、1回の抽選での各種類の確率。"""
    bands, impact = SOUNDS[sound]
    egg = Egg(seconds=180, bands=[float(b) for b in bands], impact=impact * 180, parents=list(parents))
    result = {}
    for tier, share in RARITY_WEIGHTS.items():
        pool = chances(entries, egg, tier, recipes)
        total = sum(w for _, w in pool)
        result |= {e.id: share / sum(RARITY_WEIGHTS.values()) * w / total for e, w in pool}
    return result


def main() -> None:
    entries = load_catalog()
    recipes, by_id = load_recipes(entries), {e.id: e for e in entries}
    for tier, share in RARITY_WEIGHTS.items():
        print(f"レア度 {tier}: {share:g}%（{sum(e.rarity == tier for e in entries)}種類）")

    print("\n色卵で同じカテゴリが孵る確率（音の偏りなし）")
    plain = odds(entries, recipes)
    for category in load_categories(entries):
        members = [e.id for e in entries if e.category == category]
        pair = next(([a, b] for a in members for b in members
                     if a != b and egg_category(entries, [a, b], recipes)), None)
        before = sum(plain.get(i, 0) for i in members)
        after = f"{sum(odds(entries, recipes, pair).get(i, 0) for i in members):.1%}" if pair else "作れない（1種類だけ）"
        print(f"  {category}: 通常 {before:.1%} → 色卵 {after}")

    print("\n配合レシピ")
    for recipe in recipes:
        print("  " + " ＋ ".join(by_id[i].name for i in sorted(recipe.pair)))
        if recipe.gold:
            print(f"    → 金卵: {by_id[recipe.gold].name}（確定）")
        for target, value in (recipe.boost | recipe.add).items():
            kind = "重みの倍率" if target in recipe.boost else "限定・重み"
            print(f"    → {by_id[target].name}（{kind} {value:g}）")
            for sound in SOUNDS:
                fused = odds(entries, recipes, recipe.pair, sound)[target]
                print(f"       {sound}: 通常 {odds(entries, recipes, (), sound).get(target, 0):.1%} → 配合 {fused:.1%}")


if __name__ == "__main__":
    main()
