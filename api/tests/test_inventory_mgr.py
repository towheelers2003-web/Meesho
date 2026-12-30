"""Phase 7 tests (fake database). Run: python -m unittest discover -s tests -v

The REAL stock rules live in the database function apply_stock_movement. That function was tested
separately against the real database inside a rolled-back transaction (see docs/phase7_test_report.md).
The fake database here repeats the same rules so we can test this Python layer: input checks, which
action maps to which numbers, bulk preview/apply, reports and alerts.
"""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import catalog_gen as G
import inventory_mgr as I
from supa import SupaError
from test_catalog_gen import UID
from test_upload_mgr import DB, setup, P1


class InvDB(DB):
    def __init__(self):
        super().__init__()

    def _rows(self, table, query):
        # PostgREST quotes values inside in.(...); the base fake does not know that
        return super()._rows(table, query.replace('"', ''))

    def rpc(self, fn, a):
        assert fn == 'apply_stock_movement'
        v = next((x for x in self.tables['product_variants'] if x['id'] == a['p_variant']), None)
        if not v:
            raise SupaError('POST rpc -> 404 {"message":"Variant not found"}')
        if a['p_ref'] is not None and any(
                m['source'] == a['p_source'] and m['ref'] == a['p_ref'] and m['kind'] == a['p_kind'] and m['variant_id'] == v['id']
                for m in self.tables.get('stock_movements', [])):
            return {'duplicate': True, 'sku': v['sku'], 'available': v['stock'], 'reserved': v['reserved'], 'damaged': v['damaged']}
        v.setdefault('returned_hold', 0)
        for key, d, name in (('stock', a['p_d_avail'], 'available'), ('reserved', a['p_d_res'], 'reserved'),
                             ('damaged', a['p_d_dmg'], 'damaged'), ('returned_hold', a.get('p_d_hold', 0), 'returned (waiting for inspection)')):
            if v[key] + d < 0:
                raise SupaError('POST rpc -> 400 {"message":"Not enough %s stock for %s (have %d, need %d)"}' % (name, v['sku'], v[key], -d))
        v['stock'] += a['p_d_avail']; v['reserved'] += a['p_d_res']; v['damaged'] += a['p_d_dmg']
        v['returned_hold'] += a.get('p_d_hold', 0)
        self.tables.setdefault('stock_movements', []).append(
            {'variant_id': v['id'], 'kind': a['p_kind'], 'source': a['p_source'], 'ref': a['p_ref'],
             'd': (a['p_d_avail'], a['p_d_res'], a['p_d_dmg']), 'reason': a['p_reason']})
        return {'duplicate': False, 'sku': v['sku'], 'available': v['stock'], 'reserved': v['reserved'],
                'damaged': v['damaged'], 'hold': v['returned_hold']}


def make():
    fs = setup(2)
    fs.__class__ = InvDB
    for n, v in enumerate(fs.tables['product_variants']):
        v.update({'id': '10000000-0000-0000-0000-%012d' % n, 'stock': 10, 'reserved': 0, 'damaged': 0, 'returned_hold': 0, 'low_stock_at': 5})
    return fs


def vid(fs, sku):
    return next(v['id'] for v in fs.tables['product_variants'] if v['sku'] == sku)


def vrow(fs, sku):
    return next(v for v in fs.tables['product_variants'] if v['sku'] == sku)


S1 = 'XXX-2026-0001-S'


