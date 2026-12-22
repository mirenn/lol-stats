import type { CoachingReportJson } from "../types/coach";

export const ACTION_LABELS_JA: Record<string, string> = {
  HOLD_SPACE: "距離維持・様子見",
  PUSH_WAVE: "ウェーブプッシュ",
  FREEZE_THIN: "フリーズ・ミニオン調整",
  LAST_HIT: "ラストヒット優先",
  TRADE_Q: "Q ショートトレード",
  DEFENSIVE_W: "W 防御・いなし",
  EXTENDED_E: "E 継続トレード",
  ALL_IN_R: "R オールイン",
  RETREAT: "撤退・距離を取る",
  RECALL: "リコール",
  TELEPORT_LANE: "TP レーン復帰",
  BUSH_STEP: "ブッシュ活用",
  POKE_AA: "通常攻撃ハラス",
  SIDESTEP: "スキル回避（横移動）",
  WARD_BUSH: "ブッシュワード設置",
  SHOP_OFFENSE: "購入（攻撃装備）",
  SHOP_ARMOR: "購入（物理防御）",
  SHOP_MR: "購入（魔法防御）",
  SHOP_ANTIHEAL: "購入（重傷）",
};

export function formatActionJa(actionName: string): string {
  const label = ACTION_LABELS_JA[actionName];
  return label ? `${label} (${actionName})` : actionName;
}

export function formatMatchTime(sec: number): string {
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return `${m}:${String(s).padStart(2, "0")}`;
}

