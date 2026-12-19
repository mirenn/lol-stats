from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from lol_stats.aggregator import aggregate_to_json
from lol_stats.ai_guides import (
    build_generate_content_url,
    estimate_cost_usd,
    generate_ai_guides,
    normalize_guide_payload,
)
from lol_stats.db import cleanup_old_patches, connect_db, init_db, load_ai_guides_for_patch
from lol_stats.ddragon import DDragonAssets
from lol_stats.mcp_server import StatsDataProvider, query_champion_build
from lol_stats.mock_seed import seed_mock_matches


def _sample_assets() -> DDragonAssets:
    return DDragonAssets(
        version="16.24.1",
        champions={
            86: {
                "id": 86,
                "key": "Garen",
                "name": "ガレン",
                "title": "デマーシアの力",
                "image": "Garen.png",
                "tags": ["Fighter", "Tank"],
                "info": {"attack": 7, "defense": 7, "magic": 1},
            },
            122: {
                "id": 122,
                "key": "Darius",
                "name": "ダリウス",
                "title": "ノクサスの戦斧",
                "image": "Darius.png",
                "tags": ["Fighter", "Tank"],
                "info": {"attack": 9, "defense": 5, "magic": 1},
            },
            157: {
                "id": 157,
                "key": "Yasuo",
                "name": "ヤスオ",
                "title": "ゆるされざる者",
                "image": "Yasuo.png",
                "tags": ["Fighter", "Assassin"],
                "info": {"attack": 8, "defense": 4, "magic": 4},
            },
            222: {
                "id": 222,
                "key": "Jinx",
                "name": "ジンクス",
                "title": "暴走重火器",
                "image": "Jinx.png",
                "tags": ["Marksman"],
                "info": {"attack": 9, "defense": 2, "magic": 4},
            },
            412: {
                "id": 412,
                "key": "Thresh",
                "name": "スレッシュ",
                "title": "鎖の番人",
                "image": "Thresh.png",
                "tags": ["Support", "Fighter"],
                "info": {"attack": 5, "defense": 6, "magic": 6},
            },
            64: {
                "id": 64,
                "key": "LeeSin",
                "name": "リー・シン",
                "title": "盲目の修行僧",
                "image": "LeeSin.png",
                "tags": ["Fighter", "Assassin"],
                "info": {"attack": 8, "defense": 5, "magic": 3},
            },
            238: {
                "id": 238,
                "key": "Zed",
                "name": "ゼド",
                "title": "影の主",
                "image": "Zed.png",
                "tags": ["Assassin"],
                "info": {"attack": 9, "defense": 2, "magic": 1},
            },
            99: {
                "id": 99,
                "key": "Lux",
                "name": "ラックス",
                "title": "光の才女",
                "image": "Lux.png",
                "tags": ["Mage", "Support"],
                "info": {"attack": 2, "defense": 4, "magic": 9},
            },
            54: {
                "id": 54,
                "key": "Malphite",
                "name": "マルファイト",
                "title": "モノリスの欠片",
                "image": "Malphite.png",
                "tags": ["Tank", "Fighter"],
                "info": {"attack": 5, "defense": 9, "magic": 7},
            },
            103: {
                "id": 103,
                "key": "Ahri",
                "name": "アーリ",
                "title": "九尾の狐",
                "image": "Ahri.png",
                "tags": ["Mage", "Assassin"],
                "info": {"attack": 3, "defense": 4, "magic": 8},
            },
            234: {
                "id": 234,
                "key": "Viego",
                "name": "ヴィエゴ",
                "title": "滅びの王",
                "image": "Viego.png",
                "tags": ["Assassin", "Fighter"],
                "info": {"attack": 8, "defense": 4, "magic": 2},
            },
            254: {
                "id": 254,
                "key": "Vi",
                "name": "ヴァイ",
                "title": "ピルトーヴァーの用心棒",
                "image": "Vi.png",
                "tags": ["Fighter", "Assassin"],
                "info": {"attack": 8, "defense": 5, "magic": 3},
            },
            21: {
                "id": 21,
                "key": "MissFortune",
                "name": "ミス・フォーチュン",
                "title": "賞金稼ぎ",
                "image": "MissFortune.png",
                "tags": ["Marksman"],
                "info": {"attack": 8, "defense": 2, "magic": 5},
            },
            89: {
                "id": 89,
                "key": "Leona",
                "name": "レオナ",
                "title": "暁の光",
                "image": "Leona.png",
                "tags": ["Tank", "Support"],
                "info": {"attack": 4, "defense": 8, "magic": 3},
            },
            51: {
                "id": 51,
                "key": "Caitlyn",
                "name": "ケイトリン",
                "title": "ピルトーヴァーの保安官",
                "image": "Caitlyn.png",
                "tags": ["Marksman"],
                "info": {"attack": 8, "defense": 2, "magic": 2},
            },
            266: {
                "id": 266,
                "key": "Aatrox",
                "name": "エイトロックス",
                "title": "ダーキンの剣",
                "image": "Aatrox.png",
                "tags": ["Fighter"],
                "info": {"attack": 8, "defense": 4, "magic": 3},
            },
            24: {
                "id": 24,
                "key": "Jax",
                "name": "ジャックス",
                "title": "武器の達人",
                "image": "Jax.png",
                "tags": ["Fighter"],
                "info": {"attack": 7, "defense": 5, "magic": 7},
            },
            875: {
                "id": 875,
                "key": "Sett",
                "name": "セト",
                "title": "ザ・ボス",
                "image": "Sett.png",
                "tags": ["Fighter", "Tank"],
                "info": {"attack": 8, "defense": 5, "magic": 1},
            },
            104: {
                "id": 104,
                "key": "Graves",
                "name": "グレイブス",
                "title": "無法者",
                "image": "Graves.png",
                "tags": ["Marksman"],
                "info": {"attack": 8, "defense": 5, "magic": 3},
            },
            5: {
                "id": 5,
                "key": "XinZhao",
                "name": "シン・ジャオ",
                "title": "デマーシアの執事",
                "image": "XinZhao.png",
                "tags": ["Fighter"],
                "info": {"attack": 8, "defense": 6, "magic": 3},
            },
            61: {
                "id": 61,
                "key": "Orianna",
                "name": "オリアナ",
                "title": "時計仕掛けの少女",
                "image": "Orianna.png",
                "tags": ["Mage"],
                "info": {"attack": 4, "defense": 3, "magic": 9},
            },
            134: {
                "id": 134,
                "key": "Syndra",
                "name": "シンドラ",
                "title": "暗黒の支配者",
                "image": "Syndra.png",
                "tags": ["Mage"],
                "info": {"attack": 2, "defense": 3, "magic": 9},
            },
            81: {
                "id": 81,
                "key": "Ezreal",
                "name": "エズリアル",
                "title": "無鉄砲な探検家",
                "image": "Ezreal.png",
                "tags": ["Marksman"],
                "info": {"attack": 7, "defense": 2, "magic": 6},
            },
            202: {
                "id": 202,
                "key": "Jhin",
                "name": "ジン",
                "title": "孤高の芸術家",
                "image": "Jhin.png",
                "tags": ["Marksman"],
                "info": {"attack": 10, "defense": 2, "magic": 6},
            },
            111: {
                "id": 111,
                "key": "Nautilus",
                "name": "ノーチラス",
                "title": "深海の巨人",
                "image": "Nautilus.png",
                "tags": ["Tank", "Support"],
                "info": {"attack": 4, "defense": 6, "magic": 6},
            },
            117: {
                "id": 117,
                "key": "Lulu",
                "name": "ルル",
                "title": "妖精の魔術師",
                "image": "Lulu.png",
                "tags": ["Support", "Mage"],
                "info": {"attack": 4, "defense": 5, "magic": 7},
            },
            267: {
                "id": 267,
                "key": "Nami",
                "name": "ナミ",
                "title": "大洋の招き手",
                "image": "Nami.png",
                "tags": ["Support", "Mage"],
                "info": {"attack": 4, "defense": 3, "magic": 7},
            },
        },
        items={
            3006: {"name": "バーサーカー ブーツ", "isBoots": True, "isCompleted": False},
            3047: {"name": "プレート スチールキャップ", "isBoots": True, "isCompleted": False},
            6631: {"name": "ストライドブレイカー", "isBoots": False, "isCompleted": True},
            3046: {"name": "ファントム ダンサー", "isBoots": False, "isCompleted": True},
            3071: {"name": "ブラック クリーバー", "isBoots": False, "isCompleted": True},
            3742: {"name": "デッド マン プレート", "isBoots": False, "isCompleted": True},
        },
        runes={
            8010: {"name": "征服者", "icon": "conq.png", "treeId": "8000"},
            8230: {"name": "フェイズラッシュ", "icon": "pr.png", "treeId": "8200"},
        },
        rune_trees={
            8000: {"name": "栄華", "icon": "prec.png"},
            8200: {"name": "魔道", "icon": "sorc.png"},
            8400: {"name": "不滅", "icon": "res.png"},
        },
        spells={
            4: {"name": "フラッシュ", "key": "SummonerFlash", "image": "SummonerFlash.png"},
            14: {"name": "イグナイト", "key": "SummonerDot", "image": "SummonerDot.png"},
            12: {"name": "テレポート", "key": "SummonerTeleport", "image": "SummonerTeleport.png"},
        },
        item_aliases={},
    )


