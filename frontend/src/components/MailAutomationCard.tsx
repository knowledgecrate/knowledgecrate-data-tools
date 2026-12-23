import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Mail, Plus } from "lucide-react";
import { api } from "@/lib/api";
import { useApp } from "@/lib/app-context";
import { describeRule, providerFor } from "@/lib/mail";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Badge, Input, Label, Select } from "@/components/ui/input";

type Source = "attachments" | "email";
type Connection = { host: string; username: string; folder: string; enabled: boolean; disabled_reason: string | null; created_at: string;
  last_checked_at: string | null; last_ok_at: string | null; last_error: string | null; next_check_at: string | null };
type Rule = { id: string; name: string; enabled: boolean; from_contains: string; subject_contains: string; source: Source; send_results: boolean;
  workflow_id: string | null; workflow_name: string | null; last_matched_at: string | null; problem: string | null };
type Run = { id: number; rule_name: string; sender: string; subject: string; received_at: string | null; files: number; job_id: string | null;
  status: "queued" | "done" | "failed" | "skipped"; detail: string | null; emailed: boolean; created_at: string };
type Flow = { id: string; name: string; problems: Partial<Record<Source, string | null>> };
type Data = { allowed: boolean; connection: Connection | null; rules: Rule[]; runs: Run[]; workflows: Flow[];
  limits: { check_minutes: number; max_rules: number; max_message_mb: number; attach_max_mb: number } };
type Draft = { id?: string; name: string; from_contains: string; subject_contains: string; source: Source; workflow_id: string; send_results: boolean; enabled: boolean };

const STATUS: Record<Run["status"], [string, string]> = {
  queued: ["processing", "text-amber-200"], done: ["done", "text-lime-300"], failed: ["failed", "text-rose-300"], skipped: ["nothing to do", "text-zinc-400"],
};
const when = (s: string | null) => (s ? new Date(s).toLocaleString() : "never");
const blank = (wid = ""): Draft => ({ name: "", from_contains: "", subject_contains: "", source: "attachments", workflow_id: wid, send_results: true, enabled: true });

