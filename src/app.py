# ==========================================
# 🌐 app.py：Flaskサーバー＆メインループ (植物グリッド対応版)
# ==========================================
from flask import Flask, render_template
from flask_socketio import SocketIO
import numpy as np
import time
from config import *
import engine
import terrain  # 🌏 NEW: Perlin Noise地形生成
import matplotlib.pyplot as plt
import matplotlib
matplotlib.use('Agg')
import os
import threading
import queue

app = Flask(__name__)
socketio = SocketIO(app, cors_allowed_origins="*")

# 🧬 【太郎系データ】
taro_x = np.zeros(MAX_TARO, dtype=np.float32)
taro_y = np.zeros(MAX_TARO, dtype=np.float32)
taro_alive = np.zeros(MAX_TARO, dtype=np.bool_)
t_energies = np.zeros(MAX_TARO, dtype=np.float32)
t_speeds = np.zeros(MAX_TARO, dtype=np.float32)
t_visions = np.zeros(MAX_TARO, dtype=np.float32)
t_fangs = np.zeros(MAX_TARO, dtype=np.float32)
t_sizes = np.zeros(MAX_TARO, dtype=np.float32)
t_angles = np.zeros(MAX_TARO, dtype=np.float32)
t_ages = np.zeros(MAX_TARO, dtype=np.int32)


# 🧠 【性格・AI系データ】
t_aggros = np.zeros(MAX_TARO, dtype=np.float32)
t_intels = np.zeros(MAX_TARO, dtype=np.float32)
t_fears = np.zeros(MAX_TARO, dtype=np.float32)

# 🫀 【内臓系データ】
t_true_stomach_acidities = np.zeros(MAX_TARO, dtype=np.float32)
t_forestomach_capas = np.zeros(MAX_TARO, dtype=np.float32)
t_cecum_sizes = np.zeros(MAX_TARO, dtype=np.float32)
t_intestine_lens = np.zeros(MAX_TARO, dtype=np.float32)

# 🏃‍♂️ NEW: 【運動・スタミナ系データ】
t_current_speeds = np.zeros(MAX_TARO, dtype=np.float32) # 現在出そうとしている速度
t_staminas = np.zeros(MAX_TARO, dtype=np.float32)       # 現在のスタミナ残量
t_max_staminas = np.zeros(MAX_TARO, dtype=np.float32)   # スタミナ最大値 (タンク容量)
t_lung_capas = np.zeros(MAX_TARO, dtype=np.float32)     # 肺活量 (回復力)
t_muscle_ratio = np.zeros(MAX_TARO, dtype=np.float32)   # 筋肉タイプ (0.0:赤筋 〜 1.0:白筋)

# 🧬 NEW: 【環境適応・体表系データ（Step 3）】
t_metabolisms = np.zeros(MAX_TARO, dtype=np.float32)           # 基礎代謝
t_fat_ratios = np.zeros(MAX_TARO, dtype=np.float32)            # 脂肪蓄積率（遺伝子：備蓄できる上限を決める）
t_fat_reserves = np.zeros(MAX_TARO, dtype=np.float32)          # 🦔 NEW: 脂肪備蓄量（状態値：飢餓時に燃焼される）
t_keratins = np.zeros(MAX_TARO, dtype=np.float32)              # ケラチン量（体表の厚さ）
t_keratin_types = np.zeros(MAX_TARO, dtype=np.float32)         # ケラチン基底タイプ (0.0:α哺乳類 〜 1.0:β爬虫鳥類)
t_keratin_complexities = np.zeros(MAX_TARO, dtype=np.float32)  # ケラチン構造の複雑さ (0.0:管/板 〜 1.0:枝分かれ)
t_nerve_densities = np.zeros(MAX_TARO, dtype=np.float32)       # 神経密集度（感覚毛）

# 🧬 【太郎系データ】の下あたりに追加！
t_microbiome = np.zeros(MAX_TARO, dtype=np.float32)
t_cooldowns = np.zeros(MAX_TARO, dtype=np.int32) # 🌟 NEW: 妊娠・交尾のクールダウン

# 🐣 NEW(デモ): 【繁殖期センシティビティ】環境キューへの依存度（0=無関心/日和見繁殖 〜 1=厳密）
t_photo_sensitivity = np.zeros(MAX_TARO, dtype=np.float32)     # 季節位置（日照量）への依存度
t_temp_sensitivity = np.zeros(MAX_TARO, dtype=np.float32)      # 気温への依存度
t_condition_sensitivity = np.zeros(MAX_TARO, dtype=np.float32) # 体調（脂肪備蓄充足率）への依存度

# 🕰️ NEW(デモ): 【繁殖位相（アロクロニック隔離）】系統ごとに好む季節位置（0〜1の円環）。
# photo_sensitivityが「季節をどれだけ重視するか」なのに対し、breeding_phaseは「どの季節を好むか」。
# 位相が半年ずれた系統同士はreadyになるタイミングが噛み合わなくなり、出会っても交配が
# 成立しにくくなる時間的隔離が生まれる（docs/issues.md #006 要因G末尾の追記を参照）。
t_breeding_phase = np.zeros(MAX_TARO, dtype=np.float32)

# 🦚 NEW(デモ): 【性選択】配偶者選びの好み（0.0=体格重視 〜 1.0=ケラチン装飾重視）
t_mate_preference = np.zeros(MAX_TARO, dtype=np.float32)

# 🦚 NEW(デモ): 【性選択の相場観】実際に出会ってきた相手の魅力度スコアの経験的な相場観。
# 母からの一部継承＋出会うたびに後天的に更新される（性的刷り込み、t_microbiomeと同じ
# 垂直伝播パターン）。calc_mate_acceptance_probability()でこの相場観との相対評価に使う。
t_mate_expectation = np.zeros(MAX_TARO, dtype=np.float32)

# 🧭 NEW(コンフォートゾーン、2026-08-01、試行#031): 【拠点と好奇心】拠点(t_home_x/t_home_y)は
# 生まれた場所に固定され、以後一切更新しない（旧: 現在地を追いかけ続けるEMAだったが、
# 追跡ループが軌道運動・固着を生んでいたため方針転換、docs/experiments.md #028〜#030参照）。
# コンフォートゾーン(COMFORT_RADIUS)の外に出た時だけ、戻るかどうかを確率で判定する
# （update_ai_integrated）。t_curiosityはその確率を左右する遺伝形質で、高いほど戻らず
# 突き進みやすい＝新天地のパイオニアになりうる（docs/issues.md #006関連）
t_home_x = np.zeros(MAX_TARO, dtype=np.float32)
t_home_y = np.zeros(MAX_TARO, dtype=np.float32)
t_curiosity = np.zeros(MAX_TARO, dtype=np.float32)

# ♀♂ NEW(デモ): 【性別】生来固定（陸上生物は後天的に性転換しない前提）、出生時に0.5で独立抽選。
# 親の性別からは継承しない（メンデル遺伝の性染色体分離と同じ扱い）。
# 0.0=メス（探す側・妊娠コストを払う）、1.0=オス（探される側・複数のメスから選ばれうる）
t_sex = np.zeros(MAX_TARO, dtype=np.float32)

