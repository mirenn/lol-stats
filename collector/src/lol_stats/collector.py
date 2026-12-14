from __future__ import annotations

from dataclasses import dataclass
import logging
import sqlite3
import time
from typing import Any

from .config import APEX_TIERS, DIVISION_TIERS, DIVISIONS, RANKED_SOLO_QUEUE_ID, VALID_ROLES
from .db import get_meta_kv, set_meta_kv
from .riot_client import RiotClient

logger = logging.getLogger(__name__)

MIN_MATCH_DURATION_SECONDS = 300  # Exclude remakes (< 5 minutes)


@dataclass(slots=True)
class ParsedParticipant:
    participant_id: int
    puuid: str
    team_id: int
    champion_id: int
    role: str
    opponent_champion_id: int | None
    win: int
    kills: int
    deaths: int
    assists: int
    item0: int
    item1: int
    item2: int
    item3: int
    item4: int
    item5: int
    summoner1_id: int
    summoner2_id: int
    keystone_id: int
    primary_style_id: int
    sub_style_id: int


@dataclass(slots=True)
class ParsedBan:
    team_id: int
    pick_turn: int
    champion_id: int


@dataclass(slots=True)
class ParsedMatch:
    match_id: str
    patch: str
    queue_id: int
    game_creation: int
    game_duration: int
    match_tier: str
    participants: list[ParsedParticipant]
    bans: list[ParsedBan]


def normalize_patch(game_version: str) -> str:
    """Convert Riot gameVersion like '16.12.582.1234' into '16.12'."""
    parts = str(game_version).split(".")
    if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
        return f"{int(parts[0])}.{int(parts[1])}"
    return "0.0"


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


def parse_match_payload(
    payload: dict[str, Any],
    *,
    known_tiers: dict[str, str] | None = None,
    discovered_tier: str | None = None,
) -> ParsedMatch | None:
    """Validate and extract compact relational rows from a match-v5 payload."""
    metadata = payload.get("metadata") or {}
    info = payload.get("info") or {}
    match_id = str(metadata.get("matchId") or "")
    if not match_id:
        return None

    queue_id = int(info.get("queueId") or 0)
    game_duration = int(info.get("gameDuration") or 0)
    if queue_id != RANKED_SOLO_QUEUE_ID or game_duration < MIN_MATCH_DURATION_SECONDS:
        return None

    raw_participants = info.get("participants") or []
    if len(raw_participants) != 10:
        return None

    valid_roles = set(VALID_ROLES)
    by_team_role: dict[tuple[int, str], int] = {}
    extracted: list[dict[str, Any]] = []

    for idx, p in enumerate(raw_participants, start=1):
        role = str(p.get("teamPosition") or "").upper()
        if role not in valid_roles:
            return None
        team_id = int(p.get("teamId") or 0)
        champ_id = int(p.get("championId") or 0)
        if team_id not in (100, 200) or champ_id <= 0:
            return None
        by_team_role[(team_id, role)] = champ_id
        extracted.append({"idx": idx, "raw": p, "role": role, "team_id": team_id})

    participants: list[ParsedParticipant] = []
    tier_votes: list[str] = []
    tiers_lookup = known_tiers or {}

    for entry in extracted:
        p = entry["raw"]
        puuid = str(p.get("puuid") or "")
        if puuid in tiers_lookup:
            tier_votes.append(tiers_lookup[puuid])

        team_id = entry["team_id"]
        enemy_team_id = 200 if team_id == 100 else 100
        opponent_champ_id = by_team_role.get((enemy_team_id, entry["role"]))
        keystone_id, primary_style_id, sub_style_id = _extract_rune_ids(p)

        participants.append(
            ParsedParticipant(
                participant_id=int(p.get("participantId") or entry["idx"]),
                puuid=puuid,
                team_id=team_id,
                champion_id=int(p["championId"]),
                role=entry["role"],
                opponent_champion_id=opponent_champ_id,
                win=1 if p.get("win") else 0,
                kills=int(p.get("kills") or 0),
                deaths=int(p.get("deaths") or 0),
                assists=int(p.get("assists") or 0),
                item0=int(p.get("item0") or 0),
                item1=int(p.get("item1") or 0),
                item2=int(p.get("item2") or 0),
                item3=int(p.get("item3") or 0),
                item4=int(p.get("item4") or 0),
                item5=int(p.get("item5") or 0),
                summoner1_id=int(p.get("summoner1Id") or 0),
                summoner2_id=int(p.get("summoner2Id") or 0),
                keystone_id=keystone_id,
                primary_style_id=primary_style_id,
                sub_style_id=sub_style_id,
            )
        )

    bans: list[ParsedBan] = []
    for team in info.get("teams") or []:
        team_id = int(team.get("teamId") or 0)
        for ban in team.get("bans") or []:
            champ_id = int(ban.get("championId") or -1)
            if champ_id > 0:
                bans.append(
                    ParsedBan(
                        team_id=team_id,
                        pick_turn=int(ban.get("pickTurn") or 0),
                        champion_id=champ_id,
                    )
                )

    match_tier = tier_votes[0] if tier_votes else (discovered_tier or "EMERALD")

    return ParsedMatch(
        match_id=match_id,
        patch=normalize_patch(str(info.get("gameVersion") or "")),
        queue_id=queue_id,
        game_creation=int(info.get("gameCreation") or 0),
        game_duration=game_duration,
        match_tier=match_tier,
        participants=participants,
        bans=bans,
    )


