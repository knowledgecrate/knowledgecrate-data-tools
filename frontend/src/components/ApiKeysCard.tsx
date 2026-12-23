import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { KeyRound } from "lucide-react";
import { api } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Alert, Badge, Input, Label } from "@/components/ui/input";
import { CopyBtn } from "@/tools/client/common";

type Key = { id: string; name: string; prefix: string; created_at: string; last_used_at: string | null; revoked_at: string | null; jobs_today: number };
type Keys = { keys: Key[]; enabled: boolean; api_limit: number; api_remaining: number; max_keys: number };

/** Account page: create and revoke personal API keys. A new key is shown once. */
export function ApiKeysCard() {
  const [data, setData] = useState<Keys | null>(null);
  const [name, setName] = useState("");
  const [fresh, setFresh] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ k: "error" | "success"; t: string } | null>(null);
  const load = () => api<Keys>("/api/v1/account/api-keys").then(setData).catch((e) => setMsg({ k: "error", t: (e as Error).message }));
  useEffect(() => { load(); }, []);
  if (!data) return msg ? <Alert>{msg.t}</Alert> : null;
  const active = data.keys.filter((k) => !k.revoked_at);
  const create = async () => {
    setMsg(null);
    try {
      const r = await api<{ key: string }>("/api/v1/account/api-keys", { method: "POST", json: { name } });
      setFresh(r.key); setName(""); load();
    } catch (e) { setMsg({ k: "error", t: (e as Error).message }); }
  };
  const revoke = async (k: Key) => {
    if (!window.confirm(`Revoke "${k.name}"? Programs using it stop working immediately.`)) return;
    try { await api(`/api/v1/account/api-keys/${k.id}`, { method: "DELETE" }); setMsg({ k: "success", t: "Key revoked." }); load(); }
    catch (e) { setMsg({ k: "error", t: (e as Error).message }); }
  };
  const canCreate = data.enabled && data.api_limit > 0 && active.length < data.max_keys;
  return (
    <Card className="lg:col-span-2" id="api">
      <CardHeader><CardTitle className="flex items-center gap-2"><KeyRound className="h-5 w-5 text-neon-cyan" aria-hidden="true" />API keys</CardTitle></CardHeader>
      <CardContent className="space-y-4 text-sm">
        <p className="text-zinc-400">Use the file tools from your own programs. See the <Link to="/developers" className="text-neon-cyan underline">API guide</Link>.
          {data.api_limit > 0 && <> Today: <strong className="text-zinc-100">{data.api_remaining}</strong> of {data.api_limit} API jobs left (separate from website use).</>}</p>
        {!data.enabled && <Alert kind="info">The API is turned off at the moment.</Alert>}
        {data.enabled && data.api_limit <= 0 && <Alert kind="info">Your plan doesn't include API access.</Alert>}
        {fresh && (
          <div className="space-y-2 rounded-xl border border-lime-300/30 bg-lime-300/10 p-3">
            <p className="font-medium text-lime-100">Copy your new key now. It won't be shown again.</p>
            <div className="flex items-center gap-2"><code className="flex-1 break-all rounded bg-ink-900/80 px-2 py-1 font-mono text-xs">{fresh}</code><CopyBtn text={fresh} /></div>
            <p className="text-xs text-zinc-400">Treat it like a password: keep it on your server, never in a web page or app that others can download.</p>
            <Button size="sm" variant="ghost" onClick={() => setFresh(null)}>I've saved it</Button>
          </div>
        )}
        {data.keys.length > 0 && (
          <div tabIndex={0} role="group" aria-label="API keys table" className="overflow-x-auto"><table className="w-full">
            <thead className="text-left text-mute"><tr><th className="py-1">Name</th><th>Key</th><th>Created</th><th>Last used</th><th>Jobs today</th><th className="relative"><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>{data.keys.map((k) => (
              <tr key={k.id} className="border-t border-white/5">
                <td className="py-2">{k.name}</td><td className="font-mono text-xs">{k.prefix}…</td>
                <td>{new Date(k.created_at).toLocaleDateString()}</td>
                <td>{k.last_used_at ? new Date(k.last_used_at).toLocaleString() : "never"}</td>
                <td>{k.jobs_today}</td>
                <td className="text-right">{k.revoked_at ? <Badge className="text-zinc-400">revoked</Badge> : <Button size="sm" variant="ghost" onClick={() => revoke(k)}>Revoke</Button>}</td>
              </tr>))}</tbody>
          </table></div>
        )}
        {canCreate && (
          <div className="flex flex-wrap items-end gap-2">
            <div className="min-w-[200px] flex-1"><Label htmlFor="key-name">New key name</Label>
              <Input id="key-name" maxLength={60} placeholder="e.g. Invoice server" value={name} onChange={(e) => setName(e.target.value)} /></div>
            <Button disabled={!name.trim()} onClick={create}>Create key</Button>
          </div>
        )}
        {msg && <Alert kind={msg.k}>{msg.t}</Alert>}
      </CardContent>
    </Card>
  );
}
