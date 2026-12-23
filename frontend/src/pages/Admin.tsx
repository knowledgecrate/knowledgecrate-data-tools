import { Fragment, useEffect, useRef, useState } from "react";
import { Link, Navigate } from "react-router-dom";
import { Activity, BarChart3, BadgeIndianRupee, Cpu, FileClock, Gauge, KeyRound, LayoutGrid, Lock, Mail, Megaphone, ScrollText, Search, Settings, ShieldCheck, Users, UserCog } from "lucide-react";
import { api } from "@/lib/api";
import { useLoad } from "@/lib/useLoad";
import { EmailTab, RolesTab, SecurityTab, SeoTab, SystemTab } from "@/pages/AdminPanels";
import { PlansTab } from "@/pages/AdminPlans";
import { useApp } from "@/lib/app-context";
import { setPageSeo } from "@/lib/seo";
import type { Catalogue, Job } from "@/lib/types";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Badge, Input, Label, Select, Switch, Textarea } from "@/components/ui/input";
import { cn } from "@/lib/cn";
import { BUILTIN_PAGES } from "@/pages/Legal";
import { htmlToMarkdown } from "@/lib/htmlToMarkdown";

type Tab = "overview" | "jobs" | "users" | "plans" | "roles" | "tools" | "settings" | "content" | "seo" | "email" | "security" | "system" | "privacy" | "audit";
const TABS: { id: Tab; label: string; icon: typeof Gauge; perm: string }[] = [
  { id: "overview", label: "Dashboard", icon: Gauge, perm: "dashboard.view" },
  { id: "jobs", label: "Jobs", icon: FileClock, perm: "jobs.view" },
  { id: "users", label: "Users", icon: Users, perm: "users.view" },
  { id: "plans", label: "Plans", icon: BadgeIndianRupee, perm: "plans.manage" },
  { id: "roles", label: "Roles", icon: UserCog, perm: "users.view" },
  { id: "tools", label: "Tool catalogue", icon: LayoutGrid, perm: "catalogue.manage" },
  { id: "settings", label: "Settings", icon: Settings, perm: "settings.view" },
  { id: "content", label: "Content", icon: Megaphone, perm: "content.manage" },
  { id: "seo", label: "SEO", icon: Search, perm: "seo.manage" },
  { id: "email", label: "Email", icon: Mail, perm: "email.manage" },
  { id: "security", label: "Security", icon: Lock, perm: "security.manage" },
  { id: "system", label: "System", icon: Cpu, perm: "system.view" },
  { id: "privacy", label: "Privacy requests", icon: ShieldCheck, perm: "privacy.manage" },
  { id: "audit", label: "Audit log", icon: ScrollText, perm: "audit.view" },
];

export default function Admin() {
  const { me, meReady } = useApp();
  const [tab, setTab] = useState<Tab>("overview");
  useEffect(() => setPageSeo("/admin"), []);
  if (!meReady) return <p className="mx-auto max-w-xl px-4 py-24 text-center text-zinc-400">Loading…</p>;
  if (me === null) return <Navigate to="/login" replace />;
  const can = (p: string) => me.permissions.includes("*") || me.permissions.includes(p);
  const tabs = TABS.filter((t) => can(t.perm));
  if (!tabs.length) return <div className="mx-auto max-w-xl px-4 py-24 text-center text-zinc-400">You don't have admin access.</div>;
  if (!me.mfa_enabled) return (
    <div className="mx-auto max-w-xl px-4 py-24 text-center">
      <KeyRound className="mx-auto h-10 w-10 text-neon-cyan" />
      <h1 className="mt-4 font-display text-2xl font-bold">Turn on two-factor authentication</h1>
      <p className="mt-2 text-zinc-400">Admin access requires a code from an authenticator app in addition to your password. It takes about a minute.</p>
      <Link to="/account#security" className="mt-6 inline-block"><Button>Set it up now</Button></Link>
    </div>
  );
  const active = tabs.find((t) => t.id === tab) ? tab : tabs[0].id;
  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-6 px-4 pt-8 lg:flex-row">
      <aside className="lg:w-56 lg:shrink-0">
        <p className="mb-3 font-display text-lg font-bold">Admin</p>
        <nav className="flex gap-1 overflow-x-auto lg:flex-col" aria-label="Admin sections">
          {tabs.map((t) => (
            <button key={t.id} onClick={() => setTab(t.id)} className={cn("flex items-center gap-2 whitespace-nowrap rounded-xl px-3 py-2 text-left text-sm", active === t.id ? "bg-white/10 text-white" : "text-zinc-400 hover:bg-white/5")}>
              <t.icon className="h-4 w-4" />{t.label}
            </button>
          ))}
        </nav>
      </aside>
      <div className="min-w-0 flex-1">
        {active === "overview" && <Overview />}
        {active === "jobs" && <Jobs />}
        {active === "users" && <UsersTab superAdmin={me.is_super_admin} canSecurity={can("security.manage")} canManage={can("users.manage")} />}
        {active === "plans" && <PlansTab />}
        {active === "roles" && <RolesTab superAdmin={me.is_super_admin} />}
        {active === "tools" && <Tools />}
        {active === "settings" && <SettingsTab superAdmin={me.is_super_admin} />}
        {active === "content" && <Content />}
        {active === "seo" && <SeoTab />}
        {active === "email" && <EmailTab superAdmin={me.is_super_admin} />}
        {active === "security" && <SecurityTab />}
        {active === "system" && <SystemTab canManage={can("system.manage")} />}
        {active === "privacy" && <PrivacyTab />}
        {active === "audit" && <Audit />}
      </div>
    </div>
  );
}

