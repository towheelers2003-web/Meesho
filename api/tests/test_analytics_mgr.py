"""Phase 10 tests: exact arithmetic on INVENTED data. Run: python -m unittest discover -s tests -v

No real Meesho data was used. The real database table `expenses` was only checked for existing + RLS.
"""
import datetime
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import analytics_mgr as A
from catalog_gen import GenError
from test_catalog_gen import UID
from test_upload_mgr import DB

TODAY = datetime.date(2026, 12, 31)
P1, P2, P3 = 'p1', 'p2', 'p3'


def order(ref, pid, sku, qty, status, day, cat='Tops & Shirts'):
    return {'order_ref': ref, 'product_id': pid, 'sku': sku, 'qty': qty, 'status': status, 'order_date': day,
            'category': cat}


def pay(ref, net, day, gross=None, ded=None, refund=None):
    return {'order_ref': ref, 'net_amount': net, 'settlement_date': day, 'gross_sale': gross, 'deductions': ded,
            'refund': refund}


def data(**kw):
    d = {'orders': [], 'settlements': [], 'returns': [], 'expenses': [],
         'products': [{'id': P1, 'title': 'Top A', 'sku': 'A', 'category': 'Tops & Shirts'},
                      {'id': P2, 'title': 'Kurti B', 'sku': 'B', 'category': 'Kurtis'},
                      {'id': P3, 'title': 'Dress C', 'sku': 'C', 'category': 'Dresses'}],
         'variants': [{'product_id': P1, 'stock': 5, 'reserved': 1, 'damaged': 0, 'returned_hold': 0},
                      {'product_id': P2, 'stock': 3, 'reserved': 0, 'damaged': 1, 'returned_hold': 2},
                      {'product_id': P3, 'stock': 4, 'reserved': 0, 'damaged': 0, 'returned_hold': 0}],
         'pricing': [{'product_id': P1, 'purchase_cost': 100, 'packaging_cost': 10, 'selling_price': 300},
                     {'product_id': P2, 'purchase_cost': 200, 'packaging_cost': None, 'selling_price': 500},
                     {'product_id': P3, 'purchase_cost': None, 'packaging_cost': None, 'selling_price': None}]}
    d.update(kw)
    return d


def run(d, **kw):
    kw.setdefault('today', TODAY)
    return A.compute(d, **kw)


class Sales(unittest.TestCase):
    def setUp(self):
        self.d = data(orders=[
            order('O1', P1, 'A-S', 2, 'delivered', '2026-12-01'),
            order('O2', P1, 'A-M', 1, 'shipped', '2026-12-02'),
            order('O3', P2, 'B-S', 3, 'delivered', '2026-12-09', 'Kurtis'),
            order('O4', P2, 'B-S', 1, 'cancelled', '2026-12-09', 'Kurtis'),
            order('O5', P3, 'C-S', 1, 'new', '2026-12-10', 'Dresses')])

    def test_only_shipped_or_delivered_count_as_sold(self):
        s = run(self.d)['sales']
        self.assertEqual((s['orders'], s['sold_orders'], s['delivered_orders'], s['units_sold']), (5, 3, 2, 6))

    def test_listed_value_is_qty_times_price_and_labelled_estimate(self):
        s = run(self.d)['sales']
        self.assertEqual(s['listed_value_estimate'], 3 * 300 + 3 * 500)   # 2400
        self.assertIn('estimate', s['listed_value_note'].lower())

    def test_sold_order_without_price_is_counted_not_valued(self):
        self.d['orders'].append(order('O6', P3, 'C-S', 2, 'shipped', '2026-12-11', 'Dresses'))
        s = run(self.d)['sales']
        self.assertEqual(s['sold_orders_without_listed_price'], 1)
        self.assertEqual(s['listed_value_estimate'], 2400)

    def test_day_week_month_grouping(self):
        days = [t['period'] for t in run(self.d, group='day')['trend']]
        self.assertEqual(days, ['2026-12-01', '2026-12-02', '2026-12-09', '2026-12-10'])
        weeks = {t['period']: t['units_sold'] for t in run(self.d, group='week')['trend']}
        self.assertEqual(weeks, {'2026-11-30': 3, '2026-12-07': 3})      # Monday of each week
        months = run(self.d, group='month')['trend']
        self.assertEqual([(t['period'], t['units_sold'], t['orders']) for t in months], [('2026-12', 6, 5)])

    def test_date_filter_is_inclusive(self):
        s = run(self.d, date_from='2026-12-02', date_to='2026-12-09')['sales']
        self.assertEqual(s['orders'], 3)
        self.assertEqual(s['units_sold'], 4)

    def test_category_and_product_filters(self):
        self.assertEqual(run(self.d, category='Kurtis')['sales']['units_sold'], 3)
        self.assertEqual(run(self.d, product_id=P1)['sales']['units_sold'], 3)
        self.assertEqual(run(self.d, category='Dresses')['sales']['units_sold'], 0)

    def test_category_table(self):
        cats = {c['category']: c for c in run(self.d)['categories']}
        self.assertEqual(cats['Tops & Shirts']['units_sold'], 3)
        self.assertEqual(cats['Kurtis']['units_sold'], 3)
        self.assertEqual(cats['Dresses']['units_sold'], 0)

    def test_best_selling_order_and_excludes_zero_sales(self):
        best = run(self.d)['best_selling']
        self.assertEqual([b['name'] for b in best], ['Kurti B', 'Top A'])   # tie 3/3 -> by name
        self.assertNotIn('Dress C', [b['name'] for b in best])

    def test_empty_data_gives_zeros_not_errors(self):
        r = run(data())
        self.assertEqual(r['sales']['orders'], 0)
        self.assertEqual(r['trend'], [])
        self.assertIsNone(r['returns']['return_rate_percent'])

    def test_bad_inputs(self):
        for kw in ({'date_from': '30-12-2026'}, {'group': 'year'}):
            with self.assertRaises(GenError):
                run(self.d, **kw)