# 🍽️ NEW(デモ): 【先天的な食性の重み（草・虫・肉の3軸スペクトラム）】
# 何を消化できるか（酸度・腸長・牙等）とは独立に、何を「食べようとするか」を決める。
# 人間の双子研究では食嗜好の遺伝率が野菜0.36〜0.54、肉0.44〜0.78程度と報告されており
# （docs/experiments.md参照）、先天要因が無視できない比重を持つ。3軸合計が常に1になる
# よう正規化することで「全部に高適性の万能型」を数学的に禁止し、後天的なt_microbiome
# （腸内環境ドリフト）と半々でブレンドして最終的な採餌試行確率を決める。
t_diet_pref_grass = np.zeros(MAX_TARO, dtype=np.float32)
t_diet_pref_bug    = np.zeros(MAX_TARO, dtype=np.float32)
t_diet_pref_meat   = np.zeros(MAX_TARO, dtype=np.float32)


# 🌱 【環境系データ（肉・そして「植物グリッド」）】
meat_x = np.zeros(MAX_MEAT, dtype=np.float32)
meat_y = np.zeros(MAX_MEAT, dtype=np.float32)
meat_amount = np.zeros(MAX_MEAT, dtype=np.float32)
meat_active = np.zeros(MAX_MEAT, dtype=np.bool_)
meat_age = np.zeros(MAX_MEAT, dtype=np.int32)
# 🌟 NEW: 植物と虫は「10x10の面（グリッド）」で管理する！

tree_grids = np.zeros((GRID_SIZE, GRID_SIZE), dtype=np.float32)  # 🌟 NEW
grass_grids = np.zeros((GRID_SIZE, GRID_SIZE), dtype=np.float32) # 🌟 NEW
rotten_wood_grids = np.zeros((GRID_SIZE, GRID_SIZE), dtype=np.float32)  # 🪵 NEW: 腐朽木ゾーン（倒木の蓄積量）
bug_grids = np.zeros((GRID_SIZE, GRID_SIZE), dtype=np.float32)
fish_grids = np.zeros((GRID_SIZE, GRID_SIZE), dtype=np.float32)  # 🐟 NEW: 水場の魚（river_gridsに紐づく資源、#006地理的隔離対策）
temperature_grids = np.zeros((GRID_SIZE, GRID_SIZE), dtype=np.float32)
# 🚀 #007対策: update_temperature_gridsが毎フレーム再計算していたセルごとの不変値
# （緯度・高度に基づく基準気温オフセットと季節振幅）のキャッシュ。地形生成直後に1回だけ計算する
temp_base_offset = np.zeros((GRID_SIZE, GRID_SIZE), dtype=np.float32)
temp_season_amp = np.zeros((GRID_SIZE, GRID_SIZE), dtype=np.float32)

# 🌏 【地形系データ】
altitude_grids = np.zeros((GRID_SIZE, GRID_SIZE), dtype=np.float32)  # 🏔️ 高度
moisture_grids = np.zeros((GRID_SIZE, GRID_SIZE), dtype=np.float32)  # 💧 水分量
river_grids = np.zeros((GRID_SIZE, GRID_SIZE), dtype=np.float32)     # 🌊 川の深さ

# 🗺️ 【空間グリッド＆通信バッファ】
# 🌟 FIX: 点の植物（f_counts等）を全削除！
m_counts = np.zeros((GRID_SIZE, GRID_SIZE), dtype=np.int32)
m_idx = np.full((GRID_SIZE, GRID_SIZE, 500), -1, dtype=np.int32)
t_counts = np.zeros((GRID_SIZE, GRID_SIZE), dtype=np.int32)
t_idx = np.full((GRID_SIZE, GRID_SIZE, 50), -1, dtype=np.int32)

buffer_taro = np.zeros(MAX_TARO * 8, dtype=np.float32)
buffer_plants = np.zeros(GRID_SIZE * GRID_SIZE * 3, dtype=np.float32) # 🌟 NEW: 木・草・腐朽木の濃淡を送るバッファ
buffer_meat = np.zeros(MAX_MEAT * 2, dtype=np.float32)
death_stats = np.zeros(4, dtype=np.int64)
# 🔬 TEMP(調査用・後で削除): 死因×食性カテゴリの内訳（行=草食/虫食/肉食/雑食、列=寿命/餓死/被食）
death_stats_by_diet = np.zeros((4, 3), dtype=np.int64)
next_taro_slot = np.zeros(1, dtype=np.int64)  # 🚀 NEW: 空きスロット探索のカーソル位置
next_meat_slot = np.zeros(1, dtype=np.int64)  # 🚀 NEW: 肉スロット探索のカーソル位置

# shape: (GRID_SIZE, GRID_SIZE, MAX_PLANT_SLOTS)
plant_slot_types   = np.full((GRID_SIZE, GRID_SIZE, MAX_PLANT_SLOTS), -1, dtype=np.int32)
plant_slot_amounts = np.zeros((GRID_SIZE, GRID_SIZE, MAX_PLANT_SLOTS), dtype=np.float32)

# 🍽️ NEW: 食性の色分けを先天的な食性重み(t_diet_pref_*)ベースに統一するための共通ヘルパー。
# 従来はt_fangs（何を消化できるか）だけで緑/黄/赤に色分けしていたが、これは「何を
# 食べようとするか」を先天的に決めるt_diet_pref_grass/bug/meatの導入前の設計のまま
# 取り残されていた（牙は鋭いが実際は草を好む個体、等のズレが可視化できなかった）。
# R=meat_pref, G=grass_pref, B=bug_pref の直接マッピングで「実際に何を好むか」を表す。
def diet_pref_colors(dpg, dpb, dpm, alpha=0.6):
    n = len(dpg)
    colors = np.zeros((n, 4))
    colors[:, 0] = dpm  # R: 肉食傾向
    colors[:, 1] = dpg  # G: 草食傾向
    colors[:, 2] = dpb  # B: 虫食傾向
    colors[:, 3] = alpha
    return colors

def save_evolution_graph(taro_alive, t_fangs, t_intestine_lens, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, frame_count):
    alive_idx = np.where(taro_alive)[0]
    if len(alive_idx) == 0: return

    colors = diet_pref_colors(t_diet_pref_grass[alive_idx], t_diet_pref_bug[alive_idx], t_diet_pref_meat[alive_idx], alpha=0.4)
    plt.figure(figsize=(8, 6))
    plt.scatter(t_fangs[alive_idx], t_intestine_lens[alive_idx], c=colors, s=10)
    plt.title(f"Evolution: Fangs vs Intestine (Frame: {frame_count})")
    plt.xlabel("Fangs (0.0: Herbivore <---> 1.0: Carnivore)")
    plt.ylabel("Intestine Length")
    plt.xlim(-0.1, 1.1)
    plt.ylim(-0.1, 1.1)
    plt.grid(True, linestyle='--', alpha=0.6)

    # 🌟 固定ファイル名で上書き保存
    os.makedirs("graphs", exist_ok=True)
    plt.savefig("graphs/evolution_latest.png")
    plt.close()

def save_stamina_graph(taro_alive, t_muscle_ratio, t_lung_capas, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, frame_count):
    alive_idx = np.where(taro_alive)[0]
    if len(alive_idx) == 0: return

    # 🍽️ 食性による色分け（先天的な食性重みベース、diet_pref_colors参照）
    colors = diet_pref_colors(t_diet_pref_grass[alive_idx], t_diet_pref_bug[alive_idx], t_diet_pref_meat[alive_idx])

    plt.figure(figsize=(8, 6))
    plt.scatter(t_muscle_ratio[alive_idx], t_lung_capas[alive_idx], c=colors, s=15)
    plt.title(f"Stamina & Muscle: Recovery vs Speed (Frame: {frame_count})")
    plt.xlabel("Muscle Ratio (0:Red/Slow <---> 1:White/Fast)")
    plt.ylabel("Lung Capacity (Recovery)")
    plt.xlim(-0.1, 1.1)
    plt.ylim(-0.1, 1.1)
    plt.grid(True, linestyle='--', alpha=0.6)

    # 🌟 固定ファイル名で上書き保存
    os.makedirs("graphs", exist_ok=True)
    plt.savefig("graphs/stamina_latest.png")
    plt.close()

