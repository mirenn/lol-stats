from __future__ import annotations

import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sys
import webbrowser

import numpy as np
from sb3_contrib import MaskablePPO

RESEARCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = RESEARCH_DIR.parent
COLLECTOR_SRC = REPO_ROOT / "collector" / "src"
for p in (RESEARCH_DIR, COLLECTOR_SRC):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from toplane_sim import (  # noqa: E402
    BASE_OBS_DIM,
    CHAMPION_SLOT_ID,
    DEFAULT_DECISION_DT,
    DEFAULT_FRAME_STACK,
    ScriptedPolicy,
    TopLaneMatchupEnv,
    fetch_ddragon_champion_stats,
    record_episode_replay,
    render_replay_3d_html,
    render_replay_gif,
    render_replay_html,
)

CHAMPS = tuple(CHAMPION_SLOT_ID.keys())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Render an interactive Three.js 3D (and/or 2D) replay of a 1v1 top-lane match."
    )
    parser.add_argument(
        "--model",
        type=Path,
        default=None,
        help="Path to trained MaskablePPO .zip for Blue champion (omit to use ScriptedPolicy)",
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
        help="Optional trained MaskablePPO .zip for Red champion",
    )
    parser.add_argument(
        "--calibration",
        type=Path,
        default=None,
        help="Optional matchup_calibration.json",
    )
    parser.add_argument("--seed", type=int, default=2000)
    parser.add_argument("--blue-champ", choices=CHAMPS, default="Garen")
    parser.add_argument("--red-champ", choices=CHAMPS, default="Ambessa")
    parser.add_argument("--decision-dt", type=float, default=DEFAULT_DECISION_DT)
    parser.add_argument("--frame-stack", type=int, default=DEFAULT_FRAME_STACK)
    parser.add_argument(
        "--view",
        choices=["3d", "2d", "both"],
        default="3d",
        help="Replay renderer view mode (default: 3d)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Output HTML path (default: outputs/quick_rl/05_replay_3d_ppo_vs_ambessa.html for 3d)",
    )
    parser.add_argument(
        "--gif",
        type=Path,
        default=None,
        help="Optional animated GIF output path",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Serve the generated replay and research/local_assets over local HTTP and open the browser",
    )
    parser.add_argument("--port", type=int, default=8765, help="Port for --serve (default: 8765)")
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


def _make_replay_handler(output_dir: Path, assets_dir: Path):
    class _Handler(SimpleHTTPRequestHandler):
        def translate_path(self, path: str) -> str:
            clean = path.split("?", 1)[0].split("#", 1)[0]
            if clean.startswith("/local_assets/"):
                rel = clean[len("/local_assets/"):].lstrip("/")
                return str((assets_dir / rel).resolve())
            return super().translate_path(path)

    return partial(_Handler, directory=str(output_dir))


def main() -> int:
    args = parse_args()
    calibration_data = None
    if args.calibration is not None and args.calibration.is_file():
        calibration_data = json.loads(args.calibration.read_text(encoding="utf-8"))

    blue_stats = fetch_ddragon_champion_stats(args.blue_champ)
    red_stats = fetch_ddragon_champion_stats(args.red_champ)

    frame_stack = args.frame_stack
    if args.model is not None:
        loaded_blue = MaskablePPO.load(str(args.model))
        obs_n = int(loaded_blue.observation_space.shape[0])
        if obs_n % BASE_OBS_DIM == 0 and obs_n >= BASE_OBS_DIM:
            frame_stack = obs_n // BASE_OBS_DIM
        blue_policy = _load_ppo_policy(args.model)
        blue_label = f"MaskablePPO {args.blue_champ} ({args.model.name})"
    else:
        blue_policy = ScriptedPolicy(args.blue_champ, profile="standard", seed=1)
        blue_label = f"Scripted {args.blue_champ}"

    if args.opponent_model is not None:
        red_policy = _load_ppo_policy(args.opponent_model)
        red_label = f"MaskablePPO {args.red_champ} ({args.opponent_model.name})"
    else:
        red_policy = ScriptedPolicy(args.red_champ, profile=args.opponent_profile, seed=2)
        red_label = f"Scripted {args.red_champ} ({args.opponent_profile})"

    env = TopLaneMatchupEnv(
        blue_champ=args.blue_champ,
        red_champ=args.red_champ,
        blue_build_mode="rl" if args.model is not None else "standard",
        red_build_mode="rl" if args.opponent_model is not None else "standard",
        champion_stats_override={args.blue_champ: blue_stats, args.red_champ: red_stats},
        calibration_weights=calibration_data,
        decision_dt=args.decision_dt,
        frame_stack=frame_stack,
        seed=args.seed,
    )

    replay_data = record_episode_replay(env.engine, blue_policy, red_policy, seed=args.seed)
    summary = replay_data["meta"]["summary"]
    match_title = f"{blue_label} vs {red_label} (seed={args.seed})"
    assets_base = "/local_assets" if args.serve else None

    default_dir = RESEARCH_DIR / "outputs" / "quick_rl"
    primary_html: Path | None = None

    if args.view in ("3d", "both"):
        out_3d = args.output or (default_dir / "05_replay_3d_ppo_vs_ambessa.html")
        primary_html = render_replay_3d_html(
            replay_data,
            out_3d,
            title=match_title,
            auto_load_assets_base=assets_base,
        )
        print(
            f"Saved 3D HTML replay -> {primary_html} "
            f"(frames={len(replay_data['frames'])}, duration={replay_data['meta']['duration_sec']}s, "
            f"gold_diff_14={summary.get('gold_diff_14')})"
        )

    if args.view in ("2d", "both"):
        out_2d = (
            args.output
            if (args.view == "2d" and args.output is not None)
            else (
                args.output.with_name(args.output.stem + "_2d" + args.output.suffix)
                if args.output is not None
                else (default_dir / "05_replay_ppo_vs_ambessa.html")
            )
        )
        html_2d = render_replay_html(replay_data, out_2d, title=match_title)
        if primary_html is None:
            primary_html = html_2d
        print(
            f"Saved 2D HTML replay -> {html_2d} "
            f"(frames={len(replay_data['frames'])}, duration={replay_data['meta']['duration_sec']}s, "
            f"gold_diff_14={summary.get('gold_diff_14')})"
        )

    if args.gif is not None:
        gif_path = render_replay_gif(replay_data, args.gif)
        print(f"Saved GIF replay -> {gif_path}")

    if args.serve and primary_html is not None:
        assets_dir = RESEARCH_DIR / "local_assets"
        handler = _make_replay_handler(primary_html.parent.resolve(), assets_dir.resolve())
        server = ThreadingHTTPServer(("127.0.0.1", args.port), handler)
        url = f"http://127.0.0.1:{args.port}/{primary_html.name}"
        print(f"Serving replay at {url} (local_assets mounted at /local_assets). Press Ctrl+C to stop.")
        webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nServer stopped.")
            server.server_close()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
