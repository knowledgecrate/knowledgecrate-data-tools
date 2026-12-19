import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Cookie, ShieldCheck, X } from "lucide-react";
import { useApp } from "@/lib/app-context";
import { privacySignal, readConsent, saveConsent } from "@/lib/consent";
import { Button } from "./ui/button";
import { Switch } from "./ui/input";

/** Consent UI designed to GDPR/ePrivacy, DPDPA 2023 and CCPA/CPRA expectations:
 *  - no non-essential cookies or trackers before an affirmative opt-in
 *  - "Reject" is as prominent and as easy as "Accept"
 *  - granular categories, withdrawable at any time from the footer
 *  - Global Privacy Control / Do Not Track honoured as an opt-out
 *  - a new policy version asks again; each choice is recorded as proof */
export function CookieConsent() {
  const { site } = useApp();
  const version = site?.privacy.policy_version ?? "";
  const trackingConfigured = !!site && (site.analytics.umami.enabled || site.analytics.ga4.enabled);
  const [banner, setBanner] = useState(false);
  const [modal, setModal] = useState(false);
  const [analytics, setAnalytics] = useState(false);
  const gpc = typeof navigator !== "undefined" && privacySignal();

  useEffect(() => {
    if (!site) return;
    const c = readConsent(version);
    setAnalytics(!!c?.choices.analytics);
    if (!c && trackingConfigured) {
      if (gpc && site.privacy.honor_gpc) saveConsent(version, { analytics: false, marketing: false }, "gpc");
      else setBanner(true);
    }
  }, [site, version, trackingConfigured, gpc]);

  useEffect(() => {
    const open = () => { setAnalytics(!!readConsent(version)?.choices.analytics); setModal(true); };
    window.addEventListener("kc:open-consent", open);
    return () => window.removeEventListener("kc:open-consent", open);
  }, [version]);

  // Keyboard: focus moves into the dialog, Tab stays inside, Escape closes, focus returns afterwards
  const dialog = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = dialog.current;
    if (!modal || !el) return;
    const before = document.activeElement as HTMLElement | null;
    const items = () => Array.from(el.querySelectorAll<HTMLElement>("button:not([disabled]), input:not([disabled]), a[href]"));
    items()[0]?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === "Escape") { setModal(false); return; }
      if (e.key !== "Tab") return;
      const all = items(), first = all[0], last = all[all.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    document.addEventListener("keydown", key);
    return () => { document.removeEventListener("keydown", key); before?.focus?.(); };
  }, [modal]);

  const decide = async (a: boolean, source: "banner" | "settings") => {
    await saveConsent(version, { analytics: a, marketing: false }, source);
    setAnalytics(a && !gpc);
    setBanner(false);
    setModal(false);
  };
  if (!site) return null;

  return (
    <>
      {banner && !modal && (
        <section aria-label="Cookie consent" className="fixed inset-x-3 bottom-3 z-[60] mx-auto max-w-3xl rounded-2xl border border-white/15 bg-ink-900/95 p-5 shadow-2xl backdrop-blur-xl md:inset-x-6">
          <div className="flex gap-3">
            <Cookie className="mt-0.5 h-5 w-5 shrink-0 text-neon-lime" aria-hidden="true" />
            <div className="text-sm text-zinc-300">
              <p className="font-semibold text-zinc-100">Your privacy, your call.</p>
              <p className="mt-1">We use strictly necessary cookies to run the site (sign-in, security and your file jobs). With your permission we'd also use privacy-friendly analytics to see which tools are popular. We never put your files, file names or email in analytics and we don't sell data. <Link to="/cookies" className="text-neon-cyan underline">Cookie policy</Link></p>
            </div>
          </div>
          <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:justify-end">
            <Button variant="secondary" onClick={() => setModal(true)}>Customise</Button>
            <Button variant="secondary" onClick={() => decide(false, "banner")}>Reject non-essential</Button>
            <Button variant="secondary" onClick={() => decide(true, "banner")}>Accept analytics</Button>
          </div>
        </section>
      )}
      {modal && (
        <div ref={dialog} className="fixed inset-0 z-[70] grid place-items-center bg-black/70 p-4" role="dialog" aria-modal="true" aria-labelledby="kc-consent-title">
          <div className="w-full max-w-lg rounded-2xl border border-white/15 bg-ink-900 p-6 shadow-2xl">
            <div className="flex items-start justify-between">
              <h2 id="kc-consent-title" className="font-display text-xl font-bold">Cookie settings</h2>
              <button aria-label="Close" onClick={() => setModal(false)} className="rounded-lg p-1 hover:bg-white/10"><X className="h-5 w-5" /></button>
            </div>
            <div className="mt-5 space-y-5 text-sm">
              <div className="rounded-xl border border-white/10 p-4">
                <div className="flex items-center justify-between"><span className="font-semibold">Strictly necessary</span><span className="text-xs text-lime-300">Always on</span></div>
                <p className="mt-1 text-zinc-400">Sign-in session (kc_session), security token (kc_csrf), guest job session (kc_anon), and your consent choice (stored in your browser). Needed for the service to work, so they don't require consent.</p>
              </div>
              <div className="rounded-xl border border-white/10 p-4">
                <Switch id="consent-analytics" label="Analytics" checked={analytics} onChange={setAnalytics} disabled={gpc} />
                <p className="mt-1 text-zinc-400">
                  {site.analytics.umami.enabled && "Self-hosted Umami (no cookies, aggregated stats). "}
                  {site.analytics.ga4.enabled && "Google Analytics 4 (sets _ga cookies; advertising features permanently disabled). "}
                  {!trackingConfigured && "No analytics are currently enabled on this site. "}
                  Helps us understand which tools to improve.
                </p>
                {gpc && <p className="mt-2 flex items-center gap-1 text-xs text-lime-300"><ShieldCheck className="h-3.5 w-3.5" />Your browser's Global Privacy Control / Do Not Track signal is on, so analytics stay off.</p>}
              </div>
              <div className="rounded-xl border border-white/10 p-4 opacity-70">
                <div className="flex items-center justify-between"><span className="font-semibold">Advertising & marketing</span><span className="text-xs">Not used</span></div>
                <p className="mt-1 text-zinc-400">KnowledgeCrate does not use advertising cookies and does not sell or share personal information.</p>
              </div>
            </div>
            <div className="mt-6 flex flex-col gap-2 sm:flex-row sm:justify-end">
              <Button variant="secondary" onClick={() => decide(false, "settings")}>Reject all</Button>
              <Button onClick={() => decide(analytics, "settings")}>Save choices</Button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
