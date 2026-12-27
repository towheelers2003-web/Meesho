// Category settings, title and description builders, SKU size codes and the
// "what is missing" checks. Nothing here talks to the database.

export const SIZES = ['XS', 'S', 'M', 'L', 'XL', 'XXL', '3XL', '4XL', 'Free Size'];

const PATTERNS = ['Solid', 'Printed', 'Floral', 'Striped', 'Checked', 'Embroidered', 'Geometric', 'Abstract', 'Polka dots', 'Other'];
const OCCASIONS = ['Casual', 'Daily wear', 'Party', 'Festive', 'Formal', 'Wedding', 'Other'];
const SLEEVES = ['Sleeveless', 'Cap sleeves', 'Short sleeves', 'Three-quarter sleeves', 'Full sleeves', 'Other'];
const NECKS = ['Round neck', 'V-neck', 'Collar', 'Mandarin collar', 'Boat neck', 'Square neck', 'Keyhole neck', 'Halter neck', 'Other'];
const STYLES = ['Traditional', 'Contemporary', 'Fusion', 'Western', 'Other'];
const FITS = ['Slim fit', 'Regular fit', 'Relaxed fit', 'Oversized'];

const f = (key, label, type, extra) => ({ key, label, type, ai: false, ...extra });

// Fields every category has. `ai: true` means the AI may suggest the value from the photos.
// Fabric and care are NEVER filled by the AI: a photo cannot prove them.
const colour = f('colour', 'Colour', 'text', { ai: true, hint: 'Main colour, for example Maroon' });
const pattern = f('pattern', 'Pattern', 'select', { ai: true, options: PATTERNS });
const style = f('style', 'Style', 'select', { ai: true, options: STYLES });
const occasion = f('occasion', 'Occasion', 'select', { ai: true, options: OCCASIONS, hint: 'AI guess, please check' });
const sleeve = f('sleeve', 'Sleeve type', 'select', { ai: true, options: SLEEVES });
const neck = f('neck', 'Neckline', 'select', { ai: true, options: NECKS });
const details = f('design_details', 'Visible design details', 'longtext', { ai: true, hint: 'One per line, only what is visible' });
const fabric = f('fabric', 'Fabric', 'text', { hint: 'Only if you know it, for example from your supplier' });
const care = f('care', 'Care instructions', 'text', { hint: 'Only if you know them' });
const fit = f('fit', 'Fit', 'select', { ai: true, options: FITS });

