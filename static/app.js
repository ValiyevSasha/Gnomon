"use strict";

const S = {
  params: Object.assign({ file_id: "sample", sens: 2.0, gap: 1, min_days: 3, min_kwh: "auto" },
    JSON.parse(localStorage.getItem("gnomon-params") || "{}")),
  data: null,
  page: "icmal",
  rendered: {},
  sel: null,
  fPart: "", fKind: "", fSort: "date",
  day: 0, timer: null, seen: 0,
  repMode: "tpl", ai: null,
  chat: [], chatSug: null, chatBusy: false,
};

const COL = {
  act: "#1d4ed8", exp: "#64748b", waste: "#dc2626", wasteSoft: "rgba(220,38,38,.10)",
  ok: "#047857", ink: "#0f172a", ink2: "#334155", ink3: "#64748b", line: "#e2e8f0", grid: "#f1f5f9",
  heat: "#d97706", mild: "#0284c7",
};
const MONTHS = ["Yan", "Fev", "Mar", "Apr", "May", "İyn", "İyl", "Avq", "Sen", "Okt", "Noy", "Dek"];
const MONTHS_FULL = ["yanvar", "fevral", "mart", "aprel", "may", "iyun", "iyul", "avqust", "sentyabr", "oktyabr", "noyabr", "dekabr"];
const WEEK = ["bazar ertəsi", "çərşənbə axşamı", "çərşənbə", "cümə axşamı", "cümə", "şənbə", "bazar"];
const PART_HOURS = { "gecə": 6, "səhər tezdən": 3, "iş saatları": 10, "axşam": 5, "qeyri-iş günü": 24, "bütün gün": 24 };
const PAGES = {
  bina: ["Bina 3D", () => "Binanın 3D modeli və saatlıq enerji vəziyyəti; çertyoj yükləyib modeli yeniləmək olar"],
  icmal: ["İcmal", (d) => `${d.meta["Obyektin adı"] || d.file}. Dövr ${d.audit["dövr"].replace(" — ", " – ")}, ${fmt(d.audit["analizə daxil sətir"])} saatlıq ölçmə`],
  tapintilar: ["Tapıntılar", (d) => `${d.findings.length} tapıntı, cəmi ${fmt(d.kpi.waste)} kVt·saat artıq istehlak`],
  analitika: ["Analitika", () => "Faktiki istehlak, normal yük modeli və onların fərqi"],
  monitor: ["Tarixi monitor", () => "Saatlıq enerji büdcəsi və xəbərdarlıq jurnalının simulyasiyası"],
  fesil: ["Fəsil və avadanlıq", () => "Temperatura görə fəsillər, avadanlıq payları və qərar qaydaları"],
  qenaet: ["Qənaət", () => "Enerji və maliyyə qənaəti, fərziyyələr açıq göstərilir"],
  sohbet: ["Sİ Söhbət", () => "Yüklənmiş dataset üzrə real vaxtlı sual-cavab"],
  hesabat: ["Hesabat", () => "Tapıntıların mühəndis şərhi və rəqəm dəqiqliyi yoxlaması"],
  data: ["Data və ayarlar", () => "Fayl yükləmə, aşkarlama parametrləri və data keyfiyyəti"],
  tarixce: ["Tarixçə", (d) => `Hazırda açıq: ${d.meta["Obyektin adı"] || d.file}`],
};

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
function fmt(n, d = 0) {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  const s = Math.abs(n).toFixed(d).split(".");
  s[0] = s[0].replace(/\B(?=(\d{3})+(?!\d))/g, " ");
  return (n < 0 ? "−" : "") + s.join(",");
}
const mwh = (n, d = 1) => fmt(n / 1000, d);
function dateAz(iso, withYear = false) {
  const d = new Date(iso + "T00:00:00");
  return `${d.getDate()} ${MONTHS_FULL[d.getMonth()]}${withYear ? " " + d.getFullYear() : ""}`;
}
function rangeAz(a, b) {
  if (a === b) return dateAz(a);
  const da = new Date(a), db = new Date(b);
  if (da.getMonth() === db.getMonth()) return `${da.getDate()}–${db.getDate()} ${MONTHS_FULL[db.getMonth()]}`;
  return `${dateAz(a)} – ${dateAz(b)}`;
}
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
function toast(msg) { const t = $("#toast"); t.textContent = msg; t.classList.add("on"); clearTimeout(t._h); t._h = setTimeout(() => t.classList.remove("on"), 2600); }
function qs(extra = {}) { return new URLSearchParams(Object.assign({}, S.params, extra)).toString(); }
function monthTicks() {
  const y = S.data ? S.data.hourly.dates[0].slice(0, 4) : "2025";
  const step = window.innerWidth < 640 ? 2 : 1;
  const idx = MONTHS.map((_, i) => i).filter((i) => i % step === 0);
  return { tickvals: idx.map((i) => `${y}-${String(i + 1).padStart(2, "0")}-15`), ticktext: idx.map((i) => MONTHS[i]), tickangle: 0 };
}
const addDay = (iso, n = 1) => { const d = new Date(iso + "T00:00:00Z"); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };

const BASE = () => ({
  font: { family: "IBM Plex Sans, sans-serif", size: 12, color: COL.ink2 },
  paper_bgcolor: "rgba(0,0,0,0)", plot_bgcolor: "rgba(0,0,0,0)",
  margin: { l: 56, r: 14, t: 8, b: 36 },
  xaxis: { gridcolor: COL.grid, linecolor: COL.line, zeroline: false, tickfont: { color: COL.ink3 }, exponentformat: "none", separatethousands: true },
  yaxis: { gridcolor: COL.grid, linecolor: "rgba(0,0,0,0)", zeroline: false, tickfont: { color: COL.ink3 }, separatethousands: true, exponentformat: "none", tickformat: ",~f" },
  legend: { orientation: "h", x: 0, y: 1.14, font: { color: COL.ink2 } },
  hoverlabel: { bgcolor: COL.ink, bordercolor: COL.ink, font: { color: "#fff", family: "IBM Plex Sans", size: 12.5 }, align: "left" },
  transition: { duration: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 420, easing: "cubic-in-out" },
  separators: ", ",
  bargap: 0.28,
});
const CFG = { displayModeBar: false, responsive: true };
function plot(id, traces, layout) {
  const el = document.getElementById(id);
  if (!el || !window.Plotly) return;
  const base = BASE();
  const L = Object.assign(base, layout || {});
  L.xaxis = Object.assign(base.xaxis, (layout || {}).xaxis || {});
  L.yaxis = Object.assign(base.yaxis, (layout || {}).yaxis || {});
  Plotly.react(el, traces, L, CFG);
  return el;
}

async function load() {
  setStatus("busy", "Analiz gedir");
  document.body.classList.add("loading");
  try {
    const r = await fetch(`/api/analyze?${qs()}`);
    if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
    const next = await r.json();
    if (S.data && S.data.file_id !== next.file_id) { B.model = null; B.tele = null; B.sel = null; S.chat = []; }
    S.data = next;
  } catch (e) {
    setStatus("err", "Analiz alınmadı");
    toast(`Analiz alınmadı: ${e.message}`);
    document.body.classList.remove("loading");
    if (S.params.file_id !== "sample") {
      S.params.file_id = "sample"; save();
      toast("Seçilmiş analiz tapılmadı, nümunə data açılır");
      return load();
    }
    return;
  }
  document.body.classList.remove("loading");
  prepare();
  B.p99 = null; B.hour = null;
  S.rendered = {};
  S.ai = null;
  S.chatSug = null;
  if (S.sel === null || S.sel >= S.data.findings.length) S.sel = biggest();
  chrome();
  show(S.page);
  setStatus("ok", `${S.data.kpi.findings} tapıntı, ${fmt(S.data.alerts.length)} xəbərdarlıq`);
}
function save() { localStorage.setItem("gnomon-params", JSON.stringify(S.params)); }
function setStatus(kind, text) { const s = $("#status"); s.className = "status " + (kind === "ok" ? "ok" : kind === "err" ? "err" : ""); $("#status-text").textContent = text; }
function biggest() { const f = S.data.findings; let b = 0; f.forEach((x, i) => { if (x.excess > f[b].excess) b = i; }); return f.length ? b : null; }

function prepare() {
  const h = S.data.hourly;
  const nd = h.dates.length;
  S.calendar = [];
  for (let day = h.dates[0]; day <= h.dates[nd - 1]; day = addDay(day)) S.calendar.push(day);
  const index = new Map(S.calendar.map((day, i) => [day, i]));
  S.calendarIndex = h.dates.map(day => index.get(day));
  S.dayRows = Array.from({ length: nd }, () => []);
  h.day_index.forEach((d, i) => S.dayRows[d].push(i));

  S.daily = h.dates.map((date, d) => {
    let a = 0, e = 0, t = 0;
    for (const i of S.dayRows[d]) { a += h.kwh[i]; e += h.exp[i]; t += h.temp[i]; }
    return { date, act: a, exp: e, temp: t / S.dayRows[d].length, work: h.work[S.dayRows[d][0]] };
  });
}

function chrome() {
  const d = S.data, m = d.meta;
  $("#plate-name").textContent = (m["Obyektin adı"] || d.file).replace(" — ", ", ");
  $("#plate-area").textContent = m["Obyektin sahəsi (m²)"] ? `${fmt(+m["Obyektin sahəsi (m²)"])} m²` : "—";
  $("#plate-staff").textContent = m["İşçi sayı"] ? m["İşçi sayı"].split(" ")[0] + " nəfər" : "—";
  $("#plate-hours").textContent = m["İş saatları"] || "—";
  $("#nav-findings").textContent = d.findings.length;
  $("#nav-alerts").textContent = d.alerts.filter((a) => a.level === "kritik").length || "";
  $("#dl-xlsx").href = `/api/export.xlsx?${qs({ tariff: $("#c-tariff").value })}`;
  $("#dl-csv").href = `/api/export.csv?${qs()}`;
  const ic = $("#dl-icmal"); if (ic) ic.href = `/api/export/icmal.pdf?${qs({ tariff: $("#c-tariff").value })}`;
  const icx = $("#dl-icmal-xlsx"); if (icx) icx.href = `/api/export/icmal.xlsx?${qs({ tariff: $("#c-tariff").value })}`;
}

function show(page) {
  if (!PAGES[page]) page = "icmal";
  S.page = page;
  const drawerOpen = $(".side").classList.contains("open");
  $$(".page").forEach((p) => p.classList.toggle("on", p.dataset.page === page));
  $$(".nav a").forEach((a) => {
    const active = a.dataset.page === page;
    a.classList.toggle("on", active);
    if (active) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  });
  $("#page-title").textContent = PAGES[page][0];
  if (page !== "monitor") stopReplay();
  if (page !== "bina") { bStop(); if (B.viewer) B.viewer.pause(); } else if (B.viewer) B.viewer.resume();
  $(".side").classList.remove("open");
  $("#side-backdrop").classList.remove("on");
  if (drawerOpen && window.matchMedia("(max-width: 820px)").matches) $("#menu-btn").focus();
  if (!S.data) return;
  if (page === "tarixce") S.rendered.tarixce = false;
  $("#page-sub").textContent = PAGES[page][1](S.data);
  if (!S.rendered[page]) { RENDER[page](); S.rendered[page] = true; }
  else $$(`.page[data-page="${page}"] .js-plotly-plot`).forEach((el) => Plotly.Plots.resize(el));
}
window.addEventListener("hashchange", () => show(location.hash.slice(1)));

const SAVING_SHARE = 0.7;
function gasM3(kwh) { return kwh * ((S.data && S.data.impact && S.data.impact.gas_m3_per_kwh) || 0); }
function co2Ton(kwh) { return kwh * ((S.data && S.data.impact && S.data.impact.co2_kg_per_kwh) || 0) / 1000; }
function kpi(icn, cls, label, val, unit, sub) {
  return `<div class="kpi"><span class="kpi-ic ${cls}">${icon(icn)}</span><div>
    <div class="kpi-label">${label}</div><div class="kpi-val">${val}<small>${unit}</small></div>
    ${sub ? `<div class="kpi-sub">${sub}</div>` : ""}</div></div>`;
}
function confBadge(f) {
  const unit = f.kind === "təkrarlanan" ? "qeyri-iş günü" : "gün";
  return `<span class="badge evid">${icon("shield")}Sübut · ${f.days} ${unit}</span>`;
}
function openFinding(i) { S.sel = i; location.hash = "tapintilar"; if (S.page === "tapintilar") { renderTable(); renderDetail(); } }
function jumpTo3DFinding(i) {
  const f = S.data && S.data.findings[i];
  if (!f || !S.data) return;
  const h = S.data.hourly;
  if (!f.peak) {
    const valid = new Set(f.window.date.filter(day => day >= f.start && day <= f.end));
    let peakIndex = -1;
    for (let i = 0; i < h.kwh.length; i++) {
      if (valid.has(h.dates[h.day_index[i]]) && (f.part === "bütün gün" || S.data.parts[h.part[i]] === f.part) &&
          (peakIndex < 0 || h.kwh[i] > h.kwh[peakIndex])) peakIndex = i;
    }
    if (peakIndex >= 0) B.hour = peakIndex;
    location.hash = "bina";
    if (S.page === "bina" && B.viewer) bStep();
    return;
  }
  let targetDay = f.peak.day;
  let targetHr = f.peak ? f.peak.hour[f.peak.kwh.indexOf(Math.max(...f.peak.kwh))] : (f.part === "gecə" ? 2 : 12);
  let found = -1;
  for (let idx = 0; idx < h.kwh.length; idx++) {
    if (h.dates[h.day_index[idx]] === targetDay && h.hour[idx] === targetHr) { found = idx; break; }
  }
  if (found < 0) {
    for (let idx = 0; idx < h.kwh.length; idx++) {
      if (h.dates[h.day_index[idx]] >= f.start) { found = idx; break; }
    }
  }
  if (found >= 0) B.hour = found;
  location.hash = "bina";
  if (S.page === "bina" && B.viewer) bStep();
}
function askInChat(q, findingId = null) {
  location.hash = "sohbet";
  setTimeout(() => sendChat(q, findingId), 60);
}

