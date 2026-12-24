import { useEffect, useMemo, useRef, useState } from "react";
import { CalendarDays, Copy, Download, Eraser, FileUp, ImagePlus, Loader2, PenLine, Stamp, Type } from "lucide-react";
import { openPdf, renderPage, PdfPreviewError, type PdfDoc } from "@/lib/pdfPreview";
import { outName, pdfPlacement, shortDate, STAMPS, whiteToTransparent } from "@/lib/sign";
import { download } from "@/lib/format";
import { Placer, type Placed } from "@/components/Placer";
import { Button } from "@/components/ui/button";
import { Input, Label, Select, Switch, Textarea } from "@/components/ui/input";
import { cn } from "@/lib/cn";
import { Err, Ok, Toolbar } from "./common";
import { FONTS, HANDWRITING, loadFont, loadImage, renderPicture, renderText, toBlob, trimmed, type FontKey, type TextSpec } from "./art";

const uid = () => Math.random().toString(36).slice(2, 10);
const PREVIEW_PX = 80;

/** Choose or drop one file; it is read in the browser and never uploaded. */
function LocalPicker({ accept, title, onFile, file }: { accept: string; title: string; onFile: (f: File) => void; file: File | null }) {
  const [over, setOver] = useState(false);
  return (
    <label onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files?.[0]; if (f) onFile(f); }}
      className={cn("grid cursor-pointer place-items-center gap-1 rounded-3xl border-2 border-dashed p-8 text-center transition focus-within:ring-2 focus-within:ring-neon-cyan",
        over ? "border-neon-cyan bg-cyan-400/5" : "border-white/15 hover:border-white/30")}>
      <FileUp className="h-6 w-6 text-zinc-400" aria-hidden="true" />
      <span className="font-display text-lg font-semibold">{file ? file.name : title}</span>
      <span className="text-sm text-zinc-400">{file ? "Choose another file to start again." : "Opened in your browser. Nothing is uploaded."}</span>
      <input type="file" accept={accept} className="sr-only" onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); e.target.value = ""; }} />
    </label>
  );
}

// ---------------------------------------------------------------- layers (shared)
type Layer = {
  id: string;
  /** 1-based page (Sign PDF); always 1 for an image. */
  page: number;
  kind: "picture" | "text" | "stamp";
  x: number; y: number; w: number;
  spec?: TextSpec;
  pic?: HTMLCanvasElement;
  rotation?: number;
  opacity?: number;
  label: string;
  // preview, from makePreview
  src: string;
  /** height / width of the rendered layer */
  aspect: number;
  /** rendered width per pixel of font size (text), so the font size can be kept when the words change */
  k: number;
};

async function makePreview(l: Omit<Layer, "src" | "aspect" | "k">): Promise<Pick<Layer, "src" | "aspect" | "k">> {
  let c: HTMLCanvasElement;
  if (l.spec) {
    await loadFont(l.spec.font, l.spec.bold || l.kind === "stamp");
    c = renderText(l.spec, PREVIEW_PX);
  } else {
    c = renderPicture(l.pic!, 600, l.rotation ?? 0);
  }
  return { src: c.toDataURL("image/png"), aspect: c.height / c.width, k: c.width / PREVIEW_PX };
}

/** Render a layer for the final file, `targetW` pixels wide. */
async function renderLayer(l: Layer, targetW: number) {
  if (l.spec) {
    await loadFont(l.spec.font, l.spec.bold || l.kind === "stamp");
    return renderText(l.spec, Math.min(1200, targetW / l.k));
  }
  return renderPicture(l.pic!, Math.min(4000, Math.max(targetW, 64) * 1.2), l.rotation ?? 0);
}

/** Keeps the font size when the words change (w is the box width as a fraction of the page). */
async function updated(l: Layer, change: Partial<Layer>): Promise<Layer> {
  const next = { ...l, ...change };
  const p = await makePreview(next);
  const w = l.spec && next.spec ? Math.min(1, (l.w / l.k) * p.k) : next.w;
  return { ...next, ...p, w };
}

/** Empty text boxes are left out of the saved file. */
const shown = (l: Layer) => !l.spec || !!l.spec.text.trim();

