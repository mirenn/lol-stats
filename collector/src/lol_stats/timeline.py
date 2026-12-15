from __future__ import annotations

import csv
import json
import logging
import math
from pathlib import Path
import random
import sqlite3
import time
from typing import Any

from .aggregator import normalize_spell_pair
from .collector import MIN_MATCH_DURATION_SECONDS, normalize_patch
from .config import APEX_TIERS, DIVISION_TIERS, DIVISIONS, RANKED_SOLO_QUEUE_ID
from .ddragon import DDragonAssets
from .riot_client import RiotClient

logger = logging.getLogger(__name__)

# Summoner's Rift Top Lane polyline from Blue Fountain (0.0) to Red Fountain (1.0)
TOP_LANE_WAYPOINTS: tuple[tuple[float, float], ...] = (
    (400.0, 400.0),       # Blue Fountain
    (1150.0, 4500.0),     # Blue Base Gate
    (1512.0, 6699.0),     # Blue Inner Turret (T2)
    (981.0, 10441.0),     # Blue Outer Turret (T1)
    (1750.0, 12150.0),    # Blue Side Alcove / Bush
    (2350.0, 12950.0),    # Top Lane Center
    (3250.0, 13550.0),    # Red Side Alcove / Bush
    (4318.0, 13875.0),    # Red Outer Turret (T1)
    (7943.0, 13411.0),    # Red Inner Turret (T2)
    (10500.0, 13600.0),   # Red Base Gate
    (14400.0, 14400.0),   # Red Fountain
)

_SEGMENT_LENGTHS: list[float] = []
_CUM_LENGTHS: list[float] = [0.0]
for _i in range(len(TOP_LANE_WAYPOINTS) - 1):
    _dx = TOP_LANE_WAYPOINTS[_i + 1][0] - TOP_LANE_WAYPOINTS[_i][0]
    _dy = TOP_LANE_WAYPOINTS[_i + 1][1] - TOP_LANE_WAYPOINTS[_i][1]
    _seg_len = math.hypot(_dx, _dy)
    _SEGMENT_LENGTHS.append(_seg_len)
    _CUM_LENGTHS.append(_CUM_LENGTHS[-1] + _seg_len)
_TOTAL_LANE_LENGTH: float = _CUM_LENGTHS[-1]

BUILTIN_CHAMPION_ALIASES: dict[str, int] = {
    "garen": 86,
    "ガレン": 86,
    "ambessa": 799,
    "アンベッサ": 799,
    "darius": 122,
    "ダリウス": 122,
    "aatrox": 266,
    "エイトロックス": 266,
    "jax": 24,
    "ジャックス": 24,
    "renekton": 58,
    "レネクトン": 58,
    "mordekaiser": 82,
    "モルデカイザー": 82,
    "sett": 875,
    "セト": 875,
    "ksante": 897,
    "k'sante": 897,
    "カサンテ": 897,
    "カ・サンテ": 897,
    "camille": 164,
    "カミール": 164,
}

SKILL_SLOT_MAP: dict[int, str] = {1: "Q", 2: "W", 3: "E", 4: "R"}
TRINKET_ITEMS: set[int] = {3340, 3363, 3364}
CONSUMABLE_STARTERS: set[int] = {2003, 2031, 2055}
PRIMARY_STARTER_PRIORITY: set[int] = {
    1054,  # Doran's Shield
    1055,  # Doran's Blade
    1056,  # Doran's Ring
    1082,  # Dark Seal
    1083,  # Cull
    1036,  # Long Sword
    1029,  # Cloth Armor
    1001,  # Boots
    1101,
    1102,
    1103,
}
BOOTS_ITEMS: set[int] = {1001, 3006, 3009, 3020, 3047, 3111, 3117, 3158}
ARMOR_RECALL_ITEMS: set[int] = {1029, 1031, 3047, 3076, 3082}
DAMAGE_RECALL_ITEMS: set[int] = {
    1036,
    1037,
    1038,
    1053,
    3044,
    3057,
    3071,
    3133,
    3134,
    6029,
    6631,
    6692,
}
ANTIHEAL_ITEMS: set[int] = {3076, 3123, 3916}


def project_top_lane_position(x: float, y: float, team_id: int) -> tuple[float, float]:
    """Project (x, y) onto the top-lane polyline and return (s_self, dist_from_lane).

    s_self is normalized in [0.0, 1.0] from the player's own perspective:
    0.0 = own fountain, ~0.28-0.36 = own outer turret, 0.50 = lane center,
    ~0.64-0.72 = enemy outer turret, 1.0 = enemy fountain.
    """
    best_dist_sq = float("inf")
    best_arc = 0.0

    for idx, seg_len in enumerate(_SEGMENT_LENGTHS):
        ax, ay = TOP_LANE_WAYPOINTS[idx]
        bx, by = TOP_LANE_WAYPOINTS[idx + 1]
        vx, vy = bx - ax, by - ay
        if seg_len <= 1e-6:
            t = 0.0
        else:
            t = ((x - ax) * vx + (y - ay) * vy) / (seg_len * seg_len)
            t = max(0.0, min(1.0, t))
        px = ax + t * vx
        py = ay + t * vy
        dist_sq = (x - px) ** 2 + (y - py) ** 2
        if dist_sq < best_dist_sq:
            best_dist_sq = dist_sq
            best_arc = _CUM_LENGTHS[idx] + t * seg_len

    s_raw = max(0.0, min(1.0, best_arc / _TOTAL_LANE_LENGTH))
    s_self = (1.0 - s_raw) if int(team_id) == 200 else s_raw
    return round(s_self, 4), round(math.sqrt(best_dist_sq), 1)


def lane_progress_to_sr_xy(s_self: float, team_id: int) -> tuple[float, float]:
    """Inverse-map normalized lane progress s_self in [0, 1] back to Summoner's Rift (x, y)."""
    s_clamped = max(0.0, min(1.0, float(s_self)))
    s_raw = (1.0 - s_clamped) if int(team_id) == 200 else s_clamped
    target_arc = s_raw * _TOTAL_LANE_LENGTH

    for idx, seg_len in enumerate(_SEGMENT_LENGTHS):
        start_arc = _CUM_LENGTHS[idx]
        end_arc = _CUM_LENGTHS[idx + 1]
        if target_arc <= end_arc or idx == len(_SEGMENT_LENGTHS) - 1:
            t = 0.0 if seg_len <= 1e-6 else (target_arc - start_arc) / seg_len
            t = max(0.0, min(1.0, t))
            ax, ay = TOP_LANE_WAYPOINTS[idx]
            bx, by = TOP_LANE_WAYPOINTS[idx + 1]
            return round(ax + t * (bx - ax), 1), round(ay + t * (by - ay), 1)

    return TOP_LANE_WAYPOINTS[-1]


