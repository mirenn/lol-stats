from __future__ import annotations

import math

from pathlib import Path

from toplane_sim import (
    BASE_OBS_DIM,
    CHAMPION_SLOT_ID,
    DEFAULT_CHAMPION_STATS,
    DEFAULT_DECISION_DT,
    DEFAULT_FRAME_STACK,
    MAX_CHAMPION_SLOTS,
    NUM_ACTIONS,
    OBS_DIM,
    SIM_VERSION,
    Action,
    OpponentPoolPolicy,
    RUNE_PRESETS,
    RuneConfig,
    ScriptedPolicy,
    TopLaneMatchupEnv,
    TopLaneSimEngine,
    evaluate_policy,
    generate_matchup_playbook,
    lol_stat_at_level,
    record_episode_replay,
    render_replay_3d_html,
    render_replay_html,
)
from toplane_sim.champions import parse_ddragon_champion_stats
from toplane_sim.mechanics import (
    BLUE_TURRET_POS,
    RED_TURRET_POS,
    TOP_BUSHES,
    MinionEntity,
    bush_index,
    dist_2d,
)


def test_lol_stat_growth_formula() -> None:
    assert lol_stat_at_level(690.0, 98.0, 1) == 690.0
    lv6 = lol_stat_at_level(690.0, 98.0, 6)
    lv18 = lol_stat_at_level(690.0, 98.0, 18)
    assert 1050.0 < lv6 < 1150.0
    assert math.isclose(lv18, 690.0 + 98.0 * 17.0, rel_tol=1e-6)

    assert DEFAULT_CHAMPION_STATS["Garen"].ad_per_level > 0.0
    assert DEFAULT_CHAMPION_STATS["Ambessa"].ad_per_level > 0.0

    parsed_zero_ad = parse_ddragon_champion_stats(
        "Ambessa",
        {
            "key": "799",
            "partype": "Energy",
            "stats": {
                "hp": 630,
                "hpperlevel": 110,
                "mp": 200,
                "movespeed": 335,
                "armor": 35,
                "armorperlevel": 4.9,
                "spellblock": 32,
                "spellblockperlevel": 2.05,
                "attackrange": 125,
                "hpregen": 8.5,
                "hpregenperlevel": 0.75,
                "attackdamage": 63,
                "attackdamageperlevel": 0,
                "attackspeedperlevel": 2.5,
                "attackspeed": 0.625,
            },
        },
    )
    assert parsed_zero_ad.ad_per_level == DEFAULT_CHAMPION_STATS["Ambessa"].ad_per_level


def test_wave_spawning_and_level_progression() -> None:
    eng = TopLaneSimEngine(seed=7)
    # Wave 1 spawns at t=65s (6 blue + 6 red = 12)
    while eng.t < 70.0:
        eng.step(Action.HOLD_SPACE, Action.HOLD_SPACE)
    assert len(eng.minions) == 12
    assert eng.wave_index == 1

    # Advance past wave 3 (t=125s -> cannon wave)
    while eng.wave_index < 3:
        eng.step(Action.LAST_HIT, Action.LAST_HIT)
    assert any(m.kind == "cannon" for m in eng.minions)

    # Run full episode and check XP/level growth reaches >= Lv6
    while eng.t < 500.0:
        eng.step(Action.LAST_HIT, Action.LAST_HIT)
    assert eng.champs[0].level >= 6
    assert eng.champs[0].r_rank >= 1

    rec_blue = eng.export_timeline_record(side=0)
    rec_red = eng.export_timeline_record(side=1)
    assert rec_blue["gold_diff_14"] == -rec_red["gold_diff_14"]
    assert rec_blue["cs_diff_14"] == -rec_red["cs_diff_14"]
    assert rec_blue["xp_diff_14"] == -rec_red["xp_diff_14"]


def test_minion_aggro_and_turret_priority_and_plates() -> None:
    eng = TopLaneSimEngine(seed=11)
    eng.champs[0].pos = 0.50
    eng.champs[1].pos = 0.51
    enemy_m = MinionEntity(
        uid=999,
        side=1,
        kind="melee",
        pos=0.52,
        hp=400.0,
        max_hp=400.0,
        ad=12.0,
        attack_range=0.02,
        gold_value=21,
        xp_value=60,
    )
    eng.minions.append(enemy_m)
    # Non-targeted AoE/skillshot damage does NOT draw minion aggro
    eng._deal_damage_to_champ(0, eng.champs[1], 50.0)
    assert enemy_m.aggro_target == "minion"
    assert enemy_m.aggro_timer == 0.0
    # Basic attacks draw nearby enemy minion aggro
    eng._deal_damage_to_champ(0, eng.champs[1], 50.0, is_aa=True)
    assert enemy_m.aggro_target == "champ"
    assert enemy_m.aggro_timer > 0.0

    # Turret priority: champion attacking enemy champion under enemy turret takes turret fire even with allied minions present
    eng.champs[0].pos = RED_TURRET_POS - 0.02
    eng.champs[1].pos = RED_TURRET_POS - 0.01
    ally_cannon = MinionEntity(
        uid=1000,
        side=0,
        kind="cannon",
        pos=RED_TURRET_POS - 0.02,
        hp=900.0,
        max_hp=900.0,
        ad=40.0,
        attack_range=0.03,
        gold_value=60,
        xp_value=93,
    )
    eng.minions = [ally_cannon]
    hp_before = eng.champs[0].hp
    eng._deal_damage_to_champ(0, eng.champs[1], 40.0)
    eng._step_minions_and_turrets(0.5)
    assert eng.champs[0].hp < hp_before

    # Turret plate gold check (125g per 1000 post-mitigation HP)
    eng.t = 320.0
    gold_before = eng.champs[0].total_gold
    eng._damage_turret(eng.turrets[1], 1500.0, eng.champs[0])
    assert eng.turrets[1].plates_remaining == 4
    assert eng.champs[0].plates_taken == 1
    assert eng.champs[0].total_gold == gold_before + 125.0


def test_garen_and_ambessa_kit_mechanics() -> None:
    eng = TopLaneSimEngine(seed=21)
    garen = eng.champs[0]
    ambessa = eng.champs[1]
    garen.pos = 0.50
    ambessa.pos = 0.515

    # obs[46] tracks Garen OOC passive and Ambessa empowered AA
    assert eng.get_observation(0)[46] == 1.0  # Garen starts OOC >= 8s
    assert eng.get_observation(1)[46] == 0.0  # Ambessa has no empowered AA yet

    # Ambessa W counter-shield slams back when hit by Garen Q
    ambessa.w_rank = 1
    ambessa.resource = 200.0
    eng._cast_w(ambessa)
    assert ambessa.w_counter_ready is True
    assert eng.get_observation(1)[46] == 1.0  # Casting W grants Ambessa empowered AA
    garen_hp_before = garen.hp
    eng._cast_q(garen, ambessa)
    assert garen.garen_q_buff_rem > 0.0
    eng._perform_aa(garen, ambessa, None, 0.4)
    assert garen.garen_q_buff_rem == 0.0
    assert ambessa.silence_rem > 0.0
    assert ambessa.w_counter_ready is False
    assert garen.hp < garen_hp_before  # counter slam hit Garen
    assert eng.get_observation(0)[46] == 0.0  # Taking damage reset Garen OOC timer

    # Garen R deals missing-HP true damage execute
    eng._grant_xp(garen, 2500)
    assert garen.r_rank >= 1
    ambessa.hp = 180.0
    eng._cast_r(garen, ambessa)
    assert ambessa.is_dead
    assert garen.kills == 1


def test_recall_interruption_shop_and_teleport() -> None:
    eng = TopLaneSimEngine(seed=31)
    garen = eng.champs[0]
    garen.current_gold = 1250.0
    garen.pos = BLUE_TURRET_POS

    # Start recall, then interrupt via damage
    eng.step(Action.RECALL, Action.HOLD_SPACE)
    assert garen.recall_channel > 0.0
    eng._deal_damage_to_champ(1, garen, 30.0)
    assert garen.recall_channel == 0.0

    # Complete uninterrupted 8s recall -> heals & buys Plated Steelcaps or Boots+Armor
    t_start = eng.t
    while eng.t < t_start + 9.0:
        eng.step(Action.RECALL, Action.HOLD_SPACE)
    assert garen.at_fountain()
    assert len(garen.recalls) == 1
    assert garen.item_gold_spent > 450

    # Teleport back to own outer turret (4s channel)
    t_tp = eng.t
    while eng.t < t_tp + 5.0:
        eng.step(Action.TELEPORT_LANE, Action.HOLD_SPACE)
    assert abs(garen.pos - BLUE_TURRET_POS) < 0.05


def test_env_observations_masks_determinism_and_rollout() -> None:
    env1 = TopLaneMatchupEnv(seed=55)
    env2 = TopLaneMatchupEnv(seed=55)
    obs1, _ = env1.reset(seed=55)
    obs2, _ = env2.reset(seed=55)

    assert len(obs1) == OBS_DIM
    assert all(math.isfinite(float(x)) for x in obs1)
    assert list(obs1) == list(obs2)

    mask = env1.action_masks()
    assert len(mask) == NUM_ACTIONS
    assert any(bool(m) for m in mask)

    env_cal = TopLaneMatchupEnv(
        calibration_weights={
            "recommended_starting_item": 1055,
            "recommended_first_max": "Q",
            "median_win_first_recall_sec": 300.0,
        },
        seed=55,
    )
    assert env_cal.engine.champs[0].starting_item == 1055
    assert env_cal.engine.champs[0].skill_order[4] == "Q"

    res = evaluate_policy(
        lambda s: TopLaneSimEngine(seed=s),
        ScriptedPolicy("Garen", profile="standard", seed=1),
        ScriptedPolicy("Ambessa", profile="standard", seed=2),
        n_episodes=3,
        agent_side=0,
        base_seed=100,
    )
    assert res["episodes"] == 3
    rec = res["records"][0]
    assert "gold_diff_14" in rec
    assert 6 <= len(rec["frames"]) <= 14
    assert rec["frames"][0]["minute"] == 1


def test_no_fountain_softlock_and_minion_plate_credit() -> None:
    # 1. Fountain soft-lock regression: Ambessa at Red fountain with 400g and cheapest remaining item costing 700g
    eng = TopLaneSimEngine(seed=77)
    ambessa = eng.champs[1]
    ambessa.pos = 0.96
    ambessa.items = [1055, 1036, 1001]
    ambessa.current_gold = 400.0  # Next affordable upgrade (3133) costs 700g; 3047 costs 900g
    mask = eng.get_action_mask(1)
    assert mask[Action.RECALL] is False

    pol = ScriptedPolicy("Ambessa", profile="standard", seed=1)
    act = pol(eng.get_observation(1), mask, eng, 1)
    assert act != Action.RECALL

    # 1b. Base-exit sawtooth regression: Garen just outside fountain (pos=0.12) with 1000g
    # and cheapest remaining item (Stridebreaker 6631) costing 2200g must NOT recall
    garen = eng.champs[0]
    garen.pos = 0.12
    garen.items = [1054, 3047, 3076, 3044]
    garen.current_gold = 1000.0
    pol_g = ScriptedPolicy("Garen", profile="standard", seed=2)
    act_g = pol_g(eng.get_observation(0), eng.get_action_mask(0), eng, 0)
    assert act_g != Action.RECALL

    # 1c. In-lane Recall spam regression: full-HP champion with no affordable item cannot spam empty recall
    eng_rec = TopLaneSimEngine(seed=80)
    garen_rec = eng_rec.champs[0]
    garen_rec.pos = 0.48
    garen_rec.hp = garen_rec.max_hp
    garen_rec.current_gold = 50.0  # cheapest remaining item (Boots) costs 300g
    assert eng_rec.get_action_mask(0)[Action.RECALL] is False

    # 1d. AFK turret-hug RETREAT regression: behind own T1 (pos=0.75, s_self=0.25) is never allowed to RETREAT;
    # in lane (pos=0.60, s_self=0.40) allows RETREAT only when injured or closely threatened while under 85% HP
    amb_afk = eng_rec.champs[1]
    amb_afk.pos = 0.75
    amb_afk.hp = amb_afk.max_hp
    amb_afk.attacked_enemy_champ_timer = 0.0
    garen_rec.pos = 0.65
    assert eng_rec.get_action_mask(1)[Action.RETREAT] is False

    amb_afk.pos = 0.60
    garen_rec.pos = 0.40
    assert eng_rec.get_action_mask(1)[Action.RETREAT] is False
    amb_afk.hp = amb_afk.max_hp * 0.60
    assert eng_rec.get_action_mask(1)[Action.RETREAT] is True
    amb_afk.hp = amb_afk.max_hp * 0.80
    garen_rec.pos = 0.52
    assert eng_rec.get_action_mask(1)[Action.RETREAT] is True

    # 2. Pre-5:00 Fortification halves damage vs post-5:00
    eng_fort = TopLaneSimEngine(seed=78)
    eng_fort.t = 200.0
    hp_start = eng_fort.turrets[1].hp
    eng_fort._damage_turret(eng_fort.turrets[1], 500.0, None)
    dmg_pre5 = hp_start - eng_fort.turrets[1].hp

    eng_fort.t = 320.0
    hp_mid = eng_fort.turrets[1].hp
    eng_fort._damage_turret(eng_fort.turrets[1], 500.0, None)
    dmg_post5 = hp_mid - eng_fort.turrets[1].hp
    assert math.isclose(dmg_post5, dmg_pre5 * 2.0, rel_tol=1e-6)

    # 3. Allied minion breaking plate credits nearby champion within 0.12
    eng_plate = TopLaneSimEngine(seed=79)
    eng_plate.t = 320.0
    garen = eng_plate.champs[0]
    garen.pos = RED_TURRET_POS - 0.05
    gold_before = garen.total_gold
    eng_plate._damage_turret(eng_plate.turrets[1], 1500.0, None)
    assert garen.plates_taken == 1
    assert garen.total_gold == gold_before + 125.0


def test_ambessa_q2_passive_dash_and_opponent_pool() -> None:
    eng = TopLaneSimEngine(seed=88)
    garen = eng.champs[0]
    ambessa = eng.champs[1]
    garen.pos = 0.50
    ambessa.pos = 0.52
    ambessa.q_rank = 1
    ambessa.resource = 80.0

    # Q1 opens q2_window, costs 70 energy (10 left), sets short 1.0s recast CD
    eng._cast_q(ambessa, garen)
    assert ambessa.ambessa_q2_window == 3.5
    assert ambessa.resource == 10.0
    assert ambessa.q_cd == 1.0

    # After 1.0s, Q2 is allowed in action mask even with only 10 energy!
    ambessa.q_cd = 0.0
    assert eng.get_action_mask(1)[Action.TRADE_Q] is True

    # Garen spinning E triggers Ambessa backward kite dash on Q2 cast (Red forward = -1, backward = +pos)
    garen.e_spin_rem = 2.5
    pos_before_q2 = ambessa.pos
    eng._cast_q(ambessa, garen)
    assert ambessa.ambessa_q2_window == 0.0
    assert ambessa.q_cd > 5.0
    assert ambessa.pos > pos_before_q2

    # OpponentPoolPolicy samples deterministically across episode resets
    calls: list[int] = []

    def _p0(obs, mask, e, side):
        calls.append(0)
        return Action.HOLD_SPACE

    def _p1(obs, mask, e, side):
        calls.append(1)
        return Action.LAST_HIT

    pool = OpponentPoolPolicy([_p0, _p1], weights=[0.5, 0.5], seed=7)
    for ep in range(8):
        eng.reset(seed=88 + ep)
        pool(eng.get_observation(1), eng.get_action_mask(1), eng, 1)
        eng.step(Action.HOLD_SPACE, Action.HOLD_SPACE)
    assert set(calls) == {0, 1}


def test_replay_recording_and_html_export(tmp_path: Path) -> None:
    # Headless default must not accumulate replay frames
    headless_eng = TopLaneSimEngine(seed=10)
    headless_eng.step(Action.HOLD_SPACE, Action.HOLD_SPACE)
    assert headless_eng.replay_frames == []

    # Replay recording emits frames + events and renders standalone HTML
    rec_eng = TopLaneSimEngine(seed=10)
    replay_data = record_episode_replay(
        rec_eng,
        ScriptedPolicy("Garen", profile="standard", seed=1),
        ScriptedPolicy("Ambessa", profile="standard", seed=2),
        seed=10,
    )
    assert len(replay_data["frames"]) > 100
    assert "champs" in replay_data["frames"][0]
    assert "minions" in replay_data["frames"][0]

    out_html = tmp_path / "replay.html"
    render_replay_html(replay_data, out_html, title="Test Replay")
    content = out_html.read_text(encoding="utf-8")
    assert "Test Replay" in content
    assert "<canvas id=\"laneCanvas\"" in content
    assert "\"Garen\"" in content and "\"Ambessa\"" in content


