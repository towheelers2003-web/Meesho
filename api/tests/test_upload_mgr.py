"""Phase 5 tests. Run from the api folder:  python -m unittest discover -s tests -v

These use a FAKE database and a SYNTHETIC template (not Meesho's real one). They prove our own
queue rules: duplicates are stopped, retries are safe, "confirmed" is never automatic, and a
Meesho-style result file with an ERROR MESSAGE is read correctly. They do NOT prove that Meesho
accepts a file, because nothing here talks to Meesho.
"""
import io
import os
import sys
import unittest
import uuid

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import openpyxl

import catalog_gen as G
import upload_mgr as U
from test_catalog_gen import FakeSupa, UID, SIZES, xlsx

CAT = 'tops_shirts'
P1 = '00000001-0000-0000-0000-000000000000'
P2 = '00000002-0000-0000-0000-000000000000'


def fx_result_style():
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Women-Top---Fill this'
    names = ['ERROR STATUS', 'ERROR MESSAGE', 'Product Name', 'Variation', 'Meesho Price', 'MRP', 'Inventory',
             'Color', 'Product Description', 'Image 1 (Front)', 'Product ID / Style ID', 'SKU ID']
    ws.append(['Women Top'] + [None] * 11)
    ws.append(['Do not fill this column.', 'Do not fill this column.'] + ['* Compulsory Field'] * 7 +
              ['Optional Field', 'Optional Field', 'Optional Field'])
    ws.append(names)
    return xlsx(wb)


class DB(FakeSupa):
    """FakeSupa + the few extras Phase 5 needs, and the same one-live-entry rule as the real database."""
    live = ('file_ready', 'submitted', 'confirmed')

    def __init__(self):
        super().__init__()
        self.hide_live = False

    def select(self, table, query):
        if self.hide_live and table == 'upload_items' and 'status=in.(file_ready' in query:
            return []
        return super().select(table, query)

    def insert(self, table, row):
        row = dict(row)
        row.setdefault('id', str(uuid.uuid4()))
        if table == 'upload_items':
            row.setdefault('status', 'file_ready')
            if row['status'] in self.live and any(
                    r['product_id'] == row['product_id'] and r['status'] in self.live
                    for r in self.tables.get('upload_items', [])):
                raise Exception('duplicate key value violates unique constraint one_live_upload_per_product')
        if table == 'returns':
            row.setdefault('status', 'open'); row.setdefault('updated_at', '2026-12-29T00:00:00+00:00')
        if table == 'orders':  # the real database fills these in
            row.setdefault('status', 'new'); row.setdefault('stock_state', 'none'); row.setdefault('qty', 1)
            row.setdefault('created_at', '2026-12-29T00:00:00+00:00')
        self.tables.setdefault(table, []).append(row)
        return row

    def insert_many(self, table, rows):
        return [self.insert(table, r) for r in rows]

    def delete(self, table, query):
        gone = {id(r) for r in self._rows(table, query)}
        self.tables[table] = [r for r in self.tables.get(table, []) if id(r) not in gone]

    def update(self, table, query, patch):
        for r in self._rows(table, query):
            r.update(patch)


def setup(n_products=1):
    fs = DB()
    data = fx_result_style()
    path = UID + '/templates/%s.xlsx' % CAT
    fs.files[('catalog-files', path)] = data
    G.inspect_and_save(fs, UID, CAT, path, 't.xlsx')
    fs.tables['products'], fs.tables['product_variants'] = [], []
    fs.tables['product_attributes'], fs.tables['product_pricing'], fs.tables['product_images'] = [], [], []
    for n in range(1, n_products + 1):
        add_product(fs, n)
    return fs


def add_product(fs, n, title='Maroon printed top for women', sku=None):
    pid = '%08d-0000-0000-0000-000000000000' % n
    sku = sku or 'XXX-2026-%04d' % n
    fs.tables['products'].append({'id': pid, 'category': CAT, 'title': title, 'description': 'A maroon top.', 'sku': sku,
                                  'hsn_code': '6106', 'gst_percent': 5, 'catalog_status': 'ready'})
    fs.tables['product_attributes'].append({'product_id': pid, 'key': 'colour', 'value': 'Maroon', 'source': 'user', 'confirmed': True})
    fs.tables['product_variants'] += [{'product_id': pid, 'size': s, 'sku': sku + '-' + s, 'stock': 4} for s in SIZES]
    fs.tables['product_pricing'].append({'product_id': pid, 'mrp': 999, 'selling_price': 499})
    return pid


def items(fs, **kw):
    return [r for r in fs.tables.get('upload_items', []) if all(r.get(k) == v for k, v in kw.items())]


