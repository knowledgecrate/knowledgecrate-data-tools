#!/usr/bin/env bash
# Run backend tests in the worker-based test image against the Compose PostgreSQL/Redis.
# Uses a separate kc_test database and Redis DB 15. Never touches production data.
# KC_SRC: test the code in another folder (scripts/ci.sh passes a clean copy of the commit).
# Only one run at a time uses kc_test: a second run waits for the first.
set -euo pipefail
cd "$(dirname "$0")/.."
SRC=$(cd "${KC_SRC:-.}" && pwd)
exec 8>/var/lock/knowledgecrate-testdb.lock
flock -n 8 || { echo "waiting for another test run to finish..." >&2; flock 8; }
S=/etc/knowledgecrate/secrets
docker compose up -d postgres redis >/dev/null
docker compose exec -T postgres psql -U postgres -tAc "SELECT 1 FROM pg_database WHERE datname='kc_test'" | grep -q 1 \
  || docker compose exec -T postgres psql -U postgres -c "CREATE DATABASE kc_test OWNER kc_app" >/dev/null
docker build -q --target test -t knowledgecrate/test:local "$SRC/backend" >/dev/null
docker run --rm --network knowledgecrate_processing \
  --read-only --tmpfs /tmp:size=512m --cap-drop ALL --security-opt no-new-privileges --memory 2g \
  -e KC_TEST_DATABASE_URL="postgresql+psycopg://kc_app:$(cat $S/kc_db_password)@postgres:5432/kc_test" \
  -e KC_TEST_REDIS_URL="redis://:$(cat $S/redis_password)@redis:6379/15" \
  -e KC_SECRET_KEY="test-secret-key-0123456789abcdef0123456789" \
  -e KC_TRUSTED_PROXIES="" -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$SRC/frontend/src/catalogue.json:/frontend/src/catalogue.json:ro" \
  -v "$SRC/frontend/src/seo-pages.json:/frontend/src/seo-pages.json:ro" \
  -v "$SRC/frontend/src/content:/frontend/src/content:ro" \
  knowledgecrate/test:local pytest -q -p no:cacheprovider "$@"
