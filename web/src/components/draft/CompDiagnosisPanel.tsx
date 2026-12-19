import { Shield } from "lucide-react";
import type { CompBucket, Role } from "../../types/stats";
import { ROLE_SHORT_LABELS } from "../../utils/search";
import {
  BUCKET_ADVICE,
  type AllyDiagnosis,
  type EstimatedLaneOpponent,
} from "./constants";

interface CompDiagnosisPanelProps {
  myRole: Role;
  enemyCount: number;
  allyCount: number;
  activeBuckets: CompBucket[];
  estimatedLaneOpponents: EstimatedLaneOpponent[];
  allyDiagnosis: AllyDiagnosis;
}

export function CompDiagnosisPanel({
  myRole,
  enemyCount,
  allyCount,
  activeBuckets,
  estimatedLaneOpponents,
  allyDiagnosis,
}: CompDiagnosisPanelProps) {
  if (enemyCount === 0 && allyCount < 2) {
    return null;
  }

  return (
    <div className="mt-4 space-y-2.5 rounded-xl border border-slate-200 bg-slate-50/80 p-3">
      {enemyCount > 0 && (
        <div>
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-1.5 text-xs font-bold text-slate-800">
              <Shield className="h-3.5 w-3.5 text-blue-600" />
              相手構成の診断と対策アイテム方針
            </div>
            {estimatedLaneOpponents.length > 0 && (
              <div className="flex flex-wrap items-center gap-1 text-[11px] text-slate-600">
                <span className="font-semibold text-slate-700">
                  {ROLE_SHORT_LABELS[myRole]} 想定対面:
                </span>
                {estimatedLaneOpponents.map((opp) => (
                  <span
                    key={opp.id}
                    className="rounded-md border border-rose-200 bg-rose-50 px-1.5 py-0.5 font-semibold text-rose-800"
                  >
                    {opp.name} ({Math.round(opp.share * 100)}%)
                  </span>
                ))}
              </div>
            )}
          </div>
          {activeBuckets.length === 0 ? (
            <p className="text-xs text-slate-500">
              バランスの取れた構成です（AD/AP 混合）。チャンピオン詳細の「標準」ビルドを基準に対面に合わせて調整してください。
            </p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {activeBuckets.map((bucket) => {
                const info = BUCKET_ADVICE[bucket];
                return (
                  <div
                    key={bucket}
                    className={`rounded-lg border px-2.5 py-1.5 text-xs ${info.badgeClass}`}
                  >
                    <span className="font-bold">{info.label}:</span> {info.tip}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      )}

      {allyCount >= 2 && (
        <div
          className={
            enemyCount > 0 ? "border-t border-slate-200/80 pt-2.5" : ""
          }
        >
          <div className="mb-1.5 flex flex-wrap items-center justify-between gap-2 text-xs font-bold text-slate-800">
            <span>味方構成バランス診断（構成穴埋め補正）</span>
            <span className="text-[11px] font-normal text-slate-500">
              AD {allyDiagnosis.adCount} / AP {allyDiagnosis.apCount} / タンク{" "}
              {allyDiagnosis.tankCount} / ファイター {allyDiagnosis.bruiserCount}
            </span>
          </div>
          {allyDiagnosis.flags.length === 0 ? (
            <p className="text-xs text-slate-500">
              味方のダメージ配分・前衛バランスに大きな偏りはありません。対面有利や得意チャンプを優先して問題ありません。
            </p>
          ) : (
            <div className="flex flex-wrap gap-2">
              {allyDiagnosis.flags.map((flag) => (
                <div
                  key={flag.id}
                  className={`rounded-lg border px-2.5 py-1.5 text-xs ${flag.badgeClass}`}
                >
                  <span className="font-bold">{flag.label}:</span> {flag.tip}
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
