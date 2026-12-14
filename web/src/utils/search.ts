import type { Role, RoleFilterValue, Tier } from "../types/stats";

export const ALL_ROLES: Role[] = ["TOP", "JUNGLE", "MIDDLE", "BOTTOM", "UTILITY"];

export const ROLE_SHORT_LABELS: Record<RoleFilterValue, string> = {
  ALL: "ALL",
  TOP: "TOP",
  JUNGLE: "JG",
  MIDDLE: "MID",
  BOTTOM: "BOT",
  UTILITY: "SUP",
};

export const ROLE_JA_LABELS: Record<Role, string> = {
  TOP: "トップ",
  JUNGLE: "ジャングル",
  MIDDLE: "ミッド",
  BOTTOM: "ボット",
  UTILITY: "サポート",
};

export function normalizeSearchText(input: string): string {
  return input
    .trim()
    .replace(/[\u3041-\u3096]/g, (ch) => String.fromCharCode(ch.charCodeAt(0) + 0x60))
    .toLowerCase()
    .replace(/[\s・'’\-_.]/g, "");
}

export function matchesChampion(query: string, name: string, key: string): boolean {
  const normQuery = normalizeSearchText(query);
  if (!normQuery) return true;
  return (
    normalizeSearchText(name).includes(normQuery) ||
    normalizeSearchText(key).includes(normQuery)
  );
}

export function championIconUrl(version: string, image: string): string {
  return `https://ddragon.leagueoflegends.com/cdn/${version}/img/champion/${image}`;
}

export function itemIconUrl(version: string, itemId: number): string {
  return `https://ddragon.leagueoflegends.com/cdn/${version}/img/item/${itemId}.png`;
}

export function spellIconUrl(version: string, image: string): string {
  return `https://ddragon.leagueoflegends.com/cdn/${version}/img/spell/${image}`;
}

export function runeIconUrl(icon: string): string {
  return `https://ddragon.leagueoflegends.com/cdn/img/${icon}`;
}

export function tierBadgeClass(tier: Tier): string {
  switch (tier) {
    case "S+":
      return "bg-amber-500/20 text-amber-300 border-amber-400/50";
    case "S":
      return "bg-sky-500/20 text-sky-300 border-sky-400/40";
    case "A":
      return "bg-emerald-500/20 text-emerald-300 border-emerald-400/40";
    case "B":
      return "bg-slate-700/60 text-slate-200 border-slate-600";
    case "C":
      return "bg-orange-500/15 text-orange-300 border-orange-500/30";
    case "D":
      return "bg-rose-500/15 text-rose-300 border-rose-500/30";
  }
}

export function winRateTextClass(winRate: number): string {
  if (winRate >= 52.0) return "text-sky-400 font-semibold";
  if (winRate >= 50.0) return "text-emerald-400 font-medium";
  if (winRate >= 48.5) return "text-slate-200";
  return "text-rose-400";
}

export function formatRelativeTime(isoDate: string): string {
  const ts = Date.parse(isoDate);
  if (Number.isNaN(ts)) return isoDate;
  const diffMin = Math.max(0, Math.floor((Date.now() - ts) / 60000));
  if (diffMin < 1) return "たった今";
  if (diffMin < 60) return `${diffMin}分前`;
  const diffHr = Math.floor(diffMin / 60);
  if (diffHr < 24) return `${diffHr}時間前`;
  const diffDay = Math.floor(diffHr / 24);
  return `${diffDay}日前`;
}
