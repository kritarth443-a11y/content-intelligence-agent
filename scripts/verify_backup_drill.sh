#!/usr/bin/env bash
set -euo pipefail

# Non-destructive backup verification drill against an isolated staging database.
# Usage: SOURCE_DATABASE_URL=... DRILL_DATABASE_URL=... ./scripts/verify_backup_drill.sh

: "${SOURCE_DATABASE_URL:?SOURCE_DATABASE_URL must be set}"
: "${DRILL_DATABASE_URL:?DRILL_DATABASE_URL must be set}"

if [ "${SOURCE_DATABASE_URL}" = "${DRILL_DATABASE_URL}" ]; then
  echo "[drill] Refusing to run restore drill against SOURCE_DATABASE_URL!" >&2
  exit 2
fi

TMP_DIR="$(mktemp -d)"
trap 'rm -rf "${TMP_DIR}"' EXIT

DATABASE_URL="${SOURCE_DATABASE_URL}" BACKUP_DIR="${TMP_DIR}" RETENTION_DAYS=0 \
  "$(dirname "$0")/backup_postgres.sh"

LATEST_DUMP="$(find "${TMP_DIR}" -maxdepth 1 -name 'cia_pg_*.dump' | head -n 1)"
if [ -z "${LATEST_DUMP}" ]; then
  echo "[drill] Failed to locate generated dump file." >&2
  exit 1
fi

TARGET_DATABASE_URL="${DRILL_DATABASE_URL}" CONFIRM_RESTORE=yes \
  "$(dirname "$0")/restore_postgres.sh" "${LATEST_DUMP}"

PG_DRILL_URI="${DRILL_DATABASE_URL/postgresql+asyncpg:\/\//postgresql:\/\/}"
ROW_CHECK="$(psql "${PG_DRILL_URI}" -tAc "SELECT table_name FROM information_schema.tables WHERE table_schema='public' AND table_name='alembic_version';")"
if [ "${ROW_CHECK}" != "alembic_version" ]; then
  echo "[drill] Verification query failed: alembic_version table missing after restore." >&2
  exit 1
fi

echo "[drill] Backup & restore verification drill PASSED."
