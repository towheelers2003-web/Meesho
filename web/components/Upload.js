'use client';

import { useState } from 'react';
import { supabase } from '../lib/supabase';
import { CATEGORIES } from '../lib/categories';

const MAX_SIDE = 2000;
let nextId = 1;

async function shrink(file) {
  try {
    const bitmap = await createImageBitmap(file);
    const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
    const w = Math.round(bitmap.width * scale);
    const h = Math.round(bitmap.height * scale);
    const canvas = document.createElement('canvas');
    canvas.width = w;
    canvas.height = h;
    canvas.getContext('2d').drawImage(bitmap, 0, 0, w, h);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.92));
    return blob || file;
  } catch (e) {
    return file;
  }
}

export default function Upload({ onDone }) {
  const [groups, setGroups] = useState([{ id: 0, label: '', category: '', files: [] }]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [errors, setErrors] = useState([]);

  const addGroup = () =>
    setGroups((g) => [...g, { id: nextId++, label: '', category: '', files: [] }]);
  const removeGroup = (id) => setGroups((g) => (g.length > 1 ? g.filter((x) => x.id !== id) : g));
  const setField = (id, patch) =>
    setGroups((g) => g.map((x) => (x.id === id ? { ...x, ...patch } : x)));
  const addFiles = (id, picked) =>
    setGroups((g) => g.map((x) => (x.id === id ? { ...x, files: [...x.files, ...picked] } : x)));
  const removeFile = (id, index) =>
    setGroups((g) =>
      g.map((x) => (x.id === id ? { ...x, files: x.files.filter((_, i) => i !== index) } : x))
    );

  async function submit() {
    const ready = groups.filter((g) => g.files.length > 0);
    if (ready.length === 0) {
      setMessage('Add at least one photo.');
      return;
    }
    if (ready.some((g) => !g.category)) {
      setMessage('Choose a category for every product.');
      return;
    }
    setBusy(true);
    setErrors([]);
    setMessage('');
    const { data: userData } = await supabase.auth.getUser();
    const user = userData.user;
    const failed = [];
    let done = 0;

    for (const g of ready) {
      setMessage('Uploading product ' + (done + failed.length + 1) + ' of ' + ready.length + '...');
      let productId = null;
      try {
        const { data: product, error: pErr } = await supabase
          .from('products')
          .insert({ user_id: user.id, label: g.label.trim() || null, category: g.category, status: 'queued' })
          .select('id')
          .single();
        if (pErr) throw pErr;
        productId = product.id;

        for (let i = 0; i < g.files.length; i++) {
          const blob = await shrink(g.files[i]);
          const path = user.id + '/' + productId + '/' + Date.now() + '-' + i + '.jpg';
          const { error: uErr } = await supabase.storage
            .from('product-photos')
            .upload(path, blob, { contentType: blob.type || 'image/jpeg' });
          if (uErr) throw uErr;
          const { error: iErr } = await supabase.from('product_images').insert({
            user_id: user.id,
            product_id: productId,
            storage_path: path,
            kind: 'original',
            view: i === 0 ? 'front' : 'other',
          });
          if (iErr) throw iErr;
        }
        done++;
      } catch (err) {
        failed.push((g.label || 'Unnamed product') + ': ' + err.message);
        if (productId) {
          await supabase
            .from('products')
            .update({ status: 'failed', error_message: err.message })
            .eq('id', productId);
        }
      }
    }

    setGroups([{ id: nextId++, label: '', category: '', files: [] }]);
    setErrors(failed);
    setMessage(
      done > 0
        ? 'Uploaded ' + done + ' product(s). Open one under Catalogs to edit its photos.'
        : ''
    );
    setBusy(false);
    onDone();
  }

  return (
    <div>
      {groups.map((g, gi) => (
        <div className='card' key={g.id}>
          <div className='row'>
            <h2 className='grow'>Product {gi + 1}</h2>
            {groups.length > 1 && (
              <button className='btn secondary small' onClick={() => removeGroup(g.id)}>
                Remove
              </button>
            )}
          </div>
          <input
            type='text'
            placeholder='Name or note (optional)'
            value={g.label}
            onChange={(e) => setField(g.id, { label: e.target.value })}
          />
          <select
            value={g.category}
            onChange={(e) => setField(g.id, { category: e.target.value })}
          >
            <option value=''>Choose category...</option>
            {CATEGORIES.map((c) => (
              <option key={c.id} value={c.id}>{c.label}</option>
            ))}
          </select>

          <div className='thumbs'>
            {g.files.map((f, i) => (
              <div className='thumbwrap' key={i}>
                <img src={URL.createObjectURL(f)} alt='' />
                <button onClick={() => removeFile(g.id, i)}>x</button>
              </div>
            ))}
          </div>

          <label className='btn secondary' style={{ marginBottom: 0 }}>
            + Add photos
            <input
              type='file'
              accept='image/*'
              multiple
              style={{ display: 'none' }}
              onChange={(e) => {
                const picked = Array.from(e.target.files);
                e.target.value = '';
                addFiles(g.id, picked);
              }}
            />
          </label>
        </div>
      ))}

      <button className='btn secondary' onClick={addGroup} disabled={busy}>
        + Add another product
      </button>
      <button className='btn' onClick={submit} disabled={busy}>
        {busy ? 'Uploading...' : 'Upload to queue'}
      </button>

      {message && <p className='muted'>{message}</p>}
      {errors.map((e, i) => (
        <div className='error' key={i}>{e}</div>
      ))}
    </div>
  );
}
