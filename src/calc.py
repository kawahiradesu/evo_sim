# ==========================================
# 📐 calc.py：数値計算層（純粋関数）
# ==========================================
# 設計原則：
#   - 全関数が @njit（Numba JIT対象）
#   - 引数だけを受け取り、数値を返す
#   - 配列への書き込みなし（副作用なし）
#   - engine.py のロジック層から呼び出される
#
# 単位系：
#   - t_sizes : m（1.0 = イクチオステガ基準、体長1m）
#   - energy  : 任意単位（相対値）
#   - 0.0〜1.0 の形質はすべて正規化済み比率値
# ==========================================

import numpy as np
from numba import njit
try:
    from config import *
except ModuleNotFoundError:
    from src.config import *


# ------------------------------------------
# 🍽️ 摂食判定系
# ------------------------------------------

@njit
def calc_eat_bias(diet_pref, nurture):
    """先天的な食性重み(diet_pref、3軸シンプレックスなので平均1/3)を3倍・上限1.0で
    キャップし、後天的な適応(nurture、例: 腸内細菌構成)と0.5:0.5でブレンドして
    摂食バイアスを算出する。process_interactions内のherb_bias/meat_biasの重複を統一。
    乱数は一切使わない純粋な計算式のみを切り出しており（判定用のnp.random.random()
    自体は呼び出し側に残す）、inherit_trait（乱数を含むためNumbaのJITコンパイル
    構造によって数値が変わりうると判明、2026-08-24）とは異なりこの切り出しに
    数値的なリスクはない"""
    return 0.5 * min(1.0, diet_pref * 3.0) + 0.5 * nurture


# ------------------------------------------
# 🐣 成長系
# ------------------------------------------

@njit
def calc_effective_size(size, age, juvenile_ratio, maturation_age):
    """
    年齢に応じた実効サイズ（戦闘の的選び・ダメージ計算専用）。
    遺伝的なt_sizes（成体上限）に対し、出生時はjuvenile_ratio倍から始まり、
    maturation_ageに達するまで線形に成体サイズへ近づく。t_sizes自体は変更しない
    （質量・速度・スタミナ等の他の計算は引き続き成体サイズ基準のまま）。
    """
    growth = min(1.0, age / maturation_age)
    scale = juvenile_ratio + (1.0 - juvenile_ratio) * growth
    return size * scale


# ------------------------------------------
# ⚖️ 質量・体重系
# ------------------------------------------

@njit
def calc_mass(size, fat_ratio, keratin, keratin_type, keratin_complexity, intestine_len):
    """
    個体の総質量を返す（size=1.0 = イクチオステガ基準）

    設計メモ：
      - base_mass = size^3（体積は辺長の3乗に比例）
      - scale_density：βケラチン × 単純構造 → 鱗（重い）
      - fur_density  ：αケラチン → 毛（軽い）
      - 将来拡張：osteoderms（骨皮）, feather_density（羽毛）を引数追加で対応予定
    """
    base_mass = size ** 3

    # ケラチン形質から表皮タイプを導出
    scale_density = keratin * keratin_type * (1.0 - keratin_complexity)   # 鱗成分
    fur_density   = keratin * (1.0 - keratin_type)                        # 毛成分

    scale_weight    = scale_density * (keratin_type * (1.0 - keratin_complexity)) * 0.6
    fat_weight      = fat_ratio * 0.3
    intestine_weight = intestine_len * 0.2
    filament_weight = fur_density * 0.05

    mass = base_mass * (1.0 + scale_weight + fat_weight + intestine_weight + filament_weight)
    return mass


@njit
def calc_weight_penalty(mass, base_mass):
    """
    速度補正用の重さペナルティ（0.0〜1.0）
    mass / (mass + base_mass) で正規化
    デフォルト個体（イクチオステガ）で約0.50
    """
    return mass / (mass + base_mass)


# ------------------------------------------
# 🌿 消化・栄養吸収系
# ------------------------------------------

@njit
def calc_actual_organ_size(organ_capa, size):
    """
    物理制約：臓器は体の半分までしか入らない
    engine.py 全体で繰り返し使われる計算を統一
    """
    return min(organ_capa, size * 0.5)


