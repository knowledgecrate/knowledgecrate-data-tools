// Photo & signature resizer for exam forms: starting values that follow "What are you uploading?".
export const EXAM_TOOL = "exam-photo-signature";

export const KIND_DEFAULTS: Record<string, Record<string, number>> = {
  signature: { width_mm: 60, height_mm: 20, min_kb: 10, max_kb: 20 },
  photo: { width_mm: 35, height_mm: 45, min_kb: 20, max_kb: 50 },
};

export const WIDE_PHOTO_WARNING =
  "This is a wide shape and may cut off the face. Exam photos are usually taller than wide.";

/** New options after "kind" changes: each size field takes the new kind's starting value unless the user typed it. */
export function changeKind(opts: Record<string, unknown>, kind: string, typed: ReadonlySet<string>): Record<string, unknown> {
  const next: Record<string, unknown> = { ...opts, kind };
  for (const [k, v] of Object.entries(KIND_DEFAULTS[kind] ?? {})) if (!typed.has(k)) next[k] = v;
  return next;
}

/** Fields the user changed away from the current kind's starting values (for forms that don't track typing). */
export function changedFromDefaults(opts: Record<string, unknown>): Set<string> {
  const d = KIND_DEFAULTS[String(opts.kind)] ?? {};
  return new Set(Object.keys(d).filter((k) => Number(opts[k]) !== d[k]));
}

/** The warning to show before processing, or null. */
export function wideWarning(opts: Record<string, unknown>): string | null {
  return opts.kind === "photo" && Number(opts.width_mm) > Number(opts.height_mm) ? WIDE_PHOTO_WARNING : null;
}

/** Width ÷ height of the photo, for the crop box; null when the size isn't usable yet. */
export function photoRatio(opts: Record<string, unknown>): number | null {
  const w = Number(opts.width_mm), h = Number(opts.height_mm);
  return w > 0 && h > 0 ? w / h : null;
}

type Box = { l: number; t: number; w: number; h: number };

/** The largest box of this ratio around a centre point that fits inside the image, no larger than `limit` high. */
export function fitBox(img: { w: number; h: number }, ratio: number, cx = img.w / 2, cy = img.h / 2, limit = Infinity): Box {
  let h = Math.min(img.h, limit, img.w / ratio);
  let w = h * ratio;
  if (w > img.w) { w = img.w; h = w / ratio; }
  const l = Math.min(Math.max(cx - w / 2, 0), img.w - w);
  const t = Math.min(Math.max(cy - h / 2, 0), img.h - h);
  return { l: Math.round(l), t: Math.round(t), w: Math.max(1, Math.round(w)), h: Math.max(1, Math.round(h)) };
}
