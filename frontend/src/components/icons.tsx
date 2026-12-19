import { Archive, Braces, Code2, FileCode2, FileText, Image, Repeat, type LucideIcon } from "lucide-react";
export const CATEGORY_ICON: Record<string, LucideIcon> = {
  pdf: FileText, image: Image, json: Braces, xml: FileCode2, convert: Repeat, developer: Code2, archive: Archive,
};
export const CATEGORY_TINT: Record<string, string> = {
  pdf: "from-rose-500/30 to-fuchsia-500/10 text-rose-300",
  image: "from-amber-400/30 to-orange-500/10 text-amber-200",
  json: "from-lime-400/30 to-emerald-500/10 text-lime-200",
  xml: "from-cyan-400/30 to-sky-500/10 text-cyan-200",
  convert: "from-violet-500/30 to-indigo-500/10 text-violet-200",
  developer: "from-fuchsia-500/30 to-pink-500/10 text-fuchsia-200",
  archive: "from-teal-400/30 to-cyan-500/10 text-teal-200",
};
