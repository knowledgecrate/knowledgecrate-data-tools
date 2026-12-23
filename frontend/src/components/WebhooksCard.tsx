import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Webhook } from "lucide-react";
import { api } from "@/lib/api";
import { useApp } from "@/lib/app-context";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Badge, Input, Label } from "@/components/ui/input";
import { CopyBtn } from "@/tools/client/common";

type Endpoint = { id: string; url: string; created_at: string; enabled: boolean; disabled_reason: string | null; consecutive_failures: number; last_success_at: string | null };
type Delivery = { id: number; endpoint_id: string; event: string; job_id: string | null; status: "pending" | "sent" | "failed" | "skipped";
  attempts: number; last_status_code: number | null; last_error: string | null; created_at: string; delivered_at: string | null; next_attempt_at: string | null };
type Data = { endpoints: Endpoint[]; deliveries: Delivery[]; allowed: boolean; max_endpoints: number; events: string[] };

const STATUS_TINT: Record<Delivery["status"], string> = { sent: "text-lime-300", pending: "text-amber-200", failed: "text-rose-300", skipped: "text-zinc-400" };

/** Account page: webhook endpoints for jobs made with API keys. The signing secret is shown once. */
export function WebhooksCard() {
  const { site } = useApp();
  const [data, setData] = useState<Data | null>(null);
  const [url, setUrl] = useState("");
  const [fresh, setFresh] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ k: "error" | "success" | "info"; t: string } | null>(null);
  const load = () => api<Data>("/api/v1/account/webhooks").then(setData).catch((e) => setMsg({ k: "error", t: (e as Error).message }));
  useEffect(() => { load(); }, []);
  if (!data) return msg ? <Alert>{msg.t}</Alert> : null;

  const act = async (fn: () => Promise<unknown>, ok?: string) => {
    setMsg(null);
    try { await fn(); if (ok) setMsg({ k: "success", t: ok }); load(); } catch (e) { setMsg({ k: "error", t: (e as Error).message }); }
  };
  const add = () => act(async () => {
    const r = await api<{ secret: string }>("/api/v1/account/webhooks", { method: "POST", json: { url: url.trim() } });
    setFresh(r.secret); setUrl("");
  });
  const test = (e: Endpoint) => act(async () => {
    const d = await api<Delivery>(`/api/v1/account/webhooks/${e.id}/test`, { method: "POST" });
    setMsg(d.status === "sent" ? { k: "success", t: `Test delivered (HTTP ${d.last_status_code}).` }
      : { k: "error", t: `Test failed: ${d.last_error ?? "no answer"}.` });
  });
  const roll = (e: Endpoint) => window.confirm("Replace the signing secret? Your server must use the new one from now on.") &&
    act(async () => setFresh((await api<{ secret: string }>(`/api/v1/account/webhooks/${e.id}/secret`, { method: "POST" })).secret));
  const toggle = (e: Endpoint) => act(() => api(`/api/v1/account/webhooks/${e.id}`, { method: "PATCH", json: { enabled: !e.enabled } }));
  const remove = (e: Endpoint) => window.confirm(`Delete the webhook to ${e.url}?`) &&
    act(() => api(`/api/v1/account/webhooks/${e.id}`, { method: "DELETE" }), "Webhook deleted.");

  return (
    <Card className="lg:col-span-2" id="webhooks">
      <CardHeader><CardTitle className="flex items-center gap-2"><Webhook className="h-5 w-5 text-neon-cyan" aria-hidden="true" />Webhooks</CardTitle></CardHeader>
      <CardContent className="space-y-4 text-sm">
        <p className="text-zinc-400">When a job you started with an API key finishes, we send a signed message to your server, so it doesn't have to keep asking.
          Events: <code>job.completed</code>, <code>job.failed</code>. How to check the signature: <Link to="/developers#webhooks" className="text-neon-cyan underline">API guide</Link>.</p>
        {!data.allowed && (
          <Alert kind="info">Webhooks are part of paid plans with API access.{site?.plans?.pricing_page_enabled && <> <Link to="/pricing" className="underline">See plans</Link>.</>}</Alert>
        )}
        {fresh && (
          <div className="space-y-2 rounded-xl border border-lime-300/30 bg-lime-300/10 p-3">
            <p className="font-medium text-lime-100">Copy the signing secret now. It won't be shown again.</p>
            <div className="flex items-center gap-2"><code className="flex-1 break-all rounded bg-ink-900/80 px-2 py-1 font-mono text-xs">{fresh}</code><CopyBtn text={fresh} /></div>
            <p className="text-xs text-zinc-400">Your server uses it to check that a message really comes from KnowledgeCrate. Keep it on your server.</p>
            <Button size="sm" variant="ghost" onClick={() => setFresh(null)}>I've saved it</Button>
          </div>
        )}
        {data.endpoints.map((e) => (
          <div key={e.id} className="space-y-2 rounded-xl border border-white/10 p-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <code className="break-all text-xs text-zinc-200">{e.url}</code>
              {e.enabled ? <Badge className="text-lime-300">on</Badge> : <Badge className="text-zinc-400">off</Badge>}
            </div>
            {!e.enabled && e.disabled_reason && <p className="text-xs text-amber-200">{e.disabled_reason}</p>}
            <p className="text-xs text-mute">Last successful delivery: {e.last_success_at ? new Date(e.last_success_at).toLocaleString() : "none yet"}
              {e.consecutive_failures > 0 && ` · ${e.consecutive_failures} failed in a row`}</p>
            <div className="flex flex-wrap gap-2">
              {e.enabled && data.allowed && <Button size="sm" variant="secondary" onClick={() => test(e)}>Send test</Button>}
              {(data.allowed || e.enabled) && <Button size="sm" variant="ghost" onClick={() => toggle(e)}>{e.enabled ? "Switch off" : "Switch on"}</Button>}
              <Button size="sm" variant="ghost" onClick={() => roll(e)}>New secret</Button>
              <Button size="sm" variant="ghost" onClick={() => remove(e)}>Delete</Button>
            </div>
          </div>
        ))}
        {data.allowed && data.endpoints.length < data.max_endpoints && (
          <div className="flex flex-wrap items-end gap-2">
            <div className="min-w-[260px] flex-1"><Label htmlFor="hook-url">Your server's address (https)</Label>
              <Input id="hook-url" type="url" inputMode="url" maxLength={500} placeholder="https://example.com/knowledgecrate-hook" value={url} onChange={(e) => setUrl(e.target.value)} /></div>
            <Button disabled={!url.trim().startsWith("https://")} onClick={add}>Add webhook</Button>
          </div>
        )}
        {data.deliveries.length > 0 && (
          <details className="rounded-xl border border-white/10 p-3">
            <summary className="cursor-pointer text-zinc-300">Recent deliveries ({data.deliveries.length})</summary>
            <div tabIndex={0} role="group" aria-label="Recent deliveries table" className="mt-2 overflow-x-auto"><table className="w-full text-xs">
              <thead className="text-left text-mute"><tr><th className="py-1">When</th><th>Event</th><th>Result</th><th>Tries</th></tr></thead>
              <tbody>{data.deliveries.map((d) => (
                <tr key={d.id} className="border-t border-white/5">
                  <td className="py-1.5">{new Date(d.created_at).toLocaleString()}</td>
                  <td className="font-mono">{d.event}</td>
                  <td className={STATUS_TINT[d.status]}>{d.status}{d.last_status_code ? ` (HTTP ${d.last_status_code})` : ""}{d.last_error && d.status !== "sent" ? `: ${d.last_error}` : ""}
                    {d.next_attempt_at && <span className="text-mute"> · next try {new Date(d.next_attempt_at).toLocaleTimeString()}</span>}</td>
                  <td>{d.attempts}</td>
                </tr>))}</tbody>
            </table></div>
          </details>
        )}
        {msg && <Alert kind={msg.k}>{msg.t}</Alert>}
      </CardContent>
    </Card>
  );
}
