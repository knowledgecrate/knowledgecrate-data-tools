import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Loader2 } from "lucide-react";
import type { Job, Option, ToolInfo } from "@/lib/types";
import { api, csrfHeader, ensureCsrf } from "@/lib/api";
import { uploadForm, useJob } from "@/tools/useJob";
import { sizeBucket, track } from "@/lib/analytics";
import { useApp } from "@/lib/app-context";
import { Dropzone } from "@/components/Dropzone";
import { PageEditor, type PageMode } from "@/components/PageEditor";
import { ImageEditor, type ImageMode } from "@/components/ImageEditor";
import { RedactEditor } from "@/components/RedactEditor";
import { JobResult, TERMINAL } from "@/components/JobResult";
import { Button } from "@/components/ui/button";
import { Alert, Input, Label, Select, Switch } from "@/components/ui/input";
import { EXAM_TOOL, changeKind, wideWarning } from "@/lib/examPhoto";

const KEY = (slug: string) => `kc_job_${slug}`;

// Visual editors per tool. `hides` are form fields the previews replace (shown again if a PDF can't be previewed).
const PAGE_EDITORS: Record<string, { mode: PageMode; hides?: string[] }> = {
  "extract-pages": { mode: "keep" },
  "delete-pages": { mode: "delete" },
  "rearrange-pages": { mode: "reorder" },
  "rotate-pdf": { mode: "rotate", hides: ["angle", "pages"] },
  "split-pdf": { mode: "view" },
  "insert-pages": { mode: "view" },
};
// Tools with their own PDF editor instead of the page grid.
const OWN_EDITOR = new Set(["redact-pdf"]);
// Every other single-PDF tool shows its pages to look at (not unlock: an encrypted PDF can't be previewed).
const VIEW_ONLY: { mode: PageMode } = { mode: "view" };
export const pageEditorFor = (t: Pick<ToolInfo, "slug" | "max_files" | "extensions">) =>
  PAGE_EDITORS[t.slug] ?? (t.max_files === 1 && t.extensions.includes(".pdf") && t.slug !== "unlock-pdf" && !OWN_EDITOR.has(t.slug) ? VIEW_ONLY : undefined);
const IMAGE_EDITORS: Record<string, ImageMode> = { "crop-image": "crop", "rotate-image": "rotate", "resize-image": "resize" };
const EDITOR_FIELDS = ["pages", "order", "rotations", "left", "top", "width", "height", "areas"];

/** show_if value "x": shown when the other option is x; "!x": when it is anything else. */
export function showIfMatches(o: Pick<Option, "show_if">, opts: Record<string, unknown>) {
  if (!o.show_if) return true;
  const { option, value } = o.show_if;
  const v = String(opts[option]);
  return value.startsWith("!") ? v !== value.slice(1) : v === value;
}

function initialOptions(opts: Option[]) {
  return Object.fromEntries(opts.map((o) => [o.name, o.default ?? (o.type === "bool" ? false : "")]));
}

