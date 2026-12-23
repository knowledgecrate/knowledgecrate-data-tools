// Admin panels: Security (IP rules), Roles, Email (SMTP, templates, notifications), System, SEO.
import { useEffect, useState } from "react";
import { Ban, Check, Mail, RefreshCw, Trash2 } from "lucide-react";
import { api } from "@/lib/api";
import { useLoad } from "@/lib/useLoad";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Badge, Input, Label, Select, Switch, Textarea } from "@/components/ui/input";
import { cn } from "@/lib/cn";

type Msg = { k: "success" | "error"; t: string } | null;
function useMsg() {
  const [msg, setMsg] = useState<Msg>(null);
  const run = (p: Promise<unknown>, ok: string, after?: () => void) =>
    p.then(() => { setMsg({ k: "success", t: ok }); after?.(); }).catch((e) => setMsg({ k: "error", t: e.message }));
  return { msg, setMsg, run };
}
const H1 = ({ children }: { children: React.ReactNode }) => <h1 className="font-display text-2xl font-bold">{children}</h1>;
const when = (iso: string | null) => (iso ? new Date(iso).toLocaleString() : "—");

// ------------------------------------------------------------------ Security
type Rule = { id: number; target: string | null; ip_hash: string | null; action: string; reason: string | null; expires_at: string | null; created_at: string; expired: boolean };
export function SecurityTab() {
  const { data, err, reload } = useLoad<{ rules: Rule[]; your_ip_hash: string; admin_ip_allowlist: boolean }>("/api/v1/admin/ip-rules");
  const { msg, run } = useMsg();
  const [f, setF] = useState({ target: "", action: "block", reason: "", expires_in_hours: "" });
  const add = () => run(api("/api/v1/admin/ip-rules", { method: "POST", json: { target: f.target, action: f.action, reason: f.reason || null, expires_in_hours: f.expires_in_hours ? Number(f.expires_in_hours) : null } }),
    "Rule added. It applies within seconds.", () => { setF({ ...f, target: "", reason: "" }); reload(); });
  return (
    <div className="space-y-6">
      <H1>Security</H1>
      {(err || msg) && <Alert kind={msg?.k ?? "error"}>{msg?.t ?? err}</Alert>}
      <Card><CardHeader><CardTitle>IP block and allow rules</CardTitle></CardHeader><CardContent className="space-y-4 text-sm">
        <p className="text-zinc-400">Rules apply to the API: uploads, jobs, sign-in and the admin area. Enter an IP address, a CIDR range (e.g. 203.0.113.0/24), or a pseudonymised <em>IP hash</em> copied from the audit log, so you can block the source of failed sign-ins without seeing its address. An allow rule wins over a block rule.</p>
        <div className="grid gap-2 sm:grid-cols-[2fr_1fr_2fr_1fr_auto]">
          <Input aria-label="IP, CIDR or IP hash" placeholder="IP, CIDR or IP hash" value={f.target} onChange={(e) => setF({ ...f, target: e.target.value })} />
          <Select aria-label="Action" value={f.action} onChange={(e) => setF({ ...f, action: e.target.value })}><option value="block">Block</option><option value="allow">Allow</option></Select>
          <Input aria-label="Reason" placeholder="Reason (optional)" value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} />
          <Select aria-label="Expires" value={f.expires_in_hours} onChange={(e) => setF({ ...f, expires_in_hours: e.target.value })}>
            <option value="">Never expires</option><option value="1">1 hour</option><option value="24">24 hours</option><option value="168">7 days</option><option value="720">30 days</option>
          </Select>
          <Button disabled={!f.target} onClick={add}>Add</Button>
        </div>
        <div tabIndex={0} role="group" aria-label="Access rules table" className="overflow-x-auto rounded-xl border border-white/10"><table className="w-full text-sm">
          <thead className="bg-white/5 text-left text-zinc-400"><tr><th className="p-2">Target</th><th>Action</th><th>Reason</th><th>Expires</th><th className="relative"><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>{data?.rules.map((r) => (
            <tr key={r.id} className={cn("border-t border-white/5", r.expired && "opacity-50")}>
              <td className="p-2 font-mono text-xs">{r.target ?? `hash ${r.ip_hash?.slice(0, 16)}…`}{r.ip_hash === data.your_ip_hash && <Badge className="ml-2">you</Badge>}</td>
              <td>{r.action === "block" ? <Badge className="text-rose-200"><Ban className="mr-1 h-3 w-3" />block</Badge> : <Badge className="text-lime-200"><Check className="mr-1 h-3 w-3" />allow</Badge>}</td>
              <td className="text-zinc-400">{r.reason}</td><td className="text-xs text-mute">{r.expired ? "expired" : when(r.expires_at)}</td>
              <td><Button size="sm" variant="ghost" aria-label="Delete rule" onClick={() => run(api(`/api/v1/admin/ip-rules/${r.id}`, { method: "DELETE" }), "Rule removed.", reload)}><Trash2 className="h-4 w-4" /></Button></td>
            </tr>))}
            {data?.rules.length === 0 && <tr><td colSpan={5} className="p-3 text-mute">No rules.</td></tr>}</tbody></table></div>
        <p className="text-xs text-mute">Your own connection's IP hash: <code className="break-all font-mono">{data?.your_ip_hash}</code></p>
      </CardContent></Card>
      <Card><CardHeader><CardTitle>Admin area allow list</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
        <p className="text-zinc-400">When on, the admin area only works from connections that match an <strong>allow</strong> rule above. Add an allow rule for your own connection first. If you ever lock yourself out, run <code className="font-mono">docker compose exec api python -m app.cli unlock-admin</code> on the server.</p>
        {data && <Switch id="allowlist" label="Restrict the admin area to allow-listed connections" checked={data.admin_ip_allowlist}
          onChange={(v) => run(api("/api/v1/admin/settings/security", { method: "PUT", json: { admin_ip_allowlist: v } }), v ? "Admin allow list on." : "Admin allow list off.", reload)} />}
      </CardContent></Card>
    </div>
  );
}

