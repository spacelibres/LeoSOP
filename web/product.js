// Run a complete batch off the main thread. Cancelling terminates the actual
// computation, so an old report can never overwrite a newer experiment.
if (typeof document === "undefined") {
  self.onmessage = async ({ data }) => {
    try {
      const wasm = await import("./pkg/leosop_wasm.js?v=0.1.65");
      await wasm.default();
      self.postMessage({ report: wasm.experiment(data) });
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
    nominal: "四种观测的生成噪声与求解假设一致。",
    spike: "只给首历元第一颗星的伪距增加 1,000 m。",
    noise: "四通道噪声均放大 3 倍。WNBLS 依据相邻观测增量估计噪声尺度。",
    bias: "每星抽取一个标准差 0.25 m 的固定偏差，同时加到伪距和相位。",
    wander: "各星带固定偏差，接收机钟差和钟漂随机变化。模拟静止测站。",
    jump: "一颗星相位跳变 7 周，另一颗星伪距跳变 30 m，均不提供失锁标记。",
    drift: "每颗星路径变化率标准差为 5 mm/s，伪距、相位及多普勒同步变化。",
    combined: "叠加固定偏差、时钟游走、两次跳变和每星线性漂移。",
  };
  const methodKey = cfg => cfg.arc_drift ? "slopes" : cfg.wnbls ? "clock" : cfg.wls ? "wls" : "huber";
  const methodName = cfg => ({slopes:"弧段偏差与漂移",clock:"弧段偏差",huber:"Huber",wls:"WLS"})[methodKey(cfg)];
  let worker, report, current = 0, mode = "plane";
  const plot = $("plot");
  const pick = $("sample");

  function status(text, state = "") {
    $("status").textContent = text;
    $("status").dataset.state = state;
  }

  function resetView(message) {
    worker?.terminate();
    worker = report = null;
    $("scenario-note").textContent = scenarios[$("scenario").value];
    $("complete").hidden = $("fail-list").hidden = true;
    $("empty").hidden = false;
    $("empty").textContent = message;
    $("download").disabled = true;
    $("btn-locate").textContent = "运行实验";
    status(message);
  }

  function run() {
    if (worker) return resetView("已取消，可重新运行。");
    if (!form.reportValidity()) return;
    const data = new FormData(form);
    const method = data.get("method");
    const config = { scenario:data.get("scenario"), wls:method==="wls",
      wnbls:method==="clock" || method==="slopes", arc_drift:method==="slopes" };
    for (const key of ["lat","lon","alt","n_sats","n_epochs","seed","trials"]) {
      config[key] = Number(data.get(key));
    }
    if (config.seed + config.trials - 1 > 4294967295) {
      resetView("种子范围超出上限，请减小起始种子。");
      return;
    }
    resetView("正在生成观测并求解…");
    $("btn-locate").textContent = "取消计算";
    const failed = reason => {
      resetView("本次计算未完成");
      status("计算失败 · " + reason, "error");
    };
    try {
      const job = new Worker(import.meta.url, { type:"module" });
      worker = job;
      job.onerror = e => { if (worker === job) failed(e.message || "无法加载计算模块"); };
      job.onmessage = ({ data }) => {
        if (worker !== job) return;
        job.terminate();
        worker = null;
        if (data.error) return failed(data.error);
        try {
          report = data.report;
          showResults();
        } catch (err) {
          failed(err.message);
        }
      };
    } catch (error) { failed(error.message); return; }
    worker.postMessage(config);
  }

  function showResults() {
    const { samples, failures, solved, config, statistics:s } = report;
    $("btn-locate").textContent = "运行实验";
    $("download").disabled = false;
    $("fail-list").hidden = !failures.length;
    $("fail-list").querySelector("pre").textContent = failures.map(f => "#" + f.seed + " · " + f.reason).join("\n");
    status("种子 " + config.seed + " – " + (config.seed + config.trials - 1) + " · " + methodName(config));
    if (!s) {
      $("empty").textContent = "全部 " + failures.length + " 次试验失败，无法计算统计量。";
      return;
    }
    $("empty").hidden = true;
    $("complete").hidden = false;
    const percent = n => (100*n).toFixed(1) + "%";
    const metric = (id,v,unit) => {
      const u = document.createElement("i");
      u.textContent = unit;
      $(id).replaceChildren(v,u);
    };
    const length = (id,x) => metric(id, ...distance(x));
    length("p95",s.p95_h_m);
    length("rmse",s.rmse_h_m);
    $("median").textContent = "中位数 " + fmt(s.median_h_m);
    $("rmse3").textContent = "三维 " + fmt(s.rmse_3d_m);
    metric("coverage",(s.coverage*100).toFixed(1),"%");
    $("coverage").classList.toggle("low",s.wilson95[1] < 0.95);
    $("interval").textContent = "95% CI " + s.wilson95.map(percent).join(" – ");
    metric("count",solved.toString(),"/ " + config.trials);
    $("fails").textContent = "失败 " + failures.length + " 次 · 覆盖 " + s.covered + " 次";
    $("spatial").textContent = fmt(s.p95_3d_m);
    $("cm-hits").textContent = s.within_1cm_3d+" / "+config.trials;
    const warning = $("trend-alert");
    warning.textContent = s.drift_warnings ? s.drift_warnings+" 次相位趋势异常，请检查漂移模型" :
      config.n_sats+" 星 · "+((config.n_epochs-1)*report.epoch_interval_s).toFixed(1)+" s";
    warning.classList.toggle("low",s.drift_warnings>0);
    pick.replaceChildren(...samples.map((row,i) => new Option("#"+row.seed,i)));
    select(0);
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

  function select(i) {
    const sample = report.samples[i];
    if (!sample) return;
    current = i;
    pick.value = String(i);
    $("prev").disabled = !i;
    $("next").disabled = i === report.solved-1;
    const { covered, ellipse:h, diagnostics:d, error_enu_m:[east,north,up] } = sample;
    $("hit").textContent = covered ? "真值在 95% 椭圆内" : "真值在 95% 椭圆外";
    $("hit").classList.toggle("miss",!covered);
    if (d.drift_warning) {
      $("hit").textContent="相位趋势异常 · 谨慎使用";
      $("hit").classList.add("miss");
    }
    rows("detail",[
      ["东向误差",fmt(east)],["北向误差",fmt(north)],["垂直误差",fmt(up)],
      ["三维误差",fmt(sample.error_3d_m)],["长半轴 / 短半轴",fmt(h.major95_m)+" / "+fmt(h.minor95_m)],
      ["垂直标准差",fmt(sample.sigma_v_m)],["水平 NEES",sample.horizontal_nees.toFixed(2)],
      ["降权观测组",d.downweighted_blocks+" / "+d.observations],["迭代 / 自由度",d.iterations+" / "+d.degrees_of_freedom],
    ]);
    rows("residuals",[
      ["纬度",sample.lat_deg.toFixed(9)+"°"],["经度",sample.lon_deg.toFixed(9)+"°"],["椭球高",sample.alt_m.toFixed(3)+" m"],
      [report.config.wnbls ? "相对钟差" : "首历元钟差",sample.clock_bias_ns.toFixed(2)+" ns"],["最大近整偏差",sample.max_ambiguity_fraction.toFixed(3)+" 周"],
      ...(report.config.wnbls ? [["弧段 / 自动切分",d.arcs+" / "+d.automatic_splits],
        ["噪声尺度",d.sigma_scale.toFixed(2)+" ×"],["相位趋势分数",d.phase_trend.toFixed(2)]] : []),
      ["伪距 RMS",fmt(d.rms[0])],["相位 RMS",fmt(d.rms[1])],
      ["多普勒 RMS",fmt(d.rms[2])+"/s"],["变化率 RMS",fmt(d.rms[3])+"/s²"],
    ]);
    draw();
  }

  function draw() {
    if (!report?.solved) return;
    const sample = report.samples[current];
    const width = plot.clientWidth, height = plot.clientHeight;
    if (width < 100 || height < 100) return;
    const chart = mode === "sky" ? sky(sample,width,height) : scatter(report,current,mode,width,height);
    plot.innerHTML = '<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="'+chart.label+'" viewBox="0 0 '+width+' '+height+'">'+chart.svg+'</svg>';
    $("legend").innerHTML = chart.legend;
    $("caption").textContent = chart.caption;
  }

  plot.addEventListener("click",e=>{
    if (e.target.hasAttribute("data-index")) select(Number(e.target.dataset.index));
  });
  new ResizeObserver(draw).observe(plot);
  $("prev").onclick = () => select(current-1);
  $("next").onclick = () => select(current+1);
  pick.onchange = () => select(Number(pick.value));
  const tabs = document.querySelectorAll("[data-mode]");
  for (const button of tabs) button.onclick = () => {
    mode = button.dataset.mode;
    for (const tab of tabs) tab.setAttribute("aria-pressed",String(tab === button));
    draw();
  };
  form.addEventListener("invalid", e => { if (e.target.closest("#site")) $("site").open = true; }, true);
  form.oninput = () => resetView("参数已更改，请运行实验。");
  // Wait for the browser to restore the controls before validating them.
  form.onreset = () => requestAnimationFrame(() => {
    $("site").open = false;
    runDefaults();
  });
  form.onsubmit = e => { e.preventDefault(); run(); };
  $("download").onclick = () => {
    if (!report) return;
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
    link.download = ["leosop",report.version,report.config.scenario,methodKey(report.config),report.config.n_sats,report.config.n_epochs,report.config.seed].join("-")+".json";
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  };
  // Load the archived native report only when the reference table opens.
  const reference = $("reference");
  const openReference = () => {
    if (location.hash === "#reference") reference.open = true;
  };
  document.querySelector('a[href="#reference"]').onclick = () => { reference.open = true; };
  window.addEventListener("hashchange",openReference);
  reference.ontoggle = async () => {
    const body = $("benchmarks"), info = $("benchmark-info");
    if (!reference.open || body.rows.length || reference.dataset.loading) return;
    reference.dataset.loading = "true";
    info.textContent = "读取基准结果…";
    try {
      const [baseline, precision] = await Promise.all(["calibration","precision"].map(async file => {
        const resp = await fetch("./data/"+file+".json?v=0.1.65");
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
        button.textContent = "复跑";
        button.setAttribute("aria-label","复跑"+name+" "+method+" "+cfg.n_sats+" 星 "+cfg.n_epochs+" 历元");
        button.onclick = () => {
          for (const [key,val] of Object.entries(cfg)) {
            if (typeof val !== "boolean") form.elements.namedItem(key).value = val;
          }
          form.elements.namedItem("method").value = methodKey(cfg);
          $("site").open = false;
          document.getElementById("results").scrollIntoView({block:"center"});
          runDefaults();
        };
        row.insertCell().appendChild(button);
      }
      info.textContent = "WNBLS 归档 v"+precision[0].version+" · 旧基线 v"+baseline[0].version+" 未存三维分位数和达标次数，复跑可查看。滚动表格可见复跑按钮。";
    } catch (err) {
      body.replaceChildren();
      info.textContent = "基准结果载入失败，关闭后重新打开可重试。";
    } finally { delete reference.dataset.loading; }
  };
  openReference();

  const dialog = $("globe");
  $("globe-open").onclick = async () => {
    dialog.showModal();
    try { await import("./orbit3d.js?v=0.1.65"); }
    catch { dialog.querySelector("p").textContent = "轨道模块加载失败。"; }
    if (dialog.querySelector(".orbit-no-webgl")) dialog.querySelector("p").textContent = "当前浏览器不支持 WebGL。";
  };
  $("globe-close").onclick = () => dialog.close();
  function runDefaults() { resetView(""); run(); }
  runDefaults();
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
    label:normalized ? "各次标准化水平误差与名义 95% 界限" : "东向与北向误差散点图，原点为真值",
    svg,
    legend:'<span>覆盖</span><span class="out">未覆盖</span><span class="bound">'+(normalized?"95% 界限":"所选试验的 95% 椭圆")+'</span>',
    caption:normalized ? "每个点按各自协方差标准化。圆内为覆盖，半径 √5.991。平均 NEES 为 "+report.statistics.mean_nees.toFixed(2)+"。"
      : "原点为真值。点的形状按各自椭圆判定，图中仅绘制所选种子的误差界。点击散点查看该次试验。",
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
  return { label:"所选种子首历元天空图",svg,legend:"<span>首历元合成卫星 · "+row.sky_deg.length+" 颗</span>",caption:"圆心为天顶，外圈为地平线。方位角自北向东递增。悬停查看仰角和方位角。"};
}
