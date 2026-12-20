// VFX & Projectiles
const vfxList = [];
function spawnRingVfx(x, z, colorHex, maxRadius, duration = 0.55) {
  const mat = new THREE.MeshBasicMaterial({ color: colorHex, side: THREE.DoubleSide, transparent: true, opacity: 0.75 });
  const mesh = new THREE.Mesh(new THREE.RingGeometry(maxRadius * 0.45, maxRadius, 32), mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.set(x, 0.1, z);
  mesh.scale.setScalar(0.25);
  scene.add(mesh);
  vfxList.push({
    mesh,
    age: 0,
    maxAge: duration,
    update: (dt, age, p) => {
      mesh.scale.setScalar(0.25 + p * 0.85);
      mat.opacity = 0.75 * (1.0 - p);
    },
  });
}

function spawnArcSlashVfx(x, z, worldYaw, colorHex, radius = 5.8, duration = 0.48) {
  const mat = new THREE.MeshBasicMaterial({ color: colorHex, side: THREE.DoubleSide, transparent: true, opacity: 0.82 });
  const mesh = new THREE.Mesh(new THREE.RingGeometry(radius * 0.52, radius, 28, 1, -1.1, 2.2), mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.rotation.z = worldYaw;
  mesh.position.set(x, 0.16, z);
  scene.add(mesh);
  vfxList.push({
    mesh,
    age: 0,
    maxAge: duration,
    update: (dt, age, p) => {
      mesh.scale.setScalar(0.8 + p * 0.35);
      mat.opacity = 0.82 * (1.0 - p);
    },
  });
}

function spawnQ2SlamVfx(x, z, worldDir, duration = 0.6) {
  const mat = new THREE.MeshBasicMaterial({ color: 0xf97316, side: THREE.DoubleSide, transparent: true, opacity: 0.85 });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(7.2, 2.0), mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.rotation.z = worldDirToYaw(worldDir);
  mesh.position.set(x + worldDir.x * 3.4, 0.14, z + worldDir.z * 3.4);
  scene.add(mesh);
  vfxList.push({
    mesh,
    age: 0,
    maxAge: duration,
    update: (dt, age, p) => { mat.opacity = 0.85 * (1.0 - p); },
  });
}

// Aatrox Q1/Q2/Q3 & W authentic VFX (1:1 scale with sim/constants.py & champ_kits.py via CURVE_LEN)
const AATROX_Q_DEFAULTS = {
  Q1: { range: 0.056, sweetMin: 0.036, sweetMax: 0.056 },
  Q2: { range: 0.048, sweetMin: 0.028, sweetMax: 0.048 },
  Q3: { range: 0.034, centerOffset: 0.013, radius: 0.021, sweetMin: 0.0, sweetMax: 0.0125 },
};
const AATROX_W_RANGE_NORM = 0.058;
const AATROX_W_BREAK_NORM = 0.036;
const _VFX_UP = new THREE.Vector3(0, 1, 0);
const _vfxTmpA = new THREE.Vector3();
const _vfxTmpB = new THREE.Vector3();
const _vfxTmpDir = new THREE.Vector3();

function disposeObjTree(root) {
  root.traverse((node) => {
    if (node.geometry) node.geometry.dispose();
    if (node.material) {
      const mats = Array.isArray(node.material) ? node.material : [node.material];
      mats.forEach((m) => m.dispose());
    }
  });
}

function addGroundRectBorder(parent, x0, x1, halfW, thick, mat, y) {
  const len = Math.max(0.05, x1 - x0);
  const cx = (x0 + x1) * 0.5;
  const sideGeo = new THREE.PlaneGeometry(len + thick, thick);
  const endGeo = new THREE.PlaneGeometry(thick, halfW * 2 + thick);
  const addBar = (geo, bx, bz) => {
    const m = new THREE.Mesh(geo, mat);
    m.rotation.x = -Math.PI / 2;
    m.position.set(bx, y, bz);
    parent.add(m);
  };
  addBar(sideGeo, cx, -halfW);
  addBar(sideGeo, cx, halfW);
  addBar(endGeo, x0, 0);
  addBar(endGeo, x1, 0);
}

function spawnAatroxQVfx(x, z, worldYaw, stageKey, ev = {}) {
  const def = AATROX_Q_DEFAULTS[stageKey] || AATROX_Q_DEFAULTS.Q1;
  const rangeW = (ev.q_range || def.range) * CURVE_LEN;
  const swMinW = (ev.sweet_min !== undefined ? ev.sweet_min : def.sweetMin) * CURVE_LEN;
  const swMaxW = (ev.sweet_max !== undefined ? ev.sweet_max : def.sweetMax) * CURVE_LEN;
  const isSweet = Boolean(ev.sweet_spot);

  const grp = new THREE.Group();
  grp.position.set(x, 0, z);
  grp.rotation.y = worldYaw;

  const baseFillOp = 0.36;
  const sweetFillOp = isSweet ? 0.80 : 0.58;
  const borderOp = 0.94;
  const baseMat = new THREE.MeshBasicMaterial({
    color: 0x7f1d1d, side: THREE.DoubleSide, transparent: true, opacity: baseFillOp, depthWrite: false,
  });
  const baseEdgeMat = new THREE.MeshBasicMaterial({
    color: 0xef4444, side: THREE.DoubleSide, transparent: true, opacity: 0.78, depthWrite: false,
  });
  const sweetMat = new THREE.MeshBasicMaterial({
    color: isSweet ? 0xfbbf24 : 0xf97316, side: THREE.DoubleSide, transparent: true, opacity: sweetFillOp, depthWrite: false,
  });
  const sweetEdgeMat = new THREE.MeshBasicMaterial({
    color: isSweet ? 0xfef08a : 0xfde047, side: THREE.DoubleSide, transparent: true, opacity: borderOp, depthWrite: false,
  });
  const flashMat = new THREE.MeshBasicMaterial({
    color: 0xfef08a, side: THREE.DoubleSide, transparent: true, opacity: isSweet ? 0.95 : 0.72, depthWrite: false,
  });

  const fadeItems = [
    { mat: baseMat, op: baseFillOp },
    { mat: baseEdgeMat, op: 0.78 },
    { mat: sweetMat, op: sweetFillOp },
    { mat: sweetEdgeMat, op: borderOp },
  ];
  let animExtra = null;

  if (stageKey === "Q1") {
    // Long narrow Darkin Blade rectangle with tip sweet spot
    const xStart = 0.28;
    const halfW = Math.max(1.0, rangeW * 0.145);
    const bodyLen = Math.max(0.1, swMinW - xStart);
    const body = new THREE.Mesh(new THREE.PlaneGeometry(bodyLen, halfW * 2), baseMat);
    body.rotation.x = -Math.PI / 2;
    body.position.set(xStart + bodyLen * 0.5, 0.12, 0);
    grp.add(body);

    const tipLen = Math.max(0.15, swMaxW - swMinW);
    const tip = new THREE.Mesh(new THREE.PlaneGeometry(tipLen, halfW * 2), sweetMat);
    tip.rotation.x = -Math.PI / 2;
    tip.position.set(swMinW + tipLen * 0.5, 0.14, 0);
    grp.add(tip);

    addGroundRectBorder(grp, xStart, rangeW, halfW, 0.11, baseEdgeMat, 0.15);
    addGroundRectBorder(grp, swMinW, swMaxW, halfW, 0.18, sweetEdgeMat, 0.165);

    const slam = new THREE.Mesh(new THREE.BoxGeometry(tipLen, 1.8, halfW * 2), flashMat);
    slam.position.set(swMinW + tipLen * 0.5, 1.2, 0);
    grp.add(slam);
    animExtra = (p) => {
      const f = Math.min(1.0, p / 0.24);
      slam.scale.y = Math.max(0.05, 1.0 - f * 0.9);
      slam.position.y = lerp(1.3, 0.16, f);
      flashMat.opacity = (isSweet ? 0.95 : 0.72) * Math.max(0.0, 1.0 - p / 0.34);
    };
  } else if (stageKey === "Q2") {
    // Wide fan / arc sector with outer curved edge sweet spot
    const halfAng = 0.90;
    const innerR = 0.45;
    const midR = Math.max(innerR + 0.15, swMinW);
    const baseArc = new THREE.Mesh(new THREE.RingGeometry(innerR, midR, 28, 1, -halfAng, halfAng * 2), baseMat);
    baseArc.rotation.x = -Math.PI / 2;
    baseArc.position.y = 0.12;
    grp.add(baseArc);

    const sweetArc = new THREE.Mesh(new THREE.RingGeometry(midR, swMaxW, 32, 1, -halfAng, halfAng * 2), sweetMat);
    sweetArc.rotation.x = -Math.PI / 2;
    sweetArc.position.y = 0.14;
    grp.add(sweetArc);

    const outerEdge = new THREE.Mesh(new THREE.RingGeometry(Math.max(0.1, swMaxW - 0.18), swMaxW, 32, 1, -halfAng, halfAng * 2), sweetEdgeMat);
    outerEdge.rotation.x = -Math.PI / 2;
    outerEdge.position.y = 0.165;
    grp.add(outerEdge);

    const midEdge = new THREE.Mesh(new THREE.RingGeometry(Math.max(0.1, midR - 0.10), midR + 0.06, 32, 1, -halfAng, halfAng * 2), sweetEdgeMat);
    midEdge.rotation.x = -Math.PI / 2;
    midEdge.position.y = 0.165;
    grp.add(midEdge);

    [-halfAng, halfAng].forEach((ang) => {
      const edgeLen = swMaxW - innerR;
      const midDist = (swMaxW + innerR) * 0.5;
      const sideBar = new THREE.Mesh(new THREE.PlaneGeometry(edgeLen, 0.14), baseEdgeMat);
      sideBar.rotation.order = "YXZ";
      sideBar.rotation.y = ang;
      sideBar.rotation.x = -Math.PI / 2;
      sideBar.position.set(Math.cos(ang) * midDist, 0.155, -Math.sin(ang) * midDist);
      grp.add(sideBar);
    });

    const sweepArc = new THREE.Mesh(new THREE.RingGeometry(midR * 0.92, swMaxW * 1.03, 18, 1, -0.32, 0.64), flashMat);
    sweepArc.rotation.x = -Math.PI / 2;
    sweepArc.position.y = 0.21;
    grp.add(sweepArc);
    animExtra = (p) => {
      const f = Math.min(1.0, p / 0.28);
      sweepArc.rotation.z = lerp(-halfAng + 0.32, halfAng - 0.32, f);
      flashMat.opacity = (isSweet ? 0.92 : 0.68) * Math.max(0.0, 1.0 - p / 0.36);
    };
  } else {
    // Circular slam centered in front of caster with tight inner sweet spot (~60% radius, matching LoL 180/300)
    const hasOffsetGeom = ev.q_radius !== undefined || ev.q_center_offset !== undefined;
    const centerOffW = (hasOffsetGeom
      ? (ev.q_center_offset !== undefined ? ev.q_center_offset : def.centerOffset)
      : (ev.q_range !== undefined ? 0.0 : def.centerOffset)) * CURVE_LEN;
    const outerR = (hasOffsetGeom
      ? (ev.q_radius !== undefined ? ev.q_radius : def.radius)
      : (ev.q_range !== undefined ? ev.q_range : def.radius)) * CURVE_LEN;
    const sweetR = Math.min(outerR * 0.92, swMaxW);

    const q3Grp = new THREE.Group();
    q3Grp.position.set(centerOffW, 0, 0);
    grp.add(q3Grp);

    const outerRing = new THREE.Mesh(new THREE.RingGeometry(sweetR, outerR, 40), baseMat);
    outerRing.rotation.x = -Math.PI / 2;
    outerRing.position.y = 0.12;
    q3Grp.add(outerRing);

    const sweetDisk = new THREE.Mesh(new THREE.CircleGeometry(sweetR, 40), sweetMat);
    sweetDisk.rotation.x = -Math.PI / 2;
    sweetDisk.position.y = 0.14;
    q3Grp.add(sweetDisk);

    const outerEdge = new THREE.Mesh(new THREE.RingGeometry(Math.max(0.08, outerR - 0.11), outerR, 44), baseEdgeMat);
    outerEdge.rotation.x = -Math.PI / 2;
    outerEdge.position.y = 0.155;
    q3Grp.add(outerEdge);

    const sweetEdge = new THREE.Mesh(new THREE.RingGeometry(Math.max(0.08, sweetR - 0.12), sweetR, 44), sweetEdgeMat);
    sweetEdge.rotation.x = -Math.PI / 2;
    sweetEdge.position.y = 0.165;
    q3Grp.add(sweetEdge);

    const shock = new THREE.Mesh(new THREE.RingGeometry(Math.max(0.15, outerR - 0.16), outerR, 36), flashMat);
    shock.rotation.x = -Math.PI / 2;
    shock.position.y = 0.22;
    q3Grp.add(shock);

    let pillar = null;
    if (isSweet) {
      pillar = new THREE.Mesh(new THREE.CylinderGeometry(sweetR * 0.18, sweetR * 0.45, 3.0, 16, 1, true), flashMat);
      pillar.position.y = 1.5;
      q3Grp.add(pillar);
    }
    animExtra = (p) => {
      const f = Math.min(1.0, p / 0.42);
      shock.scale.setScalar(0.35 + f * 0.65);
      if (pillar) pillar.scale.set(1.0 + f * 0.30, Math.max(0.1, 1.0 - f * 0.85), 1.0 + f * 0.30);
      flashMat.opacity = (isSweet ? 0.90 : 0.65) * Math.max(0.0, 1.0 - p / 0.44);
    };
  }

  scene.add(grp);
  vfxList.push({
    mesh: grp,
    age: 0,
    maxAge: 0.95,
    dispose: () => disposeObjTree(grp),
    update: (dt, age, p) => {
      // Hold shapes clearly readable for the first 55%, then fade smoothly
      const fade = p < 0.55 ? 1.0 : Math.max(0.0, 1.0 - (p - 0.55) / 0.45);
      fadeItems.forEach((it) => { it.mat.opacity = it.op * fade; });
      if (animExtra) animExtra(p);
    },
  });
}

function spawnAatroxWCastVfx(x, z, tx, tz, wDir, ev = {}, legacyFallback = false) {
  const rangeW = (ev.w_range || AATROX_W_RANGE_NORM) * CURVE_LEN;
  const hit = Boolean(ev.hit);
  const ex = hit ? tx : x + wDir.x * rangeW;
  const ez = hit ? tz : z + wDir.z * rangeW;
  const dx = ex - x;
  const dz = ez - z;
  const dist = Math.max(0.6, Math.hypot(dx, dz));
  const yaw = Math.atan2(-dz, dx);

  const grp = new THREE.Group();
  const laneMat = new THREE.MeshBasicMaterial({
    color: hit ? 0xb91c1c : 0x7f1d1d, side: THREE.DoubleSide, transparent: true, opacity: hit ? 0.38 : 0.24, depthWrite: false,
  });
  const railMat = new THREE.MeshBasicMaterial({
    color: hit ? 0xf43f5e : 0x94a3b8, side: THREE.DoubleSide, transparent: true, opacity: hit ? 0.85 : 0.55, depthWrite: false,
  });
  const laneGrp = new THREE.Group();
  laneGrp.position.set(x, 0, z);
  laneGrp.rotation.y = yaw;
  const corridor = new THREE.Mesh(new THREE.PlaneGeometry(dist, 1.45), laneMat);
  corridor.rotation.x = -Math.PI / 2;
  corridor.position.set(dist * 0.5, 0.13, 0);
  laneGrp.add(corridor);
  [-0.72, 0.72].forEach((lz) => {
    const rail = new THREE.Mesh(new THREE.PlaneGeometry(dist, 0.12), railMat);
    rail.rotation.x = -Math.PI / 2;
    rail.position.set(dist * 0.5, 0.15, lz);
    laneGrp.add(rail);
  });
  grp.add(laneGrp);

  const boltMat = new THREE.MeshBasicMaterial({ color: hit ? 0xfb7185 : 0xcbd5e1, transparent: true, opacity: 0.96 });
  const boltGrp = new THREE.Group();
  const head = new THREE.Mesh(new THREE.ConeGeometry(0.32, 1.15, 6), boltMat);
  head.rotation.z = -Math.PI / 2;
  boltGrp.add(head);
  for (let i = 1; i <= 4; i++) {
    const link = new THREE.Mesh(new THREE.OctahedronGeometry(0.18, 0), boltMat);
    link.position.x = -i * 0.45;
    boltGrp.add(link);
  }
  boltGrp.position.set(x, 1.05, z);
  boltGrp.rotation.y = yaw;
  grp.add(boltGrp);

  scene.add(grp);
  vfxList.push({
    mesh: grp,
    age: 0,
    maxAge: 0.72,
    dispose: () => disposeObjTree(grp),
    update: (dt, age, p) => {
      const fly = Math.min(1.0, p / 0.30);
      boltGrp.position.set(lerp(x, ex, fly), lerp(1.05, 0.95, fly), lerp(z, ez, fly));
      const fade = p < 0.4 ? 1.0 : Math.max(0.0, 1.0 - (p - 0.4) / 0.6);
      laneMat.opacity = (hit ? 0.38 : 0.24) * fade;
      railMat.opacity = (hit ? 0.85 : 0.55) * fade;
      boltMat.opacity = p < 0.36 ? 0.96 : 0.96 * Math.max(0.0, 1.0 - (p - 0.36) / 0.28);
    },
  });

  if (hit) {
    spawnRingVfx(ex, ez, 0xf43f5e, 2.7, 0.62);
    spawnFloatText(ex, 3.6, ez, "W CHAIN!", "#fb7185", 13, 1.15);
    if (legacyFallback) {
      // Fallback anchor zone for older replay payloads without per-frame w_tether fields
      const breakR = AATROX_W_BREAK_NORM * CURVE_LEN;
      const fbGrp = new THREE.Group();
      fbGrp.position.set(ex, 0, ez);
      const zoneMat = new THREE.MeshBasicMaterial({ color: 0x991b1b, side: THREE.DoubleSide, transparent: true, opacity: 0.20, depthWrite: false });
      const ringMat = new THREE.MeshBasicMaterial({ color: 0xef4444, side: THREE.DoubleSide, transparent: true, opacity: 0.78, depthWrite: false });
      const pullMat = new THREE.MeshBasicMaterial({ color: 0xfb7185, side: THREE.DoubleSide, transparent: true, opacity: 0.75, depthWrite: false });
      const zone = new THREE.Mesh(new THREE.CircleGeometry(breakR, 40), zoneMat);
      zone.rotation.x = -Math.PI / 2;
      zone.position.y = 0.08;
      const outer = new THREE.Mesh(new THREE.RingGeometry(breakR - 0.18, breakR, 44), ringMat);
      outer.rotation.x = -Math.PI / 2;
      outer.position.y = 0.11;
      const shrink = new THREE.Mesh(new THREE.RingGeometry(breakR - 0.22, breakR, 44), pullMat);
      shrink.rotation.x = -Math.PI / 2;
      shrink.position.y = 0.12;
      fbGrp.add(zone, outer, shrink);
      scene.add(fbGrp);
      vfxList.push({
        mesh: fbGrp,
        age: 0,
        maxAge: 1.5,
        dispose: () => disposeObjTree(fbGrp),
        update: (dt, age, p) => {
          shrink.scale.setScalar(Math.max(0.12, 1.0 - p * 0.88));
          const fade = p < 0.85 ? 1.0 : (1.0 - (p - 0.85) / 0.15);
          zoneMat.opacity = 0.20 * fade;
          ringMat.opacity = 0.78 * fade;
          pullMat.opacity = 0.75 * fade;
        },
      });
    }
  } else {
    spawnRingVfx(ex, ez, 0x94a3b8, 1.5, 0.45);
    spawnFloatText(x + wDir.x * Math.min(dist, 4.8), 3.3, z + wDir.z * Math.min(dist, 4.8), "W MISS", "#94a3b8", 11, 0.85);
  }
}

function spawnAatroxWPullVfx(fx, fz, tx, tz) {
  spawnDashAfterimage(fx, fz, tx, tz, 0xf43f5e);
  spawnRingVfx(tx, tz, 0xfb7185, 3.0, 0.58);
  spawnFloatText(tx, 3.7, tz, "W PULL!", "#fb7185", 14, 1.15);
}

function spawnAatroxWBreakVfx(x, z) {
  spawnRingVfx(x, z, 0x94a3b8, 2.2, 0.45);
  spawnFloatText(x, 3.5, z, "CHAIN BREAK", "#cbd5e1", 11, 0.95);
}

// Persistent Frame-Synced Aatrox W Infernal Chains Tether Visuals
const aatroxWTetherObjs = [null, null];
function getOrCreateWTetherObj(side) {
  if (aatroxWTetherObjs[side]) return aatroxWTetherObjs[side];
  const breakR = AATROX_W_BREAK_NORM * CURVE_LEN;
  const root = new THREE.Group();
  root.visible = false;

  const anchorGrp = new THREE.Group();
  const zoneMat = new THREE.MeshBasicMaterial({ color: 0x991b1b, side: THREE.DoubleSide, transparent: true, opacity: 0.22, depthWrite: false });
  const zone = new THREE.Mesh(new THREE.CircleGeometry(breakR, 40), zoneMat);
  zone.rotation.x = -Math.PI / 2;
  zone.position.y = 0.085;
  const outerMat = new THREE.MeshBasicMaterial({ color: 0xef4444, side: THREE.DoubleSide, transparent: true, opacity: 0.80, depthWrite: false });
  const outer = new THREE.Mesh(new THREE.RingGeometry(breakR - 0.18, breakR, 48), outerMat);
  outer.rotation.x = -Math.PI / 2;
  outer.position.y = 0.11;
  const pullMat = new THREE.MeshBasicMaterial({ color: 0xfb7185, side: THREE.DoubleSide, transparent: true, opacity: 0.82, depthWrite: false });
  const pullRing = new THREE.Mesh(new THREE.RingGeometry(breakR - 0.22, breakR, 48), pullMat);
  pullRing.rotation.x = -Math.PI / 2;
  pullRing.position.y = 0.125;
  const stakeMat = new THREE.MeshBasicMaterial({ color: 0xf43f5e, transparent: true, opacity: 0.92 });
  const stake = new THREE.Mesh(new THREE.OctahedronGeometry(0.36, 0), stakeMat);
  stake.position.y = 0.45;
  anchorGrp.add(zone, outer, pullRing, stake);
  root.add(anchorGrp);

  const chainMat = new THREE.MeshBasicMaterial({ color: 0xf43f5e, transparent: true, opacity: 0.92 });
  const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.085, 0.085, 1.0, 6), chainMat);
  root.add(beam);
  const links = [];
  for (let i = 0; i < 6; i++) {
    const lk = new THREE.Mesh(new THREE.OctahedronGeometry(0.17, 0), chainMat);
    root.add(lk);
    links.push(lk);
  }
  scene.add(root);
  const obj = { root, anchorGrp, zoneMat, outerMat, pullRing, pullMat, stake, stakeMat, beam, chainMat, links };
  aatroxWTetherObjs[side] = obj;
  return obj;
}

