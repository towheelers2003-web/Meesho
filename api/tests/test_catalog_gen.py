"""Phase 4 tests. Run from the api folder:  python -m unittest discover -s tests -v

IMPORTANT: the templates below are SYNTHETIC test fixtures made by this file. They are NOT
Meesho's real templates (those are only available inside the Supplier Panel). These tests prove
that the engine reads a template, matches columns, validates, fills and exports correctly.
They do not prove that Meesho accepts the resulting file.
"""
import io
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import openpyxl
from openpyxl.worksheet.datavalidation import DataValidation

import catalog_gen as G

UID = '11111111-1111-1111-1111-111111111111'
SIZES = ['S', 'M', 'L']


def xlsx(wb):
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def add_list(ws, ref, formula):
    dv = DataValidation(type='list', formula1=formula, allow_blank=True)
    ws.add_data_validation(dv)
    dv.add(ref)


# One synthetic template per category, each with a different layout on purpose.
def fx_kurtis():
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = 'Kurtis'
    ws.append(['Product Name*', 'Style ID*', 'SKU*', 'Size*', 'Colour*', 'MRP*', 'Price*', 'Stock*', 'Description*', 'Image 1*', 'Image 2'])
    return wb, 1


def fx_suits():
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = 'Suit catalog'
    ws.append(['Fill the sheet. Rows 2 and 3 tell which columns are needed.'])
    ws.append(['Mandatory', 'Mandatory', 'Mandatory', 'Mandatory', 'Mandatory', 'Optional', 'Mandatory', 'Mandatory', 'Mandatory'])
    ws.append(['Title', 'Seller SKU', 'Size', 'Color', 'Sleeve Type', 'MRP', 'Selling Price', 'Inventory', 'Photo URL'])
    add_list(ws, 'C4:C500', '"S,M,L,XL"')
    add_list(ws, 'E4:E500', '"Sleeveless,Short Sleeves,Full Sleeves"')
    return wb, 3


def fx_western():
    wb = openpyxl.Workbook(); ins = wb.active; ins.title = 'Instructions'
    ins.append(['Read this first. This sheet has one long line of text only.'])
    ws = wb.create_sheet('Western Wear'); lists = wb.create_sheet('lists')
    ws.append(['Product Title', 'Variant SKU', 'Variation', 'Primary Color', 'MRP', 'Your Price', 'Quantity', 'Product Description', 'Photo 1', 'Fit Type', 'HSN Code*', 'GST %*'])
    for i, v in enumerate(['Regular Fit', 'Slim Fit', 'Oversized'], 1):
        lists.cell(row=i, column=1, value=v)
    add_list(ws, 'J2:J500', 'lists!$A$1:$A$3')
    lists.sheet_state = 'hidden'
    return wb, 1


def fx_dresses():
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = 'Dresses'
    ws.append(['Product Name*', 'SKU Id*', 'Size*', 'Colour*', 'MRP*', 'Price*', 'Inventory*', 'Product Description*', 'Image 1*', 'Image 2', 'Image 3'])
    ws.append(['EXAMPLE dress', 'EX-1', 'M', 'Red', 999, 499, 10, 'example row', 'http://x', None, None])
    return wb, 1


def fx_coord():
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = 'Co-ord'
    ws.append(['Product Name*', 'Style Code*', 'SKU*', 'Variations*', 'Colour*', 'MRP', 'Supplier Price*', 'Qty*', 'Product Details*', 'Image*', 'Brand*', 'Country of Origin*'])
    return wb, 1


def fx_tops():
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = 'Tops'
    ws.append(['Name*', 'Parent SKU*', 'SKU*', 'Size*', 'Color*', 'MRP*', 'Selling Price*', 'Stock*', 'Description*', 'Front Image*', 'Image 2', 'Sleeve*', 'Neckline'])
    add_list(ws, 'L2:L500', '"Short Sleeves,Full Sleeves,Sleeveless"')
    return wb, 1


def fx_bottom():
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = 'Bottomwear'
    ws.append(['Title*', 'SKU Code*', 'Size*', 'Colour*', 'MRP*', 'Price*', 'Stock*', 'Description*', 'Photo 1*', 'Waist Type'])
    add_list(ws, 'C2:C500', '"S,M,L,XL,Free Size"')
    return wb, 1


FIXTURES = {'kurtis': fx_kurtis, 'suits': fx_suits, 'western_wear': fx_western, 'dresses': fx_dresses,
            'coord_sets': fx_coord, 'tops_shirts': fx_tops, 'bottomwear': fx_bottom}
