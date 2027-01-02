"""Phase 4: fills the seller's OWN official Meesho template with verified product data.

Nothing here knows Meesho's column names in advance. The template the seller downloaded
from the Supplier Panel is read, its columns are matched to our fields (the seller can
change every match), and anything we cannot fill is reported, never guessed.
"""
import datetime
import io
import re

import openpyxl
from openpyxl.utils import get_column_letter, range_boundaries

BUCKET_FILES = 'catalog-files'
BUCKET_PHOTOS = 'product-photos'
UUID = re.compile(r'^[0-9a-fA-F-]{36}$')
CATEGORIES = {
    'kurtis': 'Kurtis', 'suits': 'Suits', 'western_wear': 'Western Wear', 'dresses': 'Dresses',
    'coord_sets': 'Co-ord Sets', 'tops_shirts': 'Tops & Shirts', 'bottomwear': 'Leggings & Bottomwear',
}
MAX_IMAGE_COLS = 8
SIGN_SECONDS = 7 * 24 * 3600


class GenError(Exception):
    def __init__(self, msg, status=400):
        super().__init__(msg)
        self.status = status


def norm(s):
    s = str(s or '').lower().replace('*', ' ')
    return re.sub(r'\s+', ' ', re.sub(r'[^a-z0-9]+', ' ', s)).strip()


def _txt(v):
    return '' if v is None else str(v).strip()


def _first_line(v):
    """Meesho cells look like 'Product Name', blank line, then a long description. The name is the first line."""
    for line in str(v or '').splitlines():
        if line.strip():
            return line.strip()
    return ''


def _rest(v):
    lines = [l.strip() for l in str(v or '').splitlines() if l.strip()]
    return ' '.join(lines[1:])[:400]


def _is_formula(v):
    return isinstance(v, str) and v.startswith('=')


SKIP_SHEET_WORDS = ('example', 'sample', 'validation', 'instruction', 'reason', 'readme', 'guide', 'help')
MARKER_PREFIXES = ('compulsory', 'optional', 'recommended', 'mandatory', 'required', 'do not fill', 'field names',
                   'fields description', 'for system use')


# ------------------------------------------------------------------ our fields
# id -> (label shown in the app, header texts that match it exactly after norm())
FIELDS = {
    'title': ('Title', ['product name', 'title', 'product title', 'name', 'catalog name']),
    'description': ('Description', ['product description', 'description', 'product details']),
    'sku': ('Product SKU (style id)', ['style id', 'style code', 'style sku', 'parent sku', 'product sku', 'catalog sku', 'product id', 'product id style id']),
    'variant_sku': ('Variant SKU (per size)', ['sku', 'sku id', 'sku code', 'seller sku', 'variant sku', 'supplier sku']),
    'size': ('Size', ['size', 'size name', 'variation', 'variations']),
    'price': ('Selling price', ['price', 'selling price', 'sale price', 'your price', 'meesho price', 'supplier price']),
    'mrp': ('MRP', ['mrp', 'mrp price', 'maximum retail price', 'mrp in inr']),
    'stock': ('Stock', ['stock', 'inventory', 'quantity', 'qty', 'available stock', 'supplier stock', 'inventory quantity']),
    'hsn': ('HSN code', ['hsn', 'hsn code']),
    'gst': ('GST percent', ['gst', 'gst rate', 'gst percent', 'tax rate', 'igst']),
    'category_name': ('Category name', ['category', 'product category', 'catalog category']),
    'colour': ('Colour', ['color', 'colour', 'primary color', 'main color', 'product color']),
    'fabric': ('Fabric (only if you entered it)', ['fabric', 'material', 'fabric type']),
    'pattern': ('Pattern', ['pattern', 'print', 'print or pattern type']),
    'sleeve': ('Sleeve type', ['sleeve', 'sleeve type', 'sleeve length']),
    'neck': ('Neckline', ['neck', 'neck type', 'neckline']),
    'fit': ('Fit', ['fit', 'fit type']),
    'occasion': ('Occasion', ['occasion']),
    'length': ('Length', ['length', 'length type', 'kurta length', 'kurti length']),
    'style': ('Style', ['style']),
    'closure': ('Closure', ['closure', 'closure type']),
    'waist': ('Waist type', ['waist', 'waist type']),
    'care': ('Care instructions', ['care instructions', 'wash care', 'care']),
    'subcategory': ('Subcategory', ['sub category', 'subcategory']),
    'product_type': ('Product type', ['product type']),
    'top_fabric': ('Top fabric', ['top fabric']),
    'bottom_fabric': ('Bottom fabric', ['bottom fabric']),
    'dupatta_fabric': ('Dupatta fabric', ['dupatta fabric']),
    'pieces': ('Pieces', ['pieces', 'pack of', 'set contents']),
    'top_type': ('Top type', ['top type']),
    'bottom_type': ('Bottom type', ['bottom type']),
}
for _n in range(1, MAX_IMAGE_COLS + 1):
    FIELDS['image_%d' % _n] = ('Photo link %d' % _n, [])

