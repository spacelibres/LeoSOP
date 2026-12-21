// playwright-cli run-code --filename=scripts/check-workspace.js
// Start in a disposable browser tab on the instrument, after building web/pkg.
async page => {
  const check = (ok, message) => { if (!ok) throw Error(message); };
  const find = selector => page.locator(selector);
  const legacy = new URL("advanced.html", page.url()).href;
  await page.route("https://get.geojs.io/**", r=>r.abort());
  await find("#settings button[type=reset]").click();
  await find("#site-error").waitFor();
  await find("#rover-lat").fill("59.92");
  await find("#rover-lon").fill("10.79");
  await find("#rover-alt").fill("50");
  await find("#site summary").click();
  await find("#scenario").selectOption("combined");
  await find("#n-epochs").fill("80");
  await find("#trials").fill("3");
  check(await find("#diag-content").isHidden(), "edited inputs retained stale results");
  await find("#btn-locate").click();
  await find("#sample").selectOption("43");
  await find("#diagnose").click();
  check(await find("#diag-sample").inputValue() === "43", "diagnosis lost selected seed");
  const before = await find("#diag-detail").innerText();
  await find("#compare").click();
  await find("#save-comparison").waitFor();
  check(await find("#methods tr").count() === 4, "incomplete comparison");
  check(await find("#diag-detail").innerText() === before, "paired fit changed the active solution");
  await find("#methods tr:nth-child(3) button").click();
  check(await find("#channel-data").isHidden(), "failed fit showed stale residuals");
  check(await find("#diag-sample").inputValue() === "43", "failure shifted seed");
  await find("#methods tr:nth-child(2) button").click();
  const selected = await find("#diag-detail").innerText();
  await page.goto(legacy);
  await find("#save-comparison").waitFor();
  check(page.url().endsWith("#diagnostics"), "legacy URL did not forward");
  check(await find("#sample").inputValue() === "43", "reload changed seed");
  check(await find("[name=method]").inputValue() === "slopes", "reload changed method");
  check(await find("#diag-detail").innerText() === selected, "reload changed diagnostics");
  await find("#tools summary").click();
  await find("#copy-settings").click();
  check(await find("#tdoa-seed").inputValue() === "43", "tool copied wrong seed");
  await find("#btn-tdoa").click();
  check(await find("#tdoa-table tbody tr").count() === 8, "unexpected station demo size");
  check(await find("#diag-detail").innerText() === selected, "tool replaced active result");
  return await find("#diag-status").innerText();
}