const placed = (l: Layer, surfaceRatio: number): Placed => ({
  id: l.id, x: l.x, y: l.y, w: l.w, h: l.w * l.aspect * surfaceRatio, src: l.src, label: l.label, opacity: l.opacity,
});

// ---------------------------------------------------------------- signature maker
const INKS = { "#111111": "Black", "#1a3fa8": "Blue" } as const;

function SignatureMaker({ onDone, disabled }: { onDone: (c: HTMLCanvasElement) => void; disabled?: boolean }) {
  const [tab, setTab] = useState<"draw" | "type" | "upload">("draw");
  const [ink, setInk] = useState<keyof typeof INKS>("#111111");
  const [err, setErr] = useState<string | null>(null);
  // draw
  const pad = useRef<HTMLCanvasElement>(null);
  const last = useRef<{ x: number; y: number } | null>(null);
  const [drawn, setDrawn] = useState(false);
  // type
  const [name, setName] = useState("");
  const [font, setFont] = useState<FontKey>("script");
  const [typed, setTyped] = useState<string | null>(null);
  // upload
  const [up, setUp] = useState<HTMLCanvasElement | null>(null);
  const [upSrc, setUpSrc] = useState<HTMLImageElement | null>(null);
  const [white, setWhite] = useState(true);

  useEffect(() => {
    const c = pad.current;
    if (tab !== "draw" || !c) return;
    const r = Math.min(window.devicePixelRatio || 1, 2);
    c.width = c.clientWidth * r; c.height = c.clientHeight * r;
    setDrawn(false);
  }, [tab]);

  const at = (e: React.PointerEvent<HTMLCanvasElement>) => {
    const b = e.currentTarget.getBoundingClientRect();
    return { x: (e.clientX - b.left) * (e.currentTarget.width / b.width), y: (e.clientY - b.top) * (e.currentTarget.height / b.height) };
  };
  const stroke = (e: React.PointerEvent<HTMLCanvasElement>) => {
    if (!last.current) return;
    const ctx = e.currentTarget.getContext("2d")!;
    const p = at(e);
    const k = e.currentTarget.width / e.currentTarget.clientWidth;
    ctx.strokeStyle = ink; ctx.lineCap = "round"; ctx.lineJoin = "round";
    ctx.lineWidth = (e.pointerType === "pen" && e.pressure ? 1.5 + e.pressure * 2.5 : 2.8) * k;
    const mid = { x: (last.current.x + p.x) / 2, y: (last.current.y + p.y) / 2 };
    ctx.beginPath(); ctx.moveTo(last.current.x, last.current.y); ctx.quadraticCurveTo(last.current.x, last.current.y, mid.x, mid.y); ctx.lineTo(p.x, p.y); ctx.stroke();
    last.current = p;
    setDrawn(true);
  };
  const clear = () => { const c = pad.current; c?.getContext("2d")!.clearRect(0, 0, c.width, c.height); setDrawn(false); };

  useEffect(() => {
    if (tab !== "type" || !name.trim()) { setTyped(null); return; }
    let live = true;
    loadFont(font).then(() => { if (live) setTyped(renderText({ text: name.trim(), font, colour: ink }, 90).toDataURL()); });
    return () => { live = false; };
  }, [tab, name, font, ink]);

  useEffect(() => {
    if (!upSrc) { setUp(null); return; }
    const c = renderPicture(upSrc, 1600);
    if (white) {
      const ctx = c.getContext("2d")!;
      const d = ctx.getImageData(0, 0, c.width, c.height);
      whiteToTransparent(d.data);
      ctx.putImageData(d, 0, 0);
    }
    setUp(trimmed(c));
  }, [upSrc, white]);

  const use = async () => {
    setErr(null);
    let c: HTMLCanvasElement | null = null;
    if (tab === "draw" && pad.current) c = trimmed(pad.current, 4);
    if (tab === "type" && name.trim()) { await loadFont(font); c = trimmed(renderText({ text: name.trim(), font, colour: ink }, 160)); }
    if (tab === "upload") c = up;
    if (!c) { setErr(tab === "draw" ? "Sign in the box first." : tab === "type" ? "Type your name first." : "Choose a picture of your signature first."); return; }
    onDone(c);
  };

  const tabs = [["draw", "Draw", PenLine], ["type", "Type", Type], ["upload", "Upload", ImagePlus]] as const;
  return (
    <div className="space-y-3 rounded-2xl border border-white/10 bg-white/[0.02] p-4">
      <div className="flex flex-wrap items-center gap-2">
      <div role="tablist" aria-label="How to make your signature" className="flex flex-wrap gap-2">
        {tabs.map(([k, label, Icon]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
            className={cn("flex items-center gap-1.5 rounded-xl px-3 py-2 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neon-cyan", tab === k ? "bg-white/15 text-white" : "text-zinc-400 hover:bg-white/5")}>
            <Icon className="h-4 w-4" aria-hidden="true" />{label}
          </button>
        ))}
      </div>
        {tab !== "upload" && (
          <div className="ml-auto flex items-center gap-2 text-sm" role="radiogroup" aria-label="Ink colour">
            {Object.entries(INKS).map(([c, label]) => (
              <button key={c} type="button" role="radio" aria-checked={ink === c} aria-label={label} title={label} onClick={() => setInk(c as keyof typeof INKS)}
                className={cn("h-7 w-7 rounded-full border-2", ink === c ? "border-white" : "border-white/20")} style={{ background: c }} />
            ))}
          </div>
        )}
      </div>

      {tab === "draw" && (
        <div className="space-y-2">
          <canvas ref={pad} aria-label="Signature pad: draw your signature with a mouse, finger or pen" role="img"
            className="h-44 w-full touch-none rounded-xl bg-white" style={{ cursor: "crosshair" }}
            onPointerDown={(e) => { e.currentTarget.setPointerCapture(e.pointerId); last.current = at(e); }}
            onPointerMove={stroke} onPointerUp={() => { last.current = null; }} onPointerCancel={() => { last.current = null; }} />
          <Toolbar><Button size="sm" variant="ghost" disabled={!drawn} onClick={clear}><Eraser className="h-4 w-4" />Clear</Button></Toolbar>
        </div>
      )}
      {tab === "type" && (
        <div className="grid gap-3 sm:grid-cols-2">
          <div><Label htmlFor="sig-name">Your name</Label><Input id="sig-name" value={name} maxLength={60} onChange={(e) => setName(e.target.value)} autoComplete="name" /></div>
          <div><Label htmlFor="sig-font">Style</Label>
            <Select id="sig-font" value={font} onChange={(e) => setFont(e.target.value as FontKey)}>
              {HANDWRITING.map((f) => <option key={f} value={f}>{FONTS[f].label.replace("Handwriting: ", "")}</option>)}
            </Select></div>
          <div className="grid h-28 place-items-center rounded-xl bg-white sm:col-span-2">{typed ? <img src={typed} alt={`Typed signature: ${name}`} className="max-h-24 max-w-full" /> : <span className="text-sm text-zinc-500">Your signature appears here</span>}</div>
        </div>
      )}
      {tab === "upload" && (
        <div className="space-y-3">
          <LocalPicker accept="image/png,image/jpeg,image/webp" title="Choose a photo or scan of your signature" file={null}
            onFile={(f) => loadImage(f).then(setUpSrc).catch((e) => setErr(e.message))} />
          <Switch id="sig-white" checked={white} onChange={setWhite} label="Remove the white paper around it" />
          {up && <div className="grid h-28 place-items-center rounded-xl bg-[repeating-conic-gradient(#ddd_0%_25%,#fff_0%_50%)] bg-[length:16px_16px]"><img src={up.toDataURL()} alt="Uploaded signature" className="max-h-24 max-w-full" /></div>}
        </div>
      )}
      <Err msg={err} />
      <Button disabled={disabled} onClick={use}>Use this signature</Button>
    </div>
  );
}

