import json
import random
from collections import Counter

import numpy as np
import pytest

from soundhatch.analysis import FRAME, SAMPLE_RATE, Analyzer
from soundhatch.model import (COMPLETE, FUSION, GOLD, Egg, Entry, State, Track, draw, egg_category, load_catalog, load_categories, load_recipes,
                              load_texts, make_hatch, pick_excuse)
from soundhatch.model import chances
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
    assert set(a) == set(b) == {e.id for e in entries if e.rarity in ("N", "R")}


def test_complete_reward_hatches_once_after_everything_else():
    entries, rng = load_catalog(), random.Random(1)
    (reward,) = [e for e in entries if e.rarity == COMPLETE]
    others = {e.id for e in entries if e.rarity in ("N", "R", GOLD)}
    assert len(others) == 98 and reward.label == "No.099"
    assert draw(entries, Egg(), rng, others) == reward
    for found in (others - {"cursor"}, others - {"mag-kaiwa"}, others | {reward.id}):
        assert all(draw(entries, Egg(), rng, found) != reward for _ in range(300))


def test_rare_tier_is_drawn_first():
    def entry(no, rarity):
        return Entry(no, str(no), "motif", "", "", "", "", rarity, 1, "mid", "")
    entries = [entry(0, "R")] + [entry(i, "N") for i in range(1, 50)]
    rng = random.Random(1)
    rares = sum(draw(entries, Egg(), rng).rarity == "R" for _ in range(10000))
    assert 720 < rares < 880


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


def fused(first, second, samples=None):
    egg = raise_egg(beat(3) if samples is None else samples)
    egg.parents = [first, second]
    return egg


def count(egg, n=6000):
    entries = load_catalog()
    recipes, rng = load_recipes(entries), random.Random(2)
    return Counter(draw(entries, egg, rng, recipes=recipes).id for _ in range(n))


def test_recipe_boosts_existing_entry_in_either_order():
    plain, ab, ba = (count(e)["home"] / 6000 for e in (
        raise_egg(beat(3)), fused("dumbbell", "red-carpet"), fused("red-carpet", "dumbbell")))
    assert plain < 0.05 and 0.1 < ab < 0.5
    assert ab == ba


def test_recipe_adds_limited_entry_without_making_it_certain():
    result = count(fused("natto", "natto-mixer"))
    assert 0.1 < result["natto-10000"] / 6000 < 0.4
    assert len(result) == 93  # N・R・限定
    assert "natto-10000" not in count(raise_egg(beat(3)))


def test_pair_without_recipe_is_an_ordinary_draw():
    assert count(fused("cursor", "mug")) == count(raise_egg(beat(3)))


def test_sound_still_matters_for_fused_egg():
    low = count(fused("natto", "natto-mixer", sine(70, 2)))
    high = count(fused("natto", "natto-mixer", sine(8000, 2)))
    assert low["dumbbell"] > high["dumbbell"] * 1.8


@pytest.mark.parametrize("recipe,word", [
    ({"pair": ["natto", "nato"]}, "nato"),
    ({"pair": ["natto", "natto"]}, "異なる2種類"),
    ({"pair": ["natto", "mug"], "add": {"home": 3}}, FUSION),
    ({"pair": ["natto", "mug"], "gold": "home"}, GOLD),
])
def test_recipe_mistakes_are_explained(tmp_path, recipe, word):
    path = tmp_path / "recipes.json"
    path.write_text(json.dumps({"recipes": [recipe]}), "utf-8")
    with pytest.raises(ValueError, match=word):
        load_recipes(load_catalog(), path)


def swell(seconds):
    t = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    return (sine(440, seconds, 1.0) * 10 ** (-1.4 + 1.2 * np.sin(2 * np.pi * t / 8))).astype(np.float32)


@pytest.mark.parametrize("samples,expected,absent", [
    (beat(10), {"last_low"}, {"high", "quiet", "flat"}),
    (np.concatenate([sine(440, 3, 0.02), sine(440, 1, 0.5)]), {"sudden"}, {"last_low", "low"}),
    (sine(70, 5), {"low", "flat"}, {"last_low", "sudden", "high", "quiet"}),
    (sine(8000, 5), {"high", "flat"}, {"low", "quiet"}),
    (sine(440, 5, 0.01), {"quiet", "flat"}, {"sudden", "dynamic"}),
    (swell(16), {"dynamic"}, {"flat"}),
])
def test_excuse_conditions(samples, expected, absent):
    met = set(raise_egg(samples).conditions())
    assert expected <= met and not absent & met


def test_excuses_mix_conditional_and_general():
    excuses, rng = load_texts()["excuses"], random.Random(1)
    general = {pick_excuse(excuses, [], rng) for _ in range(1000)}
    assert general == set(excuses["any"]) and len(general) == 25
    mixed = Counter(pick_excuse(excuses, ["low"], rng) in excuses["low"] for _ in range(1000))
    assert 400 < mixed[True] < 600


def test_same_as_previous_egg_excuse():
    entry, texts, rng = load_catalog()[0], load_texts(), random.Random(1)
    line = texts["excuses"]["same"][0]
    again = {make_hatch(entry, Egg(), texts, rng, entry.id).excuse for _ in range(200)}
    other = {make_hatch(entry, Egg(), texts, rng, "mug").excuse for _ in range(200)}
    assert line in again and line not in other


def test_egg_raised_partly_in_old_version_skips_loudness_conditions():
    egg = Egg(seconds=100.0, bands=[1.0] * 8, last_impact_low=True)
    for frame in Analyzer().feed(sine(440, 5, 0.01)):
        egg.grow(frame)
    assert not {"quiet", "flat", "dynamic", "last_low", "sudden"} & set(egg.conditions())


