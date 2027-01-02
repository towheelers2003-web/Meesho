'use client';

import { useRef, useState } from 'react';
import { supabase } from '../lib/supabase';
import { invPreview, invLink, invUnlink, invFillDownload } from '../lib/api';

const BUCKET = 'catalog-files';

export default function MeeshoInventory() {
  const [file, setFile] = useState(null);
  const [pv, setPv] = useState(null);
  const [pick, setPick] = useState({});
  const [busy, setBusy] = useState('');
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');
  const ref = useRef(null);

  async function onFile(e) {
    const f = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!f) return;
    setError(''); setMsg(''); setPv(null);
    if (!/\.xlsx$/i.test(f.name)) { setError('Please choose the .xlsx Inventory Update file you downloaded from Meesho.'); return; }
    setBusy('Reading the file...');
    try {
      const { data: u } = await supabase.auth.getUser();
      const path = u.user.id + '/meesho-inventory/' + Date.now() + '.xlsx';
      const up = await supabase.storage.from(BUCKET).upload(path, f, { contentType: f.type || 'application/octet-stream' });
      if (up.error) throw new Error(up.error.message);
      setFile({ path, name: f.name });
      setPv(await invPreview(path));
    } catch (err) { setError(err.message); }
    setBusy('');
  }

  async function doLink(g) {
    const pid = pick[g.meesho_product_id];
    if (!pid) return;
    setError(''); setMsg('');
    try {
      const r = await invLink(file.path, g.meesho_product_id, pid);
      setMsg('Linked ' + r.linked + ' size(s).' + (r.unmatched_sizes.length ? ' Not matched (no such size in your product): ' + r.unmatched_sizes.join(', ') + '.' : ''));
      setPv(await invPreview(file.path));
    } catch (err) { setError(err.message); }
  }
  async function doUnlink(g) {
    try { await invUnlink(g.meesho_product_id); setPv(await invPreview(file.path)); } catch (err) { setError(err.message); }
  }
  async function download() {
    setError(''); setMsg(''); setBusy('Filling the file...');
    try { const s = await invFillDownload(file.path); setMsg('File downloaded: ' + s + '. Upload it in Meesho Supplier Panel yourself.'); } catch (err) { setError(err.message); }
    setBusy('');
  }

  return (
    <div className='card'>
      <h3>Meesho inventory file</h3>
      <p className='muted'>
        Download &quot;Inventory Update File&quot; from Meesho, choose it here and link each Meesho product to your product once. The app then fills only the
        &quot;Your stock count&quot; cells where your available stock differs from Meesho&apos;s count. Your stock in this app is never changed by it.
        You upload the filled file to Meesho yourself.
      </p>
      {error && <div className='error'>{error}</div>}
      {msg && <div className='okbox'>{msg}</div>}
      {busy && <p className='muted'>{busy}</p>}
      <input ref={ref} type='file' accept='.xlsx' style={{ display: 'none' }} onChange={onFile} />
      <button className='btn' disabled={!!busy} onClick={() => ref.current && ref.current.click()}>Choose Meesho inventory file (.xlsx)</button>
      {pv && (
        <>
          <p className='muted'>{file.name}: {pv.rows} row(s), {pv.linked_rows} linked, {pv.will_change} will be filled.</p>
          {pv.products.map((g) => (
            <div className='card' key={g.meesho_product_id}>
              <b>{g.product_name || g.catalog_name}</b>
              <div className='muted' style={{ fontSize: 12 }}>{g.catalog_name} · Meesho product {g.meesho_product_id}</div>
              {g.rows.map((r) => (
                <div className='muted' key={r.row}>
                  {r.variation}: Meesho {r.meesho_count === null ? '?' : r.meesho_count}
                  {r.linked ? ' · your stock ' + r.app_stock + (r.will_change ? ' → will be filled' : ' · same') : ' · not linked'}
                </div>
              ))}
              <div className='row' style={{ marginTop: 8 }}>
                <select value={pick[g.meesho_product_id] || g.linked_product_id || ''} onChange={(e) => setPick({ ...pick, [g.meesho_product_id]: e.target.value })}>
                  <option value=''>Link to my product...</option>
                  {pv.app_products.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.sku}) {p.sizes.join('/')}</option>)}
                </select>
                <button className='btn small' disabled={!pick[g.meesho_product_id]} onClick={() => doLink(g)}>Link</button>
                {g.linked_product_id && <button className='btn secondary small' onClick={() => doUnlink(g)}>Unlink</button>}
              </div>
            </div>
          ))}
          <button className='btn' disabled={!!busy || pv.will_change === 0} onClick={download}>
            {pv.will_change === 0 ? 'Nothing to fill yet' : 'Download filled file (' + pv.will_change + ' row(s))'}
          </button>
        </>
      )}
    </div>
  );
}
