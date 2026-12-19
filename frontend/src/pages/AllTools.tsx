import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useApp } from "@/lib/app-context";
import { ToolCard } from "@/components/ToolCard";
import { searchTools } from "@/components/SearchBox";
import { Input } from "@/components/ui/input";
import { setPageSeo } from "@/lib/seo";

export default function AllTools() {
  const { catalogue } = useApp();
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState(params.get("q") ?? "");
  useEffect(() => setPageSeo("/tools"), []);
  const list = useMemo(() => (q.trim() ? searchTools(catalogue.tools, q) : catalogue.tools), [q, catalogue]);
  return (
    <div className="mx-auto max-w-7xl px-4 pt-14">
      <h1 className="font-display text-4xl font-bold">All tools</h1>
      <Input aria-label="Filter tools" className="mt-6 h-12 max-w-xl" placeholder="Filter…" value={q} onChange={(e) => { setQ(e.target.value); setParams(e.target.value ? { q: e.target.value } : {}, { replace: true }); }} />
      {catalogue.categories.map((c) => {
        const tools = list.filter((t) => t.category === c.slug);
        if (!tools.length) return null;
        return (
          <section key={c.slug} className="mt-10">
            <h2 className="mb-4 font-display text-xl font-semibold">{c.name}</h2>
            <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{tools.map((t) => <ToolCard key={t.slug} tool={t} />)}</div>
          </section>
        );
      })}
      {!list.length && <p className="mt-10 text-zinc-400">No tools match “{q}”.</p>}
    </div>
  );
}