def test_2d_bush_aggro_drop_and_3d_replay(tmp_path: Path) -> None:
    assert SIM_VERSION == "v3"
    assert BASE_OBS_DIM == 88 + MAX_CHAMPION_SLOTS == 104
    assert OBS_DIM == BASE_OBS_DIM * DEFAULT_FRAME_STACK == 208
    assert NUM_ACTIONS == 19
    assert Action.BUSH_STEP == 11
    assert Action.POKE_AA == 12
    assert Action.SIDESTEP == 13
    assert Action.WARD_BUSH == 14
    assert Action.SHOP_OFFENSE == 15
    assert Action.SHOP_ARMOR == 16
    assert Action.SHOP_MR == 17
    assert Action.SHOP_ANTIHEAL == 18
    assert len(TOP_BUSHES) == 3

    assert math.isclose(dist_2d(0.4, 0.0, 0.5, 0.0), 0.1, rel_tol=1e-6)
    assert bush_index(0.50, -0.75) == 1
    assert bush_index(0.50, 0.0) == -1

    # Uncontested bush drops enemy minion aggro onto champ
    eng = TopLaneSimEngine(record_replay=True, seed=99)
    garen = eng.champs[0]
    ambessa = eng.champs[1]
    garen.pos = 0.50
    garen.lat = -0.78
    garen.attacked_enemy_champ_timer = 0.5
    ambessa.pos = 0.52
    ambessa.lat = 0.0
    enemy_m = MinionEntity(
        uid=5001,
        side=1,
        kind="melee",
        pos=0.51,
        lat=0.0,
        hp=400.0,
        max_hp=400.0,
        ad=12.0,
        attack_range=0.018,
        gold_value=21,
        xp_value=60,
        aggro_target="champ",
        aggro_timer=2.5,
    )
    eng.minions = [enemy_m]
    eng._step_minions_and_turrets(0.5)
    assert garen.in_bush is True
    assert enemy_m.aggro_target == "minion"
    assert any(ev.get("type") == "bush_aggro_drop" for ev in eng._pending_events)

    # Contested same bush does NOT drop minion aggro
    ambessa.pos = 0.51
    ambessa.lat = -0.78
    enemy_m.aggro_target = "champ"
    enemy_m.aggro_timer = 2.5
    eng._step_minions_and_turrets(0.5)
    assert enemy_m.aggro_target == "champ"

    # BUSH_STEP moves lane champ into top bush
    eng2 = TopLaneSimEngine(seed=100)
    eng2.champs[0].pos = 0.50
    eng2.champs[0].lat = 0.0
    while eng2.t < 63.0:
        eng2.step(Action.BUSH_STEP, Action.HOLD_SPACE)
    assert eng2.champs[0].lat < -0.58
    assert eng2.champs[0].in_bush is True

    # 3D Replay rendering includes 2D frame fields, Three.js, GLTFLoader, and .glb UI
    rec_eng = TopLaneSimEngine(seed=10)
    replay_data = record_episode_replay(
        rec_eng,
        ScriptedPolicy("Garen", profile="standard", seed=1),
        ScriptedPolicy("Ambessa", profile="standard", seed=2),
        seed=10,
    )
    f0 = replay_data["frames"][0]
    assert "lat" in f0["champs"][0] and "facing" in f0["champs"][0] and "in_bush" in f0["champs"][0]
    out_3d = tmp_path / "replay_3d.html"
    render_replay_3d_html(replay_data, out_3d, title="Test 3D Replay")
    html_3d = out_3d.read_text(encoding="utf-8")
    assert "Test 3D Replay" in html_3d
    assert "GLTFLoader" in html_3d
    assert "CatmullRomCurve3" in html_3d
    assert "TOP_LANE_WAYPOINTS_SR" in html_3d
    assert "minimapCanvas" in html_3d
    assert "0.405" in html_3d
    assert "file-blue" in html_3d and "file-red" in html_3d


def test_no_early_wave_passthrough_before_center_meet() -> None:
    eng = TopLaneSimEngine(seed=2000)
    # Between 1:00 and 1:25, Wave 1 spawns at base (0.08 / 0.92) and walks toward center.
    # Champions using LAST_HIT or HOLD_SPACE must wait on their own side near center, never crossing past each other.
    while eng.t < 85.0:
        eng.step(Action.LAST_HIT, Action.HOLD_SPACE)
        assert eng.champs[0].pos <= 0.52
        assert eng.champs[1].pos >= 0.48


def test_last_hit_secures_cs_realistically() -> None:
    eng = TopLaneSimEngine(seed=100)
    garen_pol = ScriptedPolicy("Garen", profile="standard", seed=101)
    ambessa_pol = ScriptedPolicy("Ambessa", profile="standard", seed=102)
    terminated = False
    while not terminated:
        a_blue = garen_pol(eng.get_observation(0), eng.get_action_mask(0), eng, 0)
        a_red = ambessa_pol(eng.get_observation(1), eng.get_action_mask(1), eng, 1)
        _, _, terminated, _, _ = eng.step(a_blue, a_red)
    blue = eng.champs[0]
    red = eng.champs[1]
    assert blue.cs >= 55
    assert red.cs >= 55
    assert (blue.kills + red.kills) <= 7


def test_generate_matchup_playbook_produces_structured_report(tmp_path: Path) -> None:
    out_md = tmp_path / "playbook.md"
    md = generate_matchup_playbook(
        lambda s: TopLaneSimEngine(seed=s),
        ScriptedPolicy("Garen", profile="standard", seed=11),
        ScriptedPolicy("Ambessa", profile="standard", seed=22),
        n_episodes=2,
        base_seed=3000,
        blue_label="Scripted Garen",
        red_label="Scripted Ambessa",
        output_path=out_md,
    )
    assert out_md.is_file()
    assert out_md.read_text(encoding="utf-8") == md
    for section in (
        "1. 14分間マッチアップ総合指標 & 実戦基準チェック",
        "2. レベル帯別の最適行動シェア",
        "3. 状況別の判断マトリクス",
        "4. リコール＆コア装備購入パターン",
        "5. データから抽出した実戦ポイント",
        "6. スキル駆け引き・温存ルール",
        "CS @ 14m",
        "Lv1-2",
        "Lv6-8",
    ):
        assert section in md


def test_enemy_presence_recall_mask_prevents_combat_recall_loop() -> None:
    eng = TopLaneSimEngine(seed=91)
    garen = eng.champs[0]
    ambessa = eng.champs[1]
    ambessa.pos = 0.68  # s_self = 0.32 (under T1 area)
    ambessa.hp = ambessa.max_hp * 0.30
    ambessa.passive_ooc_timer = 5.0
    garen.pos = 0.58  # dist = 0.10 < 0.14 (threat range)
    assert eng.get_action_mask(1)[Action.RECALL] is False

    # Even far away right after taking damage (passive_ooc_timer < 2.0) -> blocked
    garen.pos = 0.45  # dist = 0.23 >= 0.14
    ambessa.passive_ooc_timer = 0.5
    assert eng.get_action_mask(1)[Action.RECALL] is False

    # Once OOC >= 2.0s and dist >= 0.14 -> allowed
    ambessa.passive_ooc_timer = 2.5
    assert eng.get_action_mask(1)[Action.RECALL] is True

    # Near own turret (s_self <= 0.30, pos >= 0.70) allows safe recall with dist >= 0.09 & OOC >= 2s
    ambessa.pos = 0.73  # s_self = 0.27
    garen.pos = 0.63    # dist = 0.10 >= 0.09
    assert eng.get_action_mask(1)[Action.RECALL] is True

    # Uncontested bush (center top bush 0.475..0.525, lat <= -0.58) with dist >= 0.08 & OOC >= 2s
    ambessa.pos = 0.50
    ambessa.lat = -0.78
    ambessa.in_bush = True
    garen.pos = 0.40
    garen.lat = 0.0
    garen.in_bush = False
    assert eng.get_action_mask(1)[Action.RECALL] is True

    # Dead opponent always allows recall
    garen.pos = 0.50
    garen.lat = 0.0
    garen.respawn_timer = 10.0
    ambessa.lat = 0.0
    ambessa.in_bush = False
    ambessa.passive_ooc_timer = 0.0
    assert eng.get_action_mask(1)[Action.RECALL] is True


def test_runes_shards_and_exclusive_summoner_spells() -> None:
    # 1. Stat shards verification
    r_stats = RuneConfig("none", "none", "adaptive", "adaptive", "flat_hp")
    r_as_ms_scale = RuneConfig("none", "none", "attack_speed", "move_speed", "scaling_hp")
    r_ah = RuneConfig("none", "none", "ability_haste", "scaling_hp", "tenacity")

    eng_shards = TopLaneSimEngine(blue_runes=r_stats, red_runes=r_as_ms_scale, seed=92)
    b, r = eng_shards.champs[0], eng_shards.champs[1]
    # Blue gets +10.8 adaptive AD and +65 flat HP (plus DShield 110 HP = +175 bonus HP)
    assert math.isclose(b.bonus_ad(), 10.8, rel_tol=1e-6)
    assert math.isclose(b.bonus_hp(), 175.0, rel_tol=1e-6)
    # Red gets +10% AS shard, +2% MS shard, and +10*level scaling HP shard
    eng_base = TopLaneSimEngine(blue_runes=RUNE_PRESETS["none"], red_runes=RUNE_PRESETS["none"], seed=92)
    assert r.attack_speed() > eng_base.champs[1].attack_speed()
    assert r.move_speed_norm() > eng_base.champs[1].move_speed_norm()
    assert math.isclose(r.bonus_hp(), 80.0 + 10.0 * r.level, rel_tol=1e-6)

    eng_ah = TopLaneSimEngine(blue_runes=r_ah, seed=92)
    assert math.isclose(eng_ah.champs[0].ability_haste(), 8.0, rel_tol=1e-6)

    # 2. Keystones + secondary defense
    # Phase Rush triggers on 3 hits -> grants huge MS boost; Conqueror stacks AD up to 12; Bone Plating reduces hit 2+
    eng_k = TopLaneSimEngine(
        blue_runes=RuneConfig("phase_rush", "second_wind", "adaptive", "adaptive", "flat_hp"),
        red_runes=RuneConfig("conqueror", "bone_plating", "adaptive", "adaptive", "flat_hp"),
        seed=93,
    )
    gb, ar = eng_k.champs[0], eng_k.champs[1]
    ms_before = gb.move_speed_norm()
    eng_k._deal_damage_to_champ(0, ar, 40.0)  # Hit 1 -> activates Bone Plating, doesn't reduce hit 1
    assert ar.bp_active_rem > 0.0
    assert gb.pr_hits == 1
    hp_before_h2 = ar.hp
    eng_k._deal_damage_to_champ(0, ar, 50.0)  # Hit 2 -> mitigated by Bone Plating (-30 raw!)
    dmg_h2 = hp_before_h2 - ar.hp
    assert dmg_h2 < 25.0
    assert gb.pr_hits == 2
    eng_k._deal_damage_to_champ(0, ar, 40.0)  # Hit 3 -> triggers Phase Rush!
    assert gb.pr_active_rem > 0.0
    assert gb.move_speed_norm() > ms_before * 1.15

    # Conqueror stacks on Ambessa hit -> increases bonus_ad
    ad_before = ar.bonus_ad()
    eng_k._deal_damage_to_champ(1, gb, 50.0)
    assert ar.conq_stacks == 2
    assert ar.bonus_ad() > ad_before
    assert gb.sw_regen_rem > 0.0  # Second Wind activated on Garen

    # Grasp adds permanent max HP on AA after 4s combat
    eng_grasp = TopLaneSimEngine(
        blue_runes=RuneConfig("grasp", "none", "adaptive", "adaptive", "flat_hp"),
        seed=94,
    )
    gg, ga = eng_grasp.champs[0], eng_grasp.champs[1]
    gg.pos = 0.50
    ga.pos = 0.515
    gg.grasp_combat_sec = 4.0
    max_hp_before = gg.max_hp
    eng_grasp._perform_aa(gg, ga, None, 0.5)
    assert gg.grasp_bonus_hp == 7.0
    assert gg.max_hp == max_hp_before + 7.0

    # 3. Exclusive Summoner Spells: TP vs Ignite
    eng_sp = TopLaneSimEngine(blue_spell="tp", red_spell="ignite", seed=95)
    sb, sr = eng_sp.champs[0], eng_sp.champs[1]
    sb.pos = 0.04  # at fountain
    sr.pos = 0.96
    assert eng_sp.get_action_mask(0)[Action.TELEPORT_LANE] is True
    assert eng_sp.get_action_mask(1)[Action.TELEPORT_LANE] is False
    # Low HP Garen in ignite range: Ignite Ambessa ignites Garen; TP Garen does NOT ignite Ambessa
    sb.pos = 0.50
    sr.pos = 0.52
    eng_sp._grant_xp(sb, 2500)
    eng_sp._grant_xp(sr, 2500)
    sb.hp = sb.max_hp * 0.30
    sr.hp = sr.max_hp * 0.30
    eng_sp._cast_r(sb, sr)
    assert sr.ignite_dot_rem == 0.0  # TP Garen has no Ignite!
    eng_sp._cast_r(sr, sb)
    assert sb.ignite_dot_rem > 0.0  # Ignite Ambessa applies Ignite DoT!


def test_subpassives_minion_block_and_garen_e_ghosting() -> None:
    # 1. Garen W CS armor/MR stacking (+0.2/CS up to +30, plus 10% bonus resist at 150 CS)
    eng = TopLaneSimEngine(seed=96)
    garen = eng.champs[0]
    ambessa = eng.champs[1]
    garen.w_rank = 1
    ar_0 = garen.total_armor()
    mr_0 = garen.total_mr()
    garen.cs = 50  # +10 armor & +10 MR
    assert math.isclose(garen.total_armor(), ar_0 + 10.0, rel_tol=1e-6)
    assert math.isclose(garen.total_mr(), mr_0 + 10.0, rel_tol=1e-6)

    # 2. Ambessa passive charges stack up to 3, grant +50% AS, and decrement by 1 per AA
    as_base = ambessa.attack_speed()
    ambessa.q_rank = 1
    ambessa.w_rank = 1
    ambessa.e_rank = 1
    ambessa.resource = 200.0
    garen.pos = 0.50
    ambessa.pos = 0.515
    eng._cast_w(ambessa)
    eng._cast_q(ambessa, garen)
    ambessa.q_cd = 0.0
    eng._cast_q(ambessa, garen)  # Q2 costs 0 energy -> 3rd charge!
    assert ambessa.ambessa_passive_charges == 3
    assert ambessa.attack_speed() > as_base * 1.35
    ambessa.aa_cd = 0.0
    eng._perform_aa(ambessa, garen, None, 0.5)
    assert ambessa.ambessa_passive_charges == 2

    # 3. Ambessa R passive unlocks immediately upon leveling R at Lv6
    eng_r = TopLaneSimEngine(seed=97)
    amb_r = eng_r.champs[1]
    assert amb_r.ambessa_r_passive == 0
    eng_r._grant_xp(amb_r, 2500)
    assert amb_r.r_rank >= 1
    assert amb_r.ambessa_r_passive == amb_r.r_rank

    # 4. 2D Minion Block slows/deflects normal walking vs Garen E Ghosting ignores minion block
    eng_blk = TopLaneSimEngine(seed=98)
    gb = eng_blk.champs[0]
    gb.pos = 0.49
    gb.lat = 0.0
    eng_blk.champs[1].pos = 0.80
    eng_blk.minions = [
        MinionEntity(
            uid=900 + i,
            side=1,
            kind="melee",
            pos=0.505,
            lat=0.0,
            hp=400.0,
            max_hp=400.0,
            ad=12.0,
            attack_range=0.018,
            gold_value=21,
            xp_value=60,
        )
        for i in range(3)
    ]
    adj_pos, adj_lat = eng_blk._resolve_minion_block(gb, 0.49, 0.0, 0.508, 0.0)
    assert adj_pos < 0.508  # blocked/slowed
    assert abs(adj_lat) > 0.1  # deflected laterally

    gb.e_spin_rem = 2.0  # Judgment active -> Ghosting!
    ghost_pos, ghost_lat = eng_blk._resolve_minion_block(gb, 0.49, 0.0, 0.508, 0.0)
    assert ghost_pos == 0.508 and ghost_lat == 0.0


