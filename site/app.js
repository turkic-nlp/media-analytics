"use strict";
/* Turkic News Media Analytics: static page, no libraries. Python writes compact daily counts to data/*.js;
   filtering, shares, trends and search are computed here in the browser. */
const TNMA = { d: {}, wait: {}, put(k, v) { this.d[k] = v; } };
function load(name) {                       // <script> instead of fetch(): also works from file://
  if (name in TNMA.d) return Promise.resolve(TNMA.d[name]);
  return TNMA.wait[name] ||= new Promise((ok, bad) => {
    const s = document.createElement("script");
    s.src = "data/" + name + ".js?v=" + (TNMA.d.meta ? encodeURIComponent(TNMA.d.meta.generated) : Date.now());
    s.onload = () => ok(TNMA.d[name]);
    s.onerror = () => { delete TNMA.wait[name]; bad(new Error("Could not load data/" + name + ".js")); };
    document.head.append(s);
  });
}
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const safeUrl = u => /^https?:\/\//i.test(u || "") ? u : "#";
const fmt = n => Math.round(n).toLocaleString("en");
const pct = (x, d = 0) => (100 * x).toFixed(d) + "%";
const sum = a => a.reduce((x, y) => x + y, 0);
const TOPIC = { politics: "Politics", economy: "Economy", world: "World", society: "Society", incidents: "Crime & accidents", sports: "Sports", culture: "Culture", science_tech: "Science & tech", health: "Health", education: "Education", lifestyle: "Lifestyle", entertainment: "Entertainment" };
const TYPE = { people: "People", countries: "Countries", places: "Regions & places", organisations: "Organisations", sport: "Sport" };
let M, S = { tab: "overview", days: 7, region: -1, topic: -2, story: null, minReg: 2, sort: "size", q: "", names: null, ntype: "people", aq: "", shown: 40 };

const iso = i => { const d = new Date(M.day0 + "T00:00Z"); d.setUTCDate(d.getUTCDate() + i); return d.toISOString().slice(0, 10); };
const idx = d => Math.round((new Date(d + "T00:00Z") - new Date(M.day0 + "T00:00Z")) / 864e5);
const nice = i => new Date(iso(i) + "T00:00Z").toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });
const topicName = t => t < 0 ? "Unclassified" : TOPIC[M.topics[t]] || M.topics[t];
const lastIdx = () => idx(M.last);
const from = () => lastIdx() - S.days + 1;

/* ---------- hash state, so views can be linked ---------- */
function readHash() {
  const [tab, q] = location.hash.slice(1).split("?"), p = new URLSearchParams(q || "");
  S.tab = ["overview", "stories", "names", "articles", "about"].includes(tab) ? tab : "overview";
  S.days = [7, 14, 30].includes(+p.get("days")) ? +p.get("days") : 7;
  const int = (k, lo, hi, def) => { const v = p.has(k) ? +p.get(k) : NaN; return Number.isInteger(v) && v >= lo && v < hi ? v : def; };
  S.region = int("region", 0, M.regions.length, -1);
  S.topic = int("topic", -1, M.topics.length, -2);
  S.story = p.get("story");
  if (p.has("names")) S.names = p.get("names").split(".").map(Number).filter(n => M.entities[n]).slice(0, 3);
}
function hash(tab = S.tab, over = {}) {
  const s = { ...S, ...over }, p = new URLSearchParams();
  if (s.days !== 7) p.set("days", s.days);
  if (s.region >= 0) p.set("region", s.region);
  if (s.topic > -2) p.set("topic", s.topic);
  if (tab === "stories" && s.story) p.set("story", s.story);
  if (tab === "names" && s.names?.length) p.set("names", s.names.join("."));
  return "#" + tab + (String(p) ? "?" + p : "");
}
const go = (tab, over) => { const h = hash(tab, over); if (h === location.hash) render(); else location.hash = h; };

/* ---------- tooltip ---------- */
const tip = $("#tip");
function showTip(e, text) {
  tip.textContent = text; tip.hidden = false;
  const r = tip.getBoundingClientRect();
  tip.style.left = Math.max(6, Math.min(innerWidth - r.width - 6, e.clientX + 12)) + "px";
  tip.style.top = (e.clientY + r.height + 24 > innerHeight ? e.clientY - r.height - 12 : e.clientY + 16) + "px";
}
addEventListener("pointermove", e => { const t = e.target.closest?.("[data-tip]"); if (t) showTip(e, t.dataset.tip); else tip.hidden = true; });

