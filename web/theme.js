(function () {
  "use strict";

  const THEMES = {
  "electric-orbit": {
    "label": "01 电光轨道",
    "hex": "#007BFF",
    "tokens": {
      "--primary": "#007BFF",
      "--secondary": "#FF3733",
      "--accent": "#F4F764",
      "--navy": "#F1F5F9",
      "--blue": "#007BFF",
      "--dark": "#0D1721",
      "--cloud": "#0D1721",
      "--card": "#1F2932",
      "--line": "#3F4851",
      "--muted": "#B1B7BD",
      "--panel": "#1B242E",
      "--success": "#176E55",
      "--warning": "#845A0B",
      "--danger": "#C01C34",
      "--on-primary": "#000000",
      "--theme-primary-rgb": "0,123,255",
      "--theme-deep-rgb": "13,23,33"
    },
    "palette": {
      "primary": "#007BFF",
      "secondary": "#FF3733",
      "accent": "#F4F764",
      "deep": "#0D1721",
      "surface": "#F1F5F9",
      "ink": "#122A44",
      "card": "#FCFDFE",
      "muted": "#627180",
      "line": "#C9D0D8",
      "success": "#176E55",
      "warning": "#845A0B",
      "danger": "#C01C34",
      "primaryOnLight": "#006CE0",
      "primaryOnDark": "#007BFF",
      "planetOnLight": "#E00400",
      "planetOnDark": "#FF3733"
    }
  },
  "aurora-jump": {
    "label": "02 极光跃迁",
    "hex": "#12D6B0",
    "tokens": {
      "--primary": "#12D6B0",
      "--secondary": "#CE43EF",
      "--accent": "#F7DA64",
      "--navy": "#F1F9F7",
      "--blue": "#12D6B0",
      "--dark": "#0D211D",
      "--cloud": "#0D211D",
      "--card": "#1F322E",
      "--line": "#3F514D",
      "--muted": "#B1BDBA",
      "--panel": "#1B2E2A",
      "--success": "#18724E",
      "--warning": "#7B610A",
      "--danger": "#C01C2E",
      "--on-primary": "#000000",
      "--theme-primary-rgb": "18,214,176",
      "--theme-deep-rgb": "13,33,29"
    },
    "palette": {
      "primary": "#12D6B0",
      "secondary": "#CE43EF",
      "accent": "#F7DA64",
      "deep": "#0D211D",
      "surface": "#F1F9F7",
      "ink": "#12443B",
      "card": "#FCFEFD",
      "muted": "#597570",
      "line": "#C9D8D5",
      "success": "#18724E",
      "warning": "#7B610A",
      "danger": "#C01C2E",
      "primaryOnLight": "#0B816A",
      "primaryOnDark": "#12D6B0",
      "planetOnLight": "#BA13E2",
      "planetOnDark": "#CE43EF"
    }
  },
  "nebula-spectrum": {
    "label": "03 星云光谱",
    "hex": "#A15AFF",
    "tokens": {
      "--primary": "#A15AFF",
      "--secondary": "#FF33FC",
      "--accent": "#647AF7",
      "--navy": "#F4F1F9",
      "--blue": "#A15AFF",
      "--dark": "#160D21",
      "--cloud": "#160D21",
      "--card": "#281F32",
      "--line": "#473F51",
      "--muted": "#B6B1BD",
      "--panel": "#231B2E",
      "--success": "#176E56",
      "--warning": "#7B5C0A",
      "--danger": "#BC1D1B",
      "--on-primary": "#000000",
      "--theme-primary-rgb": "161,90,255",
      "--theme-deep-rgb": "22,13,33"
    },
    "palette": {
      "primary": "#A15AFF",
      "secondary": "#FF33FC",
      "accent": "#647AF7",
      "deep": "#160D21",
      "surface": "#F4F1F9",
      "ink": "#281244",
      "card": "#FDFCFE",
      "muted": "#776989",
      "line": "#CFC9D8",
      "success": "#176E56",
      "warning": "#7B5C0A",
      "danger": "#BC1D1B",
      "primaryOnLight": "#8D36FF",
      "primaryOnDark": "#A15AFF",
      "planetOnLight": "#C200BF",
      "planetOnDark": "#FF33FC"
    }
  },
  "solar-storm": {
    "label": "04 太阳风暴",
    "hex": "#FF6A3D",
    "tokens": {
      "--primary": "#FF6A3D",
      "--secondary": "#33FFC8",
      "--accent": "#648BF7",
      "--navy": "#F9F3F1",
      "--blue": "#FF6A3D",
      "--dark": "#21120D",
      "--cloud": "#21120D",
      "--card": "#32241F",
      "--line": "#51443F",
      "--muted": "#BDB4B1",
      "--panel": "#2E201B",
      "--success": "#176E56",
      "--warning": "#7F5C0A",
      "--danger": "#BC251B",
      "--on-primary": "#000000",
      "--theme-primary-rgb": "255,106,61",
      "--theme-deep-rgb": "33,18,13"
    },
    "palette": {
      "primary": "#FF6A3D",
      "secondary": "#33FFC8",
      "accent": "#648BF7",
      "deep": "#21120D",
      "surface": "#F9F3F1",
      "ink": "#441E12",
      "card": "#FEFDFC",
      "muted": "#806A62",
      "line": "#D8CDC9",
      "success": "#176E56",
      "warning": "#7F5C0A",
      "danger": "#BC251B",
      "primaryOnLight": "#D13000",
      "primaryOnDark": "#FF6A3D",
      "planetOnLight": "#00805D",
      "planetOnDark": "#33FFC8"
    }
  },
  "deep-space-oasis": {
    "label": "05 深空绿洲",
    "hex": "#15BDAD",
    "tokens": {
      "--primary": "#15BDAD",
      "--secondary": "#EB47A9",
      "--accent": "#F79F64",
      "--navy": "#F1F9F8",
      "--blue": "#15BDAD",
      "--dark": "#0D211F",
      "--cloud": "#0D211F",
      "--card": "#1F3230",
      "--line": "#3F514F",
      "--muted": "#B1BDBB",
      "--panel": "#1B2E2C",
      "--success": "#176E54",
      "--warning": "#7F5D0A",
      "--danger": "#C51C1E",
      "--on-primary": "#000000",
      "--theme-primary-rgb": "21,189,173",
      "--theme-deep-rgb": "13,33,31"
    },
    "palette": {
      "primary": "#15BDAD",
      "secondary": "#EB47A9",
      "accent": "#F79F64",
      "deep": "#0D211F",
      "surface": "#F1F9F8",
      "ink": "#124440",
      "card": "#FCFEFE",
      "muted": "#597573",
      "line": "#C9D8D7",
      "success": "#176E54",
      "warning": "#7F5D0A",
      "danger": "#C51C1E",
      "primaryOnLight": "#0E7D72",
      "primaryOnDark": "#15BDAD",
      "planetOnLight": "#D41788",
      "planetOnDark": "#EB47A9"
    }
  },
  "acid-future": {
    "label": "06 酸性未来",
    "hex": "#CBEA35",
    "tokens": {
      "--primary": "#CBEA35",
      "--secondary": "#46CFEC",
      "--accent": "#F764DE",
      "--navy": "#F7F9F1",
      "--blue": "#CBEA35",
      "--dark": "#1E210D",
      "--cloud": "#1E210D",
      "--card": "#2F321F",
      "--line": "#4E513F",
      "--muted": "#BABDB1",
      "--panel": "#2B2E1B",
      "--success": "#176E5A",
      "--warning": "#895B0B",
      "--danger": "#C51C1C",
      "--on-primary": "#000000",
      "--theme-primary-rgb": "203,234,53",
      "--theme-deep-rgb": "30,33,13"
    },
    "palette": {
      "primary": "#CBEA35",
      "secondary": "#46CFEC",
      "accent": "#F764DE",
      "deep": "#1E210D",
      "surface": "#F7F9F1",
      "ink": "#3C4412",
      "card": "#FDFEFC",
      "muted": "#717559",
      "line": "#D5D8C9",
      "success": "#176E5A",
      "warning": "#895B0B",
      "danger": "#C51C1C",
      "primaryOnLight": "#67790D",
      "primaryOnDark": "#CBEA35",
      "planetOnLight": "#0F7D94",
      "planetOnDark": "#46CFEC"
    }
  }
};
  const STORAGE_KEY = "leosop.theme";
  const DEFAULT_THEME = "electric-orbit";
  // Approved VI preset roles are kept separate from the legacy dark UI aliases.
  let current = DEFAULT_THEME;
  const svgCache = new Map();

  const root = document.documentElement;
  const store = {
    get() { try { return localStorage.getItem(STORAGE_KEY); } catch (e) { return null; } },
    set(value) { try { localStorage.setItem(STORAGE_KEY, value); } catch (e) { /* ignore */ } }
  };

  function themeFor(key) {
    return THEMES[key] || THEMES[DEFAULT_THEME];
  }

  async function fetchText(url) {
    const response = await fetch(url, { cache: "no-cache" });
    if (!response.ok) throw new Error("failed to load " + url);
    return response.text();
  }

  async function themedSvg(url, theme) {
    const key = url + "|" + current;
    if (svgCache.has(key)) return svgCache.get(key);
    let text = await fetchText(url);
    const documentSvg = new DOMParser().parseFromString(text, "image/svg+xml");
    const svg = documentSvg.documentElement;
    if (svg.dataset.colorMode === "monochrome") return url;
    const roles = theme.palette;
    const light = url.endsWith("favicon.svg");
    const orbit = light ? roles.primaryOnLight : roles.primaryOnDark;
    const planet = light ? roles.planetOnLight : roles.planetOnDark;
    for (const el of svg.querySelectorAll("[fill], [stroke]")) {
      if (el.closest("mask")) continue;
      if (el.dataset.strokeRole === "planet") el.setAttribute("stroke", planet);
      const fill = el.getAttribute("fill")?.toLowerCase();
      if (fill === "#edf4ff") el.setAttribute("fill", roles.surface);
      if (["#007bff", "#006ce0", "#2997ff"].includes(fill)) el.setAttribute("fill", orbit);
    }
    text = new XMLSerializer().serializeToString(svg);
    const blob = new Blob([text], { type: "image/svg+xml" });
    const objectUrl = URL.createObjectURL(blob);
    svgCache.set(key, objectUrl);
    return objectUrl;
  }

  async function recolorLogos(theme) {
    try {
      const [horizontal, icon, favicon] = await Promise.all(
        ["leosop-horizontal-reverse", "leosop-icon-reverse", "favicon"].map(
          name => themedSvg("assets/" + name + ".svg", theme)
        )
      );
      if (theme !== themeFor(current)) return;
      document.querySelectorAll(".brand-wordmark, .footer-logo").forEach((img) => {
        img.src = horizontal;
      });
      document.querySelectorAll(".brand-icon").forEach((img) => {
        img.src = icon;
      });
      document.querySelectorAll('link[rel="icon"][type="image/svg+xml"]').forEach((link) => {
        link.href = favicon;
      });
    } catch (e) {
      /* keep the default SVG if the recolored copy cannot be produced */
    }
  }

  function buildSelect() {
    const actions = document.querySelector(".topbar-actions");
    if (!actions || actions.querySelector(".theme-select")) return;
    const select = document.createElement("select");
    select.id = "theme-select";
    select.className = "theme-select";
    select.setAttribute("aria-label", "配色方案");
    for (const [key, theme] of Object.entries(THEMES)) {
      const option = document.createElement("option");
      option.value = key;
      option.textContent = theme.label;
      select.appendChild(option);
    }
    select.addEventListener("change", () => apply(select.value));
    actions.insertBefore(select, actions.firstChild);
  }

  function apply(key, persist) {
    const theme = themeFor(key);
    current = Object.keys(THEMES).find((name) => THEMES[name] === theme) || DEFAULT_THEME;
    for (const [name, value] of Object.entries(theme.tokens)) {
      root.style.setProperty(name, value);
    }
    for (const [role, value] of Object.entries(theme.palette)) {
      root.style.setProperty("--vi-" + role, value);
    }
    root.dataset.theme = current;
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", theme.tokens["--dark"]);
    document.querySelectorAll(".theme-select").forEach((select) => {
      select.value = current;
    });
    recolorLogos(theme);
    if (persist !== false) store.set(current);
    window.dispatchEvent(new CustomEvent("leosop-theme", { detail: theme }));
  }

  function init() {
    buildSelect();
    const saved = store.get();
    apply(THEMES[saved] ? saved : DEFAULT_THEME, false);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }

  window.LeoSOPTheme = {
    apply,
    themes: THEMES,
    get current() { return current; },
  };
})();
