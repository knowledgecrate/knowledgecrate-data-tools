import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api } from "@/lib/api";
import { useApp } from "@/lib/app-context";
import { Markdown } from "@/lib/markdown";
import { openConsentSettings } from "@/lib/consent";
import { setPageSeo } from "@/lib/seo";
import { keptFor } from "@/lib/plans";

type Page = { title: string; body_markdown: string; version: string; updated_at: string };

/** Renders an admin-published page from the CMS if one exists; otherwise the built-in text. */
function LegalShell({ slug, title, children }: { slug: "privacy" | "cookies" | "terms" | "security"; title: string; children: ReactNode }) {
  const [cms, setCms] = useState<Page | null>(null);
  const { site } = useApp();
  useEffect(() => { setPageSeo(`/${slug}`); api<Page>(`/api/v1/pages/${slug}`).then(setCms).catch(() => setCms(null)); }, [slug]);
  return (
    <article className="prose-kc mx-auto max-w-3xl px-4 pt-14">
      <h1 className="font-display text-4xl font-bold">{cms?.title ?? title}</h1>
      <p className="mt-2 text-sm text-mute">Version {cms?.version ?? site?.privacy.policy_version ?? "2026-12-19"}{cms ? ` · updated ${new Date(cms.updated_at).toLocaleDateString()}` : ""}</p>
      {(slug === "privacy" || slug === "terms") && <OperatedBy />}
      <div className="mt-8">{cms ? <Markdown source={cms.body_markdown} /> : children}</div>
      {slug === "privacy" && <BrowserTools />}
    </article>
  );
}

function Contact() {
  const { site } = useApp();
  const email = site?.privacy.grievance_email || "privacy@knowledgecrate.in";
  return <><a href={`mailto:${email}`}>{email}</a>{site?.privacy.grievance_officer_name ? ` (Grievance Officer: ${site.privacy.grievance_officer_name})` : ""}</>;
}

/** One line under the title of the Privacy Policy and Terms, from Admin → Settings → privacy, so it is
 *  there even when an admin has replaced the page text. */
function OperatedBy() {
  const { site } = useApp();
  const name = site?.privacy.legal_name, address = site?.privacy.postal_address?.split(/\s*\n\s*/).filter(Boolean).join(", ");
  if (!name) return null;
  return <p className="mt-4 rounded-xl border border-white/10 bg-white/[0.03] px-4 py-3 text-sm text-zinc-300">KnowledgeCrate (knowledgecrate.in) is operated by <strong>{name}</strong>{address ? <>, {address}</> : null}.</p>;
}

/** The tools that run on the visitor's device, from the live catalogue, so the list never goes out of date. */
function BrowserTools() {
  const { catalogue } = useApp();
  const tools = catalogue.tools.filter((t) => t.mode === "client");
  if (!tools.length) return null;
  return (
    <section aria-labelledby="browser-tools" className="mt-8">
      <h2 id="browser-tools">Tools that run in your browser</h2>
      <p>These {tools.length} tools process what you give them on your own device; it is not sent to our server: {tools.map((t, i) => <span key={t.slug}>{i ? ", " : ""}<Link to={t.path}>{t.name}</Link></span>)}. Every other tool uploads your files to our server as described above.</p>
    </section>
  );
}

/** Who runs the site (Admin → Settings → privacy). Shows only what has been filled in. */
function Operator() {
  const { site } = useApp();
  const name = site?.privacy.legal_name, address = site?.privacy.postal_address?.split(/\s*\n\s*/).filter(Boolean).join(", ");
  return (
    <ul>
      {name && <li><strong>Operator:</strong> {name}</li>}
      {address && <li><strong>Postal address:</strong> {address}</li>}
      <li><strong>Privacy questions and grievances:</strong> <Contact />, or the <Link to="/privacy-request?kind=grievance">grievance form</Link></li>
    </ul>
  );
}

