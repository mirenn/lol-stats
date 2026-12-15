from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path
import sys

from .aggregator import aggregate_to_json
from .collector import run_collect
from .config import load_settings
from .db import cleanup_old_patches, connect_db, init_db
from .ddragon import fetch_ddragon_assets, load_ddragon_cache
from .mock_seed import seed_mock_matches
from .r2_sync import pull_db_from_r2, push_db_to_r2
from .rate_limiter import SlidingWindowRateLimiter
from .riot_client import RiotClient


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

    p_col = sub.add_parser("collect", help="Collect JP1 Emerald+ matches from Riot API")
    p_col.add_argument("--max-seconds", type=int, default=900)
    p_col.add_argument("--max-matches", type=int, default=1000)
    p_col.add_argument("--seed-refresh-hours", type=int, default=24)
    p_col.add_argument("--max-pages-per-division", type=int, default=3)

    p_agg = sub.add_parser("aggregate", help="Aggregate SQLite DB into static JSON files")
    p_agg.add_argument("--output", type=Path, default=None, help="Output directory")

    p_cln = sub.add_parser("cleanup", help="Prune matches older than recent patches")
    p_cln.add_argument("--keep-patches", type=int, default=2)

    sub.add_parser("r2-pull", help="Download compressed SQLite snapshot from Cloudflare R2")
    sub.add_parser("r2-push", help="Upload WAL-safe compressed SQLite snapshot to Cloudflare R2")
    sub.add_parser("mcp", help="Run the LoL Stats JP MCP server over stdio")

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
            limiter = SlidingWindowRateLimiter(settings.rate_limits)
            with RiotClient(
                settings.riot_api_key,
                platform_region=settings.platform_region,
                regional_routing=settings.regional_routing,
                rate_limiter=limiter,
            ) as client:
                stats = run_collect(
                    conn,
                    client,
                    max_seconds=args.max_seconds,
                    max_matches=args.max_matches,
                    seed_refresh_hours=args.seed_refresh_hours,
                    max_pages_per_division=args.max_pages_per_division,
                )
            print(json.dumps(stats, ensure_ascii=False))
            return 0

        if args.command == "aggregate":
            assets = load_ddragon_cache(settings.ddragon_cache_path)
            meta = aggregate_to_json(conn, assets, settings.output_dir)
            print(json.dumps(meta, ensure_ascii=False))
            return 0

        if args.command == "cleanup":
            stats = cleanup_old_patches(conn, keep_patches=args.keep_patches)
            print(json.dumps(stats, ensure_ascii=False))
            return 0
    finally:
        conn.close()

    return 1


if __name__ == "__main__":
    sys.exit(main())
