"""Phase 8 tests (fake database, synthetic order files). Run: python -m unittest discover -s tests -v

The order files below are MADE UP by this test. They are not Meesho's real report format, which we have not seen.
They prove our own rules: columns are matched and checked, imports are repeatable without duplicates,
an import never ships or cancels anything, stock moves only on seller actions (once per order), customer
data is never read, and alerts appear on the right dates.
"""
import datetime
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import openpyxl

import catalog_gen as G
import orders_mgr as O
from test_catalog_gen import UID
from test_inventory_mgr import make, vrow

S1 = 'XXX-2026-0001-S'
CSV = ('Sub Order No,SKU,Quantity,Order Date,Dispatch By,Status,AWB,Customer Name,Customer Phone\n'
       'A100,%s,2,25/12/2026,30/12/2026,Ready to ship,,Asha Rao,9999999999\n'
       'A101,XXX-2026-0001-M,1,26/12/2026,31/12/2026,Shipped,AWB1,Ravi,8888888888\n'
       'A102,UNKNOWN-SKU,1,26/12/2026,28/12/2026,Pending,,Meena,7777777777\n' % S1)


def put(fs, text, name='orders.csv', path=None):
    path = path or UID + '/orders/%s' % name
    fs.files[('catalog-files', path)] = text if isinstance(text, bytes) else text.encode()
    return path


def do_import(fs, text=CSV, dry=False, mapping=None, name='orders.csv'):
    path = put(fs, text, name)
    m = mapping or O.inspect(fs, UID, path, name)['mapping']
    return O.import_orders(fs, UID, path, m, 'dmy', dry, name)


def orders(fs, **kw):
    return [o for o in fs.tables.get('orders', []) if all(o.get(k) == v for k, v in kw.items())]


def one(fs, ref):
    return next(o for o in fs.tables['orders'] if o['order_ref'] == ref)


class Reading(unittest.TestCase):
    def test_csv_columns_are_matched_without_guessing(self):
        fs = make()
        info = O.inspect(fs, UID, put(fs, CSV))
        m = info['mapping']
        self.assertEqual((m['order_ref'], m['sku'], m['qty'], m['dispatch_by'], m['meesho_status'], m['tracking_id']),
                         ('Sub Order No', 'SKU', 'Quantity', 'Dispatch By', 'Status', 'AWB'))
        self.assertNotIn('Customer Name', m.values())
        self.assertEqual(info['row_count'], 3)

    def test_excel_file_with_real_dates_and_a_title_row(self):
        wb = openpyxl.Workbook(); ws = wb.active
        ws.append(['Orders report'])
        ws.append(['Order ID', 'SKU ID', 'Qty', 'Dispatch By'])
        ws.append([555001, S1, 1.0, datetime.datetime(2026, 12, 31)])
        b = io.BytesIO(); wb.save(b)
        fs = make()
        r = do_import(fs, b.getvalue(), name='o.xlsx')
        self.assertEqual((r['new'], r['skipped']), (1, 0), r)
        o = one(fs, '555001')
        self.assertEqual((o['qty'], o['dispatch_by']), (1, '2026-12-31'))

    def test_meesho_status_words_are_read_carefully(self):
        for text, want in (('Shipped', 'shipped'), ('Delivered', 'delivered'), ('Cancelled', 'cancelled'),
                           ('Canceled', 'cancelled'), ('Ready to ship', None), ('Out for delivery', None),
                           ('Not shipped', None), ('Pending', None), (None, None)):
            self.assertEqual(O._wants(text), want, text)

    def test_dates_in_indian_and_other_formats(self):
        d = datetime.date
        self.assertEqual(O.parse_date('30/12/2026'), d(2026, 12, 30))
        self.assertEqual(O.parse_date('05-01-26'), d(2026, 1, 5))
        self.assertEqual(O.parse_date('2026-12-30 14:05:00'), d(2026, 12, 30))
        self.assertEqual(O.parse_date('30 Dec 2026'), d(2026, 12, 30))
        self.assertEqual(O.parse_date('Dec 30, 2026'), d(2026, 12, 30))
        self.assertEqual(O.parse_date('03/04/2026', 'mdy'), d(2026, 3, 4))
        self.assertEqual(O.parse_date('03/04/2026', 'dmy'), d(2026, 4, 3))
        self.assertIsNone(O.parse_date(''))
        for bad in ('31/02/2026', 'tomorrow', '13/13/2026'):
            with self.assertRaises(ValueError):
                O.parse_date(bad)

    def test_bad_files(self):
        fs = make()
        with self.assertRaises(G.GenError):
            O.inspect(fs, UID, put(fs, ''))
        with self.assertRaises(G.GenError):
            O.inspect(fs, UID, put(fs, b'\x00\x01 junk', 'x.xlsx'))
        with self.assertRaises(G.GenError):
            O.inspect(fs, UID, '22222222-2222-2222-2222-222222222222/o.csv')


