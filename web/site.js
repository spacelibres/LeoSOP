import {tr} from "./i18n.js?v=0.1.105";
import {loadWasm} from "./wasm.js?v=0.1.105";

// Only the IP provider sees the lookup request. Fetch one same-origin
// ETOPO tile for automatic estimates. Manual and archive sites stay local.
function coordinate(value, limit) {
  if (typeof value === "string" && value.trim()) value = Number(value);
  if (!Number.isFinite(value) || Math.abs(value) > limit) throw Error("Invalid IP location");
  return value;
}

export async function locateIP(signal) {
  const response = await fetch("https://get.geojs.io/v1/ip/geo.json", {
    signal, credentials:"omit", referrerPolicy:"no-referrer", cache:"no-store", redirect:"error"
  });
  if (!response.ok) throw Error("IP lookup failed");
  const data = await response.json();
  const place = [data.city,data.region,data.country].find(s => typeof s === "string" && s.trim());
  return {
    lat:coordinate(data.latitude,90), lon:coordinate(data.longitude,180),
    place:place?.trim().slice(0,48),
    radius:Number.isFinite(data.accuracy) && data.accuracy > 0 ? data.accuracy : null
  };
}

export async function heightAt(lat, lon, signal, wasm = null) {
  wasm ??= await loadWasm();
  const name = wasm.relief_tile(lat,lon);
  const response = await fetch("./data/relief/"+name,{signal});
  if (!response.ok) throw Error("Relief unavailable");
  return wasm.relief_height(lat,lon,new Uint8Array(await response.arrayBuffer()));
}

// The module is shared with the globe. Stop waiting on a cancelled lookup
// without cancelling another view's initialization.
async function waitForStep(job, task, ms) {
  const timeout = setTimeout(()=>job.abort(), ms);
  let stop;
  const cancelled = new Promise((_,reject)=>{
    stop = ()=>reject(Error("Station lookup interrupted"));
    job.signal.addEventListener("abort",stop,{once:true});
    if (job.signal.aborted) stop();
  });
  try {
    return await Promise.race([task,cancelled]);
  } finally {
    clearTimeout(timeout);
    job.signal.removeEventListener("abort",stop);
  }
}

export function bindSite({start, ready, changed, failed}) {
  const $ = id => document.getElementById(id);
  const panel = $("site"), refresh = $("site-refresh");
  const keys = ["lat","lon","alt"];
  const inputs = keys.map(k=>$("rover-"+k));
  let pending, source = {};
  const read = () => inputs.every(input=>input.validity.valid) ? inputs.map(i=>i.valueAsNumber) : null;
  const localEdits = new Set();
  for (const input of document.querySelectorAll("#toolbox [data-field]")) {
    if (keys.includes(input.dataset.field)) input.addEventListener("input",()=>localEdits.add(input));
  }

  function sync(automatic = false) {
    const coords = read();
    const label = source.kind === "unknown" ? tr("位置未知") : source.kind === "ip" ? tr("IP 估算") : source.kind === "archive" ? tr("基准复跑") : tr("手动设置");
    $("site-origin").textContent = label + (source.place ? " · "+source.place : "");
    const summary = coords ? coords[0].toFixed(3)+"°, "+coords[1].toFixed(3)+"° · "+Number(coords[2].toFixed(1))+" m" : tr("请补全测站坐标");
    $("site-summary").textContent = summary;
    $("site-note").textContent = source.kind === "ip"
      ? (source.radius ? tr("IP 估计半径 ")+source.radius+" km"+tr("。") : tr("IP 仅估计大致区域。"))+" "+
        (!coords ? tr("请填写椭球高。") : source.sea ? tr("地形不高于海平面，按海平面估算椭球高。") : tr("椭球高由地形估算，不含楼层和天线高度。"))
      : source.kind === "archive" ? tr("使用归档坐标，便于复现实验。") : tr("请核对经纬度和对应的 WGS84 椭球高。");
    $("tool-site").textContent = tr("实验站点 · ")+label+" · "+summary;
    if (!automatic) localEdits.clear();
    for (const key of keys) {
      for (const input of document.querySelectorAll('#toolbox [data-field="'+key+'"]')) {
        if (!localEdits.has(input)) input.value = $("rover-"+key).value;
      }
    }
    changed(coords);
  }

  function cancel() {
    pending?.abort();
    pending = null;
    refresh.disabled = $("btn-locate").disabled = false;
    $("site-error").textContent = "";
  }

  function restore(info = {kind:"archive"}) {
    cancel();
    source = info ?? {kind:"manual"};
    sync();
  }

  panel.addEventListener("input",()=>restore({kind:"manual"}));

  async function locate() {
    cancel();
    const keep = read();
    localEdits.clear();
    const job = pending = new AbortController();
    refresh.disabled = $("btn-locate").disabled = true;
    $("site-origin").textContent = tr("正在按 IP 定位…");
    $("site-summary").textContent = tr("获取经纬度和地形高度");
    $("site-note").textContent = tr("可直接填写坐标，停止自动获取。");
    start();
    let ip, terrain, wasm;
    // A slow first download must not consume either HTTP lookup's budget.
    const module = loadWasm().catch(()=>null);
    try {
      ip = await waitForStep(job,locateIP(job.signal),8000);
      if (pending !== job) return;
      $("site-summary").textContent = tr("已获取经纬度，正在加载高程模块…");
      wasm = await waitForStep(job,module,30000);
      if (pending !== job) return;
      if (!wasm) throw Error("WASM unavailable");
      $("site-summary").textContent = tr("正在读取当地地形…");
      terrain = await waitForStep(job,heightAt(ip.lat,ip.lon,job.signal,wasm),8000);
    } catch {
      // Preserve a valid previous site on refresh failure.
    }
    if (pending !== job) return;
    cancel();
    if (ip && (terrain || !keep)) {
      inputs[0].value = ip.lat;
      inputs[1].value = ip.lon;
      inputs[2].value = terrain?.alt ?? "";
      source = {kind:"ip", place:ip.place, radius:ip.radius, sea:terrain?.sea};
    }
    if (!keep && !ip) source = {kind:"unknown"};
    sync(true);
    if (terrain) return ready();
    panel.open = true;
    const message = (!ip ? tr("未能获取 IP 位置。") : !wasm ? tr("计算模块载入失败。") : tr("未能读取地形高度。"))+" "+
      (keep ? tr("已保留原坐标，可重新运行。") : ip ? tr("请补填椭球高或重试。") : tr("请填写坐标或重试。"));
    $("site-error").textContent = message;
    failed(message);
  }
  refresh.onclick = locate;
  return {read, restore, locate, source:()=>source};
}