// ------------------------------------------------------------------ Roles
type Role = { id: number; name: string; description: string | null; builtin: boolean; permissions: string[]; users: number };
type Perm = { code: string; description: string };
export function RolesTab({ superAdmin }: { superAdmin: boolean }) {
  const roles = useLoad<Role[]>("/api/v1/admin/roles");
  const perms = useLoad<Perm[]>("/api/v1/admin/permissions");
  const { msg, run } = useMsg();
  const [edit, setEdit] = useState<Record<number, string[]>>({});
  const [n, setN] = useState({ name: "", description: "" });
  const toggle = (r: Role, code: string) => {
    const cur = edit[r.id] ?? r.permissions;
    setEdit({ ...edit, [r.id]: cur.includes(code) ? cur.filter((c) => c !== code) : [...cur, code] });
  };
  return (
    <div className="space-y-6">
      <H1>Roles &amp; permissions</H1>
      <p className="text-sm text-zinc-400">Permissions are checked on the server for every request. Super admins have every permission; only they can edit roles or assign them (Users tab). Everyone with a role must use two-factor authentication.</p>
      {(roles.err || msg) && <Alert kind={msg?.k ?? "error"}>{msg?.t ?? roles.err}</Alert>}
      {roles.data?.map((r) => {
        const cur = edit[r.id] ?? r.permissions;
        const dirty = edit[r.id] !== undefined && [...cur].sort().join() !== r.permissions.join();
        return (
          <Card key={r.id}><CardHeader className="flex flex-row flex-wrap items-center justify-between gap-2">
            <CardTitle className="flex items-center gap-2">{r.name}{r.builtin && <Badge>built-in</Badge>}<Badge>{r.users} user{r.users === 1 ? "" : "s"}</Badge></CardTitle>
            {superAdmin && <div className="flex gap-2">
              <Button size="sm" disabled={!dirty} onClick={() => run(api(`/api/v1/admin/roles/${r.id}`, { method: "PATCH", json: { permissions: cur } }), `Role ${r.name} saved.`, () => { const { [r.id]: _done, ...rest } = edit; setEdit(rest); roles.reload(); })}>Save</Button>
              {!r.builtin && <Button size="sm" variant="ghost" onClick={() => window.confirm(`Delete role ${r.name}? Users lose its permissions.`) && run(api(`/api/v1/admin/roles/${r.id}`, { method: "DELETE" }), "Role deleted.", roles.reload)}><Trash2 className="h-4 w-4" /></Button>}
            </div>}
          </CardHeader><CardContent>
            {r.description && <p className="mb-3 text-sm text-zinc-400">{r.description}</p>}
            <div className="grid gap-1.5 sm:grid-cols-2">{perms.data?.map((p) => (
              <label key={p.code} className="flex items-start gap-2 text-sm">
                <input type="checkbox" className="mt-1 h-5 w-5" disabled={!superAdmin} checked={cur.includes(p.code)} onChange={() => toggle(r, p.code)} />
                <span><code className="font-mono text-xs text-zinc-200">{p.code}</code><span className="block text-xs text-mute">{p.description}</span></span>
              </label>))}</div>
          </CardContent></Card>
        );
      })}
      {superAdmin && <Card><CardHeader><CardTitle>New role</CardTitle></CardHeader><CardContent className="grid gap-2 sm:grid-cols-[1fr_2fr_auto]">
        <Input aria-label="Role name" placeholder="name, e.g. seo-team" value={n.name} onChange={(e) => setN({ ...n, name: e.target.value })} />
        <Input aria-label="Description" placeholder="What is this role for?" value={n.description} onChange={(e) => setN({ ...n, description: e.target.value })} />
        <Button disabled={!n.name} onClick={() => run(api("/api/v1/admin/roles", { method: "POST", json: { name: n.name, description: n.description || null, permissions: ["dashboard.view"] } }), "Role created. Tick its permissions and save.", () => { setN({ name: "", description: "" }); roles.reload(); })}>Create</Button>
      </CardContent></Card>}
    </div>
  );
}

