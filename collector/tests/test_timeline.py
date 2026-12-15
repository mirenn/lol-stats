from __future__ import annotations

import json
from pathlib import Path
import time

from lol_stats.cli import main as cli_main
from lol_stats.riot_client import platform_to_regional
from lol_stats.timeline import (
    collect_matchup_timelines,
    generate_synthetic_matchup_dataset,
    lane_progress_to_sr_xy,
    parse_matchup_timeline,
    project_top_lane_position,
    resolve_champion_id,
)


def test_platform_to_regional_and_champion_resolution() -> None:
    assert platform_to_regional("jp1") == "asia"
    assert platform_to_regional("KR") == "asia"
    assert platform_to_regional("na1") == "americas"
    assert platform_to_regional("euw1") == "europe"
    assert platform_to_regional("sg2") == "sea"

    assert resolve_champion_id("Garen") == 86
    assert resolve_champion_id("ガレン") == 86
    assert resolve_champion_id("Ambessa") == 799
    assert resolve_champion_id("アンベッサ") == 799
    assert resolve_champion_id("86") == 86


def test_top_lane_projection_symmetry() -> None:
    blue_t1_s, blue_dist = project_top_lane_position(981.0, 10441.0, team_id=100)
    red_t1_s, red_dist = project_top_lane_position(4318.0, 13875.0, team_id=200)
    assert blue_dist < 5.0
    assert red_dist < 5.0
    assert 0.30 <= blue_t1_s <= 0.44
    assert 0.30 <= red_t1_s <= 0.44

    center_blue_s, center_dist = project_top_lane_position(2350.0, 12950.0, team_id=100)
    center_red_s, _ = project_top_lane_position(2350.0, 12950.0, team_id=200)
    assert center_dist < 5.0
    assert abs((center_blue_s + center_red_s) - 1.0) < 1e-3

    rx, ry = lane_progress_to_sr_xy(0.50, team_id=100)
    roundtrip_s, roundtrip_dist = project_top_lane_position(rx, ry, team_id=100)
    assert roundtrip_dist < 5.0
    assert abs(roundtrip_s - 0.50) < 1e-3


