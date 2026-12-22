from __future__ import annotations

import json

import pytest

from research.toplane_sim.browser_bridge import BrowserArenaSession
from research.toplane_sim.champions import CHAMPION_SLOT_ID
from research.toplane_sim.live_play import LiveMatchSession, render_live_play_html
from research.toplane_sim.sim.constants import (
    MORDE_E_DELAY,
    MORDE_Q_CAST_TIME,
    MORDE_R_DURATION,
    MORDE_R_RADIUS,
)
from research.toplane_sim.sim.engine import TopLaneSimEngine
from research.toplane_sim.sim.entities import MinionEntity


def _make_engine(blue: str = "Mordekaiser", red: str = "Garen", *, level: int = 6) -> TopLaneSimEngine:
    eng = TopLaneSimEngine(blue_champ=blue, red_champ=red, seed=42)
    eng.reset()
    morde = eng.champs[0]
    opp = eng.champs[1]
    morde.level = level
    opp.level = level
    morde.q_rank = 3
    morde.w_rank = 1
    morde.e_rank = 1
    morde.r_rank = 1 if level >= 6 else 0
    morde.max_hp = morde.computed_max_hp()
    morde.hp = morde.max_hp
    opp.max_hp = opp.computed_max_hp()
    opp.hp = opp.max_hp
    morde.pos, morde.lat = 0.50, 0.0
    opp.pos, opp.lat = 0.515, 0.0
    return eng


def test_mordekaiser_passive_three_hit_darkness_rise_aura_and_ms() -> None:
    assert CHAMPION_SLOT_ID["Mordekaiser"] == 9
    eng = _make_engine("Mordekaiser", "Garen", level=6)
    morde, opp = eng.champs[0], eng.champs[1]

    base_ms = morde.move_speed_norm()
    # 3 AAs trigger Darkness Rise
    for _ in range(3):
        morde.aa_cd = 0.0
        eng._perform_aa(morde, opp, None, 0.08)

    assert morde.morde_p_active_rem == pytest.approx(4.0)
    assert morde.move_speed_norm() > base_ms * 1.05

    # Aura deals continuous magic damage while enemy is in range
    hp_before_aura = opp.hp
    eng._step_champ_timers_and_dots(morde, opp, 1.0)
    assert hp_before_aura - opp.hp > 15.0


def test_mordekaiser_q_obliterate_isolation_bonus_damage() -> None:
    eng = _make_engine("Mordekaiser", "Garen", level=6)
    morde, opp = eng.champs[0], eng.champs[1]
    eng.minions.clear()
    morde.pos, morde.lat = 0.50, 0.0
    opp.pos, opp.lat = 0.535, 0.0

    # Isolated Q (only champion in hitbox)
    hp_iso0 = opp.hp
    eng._start_morde_q_cast(morde, opp, facing=0.0)
    assert morde.morde_q_cast_rem == pytest.approx(MORDE_Q_CAST_TIME)
    eng._step_champ_timers_and_dots(morde, opp, MORDE_Q_CAST_TIME + 0.05)
    dmg_isolated = hp_iso0 - opp.hp

    # Non-isolated Q (champion + enemy minion in hitbox)
    morde.q_cd = 0.0
    morde.conq_stacks = 0
    opp.hp = opp.max_hp
    eng.minions.append(
        MinionEntity(
            uid=888,
            side=1,
            kind="melee",
            pos=0.53,
            hp=400.0,
            max_hp=400.0,
            ad=12.0,
            attack_range=0.015,
            gold_value=21,
            xp_value=60,
            lat=0.0,
        )
    )
    hp_multi0 = opp.hp
    eng._start_morde_q_cast(morde, opp, facing=0.0)
    eng._step_champ_timers_and_dots(morde, opp, MORDE_Q_CAST_TIME + 0.05)
    dmg_multi = hp_multi0 - opp.hp

    assert dmg_isolated > dmg_multi * 1.35


