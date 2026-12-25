import { useEffect } from "react";
import { Link } from "react-router-dom";
import { setSeo } from "@/lib/seo";
import hindiText from "@/content/hindi.json";
import { HINDI } from "./ToolPage";
import NotFound from "./NotFound";

type Index = { seo_title: string; seo_description: string; h1: string; short: string } | null;
const INDEX = (hindiText as unknown as { index: Index }).index;

/** /hi: the tools that have a Hindi page (app/content). The page exists only once the Hindi text has been checked. */
export function HindiIndex() {
  useEffect(() => { if (INDEX) setSeo(INDEX.seo_title, INDEX.seo_description, "/hi", false, "/hi", true); }, []);
  if (!INDEX) return <NotFound />;
  return (
    <div className="mx-auto max-w-5xl px-4 pt-10">
      <h1 className="font-display text-4xl font-bold tracking-tight sm:text-5xl">{INDEX.h1}</h1>
      <p className="mt-3 max-w-3xl text-lg leading-relaxed text-zinc-400">{INDEX.short}</p>
      <ul className="mt-8 grid gap-4 sm:grid-cols-2">
        {Object.values(HINDI).map((h) => (
          <li key={h.path}>
            <Link to={h.path} className="block h-full rounded-2xl border border-white/10 bg-white/[0.03] p-5 hover:border-neon-cyan/50">
              <span className="font-display text-lg font-semibold text-white">{h.name}</span>
              <span className="mt-1 block text-sm leading-relaxed text-zinc-400">{h.short}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