ATTR_FIELDS = ['colour', 'pattern', 'sleeve', 'neck', 'fit', 'occasion', 'length', 'style', 'closure',
               'waist', 'care', 'subcategory', 'product_type', 'top_fabric', 'bottom_fabric',
               'dupatta_fabric', 'pieces', 'top_type', 'bottom_type']
NUMERIC = {'price', 'mrp', 'stock', 'gst'}
IMAGE_RE = re.compile(r'^(?:front |main |primary )?(?:image|photo|picture)(?: url| link)?(?: ?(\d))?(?: front| back| main)?$')
LOOKUP = {}
for _id, (_label, _syn) in FIELDS.items():
    for _s in _syn:
        LOOKUP.setdefault(_s, _id)


def field_list():
    return [{'id': k, 'label': v[0]} for k, v in FIELDS.items()]


def auto_map(name):
    """Best guess for one header. Returns a field id or None (never a loose guess)."""
    n = norm(name)
    if n in LOOKUP:
        return LOOKUP[n]
    m = IMAGE_RE.match(n)
    if m:
        k = int(m.group(1)) if m.group(1) else 1
        if 1 <= k <= MAX_IMAGE_COLS:
            return 'image_%d' % k
    return None


# ---------------------------------------------------------------- read template
def _open(data):
    if not data or data[:2] != b'PK':
        raise GenError('This is not an .xlsx file. If Meesho gave you an .xls or .csv file, open it in Excel or '
                       'Google Sheets and use Save As .xlsx first.')
    try:
        return openpyxl.load_workbook(io.BytesIO(data))
    except Exception:
        raise GenError('The Excel file could not be opened. Download the template again and try once more.')


MARKERS = {'mandatory', 'optional', 'required', 'recommended', 'yes', 'no'}


def _is_marker(text):
    n = norm(text)
    return n in MARKERS or n.startswith(MARKER_PREFIXES)


def _header_row(ws):
    best, best_n = None, 0
    for r in range(1, min(ws.max_row, 30) + 1):
        # distinct text cells only; "Mandatory" / "Optional" marker rows are not headings
        vals = set()
        for c in ws[r]:
            if isinstance(c.value, str) and c.value.strip() and not _is_formula(c.value):
                first = _first_line(c.value)
                if first and len(first) <= 80 and not _is_marker(first):
                    vals.add(norm(first))
        n = len(vals - {''})
        if n > best_n:
            best, best_n = r, n
    return (best, best_n) if best_n >= 3 else (None, 0)


def _range_values(wb, ref, home):
    ref = ref.lstrip('=').strip()
    sheet = home
    if '!' in ref:
        sn, ref = ref.rsplit('!', 1)
        sn = sn.strip("'")
        if sn not in wb.sheetnames:
            return []
        sheet = wb[sn]
    try:
        c1, r1, c2, r2 = range_boundaries(ref.replace('$', ''))
    except Exception:
        return []
    out = []
    for row in sheet.iter_rows(min_row=r1, max_row=min(r2, r1 + 1200), min_col=c1, max_col=c2):
        for c in row:
            if _txt(c.value):
                out.append(_txt(c.value))
    return out