function updateAatroxWTether(side, c0, opp0, oppObj, now) {
  const rem = c0 ? (c0.w_tether || 0) : 0;
  const active = Boolean(c0 && !c0.dead && rem > 0 && opp0 && !opp0.dead && oppObj);
  if (!active) {
    if (aatroxWTetherObjs[side]) aatroxWTetherObjs[side].root.visible = false;
    return;
  }
  const obj = getOrCreateWTetherObj(side);
  const anchorPos = c0.w_anchor !== undefined ? c0.w_anchor : opp0.pos;
  const anchorLat = c0.w_anchor_lat !== undefined ? c0.w_anchor_lat : (opp0.lat || 0);
  const aw = laneToWorld(anchorPos, anchorLat);
  const inside = Math.abs(opp0.pos - anchorPos) <= AATROX_W_BREAK_NORM;
  const urgent = inside && rem < 0.5;
  const pulse = 0.5 + 0.5 * Math.sin(now * 0.014);

  obj.root.visible = true;
  obj.anchorGrp.position.set(aw.x, 0, aw.z);
  obj.stake.rotation.y = now * 0.004;
  obj.pullRing.scale.setScalar(Math.max(0.12, Math.min(1.0, rem / 1.5)));

  obj.zoneMat.opacity = inside ? 0.22 + (urgent ? pulse * 0.14 : 0.0) : 0.07;
  obj.outerMat.color.setHex(inside ? 0xef4444 : 0x94a3b8);
  obj.outerMat.opacity = inside ? 0.82 : 0.36;
  obj.pullMat.color.setHex(urgent ? 0xfef08a : (inside ? 0xfb7185 : 0x94a3b8));
  obj.pullMat.opacity = inside ? 0.85 : 0.30;
  obj.stakeMat.color.setHex(urgent ? 0xfef08a : (inside ? 0xf43f5e : 0x94a3b8));
  obj.chainMat.color.setHex(urgent ? 0xfef08a : (inside ? 0xf43f5e : 0x94a3b8));
  obj.chainMat.opacity = inside ? 0.92 : 0.42;

  _vfxTmpA.set(aw.x, 0.38, aw.z);
  _vfxTmpB.set(oppObj.worldX, 1.15, oppObj.worldZ);
  _vfxTmpDir.subVectors(_vfxTmpB, _vfxTmpA);
  const len = Math.max(0.05, _vfxTmpDir.length());
  obj.beam.position.copy(_vfxTmpA).add(_vfxTmpB).multiplyScalar(0.5);
  obj.beam.scale.set(1, len, 1);
  obj.beam.quaternion.setFromUnitVectors(_VFX_UP, _vfxTmpDir.normalize());
  obj.links.forEach((lk, i) => {
    const f = (i + 1) / (obj.links.length + 1);
    lk.position.set(lerp(_vfxTmpA.x, _vfxTmpB.x, f), lerp(_vfxTmpA.y, _vfxTmpB.y, f), lerp(_vfxTmpA.z, _vfxTmpB.z, f));
    lk.rotation.y = now * 0.006 + i * 0.7;
  });
}

