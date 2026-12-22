// AA Range ring helpers (exact 1:1 scale with mechanics.py aa_range() via CURVE_LEN)
const DEFAULT_MELEE_AA_NORM = 0.022;
const DEFAULT_RANGED_AA_NORM = 0.045;
const AA_RING_THICKNESS = 0.16;

function getChampAaRangeNorm(c) {
  if (c && typeof c.aa_range === "number" && c.aa_range > 0) return c.aa_range;
  return (c && (c.ranged || c.key === "Teemo")) ? DEFAULT_RANGED_AA_NORM : DEFAULT_MELEE_AA_NORM;
}

function updateChampAaRangeRing(ch, rangeNorm, side, isHidden, isBoosted) {
  if (!ch || !ch.aaRangeRing) return;
  if (Math.abs(rangeNorm - ch.aaRangeNorm) > 1e-4) {
    const outerR = Math.max(1.3, rangeNorm * CURVE_LEN);
    const innerR = Math.max(1.12, outerR - AA_RING_THICKNESS);
    if (ch.aaRangeRing.geometry) ch.aaRangeRing.geometry.dispose();
    ch.aaRangeRing.geometry = new THREE.RingGeometry(innerR, outerR, 64);
    ch.aaRangeNorm = rangeNorm;
  }
  const ringCol = side === 0
    ? (isBoosted ? 0x93c5fd : 0x60a5fa)
    : (isBoosted ? 0xfca5a5 : 0xf87171);
  ch.aaRangeMat.color.setHex(ringCol);
  const baseOpacity = isBoosted ? 0.56 : 0.34;
  ch.aaRangeMat.opacity = isHidden ? baseOpacity * 0.55 : baseOpacity;
}

