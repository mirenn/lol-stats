from __future__ import annotations

import ast
from pathlib import Path

from toplane_sim import (
    CHAMPION_BUILD_PATHS,
    CHAMPION_KITS,
    CHAMPION_SHOP_BRANCHES,
    CHAMPION_SLOT_ID,
    DEFAULT_CHAMPION_STATS,
    DEFAULT_RUNES,
    RUNE_PRESETS,
    ScriptedPolicy,
    TopLaneSimEngine,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
RESEARCH_DIR = REPO_ROOT / "research"


def test_all_registered_champions_have_complete_sim_definitions() -> None:
    champs = tuple(CHAMPION_SLOT_ID.keys())
    assert len(champs) >= 10
    for champ in champs:
        assert champ in DEFAULT_CHAMPION_STATS
        assert champ in CHAMPION_KITS
        assert champ in DEFAULT_RUNES
        assert champ in CHAMPION_BUILD_PATHS
        assert champ in CHAMPION_SHOP_BRANCHES


def test_all_new_champions_rollout_cleanly_as_blue_and_red() -> None:
    new_champs = ("Camille", "Darius", "Fiora", "Sett", "Mordekaiser")
    for idx, champ in enumerate(new_champs):
        opp = new_champs[(idx + 1) % len(new_champs)]
        eng = TopLaneSimEngine(
            blue_champ=champ,
            red_champ=opp,
            blue_build_mode="rl",
            red_build_mode="rl",
            seed=100 + idx,
        )
        eng.reset()
        pb = ScriptedPolicy(champ, profile="aggressive", seed=200 + idx)
        pr = ScriptedPolicy(opp, profile="standard", seed=300 + idx)
        for _ in range(40):
            ob, mb = eng.get_observation(0), eng.get_action_mask(0)
            or_, mr = eng.get_observation(1), eng.get_action_mask(1)
            ab = pb(ob, mb, eng, 0)
            ar = pr(or_, mr, eng, 1)
            _, _, term, trunc, _ = eng.step(ab, ar)
            if term or trunc:
                break
        assert eng.t > 0.0


def test_run_quick_rl_rune_presets_cover_all_champions() -> None:
    src = (RESEARCH_DIR / "run_quick_rl.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    preset_map: dict[str, str] | None = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "DEFAULT_CHAMP_RUNE_PRESET":
                    preset_map = ast.literal_eval(node.value)
    assert preset_map is not None
    for champ in CHAMPION_SLOT_ID:
        assert champ in preset_map, f"Missing DEFAULT_CHAMP_RUNE_PRESET entry for {champ}"
        assert preset_map[champ] in RUNE_PRESETS, f"Unknown rune preset {preset_map[champ]!r} for {champ}"


def test_ps1_launchers_validate_set_includes_all_champions() -> None:
    champs = tuple(CHAMPION_SLOT_ID.keys())
    for script_name in ("run_on_gce.ps1", "run_on_colab.ps1"):
        content = (RESEARCH_DIR / script_name).read_text(encoding="utf-8")
        for champ in champs:
            assert f'"{champ}"' in content, f"{script_name} ValidateSet missing {champ}"
