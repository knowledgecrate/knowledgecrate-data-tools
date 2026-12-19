// Pure helpers for plans: prices are stored in paise (INR), limits as numbers.
import type { PlanLimits } from "@/lib/types";

export function rupees(paise: number | null | undefined): string {
  if (paise == null) return "—";
  const r = paise / 100;
  return "₹" + (Number.isInteger(r) ? r.toLocaleString("en-IN") : r.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 }));
}

/** "₹999" → 99900; accepts "999", "₹ 1,499.50"; null for blank; NaN for junk. */
export function toPaise(text: string): number | null {
  const t = text.replace(/[₹,\s]/g, "");
  if (!t) return null;
  if (!/^\d+(\.\d{1,2})?$/.test(t)) return NaN;
  return Math.round(Number(t) * 100);
}

export function duration(minutes: number): string {
  if (minutes % 1440 === 0) return `${minutes / 1440} day${minutes === 1440 ? "" : "s"}`;
  if (minutes % 60 === 0) return `${minutes / 60} hour${minutes === 60 ? "" : "s"}`;
  return `${minutes} minutes`;
}

/** Yearly price as months free compared with paying monthly, e.g. 2 for ₹999 vs ₹99. */
export function monthsFree(month: number | null, year: number | null): number {
  if (!month || !year) return 0;
  return Math.max(0, Math.floor((month * 12 - year) / month));
}

export const LIMIT_ROWS: { key: keyof PlanLimits; label: string; show: (v: number | boolean) => string }[] = [
  { key: "daily_jobs", label: "File jobs per day", show: (v) => String(v) },
  { key: "max_upload_mb", label: "Largest upload", show: (v) => `${v} MB` },
  { key: "max_files_per_job", label: "Files per job", show: (v) => String(v) },
  { key: "retention_minutes", label: "Results kept for", show: (v) => duration(Number(v)) },
  { key: "ocr_max_pages", label: "OCR pages per file", show: (v) => String(v) },
  { key: "priority", label: "Priority processing", show: (v) => (v ? "Yes" : "—") },
  { key: "api_daily_jobs", label: "API jobs per day", show: (v) => (Number(v) > 0 ? String(v) : "—") },
];
