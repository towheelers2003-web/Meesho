"""Clothing photo pipeline: background removal, enhancement, quality control.

Uses only Pillow, OpenCV and NumPy. Never changes the garment design: the only
edits are cropping, gentle denoise, small exposure change, local contrast and
sharpening, all applied to lightness only so colours stay put.
"""
import io
import os

import cv2
import numpy as np
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 80_000_000

# ---- Defaults. Check them against Meesho's CURRENT image rules and edit here. ----
OUT_MAX_BYTES = int(os.getenv('OUT_MAX_BYTES', '1000000'))
MIN_SIDE_OUT = 800
WORK_MAX = 2400   # photos larger than this are shrunk before processing
GC_MAX = 640      # GrabCut works on a small copy of the photo

# size = (width, height) of the final canvas, fill = how much of it the garment may use
CATEGORIES = {
    'kurtis':        {'label': 'Kurtis',                 'size': (1200, 1600), 'fill': 0.94},
    'suits':         {'label': 'Suits',                  'size': (1200, 1600), 'fill': 0.94},
    'western_wear':  {'label': 'Western Wear',           'size': (1200, 1500), 'fill': 0.92},
    'dresses':       {'label': 'Dresses',                'size': (1200, 1600), 'fill': 0.94},
    'coord_sets':    {'label': 'Co-ord Sets',            'size': (1200, 1500), 'fill': 0.92},
    'tops_shirts':   {'label': 'Tops & Shirts',          'size': (1200, 1200), 'fill': 0.90},
    'bottomwear':    {'label': 'Leggings & Bottomwear',  'size': (1200, 1600), 'fill': 0.94},
}
VIEWS = ('front', 'back', 'detail', 'other')


class ProcessingError(Exception):
    pass


# ------------------------------------------------------------------ helpers
def decode(data):
    try:
        img = Image.open(io.BytesIO(data))
        img = ImageOps.exif_transpose(img).convert('RGB')
    except Exception as e:
        raise ProcessingError('Could not read the photo: ' + str(e)[:120])
    w, h = img.size
    s = min(1.0, WORK_MAX / max(w, h))
    if s < 1:
        img = img.resize((max(1, round(w * s)), max(1, round(h * s))), Image.LANCZOS)
    return np.array(img)


def dhash(rgb):
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    s = cv2.resize(g, (9, 8), interpolation=cv2.INTER_AREA)
    bits = (s[:, 1:] > s[:, :-1]).flatten()
    return format(int(''.join('1' if b else '0' for b in bits), 2), '016x')


def hamming(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count('1')


def _lab(rgb):
    return cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)


# ------------------------------------------------------------ background
def _clean(fg):
    k3 = np.ones((3, 3), np.uint8)
    k5 = np.ones((5, 5), np.uint8)
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, k3)
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, k5)
    n, lab, st, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    if n <= 1:
        return fg * 0, 0
    areas = st[1:, cv2.CC_STAT_AREA]
    thr = max(0.10 * areas.max(), 0.003 * fg.size)
    keep = [i + 1 for i, a in enumerate(areas) if a >= thr]
    out = np.isin(lab, keep).astype(np.uint8)
    total = int(out.sum())
    inv = (1 - out).astype(np.uint8)
    n2, lab2, st2, _ = cv2.connectedComponentsWithStats(inv, connectivity=4)
    H, W = out.shape
    for i in range(1, n2):
        x, y, ww, hh, a = st2[i]
        touches = x == 0 or y == 0 or x + ww == W or y + hh == H
        if not touches and a < 0.01 * total:
            out[lab2 == i] = 1
    return out, len(keep)


