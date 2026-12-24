// Canvas drawing shared by Sign PDF and Add text to image: text, stamps and pictures become
// trimmed canvases that are placed on a page or photo. Everything happens in the browser.
import dancing from "@fontsource/dancing-script/files/dancing-script-latin-400-normal.woff2?url";
import vibes from "@fontsource/great-vibes/files/great-vibes-latin-400-normal.woff2?url";
import caveat from "@fontsource/caveat/files/caveat-latin-400-normal.woff2?url";
import { inkBounds } from "@/lib/sign";

export const FONTS = {
  sans: { label: "Sans", css: '"Inter Variable", system-ui, sans-serif' },
  display: { label: "Display", css: '"Space Grotesk Variable", "Inter Variable", sans-serif' },
  serif: { label: "Serif", css: 'Georgia, "Times New Roman", serif' },
  mono: { label: "Typewriter", css: '"Courier New", ui-monospace, monospace' },
  script: { label: "Handwriting: flowing", css: '"KC Dancing", cursive', url: dancing, family: "KC Dancing" },
  vibes: { label: "Handwriting: elegant", css: '"KC Vibes", cursive', url: vibes, family: "KC Vibes" },
  caveat: { label: "Handwriting: casual", css: '"KC Caveat", cursive', url: caveat, family: "KC Caveat" },
} as const;
export type FontKey = keyof typeof FONTS;
export const HANDWRITING: FontKey[] = ["script", "vibes", "caveat"];

const loading = new Map<string, Promise<unknown>>();
/** Load a font before drawing with it (a canvas silently falls back to another font otherwise). */
export function loadFont(key: FontKey, bold = false) {
  const f = FONTS[key];
  const id = `${key}${bold ? "b" : ""}`;
  if (!loading.has(id)) {
    const p = "url" in f
      ? new FontFace(f.family, `url(${f.url})`).load().then((face) => { document.fonts.add(face); })
      : document.fonts.load(`${bold ? 700 : 400} 40px ${f.css}`);
    loading.set(id, p.catch(() => undefined));
  }
  return loading.get(id)!;
}

export type TextSpec = {
  text: string;
  font: FontKey;
  colour: string;
  bold?: boolean;
  align?: "left" | "center" | "right";
  /** Degrees, clockwise. */
  rotation?: number;
  /** Rubber-stamp frame around the text. */
  stamp?: boolean;
  /** Smaller second line under a stamp. */
  date?: string;
  /** Soft dark shadow, so light text stays readable on a photo. */
  shadow?: boolean;
  /** Filled band behind the text ("" = none). */
  band?: string;
};

const MAX_SIDE = 8000;

function canvas(w: number, h: number) {
  const c = document.createElement("canvas");
  c.width = Math.max(1, Math.min(MAX_SIDE, Math.ceil(w)));
  c.height = Math.max(1, Math.min(MAX_SIDE, Math.ceil(h)));
  return c;
}

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

