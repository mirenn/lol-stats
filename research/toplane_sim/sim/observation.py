from __future__ import annotations

from typing import Any

from ..champions import (
    CHAMPION_SLOT_ID,
    MAX_CHAMPION_SLOTS,
)
from .constants import (
    Action,
    BASE_OBS_DIM,
    BLUE_TURRET_POS,
    LANE_UNITS_PER_NORM,
    NUM_ACTIONS,
    RED_TURRET_POS,
    SHOP_ACTION_TO_BRANCH,
    SHOP_ACTIONS,
    TOP_BUSHES,
    TURRET_RANGE,
    WARD_CAST_RANGE,
    XP_THRESHOLDS,
)
from .entities import (
    ChampionState,
    bush_index,
    dist_2d,
)


class ObservationMixin:
    """Observation history, replay frame snapshots, action masks, and timeline export."""

    def _init_obs_history(self) -> None:
        for side in (0, 1):
            single = self.get_single_observation(side)
            self._obs_history[side] = [list(single) for _ in range(self.frame_stack)]

    def _push_obs_history(self) -> None:
        for side in (0, 1):
            single = self.get_single_observation(side)
            hist = self._obs_history[side]
            if not hist:
                self._obs_history[side] = [list(single) for _ in range(self.frame_stack)]
            else:
                hist.insert(0, single)
                if len(hist) > self.frame_stack:
                    del hist[self.frame_stack :]

    def _passive_snapshot(self, c: ChampionState) -> dict[str, Any]:
        if c.champion_key == "Aatrox":
            p_max = max(12.0, 22.0 - 0.6 * (c.level - 1))
            return {
                "state": "ready" if c.aatrox_passive_cd <= 0.0 else "cd",
                "cd": round(c.aatrox_passive_cd, 1),
                "max": round(p_max, 1),
            }
        if c.champion_key == "Garen":
            cd = max(0.0, 8.0 - c.passive_ooc_timer)
            active = (not c.is_dead) and c.passive_ooc_timer >= 8.0
            healing = active and c.hp < (c.max_hp - 0.5)
            return {
                "state": "active" if healing else ("ready" if active else "cd"),
                "cd": round(cd, 1),
                "max": 8.0,
            }
        if c.champion_key == "Ambessa":
            return {
                "state": "ready" if c.ambessa_passive_charges > 0 else "idle",
                "stacks": c.ambessa_passive_charges,
                "max": 3,
            }
        if c.champion_key == "KSante":
            return {
                "state": "ready" if c.ksante_mark_rem > 0.0 else "idle",
                "rem": round(c.ksante_mark_rem, 1),
                "max": 4.0,
            }
        if c.champion_key == "Teemo":
            st = "active" if c.teemo_passive_as_rem > 0.0 else ("ready" if c.in_bush else "idle")
            return {
                "state": st,
                "rem": round(c.teemo_passive_as_rem, 1),
                "max": 3.0,
            }
        if c.champion_key == "Camille":
            p_max = 8.0 if c.level >= 13 else (11.0 if c.level >= 7 else 14.0)
            if c.camille_passive_shield > 0.0 and c.camille_passive_shield_rem > 0.0:
                return {
                    "state": "active",
                    "rem": round(c.camille_passive_shield_rem, 1),
                    "shield_type": c.camille_passive_shield_type,
                    "max": 2.0,
                }
            return {
                "state": "ready" if c.camille_passive_cd <= 0.0 else "cd",
                "cd": round(c.camille_passive_cd, 1),
                "max": p_max,
            }
        if c.champion_key == "Darius":
            opp = self.champs[1 - c.side]
            if c.darius_noxian_might_rem > 0.0:
                return {
                    "state": "active",
                    "rem": round(c.darius_noxian_might_rem, 1),
                    "stacks": 5,
                    "max": 5.0,
                }
            if opp.darius_bleed_stacks > 0:
                return {
                    "state": "ready",
                    "stacks": opp.darius_bleed_stacks,
                    "rem": round(opp.darius_bleed_rem, 1),
                }
            return {"state": "idle", "stacks": 0}
        if c.champion_key == "Fiora":
            if c.fiora_r_rem > 0.0:
                return {
                    "state": "active",
                    "rem": round(c.fiora_r_rem, 1),
                    "max": 8.0,
                    "r_vitals": c.fiora_r_vitals_mask,
                }
            if c.fiora_ms_rem > 0.0:
                return {"state": "active", "rem": round(c.fiora_ms_rem, 1), "max": 1.75}
            if c.fiora_vital_dir >= 0:
                return {"state": "ready" if c.fiora_vital_arm_rem <= 0.0 else "cd", "vital_dir": c.fiora_vital_dir}
            return {"state": "idle"}
        if c.champion_key == "Sett":
            max_g = max(1.0, c.max_hp * 0.50)
            return {
                "state": "active" if c.sett_grit >= max_g * 0.50 else ("ready" if c.sett_right_punch else "idle"),
                "grit": round(c.sett_grit, 1),
                "max": round(max_g, 1),
                "right": c.sett_right_punch,
            }
        if c.champion_key == "Mordekaiser":
            return {
                "state": "active" if c.morde_p_active_rem > 0.0 else ("ready" if c.morde_p_stacks > 0 else "idle"),
                "stacks": c.morde_p_stacks,
                "rem": round(c.morde_p_active_rem, 1),
            }
        return {"state": "idle"}

    def _snapshot_replay_frame(self, action_blue: int, action_red: int) -> None:
        self.replay_frames.append(
            {
                "t": round(self.t, 2),
                "actions": [action_blue, action_red],
                "champs": [
                    {
                        "side": c.side,
                        "key": c.champion_key,
                        "pos": round(c.pos, 4),
                        "lat": round(c.lat, 3),
                        "facing": round(c.facing, 3),
                        "in_bush": c.in_bush,
                        "hidden": (not c.is_dead) and (not self._can_see(self.champs[1 - c.side], c)),
                        "bush_reveal": round(c.bush_reveal_rem, 1),
                        "ward_cd": round(c.ward_cd, 1),
                        "hp": round(c.hp, 1),
                        "max_hp": round(c.max_hp, 1),
                        "shield": round(c.shield + c.camille_passive_shield, 1),
                        "res": round(c.resource, 1),
                        "max_res": round(c.max_resource, 1),
                        "lvl": c.level,
                        "xp": c.xp,
                        "cs": c.cs,
                        "gold": int(round(c.total_gold)),
                        "cur_gold": int(round(c.current_gold)),
                        "kills": c.kills,
                        "deaths": c.deaths,
                        "dead": c.is_dead,
                        "respawn": round(c.respawn_timer, 1),
                        "recall": round(c.recall_channel, 1),
                        "tp": round(c.tp_channel, 1),
                        "e_spin": round(c.e_spin_rem, 1),
                        "w_shield": round(c.w_shield_rem, 1),
                        "silence": round(c.silence_rem, 1),
                        "suppress": round(c.suppress_rem, 2),
                        "blind": round(c.blind_rem, 1),
                        "poison": round(max(c.poison_dot_rem, c.teemo_shroom_dot_rem), 1),
                        **(
                            {
                                "q_stage": c.aatrox_q_stage,
                                "q_cast": round(c.aatrox_q_cast_rem, 2),
                                **(
                                    {
                                        "q_cast_stage": c.aatrox_q_cast_stage,
                                        "q_cast_facing": round(c.aatrox_q_cast_facing, 3),
                                    }
                                    if c.aatrox_q_cast_rem > 0.0
                                    else {}
                                ),
                                "w_cast": round(c.aatrox_w_cast_rem, 2),
                                **(
                                    {
                                        "w_cast_facing": round(c.aatrox_w_cast_facing, 3),
                                    }
                                    if c.aatrox_w_cast_rem > 0.0
                                    else {}
                                ),
                                **(
                                    {
                                        "w_proj": [
                                            round(c.aatrox_w_proj_pos, 4),
                                            round(c.aatrox_w_proj_lat, 3),
                                            round(c.aatrox_w_proj_facing, 3),
                                            round(c.aatrox_w_proj_traveled, 4),
                                        ],
                                    }
                                    if c.aatrox_w_proj_active
                                    else {}
                                ),
                                "w_tether": round(c.aatrox_w_tether_rem, 2),
                                **(
                                    {
                                        "w_anchor": round(c.aatrox_w_anchor_pos, 4),
                                        "w_anchor_lat": round(c.aatrox_w_anchor_lat, 3),
                                        "w_anchor_facing": round(c.aatrox_w_anchor_facing, 3),
                                    }
                                    if c.aatrox_w_tether_rem > 0.0
                                    else {}
                                ),
                            }
                            if c.champion_key == "Aatrox"
                            else {}
                        ),
                        **(
                            {
                                "q_buff": round(c.garen_q_buff_rem, 2),
                                "q_ms": round(c.garen_q_ms_rem, 2),
                            }
                            if c.champion_key == "Garen"
                            else {}
                        ),
                        **(
                            {
                                "q1_buff": round(c.camille_q1_buff_rem, 2),
                                "q2_win": round(c.camille_q2_window_rem, 2),
                                "q2_elapsed": round(c.camille_q2_elapsed, 2),
                                "q2_buff": round(c.camille_q2_buff_rem, 2),
                                "w_cast": round(c.camille_w_cast_rem, 2),
                                "w_cast_facing": round(c.camille_w_cast_facing, 3),
                                "e_wall": round(c.camille_e_wall_rem, 2),
                                "e_as": round(c.camille_e_as_rem, 2),
                                "r_untargetable": round(c.camille_r_untargetable_rem, 2),
                                "r_zone": round(c.camille_r_zone_rem, 2),
                                "r_zone_pos": round(c.camille_r_zone_pos, 4),
                                "r_zone_lat": round(c.camille_r_zone_lat, 3),
                                "p_shield_type": c.camille_passive_shield_type,
                            }
                            if c.champion_key == "Camille"
                            else {}
                        ),
                        **(
                            {
                                "darius_q_cast": round(c.darius_q_cast_rem, 2),
                                "darius_w_buff": round(c.darius_w_buff_rem, 2),
                                "darius_might": round(c.darius_noxian_might_rem, 2),
                            }
                            if c.champion_key == "Darius"
                            else {}
                        ),
                        **(
                            {
                                "bleed_stacks": c.darius_bleed_stacks,
                                "bleed_rem": round(c.darius_bleed_rem, 2),
                            }
                            if c.darius_bleed_stacks > 0 and c.darius_bleed_rem > 0.0
                            else {}
                        ),
                        **(
                            {
                                "fiora_w_parry": round(c.fiora_w_parry_rem, 2),
                                "fiora_w_facing": round(c.fiora_w_facing, 3),
                                "fiora_e_charges": c.fiora_e_charges,
                                "fiora_r_rem": round(c.fiora_r_rem, 2),
                                "fiora_r_heal_zone": round(c.fiora_r_heal_zone_rem, 2),
                                "fiora_r_heal_pos": round(c.fiora_r_heal_pos, 4),
                                "fiora_r_heal_lat": round(c.fiora_r_heal_lat, 3),
                            }
                            if c.champion_key == "Fiora"
                            else {}
                        ),
                        **(
                            {
                                "fiora_vital_dir": self.champs[1 - c.side].fiora_vital_dir,
                                "fiora_vital_armed": self.champs[1 - c.side].fiora_vital_arm_rem <= 0.0,
                                "fiora_r_vitals": self.champs[1 - c.side].fiora_r_vitals_mask,
                            }
                            if self.champs[1 - c.side].champion_key == "Fiora"
                            and (
                                self.champs[1 - c.side].fiora_vital_dir >= 0
                                or self.champs[1 - c.side].fiora_r_vitals_mask > 0
                            )
                            else {}
                        ),
                        **(
                            {
                                "sett_grit": round(c.sett_grit, 1),
                                "sett_max_grit": round(c.max_hp * 0.50, 1),
                                "sett_right_punch": c.sett_right_punch,
                                "sett_q_charges": c.sett_q_charges,
                                "sett_w_cast": round(c.sett_w_cast_rem, 2),
                                "sett_w_facing": round(c.sett_w_facing, 3),
                            }
                            if c.champion_key == "Sett"
                            else {}
                        ),
                        **(
                            {
                                "morde_p_stacks": c.morde_p_stacks,
                                "morde_p_active": round(c.morde_p_active_rem, 2),
                                "morde_q_cast": round(c.morde_q_cast_rem, 2),
                                "morde_q_facing": round(c.morde_q_facing, 3),
                                "morde_w_store": round(c.morde_w_store, 1),
                                "morde_w_max": round(c.max_hp * 0.30, 1),
                                "morde_w_recast": round(c.morde_w_recast_rem, 2),
                                "morde_e_cast": round(c.morde_e_cast_rem, 2),
                                "morde_e_facing": round(c.morde_e_facing, 3),
                                "morde_r_rem": round(c.morde_r_rem, 2),
                                "morde_r_cx": round(c.morde_r_center_pos, 4),
                                "morde_r_clat": round(c.morde_r_center_lat, 3),
                            }
                            if c.champion_key == "Mordekaiser"
                            else {}
                        ),
                        "ranged": c.is_ranged(),
                        "aa_range": round(c.aa_range(), 4),
                        "aa_cd": round(c.aa_cd, 2),
                        "passive": self._passive_snapshot(c),
                        "q_cd": round(c.q_cd, 1),
                        "w_cd": round(c.w_cd, 1),
                        "e_cd": round(c.e_cd, 1),
                        "r_cd": round(c.r_cd, 1),
                        "ranks": [c.q_rank, c.w_rank, c.e_rank, c.r_rank],
                        "sp": c.unspent_skill_points,
                        "ad": round(c.total_ad(), 1),
                        "ap": round(c.total_ap(), 1),
                        "ar": round(c.total_armor(), 1),
                        "mr": round(c.total_mr(), 1),
                        "as": round(c.attack_speed(), 2),
                        "ah": int(round(c.ability_haste())),
                        "ms": int(round(c.move_speed_norm() * LANE_UNITS_PER_NORM)),
                        "spell": c.summoner_spell,
                        "tp_cd": round(c.tp_cd, 1),
                        "ig_cd": round(c.ignite_cd, 1),
                        "rune": {
                            "conq": c.conq_stacks,
                            "conq_t": round(c.conq_rem, 1),
                            "pr_hits": c.pr_hits,
                            "pr_on": round(c.pr_active_rem, 1),
                            "pr_cd": round(c.pr_cd, 1),
                            "grasp": round(c.grasp_combat_sec, 1),
                            "grasp_hp": round(c.grasp_bonus_hp, 1),
                            "elec_hits": c.elec_hits,
                            "elec_cd": round(c.elec_cd, 1),
                            "bp_on": round(c.bp_active_rem, 1),
                            "bp_cd": round(c.bp_cd, 1),
                            "sw": round(c.sw_regen_rem, 1),
                        },
                        "items": list(c.items),
                    }
                    for c in self.champs
                ],
                "turrets": [
                    {
                        "side": t.side,
                        "pos": t.pos,
                        "lat": t.lat,
                        "hp": round(t.hp, 1),
                        "max_hp": t.max_hp,
                        "plates": t.plates_remaining,
                        "ad": int(round(t.base_ad)),
                        "heat": t.heat_stacks,
                    }
                    for t in self.turrets
                ],
                "minions": [
                    {
                        "uid": m.uid,
                        "side": m.side,
                        "kind": m.kind,
                        "pos": round(m.pos, 4),
                        "lat": round(m.lat, 3),
                        "hp": round(m.hp, 1),
                        "max_hp": round(m.max_hp, 1),
                        "ad": round(m.ad, 1),
                        "aggro": m.aggro_target == "champ",
                        "aggro_t": round(m.aggro_timer, 1),
                        "atk": m.atk,
                    }
                    for m in self.minions
                    if m.hp > 0.0
                ],
                "traps": [
                    {
                        "uid": tr.uid,
                        "side": tr.side,
                        "pos": round(tr.pos, 4),
                        "lat": round(tr.lat, 3),
                        "armed": tr.arm_timer <= 0.0,
                    }
                    for tr in self.traps
                ],
                "wards": [
                    {
                        "uid": w.uid,
                        "side": w.side,
                        "bush": w.bush_idx,
                        "pos": round(w.pos, 4),
                        "lat": round(w.lat, 3),
                        "rem": round(w.rem, 1),
                    }
                    for w in self.wards
                ],
                "events": list(self._pending_events),
            }
        )
        self._pending_events.clear()

    def get_action_mask(self, side: int) -> list[bool]:
        c = self.champs[side]
        opp = self.champs[1 - side]
        if c.is_dead:
            mask = [False] * NUM_ACTIONS
            mask[Action.HOLD_SPACE] = True
            return mask

        if c.tp_channel > 0.0:
            mask = [False] * NUM_ACTIONS
            mask[Action.HOLD_SPACE] = True
            return mask

        dist_opp = dist_2d(c.pos, c.lat, opp.pos, opp.lat) if not opp.is_dead else 1.0
        opp_visible = self._can_see(c, opp)
        at_fountain = c.at_fountain()
        q_req = (
            (25.0 + 5.0 * c.q_rank)
            if c.champion_key == "Darius"
            else ((15.0 + 5.0 * c.q_rank) if c.champion_key == "Fiora" else c.kit.q_cost)
        )
        has_energy_q = (
            (c.champion_key == "Ambessa" and c.ambessa_q2_window > 0.0)
            or (c.champion_key == "Camille" and c.camille_q2_window_rem > 0.0)
            or (c.resource >= q_req)
        )
        w_req = (50.0 + 5.0 * max(0, c.w_rank - 1)) if c.champion_key == "Camille" else c.kit.w_cost
        has_energy_w = c.resource >= w_req
        e_req = (80.0 - 10.0 * c.e_rank) if c.champion_key == "Darius" else c.kit.e_cost
        has_energy_e = (
            (c.champion_key == "Camille" and c.camille_e_wall_rem > 0.0)
            or (c.resource >= e_req)
        )
        r_req = (
            0.0
            if (c.champion_key == "Darius" and (c.r_rank >= 3 or c.darius_r_reset_rem > 0.0))
            else c.kit.r_cost
        )
        targeted_r_champ = c.champion_key in ("Garen", "KSante", "Camille", "Darius", "Fiora", "Sett", "Mordekaiser")

        mask = [True] * NUM_ACTIONS
        mask[Action.TRADE_Q] = (
            not opp.is_dead
            and c.q_rank > 0
            and c.q_cd <= 0.0
            and not (c.champion_key == "Sett" and c.sett_q_charges > 0)
            and has_energy_q
            and c.silence_rem <= 0.0
            and dist_opp <= 0.16
            and (opp_visible or c.champion_key != "Teemo")
        )
        mask[Action.DEFENSIVE_W] = (
            c.w_rank > 0
            and c.w_cd <= 0.0
            and has_energy_w
            and c.silence_rem <= 0.0
            and not at_fountain
            and (c.champion_key != "Aatrox" or (not opp.is_dead and dist_opp <= 0.12))
        )
        mask[Action.EXTENDED_E] = (
            c.e_rank > 0
            and c.e_cd <= 0.0
            and has_energy_e
            and c.silence_rem <= 0.0
            and dist_opp <= 0.18
        )
        mask[Action.ALL_IN_R] = (
            not opp.is_dead
            and c.r_rank > 0
            and c.r_cd <= 0.0
            and c.resource >= r_req
            and c.silence_rem <= 0.0
            and dist_opp <= 0.16
            and (opp_visible or not targeted_r_champ)
        )
        s_self = self._s_self(c.pos, side)
        can_buy = self._can_afford_any_item(c)
        needs_heal = c.hp < c.max_hp * 0.45
        opp_b = -1 if opp.is_dead else bush_index(opp.pos, opp.lat)
        c_b = bush_index(c.pos, c.lat)
        safe_recall_spot = (
            opp.is_dead
            or (dist_opp >= 0.14 and c.passive_ooc_timer >= 2.0)
            or (s_self <= 0.30 and dist_opp >= 0.09 and c.passive_ooc_timer >= 2.0)
            or (c.in_bush and opp_b != c_b and dist_opp >= 0.08 and c.passive_ooc_timer >= 2.0)
        )
        can_continue_recall = c.recall_channel > 0.0 and (opp.is_dead or dist_opp >= 0.10)
        mask[Action.RETREAT] = (s_self > 0.34) and (
            (c.hp < c.max_hp * 0.72)
            or (dist_opp <= 0.10 and c.hp < c.max_hp * 0.85)
            or (c.attacked_enemy_champ_timer > 0.0 and c.hp < c.max_hp * 0.80)
        )
        mask[Action.RECALL] = (at_fountain and (not c.manual_shop) and can_buy) or (
            s_self >= 0.20 and (can_buy or needs_heal) and (safe_recall_spot or can_continue_recall)
        )
        mask[Action.TELEPORT_LANE] = (c.summoner_spell == "tp") and at_fountain and c.tp_cd <= 0.0
        mask[Action.BUSH_STEP] = 0.26 <= c.pos <= 0.74
        mask[Action.POKE_AA] = (
            not opp.is_dead
            and opp_visible
            and not at_fountain
            and c.e_spin_rem <= 0.0
            and c.blind_rem <= 0.0
            and c.suppress_rem <= 0.0
            and c.aatrox_q_cast_rem <= 0.0
            and c.camille_w_cast_rem <= 0.0
            and c.camille_e_wall_rem <= 0.0
            and c.darius_q_cast_rem <= 0.0
            and c.fiora_w_parry_rem <= 0.0
            and c.sett_w_cast_rem <= 0.0
            and c.morde_q_cast_rem <= 0.0
            and dist_opp <= max(0.095, c.aa_range() + 0.05)
            and c.aa_cd <= self.decision_dt + 1e-6
        )
        mask[Action.SIDESTEP] = (
            not opp.is_dead
            and not at_fountain
            and dist_opp <= 0.14
        )
        has_wardable_bush = any(
            (not self._has_active_ward_in_bush(c.side, i))
            and dist_2d(c.pos, c.lat, (tb[0] + tb[1]) * 0.5, -0.78) <= WARD_CAST_RANGE + 0.045
            for i, tb in enumerate(TOP_BUSHES)
        )
        mask[Action.WARD_BUSH] = (
            not at_fountain
            and c.ward_cd <= 0.0
            and 0.30 <= c.pos <= 0.70
            and has_wardable_bush
        )
        any_shop_valid = False
        for s_act in SHOP_ACTIONS:
            branch = SHOP_ACTION_TO_BRANCH[s_act]
            valid_shop = at_fountain and self._can_afford_branch(c, branch)
            mask[s_act] = valid_shop
            if valid_shop:
                any_shop_valid = True
        if at_fountain and c.manual_shop and any_shop_valid and c.current_gold >= 700.0:
            mask[Action.PUSH_WAVE] = False
            mask[Action.FREEZE_THIN] = False
        if at_fountain and c.hp < c.max_hp * 0.92:
            mask[Action.HOLD_SPACE] = True
        return mask

    def get_single_observation(self, side: int) -> list[float]:
        c = self.champs[side]
        opp = self.champs[1 - side]
        own_turret = self.turrets[side]
        enemy_turret = self.turrets[1 - side]

        s_self = self._s_self(c.pos, side)
        s_opp = self._s_self(opp.pos, side)

        next_xp = XP_THRESHOLDS[c.level] if c.level < 11 else XP_THRESHOLDS[-1]
        prev_xp = XP_THRESHOLDS[c.level - 1]
        xp_span = max(1, next_xp - prev_xp)
        xp_prog = min(1.0, max(0.0, (c.xp - prev_xp) / xp_span))

        ally_near = [m for m in self.minions if m.side == side and dist_2d(m.pos, m.lat, c.pos, c.lat) <= 0.14]
        enemy_near = [m for m in self.minions if m.side != side and dist_2d(m.pos, m.lat, c.pos, c.lat) <= 0.14]
        enemy_cannon = 1.0 if any(m.kind == "cannon" for m in enemy_near) else 0.0
        low_hp_enemies = sum(1 for m in enemy_near if m.hp <= max(c.total_ad() * 2.1, 150.0))
        if enemy_near:
            wave_front = sum(self._s_self(m.pos, side) for m in enemy_near) / len(enemy_near)
        else:
            wave_front = 0.50

        # v2 Trading Stance & micro features
        opp_lh_thresh = max(opp.total_ad() * 2.1, 150.0)
        low_allies = [m for m in ally_near if m.hp <= opp_lh_thresh]
        if low_allies and not opp.is_dead:
            nearest_low_ally_to_opp = min(dist_2d(m.pos, m.lat, opp.pos, opp.lat) for m in low_allies)
        else:
            nearest_low_ally_to_opp = 1.0

        aggro_on_self = sum(1 for m in self.minions if m.side != side and m.hp > 0.0 and m.aggro_target == "champ")
        aggro_on_opp = sum(1 for m in self.minions if m.side == side and m.hp > 0.0 and m.aggro_target == "champ")

        self_aa_interval = 1.0 / max(0.5, c.attack_speed())
        opp_aa_interval = 1.0 / max(0.5, opp.attack_speed())
        ally_tanking_enemy_turret = any(
            m.side == side and m.hp > 0.0 and dist_2d(m.pos, m.lat, enemy_turret.pos, enemy_turret.lat) <= TURRET_RANGE
            for m in self.minions
        )
        turret_aggro_danger = (
            1.0
            if (
                not c.is_dead
                and enemy_turret.hp > 0.0
                and dist_2d(c.pos, c.lat, enemy_turret.pos, enemy_turret.lat) <= TURRET_RANGE
                and (c.attacked_enemy_champ_timer > 0.0 or not ally_tanking_enemy_turret)
            )
            else 0.0
        )

        def _keystone_prog(ch: ChampionState) -> float:
            ks = ch.runes.keystone
            if ks == "conqueror":
                return min(1.0, ch.conq_stacks / 12.0)
            if ks == "phase_rush":
                return 1.0 if ch.pr_active_rem > 0.0 else min(1.0, ch.pr_hits / 3.0)
            if ks == "grasp":
                return min(1.0, ch.grasp_combat_sec / 4.0)
            if ks == "electrocute":
                return min(1.0, ch.elec_hits / 3.0)
            return 0.0

        def _keystone_cd_norm(ch: ChampionState) -> float:
            ks = ch.runes.keystone
            if ks == "phase_rush":
                return min(1.0, ch.pr_cd / 30.0)
            if ks == "electrocute":
                return min(1.0, ch.elec_cd / 20.0)
            return 0.0

        q_max = c.kit.q_cd[max(0, c.q_rank - 1)]
        w_max = c.kit.w_cd[max(0, c.w_rank - 1)]
        e_max = c.kit.e_cd[max(0, c.e_rank - 1)]
        r_max = c.kit.r_cd[max(0, c.r_rank - 1)]

        def _clip(v: float, lo: float = -2.0, hi: float = 2.0) -> float:
            return max(lo, min(hi, float(v)))

        def _res_frac(ch: ChampionState) -> float:
            if ch.max_resource > 0.0:
                return _clip(ch.resource / ch.max_resource, 0.0, 1.0)
            if ch.champion_key == "Sett":
                return _clip(ch.sett_grit / max(1.0, ch.max_hp * 0.50), 0.0, 1.0)
            if ch.champion_key == "Mordekaiser":
                return _clip(ch.morde_w_store / max(1.0, ch.max_hp * 0.30), 0.0, 1.0)
            return 1.0

        obs: list[float] = [
            _clip((self.t - 60.0) / 780.0, 0.0, 1.0),
            _clip(c.hp / max(1.0, c.max_hp), 0.0, 1.0),
            _clip((c.shield + c.camille_passive_shield) / max(1.0, c.max_hp), 0.0, 1.0),
            _res_frac(c),
            _clip(s_self, 0.0, 1.0),
            _clip(c.level / 11.0, 0.0, 1.0),
            xp_prog,
            _clip(c.current_gold / 3000.0, 0.0, 2.0),
            _clip(c.item_gold_spent / 6000.0, 0.0, 2.0),
            _clip(c.q_cd / max(1.0, q_max), 0.0, 1.0) if c.q_rank > 0 else 1.0,
            _clip(c.w_cd / max(1.0, w_max), 0.0, 1.0) if c.w_rank > 0 else 1.0,
            _clip(c.e_cd / max(1.0, e_max), 0.0, 1.0) if c.e_rank > 0 else 1.0,
            _clip(c.r_cd / max(1.0, r_max), 0.0, 1.0) if c.r_rank > 0 else 1.0,
            1.0 if (c.summoner_spell == "ignite" and c.ignite_cd <= 0.0) else 0.0,
            1.0 if (c.summoner_spell == "tp" and c.tp_cd <= 0.0) else 0.0,
            1.0 if c.flash_cd <= 0.0 else 0.0,
            1.0 if c.recall_channel > 0.0 else 0.0,
            1.0 if c.is_dead else 0.0,
            1.0 if (c.silence_rem > 0.0 or c.blind_rem > 0.0 or c.suppress_rem > 0.0) else 0.0,
            1.0 if c.w_shield_rem > 0.0 else 0.0,
            1.0 if c.e_spin_rem > 0.0 else 0.0,
            _clip(opp.hp / max(1.0, opp.max_hp), 0.0, 1.0),
            _clip((opp.shield + opp.camille_passive_shield) / max(1.0, opp.max_hp), 0.0, 1.0),
            _res_frac(opp),
            _clip(s_opp, 0.0, 1.0),
            _clip(opp.level / 11.0, 0.0, 1.0),
            _clip(opp.item_gold_spent / 6000.0, 0.0, 2.0),
            1.0 if (opp.q_rank > 0 and opp.q_cd <= 0.0) else 0.0,
            1.0 if (opp.w_rank > 0 and opp.w_cd <= 0.0) else 0.0,
            1.0 if (opp.e_rank > 0 and opp.e_cd <= 0.0) else 0.0,
            1.0 if (opp.r_rank > 0 and opp.r_cd <= 0.0) else 0.0,
            1.0 if opp.recall_channel > 0.0 else 0.0,
            1.0 if opp.is_dead else 0.0,
            _clip(dist_2d(c.pos, c.lat, opp.pos, opp.lat), 0.0, 1.0),
            _clip(s_self - BLUE_TURRET_POS, -1.0, 1.0),
            _clip(RED_TURRET_POS - s_self, -1.0, 1.0),
            _clip(len(ally_near) / 10.0, 0.0, 2.0),
            _clip(len(enemy_near) / 10.0, 0.0, 2.0),
            enemy_cannon,
            _clip(low_hp_enemies / 6.0, 0.0, 2.0),
            _clip(wave_front, 0.0, 1.0),
            _clip(enemy_turret.hp / enemy_turret.max_hp, 0.0, 1.0),
            _clip(enemy_turret.plates_remaining / 5.0, 0.0, 1.0),
            _clip(own_turret.hp / own_turret.max_hp, 0.0, 1.0),
            _clip((c.total_gold - opp.total_gold) / 2000.0, -2.0, 2.0),
            _clip((c.xp - opp.xp) / 1500.0, -2.0, 2.0),
            1.0
            if (
                (c.champion_key == "Garen" and c.passive_ooc_timer >= 8.0)
                or (c.champion_key == "Ambessa" and c.ambessa_empowered_aa)
                or (c.champion_key == "KSante" and (c.ksante_mark_rem > 0.0 or c.ksante_q_stacks >= 2 or c.ksante_all_out_rem > 0.0))
                or (c.champion_key == "Aatrox" and (c.aatrox_passive_cd <= 0.0 or c.aatrox_q_stage >= 2 or c.aatrox_r_rem > 0.0))
                or (c.champion_key == "Teemo" and (c.teemo_passive_as_rem > 0.0 or (c.q_rank > 0 and c.q_cd <= 0.0)))
                or (c.champion_key == "Camille" and (c.camille_passive_cd <= 0.0 or c.camille_q2_elapsed >= 1.5 or c.camille_r_zone_rem > 0.0))
                or (c.champion_key == "Darius" and (c.darius_noxian_might_rem > 0.0 or opp.darius_bleed_stacks >= 3))
                or (c.champion_key == "Fiora" and (c.fiora_r_rem > 0.0 or c.fiora_e_charges > 0 or (c.fiora_vital_dir >= 0 and c.fiora_vital_arm_rem <= 0.0)))
                or (c.champion_key == "Sett" and (c.sett_grit >= c.max_hp * 0.20 or c.sett_q_charges > 0 or c.sett_right_punch))
                or (c.champion_key == "Mordekaiser" and (c.morde_p_active_rem > 0.0 or c.morde_p_stacks >= 2 or c.morde_r_rem > 0.0 or c.morde_w_store >= c.max_hp * 0.15))
            )
            else 0.0,
            1.0 if c.champion_key == "Garen" else 0.0,
            _clip(c.lat, -1.0, 1.0),
            _clip(opp.lat, -1.0, 1.0),
            1.0 if c.in_bush else 0.0,
            1.0 if opp.in_bush else 0.0,
            1.0 if (opp.e_spin_rem > 0.0 or opp.ambessa_q2_window > 0.0 or opp.ksante_all_out_rem > 0.0 or opp.aatrox_r_rem > 0.0 or opp.aatrox_q_stage >= 2 or opp.aatrox_q_cast_rem > 0.0 or opp.camille_e_as_rem > 0.0 or opp.camille_r_zone_rem > 0.0 or opp.darius_noxian_might_rem > 0.0 or opp.darius_q_cast_rem > 0.0 or opp.fiora_r_rem > 0.0 or opp.sett_w_cast_rem > 0.0 or opp.sett_grit >= opp.max_hp * 0.25 or opp.morde_p_active_rem > 0.0 or opp.morde_q_cast_rem > 0.0 or opp.morde_e_cast_rem > 0.0 or opp.morde_r_rem > 0.0) else 0.0,
            1.0 if (opp.w_shield_rem > 0.0 or opp.w_dr_rem > 0.0 or opp.aatrox_w_tether_rem > 0.0 or opp.teemo_w_active_rem > 0.0 or opp.camille_passive_shield_rem > 0.0 or opp.camille_w_cast_rem > 0.0 or opp.darius_w_buff_rem > 0.0 or opp.fiora_w_parry_rem > 0.0 or opp.sett_w_cast_rem > 0.0 or opp.morde_w_recast_rem > 0.0) else 0.0,
            (
                1.0
                if (opp.runes.secondary_defense == "bone_plating" and opp.bp_cd <= 0.0 and opp.bp_active_rem <= 0.0)
                else (0.5 if opp.bp_active_rem > 0.0 else 0.0)
            ),
            _clip((XP_THRESHOLDS[opp.level] - opp.xp) / 280.0, 0.0, 1.0) if opp.level < 11 else 1.0,
            # v2 micro/macro observations (indices 56..75)
            _clip(c.aa_cd / max(0.2, self_aa_interval), 0.0, 1.0),
            _clip(opp.aa_cd / max(0.2, opp_aa_interval), 0.0, 1.0),
            1.0 if (opp.last_aa_target == "minion" and opp.aa_cd > 0.0) else 0.0,
            _clip(len(low_allies) / 6.0, 0.0, 2.0),
            _clip(nearest_low_ally_to_opp, 0.0, 1.0),
            _clip(aggro_on_self / 6.0, 0.0, 2.0),
            _clip(aggro_on_opp / 6.0, 0.0, 2.0),
            _clip((self.next_wave_time - self.t) / 30.0, 0.0, 1.0),
            1.0 if ((self.wave_index + 1) % 3) == 0 else 0.0,
            _clip((XP_THRESHOLDS[c.level] - c.xp) / 280.0, 0.0, 1.0) if c.level < 11 else 1.0,
            _clip((c.xp - opp.xp) / 280.0, -1.0, 1.0) if (c.level <= 2 and opp.level <= 2) else 0.0,
            _clip((c.xp - opp.xp) / 680.0, -1.0, 1.0) if (4 <= max(c.level, opp.level) <= 6) else 0.0,
            _keystone_prog(c),
            _keystone_cd_norm(c),
            _keystone_prog(opp),
            (
                1.0
                if (c.runes.secondary_defense == "bone_plating" and c.bp_cd <= 0.0 and c.bp_active_rem <= 0.0)
                else (0.5 if c.bp_active_rem > 0.0 else 0.0)
            ),
            1.0 if (opp.summoner_spell == "ignite" and opp.ignite_cd <= 0.0) else 0.0,
            1.0 if (opp.summoner_spell == "tp" and opp.tp_cd <= 0.0) else 0.0,
            1.0 if c.grievous_rem > 0.0 else 0.0,
            turret_aggro_danger,
            # v3 vision & build-branching observations (indices 76..87)
            _clip(c.bonus_ad() / 100.0, 0.0, 2.0),
            _clip(c.total_armor() / 200.0, 0.0, 2.0),
            _clip(c.total_mr() / 200.0, 0.0, 2.0),
            1.0 if c.has_grievous_item() else 0.0,
            1.0 if c.at_fountain() else 0.0,
            1.0 if c.ward_cd <= 0.0 else 0.0,
            _clip(opp.total_ad() / 200.0, 0.0, 2.0),
            _clip(opp.total_ap() / 200.0, 0.0, 2.0),
            _clip(opp.total_armor() / 200.0, 0.0, 2.0),
            _clip(opp.total_mr() / 200.0, 0.0, 2.0),
            1.0 if self._can_see(c, opp) else 0.0,
            1.0 if (not c.is_dead and not self._can_see(opp, c)) else 0.0,
        ]
        opp_slot = CHAMPION_SLOT_ID.get(opp.champion_key, -1)
        obs.extend(1.0 if i == opp_slot else 0.0 for i in range(MAX_CHAMPION_SLOTS))
        assert len(obs) == BASE_OBS_DIM
        return obs

    def get_observation(self, side: int) -> list[float]:
        cur = self.get_single_observation(side)
        if self.frame_stack <= 1:
            return cur
        hist = self._obs_history[side]
        stacked: list[float] = list(cur)
        for k in range(1, self.frame_stack):
            if k < len(hist):
                stacked.extend(hist[k])
            else:
                stacked.extend(cur)
        assert len(stacked) == self.obs_dim
        return stacked

    def export_timeline_record(self, *, side: int = 0) -> dict[str, Any]:
        """Export simulation episode into a schema compatible with lol_stats.timeline."""
        c = self.champs[side]
        opp = self.champs[1 - side]
        if side == 0:
            frames = list(self.minute_snapshots)
        else:
            frames = [
                {
                    "minute": s["minute"],
                    "lane_pos": round(1.0 - s["opp_lane_pos"], 4),
                    "opp_lane_pos": round(1.0 - s["lane_pos"], 4),
                    "cs": s["opp_cs"],
                    "opp_cs": s["cs"],
                    "cs_diff": -s["cs_diff"],
                    "xp": s["opp_xp"],
                    "opp_xp": s["xp"],
                    "xp_diff": -s["xp_diff"],
                    "gold": s["opp_gold"],
                    "opp_gold": s["gold"],
                    "gold_diff": -s["gold_diff"],
                    "level": s["opp_level"],
                    "opp_level": s["level"],
                    "level_diff": -s["level_diff"],
                    "dmg_to_champs": s["opp_dmg_to_champs"],
                    "opp_dmg_to_champs": s["dmg_to_champs"],
                    "hp_frac": s["opp_hp_frac"],
                    "opp_hp_frac": s["hp_frac"],
                    "plates_taken": s["plates_lost"],
                    "plates_lost": s["plates_taken"],
                }
                for s in self.minute_snapshots
            ]

        snap_by_m = {s["minute"]: s for s in frames}
        f6 = snap_by_m.get(6, {})
        f10 = snap_by_m.get(10, {})
        f14 = snap_by_m.get(14, frames[-1] if frames else {})

        first_recall = c.recalls[0] if c.recalls else None
        return {
            "match_id": f"SIM_{c.champion_key}_vs_{opp.champion_key}_{self.base_seed}",
            "side": "BLUE" if side == 0 else "RED",
            "champion_id": c.stats.champion_id,
            "opponent_champion_id": opp.stats.champion_id,
            "role": "TOP",
            "solo_kills_14": c.solo_kills,
            "solo_deaths_14": c.deaths,
            "gank_deaths_14": 0,
            "plates_taken_14": c.plates_taken,
            "plates_lost_14": opp.plates_taken,
            "first_recall_sec": first_recall["t"] if first_recall else None,
            "first_recall_items": first_recall["items"] if first_recall else [],
            "total_recalls_14": len(c.recalls),
            "cs_diff_6": f6.get("cs_diff"),
            "xp_diff_6": f6.get("xp_diff"),
            "gold_diff_6": f6.get("gold_diff"),
            "cs_diff_10": f10.get("cs_diff"),
            "xp_diff_10": f10.get("xp_diff"),
            "gold_diff_10": f10.get("gold_diff"),
            "cs_diff_14": f14.get("cs_diff"),
            "xp_diff_14": f14.get("xp_diff"),
            "gold_diff_14": f14.get("gold_diff"),
            "frames": frames,
        }
