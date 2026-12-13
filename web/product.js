import init, * as wasm from "./pkg/leosop_wasm.js?v=0.1.34";

const $ = (id) => document.getElementById(id);
const fmt = (x, d = 2) => (Number.isFinite(x) ? x.toFixed(d) : "—");
const css = (name, fallback) =>
  getComputedStyle(document.documentElement).getPropertyValue(name).trim() || fallback;

function readInputs() {
  return {
    rover: {
      lat: parseFloat($("rover-lat").value),
      lon: parseFloat($("rover-lon").value),
      alt: parseFloat($("rover-alt").value),
    },
    nSats: parseInt($("n-sats").value, 10),
    nEpochs: parseInt($("n-epochs").value, 10),
    seed: parseInt($("seed").value, 10) || 0,
  };
}

function qualityClass(q) {
  if (q === "优") return "q-good";
  if (q === "良") return "q-warn";
  return "q-bad";
}

function fixLabel(status) {
  if (status === "float-near-integer") return "浮点近整";
  if (status === "float") return "浮点";
  if (status === "float-weak") return "浮点偏弱";
  return status || "—";
}

// Plotly (4.5 MB) is only needed for the result map; load it on first use so
// it does not block the first paint or the WASM startup.
let plotlyReady = null;
function loadPlotly() {
  if (window.Plotly) return Promise.resolve(window.Plotly);
  if (!plotlyReady) {
    plotlyReady = new Promise((resolve, reject) => {
      const s = document.createElement("script");
      s.src = "plotly.min.js";
      s.charset = "utf-8";
      s.onload = () => resolve(window.Plotly);
      s.onerror = () => reject(new Error("地图库加载失败"));
      document.head.appendChild(s);
    });
  }
  return plotlyReady;
}

function drawMap(r) {
  const traces = [
    {
      type: "scattergeo",
      mode: "markers+text",
      lat: [r.true_lat_deg],
      lon: [r.true_lon_deg],
      text: ["真值"],
      textposition: "top center",
      marker: { size: 11, color: css("--success", "#176E55") },
      name: "真值",
    },
    {
      type: "scattergeo",
      mode: "markers+text",
      lat: [r.lat_deg],
      lon: [r.lon_deg],
      text: ["单站解"],
      textposition: "bottom center",
      marker: { size: 15, color: css("--primary", "#007BFF"), symbol: "x" },
      name: "单站解",
    },
  ];
  const layout = {
    paper_bgcolor: css("--dark", "#0D1721"),
    font: { color: css("--navy", "#F1F5F9"), size: 12 },
    margin: { l: 0, r: 0, t: 0, b: 0 },
    showlegend: true,
    legend: { orientation: "h", x: 0, y: 1.02, bgcolor: "rgba(0,0,0,0)" },
    geo: {
      scope: "world",
      projection: { type: "natural earth", scale: 6 },
      center: { lat: r.true_lat_deg, lon: r.true_lon_deg },
      showland: true,
      landcolor: css("--panel", "#1B242E"),
      showocean: true,
      oceancolor: css("--dark", "#0D1721"),
      showcountries: true,
      countrycolor: css("--line", "#3F4851"),
      bgcolor: css("--dark", "#0D1721"),
    },
  };
  $("map").textContent = "地图加载中…";
  loadPlotly()
    .then((Plotly) => {
      $("map").textContent = "";
      return Plotly.newPlot("map", traces, layout, { displayModeBar: false });
    })
    .catch((err) => {
      $("map").textContent = "地图不可用：" + err.message;
    });
}

function renderSuggestions(notes) {
  const list = $("suggest");
  list.innerHTML = "";
  const items = notes && notes.length ? notes : ["结果稳定，可直接使用。"];
  for (const text of items) {
    const li = document.createElement("li");
    li.textContent = text;
    list.appendChild(li);
  }
}

let lastRender = null;

function render(r) {
  lastRender = r;
  $("result-empty").hidden = true;
  $("result").hidden = false;

  $("quality").textContent = "可信度 " + r.quality;
  $("quality").className = "quality " + qualityClass(r.quality);

  const acc = r.accuracy_95_m;
  $("accuracy").textContent = Number.isFinite(acc) ? "±" + fmt(acc, 2) + " m" : "±— m";

  $("lat").textContent = fmt(r.lat_deg, 9);
  $("lon").textContent = fmt(r.lon_deg, 9);
  $("alt").textContent = fmt(r.alt_m, 3);

  renderSuggestions(r.suggestions);

  $("used").textContent = r.n_sats + " 颗";
  $("epochs").textContent = r.n_epochs + " 历元";
  $("sigma-h").textContent = fmt(r.accuracy_h_m, 3) + " m";

  $("det-h").textContent = fmt(r.accuracy_h_m, 3) + " m";
  $("det-v").textContent = fmt(r.accuracy_v_m, 3) + " m";
  $("error").textContent = fmt(r.error_3d_m, 4) + " m";
  $("err-hv").textContent = fmt(r.error_h_m, 4) + " / " + fmt(r.error_v_m, 4) + " m";
  $("fix").textContent = fixLabel(r.fix_status);
  $("amb").textContent = fmt(r.max_ambiguity_fraction * 100, 1) + "%";
  $("clock").textContent = fmt(r.clock_bias_ns, 1) + " ns";

  drawMap(r);
}

function locate() {
  const { rover, nSats, nEpochs, seed } = readInputs();
  const btn = $("btn-locate");
  btn.disabled = true;
  btn.textContent = "定位中…";
  setTimeout(() => {
    try {
      const r = wasm.localize_single_demo(
        rover.lat, rover.lon, rover.alt,
        nSats, nEpochs, seed,
      );
      render(r);
    } catch (e) {
      $("result-empty").hidden = false;
      $("result").hidden = true;
      $("result-empty").textContent = "定位失败：" + (e && e.message ? e.message : e);
    } finally {
      btn.disabled = false;
      btn.textContent = "单站定位";
    }
  }, 30);
}

window.addEventListener("leosop-theme", () => {
  if (lastRender) drawMap(lastRender);
});

init()
  .then(() => {
    $("version").textContent = "v" + wasm.version();
    $("btn-locate").addEventListener("click", locate);
    locate();
  })
  .catch((err) => {
    $("version").textContent = "WASM 加载失败: " + err;
    $("result-empty").textContent = "WASM 加载失败：" + err;
  });
