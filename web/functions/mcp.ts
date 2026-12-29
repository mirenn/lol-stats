import type {
  AssetsJson,
  BotDuosJson,
  ChampionAsset,
  ChampionDetailJson,
  CompBucket,
  CoreBuildStat,
  DraftMatrixJson,
  ItemStat,
  MetaJson,
  Role,
  RuneStat,
  SpellStat,
  SummaryJson,
  Tier,
} from "../src/types/stats";
import {
  computeActiveBuckets,
  computeAllyDiagnosis,
  computeRecommendations,
  computeRoleShareByChamp,
  estimateLaneOpponents,
} from "../src/components/draft/draftScoring";
import {
  decodeMatchupBuild,
  getSmoothedMatchupWinRate,
  rankMatchups,
  type VsSortMode,
} from "../src/utils/matchupBuilds";
import { scoreChampionMatch } from "../src/utils/search";

interface PagesEnv {
  ASSETS: {
    fetch(input: Request | URL | string): Promise<Response>;
  };
}

interface PagesContext {
  request: Request;
  env: PagesEnv;
}

interface JsonRpcRequest {
  jsonrpc?: string;
  id?: string | number | null;
  method?: string;
  params?: Record<string, unknown>;
}

interface CacheEntry {
  expiresAt: number;
  data: unknown;
}

const CACHE_TTL_MS = 5 * 60 * 1000;
const CACHE_MAX_ENTRIES = 64;
const assetCache = new Map<string, CacheEntry>();

const SUPPORTED_PROTOCOL_VERSIONS = [
  "2026-07-28",
  "2025-11-25",
  "2025-06-18",
  "2025-03-26",
  "2024-11-05",
];

const TIER_RANK: Record<Tier, number> = {
  "S+": 6,
  S: 5,
  A: 4,
  B: 3,
  C: 2,
  D: 1,
  "?": 0,
};

const ROLE_ALIASES: Record<string, Role | "ALL"> = {
  ALL: "ALL",
  TOP: "TOP",
  トップ: "TOP",
  JG: "JUNGLE",
  JGL: "JUNGLE",
  JUNGLE: "JUNGLE",
  ジャングル: "JUNGLE",
  MID: "MIDDLE",
  MIDDLE: "MIDDLE",
  ミッド: "MIDDLE",
  BOT: "BOTTOM",
  ADC: "BOTTOM",
  BOTTOM: "BOTTOM",
  ボット: "BOTTOM",
  SUP: "UTILITY",
  SUPP: "UTILITY",
  SUPPORT: "UTILITY",
  UTILITY: "UTILITY",
  サポート: "UTILITY",
};

const REGION_ALIASES: Record<string, string> = {
  ALL: "ALL",
  JP: "JP1",
  JP1: "JP1",
  KR: "KR",
  EUW: "EUW1",
  EUW1: "EUW1",
  NA: "NA1",
  NA1: "NA1",
};

const COMP_ADVICE: Record<CompBucket, { label: string; tip: string }> = {
  heavy_ad: {
    label: "AD偏重",
    tip: "プレート スチールキャップや物理防御アイテムの効率が高い構成です。",
  },
  heavy_ap: {
    label: "AP偏重",
    tip: "マーキュリー ブーツや魔法防御アイテムの優先度が上がります。",
  },
  tanky: {
    label: "タンク多め",
    tip: "物理/魔法貫通や最大HP割合ダメージ系のビルドが有効です。",
  },
  assassin: {
    label: "アサシン多め",
    tip: "ゾーニャの砂時計・守護天使やピール性能の高いピックが有効です。",
  },
};

const CORS_HEADERS: Record<string, string> = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET, POST, DELETE, OPTIONS",
  "Access-Control-Allow-Headers":
    "Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version, Last-Event-ID",
};

