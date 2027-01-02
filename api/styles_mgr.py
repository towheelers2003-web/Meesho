"""Makes styled photos for one product from its own tagged original photos and saves them (kind = 'styled')."""
import time

import image_pipeline as P
import job
import photo_styles as S
from catalog_gen import GenError

SIZE_ORDER = ['XS', 'S', 'M', 'L', 'XL', 'XXL', '3XL', '4XL', 'Free Size']


def run(supa, user_id, product_id, styles, remover='grabcut'):
    job._ids([product_id])
    rows = supa.select('products', 'id=eq.%s&select=id,title,label,category' % product_id)
    if not rows:
        raise GenError('Product not found.', 404)
    product = rows[0]
    if remover not in P.available_removers():
        raise GenError('Remover "%s" is not available on this server.' % remover)
    attrs = supa.select('product_attributes', 'product_id=eq.%s&select=key,value,source,confirmed' % product_id)
    sizes = sorted({v['size'] for v in supa.select('product_variants', 'product_id=eq.%s&select=size' % product_id) if v.get('size')},
                   key=lambda z: SIZE_ORDER.index(z) if z in SIZE_ORDER else 99)
    originals = supa.select('product_images', 'product_id=eq.%s&kind=eq.original&view=in.(front,back,detail)'
                            '&select=id,storage_path,view&order=created_at' % product_id)
    first = {}
    for o in originals:
        first.setdefault(o['view'], o)
    if 'front' not in first:
        raise GenError('Tag one of this product\'s photos as FRONT first.')
    sources = {v: supa.download(job.BUCKET, first[v]['storage_path']) if v in first else None for v in ('front', 'back', 'detail')}
    with job.LOCK:
        try:
            made = S.make(product, attrs, sizes, sources, list(styles), remover)
        except (S.StyleError, P.ProcessingError) as e:
            raise GenError(str(e))
    out = []
    for r in made:
        old = supa.select('product_images', 'product_id=eq.%s&kind=eq.styled&style=eq.%s&select=id,storage_path' % (product_id, r['style']))
        path = '%s/%s/styled/%s-%d.jpg' % (user_id, product_id, r['style'], int(time.time()))
        supa.upload(job.BUCKET, path, r['jpeg'], 'image/jpeg')
        row = supa.insert('product_images', {
            'product_id': product_id, 'user_id': user_id, 'kind': 'styled', 'style': r['style'], 'storage_path': path, 'view': 'other',
            'width': r['width'], 'height': r['height'], 'bytes': r['bytes'], 'proc_status': 'done',
            'qc': {'status': 'warn' if r['notes'] else 'pass',
                   'checks': [{'name': 'Made from your photos', 'status': 'pass',
                               'detail': 'Garment cut from your photo; text only from your confirmed catalog details.'}] +
                             [{'name': 'Quality', 'status': 'warn', 'detail': n} for n in r['notes']]}})
        if old:
            supa.remove(job.BUCKET, [o['storage_path'] for o in old])
            supa.delete('product_images', 'id=in.(%s)' % ','.join(o['id'] for o in old))
        out.append({'style': r['style'], 'image_id': row['id'], 'width': r['width'], 'height': r['height'], 'bytes': r['bytes'],
                    'notes': r['notes'], 'texts': r['texts']})
    return {'made': out, 'used_back_photo': 'back' in first, 'used_own_closeup': 'detail' in first}
