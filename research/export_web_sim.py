from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

RESEARCH_DIR = Path(__file__).resolve().parent
SIM_PKG_DIR = RESEARCH_DIR / "toplane_sim"

# Pure-Python files required to run TopLaneSimEngine + LiveMatchSession + CoachRecorder in Pyodide.
# Excludes gymnasium/matplotlib/replay_3d HTML templates to keep bundle tiny and dependency-free.
_BUNDLE_FILES: tuple[str, ...] = (
    "toplane_sim/champions.py",
    "toplane_sim/mechanics.py",
    "toplane_sim/opponents.py",
    "toplane_sim/playbook.py",
    "toplane_sim/coach.py",
    "toplane_sim/live_play.py",
    "toplane_sim/browser_bridge.py",
    "toplane_sim/sim/__init__.py",
    "toplane_sim/sim/constants.py",
    "toplane_sim/sim/entities.py",
    "toplane_sim/sim/abilities.py",
    "toplane_sim/sim/champ_kits.py",
    "toplane_sim/sim/combat.py",
    "toplane_sim/sim/observation.py",
    "toplane_sim/sim/world.py",
    "toplane_sim/sim/engine.py",
)

# Lightweight stubs for package __init__.py and replay_3d.py inside Pyodide
_BROWSER_INIT_STUB = """from __future__ import annotations
# Browser Pyodide runtime stub — imports are loaded directly by submodule.
"""

_BROWSER_REPLAY_3D_STUB = """from __future__ import annotations
from pathlib import Path
from typing import Any

_ASSETS_DIR = Path(".")

def render_replay_3d_html(payload: dict[str, Any], out_path: Path, title: str = "") -> Path:
    del payload, title
    return out_path
"""


def export_bundle(out_path: Path) -> None:
    files: dict[str, str] = {
        "toplane_sim/__init__.py": _BROWSER_INIT_STUB,
        "toplane_sim/replay_3d.py": _BROWSER_REPLAY_3D_STUB,
    }
    for rel in _BUNDLE_FILES:
        src = RESEARCH_DIR / rel
        if not src.is_file():
            raise FileNotFoundError(f"Missing required simulator file: {src}")
        files[rel] = src.read_text(encoding="utf-8")

    payload = {
        "format": "lol_stats_pyodide_sim_v1",
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "file_count": len(files),
        "files": files,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    size_kb = out_path.stat().st_size / 1024.0
    print(f"[OK] Exported Pyodide sim bundle -> {out_path} ({len(files)} files, {size_kb:.1f} KB)")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Bundle pure-Python toplane_sim modules into web/public/sim/toplane_sim_bundle.json for Pyodide."
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=RESEARCH_DIR.parent / "web" / "public" / "sim" / "toplane_sim_bundle.json",
        help="Output bundle JSON path",
    )
    args = parser.parse_args()
    export_bundle(args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