export const CATEGORY_CONFIG = {
  kurtis: {
    label: 'Kurtis',
    defaultType: 'Kurti',
    fabricKeys: ['fabric'],
    fields: [
      f('product_type', 'Product type', 'select', { ai: true, options: ['Kurti'] }),
      f('subcategory', 'Subcategory', 'select', { ai: true, options: ['Straight', 'A-line', 'Anarkali', 'Flared', 'Asymmetric', 'Angrakha', 'Other'] }),
      colour, pattern, style, sleeve, neck,
      f('length', 'Length', 'select', { ai: true, options: ['Hip length', 'Knee length', 'Calf length', 'Ankle length'] }),
      f('pieces', 'Pieces shown in photos', 'select', { ai: true, options: ['Kurti only', 'Kurti with bottom', 'Kurti with dupatta', 'Kurti with bottom and dupatta'], hint: 'Confirm what is really included' }),
      occasion, details, fabric, care,
    ],
  },
  suits: {
    label: 'Suits',
    defaultType: 'Suit Set',
    fabricKeys: ['top_fabric'],
    fields: [
      f('product_type', 'Product type', 'select', { ai: true, options: ['Suit Set'] }),
      f('subcategory', 'Subcategory', 'select', { ai: true, options: ['Straight suit', 'Anarkali suit', 'Palazzo suit', 'Salwar suit', 'Patiala suit', 'Sharara suit', 'Other'] }),
      colour, pattern, style, sleeve, neck,
      f('pieces', 'Pieces shown in photos', 'select', { ai: true, options: ['Top and bottom', 'Top, bottom and dupatta', 'Top and dupatta', 'Other'], hint: 'Confirm what is really included' }),
      occasion, details,
      f('top_fabric', 'Top fabric', 'text', { hint: 'Only if you know it' }),
      f('bottom_fabric', 'Bottom fabric', 'text', { hint: 'Only if you know it' }),
      f('dupatta_fabric', 'Dupatta fabric', 'text', { hint: 'Only if you know it' }),
      care,
    ],
  },
  western_wear: {
    label: 'Western Wear',
    defaultType: '',
    fabricKeys: ['fabric'],
    fields: [
      f('product_type', 'Product type', 'select', { ai: true, options: ['Blazer', 'Jacket', 'Shrug', 'Sweater', 'Skirt', 'Shorts', 'Jumpsuit', 'Other'] }),
      f('subcategory', 'Subcategory', 'select', { ai: true, options: ['Cropped', 'Regular', 'Longline', 'Other'] }),
      colour, pattern, style, sleeve, neck, fit,
      f('closure', 'Closure', 'select', { ai: true, options: ['Button', 'Zip', 'Open front', 'Pull-on', 'Other'] }),
      occasion, details, fabric, care,
    ],
  },
  dresses: {
    label: 'Dresses',
    defaultType: 'Dress',
    fabricKeys: ['fabric'],
    fields: [
      f('product_type', 'Product type', 'select', { ai: true, options: ['Dress'] }),
      f('subcategory', 'Subcategory', 'select', { ai: true, options: ['A-line', 'Fit and flare', 'Bodycon', 'Maxi', 'Midi', 'Wrap', 'Shirt dress', 'Empire', 'Skater', 'Other'] }),
      colour, pattern, style, sleeve, neck,
      f('length', 'Length', 'select', { ai: true, options: ['Mini', 'Knee length', 'Midi', 'Maxi'] }),
      occasion, details, fabric, care,
    ],
  },
  coord_sets: {
    label: 'Co-ord Sets',
    defaultType: 'Co-ord Set',
    fabricKeys: ['fabric'],
    fields: [
      f('product_type', 'Product type', 'select', { ai: true, options: ['Co-ord Set'] }),
      f('subcategory', 'Subcategory', 'select', { ai: true, options: ['Top and pants', 'Top and skirt', 'Top and shorts', 'Shirt and pants', 'Kurta and pants', 'Other'] }),
      colour, pattern, style, sleeve, neck,
      f('top_type', 'Top type', 'text', { ai: true, hint: 'For example Crop top' }),
      f('bottom_type', 'Bottom type', 'text', { ai: true, hint: 'For example Straight pants' }),
      occasion, details, fabric, care,
    ],
  },
  tops_shirts: {
    label: 'Tops & Shirts',
    defaultType: '',
    fabricKeys: ['fabric'],
    fields: [
      f('product_type', 'Product type', 'select', { ai: true, options: ['Top', 'Shirt', 'T-shirt', 'Crop top', 'Tunic', 'Blouse', 'Other'] }),
      f('subcategory', 'Subcategory', 'select', { ai: true, options: ['Regular', 'Boxy', 'Peplum', 'Wrap', 'Ruffle', 'Other'] }),
      colour, pattern, style, sleeve, neck, fit,
      f('length', 'Length', 'select', { ai: true, options: ['Cropped', 'Regular', 'Longline'] }),
      occasion, details, fabric, care,
    ],
  },
  bottomwear: {
    label: 'Leggings & Bottomwear',
    defaultType: '',
    fabricKeys: ['fabric'],
    fields: [
      f('product_type', 'Product type', 'select', { ai: true, options: ['Leggings', 'Churidar', 'Palazzo', 'Trousers', 'Jeans', 'Jeggings', 'Pants', 'Skirt', 'Shorts', 'Other'] }),
      f('subcategory', 'Subcategory', 'select', { ai: true, options: ['Regular', 'Wide leg', 'Straight', 'Flared', 'Other'] }),
      colour, pattern, style, fit,
      f('length', 'Length', 'select', { ai: true, options: ['Ankle length', 'Full length', 'Cropped', 'Knee length'] }),
      f('waist', 'Waist type', 'select', { ai: true, options: ['Elasticated', 'Drawstring', 'Zip and button', 'Other'] }),
      occasion, details, fabric, care,
    ],
  },
};

