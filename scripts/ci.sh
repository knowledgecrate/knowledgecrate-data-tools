#!/usr/bin/env bash
# Automatic checks: everything that must pass before code goes live. Tests a clean copy of the
# last commit (never half-edited files), so a pass belongs to exactly that commit.
#
#   scripts/ci.sh               check the last commit now (reuses an earlier pass of the same code)
#   scripts/ci.sh --background  start the check and return at once (the git post-commit hook does this)
#   scripts/ci.sh --status      show the latest result
#   scripts/ci.sh --passed      exit 0 only if the last commit has passed
#
# Results: /var/lib/knowledgecrate/ci, log: /var/log/knowledgecrate/tests.log, and
# Admin → System → Scheduled tasks ("Automatic tests"; admins get an email when it fails).
set -uo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"
STATE=${KC_CI_DIR:-/var/lib/knowledgecrate/ci}
LOG_DIR=${KC_LOG_DIR:-/var/log/knowledgecrate}
LOG=$LOG_DIR/tests.log
NODE_IMAGE=node:22.12-bookworm-slim
mkdir -p "$STATE/passed" "$LOG_DIR"
chmod 750 "$LOG_DIR"

tree_of() { git rev-parse 'HEAD^{tree}'; }
passed() { [ -e "$STATE/passed/$(tree_of)" ]; }

case "${1:-}" in
  --status)
    if [ -f "$STATE/last" ]; then cat "$STATE/last"; else echo "No check has run yet."; fi
    if passed; then echo "Last commit ($(git rev-parse --short HEAD)): passed"; else echo "Last commit ($(git rev-parse --short HEAD)): not passed yet"; fi
    exit 0 ;;
  --passed) passed; exit $? ;;
  --background)
    setsid nohup "$0" >/dev/null 2>&1 < /dev/null &
    echo "Automatic checks started for $(git rev-parse --short HEAD) (result: scripts/ci.sh --status)."
    exit 0 ;;
  "") ;;
  *) echo "usage: scripts/ci.sh [--background|--status|--passed]" >&2; exit 2 ;;
esac

# One check at a time; a commit made while one runs is checked next.
exec 9>/var/lock/knowledgecrate-ci.lock
flock -n 9 || { echo "Another check is running; waiting for it..."; flock 9; }

commit=$(git rev-parse HEAD); short=${commit:0:7}; tree=$(tree_of)
if [ -e "$STATE/passed/$tree" ]; then echo "$short already passed."; exit 0; fi

work=$(mktemp -d "$STATE/work.XXXXXX")
trap 'rm -rf "$work"' EXIT
git archive HEAD | tar -x -C "$work"
start=$(date +%s)
failed=""
summary=""

log() { printf '%s\n' "$*" | tee -a "$LOG"; }
step() {  # step "<name>" command... : run one check, keep its output in the log
  local name=$1; shift
  [ -n "$failed" ] && return 0
  local t0=$(date +%s) out rc
  out=$("$@" 2>&1); rc=$?
  printf '%s\n' "$out" >>"$LOG"
  if [ "$rc" -eq 0 ]; then
    log "   ok      $name ($(( $(date +%s) - t0 ))s)"; summary+="ok: $name"$'\n'
  else
    log "   FAILED  $name (exit $rc)"; printf '%s\n' "$out" | tail -n 25
    failed=$name; summary+="FAILED: $name"$'\n'"$(printf '%s\n' "$out" | tail -n 4)"$'\n'
  fi
}
in_node() { docker run --rm -v "$work/frontend":/src -v "$ROOT/frontend/node_modules":/src/node_modules -w /src "$NODE_IMAGE" "$@"; }

log "== $(date -u +%FT%TZ) checking $short: $(git log -1 --format=%s HEAD)"
step "Shell scripts" bash -c 'cd "$1" && for f in scripts/*.sh scripts/load-test/*.sh .githooks/*; do [ -f "$f" ] || continue; bash -n "$f" || exit 1; done' _ "$work"
step "Compose file" docker compose --project-directory "$ROOT" -f "$work/docker-compose.yml" --profile analytics config -q
step "Backend tests (real database and file tools)" env KC_SRC="$work" "$ROOT/scripts/test-backend.sh"
step "Frontend tests" in_node npx vitest run
step "Frontend build (types, bundle, page titles)" in_node npm run build --silent

dur=$(( $(date +%s) - start ))
if [ -z "$failed" ] && [ "$(tree_of)" != "$tree" ]; then
  log "   note: a newer commit arrived meanwhile; it is checked next."
fi
status=passed; [ -n "$failed" ] && status=failed
log "== $short $status in ${dur}s"
{ echo "Commit:   $short $(git log -1 --format=%s "$commit")"
  echo "Result:   $status${failed:+ at: $failed}"
  echo "Finished: $(date -u +%FT%TZ) (${dur}s)"; } >"$STATE/last"
if [ -z "$failed" ]; then
  touch "$STATE/passed/$tree"
  ls -1t "$STATE/passed" | tail -n +51 | sed "s#^#$STATE/passed/#" | xargs -r rm -f
fi

# Show the result to admins (skipped quietly when the site is down).
astatus=ok; [ -n "$failed" ] && astatus=failed
printf 'Commit %s\n%s' "$short" "$summary" | docker compose exec -T api python -m app.cli record-task \
  --name tests --status "$astatus" --duration "$dur" >>"$LOG" 2>&1 || echo "   (result not shown in Admin: api not reachable)" >>"$LOG"

[ -z "$failed" ]
