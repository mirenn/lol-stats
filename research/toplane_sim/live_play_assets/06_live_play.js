// Live 1v1 Human vs Trained AI Client (LoL-style Right-Click Move/Attack + Cursor-Aimed QWER)
const HUMAN_SIDE = Number(LIVE_CFG.human_side || 0);
const AI_SIDE = 1 - HUMAN_SIDE;

// Reconfigure OrbitControls to match LoL: Left-Click inspects targets, Middle-Drag pans horizontally, Right-Click moves/attacks
controls.mouseButtons = {
  LEFT: null,
  MIDDLE: THREE.MOUSE.PAN,
  RIGHT: null,
};
controls.screenSpacePanning = false;
controls.enableRotate = false;
canvas.addEventListener("contextmenu", (e) => e.preventDefault());

// Precompute dense lookup along topCurve for fast inverse worldToLane(wx, wz)
const CURVE_SAMPLES = 240;
const curveSamplePts = [];
const curveSampleNorms = [];
for (let i = 0; i <= CURVE_SAMPLES; i++) {
  const u = i / CURVE_SAMPLES;
  curveSamplePts.push(topCurve.getPointAt(u));
  curveSampleNorms.push(innerNormalAt(u));
}

function worldToLane(wx, wz) {
  let bestI = 0;
  let bestD2 = Infinity;
  for (let i = 0; i <= CURVE_SAMPLES; i++) {
    const p = curveSamplePts[i];
    const dx = wx - p.x;
    const dz = wz - p.z;
    const d2 = dx * dx + dz * dz;
    if (d2 < bestD2) {
      bestD2 = d2;
      bestI = i;
    }
  }
  // Refine u locally with segment projection
  let u = bestI / CURVE_SAMPLES;
  const i0 = Math.max(0, bestI - 1);
  const i1 = Math.min(CURVE_SAMPLES, bestI + 1);
  const p0 = curveSamplePts[i0];
  const p1 = curveSamplePts[i1];
  const sx = p1.x - p0.x;
  const sz = p1.z - p0.z;
  const sLen2 = sx * sx + sz * sz;
  if (sLen2 > 1e-6) {
    const t = Math.max(0, Math.min(1, ((wx - p0.x) * sx + (wz - p0.z) * sz) / sLen2));
    u = lerp(i0 / CURVE_SAMPLES, i1 / CURVE_SAMPLES, t);
  }
  u = Math.max(0.03, Math.min(0.97, u));
  const cPt = topCurve.getPointAt(u);
  const n = innerNormalAt(u);
  const latWorld = (wx - cPt.x) * n.x + (wz - cPt.z) * n.z;
  const lat = Math.max(-0.95, Math.min(0.95, latWorld / Math.max(0.01, LANE_HALF_WIDTH)));
  return { pos: u, lat };
}