class Importing(unittest.TestCase):
    def test_preview_saves_nothing(self):
        fs = make()
        r = do_import(fs, dry=True)
        self.assertEqual((r['new'], r['unmatched_sku']), (3, 1))
        self.assertNotIn('orders', fs.tables)

    def test_import_creates_orders_never_customer_data_and_never_ships(self):
        fs = make()
        r = do_import(fs)
        self.assertEqual((r['new'], r['updated'], r['skipped']), (3, 0, 0), r)
        self.assertEqual(len(orders(fs)), 3)
        self.assertNotIn('Asha', str(fs.tables))
        self.assertNotIn('9999999999', str(fs.tables))
        shipped_in_file = one(fs, 'A101')
        self.assertEqual(shipped_in_file['meesho_status'], 'Shipped')
        self.assertEqual((shipped_in_file['status'], shipped_in_file['stock_state']), ('new', 'none'))  # NOT shipped by us
        self.assertEqual(r['needs_your_confirmation'], 1)
        self.assertEqual(vrow(fs, S1)['stock'], 10)  # stock untouched
        self.assertTrue(one(fs, 'A100')['variant_id'])
        self.assertEqual(one(fs, 'A100')['category'], 'tops_shirts')
        self.assertIsNone(one(fs, 'A102')['variant_id'])
        self.assertEqual({e['event'] for e in fs.tables['order_events']}, {'imported'})

    def test_second_import_makes_no_duplicates_and_updates_changes(self):
        fs = make()
        do_import(fs)
        r = do_import(fs, CSV.replace('Pending', 'Cancelled').replace('30/12/2026', '29/12/2026'))
        self.assertEqual((r['new'], r['updated']), (0, 2), r)
        self.assertEqual(len(orders(fs)), 3)
        self.assertEqual(one(fs, 'A102')['meesho_status'], 'Cancelled')
        self.assertEqual(one(fs, 'A102')['status'], 'new')  # still not cancelled by us
        self.assertEqual(one(fs, 'A100')['dispatch_by'], '2026-12-29')
        r = do_import(fs, CSV.replace('Pending', 'Cancelled').replace('30/12/2026', '29/12/2026'))
        self.assertEqual((r['new'], r['updated']), (0, 0))  # nothing changed -> nothing written

    def test_quantity_change_after_stock_is_reserved_is_not_applied(self):
        fs = make()
        do_import(fs)
        O.act(fs, UID, [one(fs, 'A100')['id']], 'reserve')
        r = do_import(fs, CSV.replace('A100,%s,2' % S1, 'A100,%s,5' % S1))
        self.assertEqual(one(fs, 'A100')['qty'], 2)
        self.assertTrue(any('differs' in i['text'] for i in r['issues']))

    def test_row_problems_are_reported_not_hidden(self):
        fs = make()
        text = ('Order ID,SKU,Qty,Dispatch By\n'
                ',%s,1,30/12/2026\n'      # no order id
                'B1,%s,abc,30/12/2026\n'  # bad qty
                'B2,%s,1,99/99/2026\n'    # bad date: still imported
                'B3,%s,1,30/12/2026\n'
                'B3,%s,1,30/12/2026\n' % ((S1,) * 5))
        r = do_import(fs, text)
        self.assertEqual((r['new'], r['skipped']), (2, 3), r)
        self.assertIsNone(one(fs, 'B2').get('dispatch_by'))
        t = ' | '.join(i['text'] for i in r['issues'])
        for part in ('empty', 'whole number', 'could not read the date', 'appears twice'):
            self.assertIn(part, t)

    def test_mapping_must_be_valid(self):
        fs = make()
        path = put(fs, CSV)
        with self.assertRaises(G.GenError):
            O.import_orders(fs, UID, path, {'sku': 'SKU'}, 'dmy', False)
        with self.assertRaises(G.GenError):
            O.import_orders(fs, UID, path, {'order_ref': 'Nope', 'sku': 'SKU'}, 'dmy', False)
        with self.assertRaises(G.GenError):
            O.import_orders(fs, UID, path, {'order_ref': 'Sub Order No', 'sku': 'SKU'}, 'ymd', False)

    def test_mapping_is_remembered(self):
        fs = make()
        do_import(fs)
        self.assertEqual(fs.tables['order_import_settings'][0]['mapping']['order_ref'], 'Sub Order No')

    def test_manual_order(self):
        fs = make()
        r = O.add_manual(fs, UID, 'M1', S1, 2, '31/12/2026')
        self.assertTrue(r['sku_in_catalog'])
        self.assertEqual((one(fs, 'M1')['source'], one(fs, 'M1')['dispatch_by']), ('manual', '2026-12-31'))
        with self.assertRaises(G.GenError):
            O.add_manual(fs, UID, 'M1', S1, 1)
        with self.assertRaises(G.GenError):
            O.add_manual(fs, UID, 'M2', S1, 0)


