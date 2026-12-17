from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median
from typing import Any, Callable

from .champions import ITEMS
from .mechanics import ACTION_NAMES, TopLaneSimEngine, dist_2d

PolicyFn = Callable[[list[float], list[bool], TopLaneSimEngine, int], int]

LEVEL_BANDS = ("Lv1-2", "Lv3-5", "Lv6-8", "Lv9+")
HP_BUCKETS = ("HP有利 (+15%以上)", "HP互角 (±15%)", "HP不利 (-15%以下)")
WAVE_BUCKETS = ("ミニオン有利 (+2体以上)", "ウェーブ互角", "ミニオン不利 (-2体以下)")
ZONE_BUCKETS = ("自陣寄り (s<0.42)", "中央付近 (0.42-0.58)", "敵陣押し込み (s>0.58)")


def _level_band(level: int) -> str:
    if level <= 2:
        return "Lv1-2"
    if level <= 5:
        return "Lv3-5"
    if level <= 8:
        return "Lv6-8"
    return "Lv9+"


def _hp_bucket(self_hp_frac: float, opp_hp_frac: float) -> str:
    diff = self_hp_frac - opp_hp_frac
    if diff >= 0.15:
        return HP_BUCKETS[0]
    if diff <= -0.15:
        return HP_BUCKETS[2]
    return HP_BUCKETS[1]


def _wave_bucket(ally_count: int, enemy_count: int) -> str:
    diff = ally_count - enemy_count
    if diff >= 2:
        return WAVE_BUCKETS[0]
    if diff <= -2:
        return WAVE_BUCKETS[2]
    return WAVE_BUCKETS[1]


def _zone_bucket(s_self: float) -> str:
    if s_self < 0.42:
        return ZONE_BUCKETS[0]
    if s_self <= 0.58:
        return ZONE_BUCKETS[1]
    return ZONE_BUCKETS[2]


def _format_top_actions(counter: Counter[str], top_k: int = 3) -> str:
    total = sum(counter.values())
    if total <= 0:
        return "データなし"
    parts = [f"`{act}` {cnt / total * 100:.1f}%" for act, cnt in counter.most_common(top_k)]
    return " / ".join(parts)


def _format_item_list(item_ids: list[int]) -> str:
    if not item_ids:
        return "なし（回復リコール）"
    return " + ".join(ITEMS[iid].name if iid in ITEMS else str(iid) for iid in item_ids)


class _SideCollector:
    def __init__(self, label: str, side: int) -> None:
        self.label = label
        self.side = side
        self.by_level: dict[str, Counter[str]] = defaultdict(Counter)
        self.by_hp: dict[str, Counter[str]] = defaultdict(Counter)
        self.by_wave: dict[str, Counter[str]] = defaultdict(Counter)
        self.by_zone: dict[str, Counter[str]] = defaultdict(Counter)
        self.active_steps = 0
        self.behind_t1_steps = 0
        self.first_recall_secs: list[float] = []
        self.first_shop_secs: list[float] = []
        self.first_shop_bundles: Counter[str] = Counter()
        self.all_bought_items: Counter[str] = Counter()
        self.second_recall_secs: list[float] = []


