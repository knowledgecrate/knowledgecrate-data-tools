// Admin → Plans: pricing page switch, plan requests, granting/revoking prepaid passes, plan editor.
import { useEffect, useState } from "react";
import { Ban, Download, FileText, Gift, Search, X } from "lucide-react";
import { api } from "@/lib/api";
import { useLoad } from "@/lib/useLoad";
import { LIMIT_ROWS, rupees, toPaise } from "@/lib/plans";
import { GST_STATES, amountDue, gstSplit, gstinProblem, stateName, toPublic, type TaxSettings } from "@/lib/gst";
import type { InvoiceT, PlanGrantT, PlanInfo, PlanLimits, PlanRequestT } from "@/lib/types";
import { BillingFields, EMPTY_BILL, billProblem, type Bill } from "@/components/BillingFields";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Badge, Input, Label, Select, Switch, Textarea } from "@/components/ui/input";
import { cn } from "@/lib/cn";

type Msg = { k: "success" | "error"; t: string } | null;
const day = (iso: string) => new Date(iso).toLocaleDateString();
const STATE_CLS: Record<string, string> = { active: "text-lime-200", scheduled: "text-cyan-200", expired: "text-zinc-400", revoked: "text-rose-200" };

export function PlansTab() {
  const [msg, setMsg] = useState<Msg>(null);
  const run = (p: Promise<unknown>, ok: string, after?: () => void) =>
    p.then(() => { setMsg({ k: "success", t: ok }); after?.(); }).catch((e) => setMsg({ k: "error", t: (e as Error).message }));
  const plans = useLoad<PlanInfo[]>("/api/v1/admin/plans");
  const tax = useLoad<TaxSettings>("/api/v1/admin/settings/tax");
  const requests = useLoad<PlanRequestT[]>("/api/v1/admin/plans/requests");
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const grants = useLoad<PlanGrantT[]>(`/api/v1/admin/plans/grants${search ? `?q=${encodeURIComponent(search)}` : ""}`);
  const [prefill, setPrefill] = useState<{ email: string; plan: string; period: string; bill?: Bill } | null>(null);
  const [issueFor, setIssueFor] = useState<PlanGrantT | null>(null);
  const invoices = useLoad<InvoiceT[]>("/api/v1/admin/plans/invoices");
  const refresh = () => { requests.reload(); grants.reload(); invoices.reload(); };

  return (
    <div className="space-y-6">
      <h1 className="font-display text-2xl font-bold">Plans</h1>
      {msg && <Alert kind={msg.k}>{msg.t}</Alert>}
      <PricingSettings run={run} />
      <GstSettings run={run} plans={plans.data} onSaved={() => tax.reload()} />

      <Card><CardHeader><CardTitle>Open requests</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
        <p className="text-zinc-400">Reply to the person by email with payment details (UPI or bank transfer). When the payment arrives, press <strong>Grant</strong>: their plan starts at once and they get a confirmation email.</p>
        {requests.err && <Alert>{requests.err}</Alert>}
        {requests.data?.length === 0 && <p className="text-mute">No open requests.</p>}
        {requests.data?.map((r) => (
          <div key={r.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-white/10 p-3">
            <div className="min-w-0">
              <p><strong>{r.email}</strong> · {r.plan_name}, {r.period === "year" ? "1 year" : "1 month"} · <span className="text-mute">{new Date(r.created_at).toLocaleString()}</span></p>
              {r.message && <p className="mt-1 whitespace-pre-line text-zinc-400">“{r.message}”</p>}
              {r.bill && (r.bill.name || r.bill.state || r.bill.gstin) && <p className="mt-1 text-xs text-mute">Invoice to: {[r.bill.name, r.bill.gstin && `GSTIN ${r.bill.gstin}`, stateName(r.bill.state)].filter(Boolean).join(" · ")}</p>}
            </div>
            <div className="flex gap-2">
              <Button size="sm" onClick={() => { setPrefill({ email: r.email ?? "", plan: r.plan, period: r.period, bill: r.bill }); document.getElementById("grant-form")?.scrollIntoView({ behavior: "smooth" }); }}><Gift className="h-4 w-4" />Grant</Button>
              <Button size="sm" variant="ghost" onClick={() => window.confirm("Decline this request? The person is not emailed automatically.") && run(api(`/api/v1/admin/plans/requests/${r.id}/decline`, { method: "POST" }), "Request declined.", refresh)}>Decline</Button>
            </div>
          </div>
        ))}
      </CardContent></Card>

      {plans.data && <GrantForm plans={plans.data} tax={tax.data} prefill={prefill} run={run} onDone={() => { setPrefill(null); refresh(); }} />}

      <Card><CardHeader><CardTitle>Passes</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); setSearch(q.trim()); }}>
          <Input aria-label="Search by email" placeholder="Search by email" value={q} onChange={(e) => setQ(e.target.value)} />
          <Button variant="secondary" type="submit"><Search className="h-4 w-4" />Search</Button>
          {search && <Button variant="ghost" type="button" onClick={() => { setQ(""); setSearch(""); }}><X className="h-4 w-4" /></Button>}
        </form>
        <div tabIndex={0} role="group" aria-label="Plan grants table" className="overflow-x-auto rounded-xl border border-white/10"><table className="w-full text-sm">
          <thead className="bg-white/5 text-left text-zinc-400"><tr><th className="p-2">Account</th><th>Plan</th><th>From</th><th>Until</th><th>State</th><th>Received</th><th>Reference</th><th>Invoice</th><th className="relative"><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{grants.data?.map((g) => (
            <tr key={g.id} className="border-t border-white/5">
              <td className="p-2">{g.email}</td><td>{g.plan_name}</td><td>{day(g.starts_at)}</td><td>{day(g.ends_at)}</td>
              <td><Badge className={STATE_CLS[g.state]}>{g.state}</Badge></td><td>{g.amount_paise != null ? rupees(g.amount_paise) : "—"}</td>
              <td className="max-w-40 truncate text-zinc-400" title={g.revoke_reason ? `Revoked: ${g.revoke_reason}` : g.reference ?? ""}>{g.reference ?? ""}</td>
              <td>{g.invoice ? <a className="whitespace-nowrap underline" href={`/api/v1/admin/plans/invoices/${g.invoice.id}/pdf`} download>{g.invoice.number}</a>
                : g.state !== "revoked" && g.email !== "(deleted account)" && <Button size="sm" variant="ghost" onClick={() => { setIssueFor(g); setTimeout(() => document.getElementById("issue-form")?.scrollIntoView({ behavior: "smooth" }), 50); }}>Issue<span className="sr-only"> invoice for {g.email}</span></Button>}</td>
              <td>{(g.state === "active" || g.state === "scheduled") && (
                <Button size="sm" variant="ghost" aria-label="Revoke pass" onClick={() => {
                  const reason = window.prompt("Why revoke this pass? (e.g. refunded) The person is not emailed automatically.");
                  if (reason?.trim()) run(api(`/api/v1/admin/plans/grants/${g.id}/revoke`, { method: "POST", json: { reason } }), "Pass revoked. Their limits are back to Free now.", grants.reload);
                }}><Ban className="h-4 w-4 text-rose-300" /></Button>)}</td>
            </tr>))}
            {grants.data?.length === 0 && <tr><td colSpan={9} className="p-3 text-mute">No passes{search ? " match" : " yet"}.</td></tr>}</tbody></table></div>
      </CardContent></Card>

      {issueFor && <IssueInvoice grant={issueFor} gst={!!tax.data?.gst_registered} run={run} onDone={() => { setIssueFor(null); refresh(); }} onCancel={() => setIssueFor(null)} />}

      <InvoiceList data={invoices.data} err={invoices.err} run={run} onChange={invoices.reload} />

      {plans.data?.map((p) => <PlanEditor key={p.slug} plan={p} run={run} onSaved={plans.reload} />)}
    </div>
  );
}