type OverviewT = { jobs_by_state: Record<string, number>; jobs_24h: number; failed_24h: number; top_tools_24h: { tool: string; count: number }[]; users_total: number; users_verified: number; open_privacy_requests: number; storage: { free_mb: number; used_mb: number }; redis: { ok: boolean; queue_length: number | null }; postgres: { ok: boolean; size_mb: number } };

function Stat({ label, value, warn }: { label: string; value: string | number; warn?: boolean }) {
  return <Card><CardContent className="pt-5"><p className={cn("font-display text-3xl font-bold", warn && "text-amber-300")}>{value}</p><p className="text-sm text-zinc-400">{label}</p></CardContent></Card>;
}

function Overview() {
  const { data, err, reload } = useLoad<OverviewT>("/api/v1/admin/overview");
  useEffect(() => { const t = setInterval(reload, 15000); return () => clearInterval(t); }, [reload]);
  const title = <h1 className="font-display text-2xl font-bold">Dashboard</h1>;
  if (err) return <div className="space-y-6">{title}<Alert>{err}</Alert></div>;
  if (!data) return <div className="space-y-6">{title}<p className="text-zinc-400">Loading…</p></div>;
  return (
    <div className="space-y-6">
      {title}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Jobs (24h)" value={data.jobs_24h} />
        <Stat label="Failed (24h)" value={data.failed_24h} warn={data.failed_24h > 0} />
        <Stat label="Users (verified / total)" value={`${data.users_verified} / ${data.users_total}`} />
        <Stat label="Open privacy requests" value={data.open_privacy_requests} warn={data.open_privacy_requests > 0} />
        <Stat label="Disk free" value={`${(data.storage.free_mb / 1024).toFixed(1)} GB`} warn={data.storage.free_mb < 10240} />
        <Stat label="File storage used" value={`${data.storage.used_mb} MB`} />
        <Stat label="Queue length" value={data.redis.ok ? data.redis.queue_length ?? 0 : "Redis down"} warn={!data.redis.ok} />
        <Stat label="Database size" value={`${data.postgres.size_mb} MB`} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card><CardHeader><CardTitle className="flex items-center gap-2"><Activity className="h-4 w-4" />Jobs by state</CardTitle></CardHeader><CardContent>
          <ul className="space-y-1 text-sm">{Object.entries(data.jobs_by_state).map(([k, v]) => <li key={k} className="flex justify-between"><span>{k}</span><span className="font-mono">{v}</span></li>)}</ul>
        </CardContent></Card>
        <Card><CardHeader><CardTitle className="flex items-center gap-2"><BarChart3 className="h-4 w-4" />Top tools (24h)</CardTitle></CardHeader><CardContent>
          {data.top_tools_24h.length ? <ul className="space-y-1 text-sm">{data.top_tools_24h.map((t) => <li key={t.tool} className="flex justify-between"><span>{t.tool}</span><span className="font-mono">{t.count}</span></li>)}</ul> : <p className="text-sm text-mute">No jobs yet.</p>}
        </CardContent></Card>
      </div>
      <p className="text-xs text-mute">Website analytics live in the Umami dashboard (LAN/localhost only; see docs/ANALYTICS.md).</p>
    </div>
  );
}

