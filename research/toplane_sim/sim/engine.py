from __future__ import annotations

import math
import random
from typing import Any

from ..champions import (
    CHAMPION_BUILD_PATHS,
    CHAMPION_KITS,
    ChampionBaseStats,
    DEFAULT_CHAMPION_STATS,
    DEFAULT_RUNES,
    DEFAULT_STARTING_ITEM,
    ITEMS,
    RuneConfig,
)
from .constants import (
    BASE_OBS_DIM,
    BLUE_TURRET_POS,
    DEFAULT_DECISION_DT,
    DEFAULT_FRAME_STACK,
    RED_TURRET_POS,
)
from .entities import (
    ChampionState,
    MinionEntity,
    TrapEntity,
    TurretState,
    WardEntity,
)
from .abilities import AbilitiesMixin
from .champ_kits import ChampionKitsMixin
from .combat import CombatMixin
from .observation import ObservationMixin
from .world import WorldStepMixin


class TopLaneSimEngine(
    ChampionKitsMixin,
    AbilitiesMixin,
    CombatMixin,
    WorldStepMixin,
    ObservationMixin,
):
    """LeagueSandbox-inspired 1v1 Top Lane headless simulation (1:00 -> 14:00)."""

    def __init__(
        self,
        *,
        blue_champ: str = "Garen",
        red_champ: str = "Ambessa",
        blue_skill_order: tuple[str, ...] | None = None,
        red_skill_order: tuple[str, ...] | None = None,
        blue_starting_item: int | None = None,
        red_starting_item: int | None = None,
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
        self.blue_starting_item = (
            DEFAULT_STARTING_ITEM.get(blue_champ, 1054) if blue_starting_item is None else blue_starting_item
        )
        self.red_starting_item = (
            DEFAULT_STARTING_ITEM.get(red_champ, 1055) if red_starting_item is None else red_starting_item
        )
        self.blue_build_mode = blue_build_mode
        self.red_build_mode = red_build_mode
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
        self.next_ward_uid: int = 1
        self.wards: list[WardEntity] = []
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
        manual_shop: bool,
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
            manual_shop=manual_shop,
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
        self.next_ward_uid = 1
        self.wards = []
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
                self.blue_build_mode == "rl",
                self.blue_runes,
                self.blue_spell,
            ),
            self._make_champ(
                1,
                self.red_champ_key,
                self.red_skill_order,
                self.red_starting_item,
                self.red_build_path,
                self.red_build_mode == "rl",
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

    def _log_replay_event(self, ev: dict[str, Any]) -> None:
        if self.record_replay:
            self._pending_events.append(ev)

    def _can_level_up_skill(self, c: ChampionState, skill: str) -> bool:
        if c.unspent_skill_points <= 0:
            return False
        sk = str(skill or "").strip().upper()
        if sk in ("Q", "W", "E"):
            rank = c.q_rank if sk == "Q" else (c.w_rank if sk == "W" else c.e_rank)
            max_allowed = min(5, (c.level + 1) // 2)
            return rank < max_allowed
        if sk == "R":
            max_r = 3 if c.level >= 16 else (2 if c.level >= 11 else (1 if c.level >= 6 else 0))
            return c.r_rank < max_r
        return False

    def level_up_skill(self, c: ChampionState, skill: str) -> bool:
        sk = str(skill or "").strip().upper()
        if not self._can_level_up_skill(c, sk):
            return False
        c.unspent_skill_points -= 1
        self._apply_skill_point(c, sk)
        new_rank = c.q_rank if sk == "Q" else (c.w_rank if sk == "W" else (c.e_rank if sk == "E" else c.r_rank))
        self._log_replay_event({
            "type": "skill_up",
            "side": c.side,
            "skill": sk,
            "rank": new_rank,
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
        })
        return True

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
        melee_lats = (-0.32, 0.0, 0.32)
        caster_lats = (-0.36, 0.0, 0.36)
        for side in (0, 1):
            base_pos = 0.08 if side == 0 else 0.92
            step_dir = 1.0 if side == 0 else -1.0
            for m_idx in range(3):
                self.minions.append(
                    MinionEntity(
                        uid=self.next_minion_uid,
                        side=side,
                        kind="melee",
                        pos=base_pos - step_dir * (0.002 if m_idx != 1 else 0.0),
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
                        pos=base_pos - step_dir * (0.024 + (0.002 if c_idx != 1 else 0.0)),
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
            if self.t >= self.next_wave_time - 1e-9 and self.t < self.end_time - 1e-9:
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
            self.t >= self.end_time - 1e-9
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
        delta_spent = c.item_gold_spent - prev_spent
        if len(c.recalls) > prev_recalls and delta_spent >= 650:
            reward += 0.55
        elif c.manual_shop and delta_spent >= 250:
            reward += min(0.55, 0.55 * (delta_spent / 900.0))
        if prev_recall_ch > 0.0 and c.recall_channel <= 0.0 and len(c.recalls) == prev_recalls and not c.at_fountain() and not c.is_dead:
            reward -= 0.08

        if terminated:
            # Terminal evaluation scaled to laning phase gold/xp advantage
            g_bonus = (c.total_gold - opp.total_gold) / 1000.0
            x_bonus = (c.xp - opp.xp) / 1000.0
            reward += 1.5 * g_bonus + 0.8 * x_bonus

        info = {
            "t": round(self.t, 2),
            "gold_diff": round(c.total_gold - opp.total_gold, 1),
            "xp_diff": c.xp - opp.xp,
            "cs_diff": c.cs - opp.cs,
            "kills": c.kills,
            "deaths": c.deaths,
            "plates_taken": c.plates_taken,
            "plates_lost": opp.plates_taken,
        }
        return self.get_observation(agent_side), float(reward), terminated, truncated, info
