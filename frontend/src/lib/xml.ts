// Browser XML utilities. DOMParser never fetches external entities or DTDs.
export type XmlParse = { ok: true; doc: Document } | { ok: false; error: string };

export function parseXml(text: string): XmlParse {
  if (/<!DOCTYPE|<!ENTITY/i.test(text)) return { ok: false, error: "DOCTYPE/ENTITY declarations are not allowed (XXE protection)." };
  const doc = new DOMParser().parseFromString(text, "application/xml");
  const err = doc.getElementsByTagName("parsererror")[0];
  if (err) return { ok: false, error: (err.textContent || "Invalid XML").replace(/\s+/g, " ").trim().slice(0, 400) };
  return { ok: true, doc };
}

const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
const escAttr = (s: string) => esc(s).replace(/"/g, "&quot;");

export function formatXml(doc: Document, indent = "  ", minify = false): string {
  const nl = minify ? "" : "\n";
  const walk = (node: Node, depth: number): string => {
    const pad = minify ? "" : indent.repeat(depth);
    switch (node.nodeType) {
      case Node.ELEMENT_NODE: {
        const el = node as Element;
        const attrs = Array.from(el.attributes).map((a) => ` ${a.name}="${escAttr(a.value)}"`).join("");
        const kids = Array.from(el.childNodes).filter((c) => !(c.nodeType === Node.TEXT_NODE && !c.nodeValue!.trim()));
        if (!kids.length) return `${pad}<${el.tagName}${attrs}/>`;
        if (kids.length === 1 && kids[0].nodeType === Node.TEXT_NODE)
          return `${pad}<${el.tagName}${attrs}>${esc(kids[0].nodeValue!.trim())}</${el.tagName}>`;
        return `${pad}<${el.tagName}${attrs}>${nl}${kids.map((k) => walk(k, depth + 1)).join(nl)}${nl}${pad}</${el.tagName}>`;
      }
      case Node.TEXT_NODE: return pad + esc(node.nodeValue!.trim());
      case Node.CDATA_SECTION_NODE: return `${pad}<![CDATA[${node.nodeValue}]]>`;
      case Node.COMMENT_NODE: return minify ? "" : `${pad}<!--${node.nodeValue}-->`;
      case Node.PROCESSING_INSTRUCTION_NODE: return `${pad}<?${(node as ProcessingInstruction).target} ${node.nodeValue}?>`;
      default: return "";
    }
  };
  return Array.from(doc.childNodes).map((n) => walk(n, 0)).filter(Boolean).join(nl);
}

export function xmlToJson(el: Element): unknown {
  const obj: Record<string, unknown> = {};
  for (const a of Array.from(el.attributes)) obj[`@${a.name}`] = a.value;
  const kids = Array.from(el.children);
  const text = Array.from(el.childNodes).filter((n) => n.nodeType === Node.TEXT_NODE || n.nodeType === Node.CDATA_SECTION_NODE)
    .map((n) => n.nodeValue).join("").trim();
  if (!kids.length && !el.attributes.length) return text;
  if (text) obj["#text"] = text;
  for (const k of kids) {
    const v = xmlToJson(k);
    if (k.tagName in obj) {
      const cur = obj[k.tagName];
      obj[k.tagName] = Array.isArray(cur) ? [...cur, v] : [cur, v];
    } else obj[k.tagName] = v;
  }
  return obj;
}

const validName = (k: string) => (/^[A-Za-z_][\w.-]*$/.test(k) && !/^xml/i.test(k) ? k : `_${k.replace(/[^\w.-]/g, "_")}`);

export function jsonToXml(value: unknown, root = "root", indent = "  "): string {
  const walk = (k: string, v: unknown, d: number): string => {
    const pad = indent.repeat(d);
    const tag = validName(k);
    if (Array.isArray(v)) return v.map((x) => walk(k, x, d)).join("\n");
    if (v && typeof v === "object") {
      const entries = Object.entries(v as Record<string, unknown>);
      const attrs = entries.filter(([key]) => key.startsWith("@")).map(([key, val]) => ` ${validName(key.slice(1))}="${escAttr(String(val))}"`).join("");
      const text = (v as Record<string, unknown>)["#text"];
      const kids = entries.filter(([key]) => !key.startsWith("@") && key !== "#text");
      if (!kids.length) return `${pad}<${tag}${attrs}>${text !== undefined ? esc(String(text)) : ""}</${tag}>`;
      return `${pad}<${tag}${attrs}>\n${kids.map(([ck, cv]) => walk(ck, cv, d + 1)).join("\n")}\n${pad}</${tag}>`;
    }
    return `${pad}<${tag}>${v === null ? "" : esc(String(v))}</${tag}>`;
  };
  return `<?xml version="1.0" encoding="UTF-8"?>\n${walk(root, value, 0)}`;
}

export function escapeXml(s: string) { return escAttr(s).replace(/'/g, "&apos;"); }
export function unescapeXml(s: string) {
  return s.replace(/&(lt|gt|quot|apos|amp|#\d+|#x[0-9a-f]+);/gi, (m, e: string) => {
    const map: Record<string, string> = { lt: "<", gt: ">", quot: '"', apos: "'", amp: "&" };
    if (e[0] === "#") {
      const code = e[1].toLowerCase() === "x" ? parseInt(e.slice(2), 16) : parseInt(e.slice(1), 10);
      return code > 0 && code <= 0x10ffff ? String.fromCodePoint(code) : m;
    }
    return map[e.toLowerCase()] ?? m;
  });
}

export function xpath(doc: Document, expr: string): string[] {
  const r = doc.evaluate(expr, doc, doc.createNSResolver(doc.documentElement), XPathResult.ANY_TYPE, null);
  switch (r.resultType) {
    case XPathResult.NUMBER_TYPE: return [String(r.numberValue)];
    case XPathResult.STRING_TYPE: return [r.stringValue];
    case XPathResult.BOOLEAN_TYPE: return [String(r.booleanValue)];
    default: {
      const out: string[] = [];
      let n = r.iterateNext();
      while (n && out.length < 1000) {
        out.push(n.nodeType === Node.ELEMENT_NODE ? new XMLSerializer().serializeToString(n) : n.nodeValue ?? "");
        n = r.iterateNext();
      }
      return out;
    }
  }
}
