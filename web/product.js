import {tr, th} from "./i18n.js?v=0.1.106";
import {bindSite} from "./site.js?v=0.1.106";
import {loadWasm} from "./wasm.js?v=0.1.106";

// Run a complete batch off the main thread. Cancelling terminates the actual
// computation, so an old report can never overwrite a newer experiment.
if (typeof document === "undefined") {
  self.onmessage = async ({ data: { config, paired } }) => {
    try {
      const wasm = await loadWasm();
      const reports = paired ? wasm.compare_experiment(config) : [wasm.experiment(config)];
      self.postMessage({ reports });
    } catch (error) {
      self.postMessage({ error: String(error) });
    }
  };
} else {
  init();
}

function init() {
  const $ = id => document.getElementById(id);
  const form = $("settings");
  const scenarios = {
    nominal: tr("四种观测的生成噪声与求解假设一致。"),
    spike: tr("只给首历元第一颗星的伪距增加 1,000 m。"),
    noise: tr("四通道噪声均放大 3 倍。WNBLS 依据相邻观测增量估计噪声尺度。"),
    bias: tr("每星抽取一个标准差 0.25 m 的固定偏差，同时加到伪距和相位。"),
    wander: tr("各星带固定偏差，接收机钟差和钟漂随机变化。模拟静止测站。"),
    jump: tr("一颗星相位跳变 7 周，另一颗星伪距跳变 30 m，均不提供失锁标记。"),
    drift: tr("每颗星路径变化率标准差为 5 mm/s，伪距、相位及多普勒同步变化。"),
    combined: tr("叠加固定偏差、时钟游走、两次跳变和每星线性漂移。"),
  };
  const methodKey = cfg => cfg.arc_drift ? "slopes" : cfg.wnbls ? "clock" : cfg.wls ? "wls" : "huber";
  const methodName = cfg => ({slopes:tr("弧段偏差与漂移"),clock:tr("弧段偏差"),huber:"Huber",wls:"WLS"})[methodKey(cfg)];
  let worker, report, reports = [], current = 0, mode = "plane";
  const plot = $("plot");
  const pick = $("sample");
  const diagnosticPick = $("diag-sample");
  const methods = form.elements.namedItem("method");
  const compare = $("compare");
  const sessionKey = "leosop.trial." + new URL(import.meta.url).searchParams.get("v");
  const fields = ["lat","lon","alt","n_sats","n_epochs","seed","trials"];
  const dialog = $("globe");
  let orbitModule;
  const site = bindSite({
    start:()=>resetView(tr("正在按 IP 估算仿真站点，可展开站点手动填写。")),
    ready:()=>run(),
    failed:message=>resetView(message),
    changed:coords=>{
      if (dialog.open) orbitModule?.setStation(coords);
      for (const panel of document.querySelectorAll("#tab-tdoa,#tab-e2e,#tab-mc,#tab-full_ekf,#tab-atmo,#tab-doppler,#tab-orbit")) {
        for (const output of panel.querySelectorAll(".result,.table-wrap")) output.replaceChildren();
        for (const chart of panel.querySelectorAll(".chart")) chart.hidden = true;
      }
    }
  });

  function status(text, state = "") {
    $("status").textContent = text;
    $("status").dataset.state = state;
  }

  function resetView(message) {
    worker?.terminate();
    worker = report = null;
    reports = [];
    $("diag-content").hidden = true;
    $("diag-status").textContent = message;
    compare.textContent = tr("对比四种方法");
    try { sessionStorage.removeItem(sessionKey); } catch { /* Storage is optional. */ }
    $("scenario-note").textContent = scenarios[$("scenario").value];
    $("complete").hidden = $("fail-list").hidden = true;
    $("empty").hidden = false;
    $("empty").textContent = message;
    $("download").disabled = true;
    $("btn-locate").textContent = tr("运行实验");
    status(message);
  }

  function run(seed, paired = false) {
    if (worker) return resetView(tr("已取消，可重新运行。"));
    if (!form.reportValidity()) return;
    const data = new FormData(form);
    const method = data.get("method");
    const config = { scenario:data.get("scenario"), wls:method==="wls",
      wnbls:method==="clock" || method==="slopes", arc_drift:method==="slopes" };
    for (const key of fields) {
      config[key] = Number(data.get(key));
    }
    if (config.seed + config.trials - 1 > 4294967295) {
      resetView(tr("种子范围超出上限，请减小起始种子。"));
      return;
    }
    resetView(paired ? tr("正在复跑四种方法的同观测对比…") : tr("正在生成观测并求解…"));
    $("btn-locate").textContent = tr("取消计算");
    compute(config, paired, seed);
  }

  function compute(config, paired, seed) {
    const failed = reason => {
      if (paired && report) return stopComparison(tr("对比未完成 · ") + reason);
      resetView(tr("计算失败 · ") + reason);
      status($("diag-status").textContent, "error");
    };
    try {
      const job = new Worker(import.meta.url, { type:"module" });
      worker = job;
      job.onerror = e => { if (worker === job) failed(e.message || tr("无法加载计算模块")); };
      job.onmessage = ({ data }) => {
        if (worker !== job) return;
        job.terminate();
        worker = null;
        if (data.error) return failed(data.error);
        try {
          reports = data.reports;
          showResults(report ? Number(diagnosticPick.value) : seed);
        } catch (err) {
          failed(err.message);
        }
      };
      job.postMessage({ config, paired });
    } catch (error) { failed(error.message); }
  }

  function stopComparison(message) {
    worker?.terminate();
    worker = null;
    compare.textContent = tr("对比四种方法");
    $("comparison-status").textContent = message;
    $("btn-locate").textContent = tr("运行实验");
  }

  compare.onclick = () => {
    if (worker) return stopComparison(tr("对比已取消，保留原试验结果。"));
    compare.textContent = $("btn-locate").textContent = tr("取消对比");
    $("comparison-status").textContent = tr("正在按原参数复跑，每个种子生成一份观测供四种方法共用…");
    compute(report.config, true);
  };

  function showResults(seed) {
    report = reports.find(r => methodKey(r.config) === methods.value);
    const { samples, failures, solved, config, statistics:s } = report;
    $("btn-locate").textContent = tr("运行实验");
    $("download").disabled = false;
    $("fail-list").hidden = !failures.length;
    $("fail-list").querySelector("pre").textContent = failures.map(f => "#" + f.seed + " · " + f.reason).join("\n");
    status(tr("种子 ") + config.seed + " – " + (config.seed + config.trials - 1) + " · " + methodName(config));
    $("diag-content").hidden = false;
    $("diag-status").textContent = [
      tr("合成观测"), $("scenario").selectedOptions[0].text, methods.selectedOptions[0].text,
      $("site-origin").textContent, $("site-summary").textContent,
      config.n_sats+tr(" 星 × ")+config.n_epochs+tr(" 历元"), tr("间隔 ")+report.epoch_interval_s+" s",
      tr("种子 ")+config.seed+" – "+(config.seed+config.trials-1), "v"+report.version,
    ].join(" · ");
    compare.hidden = reports.length > 1;
    $("save-comparison").hidden = !compare.hidden;
    $("comparison-status").textContent = compare.hidden
      ? tr("四种方法共用每个种子的观测与初值。切换方法保留当前种子。")
      : tr("对比会按当前参数复跑整批试验，四种方法共用每个种子的观测与初值。");
    $("worst").disabled = !solved;
    const failedSeeds = new Set(failures.map(f=>f.seed));
    for (const menu of [pick, diagnosticPick]) {
      menu.replaceChildren(...Array.from({length:config.trials}, (_,i)=>{
        const n = config.seed+i;
        return new Option("#"+n+(failedSeeds.has(n) ? tr(" 失败") : ""),n);
      }));
    }
    $("complete").hidden = !s;
    $("empty").hidden = !!s;
    selectSeed(Number.isInteger(seed) && seed >= config.seed && seed < config.seed + config.trials
      ? seed : samples[0]?.seed ?? config.seed);
    if (!s) {
      $("empty").textContent = tr("全部 ") + failures.length + tr(" 次试验失败，无法计算统计量。");
      return;
    }
    const percent = n => (100*n).toFixed(1) + "%";
    const metric = (id,v,unit) => {
      const u = document.createElement("i");
      u.textContent = unit;
      $(id).replaceChildren(v,u);
    };
    const length = (id,x) => metric(id, ...distance(x));
    length("p95",s.p95_h_m);
    length("rmse",s.rmse_h_m);
    $("median").textContent = tr("中位数 ") + fmt(s.median_h_m);
    $("rmse3").textContent = tr("三维 ") + fmt(s.rmse_3d_m);
    metric("coverage",(s.coverage*100).toFixed(1),"%");
    $("coverage").classList.toggle("low",s.wilson95[1] < 0.95);
    $("interval").textContent = "95% CI " + s.wilson95.map(percent).join(" – ");
    metric("count",solved.toString(),"/ " + config.trials);
    $("fails").textContent = tr("失败 ") + failures.length + tr(" 次 · 覆盖 ") + s.covered + tr(" 次");
    $("spatial").textContent = fmt(s.p95_3d_m);
    $("cm-hits").textContent = s.within_1cm_3d+" / "+config.trials;
    const warning = $("trend-alert");
    warning.textContent = s.drift_warnings ? s.drift_warnings+tr(" 次相位趋势异常，请检查漂移模型") :
      config.n_sats+tr(" 星 · ")+((config.n_epochs-1)*report.epoch_interval_s).toFixed(1)+" s";
    warning.classList.toggle("low",s.drift_warnings>0);
  }

  function rows(id, values) {
    $(id).replaceChildren(...values.map(([key,val])=>{
      const pair = document.createElement("div");
      const dt = document.createElement("dt"), dd = document.createElement("dd");
      dt.textContent = key;
      dd.textContent = val;
      pair.append(dt,dd);
      return pair;
    }));
  }

  function renderDiagnostics(sample) {
    const { diagnostics:d, error_3d_m:error } = sample;
    rows("diag-detail", [
      [tr("三维误差"), fmt(error) + (error <= 0.01 ? tr(" · 达标") : tr(" · 超过 1 cm"))],
      [tr("水平 NEES / 95% 界限"), sample.horizontal_nees.toFixed(3)+" / "+report.threshold.toFixed(3)],
      [tr("水平真值"), sample.covered ? tr("在椭圆内") : tr("在椭圆外")],
      [tr("降权组 / 观测组"), d.downweighted_blocks+" / "+d.observations],
      ...(report.clock_process ? [
        [tr("弧段 / 自动切分"), d.arcs+" / "+d.automatic_splits],
        [tr("噪声尺度 / 相位趋势"), d.sigma_scale.toFixed(2)+" × / "+d.phase_trend.toFixed(2)+(d.drift_warning ? tr(" · 异常") : "")],
      ] : []),
    ]);
    const body = $("channels");
    body.replaceChildren();
    [tr("伪距"),tr("载波相位"),tr("多普勒"),tr("多普勒率")].forEach((name,i) => {
      const row = body.insertRow();
      const sigma = report.assumed_sigma[i], rms = d.rms[i];
      const unit = ["","","/s","/s²"][i];
      for (const text of [name, fmt(sigma)+unit, fmt(rms)+unit, (rms/sigma).toFixed(2)]) {
        row.insertCell().textContent = text;
      }
    });
  }

  function renderComparison(seed) {
    const body = $("methods");
    body.replaceChildren();
    $("seed-heading").textContent = "#"+seed+tr(" 三维误差");
    const headings = body.closest("table").tHead.rows[0].cells;
    for (const result of reports) {
      const {config, statistics:s, solved} = result;
      // Never zip solved arrays: the same seed can fail in only one method.
      const sample = result.samples.find(row => row.seed === seed);
      const row = body.insertRow();
      const name = methods.querySelector('[value="'+methodKey(config)+'"]').text;
      const all = n => n+" / "+config.trials;
      for (const text of [name, sample ? fmt(sample.error_3d_m) : tr("未收敛"), all(solved),
        s ? fmt(s.p95_h_m) : "—", s ? fmt(s.p95_3d_m) : "—", all(s?.within_1cm_3d ?? 0),
        s ? (100*s.coverage).toFixed(1)+"%" : "—"]) {
        const cell = row.insertCell();
        cell.textContent = text;
        if (cell.cellIndex) cell.dataset.label = headings[cell.cellIndex].textContent;
      }
      const action = row.insertCell();
      if (result === report) {
        row.className = "current-method";
        action.textContent = tr("当前");
      } else {
        const button = document.createElement("button");
        button.className = "link";
        button.textContent = tr("查看");
        button.setAttribute("aria-label",tr("查看")+" "+name);
        button.onclick = () => {
          methods.value = methodKey(config);
          showResults(seed);
        };
        action.append(button);
      }
    }
  }

  function selectSeed(seed) {
    const {config, samples} = report;
    current = samples.findIndex(s => s.seed === seed);
    pick.value = diagnosticPick.value = String(seed);
    $("prev").disabled = seed === config.seed;
    $("next").disabled = seed === config.seed + config.trials - 1;
    const sample = samples[current];
    try {
      sessionStorage.setItem(sessionKey, JSON.stringify({config, seed, paired:reports.length > 1, site:site.source()}));
    } catch { /* optional */ }
    $("diagnose").textContent = tr("查看 #")+seed+tr(" 诊断 ↓");
    renderComparison(seed);
    $("channel-data").hidden = !sample;
    $("residuals").parentElement.hidden = !sample;
    $("fix-label").hidden = !sample;
    if (!sample) {
      const reason = report.failures.find(f => f.seed === seed).reason;
      $("hit").textContent = tr("本次解算失败");
      $("hit").classList.add("miss");
      rows("detail", [[tr("失败原因"),reason]]);
      rows("diag-detail", [[tr("失败原因"),reason]]);
      plot.replaceChildren();
      $("legend").replaceChildren();
      $("caption").textContent = tr("种子 #")+seed+tr(" 无收敛解。请选择其他种子或估计方法。");
      return;
    }
    renderDiagnostics(sample);
    const { covered, ellipse:h, diagnostics:d, error_enu_m:[east,north,up] } = sample;
    $("hit").textContent = covered ? tr("真值在 95% 椭圆内") : tr("真值在 95% 椭圆外");
    $("hit").classList.toggle("miss",!covered);
    if (d.drift_warning) {
      $("hit").textContent=tr("相位趋势异常 · 谨慎使用");
      $("hit").classList.add("miss");
    }
    rows("detail",[
      [tr("东向误差"),fmt(east)],[tr("北向误差"),fmt(north)],[tr("垂直误差"),fmt(up)],
      [tr("三维误差"),fmt(sample.error_3d_m)],[tr("长半轴 / 短半轴"),fmt(h.major95_m)+" / "+fmt(h.minor95_m)],
      [tr("垂直标准差"),fmt(sample.sigma_v_m)],[tr("水平 NEES"),sample.horizontal_nees.toFixed(2)],
      [tr("降权观测组"),d.downweighted_blocks+" / "+d.observations],[tr("迭代 / 自由度"),d.iterations+" / "+d.degrees_of_freedom],
    ]);
    rows("residuals",[
      [tr("纬度"),sample.lat_deg.toFixed(9)+"°"],[tr("经度"),sample.lon_deg.toFixed(9)+"°"],[tr("椭球高"),sample.alt_m.toFixed(3)+" m"],
      [report.config.wnbls ? tr("相对钟差") : tr("首历元钟差"),sample.clock_bias_ns.toFixed(2)+" ns"],[tr("最大近整偏差"),sample.max_ambiguity_fraction.toFixed(3)+tr(" 周")],
      ...(report.config.wnbls ? [[tr("弧段 / 自动切分"),d.arcs+" / "+d.automatic_splits],
        [tr("噪声尺度"),d.sigma_scale.toFixed(2)+" ×"],[tr("相位趋势分数"),d.phase_trend.toFixed(2)]] : []),
      [tr("伪距 RMS"),fmt(d.rms[0])],[tr("相位 RMS"),fmt(d.rms[1])],
      [tr("多普勒 RMS"),fmt(d.rms[2])+"/s"],[tr("变化率 RMS"),fmt(d.rms[3])+"/s²"],
    ]);
    draw();
  }

  function draw() {
    if (!report?.samples[current]) return;
    const sample = report.samples[current];
    const width = plot.clientWidth, height = plot.clientHeight;
    if (width < 100 || height < 100) return;
    const chart = mode === "sky" ? sky(sample,width,height) : scatter(report,current,mode,width,height);
    plot.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" role="img" viewBox="0 0 '+width+' '+height+'">'+chart.svg+'</svg>';
    plot.firstElementChild.setAttribute("aria-label",chart.label);
    $("legend").innerHTML = chart.legend;
    $("caption").textContent = chart.caption;
  }

  plot.addEventListener("click",e=>{
    if (e.target.hasAttribute("data-index")) selectSeed(report.samples[Number(e.target.dataset.index)].seed);
  });
  new ResizeObserver(draw).observe(plot);
  $("prev").onclick = () => selectSeed(Number(pick.value)-1);
  $("next").onclick = () => selectSeed(Number(pick.value)+1);
  pick.onchange = diagnosticPick.onchange = e => selectSeed(Number(e.target.value));
  $("worst").onclick = () => selectSeed(report.samples.reduce((a,b)=>a.error_3d_m >= b.error_3d_m ? a:b).seed);
  const tabs = document.querySelectorAll("[data-mode]");
  for (const button of tabs) button.onclick = () => {
    mode = button.dataset.mode;
    for (const tab of tabs) tab.setAttribute("aria-pressed",String(tab === button));
    draw();
  };
  form.addEventListener("invalid", e => { if (e.target.closest("#site")) $("site").open = true; }, true);
  form.oninput = e => {
    if (e.target === methods && reports.length > 1) return showResults(Number(pick.value));
    resetView(tr("参数已更改，请运行实验。"));
  };
  // Wait for the browser to restore the controls before validating them.
  form.onreset = () => requestAnimationFrame(() => {
    $("site").open = false;
    site.locate();
  });
  form.onsubmit = e => {
    e.preventDefault();
    if (worker && report) return stopComparison(tr("对比已取消，保留原试验结果。"));
    run();
  };
  function download(data, label) {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:"application/json"}));
    link.download = ["leosop",report.version,report.config.scenario,label,report.config.n_sats,report.config.n_epochs,report.config.seed].join("-")+".json";
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  }
  $("download").onclick = () => download(report,methodKey(report.config));
  $("save-comparison").onclick = () => download(reports,"paired");

  function applyConfig(config, origin) {
    for (const field of [...fields, "scenario"]) form.elements.namedItem(field).value = config[field];
    methods.value = methodKey(config);
    site.restore(origin);
    $("site").open = false;
  }

  // Load the archived native report only when the reference table opens.
  const reference = $("reference");
  const navigate = () => {
    for (const link of document.querySelectorAll(".lab-header nav a")) {
      if (link.hash === (location.hash || "#technology")) link.setAttribute("aria-current","location");
      else link.removeAttribute("aria-current");
    }
    if (location.hash === "#reference") reference.open = true;
    if (location.hash === "#tools") $("tools").open = true;
  };
  document.querySelector('a[href="#reference"]').onclick = () => { reference.open = true; };
  window.addEventListener("hashchange",navigate);
  reference.ontoggle = async () => {
    const body = $("benchmarks"), info = $("benchmark-info");
    if (!reference.open || body.rows.length || reference.dataset.loading) return;
    reference.dataset.loading = "true";
    info.textContent = tr("读取基准结果…");
    try {
      const [baseline, precision] = await Promise.all(["calibration","precision"].map(async file => {
        const resp = await fetch("./data/"+file+".json?v=0.1.106");
        if (!resp.ok) throw Error(resp.status);
        return resp.json();
      }));
      for (const { config:cfg, statistics:stats, solved,epoch_interval_s:dt } of [...precision,...baseline]) {
        const row = body.insertRow();
        const name = Array.from($("scenario").options).find(opt=>opt.value===cfg.scenario).text;
        const method = methodName(cfg);
        const pct = p => (p*100).toFixed(1)+"%";
        for (const val of [name, method,cfg.n_sats+" / "+((cfg.n_epochs-1)*dt).toFixed(1),solved,
          fmt(stats.p95_h_m),stats.p95_3d_m==null ? "—" : fmt(stats.p95_3d_m),
          stats.within_1cm_3d ?? "—",pct(stats.coverage)]) {
          row.insertCell().textContent = val;
        }
        const button = document.createElement("button");
        button.className = "link";
        button.textContent = tr("复跑");
        button.setAttribute("aria-label",tr("复跑")+" "+name+" "+method+" "+cfg.n_sats+tr(" 星 ")+cfg.n_epochs+tr(" 历元"));
        button.onclick = () => {
          applyConfig(cfg);
          document.getElementById("results").scrollIntoView({block:"center"});
          runDefaults();
        };
        row.insertCell().appendChild(button);
      }
      info.textContent = tr("WNBLS 归档 v")+precision[0].version+tr(" · 旧基线 v")+baseline[0].version+tr(" 未存三维分位数和达标次数，复跑可查看。滚动表格可见复跑按钮。");
    } catch (err) {
      body.replaceChildren();
      info.textContent = tr("基准结果载入失败，关闭后重新打开可重试。");
    } finally { delete reference.dataset.loading; }
  };
  $("tools").ontoggle = async () => {
    const state = $("tool-state");
    if (!$("tools").open || !$("toolbox").hidden || state.dataset.loading) return;
    state.dataset.loading = "true";
    state.textContent = tr("载入专项工具…");
    try {
      const tools = await import("./app.js?v=0.1.106");
      await tools.boot(() => report && {...report.config, seed:Number(diagnosticPick.value)}, site.read);
      $("toolbox").hidden = false;
      state.hidden = true;
    } catch (error) {
      state.textContent = tr("载入失败，关闭后重新打开可重试。")+error.message;
    } finally { delete state.dataset.loading; }
  };
  navigate();

  $("globe-open").onclick = async () => {
    dialog.showModal();
    try {
      orbitModule ??= await import("./orbits.js?v=0.1.106");
      if (!dialog.open) return;
      orbitModule.openOrbit(site.read());
    } catch (error) {
      $("orbit-notice").textContent = tr("轨道模块未载入，请刷新重试。")+error.message;
    }
  };
  $("globe-close").onclick = () => dialog.close();
  function runDefaults() { resetView(""); run(); }
  // Normal navigation never leaves this document. For a reload or a visit
  // via the old URL, replay only validated inputs, never a stored report.
  let saved;
  try { saved = JSON.parse(sessionStorage.getItem(sessionKey)); } catch { /* optional */ }
  if (saved?.config && fields.every(k => Number.isFinite(saved.config[k])) &&
      Object.hasOwn(scenarios,saved.config.scenario)) {
    applyConfig(saved.config, saved.site);
    if (form.checkValidity()) {
      run(saved.seed, saved.paired === true);
      return;
    }
    form.reset();
    return;
  }
  site.locate();
}

