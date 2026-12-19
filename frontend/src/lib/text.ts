export function words(s: string) { return s.trim() ? s.trim().split(/\s+/u).length : 0; }
export function stats(s: string) {
  return {
    words: words(s),
    characters: [...s].length,
    charactersNoSpaces: [...s.replace(/\s/gu, "")].length,
    lines: s ? s.split("\n").length : 0,
    sentences: (s.match(/[^.!?]+[.!?]+/g) || []).length,
    paragraphs: s.split(/\n\s*\n/).filter((p) => p.trim()).length,
    readingMinutes: Math.max(0, Math.ceil(words(s) / 225)),
  };
}
export function splitWords(s: string): string[] {
  return s.replace(/([a-z0-9])([A-Z])/g, "$1 $2").split(/[^A-Za-z0-9]+/).filter(Boolean);
}
export const cases: Record<string, (s: string) => string> = {
  upper: (s) => s.toUpperCase(),
  lower: (s) => s.toLowerCase(),
  title: (s) => s.toLowerCase().replace(/\b\p{L}/gu, (c) => c.toUpperCase()),
  sentence: (s) => s.toLowerCase().replace(/(^\s*\p{L}|[.!?]\s+\p{L})/gu, (c) => c.toUpperCase()),
  camel: (s) => splitWords(s).map((w, i) => (i ? w[0].toUpperCase() + w.slice(1).toLowerCase() : w.toLowerCase())).join(""),
  pascal: (s) => splitWords(s).map((w) => w[0].toUpperCase() + w.slice(1).toLowerCase()).join(""),
  snake: (s) => splitWords(s).map((w) => w.toLowerCase()).join("_"),
  kebab: (s) => splitWords(s).map((w) => w.toLowerCase()).join("-"),
  constant: (s) => splitWords(s).map((w) => w.toUpperCase()).join("_"),
};
export function sortLines(s: string, mode: "az" | "za" | "num" | "len" | "rev", caseInsensitive = true, trim = false): string {
  let lines = s.split("\n");
  if (trim) lines = lines.map((l) => l.trim());
  const coll = new Intl.Collator(undefined, { sensitivity: caseInsensitive ? "base" : "variant", numeric: true });
  switch (mode) {
    case "az": return lines.sort(coll.compare).join("\n");
    case "za": return lines.sort(coll.compare).reverse().join("\n");
    case "num": return lines.sort((a, b) => (parseFloat(a) || 0) - (parseFloat(b) || 0)).join("\n");
    case "len": return lines.sort((a, b) => a.length - b.length).join("\n");
    case "rev": return lines.reverse().join("\n");
  }
}
export function dedupeLines(s: string, caseInsensitive = false, trim = true, dropEmpty = false) {
  const seen = new Set<string>();
  const out: string[] = [];
  let removed = 0;
  for (const line of s.split("\n")) {
    const l = trim ? line.trim() : line;
    if (dropEmpty && !l) { removed++; continue; }
    const key = caseInsensitive ? l.toLowerCase() : l;
    if (seen.has(key)) { removed++; continue; }
    seen.add(key);
    out.push(l);
  }
  return { text: out.join("\n"), removed };
}
export function b64encode(s: string) {
  const bytes = new TextEncoder().encode(s);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}
export function b64decode(s: string, urlSafe = false) {
  let t = s.trim().replace(/\s+/g, "");
  if (urlSafe || /[-_]/.test(t)) t = t.replace(/-/g, "+").replace(/_/g, "/");
  while (t.length % 4) t += "=";
  const bin = atob(t);
  return new TextDecoder("utf-8", { fatal: true }).decode(Uint8Array.from(bin, (c) => c.charCodeAt(0)));
}
export function htmlEscape(s: string) {
  return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
}
export function htmlUnescape(s: string) {
  // DOMParser in a detached document: scripts never execute, nothing is fetched
  const doc = new DOMParser().parseFromString(`<!doctype html><body><textarea>${s.replace(/</g, "&lt;")}</textarea>`, "text/html");
  return doc.querySelector("textarea")!.value;
}
export async function hash(alg: "SHA-1" | "SHA-256" | "SHA-384" | "SHA-512", s: string) {
  const buf = await crypto.subtle.digest(alg, new TextEncoder().encode(s));
  return Array.from(new Uint8Array(buf)).map((b) => b.toString(16).padStart(2, "0")).join("");
}