// ------------------------------------------------------------------ Email
type Smtp = { host: string; port: number; username: string; security: string; mail_from: string; password_set: boolean; source: string; env_host: string | null };
type Tpl = { key: string; label: string; variables: string[]; subject: string; body: string; customised: boolean; default_subject: string; default_body: string };
type Notif = { enabled: boolean; recipients: string; privacy_requests: boolean; security_events: boolean; job_failures_per_hour: number; failed_logins_per_hour: number; disk_free_below_mb: number; queue_length_above: number; cooldown_minutes: number; plan_requests: boolean };
export function EmailTab({ superAdmin }: { superAdmin: boolean }) {
  const [sub, setSub] = useState<"smtp" | "templates" | "notifications">("smtp");
  return (
    <div className="space-y-6">
      <H1>Email</H1>
      <div className="flex flex-wrap gap-2">{(["smtp", "templates", "notifications"] as const).map((k) => <Button key={k} size="sm" variant={k === sub ? "default" : "secondary"} onClick={() => setSub(k)}>{k === "smtp" ? "SMTP server" : k[0].toUpperCase() + k.slice(1)}</Button>)}</div>
      {sub === "smtp" && <SmtpPanel superAdmin={superAdmin} />}
      {sub === "templates" && <TemplatesPanel />}
      {sub === "notifications" && <NotificationsPanel />}
    </div>
  );
}

function SmtpPanel({ superAdmin }: { superAdmin: boolean }) {
  const { data, err, reload } = useLoad<Smtp>("/api/v1/admin/email/smtp");
  const { msg, run } = useMsg();
  const [f, setF] = useState<Smtp & { password: string }>({ host: "", port: 587, username: "", security: "starttls", mail_from: "", password_set: false, source: "none", env_host: null, password: "" });
  useEffect(() => { if (data) setF({ ...data, password: "" }); }, [data]);
  const save = () => run(api("/api/v1/admin/email/smtp", { method: "PUT", json: { host: f.host, port: Number(f.port), username: f.username, security: f.security, mail_from: f.mail_from, ...(f.password ? { password: f.password } : {}) } }), "SMTP settings saved.", reload);
  return (
    <Card><CardContent className="space-y-4 pt-5 text-sm">
      {(err || msg) && <Alert kind={msg?.k ?? "error"}>{msg?.t ?? err}</Alert>}
      <p className="text-zinc-400">{data?.source === "admin" ? "Using the settings below." : data?.source === "env" ? `Using the server's .env settings (${data.env_host}). Enter a host below to manage email here instead.` : "Email is not configured: sign-up codes, sign-in links and password resets can't be sent."}</p>
      <fieldset disabled={!superAdmin} className="grid gap-3 sm:grid-cols-2">
        <div><Label htmlFor="smtp-host">Host</Label><Input id="smtp-host" placeholder="smtp.example.com" value={f.host} onChange={(e) => setF({ ...f, host: e.target.value })} /></div>
        <div className="grid grid-cols-2 gap-2">
          <div><Label htmlFor="smtp-port">Port</Label><Input id="smtp-port" type="number" value={f.port} onChange={(e) => setF({ ...f, port: Number(e.target.value) })} /></div>
          <div><Label htmlFor="smtp-sec">Security</Label><Select id="smtp-sec" value={f.security} onChange={(e) => setF({ ...f, security: e.target.value })}><option value="starttls">STARTTLS (587)</option><option value="ssl">SSL/TLS (465)</option><option value="none">None</option></Select></div>
        </div>
        <div><Label htmlFor="smtp-user">Username</Label><Input id="smtp-user" autoComplete="off" value={f.username} onChange={(e) => setF({ ...f, username: e.target.value })} /></div>
        <div><Label htmlFor="smtp-pw">Password {data?.password_set && <span className="text-xs text-mute">(saved; leave empty to keep)</span>}</Label><Input id="smtp-pw" type="password" autoComplete="new-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></div>
        <div className="sm:col-span-2"><Label htmlFor="smtp-from">From</Label><Input id="smtp-from" placeholder="KnowledgeCrate <no-reply@knowledgecrate.in>" value={f.mail_from} onChange={(e) => setF({ ...f, mail_from: e.target.value })} /></div>
      </fieldset>
      {!superAdmin && <p className="text-xs text-mute">Only a super admin can change the SMTP server.</p>}
      <p className="text-xs text-mute">The password is stored encrypted and is never shown again. Set up SPF, DKIM and DMARC for the sending domain so messages aren't marked as spam.</p>
      <div className="flex flex-wrap gap-2">
        {superAdmin && <Button onClick={save}>Save</Button>}
        <Button variant="secondary" onClick={() => api<{ detail: string }>("/api/v1/admin/email/test", { method: "POST" }).then((r) => run(Promise.resolve(), r.detail)).catch((e) => run(Promise.reject(e), ""))}><Mail className="h-4 w-4" />Send test email to me</Button>
      </div>
    </CardContent></Card>
  );
}

