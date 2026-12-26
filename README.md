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
| 孵化の言い訳・卵の感想 | `soundhatch/texts.json` |
| 卵の進む速さ・確率 | `soundhatch/model.py` の先頭 |
| 画面のひびの本数・走る条件・速さ | `soundhatch/cracks.py` の先頭 |
| 無音や衝撃の閾値・帯域 | `soundhatch/analysis.py` の先頭 |

相性（`affinity`）は `low` / `mid` / `high`（低・中・高音）、`punch`（強弱が激しい）、`calm`（強弱が少ない）です。空欄なら音に左右されません。今は最初の8件だけに仮の割り当てがあります。

`rarity` が `complete` の項目は抽選に入らず、ほかを全部見つけた次の卵で孵ります。

保存データは通常 `%APPDATA%\SoundHatch\save.json` に入ります。

## 試作にまだ無いもの

外部再生（YouTubeなど）の取り込み、レアの項目、専用曲、静かな音だけで孵る種類。

## テスト

```powershell
.venv\Scripts\python -m pip install pytest
.venv\Scripts\python -m pytest
```
