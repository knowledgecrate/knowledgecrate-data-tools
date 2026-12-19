import { useCallback, useEffect, useState } from "react";
import { api } from "./api";

/** GET a JSON endpoint; `reload` refetches. Errors are shown by the caller. */
export function useLoad<T>(url: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const reload = useCallback(() => {
    if (!url) return;
    setErr(null);
    api<T>(url).then(setData).catch((e) => setErr(e.message));
  }, [url]);
  useEffect(reload, [reload]);
  return { data, err, reload, setData };
}