function TemplatesPanel() {
  const { data, err, reload } = useLoad<Tpl[]>("/api/v1/admin/email/templates");
  const { msg, run } = useMsg();
  const [key, setKey] = useState("verify_email");
  const [f, setF] = useState({ subject: "", body: "" });
  const [preview, setPreview] = useState<{ subject: string; body: string; problems: string[] } | null>(null);
  const t = data?.find((x) => x.key === key);
  useEffect(() => { if (t) { setF({ subject: t.subject, body: t.body }); setPreview(null); } }, [t]);
  return (
    <Card><CardContent className="space-y-3 pt-5 text-sm">
      {(err || msg) && <Alert kind={msg?.k ?? "error"}>{msg?.t ?? err}</Alert>}
      <Select aria-label="Template" value={key} onChange={(e) => setKey(e.target.value)}>{data?.map((x) => <option key={x.key} value={x.key}>{x.label}{x.customised ? " (customised)" : ""}</option>)}</Select>
      {t && <p className="text-xs text-mute">Placeholders: {t.variables.length ? t.variables.map((v) => <code key={v} className="mr-2 font-mono text-zinc-300">${v}</code>) : "none"}. Plain text only.</p>}
      <div><Label htmlFor="tpl-subject">Subject</Label><Input id="tpl-subject" value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} /></div>
      <div><Label htmlFor="tpl-body">Body</Label><Textarea id="tpl-body" className="min-h-[220px]" value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} /></div>
      {preview && <div className="rounded-xl border border-white/10 bg-black/30 p-3"><p className="font-semibold">{preview.subject}</p><pre className="mt-2 whitespace-pre-wrap font-sans text-zinc-300">{preview.body}</pre>{preview.problems.length > 0 && <Alert>{preview.problems.join(" ")}</Alert>}</div>}
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => run(api(`/api/v1/admin/email/templates/${key}`, { method: "PUT", json: f }), "Template saved.", reload)}>Save</Button>
        <Button variant="secondary" onClick={() => api<{ subject: string; body: string; problems: string[] }>(`/api/v1/admin/email/templates/${key}/preview`, { method: "POST", json: f }).then(setPreview).catch((e) => run(Promise.reject(e), ""))}>Preview</Button>
        {t?.customised && <Button variant="ghost" onClick={() => run(api(`/api/v1/admin/email/templates/${key}`, { method: "DELETE" }), "Reset to the default text.", reload)}>Reset to default</Button>}
      </div>
    </CardContent></Card>
  );
}

function NotificationsPanel() {
  const { data, err, reload } = useLoad<Notif>("/api/v1/admin/settings/notifications");
  const { msg, run } = useMsg();
  const [f, setF] = useState<Notif | null>(null);
  useEffect(() => setF(data), [data]);
  if (!f) return err ? <Alert>{err}</Alert> : <p className="text-zinc-400">Loading…</p>;
  const num = (k: keyof Notif, label: string, help: string) => (
    <div><Label htmlFor={`n-${k}`}>{label}</Label><Input id={`n-${k}`} type="number" min={0} value={Number(f[k])} onChange={(e) => setF({ ...f, [k]: Number(e.target.value) })} /><p className="mt-1 text-xs text-mute">{help}</p></div>
  );
  return (
    <Card><CardContent className="space-y-4 pt-5 text-sm">
      {(err || msg) && <Alert kind={msg?.k ?? "error"}>{msg?.t ?? err}</Alert>}
      <Switch id="n-enabled" label="Send admin notifications by email" checked={f.enabled} onChange={(v) => setF({ ...f, enabled: v })} />
      <div><Label htmlFor="n-rcpt">Recipients</Label><Input id="n-rcpt" placeholder="ops@example.com, security@example.com" value={f.recipients} onChange={(e) => setF({ ...f, recipients: e.target.value })} /></div>
      <Switch id="n-priv" label="New privacy requests" checked={f.privacy_requests} onChange={(v) => setF({ ...f, privacy_requests: v })} />
      <Switch id="n-plan" label="New plan requests (Pro and other paid plans)" checked={f.plan_requests} onChange={(v) => setF({ ...f, plan_requests: v })} />
      <Switch id="n-sec" label="Security events (two-factor turned off or reset, roles changed, admin allow list changed)" checked={f.security_events} onChange={(v) => setF({ ...f, security_events: v })} />
      <div className="grid gap-3 sm:grid-cols-2">
        {num("job_failures_per_hour", "Failed jobs per hour", "Alert when this many jobs fail within an hour. 0 = off.")}
        {num("failed_logins_per_hour", "Failed sign-ins per hour", "Possible password guessing. 0 = off.")}
        {num("disk_free_below_mb", "Free disk below (MB)", "0 = off.")}
        {num("queue_length_above", "Queue longer than", "Jobs waiting. 0 = off.")}
        {num("cooldown_minutes", "Cooldown (minutes)", "At most one email per problem in this period.")}
      </div>
      <p className="text-xs text-mute">Threshold checks run every 5 minutes. Emails contain counts and references only, never user emails, file names or request details.</p>
      <div className="flex flex-wrap gap-2">
        <Button onClick={() => run(api("/api/v1/admin/settings/notifications", { method: "PUT", json: f }), "Notification rules saved.", reload)}>Save</Button>
        <Button variant="secondary" onClick={() => run(api("/api/v1/admin/notifications/test", { method: "POST" }), "Test notification sent.")}>Send test notification</Button>
      </div>
    </CardContent></Card>
  );
}

