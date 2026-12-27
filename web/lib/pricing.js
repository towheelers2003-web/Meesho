// Price suggestions from the numbers YOU enter. Fees and taxes are never assumed.

const num = (v) => (v === '' || v === null || v === undefined || Number.isNaN(Number(v)) ? null : Number(v));

export function suggestPrice({ purchase, packaging, profitType, profitValue, feePercent, feeFixed }) {
  const missing = [];
  const p = num(purchase);
  const profit = num(profitValue);
  if (p === null) missing.push('purchase cost');
  if (profit === null || !profitType) missing.push('desired profit');
  if (missing.length) return { ok: false, missing };

  const pack = num(packaging) || 0;
  const fp = num(feePercent) || 0;
  const ff = num(feeFixed) || 0;
  if (fp >= 100) return { ok: false, missing: [], error: 'Marketplace charge percent must be below 100.' };

  const base = p + pack;
  const profitAmount = profitType === 'percent' ? (base * profit) / 100 : profit;
  const exact = (base + profitAmount + ff) / (1 - fp / 100);
  const suggested = Math.ceil(exact - 1e-9);
  const notes = [];
  if (num(feePercent) === null && num(feeFixed) === null) {
    notes.push('No marketplace charges were entered, so none are included.');
  }
  return { ok: true, base, profitAmount, exact, suggested, notes };
}

// What you really earn at the selling price you chose.
export function checkPrice({ mrp, selling, purchase, packaging, feePercent, feeFixed }) {
  const s = num(selling);
  const m = num(mrp);
  const warnings = [];
  if (s === null || s <= 0) return { ok: false, warnings: ['Enter a selling price.'] };
  const base = (num(purchase) || 0) + (num(packaging) || 0);
  const fees = (s * (num(feePercent) || 0)) / 100 + (num(feeFixed) || 0);
  const profit = s - fees - base;
  if (m !== null && s > m) warnings.push('Selling price is higher than MRP.');
  if (profit < 0) warnings.push('You would lose money at this price.');
  const discount = m && m > 0 ? Math.round(((m - s) / m) * 100) : null;
  return { ok: true, fees, profit, discount, warnings };
}
