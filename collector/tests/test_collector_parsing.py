from __future__ import annotations

from lol_stats.aggregator import normalize_spell_pair
from lol_stats.collector import normalize_patch, parse_match_payload


def _sample_participant(
    pid: int,
    team_id: int,
    champ_id: int,
    role: str,
    win: bool,
    puuid: str,
) -> dict:
    return {
        "participantId": pid,
        "puuid": puuid,
        "teamId": team_id,
        "championId": champ_id,
        "teamPosition": role,
        "win": win,
        "kills": 6,
        "deaths": 3,
        "assists": 7,
        "item0": 3006,
        "item1": 3031,
        "item2": 3153,
        "item3": 0,
        "item4": 0,
        "item5": 0,
        "summoner1Id": 14,
        "summoner2Id": 4,
        "perks": {
            "styles": [
                {
                    "description": "primaryStyle",
                    "style": 8000,
                    "selections": [{"perk": 8008}],
                },
                {
                    "description": "subStyle",
                    "style": 8400,
                    "selections": [],
                },
            ]
        },
    }


def _sample_match_payload(*, duration: int = 1800, queue_id: int = 420) -> dict:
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
    participants = [
        _sample_participant(pid, 100, cid, role, True, f"p-{pid}")
        for pid, cid, role in blue_roles
    ] + [
        _sample_participant(pid, 200, cid, role, False, f"p-{pid}")
        for pid, cid, role in red_roles
    ]
    return {
        "metadata": {"matchId": "JP1_123456"},
        "info": {
            "gameVersion": "16.12.582.1234",
            "queueId": queue_id,
            "gameCreation": 1700000000000,
            "gameDuration": duration,
            "participants": participants,
            "teams": [
                {"teamId": 100, "bans": [{"championId": 157, "pickTurn": 1}]},
                {"teamId": 200, "bans": [{"championId": 157, "pickTurn": 6}, {"championId": -1, "pickTurn": 7}]},
            ],
        },
    }


def test_normalize_patch() -> None:
    assert normalize_patch("16.12.582.1234") == "16.12"
    assert normalize_patch("15.2.1") == "15.2"
    assert normalize_patch("invalid") == "0.0"


def test_normalize_spell_pair_puts_flash_first() -> None:
    assert normalize_spell_pair(14, 4) == (4, 14)
    assert normalize_spell_pair(4, 12) == (4, 12)
    assert normalize_spell_pair(14, 12) == (12, 14)


def test_parse_match_rejects_remake_and_non_soloq() -> None:
    assert parse_match_payload(_sample_match_payload(duration=210)) is None
    assert parse_match_payload(_sample_match_payload(queue_id=440)) is None


def test_parse_match_links_lane_opponents_and_extracts_bans() -> None:
    parsed = parse_match_payload(
        _sample_match_payload(),
        known_tiers={"p-3": "DIAMOND"},
    )
    assert parsed is not None
    assert parsed.patch == "16.12"
    assert parsed.match_tier == "DIAMOND"
    assert len(parsed.participants) == 10

    yasuo = next(p for p in parsed.participants if p.champion_id == 157)
    assert yasuo.role == "MIDDLE"
    assert yasuo.opponent_champion_id == 238
    assert yasuo.keystone_id == 8008
    assert yasuo.primary_style_id == 8000
    assert yasuo.sub_style_id == 8400

    # championId == -1 empty ban is ignored
    assert len(parsed.bans) == 2
