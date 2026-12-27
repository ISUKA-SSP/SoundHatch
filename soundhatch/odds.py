"""配合レシピごとの出やすさを計算して表示する。 python -m soundhatch.odds"""
from __future__ import annotations

from .analysis import BANDS
from .model import Egg, load_catalog, load_recipes, chances

SOUNDS = {  # 音の例: 8帯域の比率と、1秒あたりの衝撃
    "偏りなし": ([1] * BANDS, 0.075),
    "静か・平坦": ([1] * BANDS, 0.0),
    "低音・強弱大": ([10, 10, 10, 1, 1, 1, 1, 1], 0.15),
}


def odds(entries, recipes, parents, sound) -> dict[str, float]:
    bands, impact = SOUNDS[sound]
    egg = Egg(seconds=180, bands=[float(b) for b in bands], impact=impact * 180, parents=list(parents))
    pool = chances(entries, egg, "normal", recipes)
    total = sum(w for _, w in pool)
    return {e.id: w / total for e, w in pool}


def main() -> None:
    entries = load_catalog()
    recipes, by_id = load_recipes(entries), {e.id: e for e in entries}
    for recipe in recipes:
        print(" ＋ ".join(by_id[i].name for i in sorted(recipe.pair)))
        for target, value in (recipe.boost | recipe.add).items():
            kind = "重みの倍率" if target in recipe.boost else "限定・重み"
            print(f"  → {by_id[target].name}（{kind} {value:g}）")
            for sound in SOUNDS:
                plain = odds(entries, recipes, [], sound).get(target, 0)
                fused = odds(entries, recipes, recipe.pair, sound)[target]
                print(f"     {sound}: 通常 {plain:.1%} → 配合 {fused:.1%}")


if __name__ == "__main__":
    main()
