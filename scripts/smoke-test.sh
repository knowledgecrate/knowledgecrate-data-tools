#!/usr/bin/env bash
# End-to-end smoke test through nginx (the real entry point). Usage: scripts/smoke-test.sh [base_url]
set -euo pipefail
BASE=${1:-http://127.0.0.1:8080}
LAN_IP=$(hostname -I | awk '{print $1}')  # this server's own address: databases must not answer on it
T=$(mktemp -d); trap 'rm -rf "$T"' EXIT
J="$T/jar"; pass=0; fail=0
ok() { echo "  ✔ $1"; pass=$((pass+1)); }
ko() { echo "  ✘ $1"; fail=$((fail+1)); }
chk() { if eval "$2"; then ok "$1"; else ko "$1"; fi; }
# Reads all its input. With pipefail, `cmd | grep -q` can kill cmd with SIGPIPE: a false failure,
# and under `!` a false PASS (a leaked token would go unnoticed). Use `has` in pipelines.
has() { grep -c "$@" >/dev/null; }

docker run --rm -v "$T:/out" --user "$(id -u)" knowledgecrate/test:local python -c "
from tests.helpers import make_pdf, make_docx, make_png
open('/out/a.pdf','wb').write(make_pdf(2)); open('/out/b.pdf','wb').write(make_pdf(3))
open('/out/d.docx','wb').write(make_docx('Smoke test document')); open('/out/i.png','wb').write(make_png(320,200))"

echo "Public website"
chk "homepage 200" '[ "$(curl -s -o /dev/null -w %{http_code} $BASE/)" = 200 ]'
chk "prerendered tool page has its own title" 'curl -s $BASE/pdf/merge-pdf | has "<title>Merge PDF"'
chk "each page has its own canonical link" 'curl -s $BASE/terms | has "canonical\" href=\"[^\"]*/terms\""'
chk "unknown address is a real 404" '[ "$(curl -s -o /dev/null -w %{http_code} $BASE/no-such-page)" = 404 ]'
chk "sitemap lists tools" 'curl -s $BASE/sitemap.xml | has "/json/json-formatter"'
H=$(curl -sI $BASE/)
chk "CSP header" 'grep -qi "content-security-policy: default-src .self." <<<"$H"'
chk "X-Frame-Options DENY" 'grep -qi "x-frame-options: DENY" <<<"$H"'
chk "no server version" '! grep -qi "server: nginx/" <<<"$H"'
chk "catalogue API" 'curl -s $BASE/api/v1/catalogue | has "merge-pdf"'
chk "API docs hidden outside development" '[ "$(curl -s -o /dev/null -w %{http_code} $BASE/api/docs)" != 200 ] || ! curl -s $BASE/api/docs | has swagger'

echo "Job engine (merge PDF via worker)"
curl -s -c "$J" -b "$J" $BASE/api/v1/auth/csrf >/dev/null
CSRF=$(awk '$6=="kc_csrf"{print $7}' "$J")
R=$(curl -s -c "$J" -b "$J" -H "X-CSRF-Token: $CSRF" -F tool=merge-pdf -F 'options={}' -F "files=@$T/a.pdf;type=application/pdf" -F "files=@$T/b.pdf;type=application/pdf" $BASE/api/v1/jobs)
JOB=$(python3 -c 'import sys,json;print(json.load(sys.stdin)["job"]["id"])' <<<"$R")
TOK=$(python3 -c 'import sys,json;print(json.load(sys.stdin)["retrieval_token"])' <<<"$R")
chk "job accepted" '[ -n "$JOB" ]'
for i in $(seq 1 60); do S=$(curl -s -b "$J" $BASE/api/v1/jobs/$JOB); grep -q '"COMPLETED"\|"FAILED"' <<<"$S" && break; sleep 1; done
chk "job completed" 'grep -q "\"COMPLETED\"" <<<"$S"'
OUT=$(python3 -c 'import sys,json;print(json.load(sys.stdin)["outputs"][0]["id"])' <<<"$S")
chk "owner download is a PDF" '[ "$(curl -s -b "$J" $BASE/api/v1/jobs/$JOB/files/$OUT | head -c4)" = "%PDF" ]'
chk "stranger without token gets 404" '[ "$(curl -s -o /dev/null -w %{http_code} $BASE/api/v1/jobs/$JOB/files/$OUT)" = 404 ]'
chk "stranger with token can download" '[ "$(curl -s -o /dev/null -w %{http_code} "$BASE/api/v1/jobs/$JOB/files/$OUT?t=$TOK")" = 200 ]'
chk "retrieval token not in nginx access log" '! docker compose logs nginx 2>&1 | has "$TOK"'
chk "retrieval token not in api/worker logs" '! docker compose logs api worker 2>&1 | has "$TOK"'
chk "no download token in any api log line (24 h)" '! docker compose logs --since 24h api 2>&1 | has -E "/files/[^ ]*[?&]t=[A-Za-z0-9_-]{20,}"'

echo "Office conversion (LibreOffice)"
R=$(curl -s -c "$J" -b "$J" -H "X-CSRF-Token: $CSRF" -F tool=word-to-pdf -F 'options={}' -F "files=@$T/d.docx" $BASE/api/v1/jobs)
JOB2=$(python3 -c 'import sys,json;print(json.load(sys.stdin)["job"]["id"])' <<<"$R")
for i in $(seq 1 120); do S=$(curl -s -b "$J" $BASE/api/v1/jobs/$JOB2); grep -q '"COMPLETED"\|"FAILED"' <<<"$S" && break; sleep 1; done
chk "word-to-pdf completed" 'grep -q "\"COMPLETED\"" <<<"$S"'

echo "Quota"
# The guest daily limit is an admin setting: use up what is left of it (2 jobs were used above), then expect 429.
LIM=$(curl -s $BASE/api/v1/site | python3 -c 'import sys,json;print(json.load(sys.stdin)["limits"]["anon_daily_jobs"])')
for _ in $(seq 3 "$LIM"); do curl -s -o /dev/null -c "$J" -b "$J" -H "X-CSRF-Token: $CSRF" -F tool=png-to-jpg -F 'options={}' -F "files=@$T/i.png" $BASE/api/v1/jobs; done
R=$(curl -s -o /dev/null -w %{http_code} -c "$J" -b "$J" -H "X-CSRF-Token: $CSRF" -F tool=png-to-jpg -F 'options={}' -F "files=@$T/i.png" $BASE/api/v1/jobs)
chk "anonymous job over the daily limit ($LIM) refused (429)" '[ "$R" = 429 ]'

echo "Security"
chk "CSRF enforced" '[ "$(curl -s -o /dev/null -w %{http_code} -X POST -H "Content-Type: application/json" -d "{}" $BASE/api/v1/auth/logout)" = 403 ]'
python3 -c 'import json;print(json.dumps({"xml":"<!DOCTYPE r [<!ENTITY x SYSTEM \"file:///etc/passwd\">]><r>&x;</r>","xsd":"<xs:schema xmlns:xs=\"http://www.w3.org/2001/XMLSchema\"><xs:element name=\"r\" type=\"xs:string\"/></xs:schema>"}))' > "$T/xxe.json"
chk "XXE rejected by XSD validator" 'curl -s -b "$J" -H "X-CSRF-Token: $CSRF" -H "Content-Type: application/json" --data-binary @"$T/xxe.json" $BASE/api/v1/xml/xsd-validate | has "not allowed"'
chk "PostgreSQL not reachable from LAN" '! timeout 3 bash -c "</dev/tcp/$LAN_IP/5432" 2>/dev/null'
chk "Redis not reachable from LAN" '! timeout 3 bash -c "</dev/tcp/$LAN_IP/6379" 2>/dev/null'
chk "worker has no internet egress" '! docker compose exec -T worker python -c "import socket;socket.create_connection((\"1.1.1.1\",443),3)" 2>/dev/null'
chk "worker runs as non-root" '[ "$(docker compose exec -T worker id -u)" = 10001 ]'
chk "worker root filesystem read-only" '! docker compose exec -T worker touch /app/x 2>/dev/null'
chk "api cannot reach worker network services directly" '! docker compose exec -T api python -c "import socket;socket.create_connection((\"worker\",80),2)" 2>/dev/null'

echo "Analytics"
chk "Umami tracker served via site" 'curl -s $BASE/kc-insights.js | has "data-website-id\|website"'
chk "Umami dashboard not on public listener" '[ "$(curl -s -o /dev/null -w %{http_code} $BASE/login)" = 200 ] && ! curl -s $BASE/login | has -i umami'

echo; echo "passed: $pass  failed: $fail"; [ "$fail" = 0 ]
