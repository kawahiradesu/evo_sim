# ==========================================
# ⚙️ engine.py：Numba爆速物理・AIエンジン（完全スペクトラム＆物理制約版）
# ==========================================
import numpy as np
# random モジュールは np.random に統一（Numba最適化のため）
from numba import njit, prange
try:
    from config import *
except ModuleNotFoundError:
    from src.config import *
from calc import *
# ------------------------------------------
# 🌿 1. 環境システム（植物とグリッド）
# ------------------------------------------
@njit
def process_plants(plant_slot_types, plant_slot_amounts, tree_grids, grass_grids, moisture_grids, temperature_grids, global_sunlight, rotten_wood_grids):
    """植物の成長（スロット制）"""

    # 植物種の定義（PLANT_*）は config.py が単一の情報源。ID: 0=石松類, 1=シダ類, 2=鱗木, 3=封印木
    # 🌾 NEW(要因F対策): 草の成長率を抑え、低い個体数からでも緩やかな資源競争が働くように調整
    # 🚨 2026-07-28緊急調整: 植物種ワイヤリングでplant_slot_amountsへの捕食の実害が初めて
    # 反映されるようになった結果、旧成長率（消費が実質効かない前提でチューニングされていた値）
    # では需要が供給を大きく上回り、pop~1000程度で数百フレーム以内にマップ全体の草が
    # 枯渇→個体数がほぼ全滅するまで回復しないという致命的な崩壊を確認。
    # 3倍(1.8,1.35,0.6,0.9)まで引き上げてもトラフは緩和(6〜9→27〜36)しただけで、
    # pop50〜60という元の規模とかけ離れた新しい低位均衡に落ち着いてしまった。初期個体数
    # (~900〜1000)自体は今の消費モデルに対して過大なのは間違いないが、いずれ消費モデルの
    # 方に世界を合わせる必要があるため、初期個体数はそのままに成長率を基準値の8倍・
    # 拡散率を3倍まで踏み込んで引き上げる
    # 🚨 2026-07-30追加調整: 湿地帯クレイドル集中スポーン導入後、草食個体(diet_pref_grass
    # 優勢)だけがFrame3700前後で集団から完全に消滅し、以降二度と復活しないことを確認
    # （虫食い・肉食は生存継続、docs/issues.md参照）。局所的に密集した捕食圧に草の
    # 再生産が追いつかず、草というニッチそのものが失われた可能性が高いため、
    # 草系(石松類・シダ類)の成長率をさらに2倍に引き上げて検証する（木は据え置き）
    # 🔥 NEW(要因I対策・デモ実装): サバンナ/森林の双安定境界（Staverらの火災フィードバック仮説）
    # を模倣する幼木の被焼リスク。grass_resistance（侵入時の一回限りの確率ゲート）だけでは
    # 突破後の苗木が無条件に安全に育ってしまい、双安定に必要な「幼木は樹皮が厚くなるまで
    # 繰り返し焼き戻される」非対称性が欠けていたための追加。木のみに適用（草には無関係）
    SAPLING_FRACTION = 0.15   # この割合(max_amountに対する比)を超えたら被焼リスクなし

    rows = plant_slot_types.shape[0]
    cols = plant_slot_types.shape[1]
    slots = plant_slot_types.shape[2]

    for r in range(rows):
        for c in range(cols):
            m = moisture_grids[r, c]
            local_temp = temperature_grids[r, c]
            temp_factor = max(0.0, min(1.0, local_temp / 15.0))
            growth_power = m * temp_factor * global_sunlight

            # 樹冠ペナルティの計算（木系スロットの合計量から）
            # 🔥 被焼リスク計算用に草系スロットの合計量も同時に集計する
            tree_total = 0.0
            grass_total = 0.0
            for s in range(slots):
                pid = plant_slot_types[r, c, s]
                if pid == 2 or pid == 3:
                    tree_total += plant_slot_amounts[r, c, s]
                elif pid == 0 or pid == 1:
                    grass_total += plant_slot_amounts[r, c, s]
            shade_penalty = max(0.0, min(1.0, (tree_total - 300.0) / 300.0))

            # 各スロットの成長・枯死
            for s in range(slots):
                pid = plant_slot_types[r, c, s]
                if pid < 0:
                    continue

                amount = plant_slot_amounts[r, c, s]
                max_amount = PLANT_MAX_AMOUNTS[pid]
                growth_rate = PLANT_GROWTH_RATES[pid]
                wilt_temp = PLANT_WILT_TEMP[pid]
                is_tree = PLANT_IS_TREE[pid]

                effective_min_moisture = max(0.0, PLANT_MIN_MOISTURE[pid] - PLANT_ROOT_DEPTH[pid])
                if m < effective_min_moisture:
                    amount -= 1.0
                else:
                    # 草系は樹冠ペナルティを受ける
                    if not is_tree:
                        shade_effect  = max(0.0, shade_penalty - PLANT_SHADE_RESIST[pid])  # 耐性で相殺
                        effective_cap = max_amount * (1.0 - shade_effect)
                        if amount < effective_cap:
                            amount += growth_rate * growth_power * (1.0 - shade_effect)
                        else:
                            amount -= 2.0
                    else:
                        if amount < max_amount:
                            # 🔥 被焼リスク: 幼木（amountがSAPLING_FRACTION未満）ほど同セルの
                            # 草量（燃料）に応じて成長が鈍り、稀に大きく後退する。育ちきった木は
                            # vulnerability=0になり無関係（樹皮が厚くなり火に耐えるイメージ）
                            sapling_threshold = max_amount * SAPLING_FRACTION
                            vulnerability = max(0.0, 1.0 - amount / sapling_threshold)
                            fire_risk = min(1.0, grass_total / 500.0) * vulnerability
                            amount += growth_rate * growth_power * (1.0 - fire_risk)
                            if fire_risk > 0.0 and np.random.random() < fire_risk * 0.1:
                                amount *= 0.3  # 被焼：大きく後退

                # 寒さで枯れる
                if local_temp < wilt_temp:
                    amount -= (wilt_temp - local_temp) * 0.5

                amount = max(0.0, amount)
                plant_slot_amounts[r, c, s] = amount

                # 量がゼロになったらスロットを空ける
                if amount <= 0.0:
                    plant_slot_types[r, c, s] = -1

            # 各スロットの成長・枯死処理の後に追加
            # 満杯になったスロットが同グリッドの他スロットを侵食
            for s in range(slots):
                pid = plant_slot_types[r, c, s]
                if pid < 0:
                    continue
    
                # 最大量の90%以上で侵食開始
                if plant_slot_amounts[r, c, s] < PLANT_MAX_AMOUNTS[pid] * 0.9:
                    continue
    
                # ランダムに別スロットを1つ選んで侵食を試みる
                target_s = int(np.random.random() * slots)
                if target_s == s:
                    continue
    
                target_pid = plant_slot_types[r, c, target_s]
                if target_pid < 0:
                    continue  # 空きスロットは侵食不要
    
                # 木は草を侵食しやすい（日陰で駆逐）
                # 草は木を侵食しにくい
                if PLANT_IS_TREE[pid] and not PLANT_IS_TREE[target_pid]:
                    invasion_power = shade_penalty * 0.3  # 樹冠が強いほど侵食力が高い
                elif not PLANT_IS_TREE[pid] and PLANT_IS_TREE[target_pid]:
                    invasion_power = 0.02  # 草が木を駆逐するのは稀
                else:
                    invasion_power = 0.05  # 同種（草vs草、木vs木）は穏やか

                if np.random.random() < invasion_power:
                    # 侵食：対象スロットの量を削る
                    plant_slot_amounts[r, c, target_s] -= plant_slot_amounts[r, c, s] * 0.1
                    if plant_slot_amounts[r, c, target_s] <= 0.0:
                        plant_slot_types[r, c, target_s]   = -1
                        plant_slot_amounts[r, c, target_s] = 0.0
            
            
            # 侵入処理（隣接グリッドから植物が広がる）
            for s in range(slots):
                pid = plant_slot_types[r, c, s]
                if pid < 0:
                    continue
                # 🚨 2026-07-28緊急調整: 50.0のままだと、マップ全体が同時に食い尽くされた後
                # 再侵入元になれるパッチがほぼ残らず、個体数がほぼ全滅するまで回復しない
                # という行き過ぎが発生した。局所的な砂漠化・再侵入という現象自体は残しつつ、
                # 再侵入のハードルだけを下げて回復を早める
                if plant_slot_amounts[r, c, s] < 15.0:
                    continue  # 量が少ないと侵入できない
                    
                if np.random.random() < PLANT_SPREAD_RATES[pid]:
                    # 隣接4方向をランダムに選ぶ
                    dr = 0; dc = 0
                    rnd = np.random.random()
                    if   rnd < 0.25: dr = -1
                    elif rnd < 0.50: dr =  1
                    elif rnd < 0.75: dc = -1
                    else:            dc =  1
                    
                    nr = r + dr
                    nc = c + dc
                    
                    # 範囲外チェック
                    if nr < 0 or nr >= rows or nc < 0 or nc >= cols:
                        continue
                    
                    # 隣接グリッドの環境条件チェック
                    nm = moisture_grids[nr, nc]
                    nt = temperature_grids[nr, nc]
                    if nm < PLANT_MIN_MOISTURE[pid] or nt < PLANT_MIN_TEMP[pid]:
                        continue
                    if PLANT_IS_TREE[pid]:
                        grass_resistance = 0.0
                        for s2 in range(slots):
                            npid = plant_slot_types[nr, nc, s2]
                            if npid == 0 or npid == 1:
                                grass_resistance += plant_slot_amounts[nr, nc, s2] / 500.0
                        if np.random.random() < grass_resistance * 0.5:
                            continue  # 草原に阻まれて侵入失敗
                    # 同じ植物種がすでにいるか確認
                    already_exists = False
                    empty_slot = -1
                    for s2 in range(slots):
                        if plant_slot_types[nr, nc, s2] == pid:
                            already_exists = True
                            break
                        if plant_slot_types[nr, nc, s2] < 0 and empty_slot < 0:
                            empty_slot = s2
                    
                    # 同種がいなくて空きスロットがあれば侵入
                    if not already_exists and empty_slot >= 0:
                        plant_slot_types[nr, nc, empty_slot]   = pid
                        plant_slot_amounts[nr, nc, empty_slot] = 10.0

            # grass_grids と tree_grids を再計算（既存関数との並行運用）
            grass_total = 0.0
            tree_total2 = 0.0
            for s in range(slots):
                pid = plant_slot_types[r, c, s]
                if pid == 0 or pid == 1:
                    grass_total += plant_slot_amounts[r, c, s]
                elif pid == 2 or pid == 3:
                    tree_total2 += plant_slot_amounts[r, c, s]
            grass_grids[r, c] = grass_total
            tree_grids[r, c]  = tree_total2

            # 🪵 腐朽木ゾーン: 木の蓄積量から倒木が積もり(shed)、
            # 湿潤・高温なほど速く分解される(decay)。乾燥・寒冷な場所ほど長く残る
            shed = tree_total2 * ROTTEN_WOOD_SHED_RATE
            decay_rate = calc_rotten_wood_decay_rate(m, local_temp)
            new_amount = rotten_wood_grids[r, c] * (1.0 - decay_rate) + shed
            rotten_wood_grids[r, c] = max(0.0, min(ROTTEN_WOOD_MAX, new_amount))

