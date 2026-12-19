import { afterEach, describe, expect, it, vi } from "vitest";
import appSource from "../App.tsx?raw";
import pages from "../seo-pages.json";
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
    const routes = [...appSource.matchAll(/<Route path="(\/[^":]*)"/g)].map((m) => m[1]);
    expect(routes.length).toBeGreaterThan(15);
    for (const r of routes) expect(Object.keys(pages), r).toContain(r);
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
