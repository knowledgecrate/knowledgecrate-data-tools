import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { GitBranch, Loader2, Play, Plus, Save, Trash2, Workflow as WorkflowIcon, X } from "lucide-react";
import type { SavedWorkflow, ToolInfo, WorkflowBranch, WorkflowCheck, WorkflowLimits, WorkflowStep } from "@/lib/types";
import { api, csrfHeader, ensureCsrf } from "@/lib/api";
import { setPageSeo } from "@/lib/seo";
import { sizeBucket, track } from "@/lib/analytics";
import { useApp } from "@/lib/app-context";
import { CHECK_LABELS, checkAccept, checkCanFollow, checkWords, defaultCheck, needsBatch, STARTERS, stepFields, stepTools, unitsFor } from "@/lib/workflows";
import { brokenAt, newStep, StepList, type Step } from "@/components/WorkflowSteps";
import { Dropzone } from "@/components/Dropzone";
import { JobResult, TERMINAL } from "@/components/JobResult";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Alert, Input, Label, Select } from "@/components/ui/input";
import { showIfMatches } from "@/tools/JobTool";
import { uploadForm, useJob } from "@/tools/useJob";

type QuotaInfo = { remaining: number; limit: number; max_upload_mb: number; max_files_per_job: number; workflows: WorkflowLimits };

