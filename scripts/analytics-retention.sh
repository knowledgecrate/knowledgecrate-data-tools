#!/usr/bin/env bash
# Delete Umami analytics data older than ANALYTICS_RETENTION_MONTHS (default 13).
# Umami has no built-in retention. Run monthly from cron (docs/ANALYTICS.md).
set -euo pipefail
cd "$(dirname "$0")/.."
M=${ANALYTICS_RETENTION_MONTHS:-13}
[[ "$M" =~ ^[0-9]+$ ]] || { echo "invalid months"; exit 1; }
docker compose exec -T postgres psql -U postgres -d umami -v ON_ERROR_STOP=1 -q <<SQL
BEGIN;
DELETE FROM event_data   WHERE created_at < now() - interval '$M months';
DELETE FROM session_data WHERE created_at < now() - interval '$M months';
DELETE FROM website_event WHERE created_at < now() - interval '$M months';
DELETE FROM session s WHERE s.created_at < now() - interval '$M months'
  AND NOT EXISTS (SELECT 1 FROM website_event e WHERE e.session_id = s.session_id);
COMMIT;
SQL
echo "analytics retention applied: ${M} months"
