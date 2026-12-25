import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/cn";
import { fitBox, photoRatio } from "@/lib/examPhoto";

/** photo: a crop box locked to the exam photo's width:height, in the crop_* options. */
export type ImageMode = "crop" | "rotate" | "resize" | "photo";
const CROP_KEYS = { l: "left", t: "top", w: "width", h: "height" } as const;
const PHOTO_KEYS = { l: "crop_left", t: "crop_top", w: "crop_width", h: "crop_height" } as const;
type Keys = typeof CROP_KEYS | typeof PHOTO_KEYS;
type Opts = Record<string, unknown>;
type Props = { files: File[]; mode: ImageMode; opts: Opts; setOpts: (o: Opts) => void; disabled?: boolean };

function useObjectUrl(file: File | undefined) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!file) return setUrl(null);
    const u = URL.createObjectURL(file);
    setUrl(u);
    return () => URL.revokeObjectURL(u);
  }, [file]);
  return url;
}

/** Previews of the uploaded image(s) for the image tools. Previews stay in the browser. */
export function ImageEditor({ files, mode, opts, setOpts, disabled }: Props) {
  const file = files[0];
  const url = useObjectUrl(file);
  const [size, setSize] = useState<{ w: number; h: number } | null>(null);
  const [broken, setBroken] = useState(false);
  useEffect(() => { setSize(null); setBroken(false); }, [file]);
  const ratio = mode === "photo" ? photoRatio(opts) : null;

  // photo: keep the box in the photo's shape; a new shape keeps the box's centre and fits it inside the picture
  useEffect(() => {
    if (mode !== "photo" || !size || !ratio) return;
    const w = Number(opts.crop_width) || 0, h = Number(opts.crop_height) || 0;
    if (w > 0 && h > 0 && Math.abs(w / h - ratio) / ratio < 0.02) return;
    const b = w > 0 && h > 0
      ? fitBox(size, ratio, (Number(opts.crop_left) || 0) + w / 2, (Number(opts.crop_top) || 0) + h / 2, Math.max(h, w / ratio))
      : fitBox(size, ratio);
    setOpts({ ...opts, crop_left: b.l, crop_top: b.t, crop_width: b.w, crop_height: b.h });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, size, ratio]);

  if (!file || !url) return null;
  if (broken) return <p className="text-sm text-zinc-400">Your browser can't preview this image format, but it can still be processed.</p>;

  const onLoad = (e: React.SyntheticEvent<HTMLImageElement>) => {
    const img = e.currentTarget;
    const s = { w: img.naturalWidth, h: img.naturalHeight };
    setSize(s);
    // crop: start with a centred box covering 80% of the image, unless the user already typed values
    if (mode === "crop" && Number(opts.left) === 0 && Number(opts.top) === 0 && Number(opts.width) === 100 && Number(opts.height) === 100) {
      setOpts({ ...opts, left: Math.round(s.w * 0.1), top: Math.round(s.h * 0.1), width: Math.round(s.w * 0.8), height: Math.round(s.h * 0.8) });
    }
  };

  const img = <img src={url} alt="Preview of your image" onLoad={onLoad} onError={() => setBroken(true)} draggable={false} className="block max-h-[28rem] w-auto max-w-full select-none" />;

  if (mode === "crop") {
    return (
      <div className="space-y-2">
        <p className="text-sm text-zinc-400">Drag the box to move it and the corners to resize it. You can also type exact pixel values below.</p>
        <div className="flex justify-center rounded-2xl border border-white/10 bg-[repeating-conic-gradient(#27272a_0_25%,#18181b_0_50%)] bg-[length:20px_20px] p-3">
          <CropArea size={size} opts={opts} setOpts={setOpts} disabled={disabled}>{img}</CropArea>
        </div>
        {size && <p className="text-xs text-mute">Image: {size.w} × {size.h} px · Crop: {String(opts.width)} × {String(opts.height)} px</p>}
      </div>
    );
  }

  if (mode === "photo") {
    return (
      <div className="space-y-2">
        <p className="text-sm text-zinc-400">Drag the box over your face and pull a corner to resize it. It keeps the shape of the size below; only what is inside is kept.</p>
        <div className="flex justify-center rounded-2xl border border-white/10 bg-[repeating-conic-gradient(#27272a_0_25%,#18181b_0_50%)] bg-[length:20px_20px] p-3">
          <CropArea size={size} opts={opts} setOpts={setOpts} disabled={disabled} keys={PHOTO_KEYS} ratio={ratio ?? undefined} label="Photo crop area">{img}</CropArea>
        </div>
      </div>
    );
  }

  if (mode === "rotate") {
    const a = String(opts.angle ?? "90");
    const transform = a === "flip_h" ? "scaleX(-1)" : a === "flip_v" ? "scaleY(-1)" : `rotate(${a}deg)`;
    const sideways = a === "90" || a === "270";
    return (
      <div className="space-y-2">
        <p className="text-sm text-zinc-400">Preview of the result{files.length > 1 ? ` (first of ${files.length} images; all get the same rotation)` : ""}:</p>
        <div className="flex min-h-[18rem] items-center justify-center overflow-hidden rounded-2xl border border-white/10 bg-black/20 p-6">
          <img src={url} alt="Preview of your rotated image" onError={() => setBroken(true)}
            className={cn("block w-auto max-w-full transition-transform duration-300", sideways ? "max-h-[16rem]" : "max-h-[24rem]")} style={{ transform }} />
        </div>
      </div>
    );
  }

  // resize: show the original size and what the options produce
  const out = size ? resizeResult(size, opts) : null;
  return (
    <div className="flex flex-wrap items-center gap-4 rounded-2xl border border-white/10 bg-black/20 p-3">
      <img src={url} alt="Preview of your image" onLoad={onLoad} onError={() => setBroken(true)} className="h-24 w-auto max-w-[10rem] rounded object-contain" />
      {size && (
        <div className="text-sm">
          <p className="text-zinc-400">Original: <span className="text-zinc-100">{size.w} × {size.h} px</span>{files.length > 1 && <span className="text-mute"> (first of {files.length})</span>}</p>
          {out && <p className="text-zinc-400">Result: <span className="text-lime-200">{out.w} × {out.h} px</span></p>}
        </div>
      )}
    </div>
  );
}

