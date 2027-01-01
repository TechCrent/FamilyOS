#!/usr/bin/env bash
# Nightly backup (R6, D20 §13): database and uploaded files, encrypted, copied off the server with rclone,
# and recorded in Operations. Run from the repository root by cron, e.g.:
#   15 2 * * *  cd /srv/familyos && deploy/backup.sh >> /var/log/fos-backup.log 2>&1
set -euo pipefail

COMPOSE="docker compose -f deploy/compose.prod.yml --env-file deploy/.env.production"
# One backup system at a time: if the server makes its own nightly copies (docs/backup-recovery.md), this gives way.
if [ "$($COMPOSE exec -T backend python manage.py offsite_backup --is-set-up | tr -d '\r')" = "yes" ]; then
  echo "The server makes its own nightly backups, so there is nothing to do here."; exit 0
fi
# Read single settings from the env files (they aren't shell scripts, so they aren't sourced).
setting() { grep -E "^$2=" "$1" | tail -1 | cut -d= -f2- | tr -d '\r'; }
BACKUP_REMOTE="$(setting deploy/backup.env BACKUP_REMOTE)"
BACKUP_PASSPHRASE="$(setting deploy/backup.env BACKUP_PASSPHRASE)"
BACKUP_KEEP_DAYS="$(setting deploy/backup.env BACKUP_KEEP_DAYS)"
POSTGRES_USER="$(setting deploy/.env.production POSTGRES_USER)"
POSTGRES_DB="$(setting deploy/.env.production POSTGRES_DB)"
: "${BACKUP_REMOTE:?set BACKUP_REMOTE in deploy/backup.env}" "${BACKUP_PASSPHRASE:?set BACKUP_PASSPHRASE in deploy/backup.env}"
# A folder inside the remote, never its root: old-backup cleanup works inside this folder only.
case "$BACKUP_REMOTE" in *:?*) ;; *) echo "BACKUP_REMOTE must name a folder, e.g. offsite:familyos"; exit 1;; esac
KEEP="${BACKUP_KEEP_DAYS:-30}"; [ "$KEEP" -ge 7 ] 2>/dev/null || KEEP=7
STAMP="$(date -u +%Y-%m-%dT%H%MZ)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

encrypt() { gpg --batch --yes --pinentry-mode loopback --symmetric --cipher-algo AES256 --passphrase-fd 3 -o "$2" "$1" 3<<<"$BACKUP_PASSPHRASE"; }
record() { $COMPOSE exec -T backend python manage.py record_backup "$@" || echo "warning: could not record the backup run"; }

backup_one() {  # kind  source-command  file-name
  local kind="$1" cmd="$2" name="$3"
  if ! bash -c "$cmd" > "$WORK/$name"; then
    record --kind "$kind" --location "$BACKUP_REMOTE/$STAMP/$name.gpg" --failed "creating the $kind backup failed"
    return 1
  fi
  encrypt "$WORK/$name" "$WORK/$name.gpg"
  local sum; sum="$(sha256sum "$WORK/$name.gpg" | cut -d' ' -f1)"
  if ! rclone copyto "$WORK/$name.gpg" "$BACKUP_REMOTE/$STAMP/$name.gpg"; then
    record --kind "$kind" --location "$BACKUP_REMOTE/$STAMP/$name.gpg" --failed "uploading the $kind backup failed"
    return 1
  fi
  record --kind "$kind" --location "$BACKUP_REMOTE/$STAMP/$name.gpg" --checksum "$sum"
  echo "$kind backup: $BACKUP_REMOTE/$STAMP/$name.gpg ($sum)"
}

status=0
backup_one database "$COMPOSE exec -T db pg_dump -U \"$POSTGRES_USER\" -d \"$POSTGRES_DB\" --format=custom" db.dump || status=1
# The phone apps are left out: they can be built and uploaded again.
backup_one storage  "$COMPOSE exec -T backend tar -C /app --exclude=media/app-builds -czf - media" media.tar.gz || status=1

# Old backups are cleared only after a fully successful run, so failing runs can never wear the good ones away.
if [ "$status" -eq 0 ]; then
  rclone delete --min-age "${KEEP}d" "$BACKUP_REMOTE" || true
  rclone rmdirs --leave-root "$BACKUP_REMOTE" || true
else
  echo "Backup failed: old backups were kept."
fi
exit $status