/** Account → Email automation: connect one mailbox (IMAP, app password), then rules that run a saved workflow. */
export function MailAutomationCard() {
  const { site } = useApp();
  const [data, setData] = useState<Data | null>(null);
  const [msg, setMsg] = useState<{ k: "error" | "success" | "info"; t: string } | null>(null);
  const [form, setForm] = useState({ address: "", host: "", username: "", password: "", folder: "INBOX" });
  const [editingBox, setEditingBox] = useState(false);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [busy, setBusy] = useState(false);
  const load = () => api<Data>("/api/v1/account/mail").then(setData).catch((e) => setMsg({ k: "error", t: (e as Error).message }));
  useEffect(() => { load(); }, []);
  if (!data) return msg ? <Alert>{msg.t}</Alert> : <p className="text-sm text-zinc-400">Loading…</p>;

  const act = async (fn: () => Promise<unknown>, ok?: string) => {
    setMsg(null); setBusy(true);
    try { await fn(); if (ok) setMsg({ k: "success", t: ok }); await load(); return true; }
    catch (e) { setMsg({ k: "error", t: (e as Error).message }); return false; }
    finally { setBusy(false); }
  };
  const provider = providerFor(form.address);
  const setAddress = (address: string) => {
    const p = providerFor(address);
    setForm((f) => ({ ...f, address, username: address.trim(), host: p && "host" in p ? p.host : f.host }));
  };
  const c = data.connection;
  const showForm = data.allowed && (!c || editingBox);
  const connect = () => act(async () => {
    await api("/api/v1/account/mail/connection", { method: "PUT", json: { host: form.host.trim(), username: form.username.trim(), password: form.password, folder: form.folder.trim() || "INBOX" } });
    setForm((f) => ({ ...f, password: "" })); setEditingBox(false);
  }, "Connected. Only emails that arrive from now on are processed.");
  const editBox = () => { if (c) setForm({ address: c.username, host: c.host, username: c.username, password: "", folder: c.folder }); setEditingBox(true); };
  const usable = (f: Flow, s: Source) => !f.problems[s];
  const saveRule = async (d: Draft) => {
    const ok = await act(() => api(d.id ? `/api/v1/account/mail/rules/${d.id}` : "/api/v1/account/mail/rules",
      { method: d.id ? "PUT" : "POST", json: { ...d, id: undefined } }), d.id ? "Rule saved." : "Rule added.");
    if (ok) setDraft(null);
  };
  const chosen = draft && data.workflows.find((w) => w.id === draft.workflow_id);

  return (
    <Card className="lg:col-span-2" id="mail">
      <CardHeader><CardTitle className="flex items-center gap-2"><Mail className="h-5 w-5 text-neon-cyan" aria-hidden="true" />Email automation</CardTitle></CardHeader>
      <CardContent className="space-y-5 text-sm">
        <p className="text-zinc-400">Connect your mailbox and add rules. When a new email matches a rule, its attachments (or the email itself) go through one of
          your saved workflows, and we email you the results. We check every {data.limits.check_minutes} minutes and only ever read: nothing in your mailbox is marked, moved or deleted.</p>
        {!data.allowed && (
          <Alert kind="info">Email automation is part of paid plans.{site?.plans?.pricing_page_enabled && <> <Link to="/pricing" className="underline">See plans</Link>.</>}</Alert>
        )}

        <section aria-labelledby="mail-box" className="space-y-3 rounded-xl border border-white/10 p-4">
          <h3 id="mail-box" className="font-medium text-white">Mailbox</h3>
          {c && !editingBox && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="break-all"><span className="text-zinc-200">{c.username}</span> <span className="text-mute">on {c.host}, folder {c.folder}</span></p>
                {c.enabled ? <Badge className="text-lime-300">on</Badge> : <Badge className="text-zinc-400">off</Badge>}
              </div>
              {!c.enabled && c.disabled_reason && <p className="text-xs text-amber-200">Stopped: {c.disabled_reason}</p>}
              {c.last_error && c.enabled && <p className="text-xs text-rose-300">Last check: {c.last_error}</p>}
              <p className="text-xs text-mute">Last checked {when(c.last_checked_at)} · last successful check {when(c.last_ok_at)}</p>
              <div className="flex flex-wrap gap-2">
                {c.enabled && data.allowed && <Button size="sm" variant="secondary" disabled={busy} onClick={() => act(() => api("/api/v1/account/mail/connection/check", { method: "POST" }), "It will be checked within a minute.")}>Check now</Button>}
                {(data.allowed || c.enabled) && <Button size="sm" variant="ghost" disabled={busy} onClick={() => act(() => api("/api/v1/account/mail/connection", { method: "PATCH", json: { enabled: !c.enabled } }),
                  c.enabled ? "Switched off." : "Switched on. Emails that arrived while it was off are left alone.")}>{c.enabled ? "Switch off" : "Switch on"}</Button>}
                {data.allowed && <Button size="sm" variant="ghost" onClick={editBox}>Change details</Button>}
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => window.confirm("Disconnect this mailbox? The saved app password is deleted. Your rules stay.") &&
                  act(() => api("/api/v1/account/mail/connection", { method: "DELETE" }), "Mailbox disconnected and its app password deleted.")}>Disconnect</Button>
              </div>
            </div>
          )}
          {showForm && (
            <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); connect(); }}>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div><Label htmlFor="mb-address">Email address</Label>
                  <Input id="mb-address" type="email" autoComplete="email" maxLength={254} value={form.address} onChange={(e) => setAddress(e.target.value)} placeholder="you@example.com" /></div>
                <div><Label htmlFor="mb-host">Mail server (IMAP)</Label>
                  <Input id="mb-host" maxLength={253} value={form.host} onChange={(e) => setForm({ ...form, host: e.target.value })} placeholder="imap.example.com" /></div>
                <div><Label htmlFor="mb-user">User name</Label>
                  <Input id="mb-user" autoComplete="off" maxLength={254} value={form.username} onChange={(e) => setForm({ ...form, username: e.target.value })} /></div>
                <div><Label htmlFor="mb-pass">App password{c && editingBox ? " (leave empty to keep the saved one)" : ""}</Label>
                  <Input id="mb-pass" type="password" autoComplete="new-password" maxLength={500} value={form.password} onChange={(e) => setForm({ ...form, password: e.target.value })} /></div>
                <div><Label htmlFor="mb-folder">Folder</Label>
                  <Input id="mb-folder" maxLength={200} value={form.folder} onChange={(e) => setForm({ ...form, folder: e.target.value })} /></div>
              </div>
              {provider && ("unsupported" in provider
                ? <Alert kind="error">{provider.unsupported}</Alert>
                : <p className="rounded-lg bg-white/5 p-3 text-xs text-zinc-300"><span className="font-medium text-white">{provider.name}:</span> {provider.help}</p>)}
              {!provider && <p className="text-xs text-mute">Your provider's help pages give the IMAP server name. Use an app password if your provider offers one, not your normal password. Port 993 with TLS is used.</p>}
              <p className="text-xs text-mute">We log in to check the details before saving them. The app password is stored encrypted, used only to read this mailbox, and deleted when you disconnect.
                Anyone can put any sender on an email, so don't use a rule's sender alone to decide what's trusted.</p>
              <div className="flex flex-wrap gap-2">
                <Button disabled={busy || !form.host.trim() || !form.username.trim() || (!form.password && !(c && editingBox)) || (provider !== null && "unsupported" in provider)}>
                  {busy ? "Checking…" : c ? "Save details" : "Connect mailbox"}</Button>
                {editingBox && <Button type="button" variant="ghost" onClick={() => setEditingBox(false)}>Cancel</Button>}
              </div>
            </form>
          )}
        </section>

        <section aria-labelledby="mail-rules" className="space-y-3 rounded-xl border border-white/10 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 id="mail-rules" className="font-medium text-white">Rules <span className="font-normal text-mute">({data.rules.length} of {data.limits.max_rules})</span></h3>
            {data.allowed && !draft && data.rules.length < data.limits.max_rules && data.workflows.length > 0 &&
              <Button size="sm" variant="secondary" onClick={() => setDraft(blank(data.workflows.find((w) => usable(w, "attachments"))?.id ?? ""))}><Plus className="h-4 w-4" aria-hidden="true" />Add rule</Button>}
          </div>
          {data.workflows.length === 0 && <p className="text-zinc-400">A rule runs one of your saved workflows. <Link to="/workflows" className="text-neon-cyan underline">Build and save a workflow</Link> first.</p>}
          <p className="text-xs text-mute">Every rule that matches an email runs, and each run counts against your daily jobs like any other workflow run. Emails over {data.limits.max_message_mb} MB aren't downloaded.</p>
          {data.rules.map((r) => draft?.id === r.id ? null : (
            <div key={r.id} className="space-y-1 rounded-lg border border-white/10 p-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <p className="font-medium text-zinc-100">{r.name}</p>
                {r.enabled ? <Badge className="text-lime-300">on</Badge> : <Badge className="text-zinc-400">off</Badge>}
              </div>
              <p className="text-zinc-300">{describeRule(r)} → {r.source === "email" ? "the email itself" : "its attachments"} → <span className="text-white">{r.workflow_name ?? "(workflow deleted)"}</span>
                {r.send_results ? ", results emailed to you" : ", results on this page only"}</p>
              {r.problem && r.enabled && <p className="text-xs text-amber-200">{r.problem}</p>}
              <p className="text-xs text-mute">Last matched {when(r.last_matched_at)}</p>
              <div className="flex flex-wrap gap-2 pt-1">
                {data.allowed && <Button size="sm" variant="ghost" onClick={() => setDraft({ id: r.id, name: r.name, from_contains: r.from_contains, subject_contains: r.subject_contains,
                  source: r.source, workflow_id: r.workflow_id ?? "", send_results: r.send_results, enabled: r.enabled })}>Edit</Button>}
                {(data.allowed || r.enabled) && r.workflow_id && <Button size="sm" variant="ghost" disabled={busy} onClick={() => saveRule({ id: r.id, name: r.name, from_contains: r.from_contains,
                  subject_contains: r.subject_contains, source: r.source, workflow_id: r.workflow_id!, send_results: r.send_results, enabled: !r.enabled })}>{r.enabled ? "Switch off" : "Switch on"}</Button>}
                <Button size="sm" variant="ghost" disabled={busy} onClick={() => window.confirm(`Delete the rule "${r.name}"?`) && act(() => api(`/api/v1/account/mail/rules/${r.id}`, { method: "DELETE" }), "Rule deleted.")}>Delete</Button>
              </div>
            </div>
          ))}
          {draft && (
            <form className="space-y-3 rounded-lg border border-neon-cyan/30 p-3" onSubmit={(e) => { e.preventDefault(); saveRule(draft); }}>
              <p className="font-medium text-white">{draft.id ? "Edit rule" : "New rule"}</p>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div className="sm:col-span-2"><Label htmlFor="mr-name">Name</Label>
                  <Input id="mr-name" maxLength={80} value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} placeholder="Supplier invoices" /></div>
                <div><Label htmlFor="mr-from">Sender contains (optional)</Label>
                  <Input id="mr-from" maxLength={500} value={draft.from_contains} onChange={(e) => setDraft({ ...draft, from_contains: e.target.value })} placeholder="billing@shop.example, supplier.in" /></div>
                <div><Label htmlFor="mr-subject">Subject contains (optional)</Label>
                  <Input id="mr-subject" maxLength={500} value={draft.subject_contains} onChange={(e) => setDraft({ ...draft, subject_contains: e.target.value })} placeholder="invoice, receipt" /></div>
                <div><Label htmlFor="mr-source">Work on</Label>
                  <Select id="mr-source" value={draft.source} onChange={(e) => setDraft({ ...draft, source: e.target.value as Source })}>
                    <option value="attachments">The attachments</option><option value="email">The email itself (as a text file)</option>
                  </Select></div>
                <div><Label htmlFor="mr-flow">Saved workflow</Label>
                  <Select id="mr-flow" value={draft.workflow_id} onChange={(e) => setDraft({ ...draft, workflow_id: e.target.value })}>
                    <option value="">Choose…</option>
                    {data.workflows.map((w) => <option key={w.id} value={w.id}>{w.name}{usable(w, draft.source) ? "" : " (can't be used)"}</option>)}
                  </Select></div>
              </div>
              <p className="text-xs text-mute">Separate several words with commas: any one of them is enough. Leave both empty to act on every new email.</p>
              {chosen && chosen.problems[draft.source] && <Alert kind="info">{chosen.problems[draft.source]}</Alert>}
              <label className="flex items-start gap-3"><input type="checkbox" className="h-6 w-6 shrink-0" checked={draft.send_results}
                onChange={(e) => setDraft({ ...draft, send_results: e.target.checked })} />
                <span>Email me the results (attached when they're under {data.limits.attach_max_mb} MB). Failures are always emailed.</span></label>
              <div className="flex flex-wrap gap-2">
                <Button disabled={busy || !draft.name.trim() || !draft.workflow_id || !!chosen?.problems[draft.source]}>{draft.id ? "Save rule" : "Add rule"}</Button>
                <Button type="button" variant="ghost" onClick={() => setDraft(null)}>Cancel</Button>
              </div>
            </form>
          )}
        </section>

        {data.runs.length > 0 && (
          <details className="rounded-xl border border-white/10 p-3" open>
            <summary className="cursor-pointer text-zinc-300">Activity in the last 7 days ({data.runs.length})</summary>
            <div tabIndex={0} role="group" aria-label="Email automation activity table" className="mt-2 overflow-x-auto"><table className="w-full text-xs">
              <thead className="text-left text-mute"><tr><th className="py-1">When</th><th>Rule</th><th>Email</th><th>Result</th></tr></thead>
              <tbody>{data.runs.map((r) => (
                <tr key={r.id} className="border-t border-white/5 align-top">
                  <td className="whitespace-nowrap py-1.5 pr-2">{new Date(r.created_at).toLocaleString()}</td>
                  <td className="pr-2">{r.rule_name}</td>
                  <td className="max-w-[16rem] break-words pr-2"><span className="text-zinc-200">{r.subject || "(no subject)"}</span><br /><span className="text-mute">{r.sender}</span></td>
                  <td className={STATUS[r.status][1]}>{STATUS[r.status][0]}{r.files > 0 && ` · ${r.files} file${r.files > 1 ? "s" : ""}`}{r.emailed && " · emailed"}
                    {r.detail && <span className="block text-mute">{r.detail}</span>}</td>
                </tr>))}</tbody>
            </table></div>
          </details>
        )}
        {msg && <Alert kind={msg.k}>{msg.t}</Alert>}
      </CardContent>
    </Card>
  );
}
