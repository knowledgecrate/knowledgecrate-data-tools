import { lazy, Suspense, useEffect } from "react";
import { Link, useParams } from "react-router-dom";
import { ChevronRight, ExternalLink, Lightbulb, Lock, ShieldCheck } from "lucide-react";
import { useApp } from "@/lib/app-context";
import { setSeo } from "@/lib/seo";
import { track } from "@/lib/analytics";
import { CLIENT_TOOLS } from "@/tools/client";
import { ToolCard } from "@/components/ToolCard";
import { Faq } from "@/components/Faq";
import { Badge } from "@/components/ui/input";
import type { PresetInfo, ToolInfo } from "@/lib/types";
import NotFound from "./NotFound";

/** A preset page shows its parent tool with the preset's starting values and its own text; jobs still go to the parent. */
function presetTool(parent: ToolInfo, p: PresetInfo): ToolInfo {
  return { ...parent, name: p.name, short: p.intro, steps: p.steps, faqs: p.faqs, path: p.path, title: p.title, description: p.description,
    canonical: undefined, options: parent.options.map((o) => (o.name in p.defaults ? { ...o, default: p.defaults[o.name] as typeof o.default } : o)) };
}

const JobTool = lazy(() => import("@/tools/JobTool").then((m) => ({ default: m.JobTool })));

export default function ToolPage() {
  const { category, slug } = useParams();
  const { catalogue, site } = useApp();
  const preset = catalogue.presets?.find((p) => p.slug === slug && p.category === category);
  const parent = catalogue.tools.find((t) => t.slug === (preset ? preset.tool : slug) && t.category === category);
  const tool = parent && preset ? presetTool(parent, preset) : parent;
  const presets = !preset && parent ? (catalogue.presets ?? []).filter((p) => p.tool === parent.slug) : [];
  const Client = tool && tool.mode !== "job" ? CLIENT_TOOLS[tool.slug] : undefined;
  useEffect(() => {
    if (!tool) return;
    setSeo(tool.title ?? `${tool.name} – Free Online, No Sign-up`, tool.description ?? tool.short, tool.path, false, tool.canonical);
    track("tool_opened", { tool: tool.slug, category: tool.category, mode: tool.mode, ...(preset ? { preset: preset.slug } : {}) });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tool?.path]);
  // never render an empty page for a tool that has no working implementation
  if (!tool || (tool.mode !== "job" && !Client)) return <NotFound />;
  const cat = catalogue.categories.find((c) => c.slug === tool.category);
  const related = tool.related.map((s) => catalogue.tools.find((t) => t.slug === s)).filter(Boolean);
  const retention = site?.limits.retention_minutes ?? 60;

  return (
    <div className="mx-auto max-w-6xl px-4 pt-8">
      <nav aria-label="Breadcrumb" className="flex items-center gap-1 text-sm text-mute">
        <Link to="/" className="hover:text-white">Home</Link><ChevronRight className="h-3.5 w-3.5" />
        <Link to={`/${tool.category}`} className="hover:text-white">{cat?.name}</Link><ChevronRight className="h-3.5 w-3.5" />
        {preset && parent && <><Link to={parent.path} className="hover:text-white">{parent.name}</Link><ChevronRight className="h-3.5 w-3.5" /></>}
        <span className="text-zinc-300">{tool.name}</span>
      </nav>
      <header className="mt-6 text-center">
        <h1 className="font-display text-4xl font-bold tracking-tight sm:text-5xl">{tool.name}</h1>
        <p className="mx-auto mt-3 max-w-2xl text-lg text-zinc-400">{tool.short}</p>
        <div className="mt-4 flex flex-wrap justify-center gap-2">
          {tool.mode === "client" ? <Badge className="border-lime-300/30 text-lime-200"><Lock className="mr-1 h-3 w-3" />Runs in your browser: nothing uploaded</Badge>
            : tool.mode === "api" ? <Badge className="border-cyan-300/30 text-cyan-200"><ShieldCheck className="mr-1 h-3 w-3" />Processed in memory, not stored</Badge>
            : <Badge className="border-cyan-300/30 text-cyan-200"><ShieldCheck className="mr-1 h-3 w-3" />Auto-deleted after {retention} min</Badge>}
          {tool.extensions.length > 0 && <Badge>{tool.extensions.join(" ").toUpperCase()}</Badge>}
        </div>
      </header>

      <section className="mt-10 rounded-3xl border border-white/10 bg-white/[0.03] p-5 sm:p-8" aria-label={`${tool.name} workspace`}>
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
        <section aria-labelledby="howto">
          <h2 id="howto" className="font-display text-2xl font-bold">How to use {tool.name}</h2>
          <ol className="mt-4 space-y-3">
            {tool.steps.map((s, i) => (
              <li key={i} className="flex gap-3"><span className="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-kc-gradient text-sm font-bold text-ink-950">{i + 1}</span><span className="pt-0.5 text-zinc-300">{s}</span></li>
            ))}
          </ol>
          {tool.extensions.length > 0 && (
            <p className="mt-6 text-sm text-zinc-400"><strong className="text-zinc-200">Supported formats:</strong> {tool.extensions.join(", ")}. Up to {site?.limits.max_upload_mb ?? 50} MB per file{tool.max_files > 1 ? `, ${tool.max_files} files per job` : ""}.</p>
          )}
        </section>
        <section aria-labelledby="tfaq">
          <h2 id="tfaq" className="mb-4 font-display text-2xl font-bold">Questions</h2>
          <Faq items={tool.faqs} />
        </section>
      </div>

      {related.length > 0 && (
        <section className="mt-16" aria-labelledby="rel">
          <h2 id="rel" className="mb-4 font-display text-2xl font-bold">Related tools</h2>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{related.map((t) => <ToolCard key={t!.slug} tool={t!} />)}</div>
        </section>
      )}
    </div>
  );
}
