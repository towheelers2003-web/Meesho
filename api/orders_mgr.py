"""Phase 8: orders and dispatch.

HONEST DESIGN NOTE
We have no verified connection to Meesho's orders. Orders come from a file the seller downloads from the
Meesho Supplier Panel (CSV or Excel), or are typed in by hand. We keep only what is needed to pack and ship:
order id, SKU, quantity, size, colour, dates, Meesho's status text, tracking id, courier.
We NEVER read or store the customer's name, phone or address, even if the file has them.

Two separate statuses are kept on purpose:
  meesho_status   the text from the seller's file ("from your Meesho file"). Reporting only.
  status          OUR tracking: new, ready_to_ship, shipped, delivered, cancelled.
                  It changes ONLY when the seller confirms an action. An import never ships or cancels anything.

Stock (Phase 7) moves only on those seller-confirmed actions, with the order's id as the reference, so one
order can never move stock twice.
"""
import csv
import datetime
import io
import re

import catalog_gen as G
import inventory_mgr as I
from catalog_gen import GenError, norm

FIELDS = [
    ('order_ref', 'Order ID', True), ('sku', 'SKU', True), ('qty', 'Quantity', False), ('size', 'Size', False),
    ('colour', 'Colour', False), ('order_date', 'Order date', False), ('dispatch_by', 'Dispatch by (deadline)', False),
    ('meesho_status', "Meesho's status text", False), ('tracking_id', 'Tracking / AWB', False), ('courier', 'Courier', False),
]
SYNONYMS = {
    'order_ref': ['order id', 'order no', 'order number', 'sub order no', 'suborder no', 'sub order id', 'sub order number', 'suborder number'],
    'sku': ['sku', 'sku id', 'seller sku', 'supplier sku', 'product sku'],
    'qty': ['quantity', 'qty', 'units'],
    'size': ['size', 'variation'],
    'colour': ['colour', 'color'],
    'order_date': ['order date', 'order created date', 'created date', 'order placed date'],
    'dispatch_by': ['dispatch by', 'dispatch date', 'dispatch by date', 'ship by', 'ship by date', 'dispatch deadline', 'handover date'],
    'meesho_status': ['status', 'order status', 'sub order status', 'suborder status'],
    'tracking_id': ['awb', 'awb number', 'awb no', 'tracking id', 'tracking number', 'tracking no'],
    'courier': ['courier', 'courier partner', 'carrier', 'shipping partner'],
}
MAX_ROWS = 5000
OPEN = ('new', 'ready_to_ship')
IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
MONTHS = {m: i for i, m in enumerate(['jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'], 1)}


def today_ist():
    return datetime.datetime.now(IST).date()


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


# -------------------------------------------------------------------- reading files
def read_table(data, filename=''):
    """Returns (headers, rows) from a CSV or .xlsx. Rows are dicts keyed by header."""
    name = (filename or '').lower()
    if name.endswith('.xlsx') or data[:2] == b'PK':
        import openpyxl
        try:
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        except Exception:
            raise GenError('We could not read that Excel file.')
        grid = [list(r) for r in wb.worksheets[0].iter_rows(values_only=True, max_row=MAX_ROWS + 50)]
    else:
        try:
            text = data.decode('utf-8-sig')
        except UnicodeDecodeError:
            text = data.decode('latin-1')
        if not text.strip():
            raise GenError('The file is empty.')
        try:
            dialect = csv.Sniffer().sniff(text.splitlines()[0], delimiters=',;\t')
        except csv.Error:
            dialect = csv.excel
        grid = [r for r in csv.reader(io.StringIO(text), dialect)]
    grid = [r for r in grid if any(str(c).strip() for c in r if c is not None)]
    hi = next((i for i, r in enumerate(grid) if sum(1 for c in r if c is not None and str(c).strip()) >= 2), None)
    if hi is None:
        raise GenError('No column headings were found in the file.')
    seen, heads = {}, []
    for c in grid[hi]:
        h = str(c).strip() if c is not None else ''
        h = h or 'column'
        seen[h] = seen.get(h, 0) + 1
        heads.append(h if seen[h] == 1 else '%s (%d)' % (h, seen[h]))
    rows = []
    for r in grid[hi + 1:]:
        rows.append({heads[i]: (r[i] if i < len(r) else None) for i in range(len(heads))})
    if len(rows) > MAX_ROWS:
        raise GenError('The file has more than %d orders. Split it into smaller files.' % MAX_ROWS)
    return heads, rows


