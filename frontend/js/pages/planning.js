// Production Planning Board: KPI cards, filters, Gantt with drag-and-drop, bottom sections.
import { api, download } from '../api.js';
import { icon } from '../icons.js';
import { state, can, getMeta, navigate } from '../state.js';
import { achievementChart, donut } from '../charts.js';
import {
  html, raw, esc, setHTML, $, $$, num, pct, fmtDate, fmtShort, addDays, diffDays, parseISO, toISO, todayISO,
  toast, errorToast, openModal, confirmDialog, statusBadge, STATUS_CLASS, monthName,
} from '../ui.js';
import { openPlanForm } from './planform.js';
import { openExportModal } from './reports.js';

// View state survives navigation between pages.
const S = { view: 'week', anchor: null, filters: { buyer_id: '', style_id: '', po: '', line_id: '', date_from: '', date_to: '' } };
const LANE_H = 46, STRIP_H = 20;
let current = null;   // data of the last board load: {board, dw, winStart}

// ------------------------------------------------------------------ window helpers
function windowDates() {
  const f = S.filters;
  if (f.date_from && f.date_to) return [f.date_from, f.date_to];
  const a = S.anchor;
  if (S.view === 'day') return [a, addDays(a, 13)];
  if (S.view === 'week') { const d = parseISO(a); const mon = addDays(a, -((d.getUTCDay() + 6) % 7)); return [mon, addDays(mon, 27)]; }
  const d = parseISO(a);
  const first = toISO(new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1)));
  const last = toISO(new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)));
  return [first, last];
}
const dwFor = (n) => (n <= 16 ? 76 : n <= 30 ? 46 : n <= 45 ? 36 : n <= 70 ? 26 : 20);
const loadLevel = (p) => (p > 100 ? 'over' : p >= 90 ? 'hi' : p >= 60 ? 'ok' : 'lo');
const apiFilters = () => {
  const { date_from, date_to, ...rest } = S.filters;
  const [from, to] = windowDates();
  return { ...rest, date_from: from, date_to: to };
};