export const CATEGORY_IDS = Object.keys(CATEGORY_CONFIG);

export function fieldsFor(category) {
  return CATEGORY_CONFIG[category] ? CATEGORY_CONFIG[category].fields : [];
}

// ---------------------------------------------------------------- helpers
const clean = (v) => (v === null || v === undefined ? '' : String(v).trim());
const isOther = (v) => ['', 'other'].includes(clean(v).toLowerCase());

function titleCase(s) {
  return clean(s).replace(/\s+/g, ' ').split(' ').map((w) => (w ? w[0].toUpperCase() + w.slice(1) : w)).join(' ');
}

function dedupeWords(parts) {
  const seen = new Set();
  const out = [];
  parts.join(' ').split(/\s+/).forEach((w) => {
    const k = w.toLowerCase();
    if (!w || seen.has(k)) return;
    seen.add(k);
    out.push(w);
  });
  return out.join(' ');
}

// "Free Size" becomes FS, "XXL" stays XXL, "30" stays 30.
export function sizeCode(size) {
  const s = clean(size).toUpperCase();
  if (s === 'FREE SIZE' || s === 'FREESIZE') return 'FS';
  return s.replace(/[^A-Z0-9]/g, '');
}

export function variantSku(productSku, size) {
  const code = sizeCode(size);
  return productSku && code ? productSku + '-' + code : null;
}

// ------------------------------------------------------------------ title
// attrs is a plain object: { colour: 'Maroon', ... }. Fabric appears only if you entered it.
export function buildTitle(category, attrs, maxLen) {
  const cfg = CATEGORY_CONFIG[category];
  if (!cfg) return '';
  const limit = maxLen || 100;
  const type = clean(attrs.product_type) || cfg.defaultType;
  if (!type) return '';
  const fabricVal = cfg.fabricKeys.map((k) => clean(attrs[k])).find((v) => v) || '';
  const pat = clean(attrs.pattern);
  const parts = {
    colour: titleCase(attrs.colour),
    pattern: isOther(pat) || pat.toLowerCase() === 'solid' ? '' : titleCase(pat),
    fabric: titleCase(fabricVal),
    sub: isOther(attrs.subcategory) ? '' : titleCase(attrs.subcategory),
    type: titleCase(type),
    tail: 'for Women',
  };
  const order = ['colour', 'pattern', 'fabric', 'sub', 'type', 'tail'];
  const build = () => dedupeWords(order.map((k) => parts[k]).filter(Boolean));
  // If too long, drop the least important parts first.
  for (const drop of ['tail', 'pattern', 'sub', 'fabric', 'colour']) {
    if (build().length <= limit) break;
    parts[drop] = '';
  }
  let t = build();
  if (t.length > limit) t = t.slice(0, limit).replace(/\s+\S*$/, '');
  return t;
}

