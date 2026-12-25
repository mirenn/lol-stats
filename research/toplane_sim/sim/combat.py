from __future__ import annotations

import math

from ..champions import (
    BOOTS_UPGRADE_IDS,
    CHAMPION_SHOP_BRANCHES,
    ITEMS,
    lol_stat_at_level,
)
from .constants import (
    AMBESSA_W_RANGE,
    BLUE_FOUNTAIN_POS,
    BUSH_REVEAL_DURATION,
    CAMILLE_Q2_CHARGE_TIME,
    CAMILLE_Q2_WINDOW,
    LANE_WIDTH_NORM,
    MINION_AGGRO_RANGE,
    MINION_BODY_RADIUS,
    RED_FOUNTAIN_POS,
    XP_RANGE,
    XP_THRESHOLDS,
)
from .entities import (
    ChampionState,
    MinionEntity,
    bush_index,
    dist_2d,
    physical_damage_multiplier,
)


class CombatMixin:
    """Combat, XP, rune procs, death handling, vision, recall/shop, and auto-attack mechanics."""

    def _has_active_ward_in_bush(self, side: int, b_idx: int) -> bool:
        if b_idx < 0:
            return False
        return any(w.side == side and w.bush_idx == b_idx and w.rem > 0.0 for w in self.wards)

    def _can_see(self, observer: ChampionState, target: ChampionState) -> bool:
        """True if observer has vision of target (handles top-lane bush fog-of-war and wards)."""
        if target.is_dead:
            return False
        tb = bush_index(target.pos, target.lat)
        if tb < 0:
            return True
        if target.bush_reveal_rem > 0.0:
            return True
        if not observer.is_dead and bush_index(observer.pos, observer.lat) == tb:
            return True
        return self._has_active_ward_in_bush(observer.side, tb)

    def _reveal_if_in_bush(self, c: ChampionState) -> None:
        if c.in_bush:
            c.bush_reveal_rem = max(c.bush_reveal_rem, BUSH_REVEAL_DURATION)

    def _grant_xp(self, c: ChampionState, amount: int) -> None:
        if c.is_dead or amount <= 0:
            return
        c.xp += amount
        while c.level < 11 and c.xp >= XP_THRESHOLDS[c.level]:
            c.level += 1
            old_max = c.max_hp
            new_max = c.computed_max_hp()
            c.max_hp = new_max
            c.hp = min(new_max, c.hp + max(0.0, new_max - old_max))
            if c.stats.resource_type == "Mana":
                c.max_resource += 60.0
                c.resource = min(c.max_resource, c.resource + 60.0)
            if c.manual_skill_up:
                c.unspent_skill_points += 1
            elif c.level - 1 < len(c.skill_order):
                self._apply_skill_point(c, c.skill_order[c.level - 1])
            elif c.level in (6, 11) and c.r_rank < 2:
                self._apply_skill_point(c, "R")
            opp = self.champs[1 - c.side] if len(self.champs) > 1 else None
            self._log_replay_event({
                "type": "level_up",
                "side": c.side,
                "level": c.level,
                "first": bool(opp is not None and c.level > opp.level),
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
            })

    def _award_minion_death(self, minion: MinionEntity, killer_side: int | None) -> None:
        enemy_side = 1 - minion.side
        opp_champ = self.champs[enemy_side]
        if not opp_champ.is_dead and dist_2d(opp_champ.pos, opp_champ.lat, minion.pos, minion.lat) <= XP_RANGE:
            self._grant_xp(opp_champ, minion.xp_value)
        if killer_side == enemy_side and not opp_champ.is_dead:
            opp_champ.cs += 1
            opp_champ.current_gold += minion.gold_value
            opp_champ.total_gold += minion.gold_value
            self._log_replay_event({
                "type": "cs",
                "side": enemy_side,
                "gold": minion.gold_value,
                "kind": minion.kind,
                "pos": round(minion.pos, 4),
                "lat": round(minion.lat, 3),
            })

    def _on_champ_hit_runes(
        self,
        attacker: ChampionState,
        target: ChampionState,
        dealt: float,
        *,
        is_aa: bool,
        count_for_3hit: bool = True,
    ) -> None:
        heal_mult = 0.6 if attacker.grievous_rem > 0.0 else 1.0
        ks = attacker.runes.keystone
        if ks == "conqueror":
            attacker.conq_stacks = min(12, attacker.conq_stacks + 2)
            attacker.conq_rem = 5.0
            if attacker.conq_stacks >= 12 and dealt > 0.0:
                attacker.hp = min(attacker.max_hp, attacker.hp + dealt * 0.08 * heal_mult)
        elif ks == "phase_rush":
            if count_for_3hit and attacker.pr_cd <= 0.0 and attacker.pr_active_rem <= 0.0:
                attacker.pr_hits += 1
                attacker.pr_window_rem = 4.0
                if attacker.pr_hits >= 3:
                    attacker.pr_active_rem = 3.0
                    attacker.pr_cd = max(15.0, 30.0 - 1.2 * (attacker.level - 1))
                    attacker.pr_hits = 0
                    attacker.pr_window_rem = 0.0
                    self._log_replay_event({
                        "type": "rune_proc",
                        "side": attacker.side,
                        "rune": "phase_rush",
                        "pos": round(attacker.pos, 4),
                        "lat": round(attacker.lat, 3),
                    })
        elif ks == "electrocute":
            if count_for_3hit and attacker.elec_cd <= 0.0:
                attacker.elec_hits += 1
                attacker.elec_window_rem = 3.0
                if attacker.elec_hits >= 3:
                    attacker.elec_cd = 20.0
                    attacker.elec_hits = 0
                    attacker.elec_window_rem = 0.0
                    is_ap = attacker.total_ap() > attacker.bonus_ad()
                    scale = (0.05 * attacker.total_ap()) if is_ap else (0.10 * attacker.bonus_ad())
                    burst = 50.0 + 12.0 * (attacker.level - 1) + scale
                    self._log_replay_event({
                        "type": "rune_proc",
                        "side": attacker.side,
                        "rune": "electrocute",
                        "dmg": round(burst, 1),
                        "pos": round(target.pos, 4),
                        "lat": round(target.lat, 3),
                    })
                    self._deal_damage_to_champ(
                        attacker.side,
                        target,
                        burst,
                        damage_type="magic" if is_ap else "physical",
                        trigger_runes=False,
                    )
        elif ks == "grasp" and is_aa and attacker.grasp_combat_sec >= 4.0:
            attacker.grasp_combat_sec = 0.0
            ranged_mult = 0.60 if attacker.is_ranged() else 1.0
            self._deal_damage_to_champ(
                attacker.side,
                target,
                0.035 * ranged_mult * attacker.max_hp,
                damage_type="magic",
                trigger_runes=False,
            )
            old_max = attacker.max_hp
            hp_gain = round(7.0 * ranged_mult, 1)
            attacker.grasp_bonus_hp += hp_gain
            attacker.max_hp = attacker.computed_max_hp()
            attacker.hp = min(
                attacker.max_hp,
                attacker.hp + attacker.max_hp * 0.013 * ranged_mult * heal_mult + max(0.0, attacker.max_hp - old_max),
            )
            self._log_replay_event({
                "type": "rune_proc",
                "side": attacker.side,
                "rune": "grasp",
                "hp": hp_gain,
                "pos": round(attacker.pos, 4),
                "lat": round(attacker.lat, 3),
            })

    def _deal_damage_to_champ(
        self,
        attacker_side: int | None,
        target: ChampionState,
        raw_amount: float,
        *,
        damage_type: str = "physical",
        is_aa: bool = False,
        is_targeted: bool = False,
        armor_pen_pct: float = 0.0,
        from_turret: bool = False,
        from_minion: bool = False,
        trigger_runes: bool = True,
        count_for_3hit: bool = True,
        apply_item_procs: bool = False,
        is_dot: bool = False,
    ) -> float:
        if target.is_dead or raw_amount <= 0.0:
            return 0.0
        # Official LoL: Untargetability (Camille R leap) dodges new incoming hits; active DoTs still tick
        if target.camille_r_untargetable_rem > 0.0 and not is_dot:
            return 0.0
        # Official LoL: Fiora Riposte (W) blocks all non-turret incoming damage (including True Damage)
        if target.champion_key == "Fiora" and target.fiora_w_parry_rem > 0.0 and not from_turret:
            return 0.0

        dmg = raw_amount
        if damage_type == "physical":
            dmg *= physical_damage_multiplier(target.total_armor(), armor_pen_pct)
        elif damage_type == "magic":
            mpen = self.champs[attacker_side].magic_pen_flat() if attacker_side is not None else 0.0
            mpen_pct = self.champs[attacker_side].magic_pen_pct() if attacker_side is not None else 0.0
            eff_mr = max(0.0, target.total_mr() * (1.0 - mpen_pct) - mpen)
            dmg *= 100.0 / (100.0 + eff_mr)

        if damage_type != "true":
            if is_aa:
                dmg *= target.aa_mitigation_mult()
            if target.w_dr_rem > 0.0:
                dmg *= 0.60 if target.champion_key == "KSante" else 0.70

        if attacker_side is not None and not from_minion and not from_turret and trigger_runes:
            if damage_type != "true" and target.bp_active_rem > 0.0 and target.bp_procs_rem > 0:
                dmg = max(0.0, dmg - (30.0 + 2.0 * (target.level - 1)))
                target.bp_procs_rem -= 1
            elif target.runes.secondary_defense == "bone_plating" and target.bp_cd <= 0.0 and target.bp_active_rem <= 0.0:
                target.bp_active_rem = 1.5
                target.bp_procs_rem = 3
                target.bp_cd = max(30.0, 55.0 - 1.5 * (target.level - 1))
                self._log_replay_event({
                    "type": "rune_proc",
                    "side": target.side,
                    "rune": "bone_plating",
                    "pos": round(target.pos, 4),
                    "lat": round(target.lat, 3),
                })
            if target.runes.secondary_defense == "second_wind":
                target.sw_regen_rem = 10.0

        if not from_minion:
            target.passive_ooc_timer = 0.0
            if target.recall_channel > 0.0:
                target.recall_channel = 0.0
        elif target.recall_channel > 0.0:
            target.recall_channel = 0.0

        if target.has_item(1054) and not from_turret and not from_minion:
            target.dshield_regen_rem = 8.0

        # Force of Nature (Steadfast): magic damage from enemy champ stacks bonus MR (+10/stack up to 6) & MS
        if (
            target.has_item(4401)
            and damage_type == "magic"
            and attacker_side is not None
            and not from_minion
            and not from_turret
        ):
            target.fon_stacks = min(6, target.fon_stacks + 1)
            target.fon_rem = 7.0

        # Attacking from a bush reveals the attacker briefly
        if attacker_side is not None and not from_minion and not from_turret and trigger_runes:
            self._reveal_if_in_bush(self.champs[attacker_side])

        # Executioner's Calling (GW) & Black Cleaver (Carve armor shred) on physical damage to champions
        if (
            attacker_side is not None
            and damage_type == "physical"
            and not from_minion
            and not from_turret
        ):
            atk_c = self.champs[attacker_side]
            if atk_c.has_item(3123):
                target.grievous_rem = max(target.grievous_rem, 3.0)
            if atk_c.has_item(3071):
                target.cleaver_shred_rem = max(target.cleaver_shred_rem, 4.0)

        # Liandry's Torment (Torment): ability magic damage applies 2% max HP/s burn for 3s
        if (
            attacker_side is not None
            and damage_type == "magic"
            and not is_aa
            and not from_minion
            and not from_turret
            and (trigger_runes or apply_item_procs)
            and self.champs[attacker_side].has_item(6653)
        ):
            target.liandry_dot_rem = max(target.liandry_dot_rem, 3.0)

        # Ambessa W counter-slam if hit by enemy champion while W shield active (within W blast radius)
        if (
            target.w_counter_ready
            and target.w_shield_rem > 0.0
            and attacker_side is not None
            and not from_minion
            and not from_turret
        ):
            attacker = self.champs[attacker_side]
            if dist_2d(target.pos, target.lat, attacker.pos, attacker.lat) <= AMBESSA_W_RANGE:
                target.w_counter_ready = False
                counter_raw = 65.0 + 35.0 * max(0, target.w_rank - 1) + 0.70 * target.bonus_ad()
                c_dealt = self._deal_damage_to_champ(
                    target.side,
                    attacker,
                    counter_raw,
                    damage_type="physical",
                    armor_pen_pct=0.10 * target.ambessa_r_passive,
                )
                if target.ambessa_r_passive > 0 and c_dealt > 0.0:
                    gw_m = 0.60 if target.grievous_rem > 0.0 else 1.0
                    target.hp = min(target.max_hp, target.hp + c_dealt * 0.10 * gw_m)

        # Bramble Vest / Thornmail thorns
        if is_aa and attacker_side is not None and (target.has_item(3076) or target.has_item(3075)):
            attacker = self.champs[attacker_side]
            attacker.grievous_rem = 3.0
            thorns_base = 18.0 if target.has_item(3075) else 12.0
            thorns_scale = (
                0.10 * target.bonus_armor()
                if target.has_item(3075)
                else 0.08 * target.total_armor()
            )
            self._deal_damage_to_champ(
                target.side,
                attacker,
                thorns_base + thorns_scale,
                damage_type="magic",
            )

        # Official LoL: Camille Adaptive Defenses shield absorbs ONLY its matching damage type (physical OR magic, never true)
        dmg_rem = dmg
        if (
            target.camille_passive_shield > 0.0
            and target.camille_passive_shield_rem > 0.0
            and damage_type == target.camille_passive_shield_type
        ):
            p_abs = min(target.camille_passive_shield, dmg_rem)
            target.camille_passive_shield -= p_abs
            dmg_rem -= p_abs
            if target.camille_passive_shield <= 1e-6:
                target.camille_passive_shield = 0.0
                target.camille_passive_shield_rem = 0.0
        absorbed = min(target.shield, dmg_rem)
        target.shield -= absorbed
        hp_dmg = dmg_rem - absorbed
        target.hp = max(0.0, target.hp - hp_dmg)
        target.damage_taken += dmg
        if target.champion_key == "Sett" and dmg > 0.0:
            target.sett_grit = min(target.max_hp * 0.50, target.sett_grit + dmg)
            target.sett_grit_decay_delay = 4.0
        if target.champion_key == "Mordekaiser" and dmg > 0.0 and target.morde_w_recast_rem <= 0.0:
            target.morde_w_store = min(target.max_hp * 0.30, target.morde_w_store + dmg * 0.075)
            target.morde_w_decay_delay = 4.0
        if attacker_side is not None:
            att_c = self.champs[attacker_side]
            att_c.damage_dealt += dmg
            if att_c.champion_key == "Mordekaiser" and dmg > 0.0 and att_c.morde_w_recast_rem <= 0.0:
                att_c.morde_w_store = min(att_c.max_hp * 0.30, att_c.morde_w_store + dmg * 0.45)
                att_c.morde_w_decay_delay = 4.0

        if dmg >= 15.0 and not from_minion:
            self._log_replay_event({
                "type": "dmg",
                "side": target.side,
                "attacker_side": attacker_side,
                "dmg": round(dmg, 1),
                "dtype": damage_type,
                "pos": round(target.pos, 4),
                "lat": round(target.lat, 3),
                "turret": from_turret,
            })

        if not from_minion and not from_turret and attacker_side is not None:
            attacker = self.champs[attacker_side]
            attacker.attacked_enemy_champ_timer = 2.0
            # Official LoL rule: only basic attacks and single-target targeted abilities draw minion aggro
            # (AoE/skillshots like Garen E or Aatrox Q draw turret aggro, not minion aggro).
            if is_aa or is_targeted:
                for m in self.minions:
                    if m.side == target.side and dist_2d(m.pos, m.lat, attacker.pos, attacker.lat) <= MINION_AGGRO_RANGE:
                        m.aggro_target = "champ"
                        m.aggro_timer = 2.5
            if trigger_runes:
                self._on_champ_hit_runes(attacker, target, dmg, is_aa=is_aa, count_for_3hit=count_for_3hit)

        if target.hp <= 0.0:
            self._handle_champ_death(target, killer_side=attacker_side)
        return dmg

    def _handle_champ_death(
        self,
        victim: ChampionState,
        *,
        killer_side: int | None,
    ) -> None:
        if victim.is_dead:
            return
        death_pos = victim.pos
        death_lat = victim.lat
        victim.hp = 0.0
        victim.shield = 0.0
        victim.recall_channel = 0.0
        victim.tp_channel = 0.0
        victim.garen_q_buff_rem = 0.0
        victim.garen_q_ms_rem = 0.0
        victim.garen_w_tenacity_rem = 0.0
        victim.w_dr_rem = 0.0
        victim.w_shield_rem = 0.0
        victim.w_counter_ready = False
        victim.e_spin_rem = 0.0
        victim.garen_e_hits = 0
        victim.garen_e_pr_credited = False
        victim.armor_shred_rem = 0.0
        victim.ignite_dot_rem = 0.0
        victim.ignite_dps = 0.0
        victim.ambessa_passive_charges = 0
        victim.ambessa_q2_window = 0.0
        victim.ksante_q_stacks = 0
        victim.ksante_q_window = 0.0
        victim.ksante_mark_rem = 0.0
        victim.ksante_all_out_rem = 0.0
        victim.ksante_r_bonus_ad = 0.0
        victim.aatrox_passive_cd = 0.0
        victim.aatrox_q_stage = 0
        victim.aatrox_q_window = 0.0
        victim.aatrox_q_cast_rem = 0.0
        victim.aatrox_q_cast_qe = False
        victim.aatrox_w_cast_rem = 0.0
        victim.aatrox_w_proj_active = False
        victim.aatrox_w_tether_rem = 0.0
        victim.aatrox_r_rem = 0.0
        victim.camille_passive_shield = 0.0
        victim.camille_passive_shield_type = ""
        victim.camille_passive_shield_rem = 0.0
        victim.camille_q1_buff_rem = 0.0
        victim.camille_q2_window_rem = 0.0
        victim.camille_q2_elapsed = 0.0
        victim.camille_q2_buff_rem = 0.0
        victim.camille_q_ms_rem = 0.0
        victim.camille_w_cast_rem = 0.0
        victim.camille_e_wall_rem = 0.0
        victim.camille_e_as_rem = 0.0
        victim.camille_r_untargetable_rem = 0.0
        victim.camille_r_zone_rem = 0.0
        victim.darius_bleed_stacks = 0
        victim.darius_bleed_rem = 0.0
        victim.darius_noxian_might_rem = 0.0
        victim.darius_q_cast_rem = 0.0
        victim.darius_w_buff_rem = 0.0
        victim.darius_r_reset_rem = 0.0
        victim.darius_r_saved_cd = 0.0
        victim.fiora_vital_dir = -1
        victim.fiora_vital_arm_rem = 0.0
        victim.fiora_vital_rem = 0.0
        victim.fiora_ms_rem = 0.0
        victim.fiora_w_parry_rem = 0.0
        victim.fiora_w_parried_cc = False
        victim.fiora_e_charges = 0
        victim.fiora_e_buff_rem = 0.0
        victim.fiora_r_rem = 0.0
        victim.fiora_r_vitals_mask = 0
        victim.fiora_r_procced_any = False
        victim.fiora_r_heal_zone_rem = 0.0
        victim.sett_right_punch = False
        victim.sett_punch_reset_rem = 0.0
        victim.sett_grit = 0.0
        victim.sett_grit_decay_delay = 0.0
        victim.sett_q_charges = 0
        victim.sett_q_buff_rem = 0.0
        victim.sett_q_ms_rem = 0.0
        victim.sett_w_cast_rem = 0.0
        victim.sett_w_stored_grit = 0.0
        victim.morde_p_stacks = 0
        victim.morde_p_stack_rem = 0.0
        victim.morde_p_active_rem = 0.0
        victim.morde_q_cast_rem = 0.0
        victim.morde_w_store = 0.0
        victim.morde_w_recast_rem = 0.0
        victim.morde_e_cast_rem = 0.0
        victim.morde_r_rem = 0.0
        victim.morde_r_stat_rem = 0.0
        victim.morde_stolen_hp = 0.0
        victim.morde_stolen_ad = 0.0
        victim.morde_stolen_ap = 0.0
        victim.morde_stolen_armor = 0.0
        victim.morde_stolen_mr = 0.0
        victim.morde_r_debuff_rem = 0.0
        victim.morde_lost_hp = 0.0
        victim.morde_lost_ad = 0.0
        victim.morde_lost_ap = 0.0
        victim.morde_lost_armor = 0.0
        victim.morde_lost_mr = 0.0
        victim.spellblade_ready = False
        victim.spellblade_cd = 0.0
        victim.blind_rem = 0.0
        victim.poison_dot_rem = 0.0
        victim.poison_dps = 0.0
        victim.teemo_shroom_dot_rem = 0.0
        victim.teemo_shroom_dps = 0.0
        victim.teemo_w_active_rem = 0.0
        victim.teemo_passive_as_rem = 0.0
        victim.iceborn_cd = 0.0
        victim.max_hp = victim.computed_max_hp()
        victim.deaths += 1
        victim.respawn_timer = 12.0 + 2.5 * victim.level
        if killer_side is not None:
            kc = self.champs[killer_side]
            if kc.champion_key == "Mordekaiser" and kc.morde_r_rem > 0.0:
                kc.morde_r_rem = 0.0
                kc.morde_r_stat_rem = max(kc.morde_r_stat_rem, victim.respawn_timer)
        victim.pos = BLUE_FOUNTAIN_POS if victim.side == 0 else RED_FOUNTAIN_POS
        victim.lat = 0.0
        victim.in_bush = False
        victim.bush_reveal_rem = 0.0
        victim.facing = 0.0 if victim.side == 0 else math.pi

        if killer_side is not None:
            killer = self.champs[killer_side]
            killer.kills += 1
            killer.solo_kills += 1
            killer.current_gold += 300.0
            killer.total_gold += 300.0
            self._grant_xp(killer, 140 + 40 * victim.level)
        opp_c = self.champs[1 - victim.side]
        if victim.champion_key == "Mordekaiser" and opp_c.morde_r_debuff_rem > 0.0:
            opp_c.morde_r_debuff_rem = 0.0
            opp_c.morde_lost_hp = 0.0
            opp_c.morde_lost_ad = 0.0
            opp_c.morde_lost_ap = 0.0
            opp_c.morde_lost_armor = 0.0
            opp_c.morde_lost_mr = 0.0
            opp_c.max_hp = opp_c.computed_max_hp()
        if opp_c.champion_key == "Fiora":
            if opp_c.fiora_r_rem > 0.0 and opp_c.fiora_r_procced_any:
                self._trigger_fiora_victory_zone(opp_c, death_pos, death_lat)
            opp_c.fiora_r_rem = 0.0
            opp_c.fiora_r_vitals_mask = 0
            opp_c.fiora_r_procced_any = False
            opp_c.fiora_vital_dir = -1
            opp_c.fiora_vital_rem = 0.0
            opp_c.fiora_vital_arm_rem = 0.0
        self._log_replay_event({
            "type": "kill",
            "side": killer_side,
            "victim_side": victim.side,
            "pos": round(death_pos, 4),
            "lat": round(death_lat, 3),
        })

    def _is_item_owned_or_superseded(self, c: ChampionState, target_id: int) -> bool:
        if target_id in c.purchased_items or c.has_item(target_id):
            return True
        if (target_id == 1001 or target_id in BOOTS_UPGRADE_IDS) and any(
            owned in BOOTS_UPGRADE_IDS for owned in c.items
        ):
            return True
        return any(target_id in ITEMS[owned].replaces for owned in c.items if owned in ITEMS)

    def _branch_candidates(self, c: ChampionState, branch: str) -> tuple[int, ...]:
        champ_branches = CHAMPION_SHOP_BRANCHES.get(c.champion_key, CHAMPION_SHOP_BRANCHES["Garen"])
        if branch == "antiheal" and c.champion_key in ("Garen", "Ambessa", "Aatrox", "Teemo", "Camille", "Darius", "Fiora", "Sett"):
            if c.has_item(3076):
                return (3075,)
            if c.has_item(3123) or c.has_item(3075):
                return ()
            if c.has_item(1029) or c.has_item(3047) or c.has_item(1031):
                return (3076, 3075)
            return (3123,)
        return champ_branches.get(branch, ())

    def _select_branch_item(self, c: ChampionState, branch: str) -> tuple[int, int, list[int]] | None:
        """Select the highest-tier affordable item in `branch` (earlier in tuple breaks ties)."""
        candidates = self._branch_candidates(c, branch)
        best: tuple[int, int, int, int, list[int]] | None = None
        for idx, target_id in enumerate(candidates):
            if self._is_item_owned_or_superseded(c, target_id):
                continue
            spec = ITEMS[target_id]
            replaced_ids = [rep_id for rep_id in spec.replaces if rep_id in c.items]
            if not replaced_ids and len(c.items) >= 6:
                continue
            refund = sum(ITEMS[rep_id].cost for rep_id in replaced_ids)
            effective_cost = max(0, spec.cost - refund)
            if c.current_gold >= effective_cost:
                # Prefer highest total item cost (completed/tier-2 over basic component), tie-break by earlier index
                rank_key = (spec.cost, -idx)
                if best is None or rank_key > (best[0], best[1]):
                    best = (spec.cost, -idx, target_id, effective_cost, replaced_ids)
        if best is None:
            return None
        return best[2], best[3], best[4]

    def _can_afford_branch(self, c: ChampionState, branch: str) -> bool:
        return self._select_branch_item(c, branch) is not None

    def _buy_from_branch(self, c: ChampionState, branch: str) -> list[int]:
        if not (c.at_fountain() or c.is_dead):
            return []
        sel = self._select_branch_item(c, branch)
        if sel is None:
            return []
        target_id, effective_cost, replaced_ids = sel
        spec = ITEMS[target_id]
        c.current_gold -= effective_cost
        for rep_id in replaced_ids:
            c.items.remove(rep_id)
        c.items.append(target_id)
        c.purchased_items.add(target_id)
        c.purchased_items.update(spec.replaces)
        c.item_gold_spent += effective_cost
        old_max = c.max_hp
        c.max_hp = c.computed_max_hp()
        if not c.is_dead:
            c.hp = min(c.max_hp, c.hp + max(0.0, c.max_hp - old_max))
        c.shop_branch_counts[branch] = c.shop_branch_counts.get(branch, 0) + 1

        if c.recalls and (self.t - float(c.recalls[-1]["t"])) <= 15.0:
            c.recalls[-1]["items"].append(target_id)
        else:
            c.recalls.append({"t": round(self.t, 1), "items": [target_id]})
        self._log_replay_event({
            "type": "shop_buy",
            "side": c.side,
            "branch": branch,
            "items": [target_id],
        })
        return [target_id]

    def _can_afford_any_item(self, c: ChampionState) -> bool:
        if c.manual_shop:
            return any(self._can_afford_branch(c, b) for b in ("offense", "armor", "mr", "antiheal"))
        for target_id in c.build_path:
            if self._is_item_owned_or_superseded(c, target_id):
                continue
            spec = ITEMS[target_id]
            replaced_count = sum(1 for rep_id in spec.replaces if rep_id in c.items)
            if replaced_count == 0 and len(c.items) >= 6:
                continue
            refund = sum(ITEMS[rep_id].cost for rep_id in spec.replaces if rep_id in c.items)
            effective_cost = max(0, spec.cost - refund)
            if c.current_gold >= effective_cost:
                return True
        return False

    def _complete_recall_and_shop(
        self,
        c: ChampionState,
        *,
        from_channel: bool = True,
        record_recall: bool = True,
    ) -> None:
        was_at_fountain = c.at_fountain()
        c.pos = BLUE_FOUNTAIN_POS if c.side == 0 else RED_FOUNTAIN_POS
        c.lat = 0.0
        c.in_bush = False
        c.bush_reveal_rem = 0.0
        c.facing = 0.0 if c.side == 0 else math.pi
        c.hp = c.max_hp
        c.resource = c.max_resource
        c.recall_channel = 0.0

        bought: list[int] = []
        if not c.manual_shop:
            for target_id in c.build_path:
                if self._is_item_owned_or_superseded(c, target_id):
                    continue
                spec = ITEMS[target_id]
                refund = 0
                replaced_ids: list[int] = []
                for rep_id in spec.replaces:
                    if rep_id in c.items:
                        refund += ITEMS[rep_id].cost
                        replaced_ids.append(rep_id)
                if not replaced_ids and len(c.items) >= 6:
                    continue
                effective_cost = max(0, spec.cost - refund)
                if c.current_gold >= effective_cost:
                    c.current_gold -= effective_cost
                    for rep_id in replaced_ids:
                        c.items.remove(rep_id)
                    c.items.append(target_id)
                    c.purchased_items.add(target_id)
                    c.purchased_items.update(spec.replaces)
                    c.item_gold_spent += effective_cost
                    bought.append(target_id)
                    old_max = c.max_hp
                    c.max_hp = c.computed_max_hp()
                    c.hp = min(c.max_hp, c.hp + max(0.0, c.max_hp - old_max))

        if record_recall and ((from_channel and not was_at_fountain) or bought):
            c.recalls.append({"t": round(self.t, 1), "items": bought})
            self._log_replay_event({
                "type": "recall_done",
                "side": c.side,
                "items": list(bought),
            })

    def _target_enemy_minion(self, c: ChampionState, *, low_hp_first: bool = True) -> MinionEntity | None:
        enemy_turret = self.turrets[1 - c.side]
        ally_minions = [am for am in self.minions if am.side == c.side and am.hp > 0.0]
        enemies = [
            m
            for m in self.minions
            if m.side != c.side
            and m.hp > 0.0
            and (
                enemy_turret.hp <= 0.0
                or (0.36 <= m.pos <= 0.64)
                or dist_2d(m.pos, m.lat, c.pos, c.lat) <= 0.14
                or any(dist_2d(m.pos, m.lat, am.pos, am.lat) <= 0.14 for am in ally_minions)
            )
        ]
        if not enemies:
            return None
        if low_hp_first:
            in_zone = [m for m in enemies if dist_2d(m.pos, m.lat, c.pos, c.lat) <= 0.12]
            pool = in_zone if in_zone else enemies
            return min(pool, key=lambda m: (m.hp, dist_2d(m.pos, m.lat, c.pos, c.lat)))
        return min(enemies, key=lambda m: dist_2d(m.pos, m.lat, c.pos, c.lat))

    def _perform_aa(
        self,
        c: ChampionState,
        target_champ: ChampionState | None,
        target_minion: MinionEntity | None,
        dt: float,
        *,
        last_hit_execute: bool = False,
    ) -> None:
        if (
            c.aa_cd > 0.0
            or c.suppress_rem > 0.0
            or c.e_spin_rem > 0.0
            or c.aatrox_q_cast_rem > 0.0
            or c.aatrox_w_cast_rem > 0.0
            or c.camille_w_cast_rem > 0.0
            or c.camille_e_wall_rem > 0.0
            or c.camille_r_untargetable_rem > 0.0
            or c.darius_q_cast_rem > 0.0
            or c.fiora_w_parry_rem > 0.0
            or c.sett_w_cast_rem > 0.0
            or c.morde_q_cast_rem > 0.0
        ):
            return
        base_range = c.aa_range()
        if target_champ is not None and not target_champ.is_dead and self._can_see(c, target_champ):
            if dist_2d(c.pos, c.lat, target_champ.pos, target_champ.lat) <= base_range:
                self._face_target(c, target_champ.pos, target_champ.lat)
                self._reveal_if_in_bush(c)
                tx, tlat = target_champ.pos, target_champ.lat
                garen_q_active = c.champion_key == "Garen" and c.garen_q_buff_rem > 0.0
                camille_q1 = c.champion_key == "Camille" and c.camille_q1_buff_rem > 0.0
                camille_q2 = c.champion_key == "Camille" and c.camille_q2_buff_rem > 0.0
                darius_w_active = c.champion_key == "Darius" and c.darius_w_buff_rem > 0.0
                fiora_e1 = c.champion_key == "Fiora" and c.fiora_e_charges == 2 and c.fiora_e_buff_rem > 0.0
                fiora_e2 = c.champion_key == "Fiora" and c.fiora_e_charges == 1 and c.fiora_e_buff_rem > 0.0
                sett_right = c.champion_key == "Sett" and c.sett_right_punch
                sett_q_active = c.champion_key == "Sett" and c.sett_q_charges > 0 and c.sett_q_buff_rem > 0.0
                if garen_q_active:
                    c.garen_q_buff_rem = 0.0
                if c.blind_rem > 0.0:
                    if camille_q1:
                        c.camille_q1_buff_rem = 0.0
                        c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
                    elif camille_q2:
                        c.camille_q2_buff_rem = 0.0
                        c.camille_q2_window_rem = 0.0
                        c.camille_q2_elapsed = 0.0
                        c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
                    elif darius_w_active:
                        c.darius_w_buff_rem = 0.0
                        c.w_cd = c.kit.w_cd[max(0, c.w_rank - 1)] * c.cdr_mult()
                    elif fiora_e1:
                        c.fiora_e_charges = 1
                    elif fiora_e2:
                        c.fiora_e_charges = 0
                        c.fiora_e_buff_rem = 0.0
                        c.e_cd = c.kit.e_cd[max(0, c.e_rank - 1)] * c.cdr_mult()
                    elif sett_q_active:
                        c.sett_q_charges = max(0, c.sett_q_charges - 1)
                        if c.sett_q_charges <= 0:
                            c.sett_q_buff_rem = 0.0
                            c.q_cd = c.kit.q_cd[max(0, c.q_rank - 1)] * c.cdr_mult()
                    if c.champion_key == "Ambessa" and c.ambessa_passive_charges > 0:
                        c.ambessa_passive_charges = max(0, c.ambessa_passive_charges - 1)
                    c.aa_cd = 1.0 / max(0.5, c.attack_speed())
                    if c.champion_key == "Sett":
                        c.sett_right_punch = not c.sett_right_punch
                        c.sett_punch_reset_rem = 2.0
                        if c.sett_right_punch:
                            c.aa_cd *= 0.50
                    c.last_aa_target = "champ"
                    self._log_replay_event({
                        "type": "aa",
                        "side": c.side,
                        "pos": round(c.pos, 4),
                        "lat": round(c.lat, 3),
                        "tx": round(tx, 4),
                        "tlat": round(tlat, 3),
                        "empowered": garen_q_active or camille_q1 or camille_q2 or darius_w_active or fiora_e1 or fiora_e2 or sett_q_active or sett_right,
                        **({"garen_q": True} if garen_q_active else {}),
                        "ranged": c.is_ranged(),
                        "target": "champ",
                        "missed": True,
                        "dmg": 0.0,
                    })
                    return
                if c.champion_key == "Camille":
                    self._trigger_camille_passive(c, target_champ)
                emp = (
                    garen_q_active
                    or camille_q1
                    or camille_q2
                    or darius_w_active
                    or fiora_e1
                    or fiora_e2
                    or sett_q_active
                    or sett_right
                    or (c.champion_key == "Ambessa" and c.ambessa_passive_charges > 0)
                    or (c.champion_key == "KSante" and c.ksante_mark_rem > 0.0)
                    or (c.champion_key == "Aatrox" and c.aatrox_passive_cd <= 0.0)
                    or (c.champion_key == "Teemo" and c.e_rank > 0)
                )
                if garen_q_active:
                    raw = 30.0 + 30.0 * max(0, c.q_rank - 1) + 1.50 * c.total_ad()
                elif darius_w_active:
                    w_mult = 1.40 + 0.05 * max(0, c.w_rank - 1)
                    raw = w_mult * c.total_ad()
                    c.darius_w_buff_rem = 0.0
                    c.w_cd = c.kit.w_cd[max(0, c.w_rank - 1)] * c.cdr_mult()
                elif fiora_e1:
                    raw = c.total_ad()
                    c.fiora_e_charges = 1
                elif fiora_e2:
                    crit_mult = 1.60 + 0.10 * max(0, c.e_rank - 1)  # 160%..200% guaranteed crit
                    raw = crit_mult * c.total_ad()
                    c.fiora_e_charges = 0
                    c.fiora_e_buff_rem = 0.0
                    c.e_cd = c.kit.e_cd[max(0, c.e_rank - 1)] * c.cdr_mult()
                else:
                    raw = c.total_ad()
                if sett_right:
                    raw += 5.0 * c.level + 0.15 * c.total_ad()
                if sett_q_active:
                    q_base = 10.0 + 10.0 * max(0, c.q_rank - 1)
                    q_pct = 0.01 + (0.01 + 0.005 * max(0, c.q_rank - 1)) * (c.total_ad() / 100.0)
                    raw += q_base + q_pct * target_champ.max_hp
                    c.sett_q_charges = max(0, c.sett_q_charges - 1)
                    if c.sett_q_charges <= 0:
                        c.sett_q_buff_rem = 0.0
                        c.q_cd = c.kit.q_cd[max(0, c.q_rank - 1)] * c.cdr_mult()
                armor_pen = self._darius_armor_pen(c) if c.champion_key == "Darius" else 0.0
                aatrox_passive_bonus = 0.0
                ksante_allout_true_mark = 0.0
                if c.champion_key == "Ambessa":
                    armor_pen = 0.10 * c.ambessa_r_passive
                    if emp:
                        raw += 8.0 + 3.0 * c.level + 0.30 * c.bonus_ad()
                        c.ambessa_passive_charges = max(0, c.ambessa_passive_charges - 1)
                        energy_restore = 40.0 + (10.0 if c.level >= 6 else 0.0) + (10.0 if c.level >= 11 else 0.0)
                        c.resource = min(c.max_resource, c.resource + energy_restore)
                elif c.champion_key == "KSante":
                    if c.ksante_all_out_rem > 0.0:
                        armor_pen = 0.20
                    if c.ksante_mark_rem > 0.0:
                        if c.ksante_all_out_rem > 0.0:
                            ksante_allout_true_mark = 15.0 + 3.0 * c.level + 0.02 * target_champ.max_hp
                        else:
                            raw += 15.0 + 3.0 * c.level + 0.015 * target_champ.max_hp
                        c.ksante_mark_rem = 0.0
                elif c.champion_key == "Aatrox":
                    if emp:
                        aatrox_passive_bonus = (0.04 + 0.004 * (c.level - 1)) * target_champ.max_hp
                        c.aatrox_passive_cd = max(12.0, 22.0 - 0.6 * (c.level - 1))
                    else:
                        c.aatrox_passive_cd = max(0.0, c.aatrox_passive_cd - 2.0)
                if c.has_item(6662) and c.iceborn_cd <= 0.0:
                    raw += lol_stat_at_level(c.stats.ad, c.stats.ad_per_level, c.level)
                    c.iceborn_cd = 2.0
                    target_champ.slow_rem = max(target_champ.slow_rem, 1.2 * target_champ.tenacity_mult())
                if c.has_item(6610) and c.sundered_cd <= 0.0:
                    base_ad_val = lol_stat_at_level(c.stats.ad, c.stats.ad_per_level, c.level)
                    raw += 0.65 * base_ad_val
                    c.sundered_cd = 6.0
                    gw_m = 0.60 if c.grievous_rem > 0.0 else 1.0
                    c.hp = min(c.max_hp, c.hp + (0.06 * max(0.0, c.max_hp - c.hp) + 0.50 * base_ad_val) * gw_m)
                spellblade_bonus = 0.0
                if c.spellblade_ready and (c.has_item(3078) or c.has_item(3057)):
                    base_ad_val = lol_stat_at_level(c.stats.ad, c.stats.ad_per_level, c.level)
                    spellblade_bonus = (2.0 if c.has_item(3078) else 1.0) * base_ad_val
                    c.spellblade_ready = False
                    c.spellblade_cd = 1.5
                camille_q2_true = False
                if camille_q1:
                    c.camille_q1_buff_rem = 0.0
                    c.camille_q_ms_rem = 1.0
                    c.camille_q2_window_rem = CAMILLE_Q2_WINDOW
                    c.camille_q2_elapsed = 0.0
                    raw += (0.20 + 0.05 * max(0, c.q_rank - 1)) * c.total_ad() + spellblade_bonus
                    dealt = self._deal_damage_to_champ(
                        c.side,
                        target_champ,
                        raw,
                        damage_type="physical",
                        is_aa=True,
                        armor_pen_pct=armor_pen,
                    )
                elif camille_q2:
                    empowered_q2 = c.camille_q2_locked_true
                    camille_q2_true = empowered_q2
                    c.camille_q2_buff_rem = 0.0
                    c.camille_q2_window_rem = 0.0
                    c.camille_q2_elapsed = 0.0
                    c.camille_q2_locked_true = False
                    c.camille_q_ms_rem = 1.0
                    c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
                    q_mult = (
                        (0.40 + 0.10 * max(0, c.q_rank - 1))
                        if empowered_q2
                        else (0.20 + 0.05 * max(0, c.q_rank - 1))
                    )
                    total_q2_raw = raw + q_mult * c.total_ad() + spellblade_bonus
                    if empowered_q2:
                        # Official LoL: 40%..100% (Lv1..16) of total attack + Q2 + Spellblade converts to True Damage
                        true_ratio = min(1.0, 0.40 + 0.04 * (c.level - 1))
                        phys_part = total_q2_raw * (1.0 - true_ratio)
                        true_part = total_q2_raw * true_ratio
                        dealt = 0.0
                        if phys_part > 0.0:
                            dealt += self._deal_damage_to_champ(
                                c.side,
                                target_champ,
                                phys_part,
                                damage_type="physical",
                                is_aa=True,
                                armor_pen_pct=armor_pen,
                                trigger_runes=True,
                            )
                        if true_part > 0.0 and not target_champ.is_dead:
                            dealt += self._deal_damage_to_champ(
                                c.side,
                                target_champ,
                                true_part,
                                damage_type="true",
                                is_aa=(phys_part <= 0.0),
                                trigger_runes=(phys_part <= 0.0),
                            )
                    else:
                        dealt = self._deal_damage_to_champ(
                            c.side,
                            target_champ,
                            total_q2_raw,
                            damage_type="physical",
                            is_aa=True,
                            armor_pen_pct=armor_pen,
                        )
                else:
                    raw += spellblade_bonus
                    dealt = self._deal_damage_to_champ(
                        c.side,
                        target_champ,
                        raw,
                        damage_type="physical",
                        is_aa=True,
                        armor_pen_pct=armor_pen,
                    )
                if c.champion_key == "Camille" and c.camille_r_zone_rem > 0.0 and not target_champ.is_dead:
                    # Official LoL: Hextech Ultimatum on-hit bonus magic damage (5/10/15 + 4/6/8% current HP, NOT converted by Q2)
                    r_idx = max(0, min(2, c.r_rank - 1))
                    r_flat = (5.0, 10.0, 15.0)[r_idx]
                    r_pct = (0.04, 0.06, 0.08)[r_idx]
                    r_magic = r_flat + target_champ.hp * r_pct
                    if r_magic > 0.0:
                        dealt += self._deal_damage_to_champ(
                            c.side,
                            target_champ,
                            r_magic,
                            damage_type="magic",
                            trigger_runes=False,
                        )
                if garen_q_active and dealt > 0.0 and not target_champ.is_dead:
                    ten = target_champ.tenacity_mult()
                    target_champ.silence_rem = max(target_champ.silence_rem, 1.5 * ten)
                if c.champion_key == "Darius":
                    if not target_champ.is_dead and dealt > 0.0:
                        self._apply_darius_bleed(c, target_champ, 1)
                        if darius_w_active:
                            target_champ.slow_rem = max(target_champ.slow_rem, 1.0 * target_champ.tenacity_mult())
                    elif target_champ.is_dead and darius_w_active:
                        # W kill refunds 100% mana cost and 50% cooldown
                        c.resource = min(c.max_resource, c.resource + c.kit.w_cost)
                        c.w_cd *= 0.50
                if c.champion_key == "Fiora" and dealt > 0.0 and not target_champ.is_dead:
                    if fiora_e1:
                        target_champ.slow_rem = max(target_champ.slow_rem, 1.0 * target_champ.tenacity_mult())
                    self._try_proc_fiora_vital(c, target_champ)
                if c.has_item(3115) and not target_champ.is_dead:
                    nashor_dmg = 15.0 + 0.15 * c.total_ap()
                    dealt += self._deal_damage_to_champ(
                        c.side,
                        target_champ,
                        nashor_dmg,
                        damage_type="magic",
                        trigger_runes=False,
                    )
                if c.champion_key == "Teemo" and not target_champ.is_dead:
                    ap = c.total_ap()
                    onhit_magic = (14.0 + 13.0 * (c.e_rank - 1) + 0.30 * ap) if c.e_rank > 0 else 0.0
                    if onhit_magic > 0.0:
                        dealt += self._deal_damage_to_champ(
                            c.side,
                            target_champ,
                            onhit_magic,
                            damage_type="magic",
                            trigger_runes=False,
                        )
                    if c.e_rank > 0 and not target_champ.is_dead and dealt > 0.0:
                        e_dps = 6.0 + 6.0 * (c.e_rank - 1) + 0.10 * ap
                        target_champ.poison_dot_rem = max(target_champ.poison_dot_rem, 4.0)
                        target_champ.poison_dps = max(target_champ.poison_dps, e_dps)
                if ksante_allout_true_mark > 0.0 and not target_champ.is_dead:
                    dealt += self._deal_damage_to_champ(
                        c.side,
                        target_champ,
                        ksante_allout_true_mark,
                        damage_type="true",
                        trigger_runes=False,
                    )
                if c.champion_key == "KSante" and c.ksante_all_out_rem > 0.0 and dealt > 0.0:
                    gw_m = 0.60 if c.grievous_rem > 0.0 else 1.0
                    c.hp = min(c.max_hp, c.hp + dealt * 0.10 * gw_m)
                if c.champion_key == "Aatrox":
                    p_dealt = 0.0
                    if aatrox_passive_bonus > 0.0 and not target_champ.is_dead:
                        p_dealt = self._deal_damage_to_champ(
                            c.side,
                            target_champ,
                            aatrox_passive_bonus,
                            damage_type="magic",
                            trigger_runes=False,
                        )
                        dealt += p_dealt
                    if dealt > 0.0:
                        self._aatrox_vamp_heal(c, dealt)
                    if p_dealt > 0.0:
                        r_mult = (1.25 + 0.10 * max(0, c.r_rank - 1)) if c.aatrox_r_rem > 0.0 else 1.0
                        gw_mult = 0.60 if c.grievous_rem > 0.0 else 1.0
                        c.hp = min(c.max_hp, c.hp + 0.80 * p_dealt * r_mult * gw_mult)
                lifesteal = sum(ITEMS[iid].lifesteal for iid in c.items if iid in ITEMS)
                if lifesteal > 0.0 and dealt > 0.0:
                    r_heal_mult = (1.25 + 0.10 * max(0, c.r_rank - 1)) if (c.champion_key == "Aatrox" and c.aatrox_r_rem > 0.0) else 1.0
                    heal = dealt * lifesteal * r_heal_mult * (0.6 if c.grievous_rem > 0.0 else 1.0)
                    c.hp = min(c.max_hp, c.hp + heal)
                if c.champion_key == "Mordekaiser" and not target_champ.is_dead:
                    morde_onhit = 0.40 * c.total_ap()
                    if morde_onhit > 0.0:
                        dealt += self._deal_damage_to_champ(c.side, target_champ, morde_onhit, damage_type="magic", trigger_runes=False)
                    if dealt > 0.0:
                        self._add_morde_passive_stack(c, target_champ)
                c.aa_cd = 1.0 / max(0.5, c.attack_speed())
                if c.champion_key == "Sett":
                    c.sett_right_punch = not c.sett_right_punch
                    c.sett_punch_reset_rem = 2.0
                    if c.sett_right_punch:
                        c.aa_cd *= 0.50  # Fast follow-up Right Punch
                c.last_aa_target = "champ"
                self._log_replay_event({
                    "type": "aa",
                    "side": c.side,
                    "pos": round(c.pos, 4),
                    "lat": round(c.lat, 3),
                    "tx": round(tx, 4),
                    "tlat": round(tlat, 3),
                    "empowered": emp,
                    **({"garen_q": True} if garen_q_active else {}),
                    **({"camille_q2_true": True} if camille_q2_true else {}),
                    **(
                        {"passive_proc": True}
                        if (c.champion_key == "Aatrox" and aatrox_passive_bonus > 0.0)
                        else {}
                    ),
                    "ranged": c.is_ranged(),
                    "target": "champ",
                    "dmg": round(dealt, 1),
                })
                return

        if target_minion is not None and target_minion.hp > 0.0:
            reach = base_range + (0.014 if last_hit_execute else 0.008)
            if dist_2d(c.pos, c.lat, target_minion.pos, target_minion.lat) <= reach:
                self._face_target(c, target_minion.pos, target_minion.lat)
                self._reveal_if_in_bush(c)
                garen_q_active = c.champion_key == "Garen" and c.garen_q_buff_rem > 0.0
                camille_q1 = c.champion_key == "Camille" and c.camille_q1_buff_rem > 0.0
                camille_q2 = c.champion_key == "Camille" and c.camille_q2_buff_rem > 0.0
                darius_w_active = c.champion_key == "Darius" and c.darius_w_buff_rem > 0.0
                fiora_e1 = c.champion_key == "Fiora" and c.fiora_e_charges == 2 and c.fiora_e_buff_rem > 0.0
                fiora_e2 = c.champion_key == "Fiora" and c.fiora_e_charges == 1 and c.fiora_e_buff_rem > 0.0
                if garen_q_active:
                    c.garen_q_buff_rem = 0.0
                if c.blind_rem > 0.0:
                    if camille_q1:
                        c.camille_q1_buff_rem = 0.0
                        c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
                    elif camille_q2:
                        c.camille_q2_buff_rem = 0.0
                        c.camille_q2_window_rem = 0.0
                        c.camille_q2_elapsed = 0.0
                        c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
                    elif darius_w_active:
                        c.darius_w_buff_rem = 0.0
                        c.w_cd = c.kit.w_cd[max(0, c.w_rank - 1)] * c.cdr_mult()
                    elif fiora_e1:
                        c.fiora_e_charges = 1
                    elif fiora_e2:
                        c.fiora_e_charges = 0
                        c.fiora_e_buff_rem = 0.0
                        c.e_cd = c.kit.e_cd[max(0, c.e_rank - 1)] * c.cdr_mult()
                    if c.champion_key == "Sett" and c.sett_q_charges > 0 and c.sett_q_buff_rem > 0.0:
                        c.sett_q_charges = max(0, c.sett_q_charges - 1)
                        if c.sett_q_charges <= 0:
                            c.sett_q_buff_rem = 0.0
                            c.q_cd = c.kit.q_cd[max(0, c.q_rank - 1)] * c.cdr_mult()
                    if c.champion_key == "Ambessa" and c.ambessa_passive_charges > 0:
                        c.ambessa_passive_charges = max(0, c.ambessa_passive_charges - 1)
                    c.aa_cd = 1.0 / max(0.5, c.attack_speed())
                    if c.champion_key == "Sett":
                        c.sett_right_punch = not c.sett_right_punch
                        c.sett_punch_reset_rem = 2.0
                        if c.sett_right_punch:
                            c.aa_cd *= 0.50
                    c.last_aa_target = "minion"
                    self._log_replay_event({
                        "type": "aa",
                        "side": c.side,
                        "pos": round(c.pos, 4),
                        "lat": round(c.lat, 3),
                        "tx": round(target_minion.pos, 4),
                        "tlat": round(target_minion.lat, 3),
                        "empowered": garen_q_active or camille_q1 or camille_q2 or darius_w_active or fiora_e1 or fiora_e2,
                        **({"garen_q": True} if garen_q_active else {}),
                        "ranged": c.is_ranged(),
                        "target": "minion",
                        "missed": True,
                        "dmg": 0.0,
                    })
                    return
                emp = (
                    garen_q_active
                    or camille_q1
                    or camille_q2
                    or darius_w_active
                    or fiora_e1
                    or fiora_e2
                    or (c.ambessa_passive_charges > 0)
                    or (c.champion_key == "Teemo" and c.e_rank > 0)
                )
                if garen_q_active:
                    dmg = 30.0 + 30.0 * max(0, c.q_rank - 1) + 1.50 * c.total_ad()
                elif darius_w_active:
                    dmg = (1.40 + 0.05 * max(0, c.w_rank - 1)) * c.total_ad()
                    c.darius_w_buff_rem = 0.0
                    c.w_cd = c.kit.w_cd[max(0, c.w_rank - 1)] * c.cdr_mult()
                elif fiora_e1:
                    dmg = c.total_ad()
                    c.fiora_e_charges = 1
                elif fiora_e2:
                    dmg = (1.60 + 0.10 * max(0, c.e_rank - 1)) * c.total_ad()
                    c.fiora_e_charges = 0
                    c.fiora_e_buff_rem = 0.0
                    c.e_cd = c.kit.e_cd[max(0, c.e_rank - 1)] * c.cdr_mult()
                else:
                    dmg = c.total_ad()
                if c.champion_key == "Sett":
                    if c.sett_right_punch:
                        dmg += 5.0 * c.level + 0.15 * c.total_ad()
                    if c.sett_q_charges > 0 and c.sett_q_buff_rem > 0.0:
                        q_base = 10.0 + 10.0 * max(0, c.q_rank - 1)
                        q_pct = 0.01 + (0.01 + 0.005 * max(0, c.q_rank - 1)) * (c.total_ad() / 100.0)
                        dmg += q_base + min(400.0, q_pct * target_minion.max_hp)
                        c.sett_q_charges = max(0, c.sett_q_charges - 1)
                        if c.sett_q_charges <= 0:
                            c.sett_q_buff_rem = 0.0
                            c.q_cd = c.kit.q_cd[max(0, c.q_rank - 1)] * c.cdr_mult()
                if c.spellblade_ready and (c.has_item(3078) or c.has_item(3057)):
                    base_ad_val = lol_stat_at_level(c.stats.ad, c.stats.ad_per_level, c.level)
                    dmg += (2.0 if c.has_item(3078) else 1.0) * base_ad_val
                    c.spellblade_ready = False
                    c.spellblade_cd = 1.5
                if camille_q1:
                    c.camille_q1_buff_rem = 0.0
                    c.camille_q_ms_rem = 1.0
                    c.camille_q2_window_rem = CAMILLE_Q2_WINDOW
                    c.camille_q2_elapsed = 0.0
                    dmg += (0.20 + 0.05 * max(0, c.q_rank - 1)) * c.total_ad()
                elif camille_q2:
                    empowered_q2 = c.camille_q2_elapsed >= CAMILLE_Q2_CHARGE_TIME
                    c.camille_q2_buff_rem = 0.0
                    c.camille_q2_window_rem = 0.0
                    c.camille_q2_elapsed = 0.0
                    c.camille_q_ms_rem = 1.0
                    c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
                    q_mult = (
                        (0.40 + 0.10 * max(0, c.q_rank - 1))
                        if empowered_q2
                        else (0.20 + 0.05 * max(0, c.q_rank - 1))
                    )
                    dmg += q_mult * c.total_ad()
                if c.champion_key == "Ambessa" and c.ambessa_passive_charges > 0:
                    dmg += 8.0 + 3.0 * c.level + 0.30 * c.bonus_ad()
                    c.ambessa_passive_charges = max(0, c.ambessa_passive_charges - 1)
                    energy_restore = 40.0 + (10.0 if c.level >= 6 else 0.0) + (10.0 if c.level >= 11 else 0.0)
                    c.resource = min(c.max_resource, c.resource + energy_restore)
                elif c.champion_key == "Teemo" and c.e_rank > 0:
                    dmg += 14.0 + 13.0 * (c.e_rank - 1) + 0.30 * c.total_ap()
                elif c.champion_key == "Mordekaiser":
                    dmg += 0.40 * c.total_ap()
                if c.has_item(3115):
                    dmg += 15.0 + 0.15 * c.total_ap()
                if last_hit_execute and target_minion.hp <= dmg * 1.45 + 15.0:
                    dmg = max(dmg, target_minion.hp)
                target_minion.hp -= dmg
                c.aa_cd = 1.0 / max(0.5, c.attack_speed())
                if c.champion_key == "Sett":
                    c.sett_right_punch = not c.sett_right_punch
                    c.sett_punch_reset_rem = 2.0
                    if c.sett_right_punch:
                        c.aa_cd *= 0.50
                c.last_aa_target = "minion"
                self._log_replay_event({
                    "type": "aa",
                    "side": c.side,
                    "pos": round(c.pos, 4),
                    "lat": round(c.lat, 3),
                    "tx": round(target_minion.pos, 4),
                    "tlat": round(target_minion.lat, 3),
                    "empowered": emp,
                    **({"garen_q": True} if garen_q_active else {}),
                    "ranged": c.is_ranged(),
                    "target": "minion",
                    "dmg": round(dmg, 1),
                })
                if target_minion.hp <= 0.0:
                    if darius_w_active:
                        c.resource = min(c.max_resource, c.resource + c.kit.w_cost)
                        c.w_cd *= 0.50
                    self._award_minion_death(target_minion, killer_side=c.side)

    def _resolve_minion_block(
        self,
        c: ChampionState,
        old_pos: float,
        old_lat: float,
        new_pos: float,
        new_lat: float,
    ) -> tuple[float, float]:
        # Garen E (Judgment) and Camille W (Tactical Sweep) grant Ghosting, ignoring minion unit collision
        if c.e_spin_rem > 0.0 or c.camille_w_cast_rem > 0.0 or not (0.20 <= new_pos <= 0.80):
            return new_pos, new_lat

        half_w = LANE_WIDTH_NORM * 0.5
        old_x = old_pos
        old_y = old_lat * half_w
        vx = new_pos - old_pos
        vy = (new_lat - old_lat) * half_w
        move_dist = math.hypot(vx, vy)
        if move_dist <= 1e-9:
            return new_pos, new_lat

        r = MINION_BODY_RADIUS
        seg_len2 = vx * vx + vy * vy
        hits: list[tuple[float, MinionEntity]] = []
        for m in self.minions:
            if m.hp <= 0.0:
                continue
            mx = m.pos
            my = m.lat * half_w
            # Closest point on movement segment [old -> new] to minion center
            t = max(0.0, min(1.0, ((mx - old_x) * vx + (my - old_y) * vy) / seg_len2))
            px = old_x + vx * t
            py = old_y + vy * t
            seg_d = math.hypot(px - mx, py - my)
            if seg_d < r:
                hits.append((math.hypot(old_x - mx, old_y - my), m))
        if not hits:
            return new_pos, new_lat

        # Sliding circle collision: no knockback/bounce, just smooth blocking & routing around minions
        hits.sort(key=lambda item: item[0])
        drag = max(0.72, 1.0 - 0.08 * min(4, len(hits)))
        svx = vx * drag
        svy = vy * drag

        for od, m in hits:
            mx = m.pos
            my = m.lat * half_w
            ox = old_x - mx
            oy = old_y - my
            if od > 1e-6:
                nx, ny = ox / od, oy / od
            else:
                # Directly on top of minion center: deflect perpendicular to movement
                nx, ny = -vy / move_dist, vx / move_dist

            inward = -(svx * nx + svy * ny)
            if inward > 0.0:
                gap = max(0.0, od - r)
                excess = max(0.0, inward - gap)
                if excess > 0.0:
                    svx += excess * nx
                    svy += excess * ny
                    # Tangent slide when hitting head-on so champion gently skirts around minion
                    tx, ty = -ny, nx
                    # Prefer sliding toward the side the champion is already leaning (or inward from walls)
                    if abs(old_lat) > 0.80:
                        pref_y = -1.0 if old_lat > 0.0 else 1.0
                    else:
                        pref_y = 1.0 if old_lat >= m.lat else -1.0
                    if ty * pref_y < 0.0 or (abs(ty) < 1e-6 and tx < 0.0):
                        tx, ty = -tx, -ty
                    tan_speed = svx * tx + svy * ty
                    min_slide = 0.65 * excess
                    if abs(tan_speed) < min_slide:
                        add_slide = min_slide - abs(tan_speed)
                        svx += tx * add_slide
                        svy += ty * add_slide
            elif od < r:
                # Already slightly overlapping a minion: nudge gently outward, never faster than walking
                push = min(r - od, move_dist * 0.25)
                svx += nx * push
                svy += ny * push

        # Never move faster than the champion's actual movement step (eliminates repulsion/bounce)
        out_dist = math.hypot(svx, svy)
        if out_dist > move_dist:
            scale = move_dist / out_dist
            svx *= scale
            svy *= scale

        adj_pos = max(0.03, min(0.97, old_x + svx))
        adj_lat = max(-0.95, min(0.95, (old_y + svy) / half_w))
        return adj_pos, adj_lat
