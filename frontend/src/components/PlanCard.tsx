import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Download, Sparkles } from "lucide-react";
import { api } from "@/lib/api";
import { LIMIT_ROWS, rupees } from "@/lib/plans";
import type { MyPlan } from "@/lib/types";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Badge } from "@/components/ui/input";

const day = (iso: string) => new Date(iso).toLocaleDateString();

/** Account page: current plan, today's allowance, limits, open request and pass history. */
export function PlanCard() {
  const [data, setData] = useState<MyPlan | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = () => api<MyPlan>("/api/v1/me/plan").then(setData).catch((e) => setErr((e as Error).message));
  useEffect(() => { load(); }, []);
  if (!data) return err ? <Alert>{err}</Alert> : null;
  const e = data.entitlements;
  const open = data.requests.find((r) => r.status === "open");
  const paid = e.plan !== "free";
  return (
    <Card className="lg:col-span-2">
      <CardHeader><CardTitle className="flex flex-wrap items-center gap-2">
        {paid && <Sparkles className="h-5 w-5 text-neon-cyan" aria-hidden="true" />}Your plan: {e.plan_name}
        {paid && e.plan_ends_at && <Badge className="text-lime-200">until {day(e.plan_ends_at)}</Badge>}
      </CardTitle></CardHeader>
      <CardContent className="space-y-4 text-sm">
        <p className="text-zinc-400">Today: <strong className="text-zinc-100">{data.remaining_today}</strong> of {e.daily_jobs} file jobs left. Resets at midnight IST.</p>
        <dl className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
          {LIMIT_ROWS.map((r) => <div key={r.key} className="flex justify-between gap-4 border-b border-white/5 pb-1"><dt className="text-zinc-400">{r.label}</dt><dd>{r.show(e[r.key])}</dd></div>)}
        </dl>
        {open && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-white/10 p-3">
            <span>You requested {open.plan_name} ({open.period === "year" ? "1 year" : "1 month"}) on {day(open.created_at)}. We'll email you payment details.</span>
            <Button size="sm" variant="ghost" onClick={() => api(`/api/v1/plans/requests/${open.id}/cancel`, { method: "POST" }).then(load).catch((x) => setErr((x as Error).message))}>Cancel request</Button>
          </div>
        )}
        {data.pricing_page_enabled && !open && <Link to="/pricing" className={buttonVariants({ variant: paid ? "secondary" : "default", size: "sm" })}>{paid ? "Renew or compare plans" : "See Pro"}</Link>}
        {!!data.invoices?.length && (
          <div><h3 className="mb-1 font-medium">Invoices and receipts</h3>
            <ul className="space-y-1">{data.invoices.map((i) => (
              <li key={i.id} className="flex flex-wrap items-center justify-between gap-2 border-b border-white/5 pb-1">
                <span>{i.number} · {day(i.issued_at)} · {rupees(i.total_paise)}{i.cancelled && <Badge className="ml-2 text-rose-200">cancelled</Badge>}</span>
                <a href={`/api/v1/me/invoices/${i.id}/pdf`} download className={buttonVariants({ variant: "ghost", size: "sm" })}><Download className="h-4 w-4" aria-hidden="true" />Download PDF<span className="sr-only"> of {i.number}</span></a>
              </li>))}</ul>
          </div>
        )}
        {data.grants.length > 0 && (
          <details><summary className="cursor-pointer py-1.5 text-zinc-400">Plan history</summary>
            <ul className="mt-2 space-y-1">{data.grants.map((g) => (
              <li key={g.id} className="flex flex-wrap justify-between gap-2"><span>{g.plan_name}: {day(g.starts_at)} – {day(g.ends_at)}</span><span className="text-mute">{g.state}</span></li>
            ))}</ul>
          </details>
        )}
      </CardContent>
    </Card>
  );
}