class Moves(unittest.TestCase):
    def test_each_action_moves_the_right_buckets(self):
        fs = make(); v = vid(fs, S1)
        I.move(fs, UID, v, 'add', 5)
        self.assertEqual(vrow(fs, S1)['stock'], 15)
        I.move(fs, UID, v, 'reserve', 4)
        self.assertEqual((vrow(fs, S1)['stock'], vrow(fs, S1)['reserved']), (11, 4))
        I.move(fs, UID, v, 'release', 1)
        self.assertEqual((vrow(fs, S1)['stock'], vrow(fs, S1)['reserved']), (12, 3))
        I.move(fs, UID, v, 'damage', 2)
        self.assertEqual((vrow(fs, S1)['stock'], vrow(fs, S1)['damaged']), (10, 2))
        I.move(fs, UID, v, 'restore_damaged', 1)
        I.move(fs, UID, v, 'write_off_damaged', 1)
        r = vrow(fs, S1)
        self.assertEqual((r['stock'], r['reserved'], r['damaged']), (11, 3, 0))

    def test_negative_stock_is_refused_with_a_clear_message(self):
        fs = make()
        with self.assertRaises(G.GenError) as c:
            I.move(fs, UID, vid(fs, S1), 'remove', 11)
        self.assertIn('Not enough available stock', str(c.exception))
        self.assertEqual(vrow(fs, S1)['stock'], 10)
        with self.assertRaises(G.GenError):
            I.move(fs, UID, vid(fs, S1), 'release', 1)  # nothing reserved

    def test_bad_quantities_and_actions(self):
        fs = make(); v = vid(fs, S1)
        for q in (0, -3, 2.5, '4', True, 10 ** 9):
            with self.assertRaises(G.GenError, msg=repr(q)):
                I.move(fs, UID, v, 'add', q)
        with self.assertRaises(G.GenError):
            I.move(fs, UID, v, 'ship', 1)           # sellers cannot fake a shipment
        with self.assertRaises(G.GenError):
            I.move(fs, UID, v, 'return_restock', 1)  # nor a return
        with self.assertRaises(G.GenError):
            I.move(fs, UID, 'not-an-id', 'add', 1)
        with self.assertRaises(G.GenError):
            I.move(fs, UID, '10000000-0000-0000-0000-00000000ffff', 'add', 1)

    def test_set_available_records_the_difference(self):
        fs = make(); v = vid(fs, S1)
        I.move(fs, UID, v, 'set_available', 3)
        self.assertEqual(vrow(fs, S1)['stock'], 3)
        self.assertEqual(fs.tables['stock_movements'][-1]['d'], (-7, 0, 0))
        r = I.move(fs, UID, v, 'set_available', 3)
        self.assertTrue(r['unchanged'])
        self.assertEqual(len(fs.tables['stock_movements']), 1)
        I.move(fs, UID, v, 'set_available', 0)  # zero is allowed
        self.assertEqual(vrow(fs, S1)['stock'], 0)

    def test_order_events_are_verified_by_reference_and_never_double_count(self):
        fs = make(); v = vid(fs, S1)
        I.move(fs, UID, v, 'reserve', 2)
        I.move(fs, UID, v, 'ship', 2, 'order 77', source='order_event', ref='ORD-77')
        again = I.move(fs, UID, v, 'ship', 2, 'order 77', source='order_event', ref='ORD-77')
        self.assertTrue(again['duplicate'])
        self.assertEqual((vrow(fs, S1)['stock'], vrow(fs, S1)['reserved']), (8, 0))
        with self.assertRaises(G.GenError):  # an event without an order reference is refused
            I.move(fs, UID, v, 'ship', 1, source='order_event')
        with self.assertRaises(G.GenError):  # a seller change cannot pretend to be an order
            I.move(fs, UID, v, 'add', 1, ref='ORD-1')

    def test_threshold(self):
        fs = make()
        I.set_threshold(fs, vid(fs, S1), 8)
        self.assertEqual(vrow(fs, S1)['low_stock_at'], 8)
        with self.assertRaises(G.GenError):
            I.set_threshold(fs, vid(fs, S1), -1)


