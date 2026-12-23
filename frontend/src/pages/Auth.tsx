import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "@/lib/api";
import { useApp } from "@/lib/app-context";
import { setSeo } from "@/lib/seo";
import { track } from "@/lib/analytics";
import { Button } from "@/components/ui/button";
import { Alert, Input, Label } from "@/components/ui/input";
import { safeNext } from "@/lib/next";

function useNext(): string {
  const [params] = useSearchParams();
  return safeNext(params.get("next"));
}
const withNext = (path: string, next: string) => next === "/account" ? path : `${path}${path.includes("?") ? "&" : "?"}next=${encodeURIComponent(next)}`;

function Shell({ title, children, sub }: { title: string; sub?: ReactNode; children: ReactNode }) {
  useEffect(() => setSeo(title, `${title} to KnowledgeCrate`, location.pathname, true), [title]);
  return (
    <div className="mx-auto max-w-md px-4 py-16">
      <h1 className="font-display text-3xl font-bold">{title}</h1>
      {sub && <p className="mt-2 text-sm text-zinc-400">{sub}</p>}
      <div className="mt-8 rounded-2xl border border-white/10 bg-white/[0.03] p-6">{children}</div>
    </div>
  );
}

function useSubmit() {
  const [err, setErr] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const run = async (fn: () => Promise<void>) => {
    setErr(null); setMsg(null); setBusy(true);
    try { await fn(); } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };
  return { err, msg, setMsg, busy, run };
}

/** Second sign-in step when the account has two-factor authentication on. */
function MfaStep({ onDone }: { onDone: () => Promise<void> }) {
  const [code, setCode] = useState("");
  const [recovery, setRecovery] = useState(false);
  const s = useSubmit();
  const submit = (e: FormEvent) => { e.preventDefault(); s.run(async () => { await api("/api/v1/auth/mfa/verify", { method: "POST", json: { code } }); await onDone(); }); };
  return (
    <form onSubmit={submit} className="space-y-4">
      <p className="text-sm text-zinc-300">{recovery ? "Enter one of your recovery codes. Each code works once." : "Open your authenticator app and enter the 6-digit code for KnowledgeCrate."}</p>
      <div><Label htmlFor="mfa-code">{recovery ? "Recovery code" : "Authentication code"}</Label>
        <Input id="mfa-code" autoFocus required autoComplete="one-time-code" inputMode={recovery ? "text" : "numeric"}
          pattern={recovery ? "[A-Za-z0-9 -]{10,12}" : "[0-9 ]{6,7}"} maxLength={recovery ? 12 : 7} value={code} onChange={(e) => setCode(e.target.value)}
          placeholder={recovery ? "abcde-fghjk" : "123456"} /></div>
      {s.err && <Alert>{s.err}</Alert>}
      <Button className="w-full" disabled={s.busy || code.length < 6}>Verify</Button>
      <button type="button" className="w-full text-center text-sm text-zinc-400 hover:text-white" onClick={() => { setRecovery(!recovery); setCode(""); }}>
        {recovery ? "Use my authenticator app instead" : "Lost your phone? Use a recovery code"}
      </button>
    </form>
  );
}

export function Login() {
  const { refreshMe, site } = useApp();
  const nav = useNavigate();
  const next = useNext();
  const [email, setEmail] = useState("");
  const [pw, setPw] = useState("");
  const [mfa, setMfa] = useState(false);
  const s = useSubmit();
  const done = async () => { await refreshMe(); nav(next); };
  const submit = (e: FormEvent) => { e.preventDefault(); s.run(async () => {
    const r = await api<{ mfa_required?: boolean }>("/api/v1/auth/login", { method: "POST", json: { email, password: pw } });
    if (r?.mfa_required) { setPw(""); setMfa(true); return; }
    await done();
  }); };
  if (mfa) return <Shell title="Two-factor check"><MfaStep onDone={done} /></Shell>;
  const magic = () => s.run(async () => { const r = await api<{ message: string }>("/api/v1/auth/magic-link", { method: "POST", json: { email } }); s.setMsg(r.message); });
  return (
    <Shell title="Welcome back" sub={<>New here? <Link to={withNext("/register", next)} className="text-neon-cyan hover:underline">Create a free account</Link></>}>
      <form onSubmit={submit} className="space-y-4">
        <div><Label htmlFor="email">Email</Label><Input id="email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
        <div><Label htmlFor="pw">Password</Label><Input id="pw" type="password" autoComplete="current-password" value={pw} onChange={(e) => setPw(e.target.value)} /></div>
        {s.err && <Alert>{s.err}</Alert>}{s.msg && <Alert kind="success">{s.msg}</Alert>}
        <Button className="w-full" disabled={s.busy || !pw}>Log in</Button>
        {site?.registration.magic_links_enabled !== false && <Button type="button" variant="secondary" className="w-full" disabled={s.busy || !email} onClick={magic}>Email me a sign-in link</Button>}
        <p className="text-center text-sm"><Link to="/forgot-password" className="text-zinc-400 hover:text-white">Forgot password?</Link></p>
      </form>
    </Shell>
  );
}