function spawnDemacianJusticeSword(tx, tz) {
  const grp = new THREE.Group();
  const bladeMat = new THREE.MeshBasicMaterial({ color: 0xfef08a, transparent: true, opacity: 0.92 });
  const blade = new THREE.Mesh(new THREE.ConeGeometry(0.85, 6.4, 4), bladeMat);
  blade.rotation.x = Math.PI;
  blade.position.y = 3.2;
  const hilt = new THREE.Mesh(new THREE.BoxGeometry(2.5, 0.32, 0.42), bladeMat);
  hilt.position.y = 6.3;
  grp.add(blade, hilt);
  grp.position.set(tx, 10.5, tz);
  scene.add(grp);
  vfxList.push({
    mesh: grp,
    age: 0,
    maxAge: 0.95,
    update: (dt, age, p) => {
      const fall = Math.min(1.0, p * 3.2);
      grp.position.y = 10.5 * (1.0 - fall);
      bladeMat.opacity = p < 0.55 ? 0.95 : 0.95 * (1.0 - (p - 0.55) / 0.45);
    },
  });
  spawnRingVfx(tx, tz, 0xfacc15, 5.2, 0.8);
}

function spawnDashAfterimage(x0, z0, x1, z1, colorHex) {
  const mat = new THREE.MeshBasicMaterial({ color: colorHex, transparent: true, opacity: 0.65 });
  const len = Math.hypot(x1 - x0, z1 - z0) || 0.1;
  const line = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.11, len, 8), mat);
  line.position.set((x0 + x1) * 0.5, 1.0, (z0 + z1) * 0.5);
  line.rotation.z = Math.PI / 2;
  line.rotation.y = Math.atan2(-(z1 - z0), x1 - x0);
  scene.add(line);
  vfxList.push({
    mesh: line,
    age: 0,
    maxAge: 0.5,
    update: (dt, age, p) => { mat.opacity = 0.65 * (1.0 - p); },
  });
}

