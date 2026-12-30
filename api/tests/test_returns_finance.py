"""Phase 9 tests (fake database, made-up statement files). Run: python -m unittest discover -s tests -v

The statement files below are INVENTED by this test. Meesho's real payment statement format has not been seen.
The real stock function was tested on the real database (docs/phase9_test_report.md).
"""
import datetime
import os
import sys
import unittest
from decimal import Decimal

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import catalog_gen as G
import finance_mgr as F
import orders_mgr as O
import returns_mgr as R
from test_catalog_gen import UID
from test_inventory_mgr import make, vrow
from test_orders_mgr import CSV, do_import, one, put

S1 = 'XXX-2026-0001-S'


def shipped_fs():
    fs = make()
    do_import(fs)
    a = one(fs, 'A100')['id']
    O.act(fs, UID, [a], 'ship')       # 2 units leave: stock 8
    return fs, a


def rtn(fs, kind='return', qty=2, ref='A100', sku=S1):
    return R.create(fs, UID, ref, sku, qty, kind, 'Size issue')['return_id']


class Returns(unittest.TestCase):
    def test_creating_a_return_moves_no_stock(self):
        fs, a = shipped_fs()
        before = (vrow(fs, S1)['stock'], vrow(fs, S1)['returned_hold'])
        r = R.create(fs, UID, 'A100', S1, 2, 'return', 'Size issue')
        self.assertTrue(r['order_found'] and r['sku_in_catalog'])
        self.assertEqual((vrow(fs, S1)['stock'], vrow(fs, S1)['returned_hold']), before)

    def test_receive_puts_units_on_hold_not_into_sellable_stock(self):
        fs, a = shipped_fs()
        rid = rtn(fs)
        R.receive(fs, UID, rid)
        self.assertEqual((vrow(fs, S1)['stock'], vrow(fs, S1)['returned_hold']), (8, 2))
        self.assertEqual(fs.tables['returns'][0]['status'], 'received')

    def test_inspection_splits_good_damaged_lost(self):
        fs, a = shipped_fs()
        rid = rtn(fs, qty=2)
        R.receive(fs, UID, rid)
        r = R.inspect(fs, UID, rid, 1, 1, 0)
        v = vrow(fs, S1)
        self.assertEqual((v['stock'], v['damaged'], v['returned_hold']), (9, 1, 0))
        self.assertEqual(r['back_in_stock'], 1)
        self.assertEqual(fs.tables['returns'][0]['status'], 'inspected')
        self.assertEqual([e['event'] for e in fs.tables['return_events']], ['created', 'received', 'inspected'])
        self.assertTrue(all(m['source'] == 'return_event' and m['ref'] == rid for m in fs.tables['stock_movements'][-3:]))

    def test_cannot_inspect_before_receiving_or_with_wrong_total(self):
        fs, a = shipped_fs()
        rid = rtn(fs)
        with self.assertRaises(G.GenError):
            R.inspect(fs, UID, rid, 2, 0, 0)
        R.receive(fs, UID, rid)
        for args in ((1, 0, 0), (3, 0, 0), (-1, 3, 0), (2.0, 0, 0), (True, 1, 0)):
            with self.assertRaises(G.GenError, msg=str(args)):
                R.inspect(fs, UID, rid, *args)
        self.assertEqual(vrow(fs, S1)['stock'], 8)  # nothing restored by the failed tries

    def test_everything_lost_restores_nothing(self):
        fs, a = shipped_fs()
        rid = rtn(fs)
        R.receive(fs, UID, rid); R.inspect(fs, UID, rid, 0, 0, 2)
        v = vrow(fs, S1)
        self.assertEqual((v['stock'], v['damaged'], v['returned_hold']), (8, 0, 0))

    def test_double_taps_do_not_double_count(self):
        fs, a = shipped_fs()
        rid = rtn(fs)
        R.receive(fs, UID, rid)
        with self.assertRaises(G.GenError):
            R.receive(fs, UID, rid)
        R.inspect(fs, UID, rid, 2, 0, 0)
        with self.assertRaises(G.GenError):
            R.inspect(fs, UID, rid, 2, 0, 0)
        self.assertEqual(vrow(fs, S1)['stock'], 10)

    def test_rules_for_creating(self):
        fs, a = shipped_fs()
        with self.assertRaises(G.GenError):   # order not shipped yet
            R.create(fs, UID, 'A101', 'XXX-2026-0001-M', 1, 'return')
        with self.assertRaises(G.GenError):   # more than ordered
            R.create(fs, UID, 'A100', S1, 3, 'return')
        with self.assertRaises(G.GenError):
            R.create(fs, UID, 'A100', S1, 1, 'refund')
        with self.assertRaises(G.GenError):
            R.create(fs, UID, 'A100', S1, 0, 'return')
        rtn(fs)
        with self.assertRaises(G.GenError):   # same return twice
            rtn(fs)
        self.assertTrue(rtn(fs, kind='rto'))  # an RTO is a different record

    def test_open_return_can_be_cancelled_received_one_cannot(self):
        fs, a = shipped_fs()
        rid = rtn(fs)
        R.cancel(fs, UID, rid)
        self.assertEqual(fs.tables['returns'][0]['status'], 'cancelled')
        rid2 = rtn(fs, kind='rto')
        R.receive(fs, UID, rid2)
        with self.assertRaises(G.GenError):
            R.cancel(fs, UID, rid2)

    def test_unknown_order_and_unknown_sku(self):
        fs, a = shipped_fs()
        r = R.create(fs, UID, 'Z9', S1, 1, 'return')
        self.assertFalse(r['order_found']); self.assertTrue(r['sku_in_catalog'])
        r2 = R.create(fs, UID, 'Z10', 'NOPE', 1, 'return')
        rid = r2['return_id']
        R.receive(fs, UID, rid)  # no variant: tracked, but no stock to hold
        R.inspect(fs, UID, rid, 1, 0, 0)
        self.assertEqual(vrow(fs, S1)['returned_hold'], 0)

    def test_only_the_returns_module_can_use_the_hold_bucket(self):
        import inventory_mgr as I
        fs, a = shipped_fs()
        v = vrow(fs, S1)['id']
        for src in ('seller', 'order_event'):
            with self.assertRaises(G.GenError):
                I.move(fs, UID, v, 'return_good', 1, source=src, ref='X' if src != 'seller' else None)

    def test_summary_and_alerts(self):
        fs, a = shipped_fs()
        rid = rtn(fs)
        R.receive(fs, UID, rid)
        s = R.summary(fs)
        self.assertEqual((s['units_waiting_for_inspection'], s['by_reason'], s['alerts']), (2, {'Size issue': 1}, []))
        later = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=5)
        self.assertIn('not inspected', R.summary(fs, later)['alerts'][0]['text'])


