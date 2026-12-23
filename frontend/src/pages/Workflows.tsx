import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowDown, ArrowUp, Loader2, Play, Plus, Save, Trash2, Workflow as WorkflowIcon, X } from "lucide-react";
import type { SavedWorkflow, ToolInfo, WorkflowLimits, WorkflowStep } from "@/lib/types";
import { api, csrfHeader, ensureCsrf } from "@/lib/api";
import { setPageSeo } from "@/lib/seo";
import { sizeBucket, track } from "@/lib/analytics";
import { useApp } from "@/lib/app-context";
import { canFollow, firstBreak, needsBatch, STARTERS, stepFields, stepOptions, stepTools, unitsFor } from "@/lib/workflows";
import { Dropzone } from "@/components/Dropzone";
import { JobResult, TERMINAL } from "@/components/JobResult";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Alert, Input, Label, Select } from "@/components/ui/input";
import { OptionField, showIfMatches } from "@/tools/JobTool";
import { uploadForm, useJob } from "@/tools/useJob";

type Step = { id: number; tool: string; options: Record<string, unknown> };
type QuotaInfo = { remaining: number; limit: number; max_upload_mb: number; max_files_per_job: number; workflows: WorkflowLimits };

let nextId = 1;
const toSteps = (steps: WorkflowStep[], bySlug: Map<string, ToolInfo>): Step[] =>
  steps.filter((s) => bySlug.has(s.tool)).map((s) => ({ id: nextId++, tool: s.tool, options: stepOptions(bySlug.get(s.tool)!, s.options) }));

