import { Link } from "react-router-dom";
import { ArrowUpRight, Lock } from "lucide-react";
import type { ToolInfo } from "@/lib/types";
import { CATEGORY_ICON, CATEGORY_TINT } from "./icons";
import { cn } from "@/lib/cn";

export function ToolCard({ tool, heading: H = "h3" }: { tool: ToolInfo; heading?: "h2" | "h3" }) {
  const Icon = CATEGORY_ICON[tool.category] ?? ArrowUpRight;
  return (
    <Link to={tool.path}
      className="group relative flex flex-col gap-3 overflow-hidden rounded-2xl border border-white/10 bg-white/[0.03] p-5 transition-all hover:-translate-y-1 hover:border-white/25 hover:bg-white/[0.06] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neon-cyan">
      <div className="flex items-start justify-between">
        <span className={cn("grid h-11 w-11 place-items-center rounded-xl bg-gradient-to-br", CATEGORY_TINT[tool.category])}>
          <Icon className="h-5 w-5" aria-hidden="true" />
        </span>
        <ArrowUpRight className="h-4 w-4 text-mute transition-all group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:text-neon-cyan" aria-hidden="true" />
      </div>
      <div>
        <H className="font-display font-semibold tracking-tight text-zinc-50">{tool.name}</H>
        <p className="mt-1 line-clamp-2 text-sm text-zinc-400">{tool.short}</p>
      </div>
      {tool.mode === "client" && (
        <span className="mt-auto inline-flex w-fit items-center gap-1 rounded-full bg-lime-300/10 px-2 py-0.5 text-[11px] font-medium text-lime-200">
          <Lock className="h-3 w-3" aria-hidden="true" /> runs in your browser
        </span>
      )}
    </Link>
  );
}
