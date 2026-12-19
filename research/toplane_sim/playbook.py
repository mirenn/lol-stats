from __future__ import annotations

from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median
from typing import Any, Callable

from .champions import ITEMS
from .mechanics import ACTION_NAMES, Action, TopLaneSimEngine, dist_2d

PolicyFn = Callable[[list[float], list[bool], TopLaneSimEngine, int], int]
ValueFn = Callable[[list[float]], float]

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
        self.item_episodes: Counter[str] = Counter()
        self.shop_branches: Counter[str] = Counter()
        self.ward_uses = 0
        self.second_recall_secs: list[float] = []
        self.cond_trials: dict[str, int] = defaultdict(int)
        self.cond_commits: dict[str, int] = defaultdict(int)


def _setup_probe_engine(
    engine_factory: Callable[[int], TopLaneSimEngine],
    seed: int,
    *,
    level: int = 4,
    setup_fn: Callable[[TopLaneSimEngine], None],
) -> TopLaneSimEngine:
    eng = engine_factory(seed)
    eng.t = 360.0 if level >= 6 else 210.0
    eng.next_wave_time = eng.t + 30.0
    eng.minions = []
    for side in (0, 1):
        c = eng.champs[side]
        c.pos = 0.495 if side == 0 else 0.518
        c.lat = 0.0
        c.in_bush = False
        xp_target = {1: 0, 2: 280, 3: 660, 4: 1140, 5: 1720, 6: 2400}.get(level, 2400)
        if xp_target > c.xp:
            eng._grant_xp(c, xp_target - c.xp)
        c.hp = c.max_hp
        c.shield = 0.0
        c.resource = c.max_resource
        c.q_cd = 0.0
        c.w_cd = 0.0
        c.e_cd = 0.0
        c.r_cd = 0.0
        c.bp_cd = 40.0
        c.bp_active_rem = 0.0
        c.bp_procs_rem = 0
        c.w_shield_rem = 0.0
        c.w_dr_rem = 0.0
        c.w_counter_ready = False
        c.e_spin_rem = 0.0
    setup_fn(eng)
    return eng


def _eval_3s_branch(
    engine_factory: Callable[[int], TopLaneSimEngine],
    blue_policy: PolicyFn,
    red_policy: PolicyFn,
    blue_value_fn: ValueFn | None,
    red_value_fn: ValueFn | None,
    *,
    seed: int,
    side: int,
    commit_action: int,
    level: int,
    setup_fn: Callable[[TopLaneSimEngine], None],
) -> tuple[float, float]:
    eng = _setup_probe_engine(engine_factory, seed, level=level, setup_fn=setup_fn)
    c0, opp0 = eng.champs[side], eng.champs[1 - side]
    init_self_hp = c0.hp / max(1.0, c0.max_hp)
    init_opp_hp = opp0.hp / max(1.0, opp0.max_hp)
    total_rew = 0.0
    n_probe_steps = max(1, int(round(3.0 / getattr(eng, "decision_dt", 0.5))))
    for step_idx in range(n_probe_steps):
        ob_b, mb_b = eng.get_observation(0), eng.get_action_mask(0)
        ob_r, mb_r = eng.get_observation(1), eng.get_action_mask(1)
        if step_idx == 0:
            if side == 0:
                ab = int(commit_action) if mb_b[int(commit_action)] else int(Action.HOLD_SPACE)
                ar = int(red_policy(ob_r, mb_r, eng, 1))
            else:
                ab = int(blue_policy(ob_b, mb_b, eng, 0))
                ar = int(commit_action) if mb_r[int(commit_action)] else int(Action.HOLD_SPACE)
        else:
            ab = int(blue_policy(ob_b, mb_b, eng, 0))
            ar = int(red_policy(ob_r, mb_r, eng, 1))
        _, r, term, trunc, _ = eng.step(ab, ar, agent_side=side)
        total_rew += r
        if term or trunc:
            break
    val_fn = blue_value_fn if side == 0 else red_value_fn
    if val_fn is not None:
        total_rew += 0.5 * float(val_fn(eng.get_observation(side)))
    c1, opp1 = eng.champs[side], eng.champs[1 - side]
    end_self_hp = 0.0 if c1.is_dead else (c1.hp / max(1.0, c1.max_hp))
    end_opp_hp = 0.0 if opp1.is_dead else (opp1.hp / max(1.0, opp1.max_hp))
    hp_edge = ((end_self_hp - init_self_hp) - (end_opp_hp - init_opp_hp)) * 100.0
    return total_rew, hp_edge


