// Run with playwright-cli run-code --filename=scripts/check-orbit-view.js
// in a disposable tab already at the instrument.
async page => {
  const check = (ok,msg) => { if (!ok) throw Error(msg); };
  const results = [];
  for (const fault of ["normal","no-webgl","no-catalog","blank-frame"]) {
    const p = await page.context().newPage();
    try {
      const errors = [];
      p.on("pageerror",e=>errors.push(e.message));
      if (fault === "no-webgl" || fault === "blank-frame") {
        await p.addInitScript(mode => {
          const orig = HTMLCanvasElement.prototype.getContext;
          HTMLCanvasElement.prototype.getContext = function(kind,...rest) {
            if (kind.includes("webgl") && mode === "no-webgl") return null;
            const context = orig.call(this,kind,...rest);
            if (context && kind.includes("webgl")) context.readPixels = () => {};
            return context;
          };
        }, fault);
      }
      if (fault === "no-catalog") {
        await p.route("**/starlink-sgp4.bin*", r=>r.abort());
        await p.route("**/earth-day.jpg*", r=>r.abort());
        await p.route("**/three.module.min.js*", r=>r.abort());
      }
      await p.setViewportSize(fault === "normal" ? {width:1366,height:820} : {width:360,height:780});
      await p.route("https://get.geojs.io/**", r=>r.abort());
      await p.goto(page.url());
      await p.locator("#site-error").waitFor();
      await p.locator("#rover-lat").fill("59.92");
      await p.locator("#rover-lon").fill("10.79");
      await p.locator("#rover-alt").fill("50");
      await p.locator("#site summary").click();
      const el = id => p.locator("#"+id);
      await el("globe-open").click();
      await p.waitForFunction(()=>!document.querySelector("#orbit-sphere").disabled ||
        document.querySelector("#orbit-notice").textContent.includes("三维"));
      await p.waitForFunction(broken => broken ?
        document.querySelector("#orbit-notice").textContent.includes("12 星") :
        document.querySelector("#orbit-total").textContent.includes("10,540"), fault==="no-catalog");
      const globe = await el("orbit-canvas").isVisible();
      if (fault!=="normal") check(!globe,"expected ground track fallback");
      await el("orbit-time").fill("0");
      await el("orbit-best").click();
      check((await el("orbit-object").locator("option:checked").innerText())==="STARLINK-3046","track ID");
      check(await el("orbit-elevation").innerText()==="80.1°","initial elevation");
      check(await el("orbit-distance").innerText()==="591.4 km","initial slant range");
      const t0=await el("orbit-utc").innerText();
      await el("orbit-play").click();
      await p.waitForFunction(t=>document.querySelector("#orbit-utc").innerText!==t,t0);
      await el("orbit-play").click();
      await el("orbit-time").fill("1500");
      const fixed=await el("orbit-distance").innerText();
      await el("orbit-map").click();
      check(await el("orbit-distance").innerText()===fixed,"switch reset time");
      check(await el("orbit-flat").evaluate(c=>{
        const pixels=c.getContext("2d").getImageData(0,0,c.width,c.height).data;
        let n=0;
        for(let i=0;i<pixels.length;i+=4) if (pixels[i]>120 && pixels[i+1]>110) n++;
        return n>100;
      }),"no visible map pixels");
      await el("orbit-best").click();
      await el("orbit-object").selectOption({index:1});
      await el("orbit-reset").click();
      check(await el("orbit-utc").innerText()===t0,"reset did not restore epoch");
      check(await el("globe").evaluate(d=>d.scrollWidth<=d.clientWidth+1),"dialog overflow");
      await el("globe-close").click();
      await el("site").locator("summary").click();
      await el("rover-lat").fill("31");
      await el("rover-lon").fill("121");
      await el("globe-open").click();
      await p.waitForFunction(()=>document.querySelector("#orbit-site").textContent.startsWith("31.00°, 121.00°"));
      check(!errors.length,errors.join(", "));
      results.push({fault,globe,groundTrack:true});
    } finally { await p.close(); }
  }
  return results;
}