class Queue(unittest.TestCase):
    def test_happy_path_makes_file_batch_item_and_history(self):
        fs = setup()
        r = U.queue_batch(fs, UID, CAT, [P1])
        self.assertEqual((r['queued'], r['skipped']), (1, []), r)
        self.assertTrue(('catalog-files', r['storage_path']) in fs.files)
        it = items(fs)[0]
        self.assertEqual((it['status'], it['attempt_no'], it['product_id']), ('file_ready', 1, P1))
        self.assertEqual(it['variant_skus'], ['XXX-2026-0001-S', 'XXX-2026-0001-M', 'XXX-2026-0001-L'])
        self.assertEqual(fs.tables['upload_batches'][0]['item_count'], 1)
        self.assertEqual([e['event'] for e in fs.tables['upload_events']], ['queued'])

    def test_second_tap_does_not_create_a_duplicate(self):
        fs = setup()
        U.queue_batch(fs, UID, CAT, [P1])
        r = U.queue_batch(fs, UID, CAT, [P1])
        self.assertEqual(r['queued'], 0)
        self.assertIn('Already in the queue', r['skipped'][0]['reason'])
        self.assertEqual(len(items(fs)), 1)
        self.assertEqual(len(fs.tables['catalog_exports']), 1)  # no second file either

    def test_database_rule_catches_a_race(self):
        fs = setup()
        U.queue_batch(fs, UID, CAT, [P1])
        fs.hide_live = True  # simulates two phones tapping at the same moment
        r = U.queue_batch(fs, UID, CAT, [P1])
        self.assertEqual(r['queued'], 0)
        self.assertEqual(len(items(fs)), 1)
        self.assertIn('Could not queue', r['skipped'][0]['reason'])

    def test_duplicate_sku_from_another_product_is_stopped(self):
        fs = setup(2)
        U.queue_batch(fs, UID, CAT, [P1])
        for v in fs.tables['product_variants']:
            if v['product_id'] == P2 and v['size'] == 'M':
                v['sku'] = 'XXX-2026-0001-M'
        r = U.queue_batch(fs, UID, CAT, [P2])
        self.assertEqual(r['queued'], 0)
        self.assertIn('Duplicate SKU', r['skipped'][0]['reason'])

    def test_same_title_is_a_warning_only(self):
        fs = setup(2)
        U.queue_batch(fs, UID, CAT, [P1])
        r = U.queue_batch(fs, UID, CAT, [P2])
        self.assertEqual(r['queued'], 1)
        self.assertTrue(any('same title' in w for w in r['warnings']))

    def test_wrong_category_and_unknown_product_are_skipped(self):
        fs = setup()
        fs.tables['products'][0]['category'] = 'kurtis'
        r = U.queue_batch(fs, UID, CAT, [P1, '00000009-0000-0000-0000-000000000000'])
        self.assertEqual(r['queued'], 0)
        self.assertEqual(len(r['skipped']), 2)

    def test_not_ready_product_is_not_queued(self):
        fs = setup()
        fs.tables['products'][0]['catalog_status'] = 'draft'
        r = U.queue_batch(fs, UID, CAT, [P1])
        self.assertEqual(r['queued'], 0)
        self.assertEqual(items(fs), [])
        self.assertIsNone(r['batch_id'])

    def test_bad_ids_and_empty_lists_are_refused(self):
        fs = setup()
        with self.assertRaises(G.GenError):
            U.queue_batch(fs, UID, CAT, [])
        with self.assertRaises(G.GenError):
            U.queue_batch(fs, UID, CAT, ["x'); drop table products;--"])
        with self.assertRaises(G.GenError):
            U.queue_batch(fs, UID, 'shoes', [P1])


class Actions(unittest.TestCase):
    def queued(self):
        fs = setup()
        U.queue_batch(fs, UID, CAT, [P1])
        return fs, items(fs)[0]['id']

    def test_nothing_is_confirmed_by_itself(self):
        fs, iid = self.queued()
        self.assertEqual(items(fs)[0]['status'], 'file_ready')
        self.assertIsNone(items(fs)[0].get('confirmed_source'))

    def test_cannot_confirm_before_submitting(self):
        fs, iid = self.queued()
        r = U.act(fs, UID, [iid], 'confirm')
        self.assertEqual(r['changed'], [])
        self.assertEqual(items(fs)[0]['status'], 'file_ready')

    def test_submit_then_confirm_is_labelled_as_seller(self):
        fs, iid = self.queued()
        U.act(fs, UID, [iid], 'submit')
        self.assertEqual(items(fs)[0]['status'], 'submitted')
        U.act(fs, UID, [iid], 'confirm', meesho_ref='  CAT-123  ')
        it = items(fs)[0]
        self.assertEqual((it['status'], it['confirmed_source'], it['meesho_ref']), ('confirmed', 'seller', 'CAT-123'))
        ev = [e for e in fs.tables['upload_events'] if e['event'] == 'confirm'][0]
        self.assertEqual(ev['detail']['source'], 'seller')

    def test_confirmed_item_cannot_be_cancelled_or_requeued(self):
        fs, iid = self.queued()
        U.act(fs, UID, [iid], 'submit'); U.act(fs, UID, [iid], 'confirm')
        self.assertEqual(U.act(fs, UID, [iid], 'cancel')['changed'], [])
        r = U.queue_batch(fs, UID, CAT, [P1])
        self.assertEqual(r['queued'], 0)
        self.assertIn('duplicate', r['skipped'][0]['reason'])

    def test_unknown_item_and_action(self):
        fs, iid = self.queued()
        r = U.act(fs, UID, ['00000000-0000-0000-0000-00000000dead'], 'submit')
        self.assertEqual(r['refused'][0]['reason'], 'Not found.')
        with self.assertRaises(G.GenError):
            U.act(fs, UID, [iid], 'mark_uploaded')

    def test_cancel_frees_product_for_a_fresh_queue(self):
        fs, iid = self.queued()
        U.act(fs, UID, [iid], 'cancel')
        r = U.queue_batch(fs, UID, CAT, [P1])
        self.assertEqual(r['queued'], 1)
        self.assertEqual(sorted(i['attempt_no'] for i in items(fs)), [1, 2])