def resolve_champion_id(query: str | int, assets: DDragonAssets | None = None) -> int:
    """Resolve a champion ID, English key, or Japanese name into a numeric championId."""
    if isinstance(query, int):
        return query
    text = str(query).strip()
    if text.isdigit():
        return int(text)

    normalized = text.lower().replace(" ", "").replace("'", "").replace("・", "")
    if assets is not None:
        for cid, meta in assets.champions.items():
            key_norm = str(meta.get("key", "")).lower().replace(" ", "")
            name_norm = str(meta.get("name", "")).lower().replace(" ", "").replace("・", "")
            if normalized in (key_norm, name_norm):
                return int(cid)

    if normalized in BUILTIN_CHAMPION_ALIASES:
        return BUILTIN_CHAMPION_ALIASES[normalized]
    if text.lower() in BUILTIN_CHAMPION_ALIASES:
        return BUILTIN_CHAMPION_ALIASES[text.lower()]

    raise ValueError(f"Unknown champion identifier: {query!r}")


def _extract_rune_ids(participant: dict[str, Any]) -> tuple[int, int, int]:
    perks = participant.get("perks") or {}
    styles = perks.get("styles") or []
    keystone_id = 0
    primary_style_id = 0
    sub_style_id = 0

    for style in styles:
        desc = style.get("description")
        style_id = int(style.get("style") or 0)
        if desc == "primaryStyle":
            primary_style_id = style_id
            selections = style.get("selections") or []
            if selections:
                keystone_id = int(selections[0].get("perk") or 0)
        elif desc == "subStyle":
            sub_style_id = style_id

    return keystone_id, primary_style_id, sub_style_id


def _dist_xy(a: tuple[float, float], b: tuple[float, float]) -> float:
    return round(math.hypot(a[0] - b[0], a[1] - b[1]), 1)


def _mean(values: list[float]) -> float | None:
    if not values:
        return None
    return round(sum(values) / len(values), 4)