def _build_mock_match_and_timeline() -> tuple[dict, dict]:
    def _p(pid: int, team_id: int, cid: int, role: str, win: bool) -> dict:
        return {
            "participantId": pid,
            "puuid": f"puuid-{pid}",
            "teamId": team_id,
            "championId": cid,
            "teamPosition": role,
            "win": win,
            "kills": 4 if pid == 1 else 2,
            "deaths": 2 if pid == 1 else 4,
            "assists": 5,
            "summoner1Id": 14,
            "summoner2Id": 4,
            "perks": {
                "styles": [
                    {"description": "primaryStyle", "style": 8000, "selections": [{"perk": 8010}]},
                    {"description": "subStyle", "style": 8400, "selections": []},
                ]
            },
        }

    match_payload = {
        "metadata": {"matchId": "KR_999001"},
        "info": {
            "gameVersion": "16.24.100.1",
            "queueId": 420,
            "gameDuration": 1680,
            "participants": [
                _p(1, 100, 86, "TOP", True),
                _p(2, 100, 64, "JUNGLE", True),
                _p(3, 100, 103, "MIDDLE", True),
                _p(4, 100, 222, "BOTTOM", True),
                _p(5, 100, 412, "UTILITY", True),
                _p(6, 200, 799, "TOP", False),
                _p(7, 200, 121, "JUNGLE", False),
                _p(8, 200, 238, "MIDDLE", False),
                _p(9, 200, 51, "BOTTOM", False),
                _p(10, 200, 43, "UTILITY", False),
            ],
        },
    }

    frames = []
    for m in range(15):
        ts = m * 60_000
        events: list[dict] = []
        if m == 0:
            events.extend([
                {"type": "ITEM_PURCHASED", "timestamp": 12_000, "participantId": 1, "itemId": 3340},
                {"type": "ITEM_PURCHASED", "timestamp": 14_000, "participantId": 1, "itemId": 1055},
                {"type": "ITEM_UNDO", "timestamp": 18_000, "participantId": 1, "beforeId": 1055, "afterId": 0},
                {"type": "ITEM_PURCHASED", "timestamp": 20_000, "participantId": 1, "itemId": 1054},
                {"type": "ITEM_PURCHASED", "timestamp": 21_000, "participantId": 1, "itemId": 2003},
                {"type": "SKILL_LEVEL_UP", "timestamp": 25_000, "participantId": 1, "skillSlot": 1, "levelUpType": "NORMAL"},
            ])
        elif m == 2:
            events.extend([
                {"type": "SKILL_LEVEL_UP", "timestamp": 105_000, "participantId": 1, "skillSlot": 3, "levelUpType": "NORMAL"},
                {"type": "SKILL_LEVEL_UP", "timestamp": 135_000, "participantId": 1, "skillSlot": 2, "levelUpType": "NORMAL"},
            ])
        elif m == 3:
            # Gank death at 3:20 + death-buy at 3:35 (must NOT count as voluntary first recall)
            events.extend([
                {
                    "type": "CHAMPION_KILL",
                    "timestamp": 200_000,
                    "killerId": 7,
                    "victimId": 1,
                    "assistingParticipantIds": [6],
                },
                {"type": "ITEM_PURCHASED", "timestamp": 215_000, "participantId": 1, "itemId": 1029},
            ])
        elif m == 5:
            # Voluntary first recall at 5:10 buying Plated Steelcaps (3047)
            events.extend([
                {"type": "SKILL_LEVEL_UP", "timestamp": 260_000, "participantId": 1, "skillSlot": 3, "levelUpType": "NORMAL"},
                {"type": "SKILL_LEVEL_UP", "timestamp": 290_000, "participantId": 1, "skillSlot": 3, "levelUpType": "NORMAL"},
                {"type": "ITEM_PURCHASED", "timestamp": 310_000, "participantId": 1, "itemId": 3047},
                {"type": "ITEM_PURCHASED", "timestamp": 312_000, "participantId": 1, "itemId": 2031},
            ])
        elif m == 6:
            # Lv6 R + solo kill at 5:45 (345s <= 360s)
            events.extend([
                {"type": "SKILL_LEVEL_UP", "timestamp": 340_000, "participantId": 1, "skillSlot": 4, "levelUpType": "NORMAL"},
                {
                    "type": "CHAMPION_KILL",
                    "timestamp": 345_000,
                    "killerId": 1,
                    "victimId": 6,
                    "assistingParticipantIds": [],
                },
                # Enemy outer turret plate destroyed -> teamId=200 (turret owner)
                {"type": "TURRET_PLATE_DESTROYED", "timestamp": 355_000, "laneType": "TOP_LANE", "teamId": 200},
                # Own turret plate lost -> teamId=100
                {"type": "TURRET_PLATE_DESTROYED", "timestamp": 358_000, "laneType": "TOP_LANE", "teamId": 100},
            ])
        elif m == 9:
            events.extend([
                {"type": "SKILL_LEVEL_UP", "timestamp": 510_000, "participantId": 1, "skillSlot": 3, "levelUpType": "NORMAL"},
                {"type": "SKILL_LEVEL_UP", "timestamp": 530_000, "participantId": 1, "skillSlot": 3, "levelUpType": "NORMAL"},
                {"type": "ELITE_MONSTER_KILL", "timestamp": 535_000, "monsterType": "HORDE", "killerTeamId": 100},
                {"type": "ELITE_MONSTER_KILL", "timestamp": 536_000, "monsterType": "HORDE", "killerTeamId": 100},
            ])

        frames.append(
            {
                "timestamp": ts,
                "participantFrames": {
                    "1": {
                        "position": {"x": 2350, "y": 12950},
                        "minionsKilled": m * 8,
                        "jungleMinionsKilled": 0,
                        "xp": m * 460,
                        "totalGold": 500 + m * 380,
                        "level": min(11, 1 + m // 2),
                        "damageStats": {"totalDamageDoneToChampions": m * 350},
                    },
                    "6": {
                        "position": {"x": 2650, "y": 13150},
                        "minionsKilled": m * 7,
                        "jungleMinionsKilled": 0,
                        "xp": m * 430,
                        "totalGold": 500 + m * 330,
                        "level": min(11, 1 + m // 2),
                        "damageStats": {"totalDamageDoneToChampions": m * 320},
                    },
                    "2": {"position": {"x": 3800, "y": 9000}},
                    "7": {"position": {"x": 3100, "y": 12400} if m == 3 else {"x": 8000, "y": 8000}},
                },
                "events": events,
            }
        )

    return match_payload, {"info": {"frames": frames}}


def test_parse_matchup_timeline_extracts_events_and_undoes() -> None:
    match_payload, tl_payload = _build_mock_match_and_timeline()
    rec = parse_matchup_timeline(
        match_payload,
        tl_payload,
        champion_id=86,
        opponent_champion_id=799,
        role="TOP",
    )
    assert rec is not None
    assert rec["match_id"] == "KR_999001"
    assert rec["side"] == "BLUE"
    assert rec["summoner_spells"] == [4, 14]
    assert rec["has_ignite"] == 1
    assert rec["starting_item_primary"] == 1054  # 1055 was undone!
    assert 1055 not in rec["starting_items"]
    assert 3340 not in rec["starting_items"]  # trinket excluded
    assert rec["skill_order_lv3"] == "Q-E-W"
    assert rec["skill_order_lv6"] == "Q-E-W-E-E-R"
    assert rec["first_max_skill"] == "E"
    assert rec["gank_deaths_6"] == 1
    assert rec["solo_kills_6"] == 1
    assert rec["plates_taken_14"] == 1
    assert rec["plates_lost_14"] == 1
    assert rec["voidgrubs_team_14"] == 2
    assert rec["first_shop_sec"] == 215.0
    assert rec["first_recall_sec"] == 310.0  # voluntary recall skips 215s death-buy
    assert rec["first_recall_steelcaps"] == 1
    assert rec["first_recall_refillable"] == 1
    assert rec["cs_diff_14"] == 14
    assert rec["gold_diff_14"] == 700
    assert len(rec["frames"]) == 15


def test_synthetic_dataset_and_cli_export(tmp_path: Path) -> None:
    ds1 = generate_synthetic_matchup_dataset(num_matches=40, seed=42)
    ds2 = generate_synthetic_matchup_dataset(num_matches=40, seed=42)
    assert ds1 == ds2
    assert len(ds1) == 40
    assert all(len(r["frames"]) == 15 for r in ds1)

    out_jsonl = tmp_path / "demo.jsonl"
    out_csv = tmp_path / "demo.csv"
    rc = cli_main(
        [
            "export-matchup-demo",
            "--champ",
            "Garen",
            "--opponent",
            "Ambessa",
            "--matches",
            "25",
            "--output",
            str(out_jsonl),
            "--csv",
            str(out_csv),
        ]
    )
    assert rc == 0
    lines = [ln for ln in out_jsonl.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(lines) == 25
    sample = json.loads(lines[0])
    assert sample["champion_id"] == 86
    assert sample["opponent_champion_id"] == 799
    assert out_csv.is_file()
    assert len(out_csv.read_text(encoding="utf-8").splitlines()) == 26


def test_collect_matchup_timelines_filters_recent_mastery_and_counts_output(tmp_path: Path) -> None:
    now_ms = int(time.time() * 1000)
    stale_ms = now_ms - 60 * 86400 * 1000
    match_garen_ambessa, tl_garen_ambessa = _build_mock_match_and_timeline()

    # Non-matching Garen vs Darius match
    match_garen_darius, _ = _build_mock_match_and_timeline()
    match_garen_darius["metadata"]["matchId"] = "KR_999002"
    match_garen_darius["info"]["participants"][5]["championId"] = 122

    class _StubClient:
        def get_division_entries(self, tier: str, division: str, page: int = 1):
            if tier == "DIAMOND" and division == "I" and page == 1:
                return [{"puuid": "stale-otp"}, {"puuid": "active-otp"}]
            return []

        def get_apex_league(self, tier: str):
            return []

        def get_champion_mastery(self, puuid: str, champion_id: int):
            if champion_id != 86:
                return None
            if puuid == "stale-otp":
                return {"championPoints": 200_000, "lastPlayTime": stale_ms}
            if puuid == "active-otp":
                return {"championPoints": 120_000, "lastPlayTime": now_ms - 3600 * 1000}
            return None

        def get_match_ids(self, puuid: str, count: int = 20, start_time=None):
            assert puuid == "active-otp"  # stale-otp must be skipped before get_match_ids
            return ["KR_999002", "KR_999001"]

        def get_match(self, match_id: str):
            if match_id == "KR_999002":
                return match_garen_darius
            if match_id == "KR_999001":
                return match_garen_ambessa
            return None

        def get_match_timeline(self, match_id: str):
            assert match_id == "KR_999001"  # KR_999002 must NOT fetch timeline
            return tl_garen_ambessa

    out_jsonl = tmp_path / "out.jsonl"
    stats = collect_matchup_timelines(
        _StubClient(),  # type: ignore[arg-type]
        champion_id=86,
        opponent_champion_id=799,
        role="TOP",
        output_jsonl=out_jsonl,
        source="api",
        tiers=("DIAMOND",),
        min_mastery_points=50_000,
        mastery_mode="self",
        recent_play_days=14,
        max_matches=10,
        max_seconds=30,
    )
    assert stats["players_scanned"] == 2
    assert stats["mastery_matched_players"] == 1
    assert stats["checked_matches"] == 2
    assert stats["self_champ_matches_seen"] == 2
    assert stats["saved_new"] == 1
    assert stats["total_in_output"] == 1
