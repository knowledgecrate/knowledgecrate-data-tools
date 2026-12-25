import { Link } from "react-router-dom";
import { Logo } from "./Logo";
import { useApp } from "@/lib/app-context";
import { openConsentSettings } from "@/lib/consent";
import pages from "@/seo-pages.json";
import { deletedAfter } from "@/lib/plans";

const hindiIndex = "/hi" in pages; // only once the Hindi pages are live (backend/app/content)

export function Footer() {
  const { catalogue, site } = useApp();
  return (
    <footer className="mt-24 border-t border-white/5 bg-ink-900/40">
      <div className="mx-auto grid max-w-7xl gap-10 px-4 py-14 md:grid-cols-5">
        <div className="md:col-span-2">
          <Logo />
          <p className="mt-4 max-w-sm text-sm text-zinc-400">Free, self-hosted file tools. Your files are processed on our own server, never sold or shared, and deleted automatically {deletedAfter(site?.limits.retention_minutes ?? 60, site?.limits.pro_retention_minutes)}.</p>
        </div>
        <div>
          <h2 className="mb-3 text-sm font-semibold text-zinc-200">Tools</h2>
          <ul className="space-y-2 text-sm text-zinc-400">
            <li><Link className="hover:text-white" to="/workflows">Workflows</Link></li>
            <li><Link className="hover:text-white" to="/guides">Guides</Link></li>
            {hindiIndex && <li><Link className="hover:text-white" to="/hi" lang="hi" hrefLang="hi">हिंदी में टूल</Link></li>}
            {catalogue.categories.map((c) => <li key={c.slug}><Link className="hover:text-white" to={`/${c.slug}`}>{c.name}</Link></li>)}
          </ul>
        </div>
        <div>
          <h2 className="mb-3 text-sm font-semibold text-zinc-200">Trust</h2>
          <ul className="space-y-2 text-sm text-zinc-400">
            <li><Link className="hover:text-white" to="/security">Security</Link></li>
            <li><Link className="hover:text-white" to="/developers">API for developers</Link></li>
            <li><Link className="hover:text-white" to="/privacy">Privacy policy</Link></li>
            <li><Link className="hover:text-white" to="/cookies">Cookie policy</Link></li>
            <li><Link className="hover:text-white" to="/terms">Terms of use</Link></li>
          </ul>
        </div>
        <div>
          <h2 className="mb-3 text-sm font-semibold text-zinc-200">Your privacy</h2>
          <ul className="space-y-2 text-sm text-zinc-400">
            <li><button className="hover:text-white" onClick={openConsentSettings}>Cookie settings</button></li>
            <li><Link className="hover:text-white" to="/privacy-request">Your privacy rights</Link></li>
            <li><Link className="hover:text-white" to="/privacy-request?kind=optout">Do Not Sell or Share My Personal Information</Link></li>
            <li><Link className="hover:text-white" to="/privacy-request?kind=grievance">Grievance redressal</Link></li>
          </ul>
        </div>
      </div>
      <div className="border-t border-white/5 py-6 text-center text-xs text-mute">© {new Date().getFullYear()} KnowledgeCrate{site?.privacy.legal_name ? `, operated by ${site.privacy.legal_name}` : ""} · knowledgecrate.in · <a className="hover:text-white" href="/third-party-licenses.txt">Open-source licences</a> · <a className="hover:text-white" href="https://github.com/knowledgecrate/knowledgecrate-data-tools" target="_blank" rel="noopener noreferrer">Source code</a></div>
    </footer>
  );
}
