#!/usr/bin/env bash
set -euo pipefail

# PostgreSQL compressed backup script for Content Intelligence Agent.
# Usage: DATABASE_URL=... BACKUP_DIR=/var/backups/cia ./scripts/backup_postgres.sh

: "${DATABASE_URL:?DATABASE_URL environment variable must be set}"
BACKUP_DIR="${BACKUP_DIR:-./backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/cia_pg_${TIMESTAMP}.dump"
SHA_FILE="${OUT_FILE}.sha256"

# Strip SQLAlchemy driver suffix if provided
PG_URI="${DATABASE_URL/postgresql+asyncpg:\/\//postgresql:\/\/}"

mkdir -p "${BACKUP_DIR}"
chmod 700 "${BACKUP_DIR}"

echo "[backup] Starting pg_dump -> ${OUT_FILE}"
pg_dump --format=custom --no-owner --no-privileges --file="${OUT_FILE}" "${PG_URI}"

if command -v sha256sum >/dev/null 2>&1; then
  sha256sum "${OUT_FILE}" > "${SHA_FILE}"
else
  shasum -a 256 "${OUT_FILE}" > "${SHA_FILE}"
fi

echo "[backup] Backup complete: $(wc -c < "${OUT_FILE}") bytes"

if [ "${RETENTION_DAYS}" -gt 0 ]; then
  find "${BACKUP_DIR}" -type f -name 'cia_pg_*.dump*' -mtime "+${RETENTION_DAYS}" -delete
fi
