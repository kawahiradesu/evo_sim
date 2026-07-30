# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

`evo_sim` は「生物を作る」のではなく「進化圧を設計して生命を創発させる」ことを目的とした個人プロジェクトの人工生命シミュレーション。Perlin Noise地形・季節変動・植物間競争・腸内細菌モデルなどの環境圧から、遺伝子の掛け算で派生形質（飛行・草食・寒冷耐性など）が創発することを狙っている。Flask + Socket.IOでブラウザにリアルタイム描画する。現在は種分化が十分に進まない課題があり、遺伝子多様性の設計を改良中（`README.MD` 参照）。

## Commands

```bash
pip install -r requirements.txt

# シミュレーション起動（必ず src/ で実行すること。理由は「インポートの挙動」の節を参照）
cd src/
python app.py
# → http://localhost:5000 にアクセス

# テスト実行（リポジトリルートから）
python -m pytest test/
```

`calc.py` のみ `try: from config import * / except ModuleNotFoundError: from src.config import *` という二重インポート対応をしているため、`test/test_calc.py` は `src.calc` としてルートから直接importできる。一方 `engine.py` は `from config import *` / `from calc import *` を素朴に書いているため、`src.engine` としてルートからimportすることはできない（`app.py` と同様に `src/` 直下で実行される前提）。

## インポートの挙動（重要）

このプロジェクトはパッケージ相対importを使わず、Numba njit関数を素朴なフラットimportで繋いでいる。`app.py` / `engine.py` / `terrain.py` はすべて「カレントディレクトリが `src/`」であることを前提に `from config import *` のように書かれている。ルートディレクトリから `python src/app.py` のように実行すると壊れるので、必ず `cd src/` してから実行する。

## アーキテクチャ

### レイヤー構造（`src/SPEC_NEWed.MD` が設計のマスタードキュメント）

環境と個体を4つのレイヤーに分けて所有権を明確化している。個体は環境値を所有せず、グリッドが環境を所有して個体はそれを読むだけ、という原則（値の所有権原則）が全体を貫く。

| レイヤー | 管理する値 | 実装ファイル |
|---|---|---|
| Layer 0: Planetary | `climate_phase`（季節）、`global_temperature`、`global_sunlight` | `app.py` のメインループ内で計算 |
| Layer 1: Terrain | `altitude_grids`、`river_grids`、`moisture_grids`、`temperature_grids` | `terrain.py`（Perlin Noise生成）、`engine.update_temperature_grids` |
| Layer 2: Ecological | `tree_grids`/`grass_grids`/`plant_slot_types`/`plant_slot_amounts`（植物スロット制）、`bug_grids`、`meat_*`（死骸） | `engine.process_plants`、`engine.process_bugs`、`engine.process_meat_decay` |
| Layer 3: Organism | 個体ごとの遺伝子・状態値（`t_*` 配列群、SoA/Structure-of-Arrays形式） | `app.py` で配列定義、`engine.py` の各 `process_*`/`update_*` 関数群 |
| Telemetry | `death_stats`（死因カウンタ）。どのレイヤーにも属さない観測専用値 | `app.py`、`engine.debug_energy_trace` |

個体データは全て `MAX_TARO` サイズ固定のNumPy配列（`taro_x`, `t_fangs`, `t_sizes`, ...）で、OOPのオブジェクトではなくSoA形式。`taro_alive[i] == False` のスロットは新しい子個体で再利用される（動的確保なし）。

### レイヤー間の依存関係とファイル構成

- **`config.py`** — 全定数（`MAX_TARO`, `GRID_SIZE`, `PLANT_DEF` など）。他の全モジュールから読まれる「宇宙の物理定数」。
- **`calc.py`** — 純粋関数層。全関数 `@njit`、副作用なし、配列を書き換えない。質量・消化効率・寒冷耐性・防御力・遺伝的/形態的距離などの数値計算式（`docs/idea.md` にある生物学的仮説の数式化）。`engine.py` から呼ばれる下位レイヤー。
- **`terrain.py`** — シミュレーション開始時に1回だけ呼ばれ、Perlin Noiseで `altitude → river → moisture` の順に因果連鎖する地形データを生成する。外部ライブラリに頼らずNumPyのみで実装。
- **`engine.py`** — ロジック層。個体・植物・グリッドの状態を実際に書き換える `@njit` 関数群。`calc.py` の純粋関数を組み合わせて使う。
- **`app.py`** — Flask/Socket.IOサーバーとメインループ。全NumPy配列（状態のグローバルストア）を保持し、毎フレーム `engine.py` の関数を決まった順序で呼び出し、結果をバイナリバッファにpackしてクライアントへemitする。`src/templates/index.html` が描画側。

### 毎フレームの更新順序（`SPEC_NEWed.MD` Part 3 が正）

**この順序を変えると同フレーム依存バグが発生する。** `app.py` の `run_simulation()` 内の呼び出し順が正典：

1. `update_temperature_grids` → `process_plants`（植物成長。気温・日照に依存）
2. `build_grids`（衝突判定用の空間グリッドを再構築）
3. `update_ai_integrated`（視野・目標選択・行動角度決定）
4. `update_movement_and_stamina`（移動・スタミナ消費・川ダメージ）
5. `process_interactions`（捕食・繁殖・戦闘・草食/肉食、`attempt_mating`/`attempt_combat` を内部で呼ぶ）
6. `process_life_cycle`（老化・餓死・臓器コスト・寿命判定）
7. `process_meat_decay` → `update_microbiome_survival` → `process_bugs`
8. `extract_*_render_data` で描画用バッファへ詰めて `socketio.emit`

