export type Role = "TOP" | "JUNGLE" | "MIDDLE" | "BOTTOM" | "UTILITY";
export type RoleFilterValue = Role | "ALL";
/** "?" = sample too small (role pick rate below threshold) to assign a reliable tier. */
export type Tier = "S+" | "S" | "A" | "B" | "C" | "D" | "?";
export type CompBucket = "heavy_ad" | "heavy_ap" | "tanky" | "assassin";

export interface MetaJson {
  generatedAt: string;
  latestPatch: string | null;
  patches: string[];
  totalMatchesByPatch: Record<string, number>;
  totalMatchesByPatchAndRegion?: Record<string, Record<string, number>>;
  ddragonVersion: string;
  region: string;
  regions?: string[];
  tierFilter: string;
  isSampleData: boolean;
}

export interface ChampionAsset {
  key: string;
  name: string;
  title: string;
  image: string;
  tags?: string[];
  damageType?: "AD" | "AP" | "MIXED";
  isTank?: boolean;
  isAssassin?: boolean;
}

export interface ItemAsset {
  name: string;
  isBoots: boolean;
  isCompleted: boolean;
}

export interface RuneAsset {
  name: string;
  icon: string;
  treeId?: string;
}

export interface SpellAsset {
  name: string;
  key: string;
  image: string;
}

export interface AssetsJson {
  version: string;
  champions: Record<string, ChampionAsset>;
  items: Record<string, ItemAsset>;
  runes: Record<string, RuneAsset>;
  runeTrees: Record<string, RuneAsset>;
  spells: Record<string, SpellAsset>;
}

export interface SummaryRow {
  championId: number;
  role: Role;
  tier: Tier;
  games: number;
  wins: number;
  winRate: number;
  pickRate: number;
  banRate: number;
}

export interface SummaryJson {
  patch: string;
  region?: string;
  totalMatches: number;
  rows: SummaryRow[];
}

export interface RuneStat {
  keystoneId: number;
  primaryStyleId: number;
  subStyleId: number;
  games: number;
  wins: number;
  winRate: number;
  pickRate: number;
}

export interface SpellStat {
  spellIds: [number, number];
  games: number;
  wins: number;
  winRate: number;
  pickRate: number;
}

export interface ItemStat {
  itemId: number;
  games: number;
  wins: number;
  winRate: number;
  pickRate: number;
}

export interface CoreBuildStat {
  itemIds: [number, number];
  games: number;
  wins: number;
  winRate: number;
  pickRate: number;
}

export interface MatchupStat {
  opponentChampionId: number;
  games: number;
  wins: number;
  winRate: number;
  pickRate: number;
  smoothedWinRate?: number;
}

export interface SynergyPartnerStat {
  partnerId: number;
  games: number;
  wins: number;
  winRate: number;
  pickRate: number;
  synergyDelta: number;
}

export interface VsCompBuildStat {
  games: number;
  wins: number;
  winRate: number;
  boots: ItemStat[];
  items: ItemStat[];
}

/**
 * Compact build breakdown for games against one specific lane opponent.
 * Each row is `[...key, games, wins]`.
 */
export interface MatchupBuildJson {
  g: number;
  w: number;
  r: [keystoneId: number, primaryStyleId: number, subStyleId: number, games: number, wins: number][];
  s: [spell1: number, spell2: number, games: number, wins: number][];
  b: [itemId: number, games: number, wins: number][];
  i: [itemId: number, games: number, wins: number][];
  c: [itemId1: number, itemId2: number, games: number, wins: number][];
}

export interface AiMatchupTip {
  opponentId: number;
  opponentName: string;
  tip: string;
}

export interface AiChampionGuide {
  patch: string;
  model: string;
  generatedAt: string;
  sampleGames: number;
  headline: string;
  powerSpikes: string[];
  laningPlan: string[];
  teamfightPlan: string[];
  buildTips: string;
  counterTips: AiMatchupTip[];
}

export interface RoleStats {
  games: number;
  wins: number;
  winRate: number;
  pickRate: number;
  tier: Tier;
  kda: {
    kills: number;
    deaths: number;
    assists: number;
  };
  runes: RuneStat[];
  spells: SpellStat[];
  boots: ItemStat[];
  coreBuilds: CoreBuildStat[];
  items: ItemStat[];
  matchups: MatchupStat[];
  matchupBuilds?: Record<string, MatchupBuildJson>;
  synergies?: SynergyPartnerStat[];
  vsCompBuilds?: Partial<Record<CompBucket, VsCompBuildStat>>;
  aiGuide?: AiChampionGuide;
}

export interface ChampionDetailJson {
  championId: number;
  patch: string;
  region?: string;
  banRate: number;
  defaultRole: Role;
  roles: Partial<Record<Role, RoleStats>>;
}

export interface BotDuoRow {
  adcId: number;
  supId: number;
  games: number;
  wins: number;
  winRate: number;
  pickRate: number;
  smoothedWinRate: number;
  synergyDelta: number;
}

export interface BotDuosJson {
  patch: string;
  region?: string;
  totalMatches: number;
  duos: BotDuoRow[];
}

export type PairRecord = [championId: number, games: number, wins: number];

export interface DraftMatrixEntry {
  championId: number;
  role: Role;
  games: number;
  wins: number;
  winRate: number;
  pickRate: number;
  tier: Tier;
  vsLane: PairRecord[];
  vsEnemy: PairRecord[];
  withAlly: PairRecord[];
}

export interface DraftMatrixJson {
  patch: string;
  region?: string;
  totalMatches: number;
  entries: DraftMatrixEntry[];
}
