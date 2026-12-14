from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
from itertools import combinations
import json
from pathlib import Path
import re
import shutil
import sqlite3
from typing import Any

from .db import get_meta_kv, parse_patch_key
from .ddragon import DDragonAssets

PATCH_DIR_RE = re.compile(r"^\d+\.\d+$")


def normalize_spell_pair(s1: int, s2: int) -> tuple[int, int]:
    """Place Flash (4) first if present; otherwise sort ascending."""
    if s1 == 4 and s2 != 4:
        return (4, s2)
    if s2 == 4 and s1 != 4:
        return (4, s1)
    return (min(s1, s2), max(s1, s2))


def _compute_tier_map(
    entries: list[dict[str, Any]],
    total_matches: int,
) -> dict[tuple[int, str], str]:
    min_games = 1 if total_matches < 50 else min(30, max(5, int(total_matches * 0.005)))
    eligible = [e for e in entries if e["games"] >= min_games]
    if not eligible:
        eligible = list(entries)

    scored: list[tuple[float, tuple[int, str]]] = []
    for e in eligible:
        score = (e["winRate"] - 50.0) * 1.4 + (e["pickRate"] * 0.45) + (e["banRate"] * 0.2)
        scored.append((score, (e["championId"], e["role"])))

    scored.sort(key=lambda item: item[0], reverse=True)
    n = len(scored)
    tier_map: dict[tuple[int, str], str] = {}

    for idx, (_, key) in enumerate(scored):
        pct = idx / max(n, 1)
        if pct < 0.08:
            tier = "S+"
        elif pct < 0.25:
            tier = "S"
        elif pct < 0.50:
            tier = "A"
        elif pct < 0.75:
            tier = "B"
        elif pct < 0.90:
            tier = "C"
        else:
            tier = "D"
        tier_map[key] = tier

    for e in entries:
        key = (e["championId"], e["role"])
        if key not in tier_map:
            tier_map[key] = "C"

    return tier_map


def _format_rate(wins: int, games: int) -> float:
    return round((wins / games) * 100.0, 2) if games > 0 else 0.0


