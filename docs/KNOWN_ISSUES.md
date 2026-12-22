# Known Issues & Environmental Limitations

Track active technical blockers, host environment constraints, and deferred risks here.

---

## 2026-12-22 Cloud E2E Findings

1. **Clip ARQ live completion is unconfirmed**
   - Live clip discovery reached `ranking_dedup`, then worker completion failed due to a missing `processing_jobs.error_message` column. The migration/model were synchronized and the live job was retried, but the retried job remained queued for the poll window and did not complete.

2. **External-provider and production-only checks remain pending**
   - Live faster-whisper, Gemini/OpenAI, SMTP, OAuth, Stripe/Razorpay, R2/S3, ClamAV, Sentry, production hosting, load testing, and penetration testing require credentials or infrastructure not available in this verification environment.

3. **Prettier format check**
   - `npm run format:check` reports 33 pre-existing frontend files not conforming to repository Prettier settings. This did not fail tsc, lint, Vitest, or Next build and was not bulk-reformatted as an unrelated style change.

## Active Environment Limitations (Audited 2026-12-16)

1. **Docker Desktop & WSL2 Not Installed**
   - **Observed:** `docker` not in `PATH`, `C:\Program Files\Docker\Docker\Docker Desktop.exe` absent, `wsl --status` reports WSL is not installed.
   - **Impact:** Blocks `docker compose config`, container builds (`api`, `worker`, `web`), and live PostgreSQL/Redis integration tests in Phase 1 and full-stack Phase 2 verification.
   - **Disk Constraint:** `C:` has `10.84 GB` free (`128.41 GB` used), whereas `D:` has `89.18 GB` free (`8.48 GB` used). Configure Docker Desktop / WSL2 disk image storage on `D:\Docker` when installing.

