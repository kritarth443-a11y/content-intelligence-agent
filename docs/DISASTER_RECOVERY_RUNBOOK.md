# Disaster Recovery Runbook — Content Intelligence Agent

**Target Recovery Objectives (Engineering Design Targets — Pending Live Drill Verification):**
- **RPO:** <= 24 hours with daily automated `pg_dump` (<= 15 minutes with managed WAL/PITR)
- **RTO:** <= 60 minutes for full DB + container stack recovery

---

## 1. Automated PostgreSQL Backup (`scripts/backup_postgres.sh`)

- Produces compressed custom-format dumps (`pg_dump --format=custom --no-owner --no-privileges`) accompanied by `.sha256` checksum sidecars.
- Enforces `chmod 700` on backup directories and prunes archives older than `RETENTION_DAYS` (default `14`).
- Schedule daily off-box replication to encrypted R2/S3 bucket outside primary compute host.

## 2. Database Restore (`scripts/restore_postgres.sh`)

```bash
TARGET_DATABASE_URL="$TARGET_DB" CONFIRM_RESTORE=yes ./scripts/restore_postgres.sh /var/backups/cia/cia_pg_YYYYMMDDTHHMMSSZ.dump
```

- Verifies `.sha256` integrity before invoking `pg_restore --clean --if-exists`.
- Requires explicit `CONFIRM_RESTORE=yes` to guard against accidental overwrite.

## 3. Non-Destructive Staging Restore Drill (`scripts/verify_backup_drill.sh`)

```bash
SOURCE_DATABASE_URL="$STAGING_SRC_DB" DRILL_DATABASE_URL="$STAGING_DRILL_DB" ./scripts/verify_backup_drill.sh
```

- Refuses to execute if `SOURCE_DATABASE_URL == DRILL_DATABASE_URL`.
- Creates a temporary backup, restores into an isolated drill database, verifies `alembic_version` table presence, and cleans temporary files.

## 4. Dead-Letter Queue (DLQ) & Stuck Job Recovery

1. Inspect pending exhausted jobs via `GET /api/v1/ops/dead-letter-jobs?status=pending_review` or **Settings -> Operations & DLQ**.
2. Resolve underlying root cause (e.g., transient R2 timeout, provider outage, cost cap exceeded).
3. Replay safe idempotent tasks via `POST /api/v1/ops/dead-letter-jobs/{id}/replay` or discard permanently broken inputs via `POST .../discard`.

## 5. Secret Compromise Incident Response

1. Immediately rotate `SECRET_KEY`, `SESSION_SECRET`, `INTEGRATION_ENCRYPTION_KEY`, `OPS_METRICS_TOKEN`, R2 keys, and LLM keys.
2. Rotating `SESSION_SECRET` / purging `auth_sessions` invalidates active sessions fail-closed.
3. Review `security_audit_logs` for anomalous workspace actions or `upload.malware_detected` events.
