'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { supabase } from '../lib/supabase';
import { CATEGORIES, categoryLabel } from '../lib/categories';
import { inspectOrders, importOrders, addManualOrder, orderAction, getOrderAlerts, wakeApi } from '../lib/api';

const BUCKET = 'catalog-files';
const STATUS = [
  { id: 'new', label: 'Pending' },
  { id: 'ready_to_ship', label: 'Ready to ship' },
  { id: 'shipped', label: 'Shipped' },
  { id: 'delivered', label: 'Delivered' },
  { id: 'cancelled', label: 'Cancelled' },
];
const label = (id) => (STATUS.find((s) => s.id === id) || { label: id }).label;
const BADGE = { new: ' review', ready_to_ship: ' review', shipped: '', delivered: '', cancelled: ' error' };

function fmtDate(s) {
  try { return new Date(s).toLocaleString('en-IN'); } catch (e) { return s; }
}

export default function Orders({ onBack }) {
  const [orders, setOrders] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [status, setStatus] = useState('all');
  const [cat, setCat] = useState('all');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [q, setQ] = useState('');
  const [picked, setPicked] = useState({});
  const [open, setOpen] = useState('');
  const [events, setEvents] = useState([]);
  const [track, setTrack] = useState({ id: '', courier: '' });
  const [imp, setImp] = useState(null);
  const [preview, setPreview] = useState(null);
  const [manual, setManual] = useState({ ref: '', sku: '', qty: '1', due: '' });
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');
  const fileRef = useRef(null);

  const load = useCallback(async () => {
    const o = await supabase.from('orders').select('*').order('dispatch_by', { ascending: true, nullsFirst: false }).limit(2000);
    if (o.error) { setError(o.error.message + ' (Did you run the Phase 8 SQL?)'); return; }
    setOrders(o.data || []);
    try { setAlerts((await getOrderAlerts()).alerts || []); } catch (e) { /* alerts are optional */ }
  }, []);

  useEffect(() => { wakeApi(); load(); }, [load]);

  const shown = orders.filter((o) => {
    if (status !== 'all' && o.status !== status) return false;
    if (cat !== 'all' && o.category !== cat) return false;
    if (from && (!o.order_date || o.order_date < from)) return false;
    if (to && (!o.order_date || o.order_date > to)) return false;
    return !q.trim() || (o.order_ref + ' ' + o.sku).toLowerCase().includes(q.trim().toLowerCase());
  });
  const ids = Object.keys(picked).filter((k) => picked[k]);
  const counts = {};
  orders.forEach((o) => { counts[o.status] = (counts[o.status] || 0) + 1; });

  async function onFile(e) {
    const f = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!f) return;
    setError(''); setMsg(''); setPreview(null);
    if (!/\.(csv|xlsx)$/i.test(f.name)) { setError('Please choose a .csv or .xlsx file.'); return; }
    setBusy('Reading the file...');
    try {
      const { data: u } = await supabase.auth.getUser();
      const path = u.user.id + '/orders/' + Date.now() + (/\.xlsx$/i.test(f.name) ? '.xlsx' : '.csv');
      const up = await supabase.storage.from(BUCKET).upload(path, f, { contentType: f.type || 'application/octet-stream' });
      if (up.error) throw new Error(up.error.message);
      const info = await inspectOrders(path, f.name);
      setImp({ path, name: f.name, info, mapping: info.mapping, dateOrder: info.date_order });
    } catch (err) { setError(err.message); }
    setBusy('');
  }

  async function runImport(dry) {
    setError(''); setMsg(''); setBusy(dry ? 'Checking...' : 'Importing...');
    try {
      const r = await importOrders(imp.path, imp.name, imp.mapping, imp.dateOrder, dry);
      setPreview(r);
      if (!dry) { setMsg('Imported: ' + r.new + ' new, ' + r.updated + ' updated, ' + r.skipped + ' skipped.'); setImp(null); await load(); }
    } catch (err) { setError(err.message); }
    setBusy('');
  }

  async function run(action, orderIds) {
    const text = { ship: 'Confirm: you have handed these orders to the courier? Stock will go down.', cancel: 'Cancel these orders? Reserved stock goes back.' }[action];
    if (text && !window.confirm(text)) return;
    setError(''); setMsg(''); setBusy('Saving...');
    try {
      const r = await orderAction(orderIds, action, action === 'ship' ? track.id : null, action === 'ship' ? track.courier : null);
      if (r.refused.length) setError(r.refused.map((x) => (x.order_ref || '') + ': ' + x.reason).join(' | '));
      if (r.changed.length) setMsg(r.changed.length + ' order(s) updated.');
      setPicked({}); await load();
    } catch (err) { setError(err.message); }
    setBusy('');
  }

  async function addManual() {
    setError(''); setMsg('');
    try {
      const r = await addManualOrder(manual.ref, manual.sku, Number(manual.qty), manual.due);
      setMsg('Order added.' + (r.sku_in_catalog ? '' : ' This SKU is not in your catalog, so stock will not move.'));
      setManual({ ref: '', sku: '', qty: '1', due: '' }); await load();
    } catch (err) { setError(err.message); }
  }

  async function openOrder(o) {
    if (open === o.id) { setOpen(''); return; }
    setOpen(o.id);
    const e = await supabase.from('order_events').select('*').eq('order_id', o.id).order('created_at', { ascending: false });
    setEvents(e.data || []);
  }

  function exportCsv() {
    const esc = (v) => '"' + String(v === null || v === undefined ? '' : v).replace(/"/g, '""') + '"';
    const head = ['order_id', 'sku', 'qty', 'status', 'meesho_status_from_file', 'order_date', 'dispatch_by', 'tracking_id', 'courier', 'category'];
    const rows = shown.map((o) => [o.order_ref, o.sku, o.qty, label(o.status), o.meesho_status, o.order_date, o.dispatch_by, o.tracking_id, o.courier, o.category]);
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([[head].concat(rows).map((r) => r.map(esc).join(',')).join('\n')], { type: 'text/csv' }));
    a.download = 'orders.csv';
    a.click();
  }

  return (
    <div>
      <button className='btn secondary small' onClick={onBack}>← Back</button>
      <h2 style={{ marginTop: 12 }}>Orders and dispatch</h2>
      <div className='warnbox'>
        Orders come from a file you download from your Meesho panel, or from orders you type in. The app cannot see your Meesho panel.
        Nothing is marked shipped or cancelled unless <b>you</b> confirm it here. Customer names, phones and addresses are never read.
      </div>
      {error && <div className='error'>{error}</div>}
      {msg && <div className='okbox'>{msg}</div>}
      {busy && <p className='muted'>{busy}</p>}
      <input ref={fileRef} type='file' accept='.csv,.xlsx' style={{ display: 'none' }} onChange={onFile} />

      {alerts.length > 0 && (
        <div className='card'>
          <h2>Alerts ({alerts.length})</h2>
          {alerts.slice(0, 30).map((a, n) => <div key={n} className={a.level === 'error' ? 'error' : 'warnbox'}>{a.text}</div>)}
        </div>
      )}

      <div className='card'>
        <h2>Add orders from a Meesho file</h2>
        <button className='btn' disabled={!!busy} onClick={() => fileRef.current && fileRef.current.click()}>Choose orders file (.csv or .xlsx)</button>
        {imp && (
          <div>
            <p className='muted'>{imp.name}: {imp.info.row_count} row(s). {imp.info.privacy}</p>
            {imp.info.fields.map((f) => (
              <div className='field' key={f.id}>
                <label>{f.label}{f.required ? ' *' : ''}</label>
                <select value={imp.mapping[f.id] || ''} onChange={(e) => setImp({ ...imp, mapping: { ...imp.mapping, [f.id]: e.target.value } })}>
                  <option value=''>Not in this file</option>
                  {imp.info.headers.map((h) => <option key={h} value={h}>{h}</option>)}
                </select>
              </div>
            ))}
            <div className='field'>
              <label>Dates in the file are written as</label>
              <select value={imp.dateOrder} onChange={(e) => setImp({ ...imp, dateOrder: e.target.value })}>
                <option value='dmy'>day / month / year (India)</option>
                <option value='mdy'>month / day / year</option>
              </select>
            </div>
            <button className='btn secondary' disabled={!!busy} onClick={() => runImport(true)}>Check (nothing is saved)</button>
            {preview && preview.dry_run && (
              <div>
                <div className='okbox'>
                  {preview.new} new, {preview.updated} to update, {preview.skipped} skipped, {preview.unmatched_sku} with a SKU not in your catalog.
                  {preview.needs_your_confirmation ? ' ' + preview.needs_your_confirmation + ' say shipped/delivered/cancelled in your file. You still confirm those yourself.' : ''}
                </div>
                {preview.issues.slice(0, 20).map((i, n) => <div className='warnbox' key={n}>Line {i.line}: {i.text}</div>)}
                <button className='btn' disabled={!!busy || (preview.new + preview.updated) === 0} onClick={() => runImport(false)}>Import these orders</button>
              </div>
            )}
          </div>
        )}
      </div>

      <div className='card'>
        <h2>Add one order by hand</h2>
        <input type='text' placeholder='Order ID' value={manual.ref} onChange={(e) => setManual({ ...manual, ref: e.target.value })} />
        <input type='text' placeholder='SKU (for example TOP-2026-0001-M)' value={manual.sku} onChange={(e) => setManual({ ...manual, sku: e.target.value })} />
        <input type='number' inputMode='numeric' min='1' placeholder='Quantity' value={manual.qty} onChange={(e) => setManual({ ...manual, qty: e.target.value })} />
        <input type='text' placeholder='Dispatch by (dd/mm/yyyy)' value={manual.due} onChange={(e) => setManual({ ...manual, due: e.target.value })} />
        <button className='btn secondary' onClick={addManual}>Add order</button>
      </div>

      <div className='chips'>
        <button className={'chip' + (status === 'all' ? ' active' : '')} onClick={() => setStatus('all')}>All ({orders.length})</button>
        {STATUS.map((s) => (
          <button key={s.id} className={'chip' + (status === s.id ? ' active' : '')} onClick={() => setStatus(s.id)}>{s.label} ({counts[s.id] || 0})</button>
        ))}
      </div>
      <div className='chips'>
        <button className={'chip' + (cat === 'all' ? ' active' : '')} onClick={() => setCat('all')}>All categories</button>
        {CATEGORIES.map((c) => <button key={c.id} className={'chip' + (cat === c.id ? ' active' : '')} onClick={() => setCat(c.id)}>{c.label}</button>)}
      </div>
      <div className='row'>
        <input type='date' value={from} onChange={(e) => setFrom(e.target.value)} />
        <input type='date' value={to} onChange={(e) => setTo(e.target.value)} />
      </div>
      <input type='text' placeholder='Search order ID or SKU' value={q} onChange={(e) => setQ(e.target.value)} />

      {ids.length > 0 && (
        <div className='card'>
          <h2>{ids.length} selected</h2>
          <input type='text' placeholder='Tracking number (used when shipping)' value={track.id} onChange={(e) => setTrack({ ...track, id: e.target.value })} />
          <input type='text' placeholder='Courier (optional)' value={track.courier} onChange={(e) => setTrack({ ...track, courier: e.target.value })} />
          <div className='row'>
            <button className='btn secondary small' disabled={!!busy} onClick={() => run('ready', ids)}>Mark ready to ship</button>
            <button className='btn secondary small' disabled={!!busy} onClick={() => run('reserve', ids)}>Reserve stock</button>
            <button className='btn small' disabled={!!busy} onClick={() => run('ship', ids)}>I shipped these</button>
            <button className='btn secondary small' disabled={!!busy} onClick={() => run('deliver', ids)}>Delivered</button>
            <button className='btn secondary small' disabled={!!busy} onClick={() => run('cancel', ids)}>Cancel</button>
          </div>
        </div>
      )}
      <div className='row'>
        <button className='btn secondary small' onClick={() => setPicked(Object.fromEntries(shown.map((o) => [o.id, true])))}>Select all shown</button>
        <button className='btn secondary small' onClick={() => setPicked({})}>Clear</button>
        <button className='btn secondary small' onClick={exportCsv}>Download CSV</button>
      </div>

      {shown.length === 0 && <div className='emptybox'>No orders match.</div>}
      {shown.map((o) => (
        <div className='card' key={o.id}>
          <div className='row'>
            <input type='checkbox' checked={!!picked[o.id]} onChange={(e) => setPicked({ ...picked, [o.id]: e.target.checked })} />
            <div className='grow' onClick={() => openOrder(o)}>
              <div className='title'>{o.order_ref} · {o.qty} × {o.sku}</div>
              <div className='muted'>
                {o.size ? 'Size ' + o.size + ' · ' : ''}{o.category ? categoryLabel(o.category) + ' · ' : ''}
                {o.dispatch_by ? 'Dispatch by ' + o.dispatch_by : 'No dispatch date'}
              </div>
              {o.meesho_status && <div className='muted'>Your Meesho file says: {o.meesho_status}</div>}
              {o.tracking_id && <div className='muted'>Tracking {o.tracking_id}{o.courier ? ' (' + o.courier + ')' : ''}</div>}
              {!o.variant_id && <div className='muted'>SKU not in your catalog: stock will not move</div>}
            </div>
            <span className={'badge' + (BADGE[o.status] || '')}>{label(o.status)}</span>
          </div>
          {open === o.id && (
            <div>
              <div className='muted'>Stock: {o.stock_state === 'none' ? 'not touched' : o.stock_state}</div>
              <h2>History</h2>
              {events.map((e) => <div className='muted' key={e.id}>{fmtDate(e.created_at)} · {e.event}{e.detail && e.detail.source ? ' (' + e.detail.source + ')' : ''}</div>)}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
