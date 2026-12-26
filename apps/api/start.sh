#!/bin/sh
# For hosts without a separate migration step (render.yaml). Compose runs migrations as its own job.
set -e
alembic upgrade head
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
