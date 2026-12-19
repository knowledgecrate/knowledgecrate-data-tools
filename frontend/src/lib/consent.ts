// Cookie & tracking consent. Strictly-necessary cookies (session, CSRF, anonymous job
// session) need no consent. Analytics only after an explicit opt-in. GPC / DNT = opt-out.
export type Choices = { necessary: true; analytics: boolean; marketing: boolean };
export type ConsentState = { id: string; version: string; choices: Choices; at: string; source: string };

const KEY = "kc_consent";
const listeners = new Set<(c: ConsentState | null) => void>();

export function privacySignal(): boolean {
  const n = navigator as Navigator & { globalPrivacyControl?: boolean; doNotTrack?: string };
  return n.globalPrivacyControl === true || n.doNotTrack === "1";
}

export function readConsent(policyVersion: string): ConsentState | null {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return null;
    const c = JSON.parse(raw) as ConsentState;
    // a new policy version invalidates earlier consent: ask again
    if (c.version !== policyVersion) return null;
    return c;
  } catch {
    return null;
  }
}

export function analyticsAllowed(policyVersion: string): boolean {
  const c = readConsent(policyVersion);
  return !!c && c.choices.analytics && !privacySignal();
}

export async function saveConsent(policyVersion: string, choices: Omit<Choices, "necessary">, source: "banner" | "settings" | "gpc") {
  const prev = readConsent(policyVersion);
  const state: ConsentState = {
    id: prev?.id || crypto.randomUUID(),
    version: policyVersion,
    choices: { necessary: true, analytics: choices.analytics && !privacySignal(), marketing: false },
    at: new Date().toISOString(),
    source,
  };
  localStorage.setItem(KEY, JSON.stringify(state));
  listeners.forEach((l) => l(state));
  // proof-of-consent record (random id only; no IP, no email)
  try {
    const { api } = await import("./api");
    await api("/api/v1/consent", {
      method: "POST",
      json: { consent_id: state.id, policy_version: policyVersion, choices: state.choices, source },
    });
  } catch {
    /* recording failure must not block the visitor */
  }
  if (!state.choices.analytics) clearAnalyticsCookies();
  return state;
}

export function onConsentChange(fn: (c: ConsentState | null) => void) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function openConsentSettings() {
  window.dispatchEvent(new CustomEvent("kc:open-consent"));
}

function clearAnalyticsCookies() {
  const host = location.hostname;
  document.cookie.split(";").forEach((c) => {
    const name = c.split("=")[0].trim();
    if (/^(_ga|_gid|_gat)/.test(name)) {
      for (const d of [host, "." + host, "." + host.split(".").slice(-2).join(".")]) {
        document.cookie = `${name}=; Max-Age=0; path=/; domain=${d}`;
      }
      document.cookie = `${name}=; Max-Age=0; path=/`;
    }
  });
}
