#!/usr/bin/env bash
# Deploy: builds and starts the given commit, waits for the health check, and records the release.
# If the new version isn't healthy it goes back to the previous code. Run on the server from the repo root:
#   deploy/deploy.sh <branch, tag or commit>       (the GitHub "Deploy" workflow runs this for you)
#
# Rollback restores the code only. Database migrations stay applied, so each release must keep working with
# the previous code (add before you remove). A copy of the database is kept in backups/ before every deploy.
set -euo pipefail

REF="${1:?usage: deploy/deploy.sh <branch, tag or commit>}"
case "$REF" in -*) echo "Unexpected ref"; exit 1;; esac
COMPOSE="docker compose -f deploy/compose.prod.yml --env-file deploy/.env.production"
setting() { grep -E "^$1=" deploy/.env.production | tail -1 | cut -d= -f2- | tr -d '\r'; }
# The family app in a browser is a part of its own, started only when its address is set (docs/setup/web-app.md).
MAIN_PARTS="$COMPOSE"
choose_parts() {
  COMPOSE="$MAIN_PARTS"
  if [ -n "$(setting FAMILY_WEB_ORIGIN)" ] && [ -f deploy/compose.web.yml ]; then
    COMPOSE="${MAIN_PARTS/compose.prod.yml/compose.prod.yml -f deploy/compose.web.yml}"
  fi
}
healthy() { $COMPOSE exec -T backend python healthcheck.py 2>/dev/null; }
PREVIOUS="$(git rev-parse --short HEAD)"

git fetch --quiet --tags origin
# A branch name means the newest fetched commit on it, not a stale local copy.
if git rev-parse --verify -q "origin/$REF" >/dev/null; then TARGET="origin/$REF"; else TARGET="$REF"; fi
git checkout --quiet --detach "$TARGET"
choose_parts
RELEASE="$(git rev-parse --short HEAD)"
SUMMARY="$(git log -1 --pretty=%s)"
export RELEASE

echo "Building $RELEASE"
$COMPOSE build
$COMPOSE up -d db redis

# A copy of the database before migrations run, kept on the server (the five newest are kept).
mkdir -p backups
until $COMPOSE exec -T db pg_isready -q; do sleep 2; done
$COMPOSE exec -T db pg_dump -U "$(setting POSTGRES_USER)" -d "$(setting POSTGRES_DB)" --format=custom \
  > "backups/pre-deploy-$(date -u +%Y%m%dT%H%MZ)-$RELEASE.dump"
ls -1t backups/pre-deploy-*.dump | tail -n +6 | xargs -r rm -f

# On the very first deploy the Operations tables don't exist yet, so this may fail; it's recorded again below.
$COMPOSE run --rm --no-deps backend python manage.py record_release --release "$RELEASE" --summary "$SUMMARY" 2>/dev/null || true
$COMPOSE up -d --remove-orphans

echo "Waiting for the health check"
for _ in $(seq 1 40); do
  if healthy; then
    $COMPOSE exec -T backend python manage.py record_release --release "$RELEASE" --complete 2>/dev/null || {
      $COMPOSE exec -T backend python manage.py record_release --release "$RELEASE" --summary "$SUMMARY" &&
      $COMPOSE exec -T backend python manage.py record_release --release "$RELEASE" --complete; } || true
    $COMPOSE exec -T backend python manage.py ops_check --record || true
    docker image prune -f --filter "until=720h" >/dev/null || true
    echo "Deployed $RELEASE"
    exit 0
  fi
  sleep 5
done

echo "$RELEASE didn't become healthy; going back to $PREVIOUS"
$COMPOSE exec -T backend python manage.py record_release --release "$RELEASE" --rollback "health check failed after deploy" || true
git checkout --quiet --detach "$PREVIOUS"
if [ ! -f deploy/compose.prod.yml ] || [ ! -f backend/healthcheck.py ]; then
  echo "The previous version ($PREVIOUS) predates this deploy setup and can't be started this way."
  echo "Fix the problem and deploy a newer commit. The database copy from before this deploy is in backups/."
  exit 1
fi
choose_parts
RELEASE="$PREVIOUS" $COMPOSE up -d --build --remove-orphans
exit 1