const TOOL_DEFINITIONS = [
  {
    name: "get_patch_overview",
    description:
      "Get available multi-region (JP1/KR/EUW1/NA1) Emerald+ patches, match counts per patch and region, Data Dragon version, and freshness metadata.",
    inputSchema: {
      type: "object",
      properties: {
        patch: {
          type: "string",
          description: "Optional patch like '16.24'. Defaults to latestPatch.",
        },
        region: {
          type: "string",
          description: "Optional region filter (ALL/JP1/KR/EUW1/NA1, default ALL).",
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: "get_tier_list",
    description:
      "Get the multi-region (JP1/KR/EUW1/NA1) Emerald+ champion tier list filtered by role (ALL/TOP/JG/MID/BOT/SUP) and optional region.",
    inputSchema: {
      type: "object",
      properties: {
        role: {
          type: "string",
          description: "ALL, TOP, JG, MID, BOT, or SUP (default ALL).",
        },
        sort_by: {
          type: "string",
          enum: ["tier", "winRate", "pickRate", "banRate", "games"],
          description: "Sort field (default tier).",
        },
        min_games: {
          type: "integer",
          description: "Minimum games filter (default 1).",
        },
        exclude_low_sample: {
          type: "boolean",
          description:
            "If true, omit sample-insufficient ('?') tier entries (useful when sorting by winRate).",
        },
        limit: {
          type: "integer",
          description: "Maximum rows to return (1-100, default 20).",
        },
        patch: {
          type: "string",
          description: "Optional patch like '16.24'.",
        },
        region: {
          type: "string",
          description: "Optional region filter (ALL/JP1/KR/EUW1/NA1, default ALL).",
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: "get_champion_build",
    description:
      "Get runes, summoner spells, boots, 2-core builds, completed items, smoothed matchups, bot partners, head-to-head vs_opponent matchup builds, and optional vs_comp (heavy_ad/heavy_ap/tanky/assassin) builds for a champion.",
    inputSchema: {
      type: "object",
      properties: {
        champion: {
          type: "string",
          description:
            "Champion name or ID in Japanese, English, Romaji, or shorthand (e.g. 'やすお', 'ジン', 'keitorin', 'j4', 'wukong').",
        },
        role: {
          type: "string",
          description: "Optional role (TOP/JG/MID/BOT/SUP). Defaults to champion's main role.",
        },
        vs_opponent: {
          type: "string",
          description:
            "Optional lane opponent champion name or ID (e.g. 'だりうす', 'Aatrox') to retrieve head-to-head matchup runes, spells, boots, 2-core builds, and items.",
        },
        vs_sort: {
          type: "string",
          enum: ["winrate", "pick"],
          description:
            "Sort mode for vs_opponent build options: 'winrate' (Bayesian-smoothed, default) or 'pick' (by games).",
        },
        vs_comp: {
          type: "string",
          enum: ["heavy_ad", "heavy_ap", "tanky", "assassin"],
          description: "Optional enemy composition bucket for anti-comp boots & items.",
        },
        patch: {
          type: "string",
          description: "Optional patch like '16.24'.",
        },
        region: {
          type: "string",
          description: "Optional region filter (ALL/JP1/KR/EUW1/NA1, default ALL).",
        },
      },
      required: ["champion"],
      additionalProperties: false,
    },
  },
  {
    name: "get_bot_lane_synergies",
    description:
      "Get ADC x SUP bot-lane duo win rates and synergy deltas, optionally filtered to a specific champion and region.",
    inputSchema: {
      type: "object",
      properties: {
        champion: {
          type: "string",
          description: "Optional ADC or SUP champion name/ID to filter duos.",
        },
        min_games: {
          type: "integer",
          description: "Minimum duo games filter (default 1).",
        },
        sort_by: {
          type: "string",
          enum: ["smoothedWinRate", "synergyDelta", "winRate", "games"],
          description: "Sort field (default smoothedWinRate).",
        },
        limit: {
          type: "integer",
          description: "Maximum rows to return (1-50, default 15).",
        },
        patch: {
          type: "string",
          description: "Optional patch like '16.24'.",
        },
        region: {
          type: "string",
          description: "Optional region filter (ALL/JP1/KR/EUW1/NA1, default ALL).",
        },
      },
      additionalProperties: false,
    },
  },
  {
    name: "recommend_draft_pick",
    description:
      "Diagnose enemy and ally team compositions, estimate likely lane opponents, and recommend counter-picks for the requested role (supporting bans and champion_pool filtering).",
    inputSchema: {
      type: "object",
      properties: {
        role: {
          type: "string",
          description: "Target role to pick for: TOP, JG, MID, BOT, or SUP.",
        },
        enemies: {
          type: "array",
          items: { type: "string" },
          description: "Enemy champion names or IDs (up to 5).",
        },
        allies: {
          type: "array",
          items: { type: "string" },
          description: "Allied champion names or IDs (up to 4).",
        },
        bans: {
          type: "array",
          items: { type: "string" },
          description: "Banned champion names or IDs to exclude from recommendations (up to 10).",
        },
        champion_pool: {
          type: "array",
          items: { type: "string" },
          description:
            "Optional player champion pool (names or IDs) to restrict recommendations to playable picks.",
        },
        limit: {
          type: "integer",
          description: "Maximum recommendations to return (1-25, default 10).",
        },
        patch: {
          type: "string",
          description: "Optional patch like '16.24'.",
        },
        region: {
          type: "string",
          description: "Optional region filter (ALL/JP1/KR/EUW1/NA1, default ALL).",
        },
      },
      required: ["role"],
      additionalProperties: false,
    },
  },
];

async function fetchStaticJson<T>(context: PagesContext, relPath: string): Promise<T> {
  const now = Date.now();
  const cached = assetCache.get(relPath);
  if (cached && cached.expiresAt > now) {
    return cached.data as T;
  }

  const assetUrl = new URL(`/data/${relPath}`, context.request.url);
  const resp = await context.env.ASSETS.fetch(assetUrl.toString());
  if (!resp.ok) {
    throw new Error(`統計データ '${relPath}' の取得に失敗しました (${resp.status})。`);
  }
  const data = (await resp.json()) as T;

  if (assetCache.size >= CACHE_MAX_ENTRIES) {
    const oldestKey = assetCache.keys().next().value;
    if (oldestKey !== undefined) {
      assetCache.delete(oldestKey);
    }
  }
  assetCache.set(relPath, { expiresAt: now + CACHE_TTL_MS, data });
  return data;
}

function normalizeRole(role: unknown): Role | "ALL" {
  if (typeof role !== "string" || !role.trim()) return "ALL";
  const upper = role.trim().toUpperCase();
  if (upper in ROLE_ALIASES) return ROLE_ALIASES[upper];
  const raw = role.trim();
  if (raw in ROLE_ALIASES) return ROLE_ALIASES[raw];
  throw new Error(
    `不明なロール '${role}' です。TOP / JG / MID / BOT / SUP / ALL のいずれかを指定してください。`
  );
}

function resolveChampion(
  query: string,
  champions: Record<string, ChampionAsset>
): { id: number; meta: ChampionAsset } {
  const trimmed = String(query).trim();
  if (/^\d+$/.test(trimmed) && trimmed in champions) {
    return { id: Number(trimmed), meta: champions[trimmed] };
  }

  let bestScore = 0;
  let best: { id: number; meta: ChampionAsset } | null = null;
  for (const [idStr, meta] of Object.entries(champions)) {
    const score = scoreChampionMatch(trimmed, meta.name, meta.key);
    if (score > bestScore) {
      bestScore = score;
      best = { id: Number(idStr), meta };
    }
  }
  if (best && bestScore > 0) {
    return best;
  }
  throw new Error(`チャンピオン '${query}' が見つかりませんでした。`);
}

function normalizeRegion(region: unknown): string {
  if (typeof region !== "string" || !region.trim()) return "ALL";
  const upper = region.trim().toUpperCase();
  if (upper in REGION_ALIASES) return REGION_ALIASES[upper];
  throw new Error(
    `不明なリージョン '${region}' です。ALL / JP1 / KR / EUW1 / NA1 のいずれかを指定してください。`
  );
}

async function resolveScope(
  context: PagesContext,
  patch?: string,
  region?: string
): Promise<{
  meta: MetaJson;
  activePatch: string;
  activeRegion: string;
  prefix: string;
}> {
  const meta = await fetchStaticJson<MetaJson>(context, "meta.json");
  let activePatch: string;
  if (patch && patch.trim()) {
    const req = patch.trim();
    if (!meta.patches.includes(req)) {
      throw new Error(
        `パッチ '${req}' は存在しません。利用可能: ${meta.patches.join(", ")}`
      );
    }
    activePatch = req;
  } else {
    if (!meta.latestPatch) {
      throw new Error("利用可能なパッチデータがありません。");
    }
    activePatch = meta.latestPatch;
  }

  const activeRegion = normalizeRegion(region);
  if (activeRegion === "ALL") {
    return { meta, activePatch, activeRegion: "ALL", prefix: activePatch };
  }

  const byPatch = meta.totalMatchesByPatchAndRegion?.[activePatch];
  if (byPatch) {
    if ((byPatch[activeRegion] ?? 0) <= 0) {
      const available = Object.entries(byPatch)
        .filter(([r, c]) => r !== "ALL" && c > 0)
        .map(([r]) => r);
      throw new Error(
        `パッチ '${activePatch}' にリージョン '${activeRegion}' のデータがありません。利用可能: ${available.join(", ")}`
      );
    }
    return {
      meta,
      activePatch,
      activeRegion,
      prefix: `${activePatch}/regions/${activeRegion}`,
    };
  }

  if (meta.region.toUpperCase() === activeRegion) {
    return { meta, activePatch, activeRegion, prefix: activePatch };
  }
  const available = meta.regions ?? [meta.region];
  if (!available.includes(activeRegion)) {
    throw new Error(
      `リージョン '${activeRegion}' のデータがありません。利用可能: ${available.join(", ")}`
    );
  }
  return {
    meta,
    activePatch,
    activeRegion,
    prefix: `${activePatch}/regions/${activeRegion}`,
  };
}

async function handleGetPatchOverview(
  context: PagesContext,
  args: Record<string, unknown>
) {
  const patchArg = typeof args.patch === "string" ? args.patch : undefined;
  const regionArg = typeof args.region === "string" ? args.region : undefined;
  const { meta, activePatch, activeRegion } = await resolveScope(
    context,
    patchArg,
    regionArg
  );
  return {
    activePatch,
    activeRegion,
    latestPatch: meta.latestPatch,
    patches: meta.patches,
    totalMatchesByPatch: meta.totalMatchesByPatch,
    totalMatchesByPatchAndRegion: meta.totalMatchesByPatchAndRegion ?? {},
    generatedAt: meta.generatedAt,
    ddragonVersion: meta.ddragonVersion,
    region: meta.region,
    regions: meta.regions ?? [meta.region],
    tierFilter: meta.tierFilter,
    isSampleData: meta.isSampleData,
  };
}

async function handleGetTierList(
  context: PagesContext,
  args: Record<string, unknown>
) {
  const normRole = normalizeRole(args.role ?? "ALL");
  const sortBy = typeof args.sort_by === "string" ? args.sort_by : "tier";
  const minGames = typeof args.min_games === "number" ? args.min_games : 1;
  const excludeLowSample = args.exclude_low_sample === true;
  const limit = Math.max(1, Math.min(typeof args.limit === "number" ? args.limit : 20, 100));
  const patchArg = typeof args.patch === "string" ? args.patch : undefined;
  const regionArg = typeof args.region === "string" ? args.region : undefined;

  const { activeRegion, prefix } = await resolveScope(context, patchArg, regionArg);
  const [summary, assets] = await Promise.all([
    fetchStaticJson<SummaryJson>(context, `${prefix}/summary.json`),
    fetchStaticJson<AssetsJson>(context, "assets.json"),
  ]);

  const rows = summary.rows.filter(
    (r) =>
      (normRole === "ALL" || r.role === normRole) &&
      r.games >= minGames &&
      (!excludeLowSample || r.tier !== "?")
  );

  rows.sort((a, b) => {
    if (sortBy === "winRate") return b.winRate - a.winRate || b.games - a.games;
    if (sortBy === "pickRate") return b.pickRate - a.pickRate || b.winRate - a.winRate;
    if (sortBy === "banRate") return b.banRate - a.banRate || b.winRate - a.winRate;
    if (sortBy === "games") return b.games - a.games || b.winRate - a.winRate;
    return (
      TIER_RANK[b.tier] - TIER_RANK[a.tier] ||
      b.winRate - a.winRate ||
      b.games - a.games
    );
  });

  return {
    patch: summary.patch,
    region: summary.region ?? activeRegion,
    totalMatches: summary.totalMatches,
    role: normRole,
    sortBy,
    rows: rows.slice(0, limit).map((r) => {
      const champ = assets.champions[String(r.championId)];
      return {
        championId: r.championId,
        name: champ?.name ?? String(r.championId),
        key: champ?.key ?? "",
        role: r.role,
        tier: r.tier,
        winRate: r.winRate,
        pickRate: r.pickRate,
        banRate: r.banRate,
        games: r.games,
      };
    }),
  };
}

function round2(value: number): number {
  return Math.round(value * 100) / 100;
}

async function handleGetChampionBuild(
  context: PagesContext,
  args: Record<string, unknown>
) {
  const champQuery = typeof args.champion === "string" ? args.champion : "";
  if (!champQuery.trim()) {
    throw new Error("champion を指定してください。");
  }
  const roleArg = typeof args.role === "string" ? args.role : undefined;
  const vsOpponentArg =
    typeof args.vs_opponent === "string" && args.vs_opponent.trim()
      ? args.vs_opponent.trim()
      : undefined;
  const vsSortRaw = typeof args.vs_sort === "string" ? args.vs_sort.trim().toLowerCase() : "winrate";
  if (vsSortRaw !== "winrate" && vsSortRaw !== "pick") {
    throw new Error(`不明な vs_sort '${String(args.vs_sort)}' です。winrate / pick のいずれかを指定してください。`);
  }
  const vsSort: VsSortMode = vsSortRaw;
  const vsCompArg = typeof args.vs_comp === "string" ? args.vs_comp : undefined;
  const patchArg = typeof args.patch === "string" ? args.patch : undefined;
  const regionArg = typeof args.region === "string" ? args.region : undefined;

  const { activeRegion, prefix } = await resolveScope(context, patchArg, regionArg);
  const assets = await fetchStaticJson<AssetsJson>(context, "assets.json");
  const { id: champId, meta: champMeta } = resolveChampion(champQuery, assets.champions);
  const detail = await fetchStaticJson<ChampionDetailJson>(
    context,
    `${prefix}/champions/${champId}.json`
  );

  const requestedRole = roleArg ? normalizeRole(roleArg) : detail.defaultRole;
  const activeRole: Role =
    requestedRole !== "ALL" && detail.roles[requestedRole]
      ? requestedRole
      : detail.defaultRole;
  const rs = detail.roles[activeRole];
  if (!rs) {
    throw new Error(`${champMeta.name} の統計データがまだありません。`);
  }

  const fmtRunes = (list: RuneStat[]) =>
    list.map((r) => ({
      keystone: assets.runes[String(r.keystoneId)]?.name ?? String(r.keystoneId),
      primaryStyle:
        assets.runeTrees[String(r.primaryStyleId)]?.name ?? String(r.primaryStyleId),
      subStyle: assets.runeTrees[String(r.subStyleId)]?.name ?? String(r.subStyleId),
      winRate: round2(r.winRate),
      pickRate: round2(r.pickRate),
      games: r.games,
    }));

  const fmtSpells = (list: SpellStat[]) =>
    list.map((sp) => ({
      spells: sp.spellIds.map((sid) => assets.spells[String(sid)]?.name ?? String(sid)),
      winRate: round2(sp.winRate),
      pickRate: round2(sp.pickRate),
      games: sp.games,
    }));

  const fmtCores = (list: CoreBuildStat[]) =>
    list.map((cb) => ({
      items: cb.itemIds.map((iid) => assets.items[String(iid)]?.name ?? String(iid)),
      winRate: round2(cb.winRate),
      pickRate: round2(cb.pickRate),
      games: cb.games,
    }));

  const fmtItems = (list: ItemStat[]) =>
    list.map((it) => ({
      itemId: it.itemId,
      name: assets.items[String(it.itemId)]?.name ?? String(it.itemId),
      winRate: round2(it.winRate),
      pickRate: round2(it.pickRate),
      games: it.games,
    }));

  const { hardCounters: rankedWorst, easyMatchups: rankedBest } = rankMatchups(
    rs.matchups,
    rs.games,
    rs.winRate
  );

  const fmtMatchups = (list: typeof rankedWorst) =>
    list.slice(0, 5).map((m) => ({
      championId: m.opponentChampionId,
      name:
        assets.champions[String(m.opponentChampionId)]?.name ??
        String(m.opponentChampionId),
      winRate: round2(m.winRate),
      smoothedWinRate: round2(getSmoothedMatchupWinRate(m, rs.winRate)),
      games: m.games,
    }));

  const matchupBuildsMap = rs.matchupBuilds ?? {};
  let vsOpponentSection: Record<string, unknown> | undefined;
  if (vsOpponentArg) {
    const { id: oppId, meta: oppMeta } = resolveChampion(vsOpponentArg, assets.champions);
    const rawBuild = matchupBuildsMap[String(oppId)];
    const matchStat = rs.matchups.find((m) => m.opponentChampionId === oppId);
    const aiCounterTip =
      rs.aiGuide?.counterTips?.find((t) => t.opponentId === oppId)?.tip ?? null;

    if (rawBuild) {
      const view = decodeMatchupBuild(rawBuild, vsSort);
      const smoothedWr = matchStat
        ? getSmoothedMatchupWinRate(matchStat, rs.winRate)
        : ((view.wins + 10 * (rs.winRate / 100)) / (view.games + 10)) * 100;
      vsOpponentSection = {
        opponent: {
          championId: oppId,
          name: oppMeta.name,
          key: oppMeta.key,
        },
        games: view.games,
        wins: view.wins,
        winRate: round2(view.winRate),
        smoothedWinRate: round2(smoothedWr),
        lowSample: view.games < 30,
        sortBy: vsSort,
        hasBuildBreakdown: true,
        runes: fmtRunes(view.runes.slice(0, 4)),
        spells: fmtSpells(view.spells.slice(0, 4)),
        boots: fmtItems(view.boots.slice(0, 4)),
        coreBuilds: fmtCores(view.coreBuilds.slice(0, 5)),
        items: fmtItems(view.items.slice(0, 10)),
        aiCounterTip,
      };
    } else {
      vsOpponentSection = {
        opponent: {
          championId: oppId,
          name: oppMeta.name,
          key: oppMeta.key,
        },
        games: matchStat?.games ?? 0,
        wins: matchStat?.wins ?? 0,
        winRate: matchStat ? round2(matchStat.winRate) : null,
        smoothedWinRate: matchStat
          ? round2(getSmoothedMatchupWinRate(matchStat, rs.winRate))
          : null,
        lowSample: true,
        sortBy: vsSort,
        hasBuildBreakdown: false,
        runes: [],
        spells: [],
        boots: [],
        coreBuilds: [],
        items: [],
        aiCounterTip,
      };
    }
  }

  const vsCompBuilds = rs.vsCompBuilds ?? {};
  let vsCompBuildSection: Record<string, unknown> | undefined;
  if (vsCompArg) {
    const bucket = vsCompArg.trim().toLowerCase() as CompBucket;
    if (!(bucket in COMP_ADVICE)) {
      throw new Error(
        `不明な vs_comp '${vsCompArg}' です。heavy_ad / heavy_ap / tanky / assassin のいずれかを指定してください。`
      );
    }
    const bucketData = vsCompBuilds[bucket];
    vsCompBuildSection = bucketData
      ? {
          bucket,
          label: COMP_ADVICE[bucket].label,
          games: bucketData.games,
          winRate: bucketData.winRate,
          boots: fmtItems(bucketData.boots),
          items: fmtItems(bucketData.items),
        }
      : {
          bucket,
          label: COMP_ADVICE[bucket].label,
          games: 0,
          boots: [],
          items: [],
        };
  }

  const availableBuckets: Record<string, { games: number; winRate: number }> = {};
  for (const [k, v] of Object.entries(vsCompBuilds)) {
    if (v) availableBuckets[k] = { games: v.games, winRate: v.winRate };
  }

  const result: Record<string, unknown> = {
    championId: champId,
    name: champMeta.name,
    key: champMeta.key,
    patch: detail.patch,
    region: detail.region ?? activeRegion,
    role: activeRole,
    availableRoles: Object.keys(detail.roles),
    tier: rs.tier,
    winRate: rs.winRate,
    pickRate: rs.pickRate,
    banRate: detail.banRate,
    games: rs.games,
    kda: rs.kda,
    runes: fmtRunes(rs.runes.slice(0, 4)),
    spells: fmtSpells(rs.spells.slice(0, 4)),
    boots: fmtItems(rs.boots.slice(0, 4)),
    coreBuilds: fmtCores(rs.coreBuilds.slice(0, 5)),
    items: fmtItems(rs.items.slice(0, 10)),
    hardCounters: fmtMatchups(rankedWorst),
    favorableMatchups: fmtMatchups(rankedBest),
    availableMatchupBuildCount: Object.keys(matchupBuildsMap).length,
    availableVsCompBuckets: availableBuckets,
  };

  if (vsOpponentSection) {
    result.vsOpponentBuild = vsOpponentSection;
  }

  if (vsCompBuildSection) {
    result.vsCompBuild = vsCompBuildSection;
  }

  if (rs.aiGuide) {
    result.aiGuide = rs.aiGuide;
  }

  if ((activeRole === "BOTTOM" || activeRole === "UTILITY") && rs.synergies?.length) {
    result.botPartners = rs.synergies.slice(0, 6).map((s) => ({
      championId: s.partnerId,
      name: assets.champions[String(s.partnerId)]?.name ?? String(s.partnerId),
      winRate: s.winRate,
      synergyDelta: s.synergyDelta,
      games: s.games,
    }));
  }

  return result;
}

async function handleGetBotLaneSynergies(
  context: PagesContext,
  args: Record<string, unknown>
) {
  const champArg = typeof args.champion === "string" ? args.champion : undefined;
  const minGames = typeof args.min_games === "number" ? args.min_games : 1;
  const sortBy = typeof args.sort_by === "string" ? args.sort_by : "smoothedWinRate";
  const limit = Math.max(1, Math.min(typeof args.limit === "number" ? args.limit : 15, 50));
  const patchArg = typeof args.patch === "string" ? args.patch : undefined;
  const regionArg = typeof args.region === "string" ? args.region : undefined;

  const { activeRegion, prefix } = await resolveScope(context, patchArg, regionArg);
  const [botDuos, assets] = await Promise.all([
    fetchStaticJson<BotDuosJson>(context, `${prefix}/bot_duos.json`),
    fetchStaticJson<AssetsJson>(context, "assets.json"),
  ]);

  let filterId: number | null = null;
  if (champArg && champArg.trim()) {
    filterId = resolveChampion(champArg, assets.champions).id;
  }

  const duos = botDuos.duos.filter(
    (d) =>
      d.games >= minGames &&
      (filterId === null || d.adcId === filterId || d.supId === filterId)
  );

  duos.sort((a, b) => {
    if (sortBy === "synergyDelta") return b.synergyDelta - a.synergyDelta || b.games - a.games;
    if (sortBy === "winRate") return b.winRate - a.winRate || b.games - a.games;
    if (sortBy === "games") return b.games - a.games || b.smoothedWinRate - a.smoothedWinRate;
    return b.smoothedWinRate - a.smoothedWinRate || b.games - a.games;
  });

  return {
    patch: botDuos.patch,
    region: botDuos.region ?? activeRegion,
    totalMatches: botDuos.totalMatches,
    filterChampionId: filterId,
    duos: duos.slice(0, limit).map((d) => ({
      adc: {
        championId: d.adcId,
        name: assets.champions[String(d.adcId)]?.name ?? String(d.adcId),
      },
      sup: {
        championId: d.supId,
        name: assets.champions[String(d.supId)]?.name ?? String(d.supId),
      },
      smoothedWinRate: d.smoothedWinRate,
      synergyDelta: d.synergyDelta,
      winRate: d.winRate,
      pickRate: d.pickRate,
      games: d.games,
    })),
  };
}

function parseStringArray(raw: unknown): string[] {
  return Array.isArray(raw)
    ? raw.filter((x): x is string => typeof x === "string" && x.trim().length > 0)
    : [];
}

async function handleRecommendDraftPick(
  context: PagesContext,
  args: Record<string, unknown>
) {
  const normRole = normalizeRole(args.role);
  if (normRole === "ALL") {
    throw new Error(
      "recommend_draft_pick には具体的なロール（TOP / JG / MID / BOT / SUP）を指定してください。"
    );
  }
  const enemyInputs = parseStringArray(args.enemies);
  const allyInputs = parseStringArray(args.allies);
  const banInputs = parseStringArray(args.bans);
  const poolInputs = parseStringArray(args.champion_pool);
  const limit = Math.max(1, Math.min(typeof args.limit === "number" ? args.limit : 10, 25));
  const patchArg = typeof args.patch === "string" ? args.patch : undefined;
  const regionArg = typeof args.region === "string" ? args.region : undefined;

  const { activeRegion, prefix } = await resolveScope(context, patchArg, regionArg);
  const [matrix, assets] = await Promise.all([
    fetchStaticJson<DraftMatrixJson>(context, `${prefix}/draft_matrix.json`),
    fetchStaticJson<AssetsJson>(context, "assets.json"),
  ]);

  const resolvedEnemies = enemyInputs.map((q) => resolveChampion(q, assets.champions));
  const resolvedAllies = allyInputs.map((q) => resolveChampion(q, assets.champions));
  const resolvedBans = banInputs.map((q) => resolveChampion(q, assets.champions));
  const resolvedPool = poolInputs.map((q) => resolveChampion(q, assets.champions));

  const enemyIds = resolvedEnemies.map((x) => x.id);
  const allyIds = resolvedAllies.map((x) => x.id);
  const banIds = resolvedBans.map((x) => x.id);
  const poolSet = new Set(resolvedPool.map((x) => x.id));

  const buckets = computeActiveBuckets(enemyIds, assets.champions);
  const allyDiagnosis = computeAllyDiagnosis(allyIds, normRole, assets.champions);
  const roleShareByChamp = computeRoleShareByChamp(matrix, normRole);
  const estimatedLaneOpponents = estimateLaneOpponents(
    enemyIds,
    roleShareByChamp,
    assets.champions
  );

  const scored = computeRecommendations({
    matrix,
    myRole: normRole,
    enemyIds,
    allyIds,
    banIds,
    onlyPinned: poolSet.size > 0,
    pinnedSet: poolSet,
    roleShareByChamp,
    allyDiagnosis,
    champions: assets.champions,
    limit,
  });

  const recommendations = scored.map(({ entry, estimatedWr, delta, compTags, evidence }) => {
    const meta = assets.champions[String(entry.championId)];
    return {
      championId: entry.championId,
      name: meta?.name ?? String(entry.championId),
      key: meta?.key ?? "",
      tier: entry.tier,
      estimatedWinRate: round2(estimatedWr),
      compDelta: round2(delta),
      baseWinRate: entry.winRate,
      games: entry.games,
      compTags,
      evidence,
    };
  });

  return {
    patch: matrix.patch,
    region: matrix.region ?? activeRegion,
    totalMatches: matrix.totalMatches,
    role: normRole,
    enemies: resolvedEnemies.map(({ id, meta }) => ({ championId: id, name: meta.name })),
    allies: resolvedAllies.map(({ id, meta }) => ({ championId: id, name: meta.name })),
    bans: resolvedBans.map(({ id, meta }) => ({ championId: id, name: meta.name })),
    championPool: resolvedPool.map(({ id, meta }) => ({ championId: id, name: meta.name })),
    estimatedLaneOpponents: estimatedLaneOpponents.map((o) => ({
      championId: o.id,
      name: o.name,
      roleSharePct: round2(o.share * 100),
    })),
    enemyCompDiagnosis: buckets.map((b) => ({ bucket: b, ...COMP_ADVICE[b] })),
    allyCompDiagnosis: allyDiagnosis.flags.map((f) => ({
      id: f.id,
      label: f.label,
      tip: f.tip,
    })),
    recommendations,
  };
}

async function dispatchTool(
  context: PagesContext,
  name: string,
  args: Record<string, unknown>
): Promise<unknown> {
  switch (name) {
    case "get_patch_overview":
      return handleGetPatchOverview(context, args);
    case "get_tier_list":
      return handleGetTierList(context, args);
    case "get_champion_build":
      return handleGetChampionBuild(context, args);
    case "get_bot_lane_synergies":
      return handleGetBotLaneSynergies(context, args);
    case "recommend_draft_pick":
      return handleRecommendDraftPick(context, args);
    default:
      throw new Error(`Unknown tool: ${name}`);
  }
}

async function handleJsonRpcMessage(
  context: PagesContext,
  msg: JsonRpcRequest
): Promise<Record<string, unknown> | null> {
  // Notifications / responses have no id -> no JSON-RPC reply
  if (msg.id === undefined) {
    return null;
  }

  const id = msg.id;
  const method = msg.method ?? "";
  const params = msg.params ?? {};

  try {
    if (method === "initialize") {
      const requestedVersion =
        typeof params.protocolVersion === "string" ? params.protocolVersion : "";
      const negotiatedVersion = SUPPORTED_PROTOCOL_VERSIONS.includes(requestedVersion)
        ? requestedVersion
        : "2025-03-26";
      return {
        jsonrpc: "2.0",
        id,
        result: {
          protocolVersion: negotiatedVersion,
          capabilities: {
            tools: { listChanged: false },
          },
          serverInfo: {
            name: "lol-stats-jp",
            version: "1.0.0",
          },
          instructions:
            "Multi-region (JP1/KR/EUW1/NA1) Emerald+ League of Legends pre-game statistics server hosted on Cloudflare Pages Functions. Supports tier lists, champion builds, head-to-head vs_opponent matchup builds, anti-comp builds, bot synergies, and full draft recommendations with bans and champion pool filtering.",
        },
      };
    }

    if (method === "ping") {
      return { jsonrpc: "2.0", id, result: {} };
    }

    if (method === "tools/list") {
      return { jsonrpc: "2.0", id, result: { tools: TOOL_DEFINITIONS } };
    }

    if (method === "resources/list") {
      return { jsonrpc: "2.0", id, result: { resources: [] } };
    }

    if (method === "prompts/list") {
      return { jsonrpc: "2.0", id, result: { prompts: [] } };
    }

    if (method === "tools/call") {
      const toolName = typeof params.name === "string" ? params.name : "";
      const toolArgs =
        params.arguments && typeof params.arguments === "object"
          ? (params.arguments as Record<string, unknown>)
          : {};
      try {
        const result = await dispatchTool(context, toolName, toolArgs);
        return {
          jsonrpc: "2.0",
          id,
          result: {
            content: [{ type: "text", text: JSON.stringify(result, null, 2) }],
            isError: false,
          },
        };
      } catch (toolErr) {
        const message =
          toolErr instanceof Error ? toolErr.message : "Tool execution error";
        return {
          jsonrpc: "2.0",
          id,
          result: {
            content: [{ type: "text", text: message }],
            isError: true,
          },
        };
      }
    }

    return {
      jsonrpc: "2.0",
      id,
      error: { code: -32601, message: `Method not found: ${method}` },
    };
  } catch (err) {
    return {
      jsonrpc: "2.0",
      id,
      error: {
        code: -32603,
        message: err instanceof Error ? err.message : "Internal error",
      },
    };
  }
}

export const onRequest = async (context: PagesContext): Promise<Response> => {
  const { method } = context.request;

  if (method === "OPTIONS") {
    return new Response(null, { status: 204, headers: CORS_HEADERS });
  }

  if (method === "DELETE") {
    return new Response(null, { status: 204, headers: CORS_HEADERS });
  }

  if (method === "GET") {
    return new Response(
      JSON.stringify({
        name: "lol-stats-jp",
        transport: "streamable-http",
        endpoint: "POST /mcp",
      }),
      {
        status: 405,
        headers: {
          ...CORS_HEADERS,
          Allow: "POST, OPTIONS, DELETE",
          "Content-Type": "application/json; charset=utf-8",
        },
      }
    );
  }

  if (method !== "POST") {
    return new Response(null, {
      status: 405,
      headers: { ...CORS_HEADERS, Allow: "POST, OPTIONS, DELETE" },
    });
  }

  let body: unknown;
  try {
    body = await context.request.json();
  } catch {
    return new Response(
      JSON.stringify({
        jsonrpc: "2.0",
        id: null,
        error: { code: -32700, message: "Parse error" },
      }),
      {
        status: 400,
        headers: {
          ...CORS_HEADERS,
          "Content-Type": "application/json; charset=utf-8",
        },
      }
    );
  }

  if (Array.isArray(body)) {
    const replies = (
      await Promise.all(
        body.map((item) => handleJsonRpcMessage(context, item as JsonRpcRequest))
      )
    ).filter((r): r is Record<string, unknown> => r !== null);

    if (replies.length === 0) {
      return new Response(null, { status: 202, headers: CORS_HEADERS });
    }
    return new Response(JSON.stringify(replies), {
      status: 200,
      headers: {
        ...CORS_HEADERS,
        "Content-Type": "application/json; charset=utf-8",
      },
    });
  }

  const reply = await handleJsonRpcMessage(context, body as JsonRpcRequest);
  if (reply === null) {
    return new Response(null, { status: 202, headers: CORS_HEADERS });
  }

  return new Response(JSON.stringify(reply), {
    status: 200,
    headers: {
      ...CORS_HEADERS,
      "Content-Type": "application/json; charset=utf-8",
    },
  });
};
