// GST helpers for paid plans. Same state list, GSTIN check and sums as backend/app/services/gst.py.

export const GST_STATES: [string, string][] = [
  ["01", "Jammu and Kashmir"], ["02", "Himachal Pradesh"], ["03", "Punjab"], ["04", "Chandigarh"], ["05", "Uttarakhand"],
  ["06", "Haryana"], ["07", "Delhi"], ["08", "Rajasthan"], ["09", "Uttar Pradesh"], ["10", "Bihar"], ["11", "Sikkim"],
  ["12", "Arunachal Pradesh"], ["13", "Nagaland"], ["14", "Manipur"], ["15", "Mizoram"], ["16", "Tripura"], ["17", "Meghalaya"],
  ["18", "Assam"], ["19", "West Bengal"], ["20", "Jharkhand"], ["21", "Odisha"], ["22", "Chhattisgarh"], ["23", "Madhya Pradesh"],
  ["24", "Gujarat"], ["26", "Dadra and Nagar Haveli and Daman and Diu"], ["27", "Maharashtra"], ["29", "Karnataka"], ["30", "Goa"],
  ["31", "Lakshadweep"], ["32", "Kerala"], ["33", "Tamil Nadu"], ["34", "Puducherry"], ["35", "Andaman and Nicobar Islands"],
  ["36", "Telangana"], ["37", "Andhra Pradesh"], ["38", "Ladakh"], ["97", "Other Territory"],
];
const STATE = new Map(GST_STATES);
const CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";

export type TaxSettings = { gst_registered: boolean; gstin: string; state_code: string; sac_code: string; gst_rate_percent: number; prices_include_gst: boolean; invoice_prefix?: string };
/** What the public pricing endpoint says about GST. */
export type PublicTax = { gst: boolean; rate: number; inclusive: boolean };

export function gstinCheckChar(first14: string): string {
  let total = 0;
  for (let i = 0; i < first14.length; i++) {
    const p = CHARS.indexOf(first14[i]) * (i % 2 ? 2 : 1);
    total += Math.floor(p / 36) + (p % 36);
  }
  return CHARS[(36 - (total % 36)) % 36];
}

/** null when well formed, otherwise what's wrong (same wording as the server). */
export function gstinProblem(gstin: string): string | null {
  const g = gstin.trim().toUpperCase();
  if (g.length !== 15 || ![...g].every((c) => CHARS.includes(c))) return "A GSTIN is 15 letters and digits, e.g. 29ABCDE1234F1ZW.";
  if (!STATE.has(g.slice(0, 2))) return "The first two digits of a GSTIN are a state code; these don't match any state.";
  if (!/^[A-Z]{5}\d{4}[A-Z]$/.test(g.slice(2, 12))) return "Characters 3 to 12 of a GSTIN are the PAN (5 letters, 4 digits, 1 letter).";
  if (g[13] !== "Z") return "The 14th character of a GSTIN is always Z.";
  if (gstinCheckChar(g.slice(0, 14)) !== g[14]) return "The last character (check digit) doesn't match: please check for a typing mistake.";
  return null;
}

export const stateName = (code: string) => STATE.get(code) ?? "";

/** Price in paise → taxable value, GST and total (GST to the nearest paisa, halves up). */
export function gstSplit(price: number, rate: number, inclusive: boolean): { base: number; gst: number; total: number } {
  if (inclusive) {
    const base = Math.floor((price * 200 + (100 + rate)) / (2 * (100 + rate)));
    return { base, gst: price - base, total: price };
  }
  const gst = Math.floor((price * rate * 2 + 100) / 200);
  return { base: price, gst, total: price + gst };
}

/** What the customer pays for a listed price under these tax settings. */
export function amountDue(price: number, tax: PublicTax | null | undefined): number {
  return tax?.gst ? gstSplit(price, tax.rate, tax.inclusive).total : price;
}

export function toPublic(t: TaxSettings | null | undefined): PublicTax {
  return t?.gst_registered ? { gst: true, rate: t.gst_rate_percent, inclusive: t.prices_include_gst } : { gst: false, rate: 0, inclusive: true };
}