STATEMENT = ('Sub Order No,Payment Date,Gross Amount,Total Deductions,Refund Amount,Net Amount,UTR\n'
             'A100,30/12/2026,"₹1,000.00",150.50,0,849.50,UTR1\n'
             'A101,30/12/2026,500,(60),,440,UTR1\n'
             'ZZ9,31/12/2026,300,30,,270,UTR2\n')


def fin_import(fs, text=STATEMENT, dry=False):
    path = put(fs, text, 'statement.csv')
    info = F.inspect(fs, UID, path, 'statement.csv')
    return F.import_statement(fs, UID, path, info['mapping'], 'dmy', dry, 'statement.csv')


class Settlements(unittest.TestCase):
    def test_money_parsing_is_strict(self):
        self.assertEqual(F.money('₹1,234.5'), Decimal('1234.50'))
        self.assertEqual(F.money('(60)'), Decimal('-60.00'))
        self.assertEqual(F.money('Rs. 99'), Decimal('99.00'))
        self.assertIsNone(F.money('')); self.assertIsNone(F.money('-')); self.assertIsNone(F.money(None))
        for bad in ('abc', '12 34', True, '1e999', 10 ** 12):
            with self.assertRaises(ValueError, msg=str(bad)):
                F.money(bad)

    def test_columns_matched_and_preview_saves_nothing(self):
        fs = make()
        path = put(fs, STATEMENT, 'statement.csv')
        m = F.inspect(fs, UID, path, 'statement.csv')['mapping']
        self.assertEqual((m['order_ref'], m['settlement_date'], m['net_amount'], m['payment_ref']),
                         ('Sub Order No', 'Payment Date', 'Net Amount', 'UTR'))
        r = fin_import(fs, dry=True)
        self.assertEqual((r['new'], r['net_total_new']), (3, 1559.5))
        self.assertNotIn('settlements', fs.tables)

    def test_import_saves_values_exactly_and_audits(self):
        fs = make()
        r = fin_import(fs)
        self.assertEqual((r['new'], r['skipped']), (3, 0), r)
        s = next(x for x in fs.tables['settlements'] if x['order_ref'] == 'A100')
        self.assertEqual((s['gross_sale'], s['deductions'], s['refund'], s['net_amount'], s['net_source']),
                         (1000.0, 150.5, 0.0, 849.5, 'file'))
        neg = next(x for x in fs.tables['settlements'] if x['order_ref'] == 'A101')
        self.assertEqual((neg['deductions'], neg['refund']), (-60.0, None))  # empty stays empty, not zero
        self.assertEqual(fs.tables['finance_audit'][0]['event'], 'statement_imported')

    def test_importing_twice_adds_nothing(self):
        fs = make()
        fin_import(fs)
        r = fin_import(fs)
        self.assertEqual((r['new'], r['already_saved']), (0, 3))
        self.assertEqual(len(fs.tables['settlements']), 3)

    def test_net_is_computed_only_when_it_can_be_and_is_labelled(self):
        fs = make()
        text = ('Order ID,Payment Date,Gross Amount,Total Deductions\n'
                'B1,30/12/2026,500,50\n'
                'B2,30/12/2026,500,\n')           # cannot be worked out
        r = fin_import(fs, text)
        self.assertEqual((r['new'], r['skipped'], r['computed_net_rows']), (1, 1, 1), r)
        self.assertEqual((fs.tables['settlements'][0]['net_amount'], fs.tables['settlements'][0]['net_source']), (450.0, 'computed'))
        self.assertIn('no net amount', r['issues'][0]['text'])

    def test_bad_rows_are_reported(self):
        fs = make()
        text = ('Order ID,Payment Date,Net Amount\n'
                ',30/12/2026,100\n'
                'C1,not a date,100\n'
                'C2,30/12/2026,abc\n'
                'C3,30/12/2026,100\n'
                'C3,30/12/2026,100\n')
        r = fin_import(fs, text)
        self.assertEqual((r['new'], r['skipped']), (1, 4), r)

    def test_numbers_that_do_not_add_up_are_flagged_but_kept_as_in_the_file(self):
        fs = make()
        r = fin_import(fs, 'Order ID,Payment Date,Gross Amount,Total Deductions,Net Amount\nD1,30/12/2026,500,50,400\n')
        self.assertEqual(fs.tables['settlements'][0]['net_amount'], 400.0)
        self.assertTrue(any('does not equal' in i['text'] for i in r['issues']))

    def test_mapping_checks(self):
        fs = make()
        path = put(fs, STATEMENT, 'statement.csv')
        with self.assertRaises(G.GenError):
            F.import_statement(fs, UID, path, {'order_ref': 'Sub Order No'}, 'dmy', False)
        with self.assertRaises(G.GenError):
            F.import_statement(fs, UID, path, {'order_ref': 'Sub Order No', 'settlement_date': 'Payment Date'}, 'dmy', False)
        with self.assertRaises(G.GenError):
            F.import_statement(fs, UID, '22222222-2222-2222-2222-222222222222/s.csv', {}, 'dmy', False)

    def test_typed_payment_and_undo_import_both_leave_an_audit_line(self):
        fs = make()
        F.add_manual(fs, UID, 'M1', '30/12/2026', '₹250')
        with self.assertRaises(G.GenError):
            F.add_manual(fs, UID, 'M1', '30/12/2026', '250')
        with self.assertRaises(G.GenError):
            F.add_manual(fs, UID, 'M2', '30/12/2026', 'lots')
        r = fin_import(fs)
        F.delete_import(fs, UID, r['import_id'])
        self.assertEqual([s['order_ref'] for s in fs.tables['settlements']], ['M1'])
        self.assertEqual([a['event'] for a in fs.tables['finance_audit']], ['payment_typed', 'statement_imported', 'import_removed'])
        self.assertEqual(fs.tables['finance_audit'][2]['detail']['rows'], 3)


