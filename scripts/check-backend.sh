#!/bin/sh
set -eu
cd "$(dirname "$0")/../backend"
export APP_ENV=test
case "${1:-}" in
  --unit) export DATABASE_URL="postgresql+psycopg://localhost:1/nova_test"; set -- --ignore=tests/integration ;;
  "") : "${DATABASE_URL:?Specify a separate disposable PostgreSQL database ending in _test}" ;;
  *) echo 'Usage: scripts/check-backend.sh [--unit]' >&2; exit 2 ;;
esac
test -s ../frontend/dist-diagnostics/diagnostics.js || (cd ../frontend && pnpm build:diagnostics)
uv run --frozen ruff check app tests alembic
uv run --frozen pytest -q "$@"
