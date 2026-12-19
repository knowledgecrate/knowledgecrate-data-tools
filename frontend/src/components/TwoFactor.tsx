import { useEffect, useState, type FormEvent } from "react";
import { Copy, Download, KeyRound, ShieldCheck } from "lucide-react";
import { api } from "@/lib/api";
import { useApp } from "@/lib/app-context";
import { download } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Badge, Input, Label } from "@/components/ui/input";

type Status = { enabled: boolean; pending: boolean; recovery_codes_left: number; required: boolean; enabled_at: string | null };
type Setup = { secret: string; otpauth_uri: string; qr_svg: string };

/** Account → Two-factor authentication (authenticator app + recovery codes). Required for admins. */
export function TwoFactorCard() {
  const { refreshMe } = useApp();
  const [st, setSt] = useState<Status | null>(null);
  const [setup, setSetup] = useState<Setup | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [mode, setMode] = useState<"idle" | "disable" | "regenerate">("idle");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () => api<Status>("/api/v1/auth/mfa/status").then(setSt).catch((e) => setErr(e.message));
  useEffect(() => { load(); }, []);
  const run = async (fn: () => Promise<void>) => {
    setErr(null); setBusy(true);
    try { await fn(); } catch (e) { setErr((e as Error).message); }
    setBusy(false);
  };

  const start = (e: FormEvent) => { e.preventDefault(); run(async () => { setSetup(await api<Setup>("/api/v1/auth/mfa/setup", { method: "POST", json: { password } })); setPassword(""); setCode(""); }); };
  const enable = (e: FormEvent) => { e.preventDefault(); run(async () => {
    const r = await api<{ recovery_codes: string[] }>("/api/v1/auth/mfa/enable", { method: "POST", json: { code } });
    setCodes(r.recovery_codes); setSetup(null); setCode(""); await load(); await refreshMe();
  }); };
  const disable = (e: FormEvent) => { e.preventDefault(); run(async () => {
    await api("/api/v1/auth/mfa/disable", { method: "POST", json: { password, code } });
    setMode("idle"); setPassword(""); setCode(""); await load(); await refreshMe();
  }); };
  const regenerate = (e: FormEvent) => { e.preventDefault(); run(async () => {
    const r = await api<{ recovery_codes: string[] }>("/api/v1/auth/mfa/recovery-codes", { method: "POST", json: { code } });
    setCodes(r.recovery_codes); setMode("idle"); setCode(""); await load();
  }); };

  return (
    <Card id="security" className="lg:col-span-2">
      <CardHeader><CardTitle className="flex flex-wrap items-center gap-2"><ShieldCheck className="h-5 w-5" />Two-factor authentication
        {st?.enabled ? <Badge className="text-lime-200">on</Badge> : <Badge className="text-zinc-400">off</Badge>}
        {st?.required && !st.enabled && <Badge className="text-amber-200">required for admin access</Badge>}
      </CardTitle></CardHeader>
      <CardContent className="space-y-4 text-sm">
        {err && <Alert>{err}</Alert>}

        {codes && (
          <div className="space-y-3 rounded-2xl border border-lime-300/30 bg-lime-300/5 p-4">
            <p className="font-semibold text-lime-100">Save your recovery codes now</p>
            <p className="text-zinc-300">If you lose your phone, each of these codes lets you sign in once. They won't be shown again.</p>
            <ol className="grid grid-cols-2 gap-2 font-mono text-base sm:grid-cols-5">{codes.map((c) => <li key={c} className="rounded-lg bg-black/30 px-2 py-1 text-center">{c}</li>)}</ol>
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" onClick={() => navigator.clipboard?.writeText(codes.join("\n"))}><Copy className="h-4 w-4" />Copy</Button>
              <Button size="sm" variant="secondary" onClick={() => download(`KnowledgeCrate recovery codes\n\n${codes.join("\n")}\n`, "knowledgecrate-recovery-codes.txt")}><Download className="h-4 w-4" />Download</Button>
              <Button size="sm" onClick={() => setCodes(null)}>I've saved them</Button>
            </div>
          </div>
        )}

        {st && !st.enabled && !setup && (
          <form onSubmit={start} className="space-y-3">
            <p className="text-zinc-400">Protect your account with a code from an authenticator app (for example Aegis, 2FAS, Google Authenticator or 1Password) in addition to your password.</p>
            <div className="max-w-sm"><Label htmlFor="mfa-pw">Confirm your password</Label>
              <Input id="mfa-pw" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></div>
            <Button disabled={busy}><KeyRound className="h-4 w-4" />Set up two-factor</Button>
          </form>
        )}

        {setup && (
          <form onSubmit={enable} className="grid gap-5 sm:grid-cols-[auto_1fr]">
            <img src={`data:image/svg+xml;utf8,${encodeURIComponent(setup.qr_svg)}`} alt="QR code to add KnowledgeCrate to your authenticator app"
              className="h-48 w-48 rounded-xl bg-white p-2" />
            <div className="space-y-3">
              <ol className="list-decimal space-y-1 pl-5 text-zinc-300">
                <li>Scan the QR code with your authenticator app.</li>
                <li>Can't scan? Enter this key manually: <code className="break-all rounded bg-black/40 px-1.5 py-0.5 font-mono text-xs text-zinc-100">{setup.secret.match(/.{1,4}/g)?.join(" ")}</code></li>
                <li>Type the 6-digit code the app shows.</li>
              </ol>
              <div className="max-w-[12rem]"><Label htmlFor="mfa-new">Code</Label>
                <Input id="mfa-new" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9 ]{6,7}" maxLength={7} required value={code} onChange={(e) => setCode(e.target.value)} /></div>
              <div className="flex gap-2"><Button disabled={busy || code.length < 6}>Turn on</Button><Button type="button" variant="ghost" onClick={() => setSetup(null)}>Cancel</Button></div>
            </div>
          </form>
        )}

        {st?.enabled && mode === "idle" && (
          <div className="space-y-3">
            <p className="text-zinc-400">On since {st.enabled_at ? new Date(st.enabled_at).toLocaleDateString() : "—"}. {st.recovery_codes_left} recovery code{st.recovery_codes_left === 1 ? "" : "s"} left.</p>
            {st.recovery_codes_left <= 3 && <Alert kind="info">You're running low on recovery codes. Make new ones.</Alert>}
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" onClick={() => { setMode("regenerate"); setCode(""); }}>New recovery codes</Button>
              <Button size="sm" variant="ghost" onClick={() => { setMode("disable"); setCode(""); setPassword(""); }}>Turn off</Button>
            </div>
          </div>
        )}

        {mode === "regenerate" && (
          <form onSubmit={regenerate} className="flex flex-wrap items-end gap-2">
            <div><Label htmlFor="mfa-regen">Current code from your app</Label><Input id="mfa-regen" inputMode="numeric" autoComplete="one-time-code" maxLength={7} value={code} onChange={(e) => setCode(e.target.value)} /></div>
            <Button disabled={busy || code.length < 6}>Make new codes</Button><Button type="button" variant="ghost" onClick={() => setMode("idle")}>Cancel</Button>
          </form>
        )}

        {mode === "disable" && (
          <form onSubmit={disable} className="space-y-3">
            {st?.required && <Alert kind="info">You have admin access. Without two-factor authentication you can't use the admin area until you turn it on again.</Alert>}
            <div className="grid max-w-lg gap-3 sm:grid-cols-2">
              <div><Label htmlFor="mfa-off-pw">Password</Label><Input id="mfa-off-pw" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} /></div>
              <div><Label htmlFor="mfa-off-code">Code or recovery code</Label><Input id="mfa-off-code" autoComplete="one-time-code" maxLength={12} value={code} onChange={(e) => setCode(e.target.value)} /></div>
            </div>
            <div className="flex gap-2"><Button variant="secondary" disabled={busy || code.length < 6}>Turn off two-factor</Button><Button type="button" variant="ghost" onClick={() => setMode("idle")}>Cancel</Button></div>
          </form>
        )}
      </CardContent>
    </Card>
  );
}
