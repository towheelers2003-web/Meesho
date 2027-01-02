'use client';

import { useEffect, useState } from 'react';
import { SIZES } from '../lib/attributes';
import { loadSettings, saveSettings } from '../lib/catalog';
import { downloadBackup } from '../lib/api';

export default function Settings({ onBack }) {
  const [s, setS] = useState(null);
  const [msg, setMsg] = useState('');
  const [error, setError] = useState('');
  const [backing, setBacking] = useState(false);

  useEffect(() => {
    loadSettings().then(setS).catch((e) => setError(e.message));
  }, []);

  if (!s) {
    return (
      <div>
        <button className='btn secondary small' onClick={onBack}>← Back</button>
        {error ? <div className='error'>{error}</div> : <p className='muted'>Loading...</p>}
      </div>
    );
  }

  const set = (k, v) => { setS({ ...s, [k]: v }); setMsg(''); };
  const toggle = (size) => set('default_sizes', s.default_sizes.includes(size) ? s.default_sizes.filter((x) => x !== size) : [...s.default_sizes, size]);
  const val = (v) => (v === null || v === undefined ? '' : v);

  async function backup() {
    setError(''); setMsg(''); setBacking(true);
    try { await downloadBackup(); setMsg('Backup downloaded. Keep it somewhere safe (Files app or Drive).'); } catch (e) { setError('Backup failed: ' + e.message); }
    setBacking(false);
  }

  async function save() {
    setError('');
    try {
      await saveSettings(s);
      setS(await loadSettings());
      setMsg('Saved.');
    } catch (e) { setError('Could not save: ' + e.message); }
  }

  return (
    <div>
      <button className='btn secondary small' onClick={onBack}>← Back</button>
      <h2 style={{ margin: '12px 0' }}>Settings</h2>
      <p className='muted'>These only pre-fill new catalogs. You can change everything per product. Leave a box empty if you do not know the value.</p>
      {error && <div className='error'>{error}</div>}
      {msg && <div className='okbox'>{msg}</div>}

      <div className='card'>
        <h2>Backup</h2>
        <p className='muted'>
          One zip with all your data as Excel-readable CSV files (products, orders, returns, payments, expenses, stock history).
          Photos are not inside; the file lists where they are stored. Do this once a month. The app has no restore button: the zip is your safe copy.
        </p>
        <button className='btn' disabled={backing} onClick={backup}>{backing ? 'Preparing…' : 'Download backup'}</button>
      </div>

      <div className='card'>
        <h2>Business</h2>
        <div className='field'><label>Business name</label><input value={val(s.business_name)} onChange={(e) => set('business_name', e.target.value)} /></div>
        <div className='field'><label>GSTIN (optional)</label><input value={val(s.gstin)} onChange={(e) => set('gstin', e.target.value)} /></div>
      </div>

      <div className='card'>
        <h2>Sizes I usually stock</h2>
        <p className='muted'>Only a shortcut button in each product. No size is ever added for you.</p>
        <div className='chips'>
          {SIZES.map((z) => <button key={z} className={'chip' + (s.default_sizes.includes(z) ? ' active' : '')} onClick={() => toggle(z)}>{z}</button>)}
        </div>
        <div className='field'><label>Starting stock for a new size</label>
          <input type='number' inputMode='numeric' min='0' value={val(s.default_stock)} onChange={(e) => set('default_stock', e.target.value)} /></div>
      </div>

      <div className='card'>
        <h2>Pricing defaults</h2>
        <div className='field'><label>Packaging cost per piece (₹)</label><input type='number' inputMode='decimal' value={val(s.packaging_cost)} onChange={(e) => set('packaging_cost', e.target.value)} /></div>
        <div className='row'>
          <div className='field grow'><label>Desired profit</label><input type='number' inputMode='decimal' value={val(s.profit_value)} onChange={(e) => set('profit_value', e.target.value)} /></div>
          <div className='field'><label>in</label>
            <select value={s.profit_type} onChange={(e) => set('profit_type', e.target.value)}>
              <option value='amount'>₹ amount</option><option value='percent'>% of cost</option></select></div>
        </div>
        <div className='field'><label>Marketplace charge (%) from your Meesho statement</label><input type='number' inputMode='decimal' value={val(s.fee_percent)} onChange={(e) => set('fee_percent', e.target.value)} /></div>
        <div className='field'><label>Fixed charge per order (₹)</label><input type='number' inputMode='decimal' value={val(s.fee_fixed)} onChange={(e) => set('fee_fixed', e.target.value)} /></div>
      </div>

      <div className='card'>
        <h2>Title length</h2>
        <div className='field'><label>Maximum title characters (30 to 250)</label>
          <input type='number' inputMode='numeric' value={val(s.title_max_len)} onChange={(e) => set('title_max_len', e.target.value)} />
          <p className='muted'>100 is a safe starting value. Check Meesho's current limit for your category and change it here.</p></div>
      </div>

      <button className='btn' onClick={save}>Save settings</button>
    </div>
  );
}