def _grabcut_mask(rgb):
    h, w = rgb.shape[:2]
    s = min(1.0, GC_MAX / max(h, w))
    sm = cv2.resize(rgb, (max(8, round(w * s)), max(8, round(h * s))), interpolation=cv2.INTER_AREA) if s < 1 else rgb.copy()
    sh, sw = sm.shape[:2]
    lab = _lab(sm).astype(np.float32)
    b = max(3, int(0.03 * min(sh, sw)))
    ring = np.zeros((sh, sw), bool)
    ring[:b] = True
    ring[-b:] = True
    ring[:, :b] = True
    ring[:, -b:] = True
    # Background model: up to 3 colour clusters from the photo border (wall, floor, ...).
    pts = lab[ring].astype(np.float32)
    if len(pts) > 4000:
        pts = pts[np.random.default_rng(0).choice(len(pts), 4000, replace=False)]
    cv2.setRNGSeed(0)
    _, lbl, cen = cv2.kmeans(pts, 3, None, (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 20, 1.0), 3, cv2.KMEANS_PP_CENTERS)
    share = np.bincount(lbl.ravel(), minlength=3) / float(len(pts))
    centres = [cen[i] for i in range(3) if share[i] >= 0.08] or [np.median(pts, axis=0)]
    dist = np.min([np.linalg.norm(lab - c, axis=2) for c in centres], axis=0)
    dist = cv2.GaussianBlur(dist, (0, 0), 1.5)

    # Cast shadows have the wall's colour but are darker: never treat them as garment.
    shadow = np.zeros((sh, sw), bool)
    for c in centres:
        dab = np.linalg.norm(lab[..., 1:] - c[1:], axis=2)
        shadow |= (dab < 7) & (lab[..., 0] < c[0] - 6) & (lab[..., 0] > 0.45 * c[0])
    shadow = cv2.dilate(shadow.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool)

    mask = np.full((sh, sw), cv2.GC_PR_BGD, np.uint8)
    mask[(dist > 18) & ~shadow] = cv2.GC_PR_FGD
    core = np.zeros((sh, sw), bool)
    core[int(sh * 0.15):int(sh * 0.85), int(sw * 0.2):int(sw * 0.8)] = True
    sure = ((dist > 45) & core & ~shadow).astype(np.uint8)
    sure = cv2.erode(sure, np.ones((5, 5), np.uint8)).astype(bool)
    mask[sure] = cv2.GC_FGD
    mask[ring] = cv2.GC_BGD
    if not ((mask == cv2.GC_PR_FGD).any() or sure.any()):
        return None, 0
    cv2.setRNGSeed(0)   # same photo, same result
    cv2.grabCut(cv2.cvtColor(sm, cv2.COLOR_RGB2BGR), mask, None,
                np.zeros((1, 65)), np.zeros((1, 65)), 5, cv2.GC_INIT_WITH_MASK)
    fg = ((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD)).astype(np.uint8)
    fg[shadow] = 0
    fg, ncomp = _clean(fg)
    if int(fg.sum()) == 0:
        return None, 0
    full = cv2.resize(fg * 255, (w, h), interpolation=cv2.INTER_LINEAR)
    return full, ncomp


def _rembg_mask(rgb):
    try:
        from rembg import remove  # optional, needs a bigger server
    except ImportError:
        raise ProcessingError('rembg is not installed on the server')
    out = np.array(remove(Image.fromarray(rgb)))
    a = out[..., 3]
    n, _, _, _ = cv2.connectedComponentsWithStats((a > 127).astype(np.uint8), connectivity=8)
    return a, max(1, n - 1)


def available_removers():
    r = ['grabcut']
    try:
        import rembg  # noqa: F401
        r.append('rembg')
    except ImportError:
        pass
    return r


# ----------------------------------------------------------- enhancement
def _noise_sigma(gray):
    k = np.array([[1, -2, 1], [-2, 4, -2], [1, -2, 1]], np.float32)
    h, w = gray.shape
    conv = cv2.filter2D(gray.astype(np.float32), -1, k)
    return float(np.sqrt(np.pi / 2) * np.abs(conv[1:-1, 1:-1]).sum() / (6.0 * (w - 2) * (h - 2)))


def enhance(rgb, core):
    """Gentle clean-up. Lightness channel only, colour channels are untouched."""
    out = rgb
    sigma = _noise_sigma(cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY))
    if sigma > 1.5:
        h = float(min(4.0, sigma * 0.6))
        bgr = cv2.fastNlMeansDenoisingColored(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), None, h, h, 5, 15)
        out = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    lab = _lab(out)
    L = lab[..., 0].astype(np.float32)
    vals = L[core] if core.sum() > 200 else L.ravel()
    p98 = float(np.percentile(vals, 98))
    gain = float(np.clip(235.0 / max(p98, 1.0), 0.95, 1.15))
    L = np.clip(L * gain, 0, 255)
    clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8))
    Lc = clahe.apply(L.astype(np.uint8)).astype(np.float32)
    L = 0.65 * L + 0.35 * Lc
    blur = cv2.GaussianBlur(L, (0, 0), 1.0)
    L = np.clip(L + 0.45 * (L - blur), 0, 255)
    lab[..., 0] = L.astype(np.uint8)
    return cv2.cvtColor(lab, cv2.COLOR_LAB2RGB)


