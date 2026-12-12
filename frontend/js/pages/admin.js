// Admin Panel: dashboard, users, lines, buyers, styles, database, Excel, settings.
import { api, download } from '../api.js';
import { icon } from '../icons.js';
import { state, getMeta, invalidateMeta } from '../state.js';
import { html, raw, setHTML, $, num, fmtDate, toast, errorToast, confirmDialog, formModal, emptyState, loading } from '../ui.js';
import { crudTable, activePill } from './crud.js';

const SECTIONS = [
  ['dashboard', 'Admin Dashboard', 'grid'], ['users', 'User Management', 'users'], ['lines', 'Production Lines', 'factory'], ['buyers', 'Buyers', 'buyers'],
  ['styles', 'Styles', 'shirt'], ['database', 'Database Management', 'database'], ['excel', 'Excel Import / Export', 'sheet'], ['settings', 'System Settings', 'settings'],
];
const WEEKDAYS = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday'];

export async function render(root, { sub }) {
  const key = SECTIONS.some(([k]) => k === sub) ? sub : 'dashboard';
  setHTML(root, html`<div class="admin-layout"><nav class="card subnav"><div class="grp">System management</div>
    ${SECTIONS.map(([k, label, ic]) => html`<a href="#/admin/${k}" class="${k === key ? 'active' : ''}">${icon(ic, 17)} ${label}</a>`)}</nav><div id="section"></div></div>`);
  const host = $('#section', root);
  const card = () => { host.innerHTML = ''; const c = document.createElement('div'); c.className = 'card'; host.appendChild(c); return c; };
  try {
    if (key === 'dashboard') await dashboard(host);
    else if (key === 'users') await users(card());
    else if (key === 'lines') await crudTable(card(), {
      base: '/masters/lines', title: 'Production Line Management', singular: 'Line', canEdit: true, label: (r) => r.code,
      columns: [{ label: 'Code', render: (r) => html`<b>${r.code}</b>` }, { label: 'Name', render: (r) => r.name }, { label: 'Capacity / day', cls: 'num', render: (r) => num(r.daily_capacity) },
        { label: 'Orders', cls: 'num', render: (r) => r.plan_count }, { label: 'Order', cls: 'num', render: (r) => r.sort_order }, { label: 'Status', render: (r) => activePill(r.is_active) }],
      fields: () => [{ name: 'code', label: 'Line code', required: true }, { name: 'name', label: 'Line name', required: true }, { name: 'daily_capacity', label: 'Daily capacity (pcs)', type: 'number', min: 1, required: true },
        { name: 'sort_order', label: 'Display order', type: 'number', min: 0 }, { name: 'is_active', label: 'Line is active', type: 'checkbox' }] });
    else if (key === 'buyers') await crudTable(card(), {
      base: '/masters/buyers', title: 'Buyer Management', singular: 'Buyer', canEdit: true, label: (r) => r.name,
      columns: [{ label: 'Buyer', render: (r) => html`<b>${r.name}</b>` }, { label: 'Country', render: (r) => r.country || '' }, { label: 'Contact email', render: (r) => r.contact_email || '' },
        { label: 'Styles', cls: 'num', render: (r) => r.style_count }, { label: 'Status', render: (r) => activePill(r.is_active) }],
      fields: () => [{ name: 'name', label: 'Buyer name', required: true, full: true }, { name: 'country', label: 'Country' }, { name: 'contact_email', label: 'Contact email', type: 'email' }, { name: 'is_active', label: 'Buyer is active', type: 'checkbox' }] });
    else if (key === 'styles') await crudTable(card(), {
      base: '/masters/styles', title: 'Style Management', singular: 'Style', canEdit: true, label: (r) => r.style_no,
      columns: [{ label: 'Style no.', render: (r) => html`<b>${r.style_no}</b>` }, { label: 'Description', render: (r) => r.description || '' }, { label: 'Buyer', render: (r) => r.buyer_name },
        { label: 'Orders', cls: 'num', render: (r) => r.plan_count }, { label: 'Status', render: (r) => activePill(r.is_active) }],
      fields: async () => { const b = (await api.get('/masters/buyers')).rows.filter((x) => x.is_active);
        return [{ name: 'style_no', label: 'Style number', required: true }, { name: 'buyer_id', label: 'Buyer', type: 'select', required: true, options: [{ value: '', label: 'Select buyer…' }, ...b.map((x) => ({ value: x.id, label: x.name }))] },
          { name: 'description', label: 'Description', full: true }, { name: 'is_active', label: 'Style is active', type: 'checkbox' }]; } });
    else if (key === 'database') await database(host);
    else if (key === 'excel') { const m = await import('./excel.js'); await m.render(host); }
    else if (key === 'settings') await settings(host);
  } catch (e) { setHTML(host, html`<div class="card">${emptyState('This section could not be loaded', e.message)}</div>`); }
}

