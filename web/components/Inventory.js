'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { supabase } from '../lib/supabase';
import { CATEGORIES, categoryLabel } from '../lib/categories';
import MeeshoInventory from './MeeshoInventory';
import { moveStock, setLowStock, bulkStock, stockReport, wakeApi } from '../lib/api';

const ACTIONS = [
  { id: 'add', label: 'Add stock' },
  { id: 'remove', label: 'Remove stock' },
  { id: 'set_available', label: 'Set available to...' },
  { id: 'reserve', label: 'Reserve (hold for an order)' },
  { id: 'release', label: 'Release reserved' },
  { id: 'damage', label: 'Mark damaged' },
  { id: 'restore_damaged', label: 'Damaged is fine after checking' },
  { id: 'write_off_damaged', label: 'Throw away damaged' },
];
const KIND = {
  opening: 'Opening stock', add: 'Added', remove: 'Removed', adjust: 'Set', reserve: 'Reserved', release: 'Released',
  ship: 'Shipped', damage: 'Marked damaged', restore_damaged: 'Damaged → available', write_off_damaged: 'Damaged thrown away',
  return_restock: 'Return put back',
};

function fmtDate(s) {
  try { return new Date(s).toLocaleString('en-IN'); } catch (e) { return s; }
}

function download(name, rows) {
  const esc = (v) => '"' + String(v === null || v === undefined ? '' : v).replace(/"/g, '""') + '"';
  const text = rows.map((r) => r.map(esc).join(',')).join('\n');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([text], { type: 'text/csv' }));
  a.download = name;
  a.click();
}

