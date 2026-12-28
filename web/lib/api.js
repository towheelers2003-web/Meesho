import { supabase } from './supabase';

const API = process.env.NEXT_PUBLIC_API_URL;

async function token() {
  const { data } = await supabase.auth.getSession();
  return data.session ? data.session.access_token : null;
}

// Free servers go to sleep when idle. Calling /health early wakes it up.
export async function wakeApi() {
  if (!API) return;
  try { await fetch(API + '/health'); } catch (e) { /* ignore */ }
}

export async function startProcessing(productId, imageIds) {
  if (!API) throw new Error('NEXT_PUBLIC_API_URL is not set in Vercel');
  const t = await token();
  if (!t) throw new Error('Please sign in again');
  const res = await fetch(API + '/process', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + t },
    body: JSON.stringify({ product_id: productId, image_ids: imageIds || null }),
  });
  if (!res.ok) {
    let msg = 'Server error ' + res.status;
    try {
      const j = await res.json();
      if (j.detail) msg = j.detail;
    } catch (e) { /* ignore */ }
    throw new Error(msg);
  }
  return res.json();
}

// Asks the server to look at the photos and suggest category and attributes.
export async function identifyProduct(productId, fields) {
  if (!API) throw new Error('NEXT_PUBLIC_API_URL is not set in Vercel');
  const t = await token();
  if (!t) throw new Error('Please sign in again');
  const res = await fetch(API + '/identify', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + t },
    body: JSON.stringify({
      product_id: productId,
      fields: fields.map((f) => ({ key: f.key, label: f.label, options: f.options || [], ai: !!f.ai })),
    }),
  });
  if (!res.ok) {
    let msg = 'Server error ' + res.status;
    try {
      const j = await res.json();
      if (j.detail) msg = j.detail;
    } catch (e) { /* ignore */ }
    throw new Error(msg);
  }
  return res.json();
}

async function postJson(path, body) {
  if (!API) throw new Error('NEXT_PUBLIC_API_URL is not set in Vercel');
  const t = await token();
  if (!t) throw new Error('Please sign in again');
  const res = await fetch(API + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + t },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    let msg = 'Server error ' + res.status;
    try {
      const j = await res.json();
      if (j.detail) msg = j.detail;
    } catch (e) { /* ignore */ }
    throw new Error(msg);
  }
  return res.json();
}

// The seller's own official Meesho template, already uploaded to private storage.
export function inspectTemplate(category, storagePath, originalName, sheet) {
  return postJson('/templates/inspect', { category, storage_path: storagePath, original_name: originalName, sheet: sheet || null });
}

export function generateCatalog(category, productIds, imageMode) {
  return postJson('/catalog/generate', { category, product_ids: productIds, image_mode: imageMode || 'signed_url' });
}
