import { describe, expect, it } from "vitest";
import catalogue from "../catalogue.json";
import { buildMenu } from "@/lib/menu";
import { safeNext } from "@/lib/next";
import type { Catalogue } from "@/lib/types";

describe("top menu", () => {
  const menu = buildMenu(catalogue as Catalogue);
  it("has the four groups in order, with their sub-menus", () => {
    expect(menu.map((g) => g.label)).toEqual(["PDF Tools", "Image Tools", "Developer Tools", "Utility Tools"]);
    expect(menu[2].lists.map((l) => l.label)).toEqual(["JSON tools", "XML tools", "Dev tools"]);
    expect(menu[3].lists.map((l) => l.label)).toEqual(["Archiving tools", "Text tools", "Calculators", "Converters", "QR & Barcodes"]);
  });
  it("lists every tool exactly once", () => {
    const listed = menu.flatMap((g) => g.lists.flatMap((l) => l.tools.map((t) => t.slug)));
    expect(new Set(listed).size).toBe(listed.length);
    expect([...listed].sort()).toEqual((catalogue as Catalogue).tools.map((t) => t.slug).sort());
  });
  it("keeps archive tools apart from text tools", () => {
    const [archive, text] = menu[3].lists;
    expect(archive.tools.map((t) => t.slug)).toContain("create-zip");
    expect(archive.tools.every((t) => t.mode === "job")).toBe(true);
    expect(text.tools.map((t) => t.slug)).toContain("word-counter");
  });
});

describe("return page after signing in", () => {
  it("accepts pages on this site only", () => {
    expect(safeNext("/workflows")).toBe("/workflows");
    for (const bad of [null, "", "workflows", "//evil.example", "/\\evil.example", "https://evil.example", "/x\nSet-Cookie"]) expect(safeNext(bad)).toBe("/account");
  });
});
