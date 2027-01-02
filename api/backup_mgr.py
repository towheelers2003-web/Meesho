"""Backup: one zip with a CSV per table, read as the signed-in user (so only their own rows).

Free Supabase plans have no restorable backups, so the seller keeps their own copy. Photos are NOT inside the zip (they are large); the
product_images CSV lists where each photo is stored. The zip is for keeping and for reading in Excel; the app has no "restore" button.
"""
import csv
import datetime
import io
import json
import zipfile

TABLES = ['products', 'product_attributes', 'product_pricing', 'product_variants', 'product_images', 'product_events', 'seller_settings',
          'catalog_status', 'catalog_status_history', 'upload_batches', 'upload_items', 'upload_events', 'stock_movements',
          'orders', 'order_events', 'order_imports', 'returns', 'return_events', 'settlements', 'settlement_imports',
          'expenses', 'finance_audit', 'sku_counters', 'order_import_settings', 'settlement_import_settings', 'meesho_links']


def _cell(v):
    return json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else ('' if v is None else v)


def export(supa, today=None):
    today = today or datetime.date.today()
    buf = io.BytesIO()
    manifest = {'made_on': today.isoformat(), 'tables': {}, 'problems': [],
                'note': 'Photos are not included. product_images.csv lists their storage paths.'}
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as z:
        for t in TABLES:
            try:
                rows = supa.select(t, 'select=*')
            except Exception as e:      # one unreadable table must not stop the rest; it is listed in the manifest
                manifest['problems'].append({'table': t, 'error': str(e)[:150]})
                continue
            cols = []
            for r in rows:
                for k in r:
                    if k not in cols:
                        cols.append(k)
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(cols)
            for r in rows:
                w.writerow([_cell(r.get(c)) for c in cols])
            z.writestr(t + '.csv', '\ufeff' + out.getvalue())     # BOM so Excel shows non-English text correctly
            manifest['tables'][t] = len(rows)
        z.writestr('MANIFEST.json', json.dumps(manifest, indent=2))
    return buf.getvalue(), manifest
