import type {
  AssetsJson,
  CompBucket,
  DraftMatrixJson,
  PairRecord,
  Role,
} from "../../types/stats";
import { getChampionProfile } from "../../utils/championProfile";
import type {
  AllyDiagnosis,
  AllyDiagnosisFlag,
  DraftRecommendation,
  EstimatedLaneOpponent,
} from "./constants";

export function toPairMap(records: PairRecord[]): Map<number, [number, number]> {
  const map = new Map<number, [number, number]>();
  for (const [id, g, w] of records) {
    map.set(id, [g, w]);
  }
  return map;
}

export function computeActiveBuckets(
  enemyIds: number[],
  champions: AssetsJson["champions"]
): CompBucket[] {
  let adCount = 0;
  let apCount = 0;
  let tankCount = 0;
  let assassinCount = 0;
  for (const id of enemyIds) {
    const c = champions[String(id)];
    if (!c) continue;
    const prof = getChampionProfile(c);
    if (prof.damageType === "AD") adCount += 1;
    else if (prof.damageType === "AP") apCount += 1;
    if (prof.isTank) tankCount += 1;
    if (prof.isAssassin) assassinCount += 1;
  }

  const buckets: CompBucket[] = [];
  if (adCount >= 4 || (enemyIds.length >= 3 && adCount >= 3 && apCount === 0)) {
    buckets.push("heavy_ad");
  }
  if (apCount >= 3 || (enemyIds.length >= 3 && apCount >= 2 && adCount === 0)) {
    buckets.push("heavy_ap");
  }
  if (tankCount >= 2) {
    buckets.push("tanky");
  }
  if (assassinCount >= 2) {
    buckets.push("assassin");
  }
  return buckets;
}

export function computeAllyDiagnosis(
  allyIds: number[],
  myRole: Role,
  champions: AssetsJson["champions"]
): AllyDiagnosis {
  let adCount = 0;
  let apCount = 0;
  let tankCount = 0;
  let bruiserCount = 0;

  for (const id of allyIds) {
    const c = champions[String(id)];
    if (!c) continue;
    const prof = getChampionProfile(c);
    if (prof.damageType === "AD") adCount += 1;
    else if (prof.damageType === "AP") apCount += 1;
    if (prof.frontlineTier === "tank") tankCount += 1;
    else if (prof.frontlineTier === "bruiser") bruiserCount += 1;
  }

  const flags: AllyDiagnosisFlag[] = [];
  const needAp = allyIds.length >= 2 && apCount === 0 && adCount >= Math.min(3, allyIds.length);
  const needAd = allyIds.length >= 2 && adCount === 0 && apCount >= Math.min(3, allyIds.length);
  const needFrontline = allyIds.length >= 3 && tankCount === 0 && bruiserCount === 0;
  const needPureTank =
    allyIds.length >= 3 &&
    tankCount === 0 &&
    bruiserCount === 1 &&
    (myRole === "TOP" || myRole === "JUNGLE" || myRole === "UTILITY");

  if (needAp) {
    flags.push({
      id: "need_ap",
      label: "味方がAD偏重",
      tip: "APダメージ枠を出すと相手の物理防御固めを牽制できます。",
      badgeClass: "border-indigo-200 bg-indigo-50 text-indigo-800",
    });
  }
  if (needAd) {
    flags.push({
      id: "need_ad",
      label: "味方がAP偏重",
      tip: "ADダメージ枠を出すと相手の魔法防御固めを牽制できます。",
      badgeClass: "border-amber-200 bg-amber-50 text-amber-800",
    });
  }
  if (needFrontline) {
    flags.push({
      id: "need_frontline",
      label: "味方に前衛不在",
      tip: "タンク・前衛ファイターを補うと集団戦の立ち回りが安定します。",
      badgeClass: "border-emerald-200 bg-emerald-50 text-emerald-800",
    });
  } else if (needPureTank) {
    flags.push({
      id: "need_tank",
      label: "味方に純タンク不在",
      tip: "純タンクを補うとエンゲージと前線維持が安定します。",
      badgeClass: "border-teal-200 bg-teal-50 text-teal-800",
    });
  }

  return {
    adCount,
    apCount,
    tankCount,
    bruiserCount,
    needAp,
    needAd,
    needFrontline,
    needPureTank,
    flags,
  };
}

export function computeRoleShareByChamp(
  matrix: DraftMatrixJson | null,
  myRole: Role
): Map<number, number> {
  const shareMap = new Map<number, number>();
  if (!matrix) return shareMap;

  const totalGames = new Map<number, number>();
  const roleGames = new Map<number, number>();

  for (const entry of matrix.entries) {
    totalGames.set(entry.championId, (totalGames.get(entry.championId) ?? 0) + entry.games);
    if (entry.role === myRole) {
      roleGames.set(entry.championId, (roleGames.get(entry.championId) ?? 0) + entry.games);
    }
  }

  for (const [id, total] of totalGames.entries()) {
    const rGames = roleGames.get(id) ?? 0;
    shareMap.set(id, total > 0 ? rGames / total : 0);
  }
  return shareMap;
}

