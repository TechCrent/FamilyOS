# Hosting FamilyOS

One way to host FamilyOS: everything on one Linux server, from any VPS company or at home. To use hosting
platforms instead, or to mix them, see [hosting-platforms.md](hosting-platforms.md).

How the family's own server is set up, deployed, backed up and restored. Everything here runs on one
small Linux server. The files are in `deploy/` and `.github/workflows/`.

## What runs

| Part | What it does |
|---|---|
| Caddy | The only thing open to the internet (ports 80 and 443). Gets and renews the HTTPS certificate by itself. Sends `/api/` and `/get/` (the apps' download link) to the backend and everything else to the console. Never serves the Django admin. |
| Backend | The Django API (gunicorn), for the phone apps and the console. Applies database migrations when it starts. |
| Worker and scheduler | Celery: sends email and push, and runs the nightly jobs (reminders, integrity checks, deadlines). |
| Console | The admin console (Next.js). |
| Family app in a browser | Optional, at an address of its own: [setup/web-app.md](setup/web-app.md). Started only when `FAMILY_WEB_ORIGIN` is set. |
| Postgres and Redis | The database and the job queue. Private to the server. |

The phones and the console use one address, for example `https://family.example.com`. The console and the
API share it, so the console's sign-in cookie stays first-party.

## What the owner provides

1. **A server.** A small VPS is enough for one family: 2 vCPU, 4 GB RAM, 40 GB disk, Ubuntu 24.04 LTS.
2. **A domain name**, with an `A` record pointing at the server's address (for example `family.example.com`).
3. **Off-server backup storage** that rclone supports: for example Backblaze B2, an S3 bucket, or Google Drive.
4. **An email service**, whichever you like ([setup/email.md](setup/email.md)) and, for push, the Firebase file in the app builds.

## First-time setup (once)

On the server, as a user who can run Docker:

```sh
# 1. Docker, git, gpg and rclone
curl -fsSL https://get.docker.com | sh
sudo apt-get install -y git gnupg rclone
sudo usermod -aG docker "$USER"   # then log out and back in

# 2. The code
sudo mkdir -p /srv/familyos && sudo chown "$USER" /srv/familyos
git clone https://github.com/<your-account>/FamilyOS.git /srv/familyos
cd /srv/familyos && git checkout main

# 3. Settings: fill in every value
cp deploy/env.production.example deploy/.env.production
chmod 600 deploy/.env.production
nano deploy/.env.production
```

Write values without quotes. Keep your domain first in `DJANGO_ALLOWED_HOSTS`: the health check uses it.

**4. The platform keys file.** It encrypts secrets such as authenticator seeds. Make it once:

```sh
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.production build backend
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.production run --rm --no-deps \
  -e APP_ENVIRONMENT=development -e DJANGO_DEBUG=true -e PLATFORM_KEYS_FILE= \
  backend python manage.py generate_platform_key
```

It prints one line such as `"k20261212": "…"`. Put it in `deploy/secrets/platform_keys` like this:

```json
{"active": "k20261212", "keys": {"k20261212": "…"}}
```

Then `chmod 640 deploy/secrets/platform_keys && sudo chown 10001:"$USER" deploy/secrets/platform_keys`.
**Keep a copy offline** (a password manager or a printed sheet in a safe). It is not in the backups on
purpose. Without it, a restored database can't read authenticator secrets.

**5. Backups storage:** run `rclone config` and create a remote (for example `offsite`). Then:

```sh
cp deploy/backup.env.example deploy/backup.env && chmod 600 deploy/backup.env
nano deploy/backup.env   # BACKUP_REMOTE=offsite:familyos, a long BACKUP_PASSPHRASE
```

The backup settings live in their own file so the app's containers never hold the key that opens the backups.
Keep a copy of the passphrase offline too.

**6. Start it:**

```sh
deploy/deploy.sh main
```

Open `https://<your domain>`. A new server shows the set-up page: enter the `SETUP_CODE` from your settings file, name
the family, add yourself, choose your two sign-ins, scan the authenticator code and save the recovery codes. The page
then closes for good, and you can empty `SETUP_CODE`.

Prefer the command line? This makes only the console account. Its password is printed once, so copy it straight into
a password manager:

```sh
docker compose -f deploy/compose.prod.yml --env-file deploy/.env.production exec backend \
  python manage.py create_console_holder <username> --legal-name "<full name>" --date-of-birth YYYY-MM-DD
```

Then sign in at `https://<your domain>` and set up the authenticator when it asks.

**7. Nightly backups.** Steps 5 and 7 use a script on this server. The server can also make its own copies, with settings
instead of `rclone` and `crontab`: compare the two in [backup-recovery.md](backup-recovery.md). For the script (`crontab -e`):

```cron
15 2 * * *  cd /srv/familyos && deploy/backup.sh >> /var/log/fos-backup.log 2>&1
```

**8. Deploys from GitHub** (optional, recommended):

- Make a deploy key on the server: `ssh-keygen -t ed25519 -f ~/.ssh/fos_deploy -N ""`, and add
  `~/.ssh/fos_deploy.pub` to `~/.ssh/authorized_keys`.
- In GitHub, under Settings > Secrets and variables > Actions, add:

  | Secret | Value |
  |---|---|
  | `DEPLOY_HOST` | the server's address |
  | `DEPLOY_USER` | the user above |
  | `DEPLOY_PATH` | `/srv/familyos` |
  | `DEPLOY_SSH_KEY` | the private key, `~/.ssh/fos_deploy` |
  | `DEPLOY_KNOWN_HOSTS` | the output of `ssh-keyscan <server address>` |

- Under Settings > Environments, create `production` and add yourself as a required reviewer, so each deploy
  needs your approval.

## Everyday

- **Tests:** run on GitHub for every push to `develop` or `main` (the CI workflow). Nothing deploys from a push.
- **Deploy:** in GitHub, open Actions > Deploy > Run workflow, and choose the branch or commit. Or, on the
  server, run `deploy/deploy.sh <branch or commit>`. Each deploy appears in the console under Operations >
  Releases.
- **Automatic rollback:** if the new version isn't healthy within about 3 minutes, the script puts the previous
  version back and records the release as rolled back. It rolls back the code only. Database changes stay, so
  migrations must keep working with the previous code (add before you remove).
- **Database copy before each deploy:** `backups/pre-deploy-<time>-<commit>.dump` on the server (the five newest
  are kept). If a release damaged data, restore that file as in "A real restore" below, skipping the download and
  decryption steps.
- **Health:** `docker compose -f deploy/compose.prod.yml --env-file deploy/.env.production exec backend python manage.py ops_check`.
- **Logs:** `docker compose -f deploy/compose.prod.yml --env-file deploy/.env.production logs -f backend`.

## Backups and restores

This is the script's way. For the server's own way, see [backup-recovery.md](backup-recovery.md).

- Every night: the database (`pg_dump`) and the uploaded files are encrypted with `BACKUP_PASSPHRASE`, copied
  to `BACKUP_REMOTE`, and recorded in Operations > Backups with their checksum. A failed run is recorded as
  failed. After a fully successful run, backups older than `BACKUP_KEEP_DAYS` (30, at least 7) are deleted from
  the off-server copy; a failed run deletes nothing, so failures can't wear the good backups away.
- **Test a restore monthly:** `deploy/restore-test.sh`. It loads the newest backup into a throwaway database,
  checks it, deletes it, and marks the backup "restore tested" in Operations. The live database is never
  touched.
- **A real restore** (a lost or broken server). On a fresh server, follow setup steps 1–5 with the same
  `platform_keys` file and passphrase, then:

  ```sh
  rclone copyto offsite:familyos/<date>/db.dump.gpg db.dump.gpg
  gpg -d -o db.dump db.dump.gpg
  docker compose -f deploy/compose.prod.yml --env-file deploy/.env.production up -d db
  docker compose -f deploy/compose.prod.yml --env-file deploy/.env.production cp db.dump db:/tmp/db.dump
  docker compose -f deploy/compose.prod.yml --env-file deploy/.env.production exec db \
    sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner /tmp/db.dump'
  rclone copyto offsite:familyos/<date>/media.tar.gz.gpg media.tar.gz.gpg
  gpg -d -o media.tar.gz media.tar.gz.gpg
  docker compose -f deploy/compose.prod.yml --env-file deploy/.env.production run --rm --no-deps \
    -v "$PWD":/restore backend tar -C /app -xzf /restore/media.tar.gz
  deploy/deploy.sh main
  ```

  Then delete the decrypted `db.dump` and `media.tar.gz` from the server.

## The phone apps

Release builds must point at the server. Build them with the address set:

```sh
EXPO_PUBLIC_API_BASE_URL=https://family.example.com/api/v1 npx expo run:android --variant release
```

Do this in `apps/family` and in `apps/outsider` (the Family Circle app). Development builds keep using the
laptop (`http://localhost:8000/api/v1` over USB).

**One build number.** Android only installs an update whose build number is higher. Before each release, run this once: it
raises all three apps together, and can set a new version name.

```sh
node scripts/release-number.mjs 1.1.0
```

## Security notes

- Only ports 22, 80 and 443 should be open. With ufw: `sudo ufw allow OpenSSH && sudo ufw allow 80,443/tcp && sudo ufw allow 443/udp && sudo ufw enable`.
- The server refuses to start with unsafe settings: debug on, the repository's placeholder secret key, `*`
  hosts, or no platform keys (D20 environment guard).
- Sign-in records use the real client address: only Caddy's `X-Forwarded-For` entry is believed
  (`TRUSTED_PROXY_COUNT=1`), so nobody can fake their address to dodge rate limits.
- The Django admin is not reachable from the internet. Use the console instead; for anything the console
  can't do, use `manage.py` commands on the server through `docker compose ... exec backend`.
- `deploy/.env.production`, `deploy/backup.env`, `deploy/secrets/`, `backups/` and any decrypted backups are never
  committed (`.gitignore`).
- The API's endpoint map (`/api/schema/`, `/api/docs/`) is served in development only.
- Each deploy needs your approval if you add yourself as a required reviewer of the `production` environment.
