import { useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Select, Switch } from "@/components/ui/input";
import { lineDiff, type DiffLine } from "@/lib/diff";
import { cases, dedupeLines, sortLines, stats } from "@/lib/text";
import { Err, InputPane, OutputPane, Toolbar } from "./common";

export function DiffView({ lines }: { lines: DiffLine[] }) {
  const changes = lines.filter((l) => l.kind !== "same").length;
  return (
    <div>
      <p className="mb-2 text-sm text-zinc-400">{changes === 0 ? "No differences." : `${changes} changed line${changes > 1 ? "s" : ""}`}</p>
      <div className="max-h-[480px] overflow-auto rounded-xl border border-white/10 bg-ink-900/80 font-mono text-xs">
        {lines.map((l, i) => (
          <div key={i} className={l.kind === "add" ? "bg-lime-400/10 text-lime-100" : l.kind === "del" ? "bg-rose-500/10 text-rose-100" : "text-zinc-400"}>
            <span className="inline-block w-10 select-none pr-2 text-right text-zinc-600">{l.a ?? ""}</span>
            <span className="inline-block w-10 select-none pr-2 text-right text-zinc-600">{l.b ?? ""}</span>
            <span className="select-none pr-2">{l.kind === "add" ? "+" : l.kind === "del" ? "−" : " "}</span>
            <span className="whitespace-pre-wrap">{l.text}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

export function TextCompare() {
  const [a, setA] = useState("apple\nbanana\ncherry");
  const [b, setB] = useState("apple\nblueberry\ncherry\ndate");
  let diff: DiffLine[] | null = null, err: string | null = null;
  try { diff = lineDiff(a, b); } catch (e) { err = (e as Error).message; }
  return (
    <div className="space-y-4">
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="a" label="Original text" value={a} onChange={setA} /><InputPane id="b" label="Changed text" value={b} onChange={setB} /></div>
      <Err msg={err} />{diff && <DiffView lines={diff} />}
    </div>
  );
}

export function WordCounter() {
  const [t, setT] = useState("");
  const s = useMemo(() => stats(t), [t]);
  const items: [string, number | string][] = [["Words", s.words], ["Characters", s.characters], ["Characters (no spaces)", s.charactersNoSpaces], ["Lines", s.lines], ["Sentences", s.sentences], ["Paragraphs", s.paragraphs], ["Reading time", `${s.readingMinutes} min`]];
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
        {items.map(([k, v]) => <div key={k} className="rounded-xl border border-white/10 bg-white/[0.03] p-3"><p className="font-display text-2xl font-bold">{v.toLocaleString()}</p><p className="text-xs text-zinc-400">{k}</p></div>)}
      </div>
      <InputPane id="t" label="Your text" value={t} onChange={setT} rows={14} placeholder="Start typing or paste text…" />
    </div>
  );
}

export function LineSorter() {
  const [t, setT] = useState("banana\nApple\ncherry\n10\n2");
  const [mode, setMode] = useState<"az" | "za" | "num" | "len" | "rev">("az");
  const [ci, setCi] = useState(true);
  return (
    <div className="space-y-4">
      <Toolbar>
        <Select aria-label="Sort mode" className="w-48" value={mode} onChange={(e) => setMode(e.target.value as typeof mode)}>
          <option value="az">A → Z</option><option value="za">Z → A</option><option value="num">Numeric</option><option value="len">By length</option><option value="rev">Reverse order</option>
        </Select>
        <div className="w-56"><Switch id="ci" label="Ignore case" checked={ci} onChange={setCi} /></div>
      </Toolbar>
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="in" label="Lines" value={t} onChange={setT} /><OutputPane value={sortLines(t, mode, ci)} filename="sorted.txt" /></div>
    </div>
  );
}

export function DuplicateLines() {
  const [t, setT] = useState("red\nblue\nred\nGreen\ngreen\n\nblue");
  const [ci, setCi] = useState(false);
  const [empty, setEmpty] = useState(true);
  const r = dedupeLines(t, ci, true, empty);
  return (
    <div className="space-y-4">
      <Toolbar><div className="w-56"><Switch id="ci" label="Ignore case" checked={ci} onChange={setCi} /></div><div className="w-56"><Switch id="em" label="Remove empty lines" checked={empty} onChange={setEmpty} /></div></Toolbar>
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="in" label="Lines" value={t} onChange={setT} /><OutputPane label={`Result (${r.removed} removed)`} value={r.text} filename="unique.txt" /></div>
    </div>
  );
}

const CASE_LABELS: Record<string, string> = { upper: "UPPER", lower: "lower", title: "Title Case", sentence: "Sentence case", camel: "camelCase", pascal: "PascalCase", snake: "snake_case", kebab: "kebab-case", constant: "CONSTANT_CASE" };
export function CaseConverter() {
  const [t, setT] = useState("the quick brown fox jumps over the lazy dog");
  const [c, setC] = useState("title");
  return (
    <div className="space-y-4">
      <Toolbar>{Object.keys(cases).map((k) => <Button key={k} size="sm" variant={c === k ? "default" : "secondary"} onClick={() => setC(k)}>{CASE_LABELS[k]}</Button>)}</Toolbar>
      <div className="grid gap-4 lg:grid-cols-2"><InputPane id="in" label="Text" value={t} onChange={setT} /><OutputPane value={cases[c](t)} /></div>
    </div>
  );
}
