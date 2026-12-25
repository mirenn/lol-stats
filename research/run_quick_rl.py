from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import sys
import time

if __name__ == "__main__" and os.name == "posix":
    import multiprocessing.forkserver as _forkserver

    _forkserver.ensure_running()

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sb3_contrib import MaskablePPO
from sb3_contrib.common.wrappers import ActionMasker
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv
import torch
import torch.nn.functional as F

RESEARCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = RESEARCH_DIR.parent
COLLECTOR_SRC = REPO_ROOT / "collector" / "src"
for p in (RESEARCH_DIR, COLLECTOR_SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from toplane_sim import (  # noqa: E402
    ACTION_NAMES,
    BASE_OBS_DIM,
    CHAMPION_SLOT_ID,
    DEFAULT_DECISION_DT,
    DEFAULT_FRAME_STACK,
    DEFAULT_RUNES,
    NUM_ACTIONS,
    OBS_DIM,
    RUNE_PRESETS,
    SIM_VERSION,
    OpponentPoolPolicy,
    ScriptedPolicy,
    TopLaneMatchupEnv,
    TopLaneSimEngine,
    evaluate_policy,
    fetch_ddragon_champion_stats,
    generate_matchup_playbook,
    record_episode_replay,
    render_replay_3d_html,
    render_replay_html,
)

VALID_CHAMPS = tuple(CHAMPION_SLOT_ID.keys())
VALID_RED_CHAMPS = VALID_CHAMPS
DEFAULT_CHAMP_RUNE_PRESET = {
    "Garen": "garen_phase_rush",
    "Ambessa": "ambessa_conqueror",
    "KSante": "ksante_grasp",
    "Aatrox": "aatrox_conqueror",
    "Teemo": "teemo_grasp",
    "Camille": "camille_grasp",
    "Darius": "darius_conqueror",
    "Fiora": "fiora_conqueror",
    "Sett": "sett_conqueror",
    "Mordekaiser": "mordekaiser_conqueror",
}
DEFAULT_RED_RUNE_PRESET = DEFAULT_CHAMP_RUNE_PRESET


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Local fast-iteration MaskablePPO RL trainer & evaluator (mirrors Notebook 2)."
    )
    parser.add_argument("--preset", default="custom", choices=["custom", "quick", "colab_pro", "deep"])
    parser.add_argument("--steps-per-stage", type=int, default=5000)
    parser.add_argument("--self-play-steps", type=int, default=0)
    parser.add_argument("--eval-episodes", type=int, default=None)
    parser.add_argument("--n-envs", type=int, default=4)
    parser.add_argument("--net-arch", type=int, nargs="+", default=None, help="MLP hidden layer sizes, e.g. 256 256")
    parser.add_argument("--subproc", action="store_true", help="Use SubprocVecEnv for Stage 1-3 parallel rollout workers")
    parser.add_argument("--calibration", type=Path, default=None, help="Optional matchup_calibration.json")
    parser.add_argument("--output-dir", type=Path, default=RESEARCH_DIR / "outputs" / "quick_rl")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--blue-champ", default="Garen", choices=list(VALID_CHAMPS))
    parser.add_argument("--red-champ", default="Ambessa", choices=list(VALID_RED_CHAMPS))
    parser.add_argument(
        "--red-champs",
        default=None,
        help="Optional comma-separated opponents for universal multi-matchup training (e.g. Ambessa,KSante,Aatrox,Darius or 'all')",
    )
    parser.add_argument(
        "--focus-champ",
        default=None,
        choices=list(VALID_RED_CHAMPS),
        help="Optional champion in --red-champs to assign 50%% matchup sampling weight",
    )
    parser.add_argument(
        "--resume-blue-model",
        type=Path,
        default=None,
        help="Optional saved Blue MaskablePPO model.zip to resume training from (continual learning)",
    )
    parser.add_argument(
        "--resume-red-dir",
        type=Path,
        default=None,
        help="Optional directory containing <red>_model.zip checkpoints to resume Red models from",
    )
    parser.add_argument(
        "--resume-selfplay-only",
        action="store_true",
        help="When resuming Blue (--resume-blue-model), skip Stage 1-3 vs Scripted and enter Self-Play directly",
    )
    parser.add_argument(
        "--exclude-resume-reds",
        default=None,
        help="Optional comma-separated Red champions to train fresh even when present in --resume-red-dir, e.g. Ambessa",
    )
    parser.add_argument(
        "--universal-blue-step-mult",
        type=float,
        default=2.0,
        help="Step multiplier applied to Blue stages & Self-Play rounds in universal multi-matchup mode (default: 2.0)",
    )
    parser.add_argument("--blue-rune-preset", default=None, choices=sorted(RUNE_PRESETS))
    parser.add_argument("--red-rune-preset", default=None, choices=sorted(RUNE_PRESETS))
    parser.add_argument("--blue-spell", default="tp", choices=["tp", "ignite"])
    parser.add_argument("--red-spell", default="tp", choices=["tp", "ignite"])
    parser.add_argument(
        "--decision-dt",
        type=float,
        default=DEFAULT_DECISION_DT,
        help="RL decision interval in seconds (default: 0.4; supports 0.25, 0.4, 0.5, 1.0)",
    )
    parser.add_argument(
        "--frame-stack",
        type=int,
        default=DEFAULT_FRAME_STACK,
        help="Number of stacked observation frames for short-term memory (default: 2)",
    )
    return parser.parse_args()


def _mask_fn(env):
    return env.action_masks()


class _StepProgressCallback(BaseCallback):
    def __init__(self, stage_name: str, target_steps: int, interval: int = 20_000) -> None:
        super().__init__(verbose=0)
        self.stage_name = stage_name
        self.target_steps = target_steps
        self.interval = max(5_000, interval)
        self._start_steps: int | None = None
        self._next_report = self.interval
        self._t0 = time.monotonic()

    def _on_training_start(self) -> None:
        self._start_steps = self.model.num_timesteps
        self._t0 = time.monotonic()

    def _on_step(self) -> bool:
        assert self._start_steps is not None
        done_steps = self.model.num_timesteps - self._start_steps
        if done_steps >= self._next_report:
            dt = max(1e-3, time.monotonic() - self._t0)
            print(
                f"    [{self.stage_name}] {done_steps:,}/{self.target_steps:,} steps "
                f"({done_steps / dt:,.0f} steps/s, {dt:.1f}s)",
                flush=True,
            )
            while self._next_report <= done_steps:
                self._next_report += self.interval
        return True


