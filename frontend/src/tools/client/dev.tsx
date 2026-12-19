import { useEffect, useState } from "react";
import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input, Label, Switch } from "@/components/ui/input";
import { b64decode, b64encode, hash, htmlEscape, htmlUnescape } from "@/lib/text";
import { CopyBtn, Err, InputPane, OutputPane, Toolbar } from "./common";

function TwoWay({ enc, dec, sample, labels = ["Encode", "Decode"] }: { enc: (s: string) => string; dec: (s: string) => string; sample: string; labels?: [string, string] }) {
  const [t, setT] = useState(sample);
  const [mode, setMode] = useState<0 | 1>(0);
  let out = "", err: string | null = null;
  try { out = mode === 0 ? enc(t) : dec(t); } catch (e) { err = mode === 1 ? "Input is not valid for decoding." : (e as Error).message; }
  return (
    <div className="space-y-4">
      <Toolbar>{labels.map((l, i) => <Button key={l} size="sm" variant={mode === i ? "default" : "secondary"} onClick={() => setMode(i as 0 | 1)}>{l}</Button>)}
        <Button size="sm" variant="ghost" onClick={() => { setT(out); setMode(mode === 0 ? 1 : 0); }} disabled={!out}>⇄ Swap</Button></Toolbar>
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="in" label="Input" value={t} onChange={setT} /><OutputPane value={out} /></div>
      <Err msg={err} />
    </div>
  );
}

export const Base64Tool = () => <TwoWay enc={b64encode} dec={(s) => b64decode(s)} sample="Hello, KnowledgeCrate! नमस्ते 👋" />;
export const UrlTool = () => <TwoWay enc={encodeURIComponent} dec={decodeURIComponent} sample="name=Asha Rao&city=Pune/MH?x=1" />;
export const HtmlEscapeTool = () => <TwoWay enc={htmlEscape} dec={htmlUnescape} sample={'<a href="x">Tom & Jerry\'s</a>'} labels={["Escape", "Unescape"]} />;

export function UuidTool() {
  const [n, setN] = useState(5);
  const [upper, setUpper] = useState(false);
  const [ids, setIds] = useState<string[]>([]);
  const gen = () => setIds(Array.from({ length: Math.min(Math.max(n, 1), 1000) }, () => crypto.randomUUID()));
  useEffect(gen, []); // eslint-disable-line react-hooks/exhaustive-deps
  const text = ids.map((i) => (upper ? i.toUpperCase() : i)).join("\n");
  return (
    <div className="space-y-4">
      <Toolbar>
        <Label htmlFor="n" className="mb-0">How many</Label><Input id="n" type="number" min={1} max={1000} className="w-24" value={n} onChange={(e) => setN(Number(e.target.value))} />
        <div className="w-44"><Switch id="up" label="Uppercase" checked={upper} onChange={setUpper} /></div>
        <Button onClick={gen}><RefreshCw className="h-4 w-4" />Generate</Button>
      </Toolbar>
      <OutputPane label="UUID v4 (cryptographically random)" value={text} filename="uuids.txt" />
    </div>
  );
}

const ALGS = ["SHA-1", "SHA-256", "SHA-384", "SHA-512"] as const;
export function HashTool() {
  const [t, setT] = useState("KnowledgeCrate");
  const [out, setOut] = useState<Record<string, string>>({});
  useEffect(() => {
    let live = true;
    Promise.all(ALGS.map(async (a) => [a, await hash(a, t)] as const)).then((r) => live && setOut(Object.fromEntries(r)));
    return () => { live = false; };
  }, [t]);
  return (
    <div className="space-y-4">
      <InputPane id="in" label="Text (UTF-8)" value={t} onChange={setT} rows={6} />
      <div className="space-y-2">{ALGS.map((a) => (
        <div key={a} className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
          <div className="flex items-center justify-between"><span className="text-sm font-semibold">{a}</span><CopyBtn text={out[a] || ""} /></div>
          <code className="block break-all font-mono text-xs text-zinc-300">{out[a]}</code>
        </div>))}</div>
      <p className="text-xs text-zinc-500">SHA-1 is shown for compatibility only; don't use it for security. MD5 is not offered because it is broken.</p>
    </div>
  );
}

