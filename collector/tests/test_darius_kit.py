from __future__ import annotations

import json
import math
from pathlib import Path
import sys

RESEARCH_DIR = Path(__file__).resolve().parents[2] / "research"
if str(RESEARCH_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_DIR))

from toplane_sim import (  # noqa: E402
    CHAMPION_KITS,
    CHAMPION_SLOT_ID,
    DARIUS_BUILD_PATHS,
    DEFAULT_CHAMPION_STATS,
    TopLaneSimEngine,
)
from toplane_sim.browser_bridge import BrowserArenaSession  # noqa: E402
from toplane_sim.live_play import render_live_play_html  # noqa: E402
from toplane_sim.sim.constants import (  # noqa: E402
    BASE_OBS_DIM,
    DARIUS_NOXIAN_MIGHT_AD,
    DARIUS_Q_CAST_TIME,
    DARIUS_Q_INNER_RANGE,
    DARIUS_Q_OUTER_RANGE,
    DARIUS_W_RANGE,
)
from toplane_sim.sim.entities import MinionEntity  # noqa: E402


def test_darius_stats_kit_passive_q_w_e_r_official_specs() -> None:
    assert "Darius" in DEFAULT_CHAMPION_STATS
    assert "Darius" in CHAMPION_KITS
    assert "Darius" in DARIUS_BUILD_PATHS or len(DARIUS_BUILD_PATHS) > 0
    assert CHAMPION_SLOT_ID["Darius"] == 6

    eng = TopLaneSimEngine(
        blue_champ="Darius",
        red_champ="Garen",
        seed=77,
        record_replay=True,
    )
    darius = eng.champs[0]
    garen = eng.champs[1]
    assert len(eng.get_single_observation(0)) == BASE_OBS_DIM

    # Level up to Lv 6 with Q=3, W=1, E=1, R=1
    darius.level = 6
    darius.q_rank = 3
    darius.w_rank = 1
    darius.e_rank = 1
    darius.r_rank = 1
    darius.max_hp = darius.computed_max_hp()
    darius.hp = darius.max_hp * 0.50
    darius.max_resource = 550.0
    darius.resource = 550.0

    garen.level = 6
    garen.max_hp = garen.computed_max_hp()
    garen.hp = garen.max_hp
    darius.pos, darius.lat = 0.50, 0.0
    garen.pos, garen.lat = 0.50 + 0.030, 0.0  # In Q outer blade ring (0.020..0.0385)

    # 1. Q (Decimate) 0.75s windup -> outer blade deals full damage, applies Hemorrhage, heals 15% missing HP
    hp_before_q = darius.hp
    garen_hp_before_q = garen.hp
    eng._cast_q(darius, garen)
    assert math.isclose(darius.darius_q_cast_rem, DARIUS_Q_CAST_TIME, rel_tol=1e-5)
    # Cannot AA during Q windup
    darius.aa_cd = 0.0
    eng._perform_aa(darius, garen, None, 0.1)
    assert math.isclose(garen.hp, garen_hp_before_q, rel_tol=1e-5)

    # Advance 0.80s so Q resolves
    eng._step_champ_timers_and_dots(darius, garen, 0.80)
    assert darius.darius_q_cast_rem == 0.0
    assert garen.darius_bleed_stacks == 1
    assert garen.darius_bleed_rem > 4.0
    assert darius.hp > hp_before_q + 50.0  # 15% missing HP heal
    outer_q_dmg = garen_hp_before_q - garen.hp

    # Inner handle Q (< 0.020) deals 35% damage, no bleed stack, no heal
    darius.q_cd = 0.0
    darius.hp = darius.max_hp * 0.50
    hp_before_inner = darius.hp
    garen.pos = darius.pos + (DARIUS_Q_INNER_RANGE * 0.5)
    garen.darius_bleed_stacks = 0
    garen.darius_bleed_rem = 0.0
    garen_hp_before_inner = garen.hp
    eng._cast_q(darius, garen)
    eng._step_champ_timers_and_dots(darius, garen, 0.80)
    inner_q_dmg = garen_hp_before_inner - garen.hp
    assert garen.darius_bleed_stacks == 0
    assert math.isclose(darius.hp, hp_before_inner, abs_tol=3.0)  # no Q heal (only base HP5 over 0.8s)
    assert math.isclose(inner_q_dmg, outer_q_dmg * 0.35, rel_tol=0.05)

    # 2. W (Crippling Strike) AA reset, +25 range, 90% slow, and 100% mana + 50% CD refund on minion kill
    darius.aa_cd = 1.0
    darius.w_cd = 0.0
    mana_before_w = darius.resource
    eng._cast_w(darius)
    assert darius.aa_cd == 0.0  # AA reset
    assert darius.darius_w_buff_rem > 0.0
    assert math.isclose(darius.aa_range(), DARIUS_W_RANGE, rel_tol=1e-5)
    low_minion = MinionEntity(
        uid=999,
        side=1,
        kind="caster",
        pos=darius.pos + 0.015,
        hp=20.0,
        max_hp=290.0,
        ad=24.0,
        attack_range=0.040,
        gold_value=14,
        xp_value=30,
    )
    eng.minions.append(low_minion)
    eng._perform_aa(darius, None, low_minion, 0.1)
    assert low_minion.hp <= 0.0
    assert math.isclose(darius.resource, mana_before_w, rel_tol=1e-5)  # 100% mana refunded
    assert darius.w_cd <= 2.6  # 50% of 5.0s CD refunded

    # 3. E (Apprehend) passive armor pen (20% at rank 1) & cone pull + airborne + slow
    assert math.isclose(eng._darius_armor_pen(darius), 0.20, rel_tol=1e-5)
    darius.e_cd = 0.0
    garen.pos = darius.pos + 0.040  # within 0.0445 E range
    garen.lat = 0.0
    garen.suppress_rem = 0.0
    garen.slow_rem = 0.0
    eng._cast_e(darius, garen)
    assert abs(garen.pos - darius.pos) < 0.020  # pulled right in front of Darius
    assert garen.suppress_rem > 0.0
    assert garen.slow_rem > 0.0

    # 4. Passive 5-stack Hemorrhage -> Noxian Might massive bonus AD & instant 5-stack bleed
    darius.conq_stacks = 12
    darius.conq_rem = 5.0
    ad_before_might = darius.bonus_ad()
    garen.darius_bleed_stacks = 4
    garen.darius_bleed_rem = 5.0
    darius.aa_cd = 0.0
    eng._perform_aa(darius, garen, None, 0.1)
    assert garen.darius_bleed_stacks == 5
    assert darius.darius_noxian_might_rem > 0.0
    assert math.isclose(darius.bonus_ad() - ad_before_might, DARIUS_NOXIAN_MIGHT_AD[5], rel_tol=1e-3)

    # 5. R (Noxian Guillotine) True Damage scales +20% per stack (2x at 5 stacks), resets R CD on execute
    darius.r_cd = 0.0
    expected_5stack_r = (125.0 + 0.75 * darius.bonus_ad()) * 2.0
    garen.hp = expected_5stack_r - 10.0  # lethal
    eng._cast_r(darius, garen)
    assert garen.is_dead is True
    assert darius.r_cd == 0.0  # R reset on execute!
    assert darius.darius_noxian_might_rem > 4.5


def test_darius_live_play_and_browser_arena_integration() -> None:
    arena = BrowserArenaSession(
        blue_champ="Darius",
        red_champ="Garen",
        human_side=0,
        ai_predict_cb=None,
        coach_predict_cb=None,
        seed=88,
    )
    html_text = render_live_play_html(arena.session, title="Darius Live")
    assert "updateDariusQWindup" in html_text
    assert "spawnDariusRDunkVfx" in html_text
    assert "Darius_Icon_Hemorrhage.png" in html_text

    arena.apply_command_json(json.dumps({"cmd": "level_up", "skill": "Q"}))
    arena.apply_command_json(json.dumps({"cmd": "cast_q", "pos": 0.55, "lat": 0.0}))
    pkt = json.loads(arena.step_tick_json())
    assert pkt["frame"]["champs"][0]["key"] == "Darius"
    assert pkt["frame"]["champs"][0]["darius_q_cast"] > 0.0