def _dropdowns(wb, ws, header_row):
    by_col = {}
    for dv in ws.data_validations.dataValidation:
        if dv.type != 'list' or not dv.formula1:
            continue
        f = dv.formula1
        if f.startswith('"'):
            vals = [x.strip() for x in f.strip('"').split(',') if x.strip()]
        else:
            vals = _range_values(wb, f, ws)
        if not vals:
            continue
        for rng in dv.sqref.ranges:
            if rng.max_row <= header_row:
                continue
            for col in range(rng.min_col, rng.max_col + 1):
                have = by_col.setdefault(col, [])
                for v in vals:
                    if v not in have:
                        have.append(v)
    return by_col


def _sheet_score(ws):
    n = ws.title.lower()
    bonus = 1000 if 'fill' in n else 0
    penalty = 5000 if any(w in n for w in SKIP_SHEET_WORDS) else 0
    return bonus - penalty


def _info_row(ws, r):
    """Rows such as 'Tutorial Link' sit between the headings and the first data row."""
    for c in ws[r]:
        if c.hyperlink is not None:
            return True
        if isinstance(c.value, str) and c.value.strip().lower().startswith(('tutorial', 'watch explainer')):
            return True
    return False


def inspect_template(data, sheet=None):
    wb = _open(data)
    names = [s.title for s in wb.worksheets if s.sheet_state == 'visible']
    if sheet and sheet not in names:
        raise GenError('Sheet "%s" is not in this file.' % sheet)
    pick, pick_row, pick_key = None, None, None
    for s in wb.worksheets:
        if s.sheet_state != 'visible' or (sheet and s.title != sheet):
            continue
        r, n = _header_row(s)
        if not r:
            continue
        key = (_sheet_score(s) if not sheet else 0, n)
        if pick_key is None or key > pick_key:
            pick, pick_row, pick_key = s, r, key
    if not pick:
        raise GenError('No column headings were found. Is this the Meesho catalog template?')
    ws, header = pick, pick_row
    drop = _dropdowns(wb, ws, header)
    data_start = header + 1
    while data_start <= ws.max_row and _info_row(ws, data_start):
        data_start += 1
    cols, warnings = [], []
    any_marker = False
    for c in ws[header]:
        name = _first_line(c.value)
        if not name or _is_formula(name):
            continue
        req, locked = None, False
        if '*' in name:
            req = True
        for r in range(1, header):
            t = _txt(ws.cell(row=r, column=c.column).value).lower()
            if 'do not fill' in t or 'for system use' in t:
                locked = True
            elif 'optional' in t or 'recommended' in t:
                req = False
            elif 'mandatory' in t or 'required' in t or 'compulsory' in t:
                req = True
        if norm(name) in ('error status', 'error message'):
            locked = True
        if req is not None:
            any_marker = True
        sample = ws.cell(row=data_start, column=c.column).value
        cols.append({'index': c.column, 'name': name,
                     'required': bool(req) and not locked, 'required_detected': req is not None,
                     'locked': locked, 'auto': _is_formula(sample), 'hint': _rest(c.value),
                     'options': drop.get(c.column, [])[:1000],
                     'mapped_to': None if locked or _is_formula(sample) else auto_map(name), 'fixed_value': ''})
    if len([c for c in cols if not c['locked']]) < 2:
        raise GenError('No usable column headings were found. Is this the Meesho catalog template?')
    if not any_marker:
        warnings.append('Could not tell which columns are mandatory in this template. Tick the mandatory ones yourself.')
    sample_rows = 0
    for r in range(data_start, min(ws.max_row, data_start + 20) + 1):
        if any(_txt(c.value) and not _is_formula(c.value) for c in ws[r]):
            sample_rows += 1
    if sample_rows:
        warnings.append('The template has %d example row(s) under the headings. They are removed in the file we make.' % sample_rows)
    autos = [c['name'] for c in cols if c['auto']]
    if autos:
        warnings.append('These columns are filled by formulas in Meesho\'s template and are left alone: ' + ', '.join(autos) + '.')
    if not any(c['mapped_to'] for c in cols):
        warnings.append('No column could be matched automatically. Choose what each column should contain.')
    cap = 0
    for r in range(data_start, ws.max_row + 1):
        if any(c.value is not None for c in ws[r]) or any(
                rng.min_row <= r <= rng.max_row for dv in ws.data_validations.dataValidation for rng in dv.sqref.ranges):
            cap = r - data_start + 1
    return {'sheet': ws.title, 'sheets': names, 'header_row': header, 'data_start_row': data_start,
            'capacity': cap, 'columns': cols, 'warnings': warnings}