更新頻度は「桁違いの時間差」で設計されている（FAST=毎tick: 移動・捕食、MEDIUM=10tick: 植物成長・消化、SLOW=100tick: 繁殖、VERY_SLOW=1000tick: 気候変動）。ただし繁殖のクールダウンカウントダウン自体はFASTで行い、繁殖判定の実行だけがSLOW、という分離になっている。

### 遺伝子と派生形質（Emergent Trait）設計思想

- 遺伝子は `0.0〜1.0` の連続スペクトラムで管理し、時間ベースの "Trait Unlock" は採用しない。
- 重要な能力は複数形質の**掛け算**で成立する（例: `flight_score = keratin_type * keratin_complexity * muscle_ratio * lung_capa / size`）。これにより中間形質が無駄にならず（Exaptation的進化）、系統制約（αケラチン=哺乳類ルート／βケラチン=恐竜・鳥類ルートの分岐）が自然発生する。
- 全能力には必ずコスト（エネルギー消費・重量・環境依存性）を持たせ、純粋な上位互換を禁止する。
- `t_keratin_types`（α/β）、`t_keratin_complexities`、`t_muscle_ratio` などの組み合わせから `calc.py` の関数（`calc_mass`, `calc_cold_resistance`, `calc_armor_value` など）が防御力・断熱性・質量といった派生値を計算する。新しい派生形質を追加する際はこのパターン（複数遺伝子の掛け算＋コスト）を踏襲する。

### 植物スロット制（Layer 2の中核）

各グリッドセルは `MAX_PLANT_SLOTS`（=6）個のスロットを持ち、`plant_slot_types[r,c,slot]` と `plant_slot_amounts[r,c,slot]` で複数種の植物が土地を奪い合う。木（`tree_grids`）が一定量を超えると日陰ペナルティで草（`grass_grids`）が枯れる、という競争がバイオームを局所的に形成し進化圧を生む設計（`process_plants` 内で実装）。植物種の定義（成長率・毒性・可食サイズ・好適水分/気温）は `config.py` の `PLANT_DEF` で管理。

### 可視化・デバッグ出力

`app.py` は100フレームごとに `graphs/` 以下へ進化の様子を示す散布図・ヒストグラム（`evolution_latest.png`, `stamina_latest.png`, `digestion_latest.png`, `microbiome_latest.png`, `size_latest.png`, `diet_histogram_latest.png`, `diet_pref_latest.png`）を上書き保存する。食性の色分けは先天的な食性重み（`t_diet_pref_grass/bug/meat`、R=肉食傾向/G=草食傾向/B=虫食傾向の直接マッピング）ベースに統一されており、ブラウザのリアルタイム体色（`extract_taro_render_data`）・FPSログの食性内訳も同じ基準を使う。`t_fangs`（何を消化できるか）は`diet_pref`（何を食べようとするか）とは独立した形質で、両者のズレは`diet_pref_latest.png`（軸=diet_pref、色=fangs）で確認できる。`microbiome_latest.png`と`diet_histogram_latest.png`は消化器官形質そのものの追跡が目的のため例外的に`t_fangs`/`t_intestine_lens`ベースの軸・色分けを維持。

## その他のドキュメント

- `README.MD` — プロジェクト概要と現在の課題
- `src/SPEC_NEWed.MD` — 設計思想とレイヤー定義のマスタードキュメント（Part 4に未実装機能の優先度表あり）。据え置きの設計思想書で、進捗そのものは追跡しない。
- `docs/idea.md` — 草食行動の起源（腸内細菌説）など生物学的仮説のメモ
- `docs/change.md` — バグ修正ログ（#001〜#004、症状→診断→設計意図→差分の形式）。**凍結済み**。後継は `docs/issues.md`。
- `archive😭/`, `for_study/`, `ecs_demo.py` — `.gitignore` 対象の過去実装・検証用スクリプト。現行アーキテクチャの参考にはならないので読む必要はない。

### 進捗管理3ファイル（作業時は積極的に読み書きする）

このプロジェクトには「完成度・問題・パラメータ試行」を分離して追跡する3つの管理ファイルがある。ユーザーとの継続的なやりとりを前提にしているので、該当する作業をしたら都度更新すること。

| ファイル | 役割 | 更新するタイミング |
|---|---|---|
| `docs/roadmap.md` | レイヤー別（Layer 0〜3）の機能完成度、開発ステップ履歴、現在地サマリ | マイルストーンを達成したとき、方針が変わったとき |
| `docs/issues.md` | 発生した問題をステータス（🆕/🚧/✅/🧊）付きで管理。テンプレートあり | 新しい問題を見つけたとき、対応状況が変わったとき |
| `docs/experiments.md` | `config.py` や閾値・分散などのパラメータ変更試行を1件ずつ記録。テンプレートあり | パラメータを変更してシムを実行し、結果を観察したとき |

現時点（2026-07-21）での最優先課題は種分化不足（`docs/issues.md` #006）。原因候補として交配相手選択に地理的隔離がないこと、`calc_reproductive_compatibility` の閾値の緩さ、突然変異分散の小ささが挙がっている。この関連でパラメータを触ったら必ず `docs/experiments.md` に試行を記録すること。
