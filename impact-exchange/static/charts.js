// Tiny SVG chart helpers. No dependencies, so the demo works offline.

export const esc = (s) =>
  String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

const last = (arr) => arr[arr.length - 1];

export const compact = (v) => {
  const a = Math.abs(v);
  if (a >= 1e6) return (v / 1e6).toFixed(1) + 'm';
  if (a >= 1e4) return Math.round(v / 1e3) + 'k';
  if (a >= 1e3) return (v / 1e3).toFixed(1) + 'k';
  if (a > 0 && a < 10) return v.toFixed(1);
  return String(Math.round(v));
};

function niceTicks(lo, hi, n = 4) {
  const span = hi - lo;
  if (!(span > 0)) return [lo];
  const raw = span / n;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => span / s <= n) || 10 * mag;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(Number(v.toFixed(10)));
  return out;
}

/** Depth chart of a category book. x = price of impact (EUR per point), y = cumulative EUR (sqrt scale). */
export function depthChart(book, { width = 560, height = 180 } = {}) {
  const asks = (book?.asks || []).filter((l) => l.price != null);
  const bids = (book?.bids || []).filter((l) => l.price != null);
  if (!asks.length && !bids.length) return '<div class="empty">No depth in this category yet.</div>';
  const pad = { l: 46, r: 12, t: 10, b: 24 };
  const W = width - pad.l - pad.r;
  const H = height - pad.t - pad.b;
  const prices = [...asks.map((a) => a.price), ...bids.map((b) => b.price)];
  let lo = Math.min(...prices);
  let hi = Math.max(...prices);
  const span = Math.max(hi - lo, hi * 0.25, 1);
  lo = Math.max(0, lo - span * 0.35);
  hi = hi + span * 0.35;

  let c = 0;
  const askPts = asks.map((a) => ({ p: a.price, c: (c += a.amount) }));
  c = 0;
  const bidPts = [...bids].sort((a, b) => b.price - a.price).map((b) => ({ p: b.price, c: (c += b.amount) }));
  const maxC = Math.max(askPts.length ? last(askPts).c : 0, bidPts.length ? last(bidPts).c : 0, 1);
  const x = (p) => pad.l + ((p - lo) / (hi - lo)) * W;
  const y = (v) => pad.t + H - Math.sqrt(v / maxC) * H;

  const steps = (pts, edge) => {
    if (!pts.length) return '';
    let d = `M${x(pts[0].p)},${y(0)}`;
    pts.forEach((pt, i) => {
      d += ` L${x(pt.p)},${y(i ? pts[i - 1].c : 0)} L${x(pt.p)},${y(pt.c)}`;
    });
    return d + ` L${x(edge)},${y(last(pts).c)} L${x(edge)},${y(0)} Z`;
  };

  const xt = niceTicks(lo, hi, 5)
    .map((v) => `<text x="${x(v)}" y="${height - 6}" text-anchor="middle">€${v.toFixed(v < 10 ? 1 : 0)}</text>`)
    .join('');
  const yt = [0.04, 0.25, 1]
    .map((f) => {
      const v = maxC * f;
      return `<line class="grid" x1="${pad.l}" x2="${pad.l + W}" y1="${y(v)}" y2="${y(v)}"/>` +
        `<text x="${pad.l - 6}" y="${y(v) + 3}" text-anchor="end">€${compact(v)}</text>`;
    })
    .join('');
  const labels = [
    askPts.length ? `<text x="${x(askPts[0].p) + 4}" y="${pad.t + 10}" style="fill:var(--ask)">best ask €${askPts[0].p.toFixed(2)}</text>` : '',
    bidPts.length ? `<text x="${x(bidPts[0].p) - 4}" y="${pad.t + 22}" text-anchor="end" style="fill:var(--bid)">best bid €${bidPts[0].p.toFixed(2)}</text>` : '',
  ].join('');

  return `<svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="Depth chart">
    ${yt}
    <path d="${steps(bidPts, lo)}" style="fill:rgba(104,211,145,.18);stroke:var(--bid);stroke-width:1.5"/>
    <path d="${steps(askPts, hi)}" style="fill:rgba(246,173,85,.16);stroke:var(--ask);stroke-width:1.5"/>
    <line class="axis" x1="${pad.l}" x2="${pad.l + W}" y1="${pad.t + H}" y2="${pad.t + H}"/>
    ${xt}${labels}
  </svg>`;
}

/** Solar arrays around a project site, north up. Arrays are boxes in metres from the
 *  project's coordinates (x east, y north); arrays marked `new` get the donor colour.
 *  `extent` is the half-width shown in metres: pass the same one to maps you compare. */
export function siteMap(arrays, radius, { size = 200, extent = radius } = {}) {
  const pad = 8;
  const c = size / 2;
  const s = (c - pad) / extent; // px per metre
  const boxes = (arrays || []).map((a) => {
    const w = Math.max(a.w * s, 2.5);
    const h = Math.max(a.h * s, 2.5);
    return `<rect x="${(c + a.x * s - w / 2).toFixed(1)}" y="${(c - a.y * s - h / 2).toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" class="${a.new ? 'new' : 'old'}"/>`;
  }).join('');
  const bar = [500, 200, 100, 50, 20, 10].find((m) => m <= extent / 2.5) || 5;
  return `<svg class="site-map" viewBox="0 0 ${size} ${size}" role="img" aria-label="Solar arrays around the project site">
    <circle cx="${c}" cy="${c}" r="${(radius * s).toFixed(1)}" class="ring"/>
    <path d="M${c - 5},${c}H${c + 5}M${c},${c - 5}V${c + 5}" class="pin"/>
    ${boxes}
    <path d="M${pad},${size - pad}h${(bar * s).toFixed(1)}" class="bar"/>
    <text x="${pad}" y="${size - pad - 4}">${bar} m</text>
    <text x="${size - pad}" y="${pad + 8}" text-anchor="end">N</text>
  </svg>`;
}

/** Horizontal share bars. */
export function hbars(rows, { text = (r) => r.share, value = (r) => r.share, label = (r) => r.key } = {}) {
  if (!rows || !rows.length) return '<div class="empty">—</div>';
  const max = Math.max(...rows.map(value)) * 1.05 || 1;
  return `<div class="hbars">${rows
    .map((r) => `<div class="hbar">
      <span class="label" title="${esc(label(r))}">${esc(label(r))}</span>
      <span class="track"><span class="fill" style="width:${((value(r) / max) * 100).toFixed(2)}%"></span></span>
      <span class="val">${text(r)}</span></div>`)
    .join('')}</div>`;
}