/** Same rules as the server's image_resize processor. */
export function resizeResult(s: { w: number; h: number }, o: Opts): { w: number; h: number } | null {
  const pct = Math.trunc(Number(o.percent) || 0);
  let w = Math.trunc(Number(o.width) || 0), h = Math.trunc(Number(o.height) || 0);
  if (pct) return { w: Math.max(1, Math.floor((s.w * pct) / 100)), h: Math.max(1, Math.floor((s.h * pct) / 100)) };
  if (w && h && o.keep_ratio !== false) { const r = Math.min(w / s.w, h / s.h); return { w: Math.max(1, Math.round(s.w * r)), h: Math.max(1, Math.round(s.h * r)) }; }
  if (w && !h) return { w, h: Math.max(1, Math.round((s.h * w) / s.w)) };
  if (h && !w) return { w: Math.max(1, Math.round((s.w * h) / s.h)), h };
  if (w && h) return { w, h };
  return null;
}

type Drag = { kind: "move" | "nw" | "ne" | "sw" | "se"; x: number; y: number; start: { l: number; t: number; w: number; h: number } };

type CropProps = {
  size: { w: number; h: number } | null; opts: Opts; setOpts: (o: Opts) => void; disabled?: boolean; children: React.ReactNode;
  keys?: Keys; ratio?: number; label?: string;
};

