"""Phase 10: sales analytics, profit and reports.

RULES (read these before trusting any number)
* Sales (orders, units) come from the orders in the app: shipped or delivered orders count as sold. Orders the seller
  never confirmed as shipped are not "sold" here.
* "Money received" (gross, fees, refunds, net) comes only from imported or typed payment lines (Phase 9).
* "Listed value" is quantity x your CURRENT listed selling price. It is an estimate, not money received.
* PROFIT is calculated only when it can be done honestly:
    profit = net money received - cost of the goods for those orders - expenses typed for the period.
  If any paid order has no cost (product not in the app, or no purchase cost entered) profit is NOT shown as a number.
  We show the partial figure for the paid orders that do have costs, and how many are missing.
  Goods that came back and were inspected as good are not charged as cost (they are back in stock).
* Gross sales are never called profit.
* Expenses are business-wide: they are not split by category or product.
Slow-moving limits (days, units) are the app's own settings, not Meesho rules.
"""
import datetime
import io
from decimal import Decimal

import catalog_gen as G
import orders_mgr as O
from catalog_gen import GenError

SOLD = ('shipped', 'delivered')
EXPENSE_CATEGORIES = ('packaging', 'shipping', 'advertising', 'tools', 'salary', 'rent', 'other')
SLOW_DAYS = 30
SLOW_MAX_UNITS = 0
TWO = Decimal('0.01')


def D(v):
    return Decimal(str(v)) if v is not None else None


def _f(d):
    return float(d.quantize(TWO)) if d is not None else None


def _day(s):
    return str(s or '')[:10]


def period_key(day, group):
    if not day:
        return ''
    if group == 'day':
        return day
    d = datetime.date.fromisoformat(day)
    if group == 'week':
        return (d - datetime.timedelta(days=d.weekday())).isoformat()   # Monday of that week
    if group == 'month':
        return day[:7]
    raise GenError('Group must be day, week or month.')


def _in_range(day, date_from, date_to):
    if not day:
        return not (date_from or date_to)
    return not ((date_from and day < date_from) or (date_to and day > date_to))


