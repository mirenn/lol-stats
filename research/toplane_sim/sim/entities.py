from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any

from ..champions import (
    ChampionBaseStats,
    ChampionKit,
    ITEMS,
    RuneConfig,
    lol_stat_at_level,
)
from .constants import (
    CAMILLE_Q_RANGE,
    DARIUS_NOXIAN_MIGHT_AD,
    DARIUS_W_RANGE,
    FIORA_E_RANGE,
    GAREN_Q_RANGE,
    LANE_UNITS_PER_NORM,
    LANE_WIDTH_NORM,
    MELEE_RANGE,
    SETT_RIGHT_PUNCH_RANGE,
    TEEMO_AA_RANGE,
    TOP_BUSHES,
)

@dataclass(slots=True)
class MinionEntity:
    uid: int
    side: int  # 0 = Blue, 1 = Red
    kind: str  # "melee" | "caster" | "cannon"
    pos: float
    hp: float
    max_hp: float
    ad: float
    attack_range: float
    gold_value: int
    xp_value: int
    lat: float = 0.0
    attack_cd: float = 0.0
    aggro_target: str = "minion"  # "minion" | "champ"
    aggro_timer: float = 0.0
    # Replay-only: what this minion attacked during the current sub-tick ("" | "c" | "m<uid>" | "t")
    atk: str = ""


@dataclass(slots=True)
class TurretState:
    side: int
    pos: float
    lat: float = 0.0
    hp: float = 5000.0
    max_hp: float = 5000.0
    plates_remaining: int = 5
    base_ad: float = 162.0
    attack_cd: float = 0.0
    heat_stacks: int = 0
    target_kind: str | None = None  # "minion" | "champ" | None
    target_uid: int | None = None


@dataclass(slots=True)
class TrapEntity:
    uid: int
    side: int
    pos: float
    lat: float
    rank: int = 1
    ap: float = 0.0
    rem: float = 180.0
    arm_timer: float = 1.0


@dataclass(slots=True)
class WardEntity:
    uid: int
    side: int
    bush_idx: int
    pos: float
    lat: float
    rem: float = 60.0