type Run = (p: Promise<unknown>, ok: string, after?: () => void) => void;

function PricingSettings({ run }: { run: Run }) {
  const { data, reload } = useLoad<{ pricing_page_enabled: boolean; request_instructions: string }>("/api/v1/admin/settings/plans");
  const [f, setF] = useState(data);
  useEffect(() => setF(data), [data]);
  if (!f) return null;
  return (
    <Card><CardHeader><CardTitle>Pricing page</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
      <Switch id="pp-on" label="Show the pricing page (/pricing) and the Pricing link in the header" checked={f.pricing_page_enabled} onChange={(v) => setF({ ...f, pricing_page_enabled: v })} />
      <p className="text-xs text-mute">There is no online checkout yet: signed-in users send a request and you grant the plan after payment. Before turning this on, add your paid-plan and refund terms to the Terms page (Content).</p>
      <div><Label htmlFor="pp-ins">What happens after a request (shown on the pricing page)</Label>
        <Textarea id="pp-ins" rows={3} maxLength={1000} value={f.request_instructions} onChange={(e) => setF({ ...f, request_instructions: e.target.value })} /></div>
      <Button onClick={() => run(api("/api/v1/admin/settings/plans", { method: "PUT", json: f }), "Pricing page settings saved.", reload)}>Save</Button>
    </CardContent></Card>
  );
}

