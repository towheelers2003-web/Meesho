"""Photo style tests on a DRAWN garment (no real product photo). Run: python -m unittest discover -s tests -v"""
import io
import os
import sys
import unittest

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import image_pipeline as P
import photo_styles as S
import styles_mgr as M
from catalog_gen import GenError
from test_catalog_gen import UID
from test_upload_mgr import DB

COLOUR = (190, 40, 60)


def garment_photo(w=900, h=1100, colour=COLOUR):
    """A plain-background photo of a drawn T-shape garment with fine vertical stripes."""
    img = Image.new('RGB', (w, h), (205, 205, 200))
    d = ImageDraw.Draw(img)
    poly = [(w * .30, h * .12), (w * .42, h * .08), (w * .58, h * .08), (w * .70, h * .12), (w * .95, h * .30), (w * .85, h * .42),
            (w * .72, h * .34), (w * .72, h * .90), (w * .28, h * .90), (w * .28, h * .34), (w * .15, h * .42), (w * .05, h * .30)]
    d.polygon(poly, fill=colour)
    a = np.array(img)
    m = np.array(Image.new('L', (w, h), 0))
    mm = Image.new('L', (w, h), 0)
    ImageDraw.Draw(mm).polygon(poly, fill=255)
    m = np.array(mm) > 0
    cols = (np.arange(w) % 8 < 4)[None, :] & m
    a[cols] = np.clip(a[cols].astype(int) + 12, 0, 255)
    b = io.BytesIO()
    Image.fromarray(a).save(b, 'JPEG', quality=95)
    return b.getvalue()


SRC = {'front': garment_photo(), 'back': garment_photo(colour=COLOUR), 'detail': None}
PRODUCT = {'title': 'Maroon striped top', 'label': 'x'}
ATTRS = [{'key': 'neck', 'value': 'Round neck', 'source': 'user', 'confirmed': False},
         {'key': 'sleeve', 'value': 'Short sleeves', 'source': 'ai', 'confirmed': True},
         {'key': 'pattern', 'value': 'Striped', 'source': 'ai', 'confirmed': False},       # AI guess, not confirmed -> must NOT appear
         {'key': 'fabric', 'value': 'Cotton', 'source': 'user', 'confirmed': False},
         {'key': 'colour', 'value': 'Maroon', 'source': 'user', 'confirmed': True}]


def decode(jpeg):
    return Image.open(io.BytesIO(jpeg)).convert('RGB')


def alltexts(res):
    return ' | '.join(res['texts'])


class Cutout(unittest.TestCase):
    def test_garment_is_cut_out_with_its_own_colour(self):
        g = S.cutout(SRC['front'])
        a = np.array(g)
        self.assertEqual(a.shape[2], 4)
        self.assertLess(a[2, 2, 3], 5)                                   # corner is transparent
        solid = a[..., 3] > 250
        self.assertGreater(solid.mean(), 0.4)
        mean = a[..., :3][solid].mean(axis=0)
        lab = lambda c: __import__('cv2').cvtColor(np.uint8([[list(map(int, c))]]), __import__('cv2').COLOR_RGB2LAB)[0, 0].astype(float)
        self.assertLess(np.hypot(*(lab(mean)[1:] - lab(COLOUR)[1:])), 5)  # chroma (a, b) unchanged; only lightness may move
        hue = lambda c: np.arctan2(np.sqrt(3) * (c[1] - c[2]), 2 * c[0] - c[1] - c[2])
        self.assertLess(abs(hue(mean) - hue(np.array(COLOUR, float))), 0.1)

    def test_plain_background_only_is_rejected(self):
        b = io.BytesIO()
        Image.new('RGB', (400, 400), (200, 200, 200)).save(b, 'JPEG')
        with self.assertRaises(S.StyleError):
            S.cutout(b.getvalue())


