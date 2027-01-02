"use strict";
/* Turkic News Media Analytics: static page, no libraries. Python writes compact daily counts to data/*.js;
   filtering, shares, trends and search are computed here in the browser. map.js holds the country shapes. */
const TNMA = { d: {}, wait: {}, put(k, v) { this.d[k] = v; } };
function load(name) {                       // <script> instead of fetch(): also works from file://
  if (name in TNMA.d) return Promise.resolve(TNMA.d[name]);
  return TNMA.wait[name] ||= new Promise((ok, bad) => {
    const s = document.createElement("script");
    s.src = "data/" + name + ".js?v=" + (TNMA.d.meta ? encodeURIComponent(TNMA.d.meta.generated) : Date.now());
    s.onload = () => ok(TNMA.d[name]);
    s.onerror = () => { delete TNMA.wait[name]; bad(new Error("Could not load data/" + name + ".js. Check the connection and reload.")); };
    document.head.append(s);
  });
}
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = u => /^https?:\/\//i.test(u || "") ? u : "#";
const fmt = n => Math.round(n).toLocaleString("en");
const pct = (x, d = 0) => (100 * x).toFixed(d) + "%";
const share = x => x >= .1 ? pct(x) : x >= .001 || !x ? pct(x, 1) : "<0.1%";
const sum = a => a.reduce((x, y) => x + y, 0);
const plural = (n, w) => fmt(n) + " " + (n === 1 ? w : w.endsWith("y") ? w.slice(0, -1) + "ies" : w + "s");
const add = (m, k, n) => m.set(k, (m.get(k) || 0) + n);
const TOPIC = { culture: "Culture, media", conflict: "War, conflict", crime: "Crime, justice", disaster: "Accidents, disasters", economy: "Economy", education: "Educa\u00adtion", environment: "Environ\u00adment", health: "Health", human_interest: "Human interest", labour: "Work, pay", lifestyle: "Lifestyle", politics: "Politics", religion: "Religion", science_tech: "Science, tech", society: "Society", sport: "Sport", weather: "Weather" };
const TYPE = { people: "People", countries: "Countries", places: "Places", organisations: "Organisations", events: "Events", other: "Products, works, laws" };
/* The country a region belongs to, left out of the map unless asked for: every outlet writes most about home.
   Names are known by their Wikidata number, here and in the address. */
const HOME = { turkey: ["Q43"], azerbaijan: ["Q227"], kazakhstan: ["Q232"], uzbekistan: ["Q265"], karakalpakstan: ["Q265"], kyrgyzstan: ["Q813"], turkmenistan: ["Q874"], southern_azerbaijan: ["Q794"], uyghur: ["Q148"], gagauzia: ["Q217"], crimea: ["Q212", "Q159"] };
const TABS = ["overview", "stories", "names", "articles", "about"], BASE = 28;
let M, L, FIRST, homes, place;               // place: Wikidata number -> position in M.entities
const S = { tab: "overview", end: 0, days: 7, region: -1, topic: -2, story: null, country: -1, names: null,
  map: "covered", eur: innerWidth < 640, home: false, view: "orig", minReg: 2, sort: "size", q: "", ntype: "people", nq: "", aq: "", shown: 40,
  month: null, src: -1 };                    // month: the archive is open at "2024-03", or at "all"

/* ---------- headlines as published ("orig"), in the Common Turkic script ("cts") or in English ("en") ---------- */
const store = (k, v) => { try { return v === undefined ? localStorage.getItem(k) : localStorage.setItem(k, v); } catch { return null; } };
const VIEWS = ["orig", "cts", "en"], ready = {};
let english = null;                         // {articles, translated} if there are translations for this data
async function loadView(v) {                // headlines of stories; those of single articles come with their day
  if (v === "orig" || ready[v] || v === "en" && !english) return;
  try {
    const c = await load(v);
    if (c.generated !== M.generated) return;                                      // belongs to older data
    for (const s of TNMA.d.stories) s[v] = c.stories[s[0]];
    ready[v] = true;
  } catch { /* the note on the page says so */ }
}
const dayRows = d => rowsOf("articles-" + d, "-" + d);
async function rowsOf(file, name) {         // a day, or a month of the archive, with the headlines of the chosen view
  const rows = await load(file), v = S.view;
  if (ready[v] && !rows[v] && !(v === "en" && file.startsWith("archive"))) {        // the archive is not translated
    const c = await load(v + name).catch(() => null);
    if (c?.length === rows.length) { rows.forEach((a, i) => { if (c[i]) a[v] = c[i]; }); rows[v] = true; }
  }
  return rows;
}
const headline = (x, i) => ready[S.view] && x[S.view] || x[i];                    // i = position of the original
const changed = (x, i) => headline(x, i) !== x[i];
const original = (x, i) => changed(x, i) ? ` data-tip="${esc("Original: " + x[i])}"` : "";
/* text to search in: the original in any script, plus the English version if that is shown */
const searchable = (x, i) => { const k = "f" + S.view; return x[k] ??= fold(x[i] + (S.view === "en" && x.en ? " " + x.en : "")); };

const iso = i => { const d = new Date(M.day0 + "T00:00Z"); d.setUTCDate(d.getUTCDate() + i); return d.toISOString().slice(0, 10); };
const idx = d => Math.round((new Date(d + "T00:00Z") - new Date(M.day0 + "T00:00Z")) / 864e5);
const dfmt = (i, o) => new Date(iso(i) + "T00:00Z").toLocaleDateString("en-GB", { timeZone: "UTC", ...o });
const nice = i => dfmt(i, { day: "numeric", month: "short" });
const longDay = i => dfmt(i, { weekday: "long", day: "numeric", month: "long" });
function span(a, b, month = "short", year = false) {
  const y = year ? " " + iso(b).slice(0, 4) : "", m = i => dfmt(i, { month }), d = i => +iso(i).slice(8);
  if (a === b) return `${d(a)} ${m(a)}${y}`;
  return iso(a).slice(0, 7) === iso(b).slice(0, 7) ? `${d(a)}–${d(b)} ${m(b)}${y}` : `${d(a)} ${m(a)} – ${d(b)} ${m(b)}${y}`;
}
const topicName = t => t < 0 ? "Unclassified" : TOPIC[M.topics[t]] || M.topics[t];
const plainTopic = t => topicName(t).replaceAll("\u00ad", "");
const from = () => Math.max(0, S.end - S.days + 1);
const srcName = s => M.sources[s][1].replace(/ — .*$/, "");
const srcRegion = s => M.sources[s][2];
const narrow = () => innerWidth <= 640, stacked = () => innerWidth <= 1000;
const mainW = () => Math.min(1240, document.documentElement.clientWidth) - (narrow() ? 32 : 48);

/* ---------- the address holds the view, so it can be shared ---------- */
function readHash() {
  const [tab, q] = location.hash.slice(1).split("?"), p = new URLSearchParams(q || "");
  const int = (k, lo, hi, def) => { const v = p.has(k) ? +p.get(k) : NaN; return Number.isInteger(v) && v >= lo && v < hi ? v : def; };
  S.tab = TABS.includes(tab) ? tab : "overview";
  S.days = int("days", 1, L - FIRST + 2, 7);
  const e = /^\d{4}-\d\d-\d\d$/.test(p.get("end")) ? idx(p.get("end")) : L;
  S.end = e >= FIRST && e <= L ? e : L;
  S.region = int("region", 0, M.regions.length, -1);
  S.topic = int("topic", -1, M.topics.length, -2);
  S.country = place.get(p.get("country")) ?? -1;
  if (S.country >= 0 && !M.iso[S.country]) S.country = -1;
  S.month = S.tab === "articles" && /^(all|\d{4}-\d\d)$/.test(p.get("archive")) ? p.get("archive") : null;
  S.src = S.month ? M.sources.findIndex(s => s[0] === p.get("source")) : -1;
  if (S.src >= 0 && S.region >= 0 && srcRegion(S.src) !== S.region) S.src = -1;
  S.story = p.get("story");
  S.view = p.get("view") || (p.get("cts") === "1" ? "cts" : store("tnma-view"));
  if (!VIEWS.includes(S.view) || S.view === "en" && !english) S.view = "orig";
  S.names = !p.has("names") ? null : [...new Set(p.get("names").split("."))].map(q => place.get(q)).filter(n => n !== undefined).slice(0, 3);
}
function hash(tab = S.tab, over = {}) {
  const s = { ...S, ...over }, p = new URLSearchParams();
  if (s.days !== 7) p.set("days", s.days);
  if (s.end !== L) p.set("end", iso(s.end));
  if (s.region >= 0) p.set("region", s.region);
  if (s.topic > -2) p.set("topic", s.topic);
  if (tab === "overview" && s.country >= 0) p.set("country", M.entities[s.country][2]);
  if (tab === "names" && s.names?.length) p.set("names", s.names.map(n => M.entities[n][2]).join("."));
  if (tab === "articles" && s.month) { p.set("archive", s.month); if (s.src >= 0) p.set("source", M.sources[s.src][0]); }
  if (s.view !== (store("tnma-view") || "orig") || s.view !== "orig") p.set("view", s.view);
  if (s.story) p.set("story", s.story);
  return "#" + tab + (String(p) ? "?" + p : "");
}
const go = (tab, over) => { const h = hash(tab, over); if (h === location.hash) render(); else location.hash = h; };

/* ---------- tooltip ---------- */
const tip = $("#tip");
function showTip(x, y, text) {
  tip.textContent = text; tip.hidden = false;
  const r = tip.getBoundingClientRect();
  tip.style.left = Math.max(6, Math.min(innerWidth - r.width - 6, x + 14)) + "px";
  tip.style.top = (y + r.height + 24 > innerHeight ? y - r.height - 12 : y + 18) + "px";
}
addEventListener("pointermove", e => { const t = e.target.closest?.("[data-tip]"); if (t) showTip(e.clientX, e.clientY, t.dataset.tip); else tip.hidden = true; });
addEventListener("scroll", () => { tip.hidden = true; }, { passive: true });

