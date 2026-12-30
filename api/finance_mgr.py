"""Phase 9b: settlements (money received) from the seller's own statement file.

HONEST DESIGN NOTE
We have no connection to Meesho's payments. Every rupee value here comes from (a) a statement file the seller
downloads from Meesho and imports, or (b) a number the seller types. We never compute a missing value silently:
  * net amount from the file is stored as-is ('file'),
  * if the file has no net column, net = gross - deductions - refund is stored and LABELLED 'computed',
    and only when gross and at least one of deductions/refund are present,
  * anything else is skipped and reported.
We never start a payment or a refund. Totals are sums of stored values only, and rows with missing parts are counted.
"""
import datetime
import hashlib
import re
from decimal import Decimal, InvalidOperation

import catalog_gen as G
import orders_mgr as O
from catalog_gen import GenError, norm

FIELDS = [
    ('order_ref', 'Order ID', True), ('sku', 'SKU', False), ('settlement_date', 'Payment / settlement date', True),
    ('gross_sale', 'Sale amount (gross)', False), ('deductions', 'Deductions / fees (total)', False),
    ('refund', 'Refund / return amount', False), ('net_amount', 'Amount paid to you (net)', False),
    ('payment_ref', 'Payment reference / UTR', False),
]
SYNONYMS = {
    'order_ref': ['order id', 'order no', 'order number', 'sub order no', 'suborder no', 'sub order id', 'sub order number'],
    'sku': ['sku', 'sku id', 'seller sku', 'supplier sku'],
    'settlement_date': ['payment date', 'settlement date', 'payout date', 'paid on', 'date of payment'],
    'gross_sale': ['gross amount', 'sale amount', 'gross sale', 'selling price', 'order value', 'gross sales'],
    'deductions': ['deductions', 'total deductions', 'fees', 'total fees', 'platform fees', 'commission'],
    'refund': ['refund', 'refund amount', 'return amount', 'returns'],
    'net_amount': ['net amount', 'settlement amount', 'payable amount', 'amount paid', 'net settlement', 'final settlement amount'],
    'payment_ref': ['utr', 'utr number', 'payment reference', 'payment id', 'transaction id', 'reference number'],
}
DELAY_DAYS = 15   # our own reminder setting, not a Meesho rule
TWO = Decimal('0.01')


def money(v):
    """Rupee text -> Decimal, or None if empty. Raises ValueError for anything that is not clearly a number."""
    if v is None:
        return None
    if isinstance(v, bool):
        raise ValueError(v)
    if isinstance(v, (int, float)):
        d = Decimal(str(v))
    else:
        s = str(v).strip()
        if s in ('', '-', '--', 'NA', 'N/A', 'na', 'n/a'):
            return None
        neg = s.startswith('(') and s.endswith(')')
        s = re.sub(r'(?i)(rs\.?|inr|₹)', '', s).replace(',', '').replace('(', '').replace(')', '').strip()
        try:
            d = Decimal(s)
        except InvalidOperation:
            raise ValueError(v)
        d = -d if neg else d
    if abs(d) > Decimal('100000000'):
        raise ValueError(v)
    return d.quantize(TWO)


def _f(d):
    return None if d is None else float(d)


def _key(*parts):
    return hashlib.sha1('|'.join('' if p is None else str(p) for p in parts).encode()).hexdigest()[:32]


def _audit(supa, user_id, event, ref, detail):
    supa.insert('finance_audit', {'user_id': user_id, 'event': event, 'ref': ref, 'detail': detail})


def inspect(supa, user_id, storage_path, original_name=None):
    if not storage_path.startswith(user_id + '/'):
        raise GenError('That file is not yours.', 403)
    heads, rows = O.read_table(supa.download(G.BUCKET_FILES, storage_path), original_name or storage_path)
    mapping = {}
    for key, syn in SYNONYMS.items():
        for h in heads:
            if norm(h) in syn:
                mapping[key] = h
                break
    saved = supa.select('settlement_import_settings', 'select=*')
    date_order = 'dmy'
    if saved:
        date_order = saved[0].get('date_order') or 'dmy'
        for k, h in (saved[0].get('mapping') or {}).items():
            if h in heads:
                mapping[k] = h
    return {'headers': heads, 'row_count': len(rows), 'mapping': mapping, 'date_order': date_order,
            'fields': [{'id': k, 'label': l, 'required': r} for k, l, r in FIELDS],
            'sample': [{h: O._text(r.get(h), 40) for h in heads} for r in rows[:3]],
            'note': 'Only the columns you match are read. Check that "Amount paid to you" is the money you actually received.'}


