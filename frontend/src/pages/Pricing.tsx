import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Check, Clock, Sparkles } from "lucide-react";
import { api } from "@/lib/api";
import { useApp } from "@/lib/app-context";
import { setPageSeo } from "@/lib/seo";
import { LIMIT_ROWS, monthsFree, rupees } from "@/lib/plans";
import { amountDue, type PublicTax } from "@/lib/gst";
import { BillingFields, EMPTY_BILL, billProblem } from "@/components/BillingFields";
import type { MyPlan, PlanInfo, PublicPlans } from "@/lib/types";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Label, Textarea } from "@/components/ui/input";
import { cn } from "@/lib/cn";
import NotFound from "@/pages/NotFound";

type Period = "month" | "year";

export default function Pricing() {
  const { me, site } = useApp();
  const [data, setData] = useState<PublicPlans | null | "off">(null);
  const [mine, setMine] = useState<MyPlan | null>(null);
  const [period, setPeriod] = useState<Period>("year");

  useEffect(() => setPageSeo("/pricing"), []);
  useEffect(() => {
    if (site && !site.plans?.pricing_page_enabled) { setData("off"); return; }
    api<PublicPlans>("/api/v1/plans").then(setData).catch(() => setData("off"));
  }, [site]);
  const loadMine = () => { if (me) api<MyPlan>("/api/v1/me/plan").then(setMine).catch(() => undefined); };
  useEffect(loadMine, [me]);

  if (data === "off") return <NotFound />;
  if (!data) return <p className="mx-auto max-w-xl px-4 py-24 text-center text-zinc-400">Loading…</p>;
  const hasYear = data.plans.some((p) => p.price_year_paise != null);
  const hasMonth = data.plans.some((p) => p.price_month_paise != null);

  return (
    <div className="mx-auto max-w-5xl px-4 pt-12">
      <div className="text-center">
        <h1 className="font-display text-4xl font-bold">Simple pricing</h1>
        <p className="mx-auto mt-3 max-w-2xl text-zinc-400">Every tool is free to use. Pro is for people who process files every day and want more room.</p>
        {hasYear && hasMonth && (
          <div role="radiogroup" aria-label="Billing period" className="mt-6 inline-flex rounded-xl border border-white/10 bg-white/5 p-1 text-sm">
            {(["month", "year"] as Period[]).map((p) => (
              <button key={p} role="radio" aria-checked={period === p} onClick={() => setPeriod(p)}
                className={cn("rounded-lg px-4 py-1.5", period === p ? "bg-white text-ink-950" : "text-zinc-300 hover:text-white")}>
                {p === "month" ? "Monthly" : "Yearly"}
              </button>
            ))}
          </div>
        )}
      </div>

      <div className={cn("mt-10 grid gap-6", data.plans.length ? "md:grid-cols-2" : "")}>
        <Card>
          <CardHeader><CardTitle>Free</CardTitle></CardHeader>
          <CardContent className="space-y-4 text-sm">
            <p><span className="font-display text-4xl font-bold">₹0</span></p>
            <p className="text-zinc-400">With a free account. Without an account: {data.free.anon_daily_jobs} file jobs a day.</p>
            <Limits values={data.free} />
            {!me && <Link to="/register" className={buttonVariants({ variant: "secondary" })}>Create a free account</Link>}
          </CardContent>
        </Card>
        {data.plans.map((p) => <PlanCard key={p.slug} plan={p} period={period} tax={data.tax} mine={mine} onChange={loadMine} />)}
      </div>

      {data.instructions && (
        <div className="mx-auto mt-8 flex max-w-3xl gap-3 rounded-2xl border border-white/10 bg-white/[0.03] p-4 text-sm text-zinc-300">
          <Clock className="mt-0.5 h-5 w-5 shrink-0 text-neon-cyan" aria-hidden="true" /><p className="whitespace-pre-line">{data.instructions}</p>
        </div>
      )}
      <p className="mt-6 text-center text-xs text-mute">Plans are prepaid and do not renew automatically. Prices in Indian rupees. See the <Link to="/terms" className="underline">Terms</Link>.</p>
    </div>
  );
}

function Limits({ values }: { values: Record<string, number | boolean> }) {
  return (
    <dl className="space-y-1.5">
      {LIMIT_ROWS.map((r) => (
        <div key={r.key} className="flex justify-between gap-4 border-b border-white/5 pb-1.5"><dt className="text-zinc-400">{r.label}</dt><dd className="font-medium">{r.show(values[r.key])}</dd></div>
      ))}
    </dl>
  );
}

