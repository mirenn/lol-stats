export interface ActionProb {
  action: number;
  name: string;
  prob: number;
}

export interface CoachTimelinePoint {
  t: number;
  value: number;
  goldDiff: number;
  csDiff: number;
  xpDiff: number;
  selfHpFrac: number;
  oppHpFrac: number;
  selfLevel: number;
  oppLevel: number;
  allyMinions: number;
  enemyMinions: number;
  lanePos: number;
  humanAction: number;
  humanActionName: string;
  aiTopAction: number;
  aiTopActionName: string;
  aiTopProb: number;
  valueDelta: number;
  isBlunder?: boolean;
}

export interface CoachBlunder {
  rank: number;
  t: number;
  valueBefore: number;
  valueAfter: number;
  valueDrop: number;
  severity: "critical" | "major" | "minor";
  humanAction: string;
  aiRecommendations: ActionProb[];
  context: {
    selfLevel: number;
    oppLevel: number;
    selfHpPct: number;
    oppHpPct: number;
    allyMinions: number;
    enemyMinions: number;
    laneZone: string;
    goldDiff: number;
  };
  diagnosis: string;
  advice: string;
}

export interface CoachBucketStat {
  category: "level" | "hp" | "wave" | "zone";
  bucket: string;
  steps: number;
  humanTopActions: ActionProb[];
  aiTopActions: ActionProb[];
  agreementRate: number;
  avgValueDelta: number;
}

export interface CoachingReportJson {
  format: "lol_stats_coaching_v1";
  generatedAt: string;
  match: {
    humanSide: "blue" | "red";
    humanChamp: string;
    aiChamp: string;
    humanLabel: string;
    aiLabel: string;
    durationSec: number;
    result: "win" | "loss" | "even";
    summary: {
      goldDiff: number;
      csDiff: number;
      humanCs: number;
      aiCs: number;
      humanKills: number;
      humanDeaths: number;
      firstRecallSec: number | null;
      aiAgreementRate: number;
      blunderCount: number;
    };
  };
  strengths: string[];
  improvements: string[];
  blunders: CoachBlunder[];
  buckets: CoachBucketStat[];
  timeline: CoachTimelinePoint[];
}
