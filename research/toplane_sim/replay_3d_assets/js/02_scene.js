// Three.js Scene Setup
const canvas = document.getElementById("viewport");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.setSize(window.innerWidth, window.innerHeight);
renderer.shadowMap.enabled = true;
renderer.shadowMap.type = THREE.PCFSoftShadowMap;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.12;

const scene = new THREE.Scene();
scene.background = new THREE.Color(0x09131c);
scene.fog = new THREE.FogExp2(0x09131c, 0.0048);

const centerWorld = laneToWorld(0.50, 0.0);
const camera = new THREE.PerspectiveCamera(44, window.innerWidth / window.innerHeight, 0.5, 320);
camera.position.set(centerWorld.x + 8, 30, centerWorld.z + 30);

const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true;
controls.dampingFactor = 0.08;
controls.maxPolarAngle = Math.PI * 0.44;
controls.minPolarAngle = 0.25;
controls.minDistance = 10;
controls.maxDistance = 115;
controls.target.copy(centerWorld);
controls.mouseButtons = {
  LEFT: THREE.MOUSE.PAN,
  MIDDLE: THREE.MOUSE.DOLLY,
  RIGHT: THREE.MOUSE.ROTATE,
};

// Lights
const hemiLight = new THREE.HemisphereLight(0xa3c9f5, 0x1b2b1d, 1.08);
scene.add(hemiLight);
const dirLight = new THREE.DirectionalLight(0xfff1d6, 1.65);
dirLight.position.set(-20, 52, 28);
dirLight.castShadow = true;
dirLight.shadow.mapSize.set(2048, 2048);
dirLight.shadow.camera.left = -75;
dirLight.shadow.camera.right = 75;
dirLight.shadow.camera.top = 75;
dirLight.shadow.camera.bottom = -75;
dirLight.shadow.camera.near = 2;
dirLight.shadow.camera.far = 150;
scene.add(dirLight);

// Procedural Summoner's Rift Road & Grass Textures
function makeLaneTexture() {
  const c = document.createElement("canvas");
  c.width = 512; c.height = 256;
  const g = c.getContext("2d");
  g.fillStyle = "#343e35";
  g.fillRect(0, 0, 512, 256);
  for (let i = 0; i < 650; i++) {
    const x = Math.random() * 512;
    const y = Math.random() * 256;
    const r = 4 + Math.random() * 14;
    g.fillStyle = Math.random() > 0.5 ? "rgba(78, 92, 74, 0.18)" : "rgba(24, 31, 27, 0.22)";
    g.beginPath(); g.arc(x, y, r, 0, Math.PI * 2); g.fill();
  }
  g.fillStyle = "rgba(176, 155, 102, 0.26)";
  g.fillRect(0, 8, 512, 7);
  g.fillRect(0, 241, 512, 7);
  const tex = new THREE.CanvasTexture(c);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  return tex;
}

// Summoner's Rift Base Ground
const ground = new THREE.Mesh(
  new THREE.PlaneGeometry(156, 156),
  new THREE.MeshStandardMaterial({ color: 0x16271d, roughness: 0.96 })
);
ground.rotation.x = -Math.PI / 2;
ground.position.y = -0.05;
ground.receiveShadow = true;
scene.add(ground);