export default function Inventory({ onBack }) {
  const [variants, setVariants] = useState([]);
  const [prods, setProds] = useState({});
  const [cat, setCat] = useState('all');
  const [q, setQ] = useState('');
  const [open, setOpen] = useState('');
  const [form, setForm] = useState({ op: 'add', qty: '', reason: '' });
  const [thr, setThr] = useState('');
  const [moves, setMoves] = useState([]);
  const [report, setReport] = useState(null);
  const [group, setGroup] = useState('product');
  const [csv, setCsv] = useState('');
  const [bulk, setBulk] = useState(null);
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');
  const fileRef = useRef(null);

  const load = useCallback(async () => {
    const v = await supabase.from('product_variants').select('*').order('sku');
    const p = await supabase.from('products').select('id,title,label,category,sku');
    if (v.error || p.error) { setError((v.error || p.error).message + ' (Did you run the Phase 7 SQL?)'); return; }
    const m = {};
    (p.data || []).forEach((x) => { m[x.id] = x; });
    setProds(m); setVariants(v.data || []);
    try { setReport(await stockReport(group)); } catch (e) { /* report is optional here */ }
  }, [group]);

  useEffect(() => { wakeApi(); load(); }, [load]);

  const shown = variants.filter((v) => {
    const p = prods[v.product_id] || {};
    if (cat !== 'all' && p.category !== cat) return false;
    const hay = (v.sku + ' ' + (p.title || '') + ' ' + (p.label || '')).toLowerCase();
    return !q.trim() || hay.includes(q.trim().toLowerCase());
  });

  async function openVariant(v) {
    if (open === v.id) { setOpen(''); return; }
    setOpen(v.id); setMsg(''); setError('');
    setForm({ op: 'add', qty: '', reason: '' }); setThr(String(v.low_stock_at));
    const m = await supabase.from('stock_movements').select('*').eq('variant_id', v.id).order('created_at', { ascending: false }).limit(30);
    setMoves(m.data || []);
  }

  async function submit(v) {
    setError(''); setMsg('');
    const n = Number(form.qty);
    if (!Number.isInteger(n)) { setError('Type a whole number.'); return; }
    setBusy('Saving...');
    try {
      const r = await moveStock(v.id, form.op, n, form.reason);
      setMsg(r.unchanged ? 'Nothing changed.' : 'Done. Available ' + r.available + ', reserved ' + r.reserved + ', damaged ' + r.damaged + '.');
      await load();
      const m = await supabase.from('stock_movements').select('*').eq('variant_id', v.id).order('created_at', { ascending: false }).limit(30);
      setMoves(m.data || []);
      setForm({ ...form, qty: '' });
    } catch (e) { setError(e.message); }
    setBusy('');
  }

  async function saveThreshold(v) {
    setError(''); setMsg('');
    try { await setLowStock(v.id, Number(thr)); setMsg('Low-stock level saved.'); await load(); } catch (e) { setError(e.message); }
  }

  async function onFile(e) {
    const f = e.target.files && e.target.files[0];
    e.target.value = '';
    if (f) { setCsv(await f.text()); setBulk(null); }
  }

  async function runBulk(apply) {
    setError(''); setMsg(''); setBusy(apply ? 'Applying...' : 'Checking...');
    try {
      const r = await bulkStock(csv, apply);
      setBulk(r);
      if (r.applied) { setMsg('Applied. ' + r.changed + ' size(s) changed.'); await load(); }
    } catch (e) { setError(e.message); }
    setBusy('');
  }

  const t = report ? report.totals : null;

  return (
    <div>
      <button className='btn secondary small' onClick={onBack}>← Back</button>
      <h2 style={{ marginTop: 12 }}>Inventory</h2>
      <p className='muted'>
        Stock you enter here is the app's own count. It is never copied from Meesho, and nothing here changes your Meesho stock.
        Available = can be sold. Reserved = held for an order. Damaged = kept apart until you check it.
      </p>
      {error && <div className='error'>{error}</div>}
      {msg && <div className='okbox'>{msg}</div>}
      {busy && <p className='muted'>{busy}</p>}
      <input ref={fileRef} type='file' accept='.csv,text/csv,text/plain' style={{ display: 'none' }} onChange={onFile} />

      {report && (
        <div className='card'>
          <h2>Summary</h2>
          <p className='muted'>
            Available {t.available} · Reserved {t.reserved} · Damaged {t.damaged} · {t.sizes} size(s)
          </p>
          {report.out_of_stock.length > 0 && (
            <div className='error'>Out of stock: {report.out_of_stock.map((x) => x.sku).join(', ')}</div>
          )}
          {report.low_stock.length > 0 && (
            <div className='warnbox'>Low stock: {report.low_stock.map((x) => x.sku + ' (' + x.available + ')').join(', ')}</div>
          )}
          {report.out_of_stock.length === 0 && report.low_stock.length === 0 && <div className='okbox'>No low or empty sizes.</div>}
          <div className='chips'>
            <button className={'chip' + (group === 'product' ? ' active' : '')} onClick={() => setGroup('product')}>By product</button>
            <button className={'chip' + (group === 'category' ? ' active' : '')} onClick={() => setGroup('category')}>By category</button>
          </div>
          {report.rows.map((r) => (
            <div key={r.key} className='muted'>
              {group === 'category' ? categoryLabel(r.key) : r.name} · avail {r.available} · res {r.reserved} · dmg {r.damaged}
              {r.low ? ' · low ' + r.low : ''}{r.out ? ' · out ' + r.out : ''}
              {r.units_without_cost ? ' · no cost for ' + r.units_without_cost + ' unit(s)' : ' · value ₹' + r.value_at_cost}
            </div>
          ))}
          <p className='muted'>{report.note}</p>
          <button className='btn secondary small' onClick={() => download('stock-' + group + '.csv',
            [['name', 'sku', 'category', 'sizes', 'available', 'reserved', 'damaged', 'low', 'out', 'value_at_cost', 'units_without_cost']]
              .concat(report.rows.map((r) => [group === 'category' ? categoryLabel(r.key) : r.name, r.sku, r.category, r.sizes, r.available, r.reserved, r.damaged, r.low, r.out, r.value_at_cost, r.units_without_cost])))}>
            Download CSV
          </button>
        </div>
      )}

      <div className='card'>
        <h2>Update many sizes at once</h2>
        <p className='muted'>
          A CSV file or pasted text with the headings <b>sku, quantity</b> and optionally <b>mode</b> (set = make it this number,
          add = add this number, can be negative). You see a preview first. If any line has a problem, nothing is changed.
        </p>
        <textarea rows={4} placeholder={'sku,quantity,mode\nTOP-2026-0001-S,10,set'} value={csv}
          onChange={(e) => { setCsv(e.target.value); setBulk(null); }} />
        <div className='row'>
          <button className='btn secondary small' onClick={() => fileRef.current && fileRef.current.click()}>Choose CSV file</button>
          <button className='btn small' disabled={!!busy || !csv.trim()} onClick={() => runBulk(false)}>Preview</button>
        </div>
        {bulk && (
          <div>
            {bulk.errors.map((e, n) => <div className='error' key={n}>Line {e.line}: {e.text}</div>)}
            {bulk.preview.map((p) => <div className='muted' key={p.line}>{p.sku}: {p.old} → {p.new}{p.delta ? '' : ' (no change)'}</div>)}
            {bulk.errors.length === 0 && bulk.preview.length > 0 && !bulk.applied && (
              <button className='btn' disabled={!!busy} onClick={() => runBulk(true)}>Apply these changes</button>
            )}
          </div>
        )}
      </div>

      <div className='chips'>
        <button className={'chip' + (cat === 'all' ? ' active' : '')} onClick={() => setCat('all')}>All</button>
        {CATEGORIES.map((c) => (
          <button key={c.id} className={'chip' + (cat === c.id ? ' active' : '')} onClick={() => setCat(c.id)}>{c.label}</button>
        ))}
      </div>
      <input type='text' placeholder='Search name or SKU' value={q} onChange={(e) => setQ(e.target.value)} />
      {shown.length === 0 && <div className='emptybox'>No sizes found. Add sizes in a product's catalog first.</div>}

      {shown.map((v) => {
        const p = prods[v.product_id] || {};
        const flag = v.stock === 0 ? ' error' : (v.stock <= v.low_stock_at ? ' review' : '');
        return (
          <div className='card' key={v.id}>
            <div className='row' onClick={() => openVariant(v)}>
              <div className='grow'>
                <div className='title'>{p.title || p.label || 'Untitled'} · {v.size}</div>
                <div className='muted'>{v.sku}</div>
                <div className='muted'>Available {v.stock} · Reserved {v.reserved} · Damaged {v.damaged}</div>
              </div>
              <span className={'badge' + flag}>{v.stock === 0 ? 'Out of stock' : (flag ? 'Low' : 'OK')}</span>
            </div>
            {open === v.id && (
              <div>
                <div className='field'>
                  <select value={form.op} onChange={(e) => setForm({ ...form, op: e.target.value })}>
                    {ACTIONS.map((a) => <option key={a.id} value={a.id}>{a.label}</option>)}
                  </select>
                  <input type='number' inputMode='numeric' min='0' placeholder='How many?' value={form.qty}
                    onChange={(e) => setForm({ ...form, qty: e.target.value })} />
                  <input type='text' placeholder='Note (optional)' value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} />
                  <button className='btn' disabled={!!busy} onClick={() => submit(v)}>Save</button>
                </div>
                <div className='row'>
                  <input type='number' inputMode='numeric' min='0' value={thr} onChange={(e) => setThr(e.target.value)} />
                  <button className='btn secondary small' onClick={() => saveThreshold(v)}>Set low-stock level</button>
                </div>
                <h2>Stock history</h2>
                {moves.length === 0 && <p className='muted'>No history yet.</p>}
                {moves.map((m) => (
                  <div className='muted' key={m.id}>
                    {fmtDate(m.created_at)} · {KIND[m.kind] || m.kind}
                    {' '}({m.d_available ? 'avail ' + (m.d_available > 0 ? '+' : '') + m.d_available + ' ' : ''}
                    {m.d_reserved ? 'res ' + (m.d_reserved > 0 ? '+' : '') + m.d_reserved + ' ' : ''}
                    {m.d_damaged ? 'dmg ' + (m.d_damaged > 0 ? '+' : '') + m.d_damaged : ''})
                    {' '}→ {m.available_after}/{m.reserved_after}/{m.damaged_after}
                    {m.source !== 'seller' ? ' · ' + m.source + (m.ref ? ' ' + m.ref : '') : ''}
                    {m.reason ? ' · ' + m.reason : ''}
                  </div>
                ))}
              </div>
            )}
          </div>
        );
      })}
      <MeeshoInventory />
    </div>
  );
}