/* ---------- counts from the daily table: rows are [day, source, topic, n] ---------- */
function count(a, b, key, { region = S.region, topic = S.topic } = {}) {
  const out = new Map();
  for (const [d, s, t, n] of TNMA.d.daily) {
    if (d < a || d > b || (region >= 0 && M.sources[s][2] !== region) || (topic > -2 && t !== topic)) continue;
    const k = key(d, s, t); out.set(k, (out.get(k) || 0) + n);
  }
  return out;
}

/* ---------- charts ---------- */
const chartW = () => Math.max(300, Math.min(1100, document.documentElement.clientWidth - 60));   // text stays 12px
function columns(vals, i0, label) {
  const W = chartW(), H = 200, L = 44, B = 24, T = 8, w = (W - L) / vals.length, max = niceMax(Math.max(1, ...vals));
  const y = v => T + (H - T - B) * (1 - v / max), every = Math.ceil(vals.length / (W < 600 ? 4 : 10));
  let g = "";
  for (const f of [0, .5, 1]) g += `<line class="grid" x1="${L}" x2="${W}" y1="${y(max * f)}" y2="${y(max * f)}"/><text x="${L - 8}" y="${y(max * f) + 4}" text-anchor="end">${fmt(max * f)}</text>`;
  vals.forEach((v, k) => {
    const bw = Math.min(w - 2, 48), x = L + k * w + (w - bw) / 2, h = y(0) - y(v), r = Math.min(4, h, bw / 2);
    if (h > 0) g += `<path fill="var(--s1)" d="M${x},${y(0)}v${-(h - r)}q0,${-r} ${r},${-r}h${bw - 2 * r}q${r},0 ${r},${r}v${h - r}z"/>`;
    if (k % every === 0) g += `<text x="${L + k * w + w / 2}" y="${H - 6}" text-anchor="middle">${nice(i0 + k)}</text>`;
    g += `<rect x="${L + k * w}" y="${T}" width="${w}" height="${H - T - B}" fill="transparent" data-tip="${nice(i0 + k)}: ${fmt(v)} articles"/>`;
  });
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(label)}">${g}</svg>`;
}
function niceMax(v) { const p = 10 ** Math.floor(Math.log10(v)); return [1, 2, 4, 5, 10].map(k => k * p).find(x => x >= v); }
function lines(series, i0) {
  const n = series[0].v.length, W = chartW(), H = 240, L = 48, B = 24, T = 10;
  const mx = Math.max(.001, ...series.flatMap(s => s.v)), max = niceMax(mx * 100) / 100;
  const x = k => L + (W - L - 10) * (n < 2 ? .5 : k / (n - 1)), y = v => T + (H - T - B) * (1 - v / max), every = Math.ceil(n / (W < 600 ? 4 : 10));
  let g = "";
  for (const f of [0, .5, 1]) g += `<line class="grid" x1="${L}" x2="${W}" y1="${y(max * f)}" y2="${y(max * f)}"/><text x="${L - 8}" y="${y(max * f) + 4}" text-anchor="end">${pct(max * f, max < .1 ? 1 : 0)}</text>`;
  series.forEach((s, j) => {
    g += `<polyline fill="none" stroke="var(--s${j + 1})" stroke-width="2" stroke-linejoin="round" points="${s.v.map((v, k) => x(k).toFixed(1) + "," + y(v).toFixed(1)).join(" ")}"/>`;
    g += `<circle cx="${x(n - 1)}" cy="${y(s.v[n - 1])}" r="4" fill="var(--s${j + 1})" stroke="var(--card)" stroke-width="2"/>`;
  });
  for (let k = 0; k < n; k++) {
    if (k % every === 0) g += `<text x="${x(k)}" y="${H - 6}" text-anchor="middle">${nice(i0 + k)}</text>`;
    const w = (W - L) / n;
    g += `<rect x="${x(k) - w / 2}" y="${T}" width="${w}" height="${H - T - B}" fill="transparent" data-tip="${esc(nice(i0 + k) + "\n" + series.map(s => s.name + ": " + pct(s.v[k], 1)).join("\n"))}"/>`;
  }
  return `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Share of articles per day for ${esc(series.map(s => s.name).join(", "))}">${g}</svg>`;
}
const bars = (rows, tot) => { const m = Math.max(1, ...rows.map(r => r[1])); return rows.map(([l, n, t]) => `<div class="bar" data-tip="${esc(t || l + ": " + fmt(n) + " articles, " + pct(n / tot, 1))}"><span>${esc(l)}</span><span><i style="width:${100 * n / m}%"></i></span><span>${pct(n / tot, n / tot < .1 ? 1 : 0)}</span></div>`).join(""); };

