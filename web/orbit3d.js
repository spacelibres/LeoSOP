import * as THREE from './three.module.min.js?v=0.1.34';

const stage = document.querySelector('.orbit-stage');
const canvas = document.getElementById('orbit-canvas');

// Measured legacy_wideband 480 MS/s track (17 frames). No synthetic values.
const RECEIVER = {
  frameCount: 17,
  frames: [
    { pss: 0.9336, cfo: 45696.28, h1: '3048A060', q: 6, lat: 52.741023332, lon: 27.767446226 },
    { pss: 0.9340, cfo: 46947.67, h1: '3048A0A0', q: 5, lat: 52.741035521, lon: 27.767577144 },
    { pss: 0.9294, cfo: 46072.33, h1: '3048A0C0', q: 3, lat: 52.741047710, lon: 27.767708063 },
    { pss: 0.9329, cfo: 45096.05, h1: '3048A060', q: 6, lat: 52.741059899, lon: 27.767838981 },
    { pss: 0.9333, cfo: 43851.55, h1: '3048A060', q: 6, lat: 52.741072088, lon: 27.767969900 },
    { pss: 0.9335, cfo: 43120.23, h1: '3048A0A0', q: 5, lat: 52.741084277, lon: 27.768100818 },
    { pss: 0.9338, cfo: 46982.66, h1: '3048A0C0', q: 3, lat: 52.741096465, lon: 27.768231738 },
    { pss: 0.9302, cfo: 44500.98, h1: '3048A060', q: 6, lat: 52.741108653, lon: 27.768362657 },
    { pss: 0.9282, cfo: 46567.31, h1: '3048A060', q: 6, lat: 52.741120842, lon: 27.768493576 },
    { pss: 0.9339, cfo: 42830.12, h1: '3048A0A0', q: 5, lat: 52.741133030, lon: 27.768624494 },
    { pss: 0.9309, cfo: 43957.74, h1: '3048A0C0', q: 3, lat: 52.741145217, lon: 27.768755413 },
    { pss: 0.9330, cfo: 46512.54, h1: '3048A060', q: 6, lat: 52.741157405, lon: 27.768886332 },
    { pss: 0.9324, cfo: 45505.62, h1: '3048A060', q: 6, lat: 52.741169593, lon: 27.769017252 },
    { pss: 0.9283, cfo: 44264.12, h1: '3048A0A0', q: 5, lat: 52.741181780, lon: 27.769148171 },
    { pss: 0.9297, cfo: 47745.09, h1: '3048A0C0', q: 3, lat: 52.741193967, lon: 27.769279091 },
    { pss: 0.9278, cfo: 44730.47, h1: '3048A0A0', q: 5, lat: 52.741206154, lon: 27.769410009 },
    { pss: 0.9254, cfo: 45703.38, h1: '3048A060', q: 6, lat: 52.741218341, lon: 27.769540930 },
  ],
  slots: 301,
  satellite: 2472,
  alt_km: 552.752,
};

if (stage && canvas) init();

