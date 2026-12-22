from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Callable

from .mechanics import ACTION_NAMES, TopLaneSimEngine
from .playbook import (
    HP_BUCKETS,
    LEVEL_BANDS,
    WAVE_BUCKETS,
    ZONE_BUCKETS,
    _hp_bucket,
    _level_band,
    _wave_bucket,
    _zone_bucket,
)

EvalFn = Callable[[list[float], list[bool]], tuple[list[float], float]]


def make_ppo_eval_fn(model_path: Path) -> tuple[EvalFn, int]:
    """Load a MaskablePPO .zip and return an evaluator returning (action_probs, value)."""
    import numpy as np
    import torch
    from sb3_contrib import MaskablePPO

    loaded = MaskablePPO.load(str(model_path), device="cpu")
    policy = loaded.policy
    policy.eval()
    obs_dim = int(loaded.observation_space.shape[0])

    def _evaluate(obs: list[float], mask: list[bool]) -> tuple[list[float], float]:
        obs_arr = np.asarray(obs, dtype=np.float32).reshape(1, -1)
        with torch.no_grad():
            obs_t = torch.as_tensor(obs_arr, dtype=torch.float32)
            features = policy.extract_features(obs_t)
            latent_pi, latent_vf = policy.mlp_extractor(features)
            logits = policy.action_net(latent_pi).cpu().numpy()[0]
            value = float(policy.value_net(latent_vf).cpu().numpy()[0, 0])

        masked = np.where(np.asarray(mask, dtype=bool), logits, -1e9)
        m = float(np.max(masked))
        exps = np.where(masked <= -1e8, 0.0, np.exp(masked - m))
        s = float(np.sum(exps))
        probs = (exps / s).tolist() if s > 0 else [1.0 / len(logits)] * len(logits)
        return probs, value

    return _evaluate, obs_dim


def _top_actions_from_probs(probs: list[float], top_k: int = 3) -> list[dict[str, Any]]:
    indexed = sorted(enumerate(probs), key=lambda kv: kv[1], reverse=True)[:top_k]
    return [
        {
            "action": idx,
            "name": ACTION_NAMES[idx] if idx < len(ACTION_NAMES) else f"ACTION_{idx}",
            "prob": round(float(p), 4),
        }
        for idx, p in indexed
    ]


def _top_actions_from_counter(counter: Counter[int], top_k: int = 3) -> list[dict[str, Any]]:
    total = sum(counter.values())
    if total <= 0:
        return []
    return [
        {
            "action": act,
            "name": ACTION_NAMES[act] if act < len(ACTION_NAMES) else f"ACTION_{act}",
            "prob": round(cnt / total, 4),
        }
        for act, cnt in counter.most_common(top_k)
    ]


def _diagnose_blunder(
    human_action: str,
    ai_top: str,
    *,
    self_lvl: int,
    opp_lvl: int,
    self_hp_pct: int,
    opp_hp_pct: int,
    ally_minions: int,
    enemy_minions: int,
    lane_zone: str,
) -> tuple[str, str]:
    """Generate a Japanese diagnosis and actionable advice for a blunder moment."""
    aggressive_acts = {"TRADE_Q", "EXTENDED_E", "ALL_IN_R", "POKE_AA", "PUSH_WAVE"}
    defensive_acts = {"RETREAT", "HOLD_SPACE", "FREEZE_THIN", "RECALL", "DEFENSIVE_W", "SIDESTEP"}

    if opp_lvl > self_lvl and human_action in aggressive_acts:
        return (
            f"相手が Lv{opp_lvl} 先行（自分 Lv{self_lvl}）のタイミングで前に出てトレードを仕掛けています。",
            f"レベル先行時は無理に戦わず、{ai_top} で経験値圏内を保ちつつ次のレベルアップを待つのが安全です。",
        )
    if enemy_minions - ally_minions >= 2 and human_action in aggressive_acts:
        return (
            f"敵ミニオンが {enemy_minions} 体（味方 {ally_minions} 体）とウェーブ不利の中で戦闘しています。",
            f"ミニオンダメージが重なるため、まずは {ai_top} で距離を取り、タワー前へ引いてから CS を回収しましょう。",
        )
    if self_hp_pct <= 35 and ai_top == "RECALL" and human_action != "RECALL":
        return (
            f"HP {self_hp_pct}% の危険水域でレーンに居座り、ソロキルまたは大幅な CS ロストに繋がっています。",
            "HP が 35% を切ったら無理にウェーブを触らず、安全な位置から早めにリコール（RECALL）して復帰しましょう。",
        )
    if self_hp_pct + 15 < opp_hp_pct and human_action in aggressive_acts:
        return (
            f"HP 不利（自分 {self_hp_pct}% vs 相手 {opp_hp_pct}%）の状態で強気な行動を取っています。",
            f"HP 差がついている間は {ai_top} を優先し、スキルクールダウンや回復を待ってから仕掛けましょう。",
        )
    if lane_zone.startswith("敵陣") and ai_top in defensive_acts and human_action not in defensive_acts:
        return (
            "敵タワー寄りまで深く押し込んだ状態で引き際が遅れています。",
            f"押し込み切った直後は {ai_top} で一度テンポをリセット（リコールや位置調整）すると有利を維持できます。",
        )
    return (
        f"{lane_zone}（HP {self_hp_pct}% vs {opp_hp_pct}% / ミニオン {ally_minions} vs {enemy_minions}）で {human_action} を選択し、形勢を大きく落としています。",
        f"この局面では AI は {ai_top} を最有力としており、リスクを抑えた判断が有効でした。",
    )


