from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
from pathlib import Path
import threading
import time
from typing import Any

from .champions import ITEMS
from .replay_3d import _ASSETS_DIR as _REPLAY_3D_ASSETS_DIR
from .replay_3d import render_replay_3d_html
from .sim.constants import (
    AATROX_E_DASH,
    AATROX_Q1_RANGE,
    AATROX_Q2_RANGE,
    AATROX_Q3_CENTER_OFFSET,
    AATROX_Q3_RADIUS,
    AATROX_Q3_RANGE,
    AATROX_Q3_SWEET_RADIUS,
    AATROX_W_RANGE,
    ACTION_NAMES,
    Action,
    GAREN_Q_RANGE,
    GAREN_R_RANGE,
    LANE_WIDTH_NORM,
    SIM_VERSION,
    TEEMO_R_RANGE,
    TOP_BUSHES,
    WARD_CAST_RANGE,
    WARD_COOLDOWN,
    WARD_DURATION,
    XP_THRESHOLDS,
)
from .sim.engine import TopLaneSimEngine
from .sim.entities import ChampionState, MinionEntity, TrapEntity, WardEntity, bush_index, dist_2d

_LIVE_ASSETS_DIR = Path(__file__).resolve().parent / "live_play_assets"
_SHARED_JS_PARTS: tuple[str, ...] = (
    "01_bootstrap.js",
    "02_scene.js",
    "03_models.js",
    "04_vfx.js",
    "05_hud.js",
)


@dataclass
class HumanControlState:
    """Continuous movement/target intent + instant command queue for LoL-style manual control."""

    mode: str = "idle"  # idle | move | attack_champ | attack_minion | attack_turret | attack_move | ward
    target_pos: float = 0.50
    target_lat: float = 0.0
    target_minion_uid: int | None = None
    target_bush_idx: int = -1
    pending_skill: str | None = None  # "Q" | "R" when approaching for melee targeted Garen skill
    pending_skill_timer: float = 0.0
    command_queue: list[dict[str, Any]] = field(default_factory=list)


