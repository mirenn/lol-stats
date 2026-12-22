const REPLAY = __REPLAY_JSON__;
const DDRAGON_VER = "__DDRAGON_VER__";
const AUTO_ASSETS_BASE = "__AUTO_ASSETS_BASE__";
const frames = REPLAY.frames || [];
const actionNames = REPLAY.action_names || [];
const itemNames = REPLAY.items || {};
const XP_THRESHOLDS = (REPLAY.meta && REPLAY.meta.xp_thresholds) || [0, 280, 660, 1140, 1720, 2400, 3180, 4060, 5040, 6120, 7300];
const AA_SWORD_SVG = `<svg viewBox="0 0 24 24" fill="none" stroke="#f8fafc" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 17.5L3 6V3h3l11.5 11.5"/><path d="M13 19l6-6"/><path d="M16 16l4 4"/><path d="M19 21l2-2"/></svg>`;
function getXpInfo(c) {
  const lvl = Math.max(1, c.lvl || 1);
  const xp = c.xp !== undefined ? c.xp : (XP_THRESHOLDS[lvl - 1] || 0);
  if (lvl >= XP_THRESHOLDS.length) {
    return { lvl, xp, cur: 0, need: 0, rem: 0, pct: 100, maxLvl: true };
  }
  const prev = XP_THRESHOLDS[lvl - 1] || 0;
  const next = XP_THRESHOLDS[lvl] || prev + 1;
  const span = Math.max(1, next - prev);
  const cur = Math.max(0, xp - prev);
  const rem = Math.max(0, next - xp);
  return { lvl, xp, cur, need: span, rem, pct: Math.min(100, (cur / span) * 100), maxLvl: false };
}
const frameDt = frames.length > 1 ? Math.max(0.1, frames[1].t - frames[0].t) : 0.5;
const framesPerSec = 1.0 / frameDt;

let THREE, OrbitControls, GLTFLoader;
try {
  THREE = await import("three");
  ({ OrbitControls } = await import("three/addons/controls/OrbitControls.js"));
  ({ GLTFLoader } = await import("three/addons/loaders/GLTFLoader.js"));
} catch (err) {
  document.getElementById("cdn-error").style.display = "block";
  document.getElementById("cdn-error-detail").textContent = String(err);
  throw err;
}

function fmtTime(sec) {
  const s = Math.max(0, Math.round(sec));
  return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
}
function ddChampImg(key) {
  return `https://ddragon.leagueoflegends.com/cdn/${DDRAGON_VER}/img/champion/${key}.png`;
}
const SPELL_ICON_OVERRIDES = {
  Teemo: { Q: "BlindingDart", W: "MoveQuick", E: "ToxicShot", R: "TeemoRCast" },
  Darius: { Q: "DariusCleave", W: "DariusNoxianTacticsONH", E: "DariusAxeGrabCone", R: "DariusExecute" },
};
const PASSIVE_META = {
  Garen: { name: "Perseverance (HP回復)", img: "Garen_Passive.png", kind: "regen" },
  Aatrox: { name: "Deathbringer Stance (強化AA)", img: "Aatrox_Passive.png", kind: "aa" },
  Ambessa: { name: "Drakehound's Step (強化AA)", img: "Icon_Ambessa_Passive.png", kind: "stacks" },
  KSante: { name: "Dauntless Instinct (マーク)", img: "Icons_KSante_P.png", kind: "mark" },
  Teemo: { name: "Guerrilla Warfare (ステルス/AS)", img: "TeemoPassive.png", kind: "buff" },
  Camille: { name: "Adaptive Defenses (物理/魔法シールド)", img: "Camille_Passive.png", kind: "shield" },
  Darius: { name: "Hemorrhage (大出血 / ノクサスの力)", img: "Darius_Icon_Hemorrhage.png", kind: "stacks" },
  Fiora: { name: "Duelist's Dance (急所バイタル)", img: "Fiora_P.png", kind: "mark" },
  Sett: { name: "Pit Grit (左右2連パンチ / 失HP回復)", img: "Sett_P.png", kind: "regen" },
  Mordekaiser: { name: "Darkness Rise (3ヒット継続範囲魔法ダメージ)", img: "MordekaiserPassive.png", kind: "stacks" },
};
function ddSpellImg(key, letter) {
  const fname = (SPELL_ICON_OVERRIDES[key] && SPELL_ICON_OVERRIDES[key][letter]) || `${key}${letter}`;
  return `https://ddragon.leagueoflegends.com/cdn/${DDRAGON_VER}/img/spell/${fname}.png`;
}
function ddPassiveImg(key) {
  const meta = PASSIVE_META[key];
  const fname = meta ? meta.img : `${key}_Passive.png`;
  return `https://ddragon.leagueoflegends.com/cdn/${DDRAGON_VER}/img/passive/${fname}`;
}
function ddItemImg(id) {
  return `https://ddragon.leagueoflegends.com/cdn/${DDRAGON_VER}/img/item/${id}.png`;
}
function lerp(a, b, t) { return a + (b - a) * t; }
function lerpAngle(a, b, t) {
  let d = b - a;
  while (d > Math.PI) d -= Math.PI * 2;
  while (d < -Math.PI) d += Math.PI * 2;
  return a + d * t;
}