def auto_map(headers):
    out = {}
    for key, syn in SYNONYMS.items():
        for h in headers:
            if norm(h) in syn:
                out[key] = h
                break
    return out


# -------------------------------------------------------------------- value cleaning
def parse_date(v, order='dmy'):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, datetime.datetime):
        return v.date()
    if isinstance(v, datetime.date):
        return v
    s = str(v).strip()
    m = re.match(r'^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})', s)
    try:
        if m:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        m = re.match(r'^(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})', s)
        if m:
            a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
            y = y + 2000 if y < 100 else y
            d, mo = (a, b) if order == 'dmy' else (b, a)
            return datetime.date(y, mo, d)
        m = re.match(r'^(\d{1,2})[ -]([A-Za-z]{3})[a-z]*[ -,]*(\d{4})', s)
        if m and m.group(2).lower() in MONTHS:
            return datetime.date(int(m.group(3)), MONTHS[m.group(2).lower()], int(m.group(1)))
        m = re.match(r'^([A-Za-z]{3})[a-z]* (\d{1,2}),? (\d{4})', s)
        if m and m.group(1).lower() in MONTHS:
            return datetime.date(int(m.group(3)), MONTHS[m.group(1).lower()], int(m.group(2)))
    except ValueError:
        pass
    raise ValueError(s)


def _text(v, n=120):
    if v is None:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return s[:n] or None


