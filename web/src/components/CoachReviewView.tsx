import { useEffect, useMemo, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Cpu,
  FileJson,
  Flame,
  Lightbulb,
  RotateCcw,
  Sparkles,
  Swords,
  Target,
  TrendingDown,
  Upload,
} from "lucide-react";
import type {
  CoachBlunder,
  CoachBucketStat,
  CoachingReportJson,
  PpoPrediction,
  WebModelManifestJson,
} from "../types/coach";
import {
  ACTION_LABELS_JA,
  SAMPLE_COACHING_REPORT,
  formatActionJa,
  formatMatchTime,
} from "../utils/coachSampleData";
import { loadWebPpoModel, type WebPpoModel } from "../utils/ppoInference";
import { BrowserArenaView, type PendingDrillRequest } from "./BrowserArenaView";

type BucketCategory = CoachBucketStat["category"];
type CoachSubTab = "arena" | "review";

const CATEGORY_TABS: Array<{ id: BucketCategory; label: string }> = [
  { id: "wave", label: "ウェーブ状況別" },
  { id: "hp", label: "HP差別" },
  { id: "level", label: "レベル帯別" },
  { id: "zone", label: "レーン位置別" },
];

function severityBadge(severity: CoachBlunder["severity"]) {
  if (severity === "critical") {
    return {
      label: "重大な悪手",
      cls: "border-rose-200 bg-rose-50 text-rose-700",
    };
  }
  if (severity === "major") {
    return {
      label: "大きなミス",
      cls: "border-amber-200 bg-amber-50 text-amber-800",
    };
  }
  return {
    label: "改善余地",
    cls: "border-slate-200 bg-slate-100 text-slate-700",
  };
}

function ValueChart({
  report,
  selectedBlunderT,
  onSelectTime,
}: {
  report: CoachingReportJson;
  selectedBlunderT: number | null;
  onSelectTime: (t: number) => void;
}) {
  const points = report.timeline;
  const width = 760;
  const height = 220;
  const pad = { top: 20, right: 20, bottom: 30, left: 44 };
  const plotW = width - pad.left - pad.right;
  const plotH = height - pad.top - pad.bottom;

  if (points.length === 0) {
    return (
      <div className="flex h-48 items-center justify-center rounded-xl border border-dashed border-slate-200 text-xs text-slate-500">
        タイムラインデータがありません
      </div>
    );
  }

  const minT = points[0].t;
  const maxT = Math.max(points[points.length - 1].t, minT + 1);
  const rawVals = points.map((p) => p.value);
  const absMax = Math.max(1.0, ...rawVals.map((v) => Math.abs(v))) * 1.1;
  const minV = -absMax;
  const maxV = absMax;

  const xOf = (t: number) => pad.left + ((t - minT) / (maxT - minT)) * plotW;
  const yOf = (v: number) =>
    pad.top + (1 - (v - minV) / (maxV - minV)) * plotH;

  const zeroY = yOf(0);
  const linePath = points
    .map((p, idx) => `${idx === 0 ? "M" : "L"} ${xOf(p.t).toFixed(1)} ${yOf(p.value).toFixed(1)}`)
    .join(" ");

  const areaPath = `${linePath} L ${xOf(points[points.length - 1].t).toFixed(1)} ${zeroY.toFixed(1)} L ${xOf(points[0].t).toFixed(1)} ${zeroY.toFixed(1)} Z`;

  const timeTicks = [0, 0.25, 0.5, 0.75, 1].map((r) => minT + (maxT - minT) * r);

  return (
    <div className="w-full overflow-x-auto">
      <svg
        viewBox={`0 0 ${width} ${height}`}
        className="h-56 w-full min-w-[520px]"
        role="img"
        aria-label="評価値推移グラフ"
      >
        <defs>
          <linearGradient id="coachValGrad" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="#2563eb" stopOpacity="0.24" />
            <stop offset="50%" stopColor="#2563eb" stopOpacity="0.04" />
            <stop offset="100%" stopColor="#e11d48" stopOpacity="0.20" />
          </linearGradient>
        </defs>

        {/* Horizontal reference lines */}
        {[-absMax * 0.6, 0, absMax * 0.6].map((v, i) => {
          const y = yOf(v);
          return (
            <g key={i}>
              <line
                x1={pad.left}
                x2={width - pad.right}
                y1={y}
                y2={y}
                stroke={v === 0 ? "#94a3b8" : "#e2e8f0"}
                strokeDasharray={v === 0 ? "4 4" : undefined}
                strokeWidth={v === 0 ? 1.2 : 1}
              />
              <text
                x={pad.left - 8}
                y={y + 3}
                textAnchor="end"
                className="fill-slate-400 text-[10px]"
              >
                {v > 0 ? `+${v.toFixed(1)}` : v.toFixed(1)}
              </text>
            </g>
          );
        })}

        {/* Area & Line */}
        <path d={areaPath} fill="url(#coachValGrad)" />
        <path
          d={linePath}
          fill="none"
          stroke="#2563eb"
          strokeWidth={2.2}
          strokeLinejoin="round"
        />

        {/* Blunder markers */}
        {report.blunders.map((b) => {
          const cx = xOf(b.t);
          const cy = yOf(b.valueBefore);
          const isSelected = selectedBlunderT === b.t;
          return (
            <g
              key={b.rank}
              onClick={() => onSelectTime(b.t)}
              className="cursor-pointer"
            >
              <line
                x1={cx}
                x2={cx}
                y1={pad.top}
                y2={height - pad.bottom}
                stroke="#f43f5e"
                strokeOpacity={isSelected ? 0.55 : 0.22}
                strokeDasharray="3 3"
              />
              <circle
                cx={cx}
                cy={cy}
                r={isSelected ? 7.5 : 5.5}
                fill="#e11d48"
                stroke="#ffffff"
                strokeWidth={2}
              />
              <text
                x={cx}
                y={cy - 10}
                textAnchor="middle"
                className="fill-rose-700 text-[10px] font-bold"
              >
                #{b.rank}
              </text>
            </g>
          );
        })}

        {/* X axis ticks */}
        {timeTicks.map((t, i) => (
          <text
            key={i}
            x={xOf(t)}
            y={height - 8}
            textAnchor="middle"
            className="fill-slate-500 text-[10px]"
          >
            {formatMatchTime(t)}
          </text>
        ))}
      </svg>
    </div>
  );
}

