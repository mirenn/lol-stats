import type {
  AssetsJson,
  BotDuosJson,
  ChampionAsset,
  ChampionDetailJson,
  CompBucket,
  DraftMatrixJson,
  ItemStat,
  MetaJson,
  PairRecord,
  Role,
  SummaryJson,
  Tier,
} from "../src/types/stats";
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
      "Get runes, summoner spells, boots, 2-core builds, completed items, matchups, bot partners, and optional vs_comp (heavy_ad/heavy_ap/tanky/assassin) builds for a champion.",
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
      "Diagnose an enemy team composition and recommend counter-picks for the requested role based on lane, enemy-team, and ally synergy stats.",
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
  const limit = Math.max(1, Math.min(typeof args.limit === "number" ? args.limit : 20, 100));
  const patchArg = typeof args.patch === "string" ? args.patch : undefined;
  const regionArg = typeof args.region === "string" ? args.region : undefined;

  const { activeRegion, prefix } = await resolveScope(context, patchArg, regionArg);
  const [summary, assets] = await Promise.all([
    fetchStaticJson<SummaryJson>(context, `${prefix}/summary.json`),
    fetchStaticJson<AssetsJson>(context, "assets.json"),
  ]);

  const rows = summary.rows.filter(
    (r) => (normRole === "ALL" || r.role === normRole) && r.games >= minGames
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

async function handleGetChampionBuild(
  context: PagesContext,
  args: Record<string, unknown>
) {
  const champQuery = typeof args.champion === "string" ? args.champion : "";
  if (!champQuery.trim()) {
    throw new Error("champion を指定してください。");
  }
  const roleArg = typeof args.role === "string" ? args.role : undefined;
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

  const fmtItems = (list: ItemStat[]) =>
    list.map((it) => ({
      itemId: it.itemId,
      name: assets.items[String(it.itemId)]?.name ?? String(it.itemId),
      winRate: it.winRate,
      pickRate: it.pickRate,
      games: it.games,
    }));

  const byWorst = [...rs.matchups].sort(
    (a, b) => a.winRate - b.winRate || b.games - a.games
  );
  const byBest = [...rs.matchups].sort(
    (a, b) => b.winRate - a.winRate || b.games - a.games
  );

  const fmtMatchups = (list: typeof byWorst) =>
    list.slice(0, 5).map((m) => ({
      championId: m.opponentChampionId,
      name:
        assets.champions[String(m.opponentChampionId)]?.name ??
        String(m.opponentChampionId),
      winRate: m.winRate,
      games: m.games,
    }));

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
    runes: rs.runes.slice(0, 4).map((r) => ({
      keystone: assets.runes[String(r.keystoneId)]?.name ?? String(r.keystoneId),
      primaryStyle:
        assets.runeTrees[String(r.primaryStyleId)]?.name ?? String(r.primaryStyleId),
      subStyle: assets.runeTrees[String(r.subStyleId)]?.name ?? String(r.subStyleId),
      winRate: r.winRate,
      pickRate: r.pickRate,
      games: r.games,
    })),
    spells: rs.spells.slice(0, 4).map((sp) => ({
      spells: sp.spellIds.map((sid) => assets.spells[String(sid)]?.name ?? String(sid)),
      winRate: sp.winRate,
      pickRate: sp.pickRate,
      games: sp.games,
    })),
    boots: fmtItems(rs.boots.slice(0, 4)),
    coreBuilds: rs.coreBuilds.slice(0, 5).map((cb) => ({
      items: cb.itemIds.map((iid) => assets.items[String(iid)]?.name ?? String(iid)),
      winRate: cb.winRate,
      pickRate: cb.pickRate,
      games: cb.games,
    })),
    items: fmtItems(rs.items.slice(0, 10)),
    hardCounters: fmtMatchups(byWorst),
    favorableMatchups: fmtMatchups(byBest),
    availableVsCompBuckets: availableBuckets,
  };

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

function toPairMap(records: PairRecord[]): Map<number, [number, number]> {
  const map = new Map<number, [number, number]>();
  for (const [id, g, w] of records) {
    map.set(id, [g, w]);
  }
  return map;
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
  const enemyInputs = Array.isArray(args.enemies)
    ? args.enemies.filter((x): x is string => typeof x === "string" && x.trim().length > 0)
    : [];
  const allyInputs = Array.isArray(args.allies)
    ? args.allies.filter((x): x is string => typeof x === "string" && x.trim().length > 0)
    : [];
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
  const excluded = new Set([
    ...resolvedEnemies.map((x) => x.id),
    ...resolvedAllies.map((x) => x.id),
  ]);

  let adCount = 0;
  let apCount = 0;
  let tankCount = 0;
  let assassinCount = 0;
  for (const { meta } of resolvedEnemies) {
    if (meta.damageType === "AD") adCount += 1;
    else if (meta.damageType === "AP") apCount += 1;
    if (meta.isTank) tankCount += 1;
    if (meta.isAssassin) assassinCount += 1;
  }

  const buckets: CompBucket[] = [];
  if (adCount >= 4 || (resolvedEnemies.length >= 3 && adCount >= 3 && apCount === 0)) {
    buckets.push("heavy_ad");
  }
  if (apCount >= 3 || (resolvedEnemies.length >= 3 && apCount >= 2 && adCount === 0)) {
    buckets.push("heavy_ap");
  }
  if (tankCount >= 2) buckets.push("tanky");
  if (assassinCount >= 2) buckets.push("assassin");

  const allyWeight = normRole === "BOTTOM" || normRole === "UTILITY" ? 1.3 : 0.8;
  const scored = matrix.entries
    .filter((e) => e.role === normRole && !excluded.has(e.championId))
    .map((entry) => {
      const baseWr = (entry.wins + 8 * 0.5) / (entry.games + 8);
      const laneMap = toPairMap(entry.vsLane);
      const enemyMap = toPairMap(entry.vsEnemy);
      const allyMap = toPairMap(entry.withAlly);

      let weightedLift = 0;
      const evidence: string[] = [];

      for (const { id: eid, meta: emeta } of resolvedEnemies) {
        const laneRec = laneMap.get(eid);
        if (laneRec) {
          const [g, w] = laneRec;
          weightedLift += ((w + 4 * baseWr) / (g + 4) - baseWr) * 1.6;
          evidence.push(`対面 ${emeta.name} ${w}勝${g - w}敗`);
        }
        const enemyRec = enemyMap.get(eid);
        if (enemyRec) {
          const [g, w] = enemyRec;
          weightedLift += ((w + 4 * baseWr) / (g + 4) - baseWr) * 1.0;
          if (!laneRec && g >= 2) {
            evidence.push(`vs ${emeta.name} ${w}勝${g - w}敗`);
          }
        }
      }

      for (const { id: aid, meta: ameta } of resolvedAllies) {
        const allyRec = allyMap.get(aid);
        if (allyRec) {
          const [g, w] = allyRec;
          weightedLift += ((w + 4 * baseWr) / (g + 4) - baseWr) * allyWeight;
          evidence.push(`味方 ${ameta.name} ${w}勝${g - w}敗`);
        }
      }

      const estWr = Math.min(0.9, Math.max(0.1, baseWr + weightedLift)) * 100;
      const compDelta = estWr - baseWr * 100;
      const meta = assets.champions[String(entry.championId)];

      return {
        championId: entry.championId,
        name: meta?.name ?? String(entry.championId),
        key: meta?.key ?? "",
        tier: entry.tier,
        estimatedWinRate: Math.round(estWr * 100) / 100,
        compDelta: Math.round(compDelta * 100) / 100,
        baseWinRate: entry.winRate,
        games: entry.games,
        evidence: evidence.slice(0, 5),
      };
    });

  scored.sort((a, b) => b.estimatedWinRate - a.estimatedWinRate || b.games - a.games);

  return {
    patch: matrix.patch,
    region: matrix.region ?? activeRegion,
    totalMatches: matrix.totalMatches,
    role: normRole,
    enemies: resolvedEnemies.map(({ id, meta }) => ({ championId: id, name: meta.name })),
    allies: resolvedAllies.map(({ id, meta }) => ({ championId: id, name: meta.name })),
    enemyCompDiagnosis: buckets.map((b) => ({ bucket: b, ...COMP_ADVICE[b] })),
    recommendations: scored.slice(0, limit),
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
            "Multi-region (JP1/KR/EUW1/NA1) Emerald+ League of Legends pre-game statistics server hosted on Cloudflare Pages Functions.",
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
