// Create / edit a production plan (used by the board, the plans list and quick actions).
import { api } from '../api.js';
import { getMeta } from '../state.js';
import { formModal, esc, $, toast, todayISO, num } from '../ui.js';

export async function openPlanForm({ plan = null, defaults = {}, onSaved } = {}) {
  const meta = await getMeta(true);
  const values = plan ? { ...plan } : { start_date: todayISO(), ...defaults };
  const buyerOptions = [{ value: '', label: 'Select buyer…' }, ...meta.buyers.map((b) => ({ value: b.id, label: b.name }))];
  if (plan && !meta.buyers.some((b) => b.id === plan.buyer_id)) buyerOptions.push({ value: plan.buyer_id, label: plan.buyer_name });
  const styleOptions = (buyerId) => {
    const list = meta.styles.filter((s) => String(s.buyer_id) === String(buyerId));
    if (plan && String(plan.buyer_id) === String(buyerId) && !list.some((s) => s.id === plan.style_id)) list.push({ id: plan.style_id, style_no: plan.style_no, description: plan.style_desc });
    return [{ value: '', label: buyerId ? 'Select style…' : 'Select a buyer first' }, ...list.map((s) => ({ value: s.id, label: `${s.style_no}${s.description ? ' – ' + s.description : ''}` }))];
  };
  const lineOptions = [{ value: '', label: 'Select line…' }, ...meta.lines.filter((l) => l.is_active || (plan && l.id === plan.line_id)).map((l) => ({ value: l.id, label: `${l.code} – ${l.name} (${num(l.daily_capacity)}/day)` }))];
  const fields = [
    { name: 'buyer_id', label: 'Buyer Name', type: 'select', required: true, options: buyerOptions },
    { name: 'style_id', label: 'Style Number', type: 'select', required: true, options: styleOptions(values.buyer_id) },
    { name: 'po_number', label: 'PO Number', required: true, placeholder: 'e.g. PO-24180' },
    { name: 'order_qty', label: 'Order Quantity', type: 'number', min: 1, required: true },
    { name: 'delivery_date', label: 'Delivery Date', type: 'date', required: true },
    { name: 'line_id', label: 'Production Line', type: 'select', required: true, options: lineOptions },
    { name: 'daily_target', label: 'Daily Production Target', type: 'number', min: 1, required: true },
    { name: 'start_date', label: 'Planned Start Date', type: 'date', required: true },
    { name: 'end_date', label: 'Planned End Date', type: 'date', required: true },
    { name: 'notes', label: 'Notes', type: 'textarea', full: true },
  ];
  formModal({
    title: plan ? `Edit plan ${plan.po_number}` : 'Create New Production Plan', fields, values, width: 720,
    submitLabel: plan ? 'Save changes' : 'Create plan',
    submit: async (v, m) => {
      const res = plan ? await api.put(`/plans/${plan.id}`, v) : await api.post('/plans', v);
      m.close();
      toast(plan ? `Plan ${res.plan.po_number} updated.` : `Plan ${res.plan.po_number} created.`, 'success');
      (res.warnings || []).forEach((w) => toast(w, 'warning', 9000));
      onSaved?.(res.plan);
    },
    onMount: (m) => {
      const form = $('form', m.el);
      const lineHint = () => {
        const l = meta.lines.find((x) => String(x.id) === form.line_id.value);
        let hint = $('.field[data-name=line_id] .hint', m.el);
        if (!hint) { hint = document.createElement('div'); hint.className = 'hint'; $('.field[data-name=line_id] .field-error', m.el).before(hint); }
        hint.textContent = l ? `Line capacity: ${num(l.daily_capacity)} pcs per day` : '';
      };
      form.buyer_id.addEventListener('change', () => {
        form.style_id.innerHTML = styleOptions(form.buyer_id.value).map((o) => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join('');
      });
      form.line_id.addEventListener('change', lineHint);
      lineHint();
    },
  });
}
