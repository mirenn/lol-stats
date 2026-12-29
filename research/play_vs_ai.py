from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import webbrowser

import numpy as np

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
    LiveMatchSession,
    ScriptedPolicy,
    TopLaneSimEngine,
    create_live_play_server,
    fetch_ddragon_champion_stats,
    make_ppo_eval_fn,
)

CHAMPS = tuple(CHAMPION_SLOT_ID.keys())


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Play a real-time LoL-style 1v1 top-lane match in 3D against a trained MaskablePPO model (or scripted AI)."
    )
    parser.add_argument(
        "--ai-model",
        type=Path,
        default=None,
        help="Path to trained MaskablePPO .zip for the AI opponent (omit to play vs ScriptedPolicy)",
    )
    parser.add_argument(
        "--coach-model",
        type=Path,
        default=None,
        help="Optional MaskablePPO .zip used to evaluate your play and auto-save coaching_report.json (auto-detected if omitted)",
    )
    parser.add_argument(
        "--ai-profile",
        choices=["passive_farmer", "standard", "aggressive"],
        default="standard",
        help="Fallback ScriptedPolicy profile when --ai-model is omitted",
    )
    parser.add_argument(
        "--human-side",
        choices=["blue", "red"],
        default="blue",
        help="Which side you play (default: blue)",
    )
    parser.add_argument("--blue-champ", choices=CHAMPS, default="Garen")
    parser.add_argument("--red-champ", choices=CHAMPS, default="Aatrox")
    parser.add_argument("--calibration", type=Path, default=None, help="Optional matchup_calibration.json")
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--decision-dt", type=float, default=DEFAULT_DECISION_DT)
    parser.add_argument("--frame-stack", type=int, default=DEFAULT_FRAME_STACK)
    parser.add_argument("--sub-dt", type=float, default=0.08, help="Live sim tick interval in seconds (default: 0.08)")
    parser.add_argument("--port", type=int, default=8766, help="Local HTTP server port (default: 8766)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser")
    return parser.parse_args()


def _load_ppo_policy(model_path: Path):
    from sb3_contrib import MaskablePPO

    loaded = MaskablePPO.load(str(model_path))
    obs_n = int(loaded.observation_space.shape[0])

    def _policy(obs, mask, engine, side):
        del engine, side
        act, _ = loaded.predict(
            np.asarray(obs, dtype=np.float32),
            action_masks=np.asarray(mask, dtype=bool),
            deterministic=True,
        )
        return int(act)

    return _policy, obs_n


def _resolve_coach_model_path(explicit: Path | None, ai_model: Path | None, human_champ: str) -> Path | None:
    if explicit is not None and explicit.is_file():
        return explicit
    fnames = [f"{human_champ.lower()}_model.zip"]
    if human_champ == "Garen":
        fnames.append("model.zip")
    search_dirs: list[Path] = []
    if ai_model is not None and ai_model.parent.is_dir():
        search_dirs.append(ai_model.parent)
    for dir_name in ("gce_v3_all10", "gce_v3_universal_rebal_r2"):
        cand_dir = RESEARCH_DIR / "outputs" / dir_name
        if cand_dir.is_dir():
            search_dirs.append(cand_dir)
    for d in search_dirs:
        for fname in fnames:
            cand = d / fname
            if cand.is_file():
                return cand
    if ai_model is not None and ai_model.is_file():
        return ai_model
    return None


def main() -> int:
    args = parse_args()
    human_side = 0 if args.human_side == "blue" else 1
    ai_side = 1 - human_side
    ai_champ = args.red_champ if ai_side == 1 else args.blue_champ
    human_champ = args.blue_champ if human_side == 0 else args.red_champ

    calibration_data = None
    if args.calibration is not None and args.calibration.is_file():
        calibration_data = json.loads(args.calibration.read_text(encoding="utf-8"))

    blue_stats = fetch_ddragon_champion_stats(args.blue_champ)
    red_stats = fetch_ddragon_champion_stats(args.red_champ)

    frame_stack = args.frame_stack
    if args.ai_model is not None:
        ai_policy, obs_n = _load_ppo_policy(args.ai_model)
        if obs_n % BASE_OBS_DIM == 0 and obs_n >= BASE_OBS_DIM:
            frame_stack = obs_n // BASE_OBS_DIM
        ai_label = f"PPO {ai_champ} ({args.ai_model.name})"
    else:
        ai_policy = ScriptedPolicy(ai_champ, profile=args.ai_profile, seed=args.seed + 1)
        ai_label = f"Scripted {ai_champ} ({args.ai_profile})"

    coach_model_path = _resolve_coach_model_path(args.coach_model, args.ai_model, human_champ)
    coach_eval_fn = None
    if coach_model_path is not None:
        coach_eval_fn, coach_obs_n = make_ppo_eval_fn(coach_model_path)
        if coach_obs_n % BASE_OBS_DIM == 0 and coach_obs_n >= BASE_OBS_DIM:
            frame_stack = coach_obs_n // BASE_OBS_DIM

    human_label = f"You ({human_champ})"
    engine = TopLaneSimEngine(
        blue_champ=args.blue_champ,
        red_champ=args.red_champ,
        blue_build_mode="rl" if (human_side == 0 or args.ai_model is not None) else "standard",
        red_build_mode="rl" if (human_side == 1 or args.ai_model is not None) else "standard",
        champion_stats_override={args.blue_champ: blue_stats, args.red_champ: red_stats},
        calibration_weights=calibration_data,
        decision_dt=args.decision_dt,
        frame_stack=frame_stack,
        seed=args.seed,
        record_replay=True,
    )

    session = LiveMatchSession(
        engine,
        ai_policy,
        human_side=human_side,
        human_label=human_label,
        ai_label=ai_label,
        sub_dt=args.sub_dt,
        save_dir=RESEARCH_DIR / "outputs" / "live_replays",
        coach_eval_fn=coach_eval_fn,
    )
    session.start_background_loop()

    assets_dir = RESEARCH_DIR / "local_assets"
    match_title = (
        f"{human_label} vs {ai_label}"
        if human_side == 0
        else f"{ai_label} vs {human_label}"
    )
    server = create_live_play_server(
        session,
        host="127.0.0.1",
        port=args.port,
        assets_dir=assets_dir,
        title=match_title,
    )
    url = f"http://127.0.0.1:{args.port}/"
    print(f"Live 1v1 Arena ready at {url}")
    print(f"Matchup: {match_title} (human={args.human_side}, decision_dt={args.decision_dt}s, tick={args.sub_dt}s)")
    if coach_model_path is not None:
        print(f"AI Coach active: {coach_model_path} -> reports saved to research/outputs/live_replays/coaching_*.json")
    print("Controls: Right-Click=Move/AA | Q/W/E/R=Skills (cursor aim) | A=Attack-Move | S=Stop | D/F=Summoner | 4=Ward | B=Recall | Y=Cam Lock | Space=Center | P=Pause")
    print("Press Ctrl+C to stop.")
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping live arena server...")
    finally:
        session.stop_background_loop()
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