function PlanCard({ plan, period, tax, mine, onChange }: { plan: PlanInfo; period: Period; tax?: PublicTax; mine: MyPlan | null; onChange: () => void }) {
  const { me } = useApp();
  const [message, setMessage] = useState("");
  const [bill, setBill] = useState(EMPTY_BILL);
  const [msg, setMsg] = useState<{ k: "success" | "error"; t: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const usable: Period = (period === "year" ? plan.price_year_paise : plan.price_month_paise) != null ? period : period === "year" ? "month" : "year";
  const price = usable === "year" ? plan.price_year_paise : plan.price_month_paise;
  const free = monthsFree(plan.price_month_paise, plan.price_year_paise);
  const due = price != null ? amountDue(price, tax) : null;
  const gstNote = tax?.gst ? (tax.inclusive ? "incl. GST" : `${rupees(due)} incl. ${tax.rate}% GST`) : "";
  const open = mine?.requests.find((r) => r.status === "open");
  const current = mine?.entitlements.plan === plan.slug ? mine.entitlements : null;

  const request = async () => {
    const problem = billProblem(bill, !!tax?.gst);
    if (problem) { setMsg({ k: "error", t: problem }); return; }
    setBusy(true); setMsg(null);
    try {
      await api("/api/v1/plans/requests", { method: "POST", json: { plan: plan.slug, period: usable, message: message || null, bill } });
      setMsg({ k: "success", t: `Request sent. We'll email you payment details at ${me?.email}.` }); setMessage(""); onChange();
    } catch (e) { setMsg({ k: "error", t: (e as Error).message }); } finally { setBusy(false); }
  };
  const cancel = async (id: string) => {
    try { await api(`/api/v1/plans/requests/${id}/cancel`, { method: "POST" }); setMsg({ k: "success", t: "Request cancelled." }); onChange(); }
    catch (e) { setMsg({ k: "error", t: (e as Error).message }); }
  };

  return (
    <Card className="relative border-neon-cyan/40 shadow-lg shadow-cyan-500/10">
      <CardHeader><CardTitle className="flex items-center gap-2"><Sparkles className="h-5 w-5 text-neon-cyan" aria-hidden="true" />{plan.name}</CardTitle></CardHeader>
      <CardContent className="space-y-4 text-sm">
        <p><span className="font-display text-4xl font-bold">{rupees(price)}</span><span className="text-zinc-400">{tax?.gst && !tax.inclusive ? " + GST" : ""} / {usable === "year" ? "year" : "month"}</span>
          {usable === "year" && free > 0 && <span className="ml-2 rounded-full bg-lime-300/15 px-2 py-0.5 text-xs text-lime-200">{free} month{free === 1 ? "" : "s"} free</span>}</p>
        {gstNote && <p className="-mt-2 text-xs text-zinc-400">{gstNote}</p>}
        {plan.description && <p className="text-zinc-400">{plan.description}</p>}
        {plan.features.length > 0 && <ul className="space-y-1">{plan.features.map((f) => <li key={f} className="flex gap-2"><Check className="mt-0.5 h-4 w-4 shrink-0 text-lime-300" aria-hidden="true" />{f}</li>)}</ul>}
        <Limits values={plan.limits} />
        {msg && <Alert kind={msg.k}>{msg.t}</Alert>}
        {current?.plan_ends_at && <p className="rounded-xl bg-lime-300/10 px-3 py-2 text-lime-100">You're on {plan.name} until {new Date(current.plan_ends_at).toLocaleDateString()}.</p>}
        {!me ? (
          <div className="flex flex-wrap gap-2">
            <Link to="/register" className={buttonVariants()}>Create an account to request {plan.name}</Link>
            <Link to="/login" className={buttonVariants({ variant: "ghost" })}>Log in</Link>
          </div>
        ) : !me.verified ? (
          <p className="text-amber-200">Verify your email address first (check your inbox for the code), then come back here.</p>
        ) : open ? (
          <div className="space-y-2">
            <p className="text-zinc-300">You requested {open.plan_name} ({open.period === "year" ? "1 year" : "1 month"}) on {new Date(open.created_at).toLocaleDateString()}. We'll email you payment details.</p>
            <Button variant="ghost" size="sm" onClick={() => cancel(open.id)}>Cancel request</Button>
          </div>
        ) : (
          <div className="space-y-2">
            <BillingFields id={`bill-${plan.slug}`} value={bill} onChange={setBill} gst={!!tax?.gst} />
            <Label htmlFor={`msg-${plan.slug}`}>Message (optional)</Label>
            <Textarea id={`msg-${plan.slug}`} maxLength={500} rows={2} placeholder="e.g. preferred payment method (UPI or bank transfer)" value={message} onChange={(e) => setMessage(e.target.value)} />
            <Button disabled={busy} onClick={request}>{current ? "Request a renewal" : `Request ${plan.name}`} · {usable === "year" ? "1 year" : "1 month"}, {rupees(due)}{tax?.gst ? " incl. GST" : ""}</Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
