export type JsonResult = { ok: true; value: unknown } | { ok: false; error: string; line?: number; column?: number };

export function parseJson(text: string): JsonResult {
  try {
    return { ok: true, value: JSON.parse(text) };
  } catch (e) {
    const msg = (e as Error).message;
    const m = msg.match(/position (\d+)/);
    if (m) {
      const pos = Number(m[1]);
      const before = text.slice(0, pos);
      const line = before.split("\n").length;
      const column = pos - before.lastIndexOf("\n");
      return { ok: false, error: msg, line, column };
    }
    const lc = msg.match(/line (\d+) column (\d+)/);
    return { ok: false, error: msg, line: lc ? Number(lc[1]) : undefined, column: lc ? Number(lc[2]) : undefined };
  }
}

export function sortKeys(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(sortKeys);
  if (v && typeof v === "object") {
    return Object.fromEntries(Object.keys(v as object).sort().map((k) => [k, sortKeys((v as Record<string, unknown>)[k])]));
  }
  return v;
}

export type DiffEntry = { path: string; kind: "added" | "removed" | "changed"; left?: unknown; right?: unknown };

export function jsonDiff(a: unknown, b: unknown, path = "$", out: DiffEntry[] = []): DiffEntry[] {
  if (out.length > 5000) return out;
  const ta = Array.isArray(a) ? "array" : a === null ? "null" : typeof a;
  const tb = Array.isArray(b) ? "array" : b === null ? "null" : typeof b;
  if (ta !== tb) {
    out.push({ path, kind: "changed", left: a, right: b });
  } else if (ta === "array") {
    const x = a as unknown[], y = b as unknown[];
    for (let i = 0; i < Math.max(x.length, y.length); i++) {
      if (i >= x.length) out.push({ path: `${path}[${i}]`, kind: "added", right: y[i] });
      else if (i >= y.length) out.push({ path: `${path}[${i}]`, kind: "removed", left: x[i] });
      else jsonDiff(x[i], y[i], `${path}[${i}]`, out);
    }
  } else if (ta === "object") {
    const x = a as Record<string, unknown>, y = b as Record<string, unknown>;
    for (const k of new Set([...Object.keys(x), ...Object.keys(y)])) {
      const p = /^[A-Za-z_$][\w$]*$/.test(k) ? `${path}.${k}` : `${path}[${JSON.stringify(k)}]`;
      if (!(k in y)) out.push({ path: p, kind: "removed", left: x[k] });
      else if (!(k in x)) out.push({ path: p, kind: "added", right: y[k] });
      else jsonDiff(x[k], y[k], p, out);
    }
  } else if (a !== b) {
    out.push({ path, kind: "changed", left: a, right: b });
  }
  return out;
}

export function escapeJsonString(s: string): string {
  return JSON.stringify(s).slice(1, -1);
}
export function unescapeJsonString(s: string): string {
  const t = s.trim();
  return JSON.parse(t.startsWith('"') ? t : `"${t}"`);
}
