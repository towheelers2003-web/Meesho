"""Phase 5: upload queue, batches, history and safe retry.

HONEST DESIGN NOTE
Meesho has no public catalog-upload API that we could verify, and we never log in for the seller
(no password, OTP or CAPTCHA handling). So this module does NOT upload anything to Meesho. It:
  * builds the Excel file (Phase 4) and puts the products into a tracked batch,
  * stops duplicate products / duplicate SKUs / double submissions,
  * records what the seller says they did in Meesho's Supplier Panel,
  * reads Meesho's own result file (ERROR STATUS / ERROR MESSAGE columns) to find rejected rows.

Statuses of one item:
  file_ready    Excel made, not yet uploaded by the seller
  submitted     seller says "I uploaded the file in Meesho" (NOT verified by us)
  meesho_error  Meesho's returned file shows an error for this row
  confirmed     seller confirmed the catalog is in their Meesho panel (label: "confirmed by you")
  cancelled     removed from the queue
"Confirmed" is never set automatically. Nothing here claims that Meesho accepted a catalog.
"""
import datetime

import catalog_gen as G
from catalog_gen import GenError, norm

LIVE = ('file_ready', 'submitted', 'confirmed')
ACTIONS = {
    # action: (allowed current statuses, new status)
    'submit': (('file_ready',), 'submitted'),
    'unsubmit': (('submitted',), 'file_ready'),
    'confirm': (('submitted',), 'confirmed'),
    'cancel': (('file_ready', 'submitted', 'meesho_error'), 'cancelled'),
}


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _event(supa, user_id, rows):
    supa.insert_many('upload_events', [dict(r, user_id=user_id) for r in rows])