# ------------------------------------------------------------- product -> values
def _attr(p, key):
    return _txt(p['attrs'].get(key))


def value_for(field, p, v):
    """The value for one field of one variant row. Empty string means 'we do not have it'."""
    prod, pr = p['product'], p['pricing']
    if field == 'title':
        return _txt(prod.get('title'))
    if field == 'description':
        return _txt(prod.get('description'))
    if field == 'sku':
        return _txt(prod.get('sku'))
    if field == 'variant_sku':
        return _txt(v.get('sku'))
    if field == 'size':
        return _txt(v.get('size'))
    if field == 'price':
        return pr.get('selling_price')
    if field == 'mrp':
        return pr.get('mrp')
    if field == 'stock':
        return v.get('stock')
    if field == 'hsn':
        return _txt(prod.get('hsn_code'))
    if field == 'gst':
        return prod.get('gst_percent')
    if field == 'category_name':
        return CATEGORIES.get(prod.get('category'), '')
    if field == 'fabric':
        for k in ('fabric', 'top_fabric'):
            if _attr(p, k):
                return _attr(p, k)
        return ''
    if field.startswith('image_'):
        i = int(field.split('_')[1]) - 1
        return p['images'][i] if i < len(p['images']) else ''
    if field in ATTR_FIELDS:
        return _attr(p, field)
    return ''


def _num(x):
    try:
        if x is None or x == '':
            return None
        return float(x)
    except (TypeError, ValueError):
        return None


def _is_blank(x):
    return x is None or (isinstance(x, str) and not x.strip())