class LiveMatchSession:
    """Real-time hybrid 1v1 session: LoL-style manual human controls vs 0.4s-interval AI policy."""

    def __init__(
        self,
        engine: TopLaneSimEngine,
        ai_policy: Callable[[list[float], list[bool], TopLaneSimEngine, int], int],
        *,
        human_side: int = 0,
        human_label: str = "You",
        ai_label: str = "AI",
        sub_dt: float = 0.08,
        save_dir: Path | None = None,
    ) -> None:
        self.engine = engine
        self.ai_policy = ai_policy
        self.human_side = int(human_side)
        self.ai_side = 1 - self.human_side
        self.human_label = human_label
        self.ai_label = ai_label
        self.sub_dt = float(sub_dt)
        self.save_dir = save_dir
        self.lock = threading.RLock()

        self.control = HumanControlState()
        self.paused = False
        self.speed_mult = 1.0
        self.terminated = False
        self.ai_action = int(Action.HOLD_SPACE)
        self._ticks_since_ai = 0
        self._ticks_per_ai = max(1, int(round(self.engine.decision_dt / max(0.02, self.sub_dt))))
        self._tick_seq = 0
        self._latest_packet: dict[str, Any] = {}
        self._condition = threading.Condition(self.lock)
        self._stop_event = threading.Event()
        self._loop_thread: threading.Thread | None = None

        self.reset_match()

    def reset_match(self, *, seed: int | None = None) -> dict[str, Any]:
        with self.lock:
            self.engine.record_replay = True
            self.engine.reset(seed=seed)
            # Human controls shop manually from fountain UI
            self.engine.champs[self.human_side].manual_shop = True
            self.control = HumanControlState()
            self.terminated = False
            self.ai_action = int(Action.HOLD_SPACE)
            self._ticks_since_ai = self._ticks_per_ai  # Query AI on first tick
            self._tick_seq += 1
            self.engine._snapshot_replay_frame(int(Action.HOLD_SPACE), int(Action.HOLD_SPACE))
            self._latest_packet = self._make_live_packet(self.engine.replay_frames[-1])
            self._condition.notify_all()
            return self._latest_packet

    def start_background_loop(self) -> None:
        if self._loop_thread is not None and self._loop_thread.is_alive():
            return
        self._stop_event.clear()
        self._loop_thread = threading.Thread(target=self._run_loop, name="live-toplane-sim", daemon=True)
        self._loop_thread.start()

    def stop_background_loop(self) -> None:
        self._stop_event.set()
        with self._condition:
            self._condition.notify_all()
        if self._loop_thread is not None:
            self._loop_thread.join(timeout=1.0)
            self._loop_thread = None

    def _run_loop(self) -> None:
        next_t = time.perf_counter()
        while not self._stop_event.is_set():
            with self.lock:
                paused = self.paused or self.terminated
                speed = max(0.25, min(2.0, self.speed_mult))
            step_wall = self.sub_dt / speed
            if paused:
                time.sleep(0.04)
                next_t = time.perf_counter()
                continue
            self.step_tick()
            next_t += step_wall
            sleep_for = next_t - time.perf_counter()
            if sleep_for > 0.0:
                time.sleep(sleep_for)
            else:
                next_t = time.perf_counter()

    def get_latest_packet(self) -> dict[str, Any]:
        with self.lock:
            return dict(self._latest_packet)

    def wait_next_packet(self, last_seq: int, timeout: float = 1.0) -> tuple[int, dict[str, Any] | None]:
        with self._condition:
            if self._tick_seq <= last_seq:
                self._condition.wait(timeout=timeout)
            if self._tick_seq > last_seq:
                return self._tick_seq, dict(self._latest_packet)
            return self._tick_seq, None

    def apply_human_command(self, payload: dict[str, Any]) -> dict[str, Any]:
        cmd = str(payload.get("cmd") or "").strip().lower()
        pos = _clamp_float(payload.get("pos"), 0.03, 0.97, self.engine.champs[self.human_side].pos)
        lat = _clamp_float(payload.get("lat"), -0.95, 0.95, self.engine.champs[self.human_side].lat)

        with self.lock:
            c = self.engine.champs[self.human_side]
            if cmd == "pause":
                if "value" in payload:
                    self.paused = bool(payload["value"])
                else:
                    self.paused = not self.paused
                self._tick_seq += 1
                self._latest_packet = self._make_live_packet(self.engine.replay_frames[-1])
                self._condition.notify_all()
                return {"ok": True, "paused": self.paused}
            if cmd == "speed":
                self.speed_mult = _clamp_float(payload.get("speed"), 0.25, 2.0, 1.0)
                self._tick_seq += 1
                self._latest_packet = self._make_live_packet(self.engine.replay_frames[-1])
                self._condition.notify_all()
                return {"ok": True, "speed": self.speed_mult}
            if cmd == "reset":
                seed_val = payload.get("seed")
                self.reset_match(seed=int(seed_val) if seed_val is not None else None)
                return {"ok": True}

            if self.terminated:
                return {"ok": False, "reason": "terminated"}

            if cmd == "move":
                self.control.mode = "move"
                self.control.target_pos = pos
                self.control.target_lat = lat
                self.control.target_minion_uid = None
                self.control.pending_skill = None
                if c.recall_channel > 0.0:
                    c.recall_channel = 0.0
            elif cmd == "attack_champ":
                self.control.mode = "attack_champ"
                self.control.target_minion_uid = None
                self.control.pending_skill = None
                if c.recall_channel > 0.0:
                    c.recall_channel = 0.0
            elif cmd == "attack_minion":
                uid = payload.get("uid")
                self.control.mode = "attack_minion"
                self.control.target_minion_uid = int(uid) if uid is not None else None
                self.control.pending_skill = None
                if c.recall_channel > 0.0:
                    c.recall_channel = 0.0
            elif cmd == "attack_turret":
                self.control.mode = "attack_turret"
                self.control.target_minion_uid = None
                self.control.pending_skill = None
                if c.recall_channel > 0.0:
                    c.recall_channel = 0.0
            elif cmd == "attack_move":
                self.control.mode = "attack_move"
                self.control.target_pos = pos
                self.control.target_lat = lat
                self.control.target_minion_uid = None
                self.control.pending_skill = None
                if c.recall_channel > 0.0:
                    c.recall_channel = 0.0
            elif cmd == "stop":
                self.control.mode = "idle"
                self.control.target_minion_uid = None
                self.control.pending_skill = None
                if c.recall_channel > 0.0:
                    c.recall_channel = 0.0
            elif cmd == "ward":
                b_idx = min(
                    range(len(TOP_BUSHES)),
                    key=lambda i: dist_2d(pos, lat, (TOP_BUSHES[i][0] + TOP_BUSHES[i][1]) * 0.5, -0.78),
                )
                self.control.mode = "ward"
                self.control.target_bush_idx = b_idx
                self.control.pending_skill = None
                if c.recall_channel > 0.0:
                    c.recall_channel = 0.0
            elif cmd == "recall":
                self.control.mode = "idle"
                self.control.pending_skill = None
                if not c.is_dead and not c.at_fountain() and c.recall_channel <= 0.0 and c.tp_channel <= 0.0:
                    c.recall_channel = 8.0
            elif cmd in ("cast_q", "cast_w", "cast_e", "cast_r", "summoner", "shop"):
                if len(self.control.command_queue) < 8:
                    self.control.command_queue.append({
                        "cmd": cmd,
                        "pos": pos,
                        "lat": lat,
                        "branch": str(payload.get("branch") or ""),
                    })
            else:
                return {"ok": False, "reason": f"unknown_cmd:{cmd}"}
            return {"ok": True}

    def step_tick(self) -> dict[str, Any]:
        with self.lock:
            eng = self.engine
            if self.terminated:
                return dict(self._latest_packet)

            if eng.t >= eng.next_wave_time - 1e-9 and eng.t < eng.end_time - 1e-9:
                eng._spawn_wave()
                eng.next_wave_time += 30.0

            # Query AI policy at exact decision_dt cadence (0.4s) so frame_stack matches training
            self._ticks_since_ai += 1
            if self._ticks_since_ai >= self._ticks_per_ai:
                self._ticks_since_ai = 0
                if eng.t > 60.0 + 1e-6:
                    eng._push_obs_history()
                obs_ai = eng.get_observation(self.ai_side)
                mask_ai = eng.get_action_mask(self.ai_side)
                self.ai_action = int(self.ai_policy(obs_ai, mask_ai, eng, self.ai_side))

            eng._subtick_start_pos = [(ch.pos, ch.lat) for ch in eng.champs]
            hu_c = eng.champs[self.human_side]
            ai_c = eng.champs[self.ai_side]

            if self.human_side == 0:
                self._step_human(hu_c, ai_c, self.sub_dt)
                eng._execute_champ_intent(ai_c, hu_c, self.ai_action, self.sub_dt)
            else:
                eng._execute_champ_intent(ai_c, hu_c, self.ai_action, self.sub_dt)
                self._step_human(hu_c, ai_c, self.sub_dt)

            eng._subtick_start_pos = None
            eng._step_minions_and_turrets(self.sub_dt)
            eng._step_champ_timers_and_dots(eng.champs[0], eng.champs[1], self.sub_dt)
            eng._step_champ_timers_and_dots(eng.champs[1], eng.champs[0], self.sub_dt)
            eng.t += self.sub_dt

            curr_minute = int(round(eng.t / 60.0))
            if curr_minute > eng._last_snapshot_minute and curr_minute <= 14:
                eng._record_minute_snapshot(curr_minute)
                eng._last_snapshot_minute = curr_minute

            act_b = int(Action.HOLD_SPACE) if self.human_side == 0 else self.ai_action
            act_r = self.ai_action if self.human_side == 0 else int(Action.HOLD_SPACE)
            eng._snapshot_replay_frame(act_b, act_r)

            self.terminated = (
                eng.t >= eng.end_time - 1e-9
                or eng.turrets[0].hp <= 0.0
                or eng.turrets[1].hp <= 0.0
            )
            self._tick_seq += 1
            self._latest_packet = self._make_live_packet(eng.replay_frames[-1])
            self._condition.notify_all()
            return dict(self._latest_packet)

    def _move_human_toward(self, c: ChampionState, tx: float, tlat: float, dt: float) -> bool:
        """Move champion toward (tx, tlat) with 2D minion block; returns True if arrived."""
        eng = self.engine
        old_pos, old_lat = c.pos, c.lat
        move_step = c.move_speed_norm() * dt
        dx = tx - c.pos
        dy = (tlat - c.lat) * (LANE_WIDTH_NORM * 0.5)
        dist = math.hypot(dx, dy)
        if dist <= 1e-4:
            return True
        c.facing = math.atan2(dy, dx)
        arrived = dist <= move_step
        if arrived:
            next_pos, next_lat = tx, tlat
        else:
            scale = move_step / dist
            next_pos = c.pos + dx * scale
            next_lat = c.lat + (dy * scale) / (LANE_WIDTH_NORM * 0.5)
        c.pos, c.lat = eng._resolve_minion_block(c, old_pos, old_lat, next_pos, next_lat)
        c.pos = max(0.03, min(0.97, c.pos))
        c.lat = max(-0.95, min(0.95, c.lat))
        act_dx = c.pos - old_pos
        act_dy = (c.lat - old_lat) * (LANE_WIDTH_NORM * 0.5)
        if math.hypot(act_dx, act_dy) > 1e-6:
            c.facing = math.atan2(act_dy, act_dx)
        c.in_bush = bush_index(c.pos, c.lat) >= 0
        return arrived

    def _step_human(self, c: ChampionState, opp: ChampionState, dt: float) -> None:
        eng = self.engine
        if c.is_dead:
            self.control.mode = "idle"
            self.control.pending_skill = None
            self.control.command_queue.clear()
            return

        # Process queued instant commands (skills, shop, summoner)
        while self.control.command_queue:
            item = self.control.command_queue.pop(0)
            cmd = item["cmd"]
            aim_pos = float(item["pos"])
            aim_lat = float(item["lat"])
            if cmd == "shop":
                branch = item.get("branch", "")
                if c.at_fountain() and branch in ("offense", "armor", "mr", "antiheal"):
                    eng._buy_from_branch(c, branch)
                continue
            if c.tp_channel > 0.0:
                continue
            if cmd == "summoner":
                self._cast_human_summoner(c, opp)
                continue
            if c.suppress_rem > 0.0:
                continue
            if c.recall_channel > 0.0:
                c.recall_channel = 0.0
            if cmd == "cast_q":
                self._cast_human_q(c, opp, aim_pos, aim_lat)
            elif cmd == "cast_w":
                self._cast_human_w(c, opp, aim_pos, aim_lat)
            elif cmd == "cast_e":
                self._cast_human_e(c, opp, aim_pos, aim_lat)
            elif cmd == "cast_r":
                self._cast_human_r(c, opp, aim_pos, aim_lat)

        if c.tp_channel > 0.0 or c.recall_channel > 0.0 or c.suppress_rem > 0.0:
            return

        # Pending Garen Q/R approach cast
        if self.control.pending_skill is not None:
            self.control.pending_skill_timer = max(0.0, self.control.pending_skill_timer - dt)
            if self.control.pending_skill_timer <= 0.0 or opp.is_dead or not eng._can_see(c, opp):
                self.control.pending_skill = None
            else:
                d_opp = dist_2d(c.pos, c.lat, opp.pos, opp.lat)
                req_range = GAREN_Q_RANGE if self.control.pending_skill == "Q" else GAREN_R_RANGE
                if d_opp <= req_range:
                    sk = self.control.pending_skill
                    self.control.pending_skill = None
                    if sk == "Q":
                        eng._cast_q(c, opp)
                    elif sk == "R":
                        eng._cast_r(c, opp)
                    return
                self._move_human_toward(c, opp.pos, opp.lat, dt)
                return

        mode = self.control.mode
        if mode == "move":
            if self._move_human_toward(c, self.control.target_pos, self.control.target_lat, dt):
                self.control.mode = "idle"
        elif mode == "attack_champ":
            if opp.is_dead or not eng._can_see(c, opp):
                self.control.mode = "idle"
                return
            if dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= c.aa_range():
                eng._perform_aa(c, opp, None, dt)
            else:
                self._move_human_toward(c, opp.pos, opp.lat, dt)
                if dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= c.aa_range():
                    eng._perform_aa(c, opp, None, dt)
        elif mode == "attack_minion":
            target_m = next(
                (m for m in eng.minions if m.uid == self.control.target_minion_uid and m.side != c.side and m.hp > 0.0),
                None,
            )
            if target_m is None:
                self.control.mode = "idle"
                self.control.target_minion_uid = None
                return
            if dist_2d(c.pos, c.lat, target_m.pos, target_m.lat) <= c.aa_range():
                eng._perform_aa(c, None, target_m, dt)
                if target_m.hp <= 0.0:
                    self.control.mode = "idle"
                    self.control.target_minion_uid = None
            else:
                self._move_human_toward(c, target_m.pos, target_m.lat, dt)
                if dist_2d(c.pos, c.lat, target_m.pos, target_m.lat) <= c.aa_range():
                    eng._perform_aa(c, None, target_m, dt)
        elif mode == "attack_turret":
            enemy_turret = eng.turrets[1 - c.side]
            if enemy_turret.hp <= 0.0:
                self.control.mode = "idle"
                return
            t_range = c.aa_range() + 0.015
            if dist_2d(c.pos, c.lat, enemy_turret.pos, enemy_turret.lat) <= t_range:
                self._perform_turret_aa(c, enemy_turret)
            else:
                self._move_human_toward(c, enemy_turret.pos, enemy_turret.lat, dt)
                if dist_2d(c.pos, c.lat, enemy_turret.pos, enemy_turret.lat) <= t_range:
                    self._perform_turret_aa(c, enemy_turret)
        elif mode == "attack_move":
            if self._try_attack_move_target(c, opp, dt):
                return
            if self._move_human_toward(c, self.control.target_pos, self.control.target_lat, dt):
                self.control.mode = "idle"
            else:
                self._try_attack_move_target(c, opp, dt)
        elif mode == "ward":
            b_idx = self.control.target_bush_idx
            if b_idx < 0 or b_idx >= len(TOP_BUSHES) or c.ward_cd > 0.0:
                self.control.mode = "idle"
                return
            tb = TOP_BUSHES[b_idx]
            b_pos = (tb[0] + tb[1]) * 0.5
            b_lat = -0.78
            if dist_2d(c.pos, c.lat, b_pos, b_lat) > WARD_CAST_RANGE:
                self._move_human_toward(c, b_pos, b_lat, dt)
            if c.ward_cd <= 0.0 and dist_2d(c.pos, c.lat, b_pos, b_lat) <= WARD_CAST_RANGE:
                eng._face_target(c, b_pos, b_lat)
                eng.wards.append(
                    WardEntity(
                        uid=eng.next_ward_uid,
                        side=c.side,
                        bush_idx=b_idx,
                        pos=b_pos,
                        lat=b_lat,
                        rem=WARD_DURATION,
                    )
                )
                eng.next_ward_uid += 1
                c.ward_cd = WARD_COOLDOWN
                eng._log_replay_event({
                    "type": "ward_place",
                    "side": c.side,
                    "bush": b_idx,
                    "pos": round(b_pos, 4),
                    "lat": round(b_lat, 3),
                })
                self.control.mode = "idle"

    def _perform_turret_aa(self, c: ChampionState, enemy_turret: Any) -> None:
        eng = self.engine
        if c.aa_cd > 0.0 or c.suppress_rem > 0.0 or c.e_spin_rem > 0.0:
            return
        eng._face_target(c, enemy_turret.pos, enemy_turret.lat)
        eng._damage_turret(enemy_turret, c.total_ad() * 0.65, c)
        c.aa_cd = 1.0 / max(0.5, c.attack_speed())
        c.last_aa_target = "turret"
        eng._log_replay_event({
            "type": "aa",
            "side": c.side,
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(enemy_turret.pos, 4),
            "tlat": round(enemy_turret.lat, 3),
            "empowered": False,
            "ranged": c.is_ranged(),
            "target": "turret",
            "missed": False,
            "dmg": round(c.total_ad() * 0.65, 1),
        })

    def _try_attack_move_target(self, c: ChampionState, opp: ChampionState, dt: float) -> bool:
        """Attack closest visible enemy in AA range (preferring nearest to cursor)."""
        eng = self.engine
        aa_r = c.aa_range()
        cx, clat = self.control.target_pos, self.control.target_lat
        candidates: list[tuple[float, str, Any]] = []
        if not opp.is_dead and eng._can_see(c, opp) and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= aa_r:
            candidates.append((dist_2d(cx, clat, opp.pos, opp.lat), "champ", opp))
        for m in eng.minions:
            if m.side != c.side and m.hp > 0.0 and dist_2d(c.pos, c.lat, m.pos, m.lat) <= aa_r:
                candidates.append((dist_2d(cx, clat, m.pos, m.lat), "minion", m))
        enemy_turret = eng.turrets[1 - c.side]
        if enemy_turret.hp > 0.0 and dist_2d(c.pos, c.lat, enemy_turret.pos, enemy_turret.lat) <= aa_r + 0.015:
            candidates.append((dist_2d(cx, clat, enemy_turret.pos, enemy_turret.lat) + 0.05, "turret", enemy_turret))
        if not candidates:
            return False
        _, kind, obj = min(candidates, key=lambda x: x[0])
        if kind == "champ":
            eng._perform_aa(c, obj, None, dt)
        elif kind == "minion":
            eng._perform_aa(c, None, obj, dt)
        else:
            self._perform_turret_aa(c, obj)
        return True

    def _cast_human_summoner(self, c: ChampionState, opp: ChampionState) -> None:
        eng = self.engine
        if c.summoner_spell == "tp":
            if c.at_fountain() and c.tp_cd <= 0.0:
                c.tp_cd = 300.0
                c.tp_channel = 4.0
                self.control.mode = "idle"
        elif c.summoner_spell == "ignite":
            eng._try_cast_ignite(c, opp)

    def _cast_human_q(self, c: ChampionState, opp: ChampionState, aim_pos: float, aim_lat: float) -> None:
        eng = self.engine
        if c.q_rank <= 0 or c.q_cd > 0.0 or c.silence_rem > 0.0:
            return
        if c.champion_key == "Aatrox":
            self._cast_aatrox_q_aimed(c, opp, aim_pos, aim_lat)
            return
        if c.champion_key == "Garen":
            in_range = (not opp.is_dead) and eng._can_see(c, opp) and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= GAREN_Q_RANGE
            if in_range or c.slow_rem > 0.0 or opp.is_dead:
                eng._cast_q(c, opp)
            else:
                self.control.pending_skill = "Q"
                self.control.pending_skill_timer = 1.8
            return
        eng._face_target(c, aim_pos, aim_lat)
        eng._cast_q(c, opp)

    def _cast_human_w(self, c: ChampionState, opp: ChampionState, aim_pos: float, aim_lat: float) -> None:
        eng = self.engine
        if c.w_rank <= 0 or c.w_cd > 0.0 or c.silence_rem > 0.0:
            return
        if c.champion_key == "Aatrox":
            self._cast_aatrox_w_aimed(c, opp, aim_pos, aim_lat)
            return
        eng._face_target(c, aim_pos, aim_lat)
        eng._cast_w(c)

    def _cast_human_e(self, c: ChampionState, opp: ChampionState, aim_pos: float, aim_lat: float) -> None:
        eng = self.engine
        if c.e_rank <= 0 or c.e_cd > 0.0 or c.silence_rem > 0.0:
            return
        if c.champion_key == "Aatrox":
            self._cast_aatrox_e_aimed(c, aim_pos, aim_lat)
            return
        eng._face_target(c, aim_pos, aim_lat)
        eng._cast_e(c, opp)

    def _cast_human_r(self, c: ChampionState, opp: ChampionState, aim_pos: float, aim_lat: float) -> None:
        eng = self.engine
        if c.r_rank <= 0 or c.r_cd > 0.0 or c.silence_rem > 0.0:
            return
        if c.champion_key == "Garen":
            if (not opp.is_dead) and eng._can_see(c, opp) and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= GAREN_R_RANGE:
                eng._cast_r(c, opp)
            elif not opp.is_dead and eng._can_see(c, opp):
                self.control.pending_skill = "R"
                self.control.pending_skill_timer = 1.8
            return
        if c.champion_key == "Teemo":
            self._cast_teemo_r_aimed(c, aim_pos, aim_lat)
            return
        eng._face_target(c, aim_pos, aim_lat)
        eng._cast_r(c, opp)

    def _cast_aatrox_q_aimed(self, c: ChampionState, opp: ChampionState, aim_pos: float, aim_lat: float) -> None:
        """Cursor-aimed Aatrox Q1/Q2/Q3 with authentic sweet-spot geometry."""
        eng = self.engine
        stage = c.aatrox_q_stage if c.aatrox_q_window > 0.0 else 0
        if stage == 0:
            c.aatrox_q_stage = 1
            c.aatrox_q_window = 4.0
            c.q_cd = 1.0
        elif stage == 1:
            c.aatrox_q_stage = 2
            c.aatrox_q_window = 4.0
            c.q_cd = 1.0
        else:
            c.aatrox_q_stage = 0
            c.aatrox_q_window = 0.0
            c.q_cd = c.kit.q_cd[c.q_rank - 1] * c.cdr_mult()

        eng._face_target(c, aim_pos, aim_lat)
        ranges = (AATROX_Q1_RANGE, AATROX_Q2_RANGE, AATROX_Q3_RANGE)
        sweet_mins = (0.036, 0.028, 0.0)
        sweet_maxs = (AATROX_Q1_RANGE, AATROX_Q2_RANGE, AATROX_Q3_SWEET_RADIUS)
        stage_mult = (1.0, 1.25, 1.50)[stage]
        q_range = ranges[stage]
        cos_f = math.cos(c.facing)
        sin_f = math.sin(c.facing)

        q3_cx = c.pos + cos_f * AATROX_Q3_CENTER_OFFSET
        q3_clat = c.lat + (sin_f * AATROX_Q3_CENTER_OFFSET) / (LANE_WIDTH_NORM * 0.5)

        def _check_point(tx: float, tlat: float) -> tuple[bool, bool]:
            if stage == 2:
                d_q3 = dist_2d(q3_cx, q3_clat, tx, tlat)
                return d_q3 <= AATROX_Q3_RADIUS, d_q3 <= AATROX_Q3_SWEET_RADIUS
            dx = tx - c.pos
            dy = (tlat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            d = math.hypot(dx, dy)
            fwd_proj = dx * cos_f + dy * sin_f
            perp_dist = abs(-dx * sin_f + dy * cos_f)
            if stage == 0:
                in_h = (-0.004 <= fwd_proj <= q_range) and (perp_dist <= 0.014)
                return in_h, in_h and (sweet_mins[0] <= fwd_proj <= sweet_maxs[0])
            # Q2 wide fan (±0.90 rad)
            ang = abs(math.atan2(-dx * sin_f + dy * cos_f, fwd_proj))
            in_h = (d <= q_range) and (ang <= 0.92 or d <= 0.012)
            return in_h, in_h and (sweet_mins[1] <= d <= sweet_maxs[1])

        base_dmg = (10.0 + 15.0 * (c.q_rank - 1)) + (0.60 + 0.05 * (c.q_rank - 1)) * c.total_ad()
        hit = False
        sweet_spot = False
        if not opp.is_dead:
            in_hit, is_sweet = _check_point(opp.pos, opp.lat)
            if in_hit:
                hit = True
                sweet_spot = is_sweet
                raw = base_dmg * stage_mult * (1.50 if sweet_spot else 1.0)
                dealt = eng._deal_damage_to_champ(c.side, opp, raw, damage_type="physical")
                eng._aatrox_vamp_heal(c, dealt)
                eng._apply_eclipse_proc(c, opp)
                c.aatrox_passive_cd = max(0.0, c.aatrox_passive_cd - (4.0 if sweet_spot else 2.0))
                if sweet_spot:
                    ten = opp.tenacity_mult()
                    opp.suppress_rem = max(opp.suppress_rem, 0.25)
                    opp.slow_rem = max(opp.slow_rem, 0.35 * ten)

        minion_dmg = 0.55 * base_dmg * stage_mult
        for m in eng.minions:
            if m.side != c.side and m.hp > 0.0:
                m_hit, _ = _check_point(m.pos, m.lat)
                if m_hit:
                    m.hp -= minion_dmg
                    if m.hp <= 0.0:
                        eng._award_minion_death(m, killer_side=c.side)

        q_ev: dict[str, object] = {
            "type": "cast",
            "side": c.side,
            "skill": ("Q1", "Q2", "Q3")[stage],
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos if hit else aim_pos, 4),
            "tlat": round(opp.lat if hit else aim_lat, 3),
            "facing": round(c.facing, 3),
            "q_range": q_range,
            "sweet_min": sweet_mins[stage],
            "sweet_max": sweet_maxs[stage],
            "hit": hit,
            "sweet_spot": sweet_spot,
            "qe_combo": False,
        }
        if sweet_spot:
            q_ev["knockup"] = 0.25
        if stage == 2:
            q_ev["q_center_offset"] = AATROX_Q3_CENTER_OFFSET
            q_ev["q_radius"] = AATROX_Q3_RADIUS
        eng._log_replay_event(q_ev)

    def _cast_aatrox_w_aimed(self, c: ChampionState, opp: ChampionState, aim_pos: float, aim_lat: float) -> None:
        eng = self.engine
        c.w_cd = c.kit.w_cd[c.w_rank - 1] * c.cdr_mult()
        eng._face_target(c, aim_pos, aim_lat)
        cos_f = math.cos(c.facing)
        sin_f = math.sin(c.facing)
        hit = False
        if not opp.is_dead:
            dx = opp.pos - c.pos
            dy = (opp.lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
            fwd_proj = dx * cos_f + dy * sin_f
            perp_dist = abs(-dx * sin_f + dy * cos_f)
            if -0.004 <= fwd_proj <= AATROX_W_RANGE and perp_dist <= 0.016:
                hit = True
                raw = 30.0 + 10.0 * (c.w_rank - 1) + 0.40 * c.total_ad()
                dealt = eng._deal_damage_to_champ(c.side, opp, raw, damage_type="physical")
                eng._aatrox_vamp_heal(c, dealt)
                eng._apply_eclipse_proc(c, opp)
                c.aatrox_passive_cd = max(0.0, c.aatrox_passive_cd - 2.0)
                ten = opp.tenacity_mult()
                opp.slow_rem = max(opp.slow_rem, 1.5 * ten)
                c.aatrox_w_tether_rem = 1.5
                c.aatrox_w_anchor_pos = opp.pos
                c.aatrox_w_anchor_lat = opp.lat
        w_ev: dict[str, object] = {
            "type": "cast",
            "side": c.side,
            "skill": "W",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(opp.pos if hit else aim_pos, 4),
            "tlat": round(opp.lat if hit else aim_lat, 3),
            "facing": round(c.facing, 3),
            "w_range": AATROX_W_RANGE,
            "hit": hit,
        }
        if hit:
            w_ev["anchor_pos"] = round(c.aatrox_w_anchor_pos, 4)
            w_ev["anchor_lat"] = round(c.aatrox_w_anchor_lat, 3)
        eng._log_replay_event(w_ev)

    def _cast_aatrox_e_aimed(self, c: ChampionState, aim_pos: float, aim_lat: float) -> None:
        eng = self.engine
        c.e_cd = c.kit.e_cd[c.e_rank - 1] * c.cdr_mult()
        aa_reset = c.aa_cd > 0.05
        c.aa_cd = 0.0
        c.q_cd = max(c.q_cd, 0.25)
        from_pos, from_lat = c.pos, c.lat
        dx = aim_pos - c.pos
        dy = (aim_lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
        d = math.hypot(dx, dy)
        if d > 1e-5:
            c.facing = math.atan2(dy, dx)
            step = min(AATROX_E_DASH, d) if d < 0.008 else AATROX_E_DASH
            c.pos = max(0.04, min(0.96, c.pos + (dx / d) * step))
            lat_delta = ((dy / d) * step) / (LANE_WIDTH_NORM * 0.5)
            c.lat = max(-0.95, min(0.95, c.lat + lat_delta))
        else:
            c.pos = max(0.04, min(0.96, c.pos + eng._dir_forward(c.side) * AATROX_E_DASH))
        c.in_bush = bush_index(c.pos, c.lat) >= 0
        eng._log_replay_event({
            "type": "dash",
            "side": c.side,
            "from": round(from_pos, 4),
            "from_lat": round(from_lat, 3),
            "to": round(c.pos, 4),
            "to_lat": round(c.lat, 3),
        })
        eng._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "E",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "aa_reset": aa_reset,
        })

    def _cast_teemo_r_aimed(self, c: ChampionState, aim_pos: float, aim_lat: float) -> None:
        eng = self.engine
        if c.resource < c.kit.r_cost:
            return
        c.resource -= c.kit.r_cost
        c.r_cd = c.kit.r_cd[c.r_rank - 1] * c.cdr_mult()
        eng._face_target(c, aim_pos, aim_lat)
        dx = aim_pos - c.pos
        dy = (aim_lat - c.lat) * (LANE_WIDTH_NORM * 0.5)
        d = math.hypot(dx, dy)
        if d > TEEMO_R_RANGE and d > 1e-6:
            scale = TEEMO_R_RANGE / d
            t_pos = max(0.05, min(0.95, c.pos + dx * scale))
            t_lat = max(-0.90, min(0.90, c.lat + (dy * scale) / (LANE_WIDTH_NORM * 0.5)))
        else:
            t_pos = max(0.05, min(0.95, aim_pos))
            t_lat = max(-0.90, min(0.90, aim_lat))
        eng.traps.append(
            TrapEntity(
                uid=eng.next_trap_uid,
                side=c.side,
                pos=t_pos,
                lat=t_lat,
                rank=c.r_rank,
                ap=c.total_ap(),
            )
        )
        eng.next_trap_uid += 1
        eng._log_replay_event({
            "type": "cast",
            "side": c.side,
            "skill": "R",
            "pos": round(c.pos, 4),
            "lat": round(c.lat, 3),
            "tx": round(t_pos, 4),
            "tlat": round(t_lat, 3),
        })

    def _shop_options(self) -> list[dict[str, Any]]:
        c = self.engine.champs[self.human_side]
        opts: list[dict[str, Any]] = []
        for branch, label in (
            ("offense", "Offense"),
            ("armor", "Armor"),
            ("mr", "MR"),
            ("antiheal", "Anti-Heal"),
        ):
            sel = self.engine._select_branch_item(c, branch)
            if sel is not None:
                tid, eff_cost, _ = sel
                opts.append({
                    "branch": branch,
                    "label": label,
                    "can_buy": c.at_fountain(),
                    "item_id": tid,
                    "item_name": ITEMS[tid].name,
                    "cost": int(eff_cost),
                })
            else:
                opts.append({
                    "branch": branch,
                    "label": label,
                    "can_buy": False,
                    "item_id": None,
                    "item_name": "-",
                    "cost": 0,
                })
        return opts

    def _make_live_packet(self, frame: dict[str, Any]) -> dict[str, Any]:
        c = self.engine.champs[self.human_side]
        return {
            "seq": self._tick_seq,
            "frame": frame,
            "live": {
                "human_side": self.human_side,
                "ai_side": self.ai_side,
                "paused": self.paused,
                "speed": self.speed_mult,
                "terminated": self.terminated,
                "tick_ms": int(round((self.sub_dt / max(0.25, self.speed_mult)) * 1000)),
                "mode": self.control.mode,
                "at_fountain": c.at_fountain(),
                "shop": self._shop_options(),
            },
        }

    def build_replay_payload(self) -> dict[str, Any]:
        with self.lock:
            eng = self.engine
            b, r = eng.champs[0], eng.champs[1]
            return {
                "meta": {
                    "sim_version": SIM_VERSION,
                    "decision_dt": self.sub_dt,
                    "frame_stack": eng.frame_stack,
                    "blue_champ": eng.blue_champ_key,
                    "red_champ": eng.red_champ_key,
                    "blue_label": self.human_label if self.human_side == 0 else self.ai_label,
                    "red_label": self.ai_label if self.human_side == 0 else self.human_label,
                    "xp_thresholds": list(XP_THRESHOLDS),
                    "duration_sec": round(eng.t, 1),
                    "runes": [
                        {
                            "keystone": c.runes.keystone,
                            "secondary": c.runes.secondary_defense,
                            "shards": [c.runes.shard_offense, c.runes.shard_flex, c.runes.shard_defense],
                            "label": c.runes.summary(),
                        }
                        for c in eng.champs
                    ],
                    "summary": {
                        "gold_diff_14": int(round(b.total_gold - r.total_gold)),
                        "blue_cs": b.cs,
                        "red_cs": r.cs,
                        "blue_kills": b.kills,
                        "red_kills": r.kills,
                    },
                },
                "action_names": list(ACTION_NAMES),
                "items": {str(iid): spec.name for iid, spec in ITEMS.items()},
                "frames": list(eng.replay_frames),
            }

    def save_replay_html(self, output_dir: Path | None = None) -> Path:
        target_dir = output_dir or self.save_dir or (Path.cwd() / "outputs" / "live_replays")
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        b_key = self.engine.blue_champ_key.lower()
        r_key = self.engine.red_champ_key.lower()
        out_path = target_dir / f"live_{b_key}_vs_{r_key}_{stamp}.html"
        payload = self.build_replay_payload()
        title = f"{payload['meta']['blue_label']} vs {payload['meta']['red_label']} (Live Replay)"
        return render_replay_3d_html(payload, out_path, title=title)