/* ---------- counting: daily rows are [day, source, topic, n], entity rows [day, entity, region, n] ---------- */
function count(a, b, key, { region = S.region, topic = S.topic } = {}) {
  const out = new Map();
  for (const [d, s, t, n] of TNMA.d.daily) {
    if (d < a || d > b || (region >= 0 && srcRegion(s) !== region) || (topic > -2 && t !== topic)) continue;
    add(out, key(d, s, t), n);
  }
  return out;
}
const byRegion = (a, b) => count(a, b, (d, s) => srcRegion(s), { region: -1, topic: -2 });
/* Share of articles that mention a name, region by region and then averaged with fixed weights:
   otherwise a day with many Turkish articles would look like a trend. */
function mentions(a, b) {
  const tot = byRegion(a, b), m = new Map();
  for (const [d, e, r, n] of TNMA.d.entities) if (d >= a && d <= b) { if (!m.has(e)) m.set(e, new Map()); add(m.get(e), r, n); }
  return { tot, m, share(e, w, skip) { let s = 0, k = 0; for (const [r, x] of w) if (tot.get(r) && !skip?.(r, e)) { s += x * Math.min(1, (m.get(e)?.get(r) || 0) / tot.get(r)); k += x; } return k ? s / k : 0; } };
}
const atHome = (r, e) => homes[r].has(e);
/* One row per name: articles, share, and change in share against the four weeks before. */
function table(skip) {
  const a = from(), b = S.end, now = mentions(a, b), was = mentions(a - BASE, a - 1);
  const w = S.region >= 0 ? new Map([[S.region, 1]]) : now.tot;
  const w2 = new Map([...w].filter(([r]) => now.tot.get(r) >= 60 && was.tot.get(r) >= 300));
  return M.entities.map(([name, type], e) => {
    let n = 0; for (const [r, k] of now.m.get(e) || []) if (w.has(r) && !skip?.(r, e)) n += k;
    const cmp = [...w2.keys()].some(r => !skip?.(r, e));
    return { e, name, type, n, x: now.share(e, w, skip), d: cmp ? now.share(e, w2, skip) - was.share(e, w2, skip) : null };
  });
}
/* share per day, for lines */
function series(e, a, b, skip) {
  const w = S.region >= 0 ? new Map([[S.region, 1]]) : byRegion(a, b), tot = new Map(), hit = new Map();
  for (const [d, s, , n] of TNMA.d.daily) if (d >= a && d <= b) add(tot, d * 100 + srcRegion(s), n);
  for (const [d, x, r, n] of TNMA.d.entities) if (x === e && d >= a && d <= b) add(hit, d * 100 + r, n);
  return Array.from({ length: b - a + 1 }, (_, k) => { let s = 0, q = 0; for (const [r, x] of w) { const t = tot.get((a + k) * 100 + r); if (t && !skip?.(r, e)) { s += x * Math.min(1, (hit.get((a + k) * 100 + r) || 0) / t); q += x; } } return q ? s / q : 0; });
}
function delta(d) {
  if (d === null || d === undefined) return `<span class="muted" data-tip="Too few earlier articles to compare with">n/a</span>`;
  const v = Math.abs(100 * d), up = d > 0;
  return v < .05 ? `<span class="muted">0.0</span>` : `<span class="${up ? "up" : "down"}">${up ? "▲" : "▼"} ${v.toFixed(1)}</span>`;
}
const row = (o) => `<li><button type="button" class="rb${o.on ? " on" : ""}" ${o.attr}${o.on !== undefined ? ` aria-pressed="${!!o.on}"` : ""} data-tip="${esc(o.tip)}"><span>${esc(o.name)}</span><span class="v">${o.v}</span>${o.d !== undefined ? `<span class="d">${o.d}</span>` : "<span></span>"}<u><i style="width:${(100 * o.w).toFixed(1)}%"></i></u></button></li>`;

/* ---------- charts ---------- */
function niceMax(v) { const p = 10 ** Math.floor(Math.log10(v)); return [1, 1.2, 1.6, 2, 3, 4, 5, 6, 8, 10].map(k => k * p).find(x => x >= v * .999); }
function strip(W, H) {                      // articles per day, doubles as the date picker
  const n = L - FIRST + 1, day = count(FIRST, L, d => d), max = Math.max(1, ...day.values()), w = W / n, B = 20, a = from();
  let g = "";
  for (let k = 0; k < n; k++) {
    const i = FIRST + k, v = day.get(i) || 0, h = v ? Math.max(2, (H - B - 4) * v / max) : 0, on = i >= a && i <= S.end;
    g += `<rect class="c${on ? " on" : ""}" x="${(k * w + 1).toFixed(1)}" y="${(H - B - h).toFixed(1)}" width="${Math.max(1, w - 2).toFixed(1)}" height="${h.toFixed(1)}"/>`;
    if (+iso(i).slice(8) === 1 || k === 0 && +iso(i).slice(8) < 22) g += `<text x="${(k * w + 1).toFixed(1)}" y="${H - 5}">${dfmt(i, { month: "long" })}</text>`;
    g += `<rect x="${(k * w).toFixed(1)}" y="0" width="${w.toFixed(2)}" height="${H}" fill="transparent" data-tip="${esc(longDay(i))}\n${plural(v, "article")}${i === L ? "\nStill being collected" : ""}"/>`;
  }
  return `<svg class="strip" id="strip" viewBox="0 0 ${W} ${H}" role="img" aria-label="Articles per day since ${nice(FIRST)}"><line class="grid" x1="0" x2="${W}" y1="${H - B}" y2="${H - B}"/>${g}</svg>`;
}
function lines(ser, i0, W, H = 230) {
  const n = ser[0].v.length, T = 10, B = 24, L0 = 44, mx = Math.max(.001, ...ser.flatMap(s => s.v)), max = niceMax(mx * 100) / 100;
  const x = k => L0 + (W - L0 - 8) * (n < 2 ? .5 : k / (n - 1)), y = v => T + (H - T - B) * (1 - v / max), every = Math.ceil(n / Math.max(2, Math.floor(W / 90)));
  let g = "";
  for (const f of [0, .5, 1]) g += `<line class="grid" x1="${L0}" x2="${W}" y1="${y(max * f)}" y2="${y(max * f)}"/><text x="${L0 - 8}" y="${y(max * f) + 4}" text-anchor="end">${f ? pct(max * f, Number.isInteger(+(max * f * 100).toFixed(6)) ? 0 : 1) : "0"}</text>`;
  const a = from(); if (S.days < n) g += `<rect x="${x(Math.max(0, a - i0))}" y="${T}" width="${Math.max(3, x(S.end - i0) - x(Math.max(0, a - i0)))}" height="${H - T - B}" fill="var(--soft)"/>`;
  if (ser.length === 1) g += `<path fill="var(--s1)" fill-opacity=".1" d="M${x(0)},${y(0)}${ser[0].v.map((v, k) => `L${x(k).toFixed(1)},${y(v).toFixed(1)}`).join("")}L${x(n - 1)},${y(0)}Z"/>`;
  ser.forEach((s, j) => {
    g += `<polyline fill="none" stroke="var(--s${j + 1})" stroke-width="2" stroke-linejoin="round" points="${s.v.map((v, k) => x(k).toFixed(1) + "," + y(v).toFixed(1)).join(" ")}"/><circle cx="${x(n - 1)}" cy="${y(s.v[n - 1])}" r="4" fill="var(--s${j + 1})" stroke="var(--page)" stroke-width="2"/>`;
  });
  for (let k = 0; k < n; k++) {
    if (k % every === 0 && x(k) < W - 24) g += `<text x="${x(k)}" y="${H - 6}" text-anchor="middle">${nice(i0 + k)}</text>`;
    const w = (W - L0) / n;
    g += `<rect x="${(x(k) - w / 2).toFixed(1)}" y="${T}" width="${w.toFixed(1)}" height="${H - T - B}" fill="transparent" data-tip="${esc(nice(i0 + k) + "\n" + ser.map(s => s.name + ": " + pct(s.v[k], 1)).join("\n"))}"/>`;
  }
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Share of articles per day for ${esc(ser.map(s => s.name).join(", "))}">${g}</svg>`;
}