FIXED = {'coord_sets': {'Brand*': 'No Brand', 'Country of Origin*': 'India'}}


def make_template(cat, tweak=None):
    wb, header = FIXTURES[cat]()
    data = xlsx(wb)
    info = G.inspect_template(data)
    assert info['header_row'] == header, (cat, info['header_row'])
    tpl = {'category': cat, 'sheet_name': info['sheet'], 'header_row': info['header_row'],
           'data_start_row': info['data_start_row'], 'columns': info['columns'], 'image_mode': 'signed_url'}
    for c in tpl['columns']:
        if c['name'] in FIXED.get(cat, {}):
            c['fixed_value'] = FIXED[cat][c['name']]
    if tweak:
        tweak(tpl)
    return data, tpl


def make_product(cat, n=1, **over):
    pid = '%08d-0000-0000-0000-000000000000' % n
    sku = 'XXX-2026-%04d' % n
    prod = {'id': pid, 'category': cat, 'title': 'Maroon printed top for women', 'description': 'A maroon top.',
            'sku': sku, 'hsn_code': '6106', 'gst_percent': 5, 'catalog_status': 'ready'}
    prod.update(over.pop('product', {}))
    p = {'product': prod, 'attrs': {'colour': 'Maroon', 'sleeve': 'Short Sleeves', 'fit': 'Regular Fit', 'fabric': 'Cotton'},
         'unconfirmed': set(),
         'variants': [{'size': s, 'sku': sku + '-' + s, 'stock': 5} for s in SIZES],
         'pricing': {'mrp': 999, 'selling_price': 499},
         'images': ['https://example.test/a.jpg', 'https://example.test/b.jpg', 'https://example.test/c.jpg']}
    p.update(over)
    return p


def run(cat, products, tweak=None):
    data, tpl = make_template(cat, tweak)
    rows, issues = G.build_rows(tpl, products)
    return data, tpl, rows, issues


def blocks(issues):
    return [i for i in issues if i['level'] == 'block']


class SevenCategories(unittest.TestCase):
    def test_every_category_generates_a_correct_file(self):
        for cat in G.CATEGORIES:
            with self.subTest(cat=cat):
                data, tpl, rows, issues = run(cat, [make_product(cat, 1), make_product(cat, 2, product={'sku': 'XXX-2026-0002'})])
                self.assertEqual(blocks(issues), [], blocks(issues))
                self.assertEqual(len(rows), 6)  # 2 products x 3 sizes
                out = G.write_xlsx(data, tpl, rows)
                back = G.read_back(out, tpl['header_row'], tpl['sheet_name'], tpl['data_start_row'])
                self.assertEqual(len(back), 6)
                # file still opens and keeps the template's own headings
                heads = list(back[0].keys())
                self.assertEqual(heads, [c['name'] for c in tpl['columns']])
                joined = ' '.join(str(v) for r in back for v in r.values() if v is not None)
                self.assertIn('Maroon', joined)
                # sizes appear exactly once per product
                size_col = next(c['name'] for c in tpl['columns'] if c['mapped_to'] == 'size')
                self.assertEqual(sorted(r[size_col] for r in back), sorted(SIZES * 2))
                # numbers are real numbers
                price_col = next(c['name'] for c in tpl['columns'] if c['mapped_to'] == 'price')
                self.assertTrue(all(r[price_col] == 499 for r in back))

    def test_category_templates_really_differ(self):
        layouts = {tuple(c['name'] for c in make_template(cat)[1]['columns']) for cat in G.CATEGORIES}
        self.assertEqual(len(layouts), 7)

    def test_each_category_detects_its_own_layout(self):
        info = G.inspect_template(xlsx(fx_suits()[0]))
        self.assertEqual(info['header_row'], 3)
        mand = {c['name']: c['required'] for c in info['columns']}
        self.assertTrue(mand['Title'] and mand['Size'] and not mand['MRP'])
        sz = next(c for c in info['columns'] if c['name'] == 'Size')
        self.assertEqual(sz['options'], ['S', 'M', 'L', 'XL'])
        info = G.inspect_template(xlsx(fx_western()[0]))
        self.assertEqual(info['sheet'], 'Western Wear')  # skipped the instruction sheet
        fit = next(c for c in info['columns'] if c['name'] == 'Fit Type')
        self.assertEqual(fit['options'], ['Regular Fit', 'Slim Fit', 'Oversized'])  # list read from a hidden sheet range


