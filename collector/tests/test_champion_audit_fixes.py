from __future__ import annotations

import pytest

from toplane_sim import (
    ACTION_NAMES,
    BASE_OBS_DIM,
    DEFAULT_STARTING_ITEM,
    RUNE_PRESETS,
    Action,
    ScriptedPolicy,
    TopLaneSimEngine,
)
from toplane_sim.sim.constants import (
    DARIUS_Q_CAST_TIME,
    FIORA_W_CAST_TIME,
    MORDE_E_DELAY,
    MORDE_Q_CAST_TIME,
)
from toplane_sim.sim.entities import MinionEntity


def _setup_duel(blue: str, red: str, *, level: int = 6) -> TopLaneSimEngine:
    eng = TopLaneSimEngine(blue_champ=blue, red_champ=red, seed=42)
    eng.reset()
    for ch in eng.champs:
        ch.level = level
        ch.q_rank = 3
        ch.w_rank = 1
        ch.e_rank = 1
        ch.r_rank = 1 if level >= 6 else 0
        ch.max_hp = ch.computed_max_hp()
        ch.hp = ch.max_hp
        ch.resource = ch.max_resource
    eng.champs[0].pos, eng.champs[0].lat = 0.50, 0.0
    eng.champs[1].pos, eng.champs[1].lat = 0.52, 0.0
    return eng


def test_darius_and_ambessa_skill_minion_kills_award_cs_and_gold() -> None:
    eng = _setup_duel("Darius", "Ambessa", level=6)
    darius, ambessa = eng.champs[0], eng.champs[1]
    eng.minions = [
        MinionEntity(uid=901, side=1, kind="caster", pos=0.53, hp=10.0, max_hp=290.0, ad=24.0, attack_range=0.04, gold_value=14, xp_value=30, lat=0.0),
        MinionEntity(uid=902, side=0, kind="caster", pos=0.50, hp=10.0, max_hp=290.0, ad=24.0, attack_range=0.04, gold_value=14, xp_value=30, lat=0.0),
    ]
    d_cs0, d_gold0 = darius.cs, darius.total_gold
    eng._start_darius_q_cast(darius, ambessa)
    eng._step_champ_timers_and_dots(darius, ambessa, DARIUS_Q_CAST_TIME + 0.05)
    assert darius.cs == d_cs0 + 1
    assert darius.total_gold >= d_gold0 + 14.0

    a_cs0, a_gold0 = ambessa.cs, ambessa.total_gold
    eng._cast_e(ambessa, darius)
    assert ambessa.cs == a_cs0 + 1
    assert ambessa.total_gold >= a_gold0 + 14.0


def test_ambessa_q1_whiff_does_not_unlock_q2() -> None:
    eng = _setup_duel("Garen", "Ambessa", level=6)
    garen, ambessa = eng.champs[0], eng.champs[1]
    eng.minions = []
    garen.pos, ambessa.pos = 0.20, 0.80
    eng._cast_q(ambessa, garen)
    assert ambessa.ambessa_q2_window == 0.0
    assert ambessa.q_cd > 3.0


def test_ksante_q_whiff_no_stack_and_r_resets_w_cd() -> None:
    eng = _setup_duel("Garen", "KSante", level=6)
    garen, ks = eng.champs[0], eng.champs[1]
    eng.minions = []
    garen.pos, ks.pos = 0.20, 0.80
    eng._cast_q(ks, garen)
    assert ks.ksante_q_stacks == 0

    garen.pos, ks.pos = 0.50, 0.52
    ks.w_cd = 15.0
    ks.q_cd = 2.0
    eng._cast_r(ks, garen)
    assert ks.w_cd == 0.0
    assert ks.q_cd == pytest.approx(2.0)