/* ---------- stories: [id,title,lang,first,last,articles,originals,sources,topic,[region,n,...],[entity...]] ---------- */
function storyRegions(s) { const o = []; for (let i = 0; i < s[9].length; i += 2) o.push([s[9][i], s[9][i + 1]]); return o; }
function pickStories(minReg, q = "") {
  const a = from(), f = fold(q).split(/\s+/).filter(Boolean);
  return TNMA.d.stories.filter(s => s[4] >= a && s[9].length / 2 >= minReg && (S.topic === -2 || s[8] === S.topic) &&
    (S.region < 0 || storyRegions(s).some(r => r[0] === S.region)) &&
    (!f.length || (t => f.every(w => t.includes(w)))(fold(s[1] + " " + s[10].map(e => M.entities[e][0]).join(" ")))));
}
const spread = s => s[9].length / 2 * 4 + Math.log2(s[6]) * 2;      // wide reach first, then volume
function storyItem(s) {
  const open = S.story === s[0];
  return `<li class="story" data-story="${s[0]}"><button type="button" aria-expanded="${open}" data-open="${s[0]}"><h3 dir="auto">${esc(s[1])}</h3>
    <div class="meta">${s[3] === s[4] ? nice(s[3]) : nice(s[3]) + " – " + nice(s[4])} · ${esc(topicName(s[8]))} · ${s[5]} articles${s[5] > s[6] ? ` (${s[5] - s[6]} near-copies)` : ""} from ${s[7]} source${s[7] > 1 ? "s" : ""} · headline in ${esc(M.langs[s[2]] || s[2])}</div></button>
    <div class="chips">${storyRegions(s).map(([r, n]) => `<span class="chip">${esc(M.regions[r])} ${n}</span>`).join("")}${s[10].map(e => `<button class="chip" type="button" data-name="${e}">${esc(M.entities[e][0])}</button>`).join("")}</div>
    <div class="members" ${open ? "" : "hidden"}></div></li>`;
}
async function openStory(id) {
  const s = TNMA.d.stories.find(x => x[0] === id), box = document.querySelector(`[data-story="${CSS.escape(id)}"] .members`);
  if (!s || !box) return;
  box.hidden = false; box.innerHTML = `<p class="muted">Loading articles…</p>`;
  try {
    const days = []; for (let i = s[3]; i <= s[4]; i++) if (M.articleDays.includes(iso(i))) days.push(iso(i));
    const rows = (await Promise.all(days.map(d => load("articles-" + d)))).flatMap((r, k) => r.filter(a => a[5] === id).map(a => [days[k], a]));
    const by = new Map(); for (const x of rows) { const r = M.sources[x[1][3]][2]; by.has(r) ? by.get(r).push(x) : by.set(r, [x]); }
    box.innerHTML = [...by].sort((a, b) => b[1].length - a[1].length).map(([r, xs]) => `<h4>${esc(M.regions[r])}</h4>` + xs.map(([d, a]) => article(d, a)).join("")).join("");
  } catch (e) { box.innerHTML = `<p class="muted">${esc(e.message)}</p>`; }
}
function article(d, a) {
  const u = safeUrl(a[1]);
  return `<p dir="auto"><a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(a[0])}</a> <span class="muted small" dir="ltr">${esc(M.sources[a[3]][1])}, ${a[7] ? "crawled " : ""}${nice(idx(d))}${a[6] ? ", near-copy" : ""}${a[2] ? ` · <a href="https://web.archive.org/web/${a[2]}/${esc(u)}" target="_blank" rel="noopener noreferrer">archived copy</a>` : ""}</span></p>`;
}

/* ---------- names ---------- */
/* Share of articles that mention a name. Compared region by region and then averaged with fixed
   weights: otherwise a day with many Turkish articles would look like a trend. */