def test_ksante_stats_kit_q3_w_e_r_all_out() -> None:
    assert DEFAULT_CHAMPION_STATS["KSante"].champion_id == 897
    assert DEFAULT_CHAMPION_STATS["KSante"].resource_type == "Mana"
    parsed_ks = parse_ddragon_champion_stats(
        "KSante",
        {
            "key": "897",
            "partype": "Mana",
            "stats": {
                "hp": 625,
                "hpperlevel": 120,
                "mp": 320,
                "mpregen": 7,
                "movespeed": 330,
                "armor": 36,
                "armorperlevel": 5.2,
                "spellblock": 30,
                "spellblockperlevel": 2.1,
                "attackrange": 150,
                "hpregen": 9.5,
                "hpregenperlevel": 1.0,
                "attackdamage": 64,
                "attackdamageperlevel": 0,
                "attackspeedperlevel": 2.5,
                "attackspeed": 0.688,
            },
        },
    )
    assert parsed_ks.ad_per_level == DEFAULT_CHAMPION_STATS["KSante"].ad_per_level
    assert parsed_ks.max_resource == 320.0

    eng = TopLaneSimEngine(
        blue_champ="Garen",
        red_champ="KSante",
        blue_runes=RUNE_PRESETS["garen_phase_rush"],
        red_runes=RUNE_PRESETS["ksante_grasp"],
        red_starting_item=1054,
        seed=123,
    )
    garen, ks = eng.champs[0], eng.champs[1]
    eng._grant_xp(ks, 2500)
    eng._grant_xp(garen, 2500)
    assert ks.level >= 6 and ks.r_rank >= 1
    assert ks.max_resource > 320.0  # mana grows on level up

    # Q 3-stack cadence -> Q3 applies suppress/knockup & Dauntless Instinct mark
    garen.pos = 0.50
    ks.pos = 0.515
    ks.resource = ks.max_resource
    eng._cast_q(ks, garen)
    assert ks.ksante_q_stacks == 1 and ks.ksante_mark_rem > 0.0
    ks.q_cd = 0.0
    eng._cast_q(ks, garen)
    assert ks.ksante_q_stacks == 2
    ks.q_cd = 0.0
    eng._cast_q(ks, garen)  # Q3!
    assert ks.ksante_q_stacks == 0
    assert garen.suppress_rem > 0.0

    # W (Path Maker) gives 40% DR against physical/magic (never true damage) & E (Footwork) gives shield
    from toplane_sim.mechanics import physical_damage_multiplier

    eng._cast_w(ks)
    assert ks.w_dr_rem > 0.0
    raw_in = 200.0
    hp_before = garen.hp
    ks.hp = ks.max_hp
    dealt_phys_w = eng._deal_damage_to_champ(0, ks, raw_in, damage_type="physical")
    expected_phys_w = raw_in * physical_damage_multiplier(ks.total_armor()) * 0.60
    assert math.isclose(dealt_phys_w, expected_phys_w, rel_tol=1e-5)
    ks.hp = ks.max_hp
    dealt_true_w = eng._deal_damage_to_champ(0, ks, raw_in, damage_type="true")
    assert math.isclose(dealt_true_w, raw_in, rel_tol=1e-5)
    ks.hp = ks.max_hp
    eng._cast_e(ks, garen)
    assert ks.shield >= 50.0
    assert garen.hp <= hp_before

    # R (All Out) converts bonus resists -> AD, cuts max_hp to 65%, and boosts AS
    ks.items.append(6662)  # Iceborn Gauntlet (+50 armor)
    ks.max_hp = ks.computed_max_hp()
    ks.hp = ks.max_hp
    hp_tank = ks.max_hp
    ad_before = ks.total_ad()
    as_before = ks.attack_speed()
    ks.resource = ks.max_resource
    eng._cast_r(ks, garen)
    assert ks.ksante_all_out_rem > 0.0
    assert ks.total_ad() > ad_before
    assert ks.attack_speed() > as_before * 1.25
    assert math.isclose(ks.max_hp, hp_tank * 0.65, rel_tol=1e-4)


def test_garen_vs_ksante_env_replay_and_playbook(tmp_path: Path) -> None:
    env = TopLaneMatchupEnv(
        blue_champ="Garen",
        red_champ="KSante",
        blue_runes=RUNE_PRESETS["garen_phase_rush"],
        red_runes=RUNE_PRESETS["ksante_grasp"],
        seed=55,
    )
    assert env.engine.champs[1].starting_item == 1054  # K'Sante defaults to Doran's Shield

    def make_engine(s: int) -> TopLaneSimEngine:
        return TopLaneMatchupEnv(
            blue_champ="Garen",
            red_champ="KSante",
            blue_runes=RUNE_PRESETS["garen_phase_rush"],
            red_runes=RUNE_PRESETS["ksante_grasp"],
            seed=s,
        ).engine

    pb = ScriptedPolicy("Garen", profile="standard", seed=1)
    pr = ScriptedPolicy("KSante", profile="standard", seed=2)
    rec_replay = record_episode_replay(make_engine(55), pb, pr, seed=55)
    html_3d = tmp_path / "garen_vs_ksante_3d.html"
    render_replay_3d_html(rec_replay, html_3d)
    html_txt = html_3d.read_text(encoding="utf-8")
    assert "KSante" in html_txt
    assert "makeTonfa" in html_txt
    assert html_txt.count("const makeTonfa") == 1
    assert html_txt.count("else if (isKSante)") == 1

    pb_path = tmp_path / "ksante_playbook.md"
    report = generate_matchup_playbook(
        make_engine,
        pb,
        pr,
        n_episodes=2,
        base_seed=400,
        blue_label="Scripted Garen",
        red_label="Scripted KSante",
        output_path=pb_path,
    )
    assert pb_path.is_file()
    assert "パスメーカー" in report
    assert "オールアウト" in report


def test_shop_never_rebuys_superseded_components_or_boots() -> None:
    eng = TopLaneSimEngine(blue_champ="Garen", red_champ="KSante", seed=77)
    garen, ks = eng.champs[0], eng.champs[1]

    # Simulate multiple recalls with abundant gold for both Garen and K'Sante
    for _ in range(5):
        garen.current_gold += 2500.0
        ks.current_gold += 2500.0
        eng._complete_recall_and_shop(garen, from_channel=True)
        eng._complete_recall_and_shop(ks, from_channel=True)

    # Neither champion may ever re-buy Boots (1001) once upgraded to Plated Steelcaps (3047)
    assert 3047 in ks.items and 1001 not in ks.items
    assert 3047 in garen.items and 1001 not in garen.items
    # K'Sante must not re-buy Cloth Armor (1029), Chain Vest (1031), or Kindlegem (3067) after Iceborn/Thornmail/Jak'Sho
    assert 6662 in ks.items
    assert 1029 not in ks.items and 1031 not in ks.items and 3067 not in ks.items
    assert len(ks.items) <= 6 and len(garen.items) <= 6
    assert len(ks.items) == len(set(ks.items))
    assert len(garen.items) == len(set(garen.items))
    # Subsequent recall with extra gold spends nothing (no duplicate items left in build path)
    gold_before = ks.current_gold
    assert eng._can_afford_any_item(ks) is False
    eng._complete_recall_and_shop(ks, from_channel=True)
    assert ks.current_gold == gold_before


def test_aatrox_stats_kit_q123_w_tether_e_vamp_r_and_passive() -> None:
    eng = TopLaneSimEngine(
        blue_champ="Garen",
        red_champ="Aatrox",
        blue_runes=RUNE_PRESETS["none"],
        red_runes=RUNE_PRESETS["none"],
        seed=88,
    )
    garen, aatrox = eng.champs[0], eng.champs[1]
    assert aatrox.stats.champion_id == 266
    assert aatrox.starting_item == 1055  # Doran's Blade

    eng._grant_xp(garen, 2500)
    eng._grant_xp(aatrox, 2500)
    assert aatrox.level >= 6 and aatrox.r_rank >= 1 and aatrox.e_rank >= 1

    # Q1 -> Q2 -> Q3 progression & 0.6s windup -> sweetspot knockup
    aatrox.pos, garen.pos = 0.545, 0.500  # dist=0.045 -> Q1 sweetspot (0.036..0.056)
    aatrox.lat = garen.lat = 0.0
    hp_g0 = garen.hp
    eng._cast_q(aatrox, garen)
    assert aatrox.aatrox_q_stage == 1 and aatrox.aatrox_q_window > 0.0
    assert aatrox.aatrox_q_cast_rem > 0.0 and garen.hp == hp_g0  # Windup active, no instant hit
    eng._step_champ_timers_and_dots(aatrox, garen, 0.65)
    assert garen.hp < hp_g0 and garen.suppress_rem > 0.0
    aatrox.q_cd = 0.0
    aatrox.pos = 0.535  # dist=0.035 -> Q2 sweetspot (0.028..0.048)
    eng._cast_q(aatrox, garen)
    assert aatrox.aatrox_q_stage == 2
    eng._step_champ_timers_and_dots(aatrox, garen, 0.65)
    aatrox.q_cd = 0.0
    aatrox.pos = 0.520  # dist=0.020 -> Q3 sweetspot (<= 0.026)
    eng._cast_q(aatrox, garen)
    assert aatrox.aatrox_q_stage == 0 and aatrox.aatrox_q_window == 0.0
    eng._step_champ_timers_and_dots(aatrox, garen, 0.65)
    assert aatrox.q_cd > 2.0

    # E Umbral Dash sweetspot alignment + Deathbringer Stance passive AA + E vamp
    garen.hp = garen.max_hp
    aatrox.hp = aatrox.max_hp * 0.55
    aatrox.pos, garen.pos = 0.550, 0.500
    aatrox.e_cd = 0.0
    eng._cast_e(aatrox, garen)
    assert aatrox.e_cd > 0.0
    assert aatrox.pos < 0.550  # Dashed closer to align Q1/AA
    aatrox.pos = 0.515  # Inside melee range (0.015 <= 0.022)
    aatrox.aa_cd = 0.0
    aatrox.aatrox_passive_cd = 0.0
    hp_before_aa = aatrox.hp
    eng._perform_aa(aatrox, garen, None, dt=0.25)
    assert aatrox.aatrox_passive_cd >= 12.0
    assert aatrox.hp > hp_before_aa

    # W Infernal Chains: 0.25s cast windup -> flying chain projectile -> oriented rectangular tether zone
    aatrox.w_cd = 0.0
    aatrox.pos, aatrox.lat = 0.540, 0.0
    garen.pos, garen.lat = 0.500, 0.0
    eng.minions.clear()
    eng._cast_w(aatrox)
    # Not instant: starts in 0.25s cast windup, tether not active yet
    assert aatrox.aatrox_w_cast_rem > 0.20
    assert aatrox.aatrox_w_tether_rem == 0.0
    # After cast completes (0.25s) + projectile flight (~0.27s for dist 0.040 at 0.150/s), chain hits & opens tether
    eng._step_champ_timers_and_dots(aatrox, garen, 0.26)
    assert aatrox.aatrox_w_proj_active is True
    assert aatrox.aatrox_w_tether_rem == 0.0
    eng._step_champ_timers_and_dots(aatrox, garen, 0.35)
    assert aatrox.aatrox_w_proj_active is False
    assert aatrox.aatrox_w_tether_rem > 1.0
    garen.pos, garen.lat = 0.515, 0.0  # Still inside rectangular impact zone (half-len 0.036, half-width 0.023)
    hp_before_pull = garen.hp
    eng._step_champ_timers_and_dots(aatrox, garen, 1.6)
    assert garen.pos < 0.515  # Pulled back toward anchor center
    assert garen.hp < hp_before_pull

    # Walking sideways exits the narrower rectangle width (0.023) and immediately breaks the chain
    aatrox.w_cd = 0.0
    aatrox.pos, aatrox.lat = 0.540, 0.0
    garen.pos, garen.lat = 0.500, 0.0
    eng._cast_w(aatrox)
    eng._step_champ_timers_and_dots(aatrox, garen, 0.26)
    eng._step_champ_timers_and_dots(aatrox, garen, 0.35)
    assert aatrox.aatrox_w_tether_rem > 1.0
    garen.lat = 0.60  # Lateral offset = 0.60 * 0.0475 = 0.0285 > 0.023 half-width (would stay inside 0.036 circle)
    hp_before_break = garen.hp
    eng._step_champ_timers_and_dots(aatrox, garen, 0.1)
    assert aatrox.aatrox_w_tether_rem == 0.0
    assert garen.hp == hp_before_break

    # R World Ender boosts AD, MS, and E healing (attenuated by Grievous Wounds)
    ad_norm = aatrox.total_ad()
    ms_norm = aatrox.move_speed_norm()
    aatrox.r_cd = 0.0
    eng._cast_r(aatrox, garen)
    assert aatrox.aatrox_r_rem > 5.0
    assert aatrox.total_ad() > ad_norm * 1.15
    assert aatrox.move_speed_norm() > ms_norm * 1.15

    aatrox.hp = aatrox.max_hp * 0.50
    eng._aatrox_vamp_heal(aatrox, 200.0)
    heal_clean = aatrox.hp - aatrox.max_hp * 0.50
    aatrox.hp = aatrox.max_hp * 0.50
    aatrox.grievous_rem = 3.0
    eng._aatrox_vamp_heal(aatrox, 200.0)
    heal_gw = aatrox.hp - aatrox.max_hp * 0.50
    assert heal_clean > heal_gw > 0.0


def test_universal_multi_matchup_env_obs_slots_replay_and_playbook(tmp_path: Path) -> None:
    env = TopLaneMatchupEnv(
        blue_champ="Garen",
        red_champs=("Ambessa", "KSante", "Aatrox"),
        blue_runes=RUNE_PRESETS["garen_phase_rush"],
        seed=123,
    )
    seen_reds: set[str] = set()
    for ep in range(30):
        obs, info = env.reset(seed=200 + ep)
        rc = info["red_champ"]
        seen_reds.add(rc)
        slot = CHAMPION_SLOT_ID[rc]
        one_hot = list(obs[BASE_OBS_DIM - MAX_CHAMPION_SLOTS : BASE_OBS_DIM])
        assert len(obs) == OBS_DIM == 208
        assert len(one_hot) == MAX_CHAMPION_SLOTS == 16
        assert one_hot[slot] == 1.0
        assert sum(one_hot) == 1.0
        if seen_reds == {"Ambessa", "KSante", "Aatrox"}:
            break
    assert seen_reds == {"Ambessa", "KSante", "Aatrox"}

    def make_aatrox_eng(s: int) -> TopLaneSimEngine:
        return TopLaneMatchupEnv(
            blue_champ="Garen",
            red_champ="Aatrox",
            blue_runes=RUNE_PRESETS["garen_phase_rush"],
            red_runes=RUNE_PRESETS["aatrox_conqueror"],
            seed=s,
        ).engine

    pb = ScriptedPolicy("Garen", profile="standard", seed=1)
    pr = ScriptedPolicy("Aatrox", profile="standard", seed=2)
    rec = record_episode_replay(make_aatrox_eng(66), pb, pr, seed=66)
    html_3d = tmp_path / "garen_vs_aatrox_3d.html"
    render_replay_3d_html(rec, html_3d)
    html_txt = html_3d.read_text(encoding="utf-8")
    assert "Aatrox" in html_txt
    assert html_txt.count("const makeTonfa") == 1
    assert html_txt.count("const makeDarkinBlade") == 1
    assert html_txt.count("else if (isKSante)") == 1
    assert html_txt.count("else if (isAatrox)") == 1

    pb_path = tmp_path / "aatrox_playbook.md"
    report = generate_matchup_playbook(
        make_aatrox_eng,
        pb,
        pr,
        n_episodes=2,
        base_seed=450,
        blue_label="Scripted Garen",
        red_label="Scripted Aatrox",
        output_path=pb_path,
    )
    assert pb_path.is_file()
    assert "ワールドエンダー" in report


def test_replay_runes_minion_attacks_and_target_inspect(tmp_path: Path) -> None:
    eng = TopLaneMatchupEnv(
        blue_champ="Garen",
        red_champ="KSante",
        blue_runes=RUNE_PRESETS["garen_grasp"],
        red_runes=RUNE_PRESETS["ksante_conqueror"],
        seed=77,
    ).engine
    rec = record_episode_replay(
        eng,
        ScriptedPolicy("Garen", profile="standard", seed=1),
        ScriptedPolicy("KSante", profile="standard", seed=2),
        seed=77,
    )
    meta_runes = rec["meta"]["runes"]
    assert len(meta_runes) == 2
    assert meta_runes[0]["keystone"] == "grasp"
    assert meta_runes[1]["keystone"] == "conqueror"

    f0 = rec["frames"][0]
    for c in f0["champs"]:
        for stat_key in ("ad", "ar", "mr", "as", "ah", "ms", "spell", "rune"):
            assert stat_key in c
    # Verify frames contain minion attack/aggro fields and rune/grasp activity
    has_minion_fields = any(
        "atk" in m and "aggro_t" in m and "ad" in m
        for fr in rec["frames"]
        for m in fr["minions"]
    )
    assert has_minion_fields
    has_grasp_progress = any(fr["champs"][0]["rune"]["grasp"] > 0 for fr in rec["frames"])
    assert has_grasp_progress

    out_html = tmp_path / "grasp_replay_3d.html"
    render_replay_3d_html(rec, out_html)
    txt = out_html.read_text(encoding="utf-8")
    for marker in ("id=\"target-panel\"", "oh-aggro-pill", "oh-rune", "spawnMinionShot", "updateTargetPanel"):
        assert marker in txt


