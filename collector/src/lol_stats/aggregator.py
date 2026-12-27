from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from itertools import combinations
import json
from pathlib import Path
import re
import shutil
import sqlite3
from typing import Any

from .db import get_meta_kv, load_ai_guides_for_patch, parse_patch_key
from .ddragon import DDragonAssets

PATCH_DIR_RE = re.compile(r"^\d+\.\d+$")
COMP_BUCKETS: tuple[str, ...] = ("heavy_ad", "heavy_ap", "tanky", "assassin")
PREFERRED_REGION_ORDER: tuple[str, ...] = ("JP1", "KR", "EUW1", "NA1")

DAMAGE_TYPE_OVERRIDES: dict[str, str] = {
    # AP champions often flagged as AD/MIXED by DDragon
    "Amumu": "AP",
    "Aurora": "AP",
    "Azir": "AP",
    "Chogath": "AP",
    "Diana": "AP",
    "Fizz": "AP",
    "Galio": "AP",
    "Gragas": "AP",
    "Gwen": "AP",
    "Kennen": "AP",
    "Lillia": "AP",
    "Malphite": "AP",
    "Maokai": "AP",
    "Mordekaiser": "AP",
    "Rumble": "AP",
    "Seraphine": "AP",
    "Singed": "AP",
    "Sylas": "AP",
    "Teemo": "AP",
    "TwistedFate": "AP",
    "Vex": "AP",
    "Vladimir": "AP",
    "Zac": "AP",
    # AD champions often flagged as AP/MIXED by DDragon
    "Belveth": "AD",
    "Corki": "AD",
    "Ezreal": "AD",
    "Qiyana": "AD",
    "Smolder": "AD",
    # Hybrid / mixed damage threats
    "Kaisa": "MIXED",
    "Kayle": "MIXED",
    "KogMaw": "MIXED",
    "Jax": "MIXED",
    "Varus": "MIXED",
}


def _sort_regions(regions: set[str] | list[str]) -> list[str]:
    rank = {reg: idx for idx, reg in enumerate(PREFERRED_REGION_ORDER)}
    return sorted(set(regions), key=lambda r: (rank.get(r, len(PREFERRED_REGION_ORDER)), r))


def normalize_spell_pair(s1: int, s2: int) -> tuple[int, int]:
    """Place Flash (4) first if present; otherwise sort ascending."""
    if s1 == 4 and s2 != 4:
        return (4, s2)
    if s2 == 4 and s1 != 4:
        return (4, s1)
    return (min(s1, s2), max(s1, s2))


def classify_champion_profile(champ_meta: dict[str, Any]) -> dict[str, Any]:
    """Derive damage type, tankiness, and assassin flags from Data Dragon metadata."""
    tags = [str(t) for t in (champ_meta.get("tags") or [])]
    tag_set = set(tags)
    info = champ_meta.get("info") or {}
    attack = int(info.get("attack", 5))
    defense = int(info.get("defense", 5))
    magic = int(info.get("magic", 5))

    is_ad = (attack >= magic + 2) or ("Marksman" in tag_set)
    is_ap = (magic >= attack + 2) or ("Mage" in tag_set and magic > attack)
    is_tank = ("Tank" in tag_set) or (defense >= 8)
    is_assassin = "Assassin" in tag_set

    key = str(champ_meta.get("key") or "")
    if key in DAMAGE_TYPE_OVERRIDES:
        damage_type = DAMAGE_TYPE_OVERRIDES[key]
    elif is_ad and not is_ap:
        damage_type = "AD"
    elif is_ap and not is_ad:
        damage_type = "AP"
    else:
        damage_type = "MIXED"

    return {
        "tags": tags,
        "damageType": damage_type,
        "isTank": is_tank,
        "isAssassin": is_assassin,
    }