function shares(a, b, weights) {
  const tot = count(a, b, (d, s) => M.sources[s][2], { topic: -2 }), m = new Map();
  for (const [d, e, r, n] of TNMA.d.entities) if (d >= a && d <= b && tot.get(r)) {
    if (!m.has(e)) m.set(e, new Map()); const x = m.get(e); x.set(r, (x.get(r) || 0) + n);
  }
  return { tot, share: (e, wt = weights) => { let s = 0, w = 0; for (const [r, k] of wt) if (tot.get(r)) { s += k * ((m.get(e)?.get(r) || 0) / tot.get(r)); w += k; } return w ? s / w : 0; }, n: e => S.region >= 0 ? m.get(e)?.get(S.region) || 0 : sum([...(m.get(e)?.values() || [])]) };
}
function nameTable() {
  const b = lastIdx(), a = from(), w = S.region >= 0 ? new Map([[S.region, 1]]) : count(a, b, (d, s) => M.sources[s][2], { topic: -2 });
  // compare only regions with enough articles in both periods
  const t0 = count(a, b, (d, s) => M.sources[s][2], { topic: -2 }), t1 = count(a - 28, a - 1, (d, s) => M.sources[s][2], { topic: -2 });
  const w2 = new Map([...w].filter(([r]) => t0.get(r) >= 100 && t1.get(r) >= 300));
  const now = shares(a, b, w), was = shares(a - 28, a - 1, w2);
  return M.entities.map(([name, type], e) => { const x = now.share(e), d = w2.size ? now.share(e, w2) - was.share(e) : null; return { e, name, type, n: now.n(e), x, d }; }).filter(r => r.n > 0);
}
const change = r => { if (r.d === null) return `<span class="muted" title="Too few articles in the earlier period">–</span>`; const t = (r.d >= 0 ? "+" : "−") + Math.abs(100 * r.d).toFixed(1); return `${r.d >= .0005 ? "▲ " : r.d <= -.0005 ? "▼ " : ""}${t}`; };

