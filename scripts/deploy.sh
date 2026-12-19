#!/usr/bin/env bash
# Put the committed code live, but only code that passed the automatic checks (scripts/ci.sh).
#
#   scripts/deploy.sh          check (or reuse the pass), back up if the database changes,
#                              publish the source, rebuild, verify
#   scripts/deploy.sh --smoke  also run the full smoke test afterwards (uses up the guest daily
#                              limit for this server's own address; see docs/TESTING.md)
set -euo pipefail
cd "$(dirname "$0")/.."
STATE=${KC_CI_DIR:-/var/lib/knowledgecrate/ci}
BASE=${KC_BASE_URL:-https://knowledgecrate.in}
SMOKE=0; [ "${1:-}" = "--smoke" ] && SMOKE=1

if [ -n "$(git status --porcelain)" ]; then
  echo "Not deploying: there are uncommitted or untracked files. Commit them first, so what goes live is what was tested:"
  git status --short; exit 1
fi
short=$(git rev-parse --short HEAD)

echo "1/5 Automatic checks for $short"
scripts/ci.sh || { echo "Not deploying: the checks failed (details: /var/log/knowledgecrate/tests.log)."; exit 1; }

echo "2/5 Backup before a database change"
deployed=$(cat "$STATE/deployed" 2>/dev/null || true)
if [ -n "$deployed" ] && git cat-file -e "$deployed^{commit}" 2>/dev/null \
   && git diff --quiet "$deployed" HEAD -- backend/alembic/versions; then
  echo "   no database change since ${deployed:0:7}: skipped"
else
  scripts/backup.sh
fi

echo "3/5 Publish the matching source code (AGPL-3.0)"
# Before the site changes, so visitors can always get the code that is running.
if [ "${KC_SKIP_PUBLISH:-0}" = 1 ]; then
  echo "   SKIPPED: run scripts/publish-source.sh --upload as soon as possible"
else
  scripts/publish-source.sh --upload || { echo "Not deploying: the source code wasn't published (see above). In an emergency: KC_SKIP_PUBLISH=1 scripts/deploy.sh"; exit 1; }
fi

echo "4/5 Rebuild and restart"
profiles=()
docker compose ps --services --status running | grep -qx umami && profiles=(--profile analytics)
docker compose "${profiles[@]}" up -d --build

echo "5/5 Verify"
for i in $(seq 1 60); do
  bad=$(docker compose ps --format '{{.Service}} {{.Health}}' | awk '$2 != "" && $2 != "healthy"')
  [ -z "$bad" ] && break
  [ "$i" = 60 ] && { echo "Containers not healthy after 3 minutes:"; echo "$bad"; exit 1; }
  sleep 3
done
fail=0
chk() { if eval "$2"; then echo "   ok      $1"; else echo "   FAILED  $1"; fail=1; fi; }
chk "home page" '[ "$(curl -s -o /dev/null -w %{http_code} "$BASE/")" = 200 ]'
chk "api ready" '[ "$(curl -s -o /dev/null -w %{http_code} "$BASE/api/v1/health/ready")" = 200 ]'
chk "tool catalogue" 'curl -s "$BASE/api/v1/catalogue" | grep -q merge-pdf'
[ "$fail" = 0 ] || { echo "Deployed $short, but the checks above failed: look now (docs/TROUBLESHOOTING.md)."; exit 1; }
git rev-parse HEAD >"$STATE/deployed"
[ "$SMOKE" = 1 ] && scripts/smoke-test.sh "$BASE"
echo "Live: $short"
