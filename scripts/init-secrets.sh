#!/usr/bin/env bash
# Generate KnowledgeCrate secrets in /etc/knowledgecrate/secrets (outside Git).
# Idempotent: never overwrites an existing secret. Run as root.
set -euo pipefail
D=${KC_SECRETS_DIR:-/etc/knowledgecrate/secrets}
install -d -m 0700 "$D"
gen() { head -c 48 /dev/urandom | base64 | tr -d '/+=\n' | head -c 40; }
mk() { # name owner mode [value]
  local f="$D/$1"
  if [[ ! -s "$f" ]]; then
    if [[ $# -ge 4 ]]; then printf '%s' "$4" > "$f"; else gen > "$f"; fi
    echo "created $1"
  fi
  chown "$2" "$f"; chmod "$3" "$f"
}
mk pg_superuser_password 70:70 0400
mk kc_db_password 70:70 0400
mk umami_db_password 70:70 0400
mk redis_password 999:1000 0400
mk kc_secret_key 10001:10001 0400 "$(head -c 48 /dev/urandom | base64 | tr -d '\n')"
mk kc_smtp_password 10001:10001 0400 ""
[[ -s "$D/kc_smtp_password" ]] || { : > "$D/kc_smtp_password"; chown 10001:10001 "$D/kc_smtp_password"; chmod 0400 "$D/kc_smtp_password"; }
mk kc_database_url 10001:10001 0400 "postgresql+psycopg://kc_app:$(cat "$D/kc_db_password")@postgres:5432/knowledgecrate"
mk kc_redis_url 10001:10001 0400 "redis://:$(cat "$D/redis_password")@redis:6379/0"
if [[ ! -s "$D/umami.env" ]]; then
  printf 'DATABASE_URL=postgresql://umami:%s@postgres:5432/umami\nAPP_SECRET=%s\n' "$(cat "$D/umami_db_password")" "$(gen)" > "$D/umami.env"
  chmod 0600 "$D/umami.env"; echo "created umami.env"
fi
# data directories
install -d -o 10001 -g 10001 -m 0750 /var/lib/knowledgecrate/storage
install -d -o 10001 -g 10001 -m 0750 /var/lib/knowledgecrate/storage/tmp
install -d -o 999 -g 1000 -m 0700 /var/lib/knowledgecrate/redis
install -d -m 0700 /var/lib/knowledgecrate/postgres
echo "secrets ready in $D"
