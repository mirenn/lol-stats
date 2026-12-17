import { useEffect, useMemo, useRef, useState } from "react";
import {
  RotateCcw,
  Search,
  Shield,
  Sparkles,
  Swords,
  X,
} from "lucide-react";
import type {
  AssetsJson,
  CompBucket,
  DraftMatrixJson,
  PairRecord,
  Role,
} from "../types/stats";
import {
  ALL_ROLES,
  ROLE_SHORT_LABELS,
  buildDataPath,
  championIconUrl,
  scoreChampionMatch,
  tierBadgeClass,
  winRateTextClass,
} from "../utils/search";

interface DraftAdvisorViewProps {
  patch: string;
  region: string;
  assets: AssetsJson;
  onSelectChampion: (
    championId: number,
    role: Role,
    compBucket?: CompBucket | null
  ) => void;
}

const BUCKET_ADVICE: Record<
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

function toPairMap(records: PairRecord[]): Map<number, [number, number]> {
  const map = new Map<number, [number, number]>();
  for (const [id, g, w] of records) {
    map.set(id, [g, w]);
  }
  return map;
}

export function DraftAdvisorView({
  patch,
  region,
  assets,
  onSelectChampion,
}: DraftAdvisorViewProps) {
  const cache = useRef<Map<string, DraftMatrixJson>>(new Map());
  const [matrix, setMatrix] = useState<DraftMatrixJson | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [myRole, setMyRole] = useState<Role>("TOP");
  const [enemyIds, setEnemyIds] = useState<number[]>([]);
  const [allyIds, setAllyIds] = useState<number[]>([]);

  useEffect(() => {
    const cacheKey = `${patch}:${region}`;
    const cached = cache.current.get(cacheKey);
    if (cached) {
      setMatrix(cached);
      setLoading(false);
      setError(null);
      return;
    }

    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const resp = await fetch(`${buildDataPath(patch, region)}/draft_matrix.json`);
        if (!resp.ok) {
          throw new Error("ドラフト相性データが見つかりません。");
        }
        const json = (await resp.json()) as DraftMatrixJson;
        cache.current.set(cacheKey, json);
        if (active) setMatrix(json);
      } catch (err) {
        if (active) {
          setError(err instanceof Error ? err.message : "読み込みエラー");
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void load();
    return () => {
      active = false;
    };
  }, [patch, region]);

  const activeBuckets = useMemo(() => {
    let adCount = 0;
    let apCount = 0;
    let tankCount = 0;
    let assassinCount = 0;
    for (const id of enemyIds) {
      const c = assets.champions[String(id)];
      if (!c) continue;
      if (c.damageType === "AD") adCount += 1;
      else if (c.damageType === "AP") apCount += 1;
      if (c.isTank) tankCount += 1;
      if (c.isAssassin) assassinCount += 1;
    }

    const buckets: CompBucket[] = [];
    if (adCount >= 4 || (enemyIds.length >= 3 && adCount >= 3 && apCount === 0)) {
      buckets.push("heavy_ad");
    }
    if (apCount >= 3 || (enemyIds.length >= 3 && apCount >= 2 && adCount === 0)) {
      buckets.push("heavy_ap");
    }
    if (tankCount >= 2) {
      buckets.push("tanky");
    }
    if (assassinCount >= 2) {
      buckets.push("assassin");
    }
    return buckets;
  }, [enemyIds, assets.champions]);

  const recommendations = useMemo(() => {
    if (!matrix) return [];
    const excluded = new Set([...enemyIds, ...allyIds]);
    const allyWeight = myRole === "BOTTOM" || myRole === "UTILITY" ? 1.3 : 0.8;

    const scored = matrix.entries
      .filter((e) => e.role === myRole && !excluded.has(e.championId))
      .map((entry) => {
        const baseWr = (entry.wins + 8 * 0.5) / (entry.games + 8);
        const laneMap = toPairMap(entry.vsLane);
        const enemyMap = toPairMap(entry.vsEnemy);
        const allyMap = toPairMap(entry.withAlly);

        let weightedLift = 0;
        const evidence: string[] = [];

        for (const eId of enemyIds) {
          const eName = assets.champions[String(eId)]?.name ?? String(eId);
          const laneRec = laneMap.get(eId);
          if (laneRec) {
            const [g, w] = laneRec;
            const lift = (w + 4 * baseWr) / (g + 4) - baseWr;
            weightedLift += lift * 1.6;
            evidence.push(`対面 ${eName} ${w}勝${g - w}敗`);
          }
          const teamRec = enemyMap.get(eId);
          if (teamRec) {
            const [g, w] = teamRec;
            const lift = (w + 4 * baseWr) / (g + 4) - baseWr;
            weightedLift += lift * 1.0;
            if (!laneRec && g >= 2) {
              evidence.push(`vs ${eName} ${w}勝${g - w}敗`);
            }
          }
        }

        for (const aId of allyIds) {
          const aName = assets.champions[String(aId)]?.name ?? String(aId);
          const allyRec = allyMap.get(aId);
          if (allyRec) {
            const [g, w] = allyRec;
            const lift = (w + 4 * baseWr) / (g + 4) - baseWr;
            weightedLift += lift * allyWeight;
            evidence.push(`味方 ${aName} ${w}勝${g - w}敗`);
          }
        }

        const estimatedWr = Math.min(0.9, Math.max(0.1, baseWr + weightedLift)) * 100;
        const delta = estimatedWr - baseWr * 100;
        return {
          entry,
          estimatedWr,
          delta,
          evidence: evidence.slice(0, 4),
        };
      });

    scored.sort(
      (a, b) =>
        b.estimatedWr - a.estimatedWr || b.entry.games - a.entry.games
    );
    return scored.slice(0, 12);
  }, [matrix, myRole, enemyIds, allyIds, assets.champions]);

  if (loading) {
    return <div className="h-96 animate-pulse rounded-xl bg-slate-200/70" />;
  }

  if (error) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-800">
        {error}
      </div>
    );
  }

  const primaryBucket = activeBuckets[0] ?? null;

  return (
    <div className="space-y-5">
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs sm:p-5">
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="flex items-center gap-2 text-base font-bold text-slate-900">
              <Swords className="h-4 w-4 text-blue-600" />
              ドラフト・対構成カウンター相談
            </h2>
            <p className="mt-0.5 text-xs text-slate-500">
              相手の構成や味方ピックを入れると、対面・対構成勝率・味方シナジーを合わせたおすすめピックと対策アイテム方向性を表示します。
            </p>
          </div>

          <button
            type="button"
            onClick={() => {
              setEnemyIds([]);
              setAllyIds([]);
            }}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            クリア
          </button>
        </div>

        <div className="mb-4 flex flex-wrap items-center gap-2">
          <span className="text-xs font-semibold text-slate-600">自分のロール:</span>
          {ALL_ROLES.map((r) => (
            <button
              key={r}
              type="button"
              onClick={() => setMyRole(r)}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                myRole === r
                  ? "bg-blue-600 text-white shadow-xs"
                  : "border border-slate-200 bg-slate-50 text-slate-600 hover:border-slate-300 hover:text-slate-900"
              }`}
            >
              {ROLE_SHORT_LABELS[r]}
            </button>
          ))}
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <TeamPicker
            title="相手チームの構成（最大5体）"
            placeholder="敵チャンプを追加（例: だりうす / mf）"
            selectedIds={enemyIds}
            excludedIds={[...enemyIds, ...allyIds]}
            maxCount={5}
            assets={assets}
            chipTone="rose"
            onAdd={(id) => setEnemyIds((prev) => [...prev, id])}
            onRemove={(id) =>
              setEnemyIds((prev) => prev.filter((item) => item !== id))
            }
          />

          <TeamPicker
            title="味方チームのピック（任意・最大4体）"
            placeholder="味方チャンプを追加（例: のーちらす）"
            selectedIds={allyIds}
            excludedIds={[...enemyIds, ...allyIds]}
            maxCount={4}
            assets={assets}
            chipTone="blue"
            onAdd={(id) => setAllyIds((prev) => [...prev, id])}
            onRemove={(id) =>
              setAllyIds((prev) => prev.filter((item) => item !== id))
            }
          />
        </div>

        {enemyIds.length > 0 && (
          <div className="mt-4 rounded-xl border border-slate-200 bg-slate-50/80 p-3">
            <div className="mb-2 flex items-center gap-1.5 text-xs font-bold text-slate-800">
              <Shield className="h-3.5 w-3.5 text-blue-600" />
              相手構成の診断と対策アイテム方針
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
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs sm:p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
            <Sparkles className="h-4 w-4 text-blue-600" />
            {ROLE_SHORT_LABELS[myRole]} おすすめピック候補 Top {recommendations.length}
          </h3>
          <span className="text-[11px] text-slate-500">
            ※ 試合数が少ない組み合わせは 50% 寄りに平滑化して過大評価を抑えています
          </span>
        </div>

        {recommendations.length === 0 ? (
          <p className="py-6 text-center text-xs text-slate-500">
            このロールの候補データがまだありません。
          </p>
        ) : (
          <div className="grid gap-2.5 md:grid-cols-2">
            {recommendations.map(({ entry, estimatedWr, delta, evidence }, idx) => {
              const champ = assets.champions[String(entry.championId)];
              if (!champ) return null;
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
                        <div className="flex items-center gap-1.5">
                          <span className="text-sm font-bold text-slate-900">
                            {champ.name}
                          </span>
                          <span
                            className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${tierBadgeClass(
                              entry.tier
                            )}`}
                          >
                            {entry.tier}
                          </span>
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
                      {(enemyIds.length > 0 || allyIds.length > 0) && (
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
                          {enemyIds.length === 0 && allyIds.length === 0
                            ? "相手/味方を選択すると対構成根拠を表示"
                            : "直接対戦サンプル蓄積中（単体成績ベース）"}
                        </span>
                      )}
                    </div>

                    <button
                      type="button"
                      onClick={() =>
                        onSelectChampion(entry.championId, myRole, primaryBucket)
                      }
                      className="shrink-0 rounded-lg bg-blue-600 px-2.5 py-1 text-[11px] font-semibold text-white transition hover:bg-blue-700"
                    >
                      ビルド・対策を見る
                    </button>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}

function TeamPicker({
  title,
  placeholder,
  selectedIds,
  excludedIds,
  maxCount,
  assets,
  chipTone,
  onAdd,
  onRemove,
}: {
  title: string;
  placeholder: string;
  selectedIds: number[];
  excludedIds: number[];
  maxCount: number;
  assets: AssetsJson;
  chipTone: "rose" | "blue";
  onAdd: (id: number) => void;
  onRemove: (id: number) => void;
}) {
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);

  const hits = useMemo(() => {
    if (!query.trim()) return [];
    const excluded = new Set(excludedIds);
    return Object.entries(assets.champions)
      .filter(([idStr]) => !excluded.has(Number(idStr)))
      .map(([idStr, champ]) => ({
        id: Number(idStr),
        champ,
        score: scoreChampionMatch(query, champ.name, champ.key),
      }))
      .filter((x) => x.score > 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, 6);
  }, [query, excludedIds, assets.champions]);

  const chipStyle =
    chipTone === "rose"
      ? "border-rose-200 bg-rose-50/70 text-rose-900"
      : "border-blue-200 bg-blue-50/70 text-blue-900";

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-3">
      <div className="mb-2 flex items-center justify-between text-xs font-semibold text-slate-700">
        <span>{title}</span>
        <span className="text-[11px] text-slate-400">
          {selectedIds.length} / {maxCount}
        </span>
      </div>

      <div className="relative mb-2.5">
        <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
        <input
          type="text"
          disabled={selectedIds.length >= maxCount}
          value={query}
          onFocus={() => setOpen(true)}
          onBlur={() => window.setTimeout(() => setOpen(false), 150)}
          onChange={(e) => {
            setQuery(e.target.value);
            setOpen(true);
          }}
          onKeyDown={(e) => {
            if (e.key === "Enter" && hits.length > 0) {
              e.preventDefault();
              onAdd(hits[0].id);
              setQuery("");
              setOpen(false);
            }
          }}
          placeholder={
            selectedIds.length >= maxCount ? "最大数に達しました" : placeholder
          }
          className="w-full rounded-lg border border-slate-300 bg-white py-1.5 pr-3 pl-8 text-xs text-slate-900 placeholder-slate-400 outline-none focus:border-blue-500 disabled:bg-slate-100"
        />

        {open && hits.length > 0 && (
          <div className="absolute right-0 left-0 z-30 mt-1 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-lg">
            {hits.map(({ id, champ }) => (
              <button
                key={id}
                type="button"
                onMouseDown={(e) => {
                  e.preventDefault();
                  onAdd(id);
                  setQuery("");
                  setOpen(false);
                }}
                className="flex w-full items-center gap-2 px-3 py-1.5 text-left text-xs hover:bg-slate-50"
              >
                <img
                  src={championIconUrl(assets.version, champ.image)}
                  alt={champ.name}
                  className="h-6 w-6 rounded object-cover ring-1 ring-slate-200"
                />
                <span className="font-semibold text-slate-900">{champ.name}</span>
                <span className="text-[11px] text-slate-400">{champ.key}</span>
              </button>
            ))}
          </div>
        )}
      </div>

      <div className="flex min-h-8 flex-wrap gap-1.5">
        {selectedIds.length === 0 ? (
          <span className="text-[11px] text-slate-400">未選択</span>
        ) : (
          selectedIds.map((id) => {
            const champ = assets.champions[String(id)];
            if (!champ) return null;
            return (
              <span
                key={id}
                className={`inline-flex items-center gap-1.5 rounded-lg border py-1 pr-1 pl-1.5 text-xs font-medium ${chipStyle}`}
              >
                <img
                  src={championIconUrl(assets.version, champ.image)}
                  alt={champ.name}
                  className="h-5 w-5 rounded object-cover"
                />
                <span>{champ.name}</span>
                <button
                  type="button"
                  aria-label={`${champ.name} を削除`}
                  onClick={() => onRemove(id)}
                  className="rounded p-0.5 opacity-60 hover:bg-white/70 hover:opacity-100"
                >
                  <X className="h-3 w-3" />
                </button>
              </span>
            );
          })
        )}
      </div>
    </div>
  );
}
