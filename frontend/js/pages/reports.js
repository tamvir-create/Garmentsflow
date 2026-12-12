// Reports page + the "Export Report" dialog (shared with the Planning Board quick action).
import { api, download } from '../api.js';
import { icon } from '../icons.js';
import {
  html, raw, esc, setHTML, $, $$, num, pct, fmtDate, addDays, todayISO, toast, errorToast, openModal,
  statusBadge, achPill, emptyState, loading,
} from '../ui.js';

export const KINDS = [
  ['daily', 'Daily'], ['weekly', 'Weekly'], ['monthly', 'Monthly'],
  ['line', 'Line-wise'], ['style', 'Style-wise'], ['planned_vs_actual', 'Planned vs Actual'],
];
const monthStart = () => todayISO().slice(0, 8) + '01';

/** Input controls that a report type needs. */
export function paramControls(kind, v) {
  if (kind === 'daily') return html`<div class="f"><label>Date</label><input type="date" name="date" value="${v.date}"></div>`;
  if (kind === 'weekly') return html`<div class="f"><label>Any date in the week (Mon–Sun)</label><input type="date" name="date" value="${v.date}"></div>`;
  if (kind === 'monthly') return html`<div class="f"><label>Month</label><input type="month" name="month" value="${v.month}"></div>`;
  return html`<div class="f"><label>From</label><input type="date" name="date_from" value="${v.date_from}"></div><div class="f"><label>To</label><input type="date" name="date_to" value="${v.date_to}"></div>`;
}
export function readParams(kind, scope) {
  const g = (n) => $(`[name=${n}]`, scope)?.value || '';
  if (kind === 'daily' || kind === 'weekly') return { date: g('date') };
  if (kind === 'monthly') return { month: g('month') };
  return { date_from: g('date_from'), date_to: g('date_to') };
}

const R = { kind: 'daily', date: addDays(todayISO(), -1), month: todayISO().slice(0, 7), date_from: monthStart(), date_to: todayISO(), primed: false };

function cell(col, row) {
  const v = row[col.key];
  if (col.type === 'int') return html`<td class="num">${num(v)}</td>`;
  if (col.type === 'pct') return html`<td class="num">${achPill(v)}</td>`;
  if (col.key === 'status') return html`<td>${statusBadge(v)}</td>`;
  return html`<td>${v ?? ''}</td>`;
}

export async function render(root) {
  if (!R.primed) {   // start the daily report on the most recent day that actually has records
    R.primed = true;
    try {
      const recent = await api.get('/production/daily', { date_from: addDays(todayISO(), -30), date_to: todayISO() });
      if (recent.records[0]) R.date = recent.records[0].production_date;
    } catch { /* keep default */ }
  }
  setHTML(root, html`
    <div class="page-head"><div class="tabs" id="tabs">${KINDS.map(([k, l]) => html`<button data-k="${k}" class="${k === R.kind ? 'active' : ''}">${l}</button>`)}</div>
      <button class="btn" id="export">${icon('download', 16)} Export to Excel</button></div>
    <div class="card" style="margin-bottom:16px"><form class="filters" id="params" style="grid-template-columns:repeat(2,minmax(0,220px)) auto"></form></div>
    <div class="card"><div class="card-head"><h2 id="rep-title">Report</h2><span class="muted" id="rep-period"></span></div><div id="rep-body"></div></div>`);
  const form = $('#params', root);
  const drawParams = () => { setHTML(form, html`${paramControls(R.kind, R)}<div class="filter-btns"><button class="btn primary" type="submit">Run report</button></div>`); };
  const store = () => Object.assign(R, readParams(R.kind, form));
  const run = async () => {
    store();
    const body = $('#rep-body', root);
    setHTML(body, loading());
    try {
      const rep = await api.get(`/reports/${R.kind}`, readParams(R.kind, form));
      $('#rep-title', root).textContent = rep.title;
      $('#rep-period', root).textContent = rep.period.label;
      if (!rep.rows.length) { setHTML(body, emptyState('No production recorded for this period', 'Choose another date or range, or enter daily production first.')); return; }
      const t = rep.totals;
      setHTML(body, html`
        <div class="card-body chips"><div class="stat-chip">Planned<b>${num(t.planned)}</b></div><div class="stat-chip">Actual<b>${num(t.actual)}</b></div>
          <div class="stat-chip">Gap<b>${num(t.gap)}</b></div><div class="stat-chip">Achievement<b>${pct(t.achievement_pct)}</b></div></div>
        <div class="table-wrap"><table class="data"><thead><tr>${rep.columns.map((c) => html`<th class="${c.type === 'int' || c.type === 'pct' ? 'num' : ''}">${c.label}</th>`)}</tr></thead>
          <tbody>${rep.rows.map((r) => html`<tr>${rep.columns.map((c) => cell(c, r))}</tr>`)}
          <tr class="total">${rep.columns.map((c, i) => (i === 0 ? html`<td>Total</td>` : c.key in t ? (c.type === 'pct' ? html`<td class="num">${pct(t[c.key])}</td>` : html`<td class="num">${num(t[c.key])}</td>`) : html`<td></td>`))}</tr></tbody></table></div>`);
    } catch (e) { setHTML(body, emptyState('The report could not be created', e.message)); }
  };
  $$('#tabs button', root).forEach((b) => { b.onclick = () => { store(); R.kind = b.dataset.k; $$('#tabs button', root).forEach((x) => x.classList.toggle('active', x === b)); drawParams(); run(); }; });
  form.addEventListener('submit', (e) => { e.preventDefault(); run(); });
  $('#export', root).onclick = async () => { try { await download(`/excel/export/report/${R.kind}`, readParams(R.kind, form)); } catch (e) { errorToast(e); } };
  drawParams();
  await run();
}

/** Dialog: choose a report and period, then download it as Excel. */
export function openExportModal(defaults = {}) {
  const v = { date: todayISO(), month: todayISO().slice(0, 7), date_from: defaults.date_from || monthStart(), date_to: defaults.date_to || todayISO() };
  let kind = 'planned_vs_actual';
  const ctl = openModal({
    title: 'Export report to Excel', width: 560,
    body: html`<div class="form-grid"><div class="field full"><label>Report</label><select id="exp-kind">${KINDS.map(([k, l]) => html`<option value="${k}" ${k === kind ? 'selected' : ''}>${l} report</option>`)}</select></div>
      <div class="filters" id="exp-params" style="grid-column:1/-1;padding:0;grid-template-columns:1fr 1fr"></div></div>`,
    actions: [{ label: 'Cancel', onClick: (m) => m.close() }, { label: 'Download Excel', kind: 'primary', onClick: async (m, btn) => {
      btn.disabled = true;
      try { await download(`/excel/export/report/${kind}`, readParams(kind, m.el)); m.close(); toast('Report exported.', 'success'); }
      catch (e) { errorToast(e); } finally { btn.disabled = false; }
    } }],
    onMount: (m) => {
      const draw = () => setHTML($('#exp-params', m.el), paramControls(kind, v));
      $('#exp-kind', m.el).onchange = (e) => { Object.assign(v, readParams(kind, m.el)); kind = e.target.value; draw(); };
      draw();
    },
  });
  return ctl;
}
