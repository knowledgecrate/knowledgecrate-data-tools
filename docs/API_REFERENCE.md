# API Reference

Base path `/api/v1`. JSON unless noted. Every non-GET request needs the `X-CSRF-Token` header equal to the `kc_csrf` cookie (from `GET /auth/csrf`); a cross-site `Origin` is rejected. Errors: `{"detail": "..."}`. OpenAPI UI at `/api/docs` in development only.

## Public
| Method | Path | Notes |
|---|---|---|
| GET | /catalogue | Visible categories and tools |
| GET | /tools/{slug} | Tool definition + CMS FAQs |
| GET | /site | Branding, public limits, analytics IDs, privacy settings, announcements, FAQs |
| GET | `/api/v1/seo/head?path=`, `/api/v1/seo/sitemap.xml` | Used by nginx: head tags of pages changed by an admin (204 = built-in text), live sitemap |
| GET | /pages/{slug} | CMS page (privacy/cookies/terms/security overrides) |
| POST | /consent | `{consent_id, policy_version, choices{analytics,marketing}, source}` |
| POST | /privacy-requests | `{kind: access|erasure|correction|grievance|optout|nominate, email, details}` |
| GET | /fx | ECB euro reference rates `{date, base: "EUR", rates{CODE: per-EUR}, source}`; 503 if none fetched yet |
| POST | /xml/xsd-validate | `{xml, xsd}` → `{valid, errors[]}` |
| GET | /health/live, /health/ready | readiness checks PG, Redis, disk |

## Jobs
| Method | Path | Notes |
|---|---|---|
| GET | /quota | `{limit, remaining, max_upload_mb, max_files_per_job, retention_minutes, ocr_max_pages, plan, plan_name}` for the caller (plan-aware) |
| POST | /jobs | multipart: `tool`, `options` (JSON string), `files` (1..n). 201 → `{job, retrieval_token}`. 400 validation or malware found, 429 quota/rate, 503 busy/storage, or the malware scanner is down and set to block |
| POST | /jobs/url | JSON `{tool, url, options}` for tools with `input: "url"` (Web page to PDF). Verified account; 10/hour. The API fetches the page (SSRF guard) and queues the bundle; the URL is not stored. 201 → `{job, retrieval_token, fetched{resources, skipped}}`. `POST /jobs` returns 404 for these tools |
| GET | /jobs/{id} | Owner session or `X-Retrieval-Token` header; otherwise 404 |
| POST | /jobs/{id}/cancel | Same auth |
| DELETE | /jobs/{id} | Delete a finished job's files now |
| GET | /jobs/{id}/files/{file_id} | Download; owner or `?t=<token>`; 410 when expired |
| GET | /me/jobs | Signed-in history |

## Auth (`/auth`)
`GET /csrf`, `POST /register {email,password,display_name?,accept_terms,birth_date}` (403 under 18; the date is not stored) (always 202, no enumeration), `POST /resend-code {email}`, `POST /verify-email {email,code}`, `POST /login`, `POST /logout`, `POST /magic-link {email}`, `POST /magic-link/consume {token}`, `POST /password-reset {email}`, `POST /password-reset/confirm {token,password}`, `GET|PATCH /me`, `POST /change-password`, `GET /sessions`, `DELETE /sessions/{id}`, `GET /export`, `POST /delete-code`, `POST /delete-account {password|code}`. Two-factor (`/auth/mfa`): `GET /status`, `POST /setup {password}`, `POST /enable {code}`, `POST /disable {password,code}`, `POST /recovery-codes {code}`, `POST /verify {code}` (a TOTP or a recovery code). When two-factor is on, `/login` and `/magic-link/consume` return `{mfa_required: true}` and set a 5-minute challenge cookie.

## Admin (`/admin`, permission in brackets)
`GET /overview` [dashboard.view] · `GET /jobs?state=` [jobs.view] · `POST /jobs/{id}/cancel` [jobs.manage] · `GET /users?q=` [users.view] · `PATCH /users/{id} {status?, roles?}` [users.manage; roles super admin only] · `GET /roles` · `GET /tools`, `PATCH /tools/{slug}`, `PATCH /categories/{slug}` [catalogue.manage] · `GET|PUT /settings/{limits|registration|privacy|analytics|branding}` [settings.view + per-key permission; custom script: super admin + `X-Confirm: custom-tracking-script`] · `GET /audit` [audit.view] · `GET|PATCH /privacy-requests` [privacy.manage] · `GET /consent-stats` [analytics.manage] · `PUT /pages/{slug}`, `GET|POST|DELETE /faqs`, `GET|POST|DELETE /announcements` [content.manage] · `POST /cleanup/run` [super admin].

