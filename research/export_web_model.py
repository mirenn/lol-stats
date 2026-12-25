from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any

import numpy as np
import torch
import torch.nn as nn

RESEARCH_DIR = Path(__file__).resolve().parent
if str(RESEARCH_DIR) not in sys.path:
    sys.path.insert(0, str(RESEARCH_DIR))

from toplane_sim.champions import CHAMPION_SLOT_ID  # noqa: E402
from toplane_sim.sim.constants import ACTION_NAMES, BASE_OBS_DIM, NUM_ACTIONS, SIM_VERSION  # noqa: E402


_ACTIVATION_MAP: dict[type[nn.Module], str] = {
    nn.Tanh: "tanh",
    nn.ReLU: "relu",
    nn.ELU: "elu",
    nn.GELU: "gelu",
    nn.SiLU: "silu",
    nn.LeakyReLU: "leaky_relu",
    nn.Identity: "none",
}


def build_champ_file_map(src_dir: Path | None = None) -> dict[str, str]:
    """Build filename -> champion mapping for all registered champions plus Blue model.zip."""
    blue_champ = "Garen"
    if src_dir is not None:
        summary_path = src_dir / "summary.json"
        if summary_path.is_file():
            try:
                summary = json.loads(summary_path.read_text(encoding="utf-8"))
                cand = summary.get("blue_champ")
                if isinstance(cand, str) and cand in CHAMPION_SLOT_ID:
                    blue_champ = cand
            except (OSError, ValueError):
                pass
    mapping: dict[str, str] = {"model.zip": blue_champ}
    for champ in CHAMPION_SLOT_ID:
        mapping[f"{champ.lower()}_model.zip"] = champ
    return mapping


_CHAMP_FILE_MAP: dict[str, str] = build_champ_file_map()


def _encode_tensor(arr: np.ndarray, dtype: str) -> str:
    if dtype == "float16":
        buf = np.ascontiguousarray(arr, dtype="<f2").tobytes()
    elif dtype == "float32":
        buf = np.ascontiguousarray(arr, dtype="<f4").tobytes()
    else:
        raise ValueError(f"Unsupported dtype: {dtype}")
    return base64.b64encode(buf).decode("ascii")


def _decode_tensor(b64: str, shape: list[int], dtype: str) -> np.ndarray:
    raw = base64.b64decode(b64)
    np_dtype = "<f2" if dtype == "float16" else "<f4"
    return np.frombuffer(raw, dtype=np_dtype).astype(np.float32).reshape(shape)


def _extract_sequential_layers(
    module: nn.Module,
    dtype: str,
    final_linear: nn.Linear | None = None,
) -> list[dict[str, Any]]:
    """Extract Linear + Activation pairs from an SB3 Sequential MLP block."""
    layers: list[dict[str, Any]] = []
    children = list(module.children()) if isinstance(module, nn.Sequential) else [module]

    i = 0
    while i < len(children):
        child = children[i]
        if isinstance(child, nn.Linear):
            act = "none"
            if i + 1 < len(children):
                nxt = children[i + 1]
                for cls, name in _ACTIVATION_MAP.items():
                    if isinstance(nxt, cls):
                        act = name
                        i += 1
                        break
            w = child.weight.detach().cpu().numpy()
            b = child.bias.detach().cpu().numpy() if child.bias is not None else np.zeros(w.shape[0], dtype=np.float32)
            layers.append(
                {
                    "in": int(w.shape[1]),
                    "out": int(w.shape[0]),
                    "activation": act,
                    "weight_b64": _encode_tensor(w, dtype),
                    "bias_b64": _encode_tensor(b, dtype),
                }
            )
        i += 1

    if final_linear is not None:
        w = final_linear.weight.detach().cpu().numpy()
        b = (
            final_linear.bias.detach().cpu().numpy()
            if final_linear.bias is not None
            else np.zeros(w.shape[0], dtype=np.float32)
        )
        layers.append(
            {
                "in": int(w.shape[1]),
                "out": int(w.shape[0]),
                "activation": "none",
                "weight_b64": _encode_tensor(w, dtype),
                "bias_b64": _encode_tensor(b, dtype),
            }
        )
    return layers