export function CoachReviewView() {
  const [subTab, setSubTab] = useState<CoachSubTab>("arena");
  const [report, setReport] = useState<CoachingReportJson>(SAMPLE_COACHING_REPORT);
  const [isSample, setIsSample] = useState(true);
  const [hasLiveSnapshots, setHasLiveSnapshots] = useState(false);
  const [pendingDrill, setPendingDrill] = useState<PendingDrillRequest | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [selectedBlunderRank, setSelectedBlunderRank] = useState<number>(1);
  const [bucketTab, setBucketTab] = useState<BucketCategory>("wave");

  // Browser PPO model check (Step 1 integration)
  const [manifest, setManifest] = useState<WebModelManifestJson | null>(null);
  const [selectedModelId, setSelectedModelId] = useState<string>("");
  const [loadedModel, setLoadedModel] = useState<WebPpoModel | null>(null);
  const [modelLoading, setModelLoading] = useState(false);
  const [modelError, setModelError] = useState<string | null>(null);
  const [benchResult, setBenchResult] = useState<PpoPrediction | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    let active = true;
    fetch("/models/manifest.json")
      .then((res) => (res.ok ? (res.json() as Promise<WebModelManifestJson>) : null))
      .then((data) => {
        if (!active || !data || !Array.isArray(data.models) || data.models.length === 0) {
          return;
        }
        setManifest(data);
        setSelectedModelId(data.models[0].id);
      })
      .catch(() => {
        // Manifest not exported yet — UI will show export command
      });
    return () => {
      active = false;
    };
  }, []);

  const selectedBlunder = useMemo(
    () =>
      report.blunders.find((b) => b.rank === selectedBlunderRank) ??
      report.blunders[0] ??
      null,
    [report.blunders, selectedBlunderRank]
  );

  const filteredBuckets = useMemo(
    () => report.buckets.filter((b) => b.category === bucketTab),
    [report.buckets, bucketTab]
  );

  async function handleFileChange(file: File | null) {
    if (!file) return;
    setLoadError(null);
    try {
      const text = await file.text();
      const parsed = JSON.parse(text) as Partial<CoachingReportJson>;
      if (parsed.format !== "lol_stats_coaching_v1" || !parsed.match || !Array.isArray(parsed.timeline)) {
        throw new Error(
          "対応していない JSON 形式です（lol_stats_coaching_v1 のレポートファイルを選択してください）。"
        );
      }
      setReport(parsed as CoachingReportJson);
      setIsSample(false);
      setSelectedBlunderRank(parsed.blunders?.[0]?.rank ?? 1);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "ファイルの読み込みに失敗しました");
    }
  }

  async function handleRunBrowserInference() {
    if (!manifest || !selectedModelId) return;
    const entry = manifest.models.find((m) => m.id === selectedModelId);
    if (!entry) return;

    setModelLoading(true);
    setModelError(null);
    try {
      let model = loadedModel;
      if (!model || model.meta.champion !== entry.champion) {
        model = await loadWebPpoModel(`/models/${entry.file}`);
        setLoadedModel(model);
      }
      const zeroObs = new Float32Array(model.meta.obs_dim);
      const mask = new Array<boolean>(model.meta.num_actions).fill(true);
      const pred = model.predict(zeroObs, mask);
      setBenchResult(pred);
    } catch (err) {
      setModelError(err instanceof Error ? err.message : "推論テストに失敗しました");
    } finally {
      setModelLoading(false);
    }
  }

  const { summary } = report.match;

  return (
    <div className="space-y-5">
      {/* Sub-navigation: Browser Arena vs Coach Review */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex rounded-xl border border-slate-200 bg-white p-1 shadow-2xs">
          <button
            type="button"
            onClick={() => setSubTab("arena")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
              subTab === "arena"
                ? "bg-blue-600 text-white shadow-xs"
                : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
            }`}
          >
            <Swords className="h-3.5 w-3.5" />
            ブラウザで AI と対戦
          </button>
          <button
            type="button"
            onClick={() => setSubTab("review")}
            className={`inline-flex items-center gap-1.5 rounded-lg px-3.5 py-1.5 text-xs font-semibold transition ${
              subTab === "review"
                ? "bg-blue-600 text-white shadow-xs"
                : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
            }`}
          >
            <Activity className="h-3.5 w-3.5" />
            振り返り・悪手分析
          </button>
        </div>
        {hasLiveSnapshots && (
          <span className="text-[11px] font-medium text-emerald-700">
            直前のブラウザ対戦スナップショット保持中（悪手からのやり直しドリル可）
          </span>
        )}
      </div>

      {/* Keep BrowserArenaView mounted so Pyodide session & snapshots persist across sub-tabs */}
      <div className={subTab === "arena" ? "block" : "hidden"}>
        <BrowserArenaView
          manifest={manifest}
          pendingDrill={pendingDrill}
          onDrillConsumed={() => setPendingDrill(null)}
          onMatchFinished={(newReport, hasSnaps) => {
            setReport(newReport);
            setIsSample(false);
            setHasLiveSnapshots(hasSnaps);
            setSelectedBlunderRank(newReport.blunders[0]?.rank ?? 1);
            setSubTab("review");
          }}
        />
      </div>

      {subTab === "review" && (
        <div className="space-y-5">
      {/* Header & File Upload Bar */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-lg font-bold text-slate-900">
                1v1 対戦・AI コーチング振り返り
              </h2>
              {isSample ? (
                <span className="rounded-full border border-blue-200 bg-blue-50 px-2.5 py-0.5 text-[11px] font-semibold text-blue-700">
                  サンプル試合表示中
                </span>
              ) : (
                <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700">
                  カスタムレポート読込済
                </span>
              )}
            </div>
            <p className="text-xs text-slate-500">
              強化学習モデル（Actor + Critic）の評価値推移から「悪手ポイント」と「局面別の癖」を抽出し、次の試合で直すポイントを可視化します。
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <input
              ref={fileInputRef}
              type="file"
              accept=".json,application/json"
              className="hidden"
              onChange={(e) => handleFileChange(e.target.files?.[0] ?? null)}
            />
            <button
              type="button"
              onClick={() => fileInputRef.current?.click()}
              className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-blue-700"
            >
              <Upload className="h-3.5 w-3.5" />
              振り返り JSON を読み込む
            </button>
            {!isSample && (
              <button
                type="button"
                onClick={() => {
                  setReport(SAMPLE_COACHING_REPORT);
                  setIsSample(true);
                  setSelectedBlunderRank(1);
                }}
                className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
              >
                <FileJson className="h-3.5 w-3.5" />
                サンプルに戻す
              </button>
            )}
          </div>
        </div>

        {loadError && (
          <div className="mt-3 rounded-xl border border-rose-200 bg-rose-50 px-3.5 py-2.5 text-xs text-rose-700">
            {loadError}
          </div>
        )}

        {/* Match KPI Strip */}
        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3">
            <div className="text-[11px] text-slate-500">マッチアップ</div>
            <div className="mt-0.5 text-sm font-bold text-slate-900">
              {report.match.humanChamp} vs {report.match.aiChamp}
            </div>
            <div className="text-[11px] text-slate-500">
              {formatMatchTime(report.match.durationSec)} ·{" "}
              {report.match.humanSide === "blue" ? "Blue側" : "Red側"}
            </div>
          </div>

          <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3">
            <div className="text-[11px] text-slate-500">ゴールド差</div>
            <div
              className={`mt-0.5 text-sm font-bold ${
                summary.goldDiff >= 0 ? "text-emerald-700" : "text-rose-700"
              }`}
            >
              {summary.goldDiff >= 0 ? `+${summary.goldDiff}G` : `${summary.goldDiff}G`}
            </div>
            <div className="text-[11px] text-slate-500">
              K/D: {summary.humanKills} / {summary.humanDeaths}
            </div>
          </div>

          <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3">
            <div className="text-[11px] text-slate-500">CS（差）</div>
            <div className="mt-0.5 text-sm font-bold text-slate-900">
              {summary.humanCs} CS{" "}
              <span
                className={
                  summary.csDiff >= 0 ? "text-emerald-700" : "text-rose-700"
                }
              >
                ({summary.csDiff >= 0 ? `+${summary.csDiff}` : summary.csDiff})
              </span>
            </div>
            <div className="text-[11px] text-slate-500">相手: {summary.aiCs} CS</div>
          </div>

          <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3">
            <div className="text-[11px] text-slate-500">AI 最善手一致率</div>
            <div className="mt-0.5 text-sm font-bold text-blue-700">
              {(summary.aiAgreementRate * 100).toFixed(1)}%
            </div>
            <div className="text-[11px] text-slate-500">目安: 45%以上で安定</div>
          </div>

          <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3">
            <div className="text-[11px] text-slate-500">検出された悪手</div>
            <div className="mt-0.5 text-sm font-bold text-rose-700">
              {summary.blunderCount} 場面
            </div>
            <div className="text-[11px] text-slate-500">評価値急落ポイント</div>
          </div>

          <div className="rounded-xl border border-slate-200/80 bg-slate-50/70 p-3">
            <div className="text-[11px] text-slate-500">初回リコール</div>
            <div className="mt-0.5 text-sm font-bold text-slate-900">
              {summary.firstRecallSec !== null
                ? formatMatchTime(summary.firstRecallSec)
                : "記録なし"}
            </div>
            <div className="text-[11px] text-slate-500">目安: 3:30〜4:30</div>
          </div>
        </div>
      </section>

      {/* Strengths & Improvements */}
      <div className="grid gap-4 md:grid-cols-2">
        <section className="rounded-2xl border border-amber-200/80 bg-amber-50/40 p-4">
          <div className="mb-2 flex items-center gap-2 text-sm font-bold text-amber-900">
            <Target className="h-4 w-4 text-amber-600" />
            次の試合で意識すべき改善点
          </div>
          <ul className="space-y-1.5 text-xs leading-relaxed text-slate-800">
            {report.improvements.map((item, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <Flame className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </section>

        <section className="rounded-2xl border border-emerald-200/80 bg-emerald-50/40 p-4">
          <div className="mb-2 flex items-center gap-2 text-sm font-bold text-emerald-900">
            <CheckCircle2 className="h-4 w-4 text-emerald-600" />
            良かった点・維持したい強み
          </div>
          <ul className="space-y-1.5 text-xs leading-relaxed text-slate-800">
            {report.strengths.map((item, idx) => (
              <li key={idx} className="flex items-start gap-2">
                <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </section>
      </div>

      {/* Value Graph */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-blue-600" />
            <h3 className="text-sm font-bold text-slate-900">
              AI 評価値（Critic V）の推移とターニングポイント
            </h3>
          </div>
          <span className="text-[11px] text-slate-500">
            赤いピン（#1〜）をクリックすると下の悪手詳細に連動します
          </span>
        </div>

        <ValueChart
          report={report}
          selectedBlunderT={selectedBlunder?.t ?? null}
          onSelectTime={(t) => {
            const hit = report.blunders.find((b) => b.t === t);
            if (hit) setSelectedBlunderRank(hit.rank);
          }}
        />
      </section>

      {/* Blunders Section */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs">
        <div className="mb-4 flex items-center gap-2">
          <TrendingDown className="h-4 w-4 text-rose-600" />
          <h3 className="text-sm font-bold text-slate-900">
            悪手（評価値が急落した場面）のAI比較
          </h3>
        </div>

        {report.blunders.length === 0 ? (
          <p className="text-xs text-slate-500">
            大きな評価値急落（悪手）は検出されませんでした。
          </p>
        ) : (
          <div className="grid gap-4 lg:grid-cols-12">
            {/* Blunder List */}
            <div className="space-y-2 lg:col-span-4">
              {report.blunders.map((b) => {
                const badge = severityBadge(b.severity);
                const active = selectedBlunder?.rank === b.rank;
                return (
                  <button
                    key={b.rank}
                    type="button"
                    onClick={() => setSelectedBlunderRank(b.rank)}
                    className={`w-full rounded-xl border p-3 text-left transition ${
                      active
                        ? "border-blue-500 bg-blue-50/50 ring-1 ring-blue-500/30"
                        : "border-slate-200 bg-white hover:bg-slate-50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-xs font-bold text-slate-900">
                        #{b.rank} · {formatMatchTime(b.t)}
                      </span>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold ${badge.cls}`}
                      >
                        {badge.label} (-{b.valueDrop.toFixed(2)})
                      </span>
                    </div>
                    <div className="mt-1.5 text-[11px] text-slate-600">
                      あなた:{" "}
                      <span className="font-semibold text-rose-700">
                        {ACTION_LABELS_JA[b.humanAction] ?? b.humanAction}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-600">
                      AI推奨:{" "}
                      <span className="font-semibold text-blue-700">
                        {ACTION_LABELS_JA[b.aiRecommendations[0]?.name] ??
                          b.aiRecommendations[0]?.name}
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>

            {/* Selected Blunder Detail */}
            {selectedBlunder && (
              <div className="rounded-xl border border-slate-200 bg-slate-50/60 p-4 lg:col-span-8">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <AlertTriangle className="h-4 w-4 text-rose-600" />
                    <h4 className="text-sm font-bold text-slate-900">
                      場面 #{selectedBlunder.rank}（{formatMatchTime(selectedBlunder.t)}）
                    </h4>
                  </div>
                  <div className="text-xs font-semibold text-rose-700">
                    評価値 {selectedBlunder.valueBefore.toFixed(2)} →{" "}
                    {selectedBlunder.valueAfter.toFixed(2)}（-{selectedBlunder.valueDrop.toFixed(2)}）
                  </div>
                </div>

                {/* Context Chips */}
                <div className="mt-3 flex flex-wrap gap-2 text-[11px]">
                  <span className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-slate-700">
                    Lv {selectedBlunder.context.selfLevel} vs Lv{" "}
                    {selectedBlunder.context.oppLevel}
                  </span>
                  <span className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-slate-700">
                    HP {selectedBlunder.context.selfHpPct}% vs{" "}
                    {selectedBlunder.context.oppHpPct}%
                  </span>
                  <span className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-slate-700">
                    ミニオン 味方 {selectedBlunder.context.allyMinions} vs 敵{" "}
                    {selectedBlunder.context.enemyMinions}
                  </span>
                  <span className="rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-slate-700">
                    {selectedBlunder.context.laneZone}
                  </span>
                </div>

                {/* Your Action vs AI Top 3 */}
                <div className="mt-4 grid gap-3 sm:grid-cols-2">
                  <div className="rounded-xl border border-rose-200 bg-white p-3">
                    <div className="text-[11px] font-semibold text-rose-700">
                      あなたの行動
                    </div>
                    <div className="mt-1 text-sm font-bold text-slate-900">
                      {formatActionJa(selectedBlunder.humanAction)}
                    </div>
                  </div>

                  <div className="rounded-xl border border-blue-200 bg-white p-3">
                    <div className="text-[11px] font-semibold text-blue-700">
                      AI モデルの推奨行動（上位3手）
                    </div>
                    <div className="mt-1.5 space-y-1.5">
                      {selectedBlunder.aiRecommendations.map((rec) => (
                        <div key={rec.action} className="space-y-0.5">
                          <div className="flex items-center justify-between text-[11px]">
                            <span className="font-medium text-slate-800">
                              {ACTION_LABELS_JA[rec.name] ?? rec.name}
                            </span>
                            <span className="font-semibold text-blue-700">
                              {(rec.prob * 100).toFixed(0)}%
                            </span>
                          </div>
                          <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-100">
                            <div
                              className="h-full rounded-full bg-blue-600"
                              style={{ width: `${Math.min(100, rec.prob * 100)}%` }}
                            />
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>

                {/* Diagnosis & Advice */}
                <div className="mt-4 space-y-2 rounded-xl border border-slate-200 bg-white p-3.5 text-xs">
                  <div>
                    <span className="font-bold text-slate-800">原因分析: </span>
                    <span className="text-slate-700">{selectedBlunder.diagnosis}</span>
                  </div>
                  <div className="flex items-start gap-1.5 text-blue-900">
                    <Lightbulb className="mt-0.5 h-3.5 w-3.5 shrink-0 text-blue-600" />
                    <span>
                      <strong className="font-semibold">改善アクション: </strong>
                      {selectedBlunder.advice}
                    </span>
                  </div>
                  {hasLiveSnapshots && (
                    <div className="pt-2">
                      <button
                        type="button"
                        onClick={() => {
                          setPendingDrill({
                            id: Date.now(),
                            targetT: selectedBlunder.t,
                            origDrop: selectedBlunder.valueDrop,
                          });
                          setSubTab("arena");
                        }}
                        className="inline-flex items-center gap-1.5 rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-blue-700"
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                        この場面（{formatMatchTime(selectedBlunder.t)}）から 15 秒間やり直す（ドリル）
                      </button>
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Playbook Bucket Comparison */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-bold text-slate-900">
            局面別の癖診断（あなた vs AI 基準）
          </h3>
          <div className="inline-flex rounded-xl border border-slate-200 bg-slate-50 p-0.5">
            {CATEGORY_TABS.map((tab) => (
              <button
                key={tab.id}
                type="button"
                onClick={() => setBucketTab(tab.id)}
                className={`rounded-lg px-2.5 py-1 text-[11px] font-semibold transition ${
                  bucketTab === tab.id
                    ? "bg-white text-blue-700 shadow-2xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {tab.label}
              </button>
            ))}
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[600px] border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-slate-200 text-[11px] text-slate-500">
                <th className="py-2 pr-3 font-semibold">局面</th>
                <th className="py-2 px-3 font-semibold">あなたの主な行動</th>
                <th className="py-2 px-3 font-semibold">AI の推奨行動</th>
                <th className="py-2 pl-3 text-right font-semibold">一致率</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filteredBuckets.map((row) => (
                <tr key={row.bucket} className="hover:bg-slate-50/70">
                  <td className="py-2.5 pr-3 font-semibold text-slate-900">
                    {row.bucket}
                    <span className="ml-1.5 text-[10px] font-normal text-slate-400">
                      ({row.steps})
                    </span>
                  </td>
                  <td className="py-2.5 px-3 text-slate-700">
                    {row.humanTopActions
                      .slice(0, 2)
                      .map(
                        (a) =>
                          `${ACTION_LABELS_JA[a.name] ?? a.name} ${(a.prob * 100).toFixed(0)}%`
                      )
                      .join(" / ")}
                  </td>
                  <td className="py-2.5 px-3 text-blue-800">
                    {row.aiTopActions
                      .slice(0, 2)
                      .map(
                        (a) =>
                          `${ACTION_LABELS_JA[a.name] ?? a.name} ${(a.prob * 100).toFixed(0)}%`
                      )
                      .join(" / ")}
                  </td>
                  <td className="py-2.5 pl-3 text-right font-semibold">
                    <span
                      className={
                        row.agreementRate >= 0.45
                          ? "text-emerald-700"
                          : row.agreementRate >= 0.3
                            ? "text-amber-700"
                            : "text-rose-700"
                      }
                    >
                      {(row.agreementRate * 100).toFixed(0)}%
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Step 1: Browser PPO Model Runtime Check */}
      <section className="rounded-2xl border border-slate-200 bg-white p-5 shadow-2xs">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Cpu className="h-4 w-4 text-blue-600" />
            <h3 className="text-sm font-bold text-slate-900">
              ブラウザ内 AI モデル推論エンジン（Step 1 動作確認）
            </h3>
          </div>
          {manifest ? (
            <span className="rounded-full border border-emerald-200 bg-emerald-50 px-2.5 py-0.5 text-[11px] font-semibold text-emerald-700">
              {manifest.models.length} モデル検出済み
            </span>
          ) : (
            <span className="rounded-full border border-slate-200 bg-slate-100 px-2.5 py-0.5 text-[11px] font-semibold text-slate-600">
              未エクスポート
            </span>
          )}
        </div>

        {manifest ? (
          <div className="mt-3 space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              <select
                value={selectedModelId}
                onChange={(e) => {
                  setSelectedModelId(e.target.value);
                  setBenchResult(null);
                }}
                className="rounded-xl border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-800"
              >
                {manifest.models.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.champion} ({m.sim_version}, {m.size_kb} KB, obs={m.obs_dim})
                  </option>
                ))}
              </select>
              <button
                type="button"
                disabled={modelLoading}
                onClick={handleRunBrowserInference}
                className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
              >
                {modelLoading ? "読み込み中..." : "ブラウザ上で推論テストを実行"}
              </button>
            </div>

            {modelError && (
              <div className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
                {modelError}
              </div>
            )}

            {benchResult && (
              <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-3 text-xs text-slate-800">
                <div className="font-semibold text-emerald-900">
                  推論成功（{benchResult.latencyMs.toFixed(2)} ms / サーバー通信なし）
                </div>
                <div className="mt-1">
                  最有力行動:{" "}
                  <span className="font-bold">
                    {formatActionJa(benchResult.actionName)}
                  </span>{" "}
                  ({(benchResult.topActions[0]?.prob * 100).toFixed(1)}%) · Critic 評価値 V ={" "}
                  <span className="font-bold">{benchResult.value.toFixed(4)}</span>
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="mt-3 rounded-xl border border-slate-200 bg-slate-50 p-3 text-xs text-slate-600">
            <p>
              まだブラウザ用モデルが <code className="rounded bg-white px-1 py-0.5 text-slate-800">web/public/models/</code> に書き出されていません。ローカルで次のコマンドを実行すると、学習済みモデルがブラウザ内で直接推論できるようになります。
            </p>
            <pre className="mt-2 overflow-x-auto rounded-lg bg-slate-900 p-2.5 text-[11px] text-slate-100">
              cd research{"\n"}
              uv run python export_web_model.py --dir outputs/gce_v3_universal_rebal_r2
            </pre>
          </div>
        )}
      </section>
        </div>
      )}
    </div>
  );
}
