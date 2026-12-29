'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { supabase } from '../lib/supabase';
import { CATEGORIES, categoryLabel } from '../lib/categories';
import { MAP_FIELDS, STATUS_LABEL } from '../lib/meeshoFields';
import { inspectTemplate, generateCatalog, wakeApi } from '../lib/api';

const BUCKET = 'catalog-files';

function fmtDate(s) {
  try { return new Date(s).toLocaleString('en-IN'); } catch (e) { return s; }
}

export default function CatalogGenerator({ onBack }) {
  const [cat, setCat] = useState('kurtis');
  const [tpl, setTpl] = useState(null);
  const [cols, setCols] = useState([]);
  const [dirty, setDirty] = useState(false);
  const [products, setProducts] = useState([]);
  const [picked, setPicked] = useState({});
  const [mode, setMode] = useState('none');
  const [result, setResult] = useState(null);
  const [history, setHistory] = useState([]);
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');
  const fileRef = useRef(null);

  const load = useCallback(async (c) => {
    setError(''); setMsg(''); setResult(null);
    const t = await supabase.from('catalog_templates').select('*').eq('category', c).maybeSingle();
    if (t.error) { setError(t.error.message); return; }
    setTpl(t.data || null);
    setCols(t.data ? t.data.columns : []);
    setDirty(false);
    const p = await supabase.from('products').select('id,sku,title,label,catalog_status')
      .eq('category', c).order('created_at', { ascending: false });
    if (p.error) { setError(p.error.message); return; }
    setProducts(p.data || []);
    setPicked({});
  }, []);

  const loadHistory = useCallback(async () => {
    const h = await supabase.from('catalog_exports').select('*').order('created_at', { ascending: false }).limit(15);
    if (!h.error) setHistory(h.data || []);
  }, []);

  useEffect(() => { wakeApi(); loadHistory(); }, [loadHistory]);
  useEffect(() => { load(cat); }, [cat, load]);

  async function onFile(e) {
    const file = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!file) return;
    setError(''); setMsg('');
    if (!/\.xlsx$/i.test(file.name)) {
      setError('Please choose the .xlsx file. If Meesho gave you .xls or .csv, open it in Excel or Google Sheets and use Save As .xlsx.');
      return;
    }
    setBusy('Uploading template...');
    try {
      const { data: u } = await supabase.auth.getUser();
      const path = u.user.id + '/templates/' + cat + '-' + Date.now() + '.xlsx';
      const up = await supabase.storage.from(BUCKET).upload(path, file, {
        contentType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      });
      if (up.error) throw new Error(up.error.message);
      setBusy('Reading the template (the server may take a minute to wake up)...');
      const info = await inspectTemplate(cat, path, file.name);
      await load(cat);
      setMsg('Template read: ' + info.columns.length + ' columns found. Please check the matches below.');
    } catch (err) {
      setError(err.message);
    }
    setBusy('');
  }

  const setCol = (i, patch) => {
    setCols(cols.map((c) => (c.index === i ? { ...c, ...patch } : c)));
    setDirty(true); setMsg('');
  };

  async function saveMapping() {
    setError('');
    const { error: e } = await supabase.from('catalog_templates').update({ columns: cols, updated_at: new Date().toISOString() }).eq('category', cat);
    if (e) { setError('Could not save: ' + e.message); return false; }
    setDirty(false); setMsg('Matches saved.');
    return true;
  }

  async function generate() {
    setError(''); setResult(null);
    const ids = Object.keys(picked).filter((k) => picked[k]);
    if (!ids.length) { setError('Tick at least one product.'); return; }
    if (dirty && !(await saveMapping())) return;
    setBusy('Checking and building the file...');
    try {
      const r = await generateCatalog(cat, ids, mode);
      setResult(r);
      loadHistory();
    } catch (err) { setError(err.message); }
    setBusy('');
  }

  async function download(path) {
    setError('');
    const { data, error: e } = await supabase.storage.from(BUCKET).createSignedUrl(path, 600);
    if (e) { setError('Could not make the download link: ' + e.message); return; }
    window.location.href = data.signedUrl;
  }

  const unmatchedRequired = cols.filter((c) => c.required && !c.mapped_to && !(c.fixed_value || '').trim());
  const readyCount = products.filter((p) => p.catalog_status === 'ready').length;

  return (
    <div>
      <button className='btn secondary small' onClick={onBack}>← Back</button>
      <h2 style={{ marginTop: 12 }}>Meesho catalog files</h2>
      <p className='muted'>
        Download the official template for the category from your Meesho Supplier Panel (Add Products → Bulk
        Upload), upload it here once, and we fill it from your Ready products.
      </p>

      <div className='chips'>
        {CATEGORIES.map((c) => (
          <button key={c.id} className={'chip' + (cat === c.id ? ' active' : '')} onClick={() => setCat(c.id)}>
            {c.label}
          </button>
        ))}
      </div>

      {error && <div className='error'>{error}</div>}
      {msg && <div className='okbox'>{msg}</div>}
      {busy && <p className='muted'>{busy}</p>}

      <div className='card'>
        <h2>1. Template for {categoryLabel(cat)}</h2>
        {tpl ? (
          <p className='muted'>
            File: {tpl.original_name || 'template'} · sheet "{tpl.sheet_name}" · headings on row {tpl.header_row}
          </p>
        ) : (
          <div className='emptybox'>No template uploaded for this category yet.</div>
        )}
        {tpl && (tpl.warnings || []).map((w, i) => <div className='warnbox' key={i}>{w}</div>)}
        <input ref={fileRef} type='file' accept='.xlsx' style={{ display: 'none' }} onChange={onFile} />
        <button className='btn secondary' disabled={!!busy} onClick={() => fileRef.current && fileRef.current.click()}>
          {tpl ? 'Upload a newer template (.xlsx)' : 'Upload template (.xlsx)'}
        </button>
      </div>

      {tpl && (
        <div className='card'>
          <h2>2. Check the matches</h2>
          <p className='muted'>
            For each column of Meesho's template, choose what we should put there. Leave "Nothing" if we
            have no data. For columns such as brand or country of origin, type the value yourself. We never
            guess them. Please check what Meesho means by "price" in your template before using the file.
          </p>
          {unmatchedRequired.length > 0 && (
            <div className='warnbox'>
              {unmatchedRequired.length} mandatory column(s) have no source yet:{' '}
              {unmatchedRequired.map((c) => c.name).join(', ')}
            </div>
          )}
          {cols.map((c) => (
            <div key={c.index} style={{ borderTop: '1px solid var(--line)', paddingTop: 10, marginTop: 10 }}>
              <div className='row'>
                <div className='title grow'>{c.name}</div>
                {!c.locked && !c.auto && (
                  <label className='muted' style={{ whiteSpace: 'nowrap' }}>
                    <input type='checkbox' checked={!!c.required} onChange={(e) => setCol(c.index, { required: e.target.checked })} /> Mandatory
                  </label>
                )}
              </div>
              {c.locked && <p className='muted'>System column. We never fill it.</p>}
              {c.auto && <p className='muted'>Meesho's template fills this with its own formula. We leave it alone.</p>}
              {!c.locked && !c.auto && (
                <div>
                  {c.hint && <p className='muted'>{c.hint.slice(0, 140)}{c.hint.length > 140 ? '...' : ''}</p>}
                  <select value={c.mapped_to || ''} onChange={(e) => setCol(c.index, { mapped_to: e.target.value || null })}>
                    <option value=''>Nothing / fixed value</option>
                    {MAP_FIELDS.map((f) => <option key={f.id} value={f.id}>{f.label}</option>)}
                  </select>
                  {c.options && c.options.length > 0 && !c.mapped_to ? (
                    <select value={c.fixed_value || ''} onChange={(e) => setCol(c.index, { fixed_value: e.target.value })}>
                      <option value=''>Choose the value for every row...</option>
                      {c.options.slice(0, 300).map((o) => <option key={o} value={o}>{o}</option>)}
                    </select>
                  ) : (
                    <input
                      type='text'
                      placeholder={c.mapped_to ? 'Fixed value if we have no data (optional)' : 'Fixed value for every row (optional)'}
                      value={c.fixed_value || ''}
                      onChange={(e) => setCol(c.index, { fixed_value: e.target.value })}
                    />
                  )}
                  {c.options && c.options.length > 0 && c.mapped_to && (
                    <p className='muted'>Meesho's allowed values: {c.options.slice(0, 8).join(', ')}{c.options.length > 8 ? ' ...' : ''}</p>
                  )}
                </div>
              )}
            </div>
          ))}
          <button className='btn' disabled={!dirty || !!busy} onClick={saveMapping}>Save matches</button>
        </div>
      )}

      {tpl && (
        <div className='card'>
          <h2>3. Choose products</h2>
          <p className='muted'>{readyCount} of {products.length} are marked Ready. Only Ready products can go into a file.</p>
          {products.length === 0 && <div className='emptybox'>No products in this category yet.</div>}
          {products.map((p) => (
            <label key={p.id} className='row' style={{ padding: '8px 0' }}>
              <input type='checkbox' checked={!!picked[p.id]} onChange={(e) => setPicked({ ...picked, [p.id]: e.target.checked })} />
              <span className='grow'>
                <span className='title'>{p.title || p.label || 'Untitled'}</span>
                <span className='muted'>{p.sku || 'no SKU yet'}</span>
              </span>
              <span className={'badge' + (p.catalog_status === 'ready' ? '' : ' review')}>{p.catalog_status}</span>
            </label>
          ))}
          <div className='field'>
            <label>Photos in the file</label>
            <select value={mode} onChange={(e) => setMode(e.target.value)}>
              <option value='none'>Leave photo columns empty (recommended)</option>
              <option value='signed_url'>Temporary links to my private photos (7 days)</option>
              <option value='filename'>File names only</option>
            </select>
            <p className='muted'>
              Meesho's template says photo links must be made with Meesho's own image uploader in the Supplier
              Panel, and Google Drive links are refused. So the safe way is to upload your edited photos there and paste
              the links into the downloaded file. Temporary links may be rejected at quality check.
            </p>
          </div>
          <button className='btn' disabled={!!busy} onClick={generate}>Check and create Excel file</button>
        </div>
      )}

      {result && (
        <div className='card'>
          <h2>Result: {STATUS_LABEL[result.status] || result.status}</h2>
          <p className='muted'>{result.product_count} product(s), {result.row_count} row(s){result.skipped ? ', ' + result.skipped + ' left out' : ''}.</p>
          {result.storage_path && <button className='btn' onClick={() => download(result.storage_path)}>⬇ Download Excel file</button>}
          {result.issues.length === 0 && <div className='okbox'>No problems found.</div>}
          {result.issues.map((i, n) => (
            <div key={n} className={i.level === 'block' ? 'error' : 'warnbox'}>
              {i.sku ? i.sku + ': ' : ''}{i.text}
            </div>
          ))}
        </div>
      )}

      <div className='card'>
        <h2>History</h2>
        {history.length === 0 && <p className='muted'>No files made yet.</p>}
        {history.map((h) => (
          <div key={h.id} className='row' style={{ padding: '8px 0', borderTop: '1px solid var(--line)' }}>
            <div className='grow'>
              <div className='title'>{categoryLabel(h.category)} · {STATUS_LABEL[h.status] || h.status}</div>
              <div className='muted'>{fmtDate(h.created_at)} · {h.product_count} product(s), {h.row_count} row(s)</div>
            </div>
            {h.storage_path && <button className='btn secondary small' onClick={() => download(h.storage_path)}>Download</button>}
          </div>
        ))}
      </div>
    </div>
  );
}
