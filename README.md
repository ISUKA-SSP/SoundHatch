# SoundHatch（試作）

音楽を聴いていると卵にひびが入り、何かが生まれて図鑑に残るプレイヤーです。仕様は [SPEC.md](SPEC.md) にあります。

## 起動（Windows）

Python 3.10以降を入れ、このフォルダで実行します。

```powershell
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m soundhatch
```

孵化には普通の曲で3分前後かかります。すぐ試すときは速さを上げ、保存先を分けます。

```powershell
.venv\Scripts\python -m soundhatch --speed 20 --data-dir test-data
```

## 中身を変える

| 変えたいもの | 場所 |
| --- | --- |
| 図鑑の項目・説明・URL・相性 | `soundhatch/catalog.json`（並び順が図鑑No.） |
| 絵 | `soundhatch/assets/art/` の `<id>.webp`。`<id>.png` を置くとそちらを優先 |
| 孵化の言い訳・卵の感想 | `soundhatch/texts.json`（感想は `remarks` に id ごとの専用文。`*title` は専用文のない記事枠の共通候補、`*` はそれ以外の仮の文） |
| 言い訳を選ぶ条件と割合 | `soundhatch/model.py` の先頭 |
| 配合のレシピと重み | `soundhatch/recipes.json` |
| 卵の進む速さ・確率 | `soundhatch/model.py` の先頭 |
| 画面のひびの本数・走る条件・速さ | `soundhatch/cracks.py` の先頭 |
| シリカとステラがヘッドホンを着け外しする間合い・大きさ | `soundhatch/listeners.py` の先頭 |
| 無音や衝撃の閾値・帯域 | `soundhatch/analysis.py` の先頭 |

相性（`affinity`）は `low` / `mid` / `high`（低・中・高音）、`punch`（強弱が激しい）、`calm`（強弱が少ない）です。空欄なら音に左右されません。今は最初の8件だけに仮の割り当てがあります。

`rarity` が `N` / `R` の項目は、先にレア度（92% / 8%）を引いてから、その中で選びます。`gold` は金卵からだけ孵ります。`complete` は、N・R・金卵の98種類を全部見つけた次の、金卵以外の卵で孵ります。`fusion` は配合限定で、見つけるまで一覧に出ず、発見数にも数えません。

## 配合卵の種類

上から順に当てはめます。選ぶ順番は影響しません。

1. 金卵: `recipes.json` に `gold` のある組み合わせ。結果は確定。
2. 個別レシピ: `boost` / `add` のある組み合わせ。色とカテゴリ補正は付かない。
3. 色卵: 2種類が同じカテゴリ。引いたレア度の中で、同じカテゴリの重みが3倍（`model.py` の `CATEGORY_BONUS`）。殻の色は `catalog.json` の `categories`。
4. それ以外: 通常の抽選。

## 配合を試す

全種類を発見済みにした試験用の保存先で始めると、すぐに配合できます。

```powershell
.venv\Scripts\python -m soundhatch --speed 20 --data-dir test-fusion --discover-all
```

`recipes.json` の `boost` は既存の種類の重みを何倍にするか、`add` は配合限定の種類とその重みです。`gold` は確定で孵る種類です。通常の1種類の重みは1で、N全体の合計はおよそ76です。変更は次の起動から効きます。今の値での出やすさは次で確認できます。

```powershell
.venv\Scripts\python -m soundhatch.odds
```

保存データは通常 `%APPDATA%\SoundHatch\save.json` に入ります。

## 試作にまだ無いもの

外部再生（YouTubeなど）の取り込み、レアの項目、専用曲、静かな音だけで孵る種類。

## テスト

```powershell
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest
```
