// Pure helpers for the in-browser Sign PDF and Add text to image tools (no DOM, so they are unit-tested).

/** A box on a page or image, as fractions (0–1) of what the user sees, measured from the top-left. */
export type Box = { x: number; y: number; w: number; h: number };

/** Where to draw an image with pdf-lib so it fills `box` on the page as shown (cropbox + /Rotate applied). */
export function pdfPlacement(box: Box, page: { x: number; y: number; width: number; height: number; rotation: number }) {
  const r = ((page.rotation % 360) + 360) % 360;
  const { width: w, height: h } = page;
  const sideways = r === 90 || r === 270;
  const VW = sideways ? h : w, VH = sideways ? w : h;
  const X = box.x * VW, Y = box.y * VH, BW = box.w * VW, BH = box.h * VH;
  // anchor = the image's bottom-left corner in PDF space; pdf-lib rotates the image anticlockwise around it
  const [ax, ay] =
    r === 90 ? [Y + BH, X] :
    r === 180 ? [w - X, Y + BH] :
    r === 270 ? [w - Y - BH, h - X] :
    [X, h - Y - BH];
  return { x: page.x + ax, y: page.y + ay, width: BW, height: BH, rotate: r };
}

/** Bounding box of pixels whose alpha is above `min`, or null for an empty picture. */
export function inkBounds(data: Uint8ClampedArray, width: number, height: number, min = 8) {
  let x0 = width, y0 = height, x1 = -1, y1 = -1;
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (data[(y * width + x) * 4 + 3] > min) {
        if (x < x0) x0 = x;
        if (x > x1) x1 = x;
        if (y < y0) y0 = y;
        if (y > y1) y1 = y;
      }
    }
  }
  return x1 < 0 ? null : { x: x0, y: y0, w: x1 - x0 + 1, h: y1 - y0 + 1 };
}

/** Make near-white pixels transparent (for a signature photographed or scanned on white paper), with a soft edge. */
export function whiteToTransparent(data: Uint8ClampedArray, from = 200, to = 245) {
  for (let i = 0; i < data.length; i += 4) {
    const light = Math.min(data[i], data[i + 1], data[i + 2]);
    if (light >= to) data[i + 3] = 0;
    else if (light > from) data[i + 3] = Math.round(data[i + 3] * (to - light) / (to - from));
  }
  return data;
}

/** Keep a box inside the page/image (0–1) without changing its size, unless it is bigger than the page. */
export function clampBox(b: Box): Box {
  const w = Math.min(1, Math.max(0.01, b.w)), h = Math.min(1, Math.max(0.01, b.h));
  return { w, h, x: Math.min(1 - w, Math.max(0, b.x)), y: Math.min(1 - h, Math.max(0, b.y)) };
}

/** A box `width` wide (fraction of the page) for a picture with aspect `ratio` (w/h), centred on the page. */
export function centredBox(width: number, ratio: number, pageRatio: number): Box {
  const w = Math.min(0.9, width);
  const h = Math.min(0.9, (w / ratio) * pageRatio); // pageRatio = page width / page height
  return clampBox({ x: (1 - w) / 2, y: (1 - h) / 2, w, h });
}

export const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "23 Dec 2026": the same date style as the Stamp PDF tool. */
export const shortDate = (d: Date) => `${String(d.getDate()).padStart(2, "0")} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;

/** Stamps shared by Add text to image (the same words and colours as Stamp PDF). */
export const STAMPS: Record<string, { text: string; colour: string }> = {
  approved: { text: "APPROVED", colour: "#1e7b34" },
  paid: { text: "PAID", colour: "#1e7b34" },
  received: { text: "RECEIVED", colour: "#1f4fbf" },
  draft: { text: "DRAFT", colour: "#808080" },
  confidential: { text: "CONFIDENTIAL", colour: "#c00000" },
  copy: { text: "COPY", colour: "#1f4fbf" },
  original: { text: "ORIGINAL", colour: "#1f4fbf" },
  rejected: { text: "REJECTED", colour: "#c00000" },
  void: { text: "VOID", colour: "#c00000" },
  urgent: { text: "URGENT", colour: "#c00000" },
};

/** "#abc" or "#aabbcc" → [r, g, b], or null. */
export function hexColour(v: string): [number, number, number] | null {
  const m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(v.trim());
  if (!m) return null;
  const s = m[1].length === 3 ? m[1].split("").map((c) => c + c).join("") : m[1];
  return [0, 2, 4].map((i) => parseInt(s.slice(i, i + 2), 16)) as [number, number, number];
}

/** File name for a result: "scan.pdf" + "signed" → "scan-signed.pdf". */
export function outName(name: string, suffix: string, ext: string) {
  const stem = name.replace(/\.[^.]+$/, "").trim() || "file";
  return `${stem}-${suffix}.${ext}`;
}