def parse_matchup_timeline(
    match_payload: dict[str, Any],
    timeline_payload: dict[str, Any],
    *,
    champion_id: int,
    opponent_champion_id: int,
    role: str = "TOP",
    assets: DDragonAssets | None = None,
) -> dict[str, Any] | None:
    """Parse a match-v5 detail + timeline payload into a structured laning record."""
    del assets  # Reserved for future item/tag enrichment
    metadata = match_payload.get("metadata") or {}
    info = match_payload.get("info") or {}
    match_id = str(metadata.get("matchId") or "")
    if not match_id:
        return None

    queue_id = int(info.get("queueId") or 0)
    game_duration = int(info.get("gameDuration") or 0)
    if queue_id != RANKED_SOLO_QUEUE_ID or game_duration < MIN_MATCH_DURATION_SECONDS:
        return None

    raw_participants = info.get("participants") or []
    target_role = role.upper()

    self_p: dict[str, Any] | None = None
    opp_p: dict[str, Any] | None = None
    by_team_role: dict[tuple[int, str], dict[str, Any]] = {}

    for p in raw_participants:
        p_role = str(p.get("teamPosition") or "").upper()
        team_id = int(p.get("teamId") or 0)
        if p_role and team_id in (100, 200):
            by_team_role[(team_id, p_role)] = p
        if p_role == target_role and int(p.get("championId") or 0) == int(champion_id):
            cand_enemy_team = 200 if team_id == 100 else 100
            for ep in raw_participants:
                if (
                    int(ep.get("teamId") or 0) == cand_enemy_team
                    and str(ep.get("teamPosition") or "").upper() == target_role
                    and int(ep.get("championId") or 0) == int(opponent_champion_id)
                ):
                    self_p = p
                    opp_p = ep
                    break
        if self_p is not None and opp_p is not None:
            break

    if self_p is None or opp_p is None:
        return None

    self_pid = int(self_p.get("participantId") or 0)
    opp_pid = int(opp_p.get("participantId") or 0)
    self_team_id = int(self_p.get("teamId") or 100)
    enemy_team_id = 200 if self_team_id == 100 else 100
    if self_pid <= 0 or opp_pid <= 0:
        return None

    ally_jg_p = by_team_role.get((self_team_id, "JUNGLE"))
    enemy_jg_p = by_team_role.get((enemy_team_id, "JUNGLE"))
    ally_jg_pid = int(ally_jg_p.get("participantId") or 0) if ally_jg_p else 0
    enemy_jg_pid = int(enemy_jg_p.get("participantId") or 0) if enemy_jg_p else 0

    keystone_id, primary_style_id, sub_style_id = _extract_rune_ids(self_p)
    s1 = int(self_p.get("summoner1Id") or 0)
    s2 = int(self_p.get("summoner2Id") or 0)
    norm_spells = list(normalize_spell_pair(s1, s2))
    spell_set = set(norm_spells)

    tl_info = timeline_payload.get("info") or {}
    raw_frames = tl_info.get("frames") or []
    if not raw_frames:
        return None

    frames_by_minute: dict[int, dict[str, Any]] = {}
    all_events: list[dict[str, Any]] = []

    for frame in raw_frames:
        ts = int(frame.get("timestamp") or 0)
        minute = round(ts / 60000.0)
        for ev in frame.get("events") or []:
            all_events.append(ev)

        if minute > 14:
            continue

        p_frames = frame.get("participantFrames") or {}
        sf = p_frames.get(str(self_pid))
        of = p_frames.get(str(opp_pid))
        if not sf or not of:
            continue

        s_pos = sf.get("position") or {}
        o_pos = of.get("position") or {}
        sx, sy = float(s_pos.get("x") or 0.0), float(s_pos.get("y") or 0.0)
        ox, oy = float(o_pos.get("x") or 0.0), float(o_pos.get("y") or 0.0)

        lane_pos, lane_dist = project_top_lane_position(sx, sy, self_team_id)
        opp_lane_pos, _ = project_top_lane_position(ox, oy, self_team_id)

        self_cs = int(sf.get("minionsKilled") or 0) + int(sf.get("jungleMinionsKilled") or 0)
        opp_cs = int(of.get("minionsKilled") or 0) + int(of.get("jungleMinionsKilled") or 0)
        self_xp = int(sf.get("xp") or 0)
        opp_xp = int(of.get("xp") or 0)
        self_gold = int(sf.get("totalGold") or 0)
        opp_gold = int(of.get("totalGold") or 0)
        self_lvl = int(sf.get("level") or 1)
        opp_lvl = int(of.get("level") or 1)
        self_dmg = int((sf.get("damageStats") or {}).get("totalDamageDoneToChampions") or 0)
        opp_dmg = int((of.get("damageStats") or {}).get("totalDamageDoneToChampions") or 0)

        enemy_jg_dist: float | None = None
        if enemy_jg_pid > 0 and str(enemy_jg_pid) in p_frames:
            ej_pos = p_frames[str(enemy_jg_pid)].get("position") or {}
            enemy_jg_dist = _dist_xy(
                (sx, sy),
                (float(ej_pos.get("x") or 0.0), float(ej_pos.get("y") or 0.0)),
            )

        ally_jg_dist: float | None = None
        if ally_jg_pid > 0 and str(ally_jg_pid) in p_frames:
            aj_pos = p_frames[str(ally_jg_pid)].get("position") or {}
            ally_jg_dist = _dist_xy(
                (sx, sy),
                (float(aj_pos.get("x") or 0.0), float(aj_pos.get("y") or 0.0)),
            )

        frames_by_minute[minute] = {
            "minute": minute,
            "x": round(sx, 1),
            "y": round(sy, 1),
            "lane_pos": lane_pos,
            "lane_dist": lane_dist,
            "opp_lane_pos": opp_lane_pos,
            "cs": self_cs,
            "opp_cs": opp_cs,
            "cs_diff": self_cs - opp_cs,
            "xp": self_xp,
            "opp_xp": opp_xp,
            "xp_diff": self_xp - opp_xp,
            "gold": self_gold,
            "opp_gold": opp_gold,
            "gold_diff": self_gold - opp_gold,
            "level": self_lvl,
            "opp_level": opp_lvl,
            "level_diff": self_lvl - opp_lvl,
            "dmg_to_champs": self_dmg,
            "opp_dmg_to_champs": opp_dmg,
            "enemy_jg_dist": enemy_jg_dist,
            "ally_jg_dist": ally_jg_dist,
        }

    frames = [frames_by_minute[m] for m in sorted(frames_by_minute)]
    all_events.sort(key=lambda ev: int(ev.get("timestamp") or 0))

    skill_seq: list[str] = []
    skill_counts: dict[str, int] = {"Q": 0, "W": 0, "E": 0, "R": 0}
    first_max_skill: str | None = None

    solo_kills_6 = 0
    solo_deaths_6 = 0
    gank_deaths_6 = 0
    solo_kills_14 = 0
    solo_deaths_14 = 0
    gank_deaths_14 = 0
    self_death_timestamps: list[int] = []

    plates_taken_14 = 0
    plates_lost_14 = 0
    first_tower_top_sec: float | None = None
    first_tower_top_side: str | None = None
    voidgrubs_team_14 = 0

    purchases: list[tuple[int, int]] = []

    for ev in all_events:
        ts = int(ev.get("timestamp") or 0)
        if ts > 840_000:
            continue
        ev_type = str(ev.get("type") or "")

        if ev_type == "SKILL_LEVEL_UP" and int(ev.get("participantId") or 0) == self_pid:
            if str(ev.get("levelUpType") or "NORMAL") != "NORMAL":
                continue
            slot = int(ev.get("skillSlot") or 0)
            skill_name = SKILL_SLOT_MAP.get(slot)
            if skill_name:
                skill_seq.append(skill_name)
                skill_counts[skill_name] += 1
                if (
                    first_max_skill is None
                    and skill_name in ("Q", "W", "E")
                    and skill_counts[skill_name] >= 5
                ):
                    first_max_skill = skill_name

        elif ev_type == "CHAMPION_KILL":
            killer_id = int(ev.get("killerId") or 0)
            victim_id = int(ev.get("victimId") or 0)
            assists = [int(a) for a in (ev.get("assistingParticipantIds") or [])]

            if killer_id == self_pid and victim_id == opp_pid:
                non_self_assists = [a for a in assists if a != self_pid]
                if not non_self_assists:
                    solo_kills_14 += 1
                    if ts <= 360_000:
                        solo_kills_6 += 1
            elif victim_id == self_pid:
                self_death_timestamps.append(ts)
                other_enemies = [a for a in assists if a not in (0, opp_pid)]
                if killer_id == opp_pid and not other_enemies:
                    solo_deaths_14 += 1
                    if ts <= 360_000:
                        solo_deaths_6 += 1
                elif killer_id > 0:
                    gank_deaths_14 += 1
                    if ts <= 360_000:
                        gank_deaths_6 += 1

        elif ev_type == "TURRET_PLATE_DESTROYED":
            if str(ev.get("laneType") or "") == "TOP_LANE":
                owner_team = int(ev.get("teamId") or 0)
                if owner_team == enemy_team_id:
                    plates_taken_14 += 1
                elif owner_team == self_team_id:
                    plates_lost_14 += 1

        elif ev_type == "BUILDING_KILL":
            if (
                str(ev.get("buildingType") or "") == "TOWER_BUILDING"
                and str(ev.get("laneType") or "") == "TOP_LANE"
                and str(ev.get("towerType") or "") == "OUTER_TURRET"
                and first_tower_top_sec is None
            ):
                owner_team = int(ev.get("teamId") or 0)
                first_tower_top_sec = round(ts / 1000.0, 1)
                first_tower_top_side = "SELF" if owner_team == enemy_team_id else "ENEMY"

        elif ev_type == "ELITE_MONSTER_KILL":
            if (
                str(ev.get("monsterType") or "") == "HORDE"
                and int(ev.get("killerTeamId") or 0) == self_team_id
            ):
                voidgrubs_team_14 += 1

        elif ev_type == "ITEM_PURCHASED" and int(ev.get("participantId") or 0) == self_pid:
            item_id = int(ev.get("itemId") or 0)
            if item_id > 0:
                purchases.append((ts, item_id))

        elif ev_type == "ITEM_UNDO" and int(ev.get("participantId") or 0) == self_pid:
            before_id = int(ev.get("beforeId") or 0)
            after_id = int(ev.get("afterId") or 0)
            if before_id > 0 and after_id == 0:
                for idx in range(len(purchases) - 1, -1, -1):
                    p_ts, p_item = purchases[idx]
                    if p_item == before_id and (ts - p_ts) <= 30_000:
                        purchases.pop(idx)
                        break
            elif before_id > 0 and after_id > 0:
                for idx in range(len(purchases) - 1, -1, -1):
                    p_ts, p_item = purchases[idx]
                    if p_item == before_id and (ts - p_ts) <= 30_000:
                        purchases[idx] = (p_ts, after_id)
                        break

    if first_max_skill is None:
        basic_counts = [(skill_counts[s], s) for s in ("Q", "E", "W")]
        basic_counts.sort(reverse=True)
        first_max_skill = basic_counts[0][1] if basic_counts[0][0] > 0 else "UNKNOWN"

    skill_order_lv3 = "-".join(skill_seq[:3]) if len(skill_seq) >= 3 else "-".join(skill_seq)
    skill_order_lv6 = "-".join(skill_seq[:6]) if len(skill_seq) >= 6 else "-".join(skill_seq)
    lv6_seq = skill_seq[:6]
    q_points_lv6 = sum(1 for s in lv6_seq if s == "Q")
    e_points_lv6 = sum(1 for s in lv6_seq if s == "E")

    filtered_purchases = [(ts, item) for ts, item in purchases if item not in TRINKET_ITEMS]
    starting_items = [item for ts, item in filtered_purchases if ts < 90_000]
    starting_item_primary = 0
    for item in starting_items:
        if item in PRIMARY_STARTER_PRIORITY:
            starting_item_primary = item
            break
    if starting_item_primary == 0:
        for item in starting_items:
            if item not in CONSUMABLE_STARTERS:
                starting_item_primary = item
                break
    if starting_item_primary == 0 and starting_items:
        starting_item_primary = starting_items[0]

    post_lane_purchases = [(ts, item) for ts, item in filtered_purchases if ts >= 90_000]
    visits: list[dict[str, Any]] = []
    for ts, item in post_lane_purchases:
        if not visits or (ts - visits[-1]["last_ts"]) > 25_000:
            is_death_buy = any((ts - 45_000) <= d_ts <= ts for d_ts in self_death_timestamps)
            visits.append(
                {
                    "start_ts": ts,
                    "last_ts": ts,
                    "items": [item],
                    "is_death_buy": is_death_buy,
                }
            )
        else:
            visits[-1]["last_ts"] = ts
            visits[-1]["items"].append(item)

    voluntary_visits = [v for v in visits if not v["is_death_buy"]]
    total_recalls_14 = len(voluntary_visits)
    first_shop_sec = round(visits[0]["start_ts"] / 1000.0, 1) if visits else None
    first_recall_sec = round(voluntary_visits[0]["start_ts"] / 1000.0, 1) if voluntary_visits else None
    first_recall_items: list[int] = list(voluntary_visits[0]["items"]) if voluntary_visits else []
    recall_item_set = set(first_recall_items)

    m2_m4 = [f["lane_pos"] for f in frames if 2 <= f["minute"] <= 4]
    m5_m8 = [f["lane_pos"] for f in frames if 5 <= f["minute"] <= 8]
    m9_m14 = [f["lane_pos"] for f in frames if 9 <= f["minute"] <= 14]
    m2_m8_lane = [f for f in frames if 2 <= f["minute"] <= 8 and f["lane_dist"] < 2200.0]

    push_ratio_m2_m8 = (
        round(sum(1 for f in m2_m8_lane if f["lane_pos"] > 0.52) / len(m2_m8_lane), 4)
        if m2_m8_lane
        else 0.0
    )
    pull_ratio_m2_m8 = (
        round(sum(1 for f in m2_m8_lane if f["lane_pos"] < 0.48) / len(m2_m8_lane), 4)
        if m2_m8_lane
        else 0.0
    )

    jg_m3_m6 = [
        f["enemy_jg_dist"]
        for f in frames
        if 3 <= f["minute"] <= 6 and f["enemy_jg_dist"] is not None
    ]
    jg_m3_m8 = [
        f["enemy_jg_dist"]
        for f in frames
        if 3 <= f["minute"] <= 8 and f["enemy_jg_dist"] is not None
    ]
    min_enemy_jg_dist_m3_m6 = round(min(jg_m3_m6), 1) if jg_m3_m6 else None
    enemy_jg_near_count_m3_m8 = sum(1 for d in jg_m3_m8 if d < 3200.0)

    def _snap(minute: int) -> dict[str, Any]:
        return frames_by_minute.get(minute, {})

    f6 = _snap(6)
    f10 = _snap(10)
    f14 = _snap(14)

    return {
        "match_id": match_id,
        "patch": normalize_patch(str(info.get("gameVersion") or "")),
        "game_duration": game_duration,
        "side": "RED" if self_team_id == 200 else "BLUE",
        "win": 1 if self_p.get("win") else 0,
        "champion_id": int(champion_id),
        "opponent_champion_id": int(opponent_champion_id),
        "role": target_role,
        "keystone_id": keystone_id,
        "primary_style_id": primary_style_id,
        "sub_style_id": sub_style_id,
        "summoner_spells": norm_spells,
        "has_ignite": int(14 in spell_set),
        "has_teleport": int(12 in spell_set),
        "has_ghost": int(6 in spell_set),
        "final_kills": int(self_p.get("kills") or 0),
        "final_deaths": int(self_p.get("deaths") or 0),
        "final_assists": int(self_p.get("assists") or 0),
        "starting_items": starting_items,
        "starting_item_primary": starting_item_primary,
        "skill_order_lv3": skill_order_lv3,
        "skill_order_lv6": skill_order_lv6,
        "first_max_skill": first_max_skill,
        "q_points_lv6": q_points_lv6,
        "e_points_lv6": e_points_lv6,
        "solo_kills_6": solo_kills_6,
        "solo_deaths_6": solo_deaths_6,
        "gank_deaths_6": gank_deaths_6,
        "solo_kills_14": solo_kills_14,
        "solo_deaths_14": solo_deaths_14,
        "gank_deaths_14": gank_deaths_14,
        "plates_taken_14": plates_taken_14,
        "plates_lost_14": plates_lost_14,
        "first_tower_top_sec": first_tower_top_sec,
        "first_tower_top_side": first_tower_top_side,
        "voidgrubs_team_14": voidgrubs_team_14,
        "first_shop_sec": first_shop_sec,
        "first_recall_sec": first_recall_sec,
        "first_recall_items": first_recall_items,
        "first_recall_boots": int(bool(recall_item_set & BOOTS_ITEMS)),
        "first_recall_steelcaps": int(3047 in recall_item_set),
        "first_recall_armor": int(bool(recall_item_set & ARMOR_RECALL_ITEMS)),
        "first_recall_damage": int(bool(recall_item_set & DAMAGE_RECALL_ITEMS)),
        "first_recall_antiheal": int(bool(recall_item_set & ANTIHEAL_ITEMS)),
        "first_recall_refillable": int(2031 in recall_item_set),
        "total_recalls_14": total_recalls_14,
        "mean_lane_pos_m2_m4": _mean(m2_m4),
        "mean_lane_pos_m5_m8": _mean(m5_m8),
        "mean_lane_pos_m9_m14": _mean(m9_m14),
        "push_ratio_m2_m8": push_ratio_m2_m8,
        "pull_ratio_m2_m8": pull_ratio_m2_m8,
        "min_enemy_jg_dist_m3_m6": min_enemy_jg_dist_m3_m6,
        "enemy_jg_near_count_m3_m8": enemy_jg_near_count_m3_m8,
        "cs_diff_6": f6.get("cs_diff"),
        "xp_diff_6": f6.get("xp_diff"),
        "gold_diff_6": f6.get("gold_diff"),
        "cs_diff_10": f10.get("cs_diff"),
        "xp_diff_10": f10.get("xp_diff"),
        "gold_diff_10": f10.get("gold_diff"),
        "cs_diff_14": f14.get("cs_diff"),
        "xp_diff_14": f14.get("xp_diff"),
        "gold_diff_14": f14.get("gold_diff"),
        "has_14m": int(14 in frames_by_minute),
        "frames": frames,
    }


