# Production Launch Readiness Checklist — Content Intelligence Agent

**Honesty Rule:** Implementation-only code and static tests MUST NOT be checked off as live cloud verification. Leave EVERY unexecuted infrastructure, drill, pentest, load-test, and launch gate unchecked (`[ ]`) until actually executed and signed off in the target cloud environment.

---

## 1. Repository & Code Foundation (Implemented / Static Verified)

- [x] Fail-closed production config validator (`apps/api/app/core/prod_validator.py`, `apps/worker/app/core/prod_validator.py`)
- [x] Security middleware (`RequestCorrelationMiddleware`, `SecurityHeadersMiddleware`, tiered `RateLimitMiddleware`)
- [x] Malware scanner seam (`ClamAVInstreamScanner` + dev-only `NoOpDevMalwareScanner` wired into upload routes)
- [x] Deep recursive log & error secret redaction (`apps/api/app/observability/redaction.py`, `apps/worker/app/observability/redaction.py`)
- [x] Tenant-isolated caching (`cache:v1:ws:{workspace_id}:...`) & low-cardinality Prometheus metrics
- [x] 5-check workspace Cost Circuit Breaker & `cost_ledger_events` attribution (`CostCircuitBreakerService`)
- [x] Alembic migration `0010_phase12_cost_dlq_feedback_and_perf_indexes` chaining cleanly from `0009`
- [x] Production Dockerfiles, `docker-compose.prod.yml`, Caddy/R2/CDN configs, CI workflow, and DR bash scripts
- [x] Ops/Cost/Feedback API endpoints & frontend Settings/TopBar panels (`CostManagementPanel`, `OpsHealthPanel`, `FeedbackDialog`)

---

## 2. Live Infrastructure & Migration Verification (Pending Cloud Provisioning)

- [ ] Provision managed PostgreSQL 16 (TLS enabled) and run `alembic upgrade head` (`0001` -> `0010`)
- [ ] Run `alembic downgrade -1` and `alembic upgrade head` smoke check on staging Postgres
- [ ] Provision managed Redis 7 (`rediss://` TLS enabled) and verify API + `worker-io` + `worker-media` connectivity
- [ ] Provision Cloudflare R2 bucket, apply `infra/deploy/r2-cors-and-lifecycle.json`, and verify presigned upload/download end-to-end
- [ ] Verify ClamAV daemon scan passes clean uploads and rejects EICAR test payload in staging
- [ ] Confirm `api.prod.Dockerfile`, `worker.prod.Dockerfile`, and `web.prod.Dockerfile` build and pass container `HEALTHCHECK`
- [ ] Execute `apps/web` TypeScript (`npx tsc --noEmit`), ESLint (`npm run lint`), Vitest (`npx vitest run`), and `npm run build` in Node 22 environment

---

## 3. Reliability, DR & Security Verification (Pending Live Execution)

- [ ] Execute `./scripts/verify_backup_drill.sh` against staging database and record RPO/RTO timings
- [ ] Trigger real worker failure -> `dead_letter_jobs` persistence -> UI/API replay verification
- [ ] Run load test covering concurrent uploads, FFmpeg export rendering (`FFMPEG_THREADS`), and rate-limiter `429` behavior
- [ ] Execute Sentry envelope delivery test (`ERROR_TRACKER_BACKEND=sentry`) and Prometheus scrape via `OPS_METRICS_TOKEN`
- [ ] Complete external/manual security audit & penetration test (CSRF, tenant isolation, SSRF, XSS, R2 presigned scope, auth brute-force)

---

## 4. Staged Rollout & Launch Gates (Pending)

- [ ] **Internal Alpha:** Team dogfooding with real videos, transcription, AI intelligence, clips, publishing, coaching, and exports
- [ ] **Closed Beta:** Invite first creator cohort with workspace cost caps & in-app `FeedbackDialog` triage active
- [ ] **Public Launch Sign-Off:** Zero open P0/P1 issues, alerting active, on-call rotation staffed
