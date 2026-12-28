import {tr} from "./i18n.js?v=0.1.105";
import { decodeCatalog, duration, epoch, frame, station, subset, trajectory, update } from "./orbit-data.js?v=0.1.105";

const $ = id => document.getElementById(id);
const dialog = $("globe"), flat = $("orbit-flat"), canvas = $("orbit-canvas");
const ctx = flat.getContext("2d");
const map = new Image();
map.src = "./assets/earth-day.jpg?v=0.1.105";
const toDegrees = 180/Math.PI;
let catalog = subset, state = frame(subset), site, index, path, time, playing;
let renderer, globeMode = false, choseMap = false, preparing = false, loading = false;
let loadingError = "", gpuError = "", raf = 0, previous = 0, lastPaint = 0;
let colors;

function readColors() {
  const css = getComputedStyle(document.documentElement);
  const get = name => css.getPropertyValue(name).trim();
  // Three r160 cannot parse computed color(srgb ...) values. Match --hot in sRGB.
  const high = get("--primary").replace(/[0-9a-f]{2}/gi,
    x=>Math.round(.58*parseInt(x,16)+.42*255).toString(16).padStart(2,"0"));
  colors = {deep:get("--vi-deep"), dot:get("--primary"), high,
    track:get("--accent"), site:get("--vi-planetOnDark"), light:get("--navy")};
  renderer?.theme(colors);
}

function notice() {
  $("orbit-notice").textContent = [gpuError,loadingError].filter(Boolean).join("　");
}

function chooseMode(useGlobe) {
  globeMode = useGlobe && !!renderer;
  flat.hidden = globeMode;
  canvas.hidden = !globeMode;
  $("orbit-sphere").setAttribute("aria-pressed",String(globeMode));
  $("orbit-map").setAttribute("aria-pressed",String(!globeMode));
  $("orbit-focus").hidden = true;
  $("orbit-source").textContent = (site ? tr("使用实验站点，椭球高 ")+site.alt+" m" : tr("全球视图，设置测站后可查看当地仰角和斜距"))+
    tr(" · 历史 TLE 插值回放，不参与定位。仰角只表示几何可见性。")+" "+
    (globeMode ? tr("拖动旋转，滚轮缩放。") : tr("曲线为 80 分钟星下点轨迹。"));
  if (globeMode) renderer.follow();
  draw();
}

function useMap(reason) {
  renderer?.dispose();
  renderer = null;
  gpuError = reason+tr("，已切换到动态地面轨迹。");
  $("orbit-sphere").disabled = true;
  notice();
  chooseMode(false);
}

async function prepareGlobe() {
  if (renderer || gpuError || preparing) return;
  preparing = true;
  try {
    if (!window.WebGLRenderingContext) throw Error("WebGL unavailable");
    const { createGlobe } = await import("./orbit3d.js?v=0.1.105");
    renderer = createGlobe(canvas,map,colors,() => { $("orbit-focus").hidden = false; },draw);
    $("orbit-sphere").disabled = false;
    if (!choseMap && dialog.open) chooseMode(true);
  } catch {
    useMap(tr("三维渲染不可用"));
  } finally { preparing = false; }
}

canvas.addEventListener("webglcontextlost", () => useMap(tr("三维渲染中断")));
$("orbit-sphere").onclick = () => { choseMap = false; chooseMode(true); };
$("orbit-map").onclick = () => { choseMap = true; chooseMode(false); };
$("orbit-focus").onclick = () => { renderer.follow(); $("orbit-focus").hidden = true; draw(); };

function select(i,follow = true) {
  index = i;
  path = trajectory(catalog,index);
  // Keep the selection stable as the larger catalog arrives. Offer the
  // preview tracks plus the eight highest satellites at selection time.
  const menu = $("orbit-object");
  const best = Array.from(state.elevation.keys()).sort((a,b)=>state.elevation[b]-state.elevation[a]).slice(0,8);
  const choices = new Set([index,...best,...subset.names.map(name=>catalog.names.indexOf(name))]);
  menu.replaceChildren(...Array.from(choices,k=>new Option("STARLINK-"+catalog.names[k],k)));
  menu.value = String(index);
  if (follow) {
    renderer?.follow();
    $("orbit-focus").hidden = true;
  }
  draw();
}

