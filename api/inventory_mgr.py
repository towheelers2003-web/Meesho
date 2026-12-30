"""Phase 7: inventory. Stock per size/colour variant: available, reserved, damaged.

Every change goes through ONE database function (apply_stock_movement) that locks the row, refuses
negative numbers, changes the stock and writes the history line together. This file only decides
WHAT to ask it, validates input, and builds reports.

Who may move stock:
  seller / bulk   the seller, from the app (this file's endpoints)
  order_event / return_event   only the order and return modules, for VERIFIED events, with the order id
                               as `ref` so the same event can never move stock twice (Phases 8 and 9).
Nothing here reads stock from Meesho. A bulk file is shown as a preview first and applied only on confirm.
"""
import csv
import io
import json
import re

import catalog_gen as G
from catalog_gen import GenError
from supa import SupaError

# op: (db kind, available delta, reserved delta, damaged delta) for a quantity n
OPS = {
    'add': ('add', lambda n: (n, 0, 0)),
    'remove': ('remove', lambda n: (-n, 0, 0)),
    'reserve': ('reserve', lambda n: (-n, n, 0)),
    'release': ('release', lambda n: (n, -n, 0)),
    'ship': ('ship', lambda n: (0, -n, 0)),
    'damage': ('damage', lambda n: (-n, 0, n)),
    'restore_damaged': ('restore_damaged', lambda n: (n, 0, -n)),
    'write_off_damaged': ('write_off_damaged', lambda n: (0, 0, -n)),
    'return_restock': ('return_restock', lambda n: (n, 0, 0)),
}
# Returned parcels wait in a separate "hold" bucket until the seller has inspected them (Phase 9 only).
# op: (db kind, available delta, reserved delta, damaged delta, hold delta)
HOLD_OPS = {
    'return_receive': ('return_receive', lambda n: (0, 0, 0, n)),
    'return_good': ('return_good', lambda n: (n, 0, 0, -n)),
    'return_damaged': ('return_damaged', lambda n: (0, 0, n, -n)),
    'return_lost': ('return_lost', lambda n: (0, 0, 0, -n)),
}
SELLER_OPS = ('add', 'remove', 'reserve', 'release', 'damage', 'restore_damaged', 'write_off_damaged', 'set_available')
SELLER_SOURCES = ('seller', 'bulk')
MAX_QTY = 100000


def _friendly(e):
    m = re.search(r'"message":"([^"]+)"', str(e))
    return m.group(1) if m else 'The database refused this stock change.'


def _qty(q, allow_zero=False):
    if isinstance(q, bool) or not isinstance(q, int):
        raise GenError('Quantity must be a whole number.')
    if q < (0 if allow_zero else 1) or q > MAX_QTY:
        raise GenError('Quantity must be between %d and %d.' % (0 if allow_zero else 1, MAX_QTY))
    return q


def _variant(supa, variant_id):
    G._ids([variant_id])
    rows = supa.select('product_variants', 'id=eq.%s&select=*' % variant_id)
    if not rows:
        raise GenError('That size was not found.', 404)
    return rows[0]


def _call(supa, variant_id, kind, d, reason, source, ref):
    args = {'p_variant': variant_id, 'p_kind': kind, 'p_d_avail': d[0], 'p_d_res': d[1], 'p_d_dmg': d[2],
            'p_reason': (reason or '')[:200] or None, 'p_source': source, 'p_ref': ref}
    if len(d) > 3 and d[3]:
        args['p_d_hold'] = d[3]
    try:
        return supa.rpc('apply_stock_movement', args)
    except SupaError as e:
        raise GenError(_friendly(e))