class Validation(unittest.TestCase):
    cat = 'tops_shirts'

    def one(self, product=None, tweak=None, **over):
        return run(self.cat, [product or make_product(self.cat, **over)], tweak)

    def test_draft_product_is_blocked(self):
        _, _, rows, issues = self.one(product=make_product(self.cat, product={'catalog_status': 'draft'}))
        self.assertEqual(rows, [])
        self.assertTrue(any('Ready' in i['text'] for i in blocks(issues)))

    def test_wrong_category_is_blocked(self):
        _, _, rows, issues = self.one(product=make_product('kurtis'))
        self.assertEqual(rows, [])
        self.assertTrue(any('different category' in i['text'] for i in blocks(issues)))

    def test_required_empty_is_blocked_and_named(self):
        p = make_product(self.cat); p['attrs'].pop('colour')
        _, _, rows, issues = self.one(product=p)
        self.assertEqual(rows, [])
        self.assertTrue(any('"Color*"' in i['text'] for i in blocks(issues)))

    def test_value_outside_dropdown_is_blocked_and_case_is_fixed(self):
        p = make_product(self.cat); p['attrs']['sleeve'] = 'Cap Sleeve'
        _, _, rows, issues = self.one(product=p)
        self.assertEqual(rows, [])
        self.assertTrue(any('not in the template list' in i['text'] for i in blocks(issues)))
        p = make_product(self.cat); p['attrs']['sleeve'] = 'short sleeves'
        _, _, rows, issues = self.one(product=p)
        self.assertEqual(blocks(issues), [])
        sleeve_idx = next(c['index'] for c in make_template(self.cat)[1]['columns'] if c['name'] == 'Sleeve*')
        self.assertEqual(rows[0]['cells'][sleeve_idx], 'Short Sleeves')

    def test_price_above_mrp_is_blocked(self):
        _, _, rows, issues = self.one(pricing={'mrp': 300, 'selling_price': 499})
        self.assertEqual(rows, [])
        self.assertTrue(any('higher than MRP' in i['text'] for i in blocks(issues)))

    def test_zero_or_missing_price_is_blocked(self):
        _, _, rows, issues = self.one(pricing={'mrp': 999, 'selling_price': 0})
        self.assertEqual(rows, [])
        self.assertTrue(blocks(issues))
        _, _, rows, issues = self.one(pricing={'mrp': 999})
        self.assertEqual(rows, [])  # price column is required and empty

    def test_bad_stock_is_blocked(self):
        p = make_product(self.cat); p['variants'][0]['stock'] = -2
        _, _, rows, issues = self.one(product=p)
        self.assertEqual(rows, [])
        p = make_product(self.cat); p['variants'][0]['stock'] = 2.5
        _, _, rows, issues = self.one(product=p)
        self.assertEqual(rows, [])
        p = make_product(self.cat); p['variants'][0]['stock'] = 'abc'
        _, _, rows, issues = self.one(product=p)
        self.assertEqual(rows, [])

    def test_zero_stock_is_only_a_warning(self):
        p = make_product(self.cat); p['variants'][0]['stock'] = 0
        _, _, rows, issues = self.one(product=p)
        self.assertEqual(len(rows), 3)
        self.assertTrue(any(i['level'] == 'warn' and 'stock 0' in i['text'] for i in issues))

    def test_duplicate_sku_is_blocked(self):
        a, b = make_product(self.cat, 1), make_product(self.cat, 2)
        for v in b['variants']:
            v['sku'] = v['sku'].replace('0002', '0001')
        _, _, rows, issues = run(self.cat, [a, b])
        self.assertEqual(len(rows), 3)  # first product kept, second left out
        self.assertTrue(any('used twice' in i['text'] for i in blocks(issues)))

    def test_missing_photo_is_blocked(self):
        _, _, rows, issues = self.one(images=[])
        self.assertEqual(rows, [])
        self.assertTrue(any('photo' in i['text'].lower() for i in blocks(issues)))

    def test_no_sizes_is_blocked(self):
        _, _, rows, issues = self.one(variants=[])
        self.assertEqual(rows, [])

    def test_unconfirmed_ai_value_is_never_used(self):
        p = make_product(self.cat); p['attrs'].pop('sleeve'); p['unconfirmed'] = {'sleeve'}
        _, _, rows, issues = self.one(product=p)
        self.assertEqual(rows, [])  # Sleeve* is required and the AI guess was not used
        self.assertTrue(any('left out' in i['text'] for i in issues))

    def test_unmapped_required_column_needs_a_fixed_value(self):
        data, tpl = make_template('coord_sets')
        next(c for c in tpl['columns'] if c['name'] == 'Brand*')['fixed_value'] = ''
        rows, issues = G.build_rows(tpl, [make_product('coord_sets')])
        self.assertEqual(rows, [])
        self.assertTrue(any('"Brand*" has no source' in i['text'] for i in blocks(issues)))
        # and with the value typed it works, and the value is exactly what was typed
        rows, issues = run('coord_sets', [make_product('coord_sets')])[2:]
        self.assertEqual(blocks(issues), [])

    def test_hsn_and_gst_are_optional_and_never_invented(self):
        p = make_product('western_wear', product={'hsn_code': '', 'gst_percent': None})
        _, _, rows, issues = run('western_wear', [p])
        self.assertGreaterEqual(len(rows), 1)  # not blocked
        self.assertEqual(blocks(issues), [])
        self.assertTrue(any('HSN' in i['text'] or 'GST' in i['text'] for i in issues))  # only a warning

    def test_fabric_comes_only_from_what_the_seller_entered(self):
        data, tpl = make_template('tops_shirts')
        col = next(c for c in tpl['columns'] if c['name'] == 'Color*')
        col['mapped_to'] = 'fabric'  # pretend the seller mapped fabric
        p = make_product('tops_shirts'); p['attrs'].pop('fabric')
        rows, issues = G.build_rows(tpl, [p])
        self.assertEqual(rows, [])  # nothing is made up to fill it

    def test_image_columns_follow_template(self):
        _, tpl, rows, _ = run('dresses', [make_product('dresses')])
        names = {c['name']: c['index'] for c in tpl['columns']}
        self.assertTrue(rows[0]['cells'][names['Image 1*']].endswith('a.jpg'))
        self.assertTrue(rows[0]['cells'][names['Image 3']].endswith('c.jpg'))

    def test_example_rows_are_cleared(self):
        data, tpl, rows, _ = run('dresses', [make_product('dresses')])
        back = G.read_back(G.write_xlsx(data, tpl, rows), 1, None, tpl['data_start_row'])
        self.assertFalse(any(r['Product Name*'] == 'EXAMPLE dress' for r in back))
        self.assertEqual(len(back), 3)

    def test_template_without_required_markers_warns(self):
        wb = openpyxl.Workbook(); ws = wb.active
        ws.append(['Title', 'Size', 'Price'])
        info = G.inspect_template(xlsx(wb))
        self.assertTrue(any('mandatory' in w for w in info['warnings']))


