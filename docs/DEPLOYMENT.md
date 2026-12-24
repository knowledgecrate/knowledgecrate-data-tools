# Deployment (common)

## First install
```bash
cd /opt/knowledgecrate
sudo ./scripts/init-secrets.sh                 # secrets + data dirs (idempotent)
cp .env.example .env && chmod 600 .env         # edit for staging or production
docker compose --profile analytics build
docker compose --profile analytics up -d       # migrate runs automatically before api/worker
docker compose exec -it api python -m app.cli create-superadmin --email you@example.com
```
Umami: the first install changes the default `admin/umami` password (see `ANALYTICS.md`). Then set the website ID in Admin → Settings → analytics.

## Updating
```bash
git pull                 # (once a remote exists)
./scripts/deploy.sh      # add --smoke for the full smoke test as well
```
`deploy.sh` refuses uncommitted or untracked files, then:
1. Runs the automatic checks (`scripts/ci.sh`) on a clean copy of the commit, or reuses an earlier pass of the same code. If any check fails, nothing changes.
2. Takes a backup when the commit changes database migrations since the last deploy.
3. Publishes the matching source code (`scripts/publish-source.sh --upload`). If that fails, nothing changes; `KC_SKIP_PUBLISH=1` skips it in an emergency.
4. Rebuilds and restarts (`docker compose up -d --build`, with the analytics profile if Umami is running).
5. Waits for healthy containers and checks the home page, `/api/v1/health/ready` and the catalogue.

Migrations run automatically through the `migrate` one-shot service.

## Automatic checks
Turn on once per clone: `git config core.hooksPath .githooks`. Every commit then starts `scripts/ci.sh` in the background:
- shell script syntax
- the Compose file
- all backend tests on a clean copy of the commit
- frontend tests
- a full frontend build: types, bundle and prerendered pages

`scripts/ci.sh --status` shows the latest result; the log is in `/var/log/knowledgecrate/tests.log`. Admin → System → Scheduled tasks shows it as "Automatic tests", and admins get an email when it fails (if notifications are on). A pass is stored per code version under `/var/lib/knowledgecrate/ci`, so `deploy.sh` doesn't repeat it. Only one test run uses `kc_test` at a time; a second waits.

## Dependencies
Python deps are pinned in `backend/requirements.lock` (full tree). To upgrade, edit `requirements.txt`, then regenerate:
```bash
docker run --rm -v "$PWD/backend/requirements.txt:/r.txt:ro" python:3.12-slim-bookworm \
  sh -c "pip install -q -r /r.txt && pip freeze" > /tmp/lock && (head -2 backend/requirements.lock; cat /tmp/lock) > backend/requirements.lock.new && mv backend/requirements.lock.new backend/requirements.lock
```
The worker also installs `backend/requirements-worker.lock` (ONNX Runtime and its dependencies, `pip install --no-deps`), and downloads the background-removal model `isnet-general-use.onnx` (176 MB, Apache-2.0, from the rembg releases) at build time, checked against its SHA-256 in `backend/Dockerfile`. A model change means a new checksum there.
Frontend deps are pinned in `package.json` + `package-lock.json`. Base images are pinned by tag (python 3.12-slim-bookworm, node 22.12, nginx-unprivileged 1.27.3, postgres 16.6, redis 7.4.1, umami 3.5.1).

## Configuration reference
`.env`: `KC_ENV`, `KC_PUBLIC_BASE_URL`, `KC_COOKIE_SECURE`, `KC_HTTP_BIND`, `KC_ANALYTICS_BIND`, `KC_REAL_IP_FROM`, `CSP_UPGRADE`, `CSP_EXTRA_SCRIPT_SRC`, `KC_SMTP_*`, `KC_MAIL_FROM`, `KC_MIN_FREE_DISK_MB`.
Runtime (Admin → Settings): limits (upload MB, files/job, retention, quotas, timeout, queue length), registration, privacy (policy version, grievance contact, GPC), analytics (Umami/GA4), branding.