// Built-in Stylized 3D Champions (proportional to curve scale)
function buildStylizedChampion(champKey, side) {
  const root = new THREE.Group();
  const rig = new THREE.Group();
  rig.scale.setScalar(1.22);
  root.add(rig);

  const isGaren = champKey === "Garen";
  const isKSante = champKey === "KSante";
  const isAatrox = champKey === "Aatrox";
  const isTeemo = champKey === "Teemo";
  const isCamille = champKey === "Camille";
  const isDarius = champKey === "Darius";
  const isFiora = champKey === "Fiora";
  const isSett = champKey === "Sett";
  const isMorde = champKey === "Mordekaiser";
  if (isTeemo) rig.scale.setScalar(0.92);
  if (isDarius) rig.scale.setScalar(1.30);
  if (isSett) rig.scale.setScalar(1.28);
  if (isMorde) rig.scale.setScalar(1.34);
  const primaryCol = isGaren ? 0x1d4ed8 : (isKSante ? 0x27272a : (isAatrox ? 0x7f1d1d : (isTeemo ? 0x15803d : (isCamille ? 0x334155 : (isDarius ? 0x1c1917 : (isFiora ? 0x312e81 : (isSett ? 0x7c2d12 : (isMorde ? 0x1e293b : 0x991b1b))))))));
  const trimCol = isGaren ? 0xd97706 : (isKSante ? 0xf59e0b : (isAatrox ? 0xdc2626 : (isTeemo ? 0x84cc16 : (isCamille ? 0x38bdf8 : (isDarius ? 0xb91c1c : (isFiora ? 0xe11d48 : (isSett ? 0xf59e0b : (isMorde ? 0x14b8a6 : 0xd4af37))))))));
  const armorMat = new THREE.MeshStandardMaterial({ color: primaryCol, roughness: 0.42, metalness: isTeemo ? 0.1 : (isCamille || isDarius || isFiora || isMorde ? 0.65 : 0.35) });
  const darkMat = new THREE.MeshStandardMaterial({ color: 0x1f2937, roughness: 0.6, metalness: 0.3 });
  const trimMat = new THREE.MeshStandardMaterial({ color: trimCol, roughness: 0.32, metalness: isTeemo ? 0.25 : 0.75 });
  const skinMat = new THREE.MeshStandardMaterial({ color: isGaren ? 0xeabf9f : (isKSante ? 0x6f432c : (isAatrox ? 0x991b1b : (isTeemo ? 0xd6b08a : (isCamille ? 0xe2e8f0 : (isDarius ? 0xd4a582 : (isFiora ? 0xf3d5c0 : (isSett ? 0xe6b89c : (isMorde ? 0x0f766e : 0x9c6b4e)))))))), roughness: 0.65 });

  const footRing = new THREE.Mesh(
    new THREE.RingGeometry(0.95, 1.16, 28),
    new THREE.MeshBasicMaterial({
      color: side === 0 ? 0x3b82f6 : 0xef4444,
      side: THREE.DoubleSide,
      transparent: true,
      opacity: 0.85,
    })
  );
  footRing.rotation.x = -Math.PI / 2;
  footRing.position.y = 0.05;
  root.add(footRing);

  const initAaNorm = isTeemo ? DEFAULT_RANGED_AA_NORM : DEFAULT_MELEE_AA_NORM;
  const initAaOuter = Math.max(1.3, initAaNorm * CURVE_LEN);
  const aaRangeMat = new THREE.MeshBasicMaterial({
    color: side === 0 ? 0x60a5fa : 0xf87171,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.34,
    depthWrite: false,
  });
  const aaRangeRing = new THREE.Mesh(
    new THREE.RingGeometry(Math.max(1.12, initAaOuter - AA_RING_THICKNESS), initAaOuter, 64),
    aaRangeMat
  );
  aaRangeRing.rotation.x = -Math.PI / 2;
  aaRangeRing.position.y = 0.042;
  root.add(aaRangeRing);

  const leftLeg = new THREE.Mesh(new THREE.CylinderGeometry(0.18, 0.15, 0.72, 8), darkMat);
  leftLeg.position.set(0, 0.36, -0.22);
  leftLeg.castShadow = true;
  const rightLeg = leftLeg.clone();
  rightLeg.position.set(0, 0.36, 0.22);
  rig.add(leftLeg, rightLeg);

  const torso = new THREE.Mesh(new THREE.BoxGeometry(0.68, 0.88, isGaren ? 0.88 : (isKSante ? 0.94 : (isAatrox ? 0.90 : 0.72))), armorMat);
  torso.position.y = 1.12;
  torso.castShadow = true;
  rig.add(torso);

  const pauldronGeo = new THREE.SphereGeometry(isGaren ? 0.34 : (isKSante ? 0.36 : (isAatrox ? 0.35 : 0.28)), 10, 8);
  const pL = new THREE.Mesh(pauldronGeo, trimMat);
  pL.position.set(0, 1.48, -0.52);
  pL.scale.set(1.0, 0.85, 1.0);
  const pR = pL.clone();
  pR.position.z = 0.52;
  rig.add(pL, pR);

  const cape = new THREE.Mesh(new THREE.BoxGeometry(0.1, isAatrox ? 1.18 : 0.95, isAatrox ? 1.15 : 0.72), new THREE.MeshStandardMaterial({
    color: isGaren ? 0x1e40af : (isKSante ? 0x0f766e : (isAatrox ? 0x450a0a : 0x450a0a)),
    roughness: 0.8,
  }));
  cape.position.set(-0.42, 1.02, 0);
  cape.rotation.z = 0.22;
  rig.add(cape);

  const head = new THREE.Mesh(new THREE.SphereGeometry(isTeemo ? 0.34 : 0.26, 12, 10), skinMat);
  head.position.set(0.05, 1.78, 0);
  head.castShadow = true;
  rig.add(head);
  if (isTeemo) {
    const hatCap = new THREE.Mesh(
      new THREE.ConeGeometry(0.42, 0.46, 10),
      new THREE.MeshStandardMaterial({ color: 0x166534, roughness: 0.75 })
    );
    hatCap.position.set(0.02, 2.16, 0);
    const feather = new THREE.Mesh(
      new THREE.BoxGeometry(0.08, 0.32, 0.14),
      new THREE.MeshStandardMaterial({ color: 0xef4444, roughness: 0.6 })
    );
    feather.position.set(-0.08, 2.24, 0.32);
    feather.rotation.x = 0.35;
    rig.add(hatCap, feather);
  }

  const weaponPivot = new THREE.Group();
  weaponPivot.position.set(0.1, 1.25, 0.52);
  rig.add(weaponPivot);
  const offhandPivot = new THREE.Group();
  offhandPivot.position.set(0.1, 1.25, -0.52);
  rig.add(offhandPivot);

  let aatroxBladeMat = null;
  let aatroxCoreMat = null;
  let camilleBladeMat = null;
  let dariusAxeMat = null;
  let fioraRapierMat = null;
  let settKnuckleMat = null;
  let mordeMaceMat = null;

  if (isGaren) {
    const hilt = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, 0.45, 8), trimMat);
    hilt.rotation.z = -Math.PI / 2;
    hilt.position.set(0.2, 0, 0);
    const guard = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.12, 0.55), trimMat);
    guard.position.set(0.45, 0, 0);
    const blade = new THREE.Mesh(
      new THREE.BoxGeometry(1.45, 0.08, 0.28),
      new THREE.MeshStandardMaterial({ color: 0xe2e8f0, metalness: 0.85, roughness: 0.2 })
    );
    blade.position.set(1.18, 0, 0);
    blade.castShadow = true;
    weaponPivot.add(hilt, guard, blade);
  } else if (isKSante) {
    const makeTonfa = () => {
      const g = new THREE.Group();
      const body = new THREE.Mesh(
        new THREE.BoxGeometry(0.88, 0.14, 0.24),
        new THREE.MeshStandardMaterial({ color: 0x0f766e, emissive: 0x134e4a, metalness: 0.65, roughness: 0.3 })
      );
      body.position.set(0.55, 0, 0);
      body.castShadow = true;
      const edge = new THREE.Mesh(new THREE.BoxGeometry(0.92, 0.05, 0.28), trimMat);
      edge.position.set(0.55, 0.08, 0);
      g.add(body, edge);
      return g;
    };
    weaponPivot.add(makeTonfa());
    offhandPivot.add(makeTonfa());
  } else if (isAatrox) {
    const makeDarkinBlade = () => {
      const g = new THREE.Group();
      const hilt = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, 0.50, 8), darkMat);
      hilt.rotation.z = -Math.PI / 2;
      hilt.position.set(0.22, 0, 0);
      aatroxBladeMat = new THREE.MeshStandardMaterial({
        color: 0x991b1b, emissive: 0x450a0a, emissiveIntensity: 0.7, metalness: 0.7, roughness: 0.25,
      });
      const blade = new THREE.Mesh(
        new THREE.BoxGeometry(1.75, 0.10, 0.34),
        aatroxBladeMat
      );
      blade.position.set(1.28, 0, 0);
      blade.castShadow = true;
      aatroxCoreMat = new THREE.MeshStandardMaterial({
        color: 0xef4444, emissive: 0x991b1b, emissiveIntensity: 0.9, roughness: 0.2,
      });
      const core = new THREE.Mesh(
        new THREE.BoxGeometry(0.45, 0.13, 0.38),
        aatroxCoreMat
      );
      core.position.set(0.62, 0, 0);
      g.add(hilt, core, blade);
      return g;
    };
    weaponPivot.add(makeDarkinBlade());
  } else if (isTeemo) {
    const makeBlowgun = () => {
      const g = new THREE.Group();
      const tube = new THREE.Mesh(
        new THREE.CylinderGeometry(0.055, 0.065, 1.35, 8),
        new THREE.MeshStandardMaterial({ color: 0x65a30d, roughness: 0.65 })
      );
      tube.rotation.z = -Math.PI / 2;
      tube.position.set(0.72, 0, 0);
      tube.castShadow = true;
      const tip = new THREE.Mesh(
        new THREE.CylinderGeometry(0.08, 0.08, 0.14, 8),
        new THREE.MeshStandardMaterial({ color: 0xa855f7, emissive: 0x6b21a8, roughness: 0.3 })
      );
      tip.rotation.z = -Math.PI / 2;
      tip.position.set(1.36, 0, 0);
      g.add(tube, tip);
      return g;
    };
    weaponPivot.add(makeBlowgun());
  } else if (isCamille) {
    // Hextech Steel Blade Legs & Chest Core
    camilleBladeMat = new THREE.MeshStandardMaterial({
      color: 0xe2e8f0,
      emissive: 0x0284c7,
      emissiveIntensity: 0.55,
      metalness: 0.85,
      roughness: 0.18,
    });
    const makeLegBlade = () => {
      const blade = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.92, 0.08), camilleBladeMat);
      blade.position.set(0.10, -0.32, 0);
      blade.rotation.z = 0.14;
      return blade;
    };
    leftLeg.add(makeLegBlade());
    rightLeg.add(makeLegBlade());
    const hexCore = new THREE.Mesh(
      new THREE.OctahedronGeometry(0.18, 0),
      camilleBladeMat
    );
    hexCore.position.set(0.36, 1.38, 0);
    rig.add(hexCore);
  } else if (isDarius) {
    // Noxian Double-Headed Battleaxe
    dariusAxeMat = new THREE.MeshStandardMaterial({
      color: 0xd1d5db,
      emissive: 0x7f1d1d,
      emissiveIntensity: 0.35,
      metalness: 0.85,
      roughness: 0.22,
    });
    const axeGroup = new THREE.Group();
    const haft = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.06, 2.25, 10), darkMat);
    haft.rotation.z = -Math.PI / 2;
    haft.position.set(0.85, 0, 0);
    const bladeTop = new THREE.Mesh(new THREE.BoxGeometry(0.68, 0.08, 0.62), dariusAxeMat);
    bladeTop.position.set(1.65, 0, 0.28);
    bladeTop.rotation.y = 0.22;
    const bladeBot = new THREE.Mesh(new THREE.BoxGeometry(0.54, 0.08, 0.42), dariusAxeMat);
    bladeBot.position.set(1.58, 0, -0.22);
    bladeBot.rotation.y = -0.22;
    axeGroup.add(haft, bladeTop, bladeBot);
    weaponPivot.add(axeGroup);
  } else if (isFiora) {
    // Laurent Rapier (slender fencing blade + basket guard + crimson shoulder cape)
    fioraRapierMat = new THREE.MeshStandardMaterial({
      color: 0xf8fafc,
      emissive: 0xfbbf24,
      emissiveIntensity: 0.35,
      metalness: 0.92,
      roughness: 0.15,
    });
    const rapierGroup = new THREE.Group();
    const guard = new THREE.Mesh(new THREE.TorusGeometry(0.14, 0.03, 8, 16), trimMat);
    guard.rotation.y = Math.PI / 2;
    guard.position.set(0.28, 0, 0);
    const blade = new THREE.Mesh(new THREE.CylinderGeometry(0.014, 0.032, 1.95, 8), fioraRapierMat);
    blade.rotation.z = -Math.PI / 2;
    blade.position.set(1.26, 0, 0);
    rapierGroup.add(guard, blade);
    weaponPivot.add(rapierGroup);
    const cape = new THREE.Mesh(new THREE.BoxGeometry(0.10, 1.05, 0.62), trimMat);
    cape.position.set(-0.36, 1.15, -0.08);
    cape.rotation.z = 0.20;
    rig.add(cape);
  } else if (isSett) {
    // Sett: brass knuckle gauntlets + vastayan fur collar + beast ears
    settKnuckleMat = new THREE.MeshStandardMaterial({
      color: 0xf59e0b,
      emissive: 0xd97706,
      emissiveIntensity: 0.4,
      metalness: 0.85,
      roughness: 0.22,
    });
    const makeGauntlet = () => {
      const g = new THREE.Group();
      const fist = new THREE.Mesh(new THREE.BoxGeometry(0.36, 0.32, 0.34), settKnuckleMat);
      fist.position.set(0.28, 0, 0);
      fist.castShadow = true;
      const spikes = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.26, 0.38), trimMat);
      spikes.position.set(0.48, 0, 0);
      g.add(fist, spikes);
      return g;
    };
    weaponPivot.add(makeGauntlet());
    offhandPivot.add(makeGauntlet());
    const furMat = new THREE.MeshStandardMaterial({ color: 0xfef3c7, roughness: 0.85, metalness: 0.05 });
    const collar = new THREE.Mesh(new THREE.TorusGeometry(0.46, 0.16, 10, 18), furMat);
    collar.rotation.x = Math.PI / 2;
    collar.position.set(0, 1.56, -0.02);
    rig.add(collar);
  } else if (isMorde) {
    // Mordekaiser: Nightfall giant iron mace + spectral teal core + horned crown
    mordeMaceMat = new THREE.MeshStandardMaterial({
      color: 0x334155,
      emissive: 0x14b8a6,
      emissiveIntensity: 0.55,
      metalness: 0.88,
      roughness: 0.25,
    });
    const maceGroup = new THREE.Group();
    const shaft = new THREE.Mesh(new THREE.CylinderGeometry(0.06, 0.07, 2.35, 8), darkMat);
    shaft.rotation.z = -Math.PI / 2;
    shaft.position.set(1.05, 0, 0);
    const head = new THREE.Mesh(new THREE.BoxGeometry(0.68, 0.58, 0.58), mordeMaceMat);
    head.position.set(2.15, 0, 0);
    head.castShadow = true;
    maceGroup.add(shaft, head);
    weaponPivot.add(maceGroup);
    const hornGeo = new THREE.ConeGeometry(0.08, 0.42, 6);
    const hornL = new THREE.Mesh(hornGeo, trimMat);
    hornL.position.set(0.22, 2.15, 0.05);
    hornL.rotation.z = -0.35;
    const hornR = new THREE.Mesh(hornGeo, trimMat);
    hornR.position.set(-0.22, 2.15, 0.05);
    hornR.rotation.z = 0.35;
    rig.add(hornL, hornR);
  } else {
    const makeBlade = () => {
      const g = new THREE.Group();
      const handle = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.35, 8), trimMat);
      handle.rotation.z = -Math.PI / 2;
      handle.position.set(0.2, 0, 0);
      const curved = new THREE.Mesh(
        new THREE.BoxGeometry(0.92, 0.06, 0.18),
        new THREE.MeshStandardMaterial({ color: 0xb91c1c, emissive: 0x450a0a, metalness: 0.75, roughness: 0.25 })
      );
      curved.position.set(0.74, 0, 0);
      curved.rotation.y = 0.18;
      curved.castShadow = true;
      g.add(handle, curved);
      return g;
    };
    weaponPivot.add(makeBlade());
    offhandPivot.add(makeBlade());
  }

  const shieldMesh = new THREE.Mesh(
    new THREE.SphereGeometry(1.48, 18, 14),
    new THREE.MeshBasicMaterial({
      color: isGaren ? 0xfacc15 : (isKSante ? 0x2dd4bf : (isAatrox ? 0xf87171 : 0xef4444)),
      transparent: true,
      opacity: 0.26,
      wireframe: true,
    })
  );
  shieldMesh.position.y = 1.25;
  shieldMesh.visible = false;
  root.add(shieldMesh);

  const spinGroup = new THREE.Group();
  const spinRing = new THREE.Mesh(
    new THREE.RingGeometry(1.6, 5.2, 32),
    new THREE.MeshBasicMaterial({ color: 0xfde047, side: THREE.DoubleSide, transparent: true, opacity: 0.34 })
  );
  spinRing.rotation.x = -Math.PI / 2;
  spinRing.position.y = 0.18;
  spinGroup.add(spinRing);
  spinGroup.visible = false;
  root.add(spinGroup);

  // Champion Passive 3D Aura (Aatrox Deathbringer Stance ready / Garen Perseverance active regen / etc.)
  const passiveAuraCol = isGaren ? 0x22c55e : (isAatrox ? 0xf97316 : (isKSante ? 0x2dd4bf : (isTeemo ? 0x84cc16 : (isCamille ? 0x38bdf8 : (isDarius ? 0xef4444 : (isFiora ? 0xfbbf24 : (isSett ? 0xf59e0b : (isMorde ? 0x14b8a6 : 0xf59e0b))))))));
  const passiveAuraGroup = new THREE.Group();
  const passiveRingMat = new THREE.MeshBasicMaterial({
    color: passiveAuraCol,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.72,
    depthWrite: false,
  });
  const passiveOuterRing = new THREE.Mesh(new THREE.RingGeometry(1.24, 1.48, 36), passiveRingMat);
  passiveOuterRing.rotation.x = -Math.PI / 2;
  passiveOuterRing.position.y = 0.08;
  const passiveHaloMat = new THREE.MeshBasicMaterial({
    color: passiveAuraCol,
    side: THREE.DoubleSide,
    transparent: true,
    opacity: 0.24,
    depthWrite: false,
  });
  const passiveHalo = new THREE.Mesh(
    new THREE.CylinderGeometry(1.18, 1.32, isGaren ? 1.55 : 0.75, 24, 1, true),
    passiveHaloMat
  );
  passiveHalo.position.y = isGaren ? 0.85 : 0.42;
  passiveAuraGroup.add(passiveOuterRing, passiveHalo);
  passiveAuraGroup.visible = false;
  root.add(passiveAuraGroup);

  const startPos = laneToWorld(side === 0 ? 0.27 : 0.73, 0.0);
  scene.add(root);
  return {
    root,
    builtinRig: rig,
    customGroup: null,
    mixer: null,
    actions: {},
    activeAction: null,
    leftLeg,
    rightLeg,
    weaponPivot,
    offhandPivot,
    shieldMesh,
    spinGroup,
    passiveAuraGroup,
    passiveRingMat,
    passiveHaloMat,
    aatroxBladeMat,
    aatroxCoreMat,
    camilleBladeMat,
    dariusAxeMat,
    fioraRapierMat,
    settKnuckleMat,
    mordeMaceMat,
    footRing,
    aaRangeRing,
    aaRangeMat,
    aaRangeNorm: initAaNorm,
    scale: 1.0,
    yaw: 0.0,
    yOff: 0.0,
    aaTimer: 0.0,
    aaDuration: 0.42,
    aaYaw: null,
    aaHand: 0,
    aaEmpowered: false,
    aaTargetKind: "champ",
    skillTimer: 0.0,
    lastSkill: "",
    knockupTimer: 0.0,
    knockupDuration: 0.55,
    knockupHeight: 2.2,
    worldX: startPos.x,
    worldZ: startPos.z,
    worldYaw: worldDirToYaw(localFacingToWorldDir(side === 0 ? 0.27 : 0.73, side === 0 ? 0 : Math.PI)),
  };
}