def save_digestion_graph(taro_alive, t_forestomach_capas, t_cecum_sizes, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, frame_count):
    alive_idx = np.where(taro_alive)[0]
    if len(alive_idx) == 0: return

    # 🍽️ 食性による色分け（先天的な食性重みベース、diet_pref_colors参照）
    colors = diet_pref_colors(t_diet_pref_grass[alive_idx], t_diet_pref_bug[alive_idx], t_diet_pref_meat[alive_idx])

    plt.figure(figsize=(8, 6))
    plt.scatter(t_forestomach_capas[alive_idx], t_cecum_sizes[alive_idx], c=colors, s=15)
    plt.title(f"Digestion Evolution: Forestomach vs Cecum (Frame: {frame_count})")
    plt.xlabel("Forestomach Capacity (Cow-like / Foregut Fermenter)")
    plt.ylabel("Cecum Size (Horse-like / Hindgut Fermenter)")
    plt.xlim(-0.1, 1.1)
    plt.ylim(-0.1, 1.1)
    plt.grid(True, linestyle='--', alpha=0.6)

    os.makedirs("graphs", exist_ok=True)
    plt.savefig("graphs/digestion_latest.png")
    plt.close()

def save_size_graph(taro_alive, t_sizes, t_speeds, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, frame_count):
    alive_idx = np.where(taro_alive)[0]
    if len(alive_idx) == 0: return

    # 🍽️ 食性による色分け（先天的な食性重みベース、diet_pref_colors参照）
    colors = diet_pref_colors(t_diet_pref_grass[alive_idx], t_diet_pref_bug[alive_idx], t_diet_pref_meat[alive_idx])

    plt.figure(figsize=(8, 6))
    plt.scatter(t_sizes[alive_idx], t_speeds[alive_idx], c=colors, s=15)
    plt.title(f"Size vs Speed (Frame: {frame_count})")
    plt.xlabel("Body Size (0.5: Small <---> 3.0: Large)")
    plt.ylabel("Base Speed")
    plt.xlim(0.0, 3.5)
    plt.ylim(0.0, 4.5)
    plt.grid(True, linestyle='--', alpha=0.6)

    # 🌟 サイズとスピードのグラフとして保存
    os.makedirs("graphs", exist_ok=True)
    plt.savefig("graphs/size_latest.png")
    plt.close()

@app.route('/')
def index():
    return render_template('index.html')

@socketio.on('connect')
def handle_connect():
    """クライアント接続時に地形データを送信（1回だけ）
    
    【なぜ接続時に送るのか？】
    地形はシミュレーション中に変化しないから、
    毎フレーム送る必要はない。クライアントが接続した
    瞄間に1回だけ送ることで帯域を節約する。
    """
    if np.any(altitude_grids > 0):
        terrain_buf = np.zeros(GRID_SIZE * GRID_SIZE * 3, dtype=np.float32)
        terrain_buf[0::3] = altitude_grids.ravel()
        terrain_buf[1::3] = river_grids.ravel()
        terrain_buf[2::3] = moisture_grids.ravel()
        socketio.emit('terrain_data', terrain_buf.tobytes())