@njit
def precompute_temperature_static(altitude_grids, base_offset_out, season_amp_out):
    """🚀 #007対策: update_temperature_gridsが毎フレーム再計算していたセルごとの
    不変値（緯度・高度に基づく基準気温オフセットと季節振幅）を、地形生成直後に
    1回だけ計算してキャッシュする。altitude_gridsはterrain.py生成後は書き換わらないため、
    この2つの配列も一度計算すればシミュレーション終了まで有効"""
    rows = base_offset_out.shape[0]
    cols = base_offset_out.shape[1]
    for r in range(rows):
        for c in range(cols):
            latitude_factor = abs(r - rows / 2.0) / (rows / 2.0)
            # 季節変動幅：赤道はほぼゼロ、極は最大TEMP_SEASON_AMP
            season_amp_out[r, c] = TEMP_SEASON_AMP * latitude_factor
            latitude_temp = latitude_factor * TEMP_LATITUDE_AMP
            altitude_temp = altitude_grids[r, c] * TEMP_ALTITUDE_FACTOR
            base_offset_out[r, c] = TEMP_BASE - latitude_temp - altitude_temp

@njit
def update_temperature_grids(temperature_grids, temp_base_offset, temp_season_amp, sun_angle):
    temperature_grids[:, :] = temp_base_offset + sun_angle * temp_season_amp

@njit
def clamp_grid_coord(v):
    """ワールド座標1軸をグリッド座標(0〜GRID_SIZE-1)へ変換する。engine.py内で
    最低7箇所に散在していた`max(0, min(int(v / GRID_SCALE), GRID_SIZE - 1))`を統一。
    RNGを使わない純粋な座標計算なので置き換えても挙動は変わらない"""
    return max(0, min(int(v / GRID_SCALE), GRID_SIZE - 1))

@njit
def world_to_grid(x, y):
    """ワールド座標(x, y)をグリッド座標(gx, gy)へ変換する"""
    return clamp_grid_coord(x), clamp_grid_coord(y)

@njit
def build_grids(meat_x, meat_y, meat_active, taro_x, taro_y, taro_alive, m_counts, m_idx, t_counts, t_idx):
    """空間分割グリッドの構築（衝突判定の高速化）"""
    m_counts[:] = 0; t_counts[:] = 0

    for i in range(MAX_MEAT):
        if meat_active[i]:
            gx, gy = world_to_grid(meat_x[i], meat_y[i])
            if m_counts[gx, gy] < 500:
                m_idx[gx, gy, m_counts[gx, gy]] = i; m_counts[gx, gy] += 1

    for i in range(MAX_TARO):
        if taro_alive[i]:
            gx, gy = world_to_grid(taro_x[i], taro_y[i])
            if t_counts[gx, gy] < 50:
                t_idx[gx, gy, t_counts[gx, gy]] = i; t_counts[gx, gy] += 1

# ------------------------------------------
# 🌊 1.5. 川の横断判定ヘルパー
# ------------------------------------------
@njit
def has_river_crossing(src_x, src_y, target_x, river_grids):
    """src位置からtarget_xへの移動で川を横断するかチェック"""
    gx1 = clamp_grid_coord(src_x)
    gx2 = clamp_grid_coord(target_x)
    gy = clamp_grid_coord(src_y)
    # 自分が既に川にいる場合はペナルティなし
    if river_grids[gy, gx1] > 0.0:
        return False
    # 経路上に川があるかチェック
    start_gx = min(gx1, gx2)
    end_gx = max(gx1, gx2)
    for gx in range(start_gx, end_gx + 1):
        if river_grids[gy, gx] > 0.0:
            return True
    return False

# ------------------------------------------
# 🏃‍♂️ 2. 運動・スタミナ・物理システム
# ------------------------------------------
@njit(parallel=True)
def update_movement_and_stamina(taro_x, taro_y, taro_alive, t_angles, t_speeds, t_current_speeds, t_sizes, t_staminas, t_max_staminas, t_lung_capas, t_muscle_ratio, t_energies, river_grids, t_fat_ratios, t_keratins, t_keratin_types, t_keratin_complexities, temperature_grids,t_intestine_lens, moisture_grids):
    # 🚀 #007対策: 書き込むのは自分自身の状態(taro_x[i]/taro_y[i]/t_staminas[i]/t_energies[i]等)のみで
    # 他個体のスロットを一切書き換えないため、update_ai_integratedと同じ理由でprangeが安全に使える
    for i in prange(len(taro_alive)):
        if not taro_alive[i]: continue

        # ⚖️ 体重ペナルティ（脂肪と鱗は重い）
        # 脂肪 + 鱗(βケラチンで単純な構造)
        mass = calc_mass(t_sizes[i], t_fat_ratios[i], t_keratins[i], t_keratin_types[i], t_keratin_complexities[i], t_intestine_lens[i])
        base_mass = t_sizes[i] ** 3
        weight_penalty = calc_weight_penalty(mass, base_mass)
        base_speed = t_speeds[i] / max(1.0, (1.0 + weight_penalty))

        # 筋肉タイプによる限界速度の決定（白筋ほど爆発力が高い）
        max_burst_speed = base_speed * (1.0 + t_muscle_ratio[i] * 2.0)
        actual_speed = min(t_current_speeds[i], max_burst_speed)

        # 息切れ判定（スタミナゼロで強制ノロノロ歩き）
        if t_staminas[i] <= 0:
            actual_speed = base_speed * 0.1 

        # ❄️ 寒冷ダメージ判定
        tx, ty = taro_x[i], taro_y[i]
        gx, gy = world_to_grid(tx, ty)
        local_temp = temperature_grids[gy, gx]

        if local_temp < 10.0:
            # 寒冷耐性の計算: 脂肪 + 獣毛(αケラチン×単純) または ダウン(βケラチン×複雑)
            cold_resistance = calc_cold_resistance(t_fat_ratios[i], t_keratins[i], t_keratin_types[i], t_keratin_complexities[i])
            # 10度を下回った分だけ、耐性がないとダメージを受ける
            damage = (10.0 - local_temp) * (1.0 - cold_resistance) * 0.01 # 1フレームあたりのダメージ
            t_energies[i] -= damage

        # 🏜️ NEW(デモ): 乾燥ダメージ判定
        # 初期の太郎は無羊膜類（皮膚呼吸依存）で乾燥に弱い。ケラチンが厚いほど耐性がつく。
        # #003（寒冷ダメージ係数が強すぎて全滅した教訓）を踏まえ、係数は控えめから開始。
        local_moisture = moisture_grids[gy, gx]
        if local_moisture < DESICCATION_MOISTURE_THRESHOLD:
            desiccation = calc_desiccation_damage(local_moisture, t_keratins[i], DESICCATION_MOISTURE_THRESHOLD)
            t_energies[i] -= desiccation * DESICCATION_DAMAGE_COEF

        # スタミナの消費と回復
        if actual_speed > base_speed * 0.3:
            drain = (actual_speed ** 2) * t_sizes[i] * (1.0 + t_muscle_ratio[i] * 4.0) * 0.05
            t_staminas[i] = max(0.0, t_staminas[i] - drain)
        else:
            recovery = t_lung_capas[i] * 1.5
            t_staminas[i] = min(t_staminas[i] + recovery, t_max_staminas[i])

        # 【修正前】（ワープするドーナツ世界）
        # taro_x[i] = (taro_x[i] + np.cos(t_angles[i]) * actual_speed) % WORLD_SIZE
        # taro_y[i] = (taro_y[i] + np.sin(t_angles[i]) * actual_speed) % WORLD_SIZE
        
        # 【修正後】（見えない壁に囲まれた世界）
        # 🐌 要因M対策: MOVEMENT_SCALEは実移動量にのみ掛ける（スタミナ消費・体重ペナルティ等の
        # 計算はこの少し上で既にactual_speedを使って完了済みなので影響を受けない）
        next_x = taro_x[i] + np.cos(t_angles[i]) * actual_speed * MOVEMENT_SCALE
        next_y = taro_y[i] + np.sin(t_angles[i]) * actual_speed * MOVEMENT_SCALE
        taro_x[i] = max(0.0, min(next_x, WORLD_SIZE - 0.001))
        taro_y[i] = max(0.0, min(next_y, WORLD_SIZE - 0.001))
        
        # 🌊 川の判定（river_grids から動的に取得）
        river_gx, river_gy = world_to_grid(taro_x[i], taro_y[i])
        river_depth = river_grids[river_gy, river_gx]
        
        if river_depth > 0.0:
            # 川の中ではスタミナが猛烈な勢いで奪われる（深さに比例）
            t_staminas[i] -= 10.0 * river_depth
            
            # 息継ぎができずノロノロになる
            actual_speed = t_speeds[i] * 0.1 
            
            # スタミナが尽きたら直接エネルギーにダメージ（深さに比例）
            if t_staminas[i] <= 0:
                t_energies[i] -= 5.0 * river_depth
                
        # 運動器官の維持コスト（肺やタンクがデカいほど燃費悪化）
        organ_cost = (t_lung_capas[i] * 0.05) + (t_max_staminas[i] * 0.001)
        t_energies[i] -= organ_cost

