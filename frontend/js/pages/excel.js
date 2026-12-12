// Excel import (upload -> validate -> preview -> confirm) and export.
import { api, download } from '../api.js';
import { icon } from '../icons.js';
import { can } from '../state.js';
import { html, raw, setHTML, $, $$, num, toast, errorToast, esc, emptyState, todayISO, addDays } from '../ui.js';
import { openExportModal } from './reports.js';

export async function render(root) {
  const writer = can.write();
  let file = null, preview = null, onlyProblems = true;
  setHTML(root, html`
    <div class="two-col" style="align-items:start">
      <section class="card"><div class="card-head"><h2>Import from Excel</h2></div><div class="card-body grid-gap">
        ${writer ? html`
        <div class="field"><label>What do you want to import?</label><select id="kind"><option value="plans">Production plans (orders)</option><option value="daily">Daily production records</option></select></div>
        <div class="row wrap"><button class="btn sm" id="t-plans">${icon('download', 14)} Plan template</button><button class="btn sm" id="t-daily">${icon('download', 14)} Daily production template</button></div>
        <div class="dropzone" id="drop" tabindex="0" role="button" aria-label="Choose an Excel file">${icon('upload', 28)}<b id="drop-name">Drop an .xlsx file here or click to browse</b><span>Maximum 5,000 rows · nothing is saved until you confirm the preview</span></div>
        <input type="file" id="file" accept=".xlsx" hidden>
        <button class="btn primary" id="preview" disabled>${icon('search', 16)} Validate &amp; preview</button>`
        : emptyState('Import is not available', 'Your role has read-only access.')}
      </div></section>
      <section class="card"><div class="card-head"><h2>Export to Excel</h2></div><div class="card-body grid-gap">
        <div class="row wrap"><button class="btn" id="e-plans">${icon('download', 16)} Export production plans</button></div>
        <div class="row wrap"><input type="date" id="d-from" value="${addDays(todayISO(), -6)}" style="width:150px" aria-label="From"><span class="muted">to</span><input type="date" id="d-to" value="${todayISO()}" style="width:150px" aria-label="To"><button class="btn" id="e-daily">${icon('download', 16)} Export daily records</button></div>
        <div class="row wrap"><button class="btn" id="e-report">${icon('chart', 16)} Export a report (daily / weekly / monthly / …)</button></div>
        <p class="muted" style="margin:0;font-size:12.5px">Exports are formatted .xlsx files with filters, frozen headers and totals.</p>
      </div></section>
    </div>
    <section class="card" id="result" style="margin-top:16px" hidden></section>`);

  $('#e-plans', root).onclick = () => download('/excel/export/plans').catch(errorToast);
  $('#e-daily', root).onclick = () => download('/excel/export/daily', { date_from: $('#d-from', root).value, date_to: $('#d-to', root).value }).catch(errorToast);
  $('#e-report', root).onclick = () => openExportModal();
  if (!writer) return;
  $('#t-plans', root).onclick = () => download('/excel/template/plans').catch(errorToast);
  $('#t-daily', root).onclick = () => download('/excel/template/daily').catch(errorToast);
  const input = $('#file', root), drop = $('#drop', root);
  const setFile = (f) => {
    file = f; preview = null; $('#result', root).hidden = true;
    $('#drop-name', root).textContent = f ? f.name : 'Drop an .xlsx file here or click to browse';
    $('#preview', root).disabled = !f;
  };
  drop.onclick = () => input.click();
  drop.onkeydown = (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); input.click(); } };
  input.onchange = () => setFile(input.files[0] || null);
  drop.ondragover = (e) => { e.preventDefault(); drop.classList.add('over'); };
  drop.ondragleave = () => drop.classList.remove('over');
  drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove('over'); if (e.dataTransfer.files[0]) setFile(e.dataTransfer.files[0]); };
  $('#kind', root).onchange = () => { preview = null; $('#result', root).hidden = true; };

  $('#preview', root).onclick = async (e) => {
    const btn = e.currentTarget; btn.disabled = true;
    const fd = new FormData(); fd.append('kind', $('#kind', root).value); fd.append('file', file);
    try { preview = await api.upload('/excel/import/preview', fd); onlyProblems = preview.summary.errors + preview.summary.duplicates > 0; drawPreview(); }
    catch (err) { errorToast(err); } finally { btn.disabled = false; }
  };

  function drawPreview() {
    const s = preview.summary, box = $('#result', root), kind = preview.kind;
    const rows = onlyProblems ? preview.rows.filter((r) => r.status !== 'valid') : preview.rows;
    const head = kind === 'plans' ? ['Buyer', 'Style', 'PO', 'Line', 'Qty', 'Target', 'Start', 'End'] : ['Date', 'Line', 'Style', 'PO', 'Planned', 'Actual'];
    const cells = (d) => (kind === 'plans' ? [d.buyer, d.style, d.po, d.line, d.order_qty, d.daily_target, d.start_date, d.end_date] : [d.date, d.line, d.style, d.po, d.planned_qty, d.actual_qty]);
    box.hidden = false;
    setHTML(box, html`<div class="card-head"><h2>Preview · ${preview.filename}</h2>
        <label class="row" style="font-size:13px"><input type="checkbox" id="only" ${onlyProblems ? 'checked' : ''}> Show only rows with problems</label></div>
      <div class="card-body"><div class="chips"><div class="stat-chip">Rows<b>${s.total}</b></div><div class="stat-chip" style="color:#11763a">Valid<b>${s.valid}</b></div>
        <div class="stat-chip" style="color:#b42318">Errors<b>${s.errors}</b></div><div class="stat-chip" style="color:#a35f00">Duplicates<b>${s.duplicates}</b></div></div>
        <p class="muted" style="margin:12px 0 0">Only valid rows are saved. Rows with errors and duplicates are skipped and listed below – fix them in Excel and import again.</p></div>
      <div class="table-wrap" style="max-height:420px;overflow:auto"><table class="data"><thead><tr><th>Excel row</th><th>Result</th>${head.map((h) => html`<th>${h}</th>`)}<th>Messages</th></tr></thead>
        <tbody>${rows.length ? rows.map((r) => html`<tr class="${r.status === 'error' ? 'err' : r.status === 'duplicate' ? 'dup' : ''}"><td>${r.row}</td><td><span class="pill ${r.status}">${r.status}</span></td>${cells(r.data).map((c) => html`<td>${c}</td>`)}
          <td>${r.messages.length ? html`<ul class="msg-list">${r.messages.map((m) => html`<li>${m}</li>`)}</ul>` : ''}</td></tr>`)
          : html`<tr><td colspan="${head.length + 3}" class="muted" style="text-align:center;padding:24px">No problems found – every row is valid.</td></tr>`}</tbody></table></div>
      <div class="card-body row" style="justify-content:flex-end"><button class="btn" id="cancel">Cancel</button><button class="btn success" id="commit" ${s.valid ? '' : 'disabled'}>${icon('check', 16)} Import ${s.valid} valid row(s)</button></div>`);
    $('#only', box).onchange = (e) => { onlyProblems = e.target.checked; drawPreview(); };
    $('#cancel', box).onclick = () => { preview = null; box.hidden = true; };
    $('#commit', box).onclick = async (e) => {
      e.currentTarget.disabled = true;
      try { const res = await api.post('/excel/import/commit', { token: preview.token }); drawDone(res); toast(`${res.imported} row(s) imported.`, 'success'); }
      catch (err) { errorToast(err); e.currentTarget.disabled = false; }
    };
  }
  function drawDone(res) {
    const box = $('#result', root);
    setHTML(box, html`<div class="card-head"><h2>Import finished</h2></div><div class="card-body">
      <div class="chips"><div class="stat-chip" style="color:#11763a">Imported<b>${res.imported}</b></div><div class="stat-chip" style="color:#b42318">Skipped (errors)<b>${res.skipped_errors}</b></div><div class="stat-chip" style="color:#a35f00">Skipped (duplicates)<b>${res.skipped_duplicates}</b></div></div>
      ${res.rows.length ? html`<h4 style="margin:16px 0 6px">Rows that were not imported</h4><ul class="msg-list">${res.rows.slice(0, 50).map((r) => html`<li>Row ${r.row}: ${r.messages.join('; ')}</li>`)}</ul>` : ''}</div>`);
    preview = null; setFile(null); input.value = '';
    $('#result', root).hidden = false;
  }
}