def test_replay_aa_motion_cooldown_and_xp_level_up(tmp_path: Path) -> None:
    # 1. Verify AA reset flag on Aatrox E and Garen AA->Q cancel
    eng_rst = TopLaneSimEngine(blue_champ="Garen", red_champ="Aatrox", record_replay=True, seed=41)
    garen, aatrox = eng_rst.champs[0], eng_rst.champs[1]
    garen.pos, aatrox.pos = 0.50, 0.515
    garen.aa_cd = 0.9
    eng_rst._cast_q(garen, aatrox)
    q_evs = [ev for ev in eng_rst._pending_events if ev.get("type") == "cast" and ev.get("skill") == "Q"]
    assert q_evs and q_evs[-1].get("aa_reset") is True

    aatrox.silence_rem = 0.0
    aatrox.e_rank = 1
    aatrox.aa_cd = 0.8
    eng_rst._cast_e(aatrox, garen)
    e_evs = [ev for ev in eng_rst._pending_events if ev.get("type") == "cast" and ev.get("skill") == "E"]
    assert e_evs and e_evs[-1].get("aa_reset") is True
    assert aatrox.aa_cd == 0.0

    # 2. Verify full recorded replay contains xp, aa_cd, aa target, xp_thresholds, and level_up (Lv2 & Lv6)
    eng = TopLaneSimEngine(seed=77)
    rec = record_episode_replay(
        eng,
        ScriptedPolicy("Garen", profile="standard", seed=1),
        ScriptedPolicy("Ambessa", profile="standard", seed=2),
        seed=77,
    )
    assert "xp_thresholds" in rec["meta"]
    assert rec["meta"]["xp_thresholds"][1] == 280
    assert rec["meta"]["xp_thresholds"][5] == 2400

    f0 = rec["frames"][0]
    for c in f0["champs"]:
        assert "xp" in c and "aa_cd" in c

    aa_events = [ev for fr in rec["frames"] for ev in fr["events"] if ev.get("type") == "aa"]
    assert aa_events
    assert any(ev.get("target") == "minion" for ev in aa_events)
    assert any(fr["champs"][0]["aa_cd"] > 0.0 for fr in rec["frames"])

    lv_events = [ev for fr in rec["frames"] for ev in fr["events"] if ev.get("type") == "level_up"]
    assert any(ev.get("level") == 2 and ev.get("first") is True for ev in lv_events)
    assert any(ev.get("level") == 6 for ev in lv_events)

    out_3d = tmp_path / "aa_xp_replay_3d.html"
    render_replay_3d_html(rec, out_3d)
    txt_3d = out_3d.read_text(encoding="utf-8")
    for marker in (
        "spawnAaSlashVfx",
        "spawnLevelUpVfx",
        "oh-xp-box",
        "oh-aa",
        "sb-xp-diff",
        "AA RESET!",
        "LV 2 先行!",
        "LV 6 先行! (R解禁)",
    ):
        assert marker in txt_3d

    out_2d = tmp_path / "aa_xp_replay_2d.html"
    render_replay_html(rec, out_2d)
    txt_2d = out_2d.read_text(encoding="utf-8")
    assert "sb-xp-diff" in txt_2d and "xpProgress" in txt_2d


def test_v2_micro_obs_frame_stack_poke_aa_sidestep_and_dt() -> None:
    # 1. Configurable decision_dt (0.4s default, 0.5s, and 0.25s high-freq) & frame_stack
    assert math.isclose(DEFAULT_DECISION_DT, 0.4, rel_tol=1e-6)
    eng_def = TopLaneSimEngine(decision_dt=DEFAULT_DECISION_DT, frame_stack=2, seed=50)
    t0 = eng_def.t
    obs1, _, _, _, _ = eng_def.step(Action.HOLD_SPACE, Action.HOLD_SPACE)
    assert math.isclose(eng_def.t, t0 + 0.4, rel_tol=1e-6)
    assert len(obs1) == BASE_OBS_DIM * 2 == 208
    # Previous frame time (t=60 -> 0.0) sits in second stack slice; current frame sits in first slice
    assert obs1[0] > obs1[BASE_OBS_DIM]

    eng_05 = TopLaneSimEngine(decision_dt=0.5, frame_stack=2, seed=50)
    eng_05.step(Action.HOLD_SPACE, Action.HOLD_SPACE)
    assert math.isclose(eng_05.t, 60.5, rel_tol=1e-6)

    eng_025 = TopLaneSimEngine(decision_dt=0.25, frame_stack=1, seed=50)
    obs_single, _, _, _, _ = eng_025.step(Action.HOLD_SPACE, Action.HOLD_SPACE)
    assert math.isclose(eng_025.t, 60.25, rel_tol=1e-6)
    assert len(obs_single) == BASE_OBS_DIM == 104

    # 2. Trading stance observations: opp_just_aa_minion, opp_aa_cd, low_hp_allies, aggro
    eng = TopLaneSimEngine(decision_dt=0.5, frame_stack=2, seed=51)
    garen, ambessa = eng.champs[0], eng.champs[1]
    garen.pos, garen.lat = 0.49, 0.0
    ambessa.pos, ambessa.lat = 0.515, 0.0
    ally_low = MinionEntity(
        uid=7001,
        side=0,
        kind="melee",
        pos=0.505,
        lat=0.0,
        hp=45.0,
        max_hp=477.0,
        ad=12.0,
        attack_range=0.018,
        gold_value=21,
        xp_value=60,
        aggro_target="champ",
        aggro_timer=2.0,
    )
    eng.minions = [ally_low]
    obs_before = eng.get_observation(0)
    assert obs_before[59] > 0.0  # low_hp_allies > 0
    assert obs_before[60] < 0.05  # nearest_low_ally_to_opp_dist is small
    assert obs_before[62] > 0.0  # aggro_on_opp > 0

    # Ambessa AAs the ally minion -> Garen observes opp_aa_cd > 0 and opp_just_aa_minion == 1.0
    eng._perform_aa(ambessa, None, ally_low, 0.5)
    obs_after_aa = eng.get_observation(0)
    assert obs_after_aa[57] > 0.5  # opp_aa_cd_norm
    assert obs_after_aa[58] == 1.0  # opp_just_aa_minion

    # 3. POKE_AA lands AA without spending Q/W/E/R cooldowns, and Garen Q resets AA then puts AA on CD
    eng.minions = []
    garen.pos, ambessa.pos = 0.50, 0.515
    garen.aa_cd = 0.0
    garen.q_cd = 0.0
    hp_before = ambessa.hp
    assert eng.get_action_mask(0)[Action.POKE_AA] is True
    eng.step(Action.POKE_AA, Action.HOLD_SPACE)
    assert ambessa.hp < hp_before
    assert garen.q_cd == 0.0  # Q was held!
    assert garen.aa_cd > 0.0  # AA went on cooldown

    # Garen Q immediately after AA triggers AA reset (aa_cd -> 0.0) and empowered AA refreshes aa_cd
    garen.pos, ambessa.pos = 0.50, 0.515
    eng._cast_q(garen, ambessa)
    assert garen.aa_cd == 0.0
    assert garen.garen_q_buff_rem > 0.0
    eng._perform_aa(garen, ambessa, None, 0.4)
    assert garen.aa_cd > 0.8

    # 4. SIDESTEP shifts champion laterally away from opponent
    eng_ss = TopLaneSimEngine(decision_dt=0.5, frame_stack=2, seed=52)
    eng_ss.champs[0].pos, eng_ss.champs[0].lat = 0.50, 0.0
    eng_ss.champs[1].pos, eng_ss.champs[1].lat = 0.525, 0.1
    assert eng_ss.get_action_mask(0)[Action.SIDESTEP] is True
    eng_ss.step(Action.SIDESTEP, Action.HOLD_SPACE)
    assert abs(eng_ss.champs[0].lat) > 0.15


def test_teemo_ranged_blind_poison_traps_replay_and_playbook(tmp_path: Path) -> None:
    env = TopLaneMatchupEnv(
        blue_champ="Garen",
        red_champ="Teemo",
        blue_runes=RUNE_PRESETS["garen_phase_rush"],
        red_runes=RUNE_PRESETS["teemo_grasp"],
        seed=111,
    )
    eng = env.engine
    garen, teemo = eng.champs[0], eng.champs[1]
    assert teemo.stats.champion_id == 17
    assert teemo.is_ranged() is True
    assert teemo.starting_item == 1056  # Doran's Ring
    assert teemo.total_ap() >= 18.0
    assert CHAMPION_SLOT_ID["Teemo"] == 4

    # 1. Ranged AA hits from 0.042 (beyond melee 0.022) and applies E Toxic Shot poison DoT
    garen.pos, teemo.pos = 0.500, 0.542
    garen.lat = teemo.lat = 0.0
    hp_g0 = garen.hp
    eng._perform_aa(teemo, garen, None, 0.5)
    assert garen.hp < hp_g0
    assert garen.poison_dot_rem > 3.0 and garen.poison_dps > 0.0
    hp_after_aa = garen.hp
    eng._step_champ_timers_and_dots(garen, teemo, 1.0)
    assert garen.hp < hp_after_aa  # Poison ticked

    # 2. Q Blinding Dart blinds Garen -> Garen AA & Q miss (0 dmg), while Garen E & R still hit
    eng._grant_xp(garen, 2500)
    eng._grant_xp(teemo, 2500)
    garen.pos, teemo.pos = 0.500, 0.515
    teemo.hp = teemo.max_hp
    teemo.resource = teemo.max_resource
    teemo.q_cd = 0.0
    eng._cast_q(teemo, garen)
    assert garen.blind_rem > 1.5
    assert eng.get_observation(0)[18] == 1.0  # Garen observes blind

    hp_t_before_blind_hits = teemo.hp
    garen.aa_cd = 0.0
    eng._perform_aa(garen, teemo, None, 0.5)
    assert teemo.hp == hp_t_before_blind_hits  # AA missed!
    garen.q_cd = 0.0
    eng._cast_q(garen, teemo)
    assert garen.garen_q_buff_rem > 0.0
    eng._perform_aa(garen, teemo, None, 0.5)
    assert garen.garen_q_buff_rem == 0.0
    assert teemo.hp == hp_t_before_blind_hits  # Garen Q-empowered AA missed!
    assert teemo.silence_rem == 0.0

    # Garen E and R pierce Blind
    garen.e_cd = 0.0
    eng._cast_e(garen, teemo)
    eng._step_champ_timers_and_dots(garen, teemo, 0.5)
    assert teemo.hp < hp_t_before_blind_hits
    hp_before_r = teemo.hp
    garen.r_cd = 0.0
    eng._cast_r(garen, teemo)
    assert teemo.hp < hp_before_r

    # 3. W Move Quick & Guerrilla Warfare bush exit AS boost
    teemo.hp = teemo.max_hp
    teemo.in_bush = True
    teemo.teemo_was_in_bush = True
    as_before = teemo.attack_speed()
    teemo.in_bush = False
    eng._step_champ_timers_and_dots(teemo, garen, 0.5)
    assert teemo.teemo_passive_as_rem > 0.0
    assert teemo.attack_speed() > as_before

    ms_before = teemo.move_speed_norm()
    teemo.w_cd = 0.0
    teemo.resource = teemo.max_resource
    eng._cast_w(teemo)
    assert teemo.move_speed_norm() > ms_before

    # 4. R Noxious Trap arms and detonates when Garen walks onto it
    teemo.r_cd = 0.0
    teemo.resource = teemo.max_resource
    garen.pos, teemo.pos = 0.500, 0.530
    garen.poison_dot_rem = 0.0
    garen.slow_rem = 0.0
    eng._cast_r(teemo, garen)
    assert len(eng.traps) == 1
    tr = eng.traps[0]
    tr.arm_timer = 0.0
    garen.pos, garen.lat = tr.pos, tr.lat
    eng._step_minions_and_turrets(0.5)
    assert len(eng.traps) == 0
    assert garen.slow_rem > 2.0 and garen.teemo_shroom_dot_rem > 2.0

    # 5. Replay 3D & Playbook & 4-champion Universal Env sampling
    def make_teemo_eng(s: int) -> TopLaneSimEngine:
        return TopLaneMatchupEnv(
            blue_champ="Garen",
            red_champ="Teemo",
            blue_runes=RUNE_PRESETS["garen_phase_rush"],
            red_runes=RUNE_PRESETS["teemo_grasp"],
            seed=s,
        ).engine

    pb = ScriptedPolicy("Garen", profile="standard", seed=1)
    pr = ScriptedPolicy("Teemo", profile="standard", seed=2)
    rec = record_episode_replay(make_teemo_eng(77), pb, pr, seed=77)
    out_3d = tmp_path / "garen_vs_teemo_3d.html"
    render_replay_3d_html(rec, out_3d)
    html_txt = out_3d.read_text(encoding="utf-8")
    for marker in ("makeBlowgun", "BlindingDart", "spawnAaDartVfx", "trapPool", "SHROOM"):
        assert marker in html_txt

    pb_path = tmp_path / "teemo_playbook.md"
    report = generate_matchup_playbook(
        make_teemo_eng,
        pb,
        pr,
        n_episodes=2,
        base_seed=500,
        blue_label="Scripted Garen",
        red_label="Scripted Teemo",
        output_path=pb_path,
    )
    assert pb_path.is_file()
    assert "ブラインド" in report


def test_v3_bush_vision_denial_and_stealth_ward(tmp_path: Path) -> None:
    eng = TopLaneSimEngine(
        blue_champ="Garen",
        red_champ="Teemo",
        blue_build_mode="rl",
        record_replay=True,
        seed=301,
    )
    garen, teemo = eng.champs[0], eng.champs[1]
    eng._grant_xp(teemo, 1200)  # Lv4 with Q/W/E
    eng._grant_xp(garen, 1200)

    # Put Garen inside center bush (idx=1: pos 0.475..0.525, lat -1.0..-0.58) and Teemo outside in range
    garen.pos, garen.lat = 0.500, -0.78
    garen.in_bush = True
    garen.bush_reveal_rem = 0.0
    teemo.pos, teemo.lat = 0.515, -0.25
    teemo.in_bush = False

    assert bush_index(garen.pos, garen.lat) == 1
    assert bush_index(teemo.pos, teemo.lat) == -1
    assert eng._can_see(teemo, garen) is False
    assert eng._can_see(garen, teemo) is True

    # Teemo cannot AA or Q Garen while Garen is hidden in bush
    mask_t = eng.get_action_mask(1)
    assert mask_t[Action.POKE_AA] is False
    assert mask_t[Action.TRADE_Q] is False
    assert mask_t[Action.WARD_BUSH] is True

    hp_before = garen.hp
    teemo.aa_cd = 0.0
    teemo.q_cd = 0.0
    eng._perform_aa(teemo, garen, None, 0.5)
    eng._cast_q(teemo, garen)
    assert garen.hp == hp_before
    assert garen.blind_rem == 0.0

    # AoE skill (Garen E) still hits across bush boundary and reveals attacker
    hp_t_before = teemo.hp
    teemo.pos, teemo.lat = 0.505, -0.40  # within GAREN_E_RANGE (0.034)
    garen.e_cd = 0.0
    eng._cast_e(garen, teemo)
    eng._step_champ_timers_and_dots(garen, teemo, 0.5)
    assert teemo.hp < hp_t_before
    assert garen.bush_reveal_rem > 0.0
    assert eng._can_see(teemo, garen) is True

    # Expire reveal -> Garen is unseen again
    garen.bush_reveal_rem = 0.0
    assert eng._can_see(teemo, garen) is False

    # Teemo drops Stealth Ward into Garen's bush -> reveals Garen and enables AA & Q
    teemo.ward_cd = 0.0
    eng.step(Action.BUSH_STEP, Action.WARD_BUSH)
    assert len(eng.wards) == 1
    assert eng.wards[0].side == 1 and eng.wards[0].bush_idx == 1
    assert teemo.ward_cd > 80.0
    assert eng._can_see(teemo, garen) is True

    hp_before_ward_q = garen.hp
    teemo.q_cd = 0.0
    teemo.resource = teemo.max_resource
    eng._cast_q(teemo, garen)
    assert garen.hp < hp_before_ward_q
    assert garen.blind_rem > 0.0

    # 3D replay records hidden state, wards, and ward_place event
    assert any("wards" in fr and len(fr["wards"]) > 0 for fr in eng.replay_frames)
    assert any(
        ev.get("type") == "ward_place"
        for fr in eng.replay_frames
        for ev in fr.get("events", [])
    )
    out_3d = tmp_path / "v3_vision_3d.html"
    replay_payload = {
        "meta": {"blue_champ": "Garen", "red_champ": "Teemo", "sim_version": SIM_VERSION},
        "action_names": [],
        "items": {},
        "frames": eng.replay_frames,
    }
    render_replay_3d_html(replay_payload, out_3d)
    html_txt = out_3d.read_text(encoding="utf-8")
    for marker in ("wardPool", "UNSEEN", "ward_place", "shop_buy"):
        assert marker in html_txt


