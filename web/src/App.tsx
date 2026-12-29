import { useEffect, useState } from "react";
import { BarChart3, GraduationCap, Swords, Users } from "lucide-react";
import { BotDuoView } from "./components/BotDuoView";
import { ChampionDetail } from "./components/ChampionDetail";
import { ChampionTable } from "./components/ChampionTable";
import { CoachReviewView } from "./components/CoachReviewView";
import { DraftAdvisorView } from "./components/DraftAdvisorView";
import { Footer } from "./components/Footer";
import { Header } from "./components/Header";
import { PinnedBar } from "./components/PinnedBar";
import { RoleFilter } from "./components/RoleFilter";
import { SampleBanner } from "./components/SampleBanner";
import { useFavorites } from "./hooks/useFavorites";
import { useStatsData, type MainTab } from "./hooks/useStatsData";
import type { CompBucket, Role } from "./types/stats";
import { ROLE_SHORT_LABELS } from "./utils/search";

const TAB_TITLES: Record<MainTab, string> = {
  tier: "LoL Stats JP - 超軽量ビルド・相性サイト",
  duos: "ボット相性 (ADC×SUP) - LoL Stats JP",
  draft: "ドラフト・対構成相談 - LoL Stats JP",
  coach: "振り返り・悪手分析 - LoL Stats JP",
};

