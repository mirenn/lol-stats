from __future__ import annotations

import random
from typing import Any, Callable

from .mechanics import (
    Action,
    TopLaneSimEngine,
)


class ScriptedPolicy:
    """Champion-aware heuristic policy for Garen / Ambessa curriculum and baselines."""

    def __init__(
        self,
        champion_key: str = "Ambessa",
        profile: str = "standard",
        recall_gold_threshold: float | None = None,
        seed: int = 0,
    ) -> None:
        self.champion_key = champion_key
        self.profile = profile
        self.recall_gold_threshold = recall_gold_threshold
        self.rng = random.Random(seed)

    def __call__(
        self,
        obs: list[float],
        mask: list[bool] | None = None,
        engine: TopLaneSimEngine | None = None,
        side: int = 1,
    ) -> int:
        # Unpack symmetric observation features
        self_hp = obs[1]
        self_res = obs[3]
        self_pos = obs[4]
        self_lvl = obs[5] * 11.0
        self_gold = obs[7] * 3000.0
        q_ready = obs[9] <= 0.01
        w_ready = obs[10] <= 0.01
        e_ready = obs[11] <= 0.01
        r_ready = obs[12] <= 0.01
        is_recalling = obs[16] > 0.5
        is_dead = obs[17] > 0.5
        tp_ready = obs[14] > 0.5

        opp_hp = obs[21]
        opp_pos = obs[24]
        opp_lvl = obs[25] * 11.0
        opp_r_ready = obs[30] > 0.5
        opp_w_active = obs[19] > 0.5  # unused here; check dist and state
        opp_dead = obs[32] > 0.5
        dist_opp = obs[33]
        ally_minions = obs[36] * 10.0
        enemy_minions = obs[37] * 10.0
        low_hp_minions = obs[39] * 6.0
        self_in_bush = len(obs) > 50 and obs[50] > 0.5
        opp_in_bush = len(obs) > 51 and obs[51] > 0.5
        opp_e_spinning = len(obs) > 52 and obs[52] > 0.5
        opp_w_active_stance = len(obs) > 53 and obs[53] > 0.5
        opp_bp_mitigating = len(obs) > 54 and 0.4 < obs[54] < 0.6
        self_aa_ready = (len(obs) <= 56) or (obs[56] <= 0.05)
        opp_aa_on_cd = len(obs) > 57 and obs[57] > 0.20
        opp_just_aa_minion = len(obs) > 58 and obs[58] > 0.5
        low_hp_allies = obs[59] * 6.0 if len(obs) > 59 else 0.0
        nearest_low_ally_opp = obs[60] if len(obs) > 60 else 1.0
        aggro_on_self = obs[61] * 6.0 if len(obs) > 61 else 0.0
        self_xp_to_next = obs[65] if len(obs) > 65 else 1.0
        self_keystone_prog = obs[68] if len(obs) > 68 else 0.0
        turret_danger = len(obs) > 75 and obs[75] > 0.5
        opp_visible = (len(obs) <= 86) or (obs[86] > 0.5)

        def _valid(act: Action) -> int:
            if mask is None or mask[int(act)]:
                return int(act)
            for fallback in (Action.LAST_HIT, Action.HOLD_SPACE, Action.RETREAT):
                if mask[int(fallback)]:
                    return int(fallback)
            return int(Action.HOLD_SPACE)

        if is_dead:
            return _valid(Action.HOLD_SPACE)

        # Camille perched on wall from E1: immediately follow through with E2 Wall Dive
        if (
            self.champion_key == "Camille"
            and engine is not None
            and engine.champs[side].camille_e_wall_rem > 0.0
            and not opp_dead
            and (mask is None or mask[Action.EXTENDED_E])
        ):
            return _valid(Action.EXTENDED_E)

        # At fountain: shop (only if an item is affordable) or walk/TP back to lane
        can_buy = True if engine is None else engine._can_afford_any_item(engine.champs[side])
        if self_pos <= 0.10:
            if can_buy:
                if mask is not None and mask[Action.RECALL]:
                    return _valid(Action.RECALL)
                if mask is not None:
                    opp_ap = (obs[83] * 200.0) if len(obs) > 83 else 0.0
                    opp_key = engine.champs[1 - side].champion_key if engine is not None else ""
                    if opp_ap >= 15.0 or opp_key in ("Teemo", "Mordekaiser"):
                        pref = (Action.SHOP_MR, Action.SHOP_OFFENSE, Action.SHOP_ANTIHEAL, Action.SHOP_ARMOR)
                    elif opp_key in ("Aatrox", "Darius", "Fiora") and self.profile != "passive_farmer":
                        pref = (Action.SHOP_ANTIHEAL, Action.SHOP_ARMOR, Action.SHOP_OFFENSE, Action.SHOP_MR)
                    elif self.profile == "passive_farmer":
                        pref = (Action.SHOP_ARMOR, Action.SHOP_OFFENSE, Action.SHOP_ANTIHEAL, Action.SHOP_MR)
                    else:
                        pref = (Action.SHOP_OFFENSE, Action.SHOP_ARMOR, Action.SHOP_ANTIHEAL, Action.SHOP_MR)
                    for s_act in pref:
                        if mask[int(s_act)]:
                            return int(s_act)
            if self_hp >= 0.90:
                if tp_ready and (mask is None or mask[Action.TELEPORT_LANE]):
                    return _valid(Action.TELEPORT_LANE)
                return _valid(Action.LAST_HIT)
            return _valid(Action.HOLD_SPACE)

        # Continue recall if already channeling and healthy enough
        if is_recalling:
            if dist_opp > 0.08 or opp_dead:
                return _valid(Action.RECALL)

        def _should_defensive_w() -> bool:
            if not w_ready or (mask is not None and not mask[Action.DEFENSIVE_W]):
                return False
            c_st = engine.champs[side] if engine is not None else None
            if self.champion_key == "Darius":
                return False  # Darius W is an offensive AA-reset, never pop it to retreat
            if self.champion_key == "Camille":
                return 0.025 <= dist_opp <= 0.052
            if self.champion_key == "Sett":
                return c_st is not None and c_st.sett_grit >= c_st.max_hp * 0.12
            if self.champion_key == "Mordekaiser":
                return c_st is not None and c_st.morde_w_recast_rem <= 0.0 and c_st.morde_w_store >= c_st.max_hp * 0.10
            if self.champion_key == "Fiora":
                return opp_e_spinning or dist_opp <= 0.042
            return True

        # Critical HP retreat / recall
        danger_hp = 0.42 if (opp_lvl >= 6.0 and opp_r_ready and opp_hp > self_hp + 0.08) else 0.34
        if self_hp < danger_hp and not opp_dead:
            if dist_opp <= 0.055 and _should_defensive_w():
                return _valid(Action.DEFENSIVE_W)
            if 0.20 <= self_pos < 0.35:
                return _valid(Action.RECALL)
            return _valid(Action.RETREAT)

        # Recall with good gold on cleared/pushed wave (only when actually in lane and an item is affordable)
        recall_gold_thresh = (
            self.recall_gold_threshold
            if self.recall_gold_threshold is not None
            else (1100.0 if self.profile == "passive_farmer" else (950.0 if self.profile == "aggressive" else 1000.0))
        )
        if (
            can_buy
            and self_pos >= 0.24
            and self_gold >= recall_gold_thresh
            and (enemy_minions <= 1.0 or opp_dead)
            and (dist_opp > 0.11 or opp_dead)
        ):
            if self_pos < 0.55 or opp_dead:
                return _valid(Action.RECALL)

        # Passive farmer avoids risky trades
        if self.profile == "passive_farmer":
            if low_hp_minions >= 1.0:
                return _valid(Action.LAST_HIT)
            if enemy_minions > ally_minions + 2.0 and self_pos > 0.45:
                return _valid(Action.FREEZE_THIN)
            if self_hp < 0.45 and dist_opp < 0.08 and w_ready:
                return _valid(Action.DEFENSIVE_W)
            return _valid(Action.HOLD_SPACE)

        # Rookie: farms last hits and trades lightly with Q/E without R all-in chains
        if self.profile == "rookie":
            if not opp_dead and dist_opp <= 0.065 and self_hp >= 0.45:
                if self.champion_key == "Ambessa":
                    q2_open = engine is not None and engine.champs[side].ambessa_q2_window > 0.0
                    if q_ready and q2_open:
                        return _valid(Action.TRADE_Q)
                    if self_res >= 0.35 and q_ready and self.rng.random() < 0.35:
                        return _valid(Action.TRADE_Q)
                elif self.champion_key == "KSante":
                    if q_ready and (mask is None or mask[Action.TRADE_Q]) and self.rng.random() < 0.45:
                        return _valid(Action.TRADE_Q)
                elif self.champion_key == "Aatrox":
                    q_window_open = engine is not None and engine.champs[side].aatrox_q_window > 0.0
                    if q_ready and (q_window_open or self.rng.random() < 0.45):
                        return _valid(Action.TRADE_Q)
                elif self.champion_key == "Teemo":
                    if dist_opp <= 0.055 and self_aa_ready and (mask is None or mask[Action.POKE_AA]) and self.rng.random() < 0.50:
                        return _valid(Action.POKE_AA)
                    if q_ready and dist_opp <= 0.052 and self.rng.random() < 0.35:
                        return _valid(Action.TRADE_Q)
                elif self.champion_key == "Camille":
                    c_state = engine.champs[side] if engine is not None else None
                    q2_charged = c_state is not None and c_state.camille_q2_window_rem > 0.0 and c_state.camille_q2_elapsed >= 1.5
                    if q_ready and q2_charged and dist_opp <= 0.038:
                        return _valid(Action.TRADE_Q)
                    if q_ready and dist_opp <= 0.036 and self.rng.random() < 0.45:
                        return _valid(Action.TRADE_Q)
                    if w_ready and 0.025 <= dist_opp <= 0.052 and self.rng.random() < 0.35:
                        return _valid(Action.DEFENSIVE_W)
                elif self.champion_key == "Darius":
                    if q_ready and 0.020 <= dist_opp <= 0.040 and self.rng.random() < 0.45:
                        return _valid(Action.TRADE_Q)
                elif self.champion_key == "Fiora":
                    if q_ready and dist_opp <= 0.060 and self.rng.random() < 0.45:
                        return _valid(Action.TRADE_Q)
                elif self.champion_key == "Sett":
                    if q_ready and dist_opp <= 0.038 and self.rng.random() < 0.45:
                        return _valid(Action.TRADE_Q)
                elif self.champion_key == "Mordekaiser":
                    if q_ready and dist_opp <= 0.060 and self.rng.random() < 0.45:
                        return _valid(Action.TRADE_Q)
                else:
                    if q_ready and self.rng.random() < 0.35:
                        return _valid(Action.TRADE_Q)
            if low_hp_minions >= 1.0:
                return _valid(Action.LAST_HIT)
            if enemy_minions > ally_minions + 2.0 and self_pos < 0.50:
                return _valid(Action.FREEZE_THIN)
            return _valid(Action.HOLD_SPACE)

        # Ward bush if opponent is hiding unseen inside a bush nearby
        if (
            not opp_dead
            and opp_in_bush
            and not opp_visible
            and dist_opp <= 0.12
            and mask is not None
            and mask[Action.WARD_BUSH]
            and (self.champion_key == "Teemo" or self.profile in ("standard", "aggressive"))
        ):
            return _valid(Action.WARD_BUSH)

        # Bush play: drop minion aggro or reset passive safely when uncontested
        if (
            0.36 <= self_pos <= 0.64
            and not self_in_bush
            and not opp_in_bush
            and (mask is None or mask[Action.BUSH_STEP])
        ):
            aggro_count = (
                0
                if engine is None
                else sum(
                    1
                    for m in engine.minions
                    if m.side != side and m.hp > 0.0 and m.aggro_target == "champ" and m.aggro_timer > 0.0
                )
            )
            if aggro_count >= 2:
                return _valid(Action.BUSH_STEP)
            if (
                self.champion_key == "Garen"
                and self_hp < 0.55
                and not opp_dead
                and dist_opp > 0.045
                and low_hp_minions < 1.0
                and opp_hp > self_hp + 0.12
            ):
                return _valid(Action.BUSH_STEP)

        # True lethal check (all-in R or execute Q) before last-hitting
        if not opp_dead and dist_opp <= 0.095 and self_hp >= 0.40:
            if self.champion_key == "Aatrox":
                if self_lvl >= 6.0 and r_ready and opp_hp < (0.68 if self.profile == "aggressive" else 0.58) and dist_opp <= 0.09:
                    return _valid(Action.ALL_IN_R)
            elif self.champion_key == "Teemo":
                if self_lvl >= 6.0 and r_ready and dist_opp <= 0.065 and self_res >= 0.25 and (opp_hp < 0.72 or dist_opp <= 0.036):
                    return _valid(Action.ALL_IN_R)
            elif self.champion_key == "Camille":
                if self_lvl >= 6.0 and r_ready and opp_hp < (0.55 if self.profile == "aggressive" else 0.45) and dist_opp <= 0.060:
                    return _valid(Action.ALL_IN_R)
            elif self.champion_key == "Darius":
                bleed = engine.champs[1 - side].darius_bleed_stacks if engine is not None else 0
                darius_thresh = (0.42 if self.profile == "aggressive" else 0.34) + 0.05 * bleed
                if self_lvl >= 6.0 and r_ready and dist_opp <= 0.048 and (bleed >= 4 or opp_hp < darius_thresh):
                    return _valid(Action.ALL_IN_R)
            elif self.champion_key == "Fiora":
                if self_lvl >= 6.0 and r_ready and dist_opp <= 0.052 and opp_hp < (0.76 if self.profile == "aggressive" else 0.65):
                    return _valid(Action.ALL_IN_R)
            elif self.champion_key == "Sett":
                if self_lvl >= 6.0 and r_ready and dist_opp <= 0.045 and opp_hp < (0.56 if self.profile == "aggressive" else 0.46):
                    return _valid(Action.ALL_IN_R)
            elif self.champion_key == "Mordekaiser":
                if self_lvl >= 6.0 and r_ready and dist_opp <= 0.065 and opp_hp < (0.78 if self.profile == "aggressive" else 0.68):
                    return _valid(Action.ALL_IN_R)
            else:
                if self_lvl >= 6.0 and r_ready and opp_hp < (0.45 if self.profile == "aggressive" else 0.38):
                    return _valid(Action.ALL_IN_R)
            if opp_hp < 0.24 and q_ready:
                return _valid(Action.TRADE_Q)

        # Absorb melee burst if mid-HP and opponent is right on top of us
        if not opp_dead and self_hp < 0.55 and dist_opp <= 0.055 and _should_defensive_w():
            return _valid(Action.DEFENSIVE_W)

        # Immediate turret aggro safety retreat if diving without lethal
        if turret_danger and (opp_dead or opp_hp > 0.25):
            return _valid(Action.RETREAT)

        # Sidestep active enemy spin / linear skillshot threat when W is unavailable
        if (
            not opp_dead
            and opp_e_spinning
            and dist_opp <= 0.068
            and not w_ready
            and self.profile in ("standard", "aggressive")
            and (mask is None or mask[Action.SIDESTEP])
        ):
            return _valid(Action.SIDESTEP)

        # Farm-first priority: secure CS before non-lethal pokes
        if low_hp_minions >= 1.0 and (opp_dead or dist_opp > 0.042 or self_hp >= 0.45):
            return _valid(Action.LAST_HIT)

        # v2 Trading Stance: punish opponent's AA cooldown / CS-step with skill-holding POKE_AA
        if (
            not opp_dead
            and self.profile in ("standard", "aggressive")
            and self_aa_ready
            and self_hp >= 0.48
            and aggro_on_self <= 2.0
            and dist_opp <= 0.065
            and (mask is None or mask[Action.POKE_AA])
            and (
                opp_just_aa_minion
                or (opp_aa_on_cd and dist_opp <= 0.048)
                or (low_hp_allies >= 1.0 and nearest_low_ally_opp <= 0.042 and ally_minions >= enemy_minions - 1.0)
                or (self_keystone_prog >= 0.95 and dist_opp <= 0.052)
            )
            and not opp_e_spinning
            and not opp_w_active_stance
        ):
            if self.profile == "aggressive" or self.rng.random() < 0.65:
                return _valid(Action.POKE_AA)

        # Lv2 / Lv6 spike push: grab the final minion XP to hit Lv2 or Lv6 first
        if (
            not opp_dead
            and self.profile in ("standard", "aggressive")
            and enemy_minions >= 1.0
            and self_hp >= 0.45
            and (
                (self_lvl < 1.5 and opp_lvl < 1.5 and self_xp_to_next <= 0.25)
                or (4.5 <= self_lvl < 5.5 and opp_lvl < 5.5 and self_xp_to_next <= 0.25)
            )
        ):
            return _valid(Action.PUSH_WAVE)

        # Wave-aware trading when healthy and no urgent CS is dying
        min_trade_hp = 0.44 if self.profile == "aggressive" else 0.54
        wave_slack = 2.0 if self.profile == "aggressive" else 1.0
        if not opp_dead and dist_opp <= 0.10 and self_hp >= min_trade_hp:
            if self.champion_key == "Ambessa":
                q2_open = engine is not None and engine.champs[side].ambessa_q2_window > 0.0
                if opp_e_spinning:
                    if w_ready and dist_opp <= 0.065:
                        return _valid(Action.DEFENSIVE_W)
                else:
                    if q_ready and q2_open and dist_opp <= 0.085 and self_hp >= 0.42:
                        return _valid(Action.TRADE_Q)
                    if self_hp < 0.78 and w_ready and dist_opp <= 0.075:
                        return _valid(Action.DEFENSIVE_W)
                    if self_res >= 0.35 and dist_opp <= 0.095 and ally_minions >= enemy_minions - wave_slack:
                        if self.profile == "aggressive" or self.rng.random() < 0.55:
                            if q_ready:
                                return _valid(Action.TRADE_Q)
                            if e_ready and dist_opp <= 0.085:
                                return _valid(Action.EXTENDED_E)
            elif self.champion_key == "KSante":
                q3_ready = engine is not None and engine.champs[side].ksante_q_stacks >= 2
                if opp_e_spinning:
                    if w_ready and dist_opp <= 0.055 and (mask is None or mask[Action.DEFENSIVE_W]):
                        return _valid(Action.DEFENSIVE_W)
                else:
                    if q_ready and q3_ready and dist_opp <= 0.065:
                        return _valid(Action.TRADE_Q)
                    if (
                        not opp_bp_mitigating
                        and dist_opp <= 0.055
                        and ally_minions >= enemy_minions - wave_slack
                    ):
                        if q_ready and (mask is None or mask[Action.TRADE_Q]):
                            return _valid(Action.TRADE_Q)
                        if e_ready and (mask is None or mask[Action.EXTENDED_E]) and (
                            self.profile == "aggressive" or self.rng.random() < 0.55
                        ):
                            return _valid(Action.EXTENDED_E)
            elif self.champion_key == "Aatrox":
                c_state = engine.champs[side] if engine is not None else None
                q_stage = c_state.aatrox_q_stage if c_state is not None else 0
                q_window_open = c_state is not None and c_state.aatrox_q_window > 0.0
                if opp_e_spinning and w_ready and dist_opp <= 0.058 and (mask is None or mask[Action.DEFENSIVE_W]):
                    return _valid(Action.DEFENSIVE_W)
                if q_window_open and q_ready:
                    if q_stage == 2 and e_ready and dist_opp <= 0.055 and (mask is None or mask[Action.EXTENDED_E]):
                        return _valid(Action.EXTENDED_E)
                    if dist_opp <= 0.052:
                        return _valid(Action.TRADE_Q)
                if (
                    not opp_bp_mitigating
                    and dist_opp <= 0.075
                    and ally_minions >= enemy_minions - wave_slack
                ):
                    if w_ready and 0.025 <= dist_opp <= 0.056 and (mask is None or mask[Action.DEFENSIVE_W]) and (
                        self.profile == "aggressive" or self.rng.random() < 0.45
                    ):
                        return _valid(Action.DEFENSIVE_W)
                    if q_ready and e_ready and 0.035 <= dist_opp <= 0.074 and (mask is None or mask[Action.EXTENDED_E]):
                        return _valid(Action.EXTENDED_E)
                    if q_ready and dist_opp <= 0.056 and (self.profile == "aggressive" or self.rng.random() < 0.65):
                        return _valid(Action.TRADE_Q)
            elif self.champion_key == "Teemo":
                # Ranged top-lane spacing: kite with W if melee gap-closes, save Blind Q for melee engage, poke AA at max range
                if dist_opp <= 0.034:
                    if q_ready and self_res >= 0.22 and (mask is None or mask[Action.TRADE_Q]):
                        return _valid(Action.TRADE_Q)
                    if w_ready and (mask is None or mask[Action.DEFENSIVE_W]):
                        return _valid(Action.DEFENSIVE_W)
                    if mask is None or mask[Action.SIDESTEP]:
                        return _valid(Action.SIDESTEP)
                if 0.032 <= dist_opp <= 0.056 and aggro_on_self <= 3.0:
                    if self_aa_ready and (mask is None or mask[Action.POKE_AA]) and (
                        self.profile == "aggressive" or self.rng.random() < 0.75
                    ):
                        return _valid(Action.POKE_AA)
                    if q_ready and self_res >= 0.35 and dist_opp <= 0.054 and (
                        self.profile == "aggressive" or self.rng.random() < 0.40
                    ):
                        return _valid(Action.TRADE_Q)
            elif self.champion_key == "Camille":
                c_state = engine.champs[side] if engine is not None else None
                q2_charged = (
                    c_state is not None
                    and c_state.camille_q2_window_rem > 0.0
                    and c_state.camille_q2_elapsed >= 1.5
                )
                if q2_charged and q_ready and dist_opp <= 0.045 and (mask is None or mask[Action.TRADE_Q]):
                    return _valid(Action.TRADE_Q)
                if (
                    w_ready
                    and 0.026 <= dist_opp <= 0.052
                    and (mask is None or mask[Action.DEFENSIVE_W])
                    and (self_hp < 0.85 or self.profile == "aggressive" or self.rng.random() < 0.45)
                ):
                    return _valid(Action.DEFENSIVE_W)
                if not opp_bp_mitigating and ally_minions >= enemy_minions - wave_slack:
                    if (
                        e_ready
                        and dist_opp <= 0.072
                        and (mask is None or mask[Action.EXTENDED_E])
                        and (self.profile == "aggressive" or self.rng.random() < 0.55)
                    ):
                        return _valid(Action.EXTENDED_E)
                    if q_ready and dist_opp <= 0.036 and (mask is None or mask[Action.TRADE_Q]):
                        return _valid(Action.TRADE_Q)
            elif self.champion_key == "Darius":
                c_state = engine.champs[side] if engine is not None else None
                opp_state = engine.champs[1 - side] if engine is not None else None
                bleed = opp_state.darius_bleed_stacks if opp_state is not None else 0
                has_might = c_state is not None and c_state.darius_noxian_might_rem > 0.0
                if not opp_bp_mitigating and (ally_minions >= enemy_minions - wave_slack or has_might or bleed >= 3):
                    if e_ready and 0.024 <= dist_opp <= 0.048 and (mask is None or mask[Action.EXTENDED_E]):
                        return _valid(Action.EXTENDED_E)
                    if q_ready and 0.018 <= dist_opp <= 0.042 and (mask is None or mask[Action.TRADE_Q]):
                        return _valid(Action.TRADE_Q)
                    if (has_might or bleed >= 3) and self_aa_ready and dist_opp <= 0.040 and (mask is None or mask[Action.POKE_AA]):
                        return _valid(Action.POKE_AA)
            elif self.champion_key == "Fiora":
                c_state = engine.champs[side] if engine is not None else None
                if opp_e_spinning and w_ready and dist_opp <= 0.062 and (mask is None or mask[Action.DEFENSIVE_W]):
                    return _valid(Action.DEFENSIVE_W)
                if not opp_bp_mitigating and ally_minions >= enemy_minions - wave_slack:
                    if q_ready and dist_opp <= 0.064 and (mask is None or mask[Action.TRADE_Q]) and (
                        self.profile == "aggressive" or self.rng.random() < 0.65
                    ):
                        return _valid(Action.TRADE_Q)
                    if e_ready and dist_opp <= 0.038 and (mask is None or mask[Action.EXTENDED_E]):
                        return _valid(Action.EXTENDED_E)
                    if c_state is not None and c_state.fiora_r_rem > 0.0 and self_aa_ready and dist_opp <= 0.042 and (
                        mask is None or mask[Action.POKE_AA]
                    ):
                        return _valid(Action.POKE_AA)
            elif self.champion_key == "Sett":
                c_state = engine.champs[side] if engine is not None else None
                high_grit = c_state is not None and c_state.sett_grit >= c_state.max_hp * 0.20
                if high_grit and w_ready and dist_opp <= 0.060 and (mask is None or mask[Action.DEFENSIVE_W]):
                    return _valid(Action.DEFENSIVE_W)
                if not opp_bp_mitigating and ally_minions >= enemy_minions - wave_slack:
                    if e_ready and dist_opp <= 0.042 and (mask is None or mask[Action.EXTENDED_E]) and (
                        self.profile == "aggressive" or self.rng.random() < 0.60
                    ):
                        return _valid(Action.EXTENDED_E)
                    if q_ready and dist_opp <= 0.045 and (mask is None or mask[Action.TRADE_Q]):
                        return _valid(Action.TRADE_Q)
            elif self.champion_key == "Mordekaiser":
                c_state = engine.champs[side] if engine is not None else None
                p_active = c_state is not None and c_state.morde_p_active_rem > 0.0
                w_stored = c_state is not None and c_state.morde_w_recast_rem <= 0.0 and c_state.morde_w_store >= c_state.max_hp * 0.16
                if w_stored and self_hp < 0.72 and w_ready and dist_opp <= 0.055 and (mask is None or mask[Action.DEFENSIVE_W]):
                    return _valid(Action.DEFENSIVE_W)
                if not opp_bp_mitigating and (ally_minions >= enemy_minions - wave_slack or p_active):
                    if e_ready and 0.026 <= dist_opp <= 0.072 and (mask is None or mask[Action.EXTENDED_E]) and (
                        self.profile == "aggressive" or self.rng.random() < 0.55
                    ):
                        return _valid(Action.EXTENDED_E)
                    if q_ready and dist_opp <= 0.064 and (mask is None or mask[Action.TRADE_Q]):
                        return _valid(Action.TRADE_Q)
                    if p_active and self_aa_ready and dist_opp <= 0.042 and (mask is None or mask[Action.POKE_AA]):
                        return _valid(Action.POKE_AA)
            else:
                if (
                    not opp_w_active_stance
                    and not opp_bp_mitigating
                    and dist_opp <= 0.055
                    and ally_minions >= enemy_minions - (1.0 if self.profile == "aggressive" else 0.0)
                ):
                    if self.profile == "aggressive" or self.rng.random() < 0.55:
                        if q_ready and e_ready and (ally_minions >= enemy_minions or self.profile == "aggressive"):
                            return _valid(Action.EXTENDED_E)
                        if q_ready:
                            return _valid(Action.TRADE_Q)

        # Wave management
        if low_hp_minions >= 1.0:
            return _valid(Action.LAST_HIT)

        if opp_dead or (self_hp > opp_hp + 0.22 and self_pos < 0.64):
            return _valid(Action.PUSH_WAVE)

        if enemy_minions >= 4.0 and self_pos < 0.46:
            return _valid(Action.FREEZE_THIN)

        if self.rng.random() < 0.15 and self.profile == "aggressive" and self_pos < 0.58:
            return _valid(Action.PUSH_WAVE)

        return _valid(Action.HOLD_SPACE)