class Compare(unittest.TestCase):
    def test_paid_late_waiting_and_stray(self):
        fs = make()
        do_import(fs)
        O.act(fs, UID, [one(fs, 'A100')['id'], one(fs, 'A101')['id']], 'ship')
        fs.tables['orders'][0]['order_date'] = '2026-12-01'   # A100 old
        fs.tables['orders'][1]['order_date'] = '2026-12-01'
        fin_import(fs, 'Order ID,Payment Date,Net Amount\nA100,30/12/2026,800\nZZ9,31/12/2026,270\n')
        c = F.compare(fs, datetime.date(2026, 12, 30))
        self.assertEqual((c['orders_checked'], c['with_payment']), (2, 1))
        self.assertEqual([x['order_ref'] for x in c['late']], ['A101'])
        self.assertEqual([x['order_ref'] for x in c['payments_without_order']], ['ZZ9'])
        recent = F.compare(fs, datetime.date(2026, 12, 5))
        self.assertEqual([x['order_ref'] for x in recent['waiting']], ['A101'])


class Reports(unittest.TestCase):
    def test_daily_and_monthly_totals_and_missing_parts(self):
        fs = make()
        fin_import(fs)
        d = F.report(fs, 'day')
        self.assertEqual([l['period'] for l in d['lines']], ['2026-12-30', '2026-12-31'])
        day1 = d['lines'][0]
        self.assertEqual((day1['payments'], day1['gross'], day1['net']), (2, 1500.0, 1289.5))
        self.assertEqual(d['totals']['net'], 1559.5)
        self.assertEqual(d['rows_missing'], {'gross': 0, 'deductions': 0, 'refund': 2})  # refund blank on 2 rows
        m = F.report(fs, 'month')
        self.assertEqual((len(m['lines']), m['lines'][0]['net']), (1, 1559.5))
        self.assertEqual(F.report(fs, 'day', '2026-12-31', '2026-12-31')['totals']['net'], 270.0)
        self.assertIn('not profit', d['note'])

    def test_bad_inputs(self):
        with self.assertRaises(G.GenError):
            F.report(make(), 'year')
        with self.assertRaises(G.GenError):
            F.report(make(), 'day', 'yesterday')

    def test_decimal_sums_do_not_drift(self):
        fs = make()
        text = 'Order ID,Payment Date,Net Amount\n' + ''.join('E%d,30/12/2026,0.10\n' % i for i in range(30))
        fin_import(fs, text)
        self.assertEqual(F.report(fs, 'day')['totals']['net'], 3.0)


if __name__ == '__main__':
    unittest.main()
