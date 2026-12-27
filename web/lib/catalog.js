import { supabase } from './supabase';
import { fieldsFor, variantSku } from './attributes';

const num = (v) => (v === '' || v === null || v === undefined || isNaN(Number(v)) ? null : Number(v));

export const DEFAULT_SETTINGS = {
  business_name: '', gstin: '', default_sizes: [], default_stock: 0,
  packaging_cost: null, fee_percent: null, fee_fixed: null,
  profit_type: 'amount', profit_value: null, title_max_len: 100,
};

function must(res) {
  if (res.error) throw new Error(res.error.message);
  return res.data;
}

export async function loadSettings() {
  const row = must(await supabase.from('seller_settings').select('*').maybeSingle());
  return { ...DEFAULT_SETTINGS, ...(row || {}) };
}

export async function saveSettings(s) {
  const row = {
    business_name: s.business_name || null,
    gstin: s.gstin || null,
    default_sizes: s.default_sizes || [],
    default_stock: Math.max(0, parseInt(s.default_stock, 10) || 0),
    packaging_cost: num(s.packaging_cost),
    fee_percent: num(s.fee_percent),
    fee_fixed: num(s.fee_fixed),
    profit_type: s.profit_type === 'percent' ? 'percent' : 'amount',
    profit_value: num(s.profit_value),
    title_max_len: Math.min(250, Math.max(30, parseInt(s.title_max_len, 10) || 100)),
  };
  const { data: u } = await supabase.auth.getUser();
  must(await supabase.from('seller_settings').upsert({ ...row, user_id: u.user.id }, { onConflict: 'user_id' }));
}

// Everything the catalog screen needs, read fresh from the database.
export async function loadCatalog(productId) {
  const product = must(await supabase.from('products').select('*').eq('id', productId).single());
  const attrs = must(await supabase.from('product_attributes').select('*').eq('product_id', productId)) || [];
  const variants = must(await supabase.from('product_variants').select('*').eq('product_id', productId).order('created_at', { ascending: true })) || [];
  const pricing = must(await supabase.from('product_pricing').select('*').eq('product_id', productId).maybeSingle());
  const images = must(await supabase.from('product_images').select('*').eq('product_id', productId).order('created_at', { ascending: true })) || [];
  const events = must(await supabase.from('product_events').select('*').eq('product_id', productId).order('created_at', { ascending: false })) || [];
  const attrRows = {};
  attrs.forEach((a) => { attrRows[a.key] = a; });
  return { product, attrRows, variants, pricing: pricing || {}, images, events };
}

export async function logEvent(productId, event, detail) {
  await supabase.from('product_events').insert({ product_id: productId, event, detail: detail || null });
}

// The SKU is made by the database (one counter per user, category and year), so two
// products can never get the same number, even if you tap twice.
export async function ensureSku(product) {
  if (product.sku) return product.sku;
  const fresh = must(await supabase.from('products').select('sku').eq('id', product.id).single());
  if (fresh && fresh.sku) { product.sku = fresh.sku; return fresh.sku; }
  if (!product.category) throw new Error('Choose a category first.');
  const sku = must(await supabase.rpc('next_product_sku', { p_category: product.category }));
  must(await supabase.from('products').update({ sku }).eq('id', product.id));
  product.sku = sku;
  return sku;
}

// Saves the whole catalog. `form` = { title, description, hsn_code, gst_percent, attrs, variants, pricing, ready }
// attrs: { key: { value, source, confirmed, confidence } }   variants: [{ size, stock }]
export async function saveCatalog(product, form) {
  const id = product.id;
  const sku = await ensureSku(product);

  // attributes (only the fields of this category)
  const keys = fieldsFor(product.category).map((f) => f.key);
  for (const k of keys) {
    const a = form.attrs[k];
    const value = a && typeof a.value === 'string' ? a.value.trim() : '';
    if (!value) {
      must(await supabase.from('product_attributes').delete().eq('product_id', id).eq('key', k));
    } else {
      must(await supabase.from('product_attributes').upsert({
        product_id: id, key: k, value,
        source: a.source === 'ai' ? 'ai' : 'user',
        confidence: a.source === 'ai' && a.confidence !== undefined ? a.confidence : null,
        confirmed: !!a.confirmed,
      }, { onConflict: 'product_id,key' }));
    }
  }

  // variants: one row and one SKU per size the seller really has
  const existing = must(await supabase.from('product_variants').select('id,size').eq('product_id', id)) || [];
  const keep = new Set(form.variants.map((v) => v.size));
  for (const e of existing) {
    if (!keep.has(e.size)) must(await supabase.from('product_variants').delete().eq('id', e.id));
  }
  for (const v of form.variants) {
    must(await supabase.from('product_variants').upsert({
      product_id: id, size: v.size, sku: variantSku(sku, v.size),
      stock: Math.max(0, parseInt(v.stock, 10) || 0),
    }, { onConflict: 'product_id,size' }));
  }

  // pricing: only numbers the seller typed
  const p = form.pricing || {};
  must(await supabase.from('product_pricing').upsert({
    product_id: id,
    purchase_cost: num(p.purchase_cost), packaging_cost: num(p.packaging_cost),
    profit_type: p.profit_type === 'percent' ? 'percent' : 'amount', profit_value: num(p.profit_value),
    fee_percent: num(p.fee_percent), fee_fixed: num(p.fee_fixed),
    mrp: num(p.mrp), selling_price: num(p.selling_price),
  }, { onConflict: 'product_id' }));

  // product row. Any edit puts the catalog back to draft until you mark it ready again.
  const gst = num(form.gst_percent);
  must(await supabase.from('products').update({
    title: (form.title || '').trim() || null,
    description: (form.description || '').trim() || null,
    hsn_code: (form.hsn_code || '').trim() || null,
    gst_percent: gst,
    catalog_status: 'draft',
  }).eq('id', id));
  await logEvent(id, 'catalog_saved', { sizes: form.variants.map((v) => v.size) });
  return sku;
}

export async function setReady(productId, ready) {
  must(await supabase.from('products').update({ catalog_status: ready ? 'ready' : 'draft' }).eq('id', productId));
  await logEvent(productId, ready ? 'marked_ready' : 'marked_draft', null);
}

// The seller answers "which category is right?"
export async function resolveCategory(product, chosen) {
  must(await supabase.from('products').update({ category: chosen, category_confirmed: true, catalog_status: 'draft' }).eq('id', product.id));
  await logEvent(product.id, 'category_confirmed', { chosen, ai: product.ai_category, before: product.category });
}