def test_garen_e_does_not_solo_proc_phase_rush_and_w_grants_tenacity() -> None:
    eng = TopLaneSimEngine(
        blue_champ="Garen",
        red_champ="Darius",
        blue_runes=RUNE_PRESETS["garen_phase_rush"],
        seed=7,
    )
    eng.reset()
    garen, darius = eng.champs[0], eng.champs[1]
    garen.level = 6
    garen.e_rank = 3
    garen.w_rank = 1
    garen.pos, darius.pos = 0.50, 0.515

    eng._cast_e(garen, darius)
    for _ in range(5):
        eng._step_champ_timers_and_dots(garen, darius, 0.4)
    assert garen.pr_active_rem == 0.0
    assert garen.pr_hits == 1
    assert darius.armor_shred_rem == 0.0  # only 5 hits so far

    # 6th hit applies armor shred
    eng._step_champ_timers_and_dots(garen, darius, 0.4)
    assert garen.garen_e_hits >= 6
    assert darius.armor_shred_rem > 0.0

    # W grants 60% Tenacity burst
    ten_before = garen.tenacity_mult()
    eng._cast_w(garen)
    assert garen.tenacity_mult() == pytest.approx(ten_before * 0.40)


def test_teemo_shroom_poison_independent_from_e_aa_poison() -> None:
    eng = _setup_duel("Garen", "Teemo", level=6)
    garen, teemo = eng.champs[0], eng.champs[1]
    garen.teemo_shroom_dot_rem = 1.0
    garen.teemo_shroom_dps = 90.0
    garen.poison_dot_rem = 0.0
    garen.poison_dps = 0.0

    eng._perform_aa(teemo, garen, None, 0.4)
    assert garen.poison_dot_rem == pytest.approx(4.0)
    assert garen.teemo_shroom_dot_rem == pytest.approx(1.0)  # NOT refreshed by E AA!
    assert garen.poison_dps < garen.teemo_shroom_dps


def test_aatrox_cannot_aa_or_w_during_q_cast_windup() -> None:
    eng = _setup_duel("Garen", "Aatrox", level=6)
    garen, aatrox = eng.champs[0], eng.champs[1]
    aatrox.pos, garen.pos = 0.52, 0.50
    eng._cast_q(aatrox, garen)
    assert aatrox.aatrox_q_cast_rem > 0.0

    hp0 = garen.hp
    eng._perform_aa(aatrox, garen, None, 0.4)
    assert garen.hp == hp0
    eng._cast_w(aatrox)
    assert aatrox.aatrox_w_cast_rem == 0.0


def test_camille_adaptive_shield_vs_mordekaiser_and_q2_early_lock() -> None:
    eng = _setup_duel("Camille", "Mordekaiser", level=6)
    cam, morde = eng.champs[0], eng.champs[1]
    eng._trigger_camille_passive(cam, morde)
    assert cam.camille_passive_shield_type == "magic"

    # Early Q2 recast (<1.5s) stays physical even if AA happens later
    eng._cast_q(cam, morde)
    eng._perform_aa(cam, morde, None, 0.4)
    cam.camille_q2_elapsed = 0.5
    eng._cast_q(cam, morde)
    assert cam.camille_q2_locked_true is False


def test_fiora_w_parries_darius_e_at_default_dt_0_4() -> None:
    eng = _setup_duel("Fiora", "Darius", level=6)
    fiora, darius = eng.champs[0], eng.champs[1]
    fiora.pos, darius.pos = 0.50, 0.52

    eng._start_fiora_w_parry(fiora, darius, facing=0.0)
    eng._cast_e_darius(darius, fiora, facing=3.14159)
    assert fiora.pos == pytest.approx(0.50)  # displacement blocked by Riposte
    assert fiora.fiora_w_parried_cc is True

    eng._step_champ_timers_and_dots(fiora, darius, FIORA_W_CAST_TIME + 0.05)
    assert darius.suppress_rem >= 1.5  # parried into 2s stun


def test_sett_q_no_infinite_reset_and_passive_regen_and_r_lockout() -> None:
    eng = _setup_duel("Sett", "Garen", level=6)
    sett, garen = eng.champs[0], eng.champs[1]
    eng._cast_q_sett(sett)
    assert sett.sett_q_charges == 2
    eng._perform_aa(sett, garen, None, 0.4)
    assert sett.sett_q_charges == 1
    sett.aa_cd = 0.8
    eng._cast_q_sett(sett)  # must be ignored while 1 charge remains
    assert sett.sett_q_charges == 1
    assert sett.aa_cd == pytest.approx(0.8)

    # Passive missing-HP regen at Lv6 (0.30 HP/s per 5% missing HP -> 3.0 HP/s at 50% HP)
    sett.hp = sett.max_hp * 0.50
    hp_before = sett.hp
    eng._step_champ_timers_and_dots(sett, garen, 1.0)
    assert sett.hp - hp_before >= 3.5

    # R applies carry lockout on Sett as well as target
    eng._cast_r_sett(sett, garen)
    assert garen.suppress_rem == pytest.approx(1.0)
    assert sett.suppress_rem >= 0.8


