# Local setup

Commands are for Windows PowerShell. On macOS and Linux use `cp` for `copy`, `. .venv/bin/activate` to activate,
`export NAME=value` for `$env:NAME="value"`, `/` for `\`, and `grep` for `findstr`. The `npm run backend:*` commands use the
`python` of the activated environment.

## Prerequisites

- Python 3.13+
- Node.js 22.6+ (the app tests need it)
- Docker Desktop (PostgreSQL + Redis recommended)

## Backend

```powershell
copy .env.example .env
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements.txt
```

### With Docker services

```powershell
docker compose up -d db redis
$env:USE_SQLITE="false"
cd backend
python manage.py migrate
python manage.py runserver
```

### SQLite-only tests (no Docker)

```powershell
$env:USE_SQLITE="true"
cd backend
python -m pytest
```

API docs (when server running): `http://localhost:8000/api/docs/`

### Migrations and background jobs

- After pulling, run `python manage.py migrate` (also with SQLite). `python manage.py showmigrations | findstr "[ ]"` lists any not applied yet.
- No Celery worker or scheduler runs in local dev, so scheduled jobs (reminders, vote expiry, daily tasks) never run by themselves. Run one by hand from `python manage.py shell` when a check needs it, or start a worker and beat with Redis (`celery -A config worker -B`).

## Seed synthetic data

Two commands. Wipe removes every row in the database you are pointed at, including anything entered by hand. Fill loads a fictional five-generation family and a small set of records for each command-centre tab. Fill does not delete anything, so wipe then fill is the clean cycle.

```powershell
npm run backend:wipe
npm run backend:seed
```

Or, from `backend` with the virtualenv:

```powershell
$env:USE_SQLITE="true"
python manage.py wipe_database --yes
python manage.py seed_dev_data
```

`wipe_database` refuses to run unless `DJANGO_DEBUG` is on, and it refuses without `--yes`. It keeps the schema, deletes files under `backend/media`, and restores the system catalogues (document, task, welfare and directory categories, and analytics widgets). It does not touch platform key files. The `admin` account is put back after the flush, with the same password. A wipe does not reset it, and it does not give that access to any other username.

Fill creates family `family-dev`. Password for `ada` and `kwame` is `DevPassword123!`. Username `admin` is the only console owner. Fill creates that account with password `AdminAcc-001` when it is missing, and does not change the password once the account exists.

- `ada` — sign in here to open the family tabs.
- `kwame` — second member, and the approver for requests Ada raises.
- `admin` — console owner. Operations and Console are visible only to this account.

With `SURFACE_LOCK_ENABLED=true`, `ada` and `kwame` can sign in only to the family app, and `admin` can sign in only to the console.

The vault tab stays on its setup screen. Secret titles and values are encrypted on a member's device, and the server has no key that can invent an item Ada can unlock.

## Clients

Both clients consume `/api/v1` only — no duplicated business logic.

### Console (web)

```powershell
cd apps\console
npm install
npm run dev
```

Open `http://localhost:3000/login`.

Vault cryptography tests: `npm run test:vault` (after `npm install`).

### Family app (Android)

The app uses native code (libsodium for the vault), so it runs as a **development build**, not in Expo Go. Expo Go still opens the rest of the app, but the vault screen says it needs the development build.

```powershell
cd apps/family
npm install
npx expo run:android      # first time, or after native dependencies change: builds and installs the app
npx expo start            # later: starts the bundler; open the installed FamilyOS app
```

- `expo run:android` needs Android Studio (SDK and an emulator or a USB-connected phone). `expo run:ios` needs a Mac with Xcode. Alternatively, build in the cloud with EAS (`eas build --profile development`).
- The app id is `com.familyos.app` (`app.json`); change it before any store release.
- Set `EXPO_PUBLIC_API_BASE_URL` if the device cannot reach `localhost` (for an Android emulator, `http://10.0.2.2:8000/api/v1`).
- Biometric vault unlock needs a fingerprint or face enrolled on the device.
- Signing in with the phone's own lock needs a screen lock on the phone. It is offered once after a password sign-in, and is under Me afterwards. The console's Security page shows which phones use it.

### Family Circle and FamilyAI (Android)

The same steps, from `apps/outsider` and `apps/familyai`. FamilyAI links to the family app only when both are signed with the
same key, which development builds are.

## Email and push delivery

Nothing leaves the platform unless configured. Emails and phone notifications
never include a notification's contents, only its generic preview and a link.

| Variable | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | empty | The whole database address in one, instead of the `POSTGRES_*` settings. |
| `SETUP_CODE` | empty | Opens the first-run page on a new server: 12 characters or more. Unused afterwards. |
| `HOME_CURRENCY`, `HOME_DIAL_CODE` | `USD`, empty | Where the family lives ([setup/region.md](setup/region.md)). |
| `EMAIL_PROVIDER`, `EMAIL_API_KEY` | empty | Email through a provider's web API ([setup/email.md](setup/email.md)). |
| `EMAIL_HOST` | empty | SMTP server. Empty: emails are printed to the backend console (development). |
| `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS` | 587, empty, empty, true | SMTP login. |
| `DEFAULT_FROM_EMAIL` | `FamilyOS <no-reply@localhost>` | Sender. |
| `WEB_APP_URL` | `http://localhost:3000` | Used in links (password reset, notifications). |
| `PUSH_PROVIDER` | empty | `expo` to send phone notifications through Expo. |
| `EXPO_ACCESS_TOKEN` | empty | Optional Expo access token. |
| `PASSWORD_RESET_MINUTES` | 30 | Reset link lifetime. |

People turn email/push on themselves under Security, after verifying an
address. Security officers (`d13.recovery.assist`) handle assisted recovery.

## Operations baselines

- Backup/recovery checklist: `docs/backup-recovery.md` (`python manage.py backup_status`)
- Logging baseline: `docs/logging-monitoring.md` (`LOG_LEVEL` env var)