def classify_team_comp_buckets(
    enemy_champ_ids: list[int],
    assets: DDragonAssets,
) -> list[str]:
    """Classify an enemy lineup into matching anti-composition item buckets."""
    ad_count = 0
    ap_count = 0
    tank_count = 0
    assassin_count = 0

    for cid in enemy_champ_ids:
        meta = assets.champions.get(cid)
        if not meta:
            continue
        prof = classify_champion_profile(meta)
        if prof["damageType"] == "AD":
            ad_count += 1
        elif prof["damageType"] == "AP":
            ap_count += 1
        if prof["isTank"]:
            tank_count += 1
        if prof["isAssassin"]:
            assassin_count += 1

    buckets: list[str] = []
    if ad_count >= 4 or (len(enemy_champ_ids) >= 5 and ad_count >= 3 and ap_count == 0):
        buckets.append("heavy_ad")
    if ap_count >= 3:
        buckets.append("heavy_ap")
    if tank_count >= 2:
        buckets.append("tanky")
    if assassin_count >= 2:
        buckets.append("assassin")
    return buckets


# Tier-list tuning (lolalytics-style).
# Minimum role pick rate (% of matches) for a champion/role to receive a real tier.
TIER_MIN_PICK_RATE = 0.5
# Pseudo-games of the role-average win rate blended into each champion's record
# (Bayesian shrinkage) so tiny samples cannot produce extreme win rates.
TIER_PRIOR_GAMES = 200
# Absolute score thresholds (≈ win-rate points above the role average).
TIER_THRESHOLDS: tuple[tuple[float, str], ...] = (
    (2.5, "S+"),
    (1.5, "S"),
    (0.5, "A"),
    (-0.5, "B"),
    (-1.5, "C"),
)
LOW_SAMPLE_TIER = "?"


def _compute_tier_map(
    entries: list[dict[str, Any]],
    total_matches: int,
) -> dict[tuple[int, str], str]:
    """Assign tiers from shrunk win rate, role pick rate and role-attributed ban rate.

    - Win rate is shrunk toward the role average with ``TIER_PRIOR_GAMES`` pseudo-games.
    - Ban rate is champion-wide, so it is attributed to each role by that role's play share.
    - Champion/roles below the sample thresholds get ``LOW_SAMPLE_TIER`` instead of a tier.
    """
    small_dataset = total_matches < 50
    min_games = 1 if small_dataset else min(30, max(5, int(total_matches * 0.005)))
    min_pick_rate = 0.0 if small_dataset else TIER_MIN_PICK_RATE

    role_games: dict[str, int] = defaultdict(int)
    role_wins: dict[str, int] = defaultdict(int)
    champ_games: dict[int, int] = defaultdict(int)
    for e in entries:
        role_games[e["role"]] += e["games"]
        role_wins[e["role"]] += e.get("wins", round(e["games"] * e["winRate"] / 100.0))
        champ_games[e["championId"]] += e["games"]

    tier_map: dict[tuple[int, str], str] = {}
    for e in entries:
        key = (e["championId"], e["role"])
        games = e["games"]
        if games < min_games or e["pickRate"] < min_pick_rate:
            tier_map[key] = LOW_SAMPLE_TIER
            continue

        role_avg = role_wins[e["role"]] / role_games[e["role"]] if role_games[e["role"]] else 0.5
        wins = e.get("wins", games * e["winRate"] / 100.0)
        shrunk_wr = (wins + TIER_PRIOR_GAMES * role_avg) / (games + TIER_PRIOR_GAMES) * 100.0
        role_share = games / champ_games[e["championId"]] if champ_games[e["championId"]] else 0.0
        role_ban_rate = e["banRate"] * role_share

        score = (shrunk_wr - role_avg * 100.0) + e["pickRate"] * 0.1 + role_ban_rate * 0.05

        tier = "D"
        for threshold, label in TIER_THRESHOLDS:
            if score >= threshold:
                tier = label
                break
        tier_map[key] = tier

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


