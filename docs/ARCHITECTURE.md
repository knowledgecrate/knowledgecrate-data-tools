# Architecture

```
 Internet ──► Cloudflare ──► cloudflared (host, owner-managed) ──► 127.0.0.1:8080
                                                                      │
 ┌─────────────────────────── Docker Compose ────────────────────────┼───────────────────┐
 │  edge network (172.30.0.0/24)                                      ▼                   │
 │   nginx :8080 ── static SPA (prerendered) ── /api/* ──► api (FastAPI, 2 uvicorn)       │
 │         :8081 ── Umami dashboard (LAN/localhost only)   │                              │
 │         /kc-insights.js, /api/kc-collect ──► umami      │                              │
 │                                                         ▼                              │
 │  data network (internal)        api ── postgres (knowledgecrate DB, umami DB)          │
 │                                     └─ redis (broker, rate limits)                     │
 │  processing network (internal)  worker (Celery, conc. 1, beat) ── postgres, redis      │
 │                                   └─ no internet, no route to api/nginx/umami          │
 │  /var/lib/knowledgecrate/storage (uploads/ outputs/ work/ tmp/), shared api ↔ worker    │
 └────────────────────────────────────────────────────────────────────────────────────────┘
```

## Request paths
- **Browser tools** (JSON, XML, text, dev, image dimensions): pure TypeScript in `frontend/src/lib`, no network.
- **API tool** (XSD validation): synchronous, in memory, hardened lxml, nothing stored.
- **Job tools**: `POST /api/v1/jobs` streams files to `uploads/<job>/<random>`, validates content (magic bytes + structure), validates options against the registry schema, reserves quota, sets state `QUEUED` and sends Celery task `kc.process_job`. The worker locks the row, sets `PROCESSING`, runs the processor in `work/<job>/`, moves outputs to `outputs/<job>/`, sets `COMPLETED` or `FAILED`, scrubs secrets from options and deletes the inputs. The browser polls `GET /jobs/{id}`; downloads need the owner session or the retrieval token.

## Job state machine
`CREATED → UPLOADING → VALIDATING → QUEUED → PROCESSING → COMPLETED | FAILED`; `CANCELLED` from any active state; `EXPIRED` from terminal states after retention. Illegal transitions raise (`services/jobs.py`). Every transition writes a `job_events` row.

## Durability
- PostgreSQL holds job truth. Celery uses `acks_late` + `reject_on_worker_lost`, so a crash redelivers the task; a job found in `PROCESSING` is retried (max 3 attempts).
- Redis has AOF on. If a broker message is lost anyway, `kc.reconcile` (every 2 min) re-sends `QUEUED` jobs that aren't in the broker queue.
- Cleanup (`kc.cleanup`, every 5 min) skips active jobs and any file with an unexpired `lease_until` (set while downloading).

## Resource controls
Container CPU, memory and pids limits (see `docker-compose.yml`). Celery: concurrency `KC_WORKER_CONCURRENCY` (2 on the 4-core host), prefetch 1, 300 s soft / 330 s hard limit, child recycled every 50 tasks or 1.5 GB. Subprocesses: argv lists only, minimal env, new session, RLIMIT_CPU/AS/FSIZE/NOFILE/CORE, killpg on timeout. Uploads: 50 MB/file, 200 MB/job, free-disk floor (default 5 GB), queue cap 25.
