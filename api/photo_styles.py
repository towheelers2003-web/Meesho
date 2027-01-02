"""Styled listing photos built from the seller's OWN photos.

RULES
* The garment pixels come from the seller's photos. We cut the garment out, clean it with the same gentle lightness-only
  clean-up as Phase 2, and place it in a layout. The garment's design and colour are never redrawn or changed.
* No AI image generation here. Model photos, people, hangers with props, flowers, shoes and jeans are NOT drawn.
  (Those need an image-generating AI, which can change the product; see docs/photo_styles.md.)
* Text on a photo uses only what the seller entered or confirmed in the catalog. Missing fields are left out, never guessed.
  No price, no brand or marketplace logo, no claims such as "breathable" or "soft".
* Close-ups are real crops of the seller's photo. If the crop had to be enlarged a lot, a note says the photo is low resolution.
"""
import io
import os

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

import image_pipeline as P

HERE = os.path.dirname(os.path.abspath(__file__))
FONTS = os.path.join(HERE, 'fonts')
STYLES = {
    'banner': 'Title banner: big front photo, title, key details, front and back thumbnails',
    'infocard': 'Info card: garment with a fabric close-up and a details panel',
    'multiview': 'Multi-view strip: front, back and close-up side by side',
    'closeup': 'Close-up: the top part of the garment, zoomed',
}
INK = (74, 52, 40)
GREY = (85, 85, 90)
CREAM = (247, 243, 236)
TINT = (238, 232, 222)
MAX_BYTES = P.OUT_MAX_BYTES
LOW_RES = 2.5        # enlarging a crop by more than this is called low resolution


class StyleError(Exception):
    pass


def font(size, bold=False):
    path = os.path.join(FONTS, 'DejaVuSans-Bold.ttf' if bold else 'DejaVuSans.ttf')
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.load_default(size)