function init() {
  const root = document.documentElement;
  const css = (name, fallback) => getComputedStyle(root).getPropertyValue(name).trim() || fallback;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
  scene.add(camera);
  let renderer;
  try {
    renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  } catch (error) {
    stage.classList.add('orbit-no-webgl');
    return;
  }
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
  renderer.setClearColor(0x000000, 0);

  const ambient = new THREE.AmbientLight(0xffffff, 0.72);
  scene.add(ambient);
  const key = new THREE.DirectionalLight(0xffffff, 1.1);
  key.position.set(4, 3, 5);
  scene.add(key);
  const rim = new THREE.DirectionalLight(0xffffff, 0.5);
  rim.position.set(-5, -2, -4);
  scene.add(rim);

  const earthGroup = new THREE.Group();
  scene.add(earthGroup);

  const earthMaterial = new THREE.MeshPhongMaterial({
    color: css('--dark', '#0D1721'),
    emissive: '#0B1A2A',
    emissiveIntensity: 0.28,
    shininess: 12,
    transparent: true,
    opacity: 0.96,
  });
  const earth = new THREE.Mesh(new THREE.SphereGeometry(1, 96, 96), earthMaterial);
  earthGroup.add(earth);
  const earthTexture = new THREE.TextureLoader().load('assets/earth-night.jpg?v=0.1.34');
  earthTexture.colorSpace = THREE.SRGBColorSpace;
  earthMaterial.map = earthTexture;
  earthMaterial.color.set(0xffffff);
  earthMaterial.emissiveIntensity = 0.28;
  earthMaterial.needsUpdate = true;

  const gridMaterial = new THREE.LineBasicMaterial({
    color: css('--muted', '#B1B7BD'),
    transparent: true,
    opacity: 0.10,
  });
  const gridGroup = new THREE.Group();
  earthGroup.add(gridGroup);

  const addLat = (lat, opacity) => {
    const points = [];
    const radius = Math.cos((lat * Math.PI) / 180) * 1.002;
    const y = Math.sin((lat * Math.PI) / 180) * 1.002;
    for (let i = 0; i <= 96; i += 1) {
      const angle = (i / 96) * Math.PI * 2;
      points.push(new THREE.Vector3(Math.cos(angle) * radius, y, Math.sin(angle) * radius));
    }
    const geometry = new THREE.BufferGeometry().setFromPoints(points);
    const material = opacity ? gridMaterial.clone() : gridMaterial;
    if (opacity) material.opacity = opacity;
    gridGroup.add(new THREE.Line(geometry, material));
  };
  for (let lat = -75; lat <= 75; lat += 15) addLat(lat, lat === 0 ? 0.34 : 0);

  for (let lon = -180; lon < 180; lon += 30) {
    const points = [];
    for (let i = 0; i <= 48; i += 1) {
      const lat = -90 + (i / 48) * 180;
      const phi = (lat * Math.PI) / 180;
      const theta = (lon * Math.PI) / 180;
      points.push(new THREE.Vector3(
        Math.cos(phi) * Math.cos(theta) * 1.002,
        Math.sin(phi) * 1.002,
        Math.cos(phi) * Math.sin(theta) * 1.002,
      ));
    }
    const geometry = new THREE.BufferGeometry().setFromPoints(points);
    gridGroup.add(new THREE.Line(geometry, gridMaterial));
  }

  const dotsGeometry = new THREE.BufferGeometry();
  const dotPositions = [];
  const dotCount = 1500;
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < dotCount; i += 1) {
    const y = 1 - (2 * (i + 0.5)) / dotCount;
    const radius = Math.sqrt(Math.max(0, 1 - y * y));
    const angle = golden * i;
    dotPositions.push(Math.cos(angle) * radius * 1.006, y * 1.006, Math.sin(angle) * radius * 1.006);
  }
  dotsGeometry.setAttribute('position', new THREE.Float32BufferAttribute(dotPositions, 3));
  const dotsMaterial = new THREE.PointsMaterial({
    color: css('--navy', '#F1F5F9'),
    size: 0.006,
    transparent: true,
    opacity: 0.26,
    depthWrite: false,
  });
  earthGroup.add(new THREE.Points(dotsGeometry, dotsMaterial));

  const atmosphereMaterial = new THREE.MeshBasicMaterial({
    color: css('--primary', '#007BFF'),
    transparent: true,
    opacity: 0.09,
    side: THREE.BackSide,
    depthWrite: false,
  });
  const atmosphere = new THREE.Mesh(new THREE.SphereGeometry(1.075, 48, 48), atmosphereMaterial);
  scene.add(atmosphere);

  const glowTexture = (() => {
    const surface = document.createElement('canvas');
    surface.width = 64;
    surface.height = 64;
    const context = surface.getContext('2d');
    const gradient = context.createRadialGradient(32, 32, 0, 32, 32, 32);
    gradient.addColorStop(0, 'rgba(255,255,255,1)');
    gradient.addColorStop(0.35, 'rgba(255,255,255,0.55)');
    gradient.addColorStop(1, 'rgba(255,255,255,0)');
    context.fillStyle = gradient;
    context.fillRect(0, 0, 64, 64);
    return new THREE.CanvasTexture(surface);
  })();

  const primary = new THREE.Color(css('--primary', '#007BFF'));
  const accent = new THREE.Color(css('--accent', '#F4F764'));
  const success = new THREE.Color(css('--success', '#176E55'));
  const satelliteMaterials = [];
  const ringMaterials = [];
  const lineMaterials = [];
  const glowMaterials = [];
  const packetMaterials = [];
  const pulseMaterials = [];
  const pulses = [];
  const packets = [];
  const satellites = [];
  const sceneScale = 1 / 6_371_000;

  function trackPoints(points) {
    return points.map((point) => new THREE.Vector3(
      point[0] * sceneScale,
      point[2] * sceneScale,
      -point[1] * sceneScale,
    ));
  }

  function addSatellite(track, index) {
    const orbitGroup = new THREE.Group();
    scene.add(orbitGroup);

    const hpopPoints = trackPoints(
      track.hpop_full && track.hpop_full.length
        ? track.hpop_full
        : track.hpop && track.hpop.length
          ? track.hpop
          : track.sgp4,
    );
    const sgp4Points = trackPoints(track.sgp4);

    const sgp4Material = new THREE.LineBasicMaterial({
      color: primary,
      transparent: true,
      opacity: 0.06,
    });
    ringMaterials.push(sgp4Material);
    orbitGroup.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(sgp4Points), sgp4Material));

    const hpopMaterial = new THREE.LineBasicMaterial({
      color: primary,
      transparent: true,
      opacity: 0.34,
    });
    ringMaterials.push(hpopMaterial);
    orbitGroup.add(new THREE.Line(new THREE.BufferGeometry().setFromPoints(hpopPoints), hpopMaterial));

    const satelliteGroup = new THREE.Group();
    satelliteGroup.position.copy(hpopPoints[0]);
    const satelliteMaterial = new THREE.MeshStandardMaterial({
      color: primary,
      emissive: primary,
      emissiveIntensity: 1.3,
      roughness: 0.35,
      metalness: 0.2,
    });
    satelliteMaterials.push(satelliteMaterial);
    satelliteGroup.add(new THREE.Mesh(new THREE.OctahedronGeometry(0.045, 0), satelliteMaterial));

    const glowMaterial = new THREE.SpriteMaterial({
      map: glowTexture,
      color: primary,
      transparent: true,
      opacity: 0.8,
      blending: THREE.AdditiveBlending,
      depthWrite: false,
    });
    glowMaterials.push(glowMaterial);
    const glow = new THREE.Sprite(glowMaterial);
    glow.scale.set(0.2, 0.2, 1);
    satelliteGroup.add(glow);
    orbitGroup.add(satelliteGroup);

    const lineGeometry = new THREE.BufferGeometry();
    lineGeometry.setAttribute('position', new THREE.Float32BufferAttribute([0, 0, 0, 0, 0, 0], 3));
    const lineMaterial = new THREE.LineBasicMaterial({
      color: primary,
      transparent: true,
      opacity: 0.42,
    });
    lineMaterials.push(lineMaterial);
    const line = new THREE.Line(lineGeometry, lineMaterial);
    scene.add(line);

    satellites.push({
      name: track.name,
      points: hpopPoints,
      progress: (index * 0.08) % 1,
      speed: 0.018 + (index % 3) * 0.002,
      orbitGroup,
      satelliteGroup,
      line,
      lineGeometry,
      world: hpopPoints[0].clone(),
    });

    for (let pulseIndex = 0; pulseIndex < 2; pulseIndex += 1) {
      const pulseMaterial = new THREE.MeshBasicMaterial({
        color: pulseIndex === 0 ? primary : accent,
        transparent: true,
        opacity: 0.8,
      });
      const pulse = new THREE.Mesh(new THREE.SphereGeometry(0.012, 8, 8), pulseMaterial);
      pulseMaterials.push(pulseMaterial);
      scene.add(pulse);
      pulses.push({ mesh: pulse, satellite: index, offset: pulseIndex * 0.5, material: pulseMaterial });
    }

    const packetMaterial = new THREE.MeshBasicMaterial({
      color: accent,
      transparent: true,
      opacity: 0,
    });
    packetMaterials.push(packetMaterial);
    const packet = new THREE.Mesh(new THREE.BoxGeometry(0.018, 0.018, 0.018), packetMaterial);
    packet.visible = false;
    scene.add(packet);
    packets.push({ mesh: packet, satellite: index, offset: index * 0.2, material: packetMaterial });
  }

  const tleBadge = document.createElement('span');
  tleBadge.className = 'orbit-tle';
  tleBadge.textContent = 'TLE LOADING';
  const orbitStatus = document.querySelector('.orbit-status');
  if (orbitStatus) orbitStatus.appendChild(tleBadge);

  fetch('data/orbit-scene.json?v=0.1.34')
    .then((response) => {
      if (!response.ok) throw new Error('TLE scene HTTP ' + response.status);
      return response.json();
    })
    .then((data) => {
      data.satellites.forEach((track, index) => addSatellite(track, index));
      earthGroup.rotation.y = data.earth_rotation_rad || 0;
      const epoch = (data.tle_epoch || '').slice(0, 10);
      const full = data.force_model && data.force_model.propagator && data.force_model.propagator.indexOf('SatKit') >= 0;
      tleBadge.textContent =
        'TLE ' + data.satellites.length + ' · ' + epoch + ' · ' + (full ? 'FULL HPOP' : 'HPOP-J2');
    })
    .catch(() => {
      tleBadge.textContent = 'TLE OFFLINE';
    });


  const receiverPoint = latLonToVector(59.92, 10.79, 1.006);
  const receiverNormal = receiverPoint.clone().normalize();
  const receiverGroup = new THREE.Group();
  receiverGroup.position.copy(receiverPoint);
  receiverGroup.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), receiverNormal);
  earthGroup.add(receiverGroup);
  const receiverWorld = receiverPoint.clone();

  const pinMaterial = new THREE.MeshBasicMaterial({ color: accent });
  const pin = new THREE.Mesh(new THREE.ConeGeometry(0.025, 0.11, 18), pinMaterial);
  pin.position.y = 0.055;
  receiverGroup.add(pin);
  const pinBase = new THREE.Mesh(new THREE.CylinderGeometry(0.005, 0.005, 0.06, 12), pinMaterial);
  pinBase.position.y = -0.005;
  receiverGroup.add(pinBase);
  const beamMaterial = new THREE.MeshBasicMaterial({
    color: accent,
    transparent: true,
    opacity: 0.32,
    depthWrite: false,
  });
  const beam = new THREE.Mesh(new THREE.CylinderGeometry(0.0015, 0.0015, 0.22, 8), beamMaterial);
  beam.position.y = 0.11;
  receiverGroup.add(beam);
  const receiverGlowMaterial = new THREE.SpriteMaterial({
    map: glowTexture,
    color: accent,
    transparent: true,
    opacity: 0.8,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  });
  const receiverGlow = new THREE.Sprite(receiverGlowMaterial);
  receiverGlow.scale.set(0.2, 0.2, 1);
  receiverGlow.position.y = 0.03;
  receiverGroup.add(receiverGlow);

  const receiverLabelCanvas = document.createElement('canvas');
  receiverLabelCanvas.width = 256;
  receiverLabelCanvas.height = 128;
  const receiverLabelTexture = new THREE.CanvasTexture(receiverLabelCanvas);
  const receiverLabelMaterial = new THREE.SpriteMaterial({
    map: receiverLabelTexture,
    transparent: true,
    depthWrite: false,
  });
  const receiverLabel = new THREE.Sprite(receiverLabelMaterial);
  receiverLabel.scale.set(0.18, 0.09, 1);
  receiverLabel.position.copy(receiverPoint).addScaledVector(receiverNormal, 0.2);
  earthGroup.add(receiverLabel);

  function paintReceiverLabel() {
    const context = receiverLabelCanvas.getContext('2d');
    context.clearRect(0, 0, 256, 128);
    context.font = '700 54px Arial, sans-serif';
    context.textAlign = 'center';
    context.textBaseline = 'middle';
    context.fillStyle = css('--accent', '#F4F764');
    context.fillText('RX', 128, 64);
    receiverLabelTexture.needsUpdate = true;
  }
  paintReceiverLabel();

  const consoleGroup = new THREE.Group();
  camera.add(consoleGroup);
  consoleGroup.position.set(1.15, -0.55, -3.0);
  consoleGroup.rotation.y = -0.1;

  const consoleBacking = new THREE.Mesh(
    new THREE.PlaneGeometry(0.82, 1.02),
    new THREE.MeshBasicMaterial({
      color: css('--dark', '#0D1721'),
      transparent: true,
      opacity: 0.72,
      side: THREE.DoubleSide,
    }),
  );
  consoleBacking.position.z = -0.05;
  consoleGroup.add(consoleBacking);

  const consoleBorder = new THREE.LineSegments(
    new THREE.EdgesGeometry(new THREE.PlaneGeometry(0.82, 1.02)),
    new THREE.LineBasicMaterial({ color: primary, transparent: true, opacity: 0.28 }),
  );
  consoleBorder.position.z = -0.04;
  consoleGroup.add(consoleBorder);

  const consoleTitleCanvas = document.createElement('canvas');
  consoleTitleCanvas.width = 512;
  consoleTitleCanvas.height = 96;
  const consoleTitleTexture = new THREE.CanvasTexture(consoleTitleCanvas);
  const consoleTitle = new THREE.Sprite(
    new THREE.SpriteMaterial({ map: consoleTitleTexture, transparent: true, depthWrite: false }),
  );
  consoleTitle.scale.set(0.62, 0.12, 1);
  consoleTitle.position.set(0, 0.56, 0.02);
  consoleGroup.add(consoleTitle);

  let receiverFrame = 0;
  function paintConsoleTitle() {
    const context = consoleTitleCanvas.getContext('2d');
    context.clearRect(0, 0, 512, 96);
    context.font = '700 32px Consolas, monospace';
    context.textAlign = 'left';
    context.textBaseline = 'middle';
    context.fillStyle = css('--accent', '#F4F764');
    context.fillText('RECEIVER MODE', 16, 36);
    context.font = '500 22px Consolas, monospace';
    context.fillStyle = css('--muted', '#B1B7BD');
    context.fillText(
      'LEGACY 480 · FRAME ' + String(receiverFrame + 1).padStart(2, '0') + ' / ' + RECEIVER.frameCount,
      16,
      72,
    );
    consoleTitleTexture.needsUpdate = true;
  }
  paintConsoleTitle();

  const consoleLabels = [];
  const consoleSlabs = [];

  function paintConsoleLabel(label, titleColor, valueColor) {
    const context = label.canvas.getContext('2d');
    context.clearRect(0, 0, 512, 128);
    context.font = '700 30px Consolas, monospace';
    context.textAlign = 'left';
    context.textBaseline = 'middle';
    context.fillStyle = titleColor;
    context.fillText(label.title, 16, 36);
    context.font = '500 26px Consolas, monospace';
    context.fillStyle = valueColor;
    context.fillText(label.value, 16, 84);
    label.texture.needsUpdate = true;
  }

  const first = RECEIVER.frames[0];
  const consoleDefinitions = [
    { title: 'RF', value: 'PSS ' + first.pss.toFixed(3) + ' · ' + (first.cfo / 1000).toFixed(1) + ' kHz' },
    { title: 'FRAME', value: RECEIVER.slots + ' SLOTS · Q' + first.q },
    { title: 'DECODE', value: 'H1 ' + first.h1 },
    { title: 'FIX', value: 'SAT ' + RECEIVER.satellite + ' · ' + first.lat.toFixed(3) + 'N' },
  ];

  consoleDefinitions.forEach((definition, index) => {
    const y = 0.4 - index * 0.26;
    const fillMaterial = new THREE.MeshBasicMaterial({
      color: css('--dark', '#0D1721'),
      transparent: true,
      opacity: 0.86,
    });
    const slab = new THREE.Mesh(new THREE.BoxGeometry(0.66, 0.028, 0.3), fillMaterial);
    slab.position.set(0, y, 0);
    consoleGroup.add(slab);

    const edgeMaterial = new THREE.LineBasicMaterial({
      color: primary,
      transparent: true,
      opacity: 0.4,
    });
    const edges = new THREE.LineSegments(
      new THREE.EdgesGeometry(new THREE.BoxGeometry(0.66, 0.028, 0.3)),
      edgeMaterial,
    );
    edges.position.copy(slab.position);
    consoleGroup.add(edges);

    const labelCanvas = document.createElement('canvas');
    labelCanvas.width = 512;
    labelCanvas.height = 128;
    const labelTexture = new THREE.CanvasTexture(labelCanvas);
    const label = {
      ...definition,
      canvas: labelCanvas,
      texture: labelTexture,
      material: new THREE.SpriteMaterial({
        map: labelTexture,
        transparent: true,
        depthWrite: false,
        opacity: 0.55,
      }),
    };
    const sprite = new THREE.Sprite(label.material);
    sprite.scale.set(0.62, 0.15, 1);
    sprite.position.set(0, y + 0.06, 0.18);
    consoleGroup.add(sprite);
    consoleLabels.push(label);
    paintConsoleLabel(label, '#F1F5F9', '#B1B7BD');

    consoleSlabs.push({ fillMaterial, edgeMaterial, label });
  });

  const consoleCubes = [];
  for (let index = 0; index < 10; index += 1) {
    const cube = new THREE.Mesh(
      new THREE.BoxGeometry(0.018, 0.018, 0.018),
      new THREE.MeshBasicMaterial({ color: accent, transparent: true, opacity: 0.0 }),
    );
    cube.position.set(0.3 + (index % 2) * 0.035, 0.5 - index * 0.1, 0.06);
    consoleGroup.add(cube);
    consoleCubes.push(cube);
  }

  function updateReceiverFrame(index) {
    receiverFrame = (index + RECEIVER.frameCount) % RECEIVER.frameCount;
    const frame = RECEIVER.frames[receiverFrame];
    const values = [
      'PSS ' + frame.pss.toFixed(3) + ' · ' + (frame.cfo / 1000).toFixed(1) + ' kHz',
      RECEIVER.slots + ' SLOTS · Q' + frame.q,
      'H1 ' + frame.h1,
      'SAT ' + RECEIVER.satellite + ' · ' + frame.lat.toFixed(3) + 'N',
    ];
    consoleLabels.forEach((label, labelIndex) => {
      label.value = values[labelIndex];
      paintConsoleLabel(label, '#F1F5F9', '#B1B7BD');
    });
    paintConsoleTitle();
  }
  setInterval(() => updateReceiverFrame(receiverFrame + 1), 1600);

  const receiverRingMaterial = new THREE.LineBasicMaterial({
    color: accent,
    transparent: true,
    opacity: 0.8,
  });
  const receiverRing = new THREE.LineLoop(
    new THREE.BufferGeometry().setFromPoints(ringPoints(0.055, 0.085, 64)),
    receiverRingMaterial,
  );
  receiverRing.rotation.x = -Math.PI / 2;
  receiverGroup.add(receiverRing);

  const covarianceMaterial = new THREE.LineBasicMaterial({
    color: success,
    transparent: true,
    opacity: 0.16,
  });
  const covariance = new THREE.LineLoop(
    new THREE.BufferGeometry().setFromPoints(ellipsePoints(0.12, 0.055, 96)),
    covarianceMaterial,
  );
  covariance.rotation.x = -Math.PI / 2;
  covariance.position.y = 0.002;
  receiverGroup.add(covariance);

  const stageLabel = document.getElementById('orbit-stage-label');
  const stageLabels = {
    iq: 'IQ / PSS · SSS · FFT',
    code5: 'CODE 5 / LDPC · PN15 · CRC',
    solve: 'SOLVE / PHASE · DOPPLER · RATE',
    fix: 'FIX / COVARIANCE · BOUNDARY',
  };
  const stageButtons = [...document.querySelectorAll('.orbit-step')];
  let activeStage = 'iq';

  let userLockedStage = false;
  function setStage(name) {
    activeStage = name;
    if (stageLabel) stageLabel.textContent = stageLabels[name];
    stageButtons.forEach((button) => {
      const active = button.dataset.stage === name;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    applyStage();
  }
  stageButtons.forEach((button) => {
    button.addEventListener('click', () => {
      userLockedStage = true;
      setStage(button.dataset.stage);
    });
  });
  const stageOrder = ['iq', 'code5', 'solve', 'fix'];
  let stageIndex = 0;
  setInterval(() => {
    if (userLockedStage) return;
    stageIndex = (stageIndex + 1) % stageOrder.length;
    setStage(stageOrder[stageIndex]);
  }, 5200);

  let cameraTheta = 0.55;
  let cameraPhi = 1.12;
  let cameraRadius = 4.7;
  let targetTheta = cameraTheta;
  let dragging = false;
  let lastX = 0;
  let lastY = 0;
  let resumeAt = 0;

  function updateCamera() {
    camera.position.set(
      cameraRadius * Math.sin(cameraPhi) * Math.sin(cameraTheta),
      cameraRadius * Math.cos(cameraPhi),
      cameraRadius * Math.sin(cameraPhi) * Math.cos(cameraTheta),
    );
    camera.lookAt(0, 0, 0);
  }

  canvas.addEventListener('pointerdown', (event) => {
    dragging = true;
    lastX = event.clientX;
    lastY = event.clientY;
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener('pointermove', (event) => {
    if (!dragging) return;
    const dx = event.clientX - lastX;
    const dy = event.clientY - lastY;
    lastX = event.clientX;
    lastY = event.clientY;
    cameraTheta -= dx * 0.005;
    cameraPhi = THREE.MathUtils.clamp(cameraPhi - dy * 0.004, 0.42, 2.35);
    targetTheta = cameraTheta;
    resumeAt = performance.now() + 1800;
  });
  const stopDrag = () => { dragging = false; resumeAt = performance.now() + 1800; };
  canvas.addEventListener('pointerup', stopDrag);
  canvas.addEventListener('pointercancel', stopDrag);
  canvas.addEventListener('wheel', (event) => {
    event.preventDefault();
    cameraRadius = THREE.MathUtils.clamp(cameraRadius + event.deltaY * 0.0018, 2.75, 5.6);
  }, { passive: false });

  function resize() {
    const width = stage.clientWidth;
    const height = stage.clientHeight;
    if (!width || !height) return;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
    consoleGroup.visible = width > 760;
    consoleGroup.position.x = camera.aspect > 1.45 ? 1.15 : 0.82;
  }
  resize();
  if (window.ResizeObserver) new ResizeObserver(resize).observe(stage);
  window.addEventListener('resize', resize);

  function applyColors() {
    const colorPrimary = new THREE.Color(css('--primary', '#007BFF'));
    const colorAccent = new THREE.Color(css('--accent', '#F4F764'));
    const colorSuccess = new THREE.Color(css('--success', '#176E55'));
    const colorDeep = new THREE.Color(css('--dark', '#0D1721'));
    const colorMuted = new THREE.Color(css('--muted', '#B1B7BD'));
    const colorNavy = new THREE.Color(css('--navy', '#F1F5F9'));

    earthMaterial.color.set(0xffffff);
    earthMaterial.emissive.set('#0B1A2A');
    earthMaterial.emissiveIntensity = 0.28;
    atmosphereMaterial.color.copy(colorPrimary);
    gridMaterial.color.copy(colorMuted);
    dotsMaterial.color.copy(colorNavy);
    ringMaterials.forEach((material) => material.color.copy(colorPrimary));
    satelliteMaterials.forEach((material) => {
      material.color.copy(colorPrimary);
      material.emissive.copy(colorPrimary);
    });
    glowMaterials.forEach((material) => material.color.copy(colorPrimary));
    lineMaterials.forEach((material) => material.color.copy(colorPrimary));
    pulseMaterials.forEach((material, index) => material.color.copy(index % 2 === 0 ? colorPrimary : colorAccent));
    packetMaterials.forEach((material) => material.color.copy(colorAccent));
    pinMaterial.color.copy(colorAccent);
    receiverRingMaterial.color.copy(colorAccent);
    covarianceMaterial.color.copy(colorSuccess);
    consoleBacking.material.color.copy(colorDeep);
    consoleBorder.material.color.copy(colorPrimary);
    paintConsoleTitle();
    consoleLabels.forEach((label) =>
      paintConsoleLabel(
        label,
        '#F8FAFC',
        '#C7D0DB',
      ),
    );
    paintReceiverLabel();
    applyStage();
  }

  function applyStage() {
    const lineOpacity = activeStage === 'solve' ? 0.8 : activeStage === 'code5' ? 0.46 : 0.28;
    lineMaterials.forEach((material) => { material.opacity = lineOpacity; });
    const showPackets = activeStage === 'code5';
    packets.forEach((packet) => {
      packet.mesh.visible = showPackets;
      packet.material.opacity = showPackets ? 0.95 : 0;
    });
    covarianceMaterial.opacity = activeStage === 'fix' ? 0.9 : activeStage === 'solve' ? 0.28 : 0.14;
    covariance.scale.setScalar(activeStage === 'fix' ? 1.35 : 1);
    receiverRingMaterial.opacity = activeStage === 'iq' ? 0.35 : 0.9;

    const stageIndex = { iq: 0, solve: 1, code5: 2, fix: 3 }[activeStage];
    consoleSlabs.forEach((slab, index) => {
      const active = index === stageIndex;
      slab.fillMaterial.opacity = active ? 0.98 : 0.9;
      slab.edgeMaterial.color.copy(active ? accent : primary);
      slab.edgeMaterial.opacity = active ? 1.0 : 0.7;
      slab.label.material.opacity = active ? 1 : 0.95;
    });
    consoleCubes.forEach((cube) => {
      cube.visible = activeStage === 'code5' || activeStage === 'solve';
      cube.material.opacity = activeStage === 'code5' ? 0.95 : 0.65;
    });
  }

  applyColors();
  window.addEventListener('leosop-theme', () => setTimeout(applyColors, 30));

  const clock = new THREE.Clock();
  let elapsed = 0;

  function animate() {
    const delta = Math.min(clock.getDelta(), 0.05);
    elapsed += delta;

    if (!dragging && performance.now() > resumeAt) {
      targetTheta += 0.06 * delta;
      cameraTheta += (targetTheta - cameraTheta) * 0.04;
    }
    updateCamera();
    earthGroup.updateMatrixWorld(true);
    receiverWorld.copy(receiverPoint).applyMatrix4(earthGroup.matrixWorld);

    satellites.forEach((satellite) => {
      satellite.progress = (satellite.progress + satellite.speed * delta) % 1;
      const pointIndex = Math.min(
        satellite.points.length - 1,
        Math.floor(satellite.progress * satellite.points.length),
      );
      const local = satellite.points[pointIndex];
      satellite.satelliteGroup.position.copy(local);
      satellite.satelliteGroup.rotation.y += 0.8 * delta;
      satellite.world.copy(local);

      const positions = satellite.lineGeometry.attributes.position.array;
      positions[0] = satellite.world.x;
      positions[1] = satellite.world.y;
      positions[2] = satellite.world.z;
      positions[3] = receiverWorld.x;
      positions[4] = receiverWorld.y;
      positions[5] = receiverWorld.z;
      satellite.lineGeometry.attributes.position.needsUpdate = true;
      satellite.lineGeometry.computeBoundingSphere();
    });

    pulses.forEach((pulse) => {
      const satellite = satellites[pulse.satellite];
      const t = (elapsed * 0.18 + pulse.offset) % 1;
      pulse.mesh.position.copy(satellite.world).lerp(receiverWorld, t);
      const fade = Math.sin(Math.PI * t);
      pulse.material.opacity = (activeStage === 'solve' ? 1.0 : 0.72) * fade;
      const scale = 0.6 + 0.5 * fade;
      pulse.mesh.scale.setScalar(scale);
    });

    packets.forEach((packet) => {
      if (!packet.mesh.visible) return;
      const satellite = satellites[packet.satellite];
      const t = (elapsed * 0.22 + packet.offset) % 1;
      packet.mesh.position.copy(satellite.world).lerp(receiverWorld, t);
      packet.mesh.rotation.x += delta * 2.2;
      packet.mesh.rotation.y += delta * 1.7;
    });

    consoleCubes.forEach((cube, index) => {
      if (!cube.visible) return;
      const travel = (elapsed * 0.32 + index * 0.1) % 1;
      cube.position.y = 0.55 - travel * 1.1;
      cube.rotation.x += delta * 1.8;
      cube.rotation.y += delta * 1.4;
    });

    if (activeStage === 'fix') {
      const pulse = 1 + 0.08 * Math.sin(elapsed * 2.4);
      receiverRing.scale.setScalar(pulse);
    } else {
      receiverRing.scale.setScalar(1 + 0.03 * Math.sin(elapsed * 1.8));
    }

    renderer.render(scene, camera);
    requestAnimationFrame(animate);
  }

  animate();
}

function latLonToVector(lat, lon, radius) {
  const phi = (90 - lat) * Math.PI / 180;
  const theta = (lon + 180) * Math.PI / 180;
  return new THREE.Vector3(
    -radius * Math.sin(phi) * Math.cos(theta),
    radius * Math.cos(phi),
    radius * Math.sin(phi) * Math.sin(theta),
  );
}

function ringPoints(inner, outer, segments) {
  const points = [];
  for (let i = 0; i < segments; i += 1) {
    const angle = (i / segments) * Math.PI * 2;
    points.push(new THREE.Vector3(Math.cos(angle) * outer, 0, Math.sin(angle) * outer));
  }
  return points;
}

function ellipsePoints(a, b, segments) {
  const points = [];
  for (let i = 0; i < segments; i += 1) {
    const angle = (i / segments) * Math.PI * 2;
    points.push(new THREE.Vector3(Math.cos(angle) * a, 0, Math.sin(angle) * b));
  }
  return points;
}
