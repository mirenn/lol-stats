from __future__ import annotations

import random
from typing import Any, Callable, Sequence

try:
    import gymnasium as gym
    from gymnasium import spaces
    import numpy as np

    HAS_GYMNASIUM = True
except ImportError:  # pragma: no cover - tested in environments without gymnasium
    gym = None  # type: ignore[assignment]
    spaces = None  # type: ignore[assignment]
    np = None  # type: ignore[assignment]
    HAS_GYMNASIUM = False

from .champions import CHAMPION_KITS, DEFAULT_RUNES, DEFAULT_STARTING_ITEM, ChampionBaseStats, RuneConfig
from .mechanics import (
    BASE_OBS_DIM,
    DEFAULT_DECISION_DT,
    DEFAULT_FRAME_STACK,
    NUM_ACTIONS,
    TopLaneSimEngine,
)
from .opponents import ScriptedPolicy

_BaseEnv = gym.Env if HAS_GYMNASIUM else object


class TopLaneMatchupEnv(_BaseEnv):  # type: ignore[misc]
    """Gymnasium environment wrapping TopLaneSimEngine for MaskablePPO / PPO."""

    metadata = {"render_modes": ["ansi"]}

    def __init__(
        self,
        *,
        agent_side: int = 0,
        blue_champ: str = "Garen",
        red_champ: str = "Ambessa",
        red_champs: Sequence[str] | None = None,
        red_champ_weights: Sequence[float] | None = None,
        opponent_profile: str = "standard",
        opponent_policy: Callable[[list[float], list[bool], TopLaneSimEngine, int], int] | None = None,
        opponent_policy_by_champ: dict[str, Callable[[list[float], list[bool], TopLaneSimEngine, int], int]] | None = None,
        blue_skill_order: tuple[str, ...] | None = None,
        red_skill_order: tuple[str, ...] | None = None,
        blue_starting_item: int | None = None,
        red_starting_item: int | None = None,
        blue_build_mode: str = "rl",
        red_build_mode: str = "standard",
        blue_runes: RuneConfig | None = None,
        red_runes: RuneConfig | None = None,
        red_runes_by_champ: dict[str, RuneConfig] | None = None,
        blue_spell: str = "tp",
        red_spell: str = "tp",
        champion_stats_override: dict[str, ChampionBaseStats] | None = None,
        calibration_weights: dict[str, Any] | None = None,
        decision_dt: float = DEFAULT_DECISION_DT,
        frame_stack: int = DEFAULT_FRAME_STACK,
        seed: int = 42,
    ) -> None:
        self.decision_dt = float(decision_dt)
        self.frame_stack = int(frame_stack)
        self.obs_dim = BASE_OBS_DIM * self.frame_stack
        if HAS_GYMNASIUM:
            super().__init__()
            self.observation_space = spaces.Box(
                low=-2.5,
                high=2.5,
                shape=(self.obs_dim,),
                dtype=np.float32,
            )
            self.action_space = spaces.Discrete(NUM_ACTIONS)

        cal = calibration_weights or {}
        if blue_starting_item is None:
            blue_starting_item = int(cal.get("recommended_starting_item") or DEFAULT_STARTING_ITEM.get(blue_champ, 1054))
        if blue_skill_order is None and blue_champ == "Garen":
            rec_max = str(cal.get("recommended_first_max") or "E").upper()
            if rec_max == "Q":
                blue_skill_order = ("Q", "E", "W", "Q", "Q", "R", "Q", "E", "Q", "E", "R")
            else:
                blue_skill_order = CHAMPION_KITS["Garen"].default_skill_order

        opp_recall_gold = None
        if "median_win_first_recall_sec" in cal:
            recall_sec = float(cal["median_win_first_recall_sec"])
            opp_recall_gold = max(700.0, min(1350.0, 500.0 + (recall_sec - 180.0) * 3.0))

        self.agent_side = int(agent_side)
        self.opp_side = 1 - self.agent_side
        self.opponent_profile = opponent_profile
        self._base_seed = seed
        self._matchup_rng = random.Random(seed + 7919)

        resolved_reds = list(red_champs) if red_champs else [red_champ]
        if not resolved_reds:
            resolved_reds = [red_champ]
        self._red_champs: list[str] = resolved_reds
        if red_champ_weights is not None and len(red_champ_weights) == len(resolved_reds):
            self._red_champ_weights: list[float] = [float(w) for w in red_champ_weights]
        else:
            self._red_champ_weights = [1.0] * len(resolved_reds)

        self._engines_by_red: dict[str, TopLaneSimEngine] = {}
        self._policies_by_red: dict[str, Callable[[list[float], list[bool], TopLaneSimEngine, int], int]] = {}
        for rc_idx, rc in enumerate(resolved_reds):
            rc_start = (
                DEFAULT_STARTING_ITEM.get(rc, 1055)
                if red_starting_item is None
                else red_starting_item
            )
            rc_runes = (red_runes_by_champ or {}).get(rc, red_runes if len(resolved_reds) == 1 and red_runes is not None else DEFAULT_RUNES.get(rc))
            self._engines_by_red[rc] = TopLaneSimEngine(
                blue_champ=blue_champ,
                red_champ=rc,
                blue_skill_order=blue_skill_order,
                red_skill_order=red_skill_order,
                blue_starting_item=blue_starting_item,
                red_starting_item=rc_start,
                blue_build_mode=blue_build_mode,
                red_build_mode=red_build_mode,
                blue_runes=blue_runes,
                red_runes=rc_runes,
                blue_spell=blue_spell,
                red_spell=red_spell,
                champion_stats_override=champion_stats_override,
                calibration_weights=cal,
                decision_dt=self.decision_dt,
                frame_stack=self.frame_stack,
                seed=seed,
            )
            opp_champ = rc if self.agent_side == 0 else blue_champ
            pol = (opponent_policy_by_champ or {}).get(rc)
            if pol is None:
                pol = opponent_policy or ScriptedPolicy(
                    champion_key=opp_champ,
                    profile=opponent_profile,
                    recall_gold_threshold=opp_recall_gold,
                    seed=seed + rc_idx,
                )
            self._policies_by_red[rc] = pol

        self.active_red_champ: str = resolved_reds[0]
        self.engine = self._engines_by_red[self.active_red_champ]
        self.opponent_policy = self._policies_by_red[self.active_red_champ]
        self._episode_count = 0

    def _to_obs_array(self, obs: list[float]) -> Any:
        if HAS_GYMNASIUM and np is not None:
            return np.asarray(obs, dtype=np.float32)
        return obs

    def action_masks(self) -> Any:
        mask = self.engine.get_action_mask(self.agent_side)
        if HAS_GYMNASIUM and np is not None:
            return np.asarray(mask, dtype=bool)
        return mask

    def reset(
        self,
        *,
        seed: int | None = None,
        options: dict[str, Any] | None = None,
    ) -> tuple[Any, dict[str, Any]]:
        del options
        if seed is not None:
            ep_seed = int(seed)
        else:
            ep_seed = self._base_seed + self._episode_count
        self._episode_count += 1
        if len(self._red_champs) > 1:
            self.active_red_champ = self._matchup_rng.choices(
                self._red_champs,
                weights=self._red_champ_weights,
                k=1,
            )[0]
            self.engine = self._engines_by_red[self.active_red_champ]
            self.opponent_policy = self._policies_by_red[self.active_red_champ]
        self.engine.reset(seed=ep_seed)
        obs = self.engine.get_observation(self.agent_side)
        return self._to_obs_array(obs), {"t": self.engine.t, "red_champ": self.active_red_champ}

    def step(self, action: Any) -> tuple[Any, float, bool, bool, dict[str, Any]]:
        agent_action = int(action)
        opp_obs = self.engine.get_observation(self.opp_side)
        opp_mask = self.engine.get_action_mask(self.opp_side)
        opp_action = int(
            self.opponent_policy(opp_obs, opp_mask, self.engine, self.opp_side)
        )

        if self.agent_side == 0:
            action_blue, action_red = agent_action, opp_action
        else:
            action_blue, action_red = opp_action, agent_action

        obs, reward, terminated, truncated, info = self.engine.step(
            action_blue,
            action_red,
            agent_side=self.agent_side,
        )
        return self._to_obs_array(obs), reward, terminated, truncated, info

    def set_opponent_profile(self, profile: str) -> None:
        self.opponent_profile = profile
        for rc in self._red_champs:
            opp_champ = rc if self.agent_side == 0 else self._engines_by_red[rc].blue_champ_key
            self._policies_by_red[rc] = ScriptedPolicy(
                champion_key=opp_champ,
                profile=profile,
                seed=self._base_seed,
            )
        self.opponent_policy = self._policies_by_red[self.active_red_champ]

    def set_opponent_policy(
        self,
        policy: Callable[[list[float], list[bool], TopLaneSimEngine, int], int],
    ) -> None:
        for rc in self._red_champs:
            self._policies_by_red[rc] = policy
        self.opponent_policy = policy

    def render(self) -> str:
        b = self.engine.champs[0]
        r = self.engine.champs[1]
        return (
            f"t={self.engine.t:.0f}s | "
            f"{b.champion_key}(Lv{b.level} HP={b.hp:.0f}/{b.max_hp:.0f} pos={b.pos:.2f} CS={b.cs}) vs "
            f"{r.champion_key}(Lv{r.level} HP={r.hp:.0f}/{r.max_hp:.0f} pos={r.pos:.2f} CS={r.cs})"
        )
