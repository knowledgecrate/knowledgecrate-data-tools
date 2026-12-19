#!/bin/sh
# Runs once on first initialisation. Creates separate databases and least-privilege
# roles for the application and for Umami analytics (separate credentials).
set -eu
KC_PW=$(cat /run/secrets/kc_db_password)
UM_PW=$(cat /run/secrets/umami_db_password)
psql -v ON_ERROR_STOP=1 -U postgres -d postgres \
  -v kc_pw="$KC_PW" -v um_pw="$UM_PW" <<'SQL'
CREATE ROLE kc_app LOGIN PASSWORD :'kc_pw' CONNECTION LIMIT 20;
CREATE ROLE umami LOGIN PASSWORD :'um_pw' CONNECTION LIMIT 10;
CREATE DATABASE knowledgecrate OWNER kc_app;
CREATE DATABASE umami OWNER umami;
REVOKE ALL ON DATABASE knowledgecrate FROM PUBLIC;
REVOKE ALL ON DATABASE umami FROM PUBLIC;
SQL