function GstSettings({ run, plans, onSaved }: { run: Run; plans: PlanInfo[] | null | undefined; onSaved: () => void }) {
  const { data, reload } = useLoad<TaxSettings>("/api/v1/admin/settings/tax");
  const legal = useLoad<{ legal_name: string; postal_address: string }>("/api/v1/admin/settings/privacy");
  const [f, setF] = useState(data);
  useEffect(() => setF(data), [data]);
  if (!f) return null;
  const gstin = f.gstin.trim().toUpperCase();
  const problem = gstin ? gstinProblem(gstin) : null;
  const mismatch = !problem && gstin && f.state_code && gstin.slice(0, 2) !== f.state_code;
  const sacBad = !!f.sac_code && !/^99\d{4}$/.test(f.sac_code.trim());
  const pub = toPublic(f);
  const save = () => run(api("/api/v1/admin/settings/tax", { method: "PUT", json: { ...f, gstin, sac_code: f.sac_code.trim() } }), "GST details saved.", () => { reload(); onSaved(); });
  return (
    <Card><CardHeader><CardTitle>GST</CardTitle></CardHeader><CardContent className="space-y-4 text-sm">
      <p className="text-zinc-400">Used on the pricing page and on invoices (issued when you grant a pass with the amount received). Not shown publicly except on invoices. Check the rate and SAC code with your CA.</p>
      <Switch id="gst-on" label="Registered under GST" checked={f.gst_registered} onChange={(v) => setF({ ...f, gst_registered: v })} />
      {f.gst_registered && <>
        <div className="grid gap-3 sm:grid-cols-2">
          <div><Label htmlFor="gst-in">GSTIN</Label>
            <Input id="gst-in" maxLength={15} autoComplete="off" spellCheck={false} className="font-mono uppercase" placeholder="29ABCDE1234F1ZW" value={f.gstin}
              aria-invalid={!!problem} aria-describedby="gst-in-help" onChange={(e) => setF({ ...f, gstin: e.target.value.toUpperCase().replace(/\s/g, "") })} />
            <p id="gst-in-help" className={cn("mt-1 text-xs", problem ? "text-rose-200" : "text-mute")}>
              {problem ?? (gstin ? `Looks right: ${stateName(gstin.slice(0, 2))}.` : "15 characters, from your GST registration certificate.")}</p></div>
          <div><Label htmlFor="gst-state">State of registration</Label>
            <Select id="gst-state" value={f.state_code} aria-describedby="gst-state-help" onChange={(e) => setF({ ...f, state_code: e.target.value })}>
              <option value="">Choose a state</option>
              {GST_STATES.map(([c, n]) => <option key={c} value={c}>{c} · {n}</option>)}</Select>
            <p id="gst-state-help" className={cn("mt-1 text-xs", mismatch ? "text-rose-200" : "text-mute")}>
              {mismatch ? `Your GSTIN starts with ${gstin.slice(0, 2)} (${stateName(gstin.slice(0, 2))}).` : "Decides CGST + SGST (same state) or IGST (other states) on invoices."}</p>
            {gstin.length >= 2 && !f.state_code && stateName(gstin.slice(0, 2)) && <Button size="sm" variant="ghost" className="mt-1" onClick={() => setF({ ...f, state_code: gstin.slice(0, 2) })}>Use {stateName(gstin.slice(0, 2))}</Button>}</div>
          <div><Label htmlFor="gst-sac">SAC code</Label>
            <Input id="gst-sac" inputMode="numeric" maxLength={6} className="font-mono" placeholder="99xxxx" value={f.sac_code} aria-invalid={sacBad} aria-describedby="gst-sac-help"
              onChange={(e) => setF({ ...f, sac_code: e.target.value.replace(/\D/g, "") })} />
            <p id="gst-sac-help" className={cn("mt-1 text-xs", sacBad ? "text-rose-200" : "text-mute")}>{sacBad ? "6 digits starting with 99." : "Ask your CA. You can save without it; invoices need it."}</p></div>
          <div><Label htmlFor="gst-prefix">Invoice number prefix</Label>
            <Input id="gst-prefix" maxLength={4} className="font-mono uppercase" value={f.invoice_prefix ?? "KC"} aria-describedby="gst-prefix-help"
              onChange={(e) => setF({ ...f, invoice_prefix: e.target.value.toUpperCase().replace(/[^A-Z0-9]/g, "") })} />
            <p id="gst-prefix-help" className="mt-1 text-xs text-mute">Numbers look like {(f.invoice_prefix || "KC")}/26-27/0001 and run on through each financial year.</p></div>
          <div><Label htmlFor="gst-rate">GST rate (%)</Label>
            <Input id="gst-rate" type="number" min={1} max={40} value={f.gst_rate_percent} onChange={(e) => setF({ ...f, gst_rate_percent: Math.round(Number(e.target.value)) })} /></div>
        </div>
        <fieldset className="space-y-2"><legend className="mb-1 font-medium">Plan prices you enter are</legend>
          <label className="flex items-center gap-2"><input type="radio" name="gst-mode" className="h-4 w-4" checked={!f.prices_include_gst} onChange={() => setF({ ...f, prices_include_gst: false })} />Before GST: GST is added on top</label>
          <label className="flex items-center gap-2"><input type="radio" name="gst-mode" className="h-4 w-4" checked={f.prices_include_gst} onChange={() => setF({ ...f, prices_include_gst: true })} />Including GST</label>
        </fieldset>
        {!!plans?.length && <div tabIndex={0} role="group" aria-label="What customers pay" className="overflow-x-auto rounded-xl border border-white/10"><table className="w-full text-sm">
          <thead className="bg-white/5 text-left text-zinc-400"><tr><th className="p-2">Plan</th><th>Price</th><th>Taxable value</th><th>GST {f.gst_rate_percent}%</th><th>Customer pays</th></tr></thead>
          <tbody>{plans.flatMap((p) => ([["month", p.price_month_paise], ["year", p.price_year_paise]] as const).filter(([, v]) => v != null).map(([per, v]) => {
            const s = gstSplit(v as number, pub.rate, pub.inclusive);
            return <tr key={p.slug + per} className="border-t border-white/5"><td className="p-2">{p.name}, 1 {per}</td><td>{rupees(v)}</td><td>{rupees(s.base)}</td><td>{rupees(s.gst)}</td><td className="font-medium">{rupees(s.total)}</td></tr>;
          }))}</tbody></table></div>}
        <div className="rounded-xl border border-white/10 p-3 text-zinc-300">
          <p className="text-xs text-mute">Name and address on invoices (edit in Settings → privacy):</p>
          {legal.err ? <p className="text-mute">You don't have access to view these.</p>
            : <p className="whitespace-pre-line">{legal.data?.legal_name || <em className="text-amber-200">No legal name set</em>}{"\n"}{legal.data?.postal_address || <em className="text-amber-200">No postal address set</em>}</p>}
        </div>
      </>}
      <Button disabled={!!problem || !!mismatch || sacBad} onClick={save}>Save</Button>
    </CardContent></Card>
  );
}