class BadFiles(unittest.TestCase):
    def test_not_xlsx(self):
        for bad in (b'', b'a,b,c\n1,2,3', b'\xd0\xcf\x11\xe0 old xls'):
            with self.assertRaises(G.GenError):
                G.inspect_template(bad)

    def test_zip_that_is_not_excel(self):
        import zipfile
        b = io.BytesIO()
        with zipfile.ZipFile(b, 'w') as z:
            z.writestr('a.txt', 'hi')
        with self.assertRaises(G.GenError):
            G.inspect_template(b.getvalue())

    def test_sheet_with_no_headings(self):
        wb = openpyxl.Workbook(); wb.active.append(['only one cell'])
        with self.assertRaises(G.GenError):
            G.inspect_template(xlsx(wb))


# ---- end to end with an in-memory stand-in for Supabase (clearly NOT the real database)
class FakeSupa:
    def __init__(self):
        self.tables, self.files, self.signed = {}, {}, []

    def _rows(self, table, query):
        rows = list(self.tables.get(table, []))
        for part in query.split('&'):
            if '=' not in part:
                continue
            k, v = part.split('=', 1)
            if k in ('select', 'order'):
                continue
            if v.startswith('eq.'):
                rows = [r for r in rows if str(r.get(k)) == v[3:]]
            elif v.startswith('in.('):
                allowed = v[4:-1].split(',')
                rows = [r for r in rows if str(r.get(k)) in allowed]
        return rows

    def select(self, table, query):
        return self._rows(table, query)

    def insert(self, table, row):
        row = dict(row); row.setdefault('id', 'exp-%d' % (len(self.tables.get(table, [])) + 1))
        self.tables.setdefault(table, []).append(row)
        return row

    def upsert(self, table, rows, on_conflict):
        keys = on_conflict.split(',')
        t = self.tables.setdefault(table, [])
        for r in rows:
            t[:] = [x for x in t if not all(x.get(k) == r.get(k) for k in keys)]
            t.append(dict(r))

    def download(self, bucket, path):
        return self.files[(bucket, path)]

    def upload(self, bucket, path, data, ct):
        self.files[(bucket, path)] = data

    def sign(self, bucket, path, seconds):
        self.signed.append((bucket, path, seconds))
        return 'https://signed.example.test/%s?exp=%d' % (path, seconds)