async function loadCatalog() {
  if (loading || catalog !== subset) return;
  loading = true;
  loadingError = "";
  notice();
  draw();
  const abort = new AbortController();
  const timer = setTimeout(()=>abort.abort(),60000);
  try {
    const response = await fetch("./data/starlink-sgp4.bin?v=0.1.105",{signal:abort.signal});
    if (!response.ok) throw Error("HTTP "+response.status);
    const full = await decodeCatalog(await response.arrayBuffer());
    const id = catalog.names[index];
    catalog = full;
    state = update(frame(full),full,site,time);
    select(full.names.indexOf(id),false);
  } catch {
    loadingError = tr("完整星历未能载入，保留 12 星预览。重新打开可重试。");
    notice();
  } finally {
    loading = false;
    clearTimeout(timer);
    draw();
  }
}

function setPlaying(value) {
  playing = value;
  $("orbit-play").textContent = value ? tr("暂停") : tr("播放");
  previous = performance.now();
  cancelAnimationFrame(raf);
  if (playing && dialog.open && !document.hidden) raf = requestAnimationFrame(tick);
}

function scrub(seconds) {
  time = seconds;
  previous = performance.now();
  update(state,catalog,site,time);
  draw();
}

function tick(now) {
  if (!dialog.open || !playing || document.hidden) return;
  time += Math.max(0,now-previous)/1000 * Number($("orbit-speed").value);
  previous = now;
  if (time >= duration) {
    setPlaying(false);
    scrub(duration);
    return;
  }
  if (now - lastPaint >= 1000/30) {
    update(state,catalog,site,time);
    draw();
    lastPaint = now;
  }
  raf = requestAnimationFrame(tick);
}

$("orbit-object").onchange = e => select(Number(e.target.value));
$("orbit-best").onclick = () => select(state.highest);
$("orbit-time").oninput = e => { setPlaying(false); scrub(Number(e.target.value)); };
$("orbit-play").onclick = () => {
  if (time >= duration) scrub(0);
  setPlaying(!playing);
};
$("orbit-reset").onclick = () => { scrub(0); select(state.highest); };
dialog.addEventListener("close",()=>{ if (!dialog.open) setPlaying(false); });
document.addEventListener("visibilitychange",()=>{ if (dialog.open) setPlaying(playing); });
window.addEventListener("leosop-theme",()=>{ readColors(); draw(); });
new ResizeObserver(()=>draw()).observe(dialog.querySelector(".orbit-stage"));
map.onload = () => draw();

function draw() {
  if (!dialog.open || !path) return;
  const t = Math.floor(time);
  $("orbit-time").value = String(t);
  $("orbit-elapsed").textContent = Math.floor(t/60)+":"+String(t%60).padStart(2,"0")+" / 80:00";
  $("orbit-utc").textContent = new Date(epoch+1000*time).toISOString().slice(0,19).replace("T"," ")+" UTC";
  $("orbit-total").textContent = "SGP4 · "+state.count.toLocaleString(document.documentElement.lang)+tr(" 星")+
    (catalog === subset ? (loading ? tr(" · 加载完整星历中") : tr(" · 预览")) : "");
  $("orbit-count").textContent = site ? state.visible+tr(" 颗") : "—";
  $("orbit-elevation").textContent = site ? state.elevation[index].toFixed(1)+"°" : "—";
  $("orbit-distance").textContent = site ? state.ranges[index].toFixed(1)+" km" : "—";
  if (globeMode) {
    try { renderer.draw(state,site,index,path); }
    catch { useMap(tr("三维绘制失败")); }
  } else drawMap();
}

