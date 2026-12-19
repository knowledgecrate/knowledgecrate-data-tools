#!/usr/bin/env bash
# Install the maintenance schedule (/etc/cron.d/knowledgecrate) and log rotation. Run as root; safe to re-run.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
command -v flock >/dev/null || { echo "flock missing (util-linux)" >&2; exit 1; }
sed "s#@ROOT@#$ROOT#g" "$ROOT/deploy/cron/knowledgecrate" > /etc/cron.d/knowledgecrate.tmp
chmod 644 /etc/cron.d/knowledgecrate.tmp && mv /etc/cron.d/knowledgecrate.tmp /etc/cron.d/knowledgecrate
install -m 644 "$ROOT/deploy/cron/logrotate" /etc/logrotate.d/knowledgecrate
install -d -m 750 /var/log/knowledgecrate
chmod 755 "$ROOT/scripts/cron-run.sh" "$ROOT/scripts/backup.sh" "$ROOT/scripts/analytics-retention.sh" "$ROOT/scripts/offsite-backup.sh" "$ROOT/scripts/offsite-setup.sh"
logrotate --debug /etc/logrotate.d/knowledgecrate >/dev/null 2>&1 || { echo "logrotate config invalid" >&2; exit 1; }
echo "installed /etc/cron.d/knowledgecrate:"; grep -v '^#' /etc/cron.d/knowledgecrate | sed '/^$/d'