// ---------------------------------------------------------------- Sign PDF
export function SignPdf() {
  const [file, setFile] = useState<File | null>(null);
  const [pdf, setPdf] = useState<PdfDoc | null>(null);
  const [page, setPage] = useState(1);
  const [ratios, setRatios] = useState<Record<number, number>>({}); // visible width / height per page
  const [sig, setSig] = useState<HTMLCanvasElement | null>(null);
  const [layers, setLayers] = useState<Layer[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const cv = useRef<HTMLCanvasElement>(null);
  const width = Math.min(760, typeof window === "undefined" ? 760 : window.innerWidth - 48);

  const choose = (f: File) => {
    setErr(null); setOk(null); setLayers([]); setSelected(null); setPage(1); setRatios({}); setPdf(null);
    if (!/\.pdf$/i.test(f.name)) { setErr("Choose a PDF file."); return; }
    setFile(f);
  };
  useEffect(() => {
    if (!file) return;
    let live = true, opened: PdfDoc | null = null;
    openPdf(file).then((d) => { opened = d; if (live) setPdf(d); else d.doc.destroy(); })
      .catch((e) => live && setErr(e instanceof PdfPreviewError ? (e.reason === "password" ? "This PDF is password-protected. Unlock it first, then sign it." : e.message) : "This PDF can't be opened."));
    return () => { live = false; opened?.doc.destroy(); };
  }, [file]);
  useEffect(() => {
    if (!pdf || !cv.current) return;
    renderPage(pdf, page, cv.current, width).catch(() => undefined);
    pdf.doc.getPage(page).then((p) => { const v = p.getViewport({ scale: 1 }); setRatios((r) => ({ ...r, [page]: v.width / v.height })); }).catch(() => undefined);
  }, [pdf, page, width]);

  const ratio = ratios[page] ?? 1 / 1.414;
  /** `size`: width for a picture, font size for text (fractions of the page width). */
  const add = async (base: Omit<Layer, "src" | "aspect" | "k" | "id" | "page" | "x" | "y" | "w">, size: number) => {
    const p = await makePreview({ ...base, w: 0, id: "", page, x: 0, y: 0 });
    const w = Math.min(0.9, base.spec ? size * p.k : size), h = w * p.aspect * ratio;
    const l: Layer = { ...base, ...p, w, id: uid(), page, x: (1 - w) / 2, y: Math.max(0, Math.min(0.9, 0.62 - h / 2)) };
    setLayers((ls) => [...ls, l]);
    setSelected(l.id);
  };
  const addSignature = (c = sig) => c && add({ kind: "picture", pic: c, label: "Signature" }, 0.26);
  const addText = (text: string, label: string) => add({ kind: "text", spec: { text, font: "sans", colour: "#111111" }, label }, 0.02); // about 12 pt on A4

  const sel = layers.find((l) => l.id === selected) ?? null;
  const change = async (id: string, c: Partial<Layer>) => {
    const l = layers.find((x) => x.id === id);
    if (!l) return;
    const n = await updated(l, c);
    setLayers((ls) => ls.map((x) => (x.id === id ? n : x)));
  };
  const copyToAll = () => {
    if (!sel || !pdf) return;
    const others = Array.from({ length: pdf.numPages }, (_, i) => i + 1).filter((p) => p !== sel.page && !layers.some((l) => l.page === p && l.label === sel.label && l.x === sel.x && l.y === sel.y));
    setLayers((ls) => [...ls, ...others.map((p) => ({ ...sel, id: uid(), page: p }))]);
    setOk(`Copied to ${others.length} more page${others.length === 1 ? "" : "s"}.`);
  };

  const save = async () => {
    if (!file || !layers.length) return;
    setBusy(true); setErr(null); setOk(null);
    try {
      const { PDFDocument, degrees } = await import("pdf-lib");
      let doc;
      try {
        doc = await PDFDocument.load(await file.arrayBuffer(), { updateMetadata: false });
      } catch (e) {
        throw new Error((e as Error)?.message?.includes("encrypted") ? "This PDF is password-protected. Unlock it first, then sign it." : "This PDF can't be opened for signing.");
      }
      const cache = new Map<string, Awaited<ReturnType<typeof doc.embedPng>>>();
      for (const l of layers.filter(shown)) {
        const pg = doc.getPage(l.page - 1);
        const crop = pg.getCropBox();
        const rot = pg.getRotation().angle;
        const visibleW = rot % 180 ? crop.height : crop.width;
        const visibleH = rot % 180 ? crop.width : crop.height;
        const h = l.w * l.aspect * (visibleW / visibleH);
        const key = `${l.src}|${Math.round(l.w * visibleW)}`;
        if (!cache.has(key)) {
          const c = await renderLayer(l, l.w * visibleW * 3); // about 216 dpi
          cache.set(key, await doc.embedPng(new Uint8Array(await (await toBlob(c)).arrayBuffer())));
        }
        const at = pdfPlacement({ x: l.x, y: l.y, w: l.w, h }, { x: crop.x, y: crop.y, width: crop.width, height: crop.height, rotation: rot });
        pg.drawImage(cache.get(key)!, { x: at.x, y: at.y, width: at.width, height: at.height, rotate: degrees(at.rotate), opacity: l.opacity ?? 1 });
      }
      const out = await doc.save();
      download(new Blob([out], { type: "application/pdf" }), outName(file.name, "signed", "pdf"), "application/pdf");
      setOk(`Saved with ${layers.length} item${layers.length === 1 ? "" : "s"} on ${new Set(layers.map((l) => l.page)).size} page${new Set(layers.map((l) => l.page)).size === 1 ? "" : "s"}.`);
    } catch (e) {
      setErr((e as Error).message || "The signed PDF could not be made.");
    } finally {
      setBusy(false);
    }
  };

  const onPage = layers.filter((l) => l.page === page);
  const n = pdf?.numPages ?? 0;
  return (
    <div className="space-y-5">
      <LocalPicker accept=".pdf,application/pdf" title="Choose the PDF to sign" file={file} onFile={choose} />
      <Err msg={err} />
      {file && !pdf && !err && <p className="flex items-center gap-2 text-sm text-zinc-400"><Loader2 className="h-4 w-4 animate-spin" />Opening the PDF…</p>}
      {pdf && (<>
        {!sig ? (
          <section aria-label="Make your signature" className="space-y-2">
            <h2 className="font-display text-lg font-semibold">1. Make your signature</h2>
            <SignatureMaker onDone={(c) => { setSig(c); addSignature(c); }} />
          </section>
        ) : (
          <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-white/10 p-3">
            <img src={sig.toDataURL()} alt="Your signature" className="h-12 max-w-[12rem] rounded bg-white object-contain p-1" />
            <Button size="sm" onClick={() => addSignature()}><PenLine className="h-4 w-4" />Add signature</Button>
            <Button size="sm" variant="secondary" onClick={() => addText(shortDate(new Date()), "Date")}><CalendarDays className="h-4 w-4" />Add date</Button>
            <Button size="sm" variant="secondary" onClick={() => addText("Your name", "Text")}><Type className="h-4 w-4" />Add text</Button>
            <Button size="sm" variant="ghost" onClick={() => setSig(null)}>New signature</Button>
          </div>
        )}

        <section aria-label="Place on the page" className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <p className="text-sm text-zinc-400" aria-live="polite">Drag to move, drag the round corner to resize. {layers.length ? `${layers.length} item${layers.length === 1 ? "" : "s"} placed.` : ""}</p>
            <Toolbar>
              <Button size="sm" variant="ghost" aria-label="Previous page" disabled={page <= 1} onClick={() => { setPage(page - 1); setSelected(null); }}>‹</Button>
              <span className="text-sm tabular-nums text-zinc-300">Page {page} of {n}</span>
              <Button size="sm" variant="ghost" aria-label="Next page" disabled={page >= n} onClick={() => { setPage(page + 1); setSelected(null); }}>›</Button>
            </Toolbar>
          </div>
          {sel && sel.page === page && (
            <div className="flex flex-wrap items-end gap-3 rounded-2xl border border-white/10 p-3">
              {sel.spec && (<>
                <div className="min-w-[12rem] flex-1"><Label htmlFor="sel-text">Text</Label>
                  <Input id="sel-text" value={sel.spec.text} maxLength={120} onChange={(e) => change(sel.id, { spec: { ...sel.spec!, text: e.target.value } })} /></div>
                <div><Label htmlFor="sel-font">Font</Label>
                  <Select id="sel-font" value={sel.spec.font} onChange={(e) => change(sel.id, { spec: { ...sel.spec!, font: e.target.value as FontKey } })}>
                    {Object.entries(FONTS).map(([k, f]) => <option key={k} value={k}>{f.label}</option>)}
                  </Select></div>
                <div><Label htmlFor="sel-colour">Colour</Label>
                  <Select id="sel-colour" value={sel.spec.colour} onChange={(e) => change(sel.id, { spec: { ...sel.spec!, colour: e.target.value } })}>
                    {Object.entries(INKS).map(([c, label]) => <option key={c} value={c}>{label}</option>)}
                  </Select></div>
              </>)}
              {n > 1 && <Button size="sm" variant="secondary" onClick={copyToAll}><Copy className="h-4 w-4" />Copy to every page</Button>}
            </div>
          )}
          <div className="flex justify-center overflow-auto rounded-2xl border border-white/10 bg-black/20 p-3">
            <Placer width={width} items={onPage.map((l) => placed(l, ratio))} selected={selected} onSelect={setSelected} disabled={busy}
              onChange={(id, x, y, w) => setLayers((ls) => ls.map((l) => (l.id === id ? { ...l, x, y, w } : l)))}
              onRemove={(id) => { setLayers((ls) => ls.filter((l) => l.id !== id)); setSelected(null); }}>
              <canvas ref={cv} aria-label={`Page ${page} of the PDF`} role="img" className="block w-full bg-white shadow-2xl" />
            </Placer>
          </div>
        </section>

        <Toolbar>
          <Button disabled={busy || !layers.length} onClick={save}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}Download signed PDF</Button>
        </Toolbar>
        <Ok msg={ok} />
        <p className="text-xs text-zinc-400">This puts a picture of your signature on the page, like signing a printout. It is not a digital certificate signature. Signing changes the file, so any digital signatures already in it stop being valid.</p>
      </>)}
    </div>
  );
}

