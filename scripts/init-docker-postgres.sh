#!/usr/bin/env bash
set -euo pipefail

for migration in /nsu-migrations/*.sql; do
  psql -X --set=ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --file "$migration"
done

psql -X --set=ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB"   --set=api_password="$NSU_API_DB_PASSWORD" --set=worker_password="$NSU_WORKER_DB_PASSWORD" <<'SQL'
CREATE ROLE nsu_api LOGIN NOINHERIT PASSWORD :'api_password';
CREATE ROLE nsu_worker LOGIN NOINHERIT PASSWORD :'worker_password';
GRANT nsu_app TO nsu_api, nsu_worker;
GRANT nsu_dispatch TO nsu_worker;
SQL