class Actions(unittest.TestCase):
    def setUp(self):
        self.fs = make()
        do_import(self.fs)
        self.a = one(self.fs, 'A100')['id']

    def test_nothing_happens_without_a_confirmed_action(self):
        self.assertEqual(one(self.fs, 'A100')['status'], 'new')
        self.assertEqual(vrow(self.fs, S1)['reserved'], 0)

    def test_full_happy_path_moves_stock_once(self):
        fs = self.fs
        O.act(fs, UID, [self.a], 'ready')
        self.assertEqual(one(fs, 'A100')['status'], 'ready_to_ship')
        O.act(fs, UID, [self.a], 'reserve')
        self.assertEqual((vrow(fs, S1)['stock'], vrow(fs, S1)['reserved']), (8, 2))
        r = O.act(fs, UID, [self.a], 'ship', tracking_id='AWB77', courier='Test Courier')
        self.assertEqual(r['changed'], [self.a])
        o = one(fs, 'A100')
        self.assertEqual((o['status'], o['stock_state'], o['tracking_id']), ('shipped', 'shipped', 'AWB77'))
        self.assertEqual((vrow(fs, S1)['stock'], vrow(fs, S1)['reserved']), (8, 0))
        self.assertEqual(O.act(fs, UID, [self.a], 'ship')['changed'], [])  # cannot ship twice
        self.assertEqual((vrow(fs, S1)['stock'], vrow(fs, S1)['reserved']), (8, 0))
        O.act(fs, UID, [self.a], 'deliver')
        self.assertEqual(one(fs, 'A100')['status'], 'delivered')
        self.assertTrue(all(m['source'] == 'order_event' and m['ref'] == self.a for m in fs.tables['stock_movements']))
        self.assertEqual([e['event'] for e in fs.tables['order_events'] if e['order_id'] == self.a],
                         ['imported', 'ready', 'reserve', 'ship', 'deliver'])

    def test_ship_without_reserving_first_does_both(self):
        fs = self.fs
        O.act(fs, UID, [self.a], 'ship')
        self.assertEqual((vrow(fs, S1)['stock'], vrow(fs, S1)['reserved']), (8, 0))
        self.assertEqual([m['kind'] for m in fs.tables['stock_movements']], ['reserve', 'ship'])

    def test_not_enough_stock_refuses_and_changes_nothing(self):
        fs = self.fs
        vrow(fs, S1)['stock'] = 1
        r = O.act(fs, UID, [self.a], 'ship')
        self.assertEqual(r['changed'], [])
        self.assertIn('Not enough available stock', r['refused'][0]['reason'])
        o = one(fs, 'A100')
        self.assertEqual((o['status'], o['stock_state']), ('new', 'none'))
        self.assertEqual(vrow(fs, S1)['stock'], 1)

    def test_failed_ship_after_reserve_keeps_the_record_and_can_be_cancelled(self):
        fs = self.fs
        O.act(fs, UID, [self.a], 'reserve')
        vrow(fs, S1)['reserved'] = 0  # something outside the app removed the reservation
        r = O.act(fs, UID, [self.a], 'ship')
        self.assertEqual(r['changed'], [])
        self.assertEqual(one(fs, 'A100')['stock_state'], 'reserved')

    def test_cancel_releases_reserved_stock_only_when_the_seller_cancels(self):
        fs = self.fs
        O.act(fs, UID, [self.a], 'reserve')
        O.act(fs, UID, [self.a], 'cancel')
        o = one(fs, 'A100')
        self.assertEqual((o['status'], o['stock_state']), ('cancelled', 'released'))
        self.assertEqual((vrow(fs, S1)['stock'], vrow(fs, S1)['reserved']), (10, 0))

    def test_shipped_order_cannot_be_cancelled_here(self):
        fs = self.fs
        O.act(fs, UID, [self.a], 'ship')
        r = O.act(fs, UID, [self.a], 'cancel')
        self.assertEqual(r['changed'], [])
        self.assertIn('Returns', r['refused'][0]['reason'])

    def test_unmatched_sku_can_ship_but_moves_no_stock(self):
        fs = self.fs
        u = one(fs, 'A102')['id']
        self.assertEqual(O.act(fs, UID, [u], 'reserve')['changed'], [])
        self.assertEqual(O.act(fs, UID, [u], 'ship')['changed'], [u])
        self.assertEqual(one(fs, 'A102')['stock_state'], 'none')
        self.assertNotIn('stock_movements', fs.tables)

    def test_deliver_needs_shipped_and_unknown_inputs(self):
        fs = self.fs
        self.assertEqual(O.act(fs, UID, [self.a], 'deliver')['changed'], [])
        with self.assertRaises(G.GenError):
            O.act(fs, UID, [self.a], 'refund')
        with self.assertRaises(G.GenError):
            O.act(fs, UID, [], 'ship')
        r = O.act(fs, UID, ['00000000-0000-0000-0000-00000000dead'], 'ship')
        self.assertEqual(r['refused'][0]['reason'], 'Not found.')

    def test_tracking_can_be_added_later(self):
        O.set_tracking(self.fs, UID, self.a, ' AWB9 ', 'Courier')
        self.assertEqual(one(self.fs, 'A100')['tracking_id'], 'AWB9')
        with self.assertRaises(G.GenError):
            O.set_tracking(self.fs, UID, self.a, '  ')