function spawnTurretShot(x0, z0, x1, z1, side, targetChamp) {
  const col = targetChamp ? 0xfacc15 : (side === 0 ? 0x60a5fa : 0xf87171);
  const mat = new THREE.MeshBasicMaterial({ color: col });
  const orb = new THREE.Mesh(new THREE.SphereGeometry(targetChamp ? 0.42 : 0.28, 10, 10), mat);
  orb.position.set(x0, 4.65, z0);
  scene.add(orb);
  vfxList.push({
    mesh: orb,
    age: 0,
    maxAge: 0.32,
    update: (dt, age, p) => {
      orb.position.set(lerp(x0, x1, p), lerp(4.65, 0.8, p), lerp(z0, z1, p));
    },
  });
}

function spawnMinionShot(x0, z0, x1, z1, side, kind, toChamp) {
  const col = toChamp ? 0xfb923c : (side === 0 ? 0x60a5fa : 0xf87171);
  const rad = kind === "cannon" ? 0.22 : (toChamp ? 0.16 : 0.12);
  const orb = new THREE.Mesh(
    new THREE.SphereGeometry(rad, 8, 8),
    new THREE.MeshBasicMaterial({ color: col })
  );
  orb.position.set(x0, 0.75, z0);
  scene.add(orb);
  vfxList.push({
    mesh: orb,
    age: 0,
    maxAge: 0.26,
    update: (dt, age, p) => {
      orb.position.set(lerp(x0, x1, p), lerp(0.75, toChamp ? 1.05 : 0.65, p), lerp(z0, z1, p));
    },
  });
}

