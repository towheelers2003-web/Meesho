'use client';

import { useCallback, useEffect, useState } from 'react';
import { supabase } from '../lib/supabase';
import { CATEGORIES, categoryLabel } from '../lib/categories';
import { setCatalogStatus, checkCatalog, suggestFix, getAlerts, wakeApi } from '../lib/api';

// These are the app's own labels. We do not claim they match Meesho's exact wording.
const STATUS = [
  { id: 'pending', label: 'Pending' },
  { id: 'approved', label: 'Approved' },
  { id: 'rejected', label: 'Rejected' },
  { id: 'blocked', label: 'Blocked' },
  { id: 'other', label: 'Other' },
];
const label = (id) => (STATUS.find((s) => s.id === id) || { label: 'No status set' }).label;
const BADGE = { approved: '', pending: ' review', rejected: ' error', blocked: ' error', other: ' review' };

function fmtDate(s) {
  try { return new Date(s).toLocaleString('en-IN'); } catch (e) { return s; }
}

export default function CatalogStatus({ onBack, onEdit }) {
  const [products, setProducts] = useState([]);
  const [statuses, setStatuses] = useState({});
  const [alerts, setAlerts] = useState([]);
  const [cat, setCat] = useState('all');
  const [filter, setFilter] = useState('all');
  const [q, setQ] = useState('');
  const [open, setOpen] = useState('');
  const [form, setForm] = useState({ status: 'pending', meesho_text: '', reason: '' });
  const [detail, setDetail] = useState({});
  const [history, setHistory] = useState([]);
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    const p = await supabase.from('products').select('id,sku,title,label,category,catalog_status').order('created_at', { ascending: false });
    const s = await supabase.from('catalog_status').select('*');
    if (p.error || s.error) { setError((p.error || s.error).message + ' (Did you run the Phase 6 SQL?)'); return; }
    setProducts(p.data || []);
    const m = {};
    (s.data || []).forEach((r) => { m[r.product_id] = r; });
    setStatuses(m);
    try { setAlerts((await getAlerts()).alerts || []); } catch (e) { /* alerts are optional */ }
  }, []);

  useEffect(() => { wakeApi(); load(); }, [load]);

  const shown = products.filter((p) => {
    const st = statuses[p.id];
    if (cat !== 'all' && p.category !== cat) return false;
    if (filter === 'none' ? !!st : filter !== 'all' && (!st || st.status !== filter)) return false;
    const hay = ((p.title || '') + ' ' + (p.label || '') + ' ' + (p.sku || '')).toLowerCase();
    return !q.trim() || hay.includes(q.trim().toLowerCase());
  });

  async function openProduct(id) {
    if (open === id) { setOpen(''); return; }
    setOpen(id); setMsg(''); setError('');
    const st = statuses[id];
    setForm({ status: st ? st.status : 'pending', meesho_text: st ? st.meesho_text || '' : '', reason: st ? st.reason || '' : '' });
    const h = await supabase.from('catalog_status_history').select('*').eq('product_id', id).order('created_at', { ascending: false });
    setHistory(h.data || []);
    setDetail({});
  }

  async function save(id) {
    setError(''); setMsg(''); setBusy('Saving...');
    try {
      const r = await setCatalogStatus(id, form.status, form.meesho_text, form.reason);
      setMsg('Saved.' + (r.upload_unlocked_for_retry ? ' You can now fix the product and upload it again from the Upload queue.' : ''));
      await load();
      const h = await supabase.from('catalog_status_history').select('*').eq('product_id', id).order('created_at', { ascending: false });
      setHistory(h.data || []);
    } catch (e) { setError(e.message); }
    setBusy('');
  }

  async function run(id, kind) {
    setError(''); setMsg(''); setBusy(kind === 'ai' ? 'Asking the AI (may take a moment)...' : 'Checking...');
    try {
      const r = kind === 'ai' ? await suggestFix(id) : await checkCatalog(id);
      setDetail({ ...r, kind });
    } catch (e) { setError(e.message); }
    setBusy('');
  }

  return (
    <div>
      <button className='btn secondary small' onClick={onBack}>← Back</button>
      <h2 style={{ marginTop: 12 }}>Catalog status</h2>
      <div className='warnbox'>
        Statuses here are <b>set by you</b>. The app cannot read your Meesho panel, so it never shows a status you did not enter.
        Copy the status and any rejection reason from your Meesho Supplier Panel.
      </div>
      {error && <div className='error'>{error}</div>}
      {msg && <div className='okbox'>{msg}</div>}
      {busy && <p className='muted'>{busy}</p>}

      {alerts.length > 0 && (
        <div className='card'>
          <h2>Alerts ({alerts.length})</h2>
          {alerts.map((a, n) => <div key={n} className={a.level === 'error' ? 'error' : 'warnbox'}>{a.text}</div>)}
        </div>
      )}

      <div className='chips'>
        <button className={'chip' + (cat === 'all' ? ' active' : '')} onClick={() => setCat('all')}>All</button>
        {CATEGORIES.map((c) => (
          <button key={c.id} className={'chip' + (cat === c.id ? ' active' : '')} onClick={() => setCat(c.id)}>{c.label}</button>
        ))}
      </div>
      <div className='chips'>
        <button className={'chip' + (filter === 'all' ? ' active' : '')} onClick={() => setFilter('all')}>Any status</button>
        {STATUS.map((s) => (
          <button key={s.id} className={'chip' + (filter === s.id ? ' active' : '')} onClick={() => setFilter(s.id)}>{s.label}</button>
        ))}
        <button className={'chip' + (filter === 'none' ? ' active' : '')} onClick={() => setFilter('none')}>No status yet</button>
      </div>
      <input type='text' placeholder='Search name or SKU' value={q} onChange={(e) => setQ(e.target.value)} />

      {shown.length === 0 && <div className='emptybox'>No catalogs match.</div>}
      {shown.map((p) => {
        const st = statuses[p.id];
        return (
          <div className='card' key={p.id}>
            <div className='row' onClick={() => openProduct(p.id)}>
              <div className='grow'>
                <div className='title'>{p.title || p.label || 'Untitled'}</div>
                <div className='muted'>{p.sku || 'no SKU'} · {categoryLabel(p.category)}</div>
                {st && <div className='muted'>Set by you on {fmtDate(st.updated_at)}</div>}
              </div>
              <span className={'badge' + (st ? BADGE[st.status] : ' review')}>{st ? label(st.status) : 'No status set'}</span>
            </div>
            {st && (st.reason || st.meesho_text) && <div className={st.status === 'rejected' || st.status === 'blocked' ? 'error' : 'muted'}>{st.reason || st.meesho_text}</div>}

            {open === p.id && (
              <div>
                <div className='field'>
                  <label>Status in your Meesho panel</label>
                  <select value={form.status} onChange={(e) => setForm({ ...form, status: e.target.value })}>
                    {STATUS.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
                  </select>
                  <input type='text' placeholder="Meesho's own wording (optional)" value={form.meesho_text}
                    onChange={(e) => setForm({ ...form, meesho_text: e.target.value })} />
                  <textarea rows={3} placeholder='Rejection reason, copied from Meesho (needed for Rejected / Blocked)' value={form.reason}
                    onChange={(e) => setForm({ ...form, reason: e.target.value })} />
                  <button className='btn' disabled={!!busy} onClick={() => save(p.id)}>Save status</button>
                </div>
                <div className='row'>
                  <button className='btn secondary small' disabled={!!busy} onClick={() => run(p.id, 'check')}>Check my data</button>
                  <button className='btn secondary small' disabled={!!busy || !st || !(st.reason || st.meesho_text)} onClick={() => run(p.id, 'ai')}>AI help with the reason</button>
                  <button className='btn secondary small' onClick={() => onEdit(p.id)}>Edit product</button>
                </div>

                {detail.kind && (
                  <div>
                    {detail.explanation && <div className='okbox'><b>AI says:</b> {detail.explanation}</div>}
                    {detail.fields_to_check && detail.fields_to_check.length > 0 && <p className='muted'>Look at: {detail.fields_to_check.join(', ')}</p>}
                    {detail.title_suggestion && <div className='warnbox'>Title idea: {detail.title_suggestion}</div>}
                    {detail.description_suggestion && <div className='warnbox'>Description idea: {detail.description_suggestion}</div>}
                    {(detail.hints || []).map((h, n) => <div className='warnbox' key={'h' + n}>{h.field}: {h.tip}</div>)}
                    {(detail.problems || []).length === 0 && <div className='okbox'>No missing or wrong data found in the app.</div>}
                    {(detail.problems || []).map((x, n) => <div className='error' key={'p' + n}>{x.field}: {x.text}</div>)}
                    {detail.note && <p className='muted'>{detail.note}</p>}
                  </div>
                )}

                <h2>History</h2>
                {history.length === 0 && <p className='muted'>No changes recorded yet.</p>}
                {history.map((h) => (
                  <div className='muted' key={h.id}>{fmtDate(h.created_at)} · {label(h.status)} (set by you){h.reason ? ' · ' + h.reason : ''}</div>
                ))}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
