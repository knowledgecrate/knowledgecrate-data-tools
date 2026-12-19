// Minimal, safe Markdown → React (no raw HTML is ever rendered). Used for admin-edited pages.
import type { ReactNode } from "react";

function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(\*\*([^*]+)\*\*)|(\[([^\]]+)\]\(([^)\s]+)\))/g;
  let last = 0, m: RegExpExecArray | null, k = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    if (m[1]) out.push(<strong key={k++}>{m[2]}</strong>);
    else {
      const href = m[5];
      const safe = /^(https:\/\/|\/|mailto:)/.test(href) ? href : "#";
      out.push(<a key={k++} href={safe} className="text-neon-cyan underline" rel="noopener noreferrer">{m[4]}</a>);
    }
    last = re.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function Markdown({ source }: { source: string }) {
  const blocks = source.replace(/\r/g, "").split(/\n{2,}/);
  return (
    <>
      {blocks.map((b, i) => {
        if (b.startsWith("### ")) return <h3 key={i}>{inline(b.slice(4))}</h3>;
        if (b.startsWith("## ")) return <h2 key={i}>{inline(b.slice(3))}</h2>;
        if (b.startsWith("# ")) return <h2 key={i}>{inline(b.slice(2))}</h2>;
        if (/^[-*] /m.test(b) && b.split("\n").every((l) => /^[-*] /.test(l)))
          return <ul key={i}>{b.split("\n").map((l, j) => <li key={j}>{inline(l.slice(2))}</li>)}</ul>;
        return <p key={i}>{inline(b)}</p>;
      })}
    </>
  );
}
