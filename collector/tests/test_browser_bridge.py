from __future__ import annotations

import json
from pathlib import Path
import sys

RESEARCH_DIR = Path(__file__).resolve().parents[2] / "research"
if str(RESEARCH_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_DIR))

from export_web_sim import export_bundle  # noqa: E402
from toplane_sim.browser_bridge import BrowserArenaSession, get_base_obs_dim  # noqa: E402


def _dummy_policy(obs: list[float], mask: list[bool]) -> dict[str, object]:
    valid = [i for i, ok in enumerate(mask) if ok]
    action = valid[0] if valid else 0
    n = max(1, len(mask))
    probs = [1.0 / len(valid) if ok else 0.0 for ok in mask] if valid else [1.0 / n] * n
    return {"action": action, "probs": probs, "value": 0.25}


def test_browser_arena_session_match_drill_and_report() -> None:
    assert get_base_obs_dim() > 0

    arena = BrowserArenaSession(
        blue_champ="Garen",
        red_champ="Ambessa",
        human_side=0,
        ai_predict_cb=_dummy_policy,
        coach_predict_cb=_dummy_policy,
        seed=123,
    )

    init_pkt = json.loads(arena.get_initial_packet_json())
    assert init_pkt["live"]["human_side"] == 0
    assert init_pkt["snapshotCount"] >= 1
    assert init_pkt["drill"]["active"] is False

    # Level up Q and issue move / cast commands
    lvl_res = json.loads(arena.apply_command_json(json.dumps({"cmd": "level_up", "skill": "Q"})))
    assert isinstance(lvl_res, dict)
    arena.apply_command_json(json.dumps({"cmd": "move", "pos": 0.45, "lat": 0.0}))

    # Step enough ticks (> 6s) so multiple snapshots and coach records are captured
    last_pkt = init_pkt
    for _ in range(85):
        last_pkt = json.loads(arena.step_tick_json())
    assert last_pkt["frame"]["t"] > 6.0
    assert last_pkt["snapshotCount"] >= 2

    # Build coaching report
    report = json.loads(arena.build_coaching_report_json())
    assert report["format"] == "lol_stats_coaching_v1"
    assert len(report["timeline"]) >= 1

    # Start a blunder retry drill and run until finished
    drill_start = json.loads(arena.start_drill_at_json(target_t=65.0, orig_drop=0.4, duration_sec=1.0))
    assert drill_start["ok"] is True
    assert drill_start["packet"]["drill"]["active"] is True

    drill_pkt = drill_start["packet"]
    for _ in range(25):
        drill_pkt = json.loads(arena.step_tick_json())
        if drill_pkt["drill"].get("finished"):
            break
    assert drill_pkt["drill"]["finished"] is True
    assert "valueDelta" in drill_pkt["drill"]
    assert "improved" in drill_pkt["drill"]


def test_browser_arena_session_camille_scripted_fallback() -> None:
    arena = BrowserArenaSession(
        blue_champ="Camille",
        red_champ="Aatrox",
        human_side=0,
        ai_predict_cb=None,
        coach_predict_cb=_dummy_policy,
        seed=456,
    )
    init_pkt = json.loads(arena.get_initial_packet_json())
    cam = init_pkt["frame"]["champs"][0]
    assert cam["key"] == "Camille"
    assert "w_cast" in cam
    assert "r_zone" in cam
    assert "p_shield_type" in cam

    # Level W and cast W toward opponent, verify w_cast telegraph appears in frame
    arena.apply_command_json(json.dumps({"cmd": "level_up", "skill": "W"}))
    arena.apply_command_json(json.dumps({"cmd": "cast_w", "pos": 0.6, "lat": 0.0}))
    pkt = json.loads(arena.step_tick_json())
    assert pkt["frame"]["champs"][0]["w_cast"] > 0.0


def test_export_web_sim_bundle(tmp_path: Path) -> None:
    out_file = tmp_path / "toplane_sim_bundle.json"
    export_bundle(out_file)
    assert out_file.is_file()
    data = json.loads(out_file.read_text(encoding="utf-8"))
    assert data["format"] == "lol_stats_pyodide_sim_v1"
    assert "toplane_sim/browser_bridge.py" in data["files"]
    assert "toplane_sim/sim/champ_kits.py" in data["files"]
    assert data["file_count"] == len(data["files"])