function spawnAaDartVfx(x0, z0, x1, z1, colorHex = 0x84cc16, size = 0.18, duration = 0.24) {
  const grp = new THREE.Group();
  const mat = new THREE.MeshBasicMaterial({ color: colorHex });
  const body = new THREE.Mesh(new THREE.ConeGeometry(size, size * 3.4, 8), mat);
  body.rotation.z = -Math.PI / 2;
  grp.add(body);
  const yaw = Math.atan2(-(z1 - z0), x1 - x0);
  grp.rotation.y = yaw;
  grp.position.set(x0, 1.15, z0);
  scene.add(grp);
  vfxList.push({
    mesh: grp,
    age: 0,
    maxAge: duration,
    update: (dt, age, p) => {
      grp.position.set(lerp(x0, x1, p), lerp(1.15, 0.95, p), lerp(z0, z1, p));
    },
  });
  const spMat = new THREE.MeshBasicMaterial({ color: colorHex, transparent: true, opacity: 0.85 });
  const spark = new THREE.Mesh(new THREE.SphereGeometry(size * 1.3, 8, 8), spMat);
  spark.position.set(x1, 0.95, z1);
  scene.add(spark);
  vfxList.push({
    mesh: spark,
    age: 0,
    maxAge: duration + 0.12,
    update: (dt, age, p) => {
      spark.scale.setScalar(0.4 + p * 1.4);
      spMat.opacity = 0.85 * (1.0 - p);
    },
  });
}