/* ---------- world map ---------- */
const EUR = [368, 40, 420, 206], BIN = [.002, .005, .01, .03], bin = x => { let k = 0; while (k < BIN.length && x >= BIN[k]) k++; return k; };
function mapSvg(W, rows) {
  const vb = S.eur ? EUR : [8, 26, 984, 456], k = vb[2] / W, H = W * vb[3] / vb[2];
  const by = new Map(rows.map(r => [M.iso[r.e], r])), inside = (x, y) => x > vb[0] + 8 * k && x < vb[0] + vb[2] - 8 * k && y > vb[1] + 12 * k && y < vb[1] + vb[3] - 6 * k;
  const boxes = [], discs = [], label = (x, y, t, dy = 4, own = null) => {
    const w = t.length * 6.9 * k, h = 15 * k; let X = Math.max(vb[0] + w / 2 + 3 * k, Math.min(vb[0] + vb[2] - w / 2 - 3 * k, x)), b = [X - w / 2, y + dy * k - 11 * k, X + w / 2, y + dy * k + 4 * k];
    if (!inside(x, y) || boxes.some(o => b[0] < o[2] && b[2] > o[0] && b[1] < o[3] && b[3] > o[1]) || discs.some(o => o !== own && b[0] < o[0] + o[2] && b[2] > o[0] - o[2] && b[1] < o[1] + o[2] && b[3] > o[1] - o[2])) return "";
    boxes.push(b); return `<text x="${X.toFixed(1)}" y="${(y + dy * k).toFixed(1)}" text-anchor="middle" style="font-size:${(12.5 * k).toFixed(2)}px;stroke-width:${(3 * k).toFixed(2)}px">${esc(t)}</text>`;
  };
  let g = "", t = "", sel = "";
  const cov = S.map === "covered";
  for (const [id, name, d] of MAP.countries) {
    const r = by.get(id);
    if (!cov || !r) { g += `<path d="${d}"${cov ? ` data-tip="${esc(name)}\nNo figures"` : ""}/>`; continue; }
    const home = !S.home && S.region >= 0 && atHome(S.region, r.e), c = home ? "home" : r.x > 0 ? "b" + bin(r.x) : "";
    const p = `<path class="${c}${S.country === r.e ? " sel" : ""}" d="${d}" data-c="${r.e}" data-tip="${esc(r.name)}\n${home ? "Home country, left out" : r.n ? `${share(r.x)} of articles, ${fmt(r.n)} in all` : "No mentions"}"/>`;
    if (S.country === r.e) sel = p; else g += p;
  }
  if (cov) {
    const pos = new Map(MAP.countries.map(c => [c[0], c]));
    const top = rows.filter(r => r.x > 0).sort((x, y) => y.x - x.x).slice(0, narrow() ? 5 : S.eur ? 12 : 9);
    if (S.country >= 0) { const r = rows.find(r => r.e === S.country); if (r) top.unshift(r); }
    for (const r of new Set(top)) { const c = pos.get(M.iso[r.e]); if (c) t += label(c[3], c[4], r.name); }
  } else {
    const n = count(from(), S.end, (d, s) => srcRegion(s), { region: -1 }), mx = Math.max(1, ...n.values());
    const R = [...n].sort((x, y) => y[1] - x[1]);
    for (const [r, v] of R) {
      const [x, y] = MAP.regions[M.regionIds[r]] || []; if (!x) continue;
      const q = Math.max(4, (narrow() ? 24 : 34) * Math.sqrt(v / mx)) * k;
      g += `<circle class="${S.region === r ? "sel" : ""}" cx="${x}" cy="${y}" r="${q.toFixed(2)}" data-region="${r}" data-tip="${esc(M.regions[r])}\n${plural(v, "article")}"/>`;
      discs.push([x, y, q, M.regions[r].replace(" (Iran)", "")]);
    }
    for (const o of discs) {                // below, above, right or left, whichever is free
      const [x, y, q, l] = o, side = q + l.length * 3.45 * k + 4 * k;
      t += label(x, y + q, l, 13, o) || label(x, y - q, l, -6, o) || label(x + side, y, l, 4, o) || label(x - side, y, l, 4, o);
    }
  }
  return `<svg class="map" id="map" viewBox="${vb.join(" ")}" style="aspect-ratio:${W}/${Math.round(H)}" role="img" aria-label="${cov ? "World map of the countries named in the news" : "Map of the regions the news comes from"}. The list beside it holds the same figures."><defs><pattern id="hatch" width="${4 * k}" height="${4 * k}" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="${4 * k}" height="${4 * k}" fill="var(--none)"/><rect width="${k}" height="${4 * k}" fill="var(--ink2)"/></pattern></defs>${g}${sel}${t}</svg>`;
}
function mapSection() {
  const cov = S.map === "covered", skip = S.home ? null : atHome, rows = table(skip).filter(r => r.type === "countries");
  const W = Math.round(stacked() ? mainW() : mainW() - 348), who = S.region >= 0 ? M.regions[S.region] : null;
  const seg = (k, v, l) => `<button type="button" data-set="${k}" data-v="${v}" aria-pressed="${String(S[k]) === String(v)}">${l}</button>`;
  return `<section><div class="sh"><div><h2>${cov ? who ? `The world as seen from ${esc(who)}` : "The world as these media see it" : "Where the news comes from"}</h2>
    <p class="note">${cov ? `Share of articles that name each country${S.home ? "" : ", leaving out what each region writes about its own country"}. Select a country for details.${S.topic > -2 ? " The topic filter does not apply here." : ""}` : "Each circle is a region, sized by the number of articles. Select one to see only its media."}</p></div>
    <div class="seg" role="group" aria-label="What the map shows">${seg("map", "covered", "Countries in the news")}${seg("map", "sources", "Where it comes from")}</div></div>
    <div class="mapbox"><div>${mapSvg(W, rows)}<div class="key">${cov ? `<div class="ramp">${["<0.2%", "0.2–0.5", "0.5–1", "1–3", "3%+"].map((l, i) => `<span><i style="background:var(--q${i})"></i>${l}</span>`).join("")}</div>${who && !S.home ? `<span class="sw"><i class="hatch"></i>Home</span>` : ""}<label class="check"><input type="checkbox" id="m-home" ${S.home ? "checked" : ""}>Include home country</label>` : ""}
      <div class="seg" style="margin-left:auto" role="group" aria-label="Map area">${seg("eur", false, "World")}${seg("eur", true, "Eurasia")}</div></div></div>
    <div class="panel">${cov ? S.country >= 0 ? countryPanel(rows, skip) : countryList(rows) : regionList()}</div></div></section>`;
}
function countryList(rows) {
  const top = rows.filter(r => r.n > 0).sort((x, y) => y.x - x.x).slice(0, 8), mx = top[0]?.x || 1;
  return `<h3>Most covered countries</h3><p class="note">Share of articles, and change in points against the 4 weeks before.</p><ul class="rows">${top.map(r => row({ name: r.name, v: share(r.x), d: delta(r.d), w: r.x / mx, attr: `data-country="${r.e}"`, tip: `${r.name}: ${plural(r.n, "article")}` })).join("") || `<li class="empty">No country is named in this selection.</li>`}</ul>`;
}
function countryPanel(rows, skip) {
  const r = rows.find(x => x.e === S.country), b = S.end, a = Math.max(0, b - 29), W = stacked() ? mainW() : 312;
  const m = mentions(from(), b), R = [...m.m.get(r.e) || []].filter(([q]) => m.tot.get(q) >= 20 && (S.home || !atHome(q, r.e))).map(([q, n]) => [q, n / m.tot.get(q), n]).sort((x, y) => y[1] - x[1]).slice(0, 5), mx = R[0]?.[1] || 1;
  const home = S.region >= 0 && !S.home && atHome(S.region, r.e), st = storiesOf(r.e).slice(0, 3);
  return `<div class="pt"><h3>${esc(r.name)}</h3><button type="button" class="link" data-country="-1">All countries</button></div>
    ${home ? `<p class="note">This is the home country of the selected region. Tick “Include home country” to see it.</p>` : `<p class="note">In ${share(r.x)} of articles. ${r.d === null ? "" : `Change ${delta(r.d)} points.`}</p>
    <div style="margin-top:10px">${lines([{ name: r.name, v: series(r.e, a, b, skip) }], a, W, 130)}</div>`}
    ${R.length && S.region < 0 ? `<h4>Who writes about it most</h4><ul class="rows">${R.map(([q, v, n]) => row({ name: M.regions[q], v: share(v), w: v / mx, attr: `data-region="${q}"`, tip: `${plural(n, "article")} from ${M.regions[q]}` })).join("")}</ul>` : ""}
    ${st.length ? `<h4>Stories</h4><ul class="st mini">${st.map(s => storyRow(s, true)).join("")}</ul>` : ""}
    <p style="margin-top:10px"><button type="button" class="link" data-name="${r.e}">Open ${esc(r.name)} in Names</button></p>`;
}
function regionList() {
  const n = count(from(), S.end, (d, s) => srcRegion(s), { region: -1 }), src = new Map();
  for (const k of count(from(), S.end, (d, s) => s, { region: -1 }).keys()) add(src, srcRegion(k), 1);
  const R = [...n].sort((x, y) => y[1] - x[1]), mx = R[0]?.[1] || 1;
  return `<h3>Regions</h3><p class="note">Articles collected, and active sources.</p><ul class="rows">${R.slice(0, 12).map(([r, v]) => row({ name: M.regions[r], v: fmt(v), d: `<span class="muted">${plural(src.get(r), "source")}</span>`, w: v / mx, on: S.region === r, attr: `data-region="${r}"`, tip: `${M.regions[r]}: ${plural(v, "article")} from ${plural(src.get(r), "source")}` })).join("")}</ul>`;
}

