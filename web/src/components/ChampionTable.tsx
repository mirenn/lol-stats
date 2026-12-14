import { useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, Star } from "lucide-react";
import type { AssetsJson, Role, RoleFilterValue, SummaryRow, Tier } from "../types/stats";
import {
  ROLE_SHORT_LABELS,
  championIconUrl,
  matchesChampion,
  tierBadgeClass,
  winRateTextClass,
} from "../utils/search";

type SortField = "tier" | "winRate" | "pickRate" | "banRate" | "games";

const TIER_RANK: Record<Tier, number> = {
  "S+": 6,
  S: 5,
  A: 4,
  B: 3,
  C: 2,
  D: 1,
};

interface ChampionTableProps {
  rows: SummaryRow[];
  assets: AssetsJson;
  roleFilter: RoleFilterValue;
  searchQuery: string;
  isPinned: (championId: number) => boolean;
  onTogglePin: (championId: number) => void;
  onSelectChampion: (championId: number, role: Role) => void;
}

export function ChampionTable({
  rows,
  assets,
  roleFilter,
  searchQuery,
  isPinned,
  onTogglePin,
  onSelectChampion,
}: ChampionTableProps) {
  const [sortField, setSortField] = useState<SortField>("tier");
  const [sortDesc, setSortDesc] = useState<boolean>(true);

  const filteredAndSorted = useMemo(() => {
    const filtered = rows.filter((row) => {
      if (roleFilter !== "ALL" && row.role !== roleFilter) return false;
      const champ = assets.champions[String(row.championId)];
      if (!champ) return false;
      return matchesChampion(searchQuery, champ.name, champ.key);
    });

    filtered.sort((a, b) => {
      let diff = 0;
      if (sortField === "tier") {
        diff = TIER_RANK[a.tier] - TIER_RANK[b.tier];
        if (diff === 0) diff = a.winRate - b.winRate;
      } else {
        diff = a[sortField] - b[sortField];
      }
      if (diff === 0) diff = a.games - b.games;
      return sortDesc ? -diff : diff;
    });

    return filtered;
  }, [rows, assets, roleFilter, searchQuery, sortField, sortDesc]);

  function handleSort(field: SortField) {
    if (sortField === field) {
      setSortDesc((prev) => !prev);
    } else {
      setSortField(field);
      setSortDesc(true);
    }
  }

  function renderSortIcon(field: SortField) {
    if (sortField !== field) {
      return <ArrowUpDown className="h-3.5 w-3.5 text-slate-600" />;
    }
    return sortDesc ? (
      <ArrowDown className="h-3.5 w-3.5 text-amber-400" />
    ) : (
      <ArrowUp className="h-3.5 w-3.5 text-amber-400" />
    );
  }

  if (filteredAndSorted.length === 0) {
    return (
      <div className="rounded-xl border border-slate-800 bg-slate-900/50 p-10 text-center text-sm text-slate-400">
        条件に一致するチャンピオンが見つかりませんでした。
      </div>
    );
  }

  return (
    <div className="overflow-x-auto rounded-xl border border-slate-800 bg-slate-900/60 shadow-lg">
      <table className="w-full border-collapse text-left text-sm">
        <thead>
          <tr className="border-b border-slate-800 bg-slate-900/90 text-xs uppercase tracking-wider text-slate-400">
            <th className="w-10 px-3 py-3 text-center">#</th>
            <th className="px-3 py-3">
              <button
                type="button"
                onClick={() => handleSort("tier")}
                className="inline-flex items-center gap-1 font-semibold hover:text-slate-200"
              >
                Tier {renderSortIcon("tier")}
              </button>
            </th>
            <th className="px-3 py-3">チャンピオン</th>
            <th className="px-3 py-3">ロール</th>
            <th className="px-3 py-3 text-right">
              <button
                type="button"
                onClick={() => handleSort("winRate")}
                className="inline-flex items-center gap-1 font-semibold hover:text-slate-200"
              >
                勝率 {renderSortIcon("winRate")}
              </button>
            </th>
            <th className="px-3 py-3 text-right">
              <button
                type="button"
                onClick={() => handleSort("pickRate")}
                className="inline-flex items-center gap-1 font-semibold hover:text-slate-200"
              >
                ピック率 {renderSortIcon("pickRate")}
              </button>
            </th>
            <th className="hidden px-3 py-3 text-right sm:table-cell">
              <button
                type="button"
                onClick={() => handleSort("banRate")}
                className="inline-flex items-center gap-1 font-semibold hover:text-slate-200"
              >
                BAN率 {renderSortIcon("banRate")}
              </button>
            </th>
            <th className="hidden px-3 py-3 text-right md:table-cell">
              <button
                type="button"
                onClick={() => handleSort("games")}
                className="inline-flex items-center gap-1 font-semibold hover:text-slate-200"
              >
                試合数 {renderSortIcon("games")}
              </button>
            </th>
            <th className="w-10 px-3 py-3 text-center">★</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800/70">
          {filteredAndSorted.map((row, index) => {
            const champ = assets.champions[String(row.championId)];
            if (!champ) return null;
            const pinned = isPinned(row.championId);
            return (
              <tr
                key={`${row.championId}-${row.role}`}
                onClick={() => onSelectChampion(row.championId, row.role)}
                className="cursor-pointer transition hover:bg-slate-800/60"
              >
                <td className="px-3 py-2.5 text-center text-xs text-slate-500">
                  {index + 1}
                </td>
                <td className="px-3 py-2.5">
                  <span
                    className={`inline-flex w-8 items-center justify-center rounded border px-1.5 py-0.5 text-xs font-bold ${tierBadgeClass(
                      row.tier
                    )}`}
                  >
                    {row.tier}
                  </span>
                </td>
                <td className="px-3 py-2.5">
                  <div className="flex items-center gap-2.5">
                    <img
                      src={championIconUrl(assets.version, champ.image)}
                      alt={champ.name}
                      loading="lazy"
                      className="h-8 w-8 rounded-lg object-cover ring-1 ring-slate-700"
                    />
                    <div>
                      <div className="font-semibold text-slate-100">{champ.name}</div>
                      <div className="text-[11px] text-slate-500">{champ.key}</div>
                    </div>
                  </div>
                </td>
                <td className="px-3 py-2.5">
                  <span className="rounded bg-slate-800 px-2 py-0.5 text-xs font-medium text-slate-300">
                    {ROLE_SHORT_LABELS[row.role]}
                  </span>
                </td>
                <td className={`px-3 py-2.5 text-right tabular-nums ${winRateTextClass(row.winRate)}`}>
                  {row.winRate.toFixed(2)}%
                </td>
                <td className="px-3 py-2.5 text-right tabular-nums text-slate-300">
                  {row.pickRate.toFixed(2)}%
                </td>
                <td className="hidden px-3 py-2.5 text-right tabular-nums text-slate-400 sm:table-cell">
                  {row.banRate.toFixed(2)}%
                </td>
                <td className="hidden px-3 py-2.5 text-right tabular-nums text-slate-400 md:table-cell">
                  {row.games.toLocaleString()}
                </td>
                <td className="px-3 py-2.5 text-center">
                  <button
                    type="button"
                    aria-label={pinned ? "お気に入り解除" : "お気に入りに追加"}
                    onClick={(e) => {
                      e.stopPropagation();
                      onTogglePin(row.championId);
                    }}
                    className="rounded p-1 transition hover:bg-slate-700"
                  >
                    <Star
                      className={`h-4 w-4 ${
                        pinned
                          ? "fill-amber-400 text-amber-400"
                          : "text-slate-600 hover:text-slate-300"
                      }`}
                    />
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