# Max options kept per category for each lane-opponent build breakdown.
MATCHUP_BUILD_LIMITS: dict[str, int] = {"r": 6, "s": 4, "b": 4, "i": 10, "c": 6}


def _bump(bucket: dict[Any, list[int]], option: Any, win: int) -> None:
    entry = bucket[option]
    entry[0] += 1
    entry[1] += win


def _compact_options(counts: dict[Any, list[int]], limit: int) -> list[list[int]]:
    """Encode option counts as compact `[*key, games, wins]` rows sorted by games desc.

    Matchup-level breakdowns are embedded for every lane opponent, so the compact
    tuple form keeps per-champion JSON files small.
    """
    rows: list[list[int]] = []
    for option, (games, wins) in counts.items():
        key_part = list(option) if isinstance(option, tuple) else [option]
        rows.append([*(int(k) for k in key_part), int(games), int(wins)])
    rows.sort(key=lambda row: (row[-2], row[-1]), reverse=True)
    return rows[:limit]


def _aggregate_scope(
    conn: sqlite3.Connection,
    assets: DDragonAssets,
    *,
    patch: str,
    platform_region: str | None,
    region_label: str,
    total_matches: int,
    scope_dir: Path,
) -> None:
    """Aggregate one (patch, optional platform_region) scope into static JSON files."""
    champs_dir = scope_dir / "champions"
    champs_dir.mkdir(parents=True, exist_ok=True)

    where_sql = "WHERE m.patch = ?" if platform_region is None else "WHERE m.patch = ? AND m.platform_region = ?"
    params: tuple[Any, ...] = (patch,) if platform_region is None else (patch, platform_region)

    ban_rows = conn.execute(
        f"""
        SELECT mb.champion_id AS champion_id, COUNT(DISTINCT mb.match_id) AS ban_matches
        FROM match_bans mb
        JOIN matches m ON m.match_id = mb.match_id
        {where_sql}
        GROUP BY mb.champion_id
        """,
        params,
    ).fetchall()
    ban_counts = {int(r["champion_id"]): int(r["ban_matches"]) for r in ban_rows}

    participant_rows = conn.execute(
        f"""
        SELECT
            mp.match_id, mp.team_id,
            mp.champion_id, mp.role, mp.opponent_champion_id,
            mp.win, mp.kills, mp.deaths, mp.assists,
            mp.item0, mp.item1, mp.item2, mp.item3, mp.item4, mp.item5,
            mp.summoner1_id, mp.summoner2_id,
            mp.keystone_id, mp.primary_style_id, mp.sub_style_id
        FROM match_participants mp
        JOIN matches m ON m.match_id = mp.match_id
        {where_sql}
        """,
        params,
    ).fetchall()

    matches_by_id: dict[str, dict[int, list[sqlite3.Row]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for r in participant_rows:
        matches_by_id[str(r["match_id"])][int(r["team_id"])].append(r)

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
    # Per lane-opponent build accumulators: (champ, role) -> opponent -> category -> option -> [games, wins]
    matchup_build_stats: dict[tuple[int, str], dict[int, dict[str, dict[Any, list[int]]]]] = (
        defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: defaultdict(lambda: [0, 0]))))
    )

    # Team-context accumulators
    duo_stats: dict[tuple[int, int], list[int]] = defaultdict(lambda: [0, 0])
    vs_enemy_stats: dict[tuple[int, str], dict[int, list[int]]] = defaultdict(
        lambda: defaultdict(lambda: [0, 0])
    )
    with_ally_stats: dict[tuple[int, str], dict[int, list[int]]] = defaultdict(
        lambda: defaultdict(lambda: [0, 0])
    )
    comp_totals: dict[tuple[int, str], dict[str, list[int]]] = defaultdict(
        lambda: defaultdict(lambda: [0, 0])
    )
    comp_boot_stats: dict[tuple[int, str], dict[str, dict[int, list[int]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(lambda: [0, 0]))
    )
    comp_item_stats: dict[tuple[int, str], dict[str, dict[int, list[int]]]] = defaultdict(
        lambda: defaultdict(lambda: defaultdict(lambda: [0, 0]))
    )

    for teams in matches_by_id.values():
        for team_id, team_rows in teams.items():
            enemy_team_id = 200 if team_id == 100 else 100
            enemy_rows = teams.get(enemy_team_id, [])
            enemy_champ_ids = [int(er["champion_id"]) for er in enemy_rows]
            team_champ_ids = [int(tr["champion_id"]) for tr in team_rows]
            active_comp_buckets = classify_team_comp_buckets(enemy_champ_ids, assets)

            # Bot lane duo (BOTTOM + UTILITY on same team)
            adc_row = next((tr for tr in team_rows if str(tr["role"]) == "BOTTOM"), None)
            sup_row = next((tr for tr in team_rows if str(tr["role"]) == "UTILITY"), None)
            if adc_row is not None and sup_row is not None:
                duo_key = (int(adc_row["champion_id"]), int(sup_row["champion_id"]))
                ds = duo_stats[duo_key]
                ds[0] += 1
                ds[1] += int(adc_row["win"])

            for r in team_rows:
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

                    mb = matchup_build_stats[key][int(opp_id)]
                    if rune_key[0] > 0:
                        _bump(mb["r"], rune_key, win)
                    if s1 > 0 and s2 > 0:
                        _bump(mb["s"], normalize_spell_pair(s1, s2), win)
                    for boot_id in boots_found:
                        _bump(mb["b"], boot_id, win)
                    for item_id in completed_found:
                        _bump(mb["i"], item_id, win)
                    if len(completed_found) >= 2:
                        for pair in combinations(completed_found, 2):
                            _bump(mb["c"], pair, win)

                for enemy_cid in enemy_champ_ids:
                    if enemy_cid > 0:
                        ves = vs_enemy_stats[key][enemy_cid]
                        ves[0] += 1
                        ves[1] += win

                for ally_cid in team_champ_ids:
                    if ally_cid > 0 and ally_cid != champ_id:
                        was = with_ally_stats[key][ally_cid]
                        was[0] += 1
                        was[1] += win

                for bucket in active_comp_buckets:
                    ct = comp_totals[key][bucket]
                    ct[0] += 1
                    ct[1] += win
                    for boot_id in boots_found:
                        cbs = comp_boot_stats[key][bucket][boot_id]
                        cbs[0] += 1
                        cbs[1] += win
                    for item_id in completed_found:
                        cis = comp_item_stats[key][bucket][item_id]
                        cis[0] += 1
                        cis[1] += win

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
        "region": region_label,
        "totalMatches": total_matches,
        "rows": summary_rows,
    }
    (scope_dir / "summary.json").write_text(
        json.dumps(summary_payload, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )

    # Bot lane duo synergy table & per-champion partner lookup
    adc_wr_map = {
        cid: (wins / games if games > 0 else 0.5)
        for (cid, role), (games, wins, _, _, _) in role_totals.items()
        if role == "BOTTOM"
    }
    sup_wr_map = {
        cid: (wins / games if games > 0 else 0.5)
        for (cid, role), (games, wins, _, _, _) in role_totals.items()
        if role == "UTILITY"
    }

    bot_duo_rows: list[dict[str, Any]] = []
    synergies_by_adc: dict[int, list[dict[str, Any]]] = defaultdict(list)
    synergies_by_sup: dict[int, list[dict[str, Any]]] = defaultdict(list)

    for (adc_id, sup_id), (games, wins) in duo_stats.items():
        adc_wr = adc_wr_map.get(adc_id, 0.5)
        sup_wr = sup_wr_map.get(sup_id, 0.5)
        exp_wr = min(0.85, max(0.15, adc_wr + sup_wr - 0.5))
        smoothed_wr = (wins + 6.0 * exp_wr) / (games + 6.0)
        synergy_delta = round((smoothed_wr - exp_wr) * 100.0, 2)
        win_rate = _format_rate(wins, games)
        pick_rate = _format_rate(games, total_matches)

        bot_duo_rows.append(
            {
                "adcId": adc_id,
                "supId": sup_id,
                "games": games,
                "wins": wins,
                "winRate": win_rate,
                "pickRate": pick_rate,
                "smoothedWinRate": round(smoothed_wr * 100.0, 2),
                "synergyDelta": synergy_delta,
            }
        )

        adc_total = role_totals.get((adc_id, "BOTTOM"), [0])[0]
        sup_total = role_totals.get((sup_id, "UTILITY"), [0])[0]

        synergies_by_adc[adc_id].append(
            {
                "partnerId": sup_id,
                "games": games,
                "wins": wins,
                "winRate": win_rate,
                "pickRate": _format_rate(games, adc_total),
                "synergyDelta": synergy_delta,
            }
        )
        synergies_by_sup[sup_id].append(
            {
                "partnerId": adc_id,
                "games": games,
                "wins": wins,
                "winRate": win_rate,
                "pickRate": _format_rate(games, sup_total),
                "synergyDelta": synergy_delta,
            }
        )

    bot_duo_rows.sort(
        key=lambda x: (x["smoothedWinRate"], x["games"]),
        reverse=True,
    )
    (scope_dir / "bot_duos.json").write_text(
        json.dumps(
            {
                "patch": patch,
                "region": region_label,
                "totalMatches": total_matches,
                "duos": bot_duo_rows,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )

    # Draft counter & ally synergy matrix
    min_pair_games = 1 if total_matches < 500 else 2
    draft_entries: list[dict[str, Any]] = []
    for (champ_id, role), (games, wins, _, _, _) in role_totals.items():
        key = (champ_id, role)
        vs_lane_list = [
            [opp_id, g, w]
            for opp_id, (g, w) in matchup_stats[key].items()
            if g >= min_pair_games
        ]
        vs_enemy_list = [
            [enemy_id, g, w]
            for enemy_id, (g, w) in vs_enemy_stats[key].items()
            if g >= min_pair_games
        ]
        with_ally_list = [
            [ally_id, g, w]
            for ally_id, (g, w) in with_ally_stats[key].items()
            if g >= min_pair_games
        ]
        draft_entries.append(
            {
                "championId": champ_id,
                "role": role,
                "games": games,
                "wins": wins,
                "winRate": _format_rate(wins, games),
                "pickRate": _format_rate(games, total_matches),
                "tier": tier_map[key],
                "vsLane": vs_lane_list,
                "vsEnemy": vs_enemy_list,
                "withAlly": with_ally_list,
            }
        )

    (scope_dir / "draft_matrix.json").write_text(
        json.dumps(
            {
                "patch": patch,
                "region": region_label,
                "totalMatches": total_matches,
                "entries": draft_entries,
            },
            ensure_ascii=False,
            separators=(",", ":"),
        ),
        encoding="utf-8",
    )

    # Group roles by champion for detail files
    cached_guides_raw = load_ai_guides_for_patch(conn, patch)
    cached_guides: dict[tuple[int, str], dict[str, Any]] = {}
    for g_key, g_row in cached_guides_raw.items():
        try:
            parsed_guide = json.loads(str(g_row["guide_json"]))
        except (ValueError, TypeError):
            continue
        if isinstance(parsed_guide, dict):
            cached_guides[g_key] = parsed_guide

    roles_by_champ: dict[int, list[str]] = defaultdict(list)
    for champ_id, role in role_totals:
        roles_by_champ[champ_id].append(role)

    current_champ_stems = {str(cid) for cid in roles_by_champ}
    for existing_file in champs_dir.glob("*.json"):
        if existing_file.stem not in current_champ_stems:
            existing_file.unlink()

    for champ_id, roles in roles_by_champ.items():
        roles.sort(key=lambda rl: role_totals[(champ_id, rl)][0], reverse=True)
        default_role = roles[0]
        ban_rate = _format_rate(ban_counts.get(champ_id, 0), total_matches)

        roles_payload: dict[str, Any] = {}
        for role in roles:
            key = (champ_id, role)
            games, wins, kills, deaths, assists = role_totals[key]
            min_matchup_games = 1 if total_matches < 200 else (3 if total_matches < 10000 else 5)
            base_wr = (wins + 10.0 * 0.5) / (games + 10.0)

            matchups_raw = _build_option_list(
                matchup_stats[key],
                games,
                limit=60,
                min_games=min_matchup_games,
                key_formatter=lambda opp_id: {"opponentChampionId": opp_id},
            )
            for m in matchups_raw:
                m["smoothedWinRate"] = round(
                    ((m["wins"] + 10.0 * base_wr) / (m["games"] + 10.0)) * 100.0,
                    2,
                )

            matchup_builds_payload: dict[str, Any] = {}
            for m in matchups_raw:
                opp_id = m["opponentChampionId"]
                cats = matchup_build_stats[key].get(opp_id)
                if not cats:
                    continue
                matchup_builds_payload[str(opp_id)] = {
                    "g": m["games"],
                    "w": m["wins"],
                    "r": _compact_options(cats.get("r", {}), MATCHUP_BUILD_LIMITS["r"]),
                    "s": _compact_options(cats.get("s", {}), MATCHUP_BUILD_LIMITS["s"]),
                    "b": _compact_options(cats.get("b", {}), MATCHUP_BUILD_LIMITS["b"]),
                    "i": _compact_options(cats.get("i", {}), MATCHUP_BUILD_LIMITS["i"]),
                    "c": _compact_options(cats.get("c", {}), MATCHUP_BUILD_LIMITS["c"]),
                }

            vs_comp_payload: dict[str, Any] = {}
            for bucket in COMP_BUCKETS:
                c_games, c_wins = comp_totals[key].get(bucket, (0, 0))
                if c_games < 1:
                    continue
                vs_comp_payload[bucket] = {
                    "games": c_games,
                    "wins": c_wins,
                    "winRate": _format_rate(c_wins, c_games),
                    "boots": _build_option_list(
                        comp_boot_stats[key][bucket],
                        c_games,
                        limit=4,
                        key_formatter=lambda k: {"itemId": k},
                    ),
                    "items": _build_option_list(
                        comp_item_stats[key][bucket],
                        c_games,
                        limit=8,
                        key_formatter=lambda k: {"itemId": k},
                    ),
                }

            role_entry: dict[str, Any] = {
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
                "matchupBuilds": matchup_builds_payload,
                "vsCompBuilds": vs_comp_payload,
            }

            if role == "BOTTOM":
                partners = sorted(
                    synergies_by_adc.get(champ_id, []),
                    key=lambda x: (x["synergyDelta"], x["games"]),
                    reverse=True,
                )
                role_entry["synergies"] = partners[:10]
            elif role == "UTILITY":
                partners = sorted(
                    synergies_by_sup.get(champ_id, []),
                    key=lambda x: (x["synergyDelta"], x["games"]),
                    reverse=True,
                )
                role_entry["synergies"] = partners[:10]

            if key in cached_guides:
                role_entry["aiGuide"] = cached_guides[key]

            roles_payload[role] = role_entry

        champ_detail = {
            "championId": champ_id,
            "patch": patch,
            "region": region_label,
            "banRate": ban_rate,
            "defaultRole": default_role,
            "roles": roles_payload,
        }
        (champs_dir / f"{champ_id}.json").write_text(
            json.dumps(champ_detail, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )


def aggregate_to_json(
    conn: sqlite3.Connection,
    assets: DDragonAssets,
    output_dir: Path,
) -> dict[str, Any]:
    """Aggregate SQLite match tables into compact two-tier static JSON files."""
    output_dir.mkdir(parents=True, exist_ok=True)

    count_rows = conn.execute(
        "SELECT patch, platform_region, COUNT(*) AS cnt FROM matches GROUP BY patch, platform_region"
    ).fetchall()
    total_by_patch: dict[str, int] = defaultdict(int)
    by_patch_region: dict[str, dict[str, int]] = defaultdict(dict)
    all_present_regions: set[str] = set()

    for r in count_rows:
        patch = str(r["patch"])
        reg = str(r["platform_region"] or "JP1").upper()
        cnt = int(r["cnt"])
        total_by_patch[patch] += cnt
        by_patch_region[patch][reg] = cnt
        all_present_regions.add(reg)

    patches_sorted = sorted(
        total_by_patch.keys(),
        key=parse_patch_key,
        reverse=True,
    )
    present_regions = _sort_regions(all_present_regions)
    multi_region = len(present_regions) > 1
    meta_region = "ALL" if multi_region else (present_regions[0] if present_regions else "JP1")
    meta_regions = ["ALL", *present_regions] if multi_region else (present_regions or ["JP1"])

    # Remove stale patch folders no longer present in DB
    active_patches = set(patches_sorted)
    for child in output_dir.iterdir():
        if child.is_dir() and PATCH_DIR_RE.match(child.name) and child.name not in active_patches:
            shutil.rmtree(child)

    is_sample_data = get_meta_kv(conn, "is_sample_data", "0") == "1"

    enriched_champions: dict[str, dict[str, Any]] = {}
    for cid, meta in assets.champions.items():
        prof = classify_champion_profile(meta)
        enriched_champions[str(cid)] = {
            "key": meta["key"],
            "name": meta["name"],
            "title": meta.get("title", ""),
            "image": meta["image"],
            "tags": prof["tags"],
            "damageType": prof["damageType"],
            "isTank": prof["isTank"],
            "isAssassin": prof["isAssassin"],
        }

    assets_payload = {
        "version": assets.version,
        "champions": enriched_champions,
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

    total_matches_by_patch_and_region: dict[str, dict[str, int]] = {}

    for patch in patches_sorted:
        patch_total = total_by_patch[patch]
        patch_dir = output_dir / patch
        _aggregate_scope(
            conn,
            assets,
            patch=patch,
            platform_region=None,
            region_label=meta_region,
            total_matches=patch_total,
            scope_dir=patch_dir,
        )

        patch_region_counts = by_patch_region[patch]
        patch_regions_sorted = _sort_regions(list(patch_region_counts.keys()))
        regions_dir = patch_dir / "regions"
        regions_dir.mkdir(parents=True, exist_ok=True)
        active_region_set = set(patch_regions_sorted)
        for existing_reg_dir in regions_dir.iterdir():
            if existing_reg_dir.is_dir() and existing_reg_dir.name not in active_region_set:
                shutil.rmtree(existing_reg_dir)

        region_map: dict[str, int] = {"ALL": patch_total}
        for reg in patch_regions_sorted:
            reg_total = patch_region_counts[reg]
            region_map[reg] = reg_total
            _aggregate_scope(
                conn,
                assets,
                patch=patch,
                platform_region=reg,
                region_label=reg,
                total_matches=reg_total,
                scope_dir=regions_dir / reg,
            )
        total_matches_by_patch_and_region[patch] = region_map

    meta_payload = {
        "generatedAt": datetime.now(timezone.utc).isoformat(),
        "latestPatch": patches_sorted[0] if patches_sorted else None,
        "patches": patches_sorted,
        "totalMatchesByPatch": dict(total_by_patch),
        "totalMatchesByPatchAndRegion": total_matches_by_patch_and_region,
        "ddragonVersion": assets.version,
        "region": meta_region,
        "regions": meta_regions,
        "tierFilter": "EMERALD+",
        "isSampleData": is_sample_data,
    }
    (output_dir / "meta.json").write_text(
        json.dumps(meta_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return meta_payload
