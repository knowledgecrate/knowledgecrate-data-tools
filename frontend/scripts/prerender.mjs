// Build-time HTML: one static index.html per route with its own title, description and canonical
// link and a <noscript> summary, a 404 page, a fallback sitemap.xml and the open-source licences.
//
// The tags sit in an SSI block. nginx replaces them when an admin changed the page (backend/app/services/seo.py)
// and serves the built-in text otherwise, or when the API doesn't answer.
import fs from "node:fs";
import path from "node:path";

const dist = path.resolve("dist");
const read = (f) => JSON.parse(fs.readFileSync(f, "utf8"));
const cat = read("src/catalogue.json");
const pages = read("src/seo-pages.json"); // generated from backend/app/tools/pages.py
// hreflang: an English tool page and its Hindi version name each other (same rule as src/lib/seo.ts and backend seo.py)
const ALT = {};
for (const [p, m] of Object.entries(pages)) if (m.english) ALT[m.english] = ALT[p] = [m.english, p];
const isHindi = (route) => route === "/hi" || route.startsWith("/hi/");
const toolText = read("src/content/tool-text.json"); // About and Example of each tool (backend/app/content)
const guides = read("src/content/guides.json");
// Markdown → HTML for the <noscript> copy of a guide. Everything is escaped first; only the same few
// constructs as src/lib/markdown.tsx are turned into tags.
function mdHtml(src) {
  const inl = (t) => esc(t).replace(/`([^`]+)`/g, "<code>$1</code>").replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
    .replace(/\[([^\]]+)\]\(((?:\/|https:\/\/)[^)\s]*)\)/g, '<a href="$2">$1</a>');
  const lines = src.split("\n"), out = [];
  for (let i = 0; i < lines.length;) {
    const l = lines[i];
    if (!l.trim()) { i++; continue; }
    if (l.startsWith("```")) { const c = []; for (i++; i < lines.length && !lines[i].startsWith("```"); i++) c.push(lines[i]); i++; out.push(`<pre><code>${esc(c.join("\n"))}</code></pre>`); continue; }
    const h = /^(#{2,3}) (.*)$/.exec(l);
    if (h) { out.push(`<h${h[1].length}>${inl(h[2])}</h${h[1].length}>`); i++; continue; }
    if (/^\|/.test(l) && /^\|?\s*-{3,}/.test(lines[i + 1] ?? "")) {
      const row = (r, tag) => `<tr>${r.trim().replace(/^\||\|$/g, "").split("|").map((c) => `<${tag}>${inl(c.trim())}</${tag}>`).join("")}</tr>`;
      const rows = [row(l, "th")]; for (i += 2; i < lines.length && /^\|/.test(lines[i]); i++) rows.push(row(lines[i], "td"));
      out.push(`<table>${rows.join("")}</table>`); continue;
    }
    const list = (re, tag) => { const it = []; for (; i < lines.length && re.test(lines[i]); i++) it.push(`<li>${inl(lines[i].replace(re, ""))}</li>`); out.push(`<${tag}>${it.join("")}</${tag}>`); };
    if (/^[-*] /.test(l)) { list(/^[-*] /, "ul"); continue; }
    if (/^\d+\. /.test(l)) { list(/^\d+\. /, "ol"); continue; }
    const p = []; for (; i < lines.length && lines[i].trim() && !/^(```|#{2,3} |[-*] |\d+\. |\|)/.test(lines[i]); i++) p.push(lines[i]);
    if (!p.length) { p.push(l); i++; }
    out.push(`<p>${inl(p.join(" "))}</p>`);
  }
  return out.join("");
}
const paras = (list) => (list ?? []).map((p) => `<p>${esc(p)}</p>`).join("");
const base = fs.readFileSync(path.join(dist, "index.html"), "utf8");
const ORIGIN = "https://knowledgecrate.in";
const esc = (s) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
const HEAD = /<!--kc:head-->[\s\S]*?<!--\/kc:head-->/;
if (!HEAD.test(base) || !base.includes("<!--kc:noscript-->")) throw new Error("index.html lost its kc:head or kc:noscript marker");

