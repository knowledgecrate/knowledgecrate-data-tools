import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Loader2, Square, Trash2, Undo2 } from "lucide-react";
import { openPdf, renderPage, PdfPreviewError, type PdfDoc } from "@/lib/pdfPreview";
import { Button } from "@/components/ui/button";

/** A box drawn on a page, as fractions of the page as it is shown (0–1). */
export type Area = { page: number; x: number; y: number; w: number; h: number };

const MAX = 300; // fits the 20,000-character option
const round = (v: number) => Math.round(v * 10000) / 10000;

export function parseAreas(raw: unknown): Area[] {
  try {
    const v = JSON.parse(String(raw || "[]"));
    return Array.isArray(v) ? v.filter((a) => a && typeof a.page === "number") : [];
  } catch {
    return [];
  }
}

/** Box from two corner points (any drag direction), clamped to the page. Null if too small to mean anything. */
export function boxFrom(page: number, ax: number, ay: number, bx: number, by: number): Area | null {
  const c = (v: number) => Math.min(1, Math.max(0, v));
  const x0 = c(Math.min(ax, bx)), y0 = c(Math.min(ay, by)), x1 = c(Math.max(ax, bx)), y1 = c(Math.max(ay, by));
  if (x1 - x0 < 0.005 || y1 - y0 < 0.003) return null;
  return { page, x: round(x0), y: round(y0), w: round(x1 - x0), h: round(y1 - y0) };
}

type Props = {
  file: File;
  opts: Record<string, unknown>;
  setOpts: (o: Record<string, unknown>) => void;
  disabled?: boolean;
  onReady?: (ok: boolean) => void;
};

/** Draw black boxes over what must go. The boxes go to the server in the hidden `areas` option. */
export function RedactEditor({ file, opts, setOpts, disabled, onReady }: Props) {
  const [pdf, setPdf] = useState<PdfDoc | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [page, setPage] = useState(1);
  const [drag, setDrag] = useState<{ ax: number; ay: number; bx: number; by: number } | null>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const surface = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let live = true;
    let opened: PdfDoc | null = null;
    setPdf(null); setErr(null); setPage(1);
    openPdf(file)
      .then((d) => { opened = d; if (live) { setPdf(d); onReady?.(true); } else d.doc.destroy(); })
      .catch((e) => { if (live) { setErr(e instanceof PdfPreviewError ? e.message : "This PDF can't be previewed."); onReady?.(false); } });
    return () => { live = false; opened?.doc.destroy(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [file]);

  const width = Math.min(720, typeof window === "undefined" ? 720 : window.innerWidth - 64);
  useEffect(() => {
    if (pdf && canvas.current) renderPage(pdf, page, canvas.current, width).catch(() => undefined);
  }, [pdf, page, width]);

  const areas = useMemo(() => parseAreas(opts.areas), [opts.areas]);
  const save = (a: Area[]) => setOpts({ ...opts, areas: a.length ? JSON.stringify(a) : "" });
  const onPage = areas.filter((a) => a.page === page);

  const at = (e: React.PointerEvent) => {
    const r = surface.current!.getBoundingClientRect();
    return { x: (e.clientX - r.left) / r.width, y: (e.clientY - r.top) / r.height };
  };
  const down = (e: React.PointerEvent) => {
    if (disabled || e.button !== 0) return;
    e.currentTarget.setPointerCapture(e.pointerId);
    const p = at(e);
    setDrag({ ax: p.x, ay: p.y, bx: p.x, by: p.y });
  };
  const move = (e: React.PointerEvent) => {
    if (!drag) return;
    const p = at(e);
    setDrag({ ...drag, bx: p.x, by: p.y });
  };
  const up = () => {
    if (!drag) return;
    const b = boxFrom(page, drag.ax, drag.ay, drag.bx, drag.by);
    setDrag(null);
    if (b && areas.length < MAX) save([...areas, b]);
  };

  if (err) return <p className="rounded-2xl border border-amber-300/30 bg-amber-300/10 px-4 py-3 text-sm text-amber-100">{err} You can still black out words and numbers with the options below.</p>;
  if (!pdf) return <p className="flex items-center gap-2 text-sm text-zinc-400"><Loader2 className="h-4 w-4 animate-spin" />Loading page previews…</p>;

  const n = pdf.numPages;
  const live = drag ? boxFrom(page, drag.ax, drag.ay, drag.bx, drag.by) : null;
  const pagesWithBoxes = new Set(areas.map((a) => a.page)).size;
  const pct = (v: number) => `${v * 100}%`;

  return (
    <section aria-label="Draw boxes to black out" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-zinc-400" aria-live="polite">
          Drag on the page to draw a box. {areas.length ? `${areas.length} box${areas.length === 1 ? "" : "es"} on ${pagesWithBoxes} page${pagesWithBoxes === 1 ? "" : "s"}.` : "No boxes yet."}
        </p>
        <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="secondary" disabled={disabled || areas.length >= MAX} onClick={() => save([...areas.filter((a) => a.page !== page), { page, x: 0, y: 0, w: 1, h: 1 }])}><Square className="h-4 w-4" />Whole page</Button>
          <Button size="sm" variant="ghost" disabled={disabled || !areas.length} onClick={() => save(areas.slice(0, -1))}><Undo2 className="h-4 w-4" />Undo</Button>
          <Button size="sm" variant="ghost" disabled={disabled || !onPage.length} onClick={() => save(areas.filter((a) => a.page !== page))}>Clear page</Button>
        </div>
      </div>

      <div className="flex items-center justify-center gap-2 text-sm text-zinc-300">
        <Button size="sm" variant="ghost" aria-label="Previous page" disabled={page <= 1} onClick={() => setPage(page - 1)}><ChevronLeft className="h-4 w-4" /></Button>
        <span className="tabular-nums">Page {page} of {n}</span>
        <Button size="sm" variant="ghost" aria-label="Next page" disabled={page >= n} onClick={() => setPage(page + 1)}><ChevronRight className="h-4 w-4" /></Button>
      </div>

      <div className="flex justify-center overflow-auto rounded-2xl border border-white/10 bg-black/20 p-3">
        <div ref={surface} className="relative touch-none select-none" style={{ width, cursor: disabled ? "default" : "crosshair" }}
          onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={() => setDrag(null)}>
          <canvas ref={canvas} aria-hidden="true" className="block w-full bg-white shadow-2xl" />
          {onPage.map((a, i) => (
            <div key={i} className="group absolute bg-black/85 ring-1 ring-rose-400" style={{ left: pct(a.x), top: pct(a.y), width: pct(a.w), height: pct(a.h) }}>
              <button type="button" aria-label={`Remove box ${i + 1} on page ${page}`} disabled={disabled}
                onPointerDown={(e) => e.stopPropagation()} onClick={() => save(areas.filter((x) => x !== a))}
                className="absolute -right-3 -top-3 grid h-6 w-6 place-items-center rounded-full bg-rose-500 text-white shadow focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neon-cyan">
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          ))}
          {live && <div className="pointer-events-none absolute border-2 border-dashed border-rose-400 bg-black/50" style={{ left: pct(live.x), top: pct(live.y), width: pct(live.w), height: pct(live.h) }} />}
        </div>
      </div>
      <p className="text-xs text-zinc-400">What is under each box is removed from the file, not just covered. Words and numbers you list below are found and blacked out on every page.</p>
    </section>
  );
}
