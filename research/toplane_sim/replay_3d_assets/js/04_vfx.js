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
const AATROX_Q_CAST_TIME = 0.60;
const AATROX_Q_DEFAULTS = {
  Q1: { range: 0.056, sweetMin: 0.036, sweetMax: 0.056 },
  Q2: { range: 0.048, sweetMin: 0.028, sweetMax: 0.048 },
  Q3: { range: 0.034, centerOffset: 0.013, radius: 0.021, sweetMin: 0.0, sweetMax: 0.0125 },
};
const AATROX_W_RANGE_NORM = 0.058;
const AATROX_W_CAST_TIME = 0.25;
const AATROX_W_BOX_HALF_LEN = 0.036;
const AATROX_W_BOX_HALF_WIDTH = 0.023;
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

function spawnAatroxWHitVfx(x, z) {
  spawnRingVfx(x, z, 0xf43f5e, 2.7, 0.58);
  spawnFloatText(x, 3.6, z, "W CHAIN!", "#fb7185", 13, 1.1);
}

function spawnAatroxWMissVfx(x, z, blockedBy) {
  spawnRingVfx(x, z, 0x94a3b8, 1.6, 0.42);
  spawnFloatText(x, 3.2, z, blockedBy === "minion" ? "W BLOCKED" : "W MISS", "#94a3b8", 11, 0.85);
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

// Persistent Frame-Synced Aatrox W Cast Telegraph & Flying Chain Projectile
const aatroxWProjObjs = [null, null];
function getOrCreateWProjObj(side) {
  if (aatroxWProjObjs[side]) return aatroxWProjObjs[side];
  const root = new THREE.Group();
  root.visible = false;

  // 0.25s cast-time ground telegraph lane
  const teleGrp = new THREE.Group();
  const rangeW = AATROX_W_RANGE_NORM * CURVE_LEN;
  const teleMat = new THREE.MeshBasicMaterial({
    color: 0x991b1b, side: THREE.DoubleSide, transparent: true, opacity: 0.24, depthWrite: false,
  });
  const teleRailMat = new THREE.MeshBasicMaterial({
    color: 0xf43f5e, side: THREE.DoubleSide, transparent: true, opacity: 0.72, depthWrite: false,
  });
  const teleFillMat = new THREE.MeshBasicMaterial({
    color: 0xfb7185, side: THREE.DoubleSide, transparent: true, opacity: 0.36, depthWrite: false,
  });
  const corridor = new THREE.Mesh(new THREE.PlaneGeometry(rangeW, 1.35), teleMat);
  corridor.rotation.x = -Math.PI / 2;
  corridor.position.set(rangeW * 0.5, 0.11, 0);
  teleGrp.add(corridor);
  addGroundRectBorder(teleGrp, 0.2, rangeW, 0.68, 0.10, teleRailMat, 0.125);
  const teleCharge = new THREE.Mesh(new THREE.PlaneGeometry(rangeW, 1.18), teleFillMat);
  teleCharge.rotation.x = -Math.PI / 2;
  teleCharge.position.set(0.2, 0.13, 0);
  teleGrp.add(teleCharge);
  root.add(teleGrp);

  // Flying chain projectile (spear head + trailing chain beam & links)
  const flyGrp = new THREE.Group();
  const boltMat = new THREE.MeshBasicMaterial({ color: 0xfb7185, transparent: true, opacity: 0.96 });
  const trailMat = new THREE.MeshBasicMaterial({ color: 0xef4444, transparent: true, opacity: 0.85 });
  const headGrp = new THREE.Group();
  const head = new THREE.Mesh(new THREE.ConeGeometry(0.32, 1.25, 6), boltMat);
  head.rotation.z = -Math.PI / 2;
  const collar = new THREE.Mesh(new THREE.OctahedronGeometry(0.24, 0), boltMat);
  collar.position.x = -0.55;
  headGrp.add(head, collar);
  flyGrp.add(headGrp);
  const trailBeam = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 1.0, 6), trailMat);
  flyGrp.add(trailBeam);
  const trailLinks = [];
  for (let i = 0; i < 5; i++) {
    const lk = new THREE.Mesh(new THREE.OctahedronGeometry(0.16, 0), boltMat);
    flyGrp.add(lk);
    trailLinks.push(lk);
  }
  root.add(flyGrp);
  scene.add(root);
  const obj = { root, teleGrp, teleCharge, rangeW, flyGrp, headGrp, trailBeam, trailLinks };
  aatroxWProjObjs[side] = obj;
  return obj;
}

function updateAatroxWCastAndProj(side, c, now) {
  const castRem = c && !c.dead ? (c.w_cast || 0) : 0;
  const proj = c && !c.dead && Array.isArray(c.w_proj) && c.w_proj.length >= 4 ? c.w_proj : null;
  if (castRem <= 0 && !proj) {
    if (aatroxWProjObjs[side]) aatroxWProjObjs[side].root.visible = false;
    return;
  }
  const obj = getOrCreateWProjObj(side);
  obj.root.visible = true;

  if (castRem > 0) {
    const wp = laneToWorld(c.pos, c.lat || 0);
    const facing = c.w_cast_facing !== undefined ? c.w_cast_facing : (c.facing || 0);
    const wYaw = worldDirToYaw(localFacingToWorldDir(c.pos, facing));
    const prog = Math.max(0.06, Math.min(1.0, 1.0 - castRem / AATROX_W_CAST_TIME));
    obj.teleGrp.visible = true;
    obj.teleGrp.position.set(wp.x, 0, wp.z);
    obj.teleGrp.rotation.y = wYaw;
    obj.teleCharge.scale.set(prog, 1, 1);
    obj.teleCharge.position.x = 0.2 + obj.rangeW * prog * 0.5;
  } else {
    obj.teleGrp.visible = false;
  }

  if (proj) {
    const [pPos, pLat, pFacing, traveled] = proj;
    const tipW = laneToWorld(pPos, pLat);
    const wDir = localFacingToWorldDir(pPos, pFacing);
    const wYaw = worldDirToYaw(wDir);
    const tailLen = Math.max(1.2, Math.min(traveled * CURVE_LEN, 7.5));
    const tailX = tipW.x - wDir.x * tailLen;
    const tailZ = tipW.z - wDir.z * tailLen;

    obj.flyGrp.visible = true;
    obj.headGrp.position.set(tipW.x, 0.98, tipW.z);
    obj.headGrp.rotation.y = wYaw;

    _vfxTmpA.set(tailX, 0.95, tailZ);
    _vfxTmpB.set(tipW.x, 0.98, tipW.z);
    _vfxTmpDir.subVectors(_vfxTmpB, _vfxTmpA);
    const len = Math.max(0.1, _vfxTmpDir.length());
    obj.trailBeam.position.copy(_vfxTmpA).add(_vfxTmpB).multiplyScalar(0.5);
    obj.trailBeam.scale.set(1, len, 1);
    obj.trailBeam.quaternion.setFromUnitVectors(_VFX_UP, _vfxTmpDir.normalize());
    obj.trailLinks.forEach((lk, i) => {
      const f = (i + 1) / (obj.trailLinks.length + 1);
      lk.position.set(lerp(tailX, tipW.x, f), 0.96, lerp(tailZ, tipW.z, f));
      lk.rotation.y = now * 0.012 + i * 0.9;
    });
  } else {
    obj.flyGrp.visible = false;
  }
}

