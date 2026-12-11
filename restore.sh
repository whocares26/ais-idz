#!/usr/bin/env bash
set -euo pipefail
umask 077
if [[ $# -lt 1 || $# -gt 2 || ( $# == 2 && $2 != "--replace" ) ]]; then
  echo "Использование: ./restore.sh АРХИВ [--replace]" >&2
  exit 2
fi
archive=$(realpath "$1")
cd "$(dirname "$0")"
artifact_dir=$(docker compose config --format json | python3 scripts/artifact-dir.py)
stage=$(mktemp -d .activation-restore.XXXXXXXX)
trap 'rm -rf -- "$stage"' EXIT
mkdir "$stage/artifacts"
python3 scripts/unpack_backup.py "$archive" "$stage" outer
(cd "$stage" && sha256sum -c SHA256SUMS)
python3 scripts/unpack_backup.py "$stage/artifacts.tar.gz" "$stage/artifacts" inner
while IFS= read -r path; do
  [[ "$path" =~ ^runs/[a-zA-Z0-9-]+/pipeline\.joblib$ && -s "$stage/artifacts/$path" ]] || {
    echo "Отсутствует модель из архива: $path" >&2; exit 1;
  }
done < "$stage/models.txt"
expected=$(<"$stage/observation.txt")
configured=$(docker compose config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["services"]["backend"]["environment"]["OBSERVATION"])')
[[ "$expected" == "$configured" ]] || { echo "Установите OBSERVATION=$expected в .env назначения." >&2; exit 1; }
docker compose up -d --wait db
running=$(docker compose ps --status running --services)
docker compose stop simulator frontend backend
restore_on_error() {
  local code=$?
  if [[ $code != 0 ]]; then
    if [[ -d "$stage/original" ]]; then
      if [[ -d "$artifact_dir" ]]; then mv "$artifact_dir" "$stage/failed"; fi
      mv "$stage/original" "$artifact_dir"
    fi
    if [[ "$running" == *backend* ]]; then
      docker compose start backend
    fi
    if [[ "$running" == *frontend* ]]; then
      docker compose start frontend
    fi
    if [[ "$running" == *simulator* ]]; then
      docker compose start simulator
    fi
  fi
  rm -rf -- "$stage"
}
trap restore_on_error EXIT
tables=$(docker compose exec -T db sh -ec 'psql -qAt -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "select count(*) from pg_tables where schemaname = '\''public'\''"')
if [[ "$tables" != 0 && "${2:-}" != "--replace" ]]; then
  echo "База назначения содержит таблицы. Для явной замены требуется --replace." >&2
  exit 1
fi
mkdir -p "$artifact_dir"
mv "$artifact_dir" "$stage/original"
mv "$stage/artifacts" "$artifact_dir"
docker compose exec -T db sh -ec 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --no-owner --no-acl --clean --if-exists --single-transaction --exit-on-error' < "$stage/postgres.dump"
trap 'rm -rf -- "$stage"' EXIT
echo "База, модель с препроцессором и артефакты восстановлены."
docker compose up -d --build --wait
