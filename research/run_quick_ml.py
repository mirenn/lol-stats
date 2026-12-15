from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

import matplotlib

matplotlib.use("Agg")
import lightgbm as lgb
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
import shap
from sklearn.metrics import log_loss, mean_squared_error, r2_score, roc_auc_score
from sklearn.model_selection import StratifiedKFold

RESEARCH_DIR = Path(__file__).resolve().parent
REPO_ROOT = RESEARCH_DIR.parent
COLLECTOR_SRC = REPO_ROOT / "collector" / "src"
if str(COLLECTOR_SRC) not in sys.path:
    sys.path.insert(0, str(COLLECTOR_SRC))

from lol_stats.timeline import (  # noqa: E402
    generate_synthetic_matchup_dataset,
    load_matchup_jsonl,
    resolve_champion_id,
)

FEATURE_COLS = [
    "side_red",
    "has_ignite",
    "has_teleport",
    "doran_shield",
    "phase_rush",
    "conqueror",
    "q_start",
    "first_max_e",
    "q_points_lv6",
    "e_points_lv6",
    "mean_lane_pos_m2_m4",
    "mean_lane_pos_m5_m8",
    "push_ratio_m2_m8",
    "pull_ratio_m2_m8",
    "min_enemy_jg_dist_m3_m6",
    "enemy_jg_near_count_m3_m8",
    "first_recall_sec_filled",
    "first_recall_boots",
    "first_recall_steelcaps",
    "first_recall_armor",
    "first_recall_damage",
    "first_recall_antiheal",
    "first_recall_refillable",
    "total_recalls_14",
    "cs_diff_6",
    "xp_diff_6",
    "gold_diff_6",
]


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Local fast-iteration LightGBM + SHAP matchup analysis (mirrors Notebook 1)."
    )
    parser.add_argument("--mode", choices=["demo", "jsonl"], default="demo")
    parser.add_argument("--jsonl", type=Path, default=None, help="Path to JSONL when --mode=jsonl")
    parser.add_argument("--champ", default="Garen")
    parser.add_argument("--opponent", default="Ambessa")
    parser.add_argument("--role", default="TOP")
    parser.add_argument("--matches", type=int, default=600)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output-dir", type=Path, default=RESEARCH_DIR / "outputs" / "quick_ml")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    out_dir = args.output_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    champ_id = resolve_champion_id(args.champ)
    opp_id = resolve_champion_id(args.opponent)

    if args.mode == "demo":
        records = generate_synthetic_matchup_dataset(
            num_matches=args.matches,
            seed=args.seed,
            champion_id=champ_id,
            opponent_champion_id=opp_id,
            role=args.role,
        )
    else:
        if args.jsonl is None or not args.jsonl.is_file():
            raise FileNotFoundError(f"JSONL not found: {args.jsonl}")
        records = load_matchup_jsonl(args.jsonl)

    if not records:
        raise RuntimeError("No matchup records found to analyze.")

    df_matches = pd.DataFrame([{k: v for k, v in r.items() if k != "frames"} for r in records])
    frame_rows = [
        {"match_id": r["match_id"], "win": r["win"], "side": r["side"], **f}
        for r in records
        for f in r.get("frames", [])
    ]
    df_frames = pd.DataFrame(frame_rows)

    print(f"Matches: {len(df_matches)} | Win Rate: {df_matches['win'].mean() * 100:.1f}%")

    # 1. Per-minute laning curves
    sns.set_theme(style="whitegrid")
    fig, axes = plt.subplots(2, 2, figsize=(13, 8.5), sharex=True)
    for ax, (col, title) in zip(
        axes.flat,
        [
            ("gold_diff", "Gold Diff (Self - Opp)"),
            ("xp_diff", "XP Diff (Self - Opp)"),
            ("cs_diff", "CS Diff (Self - Opp)"),
            ("lane_pos", "Lane Pos s_self"),
        ],
    ):
        for win_val, label, color in [(1, "Win", "#2563eb"), (0, "Loss", "#dc2626")]:
            sub = df_frames[df_frames["win"] == win_val]
            grp = sub.groupby("minute")[col].agg(["mean", "sem"]).reset_index()
            ax.plot(grp["minute"], grp["mean"], marker="o", markersize=4, label=label, color=color)
            ax.fill_between(
                grp["minute"],
                grp["mean"] - 1.96 * grp["sem"],
                grp["mean"] + 1.96 * grp["sem"],
                color=color,
                alpha=0.15,
            )
        ax.axhline(0.50 if col == "lane_pos" else 0, color="gray", linestyle="--", linewidth=1)
        ax.set_title(title, fontweight="bold")
        ax.set_xlabel("Minute")
        ax.legend(fontsize=8)
    plt.suptitle(f"{args.champ} vs {args.opponent} ({args.role}) — Laning Curves", fontweight="bold")
    plt.tight_layout()
    curves_path = out_dir / "01_laning_curves.png"
    plt.savefig(curves_path, dpi=150)
    plt.close(fig)

    # 2. Leak-free LightGBM + SHAP
    df_ml = df_matches.copy()
    df_ml["side_red"] = (df_ml["side"] == "RED").astype(int)
    df_ml["first_max_e"] = (df_ml["first_max_skill"] == "E").astype(int)
    df_ml["q_start"] = df_ml["skill_order_lv3"].astype(str).str.startswith("Q").astype(int)
    df_ml["doran_shield"] = (df_ml["starting_item_primary"] == 1054).astype(int)
    df_ml["phase_rush"] = (df_ml["keystone_id"] == 8230).astype(int)
    df_ml["conqueror"] = (df_ml["keystone_id"] == 8010).astype(int)
    df_ml["first_recall_sec_filled"] = df_ml["first_recall_sec"].fillna(600.0)
    df_ml["min_enemy_jg_dist_m3_m6"] = df_ml["min_enemy_jg_dist_m3_m6"].fillna(6000.0)

    valid_mask = df_ml["gold_diff_14"].notna() & df_ml["gold_diff_6"].notna()
    df_model = df_ml[valid_mask].reset_index(drop=True)
    X = df_model[FEATURE_COLS]
    y_gold = df_model["gold_diff_14"].astype(float)
    y_win = df_model["win"].astype(int)

    n_splits = min(5, max(2, int(y_win.value_counts().min())))
    skf = StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=args.seed)
    oof_gold = np.zeros(len(df_model))
    oof_win = np.zeros(len(df_model))

    for tr_idx, va_idx in skf.split(X, y_win):
        reg = lgb.LGBMRegressor(
            n_estimators=250,
            learning_rate=0.04,
            num_leaves=15,
            min_child_samples=10,
            subsample=0.85,
            colsample_bytree=0.85,
            random_state=args.seed,
            verbose=-1,
        )
        reg.fit(X.iloc[tr_idx], y_gold.iloc[tr_idx])
        oof_gold[va_idx] = reg.predict(X.iloc[va_idx])

        clf = lgb.LGBMClassifier(
            n_estimators=250,
            learning_rate=0.04,
            num_leaves=15,
            min_child_samples=10,
            subsample=0.85,
            colsample_bytree=0.85,
            random_state=args.seed,
            verbose=-1,
        )
        clf.fit(X.iloc[tr_idx], y_win.iloc[tr_idx])
        oof_win[va_idx] = clf.predict_proba(X.iloc[va_idx])[:, 1]

    rmse = float(np.sqrt(mean_squared_error(y_gold, oof_gold)))
    r2 = float(r2_score(y_gold, oof_gold))
    auc = float(roc_auc_score(y_win, oof_win))
    ll = float(log_loss(y_win, oof_win))
    print(f"{n_splits}-Fold OOF GoldDiff@14 -> RMSE: {rmse:.1f} | R2: {r2:.3f}")
    print(f"{n_splits}-Fold OOF Win Prob    -> ROC-AUC: {auc:.3f} | LogLoss: {ll:.3f}")

    final_reg = lgb.LGBMRegressor(
        n_estimators=250,
        learning_rate=0.04,
        num_leaves=15,
        min_child_samples=10,
        subsample=0.85,
        colsample_bytree=0.85,
        random_state=args.seed,
        verbose=-1,
    )
    final_reg.fit(X, y_gold)
    explainer = shap.TreeExplainer(final_reg)
    shap_values = explainer.shap_values(X)

    plt.figure(figsize=(10, 6.5))
    shap.summary_plot(shap_values, X, max_display=15, show=False)
    plt.title(f"SHAP Impact on 14m Gold Diff ({args.champ} vs {args.opponent})", fontweight="bold")
    plt.tight_layout()
    shap_path = out_dir / "02_shap_summary.png"
    plt.savefig(shap_path, dpi=150)
    plt.close()

    mean_abs_shap = np.abs(shap_values).mean(axis=0)
    top_drivers = (
        pd.DataFrame({"feature": FEATURE_COLS, "mean_abs_shap": mean_abs_shap})
        .sort_values("mean_abs_shap", ascending=False)
        .head(8)
    )

    win_frames = df_frames[df_frames["win"] == 1].groupby("minute")[["lane_pos", "gold_diff", "xp_diff", "cs_diff"]].mean()
    loss_frames = df_frames[df_frames["win"] == 0].groupby("minute")[["lane_pos", "gold_diff", "xp_diff", "cs_diff"]].mean()

    optimal_recall = df_matches[df_matches["win"] == 1]["first_recall_sec"].dropna().median()
    starter_stats = df_matches.groupby("starting_item_primary")["win"].agg(["count", "mean"])
    starter_valid = starter_stats[starter_stats["count"] >= 20]
    rec_starter = int(starter_valid["mean"].idxmax()) if not starter_valid.empty else 1054

    max_stats = df_matches.groupby("first_max_skill")["win"].agg(["count", "mean"])
    max_valid = max_stats[(max_stats["count"] >= 20) & (max_stats.index.isin(["Q", "E"]))]
    rec_first_max = str(max_valid["mean"].idxmax()) if not max_valid.empty else "E"

    calibration = {
        "champion": args.champ,
        "opponent": args.opponent,
        "role": args.role,
        "n_matches": int(len(df_matches)),
        "win_rate": round(float(df_matches["win"].mean()), 4),
        "cv_metrics": {"rmse": round(rmse, 2), "r2": round(r2, 4), "roc_auc": round(auc, 4), "log_loss": round(ll, 4)},
        "recommended_starting_item": rec_starter,
        "recommended_first_max": rec_first_max,
        "median_win_first_recall_sec": round(float(optimal_recall), 1) if pd.notna(optimal_recall) else 305.0,
        "win_curve": {
            str(int(m)): {k: round(float(v), 4) for k, v in row.items()}
            for m, row in win_frames.iterrows()
        },
        "loss_curve": {
            str(int(m)): {k: round(float(v), 4) for k, v in row.items()}
            for m, row in loss_frames.iterrows()
        },
        "top_shap_drivers": top_drivers.to_dict(orient="records"),
    }
    cal_path = out_dir / "matchup_calibration.json"
    cal_path.write_text(json.dumps(calibration, ensure_ascii=False, indent=2), encoding="utf-8")

    print("Saved outputs:")
    print(" ", curves_path)
    print(" ", shap_path)
    print(" ", cal_path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
