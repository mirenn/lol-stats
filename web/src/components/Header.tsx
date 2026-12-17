import { useEffect, useMemo, useRef, useState } from "react";
import { Search, Zap } from "lucide-react";
import type { AssetsJson, MetaJson, Role, SummaryRow } from "../types/stats";
import {
  REGION_LABELS,
  ROLE_SHORT_LABELS,
  championIconUrl,
  formatRelativeTime,
  scoreChampionMatch,
} from "../utils/search";

interface HeaderProps {
  meta: MetaJson | null;
  assets: AssetsJson | null;
  summaryRows: SummaryRow[];
  selectedPatch: string | null;
  selectedRegion: string;
  selectedChampId: number | null;
  searchQuery: string;
  onSearchChange: (q: string) => void;
  onPatchChange: (patch: string) => void;
  onRegionChange: (region: string) => void;
  onSelectChampion: (championId: number, role?: Role | null) => void;
  onGoHome: () => void;
}

export function Header({
  meta,
  assets,
  summaryRows,
  selectedPatch,
  selectedRegion,
  selectedChampId,
  searchQuery,
  onSearchChange,
  onPatchChange,
  onRegionChange,
  onSelectChampion,
  onGoHome,
}: HeaderProps) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [dropdownOpen, setDropdownOpen] = useState(false);

  useEffect(() => {
    setDropdownOpen(false);
  }, [selectedChampId]);

  useEffect(() => {
    function onKeyDown(e: KeyboardEvent) {
      const target = e.target as HTMLElement | null;
      const isInput =
        target?.tagName === "INPUT" ||
        target?.tagName === "TEXTAREA" ||
        target?.tagName === "SELECT";
      if (e.key === "/" && !isInput) {
        e.preventDefault();
        inputRef.current?.focus();
        setDropdownOpen(true);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const quickHits = useMemo(() => {
    if (!assets || !searchQuery.trim()) return [];
    const primaryRoleByChamp = new Map<number, SummaryRow>();
    for (const row of summaryRows) {
      const existing = primaryRoleByChamp.get(row.championId);
      if (!existing || row.games > existing.games) {
        primaryRoleByChamp.set(row.championId, row);
      }
    }

    return Object.entries(assets.champions)
      .map(([idStr, champ]) => {
        const id = Number(idStr);
        const topRow = primaryRoleByChamp.get(id);
        const score = scoreChampionMatch(searchQuery, champ.name, champ.key);
        return { id, champ, topRow, score };
      })
      .filter((item) => item.score > 0)
      .sort(
        (a, b) =>
          b.score - a.score || (b.topRow?.games ?? 0) - (a.topRow?.games ?? 0)
      )
      .slice(0, 8);
  }, [assets, searchQuery, summaryRows]);

  const regionOptions =
    meta?.regions && meta.regions.length > 0
      ? meta.regions
      : [meta?.region ?? "JP1"];
  const byPatchRegion =
    selectedPatch && meta?.totalMatchesByPatchAndRegion
      ? meta.totalMatchesByPatchAndRegion[selectedPatch]
      : undefined;
  const totalMatches = byPatchRegion
    ? byPatchRegion[selectedRegion] ?? meta?.totalMatchesByPatch?.[selectedPatch!] ?? 0
    : selectedPatch && meta?.totalMatchesByPatch
      ? meta.totalMatchesByPatch[selectedPatch] ?? 0
      : 0;

  return (
    <header className="sticky top-0 z-30 border-b border-slate-200 bg-white/95 shadow-2xs backdrop-blur-md">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-3 px-4 py-3">
        <button
          type="button"
          onClick={() => {
            onSearchChange("");
            onGoHome();
          }}
          className="flex items-center gap-2.5 text-left transition hover:opacity-85"
        >
          <span className="flex h-9 w-9 items-center justify-center rounded-lg bg-blue-50 text-blue-600 ring-1 ring-blue-200">
            <Zap className="h-5 w-5" />
          </span>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-base font-bold tracking-tight text-slate-900">
                LoL Stats JP
              </span>
              <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[11px] font-semibold text-slate-700 ring-1 ring-slate-200">
                {selectedRegion} · EMERALD+
              </span>
            </div>
            <p className="text-[11px] text-slate-500">
              試合前3秒で確認できる超軽量ビルド・相性サイト
            </p>
          </div>
        </button>

        <div className="relative order-3 w-full sm:order-2 sm:max-w-sm sm:flex-1">
          <Search className="pointer-events-none absolute top-1/2 left-3 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            ref={inputRef}
            type="text"
            value={searchQuery}
            onFocus={() => setDropdownOpen(true)}
            onBlur={() => {
              window.setTimeout(() => setDropdownOpen(false), 150);
            }}
            onChange={(e) => {
              onSearchChange(e.target.value);
              setDropdownOpen(true);
            }}
            onKeyDown={(e) => {
              if (e.key === "Enter" && quickHits.length > 0) {
                const hit = quickHits[0];
                onSelectChampion(hit.id, hit.topRow?.role ?? null);
                setDropdownOpen(false);
                inputRef.current?.blur();
              } else if (e.key === "Escape") {
                setDropdownOpen(false);
                inputRef.current?.blur();
              }
            }}
            placeholder="チャンピオン検索（やすお / yasuo / keitorin / j4）"
            className="w-full rounded-lg border border-slate-300 bg-slate-50 py-2 pr-10 pl-9 text-sm text-slate-900 placeholder-slate-400 outline-none transition focus:border-blue-500 focus:bg-white focus:ring-2 focus:ring-blue-500/15"
          />
          <kbd className="pointer-events-none absolute top-1/2 right-2.5 -translate-y-1/2 rounded border border-slate-200 bg-white px-1.5 py-0.5 text-[11px] text-slate-400">
            /
          </kbd>

          {dropdownOpen && quickHits.length > 0 && assets && (
            <div className="absolute right-0 left-0 z-40 mt-1.5 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-lg">
              {quickHits.map(({ id, champ, topRow }) => (
                <button
                  key={id}
                  type="button"
                  onMouseDown={(e) => {
                    e.preventDefault();
                    onSelectChampion(id, topRow?.role ?? null);
                    setDropdownOpen(false);
                  }}
                  className="flex w-full items-center justify-between px-3 py-2 text-left text-sm transition hover:bg-slate-50"
                >
                  <span className="flex items-center gap-2.5">
                    <img
                      src={championIconUrl(assets.version, champ.image)}
                      alt={champ.name}
                      className="h-7 w-7 rounded-md object-cover ring-1 ring-slate-200"
                    />
                    <span className="font-medium text-slate-900">{champ.name}</span>
                    <span className="text-xs text-slate-400">{champ.key}</span>
                  </span>
                  {topRow && (
                    <span className="flex items-center gap-2 text-xs">
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 font-medium text-slate-600">
                        {ROLE_SHORT_LABELS[topRow.role]}
                      </span>
                      <span className="font-medium text-slate-700">
                        {topRow.winRate.toFixed(1)}%
                      </span>
                    </span>
                  )}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="order-2 flex items-center gap-2 sm:order-3">
          {meta && regionOptions.length > 0 && (
            <select
              aria-label="サーバー選択"
              value={selectedRegion}
              onChange={(e) => onRegionChange(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-800 outline-none focus:border-blue-500"
            >
              {regionOptions.map((reg) => {
                const count = byPatchRegion?.[reg];
                const disabled = byPatchRegion !== undefined && (count ?? 0) <= 0;
                const label = REGION_LABELS[reg] ?? reg;
                return (
                  <option key={reg} value={reg} disabled={disabled}>
                    {count !== undefined ? `${label} (${count.toLocaleString()})` : label}
                  </option>
                );
              })}
            </select>
          )}
          {meta && meta.patches.length > 0 && (
            <select
              aria-label="パッチ選択"
              value={selectedPatch ?? ""}
              onChange={(e) => onPatchChange(e.target.value)}
              className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs font-semibold text-slate-800 outline-none focus:border-blue-500"
            >
              {meta.patches.map((p) => (
                <option key={p} value={p}>
                  Patch {p}
                </option>
              ))}
            </select>
          )}
          {meta && (
            <div className="hidden text-right text-[11px] leading-tight text-slate-500 md:block">
              <div>{totalMatches.toLocaleString()} 試合</div>
              <div>更新: {formatRelativeTime(meta.generatedAt)}</div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
