import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter";
import "@fontsource-variable/space-grotesk";
import "./index.css";
import App, { preloadRoute } from "./App";

// A tab left open during an update asks for page files that no longer exist: load the new version, once.
window.addEventListener("vite:preloadError", (e) => {
  try {
    if (Date.now() - Number(sessionStorage.getItem("kc_reload") ?? 0) < 60_000) return;
    sessionStorage.setItem("kc_reload", String(Date.now()));
  } catch { return; }
  e.preventDefault();
  window.location.reload();
});

// Start React once this page's own file is in (it is already being fetched: see scripts/prerender.mjs),
// so the prebuilt HTML is not blanked by the loading placeholder first. If it fails, start anyway.
const start = () => createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
preloadRoute(window.location.pathname).then(start, start);