def seed(fs, cat):
    data, _ = make_template(cat)
    fs.files[('catalog-files', UID + '/templates/%s.xlsx' % cat)] = data
    info = G.inspect_and_save(fs, UID, cat, UID + '/templates/%s.xlsx' % cat, '%s.xlsx' % cat)
    row = fs.tables['catalog_templates'][0]
    for c in row['columns']:
        if c['name'] in FIXED.get(cat, {}):
            c['fixed_value'] = FIXED[cat][c['name']]
    pid = '00000001-0000-0000-0000-000000000000'
    fs.tables['products'] = [{'id': pid, 'category': cat, 'title': 'Maroon printed top', 'description': 'A top.',
                              'sku': 'XXX-2026-0001', 'hsn_code': '6106', 'gst_percent': 5, 'catalog_status': 'ready'}]
    fs.tables['product_attributes'] = [
        {'product_id': pid, 'key': 'colour', 'value': 'Maroon', 'source': 'user', 'confirmed': True},
        {'product_id': pid, 'key': 'sleeve', 'value': 'Short Sleeves', 'source': 'ai', 'confirmed': True},
        {'product_id': pid, 'key': 'fit', 'value': 'Regular Fit', 'source': 'user', 'confirmed': True}]
    fs.tables['product_variants'] = [{'product_id': pid, 'size': s, 'sku': 'XXX-2026-0001-' + s, 'stock': 4} for s in SIZES]
    fs.tables['product_pricing'] = [{'product_id': pid, 'mrp': 999, 'selling_price': 499}]
    fs.tables['product_images'] = [
        {'product_id': pid, 'kind': 'original', 'view': 'front', 'storage_path': UID + '/p/orig.jpg', 'proc_status': None},
        {'product_id': pid, 'kind': 'processed', 'view': 'front', 'storage_path': UID + '/p/front.jpg', 'proc_status': 'done'},
        {'product_id': pid, 'kind': 'processed', 'view': 'back', 'storage_path': UID + '/p/back.jpg', 'proc_status': 'done'}]
    return pid, info


class EndToEnd(unittest.TestCase):
    def test_generate_saves_file_and_history(self):
        for cat in G.CATEGORIES:
            with self.subTest(cat=cat):
                fs = FakeSupa()
                pid, info = seed(fs, cat)
                res = G.generate(fs, UID, cat, [pid], image_mode='signed_url')
                self.assertEqual(res['status'], 'ok', res['issues'])
                self.assertEqual(res['row_count'], 3)
                data = fs.files[('catalog-files', res['storage_path'])]
                self.assertTrue(res['storage_path'].startswith(UID + '/exports/'))
                tpl = fs.tables['catalog_templates'][0]
                back = G.read_back(data, tpl['header_row'], tpl['sheet_name'], tpl.get('data_start_row'))
                self.assertEqual(len(back), 3)
                hist = fs.tables['catalog_exports']
                self.assertEqual(len(hist), 1)
                self.assertEqual(hist[0]['status'], 'ok')
                # only processed photos were linked, never the original
                self.assertTrue(all('orig.jpg' not in s[1] for s in fs.signed))

    def test_blocked_run_keeps_history_but_no_file(self):
        fs = FakeSupa()
        pid, _ = seed(fs, 'tops_shirts')
        fs.tables['products'][0]['catalog_status'] = 'draft'
        res = G.generate(fs, UID, 'tops_shirts', [pid], image_mode='signed_url')
        self.assertEqual(res['status'], 'blocked')
        self.assertIsNone(res['storage_path'])
        self.assertEqual(fs.tables['catalog_exports'][0]['status'], 'blocked')
        self.assertFalse([k for k in fs.files if '/exports/' in k[1]])

    def test_partial_run_leaves_out_only_bad_products(self):
        fs = FakeSupa()
        pid, _ = seed(fs, 'tops_shirts')
        pid2 = '00000002-0000-0000-0000-000000000000'
        fs.tables['products'].append(dict(fs.tables['products'][0], id=pid2, sku='XXX-2026-0002', catalog_status='draft'))
        fs.tables['product_variants'] += [{'product_id': pid2, 'size': 'M', 'sku': 'XXX-2026-0002-M', 'stock': 1}]
        res = G.generate(fs, UID, 'tops_shirts', [pid, pid2], image_mode='signed_url')
        self.assertEqual(res['status'], 'partial')
        self.assertEqual((res['product_count'], res['row_count'], res['skipped']), (1, 3, 1))

    def test_no_template_uploaded(self):
        fs = FakeSupa()
        with self.assertRaises(G.GenError):
            G.generate(fs, UID, 'kurtis', ['00000001-0000-0000-0000-000000000000'])

    def test_other_users_file_is_refused(self):
        fs = FakeSupa()
        with self.assertRaises(G.GenError) as cm:
            G.inspect_and_save(fs, UID, 'kurtis', '22222222-2222-2222-2222-222222222222/templates/x.xlsx', 'x.xlsx')
        self.assertEqual(cm.exception.status, 403)

    def test_bad_ids_and_modes_rejected(self):
        fs = FakeSupa()
        pid, _ = seed(fs, 'tops_shirts')
        with self.assertRaises(G.GenError):
            G.generate(fs, UID, 'tops_shirts', ['1; drop table products'])
        with self.assertRaises(G.GenError):
            G.generate(fs, UID, 'tops_shirts', [pid], image_mode='whatever')
        with self.assertRaises(G.GenError):
            G.generate(fs, UID, 'nonsense', [pid])

    def test_filename_mode_does_not_make_links(self):
        fs = FakeSupa()
        pid, _ = seed(fs, 'tops_shirts')
        res = G.generate(fs, UID, 'tops_shirts', [pid], image_mode='filename')
        self.assertEqual(res['status'], 'ok')
        self.assertEqual(fs.signed, [])



