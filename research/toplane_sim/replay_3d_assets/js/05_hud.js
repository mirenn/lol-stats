// Projected Champion Overhead Bars
const ohEls = [0, 1].map(() => {
  const el = document.createElement("div");
  el.className = "overhead-bar";
  el.innerHTML = `
    <div class="oh-meta">
      <span class="oh-name"></span>
      <span class="oh-action"></span>
    </div>
    <div class="oh-hp-box">
      <div class="oh-hp-fill"></div>
      <div class="oh-shield-fill"></div>
      <div class="oh-exec-marker"></div>
      <div class="oh-ticks"></div>
    </div>
    <div class="oh-res-box"><div class="oh-res-fill"></div></div>
    <div class="oh-xp-box"><div class="oh-xp-fill"></div></div>
    <div class="oh-skills"></div>
    <div class="oh-status"></div>
  `;
  document.getElementById("overlay-layer").appendChild(el);
  return el;
});

// Overhead QWER icons: lets viewers see skill usage + cooldowns while watching the champion.
const SKILL_KEYS = ["Q", "W", "E", "R"];
const SKILL_FLASH_SEC = 0.6;
// Derive the full cooldown of each cast from upward jumps in the per-frame cd value
// (robust to resets / reductions such as Garen Q or K'Sante All Out).
// Also collect cast timestamps per side/skill for the "just cast" flash.
const skillCastTimes = [0, 1].map(() => SKILL_KEYS.map(() => []));
const aaEventTimes = [[], []];
const aaResetTimes = [[], []];
const passiveProcTimes = [[], []];
{
  const prevCd = [0, 1].map(() => [0, 0, 0, 0]);
  const curMax = [0, 1].map(() => [0, 0, 0, 0]);
  frames.forEach((f) => {
    (f.champs || []).forEach((c, side) => {
      c.cd_max = SKILL_KEYS.map((sk, i) => {
        const cd = c[`${sk.toLowerCase()}_cd`] || 0;
        if (cd > prevCd[side][i] + 0.05) curMax[side][i] = cd;
        if (cd <= 0) curMax[side][i] = 0;
        prevCd[side][i] = cd;
        return curMax[side][i];
      });
      c.aa_max = 1.0 / Math.max(0.5, c.as || 0.65);
    });
    (f.events || []).forEach((ev) => {
      if (ev.side === undefined || ev.side === null) return;
      if (ev.type === "aa") {
        aaEventTimes[ev.side].push(f.t);
        const ck = f.champs && f.champs[ev.side] ? f.champs[ev.side].key : "";
        if (ev.passive_proc || (ev.empowered && (ck === "Aatrox" || ck === "Ambessa" || ck === "KSante"))) {
          passiveProcTimes[ev.side].push(f.t);
        }
      } else if (ev.type === "cast" && ev.skill) {
        const i = SKILL_KEYS.indexOf(String(ev.skill).charAt(0).toUpperCase());
        if (i >= 0) skillCastTimes[ev.side][i].push(f.t);
        if (ev.aa_reset) aaResetTimes[ev.side].push(f.t);
      }
    });
  });
}
function lastTimeAt(arr, t) {
  let lo = 0, hi = arr.length - 1, best = -Infinity;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (arr[mid] <= t) { best = arr[mid]; lo = mid + 1; } else { hi = mid - 1; }
  }
  return best;
}
function lastCastAt(side, i, t) {
  return lastTimeAt(skillCastTimes[side][i], t);
}
const RUNE_META = {
  conqueror: { name: "Conqueror", img: "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/Precision/Conqueror/Conqueror.png" },
  phase_rush: { name: "Phase Rush", img: "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/Sorcery/PhaseRush/PhaseRush.png" },
  grasp: { name: "Grasp of the Undying", img: "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/Resolve/GraspOfTheUndying/GraspOfTheUndying.png" },
  electrocute: { name: "Electrocute", img: "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/Domination/Electrocute/Electrocute.png" },
  bone_plating: { name: "Bone Plating", img: "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/Resolve/BonePlating/BonePlating.png" },
  second_wind: { name: "Second Wind", img: "https://ddragon.leagueoflegends.com/cdn/img/perk-images/Styles/Resolve/SecondWind/SecondWind.png" },
};
const metaRunes = REPLAY.meta?.runes || [
  { keystone: "phase_rush", secondary: "second_wind", label: "phase_rush + second_wind" },
  { keystone: "conqueror", secondary: "bone_plating", label: "conqueror + bone_plating" },
];

