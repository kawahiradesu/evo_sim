from pytest import approx
from src.calc import calc_mass, calc_grass_efficiency,calc_fermentation_bonus,calc_cold_resistance,calc_armor_value,calc_reproductive_compatibility,calc_morpho_distance,calc_habitat_discomfort,calc_normalized_tree_density,calc_desiccation_damage,calc_mating_eligible,calc_crossover_probability,calc_seasonal_favorability,calc_mate_acceptance_probability,calc_rotten_wood_decay_rate
from src.config import *
"""calc_massのテスト"""
#To Do:approxについて調べる(済み)
def test_calc_mass_baseline():
    expect = 1.55
    assert calc_mass(1, 1, 1, 0, 0, 1) == approx(expect, rel=1e-4)

def test_comparison_size():
    assert calc_mass(1, 1, 1, 0, 0, 1) <= calc_mass(2, 1, 1, 0, 0, 1)

def test_comparison_fat():
    assert calc_mass(1, 0.1, 1, 0, 0, 1) <= calc_mass(1, 0.9, 1, 0, 0, 1)

def test_comparison_skin():
    assert calc_mass(1, 0.1, 0.8, 0, 0, 0.3) <= calc_mass(1, 0.1, 0.8, 1, 0, 0.3)

def test_base():
    assert 1.0 <= calc_mass(1, 0.1, 0.15, 0.5, 0.15, 0.3) <= 1.5

"""calc_grass_efficiencyのテスト"""

def test_fungs_effect():
    assert calc_grass_efficiency(0.5,0.5,0.5,0.1) >= calc_grass_efficiency(0.5,0.5,0.5,0.9)

def test_organ_effect():
    assert calc_grass_efficiency(0.8,0.5,0.5,0.5) >= calc_grass_efficiency(0.1,0.5,0.5,0.5)
    assert calc_grass_efficiency(0.5,0.8,0.5,0.5) >= calc_grass_efficiency(0.5,0.1,0.5,0.5)
    assert calc_grass_efficiency(0.5,0.5,0.8,0.5) >= calc_grass_efficiency(0.5,0.5,0.1,0.5)

def test_lowest_value():
    assert calc_grass_efficiency(0.0,0.0,0.0,0.0) >= 0.0
    assert calc_grass_efficiency(0.0,0.0,0.0,0.9) >= 0.0

"""calc_fermentation_bonusのテスト"""
def test_fermentation_scales_with_organ():
    assert calc_fermentation_bonus(0.5,0.5,0.8,0.5,0.0) >= calc_fermentation_bonus(0.5,0.5,0.1,0.5,0.0)
def test_fermentation_scales_with_microbiome(): 
    assert calc_fermentation_bonus(0.5,0.9,0.5,0.5,0.0) >= calc_fermentation_bonus(0.5,0.1,0.5,0.5,0.0)
def test_fermentation_requires_organ():   
    assert calc_fermentation_bonus(0.5,0.5,0.0,0.0,0.0) == 0.0
    assert calc_fermentation_bonus(0.5,0.9,0.0,0.,0.0) == 0.0
# 臓器なし・腸ありでも微量の発酵が起きる
def test_fermentation_intestine_fallback():
    assert calc_fermentation_bonus(20.0, 0.9, 0.0, 0.0, 0.5) > 0.0

"""calc_cold_resistanceのテスト"""
def test_fat_cold_resistance():
    assert calc_cold_resistance(0.9,0.5,0.5,0.5) >= calc_cold_resistance(0.1,0.5,0.5,0.5)
def test_hair_cold_resistance():
    assert calc_cold_resistance(0.5, 0.8, 0.0, 0.0) >= calc_cold_resistance(0.5, 0.8, 0.0, 0.9)
def test_fether_cold_resistance():
    assert calc_cold_resistance(0.5,0.8,1.0,1.0) >= calc_cold_resistance(0.5,0.8,1.0,0.0)
def test_Adaptation_value():
    assert 0.0 <= calc_cold_resistance(1.0,1.0,1.0,1.0) <= 1.0

"""calc_armor_valueのテスト"""
def test_armor_amunt_keratin():
    assert calc_armor_value(0.9,0.5,0.5,0.5) >= calc_armor_value(0.1,0.5,0.5,0.5)

def test_armor_keratin_type():
    assert calc_armor_value(0.5,1.0,0.0,0.5) >= calc_armor_value(0.5,0.0,0.0,0.5)

