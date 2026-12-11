#!/bin/sh
# Run on the VPS to apply pending database migrations inside the running backend container, then show the version.
#   cd ~/apps/onegemmy && sh scripts/vps-migrate.sh            (finds the backend container)
#   sh scripts/vps-migrate.sh <container-name>                 (or name it)
# Deploying the backend also migrates on start (backend/docker-entrypoint.sh); this is for running it on its own.
set -e
C="${1:-$(docker ps --format '{{.Names}}' | grep -iE 'production-api|backend' | head -1)}"
if [ -z "$C" ]; then
  echo "No running backend container found. Run: docker ps   then: sh scripts/vps-migrate.sh <container-name>"
  exit 1
fi
echo "Running migrations in container: $C"
docker exec "$C" uv run alembic upgrade head
echo "Database is now at:"
docker exec "$C" uv run alembic current
