const LGN = { "England|1": "Premier League", "England|2": "Championship", "England|3": "League One", "England|4": "League Two", "Scotland|1": "Scottish Premiership", "Scotland|2": "Scottish Championship",
  "Scotland|3": "Scottish League One", "Scotland|4": "Scottish League Two", "Germany|1": "Bundesliga", "Germany|2": "2. Bundesliga", "Spain|1": "La Liga", "Italy|1": "Serie A", "France|1": "Ligue 1",
  "Netherlands|1": "Eredivisie", "Portugal|1": "Primeira Liga", "Belgium|1": "Belgian Pro League", "Turkey|1": "Süper Lig", "Greece|1": "Greek Super League" };
const lgName = (country, tier) => LGN[`${country}|${tier}`] || `${country}, division ${tier}`;
const $ = s => document.querySelector(s);
const view = $("#view");
const S = { levels: localStorage.getItem("levels") || "medium", tier: "all", country: "All", s0: 0, s1: 0, meta: null };
$("#levels").value = S.levels;
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = n => n == null ? "n/a" : Number(n).toLocaleString("en-GB");
const api = async u => { const r = await fetch(u); if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText); return r.json(); };
const ageTxt = (a, approx) => a == null ? "n/a" : (approx ? "~" : "") + a;
const initials = n => (n || "?").split(/\s+/).map(w => w[0]).slice(0, 2).join("").toUpperCase();
// club marks: skip numbers and generic prefixes/suffixes (1. FC, AC, AFC, United...) so "1. FC Koln" reads KO, "Manchester United" MU
const CLUB_WORDS = new Set("fc afc ac as ss us sc cf cd ud sd rc rcd ca fk sk nk sv vfb vfl tsg spvgg bv bsc hsv ssc acf ogc osc rsc krc kv kaa sco aj ad ado ofi aek paok sporting real club de la cp gd cs".split(" "));
const clubInitials = n => { const w = String(n || "?").replace(/[^\p{L}\s]/gu, " ").split(/\s+/).filter(x => x && !CLUB_WORDS.has(x.toLowerCase()));
  if (!w.length) { const l = String(n || "?").replace(/[^\p{L}]/gu, ""); return (l.length <= 3 && l.length >= 2 ? l.slice(0, 2) : initials(n)).toUpperCase(); } return (w.length === 1 ? w[0].slice(0, 2) : w[0][0] + w[1][0]).toUpperCase(); };
// appointment dates: 'by' = on or before (in charge by the club's first match we have), 'after' = on or after (still in charge at the last match we have)
const apDate = (d, p) => { const s = String(d).slice(0, 10); return p === "by" ? `<span title="exact date unknown: in charge by this date">by ${s}</span>` : p === "after" ? `<span title="exact date unknown: still in charge on this date">after ${s}</span>` : p === "month" ? s.slice(0, 7) : p === "year" ? s.slice(0, 4) : s; };
// Wikimedia "Special:FilePath" serves the full-size original unless a width is asked for: ask for a small thumbnail
const thumb = (u, w = 160) => u && /Special:FilePath/.test(u) && !/[?&]width=/.test(u) ? u + (u.includes("?") ? "&" : "?") + "width=" + w : u;
// initials sit under the photo, so they show while it loads and stay if it fails
const avatar = (name, photo) => `<div class="av"><span>${esc(initials(name))}</span>${photo ? `<img src="${esc(thumb(photo))}" alt="" loading="lazy" onerror="this.remove()">` : ""}</div>`;
const FLAG = { England: "🏴󠁧󠁢󠁥󠁮󠁧󠁿", Scotland: "🏴󠁧󠁢󠁳󠁣󠁴󠁿", Spain: "🇪🇸", Italy: "🇮🇹", Germany: "🇩🇪", France: "🇫🇷", Netherlands: "🇳🇱", Portugal: "🇵🇹", Belgium: "🇧🇪", Turkey: "🇹🇷", Greece: "🇬🇷" };
const COL = { VERIFIED: "#5fd9f7", HIGH: "#c9a7f2", MEDIUM: "#f3d977", LOW: "#f08a80", UNASSIGNED: "#3a3a44" };
const LV = ["VERIFIED", "HIGH", "MEDIUM", "LOW", "UNASSIGNED"];
const lvLabel = { VERIFIED: "Verified", HIGH: "High", MEDIUM: "Medium", LOW: "Low", UNASSIGNED: "Unassigned" };

