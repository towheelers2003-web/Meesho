'use client';

import { useCallback, useEffect, useState } from 'react';
import { supabase } from '../lib/supabase';
import { createReturn, receiveReturn, cancelReturn, inspectReturn, returnsSummary, wakeApi } from '../lib/api';

const STATUS = { open: 'Open (not arrived)', received: 'Arrived, waiting for inspection', inspected: 'Inspected', cancelled: 'Cancelled' };
const BADGE = { open: ' review', received: ' review', inspected: '', cancelled: ' error' };

function fmtDate(s) {
  try { return new Date(s).toLocaleString('en-IN'); } catch (e) { return s; }
}

export default function Returns({ onBack }) {
  const [rows, setRows] = useState([]);
  const [sum, setSum] = useState(null);
  const [filter, setFilter] = useState('all');
  const [form, setForm] = useState({ ref: '', sku: '', qty: '1', kind: 'return', reason: '' });
  const [open, setOpen] = useState('');
  const [insp, setInsp] = useState({ good: '0', damaged: '0', lost: '0' });
  const [events, setEvents] = useState([]);
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    const r = await supabase.from('returns').select('*').order('created_at', { ascending: false }).limit(500);
    if (r.error) { setError(r.error.message + ' (Did you run the Phase 9 SQL?)'); return; }
    setRows(r.data || []);
    try { setSum(await returnsSummary()); } catch (e) { /* optional */ }
  }, []);

  useEffect(() => { wakeApi(); load(); }, [load]);

  async function call(fn, okText) {
    setError(''); setMsg(''); setBusy('Saving...');
    try { const r = await fn(); setMsg(okText(r)); await load(); } catch (e) { setError(e.message); }
    setBusy('');
  }

  async function openRow(r) {
    if (open === r.id) { setOpen(''); return; }
    setOpen(r.id); setInsp({ good: String(r.qty), damaged: '0', lost: '0' });
    const e = await supabase.from('return_events').select('*').eq('return_id', r.id).order('created_at', { ascending: false });
    setEvents(e.data || []);
  }

  const shown = rows.filter((r) => filter === 'all' || r.status === filter);

  return (
    <div>
      <button className='btn secondary small' onClick={onBack}>← Back</button>
      <h2 style={{ marginTop: 12 }}>Returns and RTO</h2>
      <div className='warnbox'>
        You record a return when you know about it. Stock does <b>not</b> change until you say the parcel arrived, and returned
        units stay <b>out of sellable stock</b> until you inspect them. The app never starts a refund.
      </div>
      {error && <div className='error'>{error}</div>}
      {msg && <div className='okbox'>{msg}</div>}
      {busy && <p className='muted'>{busy}</p>}

      {sum && (
        <div className='card'>
          <h2>Summary</h2>
          <p className='muted'>
            {sum.total} record(s) · {sum.units_waiting_for_inspection} unit(s) waiting for inspection ·
            returns {sum.by_kind.return || 0}, RTO {sum.by_kind.rto || 0}
          </p>
          {Object.keys(sum.by_reason).map((k) => <div className='muted' key={k}>{k}: {sum.by_reason[k]}</div>)}
          {sum.alerts.map((a, n) => <div className='warnbox' key={n}>{a.text}</div>)}
        </div>
      )}

      <div className='card'>
        <h2>Record a return or RTO</h2>
        <input type='text' placeholder='Order ID' value={form.ref} onChange={(e) => setForm({ ...form, ref: e.target.value })} />
        <input type='text' placeholder='SKU' value={form.sku} onChange={(e) => setForm({ ...form, sku: e.target.value })} />
        <input type='number' inputMode='numeric' min='1' placeholder='Quantity' value={form.qty} onChange={(e) => setForm({ ...form, qty: e.target.value })} />
        <select value={form.kind} onChange={(e) => setForm({ ...form, kind: e.target.value })}>
          <option value='return'>Customer return</option>
          <option value='rto'>RTO (came back undelivered)</option>
        </select>
        <input type='text' placeholder='Reason (as shown by Meesho or the customer)' value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} />
        <button className='btn' disabled={!!busy} onClick={() => call(() => createReturn(form.ref, form.sku, Number(form.qty), form.kind, form.reason),
          (r) => 'Recorded.' + (r.order_found ? '' : ' No matching order in the app.') + (r.sku_in_catalog ? '' : ' SKU not in your catalog, so stock cannot be tracked.'))}>
          Save
        </button>
      </div>

      <div className='chips'>
        <button className={'chip' + (filter === 'all' ? ' active' : '')} onClick={() => setFilter('all')}>All</button>
        {Object.keys(STATUS).map((s) => <button key={s} className={'chip' + (filter === s ? ' active' : '')} onClick={() => setFilter(s)}>{STATUS[s]}</button>)}
      </div>
      {shown.length === 0 && <div className='emptybox'>Nothing here.</div>}
      {shown.map((r) => (
        <div className='card' key={r.id}>
          <div className='row' onClick={() => openRow(r)}>
            <div className='grow'>
              <div className='title'>{r.kind === 'rto' ? 'RTO' : 'Return'} · {r.order_ref} · {r.qty} × {r.sku}</div>
              <div className='muted'>{r.reason || 'No reason written'}</div>
              {r.status === 'inspected' && <div className='muted'>Good {r.good_qty} · damaged {r.damaged_qty} · lost {r.lost_qty}</div>}
            </div>
            <span className={'badge' + (BADGE[r.status] || '')}>{STATUS[r.status]}</span>
          </div>
          {open === r.id && (
            <div>
              {r.status === 'open' && (
                <div className='row'>
                  <button className='btn small' disabled={!!busy} onClick={() => call(() => receiveReturn(r.id), () => 'Marked as arrived. The units are on hold, not sellable.')}>The parcel has arrived</button>
                  <button className='btn secondary small' disabled={!!busy} onClick={() => { if (window.confirm('Cancel this record?')) call(() => cancelReturn(r.id), () => 'Cancelled.'); }}>Cancel</button>
                </div>
              )}
              {r.status === 'received' && (
                <div className='field'>
                  <p className='muted'>After checking the units, say how many are good, damaged or lost. They must add up to {r.qty}.</p>
                  {['good', 'damaged', 'lost'].map((k) => (
                    <input key={k} type='number' inputMode='numeric' min='0' placeholder={k} value={insp[k]} onChange={(e) => setInsp({ ...insp, [k]: e.target.value })} />
                  ))}
                  <button className='btn' disabled={!!busy} onClick={() => call(() => inspectReturn(r.id, Number(insp.good), Number(insp.damaged), Number(insp.lost)),
                    (x) => 'Inspected. ' + x.back_in_stock + ' unit(s) back in sellable stock.')}>Save inspection</button>
                </div>
              )}
              <h2>History</h2>
              {events.map((e) => <div className='muted' key={e.id}>{fmtDate(e.created_at)} · {e.event}</div>)}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
