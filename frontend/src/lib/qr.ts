// QR code payloads and rendering. Everything runs in the browser.
import qrcode from "qrcode-generator";

// The library's default turns each character into one byte (Latin-1). Use UTF-8 so Hindi, emoji etc. work.
qrcode.stringToBytes = qrcode.stringToBytesFuncs["UTF-8"];

export type Ecc = "L" | "M" | "Q" | "H";

/** Wi-Fi: \ ; , : " are escaped with a backslash (ZXing format, read by Android and iOS cameras). */
const wifiEsc = (s: string) => s.replace(/([\\;,:"])/g, "\\$1");
export function wifiPayload(ssid: string, password: string, security: "WPA" | "WEP" | "nopass", hidden = false) {
  const pw = security === "nopass" ? "" : `P:${wifiEsc(password)};`;
  return `WIFI:T:${security};S:${wifiEsc(ssid)};${pw}${hidden ? "H:true;" : ""};`;
}

export function emailPayload(to: string, subject: string, body: string) {
  const q = [subject && `subject=${encodeURIComponent(subject)}`, body && `body=${encodeURIComponent(body)}`].filter(Boolean).join("&");
  return `mailto:${to.trim()}${q ? `?${q}` : ""}`;
}

export const telPayload = (phone: string) => `tel:${phone.replace(/[^\d+]/g, "")}`;
export const smsPayload = (phone: string, text: string) => `SMSTO:${phone.replace(/[^\d+]/g, "")}:${text}`;

/** vCard 3.0 text values escape \ , ; and newlines. */
const vEsc = (s: string) => s.replace(/\\/g, "\\\\").replace(/([,;])/g, "\\$1").replace(/\r?\n/g, "\\n");
export type Contact = { first: string; last: string; org?: string; title?: string; phone?: string; email?: string; url?: string; address?: string };
export function vcardPayload(c: Contact) {
  const lines = ["BEGIN:VCARD", "VERSION:3.0", `N:${vEsc(c.last)};${vEsc(c.first)};;;`, `FN:${vEsc(`${c.first} ${c.last}`.trim())}`];
  if (c.org) lines.push(`ORG:${vEsc(c.org)}`);
  if (c.title) lines.push(`TITLE:${vEsc(c.title)}`);
  if (c.phone) lines.push(`TEL;TYPE=CELL:${c.phone.replace(/[^\d+]/g, "")}`);
  if (c.email) lines.push(`EMAIL:${vEsc(c.email.trim())}`);
  if (c.url) lines.push(`URL:${vEsc(c.url.trim())}`);
  if (c.address) lines.push(`ADR;TYPE=WORK:;;${vEsc(c.address)};;;;`);
  lines.push("END:VCARD");
  return lines.join("\r\n");
}

/** UPI payment request (NPCI deep link). Amount optional; INR only. */
export const UPI_ID = /^[\w.-]{2,256}@[a-zA-Z][a-zA-Z0-9.-]{1,64}$/;
export function upiPayload(vpa: string, name: string, amount?: string, note?: string) {
  const p = new URLSearchParams({ pa: vpa.trim(), pn: name.trim() });
  if (amount && Number(amount) > 0) p.set("am", Number(amount).toFixed(2));
  p.set("cu", "INR");
  if (note) p.set("tn", note.slice(0, 80));
  return `upi://pay?${p.toString().replace(/\+/g, "%20")}`;
}

/** Module matrix (true = dark). Throws "too long" if the data doesn't fit a version-40 code. */
export function qrMatrix(text: string, ecc: Ecc): boolean[][] {
  const q = qrcode(0, ecc);
  q.addData(text, "Byte");
  try { q.make(); } catch { throw new Error("That is too much data for one QR code. Shorten it or lower the error correction."); }
  const n = q.getModuleCount();
  return Array.from({ length: n }, (_, r) => Array.from({ length: n }, (_, c) => q.isDark(r, c)));
}

const COLOR = /^#[0-9a-fA-F]{6}$/;
export function qrSvg(m: boolean[][], fg = "#000000", bg = "#ffffff", margin = 4): string {
  const n = m.length, size = n + margin * 2;
  if (!COLOR.test(fg) || !COLOR.test(bg)) throw new Error("bad colour");
  let d = "";
  m.forEach((row, r) => row.forEach((dark, c) => { if (dark) d += `M${c + margin} ${r + margin}h1v1h-1z`; }));
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${size} ${size}" shape-rendering="crispEdges">` +
    `<rect width="${size}" height="${size}" fill="${bg}"/><path d="${d}" fill="${fg}"/></svg>`;
}

export function drawQr(canvas: HTMLCanvasElement, m: boolean[][], px: number, fg: string, bg: string, margin = 4) {
  const n = m.length + margin * 2;
  const cell = Math.max(1, Math.floor(px / n));
  canvas.width = canvas.height = cell * n;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.fillStyle = bg;
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.fillStyle = fg;
  m.forEach((row, r) => row.forEach((dark, c) => { if (dark) ctx.fillRect((c + margin) * cell, (r + margin) * cell, cell, cell); }));
}

/** Rough contrast check: scanners need a dark code on a light background. */
export function lowContrast(fg: string, bg: string) {
  const lum = (h: string) => {
    const [r, g, b] = [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255).map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const a = lum(fg), b = lum(bg);
  return a >= b || (b + 0.05) / (a + 0.05) < 3;
}