def _mock_gemini_client(
    call_counter: list[int],
    *,
    prompt_tokens: int = 700,
    cand_tokens: int = 350,
    thought_tokens: int = 250,
) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        call_counter.append(1)
        assert request.headers.get("x-goog-api-key") == "test-gemini-key"
        payload = {
            "headline": "ストライド完成後のサイド圧と処刑Rが強力",
            "powerSpikes": ["Lv6 ウルト解禁", "ストライド完成時", "Lv11 パッシブ強化"],
            "laningPlan": [
                "序盤はパッシブ回復を活かし短いトレードを繰り返す",
                "Lv6 以降は相手HP6割以下からQ→E→Rのオールインを狙う",
            ],
            "teamfightPlan": [
                "フラッシュQで敵キャリーをサイレンス拘束して落とす",
                "サイドレーンを押し切って人数差を作ってから合流する",
            ],
            "buildTips": "基本はストライド+デッドマンで機動力を確保し、対タンク多めなら黒斧を優先する。",
            "counterTips": [
                {
                    "opponentId": 122,
                    "opponentName": "ダリウス",
                    "tip": "5スタック溜められる前にQでスロウ解除して離脱する",
                },
                {
                    "opponentId": 99999,
                    "opponentName": "架空チャンプ",
                    "tip": "存在しないIDは除外されるべき",
                },
            ],
        }
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": json.dumps(payload, ensure_ascii=False)}]
                        }
                    }
                ],
                "usageMetadata": {
                    "promptTokenCount": prompt_tokens,
                    "candidatesTokenCount": cand_tokens,
                    "thoughtsTokenCount": thought_tokens,
                },
            },
        )

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_estimate_cost_usd_rates() -> None:
    flash_cost = estimate_cost_usd("gemini-3.8-flash", 1_000_000, 1_000_000)
    assert flash_cost == pytest.approx(4.50)
    helium_cost = estimate_cost_usd("gemini-helium", 1_000_000, 1_000_000)
    assert helium_cost == pytest.approx(9.00)
    neon_cost = estimate_cost_usd("gemini-4-neon", 1_000_000, 1_000_000)
    assert neon_cost == pytest.approx(18.00)
    legacy_cost = estimate_cost_usd("gemini-2.5-flash", 1_000_000, 1_000_000)
    assert legacy_cost == pytest.approx(2.80)


