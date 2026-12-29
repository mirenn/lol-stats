import type {
  CoreBuildStat,
  ItemStat,
  MatchupBuildJson,
  MatchupStat,
  RuneStat,
  SpellStat,
} from "../types/stats";

export type VsSortMode = "winrate" | "pick";

export interface MatchupBuildView {
  games: number;
  wins: number;
  winRate: number;
  runes: RuneStat[];
  spells: SpellStat[];
  boots: ItemStat[];
  items: ItemStat[];
  coreBuilds: CoreBuildStat[];
}

/** Bayesian prior weight (in games) pulling small-sample options toward the matchup win rate. */
export const VS_SMOOTHING_GAMES = 5;

export function decodeMatchupBuild(
  raw: MatchupBuildJson,
  sortMode: VsSortMode
): MatchupBuildView {
  const total = Math.max(raw.g, 1);
  const baseRate = raw.g > 0 ? raw.w / raw.g : 0.5;
  const rate = (w: number, g: number) => (g > 0 ? (w / g) * 100 : 0);
  const smoothed = (w: number, g: number) =>
    (w + VS_SMOOTHING_GAMES * baseRate) / (g + VS_SMOOTHING_GAMES);

  function sortOptions<T extends { games: number; wins: number }>(list: T[]): T[] {
    return [...list].sort((a, b) =>
      sortMode === "winrate"
        ? smoothed(b.wins, b.games) - smoothed(a.wins, a.games) || b.games - a.games
        : b.games - a.games || b.wins - a.wins
    );
  }

  const stat = (games: number, wins: number) => ({
    games,
    wins,
    winRate: rate(wins, games),
    pickRate: (games / total) * 100,
  });

  return {
    games: raw.g,
    wins: raw.w,
    winRate: rate(raw.w, raw.g),
    runes: sortOptions(
      raw.r.map(([keystoneId, primaryStyleId, subStyleId, g, w]) => ({
        keystoneId,
        primaryStyleId,
        subStyleId,
        ...stat(g, w),
      }))
    ),
    spells: sortOptions(
      raw.s.map(([s1, s2, g, w]) => ({
        spellIds: [s1, s2] as [number, number],
        ...stat(g, w),
      }))
    ),
    boots: sortOptions(raw.b.map(([itemId, g, w]) => ({ itemId, ...stat(g, w) }))),
    items: sortOptions(raw.i.map(([itemId, g, w]) => ({ itemId, ...stat(g, w) }))),
    coreBuilds: sortOptions(
      raw.c.map(([i1, i2, g, w]) => ({
        itemIds: [i1, i2] as [number, number],
        ...stat(g, w),
      }))
    ),
  };
}

export function getSmoothedMatchupWinRate(
  m: MatchupStat,
  baseWinRatePct: number
): number {
  if (typeof m.smoothedWinRate === "number") {
    return m.smoothedWinRate;
  }
  return ((m.wins + 10 * (baseWinRatePct / 100)) / (m.games + 10)) * 100;
}

export function rankMatchups(
  matchups: MatchupStat[],
  roleGames: number,
  baseWinRatePct: number
): {
  hardCounters: MatchupStat[];
  easyMatchups: MatchupStat[];
  minRankingGames: number;
} {
  const minRankingGames = roleGames >= 300 ? 10 : roleGames >= 100 ? 5 : 3;
  const minEligible = matchups.filter((m) => m.games >= minRankingGames);
  const eligible = minEligible.length >= 4 ? minEligible : matchups;

  const hardCounters = [...eligible]
    .filter((m) => m.winRate < 50)
    .sort(
      (a, b) =>
        getSmoothedMatchupWinRate(a, baseWinRatePct) -
          getSmoothedMatchupWinRate(b, baseWinRatePct) || b.games - a.games
    );

  const easyMatchups = [...eligible]
    .filter((m) => m.winRate >= 50)
    .sort(
      (a, b) =>
        getSmoothedMatchupWinRate(b, baseWinRatePct) -
          getSmoothedMatchupWinRate(a, baseWinRatePct) || b.games - a.games
    );

  return { hardCounters, easyMatchups, minRankingGames };
}
