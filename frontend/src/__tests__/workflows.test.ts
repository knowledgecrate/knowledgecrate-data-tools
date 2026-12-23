import { describe, expect, it } from "vitest";
import catalogueJson from "../catalogue.json";
import type { Catalogue, ToolInfo } from "@/lib/types";
import { canFollow, canFollowCheck, checkAccept, checkCanFollow, checkWords, firstBreak, needsBatch, STARTERS, stepFields, stepOptions, stepTools, unitsFor } from "@/lib/workflows";

const cat = catalogueJson as Catalogue;
const by = new Map(cat.tools.map((t) => [t.slug, t]));
const T = (slug: string) => by.get(slug) as ToolInfo;

describe("workflow steps", () => {
  it("offers only job tools the server can chain", () => {
    const slugs = stepTools(cat).map((t) => t.slug);
    expect(slugs).toContain("watermark-pdf");
    expect(slugs).not.toContain("insert-pages");
    expect(slugs).not.toContain("weblink-to-pdf");
    expect(slugs).not.toContain("qr-code-generator");
  });

  it("checks what each step can take", () => {
    expect(canFollow(undefined, T("compress-pdf"))).toBe(true);
    expect(canFollow(T("compress-pdf"), T("watermark-pdf"))).toBe(true);
    expect(canFollow(T("pdf-to-text"), T("watermark-pdf"))).toBe(false);
    expect(canFollow(T("word-to-pdf"), T("merge-pdf"))).toBe(true);
    expect(canFollow(T("resize-image"), T("images-to-pdf"))).toBe(true);
    expect(canFollow(T("extract-zip"), T("compress-pdf"))).toBe(true); // archives can hold anything
    expect(canFollow(T("resize-image"), T("watermark-pdf"))).toBe(false); // its image input is only for a logo
    expect(T("watermark-pdf").workflow?.extensions).toEqual([".pdf"]);
    expect(firstBreak([T("compress-pdf"), T("pdf-to-text"), T("watermark-pdf")])).toBe(2);
    expect(firstBreak([T("compress-pdf"), undefined])).toBe(1);
  });

  it("counts one job per file only when the first step goes file by file", () => {
    expect(unitsFor(T("compress-pdf"), 4)).toBe(4);
    expect(unitsFor(T("merge-pdf"), 4)).toBe(1);
    expect(unitsFor(T("images-to-pdf"), 6)).toBe(1);
    expect(needsBatch([T("word-to-pdf"), T("merge-pdf")])).toBe(true);
    expect(needsBatch([T("merge-pdf"), T("compress-pdf")])).toBe(false);
  });

  it("hides the watermark's image mode and fills defaults", () => {
    expect(stepFields(T("watermark-pdf")).map((o) => o.name)).not.toContain("kind");
    expect(stepOptions(T("page-numbers-pdf"), { format: "page_n_of", bogus: 1 })).toMatchObject({ format: "page_n_of", position: "bottom-center" });
    expect(stepOptions(T("page-numbers-pdf"), { bogus: 1 })).not.toHaveProperty("bogus");
  });
});

describe("starter workflows", () => {
  it.each(STARTERS.map((s) => [s.name, s] as const))("%s uses real tools, options and a working chain", (_, s) => {
    expect(s.steps.length).toBeLessThanOrEqual(3); // fits the free plan
    const tools = s.steps.map((st) => T(st.tool));
    tools.forEach((t, i) => {
      expect(t?.workflow, s.steps[i].tool).toBeTruthy();
      const names = new Set(t.options.map((o) => o.name));
      for (const [k, v] of Object.entries(s.steps[i].options)) {
        expect(names.has(k), `${t.slug}.${k}`).toBe(true);
        const o = t.options.find((x) => x.name === k)!;
        if (o.choices) expect(o.choices.map((c) => c.value)).toContain(v);
        if (o.type === "int") expect(Number(v)).toBeGreaterThanOrEqual(o.min ?? 0);
      }
    });
    expect(firstBreak(tools)).toBe(-1);
  });
});

describe("workflow checks", () => {
  it("only looks at what it can read", () => {
    expect(checkCanFollow(undefined, "pages")).toBe(true);
    expect(checkCanFollow(T("watermark-pdf"), "words")).toBe(true);
    expect(checkCanFollow(T("pdf-to-text"), "words")).toBe(true);
    expect(checkCanFollow(T("pdf-to-text"), "pages")).toBe(false);
    expect(checkCanFollow(T("resize-image"), "size")).toBe(true);
  });
  it("offers branch steps that take what reaches the check", () => {
    expect(canFollowCheck(T("watermark-pdf"), "pages", T("split-pdf"))).toBe(true);
    expect(canFollowCheck(T("watermark-pdf"), "pages", T("resize-image"))).toBe(false);
    expect(canFollowCheck(undefined, "words", T("compress-pdf"))).toBe(true);
    expect(canFollowCheck(undefined, "pages", T("resize-image"))).toBe(false);
    expect(canFollowCheck(undefined, "size", T("resize-image"))).toBe(true);
  });
  it("splits words like the server and narrows the uploads", () => {
    expect(checkWords(" Invoice ,\nOVERDUE   notice,, ")).toEqual(["Invoice", "OVERDUE notice"]);
    expect(checkAccept("words", [])).toEqual([".pdf", ".txt"]);
    expect(checkAccept("words", [T("compress-pdf")])).toEqual([".pdf"]);
    expect(checkAccept("size", [T("resize-image")])).toContain(".png");
    expect(checkAccept("size", [T("resize-image")])).not.toContain(".pdf");
  });
});