# A synthetic copy of the LAYOUT of the real Meesho template (made by us, not Meesho's file):
# title row, a "* Compulsory Field" marker row, names with long descriptions, a link row, formulas in
# some data cells, extra sheets named Example / Validation / Instructions, dropdown lists on another sheet.
def fx_meesho_style():
    wb = openpyxl.Workbook(); ins = wb.active; ins.title = 'Instructions'
    ins.append(['Meesho Product Uploading']); ins.append(['Read this. One long line only.'])
    fill = wb.create_sheet('Women-Top---Fill this')
    ex = wb.create_sheet('Example Sheet'); val = wb.create_sheet('Validation Sheet')
    names = ['ERROR STATUS', 'Product Name', 'Variation', 'Meesho Price', 'Return Discount', 'MRP', 'Inventory',
             'Country of Origin', 'Importer Name', 'Color', 'Net Weight (gms)', 'Image 1 (Front)', 'Image 2',
             'Product ID / Style ID', 'SKU ID', 'Product Description', 'Brand']
    marks = ['Do not fill this column.', '* Compulsory Field', '* Compulsory Field', '* Compulsory Field', 'Optional Field',
             '* Compulsory Field', '* Compulsory Field', '* Compulsory Field', '* Compulsory Field', '* Compulsory Field',
             '* Compulsory Field', '* Compulsory Field', 'Optional Field', 'Optional Field', 'Optional Field',
             'Optional Field', 'Optional Field']
    for sh in (fill, ex):
        sh.append(['Women Top'] + [None] * 16)
        sh.append(list(marks))
        sh.append([n + '\n\nLong description of ' + n + ' that goes on and on.' for n in names])
        sh.append([None] * 17)
        sh['B4'] = 'Tutorial Link'
        sh['B4'].hyperlink = 'https://example.test/video'
        for r in range(5, 40):
            sh.cell(row=r, column=5, value='=IF(D%d="","",INT(D%d*0.3))' % (r, r))
            sh.cell(row=r, column=9, value='=IF(H%d="India","Not Required","")' % r)
    for i, v in enumerate(['S', 'M', 'L', 'XL', 'Free Size'], 3):
        val.cell(row=i, column=3, value=v)
    for i, v in enumerate(['India', 'China'], 3):
        val.cell(row=i, column=8, value=v)
    for i, v in enumerate(['Maroon', 'Black', 'White'], 3):
        val.cell(row=i, column=10, value=v)
    add_list(fill, 'C5:C39', "'Validation Sheet'!$C$3:$C$7")
    add_list(fill, 'H5:H39', "'Validation Sheet'!$H$3:$H$4")
    add_list(fill, 'J5:J39', "'Validation Sheet'!$J$3:$J$5")
    return wb, 3