export function JobTool({ tool }: { tool: ToolInfo }) {
  const { site, me } = useApp();
  // the user's own limits (a paid plan raises them); site-wide value until loaded
  const [quota, setQuota] = useState<{ max_upload_mb: number; max_files_per_job: number } | null>(null);
  useEffect(() => { api<{ max_upload_mb: number; max_files_per_job: number }>("/api/v1/quota").then(setQuota).catch(() => undefined); }, [me]);
  const maxMb = quota?.max_upload_mb ?? site?.limits.max_upload_mb ?? 50;
  const maxFiles = Math.min(tool.max_files, quota?.max_files_per_job ?? tool.max_files);
  const [files, setFiles] = useState<File[]>([]);
  const [opts, setOpts] = useState<Record<string, unknown>>(() => initialOptions(tool.options));
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { job, token, started, clear, cancel, deleteNow } = useJob(KEY(tool.slug), tool.slug, setError);
  const pageEditor = pageEditorFor(tool);
  const exam = tool.slug === EXAM_TOOL;
  const imageMode: ImageMode | undefined = IMAGE_EDITORS[tool.slug] ?? (exam && opts.kind === "photo" ? "photo" : undefined);
  const typed = useRef(new Set<string>()); // fields the user changed, kept when "kind" changes
  const setOption = (name: string, v: unknown) => {
    if (exam && name === "kind") { setOpts(changeKind(opts, String(v), typed.current)); return; }
    typed.current.add(name);
    setOpts({ ...opts, [name]: v });
  };
  const redact = tool.slug === "redact-pdf";
  const [previewOk, setPreviewOk] = useState<boolean | null>(null);
  const first = files[0];
  const urlMode = tool.input === "url";
  const [url, setUrl] = useState("");

  // A different first file means different pages: clear what the previous previews selected.
  useEffect(() => {
    setPreviewOk(null);
    if (!pageEditor && imageMode !== "crop" && !redact) return;
    const init = initialOptions(tool.options);
    setOpts((o) => ({ ...o, ...Object.fromEntries(EDITOR_FIELDS.filter((k) => k in init).map((k) => [k, init[k]])) }));
  }, [first, pageEditor, imageMode, redact, tool.options]);
  // exam photo: a new picture gets a new crop box (the photo editor places it once the picture loads)
  useEffect(() => {
    if (exam) setOpts((o) => ({ ...o, crop_left: 0, crop_top: 0, crop_width: 0, crop_height: 0 }));
  }, [first, exam]);
  const warning = exam ? wideWarning(opts) : null;

  const hidden = new Set([
    ...tool.options.filter((o) => o.hidden).map((o) => o.name),
    ...(previewOk && pageEditor?.hides ? pageEditor.hides : []),
  ]);
  const applies = (o: Option) => showIfMatches(o, opts);
  const visibleOptions = tool.options.filter((o) => !hidden.has(o.name) && applies(o));

  const submit = async () => {
    setError(null);
    for (const o of tool.options) {
      if (!applies(o)) continue;
      const v = opts[o.name];
      if (o.required && (v === "" || v === undefined)) { setError(`${o.label} is required.`); return; }
      if (o.type === "int" && v !== "" && v !== undefined && ((o.min != null && Number(v) < o.min) || (o.max != null && Number(v) > o.max))) {
        setError(`${o.label} must be between ${o.min} and ${o.max}.`); return;
      }
    }
    if (pageEditor?.mode === "rotate" && previewOk && !opts.rotations) { setError("Rotate at least one page using the arrows on the previews."); return; }
    if (urlMode) { await submitUrl(); return; }
    if (files.length < tool.min_files) { setError(`Add at least ${tool.min_files} file${tool.min_files > 1 ? "s" : ""}.`); return; }
    await ensureCsrf();
    const fd = new FormData();
    fd.append("tool", tool.slug);
    fd.append("options", JSON.stringify(opts));
    files.forEach((f) => fd.append("files", f, f.name));
    track("file_uploaded", { tool: tool.slug, files: files.length, size_bucket: sizeBucket(files.reduce((s, f) => s + f.size, 0)) });
    setProgress(0);
    try {
      const r = await uploadForm("/api/v1/jobs", fd, csrfHeader(), setProgress);
      started(r.job, r.retrieval_token);
      setFiles([]);
    } catch (e) { setError((e as Error).message); }
    finally { setProgress(null); }
  };

  // the page is fetched by the server (it can take up to ~30 s); the address is never sent to analytics
  const submitUrl = async () => {
    const u = url.trim();
    if (!/^https?:\/\/\S+\.\S+/i.test(u)) { setError("Enter a full web address starting with https:// or http://."); return; }
    setProgress(0);
    try {
      const r = await api<{ job: Job; retrieval_token: string }>("/api/v1/jobs/url", { method: "POST", json: { tool: tool.slug, url: u, options: opts } });
      started(r.job, r.retrieval_token);
      setUrl("");
    } catch (e) { setError((e as Error).message); }
    finally { setProgress(null); }
  };

  const reset = () => {
    clear();
    setError(null);
    typed.current.clear();
    setOpts(initialOptions(tool.options));
  };

  const busy = progress !== null || (job && !TERMINAL.has(job.state));

  if (job && token) {
    return <JobResult job={job} token={token} trackAs={tool.slug} showSizeChange={tool.slug.includes("compress")} previewFirst={exam}
      onAgain={reset} onCancel={cancel} onDelete={deleteNow} />;
  }

  return (
    <div className="space-y-6">
      {urlMode ? (
        <div className="space-y-2">
          <Label htmlFor="page-url">Web page address</Label>
          <Input id="page-url" type="url" inputMode="url" autoComplete="off" placeholder="https://example.com/article" maxLength={2000}
            value={url} onChange={(e) => setUrl(e.target.value)} disabled={!!busy || !me?.verified}
            onKeyDown={(e) => { if (e.key === "Enter" && !busy) submit(); }} />
          {!me ? (
            <Alert kind="info">Web page to PDF is for signed-in users with a verified email. <Link to="/login" className="underline">Sign in</Link> or <Link to="/register" className="underline">create a free account</Link>.</Alert>
          ) : !me.verified ? (
            <Alert kind="info">Please verify your email address to use this tool.</Alert>
          ) : (
            <p className="text-xs text-mute">Only public pages work: pages behind a login, on a private network or built entirely with JavaScript can't be captured. Scripts are not run.</p>
          )}
        </div>
      ) : (
        <Dropzone files={files} setFiles={setFiles} accept={tool.extensions} maxFiles={maxFiles} maxMb={maxMb} disabled={!!busy} />
      )}
      {first && pageEditor && first.name.toLowerCase().endsWith(".pdf") && (
        <PageEditor file={first} mode={pageEditor.mode} opts={opts} setOpts={setOpts} disabled={!!busy} onReady={setPreviewOk} />
      )}
      {first && redact && first.name.toLowerCase().endsWith(".pdf") && (
        <RedactEditor file={first} opts={opts} setOpts={setOpts} disabled={!!busy} onReady={setPreviewOk} />
      )}
      {first && imageMode && <ImageEditor files={files} mode={imageMode} opts={opts} setOpts={setOpts} disabled={!!busy} />}
      {visibleOptions.length > 0 && (
        <fieldset className="grid gap-4 rounded-2xl border border-white/10 bg-white/[0.02] p-5 sm:grid-cols-2" disabled={!!busy}>
          <legend className="px-2 text-sm font-semibold text-zinc-300">Options</legend>
          {visibleOptions.map((o) => <OptionField key={o.name} o={o} value={opts[o.name]} onChange={(v) => setOption(o.name, v)} />)}
        </fieldset>
      )}
      {warning && <Alert kind="warning">{warning}</Alert>}
      {error && <Alert>{error}</Alert>}
      {progress !== null && urlMode && <p className="flex items-center gap-2 text-sm text-zinc-400" aria-live="polite"><Loader2 className="h-4 w-4 animate-spin" />Fetching the page…</p>}
      {progress !== null && !urlMode && (
        <div aria-live="polite">
          <div className="mb-1 flex justify-between text-sm text-zinc-400"><span>Uploading</span><span>{progress}%</span></div>
          <div className="h-2 overflow-hidden rounded-full bg-white/10"><div className="h-full rounded-full bg-kc-gradient transition-all" style={{ width: `${progress}%` }} /></div>
        </div>
      )}
      <Button size="lg" className="w-full sm:w-auto" onClick={submit} disabled={!!busy || (urlMode ? !url.trim() || !me?.verified : files.length === 0)}>
        {busy ? <Loader2 className="h-5 w-5 animate-spin" /> : null}{tool.name}
      </Button>
    </div>
  );
}

