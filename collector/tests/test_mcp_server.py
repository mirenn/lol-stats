from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys

from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
import pytest

from lol_stats.aggregator import aggregate_to_json
from lol_stats.collector import ParsedMatch, ParsedParticipant, save_parsed_match
from lol_stats.db import connect_db, init_db
from lol_stats.ddragon import build_minimal_test_assets
from lol_stats.mcp_server import (
    StatsDataProvider,
    normalize_role,
    query_bot_lane_synergies,
    query_champion_build,
    query_patch_overview,
    query_recommend_draft_pick,
    query_tier_list,
    resolve_champion_id,
)


def _make_sample_5v5_match(
    match_id: str = "JP1_MCP_1",
    *,
    blue_win: int = 1,
) -> ParsedMatch:
    blue = [
        (1, 86, "TOP", 122, 3047, 3078, blue_win),
        (2, 64, "JUNGLE", 64, 3047, 3078, blue_win),
        (3, 103, "MIDDLE", 238, 3020, 3153, blue_win),
        (4, 222, "BOTTOM", 51, 3006, 3031, blue_win),
        (5, 412, "UTILITY", 412, 3047, 6673, blue_win),
    ]
    red = [
        (6, 122, "TOP", 86, 3047, 3078, 1 - blue_win),
        (7, 64, "JUNGLE", 64, 3047, 3078, 1 - blue_win),
        (8, 238, "MIDDLE", 103, 3006, 3153, 1 - blue_win),
        (9, 51, "BOTTOM", 222, 3006, 3031, 1 - blue_win),
        (10, 412, "UTILITY", 412, 3047, 6673, 1 - blue_win),
    ]
    participants = [
        ParsedParticipant(
            participant_id=pid,
            puuid=f"mcp-p-{pid}",
            team_id=100 if pid <= 5 else 200,
            champion_id=cid,
            role=role,
            opponent_champion_id=opp,
            win=win,
            kills=5,
            deaths=3,
            assists=7,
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
        for pid, cid, role, opp, boot, item, win in (blue + red)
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


@pytest.fixture()
def sample_data_dir(tmp_path: Path) -> Path:
    db_path = tmp_path / "mcp_test.db"
    out_dir = tmp_path / "data"
    conn = connect_db(db_path)
    init_db(conn)
    assets = build_minimal_test_assets()
    save_parsed_match(conn, _make_sample_5v5_match())
    aggregate_to_json(conn, assets, out_dir)
    conn.close()
    return out_dir


def test_normalize_role_and_resolve_champion(sample_data_dir: Path) -> None:
    assert normalize_role("jg") == "JUNGLE"
    assert normalize_role("adc") == "BOTTOM"
    assert normalize_role("sup") == "UTILITY"
    assert normalize_role("ミッド") == "MIDDLE"

    provider = StatsDataProvider(local_dir=sample_data_dir)
    champions = provider.get_assets()["champions"]

    cid, meta = resolve_champion_id("がれん", champions)
    assert cid == 86
    assert meta["key"] == "Garen"

    cid_lee, _ = resolve_champion_id("りしん", champions)
    assert cid_lee == 64

    cid_karma, _ = resolve_champion_id("Karma", champions)
    assert cid_karma == 43


def test_mcp_query_functions(sample_data_dir: Path) -> None:
    provider = StatsDataProvider(local_dir=sample_data_dir)

    overview = query_patch_overview(provider)
    assert overview["latestPatch"] == "16.24"
    assert overview["totalMatchesByPatch"]["16.24"] == 1

    tier = query_tier_list(provider, role="TOP")
    assert len(tier["rows"]) == 2
    assert {r["name"] for r in tier["rows"]} == {"ガレン", "ダリウス"}

    build = query_champion_build(
        provider,
        champion="がれん",
        role="TOP",
        vs_comp="heavy_ad",
    )
    assert build["championId"] == 86
    assert build["winRate"] == 100.0
    assert build["vsCompBuild"]["bucket"] == "heavy_ad"
    assert build["vsCompBuild"]["boots"][0]["name"] == "プレート スチールキャップ"

    duos = query_bot_lane_synergies(provider, champion="じんくす")
    assert len(duos["duos"]) == 1
    assert duos["duos"][0]["sup"]["name"] == "スラッシュ"

    draft = query_recommend_draft_pick(
        provider,
        role="TOP",
        enemies=["だりうす", "ぜど", "けいとりん"],
        allies=["じんくす"],
    )
    buckets = [d["bucket"] for d in draft["enemyCompDiagnosis"]]
    assert "heavy_ad" in buckets
    assert draft["recommendations"][0]["name"] == "ガレン"
    assert any("ダリウス" in ev for ev in draft["recommendations"][0]["evidence"])


def test_mcp_stdio_server_handshake_and_tool_call(sample_data_dir: Path) -> None:
    async def _run() -> None:
        collector_src = str((Path(__file__).resolve().parents[1] / "src").resolve())
        env = os.environ.copy()
        env["LOL_STATS_DATA_DIR"] = str(sample_data_dir)
        env["PYTHONPATH"] = collector_src

        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "lol_stats.mcp_server"],
            env=env,
        )
        async with stdio_client(params) as (read_stream, write_stream):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                tools_resp = await session.list_tools()
                tool_names = {t.name for t in tools_resp.tools}
                assert tool_names == {
                    "get_patch_overview",
                    "get_tier_list",
                    "get_champion_build",
                    "get_bot_lane_synergies",
                    "recommend_draft_pick",
                }

                call_resp = await session.call_tool(
                    "recommend_draft_pick",
                    {
                        "role": "TOP",
                        "enemies": ["だりうす", "ぜど", "けいとりん"],
                        "allies": ["じんくす"],
                    },
                )
                assert not call_resp.is_error
                text_payload = "".join(
                    block.text for block in call_resp.content if hasattr(block, "text")
                )
                parsed = json.loads(text_payload)
                assert parsed["recommendations"][0]["name"] == "ガレン"

    asyncio.run(_run())


