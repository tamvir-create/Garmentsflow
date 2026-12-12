// Application shell: login, sidebar navigation, hash router.
import { api } from './api.js';
import { icon } from './icons.js';
import { state, can, getMeta, invalidateMeta } from './state.js';
import { html, setHTML, $, $$, toast, errorToast, formModal, fmtDate, todayISO, esc } from './ui.js';
import { renderLogin } from './pages/login.js';

const ROUTES = {
  planning: { label: 'Planning Board', title: 'Production Planning Board', sub: 'Visual schedule, line capacity and daily achievement', icon: 'calendar', group: 'Planning', module: './pages/planning.js' },
  plans: { label: 'Production Plans', title: 'Production Plans', sub: 'Orders, styles, PO numbers and delivery dates', icon: 'list', group: 'Planning', module: './pages/plans.js' },
  entry: { label: 'Daily Production', title: 'Daily Production Entry', sub: 'Record actual output against the plan', icon: 'edit', group: 'Planning', module: './pages/entry.js' },
  lines: { label: 'Production Lines', title: 'Production Line Management', sub: 'Capacity, loading, assigned styles and orders', icon: 'factory', group: 'Planning', module: './pages/lines.js' },
  reports: { label: 'Reports', title: 'Production Reports', sub: 'Daily, weekly, monthly, line, style and planned vs actual', icon: 'chart', group: 'Insights', module: './pages/reports.js' },
  excel: { label: 'Excel Import / Export', title: 'Excel Import / Export', sub: 'Validate, preview and import workbooks; export data', icon: 'sheet', group: 'Insights', module: './pages/excel.js' },
  admin: { label: 'Admin Panel', title: 'Admin Panel', sub: 'Users, master data, database and system settings', icon: 'shield', group: 'Administration', module: './pages/admin.js', adminOnly: true },
};
const app = document.getElementById('app');
let renderToken = 0;

function parseHash() {
  const [path, query = ''] = location.hash.replace(/^#\/?/, '').split('?');
  const [name, sub] = path.split('/');
  return { name: ROUTES[name] ? name : 'planning', sub: sub || '', params: Object.fromEntries(new URLSearchParams(query)) };
}

function showLogin(notice = '') {
  state.user = null; state.meta = null;
  renderLogin(app, async (user) => { state.user = user; await startApp(); }, notice);
}

function initials(name) { return name.split(/\s+/).map((w) => w[0]).slice(0, 2).join('').toUpperCase(); }

function shell() {
  const groups = {};
  Object.entries(ROUTES).forEach(([key, r]) => { if (!r.adminOnly || can.admin()) (groups[r.group] ||= []).push([key, r]); });
  setHTML(app, html`
    <div class="shell">
      <aside class="sidebar">
        <div class="brand"><div class="brand-mark">GF</div><div><div class="brand-name">GARMENT FLOW</div><div class="brand-sub">Production Planning System</div></div></div>
        <nav class="nav">
          ${Object.entries(groups).map(([g, items]) => html`<div class="nav-group"><div class="nav-label">${g}</div>
            ${items.map(([key, r]) => html`<a href="#/${key}" data-route="${key}">${icon(r.icon, 18)}<span>${r.label}</span></a>`)}</div>`)}
        </nav>
        <div class="sidebar-foot">
          <div class="user-card"><div class="avatar">${initials(state.user.full_name)}</div><div><div class="user-name">${state.user.full_name}</div><div class="user-role">${state.user.role}</div></div></div>
          <div class="foot-actions">
            <button id="btn-pw" title="Change password">${icon('key', 15)}<span>Password</span></button>
            <button id="btn-logout" title="Sign out">${icon('logout', 15)}<span>Sign out</span></button>
          </div>
        </div>
      </aside>
      <div class="main">
        <header class="topbar">
          <div><h1 id="page-title"></h1><div class="sub" id="page-sub"></div></div>
          <div class="top-right">${can.write() ? '' : html`<span class="chip">${icon('lock', 13)} Read-only access</span>`}<span class="chip blue">${icon('calendar', 13)} ${fmtDate(todayISO())}</span><span class="muted">${state.company}</span></div>
        </header>
        <main class="content" id="view"></main>
      </div>
    </div>`);
  $('#btn-logout').onclick = async () => { try { await api.post('/auth/logout'); } catch { /* already signed out */ } showLogin(); };
  $('#btn-pw').onclick = openPasswordModal;
}

export function openPasswordModal() {
  const fields = [
    { name: 'current_password', label: 'Current password', type: 'password', required: true, full: true },
    { name: 'new_password', label: 'New password', type: 'password', required: true, hint: 'At least 8 characters, with letters and numbers.' },
    { name: 'confirm', label: 'Repeat new password', type: 'password', required: true },
  ];
  formModal({
    title: 'Change password', fields, width: 520, submitLabel: 'Change password',
    submit: async (v, m) => {
      if (v.new_password !== v.confirm) { const e = new Error('The two new passwords do not match.'); e.details = [{ field: 'confirm', message: e.message }]; throw e; }
      await api.post('/auth/change-password', { current_password: v.current_password, new_password: v.new_password });
      m.close(); state.user.must_change_password = false; $('#pw-banner')?.remove(); toast('Password changed.', 'success');
    },
  });
}

async function route() {
  if (!state.user) return;
  const { name, sub, params } = parseHash();
  const r = ROUTES[name];
  if (r.adminOnly && !can.admin()) { location.hash = '#/planning'; return; }
  const token = ++renderToken;
  $$('.nav a').forEach((a) => a.classList.toggle('active', a.dataset.route === name));
  $('#page-title').textContent = r.title;
  $('#page-sub').textContent = r.sub;
  const view = $('#view');
  setHTML(view, html`<div class="loading"><span class="spinner"></span> Loading…</div>`);
  try {
    const mod = await import(r.module);
    if (token !== renderToken) return;
    view.innerHTML = '';
    if (state.user.must_change_password) {
      const b = document.createElement('div');
      b.className = 'banner'; b.id = 'pw-banner';
      b.innerHTML = `${icon('alert', 18).__raw}<span>You are using a temporary or default password. Please change it now to protect your data.</span><button class="btn sm primary" id="pw-banner-btn">Change password</button>`;
      view.appendChild(b);
      $('#pw-banner-btn').onclick = openPasswordModal;
    }
    const holder = document.createElement('div');
    view.appendChild(holder);
    await mod.render(holder, { sub, params });
  } catch (err) {
    if (token !== renderToken) return;
    setHTML(view, html`<div class="card"><div class="empty">${icon('alert', 28)}<strong>This page could not be loaded</strong><span>${err.message}</span><button class="btn" id="retry">Try again</button></div></div>`);
    $('#retry').onclick = route;
  }
}

async function startApp() {
  try { const m = await getMeta(true); state.company = m.company_name; } catch (e) { errorToast(e); }
  shell();
  if (!location.hash) location.hash = '#/planning';
  route();
}

window.addEventListener('hashchange', route);
window.addEventListener('gf:unauthorized', () => { if (state.user) showLogin('Your session has ended. Please sign in again.'); });
window.addEventListener('gf:master-changed', invalidateMeta);

(async () => {
  try { const me = await api.get('/auth/me'); state.user = me.user; state.company = me.company_name; await startApp(); }
  catch (err) { if (err.status === 401 || err.status === 0) showLogin(err.status === 0 ? err.message : ''); else showLogin(err.message); }
})();