// ------------------------------------------------------------------ System
type Worker = { workers: Record<string, { online: boolean; active?: { task: string; job_id: string | null; started: number | null }[]; processed?: number | null; concurrency?: number; uptime_s?: number; message?: string }>; queue_length: number | null; oldest_queued_seconds: number | null; last_24h: Record<string, number>; durations_24h: { tool: string; count: number; avg_s: number; p95_s: number }[] };
type CacheT = { redis_ok: boolean; used_memory_mb?: number; maxmemory_mb?: number; total_keys?: number; groups?: Record<string, { keys: number; description: string }>; settings_cache?: string; error?: string };
type Line = { ts: number; level: string; logger: string; process: string; msg: string };
type Task = { name: string; label: string; schedule: string; last_run_at: string | null; last_status: "ok" | "failed" | null; last_ok_at: string | null; detail: string | null; duration_s: number | null; overdue: boolean };

export function SystemTab({ canManage }: { canManage: boolean }) {
  const tasks = useLoad<{ tasks: Task[] }>("/api/v1/admin/system/tasks");
  const worker = useLoad<Worker>("/api/v1/admin/system/worker");
  const cache = useLoad<CacheT>("/api/v1/admin/system/cache");
  const dbs = useLoad<{ size_mb: number; tables: { table: string; rows: number }[] }>("/api/v1/admin/system/db");
  const [level, setLevel] = useState("WARNING");
  const [q, setQ] = useState("");
  const logs = useLoad<{ lines: Line[]; kept: number }>(`/api/v1/admin/system/logs?limit=300${level ? `&level=${level}` : ""}${q ? `&q=${encodeURIComponent(q)}` : ""}`);
  const { msg, run } = useMsg();
  const [qr, setQr] = useState({ scope: "user", value: "" });
  const w = worker.data;
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between"><H1>System</H1><Button size="sm" variant="secondary" onClick={() => { tasks.reload(); worker.reload(); cache.reload(); logs.reload(); dbs.reload(); }}><RefreshCw className="h-4 w-4" />Refresh</Button></div>
      {msg && <Alert kind={msg.k}>{msg.t}</Alert>}
      <UsageCards />
      <Card><CardHeader><CardTitle>Worker &amp; queue</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
        {worker.err && <Alert>{worker.err}</Alert>}
        {w && (<>
          <div className="flex flex-wrap gap-4">
            <span>Queue: <strong>{w.queue_length ?? "unknown"}</strong></span>
            <span>Oldest waiting: <strong>{w.oldest_queued_seconds != null ? `${w.oldest_queued_seconds}s` : "—"}</strong></span>
            <span>Last 24h: {Object.entries(w.last_24h).map(([k, v]) => <Badge key={k} className="mr-1">{k.toLowerCase()} {v}</Badge>)}</span>
          </div>
          {Object.keys(w.workers).length === 0 && <Alert>No worker answered. Check <code>docker compose ps worker</code>.</Alert>}
          {Object.entries(w.workers).map(([name, x]) => (
            <div key={name} className="rounded-xl border border-white/10 p-3">
              <p className="flex items-center gap-2 font-mono text-xs">{name}<Badge className={x.online ? "text-lime-200" : "text-rose-200"}>{x.online ? "online" : "offline"}</Badge></p>
              <p className="mt-1 text-xs text-zinc-400">{x.message ?? `processed ${x.processed ?? "?"} tasks · concurrency ${x.concurrency ?? "?"} · up ${x.uptime_s ? Math.round(x.uptime_s / 60) : "?"} min`}</p>
              {x.active?.map((a, i) => <p key={i} className="text-xs text-zinc-300">Running: {a.task} {a.job_id && <code className="font-mono">{a.job_id.slice(0, 8)}</code>}</p>)}
            </div>))}
          {w.durations_24h.length > 0 && <table className="w-full text-xs"><thead className="text-left text-mute"><tr><th>Tool</th><th>Jobs</th><th>Average</th><th>95th percentile</th></tr></thead>
            <tbody>{w.durations_24h.map((d) => <tr key={d.tool} className="border-t border-white/5"><td className="py-1">{d.tool}</td><td>{d.count}</td><td>{d.avg_s}s</td><td>{d.p95_s}s</td></tr>)}</tbody></table>}
        </>)}
      </CardContent></Card>

      <Card><CardHeader><CardTitle>Scheduled tasks</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
        {tasks.err && <Alert>{tasks.err}</Alert>}
        {tasks.data && tasks.data.tasks.every((t) => !t.last_run_at) && <Alert>No scheduled task has reported yet. On the host, run <code>sudo scripts/install-cron.sh</code> once to install the schedule.</Alert>}
        {tasks.data?.tasks.map((t) => (
          <div key={t.name} className="rounded-xl border border-white/10 p-3">
            <p className="flex flex-wrap items-center gap-2">{t.label}
              {t.last_status && <Badge className={t.last_status === "ok" ? "text-lime-200" : "text-rose-200"}>{t.last_status === "ok" ? "ok" : "failed"}</Badge>}
              {t.overdue && <Badge className="text-amber-200">overdue</Badge>}</p>
            <p className="mt-1 text-xs text-zinc-400">{t.schedule} · last run {when(t.last_run_at)}{t.duration_s != null ? ` (${t.duration_s}s)` : ""} · last success {when(t.last_ok_at)}</p>
            {t.detail && <pre className="mt-2 whitespace-pre-wrap break-all font-mono text-xs text-zinc-300">{t.detail}</pre>}
          </div>))}
        <p className="text-xs text-mute">Backups are written to /home/backups/knowledgecrate on this server and kept for 14 days. Copy them to another machine as well: a backup on the same disk does not survive losing the disk.</p>
      </CardContent></Card>

      <Card><CardHeader><CardTitle>Caches</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
        {cache.data && !cache.data.redis_ok && <Alert>Redis is unavailable ({cache.data.error}).</Alert>}
        {cache.data?.redis_ok && (<>
          <p className="text-zinc-400">Redis: {cache.data.used_memory_mb} MB of {cache.data.maxmemory_mb} MB · {cache.data.total_keys} keys. {cache.data.settings_cache}</p>
          {Object.entries(cache.data.groups ?? {}).map(([k, g]) => (
            <div key={k} className="flex items-center justify-between gap-2 border-t border-white/5 pt-2"><span>{g.description}: <strong>{g.keys}</strong></span>
              {canManage && <Button size="sm" variant="secondary" onClick={() => run(api("/api/v1/admin/system/cache/clear", { method: "POST", json: { target: k } }), "Cleared.", cache.reload)}>Clear</Button>}</div>))}
          {canManage && <div className="flex items-center justify-between gap-2 border-t border-white/5 pt-2"><span>Settings and IP-rule caches in every process</span><Button size="sm" variant="secondary" onClick={() => run(api("/api/v1/admin/system/cache/clear", { method: "POST", json: { target: "settings" } }), "Caches refreshed.")}>Refresh</Button></div>}
          <p className="text-xs text-mute">The job queue itself is never touched here. Static files are served directly and cached by browsers and Cloudflare; purge Cloudflare's cache from its dashboard after a deploy if needed.</p>
        </>)}
      </CardContent></Card>

      {canManage && <Card><CardHeader><CardTitle>Reset today's quota</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
        <p className="text-zinc-400">Gives back today's daily job allowance, e.g. after jobs failed because of a server problem. Usage history is kept.</p>
        <div className="grid gap-2 sm:grid-cols-[1fr_2fr_auto]">
          <Select aria-label="Scope" value={qr.scope} onChange={(e) => setQr({ ...qr, scope: e.target.value })}><option value="user">One user (user ID)</option><option value="ip_hash">One guest (IP hash)</option><option value="all">Everyone</option></Select>
          <Input aria-label="User ID or IP hash" disabled={qr.scope === "all"} placeholder={qr.scope === "user" ? "User ID (Users tab)" : "IP hash (audit log)"} value={qr.value} onChange={(e) => setQr({ ...qr, value: e.target.value })} />
          <Button variant="secondary" onClick={() => (qr.scope !== "all" || window.confirm("Reset today's quota for everyone?")) && run(api<{ reset: number }>("/api/v1/admin/system/quota/reset", { method: "POST", json: { scope: qr.scope, value: qr.value || null } }), "Quota reset.")}>Reset</Button>
        </div>
      </CardContent></Card>}

      <Card><CardHeader><CardTitle>Application logs</CardTitle></CardHeader><CardContent className="space-y-3 text-sm">
        <div className="flex flex-wrap gap-2">
          <Select aria-label="Minimum level" className="w-40" value={level} onChange={(e) => setLevel(e.target.value)}><option value="">All levels</option><option value="INFO">Info+</option><option value="WARNING">Warnings+</option><option value="ERROR">Errors</option></Select>
          <Input aria-label="Search logs" className="max-w-xs" placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        {logs.err && <Alert>{logs.err}</Alert>}
        <div className="max-h-[28rem] overflow-auto rounded-xl border border-white/10 bg-black/40 p-2 font-mono text-xs">
          {logs.data?.lines.map((l, i) => (
            <div key={i} className="whitespace-pre-wrap border-b border-white/5 py-1">
              <span className="text-mute">{new Date(l.ts * 1000).toLocaleString()} </span>
              <span className={cn(l.level === "ERROR" || l.level === "CRITICAL" ? "text-rose-300" : l.level === "WARNING" ? "text-amber-300" : "text-zinc-400")}>{l.level} </span>
              <span className="text-cyan-300">{l.logger} </span><span className="text-zinc-200">{l.msg}</span>
            </div>))}
          {logs.data?.lines.length === 0 && <p className="p-2 text-mute">No matching lines.</p>}
        </div>
        <p className="text-xs text-mute">The last {logs.data?.kept ?? 2000} lines from the API and worker. Email addresses, tokens and IP addresses are removed before lines are stored. Full container logs: <code>docker compose logs</code>.</p>
      </CardContent></Card>

      {dbs.data && <Card><CardHeader><CardTitle>Database</CardTitle></CardHeader><CardContent className="text-sm">
        <p className="mb-2 text-zinc-400">{dbs.data.size_mb} MB</p>
        <div className="grid gap-x-6 gap-y-1 text-xs sm:grid-cols-3">{dbs.data.tables.map((t) => <div key={t.table} className="flex justify-between"><span className="text-zinc-400">{t.table}</span><span className="font-mono">{t.rows}</span></div>)}</div>
      </CardContent></Card>}
    </div>
  );
}

