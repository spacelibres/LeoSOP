// node scripts/test-site.mjs — deterministic checks without querying an IP service.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {heightAt, locateIP} from "../web/site.js";
import {match, direction} from "../web/i18n.js";
import {languages} from "../web/languages.js";

for (const code of Object.keys(languages)) {
  assert.equal(match(code),code);
  assert.ok(["rtl","ltr"].includes(direction(code)));
}
for (const [tag,code] of Object.entries({
  "zh-HK":"zh-Hant","zh_TW":"zh-Hant","zh-SG":"zh-CN","zh-Hans-HK":"zh-CN",
  "pt-BR":"pt","es-419":"es","en-NZ":"en","ar-SA":"ar","pa-PK":"pa-Arab",
  "ms-Arab":"ms-Arab","iw":"he","no-NO":"nb","fil-PH":"fil","de-AT-u-nu-latn":"de",
})) assert.equal(match(tag),code);
for (const code of ["ar","he","fa","ur","dv","ms-Arab","pa-Arab"]) assert.equal(direction(code),"rtl");
for (const bad of ["","../../data","__proto__","unknown-language","zz-ZZ"]) assert.equal(match(bad),undefined);
console.log("Language resolution passed for",Object.keys(languages).length,"catalogues");

const {version}=JSON.parse(readFileSync("web/pkg/package.json","utf8"));
const {loadWasm}=await import("../web/wasm.js?v="+version);
const wasm=await loadWasm({module_or_path:readFileSync("web/pkg/leosop_wasm_bg.wasm")});
assert.equal(wasm.version(),version);
const downlink=new wasm.DownlinkMonitor("qin",0);
assert.equal(downlink.snapshot(655,3010,0,0).channels[5].last.gps,"1421546982.309089640");
const ending=downlink.view(downlink.duration_ms(),3010,0,1);
assert.equal(ending.accepted,1009);
assert.deepEqual(ending.channels[5].last.pair.reset_ok,[true,false]);
assert.equal(ending.receiver_fix,undefined); // serde-wasm-bindgen Option::None
assert.equal(ending.synchronized_field_pair,false);
downlink.free();
assert.deepEqual(wasm.demo_iq(2.4e6,128,true),wasm.demo_iq(2.4e6,128,true));
assert.equal(wasm.tle_rows(wasm.bundled_tle()).length,10);

let data;
globalThis.fetch = async (url, options) => {
  assert.equal(url, "https://get.geojs.io/v1/ip/geo.json");
  assert.equal(options.credentials,"omit");
  assert.equal(options.referrerPolicy,"no-referrer");
  return Response.json(data);
};
data = {ip:"192.0.2.1", latitude:"0", longitude:0, city:"Test", accuracy:5};
assert.deepEqual(await locateIP(),{lat:0, lon:0, place:"Test", radius:5});
for (const latitude of [-91,91,""," ",null,false,"N/A",{}]) {
  data.latitude = latitude;
  await assert.rejects(locateIP());
}
data = {latitude:"33.1",longitude:"181"};
await assert.rejects(locateIP());

const tiles = new Set();
globalThis.fetch = async url => {
  tiles.add(url);
  return new Response(readFileSync(new URL("../web/"+url, import.meta.url)));
};
for (let lat=-75; lat<90; lat+=30) {
  for (let lon=-165; lon<180; lon+=30) {
    await heightAt(lat,lon);
  }
}
assert.equal(tiles.size,72);
for (const [lat,lon,alt,sea] of [
  [39.7392,-104.9903,1608,false], [29.65,91.1,3678,false],
  [-33.87,151.21,45,false], [31.2304,121.4737,14,false],
  [0,0,17,true], [-90,-180,2806,false], [90,180,15,true]
]) assert.deepEqual(await heightAt(lat,lon),{alt,sea});
assert.deepEqual(await heightAt(34,-180),await heightAt(34,180));
await assert.rejects(heightAt(91,0));
globalThis.fetch = async () => new Response(new Uint8Array(50));
await assert.rejects(heightAt(0,0));
console.log("IP validation, 72 ETOPO tiles, height samples, poles and date line passed");