async function dashboard(host) {
  const [s, db] = await Promise.all([api.get('/admin/stats'), api.get('/admin/db')]);
  const stat = (cls, ic, label, v, note) => html`<div class="card kpi ${cls}"><div class="ico">${icon(ic, 22)}</div><div><div class="label">${label}</div><div class="value">${v}</div><div class="note">${note}</div></div></div>`;
  setHTML(host, html`
    <div class="stat-cards">${stat('blue', 'users', 'Total Users', s.total_users, `${s.active_users} active`)}${stat('purple', 'factory', 'Total Production Lines', s.total_lines, `${s.active_lines} active`)}
      ${stat('green', 'buyers', 'Total Buyers', s.total_buyers, 'registered buyers')}${stat('orange', 'shirt', 'Total Active Styles', s.active_styles, 'available for orders')}</div>
    <div class="two-col" style="margin-bottom:16px"><div class="card kpi blue"><div class="ico">${icon('list', 22)}</div><div><div class="label">Production plans</div><div class="value">${num(s.total_plans)}</div></div></div>
      <div class="card kpi green"><div class="ico">${icon('edit', 22)}</div><div><div class="label">Daily production records</div><div class="value">${num(s.daily_records)}</div></div></div></div>
    <div class="card"><div class="card-head"><h2>Recent activity</h2></div>${db.audit.length ? html`<div class="table-wrap"><table class="data"><thead><tr><th>When (UTC)</th><th>User</th><th>Action</th><th>Item</th><th>Detail</th></tr></thead>
      <tbody>${db.audit.map((a) => html`<tr><td class="nowrap">${String(a.created_at).replace('T', ' ').slice(0, 16)}</td><td>${a.username}</td><td>${a.action}</td><td>${a.entity || ''}</td><td>${a.detail || ''}</td></tr>`)}</tbody></table></div>` : emptyState('No activity yet')}</div>`);
}

async function users(host) {
  await crudTable(host, {
    base: '/admin/users', title: 'User Management', singular: 'User', canEdit: true, label: (r) => r.username,
    columns: [{ label: 'Username', render: (r) => html`<b>${r.username}</b>` }, { label: 'Full name', render: (r) => r.full_name }, { label: 'Email', render: (r) => r.email || '' },
      { label: 'Role', render: (r) => html`<span class="pill ${r.role === 'admin' ? 'ach-bad' : r.role === 'planner' ? 'ach-ok' : 'off'}">${r.role}</span>` },
      { label: 'Status', render: (r) => activePill(r.is_active) }, { label: 'Last login', render: (r) => (r.last_login ? String(r.last_login).slice(0, 16) : 'never') }],
    fields: (row) => {
      const roles = [{ value: 'admin', label: 'Administrator' }, { value: 'planner', label: 'Planner (can edit plans & production)' }, { value: 'viewer', label: 'Viewer (read-only)' }];
      return [...(row ? [] : [{ name: 'username', label: 'Username', required: true }]), { name: 'full_name', label: 'Full name', required: true }, { name: 'email', label: 'Email', type: 'email' },
        { name: 'role', label: 'Role', type: 'select', required: true, options: roles }, ...(row ? [] : [{ name: 'password', label: 'Initial password', type: 'password', required: true, hint: 'The user must change it at first login.' }]),
        { name: 'is_active', label: 'Account is active', type: 'checkbox' }];
    },
    rowActions: [{ icon: 'key', title: 'Reset password', onClick: (row) => formModal({
      title: `Reset password for ${row.username}`, width: 460, submitLabel: 'Reset password',
      fields: [{ name: 'password', label: 'New temporary password', type: 'password', required: true, full: true, hint: 'At least 8 characters with letters and numbers. The user must change it at the next login.' }],
      submit: async (v, m) => { await api.post(`/admin/users/${row.id}/reset-password`, v); m.close(); toast('Password reset.', 'success'); } }) }],
  });
}

