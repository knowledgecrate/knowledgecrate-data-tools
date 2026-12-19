# Security

## Threat model (summary)
Untrusted users upload hostile files (malformed PDFs/Office docs, decompression bombs, path-traversal archives, XXE), try to read other users' results, abuse quotas, brute-force accounts, or inject script through the admin panel.

## Controls
| Area | Control | Where |
|---|---|---|
| Upload validation | Content sniffing (magic bytes, ZIP/OOXML/ODF structure), extension allow-list per tool, size caps, PDF page cap, Pillow `MAX_IMAGE_PIXELS`, ZIP entry/size/ratio/path/encryption checks | `services/validation.py` |
| Storage | Random names, paths resolved and confined to the storage root, 0640/0750 perms, display names sanitised | `services/storage.py`, `security.sanitize_filename` |
| Processing isolation | Non-root uid 10001, read-only rootfs, `cap_drop: ALL`, `no-new-privileges`, internal network without egress, memory/CPU/pids limits, rlimits + timeouts + killpg | `docker-compose.yml`, `worker/sandbox.py` |
| Ghostscript | `-dSAFER`, files referenced by basename in the job dir | `processors.pdf_compress` |
| LibreOffice | Throwaway `-env:UserInstallation` profile per job, headless, `--norestore`, no network | `processors.office_to_pdf` |
| XML | No DTD, no entity resolution, no network, custom resolver rejects all external refs; DOCTYPE/ENTITY rejected outright (server and browser) | `services/xmlsafe.py`, `frontend/src/lib/xml.ts` |
| Spreadsheet output | Formula-injection neutralisation in CSV/XLSX output | `processors._xl_safe`, `lib/csv.ts` |
| Download authorisation | Owner session, or 256-bit retrieval token compared in constant time; 404 for everything else; `Content-Disposition: attachment`, `nosniff`, `no-store` | `api/jobs.py` |
| Auth | Argon2id (t=3, m=64 MiB), password policy, keyed-hash storage for all tokens/OTPs, single use, OTP 5 attempts / 10 min / 60 s resend cooldown, sessions revocable, password reset revokes all sessions | `api/auth.py`, `security.py` |
| Enumeration | Register, resend, magic link and reset always return the same generic 202 | `api/auth.py` |
| CSRF | Double-submit cookie + header on all unsafe methods; Origin check | `deps.check_csrf` |
| Rate limits | nginx `limit_req` + Redis per-IP buckets (auth buckets fail closed) | `services/ratelimit.py` |
| Client IP | Forwarded headers only from configured trusted proxies; CF header only via nginx `real_ip` from `KC_REAL_IP_FROM` | `security.client_ip`, nginx template |
| Browser | CSP without `unsafe-inline` scripts or styles, frame-ancestors none, COOP, Referrer-Policy, Permissions-Policy, HSTS | nginx template |
| Admin | Server-side RBAC on every endpoint, mandatory TOTP two-factor for admin roles, super-admin-only role edits and custom script, optional admin IP allow list, audit log, admins never see file names | `api/admin*.py`, `deps.py` |
| Two-factor | RFC 6238 TOTP, ±1 step, replay protection, 10 HMAC-hashed single-use recovery codes, 5 attempts per challenge + per-IP/per-account limits; secret encrypted with AES-256-GCM (HKDF from `KC_SECRET_KEY`) | `api/mfa.py`, `services/totp.py`, `services/crypto.py` |
| IP rules | Block/allow by CIDR or hashed IP, enforced in API middleware, lock-out prevention, fail-open if the DB is unavailable | `services/iprules.py` |
| Secrets | Files under `/etc/knowledgecrate/secrets` (0400, per-service owner), Docker secrets mounts, never in env or Git | `scripts/init-secrets.sh` |
| Logs | nginx and uvicorn access logs omit query strings (tokens); admin log viewer redacts emails, IPs, tokens and codes; validation errors don't echo input; passwords scrubbed from job options after processing | — |

## Known limitations
Uploads are scanned with ClamAV, but no scanner catches everything. SMS/WebAuthn second factors are not offered (TOTP only). nginx serves plain HTTP on the host, so put a TLS proxy or tunnel in front of it. PyMuPDF and LibreOffice are large parsers: keep images rebuilt monthly for security fixes.

## Reporting
security@knowledgecrate.in
