from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
import sys

from .aggregator import aggregate_to_json
from .ai_guides import generate_ai_guides
from .collector import run_collect, run_collect_multi_region
from .config import load_settings, parse_platforms
from .db import cleanup_old_patches, connect_db, init_db
from .ddragon import fetch_ddragon_assets, load_ddragon_cache
from .mock_seed import seed_mock_matches
from .r2_sync import pull_db_from_r2, push_db_to_r2
from .rate_limiter import SlidingWindowRateLimiter
from .riot_client import RiotClient, platform_to_regional
from .timeline import (
    collect_matchup_timelines,
    export_matchup_csv,
    generate_synthetic_matchup_dataset,
    load_matchup_jsonl,
    resolve_champion_id,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lol-stats",
        description="JP1 Emerald+ League of Legends collector and static stats generator.",
    )
    parser.add_argument("--db", type=Path, default=None, help="Path to SQLite database")
    parser.add_argument(
        "--ddragon-cache",
        type=Path,
        default=None,
        help="Path to cached Data Dragon JSON",
    )
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Enable debug logging",
    )

    sub = parser.add_subparsers(dest="command", required=True)

    p_dd = sub.add_parser("ddragon", help="Fetch latest ja_JP Data Dragon metadata")
    p_dd.add_argument("--locale", default="ja_JP")
    p_dd.add_argument("--version", default=None)

    p_mock = sub.add_parser(
        "seed-mock",
        help="Generate realistic mock matches using Data Dragon metadata for UI preview",
    )
    p_mock.add_argument("--matches", type=int, default=2500)
    p_mock.add_argument("--seed", type=int, default=42)

    p_col = sub.add_parser("collect", help="Collect Emerald+ matches from Riot API")
    p_col.add_argument("--max-seconds", type=int, default=900)
    p_col.add_argument("--max-matches", type=int, default=1000)
    p_col.add_argument("--seed-refresh-hours", type=int, default=24)
    p_col.add_argument("--max-pages-per-division", type=int, default=3)
    p_col.add_argument(
        "--lookback-days",
        type=int,
        default=14,
        help="Limit match ID queries to recent days / latest patch (0 to disable)",
    )
    p_col.add_argument(
        "--platforms",
        default=None,
        help="Comma-separated platform regions (e.g. jp1,kr,euw1,na1)",
    )

    p_agg = sub.add_parser("aggregate", help="Aggregate SQLite DB into static JSON files")
    p_agg.add_argument("--output", type=Path, default=None, help="Output directory")

    p_ai = sub.add_parser(
        "generate-guides",
        help="Batch-generate Japanese pre-game AI guides via Gemini API and embed into static JSON",
    )
    p_ai.add_argument("--output", type=Path, default=None, help="Static JSON output directory")
    p_ai.add_argument("--patch", default=None, help="Target patch (default: latestPatch)")
    p_ai.add_argument(
        "--model",
        default=None,
        help="Gemini model name (default: GEMINI_GUIDE_MODEL or gemini-4-neon)",
    )
    p_ai.add_argument(
        "--vertex-project",
        default=None,
        help="Optional Google Cloud project ID to call Vertex AI / Agent Platform API directly",
    )
    p_ai.add_argument(
        "--vertex-location",
        default=None,
        help="Vertex AI location (default: GEMINI_VERTEX_LOCATION or global)",
    )
    p_ai.add_argument(
        "--max-guides",
        type=int,
        default=20,
        help="Maximum number of champion-role guides to generate in one run (default: 20)",
    )
    p_ai.add_argument(
        "--max-cost-usd",
        type=float,
        default=0.50,
        help="Estimated USD budget cap per run (default: 0.50)",
    )
    p_ai.add_argument(
        "--min-games",
        type=int,
        default=20,
        help="Minimum games required for a champion-role to receive a guide (default: 20)",
    )
    p_ai.add_argument(
        "--refresh-days",
        type=int,
        default=14,
        help="Only refresh an existing guide in the same patch if older than N days and sample doubled",
    )
    p_ai.add_argument(
        "--champions",
        default=None,
        help="Optional comma-separated champion keys/names/IDs (e.g. Garen,Yasuo or ガレン)",
    )
    p_ai.add_argument(
        "--force",
        action="store_true",
        help="Regenerate even if a cached guide already exists for this patch",
    )
    p_ai.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview planned targets and estimated cost without calling Gemini API",
    )

    p_cln = sub.add_parser("cleanup", help="Prune matches older than recent patches")
    p_cln.add_argument("--keep-patches", type=int, default=6)

    sub.add_parser("r2-pull", help="Download compressed SQLite snapshot from Cloudflare R2")
    sub.add_parser("r2-push", help="Upload WAL-safe compressed SQLite snapshot to Cloudflare R2")
    sub.add_parser("mcp", help="Run the LoL Stats JP MCP server over stdio")

    p_cm = sub.add_parser(
        "collect-matchup",
        help="Collect match-v5 timelines for a specific lane matchup",
    )
    p_cm.add_argument("--champ", default="Garen", help="Champion name or ID (default: Garen)")
    p_cm.add_argument("--opponent", default="Ambessa", help="Opponent name or ID (default: Ambessa)")
    p_cm.add_argument("--role", default="TOP", help="Lane role (default: TOP)")
    p_cm.add_argument("--source", choices=["db", "api", "both"], default="both")
    p_cm.add_argument("--platform", default=None, help="Platform override (e.g. jp1, kr, na1)")
    p_cm.add_argument("--max-matches", type=int, default=100)
    p_cm.add_argument("--max-seconds", type=int, default=600)
    p_cm.add_argument("--min-mastery", type=int, default=25000)
    p_cm.add_argument(
        "--tiers",
        default="DIAMOND,EMERALD,MASTER",
        help="Comma-separated rank tiers to scan in order (default: DIAMOND,EMERALD,MASTER)",
    )
    p_cm.add_argument(
        "--mastery-mode",
        choices=["self", "both"],
        default="self",
        help="Filter candidate players by mastery on self champ only or both champs (default: self)",
    )
    p_cm.add_argument(
        "--seed-riot-ids",
        default=None,
        help="Comma-separated Riot IDs (e.g. Name#TAG,Other#JP1) to prioritize",
    )
    p_cm.add_argument("--output", type=Path, default=None, help="Output JSONL path")
    p_cm.add_argument("--csv", type=Path, default=None, help="Optional flattened CSV output path")

    p_demo = sub.add_parser(
        "export-matchup-demo",
        help="Generate synthetic matchup timeline dataset (JSONL/CSV) without Riot API key",
    )
    p_demo.add_argument("--champ", default="Garen", help="Champion name or ID (default: Garen)")
    p_demo.add_argument("--opponent", default="Ambessa", help="Opponent name or ID (default: Ambessa)")
    p_demo.add_argument("--role", default="TOP", help="Lane role (default: TOP)")
    p_demo.add_argument("--matches", type=int, default=600)
    p_demo.add_argument("--seed", type=int, default=42)
    p_demo.add_argument("--output", type=Path, default=None, help="Output JSONL path")
    p_demo.add_argument("--csv", type=Path, default=None, help="Optional flattened CSV output path")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "mcp":
        from .mcp_server import main as mcp_main

        mcp_main()
        return 0

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    output_arg = getattr(args, "output", None)
    settings = load_settings(
        db_path=args.db,
        ddragon_cache_path=args.ddragon_cache,
        output_dir=output_arg,
    )

    if args.command == "ddragon":
        assets = fetch_ddragon_assets(
            settings.ddragon_cache_path,
            locale=args.locale,
            version=args.version,
        )
        print(
            json.dumps(
                {
                    "version": assets.version,
                    "champions": len(assets.champions),
                    "items": len(assets.items),
                    "runes": len(assets.runes),
                    "spells": len(assets.spells),
                    "cache": str(settings.ddragon_cache_path),
                },
                ensure_ascii=False,
            )
        )
        return 0

    if args.command == "r2-pull":
        pulled = pull_db_from_r2(settings)
        print(json.dumps({"pulled": pulled, "db": str(settings.db_path)}))
        return 0

    if args.command == "r2-push":
        size_bytes = push_db_to_r2(settings)
        print(json.dumps({"uploaded_bytes": size_bytes, "key": settings.r2_db_key}))
        return 0

    if args.command == "export-matchup-demo":
        assets = load_ddragon_cache(settings.ddragon_cache_path) if settings.ddragon_cache_path.is_file() else None
        champ_id = resolve_champion_id(args.champ, assets)
        opp_id = resolve_champion_id(args.opponent, assets)
        out_jsonl = args.output or (
            settings.db_path.parent
            / "matchups"
            / f"demo_{args.champ.lower()}_vs_{args.opponent.lower()}_{args.role.lower()}.jsonl"
        )
        out_jsonl.parent.mkdir(parents=True, exist_ok=True)
        records = generate_synthetic_matchup_dataset(
            num_matches=args.matches,
            seed=args.seed,
            champion_id=champ_id,
            opponent_champion_id=opp_id,
            role=args.role,
        )
        with out_jsonl.open("w", encoding="utf-8") as fh:
            for rec in records:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        csv_path = export_matchup_csv(records, args.csv) if args.csv else None
        print(
            json.dumps(
                {
                    "generated": len(records),
                    "champion_id": champ_id,
                    "opponent_champion_id": opp_id,
                    "output_jsonl": str(out_jsonl),
                    "output_csv": str(csv_path) if csv_path else None,
                },
                ensure_ascii=False,
            )
        )
        return 0

    conn = connect_db(settings.db_path)
    try:
        init_db(conn)

        if args.command == "seed-mock":
            assets = load_ddragon_cache(settings.ddragon_cache_path)
            stats = seed_mock_matches(
                conn,
                assets,
                num_matches=args.matches,
                seed=args.seed,
            )
            print(json.dumps(stats, ensure_ascii=False))
            return 0

        if args.command == "collect":
            platforms = (
                parse_platforms(args.platforms)
                if args.platforms
                else settings.collect_platforms
            )
            if len(platforms) == 1:
                platform = platforms[0]
                regional = (
                    platform_to_regional(platform)
                    if (args.platforms or os.getenv("RIOT_PLATFORMS", "").strip())
                    else settings.regional_routing
                )
                limiter = SlidingWindowRateLimiter(settings.rate_limits)
                with RiotClient(
                    settings.riot_api_key,
                    platform_region=platform,
                    regional_routing=regional,
                    rate_limiter=limiter,
                ) as client:
                    stats = run_collect(
                        conn,
                        client,
                        platform_region=platform.upper(),
                        max_seconds=args.max_seconds,
                        max_matches=args.max_matches,
                        seed_refresh_hours=args.seed_refresh_hours,
                        max_pages_per_division=args.max_pages_per_division,
                        lookback_days=args.lookback_days,
                    )
            else:
                conn.close()
                stats = run_collect_multi_region(
                    settings.db_path,
                    settings.riot_api_key,
                    platforms=platforms,
                    rate_limits=settings.rate_limits,
                    max_seconds=args.max_seconds,
                    max_matches=args.max_matches,
                    seed_refresh_hours=args.seed_refresh_hours,
                    max_pages_per_division=args.max_pages_per_division,
                    lookback_days=args.lookback_days,
                )
            print(json.dumps(stats, ensure_ascii=False))
            return 0

        if args.command == "aggregate":
            assets = load_ddragon_cache(settings.ddragon_cache_path)
            meta = aggregate_to_json(conn, assets, settings.output_dir)
            print(json.dumps(meta, ensure_ascii=False))
            return 0

        if args.command == "generate-guides":
            stats = generate_ai_guides(
                conn,
                output_dir=settings.output_dir,
                api_key=settings.gemini_api_key,
                model=args.model or settings.gemini_guide_model,
                vertex_project=(
                    args.vertex_project
                    if args.vertex_project is not None
                    else settings.gemini_vertex_project
                ),
                vertex_location=args.vertex_location or settings.gemini_vertex_location,
                credentials_path=settings.google_credentials_path,
                credentials_json=settings.google_credentials_json,
                patch=args.patch,
                max_guides=args.max_guides,
                max_cost_usd=args.max_cost_usd,
                min_games=args.min_games,
                refresh_days=args.refresh_days,
                champions_filter=args.champions,
                force=args.force,
                dry_run=args.dry_run,
            )
            print(json.dumps(stats, ensure_ascii=False))
            return 0

        if args.command == "cleanup":
            stats = cleanup_old_patches(conn, keep_patches=args.keep_patches)
            print(json.dumps(stats, ensure_ascii=False))
            return 0

        if args.command == "collect-matchup":
            assets = (
                load_ddragon_cache(settings.ddragon_cache_path)
                if settings.ddragon_cache_path.is_file()
                else None
            )
            champ_id = resolve_champion_id(args.champ, assets)
            opp_id = resolve_champion_id(args.opponent, assets)
            platform = (args.platform or settings.platform_region).strip().lower()
            regional = platform_to_regional(platform) if args.platform else settings.regional_routing
            out_jsonl = args.output or (
                settings.db_path.parent
                / "matchups"
                / f"{args.champ.lower()}_vs_{args.opponent.lower()}_{args.role.lower()}.jsonl"
            )
            seed_ids = (
                [s.strip() for s in args.seed_riot_ids.split(",") if s.strip()]
                if args.seed_riot_ids
                else None
            )
            tiers = tuple(t.strip().upper() for t in args.tiers.split(",") if t.strip())
            limiter = SlidingWindowRateLimiter(settings.rate_limits)
            with RiotClient(
                settings.riot_api_key,
                platform_region=platform,
                regional_routing=regional,
                rate_limiter=limiter,
            ) as client:
                stats = collect_matchup_timelines(
                    client,
                    champion_id=champ_id,
                    opponent_champion_id=opp_id,
                    role=args.role,
                    output_jsonl=out_jsonl,
                    db_conn=conn,
                    assets=assets,
                    source=args.source,
                    tiers=tiers,
                    max_matches=args.max_matches,
                    max_seconds=args.max_seconds,
                    min_mastery_points=args.min_mastery,
                    mastery_mode=args.mastery_mode,
                    seed_riot_ids=seed_ids,
                )
            if args.csv:
                records = load_matchup_jsonl(out_jsonl)
                export_matchup_csv(records, args.csv)
            stats_out = {
                **stats,
                "platform": platform,
                "regional": regional,
                "champion_id": champ_id,
                "opponent_champion_id": opp_id,
                "output_jsonl": str(out_jsonl),
                "output_csv": str(args.csv) if args.csv else None,
            }
            print(json.dumps(stats_out, ensure_ascii=False))
            return 0
    finally:
        conn.close()

    return 1


if __name__ == "__main__":
    sys.exit(main())
