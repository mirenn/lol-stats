export interface WebMlpLayer {
  in: number;
  out: number;
  activation: "tanh" | "relu" | "elu" | "gelu" | "silu" | "leaky_relu" | "none";
  weight_b64: string;
  bias_b64: string;
}

export interface WebPpoModelJson {
  format: "lol_stats_ppo_mlp_v1";
  champion: string;
  source_file: string;
  sim_version: string;
  exported_at: string;
  dtype: "float16" | "float32";
  obs_dim: number;
  base_obs_dim: number;
  frame_stack: number;
  num_actions: number;
  action_names: string[];
  shared_layers: WebMlpLayer[];
  policy_layers: WebMlpLayer[];
  value_layers: WebMlpLayer[];
  verification?: {
    samples: number;
    max_logit_abs_err: number;
    max_value_abs_err: number;
    argmax_match_rate: number;
  };
}

export interface WebModelManifestEntry {
  id: string;
  champion: string;
  file: string;
  size_kb: number;
  obs_dim: number;
  frame_stack: number;
  num_actions: number;
  dtype: "float16" | "float32";
  sim_version: string;
}

export interface WebModelManifestJson {
  generated_at: string;
  source_dir: string;
  sim_version: string;
  models: WebModelManifestEntry[];
}

export interface ActionProb {
  action: number;
  name: string;
  prob: number;
}

export interface PpoPrediction {
  action: number;
  actionName: string;
  probs: number[];
  logits: number[];
  value: number;
  topActions: ActionProb[];
  latencyMs: number;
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
