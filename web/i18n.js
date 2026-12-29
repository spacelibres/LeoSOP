import { languages } from "./languages.js?v=0.1.106";

const preference = "leosop.language";
const source = "zh-CN";
const version = new URL(import.meta.url).searchParams.get("v");
let messages = {};
let language = source;
let rtl = false;

// Only catalogue keys from the UI go through here. Station names, uploaded
// data, solver output, exports and numeric input values are never translated.
export function tr(text) {
  const key = text.trim();
  const output = Object.hasOwn(messages,key) ? text.replace(key,()=>messages[key]) : text;
  // Unicode mirrors mathematical relations in RTL text. Isolate complete
  // expressions so the inequality and the order of its operands stay intact.
  return rtl ? output.replace(/eᵀS⁻¹e ≤ 5\.991|[≤≥]\s*\d+(?:\.\d+)?(?: cm|°)?/gu,"\u2066$&\u2069") : output;
}

// For the few existing result templates that construct HTML.
export function th(text) {
  return tr(text).replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;")
    .replaceAll('"',"&quot;").replaceAll("'","&#39;");
}

const aliases = {
  no:"nb", tl:"fil", ak:"tw", kok:"gom", mni:"mni-Mtei",
  "zh-Hans":source, "zh-TW":"zh-Hant",
};
export function match(tag) {
  if (!tag) return;
  try {
    const locale = new Intl.Locale(tag.replaceAll("_","-"));
    const base = locale.language;
    const script = locale.maximize().script;
    for (const key of [base+"-"+script, locale.baseName, base]) {
      const code = Object.hasOwn(aliases,key) ? aliases[key] : key;
      if (Object.hasOwn(languages,code)) return code;
    }
  } catch { /* Ignore malformed preferences, including arbitrary URL paths. */ }
}

export function direction(code) {
  const locale = new Intl.Locale(code);
  if (/^(Arab|Hebr|Thaa|Nkoo|Adlm|Syrc|Rohg)$/.test(locale.maximize().script)) return "rtl";
  return locale.getTextInfo?.().direction || locale.textInfo?.direction || "ltr";
}

async function load(code) {
  if (code === source) return {};
  const controller = new AbortController();
  const timeout = setTimeout(()=>controller.abort(),5000);
  try {
    const response = await fetch(new URL("./locales/"+code+".json?v="+version, import.meta.url),
      {signal:controller.signal});
    if (!response.ok) return;
    const pack = await response.json();
    if (Object.keys(pack).length === 591 && typeof pack["选择语言"] === "string" &&
        Object.values(pack).every(value=>typeof value === "string" && value.trim())) return pack;
  } catch { /* A failed translation must never prevent the instrument starting. */ }
  finally { clearTimeout(timeout); }
}

function localiseDocument() {
  document.documentElement.lang = language;
  document.documentElement.dir = direction(language);
  rtl = document.documentElement.dir === "rtl";
  if (language === source) return;
  // A single pass at module start, before any experiment or file import.
  const walker = document.createTreeWalker(document, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) {
    const node = walker.currentNode;
    if (!node.parentElement || node.parentElement.closest("script,style,pre,code,textarea,[translate=no]")) continue;
    const key = node.data.trim();
    if (!Object.hasOwn(messages,key) && !(rtl && /[≤≥]/.test(key))) continue;
    node.data = tr(node.data);
    if (node.previousSibling?.matches?.("a") && !/^[.,，。]/.test(node.data)) node.data = " "+node.data;
    if (node.nextSibling?.matches?.("a")) node.data += " ";
  }
  for (const attr of ["aria-label","title","placeholder","alt","content"]) {
    for (const el of document.querySelectorAll("["+attr+"]")) {
      const key = el.getAttribute(attr);
      if (Object.hasOwn(messages,key)) el.setAttribute(attr,tr(key));
    }
  }
}

function nameOf(code,locale) {
  const [native,english] = languages[code];
  if (code === locale) return native;
  try {
    const names = new Intl.DisplayNames([locale,"en"],{type:"language",fallback:"none"});
    return names.of(code) || english;
  } catch { return english; }
}

function create(tag, parent, label) {
  const node = document.createElement(tag);
  if (label) node.textContent = label;
  parent.append(node);
  return node;
}

function choose(code) {
  try {
    if (code) localStorage.setItem(preference,code);
    else localStorage.removeItem(preference);
  } catch { /* The URL continues to work with site storage disabled. */ }
  const url = new URL(location.href);
  if (code) url.searchParams.set("lang",code);
  else url.searchParams.delete("lang");
  if (url.href === location.href) location.reload();
  else location.assign(url);
}

