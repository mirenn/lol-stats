// LoL-style Left-Click Target Inspect Panel
let selectedTarget = null; // null | { kind: "champ", side } | { kind: "minion", uid } | { kind: "turret", side }
const targetPanelEl = document.getElementById("target-panel");
targetPanelEl.onclick = (e) => {
  if (e.target.closest("#tp-close")) {
    selectedTarget = null;
    targetPanelEl.style.display = "none";
  }
};
document.getElementById("hud-blue").onclick = (e) => {
  if (e.target.closest(".portrait-wrap")) { selectedTarget = { kind: "champ", side: 0 }; lastUiIdx = -1; }
};
document.getElementById("hud-red").onclick = (e) => {
  if (e.target.closest(".portrait-wrap")) { selectedTarget = { kind: "champ", side: 1 }; lastUiIdx = -1; }
};
document.querySelector(".sb-blue").onclick = () => { selectedTarget = { kind: "champ", side: 0 }; lastUiIdx = -1; };
document.querySelector(".sb-red").onclick = () => { selectedTarget = { kind: "champ", side: 1 }; lastUiIdx = -1; };

function updateTargetPanel(f) {
  if (!selectedTarget || !f) {
    targetPanelEl.style.display = "none";
    return;
  }
  if (selectedTarget.kind === "champ") {
    const side = selectedTarget.side;
    const c = f.champs[side];
    if (!c) { targetPanelEl.style.display = "none"; return; }
    const hpPct = Math.max(0, Math.min(100, (c.hp / Math.max(1, c.max_hp)) * 100));
    const resPct = c.max_res > 0 ? Math.max(0, Math.min(100, (c.res / c.max_res) * 100)) : 100;
    const hpCol = side === 0 ? "#2563eb" : "#dc2626";
    const resCol = c.max_res > 0 ? "#eab308" : "#38bdf8";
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
    if ((rs.bp_on || 0) > 0) tags.push(`Bone Plating ON`);
    if ((rs.sw || 0) > 0) tags.push(`Second Wind ${rs.sw.toFixed(0)}s`);
    if ((c.silence || 0) > 0) tags.push("SILENCED");
    if ((c.blind || 0) > 0) tags.push(`BLINDED ${c.blind.toFixed(1)}s`);
    if ((c.poison || 0) > 0) tags.push(`POISON ${c.poison.toFixed(1)}s`);
    if ((c.ap || 0) > 0) tags.push(`AP ${Math.round(c.ap)}`);
    if (c.hidden) tags.push("HIDDEN (UNSEEN)");
    else if (c.in_bush) tags.push("IN BUSH (REVEALED)");
    if ((c.ward_cd || 0) > 0) tags.push(`Ward CD ${Math.ceil(c.ward_cd)}s`);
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
        <div class="tp-res-bg"><div class="tp-res-fill" style="width:${resPct}%;background:${resCol}"></div></div>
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
    if (!m) {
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
        <div class="tp-hp-bg"><div class="tp-hp-fill" style="width:${hpPct}%;background:${m.side === 0 ? "#2563eb" : "#dc2626"}"></div><div class="tp-hp-txt">${Math.round(m.hp)} / ${Math.round(m.max_hp)}</div></div>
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
    if (!t) { targetPanelEl.style.display = "none"; return; }
    const hpPct = Math.max(0, Math.min(100, (t.hp / Math.max(1, t.max_hp)) * 100));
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
        <div class="tp-hp-bg"><div class="tp-hp-fill" style="width:${hpPct}%;background:${t.side === 0 ? "#2563eb" : "#dc2626"}"></div><div class="tp-hp-txt">${Math.round(t.hp)} / ${Math.round(t.max_hp)}</div></div>
      </div>
      <div class="tp-stats">
        <div><span class="tp-stat-k">AD</span><span class="tp-stat-v">${t.ad || 162}</span></div>
        <div><span class="tp-stat-k">HEAT</span><span class="tp-stat-v">${t.heat || 0}</span></div>
        <div><span class="tp-stat-k">PLATES</span><span class="tp-stat-v">${t.plates}</span></div>
      </div>
    `;
    targetPanelEl.style.display = "block";
  }
}

let ptrDownPos = null;
renderer.domElement.addEventListener("pointerdown", (e) => {
  if (e.button === 0) ptrDownPos = { x: e.clientX, y: e.clientY };
});
renderer.domElement.addEventListener("pointerup", (e) => {
  if (e.button !== 0 || !ptrDownPos) return;
  const dist = Math.hypot(e.clientX - ptrDownPos.x, e.clientY - ptrDownPos.y);
  ptrDownPos = null;
  if (dist >= 6 || !frames.length) return;
  const idx = Math.max(0, Math.min(frames.length - 1, Math.floor(frameFloat)));
  const f = frames[idx];
  if (!f) return;

  let best = null, bestDist = Infinity;
  [0, 1].forEach((side) => {
    const c = f.champs[side];
    if (!c || c.dead) return;
    const scr = projectToScreen(champObjs[side].worldX, 1.1, champObjs[side].worldZ);
    if (!scr.visible) return;
    const d = Math.hypot(e.clientX - scr.x, e.clientY - scr.y);
    if (d <= 36 && d < bestDist) { bestDist = d; best = { kind: "champ", side }; }
  });
  if (!best) {
    bestDist = Infinity;
    (f.turrets || []).forEach((t, side) => {
      if (!t || t.hp <= 0) return;
      const wp = laneToWorld(t.pos, t.lat || 0);
      const scr = projectToScreen(wp.x, 2.1, wp.z);
      if (!scr.visible) return;
      const d = Math.hypot(e.clientX - scr.x, e.clientY - scr.y);
      if (d <= 36 && d < bestDist) { bestDist = d; best = { kind: "turret", side }; }
    });
  }
  if (!best) {
    bestDist = Infinity;
    (f.minions || []).forEach((m) => {
      const obj = minionPool.get(m.uid);
      if (!obj) return;
      const scr = projectToScreen(obj.x, 0.5, obj.z);
      if (!scr.visible) return;
      const d = Math.hypot(e.clientX - scr.x, e.clientY - scr.y);
      if (d <= 22 && d < bestDist) { bestDist = d; best = { kind: "minion", uid: m.uid }; }
    });
  }
  selectedTarget = best;
  updateTargetPanel(f);
});

let frameFloat = 0;
let playing = true;
let speed = 2;
let camMode = "auto";
let showAaRange = true;
let lastAppliedEventFrame = -1;
let lastTs = performance.now();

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
    aaRangeBtn.textContent = showAaRange ? "AA Range: ON" : "AA Range: OFF";
    champObjs.forEach((ch) => {
      if (ch.aaRangeRing) ch.aaRangeRing.visible = showAaRange;
    });
  };
}
document.getElementById("btn-play").onclick = () => {
  if (frameFloat >= frames.length - 1) frameFloat = 0;
  playing = !playing;
  document.getElementById("btn-play").textContent = playing ? "Pause" : "Play";
};
document.getElementById("btn-prev").onclick = () => {
  playing = false;
  frameFloat = Math.max(0, Math.floor(frameFloat) - Math.max(1, Math.round(framesPerSec)));
  seek.value = frameFloat;
  lastAppliedEventFrame = Math.floor(frameFloat);
  champObjs.forEach((c) => { c.knockupTimer = 0; });
  document.getElementById("btn-play").textContent = "Play";
};
document.getElementById("btn-next").onclick = () => {
  playing = false;
  frameFloat = Math.min(frames.length - 1, Math.floor(frameFloat) + Math.max(1, Math.round(framesPerSec)));
  seek.value = frameFloat;
  lastAppliedEventFrame = Math.floor(frameFloat);
  champObjs.forEach((c) => { c.knockupTimer = 0; });
  document.getElementById("btn-play").textContent = "Play";
};
seek.oninput = () => {
  frameFloat = Number(seek.value);
  lastAppliedEventFrame = Math.floor(frameFloat);
  champObjs.forEach((c) => { c.knockupTimer = 0; });
};
document.querySelectorAll(".speed-btn").forEach((btn) => {
  btn.onclick = () => {
    speed = Number(btn.dataset.speed);
    document.querySelectorAll(".speed-btn").forEach((b) => b.classList.remove("active"));
    btn.classList.add("active");
  };
});
window.addEventListener("keydown", (e) => {
  if (e.code === "Space") { e.preventDefault(); document.getElementById("btn-play").click(); }
  else if (e.code === "Escape" && selectedTarget) { selectedTarget = null; targetPanelEl.style.display = "none"; }
});
window.addEventListener("resize", () => {
  camera.aspect = window.innerWidth / window.innerHeight;
  camera.updateProjectionMatrix();
  renderer.setSize(window.innerWidth, window.innerHeight);
});

function triggerKnockup(victimSide, knockupSec, wx, wz) {
  const victim = champObjs[victimSide];
  if (!victim) return;
  const visDur = Math.max(0.55, (knockupSec || 0.25) * 1.8);
  victim.knockupDuration = visDur;
  victim.knockupTimer = visDur;
  victim.knockupHeight = (knockupSec || 0.25) >= 0.4 ? 2.6 : 2.2;
  spawnKnockupVfx(wx, wz, visDur);
}

function triggerFrameEvents(fIdx) {
  const f = frames[fIdx];
  if (!f || !f.events) return;
  for (const ev of f.events) {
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
      let aatroxDir = wDir;
      if (ev.facing === undefined && ev.tx !== undefined) {
        const dx = tw.x - wp.x;
        const dz = tw.z - wp.z;
        if (Math.hypot(dx, dz) > 1e-3) {
          aatroxDir = new THREE.Vector3(dx, 0, dz).normalize();
        }
      }
      const aatroxYaw = worldDirToYaw(aatroxDir);
      if (castChamp === "Aatrox" && (ev.skill === "Q1" || ev.skill === "Q2" || ev.skill === "Q3")) {
        spawnAatroxQVfx(wp.x, wp.z, aatroxYaw, ev.skill, ev);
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
          spawnAatroxWCastVfx(wp.x, wp.z, anchorW.x, anchorW.z, aatroxDir, ev, !cFrame || cFrame.w_tether === undefined);
        }
      } else if (castChamp === "Camille" && ev.skill === "Q1") {
        spawnRingVfx(wp.x, wp.z, 0x38bdf8, 2.4, 0.45);
      } else if (castChamp === "Camille" && ev.skill === "Q2") {
        spawnRingVfx(wp.x, wp.z, ev.empowered_ready ? 0xe0f2fe : 0x38bdf8, 3.0, 0.5);
      } else if (castChamp === "Camille" && ev.skill === "W") {
        if (ev.phase === "impact") {
          spawnCamilleWImpactVfx(wp.x, wp.z, wYaw, Boolean(ev.sweet_spot));
          if (ev.sweet_spot) spawnFloatText(tw.x, 3.9, tw.z, "W OUTER · HEAL!", "#38bdf8", 13, 1.0);
        }
      } else if (castChamp === "Camille" && ev.skill === "E1") {
        spawnCamilleE1HookVfx(wp.x, wp.z, tw.x, tw.z, Boolean(ev.hit));
      } else if (castChamp === "Camille" && ev.skill === "E2") {
        spawnCamilleE2DiveVfx(wp.x, wp.z, tw.x, tw.z, Boolean(ev.hit));
        if (ev.hit) spawnFloatText(tw.x, 4.1, tw.z, "E2 STUN!", "#fde047", 13, 1.0);
      } else if (castChamp === "Camille" && ev.skill === "R") {
        spawnDashAfterimage(wp.x, wp.z, tw.x, tw.z, 0x38bdf8);
        spawnRingVfx(tw.x, tw.z, 0x38bdf8, 5.8, 0.85);
        spawnFloatText(tw.x, 4.4, tw.z, "HEXTECH ULTIMATUM!", "#7dd3fc", 14, 1.15);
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
        if (ev.side === 0 && metaBlue === "Garen") {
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
      if (ev.missed) {
        spawnFloatText(tw.x, 3.5, tw.z, "MISS (BLIND)", "#c084fc", 12, 0.95);
      }
      if (ev.aa_reset) {
        spawnFloatText(wp.x, 3.6, wp.z, "AA RESET!", "#38bdf8", 11, 0.95);
      }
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
        ch.aaHand = 1 - (ch.aaHand || 0);
        ch.aaEmpowered = Boolean(ev.empowered);
        ch.aaTargetKind = tgtKind;
      }
      const txW = tw ? tw.x : wp.x + Math.cos(aaYaw) * 2.1;
      const tzW = tw ? tw.z : wp.z - Math.sin(aaYaw) * 2.1;
      if (ev.ranged) {
        const dartCol = ev.empowered ? 0x84cc16 : (ev.side === 0 ? 0x93c5fd : 0xfca5a5);
        spawnAaDartVfx(wp.x, wp.z, txW, tzW, dartCol, tgtKind === "champ" ? 0.19 : 0.14, 0.22);
      } else if (ev.garen_q) {
        spawnArcSlashVfx(wp.x, wp.z, aaYaw, 0xfacc15, 5.8);
      } else {
        spawnAaSlashVfx(wp.x, wp.z, txW, tzW, ev.side, tgtKind, Boolean(ev.empowered));
      }
      if (ev.missed) {
        spawnFloatText(txW, 3.2, tzW, "MISS (BLIND)", "#c084fc", 11, 0.85);
      } else if (ev.empowered && tw && !ev.ranged) {
        const atkKey = f.champs && ev.side !== undefined && f.champs[ev.side] ? f.champs[ev.side].key : "";
        spawnRingVfx(tw.x, tw.z, 0xf97316, ev.passive_proc ? 2.6 : 2.0, 0.42);
        if (ev.passive_proc || atkKey === "Aatrox") {
          spawnFloatText(tw.x, 3.6, tw.z, "PASSIVE AA", "#fdba74", 12, 0.9);
        }
      }
    } else if (ev.type === "trap_detonate") {
      spawnRingVfx(wp.x, wp.z, 0xa855f7, 4.2, 0.85);
      spawnRingVfx(wp.x, wp.z, 0x84cc16, 2.8, 0.65);
      spawnFloatText(wp.x, 3.4, wp.z, ev.hit_champ ? "SHROOM POISON!" : "SHROOM!", "#a3e635", 13, 1.2);
    } else if (ev.type === "level_up") {
      const lv = ev.level || 2;
      const isFirst = Boolean(ev.first);
      spawnLevelUpVfx(wp.x, wp.z, lv, isFirst);
      let lvTxt = `LEVEL UP! Lv${lv}`;
      let lvCol = "#e9d5ff";
      let lvSize = 13;
      let lvDur = 1.25;
      if (lv === 2 && isFirst) {
        lvTxt = "LV 2 先行!";
        lvCol = "#fde047";
        lvSize = 16;
        lvDur = 1.6;
      } else if (lv === 6 && isFirst) {
        lvTxt = "LV 6 先行! (R解禁)";
        lvCol = "#fde047";
        lvSize = 17;
        lvDur = 1.8;
      } else if (lv === 6) {
        lvTxt = "LEVEL 6! (R解禁)";
        lvCol = "#fbbf24";
        lvSize = 15;
        lvDur = 1.5;
      } else if (isFirst) {
        lvTxt = `LV ${lv} 先行!`;
        lvCol = "#fde047";
        lvSize = 14;
        lvDur = 1.4;
      }
      spawnFloatText(wp.x, 5.4, wp.z, lvTxt, lvCol, lvSize, lvDur);
    } else if (ev.type === "w_hit") {
      const anchorW = ev.anchor_pos !== undefined ? laneToWorld(ev.anchor_pos, ev.anchor_lat || 0.0) : wp;
      spawnAatroxWHitVfx(anchorW.x, anchorW.z);
    } else if (ev.type === "w_miss") {
      spawnAatroxWMissVfx(wp.x, wp.z, ev.blocked_by);
    } else if (ev.type === "w_pull") {
      const pFrom = laneToWorld(ev.from, ev.from_lat || 0.0);
      const pTo = laneToWorld(ev.to, ev.to_lat || 0.0);
      spawnAatroxWPullVfx(pFrom.x, pFrom.z, pTo.x, pTo.z);
    } else if (ev.type === "w_break") {
      const pEnd = ev.tx !== undefined ? laneToWorld(ev.tx, ev.tlat || 0.0) : wp;
      spawnAatroxWBreakVfx(pEnd.x, pEnd.z);
    } else if (ev.type === "dash") {
      const pFrom = laneToWorld(ev.from, ev.from_lat || 0.0);
      const pTo = laneToWorld(ev.to, ev.to_lat || 0.0);
      spawnDashAfterimage(pFrom.x, pFrom.z, pTo.x, pTo.z, 0xf97316);
    } else if (ev.type === "dmg") {
      const col = ev.dtype === "true" ? "#f8fafc" : (ev.turret ? "#facc15" : "#fb7185");
      spawnFloatText(wp.x, 3.2, wp.z, `-${Math.round(ev.dmg)}`, col, ev.dmg >= 140 ? 17 : 13, 0.95);
    } else if (ev.type === "cs") {
      spawnFloatText(wp.x, 1.6, wp.z, `+${ev.gold}g`, "#facc15", 12, 0.85);
    } else if (ev.type === "plate") {
      spawnFloatText(wp.x, 5.2, wp.z, `PLATE +${125 * ev.plates}g`, "#fbbf24", 16, 1.4);
      spawnRingVfx(wp.x, wp.z, 0xfbbf24, 4.4, 0.7);
    } else if (ev.type === "bush_aggro_drop") {
      spawnFloatText(wp.x, 3.6, wp.z, "AGGRO DROP", "#4ade80", 13, 1.2);
    } else if (ev.type === "kill") {
      spawnRingVfx(wp.x, wp.z, ev.side === 0 ? 0x3b82f6 : 0xef4444, 6.0, 1.0);
    } else if (ev.type === "turret_shot") {
      const pFrom = laneToWorld(ev.from, ev.from_lat || 0.0);
      const pTo = laneToWorld(ev.to, ev.to_lat || 0.0);
      spawnTurretShot(pFrom.x, pFrom.z, pTo.x, pTo.z, ev.turret_side, ev.target_champ);
      if (ev.target_champ && turretMeshes[ev.turret_side]) {
        turretMeshes[ev.turret_side].alertTimer = 1.2;
      }
    } else if (ev.type === "minion_hit") {
      const tc = f.champs && f.champs[ev.side];
      if (tc) {
        const tw = laneToWorld(tc.pos, tc.lat || 0.0);
        const uid = ev.uid || 0;
        const jx = ((uid % 5) - 2) * 0.25;
        const jz = (((uid * 7) % 5) - 2) * 0.25;
        spawnFloatText(tw.x + jx, 2.5, tw.z + jz, `-${Math.round(ev.dmg)}`, "#fdba74", 10, 0.65);
      }
    } else if (ev.type === "rune_proc") {
      if (ev.rune === "grasp") spawnFloatText(wp.x, 3.8, wp.z, `+${ev.hp || 7} HP (GRASP)`, "#4ade80", 12, 1.15);
      else if (ev.rune === "phase_rush") spawnFloatText(wp.x, 3.8, wp.z, "PHASE RUSH!", "#38bdf8", 12, 1.15);
      else if (ev.rune === "electrocute") spawnFloatText(wp.x, 3.8, wp.z, `ELECTROCUTE -${Math.round(ev.dmg || 0)}`, "#f43f5e", 12, 1.15);
      else if (ev.rune === "bone_plating") spawnFloatText(wp.x, 3.5, wp.z, "BONE PLATING", "#a3e635", 11, 1.0);
    }
  }
  const curMinionMap = new Map((f.minions || []).map((m) => [m.uid, m]));
  for (const m of f.minions || []) {
    if (!m.atk) continue;
    const obj = minionPool.get(m.uid) || getOrCreateMinionObj(m);
    const mw = laneToWorld(m.pos, m.lat || 0);
    let tw = null;
    const toChamp = m.atk === "c";
    if (toChamp) {
      const tc = f.champs && f.champs[1 - m.side];
      if (tc) tw = laneToWorld(tc.pos, tc.lat || 0);
    } else if (m.atk === "t") {
      const tt = f.turrets && f.turrets[1 - m.side];
      if (tt) tw = laneToWorld(tt.pos, tt.lat || 0);
    } else if (m.atk.startsWith("m")) {
      const tm = curMinionMap.get(Number(m.atk.slice(1)));
      if (tm) tw = laneToWorld(tm.pos, tm.lat || 0);
    }
    if (!tw) {
      const tan = curveTangentAt(m.pos);
      const fd = m.side === 0 ? tan : tan.clone().negate();
      tw = mw.clone().addScaledVector(fd, 1.8);
    }
    obj.atkYaw = Math.atan2(-(tw.z - mw.z), tw.x - mw.x);
    if (m.kind === "caster" || m.kind === "cannon") {
      spawnMinionShot(mw.x, mw.z, tw.x, tw.z, m.side, m.kind, toChamp);
    } else {
      obj.lungeTimer = 0.22;
      if (toChamp) spawnRingVfx(tw.x, tw.z, 0xfb923c, 0.9, 0.22);
    }
  }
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

let lastUiIdx = -1;

function animate(now) {
  requestAnimationFrame(animate);
  const dt = Math.max(0, Math.min(0.08, (now - lastTs) / 1000));
  lastTs = now;

  if (playing && frames.length > 1) {
    frameFloat += dt * speed * framesPerSec;
    if (frameFloat >= frames.length - 1) {
      frameFloat = frames.length - 1;
      playing = false;
      document.getElementById("btn-play").textContent = "Play";
    }
    seek.value = Math.floor(frameFloat);
  }

  if (frames.length === 0) {
    renderer.render(scene, camera);
    return;
  }

  const idx0 = Math.max(0, Math.min(frames.length - 1, Math.floor(frameFloat)));
  const idx1 = Math.max(0, Math.min(frames.length - 1, idx0 + 1));
  const alpha = Math.max(0, Math.min(1, frameFloat - idx0));
  const f0 = frames[idx0];
  const f1 = frames[idx1];
  if (!f0 || !f1) {
    renderer.render(scene, camera);
    return;
  }

  if (idx0 !== lastAppliedEventFrame) {
    triggerFrameEvents(idx0);
    lastAppliedEventFrame = idx0;
  }

  blueObelisk.rotation.y += dt * 1.4;
  redObelisk.rotation.y -= dt * 1.4;
  turretMeshes.forEach((tm, sIdx) => {
    const tData = f0.turrets[sIdx];
    const alive = tData && tData.hp > 0;
    tm.crystal.visible = alive;
    tm.crystal.rotation.y += dt * 1.8;
    tm.plates.forEach((p, pi) => { p.visible = tData && pi < tData.plates; });
    if (tm.alertTimer > 0) {
      tm.alertTimer = Math.max(0, tm.alertTimer - dt);
      tm.rangeMat.color.setHex(0xfacc15);
      tm.rangeMat.opacity = 0.42;
    } else {
      tm.rangeMat.color.setHex(sIdx === 0 ? 0x3b82f6 : 0xef4444);
      tm.rangeMat.opacity = alive ? 0.16 : 0.03;
    }
  });

  bushVisuals.forEach((bv, bi) => {
    const occupied = f0.champs.some((c) => {
      if (c.dead) return false;
      return c.pos >= bv.p0 && c.pos <= bv.p1 && (c.lat || 0) >= bv.l0 && (c.lat || 0) <= bv.l1;
    });
    bv.mat.opacity = occupied ? 0.42 : 0.92;
    bv.tufts.forEach((t, ti) => {
      t.rotation.x = Math.sin(now * 0.0022 + ti + bi) * 0.07;
    });
  });

  const aggroCount = [0, 0];
  const aggroMaxT = [0, 0];
  (f0.minions || []).forEach((m) => {
    if (m.aggro) {
      const targetSide = 1 - m.side;
      aggroCount[targetSide] += 1;
      aggroMaxT[targetSide] = Math.max(aggroMaxT[targetSide], m.aggro_t || 0);
    }
  });

  const f1MinionMap = new Map((f1.minions || []).map((m) => [m.uid, m]));
  [0, 1].forEach((side) => {
    const c0 = f0.champs[side];
    const c1 = f1.champs[side];
    const ch = champObjs[side];
    const jumpReset = Math.abs(c1.pos - c0.pos) > 0.25;
    const tAlpha = jumpReset ? 0.0 : alpha;
    const iPos = lerp(c0.pos, c1.pos, tAlpha);
    const iLat = lerp(c0.lat || 0, c1.lat || 0, tAlpha);
    const wp = laneToWorld(iPos, iLat);
    const wp0 = laneToWorld(c0.pos, c0.lat || 0);
    const wp1 = laneToWorld(c1.pos, c1.lat || 0);
    const mdx = wp1.x - wp0.x, mdz = wp1.z - wp0.z;
    const mDist = Math.hypot(mdx, mdz);
    const moved = Math.hypot(wp.x - ch.worldX, wp.z - ch.worldZ) > 0.004;
    ch.worldX = wp.x;
    ch.worldZ = wp.z;

    let targetYaw;
    if ((c0.q_cast || 0) > 0 && c0.q_cast_facing !== undefined) {
      targetYaw = worldDirToYaw(localFacingToWorldDir(iPos, c0.q_cast_facing));
    } else if ((c0.w_cast || 0) > 0 && c0.w_cast_facing !== undefined) {
      targetYaw = worldDirToYaw(localFacingToWorldDir(iPos, c0.w_cast_facing));
    } else if (ch.aaTimer > 0 && ch.aaYaw !== null && (c0.e_spin || 0) <= 0) {
      targetYaw = ch.aaYaw;
    } else if (!jumpReset && mDist > 0.08 && ch.aaTimer <= 0 && ch.skillTimer <= 0 && (c0.e_spin || 0) <= 0) {
      targetYaw = Math.atan2(-mdz, mdx);
    } else {
      const useFacing = c1.facing !== undefined ? c1.facing : (c0.facing !== undefined ? c0.facing : (side === 0 ? 0 : Math.PI));
      targetYaw = worldDirToYaw(localFacingToWorldDir(iPos, useFacing));
    }
    ch.worldYaw = (jumpReset || (c0.q_cast || 0) > 0 || (c0.w_cast || 0) > 0) ? targetYaw : lerpAngle(ch.worldYaw, targetYaw, ch.aaTimer > 0 ? 0.62 : 0.38);

    ch.root.position.set(wp.x, c0.dead ? -0.9 : 0, wp.z);
    ch.root.rotation.y = ch.worldYaw;
    ch.root.visible = !c0.dead;
    const isHidden = Boolean(c0.hidden) && !c0.dead;
    if (ch._lastHidden !== isHidden) {
      ch._lastHidden = isHidden;
      const applyOpacity = (node) => {
        if (!node) return;
        node.traverse((child) => {
          if (!child.isMesh || !child.material) return;
          const mats = Array.isArray(child.material) ? child.material : [child.material];
          mats.forEach((m) => {
            if (m._origOpacity === undefined) {
              m._origOpacity = m.opacity !== undefined ? m.opacity : 1.0;
              m._origTransparent = Boolean(m.transparent);
            }
            m.transparent = isHidden ? true : m._origTransparent;
            m.opacity = isHidden ? Math.min(0.45, m._origOpacity) : m._origOpacity;
          });
        });
      };
      applyOpacity(ch.builtinRig);
      applyOpacity(ch.glbRoot);
    }
    if (ch.aaRangeRing) {
      const aaNorm = getChampAaRangeNorm(c0);
      const baseNorm = (c0.ranged || c0.key === "Teemo") ? DEFAULT_RANGED_AA_NORM : DEFAULT_MELEE_AA_NORM;
      const isBoosted = aaNorm > baseNorm + 0.004;
      updateChampAaRangeRing(ch, aaNorm, side, isHidden, isBoosted);
      ch.aaRangeRing.visible = showAaRange && !c0.dead;
    }
    ch.shieldMesh.visible = !c0.dead && (c0.w_shield > 0 || c0.shield > 1);
    ch.spinGroup.visible = !c0.dead && c0.e_spin > 0;
    if (ch.spinGroup.visible) ch.spinGroup.rotation.y += dt * 13.0;
    const pState = c0.passive ? c0.passive.state : "idle";
    const showPassiveAura = !c0.dead && (
      (c0.key === "Aatrox" && pState === "ready")
      || (c0.key === "Garen" && pState === "active")
      || (c0.key === "Ambessa" && (c0.passive?.stacks || 0) > 0)
      || (c0.key === "KSante" && pState === "ready")
      || (c0.key === "Teemo" && pState === "active")
    );
    if (ch.passiveAuraGroup) {
      ch.passiveAuraGroup.visible = showPassiveAura;
      if (showPassiveAura) {
        const pulse = 0.5 + 0.5 * Math.sin(now * (c0.key === "Garen" ? 0.0045 : 0.0075));
        ch.passiveRingMat.opacity = 0.48 + 0.38 * pulse;
        ch.passiveHaloMat.opacity = (c0.key === "Garen" ? 0.18 : 0.14) + 0.16 * pulse;
        ch.passiveAuraGroup.rotation.y += dt * (c0.key === "Garen" ? 0.9 : 1.6);
      }
    }
    if (ch.aatroxBladeMat && ch.aatroxCoreMat) {
      const aaReady = !c0.dead && pState === "ready";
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
    if (c0.dead || jumpReset) {
      ch.knockupTimer = 0;
    } else if (ch.knockupTimer > 0) {
      ch.knockupTimer = Math.max(0, ch.knockupTimer - dt);
    }

    let liftY = 0;
    let knockTilt = 0;
    if (!c0.dead && ch.knockupTimer > 0 && ch.knockupDuration > 0) {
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

    updateAatroxQTelegraph(side, c0, iPos, wp.x, wp.z, now, false);

    if (ch.mixer) {
      ch.mixer.update(dt * Math.min(2.5, speed * 0.65));
      if (c0.dead) playGlbSlot(ch, "death");
      else if ((c0.q_cast || 0) > 0) playGlbSlot(ch, "q");
      else if (c0.e_spin > 0) playGlbSlot(ch, "e");
      else if (ch.skillTimer > 0 && ch.lastSkill) playGlbSlot(ch, ch.lastSkill.toLowerCase().slice(0, 1));
      else if (ch.aaTimer > 0) playGlbSlot(ch, "attack");
      else if (c0.recall > 0) playGlbSlot(ch, "recall");
      else if (moved) playGlbSlot(ch, "run");
      else playGlbSlot(ch, "idle");
    } else {
      const walkSwing = (moved && (c0.q_cast || 0) <= 0 && (c0.w_cast || 0) <= 0) ? Math.sin(now * 0.015) * 0.45 : 0;
      ch.leftLeg.rotation.z = walkSwing;
      ch.rightLeg.rotation.z = -walkSwing;
      if (applyAatroxQMotion(ch, c0, liftY, knockTilt)) {
        // Handled by Aatrox Q1/Q2/Q3 windup & slam motion
      } else if (applyAatroxWMotion(ch, c0, liftY, knockTilt)) {
        // Handled by Aatrox W cast & chain-throw motion
      } else if (c0.e_spin > 0) {
        ch.builtinRig.position.x = 0;
        ch.builtinRig.rotation.z = 0;
        ch.builtinRig.rotation.y += dt * 15.0;
        ch.weaponPivot.rotation.set(0, 0.8, 0);
        ch.offhandPivot.rotation.set(0, -0.8, 0);
      } else if (ch.aaTimer > 0) {
        const p = 1.0 - ch.aaTimer / Math.max(0.01, ch.aaDuration || 0.42);
        let wZ = 0, wY = 0, bodyY = 0, lungeX = 0;
        if (p < 0.30) {
          // Windup: coil back and raise weapon
          const u = p / 0.30;
          wZ = 0.78 * u;
          wY = -0.68 * u;
          bodyY = -0.34 * u;
          lungeX = -0.14 * u;
        } else if (p < 0.62) {
          // Strike: fast forward cleave + lunge
          const u = (p - 0.30) / 0.32;
          wZ = lerp(0.78, -1.42, u);
          wY = lerp(-0.68, 1.18, u);
          bodyY = lerp(-0.34, 0.50, u);
          lungeX = lerp(-0.14, 0.40, u);
        } else {
          // Recovery: ease back to combat stance
          const u = (p - 0.62) / 0.38;
          wZ = lerp(-1.42, 0.0, u);
          wY = lerp(1.18, 0.0, u);
          bodyY = lerp(0.50, 0.0, u);
          lungeX = lerp(0.40, 0.0, u);
        }
        const useOffhand = ch.offhandPivot.children.length > 0 && ch.aaHand === 1;
        ch.builtinRig.position.x = lungeX;
        ch.builtinRig.rotation.y = useOffhand ? -bodyY : bodyY;
        ch.builtinRig.rotation.z = 0;
        if (useOffhand) {
          ch.weaponPivot.rotation.set(0, 0, 0);
          ch.offhandPivot.rotation.set(0, -wY, wZ);
        } else {
          ch.weaponPivot.rotation.set(0, wY, wZ);
          ch.offhandPivot.rotation.set(0, 0, 0);
        }
      } else {
        ch.builtinRig.position.x = 0;
        ch.builtinRig.rotation.y = 0;
        ch.builtinRig.rotation.z = 0;
        ch.weaponPivot.rotation.set(0, 0, 0);
        ch.offhandPivot.rotation.set(0, 0, 0);
      }
      if (c0.recall > 0) {
        spawnRingVfx(wp.x, wp.z, 0x38bdf8, 1.8, 0.15);
      }
    }

    const oh = ohEls[side];
    if (c0.dead) {
      oh.style.display = "none";
    } else {
      const scr = projectToScreen(wp.x, 3.35 + liftY * 0.85, wp.z);
      oh.style.display = scr.visible ? "block" : "none";
      oh.style.left = `${scr.x}px`;
      oh.style.top = `${scr.y}px`;
      const hpFrac = Math.max(0, Math.min(1, c0.hp / Math.max(1, c0.max_hp)));
      const shFrac = Math.max(0, Math.min(1 - hpFrac, (c0.shield || 0) / Math.max(1, c0.max_hp)));
      oh.querySelector(".oh-name").textContent = `Lv${c0.lvl} ${c0.key}`;
      oh.querySelector(".oh-action").textContent = c0.hidden ? "HIDDEN" : (c0.in_bush ? "BUSH" : (actionNames[f0.actions[side]] || ""));
      const hpFill = oh.querySelector(".oh-hp-fill");
      hpFill.style.width = `${hpFrac * 100}%`;
      hpFill.style.background = side === 0 ? "#22c55e" : "#ef4444";
      const shFill = oh.querySelector(".oh-shield-fill");
      shFill.style.left = `${hpFrac * 100}%`;
      shFill.style.width = `${shFrac * 100}%`;
      const resFill = oh.querySelector(".oh-res-fill");
      const resPct = c0.max_res > 0 ? Math.max(0, Math.min(100, (c0.res / c0.max_res) * 100)) : 100;
      resFill.style.width = `${resPct}%`;
      resFill.style.background = c0.max_res > 0 ? "#eab308" : "#38bdf8";

      const xpInfo = getXpInfo(c0);
      const nearLvl = !xpInfo.maxLvl && xpInfo.rem <= 60;
      const xpBox = oh.querySelector(".oh-xp-box");
      if (xpBox) {
        xpBox.classList.toggle("near-lvl", nearLvl);
        xpBox.querySelector(".oh-xp-fill").style.width = `${xpInfo.pct.toFixed(1)}%`;
      }

      const st = [];
      if (nearLvl && (c0.lvl === 1 || c0.lvl === 2 || c0.lvl === 5)) {
        st.push(`<span class="oh-lvl-pill">→Lv${c0.lvl + 1} (-${xpInfo.rem}xp)</span>`);
      }
      if (aggroCount[side] > 0) {
        const tTag = aggroMaxT[side] > 0.05 ? ` (${aggroMaxT[side].toFixed(1)}s)` : "";
        st.push(`<span class="oh-aggro-pill">AGGRO ×${aggroCount[side]}${tTag}</span>`);
      }
      if (ch.knockupTimer > 0 || (c0.suppress || 0) > 0) {
        st.push(`<span class="oh-cc-pill">AIRBORNE</span>`);
      }
      if (c0.hidden) st.push(`<span style="color:#67e8f9;background:rgba(8,51,68,0.85);padding:0 4px;border-radius:3px;">UNSEEN</span>`);
      else if (c0.in_bush) st.push(`<span style="color:#fde047;">REVEALED</span>`);
      if (c0.blind > 0) st.push(`<span style="color:#d8b4fe;">BLIND ${c0.blind.toFixed(1)}s</span>`);
      if (c0.poison > 0) st.push(`<span style="color:#86efac;">POISON</span>`);
      if (c0.silence > 0) st.push("<span>SILENCED</span>");
      if (c0.key === "Aatrox" && c0.passive && c0.passive.state === "ready") {
        st.push(`<span class="oh-passive-pill aa">P強化AA</span>`);
      } else if (c0.key === "Garen" && c0.passive && c0.passive.state === "active") {
        st.push(`<span class="oh-passive-pill regen">P回復中</span>`);
      }
      if (c0.key === "Aatrox" && c0.q_stage > 0) st.push(`<span style="color:#fca5a5;">Q${c0.q_stage + 1} RDY</span>`);
      const opp0 = f0.champs[1 - side];
      if (opp0 && opp0.w_tether > 0) st.push(`<span style="color:#fb7185;">CHAINED ${opp0.w_tether.toFixed(1)}s</span>`);
      if (c0.recall > 0) st.push(`<span>RECALL ${c0.recall.toFixed(1)}s</span>`);
      if (c0.tp > 0) st.push(`<span>TP ${c0.tp.toFixed(1)}s</span>`);
      oh.querySelector(".oh-status").innerHTML = st.join("");
      updateOverheadSkills(side, c0, c1, tAlpha, lerp(f0.t, f1.t, alpha));

      const execEl = oh.querySelector(".oh-exec-marker");
      if (side === 1 && f0.champs[0].lvl >= 6 && f0.champs[0].r_cd <= 0.1 && metaBlue === "Garen") {
        const g = f0.champs[0];
        const rRank = g.lvl >= 11 ? 2 : 1;
        const rBase = 150 * rRank;
        const rRatio = 0.25 + 0.05 * (rRank - 1);
        const execHp = (rBase + rRatio * c0.max_hp) / (1.0 + rRatio);
        const execPct = Math.max(5, Math.min(95, (execHp / Math.max(1, c0.max_hp)) * 100));
        execEl.style.display = "block";
        execEl.style.left = `${execPct}%`;
      } else {
        execEl.style.display = "none";
      }
    }
  });

  // Update frame-synced Aatrox W Infernal Chains tether visuals
  [0, 1].forEach((side) => {
    updateAatroxWCastAndProj(side, f0.champs[side], now);
    updateAatroxWTether(side, f0.champs[side], f0.champs[1 - side], champObjs[1 - side], now);
    const cwPos = laneToWorld(f0.champs[side].pos, f0.champs[side].lat || 0);
    const owPos = laneToWorld(f0.champs[1 - side].pos, f0.champs[1 - side].lat || 0);
    updateCamilleWCone(side, f0.champs[side], f0.champs[side].pos, cwPos.x, cwPos.z, now, false);
    updateDariusQWindup(side, f0.champs[side], cwPos.x, cwPos.z, now, false);
    updateFioraVisuals(side, f0.champs[side], f0.champs[1 - side], cwPos.x, cwPos.z, owPos.x, owPos.z, now, false);
    updateSettVisuals(side, f0.champs[side], cwPos.x, cwPos.z, now, false);
    updateMordeVisuals(side, f0.champs[side], cwPos.x, cwPos.z, now, false);
    updateCamilleRZone(side, f0.champs[side], now);
  });

  // Update Minions along curved L-lane
  const activeUids = new Set();
  (f0.minions || []).forEach((m0) => {
    activeUids.add(m0.uid);
    const obj = getOrCreateMinionObj(m0);
    const m1 = f1MinionMap.get(m0.uid);
    const mp = m1 ? lerp(m0.pos, m1.pos, alpha) : m0.pos;
    const ml = m1 ? lerp(m0.lat || 0, m1.lat || 0, alpha) : (m0.lat || 0);
    const wp = laneToWorld(mp, ml);
    const tan = curveTangentAt(mp);
    const dir = m0.side === 0 ? tan : tan.clone().negate();
    let yaw = worldDirToYaw(dir);
    if (m0.aggro && f0.champs[1 - m0.side] && !f0.champs[1 - m0.side].dead) {
      const ec = champObjs[1 - m0.side];
      yaw = Math.atan2(-(ec.worldZ - wp.z), ec.worldX - wp.x);
    } else if (obj.atkYaw !== null && (m0.atk || obj.lungeTimer > 0)) {
      yaw = obj.atkYaw;
    }
    let lx = 0, lz = 0;
    if (obj.lungeTimer > 0) {
      obj.lungeTimer = Math.max(0, obj.lungeTimer - dt);
      const off = Math.sin((obj.lungeTimer / 0.22) * Math.PI) * 0.38;
      lx = Math.cos(yaw) * off;
      lz = -Math.sin(yaw) * off;
    }
    obj.x = wp.x;
    obj.z = wp.z;
    obj.grp.position.set(wp.x + lx, 0, wp.z + lz);
    obj.grp.rotation.y = yaw;
    obj.aggroRing.visible = Boolean(m0.aggro);

    const enemyChamp = f0.champs[1 - m0.side];
    if (m0.aggro && enemyChamp && !enemyChamp.dead) {
      const ec = champObjs[1 - m0.side];
      const posAttr = obj.aggroBeam.geometry.getAttribute("position");
      posAttr.setXYZ(0, wp.x, 0.72, wp.z);
      posAttr.setXYZ(1, ec.worldX, 1.05, ec.worldZ);
      posAttr.needsUpdate = true;
      obj.aggroBeam.visible = true;
    } else {
      obj.aggroBeam.visible = false;
    }

    const scr = projectToScreen(wp.x, 1.3, wp.z);
    obj.dom.style.display = scr.visible ? "block" : "none";
    obj.dom.style.left = `${scr.x}px`;
    obj.dom.style.top = `${scr.y}px`;
    obj.dom.classList.toggle("aggro", Boolean(m0.aggro));
    const mHpPct = Math.max(0, Math.min(100, (m0.hp / Math.max(1, m0.max_hp)) * 100));
    obj.dom.querySelector(".minion-oh-fill").style.width = `${mHpPct}%`;
  });
  for (const [uid, obj] of minionPool.entries()) {
    if (!activeUids.has(uid)) {
      scene.remove(obj.grp);
      scene.remove(obj.aggroBeam);
      obj.aggroBeam.geometry.dispose();
      obj.dom.remove();
      minionPool.delete(uid);
    }
  }

  // Update Teemo Noxious Traps
  const activeTraps = new Set();
  (f0.traps || []).forEach((tr) => {
    activeTraps.add(tr.uid);
    const obj = getOrCreateTrapObj(tr);
    const wp = laneToWorld(tr.pos, tr.lat || 0);
    obj.grp.position.set(wp.x, 0, wp.z);
    const pulse = tr.armed ? (1.0 + Math.sin(now * 0.006 + tr.uid) * 0.08) : 0.72;
    obj.grp.scale.setScalar(pulse);
    obj.capMat.emissiveIntensity = tr.armed ? 0.65 : 0.2;
    obj.ring.visible = Boolean(tr.armed);
  });
  for (const [uid, obj] of trapPool.entries()) {
    if (!activeTraps.has(uid)) {
      scene.remove(obj.grp);
      trapPool.delete(uid);
    }
  }

  // Update Stealth Wards
  const activeWards = new Set();
  (f0.wards || []).forEach((w) => {
    activeWards.add(w.uid);
    const obj = getOrCreateWardObj(w);
    const wp = laneToWorld(w.pos, w.lat || 0);
    obj.grp.position.set(wp.x, 0, wp.z);
    obj.gem.rotation.y = now * 0.0025 + w.uid;
    obj.gem.position.y = 1.22 + Math.sin(now * 0.005 + w.uid) * 0.08;
    obj.ring.material.opacity = 0.24 + Math.sin(now * 0.004 + w.uid) * 0.08;
  });
  for (const [uid, obj] of wardPool.entries()) {
    if (!activeWards.has(uid)) {
      scene.remove(obj.grp);
      wardPool.delete(uid);
    }
  }

  selectionRing.visible = false;
  if (selectedTarget) {
    if (selectedTarget.kind === "champ") {
      const c = f0.champs[selectedTarget.side];
      const ch = champObjs[selectedTarget.side];
      if (c && !c.dead && ch) {
        selectionRing.position.set(ch.worldX, 0.06, ch.worldZ);
        selectionRing.scale.setScalar(1.0);
        selectionRing.visible = true;
      }
    } else if (selectedTarget.kind === "minion") {
      const obj = minionPool.get(selectedTarget.uid);
      if (obj) {
        selectionRing.position.set(obj.x, 0.06, obj.z);
        selectionRing.scale.setScalar(0.55);
        selectionRing.visible = true;
      }
    } else if (selectedTarget.kind === "turret") {
      const t = f0.turrets && f0.turrets[selectedTarget.side];
      if (t && t.hp > 0) {
        const wp = laneToWorld(t.pos, t.lat || 0);
        selectionRing.position.set(wp.x, 0.06, wp.z);
        selectionRing.scale.setScalar(1.7);
        selectionRing.visible = true;
      }
    }
  }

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
    if (ft.age >= ft.maxAge) {
      ft.el.remove();
      floatTexts.splice(i, 1);
    }
  }

  // Camera tracking (LoL isometric view looking northwest at lane)
  let targetX = null;
  let targetZ = null;
  let desiredOffset = new THREE.Vector3(6.0, 27.0, 27.0);
  if (camMode === "blue") {
    targetX = champObjs[0].worldX;
    targetZ = champObjs[0].worldZ;
  } else if (camMode === "red") {
    targetX = champObjs[1].worldX;
    targetZ = champObjs[1].worldZ;
  } else if (camMode === "overview") {
    targetX = centerWorld.x + 8.0;
    targetZ = centerWorld.z + 18.0;
    desiredOffset.set(16.0, 72.0, 56.0);
  } else if (camMode === "auto") {
    const b0 = f0.champs[0], r0 = f0.champs[1];
    if (!b0.dead && !r0.dead && Math.abs(b0.pos - r0.pos) <= 0.24) {
      targetX = (champObjs[0].worldX + champObjs[1].worldX) * 0.5;
      targetZ = (champObjs[0].worldZ + champObjs[1].worldZ) * 0.5;
    } else if (!b0.dead) {
      targetX = champObjs[0].worldX;
      targetZ = champObjs[0].worldZ;
    } else {
      targetX = champObjs[1].worldX;
      targetZ = champObjs[1].worldZ;
    }
  }
  if (targetX !== null) {
    const prevTgt = controls.target.clone();
    const newTgt = new THREE.Vector3(lerp(prevTgt.x, targetX, 0.08), 0.5, lerp(prevTgt.z, targetZ, 0.08));
    const delta = newTgt.clone().sub(prevTgt);
    controls.target.copy(newTgt);
    if (camMode === "overview") {
      camera.position.lerp(newTgt.clone().add(desiredOffset), 0.06);
    } else {
      camera.position.add(delta);
    }
  }
  controls.update();

  if (idx0 !== lastUiIdx) {
    lastUiIdx = idx0;
    const b = f0.champs[0], r = f0.champs[1];
    document.getElementById("sb-clock").textContent = fmtTime(f0.t);
    document.getElementById("sb-blue-txt").textContent = `Lv${b.lvl} ${b.kills}/${b.deaths} · ${b.cs}CS · ${b.gold}g`;
    document.getElementById("sb-red-txt").textContent = `Lv${r.lvl} ${r.kills}/${r.deaths} · ${r.cs}CS · ${r.gold}g`;
    const gd = b.gold - r.gold;
    document.getElementById("sb-diff").textContent = `G ${gd >= 0 ? "+" : ""}${gd}`;
    const xd = (b.xp || 0) - (r.xp || 0);
    const xpEl = document.getElementById("sb-xp-diff");
    xpEl.textContent = `XP ${xd >= 0 ? "+" : ""}${xd}`;
    xpEl.classList.toggle("lead-blue", xd > 0);
    xpEl.classList.toggle("lead-red", xd < 0);
    updateChampHud("hud-blue", b, r, f0.actions[0], true);
    updateChampHud("hud-red", r, b, f0.actions[1], false);
    updateTargetPanel(f0);
    drawMinimap(f0);
  }

  renderer.render(scene, camera);
}

requestAnimationFrame(animate);
