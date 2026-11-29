import { depthChart, hbars, siteMap, esc } from './charts.js';

// ---------------------------------------------------------------------------
// helpers
// ---------------------------------------------------------------------------
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.from(r.querySelectorAll(s));
const view = () => $('#view');

const CATEGORIES = ['Education', 'Water', 'Energy', 'Health', 'Climate', 'Infrastructure', 'Local', 'Emergency'];
// Risk as certainty of impact (see README): which evidence a cause split accepts.
const EVIDENCE_CHOICES = [['satellite', 'Measured only'], ['reported', 'Measured or reported'], ['', 'Also unproven']];
const EVIDENCE_HELP = {
  satellite: 'Lowest risk: only projects whose impact is measured, for example by satellite.',
  reported: 'Measured projects plus figures reported by the NGO. Leaves out untested estimates.',
  '': 'Also new and untested projects. Less certain, but they can do the most good per euro.',
};
const EVIDENCE_SHORT = { satellite: 'measured', reported: 'reported', estimate: 'unproven' };
const SOURCE_LABEL = { satellite: 'Satellite-measured', reported: 'NGO-reported', estimate: 'Estimate' };
const SAMPLE_PNL = `# who,pnl_eur    handle | desk:<desk> | all   (losses are not deducted)
desk:Options EU,48000
desk:Futures,21500
desk:ETF,30250
all,12000
chen,1200
elif,-800`;

const fmt = {
  eur(v, digits) {
    if (v == null || Number.isNaN(Number(v))) return '—';
    const n = Number(v);
    const d = digits ?? (Math.abs(n) < 100 && n % 1 !== 0 ? 2 : 0);
    return '€' + n.toLocaleString('en-GB', { minimumFractionDigits: d, maximumFractionDigits: d });
  },
  compactEur(v) {
    if (v == null) return '—';
    const a = Math.abs(v);
    if (a >= 1e6) return '€' + (v / 1e6).toFixed(1) + 'm';
    if (a >= 1e4) return '€' + Math.round(v / 1e3) + 'k';
    if (a >= 1e3) return '€' + (v / 1e3).toFixed(1) + 'k';
    return '€' + Math.round(v);
  },
  num(v, d = 0) {
    if (v == null || Number.isNaN(Number(v))) return '—';
    return Number(v).toLocaleString('en-GB', { minimumFractionDigits: d, maximumFractionDigits: d });
  },
  pct(v, d = 0) {
    return v == null ? '—' : (v * 100).toFixed(d) + '%';
  },
  units(v) {
    if (v == null) return '—';
    return v >= 100 ? fmt.num(v, 0) : v >= 10 ? fmt.num(v, 1) : fmt.num(v, 2);
  },
  // counts of people, hectares, meals: whole numbers once they are big enough
  qty(v) {
    if (v == null) return '—';
    return v >= 10 ? fmt.num(v, 0) : v >= 1 ? fmt.num(v, 1) : fmt.num(v, 2);
  },
  price(v) {
    return fmt.eur(v, v < 100 && v % 1 !== 0 ? 2 : 0);
  },
  time(iso) {
    if (!iso) return '';
    const t = new Date(iso);
    const hm = t.toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' });
    if (t.toDateString() === new Date().toDateString()) return hm;
    const recent = Date.now() - t.getTime() < 6 * 864e5;
    return (recent ? t.toLocaleDateString('en-GB', { weekday: 'short' }) : t.toLocaleDateString('en-GB', { day: '2-digit', month: 'short' })) + ' ' + hm;
  },
};