const ohSkillEls = ohEls.map((el, side) => {
  const wrap = el.querySelector(".oh-skills");
  const champKey = frames.length ? frames[0].champs[side].key : "";
  const pSlotEl = document.createElement("div");
  pSlotEl.className = "oh-sk oh-passive";
  pSlotEl.innerHTML = `
    <img src="${ddPassiveImg(champKey)}" alt="P" />
    <div class="oh-sk-sweep"></div>
    <div class="oh-sk-num"></div>
    <div class="oh-sk-key">P</div>
    <div class="oh-sk-flash"></div>`;
  wrap.appendChild(pSlotEl);
  const passiveSlot = {
    slot: pSlotEl,
    sweep: pSlotEl.querySelector(".oh-sk-sweep"),
    num: pSlotEl.querySelector(".oh-sk-num"),
    flash: pSlotEl.querySelector(".oh-sk-flash"),
  };
  const aaSlotEl = document.createElement("div");
  aaSlotEl.className = "oh-sk oh-aa";
  aaSlotEl.innerHTML = `
    ${AA_SWORD_SVG}
    <div class="oh-sk-sweep"></div>
    <div class="oh-sk-num"></div>
    <div class="oh-sk-key">AA</div>
    <div class="oh-sk-flash"></div>`;
  wrap.appendChild(aaSlotEl);
  const aaSlot = {
    slot: aaSlotEl,
    sweep: aaSlotEl.querySelector(".oh-sk-sweep"),
    num: aaSlotEl.querySelector(".oh-sk-num"),
    flash: aaSlotEl.querySelector(".oh-sk-flash"),
  };
  const slots = SKILL_KEYS.map((sk) => {
    const slot = document.createElement("div");
    slot.className = "oh-sk";
    slot.innerHTML = `
      <img src="${ddSpellImg(champKey, sk)}" alt="${sk}" />
      <div class="oh-sk-sweep"></div>
      <div class="oh-sk-num"></div>
      <div class="oh-sk-key">${sk}</div>
      <div class="oh-sk-flash"></div>`;
    wrap.appendChild(slot);
    return {
      slot,
      sweep: slot.querySelector(".oh-sk-sweep"),
      num: slot.querySelector(".oh-sk-num"),
      flash: slot.querySelector(".oh-sk-flash"),
    };
  });
  const rCfg = metaRunes[side] || {};
  const ksMeta = RUNE_META[rCfg.keystone];
  const secMeta = RUNE_META[rCfg.secondary];
  let ksEl = null, secEl = null;
  if (ksMeta || secMeta) {
    const div = document.createElement("div");
    div.className = "oh-rune-div";
    wrap.appendChild(div);
  }
  const mkRuneSlot = (meta, isSec) => {
    const d = document.createElement("div");
    d.className = isSec ? "oh-rune sec" : "oh-rune";
    d.innerHTML = `<img src="${meta.img}" alt="${meta.name}" /><div class="oh-rune-sweep"></div><div class="oh-rune-num"></div>`;
    wrap.appendChild(d);
    return { el: d, sweep: d.querySelector(".oh-rune-sweep"), num: d.querySelector(".oh-rune-num") };
  };
  if (ksMeta) ksEl = mkRuneSlot(ksMeta, false);
  if (secMeta) secEl = mkRuneSlot(secMeta, true);
  return { passiveSlot, aaSlot, slots, ksEl, secEl, rCfg, champKey };
});
function computePassiveState(champKey, p0, p1, alpha) {
  const meta = PASSIVE_META[champKey] || { name: "Passive", kind: "aa" };
  if (!p0) {
    return {
      state: "idle", cls: "", dim: true, onCd: false, empAa: false,
      frac: 0, numTxt: "", hudBadge: "", cdTxt: "", tagTxt: "",
      tip: `${champKey} ${meta.name}`,
    };
  }
  const ps = p0;
  const ps1 = p1 || ps;
  const st = ps.state || "idle";
  let cls = "", dim = false, onCd = false, empAa = false;
  let frac = 0, numTxt = "", hudBadge = "", cdTxt = "", tagTxt = "";

  if (champKey === "Aatrox") {
    const cdA = ps.cd || 0;
    const cdB = ps1.cd !== undefined ? ps1.cd : cdA;
    const cd = cdB <= cdA ? lerp(cdA, cdB, alpha) : cdA;
    const maxCd = Math.max(1, ps.max || 22.0);
    if (st === "ready" || cd <= 0.05) {
      cls = "passive-ready-aa";
      empAa = true;
      hudBadge = "RDY";
      tagTxt = "Passive AA READY";
    } else {
      onCd = true;
      dim = true;
      frac = Math.min(1, cd / maxCd);
      numTxt = cd < 1 ? cd.toFixed(1) : String(Math.ceil(cd));
      cdTxt = numTxt;
      tagTxt = `Passive CD ${cd.toFixed(1)}s`;
    }
  } else if (champKey === "Garen") {
    const cdA = ps.cd || 0;
    const cdB = ps1.cd !== undefined ? ps1.cd : cdA;
    const cd = cdB <= cdA ? lerp(cdA, cdB, alpha) : cdA;
    const maxCd = Math.max(1, ps.max || 8.0);
    if (st === "active") {
      cls = "passive-active-regen";
      numTxt = "ON";
      hudBadge = "ON";
      tagTxt = "Perseverance 回復中";
    } else if (st === "ready" || cd <= 0.05) {
      cls = "passive-ready-regen";
      tagTxt = "Perseverance READY";
    } else {
      onCd = true;
      dim = true;
      frac = Math.min(1, cd / maxCd);
      numTxt = cd < 1 ? cd.toFixed(1) : String(Math.ceil(cd));
      cdTxt = numTxt;
      tagTxt = `Perseverance CD ${cd.toFixed(1)}s`;
    }
  } else if (champKey === "Ambessa") {
    const stacks = ps.stacks || 0;
    if (stacks > 0) {
      cls = "passive-ready-aa";
      empAa = true;
      numTxt = String(stacks);
      hudBadge = `×${stacks}`;
      tagTxt = `Passive 強化AA ×${stacks}`;
    } else {
      dim = true;
      tagTxt = "Passive 0/3";
    }
  } else if (champKey === "KSante") {
    const remA = ps.rem || 0;
    const remB = ps1.rem !== undefined ? ps1.rem : remA;
    const rem = remB <= remA ? lerp(remA, remB, alpha) : remA;
    if (rem > 0.05) {
      cls = "passive-ready-aa";
      empAa = true;
      numTxt = rem.toFixed(1);
      hudBadge = rem.toFixed(1);
      tagTxt = `Passive Mark ${rem.toFixed(1)}s`;
    } else {
      dim = true;
      tagTxt = "Passive Mark OFF";
    }
  } else if (champKey === "Teemo") {
    const remA = ps.rem || 0;
    const remB = ps1.rem !== undefined ? ps1.rem : remA;
    const rem = remB <= remA ? lerp(remA, remB, alpha) : remA;
    if (st === "active" || rem > 0.05) {
      cls = "passive-active-regen";
      numTxt = rem.toFixed(1);
      hudBadge = rem.toFixed(1);
      tagTxt = `Passive AS ${rem.toFixed(1)}s`;
    } else if (st === "ready") {
      cls = "passive-ready-regen";
      tagTxt = "Passive Bush Stealth";
    } else {
      dim = true;
      tagTxt = "Passive IDLE";
    }
  } else if (champKey === "Camille") {
    const cdA = ps.cd || 0;
    const cdB = ps1.cd !== undefined ? ps1.cd : cdA;
    const cd = cdB <= cdA ? lerp(cdA, cdB, alpha) : cdA;
    const remA = ps.rem || 0;
    const remB = ps1.rem !== undefined ? ps1.rem : remA;
    const rem = remB <= remA ? lerp(remA, remB, alpha) : remA;
    const maxCd = ps.max || ps.max_cd || 14;
    if (st === "active" || rem > 0.05) {
      cls = "passive-active-regen";
      numTxt = rem.toFixed(1);
      hudBadge = ps.shield_type === "magic" ? "AP" : "AD";
      tagTxt = `Adaptive Shield (${ps.shield_type === "magic" ? "魔法" : "物理"}) ${rem.toFixed(1)}s`;
    } else if (cd > 0.05) {
      onCd = true;
      dim = true;
      frac = Math.max(0, Math.min(1, cd / maxCd));
      cdTxt = cd >= 10 ? Math.ceil(cd).toString() : cd.toFixed(1);
      tagTxt = `Passive CD ${cd.toFixed(1)}s`;
    } else {
      cls = "passive-ready-aa";
      tagTxt = "Adaptive Shield READY";
    }
  } else if (champKey === "Darius") {
    const remA = ps.rem || 0;
    const remB = ps1.rem !== undefined ? ps1.rem : remA;
    const rem = remB <= remA ? lerp(remA, remB, alpha) : remA;
    const stacks = ps.stacks || 0;
    if (st === "active" || rem > 0.05 && stacks >= 5) {
      cls = "passive-active-regen";
      numTxt = rem.toFixed(1);
      hudBadge = "5";
      tagTxt = `Noxian Might ${rem.toFixed(1)}s`;
    } else if (stacks > 0) {
      cls = "passive-ready-aa";
      numTxt = String(stacks);
      hudBadge = String(stacks);
      tagTxt = `Hemorrhage ${stacks}/5`;
    } else {
      dim = true;
      tagTxt = "Hemorrhage 0/5";
    }
  } else if (champKey === "Fiora") {
    const remA = ps.rem || 0;
    const remB = ps1.rem !== undefined ? ps1.rem : remA;
    const rem = remB <= remA ? lerp(remA, remB, alpha) : remA;
    if (st === "active" || rem > 0.05) {
      cls = "passive-active-regen";
      numTxt = rem.toFixed(1);
      hudBadge = ps.r_vitals ? "R" : "MS";
      tagTxt = ps.r_vitals ? `Grand Challenge ${rem.toFixed(1)}s` : `Vital MS ${rem.toFixed(1)}s`;
    } else if (st === "ready") {
      cls = "passive-ready-aa";
      hudBadge = "V";
      tagTxt = "Vital READY";
    } else {
      dim = true;
      tagTxt = "Vital arming";
    }
  } else if (champKey === "Sett") {
    const grit = ps.grit || 0;
    const maxG = ps.max || 1;
    const pct = Math.round(Math.min(100, (grit / maxG) * 100));
    if (st === "active" || pct >= 50) {
      cls = "passive-active-regen";
      numTxt = `${pct}%`;
      hudBadge = `${pct}%`;
      tagTxt = `Grit ${Math.round(grit)} (${pct}%)`;
    } else if (ps.right) {
      cls = "passive-ready-aa";
      empAa = true;
      hudBadge = "R";
      tagTxt = `Right Punch${pct > 0 ? ` • Grit ${pct}%` : ""}`;
    } else if (pct > 0) {
      cls = "passive-ready-regen";
      numTxt = `${pct}%`;
      hudBadge = `${pct}%`;
      tagTxt = `Grit ${Math.round(grit)} (${pct}%)`;
    } else {
      dim = true;
      tagTxt = "Pit Grit 0%";
    }
  } else if (champKey === "Mordekaiser") {
    const remA = ps.rem || 0;
    const remB = ps1.rem !== undefined ? ps1.rem : remA;
    const rem = remB <= remA ? lerp(remA, remB, alpha) : remA;
    const stacks = ps.stacks || 0;
    if (st === "active" || rem > 0.05) {
      cls = "passive-active-regen";
      numTxt = rem.toFixed(1);
      hudBadge = rem.toFixed(1);
      tagTxt = `Darkness Rise ${rem.toFixed(1)}s`;
    } else if (stacks > 0) {
      cls = "passive-ready-aa";
      numTxt = String(stacks);
      hudBadge = String(stacks);
      tagTxt = `Darkness Rise ${stacks}/3`;
    } else {
      dim = true;
      tagTxt = "Darkness Rise 0/3";
    }
  } else {
    dim = true;
  }
  const tip = `${champKey} ${meta.name}${tagTxt ? ` • ${tagTxt}` : ""}`;
  return { state: st, cls, dim, onCd, empAa, frac, numTxt, hudBadge, cdTxt, tagTxt, tip };
}
function computeRuneState(rCfg, rState) {
  const rs = rState || {};
  const ks = rCfg.keystone || "none";
  const sec = rCfg.secondary || "none";
  let ksCls = "", ksFrac = 0, ksTxt = "", ksDim = false;
  if (ks === "conqueror") {
    const st = rs.conq || 0;
    ksDim = st <= 0;
    if (st >= 12) { ksCls = "rune-active"; ksTxt = "12"; }
    else if (st > 0) { ksTxt = String(st); }
  } else if (ks === "grasp") {
    const g = rs.grasp || 0;
    if (g >= 4.0) { ksCls = "rune-grasp"; ksTxt = "RDY"; }
    else if (g > 0) { ksFrac = 1 - g / 4.0; ksTxt = `${Math.floor(g)}`; }
    else { ksDim = true; }
  } else if (ks === "phase_rush") {
    const on = rs.pr_on || 0, cd = rs.pr_cd || 0, hits = rs.pr_hits || 0;
    if (on > 0) { ksCls = "rune-pr"; ksTxt = on.toFixed(1); }
    else if (cd > 0.05) { ksDim = true; ksFrac = Math.min(1, cd / 30); ksTxt = cd < 1 ? cd.toFixed(1) : String(Math.ceil(cd)); }
    else if (hits > 0) { ksTxt = `${hits}/3`; }
  } else if (ks === "electrocute") {
    const cd = rs.elec_cd || 0, hits = rs.elec_hits || 0;
    if (cd > 0.05) { ksDim = true; ksFrac = Math.min(1, cd / 20); ksTxt = cd < 1 ? cd.toFixed(1) : String(Math.ceil(cd)); }
    else if (hits > 0) { ksTxt = `${hits}/3`; }
  }
  let secCls = "", secFrac = 0, secTxt = "", secDim = false;
  if (sec === "bone_plating") {
    const on = rs.bp_on || 0, cd = rs.bp_cd || 0;
    if (on > 0) { secCls = "rune-bp"; secTxt = "ON"; }
    else if (cd > 0.05) { secDim = true; secFrac = Math.min(1, cd / 55); secTxt = String(Math.ceil(cd)); }
  } else if (sec === "second_wind") {
    const sw = rs.sw || 0;
    if (sw > 0) { secCls = "rune-grasp"; secTxt = String(Math.ceil(sw)); }
    else { secDim = true; }
  }
  return { ksCls, ksFrac, ksTxt, ksDim, secCls, secFrac, secTxt, secDim };
}
function updateOverheadSkills(side, c0, c1, alpha, tNow) {
  const pack = ohSkillEls[side];
  const pst = computePassiveState(c0.key, c0.passive, c1.passive, alpha);
  if (pack.passiveSlot) {
    const ps = pack.passiveSlot;
    ps.slot.className = `oh-sk oh-passive${pst.onCd ? " on-cd" : ""}${pst.dim ? " passive-dim" : ""}${pst.cls ? " " + pst.cls : ""}`;
    ps.sweep.style.setProperty("--cdp", `${(pst.frac * 360).toFixed(1)}deg`);
    ps.num.textContent = pst.numTxt;
    const pSince = tNow - lastTimeAt(passiveProcTimes[side], tNow + 1e-6);
    const pFl = pSince >= 0 && pSince < 0.55 ? 1 - pSince / 0.55 : 0;
    ps.flash.style.opacity = pFl.toFixed(2);
    ps.slot.style.transform = pFl > 0 ? `scale(${(1 + 0.25 * pFl).toFixed(3)})` : "";
  }
  if (pack.aaSlot) {
    const aaA = c0.aa_cd || 0;
    const aaB = c1.aa_cd || 0;
    const aaCd = aaB <= aaA ? lerp(aaA, aaB, alpha) : aaA;
    const aaMax = c0.aa_max || (1.0 / Math.max(0.5, c0.as || 0.65));
    const onAaCd = aaCd > 0.05;
    const aaSince = tNow - lastTimeAt(aaEventTimes[side], tNow + 1e-6);
    const rstSince = tNow - lastTimeAt(aaResetTimes[side], tNow + 1e-6);
    const aaFl = aaSince >= 0 && aaSince < 0.42 ? 1 - aaSince / 0.42 : 0;
    const rstFl = rstSince >= 0 && rstSince < 0.55 ? 1 - rstSince / 0.55 : 0;
    const fl = Math.max(aaFl, rstFl);
    pack.aaSlot.slot.classList.toggle("on-cd", onAaCd);
    pack.aaSlot.slot.classList.toggle("aa-firing", aaFl > 0.15);
    pack.aaSlot.slot.classList.toggle("aa-emp", pst.empAa);
    const frac = onAaCd && aaMax > 0 ? Math.min(1, aaCd / aaMax) : 0;
    pack.aaSlot.sweep.style.setProperty("--cdp", `${(frac * 360).toFixed(1)}deg`);
    pack.aaSlot.num.textContent = onAaCd ? aaCd.toFixed(1) : "";
    pack.aaSlot.flash.style.opacity = fl.toFixed(2);
    pack.aaSlot.slot.style.transform = fl > 0 ? `scale(${(1 + 0.24 * fl).toFixed(3)})` : "";
  }
  pack.slots.forEach((s, i) => {
    const key = SKILL_KEYS[i].toLowerCase();
    const cdA = c0[`${key}_cd`] || 0;
    const cdB = c1[`${key}_cd`] || 0;
    // Interpolate only while counting down; a jump up means a new cast happens at the next frame.
    const cd = cdB <= cdA ? lerp(cdA, cdB, alpha) : cdA;
    const maxCd = (c0.cd_max && c0.cd_max[i]) || cd;
    const rank = c0.ranks ? c0.ranks[i] : 1;
    const onCd = cd > 0.05;
    s.slot.classList.toggle("locked", rank <= 0);
    s.slot.classList.toggle("on-cd", rank > 0 && onCd);
    s.slot.classList.toggle("silenced", rank > 0 && (c0.silence || 0) > 0);
    const frac = onCd && maxCd > 0 ? Math.min(1, cd / maxCd) : 0;
    s.sweep.style.setProperty("--cdp", `${(frac * 360).toFixed(1)}deg`);
    s.num.textContent = onCd ? (cd < 1 ? cd.toFixed(1) : String(Math.ceil(cd))) : "";
    const since = tNow - lastCastAt(side, i, tNow + 1e-6);
    const fl = since >= 0 && since < SKILL_FLASH_SEC ? 1 - since / SKILL_FLASH_SEC : 0;
    s.flash.style.opacity = fl.toFixed(2);
    s.slot.style.transform = fl > 0 ? `scale(${(1 + 0.25 * fl).toFixed(3)})` : "";
  });
  const rst = computeRuneState(pack.rCfg, c0.rune);
  if (pack.ksEl) {
    pack.ksEl.el.className = `oh-rune${rst.ksDim ? " dim" : ""}${rst.ksCls ? " " + rst.ksCls : ""}`;
    pack.ksEl.sweep.style.setProperty("--rcp", `${(rst.ksFrac * 360).toFixed(1)}deg`);
    pack.ksEl.num.textContent = rst.ksTxt;
  }
  if (pack.secEl) {
    pack.secEl.el.className = `oh-rune sec${rst.secDim ? " dim" : ""}${rst.secCls ? " " + rst.secCls : ""}`;
    pack.secEl.sweep.style.setProperty("--rcp", `${(rst.secFrac * 360).toFixed(1)}deg`);
    pack.secEl.num.textContent = rst.secTxt;
  }
}

