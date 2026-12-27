'use client';

import { useEffect, useState } from 'react';
import { supabase } from '../lib/supabase';
import { categoryLabel } from '../lib/categories';

export default function ProductList({ statuses, refreshKey, onChanged, onOpen }) {
  const [items, setItems] = useState([]);
  const [thumbs, setThumbs] = useState({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const key = statuses.join(',');

  useEffect(() => {
    let cancelled = false;
    async function load() {
      setLoading(true);
      setError('');
      const { data, error: err } = await supabase
        .from('products')
        .select('id,label,category,status,error_message,created_at,product_images(storage_path,kind,is_main)')
        .in('status', statuses)
        .order('created_at', { ascending: false });
      if (cancelled) return;
      if (err) {
        setError(err.message);
        setLoading(false);
        return;
      }
      const list = data || [];
      setItems(list);
      const paths = list.map((p) => pick(p)).filter(Boolean);
      if (paths.length > 0) {
        const { data: signed } = await supabase.storage
          .from('product-photos')
          .createSignedUrls(paths, 3600);
        if (!cancelled && signed) {
          const map = {};
          signed.forEach((s) => { if (s.signedUrl) map[s.path] = s.signedUrl; });
          setThumbs(map);
        }
      }
      setLoading(false);
    }
    load();
    return () => { cancelled = true; };
  }, [key, refreshKey]);

  // Show the finished main image if there is one, otherwise the first original.
  function pick(p) {
    const imgs = p.product_images || [];
    const main = imgs.find((i) => i.kind === 'processed' && i.is_main);
    const first = imgs.find((i) => i.kind === 'original') || imgs[0];
    const chosen = main || first;
    return chosen ? chosen.storage_path : null;
  }

  async function remove(p) {
    if (!confirm('Delete this product and its photos?')) return;
    const paths = (p.product_images || []).map((i) => i.storage_path);
    if (paths.length > 0) await supabase.storage.from('product-photos').remove(paths);
    await supabase.from('products').delete().eq('id', p.id);
    onChanged();
  }

  if (loading) return <p className='muted'>Loading...</p>;
  if (error) return <div className='error'>{error}</div>;
  if (items.length === 0) return <p className='muted'>Nothing here yet.</p>;

  return (
    <div>
      {items.map((p) => {
        const url = thumbs[pick(p)];
        const originals = (p.product_images || []).filter((i) => i.kind === 'original').length;
        return (
          <div className='card' key={p.id}>
            <div className='row'>
              <div className='row grow' style={{ cursor: 'pointer' }} onClick={() => onOpen(p.id)}>
                {url ? <img className='thumb' src={url} alt='' /> : <div className='ph' />}
                <div className='grow'>
                  <div className='title'>{p.label || 'Untitled product'}</div>
                  <div className='muted'>
                    {categoryLabel(p.category)} · {originals} photo(s)
                  </div>
                  <div className='muted'>{new Date(p.created_at).toLocaleString('en-IN')}</div>
                  <span className={'badge ' + p.status}>{p.status}</span>
                  {p.error_message && <div className='error'>{p.error_message}</div>}
                </div>
              </div>
              <button className='btn secondary small' onClick={() => remove(p)}>Delete</button>
            </div>
          </div>
        );
      })}
    </div>
  );
}
