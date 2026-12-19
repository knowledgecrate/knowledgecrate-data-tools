// RFC 4180 CSV parse/serialise.
export function parseCsv(text: string, delimiter = ","): string[][] {
  const rows: string[][] = [];
  let row: string[] = [], field = "", inQ = false;
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (inQ) {
      if (c === '"') {
        if (text[i + 1] === '"') { field += '"'; i++; } else inQ = false;
      } else field += c;
    } else if (c === '"' && field === "") inQ = true;
    else if (c === delimiter) { row.push(field); field = ""; }
    else if (c === "\n" || c === "\r") {
      if (c === "\r" && text[i + 1] === "\n") i++;
      row.push(field); rows.push(row); row = []; field = "";
    } else field += c;
  }
  if (inQ) throw new Error("Unterminated quoted field.");
  if (field !== "" || row.length) { row.push(field); rows.push(row); }
  return rows.filter((r) => !(r.length === 1 && r[0] === ""));
}

function cell(v: unknown, delimiter: string): string {
  let s = v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v);
  // neutralise spreadsheet formula injection
  if (/^[=+\-@\t\r]/.test(s)) s = "'" + s;
  return /[",\n\r]/.test(s) || s.includes(delimiter) ? `"${s.replace(/"/g, '""')}"` : s;
}

export function flatten(obj: Record<string, unknown>, prefix = "", out: Record<string, unknown> = {}) {
  for (const [k, v] of Object.entries(obj)) {
    const key = prefix ? `${prefix}.${k}` : k;
    if (v && typeof v === "object" && !Array.isArray(v)) flatten(v as Record<string, unknown>, key, out);
    else out[key] = v;
  }
  return out;
}

export function jsonToCsv(data: unknown, delimiter = ","): string {
  const arr = Array.isArray(data) ? data : [data];
  const rows: Record<string, unknown>[] = arr.map((r) => (r && typeof r === "object" && !Array.isArray(r) ? flatten(r as Record<string, unknown>) : { value: r }));
  const headers: string[] = [];
  for (const r of rows) for (const k of Object.keys(r)) if (!headers.includes(k)) headers.push(k);
  return [headers.map((h) => cell(h, delimiter)).join(delimiter), ...rows.map((r) => headers.map((h) => cell(r[h], delimiter)).join(delimiter))].join("\n");
}

export function csvToJson(text: string, delimiter = ",", inferTypes = true): Record<string, unknown>[] {
  const rows = parseCsv(text, delimiter);
  if (!rows.length) return [];
  const [head, ...body] = rows;
  return body.map((r) => Object.fromEntries(head.map((h, i) => {
    const v = r[i] ?? "";
    if (!inferTypes) return [h, v];
    if (v !== "" && !isNaN(Number(v)) && /^-?\d/.test(v)) return [h, Number(v)];
    if (v === "true" || v === "false") return [h, v === "true"];
    if (v === "null") return [h, null];
    return [h, v];
  })));
}
