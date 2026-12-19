import * as THREE from './three.module.min.js?v=0.1.61';

const stage = document.querySelector('.orbit-stage');
const canvas = document.getElementById('orbit-canvas');

// The globe shows a propagated TLE orbit and a fixed demo station.
// It does not replay a measured capture or a position solution.
const DEMO_STATION = { lat: 59.92, lon: 10.79 };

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

  const earthUniforms = {
    dayMap: { value: null },
    rimColor: { value: new THREE.Color(css('--primary', '#007BFF')) },
  };
  const earthMaterial = new THREE.ShaderMaterial({
    uniforms: earthUniforms,
    vertexShader: `
      varying vec2 vUv;
      varying vec3 vNormalView;
      void main() {
        vUv = uv;
        vNormalView = normalize(normalMatrix * normal);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform sampler2D dayMap;
      uniform vec3 rimColor;
      varying vec2 vUv;
      varying vec3 vNormalView;

      void main() {
        vec3 N = normalize(vNormalView);
        vec3 L = normalize(vec3(0.35, 0.42, 0.84));
        float ndl = dot(N, L);
        float light = mix(0.34, 1.12, smoothstep(-0.35, 0.55, ndl));

        vec3 day = texture2D(dayMap, vUv).rgb;
        float luma = dot(day, vec3(0.299, 0.587, 0.114));
        vec3 color = day * light;

        float lonDeg = vUv.x * 360.0 - 180.0;
        float latDeg = (vUv.y - 0.5) * 180.0;
        float dLon = abs(mod(lonDeg + 15.0, 30.0) - 15.0);
        float dLat = abs(mod(latDeg + 15.0, 30.0) - 15.0);
        float grid = max(
          1.0 - smoothstep(0.0, fwidth(lonDeg) * 0.85, dLon),
          1.0 - smoothstep(0.0, fwidth(latDeg) * 0.85, dLat)
        );
        float pole = smoothstep(70.0, 86.0, abs(latDeg));
        float equator = 1.0 - smoothstep(0.0, fwidth(latDeg) * 1.15, abs(latDeg));
        float meridian = 1.0 - smoothstep(0.0, fwidth(lonDeg) * 1.15, abs(lonDeg));
        color = mix(color, vec3(0.75, 0.9, 1.0), grid * 0.22 * (1.0 - pole));
        color = mix(color, vec3(0.9, 0.96, 1.0), max(equator, meridian) * 0.38);

        float ocean = 1.0 - smoothstep(0.05, 0.18, luma);
        vec3 H = normalize(L + vec3(0.0, 0.0, 1.0));
        float spec = pow(max(dot(N, H), 0.0), 80.0) * ocean * smoothstep(0.15, 0.6, ndl);
        color += spec * 0.28;

        float fres = pow(1.0 - clamp(N.z, 0.0, 1.0), 3.2);
        color += rimColor * fres * 0.38;

        gl_FragColor = vec4(color, 1.0);
      }
    `,
  });
  const earth = new THREE.Mesh(new THREE.SphereGeometry(1, 128, 128), earthMaterial);
  earthGroup.add(earth);
  // NASA public-domain land/ocean/ice map. A drawing of the Earth, not a measurement.
  const earthTexture = new THREE.TextureLoader().load('assets/earth-day.jpg?v=0.1.61');
  earthTexture.anisotropy = renderer.capabilities.getMaxAnisotropy();
  earthTexture.wrapS = THREE.RepeatWrapping;
  earthTexture.minFilter = THREE.LinearMipmapLinearFilter;
  earthUniforms.dayMap.value = earthTexture;

  const atmosphereUniforms = {
    rimColor: earthUniforms.rimColor,
  };
  const atmosphereMaterial = new THREE.ShaderMaterial({
    uniforms: atmosphereUniforms,
    transparent: true,
    depthWrite: false,
    side: THREE.BackSide,
    blending: THREE.CustomBlending,
    blendSrc: THREE.SrcAlphaFactor,
    blendDst: THREE.OneFactor,
    vertexShader: `
      varying vec3 vNormalView;
      void main() {
        vNormalView = normalize(normalMatrix * normal);
        gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
      }
    `,
    fragmentShader: `
      uniform vec3 rimColor;
      varying vec3 vNormalView;
      void main() {
        float facing = abs(normalize(vNormalView).z);
        float rim = pow(clamp(1.0 - facing, 0.0, 1.0), 4.2);
        gl_FragColor = vec4(rimColor, rim * 0.55);
      }
    `,
  });
  const atmosphere = new THREE.Mesh(new THREE.SphereGeometry(1.045, 96, 96), atmosphereMaterial);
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

  const TIME_SCALE = 24;
  const dotCanvas = document.createElement('canvas');
  dotCanvas.width = 32;
  dotCanvas.height = 32;
  const dotContext = dotCanvas.getContext('2d');
  dotContext.fillStyle = '#ffffff';
  dotContext.beginPath();
  dotContext.arc(16, 16, 13, 0, Math.PI * 2);
  dotContext.fill();
  const dotTexture = new THREE.CanvasTexture(dotCanvas);
  const constellationMaterial = new THREE.PointsMaterial({
    color: primary,
    map: dotTexture,
    size: 2.4,
    sizeAttenuation: false,
    transparent: true,
    opacity: 1,
    depthWrite: false,
    depthTest: true,
  });
  const constellationGeometry = new THREE.BufferGeometry();
  constellationGeometry.setAttribute('position', new THREE.Float32BufferAttribute([0, 0, 0], 3));
  constellationGeometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 2);
  const constellation = new THREE.Points(constellationGeometry, constellationMaterial);
  constellation.frustumCulled = false;
  constellation.renderOrder = 2;
  scene.add(constellation);
  let catalog = null;

  function readCatalog(buffer) {
    const view = new DataView(buffer);
    const magic = String.fromCharCode(
      view.getUint8(0), view.getUint8(1), view.getUint8(2), view.getUint8(3),
    );
    if (magic !== 'LSGP' || view.getUint16(4, true) !== 1) {
      throw new Error('SGP4 catalog header');
    }
    const samples = view.getUint16(6, true);
    const count = view.getUint32(8, true);
    earthGroup.rotation.y = view.getFloat64(12, true);
    const epochMs = Number(view.getBigInt64(20, true));
    const periods = new Float32Array(buffer, 28, count);
    const tracks = new Float32Array(buffer, 28 + count * 4, count * samples * 3);
    const draw = new Float32Array(count * 3);
    const attribute = new THREE.BufferAttribute(draw, 3);
    attribute.setUsage(THREE.DynamicDrawUsage);
    constellationGeometry.setAttribute('position', attribute);
    constellationGeometry.setDrawRange(0, count);
    constellationGeometry.boundingSphere = new THREE.Sphere(new THREE.Vector3(), 2);
    catalog = { samples, count, periods, tracks };
    const day = new Date(epochMs).toISOString().slice(0, 10);
    tleBadge.textContent = 'TLE ' + count + ' · ' + day + ' · SGP4 · ' + TIME_SCALE + '× · 传播轨道';
    if (consoleLabels[1]) {
      consoleLabels[1].value = count + ' SAT · SGP4';
      paintConsoleLabel(consoleLabels[1], '#F8FAFC', '#C7D0DB');
    }
    updateCatalog(0);
  }

  function updateCatalog(simSeconds) {
    if (!catalog) return;
    const { samples, count, periods, tracks } = catalog;
    const pos = constellationGeometry.attributes.position.array;
    const scale = 1 / 6_371_000;
    const span = samples - 1;
    for (let i = 0; i < count; i += 1) {
      let phase = (simSeconds / periods[i]) % 1;
      if (phase < 0) phase += 1;
      const along = phase * span;
      let i0 = Math.floor(along);
      if (i0 >= span) i0 = span - 1;
      const u = along - i0;
      const a = (i * samples + i0) * 3;
      const b = a + 3;
      const x = tracks[a] + (tracks[b] - tracks[a]) * u;
      const y = tracks[a + 1] + (tracks[b + 1] - tracks[a + 1]) * u;
      const z = tracks[a + 2] + (tracks[b + 2] - tracks[a + 2]) * u;
      const o = i * 3;
      pos[o] = x * scale;
      pos[o + 1] = z * scale;
      pos[o + 2] = -y * scale;
    }
    constellationGeometry.attributes.position.needsUpdate = true;
  }

  const tleBadge = document.createElement('span');
  tleBadge.className = 'orbit-tle';
  tleBadge.textContent = 'TLE LOADING';
  const orbitStatus = document.querySelector('.orbit-status');
  if (orbitStatus) orbitStatus.appendChild(tleBadge);

  fetch('data/starlink-sgp4.bin?v=0.1.61')
    .then((response) => {
      if (!response.ok) throw new Error('TLE catalog HTTP ' + response.status);
      return response.arrayBuffer();
    })
    .then((buffer) => readCatalog(buffer))
    .catch(() => {
      tleBadge.textContent = 'TLE OFFLINE';
    });


  const receiverPoint = latLonToVector(DEMO_STATION.lat, DEMO_STATION.lon, 1.006);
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
    context.fillText('SIM', 128, 64);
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

  function paintConsoleTitle() {
    const context = consoleTitleCanvas.getContext('2d');
    context.clearRect(0, 0, 512, 96);
    context.font = '700 32px Consolas, monospace';
    context.textAlign = 'left';
    context.textBaseline = 'middle';
    context.fillStyle = css('--accent', '#F4F764');
    context.fillText('SIM SCENE', 16, 36);
    context.font = '500 22px Consolas, monospace';
    context.fillStyle = css('--muted', '#B1B7BD');
    context.fillText('NOT A MEASURED FIX', 16, 72);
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

  const consoleDefinitions = [
    { title: 'STATION', value: 'DEMO ' + DEMO_STATION.lat.toFixed(2) + 'N ' + DEMO_STATION.lon.toFixed(2) + 'E' },
    { title: 'ORBIT', value: 'TLE PROPAGATION' },
    { title: 'LINK', value: 'SCHEMATIC, NOT A LOS' },
    { title: 'RESULT', value: 'NO FIX ON THIS VIEW' },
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

  const stageLabel = document.getElementById('orbit-stage-label');
  const stageLabels = {
    iq: '示意 · 观测',
    code5: '示意 · 广播状态',
    solve: '示意 · 正规方程',
    fix: '示意 · 形式协方差',
  };
  const stageButtons = [...document.querySelectorAll('.orbit-step')];
  let activeStage = 'iq';

  let userLockedStage = document.body.classList.contains("instrument");
  function setStage(name) {
    activeStage = name;
    if (stageLabel) stageLabel.textContent = stageLabels[name];
    document.querySelectorAll("[data-eq]").forEach((row) => {
      row.classList.toggle("is-hot", row.dataset.eq === name);
    });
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
    consoleGroup.visible = !document.body.classList.contains("instrument") && width > 760;
    consoleGroup.position.x = camera.aspect > 1.45 ? 1.15 : 0.82;
  }
  resize();
  if (window.ResizeObserver) new ResizeObserver(resize).observe(stage);
  window.addEventListener('resize', resize);

  function applyColors() {
    const colorPrimary = new THREE.Color(css('--primary', '#007BFF'));
    const colorAccent = new THREE.Color(css('--accent', '#F4F764'));
    const colorDeep = new THREE.Color(css('--dark', '#0D1721'));

    earthUniforms.rimColor.value.copy(colorPrimary);
    constellationMaterial.color.copy(colorPrimary);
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
    if (!stage.getClientRects().length) {
      requestAnimationFrame(animate);
      return;
    }
    const delta = Math.min(clock.getDelta(), 0.05);
    elapsed += delta;

    if (!dragging && performance.now() > resumeAt) {
      targetTheta += 0.06 * delta;
      cameraTheta += (targetTheta - cameraTheta) * 0.04;
    }
    updateCamera();
    earthGroup.updateMatrixWorld(true);
    receiverWorld.copy(receiverPoint).applyMatrix4(earthGroup.matrixWorld);

    updateCatalog(elapsed * TIME_SCALE);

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

