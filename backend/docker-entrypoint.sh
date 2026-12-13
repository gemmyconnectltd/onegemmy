#!/bin/sh
# Runs on every container start (every deploy): apply any pending migrations
# before serving traffic, so deployed code and the live schema can never
# drift out of sync again. `alembic upgrade head` is a no-op if already
# current, so this is safe to run unconditionally, including locally.
set -e

echo "Running database migrations..."
uv run alembic upgrade head

# The data repair is idempotent and may take a while on a large database: it runs in the background, after the server is up, so it
# never delays startup or the health check. Its outcome is in the container log ("Data repair ...").
(
  sleep 20
  echo "Data repair: starting (idempotent)"
  if uv run python -m scripts.backfill_manufacturing_round2; then echo "Data repair: done"; else echo "Data repair: FAILED (the server keeps running)"; fi
  uv run python -m scripts.import_website_content || echo "Website content import: FAILED (the website keeps its built-in content)"
  uv run python -m scripts.backfill_tax_ledger || echo "Tax setup: FAILED (Tax Management sets each business up when first opened)"
) &

echo "Starting server..."
exec uv run uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