def compute(data, date_from=None, date_to=None, category=None, product_id=None, group='day', today=None):
    """Pure calculation. `data` holds plain lists: orders, settlements, returns, products, variants, pricing, expenses."""
    today = today or O.today_ist()
    for d in (date_from, date_to):
        if d:
            try:
                datetime.date.fromisoformat(d)
            except ValueError:
                raise GenError('Dates must look like 2026-12-30.')
    if group not in ('day', 'week', 'month'):
        raise GenError('Group must be day, week or month.')
    prods = {p['id']: p for p in data['products']}
    price = {p['product_id']: p for p in data['pricing']}

    def odate(o):
        return _day(o.get('order_date')) or _day(o.get('created_at'))

    orders = [o for o in data['orders']
              if _in_range(odate(o), date_from, date_to)
              and (not category or o.get('category') == category)
              and (not product_id or o.get('product_id') == product_id)]
    by_status, units_status = {}, {}
    trend, per_cat, per_prod = {}, {}, {}
    listed, no_price = Decimal(0), 0
    for o in orders:
        by_status[o['status']] = by_status.get(o['status'], 0) + 1
        units_status[o['status']] = units_status.get(o['status'], 0) + o['qty']
        k = period_key(odate(o), group)
        t = trend.setdefault(k, {'period': k, 'orders': 0, 'units_sold': 0, 'net_received': Decimal(0)})
        t['orders'] += 1
        cat = o.get('category') or 'unknown'
        c = per_cat.setdefault(cat, {'category': cat, 'orders': 0, 'units_sold': 0, 'units_returned': 0, 'listed_value': Decimal(0),
                                      'net_received': Decimal(0)})
        pid = o.get('product_id') or ('sku:' + o['sku'])
        pr = per_prod.setdefault(pid, {'product_id': o.get('product_id'), 'name': None, 'sku': None, 'category': cat,
                                       'orders': 0, 'units_sold': 0, 'units_returned': 0, 'units_rto': 0})
        c['orders'] += 1
        pr['orders'] += 1
        if o['status'] in SOLD:
            t['units_sold'] += o['qty']
            c['units_sold'] += o['qty']
            pr['units_sold'] += o['qty']
            p = price.get(o.get('product_id'))
            if p and p.get('selling_price') is not None:
                v = D(p['selling_price']) * o['qty']
                listed += v
                c['listed_value'] += v
            else:
                no_price += 1
    for pid, pr in per_prod.items():
        p = prods.get(pr['product_id'])
        pr['name'] = (p.get('title') or p.get('label')) if p else pid
        pr['sku'] = p.get('sku') if p else None

    # returns linked to the orders above
    key_to_order = {(o['order_ref'], o['sku']): o for o in orders}
    ret_by_status = {'return': 0, 'rto': 0}
    reasons = {}
    for r in data['returns']:
        if r['status'] == 'cancelled':
            continue
        o = key_to_order.get((r['order_ref'], r['sku']))
        if not o:
            continue
        pid = o.get('product_id') or ('sku:' + o['sku'])
        ret_by_status[r['kind']] += r['qty']
        per_prod[pid]['units_returned' if r['kind'] == 'return' else 'units_rto'] += r['qty']
        if r['kind'] == 'return':
            per_cat[o.get('category') or 'unknown']['units_returned'] += r['qty']
        if r.get('reason'):
            reasons[r['reason']] = reasons.get(r['reason'], 0) + r['qty']

    def rate(n, d):
        return round(100.0 * n / d, 1) if d else None
    products = []
    for pr in per_prod.values():
        pr['return_rate_percent'] = rate(pr['units_returned'], pr['units_sold'])
        pr['rto_rate_percent'] = rate(pr['units_rto'], pr['units_sold'])
        products.append(pr)
    products.sort(key=lambda x: (-x['units_sold'], x['name'] or ''))
    best = [p for p in products if p['units_sold'] > 0][:10]

    # money received (statement lines), tied to the same order filters
    ref_orders = {}
    for o in data['orders']:
        ref_orders.setdefault(o['order_ref'], []).append(o)
    filt_refs = {o['order_ref'] for o in orders}
    sets = [s for s in data['settlements'] if _in_range(_day(s.get('settlement_date')), date_from, date_to)]
    linked_filter = bool(category or product_id)
    gross = ded = refund = net = Decimal(0)
    miss = {'gross': 0, 'deductions': 0, 'refund': 0}
    lines, unlinked = 0, 0
    used = []
    for s in sets:
        if linked_filter and s['order_ref'] not in filt_refs:
            if s['order_ref'] not in ref_orders:
                unlinked += 1
            continue
        lines += 1
        used.append(s)
        net += D(s['net_amount'])
        for src, name in (('gross_sale', 'gross'), ('deductions', 'deductions'), ('refund', 'refund')):
            if s.get(src) is None:
                miss[name] += 1
        gross += D(s['gross_sale']) if s.get('gross_sale') is not None else 0
        ded += D(s['deductions']) if s.get('deductions') is not None else 0
        refund += D(s['refund']) if s.get('refund') is not None else 0
        k = period_key(_day(s['settlement_date']), group)
        trend.setdefault(k, {'period': k, 'orders': 0, 'units_sold': 0, 'net_received': Decimal(0)})['net_received'] += D(s['net_amount'])
        os_ = ref_orders.get(s['order_ref'])
        if os_:
            cat = os_[0].get('category') or 'unknown'
            per_cat.setdefault(cat, {'category': cat, 'orders': 0, 'units_sold': 0, 'units_returned': 0,
                                     'listed_value': Decimal(0), 'net_received': Decimal(0)})['net_received'] += D(s['net_amount'])

    # expenses (business-wide)
    exp_total, exp_by_cat, exp_n = Decimal(0), {}, 0
    for e in data['expenses']:
        if _in_range(_day(e['spent_on']), date_from, date_to):
            exp_total += D(e['amount']); exp_n += 1
            exp_by_cat[e['category']] = exp_by_cat.get(e['category'], Decimal(0)) + D(e['amount'])

    # profit (only when honest)
    ret_good = {}
    for r in data['returns']:
        if r['status'] == 'inspected':
            ret_good[(r['order_ref'], r['sku'])] = ret_good.get((r['order_ref'], r['sku']), 0) + r['good_qty']
    cost_total, net_with_cost, paid_refs = Decimal(0), Decimal(0), {}
    for s in used:
        paid_refs.setdefault(s['order_ref'], Decimal(0))
        paid_refs[s['order_ref']] += D(s['net_amount'])
    missing_refs = []
    for ref, n in paid_refs.items():
        group_orders = ref_orders.get(ref)
        if not group_orders:
            missing_refs.append({'order_ref': ref, 'why': 'The order is not in the app.'}); continue
        total, ok = Decimal(0), True
        for o in group_orders:
            p = price.get(o.get('product_id'))
            if not p or p.get('purchase_cost') is None:
                ok = False; break
            units = o['qty'] - ret_good.get((o['order_ref'], o['sku']), 0)
            total += (D(p['purchase_cost']) + D(p.get('packaging_cost') or 0)) * max(units, 0)
        if not ok:
            missing_refs.append({'order_ref': ref, 'why': 'No purchase cost entered for the product.'}); continue
        cost_total += total
        net_with_cost += n
    complete = bool(paid_refs) and not missing_refs
    profit = {'complete': complete, 'net_received': _f(net), 'cost_of_goods': _f(cost_total), 'expenses': _f(exp_total),
              'profit': _f(net - cost_total - exp_total) if complete else None,
              'partial_profit_before_expenses': _f(net_with_cost - cost_total) if paid_refs and missing_refs else None,
              'paid_orders_checked': len(paid_refs), 'paid_orders_missing_cost': len(missing_refs),
              'missing_cost_examples': missing_refs[:10], 'expense_lines': exp_n}
    if not paid_refs:
        profit['why_not'] = 'There are no payment lines in this period, so profit cannot be worked out.'
    elif missing_refs:
        profit['why_not'] = '%d paid order(s) have no cost. Enter the purchase cost for those products.' % len(missing_refs)
    elif exp_n == 0:
        profit['warning'] = 'No expenses are recorded for this period, so profit is before any expenses.'

    # slow-moving stock (relative to today, not to the filter)
    sold_recent, last_sale = {}, {}
    cutoff = (today - datetime.timedelta(days=SLOW_DAYS)).isoformat()
    for o in data['orders']:
        if o['status'] in SOLD and o.get('product_id'):
            d = odate(o)
            if d >= cutoff:
                sold_recent[o['product_id']] = sold_recent.get(o['product_id'], 0) + o['qty']
            if d > last_sale.get(o['product_id'], ''):
                last_sale[o['product_id']] = d
    stock = {}
    val, no_cost_units, held = Decimal(0), 0, 0
    for v in data['variants']:
        stock[v['product_id']] = stock.get(v['product_id'], 0) + v['stock'] + v['reserved']
        held += v.get('returned_hold', 0) + v['damaged']
        p = price.get(v['product_id'])
        units = v['stock'] + v['reserved']
        if p and p.get('purchase_cost') is not None:
            val += D(p['purchase_cost']) * units
        else:
            no_cost_units += units
    slow = []
    for pid, units in stock.items():
        p = prods.get(pid)
        if units > 0 and p and (not category or p.get('category') == category) and (not product_id or pid == product_id) \
                and sold_recent.get(pid, 0) <= SLOW_MAX_UNITS:
            ls = last_sale.get(pid)
            slow.append({'product_id': pid, 'name': p.get('title') or p.get('label'), 'sku': p.get('sku'),
                         'units_in_stock': units, 'last_sale': ls or None,
                         'days_since_last_sale': (today - datetime.date.fromisoformat(ls)).days if ls else None})
    slow.sort(key=lambda x: (-(x['days_since_last_sale'] if x['days_since_last_sale'] is not None else 10 ** 6), x['name'] or ''))

    sold_orders = sum(by_status.get(s, 0) for s in SOLD)
    return {
        'filters': {'from': date_from, 'to': date_to, 'category': category, 'product_id': product_id, 'group': group},
        'sales': {'orders': len(orders), 'by_status': by_status, 'units_by_status': units_status,
                  'sold_orders': sold_orders, 'delivered_orders': by_status.get('delivered', 0),
                  'units_sold': sum(units_status.get(s, 0) for s in SOLD),
                  'listed_value_estimate': _f(listed), 'sold_orders_without_listed_price': no_price,
                  'listed_value_note': 'Quantity x your current listed price. An estimate, not money received.'},
        'trend': [dict(t, net_received=_f(t['net_received'])) for _, t in sorted(trend.items())],
        'categories': [dict(c, listed_value=_f(c['listed_value']), net_received=_f(c['net_received']),
                            return_rate_percent=rate(c['units_returned'], c['units_sold']))
                       for c in sorted(per_cat.values(), key=lambda x: (-x['units_sold'], x['category']))],
        'products': products, 'best_selling': best, 'slow_moving': slow[:50],
        'slow_rule': 'No sale in the last %d days while units are in stock. This is the app\'s own rule.' % SLOW_DAYS,
        'returns': {'units_returned': ret_by_status['return'], 'units_rto': ret_by_status['rto'],
                    'return_rate_percent': rate(ret_by_status['return'], sum(units_status.get(s, 0) for s in SOLD)),
                    'rto_rate_percent': rate(ret_by_status['rto'], sum(units_status.get(s, 0) for s in SOLD)),
                    'by_reason': reasons},
        'revenue': {'payment_lines': lines, 'gross': _f(gross), 'deductions': _f(ded), 'refund': _f(refund), 'net_received': _f(net),
                    'lines_missing': miss, 'lines_without_order_in_app': unlinked,
                    'note': 'Money received from imported or typed payment lines. Gross is not profit.'},
        'expenses': {'total': _f(exp_total), 'lines': exp_n, 'by_category': {k: _f(v) for k, v in sorted(exp_by_cat.items())},
                     'note': 'Expenses are for the whole business. They are not split by category or product.'},
        'profit': profit,
        'inventory_value': {'value_at_cost': _f(val), 'units_without_cost': no_cost_units, 'units_on_hold_or_damaged_not_valued': held,
                            'note': 'Available + reserved units at your purchase cost. Units without a cost are not valued.'},
    }


