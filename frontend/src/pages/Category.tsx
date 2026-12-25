import { useEffect } from "react";
import { useParams } from "react-router-dom";
import { useApp } from "@/lib/app-context";
import { ToolCard } from "@/components/ToolCard";
import { setSeo } from "@/lib/seo";
import type { ToolInfo } from "@/lib/types";
import NotFound from "./NotFound";

const Grid = ({ tools, heading }: { tools: ToolInfo[]; heading: "h2" | "h3" }) => (
  <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{tools.map((t) => <ToolCard key={t.slug} tool={t} heading={heading} />)}</div>
);

export default function Category() {
  const { category } = useParams();
  const { catalogue } = useApp();
  const cat = catalogue.categories.find((c) => c.slug === category);
  useEffect(() => {
    if (cat) setSeo(cat.title ?? `${cat.name} – Free Online Tools, No Sign-up`, cat.seo_description ?? cat.description, `/${cat.slug}`);
  }, [cat]);
  if (!cat) return <NotFound />;
  const tools = catalogue.tools.filter((t) => t.category === cat.slug);
  // Groups name tools by slug; a hidden tool drops out, and a tool no group names is listed under "More".
  const bySlug = new Map(tools.map((t) => [t.slug, t]));
  const groups = (cat.groups ?? []).map((g) => ({ name: g.name, tools: g.tools.flatMap((s) => bySlug.get(s) ?? []) })).filter((g) => g.tools.length);
  const placed = new Set(groups.flatMap((g) => g.tools.map((t) => t.slug)));
  const rest = tools.filter((t) => !placed.has(t.slug));
  if (groups.length && rest.length) groups.push({ name: "More", tools: rest });
  return (
    <div className="mx-auto max-w-7xl px-4 pt-14">
      <h1 className="font-display text-4xl font-bold tracking-tight sm:text-5xl">{cat.name}</h1>
      <p className="mt-3 max-w-2xl text-lg text-zinc-400">{cat.description}</p>
      {groups.length > 0 ? (
        groups.map((g, i) => (
          <section key={g.name} className="mt-10" aria-labelledby={`group-${i}`}>
            <h2 id={`group-${i}`} className="mb-4 font-display text-xl font-semibold text-zinc-200">{g.name}</h2>
            <Grid tools={g.tools} heading="h3" />
          </section>
        ))
      ) : (
        <div className="mt-10"><Grid tools={tools} heading="h2" /></div>
      )}
      {(cat.intro ?? []).length > 0 && (
        <section aria-labelledby="choosing" className="mt-14 max-w-3xl">
          <h2 id="choosing" className="font-display text-2xl font-bold">Choosing the right tool</h2>
          {cat.intro!.map((p) => <p key={p} className="mt-3 leading-relaxed text-zinc-400">{p}</p>)}
        </section>
      )}
    </div>
  );
}