def build_rows(template, products):
    """Returns (rows, issues). rows: [{'product_id','sku','cells':{col_index: value}}].
    Products with a blocking problem are left out of rows (and listed in issues)."""
    cols = template['columns']
    issues, rows = [], []
    cat = template['category']

    def issue(level, prod, text, column=None):
        issues.append({'level': level, 'product_id': prod.get('id') if prod else None,
                       'sku': prod.get('sku') if prod else None, 'column': column, 'text': text})

    # Template-level checks first (reported once, not per row).
    tmpl_block = False
    mapped = {c['mapped_to'] for c in cols if c.get('mapped_to')}
    img_mode = template.get('image_mode', 'none')
    for c in cols:
        if c.get('locked') or c.get('auto'):
            continue
        if c.get('required') and not c.get('mapped_to') and _is_blank(c.get('fixed_value')):
            issue('block', None, 'Required column "%s" has no source. Match it to one of our fields, or type a fixed value.' % c['name'], c['name'])
            tmpl_block = True
    if not any(m.startswith('image_') for m in mapped):
        issue('warn', None, 'No photo-link column is matched, so photos are not included in the file.')
    elif img_mode == 'none':
        issue('warn', None, 'Photo columns are left empty. Meesho asks for links made by its own image uploader '
                            '(Google Drive links are refused). Upload your edited photos there and paste the links.')
    elif img_mode == 'signed_url':
        issue('warn', None, 'Photo columns hold temporary links to your private photos. Meesho says it wants links made '
                            'by its own image uploader, so these may be rejected at quality check.')
    if 'variant_sku' not in mapped and 'sku' not in mapped:
        issue('warn', None, 'No SKU column is matched, so SKUs are not included in the file.')
    if tmpl_block:
        return [], issues

    seen = {}
    for p in products:
        prod = p['product']
        before = len(issues)
        if prod.get('category') != cat:
            issue('block', prod, 'This product is in a different category than this template.')
        if prod.get('catalog_status') != 'ready':
            issue('block', prod, 'Not marked Ready in the catalog screen yet.')
        if not p['variants']:
            issue('block', prod, 'No sizes saved for this product.')
        if p.get('unconfirmed'):
            issue('warn', prod, 'AI suggestion(s) not confirmed were left out: ' + ', '.join(sorted(p['unconfirmed'])))
        has_img_col = any(m.startswith('image_') for m in mapped) and img_mode != 'none'
        if has_img_col and not p['images']:
            issue('block', prod, 'No edited photo found. Process the photos first.')
        if len(issues) > before and any(i['level'] == 'block' for i in issues[before:]):
            continue

        prod_rows, prod_ok = [], True
        for v in p['variants']:
            cells = {}
            for c in cols:
                if c.get('locked') or c.get('auto'):
                    continue
                f = c.get('mapped_to')
                val = value_for(f, p, v) if f else ''
                if f and f.startswith('image_') and img_mode == 'none':
                    continue
                if _is_blank(val) and not _is_blank(c.get('fixed_value')):
                    val = c['fixed_value'].strip()
                if f in NUMERIC and not _is_blank(val):
                    n = _num(val)
                    if n is None:
                        issue('block', prod, 'Size %s: "%s" is not a number.' % (v.get('size'), c['name']), c['name'])
                        prod_ok = False
                        continue
                    val = int(n) if n == int(n) else n
                if c.get('options') and not _is_blank(val):
                    match = next((o for o in c['options'] if norm(o) == norm(val)), None)
                    if match is None:
                        issue('block', prod, 'Size %s: "%s" is not in the template list for "%s". Allowed: %s%s' % (
                            v.get('size'), val, c['name'], ', '.join(c['options'][:8]),
                            ' ...' if len(c['options']) > 8 else ''), c['name'])
                        prod_ok = False
                        continue
                    val = match
                if c.get('required') and _is_blank(val) and c.get('mapped_to') in ('hsn', 'gst'):
                    issue('warn', prod, 'Size %s: the template marks "%s" as required, but you left it empty (optional in this app). Meesho may ask for it.' % (v.get('size'), c['name']), c['name'])
                elif c.get('required') and _is_blank(val):
                    issue('block', prod, 'Size %s: required column "%s" is empty.' % (v.get('size'), c['name']), c['name'])
                    prod_ok = False
                cells[c['index']] = val
            # number sanity checks
            by = {c['mapped_to']: cells.get(c['index']) for c in cols if c.get('mapped_to') and c['mapped_to'] in NUMERIC}
            if 'price' in by and not _is_blank(by['price']) and _num(by['price']) <= 0:
                issue('block', prod, 'Size %s: price must be more than 0.' % v.get('size'), None)
                prod_ok = False
            if 'mrp' in by and 'price' in by and not _is_blank(by['mrp']) and not _is_blank(by['price']) \
                    and _num(by['price']) > _num(by['mrp']):
                issue('block', prod, 'Size %s: selling price is higher than MRP.' % v.get('size'), None)
                prod_ok = False
            elif 'mrp' in by and 'price' in by and not _is_blank(by['mrp']) and not _is_blank(by['price']) \
                    and _num(by['price']) == _num(by['mrp']):
                issue('block', prod, 'Size %s: Meesho asks for a price lower than MRP; yours is equal.' % v.get('size'), None)
                prod_ok = False
            if 'stock' in by and not _is_blank(by['stock']) and (_num(by['stock']) < 0 or _num(by['stock']) != int(_num(by['stock']))):
                issue('block', prod, 'Size %s: stock must be a whole number, 0 or more.' % v.get('size'), None)
                prod_ok = False
            if 'gst' in by and not _is_blank(by['gst']) and not (0 <= _num(by['gst']) <= 100):
                issue('block', prod, 'Size %s: GST must be between 0 and 100.' % v.get('size'), None)
                prod_ok = False
            if 'stock' in by and not _is_blank(by['stock']) and _num(by['stock']) == 0:
                issue('warn', prod, 'Size %s has stock 0.' % v.get('size'))
            vs = norm(v.get('sku'))
            key = vs if vs else None
            if key:
                if key in seen:
                    issue('block', prod, 'SKU %s is used twice in this file.' % v.get('sku'), None)
                    prod_ok = False
                seen[key] = True
            prod_rows.append({'product_id': prod.get('id'), 'sku': v.get('sku'), 'cells': cells})
        if prod_ok:
            rows.extend(prod_rows)
    return rows, issues