function renderIcmal() {
  const d = S.data, k = d.kpi;
  const tariff = +$("#c-tariff").value || 0;
  const area = parseFloat(String(d.meta["Obyektin sahəsi (m²)"] || "").replace(/\s/g, "").replace(",", "."));
  const intText = area > 0 ? `${fmt(k.total / area, 1)} kVt·saat/m²` : `${k.work_days} iş günü, ${k.nonwork_days} qeyri-iş`;
  const save70 = k.waste * SAVING_SHARE;
  $("#kpis").innerHTML =
    kpi("bolt", "act", "Dövr üzrə istehlak", mwh(k.total), "MVt·saat", intText) +
    kpi("flag", "waste", "Aşkarlanan artıq istehlak", mwh(k.waste), "MVt·saat", `dövr üzrə istehlakın ${fmt(k.waste_pct, 2)}%-i, ${k.findings} tapıntı`) +
    kpi("bell", "", "Simulyasiyada siqnaldan sonrakı yük", mwh(k.preventable), "MVt·saat", `erkən xəbərdarlıqla, artıqlığın ${fmt(k.preventable / Math.max(k.waste, 1) * 100)}%-i`) +
    kpi("coins", "ok", "Dövr üzrə qənaət ssenarisi, 70%", fmt(save70 * tariff), "AZN", `${mwh(save70, 1)} MVt·saat, ${fmt(tariff, 3)} AZN tariflə`) +
    kpi("leaf", "ok", "70% qənaətin CO2 və qaz ekvivalenti", fmt(co2Ton(save70), 1), "ton CO2", `${fmt(gasM3(save70))} m³ təbii qaz (İES-də)`);

  const sortedF = [...d.findings].sort((a, b) => b.excess - a.excess);
  const lead = sortedF.find(f => f.peak && f.twin);
  const leadBox = $("#lead-proof");
  leadBox.hidden = !lead;
  if (lead) {
    const pkSum = lead.peak.kwh.reduce((a, b) => a + b, 0);
    const twSum = lead.twin.kwh.reduce((a, b) => a + b, 0);
    const diffKwh = pkSum - twSum;
    const dTemp = Math.abs(lead.peak.temp - lead.twin.temp);
    const dPeople = Math.abs(lead.peak.people - lead.twin.people);
    const savLeadAzn = Math.round(lead.excess * SAVING_SHARE * tariff);
    leadBox.innerHTML = `
      <div class="lead-head">
        <div>
          <div class="lead-badges">
            <span class="case-rank">#1 Prioritet</span>
            <span class="badge impact">Enerji təsiri · ${mwh(lead.excess, 1)} MVt·saat</span>
            ${confBadge(lead)}
            <span class="badge part">${esc(lead.part)}</span>
          </div>
          <h3>${esc(rangeAz(lead.start, lead.end))} · ${esc(lead.headline || shortCause(lead.cause))}</h3>
          <p class="lead-sub"><b>${esc(lead.system || "")}</b> <span class="badge check-site">Yerində yoxlanmalıdır</span> — ${esc((lead.solutions && lead.solutions[0]) || "")} (Dövr üzrə 70% ssenari: <b>${fmt(savLeadAzn)} AZN</b>)</p>
        </div>
        <div class="lead-actions">
          <button type="button" class="btn primary sm" id="lead-open">${icon("chart")}Bu ${lead.days} günün sübutuna bax</button>
          <button type="button" class="btn ghost sm" id="lead-3d">${icon("building")}3D pik saat</button>
        </div>
      </div>
      <div class="lead-compare">
        <div class="lc-card anom"><span>Anomal gün · ${dateAz(lead.peak.day)}</span><b>${fmt(pkSum)} kVt·saat</b><small>${fmt(lead.peak.temp, 1)}°C · ${fmt(lead.peak.people)} nəfər</small></div>
        <div class="lc-card norm"><span>Oxşar normal gün · ${dateAz(lead.twin.day)}</span><b>${fmt(twSum)} kVt·saat</b><small>${fmt(lead.twin.temp, 1)}°C · ${fmt(lead.twin.people)} nəfər</small></div>
        <div class="lc-card diff"><span>Eyni şəraitdə günlük fərq</span><b>+${fmt(diffKwh)} kVt·saat</b><small>+${fmt(diffKwh / Math.max(twSum, 1) * 100, 1)}% (${lead.part})</small></div>
      </div>
      <div id="lead-chart" class="chart h-260"></div>
      <details class="twin-why">
        <summary>${icon("info")}Niyə məhz bu iki gün müqayisə olunur?</summary>
        <p>${dateAz(lead.twin.day)} tarixi bütün normal günlər arasından xarici temperatur (${fmt(lead.peak.temp, 1)}°C vs ${fmt(lead.twin.temp, 1)}°C, Δ=${fmt(dTemp, 1)}°C) və insan sayı (${fmt(lead.peak.people)} vs ${fmt(lead.twin.people)} nəfər, Δ=${fmt(dPeople)}) üzrə ən yaxın normal əkiz gün kimi seçilib${lead.peers ? `; həmçinin ${lead.peers.days} oxşar normal günün 10–90 persentil diapazonu ilə müqayisə təsdiqlənib` : ""}.</p>
      </details>`;
    hydrateIcons(leadBox);
    plot("lead-chart", [
      ...(lead.peers ? [
        { type: "scatter", mode: "lines", x: lead.peers.hour, y: lead.peers.lo, line: { width: 0 }, showlegend: false, hoverinfo: "skip" },
        { type: "scatter", mode: "lines", x: lead.peers.hour, y: lead.peers.hi, line: { width: 0 }, fill: "tonexty", fillcolor: "rgba(100,116,139,.13)", name: `${lead.peers.days} oxşar gün (10–90%)` }
      ] : []),
      { type: "scatter", mode: "lines+markers", name: `${dateAz(lead.twin.day)} (normal) · ${fmt(twSum)} kVt·s`, x: lead.twin.hour, y: lead.twin.kwh,
        line: { color: COL.act, width: 2.2, dash: "dot" }, marker: { size: 6, color: COL.act } },
      { type: "scatter", mode: "lines+markers", name: `${dateAz(lead.peak.day)} (anomal) · ${fmt(pkSum)} kVt·s`, x: lead.peak.hour, y: lead.peak.kwh,
        fill: "tonexty", fillcolor: "rgba(220,38,38,.12)", line: { color: COL.waste, width: 2.6 }, marker: { size: 7, color: COL.waste, line: { color: "#fff", width: 1.5 } } },
    ], { xaxis: { dtick: 1, ticksuffix: ":00", title: { text: "Saat" } }, yaxis: { title: { text: "kVt·saat" } }, margin: { l: 52, r: 12, t: 10, b: 34 }, hovermode: "x unified" });
    $("#lead-open").onclick = () => openFinding(lead.id);
    $("#lead-3d").onclick = () => jumpTo3DFinding(lead.id);
  }
  const topRest = sortedF.filter(f => f !== lead).slice(0, 3);
  $("#case-deck").innerHTML = topRest.map((f, idx) => {
    const rank = idx + (lead ? 2 : 1);
    const sav70Kwh = Math.round(f.excess * 0.7);
    const sav70Azn = Math.round(f.excess * SAVING_SHARE * tariff);
    const sol = (f.solutions && f.solutions[0]) || f.cause;
    const proofShort = f.peak
      ? `Faktiki ${fmt(f.actual)} vs normal ${fmt(f.expected)} kVt·s (+${fmt(f.pct, 1)}%). Pik ${dateAz(f.peak.day)} vs oxşar normal ${dateAz(f.twin.day)}.`
      : `Faktiki ${fmt(f.actual)} vs boş bina norması ${fmt(f.expected)} kVt·s (+${fmt(f.pct, 1)}%), ${f.days} gün.`;
    return `<article class="case-card">
      <div class="case-top">
        <span class="case-rank">#${rank} Prioritet</span>
        <span class="badge part">${esc(f.part)}</span>
        <span class="case-pct">+${fmt(f.pct, 1)}%</span>
      </div>
      <div class="case-title">${esc(rangeAz(f.start, f.end))}</div>
      <div class="case-num"><b>+${fmt(f.excess)}</b><span>kVt·saat artıq · israfın ${fmt(f.waste_share_pct, 1)}%-i</span></div>
      <div class="case-blocks">
        <div class="cblock prob"><em>Problem</em><p>${esc(f.headline || shortCause(f.cause))}</p></div>
        <div class="cblock proof"><em>Data sübutu</em><p>${esc(proofShort)}</p></div>
        <div class="cblock sol"><em>Təklif olunan həll</em><p><b>${esc(f.system || "")}</b> <span class="badge check-site">Yerində yoxlanmalıdır</span> — ${esc(sol)}</p></div>
      </div>
      <div class="case-foot">
        <div class="case-save"><span>70% ssenari</span><b>${fmt(sav70Azn)} AZN</b><small>${fmt(sav70Kwh)} kVt·s</small></div>
        <div class="case-acts">
          <button type="button" class="btn ghost sm" data-open="${f.id}">Sübut qrafiki</button>
          <button type="button" class="btn ghost sm" data-3d="${f.id}">3D pik saat</button>
        </div>
      </div>
    </article>`;
  }).join("") || `<p class="empty">Tapıntı yoxdur.</p>`;
  $$("#case-deck [data-open]").forEach((b) => (b.onclick = () => openFinding(+b.dataset.open)));
  $$("#case-deck [data-3d]").forEach((b) => (b.onclick = () => jumpTo3DFinding(+b.dataset["3d"])));

  renderTape();
  renderMonthly();
  renderParts();
  const top = [...d.findings].sort((a, b) => b.excess - a.excess).slice(0, 5);
  const mx = top.length ? top[0].excess : 1;
  $("#toplist").innerHTML = top.map((f) => `
    <li data-id="${f.id}" tabindex="0">
      <div class="tl-title">${esc(rangeAz(f.start, f.end))} <span class="badge part">${f.part}</span></div>
      <div class="tl-meta">${esc(f.headline || shortCause(f.cause))}</div>
      <div class="tl-val">${fmt(f.excess)}<small>kVt·saat</small></div>
      <div class="bar-mini"><i style="width:${(f.excess / mx * 100).toFixed(1)}%"></i></div>
    </li>`).join("") || `<li class="empty">Tapıntı yoxdur.</li>`;
  $$("#toplist li[data-id]").forEach((li) => { li.onclick = () => openFinding(+li.dataset.id); li.onkeydown = (e) => e.key === "Enter" && openFinding(+li.dataset.id); });
  const last = d.alerts.slice(-6).reverse();
  $("#feed-mini").innerHTML = last.map(feedItem).join("") || `<li class="empty">Xəbərdarlıq yoxdur.</li>`;
}
function shortCause(c) { return c.split(":")[0]; }

function renderTape() {
  const d = S.data, h = d.hourly, nd = h.dates.length;
  const z = Array.from({ length: 24 }, () => new Array(S.calendar.length).fill(null));
  const tx = Array.from({ length: 24 }, () => new Array(nd).fill(""));
  for (let i = 0; i < h.kwh.length; i++) { z[h.hour[i]][S.calendarIndex[h.day_index[i]]] = h.kwh[i]; }
  const sorted = [...h.kwh].sort((a, b) => a - b);
  const zmax = sorted[Math.floor(sorted.length * 0.99)];
  const traces = [{
    type: "heatmap", hoverongaps: false, x: S.calendar, y: [...Array(24).keys()], z, zmin: 0, zmax,
    colorscale: [[0, "#f8fafc"], [0.2, "#dbeafe"], [0.45, "#93c5fd"], [0.7, "#3b82f6"], [0.88, "#1d4ed8"], [1, "#0f172a"]],
    colorbar: { thickness: 10, len: 0.72, y: 0.62, outlinewidth: 0, tickfont: { size: 11, color: COL.ink3 }, title: { text: "kVt·saat", side: "right", font: { size: 11, color: COL.ink3 } } },
    hovertemplate: "%{x|%d.%m.%Y}, saat %{y}:00<br><b>%{z:,.1f} kVt·saat</b><extra></extra>",
    xgap: 0, ygap: 0,
  }];
  const lane = d.parts;
  d.findings.forEach((f) => {
    const rec = f.kind === "təkrarlanan";
    traces.push({
      type: "scatter", mode: "lines", x: [f.start, addDay(f.end)], y: [f.part, f.part], xaxis: "x", yaxis: "y2",
      line: { color: rec ? "rgba(191,65,55,.38)" : COL.waste, width: rec ? 7 : 9 },
      customdata: [f.id, f.id], hoverinfo: "text",
      text: `<b>${esc(rangeAz(f.start, f.end))}</b><br>${f.part}: ${fmt(f.excess)} kVt·saat artıq<br>Klikləyin: sübutu açın`,
      showlegend: false,
    });
  });
  const el = plot("ch-tape", traces, {
    margin: { l: 96, r: 70, t: 4, b: 28 },
    xaxis: Object.assign({ type: "date", gridcolor: "rgba(0,0,0,0)", showline: false, anchor: "y2" }, monthTicks()),
    yaxis: { domain: [0.3, 1], autorange: "reversed", tickvals: [0, 6, 12, 18, 23], ticktext: ["00:00", "06:00", "12:00", "18:00", "23:00"], gridcolor: "rgba(0,0,0,0)" },
    yaxis2: { domain: [0, 0.24], type: "category", categoryarray: lane, categoryorder: "array", autorange: "reversed", tickfont: { size: 11, color: COL.ink3 }, gridcolor: COL.grid, showgrid: true, zeroline: false, fixedrange: true },
    hovermode: "closest",
  });
  if (el && !el._bound) {
    el.on("plotly_click", (ev) => { const p = ev.points[0]; if (p && p.customdata !== undefined && p.data.type === "scatter") openFinding(p.customdata); });
    el._bound = true;
  }
}

function renderMonthly() {
  const m = S.data.monthly;
  const x = m.month.map((i) => MONTHS[i - 1]);
  const diff = m.act.map((a, i) => a - m.exp[i]);
  plot("ch-monthly", [
    { type: "bar", name: "Faktiki", x, y: m.act.map((v) => v / 1000), marker: { color: COL.act, cornerradius: 4 },
      customdata: m.act.map((a, i) => [fmt(a / 1000, 1), fmt(m.exp[i] / 1000, 1), fmt(diff[i] / 1000, 1), m.temp[i]]),
      hovertemplate: "<b>%{x}</b><br>Faktiki: %{customdata[0]} MVt·saat<br>Normal yük: %{customdata[1]} MVt·saat<br>Fərq: %{customdata[2]} MVt·saat<br>Orta temp.: %{customdata[3]}°C<extra></extra>" },
    { type: "scatter", mode: "lines+markers", name: "Normal yük (model)", x, y: m.exp.map((v) => v / 1000),
      line: { color: COL.ink2, width: 2, dash: "dot" }, marker: { size: 8, color: "#fff", line: { color: COL.ink2, width: 2 } }, hoverinfo: "skip" },
  ], { yaxis: { title: { text: "MVt·saat", font: { size: 11 } } }, margin: { l: 50, r: 10, t: 8, b: 30 } });
}

function renderParts() {
  const p = [...S.data.part_waste].reverse();
  plot("ch-parts", [{
    type: "bar", orientation: "h", x: p.map((r) => r.kwh), y: p.map((r) => r.part),
    marker: { color: p.map((r) => (r.kwh > 0 ? COL.waste : COL.line)), cornerradius: 4 },
    text: p.map((r) => (r.kwh > 0 ? `${fmt(r.kwh)}` : "—")), textposition: "outside", cliponaxis: false,
    textfont: { color: COL.ink, family: "IBM Plex Sans", size: 12.5 },
    hovertemplate: "%{y}: %{x:,.0f} kVt·saat<extra></extra>",
  }], { margin: { l: 104, r: 64, t: 6, b: 30 }, xaxis: { title: { text: "kVt·saat", font: { size: 11 } }, showgrid: true, tickformat: ",~f" }, yaxis: { gridcolor: "rgba(0,0,0,0)" }, bargap: 0.45 });
}

function feedItem(a, isNew) {
  const ic = a.level === "kritik" ? "alert" : "bell";
  return `<li class="${isNew ? "new" : ""}"><span class="sev ${a.level}">${icon(ic)}</span>
    <div class="feed-t">${a.part[0].toUpperCase() + a.part.slice(1)}: büdcə aşılıb</div>
    <div class="feed-m">${dateAz(a.date)}, ${a.level}, ${fmt(a.temp, 1)}°C</div>
    <div class="feed-v">+${fmt(a.excess)}<small>${a.pct !== null ? "+" + fmt(a.pct, 1) + "%" : ""}</small></div></li>`;
}