class ResultFile(unittest.TestCase):
    def result_file(self, fs, errors):
        """Takes the file we made and fills ERROR MESSAGE the way Meesho's returned file would."""
        path = fs.tables['upload_batches'][0]['storage_path']
        wb = openpyxl.load_workbook(io.BytesIO(fs.files[('catalog-files', path)]))
        ws = wb['Women-Top---Fill this']
        head = {str(c.value).split('\n')[0]: c.column for c in ws[3] if c.value}
        for r in range(4, ws.max_row + 1):
            sku = ws.cell(row=r, column=head['SKU ID']).value
            if sku in errors:
                ws.cell(row=r, column=head['ERROR STATUS'], value='Failed')
                ws.cell(row=r, column=head['ERROR MESSAGE'], value=errors[sku])
        up = UID + '/results/r.xlsx'
        fs.files[('catalog-files', up)] = xlsx(wb)
        return up

    def test_error_rows_flag_the_item_and_clean_rows_do_not_confirm(self):
        fs = setup(2)
        U.queue_batch(fs, UID, CAT, [P1, P2])
        a, b = [i['id'] for i in items(fs)]
        U.act(fs, UID, [a, b], 'submit')
        up = self.result_file(fs, {'XXX-2026-0001-M': 'Image 1 is not valid'})
        r = U.import_result(fs, UID, fs.tables['upload_batches'][0]['id'], up, 'r.xlsx')
        self.assertEqual((r['errors_found'], r['no_error_rows']), (1, 1))
        by = {i['product_id']: i for i in items(fs)}
        self.assertEqual(by[P1]['status'], 'meesho_error')
        self.assertIn('Image 1 is not valid', by[P1]['response']['errors'][0]['text'])
        self.assertEqual(by[P2]['status'], 'submitted')  # NOT confirmed
        self.assertTrue(any(e['event'] == 'result_no_error_shown' for e in fs.tables['upload_events']))

    def test_failed_item_can_be_retried_once_without_duplicates(self):
        fs = setup()
        U.queue_batch(fs, UID, CAT, [P1])
        U.act(fs, UID, [items(fs)[0]['id']], 'submit')
        up = self.result_file(fs, {'XXX-2026-0001-S': 'Price must be lower than MRP'})
        U.import_result(fs, UID, fs.tables['upload_batches'][0]['id'], up)
        r1 = U.queue_batch(fs, UID, CAT, [P1])
        r2 = U.queue_batch(fs, UID, CAT, [P1])  # second tap
        self.assertEqual((r1['queued'], r2['queued']), (1, 0))
        live = [i for i in items(fs) if i['status'] in ('file_ready', 'submitted', 'confirmed')]
        self.assertEqual(len(live), 1)
        self.assertEqual(live[0]['attempt_no'], 2)
        self.assertEqual(len(items(fs, status='meesho_error')), 1)  # old attempt stays as history

    def test_other_users_file_is_refused(self):
        fs = setup()
        U.queue_batch(fs, UID, CAT, [P1])
        with self.assertRaises(G.GenError):
            U.import_result(fs, UID, fs.tables['upload_batches'][0]['id'], '22222222-2222-2222-2222-222222222222/x.xlsx')

    def test_garbage_file_gives_a_clear_error(self):
        fs = setup()
        U.queue_batch(fs, UID, CAT, [P1])
        fs.files[('catalog-files', UID + '/results/bad.xlsx')] = b'not a spreadsheet'
        with self.assertRaises(G.GenError):
            U.import_result(fs, UID, fs.tables['upload_batches'][0]['id'], UID + '/results/bad.xlsx')


if __name__ == '__main__':
    unittest.main()