def queue_batch(supa, user_id, category, product_ids, image_mode='none'):
    """Checks, makes the Excel file and puts the good products into a new batch."""
    if category not in G.CATEGORIES:
        raise GenError('Unknown category.')
    product_ids = list(dict.fromkeys(product_ids or []))
    if not product_ids:
        raise GenError('Choose at least one product.')
    ids = G._ids(product_ids)

    live = supa.select('upload_items', 'product_id=in.(%s)&status=in.(%s)&select=*' % (ids, ','.join(LIVE)))
    live_by_product = {r['product_id']: r for r in live}
    chosen_skus = {}
    for r in supa.select('product_variants', 'product_id=in.(%s)&select=product_id,sku' % ids):
        chosen_skus.setdefault(r['product_id'], []).append(r['sku'])
    products = {r['id']: r for r in supa.select('products', 'id=in.(%s)&select=id,title,label,sku,category' % ids)}

    # SKUs already used by live items of OTHER products
    all_live = supa.select('upload_items', 'status=in.(%s)&select=product_id,title,variant_skus' % ','.join(LIVE))
    sku_owner = {}
    for r in all_live:
        for s in r.get('variant_skus') or []:
            sku_owner[s] = r['product_id']
    title_owner = {norm(r.get('title')): r for r in all_live if norm(r.get('title'))}

    skipped, eligible, warnings = [], [], []
    seen_titles = {}
    for pid in product_ids:
        p = products.get(pid)
        name = (p or {}).get('title') or (p or {}).get('label') or pid
        if not p:
            skipped.append({'product_id': pid, 'name': name, 'reason': 'Product not found.'})
            continue
        if p.get('category') != category:
            skipped.append({'product_id': pid, 'name': name, 'reason': 'This product is not in the chosen category.'})
            continue
        if pid in live_by_product:
            st = live_by_product[pid]['status']
            why = {'file_ready': 'Already in the queue (file made, not yet uploaded).',
                   'submitted': 'Already marked as uploaded by you. Wait for the result or mark it failed first.',
                   'confirmed': 'Already confirmed by you as uploaded. Uploading again would make a duplicate.'}[st]
            skipped.append({'product_id': pid, 'name': name, 'reason': why})
            continue
        clash = sorted({s for s in chosen_skus.get(pid, []) if s in sku_owner and sku_owner[s] != pid})
        if clash:
            skipped.append({'product_id': pid, 'name': name,
                            'reason': 'Duplicate SKU already used by another queued product: ' + ', '.join(clash[:3])})
            continue
        t = norm(p.get('title'))
        if t and t in title_owner and title_owner[t]['product_id'] != pid:
            warnings.append('"%s" has the same title as a product already in the queue. Check it is not a duplicate.' % name)
        if t and t in seen_titles:
            warnings.append('"%s" and "%s" have the same title.' % (name, seen_titles[t]))
        seen_titles.setdefault(t, name)
        eligible.append(pid)

    result = {'batch_id': None, 'status': 'blocked', 'file_name': None, 'storage_path': None,
              'skipped': skipped, 'warnings': warnings, 'issues': [], 'queued': 0}
    if not eligible:
        return result

    gen = G.generate(supa, user_id, category, eligible, image_mode)
    result.update({'status': gen['status'], 'file_name': gen['file_name'], 'storage_path': gen['storage_path'],
                   'issues': gen['issues']})
    ok_ids = gen.get('ok_product_ids') or []
    for pid in eligible:
        if pid not in ok_ids:
            p = products[pid]
            skipped.append({'product_id': pid, 'name': p.get('title') or p.get('label') or pid,
                            'reason': 'Not put in the file. See the problems listed below.'})
    if not ok_ids or not gen['storage_path']:
        return result

    batch = supa.insert('upload_batches', {'user_id': user_id, 'category': category, 'export_id': gen.get('export_id'),
                                           'file_name': gen['file_name'], 'storage_path': gen['storage_path'],
                                           'item_count': 0})
    prev = {}
    for r in supa.select('upload_items', 'product_id=in.(%s)&select=product_id,attempt_no' % G._ids(ok_ids)):
        prev[r['product_id']] = max(prev.get(r['product_id'], 0), r.get('attempt_no') or 1)
    made = 0
    for pid in ok_ids:
        p = products[pid]
        try:
            item = supa.insert('upload_items', {
                'user_id': user_id, 'batch_id': batch['id'], 'product_id': pid, 'category': category,
                'title': p.get('title') or p.get('label'), 'sku': p.get('sku'),
                'variant_skus': chosen_skus.get(pid, []), 'attempt_no': prev.get(pid, 0) + 1, 'status': 'file_ready'})
        except Exception as e:  # unique index hit: someone queued it a moment ago
            skipped.append({'product_id': pid, 'name': p.get('title') or pid,
                            'reason': 'Could not queue it (already in the queue?). ' + str(e)[:120]})
            continue
        made += 1
        _event(supa, user_id, [{'item_id': item['id'], 'batch_id': batch['id'], 'event': 'queued',
                                'detail': {'file': gen['file_name'], 'attempt': item.get('attempt_no')}}])
    supa.update('upload_batches', 'id=eq.%s' % batch['id'], {'item_count': made})
    result.update({'batch_id': batch['id'], 'queued': made})
    return result


def act(supa, user_id, item_ids, action, meesho_ref=None, note=None):
    """Moves items along. Only legal moves are allowed; the update also re-checks the old status."""
    if action not in ACTIONS:
        raise GenError('Unknown action.')
    if not item_ids:
        raise GenError('Choose at least one item.')
    allowed, new = ACTIONS[action]
    items = supa.select('upload_items', 'id=in.(%s)&select=*' % G._ids(item_ids))
    done, refused = [], []
    for it in items:
        if it['status'] not in allowed:
            refused.append({'item_id': it['id'], 'title': it.get('title'),
                            'reason': 'It is "%s", so it cannot be changed with "%s".' % (it['status'], action)})
            continue
        patch = {'status': new, 'updated_at': _now()}
        if action == 'confirm':
            patch.update({'confirmed_source': 'seller', 'meesho_ref': (meesho_ref or '').strip()[:80] or None})
        supa.update('upload_items', 'id=eq.%s&status=in.(%s)' % (it['id'], ','.join(allowed)), patch)
        done.append(it['id'])
        _event(supa, user_id, [{'item_id': it['id'], 'batch_id': it['batch_id'], 'event': action,
                                'detail': {'from': it['status'], 'to': new, 'source': 'seller',
                                           'meesho_ref': (meesho_ref or None), 'note': (note or '')[:200] or None}}])
    found = {it['id'] for it in items}
    for x in item_ids:
        if x not in found:
            refused.append({'item_id': x, 'title': None, 'reason': 'Not found.'})
    return {'changed': done, 'refused': refused}


