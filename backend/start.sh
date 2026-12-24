#!/bin/sh
# Starts one part of FamilyOS, on any host that runs the backend image (docs/hosting.md):
#
#   sh start.sh web        the API: applies database migrations, then serves on $PORT (8000 if not set)
#   sh start.sh worker     background jobs
#   sh start.sh scheduler  the clock that starts the timed jobs; run exactly one
#   sh start.sh jobs       worker and scheduler in one process, for a small server; run exactly one
set -eu

role="${1:?say web, worker, scheduler or jobs}"

# Some hosts mount the files volume owned by root. If the host starts this as root, hand the volume to the app user
# and carry on as that ordinary user. When started as an ordinary user, as the image does by default, this is skipped.
if [ "$(id -u)" = "0" ]; then
  if [ -d /app/media ]; then chown -R app:app /app/media; fi
  exec setpriv --reuid=app --regid=app --init-groups sh "$0" "$role"
fi

# Wait for the web part to apply this release's migrations, so no job runs against the old tables.
wait_for_migrations() {
  until python manage.py migrate --check >/dev/null 2>&1; do
    echo "$role: waiting for the web service to apply migrations"
    sleep 10
  done
}

case "$role" in
  web)
    python manage.py migrate --noinput
    # Threads, so a slow download neither holds up everyone else nor hits the timeout.
    exec gunicorn config.wsgi:application \
      --bind "0.0.0.0:${PORT:-8000}" \
      --workers "${WEB_CONCURRENCY:-2}" \
      --worker-class gthread \
      --threads "${WEB_THREADS:-8}" \
      --timeout 60 \
      --access-logfile -
    ;;
  worker)
    wait_for_migrations
    exec celery -A config worker --concurrency "${CELERY_CONCURRENCY:-2}" -l info
    ;;
  # The scheduler keeps its timetable in memory. Kept in a file, a clash over the file could stop it.
  scheduler)
    wait_for_migrations
    exec celery -A config beat --scheduler celery.beat.Scheduler -l info
    ;;
  jobs)
    wait_for_migrations
    exec celery -A config worker --beat --scheduler celery.beat.Scheduler \
      --concurrency "${CELERY_CONCURRENCY:-2}" -l info
    ;;
  *)
    echo "start.sh: unknown role '$role' (say web, worker, scheduler or jobs)" >&2
    exit 64
    ;;
esac