function drawMap() {
  const w = flat.clientWidth, h = flat.clientHeight;
  if (!w || !h) return;
  const dpr = Math.min(devicePixelRatio,2);
  if (flat.width !== Math.round(w*dpr) || flat.height !== Math.round(h*dpr)) {
    flat.width = Math.round(w*dpr);
    flat.height = Math.round(h*dpr);
  }
  ctx.setTransform(dpr,0,0,dpr,0,0);
  ctx.clearRect(0,0,w,h);
  const width = Math.min(w,2*h), height = width/2;
  ctx.translate((w-width)/2,(h-height)/2);
  ctx.fillStyle = colors.deep;
  ctx.fillRect(0,0,width,height);
  if (map.naturalWidth) {
    ctx.globalAlpha = .52;
    ctx.drawImage(map,0,0,width,height);
    ctx.globalAlpha = 1;
  }
  ctx.beginPath();
  for (let i=0; i<=12; i++) {
    const v = i*width/12;
    ctx.moveTo(v,0); ctx.lineTo(v,height);
    if(i<=6) {ctx.moveTo(0,v); ctx.lineTo(width,v);}
  }
  ctx.strokeStyle = colors.light;
  ctx.globalAlpha = .2;
  ctx.lineWidth = .8;
  ctx.stroke();
  ctx.globalAlpha = 1;
  const toX = lon => (lon+180)*width/360;
  const toY = lat => (90-lat)*height/180;
  const px = (a,j) => toX(Math.atan2(a[j+1],a[j])*toDegrees);
  const py = (a,j) => toY(Math.atan2(a[j+2],Math.hypot(a[j],a[j+1]))*toDegrees);
  for (const high of [false,true]) {
    const size = high ? 3 : Math.max(1,width/650);
    ctx.fillStyle = high ? colors.high : colors.dot;
    ctx.globalAlpha = high ? 1 : (width < 500 ? .28 : .5);
    for(let i=0; i<state.count; i++) {
      if ((state.elevation[i]>=10) !== high) continue;
      ctx.fillRect(px(state.xyz,i*3)-size/2,py(state.xyz,i*3)-size/2,size,size);
    }
  }
  ctx.globalAlpha = 1;
  ctx.beginPath();
  let lastX, lastY;
  for (let j=0; j<path.length; j+=3) {
    const x = px(path,j), y = py(path,j);
    // Split exactly at the antimeridian instead of drawing across the map.
    if (j && Math.abs(x-lastX)>width/2) {
      const edge = x<lastX ? width : 0;
      const cut = lastY + (y-lastY)*(edge-lastX)/(x + 2*edge - width - lastX);
      ctx.lineTo(edge,cut);
      ctx.moveTo(width-edge,cut);
    }
    ctx.lineTo(x,y);
    lastX = x; lastY = y;
  }
  ctx.strokeStyle = colors.deep;
  ctx.lineWidth = 4;
  ctx.stroke();
  ctx.strokeStyle = colors.track;
  ctx.lineWidth = 2;
  ctx.stroke();
  function mark(x,y,color,size) {
    ctx.beginPath();
    ctx.arc(x,y,size,0,Math.PI*2);
    ctx.fillStyle = color;
    ctx.fill();
    ctx.strokeStyle = colors.light;
    ctx.lineWidth = 1.5;
    ctx.stroke();
  }
  if (site) mark(toX(site.lon),toY(site.lat),colors.site,8);
  mark(px(state.xyz,index*3),py(state.xyz,index*3),colors.track,6);
}

export function setStation(coords) {
  site = coords ? station(...coords) : null;
  $("orbit-best").disabled = !site;
  for (const key of document.querySelectorAll(".orbit-legend span:not(:nth-child(2))")) key.hidden = !site;
  $("orbit-site").textContent = site ? site.lat.toFixed(2)+"°, "+site.lon.toFixed(2)+"°" : tr("尚未定位");
  update(state,catalog,site,time);
  select(state.highest);
  chooseMode(!choseMap && !!renderer);
}

export function openOrbit(coords) {
  $("orbit-view").hidden = false;
  readColors();
  time = 0;
  setStation(coords);
  setPlaying(!matchMedia("(prefers-reduced-motion: reduce)").matches);
  loadCatalog();
  prepareGlobe();
}
