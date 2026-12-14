export type Role = "TOP" | "JUNGLE" | "MIDDLE" | "BOTTOM" | "UTILITY";
export type RoleFilterValue = Role | "ALL";
export type Tier = "S+" | "S" | "A" | "B" | "C" | "D";

export interface MetaJson {
  generatedAt: string;
  latestPatch: string | null;
  patches: string[];
  totalMatchesByPatch: Record<string, number>;
  ddragonVersion: string;
  region: string;
  tierFilter: string;
  isSampleData: boolean;
}

export interface ChampionAsset {
  key: string;
  name: string;
  title: string;
  image: string;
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
}

export interface ChampionDetailJson {
  championId: number;
  patch: string;
  banRate: number;
  defaultRole: Role;
  roles: Partial<Record<Role, RoleStats>>;
}
