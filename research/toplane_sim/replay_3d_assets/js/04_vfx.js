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
