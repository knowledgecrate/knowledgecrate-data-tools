// Page-list helpers shared by the page-thumbnail editor and the text option fields.
// Pages are 1-based here, matching what users type ("1-3,5").

const PAGES_RE = /^\s*\d+(\s*-\s*\d+)?(\s*,\s*\d+(\s*-\s*\d+)?)*\s*$/;

/** "1-3,5" -> [1,2,3,5]. Returns null if the text is invalid or out of range. */
export function parsePages(spec: string, count: number): number[] | null {
  if (!PAGES_RE.test(spec)) return null;
  const out: number[] = [];
  for (const raw of spec.split(",")) {
    const [a, b = a] = raw.split("-").map((x) => parseInt(x.trim(), 10));
    if (a < 1 || b > count || a > b) return null;
    for (let p = a; p <= b; p++) out.push(p);
  }
  return out;
}

/** [1,2,3,5,9,8] -> "1-3,5,9,8" (only ascending runs are collapsed, so order is preserved). */
export function formatPages(pages: number[]): string {
  const parts: string[] = [];
  let i = 0;
  while (i < pages.length) {
    let j = i;
    while (j + 1 < pages.length && pages[j + 1] === pages[j] + 1) j++;
    parts.push(j - i >= 2 ? `${pages[i]}-${pages[j]}` : pages.slice(i, j + 1).join(","));
    i = j + 1;
  }
  return parts.join(",");
}

/** "1:90,3:180" -> {1: 90, 3: 180}. Invalid entries are ignored. */
export function parseRotations(spec: string, count: number): Record<number, number> {
  const out: Record<number, number> = {};
  for (const part of spec.split(",")) {
    const m = /^\s*(\d+)\s*:\s*(90|180|270)\s*$/.exec(part);
    if (m && +m[1] >= 1 && +m[1] <= count) out[+m[1]] = +m[2];
  }
  return out;
}

export function formatRotations(rot: Record<number, number>): string {
  return Object.entries(rot)
    .filter(([, a]) => a % 360 !== 0)
    .sort(([a], [b]) => +a - +b)
    .map(([p, a]) => `${p}:${a % 360}`)
    .join(",");
}

/** Move the item at `from` so that it ends up at index `to` (in the final array). */
export function moveItem<T>(list: T[], from: number, to: number): T[] {
  const next = [...list];
  const [item] = next.splice(from, 1);
  next.splice(to, 0, item);
  return next;
}
