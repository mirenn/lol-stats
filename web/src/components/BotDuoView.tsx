import { useEffect, useMemo, useRef, useState } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, Search, Users } from "lucide-react";
import type { AssetsJson, BotDuosJson, Role } from "../types/stats";
import {
  buildDataPath,
  championIconUrl,
  scoreChampionMatch,
  winRateTextClass,
} from "../utils/search";

type DuoSortField = "smoothedWinRate" | "synergyDelta" | "winRate" | "games";

interface BotDuoViewProps {
  patch: string;
  region: string;
  assets: AssetsJson;
  onSelectChampion: (championId: number, role: Role) => void;
}

export function BotDuoView({ patch, region, assets, onSelectChampion }: BotDuoViewProps) {
  const cache = useRef<Map<string, BotDuosJson>>(new Map());
  const [data, setData] = useState<BotDuosJson | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [query, setQuery] = useState("");
  const [minGames, setMinGames] = useState<number>(1);
  const minGamesTouchedRef = useRef<boolean>(false);
  const [sortField, setSortField] = useState<DuoSortField>("smoothedWinRate");
  const [sortDesc, setSortDesc] = useState<boolean>(true);

  const minGamesPresets = useMemo(() => {
    const total = data?.totalMatches ?? 0;
    if (total >= 5000) return [1, 10, 30, 100];
    if (total >= 500) return [1, 5, 15, 50];
    return [1, 2, 5];
  }, [data?.totalMatches]);

  useEffect(() => {
    if (!data || minGamesTouchedRef.current) return;
    const total = data.totalMatches;
    const autoMin = total >= 5000 ? 30 : total >= 500 ? 15 : 1;
    setMinGames(autoMin);
  }, [data]);

  useEffect(() => {
    const cacheKey = `${patch}:${region}`;
    const cached = cache.current.get(cacheKey);
    if (cached) {
      setData(cached);
      setLoading(false);
      setError(null);
      return;
    }

    let active = true;
    async function load() {
      setLoading(true);
      setError(null);
      try {
        const resp = await fetch(`${buildDataPath(patch, region)}/bot_duos.json`);
        if (!resp.ok) {
          throw new Error("ボットレーン相性データが見つかりません。");
        }
        const json = (await resp.json()) as BotDuosJson;
        cache.current.set(cacheKey, json);
        if (active) setData(json);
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

  const rows = useMemo(() => {
    if (!data) return [];
    const hasQuery = query.trim().length > 0;
    const filtered = data.duos
      .filter((d) => d.games >= minGames)
      .map((d) => {
        const adc = assets.champions[String(d.adcId)];
        const sup = assets.champions[String(d.supId)];
        if (!adc || !sup) return null;
        const score = hasQuery
          ? Math.max(
              scoreChampionMatch(query, adc.name, adc.key),
              scoreChampionMatch(query, sup.name, sup.key)
            )
          : 100;
        if (score <= 0) return null;
        return { duo: d, adc, sup, score };
      })
      .filter((x): x is NonNullable<typeof x> => x !== null);

    filtered.sort((a, b) => {
      if (hasQuery && a.score !== b.score) {
        return b.score - a.score;
      }
      const diff = a.duo[sortField] - b.duo[sortField];
      if (diff !== 0) return sortDesc ? -diff : diff;
      return b.duo.games - a.duo.games;
    });

    return filtered.slice(0, 100);
  }, [data, assets.champions, query, minGames, sortField, sortDesc]);

  function handleSort(field: DuoSortField) {
    if (sortField === field) {
      setSortDesc((prev) => !prev);
    } else {
      setSortField(field);
      setSortDesc(true);
    }
  }

  function renderSortIcon(field: DuoSortField) {
    if (sortField !== field) {
      return <ArrowUpDown className="h-3.5 w-3.5 text-slate-400" />;
    }
    return sortDesc ? (
      <ArrowDown className="h-3.5 w-3.5 text-blue-600" />
    ) : (
      <ArrowUp className="h-3.5 w-3.5 text-blue-600" />
    );
  }

  if (loading) {
    return <div className="h-80 animate-pulse rounded-xl bg-slate-200/70" />;
  }

  if (error) {
    return (
      <div className="rounded-xl border border-rose-200 bg-rose-50 p-6 text-sm text-rose-800">
        {error}
      </div>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-3.5 shadow-2xs">
        <div className="flex items-center gap-2 text-xs text-slate-600">
          <Users className="h-4 w-4 text-blue-600" />
          <span>
            <strong className="text-slate-900">ボット相性（ADC × SUP）</strong>
            ：単体勝率からの期待値と比べた「組んだ時の上乗せ勝率（シナジー補正）」を表示します。
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-56">
            <Search className="pointer-events-none absolute top-1/2 left-2.5 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="ADC / SUP を検索..."
              className="w-full rounded-lg border border-slate-300 bg-slate-50 py-1.5 pr-2.5 pl-8 text-xs text-slate-900 placeholder-slate-400 outline-none focus:border-blue-500 focus:bg-white"
            />
          </div>

          <div className="flex items-center gap-1 rounded-lg border border-slate-200 bg-slate-50 p-0.5 text-xs">
            {minGamesPresets.map((n) => (
              <button
                key={n}
                type="button"
                onClick={() => {
                  minGamesTouchedRef.current = true;
                  setMinGames(n);
                }}
                className={`rounded-md px-2 py-1 font-medium transition ${
                  minGames === n
                    ? "bg-blue-600 text-white"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {n}試合+
              </button>
            ))}
          </div>
        </div>
      </div>

      {rows.length === 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white p-10 text-center text-sm text-slate-500 shadow-xs">
          条件に一致するボットレーンペアが見つかりませんでした。
        </div>
      ) : (
        <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white shadow-xs">
          <table className="w-full border-collapse text-left text-sm">
            <thead>
              <tr className="border-b border-slate-200 bg-slate-50/90 text-xs uppercase tracking-wider text-slate-500">
                <th className="w-10 px-3 py-3 text-center">#</th>
                <th className="px-3 py-3">ADC（ボット） × SUP（サポート）</th>
                <th className="px-3 py-3 text-right">
                  <button
                    type="button"
                    onClick={() => handleSort("smoothedWinRate")}
                    title="試合数の少ないデュオを50%方向へベイズ平滑化した安定勝率スコア"
                    className="inline-flex items-center gap-1 font-semibold hover:text-slate-800"
                  >
                    おすすめスコア {renderSortIcon("smoothedWinRate")}
                  </button>
                </th>
                <th className="px-3 py-3 text-right">
                  <button
                    type="button"
                    onClick={() => handleSort("synergyDelta")}
                    title="ADC単体勝率とSUP単体勝率から予測される期待勝率に対する上乗せ幅"
                    className="inline-flex items-center gap-1 font-semibold hover:text-slate-800"
                  >
                    シナジー補正 {renderSortIcon("synergyDelta")}
                  </button>
                </th>
                <th className="px-3 py-3 text-right">
                  <button
                    type="button"
                    onClick={() => handleSort("winRate")}
                    className="inline-flex items-center gap-1 font-semibold hover:text-slate-800"
                  >
                    実勝率 {renderSortIcon("winRate")}
                  </button>
                </th>
                <th className="px-3 py-3 text-right">
                  <button
                    type="button"
                    onClick={() => handleSort("games")}
                    className="inline-flex items-center gap-1 font-semibold hover:text-slate-800"
                  >
                    試合数 {renderSortIcon("games")}
                  </button>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {rows.map(({ duo, adc, sup }, index) => (
                <tr
                  key={`${duo.adcId}-${duo.supId}`}
                  className="transition hover:bg-blue-50/35"
                >
                  <td className="px-3 py-2.5 text-center text-xs text-slate-400">
                    {index + 1}
                  </td>
                  <td className="px-3 py-2.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="button"
                        onClick={() => onSelectChampion(duo.adcId, "BOTTOM")}
                        className="flex items-center gap-2 rounded-lg border border-slate-200/80 bg-slate-50 px-2 py-1 text-left transition hover:border-blue-300 hover:bg-blue-50/50"
                      >
                        <img
                          src={championIconUrl(assets.version, adc.image)}
                          alt={adc.name}
                          className="h-7 w-7 rounded-md object-cover ring-1 ring-slate-200"
                        />
                        <div>
                          <div className="text-xs font-semibold text-slate-900">
                            {adc.name}
                          </div>
                          <div className="text-[10px] text-slate-400">BOT</div>
                        </div>
                      </button>

                      <span className="text-xs font-bold text-slate-400">×</span>

                      <button
                        type="button"
                        onClick={() => onSelectChampion(duo.supId, "UTILITY")}
                        className="flex items-center gap-2 rounded-lg border border-slate-200/80 bg-slate-50 px-2 py-1 text-left transition hover:border-blue-300 hover:bg-blue-50/50"
                      >
                        <img
                          src={championIconUrl(assets.version, sup.image)}
                          alt={sup.name}
                          className="h-7 w-7 rounded-md object-cover ring-1 ring-slate-200"
                        />
                        <div>
                          <div className="text-xs font-semibold text-slate-900">
                            {sup.name}
                          </div>
                          <div className="text-[10px] text-slate-400">SUP</div>
                        </div>
                      </button>
                    </div>
                  </td>
                  <td className="px-3 py-2.5 text-right font-semibold tabular-nums text-blue-600">
                    {duo.smoothedWinRate.toFixed(1)}%
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums">
                    <span
                      className={`inline-flex rounded-md border px-2 py-0.5 text-xs font-semibold ${
                        duo.synergyDelta >= 0
                          ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                          : "border-rose-200 bg-rose-50 text-rose-700"
                      }`}
                    >
                      {duo.synergyDelta >= 0 ? "+" : ""}
                      {duo.synergyDelta.toFixed(1)}%
                    </span>
                  </td>
                  <td
                    className={`px-3 py-2.5 text-right tabular-nums ${winRateTextClass(
                      duo.winRate
                    )}`}
                  >
                    {duo.winRate.toFixed(1)}%
                  </td>
                  <td className="px-3 py-2.5 text-right tabular-nums text-slate-600">
                    {duo.games.toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
