import { useEffect, useMemo, useState } from "react";
import { ArrowLeftRight, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input, Label, Select } from "@/components/ui/input";
import { api } from "@/lib/api";
import { CATEGORIES, category, convert, fmt } from "@/lib/units";
import { CONTAINERS, type Carton, type DimUnit, totals } from "@/lib/cbm";
import { Err } from "./common";

const num = (s: string) => (s.trim() === "" ? NaN : Number(s));

export function UnitConverter() {
  const [cat, setCat] = useState("length");
  const c = category(cat);
  const [from, setFrom] = useState("cm");
  const [to, setTo] = useState("in");
  const [value, setValue] = useState("1");
  const pick = (id: string) => {
    const nc = category(id);
    setCat(id);
    setFrom(nc.units[0].id);
    setTo(nc.units[Math.min(1, nc.units.length - 1)].id);
  };
  const v = num(value);
  const out = Number.isFinite(v) ? convert(v, cat, from, to) : NaN;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap gap-2" role="tablist" aria-label="Unit type">
        {CATEGORIES.map((x) => <Button key={x.id} size="sm" role="tab" aria-selected={x.id === cat} variant={x.id === cat ? "default" : "secondary"} onClick={() => pick(x.id)}>{x.label}</Button>)}
      </div>
      <div className="grid items-end gap-3 sm:grid-cols-[1fr_auto_1fr]">
        <div className="space-y-2">
          <Label htmlFor="u-val">Value</Label>
          <Input id="u-val" type="number" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} />
          <Select aria-label="From unit" value={from} onChange={(e) => setFrom(e.target.value)}>{c.units.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}</Select>
        </div>
        <Button variant="ghost" aria-label="Swap units" onClick={() => { setFrom(to); setTo(from); }}><ArrowLeftRight className="h-5 w-5" /></Button>
        <div className="space-y-2">
          <Label htmlFor="u-out">Result</Label>
          <Input id="u-out" readOnly value={fmt(out)} className="font-semibold" />
          <Select aria-label="To unit" value={to} onChange={(e) => setTo(e.target.value)}>{c.units.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}</Select>
        </div>
      </div>
      {Number.isFinite(v) && (
        <div className="overflow-x-auto rounded-xl border border-white/10">
          <table className="w-full text-sm">
            <caption className="sr-only">{value} {from} in every unit</caption>
            <tbody>
              {c.units.filter((x) => x.id !== from).map((x) => (
                <tr key={x.id} className="border-b border-white/5 last:border-0"><td className="px-3 py-1.5 text-zinc-400">{x.label}</td><td className="px-3 py-1.5 text-right font-mono">{fmt(convert(v, cat, from, x.id))}</td></tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {cat === "area" && <p className="text-xs text-zinc-500">Local land units (bigha, kanal, ground, etc.) differ from state to state and are not included. Cent and guntha use their common values.</p>}
    </div>
  );
}

type Row = { l: string; w: string; h: string; qty: string; kg: string };
const blank: Row = { l: "", w: "", h: "", qty: "1", kg: "" };
const AREA_UNITS: { id: string; label: string; m: number }[] = [
  { id: "ft", label: "feet", m: 0.3048 }, { id: "m", label: "metres", m: 1 }, { id: "yd", label: "yards", m: 0.9144 },
  { id: "in", label: "inches", m: 0.0254 }, { id: "cm", label: "centimetres", m: 0.01 },
];

export function CbmCalculator() {
  const [unit, setUnit] = useState<DimUnit>("cm");
  const [divisor, setDivisor] = useState(5000);
  const [rows, setRows] = useState<Row[]>([{ l: "60", w: "40", h: "40", qty: "10", kg: "12" }]);
  const cartons: Carton[] = rows.map((r) => ({ l: num(r.l), w: num(r.w), h: num(r.h), qty: num(r.qty), kg: num(r.kg) }));
  const t = totals(cartons.filter((c) => [c.l, c.w, c.h, c.qty].every(Number.isFinite)), unit, divisor);
  const set = (i: number, k: keyof Row, v: string) => setRows(rows.map((r, j) => (j === i ? { ...r, [k]: v } : r)));

  const [aUnit, setAUnit] = useState("ft");
  const [areas, setAreas] = useState([{ l: "12", w: "10" }]);
  const am = AREA_UNITS.find((x) => x.id === aUnit)!.m;
  const m2 = areas.reduce((s, a) => { const l = num(a.l), w = num(a.w); return s + (Number.isFinite(l) && Number.isFinite(w) ? l * am * w * am : 0); }, 0);

  return (
    <div className="space-y-8">
      <section className="space-y-3" aria-labelledby="cbm-h">
        <h2 id="cbm-h" className="font-display text-lg font-semibold">Shipment volume (CBM / CFT)</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          <div><Label htmlFor="cbm-unit">Box dimensions in</Label>
            <Select id="cbm-unit" value={unit} onChange={(e) => setUnit(e.target.value as DimUnit)}>
              <option value="cm">Centimetres</option><option value="mm">Millimetres</option><option value="m">Metres</option><option value="in">Inches</option><option value="ft">Feet</option>
            </Select></div>
          <div><Label htmlFor="cbm-div">Volumetric divisor</Label>
            <Select id="cbm-div" value={divisor} onChange={(e) => setDivisor(Number(e.target.value))}>
              <option value={5000}>5000 (most couriers)</option><option value={6000}>6000 (air freight, IATA)</option><option value={4000}>4000</option>
            </Select></div>
        </div>
        <div className="space-y-2">
          {rows.map((r, i) => (
            <div key={i} className="grid grid-cols-[repeat(5,minmax(0,1fr))_auto] items-end gap-2">
              {(["l", "w", "h", "qty", "kg"] as const).map((k) => (
                <div key={k}><Label htmlFor={`r${i}${k}`} className="text-xs">{{ l: "Length", w: "Width", h: "Height", qty: "Boxes", kg: "kg / box" }[k]}</Label>
                  <Input id={`r${i}${k}`} type="number" inputMode="decimal" min={0} value={r[k]} onChange={(e) => set(i, k, e.target.value)} /></div>
              ))}
              <Button variant="ghost" size="sm" aria-label={`Remove row ${i + 1}`} disabled={rows.length === 1} onClick={() => setRows(rows.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></Button>
            </div>
          ))}
          <Button variant="secondary" size="sm" onClick={() => setRows([...rows, { ...blank }])} disabled={rows.length >= 50}><Plus className="h-4 w-4" />Add box size</Button>
        </div>
        <dl className="grid gap-3 rounded-2xl border border-white/10 bg-white/[0.02] p-4 sm:grid-cols-3">
          <Stat k="Total CBM" v={`${fmt(t.cbm, 6)} m³`} /><Stat k="Total CFT" v={`${fmt(t.cft, 6)} ft³`} /><Stat k="Boxes" v={fmt(t.qty)} />
          <Stat k="Gross weight" v={`${fmt(t.grossKg, 6)} kg`} /><Stat k={`Volumetric weight (÷${divisor})`} v={`${fmt(t.volKg, 6)} kg`} /><Stat k="Chargeable weight" v={`${fmt(t.chargeableKg, 6)} kg`} />
        </dl>
        <p className="text-xs text-zinc-500">
          Container fit (typical usable volume): {CONTAINERS.map((c) => `${c.label} ≈ ${t.cbm > 0 ? Math.round((t.cbm / c.usable) * 100) : 0}%`).join(" · ")}.
          Carriers set their own divisors and rounding; check with yours before quoting.
        </p>
      </section>

      <section className="space-y-3" aria-labelledby="area-h">
        <h2 id="area-h" className="font-display text-lg font-semibold">Area (rooms, floors, plots)</h2>
        <div className="max-w-xs"><Label htmlFor="area-unit">Measurements in</Label>
          <Select id="area-unit" value={aUnit} onChange={(e) => setAUnit(e.target.value)}>{AREA_UNITS.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}</Select></div>
        {areas.map((a, i) => (
          <div key={i} className="grid max-w-md grid-cols-[1fr_1fr_auto] items-end gap-2">
            <div><Label htmlFor={`a${i}l`} className="text-xs">Length</Label><Input id={`a${i}l`} type="number" min={0} value={a.l} onChange={(e) => setAreas(areas.map((x, j) => (j === i ? { ...x, l: e.target.value } : x)))} /></div>
            <div><Label htmlFor={`a${i}w`} className="text-xs">Width</Label><Input id={`a${i}w`} type="number" min={0} value={a.w} onChange={(e) => setAreas(areas.map((x, j) => (j === i ? { ...x, w: e.target.value } : x)))} /></div>
            <Button variant="ghost" size="sm" aria-label={`Remove area ${i + 1}`} disabled={areas.length === 1} onClick={() => setAreas(areas.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></Button>
          </div>
        ))}
        <Button variant="secondary" size="sm" onClick={() => setAreas([...areas, { l: "", w: "" }])} disabled={areas.length >= 50}><Plus className="h-4 w-4" />Add rectangle</Button>
        <dl className="grid gap-3 rounded-2xl border border-white/10 bg-white/[0.02] p-4 sm:grid-cols-3">
          {["ft2", "m2", "yd2", "acre", "guntha", "ha"].map((id) => (
            <Stat key={id} k={category("area").units.find((x) => x.id === id)!.label} v={fmt(convert(m2, "area", "m2", id), 6)} />
          ))}
        </dl>
      </section>
    </div>
  );
}

function Stat({ k, v }: { k: string; v: string }) {
  return <div><dt className="text-xs text-zinc-400">{k}</dt><dd className="font-mono text-lg font-semibold">{v}</dd></div>;
}

type Fx = { date: string; base: string; rates: Record<string, number>; source: string };
const NAMES: Record<string, string> = {
  INR: "Indian rupee", USD: "US dollar", EUR: "Euro", GBP: "Pound sterling", JPY: "Japanese yen", AUD: "Australian dollar",
  CAD: "Canadian dollar", CHF: "Swiss franc", CNY: "Chinese yuan", SGD: "Singapore dollar", HKD: "Hong Kong dollar",
  NZD: "New Zealand dollar", SEK: "Swedish krona", NOK: "Norwegian krone", DKK: "Danish krone", KRW: "South Korean won",
  ZAR: "South African rand", BRL: "Brazilian real", MXN: "Mexican peso", IDR: "Indonesian rupiah", MYR: "Malaysian ringgit",
  THB: "Thai baht", PHP: "Philippine peso", TRY: "Turkish lira", PLN: "Polish złoty", CZK: "Czech koruna", HUF: "Hungarian forint",
  ILS: "Israeli shekel", RON: "Romanian leu", ISK: "Icelandic króna", BGN: "Bulgarian lev",
};

/** Cross rate via EUR: amount * rate(to) / rate(from). */
export function fxConvert(amount: number, from: string, to: string, rates: Record<string, number>) {
  const f = rates[from], t = rates[to];
  return f && t ? (amount * t) / f : NaN;
}

export function CurrencyConverter() {
  const [fx, setFx] = useState<Fx | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [amount, setAmount] = useState("100");
  const [from, setFrom] = useState("USD");
  const [to, setTo] = useState("INR");
  useEffect(() => { api<Fx>("/api/v1/fx").then(setFx).catch((e) => setError((e as Error).message)); }, []);
  const codes = useMemo(() => Object.keys(fx?.rates ?? {}).sort((a, b) => (a === "INR" ? -1 : b === "INR" ? 1 : a.localeCompare(b))), [fx]);
  if (error) return <Err msg={error} />;
  if (!fx) return <p className="text-sm text-zinc-400">Loading rates…</p>;
  const a = num(amount);
  const out = Number.isFinite(a) ? fxConvert(a, from, to, fx.rates) : NaN;
  const opt = (c: string) => <option key={c} value={c}>{c}{NAMES[c] ? ` · ${NAMES[c]}` : ""}</option>;
  return (
    <div className="space-y-5">
      <div className="grid items-end gap-3 sm:grid-cols-[1fr_auto_1fr]">
        <div className="space-y-2">
          <Label htmlFor="fx-amt">Amount</Label>
          <Input id="fx-amt" type="number" inputMode="decimal" min={0} value={amount} onChange={(e) => setAmount(e.target.value)} />
          <Select aria-label="From currency" value={from} onChange={(e) => setFrom(e.target.value)}>{codes.map(opt)}</Select>
        </div>
        <Button variant="ghost" aria-label="Swap currencies" onClick={() => { setFrom(to); setTo(from); }}><ArrowLeftRight className="h-5 w-5" /></Button>
        <div className="space-y-2">
          <Label htmlFor="fx-out">Converted</Label>
          <Input id="fx-out" readOnly value={Number.isFinite(out) ? out.toLocaleString("en-IN", { maximumFractionDigits: 4 }) : "–"} className="font-semibold" />
          <Select aria-label="To currency" value={to} onChange={(e) => setTo(e.target.value)}>{codes.map(opt)}</Select>
        </div>
      </div>
      <p className="text-sm text-zinc-300">1 {from} = {fmt(fxConvert(1, from, to, fx.rates), 6)} {to} · 1 {to} = {fmt(fxConvert(1, to, from, fx.rates), 6)} {from}</p>
      <p className="text-xs text-zinc-500">Reference rates published by the European Central Bank for {fx.date} (updated once each working day). These are not the rates a bank, card or
        money changer will give you, and are for information only.</p>
    </div>
  );
}
