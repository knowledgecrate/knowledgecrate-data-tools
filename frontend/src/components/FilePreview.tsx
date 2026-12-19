import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { PageEditor } from "@/components/PageEditor";

export const isPdfFile = (f: { name: string; type: string }) => f.type === "application/pdf" || f.name.toLowerCase().endsWith(".pdf");
export const isImageFile = (f: { type: string }) => f.type.startsWith("image/");
export const canPreview = (f: { name: string; type: string }) => isPdfFile(f) || isImageFile(f);

const noop = () => undefined;

/** Full-screen look at one file (all PDF pages, or the image at full size). Read locally, nothing uploaded. */
export function FilePreview({ file, onClose }: { file: File; onClose: () => void }) {
  const close = useRef<HTMLButtonElement>(null);
  const [url, setUrl] = useState<string | null>(null);
  const image = isImageFile(file);

  useEffect(() => {
    if (!image) return;
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file, image]);

  useEffect(() => {
    close.current?.focus();
    // the page zoom inside handles its own Escape; only close here when nothing above us is open
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !document.querySelector("[data-zoom]")) onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div role="dialog" aria-modal="true" aria-label={`Preview of ${file.name}`} className="fixed inset-0 z-40 flex flex-col bg-black/85 backdrop-blur" onClick={onClose}>
      <div className="flex items-center justify-between gap-3 p-3 text-sm text-zinc-200" onClick={(e) => e.stopPropagation()}>
        <span className="truncate">{file.name}</span>
        <button ref={close} type="button" aria-label="Close preview" onClick={onClose}
          className="rounded p-1 hover:bg-white/10 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-neon-cyan"><X className="h-5 w-5" /></button>
      </div>
      <div className="flex-1 overflow-auto p-4" onClick={(e) => e.stopPropagation()}>
        {image
          ? url && <img src={url} alt={`Preview of ${file.name}`} className="m-auto max-h-full max-w-full rounded bg-[repeating-conic-gradient(#3f3f46_0_25%,#27272a_0_50%)] bg-[length:16px_16px] object-contain" />
          : <div className="mx-auto max-w-5xl"><PageEditor file={file} mode="view" opts={{}} setOpts={noop} /></div>}
      </div>
    </div>
  );
}
