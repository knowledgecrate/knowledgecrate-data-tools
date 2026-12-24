# Admin Guide

Sign in with an account that has a role (or the super admin from the CLI) and open **/admin**. **Two-factor authentication is mandatory for admins:** turn it on at **/account#security** first, and keep the recovery codes somewhere safe. Every action is enforced server-side and recorded in the **Audit log**.

| Section | What you can do | Permission |
|---|---|---|
| Dashboard | Jobs in 24 h, failures, top tools, users, open privacy requests, disk, queue, DB size (auto-refresh) | dashboard.view |
| Jobs | Filter by state, cancel queued/processing jobs. File names are hidden by design | jobs.view / jobs.manage |
| Users | Search, enable/disable (disabling revokes sessions); super admin assigns roles | users.view / users.manage |
| Tool catalogue | Show/hide categories and tools, mark popular, reorder | catalogue.manage |
| Settings | limits, registration, privacy (policy version, operator name and postal address, grievance contact, GPC), analytics (Umami, GA4), branding, workflows (steps, files per run, saved, `free_conditions`/`paid_conditions` for checks with two branches), mail (email automation: `free`/`paid`, `check_minutes`, `max_rules`, `max_message_mb`, `max_per_check`, `attach_max_mb`) | settings.view + per-key permission |
| Content | Announcements, FAQs (home or per tool slug), override Privacy/Cookies/Terms/Security text (Markdown) | content.manage |
| Privacy requests | Track data-subject and grievance requests through open → in progress → completed/rejected | privacy.manage |
| Audit log | Admin and auth events | audit.view |
| Roles | Create roles, edit their permissions, delete non-built-in roles | super admin |
| Users → sessions | See a user's active sessions, sign one or all out; reset their two-factor (super admin, not yourself) | security.manage |
| Security | IP block/allow rules (CIDR or hashed IP, optional expiry; allow beats block), admin IP allow list | security.manage |
| Email | SMTP server (super admin edits), test email, templates with preview, notification rules and recipients | email.manage |
| System | Scheduled tasks (backup, retention, image cleanup: last run and result), worker and queue detail, caches, quota reset, application log (redacted), table counts | system.view / system.manage |
| SEO | Title/description overrides per path | seo.manage |
| Settings → branding | Colour theme | content.manage |

Roles: **admin** (all permissions), **editor** (content + catalogue), **support** (jobs, users read, privacy requests), **auditor** (read-only). Only the super admin can change roles or set the custom tracking script.

**Locked out?** On the host: `docker compose exec api python -m app.cli reset-mfa --email <addr>` turns two-factor off for one account; `docker compose exec api python -m app.cli unlock-admin` turns off the admin IP allow list and removes all IP rules. Both are audited.

**Checking email:** after setting SMTP, `docker compose exec api python -m app.cli email-check --to <your address>` sends every email template once (with harmless sample values, subject prefixed `[test]`) and prints which ones the server accepted.

**SEO overrides** change the page title and description in the browser. The prerendered HTML is not rewritten, so for crawlers that don't run JavaScript the registry text remains until it is edited in code.

**Changing the policy version** re-prompts every visitor for cookie consent. Do it whenever the Privacy or Cookie policy changes materially.

**Handling a privacy request:** verify the requester controls the email (reply from your mailbox). For erasure of a registered account, ask them to use Account → Delete, or disable the account and delete it via the database with the audit trail noted. Respond within 30 days.

**Plans (Admin → Plans, permission `plans.manage`).** Free is the site-wide limits under Settings → limits (`user_daily_jobs`, `max_upload_mb`, `ocr_max_pages`, …); paid plans (Pro, seeded at ₹99/month, ₹999/year) have their own limits, which never drop below Free. Plans are prepaid passes with no auto-renewal and there is **no online checkout yet**:
1. Fill in **Plans → GST**: whether you are registered, your GSTIN (its check digit is verified), the state you are registered in (must match the GSTIN's first two digits), the SAC code from your CA, the rate (default 18%) and whether plan prices are before GST (added on top) or include it. A table shows what customers pay. When registered, the pricing page shows "₹99 + GST" with the total, and Grant a pass suggests the total as the amount received. The GSTIN and SAC code are never sent to the public pages. The name and address for invoices come from Settings → privacy.
2. Turn on the pricing page (Plans → Pricing page) once your Terms cover paid plans and refunds. It is off by default; while off, `/pricing` is a 404 and requests are refused.
3. A signed-in, verified user presses *Request Pro*. They get an acknowledgement email; notification recipients get "New Pro plan request" (no user email in it; turn it off under Email → Notifications).
4. Reply to them from your own mailbox with payment details (UPI or bank transfer).
5. When the money arrives, press **Grant** on the request (or use *Grant a pass*), record the amount and reference, and save. Their limits change at once and they get a confirmation email. A pass bought before the current one ends starts when it ends.
6. Seven days before the last pass ends they get a reminder, and a notice when it ends (sent by the API's 5-minute check). **Revoke** (e.g. after a refund) ends a pass immediately; the person is not emailed automatically.
**Invoices.** When you grant a pass with the amount received (including GST), leave *Issue a GST invoice* on: the billing details the person gave on their request (name, state, optional GSTIN and address) are filled in for you. The invoice is attached to the confirmation email and the person can download it from their account page; you find every invoice under Plans → Invoices. Registered: a tax invoice with your GSTIN, the SAC code, place of supply and CGST + SGST (buyer in your state) or IGST (other states), the taxable value worked back from the amount received. Not registered: a receipt without tax. Numbers look like KC/26-27/0001 (prefix in Plans → GST) and run on without gaps through each financial year (April–March). A wrong invoice can't be edited: cancel it (it keeps its number and shows CANCELLED) and issue a new one with *Issue* in the Passes table. Credit notes are not built. Before issuing, fill in your legal name and address (Settings → privacy) and, when registered, your SAC code. Check the rate, SAC code and wording with your CA.

Passes and invoices are kept if the person deletes their account (invoices with the billing details printed on them, as tax records). Pro jobs go to the `jobs_priority` queue, which the worker always empties first.
