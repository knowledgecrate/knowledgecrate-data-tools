# Storage Layout

| Path | Contents | Owner / mode | Backed up |
|---|---|---|---|
| /opt/knowledgecrate | Git repo, `.env` (0600) | root | repo in Git; `.env` in config backup |
| /etc/knowledgecrate/secrets | Generated secrets, `umami.env`, `umami_admin_password` | root 0700; files 0400 per service uid (70 postgres, 999 redis, 10001 app) | yes (config.tar.gz) |
| /var/lib/knowledgecrate/postgres | PostgreSQL data | container postgres | via pg_dump |
| /var/lib/knowledgecrate/redis | Redis AOF | 999:1000 0700 | no (transient; PG is truth) |
| /var/lib/knowledgecrate/storage/{uploads,outputs,work}/<job_id>/ | Job files with random names | 10001 0750 / files 0640 | **no** (≤60 min lifetime) |
| /var/lib/knowledgecrate/storage/tmp | Multipart spool, celery beat schedule | 10001 | no |
| /var/log/knowledgecrate | Cron/maintenance logs | 10001 / root | no |
| /home/backups/knowledgecrate/<UTC stamp>/ | DB dumps, config tarball, SHA256SUMS | root 0700 / 0600 | **copy off-host** |

Disk (2026-12-10): 98 GB root volume, 91 GB free, shared with the OS, Docker images (~3 GB) and PostgreSQL. Uploads are refused when free space drops below `KC_MIN_FREE_DISK_MB` (default 5120). The admin dashboard shows free and used space.