class Slow(unittest.TestCase):
    def test_slow_moving_rule(self):
        d = data(orders=[order('O1', P1, 'A-S', 1, 'delivered', '2026-12-25'),
                         order('O2', P2, 'B-S', 1, 'delivered', '2026-10-01', 'Kurtis')])
        slow = run(d)['slow_moving']
        names = [s['name'] for s in slow]
        self.assertNotIn('Top A', names)               # sold 6 days ago
        self.assertEqual(names, ['Dress C', 'Kurti B'])  # never sold comes first, then oldest sale
        self.assertIsNone(slow[0]['days_since_last_sale'])
        self.assertEqual(slow[1]['days_since_last_sale'], 91)
        self.assertIn('own rule', run(d)['slow_rule'])

    def test_no_stock_is_not_slow(self):
        d = data()
        d['variants'] = [{'product_id': P1, 'stock': 0, 'reserved': 0, 'damaged': 0, 'returned_hold': 0}]
        self.assertEqual(run(d)['slow_moving'], [])


class Returns(unittest.TestCase):
    def test_rates_use_sold_units_and_ignore_cancelled_returns(self):
        d = data(orders=[order('O1', P1, 'A-S', 10, 'delivered', '2026-12-01'),
                         order('O2', P2, 'B-S', 10, 'shipped', '2026-12-01', 'Kurtis')],
                 returns=[{'order_ref': 'O1', 'sku': 'A-S', 'qty': 2, 'kind': 'return', 'status': 'received', 'reason': 'Size'},
                          {'order_ref': 'O2', 'sku': 'B-S', 'qty': 1, 'kind': 'rto', 'status': 'received', 'reason': None},
                          {'order_ref': 'O1', 'sku': 'A-S', 'qty': 5, 'kind': 'return', 'status': 'cancelled', 'reason': 'Size'}])
        r = run(d)['returns']
        self.assertEqual((r['units_returned'], r['units_rto']), (2, 1))
        self.assertEqual((r['return_rate_percent'], r['rto_rate_percent']), (10.0, 5.0))
        self.assertEqual(r['by_reason'], {'Size': 2})
        prods = {p['name']: p for p in run(d)['products']}
        self.assertEqual(prods['Top A']['return_rate_percent'], 20.0)
        self.assertEqual(prods['Kurti B']['rto_rate_percent'], 10.0)

    def test_returns_for_unknown_orders_are_ignored(self):
        d = data(orders=[order('O1', P1, 'A-S', 4, 'delivered', '2026-12-01')],
                 returns=[{'order_ref': 'ZZ', 'sku': 'A-S', 'qty': 3, 'kind': 'return', 'status': 'received', 'reason': None}])
        self.assertEqual(run(d)['returns']['units_returned'], 0)


