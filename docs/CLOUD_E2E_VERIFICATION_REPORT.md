# Cloud E2E Verification Report

**Date:** 2026-12-22
**Environment:** GitHub cloud/Linux container with Docker Compose, PostgreSQL 16, Redis 7, Python 3.12, Node 22, FFmpeg 7
**Branch:** main

## Overall Verdict

**PARTIAL (SEE BLOCKERS)**. Static/build and automated suites are green. Live Docker health, auth, upload, FFprobe/FFmpeg metadata, fake transcription/intelligence, cross-tenant isolation, ops metrics, web routes, restart persistence, and PostgreSQL backup restore were verified. Live clip discovery completion was blocked after a worker retry remained queued; live export, publishing, style coach, OAuth, SMTP, cloud storage, real AI, and production hosting remain external-only or not fully executed.

## Exact Verification

| Check | Command / Result |
| --- | --- |
| AST | 224 Python files parsed; 224 passed |
| Python compile | `python3 -m compileall -q apps/api apps/worker`; exit 0 |
| Import/shell/security guards | Zero API -> worker imports, zero executable `shell=True`, zero `dangerouslySetInnerHTML` |
| Docker compose | Dev and production syntax validation passed |
| Docker build | `docker compose build api worker web`; API, worker, and web built |
| Alembic head | Single head `0010_phase12_cost_dlq_feedback_and_perf_indexes` |
| Alembic live round-trip | `upgrade head` passed; `downgrade -1` passed; `upgrade head` passed |
| API pytest | 123 passed, 1 skipped |
| Worker pytest | 103 passed |
| API unittest | 81 passed |
| Worker unittest | 87 passed |
| Frontend tsc | `npx tsc --noEmit`; passed |
| Frontend lint | `npm run lint`; passed with 4 existing warnings |
| Frontend Vitest | 14 files passed; 110 tests passed |
| Frontend build | `npm run build`; passed, 19 routes generated |
| Frontend format check | `npm run format:check`; failed on 33 pre-existing files |
| Restore drill | Dump/restore passed; 36 tables restored; Alembic head `0010_phase12...` |

## Live PASS Evidence

- API `/health/live`: 200
- API `/health/ready`: 200 with PostgreSQL and Redis up
- Docker API, worker, PostgreSQL, Redis, and web booted
- PostgreSQL/Redis restart persistence passed
- Synthetic 4-second MP4: H264 320x240 + AAC, 40,980 bytes
- Project creation: 201
- Upload initiate/stream/complete: 201
- SHA256 recorded; live worker completed FFprobe and 16 kHz mono WAV extraction
- Video assets: source + audio; duration 4000 ms, 320x240, H264/AAC, `has_audio=true`
- Live job status and event trail: 200 with completed processing state
- Registration/login/me: 201/200/200
- Forgot-password known/unknown: identical 202 responses
- Cross-tenant project/video: 404
- Malformed JSON: structured 422; invalid route: structured 404
- Live fake transcription: 2 timestamped segments, `provider=fake`
- Live fake intelligence: completed analysis, `human_review_state={}`, `provider=fake`
- Ops metrics: 401 without token, 200 with local bearer token
- Ops deep health: 200
- Frontend implemented routes: `/`, `/dashboard`, `/upload`, `/projects`, `/analysis`, `/clips`, `/publishing`, `/exports`, `/style-coach`, `/settings`, `/login`, `/register`: 200

## Live/Mock Blockers

- Clip discovery reached live worker processing/ranking but failed when worker SQL referenced an existing model column mismatch; the schema was corrected and retry queued, but the retried ARQ job did not complete within the live poll window.
- Publishing and export were only unit/worker deterministic-verified; no live approved export file was rendered in this run.
- Phase 11 is not present on HEAD.
- Style Coach live FFmpeg extraction and template generation were not executed beyond deterministic suites.
- Gemini/OpenAI keys, real faster-whisper model, SMTP, OAuth connectors, R2/S3, live Stripe/Razorpay, and production hosting are external or intentionally unavailable.

## Bugs Found and Fixed

- Alembic revision IDs exceeded the default `alembic_version.version_num(32)`: baseline migration now widens it to 128.
- Phase 10 plan seed declared timezone-aware table columns but timezone-naive bulk-insert types: fixed to timezone-aware.
- Registration inserted audit/session rows before parent records were flushed: added explicit parent/session flush boundaries.
- Job event lookup replaced the authenticated workspace with the dev workspace: tenant context is now preserved.
- Live clip worker SQL exposed a `processing_jobs.error_message` / model `error_detail` mismatch: both schema and model now support `error_message`, and API responses fall back to it.
- Ops metrics token was not propagated by development Compose: added `OPS_METRICS_TOKEN` to API environment.
- Dev web cache was stale after a build/test in the running Next.js dev container: cache cleared and web root returned 200.
