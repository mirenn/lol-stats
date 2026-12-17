from __future__ import annotations

import random
import sqlite3
import time

from .config import RANKED_SOLO_QUEUE_ID, TARGET_TIERS, VALID_ROLES
from .db import set_meta_kv
from .ddragon import DDragonAssets

# Well-known role bias for recognizable champions so mock preview matches feel realistic
ROLE_HINTS: dict[str, list[str]] = {
    "Aatrox": ["TOP"],
    "Camille": ["TOP"],
    "Darius": ["TOP"],
    "Fiora": ["TOP"],
    "Garen": ["TOP"],
    "Jax": ["TOP", "JUNGLE"],
    "KSante": ["TOP"],
    "Mordekaiser": ["TOP"],
    "Sett": ["TOP"],
    "Ambessa": ["TOP", "JUNGLE"],
    "LeeSin": ["JUNGLE"],
    "Viego": ["JUNGLE"],
    "Graves": ["JUNGLE"],
    "KhaZix": ["JUNGLE"],
    "Lillia": ["JUNGLE"],
    "Nidalee": ["JUNGLE"],
    "Vi": ["JUNGLE"],
    "XinZhao": ["JUNGLE"],
    "Ahri": ["MIDDLE"],
    "Akali": ["MIDDLE", "TOP"],
    "Azir": ["MIDDLE"],
    "Hwei": ["MIDDLE", "UTILITY"],
    "Lux": ["UTILITY", "MIDDLE"],
    "Orianna": ["MIDDLE"],
    "Syndra": ["MIDDLE"],
    "Sylas": ["MIDDLE", "TOP"],
    "Yasuo": ["MIDDLE", "TOP"],
    "Yone": ["MIDDLE", "TOP"],
    "Zed": ["MIDDLE"],
    "Ashe": ["BOTTOM"],
    "Caitlyn": ["BOTTOM"],
    "Ezreal": ["BOTTOM"],
    "Jhin": ["BOTTOM"],
    "Jinx": ["BOTTOM"],
    "Kaisa": ["BOTTOM"],
    "Lucian": ["BOTTOM"],
    "MissFortune": ["BOTTOM"],
    "Vayne": ["BOTTOM", "TOP"],
    "Xayah": ["BOTTOM"],
    "Blitzcrank": ["UTILITY"],
    "Janna": ["UTILITY"],
    "Karma": ["UTILITY", "MIDDLE"],
    "Leona": ["UTILITY"],
    "Lulu": ["UTILITY"],
    "Nami": ["UTILITY"],
    "Nautilus": ["UTILITY"],
    "Pyke": ["UTILITY"],
    "Rakan": ["UTILITY"],
    "Thresh": ["UTILITY"],
}

DEFAULT_PATCHES = ("16.12", "16.11")
MOCK_REGIONS = ("JP1", "KR", "EUW1", "NA1")