/* ---------- views ---------- */
const V = {
  overview() {
    const b = lastIdx(), a = from(), day = count(a, b, d => d), src = count(a, b, (d, s) => s), top = count(a, b, (d, s, t) => t, { topic: -2 }), n = sum([...day.values()]);
    const vals = Array.from({ length: S.days }, (_, k) => day.get(a + k) || 0);
    const shared = pickStories(2).sort((x, y) => spread(y) - spread(x));
    const names = nameTable().filter(r => r.n >= 5 && r.d > 0).sort((x, y) => y.d - x.d).slice(0, 8);
    const T = [...top].filter(([t]) => t >= 0).sort((x, y) => y[1] - x[1]), un = top.get(-1) || 0, cl = sum(T.map(t => t[1]));
    const cell = new Map(), rt = new Map();
    for (const [k, v] of count(a, b, (d, s, t) => M.sources[s][2] + "," + t, { topic: -2 })) { const [r, t] = k.split(",").map(Number); if (t < 0) continue; cell.set(k, v); rt.set(r, (rt.get(r) || 0) + v); }
    const R = [...rt].filter(([, v]) => v >= 20).sort((x, y) => y[1] - x[1]);
    return `<section class="tiles">
      ${[["Articles", fmt(n)], ["Active sources", src.size], ["Regions", new Set([...src.keys()].map(s => M.sources[s][2])).size], ["Stories in 2+ regions", fmt(shared.length)]].map(([l, v]) => `<div class="card tile"><span class="muted small">${l}</span><b>${v}</b></div>`).join("")}</section>
    <section class="card"><h2>Stories shared across regions</h2><p class="note">The same event, reported in several countries and languages. Open one to compare the headlines.</p>
      <ul class="list">${shared.slice(0, 6).map(storyItem).join("") || `<li class="muted">None for this selection.</li>`}</ul>${shared.length > 6 ? `<p><a href="${hash("stories", { story: null })}">All ${fmt(shared.length)} shared stories</a></p>` : ""}</section>
    <div class="two"><section class="card"><h2>Topics</h2><p class="note">Share of the ${fmt(cl)} articles with a topic. ${fmt(un)} more could not be classified with confidence.</p>${bars(T.map(([t, v]) => [topicName(t), v]), cl || 1)}</section>
    <section class="card"><h2>Names on the rise</h2><p class="note">Share of articles naming them, last ${S.days} days against the 28 days before, in percentage points.</p>
      <table><thead><tr><th>Name</th><th class="n">Articles</th><th class="n">Share</th><th class="n">Change</th></tr></thead><tbody>${names.length ? "" : `<tr><td colspan="4" class="muted">Not enough earlier articles to compare with.</td></tr>`}${names.map(r => `<tr><td><button class="rowbtn" type="button" data-name="${r.e}">${esc(r.name)}</button></td><td class="n">${fmt(r.n)}</td><td class="n">${pct(r.x, 1)}</td><td class="n">${change(r)}</td></tr>`).join("")}</tbody></table></section></div>
    <section class="card"><h2>Articles per day</h2><p class="note">What was collected, not everything that was published. The latest day is incomplete.</p>${columns(vals, a, "Articles per day")}</section>
    ${S.region < 0 ? `<section class="card"><h2>What each region writes about</h2><p class="note">Share of each region's classified articles, in percent. Regions with fewer than 20 classified articles are left out.</p><div class="scroll"><table class="heat"><thead><tr><th></th>${M.topics.map((_, t) => `<th>${esc(topicName(t))}</th>`).join("")}</tr></thead><tbody>${R.map(([r, tt]) => `<tr><td>${esc(M.regions[r])}</td>${M.topics.map((_, t) => { const v = (cell.get(r + "," + t) || 0) / tt; return `<td style="background:rgba(var(--heat),${Math.min(.55, v * 1.3).toFixed(2)})" data-tip="${esc(M.regions[r] + ", " + topicName(t))}: ${fmt(cell.get(r + "," + t) || 0)} of ${fmt(tt)} articles">${v ? (100 * v < 1 ? "<1" : Math.round(100 * v)) : "·"}</td>`; }).join("")}</tr>`).join("")}</tbody></table></div></section>` : ""}`;
  },
  stories() {
    return `<section class="card"><h2>Stories</h2><p class="note">Articles about the same event, grouped automatically. Links between languages rely on shared names and numbers, so about one in ten of those links is wrong.</p>
      <div class="filters" style="padding:0 0 8px"><label style="flex:1;min-width:200px">Search headlines and names <input id="s-q" type="search" value="${esc(S.q)}"></label>
      <label>Reported in <select id="s-min">${[1, 2, 3, 4].map(n => `<option value="${n}" ${n === S.minReg ? "selected" : ""}>${n === 1 ? "any number of regions" : n + " or more regions"}</option>`).join("")}</select></label>
      <label>Order <select id="s-sort"><option value="size">Widest coverage</option><option value="new" ${S.sort === "new" ? "selected" : ""}>Newest</option></select></label></div><div id="s-list"></div></section>`;
  },
  names() {
    const all = nameTable(), rows = all.filter(r => r.type === S.ntype).sort((x, y) => y.x - x.x);
    if (!S.names?.length) S.names = rows.slice(0, 3).map(r => r.e);
    const b = lastIdx(), span = Math.max(30, S.days), a = b - span + 1, tot = count(a, b, d => d, { topic: -2 }), sel = S.names;
    const ser = sel.map(e => ({ name: M.entities[e][0], v: Array(span).fill(0) }));
    const reg = new Map(), rt = count(from(), b, (d, s) => M.sources[s][2], { topic: -2, region: -1 });
    for (const [d, e, r, n] of TNMA.d.entities) {
      const j = sel.indexOf(e); if (j < 0 || d > b) continue;
      if (d >= a && (S.region < 0 || r === S.region)) ser[j].v[d - a] += n;
      if (d >= from() && e === sel[0]) reg.set(r, (reg.get(r) || 0) + n);
    }
    ser.forEach(s => s.v = s.v.map((n, k) => n / Math.max(1, tot.get(a + k) || 0)));
    const R = [...reg].filter(([r]) => rt.get(r) >= 20).map(([r, n]) => [M.regions[r], n / rt.get(r), n]).sort((x, y) => y[1] - x[1]).slice(0, 12), mx = Math.max(.0001, ...R.map(r => r[1]));
    return `<section class="card"><h2>Attention over time</h2><p class="note">Share of ${S.region >= 0 ? esc(M.regions[S.region]) + "'s" : "all"} articles per day that mention the name. Pick up to three below. The topic filter does not apply here.</p>
      <div class="legend">${sel.map((e, j) => `<button type="button" data-toggle="${e}" title="Remove"><i style="background:var(--s${j + 1})"></i>${esc(M.entities[e][0])}${sel.length > 1 ? " ×" : ""}</button>`).join("")}</div>${lines(ser, a)}</section>
    <div class="two"><section class="card"><h2>Most mentioned</h2><div class="filters" style="padding:4px 0 8px"><label>Type <select id="n-type">${Object.keys(TYPE).map(t => `<option value="${t}" ${t === S.ntype ? "selected" : ""}>${TYPE[t]}</option>`).join("")}</select></label></div>
      <table><thead><tr><th>Name</th><th class="n">Articles</th><th class="n">Share</th><th class="n">Change</th></tr></thead><tbody>${rows.slice(0, 30).map(r => `<tr class="${sel.includes(r.e) ? "on" : ""}"><td><button class="rowbtn" type="button" data-toggle="${r.e}" aria-pressed="${sel.includes(r.e)}">${esc(r.name)}</button></td><td class="n">${fmt(r.n)}</td><td class="n">${pct(r.x, 1)}</td><td class="n">${change(r)}</td></tr>`).join("")}</tbody></table><p class="note" style="margin-top:8px">Change in percentage points against the 28 days before.</p></section>
    <section class="card"><h2>${esc(M.entities[sel[0]][0])} by region</h2><p class="note">Share of each region's articles in the last ${S.days} days that mention the name.</p>${R.map(([l, v, n]) => `<div class="bar" data-tip="${esc(l)}: ${fmt(n)} articles"><span>${esc(l)}</span><span><i style="width:${100 * v / mx}%"></i></span><span>${pct(v, 1)}</span></div>`).join("") || `<p class="muted">No mentions in this period.</p>`}
      <p><a href="${hash("stories", { story: null })}" data-storiesof="${sel[0]}">Stories about ${esc(M.entities[sel[0]][0])}</a></p></section></div>`;
  },
  articles() {
    return `<section class="card"><h2>Articles</h2><p class="note">Searches headlines in the selected period. Spelling and script do not matter: “Tokayev” also finds “Тоқаев”.</p><input id="a-q" class="search" type="search" aria-label="Search headlines" placeholder="Search headlines" value="${esc(S.aq)}"><div id="a-list"></div></section>`;
  },
  about() {
    const q = M.quality, A = q.all, rows = Object.entries(q).filter(([k]) => k !== "all").sort((a, b) => b[1][1] / b[1][0] - a[1][1] / a[1][0]);
    const t = M.totals;
    return `<section class="card prose"><h2>What this is</h2><p>An automatic overview of ${M.sources.length} news sources in Turkic languages: ${fmt(t.articles)} articles collected so far. Only headlines, links and computed results are shown. The articles stay with their publishers.</p>
    <h2>How it works</h2><p><b>Topics.</b> Where a site files an article under a clear section, that section is the topic. Otherwise a classifier decides, trained on ${fmt(M.training[0])} articles with site sections and ${fmt(M.training[1])} labelled by an AI model that read the headline and opening lines. Below ${pct(M.minConfidence)} confidence, an article stays unclassified.</p>
    <p><b>Stories.</b> Articles in one language are grouped by similar wording. Groups in different languages are joined when they share enough rare names and numbers.</p>
    <p><b>Names.</b> A fixed list of ${M.entities.length} public figures, countries, institutions and clubs is matched in every script.</p>
    <h2>Limits to keep in mind</h2><ul><li>Counts show what was collected, not everything that was published. Compare shares, not totals.</li><li>${fmt(t.crawlDate)} articles carry no publication date, so their collection date is used.</li><li>Being mentioned says nothing about being praised or criticised. Tone is not measured.</li><li>South Azerbaijani articles in Arabic script leave out most vowels, so names in them are often missed.</li></ul>
    ${A ? `<h2>How good are the topics?</h2><p>Tested on ${A[0]} articles the classifier had not seen: ${pct(A[1] / A[0])} of its first guesses match the label. It is confident about ${pct(A[2] / A[0])} of them, and ${pct(A[3] / Math.max(1, A[2]))} of those match. Only confident answers are shown. The labels come from an AI model and have not been checked by native speakers.</p>
    <table><thead><tr><th>Language</th><th class="n">Tested</th><th class="n">Match</th><th class="n">Shown</th><th class="n">Match when shown</th></tr></thead><tbody>${rows.map(([k, v]) => `<tr><td>${esc(k)}</td><td class="n">${v[0]}</td><td class="n">${pct(v[1] / v[0])}</td><td class="n">${pct(v[2] / v[0])}</td><td class="n">${v[2] ? v[3] + " of " + v[2] : "–"}</td></tr>`).join("")}</tbody></table>` : ""}</section>
    <section class="card"><h2>Sources</h2><div class="scroll"><table><thead><tr><th>Source</th><th>Region</th><th>Language</th><th class="n">Articles</th></tr></thead><tbody>${M.sources.map(s => `<tr><td><a href="${esc(safeUrl(s[4]))}" target="_blank" rel="noopener noreferrer">${esc(s[1])}</a></td><td>${esc(M.regions[s[2]])}</td><td>${esc(s[3])}</td><td class="n">${fmt(s[5])}</td></tr>`).join("")}</tbody></table></div></section>`;
  }
};

