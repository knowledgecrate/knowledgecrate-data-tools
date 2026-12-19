import { useMemo, useState } from "react";
import { ChevronRight } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/input";
import { jsonDiff, parseJson, sortKeys, escapeJsonString, unescapeJsonString } from "@/lib/json";
import { csvToJson, jsonToCsv } from "@/lib/csv";
import { jsonToXml } from "@/lib/xml";
import { Err, InputPane, Ok, OutputPane, Toolbar } from "./common";

const SAMPLE = '{"name":"KnowledgeCrate","tools":["pdf","json","xml"],"free":true,"limits":{"mb":50}}';

function useJson(text: string) {
  return useMemo(() => (text.trim() ? parseJson(text) : null), [text]);
}
function errMsg(r: ReturnType<typeof parseJson> | null) {
  return r && !r.ok ? `${r.error}${r.line ? ` (line ${r.line}, column ${r.column})` : ""}` : null;
}

export function JsonFormatter({ minify = false }: { minify?: boolean }) {
  const [text, setText] = useState(SAMPLE);
  const [indent, setIndent] = useState("2");
  const r = useJson(text);
  const out = r?.ok ? JSON.stringify(r.value, null, minify ? undefined : indent === "tab" ? "\t" : Number(indent)) : "";
  return (
    <div className="space-y-4">
      {!minify && <Toolbar><label className="text-sm text-zinc-400" htmlFor="ind">Indent</label><Select id="ind" className="w-32" value={indent} onChange={(e) => setIndent(e.target.value)}><option value="2">2 spaces</option><option value="4">4 spaces</option><option value="tab">Tab</option></Select></Toolbar>}
      <div className="grid gap-4 lg:grid-cols-2">
        <InputPane id="json-in" label="JSON input" value={text} onChange={setText} />
        <OutputPane value={out} filename={minify ? "minified.json" : "formatted.json"} mime="application/json" />
      </div>
      <Err msg={errMsg(r)} />
      {minify && r?.ok && <Ok msg={`${text.length.toLocaleString()} → ${out.length.toLocaleString()} characters`} />}
    </div>
  );
}

export function JsonValidator() {
  const [text, setText] = useState(SAMPLE);
  const r = useJson(text);
  return (
    <div className="space-y-4">
      <InputPane id="json-in" label="JSON to validate" value={text} onChange={setText} rows={16} />
      {r && (r.ok ? <Ok msg="✓ Valid JSON" /> : <Err msg={errMsg(r)} />)}
    </div>
  );
}

export function JsonSortKeys() {
  const [text, setText] = useState(SAMPLE);
  const r = useJson(text);
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2">
        <InputPane id="json-in" label="JSON input" value={text} onChange={setText} />
        <OutputPane value={r?.ok ? JSON.stringify(sortKeys(r.value), null, 2) : ""} filename="sorted.json" mime="application/json" />
      </div>
      <Err msg={errMsg(r)} />
    </div>
  );
}

export function JsonCompare() {
  const [a, setA] = useState('{"a":1,"b":[1,2],"c":"x"}');
  const [b, setB] = useState('{"a":2,"b":[1,2,3],"d":true}');
  const ra = useJson(a), rb = useJson(b);
  const diffs = ra?.ok && rb?.ok ? jsonDiff(ra.value, rb.value) : null;
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2">
        <InputPane id="ja" label="Original JSON" value={a} onChange={setA} />
        <InputPane id="jb" label="Changed JSON" value={b} onChange={setB} />
      </div>
      <Err msg={errMsg(ra) || errMsg(rb)} />
      {diffs && (diffs.length === 0 ? <Ok msg="The documents are identical." /> : (
        <div className="overflow-x-auto rounded-xl border border-white/10">
          <table className="w-full text-left text-sm">
            <thead className="bg-white/5 text-zinc-400"><tr><th className="p-2">Path</th><th className="p-2">Change</th><th className="p-2">Original</th><th className="p-2">Changed</th></tr></thead>
            <tbody>{diffs.map((d, i) => (
              <tr key={i} className="border-t border-white/5 font-mono text-xs">
                <td className="p-2">{d.path}</td>
                <td className={`p-2 ${d.kind === "added" ? "text-lime-300" : d.kind === "removed" ? "text-rose-300" : "text-amber-200"}`}>{d.kind}</td>
                <td className="max-w-xs truncate p-2">{d.left === undefined ? "" : JSON.stringify(d.left)}</td>
                <td className="max-w-xs truncate p-2">{d.right === undefined ? "" : JSON.stringify(d.right)}</td>
              </tr>))}</tbody>
          </table>
        </div>))}
    </div>
  );
}