Admin endpoints answer 403 `{code: "mfa_setup_required" | "mfa_required"}` until two-factor is on and the session passed it.

`GET /permissions`, `GET /roles` [users.view] · `POST|PATCH|DELETE /roles` [super admin] · `GET /users/{id}/sessions`, `DELETE /users/{id}/sessions[/{sid}]` [security.manage] · `POST /users/{id}/mfa/reset` [super admin] · `GET|POST|DELETE /ip-rules` [security.manage] · `GET|PUT /settings/{notifications|security}` [email.manage / security.manage].

`/admin/system`: `GET /worker`, `GET /cache`, `GET /logs?level=&q=`, `GET /db` [system.view] · `POST /cache/clear`, `POST /quota/reset` [system.manage].

`GET /email/smtp` [email.manage] · `PUT /email/smtp` [super admin] · `POST /email/test`, `POST /notifications/test`, `GET|PUT|DELETE /email/templates[/{key}]`, `POST /email/templates/{key}/preview` [email.manage] · `GET|PUT /seo`, `DELETE /seo?path=` [seo.manage].

## API keys (jobs API)
Personal keys let a verified account call the jobs API from its own programs. Guide for users: `/developers`.

- Send `Authorization: Bearer kc_…`. Such requests are identified by the key only (cookies are ignored), skip the CSRF check, and are accepted **only** on `/jobs…`, `/quota`, `/me/jobs`, `/catalogue`, `/tools/…`, `/fx`, `/workflows…` and `/me/workflows` (list only: creating, changing and deleting saved workflows with a key returns 403); anything else returns 403.
- API jobs have their own daily count (`quota_usage.subject_type = "api"`), limit `api_daily_jobs`: Free = `limits.api_daily_jobs` (default 20), plans = their own (Pro 500). 0 = no API access (403). Rate limit per key: 60 new jobs a minute (web pages 10 an hour). Kill switch: setting `api.enabled`.
- 401 for a missing/wrong/revoked key or an inactive account (`WWW-Authenticate: Bearer`).

| Method | Path | Notes |
|---|---|---|
| GET | /account/api-keys | Session only. `{keys[{id,name,prefix,created_at,last_used_at,revoked_at,jobs_today}], enabled, api_limit, api_remaining, max_keys}` |
| POST | /account/api-keys | Session only, verified. `{name}` → 201 `{key, api_key}`; the key is returned once. Max 5 active keys; 10 creations an hour; emails the owner |
| DELETE | /account/api-keys/{id} | Revoke (immediate) |

## Workflows
A workflow is a chain of job tools run as **one job** (`tool` = `"workflow"`). Steps are `[{"tool": slug, "options": {...}}]`, checked like a single tool's options plus: the tool must be allowed in workflows (`registry.WORKFLOW_IO`; not insert pages or web page to PDF), each step must accept what the previous one makes, the watermark must be text, and the number of steps follows the plan. In the worker, "each" tools run once per file and "all" tools (merge, images to PDF, ZIP) once with all files; split/PDF-to-images ZIPs are unpacked for the next step; files from an archive are re-checked like uploads and those the next step can't use are skipped with a note. Several final files come back as `workflow-results.zip`. Time limit: `workflow_timeout_seconds` (600 s).

Quota: a run counts **one job per file** when its first step is an "each" tool, otherwise one job (`quota_reservations.units`); a run that would go over today's limit is refused (429) before upload. Limits from setting `workflows`: free/paid max steps (3/10), batch files (1/20), saved workflows (0/50), `enabled`. With an API key, runs count against the API allowance and the job records the key (so webhooks fire).

**Checks with two branches** (paid plans by default; setting `workflows.free_conditions` / `paid_conditions`). Send `branch` (JSON) with the run, or with a saved workflow (`{"name", "steps", "branch"}`): `{"check": C, "yes": A, "no": A}`. `C` is `{"type": "words", "words": "invoice, overdue", "match": "any"|"all"}` (PDF or text file; case and spacing ignored; up to 20 words or phrases of 60 characters), `{"type": "size", "mb": 5}` (larger than; 0.01–1000) or `{"type": "pages", "pages": 10}` (more than; PDF). `A` is `{"steps": [...], "email": bool, "keep": bool}`: the steps run on the files that went that way; `email` sends the account's own address a note saying how many files went each way (no names, no content, not the words); `keep: false` (only without steps) leaves those files out. `steps` may be empty when there is a check. All tool steps together count towards the step limit, and saved-workflow passwords are numbered on through "If yes" then "If no". A run whose files are all left out returns `check-report.txt`. The job shows `options.branch` with the check's description only.

