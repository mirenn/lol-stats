from __future__ import annotations

from pathlib import Path
from typing import Any

from lol_stats.collector import _infer_latest_patch_start_time, run_collect
from lol_stats.db import connect_db, init_db
from lol_stats.riot_client import RiotAPIError


def _make_full_payload(match_id: str, patch: str = "16.24.100.1") -> dict[str, Any]:
    blue_roles = [
        (1, 86, "TOP"),
        (2, 64, "JUNGLE"),
        (3, 157, "MIDDLE"),
        (4, 222, "BOTTOM"),
        (5, 412, "UTILITY"),
    ]
    red_roles = [
        (6, 122, "TOP"),
        (7, 64, "JUNGLE"),
        (8, 238, "MIDDLE"),
        (9, 51, "BOTTOM"),
        (10, 43, "UTILITY"),
    ]
    participants = []
    for pid, cid, role in blue_roles:
        participants.append(
            {
                "participantId": pid,
                "puuid": f"new-p-{pid}",
                "teamId": 100,
                "championId": cid,
                "teamPosition": role,
                "win": True,
                "kills": 5,
                "deaths": 2,
                "assists": 4,
                "item0": 3006,
                "item1": 3031,
                "item2": 3153,
                "item3": 0,
                "item4": 0,
                "item5": 0,
                "summoner1Id": 4,
                "summoner2Id": 14,
                "perks": {
                    "styles": [
                        {"description": "primaryStyle", "style": 8000, "selections": [{"perk": 8008}]},
                        {"description": "subStyle", "style": 8400, "selections": []},
                    ]
                },
            }
        )
    for pid, cid, role in red_roles:
        participants.append(
            {
                "participantId": pid,
                "puuid": f"new-p-{pid}",
                "teamId": 200,
                "championId": cid,
                "teamPosition": role,
                "win": False,
                "kills": 2,
                "deaths": 5,
                "assists": 2,
                "item0": 3006,
                "item1": 3031,
                "item2": 3153,
                "item3": 0,
                "item4": 0,
                "item5": 0,
                "summoner1Id": 4,
                "summoner2Id": 14,
                "perks": {
                    "styles": [
                        {"description": "primaryStyle", "style": 8000, "selections": [{"perk": 8008}]},
                        {"description": "subStyle", "style": 8400, "selections": []},
                    ]
                },
            }
        )
    return {
        "metadata": {"matchId": match_id},
        "info": {
            "gameVersion": patch,
            "queueId": 420,
            "gameCreation": 1700000000000,
            "gameDuration": 1800,
            "participants": participants,
            "teams": [],
        },
    }


class _StubRiotClient:
    def __init__(self, *, decrypt_fail_puuids: set[str], bad_400_puuids: set[str] | None = None) -> None:
        self.decrypt_fail_puuids = decrypt_fail_puuids
        self.bad_400_puuids = bad_400_puuids or set()
        self.reseeded = False

    def get_apex_league(self, tier: str) -> list[dict[str, Any]]:
        if tier == "CHALLENGER":
            self.reseeded = True
            return [{"puuid": "fresh-jp1-puuid", "leaguePoints": 900}]
        return []

    def get_division_entries(self, tier: str, division: str, page: int = 1) -> list[dict[str, Any]]:
        return []

    def get_match_ids(
        self,
        puuid: str,
        *,
        count: int = 20,
        start_time: int | None = None,
    ) -> list[str]:
        if puuid in self.decrypt_fail_puuids:
            raise RiotAPIError(400, f"Bad Request - Exception decrypting {puuid}")
        if puuid in self.bad_400_puuids:
            raise RiotAPIError(400, f"Bad Request - invalid player {puuid}")
        if puuid == "fresh-jp1-puuid":
            return ["JP1_900001"]
        if puuid == "valid-jp1-puuid":
            return ["JP1_900002"]
        return []

    def get_match(self, match_id: str) -> dict[str, Any] | None:
        return _make_full_payload(match_id)


