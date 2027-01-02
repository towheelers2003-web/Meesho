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

// Phase 5: upload tracking. We never upload to Meesho for you; these calls only track your own steps.
export function queueUpload(category, productIds, imageMode) {
  return postJson('/uploads/queue', { category, product_ids: productIds, image_mode: imageMode || 'none' });
}

export function uploadAction(itemIds, action, meeshoRef, note) {
  return postJson('/uploads/action', { item_ids: itemIds, action, meesho_ref: meeshoRef || null, note: note || null });
}

export function importUploadResult(batchId, storagePath, originalName) {
  return postJson('/uploads/import-result', { batch_id: batchId, storage_path: storagePath, original_name: originalName || null });
}

// Phase 6: catalog status. Statuses are written by the seller; we do not read them from Meesho.
export function setCatalogStatus(productId, status, meeshoText, reason) {
  return postJson('/status/set', { product_id: productId, status, meesho_text: meeshoText || null, reason: reason || null });
}

export function checkCatalog(productId) {
  return postJson('/status/check', { product_id: productId });
}

export function suggestFix(productId) {
  return postJson('/status/suggest', { product_id: productId });
}

export async function getAlerts() {
  if (!API) throw new Error('NEXT_PUBLIC_API_URL is not set in Vercel');
  const t = await token();
  if (!t) throw new Error('Please sign in again');
  const res = await fetch(API + '/status/alerts', { headers: { Authorization: 'Bearer ' + t } });
  if (!res.ok) throw new Error('Server error ' + res.status);
  return res.json();
}

// Phase 7: inventory. All stock changes are made by one database function; these calls only ask for them.
export function moveStock(variantId, op, qty, reason) {
  return postJson('/inventory/move', { variant_id: variantId, op, qty, reason: reason || null });
}

export function setLowStock(variantId, lowStockAt) {
  return postJson('/inventory/threshold', { variant_id: variantId, low_stock_at: lowStockAt });
}

export function bulkStock(csvText, apply) {
  return postJson('/inventory/bulk', { csv_text: csvText, apply: !!apply });
}

export async function stockReport(group) {
  if (!API) throw new Error('NEXT_PUBLIC_API_URL is not set in Vercel');
  const t = await token();
  if (!t) throw new Error('Please sign in again');
  const res = await fetch(API + '/inventory/report?group=' + encodeURIComponent(group), { headers: { Authorization: 'Bearer ' + t } });
  if (!res.ok) {
    let msg = 'Server error ' + res.status;
    try { const j = await res.json(); if (j.detail) msg = j.detail; } catch (e) { /* ignore */ }
    throw new Error(msg);
  }
  return res.json();
}

// Phase 8: orders. Orders come from a file you download from Meesho or are typed by hand.
export function inspectOrders(storagePath, originalName) {
  return postJson('/orders/inspect', { storage_path: storagePath, original_name: originalName || null });
}

export function importOrders(storagePath, originalName, mapping, dateOrder, dryRun) {
  return postJson('/orders/import', { storage_path: storagePath, original_name: originalName || null, mapping, date_order: dateOrder, dry_run: !!dryRun });
}

export function addManualOrder(orderRef, sku, qty, dispatchBy) {
  return postJson('/orders/manual', { order_ref: orderRef, sku, qty, dispatch_by: dispatchBy || null });
}

export function orderAction(orderIds, action, trackingId, courier) {
  return postJson('/orders/action', { order_ids: orderIds, action, tracking_id: trackingId || null, courier: courier || null });
}

export async function getOrderAlerts() {
  if (!API) throw new Error('NEXT_PUBLIC_API_URL is not set in Vercel');
  const t = await token();
  if (!t) throw new Error('Please sign in again');
  const res = await fetch(API + '/orders/alerts', { headers: { Authorization: 'Bearer ' + t } });
  if (!res.ok) throw new Error('Server error ' + res.status);
  return res.json();
}

// Phase 9: returns and payments. We never start a refund or payment. Money values come only from your files or what you type.
async function getJson(path) {
  if (!API) throw new Error('NEXT_PUBLIC_API_URL is not set in Vercel');
  const t = await token();
  if (!t) throw new Error('Please sign in again');
  const res = await fetch(API + path, { headers: { Authorization: 'Bearer ' + t } });
  if (!res.ok) {
    let msg = 'Server error ' + res.status;
    try { const j = await res.json(); if (j.detail) msg = j.detail; } catch (e) { /* ignore */ }
    throw new Error(msg);
  }
  return res.json();
}