function distance(x) {
  if (Math.abs(x) >= 1) return [x.toFixed(2),"m"];
  return [(1000*x).toFixed(2),"mm"];
}
const fmt = x => distance(x).join(" ");
const line = (x1,y1,x2,y2,style="grid") => `<line class="${style}" x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}"/>`;
const label = (x,y,text,anchor="middle") => `<text x="${x}" y="${y}" text-anchor="${anchor}">${text}</text>`;

// S^(-1/2) e using the symmetric square root. Its squared norm is the
// horizontal NEES. Each point uses its own fitted covariance.
function whiten(row,threshold) {
  const { angle_deg, major95_m, minor95_m } = row.ellipse;
  const rad = angle_deg*Math.PI/180, c = Math.cos(rad), s = Math.sin(rad);
  const [e,n] = row.error_enu_m;
  const a = (e*c+n*s)*Math.sqrt(threshold)/major95_m;
  const b = (n*c-e*s)*Math.sqrt(threshold)/minor95_m;
  return [a*c-b*s,a*s+b*c];
}

function scatter(report,selected,mode,w,h) {
  const normalized = mode === "coverage";
  const pts = report.samples.map(row=>normalized ? whiten(row,report.threshold) : row.error_enu_m);
  const ellipse = report.samples[selected].ellipse;
  const a = normalized ? Math.sqrt(report.threshold) : ellipse.major95_m;
  const b = normalized ? a : ellipse.minor95_m;
  const angle = normalized ? 0 : ellipse.angle_deg;
  const x = w/2+10, y = h/2, dx = w/2-48, dy = h/2-32;
  const extent = Math.max(...pts.map(([e,n])=>Math.max(Math.abs(e)/dx,Math.abs(n)/dy)),a/Math.min(dx,dy));
  const scale = 0.92/extent;
  const factor = normalized || extent*dy>1 ? 1 : 1000;
  const unit = normalized ? "σ" : factor===1 ? "m" : "mm";
  const target = Math.max(44,w/11)*factor/scale;
  const decade = 10**Math.floor(Math.log10(target));
  const tick = [1,2,2.5,5,10].find(t=>t*decade>=target)*decade;
  const step = tick*scale/factor;
  const tickText = i => Number((i*tick).toPrecision(4));
  let svg = "";
  for (let i=-Math.floor(dx/step); i<=dx/step; i++) {
    svg += line(x+i*step,y-dy,x+i*step,y+dy,i ? "grid":"axis");
    svg += label(x+i*step,y+dy+19,tickText(i));
  }
  for (let i=-Math.floor(dy/step); i<=dy/step; i++) {
    svg += line(x-dx,y-i*step,x+dx,y-i*step,i ? "grid":"axis");
    svg += label(x-dx-9,y-i*step+4,tickText(i),"end");
  }
  svg += label(x-dx,18,"N / "+unit,"start")+label(x+dx,18,"E / "+unit,"end");
  svg += `<ellipse cx="${x}" cy="${y}" rx="${a*scale}" ry="${b*scale}" transform="rotate(${-angle} ${x} ${y})" fill="var(--ring)" fill-opacity=".055" stroke="var(--ring)" stroke-width="1.6"/>`;
  for (const [i,[e,n]] of pts.entries()) {
    const row = report.samples[i], px = x+e*scale, py = y-n*scale;
    const title = `<title>#${row.seed} · ${fmt(row.error_h_m)} · NEES ${row.horizontal_nees.toFixed(2)}</title>`;
    svg += row.covered ? `<circle data-index="${i}" class="dot" cx="${px}" cy="${py}" r="4.4">${title}</circle>`
      : `<rect data-index="${i}" class="dot out" x="${px-4}" y="${py-4}" width="8" height="8" transform="rotate(45 ${px} ${py})">${title}</rect>`;
  }
  const [e,n] = pts[selected];
  svg += `<circle class="active" cx="${x+e*scale}" cy="${y-n*scale}" r="8"/>`;
  return {
    label:normalized ? tr("各次标准化水平误差与名义 95% 界限") : tr("东向与北向误差散点图，原点为真值"),
    svg,
    legend:'<span>'+th("覆盖")+'</span><span class="out">'+th("未覆盖")+'</span><span class="bound">'+(normalized?th("95% 界限"):th("所选试验的 95% 椭圆"))+'</span>',
    caption:normalized ? tr("每个点按各自协方差标准化。圆内为覆盖，半径 √5.991。平均 NEES 为 ")+report.statistics.mean_nees.toFixed(2)+tr("。")
      : tr("原点为真值。点的形状按各自椭圆判定，图中仅绘制所选种子的误差界。点击散点查看该次试验。"),
  };
}