function renderTapintilar() {
  const parts = ["", ...S.data.parts.filter((p) => S.data.findings.some((f) => f.part === p))];
  $("#f-part").innerHTML = parts.map((p) => `<button data-v="${p}" class="${p === S.fPart ? "on" : ""}">${p || "Bütün hissələr"}</button>`).join("");
  $$("#f-part button").forEach((b) => (b.onclick = () => { S.fPart = b.dataset.v; $$("#f-part button").forEach((x) => x.classList.toggle("on", x === b)); renderTable(); }));
  renderTable();
  renderDetail();
}
function filtered() {
  let f = S.data.findings.filter((x) => (!S.fPart || x.part === S.fPart) && (!S.fKind || x.kind === S.fKind));
  return S.fSort === "size" ? f.sort((a, b) => b.excess - a.excess) : f.sort((a, b) => a.start.localeCompare(b.start));
}
function renderTable() {
  const rows = filtered();
  const tariff = +$("#c-tariff").value || 0;
  const mx = S.data.findings.reduce((m, x) => Math.max(m, x.excess), 1);
  $("#tbl-findings tbody").innerHTML = rows.map((f) => `
    <tr class="row ${f.id === S.sel ? "sel" : ""}" data-id="${f.id}" tabindex="0">
      <td class="muted">${f.id + 1}</td>
      <td>
        <b class="nw">${esc(rangeAz(f.start, f.end))}</b>
        <div class="f-sub" title="${esc(f.headline || shortCause(f.cause))}">${esc(f.headline || shortCause(f.cause))}</div>
        <div class="muted small">${f.days} gün${f.kind === "təkrarlanan" ? ", hər qeyri-iş günü" : ""}</div>
      </td>
      <td><span class="badge part">${f.part}</span></td>
      <td class="num"><span class="strong">${fmt(f.excess)}</span><span class="tbl-bar"><i style="width:${(f.excess / mx * 100).toFixed(0)}%"></i></span></td>
      <td class="num"><span class="pct-tag">+${fmt(f.pct, 1)}%</span></td>
      <td class="num ok-txt">${fmt(f.excess * SAVING_SHARE * tariff)}</td>
    </tr>`).join("") || `<tr><td colspan="6" class="empty">Bu filtrə uyğun tapıntı yoxdur.</td></tr>`;
  $$("#tbl-findings tr.row").forEach((tr) => {
    const go = () => { S.sel = +tr.dataset.id; renderTable(); renderDetail(); };
    tr.onclick = go; tr.onkeydown = (e) => e.key === "Enter" && go();
  });
}
function renderDetail() {
  const box = $("#detail");
  const f = S.data.findings[S.sel];
  if (!f) { box.innerHTML = `<p class="empty">Soldan bir tapıntı seçin.</p>`; return; }
  const tariff = +$("#c-tariff").value || 0;
  const sav70Kwh = Math.round(f.excess * 0.7);
  const sav70Azn = Math.round(f.excess * SAVING_SHARE * tariff);
  const seasonIc = { "isitmə": "flame", "keçid": "leaf", "soyutma": "snow" }[f.season];
  const sols = (f.solutions || []).map((s) => `<li>${esc(s)}</li>`).join("");
  box.innerHTML = `
    <div class="d-head">
      <div>
        <h3>${esc(rangeAz(f.start, f.end))}</h3>
        <div class="d-tags"><span class="badge impact">Enerji təsiri · ${mwh(f.excess, 1)} MVt·saat</span>${confBadge(f)}<span class="badge part">${f.part}</span><span class="badge kind">${icon(seasonIc)}${f.season} fəsli</span></div>
      </div>
      <div class="d-actions">
        <button type="button" class="btn ghost sm" id="d-3d"><span data-icon="building"></span>3D pik saat</button>
        <button type="button" class="btn ghost sm" id="d-ask"><span data-icon="chat"></span>Sİ Söhbət</button>
      </div>
    </div>
    <div class="d-figs">
      <div class="w"><b>${fmt(f.excess)}</b><span>artıq, kVt·saat</span></div>
      <div><b>+${fmt(f.pct, 1)}%</b><span>normadan artıq</span></div>
      <div><b>${fmt(f.daily_excess)}</b><span>gündəlik kVt·s</span></div>
      <div class="g"><b>${fmt(sav70Azn)} AZN</b><span>Dövr üzrə 70% ssenari</span></div>
    </div>
    <div class="d-case prob">
      <h4>${icon("target")}1. Problem və əlaqəli sistem</h4>
      <p><b>${esc(f.headline || "")}</b>${f.system ? ` — ${esc(f.system)}` : ""}<span class="badge check-site">Yerində yoxlanmalıdır</span></p>
      <p class="muted small" style="margin-top:4px">${esc(f.cause)}</p>
    </div>
    <div class="d-case proof">
      <h4>${icon("shield")}2. Data istinadı və sübut</h4>
      <p>${esc(f.evidence)}</p>
    </div>
    <div id="ch-dwin" class="chart h-260"></div>
    ${f.peak ? `<div id="ch-dtwin" class="chart h-260"></div>
      <details class="twin-why"><summary>${icon("info")}Niyə məhz ${dateAz(f.peak.day)} və ${dateAz(f.twin.day)} müqayisə olunur?</summary>
      <p>${dateAz(f.twin.day)} tarixi xarici temperatur (${fmt(f.peak.temp, 1)}°C vs ${fmt(f.twin.temp, 1)}°C, Δ=${fmt(Math.abs(f.peak.temp - f.twin.temp), 1)}°C) və insan sayı (${fmt(f.peak.people)} vs ${fmt(f.twin.people)} nəfər, Δ=${fmt(Math.abs(f.peak.people - f.twin.people))}) üzrə ən yaxın normal gün kimi seçilib${f.peers ? `; ${f.peers.days} oxşar normal günün 10–90 persentil diapazonu fon kimi göstərilib` : ""}.</p></details>` : ""}
    ${sols ? `<div class="d-case sol"><h4>${icon("rules")}3. Təklif olunan həll addımları</h4><ol>${sols}</ol></div>` : ""}
    ${f.verification ? `<div class="d-case save"><h4>${icon("coins")}4. Doğrulama və qənaət</h4><p>${esc(f.verification)} 70% aradan qaldırıldıqda <b>${fmt(sav70Kwh)} kVt·saat</b> (<b>${fmt(sav70Azn)} AZN</b>) qənaət gözlənilir.</p></div>` : ""}
    ${f.kind === "dövr" ? `<div class="d-alert">${icon("bell")}<div>Tam dövrə uyğunlaşdırılmış modellə simulyasiya siqnalı: <b>${dateAz(f.alert_date)}</b>. Sonrakı müsbət gündəlik fərqlərin cəmi <b>${fmt(f.preventable)} kVt·saat</b>.</div></div>` : ""}`;
  box.insertAdjacentHTML("beforeend", `<details class="d-case review-case"><summary>Operator yoxlaması</summary>
    <div class="review-grid">
      <label>Vəziyyət <select id="review-state"><option>Yoxlanmayıb</option><option>Planlı iş</option><option>Yerində təsdiqləndi</option><option>Tədbir görüldü</option></select></label>
      <label>Tədbir tarixi <input type="date" id="review-date"></label>
      <button class="btn ghost sm" id="review-check" type="button">Ölçmələri müqayisə et</button>
    </div>
    <p id="review-result" class="review-res" role="status"></p></details>`);
  const reviewKey = JSON.stringify(["review", S.data.file_id, f.part, f.start, f.end, f.kind]);
  const state = $("#review-state"), date = $("#review-date"), result = $("#review-result");
  try {
    const saved = JSON.parse(sessionStorage.getItem(reviewKey) || "{}");
    if (saved.state) state.value = saved.state;
    date.value = saved.date || "";
  } catch {}
  state.onchange = date.onchange = () => {
    result.textContent = "";
    sessionStorage.setItem(reviewKey, JSON.stringify({state:state.value, date:date.value}));
  };
  $("#review-check").onclick = async () => {
    if (!date.value) { result.textContent = "Tədbir tarixini daxil edin."; return; }
    const selectedDate = date.value;
    try {
      const response = await fetch(`/api/verification?${qs()}&finding_id=${f.id}&intervention=${selectedDate}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail);
      if (date.value !== selectedDate) return;
      result.textContent = data.hours ? `Sonrakı ${data.available} saatın ${data.hours}-də saat, temperatur (0,1 °C) və insan sayı uyğun gəlib. Əvvəlki medianlar üzrə ${fmt(data.before,2)}, ölçülən ${fmt(data.after,2)} kVt·saat. Fərq ${fmt(data.difference,2)} kVt·saat. Bu müşahidənin tədbirlə səbəb əlaqəsi ayrıca yoxlanmalıdır.` : "Bu tarix üzrə eyni şəraitdə müqayisə edilə bilən ölçmə yoxdur.";
    } catch (err) { result.textContent = err.message; }
  };
  $("#d-3d").onclick = () => jumpTo3DFinding(f.id);
  $("#d-ask").onclick = () => askInChat(`Tapıntı №${f.id + 1} (${f.start} – ${f.end}) üzrə problem, sübut və həll nədir?`, f.id);
  const w = f.window;
  plot("ch-dwin", [
    { type: "bar", name: "Faktiki", x: w.date, y: w.act, marker: { color: w.date.map((x) => (x >= f.start && x <= f.end ? COL.waste : COL.act)), cornerradius: 3 },
      hovertemplate: "%{x|%d.%m}: %{y:,.0f} kVt·saat<extra>Faktiki</extra>" },
    { type: "scatter", mode: "lines+markers", name: f.kind === "təkrarlanan" ? "Boş bina norması" : "Normal yük", x: w.date, y: w.exp, line: { color: COL.ink2, width: 2, dash: "dot" }, marker: { size: 5, color: COL.ink2 },
      hovertemplate: "%{x|%d.%m}: %{y:,.0f} kVt·saat<extra>Normal yük</extra>" },
  ], { title: { text: `Gündəlik cəm, ${f.part} (qırmızı sütunlar dövrə aiddir)`, font: { size: 12.5, color: COL.ink2 }, x: 0, y: 0.98 },
    margin: { l: 52, r: 8, t: 30, b: 30 }, legend: { orientation: "h", x: 1, xanchor: "right", y: 1.16 }, xaxis: { type: "date", tickformat: "%d.%m" }, bargap: 0.2 });
  if (f.peak) {
    plot("ch-dtwin", [
      ...(f.peers ? [
        { type: "scatter", mode: "lines", x: f.peers.hour, y: f.peers.lo, line: { width: 0 }, showlegend: false, hoverinfo: "skip" },
        { type: "scatter", mode: "lines", x: f.peers.hour, y: f.peers.hi, line: { width: 0 }, fill: "tonexty", fillcolor: "rgba(100,116,139,.13)", name: `${f.peers.days} oxşar gün · 10–90 persentil` }
      ] : []),
      { type: "scatter", mode: "lines+markers", name: `${dateAz(f.twin.day)} (oxşar normal), ${fmt(f.twin.temp, 1)}°C, ${fmt(f.twin.people)} nəfər`, x: f.twin.hour, y: f.twin.kwh,
        line: { color: COL.act, width: 2.2, dash: "dot" }, marker: { size: 7, color: COL.act, line: { color: "#fff", width: 1.5 } }, hovertemplate: "saat %{x}:00, %{y:,.1f} kVt·saat<extra></extra>" },
      { type: "scatter", mode: "lines+markers", name: `${dateAz(f.peak.day)} (anomal), ${fmt(f.peak.temp, 1)}°C, ${fmt(f.peak.people)} nəfər`, x: f.peak.hour, y: f.peak.kwh,
        fill: "tonexty", fillcolor: "rgba(220,38,38,.12)", line: { color: COL.waste, width: 2.5 }, marker: { size: 8, color: COL.waste, line: { color: "#fff", width: 2 } }, hovertemplate: "saat %{x}:00, %{y:,.1f} kVt·saat<extra></extra>" },
    ], { title: { text: "Eyni şərait, fərqli istehlak (saatlıq)", font: { size: 12.5, color: COL.ink2 }, x: 0, y: 0.98 },
      margin: { l: 52, r: 8, t: 30, b: 34 }, legend: { orientation: "h", x: 0, y: -0.22, font: { size: 11.5 } }, xaxis: { dtick: 1, ticksuffix: ":00" }, hovermode: "x unified" });
  }
}

function renderAnalitika() {
  const val = S.data.validation, signals = S.data.signals;
  $("#validation-result").innerHTML = val
    ? `<div class="val-grid">
        <div class="val-stat"><span>Sınaq başlanğıcı (son 20%)</span><b>${dateAz(val.start, true)}</b><small class="muted">${fmt(val.hours)} saat</small></div>
        <div class="val-stat"><span>Model xətası (MAE)</span><b>${fmt(val.mae, 2)} kVt·saat</b><small class="muted">keçmişdə qurulub, gələcəkdə ölçülüb</small></div>
        <div class="val-stat"><span>Saat medianı bazası (MAE)</span><b>${fmt(val.median_mae, 2)} kVt·saat</b><small class="muted">fərq: ${fmt(val.median_mae - val.mae, 2)} kVt·saat daha dəqiq</small></div>
      </div>`
    : `<p class="val-note">Tarix üzrə ayrıca yoxlama üçün kifayət qədər müşahidə yoxdur.</p>`;
  $("#signal-result").innerHTML = [
    [`Axşam işdən sonra gec azalma (90-cı persentil aşımı) · ${signals.evenings.length} gün`,
     signals.evenings.map(r => `${r.date} · ${r.hours} saat`)],
    [`Gecə minimum yükünün iki həftə ardıcıl artımı · ${signals.nights.length} həftə`,
     signals.nights.map(r => `${r.end} · +${fmt(r.increase, 2)} kVt·saat`)]
  ].map(([label, rows]) => `<details class="sig-item"><summary>${esc(label)}</summary><div class="sig-chips">${rows.map(x => `<span>${esc(x)}</span>`).join("") || "<span>Müşahidə yoxdur</span>"}</div></details>`).join("");
  const d = S.data, h = d.hourly, nd = h.dates.length;
  const eng = d.engineering || {};
  const engBox = $("#eng-kpis");
  if (engBox) {
    engBox.innerHTML =
      kpi("gauge", "act", "Yük əmsalı (Load Factor)", fmt(eng.load_factor_pct, 1), "%", "orta yük / pik yük") +
      kpi("clock", "", "Gecə / iş saatı nisbəti", fmt(eng.base_to_peak_pct, 1), "%", "iş günü gecə baza payı") +
      kpi("snow", "waste", "Soyutma meyli (>=22°C)", eng.cooling_slope !== null && eng.cooling_slope !== undefined ? `+${fmt(eng.cooling_slope, 2)}` : "—", "kVt·s/°C", "hər +1°C artıma düşən yük") +
      kpi("flame", "", "İsitmə meyli (<=15°C)", eng.heating_slope !== null && eng.heating_slope !== undefined ? `+${fmt(eng.heating_slope, 2)}` : "—", "kVt·s/°C", "hər 1°C enişə düşən yük") +
      kpi("shield", "ok", "Təlim məlumatında uyğunluq (R²)", fmt(eng.clean_r2, 3), "", `MAE ${fmt(eng.clean_mae, 1)} kVt·saat (${fmt(eng.clean_hours)} saat)`);
  }
  const z = Array.from({ length: 24 }, () => new Array(S.calendar.length).fill(null));
  const all = [];
  for (let i = 0; i < h.kwh.length; i++) { const v = h.kwh[i] - h.exp[i]; z[h.hour[i]][S.calendarIndex[h.day_index[i]]] = v; all.push(Math.abs(v)); }
  all.sort((a, b) => a - b);
  const lim = all[Math.floor(all.length * 0.99)];
  plot("ch-heat", [{
    type: "heatmap", hoverongaps: false, x: S.calendar, y: [...Array(24).keys()], z, zmid: 0, zmin: -lim, zmax: lim,
    colorscale: [[0, "#1d4ed8"], [0.3, "#93c5fd"], [0.5, "#f8fafc"], [0.7, "#fca5a5"], [1, "#dc2626"]],
    colorbar: { thickness: 10, outlinewidth: 0, tickfont: { size: 11, color: COL.ink3 }, title: { text: "kVt·saat", side: "right", font: { size: 11, color: COL.ink3 } } },
    hovertemplate: "%{x|%d.%m.%Y}, saat %{y}:00<br>Fərq: <b>%{z:+,.1f} kVt·saat</b><extra></extra>",
  }], { margin: { l: 56, r: 70, t: 6, b: 30 }, xaxis: Object.assign({ type: "date", gridcolor: "rgba(0,0,0,0)" }, monthTicks()),
    yaxis: { autorange: "reversed", tickvals: [0, 6, 12, 18, 23], ticktext: ["00:00", "06:00", "12:00", "18:00", "23:00"], gridcolor: "rgba(0,0,0,0)" } });

  const shapes = d.findings.filter((f) => f.kind === "dövr").map((f) => ({
    type: "rect", xref: "x", yref: "paper", x0: f.start, x1: addDay(f.end), y0: 0, y1: 1, fillcolor: COL.wasteSoft, line: { width: 0 }, layer: "below" }));
  plot("ch-daily", [
    { type: "scatter", mode: "lines", name: "Faktiki", x: S.daily.map((r) => r.date), y: S.daily.map((r) => r.act), line: { color: COL.act, width: 1.6 },
      customdata: S.daily.map((r) => [r.exp, r.act - r.exp, r.temp]),
      hovertemplate: "%{x|%d.%m.%Y}<br>Faktiki: %{y:,.0f}<br>Normal yük: %{customdata[0]:,.0f}<br>Fərq: %{customdata[1]:+,.0f} kVt·saat<br>Temp.: %{customdata[2]:.1f}°C<extra></extra>" },
    { type: "scatter", mode: "lines", name: "Normal yük (model)", x: S.daily.map((r) => r.date), y: S.daily.map((r) => r.exp), line: { color: COL.ink2, width: 1.4, dash: "dot" }, hoverinfo: "skip" },
  ], { shapes, xaxis: Object.assign({ type: "date" }, monthTicks()), yaxis: { title: { text: "kVt·saat/gün", font: { size: 11 } } }, hovermode: "x" });

  const c = d.curve;
  plot("ch-curve", [
    { type: "scatter", mode: "lines+markers", name: "Faktiki (median)", x: c.t, y: c.act, line: { color: COL.act, width: 2.2 }, marker: { size: 8, color: COL.act, line: { color: "#fff", width: 2 } },
      customdata: c.n, hovertemplate: "%{x}–%{x}+2°C: %{y:,.0f} kVt·saat/saat<br>%{customdata} saat<extra></extra>" },
    { type: "scatter", mode: "lines", name: "Normal yük modeli", x: c.t, y: c.exp, line: { color: COL.ink2, width: 2, dash: "dot" }, hoverinfo: "skip" },
  ], { xaxis: { title: { text: "Xarici temperatur, °C", font: { size: 11 } } }, yaxis: { title: { text: "kVt·saat/saat", font: { size: 11 } } } });

  const p = d.profile, hrs = [...Array(24).keys()];
  plot("ch-profile", [
    { type: "scatter", mode: "lines", name: "İş günü", x: hrs, y: p.work, line: { color: COL.act, width: 2.2, shape: "hv" }, hovertemplate: "saat %{x}:00, %{y:,.1f} kVt·saat<extra>İş günü</extra>" },
    { type: "scatter", mode: "lines", name: "Qeyri-iş günü", x: hrs, y: p.nonwork, line: { color: COL.heat, width: 2.2, shape: "hv" }, hovertemplate: "saat %{x}:00, %{y:,.1f} kVt·saat<extra>Qeyri-iş günü</extra>" },
  ], { xaxis: { dtick: 2, title: { text: "saat", font: { size: 11 } } }, yaxis: { title: { text: "kVt·saat/saat", font: { size: 11 } }, rangemode: "tozero" }, hovermode: "x unified" });
}

function renderMonitor() {
  const nd = S.data.hourly.dates.length;
  const sl = $("#rp-slider"); sl.max = nd - 1;
  if (!S.day) {
    const f = S.data.findings[S.sel] && S.data.findings[S.sel].kind === "dövr" ? S.data.findings[S.sel] : S.data.findings.find((x) => x.kind === "dövr");
    const idx = f ? S.data.hourly.dates.indexOf(f.alert_date) : 0;
    S.day = idx >= 0 ? idx : 0;
  }
  sl.value = S.day;
  S.seen = 0;
  renderCum();
  stepMonitor(false);
}
function stepMonitor(animated) {
  const d = S.data, h = d.hourly, day = S.day, date = h.dates[day];
  const rows = S.dayRows[day];
  const work = h.work[rows[0]];
  const dt = new Date(date + "T00:00:00");
  $("#rp-date").textContent = dateAz(date, true);
  const tAvg = rows.reduce((s, i) => s + h.temp[i], 0) / rows.length;
  $("#rp-meta").textContent = `${WEEK[(dt.getDay() + 6) % 7]}, ${work ? "iş günü" : "qeyri-iş günü"}, orta ${fmt(tAvg, 1)}°C`;
  $("#rp-slider").value = day;

  const parts = d.parts;
  const x = rows.map((i) => h.hour[i]);
  const act = rows.map((i) => h.kwh[i]);
  const exp = rows.map((i) => h.exp[i]);
  const thr = rows.map((i) => h.threshold[i]);
  const over = act.map((v, j) => thr[j] !== null && v > thr[j]);
  const nOver = over.filter(Boolean).length;
  $("#day-note").textContent = nOver ? `${nOver} saat həddi aşıb` : "Bütün saatlar büdcə daxilində";
  plot("ch-budget", [
    { type: "bar", name: "Faktiki", x, y: act, marker: { color: over.map((o) => (o ? COL.waste : COL.act)), cornerradius: 3 },
      customdata: rows.map((i, j) => [exp[j], act[j] - exp[j], h.people[i], parts[h.part[i]]]),
      hovertemplate: "saat %{x}:00, %{customdata[3]}<br>Faktiki: %{y:,.1f}<br>Büdcə: %{customdata[0]:,.1f}<br>Fərq: %{customdata[1]:+,.1f} kVt·saat<br>İnsan: %{customdata[2]}<extra></extra>" },
    { type: "scatter", mode: "lines", name: "Büdcə (model)", x, y: exp, line: { color: COL.ink, width: 2, shape: "spline" }, hoverinfo: "skip" },
    { type: "scatter", mode: "lines", name: "Xəbərdarlıq həddi", x, y: thr, line: { color: COL.waste, width: 1.5, dash: "dash", shape: "spline" }, hoverinfo: "skip" },
  ], { xaxis: { dtick: 2, title: { text: "saat", font: { size: 11 } }, range: [-0.6, 23.6] }, yaxis: { title: { text: "kVt·saat", font: { size: 11 } }, rangemode: "tozero" }, bargap: 0.18,
    transition: animated ? { duration: 160 } : undefined });

  const past = d.alerts.filter((a) => a.date <= date);
  const crit = past.filter((a) => a.level === "kritik").length;
  const ex = past.reduce((s, a) => s + a.excess, 0);
  const active = d.findings.filter((f) => f.kind === "dövr" && f.start <= date && f.end >= date);
  $("#mon-kpis").innerHTML =
    kpi("bell", "", "Xəbərdarlıq, ilin əvvəlindən", fmt(past.length), "", `${crit} kritik`) +
    kpi("flag", "waste", "Aktiv israf dövrü", fmt(active.length), "", active.length ? active.map((f) => f.part).join(", ") : "hazırda yoxdur") +
    kpi("pulse", "act", "Xəbərdarlıqlı günlərin artığı", fmt(ex), "kVt·saat", "ilin əvvəlindən bu günə qədər") +
    kpi("target", "ok", "Bu gün hədd aşan saat", fmt(nOver), "saat", nOver ? "simulyasiyada hədd aşımı" : "normal iş rejimi");
  const shown = past.slice(-80).reverse();
  const newCount = Math.max(0, past.length - S.seen);
  $("#feed").innerHTML = shown.map((a, j) => feedItem(a, animated && j < newCount)).join("") || `<li class="empty">Bu tarixə qədər xəbərdarlıq yoxdur.</li>`;
  $("#feed-count").textContent = `${past.length} qeyd`;
  S.seen = past.length;
  updateCumMarker(date);
}
function renderCum() {
  let c = 0;
  S.cum = S.daily.map((r) => (c += r.act - r.exp));
  plot("ch-cum", [
    { type: "scatter", mode: "lines", name: "Kumulyativ fərq", x: S.daily.map((r) => r.date), y: S.cum, line: { color: COL.waste, width: 2 },
      fill: "tozeroy", fillcolor: "rgba(200,69,44,.07)", hovertemplate: "%{x|%d.%m.%Y}: %{y:+,.0f} kVt·saat<extra></extra>" },
  ], { xaxis: Object.assign({ type: "date" }, monthTicks()), yaxis: { title: { text: "kVt·saat", font: { size: 11 } } }, showlegend: false, margin: { l: 64, r: 14, t: 24, b: 30 } });
}
function updateCumMarker(date) {
  const el = $("#ch-cum");
  if (!el || !el.layout) return;
  Plotly.relayout(el, { shapes: [{ type: "line", xref: "x", yref: "paper", x0: date, x1: date, y0: 0, y1: 1, line: { color: COL.ink, width: 1.5 } }],
    annotations: [{ x: date, y: 1, xref: "x", yref: "paper", text: dateAz(date), showarrow: false, yanchor: "bottom", font: { size: 11, color: COL.ink } }] });
}
function playReplay() {
  if (S.timer) return stopReplay();
  const btn = $("#play"); btn.innerHTML = icon("pause"); btn.setAttribute("aria-label", "Dayandır");
  const tick = () => {
    if (S.day >= S.data.hourly.dates.length - 1) return stopReplay();
    S.day++; stepMonitor(true);
    S.timer = setTimeout(tick, +$("#rp-speed").value);
  };
  S.timer = setTimeout(tick, 50);
}
function stopReplay() {
  clearTimeout(S.timer); S.timer = null;
  const btn = $("#play"); if (btn) { btn.innerHTML = icon("play"); btn.setAttribute("aria-label", "Oynat"); }
}

const SEASON = {
  "isitmə": { ic: "flame", col: COL.heat, text: "orta temperatur 15°C və aşağı" },
  "keçid": { ic: "leaf", col: COL.mild, text: "orta temperatur 15–22°C" },
  "soyutma": { ic: "snow", col: COL.act, text: "orta temperatur 22°C və yuxarı" },
};
function renderFesil() {
  const d = S.data;
  $("#seasons").innerHTML = ["isitmə", "keçid", "soyutma"].map((s) => {
    const rows = d.seasons.filter((r) => r.season === s);
    const days = rows.reduce((a, r) => a + r.days, 0);
    const w = rows.find((r) => r.daytype === "iş günü") || {};
    const temp = rows.reduce((a, r) => a + r.temp * r.days, 0) / (days || 1);
    const fs = d.findings.filter((f) => f.season === s && f.kind === "dövr");
    const fx = fs.reduce((a, f) => a + f.excess, 0);
    const m = SEASON[s];
    return `<div class="season"><span class="stripe" style="background:${m.col}"></span>
      <div class="season-h"><span class="si" style="background:${m.col}1f;color:${m.col}">${icon(m.ic)}</span>
      <div><h3>${s[0].toUpperCase() + s.slice(1)}</h3><p>${m.text}</p></div></div>
      <dl><div><dt>Gün sayı</dt><dd>${days}</dd></div><div><dt>Orta temperatur</dt><dd>${fmt(temp, 1)}°C</dd></div>
      <div><dt>İş günü orta yük</dt><dd>${fmt(w.kwh_day)} <small class="muted">kVt·saat</small></dd></div>
      <div><dt>Dövr tapıntıları</dt><dd>${fs.length} <small class="muted">/ ${fmt(fx)} kVt·saat</small></dd></div></dl></div>`;
  }).join("");

  if (d.equipment) {
    const eq = [...d.equipment].sort((a, b) => a.kvt_saat - b.kvt_saat);
    plot("ch-equip", [{ type: "bar", orientation: "h", x: eq.map((r) => r.kvt_saat / 1000), y: eq.map((r) => shortEq(r.qrup)),
      marker: { color: COL.act, cornerradius: 4 }, text: eq.map((r) => `${fmt(r.kvt_saat / 1000, 1)} MVt·saat, ${fmt(r["pay_%"], 1)}%`), textposition: "outside", cliponaxis: false,
      textfont: { color: COL.ink, size: 12 }, hovertemplate: "%{y}: %{x:,.1f} MVt·saat<extra></extra>" }],
      { margin: { l: 150, r: 130, t: 6, b: 30 }, xaxis: { title: { text: "MVt·saat/il", font: { size: 11 } } }, yaxis: { gridcolor: "rgba(0,0,0,0)" }, bargap: 0.42 });
    $("#eq-hint").textContent = "Alt-sayğac faylından. Saatlıq bölgü bu faylda yoxdur, ona görə tapıntılar avadanlığa fəsil və günün hissəsi qaydası ilə bağlanır.";
  } else {
    $("#ch-equip").innerHTML = `<p class="empty">Avadanlıq faylı yüklənməyib. "Data və ayarlar" bölməsindən əlavə edin.</p>`;
  }

  const em = d.empty_monthly;
  if (em && em.length) {
    plot("ch-empty", [
      { type: "bar", name: "Qeyri-iş günü, faktiki", x: em.map((r) => MONTHS[r.ay - 1]), y: em.map((r) => r.faktiki), marker: { color: COL.heat, cornerradius: 4 },
        customdata: em.map((r) => [r["boş_bina_norması"], r["artıq"], r["gün"]]),
        hovertemplate: "%{x}: %{y:,.0f} kVt·saat<br>Norma: %{customdata[0]:,.0f}<br>Artıq: %{customdata[1]:,.0f}<br>%{customdata[2]} gün<extra></extra>" },
      { type: "scatter", mode: "lines+markers", name: "Boş bina norması", x: em.map((r) => MONTHS[r.ay - 1]), y: em.map((r) => r["boş_bina_norması"]),
        line: { color: COL.ink2, width: 2, dash: "dot" }, marker: { size: 8, color: "#fff", line: { color: COL.ink2, width: 2 } }, hoverinfo: "skip" },
    ], { yaxis: { title: { text: "kVt·saat", font: { size: 11 } } } });
  }

  const share = (k) => { if (!d.equipment) return ""; const r = d.equipment.find((e) => e.qrup.toLowerCase().includes(k)); return r ? `${fmt(r.kvt_saat / 1000, 1)} MVt·saat (${fmt(r["pay_%"], 1)}%)` : "—"; };
  const rules = [
    ["snow", "Mərkəzi çiller və VRF", "çiller", "soyutma", "iş saatları", "Soyutma fəslində iş saatı artıqlığı: setpoint, COP və kompressoru yoxla, soyutma tələbini proqnozla."],
    ["fan", "AHU ventilyasiyası və VAV", "ahu", "bütün fəsillər", "iş saatları, axşam", "Doluluq azalanda hava axını azalmırsa: doluluğa görə idarəetmə, minimum hava tələbini qoru."],
    ["flame", "Qazanxana və nasoslar", "qazanxana", "isitmə", "gecə, səhər tezdən", "Gecə və səhər baza yükü artıbsa: qrafiki və temperatur kompensasiyasını yoxla."],
    ["heater", "Fərdi qızdırıcılar və rozetkalar", "qızdırıcı", "isitmə", "iş saatları, qeyri-iş günü", "Soyuq dövrdə iş saatı artıqlığı və iş bitəndən sonra qalan yük: rozetka qrafiki."],
    ["lamp", "İşıqlandırma, liftlər və İT", "şıqlandırma", "bütün fəsillər", "qeyri-iş günü, gecə", "Boş binada sabit yük: avtomatik söndürmə qrafiki, kritik yükləri saxla."],
    ["server", "Server otağının kondisionerləri", "server", "bütün fəsillər", "bütün gün", "Kritik yük: söndürmə yoxdur, yalnız səmərəlilik yoxlanır."],
  ];
  $("#tbl-rules tbody").innerHTML = `<tr><th>Sistem</th><th>Dövr üzrə istehlak</th><th>Fəsil</th><th>Günün hissəsi</th><th>Qayda və tədbir</th></tr>` +
    rules.filter((rule) => d.equipment?.some(e => e.qrup.toLowerCase().includes(rule[2]))).map((r) => `<tr><td><div class="rule-sys"><span class="ri">${icon(r[0])}</span>${r[1]}</div></td><td class="num">${share(r[2])}</td><td>${r[3]}</td><td>${r[4]}</td><td>${r[5]}</td></tr>`).join("");
}
function shortEq(q) {
  return q.replace("Mərkəzi çiller və VRF soyutma", "Çiller və VRF").replace("AHU ventilyasiyası və VAV", "AHU və VAV")
    .replace("Mərkəzi isitmə: qazanxana və nasoslar", "Qazanxana, nasoslar").replace("Fərdi elektrik qızdırıcıları və rozetkalar", "Qızdırıcı, rozetka")
    .replace("İşıqlandırma, liftlər və İT avadanlıqları", "İşıq, lift, İT").replace("Server otağının dəqiq kondisionerləri", "Server otağı");
}

const LEVER_GROUPS = [
  { id: "empty", title: "Boş bina / qeyri-iş günü tənzimlənməsi", desc: "BMS həftəsonu qrafiki, işıq və rozetka ayrılması", match: (f) => f.part === "qeyri-iş günü" },
  { id: "cool", title: "Soyutma sistemi (çiller / VRF) optimallaşdırılması", desc: "Setpoint, COP diaqnostikası və pik saat məhdudlaşdırması", match: (f) => f.part !== "qeyri-iş günü" && f.season === "soyutma" },
  { id: "mild", title: "Keçid mövsümü (AHU / VAV) bloklaması", desc: "Eyni vaxtda isitmə-soyutmanın qarşısının alınması", match: (f) => f.part !== "qeyri-iş günü" && f.season === "keçid" },
  { id: "heat", title: "İsitmə və gecə baza yükünün tənzimlənməsi", desc: "Hava kompensasiyası və gecə setback rejimi", match: (f) => f.part !== "qeyri-iş günü" && f.season === "isitmə" },
];
if (!S.levers) S.levers = { empty: true, cool: true, mild: true, heat: true };

function renderQenaet() {
  const d = S.data;
  const tariff = Math.max(0, +$("#c-tariff").value || 0);
  const share = +$("#c-share").value / 100;
  const early = $("#c-early").checked;
  $("#c-share-v").textContent = `${Math.round(share * 100)}%`;

  const leverBox = $("#q-levers");
  if (leverBox) {
    leverBox.innerHTML = LEVER_GROUPS.map((lg) => {
      const items = d.findings.filter(lg.match);
      const sum = items.reduce((s, f) => s + (early ? f.preventable : f.excess), 0);
      const kwhL = sum * share;
      return `<label class="lever-item ${S.levers[lg.id] ? "on" : ""}">
        <input type="checkbox" data-lever="${lg.id}" ${S.levers[lg.id] ? "checked" : ""}>
        <div>
          <b>${esc(lg.title)}</b>
          <span>${esc(lg.desc)} · ${items.length} tapıntı</span>
        </div>
        <div class="lever-val"><b>${fmt(kwhL)} kVt·s</b><small>${fmt(kwhL * tariff)} AZN</small></div>
      </label>`;
    }).join("");
    $$("#q-levers input[data-lever]").forEach((cb) => {
      cb.onchange = () => { S.levers[cb.dataset.lever] = cb.checked; renderQenaet(); };
    });
  }

  const activeFindings = d.findings.filter((f) => {
    const grp = LEVER_GROUPS.find((lg) => lg.match(f));
    return !grp || S.levers[grp.id];
  });
  const base = activeFindings.reduce((s, f) => s + (early ? f.preventable : f.excess), 0);
  const kwh = base * share;
  const area = parseFloat(String(d.meta["Obyektin sahəsi (m²)"] || "").replace(/\s/g, "").replace(",", "."));
  const intBefore = area > 0 ? d.kpi.total / area : null;
  const intAfter = area > 0 ? (d.kpi.total - kwh) / area : null;

  $("#calc-out").innerHTML = `
    <div><span>Enerji qənaəti</span><b class="g">${fmt(kwh)}</b><small>kVt·saat (${activeFindings.length}/${d.findings.length} tapıntı)</small></div>
    <div><span>Maliyyə qənaəti</span><b>${fmt(kwh * tariff)}</b><small>AZN, ${fmt(tariff, 3)} AZN/kVt·saat</small></div>
    <div><span>CO2 azalması</span><b class="g">${fmt(co2Ton(kwh), 1)}</b><small>ton, ${fmt(d.impact.co2_kg_per_kwh, 3)} kq/kVt·saat</small></div>
    <div><span>Təbii qaz ekvivalenti</span><b class="g">${fmt(gasM3(kwh))}</b><small>m³, İES-də yandırılmayacaq qaz</small></div>
    <div><span>${intBefore ? "Yeni enerji intensivliyi" : "Dövr üzrə istehlakdan payı"}</span><b>${intBefore ? `${fmt(intAfter, 1)}` : `${fmt(kwh / d.kpi.total * 100, 2)}%`}</b><small>${intBefore ? `əvvəl ${fmt(intBefore, 1)} kVt·saat/m²` : `${mwh(d.kpi.total)} MVt·saat-dan`}</small></div>`;

  const mSave = new Array(12).fill(0);
  activeFindings.forEach((f) => {
    const monTotals = new Array(12).fill(0);
    let totEx = 0;
    f.window.date.forEach((ds, j) => {
      if (ds >= f.start && ds <= f.end && (!early || (f.alert_date && ds > f.alert_date))) {
        const ex = Math.max(0, f.window.act[j] - f.window.exp[j]);
        const mi = parseInt(ds.slice(5, 7), 10) - 1;
        monTotals[mi] += ex; totEx += ex;
      }
    });
    if (totEx > 0) {
      for (let mi = 0; mi < 12; mi++) mSave[mi] += (monTotals[mi] / totEx) * (early ? f.preventable : f.excess) * share;
    }
  });
  const m = d.monthly;
  plot("ch-save-sim", [
    { type: "bar", name: "Mövcud faktiki", x: m.month.map((i) => MONTHS[i - 1]), y: m.act.map((v) => v / 1000), marker: { color: "#cbd5e1", cornerradius: 3 },
      hovertemplate: "%{x}: %{y:,.1f} MVt·saat (mövcud)<extra></extra>" },
    { type: "bar", name: "Tədbirdən sonra", x: m.month.map((i) => MONTHS[i - 1]), y: m.act.map((v, idx) => Math.max(0, v - mSave[m.month[idx] - 1]) / 1000), marker: { color: COL.ok, cornerradius: 3 },
      hovertemplate: "%{x}: %{y:,.1f} MVt·saat (optimallaşdırılmış)<extra></extra>" },
  ], { barmode: "group", margin: { l: 46, r: 8, t: 10, b: 28 }, yaxis: { title: { text: "MVt·saat", font: { size: 11 } } }, legend: { orientation: "h", x: 0, y: 1.15 } });

  const fs = [...activeFindings].sort((a, b) => (early ? a.preventable - b.preventable : a.excess - b.excess));
  plot("ch-save", [{
    type: "bar", orientation: "h", y: fs.map((f) => `${rangeAz(f.start, f.end)}, ${f.part}`), x: fs.map((f) => (early ? f.preventable : f.excess) * share),
    marker: { color: COL.ok, cornerradius: 4 }, text: fs.map((f) => fmt((early ? f.preventable : f.excess) * share)), textposition: "outside", cliponaxis: false,
    textfont: { color: COL.ink, size: 12 }, hovertemplate: "%{y}<br>%{x:,.0f} kVt·saat<extra></extra>",
  }], { margin: { l: 250, r: 64, t: 6, b: 30 }, xaxis: { title: { text: "kVt·saat", font: { size: 11 } }, tickformat: ",~f" }, yaxis: { gridcolor: "rgba(0,0,0,0)", tickfont: { size: 11.5 } }, bargap: 0.35 });
  const sc = [...new Set([0.5, 0.7, 0.9, share])].sort((a, b) => a - b);
  $("#tbl-scen tbody").innerHTML = sc.map((s) => `<tr class="${s === share ? "sel" : ""}"><td>${Math.round(s * 100)}%</td><td class="num">${fmt(base * s)}</td><td class="num">${fmt(base * s * tariff)}</td><td class="num">${fmt(gasM3(base * s))}</td><td class="num">${fmt(co2Ton(base * s), 1)}</td></tr>`).join("");
  chrome();
}

function mdLite(t) {
  const lines = t.split("\n");
  let html = "", inList = false;
  for (let raw of lines) {
    let l = esc(raw.trim()).replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
    if (/^[-*•]\s+/.test(l)) { if (!inList) { html += "<ul>"; inList = true; } html += `<li>${l.replace(/^[-*•]\s+/, "")}</li>`; continue; }
    if (inList) { html += "</ul>"; inList = false; }
    if (!l) continue;
    if (/^#+\s/.test(l)) html += `<h3>${l.replace(/^#+\s/, "")}</h3>`; else html += `<p>${l}</p>`;
  }
  return html + (inList ? "</ul>" : "");
}
function renderHesabat() {
  const d = S.data;
  $$("#rep-mode button").forEach((b) => b.classList.toggle("on", b.dataset.v === S.repMode));
  const g = $("#ground");
  if (S.repMode === "tpl") {
    $("#report-body").innerHTML = mdLite(d.summary);
    g.className = "ground ok";
    g.innerHTML = `<span class="gi">${icon("shield")}</span><div><b>Bütün rəqəmlər datadandır</b><span>Şablon mətn birbaşa hesablanmış faktlardan qurulur, model yoxdur.</span></div>`;
  } else if (S.ai) {
    $("#report-body").innerHTML = mdLite(S.ai.text);
    const bad = S.ai.ungrounded;
    const invalid = S.ai.evidence_checks.filter(row => !row.valid);
    g.className = "ground " + (bad.length || invalid.length ? "bad" : "ok");
    g.innerHTML = bad.length
      ? `<span class="gi">${icon("alert")}</span><div><b>${bad.length} rəqəm faktlarda tapılmadı</b><span>${bad.map((x) => fmt(x, x % 1 ? 1 : 0)).join(", ")}. Bu rəqəmləri hesabatdan çıxarın.</span></div>`
      : `<span class="gi">${icon("shield")}</span><div><b>${invalid.length ? "Mənbə ilə fərq var" : "Tapıntı məbləğləri yoxlanıb"}</b><span>${S.ai.evidence_checks.length - invalid.length}/${S.ai.evidence_checks.length} tapıntıda faktiki, gözlənilən və fərq həmin dövrün mənbə saatları ilə tutuşduruldu.</span></div>`;
  } else {
    $("#report-body").innerHTML = `<p class="empty">Geniş mühəndis şərhi hələ yaradılmayıb. Sağdakı düymədən istifadə edin.</p>`;
    g.className = "ground"; g.innerHTML = `<span class="gi">${icon("info")}</span><div><b>Yoxlama gözləyir</b><span>Şərh yaradılandan sonra bütün rəqəmlər avtomatik yoxlanacaq.</span></div>`;
  }
  const btn = $("#ai-run");
  btn.disabled = !d.ai_available;
  $("#ai-hint").textContent = "Yalnız yüklənmiş datasetin təsdiqlənmiş faktları əsasında deterministik mühəndis şərhi qurulur.";
}
async function runAI() {
  const btn = $("#ai-run");
  btn.disabled = true; btn.innerHTML = `${icon("refresh")}Şərh hazırlanır…`;
  try {
    const r = await fetch("/api/explain", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.assign({}, S.params, { tariff: +$("#c-tariff").value || 0 })) });
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || r.statusText);
    S.ai = j; S.repMode = "ai";
  } catch (e) { toast(e.message); }
  btn.innerHTML = `${icon("spark")}Geniş mühəndis şərhi yarat`;
  renderHesabat();
}

async function renderSohbet() {
  if (!S.chatSug) {
    try {
      const r = await fetch(`/api/chat/suggestions?${qs()}`);
      if (r.ok) S.chatSug = await r.json();
    } catch {  }
  }
  renderChatScope();
  renderChatQuick();
  renderChatThread();
}

function renderChatScope() {
  const box = $("#chat-scope");
  const sc = S.chatSug && S.chatSug.scope;
  if (!sc) return;
  $("#chat-cov").innerHTML = `${icon("database")}${fmt(sc.rows)} saat`;
  box.innerHTML = `
    <div class="panel-head"><h2><span data-icon="lock"></span>Dataset sərhədləri</h2></div>
    <ul class="scope-list">
      <li><span>Fayl</span><b>${esc(sc.file)}</b></li>
      <li><span>Saatlıq sətir</span><b>${fmt(sc.rows)} sətir</b></li>
      <li><span>Dövr</span><b>${esc(sc.period.replace(" — ", " – "))}</b></li>
      <li><span>Günlər</span><b>${sc.work_days} iş / ${sc.nonwork_days} qeyri-iş</b></li>
      <li><span>Tapıntılar</span><b>${sc.findings} ədəd</b></li>
      <li><span>Avadanlıq qrupları</span><b>${sc.equipment_groups ? `${sc.equipment_groups} qrup` : "yüklənməyib"}</b></li>
    </ul>
    <div class="scope-cols">${sc.columns.map((c) => `<span>${esc(c)}</span>`).join("")}</div>
    <div class="scope-warn">${icon("shield")}<span>CO2 emissiyası, qaz/su sayğacı, gələcək proqnoz və kənar mövzular datasetdə olmadığı üçün rədd edilir.</span></div>`;
  hydrateIcons(box);
}

function renderChatQuick() {
  const box = $("#chat-quick");
  const groups = (S.chatSug && S.chatSug.suggestions) || [];
  box.innerHTML = `<div class="panel-head"><h2><span data-icon="compass"></span>Hazır suallar</h2></div>` +
    groups.map((g) => {
      const isBound = g.category.toLowerCase().includes("sərhəd");
      return `<div class="quick-group">
        <h3>${esc(g.category)}</h3>
        <div class="quick-chips">
          ${g.items.map((q) => `<button type="button" class="qchip${isBound ? " boundary" : ""}" data-q="${esc(q)}">${esc(q)}</button>`).join("")}
        </div>
      </div>`;
    }).join("");
  hydrateIcons(box);
  $$("#chat-quick .qchip").forEach((b) => (b.onclick = () => sendChat(b.dataset.q)));
}

function renderChatThread() {
  const thread = $("#chat-thread");
  if (!S.chat.length) {
    const d = S.data;
    const starters = [
      ["target", "Sabah səhər ilk nəyi yoxlamalıyıq?"],
      ["chart", "15 iyul ilə 17 iyulu müqayisə et"],
      ["thermo", "Temperatur 30 dərəcədən yuxarı olan saatlarda istehlak necədir?"],
      ["gnomon", "İllik ümumi icmal və əsas göstəricilər nədir?"],
    ];
    thread.innerHTML = `
      <div class="chat-welcome">
        <h3>${icon("chat")}Sİ Söhbət</h3>
        <p><b>${esc(d.meta["Obyektin adı"] || d.file)}</b> üzrə bütün <b>${fmt(d.audit["analizə daxil sətir"])}</b> saatlıq ölçmə hazırdır. Tarix, iki günün müqayisəsi, ay, temperatur, insan sayı, tapıntı və ya avadanlıq barədə sual verə bilərsiniz.</p>
        <div class="chat-starters">
          ${starters.map(([ic, q]) => `<button type="button" class="starter-btn" data-q="${esc(q)}">${icon(ic)}<span>${esc(q)}</span></button>`).join("")}
        </div>
      </div>`;
    $$(".starter-btn", thread).forEach((b) => (b.onclick = () => sendChat(b.dataset.q)));
    return;
  }

  thread.innerHTML = S.chat.map((m, idx) => {
    if (m.role === "user") {
      return `<div class="msg-row user"><div class="msg-bubble">${esc(m.text)}</div></div>`;
    }
    const r = m.res;
    const stMeta = {
      verified: ["ok", "shield", "Datasetdən hesablanıb"],
      not_in_data: ["warn", "info", "Datasetdə yoxdur"],
      out_of_scope: ["waste", "block", "Datadan kənar sual rədd edildi"],
    }[r.status] || ["act", "info", "Cavab"];

    const metricsHtml = r.metrics && r.metrics.length
      ? `<div class="msg-metrics">${r.metrics.map((k) => `<div class="mchip ${k.tone || ""}"><span>${esc(k.label)}</span><b>${esc(k.value)}${k.unit ? `<small>${esc(k.unit)}</small>` : ""}</b></div>`).join("")}</div>`
      : "";

    const tableHtml = r.table && r.table.rows && r.table.rows.length
      ? `<div class="msg-table-wrap"><table class="tbl compact"><thead><tr>${r.table.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${r.table.rows.map((row) => `<tr>${row.map((cell) => `<td>${esc(cell)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`
      : "";

    const chartHtml = r.chart ? `<div id="chat-ch-${idx}" class="msg-chart"></div>` : "";
    const fupHtml = r.followups && r.followups.length
      ? `<div class="msg-followups">${r.followups.map((q) => `<button type="button" class="fup-btn" data-q="${esc(q)}">${esc(q)}</button>`).join("")}</div>`
      : "";

    const aud = r.audit || {};
    return `<div class="msg-row assistant">
      <div class="msg-card ${esc(r.status)}">
        <div class="msg-card-head">
          <span class="pill ${stMeta[0]}">${icon(stMeta[1])}${stMeta[2]}</span>
          <h3>${esc(r.title)}</h3>
          <button type="button" class="msg-copy" data-idx="${idx}">${icon("copy")}Kopyala</button>
        </div>
        ${metricsHtml}
        <div class="msg-body">${mdLite(r.answer)}</div>
        ${chartHtml}
        ${tableHtml}
        ${fupHtml}
        <details class="msg-audit">
          <summary>${icon("check")}Yoxlama izi: ${fmt(aud.rows_scanned || 0)} sətir oxundu, ${fmt(aud.rows_matched || 0)} sətir uyğunlaşdı (${fmt(aud.coverage_pct || 100, 0)}% əhatə)</summary>
          <div class="msg-audit-body">
            <div><b>Hesablama metodu:</b> ${esc(aud.method || "—")}</div>
            <div><b>Mənbələr:</b> ${(aud.sources || []).map(esc).join(", ") || "—"}</div>
          </div>
        </details>
      </div>
    </div>`;
  }).join("");

  S.chat.forEach((m, idx) => {
    if (m.role === "assistant" && m.res && m.res.chart) {
      const ch = m.res.chart;
      const traces = ch.series.map((s) => ({
        type: ch.type === "line" ? "scatter" : "bar",
        mode: ch.type === "line" ? "lines+markers" : undefined,
        name: s.name,
        x: ch.x,
        y: s.y,
        marker: ch.type === "bar" ? { color: s.color, cornerradius: 3 } : { size: 5, color: s.color },
        line: ch.type === "line" ? { color: s.color, width: 2, dash: s.dash || "solid" } : undefined,
      }));
      plot(`chat-ch-${idx}`, traces, {
        title: { text: ch.title, font: { size: 12.5, color: COL.ink2 }, x: 0, y: 0.98 },
        margin: { l: 52, r: 10, t: 32, b: 34 },
        yaxis: { title: { text: ch.y_label || "", font: { size: 11 } } },
        legend: { orientation: "h", x: 1, xanchor: "right", y: 1.15 },
      });
    }
  });

  $$(".fup-btn", thread).forEach((b) => (b.onclick = () => sendChat(b.dataset.q)));
  $$(".msg-copy", thread).forEach((b) => (b.onclick = () => {
    const item = S.chat[+b.dataset.idx];
    if (!item || !item.res) return;
    navigator.clipboard?.writeText(`${item.res.title}\n\n${item.res.answer}`);
    toast("Cavab buferə kopyalandı");
  }));
  thread.scrollTop = thread.scrollHeight;
}

async function sendChat(text, findingId = null) {
  const inp = $("#chat-input");
  const q = (text !== undefined ? text : inp.value).trim();
  if (!q || S.chatBusy) return;
  if (text === undefined) inp.value = "";
  S.chatBusy = true;
  $("#chat-send").disabled = true;
  S.chat.push({ role: "user", text: q });
  renderChatThread();

  try {
    const r = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.assign({}, S.params, { question: q, tariff: +$("#c-tariff").value || 0, finding_id: findingId })),
    });
    const j = await r.json();
    if (!r.ok) throw new Error(j.detail || r.statusText);
    S.chat.push({ role: "assistant", res: j });
  } catch (e) {
    S.chat.push({
      role: "assistant",
      res: {
        status: "out_of_scope",
        title: "Sorğu icra olunmadı",
        answer: e.message,
        metrics: [],
        audit: { rows_scanned: 0, rows_matched: 0, coverage_pct: 100, method: "Xəta idarəetməsi", sources: [] },
      },
    });
  }
  S.chatBusy = false;
  $("#chat-send").disabled = false;
  renderChatThread();
  if (text === undefined) inp.focus();
}

