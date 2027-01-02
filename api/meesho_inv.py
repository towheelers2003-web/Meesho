"""Meesho "Inventory Update File": read it, link its products to the seller's own products, and fill YOUR STOCK COUNT.

RULES
* The file has no SKU. Rows are identified by Meesho's product id + variation (size). The seller links each Meesho product to one of
  their own products once; sizes are then matched by name. We never guess a link from names.
* Only column "YOUR STOCK COUNT" is written, only for linked rows where the app's AVAILABLE stock differs from Meesho's current count.
  Everything else in the file is left as Meesho made it. Empty means "no change" in Meesho's own file.
* The app never changes its own stock from Meesho's numbers. Differences are only shown.
* The seller uploads the filled file to Meesho themselves.
"""
import io
import re
import warnings

import catalog_gen as G
from catalog_gen import GenError

NEED = {'product id': 'product_id', 'variation': 'variation', 'system stock count': 'system', 'your stock count': 'yours'}
OPT = {'catalog name': 'catalog_name', 'catalog id': 'catalog_id', 'product name': 'product_name', 'variation id': 'variation_id',
       'style id': 'style_id', 'stock': 'stock_type', 'serial no': 'serial'}
MAX_STOCK = 100000


def _norm(v):
    return re.sub(r'\s+', ' ', str(v or '').strip().lower())


def _s(v):
    return '' if v is None else str(v).strip()


def read(data):
    """Returns (rows, layout). Each row: row number, product_id, variation, system stock, names. Columns are found by header text."""
    import openpyxl
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        try:
            wb = openpyxl.load_workbook(io.BytesIO(data))
        except Exception:
            raise GenError('This is not a readable Excel (.xlsx) file.')
    ws = wb.worksheets[0]
    head, cols = None, {}
    for r in range(1, 8):
        found = {}
        for c in range(1, ws.max_column + 1):
            h = _norm(ws.cell(r, c).value)
            if h in NEED or h in OPT:
                found[h] = c
        if all(k in found for k in NEED):
            head, cols = r, found
            break
    if not head:
        raise GenError('This does not look like Meesho\'s Inventory Update file (columns Product id, Variation, System stock count and '
                       'Your stock count were not found).')
    rows = []
    for r in range(head + 1, ws.max_row + 1):
        pid = _s(ws.cell(r, cols['product id']).value)
        var = _s(ws.cell(r, cols['variation']).value)
        if not pid or not var or not re.fullmatch(r'\d+', pid):      # skips the description line and blank rows
            continue
        sys_raw = ws.cell(r, cols['system stock count']).value
        try:
            system = int(float(sys_raw))
        except (TypeError, ValueError):
            system = None
        row = {'row': r, 'product_id': pid, 'variation': var, 'system': system,
               'yours': ws.cell(r, cols['your stock count']).value}
        for k, name in OPT.items():
            if k in cols:
                row[name] = _s(ws.cell(r, cols[k]).value)
        rows.append(row)
    if not rows:
        raise GenError('No product rows were found in this file.')
    return rows, {'header_row': head, 'cols': cols, 'sheet': ws.title}


def _app(supa):
    prods = supa.select('products', 'select=id,title,label,sku')
    vars_ = supa.select('product_variants', 'select=id,product_id,size,sku,stock')
    return prods, vars_


def _links(supa):
    return {(l['meesho_product_id'], l['variation']): l for l in supa.select('meesho_links', 'select=*')}


def _same(a, b):
    return _norm(a) == _norm(b)


