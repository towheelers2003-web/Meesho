"""Supa.select must return every row, not just the first page the server is willing to send."""
import os
import re
import sys
import unittest
from urllib.parse import parse_qs

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from supa import Supa, SupaError


class Server(Supa):
    """Emulates PostgREST paging over N rows and records the requests."""
    def __init__(self, n):
        super().__init__('http://x', 'k', 't')
        self.rows = [{'id': i} for i in range(n)]
        self.calls = []

    def _json(self, method, path, payload=None, prefer=None):
        self.calls.append(path)
        q = parse_qs(path.split('?', 1)[1])
        lim = int(q.get('limit', ['100000'])[0]); off = int(q.get('offset', ['0'])[0])
        return self.rows[off:off + lim]


class Paging(unittest.TestCase):
    def test_reads_every_row_across_pages(self):
        for n in (0, 1, 499, 500, 501, 1000, 2600):
            s = Server(n)
            self.assertEqual(len(s.select('orders', 'select=*')), n, n)

    def test_stable_order_is_added(self):
        s = Server(3)
        s.select('orders', 'status=eq.new&select=*')
        self.assertIn('order=id.asc', s.calls[0])
        s.select('orders', 'order=created_at.desc&select=*')
        self.assertIn('order=created_at.desc,id.asc', s.calls[1])
        s.select('orders', 'order=id.desc&select=*')
        self.assertNotIn('id.asc', s.calls[2])

    def test_tables_without_id_column(self):
        s = Server(3)
        s.select('product_pricing', 'select=*')
        s.select('seller_settings', 'select=*')
        self.assertIn('order=product_id.asc', s.calls[0])
        self.assertNotIn('order=', s.calls[1])

    def test_order_key_matches_the_real_database_for_every_table(self):
        # (table -> primary key) read from the live database on 2 Jan 2027. A table without an `id` column must NOT be ordered by id.
        real_pk = {'catalog_status': 'product_id', 'order_import_settings': None, 'product_pricing': 'product_id', 'seller_settings': None,
                   'settlement_import_settings': None, 'sku_counters': None}
        others = ['catalog_status_history', 'expenses', 'finance_audit', 'meesho_links', 'order_events', 'order_imports', 'orders',
                  'product_attributes', 'product_events', 'product_images', 'product_variants', 'products', 'return_events', 'returns',
                  'settlement_imports', 'settlements', 'stock_movements', 'upload_batches', 'upload_events', 'upload_items']
        for t in list(real_pk) + others:
            s = Server(2)
            s.select(t, 'select=*')
            want = real_pk.get(t, 'id')
            if want:
                self.assertIn('order=%s.asc' % want, s.calls[0], t)
            else:
                self.assertNotIn('order=', s.calls[0], t)

    def test_callers_own_limit_is_respected(self):
        s = Server(2000)
        s.select('orders', 'select=*&limit=5')
        self.assertEqual(len(s.calls), 1)
        self.assertNotIn('offset=500', s.calls[0])

    def test_runaway_is_stopped(self):
        s = Server(10)
        s.MAX_ROWS = 1000
        s.rows = [{'id': i} for i in range(5000)]
        with self.assertRaises(SupaError):
            s.select('orders', 'select=*')


if __name__ == '__main__':
    unittest.main()
