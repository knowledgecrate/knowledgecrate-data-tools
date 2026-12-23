// Workflows: chains of job tools. The server checks everything again (services/workflows.py);
// this mirrors its rules so the builder only offers steps that can work.
import type { Catalogue, Option, ToolInfo, WorkflowCheck, WorkflowStep } from "./types";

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

// ------------------------------------------------------------------ the check and its two branches
/** What each kind of check can look at (mirrors CHECK_TAKES in services/workflows.py). */
const PDF = "application/pdf";
export const CHECK_TAKES: Record<WorkflowCheck["type"], string[] | "any"> = { words: [PDF, "text/plain"], size: "any", pages: [PDF] };
export const CHECK_EXTS: Record<WorkflowCheck["type"], string[]> = {
  words: [".pdf", ".txt"], pages: [".pdf"],
  size: [".pdf", ".txt", ".docx", ".xlsx", ".pptx", ".csv", ".json", ".xml", ".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif", ".ico"],
};
export const CHECK_LABELS: Record<WorkflowCheck["type"], string> = {
  words: "Contains words", size: "File size is larger than", pages: "Has more pages than",
};
export const defaultCheck = (type: WorkflowCheck["type"]): WorkflowCheck =>
  type === "words" ? { type, words: "", match: "any" } : type === "size" ? { type, mb: 5 } : { type, pages: 10 };

/** Can the check look at what `prev` produces (or at the uploads, with no step before it)? */
export function checkCanFollow(prev: ToolInfo | undefined, type: WorkflowCheck["type"]): boolean {
  const takes = CHECK_TAKES[type];
  return !prev || takes === "any" || !!prev.workflow?.makes.some((m) => takes.includes(m));
}

/** Can a branch's first step take what reaches the check? Files pass the check unchanged. */
export function canFollowCheck(prev: ToolInfo | undefined, type: WorkflowCheck["type"], next: ToolInfo): boolean {
  if (!next.workflow) return false;
  if (prev) return canFollow(prev, next);
  const takes = CHECK_TAKES[type];
  return takes === "any" || next.workflow.takes.some((m) => takes.includes(m));
}

/** Words of a "contains" check, as the server splits them. */
export const checkWords = (text: string) => text.replace(/\n/g, ",").split(",").map((w) => w.split(/\s+/).filter(Boolean).join(" ")).filter(Boolean);

/** File extensions a run accepts with no step before the check: the check's, narrowed by each branch's first step. */
export function checkAccept(type: WorkflowCheck["type"], firsts: (ToolInfo | undefined)[]): string[] {
  let exts = CHECK_EXTS[type];
  for (const t of firsts) if (t) exts = exts.filter((e) => (t.workflow?.extensions ?? t.extensions).includes(e));
  return exts;
}
