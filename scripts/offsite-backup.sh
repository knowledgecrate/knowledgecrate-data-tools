#!/usr/bin/env bash
# Copy the nightly backups off this server, encrypted, with rclone (Docker image; nothing installed on the host).
# Configured by scripts/offsite-setup.sh. The remote "kc-offsite" must be an rclone *crypt* remote, so the
# storage provider only ever sees encrypted data (backups contain database dumps and secrets).
# Copies only (never deletes because a local folder disappeared); remote copies older than OFFSITE_KEEP_DAYS are pruned.
set -euo pipefail
cd "$(dirname "$0")/.."
BACKUP_DIR=${BACKUP_DIR:-/home/backups/knowledgecrate}
CONF_DIR=${OFFSITE_CONF_DIR:-/etc/knowledgecrate/rclone}
KEEP=${OFFSITE_KEEP_DAYS:-60}
IMAGE=rclone/rclone:1.68.2
[ -f "$CONF_DIR/rclone.conf" ] || { echo "off-site backup not configured: run scripts/offsite-setup.sh" >&2; exit 1; }
awk '/^\[kc-offsite\]/{f=1;next} /^\[/{f=0} f&&/^type *= *crypt/{ok=1} END{exit !ok}' "$CONF_DIR/rclone.conf" \
  || { echo "remote kc-offsite must be an encrypted (crypt) remote" >&2; exit 1; }
[[ "$KEEP" =~ ^[0-9]+$ ]] && [ "$KEEP" -ge 7 ] || { echo "OFFSITE_KEEP_DAYS must be 7 or more" >&2; exit 1; }
rc() { docker run --rm --network bridge -v "$CONF_DIR:/config/rclone" -v "$BACKUP_DIR:/data:ro" "$IMAGE" "$@"; }
if ! out=$(rc copy /data kc-offsite:knowledgecrate --exclude "*.partial/**" --stats-one-line --stats 0 2>&1); then
  printf '%s\n' "$out" | tail -n 5; echo "off-site copy FAILED" >&2; exit 1
fi
# every local backup must now be present and identical off-site (fails the task otherwise)
rc check /data kc-offsite:knowledgecrate --exclude "*.partial/**" --one-way 2>&1 | tail -n 1
# prune old off-site copies (a failure here is reported but does not fail the copy)
rc delete kc-offsite:knowledgecrate --min-age "${KEEP}d" 2>&1 | tail -n 2 || echo "warning: pruning old copies failed"
rc rmdirs kc-offsite:knowledgecrate --leave-root 2>&1 | tail -n 2 || true
echo "off-site copy ok ($(rc size kc-offsite:knowledgecrate 2>/dev/null | tr '\n' ' '))"
