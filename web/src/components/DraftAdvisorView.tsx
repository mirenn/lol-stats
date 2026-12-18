import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Ban,
  Camera,
  CheckCircle2,
  ClipboardPaste,
  ExternalLink,
  KeyRound,
  Loader2,
  RotateCcw,
  Search,
  Settings2,
  Shield,
  ShieldCheck,
  Sparkles,
  Star,
  Swords,
  Trash2,
  Upload,
  X,
} from "lucide-react";
import type {
  AssetsJson,
  CompBucket,
  DraftMatrixJson,
  PairRecord,
  Role,
  RoleFilterValue,
} from "../types/stats";
import { getChampionProfile } from "../utils/championProfile";
import {
  analyzeDraftScreenshot,
  clearVisionApiKey,
  compressScreenshotForVision,
  getVisionUsageSnapshot,
  loadVisionApiKey,
  loadVisionSettings,
  saveVisionApiKey,
  saveVisionSettings,
  VisionGuardError,
  type KeyStorageMode,
  type VisionModelId,
  type VisionSettings,
  type VisionUsageSnapshot,
} from "../utils/draftVision";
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
  pinnedChampionIds: number[];
  preferredRole: RoleFilterValue;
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

interface AllyDiagnosisFlag {
  id: "need_ap" | "need_ad" | "need_frontline" | "need_tank";
  label: string;
  tip: string;
  badgeClass: string;
}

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
  pinnedChampionIds,
  preferredRole,
  onSelectChampion,
}: DraftAdvisorViewProps) {
  const cache = useRef<Map<string, DraftMatrixJson>>(new Map());
  const fileInputRef = useRef<HTMLInputElement | null>(null);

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

  const [visionSettings, setVisionSettings] = useState<VisionSettings>(() =>
    loadVisionSettings()
  );
  const [savedApiKey, setSavedApiKey] = useState<string>(() =>
    loadVisionApiKey(loadVisionSettings())
  );
  const [apiKeyInput, setApiKeyInput] = useState<string>(() =>
    loadVisionApiKey(loadVisionSettings())
  );
  const [usageSnapshot, setUsageSnapshot] = useState<VisionUsageSnapshot>(() =>
    getVisionUsageSnapshot(loadVisionSettings())
  );
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [analyzing, setAnalyzing] = useState(false);
  const [visionError, setVisionError] = useState<string | null>(null);
  const [visionSummary, setVisionSummary] = useState<string | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [pendingBlob, setPendingBlob] = useState<Blob | null>(null);
  const [isDragging, setIsDragging] = useState(false);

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

  const runScreenshotAnalysis = useCallback(
    async (
      blob: Blob,
      overrideKey?: string,
      overrideSettings?: VisionSettings
    ) => {
      const effectiveSettings = overrideSettings ?? visionSettings;
      const effectiveKey = (overrideKey ?? savedApiKey).trim();

      setVisionError(null);
      setVisionSummary(null);

      let compressed;
      try {
        compressed = await compressScreenshotForVision(blob);
        setPreviewUrl(compressed.previewDataUrl);
      } catch (err) {
        setVisionError(
          err instanceof Error ? err.message : "画像の読み込みに失敗しました。"
        );
        return;
      }

      if (!effectiveKey) {
        setPendingBlob(blob);
        setSettingsOpen(true);
        setVisionError(
          "画像を受け取りました。下の設定から Gemini 無料枠 API キーを登録すると自動で解析を実行します。"
        );
        return;
      }

      setAnalyzing(true);
      setPendingBlob(null);
      try {
        const result = await analyzeDraftScreenshot({
          compressed,
          assets,
          settings: effectiveSettings,
          apiKey: effectiveKey,
        });

        if (result.myRole) {
          setMyRole(result.myRole);
        }
        setEnemyIds(result.enemyIds);
        setAllyIds(result.allyIds);
        setBanIds(result.banIds);

        const roleText = result.myRole
          ? `自ロール ${ROLE_SHORT_LABELS[result.myRole]} · `
          : "";
        const cacheTag = result.fromCache
          ? "（同一画像キャッシュ・API消費なし）"
          : "";
        const unresolvedTag =
          result.unresolvedNames.length > 0
            ? ` · 未解決: ${result.unresolvedNames.join(", ")}`
            : "";
        setVisionSummary(
          `認識完了: ${roleText}味方 ${result.allyIds.length}体 / 敵 ${result.enemyIds.length}体 / BAN ${result.banIds.length}体 ${cacheTag}${unresolvedTag}`.trim()
        );
      } catch (err) {
        if (
          err instanceof VisionGuardError &&
          (err.code === "MISSING_KEY" || err.code === "AUTH_ERROR")
        ) {
          setSettingsOpen(true);
        }
        setVisionError(
          err instanceof Error ? err.message : "画像の解析中にエラーが発生しました。"
        );
      } finally {
        setAnalyzing(false);
        setUsageSnapshot(getVisionUsageSnapshot(effectiveSettings));
      }
    },
    [assets, savedApiKey, visionSettings]
  );

  const analyzeRef = useRef(runScreenshotAnalysis);
  analyzeRef.current = runScreenshotAnalysis;

  useEffect(() => {
    function handleWindowPaste(event: ClipboardEvent) {
      const items = event.clipboardData?.items;
      if (!items) return;
      for (const item of Array.from(items)) {
        if (item.kind === "file" && item.type.startsWith("image/")) {
          const blob = item.getAsFile();
          if (blob) {
            event.preventDefault();
            void analyzeRef.current(blob);
          }
          break;
        }
      }
    }

    window.addEventListener("paste", handleWindowPaste);
    return () => {
      window.removeEventListener("paste", handleWindowPaste);
    };
  }, []);

  function updateVisionSettings(patchSettings: Partial<VisionSettings>) {
    const next: VisionSettings = { ...visionSettings, ...patchSettings };
    setVisionSettings(next);
    saveVisionSettings(next);
    if (savedApiKey) {
      saveVisionApiKey(savedApiKey, next);
    }
    setUsageSnapshot(getVisionUsageSnapshot(next));
  }

  function handleSaveApiKey() {
    const trimmed = apiKeyInput.trim();
    if (!trimmed) {
      clearVisionApiKey();
      setSavedApiKey("");
      setVisionSummary(null);
      return;
    }
    saveVisionApiKey(trimmed, visionSettings);
    setSavedApiKey(trimmed);
    setVisionError(null);
    if (pendingBlob) {
      const blobToAnalyze = pendingBlob;
      setPendingBlob(null);
      void runScreenshotAnalysis(blobToAnalyze, trimmed, visionSettings);
    }
  }

  function handleDeleteApiKey() {
    clearVisionApiKey();
    setSavedApiKey("");
    setApiKeyInput("");
    setPendingBlob(null);
    setVisionError(null);
    setVisionSummary("保存されていた Gemini API キーを削除しました。");
  }

  const activeBuckets = useMemo(() => {
    let adCount = 0;
    let apCount = 0;
    let tankCount = 0;
    let assassinCount = 0;
    for (const id of enemyIds) {
      const c = assets.champions[String(id)];
      if (!c) continue;
      const prof = getChampionProfile(c);
      if (prof.damageType === "AD") adCount += 1;
      else if (prof.damageType === "AP") apCount += 1;
      if (prof.isTank) tankCount += 1;
      if (prof.isAssassin) assassinCount += 1;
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

  const allyDiagnosis = useMemo(() => {
    let adCount = 0;
    let apCount = 0;
    let tankCount = 0;
    let bruiserCount = 0;

    for (const id of allyIds) {
      const c = assets.champions[String(id)];
      if (!c) continue;
      const prof = getChampionProfile(c);
      if (prof.damageType === "AD") adCount += 1;
      else if (prof.damageType === "AP") apCount += 1;
      if (prof.frontlineTier === "tank") tankCount += 1;
      else if (prof.frontlineTier === "bruiser") bruiserCount += 1;
    }

    const flags: AllyDiagnosisFlag[] = [];
    const needAp = allyIds.length >= 2 && apCount === 0 && adCount >= Math.min(3, allyIds.length);
    const needAd = allyIds.length >= 2 && adCount === 0 && apCount >= Math.min(3, allyIds.length);
    const needFrontline = allyIds.length >= 3 && tankCount === 0 && bruiserCount === 0;
    const needPureTank =
      allyIds.length >= 3 &&
      tankCount === 0 &&
      bruiserCount === 1 &&
      (myRole === "TOP" || myRole === "JUNGLE" || myRole === "UTILITY");

    if (needAp) {
      flags.push({
        id: "need_ap",
        label: "味方がAD偏重",
        tip: "APダメージ枠を出すと相手の物理防御固めを牽制できます。",
        badgeClass: "border-indigo-200 bg-indigo-50 text-indigo-800",
      });
    }
    if (needAd) {
      flags.push({
        id: "need_ad",
        label: "味方がAP偏重",
        tip: "ADダメージ枠を出すと相手の魔法防御固めを牽制できます。",
        badgeClass: "border-amber-200 bg-amber-50 text-amber-800",
      });
    }
    if (needFrontline) {
      flags.push({
        id: "need_frontline",
        label: "味方に前衛不在",
        tip: "タンク・前衛ファイターを補うと集団戦の立ち回りが安定します。",
        badgeClass: "border-emerald-200 bg-emerald-50 text-emerald-800",
      });
    } else if (needPureTank) {
      flags.push({
        id: "need_tank",
        label: "味方に純タンク不在",
        tip: "純タンクを補うとエンゲージと前線維持が安定します。",
        badgeClass: "border-teal-200 bg-teal-50 text-teal-800",
      });
    }

    return {
      adCount,
      apCount,
      tankCount,
      bruiserCount,
      needAp,
      needAd,
      needFrontline,
      needPureTank,
      flags,
    };
  }, [allyIds, myRole, assets.champions]);

  const roleShareByChamp = useMemo(() => {
    const shareMap = new Map<number, number>();
    if (!matrix) return shareMap;

    const totalGames = new Map<number, number>();
    const roleGames = new Map<number, number>();

    for (const entry of matrix.entries) {
      totalGames.set(entry.championId, (totalGames.get(entry.championId) ?? 0) + entry.games);
      if (entry.role === myRole) {
        roleGames.set(entry.championId, (roleGames.get(entry.championId) ?? 0) + entry.games);
      }
    }

    for (const [id, total] of totalGames.entries()) {
      const rGames = roleGames.get(id) ?? 0;
      shareMap.set(id, total > 0 ? rGames / total : 0);
    }
    return shareMap;
  }, [matrix, myRole]);

  const estimatedLaneOpponents = useMemo(() => {
    const ranked = enemyIds
      .map((id) => ({
        id,
        name: assets.champions[String(id)]?.name ?? String(id),
        share: roleShareByChamp.get(id) ?? 0,
      }))
      .sort((a, b) => b.share - a.share);

    const strong = ranked.filter((x) => x.share >= 0.25);
    if (strong.length > 0) return strong;
    if (ranked.length > 0 && ranked[0].share >= 0.1) return [ranked[0]];
    return [];
  }, [enemyIds, roleShareByChamp, assets.champions]);

  const pinnedSet = useMemo(() => new Set(pinnedChampionIds), [pinnedChampionIds]);

  const recommendations = useMemo(() => {
    if (!matrix) return [];
    const excluded = new Set([...enemyIds, ...allyIds, ...banIds]);
    const allyWeight = myRole === "BOTTOM" || myRole === "UTILITY" ? 1.3 : 0.8;
    const maxEnemyRoleShare = Math.max(
      0,
      ...enemyIds.map((id) => roleShareByChamp.get(id) ?? 0)
    );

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
          const enemyShare = roleShareByChamp.get(eId) ?? 0;
          const laneRec = laneMap.get(eId);
          const teamRec = enemyMap.get(eId);

          if (laneRec) {
            const [g, w] = laneRec;
            const lift = (w + 4 * baseWr) / (g + 4) - baseWr;
            const laneFactor =
              enemyShare >= 0.08 && maxEnemyRoleShare > 0
                ? Math.min(1.0, Math.max(0.2, enemyShare / maxEnemyRoleShare))
                : 0.25;
            weightedLift += lift * (1.8 * laneFactor);
            if (enemyShare >= 0.2 || !teamRec) {
              evidence.push(`対面 ${eName} ${w}勝${g - w}敗`);
            }
          }
          if (teamRec) {
            const [g, w] = teamRec;
            const lift = (w + 4 * baseWr) / (g + 4) - baseWr;
            weightedLift += lift * 1.0;
            if ((!laneRec || enemyShare < 0.2) && g >= 2) {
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

        let compBonus = 0;
        const compTags: string[] = [];
        const candAsset = assets.champions[String(entry.championId)];
        if (candAsset) {
          const candProfile = getChampionProfile(candAsset);
          if (allyDiagnosis.needAp) {
            if (candProfile.damageType === "AP") {
              compBonus += 0.015;
              compTags.push("AP補完");
            } else if (candProfile.damageType === "MIXED") {
              compBonus += 0.006;
              compTags.push("混合火力");
            }
          }
          if (allyDiagnosis.needAd) {
            if (candProfile.damageType === "AD") {
              compBonus += 0.015;
              compTags.push("AD補完");
            } else if (candProfile.damageType === "MIXED") {
              compBonus += 0.006;
              compTags.push("混合火力");
            }
          }
          if (allyDiagnosis.needFrontline) {
            if (candProfile.frontlineTier === "tank") {
              compBonus += 0.015;
              compTags.push("前衛タンク補完");
            } else if (candProfile.frontlineTier === "bruiser") {
              compBonus += 0.008;
              compTags.push("前衛補完");
            }
          } else if (allyDiagnosis.needPureTank && candProfile.frontlineTier === "tank") {
            compBonus += 0.009;
            compTags.push("タンク補完");
          }
        }

        const estimatedWr =
          Math.min(0.9, Math.max(0.1, baseWr + weightedLift + compBonus)) * 100;
        const delta = estimatedWr - baseWr * 100;
        return {
          entry,
          estimatedWr,
          delta,
          compTags,
          evidence: evidence.slice(0, 4),
        };
      });

    scored.sort(
      (a, b) =>
        b.estimatedWr - a.estimatedWr || b.entry.games - a.entry.games
    );

    const filtered =
      onlyPinned && pinnedSet.size > 0
        ? scored.filter((item) => pinnedSet.has(item.entry.championId))
        : scored;

    return filtered.slice(0, 12);
  }, [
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
  ]);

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
  const keyConfigured = savedApiKey.trim().length > 0;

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
              setPreviewUrl(null);
              setVisionSummary(null);
              setVisionError(null);
              setPendingBlob(null);
            }}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            クリア
          </button>
        </div>

        {/* Screenshot Paste / Dropzone & Free-tier Hard-stop Guard */}
        <div
          onDragOver={(e) => {
            e.preventDefault();
            setIsDragging(true);
          }}
          onDragLeave={() => setIsDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setIsDragging(false);
            const file = e.dataTransfer.files?.[0];
            if (file) {
              void runScreenshotAnalysis(file);
            }
          }}
          className={`mb-4 rounded-xl border-2 border-dashed p-3 transition ${
            isDragging
              ? "border-blue-500 bg-blue-50/70"
              : "border-slate-200 bg-slate-50/60"
          }`}
        >
          <div className="flex flex-wrap items-center justify-between gap-2.5">
            <div className="flex items-center gap-2.5">
              <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-blue-600/10 text-blue-600">
                {analyzing ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <Camera className="h-4 w-4" />
                )}
              </div>
              <div>
                <div className="flex flex-wrap items-center gap-1.5 text-xs font-bold text-slate-800">
                  <span>スクショから自動読み取り（Gemini Flash Vision）</span>
                  <span className="inline-flex items-center gap-1 rounded-full border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700">
                    <ShieldCheck className="h-3 w-3" />
                    {keyConfigured
                      ? `自動停止ガード稼働中: 本日 ${usageSnapshot.dailyCount}/${visionSettings.dailyLimit}回 · 今月 ${usageSnapshot.monthlyCount}/${visionSettings.monthlyLimit}回`
                      : "無料枠・自動停止ガード付き"}
                  </span>
                </div>
                <p className="mt-0.5 text-[11px] text-slate-500">
                  <span className="inline-flex items-center gap-1 font-medium text-slate-700">
                    <ClipboardPaste className="h-3 w-3" />
                    Win+Shift+S のあと画面上で Ctrl+V
                  </span>{" "}
                  または画像をドロップ / 選択（トップ後出し用に味方4体・敵5体・BANを一括入力）
                </p>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              <input
                ref={fileInputRef}
                type="file"
                accept="image/*"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  e.target.value = "";
                  if (file) {
                    void runScreenshotAnalysis(file);
                  }
                }}
              />
              <button
                type="button"
                disabled={analyzing}
                onClick={() => fileInputRef.current?.click()}
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
              >
                <Upload className="h-3.5 w-3.5" />
                画像を選択
              </button>
              <button
                type="button"
                onClick={() => setSettingsOpen((v) => !v)}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-xs font-semibold transition ${
                  keyConfigured
                    ? "border-slate-300 bg-white text-slate-700 hover:bg-slate-50"
                    : "border-blue-300 bg-blue-50 text-blue-700 hover:bg-blue-100"
                }`}
              >
                <Settings2 className="h-3.5 w-3.5" />
                {keyConfigured ? "APIキー・上限設定" : "APIキー設定（無料）"}
              </button>
            </div>
          </div>

          {(previewUrl || visionSummary || visionError) && (
            <div className="mt-2.5 flex flex-wrap items-center gap-3 border-t border-slate-200/80 pt-2.5">
              {previewUrl && (
                <img
                  src={previewUrl}
                  alt="解析したバンピック画像"
                  className="h-14 w-24 shrink-0 rounded-lg border border-slate-200 object-cover"
                />
              )}
              <div className="min-w-0 flex-1 space-y-1 text-xs">
                {analyzing && (
                  <p className="flex items-center gap-1.5 font-medium text-blue-700">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    バンピック画面を解析しています…
                  </p>
                )}
                {visionSummary && (
                  <p className="flex items-center gap-1.5 font-medium text-emerald-700">
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0" />
                    <span>{visionSummary}</span>
                  </p>
                )}
                {visionError && (
                  <p className="flex items-start gap-1.5 font-medium text-rose-700">
                    <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                    <span>{visionError}</span>
                  </p>
                )}
              </div>
            </div>
          )}

          {settingsOpen && (
            <div className="mt-3 rounded-xl border border-slate-200 bg-white p-3.5 text-xs shadow-2xs">
              <div className="mb-2.5 flex flex-wrap items-start justify-between gap-2">
                <div className="flex items-center gap-1.5 font-bold text-slate-800">
                  <KeyRound className="h-3.5 w-3.5 text-blue-600" />
                  Gemini API キー & 課金ゼロ自動停止ガード設定
                </div>
                <a
                  href="https://aistudio.google.com/apikey"
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1 text-[11px] font-semibold text-blue-600 hover:underline"
                >
                  Google AI Studio で無料キー取得
                  <ExternalLink className="h-3 w-3" />
                </a>
              </div>

              <div className="mb-3 rounded-lg border border-emerald-200 bg-emerald-50/80 p-2.5 text-[11px] leading-relaxed text-emerald-900">
                <p className="font-bold">放置してもお金がかからないための2重ガード:</p>
                <ul className="mt-1 list-disc space-y-0.5 pl-4">
                  <li>
                    Google AI Studio で<strong>請求先アカウント（クレジットカード）未連携</strong>
                    の無料枠キーを使えば、上限到達時は API 側が{" "}
                    <code className="rounded bg-white px-1">429</code> で自動停止するため請求は発生しません。
                  </li>
                  <li>
                    さらに本アプリ内の<strong>自動停止サーキットブレーカー</strong>
                    が、設定した 1日/1ヶ月の上限回数に達した時点でリクエスト送信前に強制ブロックします（リトライ送信なし・キーの自動消去も設定可能）。
                  </li>
                </ul>
              </div>

              <div className="grid gap-3 md:grid-cols-2">
                <div>
                  <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                    Gemini API キー（ブラウザ内のみに保持・外部サーバー保存なし）
                  </label>
                  <div className="flex gap-1.5">
                    <input
                      type="password"
                      value={apiKeyInput}
                      onChange={(e) => setApiKeyInput(e.target.value)}
                      placeholder="AIza..."
                      autoComplete="off"
                      className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900 outline-none focus:border-blue-500"
                    />
                    <button
                      type="button"
                      onClick={handleSaveApiKey}
                      className="shrink-0 rounded-lg bg-blue-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-blue-700"
                    >
                      保存
                    </button>
                    {keyConfigured && (
                      <button
                        type="button"
                        onClick={handleDeleteApiKey}
                        title="保存したキーを削除"
                        className="inline-flex shrink-0 items-center gap-1 rounded-lg border border-rose-200 bg-rose-50 px-2.5 py-1.5 text-xs font-semibold text-rose-700 hover:bg-rose-100"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        削除
                      </button>
                    )}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                      キーの保存方式
                    </label>
                    <select
                      value={visionSettings.storageMode}
                      onChange={(e) =>
                        updateVisionSettings({
                          storageMode: e.target.value as KeyStorageMode,
                        })
                      }
                      className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-blue-500"
                    >
                      <option value="local">ブラウザ保存（期限で自動消去）</option>
                      <option value="session">タブを閉じたら自動消去</option>
                    </select>
                  </div>

                  {visionSettings.storageMode === "local" ? (
                    <div>
                      <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                        キー自動消去期限
                      </label>
                      <select
                        value={visionSettings.autoExpireDays}
                        onChange={(e) =>
                          updateVisionSettings({
                            autoExpireDays: Number(e.target.value),
                          })
                        }
                        className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-blue-500"
                      >
                        <option value={7}>7日後に自動消去</option>
                        <option value={30}>30日後に自動消去（推奨）</option>
                        <option value={0}>無期限</option>
                      </select>
                    </div>
                  ) : (
                    <div>
                      <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                        使用モデル
                      </label>
                      <select
                        value={visionSettings.model}
                        onChange={(e) =>
                          updateVisionSettings({
                            model: e.target.value as VisionModelId,
                          })
                        }
                        className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-blue-500"
                      >
                        <option value="gemini-4-hydrogen">gemini-4-hydrogen（推奨・高速）</option>
                        <option value="gemini-4-neon">gemini-4-neon（高精度・有料枠）</option>
                        <option value="gemini-3.5-flash-lite">gemini-3.5-flash-lite（軽量）</option>
                      </select>
                    </div>
                  )}
                </div>
              </div>

              <div className="mt-2.5 grid gap-2 sm:grid-cols-3">
                <div>
                  <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                    1日の自動停止上限
                  </label>
                  <select
                    value={visionSettings.dailyLimit}
                    onChange={(e) =>
                      updateVisionSettings({ dailyLimit: Number(e.target.value) })
                    }
                    className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-blue-500"
                  >
                    <option value={5}>5回 / 日（厳格）</option>
                    <option value={15}>15回 / 日（標準）</option>
                    <option value={30}>30回 / 日</option>
                    <option value={50}>50回 / 日</option>
                  </select>
                </div>

                <div>
                  <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                    1ヶ月の自動停止上限
                  </label>
                  <select
                    value={visionSettings.monthlyLimit}
                    onChange={(e) =>
                      updateVisionSettings({ monthlyLimit: Number(e.target.value) })
                    }
                    className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-blue-500"
                  >
                    <option value={50}>50回 / 月</option>
                    <option value={150}>150回 / 月（標準）</option>
                    <option value={300}>300回 / 月</option>
                  </select>
                </div>

                {visionSettings.storageMode === "local" && (
                  <div>
                    <label className="mb-1 block text-[11px] font-semibold text-slate-600">
                      使用モデル
                    </label>
                    <select
                      value={visionSettings.model}
                      onChange={(e) =>
                        updateVisionSettings({
                          model: e.target.value as VisionModelId,
                        })
                      }
                      className="w-full rounded-lg border border-slate-300 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-blue-500"
                    >
                      <option value="gemini-4-hydrogen">gemini-4-hydrogen（推奨・高速）</option>
                      <option value="gemini-4-neon">gemini-4-neon（高精度・有料枠）</option>
                      <option value="gemini-3.5-flash-lite">gemini-3.5-flash-lite（軽量）</option>
                    </select>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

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
            excludedIds={[...enemyIds, ...allyIds, ...banIds]}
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
            excludedIds={[...enemyIds, ...allyIds, ...banIds]}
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
            excludedIds={[...enemyIds, ...allyIds, ...banIds]}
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

        {(enemyIds.length > 0 || allyIds.length >= 2) && (
          <div className="mt-4 space-y-2.5 rounded-xl border border-slate-200 bg-slate-50/80 p-3">
            {enemyIds.length > 0 && (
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

            {allyIds.length >= 2 && (
              <div
                className={
                  enemyIds.length > 0 ? "border-t border-slate-200/80 pt-2.5" : ""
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
        )}
      </section>

      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs sm:p-5">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-1.5 text-sm font-bold text-slate-900">
            <Sparkles className="h-4 w-4 text-blue-600" />
            {ROLE_SHORT_LABELS[myRole]} おすすめピック候補 Top {recommendations.length}
            {onlyPinned && pinnedChampionIds.length > 0 && (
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
                              : compTags.length > 0
                                ? "味方構成補完ボーナス適用中"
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
              }
            )}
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
  icon,
  onAdd,
  onRemove,
}: {
  title: string;
  placeholder: string;
  selectedIds: number[];
  excludedIds: number[];
  maxCount: number;
  assets: AssetsJson;
  chipTone: "rose" | "blue" | "slate";
  icon?: React.ReactNode;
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
      : chipTone === "blue"
        ? "border-blue-200 bg-blue-50/70 text-blue-900"
        : "border-slate-300 bg-slate-100/90 text-slate-700";

  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-3">
      <div className="mb-2 flex items-center justify-between text-xs font-semibold text-slate-700">
        <span className="inline-flex items-center gap-1.5">
          {icon}
          {title}
        </span>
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
