import { afterEach, describe, expect, it, vi } from "vitest";
import appSource from "../App.tsx?raw";
import pages from "../seo-pages.json";
import hindi from "../content/hindi.json";
import { setPageSeo, setSeo, setSeoOverrides } from "@/lib/seo";
import { api, ApiError } from "@/lib/api";

describe("SEO overrides", () => {
  it("applies an admin override for the current path, even if it arrives later", () => {
    setSeo("Merge PDF", "Built-in description", "/pdf/merge-pdf");
    expect(document.title).toBe("Merge PDF | KnowledgeCrate");
    setSeoOverrides({ "/pdf/merge-pdf": { title: "Merge PDFs free", description: "Custom", noindex: true } });
    expect(document.title).toBe("Merge PDFs free | KnowledgeCrate");
    expect(document.querySelector<HTMLMetaElement>('meta[name="description"]')?.content).toBe("Custom");
    expect(document.querySelector<HTMLMetaElement>('meta[name="robots"]')?.content).toBe("noindex,nofollow");
    setSeo("Split PDF", "Other", "/pdf/split-pdf");
    expect(document.title).toBe("Split PDF | KnowledgeCrate");
    setSeoOverrides({});
  });
});

describe("page titles", () => {
  it("knows every route of the app (nginx answers 404 for a route without an entry)", () => {
    const routes = [...appSource.matchAll(/\{ path: "(\/[^":]*)"/g)].map((m) => m[1]);
    expect(routes.length).toBeGreaterThan(15);
    for (const r of routes) if (r !== "/hi" || hindi.index) expect(Object.keys(pages), r).toContain(r); // /hi waits for the Hindi review
  });
  it("names the Hindi version of a tool page and switches the page language", () => {
    const pairs = Object.entries(pages as Record<string, { english?: string }>).filter(([, m]) => m.english);
    expect(pairs.length).toBe(Object.keys(hindi.pages).length);
    for (const [hiPath, m] of pairs) {
      setSeo("x", "y", hiPath, false, hiPath, true);
      expect(document.documentElement.lang).toBe("hi");
      expect([...document.querySelectorAll<HTMLLinkElement>('link[rel="alternate"]')].map((l) => `${l.hreflang} ${l.href}`))
        .toEqual([`en https://knowledgecrate.in${m.english}`, `hi https://knowledgecrate.in${hiPath}`, `x-default https://knowledgecrate.in${m.english}`]);
      setSeo("x", "y", m.english!, false, m.english!, true);
      expect(document.documentElement.lang).toBe("en");
    }
    setPageSeo("/terms");
    expect(document.documentElement.lang).toBe("en");
    expect(document.querySelectorAll('link[rel="alternate"]').length).toBe(0);
  });
  it("sets a page's own canonical link, or the main address of a duplicate", () => {
    const canonical = () => document.querySelector<HTMLLinkElement>('link[rel="canonical"]')?.href;
    setPageSeo("/terms");
    expect(document.title).toBe("Terms of Use | KnowledgeCrate");
    expect(canonical()).toBe("https://knowledgecrate.in/terms");
    setSeo("Image to PDF", "x", "/image/image-to-pdf", false, "/pdf/images-to-pdf");
    expect(canonical()).toBe("https://knowledgecrate.in/pdf/images-to-pdf");
  });
});

describe("API errors", () => {
  afterEach(() => vi.unstubAllGlobals());
  it("exposes machine-readable codes such as mfa_setup_required", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: { code: "mfa_setup_required", message: "Turn on two-factor" } }), { status: 403 })));
    const e = (await api("/api/v1/admin/overview").catch((x: unknown) => x)) as ApiError;
    expect(e).toBeInstanceOf(ApiError);
    expect(e.code).toBe("mfa_setup_required");
    expect(e.message).toBe("Turn on two-factor");
  });
  it("keeps plain string details", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "Nope" }), { status: 400 })));
    const e = (await api("/x").catch((x: unknown) => x)) as ApiError;
    expect(e.message).toBe("Nope");
    expect(e.code).toBeUndefined();
  });
});