class Bulk(unittest.TestCase):
    def test_preview_changes_nothing(self):
        fs = make()
        r = I.bulk(fs, UID, 'sku,quantity\nXXX-2026-0001-S,4\nXXX-2026-0001-M,12\n')
        self.assertFalse(r['applied'])
        self.assertEqual([(p['sku'], p['old'], p['new']) for p in r['preview']],
                         [('XXX-2026-0001-S', 10, 4), ('XXX-2026-0001-M', 10, 12)])
        self.assertEqual(vrow(fs, S1)['stock'], 10)

    def test_apply_set_and_add_modes_write_history(self):
        fs = make()
        r = I.bulk(fs, UID, 'sku,quantity,mode\nXXX-2026-0001-S,4,set\nXXX-2026-0001-M,-3,add\n', apply=True)
        self.assertTrue(r['applied'])
        self.assertEqual((vrow(fs, S1)['stock'], vrow(fs, 'XXX-2026-0001-M')['stock']), (4, 7))
        self.assertEqual({m['source'] for m in fs.tables['stock_movements']}, {'bulk'})

    def test_any_problem_means_nothing_is_applied(self):
        fs = make()
        csv_text = 'sku,quantity\nXXX-2026-0001-S,4\nNOPE-1,5\nXXX-2026-0001-M,abc\nXXX-2026-0001-S,9\n'
        r = I.bulk(fs, UID, csv_text, apply=True)
        self.assertFalse(r['applied'])
        text = ' | '.join(e['text'] for e in r['errors'])
        for part in ('not found', 'whole number', 'repeated'):
            self.assertIn(part, text)
        self.assertEqual(vrow(fs, S1)['stock'], 10)
        self.assertNotIn('stock_movements', fs.tables)

    def test_add_that_would_go_negative_is_an_error(self):
        fs = make()
        r = I.bulk(fs, UID, 'sku,quantity,mode\nXXX-2026-0001-S,-11,add\n', apply=True)
        self.assertFalse(r['applied'])
        self.assertIn('below zero', r['errors'][0]['text'])

    def test_file_format_problems(self):
        fs = make()
        for bad in ('', '   ', 'name,count\nA,1\n'):
            with self.assertRaises(G.GenError, msg=repr(bad)):
                I.bulk(fs, UID, bad)
        r = I.bulk(fs, UID, '\ufeffSKU;Quantity\nXXX-2026-0001-S;6\n', apply=True)  # Excel-style file
        self.assertTrue(r['applied'])
        self.assertEqual(vrow(fs, S1)['stock'], 6)

    def test_unchanged_rows_write_no_history(self):
        fs = make()
        r = I.bulk(fs, UID, 'sku,quantity\nXXX-2026-0001-S,10\n', apply=True)
        self.assertTrue(r['applied'])
        self.assertEqual(r['changed'], 0)
        self.assertNotIn('stock_movements', fs.tables)


class Reports(unittest.TestCase):
    def test_product_and_category_reports_and_alerts(self):
        fs = make()
        vrow(fs, S1)['stock'] = 0
        vrow(fs, 'XXX-2026-0001-M')['stock'] = 3
        vrow(fs, 'XXX-2026-0001-L')['reserved'] = 2
        vrow(fs, 'XXX-2026-0001-L')['damaged'] = 1
        r = I.report(fs, 'product')
        self.assertEqual([x['sku'] for x in r['out_of_stock']], [S1])
        self.assertEqual([x['sku'] for x in r['low_stock']], ['XXX-2026-0001-M'])
        row = next(x for x in r['rows'] if x['sku'] == 'XXX-2026-0001')
        self.assertEqual((row['sizes'], row['available'], row['reserved'], row['damaged'], row['low'], row['out']),
                         (3, 13, 2, 1, 1, 1))
        c = I.report(fs, 'category')
        self.assertEqual(c['rows'][0]['key'], 'tops_shirts')
        self.assertEqual(c['totals']['available'], 13 + 30 - 0)  # product 2 has 3 sizes of 10

    def test_value_only_where_a_cost_exists(self):
        fs = make()
        fs.tables['product_pricing'][0]['purchase_cost'] = 100
        r = I.report(fs, 'product')
        a = next(x for x in r['rows'] if x['sku'] == 'XXX-2026-0001')
        b = next(x for x in r['rows'] if x['sku'] == 'XXX-2026-0002')
        self.assertEqual((a['value_at_cost'], a['units_without_cost']), (3000.0, 0))
        self.assertEqual((b['value_at_cost'], b['units_without_cost']), (0.0, 30))  # not guessed
        self.assertEqual(r['totals']['units_without_cost'], 30)

    def test_bad_group(self):
        with self.assertRaises(G.GenError):
            I.report(make(), 'colour')


if __name__ == '__main__':
    unittest.main()