class MeeshoStyleLayout(unittest.TestCase):
    def setUp(self):
        self.data = xlsx(fx_meesho_style()[0])
        self.info = G.inspect_template(self.data)

    def test_right_sheet_header_and_data_start(self):
        i = self.info
        self.assertEqual((i['sheet'], i['header_row'], i['data_start_row']), ('Women-Top---Fill this', 3, 5))
        self.assertEqual([c['name'] for c in i['columns']][:3], ['ERROR STATUS', 'Product Name', 'Variation'])

    def test_marks_formulas_and_lists(self):
        c = {x['name']: x for x in self.info['columns']}
        self.assertTrue(c['ERROR STATUS']['locked'] and not c['ERROR STATUS']['required'])
        self.assertTrue(c['Product Name']['required'] and not c['Brand']['required'])
        self.assertTrue(c['Return Discount']['auto'] and c['Importer Name']['auto'])
        self.assertEqual(c['Variation']['options'], ['S', 'M', 'L', 'XL', 'Free Size'])
        self.assertEqual(c['Color']['options'], ['Maroon', 'Black', 'White'])

    def test_automatic_matches_are_the_safe_ones(self):
        m = {x['name']: x['mapped_to'] for x in self.info['columns']}
        self.assertEqual(m['Product Name'], 'title')
        self.assertEqual(m['Variation'], 'size')
        self.assertEqual(m['Meesho Price'], 'price')
        self.assertEqual(m['Image 1 (Front)'], 'image_1')
        self.assertEqual(m['Product ID / Style ID'], 'sku')
        self.assertEqual(m['SKU ID'], 'variant_sku')
        self.assertIsNone(m['Net Weight (gms)'])  # we have no weight data
        self.assertIsNone(m['Country of Origin'])
        self.assertIsNone(m['Brand'])

    def make(self, fixed=True, mode='none'):
        i = self.info
        tpl = {'category': 'tops_shirts', 'sheet_name': i['sheet'], 'header_row': i['header_row'],
               'data_start_row': i['data_start_row'], 'columns': i['columns'], 'image_mode': mode}
        if fixed:
            for c in tpl['columns']:
                if c['name'] == 'Country of Origin':
                    c['fixed_value'] = 'India'
                if c['name'] == 'Net Weight (gms)':
                    c['fixed_value'] = '180'
        return tpl

    def test_missing_seller_facts_block_until_typed(self):
        rows, issues = G.build_rows(self.make(fixed=False), [make_product('tops_shirts')])
        self.assertEqual(rows, [])
        t = ' '.join(i['text'] for i in blocks(issues))
        self.assertIn('"Country of Origin"', t)
        self.assertIn('"Net Weight (gms)"', t)
        self.assertNotIn('"ERROR STATUS"', t)  # system column is never asked for
        self.assertNotIn('"Importer Name"', t)  # formula column is never asked for

    def test_file_keeps_formulas_sheets_and_lists(self):
        tpl = self.make()
        rows, issues = G.build_rows(tpl, [make_product('tops_shirts')])
        self.assertEqual(blocks(issues), [], blocks(issues))
        out = G.write_xlsx(self.data, tpl, rows)
        wb = openpyxl.load_workbook(io.BytesIO(out))
        self.assertEqual(wb.sheetnames, ['Instructions', 'Women-Top---Fill this', 'Example Sheet', 'Validation Sheet'])
        ws = wb['Women-Top---Fill this']
        self.assertEqual(ws['B5'].value, 'Maroon printed top for women')
        self.assertEqual(ws['C5'].value, 'S')
        self.assertEqual(ws['E5'].value, '=IF(D5="","",INT(D5*0.3))')  # Meesho formula survived
        self.assertEqual(ws['I5'].value, '=IF(H5="India","Not Required","")')
        self.assertEqual(ws['E8'].value, '=IF(D8="","",INT(D8*0.3))')  # and in the empty rows below
        self.assertIsNone(ws['A5'].value)  # system column untouched
        self.assertEqual(ws['H5'].value, 'India')
        self.assertEqual(len(ws.data_validations.dataValidation), 3)  # dropdowns kept
        self.assertEqual(ws['B4'].hyperlink.target, 'https://example.test/video')  # link row kept
        self.assertEqual(ws['A3'].value.splitlines()[0], 'ERROR STATUS')

    def test_photo_modes(self):
        rows, issues = G.build_rows(self.make(mode='none'), [make_product('tops_shirts')])
        self.assertEqual(blocks(issues), [])  # required photo column is left for the seller, not a block
        self.assertTrue(any('image uploader' in i['text'] for i in issues if i['level'] == 'warn'))
        img_idx = next(c['index'] for c in self.info['columns'] if c['mapped_to'] == 'image_1')
        self.assertNotIn(img_idx, rows[0]['cells'])
        rows, issues = G.build_rows(self.make(mode='signed_url'), [make_product('tops_shirts')])
        self.assertTrue(rows[0]['cells'][img_idx].endswith('a.jpg'))
        self.assertTrue(any('may be rejected' in i['text'] for i in issues))

    def test_price_equal_to_mrp_is_blocked(self):
        rows, issues = G.build_rows(self.make(), [make_product('tops_shirts', pricing={'mrp': 499, 'selling_price': 499})])
        self.assertEqual(rows, [])
        self.assertTrue(any('lower than MRP' in i['text'] for i in blocks(issues)))

    def test_size_not_in_meesho_list_is_blocked(self):
        p = make_product('tops_shirts')
        p['variants'][0]['size'] = '3XL'
        rows, issues = G.build_rows(self.make(), [p])
        self.assertEqual(rows, [])
        self.assertTrue(any('"3XL"' in i['text'] and 'Variation' in i['text'] for i in blocks(issues)))