function Jobs() {
  const [state, setState] = useState("");
  const { data, err, reload } = useLoad<(Job & { attempts: number; user_id: string | null })[]>(`/api/v1/admin/jobs${state ? `?state=${state}` : ""}`);
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between"><h1 className="font-display text-2xl font-bold">Jobs</h1>
        <Select aria-label="Filter by state" className="w-48" value={state} onChange={(e) => setState(e.target.value)}>
          <option value="">All states</option>{["QUEUED", "PROCESSING", "COMPLETED", "FAILED", "CANCELLED", "EXPIRED"].map((s) => <option key={s}>{s}</option>)}
        </Select></div>
      {err && <Alert>{err}</Alert>}
      <div tabIndex={0} role="group" aria-label="Jobs table" className="overflow-x-auto rounded-2xl border border-white/10"><table className="w-full text-sm">
        <thead className="bg-white/5 text-left text-zinc-400"><tr><th className="p-2">Created</th><th>Tool</th><th>State</th><th>Owner</th><th>Error</th><th className="relative"><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{data?.map((j) => (
          <tr key={j.id} className="border-t border-white/5">
            <td className="p-2 whitespace-nowrap">{new Date(j.created_at).toLocaleString()}</td><td>{j.tool}</td><td><Badge>{j.state}</Badge></td>
            <td className="text-xs text-mute">{j.user_id ? "user" : "guest"}</td><td className="max-w-xs truncate text-xs text-rose-200">{j.error}</td>
            <td>{["QUEUED", "PROCESSING"].includes(j.state) && <Button size="sm" variant="secondary" onClick={() => api(`/api/v1/admin/jobs/${j.id}/cancel`, { method: "POST" }).then(reload)}>Cancel</Button>}</td>
          </tr>))}</tbody></table></div>
      <p className="text-xs text-mute">File names and contents are deliberately not shown to administrators.</p>
    </div>
  );
}

type U = { id: string; email: string; status: string; verified: boolean; roles: string[]; is_super_admin: boolean; mfa_enabled: boolean; created_at: string; last_login_at: string | null };
type USess = { id: string; user_agent: string; created_at: string; last_seen_at: string; mfa: boolean; source: string; current: boolean };
function UsersTab({ superAdmin, canSecurity, canManage }: { superAdmin: boolean; canSecurity: boolean; canManage: boolean }) {
  const [q, setQ] = useState("");
  const { data, err, reload } = useLoad<U[]>(`/api/v1/admin/users${q ? `?q=${encodeURIComponent(q)}` : ""}`);
  const roles = useLoad<{ name: string }[]>("/api/v1/admin/roles");
  const [msg, setMsg] = useState<{ k: "success" | "error"; t: string } | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const act = (p: Promise<unknown>, ok: string, after?: () => void) => p.then(() => { setMsg({ k: "success", t: ok }); reload(); after?.(); }).catch((e) => setMsg({ k: "error", t: e.message }));
  const patch = (id: string, body: object, ok = "Saved.") => act(api(`/api/v1/admin/users/${id}`, { method: "PATCH", json: body }), ok);
  return (
    <div className="space-y-4">
      <h1 className="font-display text-2xl font-bold">Users</h1>
      <Input aria-label="Search by email" placeholder="Search email…" value={q} onChange={(e) => setQ(e.target.value)} className="max-w-sm" />
      {(err || msg) && <Alert kind={msg?.k ?? "error"}>{msg?.t ?? err}</Alert>}
      <div tabIndex={0} role="group" aria-label="Users table" className="overflow-x-auto rounded-2xl border border-white/10"><table className="w-full text-sm">
        <thead className="bg-white/5 text-left text-zinc-400"><tr><th className="p-2">Email</th><th>Status</th><th>Two-factor</th><th>Roles</th><th>Last login</th><th className="relative"><span className="sr-only">Actions</span></th></tr></thead>
        <tbody>{data?.map((u) => (<Fragment key={u.id}>
          <tr className="border-t border-white/5 align-top">
            <td className="p-2">{u.email}{u.is_super_admin && <Badge className="ml-2 text-fuchsia-200">super admin</Badge>}<div className="font-mono text-[10px] text-mute">{u.id}</div></td>
            <td className="py-2"><Badge>{u.status}</Badge></td>
            <td className="py-2">{u.mfa_enabled ? <Badge className="text-lime-200">on</Badge> : <Badge className={u.roles.length || u.is_super_admin ? "text-amber-200" : "text-mute"}>off</Badge>}</td>
            <td className="py-2">{superAdmin && !u.is_super_admin ? (
              <div className="flex flex-wrap gap-x-3 gap-y-1">{roles.data?.map((r) => (
                <label key={r.name} className="flex items-center gap-1 text-xs"><input type="checkbox" className="h-5 w-5" checked={u.roles.includes(r.name)}
                  onChange={(e) => patch(u.id, { roles: e.target.checked ? [...u.roles, r.name] : u.roles.filter((x) => x !== r.name) }, "Roles updated. The user must sign in again.")} />{r.name}</label>))}</div>
            ) : u.roles.join(", ") || <span className="text-mute">—</span>}</td>
            <td className="py-2 text-xs text-mute">{u.last_login_at ? new Date(u.last_login_at).toLocaleString() : "never"}</td>
            <td className="space-x-1 whitespace-nowrap py-2">
              {canSecurity && <Button size="sm" variant="ghost" onClick={() => setOpen(open === u.id ? null : u.id)}>Sessions</Button>}
              {canManage && !u.is_super_admin && (u.status === "DISABLED"
                ? <Button size="sm" variant="secondary" onClick={() => patch(u.id, { status: "ACTIVE" }, "User enabled.")}>Enable</Button>
                : <Button size="sm" variant="secondary" onClick={() => patch(u.id, { status: "DISABLED" }, "User disabled and signed out.")}>Disable</Button>)}
            </td>
          </tr>
          {open === u.id && <tr><td colSpan={6} className="bg-black/20 p-3"><UserSessions user={u} superAdmin={superAdmin} onChange={reload} /></td></tr>}
        </Fragment>))}</tbody></table></div>
    </div>
  );
}