class Styles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.res = {r['style']: r for r in S.make(PRODUCT, ATTRS, ['S', 'M', 'L'], SRC, list(S.STYLES))}

    def test_every_style_is_a_valid_jpeg_under_the_size_limit(self):
        self.assertEqual(set(self.res), set(S.STYLES))
        for st, r in self.res.items():
            im = decode(r['jpeg'])
            self.assertEqual(im.size, (r['width'], r['height']), st)
            self.assertLessEqual(len(r['jpeg']), S.MAX_BYTES, st)
            self.assertGreaterEqual(min(im.size), 800, st)

    def test_garment_colour_is_unchanged_in_the_layouts(self):
        ref = np.array(S.cutout(SRC['front']))
        solid = ref[..., 3] > 250
        want = ref[..., :3][solid].mean(axis=0)
        for st in ('banner', 'infocard', 'multiview'):
            a = np.array(decode(self.res[st]['jpeg'])).astype(float)
            sat = a.max(axis=2) - a.min(axis=2)
            garment = a[sat > 90]                                         # only strongly coloured pixels = garment
            self.assertGreater(len(garment), 20000, st)
            self.assertLess(np.abs(garment.mean(axis=0) - want).max(), 12, st)

    def test_text_uses_only_confirmed_catalog_details(self):
        t = alltexts(self.res['infocard'])
        for must in ('Maroon striped top', 'Cotton', 'Round neck', 'Short sleeves', 'S, M, L'):
            self.assertIn(must, t)
        for never in ('Striped', 'breathable', 'soft', 'Soft', 'meesho', 'Meesho', 'MEESHO', 'Rs', '₹', 'PRICE', 'SHOP'):
            self.assertNotIn(never, t)
        b = ' '.join(self.res['banner']['texts']).upper()
        self.assertIn('MAROON STRIPED TOP', b)
        self.assertNotIn('STRIPED,', b)
        self.assertNotIn('PRICE', b)

    def test_missing_details_are_left_out_not_invented(self):
        r = {x['style']: x for x in S.make({'title': ''}, [], [], SRC, ['banner', 'infocard'])}
        t = alltexts(r['infocard']) + alltexts(r['banner'])
        for k in ('FABRIC', 'FEATURES', 'SIZES', 'PRODUCT'):
            self.assertNotIn(k, t)
        self.assertNotIn('Fabric', t)

    def test_back_photo_is_used_when_present_otherwise_closeup(self):
        self.assertIn('BACK VIEW', alltexts(self.res['banner']))
        self.assertTrue(self.res['multiview']['used_back_photo'])
        r = {x['style']: x for x in S.make(PRODUCT, ATTRS, ['S'], dict(SRC, back=None), ['banner', 'multiview'])}
        self.assertNotIn('BACK VIEW', alltexts(r['banner']))
        self.assertIn('CLOSE-UP', alltexts(r['banner']))
        self.assertEqual(r['multiview']['width'], 1200)                  # front + close-up only
        self.assertEqual(self.res['multiview']['width'], 1800)

    def test_own_closeup_photo_is_used_as_it_is(self):
        det = garment_photo(1600, 1200, (30, 120, 60))
        r = S.make(PRODUCT, ATTRS, ['S'], dict(SRC, detail=det), ['closeup'])[0]
        self.assertTrue(r['used_own_closeup'])
        a = np.array(decode(r['jpeg'])).astype(float)
        self.assertGreater((a[..., 1] - a[..., 0] > 40).mean(), 0.3)     # green garment colour from the detail photo

    def test_low_resolution_is_reported(self):
        tiny = garment_photo(240, 300)
        r = S.make(PRODUCT, ATTRS, ['S'], {'front': tiny, 'back': None, 'detail': None}, ['closeup', 'infocard'])
        for x in r:
            self.assertTrue(any('low resolution' in n for n in x['notes']), x['style'])

    def test_bad_requests(self):
        with self.assertRaises(S.StyleError):
            S.make(PRODUCT, ATTRS, [], SRC, ['poster'])
        with self.assertRaises(S.StyleError):
            S.make(PRODUCT, ATTRS, [], SRC, [])
        with self.assertRaises(S.StyleError):
            S.make(PRODUCT, ATTRS, [], {'front': None}, ['banner'])

    def test_long_title_is_cut_not_overflowing(self):
        r = S.make({'title': 'Very ' * 60}, [], [], SRC, ['banner'])[0]
        self.assertTrue(r['texts'][2].endswith('...') or any(t.endswith('...') for t in r['texts']))


