#!/usr/bin/env bash
# Container entrypoint.
# The web service sets RUN_BOOTSTRAP=1 to apply migrations + collect static
# once. Celery worker/beat containers leave it unset so they don't race on
# migrations or duplicate work — they just exec their command.
set -euo pipefail

if [ "${RUN_BOOTSTRAP:-0}" = "1" ]; then
    echo "==> Applying database migrations"
    python manage.py migrate --noinput

    echo "==> Collecting static files"
    python manage.py collectstatic --noinput
fi

echo "==> Starting: $*"
exec "$@"
