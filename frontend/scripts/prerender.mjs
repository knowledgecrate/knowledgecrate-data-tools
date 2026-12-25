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
  "/account": "Account", "/admin": "Admin", "/q": "SecureQrOpen" };
const GROUP = Object.fromEntries([...fs.readFileSync("src/tools/client/index.tsx", "utf8").matchAll(/"([a-z0-9-]+)": (json|xml|dev|text|codes|calc|draw)\(/g)].map((m) => [m[1], m[2]]));
const toolFiles = (t) => {
  if (t.mode !== "job" && !GROUP[t.slug]) throw new Error(`${t.slug}: no group in src/tools/client/index.tsx`);
  return ["src/pages/ToolPage.tsx", t.mode === "job" ? "src/tools/JobTool.tsx" : `src/tools/client/${GROUP[t.slug]}.tsx`];
};
const preload = (files) => [...FONTS, ...[...files.reduce((seen, f) => chunks(f, seen), new Set())].map((k) => `<link rel="modulepreload" crossorigin href="/${manifest[k].file}" />`)].join("\n    ");

const urls = [];
function page(route, { title, description, noindex = false, canonical = route }, body, files = PAGE_FILE[route] ? [`src/pages/${PAGE_FILE[route]}.tsx`] : []) {
  const t = esc(title.includes("KnowledgeCrate") ? title : `${title} | KnowledgeCrate`);
  const d = esc(description), url = ORIGIN + canonical;
  const tags = [
    `<title>${t}</title>`,
    `<meta name="description" content="${d}" />`,
    `<meta name="robots" content="${noindex ? "noindex,nofollow" : "index,follow"}" />`,
    `<link rel="canonical" href="${url}" />`,
    `<meta property="og:title" content="${t}" />`,
    `<meta property="og:description" content="${d}" />`,
    `<meta property="og:url" content="${url}" />`,
  ].join("\n    ");
  if (!files.length && route !== "/404") throw new Error(`${route}: add its page file to PAGE_FILE`);
  const html = base
    .replace("</head>", () => `  ${preload(files)}\n  </head>`)
    .replace(HEAD, () => `<!--# block name="kchead" -->${tags}<!--# endblock --><!--# include virtual="/_kc/seo-head?path=${route}" stub="kchead" -->`)
    .replace("<!--kc:noscript-->", () => `<noscript>${body}</noscript>`);
  const target = route === "/404" ? path.join(dist, "404.html") : path.join(dist, route, "index.html");
  fs.mkdirSync(path.dirname(target), { recursive: true });
  fs.writeFileSync(target, html);
  if (!noindex && canonical === route && route !== "/pricing") urls.push(route); // pricing can be switched off: only the live sitemap knows
}

const list = (tools) => `<ul>${tools.map((t) => `<li><a href="${t.path}">${esc(t.name)}</a>: ${esc(t.short)}</li>`).join("")}</ul>`;
const cats = `<ul>${cat.categories.map((c) => `<li><a href="/${c.slug}">${esc(c.name)}</a>: ${esc(c.description)}</li>`).join("")}</ul>`;

for (const [route, p] of Object.entries(pages)) {
  const extra = route === "/" ? cats : route === "/tools" ? list(cat.tools) : p.noindex ? "" : "<p>This page needs JavaScript to show its full content.</p>";
  page(route, p, `<h1>${esc(p.title)}</h1><p>${esc(p.description)}</p>${extra}`);
}
for (const c of cat.categories)
  page(`/${c.slug}`, { title: c.title, description: c.seo_description },
    `<h1>${esc(c.name)}</h1><p>${esc(c.description)}</p>${(c.intro ?? []).map((p) => `<p>${esc(p)}</p>`).join("")}${list(cat.tools.filter((t) => t.category === c.slug))}`, ["src/pages/Category.tsx"]);
const faqHtml = (faqs) => faqs.map((f) => `<h2>${esc(f.q)}</h2><p>${esc(f.a)}</p>`).join("");
for (const t of cat.tools)
  page(t.path, { title: t.title, description: t.description, canonical: t.canonical },
    `<h1>${esc(t.name)}</h1><p>${esc(t.short)}</p><ol>${t.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol>${faqHtml(t.faqs)}`, toolFiles(t));
for (const p of cat.presets ?? []) {
  const parent = cat.tools.find((t) => t.slug === p.tool);
  if (!parent) throw new Error(`${p.slug}: unknown tool ${p.tool}`);
  page(p.path, { title: p.title, description: p.description },
    `<h1>${esc(p.name)}</h1><p>${esc(p.intro)}</p><ol>${p.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol><ul>${p.advice.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>${faqHtml(p.faqs)}`
      + (p.sources.length ? `<h2>Sources</h2><ul>${p.sources.map((s) => `<li><a href="${esc(s.url)}">${esc(s.title)}</a>: ${esc(s.text)}</li>`).join("")}</ul>` : ""), toolFiles(parent));
}
fs.rmSync(path.join(dist, ".vite"), { recursive: true }); // build information, not for visitors

// Fallback only: nginx serves the live sitemap from the API.
fs.writeFileSync(path.join(dist, "sitemap.xml"),
  `<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n${urls.map((u) => `  <url><loc>${ORIGIN}${u}</loc></url>`).join("\n")}\n</urlset>\n`);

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
