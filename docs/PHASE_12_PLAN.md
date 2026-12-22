# Phase 12 Implementation Plan — Production Readiness and Launch

**Status:** Approved Scope Plan (Execution in Checkpoints 12A, 12B, 12C)  
**Target Branch:** `main`  
**Preceding Revision:** `0009_phase11_5_style_coach_tables`

---

## 1. Objectives & Guardrails

Phase 12 hardens the Content Intelligence Agent SaaS platform for staged production deployment without altering core media/AI domain behavior or leaking secrets:

1. **Fail-Closed Production Safety:** `ENV in {"staging", "production"}` (`ENVIRONMENT`) hard-fails at startup on weak/default secrets (`< 32` chars or placeholder markers), `DEBUG=True`, `AUTH_MODE!=strict`, `ALLOW_DEV_AUTH_BYPASS=True`, `STORAGE_BACKEND=local`, wildcard `*` CORS with credentials, mock/fake AI/transcription providers, non-TLS Postgres/Redis DSNs (unless explicit private-VPC override flags are enabled), or disabled malware scanning (unless explicitly overridden).
2. **Strict Boundary Preservation:**
   - `apps/api/` MUST NEVER import `apps/worker/` internals.
   - Root `main.py` and `venv/` stay untouched.
   - Every new workspace-owned table and cache key enforces `workspace_id` tenant isolation (`cache:v1:ws:{workspace_id}:...` and `workspaces/{workspace_id}/...` object prefixes).
3. **Launch Honesty:** Implementation and static/offline unit checks are recorded separately from cloud/live gates (`CLOUD DEPLOYMENT, LIVE DRILLS, SECURITY PENTEST & LOAD TESTING PENDING`). Every unexecuted live gate in `docs/LAUNCH_CHECKLIST.md` stays `[ ]`.

---

## 2. Database Schema & Migration (`0010`)

- **File:** `apps/api/alembic/versions/0010_phase12_cost_dlq_feedback_and_perf_indexes.py`
- **Alembic Chain:** `down_revision = "0009_phase11_5_style_coach_tables"` -> `revision = "0010_phase12_cost_dlq_feedback_and_perf_indexes"` (single linear head, fully reversible `downgrade()`).
- **Models (`apps/api/app/infrastructure/db/models.py`) + Enums (`apps/api/app/domain/ingestion.py`):**
  1. `cost_ledger_events` (`CostLedgerEvent`): per-workspace granular cost attribution across `llm_analysis`, `llm_clips`, `llm_publishing`, `llm_style_coach`, `transcription`, `compute_media`, `video_export`, and `storage`, tracking `units`, `unit_kind`, `estimated_cost_usd` (`Numeric(12, 6)`), and `billing_period` (`YYYY-MM`).
  2. `workspace_cost_policies` (`WorkspaceCostPolicy`): per-workspace configurable `monthly_soft_cap_usd`, `monthly_hard_cap_usd`, `daily_hard_cap_usd`, `per_job_max_cost_usd`, `max_concurrent_jobs`, `enforce_hard_caps`, and `alert_threshold_pct` (`1..100`).
  3. `dead_letter_jobs` (`DeadLetterJob`): persistent DLQ capturing exhausted ARQ jobs (`processing_job_id`, `arq_job_id`, `task_name`, scrubbed `payload_sanitized`, `error_code`, scrubbed `error_message`, `attempts`, `max_attempts`, `status` in `pending_review | replayed | discarded`, `correlation_id`, timestamps, replay/discard audit fields).
  4. `feedback_submissions` (`FeedbackSubmission`): structured in-app feedback & bug reports scoped to optional `workspace_id`, `user_id`, `project_id`, `category`, `severity`, `page_route`, `correlation_id`, and ops triage `status` (`open | triaged | resolved | wont_fix`).
- **Verified Composite Hot-Path Indexes (`0010`):**
  All indexes verified against existing `Base.metadata.tables` columns and non-colliding index names:
  - `ix_projects_workspace_created` on `projects(workspace_id, created_at)`
  - `ix_videos_project_status_created` on `videos(project_id, status, created_at)`
  - `ix_processing_jobs_project_status_created` on `processing_jobs(project_id, status, created_at)`
  - `ix_processing_jobs_video_type_created` on `processing_jobs(video_id, job_type, created_at)`
  - `ix_export_jobs_workspace_status_created` on `export_jobs(workspace_id, status, created_at)`
  - `ix_auth_sessions_user_revoked_expires` on `auth_sessions(user_id, revoked_at, expires_at)`
  - `ix_clip_candidates_run_suppressed_rank` on `clip_candidates(clip_run_id, is_suppressed, rank_order)`
  - `ix_llm_usage_records_workspace_created` on `llm_usage_records(workspace_id, created_at)`

