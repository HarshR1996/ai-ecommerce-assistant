#!/bin/sh
set -e

case "$1" in
  api)
    echo "Running migrations..."
    alembic upgrade head
    echo "Starting API server..."
    exec uvicorn app.main:app --host 0.0.0.0 --port 8000
    ;;
  worker-listing)
    exec celery -A app.workers.celery_app worker \
      --queues=listing_queue \
      --concurrency="${CELERY_CONCURRENCY:-4}" \
      --loglevel="${CELERY_LOGLEVEL:-info}" \
      --hostname=listing@%h
    ;;
  worker-image)
    exec celery -A app.workers.celery_app worker \
      --queues=image_queue \
      --concurrency="${CELERY_CONCURRENCY:-2}" \
      --loglevel="${CELERY_LOGLEVEL:-info}" \
      --hostname=image@%h
    ;;
  worker-batch)
    exec celery -A app.workers.celery_app worker \
      --queues=batch_queue \
      --concurrency="${CELERY_CONCURRENCY:-2}" \
      --loglevel="${CELERY_LOGLEVEL:-info}" \
      --hostname=batch@%h
    ;;
  migrate)
    exec alembic upgrade head
    ;;
  *)
    exec "$@"
    ;;
esac
