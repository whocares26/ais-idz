#!/usr/bin/env bash
set -euo pipefail
umask 077
archive="${1:-backups/activation-$(date -u +%Y%m%dT%H%M%SZ).tar.gz}"
cd "$(dirname "$0")"
artifact_dir=$(docker compose config --format json | python3 scripts/artifact-dir.py)
[[ ! -e "$archive" ]] || { echo "Архив уже существует: $archive" >&2; exit 1; }
mkdir -p "$(dirname "$archive")"
stage=$(mktemp -d)
partial=$(mktemp "$(dirname "$archive")/.activation-backup.XXXXXXXX")
trap 'rm -rf -- "$stage"; rm -f -- "$partial"' EXIT
docker compose up -d --wait db
docker compose exec -T db sh -ec 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --no-owner --no-acl --exclude-table-data=public.sessions' > "$stage/postgres.dump"
docker compose exec -T db sh -ec 'psql -qAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select artifact from model_runs order by id"' > "$stage/models.txt"
while IFS= read -r path; do
  [[ -f "$artifact_dir/$path" ]] || { echo "Нет артефакта $path" >&2; exit 1; }
done < "$stage/models.txt"
docker compose config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["services"]["backend"]["environment"]["OBSERVATION"])' > "$stage/observation.txt"
tar --exclude='./runs/.staging-*' -C "$artifact_dir" -czf "$stage/artifacts.tar.gz" .
(cd "$stage" && sha256sum postgres.dump artifacts.tar.gz models.txt observation.txt > SHA256SUMS)
tar -C "$stage" -czf "$partial" postgres.dump artifacts.tar.gz models.txt observation.txt SHA256SUMS
ln -- "$partial" "$archive"
echo "Архив создан: $archive"