class OpponentPoolPolicy:
    """League self-play opponent pool that samples an opponent policy per episode."""

    def __init__(
        self,
        policies: list[Callable[[list[float], list[bool] | None, TopLaneSimEngine | None, int], int]],
        weights: list[float] | None = None,
        seed: int = 0,
    ) -> None:
        if not policies:
            raise ValueError("OpponentPoolPolicy requires at least one policy.")
        self.policies = list(policies)
        self.weights = list(weights) if weights is not None else [1.0] * len(self.policies)
        self.rng = random.Random(seed)
        self._active_by_env: dict[int, tuple[int, int]] = {}

    def __call__(
        self,
        obs: list[float],
        mask: list[bool] | None = None,
        engine: TopLaneSimEngine | None = None,
        side: int = 1,
    ) -> int:
        env_key = id(engine) if engine is not None else 0
        ep_id = engine.episode_id if engine is not None else 0
        cached = self._active_by_env.get(env_key)
        if cached is None or cached[0] != ep_id:
            idx = self.rng.choices(
                range(len(self.policies)),
                weights=self.weights,
                k=1,
            )[0]
            self._active_by_env[env_key] = (ep_id, idx)
        else:
            idx = cached[1]
        return int(self.policies[idx](obs, mask, engine, side))


def evaluate_policy(
    engine_factory: Callable[[int], TopLaneSimEngine],
    agent_policy: Callable[[list[float], list[bool], TopLaneSimEngine, int], int],
    opponent_policy: Callable[[list[float], list[bool], TopLaneSimEngine, int], int],
    *,
    n_episodes: int = 20,
    agent_side: int = 0,
    base_seed: int = 1000,
) -> dict[str, Any]:
    """Evaluate an agent policy against an opponent policy across n_episodes."""
    records: list[dict[str, Any]] = []
    for ep in range(n_episodes):
        engine = engine_factory(base_seed + ep)
        done = False
        ep_reward = 0.0
        while not done:
            obs_b = engine.get_observation(0)
            mask_b = engine.get_action_mask(0)
            obs_r = engine.get_observation(1)
            mask_r = engine.get_action_mask(1)

            if agent_side == 0:
                act_b = agent_policy(obs_b, mask_b, engine, 0)
                act_r = opponent_policy(obs_r, mask_r, engine, 1)
            else:
                act_b = opponent_policy(obs_b, mask_b, engine, 0)
                act_r = agent_policy(obs_r, mask_r, engine, 1)

            _, rew, terminated, truncated, _ = engine.step(act_b, act_r, agent_side=agent_side)
            ep_reward += rew
            done = terminated or truncated

        rec = engine.export_timeline_record(side=agent_side)
        rec["episode_reward"] = round(ep_reward, 3)
        c = engine.champs[agent_side]
        rec["action_counts"] = dict(c.action_counts)
        records.append(rec)

    def _avg(key: str) -> float:
        vals = [float(r[key]) for r in records if r.get(key) is not None]
        return round(sum(vals) / len(vals), 2) if vals else 0.0

    return {
        "episodes": n_episodes,
        "mean_reward": _avg("episode_reward"),
        "mean_gold_diff_14": _avg("gold_diff_14"),
        "mean_xp_diff_14": _avg("xp_diff_14"),
        "mean_cs_diff_14": _avg("cs_diff_14"),
        "mean_solo_kills_14": _avg("solo_kills_14"),
        "mean_deaths_14": round(
            sum(r.get("solo_deaths_14", 0) for r in records) / len(records),
            2,
        ),
        "mean_plates_taken_14": _avg("plates_taken_14"),
        "mean_first_recall_sec": _avg("first_recall_sec"),
        "win_rate_by_gold_lead": round(
            sum(1 for r in records if (r.get("gold_diff_14") or 0) > 0) / len(records),
            3,
        ),
        "records": records,
    }
