import { Suspense, useEffect, useRef, type ComponentType } from "react";
import { BrowserRouter, matchRoutes, Route, Routes, useLocation } from "react-router-dom";
import { AppProvider } from "@/lib/app-context";
import { Header } from "@/components/Header";
import { Footer } from "@/components/Footer";
import { CookieConsent } from "@/components/CookieConsent";
import { trackPageview } from "@/lib/analytics";
import NotFound from "@/pages/NotFound";
import { page, type Page } from "@/lib/page";

// Each page is its own download; scripts/prerender.mjs preloads the one a page needs.
const def = <M extends { default: ComponentType }>(m: M) => m.default;
const auth = () => import("@/pages/Auth"), legal = () => import("@/pages/Legal"), guides = () => import("@/pages/Guides");
export const ROUTES: { path: string; page: Page }[] = [
  { path: "/", page: page(() => import("@/pages/Home"), def) },
  { path: "/tools", page: page(() => import("@/pages/AllTools"), def) },
  { path: "/login", page: page(auth, (m) => m.Login) },
  { path: "/register", page: page(auth, (m) => m.Register) },
  { path: "/verify", page: page(auth, (m) => m.Verify) },
  { path: "/auth/magic", page: page(auth, (m) => m.Magic) },
  { path: "/auth/reset", page: page(auth, (m) => m.Reset) },
  { path: "/forgot-password", page: page(auth, (m) => m.Forgot) },
  { path: "/account", page: page(() => import("@/pages/Account"), def) },
  { path: "/admin", page: page(() => import("@/pages/Admin"), def) },
  { path: "/privacy", page: page(legal, (m) => m.Privacy) },
  { path: "/cookies", page: page(legal, (m) => m.Cookies) },
  { path: "/terms", page: page(legal, (m) => m.Terms) },
  { path: "/security", page: page(legal, (m) => m.Security) },
  { path: "/privacy-request", page: page(() => import("@/pages/PrivacyRequest"), def) },
  { path: "/pricing", page: page(() => import("@/pages/Pricing"), def) },
  { path: "/q", page: page(() => import("@/pages/SecureQrOpen"), def) },
  { path: "/developers", page: page(() => import("@/pages/Developers"), def) },
  { path: "/workflows", page: page(() => import("@/pages/Workflows"), def) },
  { path: "/guides", page: page(guides, (m) => m.GuidesIndex) }, // before /:category, which would take it
  { path: "/guides/:slug", page: page(guides, (m) => m.GuidePage) },
  { path: "/hi", page: page(() => import("@/pages/Hindi"), (m) => m.HindiIndex) },
  { path: "/hi/:category/:slug", page: page(() => import("@/pages/ToolPage"), (m) => m.HindiToolPage) },
  { path: "/:category", page: page(() => import("@/pages/Category"), def) },
  { path: "/:category/:slug", page: page(() => import("@/pages/ToolPage"), def) },
];

/** Loads the page for this address (if it is one of ours) so the first render doesn't suspend. */
export function preloadRoute(pathname: string): Promise<unknown> {
  const hit = matchRoutes(ROUTES.map((r) => ({ path: r.path })), pathname)?.[0];
  const r = hit && ROUTES.find((x) => x.path === hit.route.path);
  return r ? r.page.preload() : Promise.resolve();
}

function RouteEffects() {
  const loc = useLocation();
  const last = useRef(loc.pathname);
  useEffect(() => {
    window.scrollTo(0, 0); trackPageview();
    if (last.current === loc.pathname) return; // first load: the browser handles focus
    last.current = loc.pathname;
    document.getElementById("main")?.focus({ preventScroll: true }); // keyboard and screen-reader users start at the new page
  }, [loc.pathname]);
  return null;
}

export default function App() {
  return (
    <BrowserRouter>
      <AppProvider>
        <RouteEffects />
        <div className="flex min-h-screen flex-col">
          <Header />
          <main id="main" tabIndex={-1} className="flex-1 outline-none">
            <Suspense fallback={<div className="min-h-screen py-32 text-center text-mute">Loading…</div>}>
              <Routes>
                {ROUTES.map(({ path, page: P }) => <Route key={path} path={path} element={<P />} />)}
                <Route path="*" element={<NotFound />} />
              </Routes>
            </Suspense>
          </main>
          <Footer />
        </div>
        <CookieConsent />
      </AppProvider>
    </BrowserRouter>
  );
}
