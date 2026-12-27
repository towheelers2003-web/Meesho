import { supabase } from './supabase';

// Works out the product status from its photos (same rules as the server).
export async function syncProductStatus(productId) {
  const { data: p } = await supabase.from('products').select('status').eq('id', productId).single();
  if (p && p.status === 'published') return;
  const { data } = await supabase
    .from('product_images')
    .select('proc_status')
    .eq('product_id', productId)
    .eq('kind', 'original');
  const s = (data || []).map((r) => r.proc_status);
  if (s.length === 0) return;
  const bad = s.filter((x) => x === 'failed' || x === 'review').length;
  let status = 'completed';
  let msg = null;
  if (s.includes('processing')) status = 'processing';
  else if (bad > 0) { status = 'failed'; msg = bad + ' image(s) need attention'; }
  else if (s.includes('pending')) status = 'queued';
  await supabase.from('products').update({ status, error_message: msg }).eq('id', productId);
}