def test_armor_size():
    assert calc_armor_value(0.5,0.5,0.5,2.0) >= calc_armor_value(0.5,0.5,0.5,0.5)

def test_armor_complexity():
    assert calc_armor_value(0.5,1.0,0.0,0.5) >= calc_armor_value(0.5,1.0,0.9,0.5)

"""calc_reproductive_compatibility() と calc_morpho_distance()のテスト"""
# 引数の並び: sizes(i,j), acidities(i,j), intestine(i,j), forestomach(i,j),
#            fangs(i,j), speeds(i,j), aggros(i,j), intels(i,j)

def test_identical_individuals_are_compatible():
    assert calc_reproductive_compatibility(
        1.0, 1.0,
        0.5, 0.5,
        0.5, 0.5,
        0.5, 0.5,
        0.5, 0.5,
        2.0, 2.0,
        0.5, 0.5,
        0.5, 0.5,
    ) == True

def test_two_incompatible_traits_still_compatible():
    # 消化系2項目が閾値(0.6)超でも、不一致が3個未満なら交配可能
    assert calc_reproductive_compatibility(
        1.0, 1.0,
        0.0, 1.0,   # acidities: 不一致1
        0.0, 1.0,   # intestine: 不一致2
        0.5, 0.5,
        0.5, 0.5,
        2.0, 2.0,
        0.5, 0.5,
        0.5, 0.5,
    ) == True

def test_three_incompatible_traits_becomes_incompatible():
    # 消化系3項目が閾値(0.6)超で不一致3個 → 交配不可
    assert calc_reproductive_compatibility(
        1.0, 1.0,
        0.0, 1.0,   # acidities: 不一致1
        0.0, 1.0,   # intestine: 不一致2
        0.0, 1.0,   # forestomach: 不一致3
        0.5, 0.5,
        2.0, 2.0,
        0.5, 0.5,
        0.5, 0.5,
    ) == False

def test_behavioral_traits_have_looser_threshold():
    # aggros/intelsが最大まで離れていても閾値0.8のため不一致2個止まり→交配可能
    # (行動形質の違いは生殖隔離にならない、という設計意図の確認)
    assert calc_reproductive_compatibility(
        1.0, 1.0,
        0.5, 0.5,
        0.5, 0.5,
        0.5, 0.5,
        0.5, 0.5,
        2.0, 2.0,
        0.0, 1.0,   # aggros: 不一致1
        0.0, 1.0,   # intels: 不一致2
    ) == True

def test_extreme_size_difference_is_incompatible_trait():
    # 体重比(size^3の比)が4倍を超えると物理的制約として不一致にカウントされる
    assert calc_reproductive_compatibility(
        1.0, 2.0,   # sizes: mass比 = 2^3 = 8倍 > 4.0 → 不一致1
        0.0, 1.0,   # acidities: 不一致2
        0.0, 1.0,   # intestine: 不一致3
        0.5, 0.5,
        0.5, 0.5,
        2.0, 2.0,
        0.5, 0.5,
        0.5, 0.5,
    ) == False

def test_same_morpho():
    assert  calc_morpho_distance(
    0.5, 0.5, 0.5, 0.5,
    0.5, 0.5, 0.5, 0.5
) == 0.0

"""calc_normalized_tree_density() と calc_habitat_discomfort()のテスト（生息地選好デモ）"""

def test_normalized_tree_density_range():
    assert calc_normalized_tree_density(0.0) == 0.0
    assert 0.0 < calc_normalized_tree_density(300.0) < 1.0
    assert calc_normalized_tree_density(300.0) == approx(0.5, rel=1e-4)

def test_fast_individual_prefers_open_land():
    # 俊足(speed高)・低知性は開けた場所(tree_density低)が快適
    open_discomfort   = calc_habitat_discomfort(1.0, 0.0, 0.5, 0.0, 0.5)
    forest_discomfort = calc_habitat_discomfort(1.0, 0.0, 0.5, 1.0, 0.5)
    assert open_discomfort <= forest_discomfort

def test_smart_individual_prefers_forest():
    # 低速・高知性は森(tree_density高)が快適
    forest_discomfort = calc_habitat_discomfort(0.0, 1.0, 0.5, 1.0, 0.5)
    open_discomfort    = calc_habitat_discomfort(0.0, 1.0, 0.5, 0.0, 0.5)
    assert forest_discomfort <= open_discomfort