// ------------------------------------------------------------------ SEO
type Seo = { path: string; title: string; description: string; noindex: boolean };
export function SeoTab() {
  const { data, err, reload } = useLoad<Seo[]>("/api/v1/admin/seo");
  const { msg, run } = useMsg();
  const [f, setF] = useState<Seo>({ path: "", title: "", description: "", noindex: false });
  return (
    <div className="space-y-6">
      <H1>SEO</H1>
      <p className="text-sm text-zinc-400">Override the title, description or indexing of any page. Changes reach visitors, search engines and link previews within about 15 seconds, and hidden pages leave the sitemap. Search engines show the new text after their next visit, which can take days.</p>
      {(err || msg) && <Alert kind={msg?.k ?? "error"}>{msg?.t ?? err}</Alert>}
      <Card><CardContent className="grid gap-3 pt-5 text-sm">
        <div><Label htmlFor="seo-path">Page path</Label><Input id="seo-path" placeholder="/pdf/merge-pdf" value={f.path} onChange={(e) => setF({ ...f, path: e.target.value })} /></div>
        <div><Label htmlFor="seo-title">Title <span className="text-xs text-mute">({f.title.length}/60 recommended)</span></Label><Input id="seo-title" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} /></div>
        <div><Label htmlFor="seo-desc">Description <span className="text-xs text-mute">({f.description.length}/160 recommended)</span></Label><Textarea id="seo-desc" className="min-h-[80px] font-sans" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></div>
        <Switch id="seo-noindex" label="Hide from search engines (noindex)" checked={f.noindex} onChange={(v) => setF({ ...f, noindex: v })} />
        <Button disabled={!f.path || !f.title || !f.description} onClick={() => run(api("/api/v1/admin/seo", { method: "PUT", json: f }), "Saved.", () => { setF({ path: "", title: "", description: "", noindex: false }); reload(); })}>Save override</Button>
      </CardContent></Card>
      <div className="space-y-2">{data?.map((s) => (
        <Card key={s.path}><CardContent className="flex items-start justify-between gap-3 pt-5 text-sm">
          <div><p className="font-mono text-xs text-zinc-400">{s.path}{s.noindex && <Badge className="ml-2 text-amber-200">noindex</Badge>}</p><p className="font-semibold">{s.title}</p><p className="text-zinc-400">{s.description}</p></div>
          <div className="flex gap-1"><Button size="sm" variant="secondary" onClick={() => setF(s)}>Edit</Button>
            <Button size="sm" variant="ghost" aria-label={`Delete override for ${s.path}`} onClick={() => run(api(`/api/v1/admin/seo?path=${encodeURIComponent(s.path)}`, { method: "DELETE" }), "Override removed.", reload)}><Trash2 className="h-4 w-4" /></Button></div>
        </CardContent></Card>))}
        {data?.length === 0 && <p className="text-sm text-mute">No overrides: every page uses its built-in title and description.</p>}
      </div>
    </div>
  );
}