class Facts(unittest.TestCase):
    def test_only_seller_entered_or_confirmed_values(self):
        f = S.facts(PRODUCT, ATTRS, ['S'])
        self.assertEqual(f['fabric'], 'Cotton')
        self.assertEqual(f['features'], ['Round neck', 'Short sleeves'])


class Service(unittest.TestCase):
    def db(self):
        fs = DB()
        fs.remove = lambda bucket, paths: [fs.files.pop((bucket, p), None) for p in paths]
        pid = '00000001-0000-0000-0000-000000000000'
        fs.tables['products'] = [{'id': pid, 'title': 'Maroon striped top', 'label': 'x', 'category': 'tops_shirts'}]
        fs.tables['product_attributes'] = [dict(a, product_id=pid) for a in ATTRS]
        fs.tables['product_variants'] = [{'product_id': pid, 'size': s} for s in ('L', 'S', 'M')]
        fs.tables['product_images'] = [
            {'id': 'i1', 'product_id': pid, 'kind': 'original', 'view': 'front', 'storage_path': UID + '/f.jpg'},
            {'id': 'i2', 'product_id': pid, 'kind': 'original', 'view': 'back', 'storage_path': UID + '/b.jpg'},
            {'id': 'i3', 'product_id': pid, 'kind': 'processed', 'view': 'front', 'storage_path': UID + '/p.jpg'}]
        fs.files[('product-photos', UID + '/f.jpg')] = SRC['front']
        fs.files[('product-photos', UID + '/b.jpg')] = SRC['back']
        return fs, pid

    def test_saves_styled_images_and_leaves_processed_alone(self):
        fs, pid = self.db()
        r = M.run(fs, UID, pid, ['banner', 'infocard'])
        self.assertEqual([m['style'] for m in r['made']], ['banner', 'infocard'])
        styled = [i for i in fs.tables['product_images'] if i['kind'] == 'styled']
        self.assertEqual(sorted(i['style'] for i in styled), ['banner', 'infocard'])
        for i in styled:
            self.assertIn(('product-photos', i['storage_path']), fs.files)
            self.assertTrue(i['storage_path'].startswith(UID + '/' + pid + '/styled/'))
        self.assertEqual([i['id'] for i in fs.tables['product_images'] if i['kind'] == 'processed'], ['i3'])
        self.assertEqual(len([i for i in fs.tables['product_images'] if i['kind'] == 'original']), 2)
        self.assertIn('S, M, L', ' '.join(r['made'][1]['texts']))                 # sizes in the usual order

    def test_running_again_replaces_instead_of_piling_up(self):
        fs, pid = self.db()
        M.run(fs, UID, pid, ['banner'])
        first = [i['storage_path'] for i in fs.tables['product_images'] if i['kind'] == 'styled']
        import time
        time.sleep(1.1)
        M.run(fs, UID, pid, ['banner'])
        now = [i['storage_path'] for i in fs.tables['product_images'] if i['kind'] == 'styled']
        self.assertEqual(len(now), 1)
        self.assertNotIn(first[0], now)
        self.assertNotIn(('product-photos', first[0]), fs.files)

    def test_front_photo_is_required(self):
        fs, pid = self.db()
        fs.tables['product_images'][0]['view'] = 'other'
        with self.assertRaises(GenError):
            M.run(fs, UID, pid, ['banner'])

    def test_unknown_style_and_bad_id(self):
        fs, pid = self.db()
        with self.assertRaises(GenError):
            M.run(fs, UID, pid, ['poster'])
        with self.assertRaises(Exception):
            M.run(fs, UID, 'not-an-id', ['banner'])


if __name__ == '__main__':
    unittest.main()