def test_v3_rl_shop_actions_items_and_playbook(tmp_path: Path) -> None:
    env = TopLaneMatchupEnv(
        blue_champ="Garen",
        red_champ="Teemo",
        seed=401,
    )
    eng = env.engine
    garen, teemo = eng.champs[0], eng.champs[1]
    assert garen.manual_shop is True

    # Outside fountain: all SHOP_* actions are strictly masked out
    mask_lane = eng.get_action_mask(0)
    for act in (Action.SHOP_OFFENSE, Action.SHOP_ARMOR, Action.SHOP_MR, Action.SHOP_ANTIHEAL):
        assert mask_lane[act] is False

    # Recall completion moves to fountain without auto-buying in RL mode
    garen.current_gold = 1300.0
    items_before = list(garen.items)
    eng._complete_recall_and_shop(garen, from_channel=True)
    assert garen.at_fountain()
    assert garen.items == items_before  # no auto-buy!

    mask_fountain = eng.get_action_mask(0)
    assert mask_fountain[Action.RECALL] is False
    for act in (Action.SHOP_OFFENSE, Action.SHOP_ARMOR, Action.SHOP_MR, Action.SHOP_ANTIHEAL):
        assert mask_fountain[act] is True

    # Choose SHOP_MR with 1300g -> immediately buys Mercury's Treads (3111, 1250g)
    eng.step(Action.SHOP_MR, Action.HOLD_SPACE)
    assert garen.has_item(3111)
    assert garen.shop_branch_counts.get("mr", 0) == 1
    assert math.isclose(garen.tenacity_mult(), 0.70, rel_tol=1e-4)

    # Boot exclusivity: Plated Steelcaps (3047) cannot be purchased once Mercury's Treads is owned
    garen.current_gold = 1500.0
    assert eng._is_item_owned_or_superseded(garen, 3047) is True
    assert eng._is_item_owned_or_superseded(garen, 1001) is True

    # Next SHOP_MR with 1250g -> Spectre's Cowl (3211), then +1550g -> Force of Nature (4401)
    garen.current_gold = 1250.0
    eng.step(Action.SHOP_MR, Action.HOLD_SPACE)
    assert garen.has_item(3211)
    # Spectre's Cowl grants passive +100% base HP regen (no OP flat burst vs AD)
    garen.pos = 0.50
    garen.hp = garen.max_hp * 0.5
    garen.dshield_regen_rem = 0.0
    garen.passive_ooc_timer = 0.0
    hp_cowl_before = garen.hp
    eng._step_champ_timers_and_dots(garen, teemo, 1.0)
    regen_with_cowl = garen.hp - hp_cowl_before
    garen.items.remove(3211)
    garen.hp = garen.max_hp * 0.5
    garen.passive_ooc_timer = 0.0
    hp_no_cowl = garen.hp
    eng._step_champ_timers_and_dots(garen, teemo, 1.0)
    regen_without_cowl = garen.hp - hp_no_cowl
    assert math.isclose(regen_with_cowl, regen_without_cowl * 2.0, rel_tol=1e-4)
    garen.items.append(3211)
    garen.pos = 0.04

    garen.current_gold = 1550.0
    eng.step(Action.SHOP_MR, Action.HOLD_SPACE)
    assert garen.has_item(4401)
    assert not garen.has_item(3211)

    # Force of Nature Steadfast stacks ONLY on magic damage, NOT physical damage
    mr_base_fon = garen.total_mr()
    ms_base_fon = garen.move_speed_norm()
    eng._deal_damage_to_champ(1, garen, 40.0, damage_type="physical")
    assert garen.fon_stacks == 0
    assert math.isclose(garen.total_mr(), mr_base_fon, rel_tol=1e-6)
    for _ in range(6):
        eng._deal_damage_to_champ(1, garen, 30.0, damage_type="magic")
    assert garen.fon_stacks == 6
    assert math.isclose(garen.total_mr(), mr_base_fon + 60.0, rel_tol=1e-4)
    assert garen.move_speed_norm() > ms_base_fon

    # Tenacity reduces Teemo Q Blind but does NOT reduce airborne knockups (Aatrox Q sweet-spot)
    eng_aa = TopLaneSimEngine(blue_champ="Garen", red_champ="Aatrox", seed=402)
    g2, a2 = eng_aa.champs[0], eng_aa.champs[1]
    g2.items.append(3111)  # Mercury's Treads (30% tenacity)
    g2.pos, g2.lat = 0.500, 0.0
    a2.pos, a2.lat = 0.545, 0.0  # distance 0.045 -> Aatrox Q1 sweet-spot (0.036..0.056)
    a2.q_cd = 0.0
    eng_aa._cast_q(a2, g2)
    eng_aa._step_champ_timers_and_dots(a2, g2, 0.60)
    assert math.isclose(g2.suppress_rem, 0.25, rel_tol=1e-4)  # knockup immune to tenacity
    assert math.isclose(g2.slow_rem, 0.35 * 0.70, rel_tol=1e-4)  # slow reduced by tenacity

    # Liandry's Torment burn + Black Cleaver armor shred + Doran's Ring mana regen
    teemo.items.append(6653)
    garen.liandry_dot_rem = 0.0
    eng._deal_damage_to_champ(1, garen, 50.0, damage_type="magic")
    assert garen.liandry_dot_rem >= 3.0
    garen.items.append(3071)
    ar_before_bc = teemo.total_armor()
    eng._deal_damage_to_champ(0, teemo, 40.0, damage_type="physical")
    assert teemo.cleaver_shred_rem >= 4.0
    assert math.isclose(teemo.total_armor(), ar_before_bc * 0.76, rel_tol=1e-4)

    # SHOP_ANTIHEAL without armor components -> Executioner's Calling (3123) + physical GW proc
    garen.current_gold = 800.0
    eng.step(Action.SHOP_ANTIHEAL, Action.HOLD_SPACE)
    assert garen.has_item(3123)
    assert garen.has_grievous_item() is True
    teemo.grievous_rem = 0.0
    eng._deal_damage_to_champ(0, teemo, 40.0, damage_type="physical")
    assert teemo.grievous_rem >= 3.0

    # Playbook reports build branch breakdown and ward stats
    def make_eng(s: int) -> TopLaneSimEngine:
        return TopLaneMatchupEnv(blue_champ="Garen", red_champ="Teemo", seed=s).engine

    pb_path = tmp_path / "v3_playbook.md"
    report = generate_matchup_playbook(
        make_eng,
        ScriptedPolicy("Garen", profile="standard", seed=1),
        ScriptedPolicy("Teemo", profile="standard", seed=2),
        n_episodes=2,
        base_seed=600,
        blue_label="RL Garen",
        red_label="Scripted Teemo",
        output_path=pb_path,
    )
    assert pb_path.is_file()
    assert "ビルド分岐選択比率" in report
    assert "ブッシュワード使用回数" in report


def test_aatrox_qe_simultaneous_and_eq_lock() -> None:
    eng = TopLaneSimEngine(
        blue_champ="Garen",
        red_champ="Aatrox",
        record_replay=True,
        seed=501,
    )
    garen, aatrox = eng.champs[0], eng.champs[1]
    eng._grant_xp(aatrox, 700)  # Lv3 (Q/W/E unlocked)

    # 1. Standalone E dash locks Q for 0.25s (EQ cannot cancel into immediate Q)
    garen.pos, garen.lat = 0.48, 0.0
    aatrox.pos, aatrox.lat = 0.54, 0.0
    aatrox.q_cd = 0.0
    aatrox.e_cd = 0.0
    eng._cast_e(aatrox, garen)
    assert aatrox.e_cd > 0.0
    assert aatrox.q_cd >= 0.25
    hp_after_e = garen.hp
    eng._cast_q(aatrox, garen)
    assert garen.hp == hp_after_e  # Q blocked during E dash lock!

    # 2. Simultaneous QE: dashes during Q1 0.6s windup to hit sweet-spot even when target sidesteps
    aatrox.q_cd = 0.0
    aatrox.e_cd = 0.0
    aatrox.aatrox_q_stage = 0
    aatrox.pos, aatrox.lat = 0.560, 0.0
    # Simulate Garen sidestepping from lat=0.0 -> lat=0.70 during the subtick
    eng._subtick_start_pos = [(0.500, 0.0), (0.560, 0.0)]
    garen.pos, garen.lat = 0.500, 0.70
    hp_before_qe = garen.hp
    eng._pending_events.clear()
    eng._cast_q_aatrox(aatrox, garen, with_e_dash=True)
    eng._subtick_start_pos = None
    assert aatrox.aatrox_q_cast_rem > 0.0 and garen.hp == hp_before_qe
    eng._step_champ_timers_and_dots(aatrox, garen, 0.65)

    assert aatrox.q_cd > 0.0 and aatrox.e_cd > 0.0
    assert garen.hp < hp_before_qe
    assert garen.suppress_rem >= 0.25  # sweet-spot knockup landed via QE tracking!
    cast_evs = [ev for ev in eng._pending_events if ev.get("type") == "cast"]
    assert len(cast_evs) == 2
    assert {ev["skill"] for ev in cast_evs} == {"Q1", "E"}
    assert all(ev.get("qe_combo") is True for ev in cast_evs)


def test_v3_dt_04_replay_rounding_and_red_rl_shop(tmp_path: Path) -> None:
    # 1. Replay frame timestamps round to 2 decimals so dt=0.4 and dt=0.25 play at uniform speed
    for dt_val, expected_ts in (
        (0.4, [60.4, 60.8, 61.2, 61.6, 62.0]),
        (0.25, [60.25, 60.5, 60.75, 61.0, 61.25]),
    ):
        eng_dt = TopLaneSimEngine(decision_dt=dt_val, frame_stack=3, record_replay=True, seed=601)
        for _ in range(5):
            eng_dt.step(Action.HOLD_SPACE, Action.HOLD_SPACE)
        ts = [fr["t"] for fr in eng_dt.replay_frames]
        assert ts == expected_ts
        for a, b in zip(ts, ts[1:]):
            assert math.isclose(b - a, dt_val, abs_tol=1e-6)

    # Full 14-minute rollout at dt=0.4 terminates cleanly at 840.0s (no float-drift overshoot)
    eng_full = TopLaneSimEngine(decision_dt=0.4, frame_stack=3, seed=602)
    steps = 0
    done = False
    while not done:
        _, _, term, trunc, info = eng_full.step(Action.HOLD_SPACE, Action.HOLD_SPACE)
        steps += 1
        done = term or trunc
    assert steps == 1950
    assert math.isclose(eng_full.t, 840.0, abs_tol=1e-6)
    assert info["t"] == 840.0

    # 2. Default env keeps Scripted Red on standard mode; explicit red_build_mode="rl" unlocks Red SHOP_*
    env_std = TopLaneMatchupEnv(blue_champ="Garen", red_champ="Ambessa", seed=603)
    assert env_std.engine.champs[0].manual_shop is True
    assert env_std.engine.champs[1].manual_shop is False

    for rc, exp_offense_id in (
        ("Ambessa", 3133),  # Caulfield's Warhammer (1050g)
        ("KSante", 3067),   # Kindlegem (800g)
        ("Aatrox", 3133),   # Caulfield's Warhammer (1050g)
        ("Teemo", 3020),    # Sorcerer's Shoes (1100g)
    ):
        env_rl = TopLaneMatchupEnv(
            agent_side=1,
            blue_champ="Garen",
            red_champ=rc,
            blue_build_mode="rl",
            red_build_mode="rl",
            decision_dt=0.4,
            frame_stack=3,
            seed=604,
        )
        eng = env_rl.engine
        eng.record_replay = True
        red = eng.champs[1]
        assert red.manual_shop is True
        red.current_gold = 1200.0
        items_before = list(red.items)
        eng._complete_recall_and_shop(red, from_channel=True)
        assert red.at_fountain()
        assert red.items == items_before  # no auto-buy in RL mode

        mask_r = eng.get_action_mask(1)
        assert mask_r[Action.RECALL] is False
        assert mask_r[Action.SHOP_OFFENSE] is True

        eng.step(Action.HOLD_SPACE, Action.SHOP_OFFENSE, agent_side=1)
        assert red.has_item(exp_offense_id)
        assert red.shop_branch_counts.get("offense", 0) == 1
        assert any(
            ev.get("type") == "shop_buy" and ev.get("side") == 1 and ev.get("branch") == "offense"
            for fr in eng.replay_frames
            for ev in fr.get("events", [])
        )

    # 3. Playbook with red_build_mode="rl" reports RL branch ratios for both Blue and Red
    def make_both_rl(s: int) -> TopLaneSimEngine:
        return TopLaneMatchupEnv(
            blue_champ="Garen",
            red_champ="Ambessa",
            blue_build_mode="rl",
            red_build_mode="rl",
            decision_dt=0.4,
            frame_stack=3,
            seed=s,
        ).engine

    pb_path = tmp_path / "both_rl_playbook.md"
    report = generate_matchup_playbook(
        make_both_rl,
        ScriptedPolicy("Garen", profile="standard", seed=1),
        ScriptedPolicy("Ambessa", profile="standard", seed=2),
        n_episodes=2,
        base_seed=700,
        blue_label="PPO Garen",
        red_label="PPO Ambessa",
        output_path=pb_path,
    )
    assert pb_path.is_file()
    assert report.count("ビルド分岐選択比率") == 2
    assert "固定ビルドパス（自動購入）" not in report


def test_replay_3d_aa_range_rings(tmp_path: Path) -> None:
    # Melee vs Ranged (Garen vs Teemo) exports exact aa_range per frame
    eng = TopLaneSimEngine(blue_champ="Garen", red_champ="Teemo", seed=501, record_replay=True)
    eng.step(Action.HOLD_SPACE, Action.HOLD_SPACE)
    assert len(eng.replay_frames) > 0
    fr = eng.replay_frames[-1]
    assert math.isclose(fr["champs"][0]["aa_range"], 0.022, abs_tol=1e-4)
    assert math.isclose(fr["champs"][1]["aa_range"], 0.045, abs_tol=1e-4)

    # Ambessa empowered AA dynamically expands aa_range in replay frames
    eng_amb = TopLaneSimEngine(blue_champ="Garen", red_champ="Ambessa", seed=502, record_replay=True)
    eng_amb.champs[1].ambessa_passive_charges = 1
    eng_amb._snapshot_replay_frame(int(Action.HOLD_SPACE), int(Action.HOLD_SPACE))
    assert math.isclose(eng_amb.replay_frames[-1]["champs"][1]["aa_range"], 0.040, abs_tol=1e-4)

    out_3d = tmp_path / "aa_range_3d.html"
    replay_payload = {
        "meta": {"blue_champ": "Garen", "red_champ": "Teemo", "sim_version": SIM_VERSION},
        "action_names": [],
        "items": {},
        "frames": eng.replay_frames,
    }
    render_replay_3d_html(replay_payload, out_3d)
    html_txt = out_3d.read_text(encoding="utf-8")
    for marker in ("aaRangeRing", "updateChampAaRangeRing", "btn-aa-range", "AA Range: ON"):
        assert marker in html_txt


def test_ambessa_rebalance_eclipse_cd_and_w_range() -> None:
    from toplane_sim.mechanics import AMBESSA_W_RANGE

    # 1. Ambessa authentic LoL energy regen (10/s) and level-scaled passive AA energy restore
    assert DEFAULT_CHAMPION_STATS["Ambessa"].resource_regen_per_sec == 10.0
    parsed_energy = parse_ddragon_champion_stats(
        "Ambessa",
        {
            "key": "799",
            "partype": "Energy",
            "stats": {
                "hp": 630, "hpperlevel": 110, "hpregen": 7.5, "hpregenperlevel": 0.75,
                "mp": 200, "mpregen": 50, "attackdamage": 63, "attackdamageperlevel": 3.0,
                "attackspeed": 0.625, "attackspeedperlevel": 2.5,
                "armor": 35, "armorperlevel": 4.9, "spellblock": 32, "spellblockperlevel": 2.05,
                "movespeed": 335, "attackrange": 125,
            },
        },
    )
    assert parsed_energy.resource_regen_per_sec == 10.0

    eng = TopLaneSimEngine(blue_champ="Garen", red_champ="Ambessa", seed=701)
    garen, ambessa = eng.champs[0], eng.champs[1]
    garen.pos, ambessa.pos = 0.500, 0.515
    for lvl, expected_restore in ((1, 40.0), (6, 50.0), (11, 60.0)):
        ambessa.level = lvl
        ambessa.resource = 50.0
        ambessa.ambessa_passive_charges = 1
        ambessa.aa_cd = 0.0
        garen.hp = garen.max_hp
        eng._perform_aa(ambessa, garen, None, 0.4)
        assert math.isclose(ambessa.resource, 50.0 + expected_restore, abs_tol=1e-6)

    # 2. Eclipse (6692) enforces 6.0s cooldown on both Ambessa and Aatrox (no 3x combo proc)
    ambessa.items.append(6692)
    ambessa.eclipse_cd = 0.0
    ambessa.shield = 0.0
    garen.hp = garen.max_hp
    eng._apply_eclipse_proc(ambessa, garen)
    assert math.isclose(ambessa.eclipse_cd, 6.0, abs_tol=1e-6)
    hp_after_first = garen.hp
    assert hp_after_first < garen.max_hp
    # Immediate second proc in the same combo must be blocked by cooldown
    ambessa.shield = 0.0
    eng._apply_eclipse_proc(ambessa, garen)
    assert math.isclose(garen.hp, hp_after_first, abs_tol=1e-6)
    assert ambessa.shield == 0.0
    # After 6.0s decay, Eclipse can proc again
    eng._step_champ_timers_and_dots(ambessa, garen, 6.0)
    assert ambessa.eclipse_cd == 0.0
    eng._apply_eclipse_proc(ambessa, garen)
    assert math.isclose(ambessa.eclipse_cd, 6.0, abs_tol=1e-6)
    assert garen.hp < hp_after_first

    eng_aa = TopLaneSimEngine(blue_champ="Garen", red_champ="Aatrox", seed=702)
    g_aa, aatrox = eng_aa.champs[0], eng_aa.champs[1]
    aatrox.items.append(6692)
    aatrox.q_rank = 1
    aatrox.q_cd = 0.0
    g_aa.pos, aatrox.pos = 0.500, 0.545
    eng_aa._cast_q(aatrox, g_aa)
    eng_aa._step_champ_timers_and_dots(aatrox, g_aa, 0.60)
    assert math.isclose(aatrox.eclipse_cd, 6.0, abs_tol=1e-6)

    # 3. Ambessa W counter-slam respects AMBESSA_W_RANGE (no global counter vs distant attacks)
    eng_w = TopLaneSimEngine(blue_champ="Garen", red_champ="Ambessa", seed=703)
    gw, aw = eng_w.champs[0], eng_w.champs[1]
    aw.w_rank = 1
    aw.resource = 200.0
    gw.pos, aw.pos = 0.400, 0.500  # distance 0.100 > AMBESSA_W_RANGE
    assert abs(gw.pos - aw.pos) > AMBESSA_W_RANGE
    eng_w._cast_w(aw)
    assert aw.w_counter_ready is True
    gw_hp_before = gw.hp
    eng_w._deal_damage_to_champ(0, aw, 50.0, damage_type="physical")
    assert gw.hp == gw_hp_before
    assert aw.w_counter_ready is True
    # Moving into AMBESSA_W_RANGE triggers the counter-slam
    gw.pos = aw.pos - (AMBESSA_W_RANGE * 0.5)
    eng_w._deal_damage_to_champ(0, aw, 50.0, damage_type="physical")
    assert gw.hp < gw_hp_before
    assert aw.w_counter_ready is False