export function JsonEscape() {
  const [text, setText] = useState('Line 1\nHe said "hi"\tTab');
  const [mode, setMode] = useState<"escape" | "unescape">("escape");
  let out = "", err: string | null = null;
  try { out = mode === "escape" ? escapeJsonString(text) : unescapeJsonString(text); } catch (e) { err = (e as Error).message; }
  return (
    <div className="space-y-4">
      <Toolbar><Button variant={mode === "escape" ? "default" : "secondary"} size="sm" onClick={() => setMode("escape")}>Escape</Button><Button variant={mode === "unescape" ? "default" : "secondary"} size="sm" onClick={() => setMode("unescape")}>Unescape</Button></Toolbar>
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="in" label="Input" value={text} onChange={setText} /><OutputPane value={out} /></div>
      <Err msg={err} />
    </div>
  );
}

export function JsonToCsv() {
  const [text, setText] = useState('[{"id":1,"name":"Asha","city":{"name":"Pune"}},{"id":2,"name":"Ravi","email":"r@example.com"}]');
  const [delim, setDelim] = useState(",");
  const r = useJson(text);
  return (
    <div className="space-y-4">
      <Toolbar><label htmlFor="d" className="text-sm text-zinc-400">Delimiter</label><Select id="d" className="w-36" value={delim} onChange={(e) => setDelim(e.target.value)}><option value=",">Comma</option><option value=";">Semicolon</option><option value={"\t"}>Tab</option></Select></Toolbar>
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="in" label="JSON array" value={text} onChange={setText} /><OutputPane value={r?.ok ? jsonToCsv(r.value, delim) : ""} filename="data.csv" mime="text/csv" /></div>
      <Err msg={errMsg(r)} />
    </div>
  );
}

export function CsvToJson() {
  const [text, setText] = useState("id,name,active\n1,Asha,true\n2,\"Ravi, K\",false");
  const [delim, setDelim] = useState(",");
  let out = "", err: string | null = null;
  try { out = JSON.stringify(csvToJson(text, delim), null, 2); } catch (e) { err = (e as Error).message; }
  return (
    <div className="space-y-4">
      <Toolbar><label htmlFor="d" className="text-sm text-zinc-400">Delimiter</label><Select id="d" className="w-36" value={delim} onChange={(e) => setDelim(e.target.value)}><option value=",">Comma</option><option value=";">Semicolon</option><option value={"\t"}>Tab</option></Select></Toolbar>
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="in" label="CSV (first row = headers)" value={text} onChange={setText} /><OutputPane value={out} filename="data.json" mime="application/json" /></div>
      <Err msg={err} />
    </div>
  );
}

export function JsonToXml() {
  const [text, setText] = useState(SAMPLE);
  const [root, setRoot] = useState("root");
  const r = useJson(text);
  return (
    <div className="space-y-4">
      <Toolbar><label htmlFor="root" className="text-sm text-zinc-400">Root element</label><input id="root" className="h-9 w-40 rounded-lg border border-white/10 bg-ink-900 px-2 text-sm" value={root} onChange={(e) => setRoot(e.target.value || "root")} /></Toolbar>
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="in" label="JSON input" value={text} onChange={setText} /><OutputPane value={r?.ok ? jsonToXml(r.value, root) : ""} filename="data.xml" mime="application/xml" /></div>
      <Err msg={errMsg(r)} />
    </div>
  );
}

function Node({ k, v, depth }: { k: string; v: unknown; depth: number }) {
  const [open, setOpen] = useState(depth < 2);
  const isObj = v !== null && typeof v === "object";
  if (!isObj) {
    const cls = typeof v === "string" ? "text-lime-200" : typeof v === "number" ? "text-amber-200" : "text-fuchsia-300";
    return <div className="py-0.5 pl-5"><span className="text-cyan-200">{k}</span>: <span className={cls}>{JSON.stringify(v)}</span></div>;
  }
  const entries = Array.isArray(v) ? v.map((x, i) => [String(i), x] as const) : Object.entries(v as object);
  return (
    <div>
      <button className="flex items-center gap-1 py-0.5 hover:text-white" aria-expanded={open} onClick={() => setOpen(!open)}>
        <ChevronRight className={`h-4 w-4 transition-transform ${open ? "rotate-90" : ""}`} /><span className="text-cyan-200">{k}</span>
        <span className="text-zinc-500">{Array.isArray(v) ? `[${entries.length}]` : `{${entries.length}}`}</span>
      </button>
      {open && <div className="ml-2 border-l border-white/10 pl-2">{entries.slice(0, 2000).map(([ck, cv]) => <Node key={ck} k={ck} v={cv} depth={depth + 1} />)}</div>}
    </div>
  );
}

export function JsonViewer() {
  const [text, setText] = useState(SAMPLE);
  const r = useJson(text);
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2">
        <InputPane id="in" label="JSON input" value={text} onChange={setText} />
        <div><span className="mb-1.5 block text-sm font-medium text-zinc-300">Tree</span>
          <div className="h-[290px] overflow-auto rounded-xl border border-white/10 bg-ink-900/80 p-3 font-mono text-xs">{r?.ok && <Node k="$" v={r.value} depth={0} />}</div>
        </div>
      </div>
      <Err msg={errMsg(r)} />
    </div>
  );
}
