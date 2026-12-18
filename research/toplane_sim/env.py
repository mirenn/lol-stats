from __future__ import annotations

from typing import Any, Callable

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

from .champions import CHAMPION_KITS, ChampionBaseStats, RuneConfig
from .mechanics import NUM_ACTIONS, OBS_DIM, TopLaneSimEngine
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
        opponent_profile: str = "standard",
        opponent_policy: Callable[[list[float], list[bool], TopLaneSimEngine, int], int] | None = None,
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
        calibration_weights: dict[str, Any] | None = None,
        seed: int = 42,
    ) -> None:
        if HAS_GYMNASIUM:
            super().__init__()
            self.observation_space = spaces.Box(
                low=-2.5,
                high=2.5,
                shape=(OBS_DIM,),
                dtype=np.float32,
            )
            self.action_space = spaces.Discrete(NUM_ACTIONS)

        cal = calibration_weights or {}
        if blue_starting_item is None:
            blue_starting_item = int(cal.get("recommended_starting_item") or 1054)
        if red_starting_item is None:
            red_starting_item = 1054 if red_champ == "KSante" else 1055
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
        opp_champ = red_champ if self.agent_side == 0 else blue_champ
        self.opponent_policy = opponent_policy or ScriptedPolicy(
            champion_key=opp_champ,
            profile=opponent_profile,
            recall_gold_threshold=opp_recall_gold,
            seed=seed,
        )

        self.engine = TopLaneSimEngine(
            blue_champ=blue_champ,
            red_champ=red_champ,
            blue_skill_order=blue_skill_order,
            red_skill_order=red_skill_order,
            blue_starting_item=blue_starting_item,
            red_starting_item=red_starting_item,
            blue_build_mode=blue_build_mode,
            red_build_mode=red_build_mode,
            blue_runes=blue_runes,
            red_runes=red_runes,
            blue_spell=blue_spell,
            red_spell=red_spell,
            champion_stats_override=champion_stats_override,
            calibration_weights=cal,
            seed=seed,
        )
        self._episode_count = 0
        self._base_seed = seed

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
        self.engine.reset(seed=ep_seed)
        obs = self.engine.get_observation(self.agent_side)
        return self._to_obs_array(obs), {"t": self.engine.t}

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
        opp_champ = (
            self.engine.red_champ_key
            if self.agent_side == 0
            else self.engine.blue_champ_key
        )
        self.opponent_policy = ScriptedPolicy(
            champion_key=opp_champ,
            profile=profile,
            seed=self._base_seed,
        )

    def set_opponent_policy(
        self,
        policy: Callable[[list[float], list[bool], TopLaneSimEngine, int], int],
    ) -> None:
        self.opponent_policy = policy

    def render(self) -> str:
        b = self.engine.champs[0]
        r = self.engine.champs[1]
        return (
            f"t={self.engine.t:.0f}s | "
            f"{b.champion_key}(Lv{b.level} HP={b.hp:.0f}/{b.max_hp:.0f} pos={b.pos:.2f} CS={b.cs}) vs "
            f"{r.champion_key}(Lv{r.level} HP={r.hp:.0f}/{r.max_hp:.0f} pos={r.pos:.2f} CS={r.cs})"
        )