def run_simulation():
    print("🌍 宇宙を初期化中...")
    
    # 🏔️ Perlin Noiseによる地形生成
    altitude_grids[:] = terrain.generate_altitude((GRID_SIZE, GRID_SIZE))
    river_grids[:] = terrain.generate_river(altitude_grids)
    moisture_grids[:] = terrain.generate_moisture(altitude_grids, river_grids)
    # 🚀 #007対策: 緯度・高度による気温の不変部分を1回だけ計算してキャッシュ
    engine.precompute_temperature_static(altitude_grids, temp_base_offset, temp_season_amp)

    # 🌿 NEW: 植物の初期化（虫が発生するために必須）
    # 木の初期分布：水分に比例＋ランダム
    tree_grids[:] = np.random.uniform(80.0, 300.0, (GRID_SIZE, GRID_SIZE)) * moisture_grids
    tree_grids[:] = np.maximum(0.0, np.minimum(tree_grids, 600.0))
    
    # 草の初期分布：水分に比例＋樹冠ペナルティを考慮
    # 🐛 修正(2026-08-22): クレイドル集中スポーン(75体)の局所消費に初期量が全く
    # 足りておらず、診断runでクレイドル中心核(半径5セル)のgrass合計がF20〜F40で
    # 90%超減少、悪いseedでは文字通りゼロまで落ち切って1000F以上そのままという
    # 現象を実測（docs/issues.md #006参照）。虫食い個体が足元の食料ほぼゼロの
    # 状態で共食いに走る直接の引き金になっていたため、初期量を2倍に引き上げる。
    # bug_gridsはgrass_gridsから導出されるため（下記）、この変更で自動的に
    # 虫の初期量も底上げされる
    initial_shade = np.maximum(0.0, np.minimum(1.0, (tree_grids - 300.0) / 300.0))
    grass_grids[:] = np.random.uniform(400.0, 800.0, (GRID_SIZE, GRID_SIZE)) * moisture_grids * (1.0 - initial_shade)
    grass_grids[:] = np.maximum(0.0, grass_grids)
    for r in range(GRID_SIZE):
        for c in range(GRID_SIZE):
            if grass_grids[r, c] > 0:
                plant_slot_types[r, c, 0]   = 0    # 石松類
                plant_slot_amounts[r, c, 0] = grass_grids[r, c]
            if tree_grids[r, c] > 0:
                plant_slot_types[r, c, 1]   = 2    # 鱗木
                plant_slot_amounts[r, c, 1] = tree_grids[r, c]
    # 虫の初期分布：草に依存して自動計算
    bug_grids[:] = (grass_grids * 1.5) - (tree_grids * 0.8)
    bug_grids[:] = np.maximum(0.0, bug_grids)
    
    print(f"🌳 初期木密度: min={tree_grids.min():.1f}, max={tree_grids.max():.1f}, mean={tree_grids.mean():.1f}")
    print(f"🌿 初期草密度: min={grass_grids.min():.1f}, max={grass_grids.max():.1f}, mean={grass_grids.mean():.1f}")
    print(f"🦗 初期虫密度: min={bug_grids.min():.1f}, max={bug_grids.max():.1f}, mean={bug_grids.mean():.1f}")
    
    # 🐣 NEW: 初期スポーンをマップ全体のランダム散布から「湿地帯クレイドル」への
    # 集中スポーンに変更（2026-07-30）。
    #
    # 生物学的動機: このシムの出発点である太郎はイクチオステガ仕様（無羊膜類・皮膚呼吸
    # 依存で乾燥に弱い）であり、デボン紀の四肢動物が水辺で進化してから乾燥地・森林などへ
    # 進出していったのと同じ経緯を辿らせる方が自然。生息地選好（calc_habitat_discomfort、
    # 試行#001/#016）は既に実装済みなので、水辺の一角から始めて他の環境へ分散していく
    # 過程をそのまま観察できる。
    #
    # 構造的な動機（本命）: マップ全体にランダム散布すると、個体数が下がったときに
    # 「アリー効果」で詰む。2D一様分布での平均最近傍距離は約0.5/sqrt(N/面積)で、
    # N=150（このシムでこれまで「安定点」とされてきた値）でも理論値は約4.08と、
    # 交配探索半径3.0を既に上回る。実際run4のログでも、pop~90台では出生率2〜6%/60F
    # だったのが、pop<40で出生率がほぼゼロに崩壊し、pop<20で完全停止していた
    # （docs/issues.md参照）。水辺の一角に集中スポーンして初期密度を上げることで、
    # この構造的な出会えなさを解消する。
    CRADLE_MOISTURE_THRESHOLD = 0.5  # DESICCATION_MOISTURE_THRESHOLDと同じ基準（湿潤とみなす水分量）
    cradle_candidates = np.argwhere((moisture_grids > CRADLE_MOISTURE_THRESHOLD) & (river_grids < 0.5))
    if len(cradle_candidates) > 0:
        cradle_row, cradle_col = cradle_candidates[np.random.randint(len(cradle_candidates))]
        cradle_x = cradle_col * GRID_SCALE + GRID_SCALE / 2.0
        cradle_y = cradle_row * GRID_SCALE + GRID_SCALE / 2.0
        print(f"🐣 生命の揺りかご（湿地帯）: グリッド({cradle_row},{cradle_col}) ワールド座標({cradle_x:.1f}, {cradle_y:.1f})")
    else:
        # 候補が見つからない極端な地形（乾燥しすぎ等）へのフォールバック
        cradle_x, cradle_y = WORLD_SIZE / 2.0, WORLD_SIZE / 2.0
        print("⚠️ 湿地帯クレイドル候補が見つからず、マップ中央にフォールバック")

    # クレイドル中心からの散らばり幅（正規分布の標準偏差）。N=75個体でこの範囲に
    # 収まれば平均最近傍距離が探索半径3.0に対して十分小さくなる
    CRADLE_SPREAD = 8.0

    for i in range(75):
        # 🌊 川の上に生まれないようにする（クレイドル周辺で陸地を探す）
        for _attempt in range(100):
            x = max(0.0, min(np.random.normal(cradle_x, CRADLE_SPREAD), WORLD_SIZE - 0.001))
            y = max(0.0, min(np.random.normal(cradle_y, CRADLE_SPREAD), WORLD_SIZE - 0.001))
            gx = max(0, min(int(x / GRID_SCALE), GRID_SIZE - 1))
            gy = max(0, min(int(y / GRID_SCALE), GRID_SIZE - 1))
            if river_grids[gy, gx] < 0.5:  # 川でない場所にスポーン
                break
        taro_x[i], taro_y[i] = x, y
        t_home_x[i], t_home_y[i] = x, y
        t_curiosity[i] = np.random.uniform(0.0, 1.0)
        t_speeds[i] = np.random.uniform(1.0, 3.0)
        t_visions[i] = 10.0
        
        # 🌟 イクチオステガ仕様（肉食）！
       # 🌟 虫食最適値（0.5）を中心としたガウス分布
        # 多様性を保ちつつ、虫食効率が高い個体を優遇する
        t_fangs[i] = np.random.normal(0.5, 0.10)  # 平均 0.5, 標準偏差 0.10
        t_fangs[i] = np.clip(t_fangs[i], 0.0, 1.0)  # 0.0～1.0 の範囲に制限
        # 単位をmと定義
        # 初期値：イクチオステガ ≈ 1.0m
        t_sizes[i] = np.random.uniform(0.8, 1.2)
        
        # 闘争本能は普通（虫メインだけど、たまに共食いする）
        t_aggros[i] = np.random.uniform(0.3, 0.7) 
        t_intels[i] = np.random.uniform(0.0, 1.0)
        t_fears[i] = np.random.uniform(0.0, 1.0) 
        
        # 🌟 胃酸強め（虫の殻を溶かす）、腸は短い
        t_true_stomach_acidities[i] = 0.77 
        t_forestomach_capas[i] = 0.0
        t_cecum_sizes[i] = 0.0
        t_intestine_lens[i] = 0.3

        # 🏃‍♂️ NEW: スタミナ・運動器官の初期化（インデックス[i]で個別に代入！）
        t_max_staminas[i] = np.random.uniform(50.0, 200.0)
        t_staminas[i] = t_max_staminas[i]
        t_lung_capas[i] = np.random.uniform(0.1, 1.0)
        t_muscle_ratio[i] = np.random.uniform(0.0, 1.0)

        # 🧬 NEW: 環境適応系の初期化
        t_metabolisms[i] = np.random.uniform(0.2, 0.8)
        t_fat_ratios[i] = np.random.uniform(0.1, 0.5)
        t_keratins[i] = np.random.uniform(0.0, 0.3)             # 最初は少しだけ
        t_keratin_types[i] = np.random.choice([0.0, 1.0])       # αかβのどちらかに極端に振る（系統の決定）
        t_keratin_complexities[i] = np.random.uniform(0.0, 0.2) # 最初は単純な構造
        t_nerve_densities[i] = np.random.uniform(0.0, 0.3)

        # 🐣 NEW(デモ): 繁殖期センシティビティ。0〜1で完全ランダム初期化し、
        # 「季節を厳密に見る個体」から「日和見的に無関係な個体」まで最初から分散させる
        t_photo_sensitivity[i] = np.random.uniform(0.0, 1.0)
        t_temp_sensitivity[i] = np.random.uniform(0.0, 1.0)
        t_condition_sensitivity[i] = np.random.uniform(0.0, 1.0)

        # 🕰️ NEW(デモ): 繁殖位相。0〜1で完全ランダム初期化し、最初から全季節に
        # 好みが分散した状態からスタートする（特定の位相を初期集団に埋め込まない）
        t_breeding_phase[i] = np.random.uniform(0.0, 1.0)

        # 🦚 NEW(デモ): 性選択の好み。0〜1で完全ランダム初期化
        t_mate_preference[i] = np.random.uniform(0.0, 1.0)

        # 🦚 NEW(デモ): 性選択の相場観。まだ誰とも出会っていない初期集団なので0〜1で完全ランダム初期化
        t_mate_expectation[i] = np.random.uniform(0.0, 1.0)

        # ♀♂ NEW(デモ): 性別。1/2でランダム抽選（親の性別と無関係）
        t_sex[i] = 0.0 if np.random.random() < 0.5 else 1.0

        # 🍽️ NEW(デモ): 先天的な食性の重み（草・虫・肉）。3つの一様乱数を合計1に
        # 正規化することでシンプレックス上に一様分布させる（Dirichlet(1,1,1)相当）
        # 🐛 修正(2026-08-01): 上記は消化能力（t_fangs≈0.5=虫食い最適、前胃/盲腸=0で草は
        # ほぼ消化不能、真の胃酸/短腸は虫・肉向き）と無関係に完全ランダムだったため、
        # 理論上は創始個体の約2/3が体の作りと合わない食性（草・肉優先）を持って生まれ、
        # 実際にはほぼ消化できない食料を漁って飢えるという構造的な矛盾があった
        # （docs/issues.md #006関連の議論を参照）。虫の範囲だけ広げてグラス/肉より
        # 優先されやすくすることで体の作りと選好を合わせつつ、多様性（将来の食性分化の種）
        # は完全には潰さない範囲で残す
        _dpg = np.random.uniform(0.0, 1.0)
        _dpb = np.random.uniform(0.0, 3.0)
        _dpm = np.random.uniform(0.0, 1.0)
        _dp_sum = _dpg + _dpb + _dpm
        t_diet_pref_grass[i] = _dpg / _dp_sum
        t_diet_pref_bug[i]   = _dpb / _dp_sum
        t_diet_pref_meat[i]  = _dpm / _dp_sum

        # 初期エネルギー（虫を主食にして生き延びる）
        # 🌟 NEW: 初期エネルギーを動的に計算
        # 最初の 1000フレーム（植物成長期）を生き延びるために必要なエネルギーを計算
        size = t_sizes[i]  # 0.8 ~ 1.2
        speed = t_speeds[i]  # 1.0 ~ 3.0
        
        # 基本維持コスト（初期化で使用される値）
        organ_cost = 0.0  # 初期状態では内臓は未発達
        base_cost = 0.1 + ((size ** 2) * 0.15) + (speed * 0.05)
        metabolism_multiplier = 0.5 + t_metabolisms[i]
        
        daily_cost = base_cost * metabolism_multiplier
        survival_frames = 1000  # 虫が発生するまでの時間
        min_energy = daily_cost * survival_frames * 1.5  # 安全係数 1.5
        
        # 初期エネルギーを設定（最小 1000, 最大 3000）
        t_energies[i] = max(1000.0, min(3000.0, min_energy))
        
        print(f"  個体 {i}: 体サイズ {size:.2f}, 必要エネルギー {min_energy:.1f} → 割当 {t_energies[i]:.1f}") 
        taro_alive[i] = True

    print("✨ シミュレーション開始！")
    frame_count = 0
    while True:
        start_time = time.time()
        frame_count += 1

        # ====================================================
        # 🌍 Layer 0: Planetary Update (気候と季節)
        # ====================================================
        # climate_phase: 0.0 (春) -> 0.25 (夏) -> 0.5 (秋) -> 0.75 (冬) -> 1.0 (春)
        climate_phase = (frame_count % YEAR_LENGTH) / float(YEAR_LENGTH)
        
        # 太陽の高さ（夏至で最高、冬至で最低）: -1.0 〜 1.0
        sun_angle = np.sin(climate_phase * 2.0 * np.pi - np.pi/2.0)
        
        # 🌡️ グローバル気温: 夏は25度、冬は-5度前後
        global_temperature = 10.0 + sun_angle * 15.0
        
        # ☀️ 日照量: 冬は減る (0.2 〜 1.0)
        global_sunlight = 0.6 + sun_angle * 0.4
        global_sunlight = max(0.0, min(1.0, global_sunlight))

        # ====================================================
        # エンジン処理
        # ====================================================
        # 🌟 NEW: 植物の成長処理（気温と日照に依存）
        engine.update_temperature_grids(temperature_grids, temp_base_offset, temp_season_amp, sun_angle)

        engine.process_plants(plant_slot_types, plant_slot_amounts, tree_grids, grass_grids, moisture_grids, temperature_grids, global_sunlight, rotten_wood_grids)

        engine.build_grids(meat_x, meat_y, meat_active, taro_x, taro_y, taro_alive, m_counts, m_idx, t_counts, t_idx)

        # 各関数に必要なグリッドデータを渡す
        engine.update_ai_integrated(taro_x, taro_y, taro_alive, t_energies, t_visions, t_fangs, t_sizes, t_aggros, t_intels, t_fears, t_angles, meat_x, meat_y, meat_active, m_counts, m_idx, t_counts, t_idx, t_true_stomach_acidities, t_forestomach_capas, t_intestine_lens, t_microbiome, grass_grids, t_speeds, t_current_speeds, river_grids, t_keratins, t_nerve_densities, t_staminas, t_max_staminas, tree_grids, moisture_grids, fish_grids, t_home_x, t_home_y, t_curiosity, t_ages)

        engine.update_movement_and_stamina(taro_x, taro_y, taro_alive, t_angles, t_speeds, t_current_speeds, t_sizes, t_staminas, t_max_staminas, t_lung_capas, t_muscle_ratio, t_energies, river_grids, t_fat_ratios, t_keratins, t_keratin_types, t_keratin_complexities, temperature_grids,t_intestine_lens, moisture_grids)

        engine.process_interactions(taro_x, taro_y, taro_alive, t_energies, t_fangs, t_sizes, t_true_stomach_acidities, t_forestomach_capas, t_intestine_lens, t_cecum_sizes, t_speeds, t_visions, t_aggros, t_intels, t_fears, meat_x, meat_y, meat_amount, meat_active, m_counts, m_idx, t_counts, t_idx, t_ages, t_microbiome, grass_grids, death_stats, t_max_staminas, t_lung_capas, t_muscle_ratio, t_staminas, meat_age, t_cooldowns, t_metabolisms, t_fat_ratios, t_fat_reserves, t_keratins, t_keratin_types, t_keratin_complexities, t_nerve_densities, next_taro_slot, global_sunlight, climate_phase, temperature_grids, t_photo_sensitivity, t_temp_sensitivity, t_condition_sensitivity, t_breeding_phase, t_mate_preference, t_mate_expectation, t_sex, next_meat_slot, tree_grids, plant_slot_types, plant_slot_amounts, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, death_stats_by_diet, rotten_wood_grids, fish_grids, t_home_x, t_home_y, t_curiosity)

        engine.process_life_cycle(taro_x, taro_y, taro_alive, t_energies, t_speeds, t_visions, t_fangs, t_sizes, t_aggros, t_intels, t_true_stomach_acidities, t_forestomach_capas, t_intestine_lens, t_cecum_sizes, meat_x, meat_y, meat_amount, meat_active, t_ages, death_stats, meat_age, t_cooldowns, t_metabolisms, t_keratins, t_nerve_densities, t_fat_ratios, t_fat_reserves, next_meat_slot, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, death_stats_by_diet)

        engine.process_meat_decay(meat_amount, meat_active, meat_age)

        engine.update_microbiome_survival(taro_alive, t_microbiome, t_sizes, t_true_stomach_acidities, t_forestomach_capas, t_cecum_sizes)

        engine.process_bugs(taro_x, taro_y, taro_alive, t_energies, t_true_stomach_acidities, t_microbiome, bug_grids, tree_grids, grass_grids, t_fangs, moisture_grids, plant_slot_types, plant_slot_amounts, t_diet_pref_bug)

        engine.process_fish(fish_grids, river_grids)

        engine.debug_energy_trace(taro_alive, t_energies, t_sizes, t_speeds, t_ages, frame_count, interval=100)

        # ====================================================
        # 荷造りと送信
        # ====================================================
        t_len = engine.extract_taro_render_data(taro_x, taro_y, taro_alive, t_speeds, t_visions, t_fangs, t_sizes, t_true_stomach_acidities, t_intestine_lens, buffer_taro, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat)
        p_len = engine.extract_plant_render_data(tree_grids, grass_grids, rotten_wood_grids, buffer_plants) # 🌟 NEW: 面のデータを抽出！
        m_len = engine.extract_active_coords(meat_x, meat_y, meat_active, buffer_meat)
        
        socketio.emit('taro_data', buffer_taro[:t_len].tobytes())
        socketio.emit('plant_data', buffer_plants[:p_len].tobytes()) # 🌟 名前を plant_data へ変更！
        socketio.emit('meat_data', buffer_meat[:m_len].tobytes())
        
        calc_time = time.time() - start_time
        
        if frame_count % 60 == 0:
            fps = 1.0 / calc_time if calc_time > 0 else 0
            alive_idx = np.where(taro_alive)[0]
            total_taro = len(alive_idx)
            
            if total_taro > 0:
                # 🍽️ NEW: 分類基準をt_fangs(何を消化できるか)からdiet_pref(何を食べようと
                # するか)に変更。3軸のうちどれかが0.5以上なら「その食性が優勢」、
                # どれも0.5未満なら「雑食」（僅差でどれも突出していない個体）とする
                alive_dpg = t_diet_pref_grass[alive_idx]
                alive_dpb = t_diet_pref_bug[alive_idx]
                alive_dpm = t_diet_pref_meat[alive_idx]
                herb = np.sum(alive_dpg >= 0.5)
                bug_dom = np.sum(alive_dpb >= 0.5)
                carni = np.sum(alive_dpm >= 0.5)
                omni = total_taro - herb - bug_dom - carni
                print(f"⏱️ FPS:{fps:.0f} | 太郎:{total_taro}匹 (🌿草:{herb} 🦗虫:{bug_dom} 🍖肉:{carni} 🥩雑:{omni}) | 肉:{np.sum(meat_active)}")

                # 🔬 TEMP DIAGNOSTIC(草の収容力調整用・後で削除): 草の総量と分散圧(密度項)の推移を並べて見る
                total_grass = np.sum(grass_grids)
                density_ratio = np.clip(t_counts.astype(np.float64) / 50.0, 0.0, 1.0)
                mean_density_term = np.mean(density_ratio)
                busy_cell_frac = np.mean(density_ratio > 0.3)
                print(f"   🔬 草総量:{total_grass:.0f} | 密度項平均:{mean_density_term:.3f} | 密度項>0.3のセル比率:{busy_cell_frac:.3f}")

                # 🌟 NEW: 死因レポートの出力
                d_age = death_stats[0]
                d_starve = death_stats[1]
                d_eaten = death_stats[2]
                total_deaths = d_age + d_starve + d_eaten
                avg_lifespan = death_stats[3] // total_deaths if total_deaths > 0 else 0
                
                
                print(f"   💀 死因レポート [直近60F] | 寿命:{d_age} 餓死:{d_starve} 被食:{d_eaten} | 死亡時平均年齢:{avg_lifespan}F")

                # 🔬 TEMP(調査用・後で削除): 食性カテゴリ別の死因内訳（草食ニッチ消滅の原因調査、docs/issues.md参照）
                diet_labels = ["草食", "虫食", "肉食", "雑食"]
                diet_death_parts = []
                for dc in range(4):
                    dd_age, dd_starve, dd_eaten = death_stats_by_diet[dc]
                    if dd_age + dd_starve + dd_eaten > 0:
                        diet_death_parts.append(f"{diet_labels[dc]}(寿命{dd_age}/餓死{dd_starve}/被食{dd_eaten})")
                if diet_death_parts:
                    print(f"   🔬 食性別死因: " + " ".join(diet_death_parts))
                death_stats_by_diet[:] = 0

                # 次の60フレームのためにリセット
                death_stats[:] = 0
            else:
                print(f"⏱️ FPS:{fps:.0f} | 太郎: 絶滅... | 肉:{np.sum(meat_active)}")
        if frame_count % 100 == 0:
            # 🚀 #007対策: 7枚のグラフ保存は同期実行だと約1.6秒/100フレームかかりメインループを
            # 止めていた（合成データでの実測値）。配列コピーをキューに積むだけの非同期処理に変更
            schedule_graph_save(frame_count)
        socketio.sleep(max(0, 0.016 - calc_time))