# ------------------------------------------
# 🦠 3. 細菌シーソー・消化システム（脳腸相関）
# ------------------------------------------
@njit(parallel=True)
def process_bugs(taro_x, taro_y, taro_alive, t_energies, t_true_stomach_acidities, t_microbiome, bug_grids, tree_grids, grass_grids, t_fangs, moisture_grids, plant_slot_types, plant_slot_amounts, t_diet_pref_bug):
    rows = bug_grids.shape[0]
    cols = bug_grids.shape[1]

    # 虫の発生（環境依存）
    # 🚀 #007対策: セルごとに独立した書き込み(bug_grids[r,c]自身のみ)なのでprange化できる。
    # 下の個体側の摂食ループは複数個体が同じセルを共有書き込みする可能性があるため対象外
    for r in prange(rows):
        for c in range(cols):
            tree = tree_grids[r, c]
            grass = grass_grids[r, c]
            
            # 基本は「草が多いほど虫が湧く（最大1000）」、しかし「木が多いと湧かない（減算）」
            bug_cap = (grass * 1.5) - (tree * 0.8)
            bug_cap = max(0.0, bug_cap)
            # 砂漠の虫：moisture が低い場所に少量湧く乾燥耐性の虫
            desert_bug_cap = max(0.0, (0.3 - moisture_grids[r, c]) * 200.0)
            bug_cap = max(bug_cap, desert_bug_cap)
            bug_cap = max(0.0, bug_cap)
            if bug_grids[r, c] < bug_cap:
                # 🦗 NEW(要因F対策): 虫の湧く速度も抑え、緩やかな資源競争を持続させる
                bug_growth = (grass / 500.0) * 11.0  # 草に比例して湧く
                bug_grids[r, c] += bug_growth
                
    for i in range(len(taro_alive)):
        if not taro_alive[i]: continue
        
        grid_x, grid_y = int(taro_x[i] / GRID_SCALE), int(taro_y[i] / GRID_SCALE)
        if 0 <= grid_x < cols and 0 <= grid_y < rows:
            # 🍽️ NEW(デモ): 従来は虫が居れば無条件に食べていたが、これも「何を食べようと
            # するか」の意思決定であるため、先天的な食性重みでゲートする。虫には後天的な
            # 適応対象（microbiome軸のような専用の可塑性変数）がまだ無いため、先天重みのみで判定
            # 🌟 3軸シンプレックスの平均値(1/3)を基準にスケーリング。平均的な個体は旧仕様
            # （無条件に食べる＝実質1.0）とほぼ同じ確率になり、個体差だけが遺伝的に反映される
            if bug_grids[grid_y, grid_x] > 0 and np.random.random() < min(1.0, t_diet_pref_bug[i] * 3.0) + 0.02:

                # 🌟 NEW: 虫の殻を砕くには「0.5 (頑丈な円錐)」が最強！
                # 0.5のとき1.0(最高)。0.0(平ら)や1.0(ナイフ)だと 0.25(最低) になる山なり曲線
                bug_tooth_score = calc_bug_tooth_score(t_fangs[i])
                
                # 胃酸と「殻砕き歯」の掛け合わせで昆虫食適正が決まる
                carni_score = t_true_stomach_acidities[i] * bug_tooth_score
               # 修正後
                eat_amount = min(bug_grids[grid_y, grid_x], 2.0 + 3.0 * carni_score)
                bug_grids[grid_y, grid_x] -= eat_amount

                # 🌟 修正：if を撤廃し、適性が低くても最低限のカロリーは吸収できるようにする
                # 🦗 #009対策(2026-07-31、リサーチの結果ロールバック): 一度キチン分解菌相
                # (t_microbiome_chitin)を独立軸として実装したが、実際の比較消化生理学リサーチで
                # 「昆虫食の主エンジンは胃の酸性キチナーゼ(AMCase)であり、腸内細菌は補助的役割に
                # 留まる」と判明（docs/issues.md #009参照）。虫食い傾向自体はt_diet_pref_bug
                # （先天的な食性の重み＝行動選好）で十分に表現できるため、消化効率は
                # 咀嚼(bug_tooth_score)×胃酸の既存の「肉食のミニ版」的な仕組みのままに戻す
                t_energies[i] += eat_amount * 0.4 * bug_tooth_score

                # 🥩 虫（肉）を食べると肉食菌方向に傾く
                # 虫食べたとき → 肉食菌方向に強く傾く
                t_microbiome[i] = max(0.0, t_microbiome[i] - eat_amount * 0.008)  # 0.002→0.008

                # 草の誤食（虫経由）→ 確率を下げる＋胃酸が強いと殺菌される
                # 🌟 2026-07-29修正: grass_gridsという表示キャッシュだけを減らして
                # plant_slot_amounts本体には反映されない旧構造だった（process_interactions側の
                # 草食処理で見つかったのと同じバグ）。実際に生えているスロットから消費する
                if grass_grids[grid_y, grid_x] > 10.0:
                    for bs in range(MAX_PLANT_SLOTS):
                        bpid = plant_slot_types[grid_y, grid_x, bs]
                        if bpid != 0 and bpid != 1:
                            continue
                        if plant_slot_amounts[grid_y, grid_x, bs] <= 0.0:
                            continue
                        accidental_plant = min(plant_slot_amounts[grid_y, grid_x, bs], 2.0)
                        plant_slot_amounts[grid_y, grid_x, bs] -= accidental_plant
                        grass_grids[grid_y, grid_x] -= accidental_plant
                        if plant_slot_amounts[grid_y, grid_x, bs] <= 0.0:
                            plant_slot_types[grid_y, grid_x, bs] = -1

                        acid_penalty = (1.0 - t_true_stomach_acidities[i]) ** 3
                        t_energies[i] += accidental_plant * 0.5 * acid_penalty
                        # 胃酸が強いと草食菌が胃で殺される → 転移確率が下がる
                        survival_rate = (1.0 - t_true_stomach_acidities[i]) ** 2
                        t_microbiome[i] = min(1.0, t_microbiome[i] + accidental_plant * 0.004 * survival_rate)
                        break

# 🐟 NEW: 水場の魚（river_gridsに紐づく新資源、#006地理的隔離対策）
# セルごとに独立した書き込み(fish_grids[r,c]自身のみ)なのでprange化できる（process_bugsの
# 虫の発生ループと同じ理由）。魚の上限は川の深さに比例するため、川がない陸地(river_grids=0)には
# 一切湧かない——これが「川沿いに行かないと魚は獲れない」という空間的な制約そのものになる。
@njit(parallel=True)
def process_fish(fish_grids, river_grids):
    rows = fish_grids.shape[0]
    cols = fish_grids.shape[1]
    for r in prange(rows):
        for c in range(cols):
            fish_cap = river_grids[r, c] * FISH_CAP_COEF
            if fish_grids[r, c] < fish_cap:
                fish_grids[r, c] += FISH_GROWTH_RATE

@njit(parallel=True)
def update_microbiome_survival(taro_alive, t_microbiome, t_sizes, t_true_stomach_acidities, t_forestomach_capas, t_cecum_sizes):
    """臓器による細菌シーソーのパッシブ変動（壁なし）"""
    # 🚀 #007対策: 書き込むのはt_microbiome[i]自身のみで安全にprange化できる
    for i in prange(len(taro_alive)):
        if not taro_alive[i]: continue

        # 物理制約：臓器は体の半分まで
        actual_forestomach = min(t_forestomach_capas[i], t_sizes[i] * 0.5)
        actual_cecum = min(t_cecum_sizes[i], t_sizes[i] * 0.5)

        # 胃酸(殺菌) vs シェルター(培養) の綱引き
        acid_decay = t_true_stomach_acidities[i] * 0.015
        shelter_growth = (actual_forestomach + actual_cecum) * 0.005

        t_microbiome[i] += (shelter_growth - acid_decay)
        t_microbiome[i] = max(0.0, min(1.0, t_microbiome[i]))