/* same idea as fold() in tnma/text.py, so a search works across scripts */
const F = {}; "а-a б-b в-v г-g д-d е-e ж-j з-z и-i й-y к-k л-l м-m н-n о-o п-p р-r с-s т-t у-u ф-f х-h ц-s ч-c ш-s щ-s ъ- ы-i ь- э-e ю-yu я-ya ё-yo ә-e ғ-g қ-k ң-n ө-o ұ-u ү-u һ-h і-i җ-j ҙ-z ҫ-s ҡ-k ҕ-g ҥ-n ӱ-u ӧ-o ӈ-n ӑ-a ӗ-e ӳ-u ҳ-h ў-o ҷ-j ј-j c-j ç-c ş-s ğ-g ı-i ö-o ü-u ə-e ä-e ý-y ň-n ñ-n ž-j q-k x-h w-v â-a î-i û-u á-a é-e í-i ó-o ú-u ń-n ǵ-g ا-a ە-e ب-b پ-p ت-t ج-j چ-c خ-h د-d ر-r ز-z ژ-j س-s ش-s غ-g ف-f ق-k ك-k ک-k گ-g ڭ-n ل-l م-m ن-n ھ-h ه-h و-o ۇ-u ۆ-o ۈ-u ۋ-v ې-e ى-i ي-y ی-i ئ- آ-a ʻ- ʼ- ‘- ’- '-".split(" ").forEach(p => F[p[0]] = p.slice(2));
const fold = s => s.replace(/İ/g, "i").toLowerCase().normalize("NFC").replace(/\u0307/g, "").replace(/sh/g, "ş").replace(/ch/g, "ç").replace(/./gu, c => c in F ? F[c] : c).replace(/yev/g, "ev");