# 🦠 NEW: 腸内細菌 vs 牙（食性との相関グラフ）
def save_microbiome_graph(taro_alive, t_microbiome, t_fangs, t_intestine_lens, frame_count):
    alive_idx = np.where(taro_alive)[0]
    if len(alive_idx) == 0: return

    # 腸の長さで色分け（長い腸=草食適応=緑、短い腸=肉食適応=赤）
    intestines = t_intestine_lens[alive_idx]
    colors = np.zeros((len(alive_idx), 4))
    for i, l in enumerate(intestines):
        # 腸が長いほど緑、短いほど赤
        colors[i] = [1.0 - l, l, 0.2, 0.5]

    plt.figure(figsize=(8, 6))
    sc = plt.scatter(t_fangs[alive_idx], t_microbiome[alive_idx], c=colors, s=15)
    plt.title(f"Microbiome vs Fangs (Frame: {frame_count} / Pop: {len(alive_idx)})")
    plt.xlabel("Fangs (0.0: Herbivore <---> 1.0: Carnivore)")
    plt.ylabel("Microbiome (腸内細菌定着度)")
    plt.xlim(-0.1, 1.1)
    plt.ylim(-0.05, 1.05)
    plt.axvline(x=0.2, color='green', linestyle='--', alpha=0.5, label='Herbivore')
    plt.axvline(x=0.8, color='red', linestyle='--', alpha=0.5, label='carnivorous')
    plt.legend(fontsize=8)
    plt.grid(True, linestyle='--', alpha=0.6)
    os.makedirs("graphs", exist_ok=True)
    plt.savefig("graphs/microbiome_latest.png")
    plt.close()

