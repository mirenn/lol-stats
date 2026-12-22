from __future__ import annotations

import json

import pytest

from research.toplane_sim.browser_bridge import BrowserArenaSession
from research.toplane_sim.champions import CHAMPION_SLOT_ID, ITEMS
from research.toplane_sim.live_play import LiveMatchSession, render_live_play_html
from research.toplane_sim.sim.constants import (
    SETT_R_CARRY,
    SETT_RIGHT_PUNCH_RANGE,
    SETT_W_CAST_TIME,
)
from research.toplane_sim.sim.engine import TopLaneSimEngine
from research.toplane_sim.sim.entities import MinionEntity


def _make_engine(blue: str = "Sett", red: str = "Garen", *, level: int = 6) -> TopLaneSimEngine:
    eng = TopLaneSimEngine(blue_champ=blue, red_champ=red, seed=42)
    eng.reset()
    sett = eng.champs[0]
    opp = eng.champs[1]
    sett.level = level
    opp.level = level
    sett.q_rank = 3
    sett.w_rank = 1
    sett.e_rank = 1
    sett.r_rank = 1 if level >= 6 else 0
    sett.max_hp = sett.computed_max_hp()
    sett.hp = sett.max_hp
    opp.max_hp = opp.computed_max_hp()
    opp.hp = opp.max_hp
    sett.pos, sett.lat = 0.50, 0.0
    opp.pos, opp.lat = 0.515, 0.0
    return eng


def test_sett_passive_one_two_punch_and_missing_hp_regen() -> None:
    assert CHAMPION_SLOT_ID["Sett"] == 8
    eng = _make_engine("Sett", "Garen", level=6)
    sett, opp = eng.champs[0], eng.champs[1]

    # Starts on Left Punch
    assert sett.sett_right_punch is False
    hp0 = opp.hp
    eng._perform_aa(sett, opp, None, 0.08)
    dmg_left = hp0 - opp.hp
    # Left punch primes Right Punch with +50 range and shorter follow-up CD
    assert sett.sett_right_punch is True
    assert sett.aa_range() == pytest.approx(SETT_RIGHT_PUNCH_RANGE)
    cd_after_left = sett.aa_cd

    # Right punch deals bonus physical damage and resets to Left Punch with full CD
    sett.aa_cd = 0.0
    hp1 = opp.hp
    eng._perform_aa(sett, opp, None, 0.08)
    dmg_right = hp1 - opp.hp
    assert sett.sett_right_punch is False
    assert dmg_right > dmg_left + 15.0
    assert sett.aa_cd > cd_after_left * 1.5

    # Missing HP regen (Heart of the Half-Beast): low HP regenerates noticeably faster than near-full HP
    sett.hp = sett.max_hp * 0.25
    hp_low_start = sett.hp
    eng._step_champ_timers_and_dots(sett, opp, 1.0)
    regen_low = sett.hp - hp_low_start

    sett.hp = sett.max_hp * 0.95
    hp_high_start = sett.hp
    eng._step_champ_timers_and_dots(sett, opp, 1.0)
    regen_high = sett.hp - hp_high_start
    assert regen_low > regen_high + 0.5


def test_sett_q_knuckle_down_aa_reset_ms_and_max_hp_bonus() -> None:
    eng = _make_engine("Sett", "Garen", level=6)
    sett, opp = eng.champs[0], eng.champs[1]
    opp.max_hp = 3000.0
    opp.hp = 3000.0

    # Baseline Left Punch damage without Q
    hp_base0 = opp.hp
    eng._perform_aa(sett, opp, None, 0.08)
    base_left_dmg = hp_base0 - opp.hp

    # Reset to Left Punch and cast Q during AA cooldown
    sett.sett_right_punch = False
    sett.aa_cd = 0.75
    base_ms = sett.move_speed_norm()
    eng._cast_q_sett(sett)
    assert sett.aa_cd == 0.0  # AA reset
    assert sett.sett_q_charges == 2
    assert sett.sett_q_ms_rem == pytest.approx(1.5)
    assert sett.move_speed_norm() > base_ms * 1.25

    # Empowered Left Punch deals significantly more damage due to % target max HP
    hp_q0 = opp.hp
    eng._perform_aa(sett, opp, None, 0.08)
    q_left_dmg = hp_q0 - opp.hp
    assert sett.sett_q_charges == 1
    assert q_left_dmg > base_left_dmg + 40.0


