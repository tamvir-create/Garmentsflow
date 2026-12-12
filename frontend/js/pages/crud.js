// Reusable table with add / edit / delete for master data and users.
import { api } from '../api.js';
import { icon } from '../icons.js';
import { html, setHTML, $, toast, errorToast, confirmDialog, formModal, emptyState, loading } from '../ui.js';

/**
 * cfg: { base, singular, columns:[{label, render(row), cls}], fields(row)->array|Promise, canEdit,
 *        rowActions:[{icon,title,onClick(row, reload)}], onChange }
 */
export async function crudTable(host, cfg) {
  let rows = [];
  async function reload() {
    setHTML(host, loading());
    try { rows = (await api.get(cfg.base)).rows; draw(); }
    catch (e) { setHTML(host, emptyState('Could not load data', e.message)); }
  }
  function changed() { window.dispatchEvent(new Event('gf:master-changed')); cfg.onChange?.(); }
  function draw() {
    setHTML(host, html`
      <div class="card-head"><h2>${cfg.title}<span class="sub">${rows.length} record(s)</span></h2>
        ${cfg.canEdit ? html`<button class="btn primary" id="add">${icon('plus', 16)} Add ${cfg.singular}</button>` : ''}</div>
      ${rows.length ? html`<div class="table-wrap"><table class="data"><thead><tr>${cfg.columns.map((c) => html`<th class="${c.cls || ''}">${c.label}</th>`)}<th></th></tr></thead>
        <tbody>${rows.map((r, i) => html`<tr>${cfg.columns.map((c) => html`<td class="${c.cls || ''}">${c.render(r)}</td>`)}
          <td>${cfg.canEdit ? html`<div class="actions">${(cfg.rowActions || []).map((a, j) => html`<button class="icon-btn" data-act="${j}" data-i="${i}" title="${a.title}" aria-label="${a.title}">${icon(a.icon, 16)}</button>`)}
            <button class="icon-btn" data-edit="${i}" title="Edit" aria-label="Edit">${icon('edit', 16)}</button><button class="icon-btn danger" data-del="${i}" title="Delete" aria-label="Delete">${icon('trash', 16)}</button></div>` : ''}</td></tr>`)}</tbody></table></div>`
        : emptyState(`No ${cfg.singular.toLowerCase()} records yet`, cfg.canEdit ? `Use "Add ${cfg.singular}" to create the first one.` : '')}`);
    $('#add', host)?.addEventListener('click', () => openForm(null));
    host.querySelectorAll('[data-edit]').forEach((b) => { b.onclick = () => openForm(rows[b.dataset.edit]); });
    host.querySelectorAll('[data-act]').forEach((b) => { b.onclick = () => cfg.rowActions[b.dataset.act].onClick(rows[b.dataset.i], reload); });
    host.querySelectorAll('[data-del]').forEach((b) => { b.onclick = async () => {
      const r = rows[b.dataset.del];
      if (!(await confirmDialog({ title: `Delete ${cfg.singular.toLowerCase()}?`, message: `Delete "${cfg.label(r)}"? This cannot be undone.`, confirmLabel: 'Delete', danger: true }))) return;
      try { await api.del(`${cfg.base}/${r.id}`); toast(`${cfg.singular} deleted.`, 'success'); changed(); reload(); } catch (e) { errorToast(e); }
    }; });
  }
  async function openForm(row) {
    let fields;
    try { fields = await cfg.fields(row); } catch (e) { return errorToast(e); }
    formModal({
      title: row ? `Edit ${cfg.singular.toLowerCase()}` : `Add ${cfg.singular.toLowerCase()}`, fields, values: row || { is_active: true }, width: 560,
      submit: async (v, m) => {
        if (row) await api.put(`${cfg.base}/${row.id}`, v); else await api.post(cfg.base, v);
        m.close(); toast(`${cfg.singular} saved.`, 'success'); changed(); reload();
      },
    });
  }
  await reload();
}

export const activePill = (on) => html`<span class="pill ${on ? 'on' : 'off'}">${on ? 'Active' : 'Inactive'}</span>`;