export default function Workflows() {
  const { catalogue, me, meReady, site } = useApp();
  useEffect(() => setPageSeo("/workflows"), []);
  const tools = useMemo(() => stepTools(catalogue), [catalogue]);
  const bySlug = useMemo(() => new Map(tools.map((t) => [t.slug, t])), [tools]);
  const categories = useMemo(() => catalogue.categories.filter((c) => tools.some((t) => t.category === c.slug)), [catalogue, tools]);

  const [quota, setQuota] = useState<QuotaInfo | null>(null);
  const loadQuota = useCallback(() => { api<QuotaInfo>("/api/v1/quota").then(setQuota).catch(() => undefined); }, []);
  useEffect(loadQuota, [loadQuota, me]);
  const lim = quota?.workflows ?? { enabled: true, max_steps: 3, batch_files: 1, saved: 0 };

  const [steps, setSteps] = useState<Step[]>([]);
  const [name, setName] = useState("");
  const [savedId, setSavedId] = useState<string | null>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [progress, setProgress] = useState<number | null>(null);
  const { job, token, started, clear, cancel, deleteNow } = useJob("kc_job_workflow", "workflow", setError);
  const builder = useRef<HTMLDivElement>(null);

  const [mine, setMine] = useState<SavedWorkflow[] | null>(null);
  const loadMine = useCallback(() => {
    if (!me?.verified) { setMine(null); return; }
    api<{ workflows: SavedWorkflow[] }>("/api/v1/me/workflows").then((r) => setMine(r.workflows)).catch(() => setMine(null));
  }, [me]);
  useEffect(loadMine, [loadMine]);

  const chain = steps.map((s) => bySlug.get(s.tool));
  const broken = firstBreak(chain);
  const first = chain[0];
  const maxFiles = !first ? 1 : first.workflow?.each ? lim.batch_files : Math.min(first.max_files, quota?.max_files_per_job ?? first.max_files);
  const units = unitsFor(first, files.length);
  const busy = progress !== null || (!!job && !TERMINAL.has(job.state));

  const load = (wfName: string, wfSteps: WorkflowStep[], id: string | null = null) => {
    setSteps(toSteps(wfSteps, bySlug).slice(0, Math.max(lim.max_steps, 1)));
    setName(wfName); setSavedId(id); setError(null); setNotice(null); setFiles([]);
    if (wfSteps.length > lim.max_steps) setNotice(`Your plan allows ${lim.max_steps} steps, so only the first ${lim.max_steps} were loaded.`);
    builder.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const setStep = (i: number, s: Partial<Step>) => setSteps((all) => all.map((x, k) => (k === i ? { ...x, ...s } : x)));
  const changeTool = (i: number, slug: string) => { const t = bySlug.get(slug); if (t) setStep(i, { tool: slug, options: stepOptions(t) }); };
  const move = (i: number, d: number) => setSteps((all) => { const a = [...all]; [a[i], a[i + d]] = [a[i + d], a[i]]; return a; });
  const addStep = (slug: string) => { const t = bySlug.get(slug); if (t) setSteps((all) => [...all, { id: nextId++, tool: slug, options: stepOptions(t) }]); };

  /** Options as sent: only those that apply (show_if), passwords left out when saving. */
  const payload = (forSaving: boolean): WorkflowStep[] => steps.map((s) => {
    const t = bySlug.get(s.tool)!;
    const opts = Object.fromEntries(t.options.filter((o) => showIfMatches(o, s.options) && !(forSaving && o.type === "password"))
      .map((o) => [o.name, s.options[o.name]]));
    return { tool: s.tool, options: opts };
  });

  const check = (forSaving: boolean): string | null => {
    if (!steps.length) return "Add at least one step.";
    if (broken >= 0) return `Step ${broken + 1} can't use what the step before it produces. Change or remove it.`;
    for (const [i, s] of steps.entries()) {
      const t = bySlug.get(s.tool)!;
      for (const o of stepFields(t)) {
        if (!showIfMatches(o, s.options) || (forSaving && o.type === "password")) continue;
        const v = s.options[o.name];
        if (o.required && (v === "" || v === undefined || v === null)) return `Step ${i + 1} (${t.name}): ${o.label} is required.`;
        if (o.type === "int" && v !== "" && v !== undefined && ((o.min != null && Number(v) < o.min) || (o.max != null && Number(v) > o.max)))
          return `Step ${i + 1} (${t.name}): ${o.label} must be between ${o.min} and ${o.max}.`;
      }
    }
    return null;
  };

  const runIt = async () => {
    setError(null);
    const problem = check(false) ?? (files.length ? null : "Add the files to process.");
    if (problem) { setError(problem); return; }
    await ensureCsrf();
    const fd = new FormData();
    fd.append("steps", JSON.stringify(payload(false)));
    fd.append("name", name);
    if (savedId) fd.append("workflow_id", savedId);
    files.forEach((f) => fd.append("files", f, f.name));
    track("file_uploaded", { tool: "workflow", files: files.length, size_bucket: sizeBucket(files.reduce((n, f) => n + f.size, 0)) });
    setProgress(0);
    try {
      const r = await uploadForm("/api/v1/workflows/run", fd, csrfHeader(), setProgress);
      started(r.job, r.retrieval_token);
      setFiles([]);
      // passwords are not kept in the page once sent
      setSteps((all) => all.map((s) => ({ ...s, options: Object.fromEntries(Object.entries(s.options).map(([k, v]) =>
        [k, bySlug.get(s.tool)?.options.find((o) => o.name === k)?.type === "password" ? "" : v])) })));
    } catch (e) { setError((e as Error).message); }
    finally { setProgress(null); loadQuota(); }
  };

  const save = async () => {
    setError(null); setNotice(null);
    const problem = check(true) ?? (name.trim() ? null : "Give the workflow a name to save it.");
    if (problem) { setError(problem); return; }
    try {
      const body = { name: name.trim(), steps: payload(true) };
      const w = savedId
        ? await api<SavedWorkflow>(`/api/v1/me/workflows/${savedId}`, { method: "PUT", json: body })
        : await api<SavedWorkflow>("/api/v1/me/workflows", { method: "POST", json: body });
      setSavedId(w.id); setName(w.name);
      setNotice(steps.some((s) => bySlug.get(s.tool)?.options.some((o) => o.type === "password"))
        ? "Saved. Passwords are never stored: you'll be asked for them each time you run it." : "Saved.");
      loadMine();
    } catch (e) { setError((e as Error).message); }
  };
  const remove = async (w: SavedWorkflow) => {
    if (!window.confirm(`Delete the workflow "${w.name}"?`)) return;
    try { await api(`/api/v1/me/workflows/${w.id}`, { method: "DELETE" }); if (savedId === w.id) setSavedId(null); loadMine(); }
    catch (e) { setError((e as Error).message); }
  };

  if (quota && !lim.enabled) {
    return <div className="mx-auto max-w-3xl px-4 py-16"><h1 className="font-display text-4xl font-bold">Workflows</h1>
      <Alert kind="info">Workflows are turned off at the moment. The single tools still work: <Link to="/tools" className="underline">see all tools</Link>.</Alert></div>;
  }

  const starters = STARTERS.filter((s) => s.steps.every((st) => bySlug.has(st.tool)));
  const member = !!me?.verified;
  const canSave = member && lim.saved > 0;
  const last = chain[chain.length - 1];

  return (
    <div className="mx-auto max-w-5xl space-y-8 px-4 py-12">
      <div>
        <h1 className="flex items-center gap-3 font-display text-4xl font-bold"><WorkflowIcon className="h-9 w-9 text-neon-cyan" />Workflows</h1>
        <p className="mt-3 max-w-3xl text-zinc-300">Chain several tools into one run: for example watermark, number the pages and add a password, then download
          the finished file once. Your files stay on KnowledgeCrate's server between steps and are deleted automatically, like with every tool.</p>
        {member && <p className="mt-2 text-sm text-zinc-400">
          Your plan: up to {lim.max_steps} steps{lim.batch_files > 1 ? `, ${lim.batch_files} files per run` : ", one file per run (several when the first step combines them, like merge)"}.
          {" "}A run counts one job per file when its first step handles files one at a time, otherwise one job.
          {quota && <> You have {quota.remaining} of {quota.limit} jobs left today.</>}
        </p>}
      </div>

      {!member ? (
        <>
          <section className="space-y-3">
            <h2 className="font-display text-xl font-semibold">What you can build</h2>
            <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {starters.map((s) => (
                <li key={s.id} className="rounded-2xl border border-white/10 bg-white/[0.03] p-4">
                  <p className="font-semibold">{s.name}</p>
                  <p className="mt-1 text-sm text-zinc-400">{s.description}</p>
                  <p className="mt-2 text-xs text-mute">{s.steps.map((st) => bySlug.get(st.tool)?.name).join(" → ")}</p>
                </li>
              ))}
            </ul>
          </section>
          {meReady && (
            <Card><CardContent className="space-y-4 pt-5">
              {me ? (
                <>
                  <h2 className="font-display text-xl font-semibold">Verify your email to use workflows</h2>
                  <p className="text-zinc-300">We sent a code to {me.email} when you signed up. Enter it to finish setting up your account, then come back here.</p>
                  <Link to={`/verify?email=${encodeURIComponent(me.email)}&next=/workflows`}><Button>Enter my code</Button></Link>
                </>
              ) : (
                <>
                  <h2 className="font-display text-xl font-semibold">Create a free account to use workflows</h2>
                  <p className="text-zinc-300">Workflows are for registered users. An account is free and takes a minute: you get the builder, the starting points above and a higher daily limit.
                    The single tools still work without an account.</p>
                  <div className="flex flex-wrap gap-2">
                    <Link to="/register?next=/workflows"><Button>Sign up free</Button></Link>
                    <Link to="/login?next=/workflows"><Button variant="secondary">Log in</Button></Link>
                  </div>
                </>
              )}
            </CardContent></Card>
          )}
        </>
      ) : job && token ? (
        <Card><CardContent className="pt-5">
          <JobResult job={job} token={token} trackAs="workflow" againLabel="Run again" onAgain={() => { clear(); setError(null); loadQuota(); }}
            onCancel={cancel} onDelete={deleteNow} />
        </CardContent></Card>
      ) : (
        <>
          <section className="space-y-3">
            <h2 className="font-display text-xl font-semibold">Start from</h2>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
              {starters.map((s) => (
                <button key={s.id} type="button" onClick={() => load(s.name, s.steps)}
                  className="rounded-2xl border border-white/10 bg-white/[0.03] p-4 text-left transition hover:border-neon-cyan/50 hover:bg-white/[0.06]">
                  <p className="font-semibold">{s.name}</p>
                  <p className="mt-1 text-sm text-zinc-400">{s.description}</p>
                  <p className="mt-2 text-xs text-mute">{s.steps.map((st) => bySlug.get(st.tool)?.name).join(" → ")}</p>
                </button>
              ))}
              <button type="button" onClick={() => load("", [])}
                className="rounded-2xl border border-dashed border-white/15 p-4 text-left hover:border-neon-cyan/50">
                <p className="flex items-center gap-2 font-semibold"><Plus className="h-4 w-4" />Empty workflow</p>
                <p className="mt-1 text-sm text-zinc-400">Pick each step yourself.</p>
              </button>
            </div>
          </section>

          {me?.verified && mine !== null && (
            <section className="space-y-3">
              <h2 className="font-display text-xl font-semibold">My workflows</h2>
              {mine.length === 0 ? (
                <p className="text-sm text-zinc-400">{lim.saved > 0 ? "Build a workflow below and save it to run it again with one click."
                  : <>Saving workflows is part of paid plans.{site?.plans?.pricing_page_enabled && <> <Link to="/pricing" className="text-neon-cyan underline">See plans</Link>.</>}</>}</p>
              ) : (
                <ul className="divide-y divide-white/5 rounded-2xl border border-white/10">
                  {mine.map((w) => (
                    <li key={w.id} className="flex flex-wrap items-center justify-between gap-3 px-4 py-3">
                      <div className="min-w-0">
                        <p className="truncate font-medium">{w.name}</p>
                        <p className="truncate text-xs text-mute">{w.steps.map((s) => bySlug.get(s.tool)?.name ?? s.tool).join(" → ")}
                          {w.last_run_at && ` · last run ${new Date(w.last_run_at).toLocaleDateString()}`}</p>
                      </div>
                      <div className="flex gap-2">
                        <Button size="sm" variant="secondary" onClick={() => load(w.name, w.steps, w.id)}>Open</Button>
                        <Button size="sm" variant="ghost" onClick={() => remove(w)} aria-label={`Delete ${w.name}`}><Trash2 className="h-4 w-4" /></Button>
                      </div>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          <div ref={builder} className="scroll-mt-24">
            <Card>
              <CardHeader><CardTitle>{savedId ? "Edit workflow" : "Build a workflow"}</CardTitle></CardHeader>
              <CardContent className="space-y-5">
                <div className="max-w-md">
                  <Label htmlFor="wf-name">Name</Label>
                  <Input id="wf-name" maxLength={80} placeholder="e.g. Invoices for clients" value={name} onChange={(e) => setName(e.target.value)} />
                </div>

                <ol className="space-y-4">
                  {steps.map((s, i) => {
                    const t = bySlug.get(s.tool)!;
                    const prev = i ? chain[i - 1] : undefined;
                    const fields = stepFields(t).filter((o) => showIfMatches(o, s.options));
                    return (
                      <li key={s.id} className={`rounded-2xl border p-4 ${broken === i ? "border-rose-400/60 bg-rose-500/5" : "border-white/10 bg-white/[0.02]"}`}>
                        <div className="flex flex-wrap items-end gap-3">
                          <span className="mb-2 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-white/10 text-sm font-semibold">{i + 1}</span>
                          <div className="min-w-[14rem] flex-1">
                            <Label htmlFor={`wf-step-${s.id}`}>Step {i + 1}</Label>
                            <Select id={`wf-step-${s.id}`} value={s.tool} onChange={(e) => changeTool(i, e.target.value)}>
                              {categories.map((c) => (
                                <optgroup key={c.slug} label={c.name}>
                                  {tools.filter((x) => x.category === c.slug).map((x) => (
                                    <option key={x.slug} value={x.slug} disabled={x.slug !== s.tool && !canFollow(prev, x)}>{x.name}</option>
                                  ))}
                                </optgroup>
                              ))}
                            </Select>
                          </div>
                          <div className="mb-1 flex gap-1">
                            <Button size="sm" variant="ghost" disabled={i === 0} onClick={() => move(i, -1)} aria-label="Move step up"><ArrowUp className="h-4 w-4" /></Button>
                            <Button size="sm" variant="ghost" disabled={i === steps.length - 1} onClick={() => move(i, 1)} aria-label="Move step down"><ArrowDown className="h-4 w-4" /></Button>
                            <Button size="sm" variant="ghost" onClick={() => setSteps((all) => all.filter((_, k) => k !== i))} aria-label="Remove step"><X className="h-4 w-4" /></Button>
                          </div>
                        </div>
                        {broken === i && <p className="mt-2 text-sm text-rose-200">{t.name} can't use what step {i} produces. Pick another tool or move this step.</p>}
                        {fields.length > 0 && (
                          <div className="mt-4 grid gap-4 sm:grid-cols-2">
                            {fields.map((o) => <OptionField key={o.name} o={o} value={s.options[o.name]}
                              onChange={(v) => setStep(i, { options: { ...s.options, [o.name]: v } })} />)}
                          </div>
                        )}
                        {t.options.some((o) => o.type === "password") && <p className="mt-2 text-xs text-mute">Passwords are used for this run only and never saved.</p>}
                      </li>
                    );
                  })}
                </ol>

                {steps.length < lim.max_steps ? (
                  <div className="max-w-md">
                    <Label htmlFor="wf-add">{steps.length ? "Add a step" : "First step"}</Label>
                    <Select id="wf-add" value="" onChange={(e) => e.target.value && addStep(e.target.value)}>
                      <option value="">{steps.length ? "Choose what happens next…" : "Choose the first tool…"}</option>
                      {categories.map((c) => {
                        const ok = tools.filter((x) => x.category === c.slug && canFollow(last, x));
                        return ok.length ? <optgroup key={c.slug} label={c.name}>{ok.map((x) => <option key={x.slug} value={x.slug}>{x.name}</option>)}</optgroup> : null;
                      })}
                    </Select>
                    {last && !tools.some((x) => canFollow(last, x)) && <p className="mt-1 text-xs text-mute">No tool can take what {last.name} produces.</p>}
                  </div>
                ) : (
                  <p className="text-sm text-zinc-400">That's the most steps your plan allows ({lim.max_steps}).</p>
                )}

                {first && (
                  <div className="space-y-2">
                    <Label>Files</Label>
                    <Dropzone files={files} setFiles={setFiles} accept={first.workflow?.extensions ?? first.extensions} maxFiles={maxFiles}
                      maxMb={quota?.max_upload_mb ?? site?.limits.max_upload_mb ?? 50} disabled={busy} />
                    {needsBatch(chain) && lim.batch_files === 1 && (
                      <Alert kind="info">This workflow combines several files after converting them one by one, which needs several files in one run: that's part of paid plans.</Alert>
                    )}
                    {files.length > 0 && <p className="text-sm text-zinc-400">This run counts as {units} job{units !== 1 ? "s" : ""}.</p>}
                  </div>
                )}

                {error && <Alert>{error}</Alert>}
                {notice && <Alert kind="info">{notice}</Alert>}
                {progress !== null && (
                  <div aria-live="polite">
                    <div className="mb-1 flex justify-between text-sm text-zinc-400"><span>Uploading</span><span>{progress}%</span></div>
                    <div className="h-2 overflow-hidden rounded-full bg-white/10"><div className="h-full rounded-full bg-kc-gradient transition-all" style={{ width: `${progress}%` }} /></div>
                  </div>
                )}
                <div className="flex flex-wrap gap-2">
                  <Button size="lg" onClick={runIt} disabled={busy || !steps.length || !files.length || broken >= 0}>
                    {busy ? <Loader2 className="h-5 w-5 animate-spin" /> : <Play className="h-5 w-5" />}Run workflow
                  </Button>
                  {canSave && <Button size="lg" variant="secondary" onClick={save} disabled={busy || !steps.length}><Save className="h-5 w-5" />{savedId ? "Save changes" : "Save"}</Button>}
                </div>
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