# ------------------------------------------
# 🧠 4. AI思考システム（欲求とターゲット選択）
# ------------------------------------------
@njit(parallel=True)
def update_ai_integrated(taro_x, taro_y, taro_alive, t_energies, t_visions, t_fangs, t_sizes, t_aggros, t_intels, t_fears, t_angles, meat_x, meat_y, meat_active, m_counts, m_idx, t_counts, t_idx, t_true_stomach_acidities, t_forestomach_capas, t_intestine_lens, t_microbiome, grass_grids, t_speeds, t_current_speeds, river_grids, t_keratins, t_nerve_densities, t_staminas, t_max_staminas, tree_grids, moisture_grids, fish_grids, t_home_x, t_home_y, t_curiosity, t_ages):
    # 🚀 #007対策: この関数は近傍(他個体・グリッド)を読むだけで、書き込むのは
    # 自分自身のt_angles[i]/t_current_speeds[i]のみ（他個体のスロットを一切書き換えない）。
    # 個体間の書き込み競合が原理的に発生しないため、CPUマルチコア並列化(prange)が安全に使える
    for i in prange(len(taro_alive)):
        if not taro_alive[i]: continue
        tx, ty = taro_x[i], taro_y[i]
        gx, gy = world_to_grid(tx, ty)

        # 🚨 バグ修正(2026-07-31): 川の中で溺死する個体が多発していた件の根本原因。
        # 既存の「川を避けて曲がる」ロジック（徘徊フェーズ内、下記参照）は
        # river_grids[wander_gy, wander_gx] == 0.0（＝まだ川の外にいる）が条件で、
        # 一度川セルの中に入ってしまうと発動条件を満たさず完全に沈黙する。つまり
        # 「入る前に避ける」ことしかできず「入った後に脱出する」手段が存在しなかった。
        # スタミナ・エネルギーが川の中で猛烈に削られる（update_movement_and_stamina）
        # ことを踏まえ、他の目標選定より優先して最寄りの陸地へ脱出させる（恐怖と同格の
        # 緊急行動として、通常のスコア競争の外側で処理する）
        if river_grids[gy, gx] > 0.0:
            escape_angle = t_angles[i]
            found_escape = False
            for radius in range(1, 4):
                if found_escape: break
                for k in range(4):
                    if k == 0: cgx, cgy = gx + radius, gy
                    elif k == 1: cgx, cgy = gx - radius, gy
                    elif k == 2: cgx, cgy = gx, gy + radius
                    else:        cgx, cgy = gx, gy - radius
                    if 0 <= cgx < GRID_SIZE and 0 <= cgy < GRID_SIZE and river_grids[cgy, cgx] == 0.0:
                        target_x = cgx * GRID_SCALE + (GRID_SCALE / 2.0)
                        target_y = cgy * GRID_SCALE + (GRID_SCALE / 2.0)
                        escape_angle = np.arctan2(target_y - ty, target_x - tx)
                        found_escape = True
                        break
            t_angles[i] = escape_angle
            t_current_speeds[i] = t_speeds[i] * 3.0
            continue

        # 📡 感覚毛（Sensory Hair）による知覚ボーナス
        sensory_score = t_keratins[i] * t_nerve_densities[i]
        # 森の中(tree_grids)などの視界ペナルティはまだ実装していないが、
        # ここでは常に視界に最大1.5倍のボーナスがかかるようにする
        actual_vision = t_visions[i] * (1.0 + sensory_score * 0.5)

        best_score = -1.0; best_x = -1.0; best_y = -1.0

        # 🐣 NEW(幼体期、2026-08-01): 恐怖・攻撃可否判定でのみ使う実効サイズ（t_sizes自体は不変）
        effective_size_i = calc_effective_size(t_sizes[i], t_ages[i], JUVENILE_SIZE_RATIO, MATURATION_AGE)

        # 🍽️ NEW(2026-07-31): 満腹感。エネルギーが十分あれば追加の食料探索欲求が線形に
        # 減衰しゼロに近づく（これまで食欲は現在のエネルギー残量と無関係に腸内細菌構成
        # だけで決まっており、満腹でも全力で探索し続けていた）。同種捕食(hunt_score)は
        # 元々t_energies[i] < satiation_thresholdでゲートされているため対象外——狩猟意欲と
        # 殺意(killer_score/t_aggros)はここでは触らず、あくまで採食(草・死肉・魚)欲求のみ絞る
        satiation_threshold = (200.0 + (t_sizes[i] * 150.0)) * 1.2
        food_drive = max(0.0, min(1.0, 1.0 - (t_energies[i] / satiation_threshold)))

        # 細菌シーソーがAIの欲求をハックする
        # 食欲は「細菌のシーソー」×満腹感で決まる（脳腸相関）
        actual_herb_score = t_microbiome[i] * food_drive         # 草食菌が多いほど草を求める
        actual_scavenge_score = (1.0 - t_microbiome[i]) * food_drive # 肉食菌が多いほど死肉を求める

        # 殺意は「闘争心」のみ。マーダーヴィーガン大歓迎！
        killer_score = t_aggros[i]

        for dx in range(-1, 2):
            for dy in range(-1, 2):
                nx, ny = gx + dx, gy + dy
                if 0 <= nx < GRID_SIZE and 0 <= ny < GRID_SIZE:
                    
                    # 🌿 草の評価
                    plant_amount = grass_grids[ny, nx]
                    if plant_amount > 50.0:
                        grid_center_x = nx * GRID_SCALE + (GRID_SCALE / 2.0)
                        grid_center_y = ny * GRID_SCALE + (GRID_SCALE / 2.0)
                        dist = np.sqrt((grid_center_x - tx)**2 + (grid_center_y - ty)**2)
                        if 0 < dist < actual_vision:
                            score = actual_herb_score * (plant_amount / 500.0) * (1.0 - dist / actual_vision) * 150.0
                            # 🌊 川越えペナルティ（river_grids参照）
                            if has_river_crossing(tx, ty, grid_center_x, river_grids):
                                score *= 0.01
                            if score > best_score:
                                best_score, best_x, best_y = score, grid_center_x, grid_center_y
                    
                    # 🍖 死肉の評価
                    for c in range(m_counts[nx, ny]):
                        idx = m_idx[nx, ny, c]
                        if meat_active[idx]:
                            dist = np.sqrt((meat_x[idx] - tx)**2 + (meat_y[idx] - ty)**2)
                            if 0 < dist < actual_vision:
                                # actual_scavenge_score を使用
                                score = actual_scavenge_score * (1.0 - dist / actual_vision) * 100.0
                                # 🌊 川越えペナルティ（river_grids参照）
                                if has_river_crossing(tx, ty, meat_x[idx], river_grids):
                                    score *= 0.01
                                
                                if score > best_score:
                                    best_score, best_x, best_y = score, meat_x[idx], meat_y[idx]

                    # 🐟 魚の評価（river_gridsに紐づく水辺の資源。死肉と同じ食欲軸(scavenge_score)
                    # ＝肉食寄りの個体ほど求める。陸の肉と競合する形で最良スコアを更新する）
                    # 🚨 バグ修正(2026-07-31): 摂食(process_interactions)は隣接セルから可能で
                    # 川に入る必要はない設計（岸辺からの漁労）なのに、目標座標が川セルの中心
                    # そのものだったため、他の食料と違いhas_river_crossingの割引もないまま
                    # 個体が毎回川へ直進して猛烈なスタミナ/エネルギーダメージを受けていた。
                    # 既にGRID_SCALE以内（≒摂食可能な隣接セル圏内）まで近づいたら、それ以上
                    # 川へ踏み込ませないよう目標から除外する
                    # 🚨 再修正(2026-07-31): GRID_SCALE(2.0)だけだと川セルの角までの余白が
                    # 約0.6ユニットしかなく、緊急脱出ロジック（上記river_grids[gy,gx]>0.0の
                    # ブロック）と組み合わさって「境界のすぐ外まで接近→わずかにはみ出して脱出
                    # 発動→また接近」を毎フレーム繰り返すジタバタ振動を引き起こしていた。
                    # 一度GRID_SCALE*2.5(5.0)まで広げたが、これは隣接セル（摂食可能圏、川セル
                    # 中心から約1.0〜3.0ユニット）の外まで飛び出してしまい、摂食自体ができなく
                    # なる可能性があったため2.5に修正。1.0〜3.0の隣接セル圏内に収まりつつ、
                    # 川セル自体の境界(半径1.0〜対角1.41)から確実に離れた位置で止まる
                    fish_amount = fish_grids[ny, nx]
                    if fish_amount > FISH_MIN_AMOUNT:
                        grid_center_x = nx * GRID_SCALE + (GRID_SCALE / 2.0)
                        grid_center_y = ny * GRID_SCALE + (GRID_SCALE / 2.0)
                        dist = np.sqrt((grid_center_x - tx)**2 + (grid_center_y - ty)**2)
                        if 2.5 < dist < actual_vision:
                            score = actual_scavenge_score * (fish_amount / FISH_CAP_COEF) * (1.0 - dist / actual_vision) * 120.0
                            if score > best_score:
                                best_score, best_x, best_y = score, grid_center_x, grid_center_y

                    # ⚔️ 他の太郎の評価（恐怖と狩猟）
                    for c in range(t_counts[nx, ny]):
                        idx = t_idx[nx, ny, c]
                        if idx == i or not taro_alive[idx]: continue
                        dist = np.sqrt((taro_x[idx] - tx)**2 + (taro_y[idx] - ty)**2)
                        
                        noise_level = t_current_speeds[idx] / (t_speeds[idx] + 0.001) 
                        effective_vision = actual_vision * (0.2 + noise_level * 0.8)
                        
                        if 0 < dist < effective_vision:
                            # 🐣 幼体期: 恐怖・攻撃可否は成体サイズではなく実効サイズ（年齢で成長中）で判定
                            effective_size_idx = calc_effective_size(t_sizes[idx], t_ages[idx], JUVENILE_SIZE_RATIO, MATURATION_AGE)
                            current_fear = (effective_size_idx / effective_size_i) * t_fears[i]
                            if current_fear > 1.0 and t_aggros[idx] > 0.3:
                                fear_score = ((t_intels[i] + 0.5) * 300.0 * current_fear) / (dist + 1.0)
                                if fear_score > best_score:
                                    best_score, best_x, best_y = fear_score, tx + (tx - taro_x[idx]), ty + (ty - taro_y[idx])

                            elif effective_size_i > effective_size_idx * 0.9:
                                # 🔀 リファクタ(2026-08-22): この直前の食欲計算(食欲は本loop外)で使う
                                # satiation_thresholdと完全に同一の式を近傍個体ループの内側で
                                # 個体ごとに毎フレーム再計算していたのを、既存の値を使い回す形に変更
                                if t_energies[i] < satiation_threshold:
                                    # 飢えていれば「エサ」として襲う
                                    stamina_ratio = t_staminas[i] / max(t_max_staminas[i], 1.0)
                                    hunt_score = killer_score * (1.0 - dist / actual_vision) * 200.0 * stamina_ratio
                                    # 🌊 狩猟時の川越えペナルティ（river_grids参照）
                                    if has_river_crossing(tx, ty, taro_x[idx], river_grids):
                                        hunt_score *= 0.01
                                    if hunt_score > best_score:
                                        best_score, best_x, best_y = hunt_score, taro_x[idx], taro_y[idx]
                                elif killer_score > 0.8 and dist < 2.0:
                                    # 飢えていなくても、キレやすければ単なる殺意で襲う（マーダーヴィーガン発動）
                                    combat_score = (killer_score * 200.0) / (dist + 1.0)
                                    if has_river_crossing(tx, ty, taro_x[idx], river_grids):
                                        combat_score *= 0.01
                                    if combat_score > best_score:
                                        best_score, best_x, best_y = combat_score, taro_x[idx], taro_y[idx]

        if best_score > 0: 
            t_angles[i] = np.arctan2(best_y - ty, best_x - tx)
            dist_to_target = np.sqrt((best_x - tx)**2 + (best_y - ty)**2)
            burst_range = t_speeds[i] * 2.0 
            
            if dist_to_target < burst_range:
                t_current_speeds[i] = t_speeds[i] * 3.0 # 強襲フェーズ
            else:
                stealth_factor = max(0.2, 1.0 - t_intels[i]) 
                t_current_speeds[i] = t_speeds[i] * stealth_factor # 隠密フェーズ
        else:
            t_angles[i] += (np.random.random() * 0.4 - 0.2)

            # 🧭 NEW(コンフォートゾーン、2026-08-01、試行#031): 試行#028〜#030(拠点への
            # 常時引力ブレンド・拠点固定化)はどちらも毎フレーム角度を上書きし続ける構造が
            # 軌道運動・固着を生んでいた（docs/experiments.md参照）。方針転換：ゾーンの中に
            # いる限り一切干渉しない。ゾーンの外に出た時だけ、川の警告ゾーンと同じ「角度の
            # ハード上書き」を毎回確率で発動するかどうかサイコロを振る（常時ブレンドではない
            # ので相互追跡ループが原理的に起きない）。空腹・周辺に交尾相手がいない
            # (explore_drive)ほど、また好奇心(t_curiosity)が高い個体ほど戻らず突き進みやすい
            # ＝好奇心の強い個体がたまたまゾーンを離れて新天地のパイオニアになりうる設計
            # （docs/issues.md #006の創始者効果の議論に対応）
            wander_gx, wander_gy = world_to_grid(tx, ty)

            home_dist = np.sqrt((t_home_x[i] - tx) ** 2 + (t_home_y[i] - ty) ** 2)
            if home_dist > COMFORT_RADIUS:
                # 交尾相手不在の簡易プロキシ: 現在地の個体密度が低いほど「相手がいない」とみなす
                mate_scarcity = max(0.0, min(1.0, 1.0 - t_counts[wander_gx, wander_gy] / 3.0))
                explore_drive = max(food_drive, mate_scarcity)
                over = home_dist - COMFORT_RADIUS
                base_return_prob = min(1.0, over / COMFORT_ESCAPE_SCALE)
                p_return = base_return_prob * (1.0 - explore_drive) * (1.0 - t_curiosity[i])
                if np.random.random() < p_return:
                    t_angles[i] = np.arctan2(t_home_y[i] - ty, t_home_x[i] - tx)

            t_current_speeds[i] = t_speeds[i] * 0.3 # 徘徊フェーズ（コンフォートゾーンは速度に一切干渉しない）
            # 🌊 川の手前（警告ゾーン）で岸の方向へターンさせる（river_grids参照）
            if river_grids[wander_gy, wander_gx] == 0.0:
                for check_d in range(1, 3):
                    r_gx = wander_gx + check_d
                    if 0 <= r_gx < GRID_SIZE and river_grids[wander_gy, r_gx] > 0.0:
                        t_angles[i] = np.pi  # 右に川→左に逃げる
                        break
                    l_gx = wander_gx - check_d
                    if 0 <= l_gx < GRID_SIZE and river_grids[wander_gy, l_gx] > 0.0:
                        t_angles[i] = 0.0  # 左に川→右に逃げる
                        break

            # 🏕️ NEW(デモ): 生息地の不快度による移動バイアス
            # 俊足な個体は開けた場所、知的な個体は森を、ケラチンが薄い個体は湿地、
            # 厚い個体は乾燥地を好む。密度は好みに関係なく単調に不快（分散、要因G対策）。
            # 周囲より快適な方向が見つかれば向きを変える。
            normalized_speed = min(1.0, t_speeds[i] / 4.0)
            cur_tree = calc_normalized_tree_density(tree_grids[wander_gy, wander_gx])
            cur_density = t_counts[wander_gx, wander_gy] / 50.0
            cur_discomfort = calc_habitat_discomfort(normalized_speed, t_intels[i], t_keratins[i], cur_tree, moisture_grids[wander_gy, wander_gx], cur_density)

            if cur_discomfort > 0.3:
                best_discomfort = cur_discomfort
                best_angle = t_angles[i]

                for check_d in range(1, 3):
                    r_gx = wander_gx + check_d
                    if 0 <= r_gx < GRID_SIZE:
                        r_tree = calc_normalized_tree_density(tree_grids[wander_gy, r_gx])
                        r_density = t_counts[r_gx, wander_gy] / 50.0
                        r_discomfort = calc_habitat_discomfort(normalized_speed, t_intels[i], t_keratins[i], r_tree, moisture_grids[wander_gy, r_gx], r_density)
                        if r_discomfort < best_discomfort:
                            best_discomfort, best_angle = r_discomfort, 0.0
                    l_gx = wander_gx - check_d
                    if 0 <= l_gx < GRID_SIZE:
                        l_tree = calc_normalized_tree_density(tree_grids[wander_gy, l_gx])
                        l_density = t_counts[l_gx, wander_gy] / 50.0
                        l_discomfort = calc_habitat_discomfort(normalized_speed, t_intels[i], t_keratins[i], l_tree, moisture_grids[wander_gy, l_gx], l_density)
                        if l_discomfort < best_discomfort:
                            best_discomfort, best_angle = l_discomfort, np.pi

                if best_discomfort < cur_discomfort:
                    t_angles[i] = best_angle
# ------------------------------------------
# 💞 5. 遺伝・交配・戦闘システム
# ------------------------------------------
@njit
def find_free_slot(active_array, next_slot_cursor):
    """空きスロットをカーソル方式で探す（常に0から探すとO(n)、個体数に比例して
    出生数も増えるため全体でO(n^2)化するのを避ける）。見つかればインデックスを
    返しカーソルを次に進める。見つからなければ-1を返す（カーソルは進めない）。
    attempt_mating(taro用)とspawn_meat(meat用)で同一ロジックが重複していたのを統一"""
    n = len(active_array)
    start = next_slot_cursor[0]
    for offset in range(n):
        k = start + offset
        if k >= n:
            k -= n
        if not active_array[k]:
            next_slot_cursor[0] = k + 1
            if next_slot_cursor[0] >= n:
                next_slot_cursor[0] = 0
            return k
    return -1

@njit
def inherit_trait(a, b, sigma, lo, hi):
    """親2体(a, b)の形質を50/50で継承し、平均0・標準偏差sigmaのガウス変異を加えて
    [lo, hi]にクリップする。上限がない形質はhi=np.infを渡す。spawn_child内で
    22回繰り返されていた同型パターン（独立ブレンド継承）を統一。
    calc.pyに置かないのは、calc.pyは「乱数を使わない純粋関数のみ」という設計原則
    (CLAUDE.md)のため——この関数はnp.randomを消費するのでengine.py側に置く。
    RNG消費順序（比較→正規乱数の順）を完全に保つため、置き換えても挙動は変わらない"""
    src = a if np.random.random() < 0.5 else b
    return max(lo, min(hi, src + np.random.normal(0, sigma)))

