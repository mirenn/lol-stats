from __future__ import annotations

import argparse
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
    RUNE_PRESETS,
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
    parser.add_argument("--blue-champ", default="Garen", choices=["Garen"])
    parser.add_argument("--red-champ", default="Ambessa", choices=["Ambessa", "KSante"])
    parser.add_argument("--blue-rune-preset", default="garen_phase_rush", choices=sorted(RUNE_PRESETS))
    parser.add_argument("--red-rune-preset", default=None, choices=sorted(RUNE_PRESETS))
    parser.add_argument("--blue-spell", default="tp", choices=["tp", "ignite"])
    parser.add_argument("--red-spell", default="tp", choices=["tp", "ignite"])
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
    opp_key: str,
    n_episodes: int = 12,
    epochs: int = 12,
    batch_size: int = 256,
    base_seed: int = 900,
) -> float:
    """Behavior-cloning warm-start from ScriptedPolicy so PPO starts with real CS/combo/recall habits."""
    obs_rows: list[list[float]] = []
    mask_rows: list[list[bool]] = []
    act_rows: list[int] = []

    for ep in range(n_episodes):
        eng = engine_factory(base_seed + ep)
        prof_self = "standard" if ep % 2 == 0 else "aggressive"
        prof_opp = "standard" if (ep // 2) % 2 == 0 else "aggressive"
        self_pol = ScriptedPolicy(champ_key, profile=prof_self, seed=base_seed + ep * 3 + 1)
        opp_pol = ScriptedPolicy(opp_key, profile=prof_opp, seed=base_seed + ep * 3 + 2)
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
            "amb_stage_steps": (args.steps_per_stage, args.steps_per_stage, args.steps_per_stage),
            "self_play_steps": args.self_play_steps,
            "default_eval": 15,
            "default_arch": [128, 128],
            "ppo_n_steps": min(512, max(128, args.steps_per_stage // max(1, args.n_envs))),
            "ppo_batch_size": 128,
            "ppo_n_epochs": 4,
        },
        "quick": {
            "stage_steps": (20_000, 30_000, 30_000),
            "amb_stage_steps": (20_000, 24_000, 24_000),
            "self_play_steps": 20_000,
            "default_eval": 15,
            "default_arch": [128, 128],
            "ppo_n_steps": 512,
            "ppo_batch_size": 128,
            "ppo_n_epochs": 4,
        },
        "colab_pro": {
            "stage_steps": (60_000, 100_000, 100_000),
            "amb_stage_steps": (60_000, 80_000, 80_000),
            "self_play_steps": 60_000,
            "default_eval": 30,
            "default_arch": [256, 256],
            "ppo_n_steps": 1024,
            "ppo_batch_size": 256,
            "ppo_n_epochs": 6,
        },
        "deep": {
            "stage_steps": (100_000, 160_000, 160_000),
            "amb_stage_steps": (100_000, 128_000, 128_000),
            "self_play_steps": 120_000,
            "default_eval": 40,
            "default_arch": [256, 256],
            "ppo_n_steps": 1024,
            "ppo_batch_size": 256,
            "ppo_n_epochs": 6,
        },
    }
    cfg = preset_cfgs[args.preset]
    stage_steps = cfg["stage_steps"]
    amb_stage_steps = cfg["amb_stage_steps"]
    self_play_steps = cfg["self_play_steps"]
    eval_episodes = args.eval_episodes if args.eval_episodes is not None else cfg["default_eval"]
    net_arch = list(args.net_arch) if args.net_arch else list(cfg["default_arch"])
    ppo_n_steps = cfg["ppo_n_steps"]
    ppo_batch_size = cfg["ppo_batch_size"]
    ppo_n_epochs = cfg["ppo_n_epochs"]
    device_label = torch.cuda.get_device_name(0) if torch.cuda.is_available() else "CPU"
    print(
        f"Device: {device_label} (cpus={os.cpu_count() or 1}) | Preset: {args.preset} | "
        f"StageSteps={stage_steps} | SelfPlay={self_play_steps:,} | NetArch={net_arch} | "
        f"Envs={args.n_envs} (subproc={bool(args.subproc and args.n_envs >= 2)})"
    )

    blue_champ = args.blue_champ
    red_champ = args.red_champ
    red_lower = red_champ.lower()
    default_red_preset = "ksante_grasp" if red_champ == "KSante" else "ambessa_conqueror"
    red_rune_preset = args.red_rune_preset or default_red_preset

    blue_stats = fetch_ddragon_champion_stats(blue_champ)
    red_stats = fetch_ddragon_champion_stats(red_champ)
    stats_override = {blue_champ: blue_stats, red_champ: red_stats}
    blue_runes = RUNE_PRESETS[args.blue_rune_preset]
    red_runes = RUNE_PRESETS[red_rune_preset]
    print(f"{blue_champ} AD/lvl={blue_stats.ad_per_level} | {red_champ} AD/lvl={red_stats.ad_per_level}")
    print(f"Blue ({blue_champ}): {args.blue_spell.upper()} | {blue_runes.summary()} || Red ({red_champ}): {args.red_spell.upper()} | {red_runes.summary()}")

    def make_engine(s: int) -> TopLaneSimEngine:
        return TopLaneMatchupEnv(
            blue_champ=blue_champ,
            red_champ=red_champ,
            blue_runes=blue_runes,
            red_runes=red_runes,
            blue_spell=args.blue_spell,
            red_spell=args.red_spell,
            champion_stats_override=stats_override,
            calibration_weights=calibration_data,
            seed=s,
        ).engine

    # 1. Diagnostic 14m rollout trace (Scripted vs Scripted)
    diag_eng = make_engine(args.seed)
    pb = ScriptedPolicy(blue_champ, profile="standard", seed=1)
    pr = ScriptedPolicy(red_champ, profile="standard", seed=2)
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
    axes[0].plot(df_tr["t"], df_tr["r_pos"], label=f"{red_champ} Pos (s)", color="#dc2626")
    axes[0].axhline(0.28, color="navy", linestyle=":")
    axes[0].axhline(0.72, color="maroon", linestyle=":")
    axes[0].set_ylabel("Lane Pos")
    axes[0].legend(loc="upper right")

    axes[1].plot(df_tr["t"], df_tr["b_hp"], label=f"{blue_champ} HP%", color="#2563eb")
    axes[1].plot(df_tr["t"], df_tr["r_hp"], label=f"{red_champ} HP%", color="#dc2626")
    axes[1].set_ylabel("HP Frac")
    axes[1].legend(loc="upper right")

    axes[2].plot(df_tr["t"], df_tr["gold_diff"], label="Gold Diff", color="#eab308")
    axes[2].plot(df_tr["t"], df_tr["xp_diff"], label="XP Diff", color="#16a34a")
    axes[2].axhline(0, color="gray", linestyle="--")
    axes[2].set_ylabel("Diff")
    axes[2].set_xlabel("Match Time (sec)")
    axes[2].legend(loc="upper left")

    plt.suptitle(f"Diagnostic 14m Trace: Scripted {blue_champ} vs Scripted {red_champ}", fontweight="bold")
    plt.tight_layout()
    diag_path = out_dir / "01_diagnostic_trace.png"
    plt.savefig(diag_path, dpi=150)
    plt.close(fig)

    # 2. Stage 1-3 Curriculum Training with MaskablePPO
    def build_vec_env(
        opponent_profile: str,
        agent_side: int = 0,
        opponent_policy=None,
        use_subproc: bool = False,
    ) -> DummyVecEnv | SubprocVecEnv:
        def _make(idx: int):
            def _init():
                env = TopLaneMatchupEnv(
                    agent_side=agent_side,
                    blue_champ=blue_champ,
                    red_champ=red_champ,
                    blue_runes=blue_runes,
                    red_runes=red_runes,
                    blue_spell=args.blue_spell,
                    red_spell=args.red_spell,
                    opponent_profile=opponent_profile,
                    opponent_policy=opponent_policy,
                    champion_stats_override=stats_override,
                    calibration_weights=calibration_data,
                    seed=args.seed + idx,
                )
                return ActionMasker(env, _mask_fn)

            return _init

        fns = [_make(i) for i in range(args.n_envs)]
        if use_subproc and args.subproc and args.n_envs >= 2:
            return SubprocVecEnv(fns)
        return DummyVecEnv(fns)

    garen_stages = [
        (
            "passive_farmer+rookie",
            0.030,
            OpponentPoolPolicy(
                [
                    ScriptedPolicy(red_champ, profile="passive_farmer", seed=args.seed + 1),
                    ScriptedPolicy(red_champ, profile="rookie", seed=args.seed + 2),
                ],
                weights=[0.35, 0.65],
                seed=args.seed + 3,
            ),
        ),
        (
            "rookie+standard",
            0.025,
            OpponentPoolPolicy(
                [
                    ScriptedPolicy(red_champ, profile="rookie", seed=args.seed + 4),
                    ScriptedPolicy(red_champ, profile="standard", seed=args.seed + 5),
                ],
                weights=[0.35, 0.65],
                seed=args.seed + 6,
            ),
        ),
        (
            "standard+aggressive",
            0.015,
            OpponentPoolPolicy(
                [
                    ScriptedPolicy(red_champ, profile="standard", seed=args.seed + 7),
                    ScriptedPolicy(red_champ, profile="aggressive", seed=args.seed + 8),
                ],
                weights=[0.50, 0.50],
                seed=args.seed + 9,
            ),
        ),
    ]

    model: MaskablePPO | None = None
    for stage_idx, (stage_label, stage_ent, stage_opp) in enumerate(garen_stages, start=1):
        garen_stage_steps = stage_steps[stage_idx - 1]
        vec_env = build_vec_env("standard", agent_side=0, opponent_policy=stage_opp, use_subproc=True)
        if model is None:
            model = MaskablePPO(
                "MlpPolicy",
                vec_env,
                learning_rate=1.5e-4,
                n_steps=ppo_n_steps,
                batch_size=ppo_batch_size,
                n_epochs=ppo_n_epochs,
                gamma=0.995,
                gae_lambda=0.95,
                clip_range=0.15,
                ent_coef=0.012,
                policy_kwargs={"net_arch": net_arch},
                verbose=0,
                seed=args.seed,
            )
            warmstart_ppo_from_scripted(
                model,
                engine_factory=make_engine,
                agent_side=0,
                champ_key=blue_champ,
                opp_key=red_champ,
                base_seed=args.seed + 900,
            )
        else:
            model.ent_coef = min(0.015, stage_ent)
            model.set_env(vec_env)
        print(f"[Stage {stage_idx}] Training {blue_champ} vs {stage_label} ({garen_stage_steps:,} steps)...")
        model.learn(
            total_timesteps=garen_stage_steps,
            reset_num_timesteps=False,
            callback=_StepProgressCallback(f"Stage {stage_idx}", garen_stage_steps),
        )
        vec_env.close()

    assert model is not None
    amb_model: MaskablePPO | None = None

    if self_play_steps > 0:
        def _frozen_garen(obs, mask, engine, side):
            del engine, side
            act, _ = model.predict(
                np.asarray(obs, dtype=np.float32),
                action_masks=np.asarray(mask, dtype=bool),
                deterministic=True,
            )
            return int(act)

        sp_n_steps = (
            ppo_n_steps
            if args.preset != "custom"
            else min(512, max(128, self_play_steps // max(1, args.n_envs)))
        )
        amb_stages = [
            (
                "passive_farmer+rookie",
                0.030,
                OpponentPoolPolicy(
                    [
                        ScriptedPolicy("Garen", profile="passive_farmer", seed=args.seed + 31),
                        ScriptedPolicy("Garen", profile="rookie", seed=args.seed + 32),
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
                        ScriptedPolicy("Garen", profile="rookie", seed=args.seed + 34),
                        ScriptedPolicy("Garen", profile="standard", seed=args.seed + 35),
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
                        ScriptedPolicy("Garen", profile="standard", seed=args.seed + 37),
                        ScriptedPolicy("Garen", profile="aggressive", seed=args.seed + 38),
                    ],
                    weights=[0.50, 0.50],
                    seed=args.seed + 39,
                ),
            ),
        ]
        # Stage 4a: Red mixed progressive 3-stage curriculum (BC warm-start + gentle PPO)
        for cur_idx, (a_label, a_ent, a_opp) in enumerate(amb_stages, start=1):
            amb_cur_steps = amb_stage_steps[cur_idx - 1]
            amb_cur_env = build_vec_env("standard", agent_side=1, opponent_policy=a_opp)
            if amb_model is None:
                amb_model = MaskablePPO(
                    "MlpPolicy",
                    amb_cur_env,
                    learning_rate=1.5e-4,
                    n_steps=sp_n_steps,
                    batch_size=ppo_batch_size,
                    n_epochs=ppo_n_epochs,
                    gamma=0.995,
                    gae_lambda=0.95,
                    clip_range=0.15,
                    ent_coef=0.012,
                    policy_kwargs={"net_arch": net_arch},
                    verbose=0,
                    seed=args.seed + 10,
                )
                warmstart_ppo_from_scripted(
                    amb_model,
                    engine_factory=make_engine,
                    agent_side=1,
                    champ_key=red_champ,
                    opp_key=blue_champ,
                    base_seed=args.seed + 1100,
                )
            else:
                amb_model.ent_coef = min(0.015, a_ent)
                amb_model.set_env(amb_cur_env)
            print(f"[Stage 4a.{cur_idx}] Training {red_champ} vs {blue_champ} ({a_label}, {amb_cur_steps:,} steps)...")
            amb_model.learn(
                total_timesteps=amb_cur_steps,
                reset_num_timesteps=False,
                callback=_StepProgressCallback(f"Stage 4a.{cur_idx}", amb_cur_steps),
            )
            amb_cur_env.close()

        assert amb_model is not None

        def _learned_ambessa(obs, mask, engine, side):
            del engine, side
            act, _ = amb_model.predict(
                np.asarray(obs, dtype=np.float32),
                action_masks=np.asarray(mask, dtype=bool),
                deterministic=True,
            )
            return int(act)

        amb_diag = evaluate_policy(
            make_engine,
            _learned_ambessa,
            ScriptedPolicy(blue_champ, profile="standard", seed=args.seed + 12),
            n_episodes=5,
            agent_side=1,
            base_seed=2500,
        )
        amb_cs_avg = round(sum(r["frames"][-1]["cs"] for r in amb_diag["records"] if r.get("frames")) / max(1, len(amb_diag["records"])), 1)
        print(
            f"  [Stage 4a Eval] PPO {red_champ} vs Scripted {blue_champ} -> "
            f"RedCS={amb_cs_avg:.1f} | GoldDiff@14={amb_diag['mean_gold_diff_14']:+.1f} | CSDiff@14={amb_diag['mean_cs_diff_14']:+.1f} | "
            f"Kills={amb_diag['mean_solo_kills_14']:.1f} | Deaths={amb_diag['mean_deaths_14']:.1f}"
        )

        # Gentle fine-tuning in Stage 4b/4c/4d prevents mutual catastrophic forgetting
        model.lr_schedule = lambda _: 1.5e-4
        amb_model.lr_schedule = lambda _: 1.5e-4
        model.ent_coef = 0.015
        amb_model.ent_coef = 0.015

        # Stage 4b-1: Co-evolution Red vs balanced [Scripted Blue standard, aggressive, PPO Blue]
        amb_pool = OpponentPoolPolicy(
            [
                ScriptedPolicy(blue_champ, profile="standard", seed=args.seed + 15),
                ScriptedPolicy(blue_champ, profile="aggressive", seed=args.seed + 17),
                _frozen_garen,
            ],
            weights=[0.35, 0.25, 0.40],
            seed=args.seed + 16,
        )
        amb_env = build_vec_env("standard", agent_side=1, opponent_policy=amb_pool)
        amb_model.set_env(amb_env)
        print(f"[Stage 4b] Co-evolving {red_champ} vs {blue_champ} Pool ({self_play_steps:,} steps)...")
        amb_model.learn(
            total_timesteps=self_play_steps,
            reset_num_timesteps=False,
            callback=_StepProgressCallback("Stage 4b-Red", self_play_steps),
        )
        amb_env.close()

        # Stage 4b-2: Blue League Self-Play vs balanced Red pool
        garen_sp_pool = OpponentPoolPolicy(
            [
                ScriptedPolicy(red_champ, profile="standard", seed=args.seed + 20),
                ScriptedPolicy(red_champ, profile="aggressive", seed=args.seed + 21),
                _learned_ambessa,
            ],
            weights=[0.25, 0.25, 0.50],
            seed=args.seed + 22,
        )
        garen_sp_env = build_vec_env("standard", agent_side=0, opponent_policy=garen_sp_pool)
        model.set_env(garen_sp_env)
        print(f"[Stage 4b] League Self-Play {blue_champ} vs {red_champ} Pool ({self_play_steps:,} steps)...")
        model.learn(
            total_timesteps=self_play_steps,
            reset_num_timesteps=False,
            callback=_StepProgressCallback("Stage 4b-Gar", self_play_steps),
        )
        garen_sp_env.close()

        # Stage 4c: Final Red counter-tune vs Blue pool so both sides remain sharp
        final_amb_steps = max(5000, self_play_steps // 2)
        amb_final_pool = OpponentPoolPolicy(
            [
                ScriptedPolicy(blue_champ, profile="standard", seed=args.seed + 25),
                ScriptedPolicy(blue_champ, profile="aggressive", seed=args.seed + 27),
                _frozen_garen,
            ],
            weights=[0.30, 0.20, 0.50],
            seed=args.seed + 26,
        )
        amb_final_env = build_vec_env("standard", agent_side=1, opponent_policy=amb_final_pool)
        amb_model.set_env(amb_final_env)
        print(f"[Stage 4c] Final counter-tuning {red_champ} vs {blue_champ} Pool ({final_amb_steps:,} steps)...")
        amb_model.learn(
            total_timesteps=final_amb_steps,
            reset_num_timesteps=False,
            callback=_StepProgressCallback("Stage 4c-Red", final_amb_steps),
        )
        amb_final_env.close()

        # Stage 4d: Symmetric final Blue counter-tune vs updated Red pool
        model.lr_schedule = lambda _: 7.5e-5
        garen_final_pool = OpponentPoolPolicy(
            [
                ScriptedPolicy(red_champ, profile="standard", seed=args.seed + 30),
                ScriptedPolicy(red_champ, profile="aggressive", seed=args.seed + 31),
                _learned_ambessa,
            ],
            weights=[0.25, 0.25, 0.50],
            seed=args.seed + 32,
        )
        garen_final_env = build_vec_env("standard", agent_side=0, opponent_policy=garen_final_pool)
        model.set_env(garen_final_env)
        print(f"[Stage 4d] Final symmetric counter-tuning {blue_champ} vs {red_champ} Pool ({final_amb_steps:,} steps)...")
        model.learn(
            total_timesteps=final_amb_steps,
            reset_num_timesteps=False,
            callback=_StepProgressCallback("Stage 4d-Gar", final_amb_steps),
        )
        garen_final_env.close()

    def ppo_garen_policy(obs, mask, engine, side):
        del engine, side
        act, _ = model.predict(
            np.asarray(obs, dtype=np.float32),
            action_masks=np.asarray(mask, dtype=bool),
            deterministic=True,
        )
        return int(act)

    ppo_ambessa_policy = None
    if amb_model is not None:
        def ppo_ambessa_policy(obs, mask, engine, side):  # type: ignore[misc]
            del engine, side
            act, _ = amb_model.predict(
                np.asarray(obs, dtype=np.float32),
                action_masks=np.asarray(mask, dtype=bool),
                deterministic=True,
            )
            return int(act)

    # 3. Benchmark comparison
    opp_eval = ScriptedPolicy(red_champ, profile="standard", seed=123)
    res_scripted = evaluate_policy(
        make_engine,
        ScriptedPolicy(blue_champ, profile="standard", seed=456),
        opp_eval,
        n_episodes=eval_episodes,
        agent_side=0,
        base_seed=2000,
    )
    res_ppo = evaluate_policy(
        make_engine,
        ppo_garen_policy,
        opp_eval,
        n_episodes=eval_episodes,
        agent_side=0,
        base_seed=2000,
    )

    bench_rows = [
        {"Agent": f"Scripted {blue_champ} (vs Scripted)", **{k: v for k, v in res_scripted.items() if k != "records"}},
        {"Agent": f"MaskablePPO {blue_champ} (vs Scripted)", **{k: v for k, v in res_ppo.items() if k != "records"}},
    ]
    if ppo_ambessa_policy is not None:
        res_ppo_vs_ppo = evaluate_policy(
            make_engine,
            ppo_garen_policy,
            ppo_ambessa_policy,
            n_episodes=eval_episodes,
            agent_side=0,
            base_seed=2000,
        )
        bench_rows.append(
            {"Agent": f"MaskablePPO {blue_champ} vs PPO {red_champ}", **{k: v for k, v in res_ppo_vs_ppo.items() if k != "records"}}
        )
    bench_df = pd.DataFrame(bench_rows)
    print("\n=== Benchmark Comparison ===")
    print(bench_df.to_string(index=False))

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

    align_rows = [_alignment_row("Scripted vs Scripted", res_scripted.get("records", []))]
    if ppo_ambessa_policy is not None:
        align_rows.append(_alignment_row(f"PPO {blue_champ} vs PPO {red_champ}", res_ppo_vs_ppo.get("records", [])))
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

    fig, axes = plt.subplots(1, 3, figsize=(13, 4))
    for ax, col, label in [
        (axes[0], "mean_gold_diff_14", "Mean Gold Diff @ 14m"),
        (axes[1], "mean_cs_diff_14", "Mean CS Diff @ 14m"),
        (axes[2], "mean_xp_diff_14", "Mean XP Diff @ 14m"),
    ]:
        bar_cols = ["#64748b", "#2563eb", "#7c3aed"][: len(bench_df)]
        ax.bar(bench_df["Agent"], bench_df[col], color=bar_cols)
        ax.axhline(0, color="gray", linestyle="--", linewidth=1)
        ax.set_title(label, fontweight="bold")
        ax.tick_params(axis="x", labelsize=8)
    plt.tight_layout()
    bench_path = out_dir / "02_benchmark.png"
    plt.savefig(bench_path, dpi=150)
    plt.close(fig)

    # 4. Action distribution & State-Action Policy Map
    level_action_rows = []
    state_action_rows = []
    for ep in range(min(10, max(3, eval_episodes))):
        eng = make_engine(3000 + ep)
        opp = ScriptedPolicy(red_champ, profile="standard", seed=3000 + ep)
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
    ax.set_title(f"MaskablePPO {blue_champ} (vs {red_champ}) — Action Distribution by Level Band", fontweight="bold")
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

    model_path = out_dir / "model.zip"
    model.save(str(model_path))
    if amb_model is not None:
        amb_model_path = out_dir / f"{red_lower}_model.zip"
        amb_model.save(str(amb_model_path))
        print(f"Saved trained {red_champ} model ->", amb_model_path)

    replay_eng = make_engine(2000)
    replay_3d_path = out_dir / f"05_replay_3d_ppo_vs_{red_lower}.html"
    replay_path = out_dir / f"05_replay_ppo_vs_{red_lower}.html"
    if ppo_ambessa_policy is not None:
        ppo_vs_ppo_data = record_episode_replay(replay_eng, ppo_garen_policy, ppo_ambessa_policy, seed=2000)
        ppo_vs_ppo_title = f"Trained MaskablePPO {blue_champ} vs Trained MaskablePPO {red_champ} (3D Replay)"
        replay_ppo_path = out_dir / "05_replay_3d_ppo_vs_ppo.html"
        render_replay_3d_html(ppo_vs_ppo_data, replay_ppo_path, title=ppo_vs_ppo_title)
        render_replay_3d_html(ppo_vs_ppo_data, replay_3d_path, title=ppo_vs_ppo_title)
        render_replay_html(ppo_vs_ppo_data, replay_path, title=f"Trained PPO {blue_champ} vs Trained PPO {red_champ}")
        print("Saved 3D PPO-vs-PPO interactive replay ->", replay_ppo_path)

        replay_scripted_data = record_episode_replay(make_engine(2000), ppo_garen_policy, opp_eval, seed=2000)
        replay_vs_scripted_path = out_dir / "05_replay_3d_ppo_vs_scripted.html"
        render_replay_3d_html(
            replay_scripted_data,
            replay_vs_scripted_path,
            title=f"MaskablePPO {blue_champ} vs Scripted {red_champ} (3D Replay)",
        )
        print("Saved 3D PPO-vs-Scripted replay ->", replay_vs_scripted_path)
    else:
        replay_data = record_episode_replay(replay_eng, ppo_garen_policy, opp_eval, seed=2000)
        render_replay_3d_html(
            replay_data,
            replay_3d_path,
            title=f"MaskablePPO {blue_champ} vs Scripted {red_champ} (3D Replay)",
        )
        render_replay_html(
            replay_data,
            replay_path,
            title=f"MaskablePPO {blue_champ} vs Scripted {red_champ} (Quick RL Replay)",
        )
    print("Saved 3D interactive replay ->", replay_3d_path)
    print("Saved 2D interactive replay ->", replay_path)

    playbook_path = out_dir / "07_matchup_playbook.md"
    playbook_opp = ppo_ambessa_policy if ppo_ambessa_policy is not None else opp_eval
    playbook_red_label = f"PPO {red_champ}" if ppo_ambessa_policy is not None else f"Scripted {red_champ}"

    def _make_value_fn(m: MaskablePPO):
        def _val(obs: list[float]) -> float:
            with torch.no_grad():
                t = torch.as_tensor(np.asarray(obs, dtype=np.float32)[None], device=m.device)
                return float(m.policy.predict_values(t).item())
        return _val

    generate_matchup_playbook(
        make_engine,
        ppo_garen_policy,
        playbook_opp,
        n_episodes=eval_episodes,
        base_seed=3000,
        blue_label=f"PPO {blue_champ}",
        red_label=playbook_red_label,
        blue_value_fn=_make_value_fn(model),
        red_value_fn=_make_value_fn(amb_model) if amb_model is not None else None,
        output_path=playbook_path,
    )
    print("Saved strategy playbook ->", playbook_path)

    summary_path = out_dir / "summary.json"
    summary_path.write_text(
        json.dumps(
            {
                "elapsed_sec": round(time.monotonic() - t0, 2),
                "preset": args.preset,
                "blue_champ": blue_champ,
                "red_champ": red_champ,
                "stage_steps": list(stage_steps),
                "self_play_steps": self_play_steps,
                "net_arch": net_arch,
                "n_envs": args.n_envs,
                "device": device_label,
                "blue_rune_preset": args.blue_rune_preset,
                "red_rune_preset": red_rune_preset,
                "blue_spell": args.blue_spell,
                "red_spell": args.red_spell,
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