// Minimap Renderer (Summoner's Rift Top-Left + River View)
const mmCanvas = document.getElementById("minimapCanvas");
const mmCtx = mmCanvas.getContext("2d");
const worldToMM = (wx, wz) => [
  ((wx / WORLD_SPAN) + 0.5) * mmCanvas.width,
  ((wz / WORLD_SPAN) + 0.5) * mmCanvas.height,
];
const laneToMM = (pos, lat = 0.0) => {
  const w = laneToWorld(pos, lat);
  return worldToMM(w.x, w.z);
};
function drawMinimap(f) {
  const W = mmCanvas.width, H = mmCanvas.height;
  mmCtx.fillStyle = "#0a151d";
  mmCtx.fillRect(0, 0, W, H);

  // River diagonal
  mmCtx.strokeStyle = "#165c7a";
  mmCtx.lineWidth = 10;
  mmCtx.lineCap = "round";
  mmCtx.beginPath();
  const [r0x, r0y] = worldToMM(rivStartX, rivStartZ);
  const [r1x, r1y] = worldToMM(rivEndX, rivEndZ);
  mmCtx.moveTo(r0x, r0y);
  mmCtx.lineTo(r1x, r1y);
  mmCtx.stroke();

  // Mid & Bot subtle reference lines so Top Lane L-shape pops as Summoner's Rift
  mmCtx.strokeStyle = "rgba(71, 85, 105, 0.35)";
  mmCtx.lineWidth = 4;
  mmCtx.beginPath();
  mmCtx.moveTo(12, H - 12); mmCtx.lineTo(W - 12, 12);
  mmCtx.moveTo(12, H - 12); mmCtx.lineTo(W - 12, H - 12); mmCtx.lineTo(W - 12, 12);
  mmCtx.stroke();

  // L-shaped Top Lane path
  mmCtx.strokeStyle = "#3c493e";
  mmCtx.lineWidth = 11;
  mmCtx.lineJoin = "round";
  mmCtx.beginPath();
  for (let i = 0; i <= 40; i++) {
    const [mx, my] = laneToMM(i / 40, 0);
    if (i === 0) mmCtx.moveTo(mx, my);
    else mmCtx.lineTo(mx, my);
  }
  mmCtx.stroke();

  // 3 Top bushes on minimap
  mmCtx.fillStyle = "#22c55e";
  BUSH_DEFS.forEach(([p0, p1]) => {
    const [bx, by] = laneToMM((p0 + p1) * 0.5, -0.8);
    mmCtx.fillRect(bx - 2.5, by - 2.5, 5, 5);
  });

  // Turrets
  (f.turrets || []).forEach((t) => {
    const [tx, ty] = laneToMM(t.pos, t.lat || 0);
    mmCtx.fillStyle = t.hp > 0 ? (t.side === 0 ? "#60a5fa" : "#f87171") : "#475569";
    mmCtx.fillRect(tx - 3.5, ty - 3.5, 7, 7);
  });

  // Minions
  (f.minions || []).forEach((m) => {
    const [mx, my] = laneToMM(m.pos, m.lat || 0);
    mmCtx.fillStyle = m.side === 0 ? "#93c5fd" : "#fca5a5";
    mmCtx.beginPath();
    mmCtx.arc(mx, my, m.kind === "cannon" ? 2.2 : 1.4, 0, Math.PI * 2);
    mmCtx.fill();
  });

  // Champions
  (f.champs || []).forEach((c, sIdx) => {
    if (c.dead) return;
    const [cx, cy] = laneToMM(c.pos, c.lat || 0);
    mmCtx.fillStyle = sIdx === 0 ? "#2563eb" : "#dc2626";
    mmCtx.beginPath();
    mmCtx.arc(cx, cy, 4.8, 0, Math.PI * 2);
    mmCtx.fill();
    mmCtx.strokeStyle = "#f8fafc";
    mmCtx.lineWidth = 1.4;
    mmCtx.stroke();
  });
}

