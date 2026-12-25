import { lazy, Suspense, useEffect } from "react";
import { Link, useParams } from "react-router-dom";
import { ChevronRight, ExternalLink, Lightbulb, Lock, ShieldCheck } from "lucide-react";
import { useApp } from "@/lib/app-context";
import { hindiOf, setSeo } from "@/lib/seo";
import { keptFor } from "@/lib/plans";
import { track } from "@/lib/analytics";
import { CLIENT_TOOLS } from "@/tools/client";
import { ToolCard } from "@/components/ToolCard";
import { Faq } from "@/components/Faq";
import { Badge } from "@/components/ui/input";
import type { PresetInfo, ToolInfo } from "@/lib/types";
import toolText from "@/content/tool-text.json";
import hindiText from "@/content/hindi.json";
import NotFound from "./NotFound";

const TEXT: Record<string, { about?: string[]; example?: string; guides?: { path: string; title: string }[] }> = toolText;

/** A preset page shows its parent tool with the preset's starting values and its own text; jobs still go to the parent. */
function presetTool(parent: ToolInfo, p: PresetInfo): ToolInfo {
  return { ...parent, name: p.name, short: p.intro, steps: p.steps, faqs: p.faqs, path: p.path, title: p.title, description: p.description,
    canonical: undefined, options: parent.options.map((o) => (o.name in p.defaults ? { ...o, default: p.defaults[o.name] as typeof o.default } : o)) };
}

type Hindi = { path: string; english_path: string; name: string; seo_title: string; seo_description: string; short: string;
  about: string[]; steps: string[]; faqs: { q: string; a: string }[] };
export const HINDI = (hindiText as unknown as { pages: Record<string, Hindi> }).pages;

// Starting values on a Hindi page where the English page's don't suit Hindi readers (the English page keeps its own)
const HINDI_DEFAULTS: Record<string, Record<string, string | boolean>> = { "ocr-pdf": { language: "hin", with_english: true } };

/** The Hindi page of a tool: the same working tool (its buttons stay in English) with the Hindi text. */
function hindiTool(parent: ToolInfo, h: Hindi): ToolInfo {
  const d = HINDI_DEFAULTS[parent.slug] ?? {};
  return { ...parent, name: h.name, short: h.short, steps: h.steps, faqs: h.faqs, path: h.path, title: h.seo_title,
    description: h.seo_description, canonical: h.path,
    options: parent.options.map((o) => (o.name in d ? { ...o, default: d[o.name] as typeof o.default } : o)) };
}

/** A related tool on a Hindi page: its Hindi page where there is one, otherwise the English card. */
const hindiCard = (t: ToolInfo): ToolInfo | undefined => {
  const x = HINDI[t.slug];
  return x && { ...t, name: x.name, short: x.short, path: x.path };
};

const JobTool = lazy(() => import("@/tools/JobTool").then((m) => ({ default: m.JobTool })));

export function HindiToolPage() {
  return <ToolPage hi />;
}

