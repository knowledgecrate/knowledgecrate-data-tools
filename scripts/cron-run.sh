#!/usr/bin/env bash
# Run one maintenance task from cron: never two at once, output logged, result recorded for
# Admin → System → Scheduled tasks (and an admin email on failure, if notifications are on).
# Usage: scripts/cron-run.sh <task-name> <command> [args...]
set -uo pipefail
cd "$(dirname "$0")/.."
name=$1; shift
[[ "$name" =~ ^[a-z_]+$ ]] || { echo "bad task name" >&2; exit 2; }
LOG_DIR=${KC_LOG_DIR:-/var/log/knowledgecrate}
mkdir -p "$LOG_DIR"; chmod 750 "$LOG_DIR"
log="$LOG_DIR/$name.log"
exec 9>"/var/lock/knowledgecrate-$name.lock"
if ! flock -n 9; then echo "== $(date -u +%FT%TZ) $name skipped: previous run still going" >>"$log"; exit 0; fi
start=$(date +%s)
out=$("$@" 2>&1); rc=$?
dur=$(( $(date +%s) - start ))
{ echo "== $(date -u +%FT%TZ) $name exit=$rc ${dur}s"; printf '%s\n' "$out"; } >>"$log"
status=ok; [ "$rc" -eq 0 ] || status=failed
if ! printf '%s\n' "$out" | tail -n 5 | docker compose exec -T api python -m app.cli record-task \
      --name "$name" --status "$status" --duration "$dur" >>"$log" 2>&1; then
  echo "   could not record the result (is the api container up?)" >>"$log"
fi
exit "$rc"
