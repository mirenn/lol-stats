import type { CompBucket, DraftMatrixEntry } from "../../types/stats";

export const BUCKET_ADVICE: Record<
  CompBucket,
  { label: string; tip: string; badgeClass: string }
> = {
  heavy_ad: {
    label: "AD偏重",
    tip: "物理防御靴（プレート スチールキャップ）や物理防御アイテムが高効率です。",
    badgeClass: "border-amber-200 bg-amber-50 text-amber-800",
  },
  heavy_ap: {
    label: "AP偏重",
    tip: "マーキュリー ブーツや魔法防御アイテムの優先度が上がります。",
    badgeClass: "border-indigo-200 bg-indigo-50 text-indigo-800",
  },
  tanky: {
    label: "タンク多め",
    tip: "物理/魔法貫通・最大HP割合ダメージ系のビルドや継続火力ピックが有効です。",
    badgeClass: "border-emerald-200 bg-emerald-50 text-emerald-800",
  },
  assassin: {
    label: "アサシン多め",
    tip: "ゾーニャの砂時計・守護天使やピール性能の高いチャンピオンが有効です。",
    badgeClass: "border-rose-200 bg-rose-50 text-rose-800",
  },
};

export interface AllyDiagnosisFlag {
  id: "need_ap" | "need_ad" | "need_frontline" | "need_tank";
  label: string;
  tip: string;
  badgeClass: string;
}

export interface AllyDiagnosis {
  adCount: number;
  apCount: number;
  tankCount: number;
  bruiserCount: number;
  needAp: boolean;
  needAd: boolean;
  needFrontline: boolean;
  needPureTank: boolean;
  flags: AllyDiagnosisFlag[];
}

export interface EstimatedLaneOpponent {
  id: number;
  name: string;
  share: number;
}

export interface DraftRecommendation {
  entry: DraftMatrixEntry;
  estimatedWr: number;
  delta: number;
  compTags: string[];
  evidence: string[];
}
