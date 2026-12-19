# Backup & Restore

## What is backed up
`scripts/backup.sh` (run as root): `pg_dump -Fc` of `knowledgecrate` and `umami` (each verified with `pg_restore --list`), plus `/etc/knowledgecrate` and `.env`, the Git revision and SHA256SUMS. Default retention is 14 days (`KEEP_DAYS`). It writes to `<stamp>.partial` and renames only when everything succeeded, so a failed run leaves nothing half-written and never prunes older backups. User files are deliberately excluded: they live at most 60 minutes.

## Schedule
`sudo scripts/install-cron.sh` installs `/etc/cron.d/knowledgecrate` (safe to re-run): backup daily at 21:00 UTC (02:30 IST), analytics retention monthly, unused Docker images removed weekly. Each run goes through `scripts/cron-run.sh`: one run at a time, output in `/var/log/knowledgecrate/<task>.log` (rotated weekly, 8 kept), and the result recorded so it appears in **Admin → System → Scheduled tasks**. A failure, or a backup with no success for 26 hours, emails the notification recipients (needs SMTP and notifications turned on in Admin → Email). Run a task by hand: `sudo scripts/cron-run.sh backup scripts/backup.sh`.

**A backup on the same disk is not disaster recovery.** Off-site copies:

1. `sudo scripts/offsite-setup.sh` (in a terminal). Choose S3-compatible storage (AWS S3, Cloudflare R2, Backblaze B2, Wasabi…: create a private bucket and an access key limited to it) or Google Drive (run the printed `rclone authorize` command on a computer with a browser; access is limited to files rclone creates).
2. It creates `/etc/knowledgecrate/rclone/rclone.conf` (root only) with an encrypted remote `kc-offsite`, prints two **encryption passwords**: store them in a password manager, not on this server; without them the off-site copies cannot be decrypted. Then it runs a first copy and enables the nightly copy at 21:40 UTC (`scripts/offsite-backup.sh`, shown in Admin → System → Scheduled tasks; a failure emails the notification recipients).
3. The copy never deletes off-site data because something vanished locally; off-site copies older than 60 days (`OFFSITE_KEEP_DAYS`) are pruned.

Restore from off-site (new server): install Docker, recreate `rclone.conf` with the same storage details and the two saved passwords (`rclone config` → crypt remote `kc-offsite`, or re-run the setup script and then edit the two password lines with `rclone obscure <password>`), then
`docker run --rm -v /etc/knowledgecrate/rclone:/config/rclone -v /home/backups/knowledgecrate:/data rclone/rclone:1.68.2 copy kc-offsite:knowledgecrate/<stamp> /data/<stamp>` and follow the restore steps below.

## Restore
```bash
cd /opt/knowledgecrate
D=/home/backups/knowledgecrate/<stamp>
sha256sum -c $D/SHA256SUMS --quiet -C $D 2>/dev/null || (cd $D && sha256sum -c SHA256SUMS)
tar -C / -xzf $D/config.tar.gz                       # secrets + .env (if restoring to a new host)
docker compose up -d postgres
docker compose stop api worker
docker compose exec -T postgres psql -U postgres -c "DROP DATABASE knowledgecrate" -c "CREATE DATABASE knowledgecrate OWNER kc_app"
docker compose exec -T postgres pg_restore -U postgres --no-owner --role=kc_app -d knowledgecrate < $D/knowledgecrate.dump
# same for umami with --role=umami
docker compose --profile analytics up -d
```
Restore was verified on 2026-12-10 into a scratch database (30 tables, 4 roles), and again on 2026-12-12 with the first scheduled-format backup (32 tables, migration 0003, 17 permissions).

## Drill
Quarterly: restore the latest backup into a scratch database, as above, and record the result.
