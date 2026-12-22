// Share one initialization per execution context. Avoid invalidating live
// Rust handles when station lookup and the orbit dialog open concurrently.
let ready;
export function loadWasm(options) {
  return ready ??= import("./pkg/leosop_wasm.js?v=0.1.102").then(async wasm => {
    await wasm.default(options);
    return wasm;
  }).catch(error => {
    ready = undefined;
    throw error;
  });
}
