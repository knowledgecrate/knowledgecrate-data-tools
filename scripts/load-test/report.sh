#!/usr/bin/env bash
# Summarise a load-test run: k6 totals, per-tool queue wait / run time from the database, resource peaks.
# Usage: scripts/load-test/report.sh <results-dir>
set -euo pipefail
R=${1:?results dir}; cd "$(dirname "$0")/../.."
echo "== k6 ($R)"
grep -E "jobs_(accepted|completed|failed|refused|timed)|job_total_s|http_req_failed|\{ kind:(page|api|asset|submit|poll|download) \}|checks_succeeded|running \(" "$R/k6.log" | grep -v "✓ '" | sed 's/^ *//' | tail -20
if [ -s "$R/jobs.txt" ]; then
  IDS=$(cut -d' ' -f1 "$R/jobs.txt" | sed "s/.*/'&'/" | paste -sd,)
  echo "== jobs (seconds): queue wait = queued→started, run = started→finished"
  docker compose exec -T postgres psql -U postgres -d knowledgecrate -c "
    SELECT tool_slug AS tool, state, count(*) AS n,
      round(avg(extract(epoch FROM started_at-queued_at))::numeric,1) AS wait_avg,
      round((percentile_cont(0.95) WITHIN GROUP (ORDER BY extract(epoch FROM started_at-queued_at)))::numeric,1) AS wait_p95,
      round(max(extract(epoch FROM started_at-queued_at))::numeric,1) AS wait_max,
      round(avg(extract(epoch FROM finished_at-started_at))::numeric,1) AS run_avg,
      round(max(extract(epoch FROM finished_at-started_at))::numeric,1) AS run_max
    FROM jobs WHERE id IN ($IDS) GROUP BY 1,2 ORDER BY 1"
fi
echo "== resource peaks"
python3 - "$R/resources.csv" <<'PY'
import csv, re, sys, collections
cpu, mem = collections.defaultdict(list), collections.defaultdict(list); avail = []; load = []
for r in csv.DictReader(open(sys.argv[1])):
    if r['container'] == 'host':
        m = re.search(r'avail (\d+)MiB.*load ([\d.]+)', r['mem'])
        if m: avail.append(int(m.group(1))); load.append(float(m.group(2)))
        continue
    cpu[r['container']].append(float(r['cpu'].rstrip('%') or 0))
    m = re.match(r'([\d.]+)(KiB|MiB|GiB)\s*/\s*([\d.]+)(KiB|MiB|GiB)', r['mem'])
    if m:
        f = {'KiB': 1/1024, 'MiB': 1, 'GiB': 1024}
        mem[r['container']].append((float(m.group(1)) * f[m.group(2)], float(m.group(3)) * f[m.group(4)]))
for c in sorted(cpu):
    s = sorted(cpu[c]); used = max(mem[c]) if mem[c] else (0, 0)
    print(f"{c:28s} cpu avg {sum(s)/len(s):6.1f}%  p95 {s[max(0, int(len(s)*.95)-1)]:6.1f}%  max {s[-1]:6.1f}%   mem max {used[0]:7.0f} of {used[1]:6.0f} MiB")
if avail: print(f"host: lowest available memory {min(avail)} MiB, highest load average {max(load)}")
PY
[ -f "$R/watchdog.log" ] && { echo "== watchdog"; cat "$R/watchdog.log"; } || true
