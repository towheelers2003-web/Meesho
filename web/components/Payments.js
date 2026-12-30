'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { supabase } from '../lib/supabase';
import { inspectStatement, importStatement, addPayment, deleteImport, compareOrders, financeReport, wakeApi } from '../lib/api';

const BUCKET = 'catalog-files';
const rupee = (n) => (n === null || n === undefined ? '—' : '₹' + Number(n).toLocaleString('en-IN', { maximumFractionDigits: 2 }));

function fmtDate(s) {
  try { return new Date(s).toLocaleString('en-IN'); } catch (e) { return s; }
}

export default function Payments({ onBack }) {
  const [imp, setImp] = useState(null);
  const [preview, setPreview] = useState(null);
  const [report, setReport] = useState(null);
  const [group, setGroup] = useState('day');
  const [from, setFrom] = useState('');
  const [to, setTo] = useState('');
  const [cmp, setCmp] = useState(null);
  const [imports, setImports] = useState([]);
  const [audit, setAudit] = useState([]);
  const [man, setMan] = useState({ ref: '', date: '', net: '', gross: '', ded: '', refund: '', utr: '' });
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');
  const fileRef = useRef(null);

  const load = useCallback(async () => {
    try { setReport(await financeReport(group, from, to)); } catch (e) { setError(e.message + ' (Did you run the Phase 9 SQL?)'); }
    try { setCmp(await compareOrders()); } catch (e) { /* optional */ }
    const i = await supabase.from('settlement_imports').select('*').order('created_at', { ascending: false }).limit(10);
    const a = await supabase.from('finance_audit').select('*').order('created_at', { ascending: false }).limit(30);
    setImports(i.data || []); setAudit(a.data || []);
  }, [group, from, to]);

  useEffect(() => { wakeApi(); load(); }, [load]);

  async function onFile(e) {
    const f = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!f) return;
    setError(''); setMsg(''); setPreview(null);
    if (!/\.(csv|xlsx)$/i.test(f.name)) { setError('Please choose a .csv or .xlsx file.'); return; }
    setBusy('Reading the file...');
    try {
      const { data: u } = await supabase.auth.getUser();
      const path = u.user.id + '/statements/' + Date.now() + (/\.xlsx$/i.test(f.name) ? '.xlsx' : '.csv');
      const up = await supabase.storage.from(BUCKET).upload(path, f, { contentType: f.type || 'application/octet-stream' });
      if (up.error) throw new Error(up.error.message);
      const info = await inspectStatement(path, f.name);
      setImp({ path, name: f.name, info, mapping: info.mapping, dateOrder: info.date_order });
    } catch (err) { setError(err.message); }
    setBusy('');
  }

  async function run(dry) {
    setError(''); setMsg(''); setBusy(dry ? 'Checking...' : 'Importing...');
    try {
      const r = await importStatement(imp.path, imp.name, imp.mapping, imp.dateOrder, dry);
      setPreview(r);
      if (!dry) { setMsg('Imported ' + r.new + ' payment line(s).'); setImp(null); await load(); }
    } catch (err) { setError(err.message); }
    setBusy('');
  }

  async function addTyped() {
    setError(''); setMsg('');
    try {
      await addPayment({ order_ref: man.ref, settlement_date: man.date, net_amount: man.net, gross_sale: man.gross || null,
        deductions: man.ded || null, refund: man.refund || null, payment_ref: man.utr || null });
      setMsg('Payment saved.'); setMan({ ref: '', date: '', net: '', gross: '', ded: '', refund: '', utr: '' }); await load();
    } catch (err) { setError(err.message); }
  }

  function csv() {
    const esc = (v) => '"' + String(v === null || v === undefined ? '' : v).replace(/"/g, '""') + '"';
    const rows = [['period', 'payments', 'gross', 'deductions', 'refund', 'net_received']]
      .concat(report.lines.map((l) => [l.period, l.payments, l.gross, l.deductions, l.refund, l.net]));
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([rows.map((r) => r.map(esc).join(',')).join('\n')], { type: 'text/csv' }));
    a.download = 'payments-' + group + '.csv';
    a.click();
  }

  return (
    <div>
      <button className='btn secondary small' onClick={onBack}>← Back</button>
      <h2 style={{ marginTop: 12 }}>Payments</h2>
      <div className='warnbox'>
        These numbers come only from the payment statement you import or amounts you type. The app cannot see your Meesho wallet and
        never starts a payment or refund. This is <b>money received</b>, not profit.
      </div>
      {error && <div className='error'>{error}</div>}
      {msg && <div className='okbox'>{msg}</div>}
      {busy && <p className='muted'>{busy}</p>}
      <input ref={fileRef} type='file' accept='.csv,.xlsx' style={{ display: 'none' }} onChange={onFile} />

      {report && (
        <div className='card'>
          <h2>Money received</h2>
          <div className='chips'>
            <button className={'chip' + (group === 'day' ? ' active' : '')} onClick={() => setGroup('day')}>Daily</button>
            <button className={'chip' + (group === 'month' ? ' active' : '')} onClick={() => setGroup('month')}>Monthly</button>
          </div>
          <div className='row'>
            <input type='date' value={from} onChange={(e) => setFrom(e.target.value)} />
            <input type='date' value={to} onChange={(e) => setTo(e.target.value)} />
          </div>
          {report.lines.length === 0 && <div className='emptybox'>No payments yet. Import a statement below.</div>}
          <p className='muted'>Total received {rupee(report.totals.net)} from {report.payments} payment line(s).</p>
          {report.lines.map((l) => (
            <div className='muted' key={l.period}>{l.period}: received {rupee(l.net)} · sales {rupee(l.gross)} · fees {rupee(l.deductions)} · refunds {rupee(l.refund)} ({l.payments})</div>
          ))}
          {(report.rows_missing.gross + report.rows_missing.deductions + report.rows_missing.refund) > 0 && (
            <div className='warnbox'>Some lines have no value for: sales {report.rows_missing.gross}, fees {report.rows_missing.deductions}, refunds {report.rows_missing.refund}. Those columns can be lower than the truth.</div>
          )}
          <p className='muted'>{report.note}</p>
          {report.lines.length > 0 && <button className='btn secondary small' onClick={csv}>Download CSV</button>}
        </div>
      )}

      {cmp && (
        <div className='card'>
          <h2>Orders and payments</h2>
          <p className='muted'>{cmp.orders_checked} shipped/delivered order(s): {cmp.with_payment} have a payment line.</p>
          {cmp.late.length > 0 && <div className='error'>No payment after {cmp.delay_days}+ days: {cmp.late.map((x) => x.order_ref).join(', ')}</div>}
          {cmp.waiting.length > 0 && <div className='warnbox'>Still within the waiting time: {cmp.waiting.map((x) => x.order_ref).join(', ')}</div>}
          {cmp.payments_without_order.length > 0 && <div className='warnbox'>Payments with no order in the app: {cmp.payments_without_order.map((x) => x.order_ref + ' (' + rupee(x.net_amount) + ')').join(', ')}</div>}
          <p className='muted'>{cmp.note}</p>
        </div>
      )}

      <div className='card'>
        <h2>Import a payment statement</h2>
        <button className='btn' disabled={!!busy} onClick={() => fileRef.current && fileRef.current.click()}>Choose statement (.csv or .xlsx)</button>
        {imp && (
          <div>
            <p className='muted'>{imp.name}: {imp.info.row_count} row(s). {imp.info.note}</p>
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
              <label>Dates are written as</label>
              <select value={imp.dateOrder} onChange={(e) => setImp({ ...imp, dateOrder: e.target.value })}>
                <option value='dmy'>day / month / year (India)</option>
                <option value='mdy'>month / day / year</option>
              </select>
            </div>
            <button className='btn secondary' disabled={!!busy} onClick={() => run(true)}>Check (nothing is saved)</button>
            {preview && preview.dry_run && (
              <div>
                <div className='okbox'>
                  {preview.new} new line(s) totalling {rupee(preview.net_total_new)}, {preview.already_saved} already saved, {preview.skipped} skipped.
                  {preview.computed_net_rows ? ' ' + preview.computed_net_rows + ' amount(s) are worked out as sale - fees - refund and will be labelled so.' : ''}
                </div>
                {preview.issues.slice(0, 20).map((i, n) => <div className='warnbox' key={n}>Line {i.line}: {i.text}</div>)}
                <button className='btn' disabled={!!busy || preview.new === 0} onClick={() => run(false)}>Import these payments</button>
              </div>
            )}
          </div>
        )}
      </div>

      <div className='card'>
        <h2>Type one payment</h2>
        <input type='text' placeholder='Order ID' value={man.ref} onChange={(e) => setMan({ ...man, ref: e.target.value })} />
        <input type='text' placeholder='Payment date (dd/mm/yyyy)' value={man.date} onChange={(e) => setMan({ ...man, date: e.target.value })} />
        <input type='text' inputMode='decimal' placeholder='Amount you received' value={man.net} onChange={(e) => setMan({ ...man, net: e.target.value })} />
        <input type='text' inputMode='decimal' placeholder='Sale amount (optional)' value={man.gross} onChange={(e) => setMan({ ...man, gross: e.target.value })} />
        <input type='text' inputMode='decimal' placeholder='Fees taken (optional)' value={man.ded} onChange={(e) => setMan({ ...man, ded: e.target.value })} />
        <input type='text' inputMode='decimal' placeholder='Refund (optional)' value={man.refund} onChange={(e) => setMan({ ...man, refund: e.target.value })} />
        <input type='text' placeholder='UTR / reference (optional)' value={man.utr} onChange={(e) => setMan({ ...man, utr: e.target.value })} />
        <button className='btn secondary' onClick={addTyped}>Save payment</button>
      </div>

      {imports.length > 0 && (
        <div className='card'>
          <h2>Imports</h2>
          {imports.map((i) => (
            <div className='row' key={i.id}>
              <div className='grow muted'>{fmtDate(i.created_at)} · {i.file_name} · {i.new_count} line(s)</div>
              <button className='btn secondary small' disabled={!!busy} onClick={() => {
                if (window.confirm('Remove all payment lines from this import? A note stays in the history.')) {
                  setBusy('Removing...');
                  deleteImport(i.id).then(() => { setMsg('Import removed.'); return load(); }).catch((e) => setError(e.message)).then(() => setBusy(''));
                }
              }}>Undo</button>
            </div>
          ))}
        </div>
      )}

      <div className='card'>
        <h2>Money history (cannot be edited)</h2>
        {audit.length === 0 && <p className='muted'>Nothing yet.</p>}
        {audit.map((a) => <div className='muted' key={a.id}>{fmtDate(a.created_at)} · {a.event}{a.detail && a.detail.net_total !== undefined ? ' · ' + rupee(a.detail.net_total) : ''}{a.detail && a.detail.net_amount !== undefined ? ' · ' + rupee(a.detail.net_amount) : ''}</div>)}
      </div>
    </div>
  );
}