/* ---------- stories: [id,title,lang,first,last,articles,originals,sources,topic,[region,n,...],[entity...]] ---------- */
const reach = s => s[9].length / 2, spread = s => reach(s) * 4 + Math.log2(s[6]) * 2;      // wide reach first, then volume
const storyRegions = s => Array.from({ length: s[9].length / 2 }, (_, i) => [s[9][2 * i], s[9][2 * i + 1]]).sort((x, y) => y[1] - x[1]);
function pickStories(minReg, q = "") {
  const a = from(), f = fold(q).split(/\s+/).filter(Boolean);
  return TNMA.d.stories.filter(s => s[4] >= a && s[3] <= S.end && reach(s) >= minReg && (S.topic === -2 || s[8] === S.topic) &&
    (S.region < 0 || storyRegions(s).some(r => r[0] === S.region)) &&
    (!f.length || (t => f.every(w => t.includes(w)))(searchable(s, 1) + " " + (s.names ??= fold(s[10].map(e => M.entities[e][0]).join(" "))))));
}
const storiesOf = e => pickStories(1).filter(s => s[10].includes(e)).sort((x, y) => spread(y) - spread(x));
function regionText(s, max = 4) {
  const r = storyRegions(s), more = r.length - max;
  return r.slice(0, max).map(x => M.regions[x[0]]).join(", ") + (more > 0 ? ` and ${more} more` : "");
}
const storyRow = (s, mini) => `<li><button type="button" data-story="${esc(s[0])}"><h3 dir="auto"${original(s, 1)}>${esc(headline(s, 1))}</h3><span class="m">${span(s[3], s[4])}, ${mini ? plural(s[5], "article") + " in " + plural(reach(s), "region") : esc(regionText(s))}</span>${mini ? "" : `<span class="k"><b>${fmt(s[5])}</b>articles</span>`}</button></li>`;
function timeline(list, W) {                // x = first day, lane = topic, size = articles, shade = regions
  const days = Math.max(7, S.days), a = Math.max(0, S.end - days + 1), n = S.end - a + 1, nar = W < 620, L0 = nar ? 0 : 118, cw = (W - L0) / n;
  const top = list.slice().sort((x, y) => spread(y) - spread(x)).slice(0, nar ? 40 : 110), mx = Math.max(1, ...top.map(s => s[5]));
  const rad = s => Math.min(cw * .46, 4 + (nar ? 11 : 17) * Math.sqrt(s[5] / mx)), lanes = [...new Set(top.map(s => s[8]))].sort((x, y) => (x < 0) - (y < 0) || x - y);
  let y = 26, g = "", c = "";
  for (let k = 0; k <= n; k++) if (k < n) {
    if (k % Math.ceil(n / Math.floor((W - L0) / 62)) === 0) g += `<text class="day" x="${L0 + (k + .5) * cw}" y="14" text-anchor="middle" data-day="${a + k}" data-tip="Show only this day">${n <= 8 && !nar ? dfmt(a + k, { weekday: "short", day: "numeric", month: "short" }) : nice(a + k)}</text>`;
  }
  let shown = 0; const tails = [];
  for (const t of lanes) {
    if (nar) y += 18;
    const put = [], lane = top.filter(s => s[8] === t).sort((x, z) => z[5] - x[5]); let hmax = nar ? 15 : 19;
    for (const s of lane) {
      const r = rad(s), x0 = L0 + (Math.max(s[3], a) - a + .5) * cw, lim = Math.max(0, cw / 2 - r - 1); let ok = null;
      for (let dy = 0; dy <= 44 && !ok; dy += 3) for (const sy of dy ? [1, -1] : [1]) { for (let dx = 0; dx <= lim && !ok; dx += 4) for (const sx of dx ? [1, -1] : [1]) { const X = x0 + sx * dx, Y = sy * dy; if (put.every(p => Math.hypot(p.X - X, p.Y - Y) >= p.r + r + 1)) { ok = { X, Y, r, s }; break; } } if (ok) break; }
      if (ok) { put.push(ok); hmax = Math.max(hmax, Math.abs(ok.Y) + r + 5); shown++; }
    }
    const mid = y + hmax;
    g += nar ? `<text x="0" y="${y - 4}" style="fill:var(--ink)">${esc(plainTopic(t))}</text>` : `<text x="0" y="${mid + 4}" style="font-size:13px;fill:var(--ink)">${esc(plainTopic(t))}</text>`;
    g += `<line class="grid" x1="0" x2="${W}" y1="${y + 2 * hmax}" y2="${y + 2 * hmax}"/>`;
    for (const { X, Y, r, s } of put) {
      const q = reach(s), col = `var(--q${q < 2 ? 1 : q < 4 ? 2 : q < 6 ? 3 : 4})`, x2 = L0 + (Math.min(s[4], S.end) - a + .5) * cw;
      if (x2 > X + r) tails.push([s[0], `<line class="tail" x1="${X.toFixed(1)}" x2="${x2.toFixed(1)}" y1="${(mid + Y).toFixed(1)}" y2="${(mid + Y).toFixed(1)}"/>`]);
      const tl = tails.at(-1)?.[0] === s[0] ? tails.at(-1)[1] : "";
      c += `<g>${tl}<circle cx="${X.toFixed(1)}" cy="${(mid + Y).toFixed(1)}" r="${r.toFixed(1)}" fill="${col}" data-story="${esc(s[0])}" data-tip="${esc(headline(s, 1))}\n${span(s[3], s[4])}, ${plural(s[5], "article")} in ${plural(q, "region")}"/></g>`;
    }
    y += 2 * hmax;
  }
  if (!shown) return "";
  return `<svg class="tl" viewBox="0 0 ${W} ${y + 2}" role="img" aria-label="Timeline of ${shown} stories. The list below holds the same stories.">${g}${c}</svg>
    <div class="key"><div class="ramp">${["1 region", "2–3", "4–5", "6+"].map((l, i) => `<span><i style="background:var(--q${i + 1})"></i>${l}</span>`).join("")}</div><span>Larger circles have more articles. Each sits on the day of its first article. Point at one to see how long the story ran.</span></div>`;
}

/* ---------- story drawer ---------- */
let back = null, drawn = null;
async function drawer() {
  const box = $("#drawer"), s = S.story && TNMA.d.stories.find(x => x[0] === S.story);
  if (!s) {
    if (!box.hidden) { box.hidden = $("#veil").hidden = true; document.body.style.overflow = ""; drawn = null; const b = back && [...document.querySelectorAll("main [data-story]")].find(x => x.dataset.story === back && x.tagName === "BUTTON"); b?.focus({ preventScroll: true }); }
    return;
  }
  if (drawn === s[0]) return; drawn = back = s[0];
  const near = s[5] - s[6];
  box.innerHTML = `<button type="button" class="close" data-close>Close</button><h2 dir="auto">${esc(headline(s, 1))}</h2>${changed(s, 1) ? `<p class="orig" dir="auto">${esc(s[1])}</p>` : ""}
    <p class="muted">${span(s[3], s[4], "long")}. ${plural(s[5], "article")} from ${plural(s[7], "source")} in ${plural(reach(s), "region")}${near ? `, ${near} of them near-copies` : ""}. ${s[8] >= 0 ? "Topic: " + esc(plainTopic(s[8])) + ". " : ""}Headline in ${esc(M.langs[s[2]] || s[2])}.</p>
    ${s[10].length ? `<div class="drawer"><h4>Names in this story</h4></div><div class="tags">${s[10].map(e => `<button type="button" class="link" data-name="${e}">${esc(M.entities[e][0])}</button>`).join("")}</div>` : ""}<div id="d-body"><p class="empty">Loading articles…</p></div>`;
  box.hidden = $("#veil").hidden = false; box.scrollTop = 0; document.body.style.overflow = "hidden"; box.focus({ preventScroll: true });
  let out;
  try {
    const days = []; for (let i = s[3]; i <= s[4]; i++) if (M.articleDays.includes(iso(i))) days.push(i);
    const rows = (await Promise.all(days.map(d => dayRows(iso(d))))).flatMap((r, k) => r.filter(a => a[5] === s[0]).map(a => [days[k], a]));
    if (drawn !== s[0]) return;
    const by = new Map(); for (const x of rows) { const r = srcRegion(x[1][3]); by.has(r) ? by.get(r).push(x) : by.set(r, [x]); }
    const G = [...by].sort((x, y) => y[1].length - x[1].length);
    out = matrix(G, s[3], s[4]) + G.map(([r, xs]) => `<div class="day"><h3>${esc(M.regions[r])}</h3>${xs.map(([d, a]) => article(d, a, true)).join("")}</div>`).join("");
  } catch (e) { out = `<p class="empty">${esc(e.message)}</p>`; }
  $("#d-body").innerHTML = out;
}
function matrix(G, a, b) {                  // which region reported on which day
  if (G.length < 2 && a === b) return "";
  const W = Math.min(556, innerWidth - 32), L0 = Math.min(170, W * .4), n = b - a + 1, cw = Math.min(70, (W - L0) / n), h = 26, mx = Math.max(...G.flatMap(([, x]) => { const c = new Map(); x.forEach(([d]) => add(c, d, 1)); return [...c.values()]; }));
  let g = "", every = Math.ceil(n / Math.max(1, Math.floor((W - L0) / 52)));
  for (let k = 0; k < n; k += every) g += `<text x="${L0 + (k + .5) * cw}" y="12" text-anchor="middle">${nice(a + k)}</text>`;
  G.forEach(([r, x], j) => {
    const c = new Map(), y = 34 + j * h; x.forEach(([d]) => add(c, d, 1));
    g += `<text x="0" y="${y + 4}" style="font-size:13px;fill:var(--ink)">${esc(M.regions[r])}</text><line class="grid" x1="${L0}" x2="${L0 + n * cw}" y1="${y}" y2="${y}"/>`;
    for (const [d, v] of c) g += `<circle cx="${L0 + (d - a + .5) * cw}" cy="${y}" r="${Math.min(cw / 2, 3.5 + 7.5 * Math.sqrt(v / mx)).toFixed(1)}" fill="var(--s1)" data-tip="${esc(M.regions[r])}, ${nice(d)}\n${plural(v, "article")}"/>`;
  });
  return `<div class="drawer"><h4>Who reported it, and when</h4></div><svg width="${W}" viewBox="0 0 ${W} ${34 + G.length * h}" role="img" aria-label="Articles per region and day">${g}</svg>`;
}
function article(d, a, inDrawer) {
  const u = safeUrl(a[1]), ext = `target="_blank" rel="noopener noreferrer"`;
  return `<div class="ar"><span class="s">${esc(srcName(a[3]))}${inDrawer ? ", " + nice(d) : ""}${a[7] ? `<span data-tip="This page carries no publication date"> (collected)</span>` : ""}</span><a class="t" dir="auto" href="${esc(u)}" ${ext}${original(a, 0)}>${esc(headline(a, 0))}</a><span class="x">${a[6] ? `<span class="muted">Near-copy</span>` : ""}<a href="https://translate.google.com/translate?sl=auto&amp;tl=en&amp;u=${encodeURIComponent(u)}" ${ext}>Translate</a>${a[2] ? `<a href="https://web.archive.org/web/${a[2]}/${esc(u)}" ${ext}>Archived</a>` : ""}</span></div>`;
}