// ------------------------------------------------------------------ page
export async function render(root) {
  const meta = await getMeta();
  S.anchor ||= todayISO();
  const f = S.filters;
  const stylesFor = (buyer) => meta.styles.filter((s) => !buyer || String(s.buyer_id) === String(buyer));
  const opt = (list, val, label, current) => list.map((x) => html`<option value="${x[val]}" ${String(x[val]) === String(current) ? 'selected' : ''}>${typeof label === 'function' ? label(x) : x[label]}</option>`);
  setHTML(root, html`
    <div class="kpis" id="kpis"></div>
    <div class="card" style="margin-bottom:16px">
      <form class="filters" id="filters" novalidate>
        <div class="f"><label>Buyer</label><select name="buyer_id"><option value="">All buyers</option>${opt(meta.buyers, 'id', 'name', f.buyer_id)}</select></div>
        <div class="f"><label>Style</label><select name="style_id"><option value="">All styles</option>${opt(stylesFor(f.buyer_id), 'id', 'style_no', f.style_id)}</select></div>
        <div class="f"><label>PO Number</label><input type="text" name="po" value="${f.po}" placeholder="Search PO…"></div>
        <div class="f"><label>Production Line</label><select name="line_id"><option value="">All lines</option>${opt(meta.lines.filter((l) => l.is_active), 'id', (l) => `${l.code} – ${l.name}`, f.line_id)}</select></div>
        <div class="f"><label>From</label><input type="date" name="date_from" value="${f.date_from}"></div>
        <div class="f"><label>To</label><input type="date" name="date_to" value="${f.date_to}"></div>
        <div class="filter-btns"><button class="btn primary" type="submit">${icon('filter', 15)} Apply Filter</button><button class="btn" type="button" id="reset-filter">${icon('refresh', 15)} Reset Filter</button></div>
      </form>
    </div>
    <div class="card gantt-card">
      <div class="card-head">
        <h2>Production Schedule <span class="sub" id="range-label"></span></h2>
        <div class="row wrap">
          <div class="legend-row"><span><i class="sw planned"></i>Planned</span><span><i class="sw running"></i>Running</span><span><i class="sw completed"></i>Completed</span><span><i class="sw delayed"></i>Delayed</span><span><i class="sw holiday"></i>Holiday / off day</span></div>
          <div class="seg" id="views"><button data-v="day">Day</button><button data-v="week">Week</button><button data-v="month">Month</button></div>
          <div class="row" style="gap:4px"><button class="icon-btn" id="prev" title="Previous" aria-label="Previous">${icon('left', 18)}</button><button class="btn sm" id="today">Today</button><button class="icon-btn" id="next" title="Next" aria-label="Next">${icon('right', 18)}</button></div>
          ${can.write() ? html`<button class="btn primary sm" id="new-plan">${icon('plus', 15)} New Plan</button>` : ''}
        </div>
      </div>
      <div class="gantt-scroll" id="gscroll"></div>
      <div class="gantt-hint">${can.write() ? 'Drag an order block to another line or date to reschedule it. Double-click an empty cell to create an order there. ' : ''}Bottom strip of each line = daily load vs capacity.</div>
    </div>
    <div class="bottom" id="bottom"></div>`);

  const form = $('#filters', root);
  form.buyer_id.addEventListener('change', () => {
    form.style_id.innerHTML = '<option value="">All styles</option>' + stylesFor(form.buyer_id.value).map((s) => `<option value="${esc(s.id)}">${esc(s.style_no)}</option>`).join('');
  });
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const v = Object.fromEntries(new FormData(form).entries());
    if (v.date_from && !v.date_to) v.date_to = addDays(v.date_from, 27);
    if (v.date_to && !v.date_from) v.date_from = addDays(v.date_to, -27);
    if (v.date_from && v.date_to) {
      if (v.date_to < v.date_from) return toast('The "To" date cannot be before the "From" date.', 'warning');
      if (diffDays(v.date_to, v.date_from) > 99) return toast('The date range can cover at most 100 days.', 'warning');
      form.date_from.value = v.date_from; form.date_to.value = v.date_to;
    }
    S.filters = { buyer_id: v.buyer_id, style_id: v.style_id, po: v.po.trim(), line_id: v.line_id, date_from: v.date_from, date_to: v.date_to };
    load(root);
  });
  $('#reset-filter', root).onclick = () => {
    S.filters = { buyer_id: '', style_id: '', po: '', line_id: '', date_from: '', date_to: '' };
    S.anchor = todayISO();
    ['buyer_id', 'style_id', 'po', 'line_id', 'date_from', 'date_to'].forEach((n) => { form[n].value = ''; });
    load(root);
  };
  const setView = (v) => { S.view = v; S.filters.date_from = S.filters.date_to = ''; form.date_from.value = form.date_to.value = ''; load(root); };
  $$('#views button', root).forEach((b) => { b.onclick = () => setView(b.dataset.v); });
  const shift = (dir) => {
    S.filters.date_from = S.filters.date_to = ''; form.date_from.value = form.date_to.value = '';
    if (S.view === 'month') { const d = parseISO(S.anchor); S.anchor = toISO(new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + dir, 1))); }
    else S.anchor = addDays(S.anchor, dir * 7);
    load(root);
  };
  $('#prev', root).onclick = () => shift(-1);
  $('#next', root).onclick = () => shift(1);
  $('#today', root).onclick = () => { S.anchor = todayISO(); S.filters.date_from = S.filters.date_to = ''; form.date_from.value = form.date_to.value = ''; load(root); };
  $('#new-plan', root)?.addEventListener('click', () => openPlanForm({ onSaved: () => load(root) }));
  wireGantt(root);
  await load(root);
}

async function load(root) {
  const [from, to] = windowDates();
  $$('#views button', root).forEach((b) => b.classList.toggle('active', b.dataset.v === S.view && !(S.filters.date_from && S.filters.date_to)));
  $('#range-label', root).textContent = `${fmtDate(from)} – ${fmtDate(to)}`;
  const gs = $('#gscroll', root);
  setHTML(gs, html`<div class="loading"><span class="spinner"></span> Loading schedule…</div>`);
  const q = apiFilters();
  try {
    const [board, kpis, overview] = await Promise.all([api.get('/planning/board', q), api.get('/planning/kpis', q), api.get('/planning/overview', q)]);
    renderKpis(root, kpis);
    renderGantt(root, board);
    renderBottom(root, overview, q);
  } catch (err) {
    setHTML(gs, html`<div class="empty">${icon('alert', 28)}<strong>The schedule could not be loaded</strong><span>${err.message}</span></div>`);
    errorToast(err);
  }
}

