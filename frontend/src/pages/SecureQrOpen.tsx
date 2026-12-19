import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Lock, Unlock } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Alert, Input, Label } from "@/components/ui/input";
import { setPageSeo } from "@/lib/seo";
import { open } from "@/lib/secureqr";
import { CopyBtn } from "@/tools/client/common";

// Decrypts a password-protected QR code in the browser. The encrypted message is in the URL #fragment,
// which browsers never send to the server; analytics is given the path only.
export default function SecureQrOpen() {
  const [fragment] = useState(() => window.location.hash.slice(1));
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  useEffect(() => setPageSeo("/q"), []);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try { setMessage(await open(fragment, pw)); setPw(""); } catch (err) { setError((err as Error).message); } finally { setBusy(false); }
  };
  const isLink = message !== null && /^https?:\/\/[^\s]+$/i.test(message.trim());

  return (
    <div className="mx-auto max-w-xl px-4 py-16">
      <h1 className="font-display text-3xl font-bold">Protected QR code</h1>
      {!fragment ? (
        <p className="mt-4 text-zinc-300">Scan a password-protected QR code to open it here, or <Link to="/codes/secure-qr-code" className="text-neon-cyan underline">make one</Link>.</p>
      ) : message === null ? (
        <form onSubmit={submit} className="mt-6 space-y-4">
          <p className="text-zinc-300">This message is encrypted. Enter the password you were given; it is checked on this device only.</p>
          <div><Label htmlFor="qpw">Password</Label><Input id="qpw" type="password" autoComplete="off" autoFocus value={pw} onChange={(e) => setPw(e.target.value)} /></div>
          {error && <Alert>{error}</Alert>}
          <Button type="submit" disabled={busy || !pw}><Unlock className="h-4 w-4" />{busy ? "Unlocking…" : "Unlock"}</Button>
        </form>
      ) : (
        <div className="mt-6 space-y-3">
          <div className="flex items-center justify-between"><span className="flex items-center gap-2 text-sm text-lime-200"><Lock className="h-4 w-4" />Unlocked</span><CopyBtn text={message} /></div>
          <pre className="whitespace-pre-wrap break-words rounded-xl border border-white/10 bg-ink-900/80 p-4 text-sm">{message}</pre>
          {isLink && (<>
            <a href={message.trim()} rel="noopener noreferrer nofollow" target="_blank" className="text-neon-cyan underline">Open this link</a>
            <p className="text-xs text-zinc-500">Only open links from people you trust.</p>
          </>)}
        </div>
      )}
    </div>
  );
}