/* ---------- charts (inline SVG) ---------- */
function areaChart(el, rows, series, { height = 290, yMax = null, unit = "%", xKey = "season", xLabel = x => x } = {}) {
  if (yMax == null) { const m = Math.max(...rows.flatMap(r => series.map(s => r[s.k] ?? 0)), 1); yMax = Math.min(100, Math.ceil(m * 1.15 / 5) * 5); }
  const W = 760, H = height, pl = 36, pr = 10, pt = 26, pb = 34;
  if (!rows.length) { el.innerHTML = `<div class="empty">No data for this selection.</div>`; return; }
  const x = i => pl + (rows.length === 1 ? (W - pl - pr) / 2 : i * (W - pl - pr) / (rows.length - 1));
  const y = v => pt + (1 - Math.min(v, yMax) / yMax) * (H - pt - pb);
  const path = (k, smooth = true) => { const p = rows.map((r, i) => [x(i), y(r[k] ?? 0)]); let d = `M${p[0][0]},${p[0][1]}`; for (let i = 1; i < p.length; i++) { const [x0, y0] = p[i - 1], [x1, y1] = p[i], cx = (x0 + x1) / 2; d += smooth ? ` C${cx},${y0} ${cx},${y1} ${x1},${y1}` : ` L${x1},${y1}`; } return d; };
  const grid = [0, .25, .5, .75, 1].map(f => `<line x1="${pl}" x2="${W - pr}" y1="${y(yMax * f)}" y2="${y(yMax * f)}" stroke="#ffffff10"/><text x="${pl - 8}" y="${y(yMax * f) + 4}" text-anchor="end" fill="#8c8b98" font-size="12">${yMax <= 5 ? +(yMax * f).toFixed(2) : Math.round(yMax * f)}</text>`).join("");
  const step = Math.max(1, Math.ceil(rows.length / 9));
  const xt = rows.map((r, i) => i % step === 0 ? `<text x="${x(i)}" y="${H - 10}" text-anchor="${i === rows.length - 1 && rows.length > 3 ? "end" : "middle"}" fill="#8c8b98" font-size="12">${xLabel(r[xKey])}</text>` : "").join("");
  const a = series[0];
  const area = `<path d="${path(a.k)} L${x(rows.length - 1)},${y(0)} L${x(0)},${y(0)} Z" fill="url(#ag)" opacity=".9"/>`;
  const lines = series.map(s => `<path d="${path(s.k)}" fill="none" stroke="${s.c}" stroke-width="2.4" stroke-linecap="round"/>`).join("");
  el.innerHTML = `<div style="position:relative"><svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Chart over time"><defs><linearGradient id="ag" x1="0" x2="0" y1="0" y2="1"><stop offset="0" stop-color="${a.c}" stop-opacity=".38"/><stop offset="1" stop-color="${a.c}" stop-opacity="0"/></linearGradient></defs>${grid}${area}${lines}${xt}
    <g id="hv" style="display:none"><line id="hl" y1="${pt}" y2="${H - pb}" stroke="#ffffff55" stroke-dasharray="4 5"/>${series.map((s, i) => `<circle id="hc${i}" r="6" fill="${s.c}" stroke="#fff" stroke-width="2"/>`).join("")}</g>
    <rect id="hr" x="${pl}" y="${pt}" width="${W - pl - pr}" height="${H - pt - pb}" fill="transparent"/></svg><div class="tt" id="tt" style="display:none"></div></div>`;
  const svg = el.querySelector("svg"), tt = el.querySelector("#tt"), hv = el.querySelector("#hv");
  svg.querySelector("#hr").addEventListener("mousemove", e => {
    const b = svg.getBoundingClientRect(), px = (e.clientX - b.left) / b.width * W; const i = Math.max(0, Math.min(rows.length - 1, Math.round((px - pl) / ((W - pl - pr) / Math.max(1, rows.length - 1)))));
    const r = rows[i]; hv.style.display = ""; svg.querySelector("#hl").setAttribute("x1", x(i)); svg.querySelector("#hl").setAttribute("x2", x(i));
    series.forEach((s, j) => { const c = svg.querySelector("#hc" + j); c.setAttribute("cx", x(i)); c.setAttribute("cy", y(r[s.k] ?? 0)); });
    tt.style.display = ""; tt.style.left = (x(i) / W * b.width) + "px"; tt.style.top = (y(r[series[0].k] ?? 0) / H * b.height) + "px";
    tt.innerHTML = `<b>${xLabel(r[xKey])}</b> &nbsp;` + series.map(s => `<span style="color:${s.c}">●</span> ${(r[s.k] ?? 0).toLocaleString("en-GB")}${unit}`).join(" &nbsp; ");
  });
  svg.addEventListener("mouseleave", () => { hv.style.display = "none"; tt.style.display = "none"; });
}
const TIER = { 1: "#c9a7f2", 2: "#f3d977", 3: "#7be8a8", 4: "#5fd9f7", 5: "#f08a80" };
function finishChart(el, rows, mode = "position", cid = null) {
  const key = mode === "pyramid" ? "pyramid" : "position", pts = rows.filter(r => r[key] != null);
  if (!pts.length) { el.innerHTML = `<div class="empty">No final table derived for this club yet.</div>`; return; }
  const W = 760, H = 330, pl = 40, pr = 16, pt = 20, pb = 34, s0 = pts[0].season, s1 = pts[pts.length - 1].season;
  const top = Math.max(4, ...pts.map(r => key === "pyramid" ? r.pyramid : (r.n_clubs || r.position))), x = v => pl + (s1 === s0 ? (W - pl - pr) / 2 : (v - s0) / (s1 - s0) * (W - pl - pr)), y = v => pt + (v - 1) / (top - 1) * (H - pt - pb);
  const tk = top > 60 ? 20 : top > 30 ? 10 : 5, ticks = [1, ...Array.from({ length: Math.floor(top / tk) }, (_, i) => (i + 1) * tk)].filter((v, i, a) => a.indexOf(v) === i && v <= top);
  const grid = ticks.map(v => `<line x1="${pl}" x2="${W - pr}" y1="${y(v)}" y2="${y(v)}" stroke="#ffffff10"/><text x="${pl - 8}" y="${y(v) + 4}" text-anchor="end" fill="#8c8b98" font-size="12">${v}</text>`).join("");
  const yrs = []; for (let v = s0; v <= s1; v++) yrs.push(v); const step = Math.max(1, Math.ceil(yrs.length / 9));
  const xt = yrs.map((v, i) => i % step === 0 ? `<text x="${x(v)}" y="${H - 10}" text-anchor="middle" fill="#8c8b98" font-size="12">'${String(v).slice(2)}</text>` : "").join("");
  let d = ""; pts.forEach((r, i) => { const joined = i && r.season - pts[i - 1].season === 1; d += `${joined ? "L" : "M"}${x(r.season)},${y(r[key])} `; });   // line breaks where seasons are missing
  const line = `<path d="${d}" fill="none" stroke="#ffffff30" stroke-width="1.5"/>`;
  const dots = pts.map(r => `<circle cx="${x(r.season)}" cy="${y(r[key])}" r="${r[key] === 1 ? 8 : 6}" fill="${TIER[r.tier] || "#888"}" stroke="${r.movement ? "#fff" : "none"}" stroke-width="2"/>`).join("");
  const tiers = [...new Set(pts.map(r => r.tier))].sort();
  el.innerHTML = `<div style="position:relative"><svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Final league position by season">${grid}${line}${dots}${xt}
    <circle id="fh" r="10" fill="none" stroke="#fff" stroke-width="2" style="display:none"/><rect id="fr" x="${pl}" y="${pt - 10}" width="${W - pl - pr}" height="${H - pt - pb + 20}" fill="transparent"/></svg><div class="tt" id="ft" style="display:none"></div></div>
    <div class="legend">${tiers.map(t => `<span><i style="background:${TIER[t] || "#888"}"></i>Division ${t}</span>`).join("")}<span class="cap">White ring: promoted or relegated</span></div>`;
  const svg = el.querySelector("svg"), tt = el.querySelector("#ft"), fh = el.querySelector("#fh"), ord = n => n + (["th", "st", "nd", "rd"][(n % 100 > 10 && n % 100 < 14) ? 0 : Math.min(n % 10, 4) % 4] || "th");
  svg.querySelector("#fr").addEventListener("mousemove", e => {
    const b = svg.getBoundingClientRect(), px = (e.clientX - b.left) / b.width * W; let r = pts[0];
    for (const q of pts) if (Math.abs(x(q.season) - px) < Math.abs(x(r.season) - px)) r = q;
    fh.style.display = ""; fh.setAttribute("cx", x(r.season)); fh.setAttribute("cy", y(r[key]));
    tt.style.display = ""; tt.style.left = (x(r.season) / W * b.width) + "px"; tt.style.top = (y(r[key]) / H * b.height) + "px";
    tt.innerHTML = `<b>${r.season}-${String(r.season + 1).slice(2)}</b> &nbsp;Division ${r.tier}<br>about ${ord(r.position)} of ${r.n_clubs} in the division (from results)${r.pyramid != null ? `, ${ord(r.pyramid)} in the whole pyramid` : ""}<br>${r.wins}W ${r.draws}D ${r.losses}L, goals ${r.gf}-${r.ga}${r.movement ? `<br><b>${r.movement}</b>` : ""}${r.tie ? `<br><span class="cap">level on points, order approximate</span>` : ""}`;
  });
  svg.addEventListener("mouseleave", () => { fh.style.display = "none"; tt.style.display = "none"; });
  if (cid) { svg.style.cursor = "pointer"; svg.querySelector("#fr").addEventListener("click", e => { const b = svg.getBoundingClientRect(), px = (e.clientX - b.left) / b.width * W; let r = pts[0]; for (const q of pts) if (Math.abs(x(q.season) - px) < Math.abs(x(r.season) - px)) r = q; location.hash = `#/club/${cid}/season/${r.season}`; }); }
}
function bubbles(el, items) {
  const tot = items.reduce((a, b) => a + b.n, 0) || 1; const cols = ["#c9a7f2", "#f3d977", "#5fd9f7", "#7be8a8", "#3d3d48"];
  const pos = [[125, 175], [255, 205], [215, 70], [310, 105], [60, 70]];
  const sorted = items.map((d, i) => ({ ...d, i })).sort((a, b) => b.n - a.n);
  const out = sorted.map((d, k) => { const share = d.n / tot, r = 22 + 108 * Math.sqrt(share), [cx, cy] = pos[k] || [200, 150]; const dark = k < 4;
    return `<g><circle cx="${cx}" cy="${cy}" r="${r}" fill="${cols[k]}" fill-opacity="${k === 4 ? 1 : .92}"/><text x="${cx}" y="${cy + (r > 45 ? 4 : 0)}" text-anchor="middle" fill="${dark ? "#12091f" : "#fff"}" font-size="${r > 80 ? 40 : r > 45 ? 26 : 15}" font-weight="400">${Math.round(100 * share)}%</text>${r > 45 ? `<text x="${cx}" y="${cy + 24}" text-anchor="middle" fill="${dark ? "#12091f" : "#fff"}" font-size="13">${esc(d.label)}</text>` : `<title>${esc(d.label)}</title>`}</g>`; }).join("");
  el.innerHTML = `<svg class="bubbles" viewBox="0 0 380 300" width="100%" role="img" aria-label="Manager age groups">${out}</svg><div class="legend">${sorted.map((d, k) => `<span><i style="background:${cols[k]}"></i>${esc(d.label)} (${fmt(d.n)})</span>`).join("")}</div>`;
}
function matrix(counts, total) {
  const N = 240, per = LV.map(k => Math.round(N * (counts[k] || 0) / (total || 1))); let dots = "", n = 0;
  LV.forEach((k, i) => { for (let j = 0; j < per[i] && n < N; j++, n++) dots += `<circle cx="${(n % 24) * 15 + 8}" cy="${Math.floor(n / 24) * 15 + 8}" r="5" fill="${COL[k]}" opacity="${k === "UNASSIGNED" ? 1 : .95}"/>`; });
  for (; n < N; n++) dots += `<circle cx="${(n % 24) * 15 + 8}" cy="${Math.floor(n / 24) * 15 + 8}" r="5" fill="${COL.UNASSIGNED}"/>`;
  return `<svg viewBox="0 0 366 156" width="100%" role="img" aria-label="Each dot is about ${(100 / N).toFixed(1)}% of team-matches, coloured by attribution level">${dots}</svg><div class="legend">${LV.map(k => `<span><i style="background:${COL[k]}"></i>${lvLabel[k]}</span>`).join("")}</div>`;
}
const dotbar = pct => `<span class="dots" aria-hidden="true">${Array.from({ length: 12 }, (_, i) => `<i class="${i < Math.round(pct / 100 * 12) ? "f" : ""}"></i>`).join("")}</span>`;

/* ---------- pages ---------- */
async function overview() {
  const qs = new URLSearchParams({ country: S.country, tier: S.tier, s0: S.s0, s1: S.s1, levels: S.levels });
  const d = await api("/api/overview?" + qs);
  const seasons = d.by_season, [lo, hi] = S.meta.seasons, allS = Array.from({ length: hi - lo + 1 }, (_, i) => lo + i);
  const bySeason = Object.fromEntries(seasons.map(r => [r.season, r]));
  const selected = (s0, s1, s) => (!s0 && !s1) ? false : s >= (s0 || lo) && s <= (s1 || hi);
  const best = LV.reduce((a, k) => d.counts[k] > d.counts[a] ? k : a, "VERIFIED"), maxc = Math.max(...Object.values(d.counts), 1);
  const rangeTxt = (!S.s0 && !S.s1) ? "All seasons" : (S.s0 === S.s1 ? `${S.s0}-${String(S.s0 + 1).slice(2)}` : `${S.s0}-${String((S.s1 || hi) + 1).slice(2)}`);
  view.innerHTML = `
  <div class="grid g1">
    <section class="card" style="grid-column:span 1">
      <div class="hd"><h3>Attribution coverage</h3><div class="seg" id="tierseg">${[["all", "All"], ["top", "Top flight"], ["lower", "Lower tiers"]].map(([k, l]) => `<button data-k="${k}" class="${S.tier === k ? "on" : ""}">${l}</button>`).join("")}</div></div>
      <div class="kpis"><div><div class="big">${d.cover}%<span class="badge">${d.verified}% verified</span></div><div class="sub">of team-matches have a manager (${rangeTxt})</div></div>
      <div><div class="big">${fmt(d.managers)}</div><div class="sub">managers in view</div></div></div>
      <div id="area"></div>
      <div class="legend"><span><i style="background:var(--lav)"></i>Matches with a manager (selected levels)</span><span><i style="background:var(--yel)"></i>Verified by a source</span></div>
    </section>
    <section class="card">
      <div class="hd"><h3 id="calttl">Seasons</h3><select id="ctry" aria-label="Country">${["All", ...S.meta.countries].map(c => `<option ${c === S.country ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></div>
      <div class="cal" id="cal">${allS.map(s => { const r = bySeason[s]; return `<button data-s="${s}" class="${selected(S.s0, S.s1, s) ? "in" : ""} ${r && r.cover < 50 ? "dot" : ""}" title="${s}-${String(s + 1).slice(2)}${r ? ": " + r.cover + "% covered" : ""}">${String(s).slice(2)}</button>`; }).join("")}</div>
      <div class="cap" style="margin-bottom:14px">Click a season, then another to pick a range. A dot marks seasons under 50% covered.</div>
      <div class="statbar"><div><div class="big">${fmt(d.matches)}</div><div class="cap">matches in ${rangeTxt.toLowerCase()}</div></div><button class="seg" style="border:0;padding:0" id="reset" aria-label="Reset season selection"><span style="padding:10px 14px;color:var(--mu);font-size:14px">Reset</span></button></div>
    </section>
    <section class="card">
      <div class="hd"><h3>Attribution levels</h3></div>
      <div class="kpis" style="gap:0;display:flex;justify-content:space-between;align-items:flex-start"><div><div class="big">${fmt(d.total)}</div><div class="sub">team-matches in view</div></div>
        <div class="pill-stats" style="margin:0;width:62%"><div class="ps"><span>Assigned</span><b>${fmt(d.total - d.counts.UNASSIGNED)}</b></div><div class="ps y"><span>Unassigned</span><b>${fmt(d.counts.UNASSIGNED)}</b></div></div></div>
      <div class="bars" style="margin-top:44px">${LV.map(k => `<div class="bar ${k === best ? "top" : ""} ${k === "UNASSIGNED" ? "un" : ""}"><div class="col" style="height:${Math.max(6, 100 * d.counts[k] / maxc)}%"><span class="v">${fmt(d.counts[k])}</span></div><small>${k === "UNASSIGNED" ? "None" : lvLabel[k]}</small></div>`).join("")}</div>
    </section>
  </div>
  <div class="grid g2">
    <section class="card"><div class="hd"><h3>Most matches managed</h3></div><div class="list" id="top">${d.top_managers.map(m => `<a class="row" href="#/manager/${m.manager_id}">${avatar(m.name, m.photo)}<div class="m"><b>${esc(m.name)}</b><span class="tag">${esc(m.club)}</span><small>${m.first}-${m.last} · ${m.ppg} ppg</small></div><div class="num">${fmt(m.matches)}</div></a>`).join("") || `<div class="empty">No managers at this level.</div>`}</div></section>
    <section class="card"><div class="hd"><h3>Manager age</h3><span class="cap">at first match in view</span></div><div id="age"></div>
      <div class="note">Birth dates known for ${d.profile.dob}% of these managers, photos for ${d.profile.photo}%.</div></section>
    <section class="card"><div class="hd"><h3>Coverage by country</h3></div>
      <div class="matrix"><div style="flex:1.1">${matrix(d.counts, d.total)}</div>
      <div class="cl" style="flex:1">${d.countries.slice(0, 5).map(c => `<div class="row"><span class="fl">${FLAG[c.country] || "🏳"}</span><span class="nm">${esc(c.country)}</span><span class="pc">${c.cover.toFixed(0)}%</span></div>`).join("")}</div></div>
      ${d.countries.length > 5 ? `<div class="note">${d.countries.slice(5).map(c => `${esc(c.country)} ${c.cover.toFixed(0)}%`).join(" &nbsp;·&nbsp; ")}</div>` : ""}</section>
  </div>
  <div class="grid rlinks" style="margin-top:20px">
    <a class="card rl" href="#/leagues"><h3>Leagues on one scale</h3><p>Every league and tier rated in goals per game against the average Premier League side, and a translator for points rates between them.</p><span class="pill">Open</span></a>
    <a class="card rl" href="#/rankings"><h3>Who beat expectation</h3><p>Managers ranked by points above what their clubs were expected to get, with the uncertainty shown, and a coaching-only view for top flights since 2012.</p><span class="pill">Open</span></a>
    <a class="card rl" href="#/hire"><h3>Hiring simulator</h3><p>Pick a club and a situation; candidates ranked by what their record predicts for the first 19 games.</p><span class="pill">Open</span></a>
  </div>`;
  const big = Math.max(...seasons.map(r => r.total), 1);  // leave out a season that has barely started (its verified share is still 0)
  areaChart($("#area"), seasons.filter(r => r.total >= big * 0.1), [{ k: "cover", c: "#c9a7f2" }, { k: "verified", c: "#f3d977" }], { height: 400, xLabel: x => "'" + String(x).slice(2) });
  bubbles($("#age"), d.ages);
  $("#tierseg").onclick = e => { const k = e.target.dataset.k; if (k) { S.tier = k; route(); } };
  $("#ctry").onchange = e => { S.country = e.target.value; route(); };
  $("#reset").onclick = () => { S.s0 = S.s1 = 0; S.pend = false; route(); };
  $("#cal").onclick = e => { const b = e.target.closest("button"); if (!b) return; const s = +b.dataset.s;
    if (S.pend) { S.s1 = Math.max(s, S.s0); S.s0 = Math.min(s, S.s0); S.pend = false; } else { S.s0 = S.s1 = s; S.pend = true; } route(); };
}

async function managersPage(q = "") {
  let lim = 60, seq = 0;
  view.innerHTML = `<div class="hero"><div><h1>Managers</h1><p>Everyone with attributed matches, most matches first. Accents are optional in the search.</p></div></div><div class="toolbar"><input class="field" id="mq" placeholder="Search managers, e.g. Ferguson" value="${esc(q)}" style="min-width:320px"><span class="cap" id="mc"></span></div><div class="cards" id="mlist"><div class="loading">Loading...</div></div><div class="morebar"><button class="pill" id="mmore" style="display:none">Show more</button></div>`;
  const run = async () => { const my = ++seq, v = $("#mq").value; const d = await api(`/api/managers?q=${encodeURIComponent(v)}&levels=${S.levels}&limit=${lim + 1}`); if (my !== seq) return;
    const more = d.length > lim, rows = d.slice(0, lim);
    $("#mc").textContent = rows.length ? `${fmt(rows.length)}${more ? "+" : ""} manager${rows.length === 1 ? "" : "s"}, most matches first` : ""; $("#mmore").style.display = more ? "" : "none";
    $("#mlist").innerHTML = rows.map(m => `<a class="row" href="#/manager/${m.manager_id}">${avatar(m.name, m.photo)}<div class="m"><b>${esc(m.name)}</b><span class="tag p">${esc(m.club)}</span><small>${m.first}-${m.last}${m.nationality ? " · " + esc(m.nationality) : ""}</small></div><div class="num">${fmt(m.matches)}</div></a>`).join("") || `<div class="empty">No manager matches "${esc(v)}". Try a surname; accents are optional.</div>`; };
  $("#mmore").onclick = () => { lim += 60; run(); };
  let t; $("#mq").oninput = () => { clearTimeout(t); t = setTimeout(() => { const v = $("#mq").value.trim(); lim = 60; history.replaceState(null, "", v ? "#/managers?q=" + encodeURIComponent(v) : "#/managers"); run(); }, 220); }; run();
}

async function finderPage() {
  const F = S.finder = S.finder || { q: "", ppg_min: 0, ppg_max: 3, matches_min: 20, last_from: "", last_to: "", age_min: "", age_max: "", age_basis: "first", nationality: "", club: "", country: "", top: false, active: false, has_dob: false, spell_min: "", titles_min: "", vs_odds_min: "", odds_min: "", exp_min: "", signings_min: "", value_add_min: "", debuts_min: "", debut_rate_min: "", u21_min: "", age_used_min: "", age_used_max: "", sort: "matches", dir: "desc" };
  const num = (k, ph, step = 1) => `<input class="field sm" data-k="${k}" type="number" step="${step}" placeholder="${ph}" value="${F[k]}">`;
  view.innerHTML = `<div class="hero"><div><h1>Manager finder</h1><p>Filter every manager by record, age, career, trophies, and how they work with players and signings.</p></div></div><div class="grid finder">
  <section class="card fl"><div class="hd"><h3>Filters</h3><button class="seg-btn" id="fclear">Clear</button></div>
    <label>Name<input class="field" data-k="q" placeholder="e.g. Allegri" value="${esc(F.q)}"></label>
    <label>Points per game<div class="pair">${num("ppg_min", "min", .1)}<span>to</span>${num("ppg_max", "max", .1)}</div></label>
    <label>At least this many matches<div class="pair">${num("matches_min", "20")}</div></label>
    <label>Last managed in year<div class="pair">${num("last_from", "from")}<span>to</span>${num("last_to", "to")}</div></label>
    <div class="chips" id="fchips"><button data-set="active">Still working</button><button data-set="5">Last 5 years</button><button data-set="10">Last 10 years</button></div>
    <label>Age<div class="pair">${num("age_min", "min")}<span>to</span>${num("age_max", "max")}</div>
      <select class="field" data-k="age_basis"><option value="first" ${F.age_basis === "first" ? "selected" : ""}>at first match in the data</option><option value="now" ${F.age_basis === "now" ? "selected" : ""}>today</option><option value="last" ${F.age_basis === "last" ? "selected" : ""}>at last match</option></select></label>
    <label>Nationality<input class="field" data-k="nationality" placeholder="e.g. Italy" value="${esc(F.nationality)}"></label>
    <label>Has managed club<input class="field" data-k="club" placeholder="e.g. Chelsea" value="${esc(F.club)}"></label>
    <label>Worked in country<select class="field" data-k="country"><option value="">Any</option>${S.meta.countries.map(c => `<option ${F.country === c ? "selected" : ""}>${esc(c)}</option>`).join("")}</select></label>
    <label>Longest spell at one club (years)<div class="pair">${num("spell_min", "at least", .5)}</div></label>
    <label>Trophies in that spell<div class="pair">${num("titles_min", "at least")}</div></label>
    <label title="League points per game minus what the pre-match betting odds expected. Only matches that have odds (football-data.co.uk, mostly 2000 onwards).">Points vs the odds, per game<div class="pair">${num("vs_odds_min", "at least, e.g. 0.1", 0.05)}<span>over</span>${num("odds_min", "min. matches")}</div></label>
    <label title="Career points per game above the club's pre-season expectation, shrunk towards average (see Rankings).">Points vs expectation, per game<div class="pair">${num("exp_min", "at least, e.g. 0.1", 0.05)}</div></label>
    <h4 class="fsub">Players and signings <small>top European leagues from 2012-13 (Transfermarkt)</small></h4>
    <label title="Signings with a fee, made while he was in charge (from 30 days before his first game)">Paid signings<div class="pair">${num("signings_min", "at least")}</div></label>
    <label title="How his signings' market value moved in the year after they arrived, compared with signings of the same year, age and price. 0% = typical. Needs 5 signings with a value a year later; small samples are pulled towards 0.">Signings' value after a year, vs typical (%)<div class="pair">${num("value_add_min", "at least, e.g. 10", 5)}</div></label>
    <label title="Players given their first senior game at 21 or under (not bought for a fee)">Youth debuts<div class="pair">${num("debuts_min", "at least")}<span>or per 38 games</span>${num("debut_rate_min", "e.g. 2", 0.5)}</div></label>
    <label title="Share of minutes played by under-21s in his line-ups (needs 20 games with line-ups)">Under-21 minutes (%)<div class="pair">${num("u21_min", "at least, e.g. 10")}</div></label>
    <label title="Average age of the players he picks, weighted by minutes">Age of players he uses<div class="pair">${num("age_used_min", "from", .5)}<span>to</span>${num("age_used_max", "to", .5)}</div></label>
    <label class="chk"><input type="checkbox" data-k="top" ${F.top ? "checked" : ""}> Has managed in a top flight</label>
    <label class="chk"><input type="checkbox" data-k="has_dob" ${F.has_dob ? "checked" : ""}> Birth date known</label>
    <div class="note">Uses the attribution level chosen at the top. The data starts in 1990, so "age at first match" can be later than the age at the real start of a career. Trophies: league titles are derived from results; cup and European winners are only as complete as the source lists (see the manager page). "Age today" comes from the birth date and does not know if a manager has died. Ages marked ~ come from a birth date known only to the month or year.</div></section>
  <section class="card"><div class="hd"><h3 id="fcount">Managers</h3><div class="sortbox"><select class="field sm" data-k="sort">${[["matches", "Matches"], ["ppg", "Points per game"], ["win", "Win rate"], ["last", "Last managed"], ["first", "First managed"], ["age", "Age"], ["spell", "Longest spell"], ["titles", "Trophies"], ["odds", "Points vs odds"], ["exp", "Vs expectation"], ["signings", "Paid signings"], ["fees", "Fees (2025 money)"], ["value_add", "Signings' value vs typical"], ["debuts", "Youth debuts"], ["debut_rate", "Youth debuts per 38 games"], ["u21", "Under-21 minutes"], ["age_used", "Age of players used"], ["name", "Name"]].map(([k, l]) => `<option value="${k}" ${F.sort === k ? "selected" : ""}>${l}</option>`).join("")}</select><button class="seg-btn" id="fdir">${F.dir === "desc" ? "High to low" : "Low to high"}</button></div></div>
    <div class="tw"><table class="ft"><thead><tr><th>Manager</th><th class="r" title="Age today, from the birth date (year of birth below). Does not account for managers who have died.">Age</th><th title="Longest time at one club, from appointment to departure (or last attributed match when the end is unknown), and trophies won there in that spell: league titles derived from results, plus cups and European trophies where they are in the data">Longest spell</th><th class="r" title="Career points per game above pre-season expectation, shrunk (see Rankings). Below: points per game against the betting odds, where odds exist.">vs exp.</th><th class="r" title="His signings' market value a year after arriving, vs typical signings of the same year, age and price (5+ signings). Hover a value for the count.">Signings</th><th class="r" title="Youth debuts given (first senior game at 21 or under), and per 38 games since 2012-13">Debuts</th><th>Last club</th><th class="r">Matches</th><th class="r">Pts/game</th></tr></thead><tbody id="frows"><tr><td colspan="9" class="empty">Loading...</td></tr></tbody></table></div></section></div>`;
  const run = async () => {
    const p = new URLSearchParams({ levels: S.levels, limit: 300 }); Object.entries(F).forEach(([k, v]) => { if (v !== "" && v !== false && v != null) p.set(k, v); });
    const d = await api("/api/finder?" + p); $("#fcount").textContent = `${fmt(d.total)} managers` + (d.shown < d.total ? ` (showing ${d.shown})` : "");
    $("#frows").innerHTML = d.rows.map(r => `<tr class="link" data-id="${r.manager_id}"><td><div class="nm">${avatar(r.name, r.photo)}<div><b>${esc(r.name)}</b><small>${r.first.slice(0, 4)}-${r.last.slice(0, 4)} · ${r.clubs} club${r.clubs > 1 ? "s" : ""}${r.nationality ? " · " + esc(r.nationality) : ""}</small></div></div></td><td class="r"><b>${ageTxt(r.age_now, r.approx)}</b>${r.born ? `<small class="sub">${r.born.slice(0, 4)}</small>` : ""}</td><td title="${esc(r.title_text || "")}">${r.spell_years != null ? `<b>${r.spell_years} yrs</b>${r.titles ? ` <span class="tro">${r.titles} trophy${r.titles > 1 ? "s" : ""}</span>`.replace("trophys", "trophies") : ""}<small class="sub ell">${esc(r.spell_club)} ${r.spell_from}-${r.spell_to}</small>` : `<span class="cap">-</span>`}</td><td class="r">${r.exp_est != null ? `<span class="vo ${r.exp_est >= 0 ? "up" : "dn"}">${sgn(r.exp_est)}</span>` : `<span class="cap">-</span>`}${r.vs_odds != null && r.odds_matches ? `<small class="sub" title="vs the betting odds, ${r.odds_matches} matches">${sgn(r.vs_odds)} odds</small>` : ""}</td><td class="r" title="${r.sign_n ? `${r.sign_n} signings with a value a year later; ${r.paid_signings || 0} paid` : ""}">${r.value_add != null ? `<span class="vo ${r.value_add >= 0 ? "up" : "dn"}">${r.value_add >= 0 ? "+" : "−"}${Math.abs(r.value_add).toFixed(0)}%</span>` : `<span class="cap">-</span>`}</td><td class="r">${r.debuts ? `${r.debuts}${r.debuts_per38 != null ? `<small class="sub">${r.debuts_per38.toFixed(1)}/38</small>` : ""}` : `<span class="cap">${r.debuts === 0 ? "0" : "-"}</span>`}</td><td><span class="ell1">${esc(r.last_club || "")}</span><small class="sub">${r.last.slice(0, 4)}</small></td><td class="r">${fmt(r.matches)}</td><td class="r">${r.ppg.toFixed(2)}<small class="sub">${r.win.toFixed(0)}% wins</small></td></tr>`).join("") || `<tr><td colspan="9" class="empty">No manager fits these filters. Widen the points range, lower the match minimum, or loosen the player filters (they only cover the top European leagues from 2012-13).</td></tr>`;
  };
  let t; const later = () => { clearTimeout(t); t = setTimeout(run, 250); };
  view.querySelector(".fl").addEventListener("input", e => { const k = e.target.dataset.k; if (!k) return; F[k] = e.target.type === "checkbox" ? e.target.checked : e.target.value; later(); });
  $("#fclear").onclick = () => { S.finder = null; finderPage(); };
  $("#fdir").onclick = () => { F.dir = F.dir === "desc" ? "asc" : "desc"; $("#fdir").textContent = F.dir === "desc" ? "High to low" : "Low to high"; run(); };
  view.querySelector("select[data-k=sort]").onchange = e => { F.sort = e.target.value; run(); };
  $("#fchips").onclick = e => { const k = e.target.dataset.set; if (!k) return; const yr = S.meta.seasons[1]; if (k === "active") { F.active = true; F.last_from = ""; } else { F.active = false; F.last_from = yr - +k; } F.last_to = ""; finderPage(); };
  $("#frows").onclick = e => { const tr = e.target.closest("tr[data-id]"); if (tr) location.hash = "#/manager/" + tr.dataset.id; };
  run();
}

async function managerPage(id) {
  const d = await api(`/api/manager/${id}?levels=${S.levels}`), i = d.info, s = d.stats;
  const bio = [i.dob ? `Born ${i.dob}${d.dob_approx ? " (month or year only)" : ""}` : null, i.age_today != null ? `${ageTxt(i.age_today, d.dob_approx)} years old today` : null, i.age_at_first != null ? `age ${i.age_at_first} at first attributed match` : null, i.nationality ? esc(i.nationality) : null].filter(Boolean).join(" · ") || "No birth date or nationality on record yet";
  const seasons = d.by_season.map(r => ({ season: r.season, ppg: +r.ppg.toFixed(2), n: r.matches }));
  view.innerHTML = `<a class="cap" href="#/managers">Back to managers</a>
  <div class="hero" style="margin-top:14px"><div class="ph"><span>${esc(initials(i.name))}</span>${i.photo ? `<img src="${esc(thumb(i.photo, 320))}" alt="" onerror="this.remove()">` : ""}</div>
    <div><h1>${esc(i.name)}</h1><p>${bio}</p>${i.photo ? `<div class="cr"><a href="${esc(i.photo_page)}" target="_blank" rel="noopener">Photo: Wikimedia Commons</a> (licence on file page)</div>` : ""}${i.wikidata ? `<div class="cr"><a href="https://www.wikidata.org/wiki/${esc(i.wikidata)}" target="_blank" rel="noopener">Wikidata ${esc(i.wikidata)}</a></div>` : ""}</div></div>
  ${s.matches ? `<div class="pill-stats"><div class="ps"><span>Matches</span><b>${fmt(s.matches)}</b></div><div class="ps y"><span>W-D-L</span><b>${s.wins}-${s.draws}-${s.losses}</b></div><div class="ps"><span>Win rate</span><b>${s.win_pct.toFixed(1)}%</b></div><div class="ps y"><span>Points per game</span><b>${s.ppg.toFixed(2)}</b></div><div class="ps"><span>Goals for-against</span><b>${s.goals_for}-${s.goals_against}</b></div>${s.odds_matches ? `<div class="ps" title="Points per game minus the points the pre-match betting odds expected, over ${s.odds_matches} league matches with odds (football-data.co.uk)."><span>vs odds</span><b>${s.vs_odds >= 0 ? "+" : ""}${s.vs_odds.toFixed(2)}</b></div>` : ""}</div>
  <div class="note" style="margin:-6px 0 18px">${esc(d.reliability)}${s.odds_matches ? ` · against the odds: ${s.ppg_odds.toFixed(2)} pts/game where ${s.xppg.toFixed(2)} was expected (${fmt(s.odds_matches)} matches with odds)` : ""}</div>` : `<div class="warn">${esc(d.reliability)}</div>`}
  <div class="grid" style="grid-template-columns:1.4fr 1fr">
    <section class="card"><div class="hd"><h3>Points per game by season</h3></div><div id="pc"></div></section>
    <section class="card"><div class="hd"><h3>Clubs</h3></div><table><tr><th>Club</th><th class="r">Matches</th><th class="r">Pts/game</th><th class="r">Win %</th><th class="r" title="Points per game minus what the pre-match odds expected (matches with odds only)">vs odds</th></tr>${d.by_club.map(c => `<tr><td>${esc(c.club)}</td><td class="r">${c.matches}</td><td class="r">${c.ppg.toFixed(2)}</td><td class="r">${c.win_pct.toFixed(0)}%</td><td class="r">${vsOdds(c)}</td></tr>`).join("") || `<tr><td colspan=5 class="empty">No attributed matches.</td></tr>`}</table></section>
  </div>
  ${d.club_seasons.length ? `<section class="card" style="margin-top:20px"><div class="hd"><h3>Seasons</h3><span class="cap">open one for the full season page</span></div><table><tr><th>Season</th><th>Club</th><th class="r">Matches</th><th class="r">Pts/game</th></tr>${d.club_seasons.map(r => `<tr><td><a href="#/club/${r.club_id}/season/${r.season}">${r.season}-${String(r.season + 1).slice(2)}</a></td><td>${esc(r.club)}</td><td class="r">${r.matches}</td><td class="r">${r.ppg.toFixed(2)}</td></tr>`).join("")}</table></section>` : ""}
  ${d.trophies.length ? `<section class="card" style="margin-top:20px"><div class="hd"><h3>Trophies</h3><span class="cap">${d.trophies.length}</span></div><table><tr><th>Season</th><th>Competition</th><th>Club</th></tr>${d.trophies.map(t => `<tr><td>${t.season}-${String(t.season + 1).slice(2)}</td><td>${esc(t.competition)}</td><td>${esc(t.club)}</td></tr>`).join("")}</table><div class="note">League titles are derived from results. Cup and European winners come from match data and Wikipedia finals lists, matched to the manager by appointment dates.</div></section>` : ""}
  ${d.cups.length ? `<section class="card" style="margin-top:20px"><div class="hd"><h3>Cups and Europe</h3></div><table><tr><th>Competition</th><th class="r">Seasons</th><th class="r">Matches</th><th class="r">W-D-L</th><th class="r">Win %</th></tr>${d.cups.map(c => `<tr><td>${esc(c.competition)}</td><td class="r">${c.first === c.last ? c.first : c.first + "-" + c.last}</td><td class="r">${c.matches}</td><td class="r">${c.wins}-${c.draws}-${c.losses}</td><td class="r">${c.win}</td></tr>`).join("")}</table><div class="note">Score after extra time; a shoot-out counts as a draw. Cup match data exists only for the seasons the free source covers (European Cup from 2011-12, Europa League 2020-21, Conference League 2021-22, FA Cup and EFL Cup 2018-19, Coppa Italia 2020-21).</div></section>` : ""}
  <div id="mres"></div>
  <div id="mpl"></div>
  <section class="card" style="margin-top:20px"><div class="hd"><h3>Appointments on record</h3></div><table><tr><th>Club</th><th>From</th><th class="r">Age at start</th><th>To</th><th class="r">Age at end</th><th>Role</th><th>Confidence</th><th>Source</th></tr>${d.appointments.map(a => `<tr><td>${esc(a.club)}</td><td>${a.start ? apDate(a.start, a.start_prec) : "n/a"}</td><td class="r">${ageTxt(a.age_start, d.dob_approx)}</td><td>${a.end ? apDate(a.end, a.end_prec) : "open"}</td><td class="r">${a.end ? ageTxt(a.age_end, d.dob_approx) : ""}</td><td>${esc(a.role || "")}</td><td>${esc(a.confidence || "")}</td><td>${esc(a.source || "")}</td></tr>`).join("")}</table></section>`;
  areaChart($("#pc"), seasons, [{ k: "ppg", c: "#c9a7f2" }], { yMax: 3, unit: " pts", height: 260, xLabel: x => `${x}-${String(x + 1).slice(2)}` });
  managerResearch(id); managerPlayers(id);
}

async function clubsPage() {
  let lim = 120, seq = 0;
  view.innerHTML = `<div class="hero"><div><h1>Clubs</h1><p>Every club with matches in the data. Open one for its managers, seasons and squads.</p></div></div><div class="toolbar"><select class="field" id="cc"><option value="">All countries</option>${S.meta.countries.map(c => `<option ${c === S.country && S.country !== "All" ? "selected" : ""}>${esc(c)}</option>`).join("")}</select><input class="field" id="cq" placeholder="Search clubs" style="min-width:260px"><div class="seg" id="csort"><button data-k="matches" class="on">Most matches</button><button data-k="name">A to Z</button></div><span class="cap" id="ccount"></span></div><div class="cards" id="cl"><div class="loading">Loading...</div></div><div class="morebar"><button class="pill" id="cmore" style="display:none">Show more</button></div>`;
  let sort = "matches";
  const run = async () => { const my = ++seq; const d = await api(`/api/clubs?country=${encodeURIComponent($("#cc").value)}&q=${encodeURIComponent($("#cq").value)}&sort=${sort}&limit=${lim + 1}`); if (my !== seq) return;
    const more = d.length > lim, rows = d.slice(0, lim);
    $("#cl").innerHTML = rows.map(c => `<a class="row" href="#/club/${c.club_id}"><div class="av">${esc(clubInitials(c.name))}</div><div class="m"><b>${esc(c.name)}</b><small>${FLAG[c.country] || ""} ${esc(c.country || "")}</small></div><div class="num">${fmt(c.matches)}</div></a>`).join("") || `<div class="empty">No clubs found. Accents are optional.</div>`;
    $("#ccount").textContent = rows.length ? `${fmt(rows.length)}${more ? "+" : ""} club${rows.length === 1 ? "" : "s"}; the number is matches in the data` : ""; $("#cmore").style.display = more ? "" : "none"; };
  $("#csort").onclick = e => { const k = e.target.dataset.k; if (!k) return; sort = k; lim = 120; $("#csort").querySelectorAll("button").forEach(x => x.classList.toggle("on", x.dataset.k === k)); run(); };
  $("#cmore").onclick = () => { lim += 120; run(); };
  let t; $("#cc").onchange = () => { lim = 120; run(); }; $("#cq").oninput = () => { clearTimeout(t); t = setTimeout(() => { lim = 120; run(); }, 220); }; run();
}

async function clubPage(id) {
  const d = await api(`/api/club/${id}?levels=${S.levels}`), i = d.info;
  const yr = m => m.first.slice(0, 4) === m.last.slice(0, 4) ? m.first.slice(0, 4) : `${m.first.slice(0, 4)}-${m.last.slice(0, 4)}`;
  view.innerHTML = `<a class="cap" href="#/clubs">Back to clubs</a>
  <div class="hero" style="margin-top:14px"><div class="ph">${esc(clubInitials(i.name))}</div><div><h1>${esc(i.name)}</h1><p>${FLAG[i.country] || ""} ${esc(i.country || "")}${i.founded ? ` · founded ${i.founded}` : ""}</p></div><div class="seasonnav"><a class="pill" href="#/hire/${i.club_id}">Simulate a hire</a></div></div>
  <div class="grid club-grid">
    <div class="stack">
      <section class="card"><div class="hd"><h3>Points per game by season</h3></div><div id="cp"></div></section>
      <div id="cres"></div>
      <section class="card"><div class="hd"><h3>Final league position</h3><div class="seg" id="fseg"><button data-k="position" class="on">In division</button><button data-k="pyramid">Whole pyramid</button></div></div><div id="cf"></div>
        <div class="note">Derived from match results (3 points for a win from the season it was introduced), not copied from a source. Seasons with split or play-off formats are left out rather than guessed. Position 1 is at the top. In division counts each division from 1; whole pyramid ranks the club among all clubs in that country's derived divisions.</div></section>
    </div>
    <section class="card tl"><div class="hd"><h3>Managers</h3><span class="cap">${d.managers.length}, latest first</span></div><div class="list">${d.managers.map(m => `<a class="row" href="#/manager/${m.manager_id}"><div class="av">${esc(initials(m.name))}</div><div class="m"><b>${esc(m.name)}</b><small>${yr(m)} · ${m.age != null ? "age " + ageTxt(m.age, m.approx) + " at start · " : ""}${m.ppg} ppg</small></div><div class="num">${m.matches}</div></a>`).join("") || `<div class="empty">No managers at this level.</div>`}</div></section>
  </div>
  <section class="card" style="margin-top:20px"><div class="hd"><h3>Seasons</h3></div><table><tr><th>Season</th><th>Tier</th><th class="r">Played</th><th class="r">W-D-L</th><th class="r">Pts/game</th><th class="r">Manager known</th></tr>${d.seasons.slice().reverse().map(r => `<tr><td><a href="#/club/${i.club_id}/season/${r.season}">${r.season}-${String(r.season + 1).slice(2)}</a></td><td>${r.tier}</td><td class="r">${r.played}</td><td class="r">${r.wins}-${r.draws}-${r.losses}</td><td class="r">${r.played ? ((3 * r.wins + r.draws) / r.played).toFixed(2) : "-"}</td><td class="r">${r.cover}%</td></tr>`).join("")}</table></section>`;
  areaChart($("#cp"), d.seasons.map(r => ({ season: r.season, ppg: r.ppg })), [{ k: "ppg", c: "#f3d977" }], { yMax: 3, unit: " pts", height: 260, xLabel: x => `'${String(x).slice(2)}` });
  let mode = "position"; const draw = () => finishChart($("#cf"), d.finishes, mode, i.club_id); draw();
  $("#fseg").onclick = e => { const k = e.target.dataset.k; if (!k) return; mode = k; document.querySelectorAll("#fseg button").forEach(b => b.classList.toggle("on", b.dataset.k === k)); draw(); };
  clubResearch(id);
}


/* ---------- club season page ---------- */
const MGRC = ["#c9a7f2", "#f3d977", "#5fd9f7", "#7be8a8", "#f08a80", "#f5a97f", "#a6b8ff", "#e8a0d8"];
const ordn = n => n + (["th", "st", "nd", "rd"][(n % 100 > 10 && n % 100 < 14) ? 0 : Math.min(n % 10, 4) % 4] || "th");
function seasonChart(el, prog, changes, mgrs, nClubs) {
  if (!prog.length) { el.innerHTML = `<div class="empty">No league matches stored for this season.</div>`; return; }
  const W = 820, H = 340, pl = 40, pr = 16, pt = 26, pb = 34, N = prog.length, top = Math.max(4, nClubs || Math.max(...prog.map(r => r.position)));
  const x = g => pl + (N === 1 ? (W - pl - pr) / 2 : (g - 1) / (N - 1) * (W - pl - pr)), y = v => pt + (v - 1) / (top - 1) * (H - pt - pb);
  const col = new Map(); mgrs.forEach((m, i) => col.set(m.name, MGRC[i % MGRC.length]));
  const segs = []; prog.forEach(r => { const k = r.manager || null, last = segs[segs.length - 1]; if (last && last.k === k) last.to = r.g; else segs.push({ k, from: r.g, to: r.g }); });
  const half = N === 1 ? 20 : (W - pl - pr) / (N - 1) / 2;
  const bands = segs.map(s => `<rect x="${x(s.from) - half}" y="${pt - 8}" width="${x(s.to) - x(s.from) + 2 * half}" height="${H - pt - pb + 8}" fill="${s.k ? col.get(s.k) : "#ffffff"}" opacity="${s.k ? .09 : .03}"/>`).join("");
  const tk = top > 20 ? 5 : top > 10 ? 4 : 2, ticks = [1, ...Array.from({ length: Math.floor(top / tk) }, (_, i) => (i + 1) * tk)].filter((v, i, a) => a.indexOf(v) === i && v <= top);
  const grid = ticks.map(v => `<line x1="${pl}" x2="${W - pr}" y1="${y(v)}" y2="${y(v)}" stroke="#ffffff10"/><text x="${pl - 8}" y="${y(v) + 4}" text-anchor="end" fill="#8c8b98" font-size="12">${v}</text>`).join("");
  const step = Math.max(1, Math.ceil(N / 12)), xt = prog.map(r => r.g % step === 0 || r.g === 1 ? `<text x="${x(r.g)}" y="${H - 10}" text-anchor="middle" fill="#8c8b98" font-size="12">${r.g}</text>` : "").join("");
  const line = `<path d="${prog.map((r, i) => `${i ? "L" : "M"}${x(r.g)},${y(r.position)}`).join(" ")}" fill="none" stroke="#ffffffb0" stroke-width="2" stroke-linejoin="round"/>`;
  const dots = prog.map(r => `<circle cx="${x(r.g)}" cy="${y(r.position)}" r="${N > 30 ? 3.2 : 4.5}" fill="${r.manager ? col.get(r.manager) : "#8c8b98"}"/>`).join("");
  const marks = changes.map(c => `<line x1="${x(c.g) - half}" x2="${x(c.g) - half}" y1="${pt - 8}" y2="${H - pb}" stroke="#fff" stroke-dasharray="4 4" opacity=".55"/><text x="${x(c.g) - half + 5}" y="${pt - 12}" fill="#fff" font-size="11" opacity=".85">${esc(c.to.split(" ").slice(-1)[0])} arrives</text>`).join("");
  el.innerHTML = `<div style="position:relative"><svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="League position after each match">${bands}${grid}${marks}${line}${dots}${xt}
    <circle id="sh" r="8" fill="none" stroke="#fff" stroke-width="2" style="display:none"/><rect id="sr" x="${pl}" y="${pt - 8}" width="${W - pl - pr}" height="${H - pt - pb + 8}" fill="transparent"/></svg><div class="tt" id="stt" style="display:none"></div></div>
    <div class="legend">${mgrs.map(m => `<span><i style="background:${col.get(m.name)}"></i>${esc(m.name)}</span>`).join("")}<span class="cap">Dashed line: change of manager. The x axis is the club's match number; position is the table after every club's k-th match.</span></div>`;
  const svg = el.querySelector("svg"), tt = el.querySelector("#stt"), sh = el.querySelector("#sh");
  svg.querySelector("#sr").addEventListener("mousemove", e => {
    const b = svg.getBoundingClientRect(), px = (e.clientX - b.left) / b.width * W, g = Math.max(1, Math.min(N, Math.round((px - pl) / ((W - pl - pr) / Math.max(1, N - 1))) + 1)), r = prog[g - 1];
    sh.style.display = ""; sh.setAttribute("cx", x(g)); sh.setAttribute("cy", y(r.position));
    tt.style.display = ""; tt.style.left = (x(g) / W * b.width) + "px"; tt.style.top = (y(r.position) / H * b.height) + "px";
    tt.innerHTML = `<b>Match ${g}</b> &nbsp;${r.date}<br>${r.home ? "vs" : "at"} ${esc(r.opponent || "")} ${r.score} (${r.result})<br>${ordn(r.position)} in the table, ${r.points} pts${r.manager ? `<br>${esc(r.manager)}` : ""}`;
  });
  svg.addEventListener("mouseleave", () => { sh.style.display = "none"; tt.style.display = "none"; });
}

async function seasonPage(cid, yr) {
  const d = await api(`/api/club/${cid}/season/${yr}?levels=${S.levels}`), i = d.info, L = d.league, F = L && L.final;
  const res = r => `<span class="wdl ${r === "W" ? "w" : r === "L" ? "l" : "d"}">${r}</span>`;
  const comps = [...new Set(d.games.map(g => g.competition))];
  view.innerHTML = `<a class="cap" href="#/club/${cid}">Back to ${esc(i.name)}</a>
  <div class="hero" style="margin-top:14px"><div class="ph">${esc(clubInitials(i.name))}</div>
    <div><h1>${esc(i.name)} ${esc(i.label)}</h1><p>${L ? esc(lgName(L.country, L.tier)) : "Cup and European matches only"}${d.competitions.length ? `, plus ${d.competitions.map(c => esc(c.competition)).join(", ")}` : ""}</p></div>
    <div class="seasonnav">${i.prev != null ? `<a class="pill" href="#/club/${cid}/season/${i.prev}">${i.prev}-${String(i.prev + 1).slice(2)}</a>` : ""}${i.next != null ? `<a class="pill" href="#/club/${cid}/season/${i.next}">${i.next}-${String(i.next + 1).slice(2)}</a>` : ""}</div></div>
  ${L ? `<div class="pill-stats"><div class="ps"><span>W-D-L</span><b>${L.wins}-${L.draws}-${L.losses}</b></div><div class="ps"><span>Pts/game</span><b>${L.ppg.toFixed(2)}</b></div><div class="ps"><span>Goals</span><b>${L.gf}-${L.ga}</b></div>${L.odds_matches ? `<div class="ps" title="Points per game minus what the pre-match betting odds expected (${L.odds_matches} matches with odds)"><span>vs odds</span><b>${L.vs_odds >= 0 ? "+" : ""}${L.vs_odds.toFixed(2)}</b></div>` : ""}${F && F.movement ? `<div class="ps"><span>Movement</span><b>${esc(F.movement)}</b></div>` : ""}</div>` : ""}
  <div id="sres"></div>
  ${d.trophies.length ? `<div class="note" style="margin:0 0 14px">Trophies: ${d.trophies.map(t => `<b>${esc(t.competition)}</b>${t.manager ? ` (${esc(t.manager)})` : ""}`).join(", ")}</div>` : ""}
  ${L ? `<section class="card" style="margin-top:6px"><div class="hd"><h3>League position, match by match</h3><span class="cap" title="Built from match results only: official points deductions and tie-break rules are not included">${L.complete ? `${L.n_clubs} clubs; from results only, approximate` : "incomplete table: positions are approximate"}</span></div><div id="sc"></div></section>` : ""}
  <div class="grid" style="grid-template-columns:1fr 1fr;margin-top:20px">
    <section class="card"><div class="hd"><h3>Managers this season</h3></div>${d.managers.length ? `<table><tr><th>Manager</th><th>From</th><th>To</th><th class="r">Matches</th><th class="r">W-D-L</th><th class="r" title="League points per game minus what the pre-match odds expected">vs odds</th><th title="For managers who took over mid-season: where the club would rank in the league counting only matches during this manager's spell.">Table since arrival</th></tr>${d.managers.map(m => `<tr><td><a href="#/manager/${m.manager_id}">${esc(m.name)}</a></td><td>${m.first}</td><td>${m.last}</td><td class="r">${m.matches}</td><td class="r">${m.wins}-${m.draws}-${m.losses}</td><td class="r">${vsOdds(m)}</td><td>${m.since ? `<details><summary><b>${ordn(m.since.position)}</b> of ${m.since.n_clubs} · ${m.since.points} pts in ${m.since.played} (${m.since.ppg} ppg)</summary><table class="mini"><tr><th>#</th><th>Club</th><th class="r">P</th><th class="r">GD</th><th class="r">Pts</th></tr>${m.since.table.map(x => `<tr${x.me ? ' style="font-weight:700"' : ""}><td>${x.pos}</td><td>${esc(x.club)}</td><td class="r">${x.played}</td><td class="r">${x.gd}</td><td class="r">${x.points}</td></tr>`).join("")}</table><div class="cap">Only matches from ${m.since.since} to ${m.since.until} (this manager's spell).</div></details>` : "-"}</td></tr>`).join("")}</table>` : `<div class="empty">No attributed manager at this confidence level.</div>`}</section>
    <section class="card"><div class="hd"><h3>Cups and Europe</h3></div>${d.competitions.length ? d.competitions.map(c => `<div class="cupbox"><div class="cuphd"><b>${esc(c.competition)}</b><span>${c.matches} match${c.matches === 1 ? "" : "es"} · ${c.wins}-${c.draws}-${c.losses}</span>${c.comp_id != null ? `<a class="pill" href="#/competition/${c.comp_id}/${i.season}?club=${cid}">Bracket</a>` : ""}</div>${c.ladder ? ladder(c.ladder) : `<div class="cap">Last round played: ${esc(c.last_round || "n/a")}</div>`}</div>`).join("") + `<div class="note">Only seasons present in the cup data are listed.</div>` : `<div class="empty">No cup or European matches stored for this club in this season.</div>`}</section>
  </div>
  <div id="squad"></div>
  <section class="card" style="margin-top:20px"><div class="hd"><h3>Matches</h3><select class="field" id="gf"><option value="">All competitions</option>${comps.map(c => `<option>${esc(c)}</option>`).join("")}</select></div><div id="gl"></div></section>`;
  if (L) seasonChart($("#sc"), d.progression, d.changes, d.managers, L.n_clubs);
  seasonResearch(cid, yr); squadSection(cid, yr);
  const list = () => { const f = $("#gf").value; $("#gl").innerHTML = `<table><tr><th>Date</th><th>Competition</th><th>Round</th><th>H/A</th><th>Opponent</th><th class="r">Score</th><th></th><th>Manager</th></tr>${d.games.filter(g => !f || g.competition === f).map(g => `<tr><td>${g.date}</td><td>${esc(g.competition)}</td><td>${esc(g.round || "")}</td><td>${g.home ? "H" : "A"}</td><td>${esc(g.opponent)}</td><td class="r">${g.gf}-${g.ga}${g.status && g.status.includes("pens") ? ` <small>(${esc(g.status.split(", ")[1] || "")})</small>` : ""}${g.status && g.status.includes("shoot-out goals") ? ` <small title="${esc(g.status)}">*</small>` : ""}</td><td>${res(g.res)}</td><td>${esc(g.manager || "")}</td></tr>`).join("")}</table>`; };
  $("#gf").onchange = list; list();
}


/* ---------- odds ---------- */
const vsOdds = (o, long) => o && o.odds_matches ? `<span class="vo ${o.vs_odds >= 0 ? "up" : "dn"}" title="${o.odds_matches} matches with pre-match odds${o.ppg_odds != null ? `: ${o.ppg_odds.toFixed(2)} pts/game against ${o.xppg.toFixed(2)} expected by the bookmakers` : ""}">${o.vs_odds >= 0 ? "+" : ""}${o.vs_odds.toFixed(2)}${long ? " pts/game vs odds" : ""}</span>` : `<span class="cap">-</span>`;

/* ---------- competitions ---------- */
const ctypeName = { continental: "European", domestic_cup: "Domestic cup", league_cup: "League cup", super_cup: "Super cup", league: "League" };
function ladder(l) {
  const out = l.status === "out", win = l.status === "winner";
  return `<div class="ladder">${l.labels.map((t, k) => {
    const pl = !l.played || l.played.includes(k);
    const cls = k < l.index ? (pl ? "done" : "skip") : k === l.index ? (out ? "out" : win ? "win" : "here") : "todo";
    return `<div class="step ${cls}" title="${esc(k === l.index ? l.text : t)}"><i></i><span>${esc(t)}</span></div>`;
  }).join("")}</div><div class="cap" style="margin-top:2px">${esc(l.text)}${l.played && l.played[0] > 0 ? ` <span class="cap">(entered in ${esc(l.labels[l.played[0]])})</span>` : ""}</div>`;
}

function bracketSvg(res, club) {
  const R = res.rounds, N = res.nodes; if (!N.length) return "";
  const colW = 196, bw = 168, sh = 48, top = 34, bh = 40;
  const W = R.length * colW + 20, H = Math.max(1, res.slots) * sh + top + 20, byId = new Map(N.map(n => [n.id, n]));
  const X = n => 10 + n.round * colW, Y = n => top + n.y * sh;
  const mine = new Set(N.filter(n => n.teams.some(t => t.club_id === club)).map(n => n.id));
  let g = "";
  N.forEach(n => { if (n.parent == null) return; const p = byId.get(n.parent), x1 = X(n) + bw, y1 = Y(n) + bh / 2, x2 = X(p), y2 = Y(p) + bh / 2, xm = x1 + (x2 - x1) / 2, on = mine.has(n.id) && mine.has(p.id);
    g += `<path d="M${x1} ${y1}H${xm}V${y2}H${x2}" class="ln${on ? " on" : ""}"/>`; });
  const hdr = R.map((r, k) => `<text x="${10 + k * colW}" y="18" class="rh">${esc(r.label)}</text>`).join("");
  const flagged = n => n.legs.some(l => (l.status || "").includes("shoot-out goals"));
  N.forEach(n => {
    const x = X(n), y = Y(n), tip = n.legs.map(l => `${l.date}  ${l.home} ${l.hs}-${l.as_} ${l.away}${l.status && l.status !== "FT" ? " (" + l.status + ")" : ""}`).join("\n");
    g += `<g class="tie${mine.has(n.id) ? " mine" : ""}"><title>${esc(tip)}</title><rect x="${x}" y="${y}" width="${bw}" height="${bh}" rx="9"/>`;
    n.teams.forEach((t, k) => {
      const ty = y + 14 + k * 19, me = t.club_id === club, nm = t.name.length > 19 ? t.name.slice(0, 18) + "…" : t.name;
      if (me) g += `<rect x="${x + 1}" y="${y + k * 20 + 1}" width="${bw - 2}" height="18" rx="7" class="me"/>`;
      g += `<text x="${x + 10}" y="${ty}" class="tn ${t.win === true ? "w" : t.win === false ? "l" : ""}">${esc(nm)}</text><text x="${x + bw - 10}" y="${ty}" text-anchor="end" class="tg ${t.win === true ? "w" : t.win === false ? "l" : ""}">${t.goals}${t.pens != null ? ` (${t.pens})` : ""}${flagged(n) ? "*" : ""}</text>`;
      if (me && t.win === false) g += `<circle cx="${x + bw + 9}" cy="${y + k * 20 + 10}" r="6" class="out"><title>${esc(t.name)} went out here</title></circle>`;
      if (me && t.win === true && R[n.round].label === "Final") g += `<circle cx="${x + bw + 9}" cy="${y + k * 20 + 10}" r="6" class="champ"><title>${esc(t.name)} won the trophy</title></circle>`;
    });
    g += `</g>`;
  });
  return `<svg class="bracket" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}">${hdr}${g}</svg>`;
}

function groupTables(groups, club) {
  return `<div class="grid" style="grid-template-columns:repeat(auto-fill,minmax(360px,1fr));gap:14px">${groups.map(g => `<section class="card"><div class="hd"><h3>${esc(g.name)}</h3><span class="cap">points, then goal difference</span></div><div class="tw"><table class="mini"><tr><th>#</th><th>Club</th><th class="r">P</th><th class="r">W</th><th class="r">D</th><th class="r">L</th><th class="r">GD</th><th class="r">Pts</th></tr>${g.rows.map(r => `<tr${r.club_id === club ? ' style="font-weight:700;color:var(--lav)"' : ""}><td>${r.pos}</td><td><a href="#/club/${r.club_id}">${esc(r.club)}</a></td><td class="r">${r.p}</td><td class="r">${r.w}</td><td class="r">${r.d}</td><td class="r">${r.l}</td><td class="r">${r.gd}</td><td class="r"><b>${r.pts}</b></td></tr>`).join("")}</table></div></section>`).join("")}</div>`;
}

async function competitionsPage() {
  const d = await api("/api/competitions"); let q = "", t = "all", c = "all", lim = 150;
  view.innerHTML = `<div class="hero"><div><h1>Competitions</h1><p>Winners by season for the European competitions, domestic cups, league cups and top-flight leagues in the data. Search by season (2013 or 2013-14), club, manager or competition.</p></div></div>
  <div class="toolbar"><input class="field" id="cq" placeholder="Search season, club, manager, competition" style="min-width:380px"><label class="chip"><span class="chip-t"><b>Type</b></span><select id="ct"><option value="all">All</option>${Object.entries(ctypeName).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select></label>
  <label class="chip"><span class="chip-t"><b>Competition</b></span><select id="cc"><option value="all">All</option>${d.competitions.map(x => `<option value="${x.comp_id}">${esc(x.name)}${x.country ? " (" + esc(x.country) + ")" : ""}</option>`).join("")}</select></label><span class="cap" id="ccount"></span><span class="cap" id="cscope"></span></div>
  <section class="card"><div class="tw"><table class="ft"><thead><tr><th>Season</th><th>Competition</th><th>Winner</th><th>Manager</th><th title="Matches of that competition season stored in the database. Seasons with no matches only have the winner (Wikipedia finals lists).">Match data</th></tr></thead><tbody id="crows"></tbody></table></div><div id="cmore" style="margin-top:12px"></div></section>`;
  const run = () => {
    const w = q.toLowerCase().trim().split(/\s+/).filter(Boolean);
    const rows = d.rows.filter(r => (t === "all" || r.ctype === t) && (c === "all" || r.comp_id === +c) && w.every(x => (r.label + " " + r.season + " " + r.competition + " " + (r.country || "") + " " + (r.winner || "") + " " + (r.manager || "")).toLowerCase().includes(x)));
    $("#ccount").textContent = `${fmt(rows.length)} seasons`;
    $("#crows").innerHTML = rows.slice(0, lim).map(r => `<tr class="link" data-h="#/competition/${r.comp_id}/${r.season}"><td><b>${esc(r.label)}</b></td><td><a href="#/competition/${r.comp_id}">${esc(r.competition)}</a> <small>${esc(ctypeName[r.ctype] || "")}</small></td><td>${r.winner ? `<a href="#/club/${r.winner_id}">${esc(r.winner)}</a>` : `<span class="cap">not in the data</span>`}</td><td>${r.manager ? `<a href="#/manager/${r.manager_id}">${esc(r.manager)}</a>` : `<span class="cap">-</span>`}</td><td>${r.matches ? `${r.matches} match${r.matches === 1 ? "" : "es"}` : `<span class="cap">winner only</span>`}</td></tr>`).join("") || `<tr><td colspan="5" class="empty">Nothing matches. Try a year, a club or a manager surname.</td></tr>`;
    $("#cmore").innerHTML = rows.length > lim ? `<button class="pill" id="cmb">Show more (${rows.length - lim} left)</button>` : "";
    if ($("#cmb")) $("#cmb").onclick = () => { lim += 200; run(); };
    document.querySelectorAll("#crows tr.link").forEach(tr => tr.onclick = e => { if (e.target.closest("a")) return; location.hash = tr.dataset.h; });
  };
  const fillComps = () => { const list = d.competitions.filter(x => t === "all" || x.ctype === t);
    if (c !== "all" && !list.some(x => x.comp_id === +c)) c = "all";
    $("#cc").innerHTML = `<option value="all">All${t === "all" ? "" : " " + esc((ctypeName[t] || "").toLowerCase()) + "s"}</option>` + list.map(x => `<option value="${x.comp_id}" ${+c === x.comp_id ? "selected" : ""}>${esc(x.name)}${x.country && x.ctype !== "league" ? " (" + esc(x.country) + ")" : ""}</option>`).join(""); };
  const scope = () => { const on = t !== "all" || c !== "all"; const plural = { continental: "European competitions", domestic_cup: "domestic cups", league_cup: "league cups", super_cup: "super cups", league: "leagues" };
    $("#cscope").innerHTML = on ? `Showing ${c !== "all" ? esc(d.competitions.find(x => x.comp_id === +c)?.name || "") : esc(plural[t] || ctypeName[t] || "")} only <button class="linkbtn" id="cclr">Show all competitions</button>` : "";
    if ($("#cclr")) $("#cclr").onclick = () => { t = "all"; c = "all"; $("#ct").value = "all"; fillComps(); scope(); lim = 150; run(); }; };
  $("#cq").oninput = e => { q = e.target.value; lim = 150; run(); };
  $("#ct").onchange = e => { t = e.target.value; fillComps(); scope(); lim = 150; run(); };
  $("#cc").onchange = e => { c = e.target.value; if (c !== "all") { const k = d.competitions.find(x => x.comp_id === +c); if (k && t !== k.ctype) { t = k.ctype; $("#ct").value = t; fillComps(); } } scope(); lim = 150; run(); };
  fillComps(); scope(); run();
}

async function competitionPage(cid) {
  const d = await api(`/api/competition/${cid}`), i = d.info; let q = "";
  view.innerHTML = `<a class="cap" href="#/competitions">Back to competitions</a><div class="hero" style="margin-top:14px"><div><h1>${esc(i.name)}</h1><p>${esc(ctypeName[i.ctype] || "")}${i.country ? ", " + esc(i.country) : ""} · ${d.seasons.length} seasons in the data</p></div></div>
  <div class="toolbar"><input class="field" id="sq" placeholder="Search season, winner, manager, runner-up" style="min-width:380px"></div>
  <div class="grid" style="grid-template-columns:2.2fr 1fr;gap:20px"><section class="card"><div class="tw"><table class="ft"><thead><tr><th>Season</th><th>Winner</th><th>Manager</th><th>Final</th><th class="r">Matches</th></tr></thead><tbody id="srows"></tbody></table></div></section>
  <div><section class="card"><div class="hd"><h3>Most titles: clubs</h3></div>${d.top_clubs.map(x => `<div class="kv"><span>${esc(x.name)}</span><b>${x.titles}</b></div>`).join("") || `<div class="empty">No winners stored.</div>`}</section>
  <section class="card" style="margin-top:20px"><div class="hd"><h3>Most titles: managers</h3></div>${d.top_managers.map(x => `<div class="kv"><span>${esc(x.name)}</span><b>${x.titles}</b></div>`).join("") || `<div class="empty">No manager could be tied to a title with enough confidence.</div>`}</section></div></div>`;
  const run = () => { const w = q.toLowerCase().trim().split(/\s+/).filter(Boolean);
    $("#srows").innerHTML = d.seasons.filter(r => w.every(x => (r.label + " " + r.season + " " + (r.winner || "") + " " + (r.manager || "") + " " + (r.runner_up || "")).toLowerCase().includes(x))).map(r =>
      `<tr class="link" data-h="#/competition/${cid}/${r.season}"><td><b>${esc(r.label)}</b></td><td>${r.winner ? `<a href="#/club/${r.winner_id}">${esc(r.winner)}</a>` : `<span class="cap">not in the data</span>`}</td><td>${r.manager ? `<a href="#/manager/${r.manager_id}">${esc(r.manager)}</a>` : `<span class="cap">-</span>`}</td><td>${r.runner_up ? `${esc(r.final_score)} v ${esc(r.runner_up)}` : `<span class="cap">-</span>`}</td><td class="r">${r.matches || `<span class="cap">winner only</span>`}</td></tr>`).join("") || `<tr><td colspan="5" class="empty">Nothing matches.</td></tr>`;
    document.querySelectorAll("#srows tr.link").forEach(tr => tr.onclick = e => { if (e.target.closest("a")) return; location.hash = tr.dataset.h; }); };
  $("#sq").oninput = e => { q = e.target.value; run(); }; run();
}

async function competitionSeasonPage(cid, yr, club) {
  const d = await api(`/api/competition/${cid}/season/${yr}${club ? `?club=${club}` : ""}`), i = d.info, B = d.bracket;
  const pill = y => y != null ? `<a class="pill" href="#/competition/${cid}/${y}${club ? `?club=${club}` : ""}">${y}-${String(y + 1).slice(2)}</a>` : "";
  view.innerHTML = `<a class="cap" href="#/competition/${cid}">Back to ${esc(i.name)}</a>
  <div class="hero" style="margin-top:14px"><div><h1>${esc(i.name)} ${esc(i.label)}</h1><p>${d.winner ? `Winner: <b>${esc(d.winner.club)}</b>${d.winner.manager ? `, ${esc(d.winner.manager)}` : ""}` : "No winner stored for this season"}</p></div><div class="seasonnav">${pill(i.prev)}${pill(i.next)}</div></div>
  ${club && d.result ? `<div class="note" style="margin:0 0 14px"><span class="dotkey ${d.result.status}"></span><b>${d.result.text}</b> (highlighted below)</div>` : ""}
  ${d.league ? `<section class="card"><div class="hd"><h3>Results by club</h3><span class="cap">from stored matches, most wins first</span></div><div class="tw"><table class="mini"><tr><th>Club</th><th class="r">P</th><th class="r">W</th><th class="r">D</th><th class="r">L</th><th class="r">GF</th><th class="r">GA</th><th class="r">GD</th></tr>${d.league.map(r => `<tr><td><a href="#/club/${r.club_id}/season/${yr}">${esc(r.club)}</a></td><td class="r">${r.played}</td><td class="r">${r.wins}</td><td class="r">${r.draws}</td><td class="r">${r.losses}</td><td class="r">${r.gf}</td><td class="r">${r.ga}</td><td class="r">${r.gd > 0 ? "+" : ""}${r.gd}</td></tr>`).join("") || ""}</table></div><div class="note">No points or final positions: official points deductions, tie-break rules and other adjustments are not in the data, so a table built from results alone can be wrong.</div></section>` : ""}
  ${B && B.nodes.length ? `<section class="card" style="margin-top:6px"><div class="hd"><h3>Knockout bracket</h3><span class="cap"><span class="dotkey out"></span>went out here <span class="dotkey winner" style="margin-left:12px"></span>won the trophy · hover a tie for the legs</span></div><div class="bwrap" id="bw">${bracketSvg(B, club)}</div>${B.nodes.some(n => n.legs.some(l => (l.status || "").includes("shoot-out goals"))) ? `<div class="note">* Score from Transfermarkt. Its file adds penalty shoot-out goals to the score and does not say which games had a shoot-out, so a starred score may include them. Who went through is always correct (taken from the next round).</div>` : ""}</section>` : ""}
  ${B && B.groups.length ? `<div style="margin-top:20px">${groupTables(B.groups, club)}</div>` : ""}
  ${!B && !d.league ? `<div class="empty" style="margin-top:20px">No match data for this competition season, only the winner (from the Wikipedia finals list).</div>` : ""}`;
  const m = document.querySelector(".tie.mine"); if (m && $("#bw")) { m.scrollIntoView({ block: "center", inline: "nearest" }); }
}


/* ---------- research: performance against expectation, one scale for all leagues ---------- */
const sgn = v => v == null ? "n/a" : (v >= 0 ? "+" : "−") + Math.abs(v).toFixed(2);
const rangeTxt2 = (lo, hi) => `${sgn(lo)} to ${sgn(hi)}`;
const RCOL = ["#c9a7f2", "#f3d977", "#5fd9f7", "#7be8a8", "#f08a80", "#f5a97f", "#a6b8ff", "#e8a0d8"];
const eur = v => v == null ? "n/a" : v >= 1e9 ? `€${(v / 1e9).toFixed(2)}bn` : `€${Math.round(v / 1e6)}m`;

/* dot + 95% interval per row, around a zero line */
function intervalChart(el, rows, { label = r => r.label, sub = r => "", lo = -0.6, hi = 0.6, key = "est", unit = " pts/game" } = {}) {
  if (!rows.length) { el.innerHTML = `<div class="empty">Nothing to show.</div>`; return; }
  const W = 1100, rowH = 38, pl = 330, pr = 80, pt = 26, H = pt + rows.length * rowH + 30;
  const mn = Math.min(lo, ...rows.map(r => r.lo)), mx = Math.max(hi, ...rows.map(r => r.hi));
  const x = v => pl + (v - mn) / (mx - mn) * (W - pl - pr);
  const ticks = [-0.6, -0.4, -0.2, 0, 0.2, 0.4, 0.6].filter(v => v >= mn - 1e-9 && v <= mx + 1e-9);
  const grid = ticks.map(v => `<line x1="${x(v)}" x2="${x(v)}" y1="${pt - 6}" y2="${H - 26}" stroke="${v === 0 ? "#ffffff55" : "#ffffff10"}"/><text x="${x(v)}" y="${H - 8}" text-anchor="middle" fill="#8c8b98" font-size="12">${v === 0 ? "0" : sgn(v)}</text>`).join("");
  const body = rows.map((r, i) => { const y = pt + i * rowH + rowH / 2, c = r[key] >= 0 ? "var(--lav)" : "var(--red)";
    return `<g><text x="0" y="${y - 2}" fill="#f3f2f7" font-size="13">${esc(label(r))}</text><text x="0" y="${y + 13}" fill="#8c8b98" font-size="11">${esc(sub(r))}</text>
      <line x1="${x(r.lo)}" x2="${x(r.hi)}" y1="${y}" y2="${y}" stroke="${c}" stroke-opacity=".45" stroke-width="3" stroke-linecap="round"/><circle cx="${x(r[key])}" cy="${y}" r="6" fill="${c}"><title>${esc(label(r))}: ${sgn(r[key])}${unit} (95% range ${rangeTxt2(r.lo, r.hi)})</title></circle>
      <text x="${W - pr + 8}" y="${y + 4}" fill="#f3f2f7" font-size="13">${sgn(r[key])}</text></g>`; }).join("");
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Points per game above expectation, with 95% ranges">${grid}<text x="${x(0) + 6}" y="${pt - 10}" fill="#8c8b98" font-size="11">0 = as expected</text>${body}</svg>`;
}

/* several lines over seasons, shared y, hover readout */
function multiLine(el, series, { height = 320, yLabel = "", fmtY = v => sgn(v), band = null, dashed = {}, x0 = null, x1 = null, colors = {} } = {}) {
  const names = Object.keys(series).filter(k => series[k].length);
  if (!names.length) { el.innerHTML = `<div class="empty">No data.</div>`; return; }
  const all = names.flatMap(k => series[k]), ext = band ? band.flatMap(b => [b.lo, b.hi]) : [];
  const s0 = x0 ?? Math.min(...all.map(p => p.season)), s1 = x1 ?? Math.max(...all.map(p => p.season));
  let ymin = Math.min(...all.map(p => p.v), ...ext), ymax = Math.max(...all.map(p => p.v), ...ext); const pad = (ymax - ymin) * .08 || .5; ymin -= pad; ymax += pad;
  const W = 760, H = height, pl = 48, pr = 16, pt = 18, pb = 34, x = s => pl + (s1 === s0 ? (W - pl - pr) / 2 : (s - s0) / (s1 - s0) * (W - pl - pr)), y = v => pt + (1 - (v - ymin) / (ymax - ymin)) * (H - pt - pb);
  const stepY = (ymax - ymin) > 4 ? 1 : (ymax - ymin) > 2 ? 0.5 : 0.25, ticks = []; for (let v = Math.ceil(ymin / stepY) * stepY; v <= ymax; v += stepY) ticks.push(+v.toFixed(2));
  const grid = ticks.map(v => `<line x1="${pl}" x2="${W - pr}" y1="${y(v)}" y2="${y(v)}" stroke="${Math.abs(v) < 1e-9 ? "#ffffff40" : "#ffffff10"}"/><text x="${pl - 8}" y="${y(v) + 4}" text-anchor="end" fill="#8c8b98" font-size="12">${Math.abs(v) < 1e-9 ? "0" : v.toFixed(stepY < 1 ? 2 : 0)}</text>`).join("");
  const yrs = []; for (let s = s0; s <= s1; s++) yrs.push(s); const st = Math.max(1, Math.ceil(yrs.length / 10));
  const xt = yrs.map((s, i) => i % st === 0 ? `<text x="${x(s)}" y="${H - 10}" text-anchor="middle" fill="#8c8b98" font-size="12">'${String(s).slice(2)}</text>` : "").join("");
  const bandPath = band && band.length ? `<path d="${band.map((b, i) => `${i ? "L" : "M"}${x(b.season)},${y(b.hi)}`).join(" ")} ${band.slice().reverse().map(b => `L${x(b.season)},${y(b.lo)}`).join(" ")} Z" fill="#ffffff" opacity=".06"/>` : "";
  const col = {}; names.forEach((k, i) => col[k] = colors[k] || RCOL[i % RCOL.length]);
  const lines = names.map(k => { const p = series[k]; let d = ""; p.forEach((q, i) => { d += `${i && q.season - p[i - 1].season === 1 ? "L" : "M"}${x(q.season)},${y(q.v)} `; });
    return `<path d="${d}" fill="none" stroke="${col[k]}" stroke-width="${dashed[k] ? 1.8 : 2.4}" ${dashed[k] ? 'stroke-dasharray="5 5"' : ""} stroke-linecap="round" stroke-linejoin="round"/>`; }).join("");
  el.innerHTML = `<div style="position:relative"><svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="${esc(yLabel || "Lines over seasons")}">${grid}${bandPath}${lines}${xt}
    <line id="mlh" y1="${pt}" y2="${H - pb}" stroke="#ffffff55" stroke-dasharray="4 5" style="display:none"/><rect id="mlr" x="${pl}" y="${pt}" width="${W - pl - pr}" height="${H - pt - pb}" fill="transparent"/></svg>
    <div class="tt" id="mlt" style="display:none;border-radius:14px;white-space:normal;text-align:left"></div></div>
    <div class="legend">${names.map(k => `<span><i style="background:${col[k]}"></i>${esc(k)}</span>`).join("")}${band ? `<span><i style="background:#ffffff22"></i>range of the league that season</span>` : ""}</div>`;
  const svg = el.querySelector("svg"), tt = el.querySelector("#mlt"), hl = el.querySelector("#mlh");
  svg.querySelector("#mlr").addEventListener("mousemove", e => { const b = svg.getBoundingClientRect(), px = (e.clientX - b.left) / b.width * W, s = Math.round(s0 + (px - pl) / (W - pl - pr) * (s1 - s0));
    const vals = names.map(k => [k, series[k].find(p => p.season === s)]).filter(v => v[1]); if (!vals.length) return;
    hl.style.display = ""; hl.setAttribute("x1", x(s)); hl.setAttribute("x2", x(s)); tt.style.display = ""; tt.style.left = (x(s) / W * b.width) + "px"; tt.style.top = "10px"; tt.style.transform = "translate(-50%,0)";
    tt.innerHTML = `<b>${s}-${String(s + 1).slice(2)}</b><br>` + vals.map(([k, p]) => `<span style="color:${col[k]}">●</span> ${esc(k)}: ${fmtY(p.v)}${p.note ? ` <small>${esc(p.note)}</small>` : ""}`).join("<br>"); });
  svg.addEventListener("mouseleave", () => { hl.style.display = "none"; tt.style.display = "none"; });
}

async function managerResearch(id) {
  const box = $("#mres"); if (!box) return;
  let d; try { d = await api(`/api/research/manager/${id}`); } catch (e) { box.innerHTML = ""; return; }
  if (!d.available || !d.career) { box.innerHTML = d.available ? "" : `<section class="card" style="margin-top:20px"><div class="empty">Performance against expectation is not loaded yet (run load_tier_translation.command).</div></section>`; return; }
  const c = d.career, hasC = c.coaching != null, top = d.spells.filter(s => s.games >= 10);
  box.innerHTML = `<section class="card" style="margin-top:20px"><div class="hd"><h3>Against expectation</h3><span class="cap">points per game above what the club was expected to get</span></div>
    <div class="pill-stats"><div class="ps" title="Shrunk towards average: a short career counts for less. 95% range ${rangeTxt2(c.lo, c.hi)}"><span>Career estimate</span><b>${sgn(c.est)}</b></div>
      <div class="ps y"><span>95% range</span><b style="font-size:20px">${rangeTxt2(c.lo, c.hi)}</b></div>
      <div class="ps"><span>Raw, over ${fmt(c.games)} games</span><b>${sgn(c.raw)}</b></div>
      ${c.percentile != null ? `<div class="ps y" title="Among ${fmt(c.ranked)} managers with 100+ reliably attributed games"><span>Rank among ${fmt(c.ranked)} managers</span><b>${c.percentile >= 50 ? "Top " + Math.max(1, 100 - c.percentile) + "%" : "Bottom " + Math.max(1, c.percentile) + "%"}</b></div>` : ""}</div>
    ${hasC ? `<div class="pill-stats"><div class="ps" title="Squad value beyond what last season predicted: money, not coaching"><span>Budget (top flights 2012+)</span><b>${sgn(c.budget)}</b></div><div class="ps" title="Value of the XI fielded beyond the squad: selection, injuries, January signings"><span>Selection</span><b>${sgn(c.selection)}</b></div><div class="ps y" title="Results beyond the XI fielded, shrunk. 95% range ${rangeTxt2(c.coaching_lo, c.coaching_hi)}"><span>Coaching, beyond the XI</span><b>${sgn(c.coaching)}</b></div><div class="ps"><span>Over</span><b>${fmt(c.c_games)} games</b></div></div>` : ""}
    <div id="mspells"></div>
    <table style="margin-top:10px"><tr><th>Club</th><th>League</th><th>Spell</th><th class="r">Games</th><th class="r">Pts/game</th><th class="r">Expected</th><th class="r">Raw</th><th class="r">Estimate</th>${hasC ? `<th class="r" title="Top-flight spells from 2012 with 38+ games">Budget</th><th class="r">Selection</th><th class="r">Coaching</th>` : ""}</tr>
    ${d.spells.map(s => `<tr><td><a href="#/club/${s.club_id}">${esc(s.club)}</a></td><td>${esc(s.league)}</td><td>${s.start.slice(0, 4)}-${s.end.slice(0, 4)}</td><td class="r">${s.games}</td><td class="r">${s.ppg.toFixed(2)}</td><td class="r">${s.expected.toFixed(2)}</td><td class="r">${sgn(s.raw)}</td><td class="r"><span class="vo ${s.est >= 0 ? "up" : "dn"}">${sgn(s.est)}</span></td>${hasC ? `<td class="r">${s.budget != null ? sgn(s.budget) : ""}</td><td class="r">${s.selection != null ? sgn(s.selection) : ""}</td><td class="r">${s.coaching != null ? sgn(s.coaching) : ""}</td>` : ""}</tr>`).join("")}</table>
    <div class="note">Expected points come from the club's pre-season strength (last season's results only, so the manager's own games never leak in) against each opponent. The estimate shrinks a spell towards zero by games / (games + 46): about 46 games are needed before half of what a spell shows is skill rather than luck. Budget, selection and coaching split the top-flight spells from 2012 using Transfermarkt squad and starting-XI values; only coaching is results beyond the players fielded, and in the research it does not carry over between clubs.</div></section>`;
  intervalChart($("#mspells"), top, { label: s => s.club, sub: s => `${s.league}, ${s.start.slice(0, 4)}-${s.end.slice(0, 4)}, ${s.games} games` });
}

async function clubResearch(id) {
  const box = $("#cres"); if (!box) return;
  let d; try { d = await api(`/api/research/club/${id}`); } catch (e) { box.innerHTML = ""; return; }
  if (!d.available || !d.seasons.length) { box.innerHTML = ""; return; }
  const S_ = d.seasons, me = S_.map(s => ({ season: s.season, v: s.rel, note: s.league })), exp = S_.filter(s => s.rel_exp != null).map(s => ({ season: s.season, v: s.rel_exp }));
  const avg = S_.map(s => ({ season: s.season, v: s.league_mean, note: s.league })), band = S_.map(s => ({ season: s.season, lo: s.league_min, hi: s.league_max }));
  const sq = S_.filter(s => s.squad_value != null);
  box.innerHTML = `<section class="card"><div class="hd"><h3>Strength by season</h3><span class="cap">goals per game against the average Premier League side</span></div><div id="cstr"></div>
    <div class="note">One scale for every league and tier, linked by promoted and relegated clubs, cup ties between divisions and European games. 0 is the average Premier League side that season; −1 means one goal per game weaker. "Expected" is the pre-season expectation from last season only.</div>
    ${sq.length ? `<div class="hd" style="margin-top:18px"><h3 style="font-size:17px">Squad value</h3><span class="cap">top 25 players by Transfermarkt value on 1 August</span></div><div class="sqbars">${sq.map(s => `<div title="${s.label}: ${eur(s.squad_value)}"><i style="height:${Math.max(4, 100 * s.squad_value / Math.max(...sq.map(q => q.squad_value)))}%"></i><small>'${String(s.season).slice(2)}</small></div>`).join("")}</div>` : ""}</section>`;
  multiLine($("#cstr"), { "This club": me, "Expected before the season": exp, "League average": avg }, { band, dashed: { "Expected before the season": true, "League average": true }, colors: { "This club": "#c9a7f2", "Expected before the season": "#f3d977", "League average": "#6f6e7c" }, yLabel: "Club strength by season" });
}

async function leaguesPage() {
  const st = S.lg = S.lg || { tshow: "main", period: "2012", pick: ["Premier League", "La Liga", "Bundesliga", "Championship", "League One", "Scottish Premiership"], tl: null, season: 2023, ppg: 1.8 };
  st.bench = st.bench || "Premier League";
  const per = { "1990": [1990, 1999], "2000": [2000, 2011], "2012": [2012, 2026], all: [1990, 2026] };
  const [d, o] = await Promise.all([api(`/api/research/leagues?s0=${per[st.period][0]}&s1=${per[st.period][1]}`), api("/api/research/translate/options")]);
  if (!d.available) { view.innerHTML = `<div class="warn">League ratings are not loaded yet. Double-click load_tier_translation.command in the fmap folder, then reload.</div>`; return; }
  if (!st.tl) st.tl = "England|4";
  const mx = Math.max(...d.leagues.map(l => -l.rel), 0.1);
  view.innerHTML = `<div class="hero"><div><h1>Leagues on one scale</h1><p>Every league and tier rated in goals per game against the average Premier League side, from 202,432 league matches plus cup ties between divisions and European games.</p></div></div>
  <div class="grid" style="grid-template-columns:1fr 1fr">
    <section class="card"><div class="hd"><h3>How strong is each league</h3><div class="seg" id="lper">${[["1990", "1990s"], ["2000", "2000-11"], ["2012", "2012+"], ["all", "All"]].map(([k, l]) => `<button data-k="${k}" class="${st.period === k ? "on" : ""}">${l}</button>`).join("")}</div></div>
      <div class="lbars">${d.leagues.map(l => `<div class="lb ${l.country === "England" ? "en" : ""}"><span class="nm">${FLAG[l.country] || ""} ${esc(l.league)}</span><span class="bar"><i style="width:${Math.max(0.5, 100 * -l.rel / mx)}%"></i></span><span class="v">${l.rel === 0 ? "reference" : sgn(l.rel)}</span></div>`).join("")}</div>
      <div class="note">Average over the seasons chosen. English tiers are highlighted. Comparisons between countries rest on European matches, so they are less certain than gaps between tiers of one country.</div></section>
    <section class="card"><div class="hd"><h3>Points translator</h3><span class="cap">what a points rate in one league is worth in another</span></div>
      <div class="tlform"><label>League<select class="field" id="tleague">${o.leagues.map(l => `<option value="${l.country}|${l.tier}" ${st.tl === `${l.country}|${l.tier}` ? "selected" : ""}>${esc(l.league)}</option>`).join("")}</select></label>
        <label>Season<select class="field" id="tseason"></select></label>
        <label>Points per game <b id="tppgv">${st.ppg.toFixed(2)}</b><input type="range" id="tppg" min="0.3" max="2.7" step="0.05" value="${st.ppg}"></label></div>
      <label class="tlall"><input type="checkbox" id="tall" ${st.tshow === "all" ? "checked" : ""} style="accent-color:#c9a7f2"> Also show lower divisions abroad (weakest links)</label>
      <div id="tres"></div></section>
  </div>
  <section class="card" style="margin-top:20px"><div class="hd"><h3>Over time</h3><span class="cap">click leagues to add or remove them; double-click one to make it the benchmark</span></div>
    <div class="benchrow"><label>Benchmark <select class="field" id="lbench">${Object.keys(d.series).map(k => `<option value="${esc(k)}" ${st.bench === k ? "selected" : ""}>${esc(k)}</option>`).join("")}</select></label>
      <span class="cap" id="lbnote"></span></div>
    <div class="chips" id="lchips">${Object.keys(d.series).map(k => `<button data-k="${esc(k)}" class="${st.pick.includes(k) ? "on" : ""}${k === st.bench ? " bench" : ""}">${esc(k)}</button>`).join("")}</div><div id="lline" style="margin-top:12px"></div></section>`;
  const lcol = { "Premier League": "#f3d977", "La Liga": "#f08a80", "Bundesliga": "#ffffff", "Serie A": "#5fd9f7", "Ligue 1": "#e8a0d8", "Championship": "#7be8a8", "League One": "#c9a7f2", "League Two": "#ffb36b", "Scottish Premiership": "#4f8cff", "2. Bundesliga": "#b8b8c4", "Eredivisie": "#ff7ab6", "Primeira Liga": "#c2e07a", "Belgian Pro League": "#d4a373", "Süper Lig": "#ff4d4d", "Greek Super League": "#9c8cff", "Scottish Championship": "#6fd1c4", "Scottish League One": "#7fb2ff", "Scottish League Two": "#8a8a96" };
  // every line is rebased on the benchmark league: its level in that season is subtracted, so the benchmark is flat at 0 and only seasons it covers are drawn
  const draw = () => {
    const B = {}; (d.series[st.bench] || []).forEach(p => B[p.season] = p.rel);
    const ser = {}; st.pick.forEach(k => { if (d.series[k]) ser[k] = d.series[k].filter(p => B[p.season] != null).map(p => ({ season: p.season, v: p.rel - B[p.season] })); });
    const yrs = Object.keys(B).map(Number);
    $("#lbnote").textContent = yrs.length ? `Lines show goals per game against the average ${st.bench} side, season by season (${Math.min(...yrs)}-${String(Math.min(...yrs) + 1).slice(2)} to ${Math.max(...yrs)}-${String(Math.max(...yrs) + 1).slice(2)}); above 0 is stronger.` : "";
    multiLine($("#lline"), ser, { height: 380, yLabel: `Goals per game against ${st.bench}`, colors: lcol, dashed: { [st.bench]: true } });
  };
  const setBench = k => { st.bench = k; if (!st.pick.includes(k)) st.pick = [...st.pick, k]; $("#lbench").value = k;
    document.querySelectorAll("#lchips button").forEach(b => { b.classList.toggle("bench", b.dataset.k === k); b.classList.toggle("on", st.pick.includes(b.dataset.k)); }); draw(); };
  const fillSeasons = () => { const [c, t] = $("#tleague").value.split("|"), L = o.leagues.find(l => l.country === c && l.tier === +t), ys = []; for (let y = L.last; y >= L.first; y--) ys.push(y);
    if (!ys.includes(st.season)) st.season = ys.includes(2023) ? 2023 : ys[0]; $("#tseason").innerHTML = ys.map(y => `<option value="${y}" ${y === st.season ? "selected" : ""}>${y}-${String(y + 1).slice(2)}</option>`).join(""); };
  const run = async () => { const [c, t] = $("#tleague").value.split("|"); st.tl = $("#tleague").value; st.season = +$("#tseason").value; st.ppg = +$("#tppg").value; $("#tppgv").textContent = st.ppg.toFixed(2);
    try { const r = await api(`/api/research/translate?country=${encodeURIComponent(c)}&tier=${t}&season=${st.season}&ppg=${st.ppg}&show=${st.tshow || "main"}`);
      const LINK = { "same league": "", "promotion, relegation and cups": "direct", "European games": "via Europe", "European games, then promotion": "via Europe, then promotion" };
      $("#tres").innerHTML = `<div class="note" style="margin:4px 0 10px">${st.ppg.toFixed(2)} points per game in ${esc(r.source)} ${r.label} is the level of a side about ${sgn(r.strength_rel)} goals per game against the average Premier League side
        (${sgn(r.strength_rel_lo)} to ${sgn(r.strength_rel_hi)}: one season of ${r.games} games is noisy). Over a full season, the same side would be expected to get:</div>
        <table class="mini tlt"><tr><th>League</th><th class="r" title="Expected points per game; below, the range that 80% of seasons would fall in">Pts/game</th><th class="r" title="Where that strength would rank in the league that season">Would rank</th><th title="How this league is linked to ${esc(r.source)} in the ratings: directly through promotion, relegation and cup ties; or only through European games between top clubs (less certain), and then down through promotion (least certain)">Link</th></tr>
        ${r.results.map(x => { const weak = !x.strong_link && !x.same, off = x.beyond || x.position.startsWith("above") || x.position.startsWith("below");
          return `<tr class="${x.same ? "me" : ""} ${weak ? "weak" : ""}"><td>${FLAG[x.country] || ""} ${esc(x.league)}${x.beyond ? ` <span class="warnmark" title="${esc(x.beyond)}: an extrapolation">!</span>` : ""}</td>
          <td class="r"><span class="pbar"><i style="width:${100 * x.ppg / 3}%"></i></span>${off ? "~" : ""}${x.ppg.toFixed(2)}<br><small class="cap">${x.ppg_lo.toFixed(2)}–${x.ppg_hi.toFixed(2)}</small></td>
          <td class="r">${/^\d+$/.test(x.position) ? `${ordn(+x.position)} of ${x.clubs}` : esc(x.position)}</td><td><small class="cap">${esc(LINK[x.link] ?? x.link)}</small></td></tr>`; }).join("")}</table>
        <div class="note">An equivalence, not a forecast, and an approximate one. The range is only the noise of one season's points; the gap between leagues adds more. Leagues of the same country are linked directly (promotion, relegation, cup ties); other countries only through European games between top clubs, so those rows are greyed. "!" marks results outside anything a club in that league has done. Promoted clubs also average about 0.1 points per game less than this, because a promotion season includes luck that does not repeat.</div>`;
    } catch (e) { $("#tres").innerHTML = `<div class="empty">${esc(e.message)}</div>`; } };
  let tmr; $("#tppg").oninput = () => { $("#tppgv").textContent = (+$("#tppg").value).toFixed(2); clearTimeout(tmr); tmr = setTimeout(run, 120); };
  $("#tleague").onchange = () => { fillSeasons(); run(); }; $("#tseason").onchange = run;
  $("#tall").onchange = e => { st.tshow = e.target.checked ? "all" : "main"; run(); };
  $("#lper").onclick = e => { const k = e.target.dataset.k; if (k) { st.period = k; leaguesPage(); } };
  let clickT; $("#lchips").onclick = e => { const k = e.target.dataset.k; if (!k) return; clearTimeout(clickT);
    clickT = setTimeout(() => { st.pick = st.pick.includes(k) ? st.pick.filter(x => x !== k) : [...st.pick, k]; e.target.classList.toggle("on"); draw(); }, 220); };
  $("#lchips").ondblclick = e => { const k = e.target.dataset.k; if (!k) return; clearTimeout(clickT); setBench(k); };
  $("#lbench").onchange = e => setBench(e.target.value);
  fillSeasons(); run(); draw();
}

async function rankingsPage() {
  const st = S.rk = S.rk || { measure: "total", min_games: 150, active: false, top: false };
  view.innerHTML = `<div class="hero"><div><h1>Who beat expectation</h1><p>Managers ranked by points per game above what their clubs were expected to get, shrunk towards average so short careers count for less. The coaching view keeps only results beyond the players fielded (top flights, 2012 onwards).</p></div></div>
  <div class="toolbar"><div class="seg" id="rkm">${[["total", "Over expectation (all)"], ["coaching", "Coaching beyond the XI"]].map(([k, l]) => `<button data-k="${k}" class="${st.measure === k ? "on" : ""}">${l}</button>`).join("")}</div>
    <label class="chip"><span class="chip-t"><b>Min. games</b></span><select id="rkg">${[50, 100, 150, 250, 400].map(v => `<option ${st.min_games === v ? "selected" : ""}>${v}</option>`).join("")}</select></label>
    <label class="chip" style="padding-right:18px"><input type="checkbox" id="rka" ${st.active ? "checked" : ""} style="accent-color:#c9a7f2"><span class="chip-t"><b>Active</b></span></label>
    <label class="chip" style="padding-right:18px"><input type="checkbox" id="rkt" ${st.top ? "checked" : ""} style="accent-color:#c9a7f2"><span class="chip-t"><b>Top-flight only</b></span></label><span class="cap" id="rkc"></span></div>
  <section class="card"><div class="tw"><table class="ft"><thead id="rkh"></thead><tbody id="rkb"><tr><td class="empty">Loading...</td></tr></tbody></table></div>
  <div class="note">The bar shows the 95% range: overlapping ranges mean the data cannot tell those managers apart. Expected points come from each club's pre-season strength, so a manager who inherited a strong squad is not credited for it; the coaching view also removes the squad value and the value of the XI fielded.</div></section>`;
  const run = async () => {
    const d = await api(`/api/research/rankings?measure=${st.measure}&min_games=${st.min_games}&active=${st.active}&top=${st.top}&limit=150`);
    if (!d.available) { $("#rkb").innerHTML = `<tr><td class="empty">Not loaded yet: double-click load_tier_translation.command, then reload.</td></tr>`; return; }
    $("#rkc").textContent = `${fmt(d.total)} managers, best first`;
    const lo = Math.min(-0.3, ...d.rows.map(r => r.lo)), hi = Math.max(0.6, ...d.rows.map(r => r.hi)), X = v => 100 * (v - lo) / (hi - lo), co = st.measure === "coaching";
    $("#rkh").innerHTML = `<tr><th>#</th><th>Manager</th><th class="r">Estimate</th><th style="min-width:220px">95% range</th><th class="r">Games</th><th>Years</th>${co ? `<th class="r" title="Squad value beyond last season, points per game">Budget</th><th class="r" title="XI fielded beyond the squad">Selection</th>` : `<th class="r" title="Before shrinking">Raw</th>`}<th>Latest club</th></tr>`;
    $("#rkb").innerHTML = d.rows.map((r, i) => `<tr class="link" data-id="${r.manager_id}"><td class="cap">${i + 1}</td><td><div class="nm">${avatar(r.name, r.photo)}<div><b>${esc(r.name)}</b></div></div></td><td class="r"><span class="vo ${r.est >= 0 ? "up" : "dn"}">${sgn(r.est)}</span></td>
      <td><span class="rng"><i class="z" style="left:${X(0)}%"></i><i class="b" style="left:${X(r.lo)}%;width:${X(r.hi) - X(r.lo)}%"></i><i class="d" style="left:${X(r.est)}%"></i></span></td><td class="r">${fmt(r.games)}</td><td>${r.first}-${r.last}</td>
      ${co ? `<td class="r">${sgn(r.budget)}</td><td class="r">${sgn(r.selection)}</td>` : `<td class="r">${sgn(r.raw)}</td>`}<td>${esc(r.club || "")}</td></tr>`).join("") || `<tr><td class="empty" colspan="8">No manager meets these filters.</td></tr>`;
  };
  $("#rkm").onclick = e => { const k = e.target.dataset.k; if (k) { st.measure = k; if (k === "coaching" && st.min_games > 150) st.min_games = 100; rankingsPage(); } };
  $("#rkg").onchange = e => { st.min_games = +e.target.value; run(); }; $("#rka").onchange = e => { st.active = e.target.checked; run(); }; $("#rkt").onchange = e => { st.top = e.target.checked; run(); };
  $("#rkb").onclick = e => { const tr = e.target.closest("tr[data-id]"); if (tr) location.hash = "#/manager/" + tr.dataset.id; };
  run();
}


async function seasonResearch(cid, yr) {
  const box = $("#sres"); if (!box) return;
  let d; try { d = await api(`/api/research/season/${cid}/${yr}`); } catch (e) { return; }
  if (!d.available) return;
  const diff = d.strength_ppg - d.expected_ppg;
  box.innerHTML = `<div class="note" style="margin:-6px 0 16px"><b>Against expectation:</b> before the season, last year's results pointed to <b>${d.expected_ppg.toFixed(2)}</b> points per game (${ordn(d.expected_rank)} of ${d.clubs}, ${esc(d.league)}). The level the club actually played at over the season is worth <b>${d.strength_ppg.toFixed(2)}</b> (${ordn(d.strength_rank)}), <span class="vo ${diff >= 0 ? "up" : "dn"}">${sgn(diff)}</span> per game. Strength on the all-league scale: ${sgn(d.rel)} goals per game against the average Premier League side, ${sgn(d.rel_exp)} expected.</div>`;
}

async function hirePage(cid) {
  const st = S.hire = S.hire || { cid: null, season: 0, sit: "pre", view: "rating", pool: "country", q: "", realism: "realistic", avail: "free_or_smaller" };
  st.realism = st.realism || "realistic"; st.avail = st.avail || "free_or_smaller"; st.sort = st.sort || "pred";
  st.brief = st.brief || {}; st.max_age = st.max_age || 0; st.nat = st.nat || "any";
  const BRIEF = [["youth", "Gives minutes to under-21s"], ["back3", "Plays a back three"], ["back4", "Plays a back four"], ["twostr", "Plays two strikers"], ["exp", "Experience"],
    ["record", "Track record"], ["coaching", "Results beyond the XI"], ["budget", "Has needed little spending"], ["young", "Younger"]];
  const IMP = [[0, "Not needed"], [1, "Nice to have"], [2, "Important"], [3, "Essential"]];
  if (cid) st.cid = cid;
  const SIT = [["pre", "Pre-season"], ["top", "Mid-season, top 30%"], ["mid", "Mid-season, mid-table"], ["bottom", "Mid-season, bottom fifth"]];
  view.innerHTML = `<div class="hero"><div><h1>Hiring simulator</h1><p>Pick a club and a situation. Candidates are ranked by how many points per game above expectation their first 19 games are predicted to bring, from a model fitted on 4,240 hires since 1996 and checked on hires it never saw.</p></div></div>
  <div class="toolbar"><div style="position:relative"><input class="field" id="hq" placeholder="Search a club, e.g. Charlton" style="min-width:300px" autocomplete="off"><div class="sug" id="hsug" style="display:none;left:0;right:auto;top:54px"></div></div>
    <select class="field" id="hs" style="display:none"></select>
    <div class="seg" id="hsit">${SIT.map(([k, l]) => `<button data-k="${k}" class="${st.sit === k ? "on" : ""}">${l}</button>`).join("")}</div></div>
  <div class="toolbar">
    <div class="seg" id="hview" title="What 'expectation' means"><button data-k="rating" class="${st.view === "rating" ? "on" : ""}">vs pre-season rating</button><button data-k="squad" class="${st.view === "squad" ? "on" : ""}">vs squad value (money held fixed)</button></div>
    <div class="seg" id="hpool">${[["country", "Same country"], ["near", "Similar level"], ["any", "Anyone"]].map(([k, l]) => `<button data-k="${k}" class="${st.pool === k ? "on" : ""}">${l}</button>`).join("")}</div>
    <input class="field" id="hname" placeholder="Filter candidates" value="${esc(st.q)}" style="width:200px"></div>
  <div class="toolbar">
    <div class="seg" id="hreal" title="Keep managers whose last club and best club so far are within the range real hires come from">${[["realistic", "Realistic level"], ["strict", "Strict level"], ["all", "Any level"]].map(([k, l]) => `<button data-k="${k}" class="${st.realism === k ? "on" : ""}">${l}</button>`).join("")}</div>
    <div class="seg" id="hsort" title="Order of the list">${[["pred", "Order: bands"], ["fit", "Order: fit here"], ["brief", "Order: your brief"]].map(([k, l]) => `<button data-k="${k}" class="${st.sort === k ? "on" : ""}">${l}</button>`).join("")}</div>
    <div class="seg" id="havail" title="Where the manager is on the decision date">${[["free_or_smaller", "Out of work or at a smaller club"], ["free", "Out of work"], ["any", "Anyone"]].map(([k, l]) => `<button data-k="${k}" class="${st.avail === k ? "on" : ""}">${l}</button>`).join("")}</div></div>
  <details class="card brief" id="hbrief" ${Object.values(st.brief).some(v => v > 0) || st.max_age || st.nat !== "any" ? "open" : ""}><summary><b>Your brief</b> <small class="cap">what the club wants; filters and a match score, kept separate from the prediction</small></summary>
    <div class="brief-g">
      <label>Maximum age<select class="field" data-b="max_age">${[0, 40, 45, 50, 55, 60, 65].map(a => `<option value="${a}" ${st.max_age === a ? "selected" : ""}>${a ? a : "No limit"}</option>`).join("")}</select></label>
      <label>Nationality<select class="field" data-b="nat"><option value="any" ${st.nat === "any" ? "selected" : ""}>Any</option><option value="local" ${st.nat === "local" ? "selected" : ""}>From this country</option></select></label>
      ${BRIEF.map(([k, l]) => `<label>${l}<select class="field" data-w="${k}">${IMP.map(([v, t]) => `<option value="${v}" ${(st.brief[k] || 0) === v ? "selected" : ""}>${t}</option>`).join("")}</select></label>`).join("")}
    </div></details>
  <div id="hbody">${st.cid ? `<div class="loading">Loading...</div>` : `<div class="empty">Search for a club to start.</div>`}</div>`;
  const GL = { record: "Record", experience: "Experience", path: "Career path", "career path": "Career path", "money and club level": "Money and club level", "style fit": "Style fit" };
  let groups = ["record", "experience", "path"];
  const why = w => { const on = groups.filter(k => w[k] != null && Math.abs(w[k]) >= 0.005);
    return on.length ? on.map(k => `<span class="why ${w[k] > 0 ? "p" : "n"}" title="${GL[k] || k}: ${sgn(w[k])} per game against the average candidate">${GL[k] || k} ${sgn(w[k])}</span>`).join("") : `<span class="cap" title="No reason moves him more than 0.005 points per game from the average candidate">close to average</span>`; };
  const status = r => r.status === "free" ? `<span class="tag st-free" title="Not in charge of a club on the decision date">out of work</span>` :
    `<span class="tag st-${r.status}" title="In charge on the decision date; ${r.status === "smaller" ? "a smaller club than this one" : "a club at least as strong as this one"}">at ${esc(r.current_club || "a club")}</span>`;
  const tags = r => [status(r), r.step_up ? `<span class="tag" title="Never managed at this level or higher">step up</span>` : "", r.back_here ? `<span class="tag" title="Has managed this club before">returning</span>` : "",
    r.level_gap != null && r.level_gap >= 0.5 ? `<span class="tag" title="His last league was ${r.level_gap.toFixed(2)} goals per game stronger">from stronger league</span>` : "",
    r.level_gap != null && r.level_gap <= -0.5 ? `<span class="tag" title="His last league was ${(-r.level_gap).toFixed(2)} goals per game weaker">from weaker league</span>` : ""].join(" ");
  const run = async () => {
    if (!st.cid) return;
    let d; try { d = await api(`/api/research/hire?cid=${st.cid}&season=${st.season}&situation=${st.sit}&view=${st.view}&pool=${st.pool}&realism=${st.realism}&avail=${st.avail}&sort=${st.sort}&max_age=${st.max_age}&nat=${st.nat}&brief=${encodeURIComponent(Object.entries(st.brief).filter(([k, v]) => v > 0).map(([k, v]) => k + ":" + v).join(","))}&q=${encodeURIComponent(st.q)}`); }
    catch (e) { $("#hbody").innerHTML = `<div class="warn">${esc(e.message)}</div>`; return; }
    if (!d.available) { $("#hbody").innerHTML = `<div class="warn">${d.reason ? esc(d.reason) : "Not loaded yet: double-click load_tier_translation.command, then reload."}</div>`; return; }
    st.season = d.season; $("#hq").value = d.club; groups = d.groups || groups;
    const cx = d.context, pc = v => v == null ? "-" : `${v >= 0 ? "+" : ""}${Math.round(100 * v)}%`, xr = v => v == null ? "-" : `${v >= 0 ? "+" : ""}${Math.round(100 * (Math.exp(v) - 1))}%`;
    const fd = v => { const d = new Date(v + "T00:00:00"); return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }); };
    const sug = d.state && d.state.table_pct != null && d.situation !== "pre" ? (d.state.table_pct <= 0.3 ? "top" : d.state.table_pct >= 0.8 ? "bottom" : "mid") : null;
    const ord = n => n + (["th", "st", "nd", "rd"][(n % 100 - 20) % 10] || ["th", "st", "nd", "rd"][n % 100] || "th");
    const asof = `<div class="asof">${d.capped ? `<b>${d.label} mid-season is not in the data yet.</b> Candidates and records use matches up to ${fd(d.data_end)}; the club as it was at the start of the season.` :
      `<b>Decision date ${fd(d.decision_date)}.</b> Only managers who had managed by then, with their records up to that date${d.season < 2026 ? " (later results are not used)" : ""}.`}
      ${d.state ? (d.state.position ? ` At that point ${esc(d.club)} were <b>${ord(d.state.position)} of ${d.state.clubs}</b> after ${d.state.games_played} games (${d.state.ppg.toFixed(2)} points per game)${d.state.form != null ? `, form over the last 8 games ${sgn(d.state.form)} per game against expectation` : ""}.` : (d.state.form != null ? ` Form over the last 8 games of the previous season: ${sgn(d.state.form)} per game against expectation.` : "")) : ""}
      ${sug && sug !== d.situation ? ` <button class="linkbtn" id="hsugsit">The table says ${({ top: "top 30%", mid: "mid-table", bottom: "bottom fifth" })[sug]}: use that</button>` : ""}
      ${d.filtered_out ? ` <b>${d.filtered_out}</b> left out by the level and availability filters${d.bands_info ? ` (the level band holds ${Math.round(100 * d.bands_info.share_of_hires)}% of real hires)` : ""}.` : ""}
      ${d.incumbent && d.incumbent.length ? ` Left out as the club's manager${d.incumbent.length > 1 ? "s" : ""} at the time: ${d.incumbent.map(esc).join(", ")}.` : ""}</div>`;
    const ctxHtml = cx ? `<section class="card ctx"><div class="ctx-h"><b>What the model knows about ${esc(d.club)}</b><small class="cap">as of ${fd(cx.as_of)}${d.context_phase === "pre" && d.situation !== "pre" ? " (start of season: no mid-season data for this season)" : ""}; used for the expectation, the same for every candidate</small></div><div class="ctx-g">
      <div><span>Squad value</span><b>€${fmt(cx.squad_value_m)}m</b><small>in 2025 market euros</small></div><div><span>vs league average</span><b>${xr(cx.squad_vs_league)}</b><small>top-25 squad value</small></div>
      <div><span>Squad age</span><b>${cx.age != null ? cx.age.toFixed(1) : "-"}</b><small>top 25 players</small></div><div><span>Net spend, 12 months</span><b>${pc(cx.net_spend_12m)}</b><small>of squad value</small></div>
      <div><span>Last window net spend</span><b>${pc(cx.last_window_net)}</b><small>of squad value</small></div><div><span>Under-21 minutes</span><b>${cx.u21_minutes != null ? Math.round(100 * cx.u21_minutes) + "%" : "-"}</b><small>last 10 league games</small></div>
      <div><span>New signings' minutes</span><b>${cx.new_signing_minutes != null ? Math.round(100 * cx.new_signing_minutes) + "%" : "-"}</b><small>signed in the past year</small></div><div><span>Attendance vs league</span><b>${xr(cx.attendance_vs_league)}</b><small>past 12 months</small></div>
      <div><span>Managers, 3 years</span><b>${cx.managers_3y != null ? cx.managers_3y : "-"}</b><small>before this one</small></div><div><span>European games</span><b>${cx.european_games != null ? cx.european_games : "-"}</b><small>this season</small></div></div></section>` : "";
    if (d.view !== st.view) { st.view = d.view; document.querySelectorAll("#hview button").forEach(b => b.classList.toggle("on", b.dataset.k === st.view)); }
    document.querySelector('#hview button[data-k="squad"]').disabled = d.tier !== 1;
    const sel = $("#hs"); sel.style.display = ""; sel.innerHTML = d.seasons.slice().reverse().map(y => `<option value="${y}" ${y === d.season ? "selected" : ""}>${y}-${String(y + 1).slice(2)}</option>`).join("");
    const lo = Math.min(-0.1, ...d.rows.map(r => r.pred_lo)), hi = Math.max(0.2, ...d.rows.map(r => r.pred_hi)), X = v => 100 * (v - lo) / (hi - lo);
    const v = d.validation || {}, vo = d.validation_odds || {};
    $("#hbody").innerHTML = `<div class="pill-stats"><div class="ps"><span>Club</span><b style="font-size:20px">${esc(d.club)}</b></div><div class="ps y"><span>League, season</span><b style="font-size:20px">${esc(d.league)} ${d.label}</b></div>
      <div class="ps" title="Pre-season expected strength minus the league average, goals per game"><span>Strength vs league</span><b>${sgn(d.strong_team)}</b></div>
      <div class="ps y" title="Predicted points per game above expectation for a new manager with no record and average experience, in this situation"><span>Neutral new manager</span><b>${sgn(d.baseline)}</b></div>
      <div class="ps" title="The model's differences between candidates are scaled down to what held up on later hires"><span>Differences kept at</span><b>${Math.round(100 * d.calibration)}%</b></div><div class="ps y"><span>Candidates</span><b>${fmt(d.candidates)}</b></div></div>
      ${asof}${ctxHtml}<section class="card"><div class="tw"><table class="ft"><thead><tr><th>#</th><th>Manager</th><th>Last job</th><th class="r">Games</th><th class="r" title="Career points per game above expectation, shrunk">Track record</th>
        <th style="min-width:200px" title="Expected points per game above ${d.view === "squad" ? "the squad-value expectation" : "the pre-season rating expectation"} over the first 19 games; the bar is the uncertainty from his record">Predicted first 19 games</th>
        <th class="r" title="Expected extra points over 19 games; below it, the range 80% of 19-game runs would fall in">Points</th><th title="What puts him above or below the average candidate in this list">Why</th>
        ${d.brief_weights && Object.keys(d.brief_weights).length ? `<th title="How well he matches your brief, 0 to 100 (weighted percentiles within this list); below, the two strongest matches">Brief</th>` : ""}
        <th class="r" title="Predicted points per game here minus his average prediction at the other clubs in this league (same season and situation): who suits this club rather than any club. Below, the same over 19 games">Fit here</th>
        <th class="r" title="His points per game above expectation at clubs like this one (similar strength against their league, similar league level), shrunk; below, how many matches count as similar. Descriptive only: on later hires this did not predict results beyond the overall track record">At clubs like this</th>
        <th class="r" title="Strength of his last club minus this club's, goals per game on the one scale (best club so far below)">Level used to</th>
</tr></thead>
      <tbody>${d.rows.map((r, i) => `${d.sort === "pred" && (i === 0 || d.rows[i - 1].band !== r.band) ? `<tr class="bandrow b-${r.band.replace(" ", "-")}"><td colspan="${d.brief_weights && Object.keys(d.brief_weights).length ? 12 : 11}"><b>${({ "stands out": "Stands out", "typical": "Typical", "below typical": "Below typical" })[r.band]}</b> <small class="cap">${({ "stands out": "predicted part in the top fifth of real hires; on later hires this group beat the rest", "typical": "the middle three fifths; on later hires these could not be told apart", "below typical": "bottom fifth of real hires; on later hires this group did not reliably do worse than the middle" })[r.band]}${d.band_counts && d.band_counts[r.band] ? ` (${d.band_counts[r.band]})` : ""}</small></td></tr>` : ""}<tr class="link" data-id="${r.manager_id}"><td class="cap">${i + 1}</td><td><div class="nm">${avatar(r.name, r.photo)}<div><b>${esc(r.name)}</b><small title="First and last match in charge before the decision date">${r.first.slice(0, 4)}–${r.last.slice(0, 4)}</small>${d.sort !== "pred" ? `<div class="htags"><span class="tag band-${r.band.replace(" ", "-")}" title="Band from the prediction">${r.band}</span></div>` : ""}${tags(r) ? `<div class="htags">${tags(r)}</div>` : ""}</div></div></td><td>${esc(r.last_club || "")}<br><small class="cap">${esc(r.last_league || "")}</small></td><td class="r">${fmt(r.games)}</td>
        <td class="r">${sgn(r.track)}${r.coaching != null || r.budget != null ? `<br><small class="cap" title="Top flights 2012+: results beyond the XI fielded (coaching) and spending above the club's previous level in his jobs">${r.coaching != null ? "coaching " + sgn(r.coaching) : ""}${r.coaching != null && r.budget != null ? "<br>" : ""}${r.budget != null ? "spending " + sgn(r.budget) : ""}</small>` : ""}</td><td><span class="rng"><i class="z" style="left:${X(0)}%"></i><i class="b" style="left:${X(r.pred_lo)}%;width:${Math.max(0.5, X(r.pred_hi) - X(r.pred_lo))}%"></i><i class="d" style="left:${X(r.pred)}%"></i></span><small class="cap">${sgn(r.pred)} per game, ${sgn(r.vs_avg)} vs average candidate</small></td>
        <td class="r"><b>${r.pts19 >= 0 ? "+" : ""}${r.pts19.toFixed(1)}</b><br><small class="cap">${r.pts19_lo.toFixed(0)} to ${r.pts19_hi >= 0 ? "+" : ""}${r.pts19_hi.toFixed(0)}</small></td><td class="whys">${why(r.why)}</td>
        ${d.brief_weights && Object.keys(d.brief_weights).length ? `<td><b>${r.brief != null ? r.brief : "-"}</b><br><small class="cap">${(r.brief_notes || []).map(esc).join("; ")}</small></td>` : ""}
        <td class="r">${r.fit != null ? (r.fit >= 0 ? "+" : "−") + Math.abs(r.fit).toFixed(3) : "-"}<br><small class="cap">${r.fit != null ? (19 * r.fit >= 0 ? "+" : "−") + Math.abs(19 * r.fit).toFixed(2) + " pts" : ""}</small></td>
        <td class="r">${r.sim_record != null ? sgn(r.sim_record) : "-"}<br><small class="cap">${r.sim_games != null ? r.sim_games + " similar games" : ""}</small></td>
        <td class="r">${r.gap_last != null ? sgn(r.gap_last) : "-"}<br><small class="cap">best ${r.gap_best != null ? sgn(r.gap_best) : "-"}</small></td></tr>`).join("") || `<tr><td colspan="12" class="empty">No candidate fits.</td></tr>`}</tbody></table></div>
      <div class="note">${d.model === "extended" ? `<b>Model.</b> Full decision model (top flights from 2012): the expectation uses everything we know about the club (squad value and shape, players used, money spent in the last 12 months and the last transfer window, league, attendance, Europe, recent managers, style); a candidate's part uses his record, experience, career path, the transfer backing he has had and the level of club he is used to, and style fit with this squad. Once the club is fully described, candidates differ less than the simple model suggests. ` : `<b>Model.</b> Simple model (record, experience, career path), used where the full club data is not available (lower tiers, seasons before 2012-13). `}${d.brief_weights && Object.keys(d.brief_weights).length ? `<b>Your brief.</b> The brief score ranks how well each candidate matches what you asked for (percentiles within this list, weighted by importance); it is not a prediction of results, so read it next to the bands. Style and youth figures come from Transfermarkt line-ups and cover about half of managers; missing values count as the middle. ` : ""}${d.fit_sd != null ? `<b>Fit here.</b> Ordering by fit ranks who suits ${esc(d.club)} rather than any club. The differences are tiny here (typical spread ±${(19 * d.fit_sd).toFixed(2)} points over 19 games): the model, and the tests of record at similar clubs and in similar situations, find little evidence that a manager suits one kind of club more than another. ` : ""}<b>Bands.</b> Candidates are grouped by how their predicted part compares with real hires. Only the top band ("stands out") did better than the rest on hires the model never saw; the order inside a band is shown but is not reliable. <b>How to read it.</b> The prediction is points per game above ${d.view === "squad" ? "what the squad's market value predicts, so the club's money is held fixed (top flights only)" : "the club's pre-season rating expectation; this includes the resources a manager tends to bring, such as the spending boards give him"}, over the first 19 games.
        The reasons show what puts a candidate above or below the average candidate in the list.
        On hires from 2019 onwards that the model never saw, ${v.slope != null ? `the predicted differences held up at ${Math.round(100 * v.slope)}% of their size, and the top fifth of hires by this ranking did ${v.top_minus_bottom_fifth >= 0 ? "+" : ""}${v.top_minus_bottom_fifth.toFixed(2)} points per game better than the bottom fifth` : "the ranking was checked"}${vo.slope != null ? `; against bookmakers' odds ${Math.round(100 * vo.slope)}% of the difference remained, so the market prices only part of it` : ""}. The ranking is better at spotting upside than at flagging weak candidates.
        A single 19-game run is noisy: 80% of runs land within ±${(19 * d.range80).toFixed(0)} points of the expectation, so neighbouring candidates are not distinguishable. Candidates managed recently (last 3 years, 60+ reliable games); availability is unknown. "Same country" keeps managers who have worked in this club's country at a similar level; "Similar level" keeps managers whose last league is at most 0.4 goals per game stronger and 0.8 weaker. Career-path effects are capped at the range most past hires came from.</div></section>`;
    document.querySelectorAll("#hbody tr[data-id]").forEach(tr => tr.onclick = () => location.hash = "#/manager/" + tr.dataset.id);
    const sb = $("#hsugsit"); if (sb) sb.onclick = () => { st.sit = sug; document.querySelectorAll("#hsit button").forEach(b => b.classList.toggle("on", b.dataset.k === sug)); run(); };
  };
  let t; $("#hq").oninput = () => { clearTimeout(t); t = setTimeout(async () => { const v = $("#hq").value.trim(); if (v.length < 2) { $("#hsug").style.display = "none"; return; }
    const c = await api(`/api/clubs?q=${encodeURIComponent(v)}`); $("#hsug").innerHTML = c.slice(0, 12).map(x => `<a href="#/hire/${x.club_id}" data-c="${x.club_id}"><span>${esc(x.name)}</span><small>${esc(x.country || "")}</small></a>`).join("") || `<a><small>No club found</small></a>`; $("#hsug").style.display = ""; }, 200); };
  $("#hsug").onclick = e => { const a = e.target.closest("a[data-c]"); if (!a) return; e.preventDefault(); st.cid = +a.dataset.c; st.season = 0; $("#hsug").style.display = "none"; location.hash = "#/hire/" + st.cid; };
  $("#hs").onchange = e => { st.season = +e.target.value; run(); };
  const seg = (id, key) => $(id).onclick = e => { const k = e.target.dataset.k; if (!k || e.target.disabled) return; st[key] = k; document.querySelectorAll(id + " button").forEach(b => b.classList.toggle("on", b.dataset.k === k)); run(); };
  document.querySelectorAll("#hbrief select").forEach(sel => sel.onchange = () => {
    if (sel.dataset.w) st.brief[sel.dataset.w] = +sel.value; else if (sel.dataset.b === "max_age") st.max_age = +sel.value; else st.nat = sel.value;
    if (sel.dataset.w && +sel.value > 0 && st.sort === "pred") { st.sort = "brief"; document.querySelectorAll("#hsort button").forEach(b => b.classList.toggle("on", b.dataset.k === "brief")); }
    run(); });
  seg("#hsit", "sit"); seg("#hview", "view"); seg("#hpool", "pool"); seg("#hreal", "realism"); seg("#havail", "avail"); seg("#hsort", "sort");
  let t2; $("#hname").oninput = e => { st.q = e.target.value; clearTimeout(t2); t2 = setTimeout(run, 250); };
  run();
}

/* ---------- players (Transfermarkt export, top European leagues from 2012-13) ---------- */
const peur = v => v == null ? "n/a" : v >= 1e9 ? `€${(v / 1e9).toFixed(2)}bn` : v >= 1e6 ? `€${(v / 1e6).toFixed(v >= 1e8 ? 0 : 1)}m` : v >= 1e3 ? `€${Math.round(v / 1e3)}k` : `€${Math.round(v)}`;
const feeTxt = (fee, known) => !known ? `<span class="cap">unknown</span>` : fee > 0 ? peur(fee) : `<span class="cap">free or loan</span>`;
const growTxt = g => g == null ? `<span class="cap">-</span>` : `<span class="vo ${g >= 0 ? "up" : "dn"}">${g >= 0 ? "+" : "−"}${Math.abs(g * 100).toFixed(0)}%</span>`;
// peak value in 2025 money; peaks before 2011 have no football price index, so show the nominal peak and its year instead
const peakTxt = (m25, nom, yr) => m25 != null ? peur(m25) : nom != null ? `<span class="cap" title="Peak reached before 2011, when our football price index starts: nominal value, not adjusted">${peur(nom)}${yr ? ` (${yr})` : ""}</span>` : "n/a";
const plink = (id, name) => `<a href="#/player/${id}">${esc(name || "Unknown")}</a>`;
const clink = (id, name) => id != null ? `<a href="#/club/${id}">${esc(name || "")}</a>` : esc(name || "");
const PSRC = `Player data: Transfermarkt via the Kaggle "player-scores" export. Appearances cover the top European leagues, cups and Europe from 2012-13; market values are Transfermarkt estimates.`;

function valueChart(el, rows) {
  const pts = rows.filter(r => r.value != null).map(r => ({ t: Date.parse(r.date), v: r.value, m: r.market_2025, d: r.date }));
  if (pts.length < 2) { el.innerHTML = `<div class="empty">Not enough market values to draw.</div>`; return; }
  const W = 760, H = 260, pl = 56, pr = 14, pt = 16, pb = 30, t0 = pts[0].t, t1 = pts[pts.length - 1].t;
  const vmax = Math.max(...pts.map(p => Math.max(p.v, p.m || 0))) * 1.08;
  const x = t => pl + (t - t0) / Math.max(1, t1 - t0) * (W - pl - pr), y = v => pt + (1 - v / vmax) * (H - pt - pb);
  const line = k => pts.filter(p => p[k] != null).map((p, i) => `${i ? "L" : "M"}${x(p.t).toFixed(1)},${y(p[k]).toFixed(1)}`).join(" ");
  const grid = [0, .25, .5, .75, 1].map(f => `<line x1="${pl}" x2="${W - pr}" y1="${y(vmax * f)}" y2="${y(vmax * f)}" stroke="#ffffff10"/><text x="${pl - 8}" y="${y(vmax * f) + 4}" text-anchor="end" fill="#8c8b98" font-size="12">${f ? peur(vmax * f) : "0"}</text>`).join("");
  const y0 = new Date(t0).getFullYear(), y1 = new Date(t1).getFullYear(), st = Math.max(1, Math.ceil((y1 - y0 + 1) / 10)); let xt = "";
  for (let yr = y0 + 1; yr <= y1; yr += st) { const t = Date.UTC(yr, 0, 1); if (t > t0 && t < t1) xt += `<line x1="${x(t)}" x2="${x(t)}" y1="${pt}" y2="${H - pb}" stroke="#ffffff08"/><text x="${x(t)}" y="${H - 10}" text-anchor="middle" fill="#8c8b98" font-size="12">${yr}</text>`; }
  el.innerHTML = `<div style="position:relative"><svg viewBox="0 0 ${W} ${H}" width="100%" role="img" aria-label="Market value over time">${grid}${xt}
    <path d="${line("m")}" fill="none" stroke="#f3d977" stroke-width="1.8" stroke-dasharray="5 5"/><path d="${line("v")}" fill="none" stroke="#c9a7f2" stroke-width="2.4" stroke-linejoin="round"/>
    <line id="vh" y1="${pt}" y2="${H - pb}" stroke="#ffffff55" stroke-dasharray="4 5" style="display:none"/><circle id="vc" r="5" fill="#c9a7f2" stroke="#fff" stroke-width="2" style="display:none"/>
    <rect id="vr" x="${pl}" y="${pt}" width="${W - pl - pr}" height="${H - pt - pb}" fill="transparent"/></svg><div class="tt" id="vt" style="display:none"></div></div>
    <div class="legend"><span><i style="background:#c9a7f2"></i>market value at the time</span><span><i style="background:#f3d977"></i>in 2025 money (football transfer prices)</span></div>`;
  const svg = el.querySelector("svg"), tt = el.querySelector("#vt");
  svg.querySelector("#vr").addEventListener("mousemove", e => { const b = svg.getBoundingClientRect(), px = (e.clientX - b.left) / b.width * W; let p = pts[0]; for (const q of pts) if (Math.abs(x(q.t) - px) < Math.abs(x(p.t) - px)) p = q;
    const h = svg.querySelector("#vh"), c = svg.querySelector("#vc"); h.style.display = c.style.display = ""; h.setAttribute("x1", x(p.t)); h.setAttribute("x2", x(p.t)); c.setAttribute("cx", x(p.t)); c.setAttribute("cy", y(p.v));
    tt.style.display = ""; tt.style.left = (x(p.t) / W * b.width) + "px"; tt.style.top = "6px"; tt.style.transform = "translate(-50%,0)"; tt.innerHTML = `<b>${p.d}</b><br>${peur(p.v)}${p.m != null ? ` <small>(${peur(p.m)} in 2025 money)</small>` : ""}`; });
  svg.addEventListener("mouseleave", () => { tt.style.display = "none"; svg.querySelector("#vh").style.display = svg.querySelector("#vc").style.display = "none"; });
}

async function playersPage(q = "") {
  const st = { q, position: "", nat: "", club: "", age_min: "", age_max: "", active: false, sort: "value", dir: "desc", offset: 0 };
  view.innerHTML = `<div class="hero"><div><h1>Players</h1><p>Every player with a game in the top European leagues, cups or Europe since 2012-13 (Transfermarkt). Market values are Transfermarkt estimates.</p></div></div><div class="toolbar plbar"><input class="field" id="pq" placeholder="Search players, e.g. Kane" value="${esc(q)}" style="min-width:240px">
    <select class="field" id="ppos"><option value="">Any position</option></select>
    <input class="field" id="pnat" placeholder="Nationality" style="width:130px"><input class="field" id="pclub" placeholder="Current club" style="width:150px">
    <input class="field" id="pamin" type="number" min="15" max="45" placeholder="Age from" style="width:120px"><input class="field" id="pamax" type="number" min="15" max="45" placeholder="Age to" style="width:110px">
    <label class="cap"><input type="checkbox" id="pact"> Played in the last year</label>
    <select class="field" id="psort"><option value="value">Current value</option><option value="peak">Peak value (2025 money)</option><option value="apps">Appearances</option><option value="goals">Goals</option><option value="age">Age, youngest first</option><option value="name">Name</option></select><span class="cap" id="phead"></span></div>
  <section class="card"><div class="tw"><table><thead><tr><th>Player</th><th>Position</th><th class="r">Age</th><th>Nationality</th><th>Club (or last club)</th><th class="r">Value</th><th class="r" title="Highest Transfermarkt value, in 2025 money using football transfer price inflation">Peak, 2025 money</th><th class="r">Apps</th><th class="r">Goals</th></tr></thead><tbody id="prows"><tr><td colspan="9" class="loading">Loading...</td></tr></tbody></table></div>
  <div class="morebar"><button class="pill" id="pmore" style="display:none">Show more</button><span class="cap" id="pcnt"></span></div><div class="note">${PSRC} Apps and goals count only games in that data.</div></section>`;
  let seq = 0, posFilled = false;
  const row = r => `<tr class="link" data-h="#/player/${r.player_id}"><td><b>${plink(r.player_id, r.name)}</b></td><td>${esc(r.sub_position || r.position || "")}</td><td class="r">${r.age != null ? Math.floor(r.age) : "n/a"}</td><td>${esc(r.nationality || "")}</td><td>${clink(r.club_id, r.club)}</td><td class="r">${peur(r.value)}</td><td class="r">${peakTxt(r.peak_market_2025, r.peak, r.peak_year)}</td><td class="r">${r.apps ?? 0}</td><td class="r">${r.goals ?? 0}</td></tr>`;
  const run = async (more = false) => { const my = ++seq; if (!more) st.offset = 0;
    const p = new URLSearchParams({ q: st.q, position: st.position, nat: st.nat, club: st.club, active: st.active, sort: st.sort, dir: st.sort === "age" || st.sort === "name" ? "asc" : "desc", limit: 60, offset: st.offset });
    if (st.age_min) p.set("age_min", st.age_min); if (st.age_max) p.set("age_max", st.age_max);
    const d = await api("/api/players?" + p); if (my !== seq) return;
    if (!d.available) { view.innerHTML = `<div class="warn">Player tables are missing. Run research/tier_translation/player_tables.py, then reload.</div>`; return; }
    if (!posFilled) { $("#ppos").innerHTML += d.positions.map(x => `<option>${esc(x)}</option>`).join(""); posFilled = true; }
    $("#prows").innerHTML = (more ? $("#prows").innerHTML : "") + (d.rows.map(row).join("") || (more ? "" : `<tr><td colspan="9" class="empty">No player fits these filters. Search ignores accents, so "aguero" finds Agüero; player data starts in 2012-13.</td></tr>`));
    st.offset += d.rows.length; $("#pmore").style.display = st.offset < d.total ? "" : "none";
    $("#pcnt").textContent = `${fmt(Math.min(st.offset, d.total))} of ${fmt(d.total)}`; $("#phead").textContent = `${fmt(d.total)} player${d.total === 1 ? "" : "s"}` + (d.close_to && d.close_to.length ? `, showing close spellings: ${d.close_to.join(", ")}` : ""); };
  let t; const deb = () => { clearTimeout(t); t = setTimeout(() => { st.q = $("#pq").value.trim(); st.nat = $("#pnat").value.trim(); st.club = $("#pclub").value.trim(); st.age_min = $("#pamin").value; st.age_max = $("#pamax").value;
    history.replaceState(null, "", st.q ? "#/players?q=" + encodeURIComponent(st.q) : "#/players"); run(); }, 250); };
  ["#pq", "#pnat", "#pclub", "#pamin", "#pamax"].forEach(s => $(s).oninput = deb);
  $("#ppos").onchange = e => { st.position = e.target.value; run(); }; $("#psort").onchange = e => { st.sort = e.target.value; run(); }; $("#pact").onchange = e => { st.active = e.target.checked; run(); };
  $("#pmore").onclick = () => run(true);
  $("#prows").onclick = e => { if (e.target.closest("a")) return; const tr = e.target.closest("tr[data-h]"); if (tr) location.hash = tr.dataset.h; };
  await run();
}

async function playerPage(id) {
  const d = await api(`/api/player/${id}`);
  if (!d.available) { view.innerHTML = `<div class="warn">Player tables are missing.</div>`; return; }
  const i = d.info, recent = i.last_app && (Date.now() - Date.parse(i.last_app)) < 400 * 864e5;
  const bio = [i.sub_position || i.position, i.born ? `born ${i.born}${i.age != null ? ` (${Math.floor(i.age)})` : ""}` : null, i.nationality, i.foot ? `${i.foot} foot` : null, i.height ? `${i.height} cm` : null, i.caps ? `${i.caps} caps` : null].filter(Boolean).map(esc).join(" · ");
  view.innerHTML = `<a class="cap" href="#/players">Back to players</a>
  <div class="hero" style="margin-top:14px"><div class="ph">${esc(initials(i.name))}</div><div><h1>${esc(i.name)}</h1><p>${bio}</p><p>${i.club ? (recent ? `Now at ${clink(i.club_id, i.club)}${i.contract ? `, contract to ${i.contract}` : ""}` : `Last club on Transfermarkt: ${clink(i.club_id, i.club)}`) : ""}${i.last_app ? `${i.club ? " · " : ""}last game in the data ${i.last_app}` : ""}</p></div></div>
  <div class="pill-stats"><div class="ps"><span>Market value</span><b>${peur(i.value)}</b></div><div class="ps y" title="Highest Transfermarkt value${i.peak_date ? ", " + i.peak_date : ""}, in 2025 money"><span>Peak, 2025 money</span><b>${peakTxt(i.peak_market_2025, i.peak, i.peak_date ? i.peak_date.slice(0, 4) : null)}</b></div><div class="ps"><span>Appearances</span><b>${fmt(i.apps)}</b></div><div class="ps y"><span>Goals</span><b>${fmt(i.goals)}</b></div><div class="ps"><span>Assists</span><b>${fmt(i.assists)}</b></div><div class="ps y"><span>Minutes</span><b>${fmt(i.minutes)}</b></div></div>
  <section class="card"><div class="hd"><h3>Market value</h3><span class="cap">${i.peak ? `peak ${peur(i.peak)}${i.peak_date ? " in " + i.peak_date.slice(0, 4) : ""}` : ""}</span></div><div id="pvc"></div></section>
  <div class="grid" style="grid-template-columns:1fr 1fr;margin-top:20px">
    <section class="card"><div class="hd"><h3>Managers he played under</h3><span class="cap">most minutes first</span></div>${d.managers.length ? `<table><tr><th>Manager</th><th>Club</th><th class="r">Games</th><th class="r">Starts</th><th class="r">Minutes</th><th class="r">G+A</th><th>When</th></tr>${d.managers.map(m => `<tr><td><a href="#/manager/${m.manager_id}">${esc(m.name || "?")}</a></td><td>${esc(m.clubs || "")}</td><td class="r">${m.games}</td><td class="r">${m.starts}</td><td class="r">${fmt(m.minutes)}</td><td class="r">${m.goals + m.assists}</td><td><small>${m.first.slice(0, 4)}${m.last.slice(0, 4) !== m.first.slice(0, 4) ? "-" + m.last.slice(0, 4) : ""}</small></td></tr>`).join("")}</table><div class="note">Matched by the manager's name on each game; caretakers can be missing.</div>` : `<div class="empty">No games with a known manager.</div>`}</section>
    <section class="card"><div class="hd"><h3>Transfers</h3><span class="cap">${d.transfers.length}</span></div>${d.transfers.length ? `<table><tr><th>Date</th><th>From</th><th>To</th><th class="r">Fee</th><th class="r" title="Fee in 2025 money (football transfer prices)">2025 money</th><th class="r">Value then</th></tr>${d.transfers.map(x => `<tr><td>${x.date}</td><td>${clink(x.from_id, x.from_club)}</td><td>${clink(x.to_id, x.to_club)}</td><td class="r">${feeTxt(x.fee, x.fee_known)}</td><td class="r">${x.fee > 0 ? peur(x.fee_market_2025) : ""}</td><td class="r">${peur(x.value)}</td></tr>`).join("")}</table>` : `<div class="empty">No transfers on record.</div>`}</section>
  </div>
  <section class="card" style="margin-top:20px"><div class="hd"><h3>Seasons</h3><span class="cap">games in the data only</span></div>${d.seasons.length ? `<div class="tw"><table><tr><th>Season</th><th>Club</th><th class="r">Age</th><th class="r">Apps</th><th class="r">Starts</th><th class="r">Minutes</th><th class="r">Goals</th><th class="r">Assists</th><th class="r">League</th><th class="r">Cups</th><th class="r">Europe</th><th class="r">Value</th></tr>${d.seasons.map(s => `<tr><td>${s.club_id != null ? `<a href="#/club/${s.club_id}/season/${s.season}">${s.label}</a>` : s.label}</td><td${s.club_id == null ? ' title="A team missing from the Transfermarkt club list, usually a national side at a tournament or a small club in a cup or qualifying game"' : ""}>${clink(s.club_id, s.club)}</td><td class="r">${s.age != null ? Math.floor(s.age) : ""}</td><td class="r">${s.apps}</td><td class="r">${s.starts}</td><td class="r">${fmt(s.minutes)}</td><td class="r">${s.goals}</td><td class="r">${s.assists}</td><td class="r">${s.league_apps}</td><td class="r">${s.cup_apps}</td><td class="r">${s.europe_apps}</td><td class="r">${peur(s.value)}</td></tr>`).join("")}</table></div>` : `<div class="empty">No appearances in the data.</div>`}<div class="note">${PSRC}</div></section>`;
  valueChart($("#pvc"), d.values);
}

async function squadSection(cid, yr) {
  const el = $("#squad"); if (!el) return; let d; try { d = await api(`/api/club/${cid}/season/${yr}/squad`); } catch (e) { return; }
  if (!d.available || (!d.players.length && !d.arrivals.length && !d.departures.length)) { el.innerHTML = yr < 2012 ? "" : `<section class="card" style="margin-top:20px"><div class="hd"><h3>Squad</h3></div><div class="empty">No player data for this club and season. Player data covers the top European leagues from 2012-13.</div></section>`; return; }
  const mv = (rows, dir) => rows.length ? `<table class="mini"><tr><th>Player</th><th>${dir === "in" ? "From" : "To"}</th><th>Date</th><th class="r">Fee</th></tr>${rows.map(x => `<tr><td>${plink(x.player_id, x.name)}</td><td>${esc(x.club || "")}</td><td><small>${x.date}</small></td><td class="r">${feeTxt(x.fee, x.fee_known)}</td></tr>`).join("")}</table>` : `<div class="empty">None on record.</div>`;
  el.innerHTML = `<section class="card" style="margin-top:20px"><div class="hd"><h3>Squad</h3><span class="cap">${d.players.length} players used, most minutes first</span></div>${d.players.length ? `<div class="tw"><table><tr><th>Player</th><th>Position</th><th class="r">Age</th><th class="r">Apps</th><th class="r">Starts</th><th class="r">Minutes</th><th class="r">Goals</th><th class="r">Assists</th><th class="r">League apps</th><th class="r">Value</th></tr>${d.players.map(p => `<tr><td>${plink(p.player_id, p.name)}</td><td>${esc(p.position || "")}</td><td class="r">${p.age != null ? Math.floor(p.age) : ""}</td><td class="r">${p.apps}</td><td class="r">${p.starts}</td><td class="r">${fmt(p.minutes)}</td><td class="r">${p.goals}</td><td class="r">${p.assists}</td><td class="r">${p.league_apps}</td><td class="r">${peur(p.value)}</td></tr>`).join("")}</table></div>` : `<div class="empty">No appearances stored.</div>`}</section>
  <div class="grid" style="grid-template-columns:1fr 1fr;margin-top:20px"><section class="card"><div class="hd"><h3>Arrivals</h3><span class="cap">June to the next May · fees ${peur(d.spent)}</span></div>${mv(d.arrivals, "in")}</section><section class="card"><div class="hd"><h3>Departures</h3><span class="cap">fees ${peur(d.received)}</span></div>${mv(d.departures, "out")}</section></div>
  <div class="note">${PSRC} "Free or loan" means a fee of zero on Transfermarkt.</div>`;
}

async function managerPlayers(mid) {
  const el = $("#mpl"); if (!el) return; let d; try { d = await api(`/api/manager/${mid}/players`); } catch (e) { return; }
  if (!d.available) return; const s = d.summary;
  if (!s.players && !s.signings && !s.debuts) { el.innerHTML = `<section class="card" style="margin-top:20px"><div class="hd"><h3>Players</h3></div><div class="empty">No player data for this manager. Player data covers the top European leagues from 2012-13.</div></section>`; return; }
  el.innerHTML = `<section class="card" style="margin-top:20px"><div class="hd"><h3>Players</h3><div class="seg" id="mpt"><button data-k="used" class="on">Most used (${s.players})</button><button data-k="sign">Signings (${s.signings})</button><button data-k="deb">Youth debuts (${s.debuts})</button></div></div>
    <div class="pill-stats"><div class="ps"><span>Paid signings</span><b>${s.paid_signings}</b></div><div class="ps y"><span>Fees paid</span><b>${peur(s.fees)}</b></div><div class="ps" title="Fees in 2025 money, using football transfer price inflation"><span>In 2025 money</span><b>${peur(s.fees_market_2025)}</b></div><div class="ps y" title="Median change in market value one year after arriving, over ${s.growth_n} signings with values both times"><span>Value after 1 year</span><b>${s.median_growth_1y == null ? "n/a" : (s.median_growth_1y >= 0 ? "+" : "−") + Math.abs(s.median_growth_1y * 100).toFixed(0) + "%"}</b></div><div class="ps"><span>Youth debuts</span><b>${s.debuts}</b></div></div>
    <div id="mpb"></div><div class="note">Signings are players who joined his club from 30 days before his first game to his last game, so some were arranged before he arrived. Youth debuts are first senior games at age 21 or under, for players not bought for a fee. ${PSRC}</div></section>`;
  const body = k => { const b = $("#mpb");
    if (k === "used") b.innerHTML = d.most_used.length ? `<table><tr><th>Player</th><th>Club</th><th class="r">Games</th><th class="r">Starts</th><th class="r">Minutes</th><th class="r">Goals</th><th class="r">Assists</th><th>When</th></tr>${d.most_used.map(p => `<tr><td>${plink(p.player_id, p.name)}</td><td>${esc(p.clubs || "")}</td><td class="r">${p.games}</td><td class="r">${p.starts}</td><td class="r">${fmt(p.minutes)}</td><td class="r">${p.goals}</td><td class="r">${p.assists}</td><td><small>${p.first.slice(0, 4)}-${p.last.slice(0, 4)}</small></td></tr>`).join("")}</table>` : `<div class="empty">No games matched to this manager.</div>`;
    else if (k === "sign") b.innerHTML = d.signings.length ? `<div class="tw"><table><tr><th>Date</th><th>Player</th><th>From</th><th>To</th><th class="r">Fee</th><th class="r">2025 money</th><th class="r">Value then</th><th class="r">1 year later</th><th class="r">Change</th></tr>${d.signings.map(x => `<tr><td>${x.date}</td><td>${plink(x.player_id, x.name)}</td><td>${esc(x.from_club || "")}</td><td>${esc(x.to_club || "")}</td><td class="r">${feeTxt(x.fee, x.fee_known)}</td><td class="r">${x.fee > 0 ? peur(x.fee_market_2025) : ""}</td><td class="r">${peur(x.value)}</td><td class="r">${x.value_1y != null ? peur(x.value_1y) : `<span class="cap">-</span>`}</td><td class="r">${growTxt(x.growth_1y)}</td></tr>`).join("")}</table></div>` : `<div class="empty">No signings on record.</div>`;
    else b.innerHTML = d.debuts.length ? `<table><tr><th>Date</th><th>Player</th><th>Club</th><th class="r">Age</th><th class="r" title="Highest Transfermarkt value later reached, in 2025 money">Peak value, 2025 money</th></tr>${d.debuts.map(x => `<tr><td>${x.date}</td><td>${plink(x.player_id, x.name)}</td><td>${clink(x.club_id, x.club)}</td><td class="r">${x.age != null ? Math.floor(x.age) : ""}</td><td class="r">${peur(x.peak_market_2025)}</td></tr>`).join("")}</table>` : `<div class="empty">No youth debuts on record.</div>`; };
  $("#mpt").onclick = e => { const k = e.target.dataset.k; if (!k) return; $("#mpt").querySelectorAll("button").forEach(x => x.classList.toggle("on", x.dataset.k === k)); body(k); };
  body("used");
}

/* ---------- router ---------- */
async function route() {
  const raw = location.hash.replace(/^#\/?/, ""), [h, qs = ""] = raw.split("?"), [p, arg, sub, yr] = h.split("/"), qp = new URLSearchParams(qs);
  if (S.lastPath !== h) { if (S.lastPath !== undefined) window.scrollTo(0, 0); S.lastPath = h; }  // new page: start at the top
  document.querySelectorAll("#nav a[data-r]").forEach(a => a.classList.toggle("on", a.dataset.r === (p === "manager" ? "managers" : p === "player" ? "players" : p === "club" ? "clubs" : p === "competition" ? "competitions" : p || "")));
  { const nav = $("#nav"), on = nav.querySelector("a.on"); if (on && (on.offsetLeft < nav.scrollLeft || on.offsetLeft + on.offsetWidth > nav.scrollLeft + nav.clientWidth)) nav.scrollLeft = on.offsetLeft - 12; }
  try {
    if (!S.meta) S.meta = await api("/api/meta");
    if (p === "finder") await finderPage(); else if (p === "leagues") await leaguesPage(); else if (p === "rankings") await rankingsPage(); else if (p === "hire") await hirePage(arg ? +arg : null); else if (p === "managers") await managersPage(qp.get("q") || ""); else if (p === "manager") await managerPage(+arg); else if (p === "players") await playersPage(qp.get("q") || ""); else if (p === "player") await playerPage(+arg);
    else if (p === "competitions") await competitionsPage(); else if (p === "competition" && sub) await competitionSeasonPage(+arg, +sub, qp.get("club") ? +qp.get("club") : null); else if (p === "competition") await competitionPage(+arg); else if (p === "clubs") await clubsPage(); else if (p === "club" && sub === "season") await seasonPage(+arg, +yr); else if (p === "club") await clubPage(+arg); else await overview();
  } catch (e) { view.innerHTML = `<div class="warn">Could not load this page: ${esc(e.message)}. Check that the database is running (start_db.command) and reload.</div>`; }
}
$("#levels").onchange = e => { S.levels = e.target.value; localStorage.setItem("levels", S.levels); route(); };
// top search: suggestions as you type on any page; Enter opens Managers with the search in the address (works from every page, and can be shared)
$("#gsearch").onsubmit = e => { e.preventDefault(); $("#gsug").style.display = "none"; const v = $("#gq").value.trim(), h = v ? "#/managers?q=" + encodeURIComponent(v) : "#/managers";
  if (location.hash === h) route(); else location.hash = h; };
{ let gt, gseq = 0; const box = document.createElement("div"); box.id = "gsug"; box.className = "sug gsug"; box.style.display = "none"; $("#gsearch").appendChild(box);
  $("#gq").oninput = () => { clearTimeout(gt); const v = $("#gq").value.trim(); if (v.length < 2) { box.style.display = "none"; return; }
    gt = setTimeout(async () => { const my = ++gseq; let d, pl; try { [d, pl] = await Promise.all([api(`/api/managers?q=${encodeURIComponent(v)}&levels=${S.levels}`), api(`/api/players?q=${encodeURIComponent(v)}&limit=4`).catch(() => null)]); } catch (e) { return; }
      if (my !== gseq) return;
      const pr = pl && pl.available ? pl.rows : [];
      box.innerHTML = (d.length && pr.length ? `<div class="sh">Managers</div>` : "") + d.slice(0, pr.length ? 5 : 8).map(m => `<a href="#/manager/${m.manager_id}"><span>${esc(m.name)}</span><small>${esc(m.club || "")}${m.first ? ` · ${m.first}-${m.last}` : ""}</small></a>`).join("") +
        (d.length ? `<a href="#/managers?q=${encodeURIComponent(v)}" class="all"><small>${d.length === 1 ? "Open in Managers" : `All ${d.length >= 60 ? "60+" : d.length} matches`}</small></a>` : pr.length ? "" : `<a><small>No manager or player found</small></a>`) +
        (pr.length ? `<div class="sh">Players</div>` + pr.map(r => `<a href="#/player/${r.player_id}"><span>${esc(r.name)}</span><small>${esc(r.sub_position || r.position || "")}${r.club ? ` · ${esc(r.club)}` : ""}</small></a>`).join("") + (pl.total > pr.length ? `<a href="#/players?q=${encodeURIComponent(v)}" class="all"><small>All ${fmt(pl.total)} players</small></a>` : "") : "");
      box.style.display = ""; }, 180); };
  box.onclick = e => { if (e.target.closest("a[href]")) { box.style.display = "none"; $("#gq").blur(); } };
  document.addEventListener("click", e => { if (!e.target.closest("#gsearch")) box.style.display = "none"; });
  $("#gq").onkeydown = e => { if (e.key === "Escape") box.style.display = "none"; }; }
addEventListener("hashchange", route); route();