function storyList() {
  const L = pickStories(S.minReg, S.q).sort(S.sort === "new" ? (x, y) => y[4] - x[4] || y[5] - x[5] : (x, y) => spread(y) - spread(x));
  let show = L.slice(0, S.shown);
  if (S.story && !show.some(s => s[0] === S.story)) { const s = TNMA.d.stories.find(x => x[0] === S.story); if (s) show = [s, ...show]; }
  $("#s-list").innerHTML = `<p class="muted small">${fmt(L.length)} stories</p><ul class="list">${show.map(storyItem).join("")}</ul>${L.length > S.shown ? `<button type="button" id="more">Show more</button>` : ""}`;
  if (S.story) openStory(S.story);
}
let run = 0;
async function articleList() {
  const my = ++run, box = $("#a-list"), f = fold(S.aq).split(/\s+/).filter(Boolean), out = []; let n = 0;
  const days = M.articleDays.filter(d => idx(d) >= from()).reverse();
  box.innerHTML = `<p class="muted small">Searching…</p>`;
  for (const d of days) {                    // newest first, one day file at a time
    let rows; try { rows = await load("articles-" + d); } catch (e) { continue; }
    if (my !== run || !box.isConnected) return;
    for (const a of rows) {
      if ((S.region >= 0 && M.sources[a[3]][2] !== S.region) || (S.topic > -2 && a[4] !== S.topic)) continue;
      if (f.length) { a.f ??= fold(a[0]); if (!f.every(w => a.f.includes(w))) continue; }
      n++; if (out.length < S.shown) out.push([d, a]);
    }
  }
  box.innerHTML = `<p class="muted small">${fmt(n)} articles</p>` + out.map(([d, a]) => article(d, a)).join("") + (n > out.length ? `<button type="button" id="more">Show more</button>` : "");
}
async function render() {
  document.querySelectorAll("#tabs a").forEach(a => { const t = a.getAttribute("href").slice(1).split("?")[0]; a.href = hash(t, { story: null }); t === S.tab ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"); });
  $("#f-days").value = S.days; $("#f-region").value = S.region; $("#f-topic").value = S.topic;
  $("#filters").hidden = S.tab === "about"; $("#filters").style.display = S.tab === "about" ? "none" : "";
  $("#f-topic").disabled = S.tab === "names";
  $("#main").innerHTML = V[S.tab]();
  if (S.tab === "stories") storyList();
  if (S.tab === "articles") articleList();
}

/* ---------- events ---------- */
document.addEventListener("click", e => {
  const t = e.target.closest("button,a"); if (!t) return;
  if (t.dataset.open) {
    const box = t.parentElement.querySelector(".members");
    if (box.hidden) { t.setAttribute("aria-expanded", "true"); openStory(t.dataset.open); } else { box.hidden = true; t.setAttribute("aria-expanded", "false"); }
    if (S.tab === "stories") { S.story = box.hidden ? null : t.dataset.open; history.replaceState(null, "", hash()); }
  } else if (t.dataset.name) { S.ntype = M.entities[+t.dataset.name][1]; go("names", { names: [+t.dataset.name] }); scrollTo(0, 0); }
  else if (t.dataset.toggle) {
    const k = +t.dataset.toggle, has = S.names.includes(k);
    const v = has ? (S.names.length > 1 ? S.names.filter(x => x !== k) : S.names) : [...S.names, k].slice(-3);
    go("names", { names: v });
  } else if (t.dataset.storiesof) { S.q = M.entities[+t.dataset.storiesof][0]; S.minReg = 1; }
  else if (t.id === "more") { S.shown += 40; S.tab === "stories" ? storyList() : articleList(); }
  else if (t.id === "f-clear") { S.q = S.aq = ""; go(S.tab, { days: 7, region: -1, topic: -2, story: null }); }
  else if (t.id === "theme") {
    const dark = document.documentElement.dataset.theme ? document.documentElement.dataset.theme === "dark" : matchMedia("(prefers-color-scheme:dark)").matches;
    setTheme(dark ? "light" : "dark"); try { localStorage.setItem("tnma-theme", dark ? "light" : "dark"); } catch {}
  }
});
document.addEventListener("change", e => {
  const v = e.target.value; S.shown = 40;
  switch (e.target.id) {
    case "f-days": return go(S.tab, { days: +v, story: null });
    case "f-region": return go(S.tab, { region: +v, story: null });
    case "f-topic": return go(S.tab, { topic: +v, story: null });
    case "s-min": S.minReg = +v; S.story = null; return storyList();
    case "s-sort": S.sort = v; return storyList();
    case "n-type": S.ntype = v; S.names = null; return go("names", { names: null });
  }
});
let timer;
document.addEventListener("input", e => {
  if (e.target.id !== "s-q" && e.target.id !== "a-q") return;
  clearTimeout(timer); const v = e.target.value;
  timer = setTimeout(() => { S.shown = 40; if (e.target.id === "s-q") { S.q = v; S.story = null; storyList(); } else { S.aq = v; articleList(); } }, 200);
});
function setTheme(t) { document.documentElement.dataset.theme = t; $("#theme").textContent = t === "dark" ? "Light" : "Dark"; }

(async () => {
  let t; try { t = localStorage.getItem("tnma-theme"); } catch {}
  if (t === "dark" || t === "light") setTheme(t); else if (matchMedia("(prefers-color-scheme:dark)").matches) $("#theme").textContent = "Light";
  try { M = await load("meta"); await Promise.all(["daily", "entities", "stories"].map(load)); if (!M) throw new Error("empty"); }
  catch (e) { $("#main").innerHTML = `<section class="card"><h2>No data yet</h2><p>Run <code>./run.sh</code> in the media-analytics folder, then reload this page.</p></section>`; return; }
  $("#updated").textContent = "Updated " + new Date(M.generated).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });
  $("#f-region").innerHTML = `<option value="-1">All regions</option>` + M.regions.map((r, i) => [r, i]).sort((a, b) => a[0].localeCompare(b[0])).map(([r, i]) => `<option value="${i}">${esc(r)}</option>`).join("");
  $("#f-topic").innerHTML = `<option value="-2">All topics</option>` + M.topics.map((_, i) => `<option value="${i}">${esc(topicName(i))}</option>`).join("") + `<option value="-1">Unclassified</option>`;
  addEventListener("hashchange", () => { readHash(); render(); });
  let lastW = chartW();
  addEventListener("resize", () => { if (Math.abs(chartW() - lastW) > 40 && ["overview", "names"].includes(S.tab)) { lastW = chartW(); render(); } });
  readHash(); render();
})();
