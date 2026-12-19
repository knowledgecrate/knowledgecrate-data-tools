// Shipping volume: CBM (cubic metres), CFT (cubic feet) and volumetric weight for cartons.
export type DimUnit = "cm" | "mm" | "m" | "in" | "ft";
export type Carton = { l: number; w: number; h: number; qty: number; kg?: number };

const TO_M: Record<DimUnit, number> = { mm: 0.001, cm: 0.01, m: 1, in: 0.0254, ft: 0.3048 };
export const CFT_PER_CBM = 35.3146667215;

export function cartonCbm(c: Carton, unit: DimUnit): number {
  const k = TO_M[unit];
  if (![c.l, c.w, c.h, c.qty].every((x) => Number.isFinite(x) && x >= 0)) return 0;
  return c.l * k * (c.w * k) * (c.h * k) * c.qty;
}

export type Totals = { cbm: number; cft: number; qty: number; grossKg: number; volKg: number; chargeableKg: number };

/** divisor: cm³ per kg (air freight usually 6000, couriers often 5000). */
export function totals(rows: Carton[], unit: DimUnit, divisor: number): Totals {
  let cbm = 0, qty = 0, grossKg = 0;
  for (const r of rows) {
    cbm += cartonCbm(r, unit);
    qty += Number.isFinite(r.qty) ? r.qty : 0;
    grossKg += (r.kg && Number.isFinite(r.kg) ? r.kg : 0) * (Number.isFinite(r.qty) ? r.qty : 0);
  }
  const volKg = divisor > 0 ? (cbm * 1e6) / divisor : 0;
  return { cbm, cft: cbm * CFT_PER_CBM, qty, grossKg, volKg, chargeableKg: Math.max(volKg, grossKg) };
}

// Standard container capacities (usable CBM is a typical loading figure, not a guarantee).
export const CONTAINERS = [
  { id: "20", label: "20 ft standard", cbm: 33.2, usable: 28 },
  { id: "40", label: "40 ft standard", cbm: 67.7, usable: 58 },
  { id: "40hc", label: "40 ft high cube", cbm: 76.4, usable: 68 },
];