def test_sett_w_haymaker_grit_shield_and_center_true_vs_outer_physical() -> None:
    eng = _make_engine("Sett", "Garen", level=6)
    sett, opp = eng.champs[0], eng.champs[1]
    armor_iid = max(ITEMS, key=lambda iid: ITEMS[iid].armor)
    opp.items.extend([armor_iid, armor_iid, armor_iid])  # High armor to clearly separate True vs Physical

    # Taking post-mitigation damage fills Grit up to 50% max HP
    max_grit = sett.max_hp * 0.50
    eng._deal_damage_to_champ(opp.side, sett, 400.0, damage_type="true")
    assert sett.sett_grit == pytest.approx(min(400.0, max_grit), rel=1e-3)

    # Center-line W hit -> True Damage + shield equal to stored Grit
    stored_expected = sett.sett_grit
    sett.pos, sett.lat = 0.50, 0.0
    opp.pos, opp.lat = 0.53, 0.0
    eng._start_sett_w_cast(sett, opp, facing=0.0)
    assert sett.sett_w_cast_rem == pytest.approx(SETT_W_CAST_TIME)
    assert sett.sett_grit == 0.0
    assert sett.shield == pytest.approx(stored_expected, rel=1e-3)

    hp_before_center = opp.hp
    expected_raw = 80.0 + (0.25 + 0.25 * (sett.bonus_ad() / 100.0)) * stored_expected
    eng._step_champ_timers_and_dots(sett, opp, SETT_W_CAST_TIME + 0.05)
    dmg_center = hp_before_center - opp.hp
    assert dmg_center == pytest.approx(expected_raw, rel=1e-3)

    # Outer-cone W hit (offset laterally outside center strip, still inside W cone) -> Physical Damage
    sett.w_cd = 0.0
    sett.sett_grit = stored_expected
    opp.pos, opp.lat = 0.53, 0.35  # dy = 0.35 * 0.0475 = 0.0166 -> between 0.010 and 0.026
    eng._start_sett_w_cast(sett, opp, facing=0.0)
    hp_before_outer = opp.hp
    eng._step_champ_timers_and_dots(sett, opp, SETT_W_CAST_TIME + 0.05)
    dmg_outer = hp_before_outer - opp.hp
    assert 0.0 < dmg_outer < dmg_center * 0.55


def test_sett_e_facebreaker_two_sided_stun_vs_one_sided_slow() -> None:
    eng = _make_engine("Sett", "Garen", level=6)
    sett, opp = eng.champs[0], eng.champs[1]
    eng.minions.clear()

    # One-sided E (only enemy champion in front) -> slow only, no stun
    sett.pos, sett.lat = 0.50, 0.0
    opp.pos, opp.lat = 0.525, 0.0
    eng._cast_e_sett(sett, opp, facing=0.0)
    assert opp.suppress_rem == 0.0
    assert opp.slow_rem > 0.3

    # Two-sided E (enemy champion in front + enemy minion behind Sett) -> 1.0s stun
    sett.e_cd = 0.0
    opp.slow_rem = 0.0
    opp.pos, opp.lat = 0.525, 0.0
    eng.minions.append(
        MinionEntity(
            uid=999,
            side=1,
            kind="melee",
            pos=0.475,
            hp=400.0,
            max_hp=400.0,
            ad=12.0,
            attack_range=0.015,
            gold_value=21,
            xp_value=60,
            lat=0.0,
        )
    )
    eng._cast_e_sett(sett, opp, facing=0.0)
    assert opp.suppress_rem >= 0.8


def test_sett_r_show_stopper_carry_suppress_and_bonus_hp_scaling() -> None:
    eng = _make_engine("Sett", "Garen", level=6)
    sett, opp = eng.champs[0], eng.champs[1]
    sett.pos, sett.lat = 0.50, 0.0
    opp.pos, opp.lat = 0.52, 0.0

    # Baseline R damage with 0 grasp bonus HP
    opp.grasp_bonus_hp = 0.0
    opp.max_hp = opp.computed_max_hp()
    opp.hp = opp.max_hp
    hp_low_bonus = opp.hp
    eng._cast_r_sett(sett, opp)
    dmg_no_bonus = hp_low_bonus - opp.hp
    assert sett.pos == pytest.approx(0.52 + SETT_R_CARRY, abs=1e-4)
    assert opp.suppress_rem == pytest.approx(1.0)
    assert opp.slow_rem >= 1.0

    # R against high bonus HP tank deals substantially more damage
    sett.r_cd = 0.0
    sett.pos, sett.lat = 0.50, 0.0
    opp.pos, opp.lat = 0.52, 0.0
    opp.grasp_bonus_hp = 1500.0
    opp.max_hp = opp.computed_max_hp()
    opp.hp = opp.max_hp
    hp_high_bonus = opp.hp
    eng._cast_r_sett(sett, opp)
    dmg_high_bonus = hp_high_bonus - opp.hp
    assert dmg_high_bonus > dmg_no_bonus + 250.0


def test_sett_live_html_and_browser_session() -> None:
    eng = _make_engine("Sett", "Darius", level=6)
    session = LiveMatchSession(eng, lambda obs, mask, e, s: 0, human_side=0)
    html_out = render_live_play_html(session, title="Sett Live Test")
    assert "updateSettVisuals" in html_out
    assert "Sett_P.png" in html_out

    b = BrowserArenaSession(blue_champ="Sett", red_champ="Garen", human_side=0, seed=7)
    pkt = json.loads(b.step_tick_json())
    c0 = pkt["frame"]["champs"][0]
    assert c0["key"] == "Sett"
    assert "sett_grit" in c0
    assert "sett_max_grit" in c0
