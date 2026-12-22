from __future__ import annotations

import math

import pytest

from research.toplane_sim.browser_bridge import BrowserArenaSession
from research.toplane_sim.champions import CHAMPION_SLOT_ID
from research.toplane_sim.live_play import LiveMatchSession, render_live_play_html
from research.toplane_sim.sim.constants import FIORA_Q_DASH, FIORA_W_CAST_TIME
from research.toplane_sim.sim.engine import TopLaneSimEngine


def _make_engine(blue: str = "Fiora", red: str = "Garen", *, level: int = 6) -> TopLaneSimEngine:
    eng = TopLaneSimEngine(blue_champ=blue, red_champ=red, seed=42)
    eng.reset()
    fiora = eng.champs[0]
    opp = eng.champs[1]
    fiora.level = level
    opp.level = level
    fiora.q_rank = 3
    fiora.w_rank = 1
    fiora.e_rank = 1
    fiora.r_rank = 1 if level >= 6 else 0
    fiora.max_hp = fiora.computed_max_hp()
    fiora.hp = fiora.max_hp
    opp.max_hp = opp.computed_max_hp()
    opp.hp = opp.max_hp
    fiora.pos, fiora.lat = 0.50, 0.0
    opp.pos, opp.lat = 0.515, 0.0
    return eng


def test_fiora_vital_true_damage_heal_and_opposite_hemisphere_rotation() -> None:
    assert CHAMPION_SLOT_ID["Fiora"] == 7
    eng = _make_engine("Fiora", "Garen", level=6)
    fiora, opp = eng.champs[0], eng.champs[1]

    # Place West vital (dir=2 -> angle pi) on Garen; Fiora stands West of Garen (pos < opp.pos)
    fiora.fiora_vital_dir = 2
    fiora.fiora_vital_arm_rem = 0.0
    fiora.fiora_vital_rem = 15.0
    fiora.hp = fiora.max_hp - 150.0
    opp.hp = opp.max_hp

    hp_before_fiora = fiora.hp
    hp_before_opp = opp.hp
    dealt = eng._try_proc_fiora_vital(fiora, opp)

    expected_true = (0.03 + 0.04 * (fiora.bonus_ad() / 100.0)) * opp.max_hp
    assert dealt == pytest.approx(expected_true, rel=1e-3)
    assert (hp_before_opp - opp.hp) == pytest.approx(expected_true, rel=1e-3)
    assert fiora.hp > hp_before_fiora + 40.0
    assert fiora.fiora_ms_rem == pytest.approx(1.75)
    # Next vital must rotate to opposite hemisphere {0, 3}
    assert fiora.fiora_vital_dir in (0, 3)


def test_fiora_q_lunge_dash_and_cd_refund_on_hit() -> None:
    eng = _make_engine("Fiora", "Garen", level=6)
    fiora, opp = eng.champs[0], eng.champs[1]
    fiora.pos, fiora.lat = 0.46, 0.0
    opp.pos, opp.lat = 0.50, 0.0
    opp_hp_before = opp.hp

    full_cd = fiora.kit.q_cd[fiora.q_rank - 1] * fiora.cdr_mult()
    eng._cast_q_fiora(fiora, opp, aim_pos=0.50, aim_lat=0.0)

    assert fiora.pos == pytest.approx(0.46 + FIORA_Q_DASH, abs=1e-4)
    assert opp.hp < opp_hp_before
    # 50% CD refund on hit
    assert fiora.q_cd == pytest.approx(full_cd * 0.50, rel=1e-3)


