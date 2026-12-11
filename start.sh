#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

docker compose version >/dev/null
docker info >/dev/null
[[ -f .env ]] || ./scripts/init-env.sh

docker compose up -d --wait db
tables=$(docker compose exec -T db sh -ec '
  psql -qAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" \
    -c "select count(*) from pg_tables where schemaname = '\''public'\''"
')

if [[ "$tables" == 0 ]]; then
  ./restore.sh portable/activation-demo.tar.gz
else
  docker compose up -d --build --wait
fi

docker compose exec -T backend python -m app.manage portable
echo "Activation AI: http://$(docker compose port frontend 80)"
echo "Имитатор: http://$(docker compose port simulator 8010)"
echo "Логины: analyst и admin. Пароли ANALYST_PASSWORD и ADMIN_PASSWORD находятся в локальном .env."