def test_mordekaiser_w_indestructible_storage_shield_and_heal_recast() -> None:
    eng = _make_engine("Mordekaiser", "Garen", level=6)
    morde, opp = eng.champs[0], eng.champs[1]

    # Dealing damage fills W store (45% of damage dealt, capped at 30% max HP)
    eng._deal_damage_to_champ(morde.side, opp, 400.0, damage_type="true")
    assert morde.morde_w_store == pytest.approx(min(400.0 * 0.45, morde.max_hp * 0.30), rel=1e-3)

    # First cast converts stored bar into a 4.0s shield
    stored = morde.morde_w_store
    eng._cast_w_mordekaiser(morde)
    assert morde.morde_w_store == 0.0
    assert morde.shield == pytest.approx(stored, rel=1e-3)
    assert morde.morde_w_recast_rem == pytest.approx(4.0)

    # Recast consumes remaining shield and heals 40% (rank 1) of remaining shield
    morde.hp = morde.max_hp * 0.50
    hp_before_heal = morde.hp
    eng._cast_w_mordekaiser(morde)
    assert morde.shield == 0.0
    assert morde.morde_w_recast_rem == 0.0
    assert morde.w_cd > 0.0
    assert morde.hp - hp_before_heal == pytest.approx(stored * 0.40, rel=1e-2)


def test_mordekaiser_e_deaths_grasp_pull_and_passive_magic_pen() -> None:
    eng = _make_engine("Mordekaiser", "Garen", level=6)
    morde, opp = eng.champs[0], eng.champs[1]
    morde.e_rank = 5
    assert morde.magic_pen_pct() == pytest.approx(0.15)

    morde.pos, morde.lat = 0.50, 0.0
    opp.pos, opp.lat = 0.555, 0.0
    hp_before = opp.hp
    eng._start_morde_e_cast(morde, opp, facing=0.0)
    assert morde.morde_e_cast_rem == pytest.approx(MORDE_E_DELAY)
    eng._step_champ_timers_and_dots(morde, opp, MORDE_E_DELAY + 0.05)

    assert opp.pos < 0.54  # Pulled toward Mordekaiser
    assert opp.hp < hp_before
    assert morde.morde_p_stacks == 1


def test_mordekaiser_r_realm_of_death_stat_steal_and_isolation_clamp() -> None:
    eng = _make_engine("Mordekaiser", "Garen", level=6)
    morde, opp = eng.champs[0], eng.champs[1]
    morde.pos, morde.lat = 0.50, 0.0
    opp.pos, opp.lat = 0.54, 0.0

    morde_hp_before = morde.max_hp
    morde_ad_before = morde.total_ad()
    opp_hp_before = opp.max_hp
    opp_armor_before = opp.total_armor()

    eng._cast_r_mordekaiser(morde, opp)
    assert morde.morde_r_rem == pytest.approx(MORDE_R_DURATION)
    assert morde.max_hp > morde_hp_before + opp_hp_before * 0.09
    assert morde.total_ad() > morde_ad_before
    assert opp.max_hp < opp_hp_before * 0.91
    assert opp.total_armor() < opp_armor_before * 0.91

    # Moving outside Realm boundary gets clamped back inside MORDE_R_RADIUS
    opp.pos = morde.morde_r_center_pos + MORDE_R_RADIUS + 0.10
    eng._step_champ_timers_and_dots(morde, opp, 0.10)
    assert abs(opp.pos - morde.morde_r_center_pos) <= MORDE_R_RADIUS + 1e-4


def test_mordekaiser_live_html_and_browser_session() -> None:
    eng = _make_engine("Mordekaiser", "Sett", level=6)
    session = LiveMatchSession(eng, lambda obs, mask, e, s: 0, human_side=0)
    html_out = render_live_play_html(session, title="Mordekaiser Live Test")
    assert "updateMordeVisuals" in html_out
    assert "MordekaiserPassive.png" in html_out

    b = BrowserArenaSession(blue_champ="Mordekaiser", red_champ="Garen", human_side=0, seed=7)
    pkt = json.loads(b.step_tick_json())
    c0 = pkt["frame"]["champs"][0]
    assert c0["key"] == "Mordekaiser"
    assert "morde_p_stacks" in c0
    assert "morde_w_store" in c0
    assert "morde_r_rem" in c0