function CropArea({ size, opts, setOpts, disabled, children, keys = CROP_KEYS, ratio, label = "Crop area" }: CropProps) {
  const box = useRef<HTMLDivElement>(null);
  const drag = useRef<Drag | null>(null);
  const [scale, setScale] = useState(1); // displayed px per image px

  useEffect(() => {
    const el = box.current;
    if (!el || !size) return;
    const ro = new ResizeObserver(() => setScale(el.clientWidth / size.w));
    ro.observe(el);
    return () => ro.disconnect();
  }, [size]);

  if (!size) return <div ref={box} className="relative">{children}</div>;
  const r = { l: Number(opts[keys.l]) || 0, t: Number(opts[keys.t]) || 0, w: Number(opts[keys.w]) || 1, h: Number(opts[keys.h]) || 1 };

  const start = (kind: Drag["kind"]) => (e: React.PointerEvent) => {
    if (disabled) return;
    e.preventDefault(); e.stopPropagation();
    (e.target as Element).setPointerCapture(e.pointerId);
    drag.current = { kind, x: e.clientX, y: e.clientY, start: r };
  };
  const moveTo = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const dx = (e.clientX - d.x) / scale, dy = (e.clientY - d.y) / scale;
    let { l, t, w, h } = d.start;
    if (ratio && d.kind !== "move") {
      ({ l, t, w, h } = lockedResize(d.start, d.kind, dx, dy, ratio, size));
    } else if (d.kind === "move") { l += dx; t += dy; }
    else {
      if (d.kind.includes("w")) { l += dx; w -= dx; }
      if (d.kind.includes("e")) w += dx;
      if (d.kind.includes("n")) { t += dy; h -= dy; }
      if (d.kind === "sw" || d.kind === "se") h += dy;
    }
    if (d.kind === "move") { l = clamp(l, 0, size.w - w); t = clamp(t, 0, size.h - h); }
    else if (!ratio) {
      if (l < 0) { w += l; l = 0; }
      if (t < 0) { h += t; t = 0; }
      w = clamp(w, 1, size.w - l); h = clamp(h, 1, size.h - t);
    }
    setOpts({ ...opts, [keys.l]: Math.round(l), [keys.t]: Math.round(t), [keys.w]: Math.round(w), [keys.h]: Math.round(h) });
  };
  const end = () => { drag.current = null; };

  const s = { left: r.l * scale, top: r.t * scale, width: r.w * scale, height: r.h * scale };
  return (
    <div ref={box} className="relative touch-none select-none" onPointerMove={moveTo} onPointerUp={end} onPointerCancel={end}>
      {children}
      {/* darken everything outside the crop box (clipped to the image) */}
      <div className="pointer-events-none absolute inset-0 overflow-hidden">
        <div className="absolute shadow-[0_0_0_9999px_rgba(0,0,0,0.55)]" style={s} />
      </div>
      <div role="group" aria-label={label} onPointerDown={start("move")}
        className={cn("absolute border-2 border-neon-cyan", disabled ? "cursor-default" : "cursor-move")} style={s}>
        <div className="pointer-events-none absolute inset-0 grid grid-cols-3 grid-rows-3">
          {Array.from({ length: 9 }, (_, i) => <span key={i} className="border border-white/15" />)}
        </div>
        {(["nw", "ne", "sw", "se"] as const).map((k) => (
          <span key={k} onPointerDown={start(k)} aria-hidden="true"
            className={cn("absolute h-4 w-4 rounded-sm border-2 border-ink-950 bg-neon-cyan",
              k[0] === "n" ? "-top-2" : "-bottom-2", k[1] === "w" ? "-left-2" : "-right-2",
              k === "nw" || k === "se" ? "cursor-nwse-resize" : "cursor-nesw-resize")} />
        ))}
      </div>
    </div>
  );
}

const clamp = (v: number, lo: number, hi: number) => Math.min(Math.max(v, lo), Math.max(lo, hi));

/** Resize from a corner keeping width ÷ height: the opposite corner stays put and the box stays inside the image. */
export function lockedResize(start: { l: number; t: number; w: number; h: number }, corner: "nw" | "ne" | "sw" | "se",
  dx: number, dy: number, ratio: number, img: { w: number; h: number }) {
  const east = corner[1] === "e", south = corner[0] === "s";
  const ax = east ? start.l : start.l + start.w, ay = south ? start.t : start.t + start.h; // fixed corner
  const byX = start.w + (east ? dx : -dx), byY = (start.h + (south ? dy : -dy)) * ratio;
  let w = Math.abs(byX - start.w) >= Math.abs(byY - start.w) ? byX : byY; // follow the larger movement
  const room = Math.min(east ? img.w - ax : ax, (south ? img.h - ay : ay) * ratio);
  w = clamp(w, Math.min(room, Math.max(40, Math.min(img.w, img.h * ratio) * 0.15)), room); // never smaller than 15% of what fits
  const h = w / ratio;
  return { l: east ? ax : ax - w, t: south ? ay : ay - h, w, h };
}
