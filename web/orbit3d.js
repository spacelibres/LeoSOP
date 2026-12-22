import * as THREE from "./three.module.min.js?v=0.1.101";
import { earthKm } from "./orbit-data.js?v=0.1.101";

// ECEF kilometres -> Three.js globe with Y north and longitude zero along X.
function vector(a,i=0) {
  return new THREE.Vector3(a[i],a[i+2],-a[i+1]).divideScalar(earthKm);
}

export function createGlobe(canvas,image,colors,detach,redraw) {
  const options = {alpha:true,antialias:true};
  const context = canvas.getContext("webgl2",options) || canvas.getContext("webgl",options);
  if (!context) throw Error("WebGL unavailable");
  const renderer = new THREE.WebGLRenderer({canvas,context,...options});
  renderer.setPixelRatio(Math.min(devicePixelRatio,2));
  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42,1,.1,40);
  const sphere = (size,material,segments=24) => {
    const mesh = new THREE.Mesh(new THREE.SphereGeometry(size,segments,segments),material);
    scene.add(mesh);
    return mesh;
  };
  const earth = sphere(1,new THREE.MeshBasicMaterial(),96);
  const texture = new THREE.Texture(image);
  texture.colorSpace = THREE.SRGBColorSpace;
  texture.anisotropy = Math.min(4,renderer.capabilities.getMaxAnisotropy());
  const grid = [];
  const surface = (lon,lat) => new THREE.Vector3(Math.cos(lon)*Math.cos(lat),
    Math.sin(lat),-Math.sin(lon)*Math.cos(lat)).multiplyScalar(1.002);
  const deg = Math.PI/180;
  for (let lat=-60; lat<=60; lat+=30) {
    for (let j=0; j<360; j+=2) grid.push(surface(j*deg,lat*deg),surface((j+2)*deg,lat*deg));
  }
  for (let lon=0; lon<360; lon+=30) {
    for (let j=-90; j<90; j+=2) grid.push(surface(lon*deg,j*deg),surface(lon*deg,(j+2)*deg));
  }
  const gridMaterial = new THREE.LineBasicMaterial({transparent:true,opacity:.24});
  scene.add(new THREE.LineSegments(new THREE.BufferGeometry().setFromPoints(grid),gridMaterial));

  const pathMaterial = new THREE.MeshBasicMaterial();
  const satellite = sphere(.027,pathMaterial);
  const station = sphere(.019,new THREE.MeshBasicMaterial());
  const halo = new THREE.Sprite(new THREE.SpriteMaterial({transparent:true,depthWrite:false}));
  const dot = document.createElement("canvas");
  dot.width = dot.height = 64;
  const ctx = dot.getContext("2d");
  const glow = ctx.createRadialGradient(32,32,4,32,32,32);
  glow.addColorStop(0,"white");
  glow.addColorStop(1,"transparent");
  ctx.fillStyle = glow;
  ctx.fillRect(0,0,64,64);
  halo.material.map = new THREE.CanvasTexture(dot);
  halo.scale.setScalar(.17);
  scene.add(halo);
  const geometry = new THREE.BufferGeometry();
  const cloud = new THREE.Points(geometry,new THREE.PointsMaterial({
    size:2.2, sizeAttenuation:false, vertexColors:true, transparent:true, opacity:.82, depthWrite:false,
  }));
  cloud.frustumCulled = false;
  scene.add(cloud);
  const base = new THREE.Color(), high = new THREE.Color();
  function theme(palette) {
    base.set(palette.dot);
    high.set(palette.high);
    gridMaterial.color.set(palette.light);
    station.material.color.set(palette.site);
    halo.material.color.set(palette.track);
    pathMaterial.color.set(palette.track);
    earth.material.color.set(earth.material.map ? 0xb8b8b8 : palette.deep);
  }
  theme(colors);

  let line, lastPath, width, height, lon=0, lat=0, zoom=1, follow=true, pointer;
  let firstFrame = true;
  function draw(state,site,index,path) {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    if (w!==width || h!==height) {
      width=w; height=h;
      renderer.setSize(w,h,false);
      camera.aspect=w/h;
      camera.updateProjectionMatrix();
    }
    if (!earth.material.map && image.naturalWidth) {
      texture.needsUpdate = true;
      earth.material.map = texture;
      earth.material.color.set(0xb8b8b8);
      earth.material.needsUpdate = true;
    }
    if (path !== lastPath) {
      lastPath = path;
      if (line) { scene.remove(line); line.geometry.dispose(); }
      const points = [];
      for (let j=0; j<path.length; j+=3) points.push(vector(path,j));
      const curve = new THREE.CatmullRomCurve3(points);
      line = new THREE.Mesh(new THREE.TubeGeometry(curve,360,.004,6,false),pathMaterial);
      scene.add(line);
    }
    station.visible = !!site;
    if (site) station.position.copy(vector(site.xyz)).normalize().multiplyScalar(1.009);
    satellite.position.copy(vector(state.xyz,3*index));
    halo.position.copy(satellite.position);
    if (geometry.attributes.position?.count !== state.count) {
      geometry.dispose();
      for (const key of ["position","color"]) {
        const attr = new THREE.BufferAttribute(new Float32Array(state.xyz.length),3);
        geometry.setAttribute(key,attr.setUsage(THREE.DynamicDrawUsage));
      }
    }
    const {position,color} = geometry.attributes;
    for (let i=0; i<state.count; i++) {
      const j = 3*i;
      position.setXYZ(i,state.xyz[j]/earthKm,state.xyz[j+2]/earthKm,-state.xyz[j+1]/earthKm);
      const c = state.elevation[i]>=10 ? high : base;
      color.setXYZ(i,c.r,c.g,c.b);
    }
    position.needsUpdate = color.needsUpdate = true;
    if (follow) {
      const p = satellite.position;
      lon = Math.atan2(-p.z,p.x);
      lat = Math.atan2(p.y,Math.hypot(p.x,p.z));
    }
    const distance = Math.max(1.65,(.45 + 3.25/Math.min(1,camera.aspect))/zoom);
    camera.position.copy(surface(lon,lat)).setLength(distance);
    camera.lookAt(0,0,0);
    renderer.render(scene,camera);
    if (firstFrame) {
      // Some drivers return a context but render a transparent frame. At the
      // initial camera position the opaque Earth must cover the central pixel.
      const pixel = new Uint8Array(4);
      context.readPixels(canvas.width>>1,canvas.height>>1,1,1,context.RGBA,context.UNSIGNED_BYTE,pixel);
      if (!pixel[3]) throw Error("Empty frame");
      firstFrame = false;
    }
  }

  canvas.onpointerdown = e => {
    canvas.setPointerCapture(e.pointerId);
    pointer = {id:e.pointerId,x:e.clientX,y:e.clientY};
  };
  canvas.onpointermove = e => {
    if (pointer?.id !== e.pointerId) return;
    follow = false;
    lon -= (e.clientX-pointer.x)*.005/zoom;
    lat = THREE.MathUtils.clamp(lat+(e.clientY-pointer.y)*.005/zoom,-1.55,1.55);
    pointer.x=e.clientX; pointer.y=e.clientY;
    detach();
    redraw();
  };
  canvas.onlostpointercapture = () => { pointer=null; };
  canvas.onwheel = e => {
    e.preventDefault();
    zoom = THREE.MathUtils.clamp(zoom*Math.exp(-.001*e.deltaY),.65,2.2);
    detach();
    redraw();
  };
  return {
    draw,theme,
    follow() { follow=true; zoom=1; },
    dispose() {
      scene.traverse(obj=>{ obj.geometry?.dispose(); obj.material?.dispose(); });
      texture.dispose();
      halo.material.map.dispose();
      renderer.dispose();
      canvas.onpointerdown=canvas.onpointermove=canvas.onlostpointercapture=canvas.onwheel=null;
    },
  };
}