def test_low_keratin_prefers_moist_habitat():
    # ケラチンが薄い(乾燥に弱い)個体は湿地(moisture高)が快適
    moist_discomfort = calc_habitat_discomfort(0.5, 0.5, 0.0, 0.5, 1.0)
    dry_discomfort    = calc_habitat_discomfort(0.5, 0.5, 0.0, 0.5, 0.0)
    assert moist_discomfort <= dry_discomfort

def test_high_keratin_prefers_dry_habitat():
    # ケラチンが厚い(乾燥に強い)個体は乾燥地(moisture低)が快適
    dry_discomfort   = calc_habitat_discomfort(0.5, 0.5, 1.0, 0.5, 0.0)
    moist_discomfort = calc_habitat_discomfort(0.5, 0.5, 1.0, 0.5, 1.0)
    assert dry_discomfort <= moist_discomfort

def test_discomfort_range():
    assert 0.0 <= calc_habitat_discomfort(1.0, 0.0, 1.0, 0.0, 1.0) <= 1.0
    assert 0.0 <= calc_habitat_discomfort(0.0, 1.0, 0.0, 1.0, 0.0) <= 1.0

"""calc_desiccation_damage()のテスト（乾燥ダメージ）"""

def test_no_damage_when_wet_enough():
    # 閾値以上の水分があればケラチンに関係なくダメージなし
    assert calc_desiccation_damage(0.6, 0.0, 0.5) == 0.0
    assert calc_desiccation_damage(1.0, 0.0, 0.5) == 0.0

def test_low_keratin_takes_more_desiccation_damage():
    # 同じ乾燥度でもケラチンが薄いほどダメージが大きい
    low_keratin_damage  = calc_desiccation_damage(0.0, 0.0, 0.5)
    high_keratin_damage = calc_desiccation_damage(0.0, 1.0, 0.5)
    assert low_keratin_damage > high_keratin_damage
    assert high_keratin_damage == approx(0.0, abs=1e-6)

def test_desiccation_scales_with_dryness():
    # 水分が少ないほどダメージが大きい
    mild_dry   = calc_desiccation_damage(0.4, 0.0, 0.5)
    severe_dry = calc_desiccation_damage(0.0, 0.0, 0.5)
    assert severe_dry > mild_dry

def test_desiccation_damage_never_negative():
    assert calc_desiccation_damage(1.0, 1.0, 0.5) >= 0.0
    assert calc_desiccation_damage(0.0, 0.0, 0.5) >= 0.0

"""calc_mating_eligible()のテスト（交配可否の安価な事前判定）"""

def test_mating_eligible_when_all_conditions_met():
    assert calc_mating_eligible(300, 1.0, 0, 500.0, 300, 1.0, 0, 500.0) == True

def test_not_eligible_when_immature():
    assert calc_mating_eligible(10, 1.0, 0, 500.0, 300, 1.0, 0, 500.0) == False

def test_not_eligible_during_cooldown():
    assert calc_mating_eligible(300, 1.0, 5, 500.0, 300, 1.0, 0, 500.0) == False

def test_not_eligible_when_energy_insufficient():
    assert calc_mating_eligible(300, 1.0, 0, 10.0, 300, 1.0, 0, 500.0) == False

"""calc_crossover_probability()のテスト（連鎖モデル・スーパージーン）"""

def test_zero_distance_means_no_crossover():
    assert calc_crossover_probability(0.0, 2.0) == approx(0.0, abs=1e-6)

def test_large_distance_approaches_independent_assortment():
    # 十分遠いと組換え確率は0.5(独立)に漸近する
    assert calc_crossover_probability(100.0, 2.0) == approx(0.5, abs=1e-6)

def test_crossover_probability_increases_with_distance():
    near = calc_crossover_probability(1.0, 2.0)
    mid  = calc_crossover_probability(3.0, 2.0)
    far  = calc_crossover_probability(10.0, 2.0)
    assert near < mid < far

def test_crossover_probability_range():
    for d in [0.0, 1.0, 5.0, 50.0]:
        p = calc_crossover_probability(d, 2.0)
        assert 0.0 <= p <= 0.5

def test_larger_sigma_strengthens_linkage_at_same_distance():
    # sigmaが大きいほど連鎖の減衰が緩やかになり、同じ距離でも連鎖が強く(組換え確率が低く)なる
    loose_linkage = calc_crossover_probability(1.0, 1.0)
    tight_linkage = calc_crossover_probability(1.0, 5.0)
    assert tight_linkage < loose_linkage