function clearChat() { S.chat = []; renderChatThread(); }
function exportChatTranscript() {
  if (!S.chat.length) { toast("Saxlamaq üçün söhbət mesajı yoxdur"); return; }
  const lines = S.chat.map((m) => m.role === "user"
    ? `SUAL: ${m.text}`
    : `CAVAB [${m.res.status}]: ${m.res.title}\n${m.res.answer}\n(Oxunan: ${m.res.audit.rows_scanned}, Uyğun: ${m.res.audit.rows_matched})`).join("\n\n---\n\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([lines], { type: "text/plain;charset=utf-8" }));
  a.download = "gnomon_sohbet.txt";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

function renderData() {
  const d = S.data;
  $("#tbl-audit tbody").innerHTML = Object.entries(d.audit).map(([k, v]) => `<tr><td>${esc(k[0].toUpperCase() + k.slice(1))}</td><td class="num">${typeof v === "number" ? fmt(v, v % 1 ? 2 : 0) : esc(v)}</td></tr>`).join("");
  const sg = Object.entries(d.model.sigma).map(([p, v]) => `${p} ${fmt(v, 1)}`).join("; ");
  $("#model-info").innerHTML = `<p>Model ${d.model.iterations} iterasiyada qurulub, ${d.model.excluded} gün-hissə təlimdən çıxarılıb. Gündəlik səs-küy σ (kVt·saat): ${sg}.</p>`;
  for (const [k, v] of Object.entries(S.params)) {
    const val = k === "min_kwh" && v === "auto" ? Math.round(d.model.min_kwh) : v;
    const inp = $(`#params [name="${k}"]`); if (inp) { inp.value = val; $(`#o-${k}`).textContent = k === "sens" ? (+val).toFixed(1) : val; }
  }
  const auto = S.params.min_kwh === "auto";
  $("#min-auto").checked = auto;
  $('#params [name="min_kwh"]').disabled = auto;
  $("#o-min_kwh").textContent = auto ? `${fmt(d.model.min_kwh)} (avtomatik)` : fmt(+S.params.min_kwh);
  $("#up-msg").textContent = d.file_id === "sample" ? "Hazırda nümunə data istifadə olunur: A binası, 2025." : `Yüklənmiş fayl: ${d.file}`;
  $("#up-msg").className = "msg";
}

const B = { viewer: null, model: null, tele: null, mode: "dev", hour: null, timer: null, fi: null, sel: null };
const DIV_STOPS = [[-3, "#1d4ed8"], [-1, "#93c5fd"], [0, "#f8fafc"], [1, "#fca5a5"], [3, "#dc2626"]];
const SEQ_STOPS = [[0, "#f8fafc"], [0.3, "#dbeafe"], [0.6, "#60a5fa"], [0.85, "#1d4ed8"], [1, "#0f172a"]];
const NO_DATA = "#e2e8f0";
function hex2rgb(h) { const n = parseInt(h.slice(1), 16); return [n >> 16, (n >> 8) & 255, n & 255]; }
function rampColor(stops, v) {
  if (v <= stops[0][0]) return stops[0][1];
  for (let i = 1; i < stops.length; i++) {
    if (v <= stops[i][0]) {
      const [a, ca] = stops[i - 1], [b, cb] = stops[i], t = (v - a) / (b - a);
      const x = hex2rgb(ca), y = hex2rgb(cb);
      return "#" + x.map((c, k) => Math.round(c + (y[k] - c) * t).toString(16).padStart(2, "0")).join("");
    }
  }
  return stops[stops.length - 1][1];
}
const rampCss = (stops) => `linear-gradient(90deg, ${stops.map(([v, c]) => `${c} ${((v - stops[0][0]) / (stops[stops.length - 1][0] - stops[0][0]) * 100).toFixed(0)}%`).join(", ")})`;
const viewerReady = () => new Promise((res) => (window.B3D ? res() : window.addEventListener("b3d-ready", res, { once: true })));
function bSaved() { try { return JSON.parse(localStorage.getItem(`ewa-building-${S.params.file_id}`) || "null"); } catch { return null; } }
function bSave() { try { localStorage.setItem(`ewa-building-${S.params.file_id}`, JSON.stringify(B.model)); } catch {  } }
async function bDefault(params = {}) {
  if (!params.gross_area) delete params.gross_area;
  const r = await fetch(`/api/building/default?${new URLSearchParams(Object.assign({ file_id: S.params.file_id }, params))}`);
  if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
  return r.json();
}
function hourCtx(i) {
  const h = S.data.hourly, part = S.data.parts[h.part[i]];
  const z = h.score[i];
  return { i, date: h.dates[h.day_index[i]], hour: h.hour[i], part, act: h.kwh[i], exp: h.exp[i], z,
    temp: h.temp[i], people: h.people[i], work: h.work[i] };
}
function bStartHour() {
  const h = S.data.hourly;
  const f = S.data.findings.filter((x) => x.kind === "dövr" && x.peak).sort((a, b) => b.excess - a.excess)[0];
  if (f) {
    const hr = f.peak.hour[f.peak.kwh.indexOf(Math.max(...f.peak.kwh))];
    for (let i = 0; i < h.kwh.length; i++) if (h.dates[h.day_index[i]] === f.peak.day && h.hour[i] === hr) return i;
  }
  return h.kwh.indexOf(Math.max(...h.kwh));
}

async function renderBina() {
  await viewerReady();
  if (!B.viewer) B.viewer = new B3D.Viewer($("#b3d-canvas"), { hover: bHover, select: (ud) => { B.sel = ud ? ud.room.id : null; bSelPanel(); }, wheelHint: bWheelHint });
  if (!B.model) {
    try { B.model = bSaved() || await bDefault(); } catch (e) { toast(`Bina modeli alınmadı: ${e.message}`); return; }
    bApply(false);
  }
  const n = S.data.hourly.kwh.length;
  $("#b3d-slider").max = n - 1;
  if (B.hour === null || B.hour >= n) B.hour = bStartHour();
  $("#b3d-loading").classList.add("off");
  bPassport(); bIntensity(); bTeleOut(); bStep(); bSelPanel();
}
function bApply(save) {
  B.viewer.setModel(B.model);
  B.fi = null; B.sel = null;
  const fl = B.model.floors;
  $("#b3d-floors").innerHTML = `<button class="all on" data-fi="">Bina</button>` +
    fl.map((f, i) => ({ f, i })).reverse().map(({ f, i }) => `<button data-fi="${i}" title="${esc(f.label)}">${f.index}</button>`).join("");
  $$("#b3d-floors button").forEach((b) => (b.onclick = () => bIsolate(b.dataset.fi === "" ? null : +b.dataset.fi)));
  const p = B.model.params || {};
  if (B.model.source.type === "norma") {
    $('#b3d-param [name="floors"]').value = p.floors; $('#b3d-param [name="rooms"]').value = p.rooms_per_floor;
    $('#b3d-param [name="floor_height"]').value = p.floor_height;
  }
  const src = B.model.source;
  $("#b3d-source").innerHTML = `<div class="b3d-src"><b>${esc(src.label)}</b><ul>${(B.model.assumptions || []).map((a) => `<li>${esc(a)}</li>`).join("")}</ul></div>`;
  if (save) bSave();
  bColor(); bSelPanel(); bPassport();
}
function bIsolate(fi) {
  B.fi = fi;
  B.viewer.isolate(fi);
  $$("#b3d-floors button").forEach((b) => b.classList.toggle("on", b.dataset.fi === (fi === null ? "" : String(fi))));
  $$("#b3d-view button").forEach((b) => b.classList.toggle("on", b.dataset.v === (fi === null ? "3d" : "plan")));
  bSelPanel();
}

function bColor() {
  if (!B.viewer || !B.viewer.rooms || !S.data) return;
  const c = hourCtx(B.hour), leg = $("#b3d-legend"), scope = $("#b3d-scope");
  const whole = `<p>Ölçmə səviyyəsi: bina. Konturun rəngi ümumi sayğac göstəricisini bildirir. Fasad sxematikdir.</p>`;
  if (scope) {
    scope.innerHTML = B.mode === "tele" && B.tele
      ? `${icon("plug")}<span>Ölçülən otaqlar: ${Object.keys(B.tele.rooms).length}/${B.model.stats.rooms}</span>`
      : `${icon("gauge")}<span>Bina üzrə 1 ümumi sayğac</span>`;
  }
  if (B.mode === "dev") {
    const col = c.z === null ? NO_DATA : rampColor(DIV_STOPS, c.z);
    B.viewer.setMeterColor(col, false);
    B.viewer.colorRooms(() => null);
    leg.innerHTML = `<b>Normadan kənarlaşma, σ</b><div class="ramp" style="background:${rampCss(DIV_STOPS)}"></div>
      <div class="ticks"><span>−3σ</span><span>0</span><span>Hədd +${fmt(S.params.sens,1)}σ</span><span>+3σ</span></div>${whole}`;
  } else if (B.mode === "load") {
    if (!B.p99) { const s = [...S.data.hourly.kwh].sort((a, b) => a - b); B.p99 = s[Math.floor(s.length * 0.99)]; }
    const col = rampColor(SEQ_STOPS, Math.min(1, c.act / (B.p99 || 1)));
    B.viewer.setMeterColor(col, false);
    B.viewer.colorRooms(() => null);
    leg.innerHTML = `<b>Faktiki yük, kVt·saat/saat</b><div class="ramp" style="background:${rampCss(SEQ_STOPS)}"></div>
      <div class="ticks"><span>0</span><span>${fmt(B.p99 / 2)}</span><span>${fmt(B.p99)}</span></div>${whole}`;
  } else if (B.mode === "tele") {
    B.viewer.setMeterColor(null, true);
    if (!B.tele) {
      B.viewer.colorRooms(() => NO_DATA);
      leg.innerHTML = `<b>Otaq telemetriyası</b><p>Fayl yüklənməyib. Aşağıdakı "Otaq telemetriyası" panelindən yükləyin.</p>`;
    } else {
      const vals = Object.values(B.tele.rooms).map((r) => r.kwh_m2).sort((a, b) => a - b);
      const top = vals[Math.floor((vals.length - 1) * 0.95)] || 1;
      B.viewer.colorRooms((id) => { const r = B.tele.rooms[id]; return !r ? NO_DATA : r.flag ? COL.waste : rampColor(SEQ_STOPS, Math.min(1, r.kwh_m2 / top)); });
      leg.innerHTML = `<b>Ölçülən otaqlar: ${Object.keys(B.tele.rooms).length}/${B.model.stats.rooms} · kVt·saat/m²</b><div class="ramp" style="background:${rampCss(SEQ_STOPS)}"></div>
        <div class="ticks"><span>0</span><span>${fmt(top / 2, 1)}</span><span>${fmt(top, 1)}</span></div>
        <p><span class="sw" style="background:${COL.waste}"></span>gecə payı anomal (z &gt; 3) &nbsp; <span class="sw" style="background:${NO_DATA}"></span>data yoxdur</p>`;
    }
  } else {
    B.viewer.setMeterColor(null, false);
    B.viewer.colorRooms(() => null);
    leg.innerHTML = `<b>Sadə görünüş</b><p>${fmt(B.model.stats.floors)} mərtəbə, ${fmt(B.model.stats.rooms)} otaq. Otağa klikləyin.</p>`;
  }
}

function bStep() {
  const c = hourCtx(B.hour);
  $("#b3d-slider").value = B.hour;
  $("#b3d-tl-date").textContent = `${dateAz(c.date, true)}, ${String(c.hour).padStart(2, "0")}:00`;
  const dt = new Date(c.date + "T00:00:00");
  $("#b3d-tl-meta").textContent = `${WEEK[(dt.getDay() + 6) % 7]}, ${c.part}`;
  if (B.mode === "dev" || B.mode === "load") bColor();
  bNow(c);
}
function bNow(c) {
  const st = c.z === null ? ["low", "info", "Yayılma qiymətləndirilmir"] : c.z > S.params.sens ? ["warn", "alert", "Xəbərdarlıq həddi aşılıb"] : c.z < -S.params.sens ? ["low", "info", "Normadan aşağı"] : ["ok", "check", "Normal rejim"];
  const active = S.data.findings.filter((f) => f.part === c.part && f.start <= c.date && f.end >= c.date && f.window.date.includes(c.date));
  $("#b3d-now").innerHTML = `<h3>${icon("clock")}Seçilmiş saat</h3><p class="sub">${dateAz(c.date, true)}, ${String(c.hour).padStart(2, "0")}:00, ${c.work ? "iş günü" : "qeyri-iş günü"}</p>
    <div class="b3d-state ${st[0]}">${icon(st[1])}<span><b>${st[2]}</b>, ${c.z === null ? "—" : fmt(c.z, 1) + "σ"}</span></div>
    <dl class="kv">
      <dt>Faktiki</dt><dd>${fmt(c.act, 1)} <small>kVt·saat</small></dd>
      <dt>Büdcə (model)</dt><dd>${fmt(c.exp, 1)} <small>kVt·saat</small></dd>
      <dt>Fərq</dt><dd>${c.act >= c.exp ? "+" : "−"}${fmt(Math.abs(c.act - c.exp), 1)} <small>kVt·saat</small></dd>
      <dt>Xarici temperatur</dt><dd>${fmt(c.temp, 1)}°C</dd>
      <dt>Binada insan</dt><dd>${fmt(c.people)} <small>nəfər</small></dd>
      <dt>Günün hissəsi</dt><dd>${c.part}</dd>
    </dl>
    ${active.length ? `<div class="b3d-note">${icon("flag")}<span>Aktiv israf dövrü: ${active.map((f) => `<a href="#" data-f="${f.id}">${esc(rangeAz(f.start, f.end))}</a>`).join(", ")}</span></div>` : ""}`;
  $$("#b3d-now a[data-f]").forEach((a) => (a.onclick = (e) => { e.preventDefault(); openFinding(+a.dataset.f); }));
}
function bFindRoom(id) {
  for (const f of B.model.floors) { const r = f.rooms.find((x) => x.id === id); if (r) return { r, f }; }
  return null;
}
function bSelPanel() {
  const box = $("#b3d-sel");
  if (!B.model) return;
  const hit = B.sel ? bFindRoom(B.sel) : null;
  if (hit) {
    const { r, f } = hit, t = B.tele && B.tele.rooms[r.id];
    box.innerHTML = `<h3>${icon("grid")}${esc(r.name)}</h3><p class="sub">${esc(f.label)}, kod ${r.id}</p>
      <dl class="kv"><dt>Sahə</dt><dd>${fmt(r.area, 1)} <small>m²</small></dd><dt>Mənbə</dt><dd>${B.model.source.type === "norma" ? "standart sxem" : B.model.source.type.toUpperCase()}</dd>
      ${t ? `<dt>Ölçülmüş istehlak</dt><dd>${fmt(t.kwh)} <small>kVt·saat</small></dd><dt>m² başına</dt><dd>${fmt(t.kwh_m2, 1)} <small>kVt·saat/m²</small></dd>
        <dt>Gecə payı</dt><dd>${fmt(t.night_share, 1)}% <small>median ${fmt(B.tele.night_median, 1)}%</small></dd>
        <dt>Qeyri-iş günü payı</dt><dd>${fmt(t.nonwork_share, 1)}%</dd><dt>Robust z (gecə)</dt><dd>${t.z_night >= 0 ? "+" : "−"}${fmt(Math.abs(t.z_night), 1)}</dd>` : ""}</dl>
      ${t ? `${t.flag ? `<div class="b3d-state warn" style="margin-top:12px">${icon("alert")}<span>Gecə istehlakı digər otaqlardan kəskin yüksəkdir</span></div>` : ""}<div id="ch-room" class="chart h-200"></div>`
        : `<div class="b3d-note">${icon("info")}<span>Bu otaq üçün ölçmə yoxdur. Sayğac binanı bütöv ölçür, ona görə otağa ayrıca rəqəm verilmir.</span></div>`}`;
    if (t) plot("ch-room", [{ type: "bar", x: [...Array(24).keys()], y: t.profile, marker: { color: COL.act, cornerradius: 2 }, hovertemplate: "saat %{x}:00, %{y:,.2f} kVt·saat<extra></extra>" }],
      { margin: { l: 44, r: 6, t: 24, b: 28 }, title: { text: "Orta saatlıq profil", font: { size: 12, color: COL.ink2 }, x: 0 }, xaxis: { dtick: 4 }, bargap: 0.15 });
    return;
  }
  if (B.fi !== null) {
    const f = B.model.floors[B.fi], area = f.rooms.reduce((s, r) => s + r.area, 0);
    const tot = B.tele && B.tele.floors[f.index];
    box.innerHTML = `<h3>${icon("layers")}${esc(f.label)}</h3><p class="sub">Otağa klikləyin</p>
      <dl class="kv"><dt>Otaq sayı</dt><dd>${f.rooms.length}</dd><dt>Otaqların sahəsi</dt><dd>${fmt(area)} <small>m²</small></dd>
      <dt>Hündürlük</dt><dd>${fmt(f.elevation, 1)} <small>m səviyyəsində</small></dd>
      ${tot !== undefined && tot !== null ? `<dt>Ölçülmüş istehlak</dt><dd>${fmt(tot)} <small>kVt·saat</small></dd>` : ""}</dl>`;
    return;
  }
  const s = B.model.stats;
  box.innerHTML = `<h3>${icon("building")}${esc(B.model.name)}</h3><p class="sub">Mərtəbəni soldan seçin və ya otağa klikləyin</p>
    <dl class="kv"><dt>Mərtəbə</dt><dd>${s.floors}</dd><dt>Otaq</dt><dd>${fmt(s.rooms)}</dd>
    <dt>Ölçülər</dt><dd>${fmt(B.model.size.w, 1)} × ${fmt(B.model.size.d, 1)} × ${fmt(B.model.size.h, 1)} <small>m</small></dd>
    <dt>Modelin ümumi sahəsi</dt><dd>${fmt(s.gross_m2)} <small>m²</small></dd><dt>Otaqların sahəsi</dt><dd>${fmt(s.room_m2)} <small>m²</small></dd></dl>`;
}
function bHover(ud, e) {
  const tip = $("#b3d-tip");
  if (!ud || !e) { tip.classList.remove("on"); return; }
  const t = B.tele && B.tele.rooms[ud.room.id];
  tip.innerHTML = `<b>${esc(ud.room.name)}</b><br>${esc(ud.floor.label)}, ${fmt(ud.room.area, 1)} m²${t ? `<br>${fmt(t.kwh_m2, 1)} kVt·saat/m², gecə ${fmt(t.night_share, 1)}%` : ""}`;
  const r = $("#b3d-canvas").getBoundingClientRect();
  tip.style.left = `${Math.min(e.clientX - r.left + 14, r.width - 250)}px`;
  tip.style.top = `${e.clientY - r.top + 14}px`;
  tip.classList.add("on");
}
function bArea() {
  const a = parseFloat(String(S.data.meta["Obyektin sahəsi (m²)"] || "").replace(/\s/g, "").replace(",", "."));
  return a > 0 ? { v: a, src: "dataset" } : { v: B.model ? B.model.stats.gross_m2 : NaN, src: "model" };
}
function bPassport() {
  if (!B.model || !S.data) return;
  const d = S.data, h = d.hourly, A = bArea();
  const staff = parseInt(String(d.meta["İşçi sayı"] || "").match(/\d+/) || "0", 10);
  let pk = 0; h.kwh.forEach((v, i) => { if (v > h.kwh[pk]) pk = i; });
  const night = h.kwh.filter((v, i) => h.work[i] && [23, 0, 1, 2, 3, 4].includes(h.hour[i])).sort((a, b) => a - b);
  const mid = Math.floor(night.length / 2);
  const base = night.length % 2 ? night[mid] : (night[mid - 1] + night[mid]) / 2;
  const s = B.model.stats;
  $("#b3d-pass").innerHTML = `
    <div><dt>Ümumi sahə</dt><dd>${fmt(A.v)} <small>m², ${A.src === "dataset" ? "datasetdən" : "modeldən"}</small></dd></div>
    <div><dt>Model</dt><dd>${s.floors} × ${s.rooms_per_floor[0]}${new Set(s.rooms_per_floor).size > 1 ? "+" : ""} <small>mərtəbə × otaq</small></dd></div>
    <div><dt>Enerji intensivliyi</dt><dd>${fmt(d.kpi.total / A.v, 1)} <small>kVt·saat/m²</small></dd></div>
    <div><dt>İşçi başına</dt><dd>${staff ? fmt(d.kpi.total / staff) : "—"} <small>kVt·saat${staff ? `, ${fmt(staff)} ştat` : ""}</small></dd></div>
    <div><dt>Pik saat</dt><dd>${fmt(h.kwh[pk], 1)} <small>kVt·saat, ${dateAz(h.dates[h.day_index[pk]])} ${String(h.hour[pk]).padStart(2, "0")}:00</small></dd></div>
    <div><dt>Gecə baza yükü</dt><dd>${fmt(base, 1)} <small>kVt·saat/saat, iş günü 23:00–05:00 median</small></dd></div>`;
}
function bIntensity() {
  const m = S.data.monthly, A = bArea().v;
  plot("ch-intensity", [{ type: "bar", x: m.month.map((i) => MONTHS[i - 1]), y: m.act.map((v) => v / A), marker: { color: COL.act, cornerradius: 3 },
    hovertemplate: "%{x}: %{y:.2f} kVt·saat/m²<extra></extra>" }],
    { margin: { l: 44, r: 6, t: 8, b: 26 }, xaxis: { tickangle: 0, tickfont: { size: 10 } }, yaxis: { title: { text: "kVt·saat/m²", font: { size: 11 } }, tickformat: ",.1f" }, bargap: 0.3 });
}
function bTeleOut() {
  const box = $("#b3d-tele-out");
  if (!B.tele) { box.innerHTML = ""; return; }
  const t = B.tele;
  const flagged = Object.entries(t.rooms).filter(([, r]) => r.flag).sort((a, b) => b[1].z_night - a[1].z_night);
  box.innerHTML = `<dl class="kv" style="margin-top:12px"><dt>Fayl</dt><dd>${esc(t.file)}</dd><dt>Dövr</dt><dd>${t.period.join(" – ")}</dd>
    <dt>Uyğunlaşan otaq</dt><dd>${fmt(t.rooms_matched)} / ${fmt(t.rooms_total)}</dd><dt>Oxunan sətir</dt><dd>${fmt(t.rows)}${t.bad_rows ? ` <small>${fmt(t.bad_rows)} xətalı atıldı</small>` : ""}</dd>
    ${t.balance ? `<dt>Eyni ${t.balance.hours} saat üzrə bina / ölçülən otaqlar</dt><dd>${fmt(t.balance.building,2)} / ${fmt(t.balance.rooms,2)} kVt·saat</dd><dt>Ölçmələr arasındakı fərq</dt><dd>${fmt(t.balance.difference,2)} kVt·saat</dd>` : ""}
    <dt>Anomal gecə yükü</dt><dd>${flagged.length} <small>otaq</small></dd></dl>
    ${t.unmatched.length ? `<p class="muted small">Modeldə tapılmayan otaqlar: ${t.unmatched.map(esc).join(", ")}</p>` : ""}
    <ul class="tele-list">${flagged.slice(0, 8).map(([id, r]) => `<li data-id="${esc(id)}"><span>${esc(bFindRoom(id).r.name)}</span><b>gecə ${fmt(r.night_share, 1)}%</b></li>`).join("")}</ul>`;
  $$("#b3d-tele-out li[data-id]").forEach((li) => (li.onclick = () => {
    const hit = bFindRoom(li.dataset.id);
    bIsolate(B.model.floors.indexOf(hit.f));
    B.viewer.select(li.dataset.id);
  }));
}
function bPlay() {
  if (B.timer) return bStop();
  $("#b3d-play").innerHTML = icon("pause");
  const tick = () => {
    if (B.hour >= S.data.hourly.kwh.length - 1) return bStop();
    B.hour++; bStep();
    B.timer = setTimeout(tick, +$("#b3d-speed").value);
  };
  B.timer = setTimeout(tick, 30);
}
function bStop() { clearTimeout(B.timer); B.timer = null; const b = $("#b3d-play"); if (b) b.innerHTML = icon("play"); }
function bWheelHint() {
  const h = $("#b3d-hint");
  if (!h || h.classList.contains("on")) return;
  h.classList.add("on");
  clearTimeout(h._t);
  h._t = setTimeout(() => h.classList.remove("on"), 1600);
}
function bBind() {
  $("#b3d-zin").onclick = () => B.viewer && B.viewer.zoom(0.8);
  $("#b3d-zout").onclick = () => B.viewer && B.viewer.zoom(1.25);
  $("#b3d-zreset").onclick = () => B.viewer && B.viewer.resetView();
  $$("#b3d-mode button").forEach((b) => (b.onclick = () => {
    B.mode = b.dataset.v; $$("#b3d-mode button").forEach((x) => x.classList.toggle("on", x === b)); bColor();
  }));
  $$("#b3d-view button").forEach((b) => (b.onclick = () => {
    if (!B.viewer) return;
    $$("#b3d-view button").forEach((x) => x.classList.toggle("on", x === b)); B.viewer.view(b.dataset.v);
  }));
  $("#b3d-explode").oninput = (e) => B.viewer && B.viewer.setExplode(+e.target.value);
  $("#b3d-facade").onchange = (e) => B.viewer && B.viewer.setFacade(e.target.checked);
  $("#b3d-labels").onchange = (e) => B.viewer && B.viewer.setLabels(e.target.checked);
  $("#b3d-play").onclick = bPlay;
  $("#b3d-slider").oninput = (e) => { bStop(); B.hour = +e.target.value; bStep(); };
  const pickName = (inp) => { const l = inp.closest(".pick"); if (inp.files.length) { l.classList.add("has"); l.lastElementChild.textContent = inp.files[0].name; } };
  ["#b3d-plan-file", "#b3d-tele-file"].forEach((s) => $(s).addEventListener("change", (e) => pickName(e.target)));
  const msg = (id, text, kind) => { const m = $(id); m.textContent = text; m.className = "msg" + (kind ? " " + kind : ""); };
  $("#b3d-param").onsubmit = async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    try { B.model = await bDefault(Object.fromEntries(fd)); B.tele = null; bApply(true); bTeleOut(); msg("#b3d-plan-msg", `Sxem quruldu: ${B.model.stats.floors} mərtəbə, ${fmt(B.model.stats.rooms)} otaq.`, "ok"); }
    catch (err) { msg("#b3d-plan-msg", err.message, "err"); }
  };
  $("#b3d-plan").onsubmit = async (e) => {
    e.preventDefault();
    const f = $("#b3d-plan-file").files[0];
    if (!f) return msg("#b3d-plan-msg", "Əvvəlcə DXF və ya JSON faylını seçin.", "err");
    const fd = new FormData();
    fd.append("file", f);
    fd.append("floors", $('#b3d-param [name="floors"]').value);
    fd.append("floor_height", $('#b3d-param [name="floor_height"]').value);
    msg("#b3d-plan-msg", "Çertyoj oxunur…");
    try {
      const r = await fetch("/api/building/plan", { method: "POST", body: fd });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail || r.statusText);
      B.model = j; B.tele = null; bApply(true); bTeleOut();
      msg("#b3d-plan-msg", `Model yeniləndi: ${j.stats.floors} mərtəbə, ${fmt(j.stats.rooms)} otaq, kontur ${fmt(j.size.w, 1)} × ${fmt(j.size.d, 1)} m.`, "ok");
    } catch (err) { msg("#b3d-plan-msg", `Çertyoj qəbul olunmadı: ${err.message}`, "err"); }
  };
  $("#b3d-reset").onclick = async (e) => {
    e.preventDefault();
    localStorage.removeItem(`ewa-building-${S.params.file_id}`);
    try { B.model = await bDefault(); B.tele = null; bApply(false); bTeleOut(); msg("#b3d-plan-msg", "Standart sxemə qaytarıldı.", "ok"); }
    catch (err) { msg("#b3d-plan-msg", err.message, "err"); }
  };
  $("#b3d-export").onclick = (e) => {
    e.preventDefault();
    if (!B.model) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(B.model)], { type: "application/json" }));
    a.download = `gnomon_bina_modeli_${(B.model.name || "bina").replace(/\s+/g, "_")}.json`;
    a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };
  $("#b3d-tele").onsubmit = async (e) => {
    e.preventDefault();
    const f = $("#b3d-tele-file").files[0];
    if (!f) return msg("#b3d-tele-msg", "Əvvəlcə telemetriya faylını seçin.", "err");
    if (!B.model) return;
    const fd = new FormData();
    fd.append("file", f); fd.append("model", JSON.stringify(B.model)); fd.append("file_id", S.params.file_id);
    msg("#b3d-tele-msg", "Telemetriya analiz olunur…");
    try {
      const r = await fetch("/api/building/telemetry", { method: "POST", body: fd });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail || r.statusText);
      B.tele = j; B.mode = "tele";
      $$("#b3d-mode button").forEach((x) => x.classList.toggle("on", x.dataset.v === "tele"));
      bColor(); bTeleOut(); bSelPanel();
      msg("#b3d-tele-msg", `${fmt(j.rooms_matched)} otağın datası bağlandı.`, "ok");
    } catch (err) { msg("#b3d-tele-msg", `Fayl qəbul olunmadı: ${err.message}`, "err"); }
  };
}