type Usage = {
  days: number;
  per_day: { day: string; jobs: number; api: number; failed: number }[];
  tools: { tool: string; jobs: number; failed: number; api: number; failure_rate: number }[];
  malware: { configured: boolean; reachable: boolean; version: string | null; enabled: boolean; scanned: number; clean: number; errors: number; blocked: number };
};

/** Jobs per day (website / API / failed), top tools, and malware scanning status. */
function UsageCards() {
  const [days, setDays] = useState(14);
  const u = useLoad<Usage>(`/api/v1/admin/system/usage?days=${days}`);
  const d = u.data;
  const max = Math.max(1, ...(d?.per_day.map((x) => x.jobs) ?? [1]));
  const total = d?.per_day.reduce((n, x) => n + x.jobs, 0) ?? 0;
  const api = d?.per_day.reduce((n, x) => n + x.api, 0) ?? 0;
  const failed = d?.per_day.reduce((n, x) => n + x.failed, 0) ?? 0;
  const m = d?.malware;
  return (<>
    <Card><CardHeader><CardTitle className="flex flex-wrap items-center justify-between gap-2">Usage
      <Select aria-label="Period" className="w-36" value={days} onChange={(e) => setDays(Number(e.target.value))}>
        {[7, 14, 30, 90].map((n) => <option key={n} value={n}>Last {n} days</option>)}</Select>
    </CardTitle></CardHeader><CardContent className="space-y-4 text-sm">
      {u.err && <Alert>{u.err}</Alert>}
      {d && (<>
        <div className="flex flex-wrap gap-4">
          <span>Jobs: <strong>{total}</strong></span><span>Through the API: <strong>{api}</strong></span>
          <span>Failed: <strong>{failed}</strong>{total ? ` (${Math.round((failed / total) * 100)}%)` : ""}</span>
        </div>
        {d.per_day.length > 0 ? (
          <div className="flex h-32 items-end gap-1" role="img" aria-label={`Jobs per day, last ${days} days`}>
            {d.per_day.map((x) => (
              <div key={x.day} className="flex flex-1 flex-col justify-end" title={`${x.day}: ${x.jobs} jobs, ${x.api} via API, ${x.failed} failed`}>
                <div className="rounded-t bg-neon-cyan/70" style={{ height: `${((x.jobs - x.api) / max) * 100}%` }} />
                <div className="bg-fuchsia-400/70" style={{ height: `${(x.api / max) * 100}%` }} />
              </div>))}
          </div>) : <p className="text-mute">No jobs in this period.</p>}
        <p className="text-xs text-mute"><span className="mr-1 inline-block h-2 w-3 rounded bg-neon-cyan/70" />website <span className="ml-3 mr-1 inline-block h-2 w-3 rounded bg-fuchsia-400/70" />API. Hover a bar for the day's figures.</p>
        {d.tools.length > 0 && (
          <div tabIndex={0} role="group" aria-label="Jobs per tool table" className="overflow-x-auto"><table className="w-full text-left">
            <thead className="text-mute"><tr><th className="py-1">Tool</th><th>Jobs</th><th>API</th><th>Failed</th></tr></thead>
            <tbody>{d.tools.map((t) => (
              <tr key={t.tool} className="border-t border-white/5"><td className="py-1">{t.tool}</td><td>{t.jobs}</td><td>{t.api}</td>
                <td className={t.failure_rate > 0.2 ? "text-rose-300" : ""}>{t.failed}{t.failed ? ` (${Math.round(t.failure_rate * 100)}%)` : ""}</td></tr>))}
            </tbody></table></div>)}
      </>)}
    </CardContent></Card>
    {m && (
      <Card><CardHeader><CardTitle>Malware scanning</CardTitle></CardHeader><CardContent className="space-y-2 text-sm">
        <p>Scanner: {!m.configured ? <Badge className="text-zinc-400">not configured</Badge> : m.reachable
          ? <Badge className="text-lime-200">online</Badge> : <Badge className="text-rose-200">not answering</Badge>}
          {" "}Scanning uploads: <strong>{m.enabled ? "on" : "off"}</strong></p>
        {m.version && <p className="font-mono text-xs text-zinc-400">{m.version}</p>}
        <p>Last {days} days: {m.scanned} files scanned, <strong className={m.blocked ? "text-rose-300" : ""}>{m.blocked} blocked</strong>, {m.errors} could not be scanned.</p>
        <p className="text-xs text-mute">On/off and what happens when the scanner is down: Settings → malware. Signatures update automatically several times a day.</p>
      </CardContent></Card>)}
  </>);
}
