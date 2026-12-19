import { useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "@/lib/api";
import { setPageSeo } from "@/lib/seo";
import { Button } from "@/components/ui/button";
import { Alert, Input, Label, Select, Textarea } from "@/components/ui/input";

const KINDS: Record<string, string> = {
  access: "Access / copy of my data", correction: "Correct my data", erasure: "Delete my data",
  optout: "Do not sell or share my personal information", grievance: "Grievance / complaint", nominate: "Nominate someone to act for me (DPDPA)",
};

export default function PrivacyRequest() {
  const [params] = useSearchParams();
  const [kind, setKind] = useState(params.get("kind") && KINDS[params.get("kind")!] ? params.get("kind")! : "access");
  const [email, setEmail] = useState("");
  const [details, setDetails] = useState("");
  const [res, setRes] = useState<{ k: "success" | "error"; t: string } | null>(null);
  useEffect(() => setPageSeo("/privacy-request"), []);
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    try { const r = await api<{ message: string; id: string }>("/api/v1/privacy-requests", { method: "POST", json: { kind, email, details } }); setRes({ k: "success", t: `${r.message} Reference: ${r.id.slice(0, 8)}` }); setDetails(""); }
    catch (err) { setRes({ k: "error", t: (err as Error).message }); }
  };
  return (
    <div className="mx-auto max-w-xl px-4 pt-14">
      <h1 className="font-display text-3xl font-bold">Your privacy rights</h1>
      <p className="mt-2 text-zinc-400">Use this form for data access, correction, deletion, opt-out or grievances under the DPDPA, GDPR, CCPA/CPRA or other laws. Signed-in users can export or delete their data instantly from the account page.</p>
      {kind === "optout" && <Alert kind="info">KnowledgeCrate does not sell or share personal information. You can still submit this request and we'll confirm it on record.</Alert>}
      <form onSubmit={submit} className="mt-6 space-y-4 rounded-2xl border border-white/10 bg-white/[0.03] p-6">
        <div><Label htmlFor="k">Request type</Label><Select id="k" value={kind} onChange={(e) => setKind(e.target.value)}>{Object.entries(KINDS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select></div>
        <div><Label htmlFor="e">Your email (so we can verify and reply)</Label><Input id="e" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} /></div>
        <div><Label htmlFor="d">Details</Label><Textarea id="d" className="min-h-[140px] font-sans" required maxLength={4000} value={details} onChange={(e) => setDetails(e.target.value)} /></div>
        {res && <Alert kind={res.k}>{res.t}</Alert>}
        <Button className="w-full">Submit request</Button>
      </form>
    </div>
  );
}