// ------------------------------------------------------------------ KPI cards
function renderKpis(root, k) {
  const gapNote = k.gap > 0 ? 'behind plan' : k.gap < 0 ? 'ahead of plan' : 'on plan';
  const card = (cls, ic, label, value, note, extra = '') => html`<div class="card kpi ${cls}"><div class="ico">${icon(ic, 22)}</div><div style="flex:1;min-width:0"><div class="label">${label}</div><div class="value">${value}</div><div class="note">${note}</div>${raw(extra)}</div></div>`;
  setHTML($('#kpis', root), html`
    ${card('blue', 'box', 'Total Orders', num(k.total_orders), 'in the selected period')}
    ${card('purple', 'target', 'Daily Production Target', html`${num(k.daily_target)}<small>pcs</small>`, `running on ${fmtShort(k.reference_date)}`)}
    ${card('green', 'trend', 'Actual Production', html`${num(k.actual_qty)}<small>pcs</small>`, `of ${num(k.planned_qty)} planned (recorded days)`)}
    ${card(k.gap > 0 ? 'orange' : 'green', 'gap', 'Production Gap', html`${k.gap > 0 ? '' : k.gap < 0 ? '+' : ''}${num(Math.abs(k.gap))}<small>pcs</small>`, gapNote)}
    ${card(k.achievement_pct >= 95 ? 'green' : k.achievement_pct >= 80 ? 'blue' : 'red', 'percent', 'Achievement', pct(k.achievement_pct), 'actual ÷ planned', `<div class="mini"><i style="width:${Math.min(100, k.achievement_pct)}%"></i></div>`)}`);
}

// ------------------------------------------------------------------ Gantt
function layoutLanes(plans, winStart, n) {
  const items = plans.map((p) => ({ p, s: Math.max(0, diffDays(p.start_date, winStart)), e: Math.min(n - 1, diffDays(p.end_date, winStart)) }))
    .filter((x) => x.e >= 0 && x.s <= n - 1).sort((a, b) => a.s - b.s || a.e - b.e);
  const ends = [];
  items.forEach((it) => { let i = ends.findIndex((end) => end < it.s); if (i < 0) { i = ends.length; ends.push(-1); } ends[i] = it.e; it.lane = i; });
  return { items, lanes: Math.max(1, ends.length) };
}