def test_build_generate_content_url_variants() -> None:
    assert (
        build_generate_content_url("gemini-4-neon")
        == "https://generativelanguage.googleapis.com/v1beta/models/gemini-4-neon:generateContent"
    )
    assert (
        build_generate_content_url(
            "gemini-4-neon",
            vertex_project="my-gcp-project",
            vertex_location="global",
        )
        == "https://aiplatform.googleapis.com/v1/projects/my-gcp-project/locations/global/publishers/google/models/gemini-4-neon:generateContent"
    )
    assert (
        build_generate_content_url(
            "gemini-4-neon",
            vertex_project="my-proj",
            vertex_location="asia-northeast1",
        )
        == "https://asia-northeast1-aiplatform.googleapis.com/v1/projects/my-proj/locations/asia-northeast1/publishers/google/models/gemini-4-neon:generateContent"
    )


def test_normalize_guide_filters_unknown_counters() -> None:
    guide = normalize_guide_payload(
        {
            "headline": "テスト見出し",
            "powerSpikes": ["Lv6", "2コア"],
            "laningPlan": ["序盤安全にCS"],
            "teamfightPlan": ["後衛を狙う"],
            "buildTips": "標準ビルド",
            "counterTips": [
                {"opponentId": 122, "opponentName": "ダリウス", "tip": "短時間トレード"},
                {"opponentId": 999, "opponentName": "不明", "tip": "無視されるべき"},
            ],
        },
        patch="16.24",
        model="gemini-2.5-flash",
        sample_games=120,
        hard_counters=[{"opponentId": 122, "opponentName": "ダリウス", "winRate": 45.2, "games": 20}],
    )
    assert len(guide["counterTips"]) == 1
    assert guide["counterTips"][0]["opponentId"] == 122