function IssueInvoice({ grant, gst, run, onDone, onCancel }: { grant: PlanGrantT; gst: boolean; run: Run; onDone: () => void; onCancel: () => void }) {
  const [bill, setBill] = useState<Bill>(EMPTY_BILL);
  const [amount, setAmount] = useState(grant.amount_paise != null ? String(grant.amount_paise / 100) : "");
  const paise = toPaise(amount);
  const issue = () => {
    const problem = !paise || Number.isNaN(paise) ? "Enter the amount received, e.g. 1178.82." : billProblem(bill, gst);
    if (problem) return run(Promise.reject(new Error(problem)), "");
    run(api<InvoiceT>(`/api/v1/admin/plans/grants/${grant.id}/invoice`, { method: "POST", json: { amount_paise: paise, bill } }), "Invoice issued. The person can download it from their account page.", onDone);
  };
  return (
    <Card id="issue-form"><CardHeader><CardTitle>Issue an invoice</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
      <p className="text-zinc-400">For {grant.email}: {grant.plan_name}, {day(grant.starts_at)} to {day(grant.ends_at)}. It is not emailed; they can download it from their account page.</p>
      <div className="max-w-xs"><Label htmlFor="ii-amt">Amount received (₹, including GST)</Label><Input id="ii-amt" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} /></div>
      <BillingFields id="ii-bill" value={bill} onChange={setBill} gst={gst} />
      <div className="flex gap-2"><Button onClick={issue}><FileText className="h-4 w-4" />Issue invoice</Button><Button variant="ghost" onClick={onCancel}>Cancel</Button></div>
    </CardContent></Card>
  );
}

