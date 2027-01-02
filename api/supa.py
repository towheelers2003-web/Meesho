"""Tiny Supabase REST client (standard library only).

It acts AS THE SIGNED-IN USER: every call carries the user's own login token,
so the database's row-level security still applies. No service key is needed.
"""
import json
import re
import urllib.error
import urllib.parse
import urllib.request


class SupaError(Exception):
    pass


class Supa:
    def __init__(self, url, anon_key, token):
        self.url = url.rstrip('/')
        self.anon = anon_key
        self.token = token

    def _call(self, method, path, body=None, headers=None, timeout=60):
        h = {'apikey': self.anon, 'Authorization': 'Bearer ' + self.token}
        if headers:
            h.update(headers)
        req = urllib.request.Request(self.url + path, data=body, method=method, headers=h)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            raise SupaError('%s %s -> %s %s' % (method, path.split('?')[0], e.code, e.read()[:200].decode('utf-8', 'replace')))
        except urllib.error.URLError as e:
            raise SupaError('Cannot reach Supabase: %s' % e.reason)

    def _json(self, method, path, payload=None, prefer=None):
        headers = {'Content-Type': 'application/json'}
        if prefer:
            headers['Prefer'] = prefer
        body = json.dumps(payload).encode() if payload is not None else None
        raw = self._call(method, path, body, headers)
        return json.loads(raw) if raw else None

    # ---- who is calling
    def user(self):
        return self._json('GET', '/auth/v1/user')

    # ---- database (PostgREST). `query` is a ready-made query string such as "id=eq.123&select=*"
    PAGE = 500          # below any sensible server row cap, so a short page really means "last page"
    MAX_ROWS = 200000
    # Tables that have no `id` column (read from the live database): paged by their own key, or unordered when the key is composite.
    KEY = {'product_pricing': 'product_id', 'catalog_status': 'product_id'}
    NO_ID = ('seller_settings', 'sku_counters', 'order_import_settings', 'settlement_import_settings')

    def select(self, table, query):
        """All matching rows. The server hands out a limited number per request, so this reads page after page
        (in a stable order) unless the caller gave its own limit or offset."""
        if re.search(r'(^|&)(limit|offset)=', query):
            return self._json('GET', '/rest/v1/%s?%s' % (table, query))
        key = self.KEY.get(table) or (None if table in self.NO_ID else 'id')
        q = query
        if key:
            m = re.search(r'(^|&)order=([^&]*)', q)
            if not m:
                q = (q + '&' if q else '') + 'order=%s.asc' % key
            elif key not in [t.split('.')[0] for t in m.group(2).split(',')]:
                q = q.replace(m.group(0), m.group(0) + ',%s.asc' % key, 1)
        rows, off = [], 0
        while True:
            page = self._json('GET', '/rest/v1/%s?%s&limit=%d&offset=%d' % (table, q, self.PAGE, off)) or []
            rows.extend(page)
            if len(page) < self.PAGE:
                return rows
            off += self.PAGE
            if off >= self.MAX_ROWS:
                raise SupaError('Too many rows in %s to read safely.' % table)

    def insert(self, table, row):
        return self._json('POST', '/rest/v1/' + table, row, prefer='return=representation')[0]

    def rpc(self, fn, args):
        """Calls a database function (used for atomic stock moves)."""
        return self._json('POST', '/rest/v1/rpc/' + fn, args)

    def insert_many(self, table, rows):
        """Insert several rows in one call and return them."""
        return self._json('POST', '/rest/v1/' + table, rows, prefer='return=representation') or [] if rows else []

    def upsert(self, table, rows, on_conflict):
        """Insert rows, or update the existing row with the same `on_conflict` columns."""
        if rows:
            self._json('POST', '/rest/v1/%s?on_conflict=%s' % (table, on_conflict), rows,
                       prefer='resolution=merge-duplicates,return=minimal')

    def update(self, table, query, patch):
        self._json('PATCH', '/rest/v1/%s?%s' % (table, query), patch, prefer='return=minimal')

    def delete(self, table, query):
        self._json('DELETE', '/rest/v1/%s?%s' % (table, query), prefer='return=minimal')

    # ---- storage
    @staticmethod
    def _q(path):
        return urllib.parse.quote(path, safe='/')

    def download(self, bucket, path):
        return self._call('GET', '/storage/v1/object/authenticated/%s/%s' % (bucket, self._q(path)), timeout=120)

    def upload(self, bucket, path, data, content_type):
        self._call('POST', '/storage/v1/object/%s/%s' % (bucket, self._q(path)), data,
                   {'Content-Type': content_type, 'x-upsert': 'true'}, timeout=120)

    def sign(self, bucket, path, seconds):
        """A temporary link to a private file. Anyone with the link can open the file until it expires."""
        r = self._json('POST', '/storage/v1/object/sign/%s/%s' % (bucket, self._q(path)), {'expiresIn': int(seconds)})
        u = (r or {}).get('signedURL') or (r or {}).get('signedUrl')
        if not u:
            raise SupaError('Could not make a photo link')
        if u.startswith('http'):
            return u
        if not u.startswith('/storage/v1'):
            u = '/storage/v1' + (u if u.startswith('/') else '/' + u)
        return self.url + u

    def remove(self, bucket, paths):
        if paths:
            self._json('DELETE', '/storage/v1/object/' + bucket, {'prefixes': list(paths)})