/* ---------- topics by region ---------- */
function heat() {
  const a = from(), b = S.end, tab = (x, y) => { const c = new Map(), t = new Map(); for (const [k, v] of count(x, y, (d, s, q) => srcRegion(s) + "," + q, { region: -1, topic: -2 })) { const [r, q] = k.split(",").map(Number); if (q >= 0) { c.set(k, v); add(t, r, v); } } return { c, t }; };
  const now = tab(a, b), was = tab(a - BASE, a - 1), R = [...now.t].filter(([, v]) => v >= 20).sort((x, y) => y[1] - x[1]), N = sum([...now.t.values()]);
  if (!N) return `<section><h2>Topics by region</h2><p class="empty">No classified articles on these days. Choose a longer period.</p></section>`;
  const all = M.topics.map((_, t) => sum([...now.t.keys()].map(r => now.c.get(r + "," + t) || 0)) / N), T = M.topics.map((_, t) => t).sort((x, y) => all[y] - all[x]);
  const w = R.filter(([r]) => was.t.get(r) >= 100), W = sum(w.map(x => x[1])), ch = t => W ? sum(w.map(([r, v]) => v * ((now.c.get(r + "," + t) || 0) / v - (was.c.get(r + "," + t) || 0) / was.t.get(r)))) / W : null;
  const cell = (v, tp) => `<td class="${v < .03 ? "h0" : v < .1 ? "h1" : v < .2 ? "h2" : v < .35 ? "h3" : "h4"}" data-tip="${esc(tp)}">${v ? 100 * v < 1 ? "<1" : Math.round(100 * v) : "0"}</td>`;
  return `<section><div class="sh"><div><h2>Topics by region</h2><p class="note">Percent of each region's articles that have a topic. Select a topic or a region to filter everything by it.</p></div></div><div class="scroll"><table class="heat">
    <thead><tr><th scope="col"><span class="vh">Region</span></th>${T.map(t => `<th scope="col"><button type="button" class="t${S.topic === t ? " on" : ""}" data-topic="${t}">${esc(topicName(t))}</button></th>`).join("")}</tr></thead>
    <tbody><tr class="all"><th scope="row">All regions</th>${T.map(t => cell(all[t], `All regions, ${plainTopic(t)}: ${pct(all[t], 1)} of ${fmt(N)} articles`)).join("")}</tr>
    <tr><th scope="row" class="muted">Change on the 4 weeks before</th>${T.map(t => `<td data-tip="Change in percentage points against the 4 weeks before">${delta(ch(t))}</td>`).join("")}</tr>
    ${R.map(([r, n]) => `<tr class="${S.region === r ? "on" : ""}"><th scope="row"><button type="button" data-region="${r}">${esc(M.regions[r])}</button></th>${T.map(t => { const v = now.c.get(r + "," + t) || 0; return cell(v / n, `${M.regions[r]}, ${plainTopic(t)}: ${fmt(v)} of ${fmt(n)} articles`); }).join("")}</tr>`).join("")}</tbody></table></div></section>`;
}

/* ---------- views ---------- */
const V = {
  overview() {
    const a = from(), src = count(a, S.end, (d, s) => s), n = sum([...src.values()]), reg = new Set([...src.keys()].map(srcRegion)).size;
    const shared = pickStories(2).sort((x, y) => spread(y) - spread(x)), W = Math.round(stacked() ? mainW() : (mainW() - 48) * .5555);
    const rise = table().filter(r => r.n >= 5 && r.d > .0005).sort((x, y) => y.d - x.d).slice(0, 8), mx = rise[0]?.d || 1;
    return `<section><div class="lead"><p class="read"><b>${plural(n, "article")}</b> from ${plural(src.size, "source")}${S.region >= 0 ? " in " + esc(M.regions[S.region]) : " in " + plural(reg, "region")}${S.topic > -2 ? ", " + esc(plainTopic(S.topic)).toLowerCase() + " only" : ""}. <b>${plural(shared.length, "story")}</b> ran in two or more regions.</p>
      <div>${strip(W, 96)}<p class="note">Articles collected per day. Click a day or drag across several to choose the period.</p></div></div></section>
    ${mapSection()}
    <section style="padding-block:36px"><div class="two"><section><h2>Stories shared across regions</h2><p class="note">The same event, reported in several countries and languages. Open one to compare the headlines.</p>
      <ul class="st wide">${shared.slice(0, 7).map(s => storyRow(s)).join("") || `<li class="empty">No shared stories in this selection. Choose a longer period or fewer filters.</li>`}</ul>${shared.length > 7 ? `<p style="margin-top:8px"><a href="${hash("stories")}">See all ${fmt(shared.length)} on the timeline</a></p>` : ""}</section>
    <section><h2>Names on the rise</h2><p class="note">Share of articles, and gain in points against the 4 weeks before.</p><ul class="rows" style="margin-top:10px">${rise.map(r => row({ name: r.name, v: share(r.x), d: delta(r.d), w: r.d / mx, attr: `data-name="${r.e}"`, tip: `${r.name}: ${plural(r.n, "article")}` })).join("") || `<li class="empty">Nothing rose clearly, or there are too few earlier articles to compare with.</li>`}</ul></section></div></section>
    ${heat()}`;
  },
  stories() {
    return `<section><div class="sh"><div><h2>Stories over time</h2><p class="note">Articles about the same event, grouped automatically. Select a circle to compare how each region reported it.</p></div></div>
      <div class="filters"><input id="s-q" type="search" placeholder="Search headlines and names" aria-label="Search headlines and names" value="${esc(S.q)}"><label><span class="vh">Reach</span><select id="s-min">${[1, 2, 3, 4, 6].map(n => `<option value="${n}" ${n === S.minReg ? "selected" : ""}>${n === 1 ? "Any number of regions" : n + " or more regions"}</option>`).join("")}</select></label></div>
      <div id="s-time"></div></section><section><div class="sh"><h2 id="s-count"></h2><label>Order <select id="s-sort"><option value="size">Widest coverage</option><option value="new" ${S.sort === "new" ? "selected" : ""}>Newest</option></select></label></div><div id="s-list"></div>
      <p class="note" style="margin-top:20px">Links between languages rely on shared names and numbers. About one in ten of them is wrong.</p></section>`;
  },
  names() {
    const all = table(), pick = all.filter(r => r.type === S.ntype).sort((x, y) => y.x - x.x);
    if (!S.names?.length) S.names = (pick.length ? pick : all.slice()).slice(0, 1).map(r => r.e);
    const sel = S.names, e = sel[0], me = all[e], b = S.end, len = Math.max(30, S.days), a = Math.max(0, b - len + 1), W = Math.round(stacked() ? mainW() : mainW() - 396);
    const m = mentions(from(), b), R = [...m.m.get(e) || []].filter(([r]) => m.tot.get(r) >= 20).map(([r, n]) => [r, n / m.tot.get(r), n]).sort((x, y) => y[1] - x[1]).slice(0, 8), mx = R[0]?.[1] || 1;
    const tot = new Map(); for (const [d, x, , n] of TNMA.d.entities) if (d > L - 30) add(tot, x, n);
    const P = TNMA.d.pairs.filter(p => p[0] === e || p[1] === e).map(p => [p[0] === e ? p[1] : p[0], p[2]]).map(([o, n]) => [o, n / (tot.get(e) || n), n / Math.sqrt((tot.get(e) || n) * (tot.get(o) || n))]).sort((x, y) => y[2] - x[2]).slice(0, 8), pm = Math.max(.001, ...P.map(p => p[1]));
    const st = storiesOf(e).slice(0, 5);
    return `<section><div class="names"><div><div class="filters" style="margin:0"><select id="n-type" aria-label="Type of name" style="width:100%">${Object.keys(TYPE).map(t => `<option value="${t}" ${t === S.ntype ? "selected" : ""}>${TYPE[t]}</option>`).join("")}</select><input id="n-q" type="search" placeholder="Find a name" aria-label="Find a name" value="${esc(S.nq)}"></div><ul class="rows list" id="n-list"></ul></div>
      <div><h2>${esc(me.name)}</h2><p class="note">${M.entities[e][3] ? esc(M.entities[e][3][0].toUpperCase() + M.entities[e][3].slice(1)) + ". " : ""}<a href="https://www.wikidata.org/wiki/${M.entities[e][2]}" target="_blank" rel="noopener noreferrer">Wikidata</a></p><p class="note">${me.n ? `Named in ${plural(me.n, "article")}, ${share(me.x)} of ${S.region >= 0 ? `those from ${esc(M.regions[S.region])}` : "all"}. ${me.d === null ? "" : `Change ${delta(me.d)} points against the 4 weeks before.`}` : "Not named in this period."}${S.topic > -2 ? " The topic filter applies only to the stories and articles below." : ""}</p>
      <div class="legend">${sel.length > 1 ? sel.map((x, j) => `<button type="button" data-toggle="${x}" aria-label="Remove ${esc(M.entities[x][0])}"><i style="background:var(--s${j + 1})"></i>${esc(M.entities[x][0])} ×</button>`).join("") : `<span class="muted">Share of articles per day. Use + in the list to compare up to three names.</span>`}</div>
      ${lines(sel.map(x => ({ name: M.entities[x][0], v: series(x, a, b) })), a, W)}
      <div class="sub"><div><h3>${S.region >= 0 ? "In every region" : "By region"}</h3><ul class="rows">${R.map(([r, v, n]) => row({ name: M.regions[r], v: share(v), w: v / mx, on: S.region === r, attr: `data-region="${r}"`, tip: `${plural(n, "article")} from ${M.regions[r]}` })).join("") || `<li class="empty">No mentions in this period.</li>`}</ul></div>
      <div><h3>Often named together</h3><ul class="rows">${P.map(([o, v]) => row({ name: M.entities[o][0], v: share(v), w: v / pm, attr: `data-name="${o}"`, tip: `In ${pct(v, 1)} of the articles that name ${me.name}, last 30 days` })).join("") || `<li class="empty">Too few articles in the last 30 days.</li>`}</ul></div></div>
      ${st.length ? `<h3 style="margin-top:36px">Stories that name ${esc(me.name)}</h3><ul class="st">${st.map(s => storyRow(s)).join("")}</ul>` : ""}<div id="n-arts"></div></div></div></section>`;
  },
  articles() {
    const old = !!S.month, sw = (m, on, l) => `<button type="button" data-month="${m}" aria-pressed="${on}">${l}</button>`;
    return `<section><div class="sh"><div><input id="a-q" class="big" type="search" aria-label="Search headlines" placeholder="Search headlines in any script" value="${esc(S.aq)}"><p class="note" style="margin-top:8px">Spelling and script do not matter: “Tokayev” also finds “Тоқаев”.</p></div>
      <div class="seg" role="group" aria-label="Which articles">${sw("", !old, "Recent")}${sw(old ? S.month : lastMonth(), old, "Archive")}</div></div>
      ${old ? archive() : strip(mainW(), 84)}<div id="a-list"></div></section>`;
  },
  about() {
    const q = M.quality, A = q.all, rows = Object.entries(q).filter(([k]) => k !== "all").sort((a, b) => b[1][1] / b[1][0] - a[1][1] / a[1][0]), t = M.totals;
    return `<section class="prose"><h2>What this is</h2><p>An automatic overview of ${M.sources.length} news sources in Turkic languages, with ${fmt(t.articles)} articles collected so far. Only headlines, links and computed results are shown. The articles stay with their publishers.</p>
    <h2>How it works</h2><p><b>Topics.</b> The 17 main topics of the news agencies’ standard <a href="https://iptc.org/standards/media-topics/" target="_blank" rel="noopener noreferrer">IPTC Media Topics</a>. A language model (mmBERT), trained on about 23,000 articles and sentences in 21 Turkic languages, reads the title and the opening lines and picks one. Most of the training labels were agreed on by several AI models, the others come from the sections of the sites. Below ${pct(M.minConfidence)} confidence an article stays unclassified, unless the rest of its story has a clear topic. <a href="https://github.com/turkic-nlp/media-analytics/releases/tag/${esc(M.topicModel)}" target="_blank" rel="noopener noreferrer">Download the model</a>.</p>
    <p><b>Stories.</b> Articles in one language are grouped by similar wording. Groups in different languages are joined when they probably report the same event: a multilingual language model (<a href="https://huggingface.co/setu4993/LaBSE" target="_blank" rel="noopener noreferrer">LaBSE</a>) compares the texts, and the people, places and organisations they share and the days between them count, too. In a test on 65 events about 96% of these links were right, and about three in four were found.</p>
    <p><b>Names and countries.</b> Another mmBERT model finds the names of people, places, organisations, events and works in the title and the first ${M.words} words of every article, and a linker looks up in <a href="https://www.wikidata.org/" target="_blank" rel="noopener noreferrer">Wikidata</a> whom or what they mean, in any script and with any ending. Both are part of <a href="https://github.com/turkic-nlp/turkicnlp" target="_blank" rel="noopener noreferrer">TurkicNLP</a>. In a test on 2,654 articles, labelled by AI models, 92% of the links were right and 83% of the entities were found. The page shows the ${fmt(M.entities.length)} most frequent names. Names without an entry in Wikidata are left out, because many of them are private persons. Shares are worked out region by region and then averaged, so a busy day in one country does not look like a trend.</p>
    <p><b>Common Turkic script (CTS).</b> The switch at the top shows every headline in one Latin alphabet of 34 letters. TurkicNLP converts the letters with rules for each language. It does not translate.</p>
    ${english ? `<p><b>English headlines.</b> Two open models translate them automatically: <a href="https://huggingface.co/facebook/nllb-200-distilled-1.3B" target="_blank" rel="noopener noreferrer">NLLB-200</a> (Meta, for non-commercial use, CC BY-NC 4.0) for eleven languages, <a href="https://huggingface.co/google/madlad400-3b-mt" target="_blank" rel="noopener noreferrer">MADLAD-400</a> (Google, Apache 2.0) for the others.${english.hidden?.length ? ` ${english.hidden.join(", ").replace(/, ([^,]*)$/, " and $1")} stay in the original, because the results were too unreliable.` : ""} ${fmt(english.translated)} of ${fmt(english.articles)} headlines have a translation. Translations that mention countries or numbers missing from the original are left out, but nobody has checked the rest. Expect mistakes, above all in names and in the smaller languages.</p>` : ""}
    <h2>Limits to keep in mind</h2><ul><li>Counts show what was collected, not everything that was published. Compare shares, not totals.</li><li>${fmt(t.crawlDate)} articles carry no publication date, so the day they were collected is used.</li><li>Being named says nothing about being praised or criticised. Tone is not measured.</li><li>About one link in twelve is wrong: a city is taken for the province of the same name, or a person for a namesake.</li><li>The map is simplified, and its borders do not express a position on any territory. Shapes come from Natural Earth.</li><li>“Translate” opens the article in Google Translate.</li></ul>
    ${A ? `<h2>How good are the topics?</h2><p>On ${fmt(A[0])} test articles the model had not seen, ${pct(A[1] / A[0])} of its first choices match the label. It is confident about ${pct(A[2] / A[0])} of them, and ${pct(A[3] / Math.max(1, A[2]))} of those match. Only confident answers are shown. The labels come from AI models and have not been checked by native speakers, and many articles fit more than one topic.</p>
    <div class="scroll"><table><thead><tr><th>Language</th><th class="n">Tested</th><th class="n">Match</th><th class="n">Shown</th><th class="n">Match when shown</th></tr></thead><tbody>${rows.map(([k, v]) => `<tr><td>${esc(k)}</td><td class="n">${v[0]}</td><td class="n">${pct(v[1] / v[0])}</td><td class="n">${pct(v[2] / v[0])}</td><td class="n">${v[2] ? v[3] + " of " + v[2] : "none shown"}</td></tr>`).join("")}</tbody></table></div>` : ""}</section>
    <section><h2>Sources</h2><div class="scroll" style="margin-top:12px"><table><thead><tr><th>Source</th><th>Region</th><th>Language</th><th class="n">Articles</th></tr></thead><tbody>${M.sources.map((s, i) => `<tr><td>${s[4] ? `<a href="${esc(safeUrl(s[4]))}" target="_blank" rel="noopener noreferrer">${esc(srcName(i))}</a>` : esc(srcName(i))}</td><td>${esc(M.regions[s[2]])}</td><td>${esc(s[3])}</td><td class="n"><a href="#articles?archive=all&amp;source=${esc(s[0])}" aria-label="All ${plural(s[5], "article")} from ${esc(srcName(i))}">${fmt(s[5])}</a></td></tr>`).join("")}</tbody></table></div></section>`;
  }
};