// Curved Top-Lane Road Ribbon Geometry along L-shaped spline
function buildRibbonGeometry(uStart, uEnd, l0, l1, steps, yHeight = 0.01) {
  const positions = [];
  const uvs = [];
  const indices = [];
  for (let i = 0; i <= steps; i++) {
    const f = i / steps;
    const u = lerp(uStart, uEnd, f);
    const pA = laneToWorld(u, l0);
    const pB = laneToWorld(u, l1);
    positions.push(pA.x, yHeight, pA.z, pB.x, yHeight, pB.z);
    uvs.push(f * 16.0, 0.0, f * 16.0, 1.0);
    if (i < steps) {
      const base = i * 2;
      indices.push(base, base + 1, base + 2, base + 1, base + 3, base + 2);
    }
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
  geo.setAttribute("uv", new THREE.Float32BufferAttribute(uvs, 2));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  return geo;
}

const roadMesh = new THREE.Mesh(
  buildRibbonGeometry(0.01, 0.99, -1.06, 1.06, 160, 0.0),
  new THREE.MeshStandardMaterial({ map: makeLaneTexture(), roughness: 0.88, metalness: 0.04, side: THREE.DoubleSide })
);
roadMesh.receiveShadow = true;
scene.add(roadMesh);

// Summoner's Rift Diagonal River (from top inner bend southeast toward Baron Pit & mid)
const [rivStartX, rivStartZ] = srToXZ(2800, 12100);
const [rivEndX, rivEndZ] = srToXZ(8200, 6800);
const riverLen = Math.hypot(rivEndX - rivStartX, rivEndZ - rivStartZ);
const riverMesh = new THREE.Mesh(
  new THREE.PlaneGeometry(riverLen, 10.5),
  new THREE.MeshStandardMaterial({
    color: 0x104c66,
    roughness: 0.18,
    metalness: 0.35,
    transparent: true,
    opacity: 0.86,
  })
);
riverMesh.rotation.x = -Math.PI / 2;
riverMesh.rotation.z = -Math.atan2(rivEndZ - rivStartZ, rivEndX - rivStartX);
riverMesh.position.set((rivStartX + rivEndX) * 0.5, -0.02, (rivStartZ + rivEndZ) * 0.5);
scene.add(riverMesh);

// Iconic Top-Lane Alcove (outside the NW corner bend behind middle bush)
const alcoveCenter = laneToWorld(0.50, -1.48);
const alcovePad = new THREE.Mesh(
  new THREE.CylinderGeometry(5.6, 6.0, 0.16, 20),
  new THREE.MeshStandardMaterial({ color: 0x2d3730, roughness: 0.92 })
);
alcovePad.position.set(alcoveCenter.x, 0.02, alcoveCenter.z);
alcovePad.receiveShadow = true;
scene.add(alcovePad);

// Outer West & North Rift Cliffs + Inner Jungle Rock Walls & Trees
const cliffMat = new THREE.MeshStandardMaterial({ color: 0x252d36, roughness: 0.92, flatShading: true });
const treeLeafMat = new THREE.MeshStandardMaterial({ color: 0x1e4a2b, roughness: 0.85, flatShading: true });
const curveSamples = Array.from({ length: 141 }, (_, i) => topCurve.getPointAt(i / 140));
function distToLaneCenter(x, z) {
  let minD2 = Infinity;
  for (let i = 0; i < curveSamples.length; i++) {
    const dx = x - curveSamples[i].x;
    const dz = z - curveSamples[i].z;
    const d2 = dx * dx + dz * dz;
    if (d2 < minD2) minD2 = d2;
  }
  return Math.sqrt(minD2);
}
function addCliffRock(x, z, r = 2.6, h = 2.5) {
  if (distToLaneCenter(x, z) < LANE_HALF_WIDTH + r * 1.2 + 1.8) return;
  const rock = new THREE.Mesh(new THREE.DodecahedronGeometry(r, 0), cliffMat);
  rock.position.set(x, h * 0.42, z);
  rock.scale.set(1.25, h / (r * 1.4), 1.1);
  rock.castShadow = true;
  rock.receiveShadow = true;
  scene.add(rock);
}
function addRiftTree(x, z, scale = 1.0) {
  if (distToLaneCenter(x, z) < LANE_HALF_WIDTH + 1.6 * scale + 1.5) return;
  const cone = new THREE.Mesh(new THREE.ConeGeometry(1.45 * scale, 3.6 * scale, 6), treeLeafMat);
  cone.position.set(x, 1.8 * scale, z);
  cone.castShadow = true;
  scene.add(cone);
}
// Curve-relative outer cliff wall (-lat side) staying well clear of the road & alcove opening
for (let u = 0.04, idx = 0; u <= 0.96; u += 0.045, idx++) {
  if (u >= 0.42 && u <= 0.58) continue;
  const p = laneToWorld(u, -1.78);
  addCliffRock(p.x, p.z, 2.3 + (idx % 3) * 0.25, 2.2 + (idx % 3) * 0.3);
}
// Alcove outer crescent wall
for (let ang = -Math.PI * 0.92; ang <= -Math.PI * 0.15; ang += 0.35) {
  addCliffRock(alcoveCenter.x + Math.cos(ang) * 8.4, alcoveCenter.z + Math.sin(ang) * 8.4, 1.8, 2.1);
}
// Inner Blue & Red Jungle Walls / Tri-bush & Topsides (stay clear of road & river)
const innerWallPtsSR = [
  [2800, 5600], [2950, 7400], [3100, 9000], [3800, 10200],
  [5400, 11800], [7400, 11700], [9200, 11400], [10800, 10600],
  [5200, 7200], [6400, 8600], [8800, 9200],
];
innerWallPtsSR.forEach(([sx, sy], idx) => {
  let [wx, wz] = srToXZ(sx, sy);
  const r = 2.5 + (idx % 2) * 0.4;
  const minClear = LANE_HALF_WIDTH + r * 1.2 + 1.8;
  const d = distToLaneCenter(wx, wz);
  if (d < minClear) {
    const len = Math.hypot(wx, wz) || 1;
    const shift = minClear - d + 0.8;
    wx += (-wx / len) * shift;
    wz += (-wz / len) * shift;
  }
  addCliffRock(wx, wz, r, 2.4);
  addRiftTree(wx + 2.8, wz + 2.2, 1.15);
  addRiftTree(wx - 2.6, wz + 2.4, 0.95);
});

// Curved Top-Lane 3 Bushes matching TOP_BUSHES exactly
const BUSH_DEFS = [
  [0.405, 0.455, -1.0, -0.58],
  [0.475, 0.525, -1.0, -0.58],
  [0.545, 0.595, -1.0, -0.58],
];
const bushVisuals = BUSH_DEFS.map(([p0, p1, l0, l1]) => {
  const grp = new THREE.Group();
  const pad = new THREE.Mesh(
    buildRibbonGeometry(p0, p1, l0, l1, 10, 0.025),
    new THREE.MeshStandardMaterial({ color: 0x163d22, roughness: 0.95, side: THREE.DoubleSide })
  );
  grp.add(pad);

  const tuftMat = new THREE.MeshStandardMaterial({
    color: 0x2f8545,
    roughness: 0.78,
    transparent: true,
    opacity: 0.92,
  });
  const tufts = [];
  for (let i = 0; i < 18; i++) {
    const fp = lerp(p0 + 0.004, p1 - 0.004, (i % 9) / 8);
    const fl = lerp(l0 + 0.06, l1 - 0.06, Math.floor(i / 9));
    const wp = laneToWorld(fp, fl);
    const cone = new THREE.Mesh(new THREE.ConeGeometry(0.55, 1.25, 6), tuftMat);
    cone.position.set(wp.x, 0.58, wp.z);
    cone.rotation.z = (Math.random() - 0.5) * 0.25;
    cone.castShadow = true;
    grp.add(cone);
    tufts.push(cone);
  }
  scene.add(grp);
  return { p0, p1, l0, l1, mat: tuftMat, tufts };
});

// Blue & Red Fountains placed on curve
function buildFountain(pos, colorHex) {
  const wp = laneToWorld(pos, 0.0);
  const grp = new THREE.Group();
  const pad = new THREE.Mesh(
    new THREE.CylinderGeometry(5.0, 5.5, 0.28, 24),
    new THREE.MeshStandardMaterial({ color: 0x1e293b, roughness: 0.7 })
  );
  pad.position.set(wp.x, 0.12, wp.z);
  pad.receiveShadow = true;
  grp.add(pad);

  const ring = new THREE.Mesh(
    new THREE.RingGeometry(4.1, 4.7, 32),
    new THREE.MeshBasicMaterial({ color: colorHex, side: THREE.DoubleSide, transparent: true, opacity: 0.65 })
  );
  ring.rotation.x = -Math.PI / 2;
  ring.position.set(wp.x, 0.28, wp.z);
  grp.add(ring);

  const obelisk = new THREE.Mesh(
    new THREE.OctahedronGeometry(1.15, 0),
    new THREE.MeshStandardMaterial({ color: colorHex, emissive: colorHex, emissiveIntensity: 0.75 })
  );
  obelisk.position.set(wp.x, 2.6, wp.z);
  grp.add(obelisk);
  scene.add(grp);
  return obelisk;
}
const blueObelisk = buildFountain(0.04, 0x3b82f6);
const redObelisk = buildFountain(0.96, 0xef4444);

// Blue & Red Outer Turrets (placed on curve with proportional TURRET_RANGE ring)
const TURRET_RADIUS_WORLD = 0.065 * CURVE_LEN;
function buildTurretMesh(side, pos) {
  const colorHex = side === 0 ? 0x3b82f6 : 0xef4444;
  const wp = laneToWorld(pos, 0.0);
  const grp = new THREE.Group();
  grp.position.set(wp.x, 0, wp.z);

  const base = new THREE.Mesh(
    new THREE.CylinderGeometry(1.3, 1.65, 0.85, 10),
    new THREE.MeshStandardMaterial({ color: 0x3b4454, roughness: 0.75 })
  );
  base.position.y = 0.425;
  base.castShadow = true;
  base.receiveShadow = true;
  grp.add(base);

  const pillar = new THREE.Mesh(
    new THREE.CylinderGeometry(0.76, 1.05, 3.0, 8),
    new THREE.MeshStandardMaterial({ color: 0x525e73, roughness: 0.65 })
  );
  pillar.position.y = 2.25;
  pillar.castShadow = true;
  grp.add(pillar);

  const trim = new THREE.Mesh(
    new THREE.TorusGeometry(0.84, 0.13, 8, 20),
    new THREE.MeshStandardMaterial({ color: colorHex, emissive: colorHex, emissiveIntensity: 0.45 })
  );
  trim.rotation.x = Math.PI / 2;
  trim.position.y = 3.65;
  grp.add(trim);

  const crystal = new THREE.Mesh(
    new THREE.OctahedronGeometry(0.72, 0),
    new THREE.MeshStandardMaterial({ color: colorHex, emissive: colorHex, emissiveIntensity: 0.9, roughness: 0.2 })
  );
  crystal.position.y = 4.65;
  grp.add(crystal);

  const plates = [];
  for (let i = 0; i < 5; i++) {
    const ang = -0.8 + i * 0.4 + (side === 0 ? 0 : Math.PI);
    const pip = new THREE.Mesh(
      new THREE.BoxGeometry(0.32, 0.52, 0.16),
      new THREE.MeshStandardMaterial({ color: 0xf59e0b, emissive: 0xb45309, emissiveIntensity: 0.4 })
    );
    pip.position.set(Math.cos(ang) * 1.5, 1.05, Math.sin(ang) * 1.5);
    pip.rotation.y = -ang + Math.PI / 2;
    grp.add(pip);
    plates.push(pip);
  }

  const rangeMat = new THREE.MeshBasicMaterial({
    color: side === 0 ? 0x3b82f6 : 0xef4444,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.16,
  });
  const rangeRing = new THREE.Mesh(
    new THREE.RingGeometry(TURRET_RADIUS_WORLD - 0.22, TURRET_RADIUS_WORLD, 64),
    rangeMat
  );
  rangeRing.rotation.x = -Math.PI / 2;
  rangeRing.position.y = 0.04;
  grp.add(rangeRing);

  scene.add(grp);
  return { grp, crystal, plates, rangeMat, alertTimer: 0 };
}
const turretMeshes = [buildTurretMesh(0, 0.28), buildTurretMesh(1, 0.72)];