function renderGantt(root, board) {
  const n = board.days.length, dw = dwFor(n), winStart = board.window.from, today = board.today;
  current = { board, dw, winStart, n };
  const canDrag = can.write();
  let months = '', dayCells = '';
  let groupKey = '', count = 0, label = '';
  const flush = () => { if (count) months += `<div class="g-month" style="width:${count * dw}px">${esc(label)}</div>`; };
  board.days.forEach((d) => {
    const key = d.date.slice(0, 7);
    if (key !== groupKey) { flush(); groupKey = key; count = 0; label = monthName(d.date); }
    count++;
    const dd = parseISO(d.date).getUTCDate();
    dayCells += `<div class="g-day ${d.is_off ? 'off' : ''} ${d.date === today ? 'today' : ''}" title="${esc(d.reason || '')}">${dw >= 36 ? d.weekday : d.weekday[0]}<b>${dd}</b></div>`;
  });
  flush();
  const width = n * dw;
  const offCols = board.days.map((d, i) => (d.is_off ? `<div class="off-col" style="left:${i * dw}px;width:${dw}px" title="${esc(d.reason)}"></div>` : '')).join('');
  const todayIdx = diffDays(today, winStart);
  const todayCol = todayIdx >= 0 && todayIdx < n ? `<div class="today-col" style="left:${todayIdx * dw}px;width:${dw}px"></div>` : '';
  let rows = '';
  board.lines.forEach((line) => {
    const { items, lanes } = layoutLanes(board.plans.filter((p) => p.line_id === line.id), winStart, n);
    const height = lanes * LANE_H + 8 + STRIP_H;
    const blocks = items.map(({ p, s, e, lane }) => {
      const w = (e - s + 1) * dw - 3;
      const clipL = p.start_date < winStart, clipR = p.end_date > board.window.to;
      const drag = canDrag && p.status !== 'Completed';
      const tip = `${p.po_number} · ${p.style_no}${p.style_desc ? ' (' + p.style_desc + ')' : ''}\nBuyer: ${p.buyer_name}\nLine ${p.line_code} · ${fmtDate(p.start_date)} → ${fmtDate(p.end_date)}\nDelivery: ${fmtDate(p.delivery_date)}\nPlanned qty ${num(p.order_qty)} · produced ${num(p.produced_qty)} (${pct(p.progress_pct)})\nStatus: ${p.status}`;
      return `<div class="blk st-${STATUS_CLASS[p.status]} ${clipL ? 'clip-l' : ''} ${clipR ? 'clip-r' : ''} ${drag ? '' : 'noedit'}" data-plan="${p.id}" ${drag ? 'draggable="true"' : ''}
        style="left:${s * dw + 1}px;width:${w}px;top:${4 + lane * LANE_H}px" title="${esc(tip)}">
        <div class="t1"><b>${esc(p.po_number)}</b><span>${w > 120 ? num(p.order_qty) + ' pcs' : num(p.order_qty)}</span></div>
        <div class="t2">${esc(p.style_no)}${w > 150 ? ' · ' + esc(p.buyer_name) : ''}</div>
        <div class="prog"><i style="width:${Math.min(100, p.progress_pct)}%"></i></div></div>`;
    }).join('');
    const strip = board.days.map((d) => {
      if (d.is_off) return '<div class="lcell zero"></div>';
      const info = line.loading[d.date] || { load: 0, pct: 0 };
      const text = info.load && dw >= 30 ? `${Math.round(info.pct)}%` : '';
      return `<div class="lcell ${info.load ? loadLevel(info.pct) : 'zero'}" title="${esc(fmtDate(d.date))}: load ${num(info.load)} of ${num(line.daily_capacity)} pcs (${info.pct}%)">${text}</div>`;
    }).join('');
    const avg = line.avg_load_pct;
    rows += `<div class="g-row" data-line="${line.id}">
      <div class="g-label"><div class="ln-code"><span>${esc(line.code)}</span><span class="cap">${num(line.daily_capacity)} / day</span></div>
        <div class="ln-name">${esc(line.name)}${line.is_active ? '' : ' · inactive'}</div>
        <div class="load lv-${loadLevel(avg)}"><span>Load ${Math.round(avg)}%</span><div class="bar"><i style="width:${Math.min(100, avg)}%"></i></div></div></div>
      <div class="g-track ${line.is_active ? '' : 'inactive'}" data-line="${line.id}" style="width:${width}px;height:${height}px">${offCols}${todayCol}${blocks}<div class="loadstrip">${strip}</div></div></div>`;
  });
  const gs = $('#gscroll', root);
  if (!board.lines.length) { setHTML(gs, html`<div class="empty">${icon('factory', 28)}<strong>No production lines match these filters</strong><span>Reset the filters or create a production line first.</span></div>`); return; }
  gs.innerHTML = `<div class="gantt" style="--dw:${dw}px"><div class="g-head"><div class="g-corner">Production line · capacity</div><div><div class="g-months">${months}</div><div class="g-days">${dayCells}</div></div></div>${rows}</div>`;
  if (!board.plans.length) gs.insertAdjacentHTML('beforeend', '<div class="gantt-hint">No orders are scheduled in this period for the selected filters.</div>');
}

