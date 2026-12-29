import { useMemo, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, Star } from "lucide-react";
import type { AssetsJson, Role, RoleFilterValue, SummaryRow, Tier } from "../types/stats";
import {
  ROLE_SHORT_LABELS,
  championIconUrl,
  scoreChampionMatch,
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
  "?": 0,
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
  const [hideLowSample, setHideLowSample] = useState<boolean>(true);

  const { filteredAndSorted, lowSampleCount, hasRatedRows } = useMemo(() => {
    const hasQuery = searchQuery.trim().length > 0;
    const roleRows = rows.filter(
      (row) => roleFilter === "ALL" || row.role === roleFilter
    );
    const lowCount = roleRows.filter((row) => row.tier === "?").length;
    const ratedExist = lowCount < roleRows.length;
    const shouldHideLow = hideLowSample && !hasQuery && ratedExist;

    const scored = roleRows
      .filter((row) => !shouldHideLow || row.tier !== "?")
      .map((row) => {
        const champ = assets.champions[String(row.championId)];
        if (!champ) return null;
        const score = hasQuery
          ? scoreChampionMatch(searchQuery, champ.name, champ.key)
          : 100;
        if (score <= 0) return null;
        return { row, score };
      })
      .filter((item): item is { row: SummaryRow; score: number } => item !== null);

    scored.sort((aItem, bItem) => {
      if (hasQuery && aItem.score !== bItem.score) {
        return bItem.score - aItem.score;
      }
      const a = aItem.row;
      const b = bItem.row;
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

    return {
      filteredAndSorted: scored.map((item) => item.row),
      lowSampleCount: lowCount,
      hasRatedRows: ratedExist,
    };
  }, [rows, assets, roleFilter, searchQuery, sortField, sortDesc, hideLowSample]);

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
      return <ArrowUpDown className="h-3.5 w-3.5 text-slate-400" />;
    }
    return sortDesc ? (
      <ArrowDown className="h-3.5 w-3.5 text-blue-600" />
    ) : (
      <ArrowUp className="h-3.5 w-3.5 text-blue-600" />
    );
  }

  if (filteredAndSorted.length === 0) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500 shadow-xs">
        条件に一致するチャンピオンが見つかりませんでした。
      </div>
    );
  }

  return (
    <div className="overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xs">
      {lowSampleCount > 0 && hasRatedRows && !searchQuery.trim() && (
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-100 bg-slate-50/70 px-3 py-2 text-xs text-slate-500">
          <span>
            表示中: <strong className="font-semibold text-slate-700">{filteredAndSorted.length}</strong>件
          </span>
          <button
            type="button"
            onClick={() => setHideLowSample((prev) => !prev)}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 text-[11px] font-semibold transition ${
              hideLowSample
                ? "border-blue-200 bg-blue-50 text-blue-700 hover:bg-blue-100"
                : "border-slate-200 bg-white text-slate-600 hover:bg-slate-100"
            }`}
          >
            {hideLowSample
              ? `サンプル不足 (?) を除外中（${lowSampleCount}件を表示）`
              : `サンプル不足 (?) も表示中（${lowSampleCount}件を隠す）`}
          </button>
        </div>
      )}
      <div className="overflow-x-auto">
      <table className="w-full border-collapse text-left text-sm">
        <thead>
          <tr className="border-b border-slate-200 bg-slate-50/90 text-xs uppercase tracking-wider text-slate-500">
            <th className="w-10 px-3 py-3 text-center">#</th>
            <th className="px-3 py-3">
              <button
                type="button"
                onClick={() => handleSort("tier")}
                className="inline-flex items-center gap-1 font-semibold hover:text-slate-800"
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
                className="inline-flex items-center gap-1 font-semibold hover:text-slate-800"
              >
                勝率 {renderSortIcon("winRate")}
              </button>
            </th>
            <th className="px-3 py-3 text-right">
              <button
                type="button"
                onClick={() => handleSort("pickRate")}
                className="inline-flex items-center gap-1 font-semibold hover:text-slate-800"
              >
                ピック率 {renderSortIcon("pickRate")}
              </button>
            </th>
            <th className="hidden px-3 py-3 text-right sm:table-cell">
              <button
                type="button"
                onClick={() => handleSort("banRate")}
                className="inline-flex items-center gap-1 font-semibold hover:text-slate-800"
              >
                BAN率 {renderSortIcon("banRate")}
              </button>
            </th>
            <th className="hidden px-3 py-3 text-right md:table-cell">
              <button
                type="button"
                onClick={() => handleSort("games")}
                className="inline-flex items-center gap-1 font-semibold hover:text-slate-800"
              >
                試合数 {renderSortIcon("games")}
              </button>
            </th>
            <th className="w-10 px-3 py-3 text-center">★</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {filteredAndSorted.map((row, index) => {
            const champ = assets.champions[String(row.championId)];
            if (!champ) return null;
            const pinned = isPinned(row.championId);
            return (
              <tr
                key={`${row.championId}-${row.role}`}
                onClick={() => onSelectChampion(row.championId, row.role)}
                className="cursor-pointer transition hover:bg-blue-50/40"
              >
                <td className="px-3 py-2.5 text-center text-xs text-slate-400">
                  {index + 1}
                </td>
                <td className="px-3 py-2.5">
                  <span
                    className={`inline-flex w-8 items-center justify-center rounded border px-1.5 py-0.5 text-xs font-bold ${tierBadgeClass(
                      row.tier
                    )}`}
                    title={row.tier === "?" ? "サンプル不足（ピック率0.5%未満）のためティア対象外" : undefined}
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
                      className="h-8 w-8 rounded-lg object-cover ring-1 ring-slate-200"
                    />
                    <div>
                      <div className="font-semibold text-slate-900">{champ.name}</div>
                      <div className="text-[11px] text-slate-400">{champ.key}</div>
                    </div>
                  </div>
                </td>
                <td className="px-3 py-2.5">
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
                    {ROLE_SHORT_LABELS[row.role]}
                  </span>
                </td>
                <td className={`px-3 py-2.5 text-right tabular-nums ${winRateTextClass(row.winRate)}`}>
                  {row.winRate.toFixed(2)}%
                </td>
                <td className="px-3 py-2.5 text-right tabular-nums text-slate-600">
                  {row.pickRate.toFixed(2)}%
                </td>
                <td className="hidden px-3 py-2.5 text-right tabular-nums text-slate-500 sm:table-cell">
                  {row.banRate.toFixed(2)}%
                </td>
                <td className="hidden px-3 py-2.5 text-right tabular-nums text-slate-500 md:table-cell">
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
                    className="rounded p-1 transition hover:bg-slate-100"
                  >
                    <Star
                      className={`h-4 w-4 ${
                        pinned
                          ? "fill-amber-400 text-amber-400"
                          : "text-slate-300 hover:text-slate-500"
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
    </div>
  );
}
