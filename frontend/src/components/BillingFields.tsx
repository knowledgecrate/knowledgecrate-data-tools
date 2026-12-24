// Billing details printed on an invoice: name, state (place of supply), optional GSTIN and address.
import { GST_STATES, gstinProblem, stateName } from "@/lib/gst";
import { Input, Label, Select, Textarea } from "@/components/ui/input";
import { cn } from "@/lib/cn";

export type Bill = { name: string; state: string; gstin: string; address: string };
export const EMPTY_BILL: Bill = { name: "", state: "", gstin: "", address: "" };

/** Problem to show before sending, or null. Mirrors the server's checks. */
export function billProblem(b: Bill, gst: boolean): string | null {
  const g = b.gstin.trim();
  if (g) {
    const p = gstinProblem(g);
    if (p) return "GSTIN: " + p;
    if (b.state && b.state !== g.slice(0, 2).toUpperCase()) return `That GSTIN is from ${stateName(g.slice(0, 2))}.`;
    if (!b.name.trim()) return "Enter the business name that goes with the GSTIN.";
  }
  if (gst && !b.state && !g) return "Choose your state.";
  return null;
}

export function BillingFields({ id, value, onChange, gst }: { id: string; value: Bill; onChange: (b: Bill) => void; gst: boolean }) {
  const set = (k: keyof Bill, v: string) => {
    const next = { ...value, [k]: v };
    if (k === "gstin" && v.length >= 2 && !gstinProblem(v) && stateName(v.slice(0, 2))) next.state = v.slice(0, 2);
    onChange(next);
  };
  const gProblem = value.gstin.trim() ? gstinProblem(value.gstin) : null;
  return (
    <fieldset className="space-y-3">
      <legend className="mb-1 font-medium">{gst ? "Details for your GST invoice" : "Details for your receipt"}</legend>
      <div className="grid gap-3 sm:grid-cols-2">
        <div><Label htmlFor={`${id}-name`}>Name or business name <span className="text-mute">(optional)</span></Label>
          <Input id={`${id}-name`} maxLength={200} autoComplete="organization" value={value.name} onChange={(e) => set("name", e.target.value)} /></div>
        {gst && <div><Label htmlFor={`${id}-state`}>State</Label>
          <Select id={`${id}-state`} value={value.state} onChange={(e) => set("state", e.target.value)}>
            <option value="">Choose a state</option>
            {GST_STATES.map(([c, n]) => <option key={c} value={c}>{n}</option>)}
          </Select></div>}
        {gst && <div><Label htmlFor={`${id}-gstin`}>GSTIN <span className="text-mute">(businesses, optional)</span></Label>
          <Input id={`${id}-gstin`} maxLength={15} autoComplete="off" spellCheck={false} className="font-mono uppercase" value={value.gstin}
            aria-invalid={!!gProblem} aria-describedby={`${id}-gstin-help`} onChange={(e) => set("gstin", e.target.value.toUpperCase().replace(/\s/g, ""))} />
          <p id={`${id}-gstin-help`} className={cn("mt-1 text-xs", gProblem ? "text-rose-200" : "text-mute")}>{gProblem ?? "Add it to claim input tax credit."}</p></div>}
        <div className={gst ? "" : "sm:col-span-1"}><Label htmlFor={`${id}-addr`}>Address <span className="text-mute">(optional)</span></Label>
          <Textarea id={`${id}-addr`} rows={2} maxLength={500} autoComplete="street-address" className="font-sans" value={value.address} onChange={(e) => set("address", e.target.value)} /></div>
      </div>
    </fieldset>
  );
}
