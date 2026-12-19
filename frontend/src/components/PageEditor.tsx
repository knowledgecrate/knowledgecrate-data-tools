import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, ChevronRight, Loader2, RotateCcw, RotateCw, Trash2, Undo2, X, ZoomIn } from "lucide-react";
import { openPdf, renderPage, PdfPreviewError, type PdfDoc } from "@/lib/pdfPreview";
import { formatPages, formatRotations, moveItem, parsePages, parseRotations } from "@/lib/pages";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/cn";

/** keep = extract pages, delete = delete pages, reorder = rearrange (and drop), rotate = per-page rotation, view = look only. */
export type PageMode = "keep" | "delete" | "reorder" | "rotate" | "view";

type Opts = Record<string, unknown>;
type Props = {
  file: File;
  mode: PageMode;
  opts: Opts;
  setOpts: (o: Opts) => void;
  disabled?: boolean;
  /** Called with true once the previews are showing, false if the PDF can't be previewed. */
  onReady?: (ok: boolean) => void;
};

const THUMB = 132;

export function PageEditor({ file, mode, opts, setOpts, disabled, onReady }: Props) {
  const [pdf, setPdf] = useState<PdfDoc | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [zoom, setZoom] = useState<number | null>(null);
  const queue = useRef<Promise<void>>(Promise.resolve());

  useEffect(() => {
    let live = true;
    let opened: PdfDoc | null = null;
    setPdf(null); setErr(null);
    openPdf(file)
      .then((d) => { opened = d; if (live) { setPdf(d); onReady?.(true); } else d.doc.destroy(); })
      .catch((e) => { if (live) { setErr(e instanceof PdfPreviewError ? e.message : "This PDF can't be previewed."); onReady?.(false); } });
    return () => { live = false; opened?.doc.destroy(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [file]);

  // Render one page at a time so a long PDF doesn't flood the worker.
  const draw = useCallback((page: number, canvas: HTMLCanvasElement, width: number) => {
    if (!pdf) return;
    queue.current = queue.current.then(() => renderPage(pdf, page, canvas, width)).catch(() => undefined);
  }, [pdf]);

  const n = pdf?.numPages ?? 0;
  const all = useMemo(() => Array.from({ length: n }, (_, i) => i + 1), [n]);

  // ---- state lives in the option strings, so the text fields and the thumbnails always agree
  const field = mode === "reorder" ? "order" : mode === "rotate" ? "rotations" : "pages";
  const text = String(opts[field] ?? "");
  const set = (v: string) => setOpts({ ...opts, [field]: v });

  const picked = useMemo(() => new Set(n && mode !== "reorder" && mode !== "rotate" ? parsePages(text, n) ?? [] : []), [text, n, mode]);
  const order = useMemo(() => {
    if (mode !== "reorder" || !n) return all;
    const p = parsePages(text, n);
    return p && new Set(p).size === p.length ? p : all;
  }, [text, n, mode, all]);
  const rotations = useMemo(() => (mode === "rotate" && n ? parseRotations(text, n) : {}), [text, n, mode]);

  // Rearrange starts from the current order so the field is never empty.
  useEffect(() => {
    if (mode === "reorder" && n && !text) set(formatPages(all));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, n]);

  const toggle = (p: number) => {
    const s = new Set(picked);
    s.has(p) ? s.delete(p) : s.add(p);
    set(formatPages([...s].sort((a, b) => a - b)));
  };
  const rotate = (pages: number[], by: number) => {
    const r = { ...rotations };
    for (const p of pages) r[p] = (((r[p] ?? 0) + by) % 360 + 360) % 360;
    set(formatRotations(r));
  };
  const setOrder = (o: number[]) => set(formatPages(o));

  // ---- drag and drop (reorder mode)
  const [dragFrom, setDragFrom] = useState<number | null>(null);
  const [dragOver, setDragOver] = useState<number | null>(null);

  if (err) return <p className="rounded-2xl border border-amber-300/30 bg-amber-300/10 px-4 py-3 text-sm text-amber-100">{err}{mode === "view" ? "" : " Type the page numbers below instead."}</p>;
  if (!pdf) return <p className="flex items-center gap-2 text-sm text-zinc-400"><Loader2 className="h-4 w-4 animate-spin" />Loading page previews…</p>;

  const removed = mode === "reorder" ? all.filter((p) => !order.includes(p)) : [];
  const shown = mode === "reorder" ? order : all;

  const summary =
    mode === "keep" ? `${picked.size} of ${n} pages selected. Click pages to keep them.` :
    mode === "delete" ? (picked.size >= n ? "You can't remove every page." : `${picked.size} of ${n} pages will be removed. Click a page or its bin icon.`) :
    mode === "reorder" ? `Drag pages into the order you want${removed.length ? `; ${removed.length} removed` : ""}. ${order.length} of ${n} pages in the result.` :
    mode === "rotate" ? `${Object.keys(rotations).length} of ${n} pages rotated. Use the arrows on each page.` :
    `${n} page${n === 1 ? "" : "s"}.`;

  return (
    <section aria-label="Page previews" className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className={cn("text-sm", mode === "delete" && picked.size >= n ? "text-rose-300" : "text-zinc-400")} aria-live="polite">{summary}</p>
        <div className="flex flex-wrap gap-2">
          {(mode === "keep" || mode === "delete") && (<>
            <Button size="sm" variant="secondary" disabled={disabled} onClick={() => set(formatPages(all))}>{mode === "keep" ? "Select all" : "Mark all"}</Button>
            <Button size="sm" variant="ghost" disabled={disabled || !picked.size} onClick={() => set("")}>Clear</Button>
          </>)}
          {mode === "rotate" && (<>
            <Button size="sm" variant="secondary" disabled={disabled} onClick={() => rotate(all, -90)}><RotateCcw className="h-4 w-4" />All left</Button>
            <Button size="sm" variant="secondary" disabled={disabled} onClick={() => rotate(all, 90)}><RotateCw className="h-4 w-4" />All right</Button>
            <Button size="sm" variant="ghost" disabled={disabled || !text} onClick={() => set("")}>Reset</Button>
          </>)}
          {mode === "reorder" && <Button size="sm" variant="ghost" disabled={disabled || text === formatPages(all)} onClick={() => setOrder(all)}><Undo2 className="h-4 w-4" />Reset</Button>}
        </div>
      </div>

      <ol className="grid max-h-[36rem] grid-cols-[repeat(auto-fill,minmax(8.5rem,1fr))] gap-3 overflow-y-auto rounded-2xl border border-white/10 bg-black/20 p-3">
        {shown.map((p, idx) => {
          const isPicked = picked.has(p);
          const struck = mode === "delete" && isPicked;
          const dimmed = mode === "keep" && picked.size > 0 && !isPicked;
          const clickable = mode === "keep" || mode === "delete";
          return (
            <li key={p}
              draggable={mode === "reorder" && !disabled}
              onDragStart={(e) => { setDragFrom(idx); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", String(p)); }}
              onDragOver={(e) => { if (dragFrom !== null) { e.preventDefault(); setDragOver(idx); } }}
              onDragLeave={() => setDragOver((v) => (v === idx ? null : v))}
              onDrop={(e) => { e.preventDefault(); e.stopPropagation(); if (dragFrom !== null && dragFrom !== idx) setOrder(moveItem(order, dragFrom, idx)); setDragFrom(null); setDragOver(null); }}
              onDragEnd={() => { setDragFrom(null); setDragOver(null); }}
              className={cn("group relative flex flex-col items-center gap-1.5 rounded-xl border p-2 transition",
                mode === "reorder" && "cursor-grab active:cursor-grabbing",
                dragOver === idx && dragFrom !== idx ? "border-neon-cyan bg-cyan-400/10" : "border-transparent",
                dragFrom === idx && "opacity-40",
                mode === "keep" && isPicked && "border-lime-300/70 bg-lime-300/10",
                struck && "border-rose-400/60 bg-rose-400/10")}>
              {(() => {
                const inner = (<>
                  <Thumb page={p} draw={draw} rotation={rotations[p] ?? 0} className={cn((struck || dimmed) && "opacity-30")} />
                  {mode === "reorder" && <span className="absolute -left-2 -top-2 z-10 grid h-6 min-w-6 place-items-center rounded-full bg-kc-gradient px-1.5 text-xs font-bold text-ink-950 shadow" aria-hidden="true">{idx + 1}</span>}
                  {struck && <span className="absolute inset-0 grid place-items-center"><span className="rounded-full bg-rose-500/90 px-2 py-0.5 text-xs font-semibold text-white">Removed</span></span>}
                </>);
                const box = "relative grid place-items-center rounded-md";
                const size = { width: THUMB, height: THUMB * 1.3 };
                return clickable ? (
                  <button type="button" disabled={disabled} onClick={() => toggle(p)} aria-pressed={isPicked} style={size}
                    aria-label={mode === "keep" ? `Page ${p}${isPicked ? ", selected" : ""}` : `Page ${p}${isPicked ? ", will be removed" : ""}`}
                    className={cn(box, "cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neon-cyan")}>{inner}</button>
                ) : <div className={box} style={size} role="img" aria-label={mode === "reorder" ? `Position ${idx + 1}: original page ${p}` : `Page ${p}`}>{inner}</div>;
              })()}
              <div className="flex w-full items-center justify-between gap-1 text-xs">
                <span className="tabular-nums text-zinc-400" title={`Original page ${p}`}>{mode === "reorder" ? `p${p}` : p}</span>
                <span className="flex items-center">
                  {mode === "reorder" && (<>
                    <IconBtn label={`Move page ${p} earlier`} disabled={disabled || idx === 0} onClick={() => setOrder(moveItem(order, idx, idx - 1))}><ChevronLeft className="h-3.5 w-3.5" /></IconBtn>
                    <IconBtn label={`Move page ${p} later`} disabled={disabled || idx === order.length - 1} onClick={() => setOrder(moveItem(order, idx, idx + 1))}><ChevronRight className="h-3.5 w-3.5" /></IconBtn>
                    <IconBtn label={`Remove page ${p}`} disabled={disabled || order.length <= 1} onClick={() => setOrder(order.filter((x) => x !== p))}><Trash2 className="h-3.5 w-3.5 text-rose-300" /></IconBtn>
                  </>)}
                  {mode === "delete" && <IconBtn label={isPicked ? `Keep page ${p}` : `Remove page ${p}`} disabled={disabled} onClick={() => toggle(p)}>{isPicked ? <Undo2 className="h-3.5 w-3.5" /> : <Trash2 className="h-3.5 w-3.5 text-rose-300" />}</IconBtn>}
                  {mode === "rotate" && (<>
                    <IconBtn label={`Rotate page ${p} left`} disabled={disabled} onClick={() => rotate([p], -90)}><RotateCcw className="h-3.5 w-3.5" /></IconBtn>
                    <IconBtn label={`Rotate page ${p} right`} disabled={disabled} onClick={() => rotate([p], 90)}><RotateCw className="h-3.5 w-3.5" /></IconBtn>
                  </>)}
                  <IconBtn label={`Enlarge page ${p}`} onClick={() => setZoom(p)}><ZoomIn className="h-3.5 w-3.5" /></IconBtn>
                </span>
              </div>
            </li>
          );
        })}
      </ol>

      {removed.length > 0 && (
        <div className="rounded-2xl border border-white/10 p-3">
          <p className="mb-2 text-xs font-semibold text-zinc-400">Removed pages (click to put back at the end)</p>
          <div className="flex flex-wrap gap-2">
            {removed.map((p) => (
              <button key={p} type="button" disabled={disabled} onClick={() => setOrder([...order, p])}
                className="flex items-center gap-1 rounded-lg border border-white/10 px-2 py-1 text-xs hover:bg-white/10"><Undo2 className="h-3 w-3" />Page {p}</button>
            ))}
          </div>
        </div>
      )}

      {zoom !== null && <Zoom page={zoom} count={n} rotation={rotations[zoom] ?? 0} pdf={pdf} onChange={setZoom} onClose={() => setZoom(null)} />}
    </section>
  );
}

function IconBtn({ label, onClick, disabled, children }: { label: string; onClick: () => void; disabled?: boolean; children: React.ReactNode }) {
  return (
    <button type="button" aria-label={label} title={label} disabled={disabled} onClick={onClick}
      className="rounded p-1 text-zinc-300 hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neon-cyan disabled:opacity-30">{children}</button>
  );
}

/** Lazily rendered thumbnail: draws only once it scrolls into view. */
function Thumb({ page, draw, rotation, className }: { page: number; draw: (p: number, c: HTMLCanvasElement, w: number) => void; rotation: number; className?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const [done, setDone] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || done) return;
    const io = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) { io.disconnect(); setDone(true); draw(page, el, THUMB); }
    }, { rootMargin: "200px" });
    io.observe(el);
    return () => io.disconnect();
  }, [page, draw, done]);
  return (
    <canvas ref={ref} aria-hidden="true"
      className={cn("rounded bg-white shadow-md shadow-black/40 transition-transform duration-200", className)}
      // when turned sideways the canvas's height becomes its visual width, so swap the limits
      style={{ transform: `rotate(${rotation}deg)`, maxWidth: rotation % 180 ? THUMB * 1.3 : THUMB, maxHeight: rotation % 180 ? THUMB : THUMB * 1.3 }} />
  );
}

