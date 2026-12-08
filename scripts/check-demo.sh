#!/usr/bin/env sh
set -eu

docker compose run --rm --no-deps api ruff check --no-cache .
docker compose run --rm --no-deps api pytest -q -p no:cacheprovider
curl -fsS "http://127.0.0.1:${DATAGHOR_API_PORT:-8000}/api/v1/health"
curl -fsS "http://127.0.0.1:${DATAGHOR_WEB_PORT:-3000}/" >/dev/null
