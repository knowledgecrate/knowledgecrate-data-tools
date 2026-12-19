import { useEffect, useRef, useState } from "react";
import { ArrowDown, ArrowUp, Eye, FileText, FileUp, GripVertical, Trash2 } from "lucide-react";
import { moveItem } from "@/lib/pages";
import { bytes } from "@/lib/format";
import { cn } from "@/lib/cn";
import { FilePreview, canPreview, isPdfFile } from "@/components/FilePreview";

type Props = { files: File[]; setFiles: (f: File[]) => void; accept: string[]; maxFiles: number; maxMb: number; disabled?: boolean };

export function Dropzone({ files, setFiles, accept, maxFiles, maxMb, disabled }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [over, setOver] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const add = (list: FileList | null) => {
    if (!list) return;
    setErr(null);
    const next = [...files];
    for (const f of Array.from(list)) {
      const ext = "." + (f.name.split(".").pop() || "").toLowerCase();
      if (accept.length && !accept.includes(ext)) { setErr(`${f.name}: not a supported file type.`); continue; }
      if (f.size > maxMb * 1048576) { setErr(`${f.name} is larger than ${maxMb} MB.`); continue; }
      if (next.length >= maxFiles) { setErr(`Up to ${maxFiles} file${maxFiles > 1 ? "s" : ""}.`); break; }
      next.push(f);
    }
    setFiles(next);
  };
  const move = (i: number, d: number) => setFiles(moveItem(files, i, i + d));
  const [dragFrom, setDragFrom] = useState<number | null>(null);
  const [dragOver, setDragOver] = useState<number | null>(null);
  const sortable = files.length > 1 && !disabled;
  const [preview, setPreview] = useState<File | null>(null);

  return (
    <div>
      <div
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); if (!disabled) add(e.dataTransfer.files); }}
        className={cn("relative grid place-items-center rounded-3xl border-2 border-dashed p-10 text-center transition-all",
          over ? "border-neon-cyan bg-cyan-400/10 scale-[1.01]" : "border-white/15 bg-white/[0.02] hover:border-white/30")}>
        <div className="mb-4 grid h-16 w-16 animate-float place-items-center rounded-2xl bg-kc-gradient text-ink-950 shadow-lg shadow-fuchsia-500/30">
          <FileUp className="h-7 w-7" aria-hidden="true" />
        </div>
        <p className="font-display text-lg font-semibold">Drop your file{maxFiles > 1 ? "s" : ""} here</p>
        <p className="mt-1 text-sm text-zinc-400">{accept.length ? accept.join(", ").toUpperCase() : "Any supported file"} · up to {maxMb} MB{maxFiles > 1 ? ` · max ${maxFiles} files` : ""}</p>
        <button type="button" disabled={disabled} onClick={() => input.current?.click()}
          className="mt-5 rounded-xl bg-white px-5 py-2.5 text-sm font-semibold text-ink-950 hover:bg-zinc-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neon-cyan disabled:opacity-50">
          Choose file{maxFiles > 1 ? "s" : ""}
        </button>
        <input ref={input} type="file" className="sr-only" tabIndex={-1} aria-label="Choose files" multiple={maxFiles > 1} accept={accept.join(",")}
          onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
      </div>
      {err && <p role="alert" className="mt-2 text-sm text-rose-300">{err}</p>}
      {files.length > 0 && (
        <ol className="mt-4 space-y-2" aria-label={files.length > 1 ? "Your files, in processing order (drag to reorder)" : "Your file"}>
          {files.map((f, i) => (
            <li key={fileKey(f)}
              draggable={sortable}
              onDragStart={(e) => { setDragFrom(i); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", f.name); }}
              onDragOver={(e) => { if (dragFrom !== null) { e.preventDefault(); setDragOver(i); } }}
              onDrop={(e) => { e.preventDefault(); if (dragFrom !== null && dragFrom !== i) setFiles(moveItem(files, dragFrom, i)); setDragFrom(null); setDragOver(null); }}
              onDragEnd={() => { setDragFrom(null); setDragOver(null); }}
              className={cn("flex items-center gap-3 rounded-xl border bg-white/[0.03] px-3 py-2 text-sm transition",
                dragOver === i && dragFrom !== i ? "border-neon-cyan bg-cyan-400/10" : "border-white/10",
                dragFrom === i && "opacity-40", sortable && "cursor-grab active:cursor-grabbing")}>
              {sortable && <GripVertical className="h-4 w-4 shrink-0 text-zinc-600" aria-hidden="true" />}
              <span className="w-6 text-center text-xs text-zinc-500">{i + 1}</span>
              <FileThumb file={f} />
              <span className="flex-1 truncate">{f.name}</span>
              <span className="text-xs text-zinc-500">{bytes(f.size)}</span>
              {canPreview(f) && <button type="button" aria-label={`Preview ${f.name}`} title="Preview" onClick={() => setPreview(f)} className="rounded p-1 hover:bg-white/10"><Eye className="h-4 w-4" /></button>}
              {files.length > 1 && (<>
                <button type="button" aria-label={`Move ${f.name} up`} disabled={i === 0 || disabled} onClick={() => move(i, -1)} className="rounded p-1 hover:bg-white/10 disabled:opacity-30"><ArrowUp className="h-4 w-4" /></button>
                <button type="button" aria-label={`Move ${f.name} down`} disabled={i === files.length - 1 || disabled} onClick={() => move(i, 1)} className="rounded p-1 hover:bg-white/10 disabled:opacity-30"><ArrowDown className="h-4 w-4" /></button>
              </>)}
              <button type="button" aria-label={`Remove ${f.name}`} disabled={disabled} onClick={() => setFiles(files.filter((_, k) => k !== i))} className="rounded p-1 hover:bg-white/10"><Trash2 className="h-4 w-4 text-rose-300" /></button>
            </li>
          ))}
        </ol>
      )}
      {preview && <FilePreview file={preview} onClose={() => setPreview(null)} />}
    </div>
  );
}

// Stable React keys even when the same file is added twice.
const keys = new WeakMap<File, number>();
let nextKey = 0;
const fileKey = (f: File) => { if (!keys.has(f)) keys.set(f, nextKey++); return keys.get(f)!; };

/** Small preview for the file list: the image itself, or the first page of a PDF. */
function FileThumb({ file }: { file: File }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  const canvas = useRef<HTMLCanvasElement>(null);
  const isImage = file.type.startsWith("image/");
  const isPdf = isPdfFile(file);

  useEffect(() => {
    if (!isImage) return;
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file, isImage]);

  useEffect(() => {
    if (!isPdf) return;
    let live = true;
    let destroy: (() => void) | undefined;
    import("@/lib/pdfPreview")
      .then(async ({ openPdf, renderPage }) => {
        const pdf = await openPdf(file);
        destroy = () => pdf.doc.destroy();
        if (live && canvas.current) await renderPage(pdf, 1, canvas.current, 40);
      })
      .catch(() => live && setFailed(true))
      .finally(() => destroy?.());
    return () => { live = false; };
  }, [file, isPdf]);

  const box = "h-12 w-10 shrink-0 rounded bg-white/5 object-contain";
  if (isImage && url && !failed) return <img src={url} alt="" onError={() => setFailed(true)} className={box} />;
  if (isPdf && !failed) return <canvas ref={canvas} aria-hidden="true" className="h-12 w-10 shrink-0 rounded bg-white/5 object-contain" />;
  return <span className={cn(box, "grid place-items-center")} aria-hidden="true"><FileText className="h-5 w-5 text-zinc-500" /></span>;
}
