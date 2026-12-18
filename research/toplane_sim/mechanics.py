from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum
import math
import random
from typing import Any

from .champions import (
    CHAMPION_BUILD_PATHS,
    CHAMPION_KITS,
    CHAMPION_SLOT_ID,
    DEFAULT_CHAMPION_STATS,
    DEFAULT_RUNES,
    ITEMS,
    MAX_CHAMPION_SLOTS,
    ChampionBaseStats,
    ChampionKit,
    RuneConfig,
    lol_stat_at_level,
)

# Normalized 2D Summoner's Rift Top-Lane coordinates:
# Longitudinal pos: 0.00 = Blue Fountain, 0.28 = Blue T1, 0.50 = Center, 0.72 = Red T1, 1.00 = Red Fountain
# Lateral lat: -1.0 = outer wall / bushes, 0.0 = lane center, +1.0 = river / alcove edge
BLUE_FOUNTAIN_POS = 0.04
BLUE_TURRET_POS = 0.28
LANE_CENTER_POS = 0.50
RED_TURRET_POS = 0.72
RED_FOUNTAIN_POS = 0.96

LANE_UNITS_PER_NORM = 12000.0
LANE_WIDTH_NORM = 0.095
# Three classic top-lane wall bushes: (pos_min, pos_max, lat_min, lat_max)
TOP_BUSHES: tuple[tuple[float, float, float, float], ...] = (
    (0.405, 0.455, -1.0, -0.58),  # Blue-side top bush
    (0.475, 0.525, -1.0, -0.58),  # Center top bush
    (0.545, 0.595, -1.0, -0.58),  # Red-side top bush
)
TURRET_RANGE = 0.065
XP_RANGE = 0.150
MINION_AGGRO_RANGE = 0.070
MELEE_RANGE = 0.022
ABILITY_RANGE = 0.040
GAREN_Q_RANGE = 0.028
GAREN_E_RANGE = 0.034
GAREN_R_RANGE = 0.036
AMBESSA_Q1_RANGE = 0.056
AMBESSA_Q2_RANGE = 0.062
AMBESSA_E_RANGE = 0.048
R_AMBESSA_RANGE = 0.075
KSANTE_Q_RANGE = 0.044
KSANTE_W_RANGE = 0.042
KSANTE_E_RANGE = 0.040
R_KSANTE_RANGE = 0.055
AATROX_Q1_RANGE = 0.056
AATROX_Q2_RANGE = 0.048
AATROX_Q3_RANGE = 0.034
AATROX_W_RANGE = 0.058
AATROX_E_DASH = 0.022
TEEMO_AA_RANGE = 0.045
TEEMO_Q_RANGE = 0.056
TEEMO_R_RANGE = 0.048
TEEMO_TRAP_TRIGGER_RANGE = 0.018
MINION_BODY_RADIUS = 0.010

XP_THRESHOLDS: tuple[int, ...] = (
    0,     # Lv 1
    280,   # Lv 2
    660,   # Lv 3
    1140,  # Lv 4
    1720,  # Lv 5
    2400,  # Lv 6
    3180,  # Lv 7
    4060,  # Lv 8
    5040,  # Lv 9
    6120,  # Lv 10
    7300,  # Lv 11
)

SIM_VERSION = "v2"
DEFAULT_DECISION_DT = 0.5
DEFAULT_FRAME_STACK = 2
BASE_OBS_DIM = 76 + MAX_CHAMPION_SLOTS
OBS_DIM = BASE_OBS_DIM * DEFAULT_FRAME_STACK
NUM_ACTIONS = 14


class Action(IntEnum):
    HOLD_SPACE = 0
    PUSH_WAVE = 1
    FREEZE_THIN = 2
    LAST_HIT = 3
    TRADE_Q = 4
    DEFENSIVE_W = 5
    EXTENDED_E = 6
    ALL_IN_R = 7
    RETREAT = 8
    RECALL = 9
    TELEPORT_LANE = 10
    BUSH_STEP = 11
    POKE_AA = 12
    SIDESTEP = 13