const champObjs = [
  buildStylizedChampion(metaBlue, 0),
  buildStylizedChampion(metaRed, 1),
];

// External GLB Hot-Swap + AnimationMixer
const gltfLoader = new GLTFLoader();
function mapGlbAnimations(mixer, animations) {
  const mapped = {};
  if (!animations || !animations.length) return mapped;
  const rules = [
    ["death", /(death|die|dead)/i],
    ["recall", /(recall|back|teleport)/i],
    ["r", /(spell4|_r\b|^r$|ult)/i],
    ["e", /(spell3|_e\b|^e$|spin|whirl)/i],
    ["w", /(spell2|_w\b|^w$|shield)/i],
    ["q", /(spell1|_q\b|^q$)/i],
    ["attack", /(attack|aa|crit|slash)/i],
    ["run", /(run|walk|move)/i],
    ["idle", /(idle|stand|breath)/i],
  ];
  for (const [slot, rx] of rules) {
    const clip = animations.find((c) => rx.test(c.name));
    if (clip) {
      const act = mixer.clipAction(clip);
      if (slot === "death") act.setLoop(THREE.LoopOnce);
      mapped[slot] = act;
    }
  }
  if (!mapped.idle) mapped.idle = mixer.clipAction(animations[0]);
  if (!mapped.run) mapped.run = mapped.idle;
  return mapped;
}