export function estimateLaneOpponents(
  enemyIds: number[],
  roleShareByChamp: Map<number, number>,
  champions: AssetsJson["champions"]
): EstimatedLaneOpponent[] {
  const ranked = enemyIds
    .map((id) => ({
      id,
      name: champions[String(id)]?.name ?? String(id),
      share: roleShareByChamp.get(id) ?? 0,
    }))
    .sort((a, b) => b.share - a.share);

  const strong = ranked.filter((x) => x.share >= 0.25);
  if (strong.length > 0) return strong;
  if (ranked.length > 0 && ranked[0].share >= 0.1) return [ranked[0]];
  return [];
}

export function computeRecommendations(params: {
  matrix: DraftMatrixJson | null;
  myRole: Role;
  enemyIds: number[];
  allyIds: number[];
  banIds: number[];
  onlyPinned: boolean;
  pinnedSet: Set<number>;
  roleShareByChamp: Map<number, number>;
  allyDiagnosis: AllyDiagnosis;
  champions: AssetsJson["champions"];
  limit?: number;
}): DraftRecommendation[] {
  const {
    matrix,
    myRole,
    enemyIds,
    allyIds,
    banIds,
    onlyPinned,
    pinnedSet,
    roleShareByChamp,
    allyDiagnosis,
    champions,
    limit = 12,
  } = params;

  if (!matrix) return [];
  const excluded = new Set([...enemyIds, ...allyIds, ...banIds]);
  const allyWeight = myRole === "BOTTOM" || myRole === "UTILITY" ? 1.3 : 0.8;
  const maxEnemyRoleShare = Math.max(
    0,
    ...enemyIds.map((id) => roleShareByChamp.get(id) ?? 0)
  );

  const scored = matrix.entries
    .filter((e) => e.role === myRole && !excluded.has(e.championId))
    .map((entry) => {
      const baseWr = (entry.wins + 8 * 0.5) / (entry.games + 8);
      const laneMap = toPairMap(entry.vsLane);
      const enemyMap = toPairMap(entry.vsEnemy);
      const allyMap = toPairMap(entry.withAlly);

      let weightedLift = 0;
      const evidence: string[] = [];

      for (const eId of enemyIds) {
        const eName = champions[String(eId)]?.name ?? String(eId);
        const enemyShare = roleShareByChamp.get(eId) ?? 0;
        const laneRec = laneMap.get(eId);
        const teamRec = enemyMap.get(eId);

        if (laneRec) {
          const [g, w] = laneRec;
          const lift = (w + 4 * baseWr) / (g + 4) - baseWr;
          const laneFactor =
            enemyShare >= 0.08 && maxEnemyRoleShare > 0
              ? Math.min(1.0, Math.max(0.2, enemyShare / maxEnemyRoleShare))
              : 0.25;
          weightedLift += lift * (1.8 * laneFactor);
          if (enemyShare >= 0.2 || !teamRec) {
            evidence.push(`対面 ${eName} ${w}勝${g - w}敗`);
          }
        }
        if (teamRec) {
          const [g, w] = teamRec;
          const lift = (w + 4 * baseWr) / (g + 4) - baseWr;
          weightedLift += lift * 1.0;
          if ((!laneRec || enemyShare < 0.2) && g >= 2) {
            evidence.push(`vs ${eName} ${w}勝${g - w}敗`);
          }
        }
      }

      for (const aId of allyIds) {
        const aName = champions[String(aId)]?.name ?? String(aId);
        const allyRec = allyMap.get(aId);
        if (allyRec) {
          const [g, w] = allyRec;
          const lift = (w + 4 * baseWr) / (g + 4) - baseWr;
          weightedLift += lift * allyWeight;
          evidence.push(`味方 ${aName} ${w}勝${g - w}敗`);
        }
      }

      let compBonus = 0;
      const compTags: string[] = [];
      const candAsset = champions[String(entry.championId)];
      if (candAsset) {
        const candProfile = getChampionProfile(candAsset);
        if (allyDiagnosis.needAp) {
          if (candProfile.damageType === "AP") {
            compBonus += 0.015;
            compTags.push("AP補完");
          } else if (candProfile.damageType === "MIXED") {
            compBonus += 0.006;
            compTags.push("混合火力");
          }
        }
        if (allyDiagnosis.needAd) {
          if (candProfile.damageType === "AD") {
            compBonus += 0.015;
            compTags.push("AD補完");
          } else if (candProfile.damageType === "MIXED") {
            compBonus += 0.006;
            compTags.push("混合火力");
          }
        }
        if (allyDiagnosis.needFrontline) {
          if (candProfile.frontlineTier === "tank") {
            compBonus += 0.015;
            compTags.push("前衛タンク補完");
          } else if (candProfile.frontlineTier === "bruiser") {
            compBonus += 0.008;
            compTags.push("前衛補完");
          }
        } else if (allyDiagnosis.needPureTank && candProfile.frontlineTier === "tank") {
          compBonus += 0.009;
          compTags.push("タンク補完");
        }
      }

      const estimatedWr =
        Math.min(0.9, Math.max(0.1, baseWr + weightedLift + compBonus)) * 100;
      const delta = estimatedWr - baseWr * 100;
      return {
        entry,
        estimatedWr,
        delta,
        compTags,
        evidence: evidence.slice(0, 4),
      };
    });

  scored.sort(
    (a, b) =>
      b.estimatedWr - a.estimatedWr || b.entry.games - a.entry.games
  );

  const filtered =
    onlyPinned && pinnedSet.size > 0
      ? scored.filter((item) => pinnedSet.has(item.entry.championId))
      : scored;

  return filtered.slice(0, limit);
}
