import { describe, expect, it } from "vitest";
import { KIND_DEFAULTS, WIDE_PHOTO_WARNING, changeKind, changedFromDefaults, fitBox, photoRatio, wideWarning } from "@/lib/examPhoto";
import { lockedResize } from "@/components/ImageEditor";
import catalogue from "@/catalogue.json";

type O = { name: string; default?: unknown; hidden?: boolean };
type T = { slug: string; options: O[] };
const exam = (catalogue as unknown as { tools: T[] }).tools.find((t) => t.slug === "exam-photo-signature")!;
const start = Object.fromEntries(exam.options.map((o) => [o.name, o.default]));
type P = { slug: string; defaults: Record<string, unknown> };
const ssc = (catalogue as unknown as { presets: P[] }).presets.find((p) => p.slug === "ssc-signature-resize")!;

describe("exam photo and signature", () => {
  it("starts as a signature with the signature sizes", () => {
    expect(start.kind).toBe("signature");
    for (const [k, v] of Object.entries(KIND_DEFAULTS.signature)) expect(start[k]).toBe(v);
  });
  it("switching kind changes the sizes and switching back restores them", () => {
    const photo = changeKind(start, "photo", new Set());
    expect(photo).toMatchObject({ kind: "photo", width_mm: 35, height_mm: 45, min_kb: 20, max_kb: 50 });
    expect(changeKind(photo, "signature", new Set())).toMatchObject({ kind: "signature", width_mm: 60, height_mm: 20, min_kb: 10, max_kb: 20 });
  });
  it("keeps values the user typed", () => {
    const typed = new Set(["width_mm", "max_kb"]);
    const photo = changeKind({ ...start, width_mm: 40, max_kb: 30 }, "photo", typed);
    expect(photo).toMatchObject({ kind: "photo", width_mm: 40, height_mm: 45, min_kb: 20, max_kb: 30 });
    expect(changeKind(photo, "signature", typed)).toMatchObject({ width_mm: 40, height_mm: 20, min_kb: 10, max_kb: 30 });
    // workflows, which don't track typing, treat a value that differs from the current kind's default as typed
    expect([...changedFromDefaults({ ...start, height_mm: 25 })]).toEqual(["height_mm"]);
  });
  it("leaves the SSC signature preset as it is", () => {
    expect(ssc.defaults).toMatchObject({ kind: "signature", width_mm: 60, height_mm: 20, min_kb: 10, max_kb: 20 });
  });
  it("hides the crop box fields from the form", () => {
    expect(exam.options.filter((o) => o.name.startsWith("crop_")).every((o) => o.hidden && o.default === 0)).toBe(true);
  });
  it("warns only for a wide photo", () => {
    expect(wideWarning({ kind: "photo", width_mm: 60, height_mm: 20 })).toBe(WIDE_PHOTO_WARNING);
    expect(wideWarning({ kind: "photo", width_mm: 35, height_mm: 45 })).toBeNull();
    expect(wideWarning({ kind: "photo", width_mm: 40, height_mm: 40 })).toBeNull();
    expect(wideWarning({ kind: "signature", width_mm: 60, height_mm: 20 })).toBeNull();
  });
  it("places the crop box in the photo's shape", () => {
    expect(photoRatio({ width_mm: 35, height_mm: 45 })).toBeCloseTo(35 / 45);
    expect(fitBox({ w: 1000, h: 1000 }, 35 / 45)).toEqual({ l: 111, t: 0, w: 778, h: 1000 });
    expect(fitBox({ w: 2000, h: 500 }, 2)).toEqual({ l: 500, t: 0, w: 1000, h: 500 });
  });
  it("resizes from a corner keeping the shape and staying inside the picture", () => {
    const img = { w: 1000, h: 1000 }, box = { l: 100, t: 100, w: 350, h: 450 }, r = 35 / 45;
    const a = lockedResize(box, "se", 70, 0, r, img);
    expect(a.l).toBe(100); expect(a.t).toBe(100); expect(a.w).toBeCloseTo(420); expect(a.w / a.h).toBeCloseTo(r);
    const b = lockedResize(box, "nw", -500, -500, r, img); // pulled far past the top-left corner
    expect(b.l).toBeGreaterThanOrEqual(0); expect(b.t).toBeCloseTo(0); expect(b.l + b.w).toBeCloseTo(450); expect(b.t + b.h).toBeCloseTo(550);
    expect(b.w / b.h).toBeCloseTo(r);
    const c = lockedResize(box, "se", -2000, -2000, r, img); // pulled past the opposite corner: stays a usable size
    expect(c.l).toBe(100); expect(c.t).toBe(100); expect(c.w).toBeCloseTo(1000 * r * 0.15); expect(c.w / c.h).toBeCloseTo(r);
  });
});