# ----------------------------------------------------------------------- database
def load(supa):
    return {'orders': supa.select('orders', 'select=*'), 'settlements': supa.select('settlements', 'select=*'),
            'returns': supa.select('returns', 'select=*'),
            'products': supa.select('products', 'select=id,title,label,sku,category'),
            'variants': supa.select('product_variants', 'select=*'),
            'pricing': supa.select('product_pricing', 'select=product_id,purchase_cost,packaging_cost,selling_price'),
            'expenses': supa.select('expenses', 'select=*')}


def overview(supa, date_from=None, date_to=None, category=None, product_id=None, group='day'):
    if category and category not in G.CATEGORIES:
        raise GenError('Unknown category.')
    if product_id:
        G._ids([product_id])
    return compute(load(supa), date_from, date_to, category, product_id, group)


def add_expense(supa, user_id, spent_on, category, amount, note=None):
    from finance_mgr import money
    if category not in EXPENSE_CATEGORIES:
        raise GenError('Choose a category: ' + ', '.join(EXPENSE_CATEGORIES) + '.')
    try:
        d = O.parse_date(spent_on, 'dmy')
        a = money(amount)
    except ValueError as e:
        raise GenError('"%s" is not a valid date or amount.' % e)
    if not d or a is None or a <= 0:
        raise GenError('Enter the date and an amount above zero.')
    row = supa.insert('expenses', {'user_id': user_id, 'spent_on': d.isoformat(), 'category': category,
                                   'amount': float(a), 'note': (note or '').strip()[:200] or None})
    supa.insert('finance_audit', {'user_id': user_id, 'event': 'expense_added', 'ref': row['id'],
                                  'detail': {'category': category, 'amount': float(a), 'spent_on': d.isoformat()}})
    return {'expense_id': row['id']}


