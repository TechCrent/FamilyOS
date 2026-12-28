# Hosting FamilyOS anywhere

FamilyOS isn't tied to a hosting company. This page lists what any host must provide, so you can choose one or combine
several. To run everything on one Linux server, at a VPS company or at home, follow [hosting.md](hosting.md) instead.

## What you need

| Part | What it needs |
|---|---|
| API | Runs the image built from `backend/Dockerfile` all the time, with HTTPS in front |
| Jobs | The same image, started with `sh start.sh jobs`. No public address. **Exactly one copy** |
| Database | PostgreSQL 16 |
| Queue | Redis 7, or a service that speaks its protocol, kept private |
| Files | A disk mounted on the API at `/app/media` that **survives restarts and new versions** |
| Console | Any host that can run a Next.js app: `apps/console/Dockerfile`, or a Next.js platform pointed at `apps/console` |

About 2 GB of memory in total is a sensible start for one family.

**Check before you choose a host:**

- Does the API stay awake? Hosts that put idle apps to sleep delay sign-ins, and the jobs part must never sleep.
- Does the disk persist? Without one, uploaded documents and photos disappear at the next deploy.
- Does the free database last? Jobs use the database every minute, so one that is billed by active time never rests.
- Can you download backups of both the database and the files?
- Does it allow outgoing SMTP? If not, use an email provider's web API ([setup/email.md](setup/email.md)).
- Which country is the data kept in, and can you set a spending limit?

## Start commands

| Part | Command |
|---|---|
| API | `sh start.sh web` (the image's default). Applies database changes, then serves on `PORT` |
| Jobs, in one | `sh start.sh jobs` |
| Jobs, separately | `sh start.sh worker` and one `sh start.sh scheduler` |

Health check: `/api/v1/health/ready/` on the API. Allow several minutes for the very first start, which creates every
table. If your host's check uses its own host name, add that name to `DJANGO_ALLOWED_HOSTS`.

If the files disk is owned by root, let the host start the API as root: `start.sh` hands the disk to the app's ordinary
user and then runs as that user.

## Settings

Set these on the API **and** the jobs part. Type secrets into the host's own settings page; never commit them.

| Setting | Value |
|---|---|
| `APP_ENVIRONMENT` | `production` |
| `DJANGO_DEBUG` | `false` |
| `DJANGO_SECRET_KEY` | a long random value: `python -c "import secrets; print(secrets.token_urlsafe(50))"` |
| `PLATFORM_KEYS` | `{"active": "<name>", "keys": {"<name>": "<key>"}}` on one line, from `python manage.py generate_platform_key`. Keep a copy away from the host: without it, encrypted data can't be read |
| `SETUP_CODE` | 12 characters or more, known only to you. Delete it after set-up |
| `DJANGO_ALLOWED_HOSTS` | the API's host name |
| `CSRF_TRUSTED_ORIGINS` | the console's address, with `https://` |
| `WEB_APP_URL` | the console's address, with `https://` |
| `TRUSTED_PROXY_COUNT` | how many proxies are in front of the API, usually `1`. Too high a number lets people fake their address |
| `DATABASE_URL` | `postgres://user:password@host:5432/name`. Or set `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD` |
| `REDIS_URL` | the Redis address, ending in `/0` |
| `CACHE_USE_REDIS` | `true` |
| `CELERY_BROKER_URL` | the Redis address, ending in `/1` |
| `CELERY_RESULT_BACKEND` | the Redis address, ending in `/2` |
| `EMAIL_PROVIDER` | or SMTP: see [setup/email.md](setup/email.md) |
| `HOME_CURRENCY` | see [setup/region.md](setup/region.md) |

If your Redis has only one database, give all three the same address.

To name the server and list your bills on the Operations page, see [setup/operations.md](setup/operations.md).

To make the platform key without installing Python, build the backend image and ask it (nothing is stored):

```sh
docker build -t familyos-backend backend
docker run --rm -e DJANGO_DEBUG=true familyos-backend python manage.py generate_platform_key
```

Optional, for small or busy servers:

| Setting | If not set |
|---|---|
| `PORT` | `8000`. Many hosts set it themselves |
| `WEB_CONCURRENCY` | 2 processes |
| `WEB_THREADS` | 8 threads in each |
| `CELERY_CONCURRENCY` | 2 jobs at once |

## The console

The browser should only ever see the console's address, so the sign-in cookie stays first-party. Two ways:

- **One address for both:** a proxy sends `/api/` to the API and everything else to the console, as `deploy/Caddyfile`
  does. The console needs no setting.
- **Two addresses:** build the console with `API_PROXY_TARGET` set to the API's address, for example
  `https://api.example.com`. The console passes `/api/v1/` on. It is read when the console is **built**, so rebuild
  after changing it.

With two addresses, the API sees the console's server rather than each person's address, so sign-in limits count all
console users together.

## First sign-in

Open the console. A new server shows the set-up page: enter your `SETUP_CODE`, name the family, add yourself, choose your
two sign-ins, scan the authenticator code and save the recovery codes. The page then closes for good.

## The phone apps

Build them with your API's address: `EXPO_PUBLIC_API_BASE_URL=https://<API address>/api/v1`. See
[hosting.md](hosting.md#the-phone-apps).

## The family app in a browser

Optional. Any host for plain files, with `/api/v1/` sent on to the API: [setup/web-app.md](setup/web-app.md#on-a-hosting-platform).

## Backups

Whatever the host, keep a copy somewhere else: the database (`pg_dump`), the files in `/app/media`, and your
`PLATFORM_KEYS`, stored apart from the other two. The server can copy the first two by itself every night, encrypted, to any
storage with an S3 address: see [backup-recovery.md](backup-recovery.md). Try a restore before you rely on it.

## Moving

Nothing here locks you in. Restore the database dump on the new host, copy `/app/media`, use the same `PLATFORM_KEYS`, and
rebuild the phone apps if the address changed. Using your own domain from the start avoids that rebuild.