def save_parsed_match(conn: sqlite3.Connection, parsed: ParsedMatch) -> None:
    """Persist a parsed match, its participants, and bans transactionally."""
    with conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO matches(
                match_id, patch, queue_id, game_creation, game_duration, match_tier
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                parsed.match_id,
                parsed.patch,
                parsed.queue_id,
                parsed.game_creation,
                parsed.game_duration,
                parsed.match_tier,
            ),
        )
        conn.execute(
            "DELETE FROM match_participants WHERE match_id = ?", (parsed.match_id,)
        )
        conn.execute("DELETE FROM match_bans WHERE match_id = ?", (parsed.match_id,))

        conn.executemany(
            """
            INSERT INTO match_participants(
                match_id, participant_id, puuid, team_id, champion_id, role,
                opponent_champion_id, win, kills, deaths, assists,
                item0, item1, item2, item3, item4, item5,
                summoner1_id, summoner2_id, keystone_id, primary_style_id, sub_style_id
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    parsed.match_id,
                    p.participant_id,
                    p.puuid,
                    p.team_id,
                    p.champion_id,
                    p.role,
                    p.opponent_champion_id,
                    p.win,
                    p.kills,
                    p.deaths,
                    p.assists,
                    p.item0,
                    p.item1,
                    p.item2,
                    p.item3,
                    p.item4,
                    p.item5,
                    p.summoner1_id,
                    p.summoner2_id,
                    p.keystone_id,
                    p.primary_style_id,
                    p.sub_style_id,
                )
                for p in parsed.participants
            ],
        )

        if parsed.bans:
            conn.executemany(
                """
                INSERT OR IGNORE INTO match_bans(match_id, team_id, pick_turn, champion_id)
                VALUES (?, ?, ?, ?)
                """,
                [(parsed.match_id, b.team_id, b.pick_turn, b.champion_id) for b in parsed.bans],
            )


def _refresh_player_seeds(
    conn: sqlite3.Connection,
    client: RiotClient,
    *,
    deadline: float,
    seed_refresh_hours: int,
    max_pages_per_division: int | None,
) -> int:
    now_ts = int(time.time())
    row = conn.execute("SELECT MAX(seed_updated_at) AS latest FROM players").fetchone()
    latest_seed = int(row["latest"] or 0) if row else 0
    if latest_seed > 0 and (now_ts - latest_seed) < seed_refresh_hours * 3600:
        return 0

    inserted = 0
    for tier in APEX_TIERS:
        if time.monotonic() >= deadline:
            break
        logger.info("Seeding players from %s...", tier)
        entries = client.get_apex_league(tier)
        rows = [
            (
                entry["puuid"],
                tier,
                "I",
                int(entry.get("leaguePoints") or 0),
                now_ts,
            )
            for entry in entries
            if entry.get("puuid")
        ]
        if rows:
            with conn:
                conn.executemany(
                    """
                    INSERT INTO players(puuid, tier, division, lp, seed_updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(puuid) DO UPDATE SET
                        tier = excluded.tier,
                        division = excluded.division,
                        lp = excluded.lp,
                        seed_updated_at = excluded.seed_updated_at
                    """,
                    rows,
                )
            inserted += len(rows)

    for tier in DIVISION_TIERS:
        for division in DIVISIONS:
            page = 1
            logger.info("Seeding players from %s %s...", tier, division)
            while time.monotonic() < deadline:
                if max_pages_per_division is not None and page > max_pages_per_division:
                    break
                entries = client.get_division_entries(tier, division, page=page)
                if not entries:
                    break
                rows = [
                    (
                        entry["puuid"],
                        tier,
                        division,
                        int(entry.get("leaguePoints") or 0),
                        now_ts,
                    )
                    for entry in entries
                    if entry.get("puuid")
                ]
                if rows:
                    with conn:
                        conn.executemany(
                            """
                            INSERT INTO players(puuid, tier, division, lp, seed_updated_at)
                            VALUES (?, ?, ?, ?, ?)
                            ON CONFLICT(puuid) DO UPDATE SET
                                tier = excluded.tier,
                                division = excluded.division,
                                lp = excluded.lp,
                                seed_updated_at = excluded.seed_updated_at
                            """,
                            rows,
                        )
                    inserted += len(rows)
                if len(entries) < 200:
                    break
                page += 1

    logger.info("Seeded %d players total", inserted)
    return inserted


def _enqueue_matches_from_players(
    conn: sqlite3.Connection,
    client: RiotClient,
    *,
    deadline: float,
    player_batch_size: int = 30,
) -> int:
    rows = conn.execute(
        """
        SELECT puuid, tier, latest_match_timestamp
        FROM players
        ORDER BY matches_checked_at ASC, lp DESC
        LIMIT ?
        """,
        (player_batch_size,),
    ).fetchall()

    enqueued = 0
    checked = 0
    now_ts = int(time.time())
    for row in rows:
        if time.monotonic() >= deadline:
            break
        checked += 1
        puuid = row["puuid"]
        tier = row["tier"]
        start_time = int(row["latest_match_timestamp"] or 0)
        match_ids = client.get_match_ids(
            puuid,
            count=20,
            start_time=start_time if start_time > 0 else None,
        )
        if match_ids:
            with conn:
                cur = conn.executemany(
                    """
                    INSERT OR IGNORE INTO match_queue(match_id, status, discovered_tier, added_at)
                    VALUES (?, 'pending', ?, ?)
                    """,
                    [(mid, tier, now_ts) for mid in match_ids],
                )
                enqueued += cur.rowcount
        with conn:
            conn.execute(
                "UPDATE players SET matches_checked_at = ? WHERE puuid = ?",
                (now_ts, puuid),
            )
    logger.info("Checked %d players, enqueued %d new matches", checked, enqueued)
    return enqueued


def purge_mock_matches(conn: sqlite3.Connection) -> int:
    """Remove synthetic JP1_MOCK_* matches and mark dataset as live data."""
    with conn:
        cur = conn.execute("DELETE FROM matches WHERE match_id LIKE 'JP1_MOCK_%'")
        deleted = cur.rowcount
    set_meta_kv(conn, "is_sample_data", "0")
    return deleted


def run_collect(
    conn: sqlite3.Connection,
    client: RiotClient,
    *,
    max_seconds: int = 900,
    max_matches: int = 1000,
    seed_refresh_hours: int = 24,
    max_pages_per_division: int | None = 3,
    player_batch_size: int = 25,
) -> dict[str, int]:
    """Run resumable Emerald+ collection within time and match count budgets."""
    deadline = time.monotonic() + max_seconds
    mock_purged = get_meta_kv(conn, "is_sample_data", "0") != "1"

    seeded_players = _refresh_player_seeds(
        conn,
        client,
        deadline=deadline,
        seed_refresh_hours=seed_refresh_hours,
        max_pages_per_division=max_pages_per_division,
    )

    known_tiers = {
        r["puuid"]: r["tier"]
        for r in conn.execute("SELECT puuid, tier FROM players").fetchall()
    }

    enqueued_total = 0
    saved_matches = 0
    skipped_matches = 0

    while saved_matches < max_matches and time.monotonic() < deadline:
        pending = conn.execute(
            """
            SELECT match_id, discovered_tier
            FROM match_queue
            WHERE status = 'pending'
            ORDER BY added_at ASC
            LIMIT 50
            """
        ).fetchall()

        if not pending:
            newly_enqueued = _enqueue_matches_from_players(
                conn,
                client,
                deadline=deadline,
                player_batch_size=player_batch_size,
            )
            enqueued_total += newly_enqueued
            if newly_enqueued == 0:
                break
            continue

        for row in pending:
            if saved_matches >= max_matches or time.monotonic() >= deadline:
                break
            match_id = row["match_id"]
            now_ts = int(time.time())
            payload = client.get_match(match_id)
            if payload is None:
                with conn:
                    conn.execute(
                        "UPDATE match_queue SET status = 'skipped', processed_at = ?, error_msg = '404' WHERE match_id = ?",
                        (now_ts, match_id),
                    )
                skipped_matches += 1
                continue

            parsed = parse_match_payload(
                payload,
                known_tiers=known_tiers,
                discovered_tier=row["discovered_tier"],
            )
            if parsed is None:
                with conn:
                    conn.execute(
                        "UPDATE match_queue SET status = 'skipped', processed_at = ?, error_msg = 'filtered' WHERE match_id = ?",
                        (now_ts, match_id),
                    )
                skipped_matches += 1
                continue

            if not mock_purged:
                purged = purge_mock_matches(conn)
                if purged > 0:
                    logger.info(
                        "Purged %d synthetic mock matches before saving live data",
                        purged,
                    )
                mock_purged = True

            save_parsed_match(conn, parsed)
            match_ts_sec = parsed.game_creation // 1000
            with conn:
                conn.execute(
                    "UPDATE match_queue SET status = 'done', processed_at = ? WHERE match_id = ?",
                    (now_ts, match_id),
                )
                if match_ts_sec > 0:
                    conn.executemany(
                        "UPDATE players SET latest_match_timestamp = MAX(latest_match_timestamp, ?) WHERE puuid = ?",
                        [(match_ts_sec, p.puuid) for p in parsed.participants],
                    )
            saved_matches += 1
            if saved_matches % 10 == 0:
                logger.info(
                    "Saved %d/%d matches (skipped=%d)",
                    saved_matches,
                    max_matches,
                    skipped_matches,
                )

    return {
        "seeded_players": seeded_players,
        "enqueued_matches": enqueued_total,
        "saved_matches": saved_matches,
        "skipped_matches": skipped_matches,
    }
