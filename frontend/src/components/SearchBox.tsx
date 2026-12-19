import { useId, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Search } from "lucide-react";
import { useApp } from "@/lib/app-context";
import type { ToolInfo } from "@/lib/types";

export function searchTools(tools: ToolInfo[], q: string): ToolInfo[] {
  const terms = q.toLowerCase().split(/\s+/).filter(Boolean);
  if (!terms.length) return [];
  return tools
    .map((t) => {
      const hay = `${t.name} ${t.short} ${t.category} ${t.keywords.join(" ")} ${t.extensions.join(" ")}`.toLowerCase();
      const score = terms.reduce((s, term) => s + (t.name.toLowerCase().includes(term) ? 3 : hay.includes(term) ? 1 : -100), 0);
      return { t, score };
    })
    .filter((x) => x.score > 0)
    .sort((a, b) => b.score - a.score)
    .map((x) => x.t);
}

export function SearchBox({ large = false }: { large?: boolean }) {
  const { catalogue } = useApp();
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);
  const nav = useNavigate();
  const list = useId(); // two search boxes can be on one page
  const results = useMemo(() => searchTools(catalogue.tools, q).slice(0, 8), [catalogue, q]);
  const go = (t: ToolInfo) => { setQ(""); nav(t.path); };
  return (
    <div className="relative w-full">
      <Search className={`pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-mute ${large ? "h-5 w-5" : "h-4 w-4"}`} aria-hidden="true" />
      <input role="combobox" aria-expanded={results.length > 0} aria-haspopup="listbox" value={q} onChange={(e) => { setQ(e.target.value); setActive(0); }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => Math.min(a + 1, results.length - 1)); }
          else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => Math.max(a - 1, 0)); }
          else if (e.key === "Enter") { if (results[active]) go(results[active]); else if (q.trim()) nav(`/tools?q=${encodeURIComponent(q)}`); }
          else if (e.key === "Escape") setQ("");
        }}
        aria-label="Search tools" aria-autocomplete="list" aria-controls={results.length ? list : undefined}
        aria-activedescendant={results.length ? `${list}-${active}` : undefined}
        placeholder={large ? "Try “merge pdf”, “json”, “webp”…" : "Search tools"}
        className={`w-full rounded-2xl border border-white/10 bg-ink-900/90 pl-11 pr-4 text-zinc-100 placeholder:text-mute shadow-2xl shadow-violet-900/20 focus:outline-none focus:ring-2 focus:ring-neon-violet ${large ? "h-14 text-base" : "h-10 text-sm"}`} />
      {results.length > 0 && (
        <ul id={list} role="listbox" aria-label="Matching tools" className="absolute z-40 mt-2 w-full overflow-hidden rounded-2xl border border-white/10 bg-ink-900/95 p-1 shadow-2xl backdrop-blur-xl">
          {results.map((t, i) => (
            <li key={t.slug} id={`${list}-${i}`} role="option" aria-selected={i === active}
              onMouseDown={(e) => { e.preventDefault(); go(t); }} onMouseEnter={() => setActive(i)}
                className={`flex w-full cursor-pointer items-center justify-between rounded-xl px-3 py-2 text-left text-sm ${i === active ? "bg-white/10" : ""}`}>
                <span className="font-medium">{t.name}</span>
                <span className="text-xs uppercase tracking-wide text-mute">{t.category}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