// Preload the page's own code and the two main fonts: otherwise the browser only finds them after running the app.
const manifest = read(path.join(dist, ".vite/manifest.json"));
const entry = Object.keys(manifest).find((k) => manifest[k].isEntry);
// A file that another page also uses is listed as "_Name-hash.js" instead of by its path.
const shared = (k) => { const hits = Object.keys(manifest).filter((x) => x.startsWith("_") && manifest[x].name === path.basename(k, ".tsx")); return hits.length === 1 ? hits[0] : k; };
// Files the entry itself imports are already preloaded by Vite's own tags in index.html.
const inEntry = new Set(manifest[entry].imports ?? []);
const chunks = (key, seen = new Set()) => {
  const k = manifest[key] ? key : shared(key);
  if (!manifest[k]) throw new Error(`${k} is not a page file of its own`);
  if (k !== entry && !inEntry.has(k) && !seen.has(k)) { seen.add(k); (manifest[k].imports ?? []).forEach((i) => i !== entry && chunks(i, seen)); }
  return seen;
};
const font = (re) => { const f = fs.readdirSync(path.join(dist, "assets")).filter((x) => re.test(x)); if (f.length !== 1) throw new Error(`font ${re}: ${f.length} files`); return f[0]; };
const FONTS = [font(/^inter-latin-wght-normal-.*\.woff2$/), font(/^space-grotesk-latin-wght-normal-.*\.woff2$/)]
  .map((f) => `<link rel="preload" href="/assets/${f}" as="font" type="font/woff2" crossorigin />`);
const PAGE_FILE = { "/": "Home", "/tools": "AllTools", "/workflows": "Workflows", "/developers": "Developers", "/pricing": "Pricing",
  "/privacy": "Legal", "/cookies": "Legal", "/terms": "Legal", "/security": "Legal", "/privacy-request": "PrivacyRequest",
  "/login": "Auth", "/register": "Auth", "/verify": "Auth", "/auth/magic": "Auth", "/auth/reset": "Auth", "/forgot-password": "Auth",
  "/account": "Account", "/admin": "Admin", "/q": "SecureQrOpen", "/guides": "Guides" };
