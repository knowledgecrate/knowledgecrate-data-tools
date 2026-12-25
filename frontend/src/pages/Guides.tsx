import { useEffect } from "react";
import { Link, useParams } from "react-router-dom";
import { BookOpen, ChevronRight } from "lucide-react";
import { useApp } from "@/lib/app-context";
import { ToolCard } from "@/components/ToolCard";
import { Markdown } from "@/lib/markdown";
import { setSeo } from "@/lib/seo";
import data from "@/content/guides.json";
import NotFound from "./NotFound";

// Guides come from the owner's content pack (backend/app/content), exported by backend/scripts/export_catalogue.py.
export type Guide = (typeof data.guides)[number];
const date = (d: string) => new Date(`${d}T00:00:00+05:30`).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric", timeZone: "Asia/Kolkata" });

export function GuidesIndex() {
  useEffect(() => { setSeo(data.index.seo_title, data.index.seo_description, "/guides", false, "/guides", true); }, []);
  return (
    <div className="mx-auto max-w-4xl px-4 pt-14">
      <h1 className="font-display text-4xl font-bold tracking-tight sm:text-5xl">{data.index.h1}</h1>
      <p className="mt-3 max-w-2xl text-lg text-zinc-400">{data.index.short}</p>
      <ul className="mt-10 grid gap-4 sm:grid-cols-2">
        {data.guides.map((g) => (
          <li key={g.slug}>
            <Link to={g.path} className="group flex h-full flex-col rounded-2xl border border-white/10 bg-white/[0.03] p-5 transition hover:border-neon-cyan/50">
              <h2 className="font-display text-lg font-semibold text-zinc-100 group-hover:text-white">{g.h1}</h2>
              <p className="mt-2 text-sm text-zinc-400">{g.seo_description}</p>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function GuidePage() {
  const { slug } = useParams();
  const { catalogue } = useApp();
  const g = data.guides.find((x) => x.slug === slug);
  useEffect(() => { if (g) setSeo(g.seo_title, g.seo_description, g.path, false, g.path, true); }, [g]);
  if (!g) return <NotFound />;
  const tools = g.tools.flatMap((s) => catalogue.tools.find((t) => t.slug === s) ?? []);
  return (
    <div className="mx-auto max-w-3xl px-4 pt-10">
      <nav aria-label="Breadcrumb" className="flex items-center gap-1 text-sm text-zinc-400">
        <Link to="/" className="hover:text-white">Home</Link><ChevronRight className="h-3.5 w-3.5" />
        <Link to="/guides" className="hover:text-white">Guides</Link>
      </nav>
      <article className="mt-6">
        <h1 className="font-display text-3xl font-bold tracking-tight sm:text-4xl">{g.h1}</h1>
        <p className="mt-3 text-sm text-mute">
          Published <time dateTime={g.published}>{date(g.published)}</time>
          {g.updated && <> · Updated <time dateTime={g.updated}>{date(g.updated)}</time></>}
        </p>
        <div className="prose-kc mt-6">
          <Markdown source={g.body_markdown} />
        </div>
      </article>
      {tools.length > 0 && (
        <section aria-labelledby="gtools" className="mt-14">
          <h2 id="gtools" className="mb-4 flex items-center gap-2 font-display text-2xl font-bold"><BookOpen className="h-6 w-6 text-neon-cyan" aria-hidden="true" />Tools in this guide</h2>
          <div className="grid gap-4 sm:grid-cols-2">{tools.map((t) => <ToolCard key={t.slug} tool={t} heading="h3" />)}</div>
        </section>
      )}
    </div>
  );
}