// Init scoreboard portraits
const metaBlue = REPLAY.meta?.blue_champ || "Garen";
const metaRed = REPLAY.meta?.red_champ || "Ambessa";
document.getElementById("sb-blue-img").src = ddChampImg(metaBlue);
document.getElementById("sb-red-img").src = ddChampImg(metaRed);
document.getElementById("lbl-model-blue").textContent = `Blue (${metaBlue})`;
document.getElementById("lbl-model-red").textContent = `Red (${metaRed})`;
document.getElementById("sb-blue-txt").textContent = `${metaBlue} 0/0 | 0 CS | 500g`;
document.getElementById("sb-red-txt").textContent = `${metaRed} 0/0 | 0 CS | 500g`;

// Summoner's Rift Top Lane Waypoints (matching collector/timeline.py TOP_LANE_WAYPOINTS)
// SR coords [0..14870] -> World XZ [-55..+55]: Blue Base bottom-left (-X,+Z), NW bend (-X,-Z), Red Base top-right (+X,-Z)
const SR_MAX = 14870.0;
const WORLD_SPAN = 110.0;
const srToXZ = (sx, sy) => [
  (sx / SR_MAX - 0.5) * WORLD_SPAN,
  -(sy / SR_MAX - 0.5) * WORLD_SPAN,
];
const TOP_LANE_WAYPOINTS_SR = [
  [400, 400],     // Blue Fountain
  [1150, 4500],   // Blue Base Gate
  [1512, 6699],   // Blue Inner Turret (T2)
  [981, 10441],   // Blue Outer Turret (T1)
  [1750, 12150],  // Blue-side top bend
  [2350, 12950],  // Top Lane Center
  [3250, 13550],  // Red-side top bend
  [4318, 13875],  // Red Outer Turret (T1)
  [7943, 13411],  // Red Inner Turret (T2)
  [10500, 13600], // Red Base Gate
  [14400, 14400], // Red Fountain
];
const curvePts = TOP_LANE_WAYPOINTS_SR.map(([sx, sy]) => {
  const [wx, wz] = srToXZ(sx, sy);
  return new THREE.Vector3(wx, 0, wz);
});
const topCurve = new THREE.CatmullRomCurve3(curvePts, false, "catmullrom", 0.35);
const CURVE_LEN = topCurve.getLength();
const LANE_HALF_WIDTH = 0.095 * 0.5 * CURVE_LEN; // Exact 1:1 lateral scale with mechanics.py

function clampU(pos) { return Math.max(0.0, Math.min(1.0, pos || 0.0)); }
function curveTangentAt(pos) {
  return topCurve.getTangentAt(clampU(pos)).setY(0).normalize();
}
function innerNormalAt(pos) {
  // Tangent goes Blue->Red (up West edge then East along North edge)
  // (-T.z, 0, T.x) points inward (+lat = Jungle/River); negative points outward (-lat = Outer Wall/Bushes)
  const t = curveTangentAt(pos);
  return new THREE.Vector3(-t.z, 0, t.x).normalize();
}
function laneToWorld(pos, lat = 0.0) {
  const u = clampU(pos);
  const c = topCurve.getPointAt(u);
  const n = innerNormalAt(u);
  return c.addScaledVector(n, (lat || 0.0) * LANE_HALF_WIDTH);
}
function localFacingToWorldDir(pos, facing) {
  const t = curveTangentAt(pos);
  const n = innerNormalAt(pos);
  return new THREE.Vector3()
    .addScaledVector(t, Math.cos(facing))
    .addScaledVector(n, Math.sin(facing))
    .normalize();
}
function worldDirToYaw(dir) {
  return Math.atan2(-dir.z, dir.x);
}
