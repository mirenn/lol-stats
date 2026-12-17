import type { ChampionAsset } from "../types/stats";

export type DamageType = "AD" | "AP" | "MIXED";
export type FrontlineTier = "tank" | "bruiser" | "backline";

export interface ChampionProfile {
  damageType: DamageType;
  frontlineTier: FrontlineTier;
  isTank: boolean;
  isAssassin: boolean;
}

/**
 * Overrides for Data Dragon's `info.attack`/`info.magic` misclassifications
 * (e.g., AP melee champions like Gwen/Mordekaiser having high attack ratings,
 * or AD casters like Qiyana/Ezreal/Corki).
 */
const DAMAGE_TYPE_OVERRIDES: Record<string, DamageType> = {
  // AP champions often flagged as AD/MIXED by DDragon
  Amumu: "AP",
  Aurora: "AP",
  Azir: "AP",
  Chogath: "AP",
  Diana: "AP",
  Fizz: "AP",
  Galio: "AP",
  Gragas: "AP",
  Gwen: "AP",
  Kennen: "AP",
  Lillia: "AP",
  Malphite: "AP",
  Maokai: "AP",
  Mordekaiser: "AP",
  Rumble: "AP",
  Seraphine: "AP",
  Singed: "AP",
  Sylas: "AP",
  Teemo: "AP",
  TwistedFate: "AP",
  Vex: "AP",
  Vladimir: "AP",
  Zac: "AP",

  // AD champions often flagged as AP/MIXED by DDragon
  Belveth: "AD",
  Corki: "AD",
  Ezreal: "AD",
  Qiyana: "AD",
  Smolder: "AD",

  // True hybrid / mixed damage threats
  Kaisa: "MIXED",
  Kayle: "MIXED",
  KogMaw: "MIXED",
  Jax: "MIXED",
  Varus: "MIXED",
};

const TANK_KEYS = new Set<string>([
  "Alistar",
  "Amumu",
  "Blitzcrank",
  "Braum",
  "Chogath",
  "DrMundo",
  "Galio",
  "KSante",
  "Leona",
  "Malphite",
  "Maokai",
  "Nautilus",
  "Nunu",
  "Ornn",
  "Poppy",
  "Rammus",
  "Rell",
  "Sejuani",
  "Shen",
  "Singed",
  "Sion",
  "Skarner",
  "TahmKench",
  "Taric",
  "Thresh",
  "Zac",
]);

const BRUISER_KEYS = new Set<string>([
  "Aatrox",
  "Ambessa",
  "Briar",
  "Camille",
  "Darius",
  "Fiora",
  "Garen",
  "Gnar",
  "Gragas",
  "Gwen",
  "Hecarim",
  "Illaoi",
  "Irelia",
  "JarvanIV",
  "Jax",
  "Kayn",
  "Kled",
  "LeeSin",
  "MonkeyKing",
  "Mordekaiser",
  "Nasus",
  "Nocturne",
  "Olaf",
  "Pantheon",
  "RekSai",
  "Renekton",
  "Rengar",
  "Riven",
  "Rumble",
  "Sett",
  "Shyvana",
  "Swain",
  "Sylas",
  "Trundle",
  "Tryndamere",
  "Udyr",
  "Urgot",
  "Vi",
  "Viego",
  "Volibear",
  "Warwick",
  "XinZhao",
  "Yasuo",
  "Yone",
  "Yorick",
  "Zaahen",
]);

export function getChampionProfile(champ: ChampionAsset): ChampionProfile {
  const tags = champ.tags ?? [];
  const key = champ.key;

  const damageType: DamageType =
    DAMAGE_TYPE_OVERRIDES[key] ?? champ.damageType ?? "MIXED";

  const isTank =
    TANK_KEYS.has(key) || (Boolean(champ.isTank) && !BRUISER_KEYS.has(key));
  const isAssassin = Boolean(champ.isAssassin) || tags.includes("Assassin");

  let frontlineTier: FrontlineTier = "backline";
  if (isTank) {
    frontlineTier = "tank";
  } else if (BRUISER_KEYS.has(key) || tags.includes("Fighter")) {
    frontlineTier = "bruiser";
  }

  return {
    damageType,
    frontlineTier,
    isTank,
    isAssassin,
  };
}