---

## 3. Architecture & Modules Across Checkpoints

### Checkpoint 12A — DB, Fail-Closed Config, Security Middleware, Malware Seam, Observability & Cost Control
- `apps/api/app/core/config.py` & `apps/api/app/core/prod_validator.py`
- `apps/worker/app/config.py` & `apps/worker/app/core/prod_validator.py`
- `apps/api/app/core/lifespan.py` & `apps/api/app/main.py`
- `apps/api/app/middleware/security.py`: `RequestCorrelationMiddleware`, `SecurityHeadersMiddleware`, tiered `RateLimitMiddleware`
- `apps/api/app/services/malware_scan.py`: `MalwareScanner`, `ClamAVInstreamScanner` (stdlib TCP `zINSTREAM\0`), `NoOpDevMalwareScanner`, wired into video upload, brand asset upload, and style reference upload
- `apps/api/app/observability/` (`redaction.py`, `metrics.py`, `error_tracker.py`, `cache.py`) + mirrored stdlib helper `apps/worker/app/observability/redaction.py`
- `apps/api/app/services/cost_control.py`: `COST_UNIT_RATES_USD`, `CostCircuitBreakerService`, `CostLimitExceededError`
- Tests: `apps/api/tests/test_prod_security_and_cost.py`

### Checkpoint 12B — Production Docker/CI, Presigned R2, Worker DLQ/Scaling & Ops/Cost/Feedback APIs
- `infra/docker/{api,worker,web}.prod.Dockerfile`, `docker-compose.prod.yml` (`worker-io` & `worker-media` profiles, log rotation, resource caps), `.env.prod.example`
- `infra/deploy/{r2-cors-and-lifecycle.json,Caddyfile.prod.example,cdn-cache-policy.md}`
- `apps/api/app/infrastructure/storage/{base,local,s3}.py`: SigV4 presigned URL seam (`<= 900s`, strict `workspaces/{workspace_id}/...` prefix validation) + clean `501` error contract on `LocalStorageBackend`
- `apps/worker/app/reliability.py` + `apps/worker/app/main.py` + worker jobs: exponential backoff+jitter, Redis worker heartbeats, concurrency guards, `SIGTERM` graceful stop, `FFMPEG_THREADS`, `DeadLetterJob` persistence, `CostLedgerEvent` emission
- `apps/api/app/api/v1/ops_cost_feedback.py` + `apps/api/app/services/ops_service.py` + `apps/api/app/schemas/ops.py` + `router.py` + `deps.py`:
  - `GET /api/v1/ops/metrics` (`OPS_METRICS_TOKEN` Bearer)
  - `GET /api/v1/ops/health/deep` (`audit.read` / ops token)
  - `GET /api/v1/ops/dead-letter-jobs`, `POST .../replay`, `POST .../discard` (`audit.read` / `job.trigger`)
  - `GET /api/v1/workspaces/{id}/cost-summary`, `GET /api/v1/workspaces/{id}/cost-summary/export` (CSV formula neutralization), `PUT /api/v1/workspaces/{id}/cost-policy` (`owner` / `billing.manage` + `workspace.update`)
  - `POST /api/v1/feedback`, `GET /api/v1/ops/feedback`, `PATCH /api/v1/ops/feedback/{id}`
- `scripts/{backup_postgres,restore_postgres,verify_backup_drill}.sh` & `.github/workflows/ci.yml`
- Tests: `apps/worker/tests/test_phase12_worker_reliability.py`, `apps/api/tests/test_phase12_ops_and_cost_api.py`

### Checkpoint 12C — Frontend Cost/Ops/Feedback UI, Runbooks, Launch Checklist & Final Audit
- `apps/web/lib/api-client.ts` & `apps/web/lib/types/domain.ts`: Phase 12 typed endpoints
- `apps/web/components/feedback/FeedbackDialog.tsx` + `TopBar.tsx` trigger
- `apps/web/components/settings/CostManagementPanel.tsx` + `apps/web/components/ops/OpsHealthPanel.tsx` + `SettingsView.tsx` RBAC-gated tabs
- `apps/web/tests/phase12-ops-cost-feedback.test.tsx`
- `docs/{DEPLOYMENT_RUNBOOK,DISASTER_RECOVERY_RUNBOOK,LAUNCH_CHECKLIST}.md`
- Static audit, Alembic linear-head verification, Python test runs, and `docs/{IMPLEMENTATION_STATUS,KNOWN_ISSUES,ROADMAP}.md` updates.