function playGlbSlot(ch, slot) {
  if (!ch.mixer || !ch.actions) return;
  const next = ch.actions[slot] || ch.actions.idle;
  if (!next || next === ch.activeAction) return;
  if (ch.activeAction) ch.activeAction.fadeOut(0.15);
  next.reset().fadeIn(0.15).play();
  ch.activeAction = next;
}

function applyGlbTransform(ch) {
  if (!ch.customGroup) return;
  ch.customGroup.scale.setScalar(ch.scale);
  ch.customGroup.rotation.y = ch.yaw;
  ch.customGroup.position.y = ch.yOff;
}

async function loadGlbForSide(side, url, label) {
  const ch = champObjs[side];
  const sideKey = side === 0 ? "blue" : "red";
  const statusEl = document.getElementById(`status-${sideKey}`);
  return new Promise((resolve) => {
    gltfLoader.load(
      url,
      (gltf) => {
        if (ch.customGroup) ch.root.remove(ch.customGroup);
        const model = gltf.scene;
        const box = new THREE.Box3().setFromObject(model);
        const h = Math.max(0.01, box.max.y - box.min.y);
        const autoScale = 2.6 / h;
        model.position.set(0, -box.min.y * autoScale, 0);
        model.traverse((n) => {
          if (n.isMesh) { n.castShadow = true; n.receiveShadow = true; }
        });
        const holder = new THREE.Group();
        holder.add(model);
        ch.customGroup = holder;
        ch.scale = autoScale;
        document.getElementById(`scale-${sideKey}`).value = Math.min(5, Math.max(0.1, autoScale)).toFixed(2);
        document.getElementById(`val-scale-${sideKey}`).textContent = autoScale.toFixed(2);
        applyGlbTransform(ch);
        ch.builtinRig.visible = false;
        ch.root.add(holder);

        if (gltf.animations && gltf.animations.length > 0) {
          ch.mixer = new THREE.AnimationMixer(model);
          ch.actions = mapGlbAnimations(ch.mixer, gltf.animations);
          ch.activeAction = null;
          playGlbSlot(ch, "idle");
          statusEl.textContent = `${label} (${gltf.animations.length} clips)`;
        } else {
          ch.mixer = null;
          ch.actions = {};
          statusEl.textContent = `${label} (static mesh)`;
        }
        resolve(true);
      },
      undefined,
      () => {
        statusEl.textContent = "Built-in Stylized Model";
        resolve(false);
      }
    );
  });
}