def move(supa, user_id, variant_id, op, qty, reason=None, source='seller', ref=None):
    """One stock change from the seller (or, internally, from a verified order/return event)."""
    if source in SELLER_SOURCES:
        if op not in SELLER_OPS:
            raise GenError('Unknown stock action.')
        if ref:
            raise GenError('A seller change cannot carry an order reference.')
    elif source in ('order_event', 'return_event'):
        allowed = OPS if source == 'order_event' else dict(OPS, **HOLD_OPS)
        if op not in allowed or not ref:
            raise GenError('Order and return events need an action and an order reference.')
        if source == 'order_event' and op in HOLD_OPS:
            raise GenError('Returned stock can only be moved by the returns module.')
    else:
        raise GenError('Unknown source.')
    v = _variant(supa, variant_id)
    if op == 'set_available':
        qty = _qty(qty, allow_zero=True)
        delta = qty - v['stock']
        if delta == 0:
            return {'duplicate': False, 'sku': v['sku'], 'available': v['stock'], 'reserved': v['reserved'],
                    'damaged': v['damaged'], 'unchanged': True}
        return _call(supa, variant_id, 'adjust', (delta, 0, 0), reason or 'Set to %d' % qty, source, ref)
    n = _qty(qty)
    kind, fn = (HOLD_OPS.get(op) or OPS[op]) if source == 'return_event' else OPS[op]
    return _call(supa, variant_id, kind, fn(n), reason, source, ref)


def set_threshold(supa, variant_id, low_stock_at):
    low = _qty(low_stock_at, allow_zero=True)
    _variant(supa, variant_id)
    supa.update('product_variants', 'id=eq.%s' % variant_id, {'low_stock_at': low})
    return {'low_stock_at': low}


# ------------------------------------------------------------------ bulk update
def parse_bulk(csv_text):
    """CSV with a header: sku,quantity[,mode]. mode is 'set' (default) or 'add'. Targets AVAILABLE stock."""
    if not csv_text or not csv_text.strip():
        raise GenError('The file is empty.')
    if len(csv_text) > 500000:
        raise GenError('The file is too big. Split it into smaller files.')
    text = csv_text.lstrip('\ufeff')
    try:
        dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=',;\t')
    except csv.Error:
        dialect = csv.excel
    rd = csv.reader(io.StringIO(text), dialect)
    rows = [r for r in rd if any(c.strip() for c in r)]
    head = [c.strip().lower() for c in rows[0]]
    if 'sku' not in head or 'quantity' not in head:
        raise GenError('The first line must have the headings: sku, quantity (and optionally mode).')
    i_sku, i_q = head.index('sku'), head.index('quantity')
    i_m = head.index('mode') if 'mode' in head else None
    out, errors, seen = [], [], {}
    for n, r in enumerate(rows[1:], start=2):
        def cell(i):
            return r[i].strip() if i is not None and i < len(r) else ''
        sku, q, mode = cell(i_sku), cell(i_q), (cell(i_m) or 'set').lower()
        if not sku:
            errors.append({'line': n, 'text': 'SKU is empty.'}); continue
        if sku in seen:
            errors.append({'line': n, 'text': 'SKU %s is repeated (also on line %d).' % (sku, seen[sku])}); continue
        seen[sku] = n
        if mode not in ('set', 'add'):
            errors.append({'line': n, 'text': 'Mode must be "set" or "add" (SKU %s).' % sku}); continue
        if not re.fullmatch(r'-?\d{1,6}', q):
            errors.append({'line': n, 'text': 'Quantity for %s must be a whole number.' % sku}); continue
        qn = int(q)
        if mode == 'set' and qn < 0:
            errors.append({'line': n, 'text': 'Quantity for %s cannot be negative when mode is set.' % sku}); continue
        out.append({'line': n, 'sku': sku, 'qty': qn, 'mode': mode})
    if len(out) + len(errors) > 2000:
        raise GenError('Too many lines. Use at most 2000 per file.')
    return out, errors