export function PrivacyBody() {
  const { site } = useApp();
  const ret = site?.limits.retention_minutes ?? 60, pro = site?.limits.pro_retention_minutes;
  return (
    <>
      <p>This policy explains what personal data KnowledgeCrate (“we”, {site?.privacy.legal_name ? <>operated by <strong>{site.privacy.legal_name}</strong></> : "the operator of knowledgecrate.in"}) processes, why, for how long, and the rights you have. We act as the <strong>data fiduciary</strong> under India's Digital Personal Data Protection Act, 2023 (DPDPA) and as the <strong>controller</strong> under the EU/UK GDPR.</p>
      <h2>1. What we collect</h2>
      <ul>
        <li><strong>Files you upload</strong> to server-side tools, and the results. Used only to perform the operation you asked for. Inputs are deleted as soon as processing ends; results are deleted {keptFor(ret)} after processing{pro && pro !== ret ? `, or ${keptFor(pro)} after processing on Pro` : ""} (or immediately when you click “Delete my files now”). We do not read, index, sell or use your files to train anything.</li>
        <li><strong>Job records</strong>: tool used, status, file names, sizes, checksums, the options you chose and timestamps. When the files are deleted, the file names, checksums and options are erased too; what stays is the tool, status, file sizes and types, and times, kept 30 days for guests and up to 180 days in your account history, then deleted.</li>
        <li><strong>Account data</strong> (only if you register): email, optional name, a salted Argon2id password hash, verification status and sign-in times. We ask for your date of birth at sign-up only to check that you are 18 or over; it is not stored.</li>
        <li><strong>Security & quota data</strong>: a keyed, one-way hash of your IP address (not the raw IP), browser user-agent for your session list, and daily usage counters. Our web server's short-lived logs record IP addresses and the browser's user-agent (never URL query strings) for security and traffic counts, and are rotated automatically.</li>
        <li><strong>Email automation (only if you connect a mailbox)</strong>: your mail server, user name, folder and an app password, stored encrypted and used only to read that mailbox. We open it read-only and never mark, move or delete anything. For each new email we read only the sender, subject and date, and download the whole email only when one of your rules matches it. Its attachments (or its text) then go through your saved workflow like any upload, and are deleted on the same schedule. A log of matched emails (rule, sender, subject, result) is kept 7 days. Disconnecting deletes the app password; deleting your account deletes all of it.</li>
        <li><strong>Consent records</strong>: a random identifier, your cookie choices, the time and the policy version. No IP address or email.</li>
        <li><strong>Analytics (only if you opt in)</strong>: pages viewed and coarse events such as “tool opened” or “processing completed”, with device and approximate location derived by the analytics tool. Never file names, file contents, email addresses or passwords.</li>
      </ul>
      <p>Tools marked “Runs in your browser” process your input on your own device; that input is not sent to us. The full list is at the end of this policy.</p>
      <h2>2. Why we use it (purposes and legal bases)</h2>
      <ul>
        <li>Providing the tools and your account: performance of a contract (GDPR Art. 6(1)(b)); for DPDPA, your consent given when you use the service and a legitimate use for the specified purpose you requested.</li>
        <li>Security, abuse prevention, rate limits and quotas: legitimate interests (GDPR Art. 6(1)(f)) and DPDPA s.7 legitimate uses.</li>
        <li>Analytics: your consent only (GDPR Art. 6(1)(a); DPDPA s.6). You can withdraw at any time in <button className="text-neon-cyan underline" onClick={openConsentSettings}>Cookie settings</button>, as easily as you gave it.</li>
        <li>Account emails (verification codes, sign-in links, password resets, the workflow emails you ask for, which say only how many files went each way, and the results of your mail rules, sent only to your own address): performance of a contract. We do not send marketing without separate opt-in consent.</li>
      </ul>
      <h2>3. Who we share it with</h2>
      <p>We do <strong>not sell or share</strong> personal information for cross-context behavioural advertising. Processing happens on our own server. We use these service providers (processors) only as needed:</p>
      <ul>
        <li>Cloudflare: network and tunnel provider that carries traffic to our server.</li>
        <li>Our email delivery provider: to send account emails.</li>
        <li>Google Analytics 4: only if enabled by us <em>and</em> you opt in. Advertising features and Google signals are disabled.</li>
      </ul>
      <p>Some providers may process data outside India or your country. Where GDPR applies, such transfers rely on adequacy decisions or Standard Contractual Clauses. We will disclose data to authorities only where legally required.</p>
      <h2>4. Your rights</h2>
      <ul>
        <li><strong>Access & portability</strong>: download your data from your account page, or ask us.</li>
        <li><strong>Correction & update</strong>: edit your profile, or ask us.</li>
        <li><strong>Erasure</strong>: delete your account yourself at any time; guest files can be deleted instantly from the result screen.</li>
        <li><strong>Withdraw consent / opt out</strong>: Cookie settings in the footer. We honour Global Privacy Control and Do Not Track signals as an opt-out.</li>
        <li><strong>Grievance redressal and nomination (DPDPA)</strong>: you may raise a grievance and nominate a person to exercise your rights in case of death or incapacity.</li>
        <li><strong>California residents (CCPA/CPRA)</strong>: right to know, delete, correct, and opt out of sale/sharing (we do neither), and to limit use of sensitive data (we don't collect it). We will not discriminate against you for exercising these rights. Authorised agents may submit requests with proof of authority.</li>
        <li><strong>EU/UK residents</strong>: you may also object to or restrict processing, and lodge a complaint with your supervisory authority.</li>
      </ul>
      <p>Submit requests through the <Link to="/privacy-request">privacy request form</Link> or by email: <Contact />. We verify identity before acting and reply within 30 days. If you are not satisfied with our response under the DPDPA, you may complain to the Data Protection Board of India.</p>
      <h2>5. Security</h2>
      <p>We use encryption in transit (HTTPS), isolated non-root processing workers without internet access, strict resource and time limits, hashed credentials and tokens, CSRF protection, rate limiting, audit logging and automatic deletion. See our <Link to="/security">Security page</Link>. No system is perfectly secure; we will notify affected users and authorities of personal data breaches as required by law (including the DPDPA and GDPR Art. 33/34).</p>
      <h2>6. Children</h2>
      <p>Accounts are only for people aged 18 or over, and sign-up checks this by date of birth. If you believe someone under 18 has an account, please tell us and we will delete it. We do not knowingly track, behaviourally monitor or target advertising at children.</p>
      <h2>7. Health and other regulated data</h2>
      <p>KnowledgeCrate is not a HIPAA covered entity or business associate and does not sign Business Associate Agreements. Please do not upload protected health information (PHI) or other data you are legally required to keep in a certified environment.</p>
      <h2>8. Changes</h2>
      <p>When we change this policy materially we update the version above and ask for your cookie choices again.</p>
      <h2>9. Contact</h2>
      <Operator />
    </>
  );
}

export function CookiesBody() {
  return (
    <>
      <p>We keep cookies to a minimum. Non-essential cookies and trackers are <strong>off until you opt in</strong>, and you can change your mind any time in <button className="text-neon-cyan underline" onClick={openConsentSettings}>Cookie settings</button>.</p>
      <h2>Strictly necessary (no consent needed)</h2>
      <div className="overflow-x-auto"><table>
        <thead><tr><th>Name</th><th>Purpose</th><th>Duration</th></tr></thead>
        <tbody>
          <tr><td>kc_session</td><td>Keeps you signed in (HttpOnly, Secure, SameSite=Lax)</td><td>14 days</td></tr>
          <tr><td>kc_csrf</td><td>Protects forms against cross-site request forgery</td><td>14 days</td></tr>
          <tr><td>kc_anon</td><td>Links a guest to their own file jobs and daily quota (set only when you start a job)</td><td>1 day</td></tr>
          <tr><td>kc_consent (local storage)</td><td>Remembers your cookie choices</td><td>Until changed or policy update</td></tr>
          <tr><td>kc_job_* (session storage)</td><td>Lets a running job survive a page refresh in this tab</td><td>Until the tab closes</td></tr>
        </tbody>
      </table></div>
      <h2>Analytics (only with your consent)</h2>
      <div className="overflow-x-auto"><table>
        <thead><tr><th>Provider</th><th>What it does</th><th>Cookies</th></tr></thead>
        <tbody>
          <tr><td>Umami (self-hosted)</td><td>Aggregated page and event statistics on our own server</td><td>None (cookieless)</td></tr>
          <tr><td>Google Analytics 4</td><td>Usage statistics; advertising features disabled; IP not stored by GA4</td><td>_ga, _ga_* (up to 2 years)</td></tr>
        </tbody>
      </table></div>
      <h2>Advertising</h2>
      <p>None. We don't use advertising or social-media tracking cookies.</p>
      <h2>Browser signals</h2>
      <p>If your browser sends Global Privacy Control or Do Not Track, analytics stay off automatically.</p>
    </>
  );
}

export function TermsBody() {
  const { site } = useApp();
  return (
    <>
      <h2>1. The service</h2>
      <p>KnowledgeCrate (knowledgecrate.in) is operated by {site?.privacy.legal_name ? <strong>{site.privacy.legal_name}</strong> : "the operator of knowledgecrate.in"} (“we”). It provides online file utilities “as is”. We work hard to keep results accurate but don't guarantee that every conversion will be perfect. Keep your own copies of important files.</p>
      <h2>2. Accounts</h2>
      <p>You must be at least 18 years old to create an account. The free tools also work without one.</p>
      <h2>3. Your content</h2>
      <p>You keep all rights to your files. You give us only the permission needed to process them for you. You must have the right to upload and process the files you submit.</p>
      <h2>4. Acceptable use</h2>
      <ul>
        <li>No unlawful, infringing or malicious content, and no attempts to bypass limits, probe, overload or attack the service.</li>
        <li>Don't use tools to remove protection from documents you're not authorised to unlock.</li>
        <li>Don't upload protected health information or other regulated data that requires a certified environment.</li>
      </ul>
      <h2>5. Limits</h2>
      <p>Daily job quotas, file size limits and retention periods apply and may change. We may suspend accounts that abuse the service.</p>
      <h2>6. Liability</h2>
      <p>To the extent permitted by law, we are not liable for indirect or consequential losses arising from use of the service. Nothing in these terms limits rights you have under applicable consumer-protection law.</p>
      <h2>7. Governing law</h2>
      <p>These terms are governed by the laws of India, without prejudice to mandatory protections of your country of residence.</p>
      <h2>8. Contact</h2>
      <Operator />
    </>
  );
}

export function SecurityBody() {
  return (
    <>
      <ul>
        <li><strong>Isolated processing.</strong> Files are handled by a separate, non-root worker container with no internet access, dropped Linux capabilities, a read-only filesystem, and strict CPU, memory, process and time limits.</li>
        <li><strong>Hardened parsers.</strong> Uploads are checked by content (magic bytes and structure), not just extension. XML parsing disables external entities, DTDs and network access. Archives are checked for path traversal and decompression bombs.</li>
        <li><strong>Malware scanning.</strong> Every upload is scanned with ClamAV, an open-source antivirus engine with signatures updated several times a day, before it is processed. Files it flags are refused and deleted. No scanner catches everything, so only open results you expect.</li>
        <li><strong>Short retention.</strong> Inputs are deleted after processing and results after the retention window; downloads in progress are protected from early cleanup.</li>
        <li><strong>Secure access.</strong> Results are only downloadable by the session that created them or with a 256-bit retrieval token; a job ID alone is never enough.</li>
        <li><strong>Accounts.</strong> Argon2id password hashing, one-time codes stored as keyed hashes, HttpOnly secure cookies, CSRF protection, rate limiting, session management and audit logs.</li>
        <li><strong>Transport.</strong> HTTPS everywhere with a strict Content Security Policy and no third-party scripts unless you opt in to analytics.</li>
      </ul>
      <h2>Certifications</h2>
      <p>KnowledgeCrate's controls are designed with reference to ISO/IEC 27001:2022 and SOC 2 criteria, but KnowledgeCrate is <strong>not</strong> certified under ISO/IEC 27001 and has <strong>not</strong> completed a SOC 2 audit. It is not a HIPAA business associate.</p>
      <h2>Report a vulnerability</h2>
      <p>Please email <a href="mailto:security@knowledgecrate.in">security@knowledgecrate.in</a>. We appreciate responsible disclosure.</p>
    </>
  );
}

export function Privacy() {
  return <LegalShell slug="privacy" title="Privacy Policy"><PrivacyBody /></LegalShell>;
}

export function Cookies() {
  return <LegalShell slug="cookies" title="Cookie Policy"><CookiesBody /></LegalShell>;
}

export function Terms() {
  return <LegalShell slug="terms" title="Terms of Use"><TermsBody /></LegalShell>;
}

export function Security() {
  return <LegalShell slug="security" title="Security"><SecurityBody /></LegalShell>;
}

/** Built-in text of each legal page, for Admin → Content to start editing from. */
export const BUILTIN_PAGES = {
  privacy: { title: "Privacy Policy", Body: PrivacyBody },
  cookies: { title: "Cookie Policy", Body: CookiesBody },
  terms: { title: "Terms of Use", Body: TermsBody },
  security: { title: "Security", Body: SecurityBody },
};