# -------------------------------------------------------------------- write file
def write_xlsx(template_bytes, template, rows, clear_examples=True):
    wb = _open(template_bytes)
    ws = wb[template['sheet_name']] if template.get('sheet_name') in wb.sheetnames else wb.worksheets[0]
    header = int(template['header_row'])
    start = int(template.get('data_start_row') or header + 1)
    last = max(c['index'] for c in template['columns'])
    if clear_examples:
        for r in range(start, ws.max_row + 1):
            for col in range(1, last + 1):
                cell = ws.cell(row=r, column=col)
                if not _is_formula(cell.value):  # Meesho's own formulas stay
                    cell.value = None
    r = start
    for row in rows:
        for idx, val in row['cells'].items():
            cell = ws.cell(row=r, column=int(idx))
            if _is_blank(val):
                if not _is_formula(cell.value):
                    cell.value = None
            else:
                cell.value = val
        r += 1
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def read_back(xlsx_bytes, header_row, sheet_name=None, data_start=None):
    """Reads a generated file again (used by the tests and the 'check file' step)."""
    wb = openpyxl.load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb[sheet_name] if sheet_name in wb.sheetnames else wb.worksheets[0]
    heads = {c.column: _first_line(c.value) for c in ws[header_row] if _first_line(c.value)}
    out = []
    for r in range(data_start or header_row + 1, ws.max_row + 1):
        row = {h: ws.cell(row=r, column=ci).value for ci, h in heads.items()}
        if any(not _is_blank(x) and not _is_formula(x) for x in row.values()):
            out.append(row)
    return out


# ------------------------------------------------------------ database + files
def _ids(values):
    for x in values:
        if not UUID.match(str(x)):
            raise GenError('Bad id: %s' % x)
    return ','.join(values)


def inspect_and_save(supa, user_id, category, storage_path, original_name, sheet=None):
    if category not in CATEGORIES:
        raise GenError('Unknown category.')
    if not storage_path.startswith(user_id + '/'):
        raise GenError('That file is not yours.', 403)
    data = supa.download(BUCKET_FILES, storage_path)
    info = inspect_template(data, sheet)
    row = {'user_id': user_id, 'category': category, 'original_name': original_name, 'storage_path': storage_path,
           'sheet_name': info['sheet'], 'header_row': info['header_row'], 'data_start_row': info['data_start_row'],
           'columns': info['columns'],
           'warnings': info['warnings'], 'updated_at': datetime.datetime.now(datetime.timezone.utc).isoformat()}
    supa.upsert('catalog_templates', [row], 'user_id,category')
    info['fields'] = field_list()
    return info