def warmstart_ppo_from_scripted(
    ppo_model: MaskablePPO,
    *,
    engine_factory,
    agent_side: int,
    champ_key: str,
    opp_key: str | None = None,
    opp_keys: list[str] | tuple[str, ...] | None = None,
    n_episodes: int = 12,
    epochs: int = 12,
    batch_size: int = 256,
    base_seed: int = 900,
) -> float:
    """Behavior-cloning warm-start from ScriptedPolicy so PPO starts with real CS/combo/recall habits."""
    obs_rows: list[list[float]] = []
    mask_rows: list[list[bool]] = []
    act_rows: list[int] = []
    resolved_opps = list(opp_keys) if opp_keys else ([opp_key] if opp_key else ["Ambessa"])

    for ep in range(n_episodes):
        ep_opp = resolved_opps[ep % len(resolved_opps)]
        eng = engine_factory(ep_opp, base_seed + ep) if opp_keys is not None else engine_factory(base_seed + ep)
        prof_self = "standard" if ep % 2 == 0 else "aggressive"
        prof_opp = "standard" if (ep // 2) % 2 == 0 else "aggressive"
        self_pol = ScriptedPolicy(champ_key, profile=prof_self, seed=base_seed + ep * 3 + 1)
        opp_pol = ScriptedPolicy(ep_opp, profile=prof_opp, seed=base_seed + ep * 3 + 2)
        done = False
        while not done:
            ob_b, mb_b = eng.get_observation(0), eng.get_action_mask(0)
            ob_r, mb_r = eng.get_observation(1), eng.get_action_mask(1)
            if agent_side == 0:
                ab = int(self_pol(ob_b, mb_b, eng, 0))
                ar = int(opp_pol(ob_r, mb_r, eng, 1))
                obs_rows.append(ob_b)
                mask_rows.append(mb_b)
                act_rows.append(ab)
            else:
                ab = int(opp_pol(ob_b, mb_b, eng, 0))
                ar = int(self_pol(ob_r, mb_r, eng, 1))
                obs_rows.append(ob_r)
                mask_rows.append(mb_r)
                act_rows.append(ar)
            _, _, term, trunc, _ = eng.step(ab, ar, agent_side=agent_side)
            done = term or trunc

    device = ppo_model.device
    obs_t = torch.tensor(obs_rows, dtype=torch.float32, device=device)
    mask_t = torch.tensor(mask_rows, dtype=torch.bool, device=device)
    act_t = torch.tensor(act_rows, dtype=torch.long, device=device)

    actor_params = (
        list(ppo_model.policy.pi_features_extractor.parameters())
        + list(ppo_model.policy.mlp_extractor.policy_net.parameters())
        + list(ppo_model.policy.action_net.parameters())
    )
    opt = torch.optim.Adam(actor_params, lr=1e-3)
    ppo_model.policy.set_training_mode(True)
    n_samples = obs_t.shape[0]
    last_loss = 0.0
    for _ in range(epochs):
        perm = torch.randperm(n_samples, device=device)
        for start in range(0, n_samples, batch_size):
            idx = perm[start : start + batch_size]
            feat = ppo_model.policy.extract_features(obs_t[idx], ppo_model.policy.pi_features_extractor)
            lat_pi = ppo_model.policy.mlp_extractor.forward_actor(feat)
            logits = ppo_model.policy.action_net(lat_pi).masked_fill(~mask_t[idx], -1e9)
            loss = F.cross_entropy(logits, act_t[idx])
            opt.zero_grad()
            loss.backward()
            opt.step()
            last_loss = float(loss.item())
    ppo_model.policy.set_training_mode(False)
    print(f"  [BC Warm-Start {champ_key}] samples={n_samples} | epochs={epochs} | ce_loss={last_loss:.4f}")
    return last_loss


def main() -> int:
    t0 = time.monotonic()
    args = parse_args()
    out_dir = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    calibration_data = None
    if args.calibration is not None:
        if not args.calibration.is_file():
            raise FileNotFoundError(f"Calibration JSON not found: {args.calibration}")
        calibration_data = json.loads(args.calibration.read_text(encoding="utf-8"))
        print("Loaded calibration:", args.calibration)
    else:
        cal_candidates = [
            Path("/content/drive/MyDrive/lol_stats_matchup_lab/matchup_calibration.json"),
            REPO_ROOT / "collector" / "data" / "matchups" / "matchup_calibration.json",
        ]
        auto_cal = next((p for p in cal_candidates if p.is_file()), None)
        if auto_cal is not None:
            calibration_data = json.loads(auto_cal.read_text(encoding="utf-8"))
            print(f"Auto-detected calibration: {auto_cal}")

    preset_cfgs = {
        "custom": {
            "stage_steps": (args.steps_per_stage, args.steps_per_stage, args.steps_per_stage),
            "red_stage_steps": (args.steps_per_stage, args.steps_per_stage, args.steps_per_stage),
            "sp_round_steps": (
                (
                    args.self_play_steps,
                    max(1_000, args.self_play_steps // 2),
                    max(1_000, args.self_play_steps // 2),
                )
                if args.self_play_steps > 0
                else (0, 0, 0)
            ),
            "default_eval": 15,
            "default_arch": [128, 128],
            "ppo_n_steps": min(512, max(128, args.steps_per_stage // max(1, args.n_envs))),
            "ppo_batch_size": 128,
            "ppo_n_epochs": 4,
        },
        "quick": {
            "stage_steps": (20_000, 30_000, 30_000),
            "red_stage_steps": (20_000, 30_000, 30_000),
            "sp_round_steps": (20_000, 15_000, 10_000),
            "default_eval": 15,
            "default_arch": [128, 128],
            "ppo_n_steps": 512,
            "ppo_batch_size": 128,
            "ppo_n_epochs": 4,
        },
        "colab_pro": {
            "stage_steps": (60_000, 100_000, 100_000),
            "red_stage_steps": (60_000, 100_000, 100_000),
            "sp_round_steps": (60_000, 50_000, 30_000),
            "default_eval": 30,
            "default_arch": [256, 256],
            "ppo_n_steps": 1024,
            "ppo_batch_size": 256,
            "ppo_n_epochs": 6,
        },
        "deep": {
            "stage_steps": (100_000, 160_000, 160_000),
            "red_stage_steps": (100_000, 160_000, 160_000),
            "sp_round_steps": (100_000, 80_000, 60_000),
            "default_eval": 40,
            "default_arch": [256, 256],
            "ppo_n_steps": 1024,
            "ppo_batch_size": 256,
            "ppo_n_epochs": 6,
        },
    }
    cfg = preset_cfgs[args.preset]
    if args.universal_blue_step_mult <= 0.0:
        raise ValueError(f"--universal-blue-step-mult must be > 0, got {args.universal_blue_step_mult}")
    blue_champ = args.blue_champ
    if args.red_champs:
        if args.red_champs.strip().lower() == "all":
            red_champs = [c for c in VALID_RED_CHAMPS if c != blue_champ]
        else:
            raw_reds = [x.strip() for x in args.red_champs.split(",") if x.strip()]
            red_champs = []
            for x in raw_reds:
                if x not in VALID_RED_CHAMPS:
                    raise ValueError(f"Unsupported red champ {x!r}; expected one of {VALID_RED_CHAMPS}")
                if x not in red_champs:
                    red_champs.append(x)
        if not red_champs:
            raise ValueError("--red-champs must contain at least one champion.")
    else:
        red_champs = [args.red_champ]

    is_universal = len(red_champs) > 1
    blue_step_mult = float(args.universal_blue_step_mult) if is_universal else 1.0

    valid_red_by_lower = {rc.lower(): rc for rc in VALID_RED_CHAMPS}
    excluded_resume_reds: set[str] = set()
    if args.exclude_resume_reds:
        for raw_ex in args.exclude_resume_reds.split(","):
            key = raw_ex.strip().lower()
            if not key:
                continue
            if key not in valid_red_by_lower:
                raise ValueError(
                    f"Unsupported champion in --exclude-resume-reds: {raw_ex!r}; expected one of {VALID_RED_CHAMPS}"
                )
            excluded_resume_reds.add(valid_red_by_lower[key])

    dt_scale = max(1.0, 1.0 / max(0.25, args.decision_dt))
    stage_steps = tuple(max(1, int(round(s * blue_step_mult))) for s in cfg["stage_steps"])
    red_stage_steps = cfg["red_stage_steps"]
    red_sp_round_steps = cfg["sp_round_steps"]
    blue_sp_round_steps = tuple(
        (max(1, int(round(s * blue_step_mult))) if s > 0 else 0)
        for s in red_sp_round_steps
    )
    sp_round_steps = red_sp_round_steps
    self_play_steps = sum(red_sp_round_steps)
    blue_self_play_steps = sum(blue_sp_round_steps)
    if args.resume_selfplay_only:
        if args.resume_blue_model is None:
            raise ValueError("--resume-selfplay-only requires --resume-blue-model")
        if self_play_steps <= 0:
            raise ValueError("--resume-selfplay-only requires self-play steps > 0")
    eval_episodes = args.eval_episodes if args.eval_episodes is not None else cfg["default_eval"]
    net_arch = list(args.net_arch) if args.net_arch else list(cfg["default_arch"])
    if args.preset == "custom":
        ppo_n_steps = cfg["ppo_n_steps"]
    else:
        scaled_n_steps = int(min(2048, round(cfg["ppo_n_steps"] * dt_scale)))
        target_rollout = 8192 if args.preset in ("colab_pro", "deep") else 4096
        env_capped = max(256, (target_rollout // max(1, args.n_envs) // 64) * 64)
        ppo_n_steps = min(scaled_n_steps, env_capped)
    ppo_batch_size = cfg["ppo_batch_size"]
    ppo_n_epochs = cfg["ppo_n_epochs"]
    gamma_eff = round(0.995 ** args.decision_dt, 5)
    expected_obs_dim = BASE_OBS_DIM * args.frame_stack
    device_label = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
    print(
        f"Sim={SIM_VERSION} (dt={args.decision_dt}s, stack={args.frame_stack}, obs={expected_obs_dim}, act={NUM_ACTIONS}, gamma={gamma_eff}) | "
        f"Device: {device_label} (cpus={os.cpu_count() or 1}) | Preset: {args.preset} | "
        f"BlueMult={blue_step_mult:g}x | BlueSteps={stage_steps} | RedSteps={red_stage_steps} | "
        f"SelfPlayBlue={blue_sp_round_steps} (total={blue_self_play_steps:,}) | "
        f"SelfPlayRed={red_sp_round_steps} (total={self_play_steps:,}/champ) | "
        f"NetArch={net_arch} | n_steps={ppo_n_steps} | Envs={args.n_envs} (subproc={bool(args.subproc and args.n_envs >= 2)})"
    )

    if args.focus_champ and is_universal:
        if args.focus_champ not in red_champs:
            raise ValueError(f"--focus-champ {args.focus_champ!r} must be in {red_champs}")
        other_w = 0.5 / (len(red_champs) - 1)
        champ_weights = [0.5 if rc == args.focus_champ else other_w for rc in red_champs]
        primary_red = args.focus_champ
    else:
        champ_weights = [1.0 / len(red_champs)] * len(red_champs)
        primary_red = args.focus_champ if (args.focus_champ in red_champs) else red_champs[0]

    red_rune_presets_map: dict[str, str] = {}
    red_runes_by_champ: dict[str, Any] = {}
    stats_override = {blue_champ: fetch_ddragon_champion_stats(blue_champ)}
    for rc in red_champs:
        r_preset = args.red_rune_preset if (not is_universal and args.red_rune_preset) else DEFAULT_RED_RUNE_PRESET[rc]
        red_rune_presets_map[rc] = r_preset
        red_runes_by_champ[rc] = RUNE_PRESETS[r_preset]
        stats_override[rc] = fetch_ddragon_champion_stats(rc)

    blue_rune_preset_name = args.blue_rune_preset or DEFAULT_CHAMP_RUNE_PRESET[blue_champ]
    blue_runes = RUNE_PRESETS[blue_rune_preset_name]
    print(f"OBS_DIM={expected_obs_dim} (base={BASE_OBS_DIM} x stack={args.frame_stack}) | Blue={blue_champ} ({args.blue_spell.upper()}, {blue_runes.summary()})")
    for rc, w in zip(red_champs, champ_weights):
        st = stats_override[rc]
        print(
            f"  Red={rc} (w={w:.2f}, AD/lvl={st.ad_per_level}): "
            f"{args.red_spell.upper()} | {red_runes_by_champ[rc].summary()}"
        )

    def make_engine_for(
        rc: str,
        s: int,
        *,
        blue_build_mode: str = "rl",
        red_build_mode: str = "standard",
    ) -> TopLaneSimEngine:
        return TopLaneMatchupEnv(
            blue_champ=blue_champ,
            red_champ=rc,
            blue_build_mode=blue_build_mode,
            red_build_mode=red_build_mode,
            blue_runes=blue_runes,
            red_runes=red_runes_by_champ[rc],
            blue_spell=args.blue_spell,
            red_spell=args.red_spell,
            champion_stats_override=stats_override,
            calibration_weights=calibration_data,
            decision_dt=args.decision_dt,
            frame_stack=args.frame_stack,
            seed=s,
        ).engine

    # 1. Diagnostic 14m rollout trace (Scripted vs Scripted for primary_red)
    diag_eng = make_engine_for(primary_red, args.seed, blue_build_mode="standard", red_build_mode="standard")
    pb = ScriptedPolicy(blue_champ, profile="standard", seed=1)
    pr = ScriptedPolicy(primary_red, profile="standard", seed=2)
    trace = []
    done = False
    while not done:
        ab = pb(diag_eng.get_observation(0), diag_eng.get_action_mask(0), diag_eng, 0)
        ar = pr(diag_eng.get_observation(1), diag_eng.get_action_mask(1), diag_eng, 1)
        _, _, term, trunc, info = diag_eng.step(ab, ar, agent_side=0)
        b, r = diag_eng.champs[0], diag_eng.champs[1]
        trace.append(
            {
                "t": diag_eng.t,
                "b_pos": b.pos,
                "r_pos": r.pos,
                "b_hp": b.hp / max(1.0, b.max_hp),
                "r_hp": r.hp / max(1.0, r.max_hp),
                "gold_diff": info["gold_diff"],
                "xp_diff": info["xp_diff"],
            }
        )
        done = term or trunc

    df_tr = pd.DataFrame(trace)
    fig, axes = plt.subplots(3, 1, figsize=(12, 8.5), sharex=True)
    axes[0].plot(df_tr["t"], df_tr["b_pos"], label=f"{blue_champ} Pos (s)", color="#2563eb")
    axes[0].plot(df_tr["t"], df_tr["r_pos"], label=f"{primary_red} Pos (s)", color="#dc2626")
    axes[0].axhline(0.28, color="navy", linestyle=":")
    axes[0].axhline(0.72, color="maroon", linestyle=":")
    axes[0].set_ylabel("Lane Pos")
    axes[0].legend(loc="upper right")

    axes[1].plot(df_tr["t"], df_tr["b_hp"], label=f"{blue_champ} HP%", color="#2563eb")
    axes[1].plot(df_tr["t"], df_tr["r_hp"], label=f"{primary_red} HP%", color="#dc2626")
    axes[1].set_ylabel("HP Frac")
    axes[1].legend(loc="upper right")

    axes[2].plot(df_tr["t"], df_tr["gold_diff"], label="Gold Diff", color="#eab308")
    axes[2].plot(df_tr["t"], df_tr["xp_diff"], label="XP Diff", color="#16a34a")
    axes[2].axhline(0, color="gray", linestyle="--")
    axes[2].set_ylabel("Diff")
    axes[2].set_xlabel("Match Time (sec)")
    axes[2].legend(loc="upper left")

    plt.suptitle(f"Diagnostic 14m Trace: Scripted {blue_champ} vs Scripted {primary_red}", fontweight="bold")
    plt.tight_layout()
    diag_path = out_dir / "01_diagnostic_trace.png"
    plt.savefig(diag_path, dpi=150)
    plt.close(fig)

    # 2. Helpers for Multi-Matchup VecEnv, Checkpoint Resume, and PPO Policies
    def build_vec_env(
        opponent_profile: str = "standard",
        *,
        agent_side: int = 0,
        active_reds: list[str] | None = None,
        active_weights: list[float] | None = None,
        opponent_policy=None,
        opponent_policy_by_champ: dict[str, Any] | None = None,
        blue_build_mode: str = "rl",
        red_build_mode: str = "standard",
        use_subproc: bool = False,
    ) -> DummyVecEnv | SubprocVecEnv:
        env_reds = active_reds or red_champs
        env_weights = active_weights or ([1.0 / len(env_reds)] * len(env_reds) if len(env_reds) != len(red_champs) else champ_weights)

        def _make(idx: int):
            def _init():
                env = TopLaneMatchupEnv(
                    agent_side=agent_side,
                    blue_champ=blue_champ,
                    red_champ=env_reds[0],
                    red_champs=env_reds,
                    red_champ_weights=env_weights,
                    blue_build_mode=blue_build_mode,
                    red_build_mode=red_build_mode,
                    blue_runes=blue_runes,
                    red_runes_by_champ=red_runes_by_champ,
                    blue_spell=args.blue_spell,
                    red_spell=args.red_spell,
                    opponent_profile=opponent_profile,
                    opponent_policy=opponent_policy,
                    opponent_policy_by_champ=opponent_policy_by_champ,
                    champion_stats_override=stats_override,
                    calibration_weights=calibration_data,
                    decision_dt=args.decision_dt,
                    frame_stack=args.frame_stack,
                    seed=args.seed + idx,
                )
                return ActionMasker(env, _mask_fn)

            return _init

        fns = [_make(i) for i in range(args.n_envs)]
        if use_subproc and args.subproc and args.n_envs >= 2:
            return SubprocVecEnv(fns)
        return DummyVecEnv(fns)

    def _load_and_validate_ppo(ckpt_path: Path, env, role_label: str) -> MaskablePPO:
        if not ckpt_path.is_file():
            raise FileNotFoundError(f"{role_label} checkpoint not found: {ckpt_path}")
        loaded = MaskablePPO.load(str(ckpt_path), env=env)
        obs_shape = tuple(getattr(loaded.observation_space, "shape", ()))
        act_n = int(getattr(loaded.action_space, "n", -1))
        if obs_shape != (expected_obs_dim,) or act_n != NUM_ACTIONS:
            raise ValueError(
                f"{role_label} checkpoint {ckpt_path} has obs={obs_shape}, actions={act_n}, "
                f"expected obs=({expected_obs_dim},), actions={NUM_ACTIONS} for Sim {SIM_VERSION}. "
                f"Train a fresh {SIM_VERSION} base model without --resume-blue-model."
            )
        return loaded

    def _make_policy_fn(ppo_obj: MaskablePPO):
        def _policy(obs, mask, engine, side):
            del engine, side
            act, _ = ppo_obj.predict(
                np.asarray(obs, dtype=np.float32),
                action_masks=np.asarray(mask, dtype=bool),
                deterministic=True,
            )
            return int(act)

        return _policy

    def _clone_frozen_policy(ppo_obj: MaskablePPO):
        """Return an immutable inference-only policy snapshot for symmetric FSP self-play."""
        buf = io.BytesIO()
        ppo_obj.save(buf)
        buf.seek(0)
        frozen = MaskablePPO.load(buf, device=ppo_obj.device)
        frozen.policy.set_training_mode(False)
        return _make_policy_fn(frozen)

    def _make_blue_pool_by_champ(profiles_and_weights: list[tuple[str, float]], seed_base: int) -> dict[str, OpponentPoolPolicy]:
        pools: dict[str, OpponentPoolPolicy] = {}
        for rc_idx, rc in enumerate(red_champs):
            pols = [
                ScriptedPolicy(rc, profile=prof, seed=seed_base + rc_idx * 10 + p_idx)
                for p_idx, (prof, _) in enumerate(profiles_and_weights)
            ]
            wts = [w for _, w in profiles_and_weights]
            pools[rc] = OpponentPoolPolicy(pols, weights=wts, seed=seed_base + rc_idx * 10 + 9)
        return pools

    garen_stages = [
        ("passive_farmer+rookie", 0.030, [("passive_farmer", 0.35), ("rookie", 0.65)]),
        ("rookie+standard", 0.025, [("rookie", 0.35), ("standard", 0.65)]),
        ("standard+aggressive", 0.015, [("standard", 0.50), ("aggressive", 0.50)]),
    ]

    resumed_blue = args.resume_blue_model is not None
    model: MaskablePPO | None = None
    active_stages = list(enumerate(garen_stages, start=1))
    if resumed_blue and args.resume_selfplay_only:
        assert args.resume_blue_model is not None
        active_stages = []
        init_opp_map = _make_blue_pool_by_champ([("standard", 1.0)], seed_base=args.seed + 5)
        init_vec_env = build_vec_env(
            agent_side=0,
            opponent_policy_by_champ=init_opp_map,
            blue_build_mode="rl",
            red_build_mode="rl",
            use_subproc=False,
        )
        model = _load_and_validate_ppo(args.resume_blue_model, init_vec_env, "Blue")
        model.lr_schedule = lambda _: 1.0e-4
        model.ent_coef = 0.015
        init_vec_env.close()
        print(
            f"[Resume Blue] Loaded checkpoint -> {args.resume_blue_model}; "
            "skipping Stage 1-3 (--resume-selfplay-only), entering Self-Play directly."
        )
    elif resumed_blue:
        # Continual learning: skip warm-start and Stage 1 rookie farmers; fine-tune Stage 2-3 directly.
        active_stages = active_stages[1:]

    for stage_idx, (stage_label, stage_ent, prof_wts) in active_stages:
        garen_stage_steps = stage_steps[stage_idx - 1]
        stage_opp_map = _make_blue_pool_by_champ(prof_wts, seed_base=args.seed + stage_idx * 20)
        vec_env = build_vec_env(
            agent_side=0,
            opponent_policy_by_champ=stage_opp_map,
            blue_build_mode="rl",
            red_build_mode="standard",
            use_subproc=True,
        )
        if model is None:
            if resumed_blue:
                assert args.resume_blue_model is not None
                model = _load_and_validate_ppo(args.resume_blue_model, vec_env, "Blue")
                model.lr_schedule = lambda _: 1.0e-4
                model.ent_coef = min(0.015, stage_ent)
                print(f"[Resume Blue] Loaded checkpoint -> {args.resume_blue_model}")
            else:
                model = MaskablePPO(
                    "MlpPolicy",
                    vec_env,
                    learning_rate=1.5e-4,
                    n_steps=ppo_n_steps,
                    batch_size=ppo_batch_size,
                    n_epochs=ppo_n_epochs,
                    gamma=gamma_eff,
                    gae_lambda=0.95,
                    clip_range=0.15,
                    ent_coef=0.012,
                    policy_kwargs={"net_arch": net_arch},
                    verbose=0,
                    seed=args.seed,
                )
                warmstart_ppo_from_scripted(
                    model,
                    engine_factory=make_engine_for,
                    agent_side=0,
                    champ_key=blue_champ,
                    opp_keys=red_champs,
                    n_episodes=max(12, 6 * len(red_champs)),
                    base_seed=args.seed + 900,
                )
        else:
            model.ent_coef = min(0.015, stage_ent)
            model.set_env(vec_env)
        print(f"[Stage {stage_idx}] Training Universal {blue_champ} vs {red_champs} ({stage_label}, {garen_stage_steps:,} steps)...")
        model.learn(
            total_timesteps=garen_stage_steps,
            reset_num_timesteps=False,
            callback=_StepProgressCallback(f"Stage {stage_idx}", garen_stage_steps),
        )
        vec_env.close()

    assert model is not None
    red_models: dict[str, MaskablePPO] = {}
    red_policies: dict[str, Any] = {}
    resumed_red: list[str] = []

    if self_play_steps > 0:
        red_sp_r1_steps, red_sp_r2_steps, red_sp_r3_steps = red_sp_round_steps
        blue_sp_r1_steps, blue_sp_r2_steps, blue_sp_r3_steps = blue_sp_round_steps
        sp_n_steps = (
            ppo_n_steps
            if args.preset != "custom"
            else min(512, max(128, red_sp_r1_steps // max(1, args.n_envs)))
        )
        red_resumed_r1_steps = max(min(30_000, red_sp_r1_steps), red_sp_r1_steps // 2)

        # Immutable Round-0 snapshot of Blue before any self-play updates
        blue_snap_r0 = _clone_frozen_policy(model)

        red_stages = [
            (
                "passive_farmer+rookie",
                0.030,
                OpponentPoolPolicy(
                    [
                        ScriptedPolicy(blue_champ, profile="passive_farmer", seed=args.seed + 31),
                        ScriptedPolicy(blue_champ, profile="rookie", seed=args.seed + 32),
                    ],
                    weights=[0.35, 0.65],
                    seed=args.seed + 33,
                ),
            ),
            (
                "rookie+standard",
                0.025,
                OpponentPoolPolicy(
                    [
                        ScriptedPolicy(blue_champ, profile="rookie", seed=args.seed + 34),
                        ScriptedPolicy(blue_champ, profile="standard", seed=args.seed + 35),
                    ],
                    weights=[0.35, 0.65],
                    seed=args.seed + 36,
                ),
            ),
            (
                "standard+aggressive",
                0.015,
                OpponentPoolPolicy(
                    [
                        ScriptedPolicy(blue_champ, profile="standard", seed=args.seed + 37),
                        ScriptedPolicy(blue_champ, profile="aggressive", seed=args.seed + 38),
                    ],
                    weights=[0.50, 0.50],
                    seed=args.seed + 39,
                ),
            ),
        ]

        # Stage 4a + Stage 4b-Red (Round 1): train fresh or resume each Red champion with RL item branching
        red_snaps_r1: dict[str, Any] = {}
        for rc_idx, rc in enumerate(red_champs):
            if args.resume_red_dir and rc in excluded_resume_reds:
                print(f"[Resume Red:{rc}] Excluded via --exclude-resume-reds; training fresh from Stage 4a...")
                ckpt_rc = None
            else:
                ckpt_rc = (args.resume_red_dir / f"{rc.lower()}_model.zip") if args.resume_red_dir else None
            rc_pool_4b = OpponentPoolPolicy(
                [
                    ScriptedPolicy(blue_champ, profile="standard", seed=args.seed + 15 + rc_idx * 10),
                    ScriptedPolicy(blue_champ, profile="aggressive", seed=args.seed + 17 + rc_idx * 10),
                    blue_snap_r0,
                ],
                weights=[0.25, 0.25, 0.50],
                seed=args.seed + 16 + rc_idx * 10,
            )
            if ckpt_rc is not None and ckpt_rc.is_file():
                red_env_4b = build_vec_env(
                    agent_side=1,
                    active_reds=[rc],
                    opponent_policy=rc_pool_4b,
                    blue_build_mode="rl",
                    red_build_mode="rl",
                )
                rc_model = _load_and_validate_ppo(ckpt_rc, red_env_4b, f"Red({rc})")
                rc_model.lr_schedule = lambda _: 1.0e-4
                rc_model.ent_coef = 0.012
                resumed_red.append(rc)
                print(
                    f"[Resume Red:{rc}] Loaded checkpoint -> {ckpt_rc}; skipping Stage 4a, "
                    f"Round 1 co-evolving ({red_resumed_r1_steps:,} steps, red_build_mode=rl)..."
                )
                rc_model.learn(
                    total_timesteps=red_resumed_r1_steps,
                    reset_num_timesteps=False,
                    callback=_StepProgressCallback(f"Stage 4b-{rc}", red_resumed_r1_steps),
                )
                red_env_4b.close()
            else:
                rc_model: MaskablePPO | None = None
                for cur_idx, (a_label, a_ent, a_opp) in enumerate(red_stages, start=1):
                    rc_cur_steps = red_stage_steps[cur_idx - 1]
                    rc_cur_env = build_vec_env(
                        agent_side=1,
                        active_reds=[rc],
                        opponent_policy=a_opp,
                        blue_build_mode="standard",
                        red_build_mode="rl",
                        use_subproc=True,
                    )
                    if rc_model is None:
                        rc_model = MaskablePPO(
                            "MlpPolicy",
                            rc_cur_env,
                            learning_rate=1.5e-4,
                            n_steps=sp_n_steps,
                            batch_size=ppo_batch_size,
                            n_epochs=ppo_n_epochs,
                            gamma=gamma_eff,
                            gae_lambda=0.95,
                            clip_range=0.15,
                            ent_coef=0.012,
                            policy_kwargs={"net_arch": net_arch},
                            verbose=0,
                            seed=args.seed + 10 + rc_idx,
                        )
                        warmstart_ppo_from_scripted(
                            rc_model,
                            engine_factory=lambda s, _rc=rc: make_engine_for(
                                _rc, s, blue_build_mode="standard", red_build_mode="rl"
                            ),
                            agent_side=1,
                            champ_key=rc,
                            opp_key=blue_champ,
                            base_seed=args.seed + 1100 + rc_idx * 50,
                        )
                    else:
                        rc_model.ent_coef = min(0.015, a_ent)
                        rc_model.set_env(rc_cur_env)
                    print(
                        f"[Stage 4a.{cur_idx}][{rc}] Training {rc} (RL shop) vs {blue_champ} "
                        f"({a_label}, {rc_cur_steps:,} steps)..."
                    )
                    rc_model.learn(
                        total_timesteps=rc_cur_steps,
                        reset_num_timesteps=False,
                        callback=_StepProgressCallback(f"Stage 4a.{cur_idx}-{rc}", rc_cur_steps),
                    )
                    rc_cur_env.close()

                assert rc_model is not None
                _rc_diag_pol = _make_policy_fn(rc_model)
                rc_diag = evaluate_policy(
                    lambda s, _rc=rc: make_engine_for(_rc, s, blue_build_mode="standard", red_build_mode="rl"),
                    _rc_diag_pol,
                    ScriptedPolicy(blue_champ, profile="standard", seed=args.seed + 12 + rc_idx),
                    n_episodes=4,
                    agent_side=1,
                    base_seed=2500 + rc_idx * 20,
                )
                rc_cs_avg = round(
                    sum(r["frames"][-1]["cs"] for r in rc_diag["records"] if r.get("frames"))
                    / max(1, len(rc_diag["records"])),
                    1,
                )
                print(
                    f"  [Stage 4a Eval][{rc}] RedCS={rc_cs_avg:.1f} | GoldDiff@14={rc_diag['mean_gold_diff_14']:+.1f} | "
                    f"Kills={rc_diag['mean_solo_kills_14']:.1f} | Deaths={rc_diag['mean_deaths_14']:.1f}"
                )

                rc_model.lr_schedule = lambda _: 1.5e-4
                rc_model.ent_coef = 0.015
                red_env_4b = build_vec_env(
                    agent_side=1,
                    active_reds=[rc],
                    opponent_policy=rc_pool_4b,
                    blue_build_mode="rl",
                    red_build_mode="rl",
                )
                rc_model.set_env(red_env_4b)
                print(f"[Stage 4b][{rc}] Round 1 co-evolving {rc} vs {blue_champ} Pool ({red_sp_r1_steps:,} steps)...")
                rc_model.learn(
                    total_timesteps=red_sp_r1_steps,
                    reset_num_timesteps=False,
                    callback=_StepProgressCallback(f"Stage 4b-{rc}", red_sp_r1_steps),
                )
                red_env_4b.close()

            red_models[rc] = rc_model
            red_snaps_r1[rc] = _clone_frozen_policy(rc_model)

        # Stage 4b-Blue (Round 1): Universal Blue vs Multi-Matchup Red Pool (scaled steps for multi-matchup)
        model.lr_schedule = lambda _: 1.5e-4
        model.ent_coef = 0.015
        blue_pools_4b = {
            rc: OpponentPoolPolicy(
                [
                    ScriptedPolicy(rc, profile="standard", seed=args.seed + 20 + rc_idx * 5),
                    ScriptedPolicy(rc, profile="aggressive", seed=args.seed + 21 + rc_idx * 5),
                    red_snaps_r1[rc],
                ],
                weights=[0.25, 0.25, 0.50],
                seed=args.seed + 22 + rc_idx * 5,
            )
            for rc_idx, rc in enumerate(red_champs)
        }
        garen_env_4b = build_vec_env(
            agent_side=0,
            opponent_policy_by_champ=blue_pools_4b,
            blue_build_mode="rl",
            red_build_mode="rl",
        )
        model.set_env(garen_env_4b)
        print(f"[Stage 4b] Round 1 Self-Play {blue_champ} vs {red_champs} ({blue_sp_r1_steps:,} steps)...")
        model.learn(
            total_timesteps=blue_sp_r1_steps,
            reset_num_timesteps=False,
            callback=_StepProgressCallback("Stage 4b-Blue", blue_sp_r1_steps),
        )
        garen_env_4b.close()
        blue_snap_r1 = _clone_frozen_policy(model)

        # Stage 4c (Round 2): Symmetric alternating FSP co-evolution with historical snapshots
        red_snaps_r2: dict[str, Any] = {}
        for rc_idx, rc in enumerate(red_champs):
            rc_model = red_models[rc]
            rc_model.lr_schedule = lambda _: 1.0e-4
            rc_model.ent_coef = 0.012
            rc_pool_4c = OpponentPoolPolicy(
                [
                    ScriptedPolicy(blue_champ, profile="standard", seed=args.seed + 25 + rc_idx * 5),
                    ScriptedPolicy(blue_champ, profile="aggressive", seed=args.seed + 27 + rc_idx * 5),
                    blue_snap_r0,
                    blue_snap_r1,
                ],
                weights=[0.20, 0.15, 0.20, 0.45],
                seed=args.seed + 26 + rc_idx * 5,
            )
            rc_env_4c = build_vec_env(
                agent_side=1,
                active_reds=[rc],
                opponent_policy=rc_pool_4c,
                blue_build_mode="rl",
                red_build_mode="rl",
            )
            rc_model.set_env(rc_env_4c)
            print(f"[Stage 4c][{rc}] Round 2 FSP counter-tuning {rc} vs {blue_champ} Pool ({red_sp_r2_steps:,} steps)...")
            rc_model.learn(
                total_timesteps=red_sp_r2_steps,
                reset_num_timesteps=False,
                callback=_StepProgressCallback(f"Stage 4c-{rc}", red_sp_r2_steps),
            )
            rc_env_4c.close()
            red_snaps_r2[rc] = _clone_frozen_policy(rc_model)

        model.lr_schedule = lambda _: 1.0e-4
        model.ent_coef = 0.012
        blue_pools_4c = {
            rc: OpponentPoolPolicy(
                [
                    ScriptedPolicy(rc, profile="standard", seed=args.seed + 30 + rc_idx * 5),
                    ScriptedPolicy(rc, profile="aggressive", seed=args.seed + 31 + rc_idx * 5),
                    red_snaps_r1[rc],
                    red_snaps_r2[rc],
                ],
                weights=[0.20, 0.15, 0.20, 0.45],
                seed=args.seed + 32 + rc_idx * 5,
            )
            for rc_idx, rc in enumerate(red_champs)
        }
        garen_env_4c = build_vec_env(
            agent_side=0,
            opponent_policy_by_champ=blue_pools_4c,
            blue_build_mode="rl",
            red_build_mode="rl",
        )
        model.set_env(garen_env_4c)
        print(f"[Stage 4c] Round 2 FSP counter-tuning {blue_champ} vs {red_champs} ({blue_sp_r2_steps:,} steps)...")
        model.learn(
            total_timesteps=blue_sp_r2_steps,
            reset_num_timesteps=False,
            callback=_StepProgressCallback("Stage 4c-Blue", blue_sp_r2_steps),
        )
        garen_env_4c.close()
        blue_snap_r2 = _clone_frozen_policy(model)

        # Stage 4d (Round 3): Simultaneous-freeze symmetric polish — both sides update against
        # frozen pre-4d snapshots (blue_snap_r2 & red_snaps_r2) with low LR so neither side gets
        # a last-mover / post-hoc advantage.
        for rc_idx, rc in enumerate(red_champs):
            rc_model = red_models[rc]
            rc_model.lr_schedule = lambda _: 6.0e-5
            rc_model.ent_coef = 0.008
            rc_pool_4d = OpponentPoolPolicy(
                [
                    ScriptedPolicy(blue_champ, profile="standard", seed=args.seed + 45 + rc_idx * 5),
                    ScriptedPolicy(blue_champ, profile="aggressive", seed=args.seed + 47 + rc_idx * 5),
                    blue_snap_r1,
                    blue_snap_r2,
                ],
                weights=[0.15, 0.10, 0.25, 0.50],
                seed=args.seed + 46 + rc_idx * 5,
            )
            rc_env_4d = build_vec_env(
                agent_side=1,
                active_reds=[rc],
                opponent_policy=rc_pool_4d,
                blue_build_mode="rl",
                red_build_mode="rl",
            )
            rc_model.set_env(rc_env_4d)
            print(f"[Stage 4d][{rc}] Simultaneous-freeze polish {rc} vs frozen {blue_champ} ({red_sp_r3_steps:,} steps)...")
            rc_model.learn(
                total_timesteps=red_sp_r3_steps,
                reset_num_timesteps=False,
                callback=_StepProgressCallback(f"Stage 4d-{rc}", red_sp_r3_steps),
            )
            rc_env_4d.close()

        model.lr_schedule = lambda _: 6.0e-5
        model.ent_coef = 0.008
        blue_pools_4d = {
            rc: OpponentPoolPolicy(
                [
                    ScriptedPolicy(rc, profile="standard", seed=args.seed + 50 + rc_idx * 5),
                    ScriptedPolicy(rc, profile="aggressive", seed=args.seed + 51 + rc_idx * 5),
                    red_snaps_r1[rc],
                    red_snaps_r2[rc],
                ],
                weights=[0.15, 0.10, 0.25, 0.50],
                seed=args.seed + 52 + rc_idx * 5,
            )
            for rc_idx, rc in enumerate(red_champs)
        }
        garen_env_4d = build_vec_env(
            agent_side=0,
            opponent_policy_by_champ=blue_pools_4d,
            blue_build_mode="rl",
            red_build_mode="rl",
        )
        model.set_env(garen_env_4d)
        print(f"[Stage 4d] Simultaneous-freeze polish {blue_champ} vs frozen {red_champs} ({blue_sp_r3_steps:,} steps)...")
        model.learn(
            total_timesteps=blue_sp_r3_steps,
            reset_num_timesteps=False,
            callback=_StepProgressCallback("Stage 4d-Blue", blue_sp_r3_steps),
        )
        garen_env_4d.close()

        for rc in red_champs:
            red_policies[rc] = _make_policy_fn(red_models[rc])

    ppo_garen_policy = _make_policy_fn(model)

    # 3. Benchmark comparison across every opponent champion
    bench_rows: list[dict[str, Any]] = []
    per_matchup: dict[str, Any] = {}
    align_rows: list[dict[str, Any]] = []

    def _alignment_row(label: str, recs: list[dict]) -> dict:
        blue_cs = [r["frames"][-1]["cs"] for r in recs if r.get("frames")]
        red_cs = [r["frames"][-1]["opp_cs"] for r in recs if r.get("frames")]
        tot_kills = [r["solo_kills_14"] + r["solo_deaths_14"] for r in recs]
        recalls = [r["first_recall_sec"] for r in recs if r.get("first_recall_sec") is not None]
        g_diffs = [r["gold_diff_14"] for r in recs]
        return {
            "Matchup": label,
            "BlueCS@14": round(float(np.mean(blue_cs)), 1) if blue_cs else 0.0,
            "RedCS@14": round(float(np.mean(red_cs)), 1) if red_cs else 0.0,
            "TotalKills@14": round(float(np.mean(tot_kills)), 1) if tot_kills else 0.0,
            "FirstRecall(s)": round(float(np.mean(recalls)), 1) if recalls else None,
            "GoldDiff@14": round(float(np.mean(g_diffs)), 1) if g_diffs else 0.0,
        }

    for rc_idx, rc in enumerate(red_champs):
        opp_eval = ScriptedPolicy(rc, profile="standard", seed=123 + rc_idx)
        eng_fn_scr_scr = lambda s, _rc=rc: make_engine_for(
            _rc, s, blue_build_mode="standard", red_build_mode="standard"
        )
        eng_fn_ppo_scr = lambda s, _rc=rc: make_engine_for(
            _rc, s, blue_build_mode="rl", red_build_mode="standard"
        )
        eng_fn_ppo_ppo = lambda s, _rc=rc: make_engine_for(
            _rc, s, blue_build_mode="rl", red_build_mode="rl"
        )
        res_scr = evaluate_policy(
            eng_fn_scr_scr,
            ScriptedPolicy(blue_champ, profile="standard", seed=456 + rc_idx),
            opp_eval,
            n_episodes=eval_episodes,
            agent_side=0,
            base_seed=2000,
        )
        res_ppo_scr = evaluate_policy(
            eng_fn_ppo_scr,
            ppo_garen_policy,
            opp_eval,
            n_episodes=eval_episodes,
            agent_side=0,
            base_seed=2000,
        )
        r_scr_row = {"Agent": f"Scripted {blue_champ} vs {rc}", **{k: v for k, v in res_scr.items() if k != "records"}}
        r_ppo_scr_row = {"Agent": f"PPO {blue_champ} vs Scripted {rc}", **{k: v for k, v in res_ppo_scr.items() if k != "records"}}
        bench_rows.extend([r_scr_row, r_ppo_scr_row])
        m_entry: dict[str, Any] = {
            "scripted_vs_scripted": r_scr_row,
            "ppo_vs_scripted": r_ppo_scr_row,
        }
        if rc == primary_red:
            align_rows.append(_alignment_row(f"Scripted vs {rc}", res_scr.get("records", [])))
        if rc in red_policies:
            res_ppo_ppo = evaluate_policy(
                eng_fn_ppo_ppo,
                ppo_garen_policy,
                red_policies[rc],
                n_episodes=eval_episodes,
                agent_side=0,
                base_seed=2000,
            )
            r_ppo_ppo_row = {"Agent": f"PPO {blue_champ} vs PPO {rc}", **{k: v for k, v in res_ppo_ppo.items() if k != "records"}}
            bench_rows.append(r_ppo_ppo_row)
            m_entry["ppo_vs_ppo"] = r_ppo_ppo_row
            align_rows.append(_alignment_row(f"PPO {blue_champ} vs PPO {rc}", res_ppo_ppo.get("records", [])))
        per_matchup[rc] = m_entry

    bench_df = pd.DataFrame(bench_rows)
    print("\n=== Benchmark Comparison ===")
    print(bench_df.to_string(index=False))

    align_rows.append(
        {
            "Matchup": "Real-LoL 1v1 Reference",
            "BlueCS@14": "70-110",
            "RedCS@14": "70-110",
            "TotalKills@14": "1-5",
            "FirstRecall(s)": "220-360",
            "GoldDiff@14": "±500..1500",
        }
    )
    print("\n=== Real-LoL Alignment Check (14m) ===")
    print(pd.DataFrame(align_rows).to_string(index=False))

    fig, axes = plt.subplots(1, 3, figsize=(max(13, 3.6 * len(red_champs) + 5), 4.4))
    bar_palette = ["#64748b", "#2563eb", "#7c3aed"]
    bar_cols = [bar_palette[i % len(bar_palette)] for i in range(len(bench_df))]
    for ax, col, label in [
        (axes[0], "mean_gold_diff_14", "Mean Gold Diff @ 14m"),
        (axes[1], "mean_cs_diff_14", "Mean CS Diff @ 14m"),
        (axes[2], "mean_xp_diff_14", "Mean XP Diff @ 14m"),
    ]:
        ax.bar(bench_df["Agent"], bench_df[col], color=bar_cols)
        ax.axhline(0, color="gray", linestyle="--", linewidth=1)
        ax.set_title(label, fontweight="bold")
        ax.tick_params(axis="x", labelsize=7.5, rotation=22)
    plt.tight_layout()
    bench_path = out_dir / "02_benchmark.png"
    plt.savefig(bench_path, dpi=150)
    plt.close(fig)

    # 4. Action distribution & State-Action Policy Map (across all configured opponents)
    level_action_rows = []
    state_action_rows = []
    n_map_eps = max(len(red_champs), min(12, max(3, eval_episodes)))
    for ep in range(n_map_eps):
        rc = red_champs[ep % len(red_champs)]
        red_bm = "rl" if rc in red_policies else "standard"
        eng = make_engine_for(rc, 3000 + ep, blue_build_mode="rl", red_build_mode=red_bm)
        opp = red_policies[rc] if rc in red_policies else ScriptedPolicy(rc, profile="standard", seed=3000 + ep)
        done = False
        while not done:
            ob = eng.get_observation(0)
            mb = eng.get_action_mask(0)
            or_ = eng.get_observation(1)
            mr = eng.get_action_mask(1)
            act_b = ppo_garen_policy(ob, mb, eng, 0)
            act_r = opp(or_, mr, eng, 1)

            lvl = eng.champs[0].level
            band = "Lv1-2" if lvl <= 2 else ("Lv3-5" if lvl <= 5 else ("Lv6-8" if lvl <= 8 else "Lv9+"))
            level_action_rows.append({"level_band": band, "action": ACTION_NAMES[act_b]})
            state_action_rows.append(
                {
                    "pos_bin": round(ob[4], 1),
                    "hp_diff_bin": round(ob[1] - ob[21], 1),
                    "action": ACTION_NAMES[act_b],
                }
            )
            _, _, term, trunc, _ = eng.step(act_b, act_r, agent_side=0)
            done = term or trunc

    df_act = pd.DataFrame(level_action_rows)
    ct = pd.crosstab(df_act["level_band"], df_act["action"], normalize="index") * 100.0
    ct = ct.reindex(["Lv1-2", "Lv3-5", "Lv6-8", "Lv9+"]).dropna(how="all")
    ax = ct.plot(kind="bar", stacked=True, figsize=(11, 4.8), colormap="tab20")
    ax.set_ylabel("Action Share (%)")
    opp_title = "+".join(red_champs)
    ax.set_title(f"MaskablePPO {blue_champ} (vs {opp_title}) — Action Distribution by Level Band", fontweight="bold")
    ax.legend(bbox_to_anchor=(1.02, 1), loc="upper left", fontsize=8)
    plt.tight_layout()
    act_path = out_dir / "03_action_distribution.png"
    plt.savefig(act_path, dpi=150)
    plt.close()

    df_sa = pd.DataFrame(state_action_rows)
    pivot_sa = (
        df_sa.groupby(["hp_diff_bin", "pos_bin"])["action"]
        .agg(lambda s: s.value_counts().index[0])
        .unstack()
    )
    act_to_idx = {name: idx for idx, name in enumerate(ACTION_NAMES)}
    heatmap_mat = pivot_sa.map(lambda x: act_to_idx.get(x, np.nan)).astype(float)
    masked_mat = np.ma.masked_invalid(heatmap_mat.values)
    cmap = plt.get_cmap("tab20").copy()
    cmap.set_bad(color="#f1f5f9")

    fig, ax = plt.subplots(figsize=(11, 5))
    ax.imshow(masked_mat, aspect="auto", cmap=cmap, vmin=0, vmax=len(ACTION_NAMES) - 1, origin="lower")
    ax.set_xticks(range(len(heatmap_mat.columns)))
    ax.set_xticklabels([f"{c:.1f}" for c in heatmap_mat.columns])
    ax.set_yticks(range(len(heatmap_mat.index)))
    ax.set_yticklabels([f"{r:+.1f}" for r in heatmap_mat.index])
    ax.set_xlabel("Self Lane Position s_self (0.28=Own T1, 0.50=Center, 0.72=Enemy T1)")
    ax.set_ylabel("HP Diff (Self HP% - Opp HP%)")
    ax.set_title("State-Action Policy Map (Visited Bins Only; Gray = Unvisited)", fontweight="bold")
    for i in range(len(heatmap_mat.index)):
        for j in range(len(heatmap_mat.columns)):
            val = pivot_sa.iloc[i, j]
            if pd.notna(val):
                ax.text(j, i, str(val)[:7], ha="center", va="center", fontsize=7, color="black")
    plt.tight_layout()
    map_path = out_dir / "04_policy_map.png"
    plt.savefig(map_path, dpi=150)
    plt.close(fig)

    # 5. Save models, 3D/2D Replays, and Matchup Playbooks for every opponent
    model_path = out_dir / "model.zip"
    model.save(str(model_path))
    print("Saved Blue model ->", model_path)
    for rc, rc_m in red_models.items():
        rc_model_path = out_dir / f"{rc.lower()}_model.zip"
        rc_m.save(str(rc_model_path))
        print(f"Saved trained {rc} model ->", rc_model_path)

    def _make_value_fn(m: MaskablePPO):
        def _val(obs: list[float]) -> float:
            with torch.no_grad():
                t = torch.as_tensor(np.asarray(obs, dtype=np.float32)[None], device=m.device)
                return float(m.policy.predict_values(t).item())

        return _val

    blue_val_fn = _make_value_fn(model)
    for rc_idx, rc in enumerate(red_champs):
        rc_low = rc.lower()
        opp_eval_rc = ScriptedPolicy(rc, profile="standard", seed=123 + rc_idx)
        eng_fn_ppo_scr = lambda s, _rc=rc: make_engine_for(
            _rc, s, blue_build_mode="rl", red_build_mode="standard"
        )
        eng_fn_ppo_ppo = lambda s, _rc=rc: make_engine_for(
            _rc, s, blue_build_mode="rl", red_build_mode="rl"
        )
        replay_3d_path = out_dir / f"05_replay_3d_ppo_vs_{rc_low}.html"
        replay_path = out_dir / f"05_replay_ppo_vs_{rc_low}.html"
        if rc in red_policies:
            ppo_vs_ppo_data = record_episode_replay(eng_fn_ppo_ppo(2000), ppo_garen_policy, red_policies[rc], seed=2000)
            ppo_title = f"Trained MaskablePPO {blue_champ} vs Trained MaskablePPO {rc} (3D Replay)"
            render_replay_3d_html(ppo_vs_ppo_data, replay_3d_path, title=ppo_title)
            render_replay_html(ppo_vs_ppo_data, replay_path, title=f"Trained PPO {blue_champ} vs Trained PPO {rc}")
            if rc == primary_red:
                render_replay_3d_html(ppo_vs_ppo_data, out_dir / "05_replay_3d_ppo_vs_ppo.html", title=ppo_title)

            scr_data = record_episode_replay(eng_fn_ppo_scr(2000), ppo_garen_policy, opp_eval_rc, seed=2000)
            scr_3d_path = out_dir / (
                "05_replay_3d_ppo_vs_scripted.html" if not is_universal else f"05_replay_3d_ppo_vs_scripted_{rc_low}.html"
            )
            render_replay_3d_html(
                scr_data,
                scr_3d_path,
                title=f"MaskablePPO {blue_champ} vs Scripted {rc} (3D Replay)",
            )
            if is_universal and rc == primary_red:
                render_replay_3d_html(
                    scr_data,
                    out_dir / "05_replay_3d_ppo_vs_scripted.html",
                    title=f"MaskablePPO {blue_champ} vs Scripted {rc} (3D Replay)",
                )
        else:
            scr_data = record_episode_replay(eng_fn_ppo_scr(2000), ppo_garen_policy, opp_eval_rc, seed=2000)
            render_replay_3d_html(
                scr_data,
                replay_3d_path,
                title=f"MaskablePPO {blue_champ} vs Scripted {rc} (3D Replay)",
            )
            render_replay_html(
                scr_data,
                replay_path,
                title=f"MaskablePPO {blue_champ} vs Scripted {rc} (Quick RL Replay)",
            )
        print("Saved 3D interactive replay ->", replay_3d_path)

        pb_opp = red_policies[rc] if rc in red_policies else opp_eval_rc
        pb_eng_fn = eng_fn_ppo_ppo if rc in red_policies else eng_fn_ppo_scr
        pb_red_label = f"PPO {rc}" if rc in red_policies else f"Scripted {rc}"
        pb_blue_label = f"Universal PPO {blue_champ}" if is_universal else f"PPO {blue_champ}"
        pb_out = out_dir / (f"07_matchup_playbook_{rc_low}.md" if is_universal else "07_matchup_playbook.md")
        pb_txt = generate_matchup_playbook(
            pb_eng_fn,
            ppo_garen_policy,
            pb_opp,
            n_episodes=eval_episodes,
            base_seed=3000 + rc_idx * 100,
            blue_label=pb_blue_label,
            red_label=pb_red_label,
            blue_value_fn=blue_val_fn,
            red_value_fn=_make_value_fn(red_models[rc]) if rc in red_models else None,
            output_path=pb_out,
        )
        if is_universal and rc == primary_red:
            (out_dir / "07_matchup_playbook.md").write_text(pb_txt, encoding="utf-8")
        print("Saved strategy playbook ->", pb_out)

    summary_path = out_dir / "summary.json"
    summary_path.write_text(
        json.dumps(
            {
                "sim_version": SIM_VERSION,
                "decision_dt": args.decision_dt,
                "frame_stack": args.frame_stack,
                "gamma": gamma_eff,
                "elapsed_sec": round(time.monotonic() - t0, 2),
                "preset": args.preset,
                "obs_dim": expected_obs_dim,
                "num_actions": NUM_ACTIONS,
                "blue_champ": blue_champ,
                "red_champ": primary_red,
                "red_champs": red_champs,
                "champ_weights": dict(zip(red_champs, [round(w, 4) for w in champ_weights])),
                "focus_champ": args.focus_champ,
                "resumed_blue": resumed_blue,
                "resumed_red": resumed_red,
                "resume_selfplay_only": bool(args.resume_selfplay_only),
                "excluded_resume_reds": sorted(excluded_resume_reds),
                "universal_blue_step_mult": blue_step_mult,
                "stage_steps": list(stage_steps),
                "red_stage_steps": list(red_stage_steps),
                "sp_round_steps": list(sp_round_steps),
                "blue_sp_round_steps": list(blue_sp_round_steps),
                "red_sp_round_steps": list(red_sp_round_steps),
                "self_play_steps": self_play_steps,
                "blue_self_play_steps": blue_self_play_steps,
                "self_play_mode": "symmetric_alternating_fsp",
                "blue_build_mode": "rl",
                "red_ppo_build_mode": "rl",
                "red_scripted_build_mode": "standard",
                "net_arch": net_arch,
                "ppo_n_steps": ppo_n_steps,
                "n_envs": args.n_envs,
                "device": device_label,
                "blue_rune_preset": blue_rune_preset_name,
                "red_rune_preset": red_rune_presets_map[primary_red],
                "red_rune_presets": red_rune_presets_map,
                "blue_spell": args.blue_spell,
                "red_spell": args.red_spell,
                "per_matchup": per_matchup,
                "benchmark": bench_rows,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"\nDone in {time.monotonic() - t0:.1f}s. Outputs saved to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
