# Backup and recovery

For a server, use one of the two nightly backups below. For a development machine, see "Recommended local PostgreSQL dump".

## Nightly backups on a server

Both encrypt the database and the uploaded files, copy them away from the server, delete old copies only after a good night,
and show in the console under Operations → Records → Backups. Use one of them, not both.

| | The server does it itself | A script on the server |
|---|---|---|
| Set up by | a few settings | `rclone` and a line in `crontab` |
| Works on | any host | one Linux server ([hosting.md](hosting.md)) |
| Copies to | any storage with an S3 address: most cloud storage, or your own MinIO | anything rclone supports, Google Drive included |
| Checks | downloads each copy again and opens it; the console also looks in the storage for it | the file's checksum |
| The passphrase | is in the app's settings, so someone who takes over the server could read the backups | is in a file the app can't see |

### The server does it itself

1. Make a private bucket with your storage provider, and an access key that can only read and write that bucket.
2. Set these for the backend, on every part of it (web, worker and scheduler):

   | Setting | Value |
   |---|---|
   | `BACKUP_S3_ENDPOINT` | the storage's S3 address, starting with `https://` |
   | `BACKUP_S3_REGION` | the bucket's region. Leave empty if your provider has none |
   | `BACKUP_S3_BUCKET` | the bucket's name |
   | `BACKUP_S3_KEY_ID`, `BACKUP_S3_SECRET` | the access key |
   | `BACKUP_PASSPHRASE` | a long one. **Save it in a password manager first:** without it nobody can open the backups |
   | `BACKUP_TIME` | when, in `HOME_TIME_ZONE`. `02:30` if not set |
   | `BACKUP_KEEP_DAYS` | `30` if not set, and at least 7 |

3. The first copy is made within the hour. A night that fails is tried again every hour.

Uploaded files are copied again only when one has changed. The newest copy is never deleted, however old it is.

**Phone app files are left out.** They take most of the room, and you can build them again. After a restore, publish them again under
**Operations → Phone apps**. Until then, phones can't download an update from your server.

**The worker needs to see the uploaded files.** Where it can't, for example on a host that gives a disk to one service only,
set `BACKUP_BY_WORKER=false` and have the host run `python manage.py offsite_backup --if-due` every hour on the web service.
FamilyOS refuses to save an empty folder as if it were your files.

**The copying tools must match your database.** The image has PostgreSQL 16's, as in `deploy/compose.prod.yml`. For another
version, build it with `--build-arg POSTGRES_VERSION=17`, or whichever yours is.

**Test a restore every month:** `python manage.py offsite_backup --restore-test`. It loads the newest copy into a throwaway
database beside the live one, counts what came back, and deletes it.

**A real restore** needs only `gpg`, PostgreSQL's tools and the passphrase. Download the newest file from each folder, then:

```sh
gpg --decrypt database-file.dump.gpg | pg_restore --no-owner --no-acl -d "<address of an empty database>"
gpg --decrypt uploads-file.tar.gpg | tar -x -C /app
```

**`PLATFORM_KEYS` is not in the backups**, on purpose. Keep it apart from them: a restored database can't read authenticator
and vault secrets without it.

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

## Not yet implemented

- Going back to an exact minute (point-in-time recovery)
- Tests that break parts of the system on purpose

Use `python manage.py backup_status` for a local checklist reminder.