// Dynamic Teemo Noxious Trap (Mushroom) Pool
const trapPool = new Map();
function getOrCreateTrapObj(tr) {
  let obj = trapPool.get(tr.uid);
  if (obj) return obj;
  const grp = new THREE.Group();
  const stem = new THREE.Mesh(
    new THREE.CylinderGeometry(0.18, 0.24, 0.36, 10),
    new THREE.MeshStandardMaterial({ color: 0xe2e8f0, roughness: 0.7 })
  );
  stem.position.y = 0.18;
  const capMat = new THREE.MeshStandardMaterial({
    color: 0x9333ea,
    emissive: 0x4c1d95,
    emissiveIntensity: 0.55,
    roughness: 0.35,
  });
  const cap = new THREE.Mesh(new THREE.SphereGeometry(0.46, 12, 8, 0, Math.PI * 2, 0, Math.PI * 0.58), capMat);
  cap.position.y = 0.34;
  const ring = new THREE.Mesh(
    new THREE.RingGeometry(0.75, 0.92, 22),
    new THREE.MeshBasicMaterial({ color: 0x84cc16, side: THREE.DoubleSide, transparent: true, opacity: 0.35 })
  );
  ring.rotation.x = -Math.PI / 2;
  ring.position.y = 0.04;
  grp.add(stem, cap, ring);
  scene.add(grp);
  obj = { grp, capMat, ring };
  trapPool.set(tr.uid, obj);
  return obj;
}

