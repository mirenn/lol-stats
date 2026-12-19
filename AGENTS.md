# AGENTS.md

## Repository Map
- `collector/` — Riot API match collector, stats aggregator, and pytest suite (`collector/tests/`).
- `research/` — Top-lane 1v1 RL simulator (`research/toplane_sim/`) and local training/replay scripts (`run_quick_rl.py`, `render_replay.py`).
  - `research/toplane_sim/sim/` — Engine modules (`constants`, `entities`, `combat`, `abilities`, `champ_kits`, `world`, `observation`, `engine`); re-exported via `mechanics.py`.
  - `research/toplane_sim/replay_3d_assets/` — External HTML/CSS/JS templates assembled by `replay_3d.py`.
- `web/` — React + TypeScript + Vite frontend (`web/src/components/`, `web/src/components/draft/`).
- `notebooks/` — Colab notebooks importing `research/toplane_sim`.

## Verification Commands
- Python tests: `cd collector && uv run pytest -q`
- Frontend type-check & build: `cd web && npm run build`

## Context-Saving Rules
- Never read lockfiles or generated output directories: `uv.lock`, `package-lock.json`, `outputs/`, `web/dist/`.
- Never commit untracked `outputs/` artifacts or secrets (`.env`, `secrets/`).
- Before opening large files (>400 lines), locate symbols with `grep` / `git grep` and read targeted line ranges only.
- Preserve public re-exports in `research/toplane_sim/__init__.py` and `mechanics.py` so notebooks and scripts keep working unchanged.
