// Browser display only. See src/orbit/display_catalog.rs for LSGP v1.
import { epoch, gmst, ids, preview, samples } from "./data/orbit-preview.js?v=0.1.98";
export { epoch };
export const duration = 4800; // Below the shortest sampled revolution. Never stitch two passes.
export const earthKm = 6371;
const rad = Math.PI / 180;
const stride = samples * 3;

export const subset = {
  names: preview.map(([i]) => ids[i]),
  periods: preview.map(row => row[1]),
  tracks: Float32Array.from(preview.flatMap(row => row[2])),
};

export async function decodeCatalog(buffer) {
  const view = new DataView(buffer);
  if (buffer.byteLength !== 28 + 4 * ids.length * (1 + stride) ||
      view.getUint32(0) !== 0x4c534750 || view.getUint16(4,true) !== 1 ||
      view.getUint16(6,true) !== samples || view.getUint32(8,true) !== ids.length ||
      view.getFloat64(12,true) !== gmst || Number(view.getBigInt64(20,true)) !== epoch) {
    throw Error("星历版本或长度不匹配");
  }
  // v1 stores positions in catalog order without IDs. Refuse a different ordering.
  if (globalThis.crypto?.subtle) {
    const hash = new Uint8Array(await crypto.subtle.digest("SHA-256",buffer));
    const hex = Array.from(hash, x=>x.toString(16).padStart(2,"0")).join("");
    if (hex !== "68a85420cf051aa189ce111ab02d8a8df7c27329cd326b1aa8dae6f0f00a3cd6") {
      throw Error("星历校验失败");
    }
  }
  const periods = new Float32Array(buffer,28,ids.length);
  const tracks = new Float32Array(buffer,28 + ids.length * 4);
  if (!periods.every(p => p > duration && Number.isFinite(p))) throw Error("轨道周期无效");
  return { names:ids, periods, tracks };
}

// Four consecutive TEME samples, one-sided near both endpoints. Rotate at the
// interpolated time (GMST at epoch + sidereal rate), then convert metres to km.
function position(catalog, i, time, cos, sin, out, offset) {
  const f = time * (samples - 1) / catalog.periods[i];
  const j = Math.max(0, Math.min(samples - 4, Math.floor(f) - 1));
  const u = f - j, p = i * stride + 3 * j, a = catalog.tracks;
  const w0 = -(u-1)*(u-2)*(u-3)/6000, w1 = u*(u-2)*(u-3)/2000;
  const w2 = -u*(u-1)*(u-3)/2000, w3 = u*(u-1)*(u-2)/6000;
  const x = a[p]*w0 + a[p+3]*w1 + a[p+6]*w2 + a[p+9]*w3;
  const y = a[p+1]*w0 + a[p+4]*w1 + a[p+7]*w2 + a[p+10]*w3;
  out[offset] = x*cos + y*sin;
  out[offset+1] = y*cos - x*sin;
  out[offset+2] = a[p+2]*w0 + a[p+5]*w1 + a[p+8]*w2 + a[p+11]*w3;
}

const rotation = time => gmst + 7.2921158553e-5*time;
export function trajectory(catalog, index) {
  const path = new Float64Array(3 * (duration/20 + 1));
  for (let t = 0; t <= duration; t += 20) {
    const angle = rotation(t);
    position(catalog,index,t,Math.cos(angle),Math.sin(angle),path,3*t/20);
  }
  return path;
}

export function station(lat, lon, alt) {
  const phi = lat*rad, lambda = lon*rad, h = alt/1000;
  const e2 = 0.0066943799901413165;
  const n = 6378.137 / Math.sqrt(1 - e2 * Math.sin(phi)**2);
  const up = [Math.cos(phi)*Math.cos(lambda),Math.cos(phi)*Math.sin(lambda),Math.sin(phi)];
  return {lat,lon,alt,up,xyz:[(n+h)*up[0],(n+h)*up[1],(n*(1-e2)+h)*up[2]]};
}

export function frame(catalog) {
  const count = catalog.names.length;
  return {xyz:new Float64Array(3*count), ranges:new Float64Array(count),
    elevation:new Float64Array(count), count, visible:0, highest:0};
}

export function update(state,catalog,site,time) {
  const angle = rotation(time), cos = Math.cos(angle), sin = Math.sin(angle);
  const {xyz,ranges,elevation} = state;
  state.visible = state.highest = 0;
  for (let i=0; i<state.count; i++) {
    const j = 3*i;
    position(catalog,i,time,cos,sin,xyz,j);
    if (!site) {
      ranges[i] = elevation[i] = NaN;
      continue;
    }
    const x = xyz[j]-site.xyz[0], y = xyz[j+1]-site.xyz[1], z = xyz[j+2]-site.xyz[2];
    ranges[i] = Math.sqrt(x*x+y*y+z*z);
    const vertical = (x*site.up[0]+y*site.up[1]+z*site.up[2])/ranges[i];
    elevation[i] = Math.asin(Math.min(1,Math.max(-1,vertical)))/rad;
    if (elevation[i] >= 10) state.visible++;
    if (elevation[i] > elevation[state.highest]) state.highest = i;
  }
  return state;
}
