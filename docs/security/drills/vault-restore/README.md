# Vault backup and restore drill

This drill shows that a restored database plus the recovery kit opens a vault, and that a restored database without the kit opens nothing. It's the D12 checklist item, review finding M3.

It was first run on 29 November 2026 against the dev SQLite database. The results are in `docs/security/d12-vault-review-2026-11-29.md` under M3.

## What it does

1. **Builds a drill vault.** `drill.mjs make` uses the shared crypto core (`apps/console/src/lib/vault/core.ts`), exactly as a phone does. It makes a key set with a recovery kit, a vault, and one secret with known values.
2. **Takes the backup.** `drill_db.py` with `DRILL_STEP=backup`:
   - adds the drill vault to the database under a temporary account;
   - takes an online backup with SQLite's backup API;
   - removes the drill rows from the live database again;
   - restores the backup into a separate scratch file.
3. **Reads the restored file.** `drill_db.py` with `DRILL_STEP=export` uses plain `sqlite3`, with no Django and no platform keys. It runs an integrity check, then exports what a backup thief would have. It also scans the whole file for the drill's plaintext: the vault name, the secret's title and password, the passphrase and the recovery key.
4. **Tries to open it.** `drill.mjs open`, working from the restored data only:
   - the recovery kit must open the vault and match every value;
   - a wrong kit and a wrong passphrase must fail;
   - every 32-byte value stored in the vault tables is tried as a recovery key for every key set, and as a private key on every vault key copy; none may open;
   - a control run shows the same loop does open with the real kit.

## Running it

From the repository root, with a scratch folder outside the repo:

```powershell
$env:DRILL_DIR = "<scratch folder>"
$env:CONSOLE_DIR = "$PWD\apps\console"
node --experimental-strip-types --no-warnings docs\security\drills\vault-restore\drill.mjs make "$env:DRILL_DIR\made.json"
cd backend
$env:DRILL_STEP = "backup"; .\.venv\Scripts\python.exe manage.py shell -c "exec(open(r'..\docs\security\drills\vault-restore\drill_db.py').read())"
$env:DRILL_STEP = "export"; .\.venv\Scripts\python.exe manage.py shell -c "exec(open(r'..\docs\security\drills\vault-restore\drill_db.py').read())"
cd ..
$env:KIT = "$env:DRILL_DIR\kit.json"
node --experimental-strip-types --no-warnings docs\security\drills\vault-restore\drill.mjs open "$env:DRILL_DIR\restored.json"
```

The last command exits non-zero if any check fails. Delete the scratch folder afterwards: it holds the drill's recovery kit.

**On PostgreSQL in production:** replace the SQLite backup and restore in step 2 with `pg_dump` and `pg_restore` into a scratch database. Then export the same tables in step 3.