GOLDEN = {  # 表のF列
    "世界に虚無を届けたい。": ("イスカ", "祝50記事｜イスカで検索したら鳥に負けたので、私も図鑑に載ることにした"),
    "イスカの雑記": ("A", "レッドカーペット"),
    "LivingAgent開発記録": ("『葬送のフリーレン』を1話読んで、二人に視線が欲しくなった", "振り向かないステラ"),
    "日常疑問研究所": ("ikwembu", "Geminiマスコット「骨格標本」"),
    "日常会話": ("ラムネ", "気象衛星シリラ"),
    "note新着しりとりRTA": ("イスカ", "noteの新着記事で、10分間しりとりをした"),
}


def test_table_counts():
    entries = load_catalog()
    assert Counter(e.rarity for e in entries) == {"N": 76, "R": 16, GOLD: 6, COMPLETE: 1, FUSION: 1}
    assert len({e.name for e in entries}) == len(entries)  # 表示名だけで組み合わせを特定できる
    assert len(load_categories(entries)) == len(set(load_categories(entries).values())) == 5


@pytest.mark.parametrize("result,pair", GOLDEN.items())
def test_gold_egg_is_certain_in_either_order(result, pair):
    entries, rng = load_catalog(), random.Random(1)
    recipes, ids = load_recipes(entries), {e.name: e.id for e in entries}
    first, second = (ids[name] for name in pair)
    everything = {e.id for e in entries if e.rarity != COMPLETE}  # 報酬待ちでもレシピを優先
    for parents in ([first, second], [second, first]):
        assert egg_category(entries, parents, recipes) == ""  # 同カテゴリでも金卵
        for found in (set(), everything):
            assert {draw(entries, Egg(parents=parents), rng, found, recipes).name for _ in range(100)} == {result}


def test_gold_entries_never_come_from_other_eggs():
    gold = {e.id for e in load_catalog() if e.rarity == GOLD}
    for parents in ([], ["mug", "coffee-maker"], ["natto", "natto-mixer"], ["cursor", "mug"]):
        assert not gold & set(count(Egg(parents=parents)))


def test_pending_reward_waits_for_first_egg_that_is_not_gold():
    entries, rng = load_catalog(), random.Random(1)
    recipes, found = load_recipes(entries), {e.id for e in entries if e.rarity != COMPLETE}
    for parents in ([], ["mug", "coffee-maker"], ["dumbbell", "red-carpet"], ["cursor", "mug"]):
        assert draw(entries, Egg(parents=parents), rng, found, recipes).rarity == COMPLETE


def test_category_of_pairs():
    entries = load_catalog()
    recipes = load_recipes(entries)
    for pair, category in {
        ("mug", "coffee-maker"): "LivingAgent開発記録",
        ("cursor", "mug"): "",                    # カテゴリが違う
        ("isuka-self", "drinking-bird"): "",      # 両方「なし」
        ("isuka-self", "cursor"): "",             # 片方「なし」
        ("dumbbell", "red-carpet"): "",           # 既存レシピは今の挙動のまま
        ("natto", "natto-mixer"): "",
    }.items():
        assert egg_category(entries, list(pair), recipes) == category
        assert egg_category(entries, list(pair)[::-1], recipes) == category


@pytest.mark.parametrize("samples", [sine(70, 2), sine(8000, 2)])
def test_colored_egg_triples_category_inside_each_rarity_and_keeps_sound(samples):
    entries = load_catalog()
    recipes = load_recipes(entries)
    for tier in ("N", "R"):
        plain = dict(chances(entries, raise_egg(samples), tier, recipes))
        colored = dict(chances(entries, fused("lats", "affogato", samples), tier, recipes))
        for entry in plain:
            ratio = 3 if entry.category == "日常会話" else 1
            assert colored[entry] == pytest.approx(plain[entry] * ratio)


def test_rarity_share_is_unchanged_by_colored_egg():
    entries, rng = load_catalog(), random.Random(3)
    recipes = load_recipes(entries)
    for parents in ([], ["lats", "affogato"], ["mug", "coffee-maker"]):
        egg = Egg(parents=parents)
        rare = sum(draw(entries, egg, rng, recipes=recipes).rarity == "R" for _ in range(8000))
        assert 0.07 < rare / 8000 < 0.09


def test_rarity_without_the_category_is_an_ordinary_draw():
    entries = [e for e in load_catalog() if not (e.rarity == "R" and e.category == "LivingAgent開発記録")]
    pair = Egg(parents=["mug", "coffee-maker"])
    assert chances(entries, pair, "R") == chances(entries, Egg(), "R")
    assert chances(entries, pair, "N") != chances(entries, Egg(), "N")


COMMON_REMARKS = {
    "外に出たら、もう見出しがついていた。",
    "私が孵ったところから先は、本文にあります。",
    "一枚に収まるように生まれました。",
    "余白があったので、ここにいます。",
}


def test_remarks_are_dedicated_or_common():
    texts, rng = load_texts(), random.Random(1)
    dedicated = 0
    for entry in load_catalog():
        seen = {make_hatch(entry, Egg(), texts, rng).remark for _ in range(100)}
        if entry.kind == "title":  # 記事枠は表が空欄なので、共通の4本から
            assert seen == COMMON_REMARKS, entry.id
        else:
            assert len(seen) == 1 and not seen & COMMON_REMARKS and "（仮）" not in seen.pop(), entry.id
            dedicated += 1
    assert dedicated == 41
    assert texts["remarks"]["vincent"] == ["ご連絡ありがとうございます。担当者からの返信をお待ちください。"]
    assert texts["remarks"]["effective-kyomu"] == ["ここまで集めて、ようやく何も得られなかった。"]
    assert texts["remarks"]["natto-10000"] == ["途中から、豆の数が分からなくなった。"]
