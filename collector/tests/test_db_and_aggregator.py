from __future__ import annotations

import json
from pathlib import Path

from lol_stats.aggregator import aggregate_to_json, classify_champion_profile
from lol_stats.collector import (
    ParsedBan,
    ParsedMatch,
    ParsedParticipant,
    purge_mock_matches,
    save_parsed_match,
)
from lol_stats.db import cleanup_old_patches, connect_db, get_meta_kv, init_db, set_meta_kv
from lol_stats.ddragon import build_minimal_test_assets, classify_items


def _make_match(
    match_id: str,
    patch: str,
    blue_mid_win: int,
    *,
    yasuo_items: tuple[int, int, int, int] = (3006, 3031, 3153, 1038),
    duplicate_ban_champ: int = 238,
) -> ParsedMatch:
    participants = [
        ParsedParticipant(
            participant_id=1,
            puuid=f"{match_id}-1",
            team_id=100,
            champion_id=157,
            role="MIDDLE",
            opponent_champion_id=238,
            win=blue_mid_win,
            kills=8,
            deaths=4,
            assists=5,
            item0=yasuo_items[0],
            item1=yasuo_items[1],
            item2=yasuo_items[2],
            item3=yasuo_items[3],
            item4=0,
            item5=0,
            summoner1_id=14,
            summoner2_id=4,
            keystone_id=8008,
            primary_style_id=8000,
            sub_style_id=8400,
        ),
        ParsedParticipant(
            participant_id=2,
            puuid=f"{match_id}-2",
            team_id=200,
            champion_id=238,
            role="MIDDLE",
            opponent_champion_id=157,
            win=1 - blue_mid_win,
            kills=5,
            deaths=6,
            assists=3,
            item0=3020,
            item1=3078,
            item2=6673,
            item3=0,
            item4=0,
            item5=0,
            summoner1_id=4,
            summoner2_id=14,
            keystone_id=8112,
            primary_style_id=8100,
            sub_style_id=8000,
        ),
    ]
    bans = [
        ParsedBan(team_id=100, pick_turn=1, champion_id=duplicate_ban_champ),
        ParsedBan(team_id=200, pick_turn=6, champion_id=duplicate_ban_champ),
    ]
    return ParsedMatch(
        match_id=match_id,
        patch=patch,
        queue_id=420,
        game_creation=1700000000000,
        game_duration=1800,
        match_tier="EMERALD",
        participants=participants,
        bans=bans,
    )


def test_classify_items_filters_components_and_consumables() -> None:
    raw = {
        "1001": {"name": "ブーツ", "tags": ["Boots"], "gold": {"total": 300, "purchasable": True}, "into": ["3006"]},
        "3006": {"name": "バーサーカー ブーツ", "tags": ["Boots"], "from": ["1001"], "gold": {"total": 1100, "purchasable": True}, "depth": 2},
        "1038": {"name": "B.F. ソード", "tags": ["Damage"], "gold": {"total": 1300, "purchasable": True}, "into": ["3031"]},
        "3031": {"name": "インフィニティ エッジ", "tags": ["Damage"], "from": ["1038"], "gold": {"total": 3600, "purchasable": True}, "depth": 3},
        "2003": {"name": "体力ポーション", "tags": ["Consumable"], "gold": {"total": 50, "purchasable": True}},
        "7031": {"name": "オーン強化IE", "tags": ["Damage"], "from": ["3031"], "requiredAlly": "Ornn", "gold": {"total": 3600, "purchasable": False}},
    }
    classified, aliases = classify_items(raw)

    assert 2003 not in classified
    assert classified[1001]["isBoots"] is False
    assert classified[3006]["isBoots"] is True
    assert classified[1038]["isCompleted"] is False
    assert classified[3031]["isCompleted"] is True
    assert aliases[7031] == 3031