def _apply_activation(x: np.ndarray, act: str) -> np.ndarray:
    if act == "tanh":
        return np.tanh(x)
    if act == "relu":
        return np.maximum(x, 0.0)
    if act == "elu":
        return np.where(x > 0.0, x, np.expm1(x))
    if act == "silu":
        return x / (1.0 + np.exp(-x))
    if act == "leaky_relu":
        return np.where(x > 0.0, x, 0.01 * x)
    return x


def _run_exported_mlp(x: np.ndarray, layers: list[dict[str, Any]], dtype: str) -> np.ndarray:
    h = x.astype(np.float32)
    for layer in layers:
        w = _decode_tensor(layer["weight_b64"], [layer["out"], layer["in"]], dtype)
        b = _decode_tensor(layer["bias_b64"], [layer["out"]], dtype)
        h = h @ w.T + b
        h = _apply_activation(h, layer["activation"])
    return h


def export_single_model(
    model_path: Path,
    out_path: Path,
    *,
    champion: str,
    dtype: str = "float16",
    verify_samples: int = 32,
) -> dict[str, Any]:
    from sb3_contrib import MaskablePPO

    loaded = MaskablePPO.load(str(model_path), device="cpu")
    policy = loaded.policy
    policy.eval()

    obs_dim = int(loaded.observation_space.shape[0])
    num_actions = int(loaded.action_space.n)
    frame_stack = obs_dim // BASE_OBS_DIM if (obs_dim % BASE_OBS_DIM == 0 and obs_dim >= BASE_OBS_DIM) else 1

    mlp_ext = policy.mlp_extractor
    shared_layers = (
        _extract_sequential_layers(mlp_ext.shared_net, dtype)
        if hasattr(mlp_ext, "shared_net") and len(list(mlp_ext.shared_net.children())) > 0
        else []
    )
    policy_layers = _extract_sequential_layers(mlp_ext.policy_net, dtype, final_linear=policy.action_net)
    value_layers = _extract_sequential_layers(mlp_ext.value_net, dtype, final_linear=policy.value_net)

    # Verify numerical accuracy against PyTorch reference
    rng = np.random.default_rng(42)
    test_obs = rng.uniform(-1.0, 1.0, size=(verify_samples, obs_dim)).astype(np.float32)
    with torch.no_grad():
        obs_t = torch.as_tensor(test_obs, dtype=torch.float32)
        features = policy.extract_features(obs_t)
        latent_pi, latent_vf = mlp_ext(features)
        ref_logits = policy.action_net(latent_pi).cpu().numpy()
        ref_values = policy.value_net(latent_vf).cpu().numpy().reshape(-1)

    h_shared = _run_exported_mlp(test_obs, shared_layers, dtype) if shared_layers else test_obs
    exp_logits = _run_exported_mlp(h_shared, policy_layers, dtype)
    exp_values = _run_exported_mlp(h_shared, value_layers, dtype).reshape(-1)

    max_logit_err = float(np.max(np.abs(ref_logits - exp_logits)))
    max_value_err = float(np.max(np.abs(ref_values - exp_values)))
    argmax_match = float(np.mean(np.argmax(ref_logits, axis=1) == np.argmax(exp_logits, axis=1)))

    action_names = list(ACTION_NAMES[:num_actions]) if num_actions <= len(ACTION_NAMES) else [f"ACTION_{i}" for i in range(num_actions)]

    payload: dict[str, Any] = {
        "format": "lol_stats_ppo_mlp_v1",
        "champion": champion,
        "source_file": model_path.name,
        "sim_version": SIM_VERSION,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "dtype": dtype,
        "obs_dim": obs_dim,
        "base_obs_dim": BASE_OBS_DIM,
        "frame_stack": frame_stack,
        "num_actions": num_actions,
        "action_names": action_names,
        "shared_layers": shared_layers,
        "policy_layers": policy_layers,
        "value_layers": value_layers,
        "verification": {
            "samples": verify_samples,
            "max_logit_abs_err": round(max_logit_err, 6),
            "max_value_abs_err": round(max_value_err, 6),
            "argmax_match_rate": round(argmax_match, 4),
        },
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    size_kb = out_path.stat().st_size / 1024.0
    print(
        f"[OK] {champion:8s} -> {out_path.name} ({size_kb:.1f} KB, {dtype}) | "
        f"obs={obs_dim} (stack={frame_stack}) | max_logit_err={max_logit_err:.5f}, "
        f"max_val_err={max_value_err:.5f}, argmax_match={argmax_match * 100:.1f}%"
    )
    return {
        "id": out_path.stem,
        "champion": champion,
        "file": out_path.name,
        "size_kb": round(size_kb, 1),
        "obs_dim": obs_dim,
        "frame_stack": frame_stack,
        "num_actions": num_actions,
        "dtype": dtype,
        "sim_version": SIM_VERSION,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Export trained MaskablePPO .zip models into lightweight browser-ready JSON (Actor + Critic)."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--model", type=Path, help="Single MaskablePPO .zip path")
    group.add_argument("--dir", type=Path, help="Training output directory containing model.zip / *_model.zip")

    parser.add_argument("--champion", type=str, default="Garen", help="Champion name (used with --model)")
    parser.add_argument(
        "--out",
        type=Path,
        default=None,
        help="Output JSON file path (used with --model) or output directory (used with --dir)",
    )
    parser.add_argument(
        "--dtype",
        choices=["float16", "float32"],
        default="float16",
        help="Weight storage dtype (default: float16, ~50%% smaller with negligible error)",
    )
    parser.add_argument(
        "--merge",
        action="store_true",
        help="Merge newly exported entries into existing manifest.json instead of overwriting it",
    )
    return parser.parse_args()


def merge_manifest_entries(
    existing_entries: list[dict[str, Any]],
    new_entries: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Merge model manifest entries keyed by champion name, preserving slot order."""
    by_champ: dict[str, dict[str, Any]] = {}
    for entry in existing_entries:
        champ = str(entry.get("champion", ""))
        if champ:
            by_champ[champ] = entry
    for entry in new_entries:
        champ = str(entry.get("champion", ""))
        if champ:
            by_champ[champ] = entry
    slot_order = {champ: idx for idx, champ in enumerate(CHAMPION_SLOT_ID)}
    return sorted(by_champ.values(), key=lambda e: (slot_order.get(str(e.get("champion", "")), 999), str(e.get("champion", ""))))


def main() -> int:
    args = parse_args()
    default_web_models = RESEARCH_DIR.parent / "web" / "public" / "models"

    if args.model is not None:
        out_path = args.out or (default_web_models / f"{args.champion.lower()}_{SIM_VERSION}.json")
        entry = export_single_model(args.model, out_path, champion=args.champion, dtype=args.dtype)
        if args.merge:
            manifest_path = out_path.parent / "manifest.json"
            existing: list[dict[str, Any]] = []
            if manifest_path.is_file():
                try:
                    prev = json.loads(manifest_path.read_text(encoding="utf-8"))
                    if isinstance(prev.get("models"), list):
                        existing = prev["models"]
                except (OSError, ValueError):
                    pass
            merged = merge_manifest_entries(existing, [entry])
            manifest = {
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "source_dir": args.model.parent.name,
                "sim_version": SIM_VERSION,
                "models": merged,
            }
            manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"[OK] Manifest merged -> {manifest_path} ({len(merged)} models)")
        return 0

    src_dir: Path = args.dir
    if not src_dir.is_dir():
        raise FileNotFoundError(f"Directory not found: {src_dir}")

    out_dir = args.out or default_web_models
    out_dir.mkdir(parents=True, exist_ok=True)

    champ_file_map = build_champ_file_map(src_dir)
    entries: list[dict[str, Any]] = []
    exported_champs: set[str] = set()
    for fname, champ in champ_file_map.items():
        if champ in exported_champs:
            continue
        fpath = src_dir / fname
        if fpath.is_file():
            out_file = out_dir / f"{champ.lower()}_{SIM_VERSION}.json"
            entry = export_single_model(fpath, out_file, champion=champ, dtype=args.dtype)
            entries.append(entry)
            exported_champs.add(champ)

    if not entries:
        raise FileNotFoundError(f"No recognized model .zip files found in {src_dir}")

    manifest_path = out_dir / "manifest.json"
    final_entries = entries
    if args.merge and manifest_path.is_file():
        try:
            prev = json.loads(manifest_path.read_text(encoding="utf-8"))
            if isinstance(prev.get("models"), list):
                final_entries = merge_manifest_entries(prev["models"], entries)
        except (OSError, ValueError):
            pass

    manifest = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "source_dir": src_dir.name,
        "sim_version": SIM_VERSION,
        "models": final_entries,
    }
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] Manifest written -> {manifest_path} ({len(final_entries)} models)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