def _texture(rgb, core):
    g = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    lap = cv2.Laplacian(g, cv2.CV_32F)
    v = lap[core] if core.sum() > 200 else lap.ravel()
    return float(v.var())


def _mean_ab(rgb, core):
    lab = _lab(rgb).astype(np.float32)
    v = lab[core] if core.sum() > 50 else lab.reshape(-1, 3)
    return v.mean(axis=0)


def _encode(rgb):
    img = Image.fromarray(rgb)
    q = 92
    while True:
        buf = io.BytesIO()
        img.save(buf, 'JPEG', quality=q, optimize=True, progressive=True)
        if buf.tell() <= OUT_MAX_BYTES or q <= 70:
            return buf.getvalue(), q
        q -= 4


def _status(checks):
    s = [c['status'] for c in checks]
    return 'fail' if 'fail' in s else ('warn' if 'warn' in s else 'pass')


def _chk(checks, name, status, detail):
    checks.append({'name': name, 'status': status, 'detail': detail})


# ------------------------------------------------------------- main entry
def process_image(data, category, view='front', other_hashes=(), remover='grabcut'):
    if category not in CATEGORIES:
        raise ProcessingError('Unknown category: ' + str(category))
    cfg = CATEGORIES[category]
    W, H = cfg['size']
    rgb = decode(data)
    sh, sw = rgb.shape[:2]
    phash = dhash(rgb)
    checks = []
    ncomp = 0
    bg_removed = view != 'detail'

    if view == 'detail':
        # Close-up: keep the photo as supplied, just clean it up and fit it on white.
        s = min(W * 0.98 / sw, H * 0.98 / sh)
        nw, nh = max(1, round(sw * s)), max(1, round(sh * s))
        interp = cv2.INTER_AREA if s < 1 else cv2.INTER_CUBIC
        base = cv2.resize(rgb, (nw, nh), interpolation=interp)
        alpha = np.full((nh, nw), 255, np.uint8)
        scale = s
    else:
        if remover == 'rembg':
            full, ncomp = _rembg_mask(rgb)
        else:
            full, ncomp = _grabcut_mask(rgb)
        if full is None:
            raise ProcessingError('No garment found. Use a plain background that differs from the garment colour and keep the whole garment inside the photo.')
        coverage = float((full > 127).mean())
        if coverage < 0.03:
            raise ProcessingError('The garment looks too small in the photo. Move closer and retake.')
        ys, xs = np.where(full > 127)
        x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
        pad = int(0.02 * max(x1 - x0, y1 - y0))
        x0, y0 = max(0, x0 - pad), max(0, y0 - pad)
        x1, y1 = min(sw, x1 + pad), min(sh, y1 + pad)
        crop = rgb[y0:y1, x0:x1]
        m = full[y0:y1, x0:x1]
        ch, cw = crop.shape[:2]
        scale = min(W * cfg['fill'] / cw, H * cfg['fill'] / ch)
        nw, nh = max(1, round(cw * scale)), max(1, round(ch * scale))
        interp = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
        base = cv2.resize(crop, (nw, nh), interpolation=interp)
        m = cv2.resize(m, (nw, nh), interpolation=cv2.INTER_LINEAR)
        hard = (m > 127).astype(np.uint8)
        hard = cv2.erode(hard, np.ones((3, 3), np.uint8))          # trims the old-background halo
        alpha = cv2.GaussianBlur(hard * 255, (0, 0), 1.0)

        # background checks
        ring = max(2, int(0.01 * min(sh, sw)))
        edge = np.zeros((sh, sw), bool)
        edge[:ring] = edge[-ring:] = True
        edge[:, :ring] = edge[:, -ring:] = True
        touch = float((full[edge] > 127).mean())
        if coverage > 0.95:
            _chk(checks, 'Background', 'fail', 'Background was not separated from the garment (%.0f%% kept).' % (coverage * 100))
        elif ncomp > 4:
            _chk(checks, 'Background', 'warn', 'Cut-out has %d separate pieces; check for leftover objects.' % ncomp)
        else:
            _chk(checks, 'Background', 'pass', 'Garment cut out (%.0f%% of photo, %d piece(s)).' % (coverage * 100, ncomp))
        if touch > 0.02:
            _chk(checks, 'Cropping', 'warn', 'Garment touches the photo edge; part of it may be missing in your original.')
        else:
            _chk(checks, 'Cropping', 'pass', 'Whole garment is inside the photo.')
        ycc = cv2.cvtColor(crop, cv2.COLOR_RGB2YCrCb)
        skin = ((ycc[..., 1] > 135) & (ycc[..., 1] < 170) & (ycc[..., 2] > 85) & (ycc[..., 2] < 125))
        fgm = m > 127
        if fgm.any():
            fgc = cv2.resize(fgm.astype(np.uint8), (cw, ch), interpolation=cv2.INTER_NEAREST) > 0
            blob = cv2.morphologyEx((skin & fgc).astype(np.uint8), cv2.MORPH_OPEN, np.ones((9, 9), np.uint8))
            nb, _, stb, _ = cv2.connectedComponentsWithStats(blob, connectivity=8)
            big = float(stb[1:, cv2.CC_STAT_AREA].max()) / float(fgc.sum()) if nb > 1 else 0.0
            if big > 0.20:
                _chk(checks, 'Model or skin', 'warn', 'A skin-coloured area (%.0f%% of the cut-out) was found. A person may be included; a hanger or flat-lay photo works better.' % (big * 100))

    core_src = cv2.erode((alpha > 250).astype(np.uint8), np.ones((7, 7), np.uint8)).astype(bool)
    if core_src.sum() < 200:
        core_src = alpha > 127
    tex_before = _texture(base, core_src)
    ab_before = _mean_ab(base, core_src)

    final = enhance(base, core_src)

    ab_after = _mean_ab(final, core_src)
    d_ab = float(np.hypot(*(ab_after[1:] - ab_before[1:])))
    d_l = float(ab_after[0] - ab_before[0])
    st = 'pass' if d_ab <= 3 else ('warn' if d_ab <= 6 else 'fail')
    _chk(checks, 'Colour', st, 'Colour shift %.1f (limit 3); brightness change %+.0f.' % (d_ab, d_l))
    tex_after = _texture(final, core_src)
    ratio = tex_after / tex_before if tex_before > 1e-6 else 1.0
    if ratio < 0.6:
        _chk(checks, 'Fabric texture', 'warn', 'Texture detail dropped to %.0f%% of the original.' % (ratio * 100))
    elif ratio > 5.0:
        _chk(checks, 'Fabric texture', 'warn', 'Image looks over-sharpened (%.0f%% of original detail).' % (ratio * 100))
    else:
        _chk(checks, 'Fabric texture', 'pass', 'Texture kept (%.0f%% of original detail).' % (ratio * 100))

    # compose on white
    canvas = np.full((H, W, 3), 255, np.uint8)
    ox, oy = (W - nw) // 2, (H - nh) // 2
    a3 = (alpha.astype(np.float32) / 255.0)[..., None]
    region = final.astype(np.float32) * a3 + 255.0 * (1 - a3)
    canvas[oy:oy + nh, ox:ox + nw] = np.clip(region, 0, 255).astype(np.uint8)

    visible = float((alpha > 127).sum()) / float(W * H)
    if view != 'detail':
        if visible < 0.15:
            _chk(checks, 'Visibility', 'warn', 'Garment fills only %.0f%% of the image.' % (visible * 100))
        else:
            _chk(checks, 'Visibility', 'pass', 'Garment fills %.0f%% of the image.' % (visible * 100))
    if scale > 1.6:
        _chk(checks, 'Resolution', 'warn', 'Garment was enlarged %.1fx; the photo is low resolution.' % scale)
    elif min(W, H) < MIN_SIDE_OUT:
        _chk(checks, 'Resolution', 'fail', 'Output is smaller than %d px.' % MIN_SIDE_OUT)
    else:
        _chk(checks, 'Resolution', 'pass', 'Output %dx%d px (scale %.2fx).' % (W, H, scale))

    jpeg, q = _encode(canvas)
    if len(jpeg) > OUT_MAX_BYTES:
        _chk(checks, 'File', 'warn', 'JPEG is %d KB, above the %d KB limit.' % (len(jpeg) // 1024, OUT_MAX_BYTES // 1024))
    else:
        _chk(checks, 'File', 'pass', 'JPEG %d KB (quality %d).' % (len(jpeg) // 1024, q))

    dup = [hamming(phash, h) for h in other_hashes if h]
    if dup and min(dup) <= 5:
        _chk(checks, 'Duplicate', 'warn', 'Looks like another photo of this product already processed.')
    else:
        _chk(checks, 'Duplicate', 'pass', 'No duplicate found.')

    return {
        'jpeg': jpeg, 'width': W, 'height': H, 'bytes': len(jpeg), 'phash': phash,
        'qc': {'status': _status(checks), 'checks': checks, 'bg_removed': bg_removed},
    }