@njit
def calc_grass_efficiency(actual_forestomach, actual_cecum, intestine_len, fangs):
    """
    草の消化効率（0.0〜1.0）
    臓器スコア × 牙ペナルティ（牙が鋭いほど草を食べにくい）
    """
    grass_organ_score = (actual_forestomach + actual_cecum + intestine_len) / 3.0
    grass_penalty     = max(0.01, 1.0 - fangs)
    return grass_organ_score * grass_penalty


@njit
def calc_fermentation_bonus(eat_amount, microbiome, actual_forestomach, actual_cecum, intestine_len):
    """
    発酵ボーナス（腸内細菌による草からの追加エネルギー）

    設計メモ：
      - microbiome は「菌の傾き（比率）」であり絶対量ではない
      - actual_forestomach + actual_cecum が「菌の住める家の広さ」
      - 臓器なしでは菌が定着できないため発酵は起きない
      - 臓器を獲得してから菌が定着するまでタイムラグが生まれる（生物学的に正しい）
    """
    housing_capacity = (intestine_len * 0.2) + actual_forestomach + actual_cecum
    effective_microbiome = microbiome * housing_capacity
    return eat_amount * effective_microbiome * 3.0


@njit
def calc_meat_efficiency(true_stomach_acidity, intestine_len, actual_forestomach, fangs):
    """
    肉の消化効率
    胃酸 × 短腸ボーナス × 牙の鋭さ（二次曲線）
    """
    meat_organ_score = true_stomach_acidity * (1.1 - intestine_len) * (1.1 - actual_forestomach)
    return meat_organ_score * max(0.01, fangs ** 2) * (3.0 + (fangs * 3.0)) * MEAT_TROPHIC_EFFICIENCY


@njit
def calc_acid_penalty(true_stomach_acidity):
    """
    草食時の胃酸ペナルティ（胃酸が強いほど植物由来の栄養が破壊される）
    """
    return (1.0 - true_stomach_acidity) ** 3


@njit
def calc_bug_tooth_score(fangs):
    """
    虫の殻を砕く歯のスコア
    fangs=0.5（頑丈な円錐）が最強。0.0（平ら）や1.0（ナイフ）では効果半減。
    山なり曲線で表現。
    """
    return max(0.1, 1.0 - abs(fangs - 0.5) * 1.5)


# ------------------------------------------
# 🪵 腐朽木ゾーン系
# ------------------------------------------

@njit
def calc_rotten_wood_decay_rate(moisture, local_temp):
    """
    腐朽木（倒木）の分解速度（0.0〜1.0、1フレームあたりの減衰割合）
    湿潤・高温なほど菌類・シロアリの活動が活発になり分解が速い。
    乾燥・寒冷でもBASE_DECAY分だけは常に分解が進む（完全に朽ちない場所は作らない）。
    """
    decay = ROTTEN_WOOD_BASE_DECAY + moisture * ROTTEN_WOOD_MOISTURE_DECAY_COEF + max(0.0, local_temp) * ROTTEN_WOOD_TEMP_DECAY_COEF
    return max(0.0, min(1.0, decay))


# ------------------------------------------
# ❄️ 寒冷耐性系
# ------------------------------------------

@njit
def calc_insulation(keratin, keratin_type, keratin_complexity):
    """
    断熱性（寒冷耐性の素材部分）
    αケラチン × 単純構造 → 獣毛（高断熱）
    βケラチン × 複雑構造 → ダウン（高断熱）
    """
    alpha_fur_factor  = (1.0 - keratin_type) * (1.0 - keratin_complexity)
    beta_down_factor  = keratin_type * keratin_complexity
    return keratin * max(alpha_fur_factor, beta_down_factor)


@njit
def calc_cold_resistance(fat_ratio, keratin, keratin_type, keratin_complexity):
    """
    総合的な寒冷耐性（0.0〜1.0）
    脂肪による断熱 + ケラチン（毛・ダウン）による断熱
    """
    insulation = calc_insulation(keratin, keratin_type, keratin_complexity)
    return (fat_ratio * 0.5) + (insulation * 0.5)


@njit
def calc_desiccation_damage(moisture, keratin, dry_threshold):
    """
    乾燥ダメージ（0.0〜dry_threshold相当）
    初期の太郎は無羊膜類（イクチオステガ基準）で皮膚呼吸に依存しており乾燥に弱い。
    ケラチン（鱗・羽毛）が厚いほど水分保持力が高く耐性を持つ
    （calc_habitat_discomfortの水分軸と同じ生物学的根拠だが、
    こちらは実際の生存コストとして機能する）。
    """
    dryness = max(0.0, dry_threshold - moisture)
    return dryness * (1.0 - keratin)


