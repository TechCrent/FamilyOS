# Logging, monitoring and health checks

## Environments (D20 §3)

`APP_ENVIRONMENT` is one of `development`, `testing`, `staging` or `production`. **Staging and production refuse to start** if:
- `DJANGO_DEBUG` is on;
- the secret key is a placeholder or shorter than 40 characters;
- `DJANGO_ALLOWED_HOSTS` is `*` or empty;
- no platform keys are configured.

Development and testing only warn. The rules are in `backend/apps/departments/ops/environment.py`.

## Health (D20 §10)

| What | Who | Notes |
|---|---|---|
| `GET /api/v1/health/` | anyone | Liveness: the process is up |
| `GET /api/v1/health/ready/` | anyone | Readiness: database reachable and migrations applied. Returns 200 or 503 with reasons only. Used by the Docker Compose backend health check. |
| `GET /api/v1/ops/status/` | technical operators | Every component check, live |
| `POST /api/v1/ops/checks/run/` | technical operators | Run the checks and store the results. `{"service": "email"}` checks one card alone. |
| `GET /api/v1/ops/health-history/` | technical operators | Stored results, kept `HEALTH_HISTORY_DAYS` (default 7) |
| `python manage.py ops_check [--record]` | the server's shell | The same checks in the terminal. Exits 1 if anything is down. |

**Checks:**
- configuration for the environment;
- database (version, latency, pending migrations);
- Redis;
- Celery workers;
- file storage (writable, free space);
- platform keys (key ids only, never key material);
- the Python runtime;
- email: how many went out in the last 24 hours, sign-in and reset codes included, and how the newest one ended;
- push notifications: the same;
- FamilyAI: whether its service answers and takes the key, by a free request, and how the newest question ended;
- the console, at `WEB_APP_URL`.

**What works now comes from the newest result.** A failed email stops counting as a problem once one goes out.

Celery beat records a snapshot every 5 minutes. The worker can't see the web server's settings or disk, so the web server
records those itself when it is asked whether it is ready, and the worker calls it through `WEB_APP_URL` to see that it
answers. Connection URLs are reported without credentials.

## Infrastructure inventory (D20 §4)

`GET/POST /api/v1/ops/inventory/` and `PATCH /api/v1/ops/inventory/<id>/`:
- **Discovered components** are kept current by the health checks. Only the responsible person and notes can be edited.
- **Operators can record components the checks can't see:** a router, a backup disk, a domain. Locations with credentials in them are refused.

## Logging (D20 §11)

- **One request id per request.** It comes from `X-Request-ID` if the caller sends a safe one, otherwise it's generated. It appears on every log line, in audit records and in the response header.
- **One log line per request:** method, path, status and duration. The query string is never logged, because it can carry tokens. `REQUEST_LOG_LEVEL=WARNING` keeps only failures.
- **`LOG_FORMAT=json`** writes one JSON object per line, for log collection.
- **Secrets are scrubbed from every log line** as a safety net (D20 rule 9): passwords, passphrases, tokens, API keys, `Authorization` headers, cookies and long encoded blobs. Code should still never log such values.

## Background jobs

The Records tab lists every job the worker does by itself: how often it runs, when it last ran, and whether it is late. A run
that never finished shows as cut off, for example by a restart. Records of runs that worked are kept 2 days and failed ones 14,
but the newest success of each job always stays.

## Technical operators

A technical operator is an account with `is_staff`, which is a technical flag only. It opens the Operations page (web, `/command-centre/operations`) and the `/api/v1/ops/` endpoints. **It grants no access to family, business or personal records** (D20 rules 2, 4, 17; tested). Every operator action is audited under D20.

## Not yet (later D20 phases)

- controlled deployments and CI/CD;
- database and migration operations;
- automated, verified backups and restore tests;
- incidents;
- just-in-time privileged access;
- dependency monitoring;
- remote hosting.
