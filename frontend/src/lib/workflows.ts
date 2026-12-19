// Workflows: chains of job tools. The server checks everything again (services/workflows.py);
// this mirrors its rules so the builder only offers steps that can work.
import type { Catalogue, Option, ToolInfo, WorkflowStep } from "./types";

export type Starter = { id: string; name: string; description: string; steps: WorkflowStep[] };

/** Ready-made chains. A test checks every tool and option against the catalogue. */
export const STARTERS: Starter[] = [
  { id: "searchable", name: "Scan to searchable PDF", description: "Recognise the text in a scanned PDF, then make it smaller.",
    steps: [{ tool: "ocr-pdf", options: {} }, { tool: "compress-pdf", options: { level: "ebook" } }] },
  { id: "client", name: "Send to a client", description: "Stamp CONFIDENTIAL, number the pages and lock it with a password.",
    steps: [{ tool: "watermark-pdf", options: { text: "CONFIDENTIAL" } }, { tool: "page-numbers-pdf", options: { format: "page_n_of" } },
      { tool: "protect-pdf", options: {} }] },
  { id: "photos", name: "Photos to one PDF", description: "Put photos on A4 pages in order, number them and make the file smaller.",
    steps: [{ tool: "images-to-pdf", options: { page_size: "a4" } }, { tool: "page-numbers-pdf", options: {} },
      { tool: "compress-pdf", options: { level: "ebook" } }] },
  { id: "web-images", name: "Web-ready images", description: "Resize to 1600 px wide, convert to WebP and compress.",
    steps: [{ tool: "resize-image", options: { width: 1600 } }, { tool: "convert-image", options: { format: "webp" } },
      { tool: "compress-image", options: { quality: 80 } }] },
  { id: "word-merge", name: "Word files to one PDF", description: "Convert each Word file to PDF, then merge them into one.",
    steps: [{ tool: "word-to-pdf", options: {} }, { tool: "merge-pdf", options: {} }] },
];

export const stepTools = (c: Catalogue) => c.tools.filter((t) => t.workflow);

/** Can `next` take what `prev` produces? (Any tool can be first.) */
export function canFollow(prev: ToolInfo | undefined, next: ToolInfo): boolean {
  if (!next.workflow) return false;
  if (!prev) return true;
  return !!prev.workflow?.makes.some((m) => next.workflow!.takes.includes(m));
}

/** Index of the first step that can't take the previous step's output, or -1. */
export function firstBreak(tools: (ToolInfo | undefined)[]): number {
  for (let i = 0; i < tools.length; i++) {
    const t = tools[i];
    if (!t || !canFollow(i ? tools[i - 1] : undefined, t)) return i;
  }
  return -1;
}

/** Jobs a run counts: one per file when the first step handles files one at a time, else one. */
export const unitsFor = (first: ToolInfo | undefined, files: number) => (first?.workflow?.each ? files : 1);

/** A later step combines files (e.g. merge) after one-at-a-time steps: needs several files in one run. */
export const needsBatch = (tools: (ToolInfo | undefined)[]) =>
  !!tools[0]?.workflow?.each && tools.some((t) => t && !t.workflow?.each && t.min_files > 1);

/** A tool's options with defaults, then the given values (only names the tool has). */
export function stepOptions(t: ToolInfo, given: Record<string, unknown> = {}): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const o of t.options) out[o.name] = o.name in given ? given[o.name] : o.default ?? (o.type === "bool" ? false : "");
  return out;
}

/** Options a workflow step shows: not the visual-editor ones, and for the watermark only text. */
export function stepFields(t: ToolInfo): Option[] {
  return t.options.filter((o) => !o.hidden && !(t.slug === "watermark-pdf" && o.name === "kind"));
}