def load_products(supa, product_ids):
    ids = _ids(product_ids)
    prods = {r['id']: r for r in supa.select('products', 'id=in.(%s)&select=*' % ids)}
    attrs = supa.select('product_attributes', 'product_id=in.(%s)&select=product_id,key,value,source,confirmed' % ids)
    vars_ = supa.select('product_variants', 'product_id=in.(%s)&select=product_id,size,sku,stock&order=created_at' % ids)
    price = {r['product_id']: r for r in supa.select('product_pricing', 'product_id=in.(%s)&select=*' % ids)}
    imgs = supa.select('product_images', 'product_id=in.(%s)&select=product_id,kind,view,storage_path,proc_status,created_at&order=created_at' % ids)
    order = {'front': 0, 'back': 1, 'detail': 2, 'other': 3}
    out = []
    for pid in product_ids:
        if pid not in prods:
            continue
        a, unconf = {}, set()
        for r in attrs:
            if r['product_id'] != pid or _is_blank(r.get('value')):
                continue
            if r.get('source') == 'ai' and not r.get('confirmed'):
                unconf.add(r['key'])
            else:
                a[r['key']] = r['value']
        mine = [r for r in imgs if r['product_id'] == pid]
        done = [r for r in mine if r['kind'] == 'processed' and r.get('proc_status') in (None, 'done')]
        pool = sorted(done, key=lambda r: order.get(r.get('view'), 9))[:MAX_IMAGE_COLS]
        out.append({'product': prods[pid], 'attrs': a, 'unconfirmed': unconf,
                    'variants': [r for r in vars_ if r['product_id'] == pid],
                    'pricing': price.get(pid, {}), 'image_paths': [r['storage_path'] for r in pool], 'images': []})
    return out


def attach_images(supa, products, image_mode):
    for p in products:
        if image_mode == 'none':
            p['images'] = []
        elif image_mode == 'filename':
            p['images'] = [x.rsplit('/', 1)[-1] for x in p['image_paths']]
        else:
            p['images'] = [supa.sign(BUCKET_PHOTOS, x, SIGN_SECONDS) for x in p['image_paths']]


def generate(supa, user_id, category, product_ids, image_mode='none'):
    if category not in CATEGORIES:
        raise GenError('Unknown category.')
    if not product_ids:
        raise GenError('Choose at least one product.')
    if image_mode not in ('none', 'signed_url', 'filename'):
        raise GenError('Unknown photo mode.')
    rows_t = supa.select('catalog_templates', 'category=eq.%s&select=*' % category)
    if not rows_t:
        raise GenError('Upload the official Meesho template for %s first.' % CATEGORIES[category])
    tpl = rows_t[0]
    tbytes = supa.download(BUCKET_FILES, tpl['storage_path'])
    products = load_products(supa, product_ids)
    if not products:
        raise GenError('Products not found.')
    attach_images(supa, products, image_mode)
    tpl['category'] = category
    tpl['image_mode'] = image_mode
    rows, issues = build_rows(tpl, products)
    ok_products = {r['product_id'] for r in rows}
    status = 'ok' if rows and len(ok_products) == len(products) and not any(i['level'] == 'block' for i in issues) \
        else ('partial' if rows else 'blocked')
    file_name, path = None, None
    if rows:
        data = write_xlsx(tbytes, tpl, rows)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d-%H%M%S')
        file_name = '%s-catalog-%s.xlsx' % (category, stamp)
        path = '%s/exports/%s' % (user_id, file_name)
        supa.upload(BUCKET_FILES, path, data,
                    'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    rec = supa.insert('catalog_exports', {
        'user_id': user_id, 'category': category, 'file_name': file_name, 'storage_path': path, 'status': status,
        'product_count': len(ok_products), 'row_count': len(rows), 'issues': issues[:200]})
    return {'export_id': rec.get('id') if isinstance(rec, dict) else None, 'status': status, 'file_name': file_name,
            'storage_path': path, 'product_count': len(ok_products), 'row_count': len(rows), 'issues': issues[:200],
            'skipped': len(products) - len(ok_products), 'ok_product_ids': sorted(ok_products)}