REAL = [os.path.join(d, f) for d, _, fs in os.walk('/mnt/user-data/attachments') for f in fs if 'MeeshoTemplate' in f] \
    if os.path.isdir('/mnt/user-data/attachments') else []


@unittest.skipUnless(REAL, 'the real Meesho template is not on this machine')
class RealMeeshoTemplate(unittest.TestCase):
    """Runs only where a real Meesho template file is present. It is NOT copied into the repo."""

    def test_real_file(self):
        with open(REAL[0], 'rb') as fh:
            data = fh.read()
        info = G.inspect_template(data)
        self.assertIn('fill', info['sheet'].lower())
        self.assertEqual((info['header_row'], info['data_start_row']), (3, 5))
        names = [c['name'] for c in info['columns']]
        for n in ('Product Name', 'Variation', 'Meesho Price', 'MRP', 'Inventory', 'Color', 'SKU ID'):
            self.assertIn(n, names)
        c = {x['name']: x for x in info['columns']}
        self.assertTrue(c['ERROR STATUS']['locked'] and c['Product Name']['required'] and not c['Brand']['required'])
        self.assertTrue(c['Importer Name']['auto'])
        self.assertGreater(len(c['Color']['options']), 10)
        self.assertEqual(c['Product Name']['mapped_to'], 'title')
        self.assertEqual(c['Image 1 (Front)']['mapped_to'], 'image_1')
        tpl = {'category': 'tops_shirts', 'sheet_name': info['sheet'], 'header_row': info['header_row'],
               'data_start_row': info['data_start_row'], 'columns': info['columns'], 'image_mode': 'none'}
        for x in tpl['columns']:
            fixed = {'Country of Origin': 'India', 'Net Weight (gms)': '180', 'Manufacturer Name': 'Test Maker',
                     'Manufacturer Address': 'Test address', 'Manufacturer Pincode': '110001', 'Packer Name': 'Test Maker',
                     'Packer Address': 'Test address', 'Packer Pincode': '110001', 'Generic Name': c['Generic Name']['options'][0],
                     'Net Quantity (N)': c['Net Quantity (N)']['options'][0], 'Type': c['Type']['options'][0]}
            if x['name'] in fixed:
                x['fixed_value'] = fixed[x['name']]
        p = make_product('tops_shirts')
        p['variants'] = [{'size': c['Variation']['options'][0], 'sku': 'XXX-2026-0001-A', 'stock': 5}]
        p['attrs']['fabric'] = c['Fabric']['options'][0]
        p['attrs']['pattern'] = 'Printed'
        rows, issues = G.build_rows(tpl, [p])
        self.assertEqual(blocks(issues), [], blocks(issues))
        out = G.write_xlsx(data, tpl, rows)
        wb = openpyxl.load_workbook(io.BytesIO(out))
        before = openpyxl.load_workbook(io.BytesIO(data))
        self.assertEqual(wb.sheetnames, before.sheetnames)
        ws, ws0 = wb[info['sheet']], before[info['sheet']]
        self.assertEqual(len(ws.data_validations.dataValidation), len(ws0.data_validations.dataValidation))
        self.assertEqual(ws['G5'].value, ws0['G5'].value)  # Meesho's formula untouched
        self.assertEqual(ws['D5'].value, 'Maroon printed top for women')
        self.assertEqual(ws['U5'].value, 'Maroon')


if __name__ == '__main__':
    unittest.main()