# 📊 NEW: 食性分布ヒストグラム（雑食が多いのか閾値の問題かを判断）
def save_diet_histogram(taro_alive, t_fangs, t_intestine_lens, t_microbiome, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, frame_count):
    alive_idx = np.where(taro_alive)[0]
    if len(alive_idx) == 0: return

    fig, axes = plt.subplots(1, 4, figsize=(19, 5))
    fig.suptitle(f"Diet Distribution (Frame: {frame_count} / Pop: {len(alive_idx)})", fontsize=12)

    # 左: 牙の分布ヒストグラム
    axes[0].hist(t_fangs[alive_idx], bins=20, range=(0, 1), color='steelblue', edgecolor='black', alpha=0.7)
    axes[0].axvline(x=0.2, color='green', linestyle='--', label='Herbivore(0.2)')
    axes[0].axvline(x=0.8, color='red', linestyle='--', label='carnivorous(0.8)')
    axes[0].set_title("牙の分布（食性スペクトラム）")
    axes[0].set_xlabel("Fangs")
    axes[0].set_ylabel("Number of individuals")
    axes[0].legend(fontsize=8)
    axes[0].grid(True, alpha=0.4)

    # 中: 腸の長さの分布
    axes[1].hist(t_intestine_lens[alive_idx], bins=20, range=(0, 1), color='mediumseagreen', edgecolor='black', alpha=0.7)
    axes[1].set_title("腸の長さの分布")
    axes[1].set_xlabel("Intestine Length (長い=草食適応)")
    axes[1].set_ylabel("Number of individuals")
    axes[1].grid(True, alpha=0.4)

    # 右: 腸内細菌の分布
    axes[2].hist(t_microbiome[alive_idx], bins=20, range=(0, 1), color='mediumpurple', edgecolor='black', alpha=0.7)
    axes[2].set_title("腸内細菌定着度の分布")
    axes[2].set_xlabel("Microbiome (0=なし, 1=定着)")
    axes[2].set_ylabel("Number of individuals")
    axes[2].grid(True, alpha=0.4)

    # 🍽️ NEW: 先天的な食性重み（何を食べようとするか）の分布。左のfangs(何を消化できるか)と
    # 対になる後天/先天ペアで、消化能力と行動意欲がどれだけ一致/乖離しているかを俯瞰できる
    axes[3].hist(t_diet_pref_grass[alive_idx], bins=20, range=(0, 1), color='green', edgecolor='black', alpha=0.5, label='Grass')
    axes[3].hist(t_diet_pref_bug[alive_idx],   bins=20, range=(0, 1), color='blue',  edgecolor='black', alpha=0.5, label='Bug')
    axes[3].hist(t_diet_pref_meat[alive_idx],  bins=20, range=(0, 1), color='red',   edgecolor='black', alpha=0.5, label='Meat')
    axes[3].set_title("先天的な食性重みの分布")
    axes[3].set_xlabel("Preference weight (3軸合計=1)")
    axes[3].set_ylabel("Number of individuals")
    axes[3].legend(fontsize=8)
    axes[3].grid(True, alpha=0.4)

    plt.tight_layout()
    os.makedirs("graphs", exist_ok=True)
    plt.savefig("graphs/diet_histogram_latest.png")
    plt.close()

