"""Meesho Inventory Update File tests on an INVENTED file with the same layout as the real one. Run: python -m unittest discover -s tests -v"""
import io
import os
import sys
import unittest

import openpyxl

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import meesho_inv as M
from catalog_gen import GenError
from test_catalog_gen import UID
from test_upload_mgr import DB

HEAD = ['SERIAL NO', 'CATALOG NAME', 'CATALOG ID', 'PRODUCT NAME', 'PRODUCT ID', 'STYLE ID', 'VARIATION ID', 'VARIATION', 'STOCK',
        'SYSTEM STOCK COUNT', 'YOUR STOCK COUNT']
DESC = ['Row identifier', 'Catalog name', 'Catalog id', 'Product name', 'Product id', 'Product ID/Style ID', 'Variation id', 'Variation',
        'Stock type', 'Current system stock count', 'Edit this (keep empty if no change)']
P1, P2 = '00000001-0000-0000-0000-000000000000', '00000002-0000-0000-0000-000000000000'


def make_file(rows, head_row=1, lock=True):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Inventory-Update-Data-Fill This'
    for _ in range(head_row - 1):
        ws.append(['Instructions'])
    ws.append(HEAD)
    ws.append(DESC)
    for r in rows:
        ws.append(r)
    ws.cell(head_row + 1 + 1, 1).value = ws.cell(head_row + 1 + 1, 1).value
    if lock:
        ws.protection.sheet = True
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


ROWS = [[1, 'Cat A', '111', 'Top', '900001', 'sty1', 3, 'S', 'ALL', 1, None],
        [2, 'Cat A', '111', 'Top', '900001', 'sty1', 4, 'M', 'ALL', 2, None],
        [3, 'Cat B', '222', 'Shirt', '900002', 'sty2', 3, 'S', 'ALL', 5, None],
        [4, 'Cat B', '222', 'Shirt', '900002', 'sty2', 4, 'XXL', 'ALL', 0, None]]


def db():
    fs = DB()
    fs.tables['products'] = [{'id': P1, 'title': 'My top', 'sku': 'TOP-1'}, {'id': P2, 'title': 'My shirt', 'sku': 'SHT-1'}]
    fs.tables['product_variants'] = [
        {'id': 'v1', 'product_id': P1, 'size': 'S', 'sku': 'TOP-1-S', 'stock': 1},
        {'id': 'v2', 'product_id': P1, 'size': 'M', 'sku': 'TOP-1-M', 'stock': 7},
        {'id': 'v3', 'product_id': P2, 'size': 'S', 'sku': 'SHT-1-S', 'stock': 5}]
    fs.tables['meesho_links'] = []
    return fs


def cell(data, r, c):
    return openpyxl.load_workbook(io.BytesIO(data)).worksheets[0].cell(r, c).value


class Read(unittest.TestCase):
    def test_reads_rows_and_skips_the_description_line(self):
        rows, lay = M.read(make_file(ROWS))
        self.assertEqual([(r['product_id'], r['variation'], r['system']) for r in rows],
                         [('900001', 'S', 1), ('900001', 'M', 2), ('900002', 'S', 5), ('900002', 'XXL', 0)])
        self.assertEqual(lay['header_row'], 1)

    def test_header_can_be_on_a_later_row(self):
        rows, lay = M.read(make_file(ROWS, head_row=3))
        self.assertEqual((len(rows), lay['header_row']), (4, 3))

    def test_wrong_file_is_refused(self):
        wb = openpyxl.Workbook(); wb.active.append(['Order ID', 'SKU']); b = io.BytesIO(); wb.save(b)
        with self.assertRaises(GenError):
            M.read(b.getvalue())
        with self.assertRaises(GenError):
            M.read(b'not a spreadsheet')
        with self.assertRaises(GenError):
            M.read(make_file([]))