// Dynamic Stealth Ward Pool
const wardPool = new Map();
function getOrCreateWardObj(w) {
  let obj = wardPool.get(w.uid);
  if (obj) return obj;
  const grp = new THREE.Group();
  const teamCol = w.side === 0 ? 0x38bdf8 : 0xfb7185;
  const pole = new THREE.Mesh(
    new THREE.CylinderGeometry(0.10, 0.14, 1.05, 8),
    new THREE.MeshStandardMaterial({ color: 0xfef08a, emissive: 0xca8a04, emissiveIntensity: 0.4, roughness: 0.35 })
  );
  pole.position.y = 0.52;
  const gemMat = new THREE.MeshStandardMaterial({
    color: teamCol,
    emissive: teamCol,
    emissiveIntensity: 0.9,
    roughness: 0.2,
  });
  const gem = new THREE.Mesh(new THREE.OctahedronGeometry(0.28, 0), gemMat);
  gem.position.y = 1.22;
  const ring = new THREE.Mesh(
    new THREE.RingGeometry(1.5, 1.75, 28),
    new THREE.MeshBasicMaterial({ color: 0xfde047, side: THREE.DoubleSide, transparent: true, opacity: 0.32 })
  );
  ring.rotation.x = -Math.PI / 2;
  ring.position.y = 0.05;
  grp.add(pole, gem, ring);
  scene.add(grp);
  obj = { grp, gem, ring };
  wardPool.set(w.uid, obj);
  return obj;
}

function spawnAaSlashVfx(x0, z0, x1, z1, side, targetKind, empowered) {
  const dx = x1 - x0;
  const dz = z1 - z0;
  const dist = Math.hypot(dx, dz);
  const yaw = dist > 1e-4 ? Math.atan2(-dz, dx) : (side === 0 ? 0 : Math.PI);
  const isChamp = targetKind === "champ";
  const slashCol = empowered
    ? 0xf97316
    : (isChamp ? (side === 0 ? 0xfde047 : 0xfb7185) : (side === 0 ? 0x93c5fd : 0xfca5a5));
  const rad = empowered ? 3.1 : (isChamp ? 2.6 : 2.15);
  const dur = empowered ? 0.36 : 0.30;

  // 1. Dynamic tilted 3D melee cleave arc sweeping across target direction
  const arcMat = new THREE.MeshBasicMaterial({
    color: slashCol,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: isChamp || empowered ? 0.92 : 0.78,
  });
  const arc = new THREE.Mesh(new THREE.RingGeometry(rad * 0.42, rad, 22, 1, -0.95, 1.9), arcMat);
  arc.rotation.order = "YXZ";
  arc.rotation.x = -Math.PI / 2 + 0.26;
  arc.rotation.z = yaw - 0.55;
  arc.position.set(x0 + Math.cos(yaw) * 0.35, 1.15, z0 - Math.sin(yaw) * 0.35);
  scene.add(arc);
  vfxList.push({
    mesh: arc,
    age: 0,
    maxAge: dur,
    update: (dt, age, p) => {
      arc.rotation.z = yaw - 0.55 + p * 1.15;
      arc.scale.setScalar(0.72 + p * 0.42);
      arcMat.opacity = (isChamp || empowered ? 0.92 : 0.78) * (1.0 - p);
    },
  });

  // 2. Crisp impact slash + tracer connecting attacker weapon to exact target
  if (dist > 0.25) {
    const beamMat = new THREE.MeshBasicMaterial({
      color: empowered ? 0xfef08a : slashCol,
      transparent: true,
      opacity: isChamp ? 0.72 : 0.52,
    });
    const beam = new THREE.Mesh(
      new THREE.CylinderGeometry(0.05, isChamp ? 0.14 : 0.09, Math.min(dist, 5.5), 6),
      beamMat
    );
    beam.position.set((x0 + x1) * 0.5, 1.0, (z0 + z1) * 0.5);
    beam.rotation.z = Math.PI / 2;
    beam.rotation.y = yaw;
    scene.add(beam);
    vfxList.push({
      mesh: beam,
      age: 0,
      maxAge: 0.22,
      update: (dt, age, p) => { beamMat.opacity = (isChamp ? 0.72 : 0.52) * (1.0 - p); },
    });
  }

  // 3. Target impact spark burst
  const sparkMat = new THREE.MeshBasicMaterial({
    color: empowered ? 0xfef08a : (isChamp ? 0xffffff : slashCol),
    transparent: true,
    opacity: 0.9,
  });
  const spark = new THREE.Mesh(new THREE.OctahedronGeometry(isChamp || empowered ? 0.46 : 0.30, 0), sparkMat);
  spark.position.set(x1, isChamp ? 1.2 : 0.72, z1);
  scene.add(spark);
  vfxList.push({
    mesh: spark,
    age: 0,
    maxAge: 0.26,
    update: (dt, age, p) => {
      spark.scale.setScalar(0.5 + p * 1.65);
      spark.rotation.y += dt * 10;
      sparkMat.opacity = 0.9 * (1.0 - p);
    },
  });
}