@njit
def spawn_child(child_idx, i, j, tx, ty, pool,
                taro_alive, taro_x, taro_y, t_energies,
                t_ages, t_cooldowns,
                t_fangs, t_sizes, t_speeds, t_aggros, t_intels, t_fears, t_visions,
                t_true_stomach_acidities, t_forestomach_capas, t_intestine_lens, t_cecum_sizes,
                t_max_staminas, t_lung_capas, t_muscle_ratio, t_staminas,
                t_microbiome, t_metabolisms, t_fat_ratios, t_fat_reserves,
                t_keratins, t_keratin_types, t_keratin_complexities, t_nerve_densities,
                t_photo_sensitivity, t_temp_sensitivity, t_condition_sensitivity, t_breeding_phase, t_mate_preference, t_mate_expectation, t_sex,
                t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, t_home_x, t_home_y, t_curiosity):
    """子の初期化とDNA生成"""
    taro_alive[child_idx] = True
    t_ages[child_idx] = 0
    t_cooldowns[child_idx] = 0
    t_fat_reserves[child_idx] = 0.0  # 脂肪備蓄は遺伝しない状態値。生まれた時はゼロから
    taro_x[child_idx] = max(0.0, min(tx + np.random.uniform(-2.0, 2.0), WORLD_SIZE - 0.001))
    taro_y[child_idx] = max(0.0, min(ty + np.random.uniform(-2.0, 2.0), WORLD_SIZE - 0.001))
    t_energies[child_idx] = pool * 0.50

    # 🧭 NEW(コンフォートゾーン、試行#031): 拠点は生まれた場所に固定（以後一切更新しない）
    t_home_x[child_idx] = taro_x[child_idx]
    t_home_y[child_idx] = taro_y[child_idx]
    # 🧭 好奇心: コンフォートゾーンの外に出た時、戻らず突き進む確率を左右する形質。
    # 明示的なエネルギーコストは付けていない（見知らぬ土地の資源不透明性・仲間不在という
    # 既存のリスクを暗黙のコストとみなす）。ノーコスト暴走の前例(#012)があるため要観察
    t_curiosity[child_idx] = inherit_trait(t_curiosity[i], t_curiosity[j], 0.05, 0.0, 1.0)

    # DNAブレンド（ガウス変異ベース）
    t_sizes[child_idx]   = inherit_trait(t_sizes[i], t_sizes[j], 0.1, 0.5, 3.0)
    t_speeds[child_idx]  = inherit_trait(t_speeds[i], t_speeds[j], 0.1, 0.5, 4.0)
    t_aggros[child_idx]  = inherit_trait(t_aggros[i], t_aggros[j], 0.05, 0.0, 1.0)
    t_intels[child_idx]  = inherit_trait(t_intels[i], t_intels[j], 0.05, 0.0, 1.0)
    t_fears[child_idx]   = inherit_trait(t_fears[i], t_fears[j], 0.05, 0.0, 1.0)
    t_visions[child_idx] = inherit_trait(t_visions[i], t_visions[j], 1.0, 3.0, 30.0)

    # 🧬 NEW: 消化器系スーパージーン（連鎖モデル、要因E対策）
    # 遺伝子座の順序: fangs - acidity - intestine - forestomach - cecum（核DNA・減数分裂で組換わる形質のみ）
    # 隣接座ごとにガウス減衰の組換え確率で「今どちらの親から継承中か」を切り替えながら歩く。
    # 良い形質の組み合わせ(低fangs+長intestine等)が毎世代バラバラに継承されるのを防ぐ。
    from_i = np.random.random() < 0.5

    src = t_fangs[i] if from_i else t_fangs[j]
    t_fangs[child_idx] = max(0.0, min(1.0, src + np.random.normal(0, 0.05)))

    if np.random.random() < calc_crossover_probability(1.0, LINKAGE_SIGMA):
        from_i = not from_i
    src = t_true_stomach_acidities[i] if from_i else t_true_stomach_acidities[j]
    t_true_stomach_acidities[child_idx] = max(0.0, min(1.0, src + np.random.normal(0, 0.05)))

    # 🦠 NEW: microbiomeは核DNAの連鎖対象から外し、母(i)からの垂直伝播として扱う
    # （産道を経由して母から子へ伝わる腸内細菌叢。減数分裂の組換えを受けない）
    acid_filter = 1.0 - t_true_stomach_acidities[child_idx] * 0.5
    t_microbiome[child_idx] = max(0.0, min(1.0, t_microbiome[i] * acid_filter + np.random.uniform(-0.05, 0.05)))

    if np.random.random() < calc_crossover_probability(1.0, LINKAGE_SIGMA):
        from_i = not from_i
    src = t_intestine_lens[i] if from_i else t_intestine_lens[j]
    t_intestine_lens[child_idx] = max(0.0, min(1.0, src + np.random.normal(0, 0.05)))

    if np.random.random() < calc_crossover_probability(1.0, LINKAGE_SIGMA):
        from_i = not from_i
    src = t_forestomach_capas[i] if from_i else t_forestomach_capas[j]
    t_forestomach_capas[child_idx] = max(0.0, min(1.0, src + np.random.normal(0, 0.05)))

    if np.random.random() < calc_crossover_probability(1.0, LINKAGE_SIGMA):
        from_i = not from_i
    src = t_cecum_sizes[i] if from_i else t_cecum_sizes[j]
    t_cecum_sizes[child_idx] = max(0.0, min(1.0, src + np.random.normal(0, 0.05)))

    t_max_staminas[child_idx] = inherit_trait(t_max_staminas[i], t_max_staminas[j], 10.0, 10.0, np.inf)
    t_lung_capas[child_idx]   = inherit_trait(t_lung_capas[i], t_lung_capas[j], 0.05, 0.05, 1.5)
    t_muscle_ratio[child_idx] = inherit_trait(t_muscle_ratio[i], t_muscle_ratio[j], 0.05, 0.0, 1.0)
    t_staminas[child_idx] = t_max_staminas[child_idx]

    t_metabolisms[child_idx]        = inherit_trait(t_metabolisms[i], t_metabolisms[j], 0.05, 0.0, 1.0)
    t_fat_ratios[child_idx]         = inherit_trait(t_fat_ratios[i], t_fat_ratios[j], 0.05, 0.0, 1.0)
    t_keratins[child_idx]           = inherit_trait(t_keratins[i], t_keratins[j], 0.05, 0.0, 1.0)
    t_keratin_complexities[child_idx] = inherit_trait(t_keratin_complexities[i], t_keratin_complexities[j], 0.05, 0.0, 1.0)
    t_nerve_densities[child_idx]    = inherit_trait(t_nerve_densities[i], t_nerve_densities[j], 0.05, 0.0, 1.0)

    base_type = t_keratin_types[i] if np.random.random() < 0.5 else t_keratin_types[j]
    if np.random.random() < 0.01:
        base_type = 1.0 - base_type
    t_keratin_types[child_idx] = base_type

    # 🐣 繁殖期センシティビティ（デモ実装）: 独立継承。連鎖ウォークの対象外
    # （消化器系とは別の行動・生理形質のため）
    t_photo_sensitivity[child_idx]     = inherit_trait(t_photo_sensitivity[i], t_photo_sensitivity[j], 0.05, 0.0, 1.0)
    t_temp_sensitivity[child_idx]      = inherit_trait(t_temp_sensitivity[i], t_temp_sensitivity[j], 0.05, 0.0, 1.0)
    t_condition_sensitivity[child_idx] = inherit_trait(t_condition_sensitivity[i], t_condition_sensitivity[j], 0.05, 0.0, 1.0)

    # 🕰️ 繁殖位相（アロクロニック隔離、デモ実装）: 独立継承。円環値のため
    # クリップではなく%1.0でラップアラウンドさせる（0.98+0.05は1.0張り付きではなく0.03になるべき）
    t_breeding_phase[child_idx] = ((t_breeding_phase[i] if np.random.random() < 0.5 else t_breeding_phase[j]) + np.random.normal(0, 0.05)) % 1.0

    # 🦚 性選択の好み（デモ実装）: 独立継承。系統ごとに基準がドリフトしうる
    t_mate_preference[child_idx] = inherit_trait(t_mate_preference[i], t_mate_preference[j], 0.05, 0.0, 1.0)

    # 🦚 性選択の相場観（デモ実装）: 性的刷り込みとして母(i)からのみ垂直伝播（t_microbiomeと同じパターン）。
    # 両親の平均を取らず、育ての親(母)の相場観を引き継ぐことで系統ごとの「文化的」な相場観の違いを保つ
    t_mate_expectation[child_idx] = max(0.0, min(1.0, t_mate_expectation[i] + np.random.normal(0, 0.05)))

    # ♀♂ 性別（デモ実装）: 親から継承しない。メンデル遺伝の性染色体分離と同じく毎回独立に1/2抽選
    t_sex[child_idx] = 0.0 if np.random.random() < 0.5 else 1.0

    # 🍽️ 先天的な食性の重み（草・虫・肉、デモ実装）: 各軸を独立継承+変異させた後、
    # 3軸合計が1になるよう再正規化する（「全部に高適性」を数学的に禁止するため）
    dpg = inherit_trait(t_diet_pref_grass[i], t_diet_pref_grass[j], 0.05, 0.0, np.inf)
    dpb = inherit_trait(t_diet_pref_bug[i], t_diet_pref_bug[j], 0.05, 0.0, np.inf)
    dpm = inherit_trait(t_diet_pref_meat[i], t_diet_pref_meat[j], 0.05, 0.0, np.inf)
    dp_sum = dpg + dpb + dpm
    if dp_sum < 0.01:
        dpg = dpb = dpm = 1.0 / 3.0
        dp_sum = 1.0
    t_diet_pref_grass[child_idx] = dpg / dp_sum
    t_diet_pref_bug[child_idx]   = dpb / dp_sum
    t_diet_pref_meat[child_idx]  = dpm / dp_sum
    return