type Arm = { steps: Step[]; email: boolean; keep: boolean };
const emptyArm = (): Arm => ({ steps: [], email: false, keep: true });
const toSteps = (steps: WorkflowStep[], bySlug: Map<string, ToolInfo>): Step[] =>
  steps.filter((s) => bySlug.has(s.tool)).map((s) => newStep(bySlug.get(s.tool)!, s.options));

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
  const [check, setCheck] = useState<WorkflowCheck | null>(null);
  const [yes, setYes] = useState<Arm>(emptyArm);
  const [no, setNo] = useState<Arm>(emptyArm);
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
  const broken = brokenAt(steps, bySlug, {});
  const first = chain[0];
  const lastMain = chain[chain.length - 1];
  const start = { prev: lastMain, check: check?.type };
  const yesBroken = check ? brokenAt(yes.steps, bySlug, start) : -1;
  const noBroken = check ? brokenAt(no.steps, bySlug, start) : -1;
  const totalSteps = steps.length + (check ? yes.steps.length + no.steps.length : 0);
  const room = totalSteps < lim.max_steps;
  const hasWork = !!steps.length || (!!check && (yes.steps.length + no.steps.length > 0 || yes.email || no.email || !yes.keep || !no.keep));
  const firstYes = bySlug.get(yes.steps[0]?.tool ?? ""), firstNo = bySlug.get(no.steps[0]?.tool ?? "");
  const accept = first ? first.workflow?.extensions ?? first.extensions : check ? checkAccept(check.type, [firstYes, firstNo]) : [];
  const maxFiles = !first ? (check ? lim.batch_files : 1) : first.workflow?.each ? lim.batch_files : Math.min(first.max_files, quota?.max_files_per_job ?? first.max_files);
  const units = first ? unitsFor(first, files.length) : files.length;
  const busy = progress !== null || (!!job && !TERMINAL.has(job.state));

  const load = (wfName: string, wfSteps: WorkflowStep[], id: string | null = null, branch: WorkflowBranch | null = null) => {
    setSteps(toSteps(wfSteps, bySlug).slice(0, Math.max(lim.max_steps, 1)));
    const arm = (a?: WorkflowBranch["yes"]): Arm => ({ steps: toSteps(a?.steps ?? [], bySlug), email: !!a?.email, keep: a?.keep !== false });
    setCheck(branch?.check ?? null); setYes(arm(branch?.yes)); setNo(arm(branch?.no));
    setName(wfName); setSavedId(id); setError(null); setNotice(null); setFiles([]);
    if (wfSteps.length > lim.max_steps) setNotice(`Your plan allows ${lim.max_steps} steps, so only the first ${lim.max_steps} were loaded.`);
    builder.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  const armSetter = (set: typeof setYes) => (fn: (all: Step[]) => Step[]) => set((a) => ({ ...a, steps: fn(a.steps) }));

  /** Options as sent: only those that apply (show_if), passwords left out when saving. */
  const listPayload = (list: Step[], forSaving: boolean): WorkflowStep[] => list.map((s) => {
    const t = bySlug.get(s.tool)!;
    const opts = Object.fromEntries(t.options.filter((o) => showIfMatches(o, s.options) && !(forSaving && o.type === "password"))
      .map((o) => [o.name, s.options[o.name]]));
    return { tool: s.tool, options: opts };
  });
  const payload = (forSaving: boolean) => listPayload(steps, forSaving);
  const branchPayload = (forSaving: boolean): WorkflowBranch | null => check && {
    check: check.type === "words" ? { ...check, words: checkWords(check.words).join(", ") } : check,
    yes: { steps: listPayload(yes.steps, forSaving), email: yes.email, keep: yes.keep },
    no: { steps: listPayload(no.steps, forSaving), email: no.email, keep: no.keep },
  };
  /** Every tool step in run order, with its number: main steps, then "If yes", then "If no". */
  const allSteps = (): [number, Step][] => [...steps, ...(check ? [...yes.steps, ...no.steps] : [])].map((s, i) => [i + 1, s]);

  const problems = (forSaving: boolean): string | null => {
    if (!hasWork) return check ? "Add a step before the check or in a branch, or have a branch email you or leave files out." : "Add at least one step.";
    if (broken >= 0) return `Step ${broken + 1} can't use what the step before it produces. Change or remove it.`;
    if (check) {
      if (!checkCanFollow(lastMain, check.type)) return `The check can't look at what ${lastMain?.name} produces.`;
      if (check.type === "words" && !checkWords(check.words).length) return "Check: enter at least one word or phrase to look for.";
      if (check.type === "size" && !(check.mb >= 0.01 && check.mb <= 1000)) return "Check: the size must be between 0.01 and 1000 MB.";
      if (check.type === "pages" && !(check.pages >= 1 && check.pages <= 10000)) return "Check: the number of pages must be between 1 and 10000.";
      if (yesBroken >= 0 || noBroken >= 0) return "A step in a branch can't use what reaches it. Change or remove it.";
    }
    for (const [n, s] of allSteps()) {
      const i = n - 1;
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
    const problem = problems(false) ?? (files.length ? null : "Add the files to process.");
    if (problem) { setError(problem); return; }
    await ensureCsrf();
    const fd = new FormData();
    fd.append("steps", JSON.stringify(payload(false)));
    const branch = branchPayload(false);
    if (branch) fd.append("branch", JSON.stringify(branch));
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
      const scrub = (all: Step[]) => all.map((s) => ({ ...s, options: Object.fromEntries(Object.entries(s.options).map(([k, v]) =>
        [k, bySlug.get(s.tool)?.options.find((o) => o.name === k)?.type === "password" ? "" : v])) }));
      setSteps(scrub); setYes((a) => ({ ...a, steps: scrub(a.steps) })); setNo((a) => ({ ...a, steps: scrub(a.steps) }));
    } catch (e) { setError((e as Error).message); }
    finally { setProgress(null); loadQuota(); }
  };

  const save = async () => {
    setError(null); setNotice(null);
    const problem = problems(true) ?? (name.trim() ? null : "Give the workflow a name to save it.");
    if (problem) { setError(problem); return; }
    try {
      const body = { name: name.trim(), steps: payload(true), branch: branchPayload(true) };
      const w = savedId
        ? await api<SavedWorkflow>(`/api/v1/me/workflows/${savedId}`, { method: "PUT", json: body })
        : await api<SavedWorkflow>("/api/v1/me/workflows", { method: "POST", json: body });
      setSavedId(w.id); setName(w.name);
      setNotice(allSteps().some(([, s]) => bySlug.get(s.tool)?.options.some((o) => o.type === "password"))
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
                          {w.branch && `${w.steps.length ? " → " : ""}check (${CHECK_LABELS[w.branch.check.type].toLowerCase()})`}
                          {w.last_run_at && ` · last run ${new Date(w.last_run_at).toLocaleDateString()}`}</p>
                      </div>
                      <div className="flex gap-2">
                        <Button size="sm" variant="secondary" onClick={() => load(w.name, w.steps, w.id, w.branch ?? null)}>Open</Button>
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

                <StepList steps={steps} setSteps={setSteps} tools={tools} categories={categories} bySlug={bySlug} start={{}}
                  firstNo={1} canAdd={room} maxSteps={lim.max_steps} idPrefix="wf" />

                {check ? (
                  <section aria-labelledby="wf-check-title" className="space-y-4 rounded-2xl border border-neon-cyan/30 bg-neon-cyan/[0.03] p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 id="wf-check-title" className="flex items-center gap-2 font-semibold"><GitBranch className="h-4 w-4 text-neon-cyan" aria-hidden="true" />Check each file</h3>
                      <Button size="sm" variant="ghost" onClick={() => { setCheck(null); setYes(emptyArm()); setNo(emptyArm()); }}><X className="h-4 w-4" />Remove the check</Button>
                    </div>
                    <div className="grid gap-4 sm:grid-cols-3">
                      <div>
                        <Label htmlFor="wf-check-type">Check whether the file</Label>
                        <Select id="wf-check-type" value={check.type} onChange={(e) => setCheck(defaultCheck(e.target.value as WorkflowCheck["type"]))}>
                          {(Object.keys(CHECK_LABELS) as WorkflowCheck["type"][]).map((k) => <option key={k} value={k} disabled={!checkCanFollow(lastMain, k)}>{CHECK_LABELS[k]}</option>)}
                        </Select>
                      </div>
                      {check.type === "words" && (<>
                        <div className="sm:col-span-2">
                          <Label htmlFor="wf-check-words">Words or phrases (separate with commas)</Label>
                          <Input id="wf-check-words" maxLength={1200} placeholder="e.g. invoice, payment overdue" value={check.words}
                            onChange={(e) => setCheck({ ...check, words: e.target.value })} />
                        </div>
                        <div>
                          <Label htmlFor="wf-check-match">Matches when it contains</Label>
                          <Select id="wf-check-match" value={check.match} onChange={(e) => setCheck({ ...check, match: e.target.value as "any" | "all" })}>
                            <option value="any">Any of them</option><option value="all">All of them</option>
                          </Select>
                        </div>
                        <p className="text-xs text-mute sm:col-span-2 sm:self-end">Looks in the text of PDFs and text files, ignoring upper and lower case. Scanned PDFs have no text until you add OCR PDF before the check.</p>
                      </>)}
                      {check.type === "size" && (
                        <div>
                          <Label htmlFor="wf-check-mb">Size in MB</Label>
                          <Input id="wf-check-mb" type="number" min={0.01} max={1000} step="0.1" value={check.mb} onChange={(e) => setCheck({ ...check, mb: Number(e.target.value) })} />
                        </div>
                      )}
                      {check.type === "pages" && (
                        <div>
                          <Label htmlFor="wf-check-pages">Number of pages</Label>
                          <Input id="wf-check-pages" type="number" min={1} max={10000} step="1" value={check.pages} onChange={(e) => setCheck({ ...check, pages: Number(e.target.value) })} />
                        </div>
                      )}
                    </div>
                    {!checkCanFollow(lastMain, check.type) && <p className="text-sm text-rose-200">This check can't look at what {lastMain?.name} produces. Choose another check or change the last step.</p>}
                    <div className="grid gap-4 lg:grid-cols-2">
                      {([["yes", "If yes", yes, setYes, steps.length + 1], ["no", "If no", no, setNo, steps.length + yes.steps.length + 1]] as const).map(([key, label, arm, set, firstNo]) => (
                        <div key={key} className="space-y-3 rounded-xl border border-white/10 p-3">
                          <h4 className="font-semibold">{label}</h4>
                          <StepList steps={arm.steps} setSteps={armSetter(set)} tools={tools} categories={categories} bySlug={bySlug} start={start}
                            firstNo={firstNo} canAdd={room} maxSteps={lim.max_steps} idPrefix={`wf-${key}`} />
                          {arm.steps.length === 0 && <p className="text-xs text-mute">No steps: the files are passed on as they are.</p>}
                          <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-0.5 h-5 w-5" checked={arm.email}
                            onChange={(e) => set((a) => ({ ...a, email: e.target.checked }))} />Email me when files go this way</label>
                          <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-0.5 h-5 w-5" checked={!arm.keep} disabled={arm.steps.length > 0}
                            onChange={(e) => set((a) => ({ ...a, keep: !e.target.checked }))} />Leave these files out of the results{arm.steps.length > 0 && " (only without steps)"}</label>
                        </div>
                      ))}
                    </div>
                    <p className="text-xs text-mute">The email goes to your account address and says how many files went each way, never their names or content.</p>
                  </section>
                ) : lim.conditions ? (
                  <Button variant="secondary" onClick={() => setCheck(defaultCheck(lastMain && !checkCanFollow(lastMain, "words") ? "size" : "words"))}>
                    <GitBranch className="h-4 w-4" />Add a check with two branches
                  </Button>
                ) : (
                  <p className="text-sm text-zinc-400"><GitBranch className="mr-1 inline h-4 w-4" aria-hidden="true" />Checks that send each file one of two ways (for example: contains "invoice", larger than 5 MB) are part of paid plans.
                    {site?.plans?.pricing_page_enabled && <> <Link to="/pricing" className="text-neon-cyan underline">See plans</Link>.</>}</p>
                )}

                {(first || (check && hasWork)) && (
                  <div className="space-y-2">
                    <Label>Files</Label>
                    <Dropzone files={files} setFiles={setFiles} accept={accept} maxFiles={maxFiles}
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
                  <Button size="lg" onClick={runIt} disabled={busy || !hasWork || !files.length || broken >= 0 || yesBroken >= 0 || noBroken >= 0}>
                    {busy ? <Loader2 className="h-5 w-5 animate-spin" /> : <Play className="h-5 w-5" />}Run workflow
                  </Button>
                  {canSave && <Button size="lg" variant="secondary" onClick={save} disabled={busy || !hasWork}><Save className="h-5 w-5" />{savedId ? "Save changes" : "Save"}</Button>}
                </div>
              </CardContent>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