def bulk(supa, user_id, csv_text, apply=False):
    """Preview first. If ANY line has a problem nothing is applied."""
    rows, errors = parse_bulk(csv_text)
    skus = [r['sku'] for r in rows]
    found = {}
    for i in range(0, len(skus), 100):
        chunk = skus[i:i + 100]
        q = 'sku=in.(%s)&select=*' % ','.join('"%s"' % s.replace('"', '') for s in chunk)
        for v in supa.select('product_variants', q):
            found[v['sku']] = v
    preview = []
    for r in rows:
        v = found.get(r['sku'])
        if not v:
            errors.append({'line': r['line'], 'text': 'SKU %s was not found.' % r['sku']}); continue
        new = r['qty'] if r['mode'] == 'set' else v['stock'] + r['qty']
        if new < 0:
            errors.append({'line': r['line'], 'text': '%s would go below zero (%d %+d).' % (r['sku'], v['stock'], r['qty'])}); continue
        if new > MAX_QTY:
            errors.append({'line': r['line'], 'text': '%s would become too large.' % r['sku']}); continue
        preview.append({'line': r['line'], 'sku': r['sku'], 'variant_id': v['id'], 'old': v['stock'], 'new': new,
                        'delta': new - v['stock']})
    res = {'preview': preview, 'errors': sorted(errors, key=lambda e: e['line']), 'applied': False,
           'changed': sum(1 for p in preview if p['delta'])}
    if not apply or errors or not preview:
        return res
    for p in preview:
        if p['delta']:
            _call(supa, p['variant_id'], 'adjust', (p['delta'], 0, 0), 'Bulk update (line %d)' % p['line'], 'bulk', None)
    res['applied'] = True
    return res


# ---------------------------------------------------------------------- reports
def _lists(supa):
    vars_ = supa.select('product_variants', 'select=*')
    prods = {p['id']: p for p in supa.select('products', 'select=id,title,label,sku,category')}
    cost = {r['product_id']: r.get('purchase_cost') for r in supa.select('product_pricing', 'select=product_id,purchase_cost')}
    return vars_, prods, cost


def report(supa, group='product'):
    """Stock totals by product or by category, plus the low / out-of-stock lists.
    Value is at YOUR purchase cost, for available + reserved units, and only where a cost is entered."""
    if group not in ('product', 'category'):
        raise GenError('Group must be product or category.')
    vars_, prods, cost = _lists(supa)
    low, out = [], []
    agg = {}
    for v in vars_:
        p = prods.get(v['product_id'], {})
        key = v['product_id'] if group == 'product' else (p.get('category') or 'none')
        a = agg.setdefault(key, {
            'key': key, 'name': (p.get('title') or p.get('label') or 'Untitled') if group == 'product' else key,
            'sku': p.get('sku') if group == 'product' else None, 'category': p.get('category'),
            'sizes': 0, 'available': 0, 'reserved': 0, 'damaged': 0, 'low': 0, 'out': 0,
            'value_at_cost': 0.0, 'units_without_cost': 0})
        a['sizes'] += 1
        a['available'] += v['stock']; a['reserved'] += v['reserved']; a['damaged'] += v['damaged']
        c = cost.get(v['product_id'])
        units = v['stock'] + v['reserved']
        if c is None:
            a['units_without_cost'] += units
        else:
            a['value_at_cost'] += float(c) * units
        item = {'variant_id': v['id'], 'sku': v['sku'], 'size': v['size'], 'available': v['stock'],
                'low_stock_at': v['low_stock_at'], 'name': p.get('title') or p.get('label'), 'product_id': v['product_id']}
        if v['stock'] == 0:
            a['out'] += 1; out.append(item)
        elif v['stock'] <= v['low_stock_at']:
            a['low'] += 1; low.append(item)
    rows = sorted(agg.values(), key=lambda r: r['name'] or '')
    for r in rows:
        r['value_at_cost'] = round(r['value_at_cost'], 2)
    return {'group': group, 'rows': rows, 'low_stock': low, 'out_of_stock': out,
            'totals': {k: sum(r[k] for r in rows) for k in ('sizes', 'available', 'reserved', 'damaged', 'low', 'out',
                                                            'units_without_cost')},
            'note': 'Value uses your purchase cost for available + reserved units. Units without a cost are not valued.'}
