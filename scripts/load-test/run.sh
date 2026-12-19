#!/usr/bin/env bash
# Guarded load test against the local origin. Usage: scripts/load-test/run.sh <smoke|browse|jobs|mixed> [results-dir]
# Env: JOB_RATES="4,10,20" (jobs per minute per stage), MIN_AVAIL_MB=2000, MAX_SWAP_GROWTH_MB=512, K6_MEM=1g
# Safety: k6 runs in its own container capped at K6_MEM and 1 CPU. A watchdog kills it at once if available memory
# drops below MIN_AVAIL_MB, swap use grows, or any KnowledgeCrate container stops or turns unhealthy.
# Run at a quiet time: it loads the live site. Afterwards, test jobs expire within 60 minutes like any other.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
SCEN=${1:?scenario: smoke|browse|jobs|mixed}
OUT=${2:-/var/tmp/kc-loadtest/$(date -u +%Y%m%dT%H%M%SZ)-$SCEN}
MIN_AVAIL_MB=${MIN_AVAIL_MB:-2000}; MAX_SWAP_GROWTH_MB=${MAX_SWAP_GROWTH_MB:-512}; K6_MEM=${K6_MEM:-1536m}
mkdir -p "$OUT/files"; chmod 777 "$OUT" "$OUT/files"
cd "$ROOT"

if [ ! -s "$OUT/files/textscan.pdf" ]; then
  docker run --rm -i -v "$OUT/files:/out" --user "$(id -u)" knowledgecrate/test:local python - <<'PY'
from tests.helpers import make_pdf, make_docx
import io, random, fitz
from PIL import Image
open('/out/a.pdf','wb').write(make_pdf(2)); open('/out/b.pdf','wb').write(make_pdf(5))
open('/out/d.docx','wb').write(make_docx('Load test document. ' * 200))
random.seed(1)
def photo(w, h):
    im = Image.effect_noise((w // 4, h // 4), 60).convert('RGB').resize((w, h))
    b = io.BytesIO(); im.save(b, 'JPEG', quality=90); return b.getvalue()
open('/out/photo.jpg','wb').write(photo(3000, 2000))
# 10-page photo scan at 300 dpi (Ghostscript downsamples it: real compression work)
doc = fitz.open()
for i in range(10):
    p = doc.new_page(width=595, height=842); p.insert_image(p.rect, stream=photo(2480, 3508)); p.insert_text((40, 40), f'Scanned page {i+1}')
doc.save('/out/scan.pdf')
# 5-page text document rasterised at 300 dpi: input for OCR (about 3 s per page on one core)
txt = fitz.open(); scan = fitz.open()
for i in range(5):
    p = txt.new_page(width=595, height=842)
    p.insert_textbox(fitz.Rect(50, 50, 545, 800), 'Invoice line item, quantity, unit price and total amount due. ' * 40, fontsize=10)
for p in txt:
    q = scan.new_page(width=595, height=842); q.insert_image(q.rect, pixmap=p.get_pixmap(dpi=300))
scan.save('/out/textscan.pdf')
PY
  [ -s "$OUT/files/textscan.pdf" ] || { echo "test file generation failed" >&2; exit 1; }
fi
ASSET=$(curl -s http://127.0.0.1:8080/ | grep -oE '/assets/index-[^"]+\.js' | head -1)

mem_avail() { awk '/MemAvailable/{print int($2/1024)}' /proc/meminfo; }
swap_used() { awk '/SwapTotal/{t=$2}/SwapFree/{f=$2}END{print int((t-f)/1024)}' /proc/meminfo; }
SWAP0=$(swap_used)
NAME=kc-loadtest
docker rm -f "$NAME" >/dev/null 2>&1 || true

watchdog() {
  echo "time,container,cpu,mem" > "$OUT/resources.csv"
  while sleep 2; do
    local ts avail swap bad
    ts=$(date -u +%H:%M:%S); avail=$(mem_avail); swap=$(swap_used)
    docker stats --no-stream --format '{{.Name}},{{.CPUPerc}},{{.MemUsage}}' | sed "s/^/$ts,/" >> "$OUT/resources.csv"
    echo "$ts,host,-,avail ${avail}MiB swap ${swap}MiB load $(cut -d' ' -f1 /proc/loadavg)" >> "$OUT/resources.csv"
    bad=$(docker compose ps -a --format '{{.Name}} {{.State}} {{.Health}}' | awk '$2!="running" && $1!~/migrate/ || $3=="unhealthy"')
    if [ "$avail" -lt "$MIN_AVAIL_MB" ] || [ $((swap - SWAP0)) -gt "$MAX_SWAP_GROWTH_MB" ] || [ -n "$bad" ]; then
      echo "$ts WATCHDOG STOP: avail=${avail}MiB swap+$((swap - SWAP0))MiB ${bad}" | tee -a "$OUT/watchdog.log"
      docker kill "$NAME" >/dev/null 2>&1 || true
      return
    fi
  done
}
watchdog & WD=$!
trap 'kill $WD 2>/dev/null || true; docker rm -f $NAME >/dev/null 2>&1 || true' EXIT

set +e
docker run --name "$NAME" --rm --network host --memory "$K6_MEM" --memory-swap "$K6_MEM" --cpus 1 \
  -v "$ROOT/scripts/load-test:/s:ro" -v "$OUT/files:/files:ro" -v "$OUT:/out" \
  -e SCENARIO="$SCEN" -e ASSET="$ASSET" -e JOB_RATES="${JOB_RATES:-4,10,20}" \
  grafana/k6 run --summary-export /out/summary.json /s/kc.js > "$OUT/k6.log" 2>&1
RC=$?
set -e
grep -oE 'JOB [0-9a-f-]{36} [a-z-]+' "$OUT/k6.log" | cut -d' ' -f2,3 > "$OUT/jobs.txt" || true
echo "scenario=$SCEN exit=$RC results=$OUT"
[ -f "$OUT/watchdog.log" ] && cat "$OUT/watchdog.log"
exit $RC