// ---------------------------------------------------------------- Add text to image
const MAX_PIXELS = 40_000_000;
const STAMP_KEYS = [...Object.keys(STAMPS), "custom"];

export function AddTextToImage() {
  const [file, setFile] = useState<File | null>(null);
  const [img, setImg] = useState<HTMLImageElement | null>(null);
  const [layers, setLayers] = useState<Layer[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [format, setFormat] = useState<"png" | "jpg">("png");
  const cv = useRef<HTMLCanvasElement>(null);
  const logo = useRef<HTMLInputElement>(null);
  const width = Math.min(760, typeof window === "undefined" ? 760 : window.innerWidth - 48);

  const choose = (f: File) => {
    setErr(null); setOk(null); setLayers([]); setSelected(null); setImg(null); setFile(f);
    loadImage(f).then((i) => {
      if (i.naturalWidth * i.naturalHeight > MAX_PIXELS) throw new Error("This image is too large to edit here (over 40 megapixels). Resize it first.");
      setImg(i);
      setFormat(/\.jpe?g$/i.test(f.name) ? "jpg" : "png");
    }).catch((e) => setErr(e.message));
  };
  useEffect(() => {
    if (!img || !cv.current) return;
    const c = cv.current, r = Math.min(window.devicePixelRatio || 1, 2);
    c.width = Math.round(width * r); c.height = Math.round((width * r * img.naturalHeight) / img.naturalWidth);
    c.getContext("2d")!.drawImage(img, 0, 0, c.width, c.height);
  }, [img, width]);

  const ratio = img ? img.naturalWidth / img.naturalHeight : 1;
  /** `size`: width for a picture, font size for text (fractions of the image width). */
  const add = async (base: Omit<Layer, "src" | "aspect" | "k" | "id" | "page" | "x" | "y" | "w">, size: number) => {
    setOk(null);
    const p = await makePreview({ ...base, w: 0, id: "", page: 1, x: 0, y: 0 });
    const w = Math.min(0.9, base.spec ? size * p.k : size), h = w * p.aspect * ratio;
    const l: Layer = { ...base, ...p, w, id: uid(), page: 1, x: (1 - w) / 2, y: Math.max(0, (1 - h) / 2) };
    setLayers((ls) => [...ls, l]);
    setSelected(l.id);
  };
  const addText = () => add({ kind: "text", spec: { text: "Your text", font: "display", colour: "#ffffff", bold: true, shadow: true, rotation: 0 }, opacity: 1, label: "Text" }, 0.07);
  const addStamp = () => add({ kind: "stamp", spec: { text: STAMPS.approved.text, font: "sans", colour: STAMPS.approved.colour, stamp: true, rotation: -12 }, opacity: 0.9, label: "Stamp" }, 0.07);
  const addLogo = async (f: File) => {
    try {
      const i = await loadImage(f);
      await add({ kind: "picture", pic: renderPicture(i, 2000), rotation: 0, opacity: 1, label: "Picture" }, 0.25);
    } catch (e) { setErr((e as Error).message); }
  };

  const sel = layers.find((l) => l.id === selected) ?? null;
  const change = async (c: Partial<Layer>) => {
    if (!sel) return;
    const n = await updated(sel, c);
    setLayers((ls) => ls.map((x) => (x.id === sel.id ? n : x)));
  };
  const spec = (c: Partial<TextSpec>) => sel?.spec && change({ spec: { ...sel.spec, ...c } });
  const stampKey = sel?.kind === "stamp" ? (Object.entries(STAMPS).find(([, s]) => s.text === sel.spec?.text)?.[0] ?? "custom") : "";

  const save = async () => {
    if (!img || !file) return;
    setBusy(true); setErr(null); setOk(null);
    try {
      const W = img.naturalWidth, H = img.naturalHeight;
      const c = document.createElement("canvas");
      c.width = W; c.height = H;
      const ctx = c.getContext("2d")!;
      if (format === "jpg") { ctx.fillStyle = "#ffffff"; ctx.fillRect(0, 0, W, H); }
      ctx.drawImage(img, 0, 0);
      for (const l of layers.filter(shown)) {
        const lc = await renderLayer(l, l.w * W);
        ctx.globalAlpha = l.opacity ?? 1;
        ctx.drawImage(lc, l.x * W, l.y * H, l.w * W, l.w * l.aspect * W);
        ctx.globalAlpha = 1;
      }
      const blob = await toBlob(c, format === "jpg" ? "image/jpeg" : "image/png", 0.92);
      download(blob, outName(file.name, "edited", format), blob.type);
      setOk(`Saved as ${format.toUpperCase()}, ${W} × ${H} pixels.`);
    } catch (e) {
      setErr((e as Error).message || "The picture could not be saved.");
    } finally {
      setBusy(false);
    }
  };

  const items = useMemo(() => layers.map((l) => placed(l, ratio)), [layers, ratio]);
  return (
    <div className="space-y-5">
      <LocalPicker accept="image/png,image/jpeg,image/webp,image/gif,image/bmp" title="Choose an image" file={file} onFile={choose} />
      <Err msg={err} />
      {img && (<>
        <Toolbar>
          <Button size="sm" onClick={addText}><Type className="h-4 w-4" />Add text</Button>
          <Button size="sm" variant="secondary" onClick={addStamp}><Stamp className="h-4 w-4" />Add stamp</Button>
          <Button size="sm" variant="secondary" onClick={() => logo.current?.click()}><ImagePlus className="h-4 w-4" />Add logo or picture</Button>
          <input ref={logo} type="file" accept="image/png,image/jpeg,image/webp" className="sr-only" tabIndex={-1} aria-hidden="true"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) addLogo(f); e.target.value = ""; }} />
        </Toolbar>

        {sel && (
          <fieldset className="grid gap-3 rounded-2xl border border-white/10 bg-white/[0.02] p-4 sm:grid-cols-2 lg:grid-cols-3" disabled={busy}>
            <legend className="px-2 text-sm font-semibold text-zinc-300">{sel.label}</legend>
            {sel.kind === "text" && sel.spec && (<>
              <div className="sm:col-span-2 lg:col-span-3"><Label htmlFor="l-text">Text</Label>
                <Textarea id="l-text" rows={2} className="min-h-0 font-sans" value={sel.spec.text} maxLength={300} onChange={(e) => spec({ text: e.target.value })} /></div>
              <div><Label htmlFor="l-font">Font</Label>
                <Select id="l-font" value={sel.spec.font} onChange={(e) => spec({ font: e.target.value as FontKey })}>
                  {Object.entries(FONTS).map(([k, f]) => <option key={k} value={k}>{f.label}</option>)}
                </Select></div>
              <div><Label htmlFor="l-align">Lines</Label>
                <Select id="l-align" value={sel.spec.align ?? "center"} onChange={(e) => spec({ align: e.target.value as TextSpec["align"] })}>
                  <option value="left">Left</option><option value="center">Centred</option><option value="right">Right</option>
                </Select></div>
              <Switch id="l-bold" checked={!!sel.spec.bold} onChange={(v) => spec({ bold: v })} label="Bold" />
              <Switch id="l-shadow" checked={!!sel.spec.shadow} onChange={(v) => spec({ shadow: v })} label="Shadow (easier to read on photos)" />
              <Switch id="l-band" checked={!!sel.spec.band} onChange={(v) => spec({ band: v ? "rgba(0,0,0,0.55)" : "" })} label="Dark band behind the text" />
            </>)}
            {sel.kind === "stamp" && sel.spec && (<>
              <div><Label htmlFor="l-stamp">Stamp</Label>
                <Select id="l-stamp" value={stampKey} onChange={(e) => { const s = STAMPS[e.target.value]; spec(s ? { text: s.text, colour: s.colour } : { text: "CHECKED" }); }}>
                  {STAMP_KEYS.map((k) => <option key={k} value={k}>{k === "custom" ? "Your own words" : STAMPS[k].text.charAt(0) + STAMPS[k].text.slice(1).toLowerCase()}</option>)}
                </Select></div>
              {stampKey === "custom" && <div><Label htmlFor="l-stext">Words</Label><Input id="l-stext" value={sel.spec.text} maxLength={40} onChange={(e) => spec({ text: e.target.value })} /></div>}
              <Switch id="l-date" checked={!!sel.spec.date} onChange={(v) => spec({ date: v ? shortDate(new Date()) : undefined })} label="Today's date under it" />
            </>)}
            {sel.spec && (
              <div><Label htmlFor="l-colour">Colour</Label>
                <input id="l-colour" type="color" value={sel.spec.colour} onChange={(e) => spec({ colour: e.target.value })}
                  className="h-10 w-full cursor-pointer rounded-xl border border-white/10 bg-ink-900/80 p-1" /></div>
            )}
            <div><Label htmlFor="l-rot">Turn: {sel.spec ? sel.spec.rotation ?? 0 : sel.rotation ?? 0}°</Label>
              <input id="l-rot" type="range" min={-180} max={180} step={1} className="w-full accent-[rgb(var(--kc-cyan))]"
                value={sel.spec ? sel.spec.rotation ?? 0 : sel.rotation ?? 0}
                onChange={(e) => (sel.spec ? spec({ rotation: Number(e.target.value) }) : change({ rotation: Number(e.target.value) }))} /></div>
            <div><Label htmlFor="l-op">See-through: {100 - Math.round((sel.opacity ?? 1) * 100)}%</Label>
              <input id="l-op" type="range" min={10} max={100} step={5} className="w-full accent-[rgb(var(--kc-cyan))]"
                value={Math.round((sel.opacity ?? 1) * 100)} onChange={(e) => change({ opacity: Number(e.target.value) / 100 })} /></div>
          </fieldset>
        )}

        <div className="flex justify-center overflow-auto rounded-2xl border border-white/10 bg-black/20 p-3">
          <Placer width={width} items={items} selected={selected} onSelect={setSelected} disabled={busy}
            onChange={(id, x, y, w) => setLayers((ls) => ls.map((l) => (l.id === id ? { ...l, x, y, w } : l)))}
            onRemove={(id) => { setLayers((ls) => ls.filter((l) => l.id !== id)); setSelected(null); }}>
            <canvas ref={cv} role="img" aria-label="Your image" className="block w-full shadow-2xl" />
          </Placer>
        </div>
        <Toolbar>
          <Select aria-label="Save as" value={format} onChange={(e) => setFormat(e.target.value as "png" | "jpg")} className="w-auto">
            <option value="png">PNG (sharpest)</option><option value="jpg">JPG (smaller file)</option>
          </Select>
          <Button disabled={busy || !layers.length} onClick={save}>{busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}Download image</Button>
        </Toolbar>
        <Ok msg={ok} />
      </>)}
    </div>
  );
}
