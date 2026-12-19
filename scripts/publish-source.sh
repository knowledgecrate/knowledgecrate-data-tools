#!/usr/bin/env bash
# The public copy of the source code (AGPL-3.0): a clean snapshot of the last commit, without this
# repository's history, internal notes or server details.
#
#   scripts/publish-source.sh           build the copy and scan it; uploads nothing
#   scripts/publish-source.sh --key     create this server's upload key and show its public half
#   scripts/publish-source.sh --upload  build, scan and, only if clean, upload
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=${KC_PUBLIC_REPO:-knowledgecrate/knowledgecrate-data-tools}
COPY=${KC_PUBLIC_COPY:-/var/lib/knowledgecrate/public-source}
KEYS=/etc/knowledgecrate/publish
GITLEAKS=zricethezav/gitleaks:v8.21.2

# Internal: planning notes and descriptions of our own server. Not needed to build or run the code.
PRIVATE=(CLAUDE.md IMPLEMENTATION_STATUS.md PROJECT_DECISIONS.md PROJECT_SPECIFICATION.md
  docs/INFRASTRUCTURE_REPORT.md docs/STAGING_DEPLOYMENT.md docs/PRODUCTION_DEPLOYMENT.md
  docs/LOAD_TESTING.md docs/compliance-mapping.md)

case "${1:-}" in
  ""|--upload) ;;
  --key)
    install -d -m 700 "$KEYS"
    [ -f "$KEYS/id_ed25519" ] || ssh-keygen -q -t ed25519 -N "" -C "knowledgecrate source upload" -f "$KEYS/id_ed25519"
    # GitHub's own list of its host keys, over HTTPS, so the first connection is already verified
    curl -fsS https://api.github.com/meta | python3 -c 'import sys,json;[print("github.com",k) for k in json.load(sys.stdin)["ssh_keys"]]' >"$KEYS/known_hosts"
    echo "Copy this whole line into GitHub (https://github.com/$REPO/settings/keys/new), and tick \"Allow write access\":"
    echo; cat "$KEYS/id_ed25519.pub"; exit 0 ;;
  *) echo "usage: scripts/publish-source.sh [--key|--upload]" >&2; exit 2 ;;
esac

[ -z "$(git status --porcelain)" ] || { echo "Commit your changes first: the copy is made from the last commit." >&2; exit 1; }
short=$(git rev-parse --short HEAD)
[ -d "$COPY/.git" ] || git init -q -b main "$COPY"
find "$COPY" -mindepth 1 -maxdepth 1 ! -name .git -exec rm -rf {} +
git archive HEAD | tar -x -C "$COPY"
for f in "${PRIVATE[@]}"; do rm -f "${COPY:?}/$f"; done

echo "Scanning the copy of $short"
bad=0
problem() { echo "   PROBLEM $1"; bad=1; }
# 1. none of this server's real secrets, whole or in part of a line
while IFS= read -r -d '' f; do
  while IFS= read -r v; do
    v=${v#*=}; [ "${#v}" -ge 8 ] || continue
    if grep -rqF --exclude-dir=.git -f <(printf '%s' "$v") "$COPY"; then problem "a value from $(basename "$f") is in the copy"; fi
  done < <(cat "$f"; echo)
done < <(find /etc/knowledgecrate/secrets -type f -print0)
# 2. no server details or personal addresses
if grep -rnIiE --exclude-dir=.git --exclude=package-lock.json "192\.168\.1\.[0-9]+|proxmox|\bLXC\b|[a-z0-9._-]+@(gmail|yahoo|outlook|hotmail)\." "$COPY" | grep -vE "backend/tests/|scripts/publish-source.sh"; then
  problem "server or personal details (listed above)"
fi
# 3. no files that should never be in Git
if find "$COPY" -path "$COPY/.git" -prune -o -type f \( -name ".env" -o -name "*.pem" -o -name "*.key" -o -name "*.dump" -o -name "*.sql.gz" -o -name "*.log" \) -print | grep .; then
  problem "private file types (listed above)"
fi
# 4. links to pages that stay private
for f in "${PRIVATE[@]}"; do
  if grep -rnI --exclude-dir=.git --exclude=publish-source.sh -F "$(basename "$f")" "$COPY"; then problem "mentions $f, which isn't published"; fi
done
# 5. the README's tool counts match the catalogue
if ! python3 - "$COPY" <<'PY'
import collections, json, re, sys
root = sys.argv[1]
tools = json.load(open(f"{root}/frontend/src/catalogue.json"))["tools"]
readme = open(f"{root}/README.md").read()
want = collections.Counter(t["category"] for t in tools)
got = {c: int(n) for c, n in re.findall(r"\(https://knowledgecrate\.in/([a-z]+)\) \| (\d+) \|", readme)}
totals = {int(n) for n in re.findall(r"badge/Tools-(\d+)|alt=\"(\d+) tools|\*\*(\d+) tools", readme) for n in n if n}
if got != dict(want) or totals != {len(tools)}:
    print(f"   README: {got}, total {totals}; catalogue: {dict(want)}, total {len(tools)}"); sys.exit(1)
PY
then problem "README.md has outdated tool counts"; fi
# 6. general secret scanner, offline
if ! docker run --rm --network none -v "$COPY":/src:ro "$GITLEAKS" detect --source /src --config /src/.gitleaks.toml --no-git --redact --no-banner --verbose; then
  problem "gitleaks found something (above)"
fi
[ "$bad" = 0 ] || { echo "Not ready: fix the problems above. Nothing was uploaded."; exit 1; }

git -C "$COPY" add -A
if ! git -C "$COPY" diff --cached --quiet 2>/dev/null || ! git -C "$COPY" rev-parse -q --verify HEAD >/dev/null; then
  git -C "$COPY" -c user.name="$(git config user.name)" -c user.email="$(git config user.email)" -c core.hooksPath=/dev/null \
    commit -qm "KnowledgeCrate source, $(git log -1 --format=%cs) ($short)"
fi
echo "Clean: $(git -C "$COPY" ls-files | wc -l) files in $COPY"
if [ "${1:-}" != "--upload" ]; then echo "Nothing was uploaded."; exit 0; fi

[ -f "$KEYS/id_ed25519" ] || { echo "No upload key yet: run scripts/publish-source.sh --key" >&2; exit 1; }
GIT_SSH_COMMAND="ssh -i $KEYS/id_ed25519 -o IdentitiesOnly=yes -o UserKnownHostsFile=$KEYS/known_hosts -o StrictHostKeyChecking=yes" \
  git -C "$COPY" push "git@github.com:$REPO.git" main:main
echo "Uploaded: https://github.com/$REPO"
