#!/usr/bin/env bash
set -euo pipefail

# PostgreSQL restore script from pg_dump custom-format archive.
# Usage: TARGET_DATABASE_URL=... CONFIRM_RESTORE=yes ./scripts/restore_postgres.sh /path/to/cia_pg.dump

if [ "$#" -lt 1 ]; then
  echo "Usage: TARGET_DATABASE_URL=... CONFIRM_RESTORE=yes $0 <dump_file>" >&2
  exit 2
fi

DUMP_FILE="$1"
: "${TARGET_DATABASE_URL:?TARGET_DATABASE_URL must be set}"
if [ "${CONFIRM_RESTORE:-}" != "yes" ]; then
  echo "[restore] Aborted: set CONFIRM_RESTORE=yes to confirm destructive restore." >&2
  exit 2
fi

if [ ! -f "${DUMP_FILE}" ]; then
  echo "[restore] Dump file not found: ${DUMP_FILE}" >&2
  exit 1
fi

SHA_FILE="${DUMP_FILE}.sha256"
if [ -f "${SHA_FILE}" ]; then
  echo "[restore] Verifying SHA-256 checksum..."
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum -c "${SHA_FILE}"
  else
    shasum -a 256 -c "${SHA_FILE}"
  fi
fi

PG_URI="${TARGET_DATABASE_URL/postgresql+asyncpg:\/\//postgresql:\/\/}"
echo "[restore] Restoring ${DUMP_FILE} into target database..."
pg_restore --clean --if-exists --no-owner --no-privileges --dbname="${PG_URI}" "${DUMP_FILE}"
echo "[restore] Completed cleanly."