def delete_expense(supa, user_id, expense_id):
    G._ids([expense_id])
    rows = supa.select('expenses', 'id=eq.%s&select=*' % expense_id)
    if not rows:
        raise GenError('Expense not found.', 404)
    supa.delete('expenses', 'id=eq.%s' % expense_id)
    supa.insert('finance_audit', {'user_id': user_id, 'event': 'expense_removed', 'ref': expense_id,
                                  'detail': {'category': rows[0]['category'], 'amount': rows[0]['amount'],
                                             'spent_on': rows[0]['spent_on']}})
    return {'removed': True}


def to_xlsx(ov):
    """One workbook with a sheet per report, built from the same numbers the screen shows."""
    import openpyxl
    wb = openpyxl.Workbook()

    def sheet(name, head, rows, first=False):
        ws = wb.active if first else wb.create_sheet()
        ws.title = name
        ws.append(head)
        for r in rows:
            ws.append(r)
    s, f = ov['sales'], ov['filters']
    sheet('Summary', ['Item', 'Value'], [
        ['From', f['from']], ['To', f['to']], ['Category', f['category']],
        ['Orders', s['orders']], ['Sold orders (shipped or delivered)', s['sold_orders']], ['Units sold', s['units_sold']],
        ['Delivered orders', s['delivered_orders']], ['Listed value estimate (not money received)', s['listed_value_estimate']],
        ['Money received: gross', ov['revenue']['gross']], ['Money received: fees', ov['revenue']['deductions']],
        ['Money received: refunds', ov['revenue']['refund']], ['Money received: net', ov['revenue']['net_received']],
        ['Expenses', ov['expenses']['total']], ['Cost of goods (paid orders)', ov['profit']['cost_of_goods']],
        ['Profit', ov['profit']['profit'] if ov['profit']['complete'] else 'NOT CALCULATED: ' + ov['profit'].get('why_not', '')],
        ['Return rate %', ov['returns']['return_rate_percent']], ['RTO rate %', ov['returns']['rto_rate_percent']],
        ['Inventory value at cost', ov['inventory_value']['value_at_cost']],
        ['Units without a cost', ov['inventory_value']['units_without_cost']]], first=True)
    sheet('Trend', ['Period', 'Orders', 'Units sold', 'Net received'],
          [[t['period'], t['orders'], t['units_sold'], t['net_received']] for t in ov['trend']])
    sheet('Categories', ['Category', 'Orders', 'Units sold', 'Units returned', 'Return rate %', 'Listed value', 'Net received'],
          [[c['category'], c['orders'], c['units_sold'], c['units_returned'], c['return_rate_percent'], c['listed_value'], c['net_received']]
           for c in ov['categories']])
    sheet('Products', ['Product', 'SKU', 'Category', 'Orders', 'Units sold', 'Returned', 'Return %', 'RTO', 'RTO %'],
          [[p['name'], p['sku'], p['category'], p['orders'], p['units_sold'], p['units_returned'], p['return_rate_percent'],
            p['units_rto'], p['rto_rate_percent']] for p in ov['products']])
    sheet('Slow moving', ['Product', 'SKU', 'Units in stock', 'Last sale', 'Days since'],
          [[p['name'], p['sku'], p['units_in_stock'], p['last_sale'], p['days_since_last_sale']] for p in ov['slow_moving']])
    sheet('Expenses', ['Category', 'Amount'], [[k, v] for k, v in ov['expenses']['by_category'].items()])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