/** Text (or a stamp) drawn at font size `px`, upright, with no empty margin beyond its padding. */
function drawText(s: TextSpec, px: number) {
  const lines = (s.stamp ? s.text.toUpperCase() : s.text).split("\n");
  const weight = s.bold || s.stamp ? 700 : 400;
  const font = `${weight} ${px}px ${FONTS[s.font].css}`;
  const dateFont = `700 ${px * 0.42}px ${FONTS[s.font].css}`;
  const m = canvas(1, 1).getContext("2d")!;
  m.font = font;
  const widths = lines.map((l) => m.measureText(l).width);
  m.font = dateFont;
  const dateW = s.date ? m.measureText(s.date).width : 0;
  const lineH = px * 1.22;
  const pad = s.stamp ? px * 0.5 : s.band ? px * 0.35 : px * 0.25;
  const textW = Math.max(dateW, ...widths, px * 0.3);
  const dateH = s.date ? px * 0.42 * 1.5 : 0;
  const W = textW + pad * 2, H = lines.length * lineH + dateH + pad * 2 - px * 0.1;
  const c = canvas(W, H);
  const ctx = c.getContext("2d")!;
  ctx.textBaseline = "middle";
  if (s.band) {
    ctx.fillStyle = s.band;
    roundRect(ctx, 0, 0, W, H, px * 0.2);
    ctx.fill();
  }
  if (s.stamp) {
    const outer = Math.max(2, px * 0.07), inner = Math.max(1, px * 0.025);
    ctx.strokeStyle = s.colour;
    ctx.lineWidth = outer;
    roundRect(ctx, outer / 2, outer / 2, W - outer, H - outer, px * 0.22);
    ctx.stroke();
    const gap = outer + px * 0.06;
    ctx.lineWidth = inner;
    roundRect(ctx, gap, gap, W - gap * 2, H - gap * 2, px * 0.14);
    ctx.stroke();
  }
  if (s.shadow) {
    ctx.shadowColor = "rgba(0,0,0,0.65)";
    ctx.shadowBlur = px * 0.12;
    ctx.shadowOffsetY = px * 0.03;
  }
  ctx.fillStyle = s.colour;
  ctx.font = font;
  const align = s.stamp ? "center" : s.align ?? "center";
  lines.forEach((l, i) => {
    const x = align === "left" ? pad : align === "right" ? W - pad - widths[i] : (W - widths[i]) / 2;
    ctx.fillText(l, x, pad + lineH * i + lineH / 2 - px * 0.05);
  });
  if (s.date) {
    ctx.font = dateFont;
    ctx.fillText(s.date, (W - dateW) / 2, pad + lines.length * lineH + dateH / 2 - px * 0.08);
  }
  return c;
}

/** Turn a canvas by `deg` (clockwise) onto a canvas just big enough to hold it. */
export function rotated(src: HTMLCanvasElement, deg: number) {
  const r = (((deg % 360) + 360) % 360) * Math.PI / 180;
  if (!r) return src;
  const cos = Math.abs(Math.cos(r)), sin = Math.abs(Math.sin(r));
  const c = canvas(src.width * cos + src.height * sin, src.width * sin + src.height * cos);
  const ctx = c.getContext("2d")!;
  ctx.translate(c.width / 2, c.height / 2);
  ctx.rotate(r);
  ctx.drawImage(src, -src.width / 2, -src.height / 2);
  return c;
}

/** Text or a stamp at font size `px`, turned by its rotation. */
export function renderText(s: TextSpec, px: number) {
  return rotated(drawText(s, Math.max(4, px)), s.rotation ?? 0);
}

/** A picture (image or canvas) scaled to at most `maxSide` pixels and turned by `deg`. */
export function renderPicture(src: CanvasImageSource & { width: number; height: number }, maxSide: number, deg = 0) {
  const k = Math.min(1, maxSide / Math.max(src.width, src.height));
  const c = canvas(src.width * k, src.height * k);
  c.getContext("2d")!.drawImage(src, 0, 0, c.width, c.height);
  return rotated(c, deg);
}

/** Crop a canvas to its visible pixels (null if nothing is drawn). */
export function trimmed(src: HTMLCanvasElement, margin = 2) {
  const ctx = src.getContext("2d")!;
  const b = inkBounds(ctx.getImageData(0, 0, src.width, src.height).data, src.width, src.height);
  if (!b) return null;
  const x = Math.max(0, b.x - margin), y = Math.max(0, b.y - margin);
  const w = Math.min(src.width - x, b.w + margin * 2), h = Math.min(src.height - y, b.h + margin * 2);
  const c = canvas(w, h);
  c.getContext("2d")!.drawImage(src, x, y, w, h, 0, 0, w, h);
  return c;
}

/** Read an image file the user picked (never uploaded). */
export function loadImage(file: File) {
  return new Promise<HTMLImageElement>((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => { resolve(img); setTimeout(() => URL.revokeObjectURL(url), 0); };
    img.onerror = () => { URL.revokeObjectURL(url); reject(new Error("This image can't be opened. Try a JPG, PNG or WebP file.")); };
    img.src = url;
  });
}

export const toBlob = (c: HTMLCanvasElement, type = "image/png", quality?: number) =>
  new Promise<Blob>((resolve, reject) => c.toBlob((b) => (b ? resolve(b) : reject(new Error("The picture could not be saved."))), type, quality));