def import_result(supa, user_id, batch_id, storage_path, original_name=None):
    """Reads Meesho's returned file for one batch. Rows with an error message become 'meesho_error'.
    A row with NO error is only noted in the history: it is NOT treated as accepted by Meesho."""
    if not storage_path.startswith(user_id + '/'):
        raise GenError('That file is not yours.', 403)
    batches = supa.select('upload_batches', 'id=eq.%s&select=*' % G._ids([batch_id]))
    if not batches:
        raise GenError('Batch not found.', 404)
    batch = batches[0]
    tpls = supa.select('catalog_templates', 'category=eq.%s&select=*' % batch['category'])
    if not tpls:
        raise GenError('The template for this category is missing.')
    tpl = tpls[0]
    cols = tpl['columns']
    sku_col = next((c['name'] for c in cols if c.get('mapped_to') == 'variant_sku'), None) \
        or next((c['name'] for c in cols if c.get('mapped_to') == 'sku'), None)
    msg_col = next((c['name'] for c in cols if norm(c['name']) == 'error message'), None)
    stat_col = next((c['name'] for c in cols if norm(c['name']) == 'error status'), None)
    if not sku_col:
        raise GenError('We could not tell which column holds your SKU in this template.')
    if not msg_col:
        raise GenError('This template has no ERROR MESSAGE column, so we cannot read errors from it.')
    data = supa.download(G.BUCKET_FILES, storage_path)
    try:
        rows = G.read_back(data, tpl['header_row'], tpl.get('sheet_name'), tpl.get('data_start_row'))
    except Exception:
        raise GenError('We could not read that file. Upload the .xlsx file you downloaded from Meesho.')
    if rows and sku_col not in rows[0]:
        raise GenError('The SKU column "%s" was not found in that file.' % sku_col)

    items = supa.select('upload_items', 'batch_id=eq.%s&select=*' % G._ids([batch_id]))
    by_sku = {}
    for it in items:
        for s in it.get('variant_skus') or []:
            by_sku[str(s).strip()] = it
    errors, clean, unmatched = {}, set(), 0
    for r in rows:
        key = str(r.get(sku_col) or '').strip()
        it = by_sku.get(key)
        if not it:
            unmatched += 1
            continue
        # Only ERROR MESSAGE decides. We do not know what words Meesho puts in ERROR STATUS, so it is shown, not judged.
        if G._is_blank(r.get(msg_col)):
            clean.add(it['id'])
        else:
            text = str(r.get(msg_col)).strip()
            if stat_col and str(r.get(stat_col) or '').strip():
                text = '%s: %s' % (str(r.get(stat_col)).strip(), text)
            errors.setdefault(it['id'], []).append({'sku': key, 'text': text})
    flagged = []
    by_id = {it['id']: it for it in items}
    for iid, errs in errors.items():
        it = by_id[iid]
        if it['status'] not in ('submitted', 'file_ready'):
            continue
        supa.update('upload_items', 'id=eq.%s&status=in.(submitted,file_ready)' % iid,
                    {'status': 'meesho_error', 'response': {'source': 'meesho_result_file', 'file': original_name,
                                                            'errors': errs[:20]}, 'updated_at': _now()})
        _event(supa, user_id, [{'item_id': iid, 'batch_id': batch_id, 'event': 'meesho_error',
                                'detail': {'source': 'meesho_result_file', 'file': original_name, 'errors': errs[:20]}}])
        flagged.append(iid)
    noted = 0
    for iid in clean - set(errors):
        _event(supa, user_id, [{'item_id': iid, 'batch_id': batch_id, 'event': 'result_no_error_shown',
                                'detail': {'source': 'meesho_result_file', 'file': original_name,
                                           'note': 'No error in the file. This alone does not prove Meesho accepted it.'}}])
        noted += 1
    return {'errors_found': len(flagged), 'no_error_rows': noted, 'unmatched_rows': unmatched,
            'flagged_item_ids': flagged}
