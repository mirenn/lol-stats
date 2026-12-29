import { useEffect, useMemo, useState } from "react";
import {
  ArrowLeft,
  ArrowLeftRight,
  Check,
  ChevronDown,
  ChevronUp,
  Link2,
  Search,
  ShieldAlert,
  Sparkles,
  Star,
  Swords,
  Users,
  X,
  Zap,
} from "lucide-react";
import type {
  AiChampionGuide,
  AssetsJson,
  ChampionDetailJson,
  CompBucket,
  MatchupStat,
  Role,
} from "../types/stats";
import {
  decodeMatchupBuild,
  rankMatchups,
  type MatchupBuildView,
  type VsSortMode,
} from "../utils/matchupBuilds";
import {
  ALL_ROLES,
  ROLE_JA_LABELS,
  ROLE_SHORT_LABELS,
  championIconUrl,
  itemIconUrl,
  matchesChampion,
  runeIconUrl,
  scoreChampionMatch,
  spellIconUrl,
  tierBadgeClass,
  winRateTextClass,
} from "../utils/search";

interface ChampionDetailProps {
  detail: ChampionDetailJson;
  assets: AssetsJson;
  region: string;
  activeRole: Role;
  initialCompBucket?: CompBucket | null;
  /** Lane opponent whose head-to-head build breakdown should be shown (lolalytics-style "vs"). */
  vsOpponentId?: number | null;
  onChangeVsOpponent: (opponentId: number | null) => void;
  onOpenChampion: (championId: number, role: Role, vsId: number | null) => void;
  pinned: boolean;
  onTogglePin: () => void;
  onChangeRole: (role: Role) => void;
  onBack: () => void;
  onSelectOpponent: (opponentId: number, role: Role) => void;
}

type CompFilterOption = "all" | CompBucket;

const INITIAL_MATCHUP_LIMIT = 10;

const COMP_FILTER_TABS: { key: CompFilterOption; label: string }[] = [
  { key: "all", label: "標準（全試合）" },
  { key: "heavy_ad", label: "対 AD偏重" },
  { key: "heavy_ap", label: "対 AP偏重" },
  { key: "tanky", label: "対 タンク2+" },
  { key: "assassin", label: "対 アサシン2+" },
];

