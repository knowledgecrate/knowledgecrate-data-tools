#!/usr/bin/env bash
# Traffic from the nginx access log, with crawlers and scanners left out.
#   scripts/traffic-report.sh [DAYS]        (default 7)
#   ... | scripts/traffic-report.sh -       (read log lines from stdin, for testing)
# Counts only: no IP addresses or user-agents of people are printed.
# A "person" is a browser user-agent that also loaded the app's data (/api/v1/catalogue), which
# scanners with a fake browser name don't do. Some crawlers that run JavaScript can still slip in.
# The user-agent is in the log from 2027-01-01 12:13 UTC (f031cea); older lines are skipped.
set -euo pipefail
cd "$(dirname "$0")/.."
DAYS="${1:-7}"
if [ "$DAYS" = "-" ]; then cat; else docker compose logs --no-log-prefix --since "$((DAYS * 24))h" nginx; fi | python3 -c '
import collections, re, sys
line = re.compile(r"^(\S+) \[(\d+/\w+/\d+):[^\]]*\] \"(\S+) (\S+)\" (\d+) \d+ \S+ \"(.*)\"$")
bot = re.compile(r"bot|crawl|spider|slurp|externalhit|meta-external|preview|headless|lighthouse|python|curl|wget|"
                 r"go-http|okhttp|java/|libwww|scrapy|httpx|axios|node-fetch|zgrab|nmap|nuclei|censys|scan|monitor|"
                 r"uptime|fetch|petal|yandex|baidu|semrush|ahrefs|bytespider|gpt|claude|perplexity|mcp/", re.I)
asset = re.compile(r"\.(js|css|svg|png|ico|jpe?g|webp|woff2?|txt|xml|json|map|webmanifest|php)$|^/assets/")
kind = collections.Counter(); bots = collections.Counter()
days = collections.defaultdict(lambda: [set(), set(), 0]); pages = collections.Counter(); jobs = 0
seen = collections.defaultdict(list)
for raw in sys.stdin:
    m = line.match(raw.rstrip("\n"))
    if not m:
        continue
    ip, day, meth, uri, status, ua = m.groups()
    if not ua.startswith("Mozilla/") or bot.search(ua):
        kind["bot or scanner"] += 1
        name = re.search(r"[\w.-]*(?:bot|Bot|crawler|spider|externalhit)[\w.-]*", ua)
        bots[name.group(0) if name else ("(no name)" if ua in ("", "-") else "other tools")] += 1
        continue
    seen[ip].append((day, meth, uri, status))
for ip, reqs in seen.items():
    person = any(u == "/api/v1/catalogue" for _, _, u, _ in reqs)
    kind["person" if person else "browser name, no app (likely fake)"] += len(reqs)
    if not person:
        continue
    for day, meth, uri, status in reqs:
        d = days[day]
        d[0].add(ip)
        if meth == "POST" and uri.startswith("/api/v1/jobs") and status == "201":
            d[2] += 1; jobs += 1
        if meth == "GET" and status in ("200", "304") and not uri.startswith("/api") and not asset.search(uri):
            pages[uri.replace("//", "/").removesuffix("index.html") or "/"] += 1
order = sorted(days, key=lambda d: (d[-4:], "JanFebMarAprMayJunJulAugSepOctNovDec".index(d[3:6]), d[:2]))
print("Day           People  Files processed")
for d in order:
    print(f"{d:<13} {len(days[d][0]):>6}  {days[d][2]:>6}")
people = {ip for ip, r in seen.items() if any(u == "/api/v1/catalogue" for _, _, u, _ in r)}
print(f"\nPeople in the period: {len(people)}   Files processed: {jobs}")
print("Requests by kind:", dict(kind))
print("\nPages people arrived on (later clicks inside the site are not logged):")
for p, n in pages.most_common(15):
    print(f"  {n:>4}  {p}")
print("\nTop crawlers and scanners (requests):")
for b, n in bots.most_common(10):
    print(f"  {n:>4}  {b}")
'
