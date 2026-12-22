# Production Deployment Runbook — Content Intelligence Agent

**Audience:** Platform / DevOps / Release Engineering  
**Compose Stack:** `docker-compose.prod.yml` (`api`, `worker-io`, `worker-media`, `web`, optional `caddy` proxy profile)

---

## 1. Pre-Deployment Requirements

1. **Managed External Dependencies:**
   - PostgreSQL 16+ with TLS enabled (`sslmode=require` or `verify-full`, or `ALLOW_NON_TLS_DB_IN_PRIVATE_VPC=true` inside isolated VPC).
   - Redis 7+ with TLS (`rediss://`, or `ALLOW_NON_TLS_REDIS_IN_PRIVATE_VPC=true` inside isolated VPC).
   - Cloudflare R2 / S3 bucket configured with `infra/deploy/r2-cors-and-lifecycle.json` (`STORAGE_BACKEND=local` is blocked in production).
   - ClamAV daemon (`clamd`) reachable on `CLAMAV_HOST:CLAMAV_PORT` (unless `ALLOW_UNSCANNED_UPLOADS_IN_PROD=true` is explicitly signed off).
2. **Environment File (`.env.prod`):**
   - Copy `.env.prod.example` to `.env.prod` on the deployment host (never commit `.env.prod`).
   - Generate unique >=32-char random secrets via `openssl rand -hex 32` for:
     - `SECRET_KEY`
     - `SESSION_SECRET`
     - `INTEGRATION_ENCRYPTION_KEY`
     - `OPS_METRICS_TOKEN`
   - Verify `ENV=production`, `DEBUG=false`, `AUTH_MODE=strict`, `ALLOW_DEV_AUTH_BYPASS=false`, `ALLOW_MOCK_PROVIDERS=false`, `COOKIE_SECURE=true`, and exact HTTPS `CORS_ORIGINS`.

---

## 2. Release & Database Migration Sequence

1. **Pre-Release Backup:**
   ```bash
   DATABASE_URL="$PROD_DATABASE_URL" BACKUP_DIR=/var/backups/cia ./scripts/backup_postgres.sh
   ```
2. **Validate Compose & Startup Config:**
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.prod config >/dev/null
   docker compose -f docker-compose.prod.yml --env-file .env.prod build
   ```
3. **Run Alembic Migrations (Single Linear Chain `0001` -> `0010`):**
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm api alembic upgrade head
   docker compose -f docker-compose.prod.yml --env-file .env.prod run --rm api alembic current
   ```
4. **Roll Out Services:**
   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env.prod up -d api worker-io worker-media web
   ```
5. **Post-Deploy Verification:**
   - `GET https://api.example.com/api/v1/health/live` -> `200`
   - `GET https://api.example.com/api/v1/ops/health/deep` (authenticated `owner`/`admin`) -> `overall_status: ok`, `active_worker_heartbeats >= 2`
   - `GET https://api.example.com/api/v1/ops/metrics` with `Authorization: Bearer $OPS_METRICS_TOKEN` -> Prometheus text exposition `200`

---

## 3. Rollback Procedure

1. Roll back application containers to the previous release image digest / Git SHA.
2. Only downgrade schema (`alembic downgrade -1`) if the bad revision is backward-incompatible and zero new rows depend on it; otherwise prefer forward-fix or DB restore per `docs/DISASTER_RECOVERY_RUNBOOK.md`.
