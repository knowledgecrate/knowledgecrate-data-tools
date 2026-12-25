// Minimal, safe Markdown → React (no raw HTML is ever rendered). Used for admin-edited pages and guides.
// Supports: ## and ### headings, paragraphs, - and 1. lists, | tables |, ``` code blocks ```,
// **bold**, `code` and [links](/path) (https, site paths and mailto only).
import type { ReactNode } from "react";

export type Block =
  | { kind: "h2" | "h3" | "p"; text: string }
  | { kind: "ul" | "ol"; items: string[] }
  | { kind: "code"; text: string }
  | { kind: "table"; head: string[]; rows: string[][] };

const isTableRow = (l: string) => /^\s*\|.*\|\s*$/.test(l);
const cells = (l: string) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
const isRule = (l: string) => /^\s*\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?\s*$/.test(l);

/** Splits Markdown into blocks. Pure, so it can be tested and reused. */
export function parseMarkdown(source: string): Block[] {
  const lines = source.replace(/\r/g, "").split("\n");
  const out: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const l = lines[i];
    if (!l.trim()) { i++; continue; }
    if (l.startsWith("```")) { // fenced code: everything up to the closing fence, blank lines included
      const code: string[] = [];
      for (i++; i < lines.length && !lines[i].startsWith("```"); i++) code.push(lines[i]);
      i++;
      out.push({ kind: "code", text: code.join("\n") });
      continue;
    }
    const h = /^(#{1,3}) (.*)$/.exec(l);
    if (h) { out.push({ kind: h[1].length === 3 ? "h3" : "h2", text: h[2] }); i++; continue; }
    if (isTableRow(l) && i + 1 < lines.length && isRule(lines[i + 1])) {
      const head = cells(l), rows: string[][] = [];
      for (i += 2; i < lines.length && isTableRow(lines[i]); i++) rows.push(cells(lines[i]));
      out.push({ kind: "table", head, rows });
      continue;
    }
    const list = (re: RegExp, kind: "ul" | "ol") => {
      const items: string[] = [];
      for (; i < lines.length && re.test(lines[i]); i++) items.push(lines[i].replace(re, ""));
      out.push({ kind, items });
    };
    if (/^[-*] /.test(l)) { list(/^[-*] /, "ul"); continue; }
    if (/^\d+\. /.test(l)) { list(/^\d+\. /, "ol"); continue; }
    const para: string[] = [];
    for (; i < lines.length && lines[i].trim() && !/^(```|#{1,3} |[-*] |\d+\. )/.test(lines[i]) && !isTableRow(lines[i]); i++) para.push(lines[i]);
    if (!para.length) { para.push(l); i++; } // a lone table-looking line without a rule
    out.push({ kind: "p", text: para.join(" ") });
  }
  return out;
}

export function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(`([^`]+)`)|(\*\*([^*]+)\*\*)|(\[([^\]]+)\]\(([^)\s]+)\))/g;
  let last = 0, m: RegExpExecArray | null, k = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    if (m[1]) out.push(<code key={k++} className="rounded bg-white/10 px-1 py-0.5 font-mono text-[0.9em]">{m[2]}</code>);
    else if (m[3]) out.push(<strong key={k++}>{m[4]}</strong>);
    else {
      const href = m[7];
      const safe = /^(https:\/\/|\/|mailto:)/.test(href) ? href : "#";
      out.push(<a key={k++} href={safe} className="text-neon-cyan underline" rel="noopener noreferrer">{m[6]}</a>);
    }
    last = re.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Markdown({ source }: { source: string }) {
  return (
    <>
      {parseMarkdown(source).map((b, i) => {
        switch (b.kind) {
          case "h2": return <h2 key={i}>{inline(b.text)}</h2>;
          case "h3": return <h3 key={i}>{inline(b.text)}</h3>;
          case "ul": return <ul key={i}>{b.items.map((t, j) => <li key={j}>{inline(t)}</li>)}</ul>;
          case "ol": return <ol key={i}>{b.items.map((t, j) => <li key={j}>{inline(t)}</li>)}</ol>;
          case "code": return <pre key={i} className="overflow-x-auto rounded-xl border border-white/10 bg-black/40 p-4 text-sm" tabIndex={0}><code>{b.text}</code></pre>;
          case "table": return (
            <div key={i} className="overflow-x-auto" tabIndex={0} role="region" aria-label="Table">
              <table><thead><tr>{b.head.map((c, j) => <th key={j} scope="col">{inline(c)}</th>)}</tr></thead>
                <tbody>{b.rows.map((r, j) => <tr key={j}>{r.map((c, n) => <td key={n}>{inline(c)}</td>)}</tr>)}</tbody></table>
            </div>
          );
          default: return <p key={i}>{inline(b.text)}</p>;
        }
      })}
    </>
  );
}