class Revenue(unittest.TestCase):
    def test_sums_and_missing_counters(self):
        d = data(orders=[order('O1', P1, 'A-S', 1, 'delivered', '2026-12-01'), order('O2', P1, 'A-S', 1, 'delivered', '2026-12-01')],
                 settlements=[pay('O1', 250.5, '2026-12-10', 300, 49.5, 0), pay('O2', 100, '2026-12-11'), pay('GHOST', 7, '2026-12-11')])
        r = run(d, category='Tops & Shirts')['revenue']
        self.assertEqual(r['net_received'], 350.5)             # GHOST has no order, filtered out by category
        self.assertEqual(r['lines_without_order_in_app'], 1)
        self.assertEqual((r['gross'], r['deductions'], r['refund']), (300.0, 49.5, 0.0))
        self.assertEqual(r['lines_missing'], {'gross': 1, 'deductions': 1, 'refund': 1})
        self.assertEqual(run(d)['revenue']['net_received'], 357.5)   # no filter: ghost line counts

    def test_payment_date_filter(self):
        d = data(settlements=[pay('O1', 10, '2026-11-30'), pay('O2', 20, '2026-12-05')])
        self.assertEqual(run(d, date_from='2026-12-01')['revenue']['net_received'], 20.0)

    def test_decimal_exactness(self):
        d = data(settlements=[pay('O1', 0.1, '2026-12-05'), pay('O2', 0.2, '2026-12-05')])
        self.assertEqual(run(d)['revenue']['net_received'], 0.3)


class Profit(unittest.TestCase):
    def base(self, **kw):
        d = data(orders=[order('O1', P1, 'A-S', 2, 'delivered', '2026-12-01'),
                         order('O2', P2, 'B-S', 1, 'delivered', '2026-12-01', 'Kurtis')],
                 settlements=[pay('O1', 400, '2026-12-10'), pay('O2', 350, '2026-12-10')],
                 expenses=[{'spent_on': '2026-12-05', 'category': 'packaging', 'amount': 50},
                           {'spent_on': '2026-12-06', 'category': 'advertising', 'amount': 25.5}])
        d.update(kw)
        return d

    def test_profit_exact(self):
        p = run(self.base())['profit']
        # cost: O1 2 x (100+10) = 220 ; O2 1 x 200 = 200 ; total 420. net 750. expenses 75.5
        self.assertTrue(p['complete'])
        self.assertEqual((p['net_received'], p['cost_of_goods'], p['expenses']), (750.0, 420.0, 75.5))
        self.assertEqual(p['profit'], 254.5)

    def test_missing_cost_means_no_profit_number(self):
        d = self.base()
        d['pricing'][1]['purchase_cost'] = None
        p = run(d)['profit']
        self.assertFalse(p['complete'])
        self.assertIsNone(p['profit'])
        self.assertEqual(p['paid_orders_missing_cost'], 1)
        self.assertEqual(p['partial_profit_before_expenses'], 180.0)    # 400 - 220 for O1 only
        self.assertIn('purchase cost', p['why_not'])

    def test_product_not_in_app_means_no_profit_number(self):
        d = self.base()
        d['settlements'].append(pay('NOORDER', 10, '2026-12-10'))
        p = run(d)['profit']
        self.assertIsNone(p['profit'])
        self.assertEqual(p['missing_cost_examples'][0]['order_ref'], 'NOORDER')

    def test_no_payments_means_no_profit_number(self):
        p = run(self.base(settlements=[]))['profit']
        self.assertIsNone(p['profit'])
        self.assertIn('no payment lines', p['why_not'])

    def test_gross_is_never_profit(self):
        d = self.base()
        d['settlements'] = [pay('O1', 400, '2026-12-10', gross=600), pay('O2', 350, '2026-12-10', gross=500)]
        r = run(d)
        self.assertEqual(r['revenue']['gross'], 1100.0)
        self.assertNotEqual(r['profit']['profit'], 1100.0)
        self.assertNotIn(1100.0, [r['profit']['profit'], r['profit']['net_received']])

    def test_no_expenses_gives_warning_but_still_a_number(self):
        p = run(self.base(expenses=[]))['profit']
        self.assertEqual(p['profit'], 330.0)
        self.assertIn('No expenses', p['warning'])

    def test_good_returned_units_are_not_charged(self):
        d = self.base(returns=[{'order_ref': 'O1', 'sku': 'A-S', 'qty': 1, 'kind': 'return', 'status': 'inspected',
                                'good_qty': 1, 'damaged_qty': 0, 'lost_qty': 0, 'reason': None}])
        self.assertEqual(run(d)['profit']['cost_of_goods'], 310.0)       # 110 + 200
        d['returns'][0].update(good_qty=0, damaged_qty=1)                 # damaged -> cost is lost
        self.assertEqual(run(d)['profit']['cost_of_goods'], 420.0)

    def test_cost_counted_once_per_order_even_with_two_payment_lines(self):
        d = self.base()
        d['settlements'].append(pay('O1', -50, '2026-12-20'))            # later adjustment on same order
        p = run(d)['profit']
        self.assertEqual(p['cost_of_goods'], 420.0)
        self.assertEqual(p['net_received'], 700.0)

    def test_expenses_respect_date_filter(self):
        p = run(self.base(), date_from='2026-12-06')['profit']
        self.assertEqual(p['expenses'], 25.5)