// ------------------------------------------------------------ description
// Only uses values that exist. Fabric and care are mentioned only if you entered them.
export function buildDescription(category, attrs, sizes) {
  const cfg = CATEGORY_CONFIG[category];
  if (!cfg) return '';
  const type = (clean(attrs.product_type) || cfg.defaultType || cfg.label).toLowerCase();
  const col = clean(attrs.colour).toLowerCase();
  const pat = clean(attrs.pattern);
  const patWord = isOther(pat) ? '' : pat.toLowerCase() === 'solid' ? 'solid' : pat.toLowerCase();
  const sub = isOther(attrs.subcategory) ? '' : clean(attrs.subcategory);
  const lead = [col, patWord, sub, type].filter(Boolean).join(' ');
  const withs = [];
  if (!isOther(attrs.neck)) withs.push(clean(attrs.neck).toLowerCase());
  if (!isOther(attrs.sleeve)) withs.push(clean(attrs.sleeve).toLowerCase());
  let overview = 'A ' + lead;
  if (withs.length) overview += ' with ' + withs.join(' and ');
  overview += '.';
  overview = overview.replace(/^A ([aeiou])/i, 'An $1');
  const lines = [overview];

  const detailLines = clean(attrs.design_details).split('\n').map((s) => s.trim()).filter(Boolean);
  if (detailLines.length) {
    lines.push('', 'Design details:');
    detailLines.forEach((d) => lines.push('- ' + d));
  }

  const spec = [];
  const add = (label, v) => { if (!isOther(v)) spec.push('- ' + label + ': ' + clean(v)); };
  add('Colour', attrs.colour);
  add('Pattern', attrs.pattern);
  add('Style', attrs.style);
  add('Occasion', attrs.occasion);
  add('Sleeve', attrs.sleeve);
  add('Neckline', attrs.neck);
  add('Length', attrs.length);
  add('Fit', attrs.fit);
  add('Closure', attrs.closure);
  add('Waist', attrs.waist);
  add('Pieces', attrs.pieces);
  add('Top', attrs.top_type);
  add('Bottom', attrs.bottom_type);
  add('Fabric', attrs.fabric);
  add('Top fabric', attrs.top_fabric);
  add('Bottom fabric', attrs.bottom_fabric);
  add('Dupatta fabric', attrs.dupatta_fabric);
  add('Care', attrs.care);
  if (spec.length) lines.push('', 'Product details:', ...spec);

  if (sizes && sizes.length) lines.push('', 'Available sizes: ' + sizes.join(', '));
  return lines.join('\n');
}

// ------------------------------------------------------ missing information
// attrRows: { key: { value, source, confirmed } }. Returns [{ level: 'block' | 'warn', text }].
export function missingInfo({ product, attrRows, variants, pricing, hasProcessedImage }) {
  const out = [];
  const block = (text) => out.push({ level: 'block', text });
  const warn = (text) => out.push({ level: 'warn', text });
  const val = (k) => clean(attrRows[k] && attrRows[k].value);
  const cfg = CATEGORY_CONFIG[product.category];

  if (!cfg) block('Choose a category.');
  if (!hasProcessedImage) block('No edited photo yet. Process the photos first.');
  if (!clean(product.title)) block('Title is empty.');
  if (!clean(product.description)) block('Description is empty.');
  if (!val('colour')) block('Colour is missing.');
  if (cfg && !val('product_type') && !cfg.defaultType) block('Product type is missing.');
  if (!variants.length) block('Choose at least one size that you really have.');
  variants.forEach((v) => { if (!(Number(v.stock) > 0)) warn('Stock for size ' + v.size + ' is 0.'); });
  if (!clean(product.sku)) block('SKU has not been generated yet.');
  if (!(Number(pricing.mrp) > 0)) block('MRP is missing.');
  if (!(Number(pricing.selling_price) > 0)) block('Selling price is missing.');
  if (Number(pricing.mrp) > 0 && Number(pricing.selling_price) > Number(pricing.mrp)) block('Selling price is higher than MRP.');
  if (!clean(product.hsn_code)) block('HSN code is missing. Enter it yourself; it is never guessed.');
  if (product.gst_percent === null || product.gst_percent === undefined || product.gst_percent === '') block('GST percent is missing. Enter it yourself; it is never guessed.');
  if (cfg && cfg.fabricKeys.every((k) => !val(k))) warn('Fabric is not entered. Catalogs often ask for it; leave it empty if you do not know it.');
  const unconfirmed = Object.values(attrRows).filter((r) => r && r.source === 'ai' && !r.confirmed && clean(r.value)).length;
  if (unconfirmed) block(unconfirmed + ' AI suggestion(s) are not confirmed yet.');
  if (product.ai_category && product.ai_category !== product.category && !product.category_confirmed) {
    block('AI thinks this is in a different category. Choose which is right.');
  }
  Object.entries(attrRows).forEach(([k, r]) => {
    if (r && r.source === 'ai' && Number(r.confidence) < 0.6 && clean(r.value)) warn('Low confidence for ' + k + '. Please check it.');
  });
  return out;
}
