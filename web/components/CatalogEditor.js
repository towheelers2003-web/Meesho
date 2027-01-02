'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import { supabase } from '../lib/supabase';
import { identifyProduct, wakeApi } from '../lib/api';
import { CATEGORIES } from '../lib/categories';
import { SIZES, buildDescription, buildTitle, fieldsFor, missingInfo, variantSku } from '../lib/attributes';
import { checkPrice, suggestPrice } from '../lib/pricing';
import { loadCatalog, loadSettings, resolveCategory, saveCatalog, setReady } from '../lib/catalog';

const BUCKET = 'product-photos';
const rupee = (n) => '₹' + (Math.round(n * 100) / 100);

export default function CatalogEditor({ productId, onBack, onChanged }) {
  const [data, setData] = useState(null);
  const [settings, setSettings] = useState(null);
  const [form, setForm] = useState(null);
  const [urls, setUrls] = useState({});
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const [note, setNote] = useState('');
  const [suggestion, setSuggestion] = useState(null);

  const init = useCallback((d, s) => {
    const attrs = {};
    Object.values(d.attrRows).forEach((r) => {
      attrs[r.key] = { value: r.value, source: r.source, confirmed: r.confirmed, confidence: r.confidence };
    });
    // Prices start from YOUR saved settings only when this product has no pricing yet.
    const fresh = !d.pricing.product_id;
    const pr = d.pricing;
    setForm({
      title: d.product.title || '',
      description: d.product.description || '',
      hsn_code: d.product.hsn_code || '',
      gst_percent: d.product.gst_percent === null || d.product.gst_percent === undefined ? '' : String(d.product.gst_percent),
      attrs,
      variants: d.variants.map((v) => ({ size: v.size, stock: String(v.stock) })),
      pricing: {
        purchase_cost: pr.purchase_cost ?? '',
        packaging_cost: pr.packaging_cost ?? (fresh && s.packaging_cost !== null ? s.packaging_cost : ''),
        profit_type: pr.profit_type || (fresh ? s.profit_type : 'amount'),
        profit_value: pr.profit_value ?? (fresh && s.profit_value !== null ? s.profit_value : ''),
        fee_percent: pr.fee_percent ?? (fresh && s.fee_percent !== null ? s.fee_percent : ''),
        fee_fixed: pr.fee_fixed ?? (fresh && s.fee_fixed !== null ? s.fee_fixed : ''),
        mrp: pr.mrp ?? '',
        selling_price: pr.selling_price ?? '',
      },
    });
    setDirty(false);
  }, []);

  const load = useCallback(async () => {
    try {
      const [d, s] = await Promise.all([loadCatalog(productId), loadSettings()]);
      setData(d);
      setSettings(s);
      init(d, s);
    } catch (e) { setError(e.message); }
  }, [productId, init]);

  useEffect(() => { load(); wakeApi(); }, [load]);

  const photos = useMemo(() => {
    if (!data) return [];
    const proc = data.images.filter((i) => i.kind === 'processed').sort((a, b) => (b.is_main ? 1 : 0) - (a.is_main ? 1 : 0));
    return proc.length ? proc : data.images.filter((i) => i.kind === 'original');
  }, [data]);
  const hasProcessed = !!data && data.images.some((i) => i.kind === 'processed');
  const photoKey = photos.map((p) => p.storage_path).join('|');
  useEffect(() => {
    if (!photos.length) return;
    supabase.storage.from(BUCKET).createSignedUrls(photos.map((p) => p.storage_path), 3600).then(({ data: d }) => {
      const m = {};
      (d || []).forEach((s) => { if (s.signedUrl) m[s.path] = s.signedUrl; });
      setUrls(m);
    });
  }, [photoKey]);

  if (!data || !form || !settings) {
    return (
      <div>
        <button className='btn secondary small' onClick={onBack}>← Back</button>
        {error ? <div className='error'>{error}</div> : <p className='muted'>Loading...</p>}
      </div>
    );
  }

  const product = data.product;
  const fields = fieldsFor(product.category);
  const plain = {};
  Object.entries(form.attrs).forEach(([k, a]) => { plain[k] = a.value; });
  const sizesList = form.variants.map((v) => v.size);
  const attrRows = {};
  Object.entries(form.attrs).forEach(([k, a]) => { attrRows[k] = { key: k, ...a }; });
  const live = { ...product, title: form.title, description: form.description, hsn_code: form.hsn_code, gst_percent: form.gst_percent };
  const warnings = missingInfo({ product: live, attrRows, variants: form.variants, pricing: form.pricing, hasProcessedImage: hasProcessed });
  const blockers = warnings.filter((w) => w.level === 'block');
  const pc = checkPrice({
    mrp: form.pricing.mrp, selling: form.pricing.selling_price, purchase: form.pricing.purchase_cost,
    packaging: form.pricing.packaging_cost, feePercent: form.pricing.fee_percent, feeFixed: form.pricing.fee_fixed,
  });

  const edit = (patch) => { setForm({ ...form, ...patch }); setDirty(true); };
  const setAttr = (key, value) => edit({ attrs: { ...form.attrs, [key]: { value, source: 'user', confirmed: true } } });
  const confirmAttr = (key) => edit({ attrs: { ...form.attrs, [key]: { ...form.attrs[key], confirmed: true } } });
  const confirmAll = () => {
    const a = {};
    Object.entries(form.attrs).forEach(([k, v]) => { a[k] = v.source === 'ai' ? { ...v, confirmed: true } : v; });
    edit({ attrs: a });
  };
  const setPrice = (k, v) => edit({ pricing: { ...form.pricing, [k]: v } });

  function toggleSize(size) {
    if (sizesList.includes(size)) edit({ variants: form.variants.filter((v) => v.size !== size) });
    else edit({ variants: [...form.variants, { size, stock: String(settings.default_stock || 0) }] });
  }
  function useMySizes() {
    const add = (settings.default_sizes || []).filter((s) => !sizesList.includes(s));
    edit({ variants: [...form.variants, ...add.map((size) => ({ size, stock: String(settings.default_stock || 0) }))] });
  }
  function setStock(size, stock) {
    edit({ variants: form.variants.map((v) => (v.size === size ? { ...v, stock } : v)) });
  }

  function genTitle() {
    const t = buildTitle(product.category, plain, settings.title_max_len || 100);
    if (!t) { setError('Pick the product type and colour first, then generate the title.'); return; }
    setError('');
    edit({ title: t });
  }
  function genDescription() {
    edit({ description: buildDescription(product.category, plain, sizesList) });
  }

  async function runIdentify() {
    setError(''); setNote(''); setBusy('identify');
    try {
      if (dirty) await saveCatalog(product, form);
      const r = await identifyProduct(productId, fields);
      await load();
      setNote(r.saved + ' AI suggestion(s) added. Please check each one before saving as ready.');
    } catch (e) {
      setError(e.message + (/Failed to fetch/i.test(e.message) ? ' (the free server may be waking up; wait a minute and try again)' : ''));
    }
    setBusy('');
  }

  async function save() {
    setError(''); setNote(''); setBusy('save');
    try {
      const sku = await saveCatalog(product, form);
      await load();
      setNote('Saved. SKU ' + sku + '.');
      onChanged();
    } catch (e) { setError('Could not save: ' + e.message); }
    setBusy('');
  }

  async function markReady() {
    setError(''); setNote(''); setBusy('ready');
    try {
      if (dirty || !product.sku) await saveCatalog(product, form);
      const fresh = await loadCatalog(productId);
      const left = missingInfo({ product: fresh.product, attrRows: fresh.attrRows, variants: fresh.variants, pricing: fresh.pricing, hasProcessedImage: hasProcessed })
        .filter((w) => w.level === 'block');
      if (left.length) { await load(); setError('Not ready yet: ' + left.map((w) => w.text).join(' ')); }
      else { await setReady(productId, true); await load(); setNote('Marked ready. Everything above was saved.'); onChanged(); }
    } catch (e) { setError(e.message); }
    setBusy('');
  }

  async function chooseCategory(chosen) {
    setError(''); setBusy('cat');
    try {
      if (dirty) await saveCatalog(product, form);
      await resolveCategory(product, chosen);
      await load();
      onChanged();
    } catch (e) { setError(e.message); }
    setBusy('');
  }

  function runSuggest() {
    const p = form.pricing;
    setSuggestion(suggestPrice({
      purchase: p.purchase_cost, packaging: p.packaging_cost, profitType: p.profit_type,
      profitValue: p.profit_value, feePercent: p.fee_percent, feeFixed: p.fee_fixed,
    }));
  }

  const catLabel = (id) => (CATEGORIES.find((c) => c.id === id) || { label: id }).label;
  const disagree = product.ai_category && product.ai_category !== product.category && !product.category_confirmed;
  const unsure = product.ai_question && !product.category_confirmed;
  const unconfirmedCount = Object.values(form.attrs).filter((a) => a.source === 'ai' && !a.confirmed).length;

  return (
    <div>
      <button className='btn secondary small' onClick={onBack}>← Back</button>
      <h2 style={{ margin: '12px 0 4px' }}>Catalog preview</h2>
      <span className={'badge ' + (product.catalog_status === 'ready' ? 'completed' : 'queued')}>{product.catalog_status}</span>
      {dirty && <span className='badge review' style={{ marginLeft: 6 }}>unsaved changes</span>}

      {photos.length > 0 ? (
        <div className='strip'>
          {photos.map((p) => (urls[p.storage_path] ? <img key={p.id} src={urls[p.storage_path]} alt={p.view} /> : <div key={p.id} className='emptybox'>...</div>))}
        </div>
      ) : <div className='emptybox' style={{ margin: '12px 0' }}>No photos yet</div>}
      {!hasProcessed && photos.length > 0 && <p className='muted'>These are your original photos. Process them from the photo screen for the final catalog.</p>}

      {error && <div className='error'>{error}</div>}
      {note && <div className='okbox'>{note}</div>}

      <div className='card'>
        <h2>Category</h2>
        <p style={{ margin: '0 0 8px' }}><b>{catLabel(product.category)}</b>{product.sku ? ' · SKU ' + product.sku : ' · SKU not generated yet'}</p>
        {product.ai_category && (
          <p className='muted'>
            AI sees: {catLabel(product.ai_category)} ({Math.round((product.ai_category_confidence || 0) * 100)}% sure)
          </p>
        )}
        {(disagree || unsure) && (
          <div className='warnbox'>
            <p style={{ margin: '0 0 8px' }}>{product.ai_question || 'The AI thinks this may be a different category. Which one is right?'}</p>
            <div className='row' style={{ flexWrap: 'wrap' }}>
              <button className='btn small' disabled={!!busy} onClick={() => chooseCategory(product.category)}>Keep {catLabel(product.category)}</button>
              {disagree && <button className='btn secondary small' disabled={!!busy} onClick={() => chooseCategory(product.ai_category)}>Use {catLabel(product.ai_category)}</button>}
            </div>
            {product.sku && <p className='muted'>The SKU keeps its first prefix even if the category changes.</p>}
          </div>
        )}
        <button className='btn secondary' style={{ marginBottom: 0 }} disabled={!!busy || !photos.length || !product.category} onClick={runIdentify}>
          {busy === 'identify' ? 'AI is looking at the photos...' : '✨ Identify from photos (AI)'}
        </button>
        <p className='muted'>The AI only suggests visible things such as colour, pattern and sleeve. It never fills fabric, care, HSN, GST, sizes or prices.</p>
      </div>

      <div className='card'>
        <div className='row'>
          <h2 className='grow' style={{ margin: 0 }}>Attributes</h2>
          {unconfirmedCount > 0 && <button className='btn small' onClick={confirmAll}>Confirm all AI ({unconfirmedCount})</button>}
        </div>
        {fields.map((f) => {
          const a = form.attrs[f.key];
          const value = a ? a.value : '';
          const aiPending = a && a.source === 'ai' && !a.confirmed;
          return (
            <div key={f.key} className={'field' + (aiPending ? ' pending' : '')}>
              <label>
                {f.label}
                {aiPending && <span className='tag'>AI {Math.round((a.confidence || 0) * 100)}%</span>}
              </label>
              {f.type === 'select' ? (
                <select value={value} onChange={(e) => setAttr(f.key, e.target.value)}>
                  <option value=''>Not set</option>
                  {value && !f.options.includes(value) && <option value={value}>{value}</option>}
                  {f.options.map((o) => <option key={o} value={o}>{o}</option>)}
                </select>
              ) : f.type === 'longtext' ? (
                <textarea rows={3} value={value} placeholder={f.hint} onChange={(e) => setAttr(f.key, e.target.value)} />
              ) : (
                <input value={value} placeholder={f.hint} onChange={(e) => setAttr(f.key, e.target.value)} />
              )}
              {aiPending && <button className='btn secondary small' onClick={() => confirmAttr(f.key)}>✓ Looks right</button>}
            </div>
          );
        })}
      </div>

      <div className='card'>
        <h2>Title</h2>
        <textarea rows={2} value={form.title} onChange={(e) => edit({ title: e.target.value })} placeholder='Title for the marketplace' />
        <p className='muted'>{form.title.length} / {settings.title_max_len || 100} characters (change the limit in Settings; check Meesho's current limit).</p>
        <button className='btn secondary small' onClick={genTitle}>Generate from details</button>
        <h2 style={{ marginTop: 16 }}>Description</h2>
        <textarea rows={10} value={form.description} onChange={(e) => edit({ description: e.target.value })} placeholder='Description' />
        <button className='btn secondary small' onClick={genDescription}>Generate from details</button>
      </div>

      <div className='card'>
        <h2>Sizes and stock</h2>
        <p className='muted'>Tick only the sizes you really have. Each size gets its own SKU.</p>
        <div className='chips'>
          {SIZES.map((s) => (
            <button key={s} className={'chip' + (sizesList.includes(s) ? ' active' : '')} onClick={() => toggleSize(s)}>{s}</button>
          ))}
        </div>
        {(settings.default_sizes || []).length > 0 && (
          <button className='btn secondary small' onClick={useMySizes}>Add my usual sizes ({settings.default_sizes.join(', ')})</button>
        )}
        {form.variants.map((v) => (
          <div className='row varrow' key={v.size}>
            <b style={{ width: 70 }}>{v.size}</b>
            <input type='number' inputMode='numeric' min='0' value={v.stock} onChange={(e) => setStock(v.size, e.target.value)} />
            <span className='muted grow'>{product.sku ? variantSku(product.sku, v.size) : 'SKU after first save'}</span>
          </div>
        ))}
      </div>

      <div className='card'>
        <h2>Price</h2>
        <p className='muted'>Enter your own numbers. Nothing here is assumed: if you leave charges empty, none are included.</p>
        {[['purchase_cost', 'Purchase cost (₹)'], ['packaging_cost', 'Packaging cost (₹)']].map(([k, label]) => (
          <div className='field' key={k}><label>{label}</label>
            <input type='number' inputMode='decimal' value={form.pricing[k]} onChange={(e) => setPrice(k, e.target.value)} /></div>
        ))}
        <div className='row'>
          <div className='field grow'><label>Desired profit</label>
            <input type='number' inputMode='decimal' value={form.pricing.profit_value} onChange={(e) => setPrice('profit_value', e.target.value)} /></div>
          <div className='field'><label>in</label>
            <select value={form.pricing.profit_type} onChange={(e) => setPrice('profit_type', e.target.value)}>
              <option value='amount'>₹ amount</option><option value='percent'>% of cost</option></select></div>
        </div>
        <div className='row'>
          <div className='field grow'><label>Marketplace charge (%)</label>
            <input type='number' inputMode='decimal' value={form.pricing.fee_percent} onChange={(e) => setPrice('fee_percent', e.target.value)} /></div>
          <div className='field grow'><label>Fixed charge (₹)</label>
            <input type='number' inputMode='decimal' value={form.pricing.fee_fixed} onChange={(e) => setPrice('fee_fixed', e.target.value)} /></div>
        </div>
        <button className='btn secondary small' onClick={runSuggest}>Suggest a selling price</button>
        {suggestion && (suggestion.ok ? (
          <div className='okbox'>
            Suggested: <b>{rupee(suggestion.suggested)}</b> (cost {rupee(suggestion.base)} + profit {rupee(suggestion.profitAmount)}).
            {suggestion.notes.map((n) => <div key={n} className='muted'>{n}</div>)}
            <button className='btn small' style={{ marginTop: 8 }} onClick={() => setPrice('selling_price', String(suggestion.suggested))}>Use as selling price</button>
          </div>
        ) : (
          <div className='warnbox'>{suggestion.error || 'Please enter: ' + suggestion.missing.join(' and ') + '.'}</div>
        ))}
        <div className='row' style={{ marginTop: 12 }}>
          <div className='field grow'><label>MRP (₹)</label>
            <input type='number' inputMode='decimal' value={form.pricing.mrp} onChange={(e) => setPrice('mrp', e.target.value)} /></div>
          <div className='field grow'><label>Selling price (₹)</label>
            <input type='number' inputMode='decimal' value={form.pricing.selling_price} onChange={(e) => setPrice('selling_price', e.target.value)} /></div>
        </div>
        {pc.ok && (
          <p className='muted'>
            With these numbers you earn {rupee(pc.profit)} per piece{pc.discount !== null ? ' · ' + pc.discount + '% below MRP' : ''}.
          </p>
        )}
        {pc.warnings.filter((w) => pc.ok).map((w) => <div key={w} className='warnbox'>{w}</div>)}
      </div>

      <div className='card'>
        <h2>Tax details (optional)</h2>
        <p className='muted'>Optional. You can leave these empty. Never guessed.</p>
        <div className='row'>
          <div className='field grow'><label>HSN code (optional)</label>
            <input value={form.hsn_code} onChange={(e) => edit({ hsn_code: e.target.value })} /></div>
          <div className='field grow'><label>GST % (optional)</label>
            <input type='number' inputMode='decimal' value={form.gst_percent} onChange={(e) => edit({ gst_percent: e.target.value })} /></div>
        </div>
      </div>

      <div className='card'>
        <h2>Missing information</h2>
        {warnings.length === 0 ? <p>✅ Nothing missing.</p> : warnings.map((w, i) => (
          <div key={i} className={w.level === 'block' ? 'errline' : 'warnline'}>{w.level === 'block' ? '❌ ' : '⚠️ '}{w.text}</div>
        ))}
      </div>

      <div className='card'>
        <button className='btn' disabled={!!busy || !dirty} onClick={save}>{busy === 'save' ? 'Saving...' : 'Save changes'}</button>
        <button className='btn secondary' style={{ marginBottom: 0 }} disabled={!!busy || product.catalog_status === 'ready' && !dirty} onClick={markReady}>
          {busy === 'ready' ? 'Checking...' : blockers.length ? 'Mark ready (' + blockers.length + ' problem(s) left)' : 'Mark catalog ready'}
        </button>
        {data.events.length > 0 && (
          <details style={{ marginTop: 12 }}>
            <summary className='muted'>History ({data.events.length})</summary>
            {data.events.slice(0, 15).map((e) => (
              <div key={e.id} className='muted'>{new Date(e.created_at).toLocaleString()} · {e.event.replace(/_/g, ' ')}</div>
            ))}
          </details>
        )}
      </div>
    </div>
  );
}