function InvoiceList({ data, err, run, onChange }: { data: InvoiceT[] | null | undefined; err: string | null | undefined; run: Run; onChange: () => void }) {
  return (
    <Card><CardHeader><CardTitle>Invoices</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
      <p className="text-zinc-400">Every invoice and receipt issued, newest first. Numbers are never reused: to correct one, cancel it and issue a new one. Credit notes are not available yet.</p>
      {err && <Alert>{err}</Alert>}
      <div tabIndex={0} role="group" aria-label="Invoices table" className="overflow-x-auto rounded-xl border border-white/10"><table className="w-full text-sm">
        <thead className="bg-white/5 text-left text-zinc-400"><tr><th className="p-2">Number</th><th>Date</th><th>Billed to</th><th>Total</th><th>Kind</th><th className="relative"><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{data?.map((i) => (
          <tr key={i.id} className="border-t border-white/5">
            <td className="whitespace-nowrap p-2 font-mono">{i.number}{i.cancelled && <Badge className="ml-2 text-rose-200" title={i.cancel_reason ?? ""}>cancelled</Badge>}</td>
            <td>{day(i.issued_at)}</td><td className="max-w-56 truncate">{i.buyer_name || i.email}</td><td>{rupees(i.total_paise)}</td>
            <td className="text-zinc-400">{i.kind === "tax_invoice" ? "GST invoice" : "Receipt"}</td>
            <td className="whitespace-nowrap">
              <a href={`/api/v1/admin/plans/invoices/${i.id}/pdf`} download className={buttonVariants({ variant: "ghost", size: "sm" })} aria-label={`Download ${i.number}`}><Download className="h-4 w-4" /></a>
              {!i.cancelled && <Button size="sm" variant="ghost" aria-label={`Cancel ${i.number}`} onClick={() => {
                const reason = window.prompt(`Cancel invoice ${i.number}? It keeps its number and shows CANCELLED. Reason (e.g. refunded, wrong details):`);
                if (reason?.trim()) run(api(`/api/v1/admin/plans/invoices/${i.id}/cancel`, { method: "POST", json: { reason } }), `Invoice ${i.number} cancelled.`, onChange);
              }}><Ban className="h-4 w-4 text-rose-300" /></Button>}
            </td>
          </tr>))}
          {data?.length === 0 && <tr><td colSpan={6} className="p-3 text-mute">No invoices yet.</td></tr>}</tbody></table></div>
    </CardContent></Card>
  );
}