export default function ToolPage({ hi = false }: { hi?: boolean }) {
  const { category, slug } = useParams();
  const { catalogue, site } = useApp();
  const preset = hi ? undefined : catalogue.presets?.find((p) => p.slug === slug && p.category === category);
  const parent = catalogue.tools.find((t) => t.slug === (preset ? preset.tool : slug) && t.category === category);
  const h = hi && slug && HINDI[slug]?.path === `/hi/${category}/${slug}` ? HINDI[slug] : undefined;
  const tool = hi && !h ? undefined : parent && preset ? presetTool(parent, preset) : parent && h ? hindiTool(parent, h) : parent;
  const hindiPath = !hi && !preset && tool ? hindiOf(tool.path) : undefined;
  const presets = !preset && !h && parent ? (catalogue.presets ?? []).filter((p) => p.tool === parent.slug) : [];
  const Client = tool && tool.mode !== "job" ? CLIENT_TOOLS[tool.slug] : undefined;
  useEffect(() => {
    if (!tool) return;
    setSeo(tool.title ?? `${tool.name} – Free Online, No Sign-up | KnowledgeCrate`, tool.description ?? tool.short, tool.path, false, tool.canonical ?? tool.path, true);
    track("tool_opened", { tool: tool.slug, category: tool.category, mode: tool.mode, ...(preset ? { preset: preset.slug } : {}) });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tool?.path]);
  // never render an empty page for a tool that has no working implementation
  if (!tool || (tool.mode !== "job" && !Client)) return <NotFound />;
  const cat = catalogue.categories.find((c) => c.slug === tool.category);
  const related = tool.related.map((s) => catalogue.tools.find((t) => t.slug === s)).filter(Boolean);
  const retention = site?.limits.retention_minutes ?? 60, proRetention = site?.limits.pro_retention_minutes;

  return (
    <div className="mx-auto max-w-6xl px-4 pt-8">
      <nav aria-label="Breadcrumb" className="flex items-center gap-1 text-sm text-mute">
        {h ? <Link to="/hi" className="hover:text-white">हिंदी टूल</Link> : <>
          <Link to="/" className="hover:text-white">Home</Link><ChevronRight className="h-3.5 w-3.5" />
          <Link to={`/${tool.category}`} className="hover:text-white">{cat?.name}</Link></>}<ChevronRight className="h-3.5 w-3.5" />
        {preset && parent && <><Link to={parent.path} className="hover:text-white">{parent.name}</Link><ChevronRight className="h-3.5 w-3.5" /></>}
        <span className="text-zinc-300">{tool.name}</span>
      </nav>
      <header className="mt-6 text-center">
        <h1 className="font-display text-4xl font-bold tracking-tight sm:text-5xl">{tool.name}</h1>
        <p className="mx-auto mt-3 max-w-2xl text-lg text-zinc-400">{tool.short}</p>
        {hindiPath && <p className="mt-3 text-sm"><Link to={hindiPath} lang="hi" hrefLang="hi" className="text-neon-cyan underline">यह पेज हिंदी में पढ़ें</Link></p>}
        {h && <p className="mt-3 text-sm"><Link to={h.english_path} lang="en" hrefLang="en" className="text-neon-cyan underline">Read this page in English</Link></p>}
        <div className="mt-4 flex flex-wrap justify-center gap-2" lang={h ? "en" : undefined}>
          {tool.mode === "client" ? <Badge className="border-lime-300/30 text-lime-200"><Lock className="mr-1 h-3 w-3" />Runs in your browser: nothing uploaded</Badge>
            : tool.mode === "api" ? <Badge className="border-cyan-300/30 text-cyan-200"><ShieldCheck className="mr-1 h-3 w-3" />Processed in memory, not stored</Badge>
            : <Badge className="border-cyan-300/30 text-cyan-200"><ShieldCheck className="mr-1 h-3 w-3" />Auto-deleted after {retention} min{proRetention && proRetention !== retention ? ` (${keptFor(proRetention)} on Pro)` : ""}</Badge>}
          {tool.extensions.length > 0 && <Badge>{tool.extensions.join(" ").toUpperCase()}</Badge>}
        </div>
      </header>

      <section className="mt-10 rounded-3xl border border-white/10 bg-white/[0.03] p-5 sm:p-8" aria-label={`${tool.name} workspace`} lang={h ? "en" : undefined}>
        <Suspense fallback={<div className="min-h-[24rem] py-32 text-center text-mute">Loading…</div>}>{tool.mode === "job" ? <JobTool key={tool.path} tool={tool} /> : Client ? <Client /> : null}</Suspense>
      </section>
      {presets.length > 0 && (
        <nav aria-label="Ready-made settings" className="mt-4 flex flex-wrap items-center justify-center gap-2 text-sm">
          <span className="text-mute">Ready-made:</span>
          {presets.map((p) => <Link key={p.slug} to={p.path} className="rounded-full border border-white/10 px-3 py-1 text-zinc-300 hover:border-neon-cyan/50 hover:text-white">{p.name}</Link>)}
        </nav>
      )}
      {preset && preset.advice.length > 0 && (
        <section aria-labelledby="advice" className="mt-10 rounded-3xl border border-white/10 bg-white/[0.02] p-5 sm:p-8">
          <h2 id="advice" className="flex items-center gap-2 font-display text-2xl font-bold"><Lightbulb className="h-6 w-6 text-neon-lime" aria-hidden="true" />Before you upload</h2>
          <ul className="mt-4 list-disc space-y-3 pl-5 text-zinc-300">{preset.advice.map((a) => <li key={a}>{a}</li>)}</ul>
          {preset.sources.length > 0 && (
            <div className="mt-6 border-t border-white/10 pt-4 text-sm text-zinc-400">
              <h3 className="font-medium text-zinc-200">Where these sizes come from</h3>
              <ul className="mt-2 space-y-2">{preset.sources.map((s) => (
                <li key={s.url}><a href={s.url} target="_blank" rel="noopener noreferrer" className="text-neon-cyan underline">{s.title}<ExternalLink className="ml-1 inline h-3 w-3" aria-hidden="true" /><span className="sr-only"> (opens in a new tab)</span></a>: {s.text}</li>))}</ul>
              {preset.checked && <p className="mt-2 text-xs text-mute">Last checked against the notices on {new Date(preset.checked).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" })}.</p>}
            </div>
          )}
        </section>
      )}

      <div className="mt-16 grid gap-10 lg:grid-cols-2">
        <div className="space-y-10">
        {h && (
          <section aria-labelledby="about">
            <h2 id="about" className="font-display text-2xl font-bold">इस टूल के बारे में</h2>
            {h.about.map((p) => <p key={p} className="mt-3 leading-relaxed text-zinc-300">{p}</p>)}
          </section>
        )}
        {!preset && !h && (TEXT[tool.slug]?.about?.length || TEXT[tool.slug]?.example) && (
          <section aria-labelledby="about">
            <h2 id="about" className="font-display text-2xl font-bold">About {tool.name}</h2>
            {TEXT[tool.slug].about?.map((p) => <p key={p} className="mt-3 leading-relaxed text-zinc-300">{p}</p>)}
            {TEXT[tool.slug].example && (
              <p className="mt-4 rounded-2xl border border-white/10 bg-white/[0.03] p-4 text-sm leading-relaxed text-zinc-300">
                <strong className="text-zinc-100">Example: </strong>{TEXT[tool.slug].example}
              </p>
            )}
          </section>
        )}
        <section aria-labelledby="howto">
          <h2 id="howto" className="font-display text-2xl font-bold">{h ? "इस्तेमाल कैसे करें" : `How to use ${tool.name}`}</h2>
          <ol className="mt-4 space-y-3">
            {tool.steps.map((s, i) => (
              <li key={i} className="flex gap-3"><span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-kc-gradient text-sm font-bold text-ink-950">{i + 1}</span><span className="pt-0.5 text-zinc-300">{s}</span></li>
            ))}
          </ol>
          {!h && (TEXT[tool.slug]?.guides ?? []).length > 0 && (
            <div className="mt-6">
              <h3 className="text-sm font-semibold text-zinc-200">Guides</h3>
              <ul className="mt-2 space-y-1 text-sm">{TEXT[tool.slug].guides!.map((g) => <li key={g.path}><Link to={g.path} className="text-neon-cyan underline">{g.title}</Link></li>)}</ul>
            </div>
          )}
          {h && tool.extensions.length > 0 && (
            <p className="mt-6 text-sm text-zinc-400"><strong className="text-zinc-200">फ़ाइल के प्रकार:</strong> {tool.extensions.join(", ")}। हर फ़ाइल {site?.limits.max_upload_mb ?? 50} MB तक{tool.max_files > 1 ? `, एक बार में ${tool.max_files} फ़ाइलें` : ""}।</p>
          )}
          {!h && tool.extensions.length > 0 && (
            <p className="mt-6 text-sm text-zinc-400"><strong className="text-zinc-200">Supported formats:</strong> {tool.extensions.join(", ")}. Up to {site?.limits.max_upload_mb ?? 50} MB per file{tool.max_files > 1 ? `, ${tool.max_files} files per job` : ""}.</p>
          )}
        </section>
        </div>
        <section aria-labelledby="tfaq">
          <h2 id="tfaq" className="mb-4 font-display text-2xl font-bold">{h ? "सवाल-जवाब" : "Questions"}</h2>
          <Faq items={tool.faqs} />
        </section>
      </div>

      {related.length > 0 && (
        <section className="mt-16" aria-labelledby="rel">
          <h2 id="rel" className="mb-4 font-display text-2xl font-bold">{h ? "मिलते-जुलते टूल" : "Related tools"}</h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{related.map((t) => {
            const hi = h ? hindiCard(t!) : undefined;
            return hi ? <ToolCard key={t!.slug} tool={hi} />
              : <div key={t!.slug} lang={h ? "en" : undefined} className="grid"><ToolCard tool={t!} /></div>;
          })}</div>
        </section>
      )}
    </div>
  );
}
