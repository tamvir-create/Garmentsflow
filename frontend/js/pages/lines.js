// Production line management: capacity, loading, assigned styles and orders.
import { api } from '../api.js';
import { icon } from '../icons.js';
import { can, getMeta, invalidateMeta } from '../state.js';
import { html, setHTML, $, num, pct, fmtDate, toast, errorToast, openModal, formModal, statusBadge, emptyState } from '../ui.js';

const level = (p) => (p > 100 ? 'over' : p >= 90 ? 'hi' : p >= 60 ? 'ok' : 'lo');

export async function render(root) {
  const writer = can.write();
  const meta = await getMeta(true);
  const { lines } = await api.get('/lines/monitor');
  const refresh = () => { invalidateMeta(); root.innerHTML = ''; return render(root); };
  const meter = (label, value, text) => html`<div class="meter lv-${level(value)}"><div class="m-top"><span>${label}</span><b>${text}</b></div><div class="bar"><i style="width:${Math.min(100, value)}%"></i></div></div>`;
  setHTML(root, html`
    <div class="page-head"><div class="muted">${lines.length} lines · ${lines.filter((l) => l.is_active).length} active · total capacity ${num(lines.filter((l) => l.is_active).reduce((s, l) => s + l.daily_capacity, 0))} pcs/day</div>
      ${writer ? html`<button class="btn primary" id="new">${icon('plus', 16)} New Line</button>` : ''}</div>
    ${lines.length ? html`<div class="line-cards">${lines.map((l) => html`<div class="card line-card ${l.is_active ? '' : 'inactive'}">
      <h3><span>${l.code}</span><span class="pill ${l.is_active ? 'on' : 'off'}">${l.is_active ? 'Active' : 'Inactive'}</span></h3>
      <div class="meta">${l.name} · capacity <b>${num(l.daily_capacity)}</b> pcs/day</div>
      ${meter('Today', l.today_pct, `${num(l.today_load)} / ${num(l.daily_capacity)} (${pct(l.today_pct, 0)})`)}
      ${meter('Next 14 days (average)', l.avg_pct_14d, pct(l.avg_pct_14d, 0))}
      <div class="row muted" style="margin:10px 0 12px;font-size:12.5px"><span>${icon('box', 14)} ${l.plans.length} open order(s)</span><span>${icon('shirt', 14)} ${l.style_ids.length} assigned style(s)</span></div>
      <div class="row"><button class="btn sm" data-detail="${l.id}">Orders &amp; styles</button>${writer ? html`<button class="btn sm" data-edit="${l.id}">${icon('edit', 14)} Edit</button>` : ''}</div></div>`)}</div>`
      : emptyState('No production lines yet', 'Create the first line to start planning.')}`);
  $('#new', root)?.addEventListener('click', () => lineForm(null));
  root.querySelectorAll('[data-edit]').forEach((b) => { b.onclick = () => lineForm(lines.find((l) => l.id === Number(b.dataset.edit))); });
  root.querySelectorAll('[data-detail]').forEach((b) => { b.onclick = () => detail(lines.find((l) => l.id === Number(b.dataset.detail))); });

  function lineForm(line) {
    formModal({
      title: line ? `Edit line ${line.code}` : 'Create production line', width: 520, submitLabel: line ? 'Save changes' : 'Create line',
      values: line || { is_active: true, sort_order: lines.length + 1 },
      fields: [{ name: 'code', label: 'Line code', required: true, placeholder: 'e.g. L-10' }, { name: 'name', label: 'Line name', required: true },
        { name: 'daily_capacity', label: 'Daily capacity (pcs)', type: 'number', min: 1, required: true }, { name: 'sort_order', label: 'Display order', type: 'number', min: 0 },
        { name: 'is_active', label: 'Line is active', type: 'checkbox' }],
      submit: async (v, m) => { if (line) await api.put(`/masters/lines/${line.id}`, v); else await api.post('/masters/lines', v); m.close(); toast('Line saved.', 'success'); refresh(); },
    });
  }

  async function detail(line) {
    const { plans } = await api.get('/plans');
    const others = plans.filter((p) => p.line_id !== line.id && p.status !== 'Completed');
    const picked = new Set(line.style_ids);
    openModal({
      title: `Line ${line.code} · ${line.name}`, width: 820,
      body: html`<h4 style="margin-bottom:8px">Open orders on this line</h4>
        ${line.plans.length ? html`<div class="table-wrap"><table class="data"><thead><tr><th>PO</th><th>Style</th><th>Buyer</th><th>Period</th><th class="num">Target/day</th><th class="num">Remaining</th><th>Status</th></tr></thead>
          <tbody>${line.plans.map((p) => html`<tr><td><b>${p.po_number}</b></td><td>${p.style_no}</td><td>${p.buyer_name}</td><td class="nowrap">${fmtDate(p.start_date)} → ${fmtDate(p.end_date)}</td><td class="num">${num(p.daily_target)}</td><td class="num">${num(p.remaining_qty)}</td><td>${statusBadge(p.status)}</td></tr>`)}</tbody></table></div>`
          : html`<p class="muted">No open orders are assigned to this line.</p>`}
        ${writer ? html`<h4 style="margin:20px 0 8px">Assign an order to this line</h4><div class="row"><select id="assign-sel"><option value="">Select an order from another line…</option>
          ${others.map((p) => html`<option value="${p.id}">${p.po_number} · ${p.style_no} · now on ${p.line_code} (${num(p.daily_target)}/day, ${fmtDate(p.start_date)})</option>`)}</select>
          <button class="btn primary" id="assign-btn">Assign</button></div><div class="form-errors" id="assign-err" hidden style="margin-top:10px"></div>
          <h4 style="margin:20px 0 4px">Styles this line can run</h4><p class="muted" style="margin:0 0 8px;font-size:12.5px">Scheduling a style that is not ticked is still possible but shows a warning.</p>
          <div class="days-pick" id="styles">${meta.styles.map((s) => html`<label><input type="checkbox" value="${s.id}" ${picked.has(s.id) ? 'checked' : ''}> ${s.style_no}</label>`)}</div>` : ''}`,
      actions: writer ? [{ label: 'Close', onClick: (m) => m.close() }, { label: 'Save style assignment', kind: 'primary', onClick: async (m) => {
        const ids = [...m.el.querySelectorAll('#styles input:checked')].map((i) => Number(i.value));
        try { await api.put(`/lines/${line.id}/styles`, { style_ids: ids }); m.close(); toast('Style assignment saved.', 'success'); refresh(); } catch (e) { errorToast(e); }
      } }] : [{ label: 'Close', onClick: (m) => m.close() }],
      onMount: (m) => {
        $('#assign-btn', m.el)?.addEventListener('click', async () => {
          const p = others.find((x) => String(x.id) === $('#assign-sel', m.el).value); const box = $('#assign-err', m.el);
          box.hidden = true; if (!p) return;
          try { const res = await api.post(`/plans/${p.id}/move`, { line_id: line.id, start_date: p.start_date }); m.close(); toast(`${p.po_number} assigned to ${line.code}.`, 'success'); (res.warnings || []).forEach((w) => toast(w, 'warning', 8000)); refresh(); }
          catch (e) { box.hidden = false; box.textContent = e.message; }
        });
      },
    });
  }
}