2. **Node.js & npm — Resolved (`2026-12-16`)**
   - **Observed:** Node.js `v26.15.0` and npm `11.21.3` are installed at `C:\Program Files\nodejs\`.
   - **Note:** When invoking commands in shell sessions where `C:\Program Files\nodejs` is not yet on the default `PATH`, prepend `C:\Program Files\nodejs` to `PATH`.

3. **Python 3.12 Not Installed on Host (`3.14.4` Only)**
   - **Observed:** Host only has Python `3.14.4` (`C:\Users\Dell 1\AppData\Local\Python\pythoncore-3.14-64`), and bare `python`/`py` resolve to `WindowsApps` aliases that fail outside an activated venv.
   - **Impact:** Blocks running `apps/api` and `apps/worker` `pytest` suites directly on host without modifying the preserved Lesson 01 `venv/`. Docker `python:3.12-slim` containers (`ADR-002`) remain the primary target.

4. **FFmpeg & `ffprobe` Not Installed on Host / Deferred Phase 3 Live Smoke Checks**
   - **Observed:** `ffmpeg` and `ffprobe` not in host `PATH` (installed inside `infra/docker/worker.Dockerfile` for containerized runtime).
   - **Deferred Live Verification:** Live `alembic upgrade head` / `downgrade -1` against PostgreSQL, full `pytest` suite inside Python 3.12 containers (`test_media_job_integration` ARQ tests + `UploadRetrySafeguardTests`), live streaming upload → ARQ `probe_video_metadata` → 7-stage `ffprobe`/`ffmpeg` 16 kHz WAV extraction & `VideoAsset` DB persistence against real synthetic MP4/WebM files, live browser E2E flow across `Projects` → `Upload` → `ProjectDetails` polling, and `docker compose` integration remain `RUNTIME PENDING` until run in GitHub Codespaces or Docker.

5. **Frontend `node_modules` Cleared on Host (`apps/web/node_modules/` Absent)**
   - **Observed:** `apps/web/node_modules/` and `apps/web/.next/` were intentionally reclaimed from `C:` after pushing Phase 2 so heavy JS dependencies live in GitHub Codespaces / Docker rather than consuming tight local disk space.
   - **Impact:** After Phase 3 Step 3C, Phase 5 Step 3C, Phase 6 Step 6C, Phase 7 Step 7C, Phase 8 Step 8C, and Phase 9 Step 9C frontend API wiring (plus the pre-cloud UI prop/`statusCode` fixes), `npx tsc --noEmit`, `npm run lint`, `npx vitest run`, and `npm run build` are `DEFERRED` until executed inside GitHub Codespaces or the `web` Docker container.

6. **No Active Antigravity Workspace Selected**
   - **Impact:** Workspace-level auto-discovery of `.agents/skills/` and `AGENTS.md` is most reliable when `content-intelligence-agent` is opened as the active workspace.
   - **Mitigation:** Set `C:\Users\Dell 1\.gemini\antigravity\scratch\content-intelligence-agent` as the active workspace.

7. **Playwright / Headless Browser Automation Not Installed on Host**
   - **Observed:** Playwright and headless browser CDP automation tooling are not installed on the host.
   - **Impact:** Live runtime verification of `apps/web` checked HTTP status codes, SSR-rendered HTML responses, and `next start` server logs across all routes, while client-side rendering, state transitions, and DOM interactions were verified via Vitest and Testing Library (`jsdom`).

8. **Live `faster-whisper` Runtime Inference & Phase 5 Accuracy Matrix (`RUNTIME PENDING`)**
   - **Observed:** `faster-whisper` is declared exclusively under optional extra `[project.optional-dependencies].transcription` in `apps/worker/pyproject.toml` and imported lazily at runtime; weights and CTranslate2 binaries are not installed on host `C:`.
   - **Deferred Live Verification:** Alembic `0003_phase5_transcription_tables` `upgrade`/`downgrade` against PostgreSQL, containerized `test_transcribe_job` + `test_phase5_transcript_routes` HTTP integration, live end-to-end `POST /videos/{id}/transcribe` → ARQ `transcribe_video_audio` → `GET /transcript` + `export` (`srt`/`txt`/`json`), real CTranslate2 `faster-whisper` inference against 16 kHz WAV audio, and the Section 5.5 Accuracy Evaluation Matrix (studio speech, noisy audio, overlapping speakers, accents, non-English/code-switched languages, long recordings, pure silence, and music-heavy audio) remain `RUNTIME PENDING` until executed in cloud/Docker runtime.

9. **Live LLM Provider Evaluation, Map-Reduce Long-Video Eval & Phase 6 Postgres Migration (`RUNTIME PENDING`)**
   - **Observed:** No live external Gemini/OpenAI-compatible API calls are executed in automated CI or local host tests (`FakeLLMProvider` and mocked async sessions validate engine, repair, grounding, and budgets offline).
   - **Deferred Live Verification:** Alembic `0004_phase6_content_intelligence_tables` `upgrade`/`downgrade` against PostgreSQL, containerized `test_intelligence_pipeline` (`arq`) + `test_intelligence_api` (`pydantic_settings`) suites, live `GEMINI_API_KEY` / OpenAI-compatible HTTP provider capability & cost benchmark on real multi-chunk long creator videos, and live end-to-end UI `AnalysisView` flow (`Generate Content Intelligence` → polling → timestamp jump → `Approve`/`Dismiss` human review) remain `RUNTIME PENDING` until executed in GitHub Codespaces or Docker.

10. **Phase 7 Postgres Migration, Live ARQ Clip Discovery & `ClipsView` Runtime (`RUNTIME PENDING`)**
   - **Observed:** Checkpoint 7A–7C unit tests validate candidate generation, sentence-safe boundary refinement, 7-dimension weighted rubric math, IoU/containment deduplication, budget caps, JSON repair, and API math offline; host Python lacks `arq` and `pydantic_settings`, and `apps/web/node_modules/` is absent on `C:`.
   - **Deferred Live Verification:** Alembic `0005_phase7_clip_intelligence_tables` `upgrade`/`downgrade` against PostgreSQL, containerized `ClipService` (`test_boundary_update_reset_and_review`) + ARQ `discover_video_clips` integration tests, live end-to-end `POST /videos/{id}/clips/discover` → worker scoring → `PATCH /boundaries` → `POST /reset-boundaries` → `PATCH /review` → `GET /clips/usage` persistence in PostgreSQL/Redis, and `ClipsView` `tsc`/`eslint`/`vitest`/`next build` checks remain `RUNTIME PENDING` / `DEFERRED` until run in GitHub Codespaces or Docker.

11. **Phase 8 Postgres Migration, Live LLM Publishing Copy Evals & `PublishingView` Runtime (`RUNTIME PENDING`)**
   - **Observed:** Checkpoints 8A–8C unit tests verify Alembic `0006` structure, Pydantic v2 publishing schemas, segment grounding, numeric/claim flagging, virality-guarantee scrubbing, spam-hashtag denylist normalization, deterministic server-side char limits, prompt-injection delimiter escaping, JSON repair, budget caps, and UTF-8 `md`/`txt`/`json` exporters offline; host Python lacks `arq` and `pydantic_settings`, and `apps/web/node_modules/` is absent on `C:`.
   - **Deferred Live Verification:** Alembic `0006_phase8_publishing_tables` `upgrade`/`downgrade` against PostgreSQL, containerized `PublishingService` (`test_service_blocks_unapproved_clip_enforces_409_conflict_and_supports_draft_approval_revert`) + ARQ `generate_clip_publishing` integration tests, live LLM copy-quality evaluation across diverse `video_purpose` presets and `target_platforms` (`youtube_shorts`, `instagram_reels`, `tiktok`, `linkedin`, `youtube_long`, `x_twitter`), and `PublishingView` `npx tsc --noEmit`, `npm run lint`, `npx vitest run`, and `npm run build` remain `RUNTIME PENDING` / `DEFERRED` until executed inside GitHub Codespaces or Docker.

12. **Phase 9 Postgres Migration, Live FFmpeg Render & `ExportStudioView` Runtime (`RUNTIME PENDING`)**
   - **Observed:** Checkpoints 9A–9C unit tests verify Alembic `0007` structure, `BrandAsset`/`ExportTemplate`/`SubtitleTrack`/`ExportJob` schemas, brand-asset magic-byte validation, HTTP `Range` parsing & `LocalStorageBackend.open_read_range`, hardened FFmpeg argument generation (`shell=False`), ASS override neutralization, streaming `-progress pipe:1` parsing, 6-check quality verification (`file_integrity`, `timestamps_and_duration`, `av_sync`, `subtitle_timing`, `aspect_ratio_and_dimensions`, `encoding_quality`), and mocked `execute_export_pipeline` temp-workspace cleanup offline; host Python lacks `arq` and `pydantic_settings`, host lacks FFmpeg/ffprobe binaries, and `apps/web/node_modules/` is absent on `C:`.
   - **Deferred Live Verification:** Alembic `0007_phase9_video_editing_export_tables` `upgrade`/`downgrade` against PostgreSQL, containerized `Phase9HttpRangeDownloadTests` + `Phase9ExportServiceTests` (`pydantic_settings`) + `Phase9WorkerTaskRegistrationTests` (`arq`), live end-to-end FFmpeg rendering + subtitle burn-in (`libass`/font availability inside `infra/docker/worker.Dockerfile`) + real 6-check FFprobe output verification + Range-seeked HTML5 `<video>` playback across MP4/MOV/WebM/720p/1080p/2160p, and `apps/web` `npx tsc --noEmit`, `npm run lint`, `npx vitest run` (including `tests/exports.test.tsx`), and `npm run build` remain `RUNTIME PENDING` / `DEFERRED` until executed inside GitHub Codespaces or Docker.

13. **Phase 10 Postgres Migration, Live Email/Billing Providers & Multi-User E2E (`RUNTIME PENDING`)**
   - **Observed:** Checkpoints 10A–10C unit tests verify Alembic `0008` structure (`0007` -> `0008`), `$scrypt$` password hashing & policy, opaque session/CSRF tokens, fail-closed RBAC & last-owner protections, open-redirect blocking, `workspaces/{workspace_id}/` storage key confinement, atomic SQL quota boundaries, webhook HMAC replay protection, `NoOpBillingProvider` (`501`), worker ownership/prefix verification (`cleanup_deleted_workspace_storage`), and Phase 3–9 router RBAC enforcement offline; host Python lacks `pydantic_settings` and `arq`, live SMTP/Stripe/Postgres/Redis are not running locally, and `apps/web/node_modules/` is absent on `C:`.
   - **Deferred Live Verification:** Alembic `0008_phase10_auth_workspace_quota_tables` `upgrade`/`downgrade` against PostgreSQL, containerized `Phase10AuthServiceAndProductionGuardTests` (`pydantic_settings`) + `Phase10WorkerSettingsTests` (`arq`), live multi-user browser registration/login/CSRF/workspace-switching/cross-tenant 404 isolation E2E, live SMTP email verification/reset/invitation delivery, real `Stripe` / `Lemon Squeezy` billing webhook verification, and `apps/web` `npx tsc --noEmit`, `npm run lint`, `npx vitest run` (including `tests/auth.test.tsx`, `tests/settings.test.tsx`, `tests/app-shell.test.tsx`, `tests/routes.test.tsx`), and `npm run build` remain `RUNTIME PENDING` / `DEFERRED` until executed inside GitHub Codespaces or Docker.

14. **Phase 11.5 Postgres Migration, Live FFmpeg Calibration, Real Multi-Reference Evals & `StyleCoachView` Runtime (`RUNTIME PENDING`)**
   - **Observed:** Checkpoints 11.5A–11.5C unit tests verify Alembic `0009` chaining (`0008` -> `0009`), hardened FFmpeg `scdet`/`silencedetect`/`ebur128` command builders & parsers, speech WPM cadence zero-division safety, 6-dimension deterministic alignment weights (`1.00`), 6-gram originality anti-copying guard, anti-virality guard, prompt-injection delimiters, allowlisted Phase 9 `ExportTemplate` materialization, attestation gating, max-5 reference cap & `workspaces/{workspace_id}/style-references/` confinement, and cross-tenant IDOR blocking offline; host Python lacks `pydantic_settings`, `arq`, `pytest`, and FFmpeg/ffprobe binaries, and `apps/web/node_modules/` is absent on `C:`.
   - **Deferred Live Verification:** Alembic `0009_phase11_5_style_coach_tables` `upgrade`/`downgrade` against PostgreSQL, containerized HTTP DI RBAC tests (`test_viewer_blocked_from_style_coach_mutations_via_http`) + ARQ `Phase115WorkerJobIntegrationTests`, live FFmpeg `scdet`/`silencedetect`/`ebur128` threshold calibration across creator video genres, real `faster-whisper` ephemeral multi-reference extraction & auto-cleanup storage quota verification, live LLM style coaching evaluation, and `apps/web` `npx tsc --noEmit`, `npm run lint`, `npx vitest run` (including `tests/style-coach.test.tsx` and `tests/app-shell.test.tsx`), and `npm run build` remain `RUNTIME PENDING` / `DEFERRED` until executed inside GitHub Codespaces or Docker.

15. **Phase 12 Production Cloud Deployment, Managed Services, DR Drill, Pentest & Load Testing (`CLOUD DEPLOYMENT, LIVE DRILLS, SECURITY PENTEST & LOAD TESTING PENDING`)**
   - **Observed:** Phase 12 security/cost/DLQ/feedback/presigned/reliability architecture, Alembic `0010` (`0009` -> `0010`), production Dockerfiles (`api`/`worker`/`web`), `docker-compose.prod.yml`, DR bash scripts, CI workflow, runbooks, and UI components are implemented and statically verified offline (`unittest`, AST audit, JSON validation, `git ls-files` secret check); `apps/web/node_modules/` is absent on local Windows `C:`.
   - **Deferred Live & Cloud Verification:** Live managed PostgreSQL 16 (TLS) & `alembic upgrade head`/`downgrade -1` verification, managed Redis 7 (`rediss://`) & `worker-io`/`worker-media` scaling verification, Cloudflare R2 live presigned upload/download end-to-end tests, live ClamAV daemon EICAR rejection test, Sentry live envelope receipt & Prometheus scrape verification, production Docker multi-stage image builds, `apps/web` `npx tsc --noEmit` / `npm run lint` / `npx vitest run` (including `tests/phase12-ops-cost-feedback.test.tsx`) / `npm run build`, `./scripts/verify_backup_drill.sh` execution, load testing, external/manual penetration testing, internal alpha, and closed beta rollout remain **PENDING** (all live gates kept unchecked `[ ]` in `docs/LAUNCH_CHECKLIST.md`).
