import { lazy, Suspense, useEffect, useRef } from "react";
import { BrowserRouter, Route, Routes, useLocation } from "react-router-dom";
import { AppProvider } from "@/lib/app-context";
import { Header } from "@/components/Header";
import { Footer } from "@/components/Footer";
import { CookieConsent } from "@/components/CookieConsent";
import { trackPageview } from "@/lib/analytics";
import NotFound from "@/pages/NotFound";

// Each page is its own download; scripts/prerender.mjs preloads the one a page needs.
const Home = lazy(() => import("@/pages/Home"));
const Category = lazy(() => import("@/pages/Category"));
const ToolPage = lazy(() => import("@/pages/ToolPage"));
const AllTools = lazy(() => import("@/pages/AllTools"));
const Account = lazy(() => import("@/pages/Account"));
const Admin = lazy(() => import("@/pages/Admin"));
const PrivacyRequest = lazy(() => import("@/pages/PrivacyRequest"));
const Pricing = lazy(() => import("@/pages/Pricing"));
const SecureQrOpen = lazy(() => import("@/pages/SecureQrOpen"));
const Developers = lazy(() => import("@/pages/Developers"));
const Workflows = lazy(() => import("@/pages/Workflows"));
const Auth = { Login: lazy(() => import("@/pages/Auth").then((m) => ({ default: m.Login }))), Register: lazy(() => import("@/pages/Auth").then((m) => ({ default: m.Register }))),
  Verify: lazy(() => import("@/pages/Auth").then((m) => ({ default: m.Verify }))), Magic: lazy(() => import("@/pages/Auth").then((m) => ({ default: m.Magic }))),
  Forgot: lazy(() => import("@/pages/Auth").then((m) => ({ default: m.Forgot }))), Reset: lazy(() => import("@/pages/Auth").then((m) => ({ default: m.Reset }))) };
const Legal = { Privacy: lazy(() => import("@/pages/Legal").then((m) => ({ default: m.Privacy }))), Cookies: lazy(() => import("@/pages/Legal").then((m) => ({ default: m.Cookies }))),
  Terms: lazy(() => import("@/pages/Legal").then((m) => ({ default: m.Terms }))), Security: lazy(() => import("@/pages/Legal").then((m) => ({ default: m.Security }))) };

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
                <Route path="/" element={<Home />} />
                <Route path="/tools" element={<AllTools />} />
                <Route path="/login" element={<Auth.Login />} />
                <Route path="/register" element={<Auth.Register />} />
                <Route path="/verify" element={<Auth.Verify />} />
                <Route path="/auth/magic" element={<Auth.Magic />} />
                <Route path="/auth/reset" element={<Auth.Reset />} />
                <Route path="/forgot-password" element={<Auth.Forgot />} />
                <Route path="/account" element={<Account />} />
                <Route path="/admin" element={<Admin />} />
                <Route path="/privacy" element={<Legal.Privacy />} />
                <Route path="/cookies" element={<Legal.Cookies />} />
                <Route path="/terms" element={<Legal.Terms />} />
                <Route path="/security" element={<Legal.Security />} />
                <Route path="/privacy-request" element={<PrivacyRequest />} />
                <Route path="/pricing" element={<Pricing />} />
                <Route path="/q" element={<SecureQrOpen />} />
                <Route path="/developers" element={<Developers />} />
                <Route path="/workflows" element={<Workflows />} />
                <Route path="/:category" element={<Category />} />
                <Route path="/:category/:slug" element={<ToolPage />} />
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