def generate_matchup_playbook(
    engine_factory: Callable[[int], TopLaneSimEngine],
    blue_policy: PolicyFn,
    red_policy: PolicyFn,
    *,
    n_episodes: int = 20,
    base_seed: int = 3000,
    title: str | None = None,
    blue_label: str = "PPO Garen",
    red_label: str = "PPO Ambessa",
    output_path: str | Path | None = None,
) -> str:
    """Evaluate a 1v1 matchup across seeds and synthesize a Japanese strategy playbook."""
    if n_episodes <= 0:
        raise ValueError("n_episodes must be positive")

    collectors = (_SideCollector(blue_label, 0), _SideCollector(red_label, 1))

    blue_cs_list: list[int] = []
    red_cs_list: list[int] = []
    total_kills_list: list[int] = []
    gold_diff_list: list[int] = []
    xp_diff_list: list[int] = []
    blue_plates_list: list[int] = []
    red_plates_list: list[int] = []
    blue_kd_list: list[tuple[int, int]] = []
    red_kd_list: list[tuple[int, int]] = []

    for ep in range(n_episodes):
        eng = engine_factory(base_seed + ep)
        terminated = False
        truncated = False
        while not (terminated or truncated):
            obs_b = eng.get_observation(0)
            mask_b = eng.get_action_mask(0)
            obs_r = eng.get_observation(1)
            mask_r = eng.get_action_mask(1)

            act_b = int(blue_policy(obs_b, mask_b, eng, 0))
            act_r = int(red_policy(obs_r, mask_r, eng, 1))

            for side, act in ((0, act_b), (1, act_r)):
                c = eng.champs[side]
                opp = eng.champs[1 - side]
                s_self = eng._s_self(c.pos, side)
                if not c.is_dead and s_self > 0.12:
                    col = collectors[side]
                    act_name = ACTION_NAMES[act]
                    col.active_steps += 1
                    if s_self <= 0.28:
                        col.behind_t1_steps += 1

                    c_hp_frac = c.hp / max(1.0, c.max_hp)
                    opp_hp_frac = opp.hp / max(1.0, opp.max_hp) if not opp.is_dead else 0.0
                    ally_near = sum(
                        1
                        for m in eng.minions
                        if m.side == side and m.hp > 0.0 and dist_2d(m.pos, m.lat, c.pos, c.lat) <= 0.14
                    )
                    enemy_near = sum(
                        1
                        for m in eng.minions
                        if m.side != side and m.hp > 0.0 and dist_2d(m.pos, m.lat, c.pos, c.lat) <= 0.14
                    )

                    col.by_level[_level_band(c.level)][act_name] += 1
                    col.by_hp[_hp_bucket(c_hp_frac, opp_hp_frac)][act_name] += 1
                    col.by_wave[_wave_bucket(ally_near, enemy_near)][act_name] += 1
                    col.by_zone[_zone_bucket(s_self)][act_name] += 1

            _, _, terminated, truncated, _ = eng.step(act_b, act_r, agent_side=0)

        rec = eng.export_timeline_record(side=0)
        b_champ, r_champ = eng.champs[0], eng.champs[1]
        blue_cs_list.append(b_champ.cs)
        red_cs_list.append(r_champ.cs)
        total_kills_list.append(b_champ.kills + r_champ.kills)
        gold_diff_list.append(int(rec.get("gold_diff_14", round(b_champ.total_gold - r_champ.total_gold))))
        xp_diff_list.append(int(rec.get("xp_diff_14", b_champ.xp - r_champ.xp)))
        blue_plates_list.append(b_champ.plates_taken)
        red_plates_list.append(r_champ.plates_taken)
        blue_kd_list.append((b_champ.kills, b_champ.deaths))
        red_kd_list.append((r_champ.kills, r_champ.deaths))

        for side in (0, 1):
            c = eng.champs[side]
            col = collectors[side]
            if c.recalls:
                col.first_recall_secs.append(float(c.recalls[0]["t"]))
            shop_recalls = [rc for rc in c.recalls if rc.get("items")]
            if shop_recalls:
                col.first_shop_secs.append(float(shop_recalls[0]["t"]))
                col.first_shop_bundles[_format_item_list(list(shop_recalls[0]["items"]))] += 1
                if len(shop_recalls) >= 2:
                    col.second_recall_secs.append(float(shop_recalls[1]["t"]))
            for rc in c.recalls:
                for iid in rc.get("items", []):
                    name = ITEMS[iid].name if iid in ITEMS else str(iid)
                    col.all_bought_items[name] += 1

    b_col, r_col = collectors
    eng0 = engine_factory(base_seed)
    blue_setup = f"{eng0.champs[0].summoner_spell.upper()} | {eng0.champs[0].runes.summary()}"
    red_setup = f"{eng0.champs[1].summoner_spell.upper()} | {eng0.champs[1].runes.summary()}"
    b_t1_pct = b_col.behind_t1_steps / max(1, b_col.active_steps) * 100.0
    r_t1_pct = r_col.behind_t1_steps / max(1, r_col.active_steps) * 100.0
    b_first_shop_str = f"{mean(b_col.first_shop_secs):.1f}s (中央値 {median(b_col.first_shop_secs):.1f}s)" if b_col.first_shop_secs else "N/A"
    r_first_shop_str = f"{mean(r_col.first_shop_secs):.1f}s (中央値 {median(r_col.first_shop_secs):.1f}s)" if r_col.first_shop_secs else "N/A"
    b_first_rec_str = f"{mean(b_col.first_recall_secs):.1f}s" if b_col.first_recall_secs else "N/A"
    r_first_rec_str = f"{mean(r_col.first_recall_secs):.1f}s" if r_col.first_recall_secs else "N/A"

    heading = title or f"LoL Top 1v1 攻略プレイブック: {blue_label} vs {red_label}"
    lines: list[str] = [
        f"# {heading}",
        "",
        f"シミュレーション評価 **{n_episodes} 試合**（Seed `{base_seed}..{base_seed + n_episodes - 1}`、1:00〜14:00 純粋 1v1）から自動生成したマッチアップ攻略レポートです。",
        "",
        f"- **青設定 ({blue_label})**: `{blue_setup}`",
        f"- **赤設定 ({red_label})**: `{red_setup}`",
        "",
        "## 1. 14分間マッチアップ総合指標 & 実戦基準チェック",
        "",
        "| 指標 (14:00 平均) | " + blue_label + " (青) | " + red_label + " (赤) | 実戦 Top 1v1 目安 |",
        "| :--- | :---: | :---: | :---: |",
        f"| **CS @ 14m** | {mean(blue_cs_list):.1f} | {mean(red_cs_list):.1f} | 70 – 110 |",
        f"| **キル / デス** | {mean(k for k, _ in blue_kd_list):.1f} / {mean(d for _, d in blue_kd_list):.1f} | {mean(k for k, _ in red_kd_list):.1f} / {mean(d for _, d in red_kd_list):.1f} | 合計 1 – 5 キル |",
        f"| **獲得プレート** | {mean(blue_plates_list):.2f} | {mean(red_plates_list):.2f} | 0 – 2 |",
        f"| **初回リコール時刻** | {b_first_rec_str} | {r_first_rec_str} | 220 – 360s |",
        f"| **初回購入リコール** | {b_first_shop_str} | {r_first_shop_str} | 220 – 360s |",
        f"| **自陣T1裏 生存待機率** | {b_t1_pct:.1f}% | {r_t1_pct:.1f}% | < 20% |",
        "",
        f"- **平均ゴールド差 @ 14m（青視点）**: `{mean(gold_diff_list):+.1f}g`（中央値 `{median(gold_diff_list):+.0f}g`）",
        f"- **平均 XP 差 @ 14m（青視点）**: `{mean(xp_diff_list):+.1f}`",
        f"- **試合あたり合計ソロキル数**: `{mean(total_kills_list):.1f}`",
        "",
        "---",
        "",
        "## 2. レベル帯別の最適行動シェア",
        "",
        f"| レベル帯 | {blue_label} (青) 上位行動 | {red_label} (赤) 上位行動 |",
        "| :--- | :--- | :--- |",
    ]

    for band in LEVEL_BANDS:
        lines.append(
            f"| **{band}** | {_format_top_actions(b_col.by_level[band])} | {_format_top_actions(r_col.by_level[band])} |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 3. 状況別の判断マトリクス",
        "",
        "### 3-A. 体力差（Self HP% − Opp HP%）別の立ち回り",
        "",
        f"| HP 状況 | {blue_label} (青) | {red_label} (赤) |",
        "| :--- | :--- | :--- |",
    ])
    for bucket in HP_BUCKETS:
        lines.append(f"| **{bucket}** | {_format_top_actions(b_col.by_hp[bucket], 2)} | {_format_top_actions(r_col.by_hp[bucket], 2)} |")

    lines.extend([
        "",
        "### 3-B. ミニオンウェーブ数差別の立ち回り",
        "",
        f"| ウェーブ状況 | {blue_label} (青) | {red_label} (赤) |",
        "| :--- | :--- | :--- |",
    ])
    for bucket in WAVE_BUCKETS:
        lines.append(f"| **{bucket}** | {_format_top_actions(b_col.by_wave[bucket], 2)} | {_format_top_actions(r_col.by_wave[bucket], 2)} |")

    lines.extend([
        "",
        "### 3-C. レーン立ち位置（自陣側 `s_self`）別の立ち回り",
        "",
        f"| レーン位置 | {blue_label} (青) | {red_label} (赤) |",
        "| :--- | :--- | :--- |",
    ])
    for bucket in ZONE_BUCKETS:
        lines.append(f"| **{bucket}** | {_format_top_actions(b_col.by_zone[bucket], 2)} | {_format_top_actions(r_col.by_zone[bucket], 2)} |")

    lines.extend([
        "",
        "---",
        "",
        "## 4. リコール＆コア装備購入パターン",
        "",
    ])
    for col in (b_col, r_col):
        top_first = ", ".join(f"`{k}` ({v}回)" for k, v in col.first_shop_bundles.most_common(3)) or "記録なし"
        top_all = ", ".join(f"`{k}` ({v}回)" for k, v in col.all_bought_items.most_common(5)) or "記録なし"
        rec2_str = f"{mean(col.second_recall_secs):.1f}s" if col.second_recall_secs else "N/A"
        first_s_str = f"{mean(col.first_shop_secs):.1f}s" if col.first_shop_secs else "N/A"
        lines.extend([
            f"### {col.label}",
            f"- **初回購入タイミング**: 平均 `{first_s_str}` / 2回目購入平均 `{rec2_str}`",
            f"- **主な初回購入セット**: {top_first}",
            f"- **14分までの頻出購入アイテム**: {top_all}",
            "",
        ])

    lines.extend([
        "---",
        "",
        "## 5. データから抽出した実戦ポイント",
        "",
    ])
    for col, opp_col in ((b_col, r_col), (r_col, b_col)):
        lv12_top = col.by_level["Lv1-2"].most_common(1)
        lv68_top = col.by_level["Lv6-8"].most_common(2)
        lv6_total = max(1, sum(col.by_level["Lv6-8"].values()))
        r_share = col.by_level["Lv6-8"].get("ALL_IN_R", 0) / lv6_total * 100.0
        w_adv_top = col.by_wave[WAVE_BUCKETS[0]].most_common(1)
        w_dis_top = col.by_wave[WAVE_BUCKETS[2]].most_common(1)
        hp_dis_top = col.by_hp[HP_BUCKETS[2]].most_common(2)
        first_item = col.first_shop_bundles.most_common(1)
        first_t = f"{mean(col.first_shop_secs):.0f}秒" if col.first_shop_secs else "未計測"

        lv12_desc = f"`{lv12_top[0][0]}` ({lv12_top[0][1] / max(1, sum(col.by_level['Lv1-2'].values())) * 100:.1f}%)" if lv12_top else "N/A"
        lv68_desc = " / ".join(f"`{a}` ({n / lv6_total * 100:.1f}%)" for a, n in lv68_top) if lv68_top else "N/A"
        w_adv_desc = f"`{w_adv_top[0][0]}`" if w_adv_top else "N/A"
        w_dis_desc = f"`{w_dis_top[0][0]}`" if w_dis_top else "N/A"
        hp_dis_desc = " / ".join(f"`{a}`" for a, _ in hp_dis_top) if hp_dis_top else "N/A"
        shop_desc = f"`{first_item[0][0]}`" if first_item else "状況次第"

        lines.extend([
            f"### {col.label} 視点（対面: {opp_col.label}）",
            f"- **Lv1〜2 の基本方針**: 最優先行動は {lv12_desc}。序盤の無理な殴り合いよりも CS 取得とウェーブ主導権の確保が軸になります。",
            f"- **Lv6〜8 の主軸 & R 判断**: 主力行動は {lv68_desc}（`ALL_IN_R` 選択率 `{r_share:.1f}%`）。相手のHPを削った確殺ラインでのみ `R` へ繋ぐ動きが安定しています。",
            f"- **ウェーブ管理の切り替え**: ミニオン有利時は {w_adv_desc} で主導権を押し付け、逆にミニオン不利時は {w_dis_desc} で余計なミニオンアグロを避けています。",
            f"- **不利状況・リコール基準**: HP 不利時は {hp_dis_desc} で安全に凌ぎ、**約 {first_t}** 前後での初回購入（代表例: {shop_desc}）を目標にリセットするとテンポを維持できます。",
            "",
        ])

    report = "\n".join(lines)
    if output_path is not None:
        out_file = Path(output_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(report, encoding="utf-8")
    return report
