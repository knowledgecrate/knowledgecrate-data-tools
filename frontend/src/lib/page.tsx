import { lazy, type ComponentType } from "react";

/** A page that is its own download. Once `preload()` has finished it renders at once, without
 *  suspending: main.tsx preloads the page being opened before React starts, so the prebuilt HTML is
 *  replaced by the same page and never by the loading placeholder. */
export type Page = ComponentType & { preload: () => Promise<unknown> };

export function page<M>(load: () => Promise<M>, pick: (m: M) => ComponentType): Page {
  let ready: ComponentType | undefined;
  const preload = () => load().then((m) => (ready = pick(m)));
  const Lazy = lazy(() => preload().then((c) => ({ default: c })));
  const P = () => { const R = ready; return R ? <R /> : <Lazy />; };
  return Object.assign(P, { preload });
}