function resetBuiltinSide(side) {
  const ch = champObjs[side];
  const sideKey = side === 0 ? "blue" : "red";
  if (ch.customGroup) {
    ch.root.remove(ch.customGroup);
    ch.customGroup = null;
  }
  ch.mixer = null;
  ch.actions = {};
  ch.activeAction = null;
  ch.builtinRig.visible = true;
  document.getElementById(`status-${sideKey}`).textContent = "Built-in Stylized Model";
}

if (AUTO_ASSETS_BASE) {
  loadGlbForSide(0, `${AUTO_ASSETS_BASE}/${metaBlue.toLowerCase()}.glb`, `${metaBlue}.glb`);
  loadGlbForSide(1, `${AUTO_ASSETS_BASE}/${metaRed.toLowerCase()}.glb`, `${metaRed}.glb`);
}

[0, 1].forEach((side) => {
  const key = side === 0 ? "blue" : "red";
  const fileInput = document.getElementById(`file-${key}`);
  const dropZone = document.getElementById(`drop-${key}`);
  const handleFile = (file) => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    loadGlbForSide(side, url, file.name);
  };
  fileInput.addEventListener("change", (e) => handleFile(e.target.files?.[0]));
  dropZone.addEventListener("dragover", (e) => { e.preventDefault(); dropZone.classList.add("dragover"); });
  dropZone.addEventListener("dragleave", () => dropZone.classList.remove("dragover"));
  dropZone.addEventListener("drop", (e) => {
    e.preventDefault();
    dropZone.classList.remove("dragover");
    handleFile(e.dataTransfer.files?.[0]);
  });
  document.getElementById(`reset-${key}`).onclick = () => resetBuiltinSide(side);

  const sEl = document.getElementById(`scale-${key}`);
  const yEl = document.getElementById(`yaw-${key}`);
  const oEl = document.getElementById(`yoff-${key}`);
  sEl.oninput = () => {
    champObjs[side].scale = Number(sEl.value);
    document.getElementById(`val-scale-${key}`).textContent = champObjs[side].scale.toFixed(2);
    applyGlbTransform(champObjs[side]);
  };
  yEl.oninput = () => {
    const deg = Number(yEl.value);
    champObjs[side].yaw = (deg * Math.PI) / 180;
    document.getElementById(`val-yaw-${key}`).textContent = `${deg}°`;
    applyGlbTransform(champObjs[side]);
  };
  oEl.oninput = () => {
    champObjs[side].yOff = Number(oEl.value);
    document.getElementById(`val-yoff-${key}`).textContent = champObjs[side].yOff.toFixed(2);
    applyGlbTransform(champObjs[side]);
  };
});

