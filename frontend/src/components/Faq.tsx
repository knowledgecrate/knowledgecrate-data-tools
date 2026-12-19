import { ChevronDown } from "lucide-react";
export function Faq({ items }: { items: { q: string; a: string }[] }) {
  return (
    <div className="space-y-2">
      {items.map((f) => (
        <details key={f.q} className="group rounded-2xl border border-white/10 bg-white/[0.03] px-5 py-4 open:bg-white/[0.05]">
          <summary className="flex cursor-pointer list-none items-center justify-between gap-4 font-medium">
            {f.q}<ChevronDown className="h-4 w-4 shrink-0 transition-transform group-open:rotate-180" aria-hidden="true" />
          </summary>
          <p className="mt-3 text-sm leading-relaxed text-zinc-400">{f.a}</p>
        </details>
      ))}
    </div>
  );
}