// Ground click marker VFX (LoL green move chevron / red attack ring)
function spawnClickMarkerVfx(x, z, colorHex = 0x22c55e, radius = 0.85, duration = 0.42) {
  const geo = new THREE.RingGeometry(radius * 0.45, radius, 24);
  const mat = new THREE.MeshBasicMaterial({
    color: colorHex,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.92,
    depthWrite: false,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.set(x, 0.14, z);
  scene.add(mesh);
  vfxList.push({
    mesh,
    age: 0,
    maxAge: duration,
    update: (dt, age, p) => {
      const s = 1.25 - p * 0.95;
      mesh.scale.setScalar(Math.max(0.15, s));
      mat.opacity = 0.92 * (1.0 - p);
    },
    dispose: () => {
      geo.dispose();
      mat.dispose();
    },
  });
}

// Subtle ground cursor reticle + aim line
const cursorReticleMat = new THREE.MeshBasicMaterial({
  color: 0x38bdf8,
  side: THREE.DoubleSide,
  transparent: true,
  opacity: 0.55,
  depthWrite: false,
});
const cursorReticle = new THREE.Mesh(new THREE.RingGeometry(0.32, 0.52, 24), cursorReticleMat);
cursorReticle.rotation.x = -Math.PI / 2;
cursorReticle.position.y = 0.11;
cursorReticle.visible = false;
scene.add(cursorReticle);

const aimLineGeo = new THREE.BufferGeometry().setFromPoints([
  new THREE.Vector3(0, 0.14, 0),
  new THREE.Vector3(1, 0.14, 0),
]);
const aimLineMat = new THREE.LineBasicMaterial({
  color: 0x94a3b8,
  transparent: true,
  opacity: 0.32,
});
const aimLine = new THREE.Line(aimLineGeo, aimLineMat);
aimLine.visible = false;
scene.add(aimLine);

// Raycasting onto ground y=0 plane
const raycaster = new THREE.Raycaster();
const groundPlane = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
const pointerNdc = new THREE.Vector2();
const rayHitPt = new THREE.Vector3();

let cursorWorld = laneToWorld(HUMAN_SIDE === 0 ? 0.48 : 0.52, 0.0);
let cursorLane = { pos: HUMAN_SIDE === 0 ? 0.48 : 0.52, lat: 0.0 };
let hoveredEnemy = null; // { kind: "champ" | "minion" | "turret", uid?: number, x, z }
let rightMouseDown = false;
let rightDownTargetAttack = false;
let rightDownTs = 0;
let lastRightDragSentTs = 0;
let spaceHeld = false;
let camMode = "free"; // Default LoL-style unlocked camera (Edge Pan + Minimap + Space center + Y lock toggle)
let showAaRange = true;
let livePaused = false;
let liveTerminated = false;
let liveTickMs = 80;

// Edge-pan & Minimap camera state (LoL-style)
let pointerClientX = -1;
let pointerClientY = -1;
let pointerInWindow = false;
let minimapDragging = false;
let minimapPeekWorld = null; // { x, z } when peeking on minimap while camera is locked
const EDGE_PAN_MARGIN = 26;
const EDGE_PAN_SPEED = 42.0;
const CAM_BOUNDS = WORLD_SPAN * 0.54;

// Ground selection highlight ring for Left-Click inspected target
const targetInspectRingMat = new THREE.MeshBasicMaterial({
  color: 0xfacc15,
  side: THREE.DoubleSide,
  transparent: true,
  opacity: 0.85,
  depthWrite: false,
});
const targetInspectRing = new THREE.Mesh(new THREE.RingGeometry(0.95, 1.22, 32), targetInspectRingMat);
targetInspectRing.rotation.x = -Math.PI / 2;
targetInspectRing.position.y = 0.13;
targetInspectRing.visible = false;
scene.add(targetInspectRing);

// LoL-style Turret Overhead HP Bars (with 5-plate ticks)
const liveOverlayLayer = document.getElementById("overlay-layer");
const turretOhEls = [0, 1].map((side) => {
  const el = document.createElement("div");
  el.className = "turret-oh";
  el.style.display = "none";
  el.innerHTML = `
    <div class="turret-oh-bar">
      <div class="turret-oh-fill" style="width:100%;background:${side === HUMAN_SIDE ? "#22c55e" : "#ef4444"}"></div>
      <div class="turret-oh-ticks"></div>
      <div class="turret-oh-txt">5000 / 5000</div>
    </div>
  `;
  if (liveOverlayLayer) liveOverlayLayer.appendChild(el);
  return el;
});

// LoL-style Left-Click Target Inspect Panel (works during live match)
let selectedTarget = null; // null | { kind: "champ", side } | { kind: "minion", uid } | { kind: "turret", side }
const targetPanelEl = document.getElementById("target-panel");
if (targetPanelEl) {
  targetPanelEl.onclick = (e) => {
    if (e.target.closest("#tp-close")) {
      selectedTarget = null;
      targetPanelEl.style.display = "none";
      targetInspectRing.visible = false;
    }
  };
}
const sbBlueEl = document.querySelector(".sb-blue");
const sbRedEl = document.querySelector(".sb-red");
if (sbBlueEl) {
  sbBlueEl.style.cursor = "pointer";
  sbBlueEl.onclick = () => {
    if (currFrame && HUMAN_SIDE !== 0 && currFrame.champs[0] && currFrame.champs[0].hidden) return;
    selectedTarget = { kind: "champ", side: 0 };
    updateTargetPanel(currFrame);
  };
}
if (sbRedEl) {
  sbRedEl.style.cursor = "pointer";
  sbRedEl.onclick = () => {
    if (currFrame && HUMAN_SIDE !== 1 && currFrame.champs[1] && currFrame.champs[1].hidden) return;
    selectedTarget = { kind: "champ", side: 1 };
    updateTargetPanel(currFrame);
  };
}

function updateTargetPanel(f) {
  if (!targetPanelEl) return;
  if (!selectedTarget || !f) {
    targetPanelEl.style.display = "none";
    return;
  }
  if (selectedTarget.kind === "champ") {
    const side = selectedTarget.side;
    const c = f.champs[side];
    if (!c || (side === AI_SIDE && c.hidden)) {
      selectedTarget = null;
      targetPanelEl.style.display = "none";
      return;
    }
    const hpPct = Math.max(0, Math.min(100, (c.hp / Math.max(1, c.max_hp)) * 100));
    const resPct = c.max_res > 0 ? Math.max(0, Math.min(100, (c.res / c.max_res) * 100)) : 100;
    const hpCol = side === HUMAN_SIDE ? "#16a34a" : "#dc2626";
    const resCol = c.key === "Ambessa" ? "#eab308" : "#38bdf8";
    const rCfg = metaRunes[side] || {};
    const rs = c.rune || {};
    const aggroN = (f.minions || []).filter((m) => m.aggro && m.side !== side).length;
    const spellTxt = c.spell === "ignite"
      ? `Ignite ${c.ig_cd > 0.1 ? Math.ceil(c.ig_cd) + "s" : "RDY"}`
      : `TP ${c.tp_cd > 0.1 ? Math.ceil(c.tp_cd) + "s" : "RDY"}`;
    const xpInfo = getXpInfo(c);
    const aaCd = c.aa_cd || 0;
    const xpTxt = xpInfo.maxLvl
      ? `XP MAX (${xpInfo.xp})`
      : `XP ${xpInfo.cur}/${xpInfo.need} (Lv${c.lvl + 1}まで ${xpInfo.rem})`;
    const tags = [];
    const pst = computePassiveState(c.key, c.passive, c.passive, 0);
    if (pst.tagTxt) tags.push(pst.tagTxt);
    tags.push(aaCd > 0.05 ? `AA CD ${aaCd.toFixed(2)}s` : "AA READY");
    if (c.dead) tags.push(`DEAD (${Math.ceil(c.respawn)}s)`);
    if (aggroN > 0) tags.push(`MINION AGGRO ×${aggroN}`);
    if (rCfg.keystone === "conqueror" && (rs.conq || 0) > 0) tags.push(`Conq ${rs.conq}/12`);
    if (rCfg.keystone === "grasp") tags.push(`Grasp +${Math.round(rs.grasp_hp || 0)} HP`);
    if ((rs.pr_on || 0) > 0) tags.push(`Phase Rush ${rs.pr_on.toFixed(1)}s`);
    if ((rs.bp_on || 0) > 0) tags.push("Bone Plating ON");
    if ((rs.sw || 0) > 0) tags.push(`Second Wind ${rs.sw.toFixed(0)}s`);
    if ((c.silence || 0) > 0) tags.push("SILENCED");
    if ((c.blind || 0) > 0) tags.push(`BLINDED ${c.blind.toFixed(1)}s`);
    if ((c.poison || 0) > 0) tags.push(`POISON ${c.poison.toFixed(1)}s`);
    if ((c.ap || 0) > 0) tags.push(`AP ${Math.round(c.ap)}`);
    if (c.in_bush && !c.hidden) tags.push("IN BUSH");
    const itemsHtml = (c.items || []).slice(0, 6).map((id) => {
      const nm = itemNames[String(id)] || id;
      return `<div class="item-slot" style="width:20px;height:20px;" title="${nm}"><img src="${ddItemImg(id)}" alt="${nm}" /></div>`;
    }).join("");
    targetPanelEl.innerHTML = `
      <div class="tp-head">
        <div class="tp-ava" style="border-color:${side === 0 ? "#60a5fa" : "#f87171"}">
          <img src="${ddChampImg(c.key)}" alt="${c.key}" />
          <div class="tp-lvl">${c.lvl}</div>
        </div>
        <div class="tp-title">
          <div class="tp-name">${c.key} <span style="color:#94a3b8;font-weight:600;font-size:10px;">(${side === 0 ? "Blue" : "Red"})</span></div>
          <div class="tp-sub">${c.kills}/${c.deaths} • ${c.cs} CS • ${c.gold}g (${c.cur_gold ?? 0}g)</div>
        </div>
        <button class="tp-close" id="tp-close" title="Close (Esc)">×</button>
      </div>
      <div class="tp-bars">
        <div class="tp-hp-bg"><div class="tp-hp-fill" style="width:${hpPct}%;background:${hpCol}"></div><div class="tp-hp-txt">${Math.round(c.hp)} / ${Math.round(c.max_hp)}${c.shield > 1 ? ` (+${Math.round(c.shield)})` : ""}</div></div>
        ${c.max_res > 0 ? `<div class="tp-res-bg"><div class="tp-res-fill" style="width:${resPct}%;background:${resCol}"></div></div>` : ""}
        <div class="tp-xp-bg"><div class="tp-xp-fill" style="width:${xpInfo.pct.toFixed(1)}%"></div><div class="tp-xp-txt">${xpTxt}</div></div>
      </div>
      <div class="tp-stats">
        <div><span class="tp-stat-k">AD</span><span class="tp-stat-v">${c.ad !== undefined ? Math.round(c.ad) : "-"}</span></div>
        <div><span class="tp-stat-k">AR</span><span class="tp-stat-v">${c.ar !== undefined ? Math.round(c.ar) : "-"}</span></div>
        <div><span class="tp-stat-k">MR</span><span class="tp-stat-v">${c.mr !== undefined ? Math.round(c.mr) : "-"}</span></div>
        <div><span class="tp-stat-k">AS</span><span class="tp-stat-v">${c.as !== undefined ? c.as.toFixed(2) : "-"}</span></div>
        <div><span class="tp-stat-k">AH</span><span class="tp-stat-v">${c.ah !== undefined ? c.ah : "-"}</span></div>
        <div><span class="tp-stat-k">MS</span><span class="tp-stat-v">${c.ms !== undefined ? c.ms : "-"}</span></div>
      </div>
      <div class="tp-row">
        <span style="font-size:10px;color:#cbd5e1;font-weight:700;">${rCfg.label || rCfg.keystone || "Runes"}</span>
        <span class="tp-tag">${spellTxt}</span>
      </div>
      ${itemsHtml ? `<div class="items-row" style="margin-top:4px;">${itemsHtml}</div>` : ""}
      ${tags.length ? `<div class="tp-tags">${tags.map((t) => `<span class="tp-tag">${t}</span>`).join("")}</div>` : ""}
    `;
    targetPanelEl.style.display = "block";
  } else if (selectedTarget.kind === "minion") {
    const m = (f.minions || []).find((x) => x.uid === selectedTarget.uid);
    if (!m || m.hp <= 0) {
      selectedTarget = null;
      targetPanelEl.style.display = "none";
      return;
    }
    const hpPct = Math.max(0, Math.min(100, (m.hp / Math.max(1, m.max_hp)) * 100));
    const kindLbl = m.kind === "cannon" ? "Cannon Minion" : (m.kind === "caster" ? "Caster Minion" : "Melee Minion");
    targetPanelEl.innerHTML = `
      <div class="tp-head">
        <div class="tp-ava" style="border-color:${m.side === 0 ? "#60a5fa" : "#f87171"}">${m.kind[0].toUpperCase()}</div>
        <div class="tp-title">
          <div class="tp-name">${kindLbl} #${m.uid}</div>
          <div class="tp-sub">${m.side === 0 ? "Blue Wave" : "Red Wave"}</div>
        </div>
        <button class="tp-close" id="tp-close" title="Close (Esc)">×</button>
      </div>
      <div class="tp-bars">
        <div class="tp-hp-bg"><div class="tp-hp-fill" style="width:${hpPct}%;background:${m.side === HUMAN_SIDE ? "#16a34a" : "#dc2626"}"></div><div class="tp-hp-txt">${Math.round(m.hp)} / ${Math.round(m.max_hp)}</div></div>
      </div>
      <div class="tp-stats">
        <div><span class="tp-stat-k">AD</span><span class="tp-stat-v">${m.ad !== undefined ? Math.round(m.ad) : "-"}</span></div>
        <div><span class="tp-stat-k">TGT</span><span class="tp-stat-v">${m.aggro ? "CHAMP" : (m.atk === "t" ? "TURRET" : "MINION")}</span></div>
        <div><span class="tp-stat-k">AGGRO</span><span class="tp-stat-v">${m.aggro ? ((m.aggro_t || 0) > 0.05 ? `${m.aggro_t.toFixed(1)}s` : "TANK") : "-"}</span></div>
      </div>
    `;
    targetPanelEl.style.display = "block";
  } else if (selectedTarget.kind === "turret") {
    const t = f.turrets && f.turrets[selectedTarget.side];
    if (!t || t.hp <= 0) {
      selectedTarget = null;
      targetPanelEl.style.display = "none";
      return;
    }
    const hpPct = Math.max(0, Math.min(100, (t.hp / Math.max(1, t.max_hp)) * 100));
    const bulwarkAr = 40 + 40 * Math.max(0, 5 - (t.plates || 0));
    const fortActive = (f.t || 0) < 300;
    const tTags = [];
    if (fortActive) tTags.push("FORTIFICATION (-50% DMG < 5:00)");
    if ((t.plates || 0) > 0) tTags.push(`BULWARK AR ${bulwarkAr}`);
    targetPanelEl.innerHTML = `
      <div class="tp-head">
        <div class="tp-ava" style="border-color:${t.side === 0 ? "#60a5fa" : "#f87171"}">T1</div>
        <div class="tp-title">
          <div class="tp-name">${t.side === 0 ? "Blue" : "Red"} Outer Turret</div>
          <div class="tp-sub">Plates Remaining: ${t.plates} / 5</div>
        </div>
        <button class="tp-close" id="tp-close" title="Close (Esc)">×</button>
      </div>
      <div class="tp-bars">
        <div class="tp-hp-bg"><div class="tp-hp-fill" style="width:${hpPct}%;background:${t.side === HUMAN_SIDE ? "#16a34a" : "#dc2626"}"></div><div class="tp-hp-txt">${Math.round(t.hp)} / ${Math.round(t.max_hp)}</div></div>
      </div>
      <div class="tp-stats">
        <div><span class="tp-stat-k">AD</span><span class="tp-stat-v">${t.ad || 162}</span></div>
        <div><span class="tp-stat-k">AR</span><span class="tp-stat-v">${bulwarkAr}</span></div>
        <div><span class="tp-stat-k">HEAT</span><span class="tp-stat-v">${t.heat || 0}</span></div>
        <div><span class="tp-stat-k">PLATES</span><span class="tp-stat-v">${t.plates}</span></div>
      </div>
      ${tTags.length ? `<div class="tp-tags">${tTags.map((tg) => `<span class="tp-tag">${tg}</span>`).join("")}</div>` : ""}
    `;
    targetPanelEl.style.display = "block";
  }
}

let prevFrame = frames[0] || null;
let currFrame = frames[0] || null;
let frameRecvTs = performance.now();
let lastSeq = -1;
let lastUiSeq = -1;
let liveEvCount = 0;

function sendCmd(payload) {
  fetch("/api/input", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  }).catch(() => {});
}

// Pick enemy for Right-Click attack (combines 3D ground distance + 2D screen-space hitbox so tall turrets & moving minions never miss)
function pickEnemyAtWorld(wx, wz, clientX = null, clientY = null) {
  if (!currFrame) return null;
  const enemyChamp = currFrame.champs[AI_SIDE];
  if (enemyChamp && !enemyChamp.dead && !enemyChamp.hidden) {
    const ecw = champObjs[AI_SIDE] ? { x: champObjs[AI_SIDE].worldX, z: champObjs[AI_SIDE].worldZ } : laneToWorld(enemyChamp.pos, enemyChamp.lat || 0);
    const groundHit = Math.hypot(wx - ecw.x, wz - ecw.z) <= 2.2;
    let screenHit = false;
    if (clientX !== null && clientY !== null) {
      const scr = projectToScreen(ecw.x, 1.2, ecw.z);
      if (scr.visible && Math.hypot(clientX - scr.x, clientY - scr.y) <= 34) screenHit = true;
    }
    if (groundHit || screenHit) {
      return { kind: "champ", x: ecw.x, z: ecw.z };
    }
  }
  let bestM = null;
  let bestMScore = Infinity;
  (currFrame.minions || []).forEach((m) => {
    if (m.side === HUMAN_SIDE || m.hp <= 0) return;
    const mObj = minionPool.get(m.uid);
    const mw = mObj ? { x: mObj.grp.position.x, z: mObj.grp.position.z } : laneToWorld(m.pos, m.lat || 0);
    const gd = Math.hypot(wx - mw.x, wz - mw.z);
    let sd = Infinity;
    if (clientX !== null && clientY !== null) {
      const scr = projectToScreen(mw.x, 0.75, mw.z);
      if (scr.visible) sd = Math.hypot(clientX - scr.x, clientY - scr.y);
    }
    if (gd < 1.8 || sd <= 24) {
      const score = Math.min(gd * 14, sd);
      if (score < bestMScore) {
        bestMScore = score;
        bestM = { kind: "minion", uid: m.uid, x: mw.x, z: mw.z };
      }
    }
  });
  if (bestM) return bestM;
  const et = currFrame.turrets && currFrame.turrets[AI_SIDE];
  if (et && et.hp > 0) {
    const tw = laneToWorld(et.pos, et.lat || 0);
    const groundHit = Math.hypot(wx - tw.x, wz - tw.z) <= 3.3;
    let screenHit = false;
    if (clientX !== null && clientY !== null) {
      for (const hy of [1.2, 2.8, 4.4]) {
        const scr = projectToScreen(tw.x, hy, tw.z);
        if (scr.visible && Math.hypot(clientX - scr.x, clientY - scr.y) <= 42) {
          screenHit = true;
          break;
        }
      }
    }
    if (groundHit || screenHit) {
      return { kind: "turret", x: tw.x, z: tw.z };
    }
  }
  return null;
}

// Pick any unit (ally or enemy champion, minion, or turret) for Left-Click status inspection
function pickAnyTargetAtScreen(clientX, clientY) {
  if (!currFrame) return null;
  let best = null;
  let bestDist = Infinity;
  [0, 1].forEach((side) => {
    const c = currFrame.champs[side];
    if (!c || c.dead || (side === AI_SIDE && c.hidden)) return;
    const scr = projectToScreen(champObjs[side].worldX, 1.2, champObjs[side].worldZ);
    if (!scr.visible) return;
    const d = Math.hypot(clientX - scr.x, clientY - scr.y);
    if (d <= 38 && d < bestDist) {
      bestDist = d;
      best = { kind: "champ", side };
    }
  });
  if (best) return best;

  bestDist = Infinity;
  (currFrame.minions || []).forEach((m) => {
    if (m.hp <= 0) return;
    const obj = minionPool.get(m.uid);
    const mw = obj ? { x: obj.grp.position.x, z: obj.grp.position.z } : laneToWorld(m.pos, m.lat || 0);
    const scr = projectToScreen(mw.x, 0.7, mw.z);
    if (!scr.visible) return;
    const d = Math.hypot(clientX - scr.x, clientY - scr.y);
    if (d <= 26 && d < bestDist) {
      bestDist = d;
      best = { kind: "minion", uid: m.uid };
    }
  });
  if (best) return best;

  bestDist = Infinity;
  (currFrame.turrets || []).forEach((t, side) => {
    if (!t || t.hp <= 0) return;
    const tw = laneToWorld(t.pos, t.lat || 0);
    for (const hy of [1.2, 2.8, 4.4]) {
      const scr = projectToScreen(tw.x, hy, tw.z);
      if (!scr.visible) continue;
      const d = Math.hypot(clientX - scr.x, clientY - scr.y);
      if (d <= 44 && d < bestDist) {
        bestDist = d;
        best = { kind: "turret", side };
      }
    }
  });
  return best;
}

function updatePointerFromEvent(e) {
  pointerClientX = e.clientX;
  pointerClientY = e.clientY;
  pointerInWindow = true;
  const rect = canvas.getBoundingClientRect();
  pointerNdc.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
  pointerNdc.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(pointerNdc, camera);
  if (raycaster.ray.intersectPlane(groundPlane, rayHitPt)) {
    cursorWorld.copy(rayHitPt);
    cursorLane = worldToLane(rayHitPt.x, rayHitPt.z);
    hoveredEnemy = pickEnemyAtWorld(rayHitPt.x, rayHitPt.z, e.clientX, e.clientY);
    cursorReticle.visible = true;
    cursorReticle.position.set(rayHitPt.x, 0.11, rayHitPt.z);
    cursorReticleMat.color.setHex(hoveredEnemy ? 0xef4444 : 0x38bdf8);
    canvas.classList.toggle("hover-enemy", Boolean(hoveredEnemy));
  }
}

function issueRightClickOrder(isDrag = false) {
  if (hoveredEnemy && !isDrag) {
    spawnClickMarkerVfx(hoveredEnemy.x, hoveredEnemy.z, 0xef4444, 1.1, 0.45);
    if (hoveredEnemy.kind === "champ") {
      sendCmd({ cmd: "attack_champ" });
    } else if (hoveredEnemy.kind === "minion") {
      sendCmd({ cmd: "attack_minion", uid: hoveredEnemy.uid });
    } else if (hoveredEnemy.kind === "turret") {
      sendCmd({ cmd: "attack_turret" });
    }
    return true;
  }
  if (!isDrag) {
    spawnClickMarkerVfx(cursorWorld.x, cursorWorld.z, 0x22c55e, 0.85, 0.40);
  }
  sendCmd({ cmd: "move", pos: cursorLane.pos, lat: cursorLane.lat });
  return false;
}

window.addEventListener("pointermove", (e) => {
  pointerClientX = e.clientX;
  pointerClientY = e.clientY;
  pointerInWindow = true;
});
document.addEventListener("pointerleave", () => { pointerInWindow = false; });
window.addEventListener("blur", () => {
  pointerInWindow = false;
  rightMouseDown = false;
  minimapDragging = false;
  minimapPeekWorld = null;
  spaceHeld = false;
});

canvas.addEventListener("pointermove", (e) => {
  updatePointerFromEvent(e);
  if (rightMouseDown) {
    const now = performance.now();
    // Avoid accidentally overriding a freshly issued enemy attack click with a tiny drag
    if (rightDownTargetAttack && (now - rightDownTs) < 220) return;
    if (now - lastRightDragSentTs >= 90) {
      lastRightDragSentTs = now;
      rightDownTargetAttack = false;
      issueRightClickOrder(true);
    }
  }
});

let leftDownPos = null;
canvas.addEventListener("pointerdown", (e) => {
  updatePointerFromEvent(e);
  if (e.button === 0) {
    leftDownPos = { x: e.clientX, y: e.clientY };
    return;
  }
  if (e.button === 2) {
    e.preventDefault();
    e.stopImmediatePropagation();
    rightMouseDown = true;
    rightDownTs = performance.now();
    lastRightDragSentTs = rightDownTs;
    rightDownTargetAttack = issueRightClickOrder(false);
  }
}, { capture: true });

window.addEventListener("pointerup", (e) => {
  if (e.button === 2) {
    rightMouseDown = false;
    rightDownTargetAttack = false;
  }
  if (e.button === 0 && leftDownPos) {
    const d = Math.hypot(e.clientX - leftDownPos.x, e.clientY - leftDownPos.y);
    leftDownPos = null;
    if (d < 8 && e.target === canvas) {
      selectedTarget = pickAnyTargetAtScreen(e.clientX, e.clientY);
      updateTargetPanel(currFrame);
    }
  }
});

function setCamMode(mode) {
  camMode = mode;
  document.querySelectorAll(".cam-btn").forEach((b) => b.classList.toggle("active", b.dataset.cam === camMode));
}

function moveCameraToWorld(wx, wz) {
  const cx = Math.max(-CAM_BOUNDS, Math.min(CAM_BOUNDS, wx));
  const cz = Math.max(-CAM_BOUNDS, Math.min(CAM_BOUNDS, wz));
  const delta = new THREE.Vector3(cx - controls.target.x, 0, cz - controls.target.z);
  controls.target.set(cx, 0.5, cz);
  camera.position.add(delta);
}

// Override shared 05_hud.js minimap click with authentic LoL click & drag minimap camera control
function minimapEventToWorld(e) {
  const rect = mmCanvas.getBoundingClientRect();
  const nx = Math.max(0, Math.min(1, (e.clientX - rect.left) / rect.width));
  const ny = Math.max(0, Math.min(1, (e.clientY - rect.top) / rect.height));
  return {
    x: (nx - 0.5) * WORLD_SPAN,
    z: (ny - 0.5) * WORLD_SPAN,
  };
}
mmCanvas.onclick = null;
mmCanvas.addEventListener("pointerdown", (e) => {
  if (e.button !== 0) return;
  e.preventDefault();
  e.stopPropagation();
  minimapDragging = true;
  const pt = minimapEventToWorld(e);
  if (camMode === "lock") {
    minimapPeekWorld = pt;
  } else {
    if (camMode !== "free") setCamMode("free");
    moveCameraToWorld(pt.x, pt.z);
  }
});
window.addEventListener("pointermove", (e) => {
  if (!minimapDragging) return;
  const pt = minimapEventToWorld(e);
  if (camMode === "lock") {
    minimapPeekWorld = pt;
  } else {
    moveCameraToWorld(pt.x, pt.z);
  }
});
window.addEventListener("pointerup", (e) => {
  if (e.button === 0 && minimapDragging) {
    minimapDragging = false;
    minimapPeekWorld = null;
  }
});

// Keyboard bindings (LoL standard; uses e.code so Japanese IME ON still works)
window.addEventListener("keydown", (e) => {
  if (e.target && (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA")) return;
  const code = e.code || "";
  const k = (e.key || "").toLowerCase();
  if (code === "Escape") {
    if (selectedTarget) {
      selectedTarget = null;
      if (targetPanelEl) targetPanelEl.style.display = "none";
      targetInspectRing.visible = false;
    }
    return;
  }
  // Skill level-up hotkeys: Shift+Q/W/E/R (safe in all browsers) or Ctrl+Q/W/E/R or Alt+Q/W/E/R
  if ((e.ctrlKey || e.shiftKey || e.altKey) && !e.metaKey) {
    let lvlSk = null;
    if (code === "KeyQ" || k === "q") lvlSk = "Q";
    else if (code === "KeyW" || k === "w") lvlSk = "W";
    else if (code === "KeyE" || k === "e") lvlSk = "E";
    else if (code === "KeyR" || k === "r") lvlSk = "R";
    if (lvlSk) {
      e.preventDefault();
      if (!e.repeat) sendCmd({ cmd: "level_up", skill: lvlSk });
      return;
    }
  }
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  if (code === "Space") {
    e.preventDefault();
    spaceHeld = true;
    return;
  }
  if (e.repeat) return;
  if (code === "KeyQ" || k === "q") {
    e.preventDefault();
    sendCmd({ cmd: "cast_q", pos: cursorLane.pos, lat: cursorLane.lat });
  } else if (code === "KeyW" || k === "w") {
    e.preventDefault();
    sendCmd({ cmd: "cast_w", pos: cursorLane.pos, lat: cursorLane.lat });
  } else if (code === "KeyE" || k === "e") {
    e.preventDefault();
    sendCmd({ cmd: "cast_e", pos: cursorLane.pos, lat: cursorLane.lat });
  } else if (code === "KeyR" || k === "r") {
    e.preventDefault();
    sendCmd({ cmd: "cast_r", pos: cursorLane.pos, lat: cursorLane.lat });
  } else if (code === "KeyA" || k === "a") {
    e.preventDefault();
    spawnClickMarkerVfx(cursorWorld.x, cursorWorld.z, 0xf97316, 0.95, 0.42);
    sendCmd({ cmd: "attack_move", pos: cursorLane.pos, lat: cursorLane.lat });
  } else if (code === "KeyS" || k === "s") {
    e.preventDefault();
    sendCmd({ cmd: "stop" });
  } else if (code === "KeyD" || code === "KeyF" || k === "d" || k === "f") {
    e.preventDefault();
    sendCmd({ cmd: "summoner", pos: cursorLane.pos, lat: cursorLane.lat });
  } else if (code === "Digit4" || k === "4") {
    e.preventDefault();
    sendCmd({ cmd: "ward", pos: cursorLane.pos, lat: cursorLane.lat });
  } else if (code === "KeyB" || k === "b") {
    e.preventDefault();
    sendCmd({ cmd: "recall" });
  } else if (code === "KeyY" || k === "y") {
    e.preventDefault();
    setCamMode(camMode === "lock" ? "free" : "lock");
  } else if (code === "KeyP" || k === "p") {
    e.preventDefault();
    sendCmd({ cmd: "pause" });
  }
});

window.addEventListener("keyup", (e) => {
  if (e.code === "Space") spaceHeld = false;
});

// UI Buttons
document.querySelectorAll(".cam-btn").forEach((btn) => {
  btn.onclick = () => {
    setCamMode(btn.dataset.cam);
  };
});

const aaRangeBtn = document.getElementById("btn-aa-range");
if (aaRangeBtn) {
  aaRangeBtn.onclick = () => {
    showAaRange = !showAaRange;
    aaRangeBtn.classList.toggle("active", showAaRange);
    aaRangeBtn.textContent = showAaRange ? "AA Range" : "AA Range";
    champObjs.forEach((ch) => {
      if (ch.aaRangeRing) ch.aaRangeRing.visible = showAaRange;
    });
  };
}

// Mark player vs opponent HUD so Live Mode shows only compact player HUD by default
{
  const blueHud = document.getElementById("hud-blue");
  const redHud = document.getElementById("hud-red");
  if (blueHud && redHud) {
    blueHud.classList.toggle("opponent-hud", HUMAN_SIDE !== 0);
    redHud.classList.toggle("opponent-hud", HUMAN_SIDE !== 1);
    [blueHud, redHud].forEach((hudEl, sideIdx) => {
      hudEl.addEventListener("pointerdown", (e) => {
        const btn = e.target.closest(".skill-lvlup-btn");
        if (btn) {
          e.preventDefault();
          e.stopPropagation();
          const sk = btn.dataset.skill;
          if (sk) sendCmd({ cmd: "level_up", skill: sk });
          return;
        }
        if (e.target.closest(".portrait-wrap")) {
          if (currFrame && sideIdx === AI_SIDE && currFrame.champs[sideIdx] && currFrame.champs[sideIdx].hidden) return;
          selectedTarget = { kind: "champ", side: sideIdx };
          updateTargetPanel(currFrame);
        }
      });
    });
  }
  const enemyHudBtn = document.getElementById("btn-toggle-enemy-hud");
  const bottomDock = document.getElementById("bottom-dock");
  if (enemyHudBtn && bottomDock) {
    enemyHudBtn.onclick = () => {
      const shown = bottomDock.classList.toggle("show-enemy-hud");
      enemyHudBtn.classList.toggle("active", shown);
    };
  }
  const keysBtn = document.getElementById("btn-toggle-keys");
  const keyGuide = document.getElementById("live-key-guide");
  if (keysBtn && keyGuide) {
    keysBtn.onclick = () => {
      const collapsed = keyGuide.classList.toggle("collapsed");
      keysBtn.classList.toggle("active", !collapsed);
    };
  }
}

document.querySelectorAll(".live-cmd-btn").forEach((btn) => {
  btn.onclick = () => {
    const cmd = btn.dataset.cmd;
    sendCmd({ cmd, pos: cursorLane.pos, lat: cursorLane.lat });
  };
});

document.getElementById("btn-live-pause").onclick = () => sendCmd({ cmd: "pause" });
document.getElementById("btn-live-reset").onclick = () => {
  liveEvCount = 0;
  evListEl.innerHTML = "";
  document.getElementById("ev-count").textContent = "0";
  document.getElementById("match-end-banner").style.display = "none";
  sendCmd({ cmd: "reset" });
};

document.querySelectorAll(".speed-btn").forEach((btn) => {
  btn.onclick = () => {
    const spd = Number(btn.dataset.speed);
    document.querySelectorAll(".speed-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
    sendCmd({ cmd: "speed", speed: spd });
  };
});

async function handleSaveReplay() {
  const statusEl = document.getElementById("live-save-status");
  statusEl.textContent = "Saving...";
  try {
    const res = await fetch("/api/save_replay", { method: "POST" });
    const data = await res.json();
    statusEl.textContent = data.ok ? `Saved: ${data.name}` : "Save failed";
  } catch (err) {
    statusEl.textContent = "Save error";
  }
}
document.getElementById("btn-live-save").onclick = handleSaveReplay;
document.getElementById("btn-end-save").onclick = handleSaveReplay;
document.getElementById("btn-end-rematch").onclick = () => document.getElementById("btn-live-reset").click();

window.addEventListener("resize", () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
});

function appendLiveEventRow(tSec, ev) {
  const isKeyLv = ev.type === "level_up" && (ev.level === 2 || ev.level === 3 || ev.level === 6 || ev.level === 11);
  const isKey =
    ev.type === "kill" ||
    ev.type === "plate" ||
    ev.type === "recall_done" ||
    ev.type === "shop_buy" ||
    ev.type === "ward_place" ||
    ev.type === "bush_aggro_drop" ||
    isKeyLv ||
    (ev.type === "cast" && ev.skill === "R");
  if (!isKey) return;
  liveEvCount += 1;
  document.getElementById("ev-count").textContent = String(liveEvCount);
  const row = document.createElement("div");
  row.className = "ev-row";
  const who = ev.side === 0 ? metaBlue : metaRed;
  let desc = ev.type;
  let col = "#e2e8f0";
  if (ev.type === "kill") { desc = `${who} KILL`; col = ev.side === 0 ? "#60a5fa" : "#f87171"; }
  else if (ev.type === "plate") { desc = `${who} +${ev.plates} Plate (+${125 * ev.plates}g)`; col = "#fbbf24"; }
  else if (ev.type === "recall_done") {
    const bought = (ev.items || []).map((id) => itemNames[String(id)] || id).join(", ");
    desc = `${who} Recall: ${bought || "Fountain"}`;
    col = "#34d399";
  } else if (ev.type === "shop_buy") {
    const bought = (ev.items || []).map((id) => itemNames[String(id)] || id).join(", ");
    desc = `${who} Shop: ${bought}`;
    col = "#2dd4bf";
  } else if (ev.type === "ward_place") { desc = `${who} Ward Bush #${(ev.bush ?? 0) + 1}`; col = "#fde047"; }
  else if (ev.type === "bush_aggro_drop") { desc = `${who} Bush Aggro Drop`; col = "#4ade80"; }
  else if (ev.type === "level_up") {
    desc = `${who} Lv${ev.level}${ev.first ? " 先行!" : ""}${ev.level === 6 ? " (R解禁)" : ""}`;
    col = ev.first ? "#fde047" : "#d8b4fe";
  } else if (ev.type === "cast") { desc = `${who} Cast R`; col = "#c084fc"; }
  row.innerHTML = `<span class="ev-time">${fmtTime(tSec)}</span><span style="color:${col};font-weight:600">${desc}</span>`;
  evListEl.prepend(row);
}

function triggerKnockup(victimSide, knockupSec, wx, wz) {
  const victim = champObjs[victimSide];
  if (!victim) return;
  const visDur = Math.max(0.55, (knockupSec || 0.25) * 1.8);
  victim.knockupDuration = visDur;
  victim.knockupTimer = visDur;
  victim.knockupHeight = (knockupSec || 0.25) >= 0.4 ? 2.6 : 2.2;
  spawnKnockupVfx(wx, wz, visDur);
}

function applyLiveFrameEvents(f) {
  if (!f) return;
  for (const ev of (f.events || [])) {
    appendLiveEventRow(f.t, ev);
    const ch = ev.side !== undefined && ev.side !== null ? champObjs[ev.side] : null;
    const pPos = ev.pos !== undefined ? ev.pos : 0.5;
    const pLat = ev.lat !== undefined ? ev.lat : 0.0;
    const wp = laneToWorld(pPos, pLat);
    if (ev.type === "cast") {
      if (ch) { ch.skillTimer = 0.45; ch.lastSkill = ev.skill; }
      const tw = ev.tx !== undefined ? laneToWorld(ev.tx, ev.tlat || 0.0) : wp;
      const wDir = localFacingToWorldDir(pPos, ev.facing !== undefined ? ev.facing : (ev.side === 0 ? 0 : Math.PI));
      const wYaw = worldDirToYaw(wDir);
      const castChamp = f.champs && ev.side !== undefined && f.champs[ev.side] ? f.champs[ev.side].key : "";
      if (castChamp === "Aatrox" && (ev.skill === "Q1" || ev.skill === "Q2" || ev.skill === "Q3")) {
        spawnAatroxQVfx(wp.x, wp.z, wYaw, ev.skill, ev);
        if (ev.sweet_spot) {
          triggerKnockup(1 - ev.side, ev.knockup || 0.25, tw.x, tw.z);
          spawnFloatText(tw.x, 4.3, tw.z, `${ev.skill} SWEET · AIRBORNE!`, "#fde047", 14, 1.15);
        } else {
          spawnFloatText(wp.x, 3.5, wp.z, ev.skill, "#fca5a5", 11, 0.75);
        }
      } else if (castChamp === "Aatrox" && ev.skill === "W") {
        if (ev.phase !== "windup") {
          const cFrame = f.champs && f.champs[ev.side];
          const anchorW = ev.anchor_pos !== undefined ? laneToWorld(ev.anchor_pos, ev.anchor_lat || 0.0) : tw;
          spawnAatroxWCastVfx(wp.x, wp.z, anchorW.x, anchorW.z, wDir, ev, !cFrame || cFrame.w_tether === undefined);
        }
      } else if (castChamp === "Camille" && ev.skill === "Q1") {
        spawnRingVfx(wp.x, wp.z, 0x38bdf8, 2.4, 0.45);
        spawnFloatText(wp.x, 3.4, wp.z, "Q1 ARMED", "#38bdf8", 11, 0.8);
      } else if (castChamp === "Camille" && ev.skill === "Q2") {
        spawnRingVfx(wp.x, wp.z, ev.empowered_ready ? 0xe0f2fe : 0x38bdf8, 3.0, 0.5);
        spawnFloatText(wp.x, 3.6, wp.z, ev.empowered_ready ? "Q2 TRUE READY!" : "Q2", ev.empowered_ready ? "#f8fafc" : "#7dd3fc", 12, 0.9);
      } else if (castChamp === "Camille" && ev.skill === "W") {
        if (ev.phase === "impact") {
          spawnCamilleWImpactVfx(wp.x, wp.z, wYaw, Boolean(ev.sweet_spot));
          if (ev.sweet_spot) spawnFloatText(tw.x, 3.9, tw.z, "W OUTER · HEAL!", "#38bdf8", 13, 1.0);
        }
      } else if (castChamp === "Camille" && ev.skill === "E1") {
        spawnCamilleE1HookVfx(wp.x, wp.z, tw.x, tw.z, Boolean(ev.hit));
        spawnFloatText(tw.x, 3.5, tw.z, ev.hit ? "WALL LATCH! (E2)" : "E1 MISS", ev.hit ? "#38bdf8" : "#94a3b8", 11, 0.85);
      } else if (castChamp === "Camille" && ev.skill === "E2") {
        spawnCamilleE2DiveVfx(wp.x, wp.z, tw.x, tw.z, Boolean(ev.hit));
        if (ev.hit) spawnFloatText(tw.x, 4.1, tw.z, "E2 STUN!", "#fde047", 13, 1.0);
      } else if (castChamp === "Camille" && ev.skill === "R") {
        spawnDashAfterimage(wp.x, wp.z, tw.x, tw.z, 0x38bdf8);
        spawnRingVfx(tw.x, tw.z, 0x38bdf8, 5.8, 0.85);
        spawnFloatText(tw.x, 4.4, tw.z, "HEXTECH ULTIMATUM!", "#7dd3fc", 14, 1.15);
      } else if (castChamp === "Darius" && ev.skill === "Q") {
        spawnDariusQImpactVfx(wp.x, wp.z, Boolean(ev.outer));
        if (ev.outer && ev.hit) spawnFloatText(wp.x, 3.8, wp.z, `Q BLADE · +${Math.round(ev.healed || 0)} HP`, "#f87171", 13, 1.0);
      } else if (castChamp === "Darius" && ev.skill === "W") {
        spawnRingVfx(wp.x, wp.z, 0xef4444, 2.3, 0.42);
      } else if (castChamp === "Darius" && ev.skill === "E") {
        spawnDariusEPullVfx(wp.x, wp.z, wYaw, Boolean(ev.hit));
        if (ev.hit) spawnFloatText(tw.x, 3.9, tw.z, "APPREHEND!", "#fca5a5", 13, 0.95);
      } else if (castChamp === "Darius" && ev.skill === "R") {
        spawnDariusRDunkVfx(tw.x, tw.z, Boolean(ev.executed));
        spawnFloatText(tw.x, 4.6, tw.z, ev.executed ? "NOXIAN GUILLOTINE!!" : `DUNK! (${ev.stacks || 0}★)`, "#ef4444", 15, 1.2);
      } else if (castChamp === "Fiora" && ev.skill === "Q") {
        spawnArcSlashVfx(wp.x, wp.z, wYaw, 0xfbbf24, 3.8);
      } else if (castChamp === "Fiora" && ev.skill === "W") {
        spawnFioraWThrustVfx(wp.x, wp.z, wYaw, Boolean(ev.hit), Boolean(ev.stunned));
        if (ev.stunned) spawnFloatText(tw.x, 4.2, tw.z, "PARRY STUN!!", "#fef08a", 14, 1.1);
      } else if (castChamp === "Fiora" && ev.skill === "E") {
        spawnRingVfx(wp.x, wp.z, 0xf472b6, 2.2, 0.38);
      } else if (castChamp === "Fiora" && ev.skill === "R") {
        spawnRingVfx(tw.x, tw.z, 0xf43f5e, 4.4, 0.75);
        spawnFloatText(tw.x, 4.5, tw.z, "GRAND CHALLENGE!", "#fda4af", 14, 1.15);
      } else if (castChamp === "Sett" && ev.skill === "Q") {
        spawnRingVfx(wp.x, wp.z, 0xf59e0b, 2.5, 0.40);
      } else if (castChamp === "Sett" && ev.skill === "W") {
        spawnSettWBlastVfx(wp.x, wp.z, wYaw, Boolean(ev.center_true));
        if (ev.hit) spawnFloatText(tw.x, 4.3, tw.z, ev.center_true ? `HAYMAKER TRUE! (${Math.round(ev.dmg || 0)})` : `HAYMAKER (${Math.round(ev.dmg || 0)})`, ev.center_true ? "#fef08a" : "#fb923c", 14, 1.1);
      } else if (castChamp === "Sett" && ev.skill === "E") {
        spawnSettEFacebreakerVfx(wp.x, wp.z, wYaw, Boolean(ev.stunned));
        if (ev.stunned) spawnFloatText(wp.x, 4.1, wp.z, "FACEBREAKER STUN!", "#fef08a", 14, 1.0);
      } else if (castChamp === "Sett" && ev.skill === "R") {
        spawnSettRSlamVfx(tw.x, tw.z);
        spawnFloatText(tw.x, 4.7, tw.z, "THE SHOW STOPPER!!", "#fb923c", 15, 1.2);
      } else if (castChamp === "Mordekaiser" && ev.skill === "Q") {
        spawnMordeQSlamVfx(wp.x, wp.z, wYaw, Boolean(ev.isolated));
        if (ev.hit && ev.isolated) spawnFloatText(tw.x, 4.2, tw.z, `ISOLATED Q! (${Math.round(ev.dmg || 0)})`, "#5eead4", 14, 1.05);
      } else if (castChamp === "Mordekaiser" && ev.skill === "W") {
        spawnRingVfx(wp.x, wp.z, 0x2dd4bf, 2.8, 0.45);
      } else if (castChamp === "Mordekaiser" && ev.skill === "W_recast") {
        spawnRingVfx(wp.x, wp.z, 0x34d399, 2.6, 0.42);
        spawnFloatText(wp.x, 3.8, wp.z, `+${Math.round(ev.healed || 0)} HP`, "#34d399", 13, 0.95);
      } else if (castChamp === "Mordekaiser" && ev.skill === "E") {
        spawnMordeEGraspVfx(wp.x, wp.z, wYaw);
        if (ev.hit) spawnFloatText(tw.x, 4.0, tw.z, "DEATH'S GRASP!", "#2dd4bf", 13, 0.95);
      } else if (castChamp === "Mordekaiser" && ev.skill === "R") {
        const rcp = laneToWorld(ev.cx || ev.pos, ev.clat || 0);
        spawnMordeRRealmVfx(rcp.x, rcp.z);
        spawnFloatText(tw.x, 4.7, tw.z, "REALM OF DEATH!!", "#5eead4", 15, 1.25);
      } else if (ev.skill === "Q" || ev.skill === "Q1") {
        if (castChamp === "Teemo") {
          spawnAaDartVfx(wp.x, wp.z, tw.x, tw.z, 0xc084fc, 0.24, 0.28);
          spawnRingVfx(tw.x, tw.z, 0xa855f7, 2.2, 0.45);
        } else if (castChamp === "Garen" && ev.buff) {
          spawnRingVfx(wp.x, wp.z, 0xfacc15, 2.6, 0.45);
        } else {
          spawnArcSlashVfx(wp.x, wp.z, wYaw, ev.side === 0 ? 0xfacc15 : 0xef4444, 5.8);
        }
      } else if (ev.skill === "Q2" || ev.skill === "Q3") {
        spawnQ2SlamVfx(wp.x, wp.z, wDir);
      } else if (ev.skill === "W") {
        spawnRingVfx(wp.x, wp.z, castChamp === "Teemo" ? 0x84cc16 : (ev.side === 0 ? 0xfbbf24 : 0xdc2626), 2.8, 0.55);
      } else if (ev.skill === "E") {
        spawnRingVfx(wp.x, wp.z, ev.side === 0 ? 0xfde047 : 0xf87171, 5.2, 0.55);
      } else if (ev.skill === "R") {
        if (castChamp === "Garen") {
          spawnDemacianJusticeSword(tw.x, tw.z);
        } else if (castChamp === "Teemo") {
          spawnAaDartVfx(wp.x, wp.z, tw.x, tw.z, 0xa855f7, 0.28, 0.32);
          spawnRingVfx(tw.x, tw.z, 0x84cc16, 2.4, 0.5);
        } else {
          spawnDashAfterimage(wp.x, wp.z, tw.x, tw.z, 0xdc2626);
          spawnRingVfx(tw.x, tw.z, 0xef4444, 5.2, 0.7);
        }
      }
      if (ev.knockup && ev.knockup > 0 && !(castChamp === "Aatrox" && ev.sweet_spot) && ev.side !== undefined) {
        triggerKnockup(1 - ev.side, ev.knockup, tw.x, tw.z);
        spawnFloatText(tw.x, 4.1, tw.z, "AIRBORNE!", "#f8fafc", 13, 1.0);
      }
      if (ev.missed) spawnFloatText(tw.x, 3.5, tw.z, "MISS (BLIND)", "#c084fc", 12, 0.95);
      if (ev.aa_reset) spawnFloatText(wp.x, 3.6, wp.z, "AA RESET!", "#38bdf8", 11, 0.95);
    } else if (ev.type === "aa") {
      const tw = ev.tx !== undefined ? laneToWorld(ev.tx, ev.tlat || 0.0) : null;
      const tgtKind = ev.target || "champ";
      let aaYaw = ch ? ch.worldYaw : (ev.side === 0 ? 0 : Math.PI);
      if (tw && Math.hypot(tw.x - wp.x, tw.z - wp.z) > 1e-4) {
        aaYaw = Math.atan2(-(tw.z - wp.z), tw.x - wp.x);
      }
      if (ch) {
        ch.aaDuration = 0.42;
        ch.aaTimer = 0.42;
        ch.aaYaw = aaYaw;
        ch.aaHand = ((ch.aaHand || 0) + 1) % 2;
      }
      const txW = tw ? tw.x : wp.x + Math.cos(aaYaw) * 1.4;
      const tzW = tw ? tw.z : wp.z - Math.sin(aaYaw) * 1.4;
      if (ev.ranged) {
        spawnAaDartVfx(wp.x, wp.z, txW, tzW, ev.empowered ? 0x84cc16 : (ev.side === 0 ? 0x93c5fd : 0xfca5a5), ev.empowered ? 0.21 : 0.16, 0.24);
      } else if (ev.garen_q) {
        spawnArcSlashVfx(wp.x, wp.z, aaYaw, 0xfacc15, 5.8);
      } else if (ev.camille_q2_true) {
        spawnArcSlashVfx(wp.x, wp.z, aaYaw, 0xe0f2fe, 6.2);
        spawnRingVfx(txW, tzW, 0x38bdf8, 3.0, 0.5);
      } else {
        spawnAaSlashVfx(wp.x, wp.z, txW, tzW, ev.side, tgtKind, Boolean(ev.empowered));
      }
      if (ev.missed) spawnFloatText(txW, 3.2, tzW, "MISS (BLIND)", "#c084fc", 11, 0.85);
      else if (ev.camille_q2_true && tw) spawnFloatText(tw.x, 3.8, tw.z, "Q2 TRUE DMG!", "#f8fafc", 13, 1.0);
      else if (ev.garen_q && tw) spawnFloatText(tw.x, 3.5, tw.z, tgtKind === "champ" ? "Q SILENCE!" : "Q STRIKE", "#fde047", 12, 0.9);
      else if (ev.empowered && tw && !ev.ranged) spawnFloatText(tw.x, 3.3, tw.z, ev.passive_proc ? "PASSIVE AA" : "EMP AA", "#fb923c", 11, 0.85);
      if (!ev.missed && (tgtKind === "minion" || tgtKind === "turret") && Number(ev.dmg || 0) > 0) {
        const dmgY = tgtKind === "turret" ? 4.4 : 1.9;
        const dmgCol = tgtKind === "turret" ? "#fde047" : (ev.side === HUMAN_SIDE ? "#fb923c" : "#fda4af");
        spawnFloatText(txW + (Math.random() - 0.5) * 0.5, dmgY, tzW, `-${Math.round(ev.dmg)}`, dmgCol, tgtKind === "turret" ? 13 : 11, 0.78);
      }
    } else if (ev.type === "w_hit") {
      const anchorW = ev.anchor_pos !== undefined ? laneToWorld(ev.anchor_pos, ev.anchor_lat || 0.0) : wp;
      spawnAatroxWHitVfx(anchorW.x, anchorW.z);
    } else if (ev.type === "w_miss") {
      spawnAatroxWMissVfx(wp.x, wp.z, ev.blocked_by);
    } else if (ev.type === "w_pull") {
      const anchorW = ev.anchor_pos !== undefined ? laneToWorld(ev.anchor_pos, ev.anchor_lat || 0.0) : wp;
      const fromW = ev.from !== undefined ? laneToWorld(ev.from, ev.from_lat || 0.0) : anchorW;
      const toW = ev.to !== undefined ? laneToWorld(ev.to, ev.to_lat || 0.0) : anchorW;
      spawnAatroxWPullVfx(fromW.x, fromW.z, toW.x, toW.z);
    } else if (ev.type === "w_break") {
      const anchorW = ev.anchor_pos !== undefined ? laneToWorld(ev.anchor_pos, ev.anchor_lat || 0.0) : wp;
      spawnAatroxWBreakVfx(anchorW.x, anchorW.z);
    } else if (ev.type === "passive_shield") {
      const isMag = ev.shield_type === "magic";
      spawnRingVfx(wp.x, wp.z, isMag ? 0xa855f7 : 0xf97316, 2.8, 0.55);
      spawnFloatText(wp.x, 3.4, wp.z, isMag ? "ADAPTIVE SHIELD (魔法)" : "ADAPTIVE SHIELD (物理)", isMag ? "#d8b4fe" : "#fdba74", 11, 0.9);
    } else if (ev.type === "trap_detonate") {
      spawnRingVfx(wp.x, wp.z, 0x84cc16, 2.8, 0.65);
      spawnFloatText(wp.x, 3.3, wp.z, "SHROOM!", "#a3e635", 13, 1.0);
    } else if (ev.type === "dash") {
      const fw = laneToWorld(ev.from, ev.from_lat || 0);
      const tw = laneToWorld(ev.to, ev.to_lat || 0);
      spawnDashAfterimage(fw.x, fw.z, tw.x, tw.z, ev.side === 0 ? 0x60a5fa : 0xf43f5e);
    } else if (ev.type === "turret_shot") {
      const fw = laneToWorld(ev.from, ev.from_lat || 0);
      const tw = laneToWorld(ev.to, ev.to_lat || 0);
      spawnTurretShot(fw.x, fw.z, tw.x, tw.z, ev.turret_side, ev.target_champ);
      if (ev.target_champ && turretMeshes[ev.turret_side]) {
        turretMeshes[ev.turret_side].alertTimer = 1.2;
      }
    } else if (ev.type === "kill") {
      spawnRingVfx(wp.x, wp.z, 0xfacc15, 7.0, 1.1);
    } else if (ev.type === "plate") {
      spawnRingVfx(wp.x, wp.z, 0xf59e0b, 6.2, 0.9);
      spawnFloatText(wp.x, 4.6, wp.z, `+${125 * ev.plates}g PLATE`, "#fbbf24", 15, 1.4);
    } else if (ev.type === "level_up") {
      spawnLevelUpVfx(wp.x, wp.z, ev.level || 2, Boolean(ev.first));
      spawnFloatText(wp.x, 4.6, wp.z, `Lv${ev.level}!`, ev.first ? "#fde047" : "#d8b4fe", 15, 1.35);
    } else if (ev.type === "skill_up") {
      spawnFloatText(wp.x, 4.1, wp.z, `+${ev.skill} (Lv${ev.rank})`, "#7dd3fc", 12, 1.0);
    } else if (ev.type === "dmg") {
      const col = ev.dtype === "true" ? "#f8fafc" : (ev.turret ? "#facc15" : "#fb7185");
      spawnFloatText(wp.x + (Math.random() - 0.5) * 0.9, 2.7, wp.z, `-${Math.round(ev.dmg)}`, col, ev.dmg >= 140 ? 15 : 12, 0.85);
    } else if (ev.type === "cs") {
      spawnFloatText(wp.x, 1.6, wp.z, `+${ev.gold}g`, "#facc15", 12, 0.85);
    } else if (ev.type === "bush_aggro_drop") {
      spawnRingVfx(wp.x, wp.z, 0x22c55e, 2.4, 0.55);
      spawnFloatText(wp.x, 3.5, wp.z, "AGGRO DROP", "#4ade80", 12, 0.95);
    } else if (ev.type === "ward_place") {
      spawnRingVfx(wp.x, wp.z, 0xfacc15, 2.6, 0.65);
      spawnFloatText(wp.x, 3.4, wp.z, "WARD", "#fde047", 12, 0.95);
    }
  }

  // Minion shots / melee lunges
  const curMinionMap = new Map((f.minions || []).map((m) => [m.uid, m]));
  for (const m of (f.minions || [])) {
    if (!m.atk) continue;
    const obj = minionPool.get(m.uid) || getOrCreateMinionObj(m);
    const mw = laneToWorld(m.pos, m.lat || 0);
    let tw = null;
    if (m.atk === "c") {
      const ec = f.champs[1 - m.side];
      if (ec && !ec.dead) tw = laneToWorld(ec.pos, ec.lat || 0);
    } else if (m.atk === "t") {
      const et = f.turrets[1 - m.side];
      if (et && et.hp > 0) tw = laneToWorld(et.pos, et.lat || 0);
    } else if (m.atk.startsWith("m")) {
      const tm = curMinionMap.get(Number(m.atk.slice(1)));
      if (tm) tw = laneToWorld(tm.pos, tm.lat || 0);
    }
    if (!tw) continue;
    obj.atkYaw = Math.atan2(-(tw.z - mw.z), tw.x - mw.x);
    if (m.kind === "caster" || m.kind === "cannon") {
      spawnMinionShot(mw.x, mw.z, tw.x, tw.z, m.side, m.kind, m.atk === "c");
    } else {
      obj.lungeTimer = 0.24;
    }
  }
}

let latestLiveMeta = null;

let lastShopSig = "";
function updateShopBar(liveMeta, f) {
  const bar = document.getElementById("shop-bar");
  const hc = f && f.champs ? f.champs[HUMAN_SIDE] : null;
  const canShop = Boolean(liveMeta && (liveMeta.can_shop || liveMeta.at_fountain || (hc && hc.dead)));
  if (!liveMeta || !hc || !canShop) {
    bar.style.display = "none";
    lastShopSig = "";
    return;
  }
  bar.style.display = "flex";
  document.getElementById("shop-gold").textContent = `${hc.cur_gold || 0}g`;
  const shopList = liveMeta.shop || [];
  const sig = JSON.stringify(shopList);
  if (sig === lastShopSig) return;
  lastShopSig = sig;
  const wrap = document.getElementById("shop-buttons");
  wrap.innerHTML = shopList.map((opt) => {
    const icon = opt.item_id ? `<img src="${ddItemImg(opt.item_id)}" alt="" />` : "";
    const label = opt.item_id ? `${opt.label}: ${opt.item_name} (${opt.cost}g)` : `${opt.label}: -`;
    return `<button class="shop-item-btn" data-branch="${opt.branch}" ${opt.can_buy ? "" : "disabled"}>${icon}<span>${label}</span></button>`;
  }).join("");
  wrap.querySelectorAll(".shop-item-btn").forEach((b) => {
    b.onclick = () => sendCmd({ cmd: "shop", branch: b.dataset.branch });
  });
}

function onLivePacket(pkt) {
  if (!pkt || !pkt.frame) return;
  if (pkt.seq === lastSeq) return;
  const wasReset = pkt.seq < lastSeq || (currFrame && pkt.frame.t < currFrame.t - 1.0);
  lastSeq = pkt.seq;
  prevFrame = wasReset ? pkt.frame : (currFrame || pkt.frame);
  currFrame = pkt.frame;
  frameRecvTs = performance.now();

  const live = pkt.live || {};
  latestLiveMeta = live;
  livePaused = Boolean(live.paused);
  liveTerminated = Boolean(live.terminated);
  liveTickMs = Math.max(40, Number(live.tick_ms || 80));

  const pill = document.getElementById("live-conn-pill");
  pill.textContent = liveTerminated ? "ENDED" : (livePaused ? "PAUSED" : "LIVE");
  pill.classList.toggle("paused", livePaused && !liveTerminated);
  pill.classList.toggle("ended", liveTerminated);
  document.getElementById("btn-live-pause").textContent = livePaused ? "Resume (P)" : "Pause (P)";
  const bottomDock = document.getElementById("bottom-dock");
  if (bottomDock) bottomDock.classList.toggle("has-skill-pts", Number(live.skill_points || 0) > 0);

  applyLiveFrameEvents(currFrame);
  updateShopBar(live, currFrame);

  if (liveTerminated) {
    const b = currFrame.champs[0];
    const r = currFrame.champs[1];
    const hu = currFrame.champs[HUMAN_SIDE];
    const ai = currFrame.champs[AI_SIDE];
    const gDiff = hu.gold - ai.gold;
    const banner = document.getElementById("match-end-banner");
    document.getElementById("match-end-title").textContent =
      currFrame.turrets[AI_SIDE].hp <= 0 ? "VICTORY (TURRET DESTROYED)"
      : currFrame.turrets[HUMAN_SIDE].hp <= 0 ? "DEFEAT (TURRET LOST)"
      : (gDiff >= 0 ? "14:00 LANING WIN" : "14:00 LANING LOSS");
    document.getElementById("match-end-sub").textContent =
      `You (${hu.key}) ${hu.kills}/${hu.deaths} ${hu.cs}CS ${hu.gold}g  vs  AI (${ai.key}) ${ai.kills}/${ai.deaths} ${ai.cs}CS ${ai.gold}g (Gold ${gDiff >= 0 ? "+" : ""}${gDiff}g)`;
    banner.style.display = "block";
  }
}

// Connect Server-Sent Events live stream (keep only the newest tab connected so
// HTTP/1.1's 6-connection-per-origin limit never starves POST /api/input)
const liveTabId = `${Date.now()}-${Math.random().toString(36).slice(2)}`;
let evtSrc = null;
let streamSuperseded = false;

function closeLiveStream(reasonLabel) {
  streamSuperseded = true;
  if (evtSrc) {
    evtSrc.close();
    evtSrc = null;
  }
  if (reasonLabel) {
    const pill = document.getElementById("live-conn-pill");
    if (pill) {
      pill.textContent = reasonLabel;
      pill.classList.add("paused");
    }
  }
}

const tabChannel = typeof BroadcastChannel !== "undefined" ? new BroadcastChannel("toplane-live-play") : null;
if (tabChannel) {
  tabChannel.onmessage = (ev) => {
    if (ev.data && ev.data.type === "claim" && ev.data.tabId !== liveTabId) {
      closeLiveStream("OLD TAB");
    }
  };
  tabChannel.postMessage({ type: "claim", tabId: liveTabId });
}

evtSrc = new EventSource("/api/stream");
evtSrc.onmessage = (e) => {
  try { onLivePacket(JSON.parse(e.data)); } catch (_) {}
};
evtSrc.addEventListener("superseded", () => {
  closeLiveStream("OLD TAB");
});
evtSrc.onerror = () => {
  if (streamSuperseded) return;
  const pill = document.getElementById("live-conn-pill");
  if (pill) pill.textContent = "RECONNECT...";
};

window.addEventListener("pagehide", () => closeLiveStream(null));
window.addEventListener("beforeunload", () => closeLiveStream(null));

// Initial camera placement on human champion
if (currFrame && currFrame.champs[HUMAN_SIDE]) {
  const hc = currFrame.champs[HUMAN_SIDE];
  const hw = laneToWorld(hc.pos, hc.lat || 0);
  controls.target.set(hw.x, 0.5, hw.z);
  camera.position.set(hw.x + 6.0, 27.0, hw.z + 27.0);
}

const projVec = new THREE.Vector3();
function projectToScreen(wx, wy, wz) {
  projVec.set(wx, wy, wz).project(camera);
  return {
    x: (projVec.x * 0.5 + 0.5) * window.innerWidth,
    y: (-projVec.y * 0.5 + 0.5) * window.innerHeight,
    visible: projVec.z < 1.0,
  };
}

let lastTs = performance.now();
function animate(now) {
  requestAnimationFrame(animate);
  const dt = Math.min(0.05, (now - lastTs) / 1000.0);
  lastTs = now;
  if (!currFrame) {
    renderer.render(scene, camera);
    return;
  }

  const f0 = prevFrame || currFrame;
  const f1 = currFrame;
  const alpha = livePaused ? 1.0 : Math.max(0.0, Math.min(1.0, (now - frameRecvTs) / Math.max(40, liveTickMs)));

  // Turrets + Overhead HP Bars
  f1.turrets.forEach((t, i) => {
    const tm = turretMeshes[i];
    const alive = t.hp > 0;
    tm.grp.visible = alive;
    if (tm.crystal) {
      tm.crystal.visible = alive;
      tm.crystal.rotation.y += dt * 1.8;
    }
    if (tm.plates) {
      tm.plates.forEach((p, pi) => { p.visible = pi < (t.plates || 0); });
    }
    if (tm.alertTimer > 0) tm.alertTimer = Math.max(0, tm.alertTimer - dt);
    const danger = (t.heat || 0) > 0 || tm.alertTimer > 0;
    tm.rangeMat.opacity = danger ? 0.48 : (alive ? 0.20 : 0.03);
    tm.rangeMat.color.setHex(danger ? 0xfacc15 : (i === 0 ? 0x3b82f6 : 0xef4444));

    const toh = turretOhEls[i];
    if (toh) {
      if (!alive) {
        toh.style.display = "none";
      } else {
        const tw = laneToWorld(t.pos, t.lat || 0);
        const scr = projectToScreen(tw.x, 5.55, tw.z);
        toh.style.display = scr.visible ? "block" : "none";
        toh.style.left = `${scr.x}px`;
        toh.style.top = `${scr.y}px`;
        const pct = Math.max(0, Math.min(100, (t.hp / Math.max(1, t.max_hp)) * 100));
        const fillEl = toh.querySelector(".turret-oh-fill");
        if (fillEl) fillEl.style.width = `${pct}%`;
        const txtEl = toh.querySelector(".turret-oh-txt");
        if (txtEl) txtEl.textContent = `${Math.round(t.hp)} / ${Math.round(t.max_hp)}`;
      }
    }
  });

  // Bush transparency + sway
  bushVisuals.forEach((bv, bi) => {
    const occupied = f1.champs.some((c) => !c.dead && c.pos >= bv.p0 && c.pos <= bv.p1 && (c.lat || 0) >= bv.l0 && (c.lat || 0) <= bv.l1);
    bv.mat.opacity = occupied ? 0.42 : 0.92;
    bv.tufts.forEach((t, ti) => { t.rotation.x = Math.sin(now * 0.0022 + ti + bi) * 0.07; });
  });

  const aggroCount = [0, 0];
  const aggroMaxT = [0, 0];
  (f1.minions || []).forEach((m) => {
    if (m.aggro) {
      const targetSide = 1 - m.side;
      aggroCount[targetSide] += 1;
      aggroMaxT[targetSide] = Math.max(aggroMaxT[targetSide], m.aggro_t || 0);
    }
  });

  // Champions
  [0, 1].forEach((side) => {
    const c0 = f0.champs[side];
    const c1 = f1.champs[side];
    const ch = champObjs[side];
    const jumpReset = Math.abs(c1.pos - c0.pos) > 0.25;
    const tAlpha = jumpReset ? 1.0 : alpha;
    const iPos = lerp(c0.pos, c1.pos, tAlpha);
    const iLat = lerp(c0.lat || 0, c1.lat || 0, tAlpha);
    const wp = laneToWorld(iPos, iLat);
    const wp0 = laneToWorld(c0.pos, c0.lat || 0);
    const wp1 = laneToWorld(c1.pos, c1.lat || 0);
    const mdx = wp1.x - wp0.x, mdz = wp1.z - wp0.z;
    const mDist = Math.hypot(mdx, mdz);
    const moved = Math.hypot(wp.x - ch.worldX, wp.z - ch.worldZ) > 0.003;
    ch.worldX = wp.x;
    ch.worldZ = wp.z;

    let targetYaw;
    if ((c1.q_cast || 0) > 0 && c1.q_cast_facing !== undefined) {
      targetYaw = worldDirToYaw(localFacingToWorldDir(iPos, c1.q_cast_facing));
    } else if ((c1.w_cast || 0) > 0 && c1.w_cast_facing !== undefined) {
      targetYaw = worldDirToYaw(localFacingToWorldDir(iPos, c1.w_cast_facing));
    } else if (ch.aaTimer > 0 && ch.aaYaw !== null && (c1.e_spin || 0) <= 0) {
      targetYaw = ch.aaYaw;
    } else if (!jumpReset && mDist > 0.05 && ch.aaTimer <= 0 && ch.skillTimer <= 0 && (c1.e_spin || 0) <= 0) {
      targetYaw = Math.atan2(-mdz, mdx);
    } else {
      const useFacing = c1.facing !== undefined ? c1.facing : (side === 0 ? 0 : Math.PI);
      targetYaw = worldDirToYaw(localFacingToWorldDir(iPos, useFacing));
    }
    ch.worldYaw = (jumpReset || (c1.q_cast || 0) > 0 || (c1.w_cast || 0) > 0) ? targetYaw : lerpAngle(ch.worldYaw, targetYaw, ch.aaTimer > 0 ? 0.62 : 0.42);

    // Fog of war: hide enemy champion completely when unseen in an unwarded bush!
    const fogHiddenForHuman = (side === AI_SIDE) && Boolean(c1.hidden) && !c1.dead;
    ch.root.position.set(wp.x, c1.dead ? -0.9 : 0, wp.z);
    ch.root.rotation.y = ch.worldYaw;
    ch.root.visible = !c1.dead && !fogHiddenForHuman;

    const isHiddenSelf = (side === HUMAN_SIDE) && Boolean(c1.hidden) && !c1.dead;
    if (ch._lastHidden !== isHiddenSelf) {
      ch._lastHidden = isHiddenSelf;
      const applyOp = (node) => {
        if (!node) return;
        node.traverse((child) => {
          if (!child.isMesh || !child.material) return;
          const mats = Array.isArray(child.material) ? child.material : [child.material];
          mats.forEach((m) => {
            if (m._origOpacity === undefined) {
              m._origOpacity = m.opacity !== undefined ? m.opacity : 1.0;
              m._origTransparent = Boolean(m.transparent);
            }
            m.transparent = isHiddenSelf ? true : m._origTransparent;
            m.opacity = isHiddenSelf ? Math.min(0.45, m._origOpacity) : m._origOpacity;
          });
        });
      };
      applyOp(ch.builtinRig);
      applyOp(ch.customGroup);
    }

    if (ch.aaRangeRing) {
      const aaNorm = getChampAaRangeNorm(c1);
      const baseNorm = (c1.ranged || c1.key === "Teemo") ? DEFAULT_RANGED_AA_NORM : DEFAULT_MELEE_AA_NORM;
      const isBoosted = aaNorm > baseNorm + 0.004;
      updateChampAaRangeRing(ch, aaNorm, side, isHiddenSelf, isBoosted);
      ch.aaRangeRing.visible = showAaRange && !c1.dead && !fogHiddenForHuman;
    }
    ch.shieldMesh.visible = !c1.dead && !fogHiddenForHuman && (c1.w_shield > 0 || c1.shield > 1);
    if (ch.shieldMesh.visible && ch.shieldMesh.material) {
      const shCol = c1.p_shield_type === "magic" ? 0xa855f7 : (c1.p_shield_type === "physical" ? 0xf97316 : 0x38bdf8);
      ch.shieldMesh.material.color.setHex(shCol);
    }
    ch.spinGroup.visible = !c1.dead && !fogHiddenForHuman && c1.e_spin > 0;
    if (ch.spinGroup.visible) ch.spinGroup.rotation.y += dt * 13.0;

    const pState = c1.passive ? c1.passive.state : "idle";
    const showPassiveAura = !c1.dead && !fogHiddenForHuman && (
      (c1.key === "Aatrox" && pState === "ready")
      || (c1.key === "Garen" && pState === "active")
      || (c1.key === "Ambessa" && (c1.passive?.stacks || 0) > 0)
      || (c1.key === "KSante" && pState === "ready")
      || (c1.key === "Teemo" && pState === "active")
      || (c1.key === "Camille" && (pState === "ready" || pState === "active"))
    );
    if (ch.passiveAuraGroup) {
      ch.passiveAuraGroup.visible = showPassiveAura;
      if (showPassiveAura) {
        const pulse = 0.5 + 0.5 * Math.sin(now * (c1.key === "Garen" ? 0.0045 : 0.0075));
        ch.passiveRingMat.opacity = 0.48 + 0.38 * pulse;
        ch.passiveHaloMat.opacity = (c1.key === "Garen" ? 0.18 : 0.14) + 0.16 * pulse;
        ch.passiveAuraGroup.rotation.y += dt * (c1.key === "Garen" ? 0.9 : 1.6);
      }
    }
    if (ch.aatroxBladeMat && ch.aatroxCoreMat) {
      const aaReady = !c1.dead && pState === "ready";
      if (aaReady) {
        const pulse = 0.5 + 0.5 * Math.sin(now * 0.009);
        ch.aatroxBladeMat.emissive.setHex(0xea580c);
        ch.aatroxBladeMat.emissiveIntensity = 0.9 + 0.9 * pulse;
        ch.aatroxCoreMat.emissive.setHex(0xfacc15);
        ch.aatroxCoreMat.emissiveIntensity = 1.1 + 1.0 * pulse;
      } else {
        ch.aatroxBladeMat.emissive.setHex(0x450a0a);
        ch.aatroxBladeMat.emissiveIntensity = 0.7;
        ch.aatroxCoreMat.emissive.setHex(0x991b1b);
        ch.aatroxCoreMat.emissiveIntensity = 0.9;
      }
    }
    if (ch.camilleBladeMat) {
      const q2Ready = !c1.dead && (c1.q2_win || 0) > 0 && (c1.q2_elapsed || 0) >= 1.5;
      const q2Charging = !c1.dead && (c1.q2_win || 0) > 0 && (c1.q2_elapsed || 0) < 1.5;
      const q1Armed = !c1.dead && (c1.q1_buff || 0) > 0;
      if (q2Ready) {
        const pulse = 0.5 + 0.5 * Math.sin(now * 0.016);
        ch.camilleBladeMat.emissive.setHex(0xe0f2fe);
        ch.camilleBladeMat.emissiveIntensity = 1.2 + 0.9 * pulse;
      } else if (q2Charging) {
        ch.camilleBladeMat.emissive.setHex(0xf59e0b);
        ch.camilleBladeMat.emissiveIntensity = 0.95;
      } else if (q1Armed) {
        ch.camilleBladeMat.emissive.setHex(0x38bdf8);
        ch.camilleBladeMat.emissiveIntensity = 1.0;
      } else {
        ch.camilleBladeMat.emissive.setHex(0x0284c7);
        ch.camilleBladeMat.emissiveIntensity = 0.55;
      }
    }
    if (ch.dariusAxeMat) {
      if ((c1.darius_might || 0) > 0) {
        const pulse = 0.5 + 0.5 * Math.sin(now * 0.016);
        ch.dariusAxeMat.emissive.setHex(0xef4444);
        ch.dariusAxeMat.emissiveIntensity = 1.2 + 0.8 * pulse;
      } else if ((c1.darius_w_buff || 0) > 0) {
        ch.dariusAxeMat.emissive.setHex(0xf97316);
        ch.dariusAxeMat.emissiveIntensity = 1.0;
      } else {
        ch.dariusAxeMat.emissive.setHex(0x7f1d1d);
        ch.dariusAxeMat.emissiveIntensity = 0.35;
      }
    }
    if (ch.fioraRapierMat) {
      if ((c1.fiora_w_parry || 0) > 0) {
        ch.fioraRapierMat.emissive.setHex(0xfef08a);
        ch.fioraRapierMat.emissiveIntensity = 1.8;
      } else if ((c1.fiora_e_charges || 0) > 0) {
        ch.fioraRapierMat.emissive.setHex(0xf472b6);
        ch.fioraRapierMat.emissiveIntensity = 1.2;
      } else if ((c1.fiora_r_rem || 0) > 0) {
        ch.fioraRapierMat.emissive.setHex(0xf43f5e);
        ch.fioraRapierMat.emissiveIntensity = 1.1;
      } else {
        ch.fioraRapierMat.emissive.setHex(0xfbbf24);
        ch.fioraRapierMat.emissiveIntensity = 0.35;
      }
    }
    if (ch.settKnuckleMat) {
      const gritPct = (c1.sett_max_grit || 0) > 0 ? (c1.sett_grit || 0) / c1.sett_max_grit : 0;
      if ((c1.sett_w_cast || 0) > 0) {
        ch.settKnuckleMat.emissive.setHex(0xfef08a);
        ch.settKnuckleMat.emissiveIntensity = 2.0;
      } else if ((c1.sett_q_charges || 0) > 0) {
        ch.settKnuckleMat.emissive.setHex(0xf97316);
        ch.settKnuckleMat.emissiveIntensity = 1.4;
      } else if (gritPct >= 0.5) {
        ch.settKnuckleMat.emissive.setHex(0xfbbf24);
        ch.settKnuckleMat.emissiveIntensity = 0.8 + gritPct * 0.9;
      } else {
        ch.settKnuckleMat.emissive.setHex(0xd97706);
        ch.settKnuckleMat.emissiveIntensity = 0.4;
      }
    }
    if (ch.mordeMaceMat) {
      if ((c1.morde_r_rem || 0) > 0) {
        ch.mordeMaceMat.emissive.setHex(0x5eead4);
        ch.mordeMaceMat.emissiveIntensity = 2.0;
      } else if ((c1.morde_p_active || 0) > 0 || (c1.morde_q_cast || 0) > 0) {
        ch.mordeMaceMat.emissive.setHex(0x2dd4bf);
        ch.mordeMaceMat.emissiveIntensity = 1.4;
      } else {
        ch.mordeMaceMat.emissive.setHex(0x14b8a6);
        ch.mordeMaceMat.emissiveIntensity = 0.55;
      }
    }

    if (ch.aaTimer > 0) ch.aaTimer = Math.max(0, ch.aaTimer - dt);
    if (ch.skillTimer > 0) ch.skillTimer = Math.max(0, ch.skillTimer - dt);
    if (c1.dead || jumpReset) ch.knockupTimer = 0;
    else if (ch.knockupTimer > 0) ch.knockupTimer = Math.max(0, ch.knockupTimer - dt);

    let liftY = 0;
    let knockTilt = 0;
    if (!c1.dead && ch.knockupTimer > 0 && ch.knockupDuration > 0) {
      const kp = 1.0 - ch.knockupTimer / ch.knockupDuration;
      const arc = Math.pow(Math.max(0, Math.sin(Math.PI * kp)), 0.72);
      liftY = (ch.knockupHeight || 2.2) * arc;
      knockTilt = -0.34 * arc;
    } else if (!c1.dead && (c1.r_untargetable || 0) > 0) {
      const rp = Math.max(0, Math.min(1, 1.0 - c1.r_untargetable / 0.6));
      liftY = 2.6 * Math.sin(Math.PI * rp);
    }
    ch.builtinRig.position.y = liftY;
    ch.builtinRig.rotation.x = knockTilt;
    if (ch.customGroup) {
      ch.customGroup.position.y = ch.yOff + liftY;
      ch.customGroup.rotation.x = knockTilt;
    }
    ch.shieldMesh.position.y = 1.25 + liftY;
    ch.spinGroup.position.y = liftY;

    updateAatroxQTelegraph(side, c1, iPos, wp.x, wp.z, now, fogHiddenForHuman);
    updateCamilleWCone(side, c1, iPos, wp.x, wp.z, now, fogHiddenForHuman);
    updateDariusQWindup(side, c1, wp.x, wp.z, now, fogHiddenForHuman);
    const oppC1 = f1.champs[1 - side];
    const owp = laneToWorld(oppC1.pos, oppC1.lat || 0);
    updateFioraVisuals(side, c1, oppC1, wp.x, wp.z, owp.x, owp.z, now, fogHiddenForHuman);
    updateSettVisuals(side, c1, wp.x, wp.z, now, fogHiddenForHuman);
    updateMordeVisuals(side, c1, wp.x, wp.z, now, fogHiddenForHuman);

    if (ch.mixer) {
      ch.mixer.update(dt);
      if (c1.dead) playGlbSlot(ch, "death");
      else if ((c1.q_cast || 0) > 0) playGlbSlot(ch, "q");
      else if (c1.e_spin > 0) playGlbSlot(ch, "e");
      else if (ch.skillTimer > 0 && ch.lastSkill) playGlbSlot(ch, ch.lastSkill.toLowerCase().slice(0, 1));
      else if (ch.aaTimer > 0) playGlbSlot(ch, "attack");
      else if (c1.recall > 0) playGlbSlot(ch, "recall");
      else if (moved) playGlbSlot(ch, "run");
      else playGlbSlot(ch, "idle");
    } else {
      const walkSwing = (moved && (c1.q_cast || 0) <= 0 && (c1.w_cast || 0) <= 0) ? Math.sin(now * 0.015) * 0.45 : 0;
      ch.leftLeg.rotation.z = walkSwing;
      ch.rightLeg.rotation.z = -walkSwing;
      if (applyAatroxQMotion(ch, c1, liftY, knockTilt)) {
        // Handled by Aatrox Q1/Q2/Q3 windup & slam motion
      } else if (applyAatroxWMotion(ch, c1, liftY, knockTilt)) {
        // Handled by Aatrox W cast & chain-throw motion
      } else if (c1.e_spin > 0) {
        ch.builtinRig.position.x = 0;
        ch.builtinRig.rotation.z = 0;
        ch.builtinRig.rotation.y += dt * 15.0;
        ch.weaponPivot.rotation.set(0, 0.8, 0);
        ch.offhandPivot.rotation.set(0, -0.8, 0);
      } else if (ch.aaTimer > 0) {
        const p = 1.0 - ch.aaTimer / Math.max(0.01, ch.aaDuration || 0.42);
        let wZ = 0, wY = 0, bodyY = 0, lungeX = 0;
        if (p < 0.30) { const u = p / 0.30; wZ = 0.78 * u; wY = -0.68 * u; bodyY = -0.34 * u; lungeX = -0.14 * u; }
        else if (p < 0.62) { const u = (p - 0.30) / 0.32; wZ = lerp(0.78, -1.42, u); wY = lerp(-0.68, 1.18, u); bodyY = lerp(-0.34, 0.50, u); lungeX = lerp(-0.14, 0.40, u); }
        else { const u = (p - 0.62) / 0.38; wZ = lerp(-1.42, 0.0, u); wY = lerp(1.18, 0.0, u); bodyY = lerp(0.50, 0.0, u); lungeX = lerp(0.40, 0.0, u); }
        ch.builtinRig.position.x = lungeX;
        ch.builtinRig.rotation.y = bodyY;
        ch.builtinRig.rotation.z = 0;
        ch.weaponPivot.rotation.set(0, wY, wZ);
      } else {
        ch.builtinRig.position.x = 0;
        ch.builtinRig.rotation.y = 0;
        ch.builtinRig.rotation.z = 0;
        ch.weaponPivot.rotation.set(0, 0, 0);
        ch.offhandPivot.rotation.set(0, 0, 0);
      }
      if (c1.recall > 0 && Math.random() < 0.25) {
        spawnRingVfx(wp.x, wp.z, 0x38bdf8, 1.8, 0.18);
      }
    }

    // Overhead HUD (Authentic LoL-style minimal bar: Level + Name, HP + Shield, Resource if any, CC/Channel only)
    const oh = ohEls[side];
    if (c1.dead || fogHiddenForHuman) {
      oh.style.display = "none";
    } else {
      const scr = projectToScreen(wp.x, 3.15 + liftY * 0.85, wp.z);
      oh.style.display = scr.visible ? "block" : "none";
      oh.style.left = `${scr.x}px`;
      oh.style.top = `${scr.y}px`;
      const hpFrac = Math.max(0, Math.min(1, c1.hp / Math.max(1, c1.max_hp)));
      const shFrac = Math.max(0, Math.min(1 - hpFrac, (c1.shield || 0) / Math.max(1, c1.max_hp)));
      oh.querySelector(".oh-name").textContent = `Lv${c1.lvl} ${c1.key}`;
      oh.querySelector(".oh-action").textContent = "";
      const hpFill = oh.querySelector(".oh-hp-fill");
      hpFill.style.width = `${hpFrac * 100}%`;
      hpFill.style.background = side === HUMAN_SIDE ? "#22c55e" : "#ef4444";
      const shFill = oh.querySelector(".oh-shield-fill");
      shFill.style.left = `${hpFrac * 100}%`;
      shFill.style.width = `${shFrac * 100}%`;
      const resBox = oh.querySelector(".oh-res-box");
      if (c1.max_res > 0) {
        resBox.style.display = "block";
        const resFill = oh.querySelector(".oh-res-fill");
        resFill.style.width = `${Math.max(0, Math.min(100, (c1.res / c1.max_res) * 100))}%`;
        resFill.style.background = c1.key === "Ambessa" ? "#eab308" : "#38bdf8";
      } else {
        resBox.style.display = "none";
      }

      const st = [];
      const oppC1 = f1.champs[1 - side];
      if (ch.knockupTimer > 0 || (c1.suppress || 0) > 0) st.push(`<span class="oh-cc-pill">${c1.key === "Camille" || (oppC1 && oppC1.key === "Camille") ? "STUNNED" : "AIRBORNE"}</span>`);
      if (c1.silence > 0) st.push(`<span class="oh-cc-pill">SILENCED</span>`);
      if (c1.blind > 0) st.push(`<span style="color:#d8b4fe;">BLIND</span>`);
      if ((c1.r_untargetable || 0) > 0) st.push(`<span style="color:#e0f2fe;font-weight:700;">UNTARGETABLE</span>`);
      if ((c1.e_wall || 0) > 0) st.push(`<span style="color:#38bdf8;font-weight:700;">WALL PERCH (E2)</span>`);
      if ((c1.q2_win || 0) > 0) {
        const q2Ready = (c1.q2_elapsed || 0) >= 1.5;
        st.push(q2Ready ? `<span style="color:#f8fafc;font-weight:700;">Q2 TRUE!</span>` : `<span style="color:#fbbf24;">Q2 ${(1.5 - (c1.q2_elapsed || 0)).toFixed(1)}s</span>`);
      }
      if (oppC1 && (oppC1.r_zone || 0) > 0) st.push(`<span style="color:#38bdf8;font-weight:700;">TRAPPED (R)</span>`);
      if (c1.recall > 0) st.push(`<span>RECALL ${c1.recall.toFixed(1)}s</span>`);
      if (c1.tp > 0) st.push(`<span>TP ${c1.tp.toFixed(1)}s</span>`);
      oh.querySelector(".oh-status").innerHTML = st.join("");
    }
  });

  // Aim direction line from human champion toward cursor
  const hcObj = champObjs[HUMAN_SIDE];
  const hc1 = f1.champs[HUMAN_SIDE];
  if (hc1 && !hc1.dead && cursorReticle.visible) {
    const posAttr = aimLine.geometry.getAttribute("position");
    posAttr.setXYZ(0, hcObj.worldX, 0.14, hcObj.worldZ);
    const dx = cursorWorld.x - hcObj.worldX;
    const dz = cursorWorld.z - hcObj.worldZ;
    const d = Math.hypot(dx, dz);
    const maxLen = 6.5;
    const scale = d > maxLen ? maxLen / d : 1.0;
    posAttr.setXYZ(1, hcObj.worldX + dx * scale, 0.14, hcObj.worldZ + dz * scale);
    posAttr.needsUpdate = true;
    aimLine.visible = true;
  } else {
    aimLine.visible = false;
  }

  // Minions
  const f0MinionMap = new Map((f0.minions || []).map((m) => [m.uid, m]));
  const aliveUids = new Set();
  (f1.minions || []).forEach((m1) => {
    aliveUids.add(m1.uid);
    const m0 = f0MinionMap.get(m1.uid) || m1;
    const obj = getOrCreateMinionObj(m1);
    const wp = laneToWorld(lerp(m0.pos, m1.pos, alpha), lerp(m0.lat || 0, m1.lat || 0, alpha));
    let yaw = worldDirToYaw(curveTangentAt(m1.pos).multiplyScalar(m1.side === 0 ? 1 : -1));
    if (m1.aggro && f1.champs[1 - m1.side] && !f1.champs[1 - m1.side].dead) {
      const ew = laneToWorld(f1.champs[1 - m1.side].pos, f1.champs[1 - m1.side].lat || 0);
      yaw = Math.atan2(-(ew.z - wp.z), ew.x - wp.x);
    } else if (obj.atkYaw !== null && (m1.atk || obj.lungeTimer > 0)) {
      yaw = obj.atkYaw;
    }
    let lungeOff = 0;
    if (obj.lungeTimer > 0) {
      obj.lungeTimer = Math.max(0, obj.lungeTimer - dt);
      lungeOff = Math.sin((obj.lungeTimer / 0.24) * Math.PI) * 0.42;
    }
    obj.grp.position.set(wp.x + Math.cos(yaw) * lungeOff, 0, wp.z - Math.sin(yaw) * lungeOff);
    obj.grp.rotation.y = yaw;
    obj.aggroRing.visible = Boolean(m1.aggro);
    const enemyChamp = f1.champs[1 - m1.side];
    if (m1.aggro && enemyChamp && !enemyChamp.dead && !(1 - m1.side === AI_SIDE && enemyChamp.hidden)) {
      const ec = champObjs[1 - m1.side];
      const posAttr = obj.aggroBeam.geometry.getAttribute("position");
      posAttr.setXYZ(0, wp.x, 0.9, wp.z);
      posAttr.setXYZ(1, ec.worldX, 1.35, ec.worldZ);
      posAttr.needsUpdate = true;
      obj.aggroBeam.visible = true;
    } else {
      obj.aggroBeam.visible = false;
    }
    const scr = projectToScreen(wp.x, m1.kind === "cannon" ? 1.85 : 1.45, wp.z);
    obj.dom.style.display = scr.visible ? "block" : "none";
    obj.dom.style.left = `${scr.x}px`;
    obj.dom.style.top = `${scr.y}px`;
    const mFill = obj.dom.querySelector(".minion-oh-fill");
    if (mFill) mFill.style.width = `${Math.max(0, Math.min(100, (m1.hp / Math.max(1, m1.max_hp)) * 100))}%`;
    obj.dom.classList.toggle("aggro", Boolean(m1.aggro));
  });
  for (const [uid, obj] of minionPool.entries()) {
    if (!aliveUids.has(uid)) {
      scene.remove(obj.grp);
      scene.remove(obj.aggroBeam);
      obj.aggroBeam.geometry.dispose();
      obj.aggroBeam.material.dispose();
      obj.dom.remove();
      minionPool.delete(uid);
    }
  }

  // Traps & Wards
  const aliveTraps = new Set();
  (f1.traps || []).forEach((tr) => {
    if (tr.side === AI_SIDE && tr.armed) return; // Enemy armed shrooms stay stealthed
    aliveTraps.add(tr.uid);
    const obj = getOrCreateTrapObj(tr);
    const wp = laneToWorld(tr.pos, tr.lat || 0);
    obj.grp.position.set(wp.x, 0, wp.z);
    obj.ring.visible = Boolean(tr.armed);
  });
  for (const [uid, obj] of trapPool.entries()) {
    if (!aliveTraps.has(uid)) { scene.remove(obj.grp); trapPool.delete(uid); }
  }

  const aliveWards = new Set();
  (f1.wards || []).forEach((w) => {
    aliveWards.add(w.uid);
    const obj = getOrCreateWardObj(w);
    const wp = laneToWorld(w.pos, w.lat || 0);
    obj.grp.position.set(wp.x, 0, wp.z);
    obj.ring.rotation.z += dt * 0.8;
  });
  for (const [uid, obj] of wardPool.entries()) {
    if (!aliveWards.has(uid)) { scene.remove(obj.grp); wardPool.delete(uid); }
  }

  // Aatrox W live cast/projectile & rectangular tether + Camille R hexagonal cage
  [0, 1].forEach((side) => {
    updateAatroxWCastAndProj(side, f1.champs[side], now);
    updateAatroxWTether(side, f1.champs[side], f1.champs[1 - side], champObjs[1 - side], now);
    updateCamilleRZone(side, f1.champs[side], now);
  });

  // VFX & Floating Text
  for (let i = vfxList.length - 1; i >= 0; i--) {
    const v = vfxList[i];
    v.age += dt;
    const p = Math.min(1.0, v.age / v.maxAge);
    v.update(dt, v.age, p);
    if (v.age >= v.maxAge) {
      scene.remove(v.mesh);
      if (v.dispose) v.dispose();
      vfxList.splice(i, 1);
    }
  }
  for (let i = floatTexts.length - 1; i >= 0; i--) {
    const ft = floatTexts[i];
    ft.age += dt;
    const p = Math.min(1.0, ft.age / ft.maxAge);
    const scr = projectToScreen(ft.wx, ft.wy + p * 1.6, ft.wz);
    ft.el.style.display = scr.visible ? "block" : "none";
    ft.el.style.left = `${scr.x}px`;
    ft.el.style.top = `${scr.y}px`;
    ft.el.style.opacity = String(1.0 - p);
    if (ft.age >= ft.maxAge) { ft.el.remove(); floatTexts.splice(i, 1); }
  }

  // Selection highlight ring for Left-Click inspected target
  if (selectedTarget) {
    let sx = null, sz = null, sScale = 1.0, sColor = 0xfacc15;
    if (selectedTarget.kind === "champ") {
      const sc = f1.champs[selectedTarget.side];
      if (sc && !sc.dead && !(selectedTarget.side === AI_SIDE && sc.hidden)) {
        sx = champObjs[selectedTarget.side].worldX;
        sz = champObjs[selectedTarget.side].worldZ;
        sScale = 1.15;
        sColor = selectedTarget.side === HUMAN_SIDE ? 0x4ade80 : 0xf87171;
      }
    } else if (selectedTarget.kind === "minion") {
      const mObj = minionPool.get(selectedTarget.uid);
      if (mObj) {
        sx = mObj.grp.position.x;
        sz = mObj.grp.position.z;
        sScale = 0.72;
      }
    } else if (selectedTarget.kind === "turret") {
      const st = f1.turrets && f1.turrets[selectedTarget.side];
      if (st && st.hp > 0) {
        const tw = laneToWorld(st.pos, st.lat || 0);
        sx = tw.x;
        sz = tw.z;
        sScale = 2.05;
        sColor = selectedTarget.side === HUMAN_SIDE ? 0x60a5fa : 0xf87171;
      }
    }
    if (sx !== null) {
      targetInspectRing.visible = true;
      targetInspectRing.position.set(sx, 0.13, sz);
      targetInspectRing.scale.setScalar(sScale);
      targetInspectRingMat.color.setHex(sColor);
      targetInspectRing.rotation.z += dt * 1.4;
    } else {
      targetInspectRing.visible = false;
    }
  } else {
    targetInspectRing.visible = false;
  }

  // Authentic LoL Camera: Free (Edge Pan + Minimap + Middle Drag), Space-hold center, Lock (Y), Auto, Overview
  let targetX = null;
  let targetZ = null;
  let desiredOffset = new THREE.Vector3(6.0, 27.0, 27.0);
  if (minimapPeekWorld) {
    targetX = minimapPeekWorld.x;
    targetZ = minimapPeekWorld.z;
  } else if (spaceHeld || camMode === "lock") {
    targetX = champObjs[HUMAN_SIDE].worldX;
    targetZ = champObjs[HUMAN_SIDE].worldZ;
  } else if (camMode === "overview") {
    targetX = centerWorld.x + 8.0;
    targetZ = centerWorld.z + 18.0;
    desiredOffset.set(16.0, 72.0, 56.0);
  } else if (camMode === "auto") {
    const b1 = f1.champs[0], r1 = f1.champs[1];
    if (!b1.dead && !r1.dead && Math.abs(b1.pos - r1.pos) <= 0.24) {
      targetX = (champObjs[0].worldX + champObjs[1].worldX) * 0.5;
      targetZ = (champObjs[0].worldZ + champObjs[1].worldZ) * 0.5;
    } else {
      targetX = champObjs[HUMAN_SIDE].worldX;
      targetZ = champObjs[HUMAN_SIDE].worldZ;
    }
  } else if (camMode === "free" && pointerInWindow && !minimapDragging && pointerClientX >= 0) {
    let panX = 0;
    let panY = 0;
    if (pointerClientX <= EDGE_PAN_MARGIN) panX = -1;
    else if (pointerClientX >= window.innerWidth - EDGE_PAN_MARGIN) panX = 1;
    if (pointerClientY <= EDGE_PAN_MARGIN) panY = 1;
    else if (pointerClientY >= window.innerHeight - EDGE_PAN_MARGIN) panY = -1;
    if (panX !== 0 || panY !== 0) {
      const camFwd = new THREE.Vector3();
      camera.getWorldDirection(camFwd);
      camFwd.y = 0;
      if (camFwd.lengthSq() > 1e-6) camFwd.normalize();
      const camRight = new THREE.Vector3(-camFwd.z, 0, camFwd.x);
      const moveVec = new THREE.Vector3()
        .addScaledVector(camRight, panX)
        .addScaledVector(camFwd, panY)
        .normalize()
        .multiplyScalar(EDGE_PAN_SPEED * dt);
      moveCameraToWorld(controls.target.x + moveVec.x, controls.target.z + moveVec.z);
    }
  }
  if (targetX !== null) {
    const prevTgt = controls.target.clone();
    const lerpK = minimapPeekWorld ? 0.35 : (spaceHeld ? 0.25 : 0.14);
    const newTgt = new THREE.Vector3(lerp(prevTgt.x, targetX, lerpK), 0.5, lerp(prevTgt.z, targetZ, lerpK));
    const delta = newTgt.clone().sub(prevTgt);
    controls.target.copy(newTgt);
    if (camMode === "overview") camera.position.lerp(newTgt.clone().add(desiredOffset), 0.08);
    else camera.position.add(delta);
  }
  // Keep camera target inside map bounds even after middle-mouse pan
  if (Math.abs(controls.target.x) > CAM_BOUNDS || Math.abs(controls.target.z) > CAM_BOUNDS) {
    moveCameraToWorld(controls.target.x, controls.target.z);
  }
  controls.update();

  // HUD refresh on new server tick
  if (lastSeq !== lastUiSeq) {
    lastUiSeq = lastSeq;
    const b = f1.champs[0], r = f1.champs[1];
    document.getElementById("sb-clock").textContent = fmtTime(f1.t);
    document.getElementById("sb-blue-txt").textContent = `Lv${b.lvl} ${b.kills}/${b.deaths} · ${b.cs}CS · ${b.gold}g`;
    document.getElementById("sb-red-txt").textContent = `Lv${r.lvl} ${r.kills}/${r.deaths} · ${r.cs}CS · ${r.gold}g`;
    const gd = b.gold - r.gold;
    document.getElementById("sb-diff").textContent = `G ${gd >= 0 ? "+" : ""}${gd}`;
    const xd = (b.xp || 0) - (r.xp || 0);
    const xpEl = document.getElementById("sb-xp-diff");
    xpEl.textContent = `XP ${xd >= 0 ? "+" : ""}${xd}`;
    xpEl.classList.toggle("lead-blue", xd > 0);
    xpEl.classList.toggle("lead-red", xd < 0);
    const humanSkillUp = latestLiveMeta
      ? { skillPoints: Number(latestLiveMeta.skill_points || 0), canLevel: latestLiveMeta.can_level || {} }
      : null;
    updateChampHud("hud-blue", b, r, f1.actions[0], true, HUMAN_SIDE === 0 ? humanSkillUp : null);
    updateChampHud("hud-red", r, b, f1.actions[1], false, HUMAN_SIDE === 1 ? humanSkillUp : null);
    updateTargetPanel(f1);
  }

  // Redraw minimap + white camera viewport box smoothly every frame
  drawMinimap(f1);
  {
    const [vx, vy] = worldToMM(controls.target.x, controls.target.z);
    const camDist = camera.position.distanceTo(controls.target);
    const boxH = Math.max(12, Math.min(72, (camDist * 0.62 / WORLD_SPAN) * mmCanvas.height));
    const boxW = Math.max(16, Math.min(96, boxH * (window.innerWidth / Math.max(1, window.innerHeight))));
    mmCtx.strokeStyle = "rgba(248, 250, 252, 0.85)";
    mmCtx.lineWidth = 1.25;
    mmCtx.strokeRect(vx - boxW * 0.5, vy - boxH * 0.5, boxW, boxH);
  }

  renderer.render(scene, camera);
}

requestAnimationFrame(animate);