| Method | Path | Notes |
|---|---|---|
| POST | /workflows/run | Signed-in account with a verified email, or an API key (401 for visitors without an account, 403 unverified). Multipart: `steps` (JSON), `name`, optional `workflow_id` (own saved workflow: records `last_run_at`), `files`. 201 `{job, retrieval_token}`; then the usual `/jobs/{id}` endpoints. The job's `options` show only `{steps[{tool, tool_name}]}`; `progress` ("Step 2 of 3: …") while processing. Passwords are scrubbed from the job once it finishes |
| POST | /workflows/{id}/run | Verified (session or API key). Run a saved workflow: multipart `files`, optional `passwords` (JSON `{"<step number>": "<password>"}` for password options, e.g. Protect PDF). 404 for someone else's workflow |
| GET | /me/workflows | Verified. `{workflows[{id,name,steps,created_at,updated_at,last_run_at}], limits}` |
| POST | /me/workflows | Verified. `{name, steps}` → 201. 403 when the plan allows no (more) saved workflows. Password options are never stored |
| PUT | /me/workflows/{id} | Own only (404 otherwise) |
| DELETE | /me/workflows/{id} | 204 |

`GET /quota` also returns `workflows: {enabled, max_steps, batch_files, saved}`.

## Webhooks
For jobs created with an API key (`jobs.api_key_id` set), including workflow runs. Managed only from a browser session (`/account/webhooks…`; API keys get 403). Allowed per setting `api.webhooks_free` (default false) / `api.webhooks_paid` (default true), and only with API access. At most 3 endpoints.

- **URL:** https on 443 only, no credentials or fragment; every resolved address must be public (same guard as Web page to PDF), checked when added **and** at every delivery; connection pinned to the checked address; redirects not followed.
- **Delivery:** the worker inserts `webhook_deliveries` rows in the transaction that finishes the job (savepoint: never affects the result); each API process sends due rows every 5 s (`FOR UPDATE SKIP LOCKED`). 2xx within 10 s = delivered. Retries after 1 min, 5 min, 30 min, 2 h, 6 h (6 attempts). 20 deliveries in a row failing for good switch the endpoint off. Rows kept 7 days.
- **Message:** `POST` JSON `{delivery_id, event, job{id, tool, tool_name, state, error, note, outputs[{id,name,size,mime}], created_at, finished_at, expires_at}, sent_at}`; never a retrieval token or password. Headers `KC-Event`, `KC-Delivery`, `KC-Signature: t=<unix>,v1=<hex HMAC-SHA256(secret, "<t>." + body)>`. Secret `whsec_…`, shown once, stored AES-GCM encrypted.

| Method | Path | Notes |
|---|---|---|
| GET | /account/webhooks | `{endpoints[{id,url,created_at,enabled,disabled_reason,consecutive_failures,last_success_at}], deliveries[last 20], allowed, max_endpoints, events}` |
| POST | /account/webhooks | `{url}` → 201 `{secret, endpoint}` (secret shown once). 403 not allowed, 409 limit, 400 address refused. Audited |
| POST | /account/webhooks/{id}/test | Sends a signed `ping` now; returns the delivery |
| POST | /account/webhooks/{id}/secret | New secret (shown once); the old one stops working. Audited |
| PATCH | /account/webhooks/{id} | `{enabled}`; switching on resets the failure count |
| DELETE | /account/webhooks/{id} | 204, deliveries deleted with it. Audited |

## Email automation
A paid account connects **one mailbox** and adds **rules**; each rule runs one of the user's saved workflows on matching emails. Managed only from a browser session (`/account/mail…`; API keys get 403). Allowed per setting `mail.free` (default false) / `mail.paid` (default true), and only with saved workflows. Code: `services/mail_automation.py`, `api/mail.py`; tables `mail_connections`, `mail_rules`, `mail_runs` (migration 0011).

