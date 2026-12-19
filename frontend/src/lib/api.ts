// Same-origin API client. Sends the CSRF double-submit header on every unsafe request.
export class ApiError extends Error {
  constructor(public status: number, message: string, public code?: string) {
    super(message);
  }
}

function cookie(name: string): string {
  const m = document.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)"));
  return m ? decodeURIComponent(m[1]) : "";
}

let csrfReady: Promise<void> | null = null;
export function ensureCsrf(): Promise<void> {
  if (cookie("kc_csrf")) return Promise.resolve();
  if (!csrfReady) csrfReady = fetch("/api/v1/auth/csrf", { credentials: "same-origin" }).then(() => undefined);
  return csrfReady;
}
export function csrfHeader(): Record<string, string> {
  return { "X-CSRF-Token": cookie("kc_csrf") };
}

export async function api<T = unknown>(path: string, opts: RequestInit & { json?: unknown } = {}): Promise<T> {
  const method = (opts.method || "GET").toUpperCase();
  const headers: Record<string, string> = { Accept: "application/json", ...(opts.headers as Record<string, string>) };
  if (method !== "GET" && method !== "HEAD") {
    await ensureCsrf();
    Object.assign(headers, csrfHeader());
  }
  let body = opts.body;
  if (opts.json !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.json);
  }
  const res = await fetch(path, { ...opts, method, headers, body, credentials: "same-origin" });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => null);
  if (!res.ok) {
    const d = data?.detail;
    // detail is a string, or {code, message} for errors the UI reacts to (e.g. mfa_setup_required)
    if (d && typeof d === "object" && !Array.isArray(d) && typeof d.message === "string") throw new ApiError(res.status, d.message, d.code);
    const msg = typeof d === "string" ? d : d ? "Service unavailable" : `Request failed (${res.status})`;
    throw new ApiError(res.status, msg);
  }
  return data as T;
}
