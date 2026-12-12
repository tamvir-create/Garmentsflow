// Small UI toolkit: safe HTML templates, formatting, toasts, modals and form helpers.
import { icon } from './icons.js';

// ---------- safe HTML: values interpolated into html`` are escaped unless wrapped with raw()
export const raw = (s) => ({ __raw: String(s) });
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
function part(v) {
  if (v === null || v === undefined || v === false) return '';
  if (Array.isArray(v)) return v.map(part).join('');
  if (typeof v === 'object' && '__raw' in v) return v.__raw;
  return esc(v);
}
export function html(strings, ...vals) {
  let out = '';
  strings.forEach((s, i) => { out += s + (i < vals.length ? part(vals[i]) : ''); });
  return { __raw: out };
}
export const setHTML = (el, r) => { el.innerHTML = r.__raw ?? String(r); return el; };
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

// ---------- formatting
export const num = (n) => (n === null || n === undefined || n === '' ? '–' : Number(n).toLocaleString('en-US'));
export const pct = (n, d = 1) => `${Number(n || 0).toFixed(d).replace(/\.0+$/, '')}%`;
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export const parseISO = (s) => { const [y, m, d] = String(s).slice(0, 10).split('-').map(Number); return new Date(Date.UTC(y, m - 1, d)); };
export const toISO = (d) => d.toISOString().slice(0, 10);
export const addDays = (iso, n) => { const d = parseISO(iso); d.setUTCDate(d.getUTCDate() + n); return toISO(d); };
export const diffDays = (a, b) => Math.round((parseISO(a) - parseISO(b)) / 86400000);
export const fmtDate = (s) => { if (!s) return '–'; const d = parseISO(s); return `${String(d.getUTCDate()).padStart(2, '0')} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`; };
export const fmtShort = (s) => { const d = parseISO(s); return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`; };
export const todayISO = () => { const d = new Date(); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };
export const monthName = (iso) => ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'][parseISO(iso).getUTCMonth()] + ' ' + parseISO(iso).getUTCFullYear();

export const STATUS_CLASS = { Planned: 'planned', Running: 'running', Completed: 'completed', Delayed: 'delayed' };
export const statusBadge = (s) => html`<span class="badge st-${STATUS_CLASS[s] || 'planned'}">${s}</span>`;
export const achClass = (p) => (p >= 100 ? 'good' : p >= 85 ? 'ok' : p >= 70 ? 'warn' : 'bad');
export const achPill = (p) => html`<span class="pill ach-${achClass(p)}">${pct(p)}</span>`;

// ---------- toasts
export function toast(message, type = 'info', ms = 4500) {
  const el = document.createElement('div');
  el.className = `toast ${type}`;
  el.innerHTML = `${icon(type === 'success' ? 'check' : type === 'error' ? 'alert' : type === 'warning' ? 'alert' : 'info', 18).__raw}<span>${esc(message)}</span>`;
  document.getElementById('toasts').appendChild(el);
  setTimeout(() => { el.classList.add('hide'); setTimeout(() => el.remove(), 300); }, ms);
}
export const errorToast = (err) => toast(err?.message || String(err), 'error', 7000);

// ---------- modal
export function openModal({ title, body, width = 560, actions = [], onMount, cls = '' }) {
  const root = document.getElementById('modal-root');
  const wrap = document.createElement('div');
  wrap.className = 'modal-backdrop';
  wrap.innerHTML = `<div class="modal ${cls}" role="dialog" aria-modal="true" style="max-width:${width}px">
      <div class="modal-head"><h3>${esc(title)}</h3><button class="icon-btn" data-close aria-label="Close">${icon('x', 18).__raw}</button></div>
      <div class="modal-body">${body?.__raw ?? ''}</div>
      ${actions.length ? `<div class="modal-foot">${actions.map((a, i) => `<button class="btn ${a.kind || ''}" data-action="${i}" ${a.id ? `id="${a.id}"` : ''}>${a.label}</button>`).join('')}</div>` : ''}
    </div>`;
  root.appendChild(wrap);
  const ctl = { el: wrap, close: () => { document.removeEventListener('keydown', onKey); wrap.remove(); } };
  const onKey = (e) => { if (e.key === 'Escape') ctl.close(); };
  document.addEventListener('keydown', onKey);
  wrap.querySelector('[data-close]').onclick = ctl.close;
  actions.forEach((a, i) => { const b = wrap.querySelector(`[data-action="${i}"]`); b.onclick = () => a.onClick?.(ctl, b); });
  onMount?.(ctl);
  const first = wrap.querySelector('input:not([readonly]):not([type=hidden]), select, textarea');
  first?.focus();
  return ctl;
}

export function confirmDialog({ title, message, confirmLabel = 'Confirm', danger = false }) {
  return new Promise((resolve) => {
    openModal({
      title, width: 440, body: html`<p class="confirm-text">${message}</p>`,
      actions: [
        { label: 'Cancel', onClick: (m) => { m.close(); resolve(false); } },
        { label: confirmLabel, kind: danger ? 'danger' : 'primary', onClick: (m) => { m.close(); resolve(true); } },
      ],
    });
  });
}

// ---------- forms
export function fieldHtml(f, value) {
  const v = value ?? f.default ?? '';
  const req = f.required ? '<span class="req">*</span>' : '';
  let input;
  if (f.type === 'select') {
    input = html`<select name="${f.name}" ${f.readonly ? 'disabled' : ''}>${(f.options || []).map((o) => html`<option value="${o.value}" ${String(o.value) === String(v) ? 'selected' : ''}>${o.label}</option>`)}</select>`;
  } else if (f.type === 'checkbox') {
    return html`<div class="field check" data-name="${f.name}"><label><input type="checkbox" name="${f.name}" ${v === true || v === 1 || v === 'true' ? 'checked' : ''}> <span>${f.label}</span></label><div class="field-error"></div></div>`;
  } else if (f.type === 'textarea') {
    input = html`<textarea name="${f.name}" rows="3" ${f.readonly ? 'readonly' : ''} placeholder="${f.placeholder || ''}">${v}</textarea>`;
  } else {
    input = html`<input type="${f.type || 'text'}" name="${f.name}" value="${v}" ${f.readonly ? 'readonly' : ''} ${f.min !== undefined ? raw(`min="${esc(f.min)}"`) : ''} placeholder="${f.placeholder || ''}" autocomplete="off">`;
  }
  return html`<div class="field ${f.full ? 'full' : ''}" data-name="${f.name}"><label>${f.label} ${raw(req)}</label>${input}${f.hint ? html`<div class="hint">${f.hint}</div>` : ''}<div class="field-error"></div></div>`;
}
export const formHtml = (fields, values = {}) => html`<form class="form-grid" novalidate><div class="form-errors" hidden></div>${fields.map((f) => fieldHtml(f, values[f.name]))}</form>`;

export function collectForm(form, fields) {
  const out = {};
  fields.forEach((f) => {
    const el = form.elements[f.name];
    if (!el) return;
    out[f.name] = f.type === 'checkbox' ? el.checked : el.value;
  });
  return out;
}
export function showErrors(root, err) {
  $$('.field.invalid', root).forEach((e) => { e.classList.remove('invalid'); $('.field-error', e).textContent = ''; });
  const box = $('.form-errors', root);
  if (box) { box.hidden = true; box.innerHTML = ''; }
  if (!err) return;
  const general = [];
  (err.details || []).forEach((d) => {
    const fld = d.field && $(`.field[data-name="${d.field}"]`, root);
    if (fld) { fld.classList.add('invalid'); $('.field-error', fld).textContent = d.message; }
    else if (d.message) general.push(d);
  });
  const conflictDays = (err.details || []).filter((d) => d.date);
  if (conflictDays.length || !(err.details || []).some((d) => d.field && $(`.field[data-name="${d.field}"]`, root))) {
    if (box) {
      box.hidden = false;
      box.innerHTML = `<strong>${esc(err.message)}</strong>` + (conflictDays.length
        ? `<ul>${conflictDays.slice(0, 6).map((d) => `<li>${esc(fmtDate(d.date))}: load ${num(d.load)} / capacity ${num(d.capacity)}</li>`).join('')}${conflictDays.length > 6 ? '<li>…</li>' : ''}</ul>` : '');
    }
  }
}

/** Opens a modal with a form; `submit(values)` should return a promise. Errors are shown inline. */
export function formModal({ title, fields, values = {}, submitLabel = 'Save', width = 620, submit, intro, onMount }) {
  const ctl = openModal({
    title, width, body: html`${intro ? html`<p class="modal-intro">${intro}</p>` : ''}${formHtml(fields, values)}`,
    actions: [
      { label: 'Cancel', onClick: (m) => m.close() },
      { label: submitLabel, kind: 'primary', id: 'modal-submit', onClick: (m, btn) => doSubmit(m, btn) },
    ],
    onMount: (m) => { $('form', m.el).addEventListener('submit', (e) => { e.preventDefault(); doSubmit(m, $('#modal-submit', m.el)); }); onMount?.(m); },
  });
  async function doSubmit(m, btn) {
    const form = $('form', m.el);
    showErrors(m.el, null);
    btn.disabled = true;
    try { await submit(collectForm(form, fields), m); }
    catch (err) { showErrors(m.el, err); if (!err.details?.length) toast(err.message, 'error', 6000); }
    finally { btn.disabled = false; }
  }
  return ctl;
}

export function emptyState(title, text = '') {
  return html`<div class="empty">${icon('info', 28)}<strong>${title}</strong><span>${text}</span></div>`;
}
export const loading = () => html`<div class="loading"><span class="spinner"></span> Loading…</div>`;