# ------------------------------------------
# 🏕️ 生息地選好系（デモ実装。詳細は後で再検討）
# ------------------------------------------

@njit
def calc_normalized_tree_density(tree_amount):
    """
    tree_gridsの密度（上限なし）を0.0〜1.0に正規化する飽和カーブ
    K=300は初期分布（app.py: 80〜300 * moisture）の中央値付近を
    「不快指数0.5」にする経験的な定数
    """
    return tree_amount / (tree_amount + 300.0)


@njit
def calc_habitat_discomfort(normalized_speed, intels, keratins, tree_density, moisture, local_density=0.0):
    """
    現在地の環境に対する個体の不快度（0.0快適 〜 1.0不快）
    互いに独立な3つの環境軸に対するミスマッチ（密度軸のみ）／不一致（樹木・水分軸）の平均

    設計メモ：
      - 樹木密度軸：俊足な個体（speed高）は木が移動の邪魔になり開けた場所を好み、
        知的な個体（intels高。接近行動の stealth_factor = 1.0 - intels と同じ発想）は
        隠れられる森（tree_density高）を好む
      - 水分軸：ケラチンが薄い個体（keratins低。皮膚呼吸に近いイクチオステガ基準）は
        乾燥に弱く湿地（moisture高）を好み、ケラチンが厚い個体（keratins高。鱗）は
        乾燥に強く乾いた場所を好む
      - 密度軸（分散、Calhoun批判を踏まえた対応）：個体の好みに関わらず、混雑した
        マスほど単調に不快（「最適な混雑度」という概念は置かず、少ないほど快適）。
        密度耐性の個体差は別途ストレス系（t_stress_tolerance）で扱う想定なので、
        ここでは新しい遺伝子を追加しない
      - 新しい遺伝子を追加せず既存の t_speeds / t_intels / t_keratins だけで表現する
    """
    preferred_tree = max(0.0, min(1.0, 0.5 + (intels - normalized_speed) * 0.5))
    tree_discomfort = abs(tree_density - preferred_tree)

    preferred_moisture = 1.0 - keratins
    moisture_discomfort = abs(moisture - preferred_moisture)

    density_discomfort = max(0.0, min(1.0, local_density))

    return (tree_discomfort + moisture_discomfort + density_discomfort) / 3.0


# ------------------------------------------
# 🛡️ 戦闘・防御系
# ------------------------------------------

@njit
def calc_armor_value(keratin, keratin_type, keratin_complexity, size):
    """
    物理防御力（鱗の硬さ × 体サイズ補正）
    βケラチン × 単純構造（鱗）が最も防御力が高い
    """
    scale_factor = keratin_type * (1.0 - keratin_complexity)
    return (keratin * scale_factor) * (size / 3.0)


@njit
def calc_damage_multiplier(armor_value):
    """
    被ダメージ倍率（防御力から計算）
    armor=0で等倍ダメージ、armor高いほど軽減
    """
    return max(0.1, 1.0 - armor_value * 0.5)


# ------------------------------------------
# 🧬 遺伝的距離系
# ------------------------------------------
@njit
def calc_morpho_distance(
    fangs_i, fangs_j,
    sizes_i, sizes_j,
    intestine_i, intestine_j,
    acidities_i, acidities_j
):
    """
    形態的距離（同種判定に使用）
    行動形質（aggros/intels/fears）は無視し、体の構造で種を判定する。
    生物学的根拠：種の同一性は形態で決まる。
    M < 0.4 で同種
    """
    D_sq = (
        (fangs_i     - fangs_j)     ** 2 +
        (sizes_i     - sizes_j)     ** 2 +
        (intestine_i - intestine_j) ** 2 +
        (acidities_i - acidities_j) ** 2
    )
    return D_sq ** 0.5
# ------------------------------------------
# 🧬 生殖互換性判定（新設計）
# ------------------------------------------