# 🍽️ NEW: 先天的な食性重み（草・虫・肉の3軸スペクトラム）の三角図（ternary plot）
# 3軸の合計は常に1なので、正三角形の重心座標系にプロットすると分布がそのまま見える
def save_diet_pref_graph(taro_alive, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, t_fangs, frame_count):
    alive_idx = np.where(taro_alive)[0]
    if len(alive_idx) == 0: return

    grass = t_diet_pref_grass[alive_idx]
    bug   = t_diet_pref_bug[alive_idx]
    meat  = t_diet_pref_meat[alive_idx]

    # 頂点配置: 草=(0,0)、虫=(1,0)、肉=(0.5, sqrt(3)/2)
    sqrt3_2 = np.sqrt(3) / 2
    x = bug * 1.0 + meat * 0.5
    y = meat * sqrt3_2

    # 既存グラフ共通の食性配色（緑:草食, 赤:肉食, 黄:雑食）をfangsで判定
    fangs = t_fangs[alive_idx]
    colors = np.zeros((len(alive_idx), 4))
    for i, f in enumerate(fangs):
        if f <= 0.2: colors[i] = [0.2, 0.8, 0.2, 0.6]
        elif f >= 0.8: colors[i] = [0.8, 0.2, 0.2, 0.6]
        else: colors[i] = [0.8, 0.8, 0.2, 0.6]

    plt.figure(figsize=(7, 6.5))
    # 三角形の外枠
    triangle_x = [0, 1, 0.5, 0]
    triangle_y = [0, 0, sqrt3_2, 0]
    plt.plot(triangle_x, triangle_y, color='black', linewidth=1)
    plt.scatter(x, y, c=colors, s=15)
    plt.text(-0.05, -0.05, "Grass", fontsize=11, ha='center')
    plt.text(1.05, -0.05, "Bug", fontsize=11, ha='center')
    plt.text(0.5, sqrt3_2 + 0.04, "Meat", fontsize=11, ha='center')
    plt.title(f"Innate Diet Preference (Frame: {frame_count} / Pop: {len(alive_idx)})")
    plt.xlim(-0.15, 1.15)
    plt.ylim(-0.15, sqrt3_2 + 0.15)
    plt.axis('off')
    plt.gca().set_aspect('equal')
    os.makedirs("graphs", exist_ok=True)
    plt.savefig("graphs/diet_pref_latest.png")
    plt.close()

# 🦚 NEW: 性選択（Step12）の可視化。engine.pyのspawn_child/attempt_matingで交叉・変異している
# t_mate_preference/t_mate_expectation/t_sexが従来7枚のどのグラフにも登場していなかった。
def save_mate_selection_graph(taro_alive, t_mate_preference, t_mate_expectation, t_sex, frame_count):
    alive_idx = np.where(taro_alive)[0]
    if len(alive_idx) == 0: return

    sex = t_sex[alive_idx]
    is_female = sex < 0.5
    plt.figure(figsize=(8, 6))
    plt.scatter(t_mate_preference[alive_idx][is_female], t_mate_expectation[alive_idx][is_female],
                c='tab:blue', s=15, alpha=0.6, label='Female')
    plt.scatter(t_mate_preference[alive_idx][~is_female], t_mate_expectation[alive_idx][~is_female],
                c='tab:orange', s=15, alpha=0.6, label='Male')
    plt.title(f"Mate Selection: Preference vs Expectation (Frame: {frame_count})")
    plt.xlabel("Mate Preference (0.0: Body Size <---> 1.0: Ornament/Keratin)")
    plt.ylabel("Mate Expectation (learned attractiveness baseline)")
    plt.xlim(-0.1, 1.1)
    plt.ylim(-0.1, 1.1)
    plt.legend(fontsize=8)
    plt.grid(True, linestyle='--', alpha=0.6)
    os.makedirs("graphs", exist_ok=True)
    plt.savefig("graphs/mate_selection_latest.png")
    plt.close()

# 🕰️ NEW: 繁殖位相（アロクロニック隔離、#006対策）の分布。位相は0〜1の円環なので、線形ヒスト
# グラムだと0/1境界をまたぐクラスタが分断されて見える。極座標のバー（風配図と同じ手法）で
# 表現することで、系統が分岐して複数の山ができているか（＝時間的隔離が発生しているか）を
# そのまま視認できるようにする。
def save_breeding_phase_graph(taro_alive, t_breeding_phase, frame_count):
    alive_idx = np.where(taro_alive)[0]
    if len(alive_idx) == 0: return

    phases = t_breeding_phase[alive_idx]
    n_bins = 24
    counts, bin_edges = np.histogram(phases, bins=n_bins, range=(0.0, 1.0))
    theta = (bin_edges[:-1] + bin_edges[1:]) / 2.0 * 2 * np.pi
    width = (2 * np.pi) / n_bins

    fig = plt.figure(figsize=(6, 6))
    ax = fig.add_subplot(projection='polar')
    ax.bar(theta, counts, width=width, color='mediumpurple', edgecolor='black', alpha=0.7)
    ax.set_theta_zero_location('N')
    ax.set_theta_direction(-1)
    ax.set_title(f"Breeding Phase Distribution (Frame: {frame_count} / Pop: {len(alive_idx)})", pad=20)
    os.makedirs("graphs", exist_ok=True)
    plt.savefig("graphs/breeding_phase_latest.png")
    plt.close()

# 🧬 NEW: ケラチン系統（α哺乳類ルート／β爬虫鳥類ルート）の可視化。type/complexityの組み合わせ
# から系統制約が自然発生する設計（CLAUDE.md参照）だが、これまで可視化するグラフがなかった。
def save_keratin_graph(taro_alive, t_keratin_types, t_keratin_complexities, t_keratins, frame_count):
    alive_idx = np.where(taro_alive)[0]
    if len(alive_idx) == 0: return

    plt.figure(figsize=(8, 6))
    sc = plt.scatter(t_keratin_types[alive_idx], t_keratin_complexities[alive_idx],
                      c=t_keratins[alive_idx], cmap='viridis', s=15, alpha=0.7)
    plt.colorbar(sc, label="Keratin Thickness")
    plt.title(f"Keratin Lineage: Type vs Complexity (Frame: {frame_count})")
    plt.xlabel("Keratin Type (0.0: alpha/mammal-like <---> 1.0: beta/reptile-bird-like)")
    plt.ylabel("Keratin Complexity (0.0: tube/plate <---> 1.0: branched)")
    plt.xlim(-0.1, 1.1)
    plt.ylim(-0.1, 1.1)
    plt.grid(True, linestyle='--', alpha=0.6)
    os.makedirs("graphs", exist_ok=True)
    plt.savefig("graphs/keratin_latest.png")
    plt.close()

