import { describe, expect, it } from "vitest";
import { centredBox, clampBox, hexColour, inkBounds, outName, pdfPlacement, shortDate, whiteToTransparent } from "@/lib/sign";
import { boxFrom, parseAreas } from "@/components/RedactEditor";

// Where the image's corners end up on screen, for a page shown with its /Rotate applied.
// PDF space: origin bottom-left. Screen: fractions of the shown page from the top-left.
function shownCorners(p: ReturnType<typeof pdfPlacement>, page: { width: number; height: number; rotation: number }) {
  const r = (p.rotate * Math.PI) / 180;
  const corner = (u: number, v: number) => ({ x: p.x + u * Math.cos(r) - v * Math.sin(r), y: p.y + u * Math.sin(r) + v * Math.cos(r) });
  const pts = [corner(0, 0), corner(p.width, 0), corner(0, p.height), corner(p.width, p.height)];
  const { width: w, height: h, rotation } = page;
  const toScreen = ({ x, y }: { x: number; y: number }) =>
    rotation === 90 ? { X: y / h, Y: x / w } :
    rotation === 180 ? { X: (w - x) / w, Y: y / h } :
    rotation === 270 ? { X: (h - y) / h, Y: (w - x) / w } :
    { X: x / w, Y: (h - y) / h };
  const s = pts.map(toScreen);
  const xs = s.map((q) => q.X), ys = s.map((q) => q.Y);
  return { x: Math.min(...xs), y: Math.min(...ys), w: Math.max(...xs) - Math.min(...xs), h: Math.max(...ys) - Math.min(...ys), first: s[0] };
}

describe("pdfPlacement", () => {
  const box = { x: 0.1, y: 0.2, w: 0.3, h: 0.1 };
  for (const rotation of [0, 90, 180, 270]) {
    it(`puts the picture where it was placed on a page turned ${rotation}°`, () => {
      const page = { x: 0, y: 0, width: 600, height: 800, rotation };
      const p = pdfPlacement(box, page);
      const got = shownCorners(p, page);
      expect(got.x).toBeCloseTo(box.x, 6); expect(got.y).toBeCloseTo(box.y, 6);
      expect(got.w).toBeCloseTo(box.w, 6); expect(got.h).toBeCloseTo(box.h, 6);
      // the picture's bottom-left corner is the bottom-left on screen too, so it reads upright
      expect(got.first.X).toBeCloseTo(box.x, 6); expect(got.first.Y).toBeCloseTo(box.y + box.h, 6);
    });
  }
  it("adds the crop box origin", () => {
    const p = pdfPlacement({ x: 0, y: 0, w: 1, h: 1 }, { x: 10, y: 20, width: 100, height: 200, rotation: 0 });
    expect(p).toEqual({ x: 10, y: 20, width: 100, height: 200, rotate: 0 });
  });
});

describe("pictures", () => {
  it("finds the drawn part of a picture", () => {
    const w = 10, h = 6, d = new Uint8ClampedArray(w * h * 4);
    d[(2 * w + 3) * 4 + 3] = 255; d[(4 * w + 7) * 4 + 3] = 255;
    expect(inkBounds(d, w, h)).toEqual({ x: 3, y: 2, w: 5, h: 3 });
    expect(inkBounds(new Uint8ClampedArray(16), 2, 2)).toBeNull();
  });
  it("makes white paper see-through and keeps the ink", () => {
    const d = new Uint8ClampedArray([255, 255, 255, 255, 20, 20, 60, 255, 222, 222, 222, 255]);
    whiteToTransparent(d);
    expect(d[3]).toBe(0);
    expect(d[7]).toBe(255);
    expect(d[11]).toBeGreaterThan(0); expect(d[11]).toBeLessThan(255);
  });
});

describe("boxes", () => {
  it("keeps a box on the page", () => {
    expect(clampBox({ x: 0.9, y: -0.2, w: 0.3, h: 0.1 })).toEqual({ x: 0.7, y: 0, w: 0.3, h: 0.1 });
    const c = centredBox(0.4, 4, 0.75);
    expect(c.x).toBeCloseTo(0.3); expect(c.h).toBeCloseTo(0.075);
  });
  it("turns a drag in any direction into a redaction box and ignores clicks", () => {
    expect(boxFrom(2, 0.5, 0.6, 0.2, 0.1)).toEqual({ page: 2, x: 0.2, y: 0.1, w: 0.3, h: 0.5 });
    expect(boxFrom(1, 0.5, 0.5, 0.501, 0.5)).toBeNull();
    expect(boxFrom(1, -0.2, 0.9, 0.3, 1.4)).toEqual({ page: 1, x: 0, y: 0.9, w: 0.3, h: 0.1 });
    expect(parseAreas("")).toEqual([]);
    expect(parseAreas("not json")).toEqual([]);
    expect(parseAreas('[{"page":1,"x":0,"y":0,"w":1,"h":1}]')).toHaveLength(1);
  });
});

describe("small helpers", () => {
  it("formats dates and names like the server tools", () => {
    expect(shortDate(new Date(2026, 11, 3))).toBe("03 Dec 2026");
    expect(outName("Lease deed.final.pdf", "signed", "pdf")).toBe("Lease deed.final-signed.pdf");
    expect(outName(".pdf", "signed", "pdf")).toBe("file-signed.pdf");
    expect(hexColour("#1E90ff")).toEqual([30, 144, 255]);
    expect(hexColour("#abc")).toEqual([170, 187, 204]);
    expect(hexColour("red")).toBeNull();
  });
});
