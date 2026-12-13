import * as THREE from './three.module.min.js?v=0.1.29';

const stage = document.querySelector('.orbit-stage');
const canvas = document.getElementById('orbit-canvas');
if (stage && canvas) init();

function init() {
  const root = document.documentElement;
  const css = (name, fallback) => getComputedStyle(root).getPropertyValue(name).trim() || fallback;

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 100);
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
  const earthTexture = new THREE.TextureLoader().load('assets/earth-night.jpg?v=0.1.29');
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

  const orbitDefinitions = [
    { radius: 1.55, inclination: 0.32, node: 0.18, speed: 0.22, phase: 0.4 },
    { radius: 1.8, inclination: 0.86, node: 0.72, speed: 0.18, phase: 2.3 },
    { radius: 2.05, inclination: 1.28, node: 1.42, speed: 0.15, phase: 4.1 },
    { radius: 2.3, inclination: 1.72, node: 2.05, speed: 0.12, phase: 5.3 },
  ];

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

  const receiverPoint = latLonToVector(59.92, 10.79, 1.006);
  const receiverNormal = receiverPoint.clone().normalize();

  orbitDefinitions.forEach((definition, index) => {
    const orbitGroup = new THREE.Group();
    orbitGroup.rotation.x = definition.inclination;
    orbitGroup.rotation.y = definition.node;
    scene.add(orbitGroup);

    const ringPoints = [];
    for (let i = 0; i <= 160; i += 1) {
      const angle = (i / 160) * Math.PI * 2;
      ringPoints.push(new THREE.Vector3(Math.cos(angle) * definition.radius, 0, Math.sin(angle) * definition.radius));
    }
    const ringMaterial = new THREE.LineBasicMaterial({
      color: primary,
      transparent: true,
      opacity: 0.22,
    });
    ringMaterials.push(ringMaterial);
    orbitGroup.add(new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints(ringPoints), ringMaterial));

    const satelliteGroup = new THREE.Group();
    const satelliteMaterial = new THREE.MeshStandardMaterial({
      color: primary,
      emissive: primary,
      emissiveIntensity: 1.3,
      roughness: 0.35,
      metalness: 0.2,
    });
    satelliteMaterials.push(satelliteMaterial);
    const satelliteMesh = new THREE.Mesh(new THREE.OctahedronGeometry(0.045, 0), satelliteMaterial);
    satelliteGroup.add(satelliteMesh);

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
      ...definition,
      orbitGroup,
      satelliteGroup,
      line,
      lineGeometry,
      angle: definition.phase,
      world: new THREE.Vector3(),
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
  });

  const receiverGroup = new THREE.Group();
  receiverGroup.position.copy(receiverPoint);
  receiverGroup.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), receiverNormal);
  scene.add(receiverGroup);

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
  scene.add(receiverLabel);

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
    ringMaterials.forEach((material) => {
      material.color.copy(colorPrimary);
      material.opacity = 0.28;
    });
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
    paintReceiverLabel();
    applyStage();
  }

  function applyStage() {
    const lineOpacity = activeStage === 'solve' ? 0.92 : activeStage === 'code5' ? 0.58 : 0.38;
    lineMaterials.forEach((material) => { material.opacity = lineOpacity; });
    const showPackets = activeStage === 'code5';
    packets.forEach((packet) => {
      packet.mesh.visible = showPackets;
      packet.material.opacity = showPackets ? 0.95 : 0;
    });
    covarianceMaterial.opacity = activeStage === 'fix' ? 0.9 : activeStage === 'solve' ? 0.28 : 0.14;
    covariance.scale.setScalar(activeStage === 'fix' ? 1.35 : 1);
    receiverRingMaterial.opacity = activeStage === 'iq' ? 0.35 : 0.9;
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

    satellites.forEach((satellite, index) => {
      satellite.angle += satellite.speed * delta;
      const local = new THREE.Vector3(
        Math.cos(satellite.angle) * satellite.radius,
        0,
        Math.sin(satellite.angle) * satellite.radius,
      );
      satellite.satelliteGroup.position.copy(local);
      satellite.satelliteGroup.rotation.y += 0.8 * delta;
      satellite.orbitGroup.updateMatrixWorld(true);
      satellite.world.copy(local).applyMatrix4(satellite.orbitGroup.matrixWorld);

      const positions = satellite.lineGeometry.attributes.position.array;
      positions[0] = satellite.world.x;
      positions[1] = satellite.world.y;
      positions[2] = satellite.world.z;
      positions[3] = receiverPoint.x;
      positions[4] = receiverPoint.y;
      positions[5] = receiverPoint.z;
      satellite.lineGeometry.attributes.position.needsUpdate = true;
      satellite.lineGeometry.computeBoundingSphere();
    });

    pulses.forEach((pulse) => {
      const satellite = satellites[pulse.satellite];
      const t = (elapsed * 0.18 + pulse.offset) % 1;
      pulse.mesh.position.copy(satellite.world).lerp(receiverPoint, t);
      const fade = Math.sin(Math.PI * t);
      pulse.material.opacity = (activeStage === 'solve' ? 1.0 : 0.72) * fade;
      const scale = 0.6 + 0.5 * fade;
      pulse.mesh.scale.setScalar(scale);
    });

    packets.forEach((packet) => {
      if (!packet.mesh.visible) return;
      const satellite = satellites[packet.satellite];
      const t = (elapsed * 0.22 + packet.offset) % 1;
      packet.mesh.position.copy(satellite.world).lerp(receiverPoint, t);
      packet.mesh.rotation.x += delta * 2.2;
      packet.mesh.rotation.y += delta * 1.7;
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
