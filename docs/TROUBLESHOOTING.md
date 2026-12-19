# Troubleshooting

| Symptom | Check / fix |
|---|---|
| Container restarting | `docker compose ps`; `docker compose logs <svc> --tail 50` |
| nginx `host not found` | The upstream service is down. The Umami locations resolve lazily, but `api` must be healthy first |
| Worker `VersionMismatch` from kombu/redis | Rebuild from `requirements.lock`; never install unpinned deps |
| Jobs stuck in QUEUED | `docker compose logs worker`; queue length in the admin dashboard; the reconciler re-sends lost messages every 2 min |
| Jobs fail with "took too long" | 300 s limit. Large OCR or Office files; consider raising `job_timeout_seconds` (and Celery limits need a restart) |
| "Server storage is temporarily full" | Free space below `KC_MIN_FREE_DISK_MB`. Check `df -h /`, `docker system df`; prune old images |
| 429 on staging for everyone | All LAN clients share an IP; truncate `quota_usage` |
| Login works but the cookie isn't kept on staging | `KC_COOKIE_SECURE=false` is required over plain HTTP |
| No verification emails | SMTP not configured. API logs show `SMTP not configured` |
| CSRF check failed | The SPA fetches `/api/v1/auth/csrf` first. Clients behind a different Origin than `KC_PUBLIC_BASE_URL` are rejected |
| Umami not recording | Admin → Settings → analytics needs `umami_enabled` + website ID; the visitor must accept analytics; GPC/DNT disables it |
| Reset Umami admin password | It is in `/etc/knowledgecrate/secrets/umami_admin_password` |