function spawnKnockupVfx(x, z, duration = 0.62) {
  const grp = new THREE.Group();
  grp.position.set(x, 0, z);

  const shockGeo = new THREE.RingGeometry(0.45, 1.15, 28);
  const shockMat = new THREE.MeshBasicMaterial({
    color: 0xfef08a,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.92,
    depthWrite: false,
  });
  const shock = new THREE.Mesh(shockGeo, shockMat);
  shock.rotation.x = -Math.PI / 2;
  shock.position.y = 0.16;
  grp.add(shock);

  const gustGeo = new THREE.TorusGeometry(0.95, 0.06, 8, 24);
  const gustMats = [];
  const gusts = [];
  for (let i = 0; i < 3; i++) {
    const gm = new THREE.MeshBasicMaterial({
      color: i === 0 ? 0xfef08a : 0xe0f2fe,
      transparent: true,
      opacity: 0.85 - i * 0.14,
      depthWrite: false,
    });
    const gMesh = new THREE.Mesh(gustGeo, gm);
    gMesh.rotation.x = Math.PI / 2;
    gMesh.position.y = 0.25 + i * 0.40;
    grp.add(gMesh);
    gustMats.push(gm);
    gusts.push(gMesh);
  }

  const streakGeo = new THREE.PlaneGeometry(0.18, 1.65);
  const streakMat = new THREE.MeshBasicMaterial({
    color: 0xf8fafc,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.78,
    depthWrite: false,
  });
  const streaks = [];
  for (let i = 0; i < 4; i++) {
    const ang = (i * Math.PI) * 0.5 + 0.35;
    const s = new THREE.Mesh(streakGeo, streakMat);
    s.position.set(Math.cos(ang) * 0.95, 0.9, Math.sin(ang) * 0.95);
    s.rotation.y = -ang + Math.PI * 0.5;
    grp.add(s);
    streaks.push(s);
  }

  scene.add(grp);
  vfxList.push({
    mesh: grp,
    age: 0,
    maxAge: duration,
    update: (dt, age, p) => {
      const f = Math.min(1.0, p);
      shock.scale.setScalar(0.55 + f * 1.95);
      shockMat.opacity = 0.92 * (1.0 - f);
      gusts.forEach((g, idx) => {
        g.position.y = 0.22 + idx * 0.45 + f * (2.6 + idx * 0.35);
        g.scale.setScalar(0.75 + f * 0.72);
        g.rotation.z += dt * (7.5 + idx * 2.0);
        gustMats[idx].opacity = (0.85 - idx * 0.14) * Math.max(0.0, 1.0 - f);
      });
      streaks.forEach((s, idx) => {
        s.position.y = 0.75 + f * 2.55 + (idx % 2) * 0.25;
        s.scale.y = 0.8 + Math.sin(Math.PI * f) * 0.75;
      });
      streakMat.opacity = 0.78 * Math.max(0.0, 1.0 - f * 1.15);
    },
    dispose: () => {
      shockGeo.dispose();
      shockMat.dispose();
      gustGeo.dispose();
      gustMats.forEach((m) => m.dispose());
      streakGeo.dispose();
      streakMat.dispose();
    },
  });
}

function spawnLevelUpVfx(x, z, level, isFirst) {
  const isMajor = level === 2 || level === 6 || level === 11;
  const col = isFirst || isMajor ? 0xfde047 : 0xc084fc;
  const pillarH = isMajor ? 11.5 : 8.0;
  const pillarMat = new THREE.MeshBasicMaterial({
    color: col,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: isMajor ? 0.58 : 0.44,
  });
  const pillar = new THREE.Mesh(
    new THREE.CylinderGeometry(isMajor ? 1.05 : 0.85, isMajor ? 1.55 : 1.2, pillarH, 20, 1, true),
    pillarMat
  );
  pillar.position.set(x, pillarH * 0.5, z);
  scene.add(pillar);
  vfxList.push({
    mesh: pillar,
    age: 0,
    maxAge: isMajor ? 1.25 : 0.95,
    update: (dt, age, p) => {
      pillar.scale.set(1.0 + p * 0.35, 1.0 + p * 0.25, 1.0 + p * 0.35);
      pillarMat.opacity = (isMajor ? 0.58 : 0.44) * (1.0 - p);
    },
  });
  spawnRingVfx(x, z, col, isMajor ? 4.8 : 3.2, isMajor ? 0.95 : 0.65);
  if (isMajor) spawnRingVfx(x, z, 0xfef08a, 3.0, 0.75);
}

const floatTexts = [];
function spawnFloatText(wx, wy, wz, text, color, fontSize = 14, duration = 1.05) {
  const el = document.createElement("div");
  el.className = "float-txt";
  el.textContent = text;
  el.style.color = color;
  el.style.fontSize = `${fontSize}px`;
  document.getElementById("overlay-layer").appendChild(el);
  floatTexts.push({ el, wx, wy, wz, age: 0, maxAge: duration });
}