// Persistent Frame-Synced Aatrox W Infernal Chains Rectangular Impact Zone & Tether
const aatroxWTetherObjs = [null, null];
function getOrCreateWTetherObj(side) {
  if (aatroxWTetherObjs[side]) return aatroxWTetherObjs[side];
  const halfLen = AATROX_W_BOX_HALF_LEN * CURVE_LEN;
  const halfW = AATROX_W_BOX_HALF_WIDTH * CURVE_LEN;
  const root = new THREE.Group();
  root.visible = false;

  const anchorGrp = new THREE.Group();
  const zoneMat = new THREE.MeshBasicMaterial({ color: 0x991b1b, side: THREE.DoubleSide, transparent: true, opacity: 0.22, depthWrite: false });
  const zone = new THREE.Mesh(new THREE.PlaneGeometry(halfLen * 2, halfW * 2), zoneMat);
  zone.rotation.x = -Math.PI / 2;
  zone.position.y = 0.085;
  anchorGrp.add(zone);

  const outerMat = new THREE.MeshBasicMaterial({ color: 0xef4444, side: THREE.DoubleSide, transparent: true, opacity: 0.85, depthWrite: false });
  addGroundRectBorder(anchorGrp, -halfLen, halfLen, halfW, 0.18, outerMat, 0.11);

  // Darkin corner runes at the 4 corners of the rectangular impact box
  const cornerGeo = new THREE.PlaneGeometry(0.62, 0.62);
  [[-halfLen, -halfW], [-halfLen, halfW], [halfLen, -halfW], [halfLen, halfW]].forEach(([cx, cz]) => {
    const cm = new THREE.Mesh(cornerGeo, outerMat);
    cm.rotation.x = -Math.PI / 2;
    cm.rotation.z = Math.PI / 4;
    cm.position.set(cx, 0.12, cz);
    anchorGrp.add(cm);
  });

  // Shrinking inner rectangle indicating remaining time before pull
  const pullMat = new THREE.MeshBasicMaterial({ color: 0xfb7185, side: THREE.DoubleSide, transparent: true, opacity: 0.85, depthWrite: false });
  const pullBox = new THREE.Group();
  addGroundRectBorder(pullBox, -halfLen, halfLen, halfW, 0.15, pullMat, 0.13);
  anchorGrp.add(pullBox);

  const stakeMat = new THREE.MeshBasicMaterial({ color: 0xf43f5e, transparent: true, opacity: 0.92 });
  const stake = new THREE.Mesh(new THREE.OctahedronGeometry(0.36, 0), stakeMat);
  stake.position.y = 0.45;
  anchorGrp.add(stake);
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
  const obj = { root, anchorGrp, zoneMat, outerMat, pullBox, pullMat, stake, stakeMat, beam, chainMat, links };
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
  const anchorFacing = c0.w_anchor_facing !== undefined ? c0.w_anchor_facing : (c0.facing || 0);
  const aw = laneToWorld(anchorPos, anchorLat);
  const anchorYaw = worldDirToYaw(localFacingToWorldDir(anchorPos, anchorFacing));

  const dx = opp0.pos - anchorPos;
  const dy = ((opp0.lat || 0) - anchorLat) * (0.095 * 0.5);
  const cosF = Math.cos(anchorFacing);
  const sinF = Math.sin(anchorFacing);
  const fwd = dx * cosF + dy * sinF;
  const sideDist = -dx * sinF + dy * cosF;
  const inside = Math.abs(fwd) <= AATROX_W_BOX_HALF_LEN && Math.abs(sideDist) <= AATROX_W_BOX_HALF_WIDTH;
  const urgent = inside && rem < 0.5;
  const pulse = 0.5 + 0.5 * Math.sin(now * 0.014);

  obj.root.visible = true;
  obj.anchorGrp.position.set(aw.x, 0, aw.z);
  obj.anchorGrp.rotation.y = anchorYaw;
  obj.stake.rotation.y = now * 0.004;
  const sc = Math.max(0.10, Math.min(1.0, rem / 1.5));
  obj.pullBox.scale.set(sc, 1, sc);

  obj.zoneMat.opacity = inside ? 0.22 + (urgent ? pulse * 0.14 : 0.0) : 0.07;
  obj.outerMat.color.setHex(inside ? 0xef4444 : 0x94a3b8);
  obj.outerMat.opacity = inside ? 0.85 : 0.36;
  obj.pullMat.color.setHex(urgent ? 0xfef08a : (inside ? 0xfb7185 : 0x94a3b8));
  obj.pullMat.opacity = inside ? 0.88 : 0.30;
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

// Persistent Frame-Synced Aatrox Q1/Q2/Q3 Windup Telegraph & Authentic 3D Swing Motion
const aatroxQTelegraphObjs = [null, null];
function getOrCreateAatroxQTelegraph(side) {
  if (aatroxQTelegraphObjs[side]) return aatroxQTelegraphObjs[side];
  const root = new THREE.Group();
  root.visible = false;
  const baseMat = new THREE.MeshBasicMaterial({
    color: 0x7f1d1d, side: THREE.DoubleSide, transparent: true, opacity: 0.24, depthWrite: false,
  });
  const sweetMat = new THREE.MeshBasicMaterial({
    color: 0xf97316, side: THREE.DoubleSide, transparent: true, opacity: 0.42, depthWrite: false,
  });
  const borderMat = new THREE.MeshBasicMaterial({
    color: 0xef4444, side: THREE.DoubleSide, transparent: true, opacity: 0.85, depthWrite: false,
  });
  const sweetBorderMat = new THREE.MeshBasicMaterial({
    color: 0xfde047, side: THREE.DoubleSide, transparent: true, opacity: 0.92, depthWrite: false,
  });
  const chargeMat = new THREE.MeshBasicMaterial({
    color: 0xfca5a5, side: THREE.DoubleSide, transparent: true, opacity: 0.32, depthWrite: false,
  });

  // Q1: narrow rectangle + tip sweet spot + forward fill bar
  const q1Grp = new THREE.Group();
  const d1 = AATROX_Q_DEFAULTS.Q1;
  const r1 = d1.range * CURVE_LEN;
  const sw1Min = d1.sweetMin * CURVE_LEN;
  const sw1Max = d1.sweetMax * CURVE_LEN;
  const xStart1 = 0.28;
  const halfW1 = Math.max(1.0, r1 * 0.145);
  const bodyLen1 = Math.max(0.1, sw1Min - xStart1);
  const q1Body = new THREE.Mesh(new THREE.PlaneGeometry(bodyLen1, halfW1 * 2), baseMat);
  q1Body.rotation.x = -Math.PI / 2;
  q1Body.position.set(xStart1 + bodyLen1 * 0.5, 0.10, 0);
  const tipLen1 = Math.max(0.15, sw1Max - sw1Min);
  const q1Tip = new THREE.Mesh(new THREE.PlaneGeometry(tipLen1, halfW1 * 2), sweetMat);
  q1Tip.rotation.x = -Math.PI / 2;
  q1Tip.position.set(sw1Min + tipLen1 * 0.5, 0.115, 0);
  addGroundRectBorder(q1Grp, xStart1, r1, halfW1, 0.10, borderMat, 0.13);
  addGroundRectBorder(q1Grp, sw1Min, sw1Max, halfW1, 0.15, sweetBorderMat, 0.14);
  const q1FillLen = Math.max(0.2, r1 - xStart1);
  const q1Charge = new THREE.Mesh(new THREE.PlaneGeometry(q1FillLen, halfW1 * 1.92), chargeMat);
  q1Charge.rotation.x = -Math.PI / 2;
  q1Charge.position.set(xStart1, 0.125, 0);
  q1Grp.add(q1Body, q1Tip, q1Charge);
  root.add(q1Grp);

  // Q2: wide fan + outer edge sweet spot + radial fill arc
  const q2Grp = new THREE.Group();
  const d2 = AATROX_Q_DEFAULTS.Q2;
  const sw2Min = d2.sweetMin * CURVE_LEN;
  const sw2Max = d2.sweetMax * CURVE_LEN;
  const halfAng2 = 0.90;
  const innerR2 = 0.45;
  const q2Base = new THREE.Mesh(new THREE.RingGeometry(innerR2, sw2Min, 28, 1, -halfAng2, halfAng2 * 2), baseMat);
  q2Base.rotation.x = -Math.PI / 2;
  q2Base.position.y = 0.10;
  const q2Sweet = new THREE.Mesh(new THREE.RingGeometry(sw2Min, sw2Max, 32, 1, -halfAng2, halfAng2 * 2), sweetMat);
  q2Sweet.rotation.x = -Math.PI / 2;
  q2Sweet.position.y = 0.115;
  const q2Outer = new THREE.Mesh(new THREE.RingGeometry(Math.max(0.1, sw2Max - 0.16), sw2Max, 32, 1, -halfAng2, halfAng2 * 2), sweetBorderMat);
  q2Outer.rotation.x = -Math.PI / 2;
  q2Outer.position.y = 0.14;
  const q2Mid = new THREE.Mesh(new THREE.RingGeometry(Math.max(0.1, sw2Min - 0.08), sw2Min + 0.06, 32, 1, -halfAng2, halfAng2 * 2), sweetBorderMat);
  q2Mid.rotation.x = -Math.PI / 2;
  q2Mid.position.y = 0.14;
  [-halfAng2, halfAng2].forEach((ang) => {
    const edgeLen = sw2Max - innerR2;
    const midDist = (sw2Max + innerR2) * 0.5;
    const sideBar = new THREE.Mesh(new THREE.PlaneGeometry(edgeLen, 0.12), borderMat);
    sideBar.rotation.order = "YXZ";
    sideBar.rotation.y = ang;
    sideBar.rotation.x = -Math.PI / 2;
    sideBar.position.set(Math.cos(ang) * midDist, 0.13, -Math.sin(ang) * midDist);
    q2Grp.add(sideBar);
  });
  const q2Charge = new THREE.Mesh(new THREE.CircleGeometry(sw2Max, 32, -halfAng2, halfAng2 * 2), chargeMat);
  q2Charge.rotation.x = -Math.PI / 2;
  q2Charge.position.y = 0.125;
  q2Grp.add(q2Base, q2Sweet, q2Outer, q2Mid, q2Charge);
  root.add(q2Grp);

  // Q3: forward offset circle + center sweet spot + expanding charge disk
  const q3Grp = new THREE.Group();
  const d3 = AATROX_Q_DEFAULTS.Q3;
  const off3 = d3.centerOffset * CURVE_LEN;
  const outR3 = d3.radius * CURVE_LEN;
  const swR3 = d3.sweetMax * CURVE_LEN;
  const q3Inner = new THREE.Group();
  q3Inner.position.set(off3, 0, 0);
  const q3OuterRing = new THREE.Mesh(new THREE.RingGeometry(swR3, outR3, 36), baseMat);
  q3OuterRing.rotation.x = -Math.PI / 2;
  q3OuterRing.position.y = 0.10;
  const q3SweetDisk = new THREE.Mesh(new THREE.CircleGeometry(swR3, 36), sweetMat);
  q3SweetDisk.rotation.x = -Math.PI / 2;
  q3SweetDisk.position.y = 0.115;
  const q3OuterEdge = new THREE.Mesh(new THREE.RingGeometry(Math.max(0.08, outR3 - 0.11), outR3, 40), borderMat);
  q3OuterEdge.rotation.x = -Math.PI / 2;
  q3OuterEdge.position.y = 0.135;
  const q3SweetEdge = new THREE.Mesh(new THREE.RingGeometry(Math.max(0.08, swR3 - 0.11), swR3, 40), sweetBorderMat);
  q3SweetEdge.rotation.x = -Math.PI / 2;
  q3SweetEdge.position.y = 0.145;
  const q3Charge = new THREE.Mesh(new THREE.CircleGeometry(outR3, 36), chargeMat);
  q3Charge.rotation.x = -Math.PI / 2;
  q3Charge.position.y = 0.125;
  q3Inner.add(q3OuterRing, q3SweetDisk, q3OuterEdge, q3SweetEdge, q3Charge);
  q3Grp.add(q3Inner);
  root.add(q3Grp);

  scene.add(root);
  const obj = {
    root, q1Grp, q2Grp, q3Grp,
    q1Charge, q1FillLen, xStart1,
    q2Charge, q3Charge,
    baseMat, sweetMat, borderMat, sweetBorderMat, chargeMat,
  };
  aatroxQTelegraphObjs[side] = obj;
  return obj;
}

function updateAatroxQTelegraph(side, c, iPos, wx, wz, now, fogHidden = false) {
  const rem = c ? (c.q_cast || 0) : 0;
  const active = Boolean(c && !c.dead && !fogHidden && c.key === "Aatrox" && rem > 0);
  if (!active) {
    if (aatroxQTelegraphObjs[side]) aatroxQTelegraphObjs[side].root.visible = false;
    return;
  }
  const obj = getOrCreateAatroxQTelegraph(side);
  const stage = c.q_cast_stage !== undefined ? c.q_cast_stage : 0;
  const facing = c.q_cast_facing !== undefined ? c.q_cast_facing : (c.facing || 0);
  const wYaw = worldDirToYaw(localFacingToWorldDir(iPos, facing));
  const prog = Math.max(0.05, Math.min(1.0, 1.0 - rem / AATROX_Q_CAST_TIME));
  const pulse = 0.5 + 0.5 * Math.sin(now * 0.022);

  obj.root.visible = true;
  obj.root.position.set(wx, 0, wz);
  obj.root.rotation.y = wYaw;
  obj.q1Grp.visible = stage === 0;
  obj.q2Grp.visible = stage === 1;
  obj.q3Grp.visible = stage === 2;

  obj.baseMat.opacity = 0.20 + 0.14 * prog;
  obj.sweetMat.opacity = 0.34 + 0.32 * prog + 0.08 * pulse;
  obj.sweetBorderMat.opacity = 0.78 + 0.22 * prog;
  obj.chargeMat.opacity = 0.22 + 0.34 * prog;

  if (stage === 0) {
    obj.q1Charge.scale.x = prog;
    obj.q1Charge.position.x = obj.xStart1 + obj.q1FillLen * prog * 0.5;
  } else if (stage === 1) {
    obj.q2Charge.scale.set(prog, prog, 1);
  } else {
    obj.q3Charge.scale.set(prog, prog, 1);
  }
}

// Authentic Aatrox Q1/Q2/Q3 3D Windup & Slam Motion for Built-in Champion Rig
function applyAatroxQMotion(ch, c, liftY, knockTilt) {
  if (!c || c.dead || c.key !== "Aatrox") return false;
  const castRem = c.q_cast || 0;
  const isWindup = castRem > 0;
  const isFollow = !isWindup && ch.skillTimer > 0 && (ch.lastSkill === "Q1" || ch.lastSkill === "Q2" || ch.lastSkill === "Q3");
  if (!isWindup && !isFollow) return false;

  const stage = isWindup
    ? (c.q_cast_stage !== undefined ? c.q_cast_stage : 0)
    : (ch.lastSkill === "Q3" ? 2 : (ch.lastSkill === "Q2" ? 1 : 0));

  let qLiftY = 0;
  let lungeX = 0;
  let bodyY = 0;
  let bodyZ = 0;
  let wY = 0;
  let wZ = 0;

  if (isWindup) {
    const p = Math.max(0, Math.min(1, 1.0 - castRem / AATROX_Q_CAST_TIME));
    const ease = 1.0 - Math.pow(1.0 - p, 2.2);
    if (stage === 0) {
      // Q1: Leap slightly and raise Darkin Blade high overhead
      qLiftY = 0.55 * Math.sin(p * Math.PI * 0.72);
      lungeX = -0.24 * ease;
      bodyZ = 0.20 * ease;
      wZ = lerp(0.35, 2.15, ease);
      wY = -0.25 * ease;
    } else if (stage === 1) {
      // Q2: Coil torso and blade far back to the side for wide cleave
      qLiftY = 0.35 * Math.sin(p * Math.PI * 0.72);
      lungeX = -0.18 * ease;
      bodyY = -0.78 * ease;
      bodyZ = 0.12 * ease;
      wY = lerp(-0.2, -1.65, ease);
      wZ = 0.42 * ease;
    } else {
      // Q3: High acrobatic leap with Darkin Blade raised vertically overhead
      qLiftY = 1.75 * Math.sin(p * Math.PI * 0.78);
      lungeX = lerp(-0.15, 0.25, ease);
      bodyZ = 0.28 * ease;
      wZ = lerp(0.5, 2.45, ease);
    }
  } else {
    const p = Math.max(0, Math.min(1, 1.0 - ch.skillTimer / 0.45));
    if (stage === 0) {
      if (p < 0.35) {
        const u = p / 0.35;
        qLiftY = lerp(0.42, 0.0, u);
        lungeX = lerp(-0.24, 0.48, u);
        bodyZ = lerp(0.20, -0.28, u);
        wZ = lerp(2.15, -1.45, u);
      } else {
        const u = (p - 0.35) / 0.65;
        lungeX = lerp(0.48, 0.0, u);
        bodyZ = lerp(-0.28, 0.0, u);
        wZ = lerp(-1.45, 0.0, u);
      }
    } else if (stage === 1) {
      if (p < 0.38) {
        const u = p / 0.38;
        qLiftY = lerp(0.28, 0.0, u);
        lungeX = lerp(-0.18, 0.38, u);
        bodyY = lerp(-0.78, 0.82, u);
        wY = lerp(-1.65, 1.55, u);
        wZ = lerp(0.42, -0.55, u);
      } else {
        const u = (p - 0.38) / 0.62;
        lungeX = lerp(0.38, 0.0, u);
        bodyY = lerp(0.82, 0.0, u);
        wY = lerp(1.55, 0.0, u);
        wZ = lerp(-0.55, 0.0, u);
      }
    } else {
      if (p < 0.32) {
        const u = p / 0.32;
        qLiftY = lerp(1.15, 0.0, u);
        lungeX = lerp(0.25, 0.62, u);
        bodyZ = lerp(0.28, -0.38, u);
        wZ = lerp(2.45, -1.60, u);
      } else {
        const u = (p - 0.32) / 0.68;
        lungeX = lerp(0.62, 0.0, u);
        bodyZ = lerp(-0.38, 0.0, u);
        wZ = lerp(-1.60, 0.0, u);
      }
    }
  }

  ch.builtinRig.position.set(lungeX, liftY + qLiftY, 0);
  ch.builtinRig.rotation.set(knockTilt, bodyY, bodyZ);
  ch.weaponPivot.rotation.set(0, wY, wZ);
  ch.offhandPivot.rotation.set(0, 0, 0);
  if (ch.customGroup) {
    ch.customGroup.position.y = ch.yOff + liftY + qLiftY;
  }
  return true;
}

// Authentic Aatrox W (Infernal Chains) 0.25s Cast & Chain-Throw Motion for Built-in Rig
function applyAatroxWMotion(ch, c, liftY, knockTilt) {
  if (!c || c.dead || c.key !== "Aatrox") return false;
  const castRem = c.w_cast || 0;
  if (castRem <= 0) return false;
  const p = Math.max(0, Math.min(1, 1.0 - castRem / AATROX_W_CAST_TIME));
  let lungeX = 0;
  let bodyY = 0;
  let bodyZ = 0;
  let offZ = 0;
  let offY = 0;
  if (p < 0.55) {
    // Windup: coil torso back and pull offhand up to hurl the chain
    const u = p / 0.55;
    lungeX = -0.18 * u;
    bodyY = 0.52 * u;
    bodyZ = 0.16 * u;
    offZ = 1.45 * u;
    offY = 0.45 * u;
  } else {
    // Slam / Throw forward
    const u = (p - 0.55) / 0.45;
    lungeX = lerp(-0.18, 0.34, u);
    bodyY = lerp(0.52, -0.45, u);
    bodyZ = lerp(0.16, -0.22, u);
    offZ = lerp(1.45, -1.25, u);
    offY = lerp(0.45, -0.35, u);
  }
  ch.builtinRig.position.set(lungeX, liftY, 0);
  ch.builtinRig.rotation.set(knockTilt, bodyY, bodyZ);
  ch.weaponPivot.rotation.set(0, -0.35, 0.25);
  ch.offhandPivot.rotation.set(0, offY, offZ);
  if (ch.customGroup) {
    ch.customGroup.position.y = ch.yOff + liftY;
  }
  return true;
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

// ---------------------------------------------------------------------------
// Camille Authentic 3D VFX (1:1 scale with sim/constants.py & champ_kits.py)
// ---------------------------------------------------------------------------
const CAMILLE_W_RANGE_NORM = 0.051;
const CAMILLE_W_INNER_NORM = 0.0255;
const CAMILLE_W_HALF_ANGLE = 0.61;
const CAMILLE_W_CAST_TIME = 1.10;
const CAMILLE_R_RADIUS_NORM = 0.0375;

const camilleWConeObjs = [null, null];
function getOrCreateCamilleWConeObj(side) {
  if (camilleWConeObjs[side]) return camilleWConeObjs[side];
  const root = new THREE.Group();
  const rInner = CAMILLE_W_INNER_NORM * CURVE_LEN;
  const rOuter = CAMILLE_W_RANGE_NORM * CURVE_LEN;
  const span = CAMILLE_W_HALF_ANGLE * 2.0;

  const innerMat = new THREE.MeshBasicMaterial({
    color: 0x334155,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.24,
    depthWrite: false,
  });
  const innerMesh = new THREE.Mesh(
    new THREE.RingGeometry(0.4, rInner, 20, 1, -CAMILLE_W_HALF_ANGLE, span),
    innerMat
  );
  innerMesh.rotation.x = -Math.PI / 2;
  innerMesh.position.y = 0.09;

  const outerMat = new THREE.MeshBasicMaterial({
    color: 0x38bdf8,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.36,
    depthWrite: false,
  });
  const outerMesh = new THREE.Mesh(
    new THREE.RingGeometry(rInner, rOuter, 24, 1, -CAMILLE_W_HALF_ANGLE, span),
    outerMat
  );
  outerMesh.rotation.x = -Math.PI / 2;
  outerMesh.position.y = 0.11;

  const fillMat = new THREE.MeshBasicMaterial({
    color: 0x7dd3fc,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.42,
    depthWrite: false,
  });
  const fillMesh = new THREE.Mesh(
    new THREE.RingGeometry(rInner, rOuter, 24, 1, -CAMILLE_W_HALF_ANGLE, span),
    fillMat
  );
  fillMesh.rotation.x = -Math.PI / 2;
  fillMesh.position.y = 0.13;

  const edgeMat = new THREE.MeshBasicMaterial({
    color: 0xe0f2fe,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.85,
    depthWrite: false,
  });
  const edgeArc = new THREE.Mesh(
    new THREE.RingGeometry(rOuter - 0.16, rOuter + 0.08, 24, 1, -CAMILLE_W_HALF_ANGLE, span),
    edgeMat
  );
  edgeArc.rotation.x = -Math.PI / 2;
  edgeArc.position.y = 0.15;

  root.add(innerMesh, outerMesh, fillMesh, edgeArc);
  root.visible = false;
  scene.add(root);
  const obj = { root, innerMat, outerMat, fillMesh, fillMat, edgeMat };
  camilleWConeObjs[side] = obj;
  return obj;
}

function updateCamilleWCone(side, c, iPos, wx, wz, now, hidden) {
  const wCast = c && c.key === "Camille" ? (c.w_cast || 0) : 0;
  if (!c || c.dead || hidden || wCast <= 0.01) {
    if (camilleWConeObjs[side]) camilleWConeObjs[side].root.visible = false;
    return;
  }
  const obj = getOrCreateCamilleWConeObj(side);
  const wDir = localFacingToWorldDir(iPos, c.w_cast_facing !== undefined ? c.w_cast_facing : (side === 0 ? 0 : Math.PI));
  const wYaw = worldDirToYaw(wDir);
  const prog = Math.max(0.05, Math.min(1.0, 1.0 - wCast / CAMILLE_W_CAST_TIME));
  obj.root.visible = true;
  obj.root.position.set(wx, 0, wz);
  obj.root.rotation.y = wYaw;
  obj.fillMesh.scale.setScalar(0.5 + 0.5 * prog);
  obj.outerMat.opacity = 0.24 + 0.26 * prog;
  obj.fillMat.opacity = 0.18 + 0.36 * prog;
  obj.edgeMat.opacity = 0.65 + 0.3 * Math.sin(now * 0.018);
}

function spawnCamilleWImpactVfx(wx, wz, worldYaw, isOuter) {
  const rInner = CAMILLE_W_INNER_NORM * CURVE_LEN;
  const rOuter = CAMILLE_W_RANGE_NORM * CURVE_LEN;
  const span = CAMILLE_W_HALF_ANGLE * 2.0;
  const grp = new THREE.Group();
  grp.position.set(wx, 0, wz);
  grp.rotation.y = worldYaw;

  const sweepGeo = new THREE.RingGeometry(rInner * 0.5, rOuter, 26, 1, -CAMILLE_W_HALF_ANGLE, span);
  const sweepMat = new THREE.MeshBasicMaterial({
    color: isOuter ? 0x38bdf8 : 0x94a3b8,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: isOuter ? 0.88 : 0.65,
    depthWrite: false,
  });
  const sweep = new THREE.Mesh(sweepGeo, sweepMat);
  sweep.rotation.x = -Math.PI / 2;
  sweep.position.y = 0.55;
  grp.add(sweep);
  scene.add(grp);
  vfxList.push({
    mesh: grp,
    age: 0,
    maxAge: 0.42,
    update: (dt, age, p) => {
      sweep.scale.setScalar(0.92 + p * 0.16);
      sweepMat.opacity = (isOuter ? 0.88 : 0.65) * (1.0 - p);
    },
    dispose: () => {
      sweepGeo.dispose();
      sweepMat.dispose();
    },
  });
}

function spawnCamilleE1HookVfx(x0, z0, x1, z1, hit) {
  const len = Math.hypot(x1 - x0, z1 - z0) || 0.1;
  const wireGeo = new THREE.CylinderGeometry(0.06, 0.06, len, 6);
  const wireMat = new THREE.MeshBasicMaterial({
    color: hit ? 0x38bdf8 : 0x94a3b8,
    transparent: true,
    opacity: hit ? 0.92 : 0.62,
  });
  const wire = new THREE.Mesh(wireGeo, wireMat);
  wire.position.set((x0 + x1) * 0.5, 1.05, (z0 + z1) * 0.5);
  wire.rotation.z = Math.PI / 2;
  wire.rotation.y = Math.atan2(-(z1 - z0), x1 - x0);
  scene.add(wire);
  vfxList.push({
    mesh: wire,
    age: 0,
    maxAge: hit ? 0.65 : 0.35,
    update: (dt, age, p) => {
      wireMat.opacity = (hit ? 0.92 : 0.62) * (1.0 - p);
    },
    dispose: () => {
      wireGeo.dispose();
      wireMat.dispose();
    },
  });
  if (hit) {
    spawnRingVfx(x1, z1, 0x38bdf8, 2.6, 0.55);
  }
}

function spawnCamilleE2DiveVfx(x0, z0, x1, z1, hit) {
  spawnDashAfterimage(x0, z0, x1, z1, hit ? 0x38bdf8 : 0x94a3b8);
  if (hit) {
    spawnRingVfx(x1, z1, 0x7dd3fc, 4.4, 0.65);
    spawnRingVfx(x1, z1, 0xfef08a, 2.5, 0.50);
  }
}

const camilleRZoneObjs = [null, null];
function getOrCreateCamilleRZoneObj(side) {
  if (camilleRZoneObjs[side]) return camilleRZoneObjs[side];
  const root = new THREE.Group();
  const rW = CAMILLE_R_RADIUS_NORM * CURVE_LEN;
  const wallMats = [];
  const pillarMat = new THREE.MeshBasicMaterial({
    color: 0x38bdf8,
    transparent: true,
    opacity: 0.9,
  });
  const pillarGeo = new THREE.CylinderGeometry(0.14, 0.20, 3.0, 6);
  const wallGeo = new THREE.PlaneGeometry(rW, 2.1);

  for (let i = 0; i < 6; i++) {
    const a0 = (i * Math.PI) / 3;
    const a1 = ((i + 1) * Math.PI) / 3;
    const vx0 = Math.cos(a0) * rW;
    const vz0 = Math.sin(a0) * rW;
    const vx1 = Math.cos(a1) * rW;
    const vz1 = Math.sin(a1) * rW;

    const pillar = new THREE.Mesh(pillarGeo, pillarMat);
    pillar.position.set(vx0, 1.5, vz0);
    root.add(pillar);

    const wMat = new THREE.MeshBasicMaterial({
      color: 0x0ea5e9,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.26,
      depthWrite: false,
    });
    const wall = new THREE.Mesh(wallGeo, wMat);
    wall.position.set((vx0 + vx1) * 0.5, 1.05, (vz0 + vz1) * 0.5);
    wall.rotation.y = Math.atan2(-(vz1 - vz0), vx1 - vx0);
    root.add(wall);
    wallMats.push(wMat);
  }

  const floorRingMat = new THREE.MeshBasicMaterial({
    color: 0x7dd3fc,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.78,
    depthWrite: false,
  });
  const floorRing = new THREE.Mesh(new THREE.RingGeometry(rW - 0.22, rW + 0.16, 6), floorRingMat);
  floorRing.rotation.x = -Math.PI / 2;
  floorRing.position.y = 0.14;
  root.add(floorRing);

  root.visible = false;
  scene.add(root);
  const obj = { root, wallMats, pillarMat, floorRingMat };
  camilleRZoneObjs[side] = obj;
  return obj;
}

function updateCamilleRZone(side, c, now) {
  const rZone = c && c.key === "Camille" ? (c.r_zone || 0) : 0;
  if (!c || c.dead || rZone <= 0.01 || c.r_zone_pos === undefined) {
    if (camilleRZoneObjs[side]) camilleRZoneObjs[side].root.visible = false;
    return;
  }
  const obj = getOrCreateCamilleRZoneObj(side);
  const centerW = laneToWorld(c.r_zone_pos, c.r_zone_lat || 0.0);
  obj.root.visible = true;
  obj.root.position.set(centerW.x, 0, centerW.z);
  const pulse = 0.5 + 0.5 * Math.sin(now * 0.009);
  obj.wallMats.forEach((m) => { m.opacity = 0.18 + 0.14 * pulse; });
  obj.floorRingMat.opacity = 0.62 + 0.28 * pulse;
}

// ---------------------------------------------------------------------------
// Darius Authentic 3D VFX (1:1 scale with sim/constants.py & champ_kits.py)
// ---------------------------------------------------------------------------
const DARIUS_Q_OUTER_NORM = 0.0385;
const DARIUS_Q_INNER_NORM = 0.0200;
const DARIUS_Q_CAST_TIME = 0.75;
const DARIUS_E_RANGE_NORM = 0.0445;
const DARIUS_E_HALF_ANGLE = 0.44;

const dariusQRingObjs = [null, null];
function getOrCreateDariusQRingObj(side) {
  if (dariusQRingObjs[side]) return dariusQRingObjs[side];
  const root = new THREE.Group();
  const rInner = DARIUS_Q_INNER_NORM * CURVE_LEN;
  const rOuter = DARIUS_Q_OUTER_NORM * CURVE_LEN;

  const innerMat = new THREE.MeshBasicMaterial({
    color: 0x450a0a,
    transparent: true,
    opacity: 0.14,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const innerDisc = new THREE.Mesh(new THREE.CircleGeometry(rInner, 32), innerMat);
  innerDisc.rotation.x = -Math.PI / 2;
  innerDisc.position.y = 0.09;
  root.add(innerDisc);

  const outerMat = new THREE.MeshBasicMaterial({
    color: 0xdc2626,
    transparent: true,
    opacity: 0.30,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const outerRing = new THREE.Mesh(new THREE.RingGeometry(rInner, rOuter, 40), outerMat);
  outerRing.rotation.x = -Math.PI / 2;
  outerRing.position.y = 0.11;
  root.add(outerRing);

  const sweepMat = new THREE.MeshBasicMaterial({
    color: 0xf87171,
    transparent: true,
    opacity: 0.55,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const sweepRing = new THREE.Mesh(new THREE.RingGeometry(rInner, rOuter, 40), sweepMat);
  sweepRing.rotation.x = -Math.PI / 2;
  sweepRing.position.y = 0.13;
  root.add(sweepRing);

  const rimMat = new THREE.MeshBasicMaterial({
    color: 0xfef2f2,
    transparent: true,
    opacity: 0.85,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const rim = new THREE.Mesh(new THREE.RingGeometry(rOuter - 0.14, rOuter + 0.08, 40), rimMat);
  rim.rotation.x = -Math.PI / 2;
  rim.position.y = 0.14;
  root.add(rim);

  root.visible = false;
  scene.add(root);
  const obj = { root, outerMat, sweepRing, sweepMat, rimMat };
  dariusQRingObjs[side] = obj;
  return obj;
}

function updateDariusQWindup(side, c, wx, wz, now, hidden) {
  const qCast = c && c.key === "Darius" ? (c.darius_q_cast || 0) : 0;
  if (!c || c.dead || hidden || qCast <= 0.01) {
    if (dariusQRingObjs[side]) dariusQRingObjs[side].root.visible = false;
    return;
  }
  const obj = getOrCreateDariusQRingObj(side);
  obj.root.visible = true;
  obj.root.position.set(wx, 0, wz);
  const prog = Math.max(0.05, Math.min(1.0, 1.0 - qCast / DARIUS_Q_CAST_TIME));
  obj.sweepRing.scale.set(0.55 + 0.45 * prog, 0.55 + 0.45 * prog, 1);
  obj.outerMat.opacity = 0.24 + 0.26 * prog;
  obj.sweepMat.opacity = 0.35 + 0.45 * prog;
  obj.rimMat.opacity = 0.72 + 0.25 * Math.sin(now * 0.018);
}

function spawnDariusQImpactVfx(wx, wz, isOuter) {
  const rInner = DARIUS_Q_INNER_NORM * CURVE_LEN;
  const rOuter = DARIUS_Q_OUTER_NORM * CURVE_LEN;
  const mat = new THREE.MeshBasicMaterial({
    color: isOuter ? 0xef4444 : 0x991b1b,
    transparent: true,
    opacity: isOuter ? 0.88 : 0.48,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const mesh = new THREE.Mesh(new THREE.RingGeometry(rInner * 0.85, rOuter, 40), mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.position.set(wx, 0.22, wz);
  scene.add(mesh);
  activeVfx.push({
    mesh,
    age: 0,
    dur: 0.34,
    update(dt, p) {
      this.mesh.rotation.z += dt * 7.5;
      this.mesh.material.opacity = (isOuter ? 0.88 : 0.48) * (1 - p);
    },
  });
}

function spawnDariusEPullVfx(wx, wz, worldYaw, hit) {
  const rW = DARIUS_E_RANGE_NORM * CURVE_LEN;
  const span = DARIUS_E_HALF_ANGLE * 2.0;
  const mat = new THREE.MeshBasicMaterial({
    color: hit ? 0xf87171 : 0x94a3b8,
    transparent: true,
    opacity: hit ? 0.78 : 0.42,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const mesh = new THREE.Mesh(new THREE.RingGeometry(0.5, rW, 20, 1, -DARIUS_E_HALF_ANGLE, span), mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.rotation.z = worldYaw;
  mesh.position.set(wx, 0.20, wz);
  scene.add(mesh);
  activeVfx.push({
    mesh,
    age: 0,
    dur: 0.32,
    update(dt, p) {
      const s = Math.max(0.25, 1.0 - p * 0.65);
      this.mesh.scale.set(s, s, 1);
      this.mesh.material.opacity = (hit ? 0.78 : 0.42) * (1 - p);
    },
  });
}

function spawnDariusRDunkVfx(tx, tz, executed) {
  spawnShockwave(tx, tz, executed ? 0xef4444 : 0xdc2626, executed ? 4.8 : 3.2, 0.45);
  const beamMat = new THREE.MeshBasicMaterial({
    color: executed ? 0xfca5a5 : 0xdc2626,
    transparent: true,
    opacity: 0.90,
    depthWrite: false,
  });
  const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.35, 1.15, 7.2, 16, 1, true), beamMat);
  beam.position.set(tx, 3.6, tz);
  scene.add(beam);
  activeVfx.push({
    mesh: beam,
    age: 0,
    dur: 0.42,
    update(dt, p) {
      this.mesh.scale.set(1 + p * 0.6, 1 - p * 0.25, 1 + p * 0.6);
      this.mesh.material.opacity = 0.90 * (1 - p);
    },
  });
}

// ---------------------------------------------------------------------------
// Fiora Authentic 3D VFX (Vitals, W Riposte Parry & Thrust, R Victory Zone)
// ---------------------------------------------------------------------------
const FIORA_W_RANGE_NORM = 0.0625;
const FIORA_R_HEAL_RADIUS_NORM = 0.0460;

const fioraVfxObjs = [null, null];
function getOrCreateFioraVfxObj(side) {
  if (fioraVfxObjs[side]) return fioraVfxObjs[side];
  const vitalGroup = new THREE.Group();
  const vitalArcs = [];
  for (let d = 0; d < 4; d++) {
    const mat = new THREE.MeshBasicMaterial({
      color: 0xfbbf24,
      transparent: true,
      opacity: 0.85,
      side: THREE.DoubleSide,
      depthWrite: false,
    });
    const arc = new THREE.Mesh(new THREE.RingGeometry(1.55, 2.05, 16, 1, -0.68, 1.36), mat);
    arc.rotation.x = -Math.PI / 2;
    arc.position.y = 0.16;
    arc.visible = false;
    vitalGroup.add(arc);
    vitalArcs.push({ mesh: arc, mat });
  }
  vitalGroup.visible = false;
  scene.add(vitalGroup);

  const parryMat = new THREE.MeshBasicMaterial({
    color: 0xfef08a,
    transparent: true,
    opacity: 0.62,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const parryMesh = new THREE.Mesh(new THREE.RingGeometry(1.15, 1.75, 28), parryMat);
  parryMesh.rotation.x = -Math.PI / 2;
  parryMesh.position.y = 0.22;
  parryMesh.visible = false;
  scene.add(parryMesh);

  const zoneR = FIORA_R_HEAL_RADIUS_NORM * CURVE_LEN;
  const zoneMat = new THREE.MeshBasicMaterial({
    color: 0x34d399,
    transparent: true,
    opacity: 0.28,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const zoneMesh = new THREE.Mesh(new THREE.CircleGeometry(zoneR, 36), zoneMat);
  zoneMesh.rotation.x = -Math.PI / 2;
  zoneMesh.position.y = 0.10;
  zoneMesh.visible = false;
  scene.add(zoneMesh);

  const obj = { vitalGroup, vitalArcs, parryMesh, parryMat, zoneMesh, zoneMat };
  fioraVfxObjs[side] = obj;
  return obj;
}

function updateFioraVisuals(side, c, opp, wx, wz, owx, owz, now, hidden) {
  const isFiora = c && c.key === "Fiora";
  if (!isFiora) {
    if (fioraVfxObjs[side]) {
      fioraVfxObjs[side].vitalGroup.visible = false;
      fioraVfxObjs[side].parryMesh.visible = false;
      fioraVfxObjs[side].zoneMesh.visible = false;
    }
    return;
  }
  const obj = getOrCreateFioraVfxObj(side);
  const pulse = 0.5 + 0.5 * Math.sin(now * 0.012);

  // Vitals on enemy champion
  const rMask = opp && typeof opp.fiora_r_vitals === "number" ? opp.fiora_r_vitals : 0;
  const pDir = opp && typeof opp.fiora_vital_dir === "number" ? opp.fiora_vital_dir : -1;
  const pArmed = opp ? opp.fiora_vital_armed !== false : true;
  if (!opp || opp.dead || (rMask <= 0 && pDir < 0)) {
    obj.vitalGroup.visible = false;
  } else {
    obj.vitalGroup.visible = true;
    obj.vitalGroup.position.set(owx, 0, owz);
    for (let d = 0; d < 4; d++) {
      const active = rMask > 0 ? Boolean(rMask & (1 << d)) : (d === pDir);
      obj.vitalArcs[d].mesh.visible = active;
      if (active) {
        const laneAng = [0, Math.PI * 0.5, Math.PI, -Math.PI * 0.5][d];
        const wYaw = simFacingToWorldYaw(opp.pos || 0.5, laneAng);
        obj.vitalArcs[d].mesh.rotation.z = wYaw;
        obj.vitalArcs[d].mat.color.setHex(rMask > 0 ? 0xf43f5e : (pArmed ? 0xfbbf24 : 0x94a3b8));
        obj.vitalArcs[d].mat.opacity = (rMask > 0 ? 0.78 : (pArmed ? 0.72 : 0.32)) + 0.18 * pulse;
      }
    }
  }

  // W Riposte Parry Stance
  if (!hidden && !c.dead && (c.fiora_w_parry || 0) > 0) {
    obj.parryMesh.visible = true;
    obj.parryMesh.position.set(wx, 0.22, wz);
    obj.parryMat.opacity = 0.55 + 0.30 * pulse;
  } else {
    obj.parryMesh.visible = false;
  }

  // R Victory Heal Zone
  if ((c.fiora_r_heal_zone || 0) > 0) {
    const zp = laneToWorld(c.fiora_r_heal_pos || c.pos, c.fiora_r_heal_lat || 0);
    obj.zoneMesh.visible = true;
    obj.zoneMesh.position.set(zp.x, 0.10, zp.z);
    obj.zoneMat.opacity = 0.22 + 0.12 * pulse;
  } else {
    obj.zoneMesh.visible = false;
  }
}

function spawnFioraWThrustVfx(wx, wz, worldYaw, hit, stunned) {
  const len = FIORA_W_RANGE_NORM * CURVE_LEN;
  const mat = new THREE.MeshBasicMaterial({
    color: stunned ? 0xfef08a : (hit ? 0xf472b6 : 0xe2e8f0),
    transparent: true,
    opacity: 0.90,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(len, stunned ? 1.55 : 1.05), mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.rotation.z = worldYaw;
  mesh.position.set(wx + Math.cos(worldYaw) * (len * 0.5), 0.32, wz - Math.sin(worldYaw) * (len * 0.5));
  scene.add(mesh);
  activeVfx.push({
    mesh,
    age: 0,
    dur: 0.34,
    update(dt, p) {
      this.mesh.material.opacity = 0.90 * (1 - p);
    },
  });
}

function spawnFioraVitalProcVfx(tx, tz, isR) {
  spawnShockwave(tx, tz, isR ? 0xf43f5e : 0xfbbf24, isR ? 4.2 : 3.0, 0.36);
}

// =========================================================================
// Sett Authentic 3D VFX (W Haymaker Cone + Gold True-Damage Strip, E, R)
// =========================================================================
const SETT_W_RANGE_NORM = 0.0620;
const SETT_W_HALF_W_NORM = 0.0260;
const SETT_W_TRUE_HALF_W_NORM = 0.0100;
const SETT_E_RANGE_NORM = 0.0390;

const settVfxObjs = [null, null];
function getOrCreateSettVfxObj(side) {
  if (settVfxObjs[side]) return settVfxObjs[side];
  const group = new THREE.Group();
  const len = SETT_W_RANGE_NORM * CURVE_LEN;
  const outerW = SETT_W_HALF_W_NORM * 2 * CURVE_LEN;
  const trueW = SETT_W_TRUE_HALF_W_NORM * 2 * CURVE_LEN;

  const outerMat = new THREE.MeshBasicMaterial({
    color: 0xf97316,
    transparent: true,
    opacity: 0.28,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const outerMesh = new THREE.Mesh(new THREE.PlaneGeometry(len, outerW), outerMat);
  outerMesh.rotation.x = -Math.PI / 2;
  outerMesh.position.set(len * 0.5, 0.14, 0);

  const centerMat = new THREE.MeshBasicMaterial({
    color: 0xfef08a,
    transparent: true,
    opacity: 0.62,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const centerMesh = new THREE.Mesh(new THREE.PlaneGeometry(len, trueW), centerMat);
  centerMesh.rotation.x = -Math.PI / 2;
  centerMesh.position.set(len * 0.5, 0.18, 0);

  group.add(outerMesh, centerMesh);
  group.visible = false;
  scene.add(group);

  const gritRingMat = new THREE.MeshBasicMaterial({
    color: 0xfbbf24,
    transparent: true,
    opacity: 0.0,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const gritRing = new THREE.Mesh(new THREE.RingGeometry(1.35, 1.75, 32), gritRingMat);
  gritRing.rotation.x = -Math.PI / 2;
  gritRing.position.y = 0.11;
  gritRing.visible = false;
  scene.add(gritRing);

  const obj = { group, outerMat, centerMat, gritRing, gritRingMat };
  settVfxObjs[side] = obj;
  return obj;
}

function updateSettVisuals(side, c, wx, wz, now, hidden) {
  const isSett = c && c.key === "Sett";
  if (!isSett) {
    if (settVfxObjs[side]) {
      settVfxObjs[side].group.visible = false;
      settVfxObjs[side].gritRing.visible = false;
    }
    return;
  }
  const obj = getOrCreateSettVfxObj(side);
  const pulse = 0.5 + 0.5 * Math.sin(now * 0.015);

  if (!hidden && !c.dead && (c.sett_w_cast || 0) > 0) {
    const wYaw = simFacingToWorldYaw(c.pos || 0.5, c.sett_w_facing || c.facing || 0);
    obj.group.visible = true;
    obj.group.position.set(wx, 0, wz);
    obj.group.rotation.y = wYaw;
    obj.outerMat.opacity = 0.24 + 0.14 * pulse;
    obj.centerMat.opacity = 0.55 + 0.30 * pulse;
  } else {
    obj.group.visible = false;
  }

  const gritPct = (c.sett_max_grit || 0) > 0 ? Math.min(1, (c.sett_grit || 0) / c.sett_max_grit) : 0;
  if (!hidden && !c.dead && gritPct > 0.08) {
    obj.gritRing.visible = true;
    obj.gritRing.position.set(wx, 0.11, wz);
    obj.gritRingMat.color.setHex(gritPct >= 0.75 ? 0xfef08a : 0xf59e0b);
    obj.gritRingMat.opacity = 0.25 + 0.50 * gritPct;
  } else {
    obj.gritRing.visible = false;
  }
}

function spawnSettWBlastVfx(wx, wz, worldYaw, centerTrue) {
  const len = SETT_W_RANGE_NORM * CURVE_LEN;
  const w = (centerTrue ? SETT_W_TRUE_HALF_W_NORM : SETT_W_HALF_W_NORM) * 2 * CURVE_LEN;
  const mat = new THREE.MeshBasicMaterial({
    color: centerTrue ? 0xfef08a : 0xf97316,
    transparent: true,
    opacity: 0.92,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(len, w), mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.rotation.z = worldYaw;
  mesh.position.set(wx + Math.cos(worldYaw) * (len * 0.5), 0.34, wz - Math.sin(worldYaw) * (len * 0.5));
  scene.add(mesh);
  activeVfx.push({
    mesh,
    age: 0,
    dur: 0.38,
    update(dt, p) {
      this.mesh.material.opacity = 0.92 * (1 - p);
    },
  });
}

function spawnSettEFacebreakerVfx(wx, wz, worldYaw, stunned) {
  const span = SETT_E_RANGE_NORM * 2 * CURVE_LEN;
  const mat = new THREE.MeshBasicMaterial({
    color: stunned ? 0xfef08a : 0xf59e0b,
    transparent: true,
    opacity: 0.82,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(span, 2.2), mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.rotation.z = worldYaw;
  mesh.position.set(wx, 0.28, wz);
  scene.add(mesh);
  activeVfx.push({
    mesh,
    age: 0,
    dur: 0.30,
    update(dt, p) {
      this.mesh.scale.x = Math.max(0.18, 1.0 - 0.78 * p);
      this.mesh.material.opacity = 0.82 * (1 - p);
    },
  });
  if (stunned) spawnShockwave(wx, wz, 0xfef08a, 4.2, 0.36);
}

function spawnSettRSlamVfx(tx, tz) {
  spawnShockwave(tx, tz, 0xf97316, 6.2, 0.55);
  spawnShockwave(tx, tz, 0xfef08a, 3.6, 0.40);
}

// =========================================================================
// Mordekaiser Authentic 3D VFX (P Darkness Rise, Q Mace, E Grasp, R Realm)
// =========================================================================
const MORDE_P_RADIUS_NORM = 0.0360;
const MORDE_Q_RANGE_NORM = 0.0625;
const MORDE_Q_HALF_W_NORM = 0.0170;
const MORDE_E_RANGE_NORM = 0.0720;
const MORDE_R_RADIUS_NORM = 0.0850;

const mordeVfxObjs = [null, null];
function getOrCreateMordeVfxObj(side) {
  if (mordeVfxObjs[side]) return mordeVfxObjs[side];
  const pR = MORDE_P_RADIUS_NORM * CURVE_LEN;
  const pMat = new THREE.MeshBasicMaterial({
    color: 0x14b8a6,
    transparent: true,
    opacity: 0.34,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const pRing = new THREE.Mesh(new THREE.RingGeometry(pR * 0.72, pR, 40), pMat);
  pRing.rotation.x = -Math.PI / 2;
  pRing.position.y = 0.12;
  pRing.visible = false;
  scene.add(pRing);

  const qLen = MORDE_Q_RANGE_NORM * CURVE_LEN;
  const qW = MORDE_Q_HALF_W_NORM * 2 * CURVE_LEN;
  const qMat = new THREE.MeshBasicMaterial({
    color: 0x2dd4bf,
    transparent: true,
    opacity: 0.40,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const qGroup = new THREE.Group();
  const qMesh = new THREE.Mesh(new THREE.PlaneGeometry(qLen, qW), qMat);
  qMesh.rotation.x = -Math.PI / 2;
  qMesh.position.set(qLen * 0.5, 0.16, 0);
  qGroup.add(qMesh);
  qGroup.visible = false;
  scene.add(qGroup);

  const eLen = MORDE_E_RANGE_NORM * CURVE_LEN;
  const eMat = new THREE.MeshBasicMaterial({
    color: 0x0d9488,
    transparent: true,
    opacity: 0.42,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const eGroup = new THREE.Group();
  const eMesh = new THREE.Mesh(new THREE.PlaneGeometry(eLen, 2.2), eMat);
  eMesh.rotation.x = -Math.PI / 2;
  eMesh.position.set(eLen * 0.5, 0.14, 0);
  eGroup.add(eMesh);
  eGroup.visible = false;
  scene.add(eGroup);

  const rR = MORDE_R_RADIUS_NORM * CURVE_LEN;
  const rMat = new THREE.MeshBasicMaterial({
    color: 0x0f766e,
    transparent: true,
    opacity: 0.58,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const rRing = new THREE.Mesh(new THREE.RingGeometry(rR - 0.65, rR, 56), rMat);
  rRing.rotation.x = -Math.PI / 2;
  rRing.position.y = 0.20;
  rRing.visible = false;
  scene.add(rRing);

  const obj = { pRing, pMat, qGroup, qMat, eGroup, eMat, rRing, rMat };
  mordeVfxObjs[side] = obj;
  return obj;
}

function updateMordeVisuals(side, c, wx, wz, now, hidden) {
  const isMorde = c && c.key === "Mordekaiser";
  if (!isMorde) {
    if (mordeVfxObjs[side]) {
      mordeVfxObjs[side].pRing.visible = false;
      mordeVfxObjs[side].qGroup.visible = false;
      mordeVfxObjs[side].eGroup.visible = false;
      mordeVfxObjs[side].rRing.visible = false;
    }
    return;
  }
  const obj = getOrCreateMordeVfxObj(side);
  const pulse = 0.5 + 0.5 * Math.sin(now * 0.014);

  if (!hidden && !c.dead && (c.morde_p_active || 0) > 0) {
    obj.pRing.visible = true;
    obj.pRing.position.set(wx, 0.12, wz);
    obj.pRing.rotation.z = now * 0.003;
    obj.pMat.opacity = 0.26 + 0.16 * pulse;
  } else {
    obj.pRing.visible = false;
  }

  if (!hidden && !c.dead && (c.morde_q_cast || 0) > 0) {
    const wYaw = simFacingToWorldYaw(c.pos || 0.5, c.morde_q_facing || c.facing || 0);
    obj.qGroup.visible = true;
    obj.qGroup.position.set(wx, 0, wz);
    obj.qGroup.rotation.y = wYaw;
    obj.qMat.opacity = 0.34 + 0.24 * pulse;
  } else {
    obj.qGroup.visible = false;
  }

  if (!hidden && !c.dead && (c.morde_e_cast || 0) > 0) {
    const wYaw = simFacingToWorldYaw(c.pos || 0.5, c.morde_e_facing || c.facing || 0);
    obj.eGroup.visible = true;
    obj.eGroup.position.set(wx, 0, wz);
    obj.eGroup.rotation.y = wYaw;
    obj.eMat.opacity = 0.36 + 0.22 * pulse;
  } else {
    obj.eGroup.visible = false;
  }

  if ((c.morde_r_rem || 0) > 0) {
    const rp = laneToWorld(c.morde_r_cx || c.pos, c.morde_r_clat || 0);
    obj.rRing.visible = true;
    obj.rRing.position.set(rp.x, 0.20, rp.z);
    obj.rMat.opacity = 0.45 + 0.22 * pulse;
  } else {
    obj.rRing.visible = false;
  }
}

function spawnMordeQSlamVfx(wx, wz, worldYaw, isolated) {
  const len = MORDE_Q_RANGE_NORM * CURVE_LEN;
  const mat = new THREE.MeshBasicMaterial({
    color: isolated ? 0x5eead4 : 0x14b8a6,
    transparent: true,
    opacity: 0.92,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(len, isolated ? 2.5 : 1.9), mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.rotation.z = worldYaw;
  mesh.position.set(wx + Math.cos(worldYaw) * (len * 0.5), 0.32, wz - Math.sin(worldYaw) * (len * 0.5));
  scene.add(mesh);
  activeVfx.push({
    mesh,
    age: 0,
    dur: 0.36,
    update(dt, p) {
      this.mesh.material.opacity = 0.92 * (1 - p);
    },
  });
  if (isolated) {
    spawnShockwave(wx + Math.cos(worldYaw) * (len * 0.7), wz - Math.sin(worldYaw) * (len * 0.7), 0x5eead4, 4.2, 0.38);
  }
}

function spawnMordeEGraspVfx(wx, wz, worldYaw) {
  const len = MORDE_E_RANGE_NORM * CURVE_LEN;
  const mat = new THREE.MeshBasicMaterial({
    color: 0x2dd4bf,
    transparent: true,
    opacity: 0.84,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const mesh = new THREE.Mesh(new THREE.PlaneGeometry(len, 2.3), mat);
  mesh.rotation.x = -Math.PI / 2;
  mesh.rotation.z = worldYaw;
  mesh.position.set(wx + Math.cos(worldYaw) * (len * 0.5), 0.28, wz - Math.sin(worldYaw) * (len * 0.5));
  scene.add(mesh);
  activeVfx.push({
    mesh,
    age: 0,
    dur: 0.32,
    update(dt, p) {
      this.mesh.material.opacity = 0.84 * (1 - p);
    },
  });
}

function spawnMordeRRealmVfx(cx, cz) {
  spawnShockwave(cx, cz, 0x0f766e, 8.0, 0.65);
  spawnShockwave(cx, cz, 0x5eead4, 4.6, 0.45);
}