def import_statement(supa, user_id, storage_path, mapping, date_order='dmy', dry_run=True, original_name=None):
    if not storage_path.startswith(user_id + '/'):
        raise GenError('That file is not yours.', 403)
    if date_order not in ('dmy', 'mdy'):
        raise GenError('Date order must be dmy or mdy.')
    heads, rows = O.read_table(supa.download(G.BUCKET_FILES, storage_path), original_name or storage_path)
    allowed = {k for k, _, _ in FIELDS}
    mapping = {k: v for k, v in (mapping or {}).items() if k in allowed and v}
    for k in ('order_ref', 'settlement_date'):
        if k not in mapping:
            raise GenError('Choose which column holds the %s.' % ('order id' if k == 'order_ref' else 'payment date'))
    if not ({'net_amount', 'gross_sale'} & set(mapping)):
        raise GenError('Choose at least the "Amount paid to you" column, or the sale amount column.')
    for h in mapping.values():
        if h not in heads:
            raise GenError('The column "%s" is not in this file.' % h)
    issues = []

    def issue(line, text):
        if len(issues) < 300:
            issues.append({'line': line, 'text': text})
    out, seen, skipped = [], set(), 0
    for n, r in enumerate(rows, start=2):
        ref = O._text(r.get(mapping['order_ref']))
        if not ref:
            skipped += 1; issue(n, 'Skipped: order id is empty.'); continue
        try:
            d = O.parse_date(r.get(mapping['settlement_date']), date_order)
        except ValueError as e:
            skipped += 1; issue(n, 'Skipped %s: could not read the date "%s".' % (ref, e)); continue
        if not d:
            skipped += 1; issue(n, 'Skipped %s: the payment date is empty.' % ref); continue
        vals = {}
        bad = False
        for k in ('gross_sale', 'deductions', 'refund', 'net_amount'):
            if k in mapping:
                try:
                    vals[k] = money(r.get(mapping[k]))
                except ValueError as e:
                    skipped += 1; bad = True; issue(n, 'Skipped %s: "%s" is not an amount (%s).' % (ref, e, k)); break
        if bad:
            continue
        g, ded, ref_amt, net = vals.get('gross_sale'), vals.get('deductions'), vals.get('refund'), vals.get('net_amount')
        src = 'file'
        if net is None:
            if g is not None and (ded is not None or ref_amt is not None):
                net, src = g - (ded or 0) - (ref_amt or 0), 'computed'
            else:
                skipped += 1; issue(n, 'Skipped %s: no net amount, and not enough numbers to work it out.' % ref); continue
        elif g is not None and (ded is not None or ref_amt is not None) and abs(g - (ded or 0) - (ref_amt or 0) - net) > Decimal('0.05'):
            issue(n, '%s: sale - deductions - refund does not equal the amount paid. Stored as in your file.' % ref)
        sku = O._text(r.get(mapping.get('sku'))) if 'sku' in mapping else None
        pay = O._text(r.get(mapping.get('payment_ref'))) if 'payment_ref' in mapping else None
        key = _key(ref, sku, d.isoformat(), pay, net)
        if key in seen:
            skipped += 1; issue(n, 'Skipped %s: the same payment line appears twice in the file.' % ref); continue
        seen.add(key)
        out.append({'row_key': key, 'order_ref': ref, 'sku': sku, 'settlement_date': d.isoformat(), 'gross_sale': _f(g),
                    'deductions': _f(ded), 'refund': _f(ref_amt), 'net_amount': _f(net.quantize(TWO)), 'net_source': src,
                    'payment_ref': pay, 'source': 'statement_import'})
    existing = set()
    keys = [x['row_key'] for x in out]
    for i in range(0, len(keys), 100):
        existing |= {r['row_key'] for r in supa.select('settlements', 'row_key=in.(%s)&select=row_key' % ','.join(keys[i:i + 100]))}
    fresh = [x for x in out if x['row_key'] not in existing]
    res = {'dry_run': dry_run, 'rows_read': len(rows), 'new': len(fresh), 'already_saved': len(out) - len(fresh),
           'skipped': skipped, 'computed_net_rows': sum(1 for x in fresh if x['net_source'] == 'computed'),
           'net_total_new': float(sum((Decimal(str(x['net_amount'])) for x in fresh), Decimal(0))), 'issues': issues}
    if dry_run:
        return res
    imp = supa.insert('settlement_imports', {'user_id': user_id, 'file_name': (original_name or '')[:120], 'row_count': len(rows),
                                             'new_count': len(fresh), 'skipped_count': skipped, 'issues': issues[:100]})
    for x in fresh:
        x['user_id'], x['import_id'] = user_id, imp['id']
    for i in range(0, len(fresh), 200):
        supa.insert_many('settlements', fresh[i:i + 200])
    supa.upsert('settlement_import_settings', [{'user_id': user_id, 'mapping': mapping, 'date_order': date_order,
                                                'updated_at': O._now()}], 'user_id')
    _audit(supa, user_id, 'statement_imported', imp['id'], {'file': original_name, 'new': len(fresh), 'skipped': skipped,
                                                              'net_total': res['net_total_new']})
    res['import_id'] = imp['id']
    return res