export function OptionField({ o, value, onChange }: { o: Option; value: unknown; onChange: (v: unknown) => void }) {
  const id = `opt-${o.name}`;
  if (o.type === "bool") return <div className="sm:col-span-2"><Switch id={id} label={o.label} checked={!!value} onChange={onChange} /></div>;
  return (
    <div>
      <Label htmlFor={id}>{o.label}{o.required && <span className="text-rose-300"> *</span>}</Label>
      {o.type === "select" ? (
        <Select id={id} value={String(value)} onChange={(e) => onChange(e.target.value)}>
          {o.choices?.map((c) => <option key={c.value} value={c.value}>{c.label}</option>)}
        </Select>
      ) : (
        <Input id={id} type={o.type === "int" ? "number" : o.type === "password" ? "password" : "text"} autoComplete={o.type === "password" ? "new-password" : "off"}
          min={o.min} max={o.type === "int" ? o.max : undefined} maxLength={o.type !== "int" ? o.max ?? 500 : undefined} value={String(value ?? "")}
          onChange={(e) => onChange(o.type === "int" ? (e.target.value === "" ? "" : Number(e.target.value)) : e.target.value)} />
      )}
      {o.help && <p className="mt-1 text-xs text-mute">{o.help}</p>}
    </div>
  );
}