def _qty(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return 1
    try:
        f = float(str(v).strip())
    except ValueError:
        raise ValueError(v)
    if not f.is_integer() or f < 1 or f > 10000:
        raise ValueError(v)
    return int(f)


def _wants(meesho_status):
    """What the seller's file says happened, only for clear past-tense words.
    'Ready to ship', 'Out for delivery', 'Not shipped' do NOT count."""
    t = (meesho_status or '').lower()
    if re.search(r'\bnot\b.*\b(shipped|delivered|cancel+ed)\b', t):
        return None
    for rx, ours in ((r'\bdelivered\b', 'delivered'), (r'\bcancel+ed\b', 'cancelled'), (r'\bshipped\b', 'shipped')):
        if re.search(rx, t):
            return ours
    return None


# ------------------------------------------------------------------------ database
def _in(vals):
    return ','.join('"%s"' % str(x).replace('"', '') for x in vals)


def inspect(supa, user_id, storage_path, original_name=None):
    if not storage_path.startswith(user_id + '/'):
        raise GenError('That file is not yours.', 403)
    heads, rows = read_table(supa.download(G.BUCKET_FILES, storage_path), original_name or storage_path)
    saved = supa.select('order_import_settings', 'select=*')
    mapping = auto_map(heads)
    date_order = 'dmy'
    if saved:
        date_order = saved[0].get('date_order') or 'dmy'
        for k, h in (saved[0].get('mapping') or {}).items():
            if h in heads:
                mapping[k] = h
    sample = [{h: _text(r.get(h), 60) for h in heads} for r in rows[:3]]
    return {'headers': heads, 'row_count': len(rows), 'mapping': mapping, 'date_order': date_order,
            'fields': [{'id': k, 'label': l, 'required': r} for k, l, r in FIELDS], 'sample': sample,
            'privacy': 'Only the columns you match are read. Customer names, phones and addresses are never read.'}


def import_orders(supa, user_id, storage_path, mapping, date_order='dmy', dry_run=True, original_name=None):
    if not storage_path.startswith(user_id + '/'):
        raise GenError('That file is not yours.', 403)
    if date_order not in ('dmy', 'mdy'):
        raise GenError('Date order must be dmy or mdy.')
    heads, rows = read_table(supa.download(G.BUCKET_FILES, storage_path), original_name or storage_path)
    allowed = {k for k, _, _ in FIELDS}
    mapping = {k: v for k, v in (mapping or {}).items() if k in allowed and v}
    for k in ('order_ref', 'sku'):
        if k not in mapping:
            raise GenError('Choose which column holds the %s.' % ('order id' if k == 'order_ref' else 'SKU'))
    for k, h in mapping.items():
        if h not in heads:
            raise GenError('The column "%s" is not in this file.' % h)

    issues = []

    def issue(line, text, level='warn'):
        if len(issues) < 300:
            issues.append({'line': line, 'level': level, 'text': text})

    skus = sorted({_text(r.get(mapping['sku'])) for r in rows if _text(r.get(mapping['sku']))})
    refs = sorted({_text(r.get(mapping['order_ref'])) for r in rows if _text(r.get(mapping['order_ref']))})
    variants = {}
    for i in range(0, len(skus), 100):
        for v in supa.select('product_variants', 'sku=in.(%s)&select=id,sku,size,product_id' % _in(skus[i:i + 100])):
            variants[v['sku']] = v
    prods = {}
    pids = sorted({v['product_id'] for v in variants.values()})
    for i in range(0, len(pids), 100):
        for p in supa.select('products', 'id=in.(%s)&select=id,category' % ','.join(pids[i:i + 100])):
            prods[p['id']] = p
    existing = {}
    for i in range(0, len(refs), 100):
        for o in supa.select('orders', 'order_ref=in.(%s)&select=*' % _in(refs[i:i + 100])):
            existing[(o['order_ref'], o['sku'])] = o

    new_rows, updates, seen, skipped, confirm_needed = [], [], set(), 0, 0
    for n, r in enumerate(rows, start=2):
        ref, sku = _text(r.get(mapping['order_ref'])), _text(r.get(mapping['sku']))
        if not ref or not sku:
            skipped += 1; issue(n, 'Skipped: order id or SKU is empty.'); continue
        if (ref, sku) in seen:
            skipped += 1; issue(n, 'Skipped: %s / %s appears twice in the file.' % (ref, sku)); continue
        seen.add((ref, sku))
        try:
            qty = _qty(r.get(mapping['qty'])) if 'qty' in mapping else 1
        except ValueError:
            skipped += 1; issue(n, 'Skipped %s: quantity is not a whole number.' % ref); continue
        dates = {}
        for k in ('order_date', 'dispatch_by'):
            if k in mapping:
                try:
                    d = parse_date(r.get(mapping[k]), date_order)
                    dates[k] = d.isoformat() if d else None
                except ValueError as e:
                    dates[k] = None
                    issue(n, '%s: could not read the date "%s". Left empty.' % (ref, e))
        v = variants.get(sku)
        if not v:
            issue(n, '%s: SKU %s is not in your catalog. Stock will not move for this order.' % (ref, sku))
        fields = {'meesho_status': _text(r.get(mapping.get('meesho_status'))) if 'meesho_status' in mapping else None,
                  'tracking_id': _text(r.get(mapping.get('tracking_id'))) if 'tracking_id' in mapping else None,
                  'courier': _text(r.get(mapping.get('courier'))) if 'courier' in mapping else None,
                  'order_date': dates.get('order_date'), 'dispatch_by': dates.get('dispatch_by')}
        old = existing.get((ref, sku))
        if old:
            patch = {k: val for k, val in fields.items() if val is not None and val != old.get(k)}
            if qty != old['qty']:
                if old['stock_state'] == 'none' and old['status'] in OPEN:
                    patch['qty'] = qty
                else:
                    issue(n, '%s: quantity in the file (%d) differs from %d, but stock is already handled. Not changed.' % (ref, qty, old['qty']))
            if v and not old.get('variant_id'):
                patch.update({'variant_id': v['id'], 'product_id': v['product_id'], 'category': prods.get(v['product_id'], {}).get('category')})
            w = _wants(patch.get('meesho_status') or old.get('meesho_status'))
            if w and w != old['status'] and old['status'] != 'cancelled':
                confirm_needed += 1
            if patch:
                updates.append((old, patch))
        else:
            row = {'user_id': user_id, 'order_ref': ref, 'sku': sku, 'qty': qty, 'source': 'csv_import',
                   'size': _text(r.get(mapping.get('size'))) if 'size' in mapping else (v or {}).get('size'),
                   'colour': _text(r.get(mapping.get('colour'))) if 'colour' in mapping else None,
                   'variant_id': v['id'] if v else None, 'product_id': v['product_id'] if v else None,
                   'category': prods.get(v['product_id'], {}).get('category') if v else None}
            row.update({k: val for k, val in fields.items() if val is not None})
            if _wants(row.get('meesho_status')):
                confirm_needed += 1
            new_rows.append(row)

    res = {'dry_run': dry_run, 'rows_read': len(rows), 'new': len(new_rows), 'updated': len(updates), 'skipped': skipped,
           'unmatched_sku': sum(1 for x in new_rows if not x['variant_id']), 'needs_your_confirmation': confirm_needed,
           'issues': issues, 'sample': [{k: x.get(k) for k in ('order_ref', 'sku', 'qty', 'dispatch_by')} for x in new_rows[:5]]}
    if dry_run:
        return res
    imp = supa.insert('order_imports', {'user_id': user_id, 'file_name': (original_name or '')[:120], 'row_count': len(rows),
                                        'new_count': len(new_rows), 'updated_count': len(updates),
                                        'skipped_count': skipped, 'issues': issues[:100]})
    for x in new_rows:
        x['import_id'] = imp['id']
    for i in range(0, len(new_rows), 200):
        made = supa.insert_many('orders', new_rows[i:i + 200])
        supa.insert_many('order_events', [{'user_id': user_id, 'order_id': o['id'], 'event': 'imported',
                                           'detail': {'file': original_name, 'meesho_status': o.get('meesho_status'),
                                                      'source': 'csv_import'}} for o in made])
    for old, patch in updates:
        supa.update('orders', 'id=eq.%s' % old['id'], dict(patch, updated_at=_now()))
        supa.insert('order_events', {'user_id': user_id, 'order_id': old['id'], 'event': 'import_update',
                                     'detail': {'changed': sorted(patch), 'file': original_name}})
    supa.upsert('order_import_settings', [{'user_id': user_id, 'mapping': mapping, 'date_order': date_order,
                                           'updated_at': _now()}], 'user_id')
    res['import_id'] = imp['id']
    return res


def add_manual(supa, user_id, order_ref, sku, qty=1, dispatch_by=None):
    ref, sk = _text(order_ref), _text(sku)
    if not ref or not sk:
        raise GenError('Order id and SKU are needed.')
    try:
        q = _qty(qty)
    except ValueError:
        raise GenError('Quantity must be a whole number, 1 or more.')
    try:
        d = parse_date(dispatch_by, 'dmy') if dispatch_by else None
    except ValueError:
        raise GenError('The dispatch date is not a date.')
    if supa.select('orders', 'order_ref=eq.%s&sku=eq.%s&select=id' % (ref.replace('&', ''), sk.replace('&', ''))):
        raise GenError('This order and SKU already exist.')
    v = (supa.select('product_variants', 'sku=eq.%s&select=id,size,product_id' % sk.replace('&', '')) or [None])[0]
    cat = None
    if v:
        p = supa.select('products', 'id=eq.%s&select=category' % v['product_id'])
        cat = p[0]['category'] if p else None
    o = supa.insert('orders', {'user_id': user_id, 'order_ref': ref, 'sku': sk, 'qty': q, 'source': 'manual',
                               'dispatch_by': d.isoformat() if d else None, 'size': v['size'] if v else None,
                               'variant_id': v['id'] if v else None, 'product_id': v['product_id'] if v else None,
                               'category': cat})
    supa.insert('order_events', {'user_id': user_id, 'order_id': o['id'], 'event': 'added_by_hand', 'detail': {'source': 'manual'}})
    return {'order_id': o['id'], 'sku_in_catalog': bool(v)}


# ------------------------------------------------------------------------- actions
def _log(supa, user_id, o, event, detail):
    supa.insert('order_events', {'user_id': user_id, 'order_id': o['id'], 'event': event, 'detail': detail})


def _stock(supa, user_id, o, op):
    return I.move(supa, user_id, o['variant_id'], op, o['qty'], 'Order %s' % o['order_ref'], source='order_event', ref=o['id'])


def act(supa, user_id, order_ids, action, tracking_id=None, courier=None):
    if action not in ('ready', 'reserve', 'ship', 'deliver', 'cancel'):
        raise GenError('Unknown action.')
    if not order_ids:
        raise GenError('Choose at least one order.')
    orders = supa.select('orders', 'id=in.(%s)&select=*' % G._ids(order_ids))
    done, refused = [], []

    def no(o, why):
        refused.append({'order_id': o['id'], 'order_ref': o['order_ref'], 'reason': why})
    for o in orders:
        st, ss = o['status'], o['stock_state']
        patch, detail = {}, {'source': 'seller'}
        try:
            if action == 'ready':
                if st != 'new':
                    no(o, 'Only new orders can be marked ready.'); continue
                patch = {'status': 'ready_to_ship'}
            elif action == 'reserve':
                if st not in OPEN or ss != 'none':
                    no(o, 'Stock can only be reserved once, for an open order.'); continue
                if not o['variant_id']:
                    no(o, 'This SKU is not in your catalog, so there is no stock to reserve.'); continue
                _stock(supa, user_id, o, 'reserve')
                patch = {'stock_state': 'reserved'}
            elif action == 'ship':
                if st not in OPEN:
                    no(o, 'Only open orders can be shipped.'); continue
                if o['variant_id']:
                    if ss == 'none':
                        _stock(supa, user_id, o, 'reserve')
                        # remember the reservation at once, so a later failure can never leave stock held without a record
                        supa.update('orders', 'id=eq.%s&stock_state=eq.none' % o['id'], {'stock_state': 'reserved'})
                        ss = 'reserved'
                    _stock(supa, user_id, o, 'ship')
                    patch = {'stock_state': 'shipped'}
                else:
                    detail['note'] = 'SKU not in catalog: no stock was moved.'
                patch.update({'status': 'shipped'})
                if tracking_id:
                    patch['tracking_id'] = _text(tracking_id, 60)
                if courier:
                    patch['courier'] = _text(courier, 60)
            elif action == 'deliver':
                if st != 'shipped':
                    no(o, 'Only shipped orders can be marked delivered.'); continue
                patch = {'status': 'delivered'}
            elif action == 'cancel':
                if st not in OPEN:
                    no(o, 'Only open orders can be cancelled here. Shipped orders go through Returns.'); continue
                if ss == 'reserved':
                    _stock(supa, user_id, o, 'release')
                    patch = {'stock_state': 'released'}
                patch['status'] = 'cancelled'
        except GenError as e:
            no(o, str(e)); continue
        patch['updated_at'] = _now()
        guard = 'id=eq.%s&status=eq.%s&stock_state=eq.%s' % (o['id'], st, ss)
        supa.update('orders', guard, patch)
        _log(supa, user_id, o, action, dict(detail, **{k: v for k, v in patch.items() if k != 'updated_at'}))
        done.append(o['id'])
    found = {o['id'] for o in orders}
    refused += [{'order_id': x, 'order_ref': None, 'reason': 'Not found.'} for x in order_ids if x not in found]
    return {'changed': done, 'refused': refused}


def set_tracking(supa, user_id, order_id, tracking_id, courier=None):
    G._ids([order_id])
    rows = supa.select('orders', 'id=eq.%s&select=*' % order_id)
    if not rows:
        raise GenError('Order not found.', 404)
    t = _text(tracking_id, 60)
    if not t:
        raise GenError('Type the tracking number.')
    supa.update('orders', 'id=eq.%s' % order_id, {'tracking_id': t, 'courier': _text(courier, 60), 'updated_at': _now()})
    _log(supa, user_id, rows[0], 'tracking', {'tracking_id': t, 'courier': _text(courier, 60), 'source': 'seller'})
    return {'tracking_id': t}


# ------------------------------------------------------------------ alerts, reports
def alerts(supa, today=None):
    today = today or today_ist()
    out = []
    open_orders = supa.select('orders', 'status=in.(new,ready_to_ship)&select=*')
    for o in open_orders:
        label = '%s (%s)' % (o['order_ref'], o['sku'])
        if o.get('dispatch_by'):
            d = datetime.date.fromisoformat(str(o['dispatch_by'])[:10])
            if d < today:
                out.append({'level': 'error', 'kind': 'overdue', 'order_id': o['id'],
                            'text': '%s is %d day(s) past its dispatch date (%s).' % (label, (today - d).days, d.isoformat())})
            elif d == today:
                out.append({'level': 'warn', 'kind': 'due_today', 'order_id': o['id'], 'text': '%s must be dispatched today.' % label})
            elif d == today + datetime.timedelta(days=1):
                out.append({'level': 'warn', 'kind': 'due_tomorrow', 'order_id': o['id'], 'text': '%s is due tomorrow.' % label})
        else:
            out.append({'level': 'warn', 'kind': 'no_deadline', 'order_id': o['id'], 'text': '%s has no dispatch date.' % label})
        if not o.get('variant_id'):
            out.append({'level': 'warn', 'kind': 'sku_unmatched', 'order_id': o['id'],
                        'text': '%s: SKU not in your catalog.' % label})
        w = _wants(o.get('meesho_status'))
        if w and w != o['status']:
            out.append({'level': 'warn', 'kind': 'file_differs', 'order_id': o['id'],
                        'text': '%s: your Meesho file says "%s" but you have not confirmed it here.' % (label, o['meesho_status'])})
    order = {'error': 0, 'warn': 1}
    return sorted(out, key=lambda a: (order[a['level']], a['kind']))


def summary(supa, date_from=None, date_to=None, category=None):
    for d in (date_from, date_to):
        if d:
            try:
                datetime.date.fromisoformat(d)
            except ValueError:
                raise GenError('Dates must look like 2026-12-30.')
    rows = supa.select('orders', 'select=*')
    today = today_ist()
    by_status, by_day, qty_by_status, overdue = {}, {}, {}, 0
    for o in rows:
        d = (o.get('order_date') or '')[:10]
        if date_from and (not d or d < date_from):
            continue
        if date_to and (not d or d > date_to):
            continue
        if category and o.get('category') != category:
            continue
        by_status[o['status']] = by_status.get(o['status'], 0) + 1
        qty_by_status[o['status']] = qty_by_status.get(o['status'], 0) + o['qty']
        if d:
            by_day[d] = by_day.get(d, 0) + 1
        if o['status'] in OPEN and o.get('dispatch_by') and datetime.date.fromisoformat(str(o['dispatch_by'])[:10]) < today:
            overdue += 1
    return {'orders': sum(by_status.values()), 'by_status': by_status, 'units_by_status': qty_by_status,
            'by_day': dict(sorted(by_day.items())), 'overdue': overdue}
