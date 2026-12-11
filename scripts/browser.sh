#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for name in ADMIN_PASSWORD ANALYST_PASSWORD WEB_PORT; do
  value=$(sed -n "s/^$name=//p" .env | head -n 1)
  export "$name=$value"
done
if [[ "${BROWSER_NATIVE:-0}" == 1 ]]; then
  export BROWSER_URL="${BROWSER_URL:-http://localhost:${WEB_PORT:-18080}}"
  cd frontend
  exec npx playwright test --workers=1 --timeout=90000 "$@"
fi
container=$(docker compose ps -q frontend)
network=$(docker inspect "$container" --format '{{range $key, $_ := .NetworkSettings.Networks}}{{$key}}{{end}}')
export BROWSER_URL="${BROWSER_URL:-http://frontend}"
mkdir -p tender-artifacts/screenshots frontend/test-results
export SIMULATOR_URL="${SIMULATOR_URL:-http://simulator:8010}"
docker run --rm --init --ipc=host --entrypoint /bin/bash --network "$network" --user "$(id -u):$(id -g)" \
  -e BROWSER_URL -e SIMULATOR_URL -e ADMIN_PASSWORD -e ANALYST_PASSWORD -e npm_config_cache=/tmp/npm-activation \
  -v "$PWD:/workspace" -w /workspace/frontend mcr.microsoft.com/playwright:v1.56.1-noble \
  -ec 'test -s "$(command -v node)" && node --version && npm ci --no-audit --no-fund && exec npx playwright test --workers=1 --timeout=90000 "$@"' browser "$@"