ACTION_NAMES: tuple[str, ...] = (
    "HOLD_SPACE",
    "PUSH_WAVE",
    "FREEZE_THIN",
    "LAST_HIT",
    "TRADE_Q",
    "DEFENSIVE_W",
    "EXTENDED_E",
    "ALL_IN_R",
    "RETREAT",
    "RECALL",
    "TELEPORT_LANE",
    "BUSH_STEP",
    "POKE_AA",
    "SIDESTEP",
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
    teemo_w_active_rem: float = 0.0
    teemo_passive_as_rem: float = 0.0
    teemo_was_in_bush: bool = False
    w_shield_rem: float = 0.0
    w_dr_rem: float = 0.0
    w_counter_ready: bool = False
    e_spin_rem: float = 0.0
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
    aatrox_w_tether_rem: float = 0.0
    aatrox_w_anchor_pos: float = 0.5
    aatrox_r_rem: float = 0.0
    iceborn_cd: float = 0.0
    attacked_enemy_champ_timer: float = 0.0
    recall_channel: float = 0.0
    tp_channel: float = 0.0
    respawn_timer: float = 0.0
    dshield_regen_rem: float = 0.0
    grievous_rem: float = 0.0
    ignite_dot_rem: float = 0.0
    ignite_dps: float = 0.0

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
        return MELEE_RANGE + (0.018 if self.ambessa_empowered_aa else 0.0)

    def total_ap(self) -> float:
        ap = sum(ITEMS[iid].ap for iid in self.items if iid in ITEMS)
        if self.champion_key == "Teemo":
            if self.runes.shard_offense == "adaptive":
                ap += 9.0
            if self.runes.shard_flex == "adaptive":
                ap += 9.0
            if self.conq_stacks > 0:
                ap += (1.8 + 0.2 * (self.level - 1)) * self.conq_stacks
        return ap

    def magic_pen_flat(self) -> float:
        return sum(ITEMS[iid].magic_pen_flat for iid in self.items if iid in ITEMS)

    def bonus_ad(self) -> float:
        ad = sum(ITEMS[iid].ad for iid in self.items if iid in ITEMS)
        if self.champion_key != "Teemo":
            if self.runes.shard_offense == "adaptive":
                ad += 5.4
            if self.runes.shard_flex == "adaptive":
                ad += 5.4
            if self.conq_stacks > 0:
                ad += (1.08 + 0.12 * (self.level - 1)) * self.conq_stacks
        if self.champion_key == "KSante" and self.ksante_all_out_rem > 0.0:
            ad += self.ksante_r_bonus_ad
        return ad

    def total_ad(self) -> float:
        ad = lol_stat_at_level(self.stats.ad, self.stats.ad_per_level, self.level) + self.bonus_ad()
        if self.champion_key == "Aatrox" and self.aatrox_r_rem > 0.0:
            ad *= 1.0 + 0.20 + 0.10 * max(0, self.r_rank - 1)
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
            return raw_max * 0.65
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
        bonus = item_bonus + w_res
        if w_res >= 30.0:
            bonus *= 1.10
        if self.champion_key == "KSante" and self.ksante_all_out_rem > 0.0:
            bonus *= 0.50
        return bonus

    def total_armor(self) -> float:
        base = lol_stat_at_level(self.stats.armor, self.stats.armor_per_level, self.level)
        total = base + self.bonus_armor()
        if self.armor_shred_rem > 0.0:
            total *= 0.75
        return total

    def total_mr(self) -> float:
        base = lol_stat_at_level(self.stats.mr, self.stats.mr_per_level, self.level)
        return base + self.bonus_mr()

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
        return self.stats.attack_speed * (
            1.0 + (lvl_bonus + item_bonus + shard_bonus + amb_bonus + ks_bonus + teemo_bonus) / 100.0
        )

    def move_speed_norm(self) -> float:
        item_ms = sum(ITEMS[iid].move_speed for iid in self.items if iid in ITEMS)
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
        if self.champion_key == "Garen" and self.q_cd > (self.kit.q_cd[max(0, self.q_rank - 1)] - 1.5):
            ms *= 1.35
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


class TopLaneSimEngine:
    """LeagueSandbox-inspired 1v1 Top Lane headless simulation (1:00 -> 14:00)."""

    def __init__(
        self,
        *,
        blue_champ: str = "Garen",
        red_champ: str = "Ambessa",
        blue_skill_order: tuple[str, ...] | None = None,
        red_skill_order: tuple[str, ...] | None = None,
        blue_starting_item: int = 1054,
        red_starting_item: int = 1055,
        blue_build_mode: str = "standard",
        red_build_mode: str = "standard",
        blue_runes: RuneConfig | None = None,
        red_runes: RuneConfig | None = None,
        blue_spell: str = "tp",
        red_spell: str = "tp",
        champion_stats_override: dict[str, ChampionBaseStats] | None = None,
        calibration_weights: dict[str, float] | None = None,
        decision_dt: float = DEFAULT_DECISION_DT,
        frame_stack: int = DEFAULT_FRAME_STACK,
        record_replay: bool = False,
        seed: int = 42,
    ) -> None:
        if blue_spell not in {"tp", "ignite"} or red_spell not in {"tp", "ignite"}:
            raise ValueError(f"Spells must be 'tp' or 'ignite', got {blue_spell!r}, {red_spell!r}")
        if decision_dt <= 0.0 or decision_dt > 1.0:
            raise ValueError(f"decision_dt must be in (0, 1.0], got {decision_dt!r}")
        if frame_stack < 1:
            raise ValueError(f"frame_stack must be >= 1, got {frame_stack!r}")
        self.decision_dt: float = float(decision_dt)
        self.frame_stack: int = int(frame_stack)
        self.obs_dim: int = BASE_OBS_DIM * self.frame_stack
        self.blue_champ_key = blue_champ
        self.red_champ_key = red_champ
        self.blue_runes = blue_runes or DEFAULT_RUNES.get(blue_champ, RuneConfig())
        self.red_runes = red_runes or DEFAULT_RUNES.get(red_champ, RuneConfig())
        self.blue_spell = blue_spell
        self.red_spell = red_spell
        self.stats_catalog = dict(DEFAULT_CHAMPION_STATS)
        if champion_stats_override:
            self.stats_catalog.update(champion_stats_override)

        self.blue_skill_order = blue_skill_order or CHAMPION_KITS[blue_champ].default_skill_order
        self.red_skill_order = red_skill_order or CHAMPION_KITS[red_champ].default_skill_order
        self.blue_starting_item = blue_starting_item
        self.red_starting_item = red_starting_item
        self.blue_build_path = CHAMPION_BUILD_PATHS[blue_champ].get(
            blue_build_mode, CHAMPION_BUILD_PATHS[blue_champ]["standard"]
        )
        self.red_build_path = CHAMPION_BUILD_PATHS[red_champ].get(
            red_build_mode, CHAMPION_BUILD_PATHS[red_champ]["standard"]
        )
        self.calibration_weights = calibration_weights or {}
        self.record_replay = record_replay
        self.base_seed = seed
        self.rng = random.Random(seed)

        self.t: float = 60.0
        self.end_time: float = 840.0
        self.next_wave_time: float = 65.0
        self.wave_index: int = 0
        self.next_minion_uid: int = 1
        self.minions: list[MinionEntity] = []
        self.next_trap_uid: int = 1
        self.traps: list[TrapEntity] = []
        self.turrets: list[TurretState] = []
        self.champs: list[ChampionState] = []
        self.minute_snapshots: list[dict[str, Any]] = []
        self._last_snapshot_minute: int = 0
        self.episode_id: int = 0
        self.replay_frames: list[dict[str, Any]] = []
        self._pending_events: list[dict[str, Any]] = []
        self._subtick_start_pos: list[tuple[float, float]] | None = None
        self._obs_history: list[list[list[float]]] = [[], []]

        self.reset(seed=seed)

    def _make_champ(
        self,
        side: int,
        champ_key: str,
        skill_order: tuple[str, ...],
        starting_item: int,
        build_path: tuple[int, ...],
        runes: RuneConfig,
        summoner_spell: str,
    ) -> ChampionState:
        stats = self.stats_catalog[champ_key]
        kit = CHAMPION_KITS[champ_key]
        starter = ITEMS[starting_item]
        start_pos = (0.27 if side == 0 else 0.73) + self.rng.uniform(-0.008, 0.008)
        start_lat = self.rng.uniform(-0.12, 0.12)
        start_facing = 0.0 if side == 0 else math.pi
        c = ChampionState(
            side=side,
            champion_key=champ_key,
            stats=stats,
            kit=kit,
            build_path=build_path,
            skill_order=skill_order,
            starting_item=starting_item,
            pos=start_pos,
            lat=start_lat,
            facing=start_facing,
            in_bush=False,
            hp=stats.hp,
            max_hp=stats.hp,
            resource=stats.max_resource,
            max_resource=stats.max_resource,
            items=[starting_item],
            purchased_items={starting_item},
            item_gold_spent=starter.cost,
            current_gold=500.0 - starter.cost,
            total_gold=500.0,
            runes=runes,
            summoner_spell=summoner_spell,
        )
        c.max_hp = c.computed_max_hp()
        c.hp = c.max_hp
        self._apply_skill_point(c, c.skill_order[0])
        return c

    def reset(self, *, seed: int | None = None) -> list[float]:
        self.episode_id += 1
        if seed is not None:
            self.base_seed = seed
        self.rng = random.Random(self.base_seed)
        self.t = 60.0
        self.next_wave_time = 65.0
        self.wave_index = 0
        self.next_minion_uid = 1
        self.minions = []
        self.next_trap_uid = 1
        self.traps = []
        self.turrets = [
            TurretState(side=0, pos=BLUE_TURRET_POS),
            TurretState(side=1, pos=RED_TURRET_POS),
        ]
        self.champs = [
            self._make_champ(
                0,
                self.blue_champ_key,
                self.blue_skill_order,
                self.blue_starting_item,
                self.blue_build_path,
                self.blue_runes,
                self.blue_spell,
            ),
            self._make_champ(
                1,
                self.red_champ_key,
                self.red_skill_order,
                self.red_starting_item,
                self.red_build_path,
                self.red_runes,
                self.red_spell,
            ),
        ]
        self.minute_snapshots = []
        self._last_snapshot_minute = 0
        self.replay_frames = []
        self._pending_events = []
        self._subtick_start_pos = None
        self._obs_history = [[], []]
        self._record_minute_snapshot(minute=1)
        self._last_snapshot_minute = 1
        self._init_obs_history()
        return self.get_observation(0)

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

    def _log_replay_event(self, ev: dict[str, Any]) -> None:
        if self.record_replay:
            self._pending_events.append(ev)

    def _apply_skill_point(self, c: ChampionState, skill: str) -> None:
        c.skill_history.append(skill)
        if skill == "Q" and c.q_rank < 5:
            c.q_rank += 1
        elif skill == "W" and c.w_rank < 5:
            c.w_rank += 1
        elif skill == "E" and c.e_rank < 5:
            c.e_rank += 1
        elif skill == "R" and c.r_rank < 3:
            c.r_rank += 1
            if c.champion_key == "Ambessa":
                c.ambessa_r_passive = max(c.ambessa_r_passive, c.r_rank)

    def _spawn_wave(self) -> None:
        self.wave_index += 1
        is_cannon = (self.wave_index % 3) == 0
        hp_scale = max(0, self.wave_index - 1)
        melee_lats = (-0.28, 0.0, 0.28)
        caster_lats = (-0.34, 0.0, 0.34)
        for side in (0, 1):
            base_pos = 0.08 if side == 0 else 0.92
            step_dir = 1.0 if side == 0 else -1.0
            for m_idx in range(3):
                self.minions.append(
                    MinionEntity(
                        uid=self.next_minion_uid,
                        side=side,
                        kind="melee",
                        pos=base_pos - step_dir * 0.004 * m_idx,
                        lat=melee_lats[m_idx],
                        hp=477.0 + 15.0 * hp_scale,
                        max_hp=477.0 + 15.0 * hp_scale,
                        ad=12.0,
                        attack_range=0.018,
                        gold_value=21,
                        xp_value=60,
                    )
                )
                self.next_minion_uid += 1
            for c_idx in range(3):
                self.minions.append(
                    MinionEntity(
                        uid=self.next_minion_uid,
                        side=side,
                        kind="caster",
                        pos=base_pos - step_dir * (0.022 + 0.004 * c_idx),
                        lat=caster_lats[c_idx],
                        hp=296.0 + 10.0 * hp_scale,
                        max_hp=296.0 + 10.0 * hp_scale,
                        ad=24.0,
                        attack_range=0.046,
                        gold_value=14,
                        xp_value=30,
                    )
                )
                self.next_minion_uid += 1
            if is_cannon:
                self.minions.append(
                    MinionEntity(
                        uid=self.next_minion_uid,
                        side=side,
                        kind="cannon",
                        pos=base_pos - step_dir * 0.016,
                        lat=0.0,
                        hp=912.0 + 50.0 * hp_scale,
                        max_hp=912.0 + 50.0 * hp_scale,
                        ad=41.0,
                        attack_range=0.032,
                        gold_value=60,
                        xp_value=93,
                    )
                )
                self.next_minion_uid += 1

    def _s_self(self, pos: float, side: int) -> float:
        return pos if side == 0 else (1.0 - pos)

    def _dir_forward(self, side: int) -> float:
        return 1.0 if side == 0 else -1.0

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
            if c.level - 1 < len(c.skill_order):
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
    ) -> None:
        heal_mult = 0.6 if attacker.grievous_rem > 0.0 else 1.0
        ks = attacker.runes.keystone
        if ks == "conqueror":
            attacker.conq_stacks = min(12, attacker.conq_stacks + 2)
            attacker.conq_rem = 5.0
            if attacker.conq_stacks >= 12 and dealt > 0.0:
                attacker.hp = min(attacker.max_hp, attacker.hp + dealt * 0.08 * heal_mult)
        elif ks == "phase_rush":
            if attacker.pr_cd <= 0.0 and attacker.pr_active_rem <= 0.0:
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
            if attacker.elec_cd <= 0.0:
                attacker.elec_hits += 1
                attacker.elec_window_rem = 3.0
                if attacker.elec_hits >= 3:
                    attacker.elec_cd = 20.0
                    attacker.elec_hits = 0
                    attacker.elec_window_rem = 0.0
                    burst = 50.0 + 12.0 * (attacker.level - 1) + 0.10 * attacker.bonus_ad()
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
                        damage_type="physical",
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
        armor_pen_pct: float = 0.0,
        from_turret: bool = False,
        from_minion: bool = False,
        trigger_runes: bool = True,
    ) -> float:
        if target.is_dead or raw_amount <= 0.0:
            return 0.0

        dmg = raw_amount
        if damage_type == "physical":
            dmg *= physical_damage_multiplier(target.total_armor(), armor_pen_pct)
        elif damage_type == "magic":
            mpen = self.champs[attacker_side].magic_pen_flat() if attacker_side is not None else 0.0
            eff_mr = max(0.0, target.total_mr() - mpen)
            dmg *= 100.0 / (100.0 + eff_mr)

        if is_aa:
            dmg *= target.aa_mitigation_mult()
        if target.w_dr_rem > 0.0:
            dmg *= 0.60 if target.champion_key == "KSante" else 0.70

        if attacker_side is not None and not from_minion and not from_turret and trigger_runes:
            if target.bp_active_rem > 0.0 and target.bp_procs_rem > 0:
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

        # Ambessa W counter-slam if hit by enemy champion while W shield active
        if (
            target.w_counter_ready
            and target.w_shield_rem > 0.0
            and attacker_side is not None
            and not from_minion
            and not from_turret
        ):
            target.w_counter_ready = False
            attacker = self.champs[attacker_side]
            counter_raw = 65.0 + 35.0 * max(0, target.w_rank - 1) + 0.70 * target.bonus_ad()
            self._deal_damage_to_champ(
                target.side,
                attacker,
                counter_raw,
                damage_type="physical",
                armor_pen_pct=0.12 * target.ambessa_r_passive,
            )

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

        absorbed = min(target.shield, dmg)
        target.shield -= absorbed
        hp_dmg = dmg - absorbed
        target.hp = max(0.0, target.hp - hp_dmg)
        target.damage_taken += dmg
        if attacker_side is not None:
            self.champs[attacker_side].damage_dealt += dmg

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
            # Trigger nearby enemy minion aggro (unless enemy is isolated in a bush)
            for m in self.minions:
                if m.side == target.side and dist_2d(m.pos, m.lat, attacker.pos, attacker.lat) <= MINION_AGGRO_RANGE:
                    m.aggro_target = "champ"
                    m.aggro_timer = 2.5
            if trigger_runes:
                self._on_champ_hit_runes(attacker, target, dmg, is_aa=is_aa)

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
        victim.e_spin_rem = 0.0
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
        victim.aatrox_w_tether_rem = 0.0
        victim.aatrox_r_rem = 0.0
        victim.blind_rem = 0.0
        victim.poison_dot_rem = 0.0
        victim.poison_dps = 0.0
        victim.teemo_w_active_rem = 0.0
        victim.teemo_passive_as_rem = 0.0
        victim.iceborn_cd = 0.0
        victim.max_hp = victim.computed_max_hp()
        victim.deaths += 1
        victim.respawn_timer = 12.0 + 2.5 * victim.level
        victim.pos = BLUE_FOUNTAIN_POS if victim.side == 0 else RED_FOUNTAIN_POS
        victim.lat = 0.0
        victim.in_bush = False
        victim.facing = 0.0 if victim.side == 0 else math.pi

        if killer_side is not None:
            killer = self.champs[killer_side]
            killer.kills += 1
            killer.solo_kills += 1
            killer.current_gold += 300.0
            killer.total_gold += 300.0
            self._grant_xp(killer, 140 + 40 * victim.level)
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
        return any(target_id in ITEMS[owned].replaces for owned in c.items if owned in ITEMS)

    def _can_afford_any_item(self, c: ChampionState) -> bool:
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
        c.facing = 0.0 if c.side == 0 else math.pi
        c.hp = c.max_hp
        c.resource = c.max_resource
        c.recall_channel = 0.0

        bought: list[int] = []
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

    def _face_target(self, c: ChampionState, tx: float, tlat: float) -> None:
        dx = tx - c.pos
        dy = (tlat - c.lat) * (LANE_WIDTH_NORM * 0.5)
        if abs(dx) > 1e-6 or abs(dy) > 1e-6:
            c.facing = math.atan2(dy, dx)

    def _ambessa_passive_dash(self, c: ChampionState, opp: ChampionState) -> None:
        if c.champion_key != "Ambessa" or c.is_dead or c.suppress_rem > 0.0 or opp.is_dead:
            return
        fwd = self._dir_forward(c.side)
        old_pos, old_lat = c.pos, c.lat
        lat_sign = -1.0 if opp.lat >= c.lat else 1.0
        if opp.e_spin_rem > 0.0 or (c.hp / max(1.0, c.max_hp)) < 0.55:
            c.pos = max(0.03, min(0.97, c.pos - 0.024 * fwd))
            c.lat = max(-0.90, min(0.90, c.lat + 0.36 * lat_sign))
            c.in_bush = bush_index(c.pos, c.lat) >= 0
            self._face_target(c, opp.pos, opp.lat)
            self._log_replay_event({
                "type": "dash",
                "side": c.side,
                "from": round(old_pos, 4),
                "from_lat": round(old_lat, 3),
                "to": round(c.pos, 4),
                "to_lat": round(c.lat, 3),
            })
        elif (opp.hp / max(1.0, opp.max_hp)) < 0.35:
            c.pos = max(0.03, min(0.97, c.pos + 0.020 * fwd))
            c.lat = max(-0.90, min(0.90, c.lat + 0.28 * (-lat_sign if abs(c.lat) > 0.65 else lat_sign)))
            c.in_bush = bush_index(c.pos, c.lat) >= 0
            self._face_target(c, opp.pos, opp.lat)
            self._log_replay_event({
                "type": "dash",
                "side": c.side,
                "from": round(old_pos, 4),
                "from_lat": round(old_lat, 3),
                "to": round(c.pos, 4),
                "to_lat": round(c.lat, 3),
            })

    def _apply_eclipse_proc(self, c: ChampionState, opp: ChampionState) -> None:
        if c.has_item(6692) and not opp.is_dead:
            self._deal_damage_to_champ(
                c.side,
                opp,
                0.06 * opp.max_hp,
                damage_type="physical",
                armor_pen_pct=0.12 * c.ambessa_r_passive,
            )
            c.w_shield_rem = max(c.w_shield_rem, 1.5)
            c.shield = max(c.shield, 120.0)

    def _ksante_dash(self, c: ChampionState, opp: ChampionState, step_dist: float, *, defensive: bool = False) -> None:
        if c.is_dead or c.suppress_rem > 0.0:
            return
        fwd = self._dir_forward(c.side)
        old_pos, old_lat = c.pos, c.lat
        lat_sign = -1.0 if opp.lat >= c.lat else 1.0
        if defensive or opp.e_spin_rem > 0.0:
            c.pos = max(0.03, min(0.97, c.pos - step_dist * fwd))
            c.lat = max(-0.90, min(0.90, c.lat + 0.30 * lat_sign))
        elif not opp.is_dead:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            d = math.hypot(dx, dy)
            if d > 1e-6:
                mv = min(step_dist, max(0.0, d - MELEE_RANGE * 0.7))
                c.pos = max(0.03, min(0.97, c.pos + (dx / d) * mv))
                c.lat = max(-0.90, min(0.90, c.lat + ((dy / d) * mv) / (LANE_WIDTH_NORM * 0.5)))
        c.in_bush = bush_index(c.pos, c.lat) >= 0
        if not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)
        self._log_replay_event({
            "type": "dash",
            "side": c.side,
            "from": round(old_pos, 4),
            "from_lat": round(old_lat, 3),
            "to": round(c.pos, 4),
            "to_lat": round(c.lat, 3),
        })

    def _cast_q_ksante(self, c: ChampionState, opp: ChampionState) -> None:
        if c.resource < c.kit.q_cost:
            return
        c.resource -= c.kit.q_cost
        base_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
        c.q_cd = base_cd * (0.65 if c.ksante_all_out_rem > 0.0 else 1.0)
        is_q3 = c.ksante_q_stacks >= 2
        if is_q3:
            c.ksante_q_stacks = 0
            c.ksante_q_window = 0.0
        else:
            c.ksante_q_stacks += 1
            c.ksante_q_window = 6.0

        dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
        if not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)

        hit = False
        if not opp.is_dead and dist <= (KSANTE_Q_RANGE + (0.010 if is_q3 else 0.0)):
            hit = True
            raw = 50.0 + 25.0 * (c.q_rank - 1) + 0.35 * c.total_ad() + 0.30 * (c.bonus_armor() + c.bonus_mr())
            dealt = self._deal_damage_to_champ(
                c.side,
                opp,
                raw,
                damage_type="physical",
                armor_pen_pct=0.20 if c.ksante_all_out_rem > 0.0 else 0.0,
            )
            if c.ksante_all_out_rem > 0.0 and dealt > 0.0:
                c.hp = min(c.max_hp, c.hp + dealt * 0.10)
            c.ksante_mark_rem = 4.0
            ten = 0.90 if opp.runes.shard_defense == "tenacity" else 1.0
            opp.slow_rem = max(opp.slow_rem, 0.6 * ten)
            if is_q3:
                opp.suppress_rem = max(opp.suppress_rem, 0.45 * ten)
                dx = c.pos - opp.pos
                if abs(dx) > 1e-4:
                    opp.pos = max(0.03, min(0.97, opp.pos + math.copysign(min(0.010, abs(dx)), dx)))

        minion_dmg = 55.0 + 20.0 * (c.q_rank - 1) + 0.25 * (c.bonus_armor() + c.bonus_mr())
        for m in self.minions:
            if m.side != c.side and dist_2d(m.pos, m.lat, c.pos, c.lat) <= KSANTE_Q_RANGE:
                m.hp -= minion_dmg
                if m.hp <= 0.0:
                    self._award_minion_death(m, killer_side=c.side)

        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "Q3" if is_q3 else "Q",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos, 4),
            "tlat": round(opp.lat, 3),
            "hit": hit,
        })

    def _cast_w_ksante(self, c: ChampionState, opp: ChampionState) -> None:
        c.w_dr_rem = 1.0
        defensive = (c.hp / max(1.0, c.max_hp)) < 0.35 or opp.e_spin_rem > 0.0
        self._ksante_dash(c, opp, 0.014, defensive=defensive)
        hit = False
        if not defensive and not opp.is_dead and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= 0.036:
            hit = True
            raw = (
                40.0
                + 20.0 * (c.w_rank - 1)
                + 0.40 * (c.bonus_armor() + c.bonus_mr())
                + 0.05 * opp.max_hp
            )
            dealt = self._deal_damage_to_champ(
                c.side,
                opp,
                raw,
                damage_type="physical",
                armor_pen_pct=0.20 if c.ksante_all_out_rem > 0.0 else 0.0,
            )
            if c.ksante_all_out_rem > 0.0 and dealt > 0.0:
                c.hp = min(c.max_hp, c.hp + dealt * 0.10)
            c.ksante_mark_rem = 4.0
            ten = 0.90 if opp.runes.shard_defense == "tenacity" else 1.0
            opp.suppress_rem = max(opp.suppress_rem, 0.50 * ten)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "W",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "hit": hit,
        })

    def _cast_e_ksante(self, c: ChampionState, opp: ChampionState) -> None:
        c.w_shield_rem = 2.0
        c.shield = max(c.shield, 50.0 + 30.0 * (c.e_rank - 1) + 0.08 * c.bonus_hp())
        defensive = (c.hp / max(1.0, c.max_hp)) < 0.45 or opp.e_spin_rem > 0.0
        self._ksante_dash(c, opp, 0.018, defensive=defensive)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "E",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
        })

    def _cast_r_ksante(self, c: ChampionState, opp: ChampionState) -> None:
        if c.resource < c.kit.r_cost or dist_2d(c.pos, c.lat, opp.pos, opp.lat) > R_KSANTE_RANGE:
            return
        self._face_target(c, opp.pos, opp.lat)
        c.resource -= c.kit.r_cost
        c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
        res_pool = c.bonus_armor() + c.bonus_mr()
        c.ksante_all_out_rem = 12.0
        c.ksante_r_bonus_ad = 12.0 * c.r_rank + 0.35 * res_pool
        c.max_hp = c.computed_max_hp()
        c.hp = min(c.hp, c.max_hp)
        c.q_cd = 0.0
        c.ksante_mark_rem = 4.0

        from_pos, from_lat = c.pos, c.lat
        fwd = self._dir_forward(c.side)
        opp.pos = max(0.05, min(0.95, opp.pos + 0.025 * fwd))
        c.pos = max(0.04, min(0.96, opp.pos - 0.012 * fwd))
        c.lat = opp.lat
        c.in_bush = bush_index(c.pos, c.lat) >= 0
        opp.suppress_rem = max(opp.suppress_rem, 0.50)

        raw = 80.0 + 40.0 * (c.r_rank - 1) + 0.65 * c.total_ad()
        dealt = self._deal_damage_to_champ(
            c.side,
            opp,
            raw,
            damage_type="physical",
            armor_pen_pct=0.20,
        )
        c.hp = min(c.max_hp, c.hp + dealt * 0.10)
        self._try_cast_ignite(c, opp)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "R",
            "pos": round(from_pos, 4),
            "lat": round(from_lat, 3),
            "tx": round(c.pos, 4),
            "tlat": round(c.lat, 3),
            "hit": True,
        })

    def _aatrox_vamp_heal(self, c: ChampionState, dealt: float) -> None:
        if c.champion_key != "Aatrox" or c.e_rank <= 0 or dealt <= 0.0:
            return
        vamp_pct = 0.16 + 0.02 * (c.e_rank - 1)
        r_mult = (1.25 + 0.10 * max(0, c.r_rank - 1)) if c.aatrox_r_rem > 0.0 else 1.0
        gw_mult = 0.60 if c.grievous_rem > 0.0 else 1.0
        c.hp = min(c.max_hp, c.hp + dealt * vamp_pct * r_mult * gw_mult)

    def _cast_q_aatrox(self, c: ChampionState, opp: ChampionState) -> None:
        stage = max(0, min(2, c.aatrox_q_stage))
        q_ranges = (AATROX_Q1_RANGE, AATROX_Q2_RANGE, AATROX_Q3_RANGE)
        sweet_mins = (0.036, 0.028, 0.0)
        sweet_maxs = (AATROX_Q1_RANGE, AATROX_Q2_RANGE, 0.026)
        stage_mults = (1.0, 1.25, 1.50)

        q_range = q_ranges[stage]
        stage_mult = stage_mults[stage]
        if stage < 2:
            c.aatrox_q_stage = stage + 1
            c.aatrox_q_window = 4.0
            c.q_cd = 0.85
        else:
            c.aatrox_q_stage = 0
            c.aatrox_q_window = 0.0
            c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()

        dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
        ref_pos, ref_lat = opp.pos, opp.lat
        if stage == 0 and getattr(self, "_subtick_start_pos", None):
            ref_pos, ref_lat = self._subtick_start_pos[1 - c.side]
        if not opp.is_dead:
            self._face_target(c, ref_pos, ref_lat)

        base_dmg = (10.0 + 15.0 * (c.q_rank - 1)) + (0.60 + 0.05 * (c.q_rank - 1)) * c.total_ad()
        hit = False
        sweet_spot = False
        q1_aligned = True
        if stage == 0 and not opp.is_dead and getattr(self, "_subtick_start_pos", None):
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            cos_f = math.cos(c.facing)
            sin_f = math.sin(c.facing)
            fwd_proj = dx * cos_f + dy * sin_f
            perp_dist = abs(-dx * sin_f + dy * cos_f)
            q1_aligned = (-0.006 <= fwd_proj <= q_range) and (perp_dist <= 0.022)
        if not opp.is_dead and dist <= q_range and q1_aligned:
            hit = True
            sweet_spot = sweet_mins[stage] <= dist <= sweet_maxs[stage]
            raw = base_dmg * stage_mult * (1.50 if sweet_spot else 1.0)
            dealt = self._deal_damage_to_champ(c.side, opp, raw, damage_type="physical")
            self._aatrox_vamp_heal(c, dealt)
            c.aatrox_passive_cd = max(0.0, c.aatrox_passive_cd - (4.0 if sweet_spot else 2.0))
            if sweet_spot:
                ten = 0.90 if opp.runes.shard_defense == "tenacity" else 1.0
                opp.suppress_rem = max(opp.suppress_rem, 0.25 * ten)
                opp.slow_rem = max(opp.slow_rem, 0.35 * ten)

        minion_dmg = 0.55 * base_dmg * stage_mult
        for m in self.minions:
            if m.side != c.side and dist_2d(m.pos, m.lat, c.pos, c.lat) <= q_range:
                m.hp -= minion_dmg
                if m.hp <= 0.0:
                    self._award_minion_death(m, killer_side=c.side)

        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": ("Q1", "Q2", "Q3")[stage],
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos, 4),
            "tlat": round(opp.lat, 3),
            "hit": hit,
            "sweet_spot": sweet_spot,
        })

    def _cast_w_aatrox(self, c: ChampionState, opp: ChampionState) -> None:
        hit = False
        if not opp.is_dead:
            self._face_target(c, opp.pos, opp.lat)
        dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
        if not opp.is_dead and dist <= AATROX_W_RANGE:
            hit = True
            raw = 30.0 + 10.0 * (c.w_rank - 1) + 0.40 * c.total_ad()
            dealt = self._deal_damage_to_champ(c.side, opp, raw, damage_type="physical")
            self._aatrox_vamp_heal(c, dealt)
            c.aatrox_passive_cd = max(0.0, c.aatrox_passive_cd - 2.0)
            ten = 0.90 if opp.runes.shard_defense == "tenacity" else 1.0
            opp.slow_rem = max(opp.slow_rem, 1.5 * ten)
            c.aatrox_w_tether_rem = 1.5
            c.aatrox_w_anchor_pos = opp.pos
        if (c.hp / max(1.0, c.max_hp)) < 0.45 and not opp.is_dead:
            dx = opp.pos - c.pos
            c.pos = max(0.04, min(0.96, c.pos - math.copysign(0.008, dx if abs(dx) > 1e-4 else self._dir_forward(c.side))))
            c.in_bush = bush_index(c.pos, c.lat) >= 0
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "W",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos, 4),
            "tlat": round(opp.lat, 3),
            "hit": hit,
        })

    def _cast_e_aatrox(self, c: ChampionState, opp: ChampionState) -> None:
        aa_reset = c.aa_cd > 0.05
        c.aa_cd = 0.0
        from_pos, from_lat = c.pos, c.lat
        defensive = (c.hp / max(1.0, c.max_hp)) < 0.35 or opp.e_spin_rem > 0.0
        if not opp.is_dead:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            dist = math.hypot(dx, dy)
            if defensive:
                dir_x = -self._dir_forward(c.side) if abs(dx) < 1e-5 else -dx / max(1e-6, dist)
                step = AATROX_E_DASH
                c.pos = max(0.04, min(0.96, c.pos + dir_x * step))
            else:
                target_dist = (0.045, 0.038, 0.020)[max(0, min(2, c.aatrox_q_stage))]
                delta = dist - target_dist
                step = max(-AATROX_E_DASH, min(AATROX_E_DASH, delta))
                if dist > 1e-5:
                    c.pos = max(0.04, min(0.96, c.pos + (dx / dist) * step))
                    lat_step = max(-0.20, min(0.20, (opp.lat - c.lat) * 0.4))
                    c.lat = max(-1.0, min(1.0, c.lat + lat_step))
                self._face_target(c, opp.pos, opp.lat)
        else:
            c.pos = max(0.04, min(0.96, c.pos + self._dir_forward(c.side) * AATROX_E_DASH))
        c.in_bush = bush_index(c.pos, c.lat) >= 0
        self._log_replay_event({
            "type": "dash",
            "side": c.side,
            "from": round(from_pos, 4),
            "from_lat": round(from_lat, 3),
            "to": round(c.pos, 4),
            "to_lat": round(c.lat, 3),
        })
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "E",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "aa_reset": aa_reset,
        })

    def _cast_r_aatrox(self, c: ChampionState, opp: ChampionState) -> None:
        c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
        c.aatrox_r_rem = 10.0
        for m in self.minions:
            if m.side != c.side and m.aggro_target == "champ":
                m.aggro_target = "minion"
                m.aggro_timer = 0.0
        self._try_cast_ignite(c, opp)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "R",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos, 4),
            "tlat": round(opp.lat, 3),
            "hit": True,
        })

    def _cast_q_teemo(self, c: ChampionState, opp: ChampionState) -> None:
        if c.resource < c.kit.q_cost or opp.is_dead:
            return
        dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
        if dist > TEEMO_Q_RANGE:
            return
        c.resource -= c.kit.q_cost
        c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
        self._face_target(c, opp.pos, opp.lat)
        raw = 80.0 + 45.0 * (c.q_rank - 1) + 0.70 * c.total_ap()
        self._deal_damage_to_champ(c.side, opp, raw, damage_type="magic")
        ten = 0.90 if opp.runes.shard_defense == "tenacity" else 1.0
        blind_dur = (2.0 + 0.25 * (c.q_rank - 1)) * ten
        opp.blind_rem = max(opp.blind_rem, blind_dur)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "Q",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos, 4),
            "tlat": round(opp.lat, 3),
            "hit": True,
            "blind": round(blind_dur, 2),
        })

    def _cast_w_teemo(self, c: ChampionState) -> None:
        c.teemo_w_active_rem = 3.0
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "W",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
        })

    def _cast_r_teemo(self, c: ChampionState, opp: ChampionState) -> None:
        if c.resource < c.kit.r_cost:
            return
        c.resource -= c.kit.r_cost
        c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
        fwd = self._dir_forward(c.side)
        if not opp.is_dead:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            d = math.hypot(dx, dy)
            throw_d = min(TEEMO_R_RANGE, max(0.014, d * 0.75))
            if d > 1e-5:
                t_pos = max(0.12, min(0.88, c.pos + (dx / d) * throw_d))
                t_lat = max(-0.85, min(0.85, c.lat + ((dy / d) * throw_d) / (LANE_WIDTH_NORM * 0.5)))
            else:
                t_pos = max(0.12, min(0.88, c.pos + fwd * 0.02))
                t_lat = c.lat
            self._face_target(c, t_pos, t_lat)
        else:
            t_pos = max(0.12, min(0.88, c.pos + fwd * 0.025))
            t_lat = c.lat
        own_traps = [tr for tr in self.traps if tr.side == c.side]
        if len(own_traps) >= 4:
            self.traps.remove(own_traps[0])
        trap = TrapEntity(
            uid=self.next_trap_uid,
            side=c.side,
            pos=t_pos,
            lat=t_lat,
            rank=max(1, c.r_rank),
            ap=c.total_ap(),
            rem=180.0,
            arm_timer=1.0,
        )
        self.next_trap_uid += 1
        self.traps.append(trap)
        self._try_cast_ignite(c, opp)
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "R",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(t_pos, 4),
            "tlat": round(t_lat, 3),
            "hit": True,
        })

    def _cast_q(self, c: ChampionState, opp: ChampionState) -> None:
        if c.q_rank <= 0 or c.q_cd > 0.0 or c.silence_rem > 0.0:
            return
        if c.champion_key == "KSante":
            self._cast_q_ksante(c, opp)
            return
        if c.champion_key == "Aatrox":
            self._cast_q_aatrox(c, opp)
            return
        if c.champion_key == "Teemo":
            self._cast_q_teemo(c, opp)
            return
        if c.champion_key == "Garen":
            if c.resource < c.kit.q_cost:
                return
            c.resource -= c.kit.q_cost
            c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
            dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
            c.slow_rem = 0.0
            hit = False
            missed = False
            if not opp.is_dead:
                self._face_target(c, opp.pos, opp.lat)
            aa_reset = False
            if dist <= GAREN_Q_RANGE and not opp.is_dead:
                aa_reset = c.aa_cd > 0.05
                if c.blind_rem > 0.0:
                    missed = True
                else:
                    hit = True
                    raw = 30.0 + 30.0 * (c.q_rank - 1) + 1.50 * c.total_ad()
                    self._deal_damage_to_champ(c.side, opp, raw, damage_type="physical", is_aa=True)
                    ten = 0.90 if opp.runes.shard_defense == "tenacity" else 1.0
                    opp.silence_rem = max(opp.silence_rem, 1.5 * ten)
                c.aa_cd = 1.0 / max(0.5, c.attack_speed())
                c.last_aa_target = "champ"
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "Q",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
                "tx": round(opp.pos, 4),
                "tlat": round(opp.lat, 3),
                "hit": hit,
                "missed": missed,
                "aa_reset": aa_reset,
            })
            return

        # Ambessa Q1 -> Q2
        is_q2 = c.ambessa_q2_window > 0.0
        if not is_q2 and c.resource < c.kit.q_cost:
            return
        if is_q2:
            c.ambessa_q2_window = 0.0
            c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
        else:
            c.resource -= c.kit.q_cost
            c.q_cd = 1.0
            c.ambessa_q2_window = 3.5

        c.ambessa_passive_charges = min(3, c.ambessa_passive_charges + 1)
        dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
        ref_pos, ref_lat = opp.pos, opp.lat
        if is_q2 and getattr(self, "_subtick_start_pos", None):
            ref_pos, ref_lat = self._subtick_start_pos[1 - c.side]
        if not opp.is_dead:
            self._face_target(c, ref_pos, ref_lat)

        hit = False
        sweet_spot = False
        if is_q2 and not opp.is_dead:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            cos_f = math.cos(c.facing)
            sin_f = math.sin(c.facing)
            fwd_proj = dx * cos_f + dy * sin_f
            perp_dist = abs(-dx * sin_f + dy * cos_f)
            q2_hit = (-0.006 <= fwd_proj <= AMBESSA_Q2_RANGE) and (perp_dist <= 0.022)
        else:
            q2_hit = False

        if not opp.is_dead and ((is_q2 and q2_hit) or (not is_q2 and dist <= AMBESSA_Q1_RANGE)):
            hit = True
            if is_q2:
                raw = (
                    70.0
                    + 35.0 * (c.q_rank - 1)
                    + 0.90 * c.bonus_ad()
                    + (0.045 + 0.01 * c.q_rank) * opp.max_hp
                )
            else:
                sweet_spot = dist >= 0.028
                raw = (
                    48.0
                    + 24.0 * (c.q_rank - 1)
                    + 0.65 * c.bonus_ad()
                    + 0.035 * opp.max_hp
                ) * (1.20 if sweet_spot else 1.0)
            dealt = self._deal_damage_to_champ(
                c.side,
                opp,
                raw,
                damage_type="physical",
                armor_pen_pct=0.12 * c.ambessa_r_passive,
            )
            if c.ambessa_r_passive > 0:
                c.hp = min(c.max_hp, c.hp + dealt * 0.10)
            if is_q2:
                self._apply_eclipse_proc(c, opp)
        for m in self.minions:
            if m.side != c.side and dist_2d(m.pos, m.lat, c.pos, c.lat) <= AMBESSA_Q1_RANGE:
                m.hp -= 52.0 + 22.0 * (c.q_rank - 1) + 0.55 * c.bonus_ad()
        self._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "Q2" if is_q2 else "Q1",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(ref_pos, 4),
            "tlat": round(ref_lat, 3),
            "facing": round(c.facing, 3),
            "hit": hit,
            "sweet_spot": sweet_spot,
        })
        self._ambessa_passive_dash(c, opp)

    def _cast_w(self, c: ChampionState) -> None:
        if c.w_rank <= 0 or c.w_cd > 0.0 or c.silence_rem > 0.0:
            return
        if c.resource < c.kit.w_cost:
            return
        c.resource -= c.kit.w_cost
        c.w_cd = c.kit.w_cd[c.w_rank - 1] * c.cdr_mult()

        if c.champion_key == "Garen":
            c.w_dr_rem = 4.0
            c.w_shield_rem = 2.5
            c.shield = max(c.shield, 65.0 + 20.0 * (c.w_rank - 1) + 0.18 * c.bonus_hp())
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "W",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
            })
        elif c.champion_key == "KSante":
            self._cast_w_ksante(c, self.champs[1 - c.side])
        elif c.champion_key == "Aatrox":
            self._cast_w_aatrox(c, self.champs[1 - c.side])
        elif c.champion_key == "Teemo":
            self._cast_w_teemo(c)
        else:
            c.ambessa_passive_charges = min(3, c.ambessa_passive_charges + 1)
            c.w_shield_rem = 1.5
            c.w_counter_ready = True
            c.shield = max(c.shield, 75.0 + 30.0 * (c.w_rank - 1) + 1.40 * c.bonus_ad())
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "W",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
            })
            self._ambessa_passive_dash(c, self.champs[1 - c.side])

    def _cast_e(self, c: ChampionState, opp: ChampionState) -> None:
        if c.e_rank <= 0 or c.e_cd > 0.0 or c.silence_rem > 0.0:
            return
        if c.resource < c.kit.e_cost:
            return
        c.resource -= c.kit.e_cost
        c.e_cd = c.kit.e_cd[c.e_rank - 1] * c.cdr_mult()

        if c.champion_key == "Garen":
            c.e_spin_rem = 3.0
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "E",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
            })
        elif c.champion_key == "KSante":
            self._cast_e_ksante(c, opp)
        elif c.champion_key == "Aatrox":
            self._cast_e_aatrox(c, opp)
        elif c.champion_key == "Teemo":
            # Toxic Shot is passive-only; EXTENDED_E represents sustained ranged kiting pressure
            return
        else:
            c.ambessa_passive_charges = min(3, c.ambessa_passive_charges + 1)
            hit = False
            if dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= AMBESSA_E_RANGE and not opp.is_dead:
                hit = True
                raw = 55.0 + 28.0 * (c.e_rank - 1) + 0.65 * c.bonus_ad()
                dealt = self._deal_damage_to_champ(
                    c.side,
                    opp,
                    raw,
                    damage_type="physical",
                    armor_pen_pct=0.12 * c.ambessa_r_passive,
                )
                opp.slow_rem = max(opp.slow_rem, 1.5 * (0.90 if opp.runes.shard_defense == "tenacity" else 1.0))
                if c.ambessa_r_passive > 0:
                    c.hp = min(c.max_hp, c.hp + dealt * 0.10)
                self._apply_eclipse_proc(c, opp)
            for m in self.minions:
                if m.side != c.side and dist_2d(m.pos, m.lat, c.pos, c.lat) <= AMBESSA_E_RANGE:
                    m.hp -= 50.0 + 22.0 * (c.e_rank - 1) + 0.50 * c.bonus_ad()
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "E",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
                "hit": hit,
            })
            self._ambessa_passive_dash(c, opp)

    def _try_cast_ignite(self, c: ChampionState, opp: ChampionState) -> None:
        if (
            c.summoner_spell == "ignite"
            and c.ignite_cd <= 0.0
            and not opp.is_dead
            and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= 0.065
            and (opp.hp / max(1.0, opp.max_hp)) < 0.45
        ):
            c.ignite_cd = 180.0
            opp.ignite_dot_rem = 5.0
            opp.ignite_dps = (70.0 + 20.0 * c.level) / 5.0
            opp.grievous_rem = 5.0

    def _cast_r(self, c: ChampionState, opp: ChampionState) -> None:
        if c.r_rank <= 0 or c.r_cd > 0.0 or c.silence_rem > 0.0 or opp.is_dead:
            return
        dist = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
        if c.champion_key == "Garen":
            if dist > GAREN_R_RANGE:
                return
            self._face_target(c, opp.pos, opp.lat)
            c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
            missing_hp = max(0.0, opp.max_hp - opp.hp)
            raw = 150.0 + 150.0 * (c.r_rank - 1) + (0.25 + 0.05 * (c.r_rank - 1)) * missing_hp
            tx, tlat = opp.pos, opp.lat
            self._deal_damage_to_champ(c.side, opp, raw, damage_type="true")
            self._try_cast_ignite(c, opp)
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "R",
                "pos": round(c.pos, 4),
                "lat": round(c.lat, 3),
                "tx": round(tx, 4),
                "tlat": round(tlat, 3),
                "hit": True,
            })
        elif c.champion_key == "KSante":
            self._cast_r_ksante(c, opp)
        elif c.champion_key == "Aatrox":
            if dist <= 0.14:
                self._cast_r_aatrox(c, opp)
        elif c.champion_key == "Teemo":
            if dist <= 0.14:
                self._cast_r_teemo(c, opp)
        else:
            if dist > R_AMBESSA_RANGE:
                return
            self._face_target(c, opp.pos, opp.lat)
            c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
            c.ambessa_r_passive = max(c.ambessa_r_passive, c.r_rank)
            c.ambessa_passive_charges = min(3, c.ambessa_passive_charges + 1)
            from_pos, from_lat = c.pos, c.lat
            # Dash right behind/onto opponent in 2D
            c.pos = opp.pos - 0.01 * self._dir_forward(c.side)
            c.lat = opp.lat
            c.in_bush = bush_index(c.pos, c.lat) >= 0
            opp.suppress_rem = max(opp.suppress_rem, 0.75)
            raw = 125.0 + 100.0 * (c.r_rank - 1) + 0.80 * c.bonus_ad()
            dealt = self._deal_damage_to_champ(
                c.side,
                opp,
                raw,
                damage_type="physical",
                armor_pen_pct=0.12 * c.ambessa_r_passive,
            )
            c.hp = min(c.max_hp, c.hp + dealt * 0.15)
            self._try_cast_ignite(c, opp)
            self._apply_eclipse_proc(c, opp)
            self._log_replay_event({
                "type": "cast",
                "side": c.side,
                "skill": "R",
                "pos": round(from_pos, 4),
                "lat": round(from_lat, 3),
                "tx": round(c.pos, 4),
                "tlat": round(c.lat, 3),
                "hit": True,
            })

    def _perform_aa(
        self,
        c: ChampionState,
        target_champ: ChampionState | None,
        target_minion: MinionEntity | None,
        dt: float,
        *,
        last_hit_execute: bool = False,
    ) -> None:
        if c.aa_cd > 0.0 or c.suppress_rem > 0.0 or c.e_spin_rem > 0.0:
            return
        base_range = c.aa_range()
        if target_champ is not None and not target_champ.is_dead:
            if dist_2d(c.pos, c.lat, target_champ.pos, target_champ.lat) <= base_range:
                self._face_target(c, target_champ.pos, target_champ.lat)
                tx, tlat = target_champ.pos, target_champ.lat
                if c.blind_rem > 0.0:
                    c.aa_cd = 1.0 / max(0.5, c.attack_speed())
                    c.last_aa_target = "champ"
                    self._log_replay_event({
                        "type": "aa",
                        "side": c.side,
                        "pos": round(c.pos, 4),
                        "lat": round(c.lat, 3),
                        "tx": round(tx, 4),
                        "tlat": round(tlat, 3),
                        "empowered": False,
                        "ranged": c.is_ranged(),
                        "target": "champ",
                        "missed": True,
                        "dmg": 0.0,
                    })
                    return
                emp = (
                    (c.champion_key == "Ambessa" and c.ambessa_passive_charges > 0)
                    or (c.champion_key == "KSante" and c.ksante_mark_rem > 0.0)
                    or (c.champion_key == "Aatrox" and c.aatrox_passive_cd <= 0.0)
                    or (c.champion_key == "Teemo" and c.e_rank > 0)
                )
                raw = c.total_ad()
                armor_pen = 0.0
                aatrox_passive_bonus = 0.0
                if c.champion_key == "Ambessa":
                    armor_pen = 0.12 * c.ambessa_r_passive
                    if emp:
                        raw += 18.0 + 4.5 * c.level + 0.35 * c.bonus_ad()
                        c.ambessa_passive_charges = max(0, c.ambessa_passive_charges - 1)
                        c.resource = min(c.max_resource, c.resource + 55.0)
                elif c.champion_key == "KSante":
                    if c.ksante_all_out_rem > 0.0:
                        armor_pen = 0.20
                    if c.ksante_mark_rem > 0.0:
                        mark_pct = 0.02 if c.ksante_all_out_rem > 0.0 else 0.015
                        raw += 15.0 + 3.0 * c.level + mark_pct * target_champ.max_hp
                        c.ksante_mark_rem = 0.0
                elif c.champion_key == "Aatrox":
                    if emp:
                        aatrox_passive_bonus = (0.04 + 0.004 * (c.level - 1)) * target_champ.max_hp
                        raw += aatrox_passive_bonus
                        c.aatrox_passive_cd = max(12.0, 22.0 - 0.6 * (c.level - 1))
                    else:
                        c.aatrox_passive_cd = max(0.0, c.aatrox_passive_cd - 2.0)
                if c.has_item(6662) and c.iceborn_cd <= 0.0:
                    raw += lol_stat_at_level(c.stats.ad, c.stats.ad_per_level, c.level)
                    c.iceborn_cd = 2.0
                    target_champ.slow_rem = max(target_champ.slow_rem, 1.2)
                dealt = self._deal_damage_to_champ(
                    c.side,
                    target_champ,
                    raw,
                    damage_type="physical",
                    is_aa=True,
                    armor_pen_pct=armor_pen,
                )
                if c.champion_key == "Teemo" and not target_champ.is_dead:
                    ap = c.total_ap()
                    onhit_magic = (14.0 + 13.0 * (c.e_rank - 1) + 0.30 * ap) if c.e_rank > 0 else 0.0
                    if c.has_item(3115):
                        onhit_magic += 15.0 + 0.15 * ap
                    if onhit_magic > 0.0:
                        dealt += self._deal_damage_to_champ(
                            c.side,
                            target_champ,
                            onhit_magic,
                            damage_type="magic",
                            trigger_runes=False,
                        )
                    if c.e_rank > 0 and not target_champ.is_dead:
                        e_dps = 6.0 + 6.0 * (c.e_rank - 1) + 0.10 * ap
                        target_champ.poison_dot_rem = max(target_champ.poison_dot_rem, 4.0)
                        target_champ.poison_dps = max(target_champ.poison_dps, e_dps)
                if c.champion_key == "KSante" and c.ksante_all_out_rem > 0.0 and dealt > 0.0:
                    c.hp = min(c.max_hp, c.hp + dealt * 0.10)
                if c.champion_key == "Aatrox" and dealt > 0.0:
                    self._aatrox_vamp_heal(c, dealt)
                    if aatrox_passive_bonus > 0.0:
                        r_mult = (1.25 + 0.10 * max(0, c.r_rank - 1)) if c.aatrox_r_rem > 0.0 else 1.0
                        gw_mult = 0.60 if c.grievous_rem > 0.0 else 1.0
                        p_dealt = dealt * (aatrox_passive_bonus / max(1.0, raw))
                        c.hp = min(c.max_hp, c.hp + 0.80 * p_dealt * r_mult * gw_mult)
                lifesteal = sum(ITEMS[iid].lifesteal for iid in c.items if iid in ITEMS)
                if lifesteal > 0.0:
                    heal = dealt * lifesteal * (0.6 if c.grievous_rem > 0.0 else 1.0)
                    c.hp = min(c.max_hp, c.hp + heal)
                c.aa_cd = 1.0 / max(0.5, c.attack_speed())
                c.last_aa_target = "champ"
                self._log_replay_event({
                    "type": "aa",
                    "side": c.side,
                    "pos": round(c.pos, 4),
                    "lat": round(c.lat, 3),
                    "tx": round(tx, 4),
                    "tlat": round(tlat, 3),
                    "empowered": emp,
                    "ranged": c.is_ranged(),
                    "target": "champ",
                    "dmg": round(dealt, 1),
                })
                return

        if target_minion is not None and target_minion.hp > 0.0:
            reach = base_range + (0.014 if last_hit_execute else 0.008)
            if dist_2d(c.pos, c.lat, target_minion.pos, target_minion.lat) <= reach:
                self._face_target(c, target_minion.pos, target_minion.lat)
                if c.blind_rem > 0.0:
                    c.aa_cd = 1.0 / max(0.5, c.attack_speed())
                    c.last_aa_target = "minion"
                    self._log_replay_event({
                        "type": "aa",
                        "side": c.side,
                        "pos": round(c.pos, 4),
                        "lat": round(c.lat, 3),
                        "tx": round(target_minion.pos, 4),
                        "tlat": round(target_minion.lat, 3),
                        "empowered": False,
                        "ranged": c.is_ranged(),
                        "target": "minion",
                        "missed": True,
                        "dmg": 0.0,
                    })
                    return
                emp = (c.ambessa_passive_charges > 0) or (c.champion_key == "Teemo" and c.e_rank > 0)
                dmg = c.total_ad()
                if c.champion_key == "Ambessa" and c.ambessa_passive_charges > 0:
                    dmg += 18.0 + 4.5 * c.level
                    c.ambessa_passive_charges = max(0, c.ambessa_passive_charges - 1)
                    c.resource = min(c.max_resource, c.resource + 55.0)
                elif c.champion_key == "Teemo" and c.e_rank > 0:
                    dmg += 14.0 + 13.0 * (c.e_rank - 1) + 0.30 * c.total_ap()
                if last_hit_execute and target_minion.hp <= dmg * 1.45 + 15.0:
                    dmg = max(dmg, target_minion.hp)
                target_minion.hp -= dmg
                c.aa_cd = 1.0 / max(0.5, c.attack_speed())
                c.last_aa_target = "minion"
                self._log_replay_event({
                    "type": "aa",
                    "side": c.side,
                    "pos": round(c.pos, 4),
                    "lat": round(c.lat, 3),
                    "tx": round(target_minion.pos, 4),
                    "tlat": round(target_minion.lat, 3),
                    "empowered": emp,
                    "ranged": c.is_ranged(),
                    "target": "minion",
                    "dmg": round(dmg, 1),
                })
                if target_minion.hp <= 0.0:
                    self._award_minion_death(target_minion, killer_side=c.side)

    def _resolve_minion_block(
        self,
        c: ChampionState,
        old_pos: float,
        old_lat: float,
        new_pos: float,
        new_lat: float,
    ) -> tuple[float, float]:
        # Garen E (Judgment) grants Ghosting, ignoring minion unit collision
        if c.e_spin_rem > 0.0 or not (0.20 <= new_pos <= 0.80):
            return new_pos, new_lat
        hits = [
            m
            for m in self.minions
            if m.hp > 0.0 and dist_2d(m.pos, m.lat, new_pos, new_lat) <= MINION_BODY_RADIUS
        ]
        if not hits:
            return new_pos, new_lat
        drag = max(0.62, 1.0 - 0.16 * len(hits))
        adj_pos = old_pos + (new_pos - old_pos) * drag
        nearest_m = min(hits, key=lambda m: dist_2d(m.pos, m.lat, new_pos, new_lat))
        lat_sign = 1.0 if new_lat >= nearest_m.lat else -1.0
        adj_lat = max(-0.95, min(0.95, new_lat + 0.14 * lat_sign * len(hits)))
        return max(0.03, min(0.97, adj_pos)), adj_lat

    def _execute_champ_intent(self, c: ChampionState, opp: ChampionState, action: int, dt: float) -> None:
        if c.is_dead:
            return

        c.action_counts[action] = c.action_counts.get(action, 0) + 1
        fwd = self._dir_forward(c.side)
        enemy_turret = self.turrets[1 - c.side]
        own_turret = self.turrets[c.side]

        if c.tp_channel > 0.0:
            return

        if action == Action.RECALL:
            if c.at_fountain():
                self._complete_recall_and_shop(c, from_channel=False)
                return
            if c.recall_channel <= 0.0:
                c.recall_channel = 8.0
            return
        elif c.recall_channel > 0.0:
            c.recall_channel = 0.0

        if action == Action.TELEPORT_LANE:
            if c.summoner_spell == "tp" and c.at_fountain() and c.tp_cd <= 0.0:
                c.tp_cd = 300.0
                c.tp_channel = 4.0
                return

        if c.suppress_rem > 0.0:
            return

        move_step = c.move_speed_norm() * dt
        safe_anchor = own_turret.pos + fwd * 0.06
        wave_enemy = self._target_enemy_minion(c, low_hp_first=True)
        nearest_ally_minion = min(
            (m for m in self.minions if m.side == c.side and m.hp > 0.0),
            key=lambda m: self._s_self(m.pos, c.side),
            default=None,
        )
        front_ally_minion = max(
            (m for m in self.minions if m.side == c.side and m.hp > 0.0),
            key=lambda m: self._s_self(m.pos, c.side),
            default=None,
        )
        max_safe_under_turret = enemy_turret.pos - fwd * (TURRET_RANGE + 0.015)
        lane_wait_pos = 0.45 if c.side == 0 else 0.55

        def _clamp_lane_safe(pos_val: float) -> float:
            if enemy_turret.hp <= 0.0:
                return pos_val
            if c.side == 0:
                cap = max_safe_under_turret
                if not opp.is_dead:
                    wave_cap = max(lane_wait_pos, (front_ally_minion.pos + 0.03) if front_ally_minion is not None else lane_wait_pos)
                    cap = min(cap, wave_cap)
                return min(pos_val, cap)
            else:
                cap = max_safe_under_turret
                if not opp.is_dead:
                    wave_cap = min(lane_wait_pos, (front_ally_minion.pos - 0.03) if front_ally_minion is not None else lane_wait_pos)
                    cap = max(cap, wave_cap)
                return max(pos_val, cap)

        def _move_toward_2d(target_pos: float, target_lat: float = 0.0) -> None:
            old_pos, old_lat = c.pos, c.lat
            dx = target_pos - c.pos
            dy = (target_lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            dist = math.hypot(dx, dy)
            if dist > 1e-6:
                c.facing = math.atan2(dy, dx)
                if dist <= move_step:
                    next_pos = target_pos
                    next_lat = target_lat
                else:
                    scale = move_step / dist
                    next_pos = c.pos + dx * scale
                    next_lat = c.lat + (dy * scale) / (LANE_WIDTH_NORM * 0.5)
                c.pos, c.lat = self._resolve_minion_block(c, old_pos, old_lat, next_pos, next_lat)
            c.pos = max(0.03, min(0.97, c.pos))
            c.lat = max(-0.95, min(0.95, c.lat))
            act_dx = c.pos - old_pos
            act_dy = (c.lat - old_lat) * (LANE_WIDTH_NORM * 0.5)
            if math.hypot(act_dx, act_dy) > 1e-6:
                c.facing = math.atan2(act_dy, act_dx)
            c.in_bush = bush_index(c.pos, c.lat) >= 0

        if action == Action.BUSH_STEP:
            nearest_bush = min(
                TOP_BUSHES,
                key=lambda b: dist_2d(c.pos, c.lat, (b[0] + b[1]) * 0.5, -0.78),
            )
            bush_pos = (nearest_bush[0] + nearest_bush[1]) * 0.5
            _move_toward_2d(bush_pos, -0.78)
            return

        if action == Action.RETREAT:
            _move_toward_2d(own_turret.pos - fwd * 0.03, 0.0)
            return

        if action == Action.HOLD_SPACE:
            if wave_enemy:
                anchor = wave_enemy.pos - fwd * 0.08
            elif nearest_ally_minion is not None:
                anchor = max(lane_wait_pos, nearest_ally_minion.pos - fwd * 0.03) if c.side == 0 else min(lane_wait_pos, nearest_ally_minion.pos - fwd * 0.03)
            else:
                anchor = lane_wait_pos
            if c.hp >= c.max_hp * 0.35:
                anchor = max(anchor, own_turret.pos + fwd * 0.01) if c.side == 0 else min(anchor, own_turret.pos + fwd * 0.01)
            _move_toward_2d(_clamp_lane_safe(anchor), 0.0)
            return

        aa_est = c.total_ad() + (
            18.0 + 4.5 * c.level
            if (c.champion_key == "Ambessa" and c.ambessa_empowered_aa)
            else (14.0 + 13.0 * (c.e_rank - 1) + 0.30 * c.total_ap() if (c.champion_key == "Teemo" and c.e_rank > 0) else 0.0)
        )
        lh_win = aa_est * 1.45 + 15.0
        ranged_standoff = (c.aa_range() * 0.80) if c.is_ranged() else 0.010

        if action == Action.FREEZE_THIN:
            anchor = wave_enemy.pos - fwd * (max(0.025, ranged_standoff)) if wave_enemy else lane_wait_pos
            target_lat = wave_enemy.lat * 0.45 if wave_enemy else 0.0
            _move_toward_2d(_clamp_lane_safe(anchor), target_lat)
            if wave_enemy and wave_enemy.hp <= aa_est * 1.35 + 12.0:
                self._perform_aa(c, None, wave_enemy, dt, last_hit_execute=True)
            return

        if action == Action.LAST_HIT:
            if wave_enemy:
                _move_toward_2d(_clamp_lane_safe(wave_enemy.pos - fwd * ranged_standoff), wave_enemy.lat)
                if wave_enemy.hp <= lh_win:
                    self._perform_aa(c, None, wave_enemy, dt, last_hit_execute=True)
            else:
                _move_toward_2d(lane_wait_pos, 0.0)
            return

        if action == Action.PUSH_WAVE:
            if wave_enemy:
                _move_toward_2d(_clamp_lane_safe(wave_enemy.pos - fwd * ranged_standoff), wave_enemy.lat)
                self._perform_aa(c, None, wave_enemy, dt, last_hit_execute=(wave_enemy.hp <= aa_est * 1.35 + 12.0))
                if c.champion_key == "Garen" and c.e_cd <= 0.0 and dist_2d(c.pos, c.lat, wave_enemy.pos, wave_enemy.lat) <= GAREN_E_RANGE:
                    self._cast_e(c, opp)
                elif c.champion_key == "Ambessa" and c.e_cd <= 0.0 and dist_2d(c.pos, c.lat, wave_enemy.pos, wave_enemy.lat) <= AMBESSA_E_RANGE:
                    self._cast_e(c, opp)
                elif c.champion_key == "KSante" and c.q_cd <= 0.0 and dist_2d(c.pos, c.lat, wave_enemy.pos, wave_enemy.lat) <= KSANTE_Q_RANGE:
                    self._cast_q(c, opp)
                elif c.champion_key == "Aatrox" and c.q_cd <= 0.0 and dist_2d(c.pos, c.lat, wave_enemy.pos, wave_enemy.lat) <= AATROX_Q1_RANGE:
                    self._cast_q(c, opp)
            else:
                # Hit enemy turret only if allied minions are tanking inside turret range
                ally_tanking = any(
                    m.side == c.side and m.hp > 0.0 and dist_2d(m.pos, m.lat, enemy_turret.pos, enemy_turret.lat) <= TURRET_RANGE
                    for m in self.minions
                )
                if ally_tanking:
                    turret_stand = max(0.03, c.aa_range() * 0.90)
                    _move_toward_2d(enemy_turret.pos - fwd * turret_stand, 0.0)
                    if dist_2d(c.pos, c.lat, enemy_turret.pos, enemy_turret.lat) <= c.aa_range() + 0.02 and c.aa_cd <= 0.0:
                        self._damage_turret(enemy_turret, c.total_ad() * 0.75, c)
                        c.aa_cd = 1.0 / max(0.5, c.attack_speed())
                        c.last_aa_target = "turret"
                        self._log_replay_event({
                            "type": "aa",
                            "side": c.side,
                            "pos": round(c.pos, 4),
                            "lat": round(c.lat, 3),
                            "tx": round(enemy_turret.pos, 4),
                            "tlat": round(enemy_turret.lat, 3),
                            "empowered": False,
                            "ranged": c.is_ranged(),
                            "target": "turret",
                        })
                else:
                    _move_toward_2d(lane_wait_pos if nearest_ally_minion is None else _clamp_lane_safe(safe_anchor if nearest_ally_minion is None else max_safe_under_turret), 0.0)
            return

        def _skill_ranges(ch: ChampionState) -> tuple[float, float, float]:
            if ch.champion_key == "Ambessa":
                qr = AMBESSA_Q2_RANGE if ch.ambessa_q2_window > 0.0 else AMBESSA_Q1_RANGE
                return qr, AMBESSA_E_RANGE, AMBESSA_Q1_RANGE - 0.008
            if ch.champion_key == "KSante":
                return KSANTE_Q_RANGE, KSANTE_E_RANGE, KSANTE_Q_RANGE - 0.008
            if ch.champion_key == "Aatrox":
                q_r = (AATROX_Q1_RANGE, AATROX_Q2_RANGE, AATROX_Q3_RANGE)[max(0, min(2, ch.aatrox_q_stage))]
                stand = (0.045, 0.038, 0.022)[max(0, min(2, ch.aatrox_q_stage))]
                return q_r, q_r + AATROX_E_DASH, stand
            if ch.champion_key == "Teemo":
                return TEEMO_Q_RANGE, TEEMO_AA_RANGE, TEEMO_AA_RANGE * 0.88
            return GAREN_Q_RANGE, GAREN_E_RANGE, MELEE_RANGE * 0.9

        if action == Action.POKE_AA:
            if not opp.is_dead:
                cur_d = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
                opt_range = c.aa_range() * 0.88 if c.is_ranged() else MELEE_RANGE * 0.85
                if c.aa_cd <= 0.0:
                    if c.is_ranged() and cur_d < c.aa_range() * 0.72:
                        # Ranged champion kites backward while firing AA
                        kite_pos = max(0.04, min(0.96, opp.pos - fwd * opt_range))
                        _move_toward_2d(kite_pos, c.lat)
                    elif cur_d > opt_range:
                        target_p = opp.pos - fwd * (opt_range * 0.75 if c.is_ranged() else 0.0)
                        if enemy_turret.hp > 0.0 and (opp.hp / max(1.0, opp.max_hp)) > 0.25:
                            target_p = min(target_p, max_safe_under_turret) if c.side == 0 else max(target_p, max_safe_under_turret)
                        _move_toward_2d(target_p, opp.lat)
                    self._perform_aa(c, opp, None, dt)
                else:
                    # Hit-and-run spacing during AA cooldown
                    kite_gap = c.aa_range() * 1.08 if c.is_ranged() else 0.042
                    kite_pos = max(0.04, min(0.96, opp.pos - fwd * kite_gap))
                    kite_lat = max(-0.85, min(0.85, c.lat + (0.28 if c.lat <= opp.lat else -0.28)))
                    _move_toward_2d(kite_pos, kite_lat)
            return

        if action == Action.SIDESTEP:
            if not opp.is_dead:
                # Sharp perpendicular juke to dodge linear skillshots (Aatrox Q1 / Ambessa Q2) while holding spacing
                if abs(c.lat) > 0.65:
                    target_lat = -math.copysign(0.45, c.lat)
                else:
                    lat_dir = -1.0 if opp.lat >= c.lat else 1.0
                    target_lat = max(-0.88, min(0.88, c.lat + 0.70 * lat_dir))
                desired_gap = 0.046 if (opp.e_spin_rem > 0.0 or opp.aatrox_q_stage >= 1 or opp.ambessa_q2_window > 0.0) else 0.036
                cur_d = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
                if cur_d < desired_gap:
                    target_pos = max(0.04, min(0.96, opp.pos - fwd * desired_gap))
                else:
                    target_pos = _clamp_lane_safe(c.pos)
                _move_toward_2d(target_pos, target_lat)
            else:
                _move_toward_2d(lane_wait_pos, 0.0)
            return

        if action == Action.TRADE_Q:
            if not opp.is_dead:
                q_range, _, standoff = _skill_ranges(c)
                cur_d = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
                if c.is_ranged() and cur_d < c.aa_range() * 0.72:
                    _move_toward_2d(max(0.04, min(0.96, opp.pos - fwd * standoff)), c.lat)
                elif cur_d > standoff:
                    _move_toward_2d(opp.pos, opp.lat)
                if c.q_cd <= 0.0 and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= q_range:
                    self._cast_q(c, opp)
                self._perform_aa(c, opp, None, dt)
                self._try_cast_ignite(c, opp)
            return

        if action == Action.DEFENSIVE_W:
            self._cast_w(c)
            _move_toward_2d(own_turret.pos + fwd * 0.05, 0.0)
            return

        if action == Action.EXTENDED_E:
            if not opp.is_dead:
                q_range, e_range, standoff = _skill_ranges(c)
                if c.champion_key == "Ambessa":
                    standoff = AMBESSA_E_RANGE - 0.006
                elif c.champion_key == "KSante":
                    standoff = KSANTE_E_RANGE - 0.006
                elif c.champion_key == "Aatrox":
                    standoff = (0.045, 0.038, 0.022)[max(0, min(2, c.aatrox_q_stage))]
                elif c.champion_key == "Teemo":
                    standoff = TEEMO_AA_RANGE * 0.86
                cur_d = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
                if c.is_ranged() and cur_d < c.aa_range() * 0.72:
                    _move_toward_2d(max(0.04, min(0.96, opp.pos - fwd * standoff)), c.lat)
                elif cur_d > standoff:
                    _move_toward_2d(opp.pos, opp.lat)
                if c.e_cd <= 0.0 and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= e_range:
                    self._cast_e(c, opp)
                if c.q_cd <= 0.0 and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= q_range:
                    self._cast_q(c, opp)
                self._perform_aa(c, opp, wave_enemy, dt)
                self._try_cast_ignite(c, opp)
            elif wave_enemy:
                _move_toward_2d(wave_enemy.pos, wave_enemy.lat)
                self._perform_aa(c, None, wave_enemy, dt)
            return

        if action == Action.ALL_IN_R:
            if not opp.is_dead:
                q_range, e_range, standoff = _skill_ranges(c)
                cur_d = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
                if c.is_ranged():
                    if cur_d < c.aa_range() * 0.68:
                        _move_toward_2d(max(0.04, min(0.96, opp.pos - fwd * standoff)), c.lat)
                    elif cur_d > standoff:
                        _move_toward_2d(opp.pos, opp.lat)
                elif cur_d > MELEE_RANGE * 0.85:
                    _move_toward_2d(opp.pos, opp.lat)
                if c.r_rank > 0 and c.r_cd <= 0.0:
                    self._cast_r(c, opp)
                if c.q_cd <= 0.0 and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= q_range:
                    self._cast_q(c, opp)
                if c.e_cd <= 0.0 and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= e_range:
                    self._cast_e(c, opp)
                w_reach = KSANTE_W_RANGE if c.champion_key == "KSante" else (AATROX_W_RANGE if c.champion_key == "Aatrox" else e_range)
                if c.w_cd <= 0.0 and (c.champion_key == "Teemo" or dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= w_reach):
                    self._cast_w(c)
                self._perform_aa(c, opp, None, dt)
                self._try_cast_ignite(c, opp)
            return

    def _damage_turret(self, turret: TurretState, dmg: float, attacker: ChampionState | None) -> None:
        if turret.hp <= 0.0 or dmg <= 0.0:
            return
        fortification_mult = 0.50 if self.t < 300.0 else 1.0
        bulwark_armor = 40.0 + 40.0 * max(0, 5 - turret.plates_remaining)
        mitigated_dmg = dmg * fortification_mult * (100.0 / (100.0 + bulwark_armor))

        prev_plates = int(math.ceil(max(0.0, turret.hp) / 1000.0))
        turret.hp = max(0.0, turret.hp - mitigated_dmg)
        new_plates = int(math.ceil(max(0.0, turret.hp) / 1000.0))
        if self.t < 840.0 and new_plates < prev_plates and turret.plates_remaining > 0:
            broken = min(turret.plates_remaining, prev_plates - new_plates)
            turret.plates_remaining -= broken
            plate_recipient = attacker
            if plate_recipient is None:
                opp = self.champs[1 - turret.side]
                if not opp.is_dead and dist_2d(opp.pos, opp.lat, turret.pos, turret.lat) <= 0.12:
                    plate_recipient = opp
            if plate_recipient is not None:
                gold = 125.0 * broken
                plate_recipient.plates_taken += broken
                plate_recipient.current_gold += gold
                plate_recipient.total_gold += gold
                self._log_replay_event({
                    "type": "plate",
                    "side": plate_recipient.side,
                    "turret_side": turret.side,
                    "plates": broken,
                    "pos": round(turret.pos, 4),
                    "lat": round(turret.lat, 3),
                })

    def _step_minions_and_turrets(self, dt: float) -> None:
        # Bush aggro drop check before stepping minions
        for c in self.champs:
            c.in_bush = bush_index(c.pos, c.lat) >= 0
        for c in self.champs:
            if c.is_dead or not c.in_bush:
                continue
            opp = self.champs[1 - c.side]
            opp_b = -1 if opp.is_dead else bush_index(opp.pos, opp.lat)
            c_b = bush_index(c.pos, c.lat)
            if c.attacked_enemy_champ_timer <= 1.2 and c_b >= 0 and opp_b != c_b:
                dropped = False
                for m in self.minions:
                    if m.side != c.side and m.aggro_target == "champ":
                        m.aggro_target = "minion"
                        m.aggro_timer = 0.0
                        dropped = True
                if dropped:
                    self._log_replay_event({
                        "type": "bush_aggro_drop",
                        "side": c.side,
                        "pos": round(c.pos, 4),
                        "lat": round(c.lat, 3),
                    })

        # Step minions
        for m in self.minions:
            if m.hp <= 0.0:
                continue
            m.attack_cd = max(0.0, m.attack_cd - dt)
            m.atk = ""
            if m.aggro_timer > 0.0:
                m.aggro_timer = max(0.0, m.aggro_timer - dt)
                if m.aggro_timer <= 0.0:
                    m.aggro_target = "minion"

            enemy_champ = self.champs[1 - m.side]
            enemy_turret = self.turrets[1 - m.side]
            fwd = self._dir_forward(m.side)
            m_cd = 0.85 if m.kind == "melee" else (1.0 if m.kind == "cannon" else 1.45)

            if (
                m.aggro_target == "champ"
                and not enemy_champ.is_dead
                and dist_2d(m.pos, m.lat, enemy_champ.pos, enemy_champ.lat) <= m.attack_range + 0.025
            ):
                if m.attack_cd <= 0.0:
                    dealt = self._deal_damage_to_champ(
                        None,
                        enemy_champ,
                        m.ad,
                        damage_type="physical",
                        from_minion=True,
                    )
                    m.attack_cd = m_cd
                    m.atk = "c"
                    self._log_replay_event({
                        "type": "minion_hit",
                        "uid": m.uid,
                        "side": enemy_champ.side,
                        "dmg": round(dealt or 0.0, 1),
                    })
                continue

            # Nearest enemy minion (2D)
            target_m = min(
                (em for em in self.minions if em.side != m.side and em.hp > 0.0),
                key=lambda em: dist_2d(em.pos, em.lat, m.pos, m.lat),
                default=None,
            )
            if target_m is not None and dist_2d(target_m.pos, target_m.lat, m.pos, m.lat) <= m.attack_range:
                if m.attack_cd <= 0.0:
                    target_m.hp -= m.ad
                    m.attack_cd = m_cd
                    m.atk = f"m{target_m.uid}"
                    if target_m.hp <= 0.0:
                        self._award_minion_death(target_m, killer_side=None)
            elif enemy_turret.hp > 0.0 and dist_2d(enemy_turret.pos, enemy_turret.lat, m.pos, m.lat) <= m.attack_range + 0.015:
                if m.attack_cd <= 0.0:
                    self._damage_turret(enemy_turret, m.ad * 0.55, None)
                    m.attack_cd = m_cd
                    m.atk = "t"
            else:
                m.pos = max(0.05, min(0.95, m.pos + fwd * 0.017 * dt))
                if target_m is not None and dist_2d(target_m.pos, target_m.lat, m.pos, m.lat) <= 0.14:
                    lat_diff = target_m.lat - m.lat
                    m.lat = max(-0.55, min(0.55, m.lat + max(-0.25, min(0.25, lat_diff)) * dt * 1.4))

        # Prune dead minions
        self.minions = [m for m in self.minions if m.hp > 0.0]

        # Step turrets (LeagueSandbox target priority)
        for turret in self.turrets:
            if turret.hp <= 0.0:
                continue
            turret.attack_cd = max(0.0, turret.attack_cd - dt)
            enemy_champ = self.champs[1 - turret.side]
            in_range_champ = (
                not enemy_champ.is_dead and dist_2d(enemy_champ.pos, enemy_champ.lat, turret.pos, turret.lat) <= TURRET_RANGE
            )
            in_range_minions = [
                m
                for m in self.minions
                if m.side != turret.side and m.hp > 0.0 and dist_2d(m.pos, m.lat, turret.pos, turret.lat) <= TURRET_RANGE
            ]

            target_is_champ = False
            target_minion: MinionEntity | None = None

            if in_range_champ and enemy_champ.attacked_enemy_champ_timer > 0.0:
                target_is_champ = True
            elif in_range_minions:
                # Cannon -> Melee -> Caster
                prio_order = {"cannon": 0, "melee": 1, "caster": 2}
                target_minion = min(
                    in_range_minions,
                    key=lambda m: (prio_order.get(m.kind, 3), dist_2d(m.pos, m.lat, turret.pos, turret.lat)),
                )
            elif in_range_champ:
                target_is_champ = True

            if not target_is_champ:
                turret.heat_stacks = 0

            if turret.attack_cd <= 0.0 and (target_is_champ or target_minion is not None):
                if target_is_champ:
                    heat_mult = 1.0 + 0.40 * min(3, turret.heat_stacks)
                    dmg = turret.base_ad * heat_mult
                    self._deal_damage_to_champ(
                        None,
                        enemy_champ,
                        dmg,
                        damage_type="physical",
                        from_turret=True,
                    )
                    turret.heat_stacks = min(3, turret.heat_stacks + 1)
                    turret.attack_cd = 1.2
                    self._log_replay_event({
                        "type": "turret_shot",
                        "turret_side": turret.side,
                        "from": turret.pos,
                        "from_lat": turret.lat,
                        "to": round(enemy_champ.pos, 4),
                        "to_lat": round(enemy_champ.lat, 3),
                        "target_champ": True,
                    })
                elif target_minion is not None:
                    # Turret kills cannon in ~8 hits, melee in ~2-3, caster in ~1-2
                    m_dmg = target_minion.max_hp * (
                        0.45 if target_minion.kind == "melee" else (0.70 if target_minion.kind == "caster" else 0.14)
                    )
                    target_minion.hp -= m_dmg
                    if target_minion.hp <= 0.0:
                        self._award_minion_death(target_minion, killer_side=None)
                    turret.attack_cd = 1.2
                    self._log_replay_event({
                        "type": "turret_shot",
                        "turret_side": turret.side,
                        "from": turret.pos,
                        "from_lat": turret.lat,
                        "to": round(target_minion.pos, 4),
                        "to_lat": round(target_minion.lat, 3),
                        "target_champ": False,
                    })

        # Step Teemo Noxious Traps (shrooms)
        if self.traps:
            surviving_traps: list[TrapEntity] = []
            for tr in self.traps:
                tr.rem -= dt
                if tr.rem <= 0.0:
                    continue
                if tr.arm_timer > 0.0:
                    tr.arm_timer = max(0.0, tr.arm_timer - dt)
                    surviving_traps.append(tr)
                    continue
                enemy_c = self.champs[1 - tr.side]
                champ_hit = (
                    not enemy_c.is_dead
                    and dist_2d(enemy_c.pos, enemy_c.lat, tr.pos, tr.lat) <= TEEMO_TRAP_TRIGGER_RANGE
                )
                minion_trigger = any(
                    m.side != tr.side and m.hp > 0.0 and dist_2d(m.pos, m.lat, tr.pos, tr.lat) <= TEEMO_TRAP_TRIGGER_RANGE
                    for m in self.minions
                )
                if champ_hit or minion_trigger:
                    total_shroom_dmg = 200.0 + 125.0 * (tr.rank - 1) + 0.50 * tr.ap
                    if not enemy_c.is_dead and dist_2d(enemy_c.pos, enemy_c.lat, tr.pos, tr.lat) <= 0.030:
                        ten = 0.90 if enemy_c.runes.shard_defense == "tenacity" else 1.0
                        enemy_c.slow_rem = max(enemy_c.slow_rem, 4.0 * ten)
                        shroom_dps = total_shroom_dmg / 4.0
                        enemy_c.poison_dot_rem = max(enemy_c.poison_dot_rem, 4.0)
                        enemy_c.poison_dps = max(enemy_c.poison_dps, shroom_dps)
                        # Initial detonation tick
                        self._deal_damage_to_champ(tr.side, enemy_c, shroom_dps * 0.5, damage_type="magic", trigger_runes=False)
                    for m in self.minions:
                        if m.side != tr.side and m.hp > 0.0 and dist_2d(m.pos, m.lat, tr.pos, tr.lat) <= 0.030:
                            m.hp -= total_shroom_dmg * 0.70
                            if m.hp <= 0.0:
                                self._award_minion_death(m, killer_side=tr.side)
                    self._log_replay_event({
                        "type": "trap_detonate",
                        "side": tr.side,
                        "pos": round(tr.pos, 4),
                        "lat": round(tr.lat, 3),
                        "hit_champ": champ_hit,
                    })
                else:
                    surviving_traps.append(tr)
            self.traps = surviving_traps

        self.minions = [m for m in self.minions if m.hp > 0.0]

    def _step_champ_timers_and_dots(self, c: ChampionState, opp: ChampionState, dt: float) -> None:
        # Passive gold trickles at 2.04g/sec after 1:50
        if self.t >= 110.0:
            c.current_gold += 2.04 * dt
            c.total_gold += 2.04 * dt

        if c.respawn_timer > 0.0:
            c.respawn_timer = max(0.0, c.respawn_timer - dt)
            if c.respawn_timer <= 0.0:
                self._complete_recall_and_shop(c, from_channel=False, record_recall=False)
            return

        c.aa_cd = max(0.0, c.aa_cd - dt)
        if c.aa_cd <= 0.0:
            c.last_aa_target = ""
        c.q_cd = max(0.0, c.q_cd - dt)
        c.w_cd = max(0.0, c.w_cd - dt)
        c.e_cd = max(0.0, c.e_cd - dt)
        c.r_cd = max(0.0, c.r_cd - dt)
        c.flash_cd = max(0.0, c.flash_cd - dt)
        c.ignite_cd = max(0.0, c.ignite_cd - dt)
        c.tp_cd = max(0.0, c.tp_cd - dt)

        c.silence_rem = max(0.0, c.silence_rem - dt)
        c.blind_rem = max(0.0, c.blind_rem - dt)
        c.slow_rem = max(0.0, c.slow_rem - dt)
        c.suppress_rem = max(0.0, c.suppress_rem - dt)
        c.teemo_w_active_rem = max(0.0, c.teemo_w_active_rem - dt)
        c.teemo_passive_as_rem = max(0.0, c.teemo_passive_as_rem - dt)
        if c.champion_key == "Teemo":
            if c.teemo_was_in_bush and not c.in_bush:
                c.teemo_passive_as_rem = 3.0
            c.teemo_was_in_bush = c.in_bush
        c.w_dr_rem = max(0.0, c.w_dr_rem - dt)
        c.armor_shred_rem = max(0.0, c.armor_shred_rem - dt)
        c.attacked_enemy_champ_timer = max(0.0, c.attacked_enemy_champ_timer - dt)
        c.dshield_regen_rem = max(0.0, c.dshield_regen_rem - dt)
        c.grievous_rem = max(0.0, c.grievous_rem - dt)
        c.passive_ooc_timer += dt

        if c.conq_rem > 0.0:
            c.conq_rem = max(0.0, c.conq_rem - dt)
            if c.conq_rem <= 0.0:
                c.conq_stacks = 0
        if c.pr_window_rem > 0.0:
            c.pr_window_rem = max(0.0, c.pr_window_rem - dt)
            if c.pr_window_rem <= 0.0:
                c.pr_hits = 0
        c.pr_active_rem = max(0.0, c.pr_active_rem - dt)
        c.pr_cd = max(0.0, c.pr_cd - dt)
        if c.elec_window_rem > 0.0:
            c.elec_window_rem = max(0.0, c.elec_window_rem - dt)
            if c.elec_window_rem <= 0.0:
                c.elec_hits = 0
        c.elec_cd = max(0.0, c.elec_cd - dt)
        c.sw_regen_rem = max(0.0, c.sw_regen_rem - dt)
        c.bp_cd = max(0.0, c.bp_cd - dt)
        if c.bp_active_rem > 0.0:
            c.bp_active_rem = max(0.0, c.bp_active_rem - dt)
            if c.bp_active_rem <= 0.0:
                c.bp_procs_rem = 0
        if c.passive_ooc_timer < 4.5:
            c.grasp_combat_sec = min(4.0, c.grasp_combat_sec + dt)
        else:
            c.grasp_combat_sec = 0.0

        if c.ambessa_q2_window > 0.0:
            c.ambessa_q2_window = max(0.0, c.ambessa_q2_window - dt)
            if c.ambessa_q2_window <= 0.0 and c.q_rank > 0:
                full_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()
                c.q_cd = max(c.q_cd, max(1.0, full_cd - 3.5))

        if c.ksante_q_window > 0.0:
            c.ksante_q_window = max(0.0, c.ksante_q_window - dt)
            if c.ksante_q_window <= 0.0:
                c.ksante_q_stacks = 0
        c.ksante_mark_rem = max(0.0, c.ksante_mark_rem - dt)
        c.iceborn_cd = max(0.0, c.iceborn_cd - dt)
        if c.ksante_all_out_rem > 0.0:
            c.ksante_all_out_rem = max(0.0, c.ksante_all_out_rem - dt)
            if c.ksante_all_out_rem <= 0.0:
                c.ksante_r_bonus_ad = 0.0
                c.max_hp = c.computed_max_hp()

        c.aatrox_passive_cd = max(0.0, c.aatrox_passive_cd - dt)
        c.aatrox_r_rem = max(0.0, c.aatrox_r_rem - dt)
        if c.aatrox_q_window > 0.0:
            c.aatrox_q_window = max(0.0, c.aatrox_q_window - dt)
            if c.aatrox_q_window <= 0.0 and c.q_rank > 0:
                c.aatrox_q_stage = 0
                c.q_cd = max(c.q_cd, c.kit.q_cd[c.q_rank - 1] * c.cdr_mult())
        if c.aatrox_w_tether_rem > 0.0:
            c.aatrox_w_tether_rem = max(0.0, c.aatrox_w_tether_rem - dt)
            if c.aatrox_w_tether_rem <= 0.0 and not opp.is_dead:
                if abs(opp.pos - c.aatrox_w_anchor_pos) <= 0.036:
                    pull_target = 0.5 * (opp.pos + c.aatrox_w_anchor_pos)
                    dx_pull = c.pos - pull_target
                    pull_target += math.copysign(min(0.010, abs(dx_pull)), dx_pull) if abs(dx_pull) > 1e-4 else 0.0
                    opp.pos = max(0.04, min(0.96, pull_target))
                    ten = 0.90 if opp.runes.shard_defense == "tenacity" else 1.0
                    opp.suppress_rem = max(opp.suppress_rem, 0.25 * ten)
                    opp.slow_rem = max(opp.slow_rem, 0.35 * ten)
                    w_raw = 30.0 + 10.0 * max(0, c.w_rank - 1) + 0.40 * c.total_ad()
                    w_dealt = self._deal_damage_to_champ(c.side, opp, w_raw, damage_type="physical")
                    self._aatrox_vamp_heal(c, w_dealt)

        if c.w_shield_rem > 0.0:
            c.w_shield_rem = max(0.0, c.w_shield_rem - dt)
            if c.w_shield_rem <= 0.0:
                c.shield = 0.0
                c.w_counter_ready = False

        # Recall / TP channels
        if c.recall_channel > 0.0:
            c.recall_channel = max(0.0, c.recall_channel - dt)
            if c.recall_channel <= 0.0:
                self._complete_recall_and_shop(c)
        if c.tp_channel > 0.0:
            c.tp_channel = max(0.0, c.tp_channel - dt)
            if c.tp_channel <= 0.0:
                c.pos = BLUE_TURRET_POS if c.side == 0 else RED_TURRET_POS
                c.lat = 0.0
                c.in_bush = False
                c.facing = 0.0 if c.side == 0 else math.pi

        # Garen E spin ticks every sub-tick
        if c.e_spin_rem > 0.0:
            c.e_spin_rem = max(0.0, c.e_spin_rem - dt)
            tick_raw = (3.5 + 3.5 * max(0, c.e_rank - 1) + (0.32 + 0.02 * max(0, c.e_rank - 1)) * c.total_ad()) * (dt / 0.5)
            if not opp.is_dead and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= GAREN_E_RANGE:
                self._deal_damage_to_champ(c.side, opp, tick_raw, damage_type="physical")
                if c.e_spin_rem <= 1.2:
                    opp.armor_shred_rem = 4.0
            for m in self.minions:
                if m.side != c.side and dist_2d(m.pos, m.lat, c.pos, c.lat) <= GAREN_E_RANGE:
                    m.hp -= tick_raw * 0.90
                    if m.hp <= 0.0:
                        self._award_minion_death(m, killer_side=c.side)

        # Ignite DoT
        if c.ignite_dot_rem > 0.0:
            c.ignite_dot_rem = max(0.0, c.ignite_dot_rem - dt)
            self._deal_damage_to_champ(opp.side, c, c.ignite_dps * dt, damage_type="true")

        # Teemo Toxic Shot / Noxious Trap Magic Poison DoT
        if c.poison_dot_rem > 0.0:
            c.poison_dot_rem = max(0.0, c.poison_dot_rem - dt)
            self._deal_damage_to_champ(opp.side, c, c.poison_dps * dt, damage_type="magic", trigger_runes=False)
            if c.poison_dot_rem <= 0.0:
                c.poison_dps = 0.0

        # Resource regen (Energy or Mana)
        if c.max_resource > 0.0:
            regen = c.stats.resource_regen_per_sec
            if c.stats.resource_type == "Mana":
                regen += 0.12 * (c.level - 1)
            c.resource = min(c.max_resource, c.resource + regen * dt)

        # HP regen (base + fountain + DShield + Garen passive)
        heal_mult = 0.6 if c.grievous_rem > 0.0 else 1.0
        hp_regen_sec = lol_stat_at_level(c.stats.hp_regen_5, c.stats.hp_regen_per_level, c.level) / 5.0
        if c.at_fountain():
            hp_regen_sec += c.max_hp * 0.10
        if c.dshield_regen_rem > 0.0:
            missing_frac = (c.max_hp - c.hp) / max(1.0, c.max_hp)
            hp_regen_sec += 2.5 + 3.0 * missing_frac
        if c.sw_regen_rem > 0.0:
            missing_hp = max(0.0, c.max_hp - c.hp)
            hp_regen_sec += (3.0 + 0.04 * missing_hp) / 10.0
        if c.champion_key == "Garen" and c.passive_ooc_timer >= 8.0:
            # Authentic LoL Perseverance: ~1.5%-4% maxHP / 5s at Lv1-10, scaling up at Lv11
            per_5s = 0.10 if c.level >= 11 else (0.015 + 0.0025 * max(0, c.level - 1))
            hp_regen_sec += c.max_hp * (per_5s / 5.0)
        c.hp = min(c.max_hp, c.hp + hp_regen_sec * heal_mult * dt)

    def _record_minute_snapshot(self, minute: int) -> None:
        b, r = self.champs[0], self.champs[1]
        self.minute_snapshots.append(
            {
                "minute": minute,
                "lane_pos": round(b.pos, 4),
                "opp_lane_pos": round(r.pos, 4),
                "cs": b.cs,
                "opp_cs": r.cs,
                "cs_diff": b.cs - r.cs,
                "xp": b.xp,
                "opp_xp": r.xp,
                "xp_diff": b.xp - r.xp,
                "gold": int(round(b.total_gold)),
                "opp_gold": int(round(r.total_gold)),
                "gold_diff": int(round(b.total_gold - r.total_gold)),
                "level": b.level,
                "opp_level": r.level,
                "level_diff": b.level - r.level,
                "dmg_to_champs": int(round(b.damage_dealt)),
                "opp_dmg_to_champs": int(round(r.damage_dealt)),
                "hp_frac": round(b.hp / max(1.0, b.max_hp), 3),
                "opp_hp_frac": round(r.hp / max(1.0, r.max_hp), 3),
                "plates_taken": b.plates_taken,
                "plates_lost": r.plates_taken,
            }
        )

    def _compute_score_potential(self, side: int) -> float:
        """Potential function Phi(state) for dense, zero-sum-aligned reward shaping."""
        c = self.champs[side]
        opp = self.champs[1 - side]
        turret_enemy = self.turrets[1 - side]
        turret_own = self.turrets[side]

        gold_diff = (c.total_gold - opp.total_gold) / 300.0
        xp_diff = (c.xp - opp.xp) / 280.0
        hp_diff = (c.hp / max(1.0, c.max_hp)) - (opp.hp / max(1.0, opp.max_hp))
        turret_diff = (turret_own.hp - turret_enemy.hp) / 1000.0
        return (
            1.0 * gold_diff
            + 0.85 * xp_diff
            + 0.40 * hp_diff
            + 0.65 * turret_diff
            + 0.35 * (c.kills - opp.kills)
        )

    def step(
        self,
        action_blue: int,
        action_red: int,
        *,
        agent_side: int = 0,
    ) -> tuple[list[float], float, bool, bool, dict[str, Any]]:
        prev_pot = self._compute_score_potential(agent_side)
        prev_deaths = self.champs[agent_side].deaths
        prev_kills = self.champs[agent_side].kills
        prev_cs = self.champs[agent_side].cs
        prev_dmg_dealt = self.champs[agent_side].damage_dealt
        prev_recalls = len(self.champs[agent_side].recalls)
        prev_spent = self.champs[agent_side].item_gold_spent
        prev_recall_ch = self.champs[agent_side].recall_channel

        if self.decision_dt <= 0.5 + 1e-9:
            n_sub = 1
            sub_dt = self.decision_dt
        else:
            n_sub = max(1, int(round(self.decision_dt / 0.5)))
            sub_dt = self.decision_dt / n_sub
        for _ in range(n_sub):
            if self.t >= self.next_wave_time and self.t < self.end_time:
                self._spawn_wave()
                self.next_wave_time += 30.0

            self._subtick_start_pos = [(ch.pos, ch.lat) for ch in self.champs]
            self._execute_champ_intent(self.champs[0], self.champs[1], int(action_blue), sub_dt)
            self._execute_champ_intent(self.champs[1], self.champs[0], int(action_red), sub_dt)
            self._subtick_start_pos = None
            self._step_minions_and_turrets(sub_dt)
            self._step_champ_timers_and_dots(self.champs[0], self.champs[1], sub_dt)
            self._step_champ_timers_and_dots(self.champs[1], self.champs[0], sub_dt)
            self.t += sub_dt
            if self.record_replay:
                self._snapshot_replay_frame(int(action_blue), int(action_red))

        self._push_obs_history()

        curr_minute = int(round(self.t / 60.0))
        if curr_minute > self._last_snapshot_minute and curr_minute <= 14:
            self._record_minute_snapshot(curr_minute)
            self._last_snapshot_minute = curr_minute

        terminated = (
            self.t >= self.end_time
            or self.turrets[0].hp <= 0.0
            or self.turrets[1].hp <= 0.0
        )
        truncated = False

        # Dense PBRS + sparse event bonuses
        new_pot = self._compute_score_potential(agent_side)
        c = self.champs[agent_side]
        opp = self.champs[1 - agent_side]
        reward = new_pot - prev_pot
        reward += 0.14 * (c.cs - prev_cs)
        reward += 0.0003 * max(0.0, c.damage_dealt - prev_dmg_dealt)
        if c.kills > prev_kills:
            reward += 0.85
        if c.deaths > prev_deaths:
            reward -= 2.20
        if len(c.recalls) > prev_recalls and (c.item_gold_spent - prev_spent) >= 650:
            reward += 0.55
        if prev_recall_ch > 0.0 and c.recall_channel <= 0.0 and len(c.recalls) == prev_recalls and not c.at_fountain() and not c.is_dead:
            reward -= 0.08

        if terminated:
            # Terminal evaluation scaled to laning phase gold/xp advantage
            g_bonus = (c.total_gold - opp.total_gold) / 1000.0
            x_bonus = (c.xp - opp.xp) / 1000.0
            reward += 1.5 * g_bonus + 0.8 * x_bonus

        info = {
            "t": round(self.t, 1),
            "gold_diff": round(c.total_gold - opp.total_gold, 1),
            "xp_diff": c.xp - opp.xp,
            "cs_diff": c.cs - opp.cs,
            "kills": c.kills,
            "deaths": c.deaths,
            "plates_taken": c.plates_taken,
            "plates_lost": opp.plates_taken,
        }
        return self.get_observation(agent_side), float(reward), terminated, truncated, info

    def _snapshot_replay_frame(self, action_blue: int, action_red: int) -> None:
        self.replay_frames.append(
            {
                "t": round(self.t, 1),
                "actions": [action_blue, action_red],
                "champs": [
                    {
                        "side": c.side,
                        "key": c.champion_key,
                        "pos": round(c.pos, 4),
                        "lat": round(c.lat, 3),
                        "facing": round(c.facing, 3),
                        "in_bush": c.in_bush,
                        "hp": round(c.hp, 1),
                        "max_hp": round(c.max_hp, 1),
                        "shield": round(c.shield, 1),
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
                        "blind": round(c.blind_rem, 1),
                        "poison": round(c.poison_dot_rem, 1),
                        "ranged": c.is_ranged(),
                        "aa_cd": round(c.aa_cd, 2),
                        "q_cd": round(c.q_cd, 1),
                        "w_cd": round(c.w_cd, 1),
                        "e_cd": round(c.e_cd, 1),
                        "r_cd": round(c.r_cd, 1),
                        "ranks": [c.q_rank, c.w_rank, c.e_rank, c.r_rank],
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
        at_fountain = c.at_fountain()
        has_energy_q = (
            (c.champion_key == "Ambessa" and c.ambessa_q2_window > 0.0)
            or (c.resource >= c.kit.q_cost)
        )
        has_energy_w = c.resource >= c.kit.w_cost
        has_energy_e = c.resource >= c.kit.e_cost

        mask = [True] * NUM_ACTIONS
        mask[Action.TRADE_Q] = (
            not opp.is_dead
            and c.q_rank > 0
            and c.q_cd <= 0.0
            and has_energy_q
            and c.silence_rem <= 0.0
            and dist_opp <= 0.16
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
            and c.resource >= c.kit.r_cost
            and c.silence_rem <= 0.0
            and dist_opp <= 0.16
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
        mask[Action.RECALL] = (at_fountain and can_buy) or (
            s_self >= 0.20 and (can_buy or needs_heal) and (safe_recall_spot or can_continue_recall)
        )
        mask[Action.TELEPORT_LANE] = (c.summoner_spell == "tp") and at_fountain and c.tp_cd <= 0.0
        mask[Action.BUSH_STEP] = 0.26 <= c.pos <= 0.74
        mask[Action.POKE_AA] = (
            not opp.is_dead
            and not at_fountain
            and c.e_spin_rem <= 0.0
            and dist_opp <= max(0.095, c.aa_range() + 0.05)
            and c.aa_cd <= self.decision_dt + 1e-6
        )
        mask[Action.SIDESTEP] = (
            not opp.is_dead
            and not at_fountain
            and dist_opp <= 0.14
        )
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

        obs: list[float] = [
            _clip((self.t - 60.0) / 780.0, 0.0, 1.0),
            _clip(c.hp / max(1.0, c.max_hp), 0.0, 1.0),
            _clip(c.shield / max(1.0, c.max_hp), 0.0, 1.0),
            1.0 if c.max_resource <= 0.0 else _clip(c.resource / c.max_resource, 0.0, 1.0),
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
            1.0 if (c.silence_rem > 0.0 or c.blind_rem > 0.0) else 0.0,
            1.0 if c.w_shield_rem > 0.0 else 0.0,
            1.0 if c.e_spin_rem > 0.0 else 0.0,
            _clip(opp.hp / max(1.0, opp.max_hp), 0.0, 1.0),
            _clip(opp.shield / max(1.0, opp.max_hp), 0.0, 1.0),
            1.0 if opp.max_resource <= 0.0 else _clip(opp.resource / opp.max_resource, 0.0, 1.0),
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
            )
            else 0.0,
            1.0 if c.champion_key == "Garen" else 0.0,
            _clip(c.lat, -1.0, 1.0),
            _clip(opp.lat, -1.0, 1.0),
            1.0 if c.in_bush else 0.0,
            1.0 if opp.in_bush else 0.0,
            1.0 if (opp.e_spin_rem > 0.0 or opp.ksante_all_out_rem > 0.0 or opp.aatrox_r_rem > 0.0 or opp.aatrox_q_stage >= 2) else 0.0,
            1.0 if (opp.w_shield_rem > 0.0 or opp.w_dr_rem > 0.0 or opp.aatrox_w_tether_rem > 0.0 or opp.teemo_w_active_rem > 0.0) else 0.0,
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
