// Tiny SVG charts (no external libraries, works offline).
import { esc, num, fmtShort } from './ui.js';

const niceMax = (v) => { if (v <= 0) return 10; const p = 10 ** Math.floor(Math.log10(v)); const f = v / p; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 5 ? 5 : 10) * p; };

/** Planned vs actual bars per day, with the achievement % as a line on the right-hand axis. */
export function achievementChart(series) {
  const data = series.filter((d) => !(d.is_off && !d.planned && !d.actual));
  if (!data.length) return '<div class="empty"><strong>No production recorded in this period</strong><span>Enter daily production to see the chart.</span></div>';
  const W = 640, H = 250, L = 52, R = 44, T = 16, B = 38;
  const iw = W - L - R, ih = H - T - B;
  const max = niceMax(Math.max(...data.map((d) => Math.max(d.planned, d.actual))));
  const step = iw / data.length, bw = Math.min(18, step * 0.32);
  const y = (v) => T + ih - (v / max) * ih;
  const yp = (p) => T + ih - (Math.min(p, 120) / 120) * ih;
  let g = '';
  for (let i = 0; i <= 4; i++) {
    const v = (max / 4) * i, yy = y(v);
    g += `<line x1="${L}" x2="${W - R}" y1="${yy}" y2="${yy}" class="grid"/><text x="${L - 8}" y="${yy + 4}" class="axis" text-anchor="end">${num(Math.round(v))}</text>`;
    g += `<text x="${W - R + 8}" y="${yy + 4}" class="axis pct-axis">${Math.round(i * 30)}%</text>`;
  }
  let bars = '', pts = [];
  data.forEach((d, i) => {
    const cx = L + step * i + step / 2;
    bars += `<rect x="${cx - bw - 1}" y="${y(d.planned)}" width="${bw}" height="${T + ih - y(d.planned)}" rx="2" class="bar-plan"><title>${esc(d.date)} planned ${num(d.planned)}</title></rect>`;
    bars += `<rect x="${cx + 1}" y="${y(d.actual)}" width="${bw}" height="${T + ih - y(d.actual)}" rx="2" class="bar-act"><title>${esc(d.date)} actual ${num(d.actual)} (${d.achievement_pct}%)</title></rect>`;
    if (i % Math.ceil(data.length / 8) === 0) bars += `<text x="${cx}" y="${H - 14}" class="axis" text-anchor="middle">${esc(fmtShort(d.date))}</text>`;
    if (d.planned) pts.push([cx, yp(d.achievement_pct), d]);
  });
  const line = pts.length > 1 ? `<polyline points="${pts.map((p) => p.slice(0, 2).join(',')).join(' ')}" class="ach-line"/>` : '';
  const dots = pts.map(([x, yy, d]) => `<circle cx="${x}" cy="${yy}" r="3.5" class="ach-dot"><title>${esc(d.date)}: ${d.achievement_pct}%</title></circle>`).join('');
  return `<svg viewBox="0 0 ${W} ${H}" class="chart" role="img" aria-label="Planned versus actual production per day">${g}${bars}${line}${dots}</svg>
    <div class="legend"><span><i class="sw plan"></i>Planned</span><span><i class="sw act"></i>Actual</span><span><i class="sw ach"></i>Achievement % (right axis)</span></div>`;
}

/** Donut chart for the order status distribution. */
export function donut(segments, centerValue, centerLabel) {
  const total = segments.reduce((s, x) => s + x.value, 0);
  const R = 52, C = 2 * Math.PI * R;
  let off = 0, arcs = '';
  if (!total) arcs = `<circle cx="70" cy="70" r="${R}" fill="none" stroke="#e5e9f0" stroke-width="16"/>`;
  segments.forEach((s) => {
    if (!s.value) return;
    const len = (s.value / total) * C;
    arcs += `<circle cx="70" cy="70" r="${R}" fill="none" stroke="${s.color}" stroke-width="16" stroke-dasharray="${len} ${C - len}" stroke-dashoffset="${-off}" transform="rotate(-90 70 70)"><title>${esc(s.label)}: ${s.value}</title></circle>`;
    off += len;
  });
  return `<svg viewBox="0 0 140 140" class="donut" role="img" aria-label="Orders by status">${arcs}<text x="70" y="68" text-anchor="middle" class="donut-v">${esc(centerValue)}</text><text x="70" y="86" text-anchor="middle" class="donut-l">${esc(centerLabel)}</text></svg>`;
}
