from __future__ import annotations

import argparse
from pathlib import Path
import sys

RESEARCH_DIR = Path(__file__).resolve().parent
if str(RESEARCH_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_DIR))

from toplane_sim import (  # noqa: E402
    BASE_OBS_DIM,
    CHAMPION_SLOT_ID,
    DEFAULT_DECISION_DT,
    CoachRecorder,
    ScriptedPolicy,
    TopLaneSimEngine,
    fetch_ddragon_champion_stats,
    make_ppo_eval_fn,
)

CHAMPS = tuple(CHAMPION_SLOT_ID.keys())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run a 1v1 match and export a lol_stats_coaching_v1 JSON report for the web Coach Review tab."
    )
    parser.add_argument(
        "--coach-model",
        type=Path,
        required=True,
        help="Path to trained MaskablePPO .zip used as the AI coach (Actor + Critic)",
    )
    parser.add_argument("--blue-champ", choices=CHAMPS, default="Garen")
    parser.add_argument("--red-champ", choices=CHAMPS, default="Ambessa")
    parser.add_argument(
        "--player-profile",
        choices=["passive_farmer", "standard", "aggressive"],
        default="standard",
        help="Simulated player behavior profile (Blue side)",
    )
    parser.add_argument(
        "--opponent-model",
        type=Path,
        default=None,
        help="Optional trained MaskablePPO .zip for Red opponent (defaults to ScriptedPolicy)",
    )
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument(
        "--out",
        type=Path,
        default=RESEARCH_DIR / "outputs" / "coaching_report.json",
        help="Output JSON path (upload this file in the lol-stats Coach Review tab)",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    eval_fn, obs_dim = make_ppo_eval_fn(args.coach_model)
    frame_stack = obs_dim // BASE_OBS_DIM if (obs_dim % BASE_OBS_DIM == 0 and obs_dim >= BASE_OBS_DIM) else 3

    blue_stats = fetch_ddragon_champion_stats(args.blue_champ)
    red_stats = fetch_ddragon_champion_stats(args.red_champ)

    engine = TopLaneSimEngine(
        blue_champ=args.blue_champ,
        red_champ=args.red_champ,
        blue_build_mode="standard",
        red_build_mode="rl" if args.opponent_model else "standard",
        champion_stats_override={args.blue_champ: blue_stats, args.red_champ: red_stats},
        decision_dt=DEFAULT_DECISION_DT,
        frame_stack=frame_stack,
        seed=args.seed,
        record_replay=False,
    )
    engine.reset()

    player_policy = ScriptedPolicy(args.blue_champ, profile=args.player_profile, seed=args.seed)
    if args.opponent_model is not None:
        opp_eval, _ = make_ppo_eval_fn(args.opponent_model)

        def opp_policy(obs, mask, _eng, _side):
            probs, _ = opp_eval(obs, mask)
            return int(max(range(len(probs)), key=lambda i: probs[i]))

        ai_label = f"PPO {args.red_champ} ({args.opponent_model.name})"
    else:
        opp_policy = ScriptedPolicy(args.red_champ, profile="standard", seed=args.seed + 1)
        ai_label = f"Scripted {args.red_champ}"

    recorder = CoachRecorder(
        eval_fn,
        human_side=0,
        human_label=f"Player ({args.blue_champ} / {args.player_profile})",
        ai_label=ai_label,
        sample_interval_sec=0.8,
    )

    done = False
    while not done:
        obs_b = engine.get_observation(0)
        mask_b = engine.get_action_mask(0)
        obs_r = engine.get_observation(1)
        mask_r = engine.get_action_mask(1)

        act_b = int(player_policy(obs_b, mask_b, engine, 0))
        act_r = int(opp_policy(obs_r, mask_r, engine, 1))

        recorder.record_step(engine, act_b)
        _, _, terminated, truncated, _ = engine.step(act_b, act_r)
        done = bool(terminated or truncated)

    out_path = recorder.save_report(engine, args.out)
    print(f"[OK] Coaching report saved -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
