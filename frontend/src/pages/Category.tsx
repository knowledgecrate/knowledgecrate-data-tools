import { useEffect } from "react";
import { useParams } from "react-router-dom";
import { useApp } from "@/lib/app-context";
import { ToolCard } from "@/components/ToolCard";
import { setSeo } from "@/lib/seo";
import NotFound from "./NotFound";

export default function Category() {
  const { category } = useParams();
  const { catalogue } = useApp();
  const cat = catalogue.categories.find((c) => c.slug === category);
  useEffect(() => { if (cat) setSeo(`${cat.name} — free online`, cat.description, `/${cat.slug}`); }, [cat]);
  if (!cat) return <NotFound />;
  const tools = catalogue.tools.filter((t) => t.category === cat.slug);
  return (
    <div className="mx-auto max-w-7xl px-4 pt-14">
      <h1 className="font-display text-4xl font-bold tracking-tight sm:text-5xl">{cat.name}</h1>
      <p className="mt-3 max-w-2xl text-lg text-zinc-400">{cat.description}</p>
      <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">{tools.map((t) => <ToolCard key={t.slug} tool={t} heading="h2" />)}</div>
    </div>
  );
}
