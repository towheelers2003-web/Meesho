export const CATEGORIES = [
  { id: 'kurtis', label: 'Kurtis' },
  { id: 'suits', label: 'Suits' },
  { id: 'western_wear', label: 'Western Wear' },
  { id: 'dresses', label: 'Dresses' },
  { id: 'coord_sets', label: 'Co-ord Sets' },
  { id: 'tops_shirts', label: 'Tops & Shirts' },
  { id: 'bottomwear', label: 'Leggings & Bottomwear' },
];

export const VIEWS = [
  { id: 'front', label: 'Front' },
  { id: 'back', label: 'Back' },
  { id: 'detail', label: 'Close-up detail' },
  { id: 'other', label: 'Other angle' },
];

export function categoryLabel(id) {
  const c = CATEGORIES.find((x) => x.id === id);
  return c ? c.label : 'No category';
}