# ------------------------------------------------------------------ cut-out
def cutout(data, remover='grabcut'):
    """Garment only, on transparent background, cropped to the garment. Returns an RGBA PIL image."""
    rgb = P.decode(data)
    sh, sw = rgb.shape[:2]
    full, _ = P._rembg_mask(rgb) if remover == 'rembg' else P._grabcut_mask(rgb)
    if full is None:
        raise StyleError('No garment found. Use a plain background that differs from the garment colour.')
    if float((full > 127).mean()) < 0.03:
        raise StyleError('The garment looks too small in the photo.')
    ys, xs = np.where(full > 127)
    pad = int(0.02 * max(xs.max() - xs.min(), ys.max() - ys.min()))
    x0, x1 = max(0, xs.min() - pad), min(sw, xs.max() + 1 + pad)
    y0, y1 = max(0, ys.min() - pad), min(sh, ys.max() + 1 + pad)
    crop, m = rgb[y0:y1, x0:x1], full[y0:y1, x0:x1]
    hard = cv2.erode((m > 127).astype(np.uint8), np.ones((3, 3), np.uint8))
    alpha = cv2.GaussianBlur(hard * 255, (0, 0), 1.0)
    core = cv2.erode((alpha > 250).astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
    if core.sum() < 200:
        core = alpha > 127
    out = P.enhance(crop, core)
    return Image.fromarray(np.dstack([out, alpha]).astype(np.uint8), 'RGBA')


def own_photo(data):
    """The seller's own close-up photo, as it is (no cut-out)."""
    return Image.fromarray(P.decode(data)).convert('RGBA')


# ------------------------------------------------------------------ drawing helpers
def _fit(img, w, h):
    s = min(w / img.width, h / img.height)
    return img.resize((max(1, round(img.width * s)), max(1, round(img.height * s))), Image.LANCZOS), s


def _shadow(canvas, box, strength=60):
    x, y, w, h = box
    sh = Image.new('L', canvas.size, 0)
    ImageDraw.Draw(sh).ellipse([x + w * 0.08, y + h - h * 0.03, x + w * 0.92, y + h + h * 0.035], fill=strength)
    sh = sh.filter(ImageFilter.GaussianBlur(max(6, w // 40)))
    canvas.paste(Image.new('RGB', canvas.size, (90, 80, 70)), (0, 0), sh)


def place(canvas, garment, box, shadow=True):
    """Centre the garment inside box=(x, y, w, h), as large as fits. Returns the scale used."""
    x, y, w, h = box
    g, s = _fit(garment, w, h)
    gx, gy = x + (w - g.width) // 2, y + (h - g.height) // 2
    if shadow:
        _shadow(canvas, (gx, gy, g.width, g.height))
    canvas.paste(g, (gx, gy), g)
    return s


def _wrap(draw, text, fnt, width, max_lines):
    words, lines, cur = text.split(), [], ''
    for w_ in words:
        t = (cur + ' ' + w_).strip()
        if draw.textlength(t, font=fnt) <= width or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w_
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        while lines[-1] and draw.textlength(lines[-1] + '...', font=fnt) > width:
            lines[-1] = lines[-1][:-1]
        lines[-1] = lines[-1].rstrip() + '...'
    return lines


TEXT_LOG = []   # every string drawn on the current photo, so tests (and the result) show exactly what was written


class Pen:
    def __init__(self, img):
        self.d = ImageDraw.Draw(img)
        self.texts = TEXT_LOG

    def text(self, xy, s, size, color, bold=False, width=None, max_lines=1, gap=1.3, anchor='la'):
        fnt = font(size, bold)
        lines = _wrap(self.d, s, fnt, width, max_lines) if width else [s]
        y = xy[1]
        for ln in lines:
            self.d.text((xy[0], y), ln, font=fnt, fill=color, anchor=anchor)
            self.texts.append(ln)
            y += int(size * gap)
        return y


def _round(canvas, box, fill, r=28):
    ImageDraw.Draw(canvas).rounded_rectangle(box, r, fill=fill)


def swatch(garment, size):
    """A real square crop of the fabric from the middle of the garment, or None if no fully covered area exists."""
    a = np.array(garment.split()[3])
    ys, xs = np.where(a > 250)
    if len(xs) == 0:
        return None, 1.0
    side = int(min(garment.width, garment.height) * 0.22)
    cx, cy = int(np.median(xs)), int(np.median(ys))
    for dy, dx in [(0, 0), (-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (1, 1)]:
        x0, y0 = cx + dx * side // 2 - side // 2, cy + dy * side // 2 - side // 2
        if x0 < 0 or y0 < 0 or x0 + side > garment.width or y0 + side > garment.height:
            continue
        if (a[y0:y0 + side, x0:x0 + side] > 250).mean() > 0.995:
            c = garment.crop((x0, y0, x0 + side, y0 + side)).convert('RGB')
            return c.resize((size, size), Image.LANCZOS), size / side
    return None, 1.0


def _jpeg(img):
    q = 92
    while True:
        buf = io.BytesIO()
        img.convert('RGB').save(buf, 'JPEG', quality=q, optimize=True, progressive=True)
        if buf.tell() <= MAX_BYTES or q <= 68:
            return buf.getvalue()
        q -= 4


# ------------------------------------------------------------------ facts from the catalog
def facts(product, attrs, sizes):
    """Only what the seller typed or confirmed. AI guesses the seller has not confirmed are ignored."""
    ok = {a['key']: (a.get('value') or '').strip() for a in attrs
          if (a.get('value') or '').strip() and (a.get('source') == 'user' or a.get('confirmed'))}
    title = (product.get('title') or product.get('label') or '').strip()
    fabric = next((v for k, v in ok.items() if k.endswith('fabric')), '')
    feats = []
    for k in ('neck', 'sleeve', 'pattern', 'fit', 'length'):
        if ok.get(k) and ok[k].lower() != 'other':
            feats.append(ok[k])
    for line in (ok.get('design_details') or '').splitlines()[:2]:
        if line.strip():
            feats.append(line.strip())
    return {'title': title, 'fabric': fabric, 'features': feats[:5], 'sizes': [s for s in sizes if s]}


# ------------------------------------------------------------------ styles
def style_banner(g, f, back, notes):
    W, H = 1200, 1500
    c = Image.new('RGB', (W, H), CREAM)
    pen = Pen(c)
    _round(c, (40, 60, 1160, 960), TINT)
    place(c, g, (100, 100, 1000, 820))
    x, y = 70, 1010
    if f['title']:
        y = pen.text((x, y), f['title'].upper(), 50, INK, True, width=540, max_lines=3, gap=1.2)
    ImageDraw.Draw(c).rectangle((x, y + 14, x + 90, y + 20), fill=INK)
    y += 50
    if f['features']:
        y = pen.text((x, y), ' · '.join(f['features']), 28, GREY, width=540, max_lines=4, gap=1.4)
    if f['fabric']:
        y = pen.text((x, y + 10), 'Fabric: ' + f['fabric'], 28, GREY, width=540, max_lines=2, gap=1.4)
    second, label = (back, 'BACK VIEW') if back is not None else (None, 'CLOSE-UP')
    if second is None:
        second, s = closeup_image(g, 460, 540)
        if s > LOW_RES:
            notes.append('Close-up thumbnail is enlarged %.1fx: low resolution photo.' % s)
    for i, (img, lab) in enumerate([(g, 'FRONT VIEW'), (second, label)]):
        cx = 650 + i * 265
        _round(c, (cx, 1010, cx + 245, 1400), TINT, 22)
        place(c, img, (cx + 12, 1022, 221, 366), shadow=False)
        pen.text((cx + 122, 1420), lab, 20, INK, True, anchor='ma')
    return c


def closeup_image(g, w, h):
    """Top part of the garment, as a real crop, filled into w x h. Returns (RGBA image, enlargement)."""
    ch = int(g.height * 0.55)
    part = g.crop((0, 0, g.width, ch))
    bg = Image.new('RGBA', part.size, (255, 255, 255, 255))
    bg.alpha_composite(part)
    s = max(w / bg.width, h / bg.height)
    big = bg.resize((max(1, round(bg.width * s)), max(1, round(bg.height * s))), Image.LANCZOS)
    left, top = (big.width - w) // 2, 0
    return big.crop((left, top, left + w, top + h)), s


def style_infocard(g, f, back, notes):
    W, H = 1200, 1600
    c = Image.new('RGB', (W, H), (255, 255, 255))
    pen = Pen(c)
    place(c, g, (80, 50, 1040, 980))
    ImageDraw.Draw(c).rectangle((0, 1060, W, H), fill=(246, 246, 246))
    sw, s = swatch(g, 340)
    if sw is not None:
        c.paste(sw, (60, 1130))
        pen.text((60, 1100), 'DETAIL VIEW', 22, INK, True)
        if s > LOW_RES:
            notes.append('Fabric close-up is enlarged %.1fx: low resolution photo.' % s)
    else:
        notes.append('No clean fabric area found for the close-up, so it was left out.')
    x, y = 450, 1130
    rows = [('PRODUCT', f['title']), ('FABRIC', f['fabric']), ('FEATURES', ', '.join(f['features'])),
            ('SIZES', ', '.join(f['sizes']))]
    for k, v in rows:
        if v:
            lab = k + ': '
            tw = pen.d.textlength(lab, font=font(28, True))
            pen.text((x, y), lab, 28, INK, True)
            y = pen.text((x + tw, y), v, 28, GREY, width=W - x - tw - 40, max_lines=3, gap=1.35) + 16
    return c


def style_multiview(g, f, back, notes):
    closeup, s = closeup_image(g, 600, 900)
    if s > LOW_RES:
        notes.append('Close-up is enlarged %.1fx: low resolution photo.' % s)
    panels = [g] + ([back] if back is not None else []) + [closeup]
    n = len(panels)
    c = Image.new('RGB', (600 * n, 900), (255, 255, 255))
    for i, img in enumerate(panels):
        if img is closeup:
            c.paste(img.convert('RGB'), (i * 600, 0))
        else:
            place(c, img, (i * 600 + 30, 90, 540, 720))
        if i:
            ImageDraw.Draw(c).line((i * 600, 0, i * 600, 900), fill=(225, 225, 225), width=3)
    return c


def style_closeup(g, f, back, notes, detail_photo=None):
    W, H = 1448, 1086
    if detail_photo is not None:
        base = detail_photo.convert('RGB')
        s = max(W / base.width, H / base.height)
        if s > LOW_RES:
            notes.append('Your close-up photo is enlarged %.1fx: low resolution.' % s)
        big = base.resize((max(1, round(base.width * s)), max(1, round(base.height * s))), Image.LANCZOS)
        l, t = (big.width - W) // 2, (big.height - H) // 2
        return big.crop((l, t, l + W, t + H))
    img, s = closeup_image(g, W, H)
    if s > LOW_RES:
        notes.append('Close-up is enlarged %.1fx: low resolution photo.' % s)
    return img.convert('RGB')


RENDER = {'banner': style_banner, 'infocard': style_infocard, 'multiview': style_multiview, 'closeup': style_closeup}


def make(product, attrs, sizes, sources, styles, remover='grabcut'):
    """sources: {'front': bytes, 'back': bytes|None, 'detail': bytes|None}. Returns a list of results (one per style)."""
    bad = [s for s in styles if s not in RENDER]
    if bad:
        raise StyleError('Unknown style: ' + ', '.join(bad))
    if not styles:
        raise StyleError('Choose at least one style.')
    if not sources.get('front'):
        raise StyleError('Add and tag a FRONT photo first.')
    g = cutout(sources['front'], remover)
    back = cutout(sources['back'], remover) if sources.get('back') else None
    detail = own_photo(sources['detail']) if sources.get('detail') else None
    f = facts(product, attrs, sizes)
    out = []
    for st in styles:
        notes = []
        del TEXT_LOG[:]
        img = style_closeup(g, f, back, notes, detail) if st == 'closeup' else RENDER[st](g, f, back, notes)
        jpeg = _jpeg(img)
        out.append({'style': st, 'jpeg': jpeg, 'width': img.width, 'height': img.height, 'bytes': len(jpeg), 'notes': notes,
                    'texts': list(TEXT_LOG),
                    'used_back_photo': back is not None and st in ('banner', 'multiview'),
                    'used_own_closeup': detail is not None and st == 'closeup'})
    return out
