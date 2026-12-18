---
name: backend-engineering
description: >-
  FastAPI, Pydantic v2, async service orchestration, Redis + ARQ worker dispatch,
  structured logging, and API error-handling standards. Use when building or
  modifying backend routes, request/response schemas, ARQ tasks, or configuration.
  Do NOT use for SQL schema/migration design (use database-engineering) or FFmpeg
  commands (use video-pipeline).
---

# Backend Engineering

Governs Python 3.12 + FastAPI + Pydantic v2 + Redis/ARQ backend development in `apps/api`.

## Activation Rules
- **Activate when:** Creating FastAPI routers, Pydantic v2 schemas, dependency injection, ARQ background jobs, health checks, or typed config.
- **Do NOT activate for:** Alembic/PostgreSQL modeling (`database-engineering`), FFmpeg media commands (`video-pipeline`), or LLM prompt logic (`ai-content-intelligence`).

## Standards
1. **Thin routes:** Route handlers validate input via Pydantic v2, enforce auth/limits, invoke a service or enqueue an ARQ job, and return typed response models. No business logic or FFmpeg calls in route handlers.
2. **Typed configuration:** Load settings via `pydantic-settings` from environment variables. Fail fast on startup if required secrets are missing or if `ENV=production` configures any `Mock*Provider`.
3. **Error taxonomy:** Map domain errors to consistent HTTP problem responses (`400`, `404`, `409`, `413`, `422`, `503`) without leaking stack traces or internal filesystem paths.
4. **ARQ job design:** Keep job payloads small (IDs + parameters, never raw video bytes). Jobs must be idempotent, track `stage` and `percent` progress, bound retries with backoff, and support failed-job recovery.
5. **Observability:** Emit structured JSON logs containing `request_id`, `job_id`, `project_id`, and `stage`—never log secrets or raw credentials.

## Verification
- Run `pytest` covering route happy paths, Pydantic validation errors, ARQ enqueue/retry behavior, and startup fail-fast checks.
- Verify OpenAPI schema generates cleanly with typed request/response models.
