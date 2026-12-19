import { useState, type ReactNode } from "react";
import { Check, Copy, Download } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label, Textarea } from "@/components/ui/input";
import { download } from "@/lib/format";

export function CopyBtn({ text }: { text: string }) {
  const [ok, setOk] = useState(false);
  return (
    <Button variant="ghost" size="sm" disabled={!text} onClick={async () => { await navigator.clipboard.writeText(text); setOk(true); setTimeout(() => setOk(false), 1200); }}>
      {ok ? <Check className="h-4 w-4 text-lime-300" /> : <Copy className="h-4 w-4" />}{ok ? "Copied" : "Copy"}
    </Button>
  );
}

export function InputPane({ id, label, value, onChange, placeholder, rows }: { id: string; label: string; value: string; onChange: (v: string) => void; placeholder?: string; rows?: number }) {
  return (
    <div>
      <div className="flex items-center justify-between"><Label htmlFor={id}>{label}</Label>
        <label className="cursor-pointer text-xs text-neon-cyan hover:underline">
          Load file<input type="file" className="sr-only" onChange={async (e) => { const f = e.target.files?.[0]; if (f) onChange(await f.text()); e.target.value = ""; }} />
        </label>
      </div>
      <Textarea id={id} rows={rows ?? 12} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} />
    </div>
  );
}

export function OutputPane({ label = "Result", value, filename, mime = "text/plain", children }: { label?: string; value: string; filename?: string; mime?: string; children?: ReactNode }) {
  return (
    <div>
      <div className="flex items-center justify-between">
        <span className="mb-1.5 block text-sm font-medium text-zinc-300">{label}</span>
        <div className="flex gap-1">
          <CopyBtn text={value} />
          {filename && <Button variant="ghost" size="sm" disabled={!value} onClick={() => download(value, filename, mime)}><Download className="h-4 w-4" />Download</Button>}
        </div>
      </div>
      {children ?? <Textarea readOnly rows={12} value={value} aria-label={label} />}
    </div>
  );
}

export function Toolbar({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap items-center gap-2">{children}</div>;
}
export function Err({ msg }: { msg: string | null }) {
  return msg ? <p role="alert" className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-sm text-rose-200">{msg}</p> : null;
}
export function Ok({ msg }: { msg: string | null }) {
  return msg ? <p role="status" className="rounded-xl border border-lime-400/40 bg-lime-400/10 px-3 py-2 text-sm text-lime-100">{msg}</p> : null;
}
