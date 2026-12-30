"""Phase 9a: customer returns and RTO.

Stock rules:
  * A return or RTO changes NO stock until the seller says the parcel physically arrived ("received").
    Then the units go into a separate 'waiting for inspection' bucket. They are NOT sellable yet.
  * Only after the seller inspects (good / damaged / lost, adding up to the quantity) do the units move:
    good -> available, damaged -> damaged, lost -> written off.
  * Every stock move uses the return's own id as the reference, so nothing can be counted twice.
We never start a refund or any payment. Refund money only appears when it is in a settlement statement.
"""
import datetime

import catalog_gen as G
import inventory_mgr as I
from catalog_gen import GenError
from orders_mgr import _now, _text

KINDS = ('return', 'rto')
RECEIVED_ALERT_DAYS = 3   # our own reminder setting, not a Meesho rule
OPEN_ALERT_DAYS = 15      # our own reminder setting, not a Meesho rule


def _log(supa, user_id, r, event, detail):
    supa.insert('return_events', {'user_id': user_id, 'return_id': r['id'], 'event': event, 'detail': detail})


def _get(supa, return_id):
    G._ids([return_id])
    rows = supa.select('returns', 'id=eq.%s&select=*' % return_id)
    if not rows:
        raise GenError('Return not found.', 404)
    return rows[0]


def create(supa, user_id, order_ref, sku, qty, kind, reason=None):
    if kind not in KINDS:
        raise GenError('Kind must be return or rto.')
    ref, sk = _text(order_ref), _text(sku)
    if not ref or not sk:
        raise GenError('Order id and SKU are needed.')
    if isinstance(qty, bool) or not isinstance(qty, int) or not 1 <= qty <= 10000:
        raise GenError('Quantity must be a whole number, 1 or more.')
    q = 'order_ref=eq.%s&sku=eq.%s' % (ref.replace('&', ''), sk.replace('&', ''))
    if supa.select('returns', q + '&kind=eq.%s&select=id' % kind):
        raise GenError('This %s is already recorded.' % ('RTO' if kind == 'rto' else 'return'))
    order = (supa.select('orders', q + '&select=*') or [None])[0]
    if order:
        if order['status'] not in ('shipped', 'delivered'):
            raise GenError('Only a shipped or delivered order can come back.')
        if qty > order['qty']:
            raise GenError('The order had only %d unit(s).' % order['qty'])
        variant_id, product_id, category = order.get('variant_id'), order.get('product_id'), order.get('category')
    else:
        v = (supa.select('product_variants', 'sku=eq.%s&select=id,product_id' % sk.replace('&', '')) or [None])[0]
        variant_id, product_id = (v['id'], v['product_id']) if v else (None, None)
        category = None
        if v:
            p = supa.select('products', 'id=eq.%s&select=category' % v['product_id'])
            category = p[0]['category'] if p else None
    r = supa.insert('returns', {'user_id': user_id, 'order_id': order['id'] if order else None, 'order_ref': ref, 'sku': sk,
                                'variant_id': variant_id, 'product_id': product_id, 'category': category, 'qty': qty,
                                'kind': kind, 'reason': _text(reason, 300)})
    _log(supa, user_id, r, 'created', {'source': 'seller', 'order_found': bool(order)})
    return {'return_id': r['id'], 'order_found': bool(order), 'sku_in_catalog': bool(variant_id)}


def receive(supa, user_id, return_id):
    r = _get(supa, return_id)
    if r['status'] != 'open':
        raise GenError('Only an open return can be marked received.')
    moved = False
    if r['variant_id']:
        I.move(supa, user_id, r['variant_id'], 'return_receive', r['qty'], 'Return %s' % r['order_ref'],
               source='return_event', ref=r['id'])
        moved = True
    supa.update('returns', 'id=eq.%s&status=eq.open' % return_id, {'status': 'received', 'updated_at': _now()})
    _log(supa, user_id, r, 'received', {'source': 'seller', 'stock_held': moved})
    return {'status': 'received', 'stock_held_for_inspection': moved}


def inspect(supa, user_id, return_id, good, damaged, lost):
    r = _get(supa, return_id)
    if r['status'] != 'received':
        raise GenError('Mark the parcel as received before inspecting it.')
    parts = []
    for n in (good, damaged, lost):
        if isinstance(n, bool) or not isinstance(n, int) or n < 0:
            raise GenError('Counts must be whole numbers, 0 or more.')
        parts.append(n)
    if sum(parts) != r['qty']:
        raise GenError('Good + damaged + lost must add up to %d.' % r['qty'])
    if r['variant_id']:
        for op, n in (('return_good', parts[0]), ('return_damaged', parts[1]), ('return_lost', parts[2])):
            if n:
                I.move(supa, user_id, r['variant_id'], op, n, 'Inspection of %s' % r['order_ref'],
                       source='return_event', ref=r['id'])
    supa.update('returns', 'id=eq.%s&status=eq.received' % return_id,
                {'status': 'inspected', 'good_qty': parts[0], 'damaged_qty': parts[1], 'lost_qty': parts[2],
                 'updated_at': _now()})
    _log(supa, user_id, r, 'inspected', {'source': 'seller', 'good': parts[0], 'damaged': parts[1], 'lost': parts[2]})
    return {'status': 'inspected', 'back_in_stock': parts[0] if r['variant_id'] else 0}


def cancel(supa, user_id, return_id):
    r = _get(supa, return_id)
    if r['status'] != 'open':
        raise GenError('Only a return that has not arrived yet can be cancelled.')
    supa.update('returns', 'id=eq.%s&status=eq.open' % return_id, {'status': 'cancelled', 'updated_at': _now()})
    _log(supa, user_id, r, 'cancelled', {'source': 'seller'})
    return {'status': 'cancelled'}


def summary(supa, today=None):
    today = today or datetime.datetime.now(datetime.timezone.utc)
    rows = supa.select('returns', 'select=*')
    by_status, by_kind, by_reason, waiting, alerts = {}, {}, {}, 0, []
    for r in rows:
        by_status[r['status']] = by_status.get(r['status'], 0) + 1
        by_kind[r['kind']] = by_kind.get(r['kind'], 0) + 1
        if r.get('reason'):
            by_reason[r['reason']] = by_reason.get(r['reason'], 0) + 1
        try:
            age = (today - datetime.datetime.fromisoformat(str(r['updated_at']).replace('Z', '+00:00'))).total_seconds() / 86400
        except Exception:
            age = 0
        label = '%s (%s)' % (r['order_ref'], r['sku'])
        if r['status'] == 'received':
            waiting += r['qty']
            if age >= RECEIVED_ALERT_DAYS:
                alerts.append({'level': 'warn', 'return_id': r['id'],
                               'text': '%s arrived %d day(s) ago and is not inspected. It is not in sellable stock.' % (label, int(age))})
        elif r['status'] == 'open' and age >= OPEN_ALERT_DAYS:
            alerts.append({'level': 'warn', 'return_id': r['id'],
                           'text': '%s has been open for %d days (your reminder setting).' % (label, int(age))})
    return {'total': len(rows), 'by_status': by_status, 'by_kind': by_kind, 'by_reason': by_reason,
            'units_waiting_for_inspection': waiting, 'alerts': alerts}