export function Register() {
  const nav = useNavigate();
  const next = useNext();
  const [f, setF] = useState({ email: "", password: "", display_name: "", born: "", accept: false });
  const s = useSubmit();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    s.run(async () => {
      await api("/api/v1/auth/register", { method: "POST", json: { email: f.email, password: f.password, display_name: f.display_name || null, accept_terms: f.accept, birth_date: f.born } });
      track("registration_completed");
      nav(withNext(`/verify?email=${encodeURIComponent(f.email)}`, next));
    });
  };
  return (
    <Shell title="Create your account" sub="Free. Higher daily limits and job history. Email verification required.">
      <form onSubmit={submit} className="space-y-4">
        <div><Label htmlFor="name">Name (optional)</Label><Input id="name" autoComplete="name" value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} /></div>
        <div><Label htmlFor="email">Email</Label><Input id="email" type="email" autoComplete="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></div>
        <div><Label htmlFor="pw">Password</Label><Input id="pw" type="password" autoComplete="new-password" required minLength={10} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
          <p className="mt-1 text-xs text-mute">At least 10 characters with upper and lower case letters and a number.</p></div>
        <div><Label htmlFor="born">Date of birth</Label><Input id="born" type="date" autoComplete="bday" required aria-describedby="born-note" min="1900-01-01" max={new Date().toISOString().slice(0, 10)} value={f.born} onChange={(e) => setF({ ...f, born: e.target.value })} />
          <p id="born-note" className="mt-1 text-xs text-mute">Accounts are for people aged 18 or over. We only check your age with this date and don't save it.</p></div>
        <label className="flex gap-2 text-sm text-zinc-300">
          <input type="checkbox" required checked={f.accept} onChange={(e) => setF({ ...f, accept: e.target.checked })} className="mt-1" />
          <span>I agree to the <Link to="/terms" className="text-neon-cyan underline">Terms</Link> and have read the <Link to="/privacy" className="text-neon-cyan underline">Privacy Policy</Link>.</span>
        </label>
        {s.err && <Alert>{s.err}</Alert>}
        <Button className="w-full" disabled={s.busy || !f.accept || !f.born}>Create account</Button>
      </form>
    </Shell>
  );
}

export function Verify() {
  const [params] = useSearchParams();
  const next = useNext();
  const { refreshMe } = useApp();
  const nav = useNavigate();
  const [email, setEmail] = useState(params.get("email") ?? "");
  const [code, setCode] = useState("");
  const s = useSubmit();
  const submit = (e: FormEvent) => { e.preventDefault(); s.run(async () => { await api("/api/v1/auth/verify-email", { method: "POST", json: { email, code } }); track("email_verified"); await refreshMe(); nav(next); }); };
  const resend = () => s.run(async () => { const r = await api<{ message: string }>("/api/v1/auth/resend-code", { method: "POST", json: { email } }); s.setMsg(r.message); });
  return (
    <Shell title="Check your inbox" sub="We emailed you a 6-digit code. It expires in 10 minutes.">
      <form onSubmit={submit} className="space-y-4">
        <div><Label htmlFor="email">Email</Label><Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
        <div><Label htmlFor="code">Verification code</Label><Input id="code" inputMode="numeric" autoComplete="one-time-code" pattern="\d{6}" maxLength={6} required className="text-center font-mono text-2xl tracking-[0.5em]" value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} /></div>
        {s.err && <Alert>{s.err}</Alert>}{s.msg && <Alert kind="success">{s.msg}</Alert>}
        <Button className="w-full" disabled={s.busy || code.length !== 6}>Verify email</Button>
        <Button type="button" variant="ghost" className="w-full" disabled={s.busy || !email} onClick={resend}>Resend code</Button>
      </form>
    </Shell>
  );
}

function fragmentToken() {
  return new URLSearchParams(location.hash.slice(1)).get("token") ?? "";
}

export function Magic() {
  const { refreshMe } = useApp();
  const nav = useNavigate();
  const s = useSubmit();
  // explicit click: link scanners/prefetchers can't consume the one-time token
  const [mfa, setMfa] = useState(false);
  const done = async () => { await refreshMe(); nav("/account"); };
  const go = () => s.run(async () => {
    const r = await api<{ mfa_required?: boolean }>("/api/v1/auth/magic-link/consume", { method: "POST", json: { token: fragmentToken() } });
    history.replaceState(null, "", "/auth/magic");
    if (r?.mfa_required) { setMfa(true); return; }
    await done();
  });
  if (mfa) return <Shell title="Two-factor check"><MfaStep onDone={done} /></Shell>;
  return <Shell title="Sign in"><div className="space-y-4">{s.err && <Alert>{s.err}</Alert>}<Button className="w-full" onClick={go} disabled={s.busy || !fragmentToken()}>Continue to KnowledgeCrate</Button></div></Shell>;
}

export function Forgot() {
  const [email, setEmail] = useState("");
  const s = useSubmit();
  const submit = (e: FormEvent) => { e.preventDefault(); s.run(async () => { const r = await api<{ message: string }>("/api/v1/auth/password-reset", { method: "POST", json: { email } }); s.setMsg(r.message); }); };
  return (
    <Shell title="Reset password">
      <form onSubmit={submit} className="space-y-4">
        <div><Label htmlFor="email">Email</Label><Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
        {s.err && <Alert>{s.err}</Alert>}{s.msg && <Alert kind="success">{s.msg}</Alert>}
        <Button className="w-full" disabled={s.busy}>Send reset link</Button>
      </form>
    </Shell>
  );
}

export function Reset() {
  const nav = useNavigate();
  const [pw, setPw] = useState("");
  const s = useSubmit();
  const submit = (e: FormEvent) => { e.preventDefault(); s.run(async () => { await api("/api/v1/auth/password-reset/confirm", { method: "POST", json: { token: fragmentToken(), password: pw } }); history.replaceState(null, "", "/auth/reset"); nav("/login"); }); };
  return (
    <Shell title="Choose a new password">
      <form onSubmit={submit} className="space-y-4">
        <div><Label htmlFor="pw">New password</Label><Input id="pw" type="password" autoComplete="new-password" minLength={10} required value={pw} onChange={(e) => setPw(e.target.value)} /></div>
        {s.err && <Alert>{s.err}</Alert>}
        <Button className="w-full" disabled={s.busy}>Update password</Button>
      </form>
    </Shell>
  );
}