def test_bulk_decrypt_400_purges_only_stale_seeds_and_reseeds(tmp_path: Path) -> None:
    conn = connect_db(tmp_path / "decrypt.db")
    init_db(conn)

    # 4 stale JP1 seeds (from old API key), 1 newer KR seed (must NOT be touched)
    stale_ts = 1700000000
    fresh_kr_ts = 1700050000
    with conn:
        for i in range(4):
            conn.execute(
                "INSERT INTO players(puuid, platform_region, tier, division, lp, seed_updated_at) VALUES (?, 'JP1', 'CHALLENGER', 'I', ?, ?)",
                (f"stale-jp1-{i}", 500 - i, stale_ts),
            )
        conn.execute(
            "INSERT INTO players(puuid, platform_region, tier, division, lp, seed_updated_at) VALUES (?, 'KR', 'CHALLENGER', 'I', 600, ?)",
            ("valid-kr-0", fresh_kr_ts),
        )

    client = _StubRiotClient(decrypt_fail_puuids={f"stale-jp1-{i}" for i in range(4)})
    stats = run_collect(
        conn,
        client,  # type: ignore[arg-type]
        platform_region="JP1",
        max_seconds=30,
        max_matches=5,
        seed_refresh_hours=24 * 365 * 100,  # would normally skip refresh
        lookback_days=0,
    )

    assert client.reseeded is True
    assert stats["seeded_players"] == 1
    assert stats["saved_matches"] == 1

    # Stale JP1 seeds purged; fresh JP1 seed and KR seed remain
    jp1_puuids = [
        r["puuid"]
        for r in conn.execute("SELECT puuid FROM players WHERE platform_region = 'JP1'").fetchall()
    ]
    kr_puuids = [
        r["puuid"]
        for r in conn.execute("SELECT puuid FROM players WHERE platform_region = 'KR'").fetchall()
    ]
    assert jp1_puuids == ["fresh-jp1-puuid"]
    assert kr_puuids == ["valid-kr-0"]
    conn.close()


def test_single_400_deletes_bad_puuid_and_continues(tmp_path: Path) -> None:
    conn = connect_db(tmp_path / "single400.db")
    init_db(conn)
    now_ts = 1800000000
    with conn:
        conn.execute(
            "INSERT INTO players(puuid, platform_region, tier, division, lp, seed_updated_at) VALUES ('bad-400-puuid', 'JP1', 'CHALLENGER', 'I', 900, ?)",
            (now_ts,),
        )
        conn.execute(
            "INSERT INTO players(puuid, platform_region, tier, division, lp, seed_updated_at) VALUES ('valid-jp1-puuid', 'JP1', 'CHALLENGER', 'I', 800, ?)",
            (now_ts,),
        )

    client = _StubRiotClient(decrypt_fail_puuids=set(), bad_400_puuids={"bad-400-puuid"})
    stats = run_collect(
        conn,
        client,  # type: ignore[arg-type]
        platform_region="JP1",
        max_seconds=30,
        max_matches=5,
        seed_refresh_hours=24 * 365 * 100,
        lookback_days=0,
    )

    assert client.reseeded is False
    assert stats["saved_matches"] == 1
    remaining = [
        r["puuid"]
        for r in conn.execute("SELECT puuid FROM players WHERE platform_region = 'JP1'").fetchall()
    ]
    assert remaining == ["valid-jp1-puuid"]
    conn.close()


def test_infer_latest_patch_start_time_tightens_after_threshold(tmp_path: Path) -> None:
    conn = connect_db(tmp_path / "patch_start.db")
    init_db(conn)
    now_ts = 1750000000
    floor_ts = now_ts - 14 * 86400

    assert _infer_latest_patch_start_time(conn, lookback_days=0, now_ts=now_ts) is None
    assert _infer_latest_patch_start_time(conn, lookback_days=14, now_ts=now_ts) == floor_ts

    # Fewer than min_patch_matches (50) -> falls back to lookback_days floor
    with conn:
        for i in range(10):
            conn.execute(
                "INSERT INTO matches(match_id, platform_region, patch, queue_id, game_creation, game_duration, match_tier) "
                "VALUES (?, 'JP1', '16.24', 420, ?, 1800, 'EMERALD')",
                (f"JP1_SMALL_{i}", (now_ts - 3 * 86400 + i) * 1000),
            )
    assert _infer_latest_patch_start_time(conn, lookback_days=14, now_ts=now_ts) == floor_ts

    # Once >= 50 matches exist, tightens to MIN(game_creation) - 12h
    min_gc_sec = now_ts - 3 * 86400
    with conn:
        for i in range(10, 55):
            conn.execute(
                "INSERT INTO matches(match_id, platform_region, patch, queue_id, game_creation, game_duration, match_tier) "
                "VALUES (?, 'JP1', '16.24', 420, ?, 1800, 'EMERALD')",
                (f"JP1_LARGE_{i}", (min_gc_sec + i) * 1000),
            )
    assert _infer_latest_patch_start_time(conn, lookback_days=14, now_ts=now_ts) == min_gc_sec - 43200
    conn.close()
