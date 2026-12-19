#!/usr/bin/env bash
# One-time setup of encrypted off-site backups. Run as root, in a terminal: sudo scripts/offsite-setup.sh
# Asks for your storage details (S3-compatible storage or Google Drive), creates an encrypted rclone remote
# "kc-offsite", prints the encryption password (keep it somewhere safe OFF this server: without it the
# off-site backups cannot be decrypted), runs a first copy and enables the nightly schedule.
set -euo pipefail
cd "$(dirname "$0")/.."
[ "$(id -u)" = 0 ] || { echo "run as root" >&2; exit 1; }
CONF_DIR=/etc/knowledgecrate/rclone
IMAGE=rclone/rclone:1.68.2
install -d -m 700 "$CONF_DIR"
obscure() { docker run --rm "$IMAGE" obscure "$1"; }
ask() { local v; read -r -p "$1: " v; printf '%s' "$v"; }
asks() { local v; read -r -s -p "$1: " v; echo >&2; printf '%s' "$v"; }

echo "Where should encrypted backups go?"
echo "  1) S3-compatible storage (AWS S3, Cloudflare R2, Backblaze B2, Wasabi, DigitalOcean Spaces, MinIO…)"
echo "  2) Google Drive"
choice=$(ask "Choose 1 or 2")
case "$choice" in
  1)
    provider=$(ask "Provider (AWS, Cloudflare, Backblaze, Wasabi, DigitalOcean, Minio, Other)")
    endpoint=$(ask "Endpoint URL (blank for AWS)")
    region=$(ask "Region (e.g. ap-south-1, auto for R2)")
    bucket=$(ask "Bucket name (create it first; private)")
    key=$(ask "Access key ID")
    secret=$(asks "Secret access key")
    base="[kc-store]
type = s3
provider = $provider
access_key_id = $key
secret_access_key = $secret
region = $region
${endpoint:+endpoint = $endpoint
}no_check_bucket = true
"
    target="kc-store:$bucket/kc"
    ;;
  2)
    echo "On a computer with a web browser, install rclone (https://rclone.org/install/) and run:"
    echo "    rclone authorize \"drive\" \"eyJzY29wZSI6ImRyaXZlLmZpbGUifQ\""
    echo "(this limits access to the files rclone creates, not your whole Drive)"
    echo "Sign in with the Google account to use, then paste the token it prints (one line, starts with {)."
    token=$(ask "Token")
    folder=$(ask "Drive folder ID to use (blank = 'My Drive' root; a folder is better)")
    base="[kc-store]
type = drive
scope = drive.file
token = $token
${folder:+root_folder_id = $folder
}"
    target="kc-store:KnowledgeCrate-backups"
    ;;
  *) echo "cancelled"; exit 1 ;;
esac
pass1=$(head -c 32 /dev/urandom | base64 | tr -d '/+=' | head -c 40)
pass2=$(head -c 32 /dev/urandom | base64 | tr -d '/+=' | head -c 40)
umask 077
cat > "$CONF_DIR/rclone.conf" <<CONF
$base
[kc-offsite]
type = crypt
remote = $target
password = $(obscure "$pass1")
password2 = $(obscure "$pass2")
filename_encryption = standard
directory_name_encryption = true
CONF
chmod 600 "$CONF_DIR/rclone.conf"
echo
echo "================================================================================"
echo " ENCRYPTION PASSWORDS: save both in your password manager now (not on this server)."
echo " Without them nobody, including you, can decrypt the off-site backups."
echo "   password : $pass1"
echo "   password2: $pass2"
echo "================================================================================"
read -r -p "Press Enter once they are saved… " _
echo "Testing with a first copy (can take a few minutes)…"
scripts/cron-run.sh offsite_backup scripts/offsite-backup.sh && tail -n 4 /var/log/knowledgecrate/offsite_backup.log
scripts/install-cron.sh >/dev/null && echo "Nightly off-site copy enabled (21:40 UTC). Status: Admin → System → Scheduled tasks."