function picker(explicit, fallback) {
  const actions = document.querySelector("#monitor > header, .topbar-actions");
  if (!actions) return;
  const button = create("button",actions);
  button.type = "button";
  button.id = "language";
  button.setAttribute("aria-haspopup","dialog");
  button.title = tr("选择语言")+" · "+nameOf(language,language);
  button.setAttribute("aria-label",button.title);
  button.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.65" aria-hidden="true"><circle cx="12" cy="12" r="9.5"/><ellipse cx="12" cy="12" rx="4" ry="9.5"/><path d="M2.5 12h19"/></svg>';
  create("span",button,nameOf(language,language));
  if (fallback) {
    const status = create("div",document.body,tr("语言包未能加载，已使用备用语言。"));
    status.id = "language-notice";
    status.setAttribute("role","status");
    setTimeout(()=>status.remove(),7000);
  }
  button.onclick = () => {
    const panel = create("dialog",document.body);
    panel.id = "languages";
    panel.setAttribute("aria-labelledby","languages-title");
    const heading = create("div",panel);
    create("h2",heading,tr("选择语言")).id = "languages-title";
    const close = create("button",heading,"×");
    close.setAttribute("aria-label",tr("关闭"));
    close.onclick = ()=>panel.close();
    const search = create("input",panel);
    search.type = "search";
    search.autofocus = true;
    search.dir = "auto";
    search.placeholder = tr("搜索语言");
    search.setAttribute("aria-label",search.placeholder);
    const auto = create("button",panel,tr("跟随浏览器"));
    auto.setAttribute("aria-pressed",String(!explicit));
    auto.onclick = ()=>choose(null);
    const list = create("div",panel);
    list.className = "language-list";
    const empty = create("p",panel,tr("没有匹配的语言"));
    empty.hidden = true;
    const normal = s=>s.normalize("NFKD").replace(/\p{M}/gu,"").toLowerCase().trim();
    const options = Object.keys(languages).map(code=>({
      code, native:nameOf(code,code), local:nameOf(code,language),
    })).sort((a,b)=>a.local.localeCompare(b.local,language));
    for (const {code,native,local} of options) {
      const item = create("button",list);
      item.dataset.locale = code;
      item.setAttribute("aria-pressed",String(code===language));
      const label = create("bdi",item,native);
      label.lang = code;
      create("small",item,local===native ? code : local+" · "+code);
      item.dataset.search = normal([native,local,code,languages[code][1]].join(" "));
      item.onclick = ()=>choose(code);
    }
    const note = create("p",panel);
    note.textContent = (language===source || language==="en" ? "" : tr("机器翻译")+" · Google Translate. ")+
      tr("切换语言会重新加载页面，未保存的输入和本地录波将被清除。");
    search.oninput = ()=>{
      const query = normal(search.value);
      for (const item of list.children) item.hidden = !item.dataset.search.includes(query);
      empty.hidden = !!list.querySelector("button:not([hidden])");
      list.scrollTop = 0;
    };
    search.onkeydown = event=>{
      if (event.isComposing) return;
      if (event.key==="ArrowDown") list.querySelector("button:not([hidden])")?.focus();
      if (event.key==="Enter") {
        const matches = list.querySelectorAll("button:not([hidden])");
        const exact = Array.from(matches).find(item=>item.dataset.locale.toLowerCase()===normal(search.value));
        if (matches.length===1) matches[0].click();
        else exact?.click();
      }
    };
    panel.onclose = ()=>panel.remove();
    panel.showModal();
    search.focus();
  };
}

async function initialise() {
  let saved;
  try { saved = localStorage.getItem(preference); } catch { /* optional */ }
  const requested = new URL(location.href).searchParams.get("lang");
  const explicit = match(requested) || match(saved);
  const target = explicit || (navigator.languages || []).map(match).find(Boolean) || match(navigator.language) || "en";
  for (const candidate of new Set([target,"en",source])) {
    const result = await load(candidate);
    if (result) { language = candidate; messages = result; break; }
  }
  localiseDocument();
  // The compact monitor and the theme menu can be narrower than a translated
  // option. Keep the full active label available without opening the menu.
  for (const select of document.querySelectorAll("#theme-select, #mode, #settings select")) {
    const describe = () => { select.title = select.selectedOptions[0]?.text || ""; };
    describe();
    select.addEventListener("change",describe);
    select.form?.addEventListener("reset",()=>queueMicrotask(describe));
  }
  if (explicit) {
    for (const a of document.querySelectorAll("a[href]")) {
      const href = a.getAttribute("href");
      if (!/^(index|downlink|selftest|advanced)\.html(?:#|$)/.test(href)) continue;
      const url = new URL(a.href);
      url.searchParams.set("lang",explicit);
      a.href = url;
    }
  }
  picker(explicit,target!==language);
}

// Also imported by the calculation worker and the Node WASM smoke test.
if (typeof document !== "undefined") await initialise();
