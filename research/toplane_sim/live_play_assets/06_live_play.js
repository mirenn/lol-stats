// Live 1v1 Human vs Trained AI Client (LoL-style Right-Click Move/Attack + Cursor-Aimed QWER)
const HUMAN_SIDE = Number(LIVE_CFG.human_side || 0);
const AI_SIDE = 1 - HUMAN_SIDE;

// Reconfigure OrbitControls so Right-Click is dedicated to LoL move/attack orders
controls.mouseButtons = {
  LEFT: THREE.MOUSE.PAN,
  MIDDLE: THREE.MOUSE.ROTATE,
  RIGHT: null,
};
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
let lastRightDragSentTs = 0;
let spaceHeld = false;
let camMode = "lock";
let showAaRange = true;
let livePaused = false;
let liveTerminated = false;
let liveTickMs = 80;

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

function pickEnemyAtWorld(wx, wz) {
  if (!currFrame) return null;
  const enemyChamp = currFrame.champs[AI_SIDE];
  if (enemyChamp && !enemyChamp.dead && !enemyChamp.hidden) {
    const ecw = laneToWorld(enemyChamp.pos, enemyChamp.lat || 0);
    if (Math.hypot(wx - ecw.x, wz - ecw.z) <= 2.1) {
      return { kind: "champ", x: ecw.x, z: ecw.z };
    }
  }
  let bestM = null;
  let bestMD = 1.65;
  (currFrame.minions || []).forEach((m) => {
    if (m.side === HUMAN_SIDE) return;
    const mw = laneToWorld(m.pos, m.lat || 0);
    const d = Math.hypot(wx - mw.x, wz - mw.z);
    if (d < bestMD) {
      bestMD = d;
      bestM = { kind: "minion", uid: m.uid, x: mw.x, z: mw.z };
    }
  });
  if (bestM) return bestM;
  const et = currFrame.turrets && currFrame.turrets[AI_SIDE];
  if (et && et.hp > 0) {
    const tw = laneToWorld(et.pos, et.lat || 0);
    if (Math.hypot(wx - tw.x, wz - tw.z) <= 3.0) {
      return { kind: "turret", x: tw.x, z: tw.z };
    }
  }
  return null;
}

function updatePointerFromEvent(e) {
  const rect = canvas.getBoundingClientRect();
  pointerNdc.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
  pointerNdc.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(pointerNdc, camera);
  if (raycaster.ray.intersectPlane(groundPlane, rayHitPt)) {
    cursorWorld.copy(rayHitPt);
    cursorLane = worldToLane(rayHitPt.x, rayHitPt.z);
    hoveredEnemy = pickEnemyAtWorld(rayHitPt.x, rayHitPt.z);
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
    return;
  }
  if (!isDrag) {
    spawnClickMarkerVfx(cursorWorld.x, cursorWorld.z, 0x22c55e, 0.85, 0.40);
  }
  sendCmd({ cmd: "move", pos: cursorLane.pos, lat: cursorLane.lat });
}

canvas.addEventListener("pointermove", (e) => {
  updatePointerFromEvent(e);
  if (rightMouseDown) {
    const now = performance.now();
    if (now - lastRightDragSentTs >= 90) {
      lastRightDragSentTs = now;
      issueRightClickOrder(true);
    }
  }
});

canvas.addEventListener("pointerdown", (e) => {
  updatePointerFromEvent(e);
  if (e.button === 2) {
    e.preventDefault();
    rightMouseDown = true;
    lastRightDragSentTs = performance.now();
    issueRightClickOrder(false);
  }
});

window.addEventListener("pointerup", (e) => {
  if (e.button === 2) rightMouseDown = false;
});

