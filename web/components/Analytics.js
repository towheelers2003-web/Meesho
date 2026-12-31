'use client';

import { useCallback, useEffect, useState } from 'react';
import { supabase } from '../lib/supabase';
import { CATEGORIES, categoryLabel } from '../lib/categories';
import { analyticsOverview, addExpense, deleteExpense, downloadAnalyticsExcel, wakeApi } from '../lib/api';

const rupee = (n) => (n === null || n === undefined ? '—' : '₹' + Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 }));
const pct = (n) => (n === null || n === undefined ? '—' : n + '%');
const EXP = ['packaging', 'shipping', 'advertising', 'tools', 'salary', 'rent', 'other'];

function Stat({ label, value, sub }) {
  return (
    <div className='card' style={{ flex: '1 1 140px', margin: 4, padding: 10 }}>
      <div className='muted' style={{ fontSize: 12 }}>{label}</div>
      <div style={{ fontSize: 20, fontWeight: 700 }}>{value}</div>
      {sub && <div className='muted' style={{ fontSize: 11 }}>{sub}</div>}
    </div>
  );
}

function Bars({ rows, valueKey, label }) {
  const max = Math.max(1, ...rows.map((r) => Number(r[valueKey]) || 0));
  return (
    <div>
      <div className='muted' style={{ fontSize: 12, marginBottom: 4 }}>{label}</div>
      {rows.map((r) => (
        <div key={r.period} style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 3, fontSize: 12 }}>
          <span style={{ width: 78, flex: 'none' }}>{r.period}</span>
          <div style={{ background: '#7c3aed', height: 10, borderRadius: 3, width: ((Number(r[valueKey]) || 0) / max) * 100 + '%', minWidth: Number(r[valueKey]) ? 2 : 0 }} />
          <span>{r[valueKey]}</span>
        </div>
      ))}
    </div>
  );
}

