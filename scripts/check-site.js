// playwright-cli run-code --filename=scripts/check-site.js on the instrument.
// Only GeoJS responses are fixtures. The browser reads actual local tiles and runs WASM.
async page => {
  const check = (ok,msg) => { if (!ok) throw Error(msg); };
  const p = await page.context().newPage();
  const el = id => p.locator("#"+id);
  const url = new URL("./",page.url()).href;
  const errors = [];
  p.on("pageerror",e=>errors.push(e.message));
  let calls=0, mode="normal", unblock;
  const wait = new Promise(r=>unblock=r);
  await p.route("https://get.geojs.io/**", async route=>{
    calls++;
    if (mode==="delayed") await wait;
    if (mode==="invalid") return route.fulfill({json:{latitude:"",longitude:101},headers:{"Access-Control-Allow-Origin":"*"}});
    const json = mode==="second"
      ? {latitude:-33.87,longitude:151.21,city:"Sydney",accuracy:50}
      : {latitude:"39.7392",longitude:"-104.9903",city:"Denver",accuracy:20,ip:"192.0.2.1"};
    await route.fulfill({json, headers:{"Access-Control-Allow-Origin":"*"}});
  });
  const values = prefix=>Promise.all(["lat","lon","alt"].map(k=>el(prefix+"-"+k).inputValue()));
  try {
    // A cold WASM download can exceed the IP timeout without either network
    // service being slow. Delay just that response on the first visit.
    await p.route("**/leosop_wasm_bg.wasm*", async r=>{
      await p.waitForTimeout(8500);
      await r.continue();
    },{times:1});
    await p.goto(url);
    await p.waitForFunction(()=>!document.querySelector("#complete").hidden ||
      !!document.querySelector("#site-error").textContent);
    check(await el("site-error").textContent()==="","cold WASM download consumed the lookup timeout");
    await el("complete").waitFor();
    for (const prefix of ["rover","orbit","doppler"]) {
      check((await values(prefix)).join() === "39.7392,-104.9903,1608",prefix+" station mismatch");
    }
    check((await el("site-note").textContent()).includes("20 km"),"IP accuracy unavailable");
    check(!await p.evaluate(()=>JSON.stringify(sessionStorage).includes("192.0.2.1")),"stored raw IP");
    await p.reload();
    await el("complete").waitFor();
    check(calls===1 && (await el("site-origin").textContent()).includes("Denver"),"lost provenance on reload");
    await el("globe-open").click();
    await el("orbit-site").waitFor();
    check((await el("orbit-site").textContent()).startsWith("39.74°, -104.99°"),"orbit station");
    await el("globe-close").click();
    await p.locator("#tools summary").click();
    await el("btn-tdoa").click();
    check((await el("tdoa-result").innerText()).includes("39.739200°, -104.990300°, 1608.0 m"),"TDOA simulated truth");
    for (const [panel,id] of [["e2e","e2e"],["mc","mc"],["full_ekf","fekf"],["atmo","tomo"]]) {
      await p.locator('[data-tab="'+panel+'"]').click();
      await el("btn-"+id).click();
      const output = id + (id==="e2e" ? "-result" : "-summary");
      await p.waitForFunction(id=>!document.getElementById(id).textContent.includes("计算中"),output);
      check(await el(output).locator(".kv").count() > 0,output+" "+await el(output).innerText());
    }
    mode="second";
    await p.locator("#site summary").click();
    await el("site-refresh").click();
    await el("complete").waitFor();
    check((await values("rover")).join()==="-33.87,151.21,45","refresh did not change site");
    check((await el("tdoa-result").innerText())==="","stale TDOA");
    mode="invalid";
    await el("site-refresh").click();
    await el("site-error").waitFor();
    check((await values("rover")).join()==="-33.87,151.21,45","invalid IP erased site");
    await p.locator("#settings [type=reset]").click();
    await p.waitForFunction(()=>document.querySelector("#site-error").textContent.includes("请填写"));
    check((await values("rover")).join()===",,","unexpected default site");
    await el("globe-open").click();
    await p.waitForFunction(()=>document.querySelector("#orbit-site").textContent==="尚未定位");
    check(await el("orbit-best").isDisabled() && await el("orbit-distance").textContent()==="—","invented local visibility");
    await el("globe-close").click();

    mode="normal";
    await p.route("**/data/relief/**",r=>r.abort());
    await el("site-refresh").click();
    await p.waitForFunction(()=>document.querySelector("#site-error").textContent.includes("补填椭球高"));
    check((await values("rover")).join()==="39.7392,-104.9903,","invented altitude");
    await p.unroute("**/data/relief/**");
    mode="delayed";
    const waiting=p.waitForRequest("https://get.geojs.io/**");
    await el("site-refresh").click();
    await waiting;
    await el("rover-lat").fill("31.23");
    await el("rover-lon").fill("121.47");
    await el("rover-alt").fill("19.5");
    unblock();
    await el("btn-locate").click();
    await el("complete").waitFor();
    check((await values("orbit")).join()==="31.23,121.47,19.5","manual override lost");
    await p.locator("#reference summary").click();
    await p.locator("#benchmarks button").first().click();
    check((await el("site-origin").textContent()).includes("基准复跑"),"archive not marked");
    check((await values("rover")).join()==="59.92,10.79,50","archive was localized");
    // A user can start the orbit replay before geolocation completes.
    let resume;
    const hold = new Promise(resolve=>resume=resolve);
    await p.route("https://get.geojs.io/**",async r=>{ await hold; await r.fallback(); },{times:1});
    mode="second";
    await p.locator("#settings [type=reset]").click();
    await p.waitForFunction(()=>document.querySelector("#btn-locate").disabled);
    await el("globe-open").click();
    await p.waitForFunction(()=>document.querySelector("#orbit-site").textContent==="尚未定位");
    resume();
    await p.waitForFunction(()=>document.querySelector("#orbit-site").textContent.startsWith("-33.87°, 151.21°"));
    check(await el("orbit-best").isEnabled(),"no visibility after late location");
    await el("globe-close").click();

    // Wait through the production timeout. Do not silently substitute a fixture.
    let releaseTimeout;
    const slow = new Promise(resolve=>releaseTimeout=resolve);
    await p.route("https://get.geojs.io/**",async r=>{ await slow; await r.fallback(); },{times:1});
    await p.locator("#settings [type=reset]").click();
    await el("site-error").waitFor({timeout:12000});
    releaseTimeout();
    check(await el("site-refresh").isEnabled() && (await values("rover")).join()===",,","timeout fallback");
    await p.goto(new URL("selftest.html",url).href);
    await p.waitForFunction(()=>!document.querySelector("#out").textContent.includes("running"));
    const selftest = await el("out").textContent();
    check(!selftest.startsWith("ERROR"),selftest);
    check(!errors.length,errors.join(", "));
    return {calls, tools:true, globalOrbit:true, manual:true, archive:true, timeout:true, selftest:true};
  } finally { unblock(); await p.close(); }
}