# 🧠 NEW: 性格系形質（攻撃性・知能・臆病さ）の分布。save_diet_histogramと同じ3パネル構成。
def save_personality_histogram(taro_alive, t_aggros, t_intels, t_fears, frame_count):
    alive_idx = np.where(taro_alive)[0]
    if len(alive_idx) == 0: return

    fig, axes = plt.subplots(1, 3, figsize=(15, 5))
    fig.suptitle(f"Personality Distribution (Frame: {frame_count} / Pop: {len(alive_idx)})", fontsize=12)

    axes[0].hist(t_aggros[alive_idx], bins=20, range=(0, 1), color='indianred', edgecolor='black', alpha=0.7)
    axes[0].set_title("Aggression")
    axes[0].set_xlabel("Aggro")
    axes[0].set_ylabel("Number of individuals")
    axes[0].grid(True, alpha=0.4)

    axes[1].hist(t_intels[alive_idx], bins=20, range=(0, 1), color='steelblue', edgecolor='black', alpha=0.7)
    axes[1].set_title("Intelligence")
    axes[1].set_xlabel("Intel")
    axes[1].grid(True, alpha=0.4)

    axes[2].hist(t_fears[alive_idx], bins=20, range=(0, 1), color='darkorange', edgecolor='black', alpha=0.7)
    axes[2].set_title("Fear")
    axes[2].set_xlabel("Fear")
    axes[2].grid(True, alpha=0.4)

    plt.tight_layout()
    os.makedirs("graphs", exist_ok=True)
    plt.savefig("graphs/personality_latest.png")
    plt.close()

# 🫀 NEW: digestion_latest.pngがforestomach/cecumのみだったため漏れていた消化器系形質
# （真胃酸度・感覚毛の神経密集度）の分布。
def save_organ_extra_graph(taro_alive, t_true_stomach_acidities, t_nerve_densities, frame_count):
    alive_idx = np.where(taro_alive)[0]
    if len(alive_idx) == 0: return

    fig, axes = plt.subplots(1, 2, figsize=(11, 5))
    fig.suptitle(f"Organ Traits (Frame: {frame_count} / Pop: {len(alive_idx)})", fontsize=12)

    axes[0].hist(t_true_stomach_acidities[alive_idx], bins=20, range=(0, 1), color='goldenrod', edgecolor='black', alpha=0.7)
    axes[0].set_title("True Stomach Acidity")
    axes[0].set_xlabel("Acidity")
    axes[0].set_ylabel("Number of individuals")
    axes[0].grid(True, alpha=0.4)

    axes[1].hist(t_nerve_densities[alive_idx], bins=20, range=(0, 1), color='teal', edgecolor='black', alpha=0.7)
    axes[1].set_title("Nerve Density (Sensory Hair)")
    axes[1].set_xlabel("Nerve Density")
    axes[1].grid(True, alpha=0.4)

    plt.tight_layout()
    os.makedirs("graphs", exist_ok=True)
    plt.savefig("graphs/organ_extra_latest.png")
    plt.close()

# ------------------------------------------
# 🚀 #007対策: グラフ保存の非同期化
# ------------------------------------------
# 7枚のmatplotlib画像保存が同期的にメインループをブロックしていた問題（合成データでの実測で
# 約1.6秒/100フレーム、高個体数時は100フレーム分のシム計算時間そのものより長かった）への対応。
# 専用のバックグラウンドスレッドを1本だけ立て、そこで直列に（＝matplotlibのグローバル状態を
# 複数スレッドから同時に触らない）保存処理を行う。メインループは配列のコピーをキューに積むだけ。
# キューサイズ1固定＋put_nowaitで、前回の保存がまだ終わっていなければ今回分は静かに間引く
# （監視用のスナップショットなので取りこぼしは許容する）。
_graph_save_queue = queue.Queue(maxsize=1)

def _graph_save_worker():
    while True:
        job = _graph_save_queue.get()
        if job is None:
            break
        try:
            (taro_alive_c, t_fangs_c, t_intestine_lens_c, t_diet_pref_grass_c, t_diet_pref_bug_c, t_diet_pref_meat_c,
             t_muscle_ratio_c, t_lung_capas_c, t_forestomach_capas_c, t_cecum_sizes_c, t_microbiome_c,
             t_sizes_c, t_speeds_c, t_mate_preference_c, t_mate_expectation_c, t_sex_c, t_breeding_phase_c,
             t_keratin_types_c, t_keratin_complexities_c, t_keratins_c, t_aggros_c, t_intels_c, t_fears_c,
             t_true_stomach_acidities_c, t_nerve_densities_c, frame_count_c) = job
            save_evolution_graph(taro_alive_c, t_fangs_c, t_intestine_lens_c, t_diet_pref_grass_c, t_diet_pref_bug_c, t_diet_pref_meat_c, frame_count_c)
            save_stamina_graph(taro_alive_c, t_muscle_ratio_c, t_lung_capas_c, t_diet_pref_grass_c, t_diet_pref_bug_c, t_diet_pref_meat_c, frame_count_c)
            save_digestion_graph(taro_alive_c, t_forestomach_capas_c, t_cecum_sizes_c, t_diet_pref_grass_c, t_diet_pref_bug_c, t_diet_pref_meat_c, frame_count_c)
            save_microbiome_graph(taro_alive_c, t_microbiome_c, t_fangs_c, t_intestine_lens_c, frame_count_c)
            save_size_graph(taro_alive_c, t_sizes_c, t_speeds_c, t_diet_pref_grass_c, t_diet_pref_bug_c, t_diet_pref_meat_c, frame_count_c)
            save_diet_histogram(taro_alive_c, t_fangs_c, t_intestine_lens_c, t_microbiome_c, t_diet_pref_grass_c, t_diet_pref_bug_c, t_diet_pref_meat_c, frame_count_c)
            save_diet_pref_graph(taro_alive_c, t_diet_pref_grass_c, t_diet_pref_bug_c, t_diet_pref_meat_c, t_fangs_c, frame_count_c)
            save_mate_selection_graph(taro_alive_c, t_mate_preference_c, t_mate_expectation_c, t_sex_c, frame_count_c)
            save_breeding_phase_graph(taro_alive_c, t_breeding_phase_c, frame_count_c)
            save_keratin_graph(taro_alive_c, t_keratin_types_c, t_keratin_complexities_c, t_keratins_c, frame_count_c)
            save_personality_histogram(taro_alive_c, t_aggros_c, t_intels_c, t_fears_c, frame_count_c)
            save_organ_extra_graph(taro_alive_c, t_true_stomach_acidities_c, t_nerve_densities_c, frame_count_c)
        except Exception as e:
            print(f"⚠️ グラフ保存中にエラー: {e}")
        finally:
            _graph_save_queue.task_done()

_graph_save_thread = threading.Thread(target=_graph_save_worker, daemon=True)
_graph_save_thread.start()

def schedule_graph_save(frame_count):
    """メインループから呼ぶ。配列はコピーしてキューに積むだけで即座に戻る（保存自体は別スレッド）"""
    try:
        _graph_save_queue.put_nowait((
            taro_alive.copy(), t_fangs.copy(), t_intestine_lens.copy(), t_diet_pref_grass.copy(), t_diet_pref_bug.copy(), t_diet_pref_meat.copy(),
            t_muscle_ratio.copy(), t_lung_capas.copy(), t_forestomach_capas.copy(), t_cecum_sizes.copy(), t_microbiome.copy(),
            t_sizes.copy(), t_speeds.copy(), t_mate_preference.copy(), t_mate_expectation.copy(), t_sex.copy(), t_breeding_phase.copy(),
            t_keratin_types.copy(), t_keratin_complexities.copy(), t_keratins.copy(), t_aggros.copy(), t_intels.copy(), t_fears.copy(),
            t_true_stomach_acidities.copy(), t_nerve_densities.copy(), frame_count
        ))
    except queue.Full:
        pass  # 前回の保存がまだ進行中なら今回分はスキップ

if __name__ == '__main__':
    socketio.start_background_task(run_simulation)
    socketio.run(app, debug=True, use_reloader=False, port=5000, allow_unsafe_werkzeug=True)