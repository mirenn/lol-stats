from lol_stats.aggregator import LOW_SAMPLE_TIER, _compute_tier_map


def _row(cid: int, role: str, games: int, wins: int, total: int, ban: float = 0.0) -> dict:
    return {
        "championId": cid,
        "role": role,
        "games": games,
        "wins": wins,
        "winRate": round(wins / games * 100, 2),
        "pickRate": round(games / total * 100, 2),
        "banRate": ban,
    }


TOTAL = 100_000


def _base_rows() -> list[dict]:
    # Filler champions at ~50% so the role average is ~50%.
    return [_row(1000 + i, "TOP", 5000, 2500, TOTAL) for i in range(10)]


def test_low_sample_gets_question_tier_even_with_extreme_winrate() -> None:
    rows = _base_rows() + [_row(40, "TOP", 140, 93, TOTAL)]  # 66% WR, 0.14% pick
    tiers = _compute_tier_map(rows, TOTAL)
    assert tiers[(40, "TOP")] == LOW_SAMPLE_TIER


def test_strong_popular_champion_ranks_high() -> None:
    rows = _base_rows() + [_row(39, "TOP", 6000, 3180, TOTAL, ban=10.0)]  # 53% WR, 6% pick
    tiers = _compute_tier_map(rows, TOTAL)
    assert tiers[(39, "TOP")] == "S+"
    assert tiers[(1000, "TOP")] in {"A", "B"}


def test_ban_rate_is_attributed_by_role_share() -> None:
    # Champion 143 is mostly played SUPPORT; its high ban rate should barely help TOP.
    rows = _base_rows() + [
        _row(143, "UTILITY", 9000, 4500, TOTAL, ban=40.0),
        _row(143, "TOP", 600, 300, TOTAL, ban=40.0),
    ]
    tiers = _compute_tier_map(rows, TOTAL)
    assert tiers[(143, "TOP")] in {"B", "C"}


def test_small_dataset_still_assigns_tiers() -> None:
    rows = [_row(1, "TOP", 1, 1, 2), _row(2, "TOP", 1, 0, 2)]
    tiers = _compute_tier_map(rows, 2)
    assert LOW_SAMPLE_TIER not in tiers.values()