def test_fiora_w_riposte_blocks_true_damage_and_parries_cc_into_stun() -> None:
    eng = _make_engine("Fiora", "Darius", level=6)
    fiora, opp = eng.champs[0], eng.champs[1]
    fiora.pos, fiora.lat = 0.50, 0.0
    opp.pos, opp.lat = 0.53, 0.0

    eng._start_fiora_w_parry(fiora, opp, facing=0.0)
    assert fiora.fiora_w_parry_rem == pytest.approx(FIORA_W_CAST_TIME)

    # Incoming True Damage during Riposte is completely blocked
    hp_before = fiora.hp
    blocked = eng._deal_damage_to_champ(opp.side, fiora, 500.0, damage_type="true")
    assert blocked == 0.0
    assert fiora.hp == pytest.approx(hp_before)

    # Incoming immobilizing CC (stun/pull) is parried and converted into 2.0s stun on thrust
    fiora.suppress_rem = 0.75
    eng._step_champ_timers_and_dots(fiora, opp, 0.25)
    assert fiora.fiora_w_parried_cc is True
    assert fiora.suppress_rem == 0.0

    # Finish parry stance -> thrust resolves and stuns enemy
    opp_hp_before = opp.hp
    eng._step_champ_timers_and_dots(fiora, opp, 0.55)
    assert fiora.fiora_w_parry_rem == 0.0
    assert opp.hp < opp_hp_before
    assert opp.suppress_rem >= 1.5


def test_fiora_e_bladework_slow_and_guaranteed_crit() -> None:
    eng = _make_engine("Fiora", "Garen", level=6)
    fiora, opp = eng.champs[0], eng.champs[1]
    fiora.fiora_vital_dir = -1  # isolate E damage from vital proc
    fiora.aa_cd = 0.8

    eng._cast_e_fiora(fiora)
    assert fiora.aa_cd == 0.0  # AA reset
    assert fiora.fiora_e_charges == 2

    # E1: applies slow, decrements charge to 1
    hp0 = opp.hp
    eng._perform_aa(fiora, opp, None, 0.08)
    dmg_e1 = hp0 - opp.hp
    assert fiora.fiora_e_charges == 1
    assert opp.slow_rem > 0.5

    # E2: guaranteed 160%+ crit, consumes last charge and starts E CD
    fiora.aa_cd = 0.0
    hp1 = opp.hp
    eng._perform_aa(fiora, opp, None, 0.08)
    dmg_e2 = hp1 - opp.hp
    assert fiora.fiora_e_charges == 0
    assert fiora.e_cd > 0.0
    assert dmg_e2 > dmg_e1 * 1.45


def test_fiora_r_grand_challenge_four_vitals_trigger_victory_heal_zone() -> None:
    eng = _make_engine("Fiora", "Garen", level=6)
    fiora, opp = eng.champs[0], eng.champs[1]
    opp.max_hp = 2500.0
    opp.hp = 2500.0

    eng._cast_r_fiora(fiora, opp)
    assert fiora.fiora_r_rem == pytest.approx(8.0)
    assert fiora.fiora_r_vitals_mask == 0b1111

    # Pop all 4 directional vitals (East, South, West, North)
    offsets = [(0.015, 0.0), (0.0, 0.15), (-0.015, 0.0), (0.0, -0.15)]
    for dx, dlat in offsets:
        fiora.pos = opp.pos + dx
        fiora.lat = opp.lat + dlat
        dealt = eng._try_proc_fiora_vital(fiora, opp)
        assert dealt > 0.0

    assert fiora.fiora_r_vitals_mask == 0
    assert fiora.fiora_r_heal_zone_rem == pytest.approx(5.0)

    # Standing in Victory Heal Zone heals Fiora
    fiora.hp = fiora.max_hp * 0.40
    hp_before_zone = fiora.hp
    eng._step_champ_timers_and_dots(fiora, opp, 1.0)
    assert fiora.hp > hp_before_zone + 70.0


def test_fiora_live_html_and_browser_session() -> None:
    eng = _make_engine("Fiora", "Darius", level=6)
    session = LiveMatchSession(eng, lambda obs, mask, e, s: 0, human_side=0)
    html_out = render_live_play_html(session, title="Fiora Live Test")
    assert "updateFioraVisuals" in html_out
    assert "Fiora_P.png" in html_out

    import json

    b = BrowserArenaSession(blue_champ="Fiora", red_champ="Garen", human_side=0, seed=7)
    pkt = json.loads(b.step_tick_json())
    assert pkt["frame"]["champs"][0]["key"] == "Fiora"