export default function Analytics({ onBack }) {
  const [f, setF] = useState({ date_from: '', date_to: '', category: '', product_id: '', group: 'day' });
  const [ov, setOv] = useState(null);
  const [products, setProducts] = useState([]);
  const [exp, setExp] = useState([]);
  const [form, setForm] = useState({ date: '', category: 'packaging', amount: '', note: '' });
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    setError(''); setBusy('Loading…');
    try {
      setOv(await analyticsOverview(f));
      const e = await supabase.from('expenses').select('*').order('spent_on', { ascending: false }).limit(30);
      setExp(e.data || []);
    } catch (e) { setError(e.message + ' (Did you run the Phase 10 SQL?)'); }
    setBusy('');
  }, [f]);

  useEffect(() => { wakeApi(); }, []);
  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    supabase.from('products').select('id,title,label,category').order('created_at', { ascending: false })
      .then((r) => setProducts(r.data || []));
  }, []);

  const set = (k, v) => setF((x) => ({ ...x, [k]: v }));

  async function addExp() {
    setError(''); setMsg('');
    try {
      const d = form.date || new Date().toLocaleDateString('en-GB');
      await addExpense({ spent_on: d, category: form.category, amount: form.amount, note: form.note });
      setForm({ ...form, amount: '', note: '' }); setMsg('Expense saved.'); load();
    } catch (e) { setError(e.message); }
  }
  async function delExp(id) {
    if (!window.confirm('Remove this expense?')) return;
    try { await deleteExpense(id); load(); } catch (e) { setError(e.message); }
  }
  async function excel() {
    setError(''); setBusy('Preparing Excel…');
    try { await downloadAnalyticsExcel(f); } catch (e) { setError(e.message); }
    setBusy('');
  }
  function csv() {
    const esc = (v) => '"' + String(v === null || v === undefined ? '' : v).replace(/"/g, '""') + '"';
    const rows = [['product', 'sku', 'category', 'orders', 'units_sold', 'returned', 'return_rate_percent', 'rto', 'rto_rate_percent']]
      .concat(ov.products.map((p) => [p.name, p.sku, p.category, p.orders, p.units_sold, p.units_returned, p.return_rate_percent, p.units_rto, p.rto_rate_percent]));
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([rows.map((r) => r.map(esc).join(',')).join('\n')], { type: 'text/csv' }));
    a.download = 'product-performance.csv';
    a.click();
  }

  const pr = ov && ov.profit;
  const visibleProducts = products.filter((p) => !f.category || p.category === f.category);

  return (
    <div>
      <button className='btn secondary small' onClick={onBack}>← Back</button>
      <h2 style={{ marginTop: 12 }}>Sales and profit</h2>
      <div className='warnbox'>
        Sales come from orders you imported or typed. Money received comes from payment lines you imported or typed. <b>Gross sales are not
        profit.</b> Profit is shown only when every paid order has a purchase cost.
      </div>
      {error && <div className='error'>{error}</div>}
      {msg && <div className='okbox'>{msg}</div>}
      {busy && <p className='muted'>{busy}</p>}

      <div className='card'>
        <div className='chips'>
          {['day', 'week', 'month'].map((g) => (
            <button key={g} className={'chip' + (f.group === g ? ' active' : '')} onClick={() => set('group', g)}>
              {g === 'day' ? 'Daily' : g === 'week' ? 'Weekly' : 'Monthly'}
            </button>
          ))}
        </div>
        <div className='row'>
          <input type='date' value={f.date_from} onChange={(e) => set('date_from', e.target.value)} />
          <input type='date' value={f.date_to} onChange={(e) => set('date_to', e.target.value)} />
        </div>
        <div className='row'>
          <select value={f.category} onChange={(e) => setF((x) => ({ ...x, category: e.target.value, product_id: '' }))}>
            <option value=''>All categories</option>
            {CATEGORIES.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </select>
          <select value={f.product_id} onChange={(e) => set('product_id', e.target.value)}>
            <option value=''>All products</option>
            {visibleProducts.map((p) => <option key={p.id} value={p.id}>{p.title || p.label || p.id.slice(0, 8)}</option>)}
          </select>
        </div>
        <div className='row'>
          <button className='btn small' disabled={!ov} onClick={excel}>Download Excel</button>
          <button className='btn secondary small' disabled={!ov} onClick={csv}>Download CSV (products)</button>
        </div>
      </div>

      {ov && (
        <>
          {ov.sales.orders === 0 && <div className='emptybox'>No orders in this selection yet. Import or add orders in the Orders screen.</div>}
          <div style={{ display: 'flex', flexWrap: 'wrap', margin: -4 }}>
            <Stat label='Orders' value={ov.sales.orders} sub={ov.sales.sold_orders + ' shipped or delivered'} />
            <Stat label='Units sold' value={ov.sales.units_sold} sub={ov.sales.delivered_orders + ' delivered orders'} />
            <Stat label='Money received (net)' value={rupee(ov.revenue.net_received)} sub={ov.revenue.payment_lines + ' payment line(s)'} />
            <Stat label='Expenses' value={rupee(ov.expenses.total)} sub={ov.expenses.lines + ' entry(ies)'} />
          </div>

          <div className='card'>
            <h3>Profit</h3>
            {pr.complete ? (
              <>
                <div style={{ fontSize: 26, fontWeight: 700 }}>{rupee(pr.profit)}</div>
                <p className='muted'>
                  Net received {rupee(pr.net_received)} − cost of goods {rupee(pr.cost_of_goods)} − expenses {rupee(pr.expenses)}
                </p>
                {pr.warning && <div className='warnbox'>{pr.warning}</div>}
              </>
            ) : (
              <>
                <div className='warnbox'><b>Profit not calculated.</b> {pr.why_not}</div>
                {pr.partial_profit_before_expenses !== null && pr.partial_profit_before_expenses !== undefined && (
                  <p className='muted'>Only for the orders that do have a cost: {rupee(pr.partial_profit_before_expenses)} before expenses. This is not your total profit.</p>
                )}
                {pr.missing_cost_examples.map((m) => <div className='muted' key={m.order_ref}>{m.order_ref}: {m.why}</div>)}
              </>
            )}
          </div>

          <div className='card'>
            <h3>Money received</h3>
            <p>Sale amount {rupee(ov.revenue.gross)} · fees {rupee(ov.revenue.deductions)} · refunds {rupee(ov.revenue.refund)} · <b>net {rupee(ov.revenue.net_received)}</b></p>
            {(ov.revenue.lines_missing.gross > 0 || ov.revenue.lines_missing.deductions > 0 || ov.revenue.lines_missing.refund > 0) && (
              <div className='warnbox'>Some payment lines have no value for: sale {ov.revenue.lines_missing.gross}, fees {ov.revenue.lines_missing.deductions}, refunds {ov.revenue.lines_missing.refund}. Those totals can be lower than the truth.</div>
            )}
            <p className='muted'>Listed value of sold units: {rupee(ov.sales.listed_value_estimate)}. {ov.sales.listed_value_note}
              {ov.sales.sold_orders_without_listed_price > 0 && ' ' + ov.sales.sold_orders_without_listed_price + ' sold order(s) have no listed price and are not included.'}</p>
          </div>

          {ov.trend.length > 0 && (
            <div className='card'>
              <h3>Trend</h3>
              <Bars rows={ov.trend} valueKey='units_sold' label='Units sold' />
              <div style={{ height: 10 }} />
              <Bars rows={ov.trend} valueKey='net_received' label='Money received (₹, by payment date)' />
            </div>
          )}

          <div className='card'>
            <h3>By category</h3>
            {ov.categories.length === 0 && <p className='muted'>Nothing yet.</p>}
            {ov.categories.map((c) => (
              <div className='muted' key={c.category}>
                {categoryLabel(c.category)}: {c.units_sold} sold · {c.units_returned} returned ({pct(c.return_rate_percent)}) · received {rupee(c.net_received)}
              </div>
            ))}
          </div>

          <div className='card'>
            <h3>Best selling</h3>
            {ov.best_selling.length === 0 && <p className='muted'>No sales yet.</p>}
            {ov.best_selling.map((p, i) => <div className='muted' key={i}>{i + 1}. {p.name} — {p.units_sold} sold</div>)}
            <h3 style={{ marginTop: 12 }}>Slow moving</h3>
            <p className='muted'>{ov.slow_rule}</p>
            {ov.slow_moving.length === 0 && <p className='muted'>None right now.</p>}
            {ov.slow_moving.slice(0, 15).map((p) => (
              <div className='muted' key={p.product_id}>{p.name}: {p.units_in_stock} in stock · {p.last_sale ? p.days_since_last_sale + ' days since last sale' : 'never sold in the app'}</div>
            ))}
          </div>

          <div className='card'>
            <h3>Returns and RTO</h3>
            <p>Returned {ov.returns.units_returned} unit(s) ({pct(ov.returns.return_rate_percent)}) · RTO {ov.returns.units_rto} unit(s) ({pct(ov.returns.rto_rate_percent)})</p>
            {Object.keys(ov.returns.by_reason).map((k) => <div className='muted' key={k}>{k}: {ov.returns.by_reason[k]}</div>)}
            <p className='muted'>Rates are against shipped or delivered units.</p>
          </div>

          <div className='card'>
            <h3>Stock value</h3>
            <p>{rupee(ov.inventory_value.value_at_cost)} at your purchase cost</p>
            {ov.inventory_value.units_without_cost > 0 && <div className='warnbox'>{ov.inventory_value.units_without_cost} unit(s) have no purchase cost and are not valued.</div>}
            <p className='muted'>{ov.inventory_value.note}</p>
          </div>
        </>
      )}

      <div className='card'>
        <h3>Expenses</h3>
        <p className='muted'>Packaging, ads, rent etc. for the whole business. Not split by product.</p>
        <div className='row'>
          <input type='date' value={form.date} onChange={(e) => setForm({ ...form, date: e.target.value })} />
          <select value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })}>
            {EXP.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </div>
        <div className='row'>
          <input placeholder='Amount ₹' inputMode='decimal' value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} />
          <input placeholder='Note (optional)' value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} />
        </div>
        <button className='btn' disabled={!form.amount} onClick={addExp}>Save expense</button>
        {exp.map((e) => (
          <div className='muted' key={e.id} style={{ marginTop: 6 }}>
            {e.spent_on} · {e.category} · {rupee(e.amount)} {e.note ? '· ' + e.note : ''}{' '}
            <button className='btn secondary small' onClick={() => delExp(e.id)}>Remove</button>
          </div>
        ))}
      </div>
    </div>
  );
}
