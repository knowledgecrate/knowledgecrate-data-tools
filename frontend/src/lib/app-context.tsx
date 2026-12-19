import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import staticCatalogue from "../catalogue.json";
import type { Catalogue, Me, SiteConfig } from "./types";
import { initAnalytics } from "./analytics";
import { onConsentChange } from "./consent";
import { setSeoOverrides } from "./seo";

type Ctx = {
  site: SiteConfig | null;
  catalogue: Catalogue;
  catalogueLive: boolean;
  me: Me;
  /** false until the first /auth/me answer arrives (don't redirect signed-in users to /login on page load) */
  meReady: boolean;
  refreshMe: () => Promise<void>;
};
const AppCtx = createContext<Ctx>(null as unknown as Ctx);

export function AppProvider({ children }: { children: ReactNode }) {
  const [site, setSite] = useState<SiteConfig | null>(null);
  // Start with the build-time catalogue (instant render, SEO), then switch to the live one,
  // which reflects admin visibility/ordering.
  const [catalogue, setCatalogue] = useState<Catalogue>(staticCatalogue as Catalogue);
  const [catalogueLive, setLive] = useState(false);
  const [me, setMe] = useState<Me>(null);
  const [meReady, setMeReady] = useState(false);

  const refreshMe = useCallback(async () => {
    try { setMe(await api<Me>("/api/v1/auth/me")); } catch { setMe(null); }
    setMeReady(true);
  }, []);

  useEffect(() => {
    api<SiteConfig>("/api/v1/site").then((s) => {
      setSite(s);
      initAnalytics(s);
      document.documentElement.dataset.theme = s.branding.theme || "neon";
      setSeoOverrides(s.seo);
    }).catch(() => undefined);
    api<Catalogue>("/api/v1/catalogue").then((c) => { setCatalogue(c); setLive(true); }).catch(() => undefined);
    refreshMe();
  }, [refreshMe]);

  useEffect(() => { const off = onConsentChange(() => { if (site) initAnalytics(site); }); return () => { off(); }; }, [site]);

  return <AppCtx.Provider value={{ site, catalogue, catalogueLive, me, meReady, refreshMe }}>{children}</AppCtx.Provider>;
}
export const useApp = () => useContext(AppCtx);
