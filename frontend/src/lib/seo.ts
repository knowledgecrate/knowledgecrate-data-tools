import pages from "../seo-pages.json";

const ORIGIN = "https://knowledgecrate.in";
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
let last: [string, string, string, boolean, string] | null = null;

export function setSeoOverrides(o: Record<string, Override> | undefined) {
  overrides = o ?? {};
  if (last) apply(...last);
}

/** canonical: the main address when the same page exists at two addresses. */
export function setSeo(title: string, description: string, path: string, noindex = false, canonical = path) {
  last = [title, description, path, noindex, canonical];
  apply(...last);
}

/** Title and description of one of the site's own pages (backend/app/tools/pages.py). */
export function setPageSeo(path: keyof typeof pages) {
  const p = pages[path];
  setSeo(p.title, p.description, path, p.noindex);
}

function apply(title: string, description: string, path: string, noindex: boolean, canonical: string) {
  const o = overrides[path.replace(/\/$/, "") || "/"];
  if (o) { title = o.title; description = o.description; noindex = noindex || o.noindex; }
  document.title = title.includes("KnowledgeCrate") ? title : `${title} | KnowledgeCrate`;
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
}