def test_aatrox_replay_q123_sweetspot_and_w_tether_vfx(tmp_path: Path) -> None:
    eng = TopLaneSimEngine(
        blue_champ="Garen",
        red_champ="Aatrox",
        blue_runes=RUNE_PRESETS["none"],
        red_runes=RUNE_PRESETS["none"],
        seed=704,
        record_replay=True,
    )
    garen, aatrox = eng.champs[0], eng.champs[1]
    eng._grant_xp(garen, 2500)
    eng._grant_xp(aatrox, 2500)

    # Q1 -> Q2 -> Q3 cast events include facing, exact range, and sweet-spot bounds
    aatrox.lat = 0.0
    garen.lat = 0.25
    q_cases = [
        ("Q1", 0.545, 0.500, 0.056, 0.036, 0.056),
        ("Q2", 0.535, 0.500, 0.048, 0.028, 0.048),
        ("Q3", 0.520, 0.500, 0.034, 0.0, 0.0125),
    ]
    for skill, a_pos, g_pos, exp_r, exp_min, exp_max in q_cases:
        aatrox.q_cd = 0.0
        aatrox.pos, garen.pos = a_pos, g_pos
        aatrox.lat = garen.lat = 0.0
        eng._cast_q(aatrox, garen)
        eng._step_champ_timers_and_dots(aatrox, garen, 0.60)
        ev = next(e for e in reversed(eng._pending_events) if e.get("type") == "cast")
        assert ev["skill"] == skill
        assert "facing" in ev
        assert math.isclose(ev["q_range"], exp_r, abs_tol=1e-6)
        assert math.isclose(ev["sweet_min"], exp_min, abs_tol=1e-6)
        assert math.isclose(ev["sweet_max"], exp_max, abs_tol=1e-6)
        assert ev["sweet_spot"] is True
        if skill == "Q3":
            assert math.isclose(ev["q_center_offset"], 0.013, abs_tol=1e-6)
            assert math.isclose(ev["q_radius"], 0.021, abs_tol=1e-6)
        eng._snapshot_replay_frame(int(Action.HOLD_SPACE), int(Action.TRADE_Q))
        if skill == "Q1":
            assert eng.replay_frames[-1]["champs"][1]["q_stage"] == 1
        elif skill == "Q2":
            assert eng.replay_frames[-1]["champs"][1]["q_stage"] == 2
        else:
            assert eng.replay_frames[-1]["champs"][1]["q_stage"] == 0

    # W cast (hit) -> frame snapshot exposes live tether -> w_pull event
    aatrox.w_cd = 0.0
    aatrox.pos, garen.pos = 0.540, 0.500
    aatrox.lat, garen.lat = 0.0, 0.25
    eng._cast_w(aatrox)
    w_ev = next(e for e in reversed(eng._pending_events) if e.get("type") == "cast" and e.get("skill") == "W")
    assert w_ev.get("phase") == "windup" and "facing" in w_ev
    assert math.isclose(w_ev["w_range"], 0.058, abs_tol=1e-6)
    eng._step_champ_timers_and_dots(aatrox, garen, 0.25)
    eng._step_champ_timers_and_dots(aatrox, garen, 0.45)
    w_hit = next(e for e in reversed(eng._pending_events) if e.get("type") == "w_hit")
    assert math.isclose(w_hit["anchor_pos"], 0.500, abs_tol=1e-4)
    assert math.isclose(w_hit["anchor_lat"], 0.25, abs_tol=1e-3)
    eng._snapshot_replay_frame(int(Action.HOLD_SPACE), int(Action.DEFENSIVE_W))
    aatrox_fr = eng.replay_frames[-1]["champs"][1]
    assert aatrox_fr["w_tether"] > 1.0
    assert math.isclose(aatrox_fr["w_anchor"], 0.500, abs_tol=1e-4)
    assert math.isclose(aatrox_fr["w_anchor_lat"], 0.25, abs_tol=1e-3)
    assert "w_tether" not in eng.replay_frames[-1]["champs"][0]

    garen.pos = 0.515
    eng._step_champ_timers_and_dots(aatrox, garen, 1.6)
    assert any(e.get("type") == "w_pull" for e in eng._pending_events)
    eng._snapshot_replay_frame(int(Action.HOLD_SPACE), int(Action.HOLD_SPACE))

    # W cast (hit) -> escape past 0.036 -> w_break event
    aatrox.w_cd = 0.0
    aatrox.pos, garen.pos = 0.540, 0.500
    aatrox.lat, garen.lat = 0.0, -0.10
    eng._cast_w(aatrox)
    eng._step_champ_timers_and_dots(aatrox, garen, 0.25)
    eng._step_champ_timers_and_dots(aatrox, garen, 0.45)
    eng._pending_events.clear()
    garen.pos = 0.450  # > 0.036 from anchor 0.500
    eng._step_champ_timers_and_dots(aatrox, garen, 1.6)
    assert any(e.get("type") == "w_break" for e in eng._pending_events)
    eng._snapshot_replay_frame(int(Action.HOLD_SPACE), int(Action.HOLD_SPACE))

    # W cast (whiff out of range) logs w_miss
    aatrox.w_cd = 0.0
    aatrox.pos, garen.pos = 0.600, 0.500
    eng._cast_w(aatrox)
    eng._step_champ_timers_and_dots(aatrox, garen, 0.25)
    eng._step_champ_timers_and_dots(aatrox, garen, 0.60)
    w_miss = next(e for e in reversed(eng._pending_events) if e.get("type") == "w_miss")
    assert "anchor_pos" not in w_miss
    eng._snapshot_replay_frame(int(Action.HOLD_SPACE), int(Action.DEFENSIVE_W))

    out_3d = tmp_path / "aatrox_vfx_3d.html"
    replay_payload = {
        "meta": {"blue_champ": "Garen", "red_champ": "Aatrox", "sim_version": SIM_VERSION},
        "action_names": [],
        "items": {},
        "frames": eng.replay_frames,
    }
    render_replay_3d_html(replay_payload, out_3d)
    html_txt = out_3d.read_text(encoding="utf-8")
    for marker in (
        "spawnAatroxQVfx",
        "spawnAatroxWCastVfx",
        "updateAatroxWTether",
        "spawnAatroxWPullVfx",
        "spawnAatroxWBreakVfx",
        "AATROX_Q_DEFAULTS",
        "CHAINED",
        "PASSIVE_META",
        "ddPassiveImg",
        "computePassiveState",
        "passiveAuraGroup",
        "P強化AA",
        "P回復中",
    ):
        assert marker in html_txt
    assert "SOLO KILL" not in html_txt


def test_replay_3d_passives_and_q3_outer_vs_sweetspot(tmp_path: Path) -> None:
    eng = TopLaneSimEngine(
        blue_champ="Garen",
        red_champ="Aatrox",
        blue_runes=RUNE_PRESETS["none"],
        red_runes=RUNE_PRESETS["none"],
        seed=705,
        record_replay=True,
    )
    garen, aatrox = eng.champs[0], eng.champs[1]
    eng._grant_xp(garen, 2500)
    eng._grant_xp(aatrox, 2500)

    # 1. Aatrox Q3 outer non-sweetspot hit (dist 0.030 ahead -> 0.017 from center 0.013 -> > 0.0125, <= 0.021)
    aatrox.aatrox_q_stage = 2
    aatrox.q_cd = 0.0
    aatrox.pos, garen.pos = 0.530, 0.500
    aatrox.lat = garen.lat = 0.0
    eng._cast_q(aatrox, garen)
    eng._step_champ_timers_and_dots(aatrox, garen, 0.65)
    q3_outer = next(e for e in reversed(eng._pending_events) if e.get("type") == "cast")
    assert q3_outer["skill"] == "Q3"
    assert q3_outer["hit"] is True and q3_outer["sweet_spot"] is False

    # 2. Aatrox passive ready -> proc AA logs passive_proc=True and transitions frame passive state to cd
    aatrox.aatrox_passive_cd = 0.0
    garen.passive_ooc_timer = 9.0
    garen.hp = garen.max_hp * 0.6
    eng._snapshot_replay_frame(int(Action.HOLD_SPACE), int(Action.HOLD_SPACE))
    fr_before = eng.replay_frames[-1]
    assert fr_before["champs"][1]["passive"]["state"] == "ready"
    assert fr_before["champs"][0]["passive"]["state"] == "active"

    aatrox.pos, garen.pos = 0.515, 0.500
    aatrox.aa_cd = 0.0
    eng._pending_events.clear()
    eng._perform_aa(aatrox, garen, None, dt=0.25)
    aa_ev = next(e for e in eng._pending_events if e.get("type") == "aa")
    assert aa_ev["empowered"] is True and aa_ev.get("passive_proc") is True
    eng._snapshot_replay_frame(int(Action.HOLD_SPACE), int(Action.POKE_AA))
    fr_after = eng.replay_frames[-1]
    assert fr_after["champs"][1]["passive"]["state"] == "cd"
    assert fr_after["champs"][1]["passive"]["cd"] >= 12.0
    # Garen took champion damage -> Perseverance interrupted (on 8s OOC cooldown)
    assert fr_after["champs"][0]["passive"]["state"] == "cd"
    assert fr_after["champs"][0]["passive"]["cd"] >= 7.5

    # Full-HP Garen with OOC >= 8s reports "ready" (not actively healing)
    garen.passive_ooc_timer = 8.5
    garen.hp = garen.max_hp
    eng._snapshot_replay_frame(int(Action.HOLD_SPACE), int(Action.HOLD_SPACE))
    assert eng.replay_frames[-1]["champs"][0]["passive"]["state"] == "ready"

    out_3d = tmp_path / "passives_3d.html"
    render_replay_3d_html(
        {
            "meta": {"blue_champ": "Garen", "red_champ": "Aatrox", "sim_version": SIM_VERSION},
            "action_names": [],
            "items": {},
            "frames": eng.replay_frames,
        },
        out_3d,
    )
    html_txt = out_3d.read_text(encoding="utf-8")
    assert "SOLO KILL" not in html_txt
    assert "PASSIVE AA" in html_txt


def test_minion_engages_uncontested_enemy_champ_and_chases_aggro() -> None:
    eng = TopLaneSimEngine(
        blue_champ="Garen",
        red_champ="Aatrox",
        blue_runes=RUNE_PRESETS["none"],
        red_runes=RUNE_PRESETS["none"],
        seed=706,
        record_replay=True,
    )
    garen, aatrox = eng.champs[0], eng.champs[1]
    garen.pos, garen.lat = 0.30, 0.0
    aatrox.pos, aatrox.lat = 0.54, 0.0
    start_hp = aatrox.hp

    blue_melee = MinionEntity(
        uid=8001,
        side=0,
        kind="melee",
        pos=0.51,
        lat=0.0,
        hp=450.0,
        max_hp=450.0,
        ad=12.0,
        attack_range=0.018,
        gold_value=21,
        xp_value=60,
    )
    blue_caster = MinionEntity(
        uid=8002,
        side=0,
        kind="caster",
        pos=0.50,
        lat=0.0,
        hp=290.0,
        max_hp=290.0,
        ad=24.0,
        attack_range=0.046,
        gold_value=14,
        xp_value=30,
    )
    eng.minions = [blue_melee, blue_caster]

    # 1. With no Red minions nearby, Blue minions stop to engage/attack Aatrox instead of walking past him
    for _ in range(4):
        eng._step_minions_and_turrets(0.4)
    assert aatrox.hp < start_hp
    assert blue_caster.pos == 0.50  # caster stopped in attack range rather than walking past
    assert blue_melee.pos <= aatrox.pos + 0.005
    assert blue_caster.aggro_target == "champ"
    assert blue_melee.aggro_target == "champ"

    # 2. Once an allied Red minion arrives in acquisition range, passive wave-tank targeting switches back to minions
    red_melee = MinionEntity(
        uid=8003,
        side=1,
        kind="melee",
        pos=0.545,
        lat=0.0,
        hp=450.0,
        max_hp=450.0,
        ad=12.0,
        attack_range=0.018,
        gold_value=21,
        xp_value=60,
    )
    eng.minions.append(red_melee)
    eng._step_minions_and_turrets(0.4)
    assert blue_caster.aggro_target == "minion"
    assert blue_melee.aggro_target == "minion"

    # 3. Active call-for-help aggro chases an enemy champion behind the minion within leash range
    chaser = MinionEntity(
        uid=8004,
        side=0,
        kind="melee",
        pos=0.52,
        lat=0.0,
        hp=450.0,
        max_hp=450.0,
        ad=12.0,
        attack_range=0.018,
        gold_value=21,
        xp_value=60,
        aggro_target="champ",
        aggro_timer=2.5,
    )
    aatrox.pos, aatrox.lat = 0.47, 0.25
    eng.minions = [chaser]
    eng._step_minions_and_turrets(0.4)
    assert chaser.pos < 0.52
    assert chaser.lat > 0.0
    assert chaser.aggro_target == "champ"

    # 4. Enemy champion hidden in an unwarded bush is NOT acquired by uncontested minions
    aatrox.pos, aatrox.lat = 0.50, -0.78
    aatrox.bush_reveal_rem = 0.0
    hp_in_bush = aatrox.hp
    walker = MinionEntity(
        uid=8005,
        side=0,
        kind="caster",
        pos=0.50,
        lat=0.0,
        hp=290.0,
        max_hp=290.0,
        ad=24.0,
        attack_range=0.046,
        gold_value=14,
        xp_value=30,
    )
    eng.minions = [walker]
    eng._step_minions_and_turrets(0.4)
    assert walker.pos > 0.50
    assert walker.aggro_target == "minion"
    assert aatrox.hp == hp_in_bush


def test_aatrox_sweetspot_knockup_metadata_and_3d_replay_vfx(tmp_path: Path) -> None:
    eng = TopLaneSimEngine(
        blue_champ="Garen",
        red_champ="Aatrox",
        blue_runes=RUNE_PRESETS["none"],
        red_runes=RUNE_PRESETS["none"],
        seed=707,
        record_replay=True,
    )
    garen, aatrox = eng.champs[0], eng.champs[1]
    eng._grant_xp(garen, 2500)
    eng._grant_xp(aatrox, 2500)

    # Sweet-spot Q1 logs knockup=0.25 and sets suppress on Garen's frame snapshot
    aatrox.pos, garen.pos = 0.545, 0.500
    aatrox.lat = garen.lat = 0.0
    aatrox.q_cd = 0.0
    eng._cast_q(aatrox, garen)
    eng._step_champ_timers_and_dots(aatrox, garen, 0.65)
    q1_ev = next(e for e in reversed(eng._pending_events) if e.get("type") == "cast")
    assert q1_ev["sweet_spot"] is True
    assert math.isclose(q1_ev["knockup"], 0.25, abs_tol=1e-6)
    eng._snapshot_replay_frame(int(Action.HOLD_SPACE), int(Action.TRADE_Q))
    assert eng.replay_frames[-1]["champs"][0]["suppress"] >= 0.24

    # Outer non-sweetspot Q3 does NOT log knockup
    aatrox.aatrox_q_stage = 2
    aatrox.q_cd = 0.0
    aatrox.pos, garen.pos = 0.530, 0.500
    eng._pending_events.clear()
    eng._cast_q(aatrox, garen)
    eng._step_champ_timers_and_dots(aatrox, garen, 0.65)
    q3_ev = next(e for e in reversed(eng._pending_events) if e.get("type") == "cast")
    assert q3_ev["hit"] is True and q3_ev["sweet_spot"] is False
    assert "knockup" not in q3_ev
    eng._snapshot_replay_frame(int(Action.HOLD_SPACE), int(Action.TRADE_Q))

    out_3d = tmp_path / "knockup_3d.html"
    render_replay_3d_html(
        {
            "meta": {"blue_champ": "Garen", "red_champ": "Aatrox", "sim_version": SIM_VERSION},
            "action_names": [],
            "items": {},
            "frames": eng.replay_frames,
        },
        out_3d,
    )
    html_txt = out_3d.read_text(encoding="utf-8")
    for marker in (
        "spawnKnockupVfx",
        "triggerKnockup",
        "knockupTimer",
        "oh-cc-pill",
        "AIRBORNE",
    ):
        assert marker in html_txt


