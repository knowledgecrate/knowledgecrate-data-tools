import { useEffect, useRef, useState } from "react";
import { Eye, FileText, Loader2 } from "lucide-react";
import type { Job, JobOut } from "@/lib/types";
import { bytes } from "@/lib/format";
import { FilePreview, canPreview, isPdfFile } from "@/components/FilePreview";

const MAX_PREVIEW_BYTES = 25 * 1048576; // larger results are only downloaded, not loaded into the page
const MAX_PREVIEWS = 8;

/** Shrink/grow summary for tools whose point is the file size (compress), e.g. "12 MB → 3 MB, 75% smaller". */
export function sizeChange(before: number, after: number): string | null {
  if (!before || !after) return null;
  const pct = Math.round((1 - after / before) * 100);
  const tail = pct > 0 ? `${pct}% smaller` : pct < 0 ? `${-pct}% larger` : "about the same size";
  return `${bytes(before)} → ${bytes(after)}, ${tail}`;
}

/**
 * Thumbnails of a finished job's PDF and image results. Files are fetched with the retrieval token
 * in a header (never in the URL), kept in memory only, and released when the view closes.
 */
export function ResultPreview({ job, token, large }: { job: Job; token: string; large?: boolean }) {
  const outs = job.outputs.filter((o) => o.size <= MAX_PREVIEW_BYTES && canPreview({ name: o.name, type: o.mime })).slice(0, MAX_PREVIEWS);
  const [open, setOpen] = useState<File | null>(null);
  if (!outs.length) return null;
  return (
    <section aria-label="Result preview" className="space-y-2">
      <p className="text-sm font-semibold text-zinc-300">Preview</p>
      <ul className="flex flex-wrap gap-3">
        {outs.map((o) => <ResultThumb key={o.id} jobId={job.id} out={o} token={token} onOpen={setOpen} large={large} />)}
      </ul>
      {open && <FilePreview file={open} onClose={() => setOpen(null)} />}
    </section>
  );
}

function ResultThumb({ jobId, out, token, onOpen, large }: { jobId: string; out: JobOut; token: string; onOpen: (f: File) => void; large?: boolean }) {
  const [file, setFile] = useState<File | null>(null);
  const [url, setUrl] = useState<string | null>(null);
  const [pages, setPages] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);
  const canvas = useRef<HTMLCanvasElement>(null);
  const pdf = isPdfFile({ name: out.name, type: out.mime });

  useEffect(() => {
    let live = true;
    let objectUrl: string | null = null;
    let destroy: (() => void) | undefined;
    (async () => {
      const r = await fetch(`/api/v1/jobs/${jobId}/files/${out.id}`, { headers: { "X-Retrieval-Token": token }, credentials: "same-origin", cache: "no-store" });
      if (!r.ok) throw new Error(String(r.status));
      const f = new File([await r.blob()], out.name, { type: out.mime });
      if (!live) return;
      setFile(f);
      if (pdf) {
        const { openPdf, renderPage } = await import("@/lib/pdfPreview");
        const d = await openPdf(f);
        destroy = () => d.doc.destroy();
        if (!live) return;
        setPages(d.numPages);
        if (canvas.current) await renderPage(d, 1, canvas.current, 120);
      } else {
        objectUrl = URL.createObjectURL(f);
        setUrl(objectUrl);
      }
    })()
      .catch(() => live && setFailed(true))
      .finally(() => destroy?.());
    return () => { live = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [jobId, out.id, out.name, out.mime, token, pdf]);

  const ready = !!file && (pdf ? pages !== null : !!url);
  return (
    <li className={large ? "w-full max-w-sm" : "w-36"}>
      <button type="button" disabled={!ready} onClick={() => file && onOpen(file)} aria-label={`Preview ${out.name}`}
        className={`group relative grid ${large ? "min-h-32 w-full" : "h-44 w-36"} place-items-center overflow-hidden rounded-xl border border-white/10 bg-black/30 p-2 hover:border-neon-cyan focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neon-cyan disabled:cursor-default`}>
        {failed ? <FileText className="h-8 w-8 text-mute" aria-hidden="true" />
          : pdf ? <canvas ref={canvas} aria-hidden="true" className="max-h-full max-w-full rounded bg-white shadow" />
          : url ? <img src={url} alt="" className={`${large ? "max-h-80" : "max-h-full"} max-w-full rounded object-contain`} />
          : null}
        {!ready && !failed && <Loader2 className="absolute h-5 w-5 animate-spin text-zinc-400" aria-hidden="true" />}
        {ready && <span className="absolute bottom-1.5 right-1.5 rounded-full bg-black/70 p-1 opacity-0 transition group-hover:opacity-100"><Eye className="h-3.5 w-3.5" /></span>}
      </button>
      <p className="mt-1 truncate text-xs text-zinc-400" title={out.name}>{out.name}</p>
      <p className="text-xs text-mute">{failed ? "No preview" : pages !== null ? `${pages} page${pages === 1 ? "" : "s"} · ${bytes(out.size)}` : bytes(out.size)}</p>
    </li>
  );
}