@njit
def attempt_mating(i, j, tx, ty, taro_alive, taro_x, taro_y, t_energies, t_fangs, t_sizes, t_speeds, t_aggros, t_intels, t_visions, t_true_stomach_acidities, t_forestomach_capas, t_intestine_lens, t_cecum_sizes, t_fears, t_ages, t_microbiome, t_max_staminas, t_lung_capas, t_muscle_ratio, t_staminas, t_cooldowns, t_metabolisms, t_fat_ratios, t_fat_reserves, t_keratins, t_keratin_types, t_keratin_complexities, t_nerve_densities, next_taro_slot, t_photo_sensitivity, t_temp_sensitivity, t_condition_sensitivity, t_breeding_phase, t_mate_preference, t_mate_expectation, t_sex, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, t_home_x, t_home_y, t_curiosity):
    
    # 🌟 性成熟は「体のサイズ」に比例する！（小さいほど早熟）
    # 🚀 NEW: 成熟・クールダウン・エネルギーの判定はcalc_mating_eligible()に共通化
    # （process_interactions側の事前足切りと同じ式を共有するため）
    if not calc_mating_eligible(t_ages[i], t_sizes[i], t_cooldowns[i], t_energies[i], t_ages[j], t_sizes[j], t_cooldowns[j], t_energies[j]):
        return False

    # 🔀 リファクタ(2026-08-22): update_ai_integrated内の満腹感しきい値(satiation_threshold)
    # と同じ変数名"birth_threshold"を使っていたが式が別物（係数100、×1.2倍なし）だったため、
    # 将来同じものと誤って統合されないよう「出産後にどこまでエネルギーを持ち帰れるか」の
    # 上限であることが分かる名前に変更（値・式は変更なし）
    energy_retention_cap_i = 200.0 + (t_sizes[i] * 100.0)
    energy_retention_cap_j = 200.0 + (t_sizes[j] * 100.0)

    child_idx = find_free_slot(taro_alive, next_taro_slot)
    if child_idx == -1:
        return False

    tax = 50.0
    pool = (t_energies[i] + t_energies[j]) - tax
    t_energies[i] = min(pool * 0.25, energy_retention_cap_i * 0.8)
    t_energies[j] = min(pool * 0.25, energy_retention_cap_j * 0.8)

    # 🌟 オスとメスの役割分担 ＆ r/K選択説
    # i を「母（妊娠してエネルギーを消費する側）」、j を「父」と見立てる
    pregnancy_time = int(200.0 * t_sizes[i])  # 400→200
    t_cooldowns[i] = pregnancy_time
    t_cooldowns[j] = 30  # 50→30

    spawn_child(child_idx, i, j, tx, ty, pool,
    taro_alive, taro_x, taro_y, t_energies,
    t_ages, t_cooldowns,
    t_fangs, t_sizes, t_speeds, t_aggros, t_intels, t_fears, t_visions,
    t_true_stomach_acidities, t_forestomach_capas, t_intestine_lens, t_cecum_sizes,
    t_max_staminas, t_lung_capas, t_muscle_ratio, t_staminas,
    t_microbiome, t_metabolisms, t_fat_ratios, t_fat_reserves,
    t_keratins, t_keratin_types, t_keratin_complexities, t_nerve_densities,
    t_photo_sensitivity, t_temp_sensitivity, t_condition_sensitivity, t_breeding_phase, t_mate_preference, t_mate_expectation, t_sex,
    t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, t_home_x, t_home_y, t_curiosity)
    return True

@njit
def spawn_meat(next_meat_slot, meat_active, meat_x, meat_y, meat_amount, meat_age, x, y, amount):
    m = find_free_slot(meat_active, next_meat_slot)
    if m != -1:
        meat_active[m] = True
        meat_x[m] = x
        meat_y[m] = y
        meat_amount[m] = amount
        meat_age[m] = 0

@njit
def _diet_category(dpg, dpb, dpm):
    """死亡個体の食性カテゴリを分類する。死因(死因テーブルの列)ごとに
    草食/虫食/肉食/雑食の内訳を見るための計測に使う。
    0=草食優勢, 1=虫食優勢, 2=肉食優勢, 3=雑食（どれも0.5未満）
    🔀 リファクタ(2026-08-22): 元は「TEMP・調査用・後で削除」の一時計測として
    書かれていたが、process_life_cycle/attempt_combat(×2方向)の死因集計が
    計5箇所で依存する本体コードになっているため、削除予定ラベルを撤回した"""
    if dpg >= 0.5:
        return 0
    if dpb >= 0.5:
        return 1
    if dpm >= 0.5:
        return 2
    return 3


@njit
def record_death(idx, cause_index, taro_alive, t_ages, death_stats,
                  t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, death_stats_by_diet):
    """個体の死亡記録の4点セット（生存フラグを落とす・死因カウンタ・年齢合計・
    食性別死因内訳）を1箇所にまとめる。process_life_cycle(×2)とattempt_combat(×2方向)
    に同一の4行パターンが計6回重複していたのを統一。死骸生成(spawn_meat)は
    死因によって呼ぶ/呼ばない・量が違うため、このヘルパーには含めず呼び出し側に残す"""
    taro_alive[idx] = False
    death_stats[cause_index] += 1
    death_stats[3] += t_ages[idx]
    death_stats_by_diet[_diet_category(t_diet_pref_grass[idx], t_diet_pref_bug[idx], t_diet_pref_meat[idx]), cause_index] += 1


@njit
def attempt_combat(i, j, meat_efficiency,
                   t_fangs, t_sizes, t_intestine_lens, t_true_stomach_acidities,
                   taro_alive, taro_x, taro_y, t_energies, t_aggros,
                   t_forestomach_capas, t_cecum_sizes, t_ages, death_stats,
                   t_staminas, t_max_staminas, t_muscle_ratio,
                   meat_x, meat_y, meat_amount, meat_active, meat_age,
                   t_keratins, t_keratin_types, t_keratin_complexities, next_meat_slot,
                   t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, death_stats_by_diet):
    
    # 関数の先頭に追加
    M = calc_morpho_distance(
        t_fangs[i], t_fangs[j], t_sizes[i], t_sizes[j],
        t_intestine_lens[i], t_intestine_lens[j],
        t_true_stomach_acidities[i], t_true_stomach_acidities[j]
    )
    is_same_species = M < 0.4
    fatigue_ratio_j = max(0.0, (t_staminas[j] / (t_max_staminas[j] + 0.001)) - 0.5) * 2.0

    # 🐣 幼体期: 物理的な戦闘計算（ダメージ・鎧・肉収穫量）はt_sizes自体ではなく実効サイズを使う
    es_i = calc_effective_size(t_sizes[i], t_ages[i], JUVENILE_SIZE_RATIO, MATURATION_AGE)
    es_j = calc_effective_size(t_sizes[j], t_ages[j], JUVENILE_SIZE_RATIO, MATURATION_AGE)

    # 🛡️ 防御側(j)の物理防御力を計算: βケラチン × 単純構造(鱗)
    armor_value_j = calc_armor_value(t_keratins[j], t_keratin_types[j], t_keratin_complexities[j], es_j)
    damage_multiplier_j = calc_damage_multiplier(armor_value_j)

    # 🐸 NEW(同種寛容性、2026-08-01〜修正): イクチオステガに共食いの証拠がないことを踏まえ、
    # 形態的に近い（Mが0に近い＝ほぼ同一とみなせる）個体ほど攻撃確率を強く下げる。
    # 当初はis_same_species(M<0.4)の枝だけに適用していたが、開始集団は牙・サイズの
    # 個体差だけで既にM>=0.4（種境界超え＝空腹ゲートなしの狩猟枝）に振れるペアが
    # 一定数存在し、そちらが実際の初期死亡の主因になっていた（診断run実測）。
    # そのためCONSPECIFIC_TOLERANCE_RANGE(種境界0.4より広い)を使い、境界を跨いでも
    # なだらかに寛容度が働くようにし、両方の枝に同じ攻撃確率の減衰をかける。
    # 時間経過ではなく形態的類似度に紐づけることで、系統が実際に分化しMが十分離れれば
    # 自然に通常の緊張関係へ戻る（CLAUDE.mdの「時間ベースのTrait Unlockを避ける」方針に沿う）
    conspecific_tolerance = max(0.0, 1.0 - M / CONSPECIFIC_TOLERANCE_RANGE) * CONSPECIFIC_TOLERANCE_STRENGTH
    attack_prob = t_aggros[i] * (1.0 - conspecific_tolerance)

    if is_same_species:
        # 共食いバイアス（飢えと闘争心に依存）
        if np.random.random() < attack_prob and t_energies[i] < 100.0:
            recoil = (t_fangs[j] ** 2) * es_j * 30.0 * fatigue_ratio_j
            t_energies[i] -= recoil
            t_staminas[i] -= es_i * 5.0
            if t_energies[i] <= 0:
                record_death(i, 2, taro_alive, t_ages, death_stats, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, death_stats_by_diet)
                return True

            damage = (t_fangs[i] ** 2) * es_i * 50.0 * damage_multiplier_j
            t_energies[j] -= damage
            t_staminas[j] -= es_j * 3.0
            if t_energies[j] <= 0:
                record_death(j, 2, taro_alive, t_ages, death_stats, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, death_stats_by_diet)
                spawn_meat(next_meat_slot, meat_active, meat_x, meat_y, meat_amount, meat_age, taro_x[j], taro_y[j], es_j * 50.0)
            return True

    else:
        # 🌟 狩猟バイアス（if t_fangs > 0.4 を撤廃！すべては闘争心と確率）
        # 🐸 同種寛容性: 種境界(M=0.4)のすぐ外側でも、形態的にまだ近ければ攻撃確率を下げる
        if np.random.random() < attack_prob:
            hunter_lightness = 2.0 - (t_forestomach_capas[i] + t_cecum_sizes[i])
            recoil = es_j * 10.0
            if t_fangs[j] > 0.2:
                recoil += (t_fangs[j] ** 2) * es_j * 20.0

            t_energies[i] -= (recoil * fatigue_ratio_j)
            if t_energies[i] <= 0:
                record_death(i, 2, taro_alive, t_ages, death_stats, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, death_stats_by_diet)
                return True

            # 牙が丸い(0.1など)とダメージはほぼ出ない（物理的制約）
            damage = (t_fangs[i] ** 2) * es_i * hunter_lightness * 150.0 * damage_multiplier_j
            t_energies[j] -= damage
            t_staminas[i] -= es_i * 5.0
            t_staminas[j] -= es_j * 3.0
            if t_energies[j] <= 0:
                record_death(j, 2, taro_alive, t_ages, death_stats, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, death_stats_by_diet)
                spawn_meat(next_meat_slot, meat_active, meat_x, meat_y, meat_amount, meat_age, taro_x[j], taro_y[j], es_j * 100.0)
            return True
    return False