@njit
def calc_reproductive_compatibility(
    # 物理的制約（体重比）
    sizes_i, sizes_j,
    # 消化系（中程度）
    acidities_i, acidities_j,
    intestine_i, intestine_j,
    forestomach_i, forestomach_j,
    # その他形質（緩い）
    fangs_i, fangs_j,
    speeds_i, speeds_j,
    aggros_i, aggros_j,
    intels_i, intels_j,
):
    """
    形質別閾値による生殖互換性判定。
    incompatibleな形質が3個以上で交配不可。

    設計メモ：
      - sizeは遺伝的距離ではなく物理的制約として扱う
      - 体重比4倍以上（size比1.587倍以上）で物理的に困難
      - 消化系は子が育つかどうかに影響するので中程度の閾値
      - 行動形質は緩い（文化的差異は生殖隔離にならない）
    """
    incompatible = 0

    # 物理的制約：体重比で判定（size^3が体重に比例）
    mass_i = sizes_i ** 3
    mass_j = sizes_j ** 3
    mass_ratio = max(mass_i, mass_j) / max(min(mass_i, mass_j), 0.001)
    if mass_ratio > 4.0:
        incompatible += 1

    # 消化系互換性（中程度：閾値0.6）
    if abs(acidities_i   - acidities_j)   > 0.6: incompatible += 1
    if abs(intestine_i   - intestine_j)   > 0.6: incompatible += 1
    if abs(forestomach_i - forestomach_j) > 0.6: incompatible += 1

    # その他形質（緩い：閾値0.8）
    if abs(fangs_i  - fangs_j)  > 0.8: incompatible += 1
    if abs(speeds_i - speeds_j) > 0.8: incompatible += 1
    if abs(aggros_i - aggros_j) > 0.8: incompatible += 1
    if abs(intels_i - intels_j) > 0.8: incompatible += 1

    # 3個以上incompatibleで交配不可
    return incompatible < 3


@njit
def calc_mating_eligible(age_i, size_i, cooldown_i, energy_i, age_j, size_j, cooldown_j, energy_j):
    """
    交配可能な「状態」かどうかの安価な事前判定（成熟・クールダウン・エネルギー）
    calc_reproductive_compatibility呼び出し前の足切りに使う。
    attempt_mating()の交配実行条件と同じ式を共有し、二重定義を避ける。
    """
    maturity_i = 200.0 * size_i
    maturity_j = 200.0 * size_j
    if age_i < maturity_i or cooldown_i > 0:
        return False
    if age_j < maturity_j or cooldown_j > 0:
        return False

    birth_threshold_i = 200.0 + (size_i * 100.0)
    birth_threshold_j = 200.0 + (size_j * 100.0)
    return energy_i > birth_threshold_i and energy_j > birth_threshold_j


# ------------------------------------------
# 🐣 繁殖期（デモ実装）
# ------------------------------------------

@njit
def calc_condition_fill(fat_reserve, fat_ratio, size):
    """
    体調（体の状態）を「脂肪蓄積の充足率」として0〜1で表す。
    脂肪バッファ（t_fat_reserves、飢餓保険）をそのまま繁殖期の「体調」シグナルとして再利用する。
    max_fat_reserveの式はprocess_life_cycle()の脂肪備蓄上限と同じもの。
    """
    max_fat_reserve = fat_ratio * size * 300.0
    if max_fat_reserve < 0.01:
        return 0.0
    return max(0.0, min(1.0, fat_reserve / max_fat_reserve))


@njit
def calc_mate_attractiveness(size, keratin_complexity, preference):
    """
    性選択（デモ実装）: 身体的・感覚的特徴のみを対象にした魅力度の「生スコア」（0〜1、絶対値）。
    aggros等の行動形質は使わない（既に戦闘で有利という役割があり、二重取りになるため）。
    preference=0.0で体格重視、1.0でケラチン構造の複雑さ（装飾）重視の連続的な好み。
    好みの重み自体は個体（系統）ごとに遺伝するため、系統ごとに基準が分岐しうる。
    この生スコアをそのまま受容確率として使うと、好みがドリフトして集団の実際の形質分布と
    乖離した瞬間に生殖不能になりうるため、実際の受容判定はcalc_mate_acceptance_probability()
    でこのスコアを個体ごとの相場観と相対比較してから行う。
    """
    normalized_size = max(0.0, min(1.0, size / 3.0))
    return preference * keratin_complexity + (1.0 - preference) * normalized_size


