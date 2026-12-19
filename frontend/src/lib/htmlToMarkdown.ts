// Converts the simple HTML of the built-in legal pages (headings, paragraphs, lists, bold,
// links) into the Markdown that Admin → Content publishes (lib/markdown.tsx).
function inline(n: Node): string {
  if (n.nodeType === Node.TEXT_NODE) return (n.nodeValue ?? "").replace(/\s+/g, " ");
  if (n.nodeType !== Node.ELEMENT_NODE) return "";
  const el = n as Element;
  const kids = Array.from(el.childNodes).map(inline).join("");
  switch (el.tagName.toLowerCase()) {
    case "strong": case "b": return kids.trim() ? `**${kids.trim()}**` : "";
    // the site's Markdown has no italics or code spans: keep the words
    case "br": return "\n";
    case "a": {
      const href = el.getAttribute("href") || "";
      return href ? `[${kids.trim()}](${href})` : kids;
    }
    default: return kids;
  }
}

export function htmlToMarkdown(root: Element): string {
  const out: string[] = [];
  const block = (el: Element) => {
    const tag = el.tagName.toLowerCase();
    if (/^h[1-6]$/.test(tag)) out.push(`${"#".repeat(Math.max(2, Number(tag[1])))} ${inline(el).trim()}`);
    else if (tag === "p") { const t = inline(el).trim(); if (t) out.push(t); }
    else if (tag === "ul" || tag === "ol") {
      out.push(Array.from(el.children).filter((c) => c.tagName.toLowerCase() === "li")
        .map((li) => `- ${inline(li).trim().replace(/\n/g, " ")}`).join("\n"));
    } else if (tag === "table") {
      out.push(Array.from(el.querySelectorAll("tr")).map((tr) => Array.from(tr.children).map((c) => inline(c).trim()).join(" · ")).join("\n\n"));
    } else Array.from(el.children).forEach(block);
  };
  Array.from(root.children).forEach(block);
  return out.join("\n\n").replace(/\n{3,}/g, "\n\n").trim() + "\n";
}
