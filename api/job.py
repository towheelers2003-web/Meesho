"""Processing jobs: read originals from Supabase, run the pipeline, save results."""
import re
import threading
import time

import image_pipeline as P

BUCKET = 'product-photos'
UUID = re.compile(r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')
LOCK = threading.Lock()   # one photo at a time keeps memory low on small servers


class JobError(Exception):
    pass


def _ids(values):
    for v in values:
        if not UUID.match(str(v)):
            raise JobError('Bad id: %s' % v)
    return ','.join(values)


def prepare(supa, product_id, image_ids, remover):
    """Checks the request and marks the photos as processing. Returns (product, originals)."""
    if remover not in P.available_removers():
        raise JobError('Remover "%s" is not available on this server.' % remover)
    _ids([product_id])
    rows = supa.select('products', 'id=eq.%s&select=id,category,status' % product_id)
    if not rows:
        raise JobError('Product not found.')
    product = rows[0]
    if product['category'] not in P.CATEGORIES:
        raise JobError('Choose a category for this product first.')
    q = 'product_id=eq.%s&kind=eq.original&select=id,storage_path,view,proc_status&order=created_at' % product_id
    if image_ids:
        q += '&id=in.(%s)' % _ids(image_ids)
    originals = supa.select('product_images', q)
    if not originals:
        raise JobError('No photos to process.')
    ids = ','.join(o['id'] for o in originals)
    old = supa.select('product_images', 'kind=eq.processed&source_image_id=in.(%s)&select=id,storage_path' % ids)
    if old:
        supa.remove(BUCKET, [o['storage_path'] for o in old])
        supa.delete('product_images', 'id=in.(%s)' % ','.join(o['id'] for o in old))
    supa.update('product_images', 'id=in.(%s)' % ids, {'proc_status': 'processing', 'error_message': None, 'qc': None})
    supa.update('products', 'id=eq.%s&status=neq.published' % product_id, {'status': 'processing', 'error_message': None})
    return product, originals


def sync_product(supa, product_id):
    rows = supa.select('product_images', 'product_id=eq.%s&kind=eq.original&select=proc_status' % product_id)
    s = [r['proc_status'] for r in rows]
    if not s:
        return
    bad = sum(1 for x in s if x in ('failed', 'review'))
    if 'processing' in s:
        status, msg = 'processing', None
    elif bad:
        status, msg = 'failed', '%d image(s) need attention' % bad
    elif 'pending' in s:
        status, msg = 'queued', None
    else:
        status, msg = 'completed', None
    supa.update('products', 'id=eq.%s&status=neq.published' % product_id, {'status': status, 'error_message': msg})


def _set_main(supa, product_id):
    rows = supa.select('product_images', 'product_id=eq.%s&kind=eq.processed&select=id,view&order=created_at' % product_id)
    if not rows:
        return
    main = next((r for r in rows if r['view'] == 'front'), rows[0])
    supa.update('product_images', 'product_id=eq.%s&kind=eq.processed' % product_id, {'is_main': False})
    supa.update('product_images', 'id=eq.%s' % main['id'], {'is_main': True})


def run_job(supa, user_id, product, originals, remover='grabcut'):
    pid = product['id']
    with LOCK:
        try:
            ids = ','.join(o['id'] for o in originals)
            others = supa.select('product_images', 'product_id=eq.%s&kind=eq.original&id=not.in.(%s)&phash=not.is.null&select=phash' % (pid, ids))
            hashes = [r['phash'] for r in others]
            for o in originals:
                try:
                    data = supa.download(BUCKET, o['storage_path'])
                    res = P.process_image(data, product['category'], o.get('view') or 'other', hashes, remover)
                    path = '%s/%s/processed/%s-%d.jpg' % (user_id, pid, o['id'], int(time.time()))
                    supa.upload(BUCKET, path, res['jpeg'], 'image/jpeg')
                    supa.insert('product_images', {
                        'product_id': pid, 'kind': 'processed', 'storage_path': path, 'view': o.get('view') or 'other',
                        'source_image_id': o['id'], 'qc': res['qc'], 'width': res['width'], 'height': res['height'],
                        'bytes': res['bytes'], 'proc_status': 'done'})
                    hashes.append(res['phash'])
                    problems = [c['name'] + ': ' + c['detail'] for c in res['qc']['checks'] if c['status'] == 'fail']
                    supa.update('product_images', 'id=eq.%s' % o['id'], {
                        'proc_status': 'review' if problems else 'done', 'qc': res['qc'], 'phash': res['phash'],
                        'error_message': '; '.join(problems)[:300] if problems else None})
                except Exception as e:  # noqa: BLE001 - one bad photo must not stop the others
                    supa.update('product_images', 'id=eq.%s' % o['id'], {'proc_status': 'failed', 'error_message': str(e)[:300]})
            _set_main(supa, pid)
        except Exception as e:  # noqa: BLE001
            supa.update('product_images', 'id=in.(%s)&proc_status=eq.processing' % ','.join(o['id'] for o in originals),
                        {'proc_status': 'failed', 'error_message': 'Server error: ' + str(e)[:200]})
        finally:
            try:
                sync_product(supa, pid)
            except Exception:  # noqa: BLE001
                pass