def test_live_play_human_controls_aimed_skills_shop_and_http_api(tmp_path: Path) -> None:
    import json as _json
    import threading
    import urllib.request
    from toplane_sim import (
        LiveMatchSession,
        ScriptedPolicy,
        create_live_play_server,
        render_live_play_html,
    )

    # 1. Human as Red Aatrox vs Scripted Blue Garen: right-click move, aimed Q1 sweet-spot knockup, aimed E dash, attack-minion
    eng = TopLaneSimEngine(
        blue_champ="Garen",
        red_champ="Aatrox",
        blue_runes=RUNE_PRESETS["none"],
        red_runes=RUNE_PRESETS["none"],
        seed=708,
        record_replay=True,
    )
    ai_pol = ScriptedPolicy("Garen", profile="passive_farmer", seed=709)
    session = LiveMatchSession(
        eng,
        ai_pol,
        human_side=1,
        human_label="You (Aatrox)",
        ai_label="Scripted Garen",
        sub_dt=0.08,
        save_dir=tmp_path,
    )
    garen, aatrox = eng.champs[0], eng.champs[1]
    assert aatrox.unspent_skill_points == 1
    assert aatrox.q_rank == 0 and aatrox.e_rank == 0
    eng._grant_xp(aatrox, 1200)
    assert aatrox.unspent_skill_points >= 3
    assert session.apply_human_command({"cmd": "level_up", "skill": "Q"})["ok"] is True
    assert session.apply_human_command({"cmd": "level_up", "skill": "E"})["ok"] is True

    # Right-click move moves Aatrox toward target (pos, lat)
    aatrox.pos, aatrox.lat = 0.55, 0.0
    garen.pos, garen.lat = 0.30, 0.0
    session.apply_human_command({"cmd": "move", "pos": 0.50, "lat": 0.40})
    for _ in range(3):
        session.step_tick()
    assert aatrox.pos < 0.55
    assert aatrox.lat > 0.0

    # Aimed Aatrox Q1 has 0.6s windup telegraph before impacting at sweet-spot distance
    aatrox.pos, aatrox.lat = 0.545, 0.0
    garen.pos, garen.lat = 0.500, 0.0
    aatrox.q_cd = 0.0
    aatrox.aatrox_q_stage = 0
    garen_hp_before = garen.hp
    session.apply_human_command({"cmd": "cast_q", "pos": 0.500, "lat": 0.0})
    pkt0 = session.step_tick()
    assert aatrox.aatrox_q_cast_rem > 0.0
    assert garen.hp == garen_hp_before  # Telegraphing, not yet impacted
    assert pkt0["frame"]["champs"][1]["q_cast"] > 0.0
    q_ev = None
    for _ in range(10):
        garen.pos, garen.lat = 0.500, 0.0  # Keep dummy in sweet-spot during windup
        pkt = session.step_tick()
        q_ev = next((e for e in pkt["frame"]["events"] if e.get("type") == "cast" and e.get("side") == 1 and e.get("skill") == "Q1"), None)
        if q_ev is not None:
            break
    assert q_ev is not None
    assert garen.hp < garen_hp_before
    assert q_ev["skill"] == "Q1" and q_ev["sweet_spot"] is True
    assert math.isclose(q_ev["knockup"], 0.25, abs_tol=1e-6)

    # Aimed Aatrox E dashes toward cursor direction (+lat)
    aatrox.e_cd = 0.0
    aatrox.pos, aatrox.lat = 0.54, 0.0
    session.apply_human_command({"cmd": "cast_e", "pos": 0.54, "lat": 0.90})
    session.step_tick()
    assert aatrox.lat > 0.15

    # Aimed attack_minion targets specific minion UID
    m_tgt = MinionEntity(
        uid=9100,
        side=0,
        kind="melee",
        pos=0.525,
        lat=0.0,
        hp=300.0,
        max_hp=450.0,
        ad=12.0,
        attack_range=0.018,
        gold_value=21,
        xp_value=60,
    )
    aatrox.pos, aatrox.lat = 0.535, 0.0
    aatrox.aa_cd = 0.0
    eng.minions = [m_tgt]
    session.apply_human_command({"cmd": "attack_minion", "uid": 9100})
    session.step_tick()
    assert m_tgt.hp < 300.0

    # Fountain manual shop purchase works via command
    aatrox.pos, aatrox.lat = 0.96, 0.0
    aatrox.current_gold = 1200.0
    items_before = len(aatrox.items)
    session.apply_human_command({"cmd": "shop", "branch": "offense"})
    session.step_tick()
    assert len(aatrox.items) >= items_before
    assert aatrox.current_gold < 1200.0

    # Rendered live HTML + Save Replay + local HTTP server endpoints
    live_html = render_live_play_html(session, title="Live Test")
    for marker in ("worldToLane", "EventSource", "/api/stream", "/api/input", "spawnClickMarkerVfx", "LIVE_CFG"):
        assert marker in live_html

    saved_path = session.save_replay_html(tmp_path)
    assert saved_path.is_file()
    assert "spawnKnockupVfx" in saved_path.read_text(encoding="utf-8")

    server = create_live_play_server(session, host="127.0.0.1", port=0, title="HTTP Live Test")
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=3) as resp:
            assert resp.status == 200
            st = _json.loads(resp.read().decode("utf-8"))
            assert st["live"]["human_side"] == 1
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/input",
            data=_json.dumps({"cmd": "stop"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=3) as resp:
            assert resp.status == 200
            assert _json.loads(resp.read().decode("utf-8"))["ok"] is True
    finally:
        server.shutdown()
        server.server_close()


def test_aatrox_q_windup_dodge_qe_and_live_minimal_overhead(tmp_path: Path) -> None:
    """Aatrox Q has 0.6s windup that can be sidestepped or repositioned with E, and live mode uses minimal LoL overhead."""
    eng = TopLaneSimEngine(
        blue_champ="Garen",
        red_champ="Aatrox",
        record_replay=True,
        seed=777,
    )
    garen, aatrox = eng.champs[0], eng.champs[1]
    eng._grant_xp(aatrox, 1200)

    # 1. Target sidesteps out of Q1 hitbox during the 0.6s windup -> Q1 misses completely
    aatrox.pos, aatrox.lat = 0.545, 0.0
    garen.pos, garen.lat = 0.500, 0.0
    aatrox.q_cd = 0.0
    aatrox.aatrox_q_stage = 0
    hp0 = garen.hp
    eng._pending_events.clear()
    eng._cast_q(aatrox, garen)
    assert aatrox.aatrox_q_cast_rem > 0.5
    assert any(e.get("type") == "cast_windup" and e.get("skill") == "Q1" for e in eng._pending_events)
    assert garen.hp == hp0
    # Garen sidesteps laterally during windup
    garen.lat = 0.80
    eng._step_champ_timers_and_dots(aatrox, garen, 0.65)
    assert aatrox.aatrox_q_cast_rem == 0.0
    assert garen.hp == hp0  # Successfully dodged!
    q1_ev = next(e for e in reversed(eng._pending_events) if e.get("type") == "cast" and e.get("skill") == "Q1")
    assert q1_ev["hit"] is False

    # 2. Live mode HTML contains minimal LoL overhead CSS rules and Aatrox Q telegraph/motion hooks
    from toplane_sim import LiveMatchSession, render_live_play_html

    ai_pol = ScriptedPolicy("Garen", profile="passive_farmer", seed=778)
    session = LiveMatchSession(
        eng,
        ai_pol,
        human_side=1,
        human_label="You (Aatrox)",
        ai_label="Scripted Garen",
        sub_dt=0.08,
        save_dir=tmp_path,
    )
    live_html = render_live_play_html(session, title="Live Minimal OH & Aatrox Q")
    for marker in (
        "#app.live-mode .oh-skills",
        "updateAatroxQTelegraph",
        "applyAatroxQMotion",
        "AATROX_Q_CAST_TIME",
    ):
        assert marker in live_html


def test_garen_q_authentic_self_buff_and_empowered_aa(tmp_path: Path) -> None:
    """Garen Q activates immediately anywhere as a self-buff (slow cleanse + MS + AA reset + 4.5s empowered AA)."""
    from toplane_sim import LiveMatchSession, ScriptedPolicy

    eng = TopLaneSimEngine(blue_champ="Garen", red_champ="Aatrox", record_replay=True, seed=901)
    ai_pol = ScriptedPolicy("Aatrox", profile="passive_farmer", seed=902)
    session = LiveMatchSession(
        eng,
        ai_pol,
        human_side=0,
        human_label="You (Garen)",
        ai_label="Scripted Aatrox",
        sub_dt=0.08,
        save_dir=tmp_path,
    )
    garen, aatrox = eng.champs[0], eng.champs[1]
    assert garen.unspent_skill_points == 1 and garen.q_rank == 0
    assert session.apply_human_command({"cmd": "level_up", "skill": "Q"})["ok"] is True
    assert garen.q_rank == 1 and garen.unspent_skill_points == 0

    # 1. Press Q far away from enemy: activates immediately with slow cleanse, MS boost, AA reset, no pending_skill
    garen.pos, garen.lat = 0.30, 0.0
    aatrox.pos, aatrox.lat = 0.70, 0.0
    garen.slow_rem = 2.0
    garen.aa_cd = 1.0
    ms_base = garen.move_speed_norm()
    session.apply_human_command({"cmd": "cast_q", "pos": 0.30, "lat": 0.0})
    pkt = session.step_tick()
    assert session.control.pending_skill is None
    assert garen.slow_rem == 0.0
    assert garen.aa_cd == 0.0
    assert garen.garen_q_buff_rem > 4.0
    assert garen.garen_q_ms_rem > 0.8
    assert garen.move_speed_norm() > ms_base * 1.25
    assert garen.q_cd > 0.0
    assert pkt["frame"]["champs"][0]["q_buff"] > 4.0

    # 2. Next AA on enemy champion within extended GAREN_Q_RANGE deals Q damage + 1.5s silence and consumes buff
    garen.pos, garen.lat = 0.500, 0.0
    aatrox.pos, aatrox.lat = 0.525, 0.0  # > MELEE_RANGE (0.022), <= GAREN_Q_RANGE (0.028)
    aatrox_hp0 = aatrox.hp
    eng._perform_aa(garen, aatrox, None, 0.08)
    assert garen.garen_q_buff_rem == 0.0
    assert aatrox.hp < aatrox_hp0 - 60.0
    assert aatrox.silence_rem > 1.0

    # 3. Empowered AA works on minions and turrets too
    garen.q_cd = 0.0
    garen.aa_cd = 0.0
    eng._cast_q(garen, aatrox)
    m = MinionEntity(
        uid=9200,
        side=1,
        kind="cannon",
        pos=0.520,
        lat=0.0,
        hp=500.0,
        max_hp=900.0,
        ad=41.0,
        attack_range=0.032,
        gold_value=60,
        xp_value=93,
    )
    eng._perform_aa(garen, None, m, 0.08)
    assert garen.garen_q_buff_rem == 0.0
    assert m.hp < 500.0 - 100.0

    # 4. Buff expires after 4.5s if unused
    garen.q_cd = 0.0
    eng._cast_q(garen, aatrox)
    assert garen.garen_q_buff_rem == 4.5
    eng._step_champ_timers_and_dots(garen, aatrox, 4.6)
    assert garen.garen_q_buff_rem == 0.0
    assert garen.garen_q_ms_rem == 0.0


def test_live_play_manual_skill_level_up_rules(tmp_path: Path) -> None:
    """Human manually chooses skills following LoL rank caps while AI continues auto-leveling."""
    from toplane_sim import LiveMatchSession, ScriptedPolicy

    eng = TopLaneSimEngine(blue_champ="Garen", red_champ="Aatrox", record_replay=True, seed=915)
    ai_pol = ScriptedPolicy("Aatrox", profile="passive_farmer", seed=916)
    session = LiveMatchSession(
        eng,
        ai_pol,
        human_side=0,
        human_label="You (Garen)",
        ai_label="Scripted Aatrox",
        sub_dt=0.08,
        save_dir=tmp_path,
    )
    garen, aatrox = eng.champs[0], eng.champs[1]

    # AI starts with Lv1 skill auto-assigned; Human starts with 1 unspent point
    assert aatrox.manual_skill_up is False and aatrox.q_rank == 1
    assert garen.manual_skill_up is True and garen.unspent_skill_points == 1
    assert (garen.q_rank, garen.w_rank, garen.e_rank, garen.r_rank) == (0, 0, 0, 0)
    assert session.apply_human_command({"cmd": "level_up", "skill": "R"})["ok"] is False
    assert session.apply_human_command({"cmd": "level_up", "skill": "E"})["ok"] is True
    assert garen.e_rank == 1 and garen.unspent_skill_points == 0

    # Lv2: gains 1 point, cannot put a 2nd point into E yet (LoL ceil(L/2) cap), can learn Q
    eng._grant_xp(garen, 280)
    assert garen.level == 2 and garen.unspent_skill_points == 1
    assert session.apply_human_command({"cmd": "level_up", "skill": "E"})["ok"] is False
    assert session.apply_human_command({"cmd": "level_up", "skill": "Q"})["ok"] is True
    assert garen.q_rank == 1 and garen.unspent_skill_points == 0

    # Lv3: can put 2nd point into E
    eng._grant_xp(garen, 380)
    assert garen.level == 3 and garen.unspent_skill_points == 1
    assert session.apply_human_command({"cmd": "level_up", "skill": "E"})["ok"] is True
    assert garen.e_rank == 2

    # Lv6: R unlocks
    eng._grant_xp(garen, 1800)
    assert garen.level == 6 and garen.unspent_skill_points == 3
    assert session.apply_human_command({"cmd": "level_up", "skill": "R"})["ok"] is True
    assert garen.r_rank == 1
    assert session.apply_human_command({"cmd": "level_up", "skill": "R"})["ok"] is False  # Rank 2 needs Lv11


def test_camille_official_lol_kit_specs_and_edge_cases(tmp_path: Path) -> None:
    """Comprehensive verification of Camille's official PC LoL mechanics (P/Q/W/E/R + Spellblade + Live/Replay)."""
    from toplane_sim import LiveMatchSession, ScriptedPolicy
    from toplane_sim.mechanics import (
        CAMILLE_E1_RANGE,
        CAMILLE_E2_BASE_RANGE,
        CAMILLE_E2_CHAMP_RANGE,
        CAMILLE_Q_RANGE,
        CAMILLE_R_RADIUS,
        CAMILLE_R_RANGE,
        CAMILLE_W_INNER_RANGE,
        CAMILLE_W_RANGE,
    )

    eng = TopLaneSimEngine(
        blue_champ="Camille",
        red_champ="Garen",
        blue_runes=RUNE_PRESETS["none"],
        red_runes=RUNE_PRESETS["none"],
        seed=950,
        record_replay=True,
    )
    cam, garen = eng.champs[0], eng.champs[1]

    # 1. Base stats & slot ID
    assert cam.stats.champion_id == 164
    assert CHAMPION_SLOT_ID["Camille"] == 5
    assert math.isclose(cam.stats.hp, 650.0)
    assert math.isclose(cam.stats.ad, 68.0)
    assert math.isclose(cam.stats.armor, 35.0)
    assert math.isclose(cam.stats.mr, 32.0)
    assert math.isclose(cam.stats.move_speed, 340.0)

    # 2. Passive (Adaptive Defenses): Physical-only shield vs Garen, ignores Magic & True, static CD
    cam.pos, cam.lat = 0.500, 0.0
    garen.pos, garen.lat = 0.515, 0.0
    cam.camille_passive_cd = 0.0
    cam.aa_cd = 0.0
    eng._perform_aa(cam, garen, None, dt=0.1)
    assert cam.camille_passive_shield_type == "physical"
    assert math.isclose(cam.camille_passive_shield, cam.max_hp * 0.10, rel_tol=1e-4)
    assert math.isclose(cam.camille_passive_cd, 14.0, rel_tol=1e-4)  # static CD
    # Magic damage bypasses physical-only shield
    sh_before = cam.camille_passive_shield
    hp_before = cam.hp
    eng._deal_damage_to_champ(1, cam, 50.0, damage_type="magic", trigger_runes=False)
    assert math.isclose(cam.camille_passive_shield, sh_before, rel_tol=1e-4)
    assert cam.hp < hp_before
    # Physical damage is absorbed by physical shield
    hp_before_phys = cam.hp
    eng._deal_damage_to_champ(1, cam, 30.0, damage_type="physical", trigger_runes=False)
    assert cam.camille_passive_shield < sh_before
    assert math.isclose(cam.hp, hp_before_phys, rel_tol=1e-4)

    # Magic-only shield vs Teemo
    eng_ap = TopLaneSimEngine(
        blue_champ="Camille",
        red_champ="Teemo",
        blue_runes=RUNE_PRESETS["none"],
        red_runes=RUNE_PRESETS["none"],
        seed=951,
    )
    cam_ap, teemo = eng_ap.champs[0], eng_ap.champs[1]
    cam_ap.pos, teemo.pos = 0.500, 0.515
    cam_ap.aa_cd = 0.0
    eng_ap._perform_aa(cam_ap, teemo, None, dt=0.1)
    assert cam_ap.camille_passive_shield_type == "magic"
    sh_ap = cam_ap.camille_passive_shield
    hp_ap = cam_ap.hp
    eng_ap._deal_damage_to_champ(1, cam_ap, 40.0, damage_type="physical", trigger_runes=False)
    assert math.isclose(cam_ap.camille_passive_shield, sh_ap, rel_tol=1e-4)
    assert cam_ap.hp < hp_ap

    # 3. Q (Precision Protocol): AA reset, +50 range, 0-mana Q2, Spellblade True Damage conversion at >=1.5s
    eng._grant_xp(cam, 2500)  # Lv6+
    eng._grant_xp(garen, 2500)
    cam.items.append(3078)  # Trinity Force (200% base AD Spellblade)
    garen.items.extend([3075, 3047])  # High armor to prove True Damage conversion bypasses armor
    cam.resource = cam.max_resource
    cam.q_cd = 0.0
    cam.aa_cd = 0.8
    cam.pos, cam.lat = 0.500, 0.0
    garen.pos, garen.lat = 0.525, 0.0  # > MELEE_RANGE (0.022), <= CAMILLE_Q_RANGE (0.028)
    mana_before_q1 = cam.resource
    eng._cast_q(cam, garen)
    assert math.isclose(cam.resource, mana_before_q1 - 25.0, abs_tol=1e-4)
    assert cam.aa_cd == 0.0  # AA reset
    assert math.isclose(cam.aa_range(), CAMILLE_Q_RANGE, abs_tol=1e-6)
    assert cam.q_cd == 0.0  # CD starts only after Q2/window expires
    assert cam.spellblade_ready is True

    # Land Q1 on minion -> opens 3.5s Q2 window
    m_q1 = MinionEntity(
        uid=9501, side=1, kind="melee", pos=0.520, lat=0.0,
        hp=400.0, max_hp=450.0, ad=12.0, attack_range=0.018, gold_value=21, xp_value=60,
    )
    eng.minions = [m_q1]
    eng._perform_aa(cam, None, m_q1, dt=0.1)
    assert cam.camille_q1_buff_rem == 0.0
    assert cam.camille_q2_window_rem > 3.0
    assert cam.camille_q_ms_rem > 0.8

    # Wait 1.6s (>= 1.5s) so Q2 is charged and Spellblade CD (1.5s) is back up
    eng._step_champ_timers_and_dots(cam, garen, 1.6)
    assert cam.camille_q2_elapsed >= 1.5
    mana_before_q2 = cam.resource
    cam.aa_cd = 0.5
    eng._cast_q(cam, garen)
    assert math.isclose(cam.resource, mana_before_q2, abs_tol=1e-4)  # Q2 is 0 mana!
    assert cam.aa_cd == 0.0
    assert cam.spellblade_ready is True

    # Compare empowered Q2 damage vs uncharged Q2 damage against high-armor Garen
    garen.hp = garen.max_hp
    eng._perform_aa(cam, garen, None, dt=0.1)
    dmg_empowered_q2 = garen.max_hp - garen.hp
    assert cam.q_cd > 0.0  # Q CD starts after Q2 hit!

    # Now test uncharged Q2 (< 1.5s)
    cam.q_cd = 0.0
    cam.spellblade_cd = 0.0
    cam.resource = cam.max_resource
    eng._cast_q(cam, garen)
    eng._perform_aa(cam, None, m_q1, dt=0.1)
    eng._step_champ_timers_and_dots(cam, garen, 0.3)  # < 1.5s
    cam.spellblade_cd = 0.0
    eng._cast_q(cam, garen)
    garen.hp = garen.max_hp
    eng._perform_aa(cam, garen, None, dt=0.1)
    dmg_uncharged_q2 = garen.max_hp - garen.hp
    assert dmg_empowered_q2 > dmg_uncharged_q2 * 1.4

    # 4. W (Tactical Sweep): 1.1s windup (no AA), inner half no heal/slow vs outer half maxHP% + slow + heal
    cam.w_cd = 0.0
    cam.resource = cam.max_resource
    cam.hp = cam.max_hp * 0.5
    cam.pos, cam.lat = 0.500, 0.0
    garen.pos, garen.lat = 0.515, 0.0  # Inner half (< CAMILLE_W_INNER_RANGE)
    garen.hp = garen.max_hp
    garen.slow_rem = 0.0
    eng._cast_w(cam)
    assert cam.camille_w_cast_rem > 1.0
    # Cannot AA during W windup
    cam.aa_cd = 0.0
    garen_hp_pre_aa = garen.hp
    eng._perform_aa(cam, garen, None, dt=0.1)
    assert garen.hp == garen_hp_pre_aa
    # Resolve W inner hit -> deals base dmg, NO slow, NO heal
    cam_hp_pre_inner = cam.hp
    eng._step_champ_timers_and_dots(cam, garen, 1.15)
    assert garen.hp < garen.max_hp
    assert garen.slow_rem == 0.0
    assert cam.hp <= cam_hp_pre_inner + 5.0  # only passive HP regen, no W heal

    # Outer half hit -> extra maxHP% dmg + 2s slow + 100% extra-dmg heal
    cam.w_cd = 0.0
    cam.resource = cam.max_resource
    cam.hp = cam.max_hp * 0.5
    cam.pos, cam.lat = 0.500, 0.0
    garen.pos, garen.lat = 0.500 + (CAMILLE_W_INNER_RANGE + CAMILLE_W_RANGE) * 0.5, 0.0
    garen.hp = garen.max_hp
    garen.slow_rem = 0.0
    cam_hp_pre_outer = cam.hp
    eng._cast_w(cam)
    eng._step_champ_timers_and_dots(cam, garen, 1.15)
    assert garen.slow_rem > 1.0
    # Garen has Thornmail+Steelcaps (~160 Armor), so post-mitigation outer-cone heal is ~25-28 HP
    assert cam.hp > cam_hp_pre_outer + 20.0

    # 5. E (Hookshot / Wall Dive): E1 misses open lane -> full CD; E1 hits wall -> 0-mana E2 -> stun + AS only on champ hit
    cam.e_cd = 0.0
    cam.resource = cam.max_resource
    cam.pos, cam.lat = 0.500, 0.0
    # Aim straight down lane (no wall intersection) -> miss!
    eng._cast_camille_e1(cam, garen, aim_pos=0.600, aim_lat=0.0)
    assert cam.camille_e_wall_rem == 0.0
    assert cam.e_cd > 5.0

    # Aim at top wall (lat = -0.94) -> latches and opens 1.0s perch
    cam.e_cd = 0.0
    cam.resource = cam.max_resource
    eng._cast_camille_e1(cam, garen, aim_pos=0.500, aim_lat=-0.95)
    assert cam.camille_e_wall_rem > 0.9
    assert cam.e_cd == 0.0
    # E2 toward enemy champion at extended range (> CAMILLE_E2_BASE_RANGE, <= CAMILLE_E2_CHAMP_RANGE)
    garen.pos, garen.lat = 0.550, -0.35
    garen.suppress_rem = 0.0
    mana_before_e2 = cam.resource
    as_before_e2 = cam.attack_speed()
    eng._cast_camille_e2(cam, garen, aim_pos=garen.pos, aim_lat=garen.lat)
    assert math.isclose(cam.resource, mana_before_e2, abs_tol=1e-4)  # E2 is 0 mana
    assert cam.e_cd > 5.0
    assert garen.suppress_rem > 0.4  # 0.75s stun (adjusted by tenacity)
    assert cam.camille_e_as_rem > 4.5
    assert cam.attack_speed() > as_before_e2 * 1.15

    # E2 whiff away from champion -> NO AS buff
    cam.e_cd = 0.0
    cam.camille_e_as_rem = 0.0
    cam.pos, cam.lat = 0.500, -0.94
    cam.camille_e_wall_rem = 1.0
    garen.pos, garen.lat = 0.700, 0.50
    eng._cast_camille_e2(cam, garen, aim_pos=0.450, aim_lat=0.0)
    assert cam.camille_e_as_rem == 0.0

    # 6. R (The Hextech Ultimatum): 0 direct dmg, 0.6s untargetable (dodges attack & drops turret aggro, DoTs still tick),
    # inescapable cage, ends when Camille leaves, bonus current-HP magic damage on AA
    cam.r_cd = 0.0
    cam.resource = cam.max_resource
    cam.pos, cam.lat = 0.500, 0.0
    garen.pos, garen.lat = 0.500 + CAMILLE_R_RANGE * 0.7, 0.0
    garen.hp = garen.max_hp
    eng._cast_r(cam, garen)
    assert garen.hp == garen.max_hp  # 0 direct damage!
    assert cam.camille_r_untargetable_rem > 0.5
    assert cam.camille_r_zone_rem >= 2.5

    # During 0.6s untargetability: direct attack is dodged, but active Ignite DoT still deals damage
    cam_hp_r = cam.hp
    eng._deal_damage_to_champ(1, cam, 150.0, damage_type="physical", is_dot=False)
    assert math.isclose(cam.hp, cam_hp_r, abs_tol=1e-4)
    eng._deal_damage_to_champ(1, cam, 40.0, damage_type="true", is_dot=True)
    assert cam.hp < cam_hp_r

    # True Damage must ignore Plated Steelcaps, Garen W damage reduction, and Bone Plating
    garen.w_dr_rem = 2.0
    garen.bp_active_rem = 1.5
    garen.bp_procs_rem = 3
    garen.hp = garen.max_hp
    true_dealt = eng._deal_damage_to_champ(0, garen, 100.0, damage_type="true", is_aa=True)
    assert math.isclose(true_dealt, 100.0, abs_tol=1e-4)
    assert math.isclose(garen.hp, garen.max_hp - 100.0, abs_tol=1e-4)
    garen.w_dr_rem = 0.0
    garen.bp_active_rem = 0.0

    # Trapped target cannot escape cage
    garen.pos = cam.camille_r_zone_pos + CAMILLE_R_RADIUS * 2.5
    eng._step_champ_timers_and_dots(cam, garen, 0.1)
    assert dist_2d(garen.pos, garen.lat, cam.camille_r_zone_pos, cam.camille_r_zone_lat) <= CAMILLE_R_RADIUS + 1e-4

    # If Camille leaves the zone, cage ends immediately
    cam.pos = cam.camille_r_zone_pos + CAMILLE_R_RADIUS * 2.0
    eng._step_champ_timers_and_dots(cam, garen, 0.1)
    assert cam.camille_r_zone_rem == 0.0

    # 7. LivePlay + 3D Replay integration smoke check
    eng_live = TopLaneSimEngine(blue_champ="Camille", red_champ="Garen", record_replay=True, seed=952)
    sess = LiveMatchSession(
        eng_live,
        ScriptedPolicy("Garen", profile="passive_farmer", seed=953),
        human_side=0,
        human_label="You (Camille)",
        ai_label="Scripted Garen",
        sub_dt=0.08,
        save_dir=tmp_path,
    )
    sess.apply_human_command({"cmd": "level_up", "skill": "Q"})
    sess.apply_human_command({"cmd": "cast_q", "pos": 0.50, "lat": 0.0})
    pkt = sess.step_tick()
    assert pkt["frame"]["champs"][0]["key"] == "Camille"
    from toplane_sim import render_live_play_html

    out_3d = tmp_path / "camille_3d.html"
    render_replay_3d_html(sess.build_replay_payload(), out_3d)
    html_3d = out_3d.read_text(encoding="utf-8")
    for marker in (
        "Camille_Passive.png",
        "camilleBladeMat",
        "updateCamilleWCone",
        "updateCamilleRZone",
        "spawnCamilleE1HookVfx",
        "spawnCamilleE2DiveVfx",
    ):
        assert marker in html_3d, f"3D replay missing Camille VFX marker: {marker}"

    live_html = render_live_play_html(sess, title="Camille Live Play")
    for marker in (
        "Camille_Passive.png",
        "camilleBladeMat",
        "updateCamilleWCone",
        "updateCamilleRZone",
        "spawnCamilleE1HookVfx",
        "spawnCamilleE2DiveVfx",
        "Q2 TRUE DMG!",
        "WALL PERCH (E2)",
        "ADAPTIVE SHIELD",
    ):
        assert marker in live_html, f"Live play HTML missing Camille marker: {marker}"


def test_minion_aggro_only_on_aa_and_targeted_skills() -> None:
    # 1. Garen E (AoE spin) and Aatrox Q (AoE skillshot) must NOT draw minion aggro, while Garen R (targeted) DOES
    eng = TopLaneSimEngine(blue_champ="Garen", red_champ="Aatrox", seed=960)
    garen, aatrox = eng.champs[0], eng.champs[1]
    eng._grant_xp(garen, 2500)
    eng._grant_xp(aatrox, 2500)
    garen.pos, garen.lat = 0.500, 0.0
    aatrox.pos, aatrox.lat = 0.520, 0.0
    red_m = MinionEntity(
        uid=9601, side=1, kind="melee", pos=0.525, lat=0.1,
        hp=450.0, max_hp=450.0, ad=12.0, attack_range=0.018, gold_value=21, xp_value=60,
    )
    blue_m = MinionEntity(
        uid=9602, side=0, kind="melee", pos=0.495, lat=0.1,
        hp=450.0, max_hp=450.0, ad=12.0, attack_range=0.018, gold_value=21, xp_value=60,
    )
    eng.minions = [red_m, blue_m]

    # Garen E hits Aatrox -> no minion aggro
    garen.e_cd = 0.0
    aatrox_hp0 = aatrox.hp
    eng._cast_e(garen, aatrox)
    eng._step_champ_timers_and_dots(garen, aatrox, 0.4)
    assert aatrox.hp < aatrox_hp0
    assert red_m.aggro_target == "minion" and red_m.aggro_timer == 0.0

    # Aatrox Q1 hits Garen -> no minion aggro
    aatrox.pos, garen.pos = 0.545, 0.500
    aatrox.q_cd = 0.0
    aatrox.aatrox_q_stage = 0
    garen_hp0 = garen.hp
    eng._cast_q(aatrox, garen)
    eng._step_champ_timers_and_dots(aatrox, garen, 0.65)
    assert garen.hp < garen_hp0
    assert blue_m.aggro_target == "minion" and blue_m.aggro_timer == 0.0

    # Garen R (point-and-click targeted) -> DOES draw minion aggro
    garen.pos, aatrox.pos = 0.500, 0.520
    garen.r_cd = 0.0
    eng._cast_r(garen, aatrox)
    assert red_m.aggro_target == "champ" and red_m.aggro_timer > 0.0

    # 2. Teemo Q (point-and-click targeted) -> DOES draw minion aggro
    eng_t = TopLaneSimEngine(blue_champ="Garen", red_champ="Teemo", seed=961)
    g2, teemo = eng_t.champs[0], eng_t.champs[1]
    g2.pos, g2.lat = 0.500, 0.0
    teemo.pos, teemo.lat = 0.530, 0.0
    teemo.q_rank = 1
    teemo.q_cd = 0.0
    teemo.resource = teemo.max_resource
    blue_m2 = MinionEntity(
        uid=9603, side=0, kind="melee", pos=0.510, lat=0.0,
        hp=450.0, max_hp=450.0, ad=12.0, attack_range=0.018, gold_value=21, xp_value=60,
    )
    eng_t.minions = [blue_m2]
    eng_t._cast_q(teemo, g2)
    assert blue_m2.aggro_target == "champ" and blue_m2.aggro_timer > 0.0


def test_melee_minions_maintain_separation_on_clash() -> None:
    eng = TopLaneSimEngine(blue_champ="Garen", red_champ="Aatrox", seed=962)
    # Move champs away so waves clash cleanly
    eng.champs[0].pos, eng.champs[1].pos = 0.20, 0.80
    for _ in range(90):
        eng._step_minions_and_turrets(0.4)

    for side in (0, 1):
        melees = [m for m in eng.minions if m.side == side and m.kind == "melee" and m.hp > 0.0]
        for i in range(len(melees)):
            for j in range(i + 1, len(melees)):
                d = dist_2d(melees[i].pos, melees[i].lat, melees[j].pos, melees[j].lat)
                assert d >= 0.010, f"Side {side} melees stacked too closely: d={d:.5f}"

    # Even when 3 allied melees converge onto a single enemy minion from the exact same spot, they fan out cleanly
    eng.minions = [
        MinionEntity(uid=9701, side=0, kind="melee", pos=0.48, lat=0.0, hp=450.0, max_hp=450.0, ad=12.0, attack_range=0.018, gold_value=21, xp_value=60),
        MinionEntity(uid=9702, side=0, kind="melee", pos=0.48, lat=0.0, hp=450.0, max_hp=450.0, ad=12.0, attack_range=0.018, gold_value=21, xp_value=60),
        MinionEntity(uid=9703, side=0, kind="melee", pos=0.48, lat=0.0, hp=450.0, max_hp=450.0, ad=12.0, attack_range=0.018, gold_value=21, xp_value=60),
        MinionEntity(uid=9704, side=1, kind="melee", pos=0.50, lat=0.0, hp=900.0, max_hp=900.0, ad=12.0, attack_range=0.018, gold_value=21, xp_value=60),
    ]
    for _ in range(15):
        eng._step_minions_and_turrets(0.1)
    allies = [m for m in eng.minions if m.side == 0]
    for i in range(len(allies)):
        for j in range(i + 1, len(allies)):
            d = dist_2d(allies[i].pos, allies[i].lat, allies[j].pos, allies[j].lat)
            assert d >= 0.010, f"3v1 allied melees stacked too closely: d={d:.5f}"