export function ChampionDetail({
  detail,
  assets,
  region,
  activeRole,
  initialCompBucket = null,
  vsOpponentId = null,
  onChangeVsOpponent,
  onOpenChampion,
  pinned,
  onTogglePin,
  onChangeRole,
  onBack,
  onSelectOpponent,
}: ChampionDetailProps) {
  const [matchupQuery, setMatchupQuery] = useState("");
  const [vsPickerQuery, setVsPickerQuery] = useState("");
  const [vsPickerOpen, setVsPickerOpen] = useState(false);
  const [urlCopied, setUrlCopied] = useState(false);
  const [showAllHardCounters, setShowAllHardCounters] = useState(false);
  const [showAllEasyMatchups, setShowAllEasyMatchups] = useState(false);
  const [compFilter, setCompFilter] = useState<CompFilterOption>(
    initialCompBucket ?? "all"
  );
  const [vsSort, setVsSort] = useState<VsSortMode>("winrate");
  const champ = assets.champions[String(detail.championId)];
  const roleStats = detail.roles[activeRole] ?? detail.roles[detail.defaultRole];

  const availableRoles = useMemo(
    () =>
      ALL_ROLES.filter((r) => Boolean(detail.roles[r])).sort(
        (a, b) => (detail.roles[b]?.games ?? 0) - (detail.roles[a]?.games ?? 0)
      ),
    [detail]
  );

  const totalChampionGames = useMemo(
    () =>
      availableRoles.reduce((sum, r) => sum + (detail.roles[r]?.games ?? 0), 0),
    [availableRoles, detail]
  );

  useEffect(() => {
    setMatchupQuery("");
    setVsPickerQuery("");
    setVsPickerOpen(false);
    setShowAllHardCounters(false);
    setShowAllEasyMatchups(false);
    setCompFilter(initialCompBucket ?? "all");
  }, [detail.championId, activeRole, initialCompBucket]);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      const target = e.target as HTMLElement | null;
      if (e.key === "Escape" && target?.tagName !== "INPUT") {
        onBack();
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onBack]);

  const { filteredMatchups, hardCounters, easyMatchups, frequentMatchups, vsPickerMatches } =
    useMemo(() => {
      if (!roleStats) {
        return {
          filteredMatchups: [],
          hardCounters: [],
          easyMatchups: [],
          frequentMatchups: [],
          vsPickerMatches: [],
        };
      }
      const all = roleStats.matchups.filter((m) =>
        Boolean(assets.champions[String(m.opponentChampionId)])
      );
      const filtered = matchupQuery.trim()
        ? all.filter((m) => {
            const opp = assets.champions[String(m.opponentChampionId)];
            return opp ? matchesChampion(matchupQuery, opp.name, opp.key) : false;
          })
        : [];

      const { hardCounters: byWorst, easyMatchups: byBest } = rankMatchups(
        all,
        roleStats.games,
        roleStats.winRate
      );

      const withBuilds = all.filter((m) =>
        Boolean(roleStats.matchupBuilds?.[String(m.opponentChampionId)])
      );
      const frequentPool = withBuilds.length > 0 ? withBuilds : all;
      const frequent = [...frequentPool]
        .sort((a, b) => b.games - a.games || b.winRate - a.winRate)
        .slice(0, 6);

      const pickerTrimmed = vsPickerQuery.trim();
      const pickerHits = pickerTrimmed
        ? all
            .map((m) => {
              const opp = assets.champions[String(m.opponentChampionId)];
              const score = opp
                ? scoreChampionMatch(pickerTrimmed, opp.name, opp.key)
                : 0;
              return { m, score };
            })
            .filter((x) => x.score > 0)
            .sort((a, b) => b.score - a.score || b.m.games - a.m.games)
            .slice(0, 8)
            .map((x) => x.m)
        : frequent;

      return {
        filteredMatchups: filtered.sort((a, b) => b.games - a.games),
        hardCounters: byWorst,
        easyMatchups: byBest,
        frequentMatchups: frequent,
        vsPickerMatches: pickerHits,
      };
    }, [roleStats, assets.champions, matchupQuery, vsPickerQuery]);

  const vsChamp = vsOpponentId ? assets.champions[String(vsOpponentId)] : undefined;
  const vsRaw =
    vsOpponentId && roleStats ? roleStats.matchupBuilds?.[String(vsOpponentId)] : undefined;
  const vsView = useMemo(
    () => (vsRaw ? decodeMatchupBuild(vsRaw, vsSort) : null),
    [vsRaw, vsSort]
  );
  const vsMatchupStat =
    vsOpponentId && roleStats
      ? roleStats.matchups.find((m) => m.opponentChampionId === vsOpponentId)
      : undefined;
  const vsAiCounterTip =
    vsOpponentId && roleStats?.aiGuide?.counterTips
      ? roleStats.aiGuide.counterTips.find((t) => t.opponentId === vsOpponentId)?.tip ?? null
      : null;

  function handleCopyShareUrl() {
    const url = window.location.href;
    if (navigator.clipboard?.writeText) {
      void navigator.clipboard.writeText(url).then(() => {
        setUrlCopied(true);
        window.setTimeout(() => setUrlCopied(false), 2000);
      });
    }
  }

  function handleSelectVsOpponent(opponentId: number | null, scrollToTop = false) {
    onChangeVsOpponent(opponentId);
    setVsPickerQuery("");
    setVsPickerOpen(false);
    if (scrollToTop) {
      window.scrollTo({ top: 0, behavior: "smooth" });
    }
  }

  if (!champ || !roleStats) {
    return null;
  }

  const isVsMode = Boolean(vsView);
  const activeCompData =
    isVsMode || compFilter === "all" ? null : roleStats.vsCompBuilds?.[compFilter] ?? null;
  const displayedRunes = vsView ? vsView.runes : roleStats.runes;
  const displayedSpells = vsView ? vsView.spells : roleStats.spells;
  const displayedCores = vsView ? vsView.coreBuilds : roleStats.coreBuilds;
  const displayedBoots = vsView
    ? vsView.boots
    : compFilter === "all"
      ? roleStats.boots
      : activeCompData?.boots ?? [];
  const displayedItems = vsView
    ? vsView.items
    : compFilter === "all"
      ? roleStats.items
      : activeCompData?.items ?? [];
  const showGames = isVsMode || compFilter !== "all";
  const partnerRole: Role = activeRole === "BOTTOM" ? "UTILITY" : "BOTTOM";
  const partnerList =
    (activeRole === "BOTTOM" || activeRole === "UTILITY") && roleStats.synergies
      ? roleStats.synergies
      : [];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button
          type="button"
          onClick={onBack}
          className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 shadow-2xs transition hover:bg-slate-50 hover:text-slate-900"
        >
          <ArrowLeft className="h-4 w-4" />
          一覧に戻る
          <span className="ml-1 rounded bg-slate-100 px-1 text-[10px] text-slate-500">
            Esc
          </span>
        </button>

        <div className="flex flex-wrap items-center gap-1.5">
          {availableRoles.map((role) => {
            const rStats = detail.roles[role];
            if (!rStats) return null;
            const share =
              totalChampionGames > 0
                ? Math.round((rStats.games / totalChampionGames) * 100)
                : 0;
            const isActive = role === activeRole;
            return (
              <button
                key={role}
                type="button"
                onClick={() => onChangeRole(role)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  isActive
                    ? "bg-blue-600 text-white shadow-xs"
                    : "border border-slate-200 bg-white text-slate-600 hover:border-slate-300 hover:bg-slate-50"
                }`}
              >
                {ROLE_SHORT_LABELS[role]}{" "}
                <span className={isActive ? "text-blue-100" : "text-slate-400"}>
                  {share}%
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {/* Champion Header & KPIs */}
      <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs sm:p-5">
        <div className="flex flex-col justify-between gap-4 md:flex-row md:items-center">
          <div className="flex items-center gap-4">
            <img
              src={championIconUrl(assets.version, champ.image)}
              alt={champ.name}
              className="h-16 w-16 rounded-xl object-cover ring-1 ring-slate-200"
            />
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="text-2xl font-bold tracking-tight text-slate-900">
                  {champ.name}
                </h1>
                <span
                  className={`rounded border px-2 py-0.5 text-xs font-bold ${tierBadgeClass(
                    roleStats.tier
                  )}`}
                  title={
                    roleStats.tier === "?"
                      ? "サンプル不足（ピック率0.5%未満）のためティア対象外"
                      : undefined
                  }
                >
                  Tier {roleStats.tier}
                </span>
                <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
                  {ROLE_JA_LABELS[activeRole]}
                </span>
                <button
                  type="button"
                  onClick={onTogglePin}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs font-medium text-slate-700 transition hover:border-blue-300 hover:bg-blue-50/40"
                >
                  <Star
                    className={`h-3.5 w-3.5 ${
                      pinned ? "fill-amber-400 text-amber-400" : "text-slate-400"
                    }`}
                  />
                  {pinned ? "ピン済" : "ピン留め"}
                </button>
                <button
                  type="button"
                  onClick={handleCopyShareUrl}
                  title="現在のビルドURLをクリップボードにコピー"
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 px-2 py-0.5 text-xs font-medium text-slate-700 transition hover:border-blue-300 hover:bg-blue-50/40"
                >
                  {urlCopied ? (
                    <>
                      <Check className="h-3.5 w-3.5 text-emerald-600" />
                      <span className="text-emerald-700">コピー済</span>
                    </>
                  ) : (
                    <>
                      <Link2 className="h-3.5 w-3.5 text-slate-400" />
                      共有
                    </>
                  )}
                </button>
              </div>
              <p className="mt-0.5 text-xs text-slate-500">
                {champ.title} · Patch {detail.patch} · {detail.region ?? region} Emerald+
              </p>
            </div>
          </div>

          <div className="grid grid-cols-3 gap-2.5 sm:grid-cols-5">
            <KpiBox
              label="勝率"
              value={`${roleStats.winRate.toFixed(2)}%`}
              valueClass={winRateTextClass(roleStats.winRate)}
            />
            <KpiBox label="ピック率" value={`${roleStats.pickRate.toFixed(2)}%`} />
            <KpiBox label="BAN率" value={`${detail.banRate.toFixed(2)}%`} />
            <KpiBox
              label="平均 KDA"
              value={`${roleStats.kda.kills.toFixed(1)}/${roleStats.kda.deaths.toFixed(
                1
              )}/${roleStats.kda.assists.toFixed(1)}`}
            />
            <KpiBox label="試合数" value={roleStats.games.toLocaleString()} />
          </div>
        </div>
      </section>

      {/* Quick Top-of-Page VS Opponent Picker */}
      {roleStats.matchups.length > 0 && (
        <section className="rounded-2xl border border-slate-200 bg-white px-4 py-3 shadow-xs">
          <div className="flex flex-col gap-2.5 lg:flex-row lg:items-center lg:justify-between">
            <div className="relative w-full lg:w-72">
              <Swords className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-violet-500" />
              <input
                type="text"
                value={vsPickerQuery}
                onFocus={() => setVsPickerOpen(true)}
                onBlur={() => setVsPickerOpen(false)}
                onChange={(e) => {
                  setVsPickerQuery(e.target.value);
                  setVsPickerOpen(true);
                }}
                onKeyDown={(e) => {
                  if (e.key === "Escape") {
                    setVsPickerQuery("");
                    setVsPickerOpen(false);
                    (e.target as HTMLInputElement).blur();
                  } else if (e.key === "Enter" && vsPickerMatches.length > 0) {
                    e.preventDefault();
                    handleSelectVsOpponent(vsPickerMatches[0].opponentChampionId);
                    (e.target as HTMLInputElement).blur();
                  }
                }}
                placeholder={
                  vsChamp
                    ? `vs ${vsChamp.name}（別の対面を検索...）`
                    : "対面ビルドを絞り込む（例: だりうす / aatrox）"
                }
                className="w-full rounded-lg border border-slate-300 bg-slate-50 py-1.5 pr-7 pl-8 text-xs text-slate-900 placeholder-slate-400 outline-none focus:border-violet-500 focus:bg-white"
              />
              {vsPickerQuery && (
                <button
                  type="button"
                  aria-label="検索をクリア"
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => setVsPickerQuery("")}
                  className="absolute top-1/2 right-2 -translate-y-1/2 rounded p-0.5 text-slate-400 hover:text-slate-700"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              )}

              {vsPickerOpen && (
                <div className="absolute z-20 mt-1.5 w-full overflow-hidden rounded-xl border border-slate-200 bg-white shadow-lg">
                  <div className="border-b border-slate-100 bg-slate-50 px-2.5 py-1 text-[10px] font-semibold text-slate-500">
                    {vsPickerQuery.trim() ? "一致する対面候補（Enterで選択）" : "対戦数の多い対面"}
                  </div>
                  {vsPickerMatches.length === 0 ? (
                    <div className="px-3 py-3 text-center text-xs text-slate-500">
                      一致する対面データがありません
                    </div>
                  ) : (
                    <div className="max-h-64 divide-y divide-slate-100 overflow-y-auto">
                      {vsPickerMatches.map((m) => {
                        const opp = assets.champions[String(m.opponentChampionId)];
                        if (!opp) return null;
                        const hasBuild = Boolean(
                          roleStats.matchupBuilds?.[String(m.opponentChampionId)]
                        );
                        const isSelected = vsOpponentId === m.opponentChampionId;
                        return (
                          <button
                            key={m.opponentChampionId}
                            type="button"
                            onMouseDown={(e) => e.preventDefault()}
                            onClick={() => handleSelectVsOpponent(m.opponentChampionId)}
                            className={`flex w-full items-center justify-between px-2.5 py-1.5 text-left text-xs transition hover:bg-violet-50 ${
                              isSelected ? "bg-violet-50/80" : ""
                            }`}
                          >
                            <div className="flex min-w-0 items-center gap-2">
                              <img
                                src={championIconUrl(assets.version, opp.image)}
                                alt={opp.name}
                                className="h-6 w-6 shrink-0 rounded object-cover ring-1 ring-slate-200"
                              />
                              <span className="truncate font-semibold text-slate-800">
                                vs {opp.name}
                              </span>
                              {hasBuild && (
                                <span className="shrink-0 rounded bg-violet-100 px-1 py-0.5 text-[9px] font-bold text-violet-700">
                                  ビルド有
                                </span>
                              )}
                            </div>
                            <div className="shrink-0 text-right tabular-nums">
                              <span className={`font-semibold ${winRateTextClass(m.winRate)}`}>
                                {m.winRate.toFixed(1)}%
                              </span>
                              <span className="ml-1.5 text-[10px] text-slate-400">
                                {m.games}戦
                              </span>
                            </div>
                          </button>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-1.5">
              <span className="text-[11px] font-medium text-slate-400">よく当たる対面:</span>
              {frequentMatchups.map((m) => {
                const opp = assets.champions[String(m.opponentChampionId)];
                if (!opp) return null;
                const active = vsOpponentId === m.opponentChampionId;
                return (
                  <button
                    key={m.opponentChampionId}
                    type="button"
                    onClick={() =>
                      handleSelectVsOpponent(active ? null : m.opponentChampionId)
                    }
                    title={`vs ${opp.name} (${m.winRate.toFixed(1)}% / ${m.games}試合)`}
                    className={`inline-flex items-center gap-1.5 rounded-lg border px-2 py-1 text-[11px] font-semibold transition ${
                      active
                        ? "border-violet-400 bg-violet-600 text-white shadow-2xs"
                        : "border-slate-200 bg-slate-50 text-slate-700 hover:border-violet-300 hover:bg-violet-50 hover:text-violet-800"
                    }`}
                  >
                    <img
                      src={championIconUrl(assets.version, opp.image)}
                      alt={opp.name}
                      className="h-4 w-4 rounded object-cover"
                    />
                    <span>{opp.name}</span>
                    <span
                      className={`text-[10px] tabular-nums ${
                        active ? "text-violet-100" : "text-slate-400"
                      }`}
                    >
                      {m.winRate.toFixed(0)}%
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        </section>
      )}

      {vsOpponentId && (
        <VsMatchupBanner
          assets={assets}
          champName={champ.name}
          champImage={champ.image}
          opponentId={vsOpponentId}
          opponentName={vsChamp?.name ?? `#${vsOpponentId}`}
          opponentImage={vsChamp?.image}
          view={vsView}
          fallbackStat={vsMatchupStat}
          aiCounterTip={vsAiCounterTip}
          sortMode={vsSort}
          onChangeSort={setVsSort}
          onSwap={() => onOpenChampion(vsOpponentId, activeRole, detail.championId)}
          onClear={() => handleSelectVsOpponent(null)}
        />
      )}

      {roleStats.aiGuide && (
        <AiGuideCard
          guide={roleStats.aiGuide}
          assets={assets}
          activeRole={activeRole}
          onSelectOpponent={onSelectOpponent}
        />
      )}

      <div className="grid gap-5 lg:grid-cols-12">
        {/* Left column: Runes, Spells, Boots, 2-Core Builds */}
        <div className="space-y-5 lg:col-span-6">
          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
            <h2 className="mb-3 text-sm font-bold text-slate-900">
              ルーン構成（キーストーン + パス）
              {isVsMode && <VsHeadingTag name={vsChamp?.name} />}
            </h2>
            <div className="space-y-2">
              {displayedRunes.slice(0, 4).map((r, idx) => {
                const keystone = assets.runes[String(r.keystoneId)];
                const primary = assets.runeTrees[String(r.primaryStyleId)];
                const sub = assets.runeTrees[String(r.subStyleId)];
                return (
                  <div
                    key={`${r.keystoneId}-${r.primaryStyleId}-${r.subStyleId}`}
                    className={`flex items-center justify-between rounded-xl border px-3 py-2 ${
                      idx === 0
                        ? "border-blue-200 bg-blue-50/50"
                        : "border-slate-200/80 bg-slate-50/50"
                    }`}
                  >
                    <div className="flex items-center gap-2.5">
                      {keystone ? (
                        <img
                          src={runeIconUrl(keystone.icon)}
                          alt={keystone.name}
                          className="h-8 w-8 rounded-full bg-slate-800 p-0.5 ring-1 ring-slate-300"
                        />
                      ) : (
                        <div className="h-8 w-8 rounded-full bg-slate-200" />
                      )}
                      {sub && (
                        <img
                          src={runeIconUrl(sub.icon)}
                          alt={sub.name}
                          className="h-5 w-5 rounded-full bg-slate-800 p-0.5 ring-1 ring-slate-300"
                        />
                      )}
                      <div>
                        <div className="text-xs font-semibold text-slate-900">
                          {keystone?.name ?? `Rune ${r.keystoneId}`}
                        </div>
                        <div className="text-[11px] text-slate-500">
                          {primary?.name ?? ""} / {sub?.name ?? ""}
                        </div>
                      </div>
                    </div>
                    <StatRatePair winRate={r.winRate} pickRate={r.pickRate} games={r.games} />
                  </div>
                );
              })}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
            <h2 className="mb-3 text-sm font-bold text-slate-900">
              サモナースペル
              {isVsMode && <VsHeadingTag name={vsChamp?.name} />}
            </h2>
            <div className="grid gap-2 sm:grid-cols-2">
              {displayedSpells.slice(0, 4).map((sp, idx) => {
                const s1 = assets.spells[String(sp.spellIds[0])];
                const s2 = assets.spells[String(sp.spellIds[1])];
                return (
                  <div
                    key={sp.spellIds.join("-")}
                    className={`flex items-center justify-between rounded-xl border px-3 py-2 ${
                      idx === 0
                        ? "border-blue-200 bg-blue-50/50"
                        : "border-slate-200/80 bg-slate-50/50"
                    }`}
                  >
                    <div className="flex items-center gap-1.5">
                      {s1 && (
                        <img
                          src={spellIconUrl(assets.version, s1.image)}
                          alt={s1.name}
                          title={s1.name}
                          className="h-7 w-7 rounded-md ring-1 ring-slate-200"
                        />
                      )}
                      {s2 && (
                        <img
                          src={spellIconUrl(assets.version, s2.image)}
                          alt={s2.name}
                          title={s2.name}
                          className="h-7 w-7 rounded-md ring-1 ring-slate-200"
                        />
                      )}
                      <span className="ml-1 text-xs font-medium text-slate-700">
                        {s1?.name ?? ""} + {s2?.name ?? ""}
                      </span>
                    </div>
                    <StatRatePair
                      winRate={sp.winRate}
                      pickRate={sp.pickRate}
                      games={isVsMode ? sp.games : undefined}
                    />
                  </div>
                );
              })}
            </div>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-slate-900">
                ブーツ & 2コアビルド（完成品組み合わせ）
                {isVsMode && <VsHeadingTag name={vsChamp?.name} />}
              </h2>
              {!isVsMode && compFilter !== "all" && activeCompData && (
                <span className="rounded-md bg-blue-50 px-2 py-0.5 text-[11px] font-semibold text-blue-700 ring-1 ring-blue-200">
                  {COMP_FILTER_TABS.find((t) => t.key === compFilter)?.label}:{" "}
                  {activeCompData.games}試合 · 勝率 {activeCompData.winRate.toFixed(1)}%
                </span>
              )}
            </div>

            {!isVsMode && (
            <div className="mb-3 flex flex-wrap gap-1">
              {COMP_FILTER_TABS.map((tab) => {
                const active = compFilter === tab.key;
                const count =
                  tab.key === "all"
                    ? roleStats.games
                    : roleStats.vsCompBuilds?.[tab.key]?.games ?? 0;
                return (
                  <button
                    key={tab.key}
                    type="button"
                    onClick={() => setCompFilter(tab.key)}
                    className={`rounded-lg px-2 py-1 text-[11px] font-semibold transition ${
                      active
                        ? "bg-blue-600 text-white"
                        : "border border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100"
                    }`}
                  >
                    {tab.label}
                    {tab.key !== "all" && (
                      <span className={active ? "ml-1 text-blue-100" : "ml-1 text-slate-400"}>
                        ({count})
                      </span>
                    )}
                  </button>
                );
              })}
            </div>
            )}

            {displayedBoots.length > 0 ? (
              <div className="mb-4 grid gap-2 sm:grid-cols-2">
                {displayedBoots.slice(0, 4).map((boot) => {
                  const item = assets.items[String(boot.itemId)];
                  return (
                    <div
                      key={boot.itemId}
                      className="flex items-center justify-between rounded-xl border border-slate-200/80 bg-slate-50/50 px-3 py-2"
                    >
                      <div className="flex items-center gap-2">
                        <img
                          src={itemIconUrl(assets.version, boot.itemId)}
                          alt={item?.name ?? ""}
                          className="h-7 w-7 rounded-md ring-1 ring-slate-200"
                        />
                        <span className="text-xs font-medium text-slate-800">
                          {item?.name ?? `Item ${boot.itemId}`}
                        </span>
                      </div>
                      <StatRatePair
                        winRate={boot.winRate}
                        pickRate={boot.pickRate}
                        games={isVsMode ? boot.games : undefined}
                      />
                    </div>
                  );
                })}
              </div>
            ) : (
              compFilter !== "all" && (
                <p className="mb-4 rounded-xl border border-slate-200/80 bg-slate-50/60 px-3 py-2 text-xs text-slate-500">
                  この構成タイプのブーツデータはまだありません。
                </p>
              )
            )}

            <div className="space-y-2">
              {displayedCores.slice(0, 5).map((core, idx) => {
                const i1 = assets.items[String(core.itemIds[0])];
                const i2 = assets.items[String(core.itemIds[1])];
                return (
                  <div
                    key={core.itemIds.join("-")}
                    className={`flex items-center justify-between rounded-xl border px-3 py-2 ${
                      idx === 0
                        ? "border-blue-200 bg-blue-50/50"
                        : "border-slate-200/80 bg-slate-50/50"
                    }`}
                  >
                    <div className="flex items-center gap-2">
                      <img
                        src={itemIconUrl(assets.version, core.itemIds[0])}
                        alt={i1?.name ?? ""}
                        className="h-8 w-8 rounded-md ring-1 ring-slate-200"
                      />
                      <span className="text-slate-400">+</span>
                      <img
                        src={itemIconUrl(assets.version, core.itemIds[1])}
                        alt={i2?.name ?? ""}
                        className="h-8 w-8 rounded-md ring-1 ring-slate-200"
                      />
                      <div className="ml-1 text-xs">
                        <div className="font-medium text-slate-900">
                          {i1?.name ?? core.itemIds[0]}
                        </div>
                        <div className="text-slate-500">{i2?.name ?? core.itemIds[1]}</div>
                      </div>
                    </div>
                    <StatRatePair
                      winRate={core.winRate}
                      pickRate={core.pickRate}
                      games={core.games}
                    />
                  </div>
                );
              })}
            </div>
          </div>
        </div>

        {/* Right column: Individual Items, Bot Duo Partners & Matchups */}
        <div className="space-y-5 lg:col-span-6">
          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-slate-900">
                主要完成アイテム（
                {isVsMode
                  ? `vs ${vsChamp?.name ?? ""}・${vsSort === "winrate" ? "勝率順" : "採用率順"}`
                  : compFilter === "all"
                    ? "採用率順"
                    : COMP_FILTER_TABS.find((t) => t.key === compFilter)?.label}
                ）
              </h2>
            </div>
            {displayedItems.length > 0 ? (
              <div className="grid gap-2 sm:grid-cols-2">
                {displayedItems.slice(0, 10).map((it) => {
                  const item = assets.items[String(it.itemId)];
                  return (
                    <div
                      key={it.itemId}
                      className="flex items-center justify-between rounded-xl border border-slate-200/80 bg-slate-50/50 px-3 py-2"
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        <img
                          src={itemIconUrl(assets.version, it.itemId)}
                          alt={item?.name ?? ""}
                          className="h-7 w-7 shrink-0 rounded-md ring-1 ring-slate-200"
                        />
                        <span className="truncate text-xs font-medium text-slate-800">
                          {item?.name ?? `Item ${it.itemId}`}
                        </span>
                      </div>
                      <StatRatePair
                        winRate={it.winRate}
                        pickRate={it.pickRate}
                        games={showGames ? it.games : undefined}
                      />
                    </div>
                  );
                })}
              </div>
            ) : (
              <p className="rounded-xl border border-slate-200/80 bg-slate-50/60 px-3 py-4 text-center text-xs text-slate-500">
                この{isVsMode ? "対面" : "相手構成タイプ"}の試合データはまだ蓄積中です（「標準」タブで通常ビルドを確認できます）。
              </p>
            )}
          </div>

          {partnerList.length > 0 && (
            <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
              <h2 className="mb-3 flex items-center gap-1.5 text-sm font-bold text-slate-900">
                <Users className="h-4 w-4 text-blue-600" />
                相性の良いボットパートナー（{ROLE_SHORT_LABELS[partnerRole]}）
              </h2>
              <div className="grid gap-2 sm:grid-cols-2">
                {partnerList.slice(0, 6).map((partner) => {
                  const pChamp = assets.champions[String(partner.partnerId)];
                  if (!pChamp) return null;
                  return (
                    <button
                      key={partner.partnerId}
                      type="button"
                      onClick={() => onOpenChampion(partner.partnerId, partnerRole, null)}
                      className="flex items-center justify-between rounded-xl border border-slate-200/80 bg-slate-50/50 px-2.5 py-2 text-left transition hover:border-blue-300 hover:bg-blue-50/40"
                    >
                      <div className="flex min-w-0 items-center gap-2">
                        <img
                          src={championIconUrl(assets.version, pChamp.image)}
                          alt={pChamp.name}
                          className="h-7 w-7 shrink-0 rounded-md object-cover ring-1 ring-slate-200"
                        />
                        <div className="min-w-0">
                          <div className="truncate text-xs font-semibold text-slate-800">
                            {pChamp.name}
                          </div>
                          <div className="text-[10px] text-slate-500">
                            {partner.games}試合 · シナジー{" "}
                            <span
                              className={
                                partner.synergyDelta >= 0
                                  ? "font-semibold text-emerald-600"
                                  : "font-semibold text-rose-600"
                              }
                            >
                              {partner.synergyDelta >= 0 ? "+" : ""}
                              {partner.synergyDelta.toFixed(1)}%
                            </span>
                          </div>
                        </div>
                      </div>
                      <div className={`shrink-0 text-xs tabular-nums ${winRateTextClass(partner.winRate)}`}>
                        {partner.winRate.toFixed(1)}%
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-xs">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-slate-900">
                対面相性（{ROLE_SHORT_LABELS[activeRole]}）
              </h2>
              <div className="relative w-full sm:w-52">
                <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
                <input
                  type="text"
                  value={matchupQuery}
                  onChange={(e) => setMatchupQuery(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Escape") {
                      setMatchupQuery("");
                      (e.target as HTMLInputElement).blur();
                    }
                  }}
                  placeholder="対面チャンプを検索..."
                  className="w-full rounded-lg border border-slate-300 bg-slate-50 py-1.5 pr-2.5 pl-8 text-xs text-slate-900 placeholder-slate-400 outline-none focus:border-blue-500 focus:bg-white"
                />
              </div>
            </div>

            {matchupQuery.trim() ? (
              <div className="space-y-1.5">
                {filteredMatchups.length === 0 ? (
                  <p className="py-4 text-center text-xs text-slate-500">
                    一致する対面データがありません。
                  </p>
                ) : (
                  filteredMatchups.slice(0, 30).map((m) => (
                    <MatchupRow
                      key={m.opponentChampionId}
                      opponentId={m.opponentChampionId}
                      winRate={m.winRate}
                      games={m.games}
                      assets={assets}
                      onClick={() => onSelectOpponent(m.opponentChampionId, activeRole)}
                      onShowOwnBuild={() => handleSelectVsOpponent(m.opponentChampionId, true)}
                      ownBuildActive={vsOpponentId === m.opponentChampionId}
                    />
                  ))
                )}
              </div>
            ) : (
              <div className="grid gap-4 sm:grid-cols-2">
                <div>
                  <div className="mb-2 flex items-center justify-between gap-1.5 text-xs font-semibold text-rose-600">
                    <span className="flex items-center gap-1.5">
                      <ShieldAlert className="h-3.5 w-3.5" />
                      要注意カウンター（不利対面）
                    </span>
                    {hardCounters.length > 0 && (
                      <span className="text-[11px] font-medium text-slate-400 tabular-nums">
                        {hardCounters.length}体
                      </span>
                    )}
                  </div>
                  <div className="space-y-1.5">
                    {hardCounters.length === 0 ? (
                      <p className="rounded-xl border border-slate-200/80 bg-slate-50/50 px-2.5 py-3 text-center text-[11px] text-slate-500">
                        不利対面のデータはまだありません。
                      </p>
                    ) : (
                      <>
                        {(showAllHardCounters
                          ? hardCounters
                          : hardCounters.slice(0, INITIAL_MATCHUP_LIMIT)
                        ).map((m) => (
                          <MatchupRow
                            key={m.opponentChampionId}
                            opponentId={m.opponentChampionId}
                            winRate={m.winRate}
                            games={m.games}
                            assets={assets}
                            onClick={() => onSelectOpponent(m.opponentChampionId, activeRole)}
                            onShowOwnBuild={() => handleSelectVsOpponent(m.opponentChampionId, true)}
                            ownBuildActive={vsOpponentId === m.opponentChampionId}
                          />
                        ))}
                        {hardCounters.length > INITIAL_MATCHUP_LIMIT && (
                          <button
                            type="button"
                            onClick={() => setShowAllHardCounters((prev) => !prev)}
                            className="flex w-full items-center justify-center gap-1 rounded-xl border border-slate-200 bg-slate-50/80 px-2.5 py-2 text-xs font-medium text-slate-600 transition hover:border-slate-300 hover:bg-slate-100 hover:text-slate-900"
                          >
                            {showAllHardCounters ? (
                              <>
                                <ChevronUp className="h-3.5 w-3.5" />
                                折りたたむ
                              </>
                            ) : (
                              <>
                                <ChevronDown className="h-3.5 w-3.5" />
                                もっと見る（残り{hardCounters.length - INITIAL_MATCHUP_LIMIT}体）
                              </>
                            )}
                          </button>
                        )}
                      </>
                    )}
                  </div>
                </div>

                <div>
                  <div className="mb-2 flex items-center justify-between gap-1.5 text-xs font-semibold text-blue-600">
                    <span className="flex items-center gap-1.5">
                      <Swords className="h-3.5 w-3.5" />
                      有利対面
                    </span>
                    {easyMatchups.length > 0 && (
                      <span className="text-[11px] font-medium text-slate-400 tabular-nums">
                        {easyMatchups.length}体
                      </span>
                    )}
                  </div>
                  <div className="space-y-1.5">
                    {easyMatchups.length === 0 ? (
                      <p className="rounded-xl border border-slate-200/80 bg-slate-50/50 px-2.5 py-3 text-center text-[11px] text-slate-500">
                        有利対面のデータはまだありません。
                      </p>
                    ) : (
                      <>
                        {(showAllEasyMatchups
                          ? easyMatchups
                          : easyMatchups.slice(0, INITIAL_MATCHUP_LIMIT)
                        ).map((m) => (
                          <MatchupRow
                            key={m.opponentChampionId}
                            opponentId={m.opponentChampionId}
                            winRate={m.winRate}
                            games={m.games}
                            assets={assets}
                            onClick={() => onSelectOpponent(m.opponentChampionId, activeRole)}
                            onShowOwnBuild={() => handleSelectVsOpponent(m.opponentChampionId, true)}
                            ownBuildActive={vsOpponentId === m.opponentChampionId}
                          />
                        ))}
                        {easyMatchups.length > INITIAL_MATCHUP_LIMIT && (
                          <button
                            type="button"
                            onClick={() => setShowAllEasyMatchups((prev) => !prev)}
                            className="flex w-full items-center justify-center gap-1 rounded-xl border border-slate-200 bg-slate-50/80 px-2.5 py-2 text-xs font-medium text-slate-600 transition hover:border-slate-300 hover:bg-slate-100 hover:text-slate-900"
                          >
                            {showAllEasyMatchups ? (
                              <>
                                <ChevronUp className="h-3.5 w-3.5" />
                                折りたたむ
                              </>
                            ) : (
                              <>
                                <ChevronDown className="h-3.5 w-3.5" />
                                もっと見る（残り{easyMatchups.length - INITIAL_MATCHUP_LIMIT}体）
                              </>
                            )}
                          </button>
                        )}
                      </>
                    )}
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

function AiGuideCard({
  guide,
  assets,
  activeRole,
  onSelectOpponent,
}: {
  guide: AiChampionGuide;
  assets: AssetsJson;
  activeRole: Role;
  onSelectOpponent: (opponentId: number, role: Role) => void;
}) {
  const [expanded, setExpanded] = useState(true);

  return (
    <section className="rounded-2xl border border-indigo-200/80 bg-gradient-to-br from-indigo-50/60 via-white to-blue-50/40 p-4 shadow-xs sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1 rounded-full bg-indigo-600 px-2.5 py-0.5 text-[11px] font-bold text-white shadow-2xs">
              <Sparkles className="h-3 w-3" />
              AI 攻略メモ
            </span>
            <span className="rounded-md bg-white/80 px-2 py-0.5 text-[11px] font-medium text-slate-500 ring-1 ring-slate-200/80">
              Patch {guide.patch} · {guide.sampleGames.toLocaleString()}試合ベース ·{" "}
              {guide.model}
            </span>
          </div>
          <p className="mt-1.5 text-sm font-bold text-slate-900">{guide.headline}</p>
        </div>

        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2.5 py-1 text-[11px] font-medium text-slate-600 transition hover:bg-slate-50 hover:text-slate-900"
          aria-expanded={expanded}
        >
          {expanded ? (
            <>
              閉じる
              <ChevronUp className="h-3.5 w-3.5" />
            </>
          ) : (
            <>
              詳細を見る
              <ChevronDown className="h-3.5 w-3.5" />
            </>
          )}
        </button>
      </div>

      {expanded && (
        <div className="mt-3 space-y-3">
          {guide.powerSpikes.length > 0 && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-indigo-700">
                <Zap className="h-3.5 w-3.5" />
                パワースパイク:
              </span>
              {guide.powerSpikes.map((spike) => (
                <span
                  key={spike}
                  className="rounded-lg border border-indigo-200/80 bg-white px-2.5 py-0.5 text-xs font-semibold text-indigo-900"
                >
                  {spike}
                </span>
              ))}
            </div>
          )}

          <div className="grid gap-3 md:grid-cols-2">
            {guide.laningPlan.length > 0 && (
              <div className="rounded-xl border border-slate-200/80 bg-white/90 p-3">
                <h3 className="mb-1.5 text-xs font-bold text-slate-800">
                  序盤・レーン戦
                </h3>
                <ul className="space-y-1 text-xs leading-relaxed text-slate-700">
                  {guide.laningPlan.map((point) => (
                    <li key={point} className="flex items-start gap-1.5">
                      <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-blue-500" />
                      <span>{point}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {guide.teamfightPlan.length > 0 && (
              <div className="rounded-xl border border-slate-200/80 bg-white/90 p-3">
                <h3 className="mb-1.5 text-xs font-bold text-slate-800">
                  中終盤・集団戦の勝ち筋
                </h3>
                <ul className="space-y-1 text-xs leading-relaxed text-slate-700">
                  {guide.teamfightPlan.map((point) => (
                    <li key={point} className="flex items-start gap-1.5">
                      <span className="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-indigo-500" />
                      <span>{point}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          {guide.buildTips && (
            <div className="rounded-xl border border-blue-200/70 bg-blue-50/50 px-3 py-2 text-xs leading-relaxed text-slate-700">
              <span className="mr-1.5 font-bold text-blue-800">ビルドの意図:</span>
              {guide.buildTips}
            </div>
          )}

          {guide.counterTips.length > 0 && (
            <div>
              <div className="mb-1.5 flex items-center gap-1 text-[11px] font-bold text-rose-700">
                <ShieldAlert className="h-3.5 w-3.5" />
                要注意カウンター対策（統計上の不利対面）
              </div>
              <div className="grid gap-2 sm:grid-cols-3">
                {guide.counterTips.map((ct) => {
                  const opp = assets.champions[String(ct.opponentId)];
                  return (
                    <button
                      key={ct.opponentId}
                      type="button"
                      onClick={() => onSelectOpponent(ct.opponentId, activeRole)}
                      className="flex items-start gap-2 rounded-xl border border-rose-200/70 bg-white/90 p-2.5 text-left transition hover:border-rose-300 hover:bg-rose-50/40"
                    >
                      {opp && (
                        <img
                          src={championIconUrl(assets.version, opp.image)}
                          alt={opp.name}
                          className="h-7 w-7 shrink-0 rounded-md object-cover ring-1 ring-slate-200"
                        />
                      )}
                      <div className="min-w-0">
                        <div className="text-xs font-bold text-slate-900">
                          vs {opp?.name ?? ct.opponentName}
                        </div>
                        <p className="mt-0.5 text-[11px] leading-snug text-slate-600">
                          {ct.tip}
                        </p>
                      </div>
                    </button>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function VsHeadingTag({ name }: { name?: string }) {
  return (
    <span className="ml-2 rounded-md bg-violet-50 px-1.5 py-0.5 align-middle text-[11px] font-semibold text-violet-700 ring-1 ring-violet-200">
      vs {name ?? ""}
    </span>
  );
}

function VsMatchupBanner({
  assets,
  champName,
  champImage,
  opponentName,
  opponentImage,
  view,
  fallbackStat,
  aiCounterTip,
  sortMode,
  onChangeSort,
  onSwap,
  onClear,
}: {
  assets: AssetsJson;
  champName: string;
  champImage: string;
  opponentId: number;
  opponentName: string;
  opponentImage?: string;
  view: MatchupBuildView | null;
  fallbackStat?: MatchupStat;
  aiCounterTip?: string | null;
  sortMode: VsSortMode;
  onChangeSort: (mode: VsSortMode) => void;
  onSwap: () => void;
  onClear: () => void;
}) {
  const games = view?.games ?? fallbackStat?.games ?? 0;
  const winRate = view?.winRate ?? fallbackStat?.winRate ?? null;
  return (
    <section className="rounded-2xl border border-violet-200 bg-violet-50/40 p-3 shadow-xs sm:p-4">
      <div className="flex flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div className="flex items-center gap-3">
          <img
            src={championIconUrl(assets.version, champImage)}
            alt={champName}
            className="h-10 w-10 rounded-lg object-cover ring-1 ring-slate-200"
          />
          <span className="text-xs font-bold text-violet-600">VS</span>
          {opponentImage ? (
            <img
              src={championIconUrl(assets.version, opponentImage)}
              alt={opponentName}
              className="h-10 w-10 rounded-lg object-cover ring-1 ring-slate-200"
            />
          ) : (
            <div className="h-10 w-10 rounded-lg bg-slate-200" />
          )}
          <div>
            <div className="text-sm font-bold text-slate-900">
              {champName} vs {opponentName}
            </div>
            <div className="text-[11px] text-slate-600">
              {winRate !== null ? (
                <>
                  対面勝率{" "}
                  <span className={`font-semibold ${winRateTextClass(winRate)}`}>
                    {winRate.toFixed(1)}%
                  </span>{" "}
                  · {games.toLocaleString()}試合
                  {games < 30 ? " · サンプル少なめ（参考値）" : ""}
                </>
              ) : (
                "対面データなし"
              )}
            </div>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          {view && (
            <div className="inline-flex rounded-lg border border-slate-200 bg-white p-0.5">
              {(
                [
                  { key: "winrate", label: "勝率順" },
                  { key: "pick", label: "採用率順" },
                ] as const
              ).map((opt) => (
                <button
                  key={opt.key}
                  type="button"
                  onClick={() => onChangeSort(opt.key)}
                  className={`rounded-md px-2 py-1 text-[11px] font-semibold transition ${
                    sortMode === opt.key
                      ? "bg-violet-600 text-white"
                      : "text-slate-600 hover:bg-slate-100"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          )}
          <button
            type="button"
            onClick={onSwap}
            title={`${opponentName} 視点で見る`}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-semibold text-slate-700 transition hover:border-violet-300 hover:bg-violet-50"
          >
            <ArrowLeftRight className="h-3.5 w-3.5" />
            視点を入れ替え
          </button>
          <button
            type="button"
            onClick={onClear}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 bg-white px-2 py-1 text-[11px] font-semibold text-slate-700 transition hover:border-rose-300 hover:bg-rose-50"
          >
            <X className="h-3.5 w-3.5" />
            全体ビルドに戻す
          </button>
        </div>
      </div>
      {view ? (
        <p className="mt-2 text-[11px] text-slate-500">
          {champName} が {opponentName} と対面した試合だけで集計したルーン・スペル・ビルドを表示しています。
          {sortMode === "winrate"
            ? " 勝率順は試合数の少ない選択肢を対面勝率へ補正（ベイズ平滑化）して並べています。"
            : ""}
        </p>
      ) : (
        <p className="mt-2 text-[11px] text-amber-700">
          この対面のビルド内訳はまだ十分な試合数がないため、全体のビルドを表示しています。
        </p>
      )}
      {aiCounterTip && (
        <div className="mt-2.5 flex items-start gap-2 rounded-xl border border-violet-200/80 bg-white/80 px-3 py-2 text-xs text-slate-700">
          <Sparkles className="mt-0.5 h-3.5 w-3.5 shrink-0 text-violet-600" />
          <div>
            <span className="font-semibold text-violet-800">AI 対面メモ: </span>
            <span>{aiCounterTip}</span>
          </div>
        </div>
      )}
    </section>
  );
}

function KpiBox({
  label,
  value,
  valueClass = "text-slate-900",
}: {
  label: string;
  value: string;
  valueClass?: string;
}) {
  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/80 px-3 py-2 text-center">
      <div className="text-[11px] text-slate-500">{label}</div>
      <div className={`mt-0.5 text-sm font-bold tabular-nums ${valueClass}`}>
        {value}
      </div>
    </div>
  );
}

function StatRatePair({
  winRate,
  pickRate,
  games,
}: {
  winRate: number;
  pickRate: number;
  games?: number;
}) {
  return (
    <div className="shrink-0 text-right tabular-nums">
      <div className={`text-xs ${winRateTextClass(winRate)}`}>
        {winRate.toFixed(1)}%
      </div>
      <div className="text-[11px] text-slate-500">
        {pickRate.toFixed(1)}%{games !== undefined ? ` (${games})` : ""}
      </div>
    </div>
  );
}

function MatchupRow({
  opponentId,
  winRate,
  games,
  assets,
  onClick,
  onShowOwnBuild,
  ownBuildActive = false,
}: {
  opponentId: number;
  winRate: number;
  games: number;
  assets: AssetsJson;
  onClick: () => void;
  onShowOwnBuild?: () => void;
  ownBuildActive?: boolean;
}) {
  const opp = assets.champions[String(opponentId)];
  if (!opp) return null;
  return (
    <div
      className={`flex w-full items-stretch overflow-hidden rounded-xl border transition ${
        ownBuildActive
          ? "border-violet-300 bg-violet-50/60"
          : "border-slate-200/80 bg-slate-50/50 hover:border-blue-300"
      }`}
    >
    <button
      type="button"
      onClick={onClick}
      title={`${opp.name} の対面ビルド（vs このチャンピオン）を見る`}
      className="flex min-w-0 flex-1 items-center justify-between px-2.5 py-1.5 text-left transition hover:bg-blue-50/40"
    >
      <div className="flex min-w-0 items-center gap-2">
        <img
          src={championIconUrl(assets.version, opp.image)}
          alt={opp.name}
          className="h-7 w-7 shrink-0 rounded-md object-cover ring-1 ring-slate-200"
        />
        <span className="truncate text-xs font-medium text-slate-800">
          {opp.name}
        </span>
      </div>
      <div className="shrink-0 text-right tabular-nums">
        <div className={`text-xs ${winRateTextClass(winRate)}`}>
          {winRate.toFixed(1)}%
        </div>
        <div className="text-[10px] text-slate-500">
          {games}試合{games < 10 ? " · 参考" : ""}
        </div>
      </div>
    </button>
    {onShowOwnBuild && (
      <button
        type="button"
        onClick={onShowOwnBuild}
        title={`このチャンピオンの vs ${opp.name} ビルドを表示`}
        aria-label={`vs ${opp.name} の自分のビルドを表示`}
        className={`flex shrink-0 items-center border-l px-2 transition ${
          ownBuildActive
            ? "border-violet-200 bg-violet-600 text-white"
            : "border-slate-200/80 text-slate-400 hover:bg-violet-50 hover:text-violet-600"
        }`}
      >
        <Swords className="h-3.5 w-3.5" />
      </button>
    )}
    </div>
  );
}