class Linking(unittest.TestCase):
    def test_link_matches_sizes_by_name_and_reports_the_rest(self):
        fs = db()
        r = M.link(fs, UID, make_file(ROWS), '900002', P2)
        self.assertEqual(r['linked'], 1)
        self.assertEqual(r['unmatched_sizes'], ['XXL'])
        self.assertEqual([(l['variation'], l['variant_id']) for l in fs.tables['meesho_links']], [('S', 'v3')])

    def test_relinking_replaces_the_old_link(self):
        fs = db()
        M.link(fs, UID, make_file(ROWS), '900001', P1)
        M.link(fs, UID, make_file(ROWS), '900001', P2)          # P2 has only size S
        self.assertEqual([(l['variation'], l['variant_id']) for l in fs.tables['meesho_links']], [('S', 'v3')])

    def test_bad_links_are_refused(self):
        fs = db()
        with self.assertRaises(GenError):
            M.link(fs, UID, make_file(ROWS), '999', P1)          # not in file
        with self.assertRaises(GenError):
            M.link(fs, UID, make_file(ROWS), '900001', '00000009-0000-0000-0000-000000000000')   # no such product
        with self.assertRaises(Exception):
            M.link(fs, UID, make_file(ROWS), '900001', 'bad')

    def test_unlink(self):
        fs = db()
        M.link(fs, UID, make_file(ROWS), '900001', P1)
        M.unlink(fs, '900001')
        self.assertEqual(fs.tables['meesho_links'], [])
        with self.assertRaises(GenError):
            M.unlink(fs, "1; drop table x")


class Fill(unittest.TestCase):
    def test_only_linked_rows_that_differ_are_written(self):
        fs = db()
        f = make_file(ROWS)
        M.link(fs, UID, f, '900001', P1)                        # S: app 1 vs Meesho 1 (same), M: app 7 vs Meesho 2 (differs)
        M.link(fs, UID, f, '900002', P2)                        # S: app 5 vs Meesho 5 (same)
        data, s = M.fill(fs, f)
        self.assertEqual([(u['sku'], u['meesho_count'], u['new_count']) for u in s['updated']], [('TOP-1-M', 2, 7)])
        self.assertEqual((s['already_same'], s['not_linked']), (2, 1))
        self.assertEqual(cell(data, 4, 11), 7)                  # M row (file row 4: head, desc, S, M)
        for r in (3, 5, 6):
            self.assertIsNone(cell(data, r, 11), r)

    def test_nothing_linked_means_nothing_written(self):
        fs = db()
        data, s = M.fill(fs, make_file(ROWS))
        self.assertEqual((s['updated'], s['not_linked']), ([], 4))
        self.assertTrue(all(cell(data, r, 11) is None for r in range(3, 7)))

    def test_everything_else_in_the_file_is_unchanged_and_sheet_stays_protected(self):
        fs = db()
        f = make_file(ROWS)
        M.link(fs, UID, f, '900001', P1)
        data, _ = M.fill(fs, f)
        a, b = openpyxl.load_workbook(io.BytesIO(f)).worksheets[0], openpyxl.load_workbook(io.BytesIO(data)).worksheets[0]
        for row in a.iter_rows():
            for c in row:
                if c.column != 11:
                    self.assertEqual(c.value, b[c.coordinate].value, c.coordinate)
        self.assertTrue(b.protection.sheet)

    def test_app_stock_is_never_changed(self):
        fs = db()
        f = make_file(ROWS)
        M.link(fs, UID, f, '900001', P1)
        M.fill(fs, f)
        self.assertEqual([v['stock'] for v in fs.tables['product_variants']], [1, 7, 5])

    def test_bad_app_stock_is_skipped_not_written(self):
        fs = db()
        f = make_file(ROWS)
        M.link(fs, UID, f, '900001', P1)
        fs.tables['product_variants'][1]['stock'] = -3
        data, s = M.fill(fs, f)
        self.assertEqual(len(s['skipped']), 1)
        self.assertIsNone(cell(data, 4, 11))


class Preview(unittest.TestCase):
    def test_preview_shows_links_and_changes(self):
        fs = db()
        f = make_file(ROWS)
        M.link(fs, UID, f, '900001', P1)
        p = M.preview(fs, f)
        self.assertEqual((p['rows'], p['linked_rows'], p['will_change']), (4, 2, 1))
        g = {x['meesho_product_id']: x for x in p['products']}
        self.assertEqual(g['900001']['linked_product_id'], P1)
        self.assertIsNone(g['900002']['linked_product_id'])
        self.assertEqual([r['will_change'] for r in g['900001']['rows']], [False, True])
        self.assertEqual({a['sku'] for a in p['app_products']}, {'TOP-1', 'SHT-1'})


class RealFile(unittest.TestCase):
    @unittest.skipUnless(os.getenv('MEESHO_INV_SAMPLE'), 'set MEESHO_INV_SAMPLE to a real Inventory Update file to run this')
    def test_real_meesho_file_is_read(self):
        rows, lay = M.read(open(os.environ['MEESHO_INV_SAMPLE'], 'rb').read())
        self.assertGreater(len(rows), 0)
        self.assertTrue(all(r['product_id'].isdigit() and r['variation'] for r in rows))


if __name__ == '__main__':
    unittest.main()
