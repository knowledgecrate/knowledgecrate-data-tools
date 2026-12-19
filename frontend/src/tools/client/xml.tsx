import { useMemo, useState } from "react";
import { ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { escapeXml, formatXml, parseXml, unescapeXml, xmlToJson, xpath } from "@/lib/xml";
import { lineDiff } from "@/lib/diff";
import { api } from "@/lib/api";
import { DiffView } from "./text";
import { Err, InputPane, Ok, OutputPane, Toolbar } from "./common";

const SAMPLE = `<?xml version="1.0"?><catalog><book id="b1" lang="en"><title>Crate Notes</title><price>12.5</price></book><book id="b2"><title>JSON &amp; XML</title><price>9</price></book></catalog>`;

function useXml(text: string) { return useMemo(() => (text.trim() ? parseXml(text) : null), [text]); }

export function XmlFormatter({ minify = false }: { minify?: boolean }) {
  const [text, setText] = useState(SAMPLE);
  const r = useXml(text);
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="in" label="XML input" value={text} onChange={setText} />
        <OutputPane value={r?.ok ? formatXml(r.doc, "  ", minify) : ""} filename={minify ? "minified.xml" : "formatted.xml"} mime="application/xml" /></div>
      <Err msg={r && !r.ok ? r.error : null} />
    </div>
  );
}

export function XmlValidator() {
  const [text, setText] = useState(SAMPLE);
  const r = useXml(text);
  return (
    <div className="space-y-4">
      <InputPane id="in" label="XML to check" value={text} onChange={setText} rows={16} />
      {r && (r.ok ? <Ok msg="✓ Well-formed XML" /> : <Err msg={r.error} />)}
      <p className="text-xs text-zinc-500">Checks well-formedness. To validate against a schema use the XSD validator.</p>
    </div>
  );
}

export function XmlToJson() {
  const [text, setText] = useState(SAMPLE);
  const r = useXml(text);
  const out = r?.ok ? JSON.stringify({ [r.doc.documentElement.tagName]: xmlToJson(r.doc.documentElement) }, null, 2) : "";
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="in" label="XML input" value={text} onChange={setText} /><OutputPane value={out} filename="data.json" mime="application/json" /></div>
      <Err msg={r && !r.ok ? r.error : null} />
      <p className="text-xs text-zinc-500">Attributes become “@name” keys; mixed text becomes “#text”; repeated elements become arrays.</p>
    </div>
  );
}

export function XmlCompare() {
  const [a, setA] = useState(SAMPLE);
  const [b, setB] = useState(SAMPLE.replace("12.5", "14").replace("Crate Notes", "Crate Notes 2e"));
  const ra = useXml(a), rb = useXml(b);
  let diff = null, err: string | null = null;
  if (ra && !ra.ok) err = `Original: ${ra.error}`;
  else if (rb && !rb.ok) err = `Changed: ${rb.error}`;
  else if (ra?.ok && rb?.ok) { try { diff = lineDiff(formatXml(ra.doc), formatXml(rb.doc)); } catch (e) { err = (e as Error).message; } }
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="a" label="Original XML" value={a} onChange={setA} /><InputPane id="b" label="Changed XML" value={b} onChange={setB} /></div>
      <Err msg={err} />
      {diff && <DiffView lines={diff} />}
    </div>
  );
}

export function XmlEscape() {
  const [text, setText] = useState('<tag attr="x">Tom & Jerry\'s</tag>');
  const [mode, setMode] = useState<"e" | "u">("e");
  return (
    <div className="space-y-4">
      <Toolbar><Button size="sm" variant={mode === "e" ? "default" : "secondary"} onClick={() => setMode("e")}>Escape</Button><Button size="sm" variant={mode === "u" ? "default" : "secondary"} onClick={() => setMode("u")}>Unescape</Button></Toolbar>
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="in" label="Input" value={text} onChange={setText} /><OutputPane value={mode === "e" ? escapeXml(text) : unescapeXml(text)} /></div>
    </div>
  );
}

export function XPathQuery() {
  const [text, setText] = useState(SAMPLE);
  const [expr, setExpr] = useState("//book[price > 10]/title/text()");
  const r = useXml(text);
  let out: string[] = [], err: string | null = r && !r.ok ? r.error : null;
  if (r?.ok && expr.trim()) { try { out = xpath(r.doc, expr); } catch (e) { err = `XPath error: ${(e as Error).message}`; } }
  return (
    <div className="space-y-4">
      <div><label htmlFor="xp" className="mb-1.5 block text-sm font-medium text-zinc-300">XPath 1.0 expression</label><Input id="xp" className="font-mono" value={expr} onChange={(e) => setExpr(e.target.value)} /></div>
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="in" label="XML input" value={text} onChange={setText} /><OutputPane label={`Matches (${out.length})`} value={out.join("\n")} /></div>
      <Err msg={err} />
    </div>
  );
}