- **Mailbox:** IMAP over TLS on port 993 only, certificate checked for the host name. The host must resolve only to public addresses (same guard as Web page to PDF) and the connection is pinned to the checked address. The details are tested by logging in before they are saved. The app password is stored AES-GCM encrypted (purpose `mail-password`) and never returned. The folder is opened read-only (`EXAMINE`; only `BODY.PEEK` fetches), so nothing is marked, moved or deleted.
- **Reading:** the API (the worker has no internet) checks due mailboxes every 30 s, one process at a time (Redis lock `kc:mail:lock`); each mailbox every `mail.check_minutes`. Only UIDs above `last_uid` are looked at; connecting, switching back on, a changed `UIDVALIDITY` or having no active rules sets it to the newest message, so older mail is never processed. Per new email only From/Subject/Date are fetched; the whole message only when a rule matches and it is at most `mail.max_message_mb`. Up to `mail.max_per_check` emails per check.
- **Rules:** sender words and subject words (comma-separated, any one matches, case ignored; both empty = every email); source `attachments` (those the workflow's first step takes) or `email` (the email as a `.txt`, or `.html` when the first step takes only HTML). Workflows with a password step are refused. Every matching rule runs, through the normal upload path (type checks, malware scan, daily website job limit).
- **Results:** a run is `queued` until its job finishes, then `done`/`failed`; `skipped` when no attachment fits. With `send_results` the account's own address gets the `mail_rule_finished` email with the results attached when they total at most `mail.attach_max_mb`; failures are always emailed. Three refused logins in a row (or 100 failed checks) switch the mailbox off and send `mail_stopped`. Activity rows are kept 7 days.

| Method | Path | Notes |
|---|---|---|
| GET | /account/mail | `{allowed, connection{host,username,folder,enabled,disabled_reason,last_checked_at,last_ok_at,last_error,...}, rules[...,problem], runs[last 30], workflows[{id,name,problems{attachments,email}}], limits}` |
| PUT | /account/mail/connection | `{host, username, password, folder}`; logs in to check first, then saves. Password may be left out to keep the saved one if host and user name are unchanged. 10 an hour. Audited |
| PATCH | /account/mail/connection | `{enabled}`; switching on resets failures and starts from the newest email |
| POST | /account/mail/connection/check | Check within a minute |
| DELETE | /account/mail/connection | 204; the app password is deleted. Audited |
| POST | /account/mail/rules | `{name, from_contains, subject_contains, source, workflow_id, send_results, enabled}` → 201. 409 at `mail.max_rules` |
| PUT / DELETE | /account/mail/rules/{id} | Change or delete a rule |

## Admin system: usage
| Method | Path | Notes |
|---|---|---|
| GET | /admin/system/usage?days=1..90 | [system.view] `{per_day[{day,jobs,api,failed}], tools[{tool,jobs,failed,api,failure_rate}], malware{configured,reachable,version,enabled,scanned,clean,errors,blocked}}` |

## Plans
| Method | Path | Notes |
|---|---|---|
| GET | /plans | Public plan list `{free, plans, instructions, online_payment:false, tax:{gst, rate, inclusive}}`; 404 while the pricing page is off |
| GET | /me/plan | Signed in: `{entitlements, remaining_today, grants, requests, invoices, pricing_page_enabled}` |
| GET | /me/invoices/{id}/pdf | Own invoice or receipt as a PDF |
| POST | /plans/requests | Verified user: `{plan, period: month\|year, message?, bill?: {name, state, gstin, address}}` (state = GST state code, required when GST-registered); one open request per user (409); 5/day; 404 while pricing is off |
| POST | /plans/requests/{id}/cancel | Own open request |

`/admin/plans` [plans.manage]: `GET ""`, `PUT /{slug}` (name, description, prices in paise, limits, features, active) · `GET /requests?status=open|all`, `POST /requests/{id}/decline` · `GET /grants?q=email`, `POST /grants` `{email, plan, period: month|year|custom, days?, amount_paise?, reference?, notify_user, invoice?, bill?}`, `POST /grants/{id}/revoke` `{reason}`, `POST /grants/{id}/invoice` `{amount_paise?, bill?}` · `GET /invoices?q=number-or-email`, `GET /invoices/{id}/pdf`, `POST /invoices/{id}/cancel` `{reason}`. Settings key `tax` (GST details, `invoice_prefix`) via `/admin/settings/tax`. Settings key `plans` (`pricing_page_enabled`, `request_instructions`) via `/admin/settings/plans`.