class AlertsAndReports(unittest.TestCase):
    def test_deadline_alerts_on_the_right_days(self):
        fs = make()
        do_import(fs)
        today = datetime.date(2026, 12, 30)
        kinds = {(a['kind'], a['text'].split(' ')[0]) for a in O.alerts(fs, today)}
        self.assertIn(('due_today', 'A100'), kinds)
        self.assertIn(('due_tomorrow', 'A101'), kinds)
        self.assertIn(('overdue', 'A102'), kinds)
        self.assertIn(('sku_unmatched', 'A102'), kinds)
        self.assertIn(('file_differs', 'A101'), kinds)  # file says Shipped, we have not confirmed
        self.assertEqual(O.alerts(fs, today)[0]['level'], 'error')  # overdue first

    def test_shipped_orders_do_not_alert(self):
        fs = make()
        do_import(fs)
        O.act(fs, UID, [one(fs, 'A100')['id']], 'ship')
        self.assertFalse([a for a in O.alerts(fs, datetime.date(2026, 12, 30)) if a['text'].startswith('A100')])

    def test_summary_filters(self):
        fs = make()
        do_import(fs)
        O.act(fs, UID, [one(fs, 'A100')['id']], 'ship')
        s = O.summary(fs)
        self.assertEqual((s['orders'], s['by_status']), (3, {'shipped': 1, 'new': 2}))
        self.assertEqual(s['units_by_status']['shipped'], 2)
        self.assertEqual(O.summary(fs, '2026-12-26', '2026-12-31')['orders'], 2)
        self.assertEqual(O.summary(fs, category='tops_shirts')['orders'], 2)
        with self.assertRaises(G.GenError):
            O.summary(fs, 'yesterday')


if __name__ == '__main__':
    unittest.main()
