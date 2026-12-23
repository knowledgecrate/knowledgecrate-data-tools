import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { Database, Download, KeyRound, LayoutDashboard, LogOut, Mail, ShieldCheck, Trash2 } from "lucide-react";
import { cn } from "@/lib/cn";
import { api } from "@/lib/api";
import { useApp } from "@/lib/app-context";
import { setPageSeo } from "@/lib/seo";
import { download } from "@/lib/format";
import type { Job } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Badge, Input, Label } from "@/components/ui/input";
import { TwoFactorCard } from "@/components/TwoFactor";
import { PlanCard } from "@/components/PlanCard";
import { ApiKeysCard } from "@/components/ApiKeysCard";
import { WebhooksCard } from "@/components/WebhooksCard";
import { MailAutomationCard } from "@/components/MailAutomationCard";

type TabId = "overview" | "mail" | "api" | "security" | "data";
const TABS: { id: TabId; label: string; icon: typeof KeyRound; verified?: boolean }[] = [
  { id: "overview", label: "Overview", icon: LayoutDashboard },
  { id: "mail", label: "Email automation", icon: Mail, verified: true },
  { id: "api", label: "API & webhooks", icon: KeyRound, verified: true },
  { id: "security", label: "Security", icon: ShieldCheck },
  { id: "data", label: "Your data", icon: Database },
];
/** Address fragments that open a tab: the tab ids, and older links to a card on the long page. */
const HASH_TAB: Record<string, TabId> = { overview: "overview", mail: "mail", api: "api", webhooks: "api", security: "security", data: "data" };

type Sess = { id: string; user_agent: string; created_at: string; last_seen_at: string; current: boolean };