def flatten_matchup_record(record: dict[str, Any]) -> dict[str, Any]:
    """Flatten a parsed matchup timeline record into scalar CSV-ready columns."""
    row: dict[str, Any] = {}
    for k, v in record.items():
        if k == "frames":
            continue
        if isinstance(v, list):
            row[k] = "|".join(str(x) for x in v)
        else:
            row[k] = v
    return row


def export_matchup_csv(records: list[dict[str, Any]], csv_path: Path) -> Path:
    """Write flattened scalar columns from parsed matchup records to CSV."""
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    flat_rows = [flatten_matchup_record(r) for r in records]
    if not flat_rows:
        csv_path.write_text("", encoding="utf-8")
        return csv_path

    fieldnames = list(flat_rows[0].keys())
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(flat_rows)
    return csv_path


def _load_existing_match_ids(output_jsonl: Path) -> set[str]:
    existing: set[str] = set()
    if not output_jsonl.is_file():
        return existing
    with output_jsonl.open("r", encoding="utf-8") as fh:
        for line in fh:
            text = line.strip()
            if not text:
                continue
            try:
                obj = json.loads(text)
                mid = str(obj.get("match_id") or "")
                if mid:
                    existing.add(mid)
            except json.JSONDecodeError:
                continue
    return existing


def _append_record_jsonl(output_jsonl: Path, record: dict[str, Any]) -> None:
    output_jsonl.parent.mkdir(parents=True, exist_ok=True)
    with output_jsonl.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def load_matchup_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read parsed matchup timeline records from a JSONL file."""
    records: list[dict[str, Any]] = []
    if not path.is_file():
        return records
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            text = line.strip()
            if text:
                records.append(json.loads(text))
    return records


def _match_has_self_and_target(
    match_payload: dict[str, Any],
    *,
    champion_id: int,
    opponent_champion_id: int,
    role: str,
) -> tuple[bool, bool]:
    """Return (has_self_champ_in_role, has_exact_matchup_in_role)."""
    info = match_payload.get("info") or {}
    if int(info.get("queueId") or 0) != RANKED_SOLO_QUEUE_ID:
        return False, False
    if int(info.get("gameDuration") or 0) < MIN_MATCH_DURATION_SECONDS:
        return False, False
    target_role = role.upper()
    participants = info.get("participants") or []
    by_team_role: dict[tuple[int, str], int] = {}
    for p in participants:
        p_role = str(p.get("teamPosition") or "").upper()
        team_id = int(p.get("teamId") or 0)
        cid = int(p.get("championId") or 0)
        if p_role and team_id in (100, 200) and cid > 0:
            by_team_role[(team_id, p_role)] = cid

    has_self = False
    for team_id in (100, 200):
        enemy_team = 200 if team_id == 100 else 100
        if by_team_role.get((team_id, target_role)) == int(champion_id):
            has_self = True
            if by_team_role.get((enemy_team, target_role)) == int(opponent_champion_id):
                return True, True
    return has_self, False


def _has_target_matchup(
    match_payload: dict[str, Any],
    *,
    champion_id: int,
    opponent_champion_id: int,
    role: str,
) -> bool:
    _, has_matchup = _match_has_self_and_target(
        match_payload,
        champion_id=champion_id,
        opponent_champion_id=opponent_champion_id,
        role=role,
    )
    return has_matchup


def collect_matchup_timelines(
    client: RiotClient,
    *,
    champion_id: int,
    opponent_champion_id: int,
    role: str = "TOP",
    output_jsonl: Path,
    db_conn: sqlite3.Connection | None = None,
    assets: DDragonAssets | None = None,
    source: str = "both",
    tiers: tuple[str, ...] = ("DIAMOND", "EMERALD", "MASTER", "GRANDMASTER", "CHALLENGER"),
    max_matches: int = 100,
    max_seconds: int = 600,
    min_mastery_points: int = 25000,
    mastery_mode: str = "self",
    recent_play_days: int = 14,
    seed_riot_ids: list[str] | None = None,
    max_players_to_scan: int = 80,
) -> dict[str, int]:
    """Collect match-v5 timelines for a specific matchup with resumable JSONL output."""
    deadline = time.monotonic() + max_seconds
    seen_match_ids = _load_existing_match_ids(output_jsonl)
    existing_saved = len(seen_match_ids)
    saved_new = 0
    checked_matches = 0
    self_champ_matches_seen = 0
    players_scanned = 0
    mastery_matched_players = 0
    target_role = role.upper()

    def _try_fetch_and_save(match_id: str, preloaded_match: dict[str, Any] | None = None) -> bool:
        nonlocal saved_new, checked_matches, self_champ_matches_seen
        if match_id in seen_match_ids:
            return False
        checked_matches += 1
        match_payload = preloaded_match or client.get_match(match_id)
        if not match_payload:
            seen_match_ids.add(match_id)
            return False
        has_self, has_matchup = _match_has_self_and_target(
            match_payload,
            champion_id=champion_id,
            opponent_champion_id=opponent_champion_id,
            role=target_role,
        )
        if has_self:
            self_champ_matches_seen += 1
        if not has_matchup:
            seen_match_ids.add(match_id)
            return False

        tl_payload = client.get_match_timeline(match_id)
        seen_match_ids.add(match_id)
        if not tl_payload:
            return False

        parsed = parse_matchup_timeline(
            match_payload,
            tl_payload,
            champion_id=champion_id,
            opponent_champion_id=opponent_champion_id,
            role=target_role,
            assets=assets,
        )
        if parsed is None:
            return False

        _append_record_jsonl(output_jsonl, parsed)
        saved_new += 1
        return True

    if source in ("db", "both") and db_conn is not None:
        rows = db_conn.execute(
            """
            SELECT DISTINCT match_id
            FROM match_participants
            WHERE role = ? AND champion_id = ? AND opponent_champion_id = ?
              AND match_id NOT LIKE 'JP1_MOCK_%'
            ORDER BY rowid DESC
            """,
            (target_role, int(champion_id), int(opponent_champion_id)),
        ).fetchall()
        for row in rows:
            if saved_new >= max_matches or time.monotonic() >= deadline:
                break
            _try_fetch_and_save(str(row["match_id"]))

    if source in ("api", "both") and saved_new < max_matches and time.monotonic() < deadline:
        candidate_puuids: list[tuple[str, bool]] = []
        seen_puuids: set[str] = set()

        for riot_id in seed_riot_ids or []:
            if time.monotonic() >= deadline:
                break
            if "#" not in riot_id:
                continue
            gname, tagline = riot_id.split("#", maxsplit=1)
            acct = client.get_account_by_riot_id(gname, tagline)
            if acct and acct.get("puuid"):
                puuid = str(acct["puuid"])
                if puuid not in seen_puuids:
                    seen_puuids.add(puuid)
                    candidate_puuids.append((puuid, True))

        for tier in tiers:
            if len(candidate_puuids) >= max_players_to_scan * 2 or time.monotonic() >= deadline:
                break
            tier_upper = tier.strip().upper()
            if tier_upper in APEX_TIERS:
                for entry in client.get_apex_league(tier_upper):
                    puuid = str(entry.get("puuid") or "")
                    if puuid and puuid not in seen_puuids:
                        seen_puuids.add(puuid)
                        candidate_puuids.append((puuid, False))
                    if len(candidate_puuids) >= max_players_to_scan * 2:
                        break
            else:
                for div in DIVISIONS:
                    if len(candidate_puuids) >= max_players_to_scan * 2 or time.monotonic() >= deadline:
                        break
                    for entry in client.get_division_entries(tier_upper, div, page=1):
                        puuid = str(entry.get("puuid") or "")
                        if puuid and puuid not in seen_puuids:
                            seen_puuids.add(puuid)
                            candidate_puuids.append((puuid, False))
                        if len(candidate_puuids) >= max_players_to_scan * 2:
                            break

        check_cids = (
            (champion_id,) if mastery_mode == "self" else (champion_id, opponent_champion_id)
        )
        recent_cutoff_ms = (
            int((time.time() - recent_play_days * 86400) * 1000) if recent_play_days > 0 else 0
        )

        for puuid, is_seed in candidate_puuids:
            if (
                saved_new >= max_matches
                or players_scanned >= max_players_to_scan
                or time.monotonic() >= deadline
            ):
                break
            players_scanned += 1

            has_mastery = is_seed
            if not is_seed:
                for cid in check_cids:
                    mastery = client.get_champion_mastery(puuid, cid)
                    if not mastery:
                        continue
                    pts = int(mastery.get("championPoints") or 0)
                    last_play_ms = int(mastery.get("lastPlayTime") or 0)
                    if pts >= min_mastery_points and (
                        recent_cutoff_ms <= 0 or last_play_ms <= 0 or last_play_ms >= recent_cutoff_ms
                    ):
                        has_mastery = True
                        break
            if not has_mastery:
                continue

            mastery_matched_players += 1
            match_ids = client.get_match_ids(puuid, count=30)
            for mid in match_ids:
                if saved_new >= max_matches or time.monotonic() >= deadline:
                    break
                if mid in seen_match_ids:
                    continue
                _try_fetch_and_save(mid)

    return {
        "saved_new": saved_new,
        "total_in_output": existing_saved + saved_new,
        "checked_matches": checked_matches,
        "self_champ_matches_seen": self_champ_matches_seen,
        "players_scanned": players_scanned,
        "mastery_matched_players": mastery_matched_players,
    }


def generate_synthetic_matchup_dataset(
    *,
    num_matches: int = 600,
    seed: int = 42,
    champion_id: int = 86,
    opponent_champion_id: int = 799,
    role: str = "TOP",
) -> list[dict[str, Any]]:
    """Generate a realistic synthetic dataset matching parse_matchup_timeline() output."""
    rng = random.Random(seed)
    records: list[dict[str, Any]] = []
    target_role = role.upper()

    for idx in range(num_matches):
        team_id = 100 if idx % 2 == 0 else 200
        side = "BLUE" if team_id == 100 else "RED"
        keystone_id = rng.choices([8010, 8230, 8437], weights=[0.50, 0.38, 0.12])[0]
        has_ignite = 1 if rng.random() < 0.62 else 0
        has_teleport = 1 - has_ignite
        has_ghost = 1 if (has_teleport == 0 and rng.random() < 0.12) else 0
        spells = [4, 14 if has_ignite else (6 if has_ghost else 12)]

        starter = rng.choices([1054, 1055, 1029], weights=[0.68, 0.24, 0.08])[0]
        skill_lv3 = rng.choices(["Q-E-W", "E-Q-W", "E-W-Q"], weights=[0.46, 0.39, 0.15])[0]
        first_max = "E" if rng.random() < 0.78 else "Q"
        skill_lv6 = f"{skill_lv3}-{first_max}-{first_max}-R"
        q_pts_6 = sum(1 for s in skill_lv6.split("-") if s == "Q")
        e_pts_6 = sum(1 for s in skill_lv6.split("-") if s == "E")

        # Strategic decisions in early lane
        early_push = rng.gauss(0.50, 0.065)  # m2..m4 lane_pos
        early_push = max(0.32, min(0.72, early_push))
        mid_push = max(0.30, min(0.76, early_push + rng.gauss(0.02, 0.06)))
        late_push = max(0.30, min(0.82, mid_push + rng.gauss(0.03, 0.07)))

        first_recall_sec = round(max(195.0, min(520.0, rng.gauss(315.0, 52.0))), 1)
        buy_steelcaps = 1 if rng.random() < 0.34 else 0
        buy_boots = 1 if (buy_steelcaps or rng.random() < 0.72) else 0
        buy_armor = 1 if (buy_steelcaps or rng.random() < 0.48) else 0
        buy_damage = 1 if (not buy_steelcaps and rng.random() < 0.62) else (1 if rng.random() < 0.25 else 0)
        buy_antiheal = 1 if rng.random() < 0.24 else 0
        buy_refillable = 1 if rng.random() < 0.40 else 0

        recall_items: list[int] = []
        if buy_steelcaps:
            recall_items.append(3047)
        elif buy_boots:
            recall_items.append(1001)
        if buy_antiheal:
            recall_items.append(3076)
        elif buy_armor and not buy_steelcaps:
            recall_items.append(1029)
        if buy_damage:
            recall_items.append(3044 if first_recall_sec > 320 else 1036)
        if buy_refillable:
            recall_items.append(2031)
        if not recall_items:
            recall_items.append(1036)

        # Enemy JG proximity increases sharply when overextended in minutes 3-6
        jg_base_dist = 4600.0 - max(0.0, (early_push - 0.50)) * 9500.0 + rng.gauss(0.0, 750.0)
        min_jg_dist = max(450.0, min(8000.0, jg_base_dist))
        jg_near_cnt = sum(
            1 for _ in range(6) if rng.random() < max(0.04, (0.58 - min_jg_dist / 10000.0))
        )

        # True underlying matchup dynamics (interpretable by LightGBM + SHAP):
        # 1. Doran's Shield + Phase Rush/Conqueror stabilize Lv1-3 vs Ambessa poke
        # 2. Overpushing m2-m4 with enemy JG nearby risks gank death & lost tempo
        # 3. Clean ~270-360s recall for Boots/Steelcaps/Bramble swings Lv6-11 skirmishes
        # 4. E-max improves waveclear & conqueror stacking; Q-start helps short silence trades
        overextend_penalty = max(0.0, early_push - 0.54) * (1.0 + 0.35 * jg_near_cnt)
        gank_prob = min(0.65, 0.05 + 0.14 * jg_near_cnt + max(0.0, early_push - 0.55) * 1.4)
        gank_deaths_6 = 1 if rng.random() < gank_prob * 0.65 else 0
        gank_deaths_14 = gank_deaths_6 + (1 if rng.random() < gank_prob * 0.45 else 0)

        recall_sweet_spot = math.exp(-((first_recall_sec - 305.0) / 75.0) ** 2)
        setup_score = (
            (180.0 if starter == 1054 else (-80.0 if starter == 1055 else 40.0))
            + (120.0 if keystone_id == 8230 else (80.0 if keystone_id == 8010 else -60.0))
            + (110.0 if first_max == "E" else -70.0)
            + (90.0 if buy_steelcaps else (50.0 if buy_armor else 0.0))
            + (75.0 if buy_antiheal else 0.0)
            + (95.0 if has_ignite else 20.0)
            + 210.0 * recall_sweet_spot
            - 1450.0 * overextend_penalty
            - 420.0 * gank_deaths_6
            - 260.0 * (gank_deaths_14 - gank_deaths_6)
            + rng.gauss(0.0, 380.0)
        )

        solo_kill_prob = max(0.05, min(0.75, 0.25 + setup_score / 2600.0))
        solo_kills_6 = 1 if rng.random() < solo_kill_prob * 0.45 else 0
        solo_kills_14 = solo_kills_6 + (1 if rng.random() < solo_kill_prob * 0.65 else 0)
        solo_deaths_6 = 1 if rng.random() < max(0.04, 0.22 - setup_score / 3200.0) else 0
        solo_deaths_14 = solo_deaths_6 + (1 if rng.random() < max(0.05, 0.25 - setup_score / 3000.0) else 0)

        plates_taken_14 = max(
            0,
            min(5, int(round(0.6 + max(0.0, setup_score) / 420.0 + solo_kills_14 * 0.6 + rng.gauss(0.0, 0.6)))),
        )
        plates_lost_14 = max(
            0,
            min(5, int(round(0.7 + max(0.0, -setup_score) / 450.0 + (solo_deaths_14 + gank_deaths_14) * 0.5 + rng.gauss(0.0, 0.6)))),
        )

        # Build per-minute frames 0..14
        frames: list[dict[str, Any]] = []
        cs_self = 0
        cs_opp = 0
        xp_self = 0
        xp_opp = 0
        gold_self = 500
        gold_opp = 500
        dmg_self = 0
        dmg_opp = 0

        for m in range(15):
            if m == 0:
                l_pos = 0.04
                opp_l_pos = 0.04
                l_dist = 80.0
            else:
                base_pos = early_push if m <= 4 else (mid_push if m <= 8 else late_push)
                l_pos = max(0.05, min(0.92, base_pos + rng.gauss(0.0, 0.045)))
                opp_l_pos = max(0.08, min(0.95, l_pos + rng.gauss(0.02, 0.03)))
                l_dist = abs(rng.gauss(180.0, 140.0))

                wave_cs = 7.4 if m <= 4 else 8.2
                cs_self += max(2, int(round(wave_cs + setup_score / 1800.0 + rng.gauss(0.0, 1.1))))
                cs_opp += max(2, int(round(wave_cs - setup_score / 2200.0 + rng.gauss(0.0, 1.1))))
                xp_gain_self = int(430 + max(-60.0, min(90.0, setup_score / 15.0 + rng.gauss(0, 35))))
                xp_gain_opp = int(430 - max(-60.0, min(90.0, setup_score / 18.0 + rng.gauss(0, 35))))
                xp_self += xp_gain_self
                xp_opp += xp_gain_opp

                g_gain_self = 210 + int(cs_self * 2.5) + (125 if (m == 10 and plates_taken_14 > 0) else 0)
                g_gain_opp = 210 + int(cs_opp * 2.5) + (125 if (m == 10 and plates_lost_14 > 0) else 0)
                gold_self += g_gain_self + int(max(0.0, setup_score) / 38.0)
                gold_opp += g_gain_opp + int(max(0.0, -setup_score) / 40.0)
                dmg_self += max(80, int(420 + rng.gauss(0, 140)))
                dmg_opp += max(80, int(440 + rng.gauss(0, 140)))

            if m == 6:
                gold_self += solo_kills_6 * 300
                gold_opp += (solo_deaths_6 + gank_deaths_6) * 300
            elif m == 14:
                gold_self += (solo_kills_14 - solo_kills_6) * 300 + plates_taken_14 * 125
                gold_opp += (solo_deaths_14 + gank_deaths_14 - solo_deaths_6 - gank_deaths_6) * 300 + plates_lost_14 * 125

            x, y = lane_progress_to_sr_xy(l_pos, team_id)
            if l_dist > 50.0:
                x = round(max(100.0, min(14700.0, x + rng.gauss(0, l_dist * 0.5))), 1)
                y = round(max(100.0, min(14700.0, y + rng.gauss(0, l_dist * 0.5))), 1)

            lvl_self = min(11, 1 + xp_self // 520)
            lvl_opp = min(11, 1 + xp_opp // 520)
            ej_dist = round(min_jg_dist + abs(rng.gauss(0.0, 900.0)), 1) if 3 <= m <= 8 else round(rng.uniform(3500.0, 9500.0), 1)
            aj_dist = round(rng.uniform(2200.0, 9200.0), 1)

            frames.append(
                {
                    "minute": m,
                    "x": x,
                    "y": y,
                    "lane_pos": round(l_pos, 4),
                    "lane_dist": round(l_dist, 1),
                    "opp_lane_pos": round(opp_l_pos, 4),
                    "cs": cs_self,
                    "opp_cs": cs_opp,
                    "cs_diff": cs_self - cs_opp,
                    "xp": xp_self,
                    "opp_xp": xp_opp,
                    "xp_diff": xp_self - xp_opp,
                    "gold": gold_self,
                    "opp_gold": gold_opp,
                    "gold_diff": gold_self - gold_opp,
                    "level": lvl_self,
                    "opp_level": lvl_opp,
                    "level_diff": lvl_self - lvl_opp,
                    "dmg_to_champs": dmg_self,
                    "opp_dmg_to_champs": dmg_opp,
                    "enemy_jg_dist": ej_dist,
                    "ally_jg_dist": aj_dist,
                }
            )

        f6, f10, f14 = frames[6], frames[10], frames[14]
        win_logit = 0.0014 * f14["gold_diff"] + 0.0005 * f14["xp_diff"] + rng.gauss(0.0, 0.85)
        win = 1 if (1.0 / (1.0 + math.exp(-win_logit))) > 0.5 else 0

        records.append(
            {
                "match_id": f"JP1_DEMO_{idx + 1:05d}",
                "patch": "16.24",
                "game_duration": int(rng.randint(1350, 2250)),
                "side": side,
                "win": win,
                "champion_id": int(champion_id),
                "opponent_champion_id": int(opponent_champion_id),
                "role": target_role,
                "keystone_id": keystone_id,
                "primary_style_id": 8000 if keystone_id == 8010 else (8200 if keystone_id == 8230 else 8400),
                "sub_style_id": 8400 if keystone_id != 8400 else 8000,
                "summoner_spells": spells,
                "has_ignite": has_ignite,
                "has_teleport": has_teleport,
                "has_ghost": has_ghost,
                "final_kills": solo_kills_14 + rng.randint(1, 5),
                "final_deaths": solo_deaths_14 + gank_deaths_14 + rng.randint(0, 4),
                "final_assists": rng.randint(2, 9),
                "starting_items": [starter, 2003],
                "starting_item_primary": starter,
                "skill_order_lv3": skill_lv3,
                "skill_order_lv6": skill_lv6,
                "first_max_skill": first_max,
                "q_points_lv6": q_pts_6,
                "e_points_lv6": e_pts_6,
                "solo_kills_6": solo_kills_6,
                "solo_deaths_6": solo_deaths_6,
                "gank_deaths_6": gank_deaths_6,
                "solo_kills_14": solo_kills_14,
                "solo_deaths_14": solo_deaths_14,
                "gank_deaths_14": gank_deaths_14,
                "plates_taken_14": plates_taken_14,
                "plates_lost_14": plates_lost_14,
                "first_tower_top_sec": round(rng.uniform(680.0, 835.0), 1) if plates_taken_14 >= 4 else None,
                "first_tower_top_side": "SELF" if plates_taken_14 >= 4 else None,
                "voidgrubs_team_14": rng.choices([0, 1, 2, 3], weights=[0.25, 0.25, 0.25, 0.25])[0],
                "first_shop_sec": first_recall_sec,
                "first_recall_sec": first_recall_sec,
                "first_recall_items": recall_items,
                "first_recall_boots": buy_boots,
                "first_recall_steelcaps": buy_steelcaps,
                "first_recall_armor": buy_armor,
                "first_recall_damage": buy_damage,
                "first_recall_antiheal": buy_antiheal,
                "first_recall_refillable": buy_refillable,
                "total_recalls_14": rng.choices([1, 2, 3], weights=[0.22, 0.56, 0.22])[0],
                "mean_lane_pos_m2_m4": round(sum(f["lane_pos"] for f in frames[2:5]) / 3.0, 4),
                "mean_lane_pos_m5_m8": round(sum(f["lane_pos"] for f in frames[5:9]) / 4.0, 4),
                "mean_lane_pos_m9_m14": round(sum(f["lane_pos"] for f in frames[9:15]) / 6.0, 4),
                "push_ratio_m2_m8": round(sum(1 for f in frames[2:9] if f["lane_pos"] > 0.52) / 7.0, 4),
                "pull_ratio_m2_m8": round(sum(1 for f in frames[2:9] if f["lane_pos"] < 0.48) / 7.0, 4),
                "min_enemy_jg_dist_m3_m6": round(min_jg_dist, 1),
                "enemy_jg_near_count_m3_m8": jg_near_cnt,
                "cs_diff_6": f6["cs_diff"],
                "xp_diff_6": f6["xp_diff"],
                "gold_diff_6": f6["gold_diff"],
                "cs_diff_10": f10["cs_diff"],
                "xp_diff_10": f10["xp_diff"],
                "gold_diff_10": f10["gold_diff"],
                "cs_diff_14": f14["cs_diff"],
                "xp_diff_14": f14["xp_diff"],
                "gold_diff_14": f14["gold_diff"],
                "has_14m": 1,
                "frames": frames,
            }
        )

    return records