def test_aggregate_computes_exact_rates_and_dedupes_bans(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    out_dir = tmp_path / "out"
    conn = connect_db(db_path)
    init_db(conn)
    assets = build_minimal_test_assets()

    # 2 matches on patch 16.12: Yasuo wins 1, loses 1 (50% WR); Zed banned by BOTH teams in both matches (100% banRate, not 200%!)
    save_parsed_match(conn, _make_match("JP1_1", "16.12", 1, yasuo_items=(3006, 7031, 3153, 1038)))
    save_parsed_match(conn, _make_match("JP1_2", "16.12", 0, yasuo_items=(3006, 3031, 3153, 1038)))
    # 1 match on older patch 16.10
    save_parsed_match(conn, _make_match("JP1_3", "16.10", 1))

    meta = aggregate_to_json(conn, assets, out_dir)
    assert meta["latestPatch"] == "16.12"
    assert meta["patches"] == ["16.12", "16.10"]

    summary = json.loads((out_dir / "16.12" / "summary.json").read_text(encoding="utf-8"))
    assert summary["totalMatches"] == 2
    zed_row = next(r for r in summary["rows"] if r["championId"] == 238)
    assert zed_row["banRate"] == 100.0
    assert zed_row["winRate"] == 50.0

    yasuo_detail = json.loads(
        (out_dir / "16.12" / "champions" / "157.json").read_text(encoding="utf-8")
    )
    mid = yasuo_detail["roles"]["MIDDLE"]
    assert mid["games"] == 2
    assert mid["winRate"] == 50.0
    assert mid["spells"][0]["spellIds"] == [4, 14]
    # Component 1038 (B.F. Sword) excluded; Ornn alias 7031 mapped to 3031
    assert [i["itemId"] for i in mid["items"]] == [3153, 3031] or set(
        i["itemId"] for i in mid["items"]
    ) == {3031, 3153}
    assert mid["coreBuilds"][0]["itemIds"] == [3031, 3153]
    assert mid["matchups"][0]["opponentChampionId"] == 238

    # Lane-opponent specific build breakdown (compact `[*key, games, wins]` rows)
    vs_zed = mid["matchupBuilds"]["238"]
    assert vs_zed["g"] == 2 and vs_zed["w"] == 1
    assert vs_zed["s"][0] == [4, 14, 2, 1]
    assert {row[0] for row in vs_zed["i"]} == {3031, 3153}
    assert vs_zed["c"][0][:2] == [3031, 3153]
    assert all(row[-2] >= row[-1] for row in vs_zed["r"] + vs_zed["b"])

    conn.close()


def test_cleanup_old_patches_keeps_latest_n(tmp_path: Path) -> None:
    db_path = tmp_path / "cleanup.db"
    conn = connect_db(db_path)
    init_db(conn)

    save_parsed_match(conn, _make_match("M1", "16.9", 1))
    save_parsed_match(conn, _make_match("M2", "16.10", 1))
    save_parsed_match(conn, _make_match("M3", "16.11", 1))
    save_parsed_match(conn, _make_match("M4", "16.12", 1))

    result = cleanup_old_patches(conn, keep_patches=2)
    assert result["deleted_matches"] == 2

    remaining = [
        r["patch"]
        for r in conn.execute("SELECT patch FROM matches ORDER BY patch").fetchall()
    ]
    assert set(remaining) == {"16.11", "16.12"}
    conn.close()


def test_purge_mock_matches_removes_only_mock_rows(tmp_path: Path) -> None:
    db_path = tmp_path / "purge.db"
    conn = connect_db(db_path)
    init_db(conn)

    set_meta_kv(conn, "is_sample_data", "1")
    save_parsed_match(conn, _make_match("JP1_MOCK_16_12_000001", "16.12", 1))
    save_parsed_match(conn, _make_match("JP1_555000111", "16.12", 1))

    deleted = purge_mock_matches(conn)
    assert deleted == 1
    assert get_meta_kv(conn, "is_sample_data") == "0"

    remaining_ids = [
        r["match_id"] for r in conn.execute("SELECT match_id FROM matches").fetchall()
    ]
    assert remaining_ids == ["JP1_555000111"]
    conn.close()


def _make_full_5v5_match(match_id: str, patch: str, blue_win: int) -> ParsedMatch:
    # Blue: Garen(86 TOP), LeeSin(64 JG), Ahri(103 MID), Jinx(222 BOT), Thresh(412 SUP)
    # Red (4 AD + 2 Tanks -> heavy_ad + tanky + assassin): Darius(122 TOP), LeeSin(64 JG), Zed(238 MID), Caitlyn(51 BOT), Thresh(412 SUP)
    blue = [
        (1, 86, "TOP", 122, 3047, 3078),
        (2, 64, "JUNGLE", 64, 3047, 3078),
        (3, 103, "MIDDLE", 238, 3020, 3153),
        (4, 222, "BOTTOM", 51, 3006, 3031),
        (5, 412, "UTILITY", 412, 3047, 6673),
    ]
    red = [
        (6, 122, "TOP", 86, 3047, 3078),
        (7, 64, "JUNGLE", 64, 3047, 3078),
        (8, 238, "MIDDLE", 103, 3006, 3153),
        (9, 51, "BOTTOM", 222, 3006, 3031),
        (10, 412, "UTILITY", 412, 3047, 6673),
    ]
    participants: list[ParsedParticipant] = []
    for pid, cid, role, opp, boot, item in blue:
        participants.append(
            ParsedParticipant(
                participant_id=pid,
                puuid=f"{match_id}-b{pid}",
                team_id=100,
                champion_id=cid,
                role=role,
                opponent_champion_id=opp,
                win=blue_win,
                kills=5,
                deaths=3,
                assists=8,
                item0=boot,
                item1=item,
                item2=0,
                item3=0,
                item4=0,
                item5=0,
                summoner1_id=4,
                summoner2_id=7,
                keystone_id=8008,
                primary_style_id=8000,
                sub_style_id=8400,
            )
        )
    for pid, cid, role, opp, boot, item in red:
        participants.append(
            ParsedParticipant(
                participant_id=pid,
                puuid=f"{match_id}-r{pid}",
                team_id=200,
                champion_id=cid,
                role=role,
                opponent_champion_id=opp,
                win=1 - blue_win,
                kills=4,
                deaths=5,
                assists=4,
                item0=boot,
                item1=item,
                item2=0,
                item3=0,
                item4=0,
                item5=0,
                summoner1_id=4,
                summoner2_id=14,
                keystone_id=8010,
                primary_style_id=8000,
                sub_style_id=8400,
            )
        )
    return ParsedMatch(
        match_id=match_id,
        patch=patch,
        queue_id=420,
        game_creation=1700000000000,
        game_duration=1800,
        match_tier="EMERALD",
        participants=participants,
        bans=[],
    )


def test_aggregate_bot_duos_draft_matrix_and_vs_comp_builds(tmp_path: Path) -> None:
    db_path = tmp_path / "comp.db"
    out_dir = tmp_path / "out"
    conn = connect_db(db_path)
    init_db(conn)
    assets = build_minimal_test_assets()

    save_parsed_match(conn, _make_full_5v5_match("JP1_FULL_1", "16.24", 1))
    aggregate_to_json(conn, assets, out_dir)

    bot_duos = json.loads((out_dir / "16.24" / "bot_duos.json").read_text(encoding="utf-8"))
    assert len(bot_duos["duos"]) == 2
    jinx_thresh = next(d for d in bot_duos["duos"] if d["adcId"] == 222 and d["supId"] == 412)
    assert jinx_thresh["winRate"] == 100.0
    assert jinx_thresh["games"] == 1
    assert "synergyDelta" in jinx_thresh

    jinx_detail = json.loads((out_dir / "16.24" / "champions" / "222.json").read_text(encoding="utf-8"))
    jinx_bot = jinx_detail["roles"]["BOTTOM"]
    assert jinx_bot["synergies"][0]["partnerId"] == 412

    garen_detail = json.loads((out_dir / "16.24" / "champions" / "86.json").read_text(encoding="utf-8"))
    garen_top = garen_detail["roles"]["TOP"]
    assert "heavy_ad" in garen_top["vsCompBuilds"]
    assert "tanky" in garen_top["vsCompBuilds"]
    assert garen_top["vsCompBuilds"]["heavy_ad"]["boots"][0]["itemId"] == 3047
    assert garen_top["vsCompBuilds"]["heavy_ad"]["items"][0]["itemId"] == 3078

    draft_matrix = json.loads((out_dir / "16.24" / "draft_matrix.json").read_text(encoding="utf-8"))
    garen_entry = next(
        e for e in draft_matrix["entries"] if e["championId"] == 86 and e["role"] == "TOP"
    )
    assert [122, 1, 1] in garen_entry["vsLane"]
    assert [238, 1, 1] in garen_entry["vsEnemy"]
    assert [222, 1, 1] in garen_entry["withAlly"]

    conn.close()


def test_init_db_migrates_legacy_schema_and_backfills_regions(tmp_path: Path) -> None:
    import sqlite3

    db_path = tmp_path / "legacy.db"
    raw_conn = sqlite3.connect(str(db_path))
    raw_conn.executescript(
        """
        CREATE TABLE players (
            puuid TEXT PRIMARY KEY,
            tier TEXT NOT NULL,
            division TEXT NOT NULL,
            lp INTEGER NOT NULL DEFAULT 0,
            seed_updated_at INTEGER NOT NULL,
            matches_checked_at INTEGER NOT NULL DEFAULT 0,
            latest_match_timestamp INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE match_queue (
            match_id TEXT PRIMARY KEY,
            status TEXT NOT NULL DEFAULT 'pending',
            discovered_tier TEXT,
            added_at INTEGER NOT NULL,
            processed_at INTEGER,
            error_msg TEXT
        );
        CREATE TABLE matches (
            match_id TEXT PRIMARY KEY,
            patch TEXT NOT NULL,
            queue_id INTEGER NOT NULL,
            game_creation INTEGER NOT NULL,
            game_duration INTEGER NOT NULL,
            match_tier TEXT NOT NULL
        );
        INSERT INTO matches VALUES ('JP1_100', '16.24', 420, 1700000000000, 1800, 'EMERALD');
        INSERT INTO matches VALUES ('KR_200', '16.24', 420, 1700000000000, 1800, 'DIAMOND');
        INSERT INTO match_queue VALUES ('EUW1_300', 'pending', 'EMERALD', 1700000000, NULL, NULL);
        """
    )
    raw_conn.commit()
    raw_conn.close()

    conn = connect_db(db_path)
    init_db(conn)

    match_regions = dict(
        conn.execute("SELECT match_id, platform_region FROM matches").fetchall()
    )
    assert match_regions == {"JP1_100": "JP1", "KR_200": "KR"}

    queue_region = conn.execute(
        "SELECT platform_region FROM match_queue WHERE match_id = 'EUW1_300'"
    ).fetchone()["platform_region"]
    assert queue_region == "EUW1"
    conn.close()


def test_multi_region_aggregation_and_six_patch_cleanup(tmp_path: Path) -> None:
    db_path = tmp_path / "multiregion.db"
    out_dir = tmp_path / "out"
    conn = connect_db(db_path)
    init_db(conn)
    assets = build_minimal_test_assets()

    # 8 patches to verify default cleanup keeps 6
    for minor in range(17, 25):
        save_parsed_match(conn, _make_match(f"JP1_P{minor}", f"16.{minor}", 1))
    # Additional KR and EUW1 matches on latest patch 16.24
    save_parsed_match(conn, _make_match("KR_1", "16.24", 0))
    save_parsed_match(conn, _make_match("EUW1_1", "16.24", 0))

    cleanup_res = cleanup_old_patches(conn)
    assert cleanup_res["deleted_matches"] == 2
    assert cleanup_res["kept_patches"] == 6

    # Multi-region mock purge check
    set_meta_kv(conn, "is_sample_data", "1")
    save_parsed_match(conn, _make_match("KR_MOCK_16_24_000001", "16.24", 1))
    save_parsed_match(conn, _make_match("NA1_MOCK_16_24_000002", "16.24", 1))
    assert purge_mock_matches(conn) == 2

    meta = aggregate_to_json(conn, assets, out_dir)
    assert meta["region"] == "ALL"
    assert meta["regions"] == ["ALL", "JP1", "KR", "EUW1"]
    assert meta["totalMatchesByPatchAndRegion"]["16.24"] == {
        "ALL": 3,
        "JP1": 1,
        "KR": 1,
        "EUW1": 1,
    }

    all_summary = json.loads((out_dir / "16.24" / "summary.json").read_text(encoding="utf-8"))
    assert all_summary["region"] == "ALL"
    assert all_summary["totalMatches"] == 3
    all_yasuo = next(r for r in all_summary["rows"] if r["championId"] == 157)
    assert all_yasuo["winRate"] == 33.33

    kr_summary = json.loads(
        (out_dir / "16.24" / "regions" / "KR" / "summary.json").read_text(encoding="utf-8")
    )
    assert kr_summary["region"] == "KR"
    assert kr_summary["totalMatches"] == 1
    kr_yasuo = next(r for r in kr_summary["rows"] if r["championId"] == 157)
    assert kr_yasuo["winRate"] == 0.0

    conn.close()


def test_classify_champion_profile_overrides() -> None:
    gwen = classify_champion_profile(
        {"key": "Gwen", "tags": ["Fighter"], "info": {"attack": 7, "defense": 4, "magic": 5}}
    )
    assert gwen["damageType"] == "AP"

    qiyana = classify_champion_profile(
        {"key": "Qiyana", "tags": ["Assassin"], "info": {"attack": 0, "defense": 2, "magic": 4}}
    )
    assert qiyana["damageType"] == "AD"
    assert qiyana["isAssassin"] is True

    belveth = classify_champion_profile(
        {"key": "Belveth", "tags": ["Fighter"], "info": {"attack": 4, "defense": 2, "magic": 7}}
    )
    assert belveth["damageType"] == "AD"

    tf = classify_champion_profile(
        {"key": "TwistedFate", "tags": ["Mage", "Marksman"], "info": {"attack": 6, "defense": 2, "magic": 6}}
    )
    assert tf["damageType"] == "AP"


def test_matchup_smoothed_win_rate_downweights_tiny_sample_flukes(tmp_path: Path) -> None:
    db_path = tmp_path / "smooth.db"
    out_dir = tmp_path / "out"
    conn = connect_db(db_path)
    init_db(conn)
    assets = build_minimal_test_assets()

    def _custom_mid_match(match_id: str, opp_id: int, win: int) -> ParsedMatch:
        participants = [
            ParsedParticipant(
                participant_id=1,
                puuid=f"{match_id}-1",
                team_id=100,
                champion_id=157,
                role="MIDDLE",
                opponent_champion_id=opp_id,
                win=win,
                kills=5,
                deaths=5,
                assists=5,
                item0=3006,
                item1=3031,
                item2=3153,
                item3=0,
                item4=0,
                item5=0,
                summoner1_id=4,
                summoner2_id=14,
                keystone_id=8008,
                primary_style_id=8000,
                sub_style_id=8400,
            ),
            ParsedParticipant(
                participant_id=2,
                puuid=f"{match_id}-2",
                team_id=200,
                champion_id=opp_id,
                role="MIDDLE",
                opponent_champion_id=157,
                win=1 - win,
                kills=5,
                deaths=5,
                assists=5,
                item0=3020,
                item1=3078,
                item2=0,
                item3=0,
                item4=0,
                item5=0,
                summoner1_id=4,
                summoner2_id=14,
                keystone_id=8112,
                primary_style_id=8100,
                sub_style_id=8000,
            ),
        ]
        return ParsedMatch(
            match_id=match_id,
            patch="16.24",
            queue_id=420,
            game_creation=1700000000000,
            game_duration=1800,
            match_tier="EMERALD",
            participants=participants,
            bans=[],
        )

    # 3 losses vs Zed (238): 0/3 (0.0% raw)
    for i in range(3):
        save_parsed_match(conn, _custom_mid_match(f"JP1_ZED_{i}", 238, 0))
    # 2 wins, 13 losses vs Ahri (103): 2/15 (13.33% raw)
    for i in range(15):
        save_parsed_match(conn, _custom_mid_match(f"JP1_AHRI_{i}", 103, 1 if i < 2 else 0))

    aggregate_to_json(conn, assets, out_dir)
    yasuo_detail = json.loads(
        (out_dir / "16.24" / "champions" / "157.json").read_text(encoding="utf-8")
    )
    matchups = {
        m["opponentChampionId"]: m
        for m in yasuo_detail["roles"]["MIDDLE"]["matchups"]
    }
    assert 238 in matchups and 103 in matchups
    assert "smoothedWinRate" in matchups[238]
    assert "smoothedWinRate" in matchups[103]
    # Larger-sample losing matchup (2/15) must rank worse (lower smoothedWinRate) than 0/3 fluke
    assert matchups[103]["smoothedWinRate"] < matchups[238]["smoothedWinRate"]
    conn.close()