export default function Account() {
  const { me, meReady, refreshMe } = useApp();
  const nav = useNavigate();
  const [sessions, setSessions] = useState<Sess[]>([]);
  const [jobs, setJobs] = useState<Job[]>([]);
  const [msg, setMsg] = useState<{ k: "error" | "success"; t: string } | null>(null);
  const [pw, setPw] = useState({ current: "", next: "" });
  const [del, setDel] = useState({ password: "", code: "", confirm: "" });

  useEffect(() => setPageSeo("/account"), []);
  const load = () => {
    api<Sess[]>("/api/v1/auth/sessions").then(setSessions).catch(() => undefined);
    api<Job[]>("/api/v1/me/jobs").then(setJobs).catch(() => undefined);
  };
  useEffect(load, []);
  const loc = useLocation();
  const tabs = TABS.filter((t) => !t.verified || me?.verified);
  const fromHash = HASH_TAB[loc.hash.slice(1)];
  const tab = tabs.some((t) => t.id === fromHash) ? fromHash : "overview";
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  // A link such as /account#webhooks opens its tab and scrolls to that card.
  useEffect(() => {
    const id = loc.hash.slice(1);
    if (id && !TABS.some((t) => t.id === id)) setTimeout(() => document.getElementById(id)?.scrollIntoView({ behavior: "smooth" }), 100);
  }, [loc.hash, me]);
  const pick = (id: TabId, focus = false) => { nav({ hash: id === "overview" ? "" : id }, { replace: true }); if (focus) tabRefs.current[id]?.focus(); };
  const onTabKey = (e: KeyboardEvent<HTMLDivElement>) => {
    const i = tabs.findIndex((t) => t.id === tab);
    const to = e.key === "ArrowRight" ? (i + 1) % tabs.length : e.key === "ArrowLeft" ? (i - 1 + tabs.length) % tabs.length
      : e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : -1;
    if (to >= 0) { e.preventDefault(); pick(tabs[to].id, true); }
  };
  if (!meReady) return <p className="mx-auto max-w-xl px-4 py-24 text-center text-zinc-400">Loading…</p>;
  if (me === null) return <Navigate to="/login" replace />;
  const wrap = async (fn: () => Promise<unknown>, ok: string) => { setMsg(null); try { await fn(); setMsg({ k: "success", t: ok }); load(); } catch (e) { setMsg({ k: "error", t: (e as Error).message }); } };

  return (
    <div className="mx-auto max-w-5xl px-4 pt-12">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="font-display text-3xl font-bold">Hey{me.display_name ? `, ${me.display_name}` : ""} 👋</h1>
          <p className="text-zinc-400">{me.email} {me.verified ? <Badge className="ml-2 text-lime-200">verified</Badge> : <Badge className="ml-2 text-amber-200">unverified</Badge>}</p>
        </div>
        <Button variant="secondary" onClick={async () => { await api("/api/v1/auth/logout", { method: "POST" }); await refreshMe(); nav("/"); }}><LogOut className="h-4 w-4" />Log out</Button>
      </div>
      {msg && <div className="mt-6"><Alert kind={msg.k}>{msg.t}</Alert></div>}

      <div role="tablist" aria-label="Account sections" onKeyDown={onTabKey} className="mt-8 flex gap-1 overflow-x-auto border-b border-white/10">
        {tabs.map((t) => (
          <button key={t.id} ref={(el) => { tabRefs.current[t.id] = el; }} type="button" role="tab" id={`tab-${t.id}`} aria-controls={`panel-${t.id}`}
            aria-selected={tab === t.id} tabIndex={tab === t.id ? 0 : -1} onClick={() => pick(t.id)}
            className={cn("-mb-px flex items-center gap-2 whitespace-nowrap border-b-2 px-4 py-2.5 text-sm font-medium",
              tab === t.id ? "border-neon-cyan text-white" : "border-transparent text-zinc-400 hover:text-white")}>
            <t.icon className="h-4 w-4" aria-hidden="true" />{t.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} tabIndex={0} className="outline-none">
        {tab === "overview" && (
          <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
            {me.verified && <PlanCard />}
            <Card className="lg:col-span-2"><CardHeader><CardTitle>Recent jobs</CardTitle></CardHeader><CardContent>
          {jobs.length === 0 ? <p className="text-sm text-zinc-400">No jobs yet.</p> : (
            <div tabIndex={0} role="group" aria-label="Recent jobs table" className="overflow-x-auto"><table className="w-full text-sm"><thead className="text-left text-mute"><tr><th className="py-2">Tool</th><th>Status</th><th>Created</th><th>Result</th></tr></thead>
              <tbody>{jobs.map((j) => (
                <tr key={j.id} className="border-t border-white/5">
                  <td className="py-2">{j.tool_name}</td><td>{j.state.toLowerCase()}</td><td>{new Date(j.created_at).toLocaleString()}</td>
                  <td>{j.outputs.map((o) => <a key={o.id} className="mr-2 text-neon-cyan hover:underline" href={`/api/v1/jobs/${j.id}/files/${o.id}`}>{o.name}</a>)}</td>
                </tr>))}</tbody></table></div>)}
        </CardContent></Card>
          </div>
        )}
        {tab === "mail" && (
          <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
            <MailAutomationCard />
          </div>
        )}
        {tab === "api" && (
          <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
            <ApiKeysCard />
            <WebhooksCard />
          </div>
        )}
        {tab === "security" && (
          <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
            <TwoFactorCard />
        <Card><CardHeader><CardTitle>Active sessions</CardTitle></CardHeader><CardContent className="space-y-2">
          {sessions.map((s) => (
            <div key={s.id} className="flex items-center justify-between gap-2 rounded-xl border border-white/10 p-3 text-sm">
              <div className="min-w-0"><p className="truncate">{s.user_agent || "Unknown device"}</p><p className="text-xs text-mute">Last active {new Date(s.last_seen_at).toLocaleString()}{s.current && " · this device"}</p></div>
              {!s.current && <Button size="sm" variant="secondary" onClick={() => wrap(() => api(`/api/v1/auth/sessions/${s.id}`, { method: "DELETE" }), "Session revoked.")}>Revoke</Button>}
            </div>))}
        </CardContent></Card>
        <Card><CardHeader><CardTitle>Change password</CardTitle></CardHeader><CardContent>
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); wrap(() => api("/api/v1/auth/change-password", { method: "POST", json: { current_password: pw.current, new_password: pw.next } }), "Password changed. Other sessions were signed out."); }}>
            <div><Label htmlFor="cpw">Current password</Label><Input id="cpw" type="password" autoComplete="current-password" value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></div>
            <div><Label htmlFor="npw">New password</Label><Input id="npw" type="password" autoComplete="new-password" value={pw.next} onChange={(e) => setPw({ ...pw, next: e.target.value })} /></div>
            <Button disabled={!pw.current || !pw.next}>Update</Button>
          </form>
        </CardContent></Card>
          </div>
        )}
        {tab === "data" && (
          <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <Card><CardHeader><CardTitle>Your data</CardTitle></CardHeader><CardContent className="space-y-3 text-sm text-zinc-400">
          <p>Download a copy of the personal data we hold about you (account, sessions, job history, consent records).</p>
          <Button variant="secondary" onClick={() => wrap(async () => download(JSON.stringify(await api("/api/v1/auth/export"), null, 2), "knowledgecrate-my-data.json", "application/json"), "Export downloaded.")}><Download className="h-4 w-4" />Export my data</Button>
        </CardContent></Card>
        <Card className="border-rose-500/30"><CardHeader><CardTitle className="text-rose-200">Delete account</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
          <p className="text-zinc-400">Permanently deletes your account, sessions, job history and files, and ends any paid plan. This cannot be undone.</p>
          <div><Label htmlFor="dpw">Password</Label><Input id="dpw" type="password" autoComplete="current-password" value={del.password} onChange={(e) => setDel({ ...del, password: e.target.value })} /></div>
          <p className="text-xs text-mute">No password (magic-link account)? <button className="inline-flex min-h-6 items-center text-neon-cyan underline" onClick={() => wrap(() => api("/api/v1/auth/delete-code", { method: "POST" }), "We emailed you a confirmation code.")}>Email me a code</button></p>
          <div><Label htmlFor="dcode">Or emailed code</Label><Input id="dcode" inputMode="numeric" maxLength={6} value={del.code} onChange={(e) => setDel({ ...del, code: e.target.value.replace(/\D/g, "") })} /></div>
          <div><Label htmlFor="dconf">Type DELETE to confirm</Label><Input id="dconf" value={del.confirm} onChange={(e) => setDel({ ...del, confirm: e.target.value })} /></div>
          <Button variant="destructive" disabled={del.confirm !== "DELETE" || (!del.password && del.code.length !== 6)}
            onClick={() => wrap(async () => { await api("/api/v1/auth/delete-account", { method: "POST", json: { password: del.password || null, code: del.code || null } }); await refreshMe(); nav("/"); }, "Account deleted.")}>
            <Trash2 className="h-4 w-4" />Delete my account
          </Button>
        </CardContent></Card>
          </div>
        )}
      </div>
    </div>
  );
}