// Keyboard bindings (LoL standard; uses e.code so Japanese IME ON still works)
window.addEventListener("keydown", (e) => {
  if (e.target && (e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA")) return;
  const code = e.code || "";
  const k = (e.key || "").toLowerCase();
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
    camMode = camMode === "lock" ? "free" : "lock";
    document.querySelectorAll(".cam-btn").forEach((b) => b.classList.toggle("active", b.dataset.cam === camMode));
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
    camMode = btn.dataset.cam;
    document.querySelectorAll(".cam-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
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
      } else {
        spawnAaSlashVfx(wp.x, wp.z, txW, tzW, ev.side, tgtKind, Boolean(ev.empowered));
      }
      if (ev.missed) spawnFloatText(txW, 3.2, tzW, "MISS (BLIND)", "#c084fc", 11, 0.85);
      else if (ev.garen_q && tw) spawnFloatText(tw.x, 3.5, tw.z, tgtKind === "champ" ? "Q SILENCE!" : "Q STRIKE", "#fde047", 12, 0.9);
      else if (ev.empowered && tw && !ev.ranged) spawnFloatText(tw.x, 3.3, tw.z, ev.passive_proc ? "PASSIVE AA" : "EMP AA", "#fb923c", 11, 0.85);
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

let lastSkillUpSig = "";
function updateSkillUpBar(liveMeta, f) {
  const bar = document.getElementById("skill-up-bar");
  if (!bar) return;
  const hc = f && f.champs ? f.champs[HUMAN_SIDE] : null;
  const pts = liveMeta ? Number(liveMeta.skill_points || 0) : 0;
  if (!liveMeta || !hc || pts <= 0) {
    bar.style.display = "none";
    lastSkillUpSig = "";
    return;
  }
  bar.style.display = "flex";
  const ptsEl = document.getElementById("skill-up-pts");
  if (ptsEl) ptsEl.textContent = `+${pts}`;
  const canLevel = liveMeta.can_level || {};
  const ranks = hc.ranks || [0, 0, 0, 0];
  const sig = JSON.stringify({ pts, canLevel, ranks, key: hc.key });
  if (sig === lastSkillUpSig) return;
  lastSkillUpSig = sig;
  const wrap = document.getElementById("skill-up-buttons");
  wrap.innerHTML = ["Q", "W", "E", "R"].map((sk, idx) => {
    const ok = Boolean(canLevel[sk]);
    const r = ranks[idx] || 0;
    return `<button class="skill-up-btn" data-skill="${sk}" ${ok ? "" : "disabled"} title="Shift+${sk} / Ctrl+${sk}"><img src="${ddSpellImg(hc.key, sk)}" alt="${sk}" /><span>+${sk} (${r}→${r + 1})</span></button>`;
  }).join("");
  wrap.querySelectorAll(".skill-up-btn").forEach((b) => {
    b.onclick = () => sendCmd({ cmd: "level_up", skill: b.dataset.skill });
  });
}

let lastShopSig = "";
function updateShopBar(liveMeta, f) {
  const bar = document.getElementById("shop-bar");
  const hc = f && f.champs ? f.champs[HUMAN_SIDE] : null;
  if (!liveMeta || !hc || !liveMeta.at_fountain) {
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
  livePaused = Boolean(live.paused);
  liveTerminated = Boolean(live.terminated);
  liveTickMs = Math.max(40, Number(live.tick_ms || 80));

  const pill = document.getElementById("live-conn-pill");
  pill.textContent = liveTerminated ? "ENDED" : (livePaused ? "PAUSED" : "LIVE");
  pill.classList.toggle("paused", livePaused && !liveTerminated);
  pill.classList.toggle("ended", liveTerminated);
  document.getElementById("btn-live-pause").textContent = livePaused ? "Resume (P)" : "Pause (P)";

  applyLiveFrameEvents(currFrame);
  updateSkillUpBar(live, currFrame);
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

// Connect Server-Sent Events live stream
const evtSrc = new EventSource("/api/stream");
evtSrc.onmessage = (e) => {
  try { onLivePacket(JSON.parse(e.data)); } catch (_) {}
};
evtSrc.onerror = () => {
  const pill = document.getElementById("live-conn-pill");
  pill.textContent = "RECONNECT...";
};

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

  // Turrets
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
    ch.spinGroup.visible = !c1.dead && !fogHiddenForHuman && c1.e_spin > 0;
    if (ch.spinGroup.visible) ch.spinGroup.rotation.y += dt * 13.0;

    const pState = c1.passive ? c1.passive.state : "idle";
    const showPassiveAura = !c1.dead && !fogHiddenForHuman && (
      (c1.key === "Aatrox" && pState === "ready")
      || (c1.key === "Garen" && pState === "active")
      || (c1.key === "Ambessa" && (c1.passive?.stacks || 0) > 0)
      || (c1.key === "KSante" && pState === "ready")
      || (c1.key === "Teemo" && pState === "active")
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
      if (ch.knockupTimer > 0 || (c1.suppress || 0) > 0) st.push(`<span class="oh-cc-pill">AIRBORNE</span>`);
      if (c1.silence > 0) st.push(`<span class="oh-cc-pill">SILENCED</span>`);
      if (c1.blind > 0) st.push(`<span style="color:#d8b4fe;">BLIND</span>`);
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

  // Aatrox W live cast/projectile & rectangular tether
  [0, 1].forEach((side) => {
    updateAatroxWCastAndProj(side, f1.champs[side], now);
    updateAatroxWTether(side, f1.champs[side], f1.champs[1 - side], champObjs[1 - side], now);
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

  // Camera tracking (Lock on Human, Space-hold center, Auto Duel, or Overview)
  let targetX = null;
  let targetZ = null;
  let desiredOffset = new THREE.Vector3(6.0, 27.0, 27.0);
  if (spaceHeld || camMode === "lock") {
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
  }
  if (targetX !== null) {
    const prevTgt = controls.target.clone();
    const newTgt = new THREE.Vector3(lerp(prevTgt.x, targetX, spaceHeld ? 0.25 : 0.14), 0.5, lerp(prevTgt.z, targetZ, spaceHeld ? 0.25 : 0.14));
    const delta = newTgt.clone().sub(prevTgt);
    controls.target.copy(newTgt);
    if (camMode === "overview") camera.position.lerp(newTgt.clone().add(desiredOffset), 0.08);
    else camera.position.add(delta);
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
    updateChampHud("hud-blue", b, r, f1.actions[0], true);
    updateChampHud("hud-red", r, b, f1.actions[1], false);
    drawMinimap(f1);
  }

  renderer.render(scene, camera);
}

requestAnimationFrame(animate);
