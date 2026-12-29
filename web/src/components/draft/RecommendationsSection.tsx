import { Sparkles, Star } from "lucide-react";
import type { AssetsJson, CompBucket, Role } from "../../types/stats";
import {
  ROLE_SHORT_LABELS,
  championIconUrl,
  tierBadgeClass,
  winRateTextClass,
} from "../../utils/search";
import type { DraftRecommendation, EstimatedLaneOpponent } from "./constants";

interface RecommendationsSectionProps {
  myRole: Role;
  assets: AssetsJson;
  recommendations: DraftRecommendation[];
  onlyPinned: boolean;
  pinnedCount: number;
  pinnedSet: Set<number>;
  enemyCount: number;
  allyCount: number;
  primaryBucket: CompBucket | null;
  primaryLaneOpponent?: EstimatedLaneOpponent | null;
  onSelectChampion: (
    championId: number,
    role: Role,
    compBucket?: CompBucket | null,
    vsId?: number | null
  ) => void;
}

export function RecommendationsSection({
  myRole,
  assets,
  recommendations,
  onlyPinned,
  pinnedCount,
  pinnedSet,
  enemyCount,
  allyCount,
  primaryBucket,
  primaryLaneOpponent = null,
  onSelectChampion,
}: RecommendationsSectionProps) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs sm:p-5">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
          <Sparkles className="h-4 w-4 text-blue-600" />
          {ROLE_SHORT_LABELS[myRole]} おすすめピック候補 Top {recommendations.length}
          {onlyPinned && pinnedCount > 0 && (
            <span className="rounded-full border border-amber-200 bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-800">
              持ちチャンプ絞込中
            </span>
          )}
        </h3>
        <span className="text-[11px] text-slate-500">
          ※ 対面ロール比率・味方構成補完・試合数平滑化を加味して算出
        </span>
      </div>

      {recommendations.length === 0 ? (
        <p className="py-6 text-center text-xs text-slate-500">
          {onlyPinned
            ? "このロールに出せるピン留めチャンピオンが見つかりません（ピン留めを解除するか別ロールを確認してください）。"
            : "このロールの候補データがまだありません。"}
        </p>
      ) : (
        <div className="grid gap-2.5 md:grid-cols-2">
          {recommendations.map(
            ({ entry, estimatedWr, delta, compTags, evidence }, idx) => {
              const champ = assets.champions[String(entry.championId)];
              if (!champ) return null;
              const isChampPinned = pinnedSet.has(entry.championId);
              return (
                <div
                  key={entry.championId}
                  className="flex flex-col justify-between gap-2.5 rounded-xl border border-slate-200/90 bg-slate-50/50 p-3 transition hover:border-blue-300 hover:bg-blue-50/30"
                >
                  <div className="flex items-center justify-between gap-3">
                    <div className="flex items-center gap-2.5">
                      <span className="w-5 text-center text-xs font-bold text-slate-400">
                        {idx + 1}
                      </span>
                      <img
                        src={championIconUrl(assets.version, champ.image)}
                        alt={champ.name}
                        className="h-10 w-10 rounded-lg object-cover ring-1 ring-slate-200"
                      />
                      <div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="text-sm font-bold text-slate-900">
                            {champ.name}
                          </span>
                          {isChampPinned && (
                            <Star
                              aria-label="ピン留め済み"
                              className="h-3.5 w-3.5 fill-amber-400 text-amber-500"
                            />
                          )}
                          <span
                            className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${tierBadgeClass(
                              entry.tier
                            )}`}
                          >
                            {entry.tier}
                          </span>
                          {compTags.map((tag) => (
                            <span
                              key={tag}
                              className="rounded border border-indigo-200 bg-indigo-50 px-1.5 py-0.5 text-[10px] font-bold text-indigo-700"
                            >
                              {tag}
                            </span>
                          ))}
                        </div>
                        <div className="text-[11px] text-slate-500">
                          単体勝率 {entry.winRate.toFixed(1)}% · {entry.games}試合
                        </div>
                      </div>
                    </div>

                    <div className="text-right tabular-nums">
                      <div className={`text-sm font-bold ${winRateTextClass(estimatedWr)}`}>
                        {estimatedWr.toFixed(1)}%
                      </div>
                      {(enemyCount > 0 || allyCount > 0) && (
                        <div
                          className={`text-[11px] font-medium ${
                            delta >= 0 ? "text-emerald-600" : "text-rose-600"
                          }`}
                        >
                          構成補正 {delta >= 0 ? "+" : ""}
                          {delta.toFixed(1)}%
                        </div>
                      )}
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200/70 pt-2">
                    <div className="flex flex-wrap gap-1">
                      {evidence.length > 0 ? (
                        evidence.map((ev) => (
                          <span
                            key={ev}
                            className="rounded bg-white px-1.5 py-0.5 text-[10px] text-slate-600 ring-1 ring-slate-200"
                          >
                            {ev}
                          </span>
                        ))
                      ) : (
                        <span className="text-[10px] text-slate-400">
                          {enemyCount === 0 && allyCount === 0
                            ? "相手/味方を選択すると対構成根拠を表示"
                            : compTags.length > 0
                              ? "味方構成補完ボーナス適用中"
                              : "直接対戦サンプル蓄積中（単体成績ベース）"}
                        </span>
                      )}
                    </div>

                    <button
                      type="button"
                      onClick={() =>
                        onSelectChampion(
                          entry.championId,
                          myRole,
                          primaryBucket,
                          primaryLaneOpponent?.id ?? null
                        )
                      }
                      className="shrink-0 rounded-lg bg-blue-600 px-2.5 py-1 text-[11px] font-semibold text-white transition hover:bg-blue-700"
                    >
                      {primaryLaneOpponent
                        ? `vs ${primaryLaneOpponent.name} ビルド`
                        : "ビルド・対策を見る"}
                    </button>
                  </div>
                </div>
              );
            }
          )}
        </div>
      )}
    </section>
  );
}
