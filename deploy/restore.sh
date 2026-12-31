#!/usr/bin/env bash
# Puts a backup back: bash deploy/restore.sh backups/guests-2027-01-31.sql.gz
# This replaces all guests, likes and hidden movies that are there now.
set -euo pipefail
cd "$(dirname "$0")/.."
file=${1:?Which backup? For example: bash deploy/restore.sh backups/guests-2027-01-31.sql.gz}
gunzip -t "$file"

# Whatever happens, the website comes back
trap 'docker compose up -d' EXIT
docker compose stop caddy api stream retrain
docker compose up -d --wait db redis
# All or nothing, so if this fails the old data is still there
gunzip -c "$file" | docker compose exec -T db psql -q -v ON_ERROR_STOP=1 --single-transaction >/dev/null
docker compose exec -T redis redis-cli FLUSHALL
docker compose run --rm retrain python retrain.py --memory 1g
echo "Restored $file"
