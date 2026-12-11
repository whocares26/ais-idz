#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -f .env ]] || ./scripts/init-env.sh
mkdir -p "$(docker compose config --format json | python3 scripts/artifact-dir.py)"
docker compose up -d --build --wait
docker compose run --rm tools python -m app.manage seed
docker compose run --rm tools python -m app.manage source --name "Тендерный сервис · браузер"
docker compose run --rm tools python -m simulator.main generate
if [[ "${1:-}" != "--keep-model" ]]; then
  docker compose run --rm tools python -m app.train
fi