export function XsdValidator() {
  const [xml, setXml] = useState(`<note><to>Asha</to><body>Hello</body></note>`);
  const [xsd, setXsd] = useState(`<?xml version="1.0"?>
<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema">
  <xs:element name="note"><xs:complexType><xs:sequence>
    <xs:element name="to" type="xs:string"/>
    <xs:element name="body" type="xs:string"/>
  </xs:sequence></xs:complexType></xs:element>
</xs:schema>`);
  const [res, setRes] = useState<{ valid: boolean; errors: { line: number; column: number; message: string }[] } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async () => {
    setBusy(true); setErr(null); setRes(null);
    try { setRes(await api("/api/v1/xml/xsd-validate", { method: "POST", json: { xml, xsd } })); } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="xml" label="XML document" value={xml} onChange={setXml} /><InputPane id="xsd" label="XSD schema" value={xsd} onChange={setXsd} /></div>
      <Button onClick={run} disabled={busy}>Validate</Button>
      <Err msg={err} />
      {res && (res.valid ? <Ok msg="✓ The XML is valid against the schema." /> : (
        <ul className="space-y-1 rounded-xl border border-rose-500/40 bg-rose-500/10 p-3 font-mono text-xs text-rose-100">
          {res.errors.map((e, i) => <li key={i}>Line {e.line}, col {e.column}: {e.message}</li>)}
        </ul>))}
      <p className="text-xs text-zinc-500">Validated on our server in memory with external entities, DTDs and network access disabled. Nothing is stored.</p>
    </div>
  );
}

/** Element tree: tag, attributes, text; filter highlights matching tags, attributes and text. */
function XNode({ el, depth, q, expand }: { el: Element; depth: number; q: string; expand: number }) {
  const [open, setOpen] = useState(depth < 2);
  const isOpen = expand === 1 ? true : expand === -1 ? depth === 0 : open;
  const kids = Array.from(el.children);
  const text = Array.from(el.childNodes).filter((n) => n.nodeType === Node.TEXT_NODE || n.nodeType === Node.CDATA_SECTION_NODE)
    .map((n) => n.nodeValue).join("").trim();
  const attrs = Array.from(el.attributes);
  const hit = !!q && (el.tagName.toLowerCase().includes(q) || text.toLowerCase().includes(q)
    || attrs.some((a) => a.name.toLowerCase().includes(q) || a.value.toLowerCase().includes(q)));
  const head = (
    <>
      <span className={hit ? "rounded bg-amber-300/30 text-amber-100" : "text-cyan-200"}>&lt;{el.tagName}</span>
      {attrs.slice(0, 20).map((a) => <span key={a.name}> <span className="text-fuchsia-300">{a.name}</span>=<span className="text-lime-200">"{a.value.slice(0, 200)}"</span></span>)}
      <span className="text-cyan-200">&gt;</span>
      {text && !kids.length && <span className="text-zinc-200"> {text.slice(0, 500)}</span>}
    </>
  );
  if (!kids.length) return <div className="py-0.5 pl-5">{head}</div>;
  return (
    <div>
      <button className="flex items-start gap-1 py-0.5 text-left hover:text-white" aria-expanded={isOpen} onClick={() => setOpen(!isOpen)}>
        <ChevronRight className={`mt-0.5 h-4 w-4 shrink-0 transition-transform ${isOpen ? "rotate-90" : ""}`} /><span>{head} <span className="text-zinc-500">({kids.length})</span></span>
      </button>
      {isOpen && <div className="ml-2 border-l border-white/10 pl-2">
        {text && <div className="py-0.5 pl-5 text-zinc-200">{text.slice(0, 500)}</div>}
        {kids.slice(0, 2000).map((k, i) => <XNode key={i} el={k} depth={depth + 1} q={q} expand={expand} />)}
        {kids.length > 2000 && <div className="pl-5 text-zinc-500">… {kids.length - 2000} more</div>}
      </div>}
    </div>
  );
}

export function XmlViewer() {
  const [text, setText] = useState(SAMPLE);
  const [q, setQ] = useState("");
  const [expand, setExpand] = useState(0);
  const r = useXml(text);
  const stats = useMemo(() => {
    if (!r?.ok) return null;
    const all = r.doc.getElementsByTagName("*");
    const depth = (e: Element): number => 1 + Math.max(0, ...Array.from(e.children).slice(0, 5000).map(depth));
    return { elements: all.length, depth: depth(r.doc.documentElement) };
  }, [r]);
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2">
        <InputPane id="in" label="XML input" value={text} onChange={(v) => { setText(v); setExpand(0); }} />
        <div>
          <div className="mb-1.5 flex flex-wrap items-center gap-2">
            <Input aria-label="Search tags, attributes and text" placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)} className="h-8 max-w-[200px]" />
            <Button size="sm" variant="ghost" onClick={() => setExpand(1)}>Expand all</Button>
            <Button size="sm" variant="ghost" onClick={() => setExpand(-1)}>Collapse</Button>
          </div>
          <div className="h-[290px] overflow-auto rounded-xl border border-white/10 bg-ink-900/80 p-3 font-mono text-xs">
            {r?.ok && <XNode key={expand} el={r.doc.documentElement} depth={0} q={q.trim().toLowerCase()} expand={expand} />}
          </div>
          {stats && <p className="mt-1 text-xs text-zinc-500">{stats.elements} elements · depth {stats.depth}. Shown in your browser only.</p>}
        </div>
      </div>
      <Err msg={r && !r.ok ? r.error : null} />
    </div>
  );
}
