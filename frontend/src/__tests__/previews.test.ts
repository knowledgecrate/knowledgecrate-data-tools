import { describe, expect, it } from "vitest";
import { sizeChange } from "@/components/ResultPreview";
import { canPreview } from "@/components/FilePreview";
import { pageEditorFor, showIfMatches } from "@/tools/JobTool";
import catalogue from "@/catalogue.json";

type T = { slug: string; max_files: number; extensions: string[]; options: { name: string; show_if?: { option: string; value: string } }[] };
const tools = (catalogue as unknown as { tools: T[] }).tools;
const tool = (slug: string) => tools.find((t) => t.slug === slug)!;

describe("previews", () => {
  it("summarises size changes", () => {
    expect(sizeChange(4 * 1048576, 1048576)).toMatch(/→ .*75% smaller$/);
    expect(sizeChange(1000, 1500)).toMatch(/50% larger$/);
    expect(sizeChange(1000, 1000)).toMatch(/about the same size$/);
    expect(sizeChange(0, 10)).toBeNull();
  });
  it("previews pages for every single-PDF tool except unlock", () => {
    expect(pageEditorFor(tool("compress-pdf"))?.mode).toBe("view");
    expect(pageEditorFor(tool("ocr-pdf"))?.mode).toBe("view");
    expect(pageEditorFor(tool("rotate-pdf"))?.mode).toBe("rotate");
    expect(pageEditorFor(tool("unlock-pdf"))).toBeUndefined();
    expect(pageEditorFor(tool("redact-pdf"))).toBeUndefined(); // draws boxes in its own editor
    expect(pageEditorFor(tool("merge-pdf"))).toBeUndefined(); // multi-file: per-file preview button instead
    expect(pageEditorFor(tool("compress-pdf"))).toBe(pageEditorFor(tool("ocr-pdf"))); // stable object (effect dependency)
  });
  it("knows which files can be previewed", () => {
    expect(canPreview({ name: "a.PDF", type: "" })).toBe(true);
    expect(canPreview({ name: "x.jpg", type: "image/jpeg" })).toBe(true);
    expect(canPreview({ name: "a.zip", type: "application/zip" })).toBe(false);
  });
  it("shows the target size field only for the target mode", () => {
    expect(tool("compress-pdf").options.find((o) => o.name === "target_kb")?.show_if).toEqual({ option: "level", value: "target" });
  });
  it("evaluates show_if, including negation", () => {
    const eng = tool("ocr-pdf").options.find((o) => o.name === "with_english")!;
    expect(showIfMatches(eng, { language: "eng" })).toBe(false);
    expect(showIfMatches(eng, { language: "hin" })).toBe(true);
    expect(showIfMatches({}, {})).toBe(true);
  });
});

import { deletedAfter, duration, keptFor, monthsFree, rupees, toPaise } from "@/lib/plans";
describe("plan helpers", () => {
  it("formats and parses rupees", () => {
    expect(rupees(9900)).toBe("₹99");
    expect(rupees(149950)).toBe("₹1,499.50");
    expect(rupees(null)).toBe("—");
    expect(toPaise("999")).toBe(99900);
    expect(toPaise("₹ 1,499.50")).toBe(149950);
    expect(toPaise("")).toBeNull();
    expect(toPaise("abc")).toBeNaN();
    expect(toPaise("1.234")).toBeNaN();
  });
  it("says how long results are kept", () => {
    expect([keptFor(60), keptFor(1440), keptFor(90), keptFor(2880), keptFor(10080)]).toEqual(["60 minutes", "24 hours", "90 minutes", "48 hours", "7 days"]);
    expect(deletedAfter(60, 1440)).toBe("after 60 minutes, or after 24 hours on Pro");
    expect(deletedAfter(60, null)).toBe("after 60 minutes");
  });
  it("describes durations and yearly savings", () => {
    expect(duration(60)).toBe("1 hour");
    expect(duration(1440)).toBe("1 day");
    expect(duration(2880)).toBe("2 days");
    expect(duration(45)).toBe("45 minutes");
    expect(monthsFree(9900, 99900)).toBe(1);
    expect(monthsFree(9900, 79900)).toBe(3);
    expect(monthsFree(null, 99900)).toBe(0);
  });
});
