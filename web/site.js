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

export async function heightAt(lat, lon, signal) {
  // Pixel-is-area grid, north to south, 12 samples per degree. Both
  // representations of the date line use the same cell.
  const y = Math.min(2159,Math.floor((90-coordinate(lat,90))*12));
  const x = Math.floor((180+coordinate(lon,180))*12) % 4320;
  const side = 360;
  const name = "r"+Math.floor(y/side)+"-c"+Math.floor(x/side)+".i16";
  const response = await fetch("./data/relief/"+name,{signal});
  if (!response.ok) throw Error("Relief unavailable");
  const bytes = await response.arrayBuffer();
  if (bytes.byteLength !== side*side*2) throw Error("Invalid relief tile");
  const raw = new DataView(bytes).getInt16(((y%side)*side+(x%side))*2,true);
  const sea = raw < -5000;
  const alt = sea ? raw+10000 : raw;
  if (alt < -150 || alt > (sea ? 150 : 9000)) throw Error("Invalid relief sample");
  return {alt,sea};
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
    const label = source.kind === "unknown" ? "位置未知" : source.kind === "ip" ? "IP 估算" : source.kind === "archive" ? "基准复跑" : "手动设置";
    $("site-origin").textContent = label + (source.place ? " · "+source.place : "");
    const summary = coords ? coords[0].toFixed(3)+"°, "+coords[1].toFixed(3)+"° · "+Number(coords[2].toFixed(1))+" m" : "请补全测站坐标";
    $("site-summary").textContent = summary;
    $("site-note").textContent = source.kind === "ip"
      ? (source.radius ? "IP 估计半径 "+source.radius+" km。" : "IP 仅估计大致区域。")+
        (!coords ? "请填写椭球高。" : source.sea ? "地形不高于海平面，按海平面估算椭球高。" : "椭球高由地形估算，不含楼层和天线高度。")
      : source.kind === "archive" ? "使用归档坐标，便于复现实验。" : "请核对经纬度和对应的 WGS84 椭球高。";
    $("tool-site").textContent = "实验站点 · "+label+" · "+summary;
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
    $("site-origin").textContent = "正在按 IP 定位…";
    $("site-summary").textContent = "获取经纬度和地形高度";
    $("site-note").textContent = "可直接填写坐标，停止自动获取。";
    start();
    let ip, terrain;
    const timer = setTimeout(()=>job.abort(),8000);
    try {
      ip = await locateIP(job.signal);
      terrain = await heightAt(ip.lat,ip.lon,job.signal);
    } catch {
      // Preserve a valid previous site on refresh failure.
    } finally {
      clearTimeout(timer);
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
    const message = (ip ? "未能读取地形高度。" : "未能获取 IP 位置。")+
      (keep ? "已保留原坐标，可重新运行。" : ip ? "请补填椭球高或重试。" : "请填写坐标或重试。");
    $("site-error").textContent = message;
    failed(message);
  }
  refresh.onclick = locate;
  return {read, restore, locate, source:()=>source};
}
