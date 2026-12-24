import { useRef, useState, type ReactNode } from "react";
import { X } from "lucide-react";
import { clampBox, type Box } from "@/lib/sign";
import { cn } from "@/lib/cn";

export type Placed = Box & { id: string; src: string; label: string; opacity?: number };

type Props = {
  items: Placed[];
  selected: string | null;
  onSelect: (id: string | null) => void;
  /** New top-left and width (fractions); the parent works out the height from the item's shape. */
  onChange: (id: string, x: number, y: number, w: number) => void;
  onRemove: (id: string) => void;
  disabled?: boolean;
  /** The page or photo underneath (a canvas filling the width). */
  children: ReactNode;
  width: number;
};

/** Pictures placed over a page or photo: drag to move, drag the corner to resize, or use the keyboard. */
export function Placer({ items, selected, onSelect, onChange, onRemove, disabled, children, width }: Props) {
  const surface = useRef<HTMLDivElement>(null);
  const [act, setAct] = useState<{ id: string; kind: "move" | "size"; px: number; py: number; box: Box } | null>(null);

  const frac = (e: React.PointerEvent) => {
    const r = surface.current!.getBoundingClientRect();
    return { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height };
  };
  const start = (e: React.PointerEvent, it: Placed, kind: "move" | "size") => {
    if (disabled || e.button !== 0) return;
    e.stopPropagation();
    e.currentTarget.setPointerCapture(e.pointerId);
    onSelect(it.id);
    const p = frac(e);
    setAct({ id: it.id, kind, px: p.x, py: p.y, box: { x: it.x, y: it.y, w: it.w, h: it.h } });
  };
  const move = (e: React.PointerEvent) => {
    if (!act) return;
    const p = frac(e);
    const { box } = act;
    if (act.kind === "move") {
      const b = clampBox({ ...box, x: box.x + p.x - act.px, y: box.y + p.y - act.py });
      onChange(act.id, b.x, b.y, box.w);
    } else {
      onChange(act.id, box.x, box.y, Math.min(1 - box.x, Math.max(0.02, box.w + p.x - act.px)));
    }
  };
  const key = (e: React.KeyboardEvent, it: Placed) => {
    if (disabled) return;
    const step = e.shiftKey ? 0.05 : 0.01;
    const moves: Record<string, [number, number]> = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (moves[e.key]) {
      e.preventDefault();
      const b = clampBox({ ...it, x: it.x + moves[e.key][0], y: it.y + moves[e.key][1] });
      onChange(it.id, b.x, b.y, it.w);
    } else if (e.key === "+" || e.key === "=" || e.key === "-") {
      e.preventDefault();
      onChange(it.id, it.x, it.y, Math.min(1 - it.x, Math.max(0.02, it.w * (e.key === "-" ? 0.9 : 1.1))));
    } else if (e.key === "Delete" || e.key === "Backspace") {
      e.preventDefault();
      onRemove(it.id);
    }
  };
  const pct = (v: number) => `${v * 100}%`;

  return (
    <div ref={surface} className="relative touch-none select-none" style={{ width }}
      onPointerDown={() => onSelect(null)} onPointerMove={move} onPointerUp={() => setAct(null)} onPointerCancel={() => setAct(null)}>
      {children}
      {items.map((it) => {
        const on = it.id === selected;
        return (
          <div key={it.id} role="group" tabIndex={0} aria-label={`${it.label}. Arrow keys move it, plus and minus resize it, Delete removes it.`}
            onPointerDown={(e) => start(e, it, "move")} onFocus={() => onSelect(it.id)} onKeyDown={(e) => key(e, it)}
            className={cn("absolute cursor-move focus-visible:ring-4 focus-visible:ring-neon-cyan/50", on ? "outline outline-2 outline-neon-cyan" : "outline-dashed outline-1 outline-sky-400/70 hover:outline-sky-400")}
            style={{ left: pct(it.x), top: pct(it.y), width: pct(it.w), height: pct(it.h) }}>
            <img src={it.src} alt="" draggable={false} className="pointer-events-none h-full w-full" style={{ opacity: it.opacity ?? 1 }} />
            {on && !disabled && (<>
              <button type="button" aria-label={`Remove ${it.label}`} onPointerDown={(e) => e.stopPropagation()} onClick={() => onRemove(it.id)}
                className="absolute -right-3 -top-3 grid h-6 w-6 place-items-center rounded-full bg-rose-500 text-white shadow focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white">
                <X className="h-3.5 w-3.5" />
              </button>
              <span aria-hidden="true" onPointerDown={(e) => start(e, it, "size")}
                className="absolute -bottom-2 -right-2 h-5 w-5 cursor-nwse-resize rounded-full border-2 border-white bg-neon-cyan shadow" />
            </>)}
          </div>
        );
      })}
    </div>
  );
}
