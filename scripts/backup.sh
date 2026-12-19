#!/usr/bin/env bash
# Nightly backup: both PostgreSQL databases + configuration/secrets.
# Uploaded files are transient (≤60 min) and deliberately NOT backed up.
# A backup on the same disk is NOT disaster recovery: copy BACKUP_DIR off-host (docs/BACKUP_RESTORE.md).
set -euo pipefail
cd "$(dirname "$0")/.."
BACKUP_DIR=${BACKUP_DIR:-/home/backups/knowledgecrate}
KEEP_DAYS=${KEEP_DAYS:-14}
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
DEST="$BACKUP_DIR/$STAMP"
WORK="$DEST.partial"
umask 077
mkdir -p "$WORK"
# A failed run leaves no half-written backup behind, and never triggers the pruning below.
trap 'rm -rf "$WORK"' ERR
DBS=$(docker compose exec -T postgres psql -U postgres -Atc "SELECT datname FROM pg_database WHERE datname IN ('knowledgecrate','umami')")
grep -qx knowledgecrate <<<"$DBS" || { echo "database knowledgecrate not found" >&2; exit 1; }
for db in $DBS; do
  docker compose exec -T postgres pg_dump -U postgres -Fc --no-owner "$db" > "$WORK/$db.dump"
  # verify the archive is readable
  docker compose exec -T postgres pg_restore --list < "$WORK/$db.dump" > /dev/null
done
CONF=(etc/knowledgecrate); [ -f .env ] && CONF+=("${PWD#/}/.env")
tar -C / -czf "$WORK/config.tar.gz" "${CONF[@]}"
git rev-parse HEAD > "$WORK/git-revision.txt" 2>/dev/null || true
( cd "$WORK" && sha256sum ./* > SHA256SUMS )
mv "$WORK" "$DEST"
[[ "$KEEP_DAYS" =~ ^[0-9]+$ ]] && [ "$KEEP_DAYS" -ge 1 ] || { echo "invalid KEEP_DAYS" >&2; exit 1; }
find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -name "20??????T??????Z*" -mtime +"$KEEP_DAYS" -exec rm -rf {} +
echo "backup ok: $DEST ($(du -sh "$DEST" | cut -f1))"