/* same idea as fold() in tnma/text.py, so a search works across scripts */
const F = {}; "а-a б-b в-v г-g д-d е-e ж-j з-z и-i й-y к-k л-l м-m н-n о-o п-p р-r с-s т-t у-u ф-f х-h ц-s ч-c ш-s щ-s ъ- ы-i ь- э-e ю-yu я-ya ё-yo ә-e ғ-g қ-k ң-n ө-o ұ-u ү-u һ-h і-i җ-j ҙ-z ҫ-s ҡ-k ҕ-g ҥ-n ӱ-u ӧ-o ӈ-n ӑ-a ӗ-e ӳ-u ҳ-h ў-o ҷ-j ј-j c-j ç-c ş-s ğ-g ı-i ö-o ü-u ə-e ä-e ý-y ň-n ñ-n ž-j q-k x-h w-v â-a î-i û-u á-a é-e í-i ó-o ú-u ń-n ǵ-g ا-a ە-e ب-b پ-p ت-t ج-j چ-c خ-h د-d ر-r ز-z ژ-j س-s ش-s غ-g ف-f ق-k ك-k ک-k گ-g ڭ-n ل-l م-m ن-n ھ-h ه-h و-o ۇ-u ۆ-o ۈ-u ۋ-v ې-e ى-i ي-y ی-i ئ- آ-a ʻ- ʼ- ‘- ’- '-".split(" ").forEach(p => F[p[0]] = p.slice(2));
const fold = s => s.replace(/İ/g, "i").toLowerCase().normalize("NFC").replace(/\u0307/g, "").replace(/sh/g, "ş").replace(/ch/g, "ç").replace(/./gu, c => c in F ? F[c] : c).replace(/yev/g, "ev");

