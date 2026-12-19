import type { DiffLine } from "@/lib/diff";

export function DiffView({ lines }: { lines: DiffLine[] }) {
  const changes = lines.filter((l) => l.kind !== "same").length;
  return (
    <div>
      <p className="mb-2 text-sm text-zinc-400">{changes === 0 ? "No differences." : `${changes} changed line${changes > 1 ? "s" : ""}`}</p>
      <div className="max-h-[480px] overflow-auto rounded-xl border border-white/10 bg-ink-900/80 font-mono text-xs">
        {lines.map((l, i) => (
          <div key={i} className={l.kind === "add" ? "bg-lime-400/10 text-lime-100" : l.kind === "del" ? "bg-rose-500/10 text-rose-100" : "text-zinc-400"}>
            <span className="inline-block w-10 select-none pr-2 text-right text-mute">{l.a ?? ""}</span>
            <span className="inline-block w-10 select-none pr-2 text-right text-mute">{l.b ?? ""}</span>
            <span className="select-none pr-2">{l.kind === "add" ? "+" : l.kind === "del" ? "−" : " "}</span>
            <span className="whitespace-pre-wrap">{l.text}</span>
          </div>
        ))}
      </div>
    </div>
  );
}