function Zoom({ page, count, rotation, pdf, onChange, onClose }: { page: number; count: number; rotation: number; pdf: PdfDoc; onChange: (p: number) => void; onClose: () => void }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  const width = Math.min(900, window.innerWidth - 48);
  useEffect(() => {
    if (ref.current) renderPage(pdf, page, ref.current, width).catch(() => undefined);
  }, [pdf, page, width]);
  useEffect(() => {
    close.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowLeft" && page > 1) onChange(page - 1);
      if (e.key === "ArrowRight" && page < count) onChange(page + 1);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [page, count, onChange, onClose]);
  return (
    <div data-zoom role="dialog" aria-modal="true" aria-label={`Page ${page} of ${count}`} className="fixed inset-0 z-50 flex flex-col bg-black/85 backdrop-blur" onClick={onClose}>
      <div className="flex items-center justify-between p-3 text-sm text-zinc-200" onClick={(e) => e.stopPropagation()}>
        <span>Page {page} of {count}</span>
        <span className="flex gap-1">
          <IconBtn label="Previous page" disabled={page <= 1} onClick={() => onChange(page - 1)}><ChevronLeft className="h-5 w-5" /></IconBtn>
          <IconBtn label="Next page" disabled={page >= count} onClick={() => onChange(page + 1)}><ChevronRight className="h-5 w-5" /></IconBtn>
          <button ref={close} type="button" aria-label="Close preview" onClick={onClose} className="rounded p-1 hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neon-cyan"><X className="h-5 w-5" /></button>
        </span>
      </div>
      <div className="flex flex-1 overflow-auto p-4">
        <canvas ref={ref} onClick={(e) => e.stopPropagation()} className="m-auto bg-white shadow-2xl" style={{ width, transform: `rotate(${rotation}deg)` }} />
      </div>
    </div>
  );
}
