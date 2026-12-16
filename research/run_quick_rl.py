from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sb3_contrib import MaskablePPO
from sb3_contrib.common.wrappers import ActionMasker
from stable_baselines3.common.vec_env import DummyVecEnv

RESEARCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = RESEARCH_DIR.parent
COLLECTOR_SRC = REPO_ROOT / "collector" / "src"
for p in (RESEARCH_DIR, COLLECTOR_SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from toplane_sim import (  # noqa: E402
    ACTION_NAMES,
    OpponentPoolPolicy,
    ScriptedPolicy,
    TopLaneMatchupEnv,
    TopLaneSimEngine,
    evaluate_policy,
    fetch_ddragon_champion_stats,
    record_episode_replay,
    render_replay_3d_html,
    render_replay_html,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Local fast-iteration MaskablePPO RL trainer & evaluator (mirrors Notebook 2)."
    )
    parser.add_argument("--steps-per-stage", type=int, default=5000)
    parser.add_argument("--self-play-steps", type=int, default=0)
    parser.add_argument("--eval-episodes", type=int, default=15)
    parser.add_argument("--n-envs", type=int, default=4)
    parser.add_argument("--calibration", type=Path, default=None, help="Optional matchup_calibration.json")
    parser.add_argument("--output-dir", type=Path, default=RESEARCH_DIR / "outputs" / "quick_rl")
    parser.add_argument("--seed", type=int, default=42)
    return parser.parse_args()


def _mask_fn(env):
    return env.action_masks()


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

    garen_stats = fetch_ddragon_champion_stats("Garen")
    ambessa_stats = fetch_ddragon_champion_stats("Ambessa")
    stats_override = {"Garen": garen_stats, "Ambessa": ambessa_stats}
    print(f"Garen AD/lvl={garen_stats.ad_per_level} | Ambessa AD/lvl={ambessa_stats.ad_per_level}")

    def make_engine(s: int) -> TopLaneSimEngine:
        return TopLaneMatchupEnv(
            blue_champ="Garen",
            red_champ="Ambessa",
            champion_stats_override=stats_override,
            calibration_weights=calibration_data,
            seed=s,
        ).engine

    # 1. Diagnostic 14m rollout trace (Scripted vs Scripted)
    diag_eng = make_engine(args.seed)
    pb = ScriptedPolicy("Garen", profile="standard", seed=1)
    pr = ScriptedPolicy("Ambessa", profile="standard", seed=2)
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
    axes[0].plot(df_tr["t"], df_tr["b_pos"], label="Garen Pos (s)", color="#2563eb")
    axes[0].plot(df_tr["t"], df_tr["r_pos"], label="Ambessa Pos (s)", color="#dc2626")
    axes[0].axhline(0.28, color="navy", linestyle=":")
    axes[0].axhline(0.72, color="maroon", linestyle=":")
    axes[0].set_ylabel("Lane Pos")
    axes[0].legend(loc="upper right")

    axes[1].plot(df_tr["t"], df_tr["b_hp"], label="Garen HP%", color="#2563eb")
    axes[1].plot(df_tr["t"], df_tr["r_hp"], label="Ambessa HP%", color="#dc2626")
    axes[1].set_ylabel("HP Frac")
    axes[1].legend(loc="upper right")

    axes[2].plot(df_tr["t"], df_tr["gold_diff"], label="Gold Diff", color="#eab308")
    axes[2].plot(df_tr["t"], df_tr["xp_diff"], label="XP Diff", color="#16a34a")
    axes[2].axhline(0, color="gray", linestyle="--")
    axes[2].set_ylabel("Diff")
    axes[2].set_xlabel("Match Time (sec)")
    axes[2].legend(loc="upper left")

    plt.suptitle("Diagnostic 14m Trace: Scripted Garen vs Scripted Ambessa", fontweight="bold")
    plt.tight_layout()
    diag_path = out_dir / "01_diagnostic_trace.png"
    plt.savefig(diag_path, dpi=150)
    plt.close(fig)

    # 2. Stage 1-3 Curriculum Training with MaskablePPO (DummyVecEnv for fast Windows iteration)
    def build_vec_env(opponent_profile: str, agent_side: int = 0, opponent_policy=None) -> DummyVecEnv:
        def _make(idx: int):
            def _init():
                env = TopLaneMatchupEnv(
                    agent_side=agent_side,
                    blue_champ="Garen",
                    red_champ="Ambessa",
                    opponent_profile=opponent_profile,
                    opponent_policy=opponent_policy,
                    champion_stats_override=stats_override,
                    calibration_weights=calibration_data,
                    seed=args.seed + idx,
                )
                return ActionMasker(env, _mask_fn)

            return _init

        return DummyVecEnv([_make(i) for i in range(args.n_envs)])

    model: MaskablePPO | None = None
    for stage_idx, profile in enumerate(("passive_farmer", "standard", "aggressive"), start=1):
        vec_env = build_vec_env(profile, agent_side=0)
        if model is None:
            model = MaskablePPO(
                "MlpPolicy",
                vec_env,
                learning_rate=3e-4,
                n_steps=min(512, max(128, args.steps_per_stage // max(1, args.n_envs))),
                batch_size=128,
                n_epochs=4,
                gamma=0.995,
                gae_lambda=0.95,
                ent_coef=0.015,
                policy_kwargs={"net_arch": [128, 128]},
                verbose=0,
                seed=args.seed,
            )
        else:
            model.set_env(vec_env)
        print(f"[Stage {stage_idx}] Training vs {profile} ({args.steps_per_stage:,} steps)...")
        model.learn(total_timesteps=args.steps_per_stage, reset_num_timesteps=False)
        vec_env.close()

    assert model is not None
    amb_model: MaskablePPO | None = None

    if args.self_play_steps > 0:
        def _frozen_garen(obs, mask, engine, side):
            del engine, side
            act, _ = model.predict(
                np.asarray(obs, dtype=np.float32),
                action_masks=np.asarray(mask, dtype=bool),
                deterministic=True,
            )
            return int(act)

        sp_n_steps = min(512, max(128, args.self_play_steps // max(1, args.n_envs)))
        # Stage 4a-1: Ambessa foundation vs Scripted Garen (learns farming, combos & bush play)
        amb_base_env = build_vec_env("standard", agent_side=1, opponent_policy=ScriptedPolicy("Garen", profile="standard", seed=args.seed + 9))
        amb_model = MaskablePPO(
            "MlpPolicy",
            amb_base_env,
            learning_rate=3e-4,
            n_steps=sp_n_steps,
            batch_size=128,
            n_epochs=4,
            gamma=0.995,
            gae_lambda=0.95,
            ent_coef=0.015,
            policy_kwargs={"net_arch": [128, 128]},
            verbose=0,
            seed=args.seed + 10,
        )
        print(f"[Stage 4a] Training Ambessa foundation vs Scripted Garen ({args.self_play_steps:,} steps)...")
        amb_model.learn(total_timesteps=args.self_play_steps)
        amb_base_env.close()

        # Stage 4a-2: Ambessa counter-training vs trained Garen
        amb_env = build_vec_env("standard", agent_side=1, opponent_policy=_frozen_garen)
        amb_model.set_env(amb_env)
        print(f"[Stage 4a] Fine-tuning Ambessa vs PPO Garen ({args.self_play_steps:,} steps)...")
        amb_model.learn(total_timesteps=args.self_play_steps, reset_num_timesteps=False)
        amb_env.close()

        def _learned_ambessa(obs, mask, engine, side):
            del engine, side
            act, _ = amb_model.predict(
                np.asarray(obs, dtype=np.float32),
                action_masks=np.asarray(mask, dtype=bool),
                deterministic=True,
            )
            return int(act)

        # Stage 4b: Garen League Self-Play vs pool weighted heavily toward learned Ambessa
        garen_sp_pool = OpponentPoolPolicy(
            [
                ScriptedPolicy("Ambessa", profile="standard", seed=args.seed + 20),
                ScriptedPolicy("Ambessa", profile="aggressive", seed=args.seed + 21),
                _learned_ambessa,
            ],
            weights=[0.20, 0.20, 0.60],
            seed=args.seed + 22,
        )
        garen_sp_env = build_vec_env("standard", agent_side=0, opponent_policy=garen_sp_pool)
        model.set_env(garen_sp_env)
        print(f"[Stage 4b] League Self-Play Garen vs OpponentPool ({args.self_play_steps:,} steps)...")
        model.learn(total_timesteps=args.self_play_steps, reset_num_timesteps=False)
        garen_sp_env.close()

        # Stage 4c: Final Ambessa counter-tune vs updated Garen so both sides remain sharp
        final_amb_steps = max(5000, args.self_play_steps // 2)
        amb_final_env = build_vec_env("standard", agent_side=1, opponent_policy=_frozen_garen)
        amb_model.set_env(amb_final_env)
        print(f"[Stage 4c] Final counter-tuning Ambessa vs updated PPO Garen ({final_amb_steps:,} steps)...")
        amb_model.learn(total_timesteps=final_amb_steps, reset_num_timesteps=False)
        amb_final_env.close()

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
    opp_eval = ScriptedPolicy("Ambessa", profile="standard", seed=123)
    res_scripted = evaluate_policy(
        make_engine,
        ScriptedPolicy("Garen", profile="standard", seed=456),
        opp_eval,
        n_episodes=args.eval_episodes,
        agent_side=0,
        base_seed=2000,
    )
    res_ppo = evaluate_policy(
        make_engine,
        ppo_garen_policy,
        opp_eval,
        n_episodes=args.eval_episodes,
        agent_side=0,
        base_seed=2000,
    )

    bench_rows = [
        {"Agent": "Scripted Garen (vs Scripted)", **{k: v for k, v in res_scripted.items() if k != "records"}},
        {"Agent": "MaskablePPO Garen (vs Scripted)", **{k: v for k, v in res_ppo.items() if k != "records"}},
    ]
    if ppo_ambessa_policy is not None:
        res_ppo_vs_ppo = evaluate_policy(
            make_engine,
            ppo_garen_policy,
            ppo_ambessa_policy,
            n_episodes=args.eval_episodes,
            agent_side=0,
            base_seed=2000,
        )
        bench_rows.append(
            {"Agent": "MaskablePPO Garen vs PPO Ambessa", **{k: v for k, v in res_ppo_vs_ppo.items() if k != "records"}}
        )
    bench_df = pd.DataFrame(bench_rows)
    print("\n=== Benchmark Comparison ===")
    print(bench_df.to_string(index=False))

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
    for ep in range(min(10, max(3, args.eval_episodes))):
        eng = make_engine(3000 + ep)
        opp = ScriptedPolicy("Ambessa", profile="standard", seed=3000 + ep)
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
    ax.set_title("MaskablePPO Garen — Action Distribution by Level Band", fontweight="bold")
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
        amb_model_path = out_dir / "ambessa_model.zip"
        amb_model.save(str(amb_model_path))
        print("Saved trained Ambessa model ->", amb_model_path)

    replay_eng = make_engine(2000)
    replay_3d_path = out_dir / "05_replay_3d_ppo_vs_ambessa.html"
    replay_path = out_dir / "05_replay_ppo_vs_ambessa.html"
    if ppo_ambessa_policy is not None:
        ppo_vs_ppo_data = record_episode_replay(replay_eng, ppo_garen_policy, ppo_ambessa_policy, seed=2000)
        ppo_vs_ppo_title = "Trained MaskablePPO Garen vs Trained MaskablePPO Ambessa (3D Replay)"
        replay_ppo_path = out_dir / "05_replay_3d_ppo_vs_ppo.html"
        render_replay_3d_html(ppo_vs_ppo_data, replay_ppo_path, title=ppo_vs_ppo_title)
        render_replay_3d_html(ppo_vs_ppo_data, replay_3d_path, title=ppo_vs_ppo_title)
        render_replay_html(ppo_vs_ppo_data, replay_path, title="Trained PPO Garen vs Trained PPO Ambessa")
        print("Saved 3D PPO-vs-PPO interactive replay ->", replay_ppo_path)

        replay_scripted_data = record_episode_replay(make_engine(2000), ppo_garen_policy, opp_eval, seed=2000)
        replay_vs_scripted_path = out_dir / "05_replay_3d_ppo_vs_scripted.html"
        render_replay_3d_html(
            replay_scripted_data,
            replay_vs_scripted_path,
            title="MaskablePPO Garen vs Scripted Ambessa (3D Replay)",
        )
        print("Saved 3D PPO-vs-Scripted replay ->", replay_vs_scripted_path)
    else:
        replay_data = record_episode_replay(replay_eng, ppo_garen_policy, opp_eval, seed=2000)
        render_replay_3d_html(
            replay_data,
            replay_3d_path,
            title="MaskablePPO Garen vs Scripted Ambessa (3D Replay)",
        )
        render_replay_html(
            replay_data,
            replay_path,
            title="MaskablePPO Garen vs Scripted Ambessa (Quick RL Replay)",
        )
    print("Saved 3D interactive replay ->", replay_3d_path)
    print("Saved 2D interactive replay ->", replay_path)

    summary_path = out_dir / "summary.json"
    summary_path.write_text(
        json.dumps(
            {
                "elapsed_sec": round(time.monotonic() - t0, 2),
                "steps_per_stage": args.steps_per_stage,
                "self_play_steps": args.self_play_steps,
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
