# Backup and recovery

For a development machine or a small local install. For a server, use the scripts in [hosting.md](hosting.md).

## Goals

Protect local development and early production-prep data without requiring cloud hosting.

## What to back up

| Asset | Location | Notes |
|---|---|---|
| PostgreSQL database | Docker volume `postgres_data` | Primary system of record |
| Media / file uploads | Docker volume `media_data` / `backend/media` | Local file foundation (F08) |
| Environment secrets | `.env` (never commit) | Store offline securely |
| Git history | Remote + local clones | Code recovery |

## Recommended local PostgreSQL dump

With Compose services running:

```powershell
docker compose exec -T db pg_dump -U fos familyos > backups\fos-$(Get-Date -Format yyyyMMdd-HHmmss).sql
```

Restore (destructive — confirm target first):

```powershell
Get-Content backups\fos-YYYYMMDD-HHMMSS.sql | docker compose exec -T db psql -U fos familyos
```

## SQLite test DB

`backend/db.sqlite3` is for unit tests / optional local mode only. Do not treat it as production data.

## Recovery principles

1. Restore database before replaying jobs.
2. Reconcile media volume with DB file asset rows.
3. Re-run migrations only if restoring an older schema dump onto newer code (prefer matching code to dump).
4. After restore, verify login, family isolation, and a sample approval/search path.

## Not yet implemented for this local set-up

- Automated scheduled backups
- Offsite encrypted retention
- Point-in-time recovery runbooks for hosted environments
- Tests that break parts of the system on purpose

Use `python manage.py backup_status` for a local checklist reminder.