function fmtStamp(iso) {
  if (!iso) return "Daimi nümunə";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString("az-AZ", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
}

function openAnalysis(fileId) {
  if (S.params.file_id === fileId) { location.hash = "icmal"; return; }
  S.params.file_id = fileId; save(); S.sel = null; S.day = 0;
  location.hash = "icmal";
  load().then(() => toast("Seçilmiş analiz açıldı"));
}

async function renderTarixce() {
  const body = $("#tbl-history tbody");
  try {
    const r = await fetch("/api/history");
    if (!r.ok) throw new Error((await r.json()).detail || r.statusText);
    const j = await r.json();
    $("#nav-history").textContent = j.items.length;
    body.innerHTML = j.items.map((h) => {
      const on = h.file_id === S.params.file_id;
      return `<tr class="${on ? "sel" : ""}" data-fid="${esc(h.file_id)}" tabindex="0">
        <td><b>${esc(h.building || h.name)}</b><div class="muted small">${esc(h.name)}${h.equipment ? " · avadanlıq faylı ilə" : ""}</div></td>
        <td>${esc(String(h.period || "").replace(" — ", " – "))}</td>
        <td>${esc(fmtStamp(h.uploaded))}</td>
        <td class="num">${fmt(h.hours)}</td>
        <td class="num">${fmt(h.findings)}</td>
        <td class="num">${fmt(h.waste_kwh)}</td>
        <td class="num">${fmt(h.waste_pct, 2)}%</td>
        <td class="num">${on ? `<span class="pill act">Açıqdır</span>` : `<button class="btn ghost sm" type="button" data-open="${esc(h.file_id)}">Aç</button>`}</td>
      </tr>`;
    }).join("");
    $$("#tbl-history tbody tr[data-fid]").forEach((tr) => {
      tr.onclick = () => openAnalysis(tr.dataset.fid);
      tr.onkeydown = (e) => { if (e.key === "Enter") openAnalysis(tr.dataset.fid); };
    });
  } catch (e) {
    body.innerHTML = `<tr><td colspan="8" class="muted">Tarixçə alınmadı: ${esc(e.message)}</td></tr>`;
  }
}

const RENDER = { tarixce: renderTarixce, bina: renderBina, icmal: renderIcmal, tapintilar: renderTapintilar, analitika: renderAnalitika, monitor: renderMonitor, fesil: renderFesil, qenaet: renderQenaet, sohbet: renderSohbet, hesabat: renderHesabat, data: renderData };

function bind() {
  hydrateIcons();
  bBind();
  const shell = $("#shell");
  if (localStorage.getItem("ewa-side-collapsed") === "1") shell.classList.add("collapsed");
  $("#side-collapse").onclick = () => {
    shell.classList.toggle("collapsed");
    localStorage.setItem("ewa-side-collapsed", shell.classList.contains("collapsed") ? "1" : "0");
    setTimeout(() => {
      $$(`.page.on .js-plotly-plot`).forEach((el) => Plotly.Plots.resize(el));
    }, 300);
  };
  const closeDrawer = () => { $(".side").classList.remove("open"); $("#side-backdrop").classList.remove("on"); };
  $("#menu-btn").onclick = () => {
    const open = $(".side").classList.toggle("open");
    $("#side-backdrop").classList.toggle("on", open);
  };
  $("#side-backdrop").onclick = closeDrawer;
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDrawer(); });
  $("#chat-form").onsubmit = (e) => { e.preventDefault(); sendChat(); };
  $("#chat-clear").onclick = clearChat;
  $("#chat-export").onclick = exportChatTranscript;
  $$("#f-kind button").forEach((b) => (b.onclick = () => { S.fKind = b.dataset.v; $$("#f-kind button").forEach((x) => x.classList.toggle("on", x === b)); renderTable(); }));
  $("#f-sort").onchange = (e) => { S.fSort = e.target.value; renderTable(); };
  $("#play").onclick = playReplay;
  $("#rp-slider").oninput = (e) => { stopReplay(); S.day = +e.target.value; stepMonitor(false); };
  ["#c-tariff", "#c-share", "#c-early"].forEach((s) => $(s).addEventListener("input", () => { if (S.data) { renderQenaet(); S.rendered.icmal = false; } }));
  $$("#rep-mode button").forEach((b) => (b.onclick = () => { S.repMode = b.dataset.v; renderHesabat(); }));
  $("#ai-run").onclick = runAI;
  $("#rep-print").onclick = () => window.print();
  initCommandPalette();
  $$("#params input[type=range]").forEach((inp) => (inp.oninput = () => { $(`#o-${inp.name}`).textContent = inp.name === "sens" ? (+inp.value).toFixed(1) : inp.value; }));
  $("#min-auto").onchange = (e) => {
    const inp = $('#params [name="min_kwh"]');
    inp.disabled = e.target.checked;
    $("#o-min_kwh").textContent = e.target.checked && S.data ? `${fmt(S.data.model.min_kwh)} (avtomatik)` : inp.value;
  };
  $("#params").onsubmit = (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    for (const [k, v] of fd) S.params[k] = +v;
    S.params.min_kwh = $("#min-auto").checked ? "auto" : +$('#params [name="min_kwh"]').value;
    save(); S.day = 0; load(); toast("Analiz yeni parametrlərlə yenilənir");
  };
  const form = $("#up-form");
  ["dragenter", "dragover"].forEach((t) => form.addEventListener(t, (e) => { e.preventDefault(); form.classList.add("over"); }));
  ["dragleave", "drop"].forEach((t) => form.addEventListener(t, (e) => { e.preventDefault(); form.classList.remove("over"); }));
  const showPick = (inp) => { const l = inp.closest(".pick"); if (inp.files.length) { l.classList.add("has"); l.lastElementChild.textContent = inp.files[0].name; } };
  ["#up-file", "#up-eq"].forEach((s) => $(s).addEventListener("change", (e) => showPick(e.target)));
  form.addEventListener("drop", (e) => { if (e.dataTransfer.files.length) { $("#up-file").files = e.dataTransfer.files; showPick($("#up-file")); } });
  $("#up-preview").onclick = async () => {
    const file = $("#up-file").files[0], out = $("#up-audit");
    if (!file) { out.innerHTML = `<div class="ap-cell"><span>Xəbərdarlıq</span><b>Əvvəlcə saatlıq dataset seçin.</b></div>`; return; }
    const body = new FormData(); body.append("file", file);
    out.innerHTML = `<div class="ap-cell"><span>Status</span><b>Ölçmələr yoxlanılır…</b></div>`;
    try {
      const response = await fetch("/api/preview", { method: "POST", body }), audit = await response.json();
      if (!response.ok) throw new Error(audit.detail);
      if ($("#up-file").files[0] === file) {
        out.innerHTML = Object.entries(audit).map(([k, v]) => `<div class="ap-cell"><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("");
      }
    } catch (err) { out.innerHTML = `<div class="ap-cell"><span>Xəta</span><b style="color:var(--waste)">${esc(err.message)}</b></div>`; }
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const msg = $("#up-msg");
    if (!$("#up-file").files.length) { msg.textContent = "Əvvəlcə saatlıq dataset faylını seçin."; msg.className = "msg err"; return; }
    const fd = new FormData();
    fd.append("file", $("#up-file").files[0]);
    if ($("#up-eq").files.length) fd.append("equipment", $("#up-eq").files[0]);
    msg.textContent = "Fayl yüklənir və analiz olunur…"; msg.className = "msg";
    try {
      const r = await fetch("/api/upload", { method: "POST", body: fd });
      const j = await r.json();
      if (!r.ok) throw new Error(j.detail || r.statusText);
      S.params.file_id = j.file_id; save(); S.sel = null; S.day = 0;
      await load();
      msg.textContent = `${j.name} yükləndi, analiz olundu və tarixçəyə əlavə edildi.`; msg.className = "msg ok";
    } catch (err) { msg.textContent = `Fayl qəbul olunmadı: ${err.message}`; msg.className = "msg err"; }
  };
  $("#use-sample").onclick = () => { S.params.file_id = "sample"; save(); S.sel = null; S.day = 0; load(); };
}

function initCommandPalette() {
  const modal = $("#cmd-modal"), inp = $("#cmd-input"), list = $("#cmd-list");
  if (!modal || !inp || !list) return;
  let activeIdx = 0;
  let items = [];

  const open = () => { modal.hidden = false; inp.value = ""; renderCmd(); setTimeout(() => inp.focus(), 10); };
  const close = () => { modal.hidden = true; };

  const renderCmd = () => {
    const q = inp.value.trim().toLowerCase();
    items = [];
    if (q) {
      items.push({
        icon: "chat",
        title: `Sİ Söhbətdə soruş: "${inp.value.trim()}"`,
        meta: "100% dataset üzərindən cavab",
        run: () => askInChat(inp.value.trim()),
      });
    }
    Object.entries(PAGES).forEach(([id, [title]]) => {
      if (!q || title.toLowerCase().includes(q) || id.includes(q)) {
        items.push({ icon: "compass", title, meta: "Bölməyə keç", run: () => { location.hash = id; } });
      }
    });
    if (S.data) {
      S.data.findings.forEach((f) => {
        const lbl = `Tapıntı №${f.id + 1}: ${rangeAz(f.start, f.end)} (${f.part})`;
        const hay = `${lbl} ${f.headline || ""} ${f.cause}`.toLowerCase();
        if (!q || hay.includes(q)) {
          items.push({
            icon: "flag",
            title: lbl,
            meta: `+${fmt(f.excess)} kVt·saat · ${f.headline || ""}`,
            run: () => openFinding(f.id),
          });
        }
      });
    }
    items = items.slice(0, 14);
    activeIdx = 0;
    list.innerHTML = items.map((it, idx) => `
      <li class="${idx === 0 ? "on" : ""}" data-ci="${idx}">
        ${icon(it.icon)}
        <div><b>${esc(it.title)}</b><span>${esc(it.meta)}</span></div>
      </li>`).join("") || `<li class="empty">Uyğun nəticə yoxdur.</li>`;
    $$("li[data-ci]", list).forEach((li) => {
      li.onclick = () => { const it = items[+li.dataset.ci]; if (it) { close(); it.run(); } };
    });
  };

  $("#cmd-btn").onclick = open;
  $("#cmd-backdrop").onclick = close;
  inp.oninput = renderCmd;
  inp.onkeydown = (e) => {
    const lis = $$("li[data-ci]", list);
    if (e.key === "ArrowDown") { e.preventDefault(); activeIdx = Math.min(lis.length - 1, activeIdx + 1); }
    else if (e.key === "ArrowUp") { e.preventDefault(); activeIdx = Math.max(0, activeIdx - 1); }
    else if (e.key === "Enter" && items[activeIdx]) { e.preventDefault(); close(); items[activeIdx].run(); return; }
    else if (e.key === "Escape") { close(); return; }
    else return;
    lis.forEach((li, i) => li.classList.toggle("on", i === activeIdx));
  };
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      if (modal.hidden) open(); else close();
    } else if (e.key === "Escape" && !modal.hidden) {
      close();
    }
  });
}

async function openLatest() {
  try {
    const r = await fetch("/api/history");
    if (r.ok) {
      const items = (await r.json()).items || [];
      const latest = items.find((h) => !h.sample);
      S.params.file_id = latest ? latest.file_id : "sample";
      save();
    }
  } catch {  }
  load();
}

document.addEventListener("DOMContentLoaded", () => {
  bind();
  show(location.hash.slice(1) || "icmal");
  openLatest();
});