"""calc_seasonal_favorability()のテスト（アロクロニック隔離・繁殖位相）"""

def test_same_phase_is_fully_favorable():
    assert calc_seasonal_favorability(0.3, 0.3) == approx(1.0, abs=1e-6)

def test_opposite_phase_is_fully_unfavorable():
    # 半年(0.5)ずれると円環距離が最大になり好季節度は0
    assert calc_seasonal_favorability(0.0, 0.5) == approx(0.0, abs=1e-6)

def test_wraparound_near_year_boundary():
    # 0.95と0.05は円環距離0.1しか離れていない（単純な差0.9ではない）
    assert calc_seasonal_favorability(0.95, 0.05) == approx(0.8, abs=1e-6)

def test_seasonal_favorability_symmetric():
    a = calc_seasonal_favorability(0.2, 0.7)
    b = calc_seasonal_favorability(0.7, 0.2)
    assert a == approx(b, abs=1e-6)

def test_seasonal_favorability_range():
    for phase in [0.0, 0.1, 0.5, 0.9, 1.0]:
        for breeding_phase in [0.0, 0.3, 0.6, 1.0]:
            v = calc_seasonal_favorability(phase, breeding_phase)
            assert 0.0 <= v <= 1.0

"""calc_mate_acceptance_probability()のテスト（性選択の相場観キャリブレーション）"""

def test_at_expectation_is_roughly_even():
    # 相場観ちょうど(relative=0)ならシグモイドは0.5、フロアで少し底上げされる
    p = calc_mate_acceptance_probability(0.5, 0.5, 0.15, 0.05)
    assert p == approx(0.525, abs=1e-6)

def test_above_expectation_is_more_accepted_than_below():
    above = calc_mate_acceptance_probability(0.8, 0.5, 0.15, 0.05)
    below = calc_mate_acceptance_probability(0.2, 0.5, 0.15, 0.05)
    assert above > below

def test_floor_prevents_zero_probability_even_for_extreme_mismatch():
    # 相場観から極端に離れていても、フロアにより確率は0にならない
    p = calc_mate_acceptance_probability(0.0, 1.0, 0.15, 0.05)
    assert p > 0.0
    assert p == approx(0.05, abs=1e-2)

def test_higher_floor_raises_worst_case_probability():
    low_floor  = calc_mate_acceptance_probability(0.0, 1.0, 0.15, 0.05)
    high_floor = calc_mate_acceptance_probability(0.0, 1.0, 0.15, 0.2)
    assert high_floor > low_floor

def test_acceptance_probability_range():
    for raw in [0.0, 0.3, 0.5, 0.8, 1.0]:
        for exp in [0.0, 0.3, 0.5, 0.8, 1.0]:
            p = calc_mate_acceptance_probability(raw, exp, 0.15, 0.05)
            assert 0.0 <= p <= 1.0

"""calc_rotten_wood_decay_rate()のテスト（腐朽木ゾーン）"""

def test_dry_cold_still_decays_some():
    # 乾燥・極寒でもBASE_DECAY分だけは常に分解が進む（完全に朽ちない場所は作らない）
    d = calc_rotten_wood_decay_rate(0.0, 0.0)
    assert d > 0.0

def test_wet_and_hot_decays_faster_than_dry_and_cold():
    wet_hot  = calc_rotten_wood_decay_rate(1.0, 30.0)
    dry_cold = calc_rotten_wood_decay_rate(0.0, 0.0)
    assert wet_hot > dry_cold

def test_moisture_increases_decay_rate():
    dry = calc_rotten_wood_decay_rate(0.0, 15.0)
    wet = calc_rotten_wood_decay_rate(1.0, 15.0)
    assert wet > dry

def test_temperature_increases_decay_rate():
    cold = calc_rotten_wood_decay_rate(0.5, 0.0)
    hot  = calc_rotten_wood_decay_rate(0.5, 30.0)
    assert hot > cold

def test_negative_temperature_does_not_reduce_decay_below_base():
    # 氷点下でも分解速度がマイナスになったりBASE_DECAYを割り込んだりしない
    d = calc_rotten_wood_decay_rate(0.5, -20.0)
    assert d >= 0.0

def test_decay_rate_range():
    for moisture in [0.0, 0.3, 0.6, 1.0]:
        for temp in [-10.0, 0.0, 15.0, 30.0]:
            d = calc_rotten_wood_decay_rate(moisture, temp)
            assert 0.0 <= d <= 1.0