function UserSessions({ user, superAdmin, onChange }: { user: U; superAdmin: boolean; onChange: () => void }) {
  const { data, err, reload } = useLoad<USess[]>(`/api/v1/admin/users/${user.id}/sessions`);
  const [msg, setMsg] = useState<string | null>(null);
  const act = (p: Promise<unknown>, ok: string) => p.then(() => { setMsg(ok); reload(); onChange(); }).catch((e) => setMsg(e.message));
  return (
    <div className="space-y-2 text-sm">
      {(err || msg) && <Alert kind={err ? "error" : "info"}>{err ?? msg}</Alert>}
      {data?.length === 0 && <p className="text-mute">No active sessions.</p>}
      {data?.map((s) => (
        <div key={s.id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-white/10 p-2">
          <div><p className="text-xs">{s.user_agent || "Unknown device"}{s.current && <Badge className="ml-2">this session</Badge>}{s.mfa && <Badge className="ml-2 text-lime-200">2FA</Badge>}</p>
            <p className="text-xs text-mute">Signed in {new Date(s.created_at).toLocaleString()} · last seen {new Date(s.last_seen_at).toLocaleString()} · source {s.source}…</p></div>
          {!s.current && <Button size="sm" variant="ghost" onClick={() => act(api(`/api/v1/admin/users/${user.id}/sessions/${s.id}`, { method: "DELETE" }), "Session signed out.")}>Sign out</Button>}
        </div>))}
      <div className="flex flex-wrap gap-2">
        {!!data?.length && <Button size="sm" variant="secondary" onClick={() => window.confirm(`Sign ${user.email} out everywhere?`) && act(api(`/api/v1/admin/users/${user.id}/sessions`, { method: "DELETE" }), "Signed out everywhere.")}>Sign out everywhere</Button>}
        {superAdmin && user.mfa_enabled && !user.is_super_admin && <Button size="sm" variant="ghost" onClick={() => window.confirm(`Turn off two-factor for ${user.email}? Only do this after confirming their identity another way. They will be emailed.`) && act(api(`/api/v1/admin/users/${user.id}/mfa/reset`, { method: "POST" }), "Two-factor reset. The user has been emailed.")}>Reset two-factor</Button>}
      </div>
    </div>
  );
}

function Tools() {
  const { data, err, reload } = useLoad<Catalogue>("/api/v1/admin/tools");
  const [msg, setMsg] = useState<string | null>(null);
  const patch = (slug: string, body: object) => api(`/api/v1/admin/tools/${slug}`, { method: "PATCH", json: body }).then(reload).catch((e) => setMsg(e.message));
  const patchCat = (slug: string, body: object) => api(`/api/v1/admin/categories/${slug}`, { method: "PATCH", json: body }).then(reload).catch((e) => setMsg(e.message));
  return (
    <div className="space-y-4">
      <h1 className="font-display text-2xl font-bold">Tool catalogue</h1>
      <p className="text-sm text-zinc-400">Hide, feature or reorder tools. Only tools implemented in code can be listed.</p>
      {(err || msg) && <Alert>{err || msg}</Alert>}
      {data?.categories.map((c) => (
        <Card key={c.slug}><CardHeader className="flex flex-row items-center justify-between"><CardTitle>{c.name}</CardTitle>
          <div className="w-40"><Switch id={`cat-${c.slug}`} label="Visible" checked={c.visible !== false} onChange={(v) => patchCat(c.slug, { visible: v })} /></div></CardHeader>
          <CardContent><table className="w-full text-sm"><thead className="text-left text-mute"><tr><th className="py-1">Tool</th><th>Mode</th><th>Order</th><th>Popular</th><th>Visible</th></tr></thead>
            <tbody>{data.tools.filter((t) => t.category === c.slug).map((t) => (
              <tr key={t.slug} className="border-t border-white/5">
                <td className="py-1.5">{t.name}</td><td className="text-xs text-mute">{t.mode}</td>
                <td><Input aria-label={`Order of ${t.name}`} type="number" className="h-8 w-20" defaultValue={t.sort_order} onBlur={(e) => Number(e.target.value) !== t.sort_order && patch(t.slug, { sort_order: Number(e.target.value) })} /></td>
                <td><input type="checkbox" className="h-5 w-5" aria-label={`${t.name} popular`} checked={!!t.popular} onChange={(e) => patch(t.slug, { popular: e.target.checked })} /></td>
                <td><input type="checkbox" className="h-5 w-5" aria-label={`${t.name} visible`} checked={t.visible !== false} onChange={(e) => patch(t.slug, { visible: e.target.checked })} /></td>
              </tr>))}</tbody></table></CardContent></Card>
      ))}
    </div>
  );
}

const SETTING_KEYS = ["limits", "registration", "privacy", "analytics", "branding", "api", "malware", "workflows", "mail"] as const;
function SettingsTab({ superAdmin }: { superAdmin: boolean }) {
  const [key, setKey] = useState<(typeof SETTING_KEYS)[number]>("limits");
  const { data, err, reload } = useLoad<Record<string, unknown>>(`/api/v1/admin/settings/${key}`);
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [msg, setMsg] = useState<{ k: "success" | "error"; t: string } | null>(null);
  useEffect(() => { setDraft(data ?? {}); setMsg(null); }, [data]);
  const save = async () => {
    const changed = Object.fromEntries(Object.entries(draft).filter(([k, v]) => v !== data?.[k]));
    const custom = "custom_script_enabled" in changed || "custom_script_url" in changed;
    if (custom && !window.confirm("Custom tracking scripts run on every page for consenting visitors. The host must also be allowed in CSP_EXTRA_SCRIPT_SRC. This change is audited. Continue?")) return;
    try {
      await api(`/api/v1/admin/settings/${key}`, { method: "PUT", json: changed, headers: custom ? { "X-Confirm": "custom-tracking-script" } : {} });
      setMsg({ k: "success", t: "Saved." }); reload();
    } catch (e) { setMsg({ k: "error", t: (e as Error).message }); }
  };
  return (
    <div className="space-y-4">
      <h1 className="font-display text-2xl font-bold">Settings</h1>
      <div className="flex flex-wrap gap-2">{SETTING_KEYS.map((k) => <Button key={k} size="sm" variant={k === key ? "default" : "secondary"} onClick={() => setKey(k)}>{k}</Button>)}</div>
      {err && <Alert>{err}</Alert>}
      <Card><CardContent className="space-y-4 pt-5">
        {Object.entries(draft).map(([k, v]) => {
          const locked = k.startsWith("custom_script") && !superAdmin;
          if (key === "branding" && k === "theme") return (
            <div key={k}><Label htmlFor="s-theme">theme</Label>
              <Select id="s-theme" value={String(v)} onChange={(e) => setDraft({ ...draft, theme: e.target.value })}>
                {["neon", "ocean", "sunset", "forest", "mono"].map((t) => <option key={t}>{t}</option>)}
              </Select><p className="mt-1 text-xs text-mute">Accent colours for the whole site. Visitors see the change on their next page load.</p></div>
          );
          if (key === "privacy" && k === "postal_address") return (
            <div key={k}><Label htmlFor="s-address">postal address</Label>
              <Textarea id="s-address" className="min-h-[90px] font-sans" maxLength={500} value={String(v ?? "")} onChange={(e) => setDraft({ ...draft, postal_address: e.target.value })} /></div>
          );
          return typeof v === "boolean"
            ? <Switch key={k} id={`s-${k}`} label={k.replace(/_/g, " ")} checked={v} disabled={locked} onChange={(nv) => setDraft({ ...draft, [k]: nv })} />
            : <div key={k}><Label htmlFor={`s-${k}`}>{k.replace(/_/g, " ")}</Label>
                <Input id={`s-${k}`} disabled={locked} type={typeof v === "number" ? "number" : "text"} value={String(v ?? "")}
                  onChange={(e) => setDraft({ ...draft, [k]: typeof v === "number" ? Number(e.target.value) : e.target.value })} /></div>;
        })}
        {key === "analytics" && <p className="text-xs text-mute">GA4 loads only when enabled here <em>and</em> the visitor opts in. Custom script: super admin only, https URL only (no inline code), host must also be listed in the server's CSP_EXTRA_SCRIPT_SRC.</p>}
        {key === "workflows" && <p className="text-xs text-mute">Chains of tools at /workflows. "free_" limits apply to visitors and free accounts, "paid_" to paid plans. Batch files: how many files one run may take when it handles each file separately (each file counts as one job). Saved: how many workflows an account can keep (0 = can't save). Conditions: whether a workflow may end in a check with two branches.</p>}
        {key === "malware" && <p className="text-xs text-mute">Every upload is scanned with ClamAV before processing; infected files are refused and deleted. "block when unavailable": refuse uploads while the scanner is down (safer) instead of accepting them unscanned.</p>}
        {key === "mail" && <p className="text-xs text-mute">Email automation (Account → Email automation): an account connects one mailbox and rules run a saved workflow on new emails. "free" / "paid": who may use it (it also needs saved workflows). Check minutes: how often each mailbox is read. Max message MB: larger emails aren't downloaded. Attach max MB: results up to this size are attached to the result email. Max per check: new emails looked at per mailbox per check.</p>}
        {key === "api" && <p className="text-xs text-mute">Turns the jobs API (personal API keys) on or off for everyone. Daily API limits: "api daily jobs" under limits (Free) and each plan in Plans; 0 means no API access. Webhooks (signed messages to the user's server when an API job finishes): "webhooks free" / "webhooks paid".</p>}
        {key === "privacy" && <p className="text-xs text-mute">"Legal name" (the person or company that runs the site), "postal address" and the grievance contact are public: they appear on the Privacy and Terms pages once filled in. Changing policy_version re-prompts every visitor for cookie consent.</p>}
        {msg && <Alert kind={msg.k}>{msg.t}</Alert>}
        <Button onClick={save}>Save</Button>
      </CardContent></Card>
    </div>
  );
}

function Content() {
  const faqs = useLoad<{ id: number; scope: string; question: string; answer: string }[]>("/api/v1/admin/faqs");
  const anns = useLoad<{ id: number; message: string; level: string; active: boolean }[]>("/api/v1/admin/announcements");
  const [f, setF] = useState({ scope: "home", question: "", answer: "" });
  const [a, setA] = useState("");
  const [msg, setMsg] = useState<{ k: "success" | "error"; t: string } | null>(null);
  const run = (p: Promise<unknown>, ok: string, after?: () => void) => p.then(() => { setMsg({ k: "success", t: ok }); after?.(); }).catch((e) => setMsg({ k: "error", t: e.message }));
  return (
    <div className="space-y-6">
      <h1 className="font-display text-2xl font-bold">Content</h1>
      {msg && <Alert kind={msg.k}>{msg.t}</Alert>}
      <Card><CardHeader><CardTitle>Announcements</CardTitle></CardHeader><CardContent className="space-y-3">
        {anns.data?.map((x) => <div key={x.id} className="flex items-center justify-between text-sm"><span>{x.message}</span><Button size="sm" variant="ghost" onClick={() => run(api(`/api/v1/admin/announcements/${x.id}`, { method: "DELETE" }), "Removed.", anns.reload)}>Remove</Button></div>)}
        <div className="flex gap-2"><Input aria-label="New announcement" placeholder="Announcement text" value={a} onChange={(e) => setA(e.target.value)} /><Button disabled={!a} onClick={() => run(api("/api/v1/admin/announcements", { method: "POST", json: { message: a } }), "Published.", () => { setA(""); anns.reload(); })}>Add</Button></div>
      </CardContent></Card>
      <Card><CardHeader><CardTitle>FAQs</CardTitle></CardHeader><CardContent className="space-y-3">
        {faqs.data?.map((x) => <div key={x.id} className="flex items-start justify-between gap-2 border-b border-white/5 pb-2 text-sm"><div><Badge>{x.scope}</Badge> <strong>{x.question}</strong><p className="text-zinc-400">{x.answer}</p></div><Button size="sm" variant="ghost" onClick={() => run(api(`/api/v1/admin/faqs/${x.id}`, { method: "DELETE" }), "Removed.", faqs.reload)}>Remove</Button></div>)}
        <div className="grid gap-2"><Input aria-label="FAQ scope" placeholder="Scope: home or a tool slug (e.g. merge-pdf)" value={f.scope} onChange={(e) => setF({ ...f, scope: e.target.value })} />
          <Input aria-label="Question" placeholder="Question" value={f.question} onChange={(e) => setF({ ...f, question: e.target.value })} />
          <Textarea aria-label="Answer" className="min-h-[80px] font-sans" placeholder="Answer" value={f.answer} onChange={(e) => setF({ ...f, answer: e.target.value })} />
          <Button disabled={!f.question || !f.answer} onClick={() => run(api("/api/v1/admin/faqs", { method: "POST", json: f }), "FAQ added.", () => { setF({ ...f, question: "", answer: "" }); faqs.reload(); })}>Add FAQ</Button></div>
      </CardContent></Card>
      <LegalPageEditor />
    </div>
  );
}

function PrivacyTab() {
  const { data, err, reload } = useLoad<{ id: string; kind: string; status: string; details: string; created_at: string }[]>("/api/v1/admin/privacy-requests");
  return (
    <div className="space-y-4">
      <h1 className="font-display text-2xl font-bold">Privacy requests</h1>
      <p className="text-sm text-zinc-400">Respond within 30 days. Verify the requester's identity before disclosing or deleting data.</p>
      {err && <Alert>{err}</Alert>}
      {data?.map((r) => (
        <Card key={r.id}><CardContent className="space-y-2 pt-5 text-sm">
          <div className="flex flex-wrap items-center gap-2"><Badge>{r.kind}</Badge><Badge className={r.status === "open" ? "text-amber-200" : ""}>{r.status}</Badge><span className="text-xs text-mute">{new Date(r.created_at).toLocaleString()} · {r.id.slice(0, 8)}</span></div>
          <pre className="whitespace-pre-wrap font-sans text-zinc-300">{r.details}</pre>
          <div className="flex gap-2">{["in_progress", "completed", "rejected"].map((s) => <Button key={s} size="sm" variant="secondary" onClick={() => api(`/api/v1/admin/privacy-requests/${r.id}`, { method: "PATCH", json: { status: s } }).then(reload)}>{s.replace("_", " ")}</Button>)}</div>
        </CardContent></Card>))}
      {data?.length === 0 && <p className="text-mute">No requests.</p>}
    </div>
  );
}

function Audit() {
  const { data, err } = useLoad<{ id: number; action: string; actor: string | null; details: Record<string, unknown>; at: string }[]>("/api/v1/admin/audit");
  return (
    <div className="space-y-4">
      <h1 className="font-display text-2xl font-bold">Audit log</h1>
      {err && <Alert>{err}</Alert>}
      <div tabIndex={0} role="group" aria-label="Audit log table" className="overflow-x-auto rounded-2xl border border-white/10"><table className="w-full text-sm">
        <thead className="bg-white/5 text-left text-zinc-400"><tr><th className="p-2">When</th><th>Action</th><th>Actor</th><th>Details</th></tr></thead>
        <tbody>{data?.map((a) => (
          <tr key={a.id} className="border-t border-white/5 align-top"><td className="p-2 whitespace-nowrap">{new Date(a.at).toLocaleString()}</td><td>{a.action}</td><td className="font-mono text-xs">{a.actor?.slice(0, 8) ?? "—"}</td><td className="font-mono text-xs text-zinc-400">{JSON.stringify(a.details)}</td></tr>))}</tbody>
      </table></div>
    </div>
  );
}

type PageSlug = keyof typeof BUILTIN_PAGES;
/** Privacy, cookies, terms and security pages: edit the published text, or start from the built-in text. */
function LegalPageEditor() {
  const [slug, setSlug] = useState<PageSlug>("terms");
  const [page, setPage] = useState({ title: "", body_markdown: "", version: "" });
  const [source, setSource] = useState<"published" | "built-in" | null>(null);
  const [grab, setGrab] = useState(false);
  const [msg, setMsg] = useState<{ k: "success" | "error"; t: string } | null>(null);
  const hidden = useRef<HTMLDivElement>(null);
  useEffect(() => {
    setMsg(null); setSource(null);
    api<{ title: string; body_markdown: string; version: string }>(`/api/v1/pages/${slug}`)
      .then((p) => { setPage({ title: p.title, body_markdown: p.body_markdown, version: p.version }); setSource("published"); })
      .catch(() => setGrab(true));  // nothing published: start from the built-in text
  }, [slug]);
  useEffect(() => {
    if (!grab || !hidden.current) return;
    const id = window.setTimeout(() => {  // let the built-in page render (it reads site settings)
      if (!hidden.current) return;
      setPage({ title: BUILTIN_PAGES[slug].title, body_markdown: htmlToMarkdown(hidden.current), version: new Date().toISOString().slice(0, 10) });
      setSource("built-in"); setGrab(false);
    }, 50);
    return () => window.clearTimeout(id);
  }, [grab, slug]);
  const Body = BUILTIN_PAGES[slug].Body;
  const publish = async () => {
    try {
      await api(`/api/v1/admin/pages/${slug}`, { method: "PUT", json: { ...page, published: true } });
      setSource("published"); setMsg({ k: "success", t: `Published. Visitors now see this text at /${slug}.` });
    } catch (e) { setMsg({ k: "error", t: (e as Error).message }); }
  };
  return (
    <Card><CardHeader><CardTitle>Legal pages (privacy, cookies, terms, security)</CardTitle></CardHeader><CardContent className="grid gap-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        {(Object.keys(BUILTIN_PAGES) as PageSlug[]).map((k) => <Button key={k} size="sm" variant={k === slug ? "default" : "secondary"} onClick={() => setSlug(k)}>{BUILTIN_PAGES[k].title}</Button>)}
        <a href={`/${slug}`} target="_blank" rel="noreferrer" className="ml-auto text-xs text-neon-cyan underline">View live page</a>
      </div>
      {source === "built-in" && <Alert kind="info">Not edited yet: this is the built-in text, ready to edit. Contact details (grievance email and officer) are copied in as they are now; if you change them in Settings later, update them here too.</Alert>}
      {source === "published" && <p className="text-xs text-mute">Editing the published text.</p>}
      <div><Label htmlFor="lp-title">Title</Label><Input id="lp-title" maxLength={200} value={page.title} onChange={(e) => setPage({ ...page, title: e.target.value })} /></div>
      <div><Label htmlFor="lp-version">Version (shown on the page; use the date of the change)</Label><Input id="lp-version" maxLength={20} value={page.version} onChange={(e) => setPage({ ...page, version: e.target.value })} /></div>
      <div><Label htmlFor="lp-body">Text (Markdown: ## heading, - list item, **bold**, [link](https://…))</Label>
        <Textarea id="lp-body" className="min-h-[420px] font-mono text-xs" value={page.body_markdown} onChange={(e) => setPage({ ...page, body_markdown: e.target.value })} /></div>
      {slug === "privacy" && <p className="text-xs text-mute">To ask every visitor for cookie consent again after a privacy change, also change policy_version under Settings → privacy.</p>}
      {msg && <Alert kind={msg.k}>{msg.t}</Alert>}
      <div><Button disabled={!page.title || !page.body_markdown || !page.version} onClick={publish}>Publish</Button></div>
      {grab && <div ref={hidden} hidden aria-hidden="true"><Body /></div>}
    </CardContent></Card>
  );
}