def test_mcp_region_filtering(tmp_path: Path) -> None:
    db_path = tmp_path / "mcp_region.db"
    out_dir = tmp_path / "data"
    conn = connect_db(db_path)
    init_db(conn)
    assets = build_minimal_test_assets()
    save_parsed_match(conn, _make_sample_5v5_match("JP1_MCP_1", blue_win=1))
    save_parsed_match(conn, _make_sample_5v5_match("KR_MCP_1", blue_win=0))
    aggregate_to_json(conn, assets, out_dir)
    conn.close()

    provider = StatsDataProvider(local_dir=out_dir)

    overview = query_patch_overview(provider)
    assert overview["regions"] == ["ALL", "JP1", "KR"]
    assert overview["totalMatchesByPatchAndRegion"]["16.24"] == {"ALL": 2, "JP1": 1, "KR": 1}

    all_tier = query_tier_list(provider, role="TOP", region="ALL")
    assert all_tier["region"] == "ALL"
    assert all_tier["totalMatches"] == 2
    assert all(r["winRate"] == 50.0 for r in all_tier["rows"])

    kr_tier = query_tier_list(provider, role="TOP", region="kr")
    assert kr_tier["region"] == "KR"
    assert kr_tier["totalMatches"] == 1
    kr_darius = next(r for r in kr_tier["rows"] if r["championId"] == 122)
    assert kr_darius["winRate"] == 100.0

    kr_build = query_champion_build(provider, champion="がれん", role="TOP", region="KR")
    assert kr_build["region"] == "KR"
    assert kr_build["winRate"] == 0.0

    kr_duos = query_bot_lane_synergies(provider, champion="じんくす", region="KR")
    assert kr_duos["region"] == "KR"
    assert kr_duos["duos"][0]["winRate"] == 0.0

    kr_draft = query_recommend_draft_pick(
        provider,
        role="TOP",
        enemies=["がれん"],
        region="KR",
    )
    assert kr_draft["region"] == "KR"
    assert kr_draft["recommendations"][0]["name"] == "ダリウス"