export function TimestampTool() {
  const [ts, setTs] = useState(String(Math.floor(Date.now() / 1000)));
  const [iso, setIso] = useState(new Date().toISOString().slice(0, 16));
  const n = Number(ts.trim());
  const ms = Math.abs(n) > 1e11 ? n : n * 1000;
  const d = Number.isFinite(n) && ts.trim() ? new Date(ms) : null;
  const valid = d && !isNaN(d.getTime());
  const fromIso = new Date(iso);
  const fmt = (tz: string) => valid ? d!.toLocaleString("en-IN", { timeZone: tz, dateStyle: "full", timeStyle: "long" }) : "";
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <div className="space-y-3 rounded-2xl border border-white/10 p-5">
        <Label htmlFor="ts">Unix timestamp (seconds or milliseconds)</Label>
        <div className="flex gap-2"><Input id="ts" className="font-mono" value={ts} onChange={(e) => setTs(e.target.value)} /><Button variant="secondary" onClick={() => setTs(String(Math.floor(Date.now() / 1000)))}>Now</Button></div>
        {valid ? (<dl className="space-y-1 text-sm">
          <div><dt className="text-zinc-500">UTC</dt><dd>{fmt("UTC")}</dd></div>
          <div><dt className="text-zinc-500">India (IST)</dt><dd>{fmt("Asia/Kolkata")}</dd></div>
          <div><dt className="text-zinc-500">Your time zone</dt><dd>{d!.toString()}</dd></div>
          <div><dt className="text-zinc-500">ISO 8601</dt><dd className="font-mono">{d!.toISOString()}</dd></div>
        </dl>) : <Err msg={ts.trim() ? "Not a valid timestamp." : null} />}
      </div>
      <div className="space-y-3 rounded-2xl border border-white/10 p-5">
        <Label htmlFor="iso">Date & time (your local time)</Label>
        <Input id="iso" type="datetime-local" value={iso} onChange={(e) => setIso(e.target.value)} />
        {!isNaN(fromIso.getTime()) && (<dl className="space-y-1 text-sm">
          <div><dt className="text-zinc-500">Seconds</dt><dd className="flex items-center gap-2 font-mono">{Math.floor(fromIso.getTime() / 1000)}<CopyBtn text={String(Math.floor(fromIso.getTime() / 1000))} /></dd></div>
          <div><dt className="text-zinc-500">Milliseconds</dt><dd className="font-mono">{fromIso.getTime()}</dd></div>
        </dl>)}
      </div>
    </div>
  );
}

export function ImageDimensions() {
  const [info, setInfo] = useState<{ name: string; w: number; h: number; type: string; size: number; url: string }[]>([]);
  const load = (files: FileList | null) => {
    if (!files) return;
    info.forEach((i) => URL.revokeObjectURL(i.url));
    Promise.all(Array.from(files).slice(0, 20).map((f) => new Promise<(typeof info)[number] | null>((res) => {
      const url = URL.createObjectURL(f);
      const img = new Image();
      img.onload = () => res({ name: f.name, w: img.naturalWidth, h: img.naturalHeight, type: f.type || "unknown", size: f.size, url });
      img.onerror = () => { URL.revokeObjectURL(url); res(null); };
      img.src = url;
    }))).then((r) => setInfo(r.filter(Boolean) as typeof info));
  };
  return (
    <div className="space-y-4">
      <label className="grid cursor-pointer place-items-center rounded-3xl border-2 border-dashed border-white/15 p-10 text-center hover:border-white/30">
        <span className="font-display text-lg font-semibold">Choose images</span>
        <span className="text-sm text-zinc-400">Read locally in your browser. Nothing is uploaded.</span>
        <input type="file" accept="image/*" multiple className="sr-only" onChange={(e) => load(e.target.files)} />
      </label>
      <div className="grid gap-3 sm:grid-cols-2">{info.map((i) => (
        <div key={i.url} className="flex gap-3 rounded-xl border border-white/10 p-3">
          <img src={i.url} alt="" className="h-20 w-20 rounded-lg object-cover" />
          <div className="text-sm"><p className="truncate font-medium">{i.name}</p><p className="font-display text-xl font-bold">{i.w} × {i.h}px</p><p className="text-xs text-zinc-400">{i.type} · {(i.size / 1024).toFixed(1)} KB · ratio {(i.w / i.h).toFixed(3)}</p></div>
        </div>))}</div>
    </div>
  );
}
