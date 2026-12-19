import { describe, expect, it } from "vitest";
import { formatPages, formatRotations, moveItem, parsePages, parseRotations } from "@/lib/pages";
import { resizeResult } from "@/components/ImageEditor";

describe("page lists", () => {
  it("parses ranges and rejects bad or out-of-range input", () => {
    expect(parsePages("1-3, 5", 6)).toEqual([1, 2, 3, 5]);
    expect(parsePages("3,1,2", 3)).toEqual([3, 1, 2]);
    expect(parsePages("0", 3)).toBeNull();
    expect(parsePages("4", 3)).toBeNull();
    expect(parsePages("3-1", 3)).toBeNull();
    expect(parsePages("1;2", 3)).toBeNull();
    expect(parsePages("", 3)).toBeNull();
  });
  it("formats only ascending runs, preserving order", () => {
    expect(formatPages([1, 2, 3, 5, 9, 8])).toBe("1-3,5,9,8");
    expect(formatPages([1, 2])).toBe("1,2");
    expect(formatPages([])).toBe("");
    for (const list of [[4, 5, 6, 1, 2, 3], [2, 1], [7]]) expect(parsePages(formatPages(list), 9)).toEqual(list);
  });
  it("round-trips per-page rotations and drops full turns", () => {
    expect(parseRotations("1:90, 3:180,9:90,2:45", 5)).toEqual({ 1: 90, 3: 180 });
    expect(formatRotations({ 3: 270, 1: 90, 2: 0, 4: 360 })).toBe("1:90,3:270");
  });
  it("moves items", () => {
    expect(moveItem([1, 2, 3, 4], 0, 2)).toEqual([2, 3, 1, 4]);
    expect(moveItem([1, 2, 3, 4], 3, 0)).toEqual([4, 1, 2, 3]);
  });
});

describe("resize preview matches the server rules", () => {
  const s = { w: 1000, h: 500 };
  it("handles percent, single dimension and boxes", () => {
    expect(resizeResult(s, { percent: 33 })).toEqual({ w: 330, h: 165 });
    expect(resizeResult(s, { width: 200, keep_ratio: false })).toEqual({ w: 200, h: 100 });
    expect(resizeResult(s, { width: 200, height: 200, keep_ratio: true })).toEqual({ w: 200, h: 100 });
    expect(resizeResult(s, { width: 200, height: 200, keep_ratio: false })).toEqual({ w: 200, h: 200 });
    expect(resizeResult(s, {})).toBeNull();
  });
});
