// Analytics loader. Nothing loads or is sent unless (a) an admin enabled the provider
// and (b) the visitor opted in to analytics. Events carry only coarse, non-personal
// properties: never file names, contents, emails, tokens or job ids.
import type { SiteConfig } from "./types";
import { analyticsAllowed } from "./consent";

type Props = Record<string, string | number | boolean>;
let cfg: SiteConfig | null = null;
let umamiLoaded = false;
let gaLoaded = false;
let customLoaded = false;

declare global {
  interface Window {
    umami?: { track: (name: string, data?: Props) => void };
    dataLayer?: unknown[];
    gtag?: (...args: unknown[]) => void;
  }
}

const ALLOWED_EVENTS = new Set([
  "tool_opened", "file_uploaded", "processing_started", "processing_completed",
  "processing_failed", "file_downloaded", "registration_completed", "email_verified",
]);
const ALLOWED_PROPS = new Set(["tool", "category", "mode", "files", "size_bucket", "reason"]);

export function sizeBucket(bytes: number): string {
  const mb = bytes / 1048576;
  return mb < 1 ? "<1MB" : mb < 10 ? "1-10MB" : mb < 50 ? "10-50MB" : "50MB+";
}

function sanitize(p: Props = {}): Props {
  const out: Props = {};
  for (const [k, v] of Object.entries(p)) if (ALLOWED_PROPS.has(k)) out[k] = typeof v === "string" ? v.slice(0, 60) : v;
  return out;
}

function addScript(src: string, attrs: Record<string, string> = {}) {
  const s = document.createElement("script");
  s.src = src;
  s.async = true;
  s.defer = true;
  for (const [k, v] of Object.entries(attrs)) s.setAttribute(k, v);
  document.head.appendChild(s);
}

export function initAnalytics(site: SiteConfig) {
  cfg = site;
  if (!analyticsAllowed(site.privacy.policy_version)) return;
  const u = site.analytics.umami;
  if (u.enabled && u.website_id && !umamiLoaded) {
    umamiLoaded = true;
    addScript(u.script_url || "/kc-insights.js", {
      "data-website-id": u.website_id,
      "data-host-url": location.origin,
      "data-exclude-search": "true",   // query strings may carry tokens: never sent
      "data-exclude-hash": "true",
      "data-do-not-track": "true",
      "data-domains": location.hostname,
    });
  }
  const g = site.analytics.ga4;
  if (g.enabled && /^G-[A-Z0-9]{4,16}$/.test(g.measurement_id) && !gaLoaded) {
    gaLoaded = true;
    window.dataLayer = window.dataLayer || [];
    window.gtag = function gtag() {
      // eslint-disable-next-line prefer-rest-params
      window.dataLayer!.push(arguments);
    };
    // Consent Mode v2: advertising signals permanently denied, analytics granted only by opt-in.
    window.gtag("consent", "default", {
      ad_storage: "denied", ad_user_data: "denied", ad_personalization: "denied", analytics_storage: "granted",
    });
    window.gtag("js", new Date());
    window.gtag("config", g.measurement_id, {
      allow_google_signals: false,
      allow_ad_personalization_signals: false,
      page_location: location.origin + location.pathname, // strip query/hash
    });
    addScript(`https://www.googletagmanager.com/gtag/js?id=${encodeURIComponent(g.measurement_id)}`);
  }
  // Super-admin custom tracking script: https URL only, consent-gated, and blocked by CSP
  // unless the owner also allow-lists its host on the server (CSP_EXTRA_SCRIPT_SRC).
  const c = site.analytics.custom;
  if (c?.url && /^https:\/\/[^\s"'<>]+$/.test(c.url) && !customLoaded) {
    customLoaded = true;
    addScript(c.url);
  }
}

export function track(event: string, props?: Props) {
  if (!cfg || !ALLOWED_EVENTS.has(event) || !analyticsAllowed(cfg.privacy.policy_version)) return;
  const p = sanitize(props);
  try {
    window.umami?.track(event, p);
  } catch { /* ignore */ }
  try {
    window.gtag?.("event", event, p);
  } catch { /* ignore */ }
}

export function trackPageview() {
  if (!cfg || !analyticsAllowed(cfg.privacy.policy_version)) return;
  try {
    window.gtag?.("event", "page_view", { page_location: location.origin + location.pathname });
  } catch { /* ignore */ }
}