def _build_option_list(
    counts: dict[Any, list[int]],
    total_role_games: int,
    *,
    limit: int,
    min_games: int = 1,
    key_formatter: Any,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for key, (games, wins) in counts.items():
        if games < min_games:
            continue
        payload = key_formatter(key)
        payload["games"] = games
        payload["wins"] = wins
        payload["winRate"] = _format_rate(wins, games)
        payload["pickRate"] = _format_rate(games, total_role_games)
        items.append(payload)

    items.sort(key=lambda x: (x["games"], x["winRate"]), reverse=True)
    return items[:limit]


def aggregate_to_json(
    conn: sqlite3.Connection,
    assets: DDragonAssets,
    output_dir: Path,
) -> dict[str, Any]:
    """Aggregate SQLite match tables into compact two-tier static JSON files."""
    output_dir.mkdir(parents=True, exist_ok=True)

    patch_rows = conn.execute(
        "SELECT patch, COUNT(*) AS cnt FROM matches GROUP BY patch"
    ).fetchall()
    patches_sorted = sorted(
        (r["patch"] for r in patch_rows),
        key=parse_patch_key,
        reverse=True,
    )
    total_by_patch = {r["patch"]: int(r["cnt"]) for r in patch_rows}

    # Remove stale patch folders no longer present in DB
    active_patches = set(patches_sorted)
    for child in output_dir.iterdir():
        if child.is_dir() and PATCH_DIR_RE.match(child.name) and child.name not in active_patches:
            shutil.rmtree(child)

    is_sample_data = get_meta_kv(conn, "is_sample_data", "0") == "1"

    assets_payload = {
        "version": assets.version,
        "champions": {str(k): v for k, v in assets.champions.items()},
        "items": {
            str(k): {
                "name": v["name"],
                "isBoots": bool(v["isBoots"]),
                "isCompleted": bool(v["isCompleted"]),
            }
            for k, v in assets.items.items()
            if v.get("isBoots") or v.get("isCompleted")
        },
        "runes": {str(k): v for k, v in assets.runes.items()},
        "runeTrees": {str(k): v for k, v in assets.rune_trees.items()},
        "spells": {str(k): v for k, v in assets.spells.items()},
    }
    (output_dir / "assets.json").write_text(
        json.dumps(assets_payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    for patch in patches_sorted:
        total_matches = total_by_patch[patch]
        patch_dir = output_dir / patch
        champs_dir = patch_dir / "champions"
        champs_dir.mkdir(parents=True, exist_ok=True)

        ban_rows = conn.execute(
            """
            SELECT mb.champion_id AS champion_id, COUNT(DISTINCT mb.match_id) AS ban_matches
            FROM match_bans mb
            JOIN matches m ON m.match_id = mb.match_id
            WHERE m.patch = ?
            GROUP BY mb.champion_id
            """,
            (patch,),
        ).fetchall()
        ban_counts = {int(r["champion_id"]): int(r["ban_matches"]) for r in ban_rows}

        participant_rows = conn.execute(
            """
            SELECT
                mp.champion_id, mp.role, mp.opponent_champion_id,
                mp.win, mp.kills, mp.deaths, mp.assists,
                mp.item0, mp.item1, mp.item2, mp.item3, mp.item4, mp.item5,
                mp.summoner1_id, mp.summoner2_id,
                mp.keystone_id, mp.primary_style_id, mp.sub_style_id
            FROM match_participants mp
            JOIN matches m ON m.match_id = mp.match_id
            WHERE m.patch = ?
            """,
            (patch,),
        ).fetchall()

        # Accumulators keyed by (champion_id, role)
        role_totals: dict[tuple[int, str], list[int]] = defaultdict(lambda: [0, 0, 0, 0, 0])
        rune_stats: dict[tuple[int, str], dict[tuple[int, int, int], list[int]]] = defaultdict(
            lambda: defaultdict(lambda: [0, 0])
        )
        spell_stats: dict[tuple[int, str], dict[tuple[int, int], list[int]]] = defaultdict(
            lambda: defaultdict(lambda: [0, 0])
        )
        boot_stats: dict[tuple[int, str], dict[int, list[int]]] = defaultdict(
            lambda: defaultdict(lambda: [0, 0])
        )
        core_stats: dict[tuple[int, str], dict[tuple[int, int], list[int]]] = defaultdict(
            lambda: defaultdict(lambda: [0, 0])
        )
        item_stats: dict[tuple[int, str], dict[int, list[int]]] = defaultdict(
            lambda: defaultdict(lambda: [0, 0])
        )
        matchup_stats: dict[tuple[int, str], dict[int, list[int]]] = defaultdict(
            lambda: defaultdict(lambda: [0, 0])
        )

        for r in participant_rows:
            champ_id = int(r["champion_id"])
            role = str(r["role"])
            win = int(r["win"])
            key = (champ_id, role)

            tot = role_totals[key]
            tot[0] += 1
            tot[1] += win
            tot[2] += int(r["kills"])
            tot[3] += int(r["deaths"])
            tot[4] += int(r["assists"])

            rune_key = (
                int(r["keystone_id"]),
                int(r["primary_style_id"]),
                int(r["sub_style_id"]),
            )
            if rune_key[0] > 0:
                rs = rune_stats[key][rune_key]
                rs[0] += 1
                rs[1] += win

            s1, s2 = int(r["summoner1_id"]), int(r["summoner2_id"])
            if s1 > 0 and s2 > 0:
                sp = spell_stats[key][normalize_spell_pair(s1, s2)]
                sp[0] += 1
                sp[1] += win

            raw_items = [
                int(r["item0"]),
                int(r["item1"]),
                int(r["item2"]),
                int(r["item3"]),
                int(r["item4"]),
                int(r["item5"]),
            ]
            resolved_unique: set[int] = set()
            for item_id in raw_items:
                if item_id <= 0:
                    continue
                canonical = assets.item_aliases.get(item_id, item_id)
                resolved_unique.add(canonical)

            boots_found: list[int] = []
            completed_found: list[int] = []
            for item_id in sorted(resolved_unique):
                meta = assets.items.get(item_id)
                if not meta:
                    continue
                if meta.get("isBoots"):
                    boots_found.append(item_id)
                elif meta.get("isCompleted"):
                    completed_found.append(item_id)

            for boot_id in boots_found:
                bs = boot_stats[key][boot_id]
                bs[0] += 1
                bs[1] += win

            for item_id in completed_found:
                ist = item_stats[key][item_id]
                ist[0] += 1
                ist[1] += win

            if len(completed_found) >= 2:
                for pair in combinations(completed_found, 2):
                    cs = core_stats[key][pair]
                    cs[0] += 1
                    cs[1] += win

            opp_id = r["opponent_champion_id"]
            if opp_id is not None and int(opp_id) > 0:
                ms = matchup_stats[key][int(opp_id)]
                ms[0] += 1
                ms[1] += win

        summary_rows: list[dict[str, Any]] = []
        for (champ_id, role), (games, wins, _, _, _) in role_totals.items():
            ban_matches = ban_counts.get(champ_id, 0)
            summary_rows.append(
                {
                    "championId": champ_id,
                    "role": role,
                    "games": games,
                    "wins": wins,
                    "winRate": _format_rate(wins, games),
                    "pickRate": _format_rate(games, total_matches),
                    "banRate": _format_rate(ban_matches, total_matches),
                }
            )

        tier_map = _compute_tier_map(summary_rows, total_matches)
        for row in summary_rows:
            row["tier"] = tier_map[(row["championId"], row["role"])]

        summary_rows.sort(
            key=lambda x: (x["winRate"], x["games"]),
            reverse=True,
        )

        summary_payload = {
            "patch": patch,
            "totalMatches": total_matches,
            "rows": summary_rows,
        }
        (patch_dir / "summary.json").write_text(
            json.dumps(summary_payload, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )

        # Group roles by champion for detail files
        roles_by_champ: dict[int, list[str]] = defaultdict(list)
        for champ_id, role in role_totals:
            roles_by_champ[champ_id].append(role)

        for champ_id, roles in roles_by_champ.items():
            roles.sort(key=lambda rl: role_totals[(champ_id, rl)][0], reverse=True)
            default_role = roles[0]
            ban_rate = _format_rate(ban_counts.get(champ_id, 0), total_matches)

            roles_payload: dict[str, Any] = {}
            for role in roles:
                key = (champ_id, role)
                games, wins, kills, deaths, assists = role_totals[key]
                min_matchup_games = 1 if total_matches < 200 else 3

                matchups_raw = _build_option_list(
                    matchup_stats[key],
                    games,
                    limit=60,
                    min_games=min_matchup_games,
                    key_formatter=lambda opp_id: {"opponentChampionId": opp_id},
                )

                roles_payload[role] = {
                    "games": games,
                    "wins": wins,
                    "winRate": _format_rate(wins, games),
                    "pickRate": _format_rate(games, total_matches),
                    "tier": tier_map[key],
                    "kda": {
                        "kills": round(kills / games, 2),
                        "deaths": round(deaths / games, 2),
                        "assists": round(assists / games, 2),
                    },
                    "runes": _build_option_list(
                        rune_stats[key],
                        games,
                        limit=6,
                        key_formatter=lambda k: {
                            "keystoneId": k[0],
                            "primaryStyleId": k[1],
                            "subStyleId": k[2],
                        },
                    ),
                    "spells": _build_option_list(
                        spell_stats[key],
                        games,
                        limit=4,
                        key_formatter=lambda k: {"spellIds": [k[0], k[1]]},
                    ),
                    "boots": _build_option_list(
                        boot_stats[key],
                        games,
                        limit=5,
                        key_formatter=lambda k: {"itemId": k},
                    ),
                    "coreBuilds": _build_option_list(
                        core_stats[key],
                        games,
                        limit=8,
                        key_formatter=lambda k: {"itemIds": [k[0], k[1]]},
                    ),
                    "items": _build_option_list(
                        item_stats[key],
                        games,
                        limit=12,
                        key_formatter=lambda k: {"itemId": k},
                    ),
                    "matchups": matchups_raw,
                }

            champ_detail = {
                "championId": champ_id,
                "patch": patch,
                "banRate": ban_rate,
                "defaultRole": default_role,
                "roles": roles_payload,
            }
            (champs_dir / f"{champ_id}.json").write_text(
                json.dumps(champ_detail, ensure_ascii=False, separators=(",", ":")),
                encoding="utf-8",
            )

    meta_payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "latestPatch": patches_sorted[0] if patches_sorted else None,
        "patches": patches_sorted,
        "totalMatchesByPatch": total_by_patch,
        "ddragonVersion": assets.version,
        "region": "JP1",
        "tierFilter": "EMERALD+",
        "isSampleData": is_sample_data,
    }
    (output_dir / "meta.json").write_text(
        json.dumps(meta_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return meta_payload
