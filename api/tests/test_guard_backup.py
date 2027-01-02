import ast
import csv
import datetime
import io
import json
import os
import sys
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import backup_mgr as B
import guard
from test_upload_mgr import DB


class Guard(unittest.TestCase):
    def setUp(self):
        guard.reset()

    def test_blocks_after_the_limit_and_frees_up_later(self):
        n, secs = guard.LIMITS['styles']
        for i in range(n):
            guard.check('u1', 'styles', now=1000 + i)
        with self.assertRaises(guard.RateLimited) as c:
            guard.check('u1', 'styles', now=1000 + n)
        self.assertIn('Try again', str(c.exception))
        guard.check('u1', 'styles', now=1000 + secs + 1)          # the first hit has aged out

    def test_users_and_buckets_are_separate(self):
        n, _ = guard.LIMITS['backup']
        for i in range(n):
            guard.check('u1', 'backup', now=5)
        guard.check('u2', 'backup', now=5)
        guard.check('u1', 'ai', now=5)

    def test_every_expensive_endpoint_is_limited(self):
        src = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'main.py')).read()
        fns = {f.name: f for f in ast.parse(src).body if isinstance(f, ast.FunctionDef)}
        want = {'process': 'photos', 'identify': 'ai', 'status_suggest': 'ai', 'manager_ask': 'ai', 'styles_make': 'styles',
                'backup_export': 'backup'}
        for name, bucket in want.items():
            calls = [n for n in ast.walk(fns[name]) if isinstance(n, ast.Call) and getattr(n.func, 'id', '') == '_limit']
            self.assertEqual(len(calls), 1, name)
            self.assertEqual(calls[0].args[1].value, bucket, name)
        self.assertEqual(len([n for n in ast.walk(fns['inspect_template']) if isinstance(n, ast.Call) and getattr(n.func, 'id', '') == '_limit']), 0)


class Backup(unittest.TestCase):
    def test_zip_has_a_csv_per_table_and_a_manifest(self):
        fs = DB()
        fs.tables['orders'] = [{'id': 'o1', 'order_ref': 'A1', 'qty': 2, 'note': 'नमस्ते', 'meta': {'a': 1}, 'x': None}]
        fs.tables['expenses'] = [{'id': 'e1', 'amount': 10.5}]
        data, man = B.export(fs, datetime.date(2027, 1, 2))
        z = zipfile.ZipFile(io.BytesIO(data))
        names = set(z.namelist())
        self.assertEqual(names, {t + '.csv' for t in B.TABLES} | {'MANIFEST.json'})
        self.assertEqual(man['tables']['orders'], 1)
        self.assertEqual(man['tables']['products'], 0)
        rows = list(csv.reader(io.StringIO(z.read('orders.csv').decode('utf-8-sig'))))
        self.assertEqual(rows[0], ['id', 'order_ref', 'qty', 'note', 'meta', 'x'])
        self.assertEqual(rows[1], ['o1', 'A1', '2', 'नमस्ते', '{"a": 1}', ''])
        self.assertEqual(json.loads(z.read('MANIFEST.json'))['made_on'], '2027-01-02')
        self.assertIn('Photos are not included', man['note'])

    def test_one_broken_table_is_reported_and_the_rest_still_saved(self):
        fs = DB()
        real = fs.select

        def select(t, q):
            if t == 'settlements':
                raise RuntimeError('boom')
            return real(t, q)
        fs.select = select
        data, man = B.export(fs)
        self.assertEqual([p['table'] for p in man['problems']], ['settlements'])
        self.assertNotIn('settlements.csv', zipfile.ZipFile(io.BytesIO(data)).namelist())
        self.assertIn('orders.csv', zipfile.ZipFile(io.BytesIO(data)).namelist())

    def test_backup_covers_every_table_of_the_real_database(self):
        real = {'catalog_status', 'catalog_status_history', 'expenses', 'finance_audit', 'order_events', 'order_import_settings',
                'order_imports', 'orders', 'product_attributes', 'product_events', 'product_images', 'product_pricing',
                'product_variants', 'products', 'return_events', 'returns', 'seller_settings', 'settlement_import_settings',
                'settlement_imports', 'settlements', 'sku_counters', 'stock_movements', 'upload_batches', 'upload_events',
                'upload_items', 'meesho_links'}                      # 26 tables, read from the live database on 2 Jan 2027
        self.assertEqual(set(B.TABLES), real)

    def test_every_table_in_the_backup_exists_in_the_sql_files(self):
        root = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'supabase')
        sql = ' '.join(open(os.path.join(root, f)).read() for f in os.listdir(root))
        for t in B.TABLES:
            self.assertIn('create table if not exists ' + t, sql, t)


if __name__ == '__main__':
    unittest.main()
