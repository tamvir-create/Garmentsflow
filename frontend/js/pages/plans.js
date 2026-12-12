// Production plans list: create, edit, delete, filter, export.
import { api, download } from '../api.js';
import { icon } from '../icons.js';
import { can, getMeta, navigate } from '../state.js';
import { html, setHTML, esc, $, num, pct, fmtDate, toast, errorToast, confirmDialog, statusBadge, emptyState, loading } from '../ui.js';
import { openPlanForm } from './planform.js';

const F = { buyer_id: '', style_id: '', po: '', line_id: '', status: '', date_from: '', date_to: '' };

export async function render(root) {
  const meta = await getMeta(true);
  const writer = can.write();
  const sel = (name, label, all, items, valKey, lblFn) => html`<div class="f"><label>${label}</label><select name="${name}"><option value="">${all}</option>${items.map((x) => html`<option value="${x[valKey]}" ${String(x[valKey]) === String(F[name]) ? 'selected' : ''}>${lblFn(x)}</option>`)}</select></div>`;
  setHTML(root, html`
    <div class="page-head"><div class="muted">All orders scheduled on production lines. Status is calculated from dates and recorded production.</div>
      <div class="row">${writer ? html`<button class="btn" id="imp">${icon('upload', 16)} Import Excel</button>` : ''}<button class="btn" id="exp">${icon('download', 16)} Export Excel</button>
      ${writer ? html`<button class="btn primary" id="new">${icon('plus', 16)} New Plan</button>` : ''}</div></div>
    <div class="card" style="margin-bottom:16px"><form class="filters" id="f" style="grid-template-columns:repeat(4,minmax(0,1fr))">
      ${sel('buyer_id', 'Buyer', 'All buyers', meta.buyers, 'id', (b) => b.name)}
      ${sel('style_id', 'Style', 'All styles', meta.styles, 'id', (s) => s.style_no)}
      <div class="f"><label>PO Number</label><input type="text" name="po" value="${F.po}" placeholder="Search PO…"></div>
      ${sel('line_id', 'Production line', 'All lines', meta.lines, 'id', (l) => l.code)}
      ${sel('status', 'Status', 'Any status', meta.statuses.map((s) => ({ v: s })), 'v', (s) => s.v)}
      <div class="f"><label>Active from</label><input type="date" name="date_from" value="${F.date_from}"></div>
      <div class="f"><label>Active until</label><input type="date" name="date_to" value="${F.date_to}"></div>
      <div class="filter-btns"><button class="btn primary" type="submit">${icon('filter', 15)} Apply</button><button type="button" class="btn" id="reset">Reset</button></div>
    </form></div>
    <div class="card"><div id="table"></div></div>`);
  const form = $('#f', root);
  const read = () => Object.keys(F).forEach((k) => { F[k] = form[k].value.trim(); });
  const load = async () => {
    const host = $('#table', root);
    setHTML(host, loading());
    try {
      const { plans } = await api.get('/plans', F);
      if (!plans.length) { setHTML(host, emptyState('No production plans found', writer ? 'Create a plan or import an Excel file.' : 'Try different filters.')); return; }
      setHTML(host, html`<div class="table-wrap"><table class="data"><thead><tr><th>PO Number</th><th>Buyer</th><th>Style</th><th>Line</th><th class="num">Order Qty</th><th class="num">Daily Target</th><th>Start</th><th>End</th><th>Delivery</th><th>Progress</th><th class="num">Remaining</th><th>Status</th><th></th></tr></thead>
        <tbody>${plans.map((p) => html`<tr><td><b>${p.po_number}</b></td><td>${p.buyer_name}</td><td title="${p.style_desc || ''}">${p.style_no}</td><td>${p.line_code}</td><td class="num">${num(p.order_qty)}</td><td class="num">${num(p.daily_target)}</td>
          <td class="nowrap">${fmtDate(p.start_date)}</td><td class="nowrap">${fmtDate(p.end_date)}</td><td class="nowrap">${fmtDate(p.delivery_date)}</td>
          <td><div class="progress"><div class="bar lv-ok"><i style="width:${Math.min(100, p.progress_pct)}%"></i></div><span>${pct(p.progress_pct, 0)}</span></div></td>
          <td class="num">${num(p.remaining_qty)}</td><td>${statusBadge(p.status)}</td>
          <td>${writer ? html`<div class="actions"><button class="icon-btn" data-edit="${p.id}" title="Edit" aria-label="Edit ${p.po_number}">${icon('edit', 16)}</button><button class="icon-btn danger" data-del="${p.id}" title="Delete" aria-label="Delete ${p.po_number}">${icon('trash', 16)}</button></div>` : ''}</td></tr>`)}</tbody></table></div>
        <div class="card-body muted">${plans.length} plan(s)</div>`);
      host.querySelectorAll('[data-edit]').forEach((b) => { b.onclick = () => openPlanForm({ plan: plans.find((p) => p.id === Number(b.dataset.edit)), onSaved: load }); });
      host.querySelectorAll('[data-del]').forEach((b) => { b.onclick = async () => {
        const p = plans.find((x) => x.id === Number(b.dataset.del));
        if (!(await confirmDialog({ title: 'Delete plan?', message: `Delete ${p.po_number} (${p.style_no})? This cannot be undone.`, confirmLabel: 'Delete', danger: true }))) return;
        try { await api.del(`/plans/${p.id}`); toast('Plan deleted.', 'success'); load(); } catch (e) { errorToast(e); }
      }; });
    } catch (e) { setHTML(host, emptyState('Plans could not be loaded', e.message)); }
  };
  form.addEventListener('submit', (e) => { e.preventDefault(); read(); load(); });
  $('#reset', root).onclick = () => { Object.keys(F).forEach((k) => { F[k] = ''; form[k].value = ''; }); load(); };
  $('#new', root)?.addEventListener('click', () => openPlanForm({ onSaved: load }));
  $('#imp', root)?.addEventListener('click', () => navigate('#/excel'));
  $('#exp', root).onclick = async () => { read(); try { const { status, ...q } = F; await download('/excel/export/plans', q); } catch (e) { errorToast(e); } };
  await load();
}
