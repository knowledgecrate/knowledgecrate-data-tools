import { CheckCircle2, Download, Loader2, RotateCcw, Trash2, XCircle } from "lucide-react";
import type { Job } from "@/lib/types";
import { bytes } from "@/lib/format";
import { track } from "@/lib/analytics";
import { ResultPreview, sizeChange } from "@/components/ResultPreview";
import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/input";

export const TERMINAL = new Set(["COMPLETED", "FAILED", "CANCELLED", "EXPIRED"]);
const STATE_LABEL: Record<string, string> = {
  CREATED: "Preparing…", UPLOADING: "Uploading…", VALIDATING: "Checking your file…", QUEUED: "In the queue…",
  PROCESSING: "Processing…", COMPLETED: "Done!", FAILED: "Failed", CANCELLED: "Cancelled", EXPIRED: "Expired",
};

type Props = {
  job: Job;
  token: string;
  /** analytics label: the tool slug, or "workflow" (never file names) */
  trackAs: string;
  showSizeChange?: boolean;
  /** show the result picture large, above the download link (when the picture itself is what's checked) */
  previewFirst?: boolean;
  againLabel?: string;
  onAgain: () => void;
  onCancel: () => void;
  onDelete: () => void;
};

/** A job's status, then its downloads and previews: shared by single tools and workflows. */
export function JobResult({ job, token, trackAs, showSizeChange, previewFirst, againLabel = "Process another", onAgain, onCancel, onDelete }: Props) {
  const done = TERMINAL.has(job.state);
  return (
    <div className="space-y-5" aria-live="polite">
      <div className="flex items-center gap-3">
        {job.state === "COMPLETED" ? <CheckCircle2 className="h-7 w-7 text-lime-300" /> : done ? <XCircle className="h-7 w-7 text-rose-300" /> : <Loader2 className="h-7 w-7 animate-spin text-neon-cyan" />}
        <div>
          <p className="font-display text-xl font-semibold">{STATE_LABEL[job.state] ?? job.state}</p>
          {!done && job.progress && <p className="text-sm text-zinc-200">{job.progress}</p>}
          {!done && <p className="text-sm text-zinc-400">You can refresh this page; your job keeps running.</p>}
        </div>
      </div>
      {!done && <div className="h-2 overflow-hidden rounded-full bg-white/10"><div className="h-full w-1/3 animate-shimmer rounded-full bg-kc-gradient bg-[length:200%_100%]" /></div>}
      {job.error && <Alert>{job.error}</Alert>}
      {job.state === "COMPLETED" && job.note && <Alert kind="info">{job.note}</Alert>}
      {job.state === "COMPLETED" && (
        <div className="space-y-2">
          {previewFirst && <ResultPreview job={job} token={token} large />}
          {job.outputs.map((o) => (
            <a key={o.id} href={`/api/v1/jobs/${job.id}/files/${o.id}?t=${encodeURIComponent(token)}`} rel="noreferrer"
              onClick={() => track("file_downloaded", { tool: trackAs })}
              className="flex items-center justify-between gap-3 rounded-2xl border border-lime-300/30 bg-lime-300/10 px-4 py-3 font-medium text-lime-100 hover:bg-lime-300/20">
              <span className="flex items-center gap-2 truncate"><Download className="h-5 w-5 shrink-0" />{o.name}</span>
              <span className="text-xs text-lime-200/70">{bytes(o.size)}</span>
            </a>
          ))}
          {showSizeChange && job.input_bytes ? (
            <p className="text-sm text-zinc-300">{sizeChange(job.input_bytes, job.outputs.reduce((n, o) => n + o.size, 0))}</p>
          ) : null}
          {!previewFirst && <ResultPreview job={job} token={token} />}
          <p className="text-xs text-mute">Available until {new Date(job.expires_at).toLocaleTimeString()}, then deleted automatically.</p>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {!done && <Button variant="secondary" onClick={onCancel}>Cancel</Button>}
        {done && <Button variant="secondary" onClick={onAgain}><RotateCcw className="h-4 w-4" />{againLabel}</Button>}
        {done && job.state !== "EXPIRED" && <Button variant="ghost" onClick={onDelete}><Trash2 className="h-4 w-4" />Delete my files now</Button>}
      </div>
    </div>
  );
}