const safeUrl = (u) => (/^https?:\/\//i.test(u || '') ? u : null);
// "2.33 × borehole" or "29% of a girl-year": donations pool into fractions of a unit.
const unitsText = (units, unit) => {
  if (units == null) return '—';
  if (units >= 0.995) return `${fmt.units(units)} × ${esc(unit)}`;
  const pct = units * 100;
  return `${pct < 1 ? '<1' : Math.round(pct)}% of ${/^[aeiou]/i.test(unit || '') ? 'an' : 'a'} ${esc(unit)}`;
};
const sourceBadge = (s) => `<span class="badge ${esc(s)}">${esc(SOURCE_LABEL[s] || s)}</span>`;
// NGO grade from the co-funding scorecard (app/rating.py): A grades are well backed, B and CCC fragile.
const gradeBadge = (g) => (g ? `<span class="grade ${/^A/.test(g) ? 'hi' : /^BB/.test(g) ? 'mid' : 'lo'}" title="NGO rating">${esc(g)}</span>` : '');
const sroiText = (x) => (x == null ? '—' : `${fmt.num(x, 1)} : 1`);
const ratingBlock = (r) => (!r ? '' : `
  <div class="row" style="gap:10px;margin-bottom:6px">${gradeBadge(r.grade)}<span class="small">${fmt.pct(r.pd)} risk that the NGO is gone within 3 years · score ${fmt.num(r.score, 0)}</span></div>
  <table class="ladder"><tbody>${r.factors.map((f, i) => `<tr><td class="small">${esc(f.label)}</td>
    <td class="num small ${f.points < 0 ? 'neg' : ''}">${i && f.points > 0 ? '+' : ''}${fmt.num(f.points, f.points % 1 ? 1 : 0)}</td></tr>`).join('')}</tbody></table>
  <div class="small muted" style="margin-top:6px">${r.funders.length
    ? `Co-funders: ${r.funders.map((f) => `${esc(f.name)} (${esc(f.kind_label)}, ${fmt.compactEur(f.annual_eur)} a year${f.since ? ' since ' + f.since : ''})`).join(' · ')}`
    : 'No co-funders on file.'}</div>`);
// Measurements on a project page: the latest solar check with its site maps, then the rest.
const VERDICT_CLASS = { verified: 'hi', partial: 'mid', missing: 'lo' };
const solarBlock = (m) => {
  const c = m.solar;
  // Zoom both maps to the arrays, at the same scale, so a small mini-grid is still visible.
  const reach = Math.max(0, ...[...c.map.before, ...c.map.after].map((a) => Math.max(Math.abs(a.x) + a.w / 2, Math.abs(a.y) + a.h / 2)));
  const extent = Math.min(c.radius_m, Math.max(60, reach * 1.15));
  const side = (key) => `<figure>${siteMap(c.map[key], c.radius_m, { extent })}
    <figcaption>${esc(c[key].date || key)} · ${plural(c[key].arrays, 'array')} · ${fmt.num(c[key].kwp, 1)} kWp</figcaption></figure>`;
  return `
    <div class="row" style="gap:8px;margin-bottom:8px"><span class="grade ${VERDICT_CLASS[c.verdict] || ''}">${esc(c.verdict_label)}</span>
      <span class="small">${fmt.num(c.new.kwp, 1)} of ${fmt.num(c.reported_kwp, 0)} kWp reported found (${c.share_pct ?? Math.round(c.share * 100)}%) · checked ${fmt.time(m.created_at)}</span></div>
    <div class="site-maps">${side('before')}${side('after')}</div>
    <div class="legend"><span><i style="background:var(--bid)"></i>new since the first image</span><span><i style="background:var(--dim)"></i>already there</span><span>+ project location · arrays count within ${fmt.num(c.radius_m, 0)} m</span></div>
    <p class="small muted" style="margin-top:6px">${plural(c.new.arrays, 'new array')} with ${fmt.num(c.new.panel_m2, 0)} m² of panels.
      ${c.credit < 1 ? `The project keeps ${fmt.pct(c.credit)} of its impact score.` : 'The project keeps its full impact score.'}
      Imagery: ${esc(c.after.source || 'not given')}, ${fmt.num(c.after.gsd_m, 2)} m per pixel${c.model ? ` · detector: ${esc(c.model)}` : ''}.
      Arrays below ${fmt.pct(c.min_confidence)} confidence are not counted.</p>`;
};
const evidenceBlock = (p) => {
  const ms = p.measurements || [];
  if (!ms.length && !p.solar_kwp) return '';
  const check = ms.find((m) => m.solar);
  const rest = ms.filter((m) => m !== check);
  return `<div class="section"><h3>Impact evidence <small>${check ? 'solar check from satellite images' : 'measurements, newest first'}</small></h3>
    ${check ? solarBlock(check) : p.solar_kwp ? `<div class="small muted">${esc(p.ngo_name)} reports ${fmt.num(p.solar_kwp, 0)} kWp of solar panels at this site. Not checked yet.</div>` : ''}
    ${rest.length ? `<table class="ladder" style="margin-top:8px"><tbody>${rest.map((m) => `<tr>
      <td class="small dim mono" style="width:90px">${fmt.time(m.created_at)}</td><td class="small">${esc(m.summary)}</td></tr>`).join('')}</tbody></table>` : ''}
  </div>`;
};

const kpi = (label, value, sub = '', cls = '') =>
  `<div class="kpi ${cls}"><label>${esc(label)}</label><b>${value}</b><small>${esc(sub)}</small></div>`;
const fact = (label, value, sub = '') =>
  `<div class="fact"><label>${esc(label)}</label><b>${value}</b><small>${esc(sub)}</small></div>`;
const notice = (title, text) =>
  `<section class="panel" style="max-width:640px;margin:48px auto;text-align:center"><h2>${esc(title)}</h2><p class="muted" style="margin-top:8px">${esc(text)}</p></section>`;
const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

const state = {
  userId: Number(localStorage.getItem('ix.user')) || null,
  users: [],
  me: null,
  market: null,
  tape: [],
  project: null,
  selectedId: Number(localStorage.getItem('ix.project')) || null,
  category: null,
  ticket: { source: 'profit_share', mode: 'direct', amount: '250', limit: '', anonymous: false },
  seenFillId: 0,
  poll: null,
  split: { source: 'profit_share', amounts: {}, anonymous: false, evidence: '' },
  splitPreview: null,
};

async function api(path, { method = 'GET', body } = {}) {
  const res = await fetch('/api' + path, {
    method,
    headers: { 'Content-Type': 'application/json', ...(state.userId ? { 'X-User': String(state.userId) } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  let data = {};
  try {
    data = await res.json();
  } catch (_) {
    /* empty body */
  }
  if (!res.ok) throw new Error(data.error || `${res.status} ${res.statusText}`);
  return data;
}

function toast(html, kind = 'ok') {
  const el = $('#toast');
  el.className = `toast ${kind}`;
  el.innerHTML = html;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => el.classList.add('hidden'), kind === 'err' ? 6000 : 4500);
}

async function attempt(fn) {
  try {
    return await fn();
  } catch (err) {
    toast(esc(err.message), 'err');
    return null;
  }
}

// Disable a form's buttons while its request runs (no double credits on double-click).
async function withBusy(el, fn) {
  const buttons = el ? $$('button', el) : [];
  buttons.forEach((b) => (b.disabled = true));
  try {
    return await attempt(fn);
  } finally {
    buttons.forEach((b) => (b.disabled = false));
  }
}

// ---------------------------------------------------------------------------
// persona + wallet
// ---------------------------------------------------------------------------
async function loadUsers() {
  state.users = await api('/users');
  if (!state.users.some((u) => u.id === state.userId)) {
    state.userId = state.users.find((u) => u.role === 'employee')?.id ?? state.users[0]?.id;
  }
  renderPersona();
}

function renderPersona() {
  const groups = { employee: 'Employees', ngo: 'NGOs', admin: 'Charity committee' };
  $('#persona').innerHTML = Object.entries(groups)
    .map(([role, label]) => `<optgroup label="${label}">${state.users
      .filter((u) => u.role === role)
      .map((u) => `<option value="${u.id}" ${u.id === state.userId ? 'selected' : ''}>${esc(u.name)}${u.desk ? ' · ' + esc(u.desk) : ''}${u.ngo_status === 'pending' ? ' (pending)' : ''}</option>`)
      .join('')}</optgroup>`)
    .join('');
}

async function setPersona(id) {
  state.userId = id;
  localStorage.setItem('ix.user', String(id));
  state.split = { source: 'profit_share', amounts: {}, anonymous: false, evidence: '' };
  state.splitPreview = null;
  renderPersona();
  await refreshMe();
}

async function refreshMe() {
  state.me = await api('/me');
  const el = $('#wallet');
  const me = state.me;
  if (me.role === 'employee') {
    el.innerHTML = Object.values(me.balances)
      .map((b) => `<div class="pill" title="${esc(b.label)}: available to donate"><span>${esc(b.label)}</span><b>${fmt.eur(b.available)}</b></div>`)
      .join('');
    const t = state.ticket;
    if (me.balances[t.source].available <= 0 && me.balances.charity_day.available > 0) t.source = 'charity_day';
  } else {
    el.innerHTML = `<span class="role-pill">${me.role === 'admin' ? 'Charity committee' : 'NGO · ' + esc(me.ngo?.name || '')}</span>`;
  }
}

// ---------------------------------------------------------------------------
// router
// ---------------------------------------------------------------------------
const routes = { market: renderMarket, portfolio: renderPortfolio, impact: renderImpact, submit: renderSubmit, admin: renderAdmin };

async function route() {
  const name = location.hash.replace(/^#\/?/, '').split('/')[0] || 'market';
  const key = routes[name] ? name : 'market';
  $$('#nav a').forEach((a) => a.classList.toggle('active', a.getAttribute('href') === '#/' + key));
  clearInterval(state.poll);
  state.poll = null;
  try {
    await routes[key]();
  } catch (err) {
    view().innerHTML = `<div class="panel error">${esc(err.message)}</div>`;
  }
}

// ---------------------------------------------------------------------------
// market
// ---------------------------------------------------------------------------
async function renderMarket() {
  view().innerHTML = `
    <div class="kpis" id="kpis"></div>
    <div class="cats" id="cats"></div>
    <div class="market-grid">
      <section class="panel" id="instruments"></section>
      <section class="panel" id="detail"></section>
      <aside class="side">
        <section class="panel" id="ticket"></section>
        <section class="panel" id="tape"></section>
      </aside>
    </div>`;
  await refreshMarket();
  drawTicket();
  state.poll = setInterval(() => {
    if (!document.hidden) refreshMarket().catch(() => {});
  }, 2500);
}

function bestValueId(market) {
  const ranked = market.projects.filter((p) => p.best_impact_price != null).sort((a, b) => a.best_impact_price - b.best_impact_price);
  return ranked[0]?.id ?? market.projects[0]?.id ?? null;
}

async function refreshMarket() {
  const [market, tape] = await Promise.all([api('/market'), api('/tape?limit=25')]);
  state.market = market;
  state.tape = tape;
  if (!market.projects.some((p) => p.id === state.selectedId)) state.selectedId = bestValueId(market);
  state.project = state.selectedId ? await api(`/projects/${state.selectedId}`) : null;
  if (!$('#kpis')) return; // navigated away meanwhile
  drawKpis();
  drawCats();
  drawInstruments();
  drawDetail();
  drawTape();
  updateTicketPreview();
}

function drawKpis() {
  const t = state.market.totals;
  const best = state.market.projects.find((p) => p.id === bestValueId(state.market));
  $('#kpis').innerHTML = [
    kpi('Donated', fmt.eur(t.donated_eur), `by ${plural(t.donors, 'employee')}`, 'accent'),
    kpi('Resting donor bids', fmt.eur(t.resting_eur), 'money waiting for the right price'),
    kpi('Listed projects', t.listed, `${t.pending} awaiting committee review`),
    kpi('Best price of impact', best ? `€${best.best_impact_price.toFixed(2)}/pt` : '—', best ? `${best.symbol} · ${best.category}` : ''),
  ].join('');
}

function drawCats() {
  const cats = state.market.categories.filter((c) => c.projects > 0);
  $('#cats').innerHTML = [
    `<button class="chip ${!state.category ? 'on' : ''}" data-cat=""><span class="name">All causes</span><span class="price">&nbsp;</span><span class="meta">${plural(state.market.projects.length, 'project')}</span></button>`,
    ...cats.map((c) => `<button class="chip ${state.category === c.name ? 'on' : ''}" data-cat="${esc(c.name)}">
        <span class="name">${esc(c.name)}</span>
        <span class="price">${c.best_impact_price != null ? '€' + c.best_impact_price.toFixed(2) + '/pt' : '—'}</span>
        <span class="meta">need ${fmt.compactEur(c.remaining_eur)}${c.resting_bids_eur ? ' · bids ' + fmt.compactEur(c.resting_bids_eur) : ''}</span>
      </button>`),
  ].join('');
  $$('#cats .chip').forEach((b) => {
    b.onclick = () => {
      state.category = b.dataset.cat || null;
      drawCats();
      drawInstruments();
    };
  });
}

function drawInstruments() {
  let rows = state.market.projects;
  if (state.category) rows = rows.filter((p) => p.category === state.category);
  rows = [...rows].sort((a, b) => (a.best_impact_price ?? 1e9) - (b.best_impact_price ?? 1e9));
  $('#instruments').innerHTML = `
    <h3>Projects <small>cheapest impact first</small></h3>
    <div class="table-wrap"><table>
      <thead><tr>
        <th>Symbol</th><th>Project</th>
        <th class="num">Best ask</th>
        <th class="num" title="Euros per impact point once the NGO's risk is priced in; below: expected SROI">Price of impact</th>
        <th>Funded</th>
      </tr></thead>
      <tbody>${rows.map((p) => `
        <tr class="click ${p.id === state.selectedId ? 'sel' : ''}" data-id="${p.id}">
          <td><div class="sym">${esc(p.symbol)}</div>${sourceBadge(p.impact_source)}${p.approach === 'systems' ? '<div><span class="tag">systems change</span></div>' : ''}</td>
          <td><div class="cell-title" style="color:var(--text)">${esc(p.ngo_name)} ${gradeBadge(p.rating)}</div><div class="cell-title" title="${esc(p.title)}">${esc(p.title)}</div></td>
          <td class="num"><span class="ask-price">${fmt.price(p.best_unit_price)}</span><div class="dim small unit" title="per ${esc(p.unit_name)}">/${esc(p.unit_name)}</div></td>
          <td class="num">${p.best_impact_price != null ? '€' + p.best_impact_price.toFixed(2) + '/pt' : '—'}<div class="dim small" title="SROI ${sroiText(p.sroi)} if the NGO stays">SROI ${sroiText(p.expected_sroi)}</div></td>
          <td title="${plural(p.donors, 'donor')} · ${fmt.pct(p.funded_pct, 1)} of the need funded"><div class="progress minibar"><div style="width:${Math.max(2, p.funded_pct * 100)}%"></div></div>
              <div class="dim small nowrap">${fmt.compactEur(p.funded_eur)}</div></td>
        </tr>`).join('')}
      </tbody></table></div>
    <p class="dim small" style="margin-top:8px">Price of impact = ask ÷ (impact points per unit × chance the NGO is still there in 3 years). The grade comes from the NGO's co-funders: other companies, foundations and public funders. “Best value” orders buy the cheapest impact in a cause first. The badge shows how certain the impact is: satellite-measured, reported by the NGO, or an estimate.</p>`;
  $$('#instruments tr.click').forEach((tr) => {
    tr.onclick = async () => {
      state.selectedId = Number(tr.dataset.id);
      localStorage.setItem('ix.project', String(state.selectedId));
      state.project = await api(`/projects/${state.selectedId}`);
      state.ticket.limit = '';
      drawInstruments();
      drawDetail();
      drawTicket();
    };
  });
}

function drawDetail() {
  const p = state.project;
  const el = $('#detail');
  if (!p) {
    el.innerHTML = '<div class="empty">Select a project.</div>';
    return;
  }
  const open = p.tranches.filter((t) => t.status === 'open' || t.status === 'filled');
  const maxNeed = Math.max(...open.map((t) => t.remaining), 1);
  el.innerHTML = `
    <div class="detail-head"><div>
      <div class="row"><span class="sym">${esc(p.symbol)}</span>${sourceBadge(p.impact_source)}<span class="tag">${esc(p.category)}</span>${p.approach === 'systems' ? ' <span class="tag">systems change</span>' : ''}</div>
      <h2>${esc(p.title)}</h2>
      <div class="muted small">${esc(p.ngo_name)} · ${esc(p.country)}</div>
    </div></div>
    <div class="facts">
      ${fact('Best ask', fmt.price(p.best_unit_price), `per ${p.unit_name}`)}
      ${fact('€1,000 buys', `≈ ${fmt.num(p.natural_per_1k, 0)}`, p.impact_metric)}
      ${fact('NGO rating', gradeBadge(p.rating), `${fmt.pct(p.pd)} risk it's gone in 3 years`)}
      ${fact('SROI', sroiText(p.expected_sroi), `expected · ${sroiText(p.sroi)} if the NGO stays`)}
      ${fact('Price of impact', p.best_impact_price != null ? `€${p.best_impact_price.toFixed(2)}` : '—', p.list_impact_price != null ? `per point · €${p.list_impact_price.toFixed(2)} before risk` : 'per impact point')}
    </div>
    <div class="row between small"><span class="muted">Funded ${fmt.eur(p.funded_eur)} by ${plural(p.donors, 'donor')}</span><span class="muted">still needed ${fmt.eur(p.remaining_eur)}</span></div>
    <div class="progress" style="margin-top:6px"><div style="width:${Math.max(1, p.funded_pct * 100)}%"></div></div>
    ${evidenceBlock(p)}

    <div class="section"><h3>NGO rating <small>co-funding scorecard</small></h3>${ratingBlock(p.ngo_rating)}</div>

    <div class="section"><h3>Ask ladder <small>the NGO's funding tranches</small></h3>
      <table class="ladder"><thead><tr><th>Price / ${esc(p.unit_name)}</th><th class="num">€/pt</th><th class="num">Units left</th><th class="num">Need</th><th></th></tr></thead>
      <tbody>${open.map((t) => `<tr>
        <td><span class="mono ask-price">${fmt.price(t.unit_price)}</span></td>
        <td class="num"><span>${t.impact_price != null ? t.impact_price.toFixed(2) : '—'}</span></td>
        <td class="num"><span>${fmt.units(t.units_left)}</span></td>
        <td class="num"><span class="depth" style="width:${(t.remaining / maxNeed) * 100}%"></span><span>${fmt.eur(t.remaining)}</span></td>
        <td>${t.status === 'filled' ? '<span class="badge filled">funded</span>' : ''}</td>
      </tr>`).join('')}</tbody></table></div>

    <div class="section"><h3>Resting donor bids <small>money waiting in ${esc(p.category)}</small></h3>
      ${p.bids.length ? `<table class="ladder"><tbody>${p.bids.map((b) => `<tr>
          <td class="small">${esc(b.donor)}</td>
          <td class="small muted">${b.kind === 'direct' ? 'this project' : 'best value'}</td>
          <td class="small mono bid-price">${esc(b.limit_label)}</td>
          <td class="num">${fmt.eur(b.remaining)}</td></tr>`).join('')}</tbody></table>`
        : '<div class="empty">No resting bids. Every bid so far found a matching ask.</div>'}
    </div>

    <div class="section"><h3>${esc(p.category)} depth <small>cumulative € by price of impact</small></h3>
      ${depthChart(p.book, { width: 560, height: 170 })}
      <div class="legend"><span><i style="background:var(--bid)"></i>Donor bids (limit €/pt)</span><span><i style="background:var(--ask)"></i>NGO needs (€/pt)</span><span>√ scale</span></div>
    </div>
    ${p.description ? `<p class="muted small section">${esc(p.description)}</p>` : ''}`;
}

function previewFill() {
  const t = state.ticket;
  const p = state.project;
  const amount = Math.max(0, Number(t.amount) || 0);
  const limit = t.limit === '' || t.limit == null ? null : Number(t.limit);
  let asks = state.market.asks.filter((a) => (t.mode === 'direct' ? a.project_id === p.id : a.category === p.category && a.approach === (p.approach || 'direct')));
  if (limit != null && !Number.isNaN(limit)) {
    asks = asks.filter((a) => (t.mode === 'direct' ? a.unit_price <= limit + 1e-9 : a.impact_price <= limit + 1e-9));
  }
  asks.sort((a, b) => a.impact_price - b.impact_price || a.unit_price - b.unit_price || a.seq - b.seq);
  let left = amount;
  let points = 0;
  const per = new Map();
  for (const a of asks) {
    if (left <= 1e-9) break;
    const take = Math.min(left, a.remaining);
    left -= take;
    const units = take / a.unit_price;
    points += units * a.score_per_unit;
    const agg = per.get(a.project_id) || { project_id: a.project_id, symbol: a.symbol, amount: 0, units: 0 };
    agg.amount += take;
    agg.units += units;
    per.set(a.project_id, agg);
  }
  return { lines: [...per.values()], rest: left, points, amount };
}

function drawTicket() {
  const el = $('#ticket');
  if (!el) return;
  const me = state.me;
  const p = state.project;
  if (!me || me.role !== 'employee') {
    el.innerHTML = '<h3>Order ticket</h3><p class="muted">Switch “Acting as” (top right) to an employee to place donation orders.</p>';
    return;
  }
  if (!p) {
    el.innerHTML = '<h3>Order ticket</h3><div class="empty">Select a project.</div>';
    return;
  }
  const t = state.ticket;
  el.innerHTML = `
    <h3>Order ticket</h3>
    <div class="seg" id="t-mode">
      <button data-mode="direct" class="${t.mode === 'direct' ? 'on' : ''}" title="Fund this project">${esc(p.symbol)}</button>
      <button data-mode="category" class="${t.mode === 'category' ? 'on' : ''}" title="Fund the cheapest impact in this cause">Best value · ${esc(p.category)}${p.approach === 'systems' ? ' (systems)' : ''}</button>
    </div>
    <label class="field"><span>Pay from</span><select id="t-source">${Object.entries(me.balances)
      .map(([k, b]) => `<option value="${k}" ${t.source === k ? 'selected' : ''}>${esc(b.label)} · ${fmt.eur(b.available)} available</option>`)
      .join('')}</select></label>
    <label class="field"><span>Amount (€)</span><input id="t-amount" type="number" min="1" step="10" value="${esc(t.amount)}"></label>
    <div class="quick">${[0.25, 0.5, 1].map((f) => `<button data-q="${f}">${f === 1 ? 'Max' : f * 100 + '%'}</button>`).join('')}</div>
    <label class="field"><span>Limit <em>${t.mode === 'direct' ? `max € per ${esc(p.unit_name)}` : 'max € per impact point'} · optional</em></span>
      <input id="t-limit" type="number" min="0" step="0.01" placeholder="no limit" value="${esc(t.limit)}"></label>
    <label class="check"><input type="checkbox" id="t-anon" ${t.anonymous ? 'checked' : ''}> Show me as anonymous on the tape</label>
    <div class="preview" id="t-preview"></div>
    <button class="primary block" id="t-submit">Place order</button>`;
  $$('#t-mode button').forEach((b) => {
    b.onclick = () => {
      t.mode = b.dataset.mode;
      t.limit = '';
      drawTicket();
    };
  });
  $('#t-source').onchange = (e) => {
    t.source = e.target.value;
    updateTicketPreview();
  };
  $('#t-amount').oninput = (e) => {
    t.amount = e.target.value;
    updateTicketPreview();
  };
  $('#t-limit').oninput = (e) => {
    t.limit = e.target.value;
    updateTicketPreview();
  };
  $('#t-anon').onchange = (e) => {
    t.anonymous = e.target.checked;
  };
  $$('#ticket .quick button').forEach((b) => {
    b.onclick = () => {
      t.amount = String(Math.floor(me.balances[t.source].available * Number(b.dataset.q)));
      $('#t-amount').value = t.amount;
      updateTicketPreview();
    };
  });
  $('#t-submit').onclick = placeOrder;
  updateTicketPreview();
}

function updateTicketPreview() {
  const el = $('#t-preview');
  if (!el || !state.project || !state.market || state.me?.role !== 'employee') return;
  const r = previewFill();
  const available = state.me.balances[state.ticket.source]?.available ?? 0;
  const over = r.amount > available + 1e-9;
  const byId = Object.fromEntries(state.market.projects.map((p) => [p.id, p]));
  if (r.amount <= 0) {
    el.innerHTML = 'Enter an amount.';
  } else {
    const lines = r.lines
      .map((l) => {
        const p = byId[l.project_id];
        return `<div>${esc(l.symbol)} · ${fmt.eur(l.amount)} → ${unitsText(l.units, p?.unit_name || 'unit')} ≈ ${fmt.qty(l.units * (p?.impact_per_unit || 0))} ${esc(p?.impact_metric || '')}</div>`;
      })
      .join('');
    el.innerHTML = `
      ${over ? `<div class="neg">Only ${fmt.eur(available)} available in this wallet.</div>` : ''}
      <div>Fills now: <b>${fmt.eur(r.amount - r.rest)}</b> → <b>${fmt.num(r.points, 0)}</b> impact points</div>
      ${lines ? `<div class="lines">${lines}</div>` : ''}
      ${r.rest > 0.005 ? `<div style="margin-top:6px">Rests in the book: <b>${fmt.eur(r.rest)}</b>${state.ticket.limit !== '' ? ' until an ask meets your limit' : ''}</div>` : ''}`;
  }
  const btn = $('#t-submit');
  if (btn) btn.disabled = over || r.amount <= 0;
}

async function placeOrder() {
  const t = state.ticket;
  const p = state.project;
  const body = { source: t.source, kind: t.mode, amount: Number(t.amount), anonymous: t.anonymous };
  if (t.mode === 'direct') {
    body.project_id = p.id;
    if (t.limit !== '') body.max_unit_price = Number(t.limit);
  } else {
    body.category = p.category;
    body.approach = p.approach || 'direct';
    if (t.limit !== '') body.max_impact_price = Number(t.limit);
  }
  $('#t-submit').disabled = true;
  const res = await attempt(() => api('/orders', { method: 'POST', body }));
  if (res) {
    toast(esc(res.message));
    await refreshMe();
    await refreshMarket();
    drawTicket();
  } else {
    updateTicketPreview();
  }
}

function drawTape() {
  const el = $('#tape');
  if (!el) return;
  const seen = state.seenFillId;
  el.innerHTML = `<h3>Live tape <small>every fill, firm-wide</small></h3>
    ${state.tape.length ? `<table class="tape"><tbody>${state.tape.map((f) => `
      <tr class="${seen && f.id > seen ? 'flash' : ''}" title="${esc(`${fmt.units(f.units)} ${f.unit_name} · ${f.source}${f.basket ? ' · split' : ''}`)}">
        <td class="dim mono">${fmt.time(f.time)}</td>
        <td class="donor">${esc(f.donor)}</td>
        <td class="sym small">${esc(f.symbol)}</td>
        <td class="num">${fmt.eur(f.amount)}</td>
      </tr>`).join('')}</tbody></table>` : '<div class="empty">No fills yet.</div>'}`;
  state.seenFillId = Math.max(state.seenFillId, ...state.tape.map((f) => f.id), 0);
}

// ---------------------------------------------------------------------------
// my portfolio: split a budget across causes, see what it bought
// ---------------------------------------------------------------------------
async function renderPortfolio() {
  if (state.me?.role !== 'employee') {
    view().innerHTML = notice('My portfolio is for employees', 'Pick an employee in “Acting as” to see their wallets and split their budget across causes.');
    return;
  }
  const [mine, impact] = await Promise.all([api('/orders'), api('/impact?scope=mine')]);
  const b = mine.balances;
  const sp = state.split;
  if (b[sp.source].available <= 0 && b.charity_day.available > 0) sp.source = 'charity_day';
  view().innerHTML = `
    <div class="page-head"><div>
      <h2>${esc(state.me.name)} · my giving</h2>
      <p>Your share of the firm's giving pool and your Trading-for-Charity-day PnL. Decide how much goes to each cause and how certain the impact has to be. Inside a cause the money buys the most impact per euro first. To back one specific project, use the Market.</p>
    </div></div>
    <div class="grid3">
      ${Object.entries(b).map(([k, w]) => kpi(w.label, fmt.eur(w.available), `available${w.credited ? ` of ${fmt.eur(w.credited)}` : ''} · ${fmt.eur(w.donated)} donated · ${fmt.eur(w.resting)} waiting`, k === 'charity_day' ? 'warn' : 'accent')).join('')}
      ${kpi('Given so far', fmt.eur(impact.total_eur), impact.empty ? 'nothing yet' : `${plural(impact.causes.length, 'cause')} · ${plural(impact.projects, 'project')} · expected SROI ${sroiText(impact.expected_sroi)}`)}
    </div>
    <div class="grid2" style="margin-top:12px;align-items:start">
      <section class="panel" id="split"></section>
      <section class="panel" id="bycause">
        <h3>What you have funded <small>by cause</small></h3>
        ${impact.empty ? '<div class="empty">Nothing funded yet. Split your budget on the left or pick a project on the Market.</div>' : causeBreakdown(impact)}
      </section>
    </div>
    <section class="panel" id="orders" style="margin-top:12px"></section>`;
  drawOrders(mine);
  await drawSplit();
}

// Amounts the user typed, as numbers, without blanks and zeros.
function splitAmounts() {
  const out = {};
  for (const [cause, v] of Object.entries(state.split.amounts)) {
    const n = Number(v);
    if (v !== '' && Number.isFinite(n) && n > 0) out[cause] = n;
  }
  return out;
}

const splitBody = () => ({ amounts: splitAmounts(), min_evidence: state.split.evidence || null });

// Quick fill by shares of the wallet: direct help, systems change, emergency reserve.
// 40/40/20 is the Charities Aid Foundation's example portfolio. Only rows with a project
// that meets the evidence choice get money; without systems projects, that share goes to direct help.
function fillSplit(direct, systems, reserve) {
  const sp = state.split;
  const wallet = state.me.balances[sp.source].available;
  const open = (state.splitPreview?.causes || []).filter((c) => c.projects > 0 && c.category !== 'Emergency');
  const directRows = open.filter((c) => c.approach === 'direct');
  const systemsRows = open.filter((c) => c.approach === 'systems');
  if (!systemsRows.length) [direct, systems] = [direct + systems, 0];
  const round10 = (x) => Math.floor(x / 10) * 10;
  const amounts = {};
  const spread = (rows, share) => {
    const each = rows.length ? round10((wallet * share) / rows.length) : 0;
    if (each > 0) rows.forEach((c) => (amounts[c.key] = String(each)));
  };
  spread(directRows, direct);
  spread(systemsRows, systems);
  if (round10(wallet * reserve) > 0) amounts['Emergency|direct'] = String(round10(wallet * reserve));
  sp.amounts = amounts;
  drawSplitRows();
  refreshSplitPreview();
}

// Why money in a cause is not placed yet.
function waitingText(c) {
  if (c.category === 'Emergency') return 'waits for the next emergency appeal';
  if (!c.projects && c.projects_listed) {
    return state.split.evidence === 'satellite' ? 'waits until a project here is measured' : 'waits until a project here reports its impact';
  }
  return 'waits until a project is listed';
}

function causeInfo(c) {
  if (c.projects) return `${plural(c.projects, 'project')} · ${fmt.compactEur(c.open_eur)} still needed`;
  if (c.category === 'Emergency') return 'no appeal open: the money waits for the next one';
  if (c.projects_listed) return `${plural(c.projects_listed, 'project')} listed, none with enough evidence yet`;
  return 'no listed project yet';
}

async function drawSplit() {
  const sp = state.split;
  const b = state.me.balances;
  $('#split').innerHTML = `
    <h3>Split by cause <small>each cause buys its best value first</small></h3>
    <div class="form-grid">
      <label class="field"><span>Pay from</span><select id="sp-source">${Object.entries(b)
        .map(([k, w]) => `<option value="${k}" ${sp.source === k ? 'selected' : ''}>${esc(w.label)} · ${fmt.eur(w.available)} available</option>`)
        .join('')}</select></label>
      <div class="field"><span>Quick fill</span><div class="quick" style="margin:0">
        <button type="button" id="sp-caf" title="The Charities Aid Foundation's example: 40% direct help, 40% systems change, 20% emergency reserve">40 / 40 / 20</button>
        <button type="button" id="sp-even" title="80% direct help spread over the causes, 20% emergency reserve">Even + reserve</button>
        <button type="button" id="sp-clear">Clear</button>
      </div></div>
    </div>
    <div class="field"><span>How certain should the impact be? <em>philanthropic risk</em></span>
      <div class="seg" id="sp-evidence">${EVIDENCE_CHOICES
        .map(([k, label]) => `<button type="button" data-ev="${k}" class="${sp.evidence === k ? 'on' : ''}">${label}</button>`)
        .join('')}</div></div>
    <p class="dim small" id="sp-evidence-help" style="margin:-4px 0 10px">${esc(EVIDENCE_HELP[sp.evidence])}</p>
    <table class="split"><thead><tr><th>Cause</th><th class="num">Best price</th><th class="num" style="width:120px">€</th></tr></thead>
      <tbody id="sp-rows"><tr><td colspan="3" class="muted">Loading…</td></tr></tbody></table>
    <div class="row between" style="margin-top:10px">
      <label class="check" style="margin:0"><input type="checkbox" id="sp-anon" ${sp.anonymous ? 'checked' : ''}> anonymous on the tape</label>
      <span id="sp-total" class="small"></span>
    </div>
    <div id="sp-mix" class="dim small" style="margin-top:4px;text-align:right"></div>
    <button class="primary block" id="sp-go" style="margin-top:10px" disabled>Place orders</button>`;
  $('#sp-source').onchange = (e) => {
    sp.source = e.target.value;
    updateSplitTotal();
  };
  $('#sp-anon').onchange = (e) => (sp.anonymous = e.target.checked);
  $('#sp-caf').onclick = () => fillSplit(0.4, 0.4, 0.2);
  $('#sp-even').onclick = () => fillSplit(0.8, 0, 0.2);
  $$('#sp-evidence button').forEach((btn) => {
    btn.onclick = async () => {
      sp.evidence = btn.dataset.ev;
      $$('#sp-evidence button').forEach((x) => x.classList.toggle('on', x === btn));
      $('#sp-evidence-help').textContent = EVIDENCE_HELP[sp.evidence];
      const preview = await attempt(() => api('/portfolio/preview', { method: 'POST', body: splitBody() }));
      if (preview) {
        state.splitPreview = preview;
        drawSplitRows();
      }
    };
  });
  $('#sp-clear').onclick = () => {
    sp.amounts = {};
    drawSplitRows();
    refreshSplitPreview();
  };
  $('#sp-go').onclick = placeSplit;
  state.splitPreview = await api('/portfolio/preview', { method: 'POST', body: splitBody() });
  drawSplitRows();
}

function splitLines(c) {
  if (!c.amount) return '';
  const lines = c.lines.map((l) => `→ ${unitsText(l.units, l.unit_name)} at ${esc(l.symbol)} <span class="dim">(${EVIDENCE_SHORT[l.impact_source] || ''} · ${esc(l.rating || '')})</span> ≈ ${fmt.qty(l.natural)} ${esc(l.impact_metric)}`);
  if (c.waiting > 0.005) lines.push(`<span class="dim">${fmt.eur(c.waiting)} ${waitingText(c)}</span>`);
  return lines.join('<br>');
}

function drawSplitRows() {
  const rows = $('#sp-rows');
  if (!rows || !state.splitPreview) return;
  rows.innerHTML = state.splitPreview.causes.map((c) => `
    <tr>
      <td><b>${esc(c.category)}</b>${c.approach === 'systems' ? ' <span class="tag">systems change</span>' : ''}
        <div class="dim small">${causeInfo(c)}</div>
        <div class="small sp-lines" data-lines="${esc(c.key)}">${splitLines(c)}</div></td>
      <td class="num">${c.best_impact_price != null ? `€${c.best_impact_price.toFixed(2)}/pt` : '—'}</td>
      <td class="num"><input class="sp-amt" data-key="${esc(c.key)}" type="number" min="0" step="10" placeholder="0" value="${esc(state.split.amounts[c.key] ?? '')}"></td>
    </tr>`).join('');
  $$('.sp-amt').forEach((input) => {
    input.oninput = () => {
      state.split.amounts[input.dataset.key] = input.value;
      refreshSplitPreview();
    };
  });
  updateSplitTotal();
}

// Ask the server where the money would go right now (debounced while typing).
function refreshSplitPreview() {
  updateSplitTotal();
  clearTimeout(refreshSplitPreview.timer);
  refreshSplitPreview.timer = setTimeout(async () => {
    const preview = await attempt(() => api('/portfolio/preview', { method: 'POST', body: splitBody() }));
    if (!preview || !$('#sp-rows')) return;
    state.splitPreview = preview;
    preview.causes.forEach((c) => {
      const el = $$('[data-lines]').find((x) => x.dataset.lines === c.key);
      if (el) el.innerHTML = splitLines(c);
    });
  }, 250);
}

function updateSplitTotal() {
  const el = $('#sp-total');
  if (!el) return;
  const total = Object.values(splitAmounts()).reduce((s, v) => s + v, 0);
  const available = state.me.balances[state.split.source].available;
  const over = total > available + 1e-9;
  el.innerHTML = `Total <b>${fmt.eur(total)}</b> of ${fmt.eur(available)}${over ? ' <span class="neg">· more than you have</span>' : ''}`;
  const parts = Object.entries(splitAmounts());
  const sum = (keep) => parts.filter(([k]) => keep(k)).reduce((acc, [, v]) => acc + v, 0);
  const reserve = sum((k) => k.startsWith('Emergency|'));
  const systems = sum((k) => k.endsWith('|systems'));
  $('#sp-mix').textContent = total > 0
    ? `Mix: direct help ${fmt.pct((total - reserve - systems) / total)} · systems change ${fmt.pct(systems / total)} · emergency reserve ${fmt.pct(reserve / total)}`
    : '';
  $('#sp-go').disabled = total <= 0 || over;
}

async function placeSplit() {
  const sp = state.split;
  $('#sp-go').disabled = true;
  const r = await attempt(() => api('/portfolio/split', {
    method: 'POST',
    body: { ...splitBody(), source: sp.source, anonymous: sp.anonymous },
  }));
  if (r) {
    toast(esc(r.message));
    sp.amounts = {};
    await refreshMe();
    await renderPortfolio();
  } else {
    updateSplitTotal();
  }
}

// One block per cause: share of the money, then what each project delivers.
function causeBreakdown(impact) {
  return impact.causes.map((c) => `
    <div class="cause">
      <div class="row between"><b>${esc(c.key)}</b><span>${fmt.eur(c.amount)} <span class="dim small">· ${fmt.pct(c.share)}</span></span></div>
      <div class="progress"><div style="width:${Math.max(2, c.share * 100)}%"></div></div>
      ${c.projects.map((p) => `<div class="small cause-line">
        <span class="sym">${esc(p.symbol)}</span> ${fmt.eur(p.amount)} → ${unitsText(p.units, p.unit_name)} ≈ <span style="color:var(--text)">${fmt.qty(p.natural)} ${esc(p.impact_metric)}</span>
        ${p.approach === 'systems' ? '<span class="tag">systems change</span>' : ''} ${gradeBadge(p.rating)}
        ${p.impact_source === 'satellite' ? sourceBadge('satellite') : ''}</div>`).join('')}
    </div>`).join('');
}

function drawOrders(mine) {
  $('#orders').innerHTML = `<h3>Orders</h3>
    ${mine.orders.length ? `<div class="table-wrap"><table>
      <thead><tr><th>Time</th><th>Target</th><th>Wallet</th><th>Limit</th><th class="num">Amount</th><th class="num">Filled</th><th>Status</th><th></th></tr></thead>
      <tbody>${mine.orders.map((o) => `<tr>
        <td class="dim mono small">${fmt.time(o.created_at)}</td>
        <td><span class="sym">${esc(o.target)}</span>${o.split_id ? ' <span class="tag">split</span>' : ''}</td>
        <td class="small muted">${esc(o.source)}</td>
        <td class="small mono">${esc(o.limit_label)}</td>
        <td class="num">${fmt.eur(o.amount)}</td>
        <td class="num">${fmt.eur(o.filled)}</td>
        <td><span class="badge ${esc(o.status)}">${esc(o.status)}${o.status === 'open' ? ` · ${fmt.eur(o.remaining)} waiting` : ''}</span></td>
        <td>${o.status === 'open' ? `<button class="small danger" data-cancel="${o.id}">Cancel</button>` : ''}</td>
      </tr>`).join('')}</tbody></table></div>` : '<div class="empty">No orders yet.</div>'}`;
  $$('[data-cancel]').forEach((b) => {
    b.onclick = async () => {
      const r = await attempt(() => api(`/orders/${b.dataset.cancel}/cancel`, { method: 'POST' }));
      if (r) {
        toast(esc(r.message));
        await refreshMe();
        await renderPortfolio();
      }
    };
  });
}

// ---------------------------------------------------------------------------
// firm-wide impact
// ---------------------------------------------------------------------------
async function renderImpact() {
  const r = await api('/impact?scope=firm');
  if (r.empty) {
    view().innerHTML = notice('Nothing funded yet', 'This page fills up as soon as employees fund projects.');
    return;
  }
  const given = new Set(r.causes.map((c) => c.key));
  const untouched = CATEGORIES.filter((c) => !given.has(c));
  const countries = r.countries.length === 1 ? '1 country' : `${r.countries.length} countries`;
  view().innerHTML = `
    <div class="page-head"><div>
      <h2>Where our giving goes</h2>
      <p>Everything employees have funded so far, by cause and country, and what it pays for on the ground. This is the basis for the yearly giving report, and it shows which causes nobody has picked yet.</p>
    </div></div>
    <div class="kpis">
      ${kpi('Donated', fmt.eur(r.total_eur), `by ${r.donors} of ${r.employees} employees`, 'accent')}
      ${kpi('Projects funded', r.projects, `in ${countries}`)}
      ${kpi('Expected SROI', sroiText(r.expected_sroi), `${sroiText(r.sroi)} if every NGO is still there`, 'accent')}
      ${kpi('Satellite-measured', fmt.pct(r.measured_share), 'of donated euros')}
      ${kpi('Waiting in the book', fmt.eur(r.cash.resting), 'bids for projects not listed yet')}
      ${kpi('Not given yet', fmt.eur(r.cash.unallocated), 'still in employee wallets', 'warn')}
    </div>
    <div class="grid2" style="align-items:start">
      <section class="panel"><h3>By cause <small>what the money pays for</small></h3>
        ${causeBreakdown(r)}
        ${untouched.length ? `<p class="dim small" style="margin-top:10px">No donations yet: ${untouched.map(esc).join(', ')}.</p>` : ''}
      </section>
      <div class="stack">
        <section class="panel"><h3>By country</h3>${hbars(r.countries, { label: (x) => `${x.key} · ${fmt.compactEur(x.amount)}`, text: (x) => fmt.pct(x.share) })}</section>
        <section class="panel"><h3>By evidence <small>how certain the impact is</small></h3>${hbars(r.evidence, { label: (x) => `${x.key} · ${fmt.compactEur(x.amount)}`, text: (x) => fmt.pct(x.share) })}</section>
        <section class="panel"><h3>By approach <small>direct help or systems change</small></h3>${hbars(r.approaches, { label: (x) => `${x.key} · ${fmt.compactEur(x.amount)}`, text: (x) => fmt.pct(x.share) })}</section>
        <section class="panel"><h3>By NGO rating <small>how well backed the NGOs are</small></h3>${hbars(r.grades, { label: (x) => `${x.key} · ${fmt.compactEur(x.amount)}`, text: (x) => fmt.pct(x.share) })}</section>
      </div>
    </div>`;
}

// ---------------------------------------------------------------------------
// submissions: employee nominations, NGO desk, NGO registration
// ---------------------------------------------------------------------------
async function renderSubmit() {
  const me = state.me;
  if (me.role === 'employee') return renderNominations();
  if (me.role === 'ngo') return renderNgoDesk();
  view().innerHTML = notice('Submissions', 'Employees nominate NGOs here and NGOs submit projects. Switch “Acting as” to try either, or use the Committee tab to review.') + registerNgoPanel();
  bindRegister();
}

function nominationList(noms, admin) {
  if (!noms.length) return '<div class="empty">No nominations yet.</div>';
  return noms.map((n) => {
    const url = safeUrl(n.website);
    return `<div class="card">
      <div class="row between"><div>
        <h4>${esc(n.ngo_name)}</h4>
        <div class="muted small">${n.category ? esc(n.category) + ' · ' : ''}nominated by ${esc(n.nominator)}${url ? ` · <a href="${esc(url)}" target="_blank" rel="noopener noreferrer">website</a>` : ''}</div>
      </div><div class="row">
        <span class="badge ${esc(n.status)}">${esc(n.status)}</span>
        ${admin
          ? `<span class="muted small">${plural(n.votes, 'vote')}</span><button class="small" data-nom="${n.id}" data-status="invited">Invite</button><button class="small danger" data-nom="${n.id}" data-status="declined">Decline</button>`
          : `<button class="small ${n.voted ? '' : 'primary'}" data-vote="${n.id}" ${n.voted ? 'disabled' : ''}>+1 · ${n.votes}</button>`}
      </div></div>
      <p class="small" style="margin-top:6px">${esc(n.reason)}</p></div>`;
  }).join('');
}

async function renderNominations() {
  const noms = await api('/nominations');
  view().innerHTML = `
    <div class="page-head"><div><h2>Nominate an NGO</h2>
      <p>Know an organisation that should be on the exchange? Nominate it; colleagues +1 the ones they want, and the charity committee invites the most-supported NGOs to list projects.</p></div></div>
    <div class="grid2">
      <section class="panel"><h3>New nomination</h3>
        <form id="nom-form">
          <label class="field"><span>NGO name</span><input name="ngo_name" required></label>
          <div class="form-grid">
            <label class="field"><span>Website</span><input name="website" placeholder="https://"></label>
            <label class="field"><span>Cause</span><select name="category"><option value="">—</option>${CATEGORIES.map((c) => `<option>${c}</option>`).join('')}</select></label>
          </div>
          <label class="field"><span>Why should we support them?</span><textarea name="reason" required style="min-height:90px;font-family:inherit;font-size:13px"></textarea></label>
          <button class="primary">Nominate</button>
        </form>
      </section>
      <section class="panel"><h3>Nomination board</h3>${nominationList(noms, false)}</section>
    </div>`;
  $('#nom-form').onsubmit = async (e) => {
    e.preventDefault();
    const r = await withBusy(e.target, () => api('/nominations', { method: 'POST', body: Object.fromEntries(new FormData(e.target)) }));
    if (r) {
      toast(esc(r.message));
      renderNominations();
    }
  };
  $$('[data-vote]').forEach((b) => {
    b.onclick = async () => {
      if (await attempt(() => api(`/nominations/${b.dataset.vote}/vote`, { method: 'POST' }))) renderNominations();
    };
  });
}

const projectForm = () => `
  <form id="proj-form">
    <label class="field"><span>Title</span><input name="title" required placeholder="Community boreholes, Lira"></label>
    <div class="form-grid">
      <label class="field"><span>Cause</span><select name="category">${CATEGORIES.map((c) => `<option>${c}</option>`).join('')}</select></label>
      <label class="field"><span>Approach</span><select name="approach">
        <option value="direct">Direct help: goods or services for specific people</option>
        <option value="systems">Systems change: advocacy, policy, research</option></select></label>
      <label class="field"><span>Country</span><input name="country" required></label>
      <label class="field"><span>Unit <em>what one unit of funding buys</em></span><input name="unit_name" required placeholder="borehole"></label>
      <label class="field"><span>Price per unit (€)</span><input name="unit_price" type="number" step="0.01" min="0.01" required></label>
      <label class="field"><span>Units you can deliver</span><input name="quantity" type="number" step="any" min="0.01" required></label>
      <label class="field"><span>Impact per unit</span><input name="impact_per_unit" type="number" step="any" min="0" required placeholder="300"></label>
      <label class="field full"><span>Impact metric <em>what that number counts</em></span><input name="impact_metric" required placeholder="people with safe water"></label>
      <label class="field"><span>Latitude <em>optional · enables satellite checks</em></span><input name="lat" type="number" step="any" min="-90" max="90"></label>
      <label class="field"><span>Longitude</span><input name="lon" type="number" step="any" min="-180" max="180"></label>
      <label class="field"><span>Solar capacity (kWp) <em>solar sites only · checked from space</em></span><input name="solar_kwp" type="number" step="any" min="0.1"></label>
      <label class="field"><span>Evidence link <em>optional</em></span><input name="evidence_url" placeholder="https://"></label>
      <label class="field full"><span>Description</span><textarea name="description" style="min-height:70px;font-family:inherit;font-size:13px"></textarea></label>
    </div>
    <button class="primary">Submit for review</button>
  </form>`;

const ngoProjectCard = (p) => `
  <div class="card">
    <div class="row between"><div>
      <span class="sym">${esc(p.symbol)}</span> <span class="badge ${esc(p.status)}">${esc(p.status)}</span> ${sourceBadge(p.impact_source)}
      <h4 style="margin-top:4px">${esc(p.title)}</h4>
      <div class="muted small">${esc(p.category)} · ${esc(p.country)}${p.points_per_1k ? ` · committee score ${fmt.num(p.points_per_1k, 0)} pts per €1k` : ''}</div>
    </div><div class="num">${fmt.eur(p.funded_eur)}<div class="dim small">raised · ${plural(p.donors, 'donor')}</div></div></div>
    <table class="ladder" style="margin-top:8px"><thead><tr><th>Tranche price</th><th class="num">Units left</th><th class="num">Still needed</th><th>Status</th></tr></thead><tbody>
      ${p.tranches.map((t) => `<tr><td class="mono ask-price">${fmt.price(t.unit_price)}</td><td class="num">${fmt.units(t.units_left)}</td><td class="num">${fmt.eur(t.remaining)}</td><td><span class="badge ${esc(t.status)}">${esc(t.status)}</span></td></tr>`).join('')}
    </tbody></table>
    ${p.status !== 'rejected' ? `<form class="row tranche-form" data-id="${p.id}" style="margin-top:8px">
      <input name="unit_price" type="number" step="0.01" min="0.01" placeholder="€ per ${esc(p.unit_name)}" style="flex:1" required>
      <input name="quantity" type="number" step="any" min="0.01" placeholder="units" style="width:96px" required>
      <button class="small">Add tranche</button></form>` : ''}
  </div>`;

const registerNgoPanel = () => `
  <section class="panel" style="margin-top:12px"><h3>New NGO? Register your organisation</h3>
    <form id="reg-form" class="form-grid">
      <label class="field"><span>Organisation name</span><input name="name" required></label>
      <label class="field"><span>Country</span><input name="country" required></label>
      <label class="field"><span>Website</span><input name="website" placeholder="https://"></label>
      <label class="field"><span>What you do</span><input name="description"></label>
      <label class="field"><span>Founded <em>year</em></span><input name="founded" type="number" min="1800" max="2100"></label>
      <label class="field"><span>Yearly budget (€)</span><input name="annual_budget" type="number" min="0" step="any"></label>
      <div class="full"><button class="primary">Register and act as this NGO</button></div>
    </form>
  </section>`;

function bindRegister() {
  const form = $('#reg-form');
  if (!form) return;
  form.onsubmit = async (e) => {
    e.preventDefault();
    const r = await withBusy(form, () => api('/ngos/register', { method: 'POST', body: Object.fromEntries(new FormData(form)) }));
    if (r) {
      toast(esc(r.message));
      await loadUsers();
      await setPersona(r.user_id);
      location.hash = '#/submit';
      route();
    }
  };
}

async function renderNgoDesk() {
  const me = state.me;
  const [projects, ratings] = await Promise.all([api('/ngo/projects'), api('/ngos/ratings')]);
  const mine = ratings.find((r) => r.ngo_id === me.ngo_id);
  view().innerHTML = `
    <div class="page-head"><div><h2>${esc(me.ngo.name)} · NGO desk</h2>
      <p>List a project as a funding ask: what one unit costs, how many units you can deliver and what each unit achieves. The charity committee scores the impact before it goes live. Add tranches at higher prices when you can scale up.</p></div>
      ${me.ngo.status === 'pending' ? '<span class="badge pending">organisation under review</span>' : '<span class="badge approved">approved organisation</span>'}
    </div>
    <div class="grid2">
      <section class="panel"><h3>Submit a project</h3>${projectForm()}</section>
      <section class="panel"><h3>Your projects</h3>${projects.length ? projects.map(ngoProjectCard).join('') : '<div class="empty">No projects yet.</div>'}</section>
    </div>
    <section class="panel" style="margin-top:12px"><h3>Your rating <small>from your co-funders, budget and track record</small></h3>
      ${ratingBlock(mine)}
      <p class="muted small" style="margin-top:8px">More independent co-funders, and not depending on a single one, lower your risk grade and with it your price of impact. Send new funding agreements to the charity committee to have them recorded.</p>
    </section>
    ${registerNgoPanel()}`;
  $('#proj-form').onsubmit = async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target));
    const r = await withBusy(e.target, () => api('/projects', { method: 'POST', body: data }));
    if (r) {
      toast(esc(r.message));
      renderNgoDesk();
    }
  };
  $$('.tranche-form').forEach((form) => {
    form.onsubmit = async (e) => {
      e.preventDefault();
      const r = await withBusy(form, () => api(`/projects/${form.dataset.id}/tranches`, { method: 'POST', body: Object.fromEntries(new FormData(form)) }));
      if (r) {
        toast(esc(r.message));
        renderNgoDesk();
      }
    };
  });
  bindRegister();
}

// ---------------------------------------------------------------------------
// charity committee
// ---------------------------------------------------------------------------
async function renderAdmin() {
  if (state.me?.role !== 'admin') {
    view().innerHTML = notice('Charity committee', 'Switch “Acting as” to Charity Committee to review projects, fund wallets, record impact measurements and settle payouts.');
    return;
  }
  const o = await api('/admin/overview');
  view().innerHTML = `
    <div class="page-head"><div><h2>Charity committee</h2>
      <p>Approve and score projects, fund wallets from the profit pool and the charity-day PnL, feed in impact measurements, and settle payouts to NGOs.</p></div></div>
    <div class="kpis">
      ${kpi('Employees', o.employees)}
      ${kpi('Credited to wallets', fmt.eur(o.cash.credited))}
      ${kpi('Donated', fmt.eur(o.cash.donated), '', 'accent')}
      ${kpi('Resting bids', fmt.eur(o.cash.resting))}
      ${kpi('Unallocated', fmt.eur(o.cash.unallocated), 'still in wallets')}
      ${kpi('Unsettled', fmt.eur(o.unsettled_eur), 'filled, not yet paid out', 'warn')}
    </div>
    <div class="grid2" style="align-items:start">
      <section class="panel" id="queue"></section>
      <section class="panel" id="budgets"></section>
    </div>
    <div class="grid2" style="margin-top:12px;align-items:start">
      <section class="panel" id="measure"></section>
      <section class="panel" id="settle"></section>
    </div>
    <section class="panel" id="ratings" style="margin-top:12px"></section>
    <section class="panel" style="margin-top:12px"><h3>Nominations from employees</h3>${nominationList(o.nominations, true)}</section>`;
  drawQueue(o);
  drawBudgets(o);
  drawMeasure(o);
  drawSettle(o);
  drawRatings(o);
  $$('[data-nom]').forEach((b) => {
    b.onclick = async () => {
      const r = await attempt(() => api(`/admin/nominations/${b.dataset.nom}/status`, { method: 'POST', body: { status: b.dataset.status } }));
      if (r) {
        toast(esc(r.message));
        renderAdmin();
      }
    };
  });
}

function drawQueue(o) {
  $('#queue').innerHTML = `<h3>Review queue <small>${o.pending.length} pending</small></h3>
    ${o.pending.length ? o.pending.map((p) => `
      <div class="card">
        <span class="sym">${esc(p.symbol)}</span> <span class="tag">${esc(p.category)}</span>${p.approach === 'systems' ? ' <span class="tag">systems change</span>' : ''} ${p.ngo_status === 'pending' ? '<span class="badge pending">new NGO</span>' : ''}
        <h4 style="margin-top:4px">${esc(p.title)}</h4>
        <div class="muted small">${esc(p.ngo_name)} · ${esc(p.country)} · ${p.tranches.map((t) => `${fmt.units(t.quantity)} × ${fmt.price(t.unit_price)}`).join(', ')}
          · claims ${fmt.num(p.impact_per_unit, 1)} ${esc(p.impact_metric)} per ${esc(p.unit_name)}</div>
        <form class="approve-form form-grid" data-id="${p.id}" style="margin-top:10px">
          <label class="field"><span>Impact score per ${esc(p.unit_name)} <em>points</em></span><input name="score_per_unit" type="number" step="any" min="0" value="${p.proposed_score_per_unit ?? ''}"></label>
          <label class="field"><span>Evidence</span><select name="impact_source">${Object.entries(o.impact_sources).map(([k, v]) => `<option value="${k}" ${k === p.impact_source ? 'selected' : ''}>${esc(v)}</option>`).join('')}</select></label>
          <div class="full small muted" data-preview></div>
          <div class="full row">
            <button class="primary">Approve and list</button>
            <button type="button" class="danger" data-reject="${p.id}">Reject</button>
            <span class="muted small">${p.resting_bids_eur ? `${fmt.eur(p.resting_bids_eur)} of ${esc(p.category)} bids are waiting` : ''}</span>
          </div>
        </form>
      </div>`).join('') : '<div class="empty">Nothing to review.</div>'}`;
  $$('.approve-form').forEach((form) => {
    const p = o.pending.find((x) => x.id === Number(form.dataset.id));
    const preview = () => {
      const score = Number(form.elements.score_per_unit.value);
      const price = p.tranches[0]?.unit_price;
      const el = form.querySelector('[data-preview]');
      if (score > 0 && price) {
        el.innerHTML = `→ price of impact <b>€${(price / (score * (1 - (p.pd || 0)))).toFixed(2)}/pt</b> with the NGO's ${esc(p.rating)} rating · ${fmt.num((score * 1000) / price, 0)} pts per €1k (median in ${esc(p.category)}: ${fmt.num(p.benchmark_per_1k, 0)})`;
      } else {
        el.textContent = '';
      }
    };
    form.oninput = preview;
    preview();
    form.onsubmit = async (e) => {
      e.preventDefault();
      const r = await withBusy(form, () => api(`/admin/projects/${form.dataset.id}/approve`, { method: 'POST', body: Object.fromEntries(new FormData(form)) }));
      if (r) {
        toast(esc(r.message));
        renderAdmin();
      }
    };
  });
  $$('[data-reject]').forEach((b) => {
    b.onclick = async () => {
      const r = await attempt(() => api(`/admin/projects/${b.dataset.reject}/reject`, { method: 'POST' }));
      if (r) {
        toast(esc(r.message));
        renderAdmin();
      }
    };
  });
}

function drawBudgets(o) {
  const a = o.allowance;
  $('#budgets').innerHTML = `<h3>Fund the wallets</h3>
    <form id="pool-form" class="card">
      <h4>Profit-share allowance</h4>
      <p class="muted small" style="margin:4px 0 10px">Giving pool ${fmt.eur(a.giving_pool_eur)} a year (${fmt.pct(a.ebit_share)} of EBIT) ÷ ${fmt.num(a.headcount)} employees = ${fmt.eur(a.per_employee_eur)} each. Credits every one of the ${o.employees} employees on the exchange.</p>
      <div class="form-grid">
        <label class="field"><span>Per employee (€)</span><input name="per_employee" type="number" min="1" step="any" value="${a.per_employee_eur}"></label>
        <label class="field"><span>Memo</span><input name="memo" value="Annual profit share"></label>
      </div>
      <button class="primary">Credit ${o.employees} employees · <span id="pool-total">${fmt.eur(a.per_employee_eur * o.employees)}</span></button>
    </form>
    <form id="pnl-form" class="card">
      <h4>Trading-for-Charity day PnL</h4>
      <p class="muted small" style="margin:4px 0 10px">Paste the day's PnL per trader (handle), per desk (<span class="mono">desk:&lt;name&gt;</span>, split equally) or <span class="mono">all</span>. Desks: ${o.desks.map(esc).join(', ')}.</p>
      <label class="field"><textarea name="text">${esc(SAMPLE_PNL)}</textarea></label>
      <button class="primary">Import PnL</button>
      <div id="pnl-result" class="small" style="margin-top:10px"></div>
    </form>`;
  const perEmployee = $('#pool-form [name=per_employee]');
  perEmployee.oninput = () => {
    $('#pool-total').textContent = fmt.eur((Number(perEmployee.value) || 0) * o.employees);
  };
  $('#pool-form').onsubmit = async (e) => {
    e.preventDefault();
    const r = await withBusy(e.target, () => api('/admin/profit-pool', { method: 'POST', body: Object.fromEntries(new FormData(e.target)) }));
    if (r) {
      toast(esc(r.message));
      await renderAdmin();
    }
  };
  $('#pnl-form').onsubmit = async (e) => {
    e.preventDefault();
    const r = await withBusy(e.target, () => api('/admin/charity-day', { method: 'POST', body: Object.fromEntries(new FormData(e.target)) }));
    if (!r) return;
    toast(esc(r.message));
    await renderAdmin();
    $('#pnl-result').innerHTML = `
      <div class="note">${esc(r.message)}</div>
      <table style="margin-top:6px"><tbody>${r.credited.map((c) => `<tr><td>${esc(c.name)}</td><td class="muted">${esc(c.desk || '')}</td><td class="num">${fmt.eur(c.amount, 2)}</td></tr>`).join('')}</tbody></table>
      ${r.skipped.length ? `<p class="muted" style="margin-top:6px">Not deducted (loss or zero): ${r.skipped.map(esc).join(' · ')}</p>` : ''}
      ${r.unknown.length ? `<p class="neg" style="margin-top:6px">Not recognised: ${r.unknown.map(esc).join(' · ')}</p>` : ''}`;
  };
}

function drawMeasure(o) {
  const sites = o.solar_sites || [];
  const radius = sites[0]?.radius_m ?? 300;
  const maxGsd = sites[0]?.max_gsd_m ?? 0.6;
  $('#measure').innerHTML = `<h3>Solar check <small>are the reported panels there?</small></h3>
    <p class="muted small" style="margin-bottom:8px">Upload the detector output for a solar site (solar/detect.py; demo file: solar/samples/SB.GRID.json). The check counts the arrays added within ${fmt.num(radius, 0)} m of the project, compares their capacity with what the NGO reports and marks the project satellite-measured. From 90% found the score stays, below that it drops in proportion. Images must have ${maxGsd} m per pixel or finer.</p>
    ${sites.length ? `<form id="solar-form" class="row" style="gap:6px;flex-wrap:wrap">
        <select name="project">${sites.map((x) => `<option value="${x.id}">${esc(x.symbol)} · ${fmt.num(x.solar_kwp, 0)} kWp reported${x.last_check ? ' · checked' : ''}</option>`).join('')}</select>
        <input type="file" name="file" accept=".json,application/json" required>
        <button class="small">Run check</button></form>
      ${sites.filter((x) => x.last_result).map((x) => `<div class="small muted" style="margin-top:6px">${esc(x.symbol)}: ${esc(x.last_result)}</div>`).join('')}`
      : '<div class="empty">No solar projects yet. NGOs report a site\'s capacity in kWp when they submit a project.</div>'}

    <h3 style="margin-top:18px">Measured scores <small>results from the satellite pipeline</small></h3>
    <p class="muted small" style="margin-bottom:8px">When a project's outcome is measured (settlement growth from Open Buildings, night lights from VIIRS, vegetation from Sentinel-2), record the measured impact points per unit. The project is marked satellite-measured, its price of impact updates, and waiting “best value” bids that now accept the price fill straight away.</p>
    <div class="table-wrap"><table><thead><tr><th>Project</th><th>Evidence</th><th class="num">Price of impact</th><th>Points per unit</th></tr></thead><tbody>
    ${o.listed.map((p) => `<tr>
      <td><span class="sym">${esc(p.symbol)}</span><div class="cell-title">${esc(p.title)}</div></td>
      <td>${sourceBadge(p.impact_source)}</td>
      <td class="num">${p.best_impact_price != null ? `€${p.best_impact_price.toFixed(2)}/pt` : '—'}</td>
      <td><form class="row measure-form" data-id="${p.id}" style="gap:6px;flex-wrap:nowrap">
        <input name="score_per_unit" type="number" step="any" min="0" value="${p.score_per_unit ?? ''}" style="width:84px" title="impact points per ${esc(p.unit_name)}">
        <button class="small">Save as measured</button></form></td>
    </tr>`).join('')}</tbody></table></div>`;
  const sf = $('#solar-form');
  if (sf) {
    sf.onsubmit = async (e) => {
      e.preventDefault();
      const file = sf.elements.file.files[0];
      if (!file) return;
      let body;
      try {
        body = JSON.parse(await file.text());
      } catch {
        toast('That file is not JSON. Upload the file solar/detect.py writes.', 'err');
        return;
      }
      const r = await withBusy(sf, () => api(`/admin/projects/${sf.elements.project.value}/solar`, { method: 'POST', body }));
      if (r) {
        toast(esc(r.message));
        renderAdmin();
      }
    };
  }
  $$('.measure-form').forEach((form) => {
    form.onsubmit = async (e) => {
      e.preventDefault();
      const body = { impact_source: 'satellite', score_per_unit: form.elements.score_per_unit.value };
      const r = await withBusy(form, () => api(`/admin/projects/${form.dataset.id}/impact`, { method: 'POST', body }));
      if (r) {
        toast(esc(r.message));
        renderAdmin();
      }
    };
  });
}

function drawRatings(o) {
  $('#ratings').innerHTML = `<h3>NGO ratings <small>co-funding scorecard, priced into every point of impact</small></h3>
    <p class="muted small" style="margin-bottom:8px">Other companies, foundations and public funders backing an NGO make it more likely that the NGO is still there in three years. Record a co-funder from an annual report, IATI or 360Giving: the grade, the price of impact and waiting bids update straight away.</p>
    <div class="table-wrap"><table><thead><tr><th>NGO</th><th>Grade</th><th class="num">3-yr risk</th><th class="num">Co-funders</th><th class="num">Budget covered</th><th>Add co-funder</th></tr></thead><tbody>
    ${o.ratings.map((r) => `<tr>
      <td>${esc(r.name)}<div class="cell-title">${r.funders.map((f) => esc(f.name)).join(', ') || 'none on file'}</div></td>
      <td>${gradeBadge(r.grade)}</td>
      <td class="num">${fmt.pct(r.pd)}</td>
      <td class="num">${r.cofunders}</td>
      <td class="num">${fmt.pct(r.coverage)}</td>
      <td><form class="row funder-form" data-id="${r.ngo_id}" style="gap:6px;flex-wrap:nowrap">
        <input name="name" placeholder="Funder" style="width:130px" required>
        <select name="kind">${Object.entries(o.funder_kinds).map(([k, v]) => `<option value="${k}">${esc(v)}</option>`).join('')}</select>
        <input name="annual_eur" type="number" min="1" step="any" placeholder="€ a year" style="width:96px" required>
        <button class="small">Add</button></form></td>
    </tr>`).join('')}</tbody></table></div>`;
  $$('.funder-form').forEach((form) => {
    form.onsubmit = async (e) => {
      e.preventDefault();
      const r = await withBusy(form, () => api(`/admin/ngos/${form.dataset.id}/funders`, { method: 'POST', body: Object.fromEntries(new FormData(form)) }));
      if (r) {
        toast(esc(r.message));
        renderAdmin();
      }
    };
  });
}

function drawSettle(o) {
  $('#settle').innerHTML = `<h3>Settlement <small>pay NGOs what was filled</small></h3>
    <p class="muted small" style="margin-bottom:10px">Closes the period: every unsettled fill is grouped by NGO into a payout file for finance.</p>
    <button class="primary" id="settle-btn" ${o.unsettled_eur > 0 ? '' : 'disabled'}>Settle ${fmt.eur(o.unsettled_eur)}</button>
    <div id="settle-result" style="margin-top:10px"></div>
    <h3 style="margin-top:14px">History</h3>
    ${o.settlements.length ? `<table><tbody>${o.settlements.map((s) => `<tr>
      <td class="mono">#${s.id}</td><td class="dim small">${fmt.time(s.created_at)}</td>
      <td class="num">${fmt.eur(s.total_eur)}</td><td class="small">${plural(s.ngos, 'NGO')}</td>
      <td><a href="/api/admin/settlements/${s.id}.csv?as=${state.userId}">payout CSV</a></td></tr>`).join('')}</tbody></table>`
      : '<div class="empty">No settlements yet.</div>'}`;
  $('#settle-btn').onclick = async () => {
    const r = await withBusy($('#settle'), () => api('/admin/settle', { method: 'POST' }));
    if (!r) return;
    toast(esc(r.message));
    await renderAdmin();
    $('#settle-result').innerHTML = `<table><thead><tr><th>NGO</th><th>Project</th><th class="num">Units</th><th class="num">Payout</th></tr></thead><tbody>
      ${r.payouts.map((p) => `<tr><td>${esc(p.ngo_name)}</td><td class="sym small">${esc(p.symbol)}</td><td class="num">${fmt.units(p.units)} <span class="dim small">${esc(p.unit_name)}</span></td><td class="num">${fmt.eur(p.amount, 2)}</td></tr>`).join('')}
    </tbody></table>`;
  };
}

// ---------------------------------------------------------------------------
// boot
// ---------------------------------------------------------------------------
async function init() {
  await loadUsers();
  await refreshMe();
  $('#persona').onchange = async (e) => {
    await setPersona(Number(e.target.value));
    route();
  };
  window.addEventListener('hashchange', route);
  await route();
}

init().catch((err) => {
  view().innerHTML = `<div class="panel error">Could not start: ${esc(err.message)}</div>`;
});