async function database(host) {
  const draw = async () => {
    setHTML(host, loading());
    const db = await api.get('/admin/db');
    setHTML(host, html`
      <div class="card" style="margin-bottom:16px"><div class="card-head"><h2>Database connection</h2><span class="pill on">Connected</span></div><div class="card-body">
        <dl class="detail-grid" style="margin:0"><div><dt>Engine</dt><dd>${db.engine === 'postgres' ? 'PostgreSQL' : db.engine}</dd></div><div><dt>Database</dt><dd>${db.database}</dd></div><div><dt>Schema</dt><dd>${db.schema}</dd></div><div style="grid-column:1/-1"><dt>Server version</dt><dd style="font-weight:500">${db.version}</dd></div></dl>
        <div class="row wrap" style="margin-top:16px"><button class="btn" id="backup">${icon('download', 16)} Download backup (Excel)</button><button class="btn" id="seed">${icon('database', 16)} Load demo data</button><button class="btn" id="refresh">${icon('refresh', 16)} Refresh</button></div>
        <p class="muted" style="font-size:12.5px;margin:10px 0 0">The backup contains all Garment Flow tables (without password hashes). "Load demo data" only adds missing demo rows – it never deletes or overwrites anything.</p></div></div>
      <div class="two-col"><div class="card"><div class="card-head"><h2>Tables</h2></div><div class="table-wrap"><table class="data"><thead><tr><th>Table</th><th class="num">Rows</th></tr></thead><tbody>${db.tables.map((t) => html`<tr><td>${t.table}</td><td class="num">${num(t.rows)}</td></tr>`)}</tbody></table></div></div>
      <div class="card"><div class="card-head"><h2>Applied migrations</h2></div><div class="table-wrap"><table class="data"><thead><tr><th>Version</th><th>Description</th><th>Applied (UTC)</th></tr></thead><tbody>${db.migrations.map((m) => html`<tr><td>${m.version}</td><td>${m.description}</td><td>${String(m.applied_at).slice(0, 16)}</td></tr>`)}</tbody></table></div></div></div>`);
    $('#backup', host).onclick = () => download('/admin/db/backup').catch(errorToast);
    $('#refresh', host).onclick = () => draw().catch(errorToast);
    $('#seed', host).onclick = async () => {
      if (!(await confirmDialog({ title: 'Load demo data?', message: 'Missing demo buyers, styles, lines, users and orders will be added. Existing data is not changed.', confirmLabel: 'Load demo data' }))) return;
      try { const r = await api.post('/admin/db/seed'); toast(r.result.skipped ? 'Nothing added: ' + r.result.reason : 'Demo data added.', r.result.skipped ? 'info' : 'success'); invalidateMeta(); draw(); } catch (e) { errorToast(e); }
    };
  };
  await draw();
}

async function settings(host) {
  const { settings: s } = await api.get('/admin/settings');
  const off = new Set(s.weekly_off_days.split(',').filter(Boolean));
  setHTML(host, html`<div class="card" style="margin-bottom:16px"><div class="card-head"><h2>System settings</h2></div><div class="card-body">
    <form class="form-grid" id="set" novalidate><div class="form-errors" hidden></div>
      <div class="field full" data-name="company_name"><label>Company name</label><input type="text" name="company_name" value="${s.company_name}"><div class="field-error"></div></div>
      <div class="field full" data-name="weekly_off_days"><label>Weekly off days</label><div class="days-pick">${WEEKDAYS.map((d, i) => html`<label><input type="checkbox" name="off" value="${i}" ${off.has(String(i)) ? 'checked' : ''}> ${d}</label>`)}</div><div class="hint">Off days are greyed out on the Planning Board and carry no capacity.</div><div class="field-error"></div></div>
      <div class="field" data-name="alert_delivery_days"><label>Delivery alert window (days)</label><input type="number" name="alert_delivery_days" min="1" max="60" value="${s.alert_delivery_days}"><div class="field-error"></div></div>
      <div class="field" data-name="session_hours"><label>Session length (hours)</label><input type="number" name="session_hours" min="1" max="72" value="${s.session_hours}"><div class="field-error"></div></div>
      <div class="full row" style="justify-content:flex-end"><button class="btn primary" type="submit">Save settings</button></div></form></div></div>
    <div class="card" id="holidays"></div>`);
  const form = $('#set', host);
  form.addEventListener('submit', async (e) => {
    e.preventDefault();
    const { showErrors } = await import('../ui.js');
    showErrors(form, null);
    const body = { company_name: form.company_name.value, alert_delivery_days: form.alert_delivery_days.value, session_hours: form.session_hours.value,
      weekly_off_days: [...form.querySelectorAll('[name=off]:checked')].map((c) => c.value).join(',') };
    try { const r = await api.put('/admin/settings', body); state.company = r.settings.company_name; invalidateMeta(); toast('Settings saved. Reload the Planning Board to see the new calendar.', 'success'); }
    catch (err) { showErrors(form, err); if (!err.details?.length) errorToast(err); }
  });
  await crudTable($('#holidays', host), {
    base: '/masters/holidays', title: 'Holidays', singular: 'Holiday', canEdit: true, label: (r) => r.name,
    columns: [{ label: 'Date', render: (r) => fmtDate(r.holiday_date) }, { label: 'Holiday', render: (r) => r.name }],
    fields: () => [{ name: 'holiday_date', label: 'Date', type: 'date', required: true }, { name: 'name', label: 'Holiday name', required: true }] });
}