const GROUP = Object.fromEntries([...fs.readFileSync("src/tools/client/index.tsx", "utf8").matchAll(/"([a-z0-9-]+)": (json|xml|dev|text|codes|calc|draw)\(/g)].map((m) => [m[1], m[2]]));
const toolFiles = (t) => {
  if (t.mode !== "job" && !GROUP[t.slug]) throw new Error(`${t.slug}: no group in src/tools/client/index.tsx`);
  return ["src/pages/ToolPage.tsx", t.mode === "job" ? "src/tools/JobTool.tsx" : `src/tools/client/${GROUP[t.slug]}.tsx`];
};
const preload = (files) => [...FONTS, ...[...files.reduce((seen, f) => chunks(f, seen), new Set())].map((k) => `<link rel="modulepreload" crossorigin href="/${manifest[k].file}" />`)].join("\n    ");

const urls = [];
function page(route, { title, description, noindex = false, canonical = route, exact = false }, body, files = PAGE_FILE[route] ? [`src/pages/${PAGE_FILE[route]}.tsx`] : []) {
  const t = esc(exact || title.includes("KnowledgeCrate") ? title : `${title} | KnowledgeCrate`); // exact: a written search title, used as it is
  const d = esc(description), url = ORIGIN + canonical;
  const tags = [
    `<title>${t}</title>`,
    `<meta name="description" content="${d}" />`,
    `<meta name="robots" content="${noindex ? "noindex,nofollow" : "index,follow"}" />`,
    `<link rel="canonical" href="${url}" />`,
    `<meta property="og:title" content="${t}" />`,
    `<meta property="og:description" content="${d}" />`,
    `<meta property="og:url" content="${url}" />`,
    ...(!noindex && ALT[route] ? [["en", ALT[route][0]], ["hi", ALT[route][1]], ["x-default", ALT[route][0]]]
      .map(([l, p]) => `<link rel="alternate" hreflang="${l}" href="${ORIGIN}${p}" />`) : []),
  ].join("\n    ");
  if (!files.length && route !== "/404") throw new Error(`${route}: add its page file to PAGE_FILE`);
  const html = base
    .replace('<html lang="en">', () => `<html lang="${isHindi(route) ? "hi" : "en"}">`)
    .replace("</head>", () => `  ${preload(files)}\n  </head>`)
    .replace(HEAD, () => `<!--# block name="kchead" -->${tags}<!--# endblock --><!--# include virtual="/_kc/seo-head?path=${route}" stub="kchead" -->`)
    .replace("<!--kc:noscript-->", () => `<noscript>${body}</noscript>`);
  const target = route === "/404" ? path.join(dist, "404.html") : path.join(dist, route, "index.html");
  fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.writeFileSync(target, html);
  if (!noindex && canonical === route && route !== "/pricing") urls.push(route); // pricing can be switched off: only the live sitemap knows
}

const faqHtml = (faqs) => faqs.map((f) => `<h2>${esc(f.q)}</h2><p>${esc(f.a)}</p>`).join("");
const list = (tools) => `<ul>${tools.map((t) => `<li><a href="${t.path}">${esc(t.name)}</a>: ${esc(t.short)}</li>`).join("")}</ul>`;
const cats = `<ul>${cat.categories.map((c) => `<li><a href="/${c.slug}">${esc(c.name)}</a>: ${esc(c.description)}</li>`).join("")}</ul>`;

for (const [route, p] of Object.entries(pages)) {
  if (p.kind) continue; // guides: below, from their own text
  const extra = route === "/" ? cats : route === "/tools" ? list(cat.tools) : p.noindex ? "" : "<p>This page needs JavaScript to show its full content.</p>";
  page(route, p, `<h1>${esc(p.title)}</h1><p>${esc(p.description)}</p>${extra}`);
}
for (const c of cat.categories)
  page(`/${c.slug}`, { title: c.title, description: c.seo_description, exact: true },
    `<h1>${esc(c.name)}</h1><p>${esc(c.description)}</p>${list(cat.tools.filter((t) => t.category === c.slug))}${paras(c.about)}${faqHtml(c.faqs ?? [])}`, ["src/pages/Category.tsx"]);
// Guides (backend/app/content, exported to src/content/guides.json)
const guidesIndex = pages["/guides"];
page("/guides", guidesIndex, `<h1>${esc(guides.index.h1)}</h1><p>${esc(guides.index.short)}</p><ul>${guides.guides.map((g) => `<li><a href="${g.path}">${esc(g.h1)}</a>: ${esc(g.seo_description)}</li>`).join("")}</ul>`);
for (const g of guides.guides) {
  const used = g.tools.map((s) => cat.tools.find((t) => t.slug === s)).filter(Boolean);
  page(g.path, pages[g.path], `<h1>${esc(g.h1)}</h1><p>Published ${esc(g.published)}</p>${mdHtml(g.body_markdown)}<h2>Tools in this guide</h2>${list(used)}`, ["src/pages/Guides.tsx"]);
}
for (const t of cat.tools)
  page(t.path, { title: t.title, description: t.description, canonical: t.canonical, exact: true },
    `<h1>${esc(t.name)}</h1><p>${esc(t.short)}</p>${ALT[t.path]?.[0] === t.path ? `<p><a href="${ALT[t.path][1]}" hreflang="hi" lang="hi">यह पेज हिंदी में पढ़ें</a></p>` : ""}${paras(toolText[t.slug]?.about)}${toolText[t.slug]?.example ? `<p>Example: ${esc(toolText[t.slug].example)}</p>` : ""}`
      + `<ol>${t.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol>${faqHtml(t.faqs)}`
      + ((toolText[t.slug]?.guides ?? []).length ? `<h2>Guides</h2><ul>${toolText[t.slug].guides.map((g) => `<li><a href="${g.path}">${esc(g.title)}</a></li>`).join("")}</ul>` : ""), toolFiles(t));
for (const p of cat.presets ?? []) {
  const parent = cat.tools.find((t) => t.slug === p.tool);
  if (!parent) throw new Error(`${p.slug}: unknown tool ${p.tool}`);
  page(p.path, { title: p.title, description: p.description, exact: true },
    `<h1>${esc(p.name)}</h1><p>${esc(p.intro)}</p><ol>${p.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol><ul>${p.advice.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>${faqHtml(p.faqs)}`
      + (p.sources.length ? `<h2>Sources</h2><ul>${p.sources.map((s) => `<li><a href="${esc(s.url)}">${esc(s.title)}</a>: ${esc(s.text)}</li>`).join("")}</ul>` : ""), toolFiles(parent));
}
// Hindi pages (only once their text has been checked: backend/app/content HINDI_REVIEWED)
const hindi = read("src/content/hindi.json");
if (hindi.index) {
  page("/hi", pages["/hi"], `<h1>${esc(hindi.index.h1)}</h1><p>${esc(hindi.index.short)}</p><ul>${Object.values(hindi.pages).map((h) => `<li><a href="${h.path}">${esc(h.name)}</a>: ${esc(h.short)}</li>`).join("")}</ul>`,
    ["src/pages/Hindi.tsx"]);
  for (const [slug, h] of Object.entries(hindi.pages)) {
    const t = cat.tools.find((x) => x.slug === slug);
    if (!t || t.path !== h.english_path) throw new Error(`hindi ${slug}: no English tool at ${h.english_path}`);
    page(h.path, pages[h.path], `<h1>${esc(h.name)}</h1><p>${esc(h.short)}</p><p><a href="${h.english_path}" hreflang="en">Read this page in English</a></p>${paras(h.about)}`
      + `<ol>${h.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol>${faqHtml(h.faqs)}`
      + `<h2>मिलते-जुलते टूल</h2><ul>${t.related.map((r) => cat.tools.find((x) => x.slug === r)).filter(Boolean).map((r) => {
        const x = hindi.pages[r.slug]; // its Hindi page where there is one
        return x ? `<li><a href="${x.path}">${esc(x.name)}</a>: ${esc(x.short)}</li>` : `<li lang="en"><a href="${r.path}">${esc(r.name)}</a>: ${esc(r.short)}</li>`;
      }).join("")}</ul>`, toolFiles(t));
  }
}
fs.rmSync(path.join(dist, ".vite"), { recursive: true }); // build information, not for visitors

// Fallback only: nginx serves the live sitemap from the API. <lastmod> only where the text records a date.
const lastmod = read("src/content/lastmod.json");
fs.writeFileSync(path.join(dist, "sitemap.xml"),
  `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls.map((u) => `  <url><loc>${ORIGIN}${u}</loc>${lastmod[u] ? `<lastmod>${lastmod[u]}</lastmod>` : ""}</url>`).join("\n")}\n</urlset>\n`);

// The libraries and fonts sent to browsers ask for their notices to travel with them.
const lock = read("package-lock.json").packages;
const notices = [];
for (const [dir, p] of Object.entries(lock)) {
  if (!dir || p.dev || p.optional || !fs.existsSync(path.join(dir, "package.json"))) continue;
  const meta = read(path.join(dir, "package.json"));
  const author = typeof meta.author === "string" ? meta.author : meta.author?.name;
  const texts = fs.readdirSync(dir).filter((f) => /^(licen[cs]e|notice|copying|.*-licen[cs]e)(\.|$)/i.test(f)).map((f) => fs.readFileSync(path.join(dir, f), "utf8").trim());
  notices.push(`${"=".repeat(78)}\n${meta.name} ${meta.version} (${meta.license ?? "see below"})${author ? `\nAuthor: ${author}` : ""}\n\n${texts.join("\n\n") || "Licence text: https://spdx.org/licenses/" + meta.license}`);
}
if (notices.length < 10) throw new Error("third-party licences not found: is node_modules installed?");
fs.writeFileSync(path.join(dist, "third-party-licenses.txt"),
  `Open-source software in the KnowledgeCrate web app\n\n${notices.join("\n\n")}\n`);
console.log(`prerendered ${Object.keys(pages).length + cat.categories.length + cat.tools.length} routes, ${urls.length} in the fallback sitemap, ${notices.length} licences`);