def _probe_counterfactual_micro_rules(
    engine_factory: Callable[[int], TopLaneSimEngine],
    blue_policy: PolicyFn,
    red_policy: PolicyFn,
    blue_value_fn: ValueFn | None,
    red_value_fn: ValueFn | None,
    base_seed: int,
    *,
    red_champ: str = "Ambessa",
) -> list[dict[str, Any]]:
    def _s_amb_w_up(e: TopLaneSimEngine) -> None:
        r = e.champs[1]
        r.w_shield_rem = 1.5
        r.w_counter_ready = True
        r.shield = 95.0

    def _s_amb_w_down(e: TopLaneSimEngine) -> None:
        e.champs[1].w_cd = 14.0

    def _s_ks_w_up(e: TopLaneSimEngine) -> None:
        r = e.champs[1]
        r.w_dr_rem = 1.25

    def _s_ks_w_down(e: TopLaneSimEngine) -> None:
        e.champs[1].w_dr_rem = 0.0
        e.champs[1].w_cd = 12.0

    def _s_amb_bp_up(e: TopLaneSimEngine) -> None:
        r = e.champs[1]
        r.bp_active_rem = 1.5
        r.bp_procs_rem = 3
        r.bp_cd = 45.0

    def _s_amb_bp_down(e: TopLaneSimEngine) -> None:
        e.champs[1].bp_cd = 45.0
        e.champs[1].bp_active_rem = 0.0

    def _s_garen_q_up(e: TopLaneSimEngine) -> None:
        e.champs[0].q_cd = 0.0

    def _s_garen_q_down(e: TopLaneSimEngine) -> None:
        e.champs[0].q_cd = 7.5

    def _s_garen_e_spin(e: TopLaneSimEngine) -> None:
        e.champs[0].e_spin_rem = 2.5
        e.champs[0].e_cd = 8.0

    def _s_garen_e_down(e: TopLaneSimEngine) -> None:
        e.champs[0].e_spin_rem = 0.0
        e.champs[0].e_cd = 7.5

    def _s_low_amb_w_up(e: TopLaneSimEngine) -> None:
        r = e.champs[1]
        r.hp = r.max_hp * 0.42
        r.w_shield_rem = 1.5
        r.w_counter_ready = True
        r.shield = 110.0

    def _s_low_amb_w_down(e: TopLaneSimEngine) -> None:
        r = e.champs[1]
        r.hp = r.max_hp * 0.42
        r.w_cd = 14.0

    def _s_low_ks_def_up(e: TopLaneSimEngine) -> None:
        r = e.champs[1]
        r.hp = r.max_hp * 0.42
        r.w_dr_rem = 1.25
        r.w_shield_rem = 2.0
        r.shield = 120.0

    def _s_low_ks_def_down(e: TopLaneSimEngine) -> None:
        r = e.champs[1]
        r.hp = r.max_hp * 0.42
        r.w_dr_rem = 0.0
        r.w_shield_rem = 0.0
        r.shield = 0.0
        r.w_cd = 12.0
        r.e_cd = 9.0

    def _s_aa_q3_ready(e: TopLaneSimEngine) -> None:
        r = e.champs[1]
        r.aatrox_q_stage = 2
        r.aatrox_q_window = 3.5
        r.q_cd = 0.0
        r.e_cd = 0.0

    def _s_aa_q3_down(e: TopLaneSimEngine) -> None:
        r = e.champs[1]
        r.aatrox_q_stage = 0
        r.aatrox_q_window = 0.0
        r.q_cd = 10.0
        r.e_cd = 7.0

    def _s_aa_r_up(e: TopLaneSimEngine) -> None:
        r = e.champs[1]
        r.aatrox_r_rem = 7.0
        r.w_cd = 0.0

    def _s_aa_r_down(e: TopLaneSimEngine) -> None:
        r = e.champs[1]
        r.aatrox_r_rem = 0.0
        r.r_cd = 80.0
        r.w_cd = 16.0

    def _s_low_aa_r_up(e: TopLaneSimEngine) -> None:
        r = e.champs[1]
        r.hp = r.max_hp * 0.42
        r.aatrox_r_rem = 7.0
        r.aatrox_w_tether_rem = 1.2

    def _s_low_aa_r_down(e: TopLaneSimEngine) -> None:
        r = e.champs[1]
        r.hp = r.max_hp * 0.42
        r.aatrox_r_rem = 0.0
        r.aatrox_w_tether_rem = 0.0
        r.q_cd = 9.0
        r.w_cd = 16.0

    def _s_teemo_blind_on(e: TopLaneSimEngine) -> None:
        e.champs[0].blind_rem = 2.0
        e.champs[1].q_cd = 6.5

    def _s_teemo_blind_off(e: TopLaneSimEngine) -> None:
        e.champs[0].blind_rem = 0.0
        e.champs[1].q_cd = 6.5

    def _s_teemo_q_up(e: TopLaneSimEngine) -> None:
        e.champs[1].q_cd = 0.0
        e.champs[1].resource = e.champs[1].max_resource

    def _s_teemo_q_down(e: TopLaneSimEngine) -> None:
        e.champs[1].q_cd = 6.5

    def _s_teemo_w_up(e: TopLaneSimEngine) -> None:
        e.champs[1].teemo_w_active_rem = 2.5

    def _s_teemo_w_down(e: TopLaneSimEngine) -> None:
        e.champs[1].teemo_w_active_rem = 0.0
        e.champs[1].w_cd = 12.0

    def _s_low_teemo_q_up(e: TopLaneSimEngine) -> None:
        e.champs[1].hp = e.champs[1].max_hp * 0.42
        e.champs[0].blind_rem = 2.0

    def _s_low_teemo_q_down(e: TopLaneSimEngine) -> None:
        e.champs[1].hp = e.champs[1].max_hp * 0.42
        e.champs[0].blind_rem = 0.0
        e.champs[1].q_cd = 6.5

    if red_champ == "KSante":
        scenarios = [
            (0, int(Action.TRADE_Q), 4, "ガレン Q vs カサンテ W(パスメーカー)軽減中", "相手W軽減中", "相手W CD中", _s_ks_w_up, _s_ks_w_down,
             "カサンテが `W`（パスメーカー 40%軽減）構え中は `TRADE_Q` を叩き込まず、終了後の CD 窓まで `HOLD_SPACE`/`LAST_HIT` で待つ"),
            (0, int(Action.EXTENDED_E), 4, "ガレン E vs カサンテ W構え/ボーンアーマー", "相手防御展開中", "相手防御CD中", _s_amb_bp_up, _s_amb_bp_down,
             "カサンテの軽減ウィンドウ中に `E` を吐くとアーマー低下も通しづらいため、防御が切れてから `E` 回転で防御を削る"),
            (1, int(Action.EXTENDED_E), 4, "カサンテ E/Q仕掛け vs ガレン Q温存", "相手Q(サイレンス)可能", "相手Q CD中", _s_garen_q_up, _s_garen_q_down,
             "ガレンが `Q`（サイレンス）温存中は無理な密着コンボを避け、`Q` を消費させてから `Q3`/`W` 絡みで反転する"),
            (1, int(Action.ALL_IN_R), 6, "Lv6 カサンテ R(オールアウト) vs ガレン E回転中", "相手E回転中", "相手E CD中", _s_garen_e_spin, _s_garen_e_down,
             "ガレンの `E` 回転中に `R`（最大HPが65%に減少）を切ると逆に確殺ラインへ入るため、`E` 終了まで `W` や `Q` で耐えてから `R` を切る"),
            (0, int(Action.ALL_IN_R), 6, "Lv6 ガレン R(敵HP42%) vs カサンテ Eシールド+W軽減", "相手W+E防御中", "相手防御CD中", _s_low_ks_def_up, _s_low_ks_def_down,
             "確定ダメージのガレン `R` でもカサンテ `E` シールドと `W` 軽減(40%)には吸われるため、両方を吐かせた直後に `R` を叩き込む"),
        ]
    elif red_champ == "Aatrox":
        scenarios = [
            (0, int(Action.TRADE_Q), 4, "ガレン Q vs エイトロックス Q3(E位置調整)構え", "相手Q3+E構え中", "相手Q/E CD中", _s_aa_q3_ready, _s_aa_q3_down,
             "エイトロックスの `Q3` スイートスポット（1.5倍+打上げ）待機中に正面から `TRADE_Q` で突っ込むと大ダメージを受けるため、CD落ちまで待つ"),
            (0, int(Action.EXTENDED_E), 6, "Lv6 ガレン E vs エイトロックス R(ワールドエンダー)", "相手R強化中", "相手R効果切れ", _s_aa_r_up, _s_aa_r_down,
             "ワールドエンダー中は攻撃力+回復量が増え殴り合い負けしやすいため、効果切れまで距離を取り、`R` 終了後の窓に `E` 回転で仕掛ける"),
            (1, int(Action.TRADE_Q), 4, "エイトロックス Q仕掛け vs ガレン Q(サイレンス)温存", "相手Q(サイレンス)可能", "相手Q CD中", _s_garen_q_up, _s_garen_q_down,
             "ガレンが `Q` を温存している最中は `Q1→Q2` 連打をサイレンスで止められやすいため、`Q` 消費後の窓にスイートスポットを合わせる"),
            (1, int(Action.ALL_IN_R), 6, "Lv6 エイトロックス R仕掛け vs ガレン E回転中", "相手E回転中", "相手E CD中", _s_garen_e_spin, _s_garen_e_down,
             "ガレンの `E`（ジャッジメント）継続ダメージ中に正面で足を止めず、少し引いて `E` 終了直後から `R`＋`Q` で吸血反転する"),
            (0, int(Action.ALL_IN_R), 6, "Lv6 ガレン R(敵HP42%) vs エイトロックス R吸血+W鎖", "相手R回復+W鎖中", "相手R/W CD中", _s_low_aa_r_up, _s_low_aa_r_down,
             "ワールドエンダー中は通常攻撃・Qの大量回復で確殺ラインから逃げられやすいため、`R`/パッシブAAが落ちた瞬間に `R` 確定斬りを叩き込む"),
        ]
    elif red_champ == "Teemo":
        scenarios = [
            (0, int(Action.TRADE_Q), 4, "ガレン Q vs ティーモ Q(ブラインド効果中)", "ブラインド中", "ブラインド終了後", _s_teemo_blind_on, _s_teemo_blind_off,
             "ブラインド中にガレン `Q` を振るとミス（0ダメージ＋サイレンス不発）になるため、ブラインド中は `E` 回転で削り、解除直後に `Q` を叩き込む"),
            (0, int(Action.EXTENDED_E), 4, "ガレン E vs ティーモ W(駆け足)展開中", "相手W加速中", "相手W CD中", _s_teemo_w_up, _s_teemo_w_down,
             "ティーモが `W`（駆け足）で高速カイトしている最中に無理追いせず、効果切れやブッシュ経由で間合いを詰めて `E` を合わせる"),
            (1, int(Action.POKE_AA), 4, "ティーモ AAハラス vs ガレン Q温存(接近圏内)", "相手Q(接近)可能", "相手Q CD中", _s_garen_q_up, _s_garen_q_down,
             "ガレンが `Q`（スロウ解除＋加速）を温存している間は最大射程を保ちつつ `Q` ブラインドを残し、消費後の窓に毒AAを差し込む"),
            (1, int(Action.TRADE_Q), 4, "ティーモ Q(ブラインド) vs ガレン E回転中", "相手E回転中", "相手E CD中", _s_garen_e_spin, _s_garen_e_down,
             "ガレン `E` はブラインドを貫通してヒットするため、`E` 回転中は `W` や `SIDESTEP` で引き撃ちし、`Q` は次の接近/AA合わせに温存する"),
            (0, int(Action.ALL_IN_R), 6, "Lv6 ガレン R+Q(敵HP42%) vs ブラインド残存", "ブラインド中", "ブラインド切れ", _s_low_teemo_q_up, _s_low_teemo_q_down,
             "ガレン `R`（デマーシアの正義）はブラインドを無視して必中するため、削り切りは `E`＋`R` で決め、AA/Q はブラインド解除に合わせる"),
        ]
    else:
        scenarios = [
            (0, int(Action.TRADE_Q), 4, "ガレン Q vs アンベッサ W展開中", "相手W有効/構え中", "相手W CD中", _s_amb_w_up, _s_amb_w_down,
             "アンベッサが `W`（カウンターシールド）構え中・温存時は `TRADE_Q` を振らず、`W` が切れるまで `HOLD_SPACE`/`LAST_HIT` で待つ"),
            (0, int(Action.EXTENDED_E), 4, "ガレン E vs アンベッサ ボーンアーマー", "相手ボーンアーマー有効", "ボーンアーマーCD中", _s_amb_bp_up, _s_amb_bp_down,
             "アンベッサのボーンアーマー（1.5秒・3回軽減）が残っている間は主力 `E` を温存し、切れた直後に回転を合わせる"),
            (1, int(Action.EXTENDED_E), 4, "アンベッサ E仕掛け vs ガレン Q温存", "相手Q(サイレンス)可能", "相手Q CD中", _s_garen_q_up, _s_garen_q_down,
             "ガレンが `Q`（サイレンス）を温存している間は近接オールインを控え、`Q` を消費させた直後の CD 窓に `E`/`Q` コンボを差し込む"),
            (1, int(Action.EXTENDED_E), 4, "アンベッサ 近接仕掛け vs ガレン E回転中", "相手E回転中", "相手E CD中", _s_garen_e_spin, _s_garen_e_down,
             "ガレンが `E`（ジャッジメント）回転中は接近戦を避けてパッシブダッシュや距離維持でやり過ごし、回転終了後に反撃する"),
            (0, int(Action.ALL_IN_R), 6, "Lv6 ガレン R(敵HP42%) vs 相手Wシールド", "相手Wシールド展開中", "相手W CD中", _s_low_amb_w_up, _s_low_amb_w_down,
             "相手HP 40%台の `R` 確殺狙いはシールド（アンベッサ `W`）を吐かせてから切ると、無効化リスクなく安定して仕留められる"),
        ]

    results: list[dict[str, Any]] = []
    for idx, (side, act_id, lvl, label, state_a_name, state_b_name, fn_a, fn_b, rule_text) in enumerate(scenarios):
        q_a_commit, hp_a_commit = _eval_3s_branch(
            engine_factory, blue_policy, red_policy, blue_value_fn, red_value_fn,
            seed=base_seed + 500 + idx, side=side, commit_action=act_id, level=lvl, setup_fn=fn_a,
        )
        q_a_hold, hp_a_hold = _eval_3s_branch(
            engine_factory, blue_policy, red_policy, blue_value_fn, red_value_fn,
            seed=base_seed + 500 + idx, side=side, commit_action=int(Action.HOLD_SPACE), level=lvl, setup_fn=fn_a,
        )
        q_b_commit, hp_b_commit = _eval_3s_branch(
            engine_factory, blue_policy, red_policy, blue_value_fn, red_value_fn,
            seed=base_seed + 600 + idx, side=side, commit_action=act_id, level=lvl, setup_fn=fn_b,
        )
        q_b_hold, hp_b_hold = _eval_3s_branch(
            engine_factory, blue_policy, red_policy, blue_value_fn, red_value_fn,
            seed=base_seed + 600 + idx, side=side, commit_action=int(Action.HOLD_SPACE), level=lvl, setup_fn=fn_b,
        )
        dq_a = q_a_commit - q_a_hold
        dq_b = q_b_commit - q_b_hold
        dhp_a = hp_a_commit - hp_a_hold
        dhp_b = hp_b_commit - hp_b_hold
        results.append({
            "side": side,
            "label": label,
            "state_a": state_a_name,
            "state_b": state_b_name,
            "dq_a": dq_a,
            "dq_b": dq_b,
            "dhp_a": dhp_a,
            "dhp_b": dhp_b,
            "wait_gain": dq_b - dq_a,
            "hp_gain": dhp_b - dhp_a,
            "rule": rule_text,
        })
    return results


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
    blue_value_fn: ValueFn | None = None,
    red_value_fn: ValueFn | None = None,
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

                    if not opp.is_dead and dist_2d(c.pos, c.lat, opp.pos, opp.lat) <= 0.10:
                        is_commit = act in (int(Action.TRADE_Q), int(Action.EXTENDED_E), int(Action.ALL_IN_R))
                        w_up = (opp.w_shield_rem > 0.0 or opp.w_dr_rem > 0.0) or (opp.w_rank > 0 and opp.w_cd <= 0.0)
                        w_down = opp.w_rank > 0 and opp.w_cd > 0.0 and opp.w_shield_rem <= 0.0 and opp.w_dr_rem <= 0.0
                        q_up = opp.q_rank > 0 and opp.q_cd <= 0.0
                        q_down = opp.q_rank > 0 and opp.q_cd > 0.0
                        e_up = opp.e_spin_rem > 0.0 or (opp.e_rank > 0 and opp.e_cd <= 0.0)
                        e_down = opp.e_rank > 0 and opp.e_cd > 0.0 and opp.e_spin_rem <= 0.0
                        bp_up = opp.bp_active_rem > 0.0
                        bp_down = opp.runes.secondary_defense == "bone_plating" and opp.bp_active_rem <= 0.0 and opp.bp_cd > 0.0
                        for key, flag in (
                            ("opp_w_up", w_up),
                            ("opp_w_down", w_down),
                            ("opp_q_up", q_up),
                            ("opp_q_down", q_down),
                            ("opp_e_up", e_up),
                            ("opp_e_down", e_down),
                            ("opp_bp_up", bp_up),
                            ("opp_bp_down", bp_down),
                        ):
                            if flag:
                                col.cond_trials[key] += 1
                                if is_commit:
                                    col.cond_commits[key] += 1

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
            ep_items: set[str] = set()
            for rc in c.recalls:
                for iid in rc.get("items", []):
                    name = ITEMS[iid].name if iid in ITEMS else str(iid)
                    col.all_bought_items[name] += 1
                    ep_items.add(name)
            for name in ep_items:
                col.item_episodes[name] += 1
            for br, cnt in c.shop_branch_counts.items():
                col.shop_branches[br] += cnt
            col.ward_uses += c.action_counts.get(int(Action.WARD_BUSH), 0)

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
        top_all = ", ".join(
            f"`{k}` ({col.item_episodes.get(k, 0) / max(1, n_episodes) * 100:.0f}% / {v}回)"
            for k, v in col.all_bought_items.most_common(6)
        ) or "記録なし"
        branch_total = sum(col.shop_branches.values())
        if branch_total > 0:
            branch_labels = {"offense": "火力/MS", "armor": "物理防御(AR)", "mr": "魔法防御(MR)", "antiheal": "回復阻害(GW)"}
            branch_str = " / ".join(
                f"{branch_labels.get(br, br)} `{cnt / branch_total * 100:.1f}%`"
                for br, cnt in col.shop_branches.most_common()
            )
        else:
            branch_str = "固定ビルドパス（自動購入）"
        rec2_str = f"{mean(col.second_recall_secs):.1f}s" if col.second_recall_secs else "N/A"
        first_s_str = f"{mean(col.first_shop_secs):.1f}s" if col.first_shop_secs else "N/A"
        lines.extend([
            f"### {col.label}",
            f"- **初回購入タイミング**: 平均 `{first_s_str}` / 2回目購入平均 `{rec2_str}`",
            f"- **ビルド分岐選択比率**: {branch_str}",
            f"- **主な初回購入セット**: {top_first}",
            f"- **14分までの頻出購入アイテム（採用試合率）**: {top_all}",
            f"- **ブッシュワード使用回数**: 試合平均 `{col.ward_uses / max(1, n_episodes):.2f}` 回",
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

    probes = _probe_counterfactual_micro_rules(
        engine_factory,
        blue_policy,
        red_policy,
        blue_value_fn,
        red_value_fn,
        base_seed,
        red_champ=eng0.red_champ_key,
    )

    def _cond_pct(col: _SideCollector, k: str) -> str:
        t = col.cond_trials.get(k, 0)
        if t <= 0:
            return "N/A"
        return f"{col.cond_commits.get(k, 0) / t * 100:.1f}% ({col.cond_commits.get(k, 0)}/{t})"

    lines.extend([
        "---",
        "",
        "## 6. スキル駆け引き・温存ルール（評価値＆反事実プローブ解析）",
        "",
        "### 6-A. 同一盤面での反事実評価値比較（「今すぐ切る」vs「相手スキル消化後まで待つ」）",
        "",
        "| 駆け引きシナリオ | 相手温存/発動中 `ΔQ(3s)` (HP交換差) | 相手CD中 `ΔQ(3s)` (HP交換差) | 待つ価値 (`ΔQ差` / HP利得) |",
        "| :--- | :---: | :---: | :---: |",
    ])
    for pr in probes:
        lines.append(
            f"| **{pr['label']}** | `{pr['dq_a']:+.3f}` ({pr['dhp_a']:+.1f}%) | `{pr['dq_b']:+.3f}` ({pr['dhp_b']:+.1f}%) | **`{pr['wait_gain']:+.3f}`** ({pr['hp_gain']:+.1f}%) |"
        )

    lines.extend([
        "",
        "### 6-B. 実戦アクション選択率の相手CD感度 & ミクロセオリー",
        "",
        f"- **青 ({blue_label}) 交戦距離内の仕掛け率**: 相手 `W` あり `{_cond_pct(b_col, 'opp_w_up')}` → 相手 `W` CD中 `{_cond_pct(b_col, 'opp_w_down')}` ／ 相手 `E` あり `{_cond_pct(b_col, 'opp_e_up')}` → CD中 `{_cond_pct(b_col, 'opp_e_down')}`",
        f"- **赤 ({red_label}) 交戦距離内の仕掛け率**: 相手 `Q` あり `{_cond_pct(r_col, 'opp_q_up')}` → 相手 `Q` CD中 `{_cond_pct(r_col, 'opp_q_down')}` ／ 相手 `E` あり `{_cond_pct(r_col, 'opp_e_up')}` → CD中 `{_cond_pct(r_col, 'opp_e_down')}`",
        "",
    ])
    for pr in sorted(probes, key=lambda x: (x["wait_gain"], x["hp_gain"]), reverse=True):
        side_lbl = blue_label if pr["side"] == 0 else red_label
        lines.append(
            f"- **[{side_lbl}] {pr['label']}**: {pr['rule']}（待った場合の評価値差 `{pr['wait_gain']:+.3f}`、HP交換利得 `{pr['hp_gain']:+.1f}%`）。"
        )
    lines.append("")

    report = "\n".join(lines)
    if output_path is not None:
        out_file = Path(output_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(report, encoding="utf-8")
    return report