function sky(row,w,h) {
  const x = w/2, y = h/2, radius = Math.min(x,y)-32;
  let svg = line(x-radius,y,x+radius,y,"axis")+line(x,y-radius,x,y+radius,"axis");
  for (const el of [0,30,60]) {
    const r = radius*(90-el)/90;
    svg += `<circle class="grid" cx="${x}" cy="${y}" r="${r}" fill="none"/>`;
    svg += label(x+r*.707+8,y-r*.707-6,el+"°");
  }
  svg += label(x,y-radius-10,"N")+label(x,y+radius+20,"S")+label(x+radius+15,y+4,"E")+label(x-radius-15,y+4,"W");
  row.sky_deg.forEach(([el,az],i)=>{
    const r = radius*(90-el)/90, rad = az*Math.PI/180;
    const px=x+r*Math.sin(rad), py=y-r*Math.cos(rad);
    svg += `<circle cx="${px}" cy="${py}" r="6" fill="var(--hot)" stroke="var(--vi-deep)"><title>S${i+1} · ${el.toFixed(2)}° / ${az.toFixed(2)}°</title></circle>`;
  });
  return { label:tr("所选种子首历元天空图"),svg,legend:"<span>"+th("首历元合成卫星 · ")+row.sky_deg.length+"</span>",caption:tr("圆心为天顶，外圈为地平线。方位角自北向东递增。悬停查看仰角和方位角。")};
}