export const SAMPLE_COACHING_REPORT: CoachingReportJson = {
  format: "lol_stats_coaching_v1",
  generatedAt: "2026-12-20T09:00:00Z",
  match: {
    humanSide: "blue",
    humanChamp: "Garen",
    aiChamp: "Ambessa",
    humanLabel: "You (Garen)",
    aiLabel: "PPO Ambessa (v3)",
    durationSec: 600,
    result: "loss",
    summary: {
      goldDiff: -620,
      csDiff: -9,
      humanCs: 68,
      aiCs: 77,
      humanKills: 1,
      humanDeaths: 2,
      firstRecallSec: 342,
      aiAgreementRate: 0.41,
      blunderCount: 3,
    },
  },
  strengths: [
    "Lv1〜2 の序盤はラストヒットと距離管理が安定しており、評価値を互角以上に維持できています。",
    "Lv6 以降のショートトレード（Q→E）のタイミングは AI 推奨手との一致率が高いです。",
  ],
  improvements: [
    "敵ミニオンが多い（-2体以上）局面で前に出てトレードし、評価値を大きく落とす傾向があります。",
    "初回リコールが 5:42 とやや遅めです。3:40〜4:30 目安で一度装備を整えると中盤のトレードが安定します。",
    "HP 35% 以下の危険水域でウェーブに触り続ける場面が 2 回あり、ソロキルに繋がっています。",
  ],
  blunders: [
    {
      rank: 1,
      t: 195,
      valueBefore: 0.18,
      valueAfter: -0.58,
      valueDrop: 0.76,
      severity: "critical",
      humanAction: "EXTENDED_E",
      aiRecommendations: [
        { action: 8, name: "RETREAT", prob: 0.64 },
        { action: 2, name: "FREEZE_THIN", prob: 0.24 },
        { action: 5, name: "DEFENSIVE_W", prob: 0.09 },
      ],
      context: {
        selfLevel: 3,
        oppLevel: 4,
        selfHpPct: 68,
        oppHpPct: 81,
        allyMinions: 2,
        enemyMinions: 6,
        laneZone: "中央付近 (0.42-0.58)",
        goldDiff: -80,
      },
      diagnosis:
        "相手が Lv4 先行（自分 Lv3）かつ敵ミニオン 6 体（味方 2 体）のウェーブ不利の中で継続トレードを仕掛けています。",
      advice:
        "レベル先行＋ミニオン不利が重なる場面では無理に戦わず、RETREAT でタワー前へ引いて経験値と CS を安全に回収しましょう。",
    },
    {
      rank: 2,
      t: 318,
      valueBefore: -0.32,
      valueAfter: -0.89,
      valueDrop: 0.57,
      severity: "major",
      humanAction: "LAST_HIT",
      aiRecommendations: [
        { action: 9, name: "RECALL", prob: 0.71 },
        { action: 8, name: "RETREAT", prob: 0.21 },
        { action: 0, name: "HOLD_SPACE", prob: 0.05 },
      ],
      context: {
        selfLevel: 5,
        oppLevel: 6,
        selfHpPct: 31,
        oppHpPct: 74,
        allyMinions: 3,
        enemyMinions: 4,
        laneZone: "自陣寄り (s<0.42)",
        goldDiff: -310,
      },
      diagnosis:
        "HP 31% の危険水域かつ相手 Lv6 到達直後にレーンへ居座り、ソロキルに繋がっています。",
      advice:
        "HP が 35% を切り相手が Lv6 に到達したら、1 ウェーブ諦めてでも即リコール（RECALL）して装備と HP を立て直すのが期待値最高です。",
    },
    {
      rank: 3,
      t: 468,
      valueBefore: -0.44,
      valueAfter: -0.83,
      valueDrop: 0.39,
      severity: "major",
      humanAction: "PUSH_WAVE",
      aiRecommendations: [
        { action: 13, name: "SIDESTEP", prob: 0.52 },
        { action: 5, name: "DEFENSIVE_W", prob: 0.31 },
        { action: 8, name: "RETREAT", prob: 0.14 },
      ],
      context: {
        selfLevel: 7,
        oppLevel: 8,
        selfHpPct: 58,
        oppHpPct: 64,
        allyMinions: 4,
        enemyMinions: 3,
        laneZone: "敵陣押し込み (s>0.58)",
        goldDiff: -490,
      },
      diagnosis:
        "敵陣寄りまで押し込んだ場面で、相手のスキル射程内で直線的にプッシュを続けて反撃を受けています。",
      advice:
        "押し込み時は横移動（SIDESTEP）や W 防御（DEFENSIVE_W）を挟み、相手のスキルを空振りさせてから下がるリズムを作りましょう。",
    },
  ],
  buckets: [
    {
      category: "level",
      bucket: "Lv1-2",
      steps: 48,
      humanTopActions: [
        { action: 3, name: "LAST_HIT", prob: 0.44 },
        { action: 0, name: "HOLD_SPACE", prob: 0.29 },
        { action: 4, name: "TRADE_Q", prob: 0.15 },
      ],
      aiTopActions: [
        { action: 3, name: "LAST_HIT", prob: 0.48 },
        { action: 0, name: "HOLD_SPACE", prob: 0.27 },
        { action: 2, name: "FREEZE_THIN", prob: 0.14 },
      ],
      agreementRate: 0.56,
      avgValueDelta: 0.02,
    },
    {
      category: "level",
      bucket: "Lv3-5",
      steps: 96,
      humanTopActions: [
        { action: 6, name: "EXTENDED_E", prob: 0.31 },
        { action: 3, name: "LAST_HIT", prob: 0.28 },
        { action: 1, name: "PUSH_WAVE", prob: 0.2 },
      ],
      aiTopActions: [
        { action: 8, name: "RETREAT", prob: 0.33 },
        { action: 2, name: "FREEZE_THIN", prob: 0.27 },
        { action: 4, name: "TRADE_Q", prob: 0.19 },
      ],
      agreementRate: 0.32,
      avgValueDelta: -0.09,
    },
    {
      category: "level",
      bucket: "Lv6-8",
      steps: 82,
      humanTopActions: [
        { action: 4, name: "TRADE_Q", prob: 0.35 },
        { action: 1, name: "PUSH_WAVE", prob: 0.26 },
        { action: 3, name: "LAST_HIT", prob: 0.19 },
      ],
      aiTopActions: [
        { action: 4, name: "TRADE_Q", prob: 0.38 },
        { action: 13, name: "SIDESTEP", prob: 0.22 },
        { action: 9, name: "RECALL", prob: 0.18 },
      ],
      agreementRate: 0.44,
      avgValueDelta: -0.03,
    },
    {
      category: "wave",
      bucket: "ミニオン有利 (+2体以上)",
      steps: 54,
      humanTopActions: [
        { action: 1, name: "PUSH_WAVE", prob: 0.42 },
        { action: 4, name: "TRADE_Q", prob: 0.3 },
        { action: 3, name: "LAST_HIT", prob: 0.18 },
      ],
      aiTopActions: [
        { action: 4, name: "TRADE_Q", prob: 0.41 },
        { action: 1, name: "PUSH_WAVE", prob: 0.33 },
        { action: 11, name: "BUSH_STEP", prob: 0.12 },
      ],
      agreementRate: 0.52,
      avgValueDelta: 0.05,
    },
    {
      category: "wave",
      bucket: "ウェーブ互角",
      steps: 108,
      humanTopActions: [
        { action: 3, name: "LAST_HIT", prob: 0.39 },
        { action: 4, name: "TRADE_Q", prob: 0.25 },
        { action: 0, name: "HOLD_SPACE", prob: 0.18 },
      ],
      aiTopActions: [
        { action: 3, name: "LAST_HIT", prob: 0.36 },
        { action: 0, name: "HOLD_SPACE", prob: 0.26 },
        { action: 13, name: "SIDESTEP", prob: 0.16 },
      ],
      agreementRate: 0.45,
      avgValueDelta: -0.01,
    },
    {
      category: "wave",
      bucket: "ミニオン不利 (-2体以下)",
      steps: 64,
      humanTopActions: [
        { action: 6, name: "EXTENDED_E", prob: 0.34 },
        { action: 3, name: "LAST_HIT", prob: 0.29 },
        { action: 8, name: "RETREAT", prob: 0.19 },
      ],
      aiTopActions: [
        { action: 8, name: "RETREAT", prob: 0.51 },
        { action: 2, name: "FREEZE_THIN", prob: 0.28 },
        { action: 5, name: "DEFENSIVE_W", prob: 0.14 },
      ],
      agreementRate: 0.24,
      avgValueDelta: -0.14,
    },
    {
      category: "hp",
      bucket: "HP有利 (+15%以上)",
      steps: 38,
      humanTopActions: [
        { action: 4, name: "TRADE_Q", prob: 0.41 },
        { action: 1, name: "PUSH_WAVE", prob: 0.32 },
        { action: 6, name: "EXTENDED_E", prob: 0.18 },
      ],
      aiTopActions: [
        { action: 4, name: "TRADE_Q", prob: 0.46 },
        { action: 2, name: "FREEZE_THIN", prob: 0.24 },
        { action: 11, name: "BUSH_STEP", prob: 0.16 },
      ],
      agreementRate: 0.5,
      avgValueDelta: 0.06,
    },
    {
      category: "hp",
      bucket: "HP互角 (±15%)",
      steps: 112,
      humanTopActions: [
        { action: 3, name: "LAST_HIT", prob: 0.36 },
        { action: 4, name: "TRADE_Q", prob: 0.24 },
        { action: 0, name: "HOLD_SPACE", prob: 0.2 },
      ],
      aiTopActions: [
        { action: 3, name: "LAST_HIT", prob: 0.35 },
        { action: 0, name: "HOLD_SPACE", prob: 0.28 },
        { action: 13, name: "SIDESTEP", prob: 0.17 },
      ],
      agreementRate: 0.46,
      avgValueDelta: -0.01,
    },
    {
      category: "hp",
      bucket: "HP不利 (-15%以下)",
      steps: 76,
      humanTopActions: [
        { action: 3, name: "LAST_HIT", prob: 0.34 },
        { action: 6, name: "EXTENDED_E", prob: 0.23 },
        { action: 8, name: "RETREAT", prob: 0.22 },
      ],
      aiTopActions: [
        { action: 8, name: "RETREAT", prob: 0.44 },
        { action: 9, name: "RECALL", prob: 0.31 },
        { action: 5, name: "DEFENSIVE_W", prob: 0.15 },
      ],
      agreementRate: 0.28,
      avgValueDelta: -0.11,
    },
    {
      category: "zone",
      bucket: "自陣寄り (s<0.42)",
      steps: 72,
      humanTopActions: [
        { action: 3, name: "LAST_HIT", prob: 0.43 },
        { action: 2, name: "FREEZE_THIN", prob: 0.22 },
        { action: 8, name: "RETREAT", prob: 0.18 },
      ],
      aiTopActions: [
        { action: 2, name: "FREEZE_THIN", prob: 0.39 },
        { action: 3, name: "LAST_HIT", prob: 0.31 },
        { action: 9, name: "RECALL", prob: 0.16 },
      ],
      agreementRate: 0.47,
      avgValueDelta: -0.02,
    },
    {
      category: "zone",
      bucket: "中央付近 (0.42-0.58)",
      steps: 104,
      humanTopActions: [
        { action: 4, name: "TRADE_Q", prob: 0.29 },
        { action: 6, name: "EXTENDED_E", prob: 0.26 },
        { action: 3, name: "LAST_HIT", prob: 0.25 },
      ],
      aiTopActions: [
        { action: 0, name: "HOLD_SPACE", prob: 0.31 },
        { action: 3, name: "LAST_HIT", prob: 0.29 },
        { action: 8, name: "RETREAT", prob: 0.21 },
      ],
      agreementRate: 0.38,
      avgValueDelta: -0.05,
    },
    {
      category: "zone",
      bucket: "敵陣押し込み (s>0.58)",
      steps: 50,
      humanTopActions: [
        { action: 1, name: "PUSH_WAVE", prob: 0.46 },
        { action: 4, name: "TRADE_Q", prob: 0.24 },
        { action: 8, name: "RETREAT", prob: 0.16 },
      ],
      aiTopActions: [
        { action: 13, name: "SIDESTEP", prob: 0.34 },
        { action: 8, name: "RETREAT", prob: 0.31 },
        { action: 9, name: "RECALL", prob: 0.21 },
      ],
      agreementRate: 0.34,
      avgValueDelta: -0.06,
    },
  ],
  timeline: [
    { t: 60, value: 0.02, goldDiff: 0, csDiff: 0, xpDiff: 0, selfHpFrac: 1.0, oppHpFrac: 1.0, selfLevel: 1, oppLevel: 1, allyMinions: 6, enemyMinions: 6, lanePos: 0.5, humanAction: 3, humanActionName: "LAST_HIT", aiTopAction: 3, aiTopActionName: "LAST_HIT", aiTopProb: 0.55, valueDelta: 0.04 },
    { t: 105, value: 0.09, goldDiff: 40, csDiff: 2, xpDiff: 45, selfHpFrac: 0.89, oppHpFrac: 0.84, selfLevel: 2, oppLevel: 2, allyMinions: 5, enemyMinions: 4, lanePos: 0.52, humanAction: 3, humanActionName: "LAST_HIT", aiTopAction: 3, aiTopActionName: "LAST_HIT", aiTopProb: 0.48, valueDelta: 0.05 },
    { t: 150, value: 0.16, goldDiff: 60, csDiff: 2, xpDiff: 20, selfHpFrac: 0.82, oppHpFrac: 0.78, selfLevel: 3, oppLevel: 3, allyMinions: 4, enemyMinions: 4, lanePos: 0.51, humanAction: 4, humanActionName: "TRADE_Q", aiTopAction: 4, aiTopActionName: "TRADE_Q", aiTopProb: 0.42, valueDelta: 0.02 },
    { t: 195, value: 0.18, goldDiff: -80, csDiff: -1, xpDiff: -110, selfHpFrac: 0.68, oppHpFrac: 0.81, selfLevel: 3, oppLevel: 4, allyMinions: 2, enemyMinions: 6, lanePos: 0.53, humanAction: 6, humanActionName: "EXTENDED_E", aiTopAction: 8, aiTopActionName: "RETREAT", aiTopProb: 0.64, valueDelta: -0.76, isBlunder: true },
    { t: 235, value: -0.58, goldDiff: -240, csDiff: -4, xpDiff: -260, selfHpFrac: 0.34, oppHpFrac: 0.72, selfLevel: 4, oppLevel: 5, allyMinions: 3, enemyMinions: 5, lanePos: 0.37, humanAction: 8, humanActionName: "RETREAT", aiTopAction: 9, aiTopActionName: "RECALL", aiTopProb: 0.61, valueDelta: 0.15 },
    { t: 275, value: -0.43, goldDiff: -270, csDiff: -5, xpDiff: -220, selfHpFrac: 0.51, oppHpFrac: 0.78, selfLevel: 5, oppLevel: 5, allyMinions: 4, enemyMinions: 4, lanePos: 0.4, humanAction: 3, humanActionName: "LAST_HIT", aiTopAction: 3, aiTopActionName: "LAST_HIT", aiTopProb: 0.49, valueDelta: 0.11 },
    { t: 318, value: -0.32, goldDiff: -310, csDiff: -6, xpDiff: -310, selfHpFrac: 0.31, oppHpFrac: 0.74, selfLevel: 5, oppLevel: 6, allyMinions: 3, enemyMinions: 4, lanePos: 0.36, humanAction: 3, humanActionName: "LAST_HIT", aiTopAction: 9, aiTopActionName: "RECALL", aiTopProb: 0.71, valueDelta: -0.57, isBlunder: true },
    { t: 360, value: -0.89, goldDiff: -640, csDiff: -10, xpDiff: -480, selfHpFrac: 1.0, oppHpFrac: 0.65, selfLevel: 6, oppLevel: 7, allyMinions: 5, enemyMinions: 5, lanePos: 0.34, humanAction: 10, humanActionName: "TELEPORT_LANE", aiTopAction: 10, aiTopActionName: "TELEPORT_LANE", aiTopProb: 0.77, valueDelta: 0.21 },
    { t: 415, value: -0.62, goldDiff: -520, csDiff: -8, xpDiff: -390, selfHpFrac: 0.79, oppHpFrac: 0.54, selfLevel: 7, oppLevel: 7, allyMinions: 6, enemyMinions: 3, lanePos: 0.56, humanAction: 4, humanActionName: "TRADE_Q", aiTopAction: 4, aiTopActionName: "TRADE_Q", aiTopProb: 0.52, valueDelta: 0.18 },
    { t: 468, value: -0.44, goldDiff: -490, csDiff: -7, xpDiff: -350, selfHpFrac: 0.58, oppHpFrac: 0.64, selfLevel: 7, oppLevel: 8, allyMinions: 4, enemyMinions: 3, lanePos: 0.62, humanAction: 1, humanActionName: "PUSH_WAVE", aiTopAction: 13, aiTopActionName: "SIDESTEP", aiTopProb: 0.52, valueDelta: -0.39, isBlunder: true },
    { t: 525, value: -0.83, goldDiff: -680, csDiff: -10, xpDiff: -440, selfHpFrac: 0.48, oppHpFrac: 0.7, selfLevel: 8, oppLevel: 9, allyMinions: 3, enemyMinions: 4, lanePos: 0.39, humanAction: 2, humanActionName: "FREEZE_THIN", aiTopAction: 2, aiTopActionName: "FREEZE_THIN", aiTopProb: 0.44, valueDelta: 0.14 },
    { t: 600, value: -0.69, goldDiff: -620, csDiff: -9, xpDiff: -410, selfHpFrac: 0.66, oppHpFrac: 0.71, selfLevel: 9, oppLevel: 9, allyMinions: 5, enemyMinions: 5, lanePos: 0.46, humanAction: 3, humanActionName: "LAST_HIT", aiTopAction: 3, aiTopActionName: "LAST_HIT", aiTopProb: 0.47, valueDelta: 0.0 },
  ],
};
