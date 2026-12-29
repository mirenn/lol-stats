import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Ban, RotateCcw, Star, Swords } from "lucide-react";
import type {
  AssetsJson,
  CompBucket,
  DraftMatrixJson,
  Role,
  RoleFilterValue,
} from "../types/stats";
import { ALL_ROLES, ROLE_SHORT_LABELS, buildDataPath } from "../utils/search";
import { CompDiagnosisPanel } from "./draft/CompDiagnosisPanel";
import {
  computeActiveBuckets,
  computeAllyDiagnosis,
  computeRecommendations,
  computeRoleShareByChamp,
  estimateLaneOpponents,
} from "./draft/draftScoring";
import { RecommendationsSection } from "./draft/RecommendationsSection";
import { TeamPicker } from "./draft/TeamPicker";
import { VisionDraftPanel } from "./draft/VisionDraftPanel";

interface DraftAdvisorViewProps {
  patch: string;
  region: string;
  assets: AssetsJson;
  pinnedChampionIds: number[];
  preferredRole: RoleFilterValue;
  onSelectChampion: (
    championId: number,
    role: Role,
    compBucket?: CompBucket | null,
    vsId?: number | null
  ) => void;
}

export function DraftAdvisorView({
  patch,
  region,
  assets,
  pinnedChampionIds,
  preferredRole,
  onSelectChampion,
}: DraftAdvisorViewProps) {
  const cache = useRef<Map<string, DraftMatrixJson>>(new Map());

  const [matrix, setMatrix] = useState<DraftMatrixJson | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [myRole, setMyRole] = useState<Role>(() =>
    preferredRole !== "ALL" ? preferredRole : "TOP"
  );
  const [enemyIds, setEnemyIds] = useState<number[]>([]);
  const [allyIds, setAllyIds] = useState<number[]>([]);
  const [banIds, setBanIds] = useState<number[]>([]);
  const [onlyPinned, setOnlyPinned] = useState(false);
  const [visionResetSignal, setVisionResetSignal] = useState(0);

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

  const handleApplyVisionResult = useCallback(
    (result: {
      myRole: Role | null;
      enemyIds: number[];
      allyIds: number[];
      banIds: number[];
    }) => {
      if (result.myRole) {
        setMyRole(result.myRole);
      }
      setEnemyIds(result.enemyIds);
      setAllyIds(result.allyIds);
      setBanIds(result.banIds);
    },
    []
  );

  const activeBuckets = useMemo(
    () => computeActiveBuckets(enemyIds, assets.champions),
    [enemyIds, assets.champions]
  );

  const allyDiagnosis = useMemo(
    () => computeAllyDiagnosis(allyIds, myRole, assets.champions),
    [allyIds, myRole, assets.champions]
  );

  const roleShareByChamp = useMemo(
    () => computeRoleShareByChamp(matrix, myRole),
    [matrix, myRole]
  );

  const estimatedLaneOpponents = useMemo(
    () => estimateLaneOpponents(enemyIds, roleShareByChamp, assets.champions),
    [enemyIds, roleShareByChamp, assets.champions]
  );

  const pinnedSet = useMemo(() => new Set(pinnedChampionIds), [pinnedChampionIds]);

  const recommendations = useMemo(
    () =>
      computeRecommendations({
        matrix,
        myRole,
        enemyIds,
        allyIds,
        banIds,
        onlyPinned,
        pinnedSet,
        roleShareByChamp,
        allyDiagnosis,
        champions: assets.champions,
      }),
    [
      matrix,
      myRole,
      enemyIds,
      allyIds,
      banIds,
      onlyPinned,
      pinnedSet,
      roleShareByChamp,
      allyDiagnosis,
      assets.champions,
    ]
  );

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
  const primaryLaneOpponent = estimatedLaneOpponents[0] ?? null;
  const allExcludedIds = [...enemyIds, ...allyIds, ...banIds];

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
              バンピック画面のスクショを{" "}
              <kbd className="rounded border border-slate-300 bg-slate-100 px-1 py-0.5 text-[10px] font-semibold">
                Ctrl+V
              </kbd>{" "}
              で貼るか、手動で味方・敵を入力すると、対面相性＋構成全体の補完を含めたおすすめピックを提案します。
            </p>
          </div>

          <button
            type="button"
            onClick={() => {
              setEnemyIds([]);
              setAllyIds([]);
              setBanIds([]);
              setVisionResetSignal((n) => n + 1);
            }}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            クリア
          </button>
        </div>

        {/* Screenshot Paste / Dropzone & Free-tier Hard-stop Guard */}
        <VisionDraftPanel
          assets={assets}
          resetSignal={visionResetSignal}
          onApplyVisionResult={handleApplyVisionResult}
        />

        <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap items-center gap-2">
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

          <button
            type="button"
            disabled={pinnedChampionIds.length === 0}
            onClick={() => setOnlyPinned((v) => !v)}
            title={
              pinnedChampionIds.length === 0
                ? "ティア一覧または詳細画面でチャンピオンを★ピン留めすると絞り込めます"
                : "ピン留めした持ちチャンプのみで候補を表示"
            }
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-semibold transition disabled:cursor-not-allowed disabled:opacity-50 ${
              onlyPinned && pinnedChampionIds.length > 0
                ? "border-amber-300 bg-amber-50 text-amber-800 shadow-2xs"
                : "border-slate-200 bg-slate-50 text-slate-600 hover:border-slate-300 hover:text-slate-900"
            }`}
          >
            <Star
              className={`h-3.5 w-3.5 ${
                onlyPinned && pinnedChampionIds.length > 0
                  ? "fill-amber-400 text-amber-500"
                  : "text-slate-400"
              }`}
            />
            持ちチャンプ（ピン留め）のみ
            {pinnedChampionIds.length > 0 && (
              <span className="rounded bg-white/80 px-1 text-[10px] text-slate-600">
                {pinnedChampionIds.length}
              </span>
            )}
          </button>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <TeamPicker
            title="相手チームの構成（最大5体）"
            placeholder="敵チャンプを追加（例: だりうす / mf）"
            selectedIds={enemyIds}
            excludedIds={allExcludedIds}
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
            excludedIds={allExcludedIds}
            maxCount={4}
            assets={assets}
            chipTone="blue"
            onAdd={(id) => setAllyIds((prev) => [...prev, id])}
            onRemove={(id) =>
              setAllyIds((prev) => prev.filter((item) => item !== id))
            }
          />
        </div>

        <div className="mt-3">
          <TeamPicker
            title="BAN 済みチャンピオン（候補から自動除外・最大10体）"
            placeholder="BAN チャンプを追加（スクショ認識時は自動入力）"
            selectedIds={banIds}
            excludedIds={allExcludedIds}
            maxCount={10}
            assets={assets}
            chipTone="slate"
            icon={<Ban className="h-3.5 w-3.5 text-slate-500" />}
            onAdd={(id) => setBanIds((prev) => [...prev, id])}
            onRemove={(id) =>
              setBanIds((prev) => prev.filter((item) => item !== id))
            }
          />
        </div>

        <CompDiagnosisPanel
          myRole={myRole}
          enemyCount={enemyIds.length}
          allyCount={allyIds.length}
          activeBuckets={activeBuckets}
          estimatedLaneOpponents={estimatedLaneOpponents}
          allyDiagnosis={allyDiagnosis}
        />
      </section>

      <RecommendationsSection
        myRole={myRole}
        assets={assets}
        recommendations={recommendations}
        onlyPinned={onlyPinned}
        pinnedCount={pinnedChampionIds.length}
        pinnedSet={pinnedSet}
        enemyCount={enemyIds.length}
        allyCount={allyIds.length}
        primaryBucket={primaryBucket}
        primaryLaneOpponent={primaryLaneOpponent}
        onSelectChampion={onSelectChampion}
      />
    </div>
  );
}
