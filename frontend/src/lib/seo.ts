import pages from "../seo-pages.json";

const ORIGIN = "https://knowledgecrate.in";
// hreflang: an English tool page and its Hindi version (pages marked "english" in seo-pages.json) name each other
const ALT: Record<string, [string, string]> = {};
for (const [p, m] of Object.entries(pages as Record<string, { english?: string }>))
  if (m.english) ALT[m.english] = ALT[p] = [m.english, p];
export const hindiOf = (path: string) => (ALT[path]?.[0] === path ? ALT[path][1] : undefined);
export const isHindi = (path: string) => path === "/hi" || path.startsWith("/hi/");
function meta(name: string, content: string, attr = "name") {
  let el = document.head.querySelector<HTMLMetaElement>(`meta[${attr}="${name}"]`);
  if (!el) {
    el = document.createElement("meta");
    el.setAttribute(attr, name);
    document.head.appendChild(el);
  }
  el.content = content;
}
// Admin → SEO overrides (from /api/v1/site), for moving between pages in the browser. The HTML that
// crawlers read gets the same text on the server (backend/app/services/seo.py through nginx).
type Override = { title: string; description: string; noindex: boolean };
let overrides: Record<string, Override> = {};
let last: [string, string, string, boolean, string, boolean] | null = null;

export function setSeoOverrides(o: Record<string, Override> | undefined) {
  overrides = o ?? {};
  if (last) apply(...last);
}

/** canonical: the main address when the same page exists at two addresses.
 *  exact: the title is final (written search titles); otherwise " | KnowledgeCrate" is added. */
export function setSeo(title: string, description: string, path: string, noindex = false, canonical = path, exact = false) {
  last = [title, description, path, noindex, canonical, exact];
  apply(...last);
}

/** Title and description of one of the site's own pages (backend/app/tools/pages.py). */
export function setPageSeo(path: keyof typeof pages) {
  const p: { title: string; description: string; noindex: boolean; exact?: boolean } = pages[path];
  setSeo(p.title, p.description, path, p.noindex, path, !!p.exact);
}

function apply(title: string, description: string, path: string, noindex: boolean, canonical: string, exact: boolean) {
  const o = overrides[path.replace(/\/$/, "") || "/"];
  if (o) { title = o.title; description = o.description; noindex = noindex || o.noindex; exact = false; }
  document.title = exact || title.includes("KnowledgeCrate") ? title : `${title} | KnowledgeCrate`;
  meta("description", description);
  meta("og:title", document.title, "property");
  meta("og:description", description, "property");
  meta("robots", noindex ? "noindex,nofollow" : "index,follow");
  let link = document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]');
  if (!link) {
    link = document.createElement("link");
    link.rel = "canonical";
    document.head.appendChild(link);
  }
  link.href = ORIGIN + canonical;
  meta("og:url", link.href, "property");
  document.documentElement.lang = isHindi(path) ? "hi" : "en";
  document.head.querySelectorAll('link[rel="alternate"][hreflang]').forEach((e) => e.remove());
  const a = noindex ? undefined : ALT[path];
  if (a) for (const [lang, p] of [["en", a[0]], ["hi", a[1]], ["x-default", a[0]]]) {
    const l = document.createElement("link");
    l.rel = "alternate"; l.hreflang = lang; l.href = ORIGIN + p;
    document.head.appendChild(l);
  }
}
