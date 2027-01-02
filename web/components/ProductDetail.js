'use client';

import { useCallback, useEffect, useRef, useState } from 'react';
import { supabase } from '../lib/supabase';
import { startProcessing, makeStyles, wakeApi } from '../lib/api';
import { syncProductStatus } from '../lib/status';
import { CATEGORIES, VIEWS } from '../lib/categories';

const BUCKET = 'product-photos';
const MARK = { pass: '✅', warn: '⚠️', fail: '❌' };
const STYLE_INFO = [
  ['banner', 'Title banner', 'Big front photo + title + details + front/back thumbnails'],
  ['infocard', 'Info card', 'Garment + fabric close-up + details panel'],
  ['multiview', 'Multi-view strip', 'Front, back and close-up side by side'],
  ['closeup', 'Close-up', 'Top part of the garment, zoomed'],
];
const STATE_TEXT = {
  pending: 'Not processed',
  processing: 'Processing...',
  done: 'Done',
  review: 'Needs your review',
  failed: 'Failed',
};

export default function ProductDetail({ productId, onBack, onChanged, onOpenCatalog }) {
  const [product, setProduct] = useState(null);
  const [images, setImages] = useState([]);
  const [urls, setUrls] = useState({});
  const [error, setError] = useState('');
  const [starting, setStarting] = useState(false);
  const [styleSel, setStyleSel] = useState({ banner: true, infocard: true, multiview: true, closeup: false });
  const [making, setMaking] = useState(false);
  const [styleMsg, setStyleMsg] = useState(null);
  const wasWorking = useRef(false);

  const load = useCallback(async () => {
    const { data: p, error: pe } = await supabase
      .from('products')
      .select('id,label,category,status,error_message')
      .eq('id', productId)
      .single();
    if (pe) { setError(pe.message); return; }
    const { data: imgs, error: ie } = await supabase
      .from('product_images')
      .select('*')
      .eq('product_id', productId)
      .order('created_at', { ascending: true });
    if (ie) { setError(ie.message); return; }
    setProduct(p);
    setImages(imgs || []);
  }, [productId]);

  useEffect(() => { load(); wakeApi(); }, [load]);

  const originals = images.filter((i) => i.kind === 'original');
  const processed = images.filter((i) => i.kind === 'processed');
  const styled = images.filter((i) => i.kind === 'styled');
  const working = originals.some((o) => o.proc_status === 'processing');
  const finished = originals.filter((o) => ['done', 'review', 'failed'].includes(o.proc_status)).length;

  // Check progress every 3 seconds while the server is working.
  useEffect(() => {
    if (!working) return undefined;
    const t = setInterval(load, 3000);
    return () => clearInterval(t);
  }, [working, load]);

  useEffect(() => {
    if (wasWorking.current && !working) onChanged();
    wasWorking.current = working;
  }, [working]);

  // Temporary links so the phone can show the private photos.
  const pathsKey = images.map((i) => i.storage_path).join('|');
  useEffect(() => {
    const paths = images.map((i) => i.storage_path);
    if (paths.length === 0) return;
    supabase.storage.from(BUCKET).createSignedUrls(paths, 3600).then(({ data }) => {
      if (!data) return;
      const m = {};
      data.forEach((s) => { if (s.signedUrl) m[s.path] = s.signedUrl; });
      setUrls(m);
    });
  }, [pathsKey]);

  async function run(ids) {
    if (!product.category) { setError('Choose a category first.'); return; }
    setError('');
    setStarting(true);
    try {
      await startProcessing(productId, ids);
      await load();
      onChanged();
    } catch (e) {
      setError('Could not start processing: ' + e.message + '. If the server was asleep, wait a minute and tap again.');
    }
    setStarting(false);
  }

  async function makeStyled() {
    const chosen = STYLE_INFO.map((x) => x[0]).filter((k) => styleSel[k]);
    if (chosen.length === 0) { setError('Choose at least one style.'); return; }
    setError(''); setStyleMsg(null); setMaking(true);
    try {
      const r = await makeStyles(productId, chosen);
      setStyleMsg(r);
      await load();
    } catch (e) {
      setError('Could not make style photos: ' + e.message + '. If the server was asleep, wait a minute and try again.');
    }
    setMaking(false);
  }

  async function setCategory(category) {
    await supabase.from('products').update({ category }).eq('id', productId);
    load();
  }

  async function setView(o, view) {
    await supabase.from('product_images').update({ view }).eq('id', o.id);
    load();
  }

  async function download(p) {
    const name = (product.label || 'product') + '-' + (p.style || p.view) + '.jpg';
    const { data, error: err } = await supabase.storage
      .from(BUCKET)
      .createSignedUrl(p.storage_path, 300, { download: name });
    if (err) { setError(err.message); return; }
    window.location.href = data.signedUrl;
  }

  async function deleteStyled(p) {
    if (!confirm('Delete this style photo? You can make it again.')) return;
    await supabase.storage.from(BUCKET).remove([p.storage_path]);
    await supabase.from('product_images').delete().eq('id', p.id);
    await load();
  }

  async function deleteProcessed(p) {
    if (!confirm('Delete this edited image? You can reprocess the original later.')) return;
    await supabase.storage.from(BUCKET).remove([p.storage_path]);
    await supabase.from('product_images').delete().eq('id', p.id);
    await supabase
      .from('product_images')
      .update({ proc_status: 'pending', qc: null, error_message: null })
      .eq('id', p.source_image_id);
    await syncProductStatus(productId);
    await load();
    onChanged();
  }

  async function approve(o) {
    await supabase
      .from('product_images')
      .update({ proc_status: 'done', error_message: null })
      .eq('id', o.id);
    await syncProductStatus(productId);
    await load();
    onChanged();
  }

  if (!product) {
    return (
      <div>
        <button className='btn secondary small' onClick={onBack}>← Back</button>
        {error ? <div className='error'>{error}</div> : <p className='muted'>Loading...</p>}
      </div>
    );
  }

  const unfinished = originals.filter((o) => ['pending', 'failed'].includes(o.proc_status)).map((o) => o.id);
  const pct = originals.length ? Math.round((finished / originals.length) * 100) : 0;

  return (
    <div>
      <button className='btn secondary small' onClick={onBack}>← Back</button>
      <h2 style={{ margin: '12px 0 4px' }}>{product.label || 'Untitled product'}</h2>
      <span className={'badge ' + product.status}>{product.status}</span>
      {product.error_message && <div className='error'>{product.error_message}</div>}

      <div className='card' style={{ marginTop: 12 }}>
        <select value={product.category || ''} onChange={(e) => setCategory(e.target.value)} disabled={working}>
          <option value=''>Choose category...</option>
          {CATEGORIES.map((c) => (
            <option key={c.id} value={c.id}>{c.label}</option>
          ))}
        </select>
        <p className='muted'>
          Tag each photo below as front, back, close-up or other angle. Only photos you supplied are
          processed. Nothing is invented.
        </p>
        {working && (
          <div>
            <div className='progress'><div style={{ width: pct + '%' }} /></div>
            <p className='muted'>Processing... {finished} of {originals.length} done</p>
          </div>
        )}
        <button
          className='btn'
          disabled={working || starting || unfinished.length === 0}
          onClick={() => run(unfinished)}
        >
          {starting ? 'Starting...' : 'Process ' + unfinished.length + ' unfinished photo(s)'}
        </button>
        <button
          className='btn secondary'
          style={{ marginBottom: 0 }}
          disabled={working || starting || originals.length === 0}
          onClick={() => run(null)}
        >
          Reprocess all photos
        </button>
      </div>

      <button className='btn' onClick={() => onOpenCatalog(productId)}>📝 Open catalog (title, sizes, price)</button>

      {error && <div className='error'>{error}</div>}

      <div className='card'>
        <h3>Style photos</h3>
        <div className='warnbox'>
          Made from <b>your own photos</b>: the garment is cut out and placed in a layout. Its design and colour are not redrawn.
          Text uses only details you entered or confirmed in the catalog. No model or props are drawn, so no AI image is created.
          Check Meesho&apos;s current image rules before using these, and keep the clean white photo as your main image.
        </div>
        {STYLE_INFO.map(([k, label, hint]) => (
          <label key={k} style={{ display: 'block', margin: '8px 0' }}>
            <input type='checkbox' checked={!!styleSel[k]} disabled={making} onChange={(e) => setStyleSel({ ...styleSel, [k]: e.target.checked })} />{' '}
            <b>{label}</b> <span className='muted'>{hint}</span>
          </label>
        ))}
        <p className='muted'>Needs a photo tagged FRONT. A BACK photo and your own CLOSE-UP photo are used if you tagged them.</p>
        <button className='btn' disabled={making || working || originals.length === 0} onClick={makeStyled}>
          {making ? 'Making photos… (up to a minute)' : 'Make style photos'}
        </button>
        {styleMsg && styleMsg.made.map((m) => m.notes.map((n, i) => <div className='warnbox' key={m.style + i}>{m.style}: {n}</div>))}
        <div className='pair' style={{ flexWrap: 'wrap' }}>
          {styled.map((p) => (
            <div key={p.id}>
              <div className='muted'>{(STYLE_INFO.find((x) => x[0] === p.style) || [null, p.style])[1]}</div>
              {urls[p.storage_path] && (
                <a href={urls[p.storage_path]} target='_blank' rel='noreferrer'><img src={urls[p.storage_path]} alt={p.style} /></a>
              )}
              <div className='row' style={{ marginTop: 6 }}>
                <button className='btn secondary small' onClick={() => download(p)}>Download</button>
                <button className='btn secondary small' onClick={() => deleteStyled(p)}>Delete</button>
              </div>
            </div>
          ))}
        </div>
      </div>

      {originals.map((o) => {
        const p = processed.find((x) => x.source_image_id === o.id);
        const qc = (p && p.qc) || o.qc;
        return (
          <div className='card' key={o.id}>
            <div className='row'>
              <select
                className='grow'
                value={o.view}
                disabled={working}
                onChange={(e) => setView(o, e.target.value)}
                style={{ marginBottom: 0 }}
              >
                {VIEWS.map((v) => (
                  <option key={v.id} value={v.id}>{v.label}</option>
                ))}
              </select>
              <span className={'badge ' + o.proc_status}>{STATE_TEXT[o.proc_status]}</span>
            </div>

            <div className='pair'>
              <div>
                <div className='muted'>Original</div>
                {urls[o.storage_path] && (
                  <a href={urls[o.storage_path]} target='_blank' rel='noreferrer'>
                    <img src={urls[o.storage_path]} alt='Original' />
                  </a>
                )}
              </div>
              <div>
                <div className='muted'>Edited {p && p.is_main ? '· Main image' : ''}</div>
                {p && urls[p.storage_path] ? (
                  <a href={urls[p.storage_path]} target='_blank' rel='noreferrer'>
                    <img src={urls[p.storage_path]} alt='Edited' className='edited' />
                  </a>
                ) : (
                  <div className='emptybox'>
                    {o.proc_status === 'processing' ? 'Working...' : 'Not ready'}
                  </div>
                )}
              </div>
            </div>

            {o.error_message && <div className='error'>{o.error_message}</div>}

            {qc && qc.checks && (
              <div className='qc'>
                {qc.checks.map((c, i) => (
                  <div key={i}>{MARK[c.status]} <b>{c.name}:</b> {c.detail}</div>
                ))}
              </div>
            )}

            <div className='row' style={{ marginTop: 10, flexWrap: 'wrap' }}>
              <button className='btn small' disabled={working || starting} onClick={() => run([o.id])}>
                {p ? 'Reprocess' : 'Process'}
              </button>
              {p && <button className='btn secondary small' onClick={() => download(p)}>Download</button>}
              {p && (
                <button className='btn secondary small' disabled={working} onClick={() => deleteProcessed(p)}>
                  Delete edited
                </button>
              )}
              {o.proc_status === 'review' && (
                <button className='btn secondary small' onClick={() => approve(o)}>Approve anyway</button>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