def test_generate_guides_dry_run_cache_aggregate_and_mcp(tmp_path: Path) -> None:
    db_path = tmp_path / "stats.db"
    out_dir = tmp_path / "data"
    assets = _sample_assets()

    conn = connect_db(db_path)
    init_db(conn)
    seed_mock_matches(conn, assets, num_matches=180, seed=7)
    meta = aggregate_to_json(conn, assets, out_dir)
    latest_patch = meta["latestPatch"]
    assert latest_patch is not None

    # 1) Dry run should not invoke API
    dry = generate_ai_guides(
        conn,
        output_dir=out_dir,
        api_key="",
        max_guides=3,
        min_games=1,
        dry_run=True,
    )
    assert dry["dryRun"] is True
    assert dry["plannedCount"] == 3
    assert dry["estimatedCostUsd"] > 0

    # 2) Real run with mock client for Garen
    calls: list[int] = []
    client = _mock_gemini_client(calls)
    try:
        res = generate_ai_guides(
            conn,
            output_dir=out_dir,
            api_key="test-gemini-key",
            model="gemini-2.5-flash",
            max_guides=5,
            max_cost_usd=0.50,
            min_games=1,
            champions_filter="Garen",
            http_client=client,
        )
    finally:
        client.close()

    assert res["generated"] >= 1
    assert len(calls) == res["generated"]
    assert res["updatedJsonFiles"] >= 1

    # Verify SQLite persistence
    cached = load_ai_guides_for_patch(conn, latest_patch)
    assert any(cid == 86 for cid, _ in cached)

    # Verify static JSON injection
    garen_json = json.loads(
        (out_dir / latest_patch / "champions" / "86.json").read_text(encoding="utf-8")
    )
    default_role = garen_json["defaultRole"]
    assert "aiGuide" in garen_json["roles"][default_role]
    assert garen_json["roles"][default_role]["aiGuide"]["headline"] == "ストライド完成後のサイド圧と処刑Rが強力"

    # 3) Second run should skip cached Garen without calling Gemini
    calls2: list[int] = []
    client2 = _mock_gemini_client(calls2)
    try:
        res2 = generate_ai_guides(
            conn,
            output_dir=out_dir,
            api_key="test-gemini-key",
            max_guides=5,
            min_games=1,
            champions_filter="ガレン",
            http_client=client2,
        )
    finally:
        client2.close()

    assert res2["generated"] == 0
    assert res2["skippedCached"] >= 1
    assert len(calls2) == 0

    # 4) Re-running aggregate preserves aiGuide from SQLite
    aggregate_to_json(conn, assets, out_dir)
    garen_after_agg = json.loads(
        (out_dir / latest_patch / "champions" / "86.json").read_text(encoding="utf-8")
    )
    assert "aiGuide" in garen_after_agg["roles"][default_role]

    # 5) MCP server exposes aiGuide in get_champion_build
    provider = StatsDataProvider(local_dir=out_dir)
    mcp_res = query_champion_build(provider, champion="ガレン", role=default_role)
    assert "aiGuide" in mcp_res
    assert mcp_res["aiGuide"]["patch"] == latest_patch

    # 6) Budget cap stops before generating all targets
    calls3: list[int] = []
    client3 = _mock_gemini_client(
        calls3,
        prompt_tokens=200_000,
        cand_tokens=200_000,
        thought_tokens=100_000,
    )
    try:
        res3 = generate_ai_guides(
            conn,
            output_dir=out_dir,
            api_key="test-gemini-key",
            model="gemini-2.5-pro",
            max_guides=5,
            max_cost_usd=0.05,
            min_games=1,
            force=True,
            http_client=client3,
        )
    finally:
        client3.close()

    assert res3["generated"] == 1
    assert res3["stoppedByBudget"] is True

    # 7) cleanup_old_patches prunes ai_guides for deleted patches
    conn.execute(
        """
        INSERT INTO ai_guides(patch, champion_id, role, model, sample_games, generated_at, guide_json)
        VALUES ('14.1', 86, 'TOP', 'gemini-2.5-flash', 50, '2026-01-01T00:00:00+00:00', '{}')
        """
    )
    conn.execute(
        """
        INSERT INTO matches(match_id, platform_region, patch, queue_id, game_creation, game_duration, match_tier)
        VALUES ('JP1_OLD_1', 'JP1', '14.1', 420, 1700000000000, 1800, 'EMERALD')
        """
    )
    conn.commit()
    cleanup_old_patches(conn, keep_patches=1)
    assert load_ai_guides_for_patch(conn, "14.1") == {}

    conn.close()
