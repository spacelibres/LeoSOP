// playwright-cli run-code --filename=scripts/check-site.js on the instrument.
// Only GeoJS responses are fixtures. The browser reads actual local tiles and runs WASM.
async page => {
  const check = (ok,msg) => { if (!ok) throw Error(msg); };
  const p = await page.context().newPage();
  const el = id => p.locator("#"+id);
  const url = new URL("./?lang=zh-CN",page.url()).href;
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
    await p.goto(new URL("selftest.html?lang=zh-CN",url).href);
    await p.locator('#out[aria-busy="false"]').waitFor();
    const selftest = await el("out").textContent();
    check(!!JSON.parse(selftest).globe,selftest);
    await p.goto(new URL("downlink.html?lang=zh-CN",url).href);
    await el("loading").waitFor({state:"hidden"});
    const seek = ms => el("seek").evaluate((slider,t)=>{
      slider.value=String(t);
      slider.dispatchEvent(new Event("input",{bubbles:true}));
    },ms);
    const read=id=>el(id).textContent();
    await seek(0);
    check(await read("live")==="2" && await read("gps")==="1421546979.286465766","opening frame");
    await seek(14035);
    check(await read("live")==="3" && await read("selected")==="CH 03","handover");
    await p.getByRole("button",{name:"CH 06 广播详情"}).click();
    await seek(30736);
    check(await read("live")==="0" && await read("state")==="历史记录" && await read("selected")==="CH 06","retained broadcast");
    await el("lab").click();
    await p.getByText("起锁前 +1 周",{exact:true}).click();
    check((await read("pairResult")).includes("B 拒绝"),"common offset veto");
    await p.getByText("+0.1 ns",{exact:true}).click();
    check((await read("pairResult")).includes("29.979 mm"),"skew in millimetres");
    await p.keyboard.press("Escape");
    await el("mode").selectOption("all");
    await seek(500);
    check(await read("live")==="8","parallel channels");
    await el("options").click();
    await p.locator("#checks input").first().check();
    check(await read("live")==="7" && await read("missed")==="6","attenuated channel");
    await el("theme-select").selectOption("aurora-jump");
    check(await p.locator("html").getAttribute("data-theme")==="aurora-jump","downlink theme");
    await el("theme-select").selectOption("electric-orbit");
    await p.keyboard.press("Escape");
    await el("mode").selectOption("qin");
    await seek(4921);
    check(await read("seq")==="Qin 656","Qin simultaneous display millisecond");
    await el("previous").click();
    check(await read("seq")==="Qin 655","Qin previous source index");
    await el("next").click();
    check(await read("seq")==="Qin 656","Qin next source index");
    await seek(7606);
    check(await read("accepted")==="1009" && await read("live")==="1","Qin count");
    await el("mode").selectOption("local");
    await el("file").setInputFiles({name:"truncated.bin",mimeType:"application/octet-stream",buffer:Buffer.alloc(8191)});
    await el("import").click();
    check((await read("fileError")).includes("8192"),"block size guard");
    await el("file").setInputFiles({name:"quiet.bin",mimeType:"application/octet-stream",buffer:Buffer.alloc(8192)});
    await el("import").click();
    await el("settings").waitFor({state:"hidden"});
    check(await read("accepted")==="0" && await read("state")==="无记录" && await el("lab").isDisabled(),"no synthetic attribution on local IQ");
    for (const width of [1920,1366,960,390,320]) {
      await p.setViewportSize({width,height:width===1920?1080:800});
      check(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),"monitor overflow "+width);
    }
    const checkPage = async (path,lang,dir="ltr")=>{
      await p.goto(new URL(path,url).href);
      await el("language").waitFor();
      const actual = await p.evaluate(()=>[document.documentElement.lang,document.documentElement.dir]);
      check(actual.join() === [lang,dir].join(),path+" language "+actual);
      for (const width of [1366,960,390,320]) {
        await p.setViewportSize({width,height:800});
        check(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),path+" overflow "+width);
      }
    };
    const saved = await p.evaluate(()=>localStorage.getItem("leosop.language"));
    try {
      await p.addInitScript(()=>Object.defineProperty(navigator,"languages",{value:["zz", "fr-CA"]}));
      await p.evaluate(()=>localStorage.removeItem("leosop.language"));
      await checkPage("downlink.html","fr");
      await el("loading").waitFor({state:"hidden"});
      await el("language").click();
      await p.locator("#languages input").fill("العربية");
      await p.locator('[data-locale="ar"]').click();
      await p.waitForURL(/lang=ar/);
      await el("loading").waitFor({state:"hidden"});
      check(await p.locator("html").getAttribute("dir")==="rtl","picker direction");
      await seek(0);
      check(await read("gps")==="1421546979.286465766","language changed GPS");
      await el("lab").click();
      await p.locator('[data-turns="1"]').click();
      check(await p.locator("#pairResult b.error").count()===1,"localised reset veto");
      await p.keyboard.press("Escape");
      await checkPage("selftest.html","ar","rtl");
      await p.locator('#out[aria-busy="false"]').waitFor();
      check(await read("out")===selftest,"language changed WASM JSON");
      await checkPage("advanced.html?lang=de-AT","de");
      check(p.url().includes("#diagnostics"),"legacy diagnostics URL");
      await checkPage("index.html?lang=en-GB","en");
      await el("complete").waitFor();
      check((await el("btn-locate").textContent())==="Run experiment","dynamic English results");
      check(!/[一-龥]/.test(await p.locator("body").innerText()),"untranslated English UI");
      check((await p.locator('a[href*="downlink.html"]').first().getAttribute("href")).includes("lang=en"),"locale lost on navigation");
      await checkPage("downlink.html?lang=zh-HK","zh-Hant");
      await checkPage("downlink.html?lang=he-IL","he","rtl");
      await checkPage("downlink.html?lang=ja","ja");
      await el("language").click();
      await p.locator("#languages > button").click();
      await p.waitForURL(u=>!u.searchParams.has("lang"));
      await el("language").waitFor();
      check(await p.locator("html").getAttribute("lang")==="fr","automatic language");
      await p.route("**/locales/es.json*",route=>route.fulfill({json:{}}));
      await checkPage("downlink.html?lang=es","en");
      check(!!(await read("language-notice")),"missing pack warning");
    } finally {
      await p.evaluate(v=>v===null ? localStorage.removeItem("leosop.language") :
        localStorage.setItem("leosop.language",v),saved);
    }
    check(!errors.length,errors.join(", "));
    return {calls,tools:true,globalOrbit:true,manual:true,archive:true,timeout:true,selftest:true,downlink:true,languages:true};
  } finally { unblock(); await p.close(); }
}
