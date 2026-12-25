import { ArrowDown, ArrowUp, X } from "lucide-react";
import type { Category, ToolInfo, WorkflowCheck } from "@/lib/types";
import { canFollow, canFollowCheck, stepFields, stepOptions } from "@/lib/workflows";
import { Button } from "@/components/ui/button";
import { Label, Select } from "@/components/ui/input";
import { OptionField, showIfMatches } from "@/tools/JobTool";
import { EXAM_TOOL, changeKind, changedFromDefaults } from "@/lib/examPhoto";

export type Step = { id: number; tool: string; options: Record<string, unknown> };
let nextId = 1;
export const newStep = (t: ToolInfo, given?: Record<string, unknown>): Step => ({ id: nextId++, tool: t.slug, options: stepOptions(t, given) });

/** Where a list of steps starts: after another tool, after the check, or with the uploads. */
export type Start = { prev?: ToolInfo; check?: WorkflowCheck["type"] };

const fits = (start: Start, prev: ToolInfo | undefined, t: ToolInfo, first: boolean) =>
  first && start.check ? canFollowCheck(start.prev, start.check, t) : canFollow(first ? start.prev : prev, t);

/** Index of the first step that can't take what comes before it, or -1. */
export function brokenAt(steps: Step[], bySlug: Map<string, ToolInfo>, start: Start): number {
  for (let i = 0; i < steps.length; i++) {
    const t = bySlug.get(steps[i].tool);
    if (!t || !fits(start, bySlug.get(steps[i - 1]?.tool ?? ""), t, i === 0)) return i;
  }
  return -1;
}

type Props = {
  steps: Step[];
  setSteps: (fn: (all: Step[]) => Step[]) => void;
  tools: ToolInfo[];
  categories: Category[];
  bySlug: Map<string, ToolInfo>;
  start: Start;
  firstNo: number;
  canAdd: boolean;
  maxSteps: number;
  idPrefix: string;
};

/** An ordered list of tool steps with their options, plus a picker that offers only tools that fit. */
export function StepList({ steps, setSteps, tools, categories, bySlug, start, firstNo, canAdd, maxSteps, idPrefix }: Props) {
  const broken = brokenAt(steps, bySlug, start);
  const last = bySlug.get(steps[steps.length - 1]?.tool ?? "");
  const setStep = (i: number, s: Partial<Step>) => setSteps((all) => all.map((x, k) => (k === i ? { ...x, ...s } : x)));
  const move = (i: number, d: number) => setSteps((all) => { const a = [...all]; [a[i], a[i + d]] = [a[i + d], a[i]]; return a; });
  const offer = (prev: ToolInfo | undefined, first: boolean) => (x: ToolInfo) => fits(start, prev, x, first);
  const addable = tools.filter(offer(last, steps.length === 0));
  return (
    <div className="space-y-4">
      {steps.length > 0 && (
        <ol className="space-y-4">
          {steps.map((s, i) => {
            const t = bySlug.get(s.tool)!;
            const ok = offer(bySlug.get(steps[i - 1]?.tool ?? ""), i === 0);
            const fields = stepFields(t).filter((o) => showIfMatches(o, s.options));
            const no = firstNo + i;
            return (
              <li key={s.id} className={`rounded-2xl border p-4 ${broken === i ? "border-rose-400/60 bg-rose-500/5" : "border-white/10 bg-white/[0.02]"}`}>
                <div className="flex flex-wrap items-end gap-3">
                  <span className="mb-2 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-white/10 text-sm font-semibold">{no}</span>
                  <div className="min-w-[12rem] flex-1">
                    <Label htmlFor={`${idPrefix}-step-${s.id}`}>Step {no}</Label>
                    <Select id={`${idPrefix}-step-${s.id}`} value={s.tool}
                      onChange={(e) => { const n = bySlug.get(e.target.value); if (n) setStep(i, { tool: n.slug, options: stepOptions(n) }); }}>
                      {categories.map((c) => (
                        <optgroup key={c.slug} label={c.name}>
                          {tools.filter((x) => x.category === c.slug).map((x) => (
                            <option key={x.slug} value={x.slug} disabled={x.slug !== s.tool && !ok(x)}>{x.name}</option>
                          ))}
                        </optgroup>
                      ))}
                    </Select>
                  </div>
                  <div className="mb-1 flex gap-1">
                    <Button size="sm" variant="ghost" disabled={i === 0} onClick={() => move(i, -1)} aria-label={`Move step ${no} up`}><ArrowUp className="h-4 w-4" /></Button>
                    <Button size="sm" variant="ghost" disabled={i === steps.length - 1} onClick={() => move(i, 1)} aria-label={`Move step ${no} down`}><ArrowDown className="h-4 w-4" /></Button>
                    <Button size="sm" variant="ghost" onClick={() => setSteps((all) => all.filter((_, k) => k !== i))} aria-label={`Remove step ${no}`}><X className="h-4 w-4" /></Button>
                  </div>
                </div>
                {broken === i && <p className="mt-2 text-sm text-rose-200">{t.name} can't use what comes before it. Pick another tool or move this step.</p>}
                {fields.length > 0 && (
                  <div className="mt-4 grid gap-4 sm:grid-cols-2">
                    {fields.map((o) => <OptionField key={o.name} o={o} value={s.options[o.name]}
                      onChange={(v) => setStep(i, { options: t.slug === EXAM_TOOL && o.name === "kind"
                        ? changeKind(s.options, String(v), changedFromDefaults(s.options))
                        : { ...s.options, [o.name]: v } })} />)}
                  </div>
                )}
                {t.options.some((o) => o.type === "password") && <p className="mt-2 text-xs text-mute">Passwords are used for this run only and never saved.</p>}
              </li>
            );
          })}
        </ol>
      )}
      {canAdd ? (
        <div className="max-w-md">
          <Label htmlFor={`${idPrefix}-add`}>{steps.length ? "Add a step" : "First step"}</Label>
          <Select id={`${idPrefix}-add`} value="" onChange={(e) => { const t = bySlug.get(e.target.value); if (t) setSteps((all) => [...all, newStep(t)]); }}>
            <option value="">{steps.length ? "Choose what happens next…" : "Choose a tool…"}</option>
            {categories.map((c) => {
              const ok = addable.filter((x) => x.category === c.slug);
              return ok.length ? <optgroup key={c.slug} label={c.name}>{ok.map((x) => <option key={x.slug} value={x.slug}>{x.name}</option>)}</optgroup> : null;
            })}
          </Select>
          {last && !addable.length && <p className="mt-1 text-xs text-mute">No tool can take what {last.name} produces.</p>}
        </div>
      ) : (
        <p className="text-sm text-zinc-400">That's the most steps your plan allows ({maxSteps}), counting every branch.</p>
      )}
    </div>
  );
}