export const createReturn = (orderRef, sku, qty, kind, reason) => postJson('/returns/create', { order_ref: orderRef, sku, qty, kind, reason: reason || null });
export const receiveReturn = (id) => postJson('/returns/receive', { return_id: id });
export const cancelReturn = (id) => postJson('/returns/cancel', { return_id: id });
export const inspectReturn = (id, good, damaged, lost) => postJson('/returns/inspect', { return_id: id, good, damaged, lost });
export const returnsSummary = () => getJson('/returns/summary');

export const inspectStatement = (path, name) => postJson('/finance/inspect', { storage_path: path, original_name: name || null });
export const importStatement = (path, name, mapping, dateOrder, dryRun) =>
  postJson('/finance/import', { storage_path: path, original_name: name || null, mapping, date_order: dateOrder, dry_run: !!dryRun });
export const addPayment = (p) => postJson('/finance/manual', p);
export const deleteImport = (id) => postJson('/finance/delete-import', { import_id: id });
export const compareOrders = () => getJson('/finance/compare');
export const financeReport = (group, from, to) =>
  getJson('/finance/report?group=' + group + (from ? '&date_from=' + from : '') + (to ? '&date_to=' + to : ''));

// ---------------------------------------------------------------- Phase 10: analytics
function analyticsQuery(f) {
  const q = [];
  ['date_from', 'date_to', 'category', 'product_id', 'group'].forEach((k) => { if (f[k]) q.push(k + '=' + encodeURIComponent(f[k])); });
  return q.join('&');
}
export const analyticsOverview = (f) => getJson('/analytics/overview?' + analyticsQuery(f));
export const addExpense = (e) => postJson('/expenses/add', e);
export const deleteExpense = (id) => postJson('/expenses/delete', { expense_id: id });
export async function downloadAnalyticsExcel(f) {
  if (!API) throw new Error('NEXT_PUBLIC_API_URL is not set in Vercel');
  const t = await token();
  if (!t) throw new Error('Please sign in again');
  const res = await fetch(API + '/analytics/export?' + analyticsQuery(f), { headers: { Authorization: 'Bearer ' + t } });
  if (!res.ok) {
    let msg = 'Server error ' + res.status;
    try { const j = await res.json(); if (j.detail) msg = j.detail; } catch (e) { /* ignore */ }
    throw new Error(msg);
  }
  const blob = await res.blob();
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'meesho-report.xlsx';
  a.click();
}

// ---------------------------------------------------------------- Phase 11: AI manager
export const managerSummary = () => getJson('/manager/summary');
export const managerExplain = (topic) => getJson('/manager/explain?topic=' + encodeURIComponent(topic));
export const managerAsk = (question, history) => postJson('/manager/ask', { question, history: history || [] });

// ---------------------------------------------------------------- Phase 13: styled photos
export const makeStyles = (productId, styles) => postJson('/styles/make', { product_id: productId, styles });

// ---------------------------------------------------------------- backup
export async function downloadBackup() {
  if (!API) throw new Error('NEXT_PUBLIC_API_URL is not set in Vercel');
  const t = await token();
  if (!t) throw new Error('Please sign in again');
  const res = await fetch(API + '/backup/export', { headers: { Authorization: 'Bearer ' + t } });
  if (!res.ok) {
    let msg = 'Server error ' + res.status;
    try { const j = await res.json(); if (j.detail) msg = j.detail; } catch (e) { /* ignore */ }
    throw new Error(msg);
  }
  const blob = await res.blob();
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'meesho-backup-' + new Date().toISOString().slice(0, 10) + '.zip';
  a.click();
}

// ---------------------------------------------------------------- Phase 14: Meesho inventory file
export const invPreview = (path) => postJson('/meesho-inventory/preview', { storage_path: path });
export const invLink = (path, meeshoProductId, productId) => postJson('/meesho-inventory/link', { storage_path: path, meesho_product_id: meeshoProductId, product_id: productId });
export const invUnlink = (meeshoProductId) => postJson('/meesho-inventory/unlink', { meesho_product_id: meeshoProductId });
export async function invFillDownload(path) {
  if (!API) throw new Error('NEXT_PUBLIC_API_URL is not set in Vercel');
  const t = await token();
  if (!t) throw new Error('Please sign in again');
  const res = await fetch(API + '/meesho-inventory/fill', { method: 'POST', headers: { 'Content-Type': 'application/json', Authorization: 'Bearer ' + t }, body: JSON.stringify({ storage_path: path }) });
  if (!res.ok) {
    let msg = 'Server error ' + res.status;
    try { const j = await res.json(); if (j.detail) msg = j.detail; } catch (e) { /* ignore */ }
    throw new Error(msg);
  }
  const summary = res.headers.get('X-Fill-Summary');
  const blob = await res.blob();
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'Inventory-Update-filled.xlsx';
  a.click();
  return summary;
}