function storyList() {
  const list = pickStories(S.minReg, S.q).sort(S.sort === "new" ? (x, y) => y[4] - x[4] || y[5] - x[5] : (x, y) => spread(y) - spread(x));
  $("#s-time").innerHTML = timeline(list, mainW());
  $("#s-count").textContent = plural(list.length, "story");
  $("#s-list").innerHTML = list.length ? `<ul class="st">${list.slice(0, S.shown).map(s => storyRow(s)).join("")}</ul>${list.length > S.shown ? `<button type="button" class="more" id="more">Show more</button>` : ""}` : `<p class="empty">No stories match. Try a longer period, fewer filters or fewer regions.</p>`;
}
function nameList() {
  const f = fold(S.nq).split(/\s+/).filter(Boolean), rows = table().filter(r => f.length ? f.every(w => fold(r.name).includes(w)) : r.type === S.ntype).sort((x, y) => y.x - x.x).slice(0, 60), mx = rows[0]?.x || 1;
  $("#n-list").innerHTML = rows.map(r => `<div class="pick">${row({ name: r.name, v: share(r.x), d: delta(r.d), w: r.x / mx, on: S.names.includes(r.e), attr: `data-name="${r.e}"`, tip: `${r.name}: ${plural(r.n, "article")}` }).replace(/^<li>|<\/li>$/g, "")}<button type="button" class="plus" data-toggle="${r.e}" aria-pressed="${S.names.includes(r.e)}" aria-label="Compare ${esc(r.name)}">${S.names.includes(r.e) ? "✓" : "+"}</button></div>`).map(x => `<li>${x}</li>`).join("") || `<li class="empty">No such name among the ${fmt(M.entities.length)} most frequent ones.</li>`;
}
/* ---------- archive: all articles ever collected, by month ---------- */
const MONTHS = Array.from({ length: 12 }, (_, i) => new Date(Date.UTC(2000, i)).toLocaleDateString("en-GB", { month: "short", timeZone: "UTC" }));
const monthName = m => m === "all" ? "All months" : new Date(m + "-01T00:00Z").toLocaleDateString("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });
const lastMonth = () => iso(FIRST - 1).slice(0, 7);                  // where the recent articles end
function perMonth(source = S.src) {         // articles of every month with the chosen region, topic and source
  const A = TNMA.d.archive, out = new Map();
  for (const [m, s, t, n] of A?.counts || [])
    if ((S.region < 0 || srcRegion(s) === S.region) && (S.topic === -2 || t === S.topic) && (source < 0 || s === source)) add(out, A.months[m], n);
  return out;
}
function archive() {
  if (!TNMA.d.archive) return `<p class="empty">The archive is not available. Run <code>./run.sh</code>, then reload this page.</p>`;
  const n = perMonth(), all = sum([...n.values()]), years = [...new Set(TNMA.d.archive.months.map(m => m.slice(0, 4)))];
  const src = M.sources.map((_, i) => i).filter(i => S.region < 0 || srcRegion(i) === S.region).sort((a, b) => srcName(a).localeCompare(srcName(b)));
  const shade = v => v < 20 ? "h0" : v < 200 ? "h1" : v < 2000 ? "h2" : v < 10000 ? "h3" : "h4";
  return `<div class="filters"><label>Source <select id="a-src"><option value="-1">All sources</option>${src.map(i => `<option value="${i}" ${i === S.src ? "selected" : ""}>${esc(srcName(i))}</option>`).join("")}</select></label>
      <button type="button" class="link" data-month="all" aria-pressed="${S.month === "all"}">All months together (${fmt(all)})</button></div>
    <p class="note">${plural(all, "article")} ${S.region >= 0 || S.topic > -2 || S.src >= 0 ? "with these filters" : "collected so far"}, by month. Articles without a publication date are in the month in which they were collected.</p>
    <div class="scroll"><table class="heat months"><thead><tr><th scope="col"><span class="vh">Year</span></th>${MONTHS.map(m => `<th scope="col">${m}</th>`).join("")}</tr></thead><tbody>
    ${years.map(y => `<tr><th scope="row">${y}</th>${MONTHS.map((l, i) => { const m = `${y}-${String(i + 1).padStart(2, "0")}`, v = n.get(m) || 0; return v ? `<td class="${shade(v)}"><button type="button" data-month="${m}" aria-pressed="${S.month === m}" aria-label="${monthName(m)}, ${plural(v, "article")}">${fmt(v)}</button></td>` : `<td></td>`; }).join("")}</tr>`).join("")}</tbody></table></div>`;
}
/* The days of a month, newest first: a file per day for the recent ones, one file for all days before them. */
async function* daysOf(month) {
  for (const d of M.articleDays.filter(d => d.startsWith(month)).reverse()) yield [d, await dayRows(d)];
  if (!TNMA.d.archive.files.includes(month)) return;
  const by = new Map(), rows = await rowsOf("archive-" + month, "-archive-" + month);
  for (const a of rows) by.has(a[8]) ? by.get(a[8]).push(a) : by.set(a[8], [a]);
  for (const [k, r] of [...by].sort((x, y) => y[0] - x[0])) yield [`${month}-${String(k).padStart(2, "0")}`, r];
}
async function archiveList() {
  const my = ++run, box = $("#a-list"), f = fold(S.aq).split(/\s+/).filter(Boolean), n = perMonth(), all = S.month === "all";
  if (!TNMA.d.archive) return;
  const months = (all ? TNMA.d.archive.months : [S.month]).filter(m => n.get(m)), total = sum(months.map(m => n.get(m))), out = [];
  let found = 0, failed = 0, done = 0, said = 0;
  const title = () => `<h2 style="margin-top:32px">${monthName(S.month)}</h2>`;
  box.innerHTML = title() + `<p class="empty">Loading…</p>`;
  for (const m of months) {
    if (!f.length && out.length >= S.shown) break;                    // the numbers are known, so the rest need not be loaded
    try {
      for await (const [d, rows] of daysOf(m)) {
        if (my !== run || !box.isConnected) return;
        const seen = new Map(), hits = [];
        for (const a of rows) {
          if ((S.region >= 0 && srcRegion(a[3]) !== S.region) || (S.topic > -2 && a[4] !== S.topic) || (S.src >= 0 && a[3] !== S.src)) continue;
          if (f.length) { const t = searchable(a, 0); if (!f.every(w => t.includes(w))) continue; }
          found++; add(seen, a[3], 1); hits.push([seen.get(a[3]), a]);
        }
        for (const h of hits.sort((x, y) => x[0] - y[0]).slice(0, S.shown - out.length)) out.push([d, h[1], hits.length]);
        if (!f.length && out.length >= S.shown) break;
      }
    } catch { failed++; }
    if (my !== run || !box.isConnected) return;
    done++;
    if (all && f.length && Date.now() - said > 150) { said = Date.now(); box.innerHTML = title() + `<p class="muted">Searched ${done} of ${months.length} months, ${plural(found, "article")} found so far…</p>`; await new Promise(requestAnimationFrame); }
  }
  const hits = f.length ? found : total; let last = null, h = title();
  h += `<p class="muted">${plural(hits, "article")}${f.length ? ` of ${fmt(total)}` : ""}, newest first${failed ? `. ${plural(failed, "month")} could not be loaded` : ""}${S.view === "en" ? ". Older headlines have no English version" : ""}</p>`;
  for (const [d, a, k] of out) { if (d !== last) { h += `${last ? "</div>" : ""}<div class="day"><h3>${dfmt(idx(d), { weekday: "long", day: "numeric", month: "long", year: "numeric" })} <span class="muted" style="font-weight:400">${fmt(k)}</span></h3>`; last = d; } h += article(idx(d), a); }
  box.innerHTML = (out.length ? h + "</div>" : title() + `<p class="empty">No headlines match.${f.length && !all ? ` <button type="button" class="link" data-month="all">Search all months</button>` : ""}</p>`)
    + (hits > out.length && out.length ? `<button type="button" class="more" id="more">Show more</button>` : "");
}
/* Articles that name the selected person or place, newest first. Only days on which there are some are loaded. */
async function nameArticles() {
  const my = ++run, box = $("#n-arts"), e = S.names[0], q = +M.entities[e][2].slice(1), per = new Map(), out = [], most = S.shown - 20;
  for (const [d, x, r, n] of TNMA.d.entities) if (x === e && d >= Math.max(FIRST, from()) && d <= S.end && (S.region < 0 || r === S.region)) add(per, d, n);
  const all = S.topic === -2, title = `<h3 style="margin-top:36px">Articles that name ${esc(M.entities[e][0])}</h3>`; let n = all ? sum([...per.values()]) : 0, failed = false;
  if (!per.size) return;
  box.innerHTML = title + `<p class="empty">Loading…</p>`;
  for (const d of [...per.keys()].sort((x, y) => y - x)) {
    if (all && out.length >= most) break;
    let rows; try { rows = await dayRows(iso(d)); } catch { failed = true; continue; }
    if (my !== run || !box.isConnected) return;
    const hits = rows.filter(a => a[8]?.includes(q) && (S.region < 0 || srcRegion(a[3]) === S.region) && (all || a[4] === S.topic));
    if (!all) n += hits.length;
    for (const a of hits.slice(0, Math.max(0, most - out.length))) out.push([d, a]);
  }
  let last = null, h = title + `<p class="muted">${plural(n, "article")}, newest first</p>`;
  for (const [d, a] of out) { if (d !== last) { h += `${last !== null ? "</div>" : ""}<div class="day"><h3>${longDay(d)}</h3>`; last = d; } h += article(d, a); }
  box.innerHTML = out.length ? h + "</div>" + (n > out.length ? `<button type="button" class="more" id="more">Show more</button>` : "")
    : title + `<p class="empty">${failed || all ? "The articles could not be loaded. Reload the page to try again." : "None with this topic."}</p>`;
}
let run = 0;
async function articleList() {
  if (S.month) return archiveList();
  const my = ++run, box = $("#a-list"), f = fold(S.aq).split(/\s+/).filter(Boolean), out = []; let n = 0, failed = 0;
  const days = M.articleDays.filter(d => idx(d) >= from() && idx(d) <= S.end).reverse(), per = new Map();
  if (!box.innerHTML) box.innerHTML = `<p class="empty">Searching…</p>`;
  for (const d of days) {                    // newest first, one day file at a time
    let rows; try { rows = await dayRows(d); } catch { failed++; continue; }
    if (my !== run || !box.isConnected) return;
    const seen = new Map(), hits = [];
    for (const a of rows) {
      if ((S.region >= 0 && srcRegion(a[3]) !== S.region) || (S.topic > -2 && a[4] !== S.topic)) continue;
      if (f.length) { const t = searchable(a, 0); if (!f.every(w => t.includes(w))) continue; }
      n++; add(per, d, 1); add(seen, a[3], 1); hits.push([seen.get(a[3]), a]);
    }
    // one headline per source in turn, so no outlet fills the page
    if (out.length < S.shown) for (const h of hits.sort((x, y) => x[0] - y[0]).slice(0, S.shown - out.length)) out.push([d, h[1]]);
  }
  let last = null, h = `<p class="muted" style="margin-top:16px">${plural(n, "article")}, newest first${failed ? `. ${plural(failed, "day")} could not be loaded` : ""}</p>`;
  for (const [d, a] of out) { if (d !== last) { h += `${last ? "</div>" : ""}<div class="day"><h3>${longDay(idx(d))} <span class="muted" style="font-weight:400">${fmt(per.get(d))}</span></h3>`; last = d; } h += article(idx(d), a); }
  box.innerHTML = n ? h + "</div>" + (n > out.length ? `<button type="button" class="more" id="more">Show more</button>` : "") : `<p class="empty">No headlines match. Try fewer words or a longer period.</p>`;
}
let shownKey = null;
function render() {
  document.querySelectorAll("#tabs a").forEach(a => { const t = a.getAttribute("href").slice(1).split("?")[0]; a.href = hash(t, { story: null, names: null }); t === S.tab ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"); });
  $("#f-region").value = S.region; $("#f-topic").value = S.topic; $("#controls").hidden = S.tab === "about";
  $("#range").textContent = span(from(), S.end, "short", !narrow()); $("#prev").disabled = from() <= FIRST; $("#next").disabled = S.end >= L;
  document.querySelectorAll("#len button").forEach(b => b.setAttribute("aria-pressed", +b.dataset.len === S.days));
  $(".dates").hidden = $("#len").hidden = !!S.month;
  $("#f-clear").hidden = S.month ? S.region < 0 && S.topic === -2 && S.src < 0 && !S.aq : S.days === 7 && S.end === L && S.region < 0 && S.topic === -2 && S.country < 0;
  const el = document.activeElement, main = $("#main"), at = main.contains(el) && el !== main ? el.id ? "#" + CSS.escape(el.id) : Object.entries(el.dataset).filter(([k]) => k !== "tip").map(([k, v]) => `[data-${k}="${CSS.escape(v)}"]`).join("") : null;
  const sc = $("#n-list")?.scrollTop;
  main.innerHTML = V[S.tab]();
  if (S.tab === "stories") storyList();
  if (S.tab === "names") { nameList(); nameArticles(); if (sc) $("#n-list").scrollTop = sc; }
  if (S.tab === "articles") articleList();
  if (at) main.querySelector(at)?.focus({ preventScroll: true });
  tip.hidden = true;
}
async function onHash() {
  const tab = S.tab, was = S.view; readHash();
  if (tab !== S.tab) { S.nq = ""; S.ntype = S.names?.length ? M.entities[S.names[0]][1] : "people"; }       // Names starts afresh
  await loadView(S.view);
  if (S.month) await load("archive").catch(() => null);
  if (was !== S.view) drawn = null;
  const note = $("#cts-note"); note.hidden = S.view === "orig" || S.tab === "about";
  const link = (u, t) => `<a href="${u}" target="_blank" rel="noopener noreferrer">${t}</a>`, point = `<span class="wide"> Point at one to see the original.</span>`;
  note.innerHTML = !ready[S.view] ? "This version is not available right now, so headlines are shown as published."
    : S.view === "cts" ? `Headlines are in the Common Turkic script, converted automatically with ${link("https://github.com/turkic-nlp/turkicnlp", "TurkicNLP")}.${point}`
    : `Headlines are translated by machine and can be wrong. ${english.translated < english.articles * .995 ? `${pct(Math.min(.99, english.translated / english.articles))} are translated so far, the others are shown as published. ` : ""}${point}`;
  document.querySelectorAll("[data-view]").forEach(b => b.setAttribute("aria-pressed", b.dataset.view === S.view));
  const key = hash(S.tab, { story: null });
  if (key !== shownKey) { shownKey = key; S.shown = 40; render(); if (tab !== S.tab) scrollTo(0, 0); }
  drawer();
}

/* ---------- events ---------- */
const setRange = (a, b) => go(S.tab, { days: b - a + 1, end: b, story: null });
document.addEventListener("click", e => {
  if (e.target.id === "veil") return go(S.tab, { story: null });
  const t = e.target.closest("[data-close],[data-story],[data-name],[data-toggle],[data-country],[data-c],[data-region],[data-topic],[data-set],[data-len],[data-day],[data-month],[data-view],button"); if (!t) return;
  const D = t.dataset;
  if (D.view) { store("tnma-view", D.view); go(S.tab, { view: D.view }); }
  else if ("close" in D) go(S.tab, { story: null });
  else if (D.story) go(S.tab, { story: D.story });
  else if (D.name) { S.ntype = M.entities[+D.name][1]; S.nq = ""; go("names", { names: [+D.name], story: null }); }
  else if (D.toggle) { const k = +D.toggle, has = S.names.includes(k); go("names", { names: has ? S.names.length > 1 ? S.names.filter(x => x !== k) : S.names : [...S.names.slice(0, 2), k] }); }
  else if (D.country || D.c) { const c = +(D.country ?? D.c); go("overview", { country: c === S.country ? -1 : c }); }
  else if (D.region) go(S.tab, { region: +D.region === S.region ? -1 : +D.region });
  else if (D.topic) go(S.tab, { topic: +D.topic === S.topic ? -2 : +D.topic });
  else if (D.set) { S[D.set] = D.set === "eur" ? D.v === "true" : D.v; if (D.set === "map") S.eur = D.v === "sources" || narrow(); render(); }
  else if ("month" in D) go("articles", { month: D.month || null, src: D.month ? S.src : -1 });
  else if (D.len) { const n = +D.len; go(S.tab, { days: n, end: Math.max(S.end, FIRST + n - 1) }); }
  else if (D.day) setRange(+D.day, +D.day);
  else if (t.id === "prev") go(S.tab, { end: Math.max(FIRST + S.days - 1, S.end - S.days) });
  else if (t.id === "next") go(S.tab, { end: Math.min(L, S.end + S.days) });
  else if (t.id === "more") { S.shown += 40; S.tab === "stories" ? storyList() : S.tab === "names" ? nameArticles() : articleList(); }
  else if (t.id === "f-clear") { S.q = S.aq = S.nq = ""; go(S.tab, { days: 7, end: L, region: -1, topic: -2, country: -1, story: null, src: -1 }); }
  else if (t.id === "theme") { const n = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; setTheme(n); store("tnma-theme", n); }
});
let drag = null;                            // date strip: click a day or drag across several
const dayAt = (s, x) => { const r = s.getBoundingClientRect(), n = L - FIRST + 1; return FIRST + Math.max(0, Math.min(n - 1, Math.floor((x - r.left) / r.width * n))); };
document.addEventListener("pointerdown", e => { const s = e.target.closest?.("#strip"); if (s && e.button === 0) { const d = dayAt(s, e.clientX); drag = { s, a: d, b: d }; paint(); } });
document.addEventListener("pointermove", e => { if (drag) { drag.b = dayAt(drag.s, e.clientX); paint(); } });
document.addEventListener("pointerup", () => { if (drag) { const { a, b } = drag; drag = null; setRange(Math.min(a, b), Math.max(a, b)); } });
document.addEventListener("pointercancel", () => { if (drag) { drag = null; render(); } });
function paint() { const a = Math.min(drag.a, drag.b), b = Math.max(drag.a, drag.b); drag.s.querySelectorAll(".c").forEach((c, k) => c.classList.toggle("on", FIRST + k >= a && FIRST + k <= b)); $("#range").textContent = span(a, b, "short", !narrow()); }
document.addEventListener("keydown", e => {
  if (!S.story) return;
  if (e.key === "Escape") go(S.tab, { story: null });
  if (e.key === "Tab") {                    // keep the focus inside the open story
    const f = [...$("#drawer").querySelectorAll("a[href],button")], a = document.activeElement;
    if (!f.length) return;
    if (e.shiftKey && (a === f[0] || a === $("#drawer"))) { e.preventDefault(); f.at(-1).focus(); } else if (!e.shiftKey && a === f.at(-1)) { e.preventDefault(); f[0].focus(); }
  }
});
document.addEventListener("change", e => {
  const v = e.target.value;
  switch (e.target.id) {
    case "f-region": return go(S.tab, { region: +v });
    case "f-topic": return go(S.tab, { topic: +v });
    case "a-src": return go("articles", { src: +v });
    case "m-home": S.home = e.target.checked; return render();
    case "s-min": S.minReg = +v; S.shown = 40; return storyList();
    case "s-sort": S.sort = v; return storyList();
    case "n-type": S.ntype = v; S.nq = ""; S.names = null; return go("names", { names: null });
  }
});
let timer;
document.addEventListener("input", e => {
  const k = { "s-q": "q", "a-q": "aq", "n-q": "nq" }[e.target.id]; if (!k) return;
  S[k] = e.target.value; S.shown = 40; clearTimeout(timer);
  timer = setTimeout(() => { if (S.tab === "stories") storyList(); else if (S.tab === "articles") articleList(); else if (S.tab === "names") nameList(); }, 180);
});
function setTheme(t) { document.documentElement.dataset.theme = t; $("#theme").textContent = t === "dark" ? "Light" : "Dark"; $("#theme").setAttribute("aria-label", `Switch to ${t === "dark" ? "light" : "dark"} colours`); }

(async () => {
  const t = store("tnma-theme");
  setTheme(t === "dark" ? "dark" : "light");   // light unless the visitor chose dark
  try { M = await load("meta"); await Promise.all(["daily", "entities", "stories", "pairs"].map(load)); if (!M) throw new Error("empty"); }
  catch (e) { $("#main").innerHTML = `<section><h2>No data yet</h2><p>Run <code>./run.sh</code> in the media-analytics folder, then reload this page.</p></section>`; return; }
  const info = await load("en-info").catch(() => null);
  if (info?.generated === M.generated) { english = info; $('[data-view="en"]').hidden = false; }
  L = idx(M.last); FIRST = M.articleDays.length ? idx(M.articleDays[0]) : Math.max(0, L - 59);
  place = new Map(M.entities.map((x, i) => [x[2], i]));
  homes = M.regionIds.map(r => new Set((HOME[r] || ["Q159"]).map(q => place.get(q))));
  $("#f-region").innerHTML = `<option value="-1">All regions</option>` + M.regions.map((r, i) => [r, i]).sort((a, b) => a[0].localeCompare(b[0])).map(([r, i]) => `<option value="${i}">${esc(r)}</option>`).join("");
  $("#f-topic").innerHTML = `<option value="-2">All topics</option>` + M.topics.map((_, i) => `<option value="${i}">${esc(plainTopic(i))}</option>`).join("") + `<option value="-1">Unclassified</option>`;
  addEventListener("hashchange", onHash);
  let lastW = innerWidth;
  addEventListener("resize", () => { if (Math.abs(innerWidth - lastW) > 30) { lastW = innerWidth; render(); } });
  onHash();
  const f = document.createElement("footer"); f.className = "wrap muted"; f.style.cssText = "padding-block:20px 40px;font-size:14px";
  f.textContent = "Updated " + new Date(M.generated).toLocaleString("en-GB", { dateStyle: "long", timeStyle: "short" }) + ". Counts show what was collected, not everything that was published."; $("#main").after(f);
})();
