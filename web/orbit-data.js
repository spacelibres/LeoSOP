import {tr} from "./i18n.js?v=0.1.105";
// Browser adapter for the shared Rust LSGP replay engine.
import { epoch, gmst, ids, preview, samples } from "./data/orbit-preview.js?v=0.1.105";
import { loadWasm } from "./wasm.js?v=0.1.105";

const { OrbitReplay, station_xyz_km } = await loadWasm();
export { epoch };
export const duration = OrbitReplay.duration();
export const earthKm = 6371;
export const subset = {
  names: preview.map(([i]) => ids[i]),
  replay: new OrbitReplay(epoch,gmst,samples,Float32Array.from(preview,row=>row[1]),
    Float32Array.from(preview.flatMap(row=>row[2])))
};

export async function decodeCatalog(buffer) {
  // v1 stores tracks in catalog order without IDs. Check the pinned ordering.
  if (globalThis.crypto?.subtle) {
    const hash = new Uint8Array(await crypto.subtle.digest("SHA-256",buffer));
    const hex = Array.from(hash, x=>x.toString(16).padStart(2,"0")).join("");
    if (hex !== "68a85420cf051aa189ce111ab02d8a8df7c27329cd326b1aa8dae6f0f00a3cd6") {
      throw Error(tr("星历校验失败"));
    }
  }
  return {names:ids, replay:OrbitReplay.decode(new Uint8Array(buffer),epoch,gmst,samples,ids.length)};
}

export function trajectory(catalog,index) {
  return catalog.replay.trajectory(index);
}

export function station(lat,lon,alt) {
  return {lat,lon,alt,coords:[lat,lon,alt],xyz:station_xyz_km(lat,lon,alt)};
}

export function frame(catalog) {
  const count = catalog.names.length;
  return {xyz:new Float64Array(3*count), ranges:new Float64Array(count),
    elevation:new Float64Array(count), count, visible:0, highest:0};
}

export function update(state,catalog,site,time) {
  [state.visible,state.highest] = catalog.replay.update(time,site?.coords,state.xyz,state.ranges,state.elevation);
  return state;
}