document.getElementById("models-toggle").onclick = () => {
  const b = document.getElementById("models-body");
  b.classList.toggle("collapsed");
  document.getElementById("models-arrow").textContent = b.classList.contains("collapsed") ? "▼" : "▲";
};
document.getElementById("events-toggle").onclick = () => {
  const el = document.getElementById("events-list");
  const hide = el.style.display === "none";
  el.style.display = hide ? "flex" : "none";
  document.getElementById("events-arrow").textContent = hide ? "▲" : "▼";
};

// Dynamic Minions Pool (keyed by uid)
const minionPool = new Map();
function getOrCreateMinionObj(m) {
  let obj = minionPool.get(m.uid);
  if (obj) return obj;
  const grp = new THREE.Group();
  grp.scale.setScalar(1.22);
  const teamCol = m.side === 0 ? 0x3b82f6 : 0xef4444;
  const trimCol = m.side === 0 ? 0x93c5fd : 0xfca5a5;
  const bodyMat = new THREE.MeshStandardMaterial({ color: teamCol, roughness: 0.55 });
  const trimMat = new THREE.MeshStandardMaterial({ color: trimCol, roughness: 0.4 });

  if (m.kind === "cannon") {
    const cart = new THREE.Mesh(new THREE.BoxGeometry(0.75, 0.42, 0.62), bodyMat);
    cart.position.y = 0.28;
    cart.castShadow = true;
    const barrel = new THREE.Mesh(new THREE.CylinderGeometry(0.13, 0.16, 0.72, 10), trimMat);
    barrel.rotation.z = -Math.PI / 2.6;
    barrel.position.set(0.25, 0.56, 0);
    grp.add(cart, barrel);
  } else if (m.kind === "caster") {
    const robe = new THREE.Mesh(new THREE.ConeGeometry(0.26, 0.72, 8), bodyMat);
    robe.position.y = 0.36;
    robe.castShadow = true;
    const orb = new THREE.Mesh(new THREE.SphereGeometry(0.11, 8, 8), new THREE.MeshBasicMaterial({ color: trimCol }));
    orb.position.set(0.22, 0.65, 0);
    grp.add(robe, orb);
  } else {
    const body = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.26, 0.56, 8), bodyMat);
    body.position.y = 0.28;
    body.castShadow = true;
    const shield = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.36, 0.32), trimMat);
    shield.position.set(0.24, 0.32, 0);
    grp.add(body, shield);
  }

  const aggroRing = new THREE.Mesh(
    new THREE.RingGeometry(0.42, 0.54, 18),
    new THREE.MeshBasicMaterial({ color: 0xef4444, side: THREE.DoubleSide })
  );
  aggroRing.rotation.x = -Math.PI / 2;
  aggroRing.position.y = 0.03;
  aggroRing.visible = false;
  grp.add(aggroRing);

  const beamGeo = new THREE.BufferGeometry();
  beamGeo.setAttribute("position", new THREE.BufferAttribute(new Float32Array(6), 3));
  const aggroBeam = new THREE.Line(
    beamGeo,
    new THREE.LineBasicMaterial({ color: 0xf97316, transparent: true, opacity: 0.72 })
  );
  aggroBeam.frustumCulled = false;
  aggroBeam.visible = false;
  scene.add(aggroBeam);

  const dom = document.createElement("div");
  dom.className = "minion-oh";
  dom.innerHTML = `<div class="minion-aggro-bang">!</div><div class="minion-oh-track"><div class="minion-oh-fill" style="background:${m.side === 0 ? "#60a5fa" : "#f87171"}"></div></div>`;
  document.getElementById("overlay-layer").appendChild(dom);

  const wp = laneToWorld(m.pos, m.lat || 0);
  scene.add(grp);
  obj = { grp, aggroRing, aggroBeam, dom, x: wp.x, z: wp.z, lungeTimer: 0, atkYaw: null };
  minionPool.set(m.uid, obj);
  return obj;
}

const selectionRing = new THREE.Mesh(
  new THREE.RingGeometry(1.15, 1.38, 32),
  new THREE.MeshBasicMaterial({ color: 0x38bdf8, side: THREE.DoubleSide, transparent: true, opacity: 0.9 })
);
selectionRing.rotation.x = -Math.PI / 2;
selectionRing.position.y = 0.06;
selectionRing.visible = false;
scene.add(selectionRing);