def _clamp_float(val: Any, lo: float, hi: float, default: float) -> float:
    try:
        f = float(val)
        if math.isnan(f) or math.isinf(f):
            return default
        return max(lo, min(hi, f))
    except (TypeError, ValueError):
        return default


@lru_cache(maxsize=1)
def _load_live_html_template() -> str:
    template = (_LIVE_ASSETS_DIR / "template.html").read_text(encoding="utf-8")
    base_css = (_REPLAY_3D_ASSETS_DIR / "styles.css").read_text(encoding="utf-8").removesuffix("\n")
    live_css = (_LIVE_ASSETS_DIR / "live_styles.css").read_text(encoding="utf-8").removesuffix("\n")
    js_dir = _REPLAY_3D_ASSETS_DIR / "js"
    shared_js = "\n".join((js_dir / name).read_text(encoding="utf-8") for name in _SHARED_JS_PARTS)
    live_js = (_LIVE_ASSETS_DIR / "06_live_play.js").read_text(encoding="utf-8")
    app_js = (shared_js + "\n" + live_js).removesuffix("\n")
    return (
        template
        .replace("__STYLE_CSS__", base_css + "\n" + live_css, 1)
        .replace("__APP_JS__", app_js, 1)
    )


def render_live_play_html(
    session: LiveMatchSession,
    *,
    title: str = "Top-Lane 1v1 Live vs AI",
    ddragon_version: str = "16.24.1",
    auto_load_assets_base: str | None = "/local_assets",
) -> str:
    """Render the interactive Three.js 3D live-play HTML page."""
    init_replay = session.build_replay_payload()
    init_replay["frames"] = init_replay["frames"][-1:]
    live_cfg = {
        "human_side": session.human_side,
        "ai_side": session.ai_side,
        "human_label": session.human_label,
        "ai_label": session.ai_label,
        "sub_dt": session.sub_dt,
    }
    payload_json = json.dumps(init_replay, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    live_cfg_json = json.dumps(live_cfg, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return (
        _load_live_html_template()
        .replace("__TITLE__", html.escape(title))
        .replace("__REPLAY_JSON__", payload_json)
        .replace("__LIVE_CFG_JSON__", live_cfg_json)
        .replace("__DDRAGON_VER__", html.escape(ddragon_version))
        .replace("__AUTO_ASSETS_BASE__", html.escape(auto_load_assets_base or ""))
    )


def create_live_play_server(
    session: LiveMatchSession,
    *,
    host: str = "127.0.0.1",
    port: int = 8766,
    assets_dir: Path | None = None,
    title: str = "Top-Lane 1v1 Live vs AI",
) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer serving the live 3D arena, SSE stream, and player input API."""
    resolved_assets = assets_dir.resolve() if assets_dir is not None else None

    class _LiveHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            del format, args

        def _send_json(self, code: int, obj: dict[str, Any]) -> None:
            raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:
            clean = self.path.split("?", 1)[0].split("#", 1)[0]
            if clean in ("/", "/index.html"):
                body = render_live_play_html(
                    session,
                    title=title,
                    auto_load_assets_base="/local_assets" if resolved_assets else "",
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            if clean == "/api/state":
                self._send_json(200, session.get_latest_packet())
                return

            if clean == "/api/stream":
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.send_header("Connection", "keep-alive")
                self.end_headers()
                last_seq = -1
                try:
                    pkt = session.get_latest_packet()
                    last_seq = int(pkt.get("seq", 0))
                    self.wfile.write(f"data: {json.dumps(pkt, ensure_ascii=False, separators=(',', ':'))}\n\n".encode("utf-8"))
                    self.wfile.flush()
                    while not session._stop_event.is_set():
                        seq, next_pkt = session.wait_next_packet(last_seq, timeout=1.0)
                        if next_pkt is not None:
                            last_seq = seq
                            chunk = f"data: {json.dumps(next_pkt, ensure_ascii=False, separators=(',', ':'))}\n\n".encode("utf-8")
                            self.wfile.write(chunk)
                            self.wfile.flush()
                        else:
                            self.wfile.write(b": keepalive\n\n")
                            self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    return
                return

            if clean.startswith("/local_assets/") and resolved_assets is not None:
                rel = clean[len("/local_assets/"):].lstrip("/")
                target = (resolved_assets / rel).resolve()
                if resolved_assets in target.parents and target.is_file():
                    data = target.read_bytes()
                    ctype = "model/gltf-binary" if target.suffix.lower() == ".glb" else "application/octet-stream"
                    self.send_response(200)
                    self.send_header("Content-Type", ctype)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return

            self.send_error(404)

        def do_POST(self) -> None:
            clean = self.path.split("?", 1)[0].split("#", 1)[0]
            length = int(self.headers.get("Content-Length", "0") or "0")
            raw = self.rfile.read(min(length, 65536)) if length > 0 else b"{}"
            try:
                body = json.loads(raw.decode("utf-8")) if raw else {}
            except json.JSONDecodeError:
                self._send_json(400, {"ok": False, "reason": "invalid_json"})
                return

            if clean == "/api/input":
                res = session.apply_human_command(body if isinstance(body, dict) else {})
                self._send_json(200, res)
                return

            if clean == "/api/save_replay":
                saved = session.save_replay_html()
                self._send_json(200, {"ok": True, "path": str(saved), "name": saved.name})
                return

            self.send_error(404)

    return ThreadingHTTPServer((host, port), _LiveHandler)
