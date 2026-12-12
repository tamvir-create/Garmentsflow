// Daily production entry with automatic gap / achievement calculation.
import { api, download } from '../api.js';
import { icon } from '../icons.js';
import { can, getMeta } from '../state.js';
import {
  html, raw, esc, setHTML, $, num, pct, fmtDate, addDays, todayISO, toast, errorToast, confirmDialog, formModal,
  fieldHtml, collectForm, showErrors, achPill, emptyState, loading,
} from '../ui.js';

const FILTER = { date_from: addDays(todayISO(), -6), date_to: todayISO(), line_id: '', po: '' };

export async function render(root, { params }) {
  const meta = await getMeta(true);
  const writer = can.write();
  let plans = [], current = null;
  const fields = {
    production_date: { name: 'production_date', label: 'Production Date', type: 'date', required: true },
    plan_id: { name: 'plan_id', label: 'PO Number / Style', type: 'select', required: true, options: [] },
    line: { name: 'line', label: 'Production Line', readonly: true },
    planned_qty: { name: 'planned_qty', label: 'Planned Quantity', type: 'number', min: 0, required: true },
    actual_qty: { name: 'actual_qty', label: 'Actual Quantity', type: 'number', min: 0, required: true },
    remarks: { name: 'remarks', label: 'Remarks', full: true },
  };
  setHTML(root, html`
    ${writer ? html`<div class="card" style="margin-bottom:16px"><div class="card-head"><h2>New production entry</h2><span class="muted" id="plan-info"></span></div>
      <div class="card-body"><form id="entry" class="form-grid" style="grid-template-columns:repeat(4,minmax(0,1fr))" novalidate>
        <div class="form-errors" hidden></div>
        ${fieldHtml(fields.production_date, todayISO())}${fieldHtml(fields.plan_id, '')}${fieldHtml(fields.line, '')}${fieldHtml(fields.planned_qty, '')}
        ${fieldHtml(fields.actual_qty, '')}${fieldHtml({ ...fields.remarks, full: false }, '')}
        <div class="field" style="grid-column:span 2"><label>Automatic calculation</label>
          <div class="chips" id="calc"><div class="stat-chip">Production gap<b id="c-gap">–</b></div><div class="stat-chip">Achievement<b id="c-ach">–</b></div><div class="stat-chip">Order remaining<b id="c-rem">–</b></div></div></div>
        <div class="full row" style="grid-column:1/-1;justify-content:flex-end"><button class="btn primary" type="submit" id="save">${icon('check', 16)} Save entry</button></div>
      </form></div></div>` : ''}
    <div class="card"><div class="card-head"><h2>Production records</h2>
      <form class="row wrap" id="flt"><input type="date" name="date_from" value="${FILTER.date_from}" style="width:150px" aria-label="From"><span class="muted">to</span><input type="date" name="date_to" value="${FILTER.date_to}" style="width:150px" aria-label="To">
        <select name="line_id" style="width:130px" aria-label="Line"><option value="">All lines</option>${meta.lines.map((l) => html`<option value="${l.id}" ${String(l.id) === String(FILTER.line_id) ? 'selected' : ''}>${l.code}</option>`)}</select>
        <input type="text" name="po" value="${FILTER.po}" placeholder="PO number" style="width:140px" aria-label="PO number"><button class="btn primary sm" type="submit">${icon('search', 14)} Filter</button><button class="btn sm" type="button" id="exp">${icon('download', 14)} Excel</button></form></div>
      <div id="records"></div></div>`);

  // ---- entry form
  const form = $('#entry', root);
  const calc = () => {
    if (!form) return;
    const p = Number(form.planned_qty.value), a = Number(form.actual_qty.value);
    const ok = form.planned_qty.value !== '' && form.actual_qty.value !== '' && p >= 0 && a >= 0;
    $('#c-gap', root).textContent = ok ? num(p - a) : '–';
    $('#c-ach', root).textContent = ok ? (p > 0 ? pct(Math.round((a / p) * 10000) / 100) : '0%') : '–';
    $('#c-rem', root).textContent = ok && current ? num(Math.max(current.remaining_qty - a, 0)) : '–';
  };
  const pick = () => {
    current = plans.find((p) => String(p.id) === form.plan_id.value) || null;
    form.line.value = current ? current.line_code : '';
    if (current) form.planned_qty.value = current.daily_target;
    $('#plan-info', root).textContent = current ? `Order ${num(current.order_qty)} pcs · produced ${num(current.produced_qty)} · remaining ${num(current.remaining_qty)} · target ${num(current.daily_target)}/day` : '';
    calc();
  };
  const loadPlans = async (keep) => {
    const res = await api.get('/production/entry-plans', { date: form.production_date.value });
    plans = res.plans;
    form.plan_id.innerHTML = `<option value="">Select PO…</option>` + plans.map((p) => `<option value="${p.id}" ${p.entered ? 'disabled' : ''}>${esc(p.po_number)} · ${esc(p.style_no)} · ${esc(p.line_code)}${p.entered ? ' (already entered)' : ''}</option>`).join('');
    if (keep && plans.some((p) => String(p.id) === String(keep) && !p.entered)) form.plan_id.value = keep;
    pick();
  };
  if (form) {
    form.production_date.max = todayISO();
    form.production_date.addEventListener('change', () => loadPlans(form.plan_id.value).catch(errorToast));
    form.plan_id.addEventListener('change', pick);
    form.planned_qty.addEventListener('input', calc);
    form.actual_qty.addEventListener('input', calc);
    form.addEventListener('submit', async (e) => {
      e.preventDefault();
      showErrors(form, null);
      const btn = $('#save', root); btn.disabled = true;
      try {
        const res = await api.post('/production/daily', collectForm(form, [fields.production_date, fields.plan_id, fields.planned_qty, fields.actual_qty, fields.remarks]));
        toast(`Saved: ${res.record.po_number} on ${fmtDate(res.record.production_date)} – achievement ${pct(res.record.achievement_pct)}.`, 'success');
        (res.warnings || []).forEach((w) => toast(w, 'warning', 9000));
        form.actual_qty.value = ''; form.remarks.value = '';
        await loadPlans(''); loadRecords();
      } catch (err) { showErrors(form, err); if (!err.details?.length) errorToast(err); }
      finally { btn.disabled = false; }
    });
    await loadPlans(params.plan || '');
  }

  // ---- records table
  const flt = $('#flt', root);
  async function loadRecords() {
    const host = $('#records', root);
    setHTML(host, loading());
    try {
      const { records } = await api.get('/production/daily', FILTER);
      if (!records.length) { setHTML(host, emptyState('No production records in this range', 'Change the date range, or add an entry above.')); return; }
      setHTML(host, html`<div class="table-wrap"><table class="data"><thead><tr><th>Date</th><th>Line</th><th>Buyer</th><th>Style</th><th>PO Number</th><th class="num">Planned</th><th class="num">Actual</th><th class="num">Gap</th><th class="num">Order remaining</th><th>Achievement</th><th></th></tr></thead>
        <tbody>${records.map((r) => html`<tr><td class="nowrap">${fmtDate(r.production_date)}</td><td>${r.line_code}</td><td>${r.buyer_name}</td><td>${r.style_no}</td><td><b>${r.po_number}</b></td>
          <td class="num">${num(r.planned_qty)}</td><td class="num">${num(r.actual_qty)}</td><td class="num" style="color:${r.gap_qty > 0 ? 'var(--red)' : 'var(--green)'}">${num(r.gap_qty)}</td><td class="num">${num(r.remaining_qty)}</td><td>${achPill(r.achievement_pct)}</td>
          <td>${writer ? html`<div class="actions"><button class="icon-btn" data-edit="${r.id}" title="Edit" aria-label="Edit record">${icon('edit', 16)}</button><button class="icon-btn danger" data-del="${r.id}" title="Delete" aria-label="Delete record">${icon('trash', 16)}</button></div>` : ''}</td></tr>`)}</tbody></table></div>
        <div class="card-body muted">${records.length} record(s) · gap = planned − actual</div>`);
      host.querySelectorAll('[data-edit]').forEach((b) => { b.onclick = () => editRecord(records.find((r) => r.id === Number(b.dataset.edit))); });
      host.querySelectorAll('[data-del]').forEach((b) => { b.onclick = async () => {
        const r = records.find((x) => x.id === Number(b.dataset.del));
        if (!(await confirmDialog({ title: 'Delete record?', message: `Delete the entry for ${r.po_number} on ${fmtDate(r.production_date)}?`, confirmLabel: 'Delete', danger: true }))) return;
        try { await api.del(`/production/daily/${r.id}`); toast('Record deleted.', 'success'); loadRecords(); if (form) loadPlans(form.plan_id.value); } catch (e) { errorToast(e); }
      }; });
    } catch (e) { setHTML(host, emptyState('Records could not be loaded', e.message)); }
  }
  function editRecord(r) {
    formModal({
      title: `Edit ${r.po_number} · ${fmtDate(r.production_date)}`, width: 520, intro: `${r.style_no} on line ${r.line_code}`,
      fields: [fields.planned_qty, fields.actual_qty, { ...fields.remarks }], values: r,
      submit: async (v, m) => { const res = await api.put(`/production/daily/${r.id}`, v); m.close(); toast('Record updated.', 'success'); (res.warnings || []).forEach((w) => toast(w, 'warning', 8000)); loadRecords(); if (form) loadPlans(form.plan_id.value); },
    });
  }
  flt.addEventListener('submit', (e) => { e.preventDefault(); Object.keys(FILTER).forEach((k) => { FILTER[k] = flt[k].value.trim(); }); loadRecords(); });
  $('#exp', root).onclick = async () => { Object.keys(FILTER).forEach((k) => { FILTER[k] = flt[k].value.trim(); }); try { await download('/excel/export/daily', FILTER); } catch (e) { errorToast(e); } };
  await loadRecords();
}