// Click minimap to jump camera to clicked spot
mmCanvas.onclick = (e) => {
  const rect = mmCanvas.getBoundingClientRect();
  const nx = (e.clientX - rect.left) / rect.width;
  const ny = (e.clientY - rect.top) / rect.height;
  const wx = (nx - 0.5) * WORLD_SPAN;
  const wz = (ny - 0.5) * WORLD_SPAN;
  camMode = "manual";
  document.querySelectorAll(".cam-btn").forEach((b) => b.classList.remove("active"));
  const delta = new THREE.Vector3(wx - controls.target.x, 0, wz - controls.target.z);
  controls.target.set(wx, 0.5, wz);
  camera.position.add(delta);
};

// Key Events & Seek Markers
const seek = document.getElementById("seek");
seek.max = Math.max(0, frames.length - 1);
const markersEl = document.getElementById("markers");
const evListEl = document.getElementById("events-list");
let evCount = 0;

frames.forEach((f, idx) => {
  (f.events || []).forEach((ev) => {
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
    evCount += 1;

    const pct = frames.length > 1 ? (idx / (frames.length - 1)) * 100 : 0;
    if (ev.type !== "cast") {
      const dot = document.createElement("div");
      dot.className = "marker";
      dot.style.left = pct + "%";
      dot.style.background =
        ev.type === "kill" ? (ev.side === 0 ? "#3b82f6" : "#ef4444")
        : ev.type === "plate" ? "#f59e0b"
        : ev.type === "level_up" ? ((ev.level === 2 || ev.level === 6) && ev.first ? "#fde047" : "#c084fc")
        : ev.type === "ward_place" ? "#facc15"
        : ev.type === "bush_aggro_drop" ? "#22c55e"
        : "#10b981";
      dot.title = ev.type === "level_up"
        ? `${fmtTime(f.t)} ${ev.side === 0 ? metaBlue : metaRed} Lv${ev.level}${ev.first ? " 先行" : ""}`
        : `${fmtTime(f.t)} ${ev.type}`;
      dot.onclick = () => { frameFloat = idx; seek.value = idx; lastAppliedEventFrame = -1; };
      markersEl.appendChild(dot);
    }

    const row = document.createElement("div");
    row.className = "ev-row";
    let desc = ev.type;
    let col = "#e2e8f0";
    if (ev.type === "kill") {
      const who = ev.side === 0 ? metaBlue : metaRed;
      desc = `${who} KILL`;
      col = ev.side === 0 ? "#60a5fa" : "#f87171";
    } else if (ev.type === "plate") {
      const who = ev.side === 0 ? metaBlue : metaRed;
      desc = `${who} +${ev.plates} Plate (+${125 * ev.plates}g)`;
      col = "#fbbf24";
    } else if (ev.type === "recall_done") {
      const who = ev.side === 0 ? metaBlue : metaRed;
      const bought = (ev.items || []).map((id) => itemNames[String(id)] || id).join(", ");
      desc = `${who} Recall: ${bought || "Fountain"}`;
      col = "#34d399";
    } else if (ev.type === "shop_buy") {
      const who = ev.side === 0 ? metaBlue : metaRed;
      const bought = (ev.items || []).map((id) => itemNames[String(id)] || id).join(", ");
      const br = ev.branch ? ` [${String(ev.branch).toUpperCase()}]` : "";
      desc = `${who} Shop${br}: ${bought}`;
      col = "#2dd4bf";
    } else if (ev.type === "ward_place") {
      const who = ev.side === 0 ? metaBlue : metaRed;
      desc = `${who} Ward Bush #${(ev.bush ?? 0) + 1}`;
      col = "#fde047";
    } else if (ev.type === "bush_aggro_drop") {
      const who = ev.side === 0 ? metaBlue : metaRed;
      desc = `${who} Bush Aggro Drop`;
      col = "#4ade80";
    } else if (ev.type === "level_up") {
      const who = ev.side === 0 ? metaBlue : metaRed;
      const rTag = ev.level === 6 ? " (R解禁)" : "";
      desc = `${who} Lv${ev.level}${ev.first ? " 先行!" : ""}${rTag}`;
      col = ev.first ? "#fde047" : "#d8b4fe";
    } else if (ev.type === "cast") {
      const who = ev.side === 0 ? metaBlue : metaRed;
      desc = `${who} Cast R`;
      col = "#c084fc";
    }
    row.innerHTML = `<span class="ev-time">${fmtTime(f.t)}</span><span style="color:${col};font-weight:600">${desc}</span>`;
    row.onclick = () => { frameFloat = idx; seek.value = idx; lastAppliedEventFrame = -1; };
    evListEl.appendChild(row);
  });
});
document.getElementById("ev-count").textContent = String(evCount);

