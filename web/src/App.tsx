import { useState } from "react";
import { ChampionDetail } from "./components/ChampionDetail";
import { ChampionTable } from "./components/ChampionTable";
import { Footer } from "./components/Footer";
import { Header } from "./components/Header";
import { PinnedBar } from "./components/PinnedBar";
import { RoleFilter } from "./components/RoleFilter";
import { SampleBanner } from "./components/SampleBanner";
import { useFavorites } from "./hooks/useFavorites";
import { useStatsData } from "./hooks/useStatsData";

export default function App() {
  const [searchQuery, setSearchQuery] = useState("");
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
    selectedChampId,
    selectedRole,
    championDetail,
    loading,
    detailLoading,
    error,
    openChampion,
    changeDetailRole,
    backToList,
    changePatch,
  } = useStatsData(preferredRole);

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      <Header
        meta={meta}
        assets={assets}
        summaryRows={summary?.rows ?? []}
        selectedPatch={selectedPatch}
        selectedChampId={selectedChampId}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        onPatchChange={changePatch}
        onSelectChampion={(id, role) => openChampion(id, role)}
        onGoHome={backToList}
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
            activeRole={selectedRole ?? championDetail.defaultRole}
            pinned={isPinned(championDetail.championId)}
            onTogglePin={() => togglePin(championDetail.championId)}
            onChangeRole={changeDetailRole}
            onBack={backToList}
            onSelectOpponent={(oppId, role) => openChampion(oppId, role)}
          />
        ) : (
          <div className="space-y-4">
            <PinnedBar
              pinnedIds={pinnedChampionIds}
              assets={assets}
              onSelect={(id) => openChampion(id)}
              onUnpin={togglePin}
            />

            <div className="flex flex-wrap items-center justify-between gap-3">
              <RoleFilter value={preferredRole} onChange={setPreferredRole} />
              {summary && (
                <div className="text-xs text-slate-500">
                  Patch <span className="font-semibold text-slate-800">{summary.patch}</span> ·{" "}
                  {summary.totalMatches.toLocaleString()} 試合集計
                </div>
              )}
            </div>

            {summary ? (
              <ChampionTable
                rows={summary.rows}
                assets={assets}
                roleFilter={preferredRole}
                searchQuery={searchQuery}
                isPinned={isPinned}
                onTogglePin={togglePin}
                onSelectChampion={(id, role) => openChampion(id, role)}
              />
            ) : (
              <div className="h-80 animate-pulse rounded-xl bg-slate-200/70" />
            )}
          </div>
        )}
      </main>

      <Footer />
    </div>
  );
}