def preview(supa, data):
    rows, layout = read(data)
    prods, vars_ = _app(supa)
    vmap = {v['id']: v for v in vars_}
    pmap = {p['id']: p for p in prods}
    links = _links(supa)
    groups = {}
    for r in rows:
        g = groups.setdefault(r['product_id'], {'meesho_product_id': r['product_id'], 'catalog_name': r.get('catalog_name'),
                                                'product_name': r.get('product_name'), 'rows': [], 'linked_product_id': None})
        l = links.get((r['product_id'], r['variation']))
        v = vmap.get(l['variant_id']) if l else None
        if v:
            g['linked_product_id'] = v['product_id']
        g['rows'].append({'row': r['row'], 'variation': r['variation'], 'meesho_count': r['system'],
                          'linked': bool(v), 'app_sku': v['sku'] if v else None, 'app_stock': v['stock'] if v else None,
                          'will_change': bool(v) and v['stock'] != r['system']})
    out = list(groups.values())
    return {'products': out,
            'app_products': [{'id': p['id'], 'name': p.get('title') or p.get('label') or p.get('sku'), 'sku': p.get('sku'),
                              'sizes': [v['size'] for v in vars_ if v['product_id'] == p['id']]} for p in prods],
            'rows': len(rows), 'linked_rows': sum(1 for g in out for x in g['rows'] if x['linked']),
            'will_change': sum(1 for g in out for x in g['rows'] if x['will_change']),
            'note': 'Only linked rows are filled, and only where your available stock differs from the Meesho count.'}


def link(supa, user_id, data, meesho_product_id, product_id):
    G._ids([product_id])
    rows, _ = read(data)
    mine = [r for r in rows if r['product_id'] == str(meesho_product_id)]
    if not mine:
        raise GenError('That Meesho product is not in this file.')
    if not supa.select('products', 'id=eq.%s&select=id' % product_id):
        raise GenError('Product not found.', 404)
    variants = supa.select('product_variants', 'product_id=eq.%s&select=id,size,sku' % product_id)
    made, unmatched = [], []
    for r in mine:
        v = next((x for x in variants if _same(x['size'], r['variation'])), None)
        if not v:
            unmatched.append(r['variation'])
            continue
        made.append({'user_id': user_id, 'meesho_product_id': r['product_id'], 'variation': r['variation'], 'variant_id': v['id'],
                     'catalog_name': r.get('catalog_name'), 'product_name': r.get('product_name')})
    # a link to a different product is replaced: remove old links of this Meesho product first
    supa.delete('meesho_links', 'meesho_product_id=eq.%s' % mine[0]['product_id'])
    if made:
        supa.upsert('meesho_links', made, 'user_id,meesho_product_id,variation')
    return {'linked': len(made), 'unmatched_sizes': unmatched,
            'note': 'Sizes with no matching size in your product are left unlinked and unchanged.' if unmatched else None}


def unlink(supa, meesho_product_id):
    if not re.fullmatch(r'\d+', str(meesho_product_id)):
        raise GenError('Bad Meesho product id.')
    supa.delete('meesho_links', 'meesho_product_id=eq.%s' % meesho_product_id)
    return {'unlinked': True}


def fill(supa, data):
    """Returns (xlsx bytes, summary). Writes YOUR STOCK COUNT only for linked rows whose count differs."""
    import openpyxl
    rows, layout = read(data)
    prods, vars_ = _app(supa)
    vmap = {v['id']: v for v in vars_}
    links = _links(supa)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore')
        wb = openpyxl.load_workbook(io.BytesIO(data))
    ws = wb.worksheets[0]
    col = layout['cols']['your stock count']
    updated, same, unlinked, skipped = [], 0, 0, []
    for r in rows:
        l = links.get((r['product_id'], r['variation']))
        v = vmap.get(l['variant_id']) if l else None
        if not v:
            unlinked += 1
            continue
        n = v['stock']
        if not isinstance(n, int) or n < 0 or n > MAX_STOCK:
            skipped.append({'row': r['row'], 'why': 'App stock is not a sensible number.'})
            continue
        if n == r['system']:
            same += 1
            continue
        ws.cell(r['row'], col).value = n
        updated.append({'row': r['row'], 'sku': v['sku'], 'variation': r['variation'], 'meesho_count': r['system'], 'new_count': n})
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue(), {'updated': updated, 'already_same': same, 'not_linked': unlinked, 'skipped': skipped}