function updateChampHud(domId, c, opp, actionIdx, isBlue, skillUpOpts = null) {
  const el = document.getElementById(domId);
  const side = isBlue ? 0 : 1;
  const rCfg = metaRunes[side] || {};
  const rst = computeRuneState(rCfg, c.rune);
  const xpInfo = getXpInfo(c);
  const nearLvl = !xpInfo.maxLvl && xpInfo.rem <= 60;
  const lvlLead = opp && c.lvl > opp.lvl;
  const hpPct = Math.max(0, Math.min(100, (c.hp / Math.max(1, c.max_hp)) * 100));
  const actName = c.dead ? `RESPAWN ${Math.ceil(c.respawn)}s` : (actionNames[actionIdx] || "IDLE");
  const hpColor = isBlue ? "#2563eb" : "#dc2626";
  const aaCd = c.aa_cd || 0;
  const pst = computePassiveState(c.key, c.passive, c.passive, 0);
  const passiveSlotHtml = `
    <div class="skill-slot passive-slot${pst.dim ? " passive-dim" : ""}${pst.cls ? " " + pst.cls : ""}" title="${pst.tip}">
      <img src="${ddPassiveImg(c.key)}" alt="P" />
      ${pst.onCd ? `<div class="cd-mask">${pst.cdTxt}</div>` : (pst.hudBadge ? `<div class="p-badge">${pst.hudBadge}</div>` : "")}
      <div class="key-tag">P</div>
    </div>`;
  const aaSlotHtml = `
    <div class="skill-slot aa-slot${aaCd > 0.05 ? " on-cd" : ""}${pst.empAa ? " aa-emp" : ""}" title="${c.key} AA (AS ${(c.as || 0.65).toFixed(2)}/s • CD ${aaCd > 0.05 ? aaCd.toFixed(2) + "s" : "READY"}${pst.empAa ? " • パッシブ強化" : ""})">
      ${AA_SWORD_SVG}
      ${aaCd > 0.05 ? `<div class="cd-mask">${aaCd.toFixed(1)}</div>` : ""}
      <div class="key-tag">AA</div>
    </div>`;
  const skillPts = skillUpOpts ? Number(skillUpOpts.skillPoints || 0) : 0;
  const canLevel = (skillUpOpts && skillUpOpts.canLevel) ? skillUpOpts.canLevel : null;
  const skillsHtml = passiveSlotHtml + aaSlotHtml + ["Q", "W", "E", "R"].map((sk, idx) => {
    const cd = c[`${sk.toLowerCase()}_cd`] || 0;
    const rank = c.ranks ? (c.ranks[idx] || 0) : 1;
    const maxRank = sk === "R" ? 3 : 5;
    const locked = rank <= 0;
    const canUp = skillPts > 0 && Boolean(canLevel && canLevel[sk]);
    const tip = locked ? `${c.key} ${sk} (未習得)` : `${c.key} ${sk} (Rank ${rank}/${maxRank})`;
    const pipsHtml = Array.from({ length: maxRank }, (_, i) =>
      `<span class="skill-pip${i < rank ? " filled" : ""}"></span>`
    ).join("");
    const lvlUpBtnHtml = canUp
      ? `<button type="button" class="skill-lvlup-btn" data-skill="${sk}" title="${sk} をレベルアップ (${rank}→${rank + 1}) [Ctrl+${sk} / Shift+${sk}]"><svg viewBox="0 0 16 16" aria-hidden="true"><path d="M8 2.2L13.8 8.4H10.1V13.8H5.9V8.4H2.2L8 2.2Z" fill="currentColor"/></svg></button>`
      : "";
    return `
      <div class="skill-col${canUp ? " can-level" : ""}">
        ${lvlUpBtnHtml}
        <div class="skill-slot${locked ? " locked" : ""}${canUp ? " can-level" : ""}" title="${tip}">
          <img src="${ddSpellImg(c.key, sk)}" alt="${sk}" />
          ${locked ? `<div class="lock-mask"></div>` : (cd > 0.1 ? `<div class="cd-mask">${Math.ceil(cd)}</div>` : "")}
          <div class="key-tag">${sk}</div>
        </div>
        <div class="skill-pips${sk === "R" ? " ult-pips" : ""}">${pipsHtml}</div>
      </div>`;
  }).join("");
  const ksMeta = RUNE_META[rCfg.keystone];
  const secMeta = RUNE_META[rCfg.secondary];
  const runeTip = rCfg.label || `${rCfg.keystone || ""} + ${rCfg.secondary || ""}`;
  const runesHtml = `
    <div class="hud-runes" title="${runeTip}">
      ${ksMeta ? `<div class="hud-rune-slot${rst.ksCls === "rune-active" ? " active" : (rst.ksCls === "rune-grasp" ? " grasp-rdy" : "")}"><img src="${ksMeta.img}" alt="${ksMeta.name}" /><div class="rune-badge">${rst.ksTxt}</div></div>` : ""}
      ${secMeta ? `<div class="hud-rune-slot sec${rst.secCls ? " grasp-rdy" : ""}"><img src="${secMeta.img}" alt="${secMeta.name}" /><div class="rune-badge">${rst.secTxt}</div></div>` : ""}
    </div>`;
  const itemsHtml = (c.items || []).slice(0, 6).map((id) => {
    const nm = itemNames[String(id)] || id;
    return `<div class="item-slot" title="${nm}"><img src="${ddItemImg(id)}" alt="${nm}" /></div>`;
  }).join("");
  const xpLabel = xpInfo.maxLvl
    ? `XP MAX (Lv${c.lvl})`
    : `XP ${xpInfo.cur}/${xpInfo.need} (Lv${c.lvl + 1}まで ${xpInfo.rem})`;

  el.innerHTML = `
    <div class="portrait-wrap" title="Click to inspect ${c.key}">
      <img src="${ddChampImg(c.key)}" alt="${c.key}" />
      <div class="lvl-badge${lvlLead ? " lvl-lead" : ""}">${c.lvl}</div>
    </div>
    <div class="hud-center">
      <div class="hud-top-row">
        <span>${c.key} <span style="color:#94a3b8;font-weight:500;">(${c.kills}/${c.deaths} • ${c.cs} CS • ${c.gold}g)</span></span>
        <span class="action-pill">${actName}</span>
      </div>
      <div class="hp-track">
        <div class="hp-fill" style="width:${hpPct}%;background:${hpColor};"></div>
        <div class="hp-text">${Math.round(c.hp)} / ${Math.round(c.max_hp)}${c.shield > 1 ? ` (+${Math.round(c.shield)})` : ""}</div>
      </div>
      <div class="xp-track${nearLvl ? " near-lvl" : ""}">
        <div class="xp-fill" style="width:${xpInfo.pct.toFixed(1)}%;"></div>
        <div class="xp-text">${xpLabel}</div>
      </div>
      <div class="skill-item-row">
        <div class="skills">${skillsHtml}</div>
        ${runesHtml}
        <div class="items-row">${itemsHtml}</div>
      </div>
    </div>
  `;
}