export default function App() {
  const [searchQuery, setSearchQuery] = useState("");
  const [initialCompBucket, setInitialCompBucket] = useState<CompBucket | null>(null);

  const {
    pinnedChampionIds,
    preferredRole,
    togglePin,
    isPinned,
    setPreferredRole,
  } = useFavorites();

  const {
    meta,
    assets,
    summary,
    selectedPatch,
    selectedRegion,
    effectiveRegion,
    selectedChampId,
    selectedRole,
    selectedVsId,
    activeTab: mainTab,
    championDetail,
    loading,
    detailLoading,
    error,
    changeTab,
    openChampion,
    changeVsOpponent,
    changeDetailRole,
    backToList,
    changePatch,
    changeRegion,
  } = useStatsData(preferredRole);

  useEffect(() => {
    if (selectedChampId && assets) {
      const champ = assets.champions[String(selectedChampId)];
      const vsChamp = selectedVsId ? assets.champions[String(selectedVsId)] : undefined;
      const role = selectedRole ?? championDetail?.defaultRole;
      const roleTag = role ? ` (${ROLE_SHORT_LABELS[role]})` : "";
      if (champ && vsChamp) {
        document.title = `${champ.name} vs ${vsChamp.name}${roleTag} - LoL Stats JP`;
        return;
      }
      if (champ) {
        document.title = `${champ.name}${roleTag} ビルド・相性 - LoL Stats JP`;
        return;
      }
    }
    document.title = TAB_TITLES[mainTab];
  }, [selectedChampId, selectedVsId, selectedRole, championDetail, assets, mainTab]);

  function handleOpenChampion(
    championId: number,
    role?: Role | null,
    compBucket: CompBucket | null = null,
    vsId: number | null = null
  ) {
    setInitialCompBucket(compBucket);
    openChampion(championId, role, vsId);
  }

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      <Header
        meta={meta}
        assets={assets}
        summaryRows={summary?.rows ?? []}
        selectedPatch={selectedPatch}
        selectedRegion={selectedRegion}
        selectedChampId={selectedChampId}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        onPatchChange={changePatch}
        onRegionChange={changeRegion}
        onSelectChampion={(id, role, vsId) =>
          handleOpenChampion(id, role, null, vsId ?? null)
        }
        onGoHome={() => {
          changeTab("tier");
        }}
      />

      {meta?.isSampleData && <SampleBanner />}

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">
        {error && (
          <div className="mb-4 flex items-center justify-between rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-800">
            <span>{error}</span>
            {selectedChampId && (
              <button
                type="button"
                onClick={backToList}
                className="rounded-lg border border-rose-200 bg-white px-3 py-1 text-xs font-medium text-rose-700 hover:bg-rose-100"
              >
                一覧に戻る
              </button>
            )}
          </div>
        )}

        {loading || !assets ? (
          <div className="space-y-3">
            <div className="h-10 w-64 animate-pulse rounded-xl bg-slate-200/80" />
            <div className="h-96 animate-pulse rounded-xl bg-slate-200/70" />
          </div>
        ) : selectedChampId && detailLoading ? (
          <div className="h-96 animate-pulse rounded-2xl border border-slate-200 bg-white" />
        ) : selectedChampId && championDetail ? (
          <ChampionDetail
            detail={championDetail}
            assets={assets}
            region={selectedRegion}
            activeRole={selectedRole ?? championDetail.defaultRole}
            initialCompBucket={initialCompBucket}
            vsOpponentId={selectedVsId}
            onChangeVsOpponent={changeVsOpponent}
            pinned={isPinned(championDetail.championId)}
            onTogglePin={() => togglePin(championDetail.championId)}
            onChangeRole={changeDetailRole}
            onBack={backToList}
            onSelectOpponent={(oppId, role) =>
              handleOpenChampion(oppId, role, null, championDetail.championId)
            }
            onOpenChampion={(id, role, vsId) => handleOpenChampion(id, role, null, vsId)}
          />
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <nav
                aria-label="機能切り替え"
                className="inline-flex rounded-xl border border-slate-200 bg-white p-1 shadow-2xs"
              >
                <button
                  type="button"
                  onClick={() => changeTab("tier")}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                    mainTab === "tier"
                      ? "bg-blue-600 text-white shadow-xs"
                      : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                  }`}
                >
                  <BarChart3 className="h-3.5 w-3.5" />
                  ティア一覧
                </button>
                <button
                  type="button"
                  onClick={() => changeTab("duos")}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                    mainTab === "duos"
                      ? "bg-blue-600 text-white shadow-xs"
                      : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                  }`}
                >
                  <Users className="h-3.5 w-3.5" />
                  ボット相性 (ADC×SUP)
                </button>
                <button
                  type="button"
                  onClick={() => changeTab("draft")}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                    mainTab === "draft"
                      ? "bg-blue-600 text-white shadow-xs"
                      : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                  }`}
                >
                  <Swords className="h-3.5 w-3.5" />
                  ドラフト・対構成相談
                </button>
                <button
                  type="button"
                  onClick={() => changeTab("coach")}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                    mainTab === "coach"
                      ? "bg-blue-600 text-white shadow-xs"
                      : "text-slate-600 hover:bg-slate-50 hover:text-slate-900"
                  }`}
                >
                  <GraduationCap className="h-3.5 w-3.5" />
                  振り返り・悪手分析
                </button>
              </nav>

              {summary && (
                <div className="text-xs text-slate-500">
                  <span className="font-semibold text-slate-700">{summary.region ?? selectedRegion}</span> ·{" "}
                  Patch <span className="font-semibold text-slate-800">{summary.patch}</span> ·{" "}
                  {summary.totalMatches.toLocaleString()} 試合集計
                </div>
              )}
            </div>

            {mainTab === "tier" && (
              <>
                <PinnedBar
                  pinnedIds={pinnedChampionIds}
                  assets={assets}
                  onSelect={(id) => handleOpenChampion(id)}
                  onUnpin={togglePin}
                />

                <RoleFilter value={preferredRole} onChange={setPreferredRole} />

                {summary ? (
                  <ChampionTable
                    rows={summary.rows}
                    assets={assets}
                    roleFilter={preferredRole}
                    searchQuery={searchQuery}
                    isPinned={isPinned}
                    onTogglePin={togglePin}
                    onSelectChampion={(id, role) => handleOpenChampion(id, role)}
                  />
                ) : (
                  <div className="h-80 animate-pulse rounded-xl bg-slate-200/70" />
                )}
              </>
            )}

            {mainTab === "duos" && selectedPatch && (
              <BotDuoView
                patch={selectedPatch}
                region={effectiveRegion}
                assets={assets}
                onSelectChampion={(id, role) => handleOpenChampion(id, role)}
              />
            )}

            {mainTab === "draft" && selectedPatch && (
              <DraftAdvisorView
                patch={selectedPatch}
                region={effectiveRegion}
                assets={assets}
                pinnedChampionIds={pinnedChampionIds}
                preferredRole={preferredRole}
                onSelectChampion={(id, role, compBucket, vsId) =>
                  handleOpenChampion(id, role, compBucket ?? null, vsId ?? null)
                }
              />
            )}

            {mainTab === "coach" && <CoachReviewView />}
          </div>
        )}
      </main>

      <Footer />
    </div>
  );
}
