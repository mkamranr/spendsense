#!/bin/sh
# Roles: "api" (migrate, then serve), "worker" (background statement processing),
# "maintenance" (one housekeeping run, for cron). Anything else is executed as given.
set -e
case "$1" in
  api)
    alembic upgrade head          # as the owner role (SPENDSENSE_MIGRATION_DATABASE_URL)
    python -m app.db_roles        # least-privilege role for the app; row-level security
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000 \
      --proxy-headers --forwarded-allow-ips="*" --workers "${WEB_CONCURRENCY:-1}"
    ;;
  worker)
    exec dramatiq app.workers --processes "${WORKER_PROCESSES:-1}" --threads "${WORKER_THREADS:-2}"
    ;;
  maintenance)
    exec python -m app.maintenance
    ;;
  *)
    exec "$@"
    ;;
esac