// ------------------------------------------------------------------ Gantt interaction
function wireGantt(root) {
  const gs = $('#gscroll', root);
  let drag = null, ghost = null;
  const planById = (id) => current?.board.plans.find((p) => p.id === Number(id));
  const clearGhost = () => { ghost?.remove(); ghost = null; };

  gs.addEventListener('click', (e) => { const b = e.target.closest('.blk'); if (b) showPlan(root, planById(b.dataset.plan)); });
  gs.addEventListener('dblclick', (e) => {
    if (!can.write() || e.target.closest('.blk')) return;
    const track = e.target.closest('.g-track'); if (!track) return;
    const idx = Math.floor((e.clientX - track.getBoundingClientRect().left) / current.dw);
    const start = addDays(current.winStart, idx);
    openPlanForm({ defaults: { line_id: track.dataset.line, start_date: start, end_date: addDays(start, 13) }, onSaved: () => load(root) });
  });
  gs.addEventListener('dragstart', (e) => {
    const b = e.target.closest?.('.blk'); if (!b || !b.draggable) return;
    const plan = planById(b.dataset.plan), dw = current.dw;
    const realStartIdx = diffDays(plan.start_date, current.winStart);
    const visibleIdx = Math.max(0, realStartIdx);
    const grabInVisible = Math.floor((e.clientX - b.getBoundingClientRect().left) / dw);
    drag = { plan, grab: grabInVisible + (visibleIdx - realStartIdx), span: diffDays(plan.end_date, plan.start_date) + 1 };
    e.dataTransfer.effectAllowed = 'move';
    e.dataTransfer.setData('text/plain', String(plan.id));
    setTimeout(() => b.classList.add('dragging'), 0);
  });
  gs.addEventListener('dragover', (e) => {
    const track = e.target.closest?.('.g-track'); if (!drag || !track) return;
    e.preventDefault(); e.dataTransfer.dropEffect = 'move';
    const idx = Math.floor((e.clientX - track.getBoundingClientRect().left) / current.dw) - drag.grab;
    const line = current.board.lines.find((l) => String(l.id) === track.dataset.line);
    if (!ghost) { ghost = document.createElement('div'); }
    if (ghost.parentElement !== track) track.appendChild(ghost);
    ghost.className = `ghost ${line && !line.is_active ? 'bad' : ''}`;
    ghost.style.left = `${idx * current.dw + 1}px`; ghost.style.width = `${drag.span * current.dw - 3}px`; ghost.style.top = '4px';
  });
  gs.addEventListener('drop', async (e) => {
    const track = e.target.closest?.('.g-track'); if (!drag || !track) return;
    e.preventDefault();
    const idx = Math.floor((e.clientX - track.getBoundingClientRect().left) / current.dw) - drag.grab;
    const { plan } = drag;
    const newStart = addDays(current.winStart, idx), newLine = Number(track.dataset.line);
    clearGhost(); drag = null;
    if (newStart === plan.start_date && newLine === plan.line_id) return;
    try {
      const res = await api.post(`/plans/${plan.id}/move`, { line_id: newLine, start_date: newStart });
      toast(`${plan.po_number} moved to ${res.plan.line_code}, ${fmtShort(res.plan.start_date)} – ${fmtShort(res.plan.end_date)}.`, 'success');
      (res.warnings || []).forEach((w) => toast(w, 'warning', 9000));
    } catch (err) { showConflict(plan, err); }
    load(root);
  });
  gs.addEventListener('dragend', () => { clearGhost(); drag = null; $$('.blk.dragging', gs).forEach((b) => b.classList.remove('dragging')); });
}

function showConflict(plan, err) {
  const days = (err.details || []).filter((d) => d.date);
  openModal({
    title: 'This schedule change is not allowed', width: 520,
    body: html`<div class="form-errors"><strong>${err.message}</strong>${days.length ? html`<ul>${days.slice(0, 8).map((d) => html`<li>${fmtDate(d.date)}: load ${num(d.load)} / capacity ${num(d.capacity)} pcs</li>`)}</ul>` : ''}</div>
      <p class="muted" style="margin:14px 0 0">${plan.po_number} stays where it was. Choose another line or dates with free capacity.</p>`,
    actions: [{ label: 'OK', kind: 'primary', onClick: (m) => m.close() }],
  });
}

function showPlan(root, plan) {
  if (!plan) return;
  const writer = can.write();
  const dl = (k, v) => html`<div><dt>${k}</dt><dd>${v}</dd></div>`;
  const actions = [{ label: 'Close', onClick: (m) => m.close() }];
  if (writer) {
    actions.unshift(
      { label: 'Delete', kind: 'danger', onClick: async (m) => {
        if (!(await confirmDialog({ title: 'Delete plan?', message: `Delete ${plan.po_number}? This cannot be undone.`, confirmLabel: 'Delete', danger: true }))) return;
        try { await api.del(`/plans/${plan.id}`); m.close(); toast('Plan deleted.', 'success'); load(root); } catch (e) { errorToast(e); }
      } },
      { label: 'Enter production', onClick: (m) => { m.close(); navigate(`#/entry?plan=${plan.id}`); } },
      { label: 'Edit plan', kind: 'primary', onClick: (m) => { m.close(); openPlanForm({ plan, onSaved: () => load(root) }); } },
    );
  }
  openModal({
    title: `${plan.po_number} · ${plan.style_no}`, width: 640, actions,
    body: html`<div class="row" style="margin-bottom:14px">${statusBadge(plan.status)}<span class="muted">${plan.style_desc || ''}</span></div>
      <dl class="detail-grid" style="margin:0">
        ${dl('Buyer', plan.buyer_name)}${dl('Production line', `${plan.line_code} – ${plan.line_name}`)}
        ${dl('Planned period', `${fmtDate(plan.start_date)} → ${fmtDate(plan.end_date)}`)}${dl('Delivery date', fmtDate(plan.delivery_date))}
        ${dl('Order quantity', num(plan.order_qty) + ' pcs')}${dl('Daily target', num(plan.daily_target) + ' pcs/day')}
        ${dl('Produced so far', num(plan.produced_qty) + ' pcs')}${dl('Remaining', num(plan.remaining_qty) + ' pcs')}
      </dl>
      <div class="progress" style="margin-top:16px"><div class="bar lv-ok"><i style="width:${Math.min(100, plan.progress_pct)}%"></i></div><span>${pct(plan.progress_pct)}</span></div>
      ${plan.notes ? html`<p class="muted" style="margin-top:14px">${plan.notes}</p>` : ''}`,
  });
}

