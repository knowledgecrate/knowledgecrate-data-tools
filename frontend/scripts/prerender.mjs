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

const urls = [];
function page(route, { title, description, noindex = false, canonical = route }, body) {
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
  const html = base
    .replace(HEAD, () => `<!--# block name="kchead" -->${tags}<!--# endblock --><!--# include virtual="/_kc/seo-head?path=${route}" stub="kchead" -->`)
    .replace("<!--kc:noscript-->", () => `<noscript>${body}</noscript>`);
  const file = route === "/404" ? path.join(dist, "404.html") : path.join(dist, route, "index.html");
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, html);
  if (!noindex && canonical === route && route !== "/pricing") urls.push(route); // pricing can be switched off: only the live sitemap knows
}

const list = (tools) => `<ul>${tools.map((t) => `<li><a href="${t.path}">${esc(t.name)}</a>: ${esc(t.short)}</li>`).join("")}</ul>`;
const cats = `<ul>${cat.categories.map((c) => `<li><a href="/${c.slug}">${esc(c.name)}</a>: ${esc(c.description)}</li>`).join("")}</ul>`;

for (const [route, p] of Object.entries(pages)) {
  const extra = route === "/" ? cats : route === "/tools" ? list(cat.tools) : p.noindex ? "" : "<p>This page needs JavaScript to show its full content.</p>";
  page(route, p, `<h1>${esc(p.title)}</h1><p>${esc(p.description)}</p>${extra}`);
}
for (const c of cat.categories)
  page(`/${c.slug}`, { title: `${c.name} — free online`, description: c.description },
    `<h1>${esc(c.name)}</h1><p>${esc(c.description)}</p>${list(cat.tools.filter((t) => t.category === c.slug))}`);
for (const t of cat.tools)
  page(t.path, { title: `${t.name} — free online tool`, description: t.short, canonical: t.canonical },
    `<h1>${esc(t.name)}</h1><p>${esc(t.short)}</p><ol>${t.steps.map((s) => `<li>${esc(s)}</li>`).join("")}</ol>${t.faqs.map((f) => `<h2>${esc(f.q)}</h2><p>${esc(f.a)}</p>`).join("")}`);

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