function GrantForm({ plans, tax, prefill, run, onDone }: { plans: PlanInfo[]; tax: TaxSettings | null | undefined; prefill: { email: string; plan: string; period: string; bill?: Bill } | null; run: Run; onDone: () => void }) {
  const blank = { email: "", plan: plans[0]?.slug ?? "", period: "year", days: "30", amount: "", reference: "", notify: true, invoice: true, bill: EMPTY_BILL };
  const [f, setF] = useState(blank);
  const plan = plans.find((p) => p.slug === f.plan);
  useEffect(() => {
    if (!prefill) return;
    const p = plans.find((x) => x.slug === prefill.plan);
    const price = prefill.period === "year" ? p?.price_year_paise : p?.price_month_paise;
    setF({ ...blank, ...prefill, bill: prefill.bill ?? EMPTY_BILL, amount: price != null ? String(amountDue(price, toPublic(tax)) / 100) : "" });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [prefill]);
  const amount = toPaise(f.amount);
  const submit = () => {
    if (Number.isNaN(amount)) return run(Promise.reject(new Error("Amount received must be a number of rupees, e.g. 999.")), "");
    const invoice = f.invoice && !!amount;
    const problem = invoice ? billProblem(f.bill, !!tax?.gst_registered) : null;
    if (problem) return run(Promise.reject(new Error("Invoice: " + problem)), "");
    run(api<PlanGrantT>("/api/v1/admin/plans/grants", { method: "POST", json: {
      email: f.email.trim(), plan: f.plan, period: f.period, days: f.period === "custom" ? Number(f.days) : null,
      amount_paise: amount, reference: f.reference || null, notify_user: f.notify, invoice, bill: invoice ? f.bill : null } }),
      `${plan?.name ?? "Plan"} granted to ${f.email.trim()}.${invoice ? " Invoice issued (see Invoices below)." : ""}${f.notify ? " A confirmation email is on its way." : ""}`, () => { setF(blank); onDone(); });
  };
  return (
    <Card id="grant-form"><CardHeader><CardTitle>Grant a pass</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
      <p className="text-zinc-400">The account must exist and have a verified email. If they already have a pass, the new one starts when it ends.</p>
      <div className="grid gap-3 sm:grid-cols-2">
        <div><Label htmlFor="g-email">Account email</Label><Input id="g-email" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></div>
        <div><Label htmlFor="g-plan">Plan</Label><Select id="g-plan" value={f.plan} onChange={(e) => setF({ ...f, plan: e.target.value })}>{plans.map((p) => <option key={p.slug} value={p.slug}>{p.name}</option>)}</Select></div>
        <div><Label htmlFor="g-period">Length</Label><Select id="g-period" value={f.period} onChange={(e) => setF({ ...f, period: e.target.value })}>
          <option value="month">1 month (30 days)</option><option value="year">1 year (365 days)</option><option value="custom">Custom number of days</option></Select></div>
        {f.period === "custom" && <div><Label htmlFor="g-days">Days</Label><Input id="g-days" type="number" min={1} max={3660} value={f.days} onChange={(e) => setF({ ...f, days: e.target.value })} /></div>}
        <div><Label htmlFor="g-amt">Amount received (₹, optional)</Label><Input id="g-amt" inputMode="decimal" placeholder={plan ? String(amountDue(f.period === "year" ? plan.price_year_paise ?? 0 : plan.price_month_paise ?? 0, toPublic(tax)) / 100) : ""} value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} /></div>
        <div><Label htmlFor="g-ref">Payment reference (optional)</Label><Input id="g-ref" maxLength={200} placeholder="e.g. UPI transaction ID" value={f.reference} onChange={(e) => setF({ ...f, reference: e.target.value })} /></div>
      </div>
      <Switch id="g-invoice" label={tax?.gst_registered ? "Issue a GST invoice for the amount received" : "Issue a receipt for the amount received"} checked={f.invoice} onChange={(v) => setF({ ...f, invoice: v })} />
      {f.invoice && (amount ? <BillingFields id="g-bill" value={f.bill} onChange={(b) => setF({ ...f, bill: b })} gst={!!tax?.gst_registered} />
        : <p className="text-xs text-mute">Enter the amount received (including GST) to issue one.</p>)}
      <Switch id="g-notify" label={f.invoice && amount ? "Email the person a confirmation with the invoice attached" : "Email the person a confirmation"} checked={f.notify} onChange={(v) => setF({ ...f, notify: v })} />
      <Button disabled={!f.email.trim() || !f.plan} onClick={submit}><Gift className="h-4 w-4" />Grant</Button>
    </CardContent></Card>
  );
}

