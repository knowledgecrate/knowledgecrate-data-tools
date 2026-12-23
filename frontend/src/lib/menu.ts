import type { Catalogue, ToolInfo } from "./types";

/** The top menu: four groups, each with one or more lists of tools. Every visible tool appears in exactly
 *  one list (a test checks this), so a new tool shows up in the menu by its category alone. */
export type MenuList = { label: string; to: string; tools: ToolInfo[] };
export type MenuGroup = { id: string; label: string; lists: MenuList[] };

type ListDef = { label: string; category: string; pick?: (t: ToolInfo) => boolean };
const GROUPS: { id: string; label: string; lists: ListDef[] }[] = [
  { id: "pdf", label: "PDF Tools", lists: [{ label: "PDF tools", category: "pdf" }] },
  { id: "image", label: "Image Tools", lists: [{ label: "Image tools", category: "image" }] },
  { id: "developer", label: "Developer Tools", lists: [
    { label: "JSON tools", category: "json" },
    { label: "XML tools", category: "xml" },
    { label: "Dev tools", category: "developer" },
  ] },
  { id: "utility", label: "Utility Tools", lists: [
    // The "archive" category also holds the text tools, which run in the browser; the archive tools run on the server.
    { label: "Archiving tools", category: "archive", pick: (t) => t.mode === "job" },
    { label: "Text tools", category: "archive", pick: (t) => t.mode !== "job" },
    { label: "Calculators", category: "calculators" },
    { label: "Converters", category: "convert" },
    { label: "QR & Barcodes", category: "codes" },
  ] },
];

export function buildMenu(catalogue: Catalogue): MenuGroup[] {
  return GROUPS.map((g) => ({
    id: g.id, label: g.label,
    lists: g.lists
      .map((l) => ({ label: l.label, to: `/${l.category}`, tools: catalogue.tools.filter((t) => t.category === l.category && (!l.pick || l.pick(t))) }))
      .filter((l) => l.tools.length > 0),
  })).filter((g) => g.lists.length > 0);
}