# ------------------------------------------
# 🥩 6. 食事・相互作用システム
# ------------------------------------------
@njit
def process_interactions(taro_x, taro_y, taro_alive, t_energies, t_fangs, t_sizes, t_true_stomach_acidities, t_forestomach_capas, t_intestine_lens, t_cecum_sizes, t_speeds, t_visions, t_aggros, t_intels, t_fears, meat_x, meat_y, meat_amount, meat_active, m_counts, m_idx, t_counts, t_idx, t_ages, t_microbiome, grass_grids, death_stats, t_max_staminas, t_lung_capas, t_muscle_ratio, t_staminas, meat_age, t_cooldowns, t_metabolisms, t_fat_ratios, t_fat_reserves, t_keratins, t_keratin_types, t_keratin_complexities, t_nerve_densities, next_taro_slot, global_sunlight, climate_phase, temperature_grids, t_photo_sensitivity, t_temp_sensitivity, t_condition_sensitivity, t_breeding_phase, t_mate_preference, t_mate_expectation, t_sex, next_meat_slot, tree_grids, plant_slot_types, plant_slot_amounts, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, death_stats_by_diet, rotten_wood_grids, fish_grids, t_home_x, t_home_y, t_curiosity):
    eat_dist_sq = 2.0 * 2.0
    interact_dist_sq = 3.0 * 3.0

    for i in range(len(taro_alive)):
        if not taro_alive[i]: continue
        tx, ty = taro_x[i], taro_y[i]
        gx, gy = world_to_grid(tx, ty)
        acted = False

        # 臓器サイズの物理制約を適用して消化効率を事前計算
        actual_forestomach = min(t_forestomach_capas[i], t_sizes[i] * 0.5)
        actual_cecum = min(t_cecum_sizes[i], t_sizes[i] * 0.5)

        # 🌿 草の消化効率
        grass_efficiency = calc_grass_efficiency(actual_forestomach, actual_cecum, t_intestine_lens[i], t_fangs[i])
        
        # 🍖 肉の消化効率
        meat_efficiency  = calc_meat_efficiency(t_true_stomach_acidities[i], t_intestine_lens[i], actual_forestomach, t_fangs[i])

        # ♀♂🦚 性選択（デモ実装）: 探しに行けるのはメス(t_sex==0.0)だけ。オスは自分の番では
        # 探さず、メスに見つけられるのを待つだけの「探される側」——ここが本物の希少性の源。
        # 見つかっても他の誰かに既に選ばれてクールダウンが入っていれば失敗するので、
        # 魅力の低いオスは一生ゼロ回で終わる可能性がある一方、魅力の高いオスは
        # 複数のメスに選ばれて繁殖回数が偏りうる（要因Hの分散を作る狙い）。
        # readinessの判定はiにつき1回だけ振る（候補ごとに振り直すと密度依存で骨抜きになるため）。
        #
        # 🎯 逐次探索＋確率受容モデル（要因I対策）: かつては全候補をスキャンして
        # 最良の1体を選ぶbest-of-n方式だったが、これは「交尾相手候補を事前に全員
        # 知っている」という生物として不自然な前提を要求していた。行動生態学で
        # 標準的なsequential search with threshold ruleに変更したいが、固定の絶対
        # 閾値は遺伝子分布の実際のスケール（初期状態ではkeratin_complexityが低く
        # 平均スコアが0.5を大きく下回る等）を個体が知らないと較正不能で、閾値が
        # 高すぎれば繁殖が止まって個体数崩壊を招く（実測済み）。そこで「スコアが
        # 高いほど受容確率が高い」確率的受容に変更：np.random.random() < score で
        # 判定し、最初に通った候補で即決定して打ち切る。絶対閾値の較正が不要な上、
        # 世代を経てスコア分布が上がってもハードルが自動的に相対追従する。
        # 副次効果として早期終了が復活し#007の性能問題も緩和する。
        best_j = -1
        if t_sex[i] < 0.5:
            # 🚀 #007対策: 繁殖期判定(breeding_readiness)はメス(t_sex<0.5)しか使わないため、
            # オス個体では丸ごと無駄な計算だった（calc_condition_fill/calc_seasonal_favorability/
            # calc_breeding_readinessの呼び出しを含む）。個体群の約半数を占めるオスの分だけ
            # 毎フレーム省略できるので、この条件分岐の内側に移動する（値は変えない、純粋な計算の遅延評価）
            local_temp = temperature_grids[gy, gx]
            temp_favorability = max(0.0, min(1.0, local_temp / 15.0))
            condition_fill = calc_condition_fill(t_fat_reserves[i], t_fat_ratios[i], t_sizes[i])
            seasonal_favorability = calc_seasonal_favorability(climate_phase, t_breeding_phase[i])
            breeding_readiness = calc_breeding_readiness(
                t_photo_sensitivity[i], t_temp_sensitivity[i], t_condition_sensitivity[i],
                seasonal_favorability, temp_favorability, condition_fill
            )
            is_ready = np.random.random() < breeding_readiness
            if is_ready:
                for dx in range(-1, 2):
                    if best_j != -1: break
                    for dy in range(-1, 2):
                        if best_j != -1: break
                        nx, ny = gx + dx, gy + dy
                        if 0 <= nx < GRID_SIZE and 0 <= ny < GRID_SIZE:
                            for c in range(t_counts[nx, ny]):
                                j = t_idx[nx, ny, c]
                                if i != j and taro_alive[j] and t_sex[j] > 0.5 and (taro_x[j] - tx)**2 + (taro_y[j] - ty)**2 < interact_dist_sq:
                                    if not calc_mating_eligible(
                                        t_ages[i], t_sizes[i], t_cooldowns[i], t_energies[i],
                                        t_ages[j], t_sizes[j], t_cooldowns[j], t_energies[j]
                                    ):
                                        continue
                                    # 🕰️ アロクロニック隔離はメス側(i)のreadiness判定のみに留める
                                    # （オス側にも課したところ、餓死・被食がほぼ消えて「寿命死のみ・
                                    # 出生ゼロ」で先細る絶滅が発生したため撤回。docs/issues.md #006参照。
                                    # readinessの掛け算が想定以上に厳しく、まずメス側のみで出生率を
                                    # 安定させる方を優先する）
                                    if not calc_reproductive_compatibility(
                                                t_sizes[i], t_sizes[j],
                                                t_true_stomach_acidities[i], t_true_stomach_acidities[j],
                                                t_intestine_lens[i], t_intestine_lens[j],
                                                t_forestomach_capas[i], t_forestomach_capas[j],
                                                t_fangs[i], t_fangs[j],
                                                t_speeds[i], t_speeds[j],
                                                t_aggros[i], t_aggros[j],
                                                t_intels[i], t_intels[j],
                                    ):
                                        continue
                                    # 🦚 相場観キャリブレーション（デモ実装・要因I続き）: 絶対スコアの
                                    # まま判定すると好みのドリフトで集団全体が生殖不能になりうるため、
                                    # 個体ごとの相場観(t_mate_expectation)との相対評価で受容確率を決める。
                                    # 相場観は実際に真剣に検討した候補（ここまでの足切りを通過した相手）
                                    # との出会いのたびに更新する——出会ってすらいない相手には較正されない。
                                    raw_score = calc_mate_attractiveness(t_sizes[j], t_keratin_complexities[j], t_mate_preference[i])
                                    accept_prob = calc_mate_acceptance_probability(raw_score, t_mate_expectation[i], MATE_ACCEPTANCE_SPREAD, MATE_ACCEPTANCE_FLOOR)
                                    accept = np.random.random() < accept_prob
                                    t_mate_expectation[i] += (raw_score - t_mate_expectation[i]) * MATE_EXPECTATION_LEARNING_RATE
                                    if accept:
                                        best_j = j
                                        break

        if best_j != -1:
            acted = attempt_mating(i, best_j, tx, ty, taro_alive, taro_x, taro_y, t_energies, t_fangs, t_sizes, t_speeds, t_aggros, t_intels, t_visions, t_true_stomach_acidities, t_forestomach_capas, t_intestine_lens, t_cecum_sizes, t_fears, t_ages, t_microbiome, t_max_staminas, t_lung_capas, t_muscle_ratio, t_staminas, t_cooldowns, t_metabolisms, t_fat_ratios, t_fat_reserves, t_keratins, t_keratin_types, t_keratin_complexities, t_nerve_densities, next_taro_slot, t_photo_sensitivity, t_temp_sensitivity, t_condition_sensitivity, t_breeding_phase, t_mate_preference, t_mate_expectation, t_sex, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, t_home_x, t_home_y, t_curiosity)

        for dx in range(-1, 2):
            if acted: break
            for dy in range(-1, 2):
                if acted: break
                nx, ny = gx + dx, gy + dy
                if 0 <= nx < GRID_SIZE and 0 <= ny < GRID_SIZE:

                    # ⚔️ 太郎同士の接触判定（交配は上のフェーズで済んでいるのでここは戦闘のみ）
                    for c in range(t_counts[nx, ny]):
                        j = t_idx[nx, ny, c]
                        if i != j and taro_alive[j] and taro_alive[i] and (taro_x[j] - tx)**2 + (taro_y[j] - ty)**2 < interact_dist_sq:
                            # 同種判定: 形態的距離で判断（行動形質は無視）
                            acted = attempt_combat(i, j, meat_efficiency,
                                                     t_fangs, t_sizes, t_intestine_lens, t_true_stomach_acidities,
                                                     taro_alive, taro_x, taro_y, t_energies, t_aggros,
                                                     t_forestomach_capas, t_cecum_sizes, t_ages, death_stats,
                                                     t_staminas, t_max_staminas, t_muscle_ratio,
                                                     meat_x, meat_y, meat_amount, meat_active, meat_age,
                                                     t_keratins, t_keratin_types, t_keratin_complexities, next_meat_slot,
                                                     t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, death_stats_by_diet)
                            if acted: break
                    if acted: break
                    
                    # 🌿 草を食べる処理（確率バイアス）
                    # 🌟 NEW(要因I続き・種分化対策): PLANT_DEFの毒性・最小可食サイズを消費側に接続。
                    # 従来はgrass_grids（全種合算スカラー）を1種類の「草」として食べていたため、
                    # 個体差を問わず誰でも同じ資源にアクセスでき、専門化する理由がなかった。
                    # 種ごとにサイズ制限・毒耐性を要求することで、単一の万能型では
                    # 食べ尽くせない資源の広がり（進化的分岐の前提条件）を作る。
                    # 🍽️ NEW(デモ): 先天(t_diet_pref_grass)と後天(t_microbiome)を半々でブレンド。
                    # 双子研究の食嗜好遺伝率（野菜0.36〜0.54、肉0.44〜0.78）を参考に、
                    # 先天要因が無視できない比重を持つよう0.5:0.5とした（docs/experiments.md参照）
                    # 🌟 t_diet_pref_grassは3軸シンプレックス（平均1/3）なので3倍して
                    # 「平均的個体は旧仕様と同程度」になるようスケーリングしてからブレンドする
                    herb_bias = calc_eat_bias(t_diet_pref_grass[i], t_microbiome[i])
                    if not acted and np.random.random() < herb_bias + 0.02:
                        for ps in range(MAX_PLANT_SLOTS):
                            pid = plant_slot_types[ny, nx, ps]
                            if pid < 0:
                                continue
                            if plant_slot_amounts[ny, nx, ps] <= 20.0:
                                continue
                            if t_sizes[i] < PLANT_MIN_EDIBLE_SIZE[pid]:
                                continue  # 🌳 体が小さいと硬い木本種は食べられない

                            eat_amount = min(plant_slot_amounts[ny, nx, ps], 20.0)
                            plant_slot_amounts[ny, nx, ps] -= eat_amount
                            if pid == 0 or pid == 1:
                                grass_grids[ny, nx] -= eat_amount
                            else:
                                tree_grids[ny, nx] -= eat_amount

                            # 🧪 毒耐性: 盲腸(解毒器官)と胃酸で毒を無害化。耐性不足分だけ効率が目減りする
                            # （#003の教訓通り、閾値で切らずグラデーションで効かせる）
                            poison_resist   = min(1.0, (actual_cecum * 5.0) + (t_true_stomach_acidities[i] * 0.6))
                            toxin_penalty   = PLANT_TOXICITY[pid] * max(0.0, 1.0 - poison_resist)
                            species_factor  = max(0.0, 1.0 - toxin_penalty)

                            acid_penalty       = calc_acid_penalty(t_true_stomach_acidities[i])
                            base_digestion     = eat_amount * grass_efficiency * acid_penalty * species_factor
                            fermentation_bonus = calc_fermentation_bonus(
                                eat_amount, t_microbiome[i], actual_forestomach, actual_cecum, t_intestine_lens[i]
                            ) * species_factor
                            t_energies[i] += (base_digestion + fermentation_bonus)

                            # 🦠 生物学的根拠: 胃酸が強いと摂取した植物由来の草食菌が胃で殺菌される。
                            # 草食寄り個体(低胃酸)ほど細菌が定着しやすく、肉食個体はほぼ定着しない。
                            acid_survival = (1.0 - t_true_stomach_acidities[i]) ** 2
                            t_microbiome[i] = min(1.0, t_microbiome[i] + eat_amount * 0.01 * acid_survival)
                            acted = True
                            if plant_slot_amounts[ny, nx, ps] <= 0.0:
                                plant_slot_types[ny, nx, ps] = -1
                            break

                    # 🪵 腐朽木を食べる処理（誰でも食べられる低効率・低栄養のセーフティネット）
                    # 🌟 NEW: diet_pref/微生物相に関係なく一律の確率で日和見的に齧る。
                    # fangs・forestomach・cecumに依存しない一律効率のみを持ち、生存はできても
                    # 繁殖には足りないカロリーに留めることで、既存の消化器官特殊化への進化圧は殺さない
                    if not acted and rotten_wood_grids[ny, nx] > 10.0 and np.random.random() < ROTTEN_WOOD_EAT_PROB:
                        eat_amount = min(rotten_wood_grids[ny, nx], ROTTEN_WOOD_MAX_EAT)
                        rotten_wood_grids[ny, nx] -= eat_amount
                        t_energies[i] += eat_amount * ROTTEN_WOOD_EAT_EFFICIENCY

                        # 🦠 腐朽材は微生物相が豊富なため、草(0.01)より高い係数で腸内細菌を獲得する
                        acid_survival = (1.0 - t_true_stomach_acidities[i]) ** 2
                        t_microbiome[i] = min(1.0, t_microbiome[i] + eat_amount * ROTTEN_WOOD_MICROBIOME_BONUS * acid_survival)
                        acted = True

                    # 🍖 地面の肉を食べる処理（🌟 牙の壁を撤廃し、確率バイアス化！）
                    # 🍽️ NEW(デモ): 先天(t_diet_pref_meat)と後天(1-t_microbiome)を半々でブレンド
                    meat_bias = calc_eat_bias(t_diet_pref_meat[i], 1.0 - t_microbiome[i])
                    if not acted and np.random.random() < meat_bias + 0.02:
                        for c in range(m_counts[nx, ny]):
                            idx = m_idx[nx, ny, c]
                            if meat_active[idx] and (meat_x[idx] - tx)**2 + (meat_y[idx] - ty)**2 < eat_dist_sq:
                                eat_amount = min(50.0, meat_amount[idx])
                                meat_amount[idx] -= eat_amount
                                
                                rot_level = min(1.0, meat_age[idx] / 200.0)
                                poison_resist = min(1.0, (actual_cecum * 5.0) + (t_true_stomach_acidities[i] * 0.6))
                                toxicity = rot_level * max(0.0, 1.0 - poison_resist)
                                
                                if toxicity > 0.4:
                                    t_energies[i] -= eat_amount * toxicity * 2.0
                                else:
                                    nutrition_loss = 1.0 - (rot_level * 0.5)
                                    t_energies[i] += eat_amount * meat_efficiency * nutrition_loss
                                
                                # 🦠 生物学的根拠: 肉食により腸内環境が酸性・嫌気性になり草食菌が死滅する
                                t_microbiome[i] = max(0.0, t_microbiome[i] - eat_amount * 0.008)  # 0.005→0.008
                                acted = True
                                if meat_amount[idx] <= 0: meat_active[idx] = False
                                break

                    # 🐟 NEW: 魚を食べる処理（river_gridsに紐づく水辺の資源、#006地理的隔離対策）
                    # 栄養的には陸の肉と同じ扱い（meat_bias・meat_efficiencyをそのまま流用）とし、
                    # #009で一度やった「新しい消化軸の過剰実装」を繰り返さない。歩いて隣接セルから
                    # 獲れる設計なので、川に入る必要はなく（川に入ると別途スタミナが激しく削れる、
                    # update_movement_and_stamina参照）、岸辺からの漁労に相当する
                    if not acted and fish_grids[ny, nx] > FISH_MIN_AMOUNT and np.random.random() < meat_bias + 0.02:
                        eat_amount = min(fish_grids[ny, nx], FISH_MAX_EAT)
                        fish_grids[ny, nx] -= eat_amount
                        t_energies[i] += eat_amount * meat_efficiency
                        t_microbiome[i] = max(0.0, t_microbiome[i] - eat_amount * 0.008)
                        acted = True