class CoachRecorder:
    """Records player decisions and evaluates them with a trained PPO model (Actor + Critic)."""

    def __init__(
        self,
        eval_fn: EvalFn,
        *,
        human_side: int = 0,
        human_label: str = "You",
        ai_label: str = "PPO AI",
        sample_interval_sec: float = 0.8,
    ) -> None:
        self.eval_fn = eval_fn
        self.human_side = human_side
        self.human_label = human_label
        self.ai_label = ai_label
        self.sample_interval_sec = max(0.2, sample_interval_sec)
        self._last_recorded_t = -999.0
        self.steps: list[dict[str, Any]] = []
        self.first_recall_sec: float | None = None

    def record_step(self, engine: TopLaneSimEngine, human_action: int) -> None:
        c = engine.champs[self.human_side]
        o = engine.champs[1 - self.human_side]

        if self.first_recall_sec is None and c.recall_channel > 0.0 and engine.t >= 60.0:
            self.first_recall_sec = round(engine.t, 1)

        if engine.t - self._last_recorded_t < self.sample_interval_sec:
            return
        if c.is_dead:
            return

        self._last_recorded_t = engine.t
        obs = engine.get_observation(self.human_side)
        mask = engine.get_action_mask(self.human_side)
        probs, value = self.eval_fn(obs, mask)
        top_actions = _top_actions_from_probs(probs, top_k=3)

        ally_m = sum(1 for m in engine.minions if m.hp > 0 and m.side == self.human_side)
        enemy_m = sum(1 for m in engine.minions if m.hp > 0 and m.side != self.human_side)
        lane_pos = c.pos if self.human_side == 0 else (1.0 - c.pos)

        self.steps.append(
            {
                "t": round(engine.t, 1),
                "value": round(float(value), 4),
                "goldDiff": int(round(c.total_gold - o.total_gold)),
                "csDiff": int(c.cs - o.cs),
                "xpDiff": int(round(c.xp - o.xp)),
                "selfHpFrac": round(max(0.0, min(1.0, c.hp / max(1.0, c.max_hp))), 3),
                "oppHpFrac": round(max(0.0, min(1.0, o.hp / max(1.0, o.max_hp))), 3),
                "selfLevel": int(c.level),
                "oppLevel": int(o.level),
                "allyMinions": ally_m,
                "enemyMinions": enemy_m,
                "lanePos": round(lane_pos, 3),
                "humanAction": int(human_action),
                "humanActionName": ACTION_NAMES[human_action] if human_action < len(ACTION_NAMES) else f"ACTION_{human_action}",
                "aiTopAction": top_actions[0]["action"],
                "aiTopActionName": top_actions[0]["name"],
                "aiTopProb": top_actions[0]["prob"],
                "aiTop3": top_actions,
            }
        )

    def build_report(self, engine: TopLaneSimEngine) -> dict[str, Any]:
        c = engine.champs[self.human_side]
        o = engine.champs[1 - self.human_side]

        # Compute value deltas over a short lookahead (~2.4s = ~3 recorded samples)
        lookahead = 3
        timeline: list[dict[str, Any]] = []
        for idx, st in enumerate(self.steps):
            nxt_idx = min(len(self.steps) - 1, idx + lookahead)
            delta = round(self.steps[nxt_idx]["value"] - st["value"], 4)
            entry = {k: v for k, v in st.items() if k != "aiTop3"}
            entry["valueDelta"] = delta
            entry["isBlunder"] = False
            timeline.append(entry)

        # Detect top blunders with minimum 12s spacing
        candidates = [
            (i, timeline[i]["valueDelta"])
            for i in range(len(timeline))
            if timeline[i]["valueDelta"] < -0.15
            and timeline[i]["humanAction"] != timeline[i]["aiTopAction"]
        ]
        candidates.sort(key=lambda item: item[1])

        selected_indices: list[int] = []
        for idx, _drop in candidates:
            t_cur = timeline[idx]["t"]
            if all(abs(t_cur - timeline[prev]["t"]) >= 12.0 for prev in selected_indices):
                selected_indices.append(idx)
            if len(selected_indices) >= 5:
                break

        blunders: list[dict[str, Any]] = []
        for rank, idx in enumerate(selected_indices, start=1):
            st = self.steps[idx]
            tl = timeline[idx]
            tl["isBlunder"] = True
            drop = abs(tl["valueDelta"])
            severity = "critical" if drop >= 0.6 else ("major" if drop >= 0.35 else "minor")
            lane_zone = _zone_bucket(st["lanePos"])
            self_hp_pct = int(round(st["selfHpFrac"] * 100))
            opp_hp_pct = int(round(st["oppHpFrac"] * 100))
            diagnosis, advice = _diagnose_blunder(
                st["humanActionName"],
                st["aiTopActionName"],
                self_lvl=st["selfLevel"],
                opp_lvl=st["oppLevel"],
                self_hp_pct=self_hp_pct,
                opp_hp_pct=opp_hp_pct,
                ally_minions=st["allyMinions"],
                enemy_minions=st["enemyMinions"],
                lane_zone=lane_zone,
            )
            blunders.append(
                {
                    "rank": rank,
                    "t": st["t"],
                    "valueBefore": st["value"],
                    "valueAfter": round(st["value"] + tl["valueDelta"], 4),
                    "valueDrop": round(drop, 4),
                    "severity": severity,
                    "humanAction": st["humanActionName"],
                    "aiRecommendations": st["aiTop3"],
                    "context": {
                        "selfLevel": st["selfLevel"],
                        "oppLevel": st["oppLevel"],
                        "selfHpPct": self_hp_pct,
                        "oppHpPct": opp_hp_pct,
                        "allyMinions": st["allyMinions"],
                        "enemyMinions": st["enemyMinions"],
                        "laneZone": lane_zone,
                        "goldDiff": st["goldDiff"],
                    },
                    "diagnosis": diagnosis,
                    "advice": advice,
                }
            )

        # Bucket statistics (playbook 4 axes)
        bucket_human: dict[tuple[str, str], Counter[int]] = defaultdict(Counter)
        bucket_ai: dict[tuple[str, str], Counter[int]] = defaultdict(Counter)
        bucket_agree: dict[tuple[str, str], int] = defaultdict(int)
        bucket_delta_sum: dict[tuple[str, str], float] = defaultdict(float)
        bucket_count: dict[tuple[str, str], int] = defaultdict(int)

        agree_total = 0
        for st, tl in zip(self.steps, timeline):
            matched = 1 if st["humanAction"] == st["aiTopAction"] else 0
            agree_total += matched
            keys = [
                ("level", _level_band(st["selfLevel"])),
                ("hp", _hp_bucket(st["selfHpFrac"], st["oppHpFrac"])),
                ("wave", _wave_bucket(st["allyMinions"], st["enemyMinions"])),
                ("zone", _zone_bucket(st["lanePos"])),
            ]
            for cat, bname in keys:
                k = (cat, bname)
                bucket_human[k][st["humanAction"]] += 1
                bucket_ai[k][st["aiTopAction"]] += 1
                bucket_agree[k] += matched
                bucket_delta_sum[k] += tl["valueDelta"]
                bucket_count[k] += 1

        ordered_buckets = (
            [("level", b) for b in LEVEL_BANDS]
            + [("hp", b) for b in HP_BUCKETS]
            + [("wave", b) for b in WAVE_BUCKETS]
            + [("zone", b) for b in ZONE_BUCKETS]
        )
        buckets: list[dict[str, Any]] = []
        for cat, bname in ordered_buckets:
            cnt = bucket_count[(cat, bname)]
            if cnt <= 0:
                continue
            buckets.append(
                {
                    "category": cat,
                    "bucket": bname,
                    "steps": cnt,
                    "humanTopActions": _top_actions_from_counter(bucket_human[(cat, bname)], 3),
                    "aiTopActions": _top_actions_from_counter(bucket_ai[(cat, bname)], 3),
                    "agreementRate": round(bucket_agree[(cat, bname)] / cnt, 3),
                    "avgValueDelta": round(bucket_delta_sum[(cat, bname)] / cnt, 4),
                }
            )

        gold_diff = int(round(c.total_gold - o.total_gold))
        cs_diff = int(c.cs - o.cs)
        agreement_rate = round(agree_total / max(1, len(self.steps)), 3)

        strengths: list[str] = []
        improvements: list[str] = []

        if cs_diff >= 5:
            strengths.append(f"CS で +{cs_diff} のリードを作れており、レーン戦の収入基盤が安定しています。")
        elif cs_diff <= -8:
            improvements.append(f"CS 差が {cs_diff} と離れています。トレードよりラストヒット（LAST_HIT）とウェーブ調整の優先度を上げましょう。")

        if agreement_rate >= 0.45:
            strengths.append(f"AI の最善手との一致率が {agreement_rate * 100:.1f}% と高く、基礎判断が安定しています。")
        else:
            improvements.append(f"AI 推奨手との一致率が {agreement_rate * 100:.1f}% です。まずは悪手トップ3の局面から判断のズレを確認しましょう。")

        if c.deaths == 0:
            strengths.append("デス 0 回でレーン戦を終えられており、リスク管理が優秀です。")
        elif c.deaths >= 2:
            improvements.append(f"{c.deaths} デスが大きなゴールド差に繋がっています。HP 不利・レベル先行時の引き際を早めましょう。")

        if self.first_recall_sec is not None and self.first_recall_sec > 300:
            improvements.append(f"初回リコールが {int(self.first_recall_sec)} 秒とやや遅めです。装備差がつく前に 3:30〜4:30 目安での自主リコールを意識しましょう。")

        if not strengths:
            strengths.append("最後まで諦めずにレーン戦を継続できており、悪手箇所を修正すれば勝率を大きく伸ばせます。")
        if not improvements:
            improvements.append("大きな破綻はありません。有利時の押し込みとリコールテンポをさらに磨くと完璧です。")

        result = "win" if gold_diff >= 250 else ("loss" if gold_diff <= -250 else "even")

        return {
            "format": "lol_stats_coaching_v1",
            "generatedAt": datetime.now(timezone.utc).isoformat(),
            "match": {
                "humanSide": "blue" if self.human_side == 0 else "red",
                "humanChamp": c.champion_key,
                "aiChamp": o.champion_key,
                "humanLabel": self.human_label,
                "aiLabel": self.ai_label,
                "durationSec": round(engine.t, 1),
                "result": result,
                "summary": {
                    "goldDiff": gold_diff,
                    "csDiff": cs_diff,
                    "humanCs": int(c.cs),
                    "aiCs": int(o.cs),
                    "humanKills": int(c.kills),
                    "humanDeaths": int(c.deaths),
                    "firstRecallSec": self.first_recall_sec,
                    "aiAgreementRate": agreement_rate,
                    "blunderCount": len(blunders),
                },
            },
            "strengths": strengths,
            "improvements": improvements,
            "blunders": blunders,
            "buckets": buckets,
            "timeline": timeline,
        }

    def save_report(self, engine: TopLaneSimEngine, out_path: Path) -> Path:
        report = self.build_report(engine)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        return out_path