class Inventory(unittest.TestCase):
    def test_value_at_cost_only_where_cost_known(self):
        iv = run(data())['inventory_value']
        # P1 (5+1) x 100 = 600 ; P2 3 x 200 = 600 ; P3 4 units have no cost
        self.assertEqual(iv['value_at_cost'], 1200.0)
        self.assertEqual(iv['units_without_cost'], 4)
        self.assertEqual(iv['units_on_hold_or_damaged_not_valued'], 3)


class Export(unittest.TestCase):
    def test_xlsx_opens_with_expected_sheets_and_same_numbers(self):
        import openpyxl
        d = Profit.base(Profit())
        ov = run(d)
        wb = openpyxl.load_workbook(io.BytesIO(A.to_xlsx(ov)))
        self.assertEqual(wb.sheetnames, ['Summary', 'Trend', 'Categories', 'Products', 'Slow moving', 'Expenses'])
        rows = {r[0]: r[1] for r in wb['Summary'].iter_rows(values_only=True)}
        self.assertEqual(rows['Profit'], 254.5)
        self.assertEqual(rows['Money received: net'], 750.0)

    def test_xlsx_says_not_calculated_when_costs_missing(self):
        import openpyxl
        d = Profit.base(Profit())
        d['pricing'][0]['purchase_cost'] = None
        wb = openpyxl.load_workbook(io.BytesIO(A.to_xlsx(run(d))))
        rows = {r[0]: r[1] for r in wb['Summary'].iter_rows(values_only=True)}
        self.assertTrue(str(rows['Profit']).startswith('NOT CALCULATED'))


class Expenses(unittest.TestCase):
    def fs(self):
        fs = DB()
        fs.tables.setdefault('expenses', [])
        fs.tables.setdefault('finance_audit', [])
        return fs

    def test_add_and_delete_write_audit_lines(self):
        fs = self.fs()
        r = A.add_expense(fs, UID, '30/12/2026', 'packaging', '120.50', 'Poly bags')
        self.assertEqual(fs.tables['expenses'][0]['amount'], 120.5)
        self.assertEqual(fs.tables['expenses'][0]['spent_on'], '2026-12-30')
        A.delete_expense(fs, UID, r['expense_id'])
        self.assertEqual(fs.tables['expenses'], [])
        self.assertEqual([a['event'] for a in fs.tables['finance_audit']], ['expense_added', 'expense_removed'])

    def test_bad_expenses_rejected(self):
        fs = self.fs()
        for args in (('30/12/2026', 'snacks', '10'), ('30/12/2026', 'rent', '0'), ('30/12/2026', 'rent', '-5'),
                     ('30/12/2026', 'rent', 'abc'), ('not a date', 'rent', '10')):
            with self.assertRaises(GenError):
                A.add_expense(fs, UID, *args)
        self.assertEqual(fs.tables['expenses'], [])

    def test_delete_unknown_expense(self):
        with self.assertRaises(GenError):
            A.delete_expense(self.fs(), UID, '00000000-0000-0000-0000-000000000000')


if __name__ == '__main__':
    unittest.main()
