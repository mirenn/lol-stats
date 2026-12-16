from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import numpy as np
from sb3_contrib import MaskablePPO

RESEARCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = RESEARCH_DIR.parent
COLLECTOR_SRC = REPO_ROOT / "collector" / "src"
for p in (RESEARCH_DIR, COLLECTOR_SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from toplane_sim import (  # noqa: E402
    ScriptedPolicy,
    TopLaneMatchupEnv,
    fetch_ddragon_champion_stats,
    record_episode_replay,
    render_replay_gif,
    render_replay_html,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render an interactive 2D HTML5 Canvas (and optional GIF) replay of a 1v1 top-lane match."
    )
    parser.add_argument(
        "--model",
        type=Path,
        default=None,
        help="Path to trained MaskablePPO .zip for Blue Garen (omit to use Scripted Garen)",
    )
    parser.add_argument(
        "--opponent-profile",
        choices=["passive_farmer", "standard", "aggressive"],
        default="standard",
    )
    parser.add_argument(
        "--opponent-model",
        type=Path,
        default=None,
        help="Optional trained MaskablePPO .zip for Red Ambessa",
    )
    parser.add_argument(
        "--calibration",
        type=Path,
        default=None,
        help="Optional matchup_calibration.json",
    )
    parser.add_argument("--seed", type=int, default=2000)
    parser.add_argument(
        "--output",
        type=Path,
        default=RESEARCH_DIR / "outputs" / "quick_rl" / "05_replay_ppo_vs_ambessa.html",
    )
    parser.add_argument(
        "--gif",
        type=Path,
        default=None,
        help="Optional animated GIF output path",
    )
    return parser.parse_args()


def _load_ppo_policy(model_path: Path):
    loaded = MaskablePPO.load(str(model_path))

    def _policy(obs, mask, engine, side):
        del engine, side
        act, _ = loaded.predict(
            np.asarray(obs, dtype=np.float32),
            action_masks=np.asarray(mask, dtype=bool),
            deterministic=True,
        )
        return int(act)

    return _policy


def main() -> int:
    args = parse_args()
    calibration_data = None
    if args.calibration is not None and args.calibration.is_file():
        calibration_data = json.loads(args.calibration.read_text(encoding="utf-8"))

    garen_stats = fetch_ddragon_champion_stats("Garen")
    ambessa_stats = fetch_ddragon_champion_stats("Ambessa")

    env = TopLaneMatchupEnv(
        blue_champ="Garen",
        red_champ="Ambessa",
        champion_stats_override={"Garen": garen_stats, "Ambessa": ambessa_stats},
        calibration_weights=calibration_data,
        seed=args.seed,
    )

    if args.model is not None:
        blue_policy = _load_ppo_policy(args.model)
        blue_label = f"MaskablePPO Garen ({args.model.name})"
    else:
        blue_policy = ScriptedPolicy("Garen", profile="standard", seed=1)
        blue_label = "Scripted Garen"

    if args.opponent_model is not None:
        red_policy = _load_ppo_policy(args.opponent_model)
        red_label = f"MaskablePPO Ambessa ({args.opponent_model.name})"
    else:
        red_policy = ScriptedPolicy("Ambessa", profile=args.opponent_profile, seed=2)
        red_label = f"Scripted Ambessa ({args.opponent_profile})"

    replay_data = record_episode_replay(env.engine, blue_policy, red_policy, seed=args.seed)
    html_path = render_replay_html(
        replay_data,
        args.output,
        title=f"{blue_label} vs {red_label} (seed={args.seed})",
    )
    summary = replay_data["meta"]["summary"]
    print(
        f"Saved HTML replay -> {html_path} "
        f"(frames={len(replay_data['frames'])}, duration={replay_data['meta']['duration_sec']}s, "
        f"gold_diff_14={summary.get('gold_diff_14')})"
    )

    if args.gif is not None:
        gif_path = render_replay_gif(replay_data, args.gif)
        print(f"Saved GIF replay -> {gif_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
