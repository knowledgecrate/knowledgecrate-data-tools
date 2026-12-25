# Database Schema

Database `knowledgecrate` (owner role `kc_app`). Umami uses a separate database `umami` with its own role. Migrations: `backend/alembic/versions` (`0001` schema, `0002` RBAC seed, `0003` two-factor and admin features). All timestamps are `timestamptz` (UTC). No file contents are stored.

| Table | Purpose | Key columns / constraints |
|---|---|---|
| users | Accounts | `email_normalized` unique; `password_hash` (Argon2id); `status` enum PENDING/ACTIVE/DISABLED/DELETED; `is_super_admin`; `mfa_secret_enc` (AES-GCM), `mfa_enabled_at`, `mfa_last_step` |
| mfa_recovery_codes | Two-factor recovery codes | `code_hash` (HMAC), `used_at` |
| mfa_challenges | Pending second-factor sign-ins | `token_hash`, `attempts` (max 5), 5 min expiry |
| user_sessions | Login sessions | `token_hash` unique (HMAC-SHA256 of cookie); `expires_at`, `revoked_at`; ip_hash, user_agent; `mfa_verified_at` |
| oauth_accounts | Future Google OAuth | unique (provider, provider_subject) |
| otp_codes | 6-digit codes | `code_hash`, `attempts` (max 5), `expires_at` (10 min), `consumed_at`; purpose enum |
| magic_links / password_reset_tokens | Single-use links | `token_hash` unique, 15 / 30 min expiry |
| anonymous_sessions | Guest identity for job ownership | `token_hash` unique, 24 h |
| admin_roles / admin_permissions / role_permissions / user_roles | RBAC | seeded: admin, editor, support, auditor (`is_builtin`); 18 permissions (`plans.manage`, migration 0005); custom roles allowed |
| jobs | Job metadata (source of truth) | `state` enum (9 states); `retrieval_token_hash`; `options` JSONB (secrets scrubbed after processing); `result_note` (shown with a completed result, e.g. target size reached; never file names) (migration 0004); `priority` (paid plan → `jobs_priority` queue, migration 0005); `api_key_id` (job created with an API key, SET NULL, migration 0006); indexes (state, expires_at), (user_id, created_at) |
| plans | Paid plans (Free = site-wide limits, not a row) | `slug` unique; `price_month_paise` / `price_year_paise` (INR, nullable = not sold); `limits` JSONB (daily_jobs, max_upload_mb, max_files_per_job, retention_minutes, ocr_max_pages, priority, api_daily_jobs (0006)); `features` JSONB; `active` (migration 0005, seeds Pro) |
| plan_grants | Prepaid passes | `user_id` (SET NULL on account deletion: payment record kept anonymised), `plan_id`, `starts_at` < `ends_at` (check), `period`, `source` (manual), `amount_paise`, `reference`, `granted_by`, `revoked_at/by/reason`, `reminded_at`, `expired_notified_at`; index (user_id, ends_at) |
| api_keys | Personal keys for the jobs API (migration 0006) | `user_id` (CASCADE), `name`, `prefix` (first 11 characters, for display), `token_hash` unique (HMAC; the key is shown once), `last_used_at`, `revoked_at` |
| malware_scan_results | One row per scanned upload (migration 0001; used from 2026-12-16) | `job_file_id` (CASCADE), `scanner` clamav, `verdict` clean/error (infected uploads are refused; recorded in audit_logs `upload.malware_blocked`), `details` |
| plan_requests | "Request Pro" while there is no checkout | `user_id` (CASCADE), `plan_id`, `period`, `message` ≤ 500, `status` open/granted/declined/cancelled |
| job_files | Input/output file metadata | `storage_path` (relative, random name), sanitised `original_name`, `sha256`, `lease_until`, `deleted_at` |
| job_events | State transition log | from/to state, message |
| malware_scan_results | Reserved for an AV scanner | — |
| quota_usage | Daily counters | unique (subject_type, subject_key, day); subject_type user/anon/ip (ip = HMAC hash) |
| quota_reservations | Per-job hold/commit/release | unique job_id; `units` = jobs counted (workflow batches: one per file; migration 0007) |
| webhook_endpoints | Where to send events for API jobs (migration 0008) | `user_id` (CASCADE), `url`, `secret_enc` (AES-GCM), `disabled_at`, `disabled_reason`, `consecutive_failures`, `last_success_at` |
| webhook_deliveries | One event for one endpoint, retried (0008) | `endpoint_id` (CASCADE), `job_id` (no FK), `event`, `payload` JSONB, `status` pending/sent/failed/skipped, `attempts`, `next_attempt_at` (indexed with status), `last_status_code`, `last_error`; deleted after 7 days |
| workflows | Saved chains of tools (migration 0007) | `user_id` (CASCADE), `name`, `steps` JSONB `[{tool, options}]` without passwords, `last_run_at`. `jobs.progress` (0007): current workflow step |
| tool_categories / tools | Admin overlay on the code registry | visibility, popular, sort_order, display copy |
| app_settings | JSONB key/value: limits, analytics, privacy, branding, registration, smtp (password encrypted), notifications, security | updated_by |
| content_pages, faqs, announcements, seo_metadata, email_templates | CMS | — |
| audit_logs | Security and admin audit trail | action, actor, target, ip_hash, details JSONB |
| ip_rules | Block/allow list | `cidr` or `ip_hash` (check constraint), action (block/allow), reason, expires_at, created_by; enforced by API middleware |
| consent_records | Proof of cookie consent | random consent_id, choices JSONB, policy_version, source |
| data_requests | Privacy and grievance requests | kind, status, details |

## Retention (enforced by `kc.cleanup`)
Files: inputs at end of processing; outputs at `expires_at` (default 60 min). When files go, the job row forgets file names, checksums, typed options and messages (`services/jobs.forget`); expired guest job rows: 30 days. Account job history: 180 days. OTPs, links and reset tokens: 1 day after expiry. Sessions: 30 days after expiry. Anonymous sessions: 31 days after expiry. Audit logs and consent records: kept (prune per your retention policy).
