#!/usr/bin/env bash
# Restore test (R6, D20 §13): proves the newest off-server backup can be opened and loaded, into a
# throwaway database that is deleted afterwards. The live database is never touched.
# Run monthly, and after any change to backups:  deploy/restore-test.sh
set -euo pipefail

COMPOSE="docker compose -f deploy/compose.prod.yml --env-file deploy/.env.production"
# Read single settings from the env files (they aren't shell scripts, so they aren't sourced).
setting() { grep -E "^$2=" "$1" | tail -1 | cut -d= -f2- | tr -d '\r'; }
BACKUP_REMOTE="$(setting deploy/backup.env BACKUP_REMOTE)"
BACKUP_PASSPHRASE="$(setting deploy/backup.env BACKUP_PASSPHRASE)"
WORK="$(mktemp -d)"; trap 'rm -rf "$WORK"; docker rm -f fos-restore-test >/dev/null 2>&1 || true' EXIT

LATEST="$(rclone lsf --dirs-only "$BACKUP_REMOTE" | sort | tail -1)"
[ -n "$LATEST" ] || { echo "No backups found at $BACKUP_REMOTE"; exit 1; }
echo "Testing $BACKUP_REMOTE/$LATEST"
rclone copyto "$BACKUP_REMOTE/${LATEST}db.dump.gpg" "$WORK/db.dump.gpg"
SUM="$(sha256sum "$WORK/db.dump.gpg" | cut -d' ' -f1)"
gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 3 -o "$WORK/db.dump" -d "$WORK/db.dump.gpg" 3<<<"$BACKUP_PASSPHRASE"

docker run -d --name fos-restore-test -e POSTGRES_PASSWORD=restoretest postgres:16-alpine >/dev/null
for _ in $(seq 1 30); do docker exec fos-restore-test pg_isready -U postgres >/dev/null 2>&1 && break; sleep 2; done
docker cp "$WORK/db.dump" fos-restore-test:/tmp/db.dump
docker exec fos-restore-test pg_restore -U postgres -d postgres --no-owner --exit-on-error /tmp/db.dump
TABLES="$(docker exec fos-restore-test psql -U postgres -tAc "select count(*) from information_schema.tables where table_schema='public'")"
ACCOUNTS="$(docker exec fos-restore-test psql -U postgres -tAc "select count(*) from identity_useraccount" 2>/dev/null || echo "?")"
echo "Restored $TABLES tables; $ACCOUNTS accounts."
[ "$TABLES" -gt 20 ] || { echo "Restore looks incomplete"; exit 1; }
$COMPOSE exec -T backend python manage.py shell -c "
from apps.departments.ops.models import BackupRun
b = BackupRun.objects.filter(kind='database', checksum='$SUM').order_by('-started_at').first()
if b: b.status = BackupRun.Status.RESTORE_TESTED; b.save(update_fields=['status']); print('Recorded as restore-tested.')
else: print('Backup run not found in Operations; restore still succeeded.')
"