@njit
def calc_mate_acceptance_probability(raw_score, expectation, spread, floor):
    """
    性選択の相場観キャリブレーション（デモ実装）: calc_mate_attractivenessの絶対スコアを
    そのまま確率に使わず、個体が実際に出会ってきた相手の相場観(expectation)との相対的な
    上振れ/下振れをシグモイドで確率に変換する。

    生物学的根拠は性的刷り込み（sexual imprinting）——動物の配偶者選好は生得的な絶対基準
    だけでなく、育った環境で実際に触れた個体の特徴によって後天的に較正される。これにより、
    「装飾に乏しい集団に投入された個体」でも、その集団内での相対的な優劣で交配相手を
    見つけられるようになり、絶対評価の暴走（好みが実在しない特徴を要求し続けて集団全体が
    生殖不能になる）を防ぐ。

    floorは相場観の初期ミスマッチ（母から極端な相場観を継承した直後、まだ実際の出会いで
    較正しきれていない個体）による絶滅を防ぐための保険の下限。ここで「方向性選択」の力は
    弱まる（相場観自体が実際の分布を追いかけるため、形質を一方向に押し上げ続ける力はない）が、
    同一世代内での相対的な選別（相場観より上振れした個体が選ばれやすい）は残る。
    """
    relative = raw_score - expectation
    sigmoid = 1.0 / (1.0 + np.exp(-relative / spread))
    return floor + (1.0 - floor) * sigmoid


@njit
def calc_seasonal_favorability(climate_phase, breeding_phase):
    """
    アロクロニック隔離（デモ実装）: climate_phase（0〜1、現在の季節位置）と
    個体の遺伝的な繁殖位相breeding_phase（0〜1、系統ごとに好む季節位置）との
    円環距離から、今の季節がその個体にとってどれだけ好季節かを返す。
    円環距離を使うのは季節が周期的なため（例: 0.95と0.05は0.1しか離れていない）。
    位相が正反対（半年ずれ）の系統同士は互いのreadyタイミングが噛み合わなくなり、
    出会っても交配が成立しにくくなる——結果としての種分化を直接デザインせず、
    「季節位置への好みが遺伝する」という環境圧だけを追加する。
    """
    diff = abs(climate_phase - breeding_phase)
    circular_dist = min(diff, 1.0 - diff)
    return max(0.0, 1.0 - circular_dist * 2.0)


@njit
def calc_breeding_readiness(photo_sensitivity, temp_sensitivity, condition_sensitivity,
                             seasonal_favorability, temp_favorability, condition_fill):
    """
    3つの環境キュー（季節位置・気温・体調）への依存度遺伝子から、
    今このタイミングで繁殖を試みる「準備ができているか」を0〜1の確率で返す。
    依存度が全てゼロに近い個体は環境キューを一切見ない日和見繁殖戦略となり、
    常に準備完了（1.0）を返す——ただしその戦略が有利かどうかは、既存の季節性
    資源枯渇（process_plants）や新生児の空の脂肪バッファが淘汰圧として決める。
    ここでは「有利/不利」を作り込まない。
    """
    weight_sum = photo_sensitivity + temp_sensitivity + condition_sensitivity
    if weight_sum < 0.01:
        return 1.0
    readiness = (photo_sensitivity * seasonal_favorability +
                 temp_sensitivity * temp_favorability +
                 condition_sensitivity * condition_fill) / weight_sum
    return max(0.0, min(1.0, readiness))


# ------------------------------------------
# 🧬 連鎖（スーパージーン）系
# ------------------------------------------

@njit
def calc_crossover_probability(distance, linkage_sigma):
    """
    連鎖地図上の距離から組換え確率を計算する（要因E対策：良い形質の組み合わせが
    毎世代バラバラに継承されてしまう問題への対応）

    設計メモ：
      - 現実の遺伝学と同じ発想：遺伝子座が近いほど組換えが起きにくく(連鎖)、
        遠いほど独立assortment(確率0.5)に漸近する
      - linkage_strength をガウス関数で距離減衰させ、
        crossover_prob = 0.5 * (1 - linkage_strength) とすることで
        distance=0 → 0（常に同じ親から継承）、distance→∞ → 0.5（独立）を両端に持つ
    """
    linkage_strength = np.exp(-(distance ** 2) / (2.0 * linkage_sigma ** 2))
    return 0.5 * (1.0 - linkage_strength)


# ------------------------------------------
# 🥩 肉の量
# ------------------------------------------

@njit
def calc_meat_yield(size, fat_ratio, keratin, keratin_type, keratin_complexity, intestine_len):
    """
    個体を倒したときに得られる肉の量
    質量に比例（大きく重い個体ほど肉が多い）
    """
    mass = calc_mass(size, fat_ratio, keratin, keratin_type, keratin_complexity, intestine_len)
    return mass * 15.0