// ------------------------------------------------------------------ bottom sections
function renderBottom(root, o, q) {
  const sc = o.status_counts, colors = { Planned: '#3b82f6', Running: '#22a55b', Completed: '#a3d935', Delayed: '#e5484d' };
  const total = Object.values(sc).reduce((a, b) => a + b, 0);
  const segs = Object.keys(colors).map((k) => ({ label: k, value: sc[k], color: colors[k] }));
  const sev = { high: 'alert', medium: 'alert', low: 'info', info: 'calendar' };
  const writer = can.write();
  setHTML($('#bottom', root), html`
    <section class="card"><div class="card-head"><h2>Production Overview</h2></div><div class="card-body">
      <div class="overview">${raw(donut(segs, total, 'orders'))}
        <div class="stat-list">${segs.map((s) => html`<div><i class="sw" style="background:${s.color}"></i>${s.label}<b>${s.value}</b></div>`)}</div></div>
      <div class="totals"><div><span>Order qty</span><b>${num(o.order_total)}</b></div><div><span>Produced</span><b>${num(o.produced_total)}</b></div><div><span>Remaining</span><b>${num(o.remaining_total)}</b></div></div>
    </div></section>
    <section class="card wide"><div class="card-head"><h2>Production Achievement <span class="sub">planned vs actual, last 14 days</span></h2></div><div class="card-body">${raw(achievementChart(o.series))}</div></section>
    <section class="card"><div class="card-head"><h2>Remaining Quantity</h2></div><div class="card-body">
      ${o.remaining.length ? o.remaining.map((r) => html`<div class="rem-item"><div class="top"><b>${r.po_number}</b><span>${num(r.remaining_qty)} pcs left</span></div>
        <div class="sub">${r.style_no} · ${r.line_code} · ${r.status}</div><div class="progress"><div class="bar lv-ok"><i style="width:${Math.min(100, r.progress_pct)}%"></i></div><span>${pct(r.progress_pct, 0)}</span></div></div>`)
        : html`<div class="empty"><strong>Nothing remaining</strong><span>All orders in this view are completed.</span></div>`}
    </div></section>
    <section class="card"><div class="card-head"><h2>Upcoming Alerts</h2><span class="chip">${o.alerts.length}</span></div><div class="card-body"><div class="alerts-scroll">
      ${o.alerts.length ? o.alerts.map((a) => html`<div class="alert ${a.severity}">${icon(sev[a.severity], 16)}<span>${a.message}</span></div>`)
        : html`<div class="empty">${icon('check', 28)}<strong>No alerts</strong><span>Every order is on track.</span></div>`}
    </div></div></section>
    <section class="card"><div class="card-head"><h2>Quick Actions</h2></div><div class="card-body"><div class="quick">
      ${writer ? html`<button class="btn q1" id="qa-new">${icon('plus', 17)} Create New Production Plan</button>` : ''}
      ${writer ? html`<button class="btn" id="qa-import">${icon('upload', 17)} Import Excel</button>` : ''}
      <button class="btn" id="qa-export">${icon('download', 17)} Export Report</button>
      ${can.admin() ? html`<button class="btn" id="qa-admin">${icon('shield', 17)} Open Admin Panel</button>` : ''}
    </div></div></section>`);
  $('#qa-new', root)?.addEventListener('click', () => openPlanForm({ onSaved: () => load(root) }));
  $('#qa-import', root)?.addEventListener('click', () => navigate('#/excel'));
  $('#qa-export', root)?.addEventListener('click', () => openExportModal({ date_from: q.date_from, date_to: q.date_to }));
  $('#qa-admin', root)?.addEventListener('click', () => navigate('#/admin'));
}
