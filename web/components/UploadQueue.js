'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { supabase } from '../lib/supabase';
import { CATEGORIES, categoryLabel } from '../lib/categories';
import { queueUpload, uploadAction, importUploadResult, wakeApi } from '../lib/api';

const BUCKET = 'catalog-files';

// Plain words for every status. "Uploaded" is only ever shown for a catalog YOU confirmed.
const LABEL = {
  file_ready: 'File ready. Not uploaded yet',
  submitted: 'You say: uploaded. Not checked by us',
  meesho_error: 'Meesho showed an error',
  confirmed: 'Uploaded (confirmed by you)',
  cancelled: 'Cancelled',
};
const BADGE = { file_ready: ' review', submitted: ' review', meesho_error: ' error', confirmed: '', cancelled: ' review' };

function fmtDate(s) {
  try { return new Date(s).toLocaleString('en-IN'); } catch (e) { return s; }
}

export default function UploadQueue({ onBack }) {
  const [cat, setCat] = useState('tops_shirts');
  const [products, setProducts] = useState([]);
  const [picked, setPicked] = useState({});
  const [batches, setBatches] = useState([]);
  const [items, setItems] = useState([]);
  const [events, setEvents] = useState({});
  const [open, setOpen] = useState('');
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');
  const [refs, setRefs] = useState({});
  const resultFor = useRef(null);
  const fileRef = useRef(null);

  const loadAll = useCallback(async () => {
    const b = await supabase.from('upload_batches').select('*').order('created_at', { ascending: false }).limit(20);
    const i = await supabase.from('upload_items').select('*').order('created_at', { ascending: false }).limit(300);
    if (b.error || i.error) { setError((b.error || i.error).message + ' (Did you run the Phase 5 SQL?)'); return; }
    setBatches(b.data || []); setItems(i.data || []);
  }, []);

  const loadProducts = useCallback(async (c) => {
    const p = await supabase.from('products').select('id,sku,title,label,catalog_status')
      .eq('category', c).order('created_at', { ascending: false });
    if (!p.error) setProducts(p.data || []);
    setPicked({});
  }, []);

  useEffect(() => { wakeApi(); loadAll(); }, [loadAll]);
  useEffect(() => { loadProducts(cat); }, [cat, loadProducts]);

  const live = {};
  items.forEach((it) => { if (['file_ready', 'submitted', 'confirmed'].includes(it.status)) live[it.product_id] = it; });
  const failed = {};
  items.forEach((it) => { if (it.status === 'meesho_error' && !live[it.product_id]) failed[it.product_id] = it; });
  const choices = products.filter((p) => p.catalog_status === 'ready' && !live[p.id]);

  async function download(path) {
    const { data, error: e } = await supabase.storage.from(BUCKET).createSignedUrl(path, 600);
    if (e) { setError('Could not make the download link: ' + e.message); return; }
    window.location.href = data.signedUrl;
  }

  async function queue(ids) {
    setError(''); setMsg(''); setResult(null);
    if (!ids.length) { setError('Tick at least one product.'); return; }
    setBusy('Checking and building the file (the server may take a minute to wake up)...');
    try {
      const r = await queueUpload(cat, ids, 'none');
      setResult(r);
      await loadAll(); await loadProducts(cat);
    } catch (err) { setError(err.message); }
    setBusy('');
  }

  async function act(ids, action, label) {
    setError(''); setMsg('');
    setBusy('Saving...');
    try {
      const r = await uploadAction(ids, action, refs[ids[0]] || null);
      if (r.refused.length) setError(r.refused.map((x) => (x.title || '') + ' ' + x.reason).join(' '));
      else setMsg(label + ': done.');
      await loadAll(); await loadProducts(cat);
    } catch (err) { setError(err.message); }
    setBusy('');
  }

  async function showEvents(itemId) {
    if (open === itemId) { setOpen(''); return; }
    const e = await supabase.from('upload_events').select('*').eq('item_id', itemId).order('created_at');
    setEvents({ ...events, [itemId]: e.data || [] });
    setOpen(itemId);
  }

  async function onResultFile(e) {
    const file = e.target.files && e.target.files[0];
    e.target.value = '';
    const batchId = resultFor.current;
    if (!file || !batchId) return;
    if (!/\.xlsx$/i.test(file.name)) { setError('Please choose the .xlsx file you downloaded from Meesho.'); return; }
    setError(''); setMsg('');
    setBusy('Reading the file...');
    try {
      const { data: u } = await supabase.auth.getUser();
      const path = u.user.id + '/results/' + Date.now() + '.xlsx';
      const up = await supabase.storage.from(BUCKET).upload(path, file, {
        contentType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      });
      if (up.error) throw new Error(up.error.message);
      const r = await importUploadResult(batchId, path, file.name);
      setMsg(r.errors_found + ' catalog(s) have a Meesho error. ' + r.no_error_rows +
        ' show no error. That does NOT mean Meesho accepted them. Check in your Supplier Panel, then confirm here.' +
        (r.unmatched_rows ? ' ' + r.unmatched_rows + ' row(s) did not match any SKU here.' : ''));
      await loadAll();
    } catch (err) { setError(err.message); }
    setBusy('');
  }

  function counts(bid) {
    const c = {};
    items.filter((i) => i.batch_id === bid).forEach((i) => { c[i.status] = (c[i.status] || 0) + 1; });
    return c;
  }

  return (
    <div>
      <button className='btn secondary small' onClick={onBack}>← Back</button>
      <h2 style={{ marginTop: 12 }}>Upload queue</h2>
      <div className='warnbox'>
        This app does <b>not</b> upload to Meesho for you. Meesho has no public upload service we could verify, and we never
        use your Meesho login. Here: (1) we make the file, (2) you upload it in your Meesho Supplier Panel, (3) you tell us
        what happened. We show "Uploaded" only after YOU confirm it.
      </div>

      <input ref={fileRef} type='file' accept='.xlsx' style={{ display: 'none' }} onChange={onResultFile} />
      {error && <div className='error'>{error}</div>}
      {msg && <div className='okbox'>{msg}</div>}
      {busy && <p className='muted'>{busy}</p>}

      <div className='chips'>
        {CATEGORIES.map((c) => (
          <button key={c.id} className={'chip' + (cat === c.id ? ' active' : '')} onClick={() => setCat(c.id)}>{c.label}</button>
        ))}
      </div>

      <div className='card'>
        <h2>1. Add products to the queue</h2>
        <p className='muted'>
          Needs the Meesho template for {categoryLabel(cat)} (More → Meesho catalog files). Only Ready products that are not
          already in the queue are shown.
        </p>
        {choices.length === 0 && <div className='emptybox'>No Ready product waiting in this category.</div>}
        {choices.map((p) => (
          <label key={p.id} className='row' style={{ padding: '8px 0' }}>
            <input type='checkbox' checked={!!picked[p.id]} onChange={(e) => setPicked({ ...picked, [p.id]: e.target.checked })} />
            <span className='grow'>
              <span className='title'>{p.title || p.label || 'Untitled'}</span>
              <span className='muted'>{p.sku || 'no SKU yet'}{failed[p.id] ? ' · earlier try failed (attempt ' + failed[p.id].attempt_no + ')' : ''}</span>
            </span>
          </label>
        ))}
        <button className='btn' disabled={!!busy || choices.length === 0}
          onClick={() => queue(Object.keys(picked).filter((k) => picked[k]))}>
          Check and make the file
        </button>
      </div>

      {result && (
        <div className='card'>
          <h2>{result.queued ? result.queued + ' product(s) queued' : 'Nothing was queued'}</h2>
          {result.storage_path && <button className='btn' onClick={() => download(result.storage_path)}>⬇ Download the Excel file</button>}
          {result.skipped.map((s, n) => <div className='error' key={'s' + n}>{s.name}: {s.reason}</div>)}
          {result.issues.map((i, n) => <div key={n} className={i.level === 'block' ? 'error' : 'warnbox'}>{i.sku ? i.sku + ': ' : ''}{i.text}</div>)}
          {result.warnings.map((w, n) => <div className='warnbox' key={'w' + n}>{w}</div>)}
          {result.queued > 0 && <p className='muted'>Next: upload this file in your Meesho Supplier Panel, then tap "I uploaded it" below.</p>}
        </div>
      )}

      <div className='card'>
        <h2>2. Your batches</h2>
        {batches.length === 0 && <p className='muted'>No batches yet.</p>}
        {batches.map((b) => {
          const c = counts(b.id);
          const mine = items.filter((i) => i.batch_id === b.id);
          return (
            <div key={b.id} style={{ borderTop: '1px solid var(--line)', paddingTop: 10, marginTop: 10 }}>
              <div className='title'>{categoryLabel(b.category)} · {fmtDate(b.created_at)}</div>
              <div className='muted'>
                {Object.keys(c).map((k) => LABEL[k] + ': ' + c[k]).join(' · ') || 'empty'}
              </div>
              <div className='row'>
                {b.storage_path && <button className='btn secondary small' onClick={() => download(b.storage_path)}>Download file</button>}
                <button className='btn secondary small' disabled={!!busy}
                  onClick={() => { resultFor.current = b.id; fileRef.current && fileRef.current.click(); }}>
                  Read Meesho's result file
                </button>
              </div>
              {mine.map((it) => (
                <div key={it.id} style={{ padding: '8px 0' }}>
                  <div className='row'>
                    <div className='grow'>
                      <div className='title'>{it.title || it.sku}</div>
                      <div className='muted'>{it.sku} · attempt {it.attempt_no}</div>
                    </div>
                    <span className={'badge' + (BADGE[it.status] || '')}>{LABEL[it.status] || it.status}</span>
                  </div>
                  {it.status === 'meesho_error' && it.response && (it.response.errors || []).map((e, n) => (
                    <div className='error' key={n}>{e.sku}: {e.text}</div>
                  ))}
                  {it.status === 'confirmed' && <p className='muted'>Confirmed by you{it.meesho_ref ? ' · Meesho reference: ' + it.meesho_ref : ''}. Meesho did not send us this.</p>}
                  <div className='row'>
                    {it.status === 'file_ready' && <button className='btn small' disabled={!!busy} onClick={() => act([it.id], 'submit', 'Marked as uploaded by you')}>I uploaded it in Meesho</button>}
                    {it.status === 'submitted' && (
                      <>
                        <input type='text' placeholder='Meesho catalog/batch ID (optional)' value={refs[it.id] || ''}
                          onChange={(e) => setRefs({ ...refs, [it.id]: e.target.value })} />
                        <button className='btn small' disabled={!!busy}
                          onClick={() => { if (window.confirm('Confirm only if you have SEEN this catalog in your Meesho Supplier Panel. Continue?')) act([it.id], 'confirm', 'Confirmed'); }}>
                          I can see it in Meesho
                        </button>
                        <button className='btn secondary small' disabled={!!busy} onClick={() => act([it.id], 'unsubmit', 'Moved back')}>Not uploaded after all</button>
                      </>
                    )}
                    {['file_ready', 'submitted', 'meesho_error'].includes(it.status) && (
                      <button className='btn secondary small' disabled={!!busy}
                        onClick={() => { if (window.confirm('Remove this from the queue?')) act([it.id], 'cancel', 'Cancelled'); }}>Cancel</button>
                    )}
                    {it.status === 'meesho_error' && !live[it.product_id] && (
                      <button className='btn small' disabled={!!busy}
                        onClick={() => { setCat(it.category); queue([it.product_id]); }}>Fix and retry (new file)</button>
                    )}
                    <button className='btn secondary small' onClick={() => showEvents(it.id)}>History</button>
                  </div>
                  {open === it.id && (events[it.id] || []).map((ev) => (
                    <div className='muted' key={ev.id}>{fmtDate(ev.created_at)} · {ev.event}
                      {ev.detail && ev.detail.source ? ' (' + ev.detail.source + ')' : ''}
                      {ev.detail && ev.detail.note ? ' · ' + ev.detail.note : ''}
                    </div>
                  ))}
                </div>
              ))}
            </div>
          );
        })}
      </div>
    </div>
  );
}