def seed_mock_matches(
    conn: sqlite3.Connection,
    assets: DDragonAssets,
    *,
    num_matches: int = 2500,
    seed: int = 42,
) -> dict[str, int]:
    """Populate SQLite with realistic mock Emerald+ matches using real Data Dragon IDs."""
    rng = random.Random(seed)
    champ_ids = sorted(assets.champions.keys())
    if len(champ_ids) < 10:
        raise ValueError("Need at least 10 champions in Data Dragon assets to seed mock matches.")

    boots_ids = [iid for iid, meta in assets.items.items() if meta.get("isBoots") and iid < 100000]
    completed_ids = [iid for iid, meta in assets.items.items() if meta.get("isCompleted") and iid < 100000]
    if not boots_ids:
        boots_ids = [iid for iid, meta in assets.items.items() if meta.get("isBoots")]
    if len(completed_ids) < 3:
        completed_ids = [iid for iid, meta in assets.items.items() if meta.get("isCompleted")]
    if not boots_ids or len(completed_ids) < 3:
        raise ValueError("Need boots and at least 3 completed items in Data Dragon assets.")

    rune_entries = [(rid, int(meta.get("treeId", 8000))) for rid, meta in assets.runes.items()]
    tree_ids = list(assets.rune_trees.keys()) or [8000, 8100, 8200, 8400, 8300]

    # Pick keystones only (first ~20% or known keystone range if full DDragon, else any)
    keystones = [pair for pair in rune_entries if pair[0] in {
        8005, 8008, 8010, 8021, 8112, 8128, 9923, 8214, 8229, 8230,
        8437, 8439, 8465, 8351, 8360, 8369,
    }]
    if not keystones:
        keystones = rune_entries

    # Assign each champion primary/secondary roles and a subtle hidden strength modifier
    role_pools: dict[str, list[int]] = {role: [] for role in VALID_ROLES}
    champ_strength: dict[int, float] = {}
    for cid in champ_ids:
        key = assets.champions[cid]["key"]
        champ_strength[cid] = rng.uniform(-0.18, 0.18)
        hints = ROLE_HINTS.get(key)
        if hints:
            for r in hints:
                role_pools[r].append(cid)
        else:
            chosen = rng.choice(VALID_ROLES)
            role_pools[chosen].append(cid)

    # Guarantee every role pool has enough champions
    for role in VALID_ROLES:
        while len(role_pools[role]) < 8:
            candidate = rng.choice(champ_ids)
            if candidate not in role_pools[role]:
                role_pools[role].append(candidate)

    # Pre-assign consistent build archetypes per champion so builds look coherent
    champ_pref_keystone = {cid: rng.choice(keystones) for cid in champ_ids}
    champ_pref_boots = {cid: rng.sample(boots_ids, k=min(2, len(boots_ids))) for cid in champ_ids}
    champ_pref_items = {cid: rng.sample(completed_ids, k=min(6, len(completed_ids))) for cid in champ_ids}

    available_spells = set(assets.spells.keys())
    flash_id = 4 if 4 in available_spells else next(iter(available_spells))
    smite_id = 11 if 11 in available_spells else flash_id
    role_spells = {
        "TOP": [sid for sid in (12, 14, 6) if sid in available_spells] or [flash_id],
        "JUNGLE": [smite_id],
        "MIDDLE": [sid for sid in (14, 12, 21) if sid in available_spells] or [flash_id],
        "BOTTOM": [sid for sid in (21, 7, 1) if sid in available_spells] or [flash_id],
        "UTILITY": [sid for sid in (14, 3, 7) if sid in available_spells] or [flash_id],
    }

    now_ms = int(time.time() * 1000)
    set_meta_kv(conn, "is_sample_data", "1")

    match_rows: list[tuple] = []
    participant_rows: list[tuple] = []
    ban_rows: list[tuple] = []

    for idx in range(num_matches):
        patch = DEFAULT_PATCHES[0] if idx < int(num_matches * 0.72) else DEFAULT_PATCHES[1]
        region = MOCK_REGIONS[idx % len(MOCK_REGIONS)]
        match_id = f"{region}_MOCK_{patch.replace('.', '_')}_{idx:06d}"
        match_tier = rng.choices(TARGET_TIERS, weights=[50, 28, 15, 5, 2], k=1)[0]
        duration = rng.randint(1200, 2350)
        creation = now_ms - rng.randint(60, 14 * 86400) * 1000

        # Pick 10 unique bans (allow rare cross-team duplicate)
        bans_team1 = rng.sample(champ_ids, k=5)
        bans_team2 = rng.sample(champ_ids, k=5)
        banned_set = set(bans_team1) | set(bans_team2)

        for turn, cid in enumerate(bans_team1, start=1):
            ban_rows.append((match_id, 100, turn, cid))
        for turn, cid in enumerate(bans_team2, start=6):
            ban_rows.append((match_id, 200, turn, cid))

        used_champs = set(banned_set)
        blue_champs: dict[str, int] = {}
        red_champs: dict[str, int] = {}

        for role in VALID_ROLES:
            pool = [c for c in role_pools[role] if c not in used_champs]
            if len(pool) < 2:
                pool = [c for c in champ_ids if c not in used_champs]
            c_blue, c_red = rng.sample(pool, k=2)
            used_champs.add(c_blue)
            used_champs.add(c_red)
            blue_champs[role] = c_blue
            red_champs[role] = c_red

        blue_score = sum(champ_strength[c] for c in blue_champs.values())
        red_score = sum(champ_strength[c] for c in red_champs.values())
        blue_win_prob = 1.0 / (1.0 + pow(2.71828, -(blue_score - red_score)))
        blue_won = 1 if rng.random() < blue_win_prob else 0

        match_rows.append(
            (match_id, region, patch, RANKED_SOLO_QUEUE_ID, creation, duration, match_tier)
        )

        pid = 1
        for team_id, team_map, opp_map, is_win in (
            (100, blue_champs, red_champs, blue_won),
            (200, red_champs, blue_champs, 1 - blue_won),
        ):
            for role in VALID_ROLES:
                cid = team_map[role]
                opp_cid = opp_map[role]
                ks_id, prim_tree = (
                    champ_pref_keystone[cid]
                    if rng.random() < 0.78
                    else rng.choice(keystones)
                )
                sub_candidates = [t for t in tree_ids if t != prim_tree]
                sub_tree = rng.choice(sub_candidates) if sub_candidates else prim_tree

                s1 = flash_id
                s2 = rng.choice(role_spells[role])
                if rng.random() < 0.35:
                    s1, s2 = s2, s1

                boot = (
                    rng.choice(champ_pref_boots[cid])
                    if rng.random() < 0.85
                    else rng.choice(boots_ids)
                )
                core_pool = champ_pref_items[cid]
                num_completed = rng.choices([2, 3, 4], weights=[35, 45, 20], k=1)[0]
                chosen_core = rng.sample(core_pool, k=min(num_completed, len(core_pool)))
                slots = [boot, *chosen_core] + [0] * 6
                slots = slots[:6]

                kills = rng.randint(3, 12) if is_win else rng.randint(1, 8)
                deaths = rng.randint(1, 6) if is_win else rng.randint(4, 10)
                assists = rng.randint(4, 14) if is_win else rng.randint(2, 9)

                participant_rows.append(
                    (
                        match_id,
                        pid,
                        f"mock-puuid-{idx}-{pid}",
                        team_id,
                        cid,
                        role,
                        opp_cid,
                        is_win,
                        kills,
                        deaths,
                        assists,
                        slots[0],
                        slots[1],
                        slots[2],
                        slots[3],
                        slots[4],
                        slots[5],
                        s1,
                        s2,
                        ks_id,
                        prim_tree,
                        sub_tree,
                    )
                )
                pid += 1

    with conn:
        conn.executemany(
            """
            INSERT OR REPLACE INTO matches(
                match_id, platform_region, patch, queue_id, game_creation, game_duration, match_tier
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            match_rows,
        )
        conn.executemany(
            """
            INSERT OR REPLACE INTO match_participants(
                match_id, participant_id, puuid, team_id, champion_id, role,
                opponent_champion_id, win, kills, deaths, assists,
                item0, item1, item2, item3, item4, item5,
                summoner1_id, summoner2_id, keystone_id, primary_style_id, sub_style_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            participant_rows,
        )
        conn.executemany(
            """
            INSERT OR REPLACE INTO match_bans(match_id, team_id, pick_turn, champion_id)
            VALUES (?, ?, ?, ?)
            """,
            ban_rows,
        )

    return {
        "matches_seeded": len(match_rows),
        "participants_seeded": len(participant_rows),
    }