def test_mordekaiser_nashor_onhit_realm_isolation_and_death_cleanup() -> None:
    assert DEFAULT_STARTING_ITEM["Mordekaiser"] == 1056
    eng = _setup_duel("Mordekaiser", "Garen", level=6)
    morde, garen = eng.champs[0], eng.champs[1]

    # Nashor's Tooth adds on-hit magic damage for Mordekaiser
    hp0 = garen.hp
    eng._perform_aa(morde, garen, None, 0.4)
    dmg_no_nashor = hp0 - garen.hp

    garen.hp = garen.max_hp
    morde.aa_cd = 0.0
    morde.items.append(3115)
    hp1 = garen.hp
    eng._perform_aa(morde, garen, None, 0.4)
    dmg_with_nashor = hp1 - garen.hp
    assert dmg_with_nashor > dmg_no_nashor + 15.0

    # In Realm of Death, lane minions do not break Isolated Q
    eng.minions = [
        MinionEntity(uid=950, side=1, kind="melee", pos=0.515, hp=400.0, max_hp=400.0, ad=12.0, attack_range=0.018, gold_value=21, xp_value=60, lat=0.0),
    ]
    eng._cast_r_mordekaiser(morde, garen)
    assert morde.morde_r_rem > 0.0
    assert garen.morde_r_debuff_rem > 0.0
    eng._start_morde_q_cast(morde, garen, facing=0.0)
    eng._step_champ_timers_and_dots(morde, garen, MORDE_Q_CAST_TIME + 0.05)
    assert eng.minions[0].hp == pytest.approx(400.0)  # minion untouched in Death Realm

    # E impact stays anchored at cast origin even if Mordekaiser moves
    morde.pos = 0.50
    garen.pos = 0.54
    eng._start_morde_e_cast(morde, garen, facing=0.0)
    morde.pos = 0.30
    eng._step_champ_timers_and_dots(morde, garen, MORDE_E_DELAY + 0.05)
    assert garen.pos < 0.54

    # If Mordekaiser dies during R, enemy stat debuff is cleared immediately
    eng._handle_champ_death(morde, killer_side=garen.side)
    assert garen.morde_r_debuff_rem == 0.0
    assert garen.morde_lost_hp == 0.0


def test_observation_masks_and_scripted_policy_for_new_champions() -> None:
    eng = _setup_duel("Darius", "Sett", level=9)
    darius, sett = eng.champs[0], eng.champs[1]
    darius.q_rank = 5  # Q costs 50 mana
    darius.e_rank = 5  # E costs 30 mana
    darius.resource = 40.0
    mask = eng.get_action_mask(0)
    assert mask[Action.TRADE_Q] is False  # 40 < 50
    assert mask[Action.EXTENDED_E] is True  # 40 >= 30

    sett.sett_grit = sett.max_hp * 0.25
    obs_sett = eng.get_single_observation(1)
    assert len(obs_sett) == BASE_OBS_DIM
    assert obs_sett[3] == pytest.approx(0.5, rel=1e-2)  # Grit exposed in obs[3]
    assert obs_sett[46] == 1.0  # Self spike exposed

    # ScriptedPolicy for Darius does not burn W to retreat when low HP
    darius.hp = darius.max_hp * 0.25
    darius.resource = darius.max_resource
    pol_darius = ScriptedPolicy("Darius", profile="standard", seed=1)
    act = pol_darius(eng.get_single_observation(0), eng.get_action_mask(0), eng, 0)
    assert act != Action.DEFENSIVE_W

    # ScriptedPolicy for Mordekaiser does not recast W immediately to break own shield
    eng_m = _setup_duel("Mordekaiser", "Garen", level=6)
    morde = eng_m.champs[0]
    morde.morde_w_store = 250.0
    eng_m._cast_w_mordekaiser(morde)
    morde.hp = morde.max_hp * 0.30
    pol_m = ScriptedPolicy("Mordekaiser", profile="standard", seed=2)
    act_m = pol_m(eng_m.get_single_observation(0), eng_m.get_action_mask(0), eng_m, 0)
    assert act_m != Action.DEFENSIVE_W