def add_manual(supa, user_id, order_ref, settlement_date, net_amount, gross_sale=None, deductions=None, refund=None, payment_ref=None):
    ref = O._text(order_ref)
    if not ref:
        raise GenError('Order id is needed.')
    try:
        d = O.parse_date(settlement_date, 'dmy')
        net, g, ded, rf = money(net_amount), money(gross_sale), money(deductions), money(refund)
    except ValueError as e:
        raise GenError('"%s" is not a valid date or amount.' % e)
    if not d or net is None:
        raise GenError('The date and the amount paid are needed.')
    pay = O._text(payment_ref)
    key = _key(ref, None, d.isoformat(), pay, net)
    if supa.select('settlements', 'row_key=eq.%s&select=id' % key):
        raise GenError('This payment is already recorded.')
    row = supa.insert('settlements', {'user_id': user_id, 'row_key': key, 'order_ref': ref, 'settlement_date': d.isoformat(),
                                      'gross_sale': _f(g), 'deductions': _f(ded), 'refund': _f(rf), 'net_amount': _f(net),
                                      'net_source': 'typed', 'payment_ref': pay, 'source': 'manual'})
    _audit(supa, user_id, 'payment_typed', row['id'], {'order_ref': ref, 'net_amount': _f(net)})
    return {'settlement_id': row['id']}


def delete_import(supa, user_id, import_id):
    """Undo a wrong import. The audit trail keeps a line about it."""
    G._ids([import_id])
    imp = supa.select('settlement_imports', 'id=eq.%s&select=*' % import_id)
    if not imp:
        raise GenError('Import not found.', 404)
    rows = supa.select('settlements', 'import_id=eq.%s&select=id,net_amount' % import_id)
    total = float(sum((Decimal(str(r['net_amount'])) for r in rows), Decimal(0)))
    supa.delete('settlements', 'import_id=eq.%s' % import_id)
    supa.delete('settlement_imports', 'id=eq.%s' % import_id)
    _audit(supa, user_id, 'import_removed', import_id, {'file': imp[0].get('file_name'), 'rows': len(rows), 'net_total': total})
    return {'removed': len(rows)}


def compare(supa, today=None, delay_days=DELAY_DAYS):
    """Which orders have been paid, which are late, and which payments match no order."""
    today = today or O.today_ist()
    orders = [o for o in supa.select('orders', 'status=in.(shipped,delivered)&select=*')]
    settles = supa.select('settlements', 'select=order_ref,net_amount,settlement_date')
    paid = {}
    for s in settles:
        paid.setdefault(s['order_ref'], Decimal(0))
        paid[s['order_ref']] += Decimal(str(s['net_amount']))
    refs = {o['order_ref'] for o in orders}
    unpaid, late, ok = [], [], 0
    for o in orders:
        if o['order_ref'] in paid:
            ok += 1
            continue
        base = o.get('order_date') or str(o.get('created_at') or '')[:10]
        try:
            age = (today - datetime.date.fromisoformat(str(base)[:10])).days
        except ValueError:
            age = 0
        item = {'order_ref': o['order_ref'], 'sku': o['sku'], 'status': o['status'], 'days_since_order': age}
        (late if age >= delay_days else unpaid).append(item)
    stray = [{'order_ref': r, 'net_amount': float(v)} for r, v in sorted(paid.items()) if r not in refs]
    return {'orders_checked': len(orders), 'with_payment': ok, 'waiting': unpaid, 'late': late,
            'payments_without_order': stray, 'delay_days': delay_days,
            'note': 'An order counts as late after %d days without a payment line. This is your reminder setting, not a Meesho rule.' % delay_days}


def report(supa, group='day', date_from=None, date_to=None):
    if group not in ('day', 'month'):
        raise GenError('Group must be day or month.')
    for d in (date_from, date_to):
        if d:
            try:
                datetime.date.fromisoformat(d)
            except ValueError:
                raise GenError('Dates must look like 2026-12-30.')
    rows = supa.select('settlements', 'select=*')
    agg, tot = {}, {k: Decimal(0) for k in ('gross', 'deductions', 'refund', 'net')}
    missing = {'gross': 0, 'deductions': 0, 'refund': 0}
    for s in rows:
        d = str(s.get('settlement_date') or '')[:10]
        if (date_from and d < date_from) or (date_to and d > date_to):
            continue
        key = d if group == 'day' else d[:7]
        a = agg.setdefault(key, {'period': key, 'payments': 0, 'gross': Decimal(0), 'deductions': Decimal(0),
                                 'refund': Decimal(0), 'net': Decimal(0)})
        a['payments'] += 1
        a['net'] += Decimal(str(s['net_amount']))
        tot['net'] += Decimal(str(s['net_amount']))
        for src, dst in (('gross_sale', 'gross'), ('deductions', 'deductions'), ('refund', 'refund')):
            if s.get(src) is None:
                missing[dst] += 1
            else:
                a[dst] += Decimal(str(s[src])); tot[dst] += Decimal(str(s[src]))
    lines = [dict({k: (float(v) if isinstance(v, Decimal) else v) for k, v in a.items()}) for _, a in sorted(agg.items())]
    return {'group': group, 'lines': lines, 'totals': {k: float(v) for k, v in tot.items()},
            'payments': sum(a['payments'] for a in agg.values()), 'rows_missing': missing,
            'note': 'Totals add only the values that are stored. Rows where gross, deductions or refund are missing '
                    '(see rows_missing) are not included in that column, so those columns can be lower than the truth. '
                    'This is money received, not profit.'}