function PlanEditor({ plan, run, onSaved }: { plan: PlanInfo; run: Run; onSaved: () => void }) {
  const toText = (p: PlanInfo) => ({ name: p.name, description: p.description, month: p.price_month_paise != null ? String(p.price_month_paise / 100) : "",
    year: p.price_year_paise != null ? String(p.price_year_paise / 100) : "", features: p.features.join("\n"), active: p.active, limits: { ...p.limits } });
  const [f, setF] = useState(() => toText(plan));
  useEffect(() => setF(toText(plan)), [plan]);
  const save = () => {
    const month = toPaise(f.month), year = toPaise(f.year);
    if (Number.isNaN(month) || Number.isNaN(year)) return run(Promise.reject(new Error("Prices must be rupee amounts, e.g. 99 or 999.")), "");
    run(api(`/api/v1/admin/plans/${plan.slug}`, { method: "PUT", json: {
      name: f.name, description: f.description, price_month_paise: month, price_year_paise: year,
      features: f.features.split("\n").map((s) => s.trim()).filter(Boolean), active: f.active, limits: f.limits } }), `${f.name} saved.`, onSaved);
  };
  const setLimit = (k: keyof PlanLimits, v: number | boolean) => setF({ ...f, limits: { ...f.limits, [k]: v } });
  return (
    <Card><CardHeader><CardTitle>Edit plan: {plan.name}</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
      <div className="grid gap-3 sm:grid-cols-2">
        <div><Label htmlFor={`p-${plan.slug}-name`}>Name</Label><Input id={`p-${plan.slug}-name`} maxLength={80} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></div>
        <div><Label htmlFor={`p-${plan.slug}-desc`}>Short description</Label><Input id={`p-${plan.slug}-desc`} maxLength={300} value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></div>
        <div><Label htmlFor={`p-${plan.slug}-m`}>Monthly price (₹, blank = not sold monthly)</Label><Input id={`p-${plan.slug}-m`} inputMode="decimal" value={f.month} onChange={(e) => setF({ ...f, month: e.target.value })} /></div>
        <div><Label htmlFor={`p-${plan.slug}-y`}>Yearly price (₹, blank = not sold yearly)</Label><Input id={`p-${plan.slug}-y`} inputMode="decimal" value={f.year} onChange={(e) => setF({ ...f, year: e.target.value })} /></div>
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        {LIMIT_ROWS.filter((r) => r.key !== "priority").map((r) => (
          <div key={r.key}><Label htmlFor={`p-${plan.slug}-${r.key}`}>{r.label}{r.key === "retention_minutes" ? " (minutes)" : r.key === "max_upload_mb" ? " (MB, max 200)" : ""}</Label>
            <Input id={`p-${plan.slug}-${r.key}`} type="number" min={r.key === "api_daily_jobs" ? 0 : 1} value={Number(f.limits[r.key] ?? 0)} onChange={(e) => setLimit(r.key, Number(e.target.value))} /></div>
        ))}
      </div>
      <Switch id={`p-${plan.slug}-prio`} label="Priority processing (jobs go ahead of free jobs in the queue)" checked={!!f.limits.priority} onChange={(v) => setLimit("priority", v)} />
      <div><Label htmlFor={`p-${plan.slug}-f`}>Feature bullets on the pricing page (one per line)</Label><Textarea id={`p-${plan.slug}-f`} rows={5} value={f.features} onChange={(e) => setF({ ...f, features: e.target.value })} /></div>
      <Switch id={`p-${plan.slug}-active`} label="Offered (when off, it disappears from the pricing page; existing passes keep working)" checked={f.active} onChange={(v) => setF({ ...f, active: v })} />
      <p className={cn("text-xs", "text-mute")}>Limits apply immediately to everyone holding this plan. They never drop below the Free limits in Settings.</p>
      <Button onClick={save}>Save plan</Button>
    </CardContent></Card>
  );
}