# ------------------------------------------
# ⏳ 7. 寿命・腐敗システム
# ------------------------------------------
@njit
def process_life_cycle(taro_x, taro_y, taro_alive, t_energies, t_speeds, t_visions, t_fangs, t_sizes, t_aggros, t_intels, t_true_stomach_acidities, t_forestomach_capas, t_intestine_lens, t_cecum_sizes, meat_x, meat_y, meat_amount, meat_active, t_ages, death_stats, meat_age, t_cooldowns, t_metabolisms, t_keratins, t_nerve_densities, t_fat_ratios, t_fat_reserves, next_meat_slot, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, death_stats_by_diet):
    BASE_LIFESPAN = 4000
    for i in range(len(taro_alive)):
        if not taro_alive[i]: continue
        t_ages[i] += 1

        # 🌟 NEW: クールダウンを毎フレーム減らす
        if t_cooldowns[i] > 0:
            t_cooldowns[i] -= 1

        lifespan = BASE_LIFESPAN * (t_sizes[i] * 0.5 + 0.5)
        if t_ages[i] > lifespan:
            record_death(i, 0, taro_alive, t_ages, death_stats, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, death_stats_by_diet)
            spawn_meat(next_meat_slot, meat_active, meat_x, meat_y, meat_amount, meat_age, taro_x[i], taro_y[i], t_sizes[i] * 100.0)
            continue
        
        # 物理サイズに基づいた維持コスト
        actual_forestomach = min(t_forestomach_capas[i], t_sizes[i] * 0.5)
        actual_cecum = min(t_cecum_sizes[i], t_sizes[i] * 0.5)
        organ_cost = (actual_forestomach * 0.1) + (actual_cecum * 0.08) + (t_intestine_lens[i] * 0.05) + (t_true_stomach_acidities[i] * 0.02)
        
        # 🧬 NEW: 環境適応遺伝子による維持コスト
        # ケラチン維持コスト（量に比例）
        keratin_cost = t_keratins[i] * 0.1 * t_sizes[i]
        # 神経維持コスト（感覚毛）
        nerve_cost = t_nerve_densities[i] * t_keratins[i] * 0.2 * t_sizes[i]
        # 🧠 NEW(#012対策): 脳の維持コスト。t_intelsはcalc.pyのどこにも登場せず、engine.py内でも
        # ステルス移動・恐怖判断の恩恵しか与えないコストゼロの純粋な上位互換になっており、
        # 上限1.0に張り付くまで際限なく暴走選択される原因になっていた。他の環境適応遺伝子
        # （keratin_cost, nerve_cost）と同じ「量に比例した維持コスト」パターンを適用する。
        brain_cost = t_intels[i] * 0.15 * t_sizes[i]
        # 👁️ NEW(要因K対策): 視界の維持コスト。t_visionsはcalc.pyのどこにも登場せず、
        # engine.py内でも索敵範囲の恩恵しか与えないコストゼロの純粋な上位互換になっており、
        # brain_cost導入前のt_intelsと同じ抜け穴だった（マップサイズに対して視界が過大に
        # なりやすい一因、docs/issues.md #006 要因K参照）。同じ「量に比例した維持コスト」
        # パターンを適用する。係数0.015はbrain_cost（intels上限1.0で0.15/size）とオーダーを
        # 合わせた暫定値で、vision=10（初期値）で0.15/size、vision=30（上限）で0.45/size
        vision_cost = t_visions[i] * 0.015 * t_sizes[i]

        # 基礎代謝(metabolisms)が高いと全てにおいて消費が激しいが、ベースコストも上がる
        base_cost = 0.1 + ((t_sizes[i] ** 2) * 0.15) + (t_speeds[i] * 0.05) + organ_cost * 0.5 + keratin_cost + nerve_cost + brain_cost + vision_cost
        metabolism_multiplier = 0.5 + t_metabolisms[i] # 0.5 ~ 1.5 倍
        
        t_energies[i] -= (base_cost * metabolism_multiplier)

        max_energy = 500.0 + t_sizes[i] * 200.0

        # 🦔 NEW(デモ): 脂肪バッファ — t_fat_ratiosを飢餓保険として機能させる
        # これまでt_fat_ratiosは体重コスト(calc_mass)と寒冷耐性(calc_cold_resistance)
        # にしか関与せず、常にコストだけ払って寒冷地以外ではリターンがない死に体
        # 遺伝子だった。飢餓時に脂肪を燃焼してエネルギーへ変換できるようにすることで、
        # 「痩せ型で燃費重視」か「小太りで飢餓に強い」かのトレードオフを成立させる。
        if t_energies[i] <= 0.0 and t_fat_reserves[i] > 0.0:
            fat_burn = min(t_fat_reserves[i], -t_energies[i])
            t_fat_reserves[i] -= fat_burn
            t_energies[i] += fat_burn
        elif t_energies[i] > max_energy * 0.6:
            # 余裕があるときだけ脂肪として備蓄する。上限は fat_ratio × サイズで決まる
            max_fat_reserve = t_fat_ratios[i] * t_sizes[i] * 300.0
            if t_fat_reserves[i] < max_fat_reserve:
                store_amount = min((t_energies[i] - max_energy * 0.6) * 0.3, max_fat_reserve - t_fat_reserves[i])
                t_energies[i] -= store_amount
                t_fat_reserves[i] += store_amount

        if t_energies[i] <= 0:
            record_death(i, 1, taro_alive, t_ages, death_stats, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat, death_stats_by_diet)
            spawn_meat(next_meat_slot, meat_active, meat_x, meat_y, meat_amount, meat_age, taro_x[i], taro_y[i], 10.0)

        t_energies[i] = min(t_energies[i], max_energy)
@njit
def process_meat_decay(meat_amount, meat_active, meat_age):
    """肉の腐敗と消滅"""
    for i in range(len(meat_active)):
        if meat_active[i]:
            meat_age[i] += 1
            meat_amount[i] -= 0.2
            if meat_amount[i] < 1.0: meat_active[i] = False
@njit
def debug_energy_trace(taro_alive, t_energies, t_sizes, t_speeds, t_ages, frame_count, interval=1000):
    """DEBUG: エネルギー収支を定期出力"""
    if frame_count % interval != 0:
        return
    
    alive_idx = np.where(taro_alive)[0]
    if len(alive_idx) == 0:
        print(f"Frame {frame_count}: 全員死亡")
        return
    
    energies = t_energies[alive_idx]
    print(f"Frame {frame_count}:")
    print(f"  生存数: {len(alive_idx)}")
    print("  エネルギー: min=", energies.min(), " max=", energies.max(), " mean=", energies.mean())
# ------------------------------------------
# 📦 8. 通信・描画用データ抽出システム
# ------------------------------------------
@njit
def extract_active_coords(x, y, active_flag, out_buffer):
    idx = 0
    for i in range(len(active_flag)):
        if active_flag[i]:
            out_buffer[idx] = x[i]; out_buffer[idx+1] = y[i]; idx += 2
    return idx

@njit
def extract_taro_render_data(taro_x, taro_y, taro_alive, t_speeds, t_visions, t_fangs, t_sizes, t_true_stomach_acidities, t_intestine_lens, buffer_taro, t_diet_pref_grass, t_diet_pref_bug, t_diet_pref_meat):
    count = 0
    for i in range(MAX_TARO):
        if taro_alive[i]:
            buffer_taro[count * 8 + 0] = taro_x[i]
            buffer_taro[count * 8 + 1] = taro_y[i]
            buffer_taro[count * 8 + 2] = t_true_stomach_acidities[i]
            buffer_taro[count * 8 + 3] = t_sizes[i]
            buffer_taro[count * 8 + 4] = t_speeds[i]
            # 🍽️ NEW: 体色を「何を消化できるか(fangs)」から「実際に何を食べようとするか
            # (diet_pref)」ベースに変更。R=肉食傾向, G=草食傾向, B=虫食傾向の直接マッピング
            buffer_taro[count * 8 + 5] = t_diet_pref_meat[i]
            buffer_taro[count * 8 + 6] = t_diet_pref_grass[i]
            buffer_taro[count * 8 + 7] = t_diet_pref_bug[i]
            count += 1
    return count * 8

@njit
def extract_plant_render_data(tree_grids, grass_grids, rotten_wood_grids, buffer_plants):
    """木・草・腐朽木の3つのデータをフロントエンドに送る"""
    idx = 0
    for r in range(GRID_SIZE):
        for c in range(GRID_SIZE):
            buffer_plants[idx] = tree_grids[r, c]
            buffer_plants[idx+1] = grass_grids[r, c]
            buffer_plants[idx+2] = rotten_wood_grids[r, c]
            idx += 3
    return idx