@dataclass(slots=True)
class ChampionState:
    side: int
    champion_key: str
    stats: ChampionBaseStats
    kit: ChampionKit
    build_path: tuple[int, ...]
    skill_order: tuple[str, ...]
    starting_item: int

    pos: float
    hp: float
    max_hp: float
    lat: float = 0.0
    facing: float = 0.0
    in_bush: bool = False
    shield: float = 0.0
    resource: float = 0.0
    max_resource: float = 0.0
    level: int = 1
    xp: int = 0
    current_gold: float = 50.0
    total_gold: float = 500.0
    item_gold_spent: int = 450
    cs: int = 0
    kills: int = 0
    deaths: int = 0
    solo_kills: int = 0
    plates_taken: int = 0
    items: list[int] = field(default_factory=list)
    purchased_items: set[int] = field(default_factory=set)

    # Cooldowns
    aa_cd: float = 0.0
    last_aa_target: str = ""  # "" | "champ" | "minion" | "turret"
    q_cd: float = 0.0
    w_cd: float = 0.0
    e_cd: float = 0.0
    r_cd: float = 0.0
    flash_cd: float = 0.0
    ignite_cd: float = 0.0
    tp_cd: float = 0.0
    ward_cd: float = 0.0
    bush_reveal_rem: float = 0.0

    # Skill ranks
    q_rank: int = 0
    w_rank: int = 0
    e_rank: int = 0
    r_rank: int = 0

    # Active timers & state
    silence_rem: float = 0.0
    blind_rem: float = 0.0
    slow_rem: float = 0.0
    suppress_rem: float = 0.0
    poison_dot_rem: float = 0.0
    poison_dps: float = 0.0
    teemo_shroom_dot_rem: float = 0.0
    teemo_shroom_dps: float = 0.0
    teemo_w_active_rem: float = 0.0
    teemo_passive_as_rem: float = 0.0
    teemo_was_in_bush: bool = False
    garen_q_buff_rem: float = 0.0
    garen_q_ms_rem: float = 0.0
    garen_w_tenacity_rem: float = 0.0
    w_shield_rem: float = 0.0
    w_dr_rem: float = 0.0
    w_counter_ready: bool = False
    e_spin_rem: float = 0.0
    garen_e_hits: int = 0
    garen_e_pr_credited: bool = False
    armor_shred_rem: float = 0.0
    passive_ooc_timer: float = 8.0
    ambessa_passive_charges: int = 0
    ambessa_q2_window: float = 0.0
    ambessa_r_passive: int = 0
    ksante_q_stacks: int = 0
    ksante_q_window: float = 0.0
    ksante_mark_rem: float = 0.0
    ksante_all_out_rem: float = 0.0
    ksante_r_bonus_ad: float = 0.0
    aatrox_passive_cd: float = 0.0
    aatrox_q_stage: int = 0
    aatrox_q_window: float = 0.0
    aatrox_q_cast_start_t: float = 0.0
    aatrox_q_cast_rem: float = 0.0
    aatrox_q_cast_stage: int = 0
    aatrox_q_cast_facing: float = 0.0
    aatrox_q_cast_qe: bool = False
    aatrox_w_cast_rem: float = 0.0
    aatrox_w_cast_facing: float = 0.0
    aatrox_w_proj_active: bool = False
    aatrox_w_proj_pos: float = 0.5
    aatrox_w_proj_lat: float = 0.0
    aatrox_w_proj_facing: float = 0.0
    aatrox_w_proj_traveled: float = 0.0
    aatrox_w_tether_rem: float = 0.0
    aatrox_w_anchor_pos: float = 0.5
    aatrox_w_anchor_lat: float = 0.0
    aatrox_w_anchor_facing: float = 0.0
    aatrox_r_rem: float = 0.0
    camille_passive_cd: float = 0.0
    camille_passive_shield: float = 0.0
    camille_passive_shield_type: str = ""  # "" | "physical" | "magic"
    camille_passive_shield_rem: float = 0.0
    camille_q1_buff_rem: float = 0.0
    camille_q2_window_rem: float = 0.0
    camille_q2_elapsed: float = 0.0
    camille_q2_buff_rem: float = 0.0
    camille_q2_locked_true: bool = False
    camille_q_ms_rem: float = 0.0
    camille_w_cast_rem: float = 0.0
    camille_w_cast_facing: float = 0.0
    camille_e_wall_rem: float = 0.0
    camille_e_as_rem: float = 0.0
    camille_r_untargetable_rem: float = 0.0
    camille_r_zone_rem: float = 0.0
    camille_r_zone_pos: float = 0.5
    camille_r_zone_lat: float = 0.0
    darius_bleed_stacks: int = 0
    darius_bleed_rem: float = 0.0
    darius_noxian_might_rem: float = 0.0
    darius_q_cast_rem: float = 0.0
    darius_w_buff_rem: float = 0.0
    darius_r_reset_rem: float = 0.0
    darius_r_saved_cd: float = 0.0
    fiora_vital_dir: int = -1       # -1=none, 0=East(+pos), 1=South(+lat), 2=West(-pos), 3=North(-lat)
    fiora_vital_rem: float = 0.0
    fiora_vital_arm_rem: float = 0.0
    fiora_ms_rem: float = 0.0
    fiora_w_parry_rem: float = 0.0
    fiora_w_facing: float = 0.0
    fiora_w_parried_cc: bool = False
    fiora_e_charges: int = 0        # 2=E1 slow next, 1=E2 crit next
    fiora_e_buff_rem: float = 0.0
    fiora_r_rem: float = 0.0
    fiora_r_vitals_mask: int = 0    # 4-bit mask (bits 0..3) of remaining Grand Challenge vitals
    fiora_r_procced_any: bool = False
    fiora_r_heal_zone_rem: float = 0.0
    fiora_r_heal_pos: float = 0.5
    fiora_r_heal_lat: float = 0.0
    sett_right_punch: bool = False
    sett_punch_reset_rem: float = 0.0
    sett_grit: float = 0.0
    sett_grit_decay_delay: float = 0.0
    sett_q_charges: int = 0
    sett_q_buff_rem: float = 0.0
    sett_q_ms_rem: float = 0.0
    sett_w_cast_rem: float = 0.0
    sett_w_facing: float = 0.0
    sett_w_stored_grit: float = 0.0
    morde_p_stacks: int = 0
    morde_p_stack_rem: float = 0.0
    morde_p_active_rem: float = 0.0
    morde_q_cast_rem: float = 0.0
    morde_q_facing: float = 0.0
    morde_w_store: float = 0.0
    morde_w_decay_delay: float = 0.0
    morde_w_recast_rem: float = 0.0
    morde_e_cast_rem: float = 0.0
    morde_e_facing: float = 0.0
    morde_e_origin_pos: float = 0.5
    morde_e_origin_lat: float = 0.0
    morde_r_rem: float = 0.0
    morde_r_center_pos: float = 0.5
    morde_r_center_lat: float = 0.0
    morde_r_stat_rem: float = 0.0
    morde_stolen_hp: float = 0.0
    morde_stolen_ad: float = 0.0
    morde_stolen_ap: float = 0.0
    morde_stolen_armor: float = 0.0
    morde_stolen_mr: float = 0.0
    morde_r_debuff_rem: float = 0.0
    morde_lost_hp: float = 0.0
    morde_lost_ad: float = 0.0
    morde_lost_ap: float = 0.0
    morde_lost_armor: float = 0.0
    morde_lost_mr: float = 0.0
    spellblade_ready: bool = False
    spellblade_cd: float = 0.0
    iceborn_cd: float = 0.0
    sundered_cd: float = 0.0
    eclipse_cd: float = 0.0
    cleaver_shred_rem: float = 0.0
    fon_stacks: int = 0
    fon_rem: float = 0.0
    liandry_dot_rem: float = 0.0
    attacked_enemy_champ_timer: float = 0.0
    recall_channel: float = 0.0
    tp_channel: float = 0.0
    respawn_timer: float = 0.0
    dshield_regen_rem: float = 0.0
    grievous_rem: float = 0.0
    ignite_dot_rem: float = 0.0
    ignite_dps: float = 0.0
    manual_shop: bool = False
    manual_skill_up: bool = False
    unspent_skill_points: int = 0

    # Runes & Summoner Spell
    runes: RuneConfig = field(default_factory=RuneConfig)
    summoner_spell: str = "tp"
    conq_stacks: int = 0
    conq_rem: float = 0.0
    pr_hits: int = 0
    pr_window_rem: float = 0.0
    pr_active_rem: float = 0.0
    pr_cd: float = 0.0
    grasp_combat_sec: float = 0.0
    grasp_bonus_hp: float = 0.0
    elec_hits: int = 0
    elec_window_rem: float = 0.0
    elec_cd: float = 0.0
    sw_regen_rem: float = 0.0
    bp_cd: float = 0.0
    bp_active_rem: float = 0.0
    bp_procs_rem: int = 0

    # Analytics / logging
    damage_dealt: float = 0.0
    damage_taken: float = 0.0
    recalls: list[dict[str, Any]] = field(default_factory=list)
    skill_history: list[str] = field(default_factory=list)
    action_counts: dict[int, int] = field(default_factory=dict)
    shop_branch_counts: dict[str, int] = field(default_factory=dict)

    @property
    def is_dead(self) -> bool:
        return self.respawn_timer > 0.0

    @property
    def ambessa_empowered_aa(self) -> bool:
        return self.ambessa_passive_charges > 0

    @ambessa_empowered_aa.setter
    def ambessa_empowered_aa(self, value: bool) -> None:
        self.ambessa_passive_charges = max(1, self.ambessa_passive_charges) if value else 0

    def at_fountain(self) -> bool:
        return self.pos <= 0.10 if self.side == 0 else self.pos >= 0.90

    def is_ranged(self) -> bool:
        return self.stats.attack_range >= 350.0

    def aa_range(self) -> float:
        if self.champion_key == "Teemo":
            return TEEMO_AA_RANGE
        if self.champion_key == "Garen" and self.garen_q_buff_rem > 0.0:
            return GAREN_Q_RANGE
        if self.champion_key == "Camille" and (self.camille_q1_buff_rem > 0.0 or self.camille_q2_buff_rem > 0.0):
            return CAMILLE_Q_RANGE
        if self.champion_key == "Darius" and self.darius_w_buff_rem > 0.0:
            return DARIUS_W_RANGE
        if self.champion_key == "Fiora" and self.fiora_e_charges > 0 and self.fiora_e_buff_rem > 0.0:
            return FIORA_E_RANGE
        if self.champion_key == "Sett" and self.sett_right_punch:
            return SETT_RIGHT_PUNCH_RANGE
        if self.champion_key == "Aatrox" and self.aatrox_passive_cd <= 0.0:
            return MELEE_RANGE + 0.005
        return MELEE_RANGE + (0.018 if self.ambessa_empowered_aa else 0.0)

    def total_ap(self) -> float:
        ap = sum(ITEMS[iid].ap for iid in self.items if iid in ITEMS)
        if self.champion_key in ("Teemo", "Mordekaiser"):
            if self.runes.shard_offense == "adaptive":
                ap += 9.0
            if self.runes.shard_flex == "adaptive":
                ap += 9.0
            if self.conq_stacks > 0:
                ap += (1.8 + 0.2 * (self.level - 1)) * self.conq_stacks
        if self.morde_r_stat_rem > 0.0:
            ap += self.morde_stolen_ap
        if self.morde_r_debuff_rem > 0.0:
            ap = max(0.0, ap - self.morde_lost_ap)
        return ap

    def magic_pen_flat(self) -> float:
        return sum(ITEMS[iid].magic_pen_flat for iid in self.items if iid in ITEMS)

    def magic_pen_pct(self) -> float:
        if self.champion_key == "Mordekaiser" and self.e_rank > 0:
            return 0.05 + 0.025 * (self.e_rank - 1)
        return 0.0

    def bonus_ad(self) -> float:
        ad = sum(ITEMS[iid].ad for iid in self.items if iid in ITEMS)
        if self.champion_key not in ("Teemo", "Mordekaiser"):
            if self.runes.shard_offense == "adaptive":
                ad += 5.4
            if self.runes.shard_flex == "adaptive":
                ad += 5.4
            if self.conq_stacks > 0:
                ad += (1.08 + 0.12 * (self.level - 1)) * self.conq_stacks
        if self.champion_key == "KSante" and self.ksante_all_out_rem > 0.0:
            ad += self.ksante_r_bonus_ad
        if self.champion_key == "Darius" and self.darius_noxian_might_rem > 0.0:
            ad += DARIUS_NOXIAN_MIGHT_AD[min(17, max(0, self.level - 1))]
        return ad

    def base_ad(self) -> float:
        return lol_stat_at_level(self.stats.ad, self.stats.ad_per_level, self.level)

    def total_ad(self) -> float:
        ad = self.base_ad() + self.bonus_ad()
        if self.champion_key == "Aatrox" and self.aatrox_r_rem > 0.0:
            ad *= 1.0 + 0.20 + 0.10 * max(0, self.r_rank - 1)
        if self.morde_r_stat_rem > 0.0:
            ad += self.morde_stolen_ad
        if self.morde_r_debuff_rem > 0.0:
            ad = max(1.0, ad - self.morde_lost_ad)
        return ad

    def bonus_hp(self) -> float:
        hp = sum(ITEMS[iid].hp for iid in self.items if iid in ITEMS)
        if self.runes.shard_defense == "flat_hp":
            hp += 65.0
        if self.runes.shard_flex == "scaling_hp":
            hp += 10.0 * self.level
        if self.runes.shard_defense == "scaling_hp":
            hp += 10.0 * self.level
        hp += self.grasp_bonus_hp
        return hp

    def computed_max_hp(self) -> float:
        raw_max = lol_stat_at_level(self.stats.hp, self.stats.hp_per_level, self.level) + self.bonus_hp()
        if self.champion_key == "KSante" and self.ksante_all_out_rem > 0.0:
            raw_max *= 0.65
        if self.morde_r_stat_rem > 0.0:
            raw_max += self.morde_stolen_hp
        if self.morde_r_debuff_rem > 0.0:
            raw_max = max(100.0, raw_max - self.morde_lost_hp)
        return raw_max

    def garen_w_resists(self) -> float:
        if self.champion_key == "Garen" and self.w_rank > 0:
            return min(30.0, self.cs * 0.20)
        return 0.0

    def bonus_armor(self) -> float:
        w_res = self.garen_w_resists()
        item_bonus = sum(ITEMS[iid].armor for iid in self.items if iid in ITEMS)
        bonus = item_bonus + w_res
        if w_res >= 30.0:
            bonus *= 1.10
        if self.champion_key == "KSante" and self.ksante_all_out_rem > 0.0:
            bonus *= 0.50
        return bonus

    def bonus_mr(self) -> float:
        w_res = self.garen_w_resists()
        item_bonus = sum(ITEMS[iid].mr for iid in self.items if iid in ITEMS)
        if self.has_item(4401) and self.fon_rem > 0.0 and self.fon_stacks > 0:
            item_bonus += 10.0 * min(6, self.fon_stacks)
        bonus = item_bonus + w_res
        if w_res >= 30.0:
            bonus *= 1.10
        if self.champion_key == "KSante" and self.ksante_all_out_rem > 0.0:
            bonus *= 0.50
        return bonus

    def total_armor(self) -> float:
        base = lol_stat_at_level(self.stats.armor, self.stats.armor_per_level, self.level)
        total = base + self.bonus_armor()
        if self.morde_r_stat_rem > 0.0:
            total += self.morde_stolen_armor
        if self.morde_r_debuff_rem > 0.0:
            total = max(0.0, total - self.morde_lost_armor)
        if self.armor_shred_rem > 0.0:
            total *= 0.75
        if self.cleaver_shred_rem > 0.0:
            total *= 0.76
        return total

    def total_mr(self) -> float:
        base = lol_stat_at_level(self.stats.mr, self.stats.mr_per_level, self.level)
        total = base + self.bonus_mr()
        if self.morde_r_stat_rem > 0.0:
            total += self.morde_stolen_mr
        if self.morde_r_debuff_rem > 0.0:
            total = max(0.0, total - self.morde_lost_mr)
        return total

    def ability_haste(self) -> float:
        ah = sum(ITEMS[iid].ability_haste for iid in self.items if iid in ITEMS)
        if self.runes.shard_offense == "ability_haste":
            ah += 8.0
        return ah

    def cdr_mult(self) -> float:
        ah = self.ability_haste()
        return 100.0 / (100.0 + ah)

    def attack_speed(self) -> float:
        lvl_bonus = (self.level - 1) * (self.stats.attack_speed_per_level * 0.75)
        item_bonus = sum(ITEMS[iid].attack_speed_pct for iid in self.items if iid in ITEMS)
        shard_bonus = 10.0 if self.runes.shard_offense == "attack_speed" else 0.0
        amb_bonus = 50.0 if (self.champion_key == "Ambessa" and self.ambessa_passive_charges > 0) else 0.0
        ks_bonus = 35.0 if (self.champion_key == "KSante" and self.ksante_all_out_rem > 0.0) else 0.0
        teemo_bonus = 0.0
        if self.champion_key == "Teemo" and self.teemo_passive_as_rem > 0.0:
            teemo_bonus = 60.0 if self.level >= 11 else (40.0 if self.level >= 6 else 20.0)
        camille_bonus = 0.0
        if self.champion_key == "Camille" and self.camille_e_as_rem > 0.0 and self.e_rank > 0:
            camille_bonus = 40.0 + 5.0 * (self.e_rank - 1)
        fiora_bonus = 0.0
        if self.champion_key == "Fiora" and self.fiora_e_charges > 0 and self.fiora_e_buff_rem > 0.0 and self.e_rank > 0:
            fiora_bonus = 50.0 + 10.0 * (self.e_rank - 1)
        return self.stats.attack_speed * (
            1.0 + (lvl_bonus + item_bonus + shard_bonus + amb_bonus + ks_bonus + teemo_bonus + camille_bonus + fiora_bonus) / 100.0
        )

    def move_speed_norm(self) -> float:
        item_ms = sum(ITEMS[iid].move_speed for iid in self.items if iid in ITEMS)
        if self.has_item(4401) and self.fon_rem > 0.0 and self.fon_stacks >= 6:
            item_ms += 20.0
        ms = self.stats.move_speed + item_ms
        if self.champion_key == "KSante" and self.ksante_all_out_rem > 0.0:
            ms += 25.0
        if self.champion_key == "Aatrox" and self.aatrox_r_rem > 0.0:
            ms *= 1.20
        if self.champion_key == "Teemo" and self.w_rank > 0:
            if self.teemo_w_active_rem > 0.0:
                ms *= 1.0 + 0.20 + 0.08 * (self.w_rank - 1)
            elif self.passive_ooc_timer >= 5.0:
                ms *= 1.0 + 0.10 + 0.04 * (self.w_rank - 1)
        if self.runes.shard_flex == "move_speed":
            ms *= 1.02
        if self.champion_key == "Garen" and self.garen_q_ms_rem > 0.0:
            ms *= 1.35
        if self.champion_key == "Camille" and self.camille_q_ms_rem > 0.0 and self.q_rank > 0:
            ms *= 1.0 + 0.25 + 0.05 * (self.q_rank - 1)
        if self.champion_key == "Fiora" and (self.fiora_ms_rem > 0.0 or self.fiora_r_rem > 0.0):
            ms *= 1.0 + 0.20 + 0.10 * self.r_rank
        if self.champion_key == "Sett" and self.sett_q_ms_rem > 0.0:
            ms *= 1.30
        if self.champion_key == "Mordekaiser" and self.morde_p_active_rem > 0.0:
            ms *= 1.0 + (0.09 if self.level >= 11 else (0.06 if self.level >= 6 else 0.03))
        if self.pr_active_rem > 0.0:
            ms *= 1.0 + (0.25 + 0.012 * (self.level - 1))
        if self.slow_rem > 0.0:
            if self.pr_active_rem > 0.0:
                ms *= 0.93
            elif self.runes.shard_defense == "tenacity":
                ms *= 0.75
            else:
                ms *= 0.72
        return ms / LANE_UNITS_PER_NORM

    def has_item(self, item_id: int) -> bool:
        return item_id in self.items

    def has_grievous_item(self) -> bool:
        return any(ITEMS[iid].grievous_wounds for iid in self.items if iid in ITEMS)

    def tenacity_mult(self) -> float:
        mult = 0.90 if self.runes.shard_defense == "tenacity" else 1.0
        if self.champion_key == "Garen" and self.garen_w_tenacity_rem > 0.0:
            mult *= 0.40  # Official LoL Courage: 60% Tenacity for 0.75s
        for iid in self.items:
            spec = ITEMS.get(iid)
            if spec and spec.tenacity_pct > 0.0:
                mult *= max(0.3, 1.0 - spec.tenacity_pct)
        return mult

    def aa_mitigation_mult(self) -> float:
        reduction = sum(ITEMS[iid].aa_reduction_pct for iid in self.items if iid in ITEMS)
        return max(0.5, 1.0 - reduction)


def physical_damage_multiplier(armor: float, armor_pen_pct: float = 0.0) -> float:
    eff_armor = max(0.0, armor * (1.0 - armor_pen_pct))
    return 100.0 / (100.0 + eff_armor)


def dist_2d(pos1: float, lat1: float, pos2: float, lat2: float) -> float:
    """Euclidean distance in normalized lane-length units (lat scaled by half lane width)."""
    dx = pos1 - pos2
    dy = (lat1 - lat2) * (LANE_WIDTH_NORM * 0.5)
    return math.hypot(dx, dy)


def bush_index(pos: float, lat: float) -> int:
    """Return 0..2 if (pos, lat) lies inside one of the 3 top-lane bushes, else -1."""
    for idx, (p0, p1, l0, l1) in enumerate(TOP_BUSHES):
        if p0 <= pos <= p1 and l0 <= lat <= l1:
            return idx
    return -1
