from __future__ import annotations

import copy
import json
from typing import Any, Callable

from .coach import CoachRecorder
from .live_play import LiveMatchSession
from .opponents import ScriptedPolicy
from .sim.constants import BASE_OBS_DIM, DEFAULT_DECISION_DT
from .sim.engine import TopLaneSimEngine


class BrowserArenaSession:
    """Pyodide-friendly synchronous 1v1 arena session with snapshot-based blunder drill support."""

    def __init__(
        self,
        *,
        blue_champ: str = "Garen",
        red_champ: str = "Ambessa",
        human_side: int = 0,
        ai_predict_cb: Callable[[list[float], list[bool]], Any] | None = None,
        coach_predict_cb: Callable[[list[float], list[bool]], Any] | None = None,
        ai_profile: str = "standard",
        frame_stack: int = 3,
        sub_dt: float = 0.08,
        seed: int = 2026,
    ) -> None:
        self.human_side = int(human_side)
        self.ai_side = 1 - self.human_side
        self.blue_champ = blue_champ
        self.red_champ = red_champ
        self.human_champ = blue_champ if self.human_side == 0 else red_champ
        self.ai_champ = red_champ if self.human_side == 0 else blue_champ
        self.sub_dt = float(sub_dt)

        if ai_predict_cb is not None:
            def _ai_policy(obs: list[float], mask: list[bool], _eng: TopLaneSimEngine, _side: int) -> int:
                res = ai_predict_cb(obs, mask)
                if isinstance(res, dict):
                    return int(res.get("action", 0))
                if hasattr(res, "to_py"):
                    d = res.to_py()
                    return int(d.get("action", 0)) if isinstance(d, dict) else int(d)
                return int(res)

            ai_policy = _ai_policy
            ai_label = f"PPO {self.ai_champ} (Browser)"
        else:
            ai_policy = ScriptedPolicy(self.ai_champ, profile=ai_profile, seed=seed + 1)
            ai_label = f"Scripted {self.ai_champ} ({ai_profile})"

        coach_eval_fn = None
        if coach_predict_cb is not None:
            def _coach_eval(obs: list[float], mask: list[bool]) -> tuple[list[float], float]:
                res = coach_predict_cb(obs, mask)
                if hasattr(res, "to_py"):
                    res = res.to_py()
                probs = [float(p) for p in res["probs"]]
                val = float(res["value"])
                return probs, val

            coach_eval_fn = _coach_eval

        self.coach_eval_fn = coach_eval_fn
        self.engine = TopLaneSimEngine(
            blue_champ=blue_champ,
            red_champ=red_champ,
            blue_build_mode="rl" if (self.human_side == 0 or ai_predict_cb is not None) else "standard",
            red_build_mode="rl" if (self.human_side == 1 or ai_predict_cb is not None) else "standard",
            decision_dt=DEFAULT_DECISION_DT,
            frame_stack=int(frame_stack),
            seed=int(seed),
            record_replay=True,
        )

        self.session = LiveMatchSession(
            self.engine,
            ai_policy,
            human_side=self.human_side,
            human_label=f"You ({self.human_champ})",
            ai_label=ai_label,
            sub_dt=self.sub_dt,
            coach_eval_fn=coach_eval_fn,
        )

        # Active drill metadata (when practicing a specific blunder moment)
        self.drill_active: bool = False
        self.drill_end_t: float = 0.0
        self.drill_start_value: float = 0.0
        self.drill_orig_drop: float = 0.0
        self.drill_target_t: float = 0.0

        # Periodic snapshots for "Retry from blunder" drill mode
        self._snapshots: list[tuple[float, TopLaneSimEngine]] = []
        self._last_snapshot_t: float = -999.0
        self._snapshot_interval: float = 5.0
        self._capture_snapshot(force=True)

    def _capture_snapshot(self, *, force: bool = False) -> None:
        if self.drill_active:
            return
        t_now = float(self.engine.t)
        if not force and (t_now - self._last_snapshot_t) < self._snapshot_interval:
            return
        self._last_snapshot_t = t_now
        # Strip replay_frames from the snapshot copy to keep memory tiny
        saved_frames = self.engine.replay_frames
        self.engine.replay_frames = []
        try:
            snap = copy.deepcopy(self.engine)
        finally:
            self.engine.replay_frames = saved_frames
        self._snapshots.append((t_now, snap))
        if len(self._snapshots) > 180:
            self._snapshots.pop(0)

    def _current_value(self) -> float:
        if self.coach_eval_fn is None:
            return 0.0
        obs = self.engine.get_observation(self.human_side)
        mask = self.engine.get_action_mask(self.human_side)
        _, val = self.coach_eval_fn(obs, mask)
        return float(val)

    def get_initial_packet_json(self) -> str:
        return json.dumps(self._augment_packet(self.session._latest_packet), ensure_ascii=False)

    def apply_command_json(self, cmd_json: str) -> str:
        payload = json.loads(cmd_json)
        res = self.session.apply_human_command(payload if isinstance(payload, dict) else {})
        return json.dumps(res, ensure_ascii=False)

    def step_tick_json(self) -> str:
        pkt = self.session.step_tick()
        self._capture_snapshot()
        # Keep replay_frames bounded in browser memory
        if len(self.engine.replay_frames) > 8:
            self.engine.replay_frames = self.engine.replay_frames[-4:]
        return json.dumps(self._augment_packet(pkt), ensure_ascii=False)

    def _augment_packet(self, pkt: dict[str, Any]) -> dict[str, Any]:
        out = dict(pkt)
        drill_info: dict[str, Any] = {"active": self.drill_active}
        if self.drill_active:
            rem = max(0.0, self.drill_end_t - float(self.engine.t))
            finished = rem <= 1e-6 or bool(self.session.terminated)
            drill_info.update(
                {
                    "remainingSec": round(rem, 1),
                    "finished": finished,
                    "targetT": self.drill_target_t,
                    "origDrop": round(self.drill_orig_drop, 3),
                }
            )
            if finished:
                end_val = self._current_value()
                delta = round(end_val - self.drill_start_value, 3)
                drill_info["startValue"] = round(self.drill_start_value, 3)
                drill_info["endValue"] = round(end_val, 3)
                drill_info["valueDelta"] = delta
                drill_info["improved"] = delta > (-self.drill_orig_drop + 0.15)
                self.session.paused = True
        out["drill"] = drill_info
        out["snapshotCount"] = len(self._snapshots)
        return out

    def build_coaching_report_json(self) -> str:
        rec = self.session._coach_recorder
        if rec is None:
            rec = CoachRecorder(
                lambda obs, mask: ([1.0 / len(mask)] * len(mask), 0.0),
                human_side=self.human_side,
                human_label=self.session.human_label,
                ai_label=self.session.ai_label,
            )
        report = rec.build_report(self.engine)
        return json.dumps(report, ensure_ascii=False)

    def start_drill_at_json(self, target_t: float, orig_drop: float, duration_sec: float = 15.0) -> str:
        """Restore the snapshot just before target_t (approx 4s earlier) for a focused retry drill."""
        if not self._snapshots:
            return json.dumps({"ok": False, "reason": "no_snapshots"}, ensure_ascii=False)

        desired_t = max(60.0, float(target_t) - 4.0)
        best_t, best_snap = min(self._snapshots, key=lambda item: abs(item[0] - desired_t))
        restored = copy.deepcopy(best_snap)
        restored.record_replay = True
        restored.replay_frames = []

        self.engine = restored
        self.session.engine = restored
        self.session.terminated = False
        self.session.paused = False
        self.session.control.mode = "idle"
        self.session.control.pending_skill = None
        self.session.control.command_queue.clear()
        self.session._ticks_since_ai = self.session._ticks_per_ai
        restored._snapshot_replay_frame(0, 0)
        self.session._latest_packet = self.session._make_live_packet(restored.replay_frames[-1])

        self.drill_active = True
        self.drill_target_t = float(target_t)
        self.drill_orig_drop = abs(float(orig_drop))
        self.drill_end_t = float(restored.t) + float(duration_sec)
        self.drill_start_value = self._current_value()

        return json.dumps(
            {
                "ok": True,
                "restoredT": round(best_t, 1),
                "packet": self._augment_packet(self.session._latest_packet),
            },
            ensure_ascii=False,
        )


def get_base_obs_dim() -> int:
    return int(BASE_OBS_DIM)
